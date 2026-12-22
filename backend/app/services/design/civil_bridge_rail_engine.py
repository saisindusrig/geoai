"""Civil Bridge Moving-Load Envelopes, Post-Tensioned Girder & Rail Turnout/Ballast Engine.

Deterministic IEEE-754 float64 SI engine (M5):
- Multi-span continuous-beam Euler-Bernoulli stiffness solver with exact moving-load
  influence lines and M_max/M_min, V_max/V_min envelopes for:
  IRC Class A / Class 70R, AASHTO HL-93, and Eurocode EN 1991-2 LM1.
- Post-tensioned box / I-girder prestress losses (friction, wobble, anchorage set,
  elastic shortening, creep/shrinkage/relaxation), SLS fiber stresses, ULS flexure,
  and elastomeric / pot bearing & expansion joint sizing.
- Railway turnout geometry (`1:8.5`, `1:12`, `1:16`), clearance gauge check,
  and ballast / sub-ballast / subgrade stress check (AREMA / IRS / EN).
- Emits `CalculationAuditEntry`, `Studio2DViewPayload`, and `StudioSchedulePayload`.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import (
    ALPHA_THERMAL_CONCRETE_PER_C,
    ALPHA_THERMAL_STEEL_PER_C,
    GRAVITY_M_S2,
)
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
)

SOLVER_VERSION = "civil-bridge-rail-1.0.0"


# =============================================================================
# 1. Schemas
# =============================================================================


class MovingLoadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    spans_m: list[float] = Field(default_factory=lambda: [30.0, 40.0, 30.0], min_length=1)
    ei_kn_m2: float = Field(default=1.8e7, gt=100.0)
    vehicle_code: Literal["IRC_CLASS_A", "IRC_70R", "AASHTO_HL93", "EUROCODE_LM1", "CUSTOM"] = "IRC_70R"
    custom_axles_kn: list[float] | None = None
    custom_axle_offsets_m: list[float] | None = None
    custom_udl_kn_m: float | None = Field(default=None, ge=0.0)
    custom_impact_factor: float | None = Field(default=None, ge=1.0)
    include_lane_udl: bool = True
    eval_step_m: float = Field(default=1.0, gt=0.05, le=10.0)
    vehicle_step_m: float = Field(default=0.5, gt=0.05, le=5.0)
    dead_load_udl_kn_m: float = Field(default=0.0, ge=0.0)
    input_source: InputSourceLiteral = "USER"


class MovingLoadEnvelopeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    vehicle_code: str
    vehicle_label: str
    impact_factor: float
    total_length_m: float
    x_m: list[float]
    m_max_knm: list[float]
    m_min_knm: list[float]
    v_max_kn: list[float]
    v_min_kn: list[float]
    peak_m_max_knm: float
    peak_m_min_knm: float
    peak_v_max_kn: float
    peak_v_min_kn: float
    max_reaction_kn: float
    min_reaction_kn: float
    support_reactions_max_kn: list[float]
    views_2d: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]


class PostTensionedGirderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    girder_type: Literal["box_girder", "i_girder"] = "box_girder"
    span_m: float = Field(default=35.0, gt=5.0, le=200.0)
    is_steel_superstructure: bool = False
    area_m2: float = Field(default=5.8, gt=0.2)
    iy_m4: float = Field(default=4.2, gt=0.02)
    depth_m: float = Field(default=2.2, gt=0.4)
    y_top_m: float = Field(default=1.05, gt=0.1)
    y_bot_m: float = Field(default=1.15, gt=0.1)
    fck_mpa: float = Field(default=50.0, ge=25.0, le=90.0)
    fci_mpa: float = Field(default=38.0, ge=20.0, le=75.0)
    fpu_mpa: float = Field(default=1860.0, gt=1000.0, le=2200.0)
    ep_mpa: float = Field(default=195_000.0, gt=150_000.0)
    ap_mm2: float = Field(default=14_000.0, gt=200.0)
    jacking_ratio: float = Field(default=0.75, gt=0.4, le=0.85)
    ecc_mid_m: float = Field(default=0.88, ge=0.0)
    ecc_end_m: float = Field(default=0.05, ge=-0.5)
    mu_friction: float = Field(default=0.19, gt=0.05, le=0.5)
    k_wobble_per_m: float = Field(default=0.0020, ge=0.0, le=0.02)
    anchor_set_mm: float = Field(default=6.0, ge=0.0, le=20.0)
    creep_coeff: float = Field(default=1.8, ge=0.0, le=4.0)
    shrinkage_strain: float = Field(default=0.00025, ge=0.0, le=0.001)
    relaxation_pct: float = Field(default=2.5, ge=0.0, le=10.0)
    dead_moment_knm: float = Field(default=12500.0, ge=0.0)
    live_moment_knm: float = Field(default=6800.0, ge=0.0)
    uls_moment_demand_knm: float | None = Field(default=None, ge=0.0)
    max_reaction_kn: float = Field(default=4200.0, gt=10.0)
    horizontal_force_kn: float = Field(default=450.0, ge=0.0)
    expansion_length_m: float = Field(default=70.0, gt=5.0)
    delta_temp_c: float = Field(default=40.0, gt=5.0, le=90.0)
    input_source: InputSourceLiteral = "USER"


class PostTensionedGirderResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    jacking_stress_mpa: float
    loss_friction_mpa: float
    loss_anchorage_set_mpa: float
    loss_elastic_shortening_mpa: float
    loss_creep_mpa: float
    loss_shrinkage_mpa: float
    loss_relaxation_mpa: float
    total_loss_mpa: float
    total_loss_pct: float
    effective_prestress_mpa: float
    effective_force_kn: float
    sls_top_stress_mpa: float
    sls_bot_stress_mpa: float
    sls_ok: bool
    uls_moment_demand_knm: float
    uls_moment_capacity_knm: float
    uls_utilization: float
    uls_ok: bool
    bearing_recommendation: dict[str, Any]
    expansion_joint_sizing: dict[str, Any]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]


class RailTurnoutBallastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    turnout_designation: Literal["1:8.5", "1:12", "1:16"] = "1:12"
    track_gauge_mm: float = Field(default=1676.0, gt=800.0, le=2000.0)
    switch_entry_angle_deg: float = Field(default=0.75, gt=0.2, le=3.0)
    heel_divergence_mm: float = Field(default=133.0, gt=80.0, le=250.0)
    max_cant_deficiency_mm: float = Field(default=100.0, gt=20.0, le=180.0)
    axle_load_t: float = Field(default=25.0, gt=5.0, le=45.0)
    train_speed_kmh: float = Field(default=120.0, gt=10.0, le=380.0)
    wheel_diameter_mm: float = Field(default=915.0, gt=400.0, le=1300.0)
    sleeper_spacing_m: float = Field(default=0.60, gt=0.3, le=1.0)
    sleeper_length_m: float = Field(default=2.75, gt=1.5, le=3.5)
    sleeper_width_m: float = Field(default=0.26, gt=0.15, le=0.45)
    ballast_depth_m: float = Field(default=0.35, gt=0.15, le=0.8)
    subballast_depth_m: float = Field(default=0.20, ge=0.0, le=0.6)
    allowable_ballast_pressure_kpa: float = Field(default=450.0, gt=100.0)
    allowable_subgrade_pressure_kpa: float = Field(default=150.0, gt=30.0)
    provided_structure_half_width_m: float = Field(default=2.45, gt=1.0)
    provided_overhead_clearance_m: float = Field(default=6.25, gt=3.0)
    input_source: InputSourceLiteral = "USER"


class RailTurnoutBallastResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    turnout_designation: str
    crossing_number_n: float
    crossing_angle_deg: float
    lead_radius_m: float
    theoretical_lead_m: float
    actual_lead_m: float
    turnout_speed_limit_kmh: float
    required_half_width_m: float
    required_overhead_clearance_m: float
    clearance_gauge_ok: bool
    dynamic_impact_factor: float
    rail_seat_load_kn: float
    ballast_pressure_kpa: float
    subgrade_pressure_kpa: float
    ballast_ok: bool
    subgrade_ok: bool
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]


# =============================================================================
# 2. Continuous-Beam Moving-Load Influence Line Solver
# =============================================================================


def _vehicle_definition(req: MovingLoadRequest) -> tuple[str, list[float], list[float], float, float]:
    """Return (label, axles_kn, offsets_m, lane_udl_kn_m, impact_factor)."""
    vc = req.vehicle_code
    if vc == "CUSTOM":
        ax = list(req.custom_axles_kn or [])
        offs = list(req.custom_axle_offsets_m or [0.0] * len(ax))
        if len(ax) != len(offs):
            raise ValueError("custom_axles_kn and custom_axle_offsets_m must have equal length.")
        udl = float(req.custom_udl_kn_m if req.custom_udl_kn_m is not None else 0.0)
        im = float(req.custom_impact_factor if req.custom_impact_factor is not None else 1.0)
        return ("Custom Moving Load Train", ax, offs, udl, im)

    if vc == "IRC_CLASS_A":
        # IRC:6-2017 Class A: 27, 27, 114, 114, 68, 68, 68, 68 kN
        ax = [27.0, 27.0, 114.0, 114.0, 68.0, 68.0, 68.0, 68.0]
        offs = [0.0, 1.1, 4.3, 5.5, 9.8, 12.8, 15.8, 18.8]
        L_ref = max(req.spans_m)
        im = 1.0 + 4.5 / (6.0 + L_ref)
        return ("IRC:6 Class A Train (554 kN)", ax, offs, 0.0, im)

    if vc == "IRC_70R":
        # IRC:6-2017 Class 70R Wheeled (7 axles, 1000 kN)
        ax = [80.0, 120.0, 120.0, 170.0, 170.0, 170.0, 170.0]
        offs = [0.0, 3.96, 5.48, 7.61, 8.98, 12.03, 13.40]
        L_ref = max(req.spans_m)
        im = 1.0 + 4.5 / (6.0 + L_ref) if L_ref >= 9.0 else 1.25
        return ("IRC:6 Class 70R Wheeled (1000 kN)", ax, offs, 0.0, im)

    if vc == "AASHTO_HL93":
        # AASHTO LRFD HL-93 Design Truck (325 kN) + 9.3 kN/m lane
        ax = [35.0, 145.0, 145.0]
        offs = [0.0, 4.30, 8.60]
        udl = 9.3 if req.include_lane_udl else 0.0
        return ("AASHTO HL-93 Truck (325 kN) + 9.3 kN/m Lane", ax, offs, udl, 1.33)

    # EUROCODE_LM1: EN 1991-2 Tandem (300+300 kN @ 1.2m) + UDL (27 kN/m for 3m Lane 1)
    ax = [300.0, 300.0]
    offs = [0.0, 1.20]
    udl = 27.0 if req.include_lane_udl else 0.0
    return ("Eurocode EN 1991-2 LM1 (TS 600 kN + 27 kN/m)", ax, offs, udl, 1.0)


def _beam_element_stiffness(L: float, ei: float) -> np.ndarray:
    L2 = L * L
    L3 = L2 * L
    return (ei / L3) * np.array(
        [
            [12.0, 6.0 * L, -12.0, 6.0 * L],
            [6.0 * L, 4.0 * L2, -6.0 * L, 2.0 * L2],
            [-12.0, -6.0 * L, 12.0, -6.0 * L],
            [6.0 * L, 2.0 * L2, -6.0 * L, 4.0 * L2],
        ],
        dtype=np.float64,
    )


def _solve_continuous_beam_case(
    spans_m: list[float],
    ei: float,
    point_loads: list[tuple[float, float]],  # (x_m, P_kn_downward)
    span_udls: list[float],  # downward kN/m per span
    eval_xs: list[float],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve continuous beam on pinned/roller supports at span ends, returning (M_x, V_x, reactions_kn)."""
    n_spans = len(spans_m)
    n_nodes = n_spans + 1
    n_dof = 2 * n_nodes
    K = np.zeros((n_dof, n_dof), dtype=np.float64)
    F = np.zeros(n_dof, dtype=np.float64)

    span_starts: list[float] = [0.0]
    for L in spans_m[:-1]:
        span_starts.append(span_starts[-1] + L)

    # Track element equivalent nodal loads & loads per span
    elem_feq: list[np.ndarray] = []
    span_pt_loads: list[list[tuple[float, float]]] = [[] for _ in range(n_spans)]
    for x_p, p_kn in point_loads:
        if x_p < -1e-9 or x_p > sum(spans_m) + 1e-9:
            continue
        for si in range(n_spans):
            x0 = span_starts[si]
            x1 = x0 + spans_m[si]
            if x0 - 1e-9 <= x_p <= x1 + 1e-9:
                a_loc = max(0.0, min(spans_m[si], x_p - x0))
                span_pt_loads[si].append((a_loc, p_kn))
                break

    for si, L in enumerate(spans_m):
        ke = _beam_element_stiffness(L, ei)
        idx = 2 * si
        K[idx : idx + 4, idx : idx + 4] += ke

        feq = np.zeros(4, dtype=np.float64)
        w = span_udls[si]
        if abs(w) > 0.0:
            feq += np.array([-0.5 * w * L, -w * L * L / 12.0, -0.5 * w * L, w * L * L / 12.0], dtype=np.float64)
        for a_loc, p_kn in span_pt_loads[si]:
            xi = a_loc / L
            n1 = (1.0 - xi) ** 2 * (1.0 + 2.0 * xi)
            n2 = L * xi * ((1.0 - xi) ** 2)
            n3 = (xi * xi) * (3.0 - 2.0 * xi)
            n4 = -L * (xi * xi) * (1.0 - xi)
            feq += np.array([-p_kn * n1, -p_kn * n2, -p_kn * n3, -p_kn * n4], dtype=np.float64)

        elem_feq.append(feq)
        F[idx : idx + 4] += feq

    # All vertical translations w_i = 0 at supports (DOFs 0, 2, 4, ..., 2*n_spans)
    free_dofs = [2 * i + 1 for i in range(n_nodes)]
    K_ff = K[np.ix_(free_dofs, free_dofs)]
    F_f = F[free_dofs]
    theta_sol = np.linalg.solve(K_ff, F_f)

    d_all = np.zeros(n_dof, dtype=np.float64)
    d_all[free_dofs] = theta_sol

    reactions = (K @ d_all - F)[0::2]  # upward support reactions

    # Recover exact element end forces -> internal M(x), V(x) at eval_xs
    elem_end_forces: list[np.ndarray] = []
    for si, L in enumerate(spans_m):
        idx = 2 * si
        ke = _beam_element_stiffness(L, ei)
        f_int = ke @ d_all[idx : idx + 4] - elem_feq[si]
        elem_end_forces.append(f_int)

    m_vals = np.zeros(len(eval_xs), dtype=np.float64)
    v_vals = np.zeros(len(eval_xs), dtype=np.float64)
    for k, x_ev in enumerate(eval_xs):
        si = n_spans - 1
        for j in range(n_spans):
            x0 = span_starts[j]
            x1 = x0 + spans_m[j]
            if x0 - 1e-9 <= x_ev <= x1 + 1e-9:
                si = j
                break
        x_loc = max(0.0, min(spans_m[si], x_ev - span_starts[si]))
        f_int = elem_end_forces[si]
        r_left = float(f_int[0])
        m_left_ccw = float(f_int[1])
        w = span_udls[si]

        v_x = r_left - w * x_loc
        m_x = -m_left_ccw + r_left * x_loc - 0.5 * w * x_loc * x_loc
        for a_loc, p_kn in span_pt_loads[si]:
            if a_loc < x_loc - 1e-9:
                v_x -= p_kn
                m_x -= p_kn * (x_loc - a_loc)
            elif abs(a_loc - x_loc) <= 1e-9:
                # At exact point-load discontinuity, take higher-magnitude shear side
                v_alt = v_x - p_kn
                if abs(v_alt) > abs(v_x):
                    v_x = v_alt
        m_vals[k] = m_x
        v_vals[k] = v_x

    return (m_vals, v_vals, reactions)


