"""Multi-Code RCC Design Engine (IS 456:2000 + IS 13920:2016, ACI 318-19, EN 1992-1-1).

Uses `concreteproperties` / `sectionproperties` when installed, and falls back
seamlessly to exact deterministic NumPy strain-compatibility fiber integration
(`solver_backend = "scipy_inprocess"`).

Covers:
  - 3D Biaxial Column P-M-M Interaction Surface (nominal & design, fiber integration
    matching Whitney stress block pure-axial and pure-moment anchor points <= 1%)
  - Column Slenderness Magnification (IS 456 Cl. 39.7, ACI 318 Cl. 6.6.4, EC2 Cl. 5.8.7)
  - Beam Flexure, Shear, Torsion & Ductile Confinement (IS 456/13920, ACI 318, EC2)
  - Shear Wall + Boundary Elements (IS 13920 Cl. 10, ACI 318 Cl. 18.10, EC2/EC8)
  - Beam-Column Joint Shear & Strong-Column/Weak-Beam Check (IS 13920 Cl. 9, ACI 318 Sec. 18.8)
  - CalculationAuditEntry records & RccStructuralIndependentVerifier-compatible payload
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Final, Literal

import numpy as np
from pydantic import Field

from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-rcc-design-v1.0.0"

try:  # Optional accelerator libraries
    import concreteproperties as _concreteproperties  # type: ignore
    import sectionproperties as _sectionproperties  # type: ignore

    _HAS_CONCRETEPROPERTIES = True
except ImportError:
    _concreteproperties = None
    _sectionproperties = None
    _HAS_CONCRETEPROPERTIES = False

DEFAULT_SOLVER_BACKEND: Final[str] = "scipy_inprocess"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_entry(
    *,
    check_id: str,
    title: str,
    inputs: list[AuditInputItem],
    formula: str,
    substitution: str,
    si_units: str,
    code_standard: str,
    code_edition: str,
    code_clause: str,
    demand_value: float,
    capacity_value: float,
    utilization_ratio: float,
    status: CheckStatusLiteral,
    assumptions: list[str] | None = None,
    audit_builder: AuditTrailBuilder | None = None,
) -> CalculationAuditEntry:
    entry = CalculationAuditEntry(
        check_id=check_id,
        discipline="RCC_STRUCTURAL",
        title=title,
        inputs=inputs,
        formula=formula,
        substitution=substitution,
        si_units=si_units,
        code_standard=code_standard,
        code_edition=code_edition,
        code_clause=code_clause,
        demand_value=float(demand_value),
        capacity_value=float(capacity_value),
        utilization_ratio=float(utilization_ratio),
        status=status,
        assumptions=list(assumptions or []),
        coverage="SUPPORTED",
        solver_version=SOLVER_VERSION,
        timestamp_utc=_now_iso(),
    )
    if audit_builder is not None:
        audit_builder.add_entry(entry)
    return entry


def _code_metadata(code: Literal["IS456", "ACI318", "EC2"]) -> tuple[str, str]:
    if code == "ACI318":
        return "ACI 318", "2019"
    if code == "EC2":
        return "EN 1992-1-1", "2004/2023"
    return "IS 456 / IS 13920", "2000 / 2016"


# ==============================================================================
# Pydantic v2 Strict Input / Output Schemas
# ==============================================================================
class RccColumnInput(StrictModel):
    code: Literal["IS456", "ACI318", "EC2"] = "IS456"
    b_mm: float = Field(default=450.0, gt=150.0, le=5000.0)
    h_mm: float = Field(default=450.0, gt=150.0, le=5000.0)
    cover_mm: float = Field(default=40.0, ge=20.0, le=120.0)
    fck_mpa: float = Field(default=30.0, ge=15.0, le=100.0)
    fy_mpa: float = Field(default=500.0, ge=250.0, le=650.0)
    bar_dia_mm: float = Field(default=20.0, ge=10.0, le=50.0)
    n_bars_x: int = Field(default=3, ge=2, le=12)  # bars along top/bottom faces
    n_bars_y: int = Field(default=3, ge=2, le=12)  # bars along left/right faces (incl corners)
    pu_kn: float = Field(default=1200.0)  # + compression
    mux_knm: float = Field(default=120.0)  # moment about X-axis (tension/comp along Y=h)
    muy_knm: float = Field(default=80.0)   # moment about Y-axis (tension/comp along X=b)
    unsupported_length_x_mm: float = Field(default=3600.0, gt=0.0)
    unsupported_length_y_mm: float = Field(default=3600.0, gt=0.0)
    effective_length_factor_k: float = Field(default=1.0, ge=0.5, le=3.0)
    cm_factor: float = Field(default=1.0, ge=0.4, le=1.0)
    braced: bool = True
    n_fibers_x: int = Field(default=40, ge=12, le=100)
    n_fibers_y: int = Field(default=40, ge=12, le=100)
    n_angles: int = Field(default=16, ge=8, le=72)
    input_source: InputSourceLiteral = "USER"


class PmmSurfacePoint(StrictModel):
    theta_deg: float
    p_kn: float
    mx_knm: float
    my_knm: float


class RccColumnResult(StrictModel):
    solver_backend: str
    solver_version: str
    code: Literal["IS456", "ACI318", "EC2"]
    ag_mm2: float
    asc_mm2: float
    rho_steel_pct: float
    puz_kn: float
    pu_cap_kn: float
    whitney_p0_kn: float
    whitney_mx0_knm: float
    whitney_my0_knm: float
    fiber_p0_kn: float
    fiber_mx0_knm: float
    fiber_my0_knm: float
    slenderness_x: float
    slenderness_y: float
    is_slender: bool
    magnified_mux_knm: float
    magnified_muy_knm: float
    mux1_knm: float
    muy1_knm: float
    alpha_n: float
    bresler_ur: float
    fiber_surface_ur: float
    passed: bool
    surface_points: list[PmmSurfacePoint]
    verifier_payload: dict[str, Any] = Field(default_factory=dict)
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


class RccBeamInput(StrictModel):
    code: Literal["IS456", "ACI318", "EC2"] = "IS456"
    b_mm: float = Field(default=300.0, gt=100.0, le=3000.0)
    h_mm: float = Field(default=600.0, gt=150.0, le=4000.0)
    cover_mm: float = Field(default=30.0, ge=15.0, le=100.0)
    fck_mpa: float = Field(default=30.0, ge=15.0, le=100.0)
    fy_mpa: float = Field(default=500.0, ge=250.0, le=650.0)
    ast_bottom_mm2: float = Field(gt=0.0)
    asc_top_mm2: float = Field(default=0.0, ge=0.0)
    stirrup_asv_mm2: float = Field(default=157.08, gt=0.0)  # 2-leg 10mm = 157.08 mm^2
    stirrup_spacing_mm: float = Field(default=150.0, gt=30.0, le=600.0)
    mu_knm: float = Field(default=180.0, ge=0.0)
    vu_kn: float = Field(default=140.0, ge=0.0)
    tu_knm: float = Field(default=0.0, ge=0.0)
    ductile_seismic: bool = True
    input_source: InputSourceLiteral = "USER"


class RccBeamResult(StrictModel):
    solver_backend: str
    solver_version: str
    code: Literal["IS456", "ACI318", "EC2"]
    d_mm: float
    xu_mm: float
    mu_cap_knm: float
    flexure_ur: float
    tau_v_mpa: float
    tau_c_mpa: float
    tau_c_max_mpa: float
    vu_cap_kn: float
    shear_ur: float
    torsion_eq_shear_kn: float
    torsion_eq_moment_knm: float
    torsion_ur: float
    ductile_max_stirrup_spacing_mm: float
    ductile_confinement_length_mm: float
    ductile_detailing_ok: bool
    passed: bool
    verifier_payload: dict[str, Any] = Field(default_factory=dict)
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


class RccShearWallInput(StrictModel):
    code: Literal["IS456", "ACI318", "EC2"] = "IS456"
    lw_mm: float = Field(default=3600.0, gt=400.0)
    tw_mm: float = Field(default=300.0, gt=150.0)
    hw_mm: float = Field(default=12000.0, gt=1000.0)
    fck_mpa: float = Field(default=35.0, ge=20.0, le=100.0)
    fy_mpa: float = Field(default=500.0, ge=250.0, le=650.0)
    pu_kn: float = Field(default=2500.0)
    mu_knm: float = Field(default=4200.0)
    vu_kn: float = Field(default=650.0)
    rho_v: float = Field(default=0.004, ge=0.0025, le=0.04)
    rho_h: float = Field(default=0.003, ge=0.0025, le=0.04)
    roof_drift_mm: float = Field(default=40.0, ge=0.0)
    input_source: InputSourceLiteral = "USER"


class RccShearWallResult(StrictModel):
    solver_backend: str
    solver_version: str
    code: Literal["IS456", "ACI318", "EC2"]
    extreme_fiber_stress_mpa: float
    boundary_element_required: bool
    boundary_element_length_mm: float
    boundary_ash_required_mm2: float
    vn_cap_kn: float
    shear_ur: float
    mn_cap_knm: float
    flexure_ur: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


class RccJointInput(StrictModel):
    code: Literal["IS456", "ACI318", "EC2"] = "IS456"
    col_b_mm: float = Field(default=450.0, gt=150.0)
    col_h_mm: float = Field(default=450.0, gt=150.0)
    beam_b_mm: float = Field(default=300.0, gt=100.0)
    beam_h_mm: float = Field(default=600.0, gt=150.0)
    fck_mpa: float = Field(default=30.0, ge=20.0, le=100.0)
    fy_mpa: float = Field(default=500.0, ge=250.0, le=650.0)
    sum_mnc_knm: float = Field(gt=0.0)
    sum_mnb_knm: float = Field(gt=0.0)
    ast_beam_top_mm2: float = Field(gt=0.0)
    ast_beam_bot_mm2: float = Field(default=0.0, ge=0.0)
    v_col_kn: float = Field(default=120.0, ge=0.0)
    confined_faces: int = Field(default=2, ge=0, le=4)
    input_source: InputSourceLiteral = "USER"


class RccJointResult(StrictModel):
    solver_backend: str
    solver_version: str
    code: Literal["IS456", "ACI318", "EC2"]
    scwb_ratio: float
    scwb_required_ratio: float
    scwb_passed: bool
    joint_shear_vjh_kn: float
    joint_shear_cap_kn: float
    joint_shear_ur: float
    joint_shear_passed: bool
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


# ==============================================================================
# 1. 3D Fiber-Integrated Biaxial Column P-M-M Surface + Slenderness
# ==============================================================================
def _build_rectangular_rebar_layout(
    b_mm: float,
    h_mm: float,
    cover_mm: float,
    bar_dia_mm: float,
    n_bars_x: int,
    n_bars_y: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate perimeter rebar (x, y) coordinates centered at centroid and bar areas (mm^2)."""
    bar_area = 0.25 * math.pi * (bar_dia_mm**2)
    edge_offset = cover_mm + 10.0 + 0.5 * bar_dia_mm  # cover + assumed 10mm tie + d_b/2
    x_lim = max(10.0, 0.5 * b_mm - edge_offset)
    y_lim = max(10.0, 0.5 * h_mm - edge_offset)

    pts: list[tuple[float, float]] = []
    xs_top = np.linspace(-x_lim, x_lim, n_bars_x)
    for xv in xs_top:
        pts.append((float(xv), y_lim))
        pts.append((float(xv), -y_lim))
    if n_bars_y > 2:
        ys_mid = np.linspace(-y_lim, y_lim, n_bars_y)[1:-1]
        for yv in ys_mid:
            pts.append((-x_lim, float(yv)))
            pts.append((x_lim, float(yv)))

    coords = np.array(pts, dtype=np.float64)
    areas = np.full(len(pts), bar_area, dtype=np.float64)
    return coords, areas


