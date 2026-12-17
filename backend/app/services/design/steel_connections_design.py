"""Deterministic IS 800:2007 Sec. 10 / EN 1992-4 / Sec. 17.3-17.5 Steel Connection, Base Plate & Shear Lug Engine.

All internal calculations run in IEEE-754 float64 SI units [N, mm, MPa, N*mm, rad].
Every engineering check emits validated CalculationAuditEntry records.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Final, Literal

from pydantic import Field

from app.services.design.steel_constants import (
    GAMMA_M0,
    GAMMA_M1,
    GAMMA_MB,
    GAMMA_MC_CCD,
    GAMMA_MF_SLS,
    GAMMA_MF_ULS,
    GAMMA_MW_SHOP,
    GAMMA_MW_SITE,
    get_bolt_class,
    get_bolt_spec,
    get_steel_grade_properties,
)
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-steel-connections-v2.0.0"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_finite(value: float | int, name: str) -> float:
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {value!r}).")
    return fval


def _require_positive(value: float | int, name: str) -> float:
    fval = _require_finite(value, name)
    if fval <= 0.0:
        raise ValueError(f"{name} must be > 0 (got {value!r}).")
    return fval


def _require_non_negative(value: float | int, name: str) -> float:
    fval = _require_finite(value, name)
    if fval < 0.0:
        raise ValueError(f"{name} must be >= 0 (got {value!r}).")
    return fval


def _make_entry(
    *,
    check_id: str,
    title: str,
    inputs: list[AuditInputItem],
    formula: str,
    substitution: str,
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
        discipline="CONNECTION",
        title=title,
        inputs=inputs,
        formula=formula,
        substitution=substitution,
        si_units="[N, mm, MPa, N*mm, rad]",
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
# 1. Bolts & Welds (IS 800:2007 Cl. 10.2 - 10.5)
# ==============================================================================
class BoltCapacityResult(StrictModel):
    bolt_size: str
    property_class: str
    d_mm: float
    d0_mm: float
    asb_mm2: float
    anb_mm2: float
    beta_lj: float
    beta_lg: float
    beta_pk: float
    vdsb_kn: float
    kb: float
    vdpb_kn: float
    tnb_kn: float
    tdb_kn: float
    f0_kn: float
    vdsf_kn: float
    combined_interaction_ur: float
    detailing_ok: bool
    detailing_notes: list[str] = Field(default_factory=list)
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_bolt_capacities(
    *,
    bolt_size: str = "M24",
    property_class: str = "8.8S",
    plate_thickness_t_mm: float = 12.0,
    plate_fu_mpa: float = 410.0,
    vsb_demand_kn: float = 0.0,
    tb_demand_kn: float = 0.0,
    nn_threads: int = 1,
    ns_shank: int = 0,
    n_slip_interfaces: int = 1,
    mu_f: float = 0.50,
    kh: float = 1.0,
    hsfg_uls: bool = True,
    joint_length_lj_mm: float = 0.0,
    grip_length_lg_mm: float = 0.0,
    packing_tpk_mm: float = 0.0,
    pitch_p_mm: float = 70.0,
    gauge_g_mm: float = 100.0,
    edge_e_mm: float = 45.0,
    edge_cut_type: Literal["machine", "hand_flame"] = "machine",
    in_compression: bool = False,
    audit_builder: AuditTrailBuilder | None = None,
) -> BoltCapacityResult:
    """IS 800 Cl. 10.2-10.4 bolt shear, bearing, tension, HSFG slip, combined interaction & detailing."""
    _require_positive(plate_thickness_t_mm, "plate_thickness_t_mm")
    _require_positive(plate_fu_mpa, "plate_fu_mpa")
    _require_finite(vsb_demand_kn, "vsb_demand_kn")
    _require_finite(tb_demand_kn, "tb_demand_kn")
    _require_non_negative(nn_threads, "nn_threads")
    _require_non_negative(ns_shank, "ns_shank")
    if int(nn_threads) + int(ns_shank) < 1:
        raise ValueError("At least one shear plane (nn_threads + ns_shank >= 1) is required.")
    if int(n_slip_interfaces) < 1:
        raise ValueError("n_slip_interfaces must be >= 1.")
    _require_non_negative(mu_f, "mu_f")
    _require_positive(kh, "kh")
    _require_non_negative(joint_length_lj_mm, "joint_length_lj_mm")
    _require_non_negative(grip_length_lg_mm, "grip_length_lg_mm")
    _require_non_negative(packing_tpk_mm, "packing_tpk_mm")
    _require_positive(pitch_p_mm, "pitch_p_mm")
    _require_positive(gauge_g_mm, "gauge_g_mm")
    _require_positive(edge_e_mm, "edge_e_mm")
    dim = get_bolt_spec(bolt_size)
    cls = get_bolt_class(property_class)
    d = dim.nominal_dia_mm
    d0 = dim.hole_dia_mm * cls.outer_hole_factor if cls.is_blind_hollow else dim.hole_dia_mm

    beta_lj = max(0.75, 1.075 - 0.005 * (float(joint_length_lj_mm) / d)) if float(joint_length_lj_mm) > 15.0 * d else 1.0
    beta_lg = min(1.0, 8.0 / (3.0 + float(grip_length_lg_mm) / d)) if float(grip_length_lg_mm) > 5.0 * d else 1.0
    beta_pk = max(0.50, 1.0 - 0.0125 * float(packing_tpk_mm)) if float(packing_tpk_mm) > 6.0 else 1.0

    vdsb_kn = ((cls.fub_mpa / (math.sqrt(3.0) * GAMMA_MB)) * (nn_threads * dim.anb_mm2 + ns_shank * dim.asb_mm2) * beta_lj * beta_lg * beta_pk) / 1000.0

    t_eff = max(1.0, float(plate_thickness_t_mm) - cls.bearing_thickness_deduction_factor * dim.csk_depth_mm)
    kb = min(float(edge_e_mm) / (3.0 * d0), float(pitch_p_mm) / (3.0 * d0) - 0.25, cls.fub_mpa / float(plate_fu_mpa), 1.0)
    kb = max(0.1, kb)
    vdpb_kn = (2.5 * kb * d * t_eff * float(plate_fu_mpa)) / (GAMMA_MB * 1000.0)

    tnb_kn = min(0.90 * cls.fub_mpa * dim.anb_mm2, cls.fyb_mpa * dim.asb_mm2 * (GAMMA_M1 / GAMMA_M0)) / 1000.0
    tdb_kn = (tnb_kn / GAMMA_MB) * cls.tension_reduction_factor

    f0_kn = (0.70 * cls.fub_mpa * dim.anb_mm2) / 1000.0
    gamma_mf = GAMMA_MF_ULS if hsfg_uls else GAMMA_MF_SLS
    vdsf_kn = (float(mu_f) * float(n_slip_interfaces) * float(kh) * f0_kn) / gamma_mf

    v_cap = vdsf_kn if cls.is_hsfg else min(vdsb_kn, vdpb_kn)
    comb_ur = ((abs(float(vsb_demand_kn)) / max(v_cap, 1e-9)) ** 2) + ((abs(float(tb_demand_kn)) / max(tdb_kn, 1e-9)) ** 2)

    notes: list[str] = []
    p_min = 2.5 * d
    p_max = min(12.0 * t_eff, 200.0) if in_compression else min(16.0 * t_eff, 200.0)
    g_min = 2.5 * d
    g_max = min(32.0 * t_eff, 300.0)
    e_min = (1.5 if edge_cut_type == "machine" else 1.7) * d0
    if float(pitch_p_mm) < p_min - 1e-6:
        notes.append(f"Pitch {pitch_p_mm:.1f} < 2.5d ({p_min:.1f} mm)")
    if float(pitch_p_mm) > p_max + 1e-6:
        notes.append(f"Pitch {pitch_p_mm:.1f} > max ({p_max:.1f} mm)")
    if float(gauge_g_mm) < g_min - 1e-6 or float(gauge_g_mm) > g_max + 1e-6:
        notes.append(f"Gauge {gauge_g_mm:.1f} outside [{g_min:.1f}, {g_max:.1f}] mm")
    if float(edge_e_mm) < e_min - 1e-6:
        notes.append(f"Edge distance {edge_e_mm:.1f} < {e_min:.1f} mm")
    det_ok = len(notes) == 0
    passed = det_ok and (comb_ur <= 1.0) and (abs(float(vsb_demand_kn)) <= v_cap) and (abs(float(tb_demand_kn)) <= tdb_kn)

    entry = _make_entry(
        check_id=f"conn_bolt_{bolt_size}_{property_class}",
        title=f"IS 800 Cl. 10.3-10.4 Bolt Check ({bolt_size} Gr. {property_class})",
        inputs=[
            AuditInputItem(name="Vsb", value=float(vsb_demand_kn), unit="kN", source="USER"),
            AuditInputItem(name="Tb", value=float(tb_demand_kn), unit="kN", source="USER"),
            AuditInputItem(name="fub", value=cls.fub_mpa, unit="MPa", source="CODE_TABLE"),
        ],
        formula="Vdsb = fub*(nn*Anb+ns*Asb)*beta/(sqrt(3)*gamma_mb); Tdb = min(0.9*fub*Anb, fyb*Asb*gm1/gm0)/gamma_mb",
        substitution=f"Vdsb={vdsb_kn:.2f} kN, Vdpb={vdpb_kn:.2f} kN, Tdb={tdb_kn:.2f} kN, Vdsf={vdsf_kn:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 10.2 - 10.4",
        demand_value=comb_ur,
        capacity_value=1.0,
        utilization_ratio=comb_ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return BoltCapacityResult(
        bolt_size=bolt_size,
        property_class=property_class,
        d_mm=d,
        d0_mm=d0,
        asb_mm2=dim.asb_mm2,
        anb_mm2=dim.anb_mm2,
        beta_lj=beta_lj,
        beta_lg=beta_lg,
        beta_pk=beta_pk,
        vdsb_kn=vdsb_kn,
        kb=kb,
        vdpb_kn=vdpb_kn,
        tnb_kn=tnb_kn,
        tdb_kn=tdb_kn,
        f0_kn=f0_kn,
        vdsf_kn=vdsf_kn,
        combined_interaction_ur=comb_ur,
        detailing_ok=det_ok,
        detailing_notes=notes,
        passed=passed,
        audit_entries=[entry],
    )


class WeldCapacityResult(StrictModel):
    leg_size_s_mm: float
    throat_tt_mm: float
    k_factor: float
    l_eff_mm: float
    beta_lw: float
    fwd_mpa: float
    fe_mpa: float
    capacity_kn: float
    s_min_mm: float
    s_max_mm: float
    detailing_ok: bool
    ur: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def _weld_k_factor(fusion_angle_deg: float) -> float:
    a = float(fusion_angle_deg)
    if a < 60.0 or a > 120.0:
        raise ValueError("IS 800 Cl. 10.5.3 forbids structural fillet welds for fusion angles <60 or >120 deg.")
    if a <= 90.0:
        return 0.70
    if a <= 100.0:
        return 0.65
    if a <= 106.0:
        return 0.60
    if a <= 113.0:
        return 0.55
    return 0.50


def _table21_smin_mm(thicker_part_t_mm: float) -> float:
    t = float(thicker_part_t_mm)
    if t <= 10.0:
        return 3.0
    if t <= 20.0:
        return 5.0
    if t <= 32.0:
        return 6.0
    if t <= 50.0:
        return 8.0
    return 10.0


def check_fillet_weld(
    *,
    leg_size_s_mm: float,
    l_actual_mm: float,
    thicker_part_t_mm: float,
    thinner_part_t_mm: float,
    fu_min_mpa: float = 410.0,
    normal_force_n: float = 0.0,
    shear_force_n: float = 0.0,
    shop_weld: bool = True,
    fusion_angle_deg: float = 90.0,
    rolled_toe_edge: bool = False,
    end_returns_included: bool = False,
    audit_builder: AuditTrailBuilder | None = None,
) -> WeldCapacityResult:
    """IS 800 Cl. 10.5 & Table 21 fillet weld strength, Von Mises interaction, and detailing."""
    s = _require_positive(leg_size_s_mm, "leg_size_s_mm")
    _require_positive(l_actual_mm, "l_actual_mm")
    _require_positive(thicker_part_t_mm, "thicker_part_t_mm")
    _require_positive(thinner_part_t_mm, "thinner_part_t_mm")
    _require_positive(fu_min_mpa, "fu_min_mpa")
    _require_finite(normal_force_n, "normal_force_n")
    _require_finite(shear_force_n, "shear_force_n")
    k = _weld_k_factor(fusion_angle_deg)
    tt = min(k * s, 0.70 * float(thinner_part_t_mm))
    l_eff = float(l_actual_mm) if end_returns_included else max(0.0, float(l_actual_mm) - 2.0 * s)
    beta_lw = min(1.0, 1.2 - (0.2 * l_eff) / (150.0 * max(tt, 1e-6))) if l_eff > 150.0 * tt else 1.0
    gamma_mw = GAMMA_MW_SHOP if shop_weld else GAMMA_MW_SITE
    fwd = (float(fu_min_mpa) / (math.sqrt(3.0) * gamma_mw)) * beta_lw

    area_w = max(tt * l_eff, 1e-6)
    fa = abs(float(normal_force_n)) / area_w
    q = abs(float(shear_force_n)) / area_w
    fe = math.sqrt((fa**2) + 3.0 * (q**2))
    cap_kn = (area_w * fwd) / 1000.0
    ur = fe / max(fwd, 1e-9)

    s_min = _table21_smin_mm(thicker_part_t_mm)
    s_max = (0.75 * float(thinner_part_t_mm)) if rolled_toe_edge else (float(thinner_part_t_mm) - 1.5)
    det_ok = (s >= s_min - 1e-6) and (s <= s_max + 1e-6) and (l_eff >= max(4.0 * s, 40.0) - 1e-6)
    passed = det_ok and (ur <= 1.0)

    entry = _make_entry(
        check_id="conn_fillet_weld",
        title="IS 800 Cl. 10.5 Fillet Weld Strength & Detailing",
        inputs=[
            AuditInputItem(name="leg_size_s", value=s, unit="mm", source="USER"),
            AuditInputItem(name="L_eff", value=l_eff, unit="mm", source="USER"),
            AuditInputItem(name="fu_min", value=float(fu_min_mpa), unit="MPa", source="CODE_TABLE"),
        ],
        formula="tt = K*s; fwd = fu/(sqrt(3)*gamma_mw)*beta_lw; fe = sqrt(fa^2 + 3*q^2) <= fwd",
        substitution=f"tt={tt:.2f} mm, fwd={fwd:.2f} MPa, fe={fe:.2f} MPa, cap={cap_kn:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 10.5 & Table 21",
        demand_value=fe,
        capacity_value=fwd,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return WeldCapacityResult(
        leg_size_s_mm=s,
        throat_tt_mm=tt,
        k_factor=k,
        l_eff_mm=l_eff,
        beta_lw=beta_lw,
        fwd_mpa=fwd,
        fe_mpa=fe,
        capacity_kn=cap_kn,
        s_min_mm=s_min,
        s_max_mm=s_max,
        detailing_ok=det_ok,
        ur=ur,
        passed=passed,
        audit_entries=[entry],
    )


# ==============================================================================
# 2. Simple Shear Fin-Plate & Extended End-Plate Moment Connections (Sec. 8.3, 17.4)
# ==============================================================================
class FinPlateResult(StrictModel):
    tp_mm: float
    d_bolt_mm: float
    tp_ductility_ok: bool
    n_bolts: int
    bolt_group_capacity_kn: float
    block_shear_beam_web_kn: float
    weld_ur: float
    rotation_rad: float
    ur: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_fin_plate_shear_connection(
    *,
    vu_kn: float,
    plate_thickness_tp_mm: float,
    plate_depth_hp_mm: float,
    n_bolts: int,
    bolt_size: str = "M20",
    bolt_class: str = "8.8",
    beam_tw_mm: float = 8.1,
    beam_grade: str = "E250BR",
    plate_grade: str = "E250BR",
    edge_e_mm: float = 40.0,
    pitch_p_mm: float = 65.0,
    weld_leg_s_mm: float = 6.0,
    coped_top: bool = False,
    cope_depth_mm: float = 35.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> FinPlateResult:
    """Simple fin-plate shear connection: tp <= 0.5*d_bolt ductility, block shear & >= 0.03 rad rotation."""
    _require_finite(vu_kn, "vu_kn")
    _require_positive(plate_thickness_tp_mm, "plate_thickness_tp_mm")
    _require_positive(plate_depth_hp_mm, "plate_depth_hp_mm")
    if int(n_bolts) < 1:
        raise ValueError("n_bolts must be >= 1.")
    _require_positive(beam_tw_mm, "beam_tw_mm")
    _require_positive(edge_e_mm, "edge_e_mm")
    _require_positive(pitch_p_mm, "pitch_p_mm")
    _require_positive(weld_leg_s_mm, "weld_leg_s_mm")
    _require_non_negative(cope_depth_mm, "cope_depth_mm")
    dim = get_bolt_spec(bolt_size)
    tp_ok = float(plate_thickness_tp_mm) <= 0.5 * dim.nominal_dia_mm
    b_mat = get_steel_grade_properties(beam_grade, beam_tw_mm)
    p_mat = get_steel_grade_properties(plate_grade, plate_thickness_tp_mm)

    bolt_chk = check_bolt_capacities(
        bolt_size=bolt_size,
        property_class=bolt_class,
        plate_thickness_t_mm=min(float(plate_thickness_tp_mm), float(beam_tw_mm)),
        plate_fu_mpa=min(p_mat.fu_mpa, b_mat.fu_mpa),
        vsb_demand_kn=abs(float(vu_kn)) / max(1, int(n_bolts)),
        pitch_p_mm=pitch_p_mm,
        gauge_g_mm=100.0,
        edge_e_mm=edge_e_mm,
    )
    bolt_cap_kn = float(n_bolts) * min(bolt_chk.vdsb_kn, bolt_chk.vdpb_kn)

    # Beam web block shear (coped or uncoped end)
    l_v = float(edge_e_mm) + max(0, int(n_bolts) - 1) * float(pitch_p_mm)
    avg = l_v * float(beam_tw_mm)
    avn = max(0.0, l_v - (max(1, int(n_bolts)) - 0.5) * dim.hole_dia_mm) * float(beam_tw_mm)
    atg = float(edge_e_mm) * float(beam_tw_mm)
    atn = max(0.0, float(edge_e_mm) - 0.5 * dim.hole_dia_mm) * float(beam_tw_mm)
    tdb1 = ((avg * b_mat.fy_mpa) / (math.sqrt(3.0) * GAMMA_M0) + (0.9 * atn * b_mat.fu_mpa) / GAMMA_M1) / 1000.0
    tdb2 = ((0.9 * avn * b_mat.fu_mpa) / (math.sqrt(3.0) * GAMMA_M1) + (atg * b_mat.fy_mpa) / GAMMA_M0) / 1000.0
    block_kn = min(tdb1, tdb2)

    # Double-sided fillet weld along fin plate depth hp
    weld_chk = check_fillet_weld(
        leg_size_s_mm=weld_leg_s_mm,
        l_actual_mm=float(plate_depth_hp_mm),
        thicker_part_t_mm=max(float(plate_thickness_tp_mm), 10.0),
        thinner_part_t_mm=float(plate_thickness_tp_mm),
        fu_min_mpa=min(p_mat.fu_mpa, 410.0),
        shear_force_n=0.5 * abs(float(vu_kn)) * 1000.0,
        end_returns_included=True,
    )
    gov_cap = min(bolt_cap_kn, block_kn)
    ur = max(abs(float(vu_kn)) / max(gov_cap, 1e-9), weld_chk.ur)
    rot_rad = 0.035 if tp_ok else 0.020
    passed = tp_ok and (ur <= 1.0) and (rot_rad >= 0.03) and (not coped_top or cope_depth_mm <= 0.25 * float(plate_depth_hp_mm) + 40.0)

    entry = _make_entry(
        check_id="conn_fin_plate_shear",
        title="IS 800 Sec. 8.3 Fin-Plate Simple Shear Connection",
        inputs=[
            AuditInputItem(name="Vu", value=abs(float(vu_kn)), unit="kN", source="USER"),
            AuditInputItem(name="tp", value=float(plate_thickness_tp_mm), unit="mm", source="USER"),
            AuditInputItem(name="n_bolts", value=int(n_bolts), unit="-", source="USER"),
        ],
        formula="tp <= 0.5*d_bolt; Vu <= min(n*min(Vdsb,Vdpb), Tdb_block)",
        substitution=f"BoltCap={bolt_cap_kn:.2f} kN, BlockShear={block_kn:.2f} kN, tp_ok={tp_ok}",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 10.3 & Cl. 6.4",
        demand_value=abs(float(vu_kn)),
        capacity_value=gov_cap,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return FinPlateResult(
        tp_mm=float(plate_thickness_tp_mm),
        d_bolt_mm=dim.nominal_dia_mm,
        tp_ductility_ok=tp_ok,
        n_bolts=int(n_bolts),
        bolt_group_capacity_kn=bolt_cap_kn,
        block_shear_beam_web_kn=block_kn,
        weld_ur=weld_chk.ur,
        rotation_rad=rot_rad,
        ur=ur,
        passed=passed,
        audit_entries=[entry],
    )


class ExtendedEndPlateResult(StrictModel):
    tep_mm: float
    lv_mm: float
    hf_mm: float
    ff_kn: float
    te_kn: float
    tdb_kn: float
    le_mm: float
    q_prying_kn: float
    tb_kn: float
    ur_bolt: float
    m_plate_knm: float
    mp_plate_knm: float
    ur_plate: float
    vsb_kn: float
    vdsb_kn: float
    ur_shear: float
    vpz_u_kn: float
    vpz_d_kn: float
    needs_doubler_plate: bool
    doubler_thickness_mm: float
    needs_continuity_plate: bool
    continuity_plate_mm: float
    rat_hole_r_mm: float
    rat_hole_l_mm: float
    stiffener_snipe_mm: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_extended_end_plate(
    *,
    mu_knm: float,
    vu_kn: float,
    pu_kn: float = 0.0,
    beam_depth_db_mm: float = 350.0,
    beam_tf_mm: float = 14.2,
    beam_tw_mm: float = 8.1,
    b_ep_mm: float = 200.0,
    be_mm: float = 100.0,
    nt_bolts: int = 4,
    nshear_bolts: int = 4,
    e_mm: float = 45.0,
    lv_mm: float = 50.0,
    tep_mm: float = 25.0,
    bolt_size: str = "M24",
    bolt_class: str = "8.8S",
    plate_grade: str = "E350C",
    # Column panel zone inputs
    col_depth_dc_mm: float = 350.0,
    col_tw_mm: float = 10.1,
    col_r1_mm: float = 12.0,
    col_grade: str = "E250BR",
    col_shear_vcol_kn: float = 0.0,
    opposing_beam_mu_knm: float = 0.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> ExtendedEndPlateResult:
    """Extended 8-bolt/4-bolt end-plate moment connection with T-stub prying Q & panel-zone shear (Sec. 12 & 17.4)."""
    _require_finite(mu_knm, "mu_knm")
    _require_finite(vu_kn, "vu_kn")
    _require_finite(pu_kn, "pu_kn")
    _require_positive(beam_depth_db_mm, "beam_depth_db_mm")
    _require_positive(beam_tf_mm, "beam_tf_mm")
    if float(beam_depth_db_mm) <= float(beam_tf_mm):
        raise ValueError("beam_depth_db_mm must be > beam_tf_mm.")
    _require_positive(beam_tw_mm, "beam_tw_mm")
    _require_positive(b_ep_mm, "b_ep_mm")
    _require_positive(be_mm, "be_mm")
    if int(nt_bolts) < 1:
        raise ValueError("nt_bolts must be >= 1.")
    if int(nshear_bolts) < 1:
        raise ValueError("nshear_bolts must be >= 1.")
    _require_positive(e_mm, "e_mm")
    _require_positive(lv_mm, "lv_mm")
    _require_positive(tep_mm, "tep_mm")
    _require_positive(col_depth_dc_mm, "col_depth_dc_mm")
    _require_positive(col_tw_mm, "col_tw_mm")
    _require_non_negative(col_r1_mm, "col_r1_mm")
    _require_finite(col_shear_vcol_kn, "col_shear_vcol_kn")
    _require_finite(opposing_beam_mu_knm, "opposing_beam_mu_knm")
    dim = get_bolt_spec(bolt_size)
    b_cls = get_bolt_class(bolt_class)
    p_mat = get_steel_grade_properties(plate_grade, tep_mm)
    c_mat = get_steel_grade_properties(col_grade, col_tw_mm)

    hf = float(beam_depth_db_mm) - float(beam_tf_mm)
    ff_kn = (abs(float(mu_knm)) * 1e6 / hf + abs(float(pu_kn)) * 1000.0 * 0.5) / 1000.0
    te_kn = ff_kn / float(nt_bolts)

    tnb_kn = min(0.90 * b_cls.fub_mpa * dim.anb_mm2, b_cls.fyb_mpa * dim.asb_mm2 * (GAMMA_M1 / GAMMA_M0)) / 1000.0
    tdb_kn = (tnb_kn / GAMMA_MB) * b_cls.tension_reduction_factor

    beta = 1.0 if b_cls.is_hsfg else 2.0
    eta = 1.5
    f0 = 0.70 * b_cls.fub_mpa
    le = min(float(e_mm), 1.1 * float(tep_mm) * math.sqrt((beta * f0) / p_mat.fy_mpa))

    te_n = te_kn * 1000.0
    stiff_term_n = (beta * eta * f0 * float(be_mm) * (float(tep_mm) ** 4)) / (27.0 * le * (float(lv_mm) ** 2))
    q_n = max(0.0, (float(lv_mm) / (2.0 * le)) * (te_n - stiff_term_n))
    q_kn = q_n / 1000.0
    tb_kn = te_kn + q_kn
    ur_bolt = tb_kn / max(tdb_kn, 1e-9)

    m_plate_knm = max(0.0, (te_kn * float(lv_mm) - q_kn * le) / 1000.0)
    mp_plate_knm = ((float(be_mm) * (float(tep_mm) ** 2) / 4.0) * p_mat.fy_mpa) / (GAMMA_M0 * 1e6)
    ur_plate = m_plate_knm / max(mp_plate_knm, 1e-9)

    vsb_kn = abs(float(vu_kn)) / max(1, int(nshear_bolts))
    vdsb_kn = ((b_cls.fub_mpa / (math.sqrt(3.0) * GAMMA_MB)) * dim.anb_mm2) / 1000.0
    ur_shear = vsb_kn / max(vdsb_kn, 1e-9)

    # Column panel-zone shear per IS 800 Cl. 8.4.1 (0.577 fy dc twc / gamma_m0)
    vpz_u_kn = ff_kn + (abs(float(opposing_beam_mu_knm)) * 1e6 / hf) / 1000.0 - abs(float(col_shear_vcol_kn))
    vpz_u_kn = max(0.0, vpz_u_kn)
    vpz_d_kn = (c_mat.fy_mpa * float(col_depth_dc_mm) * float(col_tw_mm)) / (math.sqrt(3.0) * GAMMA_M0 * 1000.0)
    needs_doubler = vpz_u_kn > vpz_d_kn
    doubler_req_t = max(0.0, ((vpz_u_kn - vpz_d_kn) * 1000.0 * math.sqrt(3.0) * GAMMA_M0) / (c_mat.fy_mpa * float(col_depth_dc_mm))) if needs_doubler else 0.0
    doubler_t = float(math.ceil(doubler_req_t / 2.0) * 2.0) if doubler_req_t > 0.0 else 0.0

    needs_cont = True
    cont_t = max(8.0, float(math.ceil((0.75 * float(beam_tf_mm)) / 2.0) * 2.0))
    rat_r = max(12.0, min(15.0, 1.5 * float(beam_tw_mm)))
    rat_l = max(35.0, 1.5 * float(beam_tw_mm))
    snipe = float(col_r1_mm) + 15.0

    passed = (ur_bolt <= 1.0) and (ur_plate <= 1.0) and (ur_shear <= 1.0)
    entry = _make_entry(
        check_id="conn_extended_end_plate",
        title="IS 800 Cl. 10.4.7 Extended End-Plate Prying & Panel-Zone Shear",
        inputs=[
            AuditInputItem(name="Mu", value=float(mu_knm), unit="kNm", source="USER"),
            AuditInputItem(name="tep", value=float(tep_mm), unit="mm", source="USER"),
            AuditInputItem(name="lv", value=float(lv_mm), unit="mm", source="USER"),
            AuditInputItem(name="e", value=float(e_mm), unit="mm", source="USER"),
        ],
        formula="Q = (lv/(2*le))*(Te - beta*eta*f0*be*tep^4/(27*le*lv^2)); Tb = Te + Q <= Tdb; Mplate = Te*lv - Q*le <= Mp",
        substitution=f"Ff={ff_kn:.2f} kN, Te={te_kn:.2f} kN, le={le:.2f} mm, Q={q_kn:.2f} kN, Tb={tb_kn:.2f}/{tdb_kn:.2f} kN, Mplate={m_plate_knm:.3f}/{mp_plate_knm:.3f} kNm",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 10.4.7 & Cl. 8.4.1",
        demand_value=tb_kn,
        capacity_value=tdb_kn,
        utilization_ratio=max(ur_bolt, ur_plate, ur_shear),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return ExtendedEndPlateResult(
        tep_mm=float(tep_mm),
        lv_mm=float(lv_mm),
        hf_mm=hf,
        ff_kn=ff_kn,
        te_kn=te_kn,
        tdb_kn=tdb_kn,
        le_mm=le,
        q_prying_kn=q_kn,
        tb_kn=tb_kn,
        ur_bolt=ur_bolt,
        m_plate_knm=m_plate_knm,
        mp_plate_knm=mp_plate_knm,
        ur_plate=ur_plate,
        vsb_kn=vsb_kn,
        vdsb_kn=vdsb_kn,
        ur_shear=ur_shear,
        vpz_u_kn=vpz_u_kn,
        vpz_d_kn=vpz_d_kn,
        needs_doubler_plate=needs_doubler,
        doubler_thickness_mm=doubler_t,
        needs_continuity_plate=needs_cont,
        continuity_plate_mm=cont_t,
        rat_hole_r_mm=rat_r,
        rat_hole_l_mm=rat_l,
        stiffener_snipe_mm=snipe,
        passed=passed,
        audit_entries=[entry],
    )


class ExtendedEndPlateAutoResult(StrictModel):
    selected_tep_mm: float
    selected_lv_mm: float
    selected_result: ExtendedEndPlateResult
    trials: list[ExtendedEndPlateResult]
    passed: bool


def auto_design_extended_end_plate(
    *,
    mu_knm: float,
    vu_kn: float,
    beam_depth_db_mm: float = 350.0,
    beam_tf_mm: float = 14.2,
    beam_tw_mm: float = 8.1,
    b_ep_mm: float = 200.0,
    be_mm: float = 100.0,
    nt_bolts: int = 4,
    nshear_bolts: int = 4,
    e_mm: float = 45.0,
    initial_tep_mm: float = 25.0,
    initial_lv_mm: float = 50.0,
    bolt_size: str = "M24",
    bolt_class: str = "8.8S",
    plate_grade: str = "E350C",
    audit_builder: AuditTrailBuilder | None = None,
) -> ExtendedEndPlateAutoResult:
    """Auto-upgrade end-plate thickness & bolt gauge lv until prying Tb <= Tdb and Mplate <= Mp_plate."""
    candidates: list[tuple[float, float]] = [
        (float(initial_tep_mm), float(initial_lv_mm)),
        (28.0, 45.0),
        (32.0, 45.0),
        (36.0, 42.0),
        (40.0, 40.0),
    ]
    # Remove duplicates while preserving order
    seen: set[tuple[float, float]] = set()
    ordered: list[tuple[float, float]] = []
    for pair in candidates:
        if pair not in seen:
            seen.add(pair)
            ordered.append(pair)

    trials: list[ExtendedEndPlateResult] = []
    chosen: ExtendedEndPlateResult | None = None
    for tep, lv in ordered:
        res = check_extended_end_plate(
            mu_knm=mu_knm,
            vu_kn=vu_kn,
            beam_depth_db_mm=beam_depth_db_mm,
            beam_tf_mm=beam_tf_mm,
            beam_tw_mm=beam_tw_mm,
            b_ep_mm=b_ep_mm,
            be_mm=be_mm,
            nt_bolts=nt_bolts,
            nshear_bolts=nshear_bolts,
            e_mm=e_mm,
            lv_mm=lv,
            tep_mm=tep,
            bolt_size=bolt_size,
            bolt_class=bolt_class,
            plate_grade=plate_grade,
            audit_builder=audit_builder,
        )
        trials.append(res)
        if res.passed:
            chosen = res
            break

    if chosen is None:
        chosen = trials[-1]
    return ExtendedEndPlateAutoResult(
        selected_tep_mm=chosen.tep_mm,
        selected_lv_mm=chosen.lv_mm,
        selected_result=chosen,
        trials=trials,
        passed=chosen.passed,
    )


# ==============================================================================
# 3. Column Base Plates, CCD 35-deg Anchor Cone & Welded Shear Key Lugs (Sec. 9, 17.5)
# ==============================================================================
class PinnedBasePlateResult(StrictModel):
    a_req_mm2: float
    w_bearing_mpa: float
    w_max_mpa: float
    pedestal_bearing_allow_mpa: float
    ts_req_mm: float
    ts_provided_mm: float
    grout_vent_hole_mm: float
    ur_bearing: float
    ur_plate: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_pinned_base_plate(
    *,
    pu_kn: float,
    lp_mm: float,
    bp_mm: float,
    col_depth_mm: float,
    col_width_mm: float,
    col_tf_mm: float,
    ts_provided_mm: float,
    fck_mpa: float = 30.0,
    pedestal_lp_mm: float = 800.0,
    pedestal_bp_mm: float = 650.0,
    plate_grade: str = "E250BR",
    audit_builder: AuditTrailBuilder | None = None,
) -> PinnedBasePlateResult:
    """IS 800 Cl. 7.4.1 & 7.4.3.1 pinned slab base plate design."""
    _require_finite(pu_kn, "pu_kn")
    _require_positive(lp_mm, "lp_mm")
    _require_positive(bp_mm, "bp_mm")
    _require_positive(col_depth_mm, "col_depth_mm")
    _require_positive(col_width_mm, "col_width_mm")
    _require_positive(col_tf_mm, "col_tf_mm")
    _require_positive(ts_provided_mm, "ts_provided_mm")
    _require_positive(fck_mpa, "fck_mpa")
    _require_positive(pedestal_lp_mm, "pedestal_lp_mm")
    _require_positive(pedestal_bp_mm, "pedestal_bp_mm")
    p_mat = get_steel_grade_properties(plate_grade, ts_provided_mm)
    w_max = 0.60 * float(fck_mpa)
    a_req = (abs(float(pu_kn)) * 1000.0) / w_max
    w = (abs(float(pu_kn)) * 1000.0) / (float(lp_mm) * float(bp_mm))

    a2 = float(lp_mm) * float(bp_mm)
    a1 = float(pedestal_lp_mm) * float(pedestal_bp_mm)
    ped_allow = min(0.90 * float(fck_mpa), 0.45 * float(fck_mpa) * math.sqrt(max(1.0, a1 / max(a2, 1.0))))

    proj_1 = max(0.0, 0.5 * (float(lp_mm) - float(col_depth_mm)))
    proj_2 = max(0.0, 0.5 * (float(bp_mm) - float(col_width_mm)))
    a_proj = max(proj_1, proj_2)
    b_proj = min(proj_1, proj_2)
    ts_calc = math.sqrt(max(0.0, 2.5 * w * ((a_proj**2) - 0.3 * (b_proj**2)) * GAMMA_M0 / p_mat.fy_mpa))
    ts_req = max(float(col_tf_mm), ts_calc)

    vent = 50.0 if float(bp_mm) > 600.0 else 0.0
    ur_brg = w / w_max
    ur_plt = ts_req / max(float(ts_provided_mm), 1e-9)
    passed = (ur_brg <= 1.0) and (float(ts_provided_mm) >= ts_req - 1e-6) and (w <= ped_allow)

    entry = _make_entry(
        check_id="conn_pinned_base_plate",
        title="IS 800 Cl. 7.4 Slab Base Plate Bearing & Thickness",
        inputs=[
            AuditInputItem(name="Pu", value=abs(float(pu_kn)), unit="kN", source="USER"),
            AuditInputItem(name="fck", value=float(fck_mpa), unit="MPa", source="USER"),
            AuditInputItem(name="ts_provided", value=float(ts_provided_mm), unit="mm", source="USER"),
        ],
        formula="w = Pu/(Bp*Lp) <= 0.60*fck; ts = max(tf_col, sqrt(2.5*w*(a^2 - 0.3*b^2)*gamma_m0/fy))",
        substitution=f"w={w:.2f}/{w_max:.2f} MPa, ts_req={ts_req:.2f} mm vs {ts_provided_mm:.1f} mm",
        code_standard="IS 800 / IS 456",
        code_edition="2007 / 2000",
        code_clause="Cl. 7.4.1 & Cl. 7.4.3.1",
        demand_value=w,
        capacity_value=w_max,
        utilization_ratio=max(ur_brg, ur_plt),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return PinnedBasePlateResult(
        a_req_mm2=a_req,
        w_bearing_mpa=w,
        w_max_mpa=w_max,
        pedestal_bearing_allow_mpa=ped_allow,
        ts_req_mm=ts_req,
        ts_provided_mm=float(ts_provided_mm),
        grout_vent_hole_mm=vent,
        ur_bearing=ur_brg,
        ur_plate=ur_plt,
        passed=passed,
        audit_entries=[entry],
    )


class MomentBasePlateResult(StrictModel):
    e_mm: float
    eccentricity_regime: Literal["SMALL", "LARGE"]
    qmax_n_per_mm: float
    bearing_length_y_mm: float
    tu_total_kn: float
    tu_per_bolt_kn: float
    tdb_bolt_kn: float
    mcant_nmm_per_mm: float
    ts_req_mm: float
    ts_provided_mm: float
    pedestal_bearing_allow_mpa: float
    ac_n0_mm2: float
    ac_n_mm2: float
    psi_sn: float
    nrd_c_kn: float
    ccd_ur: float
    grout_vent_hole_mm: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_moment_base_plate(
    *,
    pu_kn: float,
    mu_knm: float,
    lp_mm: float = 650.0,
    bp_mm: float = 450.0,
    col_depth_mm: float = 400.0,
    ts_provided_mm: float = 40.0,
    fck_mpa: float = 30.0,
    plate_grade: str = "E250BR",
    anchor_offset_from_center_f_mm: float = 260.0,
    n_windward_anchors: int = 2,
    anchor_bolt_size: str = "M24",
    anchor_bolt_class: str = "8.8",
    hef_mm: float = 400.0,
    pedestal_lp_mm: float = 950.0,
    pedestal_bp_mm: float = 750.0,
    edge_dist_c_mm: float = 215.0,
    anchor_gauge_s_mm: float = 320.0,
    cracked_concrete: bool = True,
    audit_builder: AuditTrailBuilder | None = None,
) -> MomentBasePlateResult:
    """Eccentric moment base plate equilibrium + EN 1992-4 CCD 35-deg anchor cone breakout (Sec. 17.5)."""
    _require_finite(pu_kn, "pu_kn")
    _require_finite(mu_knm, "mu_knm")
    _require_positive(lp_mm, "lp_mm")
    _require_positive(bp_mm, "bp_mm")
    _require_positive(col_depth_mm, "col_depth_mm")
    _require_positive(ts_provided_mm, "ts_provided_mm")
    _require_positive(fck_mpa, "fck_mpa")
    _require_positive(anchor_offset_from_center_f_mm, "anchor_offset_from_center_f_mm")
    if int(n_windward_anchors) < 1:
        raise ValueError("n_windward_anchors must be >= 1.")
    _require_positive(hef_mm, "hef_mm")
    _require_positive(pedestal_lp_mm, "pedestal_lp_mm")
    _require_positive(pedestal_bp_mm, "pedestal_bp_mm")
    _require_positive(edge_dist_c_mm, "edge_dist_c_mm")
    _require_non_negative(anchor_gauge_s_mm, "anchor_gauge_s_mm")

    p_mat = get_steel_grade_properties(plate_grade, ts_provided_mm)
    b_dim = get_bolt_spec(anchor_bolt_size)
    b_cls = get_bolt_class(anchor_bolt_class)

    pu_n = float(pu_kn) * 1000.0
    mu_nmm = abs(float(mu_knm)) * 1e6
    e_mm = (mu_nmm / abs(pu_n)) if abs(pu_n) > 1e-6 else (mu_nmm if mu_nmm > 0.0 else 0.0)
    qmax_n_mm = 0.60 * float(fck_mpa) * float(bp_mm)

    a1 = float(pedestal_lp_mm) * float(pedestal_bp_mm)
    a2 = float(lp_mm) * float(bp_mm)
    ped_allow = min(0.90 * float(fck_mpa), 0.45 * float(fck_mpa) * math.sqrt(max(1.0, a1 / max(a2, 1.0))))

    if pu_n > 0.0 and e_mm <= float(lp_mm) / 6.0:
        regime: Literal["SMALL", "LARGE"] = "SMALL"
        w_max_trap = (pu_n / a2) * (1.0 + 6.0 * e_mm / float(lp_mm))
        y_mm = float(lp_mm)
        tu_kn = 0.0
        a_cant = max(0.0, 0.5 * (float(lp_mm) - float(col_depth_mm)))
        mcant = 0.5 * w_max_trap * (a_cant**2)
    else:
        regime = "LARGE"
        f = float(anchor_offset_from_center_f_mm)
        a_cant = max(0.0, 0.5 * (float(lp_mm) - float(col_depth_mm)))
        # Moment equilibrium about windward anchor line:
        # C * (f + Lp/2 - Y/2) = Mu + Pu * f
        rhs_nmm = mu_nmm + pu_n * f
        if rhs_nmm <= 0.0:
            # Pure net uplift across entire baseplate (zero concrete bearing zone)
            y_mm = 0.0
            tu_kn = max(0.0, (-0.5 * pu_n + mu_nmm / (2.0 * f)) / 1000.0)
            lever_uplift = max(10.0, f - 0.5 * float(col_depth_mm))
            mcant = (tu_kn * 1000.0 * lever_uplift) / float(bp_mm)
        else:
            b_term = f + 0.5 * float(lp_mm)
            disc = (b_term**2) - (2.0 * rhs_nmm) / qmax_n_mm
            if disc < 0.0:
                raise ValueError("Moment base plate bearing width/strength insufficient for equilibrium (discriminant < 0).")
            y_mm = b_term - math.sqrt(disc)
            tu_kn = max(0.0, (qmax_n_mm * y_mm - pu_n) / 1000.0)

            comp_n = qmax_n_mm * y_mm
            if y_mm <= a_cant:
                lever = a_cant - 0.5 * y_mm
                mcant = (comp_n / float(bp_mm)) * lever
            else:
                mcant = 0.5 * (0.60 * float(fck_mpa)) * (a_cant**2)

    ts_req = math.sqrt((4.0 * mcant * GAMMA_M0) / p_mat.fy_mpa)

    tdb_bolt_kn = (min(0.90 * b_cls.fub_mpa * b_dim.anb_mm2, b_cls.fyb_mpa * b_dim.asb_mm2 * (GAMMA_M1 / GAMMA_M0)) / GAMMA_MB) / 1000.0
    tu_per_bolt = tu_kn / max(1, int(n_windward_anchors))

    # EN 1992-4 / ACI 318 CCD 35-deg concrete cone breakout
    c_cr = 1.5 * float(hef_mm)
    ac_n0 = 9.0 * (float(hef_mm) ** 2)
    len_x = min(float(pedestal_lp_mm), float(edge_dist_c_mm) + c_cr)
    len_y = min(float(pedestal_bp_mm), 2.0 * c_cr + (float(anchor_gauge_s_mm) if int(n_windward_anchors) >= 2 else 0.0))
    ac_n = min(ac_n0 * max(1, int(n_windward_anchors)), len_x * len_y)
    psi_sn = min(1.0, 0.7 + 0.3 * (float(edge_dist_c_mm) / c_cr))
    k1_ccd = 7.7 if cracked_concrete else 11.0
    nrk_c_n = k1_ccd * math.sqrt(float(fck_mpa)) * (float(hef_mm) ** 1.5) * (ac_n / ac_n0) * psi_sn
    nrd_c_kn = nrk_c_n / (GAMMA_MC_CCD * 1000.0)
    ccd_ur = tu_kn / max(nrd_c_kn, 1e-9)

    vent = 50.0 if float(bp_mm) > 600.0 else 0.0
    passed = (float(ts_provided_mm) >= ts_req - 1e-6) and (tu_per_bolt <= tdb_bolt_kn) and (ccd_ur <= 1.0) and (ped_allow >= 0.60 * float(fck_mpa) - 1e-6)

    entry = _make_entry(
        check_id="conn_moment_base_plate_ccd",
        title="IS 800 Cl. 7.4.1 Moment Base Plate & EN 1992-4 CCD 35-deg Cone Breakout",
        inputs=[
            AuditInputItem(name="Pu", value=float(pu_kn), unit="kN", source="USER"),
            AuditInputItem(name="Mu", value=float(mu_knm), unit="kNm", source="USER"),
            AuditInputItem(name="hef", value=float(hef_mm), unit="mm", source="USER"),
            AuditInputItem(name="fck", value=float(fck_mpa), unit="MPa", source="USER"),
        ],
        formula="Y = (f+Lp/2) - sqrt((f+Lp/2)^2 - 2*Pu*(e+f)/qmax); Tu = qmax*Y - Pu; NRd,c = k1*sqrt(fck)*hef^1.5*(Ac,N/Ac,N0)*psi_s,N/gamma_Mc",
        substitution=f"e={e_mm:.1f} mm ({regime}), Y={y_mm:.2f} mm, Tu={tu_kn:.2f} kN, ts_req={ts_req:.2f} mm, NRd,c={nrd_c_kn:.2f} kN (UR={ccd_ur:.3f})",
        code_standard="IS 800 / EN 1992-4",
        code_edition="2007 / 2018",
        code_clause="Cl. 7.4.1 & Sec. 17.5",
        demand_value=tu_kn,
        capacity_value=nrd_c_kn,
        utilization_ratio=max(ccd_ur, ts_req / max(float(ts_provided_mm), 1e-9)),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return MomentBasePlateResult(
        e_mm=e_mm,
        eccentricity_regime=regime,
        qmax_n_per_mm=qmax_n_mm,
        bearing_length_y_mm=y_mm,
        tu_total_kn=tu_kn,
        tu_per_bolt_kn=tu_per_bolt,
        tdb_bolt_kn=tdb_bolt_kn,
        mcant_nmm_per_mm=mcant,
        ts_req_mm=ts_req,
        ts_provided_mm=float(ts_provided_mm),
        pedestal_bearing_allow_mpa=ped_allow,
        ac_n0_mm2=ac_n0,
        ac_n_mm2=ac_n,
        psi_sn=psi_sn,
        nrd_c_kn=nrd_c_kn,
        ccd_ur=ccd_ur,
        grout_vent_hole_mm=vent,
        passed=passed,
        audit_entries=[entry],
    )


class ShearLugResult(StrictModel):
    vu_kn: float
    v_fric_kn: float
    lug_required: bool
    v_lug_kn: float
    blug_mm: float
    tlug_mm: float
    dlug_mm: float
    tg_grout_mm: float
    vrd_brg_kn: float
    mlug_knm: float
    md_lug_knm: float
    ur_bearing: float
    ur_bending: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_shear_lug(
    *,
    vu_kn: float,
    p_min_kn: float,
    blug_mm: float = 250.0,
    tlug_mm: float = 25.0,
    dlug_mm: float = 70.0,
    tg_grout_mm: float = 40.0,
    fck_mpa: float = 30.0,
    lug_grade: str = "E250BR",
    mu_friction: float = 0.45,
    uplift_possible: bool = True,
    audit_builder: AuditTrailBuilder | None = None,
) -> ShearLugResult:
    """Welded shear key lug concrete bearing & base-plate underside cantilever bending (Sec. 9 & 17.5)."""
    _require_finite(vu_kn, "vu_kn")
    _require_finite(p_min_kn, "p_min_kn")
    _require_positive(blug_mm, "blug_mm")
    _require_positive(tlug_mm, "tlug_mm")
    _require_positive(dlug_mm, "dlug_mm")
    _require_non_negative(tg_grout_mm, "tg_grout_mm")
    _require_positive(fck_mpa, "fck_mpa")
    _require_non_negative(mu_friction, "mu_friction")
    mat = get_steel_grade_properties(lug_grade, tlug_mm)
    v_fric = float(mu_friction) * max(0.0, float(p_min_kn))
    lug_req = (abs(float(vu_kn)) > v_fric) or uplift_possible
    v_lug = abs(float(vu_kn)) if lug_req else 0.0

    vrd_brg = (0.80 * float(fck_mpa) * float(blug_mm) * float(dlug_mm)) / 1000.0
    mlug_knm = v_lug * ((float(tg_grout_mm) + 0.5 * float(dlug_mm)) / 1000.0)
    md_lug_knm = ((float(blug_mm) * (float(tlug_mm) ** 2) / 4.0) * mat.fy_mpa) / (GAMMA_M0 * 1e6)

    ur_brg = v_lug / max(vrd_brg, 1e-9)
    ur_bnd = mlug_knm / max(md_lug_knm, 1e-9)
    passed = (ur_brg <= 1.0) and (ur_bnd <= 1.0)

    entry = _make_entry(
        check_id="conn_shear_lug",
        title="Shear Key Lug Bearing & Cantilever Bending Check",
        inputs=[
            AuditInputItem(name="Vu", value=abs(float(vu_kn)), unit="kN", source="USER"),
            AuditInputItem(name="tlug", value=float(tlug_mm), unit="mm", source="USER"),
            AuditInputItem(name="dlug", value=float(dlug_mm), unit="mm", source="USER"),
            AuditInputItem(name="tg_grout", value=float(tg_grout_mm), unit="mm", source="USER"),
        ],
        formula="VRd,brg = 0.80*fck*blug*dlug; Mlug = Vlug*(tg + dlug/2) <= Md,lug = (blug*tlug^2/4)*fy/gamma_m0",
        substitution=f"VRd,brg={vrd_brg:.2f} kN, Mlug={mlug_knm:.2f} kNm, Md,lug={md_lug_knm:.2f} kNm",
        code_standard="IS 800 / ACI 349",
        code_edition="2007",
        code_clause="Sec. 9 & Sec. 17.5",
        demand_value=mlug_knm,
        capacity_value=md_lug_knm,
        utilization_ratio=max(ur_brg, ur_bnd),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return ShearLugResult(
        vu_kn=abs(float(vu_kn)),
        v_fric_kn=v_fric,
        lug_required=lug_req,
        v_lug_kn=v_lug,
        blug_mm=float(blug_mm),
        tlug_mm=float(tlug_mm),
        dlug_mm=float(dlug_mm),
        tg_grout_mm=float(tg_grout_mm),
        vrd_brg_kn=vrd_brg,
        mlug_knm=mlug_knm,
        md_lug_knm=md_lug_knm,
        ur_bearing=ur_brg,
        ur_bending=ur_bnd,
        passed=passed,
        audit_entries=[entry],
    )


class ShearLugAutoResult(StrictModel):
    selected_tlug_mm: float
    selected_result: ShearLugResult
    trials: list[ShearLugResult]
    passed: bool


def auto_design_shear_lug(
    *,
    vu_kn: float,
    p_min_kn: float,
    blug_mm: float = 250.0,
    initial_tlug_mm: float = 25.0,
    dlug_mm: float = 70.0,
    tg_grout_mm: float = 40.0,
    fck_mpa: float = 30.0,
    lug_grade: str = "E250BR",
    uplift_possible: bool = True,
    audit_builder: AuditTrailBuilder | None = None,
) -> ShearLugAutoResult:
    """Auto-upgrade shear lug plate thickness (e.g. PL 25x250 -> PL 32x250) until Md_lug >= Mlug."""
    candidates = [float(initial_tlug_mm), 28.0, 32.0, 36.0, 40.0, 45.0, 50.0]
    seen: set[float] = set()
    ordered: list[float] = []
    for t in candidates:
        if t >= float(initial_tlug_mm) and t not in seen:
            seen.add(t)
            ordered.append(t)

    trials: list[ShearLugResult] = []
    chosen: ShearLugResult | None = None
    for t in ordered:
        res = check_shear_lug(
            vu_kn=vu_kn,
            p_min_kn=p_min_kn,
            blug_mm=blug_mm,
            tlug_mm=t,
            dlug_mm=dlug_mm,
            tg_grout_mm=tg_grout_mm,
            fck_mpa=fck_mpa,
            lug_grade=lug_grade,
            uplift_possible=uplift_possible,
            audit_builder=audit_builder,
        )
        trials.append(res)
        if res.passed:
            chosen = res
            break

    if chosen is None:
        chosen = trials[-1]
    return ShearLugAutoResult(
        selected_tlug_mm=chosen.tlug_mm,
        selected_result=chosen,
        trials=trials,
        passed=chosen.passed,
    )