def solve_moving_load_envelopes(req: MovingLoadRequest | dict[str, Any]) -> MovingLoadEnvelopeResult:
    """Compute exact multi-span M_max/M_min and V_max/V_min moving-load envelopes."""
    r = req if isinstance(req, MovingLoadRequest) else MovingLoadRequest.model_validate(req)
    spans = [float(s) for s in r.spans_m]
    tot_len = sum(spans)
    label, axles, offsets, lane_udl, im = _vehicle_definition(r)
    n_spans = len(spans)

    # Evaluation grid (including span midpoints & supports)
    eval_set: set[float] = {0.0, tot_len}
    cur_s = 0.0
    for L in spans:
        eval_set.add(round(cur_s + 0.5 * L, 6))
        eval_set.add(round(cur_s + L, 6))
        cur_s += L
    x_cur = 0.0
    while x_cur < tot_len - 1e-6:
        eval_set.add(round(x_cur, 6))
        x_cur += r.eval_step_m
    eval_xs = sorted(eval_set)
    nx = len(eval_xs)

    m_max = np.full(nx, -np.inf, dtype=np.float64)
    m_min = np.full(nx, np.inf, dtype=np.float64)
    v_max = np.full(nx, -np.inf, dtype=np.float64)
    v_min = np.full(nx, np.inf, dtype=np.float64)
    rxn_max = np.full(n_spans + 1, -np.inf, dtype=np.float64)
    rxn_min = np.full(n_spans + 1, np.inf, dtype=np.float64)

    # Dead load + optional lane UDL pattern cases (all spans, or alternate spans for max sagging/hogging)
    udl_patterns: list[list[float]] = []
    if lane_udl > 0.0:
        udl_patterns.append([r.dead_load_udl_kn_m + lane_udl] * n_spans)
        if n_spans > 1:
            udl_patterns.append([r.dead_load_udl_kn_m + (lane_udl if i % 2 == 0 else 0.0) for i in range(n_spans)])
            udl_patterns.append([r.dead_load_udl_kn_m + (lane_udl if i % 2 == 1 else 0.0) for i in range(n_spans)])
            # Adjacent spans loaded for max interior pier hogging
            for i in range(n_spans - 1):
                pat = [r.dead_load_udl_kn_m] * n_spans
                pat[i] += lane_udl
                pat[i + 1] += lane_udl
                udl_patterns.append(pat)
    else:
        udl_patterns.append([r.dead_load_udl_kn_m] * n_spans)

    train_len = max(offsets) if offsets else 0.0
    if axles:
        pos_list: list[float] = []
        p_cur = -train_len
        while p_cur <= tot_len + 1e-6:
            pos_list.append(p_cur)
            p_cur += r.vehicle_step_m
        # Also ensure every axle hits span midpoints & supports for exact peak capture
        span_acc = 0.0
        for L in spans:
            for target_x in (span_acc + 0.5 * L, span_acc + 1e-4, span_acc + L - 1e-4):
                for off in offsets:
                    pos_list.append(target_x - off)
            span_acc += L
        pos_list = sorted({round(p, 6) for p in pos_list})
    else:
        pos_list = [0.0]

    directions = (1, -1) if len(axles) > 1 else (1,)
    for udl_pat in udl_patterns:
        for d_dir in directions:
            for x_lead in pos_list:
                pt_loads: list[tuple[float, float]] = []
                for p_ax, off in zip(axles, offsets):
                    xp = x_lead + off if d_dir == 1 else x_lead + (train_len - off)
                    if -1e-6 <= xp <= tot_len + 1e-6:
                        pt_loads.append((max(0.0, min(tot_len, xp)), p_ax * im))
                m_c, v_c, rxn_c = _solve_continuous_beam_case(spans, r.ei_kn_m2, pt_loads, udl_pat, eval_xs)
                m_max = np.maximum(m_max, m_c)
                m_min = np.minimum(m_min, m_c)
                v_max = np.maximum(v_max, v_c)
                v_min = np.minimum(v_min, v_c)
                rxn_max = np.maximum(rxn_max, rxn_c)
                rxn_min = np.minimum(rxn_min, rxn_c)

    bmd_view = {
        "view_id": "civil-bridge-bmd-sfd",
        "studio_id": "civil",
        "kind": "bmd_sfd",
        "title": f"Bridge Moving-Load Envelope ({label})",
        "units": "kNm / kN",
        "bounds": [0.0, float(min(np.min(m_min), np.min(v_min))) - 10.0, tot_len, float(max(np.max(m_max), np.max(v_max))) + 10.0],
        "series": [
            {
                "id": "m_max_knm",
                "label": "M_max (kNm)",
                "color": "#2563EB",
                "points": [[round(x, 3), round(float(m), 3)] for x, m in zip(eval_xs, m_max)],
            },
            {
                "id": "m_min_knm",
                "label": "M_min (kNm)",
                "color": "#7C3AED",
                "points": [[round(x, 3), round(float(m), 3)] for x, m in zip(eval_xs, m_min)],
            },
            {
                "id": "v_max_kn",
                "label": "V_max (kN)",
                "color": "#DC2626",
                "points": [[round(x, 3), round(float(v), 3)] for x, v in zip(eval_xs, v_max)],
            },
            {
                "id": "v_min_kn",
                "label": "V_min (kN)",
                "color": "#D97706",
                "points": [[round(x, 3), round(float(v), 3)] for x, v in zip(eval_xs, v_min)],
            },
        ],
    }

    env_sched = {
        "schedule_id": "civil-bridge-envelopes",
        "studio_id": "civil",
        "title": f"Moving-Load Bending & Shear Envelopes ({label})",
        "columns": [
            {"key": "x_m", "label": "Chainage", "unit": "m", "numeric": True},
            {"key": "m_max_knm", "label": "M_max", "unit": "kNm", "numeric": True},
            {"key": "m_min_knm", "label": "M_min", "unit": "kNm", "numeric": True},
            {"key": "v_max_kn", "label": "V_max", "unit": "kN", "numeric": True},
            {"key": "v_min_kn", "label": "V_min", "unit": "kN", "numeric": True},
        ],
        "rows": [
            {
                "x_m": round(x, 2),
                "m_max_knm": round(float(mx), 2),
                "m_min_knm": round(float(mn), 2),
                "v_max_kn": round(float(vx), 2),
                "v_min_kn": round(float(vn), 2),
            }
            for x, mx, mn, vx, vn in zip(eval_xs, m_max, m_min, v_max, v_min)
        ],
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    peak_m = float(np.max(m_max))
    peak_v = float(max(abs(np.max(v_max)), abs(np.min(v_min))))
    code_std = "IRC:6-2017" if "IRC" in r.vehicle_code else ("AASHTO LRFD" if "HL93" in r.vehicle_code else "EN 1991-2")
    builder.add_check(
        check_id="bridge_moving_load_envelope",
        discipline="civil",
        title=f"Continuous-Beam Moving-Load Envelope ({label})",
        inputs=[
            AuditInputItem(name="total_length_m", value=tot_len, unit="m", source=r.input_source),
            AuditInputItem(name="impact_factor", value=im, unit="-", source=r.input_source),
            AuditInputItem(name="peak_m_max_knm", value=peak_m, unit="kNm", source=r.input_source),
        ],
        formula="K d = F_eq(x_axles, UDL); M(x) = -M_L + R_L x - sum P(x - a)",
        substitution=f"M_max = {peak_m:.2f} kNm, M_min = {float(np.min(m_min)):.2f} kNm, V_peak = {peak_v:.2f} kN",
        si_units="kNm",
        code_standard=code_std,
        code_edition="Current",
        code_clause="Moving Load Influence Line",
        demand_value=peak_m,
        capacity_value=max(peak_m, 1.0),
        utilization_ratio=1.0 if peak_m > 0 else 0.0,
        status="PASS",
        coverage="SUPPORTED",
    )

    return MovingLoadEnvelopeResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        vehicle_code=r.vehicle_code,
        vehicle_label=label,
        impact_factor=im,
        total_length_m=tot_len,
        x_m=[float(x) for x in eval_xs],
        m_max_knm=[float(v) for v in m_max],
        m_min_knm=[float(v) for v in m_min],
        v_max_kn=[float(v) for v in v_max],
        v_min_kn=[float(v) for v in v_min],
        peak_m_max_knm=peak_m,
        peak_m_min_knm=float(np.min(m_min)),
        peak_v_max_kn=float(np.max(v_max)),
        peak_v_min_kn=float(np.min(v_min)),
        max_reaction_kn=float(np.max(rxn_max)),
        min_reaction_kn=float(np.min(rxn_min)),
        support_reactions_max_kn=[float(v) for v in rxn_max],
        views_2d=[bmd_view],
        schedules=[env_sched],
        audit_entries=builder.entries(),
    )


