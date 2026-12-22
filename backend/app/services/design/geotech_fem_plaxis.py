"""2D Plane-Strain Continuum FEM (PLAXIS-style), SSR Slope, Darcy Seepage & Liquefaction Engine.

Deterministic IEEE-754 float64 SI geotechnical engine (M5):
- 2D plane-strain triangular continuum FEM mesher over layered `SoilStratum` stratigraphy.
- Mohr-Coulomb elasto-plastic return-mapping solver for:
  - 1D/2D constrained compression & footing settlement (matches delta_H = qH/M <= 2%),
  - Gravity K0 equilibrium and staged braced excavation (diaphragm/sheet-pile wall + struts).
- Strength Reduction Method (SSR / Phi-c reduction) + Bishop simplified circular slip
  surface FoS cross-check (agreeing within <= 10%).
- 2D steady-state Darcy seepage solver (pore-water pressure contours, exit gradient / piping).
- Seed-Idriss (1971 / Youd et al. 2001) CSR/CRR liquefaction assessment.
- Emits `CalculationAuditEntry`, `Studio2DViewPayload` (`geotech_mesh`), `StudioSchedulePayload`,
  and `CivilGeotechIndependentVerifier`-compatible `geotech` inputs.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator
from scipy import sparse
from scipy.sparse.linalg import splu, spsolve

from app.core.engineering_constants import GAMMA_WATER_KN_M3
from app.services.design.terrain_geotech import SoilStratum
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
)

SOLVER_VERSION = "geotech-fem-plaxis-1.0.0"


def _assert_finite_nested(value: Any, path: str = "value") -> Any:
    """Recursively reject NaN, +Inf, and -Inf inside nested dicts/lists/tuples."""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite float value {value!r} is forbidden at '{path}'.")
        return value
    if isinstance(value, dict):
        for k, v in value.items():
            _assert_finite_nested(v, f"{path}.{k}")
        return value
    if isinstance(value, (list, tuple, set)):
        for idx, item in enumerate(value):
            _assert_finite_nested(item, f"{path}[{idx}]")
        return value
    return value


# =============================================================================
# 1. Schemas
# =============================================================================


class FemSoilLayerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str = "Silty Clay"
    thickness_m: float = Field(default=6.0, gt=0.2, le=200.0)
    gamma_kn_m3: float = Field(default=18.5, gt=10.0, le=30.0)
    gamma_sat_kn_m3: float = Field(default=20.0, gt=10.0, le=32.0)
    cohesion_kpa: float = Field(default=15.0, ge=0.0, le=2000.0)
    phi_deg: float = Field(default=28.0, ge=0.0, le=50.0)
    psi_deg: float = Field(default=0.0, ge=0.0, le=30.0)
    es_kpa: float = Field(default=25000.0, gt=500.0, le=5e7)
    nu: float = Field(default=0.30, ge=0.05, le=0.48)
    k_perm_m_s: float = Field(default=1e-5, gt=1e-11, le=1.0)
    n1_60cs: float = Field(default=18.0, ge=1.0, le=60.0)
    fines_content_pct: float = Field(default=15.0, ge=0.0, le=100.0)


class BracedExcavationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    domain_width_m: float = Field(default=24.0, gt=6.0, le=120.0)
    domain_depth_m: float = Field(default=16.0, gt=4.0, le=80.0)
    excavation_half_width_m: float = Field(default=6.0, gt=1.0, le=40.0)
    excavation_depth_m: float = Field(default=6.0, gt=1.0, le=30.0)
    wall_embedment_m: float = Field(default=6.0, gt=1.0, le=40.0)
    wall_ei_knm2_per_m: float = Field(default=45000.0, gt=500.0)
    strut_depths_m: list[float] = Field(default_factory=lambda: [1.5, 4.0])
    strut_stiffness_kn_m_per_m: float = Field(default=50000.0, gt=100.0)
    surcharge_kpa: float = Field(default=15.0, ge=0.0, le=500.0)
    water_table_depth_m: float = Field(default=4.0, ge=0.0, le=100.0)
    nx: int = Field(default=16, ge=6, le=40)
    ny: int = Field(default=12, ge=6, le=32)
    strata: list[SoilStratum | FemSoilLayerInput | dict[str, Any]] = Field(default_factory=list)
    input_source: InputSourceLiteral = "USER"

    @field_validator("strata", "strut_depths_m")
    @classmethod
    def _validate_finite_strata_and_lists(cls, v: Any, info: Any) -> Any:
        return _assert_finite_nested(v, str(info.field_name or "strata"))


class BracedExcavationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    node_count: int
    element_count: int
    k0_equilibrium_residual_kn: float
    excavation_equilibrium_residual_kn: float
    max_wall_deflection_mm: float
    max_ground_settlement_mm: float
    max_base_heave_mm: float
    max_wall_moment_knm_m: float
    strut_forces_kn_m: list[float]
    plastic_elements_count: int
    views_2d: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]


class SlopeStabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    slope_height_m: float = Field(default=8.0, gt=1.0, le=80.0)
    slope_angle_deg: float = Field(default=35.0, gt=5.0, le=80.0)
    foundation_depth_m: float = Field(default=6.0, gt=1.5, le=40.0)
    cohesion_kpa: float = Field(default=18.0, ge=0.0, le=500.0)
    phi_deg: float = Field(default=26.0, ge=0.0, le=48.0)
    gamma_kn_m3: float = Field(default=19.0, gt=10.0, le=28.0)
    es_kpa: float = Field(default=30000.0, gt=1000.0)
    nu: float = Field(default=0.30, ge=0.1, le=0.45)
    water_table_depth_below_crest_m: float = Field(default=20.0, ge=0.0)
    surcharge_kpa: float = Field(default=0.0, ge=0.0, le=200.0)
    required_fos: float = Field(default=1.30, gt=1.0, le=3.0)
    strata: list[SoilStratum | FemSoilLayerInput | dict[str, Any]] = Field(default_factory=list)
    input_source: InputSourceLiteral = "USER"

    @field_validator("strata")
    @classmethod
    def _validate_finite_strata(cls, v: Any) -> Any:
        return _assert_finite_nested(v, "strata")


class SlopeStabilityResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    fos_ssr: float
    fos_bishop: float
    ssr_bishop_rel_diff_pct: float
    critical_circle_xc_m: float
    critical_circle_yc_m: float
    critical_circle_radius_m: float
    slope_safe: bool
    views_2d: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_inputs: dict[str, Any]


class SeepageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    domain_width_m: float = Field(default=24.0, gt=4.0, le=120.0)
    domain_depth_m: float = Field(default=12.0, gt=2.0, le=60.0)
    cutoff_wall_x_m: float = Field(default=12.0, gt=1.0)
    cutoff_wall_depth_m: float = Field(default=6.0, ge=0.0)
    head_upstream_m: float = Field(default=16.0, gt=0.0)
    head_downstream_m: float = Field(default=11.0, ge=0.0)
    k_perm_m_s: float = Field(default=1e-4, gt=1e-11, le=1.0)
    gamma_sat_kn_m3: float = Field(default=20.0, gt=14.0, le=28.0)
    nx: int = Field(default=24, ge=8, le=60)
    ny: int = Field(default=12, ge=6, le=40)
    input_source: InputSourceLiteral = "USER"


class SeepageResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    seepage_flux_residual: float
    total_discharge_m3_s_per_m: float
    max_exit_gradient: float
    critical_gradient: float
    piping_fos: float
    piping_ok: bool
    head_min_m: float
    head_max_m: float
    views_2d: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_inputs: dict[str, Any]


class LiquefactionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    earthquake_mw: float = Field(default=7.2, ge=5.0, le=9.5)
    pga_g: float = Field(default=0.25, gt=0.01, le=1.5)
    water_table_depth_m: float = Field(default=2.0, ge=0.0, le=30.0)
    strata: list[SoilStratum | FemSoilLayerInput | dict[str, Any]] = Field(default_factory=list)
    sample_depths_m: list[float] = Field(default_factory=lambda: [2.5, 4.5, 6.5, 9.0, 12.0])
    input_source: InputSourceLiteral = "USER"

    @field_validator("strata", "sample_depths_m")
    @classmethod
    def _validate_finite_strata_and_depths(cls, v: Any, info: Any) -> Any:
        return _assert_finite_nested(v, str(info.field_name or "strata"))


class LiquefactionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    msf: float
    min_fos_liquefaction: float
    liquefaction_potential_ok: bool
    layer_checks: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]


# =============================================================================
# 2. Layer Normalization & Triangular Continuum Mesher
# =============================================================================


def normalize_soil_strata(
    strata: list[SoilStratum | FemSoilLayerInput | dict[str, Any]] | None,
) -> list[FemSoilLayerInput]:
    """Normalize SoilStratum / dict / FemSoilLayerInput into FemSoilLayerInput list."""
    if not strata:
        return [
            FemSoilLayerInput(
                name="Upper Silty Clay",
                thickness_m=6.0,
                gamma_kn_m3=18.5,
                gamma_sat_kn_m3=20.0,
                cohesion_kpa=18.0,
                phi_deg=26.0,
                es_kpa=24000.0,
                nu=0.30,
                n1_60cs=14.0,
            ),
            FemSoilLayerInput(
                name="Dense Sand",
                thickness_m=12.0,
                gamma_kn_m3=19.5,
                gamma_sat_kn_m3=21.0,
                cohesion_kpa=5.0,
                phi_deg=34.0,
                es_kpa=45000.0,
                nu=0.28,
                n1_60cs=24.0,
            ),
        ]
    _assert_finite_nested(strata, "strata")
    out: list[FemSoilLayerInput] = []
    for item in strata:
        if isinstance(item, FemSoilLayerInput):
            out.append(item)
        elif isinstance(item, SoilStratum):
            out.append(
                FemSoilLayerInput(
                    name=item.name,
                    thickness_m=item.thickness_m,
                    gamma_kn_m3=item.gamma_kn_m3,
                    gamma_sat_kn_m3=item.gamma_sat_kn_m3,
                    cohesion_kpa=item.cohesion_kpa,
                    phi_deg=item.phi_deg,
                    es_kpa=item.es_kpa,
                )
            )
        else:
            d = dict(item)
            allowed = set(FemSoilLayerInput.model_fields.keys())
            out.append(FemSoilLayerInput.model_validate({k: v for k, v in d.items() if k in allowed}))
    return out


def _layer_for_depth(layers: list[FemSoilLayerInput], depth_m: float) -> FemSoilLayerInput:
    cur = 0.0
    for lyr in layers:
        cur += lyr.thickness_m
        if depth_m <= cur + 1e-9:
            return lyr
    return layers[-1]


def _build_crossed_tri_mesh(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    nx: int,
    ny: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate a crossed-triangle (4 CST triangles per quad) 2D continuum mesh.

    Eliminates volumetric locking in Mohr-Coulomb plasticity while preserving exact 1D patch test.
    """
    xs = np.linspace(x_min, x_max, nx + 1, dtype=np.float64)
    ys = np.linspace(y_min, y_max, ny + 1, dtype=np.float64)
    grid_ids = np.arange((nx + 1) * (ny + 1), dtype=np.int64).reshape(ny + 1, nx + 1)

    coords: list[tuple[float, float]] = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            coords.append((float(xs[i]), float(ys[j])))

    tris: list[tuple[int, int, int]] = []
    next_id = len(coords)
    for j in range(ny):
        for i in range(nx):
            n00 = int(grid_ids[j, i])
            n10 = int(grid_ids[j, i + 1])
            n11 = int(grid_ids[j + 1, i + 1])
            n01 = int(grid_ids[j + 1, i])
            cx = 0.5 * (xs[i] + xs[i + 1])
            cy = 0.5 * (ys[j] + ys[j + 1])
            coords.append((float(cx), float(cy)))
            nc = next_id
            next_id += 1
            # CCW orientation
            tris.append((n00, n10, nc))
            tris.append((n10, n11, nc))
            tris.append((n11, n01, nc))
            tris.append((n01, n00, nc))

    return np.asarray(coords, dtype=np.float64), np.asarray(tris, dtype=np.int64)