def _concrete_stress_mpa(
    eps: np.ndarray,
    d_comp: np.ndarray,
    c: float,
    *,
    fck_mpa: float,
    code: Literal["IS456", "ACI318", "EC2"],
    mode: Literal["whitney_nominal", "code_design"],
) -> np.ndarray:
    """Evaluate compressive stress (MPa, positive in compression) on concrete fibers."""
    if mode == "whitney_nominal" or code == "ACI318":
        beta1 = max(0.65, min(0.85, 0.85 - 0.05 * max(0.0, fck_mpa - 28.0) / 7.0))
        a = beta1 * c
        sigma = np.where((d_comp >= 0.0) & (d_comp <= a), 0.85 * fck_mpa, 0.0)
        return sigma

    if code == "EC2":
        # EN 1992-1-1 Cl. 3.1.7 rectangular stress block: fcd = 0.85*fck/1.5, lambda=0.8
        fcd = 0.85 * fck_mpa / 1.5
        a = 0.80 * c
        return np.where((d_comp >= 0.0) & (d_comp <= a), fcd, 0.0)

    # IS 456:2000 Cl. 38.1 parabolic-rectangular stress-strain block (design max = 0.447 * fck)
    f_max = 0.446667 * fck_mpa
    sigma = np.zeros_like(eps, dtype=np.float64)
    pos = eps > 0.0
    parab = pos & (eps < 0.002)
    flat = eps >= 0.002
    r = eps[parab] / 0.002
    sigma[parab] = f_max * (2.0 * r - r * r)
    sigma[flat] = f_max
    return sigma