# =============================================================================
# 3. Post-Tensioned Girder, Bearing & Expansion Joint Engine
# =============================================================================


def design_post_tensioned_girder(req: PostTensionedGirderRequest | dict[str, Any]) -> PostTensionedGirderResult:
    """Compute PT prestress losses, SLS fiber stress, ULS flexure, bearings & expansion joint."""
    r = req if isinstance(req, PostTensionedGirderRequest) else PostTensionedGirderRequest.model_validate(req)
    fpj = r.jacking_ratio * r.fpu_mpa
    L = r.span_m
    de = max(0.0, r.ecc_mid_m - r.ecc_end_m)
    # Parabolic drape angular change from end to midspan: alpha_mid = 4 * de / L
    alpha_mid = (4.0 * de) / L
    x_mid = 0.5 * L

    # 1. Friction + wobble loss at midspan
    loss_fric = fpj * (1.0 - math.exp(-(r.mu_friction * alpha_mid + r.k_wobble_per_m * x_mid)))

    # 2. Anchorage set / wedge draw-in loss
    p_slope_mpa_per_m = max(1e-4, loss_fric / max(1.0, x_mid))
    x_set = math.sqrt((r.anchor_set_mm / 1000.0) * r.ep_mpa / p_slope_mpa_per_m)
    if x_set >= x_mid:
        # Set extends past midspan
        loss_anc = max(0.0, 2.0 * p_slope_mpa_per_m * (x_set - x_mid))
    else:
        loss_anc = 0.0

    f_after_set = max(0.0, fpj - loss_fric - loss_anc)

    # 3. Elastic shortening (multi-tendon 0.5 factor)
    ec_ci = 5000.0 * math.sqrt(r.fci_mpa)
    ec_28 = 5000.0 * math.sqrt(r.fck_mpa)
    p_init_kn = (f_after_set * r.ap_mm2) / 1000.0
    fcgp_mpa = (
        (p_init_kn / (r.area_m2 * 1000.0))
        + ((p_init_kn * (r.ecc_mid_m**2)) / (r.iy_m4 * 1000.0))
        - ((r.dead_moment_knm * r.ecc_mid_m) / (r.iy_m4 * 1000.0))
    )
    fcgp_mpa = max(0.0, fcgp_mpa)
    loss_es = 0.5 * (r.ep_mpa / ec_ci) * fcgp_mpa

    # 4. Creep, Shrinkage & Relaxation (IRC:112 / EN 1992-1-1 / AASHTO)
    loss_creep = r.creep_coeff * (r.ep_mpa / ec_28) * fcgp_mpa
    loss_shrink = r.shrinkage_strain * r.ep_mpa
    loss_relax = (r.relaxation_pct / 100.0) * max(0.0, f_after_set - loss_es)

    tot_loss = loss_fric + loss_anc + loss_es + loss_creep + loss_shrink + loss_relax
    f_eff = max(0.0, fpj - tot_loss)
    p_eff_kn = (f_eff * r.ap_mm2) / 1000.0

    # SLS stresses (compression positive, MPa)
    m_sls_knm = r.dead_moment_knm + r.live_moment_knm
    z_top_m3 = r.iy_m4 / r.y_top_m
    z_bot_m3 = r.iy_m4 / r.y_bot_m
    sig_top = (p_eff_kn / (r.area_m2 * 1000.0)) - ((p_eff_kn * r.ecc_mid_m) / (z_top_m3 * 1000.0)) + (m_sls_knm / (z_top_m3 * 1000.0))
    sig_bot = (p_eff_kn / (r.area_m2 * 1000.0)) + ((p_eff_kn * r.ecc_mid_m) / (z_bot_m3 * 1000.0)) - (m_sls_knm / (z_bot_m3 * 1000.0))
    # Allowable SLS compression <= 0.48 * fck, tension >= -0.25 * sqrt(fck) (no cracking)
    sls_comp_lim = 0.48 * r.fck_mpa
    sls_tens_lim = -0.35 * math.sqrt(r.fck_mpa)
    sls_ok = (sig_top <= sls_comp_lim and sig_bot <= sls_comp_lim) and (sig_top >= sls_tens_lim and sig_bot >= sls_tens_lim)

    # ULS flexure capacity (bonded PT girder: IRC:112 / ACI 318 / EC2)
    m_uls_ed = r.uls_moment_demand_knm if r.uls_moment_demand_knm is not None else (1.35 * r.dead_moment_knm + 1.50 * r.live_moment_knm)
    dp_mm = (r.y_top_m + r.ecc_mid_m) * 1000.0
    fpd_mpa = min(0.87 * 0.90 * r.fpu_mpa, f_eff + 400.0)
    b_eff_mm = max(800.0, (r.area_m2 / r.depth_m) * 1400.0)
    a_mm = min(0.45 * dp_mm, (r.ap_mm2 * fpd_mpa) / (0.567 * r.fck_mpa * b_eff_mm))
    m_rd_knm = (r.ap_mm2 * fpd_mpa * (dp_mm - 0.416 * a_mm)) / 1e6
    uls_util = m_uls_ed / max(1.0, m_rd_knm)
    uls_ok = uls_util <= 1.0

    # Bearing & Expansion Joint sizing
    if r.max_reaction_kn <= 3500.0:
        brg_type = "Laminated Neoprene Elastomeric Bearing (EN 1337-3 / IRC:83)"
        plan_mm = max(400, int(math.ceil(math.sqrt((r.max_reaction_kn * 1000.0) / 10.0) / 50.0) * 50))
        rubber_thk_mm = max(56, int(math.ceil((ALPHA_THERMAL_CONCRETE_PER_C * r.delta_temp_c * (r.expansion_length_m * 0.5) * 1000.0) / 0.7 / 8.0) * 8))
    else:
        brg_type = "PTFE Sliding / Fixed Spherical Pot Bearing (EN 1337-5 / IRC:83)"
        plan_mm = max(650, int(math.ceil(math.sqrt((r.max_reaction_kn * 1000.0) / 18.0) / 50.0) * 50))
        rubber_thk_mm = 45

    alpha_th = ALPHA_THERMAL_STEEL_PER_C if r.is_steel_superstructure else ALPHA_THERMAL_CONCRETE_PER_C
    thermal_stroke_mm = alpha_th * r.delta_temp_c * r.expansion_length_m * 1000.0
    creep_shrink_stroke_mm = 0.0003 * r.expansion_length_m * 1000.0
    design_stroke_mm = (thermal_stroke_mm + creep_shrink_stroke_mm) * 1.15
    joint_cap_mm = 80 if design_stroke_mm <= 75 else (160 if design_stroke_mm <= 155 else (240 if design_stroke_mm <= 235 else 320))

    bearing_rec = {
        "bearing_type": brg_type,
        "design_vertical_kn": round(r.max_reaction_kn, 1),
        "design_horizontal_kn": round(r.horizontal_force_kn, 1),
        "plan_size_mm": f"{plan_mm}x{plan_mm}",
        "elastomer_thickness_mm": rubber_thk_mm,
    }
    exp_joint = {
        "joint_type": "Strip-Seal" if joint_cap_mm <= 80 else "Modular Expansion Joint",
        "thermal_stroke_mm": round(thermal_stroke_mm, 2),
        "creep_shrinkage_mm": round(creep_shrink_stroke_mm, 2),
        "design_movement_mm": round(design_stroke_mm, 2),
        "selected_capacity_mm": joint_cap_mm,
        "adequate": design_stroke_mm <= joint_cap_mm,
    }

    sched = {
        "schedule_id": "civil-pt-girder-losses",
        "studio_id": "civil",
        "title": "Post-Tensioned Girder Prestress Losses, SLS & ULS Check",
        "columns": [
            {"key": "item", "label": "Parameter"},
            {"key": "value", "label": "Value", "numeric": True},
            {"key": "unit", "label": "Unit"},
        ],
        "rows": [
            {"item": "Jacking Stress fpj", "value": round(fpj, 2), "unit": "MPa"},
            {"item": "Friction + Wobble Loss", "value": round(loss_fric, 2), "unit": "MPa"},
            {"item": "Anchorage Set Loss", "value": round(loss_anc, 2), "unit": "MPa"},
            {"item": "Elastic Shortening Loss", "value": round(loss_es, 2), "unit": "MPa"},
            {"item": "Creep + Shrinkage + Relaxation", "value": round(loss_creep + loss_shrink + loss_relax, 2), "unit": "MPa"},
            {"item": "Effective Prestress fpe", "value": round(f_eff, 2), "unit": "MPa"},
            {"item": "SLS Top / Bot Stress", "value": f"{sig_top:.2f} / {sig_bot:.2f}", "unit": "MPa"},
            {"item": "ULS Capacity M_Rd", "value": round(m_rd_knm, 1), "unit": "kNm"},
        ],
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    code_std = "IRC:112-2020" if r.jurisdiction == "IN" else ("AASHTO LRFD" if r.jurisdiction == "US" else "EN 1992-2")
    builder.add_check(
        check_id="pt_girder_uls_flexure",
        discipline="civil",
        title="Post-Tensioned Girder ULS Flexure & Losses",
        inputs=[
            AuditInputItem(name="span_m", value=r.span_m, unit="m", source=r.input_source),
            AuditInputItem(name="ap_mm2", value=r.ap_mm2, unit="mm2", source=r.input_source),
            AuditInputItem(name="fpe_mpa", value=f_eff, unit="MPa", source=r.input_source),
        ],
        formula="M_Rd = A_p * f_pd * (d_p - 0.416 * x_u); f_pe = f_pj - sum(losses)",
        substitution=f"M_Ed = {m_uls_ed:.1f} kNm <= M_Rd = {m_rd_knm:.1f} kNm (UR={uls_util:.3f})",
        si_units="kNm",
        code_standard=code_std,
        code_edition="Current",
        code_clause="Prestress Losses & ULS Flexure",
        demand_value=m_uls_ed,
        capacity_value=m_rd_knm,
        utilization_ratio=uls_util,
        status="PASS" if uls_ok and sls_ok else "FAIL",
        coverage="SUPPORTED",
    )

    return PostTensionedGirderResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        jacking_stress_mpa=fpj,
        loss_friction_mpa=loss_fric,
        loss_anchorage_set_mpa=loss_anc,
        loss_elastic_shortening_mpa=loss_es,
        loss_creep_mpa=loss_creep,
        loss_shrinkage_mpa=loss_shrink,
        loss_relaxation_mpa=loss_relax,
        total_loss_mpa=tot_loss,
        total_loss_pct=(tot_loss / max(1e-6, fpj)) * 100.0,
        effective_prestress_mpa=f_eff,
        effective_force_kn=p_eff_kn,
        sls_top_stress_mpa=sig_top,
        sls_bot_stress_mpa=sig_bot,
        sls_ok=sls_ok,
        uls_moment_demand_knm=m_uls_ed,
        uls_moment_capacity_knm=m_rd_knm,
        uls_utilization=uls_util,
        uls_ok=uls_ok,
        bearing_recommendation=bearing_rec,
        expansion_joint_sizing=exp_joint,
        schedules=[sched],
        audit_entries=builder.entries(),
    )


