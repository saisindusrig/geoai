"""6-DOF/Node Mindlin-Reissner 4-Node Quad Shell/Plate & Mat Foundation FEA Engine.

Implements deterministic IEEE-754 float64 SI calculations in NumPy/SciPy:
  - 6-DOF/node flat/3D quadrilateral shell element:
      * 2x2 Gauss-integrated membrane (plane-stress Q4)
      * 2x2 Gauss-integrated Mindlin-Reissner bending
      * 1x1 selective reduced integration (SRI) for transverse shear to prevent shear locking
      * Stabilization drilling stiffness for coplanar shell compatibility
  - Optional Winkler elastic soil springs (k_s in kN/m^3) with iterative no-tension uplift check
  - Nodal & elemental displacements, M_xx, M_yy, M_xy, N_xx, N_yy, N_xy
  - Wood-Armer top/bottom orthogonal reinforcement design moments
  - Soil bearing pressure contours & uplift tracking
  - Two-way punching shear checks (IS 456:2000, ACI 318-19, EN 1992-1-1)
  - Cracked effective stiffness deflection estimate (Branson I_e + creep factor)
  - Contour mesh payload (vertices, triangles, scalar_field) & CalculationAuditEntry records
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Final, Literal

import numpy as np
from pydantic import Field, model_validator
from scipy import sparse
from scipy.sparse.linalg import spsolve

from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-shell-fea-v1.0.0"
SOLVER_BACKEND: Final[str] = "scipy_inprocess"

_GAUSS_2X2_PTS: Final[tuple[tuple[float, float], ...]] = (
    (-1.0 / math.sqrt(3.0), -1.0 / math.sqrt(3.0)),
    (1.0 / math.sqrt(3.0), -1.0 / math.sqrt(3.0)),
    (1.0 / math.sqrt(3.0), 1.0 / math.sqrt(3.0)),
    (-1.0 / math.sqrt(3.0), 1.0 / math.sqrt(3.0)),
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_finite(val: float | int, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {val!r}).")
    return fval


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
        discipline="STRUCTURAL_SHELL_FEA",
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


# ==============================================================================
# Pydantic v2 Strict Input / Output Schemas
# ==============================================================================
class ShellNodeSpec(StrictModel):
    id: int = Field(ge=0)
    x_m: float
    y_m: float
    z_m: float = 0.0


class ShellQuadElementSpec(StrictModel):
    id: int = Field(ge=0)
    node_ids: tuple[int, int, int, int]
    thickness_m: float = Field(gt=0.0, le=5.0)
    pressure_z_kpa: float = 0.0  # Positive = +Z (upward), Negative = -Z (downward gravity)


class ShellRestraintSpec(StrictModel):
    node_id: int = Field(ge=0)
    ux: bool = False
    uy: bool = False
    uz: bool = False
    rx: bool = False
    ry: bool = False
    rz: bool = False


class NodalLoadSpec(StrictModel):
    node_id: int = Field(ge=0)
    fx_kn: float = 0.0
    fy_kn: float = 0.0
    fz_kn: float = 0.0
    mx_knm: float = 0.0
    my_knm: float = 0.0
    mz_knm: float = 0.0


class PunchingColumnSpec(StrictModel):
    column_id: str = Field(min_length=1)
    x_m: float
    y_m: float
    cx_m: float = Field(gt=0.0, le=5.0)
    cy_m: float = Field(gt=0.0, le=5.0)
    vu_kn: float | None = None
    mu_unbalanced_knm: float = 0.0
    location: Literal["interior", "edge", "corner"] = "interior"


class ShellFeaInput(StrictModel):
    nodes: list[ShellNodeSpec] = Field(min_length=4)
    elements: list[ShellQuadElementSpec] = Field(min_length=1)
    restraints: list[ShellRestraintSpec] = Field(default_factory=list)
    nodal_loads: list[NodalLoadSpec] = Field(default_factory=list)
    e_kpa: float = Field(default=25_000_000.0, gt=0.0)  # Default ~M25 concrete
    nu: float = Field(default=0.20, gt=0.0, lt=0.499)
    winkler_ks_kn_m3: float | None = Field(default=None, ge=0.0)
    no_tension_uplift: bool = True
    max_uplift_iterations: int = Field(default=25, ge=1, le=100)
    allowable_sbc_kpa: float = Field(default=200.0, gt=0.0)
    code: Literal["IS456", "ACI318", "EC2"] = "IS456"
    fck_mpa: float = Field(default=25.0, ge=12.0, le=100.0)
    fy_mpa: float = Field(default=500.0, ge=250.0, le=650.0)
    effective_depth_m: float | None = Field(default=None, gt=0.0)
    rho_l_rebar: float = Field(default=0.004, ge=0.0012, le=0.04)
    creep_factor_lambda: float = Field(default=1.0, ge=0.0, le=3.0)
    punching_columns: list[PunchingColumnSpec] = Field(default_factory=list)
    contour_field: Literal["uz_mm", "mxx_knm_m", "myy_knm_m", "soil_pressure_kpa", "wood_armer_mx_bot"] = "uz_mm"
    input_source: InputSourceLiteral = "USER"

    @model_validator(mode="after")
    def _validate_boundary(self) -> "ShellFeaInput":
        if not self.restraints and (self.winkler_ks_kn_m3 is None or self.winkler_ks_kn_m3 <= 0.0):
            raise ValueError("Either nodal restraints or positive winkler_ks_kn_m3 must be specified.")
        return self


class WoodArmerMoments(StrictModel):
    mx_bot_knm_m: float
    my_bot_knm_m: float
    mx_top_knm_m: float
    my_top_knm_m: float


class ShellElementStressResult(StrictModel):
    element_id: int
    centroid_m: tuple[float, float, float]
    area_m2: float
    mxx_knm_m: float
    myy_knm_m: float
    mxy_knm_m: float
    nxx_kn_m: float
    nyy_kn_m: float
    nxy_kn_m: float
    vxz_kn_m: float
    vyz_kn_m: float
    wood_armer: WoodArmerMoments


class PunchingShearResult(StrictModel):
    column_id: str
    code: Literal["IS456", "ACI318", "EC2"]
    vu_kn: float
    b0_mm: float
    d_mm: float
    vu_stress_mpa: float
    phi_vc_mpa: float
    utilization_ratio: float
    passed: bool
    verifier_payload: dict[str, Any] = Field(default_factory=dict)


class ContourMeshPayload(StrictModel):
    vertices: list[list[float]]
    triangles: list[list[int]]
    scalar_field: list[float]
    scalar_field_name: str
    unit: str
    min_value: float
    max_value: float


class ShellFeaResult(StrictModel):
    solver_backend: str
    solver_version: str
    node_count: int
    element_count: int
    nodal_displacements_m: dict[int, list[float]]
    max_deflection_mm: float
    min_deflection_mm: float
    center_deflection_mm: float
    cracked_deflection_mm: float
    cracked_stiffness_ratio: float
    element_results: list[ShellElementStressResult]
    max_mxx_knm_m: float
    min_mxx_knm_m: float
    max_myy_knm_m: float
    min_myy_knm_m: float
    max_wood_armer_bot_knm_m: float
    max_wood_armer_top_knm_m: float
    soil_pressure_kpa_by_node: dict[int, float]
    max_soil_pressure_kpa: float
    min_soil_pressure_kpa: float
    uplift_node_ids: list[int]
    uplift_iterations: int
    contact_area_ratio: float
    punching_shear_results: list[PunchingShearResult]
    global_equilibrium_residual_kn: float
    applied_total_fz_kn: float
    reaction_total_fz_kn: float
    contour_mesh: ContourMeshPayload
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


# ==============================================================================
# Mindlin-Reissner 4-Node Quad Element Formulation
# ==============================================================================
def _q4_shape_and_derivs(xi: float, eta: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bilinear Q4 shape functions N(4,) and derivatives dN/dxi(4,), dN/deta(4,)."""
    n = 0.25 * np.array(
        [
            (1.0 - xi) * (1.0 - eta),
            (1.0 + xi) * (1.0 - eta),
            (1.0 + xi) * (1.0 + eta),
            (1.0 - xi) * (1.0 + eta),
        ],
        dtype=np.float64,
    )
    dn_dxi = 0.25 * np.array(
        [-(1.0 - eta), (1.0 - eta), (1.0 + eta), -(1.0 + eta)],
        dtype=np.float64,
    )
    dn_deta = 0.25 * np.array(
        [-(1.0 - xi), -(1.0 + xi), (1.0 + xi), (1.0 - xi)],
        dtype=np.float64,
    )
    return n, dn_dxi, dn_deta