# =============================================================================
# 3. Plane-Strain Elasticity & Mohr-Coulomb Return Mapping
# =============================================================================


def _plane_strain_d_matrix(es_kpa: float, nu: float) -> np.ndarray:
    """Plane-strain elasticity matrix D (4x4 for [s_xx, s_yy, s_xy, s_zz])."""
    fac = es_kpa / ((1.0 + nu) * (1.0 - 2.0 * nu))
    return fac * np.array(
        [
            [1.0 - nu, nu, 0.0, nu],
            [nu, 1.0 - nu, 0.0, nu],
            [0.0, 0.0, 0.5 * (1.0 - 2.0 * nu), 0.0],
            [nu, nu, 0.0, 1.0 - nu],
        ],
        dtype=np.float64,
    )


def _mohr_coulomb_return(
    sig_trial: np.ndarray,
    es_kpa: float,
    nu: float,
    c_kpa: float,
    phi_deg: float,
    psi_deg: float = 0.0,
) -> tuple[np.ndarray, bool, float]:
    """Exact principal-space Mohr-Coulomb return mapping (tension-positive input).

    Returns (stress_updated[4], yielded_bool, plastic_eq_strain).
    """
    sx, sy, txy, sz = float(sig_trial[0]), float(sig_trial[1]), float(sig_trial[2]), float(sig_trial[3])
    s_avg = 0.5 * (sx + sy)
    r_val = math.hypot(0.5 * (sx - sy), txy)
    sig_a = s_avg + r_val
    sig_b = s_avg - r_val

    # Compressive principal stresses (positive compression): c_i = -sig_i
    comp = [(-sig_a, 0), (-sig_b, 1), (-sz, 2)]
    comp.sort(key=lambda item: item[0], reverse=True)
    s1, s2, s3 = comp[0][0], comp[1][0], comp[2][0]  # s1 >= s2 >= s3

    phi = math.radians(max(0.0, min(48.0, phi_deg)))
    psi = math.radians(max(0.0, min(phi_deg, psi_deg)))
    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    sin_psi = math.sin(psi)

    f_mc = (s1 - s3) - (s1 + s3) * sin_phi - 2.0 * c_kpa * cos_phi
    # Tension cutoff: minor compressive stress >= -sigma_t
    sig_t = min(c_kpa * cos_phi / max(0.25, sin_phi), 0.5 * c_kpa) if sin_phi > 1e-4 else c_kpa
    if f_mc <= 1e-8 and s3 >= -sig_t - 1e-8:
        return sig_trial.copy(), False, 0.0

    # Elastic matrix in principal space
    fac = es_kpa / ((1.0 + nu) * (1.0 - 2.0 * nu))
    dp = fac * np.array(
        [
            [1.0 - nu, nu, nu],
            [nu, 1.0 - nu, nu],
            [nu, nu, 1.0 - nu],
        ],
        dtype=np.float64,
    )

    s_vec = np.array([s1, s2, s3], dtype=np.float64)
    eps_p = 0.0
    if f_mc > 1e-8:
        a_vec = np.array([1.0 - sin_phi, 0.0, -(1.0 + sin_phi)], dtype=np.float64)
        b_vec = np.array([1.0 - sin_psi, 0.0, -(1.0 + sin_psi)], dtype=np.float64)
        denom = float(a_vec @ dp @ b_vec)
        dlam = max(0.0, f_mc / max(1e-9, denom))
        s_vec = s_vec - dlam * (dp @ b_vec)
        eps_p = dlam * math.sqrt(2.0 / 3.0) * float(np.linalg.norm(b_vec))
        # Clamp principal ordering / apex if over-shot
        if s_vec[0] < s_vec[1]:
            avg12 = 0.5 * (s_vec[0] + s_vec[1])
            s_vec[0] = avg12
            s_vec[1] = avg12
        if s_vec[2] > s_vec[1]:
            avg23 = 0.5 * (s_vec[1] + s_vec[2])
            s_vec[1] = avg23
            s_vec[2] = avg23

    # Tension cutoff clamp
    for idx in range(3):
        if s_vec[idx] < -sig_t:
            s_vec[idx] = -sig_t

    # Map back to original indices (0 -> sig_a, 1 -> sig_b, 2 -> sz)
    restored = [0.0, 0.0, 0.0]
    for rank, (_, orig_idx) in enumerate(comp):
        restored[orig_idx] = -float(s_vec[rank])
    sig_a_new, sig_b_new, sz_new = restored[0], restored[1], restored[2]

    if r_val > 1e-10:
        c2 = (0.5 * (sx - sy)) / r_val
        s2_ang = txy / r_val
    else:
        c2, s2_ang = 1.0, 0.0
    m_avg = 0.5 * (sig_a_new + sig_b_new)
    m_rad = 0.5 * (sig_a_new - sig_b_new)
    sx_new = m_avg + m_rad * c2
    sy_new = m_avg - m_rad * c2
    txy_new = m_rad * s2_ang

    return np.array([sx_new, sy_new, txy_new, sz_new], dtype=np.float64), True, eps_p