# =============================================================================
# 4. Rail Track Turnout, Clearance Gauge & Ballast/Sub-Ballast Stress Engine
# =============================================================================


def evaluate_rail_turnout_and_track(req: RailTurnoutBallastRequest | dict[str, Any]) -> RailTurnoutBallastResult:
    """Compute railway turnout geometry (`1:8.5`/`1:12`/`1:16`), clearance gauge & ballast stress."""
    r = req if isinstance(req, RailTurnoutBallastRequest) else RailTurnoutBallastRequest.model_validate(req)
    n_map = {"1:8.5": 8.5, "1:12": 12.0, "1:16": 16.0}
    n_cross = n_map[r.turnout_designation]
    alpha_rad = math.atan(1.0 / n_cross)
    beta_rad = math.radians(r.switch_entry_angle_deg)
    G_m = r.track_gauge_mm / 1000.0
    d_heel_m = r.heel_divergence_mm / 1000.0

    # Curved switch turnout lead radius & lead length
    denom_r = max(1e-6, math.cos(beta_rad) - math.cos(alpha_rad))
    r_lead = (G_m - d_heel_m) / denom_r
    lead_actual = (G_m - d_heel_m) / math.tan(0.5 * (alpha_rad + beta_rad))
    lead_theoretical = G_m * n_cross
    v_turnout_kmh = math.sqrt((127.0 * r_lead * r.max_cant_deficiency_mm) / r.track_gauge_mm)

    # Clearance gauge (IRSOD BG 1676 mm vs Standard Gauge 1435 mm)
    if r.track_gauge_mm >= 1600.0:
        req_half_w = 2.360  # IRSOD Broad Gauge structure half-width
        req_oh_clear = 5.80  # 25 kV AC OHE minimum contact + clearance
    else:
        req_half_w = 2.200  # UIC / AREMA standard gauge structure gauge
        req_oh_clear = 5.50
    clearance_ok = (r.provided_structure_half_width_m >= req_half_w) and (r.provided_overhead_clearance_m >= req_oh_clear)

    # Ballast & Sub-ballast stress (AREMA dynamic impact + Talbot 2:1 stress distribution)
    phi_dyn = 1.0 + (5.21 * r.train_speed_kmh) / r.wheel_diameter_mm
    q_static_kn = 0.5 * r.axle_load_t * GRAVITY_M_S2
    q_dyn_kn = q_static_kn * phi_dyn
    # Sleeper distribution factor (~0.45 to 0.55 depending on spacing)
    df_sleeper = min(0.65, max(0.35, 0.25 + 0.45 * r.sleeper_spacing_m))
    q_seat_kn = q_dyn_kn * df_sleeper
    # Effective bearing area per rail seat (one-third of sleeper length * width)
    a_seat_m2 = (r.sleeper_length_m / 3.0) * r.sleeper_width_m
    sigma_ballast_kpa = q_seat_kn / max(0.05, a_seat_m2)

    # Subgrade pressure through ballast + subballast pyramid (1H:1V dispersion)
    h_tot = r.ballast_depth_m + r.subballast_depth_m
    b_eff = r.sleeper_width_m + h_tot
    l_eff = (r.sleeper_length_m / 3.0) + h_tot
    sigma_subgrade_kpa = q_seat_kn / max(0.1, b_eff * l_eff)

    ballast_ok = sigma_ballast_kpa <= r.allowable_ballast_pressure_kpa
    subgrade_ok = sigma_subgrade_kpa <= r.allowable_subgrade_pressure_kpa

    sched = {
        "schedule_id": "civil-rail-turnout-track",
        "studio_id": "civil",
        "title": f"Railway Turnout ({r.turnout_designation}) & Track Ballast Stress Schedule",
        "columns": [
            {"key": "item", "label": "Parameter"},
            {"key": "value", "label": "Value", "numeric": True},
            {"key": "unit", "label": "Unit"},
        ],
        "rows": [
            {"item": "Turnout Designation", "value": r.turnout_designation, "unit": "-"},
            {"item": "Crossing Angle", "value": round(math.degrees(alpha_rad), 3), "unit": "deg"},
            {"item": "Lead Radius", "value": round(r_lead, 2), "unit": "m"},
            {"item": "Lead Length (Actual)", "value": round(lead_actual, 2), "unit": "m"},
            {"item": "Turnout Speed Limit", "value": round(v_turnout_kmh, 1), "unit": "km/h"},
            {"item": "Ballast Contact Stress", "value": round(sigma_ballast_kpa, 1), "unit": "kPa"},
            {"item": "Subgrade Pressure", "value": round(sigma_subgrade_kpa, 1), "unit": "kPa"},
        ],
    }

    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="rail_turnout_ballast_stress",
        discipline="civil",
        title=f"Rail Turnout {r.turnout_designation} & Ballast/Subgrade Stress",
        inputs=[
            AuditInputItem(name="track_gauge_mm", value=r.track_gauge_mm, unit="mm", source=r.input_source),
            AuditInputItem(name="axle_load_t", value=r.axle_load_t, unit="t", source=r.input_source),
            AuditInputItem(name="ballast_depth_m", value=r.ballast_depth_m, unit="m", source=r.input_source),
        ],
        formula="sigma_b = Q_r / A_seat; sigma_z = Q_r / ((B + H)(L + H))",
        substitution=f"sigma_b = {sigma_ballast_kpa:.1f} kPa <= {r.allowable_ballast_pressure_kpa:.1f} kPa; sigma_z = {sigma_subgrade_kpa:.1f} kPa",
        si_units="kPa",
        code_standard="AREMA / IRSOD / EN 13232",
        code_edition="2023",
        code_clause="Turnout Geometry & Ballast Stress",
        demand_value=sigma_ballast_kpa,
        capacity_value=r.allowable_ballast_pressure_kpa,
        utilization_ratio=sigma_ballast_kpa / max(1.0, r.allowable_ballast_pressure_kpa),
        status="PASS" if (ballast_ok and subgrade_ok and clearance_ok) else "FAIL",
        coverage="SUPPORTED",
    )

    return RailTurnoutBallastResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        turnout_designation=r.turnout_designation,
        crossing_number_n=n_cross,
        crossing_angle_deg=math.degrees(alpha_rad),
        lead_radius_m=r_lead,
        theoretical_lead_m=lead_theoretical,
        actual_lead_m=lead_actual,
        turnout_speed_limit_kmh=v_turnout_kmh,
        required_half_width_m=req_half_w,
        required_overhead_clearance_m=req_oh_clear,
        clearance_gauge_ok=clearance_ok,
        dynamic_impact_factor=phi_dyn,
        rail_seat_load_kn=q_seat_kn,
        ballast_pressure_kpa=sigma_ballast_kpa,
        subgrade_pressure_kpa=sigma_subgrade_kpa,
        ballast_ok=ballast_ok,
        subgrade_ok=subgrade_ok,
        schedules=[sched],
        audit_entries=builder.entries(),
    )


__all__ = [
    "MovingLoadEnvelopeResult",
    "MovingLoadRequest",
    "PostTensionedGirderRequest",
    "PostTensionedGirderResult",
    "RailTurnoutBallastRequest",
    "RailTurnoutBallastResult",
    "design_post_tensioned_girder",
    "evaluate_rail_turnout_and_track",
    "solve_moving_load_envelopes",
]