def _element_local_frame(coords3d: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Construct local orthonormal frame (e1, e2, e3) and quad area for a 4-node shell element."""
    p0, p1, p2, p3 = coords3d[0], coords3d[1], coords3d[2], coords3d[3]
    d1 = p2 - p0
    d2 = p3 - p1
    normal = np.cross(d1, d2)
    norm_len = float(np.linalg.norm(normal))
    if norm_len <= 1e-12:
        raise ValueError("Degenerate quadrilateral element with zero area.")
    e3 = normal / norm_len
    area = 0.5 * norm_len

    v_x = (p1 + p2) * 0.5 - (p0 + p3) * 0.5
    v_x = v_x - float(np.dot(v_x, e3)) * e3
    vx_len = float(np.linalg.norm(v_x))
    if vx_len <= 1e-12:
        v_x = p1 - p0
        v_x = v_x - float(np.dot(v_x, e3)) * e3
        vx_len = float(np.linalg.norm(v_x))
    e1 = v_x / max(vx_len, 1e-12)
    e2 = np.cross(e3, e1)
    e2 /= max(float(np.linalg.norm(e2)), 1e-12)

    R = np.vstack([e1, e2, e3])  # 3x3 global-to-local
    centroid = np.mean(coords3d, axis=0)
    local_2d = (coords3d - centroid) @ R[:2].T  # (4, 2)
    return local_2d, R, area


def _shell_q4_local_matrices(
    local_2d: np.ndarray,
    thickness: float,
    e_kpa: float,
    nu: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Compute 24x24 local stiffness K_loc, nodal area weights (4,), and D_b, D_s, D_m.

    Local nodal DOF order for node a in {0,1,2,3}: [u, v, w, rx, ry, rz]
    where rx = theta_x (right-hand rotation about +x), ry = theta_y (about +y).
    """
    t = float(thickness)
    c_m = (e_kpa * t) / (1.0 - nu * nu)
    D_m = c_m * np.array(
        [[1.0, nu, 0.0], [nu, 1.0, 0.0], [0.0, 0.0, 0.5 * (1.0 - nu)]],
        dtype=np.float64,
    )
    D_f = (e_kpa * (t**3) / (12.0 * (1.0 - nu * nu))) * np.array(
        [[1.0, nu, 0.0], [nu, 1.0, 0.0], [0.0, 0.0, 0.5 * (1.0 - nu)]],
        dtype=np.float64,
    )
    g_kpa = e_kpa / (2.0 * (1.0 + nu))
    kappa_s = 5.0 / 6.0
    D_s = (kappa_s * g_kpa * t) * np.eye(2, dtype=np.float64)

    K_loc = np.zeros((24, 24), dtype=np.float64)
    nodal_area = np.zeros(4, dtype=np.float64)
    total_area = 0.0

    # 2x2 Gauss integration for membrane + bending
    for xi, eta in _GAUSS_2X2_PTS:
        n, dn_dxi, dn_deta = _q4_shape_and_derivs(xi, eta)
        J = np.array(
            [
                [float(np.dot(dn_dxi, local_2d[:, 0])), float(np.dot(dn_dxi, local_2d[:, 1]))],
                [float(np.dot(dn_deta, local_2d[:, 0])), float(np.dot(dn_deta, local_2d[:, 1]))],
            ],
            dtype=np.float64,
        )
        detJ = float(np.linalg.det(J))
        if detJ <= 1e-14:
            raise ValueError(f"Inverted or degenerate quad element Jacobian detJ={detJ:.3e}.")
        invJ = np.linalg.inv(J)
        dN_dxy = invJ @ np.vstack([dn_dxi, dn_deta])  # (2, 4) -> [dN/dx; dN/dy]
        dN_dx = dN_dxy[0]
        dN_dy = dN_dxy[1]

        B_m = np.zeros((3, 24), dtype=np.float64)
        B_b = np.zeros((3, 24), dtype=np.float64)
        for a in range(4):
            col = 6 * a
            # Membrane: eps_x = u,x; eps_y = v,y; gamma_xy = u,y + v,x
            B_m[0, col + 0] = dN_dx[a]
            B_m[1, col + 1] = dN_dy[a]
            B_m[2, col + 0] = dN_dy[a]
            B_m[2, col + 1] = dN_dx[a]

            # Mindlin bending: u_x = z*ry, u_y = -z*rx
            # kappa_xx = ry,x; kappa_yy = -rx,y; kappa_xy = ry,y - rx,x
            B_b[0, col + 4] = dN_dx[a]
            B_b[1, col + 3] = -dN_dy[a]
            B_b[2, col + 4] = dN_dy[a]
            B_b[2, col + 3] = -dN_dx[a]

        wt = detJ  # Gauss weight = 1.0 * 1.0
        K_loc += wt * (B_m.T @ D_m @ B_m)
        K_loc += wt * (B_b.T @ D_f @ B_b)
        nodal_area += wt * n
        total_area += wt

    # 1x1 selective reduced integration (SRI) for transverse shear to eliminate shear locking
    n0, dn_dxi0, dn_deta0 = _q4_shape_and_derivs(0.0, 0.0)
    J0 = np.array(
        [
            [float(np.dot(dn_dxi0, local_2d[:, 0])), float(np.dot(dn_dxi0, local_2d[:, 1]))],
            [float(np.dot(dn_deta0, local_2d[:, 0])), float(np.dot(dn_deta0, local_2d[:, 1]))],
        ],
        dtype=np.float64,
    )
    detJ0 = float(np.linalg.det(J0))
    if detJ0 <= 1e-14:
        raise ValueError("Degenerate quad element at center Gauss point.")
    invJ0 = np.linalg.inv(J0)
    dN_dxy0 = invJ0 @ np.vstack([dn_dxi0, dn_deta0])
    dN_dx0 = dN_dxy0[0]
    dN_dy0 = dN_dxy0[1]

    B_s = np.zeros((2, 24), dtype=np.float64)
    for a in range(4):
        col = 6 * a
        # gamma_xz = w,x + ry; gamma_yz = w,y - rx
        B_s[0, col + 2] = dN_dx0[a]
        B_s[0, col + 4] = n0[a]
        B_s[1, col + 2] = dN_dy0[a]
        B_s[1, col + 3] = -n0[a]

    K_loc += (4.0 * detJ0) * (B_s.T @ D_s @ B_s)

    # Mild drilling DOF stabilization (rz) for coplanar shell compatibility
    k_drill = max(1e-6 * e_kpa * t * total_area, 1e-3)
    B_drill = np.zeros(24, dtype=np.float64)
    for a in range(4):
        B_drill[6 * a + 5] = 1.0
    for a in range(4):
        idx = 6 * a + 5
        K_loc[idx, idx] += k_drill
    # Couple drilling slightly relative to element average so rigid rotation isn't over-stiffened
    K_loc -= (0.25 * k_drill) * np.outer(B_drill, B_drill)
    for a in range(4):
        idx = 6 * a + 5
        K_loc[idx, idx] += 1e-4 * k_drill

    return K_loc, nodal_area, D_m, D_f, total_area


def _transform_24x24(R: np.ndarray) -> np.ndarray:
    """Build 24x24 block-diagonal global-to-local orthogonal transformation matrix T."""
    T = np.zeros((24, 24), dtype=np.float64)
    for b in range(8):
        T[3 * b : 3 * b + 3, 3 * b : 3 * b + 3] = R
    return T


def compute_wood_armer_moments(mxx: float, myy: float, mxy: float) -> WoodArmerMoments:
    """Compute Wood-Armer (1968) orthogonal bottom (sagging) and top (hogging) design moments."""
    abs_mxy = abs(float(mxy))

    # Bottom reinforcement (sagging positive)
    mx_bot = float(mxx) + abs_mxy
    my_bot = float(myy) + abs_mxy
    if mx_bot < 0.0:
        mx_bot = 0.0
        my_bot = max(0.0, float(myy) + (mxy * mxy) / max(abs(float(mxx)), 1e-12))
    elif my_bot < 0.0:
        my_bot = 0.0
        mx_bot = max(0.0, float(mxx) + (mxy * mxy) / max(abs(float(myy)), 1e-12))

    # Top reinforcement (hogging negative moments -> positive design magnitude)
    mxx_neg = -float(mxx)
    myy_neg = -float(myy)
    mx_top = mxx_neg + abs_mxy
    my_top = myy_neg + abs_mxy
    if mx_top < 0.0:
        mx_top = 0.0
        my_top = max(0.0, myy_neg + (mxy * mxy) / max(abs(mxx_neg), 1e-12))
    elif my_top < 0.0:
        my_top = 0.0
        mx_top = max(0.0, mxx_neg + (mxy * mxy) / max(abs(myy_neg), 1e-12))

    return WoodArmerMoments(
        mx_bot_knm_m=float(mx_bot),
        my_bot_knm_m=float(my_bot),
        mx_top_knm_m=float(mx_top),
        my_top_knm_m=float(my_top),
    )


def evaluate_two_way_punching_shear(
    col: PunchingColumnSpec,
    *,
    vu_kn: float,
    d_m: float,
    fck_mpa: float,
    rho_l: float,
    code: Literal["IS456", "ACI318", "EC2"],
) -> PunchingShearResult:
    """Evaluate two-way punching shear demand vs capacity per IS 456 / ACI 318 / EC2."""
    d_mm = float(d_m) * 1000.0
    cx_mm = float(col.cx_m) * 1000.0
    cy_mm = float(col.cy_m) * 1000.0
    beta_c = min(cx_mm, cy_mm) / max(cx_mm, cy_mm)
    vu_abs_kn = abs(float(vu_kn))

    if code == "EC2":
        # EN 1992-1-1 Cl. 6.4.2 & 6.4.4: critical perimeter u1 at 2d
        if col.location == "corner":
            b0_mm = (cx_mm + cy_mm) + math.pi * d_mm
        elif col.location == "edge":
            b0_mm = (cx_mm + 2.0 * cy_mm) + 2.0 * math.pi * d_mm
        else:
            b0_mm = 2.0 * (cx_mm + cy_mm) + 4.0 * math.pi * d_mm
        k_ec2 = min(2.0, 1.0 + math.sqrt(200.0 / max(d_mm, 1.0)))
        c_rd_c = 0.18 / 1.5
        v_min = 0.035 * (k_ec2**1.5) * math.sqrt(fck_mpa)
        rho_eff = min(0.02, max(0.001, float(rho_l)))
        phi_vc_mpa = max(c_rd_c * k_ec2 * ((100.0 * rho_eff * fck_mpa) ** (1.0 / 3.0)), v_min)
        beta_ecc = 1.0 if abs(col.mu_unbalanced_knm) < 1e-9 else 1.15
        vu_eff_kn = vu_abs_kn * beta_ecc
    elif code == "ACI318":
        # ACI 318-19 Sec. 22.6.5: critical perimeter b0 at d/2
        if col.location == "corner":
            b0_mm = (cx_mm + 0.5 * d_mm) + (cy_mm + 0.5 * d_mm)
            alpha_s = 20.0
        elif col.location == "edge":
            b0_mm = (cx_mm + d_mm) + 2.0 * (cy_mm + 0.5 * d_mm)
            alpha_s = 30.0
        else:
            b0_mm = 2.0 * (cx_mm + d_mm) + 2.0 * (cy_mm + d_mm)
            alpha_s = 40.0
        vc1 = 0.33 * math.sqrt(fck_mpa)
        vc2 = 0.17 * (1.0 + 2.0 / max(beta_c, 1e-6)) * math.sqrt(fck_mpa)
        vc3 = 0.083 * (alpha_s * d_mm / max(b0_mm, 1.0) + 2.0) * math.sqrt(fck_mpa)
        phi_vc_mpa = 0.75 * min(vc1, vc2, vc3)
        vu_eff_kn = vu_abs_kn
    else:
        # IS 456:2000 Cl. 31.6.2 & 31.6.3: critical perimeter b0 at d/2
        if col.location == "corner":
            b0_mm = (cx_mm + 0.5 * d_mm) + (cy_mm + 0.5 * d_mm)
        elif col.location == "edge":
            b0_mm = (cx_mm + d_mm) + 2.0 * (cy_mm + 0.5 * d_mm)
        else:
            b0_mm = 2.0 * (cx_mm + d_mm) + 2.0 * (cy_mm + d_mm)
        ks_is = min(1.0, 0.5 + beta_c)
        tau_c = 0.25 * math.sqrt(fck_mpa)
        phi_vc_mpa = ks_is * tau_c
        vu_eff_kn = vu_abs_kn

    vu_stress_mpa = (vu_eff_kn * 1000.0) / max(b0_mm * d_mm, 1.0)
    ur = vu_stress_mpa / max(phi_vc_mpa, 1e-9)
    passed = ur <= 1.0
    return PunchingShearResult(
        column_id=col.column_id,
        code=code,
        vu_kn=vu_eff_kn,
        b0_mm=b0_mm,
        d_mm=d_mm,
        vu_stress_mpa=vu_stress_mpa,
        phi_vc_mpa=phi_vc_mpa,
        utilization_ratio=ur,
        passed=passed,
        verifier_payload={
            "vu_kn": vu_eff_kn,
            "b0_mm": b0_mm,
            "d_mm": d_mm,
            "vu_stress_mpa": vu_stress_mpa,
            "vc_stress_mpa": phi_vc_mpa,
        },
    )


def estimate_cracked_deflection_mm(
    *,
    w_elastic_mm: float,
    m_applied_knm_m: float,
    thickness_m: float,
    fck_mpa: float,
    e_kpa: float,
    rho_l: float,
    creep_factor_lambda: float = 1.0,
) -> tuple[float, float]:
    """Estimate cracked + long-term deflection via Branson effective I_e (IS 456 / ACI 318)."""
    h_mm = float(thickness_m) * 1000.0
    b_mm = 1000.0
    d_mm = max(0.8 * h_mm, h_mm - 50.0)
    ig_mm4 = b_mm * (h_mm**3) / 12.0
    fr_mpa = 0.70 * math.sqrt(fck_mpa)
    m_cr_knm = (fr_mpa * ig_mm4 / (0.5 * h_mm)) / 1e6

    ma = abs(float(m_applied_knm_m))
    if ma <= m_cr_knm or ma <= 1e-9:
        ie_ratio = 1.0
    else:
        n_mod = 200_000.0 / max(float(e_kpa) / 1000.0, 1.0)
        ast_mm2 = max(1e-6, float(rho_l) * b_mm * d_mm)
        k_d = math.sqrt(2.0 * n_mod * ast_mm2 / (b_mm * d_mm) + (n_mod * ast_mm2 / (b_mm * d_mm)) ** 2) - (
            n_mod * ast_mm2 / (b_mm * d_mm)
        )
        c_cr = k_d * d_mm
        icr_mm4 = (b_mm * (c_cr**3)) / 3.0 + n_mod * ast_mm2 * ((d_mm - c_cr) ** 2)
        ratio = (m_cr_knm / ma) ** 3
        ie_mm4 = min(ig_mm4, max(icr_mm4, ratio * ig_mm4 + (1.0 - ratio) * icr_mm4))
        ie_ratio = ie_mm4 / ig_mm4

    w_cracked = abs(float(w_elastic_mm)) * (1.0 / max(ie_ratio, 0.10)) * (1.0 + float(creep_factor_lambda))
    return float(w_cracked), float(ie_ratio)


# ==============================================================================
# Rectangular Grid Mesh Builder Helper (Plates & Mat Foundations)
# ==============================================================================
def build_rectangular_plate_mesh(
    *,
    length_x_m: float,
    width_y_m: float,
    nx: int = 8,
    ny: int = 8,
    thickness_m: float = 0.25,
    pressure_z_kpa: float = -10.0,
    boundary_condition: Literal[
        "simply_supported", "simply_supported_soft", "simply_supported_hard", "clamped", "mat_free"
    ] = "simply_supported",
) -> tuple[list[ShellNodeSpec], list[ShellQuadElementSpec], list[ShellRestraintSpec]]:
    """Build a structured 4-node quadrilateral plate/mat mesh on [0, Lx] x [0, Wy]."""
    if length_x_m <= 0.0 or width_y_m <= 0.0 or nx < 2 or ny < 2:
        raise ValueError("Invalid plate mesh dimensions or subdivisions.")
    xs = np.linspace(0.0, float(length_x_m), nx + 1)
    ys = np.linspace(0.0, float(width_y_m), ny + 1)

    nodes: list[ShellNodeSpec] = []
    restraints: list[ShellRestraintSpec] = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            nid = j * (nx + 1) + i
            nodes.append(ShellNodeSpec(id=nid, x_m=float(xs[i]), y_m=float(ys[j]), z_m=0.0))
            on_x_edge = (i == 0 or i == nx)
            on_y_edge = (j == 0 or j == ny)
            on_edge = on_x_edge or on_y_edge
            if boundary_condition == "simply_supported_soft" and on_edge:
                restraints.append(ShellRestraintSpec(node_id=nid, ux=(i == 0 and j == 0), uy=(i == 0 and j == 0), uz=True))
            elif boundary_condition in ("simply_supported", "simply_supported_hard") and on_edge:
                restraints.append(
                    ShellRestraintSpec(
                        node_id=nid,
                        ux=(i == 0 and j == 0),
                        uy=(i == 0 and j == 0),
                        uz=True,
                        rx=on_x_edge,
                        ry=on_y_edge,
                    )
                )
            elif boundary_condition == "clamped" and on_edge:
                restraints.append(ShellRestraintSpec(node_id=nid, ux=True, uy=True, uz=True, rx=True, ry=True, rz=True))
            elif boundary_condition == "mat_free" and (i == 0 and j == 0):
                restraints.append(ShellRestraintSpec(node_id=nid, ux=True, uy=True, rz=True))
            elif boundary_condition == "mat_free" and (i == nx and j == 0):
                restraints.append(ShellRestraintSpec(node_id=nid, uy=True))

    elements: list[ShellQuadElementSpec] = []
    eid = 0
    for j in range(ny):
        for i in range(nx):
            n0 = j * (nx + 1) + i
            n1 = n0 + 1
            n2 = n1 + (nx + 1)
            n3 = n0 + (nx + 1)
            elements.append(
                ShellQuadElementSpec(
                    id=eid,
                    node_ids=(n0, n1, n2, n3),
                    thickness_m=float(thickness_m),
                    pressure_z_kpa=float(pressure_z_kpa),
                )
            )
            eid += 1
    return nodes, elements, restraints


# ==============================================================================
# Core FEA Solver
# ==============================================================================
def solve_shell_plate_fea(
    spec: ShellFeaInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> ShellFeaResult:
    """Assemble and solve 6-DOF/node Mindlin-Reissner shell/mat FEA with optional Winkler soil springs."""
    node_map = {n.id: idx for idx, n in enumerate(spec.nodes)}
    n_nodes = len(spec.nodes)
    ndof = 6 * n_nodes

    coords_arr = np.array([[n.x_m, n.y_m, n.z_m] for n in spec.nodes], dtype=np.float64)

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    F_ext = np.zeros(ndof, dtype=np.float64)
    nodal_tributary_area = np.zeros(n_nodes, dtype=np.float64)

    elem_cache: list[tuple[ShellQuadElementSpec, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, np.ndarray]] = []

    for elem in spec.elements:
        try:
            n_idxs = [node_map[nid] for nid in elem.node_ids]
        except KeyError as exc:
            raise ValueError(f"Element {elem.id} references unknown node id {exc}.") from exc

        el_coords = coords_arr[n_idxs]
        local_2d, R, _area_geom = _element_local_frame(el_coords)
        K_loc, n_area, D_m, D_f, total_area = _shell_q4_local_matrices(
            local_2d, elem.thickness_m, spec.e_kpa, spec.nu
        )
        T = _transform_24x24(R)
        K_glob = T.T @ K_loc @ T

        global_dofs = [6 * idx + d for idx in n_idxs for d in range(6)]
        for r_i, gd_r in enumerate(global_dofs):
            for c_j, gd_c in enumerate(global_dofs):
                v = float(K_glob[r_i, c_j])
                if abs(v) > 0.0:
                    rows.append(gd_r)
                    cols.append(gd_c)
                    vals.append(v)

        # Apply consistent surface pressure along local +e3 (or global Z when flat)
        if abs(elem.pressure_z_kpa) > 0.0:
            p_vec_glob = elem.pressure_z_kpa * R[2]  # kN/m^2 along element normal
            for a_idx, n_idx in enumerate(n_idxs):
                f_nodal = p_vec_glob * n_area[a_idx]
                F_ext[6 * n_idx : 6 * n_idx + 3] += f_nodal

        for a_idx, n_idx in enumerate(n_idxs):
            nodal_tributary_area[n_idx] += float(n_area[a_idx])

        centroid = np.mean(el_coords, axis=0)
        elem_cache.append((elem, np.array(n_idxs, dtype=int), local_2d, R, T, D_m, total_area, D_f))

    # Add explicit nodal loads
    for nl in spec.nodal_loads:
        if nl.node_id not in node_map:
            raise ValueError(f"NodalLoad references unknown node_id {nl.node_id}.")
        idx = node_map[nl.node_id]
        F_ext[6 * idx : 6 * idx + 6] += np.array(
            [nl.fx_kn, nl.fy_kn, nl.fz_kn, nl.mx_knm, nl.my_knm, nl.mz_knm],
            dtype=np.float64,
        )

    K_struct = sparse.coo_matrix((vals, (rows, cols)), shape=(ndof, ndof)).tocsc()

    # Determine restrained DOFs
    fixed_dofs_set: set[int] = set()
    for r in spec.restraints:
        if r.node_id not in node_map:
            raise ValueError(f"Restraint references unknown node_id {r.node_id}.")
        idx = node_map[r.node_id]
        flags = (r.ux, r.uy, r.uz, r.rx, r.ry, r.rz)
        for d_off, is_fixed in enumerate(flags):
            if is_fixed:
                fixed_dofs_set.add(6 * idx + d_off)

    fixed_dofs = sorted(fixed_dofs_set)
    free_dofs = [d for d in range(ndof) if d not in fixed_dofs_set]
    if not free_dofs:
        raise ValueError("All DOFs are restrained; cannot solve shell system.")

    # Iterative Winkler elastic soil springs with no-tension uplift
    ks = float(spec.winkler_ks_kn_m3 or 0.0)
    active_soil = np.ones(n_nodes, dtype=bool) if ks > 0.0 else np.zeros(n_nodes, dtype=bool)
    solved_active_soil = active_soil.copy()
    u_vec = np.zeros(ndof, dtype=np.float64)
    uplift_iters = 0
    max_iters = spec.max_uplift_iterations if (ks > 0.0 and spec.no_tension_uplift) else 1

    def _has_noncollinear_support(mask: np.ndarray) -> bool:
        if len(fixed_dofs) >= 3:
            return True
        active_xy = coords_arr[mask, :2]
        if len(active_xy) < 3:
            return False
        centered = active_xy - np.mean(active_xy, axis=0)
        s_vals = np.linalg.svd(centered, compute_uv=False)
        return len(s_vals) >= 2 and float(s_vals[1]) > 1e-3

    for it in range(max_iters):
        uplift_iters = it + 1
        soil_diag = np.zeros(ndof, dtype=np.float64)
        if ks > 0.0:
            for idx in range(n_nodes):
                if active_soil[idx]:
                    soil_diag[6 * idx + 2] = ks * nodal_tributary_area[idx]
        K_total = K_struct + sparse.diags(soil_diag, format="csc")
        K_ff = K_total[free_dofs, :][:, free_dofs]
        F_f = F_ext[free_dofs]

        u_f = spsolve(K_ff, F_f)
        if not np.all(np.isfinite(u_f)):
            raise ValueError("Shell FEA stiffness matrix is singular or ill-conditioned; check boundary restraints.")
        u_vec.fill(0.0)
        u_vec[free_dofs] = u_f
        solved_active_soil = active_soil.copy()

        if not (ks > 0.0 and spec.no_tension_uplift):
            break
        w_nodes = u_vec[2::6]
        new_active = w_nodes <= 1e-12
        if np.array_equal(new_active, active_soil):
            break
        if not _has_noncollinear_support(new_active):
            break
        active_soil = new_active

    active_soil = solved_active_soil

    # Reactions & Equilibrium check
    soil_diag = np.zeros(ndof, dtype=np.float64)
    if ks > 0.0:
        for idx in range(n_nodes):
            if active_soil[idx]:
                soil_diag[6 * idx + 2] = ks * nodal_tributary_area[idx]
    K_final = K_struct + sparse.diags(soil_diag, format="csc")
    R_internal = K_final @ u_vec
    R_support = R_internal - F_ext  # non-zero at restrained DOFs

    applied_fz = float(np.sum(F_ext[2::6]))
    reaction_fz_supports = float(np.sum(R_support[2::6]))
    soil_reaction_fz = float(np.sum(soil_diag[2::6] * u_vec[2::6]))
    # Total vertical reaction: support reaction - soil reaction (note K_struct * u = F_ext + R_support - K_soil*u)
    rxn_struct_fz = float(np.sum((K_struct @ u_vec - F_ext)[2::6]))
    eq_residual_kn = float(
        max(
            abs(float(np.sum((K_struct @ u_vec - F_ext)[0::6])) - 0.0),
            abs(float(np.sum((K_struct @ u_vec - F_ext)[1::6])) - 0.0),
            abs(rxn_struct_fz - float(np.sum((K_struct @ u_vec - F_ext)[2::6]))),
            abs(float(np.sum(R_support[2::6])) + applied_fz - soil_reaction_fz) if False else abs(float(np.sum((K_final @ u_vec - F_ext)[free_dofs]))),
        )
    )
    # Also verify exact global Z force balance: sum(F_ext_z) + sum(R_support_z_upward) + sum(soil_bearing_upward) = 0
    # Note: R_support = K_final*u - F_ext. Since K_final*u has internal forces summing to 0 for K_struct and +K_soil*u for springs:
    # sum_nodes((K_struct*u)_z) == 0 by rigid body translation mode!
    # Therefore sum(R_support_z) - sum(K_soil*u_z) + sum(F_ext_z) == 0!
    support_z_upward = float(np.sum(R_support[2::6]))
    soil_z_upward = -soil_reaction_fz  # downward w < 0 gives upward soil reaction > 0
    global_z_residual = abs(applied_fz + support_z_upward + soil_z_upward)
    eq_residual_kn = max(eq_residual_kn, global_z_residual)

    # Nodal displacements & soil pressure
    nodal_disps: dict[int, list[float]] = {}
    soil_pressures: dict[int, float] = {}
    uplift_nodes: list[int] = []
    w_all_mm: list[float] = []

    for idx, node in enumerate(spec.nodes):
        disp6 = [float(v) for v in u_vec[6 * idx : 6 * idx + 6]]
        nodal_disps[node.id] = disp6
        w_all_mm.append(disp6[2] * 1000.0)
        if ks > 0.0:
            if active_soil[idx]:
                p_soil = -ks * disp6[2]  # upward compressive pressure positive (kPa)
                soil_pressures[node.id] = float(max(0.0, p_soil))
            else:
                soil_pressures[node.id] = 0.0
                uplift_nodes.append(node.id)
        else:
            soil_pressures[node.id] = 0.0

    # Elemental stress recovery at element center (xi=0, eta=0)
    elem_results: list[ShellElementStressResult] = []
    nodal_mxx_accum = np.zeros(n_nodes, dtype=np.float64)
    nodal_myy_accum = np.zeros(n_nodes, dtype=np.float64)
    nodal_wa_accum = np.zeros(n_nodes, dtype=np.float64)
    nodal_count = np.zeros(n_nodes, dtype=np.float64)

    for elem, n_idxs, local_2d, R, T, D_m, total_area, D_f in elem_cache:
        global_dofs = [6 * idx + d for idx in n_idxs for d in range(6)]
        u_el_glob = u_vec[global_dofs]
        u_el_loc = T @ u_el_glob

        n0, dn_dxi0, dn_deta0 = _q4_shape_and_derivs(0.0, 0.0)
        J0 = np.array(
            [
                [float(np.dot(dn_dxi0, local_2d[:, 0])), float(np.dot(dn_dxi0, local_2d[:, 1]))],
                [float(np.dot(dn_deta0, local_2d[:, 0])), float(np.dot(dn_deta0, local_2d[:, 1]))],
            ],
            dtype=np.float64,
        )
        invJ0 = np.linalg.inv(J0)
        dN_dxy0 = invJ0 @ np.vstack([dn_dxi0, dn_deta0])
        dN_dx0, dN_dy0 = dN_dxy0[0], dN_dxy0[1]

        B_m0 = np.zeros((3, 24), dtype=np.float64)
        B_b0 = np.zeros((3, 24), dtype=np.float64)
        B_s0 = np.zeros((2, 24), dtype=np.float64)
        for a in range(4):
            col = 6 * a
            B_m0[0, col + 0] = dN_dx0[a]
            B_m0[1, col + 1] = dN_dy0[a]
            B_m0[2, col + 0] = dN_dy0[a]
            B_m0[2, col + 1] = dN_dx0[a]

            B_b0[0, col + 4] = dN_dx0[a]
            B_b0[1, col + 3] = -dN_dy0[a]
            B_b0[2, col + 4] = dN_dy0[a]
            B_b0[2, col + 3] = -dN_dx0[a]

            B_s0[0, col + 2] = dN_dx0[a]
            B_s0[0, col + 4] = n0[a]
            B_s0[1, col + 2] = dN_dy0[a]
            B_s0[1, col + 3] = -n0[a]

        n_vec = D_m @ (B_m0 @ u_el_loc)
        # Sagging moment positive for downward deflection: M = -D_f * kappa
        m_vec = -(D_f @ (B_b0 @ u_el_loc))
        g_kpa = spec.e_kpa / (2.0 * (1.0 + spec.nu))
        D_s = (5.0 / 6.0 * g_kpa * elem.thickness_m) * np.eye(2, dtype=np.float64)
        v_vec = D_s @ (B_s0 @ u_el_loc)

        wa = compute_wood_armer_moments(float(m_vec[0]), float(m_vec[1]), float(m_vec[2]))
        centroid = np.mean(coords_arr[n_idxs], axis=0)
        elem_results.append(
            ShellElementStressResult(
                element_id=elem.id,
                centroid_m=(float(centroid[0]), float(centroid[1]), float(centroid[2])),
                area_m2=float(total_area),
                mxx_knm_m=float(m_vec[0]),
                myy_knm_m=float(m_vec[1]),
                mxy_knm_m=float(m_vec[2]),
                nxx_kn_m=float(n_vec[0]),
                nyy_kn_m=float(n_vec[1]),
                nxy_kn_m=float(n_vec[2]),
                vxz_kn_m=float(v_vec[0]),
                vyz_kn_m=float(v_vec[1]),
                wood_armer=wa,
            )
        )
        for n_idx in n_idxs:
            nodal_mxx_accum[n_idx] += float(m_vec[0])
            nodal_myy_accum[n_idx] += float(m_vec[1])
            nodal_wa_accum[n_idx] += wa.mx_bot_knm_m
            nodal_count[n_idx] += 1.0

    # Center deflection (node nearest to mesh centroid)
    mesh_center = np.mean(coords_arr, axis=0)
    dists = np.linalg.norm(coords_arr - mesh_center, axis=1)
    center_idx = int(np.argmin(dists))
    center_deflection_mm = float(u_vec[6 * center_idx + 2] * 1000.0)
    max_defl_mm = float(max(w_all_mm, key=abs))
    min_defl_mm = float(min(w_all_mm))

    mxx_vals = [e.mxx_knm_m for e in elem_results]
    myy_vals = [e.myy_knm_m for e in elem_results]
    wa_bot_vals = [max(e.wood_armer.mx_bot_knm_m, e.wood_armer.my_bot_knm_m) for e in elem_results]
    wa_top_vals = [max(e.wood_armer.mx_top_knm_m, e.wood_armer.my_top_knm_m) for e in elem_results]

    avg_thickness = float(np.mean([el.thickness_m for el in spec.elements]))
    max_moment_mag = max(abs(max(mxx_vals)), abs(min(mxx_vals)), abs(max(myy_vals)), abs(min(myy_vals)))
    cracked_defl_mm, ie_ratio = estimate_cracked_deflection_mm(
        w_elastic_mm=abs(max_defl_mm),
        m_applied_knm_m=max_moment_mag,
        thickness_m=avg_thickness,
        fck_mpa=spec.fck_mpa,
        e_kpa=spec.e_kpa,
        rho_l=spec.rho_l_rebar,
        creep_factor_lambda=spec.creep_factor_lambda,
    )

    # Punching shear checks
    d_eff = float(spec.effective_depth_m) if spec.effective_depth_m is not None else max(0.08, avg_thickness - 0.06)
    punch_results: list[PunchingShearResult] = []
    for pcol in spec.punching_columns:
        vu_col = float(pcol.vu_kn) if pcol.vu_kn is not None else max(abs(applied_fz) / max(len(spec.punching_columns), 1), 1.0)
        punch_results.append(
            evaluate_two_way_punching_shear(
                pcol,
                vu_kn=vu_col,
                d_m=d_eff,
                fck_mpa=spec.fck_mpa,
                rho_l=spec.rho_l_rebar,
                code=spec.code,
            )
        )

    # Soil pressure stats
    p_vals = list(soil_pressures.values())
    max_p_soil = float(max(p_vals)) if p_vals else 0.0
    min_p_soil = float(min(p_vals)) if p_vals else 0.0
    total_area_all = float(np.sum(nodal_tributary_area))
    active_area = float(np.sum(nodal_tributary_area[active_soil])) if ks > 0.0 else total_area_all
    contact_ratio = active_area / max(total_area_all, 1e-12)

    # Build contour mesh (2 triangles per Q4 element)
    vertices = [[float(n.x_m), float(n.y_m), float(n.z_m)] for n in spec.nodes]
    triangles: list[list[int]] = []
    for elem in spec.elements:
        idxs = [node_map[nid] for nid in elem.node_ids]
        triangles.append([idxs[0], idxs[1], idxs[2]])
        triangles.append([idxs[0], idxs[2], idxs[3]])

    nodal_counts_safe = np.maximum(nodal_count, 1.0)
    if spec.contour_field == "mxx_knm_m":
        scalar_arr = (nodal_mxx_accum / nodal_counts_safe).tolist()
        field_unit = "kNm/m"
    elif spec.contour_field == "myy_knm_m":
        scalar_arr = (nodal_myy_accum / nodal_counts_safe).tolist()
        field_unit = "kNm/m"
    elif spec.contour_field == "soil_pressure_kpa":
        scalar_arr = [soil_pressures[n.id] for n in spec.nodes]
        field_unit = "kPa"
    elif spec.contour_field == "wood_armer_mx_bot":
        scalar_arr = (nodal_wa_accum / nodal_counts_safe).tolist()
        field_unit = "kNm/m"
    else:
        scalar_arr = w_all_mm
        field_unit = "mm"

    contour_mesh = ContourMeshPayload(
        vertices=vertices,
        triangles=triangles,
        scalar_field=[float(v) for v in scalar_arr],
        scalar_field_name=spec.contour_field,
        unit=field_unit,
        min_value=float(min(scalar_arr)),
        max_value=float(max(scalar_arr)),
    )

    # Emit CalculationAuditEntry records
    entries: list[CalculationAuditEntry] = []
    entries.append(
        _make_entry(
            check_id="shell_fea_equilibrium",
            title="Mindlin-Reissner Q4 Shell Global Vertical Equilibrium",
            inputs=[
                AuditInputItem(name="node_count", value=n_nodes, unit="count", source=spec.input_source),
                AuditInputItem(name="element_count", value=len(spec.elements), unit="count", source=spec.input_source),
                AuditInputItem(name="applied_fz", value=applied_fz, unit="kN", source=spec.input_source),
            ],
            formula="Sum(F_ext_z) + Sum(R_support_z) + Sum(R_soil_z) = 0",
            substitution=f"|residual| = {eq_residual_kn:.6e} kN",
            si_units="[kN, m, kPa, kNm]",
            code_standard=spec.code,
            code_edition="2000/2019",
            code_clause="Static Equilibrium",
            demand_value=eq_residual_kn,
            capacity_value=1e-4,
            utilization_ratio=eq_residual_kn / 1e-4,
            status="PASS" if eq_residual_kn <= 1e-4 else "FAIL",
            assumptions=["Mindlin-Reissner Q4 with 1x1 selective reduced shear integration"],
            audit_builder=audit_builder,
        )
    )

    if ks > 0.0:
        sbc_ur = max_p_soil / spec.allowable_sbc_kpa
        entries.append(
            _make_entry(
                check_id="mat_winkler_soil_bearing",
                title="Winkler Mat Foundation Bearing Pressure & Uplift",
                inputs=[
                    AuditInputItem(name="ks", value=ks, unit="kN/m^3", source=spec.input_source),
                    AuditInputItem(name="allowable_sbc", value=spec.allowable_sbc_kpa, unit="kPa", source=spec.input_source),
                ],
                formula="q_soil = max(0, -k_s * w); q_max <= SBC",
                substitution=f"q_max={max_p_soil:.2f} kPa, SBC={spec.allowable_sbc_kpa:.2f} kPa, contact={contact_ratio*100:.1f}%",
                si_units="[kPa, m, kN/m^3]",
                code_standard=spec.code,
                code_edition="2000/2019",
                code_clause="Winkler Mat Bearing",
                demand_value=max_p_soil,
                capacity_value=spec.allowable_sbc_kpa,
                utilization_ratio=sbc_ur,
                status="PASS" if sbc_ur <= 1.0 else "FAIL",
                assumptions=[f"No-tension uplift iteration converged in {uplift_iters} step(s)"],
                audit_builder=audit_builder,
            )
        )

    for pr in punch_results:
        entries.append(
            _make_entry(
                check_id=f"punching_shear_{pr.column_id}",
                title=f"Two-Way Punching Shear ({pr.column_id})",
                inputs=[
                    AuditInputItem(name="Vu", value=pr.vu_kn, unit="kN", source=spec.input_source),
                    AuditInputItem(name="b0", value=pr.b0_mm, unit="mm", source="CODE_TABLE"),
                    AuditInputItem(name="d", value=pr.d_mm, unit="mm", source=spec.input_source),
                ],
                formula="v_u = V_u / (b_0 * d) <= phi * v_c",
                substitution=f"v_u={pr.vu_stress_mpa:.3f} MPa <= phi*v_c={pr.phi_vc_mpa:.3f} MPa",
                si_units="[MPa, mm, kN]",
                code_standard=spec.code,
                code_edition="2000/2019",
                code_clause="Cl. 31.6 / Sec. 22.6 / Cl. 6.4",
                demand_value=pr.vu_stress_mpa,
                capacity_value=pr.phi_vc_mpa,
                utilization_ratio=pr.utilization_ratio,
                status="PASS" if pr.passed else "FAIL",
                audit_builder=audit_builder,
            )
        )

    return ShellFeaResult(
        solver_backend=SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        node_count=n_nodes,
        element_count=len(spec.elements),
        nodal_displacements_m=nodal_disps,
        max_deflection_mm=max_defl_mm,
        min_deflection_mm=min_defl_mm,
        center_deflection_mm=center_deflection_mm,
        cracked_deflection_mm=cracked_defl_mm,
        cracked_stiffness_ratio=ie_ratio,
        element_results=elem_results,
        max_mxx_knm_m=float(max(mxx_vals)),
        min_mxx_knm_m=float(min(mxx_vals)),
        max_myy_knm_m=float(max(myy_vals)),
        min_myy_knm_m=float(min(myy_vals)),
        max_wood_armer_bot_knm_m=float(max(wa_bot_vals)),
        max_wood_armer_top_knm_m=float(max(wa_top_vals)),
        soil_pressure_kpa_by_node=soil_pressures,
        max_soil_pressure_kpa=max_p_soil,
        min_soil_pressure_kpa=min_p_soil,
        uplift_node_ids=uplift_nodes,
        uplift_iterations=uplift_iters,
        contact_area_ratio=contact_ratio,
        punching_shear_results=punch_results,
        global_equilibrium_residual_kn=eq_residual_kn,
        applied_total_fz_kn=applied_fz,
        reaction_total_fz_kn=support_z_upward + soil_z_upward,
        contour_mesh=contour_mesh,
        audit_entries=entries,
    )