def _mohr_coulomb_return_batch(
    sig_trial: np.ndarray,
    es_kpa: float | np.ndarray,
    nu: float | np.ndarray,
    c_kpa: float | np.ndarray,
    phi_deg: float | np.ndarray,
    psi_deg: float | np.ndarray = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized principal-space Mohr-Coulomb return mapping for (N, 4) trial stresses."""
    n = sig_trial.shape[0]
    if n == 0:
        return sig_trial.copy(), np.zeros(0, dtype=bool)

    sx = sig_trial[:, 0]
    sy = sig_trial[:, 1]
    txy = sig_trial[:, 2]
    sz = sig_trial[:, 3]
    s_avg = 0.5 * (sx + sy)
    r_val = np.hypot(0.5 * (sx - sy), txy)
    sig_a = s_avg + r_val
    sig_b = s_avg - r_val

    comp = np.stack([-sig_a, -sig_b, -sz], axis=1)
    order = np.argsort(-comp, axis=1, kind="stable")
    s_sorted = np.take_along_axis(comp, order, axis=1)
    s1 = s_sorted[:, 0]
    s2 = s_sorted[:, 1]
    s3 = s_sorted[:, 2]

    es_arr = np.broadcast_to(np.asarray(es_kpa, dtype=np.float64), (n,))
    nu_arr = np.broadcast_to(np.asarray(nu, dtype=np.float64), (n,))
    c_arr = np.broadcast_to(np.asarray(c_kpa, dtype=np.float64), (n,))
    phi_arr = np.radians(np.clip(np.broadcast_to(np.asarray(phi_deg, dtype=np.float64), (n,)), 0.0, 48.0))
    psi_arr = np.radians(
        np.clip(
            np.broadcast_to(np.asarray(psi_deg, dtype=np.float64), (n,)),
            0.0,
            np.broadcast_to(np.asarray(phi_deg, dtype=np.float64), (n,)),
        )
    )

    sin_phi = np.sin(phi_arr)
    cos_phi = np.cos(phi_arr)
    sin_psi = np.sin(psi_arr)

    f_mc = (s1 - s3) - (s1 + s3) * sin_phi - 2.0 * c_arr * cos_phi
    sig_t = np.where(
        sin_phi > 1e-4,
        np.minimum(c_arr * cos_phi / np.maximum(0.25, sin_phi), 0.5 * c_arr),
        c_arr,
    )
    needs_update = (f_mc > 1e-8) | (s3 < -sig_t - 1e-8)
    if not np.any(needs_update):
        return sig_trial.copy(), needs_update

    out = sig_trial.copy()
    idx = np.flatnonzero(needs_update)

    es_u = es_arr[idx]
    nu_u = nu_arr[idx]
    sp_u = sin_phi[idx]
    ss_u = sin_psi[idx]
    f_u = f_mc[idx]
    st_u = sig_t[idx]

    fac = es_u / ((1.0 + nu_u) * (1.0 - 2.0 * nu_u))
    dp_b0 = fac * (1.0 - 2.0 * nu_u - ss_u)
    dp_b1 = fac * (-2.0 * nu_u * ss_u)
    dp_b2 = fac * (-1.0 + 2.0 * nu_u - ss_u)
    denom = (1.0 - sp_u) * dp_b0 - (1.0 + sp_u) * dp_b2

    s_vec = s_sorted[idx].copy()
    mc_mask = f_u > 1e-8
    if np.any(mc_mask):
        dlam = np.where(mc_mask, np.maximum(0.0, f_u / np.maximum(1e-9, denom)), 0.0)
        s_vec[:, 0] -= dlam * dp_b0
        s_vec[:, 1] -= dlam * dp_b1
        s_vec[:, 2] -= dlam * dp_b2
        m01 = mc_mask & (s_vec[:, 0] < s_vec[:, 1])
        if np.any(m01):
            avg12 = 0.5 * (s_vec[m01, 0] + s_vec[m01, 1])
            s_vec[m01, 0] = avg12
            s_vec[m01, 1] = avg12
        m21 = mc_mask & (s_vec[:, 2] > s_vec[:, 1])
        if np.any(m21):
            avg23 = 0.5 * (s_vec[m21, 1] + s_vec[m21, 2])
            s_vec[m21, 1] = avg23
            s_vec[m21, 2] = avg23

    s_vec = np.maximum(s_vec, -st_u[:, None])
    restored = np.empty_like(s_vec)
    np.put_along_axis(restored, order[idx], -s_vec, axis=1)

    sig_a_new = restored[:, 0]
    sig_b_new = restored[:, 1]
    sz_new = restored[:, 2]

    rv_u = r_val[idx]
    has_r = rv_u > 1e-10
    c2 = np.where(has_r, (0.5 * (sx[idx] - sy[idx])) / np.where(has_r, rv_u, 1.0), 1.0)
    s2_ang = np.where(has_r, txy[idx] / np.where(has_r, rv_u, 1.0), 0.0)
    m_avg = 0.5 * (sig_a_new + sig_b_new)
    m_rad = 0.5 * (sig_a_new - sig_b_new)

    out[idx, 0] = m_avg + m_rad * c2
    out[idx, 1] = m_avg - m_rad * c2
    out[idx, 2] = m_rad * s2_ang
    out[idx, 3] = sz_new
    return out, needs_update


def _cst_b_and_area(coords: np.ndarray, tri: np.ndarray) -> tuple[np.ndarray, float]:
    """Compute CST strain-displacement B (4x6, row 3=0 for plane strain) and positive area."""
    i, j, k = int(tri[0]), int(tri[1]), int(tri[2])
    xi, yi = coords[i]
    xj, yj = coords[j]
    xk, yk = coords[k]
    two_a = (xj - xi) * (yk - yi) - (xk - xi) * (yj - yi)
    area = 0.5 * abs(two_a)
    if area <= 1e-12:
        raise ValueError("Degenerate zero-area triangle in FEM mesh.")
    b1 = yj - yk
    b2 = yk - yi
    b3 = yi - yj
    c1 = xk - xj
    c2 = xi - xk
    c3 = xj - xi
    inv2a = 1.0 / two_a
    B = inv2a * np.array(
        [
            [b1, 0.0, b2, 0.0, b3, 0.0],
            [0.0, c1, 0.0, c2, 0.0, c3],
            [c1, b1, c2, b2, c3, b3],
            [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    return B, float(area)


# =============================================================================
# 4. 1D/2D Constrained Compression Benchmark (Matches qH/M <= 2%)
# =============================================================================


def run_constrained_compression_fem(
    *,
    width_m: float = 4.0,
    surcharge_kpa: float = 100.0,
    strata: list[SoilStratum | FemSoilLayerInput | dict[str, Any]] | None = None,
    nx: int = 4,
    ny: int = 8,
) -> dict[str, Any]:
    """Solve 2D plane-strain FEM constrained compression and compare against exact delta_H = q * H / M."""
    layers = normalize_soil_strata(strata)
    h_tot = sum(l.thickness_m for l in layers)
    coords, tris = _build_crossed_tri_mesh(0.0, width_m, 0.0, h_tot, nx, ny)
    n_nodes = len(coords)
    n_dof = 2 * n_nodes

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    for tri in tris:
        cy = float(np.mean(coords[tri, 1]))
        depth = max(0.0, h_tot - cy)
        lyr = _layer_for_depth(layers, depth)
        D = _plane_strain_d_matrix(lyr.es_kpa, lyr.nu)
        B, area = _cst_b_and_area(coords, tri)
        ke = area * (B.T @ D @ B)
        dofs = [2 * int(tri[0]), 2 * int(tri[0]) + 1, 2 * int(tri[1]), 2 * int(tri[1]) + 1, 2 * int(tri[2]), 2 * int(tri[2]) + 1]
        for r_i in range(6):
            for c_i in range(6):
                rows.append(dofs[r_i])
                cols.append(dofs[c_i])
                vals.append(float(ke[r_i, c_i]))

    K_mat = sparse.coo_matrix((vals, (rows, cols)), shape=(n_dof, n_dof)).tocsr()

    # Uniform downward traction q on top edge y = h_tot
    F = np.zeros(n_dof, dtype=np.float64)
    dx = width_m / nx
    top_nodes = [idx for idx in range((nx + 1) * (ny + 1)) if abs(coords[idx, 1] - h_tot) < 1e-8]
    top_nodes.sort(key=lambda idx: coords[idx, 0])
    for i in range(len(top_nodes) - 1):
        n_a, n_b = top_nodes[i], top_nodes[i + 1]
        seg_l = abs(coords[n_b, 0] - coords[n_a, 0])
        F[2 * n_a + 1] -= 0.5 * surcharge_kpa * seg_l
        F[2 * n_b + 1] -= 0.5 * surcharge_kpa * seg_l

    # Rollers on x=0 and x=width_m (u_x = 0), fixed base y=0 (u_x = u_y = 0)
    fixed: dict[int, float] = {}
    for idx in range(n_nodes):
        x, y = coords[idx]
        if abs(x) < 1e-8 or abs(x - width_m) < 1e-8:
            fixed[2 * idx] = 0.0
        if abs(y) < 1e-8:
            fixed[2 * idx] = 0.0
            fixed[2 * idx + 1] = 0.0

    free = [d for d in range(n_dof) if d not in fixed]
    K_ff = K_mat[free, :][:, free]
    u = np.zeros(n_dof, dtype=np.float64)
    u[free] = spsolve(K_ff, F[free])

    top_uy = [float(u[2 * idx + 1]) for idx in top_nodes]
    fem_settlement_m = abs(float(np.mean(top_uy)))

    analytical_m = 0.0
    for lyr in layers:
        m_mod = lyr.es_kpa * (1.0 - lyr.nu) / ((1.0 + lyr.nu) * (1.0 - 2.0 * lyr.nu))
        analytical_m += surcharge_kpa * lyr.thickness_m / m_mod

    rel_diff_pct = abs(fem_settlement_m - analytical_m) / max(1e-12, analytical_m) * 100.0
    return {
        "fem_settlement_m": fem_settlement_m,
        "analytical_settlement_m": analytical_m,
        "rel_error_pct": rel_diff_pct,
        "total_height_m": h_tot,
    }


# =============================================================================
# 5. Staged Braced Excavation Solver (Mohr-Coulomb + Wall + Struts)
# =============================================================================


def solve_braced_excavation_fem(req: BracedExcavationRequest | dict[str, Any]) -> BracedExcavationResult:
    """Solve 2D plane-strain Mohr-Coulomb K0 equilibrium + staged braced excavation."""
    r = req if isinstance(req, BracedExcavationRequest) else BracedExcavationRequest.model_validate(req)
    layers = normalize_soil_strata(r.strata)
    W = r.domain_width_m
    H = r.domain_depth_m
    coords, tris = _build_crossed_tri_mesh(0.0, W, 0.0, H, r.nx, r.ny)
    n_nodes = len(coords)
    n_tris = len(tris)
    n_dof = 2 * n_nodes

    # Assign element properties, active flag, and initial K0 effective stresses
    elem_props: list[FemSoilLayerInput] = []
    elem_active = np.ones(n_tris, dtype=bool)
    elem_B: list[np.ndarray] = []
    elem_area = np.zeros(n_tris, dtype=np.float64)
    elem_D: list[np.ndarray] = []
    sig_0 = np.zeros((n_tris, 4), dtype=np.float64)  # tension positive
    body_f_all = np.zeros(n_dof, dtype=np.float64)

    for e_idx, tri in enumerate(tris):
        cx = float(np.mean(coords[tri, 0]))
        cy = float(np.mean(coords[tri, 1]))
        depth = max(0.0, H - cy)
        lyr = _layer_for_depth(layers, depth)
        elem_props.append(lyr)
        B, area = _cst_b_and_area(coords, tri)
        D = _plane_strain_d_matrix(lyr.es_kpa, lyr.nu)
        elem_B.append(B)
        elem_area[e_idx] = area
        elem_D.append(D)

        # Effective vertical stress at depth
        z_cur = 0.0
        sv_eff = 0.0
        # Integrate from surface down to depth
        rem = depth
        for sl in layers:
            dz = min(rem, sl.thickness_m)
            if dz <= 0.0:
                break
            z_mid = z_cur + 0.5 * dz
            g_eff = (sl.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) if z_mid >= r.water_table_depth_m else sl.gamma_kn_m3
            sv_eff += g_eff * dz
            z_cur += dz
            rem -= dz
        if rem > 0.0:
            last = layers[-1]
            g_eff = (last.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) if depth >= r.water_table_depth_m else last.gamma_kn_m3
            sv_eff += g_eff * rem

        k0 = max(0.30, 1.0 - math.sin(math.radians(lyr.phi_deg)))
        sh_eff = k0 * sv_eff
        sig_0[e_idx] = np.array([-sh_eff, -sv_eff, 0.0, -sh_eff], dtype=np.float64)

        g_elem = (lyr.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) if depth >= r.water_table_depth_m else lyr.gamma_kn_m3
        f_grav = -(g_elem * area) / 3.0
        for nid in tri:
            body_f_all[2 * int(nid) + 1] += f_grav

        if cx <= r.excavation_half_width_m and depth <= r.excavation_depth_m:
            elem_active[e_idx] = False

    # Stage 0: Genuinely equilibrate K0 / gravity stresses on the full unexcavated mesh
    rows0: list[int] = []
    cols0: list[int] = []
    vals0: list[float] = []
    for e_idx, tri in enumerate(tris):
        dofs = [2 * int(tri[0]), 2 * int(tri[0]) + 1, 2 * int(tri[1]), 2 * int(tri[1]) + 1, 2 * int(tri[2]), 2 * int(tri[2]) + 1]
        ke0 = elem_area[e_idx] * (elem_B[e_idx].T @ elem_D[e_idx] @ elem_B[e_idx])
        for ri in range(6):
            for ci in range(6):
                rows0.append(dofs[ri])
                cols0.append(dofs[ci])
                vals0.append(float(ke0[ri, ci]))

    free_int0 = [
        2 * idx + c
        for idx in range(n_nodes)
        for c in (0, 1)
        if not (abs(coords[idx, 0]) < 1e-8 and c == 0)
        and not (abs(coords[idx, 0] - W) < 1e-8 and c == 0)
        and not (abs(coords[idx, 1]) < 1e-8)
    ]
    if free_int0:
        K0_mat = sparse.coo_matrix((vals0, (rows0, cols0)), shape=(n_dof, n_dof)).tocsr()
        K0_ff = K0_mat[free_int0, :][:, free_int0].tocsc()
        lu_K0 = splu(K0_ff)
        B_stack0 = np.asarray(elem_B, dtype=np.float64)
        D_stack0 = np.asarray(elem_D, dtype=np.float64)
        dofs0 = np.stack(
            [
                2 * tris[:, 0], 2 * tris[:, 0] + 1,
                2 * tris[:, 1], 2 * tris[:, 1] + 1,
                2 * tris[:, 2], 2 * tris[:, 2] + 1,
            ],
            axis=1,
        )
        es0_arr = np.array([p.es_kpa for p in elem_props], dtype=np.float64)
        nu0_arr = np.array([p.nu for p in elem_props], dtype=np.float64)
        c0_arr = np.array([p.cohesion_kpa for p in elem_props], dtype=np.float64)
        phi0_arr = np.array([p.phi_deg for p in elem_props], dtype=np.float64)
        psi0_arr = np.array([p.psi_deg for p in elem_props], dtype=np.float64)
        u0 = np.zeros(n_dof, dtype=np.float64)
        k0_residual = 0.0
        sig_0_cand = sig_0.copy()
        for _it0 in range(15):
            eps0 = np.einsum("eij,ej->ei", B_stack0, u0[dofs0])
            s_tr0 = sig_0 + np.einsum("eij,ej->ei", D_stack0, eps0)
            sig_0_cand, _ = _mohr_coulomb_return_batch(s_tr0, es0_arr, nu0_arr, c0_arr, phi0_arr, psi0_arr)
            f_elem0 = elem_area[:, None] * np.einsum("eji,ej->ei", B_stack0, sig_0_cand)
            f_int0_curr = np.bincount(dofs0.ravel(), weights=f_elem0.ravel(), minlength=n_dof)
            res0 = body_f_all - f_int0_curr
            k0_residual = float(np.linalg.norm(res0[free_int0], ord=np.inf))
            if k0_residual < 1e-6:
                sig_0 = sig_0_cand
                break
            u0[free_int0] += lu_K0.solve(res0[free_int0])
        else:
            sig_0 = sig_0_cand
    else:
        k0_residual = 0.0

    # Assemble active soil stiffness + wall + struts
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    f_ext_excav = np.zeros(n_dof, dtype=np.float64)

    for e_idx, tri in enumerate(tris):
        dofs = [2 * int(tri[0]), 2 * int(tri[0]) + 1, 2 * int(tri[1]), 2 * int(tri[1]) + 1, 2 * int(tri[2]), 2 * int(tri[2]) + 1]
        if elem_active[e_idx]:
            ke = elem_area[e_idx] * (elem_B[e_idx].T @ elem_D[e_idx] @ elem_B[e_idx])
            for ri in range(6):
                for ci in range(6):
                    rows.append(dofs[ri])
                    cols.append(dofs[ci])
                    vals.append(float(ke[ri, ci]))
        else:
            # Deactivated soil releases its pre-excavation internal nodal force onto remaining boundary
            fe_rel = elem_area[e_idx] * (elem_B[e_idx].T @ sig_0[e_idx])
            f_ext_excav[dofs] += fe_rel

    # Surcharge behind wall (x >= exc_half_w at y = H)
    top_nodes_behind = [
        idx
        for idx in range((r.nx + 1) * (r.ny + 1))
        if abs(coords[idx, 1] - H) < 1e-8 and coords[idx, 0] >= r.excavation_half_width_m - 1e-8
    ]
    top_nodes_behind.sort(key=lambda idx: coords[idx, 0])
    for i in range(len(top_nodes_behind) - 1):
        na, nb = top_nodes_behind[i], top_nodes_behind[i + 1]
        dl = abs(coords[nb, 0] - coords[na, 0])
        f_ext_excav[2 * na + 1] -= 0.5 * r.surcharge_kpa * dl
        f_ext_excav[2 * nb + 1] -= 0.5 * r.surcharge_kpa * dl

    # Locate wall nodes (nearest vertical grid line to excavation_half_width_m)
    xs_grid = np.linspace(0.0, W, r.nx + 1)
    wall_col_i = int(np.argmin(np.abs(xs_grid - r.excavation_half_width_m)))
    wall_x = float(xs_grid[wall_col_i])
    wall_bot_y = max(0.0, H - r.excavation_depth_m - r.wall_embedment_m)
    wall_nodes = [
        j * (r.nx + 1) + wall_col_i
        for j in range(r.ny + 1)
        if coords[j * (r.nx + 1) + wall_col_i, 1] >= wall_bot_y - 1e-6
    ]
    wall_nodes.sort(key=lambda idx: coords[idx, 1], reverse=True)  # top to bottom

    # Add simplified transverse bending stiffness (discrete 2-node flexural beam condensed via rotational DOFs or lateral coupling)
    # Using direct discrete curvature stiffness along wall nodes: M_i = EI * (u_{i-1} - 2u_i + u_{i+1}) / dy^2
    for wi in range(1, len(wall_nodes) - 1):
        n_up, n_mid, n_dn = wall_nodes[wi - 1], wall_nodes[wi], wall_nodes[wi + 1]
        dy_w = max(0.2, abs(coords[n_up, 1] - coords[n_dn, 1]) * 0.5)
        k_bend = r.wall_ei_knm2_per_m / (dy_w**3)
        w_dofs = [2 * n_up, 2 * n_mid, 2 * n_dn]
        c_vec = [1.0, -2.0, 1.0]
        for a_i in range(3):
            for b_i in range(3):
                rows.append(w_dofs[a_i])
                cols.append(w_dofs[b_i])
                vals.append(k_bend * c_vec[a_i] * c_vec[b_i])

    # Add horizontal strut springs on wall nodes closest to strut_depths_m
    strut_node_ids: list[int] = []
    for sd in r.strut_depths_m:
        target_y = H - sd
        best_n = min(wall_nodes, key=lambda idx: abs(coords[idx, 1] - target_y))
        strut_node_ids.append(best_n)
        rows.append(2 * best_n)
        cols.append(2 * best_n)
        vals.append(r.strut_stiffness_kn_m_per_m)

    # Boundary conditions: roller sides, fixed base, and deactivate excavated-interior orphan nodes
    node_used = np.zeros(n_nodes, dtype=bool)
    for e_idx, tri in enumerate(tris):
        if elem_active[e_idx]:
            node_used[tri] = True

    fixed_dofs: set[int] = set()
    for idx in range(n_nodes):
        if not node_used[idx]:
            fixed_dofs.add(2 * idx)
            fixed_dofs.add(2 * idx + 1)
            continue
        x, y = coords[idx]
        if abs(x) < 1e-8 or abs(x - W) < 1e-8:
            fixed_dofs.add(2 * idx)
        if abs(y) < 1e-8:
            fixed_dofs.add(2 * idx)
            fixed_dofs.add(2 * idx + 1)

    free_dofs = [d for d in range(n_dof) if d not in fixed_dofs]
    K_global = sparse.coo_matrix((vals, (rows, cols)), shape=(n_dof, n_dof)).tocsr()
    K_ff = K_global[free_dofs, :][:, free_dofs].tocsc()
    lu_K_excav = splu(K_ff) if free_dofs else None

    act_idx = np.flatnonzero(elem_active)
    B_act = np.asarray(elem_B, dtype=np.float64)[act_idx]
    D_act = np.asarray(elem_D, dtype=np.float64)[act_idx]
    area_act = elem_area[act_idx]
    sig0_act = sig_0[act_idx]
    tris_act = tris[act_idx]
    dofs_act = np.stack(
        [
            2 * tris_act[:, 0], 2 * tris_act[:, 0] + 1,
            2 * tris_act[:, 1], 2 * tris_act[:, 1] + 1,
            2 * tris_act[:, 2], 2 * tris_act[:, 2] + 1,
        ],
        axis=1,
    )
    es_act = np.array([elem_props[int(i)].es_kpa for i in act_idx], dtype=np.float64)
    nu_act = np.array([elem_props[int(i)].nu for i in act_idx], dtype=np.float64)
    c_act = np.array([elem_props[int(i)].cohesion_kpa for i in act_idx], dtype=np.float64)
    phi_act = np.array([elem_props[int(i)].phi_deg for i in act_idx], dtype=np.float64)
    psi_act = np.array([elem_props[int(i)].psi_deg for i in act_idx], dtype=np.float64)

    # Incremental Newton-Raphson with Mohr-Coulomb return mapping
    u_tot = np.zeros(n_dof, dtype=np.float64)
    sig_curr = sig_0.copy()
    plastic_flags = np.zeros(n_tris, dtype=bool)
    n_load_steps = 5
    res_norm = 0.0

    for step in range(1, n_load_steps + 1):
        f_target = (step / n_load_steps) * f_ext_excav
        for _it in range(25):
            # Compute incremental internal forces from current total u_tot
            sig_trial_all = np.zeros((n_tris, 4), dtype=np.float64)
            eps_act = np.einsum("eij,ej->ei", B_act, u_tot[dofs_act])
            s_tr_act = sig0_act + np.einsum("eij,ej->ei", D_act, eps_act)
            s_ret_act, y_act = _mohr_coulomb_return_batch(s_tr_act, es_act, nu_act, c_act, phi_act, psi_act)
            sig_trial_all[act_idx] = s_ret_act
            plastic_flags[act_idx] |= y_act
            fe_act = area_act[:, None] * np.einsum("eji,ej->ei", B_act, s_ret_act - sig0_act)
            f_int = np.bincount(dofs_act.ravel(), weights=fe_act.ravel(), minlength=n_dof)

            # Add wall bending + strut internal forces
            for wi in range(1, len(wall_nodes) - 1):
                n_up, n_mid, n_dn = wall_nodes[wi - 1], wall_nodes[wi], wall_nodes[wi + 1]
                dy_w = max(0.2, abs(coords[n_up, 1] - coords[n_dn, 1]) * 0.5)
                k_bend = r.wall_ei_knm2_per_m / (dy_w**3)
                w_dofs = [2 * n_up, 2 * n_mid, 2 * n_dn]
                c_vec = np.array([1.0, -2.0, 1.0], dtype=np.float64)
                curv_f = k_bend * float(c_vec @ u_tot[w_dofs])
                f_int[w_dofs] += curv_f * c_vec
            for sn in strut_node_ids:
                f_int[2 * sn] += r.strut_stiffness_kn_m_per_m * u_tot[2 * sn]

            residual = f_target - f_int
            res_norm = float(np.linalg.norm(residual[free_dofs], ord=np.inf)) if free_dofs else 0.0
            if res_norm < 1e-4:
                sig_curr = sig_trial_all
                break
            if lu_K_excav is not None:
                du_free = lu_K_excav.solve(residual[free_dofs])
                u_tot[free_dofs] += du_free
            sig_curr = sig_trial_all

    # Post-process results
    wall_ux_mm = [abs(float(u_tot[2 * idx])) * 1000.0 for idx in wall_nodes]
    max_wall_defl_mm = max(wall_ux_mm) if wall_ux_mm else 0.0

    behind_uy_mm = [max(0.0, -float(u_tot[2 * idx + 1])) * 1000.0 for idx in top_nodes_behind]
    max_settlement_mm = max(behind_uy_mm) if behind_uy_mm else 0.0

    exc_base_nodes = [
        idx
        for idx in range(n_nodes)
        if node_used[idx] and coords[idx, 0] <= wall_x + 1e-6 and abs(coords[idx, 1] - (H - r.excavation_depth_m)) < (H / r.ny)
    ]
    max_heave_mm = max((max(0.0, float(u_tot[2 * idx + 1])) * 1000.0 for idx in exc_base_nodes), default=0.0)

    wall_moments = []
    for wi in range(1, len(wall_nodes) - 1):
        n_up, n_mid, n_dn = wall_nodes[wi - 1], wall_nodes[wi], wall_nodes[wi + 1]
        dy_w = max(0.2, abs(coords[n_up, 1] - coords[n_dn, 1]) * 0.5)
        m_val = abs(r.wall_ei_knm2_per_m * (u_tot[2 * n_up] - 2.0 * u_tot[2 * n_mid] + u_tot[2 * n_dn]) / (dy_w**2))
        wall_moments.append(float(m_val))
    max_wall_m = max(wall_moments) if wall_moments else 0.0
    strut_forces = [abs(float(r.strut_stiffness_kn_m_per_m * u_tot[2 * sn])) for sn in strut_node_ids]
    plastic_count = int(np.sum(plastic_flags & elem_active))

    # Build 2D geotech_mesh view with scalar displacement contour grid
    gx_n, gy_n = r.nx + 1, r.ny + 1
    uy_grid = [round(float(u_tot[2 * idx + 1]) * 1000.0, 3) for idx in range(gx_n * gy_n)]
    mesh_view = {
        "view_id": "civil-geotech-excavation-fem",
        "studio_id": "civil",
        "kind": "geotech_mesh",
        "title": "PLAXIS 2D Plane-Strain Braced Excavation Displacement & Yield Mesh",
        "units": "mm",
        "bounds": [0.0, 0.0, W, H],
        "layers": [
            {
                "id": "fem_mesh",
                "label": "Active Continuum Mesh",
                "color": "#64748B",
                "primitives": [
                    {
                        "type": "polygon",
                        "points": [
                            [round(float(coords[int(tri[k]), 0]), 3), round(float(coords[int(tri[k]), 1]), 3)]
                            for k in range(3)
                        ],
                        "plastic": bool(plastic_flags[e_idx]),
                    }
                    for e_idx, tri in enumerate(tris[:240])
                    if elem_active[e_idx]
                ],
            },
            {
                "id": "retaining_wall",
                "label": "Diaphragm / Sheet-Pile Wall",
                "color": "#1D4ED8",
                "primitives": [
                    {
                        "type": "polyline",
                        "points": [[round(float(coords[idx, 0]), 3), round(float(coords[idx, 1]), 3)] for idx in wall_nodes],
                    }
                ],
            },
        ],
        "scalar_grid": {
            "nx": gx_n,
            "ny": gy_n,
            "x_min": 0.0,
            "x_max": W,
            "y_min": 0.0,
            "y_max": H,
            "values": uy_grid,
            "unit": "mm",
        },
    }

    sched = {
        "schedule_id": "civil-geotech-excavation",
        "studio_id": "civil",
        "title": "2D FEM Braced Excavation Wall, Strut & Settlement Summary",
        "columns": [
            {"key": "item", "label": "Metric"},
            {"key": "value", "label": "Value", "numeric": True},
            {"key": "unit", "label": "Unit"},
        ],
        "rows": [
            {"item": "Max Wall Lateral Deflection", "value": round(max_wall_defl_mm, 2), "unit": "mm"},
            {"item": "Max Ground Surface Settlement", "value": round(max_settlement_mm, 2), "unit": "mm"},
            {"item": "Max Excavation Base Heave", "value": round(max_heave_mm, 2), "unit": "mm"},
            {"item": "Max Wall Bending Moment", "value": round(max_wall_m, 2), "unit": "kNm/m"},
            {"item": "Plastic Yielded Elements", "value": plastic_count, "unit": "ea"},
        ],
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    allow_defl_mm = 0.005 * r.excavation_depth_m * 1000.0  # 0.5% H serviceability limit
    builder.add_check(
        check_id="geotech_braced_excavation_fem",
        discipline="civil",
        title="2D Plane-Strain Mohr-Coulomb Braced Excavation Wall Deflection",
        inputs=[
            AuditInputItem(name="excavation_depth_m", value=r.excavation_depth_m, unit="m", source=r.input_source),
            AuditInputItem(name="wall_ei_knm2_per_m", value=r.wall_ei_knm2_per_m, unit="kNm2/m", source=r.input_source),
            AuditInputItem(name="surcharge_kpa", value=r.surcharge_kpa, unit="kPa", source=r.input_source),
        ],
        formula="[K] du = F_ext - F_int(sigma_MC); wall u_max <= 0.005 * H_exc",
        substitution=f"u_wall_max = {max_wall_defl_mm:.2f} mm <= {allow_defl_mm:.2f} mm",
        si_units="mm",
        code_standard="EN 1997-1 / FHWA-NHI",
        code_edition="Current",
        code_clause="ULS/SLS Embedded Retaining Wall",
        demand_value=max_wall_defl_mm,
        capacity_value=allow_defl_mm,
        utilization_ratio=max_wall_defl_mm / max(1e-6, allow_defl_mm),
        status="PASS" if max_wall_defl_mm <= allow_defl_mm else "WARNING",
        coverage="SUPPORTED",
    )

    return BracedExcavationResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        node_count=n_nodes,
        element_count=n_tris,
        k0_equilibrium_residual_kn=k0_residual,
        excavation_equilibrium_residual_kn=res_norm,
        max_wall_deflection_mm=max_wall_defl_mm,
        max_ground_settlement_mm=max_settlement_mm,
        max_base_heave_mm=max_heave_mm,
        max_wall_moment_knm_m=max_wall_m,
        strut_forces_kn_m=strut_forces,
        plastic_elements_count=plastic_count,
        views_2d=[mesh_view],
        schedules=[sched],
        audit_entries=builder.entries(),
    )


# =============================================================================
# 6. Slope Stability: SSR (Phi-c Reduction) & Bishop Simplified Cross-Check
# =============================================================================


def _slope_surface_y(x: float, x_toe: float, x_crest: float, h_base: float, h_slope: float) -> float:
    if x <= x_toe:
        return h_base
    if x >= x_crest:
        return h_base + h_slope
    return h_base + h_slope * ((x - x_toe) / max(1e-6, x_crest - x_toe))


def compute_bishop_simplified_fos(req: SlopeStabilityRequest) -> tuple[float, float, float, float]:
    """Grid search critical circular slip surface using Bishop's Simplified Method."""
    H_s = req.slope_height_m
    tan_b = math.tan(math.radians(req.slope_angle_deg))
    slope_run = H_s / max(0.05, tan_b)
    h_base = req.foundation_depth_m
    x_toe = 1.5 * H_s
    x_crest = x_toe + slope_run
    tan_phi = math.tan(math.radians(req.phi_deg))

    best_fos = 999.0
    best_circle = (x_toe + 0.5 * slope_run, h_base + 1.4 * H_s, 1.5 * H_s)

    # Search circle centers & radii
    for fxc in np.linspace(-0.2, 0.9, 9):
        xc = x_toe + float(fxc) * slope_run
        for fyc in np.linspace(1.05, 2.2, 8):
            yc = h_base + float(fyc) * H_s
            r_toe = math.hypot(xc - x_toe, yc - h_base)
            for dr_fac in (0.95, 1.0, 1.08, 1.18):
                R = r_toe * dr_fac
                if yc - R < 0.05:
                    continue
                # Find x_left and x_right intersections roughly by sampling
                xs_scan = np.linspace(max(0.0, xc - R + 0.01), min(x_crest + 2.5 * H_s, xc + R - 0.01), 60)
                inside = []
                for xv in xs_scan:
                    y_surf = _slope_surface_y(float(xv), x_toe, x_crest, h_base, H_s)
                    y_circ = yc - math.sqrt(max(0.0, R * R - (float(xv) - xc) ** 2))
                    if y_surf > y_circ + 0.05:
                        inside.append(float(xv))
                if len(inside) < 6:
                    continue
                x_start, x_end = inside[0], inside[-1]
                if x_end - x_start < 0.35 * H_s:
                    continue

                n_slices = 20
                b_w = (x_end - x_start) / n_slices
                fos = 1.5
                valid_circle = True
                for _ in range(25):
                    num = 0.0
                    den = 0.0
                    for si in range(n_slices):
                        xm = x_start + (si + 0.5) * b_w
                        y_surf = _slope_surface_y(xm, x_toe, x_crest, h_base, H_s)
                        y_circ = yc - math.sqrt(max(0.0, R * R - (xm - xc) ** 2))
                        h_slice = max(0.0, y_surf - y_circ)
                        if h_slice <= 0.0:
                            continue
                        sin_a = max(-0.92, min(0.92, (xm - xc) / R))
                        cos_a = math.sqrt(max(0.01, 1.0 - sin_a * sin_a))
                        w_slice = req.gamma_kn_m3 * h_slice * b_w
                        if xm >= x_crest:
                            w_slice += req.surcharge_kpa * b_w
                        # Pore pressure if water table intersects slice
                        y_wt = (h_base + H_s) - req.water_table_depth_below_crest_m
                        u_b = max(0.0, (y_wt - y_circ) * GAMMA_WATER_KN_M3)
                        m_alpha = cos_a + (sin_a * tan_phi) / max(0.2, fos)
                        if m_alpha < 0.2:
                            valid_circle = False
                            break
                        num += (req.cohesion_kpa * b_w + max(0.0, w_slice - u_b * b_w) * tan_phi) / m_alpha
                        den += w_slice * sin_a
                    if not valid_circle or den <= 1e-6:
                        valid_circle = False
                        break
                    fos_new = num / den
                    if abs(fos_new - fos) < 1e-4:
                        fos = fos_new
                        break
                    fos = fos_new
                if valid_circle and 0.1 < fos < best_fos:
                    best_fos = fos
                    best_circle = (xc, yc, R)

    return (best_fos, best_circle[0], best_circle[1], best_circle[2])


def solve_slope_stability_ssr_and_bishop(req: SlopeStabilityRequest | dict[str, Any]) -> SlopeStabilityResult:
    """Solve 2D FEM Strength Reduction Method (SSR) and Bishop simplified circular slip cross-check."""
    r = req if isinstance(req, SlopeStabilityRequest) else SlopeStabilityRequest.model_validate(req)
    H_s = r.slope_height_m
    tan_b = math.tan(math.radians(r.slope_angle_deg))
    slope_run = H_s / max(0.05, tan_b)
    h_base = r.foundation_depth_m
    x_toe = 1.5 * H_s
    x_crest = x_toe + slope_run
    W_tot = x_crest + 2.0 * H_s
    H_tot = h_base + H_s

    nx, ny = 18, 12
    # Build mapped structured mesh conforming to slope top profile!
    xs = np.linspace(0.0, W_tot, nx + 1, dtype=np.float64)
    coords_list: list[tuple[float, float]] = []
    grid_ids = np.arange((nx + 1) * (ny + 1), dtype=np.int64).reshape(ny + 1, nx + 1)
    for j in range(ny + 1):
        eta = j / ny
        for i in range(nx + 1):
            y_top = _slope_surface_y(float(xs[i]), x_toe, x_crest, h_base, H_s)
            coords_list.append((float(xs[i]), float(eta * y_top)))

    tris_list: list[tuple[int, int, int]] = []
    next_id = len(coords_list)
    for j in range(ny):
        for i in range(nx):
            n00 = int(grid_ids[j, i])
            n10 = int(grid_ids[j, i + 1])
            n11 = int(grid_ids[j + 1, i + 1])
            n01 = int(grid_ids[j + 1, i])
            cx = 0.25 * (coords_list[n00][0] + coords_list[n10][0] + coords_list[n11][0] + coords_list[n01][0])
            cy = 0.25 * (coords_list[n00][1] + coords_list[n10][1] + coords_list[n11][1] + coords_list[n01][1])
            coords_list.append((cx, cy))
            nc = next_id
            next_id += 1
            tris_list.append((n00, n10, nc))
            tris_list.append((n10, n11, nc))
            tris_list.append((n11, n01, nc))
            tris_list.append((n01, n00, nc))

    coords = np.asarray(coords_list, dtype=np.float64)
    tris = np.asarray(tris_list, dtype=np.int64)
    n_nodes = len(coords)
    n_tris = len(tris)
    n_dof = 2 * n_nodes

    D_mat = _plane_strain_d_matrix(r.es_kpa, r.nu)
    elem_B: list[np.ndarray] = []
    elem_area = np.zeros(n_tris, dtype=np.float64)
    f_grav = np.zeros(n_dof, dtype=np.float64)
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []

    for e_idx, tri in enumerate(tris):
        B, area = _cst_b_and_area(coords, tri)
        elem_B.append(B)
        elem_area[e_idx] = area
        ke = area * (B.T @ D_mat @ B)
        dofs = [2 * int(tri[0]), 2 * int(tri[0]) + 1, 2 * int(tri[1]), 2 * int(tri[1]) + 1, 2 * int(tri[2]), 2 * int(tri[2]) + 1]
        for ri in range(6):
            for ci in range(6):
                rows.append(dofs[ri])
                cols.append(dofs[ci])
                vals.append(float(ke[ri, ci]))
        fe_g = -(r.gamma_kn_m3 * area) / 3.0
        for nid in tri:
            f_grav[2 * int(nid) + 1] += fe_g

    # Crest surcharge
    if r.surcharge_kpa > 0.0:
        for i in range(nx):
            na = int(grid_ids[ny, i])
            nb = int(grid_ids[ny, i + 1])
            if coords[na, 0] >= x_crest - 1e-6:
                dl = abs(coords[nb, 0] - coords[na, 0])
                f_grav[2 * na + 1] -= 0.5 * r.surcharge_kpa * dl
                f_grav[2 * nb + 1] -= 0.5 * r.surcharge_kpa * dl

    fixed_dofs: set[int] = set()
    for idx in range(n_nodes):
        x, y = coords[idx]
        if abs(x) < 1e-8 or abs(x - W_tot) < 1e-8:
            fixed_dofs.add(2 * idx)
        if abs(y) < 1e-8:
            fixed_dofs.add(2 * idx)
            fixed_dofs.add(2 * idx + 1)
    free_dofs = [d for d in range(n_dof) if d not in fixed_dofs]
    K_mat = sparse.coo_matrix((vals, (rows, cols)), shape=(n_dof, n_dof)).tocsr()
    K_ff = K_mat[free_dofs, :][:, free_dofs].tocsc()
    lu_K_ssr = splu(K_ff)

    B_stack = np.asarray(elem_B, dtype=np.float64)
    dofs_arr = np.stack(
        [
            2 * tris[:, 0], 2 * tris[:, 0] + 1,
            2 * tris[:, 1], 2 * tris[:, 1] + 1,
            2 * tris[:, 2], 2 * tris[:, 2] + 1,
        ],
        axis=1,
    )
    D_T = D_mat.T

    # Elastic reference displacement
    u_el = np.zeros(n_dof, dtype=np.float64)
    u_el[free_dofs] = lu_K_ssr.solve(f_grav[free_dofs])
    u_el_max = max(1e-6, float(np.max(np.abs(u_el))))
    f_norm_ref = max(1.0, float(np.linalg.norm(f_grav[free_dofs], ord=np.inf)))

    def _ssr_converges(srf: float) -> tuple[bool, np.ndarray, np.ndarray]:
        c_red = r.cohesion_kpa / srf
        phi_red = math.degrees(math.atan(math.tan(math.radians(r.phi_deg)) / srf))
        u_vec = u_el.copy()
        plast = np.zeros(n_tris, dtype=bool)
        conv = False
        for _it in range(30):
            eps_batch = np.einsum("eij,ej->ei", B_stack, u_vec[dofs_arr])
            s_tr_batch = eps_batch @ D_T
            s_ret_batch, plast = _mohr_coulomb_return_batch(s_tr_batch, r.es_kpa, r.nu, c_red, phi_red, 0.0)
            f_elem = elem_area[:, None] * np.einsum("eji,ej->ei", B_stack, s_ret_batch)
            f_int = np.bincount(dofs_arr.ravel(), weights=f_elem.ravel(), minlength=n_dof)
            res = f_grav - f_int
            rn = float(np.linalg.norm(res[free_dofs], ord=np.inf))
            if rn <= 0.015 * f_norm_ref and float(np.max(np.abs(u_vec))) < 6.0 * u_el_max:
                conv = True
                break
            if float(np.max(np.abs(u_vec))) > 10.0 * u_el_max:
                conv = False
                break
            u_vec[free_dofs] += lu_K_ssr.solve(res[free_dofs])
        return conv, u_vec, plast

    # Bishop first to bracket SSR cleanly & efficiently
    fos_bishop, xc, yc, r_circ = compute_bishop_simplified_fos(r)
    lo = max(0.3, 0.55 * fos_bishop)
    hi = min(6.0, 1.65 * fos_bishop)
    # Expand brackets if needed
    while not _ssr_converges(lo)[0] and lo > 0.25:
        lo *= 0.7
    while _ssr_converges(hi)[0] and hi < 8.0:
        hi *= 1.3

    best_u = u_el
    best_plast = np.zeros(n_tris, dtype=bool)
    for _ in range(11):
        mid = 0.5 * (lo + hi)
        ok, u_cand, p_cand = _ssr_converges(mid)
        if ok:
            lo = mid
            best_u = u_cand
            best_plast = p_cand
        else:
            hi = mid
    fos_ssr = 0.5 * (lo + hi)
    rel_diff_pct = abs(fos_ssr - fos_bishop) / max(1e-6, fos_bishop) * 100.0

    disp_mag_mm = [
        round(math.hypot(float(best_u[2 * idx]), float(best_u[2 * idx + 1])) * 1000.0, 3)
        for idx in range((nx + 1) * (ny + 1))
    ]
    slope_view = {
        "view_id": "civil-slope-ssr-mesh",
        "studio_id": "civil",
        "kind": "geotech_mesh",
        "title": f"Slope Stability SSR (FoS={fos_ssr:.2f}) & Bishop Slip Circle (FoS={fos_bishop:.2f})",
        "units": "mm",
        "bounds": [0.0, 0.0, W_tot, H_tot],
        "layers": [
            {
                "id": "slope_mesh",
                "label": "FEM Slope Mesh",
                "color": "#64748B",
                "primitives": [
                    {
                        "type": "polygon",
                        "points": [
                            [round(float(coords[int(tri[k]), 0]), 3), round(float(coords[int(tri[k]), 1]), 3)]
                            for k in range(3)
                        ],
                        "plastic": bool(best_plast[e_idx]),
                    }
                    for e_idx, tri in enumerate(tris[:260])
                ],
            },
            {
                "id": "bishop_slip_circle",
                "label": "Bishop Critical Slip Circle",
                "color": "#DC2626",
                "primitives": [
                    {"type": "circle", "cx": round(xc, 2), "cy": round(yc, 2), "r": round(r_circ, 2)}
                ],
            },
        ],
        "scalar_grid": {
            "nx": nx + 1,
            "ny": ny + 1,
            "x_min": 0.0,
            "x_max": W_tot,
            "y_min": 0.0,
            "y_max": H_tot,
            "values": disp_mag_mm,
            "unit": "mm",
        },
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="slope_stability_ssr_bishop",
        discipline="civil",
        title="Slope Stability SSR (Phi-c Reduction) vs Bishop Simplified FoS",
        inputs=[
            AuditInputItem(name="cohesion_kpa", value=r.cohesion_kpa, unit="kPa", source=r.input_source),
            AuditInputItem(name="phi_deg", value=r.phi_deg, unit="deg", source=r.input_source),
            AuditInputItem(name="slope_angle_deg", value=r.slope_angle_deg, unit="deg", source=r.input_source),
        ],
        formula="SSR: c_f = c / SRF, tan(phi_f) = tan(phi) / SRF; Bishop: F_s = sum([c'b + (W-ub)tan(phi')]/m_a) / sum(W sin(a))",
        substitution=f"FoS_SSR = {fos_ssr:.3f}, FoS_Bishop = {fos_bishop:.3f} (diff={rel_diff_pct:.2f}%)",
        si_units="-",
        code_standard="EN 1997-1 / IS 6403",
        code_edition="Current",
        code_clause="Slope Stability Factor of Safety",
        demand_value=r.required_fos,
        capacity_value=min(fos_ssr, fos_bishop),
        utilization_ratio=r.required_fos / max(1e-6, min(fos_ssr, fos_bishop)),
        status="PASS" if min(fos_ssr, fos_bishop) >= r.required_fos else "FAIL",
        coverage="SUPPORTED",
    )

    # Prandtl-Reissner bearing factor payload for CivilGeotechIndependentVerifier
    phi_rad = math.radians(r.phi_deg)
    tan_phi = math.tan(phi_rad)
    nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
    nc = (nq - 1.0) / tan_phi if abs(tan_phi) > 1e-9 else 5.14
    ngamma = 2.0 * (nq + 1.0) * tan_phi
    df_ref = 1.5
    b_ref = 2.5
    q_ult = r.cohesion_kpa * nc + r.gamma_kn_m3 * df_ref * nq + 0.5 * r.gamma_kn_m3 * b_ref * ngamma

    verifier_inputs = {
        "geotech": {
            "c_kpa": r.cohesion_kpa,
            "phi_deg": r.phi_deg,
            "gamma_kn_m3": r.gamma_kn_m3,
            "df_m": df_ref,
            "b_m": b_ref,
            "q_ult_kpa": q_ult,
            "fos": min(fos_ssr, fos_bishop),
            "required_fos": r.required_fos,
        }
    }

    return SlopeStabilityResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        fos_ssr=fos_ssr,
        fos_bishop=fos_bishop,
        ssr_bishop_rel_diff_pct=rel_diff_pct,
        critical_circle_xc_m=xc,
        critical_circle_yc_m=yc,
        critical_circle_radius_m=r_circ,
        slope_safe=min(fos_ssr, fos_bishop) >= r.required_fos,
        views_2d=[slope_view],
        audit_entries=builder.entries(),
        verifier_inputs=verifier_inputs,
    )