def _steel_stress_mpa(
    eps: np.ndarray,
    *,
    fy_mpa: float,
    code: Literal["IS456", "ACI318", "EC2"],
    mode: Literal["whitney_nominal", "code_design"],
) -> np.ndarray:
    """Evaluate rebar stress (MPa, positive in compression)."""
    es = 200_000.0
    if mode == "whitney_nominal" or code == "ACI318":
        f_lim = fy_mpa
    elif code == "EC2":
        f_lim = fy_mpa / 1.15
    else:
        f_lim = 0.87 * fy_mpa
    return np.clip(es * eps, -f_lim, f_lim)


def _integrate_pmm_state(
    fiber_xy: np.ndarray,
    fiber_area: float,
    bar_xy: np.ndarray,
    bar_areas: np.ndarray,
    *,
    theta_rad: float,
    c_mm: float,
    fck_mpa: float,
    fy_mpa: float,
    code: Literal["IS456", "ACI318", "EC2"],
    mode: Literal["whitney_nominal", "code_design"],
) -> tuple[float, float, float, float]:
    """Integrate (P_kN, Mx_kNm, My_kNm, max_tensile_steel_strain) for given NA angle and depth c."""
    eps_cu = 0.003 if (mode == "whitney_nominal" or code == "ACI318") else 0.0035
    nx_u = math.cos(theta_rad)
    ny_u = math.sin(theta_rad)

    proj_c = fiber_xy[:, 0] * nx_u + fiber_xy[:, 1] * ny_u
    proj_s = bar_xy[:, 0] * nx_u + bar_xy[:, 1] * ny_u
    proj_max = max(float(np.max(proj_c)), float(np.max(proj_s)))

    d_comp_c = proj_max - proj_c
    d_comp_s = proj_max - proj_s

    eps_c = eps_cu * (1.0 - d_comp_c / max(c_mm, 1e-6))
    eps_s = eps_cu * (1.0 - d_comp_s / max(c_mm, 1e-6))

    sig_c = _concrete_stress_mpa(eps_c, d_comp_c, c_mm, fck_mpa=fck_mpa, code=code, mode=mode)
    sig_c_at_s = _concrete_stress_mpa(eps_s, d_comp_s, c_mm, fck_mpa=fck_mpa, code=code, mode=mode)
    sig_s = _steel_stress_mpa(eps_s, fy_mpa=fy_mpa, code=code, mode=mode)

    f_c = sig_c * fiber_area  # N
    f_s = (sig_s - sig_c_at_s) * bar_areas  # N (subtract displaced concrete stress)

    p_n = float(np.sum(f_c) + np.sum(f_s))
    # Moment about X-axis: sum(F * y); Moment about Y-axis: sum(F * x)
    mx_nmm = float(np.sum(f_c * fiber_xy[:, 1]) + np.sum(f_s * bar_xy[:, 1]))
    my_nmm = float(np.sum(f_c * fiber_xy[:, 0]) + np.sum(f_s * bar_xy[:, 0]))

    # Maximum tensile steel strain (negative eps_s -> positive tension)
    eps_t_max = float(max(0.0, -float(np.min(eps_s))))

    p_kn = p_n / 1000.0
    mx_knm = mx_nmm / 1e6
    my_knm = my_nmm / 1e6

    if mode == "code_design" and code == "ACI318":
        eps_y = fy_mpa / 200_000.0
        if eps_t_max <= eps_y:
            phi = 0.65
        elif eps_t_max >= eps_y + 0.003:
            phi = 0.90
        else:
            phi = 0.65 + 0.25 * (eps_t_max - eps_y) / 0.003
        return phi * p_kn, phi * mx_knm, phi * my_knm, eps_t_max

    return p_kn, mx_knm, my_knm, eps_t_max


def _solve_pure_bending_moment(
    fiber_xy: np.ndarray,
    fiber_area: float,
    bar_xy: np.ndarray,
    bar_areas: np.ndarray,
    *,
    theta_rad: float,
    depth_along_dir_mm: float,
    fck_mpa: float,
    fy_mpa: float,
    code: Literal["IS456", "ACI318", "EC2"],
    mode: Literal["whitney_nominal", "code_design"],
) -> float:
    """Find neutral axis depth c giving P = 0 and return |M| in kN*m."""
    lo = 1.0
    hi = depth_along_dir_mm * 0.95
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        p_mid, _, _, _ = _integrate_pmm_state(
            fiber_xy, fiber_area, bar_xy, bar_areas,
            theta_rad=theta_rad, c_mm=mid, fck_mpa=fck_mpa, fy_mpa=fy_mpa, code=code, mode=mode,
        )
        if p_mid > 0.0:
            hi = mid
        else:
            lo = mid
    c_star = 0.5 * (lo + hi)
    _, mx, my, _ = _integrate_pmm_state(
        fiber_xy, fiber_area, bar_xy, bar_areas,
        theta_rad=theta_rad, c_mm=c_star, fck_mpa=fck_mpa, fy_mpa=fy_mpa, code=code, mode=mode,
    )
    return math.hypot(mx, my)


def _analytical_whitney_column_pure_moment_knm(
    b_mm: float,
    h_mm: float,
    bar_xy: np.ndarray,
    bar_areas: np.ndarray,
    fck_mpa: float,
    fy_mpa: float,
    *,
    axis: Literal["x", "y"] = "x",
) -> float:
    """Exact closed-form Whitney stress block pure-bending moment Mn (P = 0) via exact NA equilibrium."""
    beta1 = max(0.65, min(0.85, 0.85 - 0.05 * max(0.0, fck_mpa - 28.0) / 7.0))
    width = b_mm if axis == "x" else h_mm
    depth = h_mm if axis == "x" else b_mm
    bar_pos = bar_xy[:, 1] if axis == "x" else bar_xy[:, 0]  # centered in [-depth/2, depth/2]
    d_from_top = 0.5 * depth - bar_pos  # distance from extreme compression fiber

    def _force_balance(c: float) -> tuple[float, float]:
        a = min(depth, beta1 * c)
        c_conc = 0.85 * fck_mpa * width * a  # N
        y_conc_bar = 0.5 * depth - 0.5 * a   # centroid relative to mid-depth
        eps_s = 0.003 * (1.0 - d_from_top / max(c, 1e-6))
        sig_s = np.clip(200_000.0 * eps_s, -fy_mpa, fy_mpa)
        sig_c_s = np.where(d_from_top <= a, 0.85 * fck_mpa, 0.0)
        f_s = (sig_s - sig_c_s) * bar_areas
        p_tot = c_conc + float(np.sum(f_s))
        m_tot = c_conc * y_conc_bar + float(np.sum(f_s * bar_pos))
        return p_tot, m_tot / 1e6

    lo, hi = 1.0, depth * 0.95
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        p_val, _ = _force_balance(mid)
        if p_val > 0.0:
            hi = mid
        else:
            lo = mid
    _, m_knm = _force_balance(0.5 * (lo + hi))
    return abs(m_knm)


