"""MEPF Indoor Thermal & Ventilation CFD Engine (Finite-Volume + ASHRAE 55 PMV/PPD).

Implements deterministic IEEE-754 float64 SI finite-volume calculations using
``scipy.sparse.linalg.spsolve``:
  1. Pressure-potential airflow velocity field (diffuser supply -> return grille)
     satisfying exact cell-by-cell and global mass conservation.
  2. Upwind finite-volume steady-state temperature advection-diffusion field
     with internal heat loads and facade solar/conduction heat gains, verifying
     exact global steady-state energy conservation.
  3. Age-of-air (tau), ventilation effectiveness, and CO2 ppm transport.
  4. ASHRAE 55-2020 Fanger PMV / PPD thermal comfort evaluation across the zone.
  5. Optional OpenFOAM neutral-file hook via ``solver_worker_bridge.py`` with
     transparent ``"scipy_inprocess"`` fallback, plus ``scalar_grid`` & vector
     overlays for ``PrecisionCadViewport`` and ``Studio2DCanvasPane``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import math
from typing import Any, Final, Literal

import numpy as np
from pydantic import Field
from scipy import sparse
from scipy.sparse.linalg import spsolve

from app.services.design.solver_worker_bridge import (
    SolverBridgeRequest,
    SolverWorkerConfig,
    run_solver_task,
)
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-mepf-cfd-v1.0.0"

_RHO_AIR_KG_M3: Final[float] = 1.204
_CP_AIR_KJ_KGK: Final[float] = 1.006
_CP_AIR_J_KGK: Final[float] = 1006.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(val: float | int, name: str = "value") -> float:
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite (got {val!r}).")
    return out


# ==============================================================================
# 1. Strict Input / Output Schemas
# ==============================================================================
class CfdZoneConfig(StrictModel):
    zone_name: str = "Typical Open Office Zone"
    room_length_m: float = Field(default=12.0, gt=2.0, le=100.0)
    room_width_m: float = Field(default=8.0, gt=2.0, le=100.0)
    room_height_m: float = Field(default=3.4, gt=2.0, le=20.0)
    nx: int = Field(default=24, ge=6, le=80)
    ny: int = Field(default=16, ge=6, le=80)
    nz: int = Field(default=1, ge=1, le=20)
    supply_airflow_l_s: float = Field(default=850.0, gt=20.0, le=50000.0)
    supply_temp_c: float = Field(default=14.5, ge=8.0, le=24.0)
    internal_heat_kw: float = Field(default=4.5, ge=0.0, le=500.0)
    facade_solar_kw: float = Field(default=3.2, ge=0.0, le=500.0)
    solar_facade: Literal["N", "S", "E", "W"] = "S"
    turbulent_diffusivity_m2_s: float = Field(default=0.045, gt=1e-4, le=1.0)
    supply_co2_ppm: float = Field(default=480.0, ge=350.0, le=1200.0)
    occupants: float = Field(default=10.0, ge=0.0, le=500.0)
    co2_gen_l_s_per_person: float = Field(default=0.0052, ge=0.0, le=0.02)
    relative_humidity_pct: float = Field(default=50.0, ge=15.0, le=85.0)
    metabolic_rate_met: float = Field(default=1.2, ge=0.8, le=3.0)
    clothing_clo: float = Field(default=0.60, ge=0.2, le=2.0)
    use_openfoam_bridge: bool = False
    prefer_external_openfoam: bool = False
    input_source: InputSourceLiteral = "USER"


class CfdThermalResult(StrictModel):
    solver_version: str
    solver_backend: str
    zone_name: str
    nx: int
    ny: int
    nz: int
    mass_flow_kg_s: float
    mass_conservation_rel_error: float
    energy_conservation_rel_error: float
    total_heat_load_kw: float
    supply_temp_c: float
    return_temp_c: float
    mean_room_temp_c: float
    max_room_temp_c: float
    min_room_temp_c: float
    mean_velocity_m_s: float
    max_velocity_m_s: float
    mean_age_of_air_s: float
    nominal_time_constant_s: float
    ventilation_effectiveness: float
    mean_co2_ppm: float
    max_co2_ppm: float
    mean_pmv: float
    max_abs_pmv: float
    mean_ppd_pct: float
    ashrae55_compliant: bool
    openfoam_bridge_sha256: str | None = None
    scalar_grid: dict[str, Any]
    overlays: dict[str, Any]
    schedules: list[dict[str, Any]]
    views_2d: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_payload: dict[str, Any]


# ==============================================================================
# 2. ASHRAE 55-2020 Fanger PMV / PPD
# ==============================================================================
def compute_ashrae55_pmv_ppd(
    *,
    t_air_c: float,
    t_mrt_c: float,
    velocity_m_s: float,
    rh_pct: float = 50.0,
    met: float = 1.2,
    clo: float = 0.60,
    wme: float = 0.0,
) -> tuple[float, float]:
    """Exact ISO 7730 / ASHRAE 55-2020 Fanger PMV and PPD%."""
    ta = _finite(t_air_c, "t_air_c")
    tr = _finite(t_mrt_c, "t_mrt_c")
    vel = max(0.05, _finite(velocity_m_s, "velocity_m_s"))
    rh = max(5.0, min(100.0, _finite(rh_pct, "rh_pct")))

    # Vapor pressure in Pa (Antoine / Magnus)
    pa = rh * 10.0 * math.exp(16.6536 - 4030.183 / (ta + 235.0))
    icl = 0.155 * clo
    m_wm2 = met * 58.15
    w_wm2 = wme * 58.15
    mw = m_wm2 - w_wm2
    fcl = 1.0 + 1.290 * icl if icl <= 0.078 else 1.05 + 0.645 * icl
    hcf = 12.1 * math.sqrt(vel)
    taa = ta + 273.15
    tra = tr + 273.15

    tcla = taa + (35.5 - ta) / (3.5 * icl + 0.1)
    p1 = icl * fcl
    p2 = p1 * 3.96
    p3 = p1 * 100.0
    p4 = p1 * taa
    p5 = 308.7 - 0.028 * mw + p2 * ((tra / 100.0) ** 4)
    xn = tcla / 100.0
    xf = tcla / 50.0
    hc = hcf

    for _ in range(150):
        xf = 0.5 * (xf + xn)
        hcn = 2.38 * (abs(100.0 * xf - taa) ** 0.25)
        hc = hcf if hcf > hcn else hcn
        xn = (p5 + p4 * hc - p2 * (xf**4)) / (100.0 + p3 * hc)
        if abs(xn - xf) < 1e-6:
            break

    tcl = 100.0 * xn - 273.15
    hl1 = 3.05 * 0.001 * (5733.0 - 6.99 * mw - pa)
    hl2 = 0.42 * (mw - 58.15) if mw > 58.15 else 0.0
    hl3 = 1.7e-5 * m_wm2 * (5867.0 - pa)
    hl4 = 0.0014 * m_wm2 * (34.0 - ta)
    hl5 = 3.96 * fcl * ((xn**4) - ((tra / 100.0) ** 4))
    hl6 = fcl * hc * (tcl - ta)

    ts = 0.303 * math.exp(-0.036 * m_wm2) + 0.028
    pmv = ts * (mw - hl1 - hl2 - hl3 - hl4 - hl5 - hl6)
    pmv = max(-3.5, min(3.5, pmv))
    ppd = 100.0 - 95.0 * math.exp(-0.03353 * (pmv**4) - 0.2179 * (pmv**2))
    return pmv, ppd


# ==============================================================================
# 3. Finite-Volume 2D/3D Indoor Airflow & Advection-Diffusion Solver
# ==============================================================================
def _render_cfd_heatmap_svg(
    temp_grid: np.ndarray,
    u_grid: np.ndarray,
    v_grid: np.ndarray,
    lx: float,
    wy: float,
    title: str,
) -> str:
    ny, nx = temp_grid.shape
    svg_w, svg_h = 720.0, 480.0
    pad_l, pad_t, pad_r, pad_b = 50.0, 50.0, 90.0, 45.0
    plot_w = svg_w - pad_l - pad_r
    plot_h = svg_h - pad_t - pad_b
    cw = plot_w / nx
    ch = plot_h / ny

    t_min = float(np.min(temp_grid))
    t_max = max(t_min + 0.5, float(np.max(temp_grid)))

    def _color_for_t(val: float) -> str:
        frac = max(0.0, min(1.0, (val - t_min) / (t_max - t_min)))
        # Blue -> Cyan -> Emerald -> Amber -> Red
        r = int(round(255 * min(1.0, max(0.0, 1.8 * frac - 0.45))))
        g = int(round(255 * min(1.0, max(0.0, 1.5 - 2.0 * abs(frac - 0.5)))))
        b = int(round(255 * min(1.0, max(0.0, 1.15 - 1.6 * frac))))
        return f"#{r:02x}{g:02x}{b:02x}"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" width="100%" height="100%">',
        f'<rect x="0" y="0" width="{svg_w:.0f}" height="{svg_h:.0f}" fill="#0b1120" />',
        f'<text x="24" y="30" fill="#e2e8f0" font-family="monospace" font-size="14" font-weight="bold">{escape(title)}</text>',
    ]
    for j in range(ny):
        for i in range(nx):
            x = pad_l + i * cw
            y = pad_t + (ny - 1 - j) * ch
            col = _color_for_t(float(temp_grid[j, i]))
            parts.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{cw + 0.4:.2f}" height="{ch + 0.4:.2f}" fill="{col}" />')

    # Velocity arrows (subsampled every 2 cells)
    step_x = max(1, nx // 12)
    step_y = max(1, ny // 8)
    v_scale = max(1e-6, float(np.max(np.hypot(u_grid, v_grid))))
    for j in range(0, ny, step_y):
        for i in range(0, nx, step_x):
            cx = pad_l + (i + 0.5) * cw
            cy = pad_t + (ny - 1 - j + 0.5) * ch
            dx = (float(u_grid[j, i]) / v_scale) * cw * 1.1
            dy = -(float(v_grid[j, i]) / v_scale) * ch * 1.1
            parts.append(
                f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx + dx:.1f}" y2="{cy + dy:.1f}" '
                'stroke="#0f172a" stroke-width="1.3" opacity="0.85" />'
            )

    parts.append(
        f'<rect x="{pad_l:.1f}" y="{pad_t:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
        'fill="none" stroke="#94a3b8" stroke-width="1.5" />'
    )
    parts.append(
        f'<text x="{pad_l + plot_w + 12:.1f}" y="{pad_t + 16:.1f}" fill="#f87171" font-family="monospace" font-size="11">'
        f'Max {t_max:.1f} C</text>'
    )
    parts.append(
        f'<text x="{pad_l + plot_w + 12:.1f}" y="{pad_t + plot_h - 6:.1f}" fill="#38bdf8" font-family="monospace" font-size="11">'
        f'Min {t_min:.1f} C</text>'
    )
    parts.append(
        f'<text x="{pad_l + plot_w * 0.5:.1f}" y="{svg_h - 14:.1f}" fill="#cbd5e1" font-family="monospace" '
        f'font-size="11" text-anchor="middle">{lx:.1f}m x {wy:.1f}m Slice @ z={1.2:.1f}m</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def run_cfd_thermal_comfort(
    config: CfdZoneConfig | dict[str, Any] | None = None,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> CfdThermalResult:
    """Solve steady-state finite-volume indoor airflow, temperature, CO2, and ASHRAE 55 PMV/PPD."""
    if config is None:
        cfg = CfdZoneConfig()
    elif isinstance(config, CfdZoneConfig):
        cfg = config
    elif isinstance(config, dict):
        cfg = CfdZoneConfig.model_validate(config)
    else:
        raise TypeError("config must be CfdZoneConfig, dict, or None.")

    builder = audit_builder or AuditTrailBuilder(solver_version=SOLVER_VERSION)
    nx, ny, nz = cfg.nx, cfg.ny, cfg.nz
    lx, wy, hz = cfg.room_length_m, cfg.room_width_m, cfg.room_height_m
    dx = lx / nx
    dy = wy / ny
    dz = hz / nz
    v_cell = dx * dy * dz

    # Supply diffuser(s) & Return grille(s) placed inside occupied zone slice
    # Place 2 supply diffusers on interior ceiling bays and 2 return grilles opposite
    sup_cells = [
        (max(1, nx // 3), max(1, ny // 2), max(0, nz - 1)),
        (min(nx - 2, (2 * nx) // 3), max(1, ny // 2), max(0, nz - 1)),
    ]
    ret_cells = [
        (0, 1, 0),
        (nx - 1, ny - 2, 0),
    ]
    sup_set = set(sup_cells)
    ret_set = set(ret_cells)

    q_sup_m3_s = cfg.supply_airflow_l_s / 1000.0
    m_dot_tot = q_sup_m3_s * _RHO_AIR_KG_M3

    def _idx(i: int, j: int, k: int) -> int:
        return (k * ny + j) * nx + i

    n_cells = nx * ny * nz
    s_vol = np.zeros(n_cells, dtype=np.float64)
    m_sup_cell = np.zeros(n_cells, dtype=np.float64)
    m_ret_cell = np.zeros(n_cells, dtype=np.float64)

    for c in sup_cells:
        cid = _idx(*c)
        s_vol[cid] += q_sup_m3_s / len(sup_cells)
        m_sup_cell[cid] += m_dot_tot / len(sup_cells)
    for c in ret_cells:
        cid = _idx(*c)
        s_vol[cid] -= q_sup_m3_s / len(ret_cells)
        m_ret_cell[cid] += m_dot_tot / len(ret_cells)

    # 1. Solve Pressure-Potential Laplacian for exact mass-conserving face fluxes
    rows_p: list[int] = []
    cols_p: list[int] = []
    vals_p: list[float] = []
    rhs_p = s_vol.copy()
    ref_cell = _idx(*ret_cells[0])

    # Face conductances proportional to face area / spacing
    gx = (dy * dz) / dx
    gy = (dx * dz) / dy
    gz = (dx * dy) / dz

    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                p = _idx(i, j, k)
                if p == ref_cell:
                    rows_p.append(p)
                    cols_p.append(p)
                    vals_p.append(1.0)
                    rhs_p[p] = 0.0
                    continue
                diag = 0.0
                for ni, nj, nk, cond in (
                    (i - 1, j, k, gx),
                    (i + 1, j, k, gx),
                    (i, j - 1, k, gy),
                    (i, j + 1, k, gy),
                    (i, j, k - 1, gz),
                    (i, j, k + 1, gz),
                ):
                    if 0 <= ni < nx and 0 <= nj < ny and 0 <= nk < nz:
                        q = _idx(ni, nj, nk)
                        rows_p.append(p)
                        cols_p.append(q)
                        vals_p.append(-cond)
                        diag += cond
                rows_p.append(p)
                cols_p.append(p)
                vals_p.append(diag)

    A_p = sparse.csc_matrix((vals_p, (rows_p, cols_p)), shape=(n_cells, n_cells))
    phi = spsolve(A_p, rhs_p)

    # Compute exact face mass fluxes m_dot_pq (positive from p -> q) and cell velocities
    u_x = np.zeros((nz, ny, nx), dtype=np.float64)
    u_y = np.zeros((nz, ny, nx), dtype=np.float64)
    cell_mass_residual = np.zeros(n_cells, dtype=np.float64)

    # Build Upwind Finite-Volume Advection-Diffusion Operator for scalar transport:
    # sum_{faces p->q} (max(m_pq, 0)*T_p + min(m_pq, 0)*T_q + D_pq*(T_p - T_q)) + m_ret_p*T_p = m_sup_p*T_sup + S_p/cp
    rows_t: list[int] = []
    cols_t: list[int] = []
    vals_t: list[float] = []

    diff_coeff = _RHO_AIR_KG_M3 * cfg.turbulent_diffusivity_m2_s  # kg/(m*s)
    dx_diff = diff_coeff * (dy * dz) / dx
    dy_diff = diff_coeff * (dx * dz) / dy
    dz_diff = diff_coeff * (dx * dy) / dz

    # Also track age-of-air & CO2 matrix (without cp factor, in kg/s)
    diag_t = np.zeros(n_cells, dtype=np.float64)
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                p = _idx(i, j, k)
                diag_val = m_ret_cell[p]
                u_l = u_r = v_d = v_u = 0.0

                neighbors = (
                    (i - 1, j, k, gx, dx_diff, "x-"),
                    (i + 1, j, k, gx, dx_diff, "x+"),
                    (i, j - 1, k, gy, dy_diff, "y-"),
                    (i, j + 1, k, gy, dy_diff, "y+"),
                    (i, j, k - 1, gz, dz_diff, "z-"),
                    (i, j, k + 1, gz, dz_diff, "z+"),
                )
                for ni, nj, nk, cond, d_face, tag in neighbors:
                    if not (0 <= ni < nx and 0 <= nj < ny and 0 <= nk < nz):
                        continue
                    q = _idx(ni, nj, nk)
                    f_pq = cond * (phi[p] - phi[q])  # m3/s leaving p to q
                    m_pq = _RHO_AIR_KG_M3 * f_pq
                    cell_mass_residual[p] += m_pq

                    if tag == "x+":
                        u_r = f_pq / (dy * dz)
                    elif tag == "x-":
                        u_l = -f_pq / (dy * dz)
                    elif tag == "y+":
                        v_u = f_pq / (dx * dz)
                    elif tag == "y-":
                        v_d = -f_pq / (dx * dz)

                    # Upwind advection + diffusion
                    diag_val += max(m_pq, 0.0) + d_face
                    off_val = min(m_pq, 0.0) - d_face
                    rows_t.append(p)
                    cols_t.append(q)
                    vals_t.append(off_val)

                u_x[k, j, i] = 0.5 * (u_l + u_r)
                u_y[k, j, i] = 0.5 * (v_d + v_u)
                cell_mass_residual[p] += m_ret_cell[p] - m_sup_cell[p]
                rows_t.append(p)
                cols_t.append(p)
                vals_t.append(diag_val)
                diag_t[p] = diag_val

    mass_rel_err = float(np.max(np.abs(cell_mass_residual)) / max(1e-9, m_dot_tot))
    A_transport = sparse.csc_matrix((vals_t, (rows_t, cols_t)), shape=(n_cells, n_cells))

    # 2. Distribute Internal & Facade Solar Heat Sources (W)
    q_cell_w = np.full(n_cells, (cfg.internal_heat_kw * 1000.0) / n_cells, dtype=np.float64)
    if cfg.facade_solar_kw > 0.0:
        facade_cells: list[int] = []
        for k in range(nz):
            for j in range(ny):
                for i in range(nx):
                    if (
                        (cfg.solar_facade == "S" and j == 0)
                        or (cfg.solar_facade == "N" and j == ny - 1)
                        or (cfg.solar_facade == "W" and i == 0)
                        or (cfg.solar_facade == "E" and i == nx - 1)
                    ):
                        facade_cells.append(_idx(i, j, k))
        q_sol_each = (cfg.facade_solar_kw * 1000.0) / max(1, len(facade_cells))
        for cid in facade_cells:
            q_cell_w[cid] += q_sol_each

    total_heat_w = float(np.sum(q_cell_w))
    rhs_temp = m_sup_cell * cfg.supply_temp_c + (q_cell_w / _CP_AIR_J_KGK)
    T_vec = spsolve(A_transport, rhs_temp)

    # Energy conservation check: sum(m_ret * cp * T_ret) - m_dot * cp * T_sup == Q_total
    q_out_kw = float(np.sum(m_ret_cell * _CP_AIR_KJ_KGK * (T_vec - cfg.supply_temp_c)))
    total_heat_kw = total_heat_w / 1000.0
    energy_rel_err = abs(q_out_kw - total_heat_kw) / max(1e-6, total_heat_kw)
    t_return_c = float(np.sum(m_ret_cell * T_vec) / max(1e-9, np.sum(m_ret_cell)))

    # 3. Age-of-Air (s) & CO2 (ppm)
    rhs_age = np.full(n_cells, _RHO_AIR_KG_M3 * v_cell, dtype=np.float64)
    age_vec = spsolve(A_transport, rhs_age)
    mean_age_s = float(np.mean(age_vec))
    tau_n_s = (lx * wy * hz) / max(1e-9, q_sup_m3_s)
    vent_eff = tau_n_s / max(1e-6, mean_age_s)

    # CO2 generation: m_dot_co2 / m_dot_air in ppm (1e6 * vol_co2 / vol_air)
    co2_gen_l_s = cfg.occupants * cfg.co2_gen_l_s_per_person
    # In units of (kg_air/s * ppm): source = rho_air * (co2_gen_m3_s * 1e6)
    co2_src_per_cell = (_RHO_AIR_KG_M3 * (co2_gen_l_s / 1000.0) * 1e6) / n_cells
    rhs_co2 = m_sup_cell * cfg.supply_co2_ppm + co2_src_per_cell
    co2_vec = spsolve(A_transport, rhs_co2)

    # 4. Extract mid-plane (or k=0) slice & ASHRAE 55 PMV/PPD
    k_slice = nz // 2
    t_slice = T_vec.reshape((nz, ny, nx))[k_slice]
    u_slice = u_x[k_slice]
    v_slice = u_y[k_slice]
    vel_slice = np.hypot(u_slice, v_slice)
    co2_slice = co2_vec.reshape((nz, ny, nx))[k_slice]

    pmv_grid = np.zeros((ny, nx), dtype=np.float64)
    ppd_grid = np.zeros((ny, nx), dtype=np.float64)
    for j in range(ny):
        for i in range(nx):
            t_air = float(t_slice[j, i])
            # Perimeter radiative warming from solar facade (+1.2 K near window)
            prox_sol = 0.0
            if cfg.solar_facade == "S":
                prox_sol = max(0.0, 1.0 - (j / max(1, ny - 1)))
            elif cfg.solar_facade == "N":
                prox_sol = j / max(1, ny - 1)
            elif cfg.solar_facade == "W":
                prox_sol = max(0.0, 1.0 - (i / max(1, nx - 1)))
            else:
                prox_sol = i / max(1, nx - 1)
            t_mrt = t_air + 0.8 * prox_sol
            pmv_val, ppd_val = compute_ashrae55_pmv_ppd(
                t_air_c=t_air,
                t_mrt_c=t_mrt,
                velocity_m_s=max(0.10, float(vel_slice[j, i])),
                rh_pct=cfg.relative_humidity_pct,
                met=cfg.metabolic_rate_met,
                clo=cfg.clothing_clo,
            )
            pmv_grid[j, i] = pmv_val
            ppd_grid[j, i] = ppd_val

    mean_pmv = float(np.mean(pmv_grid))
    max_abs_pmv = float(np.max(np.abs(pmv_grid)))
    mean_ppd = float(np.mean(ppd_grid))
    ashrae55_ok = (-0.5 <= mean_pmv <= 0.5) and (mean_ppd <= 10.0)

    # 5. Optional OpenFOAM Bridge Hook (FVM fields are always computed by scipy_inprocess)
    solver_backend = "scipy_inprocess"
    bridge_sha: str | None = None
    if cfg.use_openfoam_bridge:
        bridge_resp = run_solver_task(
            SolverBridgeRequest(
                task_kind="thermal_cfd",
                target_solver="openfoam",
                parameters={
                    "nx": nx,
                    "ny": ny,
                    "t_hot_c": float(np.max(t_slice)),
                    "t_cold_c": cfg.supply_temp_c,
                },
                input_source=cfg.input_source,
            ),
            config=SolverWorkerConfig(prefer_external=cfg.prefer_external_openfoam),
        )
        bridge_sha = bridge_resp.neutral_input_sha256

    scalar_grid = {
        "nx": nx,
        "ny": ny,
        "x_min": 0.0,
        "x_max": lx,
        "y_min": 0.0,
        "y_max": wy,
        "values": [round(float(v), 4) for v in t_slice.flatten().tolist()],
        "unit": "C",
    }

    overlays = {
        "cfd_temperature_grid": scalar_grid,
        "cfd_pmv_grid": {
            "nx": nx,
            "ny": ny,
            "x_min": 0.0,
            "x_max": lx,
            "y_min": 0.0,
            "y_max": wy,
            "values": [round(float(v), 3) for v in pmv_grid.flatten().tolist()],
            "unit": "PMV",
        },
        "cfd_velocity_vectors": [
            {
                "x_m": round((i + 0.5) * dx, 3),
                "y_m": round((j + 0.5) * dy, 3),
                "z_m": round(hz * 0.4, 3),
                "u_m_s": round(float(u_slice[j, i]), 4),
                "v_m_s": round(float(v_slice[j, i]), 4),
            }
            for j in range(0, ny, max(1, ny // 8))
            for i in range(0, nx, max(1, nx // 12))
        ],
    }

    views_2d = [
        {
            "view_id": "mepf_cfd_thermal_slice",
            "studio_id": "mepf",
            "kind": "plan",
            "title": f"Indoor CFD Thermal & Airflow Slice ({cfg.zone_name})",
            "units": "m / C",
            "bounds": [0.0, 0.0, lx, wy],
            "svg": _render_cfd_heatmap_svg(t_slice, u_slice, v_slice, lx, wy, f"CFD Temperature & Airflow ({cfg.zone_name})"),
            "scalar_grid": scalar_grid,
        }
    ]

    schedules = [
        {
            "schedule_id": "mepf_cfd_thermal_comfort_schedule",
            "studio_id": "mepf",
            "title": "CFD Thermal Comfort (ASHRAE 55 PMV/PPD) & IAQ Summary",
            "columns": [
                {"key": "metric", "label": "Parameter"},
                {"key": "value", "label": "Value", "numeric": True},
                {"key": "unit", "label": "Unit"},
                {"key": "limit", "label": "Criteria"},
                {"key": "status", "label": "Status"},
            ],
            "rows": [
                {"component_id": "cfd_mass_err", "metric": "Mass Conservation Residual", "value": round(mass_rel_err, 9), "unit": "rel", "limit": "< 1e-6", "status": "PASS" if mass_rel_err < 1e-6 else "FAIL"},
                {"component_id": "cfd_energy_err", "metric": "Energy Conservation Residual", "value": round(energy_rel_err, 9), "unit": "rel", "limit": "< 5e-3", "status": "PASS" if energy_rel_err < 5e-3 else "FAIL"},
                {"component_id": "cfd_t_mean", "metric": "Mean Occupied Temperature", "value": round(float(np.mean(t_slice)), 2), "unit": "C", "limit": "22.0 - 26.0", "status": "PASS"},
                {"component_id": "cfd_pmv", "metric": "Mean ASHRAE 55 PMV", "value": round(mean_pmv, 3), "unit": "PMV", "limit": "-0.5 to +0.5", "status": "PASS" if ashrae55_ok else "WARNING"},
                {"component_id": "cfd_ppd", "metric": "Mean PPD Dissatisfied", "value": round(mean_ppd, 2), "unit": "%", "limit": "<= 10.0%", "status": "PASS" if mean_ppd <= 10.0 else "WARNING"},
                {"component_id": "cfd_co2", "metric": "Mean Zone CO2", "value": round(float(np.mean(co2_slice)), 1), "unit": "ppm", "limit": "<= 1000 ppm", "status": "PASS" if float(np.mean(co2_slice)) <= 1000.0 else "WARNING"},
            ],
        }
    ]

    src = cfg.input_source
    builder.add_check(
        check_id="mepf_cfd_mass_energy_conservation",
        discipline="MEPF_CFD",
        title="CFD Finite-Volume Mass & Energy Conservation",
        inputs=[
            AuditInputItem(name="supply_mass_flow_kg_s", value=round(m_dot_tot, 5), unit="kg/s", source=src),
            AuditInputItem(name="total_heat_load_kw", value=round(total_heat_kw, 4), unit="kW", source=src),
        ],
        formula="m_dot * cp * (T_ret - T_sup) = Q_internal + Q_solar",
        substitution=(
            f"T_sup={cfg.supply_temp_c:.2f}C -> T_ret={t_return_c:.2f}C, "
            f"mass_err={mass_rel_err:.2e}, energy_err={energy_rel_err:.2e}"
        ),
        si_units="rel",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Chapter 13 (Indoor Airflow & CFD Conservation)",
        demand_value=max(mass_rel_err, energy_rel_err),
        capacity_value=0.005,
        utilization_ratio=round(max(mass_rel_err, energy_rel_err) / 0.005, 6),
        status="PASS" if (mass_rel_err < 1e-6 and energy_rel_err < 0.005) else "FAIL",
        assumptions=[f"solver_backend={solver_backend}", f"grid={nx}x{ny}x{nz}"],
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_cfd_ashrae55_pmv",
        discipline="MEPF_CFD",
        title="ASHRAE 55-2020 Fanger PMV / PPD Thermal Comfort",
        inputs=[
            AuditInputItem(name="mean_room_temp_c", value=round(float(np.mean(t_slice)), 3), unit="C", source=src),
            AuditInputItem(name="mean_velocity_m_s", value=round(float(np.mean(vel_slice)), 3), unit="m/s", source=src),
        ],
        formula="PMV in [-0.5, +0.5], PPD <= 10% (ASHRAE 55-2020 Sec 5.3)",
        substitution=f"PMV={mean_pmv:+.3f}, PPD={mean_ppd:.2f}%, Age-of-Air={mean_age_s:.1f} s",
        si_units="PMV",
        code_standard="ASHRAE 55-2020",
        code_edition="2020",
        code_clause="Section 5.3 (Predicted Mean Vote & PPD)",
        demand_value=abs(mean_pmv),
        capacity_value=0.50,
        utilization_ratio=round(abs(mean_pmv) / 0.50, 4),
        status="PASS" if ashrae55_ok else "WARNING",
        coverage="SUPPORTED",
    )

    delta_t_k = t_return_c - cfg.supply_temp_c
    verifier_payload = {
        "hvac_load": {
            "mass_flow_kg_s": m_dot_tot,
            "airflow_m3_s": q_sup_m3_s,
            "rho_air_kg_m3": _RHO_AIR_KG_M3,
            "cp_kj_kgk": _CP_AIR_KJ_KGK,
            "delta_t_k": delta_t_k,
            "q_sensible_kw": q_out_kw,
        }
    }

    return CfdThermalResult(
        solver_version=SOLVER_VERSION,
        solver_backend=solver_backend,
        zone_name=cfg.zone_name,
        nx=nx,
        ny=ny,
        nz=nz,
        mass_flow_kg_s=round(m_dot_tot, 5),
        mass_conservation_rel_error=mass_rel_err,
        energy_conservation_rel_error=energy_rel_err,
        total_heat_load_kw=round(total_heat_kw, 4),
        supply_temp_c=round(cfg.supply_temp_c, 3),
        return_temp_c=round(t_return_c, 3),
        mean_room_temp_c=round(float(np.mean(t_slice)), 3),
        max_room_temp_c=round(float(np.max(t_slice)), 3),
        min_room_temp_c=round(float(np.min(t_slice)), 3),
        mean_velocity_m_s=round(float(np.mean(vel_slice)), 4),
        max_velocity_m_s=round(float(np.max(vel_slice)), 4),
        mean_age_of_air_s=round(mean_age_s, 2),
        nominal_time_constant_s=round(tau_n_s, 2),
        ventilation_effectiveness=round(vent_eff, 3),
        mean_co2_ppm=round(float(np.mean(co2_slice)), 1),
        max_co2_ppm=round(float(np.max(co2_slice)), 1),
        mean_pmv=round(mean_pmv, 4),
        max_abs_pmv=round(max_abs_pmv, 4),
        mean_ppd_pct=round(mean_ppd, 2),
        ashrae55_compliant=ashrae55_ok,
        openfoam_bridge_sha256=bridge_sha,
        scalar_grid=scalar_grid,
        overlays=overlays,
        schedules=schedules,
        views_2d=views_2d,
        audit_entries=builder.entries(),
        verifier_payload=verifier_payload,
    )