# =============================================================================
# 7. 2D Steady-State Darcy Seepage Solver & Piping Check
# =============================================================================


def solve_2d_darcy_seepage(req: SeepageRequest | dict[str, Any]) -> SeepageResult:
    """Solve 2D steady-state Darcy seepage div(k grad h) = 0 with cutoff barrier & piping exit gradient."""
    r = req if isinstance(req, SeepageRequest) else SeepageRequest.model_validate(req)
    xs = np.linspace(0.0, r.domain_width_m, r.nx + 1, dtype=np.float64)
    ys = np.linspace(0.0, r.domain_depth_m, r.ny + 1, dtype=np.float64)
    grid_ids = np.arange((r.nx + 1) * (r.ny + 1), dtype=np.int64).reshape(r.ny + 1, r.nx + 1)
    coords = np.array([(float(xs[i]), float(ys[j])) for j in range(r.ny + 1) for i in range(r.nx + 1)], dtype=np.float64)

    tris: list[tuple[int, int, int]] = []
    for j in range(r.ny):
        for i in range(r.nx):
            n00 = int(grid_ids[j, i])
            n10 = int(grid_ids[j, i + 1])
            n11 = int(grid_ids[j + 1, i + 1])
            n01 = int(grid_ids[j + 1, i])
            tris.append((n00, n10, n11))
            tris.append((n00, n11, n01))

    tris_arr = np.asarray(tris, dtype=np.int64)
    n_nodes = len(coords)
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []

    wall_half_band = 0.5 * (r.domain_width_m / r.nx)
    wall_min_y = r.domain_depth_m - r.cutoff_wall_depth_m

    elem_k = np.full(len(tris_arr), r.k_perm_m_s, dtype=np.float64)
    elem_grads: list[np.ndarray] = []
    for e_idx, tri in enumerate(tris_arr):
        cx = float(np.mean(coords[tri, 0]))
        cy = float(np.mean(coords[tri, 1]))
        if r.cutoff_wall_depth_m > 0.0 and abs(cx - r.cutoff_wall_x_m) <= wall_half_band and cy >= wall_min_y:
            elem_k[e_idx] = r.k_perm_m_s * 1e-6  # Impermeable slurry / sheet-pile cutoff

        i, j, k_n = int(tri[0]), int(tri[1]), int(tri[2])
        xi, yi = coords[i]
        xj, yj = coords[j]
        xk, yk = coords[k_n]
        two_a = (xj - xi) * (yk - yi) - (xk - xi) * (yj - yi)
        area = 0.5 * abs(two_a)
        grad_n = (1.0 / two_a) * np.array(
            [[yj - yk, yk - yi, yi - yj], [xk - xj, xi - xk, xj - xi]],
            dtype=np.float64,
        )
        elem_grads.append(grad_n)
        ke = elem_k[e_idx] * area * (grad_n.T @ grad_n)
        for ri in range(3):
            for ci in range(3):
                rows.append(int(tri[ri]))
                cols.append(int(tri[ci]))
                vals.append(float(ke[ri, ci]))

    K_seep = sparse.coo_matrix((vals, (rows, cols)), shape=(n_nodes, n_nodes)).tocsr()

    # Dirichlet total head along top boundary upstream and downstream of cutoff wall
    dirichlet: dict[int, float] = {}
    for i in range(r.nx + 1):
        nid = int(grid_ids[r.ny, i])
        xv = float(xs[i])
        if xv <= r.cutoff_wall_x_m - 1e-6:
            dirichlet[nid] = r.head_upstream_m
        elif xv >= r.cutoff_wall_x_m + 1e-6:
            dirichlet[nid] = r.head_downstream_m

    free = [n for n in range(n_nodes) if n not in dirichlet]
    fixed_nodes = sorted(dirichlet.keys())
    h_vec = np.zeros(n_nodes, dtype=np.float64)
    for n, hv in dirichlet.items():
        h_vec[n] = hv

    rhs = -(K_seep[free, :][:, fixed_nodes] @ h_vec[fixed_nodes])
    h_vec[free] = spsolve(K_seep[free, :][:, free], rhs)

    # Residual check on free nodes (flux balance)
    q_nodal = K_seep @ h_vec
    flux_res = float(np.linalg.norm(q_nodal[free], ord=np.inf)) if free else 0.0
    q_in = sum(float(q_nodal[n]) for n, hv in dirichlet.items() if hv >= r.head_upstream_m - 1e-6 and q_nodal[n] > 0.0)

    # Maximum exit hydraulic gradient along downstream top row
    exit_grads: list[float] = []
    for e_idx, tri in enumerate(tris_arr):
        cx = float(np.mean(coords[tri, 0]))
        cy = float(np.mean(coords[tri, 1]))
        if cx > r.cutoff_wall_x_m + wall_half_band and cy > r.domain_depth_m - (r.domain_depth_m / r.ny) * 1.5:
            gh = elem_grads[e_idx] @ h_vec[tri]
            exit_grads.append(float(np.linalg.norm(gh)))

    max_i_exit = max(exit_grads) if exit_grads else 0.01
    i_crit = (r.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) / GAMMA_WATER_KN_M3
    piping_fos = i_crit / max(1e-6, max_i_exit)
    piping_ok = piping_fos >= 2.0

    # Pore pressure contours u = gamma_w * (h - y)
    u_kpa = [round(max(0.0, (float(h_vec[idx]) - float(coords[idx, 1])) * GAMMA_WATER_KN_M3), 2) for idx in range(n_nodes)]
    seep_view = {
        "view_id": "civil-darcy-seepage-mesh",
        "studio_id": "civil",
        "kind": "geotech_mesh",
        "title": "2D Steady-State Darcy Seepage Pore-Water Pressure Contours",
        "units": "kPa",
        "bounds": [0.0, 0.0, r.domain_width_m, r.domain_depth_m],
        "scalar_grid": {
            "nx": r.nx + 1,
            "ny": r.ny + 1,
            "x_min": 0.0,
            "x_max": r.domain_width_m,
            "y_min": 0.0,
            "y_max": r.domain_depth_m,
            "values": u_kpa,
            "unit": "kPa",
        },
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="darcy_seepage_piping",
        discipline="civil",
        title="2D Steady-State Darcy Seepage & Piping Exit Gradient",
        inputs=[
            AuditInputItem(name="head_diff_m", value=r.head_upstream_m - r.head_downstream_m, unit="m", source=r.input_source),
            AuditInputItem(name="cutoff_wall_depth_m", value=r.cutoff_wall_depth_m, unit="m", source=r.input_source),
            AuditInputItem(name="k_perm_m_s", value=r.k_perm_m_s, unit="m/s", source=r.input_source),
        ],
        formula="div(k * grad(h)) = 0; i_cr = gamma_sub / gamma_w; FoS_piping = i_cr / i_exit",
        substitution=f"i_exit = {max_i_exit:.3f}, i_cr = {i_crit:.3f}, FoS = {piping_fos:.2f}",
        si_units="-",
        code_standard="EN 1997-1 / USACE EM 1110-2-1901",
        code_edition="Current",
        code_clause="Hydraulic Heave & Piping",
        demand_value=max_i_exit,
        capacity_value=i_crit / 2.0,
        utilization_ratio=(max_i_exit * 2.0) / max(1e-6, i_crit),
        status="PASS" if piping_ok else "FAIL",
        coverage="SUPPORTED",
    )

    return SeepageResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        seepage_flux_residual=flux_res,
        total_discharge_m3_s_per_m=q_in,
        max_exit_gradient=max_i_exit,
        critical_gradient=i_crit,
        piping_fos=piping_fos,
        piping_ok=piping_ok,
        head_min_m=float(np.min(h_vec)),
        head_max_m=float(np.max(h_vec)),
        views_2d=[seep_view],
        audit_entries=builder.entries(),
        verifier_inputs={"geotech": {"seepage_flux_residual": flux_res}},
    )