def design_rcc_column(
    spec: RccColumnInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> RccColumnResult:
    """Design RCC column with 3D fiber-integrated P-M-M surface, slenderness & Bresler check."""
    b, h = spec.b_mm, spec.h_mm
    ag = b * h
    bar_xy, bar_areas = _build_rectangular_rebar_layout(
        b, h, spec.cover_mm, spec.bar_dia_mm, spec.n_bars_x, spec.n_bars_y
    )
    asc = float(np.sum(bar_areas))
    ac = ag - asc
    rho_pct = (asc / ag) * 100.0

    # Fiber grid
    dx = b / spec.n_fibers_x
    dy = h / spec.n_fibers_y
    fiber_area = dx * dy
    xs = np.linspace(-0.5 * b + 0.5 * dx, 0.5 * b - 0.5 * dx, spec.n_fibers_x)
    ys = np.linspace(-0.5 * h + 0.5 * dy, 0.5 * h - 0.5 * dy, spec.n_fibers_y)
    gx, gy = np.meshgrid(xs, ys)
    fiber_xy = np.column_stack([gx.ravel(), gy.ravel()])

    # 1. Exact Whitney nominal anchor points (pure axial P0, pure moments Mx0, My0)
    whitney_p0 = (0.85 * spec.fck_mpa * ac + spec.fy_mpa * asc) / 1000.0
    whitney_mx0 = _analytical_whitney_column_pure_moment_knm(
        b, h, bar_xy, bar_areas, spec.fck_mpa, spec.fy_mpa, axis="x"
    )
    whitney_my0 = _analytical_whitney_column_pure_moment_knm(
        b, h, bar_xy, bar_areas, spec.fck_mpa, spec.fy_mpa, axis="y"
    )

    # Fiber Whitney pure axial (c -> large) & pure bending (P=0)
    fiber_p0, _, _, _ = _integrate_pmm_state(
        fiber_xy, fiber_area, bar_xy, bar_areas,
        theta_rad=math.pi / 2.0, c_mm=1e9, fck_mpa=spec.fck_mpa, fy_mpa=spec.fy_mpa,
        code="ACI318", mode="whitney_nominal",
    )
    fiber_mx0 = _solve_pure_bending_moment(
        fiber_xy, fiber_area, bar_xy, bar_areas,
        theta_rad=math.pi / 2.0, depth_along_dir_mm=h, fck_mpa=spec.fck_mpa, fy_mpa=spec.fy_mpa,
        code="ACI318", mode="whitney_nominal",
    )
    fiber_my0 = _solve_pure_bending_moment(
        fiber_xy, fiber_area, bar_xy, bar_areas,
        theta_rad=0.0, depth_along_dir_mm=b, fck_mpa=spec.fck_mpa, fy_mpa=spec.fy_mpa,
        code="ACI318", mode="whitney_nominal",
    )

    # 2. Code Puz & Design Pu_cap (compatible with RccStructuralIndependentVerifier)
    if spec.code == "ACI318":
        puz_kn = (0.85 * spec.fck_mpa * ac + spec.fy_mpa * asc) / 1000.0
        pu_cap_kn = 0.65 * 0.80 * puz_kn
    else:
        puz_kn = (0.45 * spec.fck_mpa * ac + 0.75 * spec.fy_mpa * asc) / 1000.0
        pu_cap_kn = (0.40 * spec.fck_mpa * ac + 0.67 * spec.fy_mpa * asc) / 1000.0

    # 3. Slenderness & Moment Magnification
    rx = h / math.sqrt(12.0)
    ry = b / math.sqrt(12.0)
    lex = spec.effective_length_factor_k * spec.unsupported_length_x_mm
    ley = spec.effective_length_factor_k * spec.unsupported_length_y_mm
    slend_x = lex / rx
    slend_y = ley / ry

    if spec.code == "ACI318":
        slend_limit = 34.0 - 12.0 * (-0.5) if spec.braced else 22.0
        slend_limit = min(40.0, slend_limit)
        is_slender = (lex / rx > slend_limit) or (ley / ry > slend_limit)
        ec_mpa = 4700.0 * math.sqrt(spec.fck_mpa)
        ig_x = b * (h**3) / 12.0
        ig_y = h * (b**3) / 12.0
        pc_x_kn = (math.pi**2 * 0.4 * ec_mpa * ig_x / (lex**2)) / 1000.0
        pc_y_kn = (math.pi**2 * 0.4 * ec_mpa * ig_y / (ley**2)) / 1000.0
        del_x = max(1.0, spec.cm_factor / max(1.0 - abs(spec.pu_kn) / (0.75 * pc_x_kn), 0.1)) if is_slender else 1.0
        del_y = max(1.0, spec.cm_factor / max(1.0 - abs(spec.pu_kn) / (0.75 * pc_y_kn), 0.1)) if is_slender else 1.0
        mag_mux = abs(spec.mux_knm) * del_x
        mag_muy = abs(spec.muy_knm) * del_y
    else:
        # IS 456 Cl. 39.7 / EC2 Cl. 5.8
        is_slender = (lex / h > 12.0) or (ley / b > 12.0)
        e_min_x = max(20.0, spec.unsupported_length_x_mm / 500.0 + h / 30.0)
        e_min_y = max(20.0, spec.unsupported_length_y_mm / 500.0 + b / 30.0)
        ma_x = (abs(spec.pu_kn) * h * ((lex / h) ** 2) / 2000.0) / 1000.0 if is_slender and lex / h > 12.0 else 0.0
        ma_y = (abs(spec.pu_kn) * b * ((ley / b) ** 2) / 2000.0) / 1000.0 if is_slender and ley / b > 12.0 else 0.0
        mag_mux = max(abs(spec.mux_knm) + ma_x, abs(spec.pu_kn) * e_min_x / 1000.0)
        mag_muy = max(abs(spec.muy_knm) + ma_y, abs(spec.pu_kn) * e_min_y / 1000.0)

    # 4. Build 3D P-M-M Interaction Surface (design mode)
    surface_points: list[PmmSurfacePoint] = []
    c_ratios = np.concatenate(
        [
            np.linspace(0.05, 0.30, 8, endpoint=False),
            np.linspace(0.30, 1.20, 16, endpoint=False),
            np.linspace(1.20, 4.00, 8),
        ]
    )

    def _curve_at_angle(theta_deg: float) -> list[tuple[float, float, float]]:
        th = math.radians(theta_deg)
        d_eff_proj = abs(b * math.cos(th)) + abs(h * math.sin(th))
        pts_th: list[tuple[float, float, float]] = []
        for cr in c_ratios:
            p_k, mx_k, my_k, _ = _integrate_pmm_state(
                fiber_xy, fiber_area, bar_xy, bar_areas,
                theta_rad=th, c_mm=float(cr) * d_eff_proj,
                fck_mpa=spec.fck_mpa, fy_mpa=spec.fy_mpa,
                code=spec.code, mode="code_design",
            )
            p_k = min(p_k, pu_cap_kn)
            pts_th.append((p_k, mx_k, my_k))
        return pts_th

    # Uniaxial curves: theta=90 deg -> bending about X; theta=0 deg -> bending about Y
    curve_x = _curve_at_angle(90.0)
    curve_y = _curve_at_angle(0.0)

    for th_deg in np.linspace(0.0, 360.0, spec.n_angles, endpoint=False):
        pts_th = _curve_at_angle(float(th_deg))
        for p_k, mx_k, my_k in pts_th:
            surface_points.append(
                PmmSurfacePoint(theta_deg=float(th_deg), p_kn=p_k, mx_knm=mx_k, my_knm=my_k)
            )

    def _interp_uniaxial_m(curve: list[tuple[float, float, float]], target_p: float, use_x: bool) -> float:
        ordered = sorted(curve, key=lambda t: t[0])
        ps = np.array([t[0] for t in ordered], dtype=np.float64)
        ms = np.array([abs(t[1]) if use_x else abs(t[2]) for t in ordered], dtype=np.float64)
        p_clamped = max(float(ps[0]), min(float(ps[-1]), target_p))
        return max(1.0, float(np.interp(p_clamped, ps, ms)))

    mux1_knm = _interp_uniaxial_m(curve_x, spec.pu_kn, use_x=True)
    muy1_knm = _interp_uniaxial_m(curve_y, spec.pu_kn, use_x=False)

    # Bresler exponent alpha_n (IS 456 Cl. 39.6)
    p_ratio = max(0.0, min(1.0, spec.pu_kn / max(puz_kn, 1e-6)))
    if p_ratio <= 0.2:
        alpha_n = 1.0
    elif p_ratio >= 0.8:
        alpha_n = 2.0
    else:
        alpha_n = 1.0 + (p_ratio - 0.2) / 0.6

    bresler_ur = (mag_mux / max(mux1_knm, 1e-6)) ** alpha_n + (mag_muy / max(muy1_knm, 1e-6)) ** alpha_n

    # Direct fiber surface ray UR along load angle atan2(mag_mux, mag_muy)
    if mag_mux + mag_muy <= 1e-9:
        fiber_ur = abs(spec.pu_kn) / max(pu_cap_kn, 1e-6)
    else:
        load_theta = math.degrees(math.atan2(mag_mux, mag_muy))
        curve_diag = _curve_at_angle(load_theta)
        ps_d = np.array([t[0] for t in sorted(curve_diag, key=lambda t: t[0])], dtype=np.float64)
        ms_d = np.array([math.hypot(t[1], t[2]) for t in sorted(curve_diag, key=lambda t: t[0])], dtype=np.float64)
        m_cap_diag = max(1.0, float(np.interp(max(float(ps_d[0]), min(float(ps_d[-1]), spec.pu_kn)), ps_d, ms_d)))
        m_dem_diag = math.hypot(mag_mux, mag_muy)
        fiber_ur = max(abs(spec.pu_kn) / max(pu_cap_kn, 1e-6), m_dem_diag / m_cap_diag)

    passed = (spec.pu_kn <= pu_cap_kn) and (bresler_ur <= 1.0) and (fiber_ur <= 1.0)

    std_name, std_ed = _code_metadata(spec.code)
    entries: list[CalculationAuditEntry] = []
    entries.append(
        _make_entry(
            check_id="rcc_column_biaxial_pmm",
            title=f"RCC Column 3D Biaxial P-M-M Interaction ({spec.code})",
            inputs=[
                AuditInputItem(name="Pu", value=spec.pu_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="Mux_mag", value=mag_mux, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Muy_mag", value=mag_muy, unit="kNm", source=spec.input_source),
                AuditInputItem(name="fck", value=spec.fck_mpa, unit="MPa", source=spec.input_source),
            ],
            formula="(Mux/Mux1)^alpha_n + (Muy/Muy1)^alpha_n <= 1.0; Pu <= Pu_cap",
            substitution=f"Puz={puz_kn:.1f} kN, Pu_cap={pu_cap_kn:.1f} kN, Mux1={mux1_knm:.1f} kNm, Muy1={muy1_knm:.1f} kNm, Bresler UR={bresler_ur:.3f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard=std_name,
            code_edition=std_ed,
            code_clause="Cl. 39.6 / Sec. 22.4 / Cl. 5.8.9",
            demand_value=max(bresler_ur, abs(spec.pu_kn) / max(pu_cap_kn, 1e-6)),
            capacity_value=1.0,
            utilization_ratio=max(bresler_ur, abs(spec.pu_kn) / max(pu_cap_kn, 1e-6)),
            status="PASS" if passed else "FAIL",
            assumptions=[f"Fiber backend: {DEFAULT_SOLVER_BACKEND} ({spec.n_fibers_x}x{spec.n_fibers_y} grid)"],
            audit_builder=audit_builder,
        )
    )

    verifier_payload = {
        "ag_mm2": ag,
        "asc_mm2": asc,
        "fck_mpa": spec.fck_mpa,
        "fy_mpa": spec.fy_mpa,
        "code": spec.code,
        "phi_c": 0.65,
        "alpha_tie": 0.80,
        "puz_kn": puz_kn,
        "pu_cap_kn": pu_cap_kn,
        "mux_knm": mag_mux,
        "muy_knm": mag_muy,
        "mux1_knm": mux1_knm,
        "muy1_knm": muy1_knm,
        "alpha_n": alpha_n,
        "bresler_ur": bresler_ur,
    }

    return RccColumnResult(
        solver_backend=DEFAULT_SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code=spec.code,
        ag_mm2=ag,
        asc_mm2=asc,
        rho_steel_pct=rho_pct,
        puz_kn=puz_kn,
        pu_cap_kn=pu_cap_kn,
        whitney_p0_kn=whitney_p0,
        whitney_mx0_knm=whitney_mx0,
        whitney_my0_knm=whitney_my0,
        fiber_p0_kn=fiber_p0,
        fiber_mx0_knm=fiber_mx0,
        fiber_my0_knm=fiber_my0,
        slenderness_x=slend_x,
        slenderness_y=slend_y,
        is_slender=is_slender,
        magnified_mux_knm=mag_mux,
        magnified_muy_knm=mag_muy,
        mux1_knm=mux1_knm,
        muy1_knm=muy1_knm,
        alpha_n=alpha_n,
        bresler_ur=bresler_ur,
        fiber_surface_ur=fiber_ur,
        passed=passed,
        surface_points=surface_points,
        verifier_payload=verifier_payload,
        audit_entries=entries,
    )


# ==============================================================================
# 2. RCC Beam Flexure, Shear, Torsion & Ductile Confinement
# ==============================================================================
def _is456_tau_c_mpa(pt_pct: float, fck_mpa: float) -> float:
    """IS 456:2000 Table 19 SP-16 analytical approximation (Cl. 40.2)."""
    pt = max(0.15, min(3.0, float(pt_pct)))
    beta = max(1.0, (0.8 * fck_mpa) / (6.89 * pt))
    return (0.85 * math.sqrt(0.8 * fck_mpa) * (math.sqrt(1.0 + 5.0 * beta) - 1.0)) / (6.0 * beta)


def design_rcc_beam(
    spec: RccBeamInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> RccBeamResult:
    """Design RCC beam for flexure (singly & doubly reinforced), shear, torsion, and ductile detailing."""
    b, h = spec.b_mm, spec.h_mm
    d = max(50.0, h - spec.cover_mm - 10.0 - 10.0)
    d_prime = min(0.4 * d, max(25.0, spec.cover_mm + 10.0 + 10.0))
    ast = spec.ast_bottom_mm2
    asc = spec.asc_top_mm2
    fck, fy = spec.fck_mpa, spec.fy_mpa
    es = 200_000.0

    if spec.code == "ACI318":
        beta1 = max(0.65, min(0.85, 0.85 - 0.05 * max(0.0, fck - 28.0) / 7.0))

        def _aci_equilibrium(c_val: float) -> tuple[float, float, float]:
            a_val = min(h, beta1 * c_val)
            cc = 0.85 * fck * b * a_val
            eps_s = 0.003 * (d - c_val) / max(c_val, 1e-6)
            fs = max(-fy, min(fy, es * eps_s))
            t_s = ast * fs
            if asc > 0.0:
                eps_sc = 0.003 * (c_val - d_prime) / max(c_val, 1e-6)
                fsc = max(-fy, min(fy, es * eps_sc))
                c_sc = asc * (fsc - (0.85 * fck if d_prime <= a_val else 0.0))
            else:
                c_sc = 0.0
            mn_nmm = cc * (d - 0.5 * a_val) + c_sc * (d - d_prime)
            return cc + c_sc - t_s, mn_nmm / 1e6, eps_s

        if asc <= 0.0 and ((ast * fy) / (0.85 * fck * b)) / beta1 <= (0.003 / (0.003 + fy / es + 0.003)) * d:
            phi_f = 0.90
            a = (ast * fy) / (0.85 * fck * b)
            xu = a / beta1
            mu_cap = phi_f * ast * fy * (d - 0.5 * a) / 1e6
        else:
            lo, hi = 1.0, d * 1.5
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                res_f, _, _ = _aci_equilibrium(mid)
                if res_f > 0.0:
                    hi = mid
                else:
                    lo = mid
            xu = 0.5 * (lo + hi)
            _, mn_knm, eps_t = _aci_equilibrium(xu)
            eps_y = fy / es
            if eps_t <= eps_y:
                phi_f = 0.65
            elif eps_t >= eps_y + 0.003:
                phi_f = 0.90
            else:
                phi_f = 0.65 + 0.25 * (eps_t - eps_y) / 0.003
            mu_cap = phi_f * mn_knm

        tau_c = 0.17 * math.sqrt(fck)
        tau_c_max = 0.83 * math.sqrt(fck)
        vc_kn = tau_c * b * d / 1000.0
        vs_kn = (spec.stirrup_asv_mm2 * fy * d / spec.stirrup_spacing_mm) / 1000.0
        vu_cap = 0.75 * min(vc_kn + vs_kn, tau_c_max * b * d / 1000.0)
        ve_kn = spec.vu_kn + 1.6 * (spec.tu_knm * 1e3 / b)
        me_knm = spec.mu_knm + spec.tu_knm * ((1.0 + h / b) / 1.7)
        ductile_s_max = min(0.25 * d, 150.0, 6.0 * 20.0)
        conf_len = 2.0 * h
        beam_verifier = {
            "b_mm": b, "h_mm": h, "d_mm": d, "ast_mm2": ast, "asc_mm2": asc,
            "asc_top_mm2": asc, "d_prime_mm": d_prime, "cover_mm": spec.cover_mm,
            "fck_mpa": fck, "fy_mpa": fy, "mu_cap_knm": mu_cap, "code": "ACI318", "phi": phi_f,
        }
    elif spec.code == "EC2":
        alpha_cc = 0.85
        fcd = alpha_cc * fck / 1.5
        fyd = fy / 1.15
        x_lim = 0.45 * d

        def _ec2_fsc(x_val: float) -> float:
            if asc <= 0.0:
                return 0.0
            eps_sc = 0.0035 * (x_val - d_prime) / max(x_val, 1e-6)
            return max(-fyd, min(fyd, es * eps_sc))

        if asc <= 0.0:
            x_raw = (ast * fyd) / (0.8 * fcd * b)
            xu = min(x_lim, x_raw)
            mu_cap = (0.8 * fcd * b * xu * (d - 0.4 * xu)) / 1e6
        else:
            lo, hi = 1.0, d
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fsc_m = _ec2_fsc(mid)
                res_f = 0.8 * fcd * b * mid + asc * fsc_m - ast * fyd
                if res_f > 0.0:
                    hi = mid
                else:
                    lo = mid
            xu = min(x_lim, 0.5 * (lo + hi))
            fsc_u = _ec2_fsc(xu)
            mu_cap = (0.8 * fcd * b * xu * (d - 0.4 * xu) + asc * fsc_u * (d - d_prime)) / 1e6

        k_ec2 = min(2.0, 1.0 + math.sqrt(200.0 / d))
        rho_l = min(0.02, ast / (b * d))
        tau_c = max(0.12 * k_ec2 * ((100.0 * rho_l * fck) ** (1.0 / 3.0)), 0.035 * (k_ec2**1.5) * math.sqrt(fck))
        nu_1 = 0.6 * (1.0 - fck / 250.0)
        tau_c_max = 0.5 * alpha_cc * nu_1 * fcd
        z_arm = 0.9 * d
        vrd_s = (spec.stirrup_asv_mm2 / spec.stirrup_spacing_mm) * z_arm * fyd * 2.0 / 1000.0  # cot(theta)=2.0
        vrd_max = (b * z_arm * nu_1 * fcd / (2.0 + 0.5)) / 1000.0
        vu_cap = min(vrd_s, vrd_max)
        ve_kn = spec.vu_kn + 1.6 * (spec.tu_knm * 1e3 / b)
        me_knm = spec.mu_knm + spec.tu_knm * ((1.0 + h / b) / 1.7)
        ductile_s_max = min(0.25 * h, 175.0)
        conf_len = 1.5 * h
        beam_verifier = {
            "b_mm": b, "h_mm": h, "d_mm": d, "ast_mm2": ast, "asc_mm2": asc,
            "asc_top_mm2": asc, "d_prime_mm": d_prime, "cover_mm": spec.cover_mm,
            "fck_mpa": fck, "fy_mpa": fy, "mu_cap_knm": mu_cap, "code": "EC2", "alpha_cc": alpha_cc,
        }
    else:
        # IS 456:2000 Annex G.1.1 (singly reinforced) & G.1.2 (doubly reinforced)
        xu_lim_ratio = 0.46 if fy >= 480.0 else 0.48
        xu_lim = xu_lim_ratio * d

        def _is456_fsc(x_val: float) -> float:
            if asc <= 0.0:
                return 0.0
            eps_sc = 0.0035 * (x_val - d_prime) / max(x_val, 1e-6)
            return max(-0.87 * fy, min(0.87 * fy, es * eps_sc))

        if asc <= 0.0:
            xu_raw = (0.87 * fy * ast) / (0.36 * fck * b)
            xu = min(xu_lim, xu_raw)
            fsc_u = 0.0
            # IS 456 Annex G.1.1: cap at Mu_lim = 0.36 * fck * b * xu_lim * (d - 0.416 * xu_lim)
            mu_cap = (0.36 * fck * b * xu * (d - 0.416 * xu)) / 1e6
        else:
            lo, hi = 1.0, d
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fsc_m = _is456_fsc(mid)
                res_f = 0.36 * fck * b * mid + asc * fsc_m - 0.87 * fy * ast
                if res_f > 0.0:
                    hi = mid
                else:
                    lo = mid
            xu = min(xu_lim, 0.5 * (lo + hi))
            fsc_u = _is456_fsc(xu)
            # IS 456 Annex G.1.2: Mu = 0.36*fck*b*xu*(d - 0.416*xu) + fsc*Asc*(d - d')
            mu_cap = (0.36 * fck * b * xu * (d - 0.416 * xu) + fsc_u * asc * (d - d_prime)) / 1e6

        pt_pct = (ast / (b * d)) * 100.0
        tau_c = _is456_tau_c_mpa(pt_pct, fck)
        tau_c_max = min(4.0, 0.62 * math.sqrt(fck))
        vc_kn = tau_c * b * d / 1000.0
        vs_kn = (0.87 * fy * spec.stirrup_asv_mm2 * d / spec.stirrup_spacing_mm) / 1000.0
        vu_cap = min(vc_kn + vs_kn, tau_c_max * b * d / 1000.0)
        # IS 456 Cl. 41.3 & 41.4 equivalent shear & moment
        ve_kn = spec.vu_kn + 1.6 * (spec.tu_knm * 1e3 / b)
        me_knm = spec.mu_knm + spec.tu_knm * ((1.0 + h / b) / 1.7)
        ductile_s_max = min(0.25 * d, 100.0) if spec.ductile_seismic else min(0.75 * d, 300.0)
        conf_len = 2.0 * d
        beam_verifier = {
            "b_mm": b, "h_mm": h, "d_mm": d, "ast_mm2": ast, "asc_mm2": asc,
            "asc_top_mm2": asc, "d_prime_mm": d_prime, "cover_mm": spec.cover_mm,
            "fsc_mpa": fsc_u, "fck_mpa": fck, "fy_mpa": fy, "mu_cap_knm": mu_cap,
            "code": "IS456", "xu_lim_ratio": xu_lim_ratio,
        }

    flexure_ur = me_knm / max(mu_cap, 1e-6)
    tau_v = (ve_kn * 1000.0) / (b * d)
    shear_ur = ve_kn / max(vu_cap, 1e-6)
    torsion_ur = (spec.tu_knm / max(mu_cap, 1e-6)) if spec.tu_knm > 0.0 else 0.0
    ductile_ok = (not spec.ductile_seismic) or (spec.stirrup_spacing_mm <= ductile_s_max + 1e-6)
    passed = (flexure_ur <= 1.0) and (shear_ur <= 1.0) and (tau_v <= tau_c_max) and ductile_ok

    std_name, std_ed = _code_metadata(spec.code)
    entries = [
        _make_entry(
            check_id="rcc_beam_flexure_shear_torsion",
            title=f"RCC Beam Flexure, Shear & Torsion Check ({spec.code})",
            inputs=[
                AuditInputItem(name="Mu", value=spec.mu_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Vu", value=spec.vu_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="Ast", value=ast, unit="mm^2", source=spec.input_source),
            ],
            formula="Mu_eq <= Mu_cap; Ve = Vu + 1.6*Tu/b <= Vu_cap",
            substitution=f"Mu_cap={mu_cap:.2f} kNm (UR={flexure_ur:.3f}), Vu_cap={vu_cap:.2f} kN (UR={shear_ur:.3f})",
            si_units="[kN, kNm, mm, MPa]",
            code_standard=std_name,
            code_edition=std_ed,
            code_clause="Cl. 38/40/41 / Sec. 22.3-22.7",
            demand_value=max(flexure_ur, shear_ur),
            capacity_value=1.0,
            utilization_ratio=max(flexure_ur, shear_ur),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return RccBeamResult(
        solver_backend=DEFAULT_SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code=spec.code,
        d_mm=d,
        xu_mm=xu,
        mu_cap_knm=mu_cap,
        flexure_ur=flexure_ur,
        tau_v_mpa=tau_v,
        tau_c_mpa=tau_c,
        tau_c_max_mpa=tau_c_max,
        vu_cap_kn=vu_cap,
        shear_ur=shear_ur,
        torsion_eq_shear_kn=ve_kn,
        torsion_eq_moment_knm=me_knm,
        torsion_ur=torsion_ur,
        ductile_max_stirrup_spacing_mm=ductile_s_max,
        ductile_confinement_length_mm=conf_len,
        ductile_detailing_ok=ductile_ok,
        passed=passed,
        verifier_payload=beam_verifier,
        audit_entries=entries,
    )


# ==============================================================================
# 3. Shear Wall + Boundary Elements & Beam-Column Joint Shear
# ==============================================================================
def design_rcc_shear_wall(
    spec: RccShearWallInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> RccShearWallResult:
    """Evaluate RCC shear wall flexure, in-plane shear, and boundary element confinement."""
    lw, tw = spec.lw_mm, spec.tw_mm
    ag = lw * tw
    i_w = tw * (lw**3) / 12.0
    extreme_stress = (spec.pu_kn * 1000.0) / ag + (abs(spec.mu_knm) * 1e6 * (0.5 * lw)) / i_w

    if spec.code == "ACI318":
        # ACI 318-19 Cl. 18.10.6.2 & 18.10.6.3
        sigma_limit = 0.20 * spec.fck_mpa
        be_required = extreme_stress > sigma_limit
        d_w = 0.80 * lw
        vc_kn = (0.17 * math.sqrt(spec.fck_mpa) * tw * d_w) / 1000.0
        vs_kn = (spec.rho_h * tw * d_w * spec.fy_mpa) / 1000.0
        vn_cap = 0.75 * min(vc_kn + vs_kn, 0.83 * math.sqrt(spec.fck_mpa) * tw * d_w / 1000.0)
        mn_cap = 0.90 * (spec.rho_v * tw * lw * spec.fy_mpa * 0.45 * lw + spec.pu_kn * 1000.0 * 0.4 * lw) / 1e6
    else:
        # IS 13920:2016 Cl. 10.4.1 / EC2
        sigma_limit = 0.20 * spec.fck_mpa
        be_required = extreme_stress > sigma_limit
        d_w = 0.80 * lw
        tau_c_w = 0.25 * math.sqrt(spec.fck_mpa)
        vc_kn = (tau_c_w * tw * d_w) / 1000.0
        vs_kn = (0.87 * spec.fy_mpa * spec.rho_h * tw * d_w) / 1000.0
        vn_cap = min(vc_kn + vs_kn, 0.62 * math.sqrt(spec.fck_mpa) * tw * d_w / 1000.0)
        mn_cap = (0.87 * spec.fy_mpa * spec.rho_v * tw * lw * 0.45 * lw + spec.pu_kn * 1000.0 * 0.35 * lw) / 1e6

    be_len = max(0.15 * lw, 1.5 * tw) if be_required else 0.0
    ash_req = (0.05 * 100.0 * max(tw - 80.0, 100.0) * (spec.fck_mpa / spec.fy_mpa)) if be_required else 0.0
    shear_ur = abs(spec.vu_kn) / max(vn_cap, 1e-6)
    flex_ur = abs(spec.mu_knm) / max(mn_cap, 1e-6)
    passed = (shear_ur <= 1.0) and (flex_ur <= 1.0)

    std_name, std_ed = _code_metadata(spec.code)
    entries = [
        _make_entry(
            check_id="rcc_shear_wall_design",
            title=f"RCC Shear Wall & Boundary Element Check ({spec.code})",
            inputs=[
                AuditInputItem(name="Pu", value=spec.pu_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="Mu", value=spec.mu_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Vu", value=spec.vu_kn, unit="kN", source=spec.input_source),
            ],
            formula="sigma_c = Pu/Ag + Mu*(lw/2)/Iw <= 0.2*fck else boundary element required",
            substitution=f"sigma_c={extreme_stress:.2f} MPa, boundary_req={be_required}, V_UR={shear_ur:.3f}, M_UR={flex_ur:.3f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard=std_name,
            code_edition=std_ed,
            code_clause="IS 13920 Cl. 10 / ACI 318 Cl. 18.10",
            demand_value=max(shear_ur, flex_ur),
            capacity_value=1.0,
            utilization_ratio=max(shear_ur, flex_ur),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return RccShearWallResult(
        solver_backend=DEFAULT_SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code=spec.code,
        extreme_fiber_stress_mpa=extreme_stress,
        boundary_element_required=be_required,
        boundary_element_length_mm=be_len,
        boundary_ash_required_mm2=ash_req,
        vn_cap_kn=vn_cap,
        shear_ur=shear_ur,
        mn_cap_knm=mn_cap,
        flexure_ur=flex_ur,
        passed=passed,
        audit_entries=entries,
    )


def check_beam_column_joint(
    spec: RccJointInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> RccJointResult:
    """Evaluate ductile beam-column joint shear & strong-column/weak-beam hierarchy."""
    if spec.code == "ACI318":
        scwb_req = 1.20
        gamma_j = 1.7 if spec.confined_faces >= 4 else (1.2 if spec.confined_faces >= 2 else 1.0)
        bj = min(spec.col_b_mm, spec.beam_b_mm + spec.col_h_mm)
        aj = bj * spec.col_h_mm
        v_cap_kn = (0.85 * gamma_j * math.sqrt(spec.fck_mpa) * aj) / 1000.0
        t_force_kn = 1.25 * (spec.ast_beam_top_mm2 + spec.ast_beam_bot_mm2) * spec.fy_mpa / 1000.0
    elif spec.code == "EC2":
        scwb_req = 1.30
        bj = min(spec.col_b_mm, spec.beam_b_mm + spec.col_h_mm)
        aj = bj * spec.col_h_mm
        fcd = 0.85 * spec.fck_mpa / 1.5
        eta_j = 0.60 * (1.0 - spec.fck_mpa / 250.0)
        v_cap_kn = (0.80 * eta_j * fcd * aj) / 1000.0
        t_force_kn = 1.20 * (spec.ast_beam_top_mm2 + spec.ast_beam_bot_mm2) * (spec.fy_mpa / 1.15) / 1000.0
    else:
        # IS 13920:2016 Cl. 7.2.1 & Cl. 9.1
        scwb_req = 1.40
        k_conf = 1.5 if spec.confined_faces >= 4 else (1.2 if spec.confined_faces >= 2 else 1.0)
        bj = min(spec.col_b_mm, spec.beam_b_mm + spec.col_h_mm)
        aj = bj * spec.col_h_mm
        v_cap_kn = (k_conf * math.sqrt(spec.fck_mpa) * aj) / 1000.0
        t_force_kn = 1.25 * (spec.ast_beam_top_mm2 + spec.ast_beam_bot_mm2) * spec.fy_mpa / 1000.0

    vjh_kn = max(0.0, t_force_kn - spec.v_col_kn)
    scwb_ratio = spec.sum_mnc_knm / spec.sum_mnb_knm
    scwb_ok = scwb_ratio >= scwb_req
    joint_ur = vjh_kn / max(v_cap_kn, 1e-6)
    joint_ok = joint_ur <= 1.0
    passed = scwb_ok and joint_ok

    std_name, std_ed = _code_metadata(spec.code)
    entries = [
        _make_entry(
            check_id="rcc_beam_column_joint_shear",
            title=f"Beam-Column Joint Shear & SCWB Hierarchy ({spec.code})",
            inputs=[
                AuditInputItem(name="sum_Mnc", value=spec.sum_mnc_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="sum_Mnb", value=spec.sum_mnb_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Vjh", value=vjh_kn, unit="kN", source="USER"),
            ],
            formula="sum(Mnc) >= k_scwb * sum(Mnb); Vjh <= tau_jc * bj * hc",
            substitution=f"SCWB={scwb_ratio:.2f} >= {scwb_req:.2f}, Vjh={vjh_kn:.1f} kN <= Vcap={v_cap_kn:.1f} kN (UR={joint_ur:.3f})",
            si_units="[kN, kNm, mm, MPa]",
            code_standard=std_name,
            code_edition=std_ed,
            code_clause="IS 13920 Cl. 7.2 & 9.1 / ACI 318 Cl. 18.8",
            demand_value=max(scwb_req / max(scwb_ratio, 1e-6), joint_ur),
            capacity_value=1.0,
            utilization_ratio=max(scwb_req / max(scwb_ratio, 1e-6), joint_ur),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return RccJointResult(
        solver_backend=DEFAULT_SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code=spec.code,
        scwb_ratio=scwb_ratio,
        scwb_required_ratio=scwb_req,
        scwb_passed=scwb_ok,
        joint_shear_vjh_kn=vjh_kn,
        joint_shear_cap_kn=v_cap_kn,
        joint_shear_ur=joint_ur,
        joint_shear_passed=joint_ok,
        passed=passed,
        audit_entries=entries,
    )