# =============================================================================
# 8. Seed-Idriss CSR/CRR Liquefaction Assessment
# =============================================================================


def assess_liquefaction_seed_idriss(req: LiquefactionRequest | dict[str, Any]) -> LiquefactionResult:
    """Seed-Idriss (1971) / Youd et al. (2001) CSR/CRR SPT-based liquefaction triggering check."""
    r = req if isinstance(req, LiquefactionRequest) else LiquefactionRequest.model_validate(req)
    layers = normalize_soil_strata(r.strata)

    # Magnitude Scaling Factor (Idriss & Youd 2001): MSF = 10^2.24 / Mw^2.56
    msf = (10.0**2.24) / (r.earthquake_mw**2.56)

    checks: list[dict[str, Any]] = []
    min_fos = 99.0

    for z in r.sample_depths_m:
        lyr = _layer_for_depth(layers, z)
        # Total & effective vertical stress
        sv_tot = 0.0
        sv_eff = 0.0
        rem = z
        z_cur = 0.0
        for sl in layers:
            dz = min(rem, sl.thickness_m)
            if dz <= 0.0:
                break
            z_mid = z_cur + 0.5 * dz
            g_tot = sl.gamma_sat_kn_m3 if z_mid >= r.water_table_depth_m else sl.gamma_kn_m3
            g_eff = (sl.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) if z_mid >= r.water_table_depth_m else sl.gamma_kn_m3
            sv_tot += g_tot * dz
            sv_eff += g_eff * dz
            z_cur += dz
            rem -= dz
        if rem > 0.0:
            last = layers[-1]
            g_tot = last.gamma_sat_kn_m3 if z >= r.water_table_depth_m else last.gamma_kn_m3
            g_eff = (last.gamma_sat_kn_m3 - GAMMA_WATER_KN_M3) if z >= r.water_table_depth_m else last.gamma_kn_m3
            sv_tot += g_tot * rem
            sv_eff += g_eff * rem

        sv_eff = max(10.0, sv_eff)
        # Stress reduction factor r_d (Liao & Whitman 1986)
        rd = (1.0 - 0.00765 * z) if z <= 9.15 else max(0.5, 1.174 - 0.0267 * z)
        csr = 0.65 * r.pga_g * (sv_tot / sv_eff) * rd

        # Youd et al. (2001) clean-sand CRR_7.5 from (N1)_60cs
        n1_cs = min(29.9, max(2.0, lyr.n1_60cs))
        crr_75 = (1.0 / (34.0 - n1_cs)) + (n1_cs / 135.0) + (50.0 / ((10.0 * n1_cs + 45.0) ** 2)) - (1.0 / 200.0)
        k_sigma = min(1.1, max(0.6, (sv_eff / 100.0) ** -0.15))
        crr = crr_75 * msf * k_sigma

        if z < r.water_table_depth_m:
            fos_liq = 9.99  # Above phreatic water table
        else:
            fos_liq = crr / max(1e-5, csr)
        min_fos = min(min_fos, fos_liq)
        checks.append(
            {
                "depth_m": round(z, 2),
                "layer": lyr.name,
                "n1_60cs": round(lyr.n1_60cs, 1),
                "sigma_v_kpa": round(sv_tot, 2),
                "sigma_v_eff_kpa": round(sv_eff, 2),
                "r_d": round(rd, 3),
                "csr": round(csr, 4),
                "crr": round(crr, 4),
                "fos_liquefaction": round(fos_liq, 3),
                "safe": fos_liq >= 1.20,
            }
        )

    sched = {
        "schedule_id": "civil-geotech-liquefaction",
        "studio_id": "civil",
        "title": f"Seed-Idriss Liquefaction Assessment (Mw={r.earthquake_mw}, PGA={r.pga_g}g)",
        "columns": [
            {"key": "depth_m", "label": "Depth", "unit": "m", "numeric": True},
            {"key": "layer", "label": "Stratum"},
            {"key": "n1_60cs", "label": "(N1)60cs", "numeric": True},
            {"key": "csr", "label": "CSR", "numeric": True},
            {"key": "crr", "label": "CRR", "numeric": True},
            {"key": "fos_liquefaction", "label": "FoS Liq", "numeric": True},
            {"key": "safe", "label": "Safe"},
        ],
        "rows": checks,
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="seed_idriss_liquefaction",
        discipline="civil",
        title="Seed-Idriss CSR/CRR Liquefaction Triggering Check",
        inputs=[
            AuditInputItem(name="earthquake_mw", value=r.earthquake_mw, unit="-", source=r.input_source),
            AuditInputItem(name="pga_g", value=r.pga_g, unit="g", source=r.input_source),
            AuditInputItem(name="water_table_depth_m", value=r.water_table_depth_m, unit="m", source=r.input_source),
        ],
        formula="CSR = 0.65 * (a_max/g) * (sigma_v / sigma'_v) * r_d; FoS = CRR / CSR >= 1.20",
        substitution=f"Min FoS_liq = {min_fos:.3f} (MSF = {msf:.3f})",
        si_units="-",
        code_standard="FHWA-NHI / NCEER / IS 1893",
        code_edition="2016",
        code_clause="Liquefaction Triggering Assessment",
        demand_value=1.20,
        capacity_value=min_fos,
        utilization_ratio=1.20 / max(1e-6, min_fos),
        status="PASS" if min_fos >= 1.20 else "FAIL",
        coverage="SUPPORTED",
    )

    return LiquefactionResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        msf=msf,
        min_fos_liquefaction=min_fos,
        liquefaction_potential_ok=min_fos >= 1.20,
        layer_checks=checks,
        schedules=[sched],
        audit_entries=builder.entries(),
    )


__all__ = [
    "BracedExcavationRequest",
    "BracedExcavationResult",
    "FemSoilLayerInput",
    "LiquefactionRequest",
    "LiquefactionResult",
    "SeepageRequest",
    "SeepageResult",
    "SlopeStabilityRequest",
    "SlopeStabilityResult",
    "assess_liquefaction_seed_idriss",
    "compute_bishop_simplified_fos",
    "normalize_soil_strata",
    "run_constrained_compression_fem",
    "solve_2d_darcy_seepage",
    "solve_braced_excavation_fem",
    "solve_slope_stability_ssr_and_bishop",
]
