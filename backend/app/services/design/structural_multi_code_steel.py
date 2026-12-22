"""Multi-Code Structural Steel Member Engine (AISC 360-22 LRFD & Eurocode 3 EN 1993-1-1)
and Tekla-Grade Connection Detailer (Gusset Plates, Bolted Splices, Haunched Moment Knees).

All internal calculations run strictly in IEEE-754 float64 SI units [N, mm, MPa, N*mm, rad].
Emits validated CalculationAuditEntry records plus 2D SVG & AC1015 DXF shop-drawing payloads.
"""

from __future__ import annotations

import io
import math
from datetime import datetime, timezone
from typing import Any, Final, Literal

import ezdxf
from pydantic import Field

from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-steel-multicode-v1.0.0"
SOLVER_BACKEND: Final[str] = "scipy_inprocess"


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
        discipline="STEEL_MULTI_CODE",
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
# Pydantic v2 Strict Schemas
# ==============================================================================
class SteelSectionGeometry(StrictModel):
    designation: str = "W310x97 / HEB300"
    d_mm: float = Field(gt=0.0)
    bf_mm: float = Field(gt=0.0)
    tf_mm: float = Field(gt=0.0)
    tw_mm: float = Field(gt=0.0)
    r_root_mm: float = Field(default=15.0, ge=0.0)
    area_mm2: float = Field(gt=0.0)
    ix_mm4: float = Field(gt=0.0)
    iy_mm4: float = Field(gt=0.0)
    sx_mm3: float = Field(gt=0.0)
    zx_mm3: float = Field(gt=0.0)
    sy_mm3: float = Field(gt=0.0)
    zy_mm3: float = Field(gt=0.0)
    rx_mm: float = Field(gt=0.0)
    ry_mm: float = Field(gt=0.0)
    j_mm4: float = Field(gt=0.0)
    cw_mm6: float = Field(gt=0.0)


class SteelMemberCheckInput(StrictModel):
    code: Literal["AISC360", "EC3"] = "AISC360"
    section: SteelSectionGeometry
    fy_mpa: float = Field(default=345.0, gt=0.0)
    fu_mpa: float = Field(default=450.0, gt=0.0)
    e_mpa: float = Field(default=200_000.0, gt=0.0)
    g_mpa: float = Field(default=77_000.0, gt=0.0)
    lx_eff_mm: float = Field(default=4000.0, gt=0.0)
    ly_eff_mm: float = Field(default=4000.0, gt=0.0)
    lb_ltb_mm: float = Field(default=4000.0, gt=0.0)
    cb_or_c1: float = Field(default=1.0, ge=1.0, le=3.0)
    pr_kn: float = Field(default=600.0)  # + compression, - tension
    mrx_knm: float = Field(default=150.0)
    mry_knm: float = Field(default=25.0)
    vr_kn: float = Field(default=120.0)
    net_area_ratio: float = Field(default=0.85, gt=0.0, le=1.0)
    shear_lag_u: float = Field(default=0.90, gt=0.0, le=1.0)
    # Eurocode 3 specifics
    ec3_gamma_m0: float = Field(default=1.00, ge=1.0, le=1.3)
    ec3_gamma_m1: float = Field(default=1.00, ge=1.0, le=1.3)
    ec3_gamma_m2: float = Field(default=1.25, ge=1.0, le=1.5)
    ec3_ltb_method: Literal["general", "rolled"] = "rolled"
    ec3_cmy: float = Field(default=0.90, ge=0.4, le=1.0)
    ec3_cmz: float = Field(default=0.90, ge=0.4, le=1.0)
    ec3_cmlt: float = Field(default=0.90, ge=0.4, le=1.0)
    input_source: InputSourceLiteral = "USER"


class SteelMemberCheckResult(StrictModel):
    solver_backend: str
    solver_version: str
    code: Literal["AISC360", "EC3"]
    section_class: int
    phi_pn_tension_kn: float
    phi_pn_compression_kn: float
    phi_mnx_ltb_knm: float
    phi_mny_knm: float
    phi_vn_kn: float
    lp_mm: float
    lr_mm: float
    mcr_ltb_knm: float
    axial_ur: float
    flexure_x_ur: float
    shear_ur: float
    interaction_ur: float
    interaction_clause: str
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


# ==============================================================================
# 1. AISC 360-22 (LRFD) Member Design Engine
# ==============================================================================
def check_steel_member_aisc360(
    spec: SteelMemberCheckInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> SteelMemberCheckResult:
    """AISC 360-22 LRFD tension, compression, LTB flexure, shear & H1-1 interaction."""
    s = spec.section
    fy, fu, e = spec.fy_mpa, spec.fu_mpa, spec.e_mpa

    # Chapter D: Tension (phi_t = 0.90 yielding, 0.75 rupture)
    ae_tens = s.area_mm2 * spec.net_area_ratio * spec.shear_lag_u
    phi_pt_y = 0.90 * fy * s.area_mm2 / 1000.0
    phi_pt_r = 0.75 * fu * ae_tens / 1000.0
    phi_pn_tens = min(phi_pt_y, phi_pt_r)

    # Chapter E: Compression
    kl_rx = spec.lx_eff_mm / s.rx_mm
    kl_ry = spec.ly_eff_mm / s.ry_mm
    kl_r = max(kl_rx, kl_ry)
    fe = (math.pi**2 * e) / (kl_r * kl_r)
    limit_slend = 4.71 * math.sqrt(e / fy)
    if kl_r <= limit_slend:
        fcr = (0.658 ** (fy / fe)) * fy
    else:
        fcr = 0.877 * fe
    phi_pn_comp = 0.90 * fcr * s.area_mm2 / 1000.0

    # Chapter F2: Flexure & LTB (doubly symmetric I-shapes)
    mp_nmm = fy * s.zx_mm3
    lp_mm = 1.76 * s.ry_mm * math.sqrt(e / fy)
    ho = max(1.0, s.d_mm - s.tf_mm)
    rts_sq = math.sqrt(s.iy_mm4 * s.cw_mm6) / s.sx_mm3
    rts = math.sqrt(rts_sq)
    c_ltb = 1.0
    j_term = (s.j_mm4 * c_ltb) / (s.sx_mm3 * ho)
    lr_mm = 1.95 * rts * (e / (0.7 * fy)) * math.sqrt(j_term + math.sqrt(j_term**2 + 6.76 * ((0.7 * fy / e) ** 2)))

    lb = spec.lb_ltb_mm
    cb = spec.cb_or_c1
    mcr_nmm = (
        (cb * math.pi**2 * e / ((lb / rts) ** 2))
        * math.sqrt(1.0 + 0.078 * j_term * ((lb / rts) ** 2))
        * s.sx_mm3
    )
    if lb <= lp_mm:
        mn_ltb_nmm = mp_nmm
    elif lb <= lr_mm:
        mn_ltb_nmm = min(mp_nmm, cb * (mp_nmm - (mp_nmm - 0.7 * fy * s.sx_mm3) * ((lb - lp_mm) / (lr_mm - lp_mm))))
    else:
        mn_ltb_nmm = min(mp_nmm, mcr_nmm)

    # Check FLB (F3)
    lam_f = (0.5 * s.bf_mm) / s.tf_mm
    lam_pf = 0.38 * math.sqrt(e / fy)
    lam_rf = 1.00 * math.sqrt(e / fy)
    if lam_f <= lam_pf:
        mn_flb_nmm = mp_nmm
        sec_cls = 1
    elif lam_f <= lam_rf:
        mn_flb_nmm = mp_nmm - (mp_nmm - 0.7 * fy * s.sx_mm3) * ((lam_f - lam_pf) / (lam_rf - lam_pf))
        sec_cls = 3
    else:
        kc = 0.70
        mn_flb_nmm = (0.9 * e * kc * s.sx_mm3) / (lam_f * lam_f)
        sec_cls = 4

    phi_mnx = 0.90 * min(mn_ltb_nmm, mn_flb_nmm) / 1e6
    phi_mny = 0.90 * min(fy * s.zy_mm3, 1.6 * fy * s.sy_mm3) / 1e6

    # Chapter G2: Shear
    h_web = max(1.0, s.d_mm - 2.0 * s.tf_mm)
    aw = s.d_mm * s.tw_mm
    if h_web / s.tw_mm <= 2.24 * math.sqrt(e / fy):
        phi_v, cv1 = 1.00, 1.00
    else:
        phi_v = 0.90
        kv = 5.34
        lim1 = 1.10 * math.sqrt(kv * e / fy)
        cv1 = 1.0 if (h_web / s.tw_mm <= lim1) else (lim1 / (h_web / s.tw_mm))
    phi_vn = phi_v * 0.60 * fy * aw * cv1 / 1000.0

    # Chapter H1-1 Combined Axial + Flexure Interaction
    pr = abs(spec.pr_kn)
    pc = phi_pn_comp if spec.pr_kn >= 0.0 else phi_pn_tens
    axial_ratio = pr / max(pc, 1e-6)
    mx_ratio = abs(spec.mrx_knm) / max(phi_mnx, 1e-6)
    my_ratio = abs(spec.mry_knm) / max(phi_mny, 1e-6)
    if axial_ratio >= 0.20:
        inter_ur = axial_ratio + (8.0 / 9.0) * (mx_ratio + my_ratio)
        clause = "AISC 360-22 Eq. H1-1a"
    else:
        inter_ur = 0.5 * axial_ratio + (mx_ratio + my_ratio)
        clause = "AISC 360-22 Eq. H1-1b"

    shear_ur = abs(spec.vr_kn) / max(phi_vn, 1e-6)
    passed = (inter_ur <= 1.0) and (shear_ur <= 1.0) and (axial_ratio <= 1.0)

    entries = [
        _make_entry(
            check_id="aisc360_member_h1_1",
            title=f"AISC 360-22 LRFD Member & H1-1 Interaction ({s.designation})",
            inputs=[
                AuditInputItem(name="Pr", value=spec.pr_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="Mrx", value=spec.mrx_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Fy", value=fy, unit="MPa", source=spec.input_source),
            ],
            formula="H1-1a/b: Pr/Pc + (8/9)(Mrx/Mcx + Mry/Mcy) <= 1.0",
            substitution=f"phiPn={phi_pn_comp:.2f} kN, phiMnx={phi_mnx:.2f} kNm, phiVn={phi_vn:.2f} kN, UR={inter_ur:.4f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard="AISC 360",
            code_edition="2022",
            code_clause=clause,
            demand_value=max(inter_ur, shear_ur),
            capacity_value=1.0,
            utilization_ratio=max(inter_ur, shear_ur),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return SteelMemberCheckResult(
        solver_backend=SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code="AISC360",
        section_class=sec_cls,
        phi_pn_tension_kn=phi_pn_tens,
        phi_pn_compression_kn=phi_pn_comp,
        phi_mnx_ltb_knm=phi_mnx,
        phi_mny_knm=phi_mny,
        phi_vn_kn=phi_vn,
        lp_mm=lp_mm,
        lr_mm=lr_mm,
        mcr_ltb_knm=mcr_nmm / 1e6,
        axial_ur=axial_ratio,
        flexure_x_ur=mx_ratio,
        shear_ur=shear_ur,
        interaction_ur=inter_ur,
        interaction_clause=clause,
        passed=passed,
        audit_entries=entries,
    )


# ==============================================================================
# 2. Eurocode 3 (EN 1993-1-1) Member Design Engine
# ==============================================================================
def _ec3_reduction_factor(lam_bar: float, alpha: float, lam_0: float = 0.2, beta: float = 1.0) -> float:
    if lam_bar <= lam_0:
        return 1.0
    phi = 0.5 * (1.0 + alpha * (lam_bar - lam_0) + beta * (lam_bar * lam_bar))
    chi = 1.0 / max(phi + math.sqrt(max(0.0, phi * phi - beta * (lam_bar * lam_bar))), 1e-12)
    return min(1.0, chi)


def check_steel_member_ec3(
    spec: SteelMemberCheckInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> SteelMemberCheckResult:
    """EN 1993-1-1 (Eurocode 3) classification, tension, buckling, LTB, shear & Eq. 6.61/6.62."""
    s = spec.section
    fy, fu, e, g = spec.fy_mpa, spec.fu_mpa, spec.e_mpa, spec.g_mpa
    gm0, gm1, gm2 = spec.ec3_gamma_m0, spec.ec3_gamma_m1, spec.ec3_gamma_m2
    eps = math.sqrt(235.0 / fy)

    # Cl. 5.5 Classification (pure bending web & outstand flange)
    c_f = 0.5 * (s.bf_mm - s.tw_mm - 2.0 * s.r_root_mm)
    c_w = max(1.0, s.d_mm - 2.0 * (s.tf_mm + s.r_root_mm))
    cf_tf = c_f / s.tf_mm
    cw_tw = c_w / s.tw_mm
    if cf_tf <= 9.0 * eps and cw_tw <= 72.0 * eps:
        sec_cls = 1
    elif cf_tf <= 10.0 * eps and cw_tw <= 83.0 * eps:
        sec_cls = 2
    elif cf_tf <= 14.0 * eps and cw_tw <= 124.0 * eps:
        sec_cls = 3
    else:
        sec_cls = 4

    wy = s.zx_mm3 if sec_cls <= 2 else s.sx_mm3
    wz = s.zy_mm3 if sec_cls <= 2 else s.sy_mm3

    # Cl. 6.2.3 Tension
    n_pl_rd = (s.area_mm2 * fy / gm0) / 1000.0
    n_u_rd = (0.90 * s.area_mm2 * spec.net_area_ratio * fu / gm2) / 1000.0
    nt_rd = min(n_pl_rd, n_u_rd)

    # Cl. 6.3.1 Compression (h/b > 1.2 -> curve a for y-y, curve b for z-z when tf <= 40mm)
    h_b = s.d_mm / s.bf_mm
    alpha_y = 0.21 if (h_b > 1.2 and s.tf_mm <= 40.0) else 0.34
    alpha_z = 0.34 if (h_b > 1.2 and s.tf_mm <= 40.0) else 0.49
    lam_1 = math.pi * math.sqrt(e / fy)
    lam_bar_y = (spec.lx_eff_mm / s.rx_mm) / lam_1
    lam_bar_z = (spec.ly_eff_mm / s.ry_mm) / lam_1
    chi_y = _ec3_reduction_factor(lam_bar_y, alpha_y, lam_0=0.2, beta=1.0)
    chi_z = _ec3_reduction_factor(lam_bar_z, alpha_z, lam_0=0.2, beta=1.0)
    nb_y_rd = (chi_y * s.area_mm2 * fy / gm1) / 1000.0
    nb_z_rd = (chi_z * s.area_mm2 * fy / gm1) / 1000.0
    nb_rd = min(nb_y_rd, nb_z_rd)

    # Cl. 6.3.2 Lateral-Torsional Buckling
    l_lt = spec.lb_ltb_mm
    mcr_nmm = (
        spec.cb_or_c1
        * ((math.pi**2 * e * s.iy_mm4) / (l_lt * l_lt))
        * math.sqrt((s.cw_mm6 / s.iy_mm4) + ((l_lt**2 * g * s.j_mm4) / (math.pi**2 * e * s.iy_mm4)))
    )
    lam_bar_lt = math.sqrt((wy * fy) / max(mcr_nmm, 1e-9))
    if spec.ec3_ltb_method == "rolled":
        alpha_lt = 0.34 if h_b <= 2.0 else 0.49
        chi_lt = min(_ec3_reduction_factor(lam_bar_lt, alpha_lt, lam_0=0.4, beta=0.75), 1.0 / max(lam_bar_lt**2, 1e-9))
    else:
        alpha_lt = 0.21 if h_b <= 2.0 else 0.34
        chi_lt = _ec3_reduction_factor(lam_bar_lt, alpha_lt, lam_0=0.2, beta=1.0)

    mb_rd = (chi_lt * wy * fy / gm1) / 1e6
    mz_rd = (wz * fy / gm0) / 1e6

    # Cl. 6.2.6 Shear
    av = max(s.area_mm2 - 2.0 * s.bf_mm * s.tf_mm + (s.tw_mm + 2.0 * s.r_root_mm) * s.tf_mm, 1.0 * c_w * s.tw_mm)
    v_pl_rd = (av * (fy / math.sqrt(3.0)) / gm0) / 1000.0

    # Cl. 6.3.3 Annex B Interaction Eq. 6.61 & Eq. 6.62
    n_ed = abs(spec.pr_kn)
    my_ed = abs(spec.mrx_knm)
    mz_ed = abs(spec.mry_knm)
    n_rk = (s.area_mm2 * fy) / 1000.0
    my_rk = (wy * fy) / 1e6
    mz_rk = (wz * fy) / 1e6

    if spec.pr_kn >= 0.0:
        n_y_ratio = n_ed / max(chi_y * n_rk / gm1, 1e-6)
        n_z_ratio = n_ed / max(chi_z * n_rk / gm1, 1e-6)
        kyy = min(spec.ec3_cmy * (1.0 + (lam_bar_y - 0.2) * n_y_ratio), spec.ec3_cmy * (1.0 + 0.8 * n_y_ratio)) if sec_cls <= 2 else spec.ec3_cmy * (1.0 + 0.6 * lam_bar_y * n_y_ratio)
        kzz = min(spec.ec3_cmz * (1.0 + (2.0 * lam_bar_z - 0.6) * n_z_ratio), spec.ec3_cmz * (1.0 + 1.4 * n_z_ratio)) if sec_cls <= 2 else spec.ec3_cmz * (1.0 + 0.6 * lam_bar_z * n_z_ratio)
        kyz = 0.6 * kzz if sec_cls <= 2 else kzz
        kzy = max(1.0 - (0.1 * lam_bar_z * n_z_ratio) / max(spec.ec3_cmlt - 0.25, 0.1), 1.0 - 0.1 * n_z_ratio / max(spec.ec3_cmlt - 0.25, 0.1))
        eq661 = n_y_ratio + kyy * (my_ed / max(chi_lt * my_rk / gm1, 1e-6)) + kyz * (mz_ed / max(mz_rk / gm1, 1e-6))
        eq662 = n_z_ratio + kzy * (my_ed / max(chi_lt * my_rk / gm1, 1e-6)) + kzz * (mz_ed / max(mz_rk / gm1, 1e-6))
        inter_ur = max(eq661, eq662)
        clause = "EN 1993-1-1 Eq. 6.61 & 6.62"
        axial_ur = n_ed / max(nb_rd, 1e-6)
    else:
        axial_ur = n_ed / max(nt_rd, 1e-6)
        inter_ur = axial_ur + (my_ed / max(mb_rd, 1e-6)) + (mz_ed / max(mz_rd, 1e-6))
        clause = "EN 1993-1-1 Cl. 6.2.9"

    shear_ur = abs(spec.vr_kn) / max(v_pl_rd, 1e-6)
    passed = (inter_ur <= 1.0) and (shear_ur <= 1.0) and (axial_ur <= 1.0)

    entries = [
        _make_entry(
            check_id="ec3_member_661_662",
            title=f"Eurocode 3 EN 1993-1-1 Member & Eq. 6.61-6.62 ({s.designation})",
            inputs=[
                AuditInputItem(name="N_Ed", value=spec.pr_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="My_Ed", value=spec.mrx_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="fy", value=fy, unit="MPa", source=spec.input_source),
            ],
            formula="N_Ed/(chi*N_Rk/gM1) + k_yy*My_Ed/(chi_LT*My_Rk/gM1) + k_yz*Mz_Ed/(Mz_Rk/gM1) <= 1.0",
            substitution=f"Class={sec_cls}, Nb_Rd={nb_rd:.2f} kN, Mb_Rd={mb_rd:.2f} kNm, Vpl_Rd={v_pl_rd:.2f} kN, UR={inter_ur:.4f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard="EN 1993-1-1",
            code_edition="2005",
            code_clause=clause,
            demand_value=max(inter_ur, shear_ur),
            capacity_value=1.0,
            utilization_ratio=max(inter_ur, shear_ur),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return SteelMemberCheckResult(
        solver_backend=SOLVER_BACKEND,
        solver_version=SOLVER_VERSION,
        code="EC3",
        section_class=sec_cls,
        phi_pn_tension_kn=nt_rd,
        phi_pn_compression_kn=nb_rd,
        phi_mnx_ltb_knm=mb_rd,
        phi_mny_knm=mz_rd,
        phi_vn_kn=v_pl_rd,
        lp_mm=0.4 * lam_1 * s.ry_mm,
        lr_mm=spec.lb_ltb_mm,
        mcr_ltb_knm=mcr_nmm / 1e6,
        axial_ur=axial_ur,
        flexure_x_ur=my_ed / max(mb_rd, 1e-6),
        shear_ur=shear_ur,
        interaction_ur=inter_ur,
        interaction_clause=clause,
        passed=passed,
        audit_entries=entries,
    )


def check_steel_member_multi_code(
    spec: SteelMemberCheckInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> SteelMemberCheckResult:
    """Dispatch steel member check to AISC 360-22 or Eurocode 3 (EN 1993-1-1)."""
    if spec.code == "EC3":
        return check_steel_member_ec3(spec, audit_builder=audit_builder)
    return check_steel_member_aisc360(spec, audit_builder=audit_builder)


# ==============================================================================
# 3. Tekla-Grade General Connection Detailer + 2D SVG & AC1015 DXF Payloads
# ==============================================================================
class TeklaConnectionShopPayload(StrictModel):
    connection_type: Literal["bracing_gusset", "bolted_splice", "haunched_knee"]
    title: str
    utilization_ratio: float
    passed: bool
    governing_check: str
    summary_metrics: dict[str, float]
    svg: str
    dxf_ac1015: str
    dxf_version: str = "AC1015"
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def _build_ac1015_dxf_from_primitives(
    lines: list[tuple[str, tuple[float, float], tuple[float, float]]],
    circles: list[tuple[str, tuple[float, float], float]],
    texts: list[tuple[str, tuple[float, float], float, str]],
) -> str:
    """Generate valid AC1015 (R2000) DXF string using ezdxf."""
    doc = ezdxf.new("R2000")
    for layer_name, color in (("OUTLINE", 7), ("PLATES", 4), ("BOLTS", 1), ("WELDS", 3), ("DIMENSIONS", 2), ("TEXT", 6)):
        if layer_name not in doc.layers:
            doc.layers.add(layer_name, color=color)
    msp = doc.modelspace()
    for layer, p1, p2 in lines:
        msp.add_line(p1, p2, dxfattribs={"layer": layer})
    for layer, center, radius in circles:
        msp.add_circle(center, radius, dxfattribs={"layer": layer})
    for layer, pos, height, text in texts:
        msp.add_text(text, height=height, dxfattribs={"layer": layer, "insert": pos})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue()


def _build_svg_shop_drawing(
    *,
    width: float,
    height: float,
    title: str,
    rects: list[tuple[float, float, float, float, str, str]],
    polygons: list[tuple[list[tuple[float, float]], str, str]],
    circles: list[tuple[float, float, float, str]],
    lines: list[tuple[float, float, float, float, str]],
    labels: list[tuple[float, float, str]],
) -> str:
    """Render clean 2D engineering shop drawing SVG."""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.1f}" width="{width:.0f}" height="{height:.0f}">',
        f'<rect x="0" y="0" width="{width:.1f}" height="{height:.1f}" fill="#0f172a"/>',
        f'<text x="16" y="24" fill="#f8fafc" font-family="monospace" font-size="13">{title}</text>',
    ]
    for x, y, w, h, stroke, fill in rects:
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" stroke="{stroke}" fill="{fill}" stroke-width="1.5"/>')
    for pts, stroke, fill in polygons:
        p_str = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        parts.append(f'<polygon points="{p_str}" stroke="{stroke}" fill="{fill}" stroke-width="1.5"/>')
    for x1, y1, x2, y2, stroke in lines:
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="1.2"/>')
    for cx, cy, r, fill in circles:
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="#e2e8f0" stroke-width="1"/>')
    for lx, ly, txt in labels:
        parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" fill="#94a3b8" font-family="monospace" font-size="10">{txt}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


class BracingGussetInput(StrictModel):
    pu_brace_kn: float = Field(default=320.0, gt=0.0)
    angle_deg: float = Field(default=45.0, ge=20.0, le=70.0)
    gusset_thickness_mm: float = Field(default=16.0, ge=8.0, le=50.0)
    fy_plate_mpa: float = Field(default=250.0, gt=0.0)
    fu_plate_mpa: float = Field(default=410.0, gt=0.0)
    bolt_dia_mm: float = Field(default=20.0, gt=0.0)
    bolt_fub_mpa: float = Field(default=800.0, gt=0.0)
    n_bolts_rows: int = Field(default=3, ge=2, le=10)
    n_bolts_cols: int = Field(default=2, ge=1, le=4)
    pitch_mm: float = Field(default=65.0, gt=0.0)
    gauge_mm: float = Field(default=70.0, gt=0.0)
    edge_mm: float = Field(default=40.0, gt=0.0)
    weld_leg_mm: float = Field(default=8.0, ge=4.0, le=20.0)
    input_source: InputSourceLiteral = "USER"


def detail_bracing_gusset(
    spec: BracingGussetInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> TeklaConnectionShopPayload:
    """Detail bracing gusset plate (Whitmore width, bolt group, weld, SVG & AC1015 DXF)."""
    n_bolts = spec.n_bolts_rows * spec.n_bolts_cols
    lw = (spec.n_bolts_rows - 1) * spec.pitch_mm
    g_span = (spec.n_bolts_cols - 1) * spec.gauge_mm
    whitmore_b = g_span + 2.0 * lw * math.tan(math.radians(30.0))

    # Bolt single shear (AISC / IS800 conservative capacity)
    ab = 0.78 * 0.25 * math.pi * (spec.bolt_dia_mm**2)
    v_bolt_kn = (0.50 * spec.bolt_fub_mpa * ab / 1.25) / 1000.0
    bolt_group_cap_kn = n_bolts * v_bolt_kn

    # Gusset Whitmore yielding (phi = 0.90)
    whitmore_cap_kn = (0.90 * spec.fy_plate_mpa * whitmore_b * spec.gusset_thickness_mm) / 1000.0
    # Interface weld length
    l_weld = max(whitmore_b, lw + 2.0 * spec.edge_mm)
    weld_cap_kn = (0.707 * spec.weld_leg_mm * 2.0 * l_weld * (0.40 * spec.fu_plate_mpa)) / 1000.0

    cap_min = min(bolt_group_cap_kn, whitmore_cap_kn, weld_cap_kn)
    ur = spec.pu_brace_kn / max(cap_min, 1e-6)
    passed = ur <= 1.0

    plate_w = max(320.0, whitmore_b + 60.0)
    plate_h = max(300.0, lw + 180.0)

    # Generate 2D SVG
    bolt_circles_svg = []
    bolt_circles_dxf = []
    for r in range(spec.n_bolts_rows):
        for c in range(spec.n_bolts_cols):
            bx = 220.0 + c * 28.0 + r * 22.0
            by = 230.0 - r * 22.0 - c * 10.0
            bolt_circles_svg.append((bx, by, 4.5, "#ef4444"))
            bolt_circles_dxf.append(("BOLTS", (c * spec.gauge_mm + 60.0, r * spec.pitch_mm + 60.0), 0.5 * spec.bolt_dia_mm))

    svg = _build_svg_shop_drawing(
        width=520.0,
        height=360.0,
        title=f"BRACING GUSSET ({n_bolts}x M{spec.bolt_dia_mm:.0f}, t={spec.gusset_thickness_mm:.0f}mm, Whitmore={whitmore_b:.0f}mm)",
        rects=[(40.0, 50.0, 40.0, 270.0, "#38bdf8", "#1e293b"), (40.0, 270.0, 420.0, 40.0, "#38bdf8", "#1e293b")],
        polygons=[([(80.0, 270.0), (310.0, 270.0), (310.0, 150.0), (170.0, 90.0), (80.0, 90.0)], "#22d3ee", "rgba(34,211,238,0.18)")],
        circles=bolt_circles_svg,
        lines=[(80.0, 270.0, 80.0, 90.0, "#4ade80"), (80.0, 270.0, 310.0, 270.0, "#4ade80")],
        labels=[
            (320.0, 90.0, f"Pu={spec.pu_brace_kn:.1f} kN | UR={ur:.3f}"),
            (320.0, 110.0, f"Whitmore Cap={whitmore_cap_kn:.1f} kN"),
            (320.0, 130.0, f"Bolt Group Cap={bolt_group_cap_kn:.1f} kN"),
        ],
    )

    dxf_lines = [
        ("PLATES", (0.0, 0.0), (plate_w, 0.0)),
        ("PLATES", (plate_w, 0.0), (plate_w, plate_h * 0.5)),
        ("PLATES", (plate_w, plate_h * 0.5), (plate_w * 0.4, plate_h)),
        ("PLATES", (plate_w * 0.4, plate_h), (0.0, plate_h)),
        ("PLATES", (0.0, plate_h), (0.0, 0.0)),
        ("WELDS", (0.0, 0.0), (0.0, plate_h)),
        ("WELDS", (0.0, 0.0), (plate_w, 0.0)),
    ]
    dxf_texts = [("TEXT", (20.0, plate_h + 25.0), 18.0, f"GUSSET PL {plate_w:.0f}x{plate_h:.0f}x{spec.gusset_thickness_mm:.0f}mm")]
    dxf_str = _build_ac1015_dxf_from_primitives(dxf_lines, bolt_circles_dxf, dxf_texts)

    entries = [
        _make_entry(
            check_id="tekla_bracing_gusset",
            title="Bracing Gusset Plate (Whitmore, Bolt Group & Weld)",
            inputs=[
                AuditInputItem(name="Pu_brace", value=spec.pu_brace_kn, unit="kN", source=spec.input_source),
                AuditInputItem(name="whitmore_b", value=whitmore_b, unit="mm", source="USER"),
                AuditInputItem(name="n_bolts", value=n_bolts, unit="count", source=spec.input_source),
            ],
            formula="Bw = g + 2*Lw*tan(30 deg); Pu <= min(Bolt_cap, Whitmore_cap, Weld_cap)",
            substitution=f"Pu={spec.pu_brace_kn:.1f} kN <= Cap={cap_min:.1f} kN (UR={ur:.3f})",
            si_units="[kN, mm, MPa]",
            code_standard="AISC 360 / IS 800",
            code_edition="2022 / 2007",
            code_clause="Ch. J4 / Cl. 10",
            demand_value=spec.pu_brace_kn,
            capacity_value=cap_min,
            utilization_ratio=ur,
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return TeklaConnectionShopPayload(
        connection_type="bracing_gusset",
        title="Tekla-Grade Bracing Gusset Plate Detail",
        utilization_ratio=ur,
        passed=passed,
        governing_check="bolt_group" if cap_min == bolt_group_cap_kn else ("whitmore_yield" if cap_min == whitmore_cap_kn else "interface_weld"),
        summary_metrics={
            "whitmore_width_mm": whitmore_b,
            "bolt_group_cap_kn": bolt_group_cap_kn,
            "whitmore_cap_kn": whitmore_cap_kn,
            "weld_cap_kn": weld_cap_kn,
        },
        svg=svg,
        dxf_ac1015=dxf_str,
        audit_entries=entries,
    )


class BoltedSpliceInput(StrictModel):
    mu_knm: float = Field(default=240.0, ge=0.0)
    vu_kn: float = Field(default=160.0, ge=0.0)
    beam_d_mm: float = Field(default=450.0, gt=150.0)
    beam_bf_mm: float = Field(default=190.0, gt=80.0)
    flange_plate_thk_mm: float = Field(default=16.0, ge=8.0)
    web_plate_thk_mm: float = Field(default=10.0, ge=6.0)
    fy_plate_mpa: float = Field(default=250.0, gt=0.0)
    bolt_dia_mm: float = Field(default=20.0, gt=0.0)
    bolt_fub_mpa: float = Field(default=800.0, gt=0.0)
    n_flange_bolts_per_side: int = Field(default=6, ge=4, le=20)
    n_web_bolts_per_side: int = Field(default=4, ge=2, le=12)
    input_source: InputSourceLiteral = "USER"


def detail_bolted_splice(
    spec: BoltedSpliceInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> TeklaConnectionShopPayload:
    """Detail bolted flange & web moment splice with 2D SVG & AC1015 DXF."""
    ff_kn = (spec.mu_knm * 1e3) / max(spec.beam_d_mm - spec.flange_plate_thk_mm, 50.0)
    ab = 0.78 * 0.25 * math.pi * (spec.bolt_dia_mm**2)
    v_bolt_single_kn = (0.50 * spec.bolt_fub_mpa * ab / 1.25) / 1000.0
    flange_bolt_cap_kn = spec.n_flange_bolts_per_side * v_bolt_single_kn
    flange_plate_cap_kn = (0.90 * spec.fy_plate_mpa * spec.beam_bf_mm * spec.flange_plate_thk_mm) / 1000.0
    flange_ur = ff_kn / max(min(flange_bolt_cap_kn, flange_plate_cap_kn), 1e-6)

    # Double-sided web splice (2 shear planes)
    web_bolt_cap_kn = spec.n_web_bolts_per_side * 2.0 * v_bolt_single_kn
    web_ur = spec.vu_kn / max(web_bolt_cap_kn, 1e-6)

    ur = max(flange_ur, web_ur)
    passed = ur <= 1.0

    bolt_svg = []
    bolt_dxf = []
    for side_x in (170.0, 290.0):
        for r in range(spec.n_web_bolts_per_side):
            by = 125.0 + r * 28.0
            bolt_svg.append((side_x + 20.0, by, 4.0, "#ef4444"))
            bolt_dxf.append(("BOLTS", (side_x, by), 0.5 * spec.bolt_dia_mm))
        for bx_off in (15.0, 45.0, 75.0):
            bolt_svg.append((side_x + bx_off, 78.0, 4.0, "#f59e0b"))
            bolt_svg.append((side_x + bx_off, 262.0, 4.0, "#f59e0b"))
            bolt_dxf.append(("BOLTS", (side_x + bx_off, 78.0), 0.5 * spec.bolt_dia_mm))
            bolt_dxf.append(("BOLTS", (side_x + bx_off, 262.0), 0.5 * spec.bolt_dia_mm))

    svg = _build_svg_shop_drawing(
        width=520.0,
        height=340.0,
        title=f"BOLTED MOMENT SPLICE (d={spec.beam_d_mm:.0f}mm, Flg PL={spec.flange_plate_thk_mm:.0f}mm)",
        rects=[
            (30.0, 80.0, 225.0, 180.0, "#38bdf8", "#1e293b"),
            (265.0, 80.0, 225.0, 180.0, "#38bdf8", "#1e293b"),
            (150.0, 68.0, 220.0, 16.0, "#22d3ee", "rgba(34,211,238,0.22)"),
            (150.0, 256.0, 220.0, 16.0, "#22d3ee", "rgba(34,211,238,0.22)"),
            (165.0, 108.0, 190.0, 124.0, "#a855f7", "rgba(168,85,247,0.20)"),
        ],
        polygons=[],
        circles=bolt_svg,
        lines=[(260.0, 50.0, 260.0, 290.0, "#64748b")],
        labels=[
            (30.0, 315.0, f"Ff={ff_kn:.1f} kN | Flg UR={flange_ur:.3f} | Web UR={web_ur:.3f}"),
        ],
    )
    dxf_lines = [
        ("OUTLINE", (0.0, 0.0), (245.0, 0.0)),
        ("OUTLINE", (255.0, 0.0), (500.0, 0.0)),
        ("OUTLINE", (0.0, spec.beam_d_mm), (245.0, spec.beam_d_mm)),
        ("OUTLINE", (255.0, spec.beam_d_mm), (500.0, spec.beam_d_mm)),
        ("PLATES", (120.0, -spec.flange_plate_thk_mm), (380.0, -spec.flange_plate_thk_mm)),
        ("PLATES", (120.0, spec.beam_d_mm + spec.flange_plate_thk_mm), (380.0, spec.beam_d_mm + spec.flange_plate_thk_mm)),
    ]
    dxf_str = _build_ac1015_dxf_from_primitives(
        dxf_lines,
        bolt_dxf,
        [("TEXT", (10.0, spec.beam_d_mm + 40.0), 16.0, f"SPLICE M={spec.mu_knm:.0f}kNm V={spec.vu_kn:.0f}kN")],
    )

    entries = [
        _make_entry(
            check_id="tekla_bolted_splice",
            title="Bolted Flange & Web Moment Splice",
            inputs=[
                AuditInputItem(name="Mu", value=spec.mu_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="Vu", value=spec.vu_kn, unit="kN", source=spec.input_source),
            ],
            formula="Ff = Mu / (d - tfp); UR = max(Ff/Cap_flg, Vu/Cap_web)",
            substitution=f"Ff={ff_kn:.1f} kN, Flange UR={flange_ur:.3f}, Web UR={web_ur:.3f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard="AISC 360 / IS 800",
            code_edition="2022 / 2007",
            code_clause="Ch. J3 / Cl. 10.3",
            demand_value=ur,
            capacity_value=1.0,
            utilization_ratio=ur,
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return TeklaConnectionShopPayload(
        connection_type="bolted_splice",
        title="Tekla-Grade Bolted Flange & Web Splice Detail",
        utilization_ratio=ur,
        passed=passed,
        governing_check="flange_splice" if flange_ur >= web_ur else "web_splice",
        summary_metrics={
            "flange_force_kn": ff_kn,
            "flange_bolt_cap_kn": flange_bolt_cap_kn,
            "web_bolt_cap_kn": web_bolt_cap_kn,
            "flange_ur": flange_ur,
            "web_ur": web_ur,
        },
        svg=svg,
        dxf_ac1015=dxf_str,
        audit_entries=entries,
    )


class HaunchedKneeInput(StrictModel):
    mu_knm: float = Field(default=380.0, gt=0.0)
    vu_kn: float = Field(default=190.0, ge=0.0)
    beam_d_mm: float = Field(default=450.0, gt=150.0)
    haunch_depth_mm: float = Field(default=350.0, gt=50.0)
    haunch_length_mm: float = Field(default=1200.0, gt=200.0)
    end_plate_thk_mm: float = Field(default=24.0, ge=12.0)
    fy_plate_mpa: float = Field(default=250.0, gt=0.0)
    bolt_dia_mm: float = Field(default=24.0, gt=0.0)
    bolt_fub_mpa: float = Field(default=800.0, gt=0.0)
    n_tension_bolts: int = Field(default=6, ge=4, le=16)
    col_tw_mm: float = Field(default=11.0, gt=4.0)
    col_d_mm: float = Field(default=450.0, gt=150.0)
    input_source: InputSourceLiteral = "USER"


def detail_haunched_knee(
    spec: HaunchedKneeInput,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> TeklaConnectionShopPayload:
    """Detail haunched moment knee connection with end-plate bolts, column web panel & SVG/DXF."""
    d_total = spec.beam_d_mm + spec.haunch_depth_mm
    lever_arm = 0.90 * d_total
    t_demand_kn = (spec.mu_knm * 1e3) / lever_arm

    anb = 0.78 * 0.25 * math.pi * (spec.bolt_dia_mm**2)
    t_bolt_cap_kn = (0.75 * 0.90 * spec.bolt_fub_mpa * anb / 1.25) / 1000.0
    bolt_tension_cap = spec.n_tension_bolts * t_bolt_cap_kn
    bolt_ur = t_demand_kn / max(bolt_tension_cap, 1e-6)

    # Column web panel zone shear (0.60 * fy * dc * tw)
    v_pz_demand = t_demand_kn
    v_pz_cap = (0.60 * spec.fy_plate_mpa * spec.col_d_mm * spec.col_tw_mm) / 1000.0
    pz_ur = v_pz_demand / max(v_pz_cap, 1e-6)

    ur = max(bolt_ur, pz_ur)
    passed = ur <= 1.0

    bolt_svg = [(132.0, 95.0 + i * 24.0, 4.5, "#ef4444") for i in range(spec.n_tension_bolts // 2)]
    bolt_dxf = [("BOLTS", (25.0, 80.0 + i * 70.0), 0.5 * spec.bolt_dia_mm) for i in range(spec.n_tension_bolts // 2)]

    svg = _build_svg_shop_drawing(
        width=520.0,
        height=360.0,
        title=f"HAUNCHED MOMENT KNEE (d_tot={d_total:.0f}mm, Lh={spec.haunch_length_mm:.0f}mm)",
        rects=[
            (40.0, 50.0, 80.0, 280.0, "#38bdf8", "#1e293b"),
            (120.0, 60.0, 16.0, 220.0, "#22d3ee", "rgba(34,211,238,0.22)"),
            (136.0, 75.0, 320.0, 100.0, "#38bdf8", "#1e293b"),
        ],
        polygons=[([(136.0, 175.0), (136.0, 265.0), (350.0, 175.0)], "#f59e0b", "rgba(245,158,11,0.20)")],
        circles=bolt_svg,
        lines=[(40.0, 175.0, 120.0, 175.0, "#4ade80"), (40.0, 265.0, 120.0, 265.0, "#4ade80")],
        labels=[
            (220.0, 295.0, f"T_dem={t_demand_kn:.1f} kN | Bolt UR={bolt_ur:.3f}"),
            (220.0, 315.0, f"Panel Zone UR={pz_ur:.3f} ({'Doubler Req' if pz_ur > 1.0 else 'OK'})"),
        ],
    )
    dxf_lines = [
        ("OUTLINE", (0.0, 0.0), (0.0, d_total + 200.0)),
        ("OUTLINE", (spec.col_d_mm, 0.0), (spec.col_d_mm, d_total + 200.0)),
        ("PLATES", (spec.col_d_mm, 50.0), (spec.col_d_mm + spec.end_plate_thk_mm, d_total + 100.0)),
        ("OUTLINE", (spec.col_d_mm + spec.end_plate_thk_mm, d_total + 60.0), (spec.col_d_mm + spec.haunch_length_mm, d_total + 60.0)),
        ("PLATES", (spec.col_d_mm + spec.end_plate_thk_mm, 60.0), (spec.col_d_mm + spec.haunch_length_mm, spec.beam_d_mm + 60.0)),
    ]
    dxf_str = _build_ac1015_dxf_from_primitives(
        dxf_lines,
        bolt_dxf,
        [("TEXT", (10.0, d_total + 140.0), 18.0, f"HAUNCHED KNEE d_tot={d_total:.0f}mm")],
    )

    entries = [
        _make_entry(
            check_id="tekla_haunched_knee",
            title="Haunched Moment Knee Connection & Panel Zone",
            inputs=[
                AuditInputItem(name="Mu", value=spec.mu_knm, unit="kNm", source=spec.input_source),
                AuditInputItem(name="d_total", value=d_total, unit="mm", source=spec.input_source),
            ],
            formula="T_dem = Mu / (0.9 * d_total); V_pz <= 0.60 * fy * dc * tw",
            substitution=f"T_dem={t_demand_kn:.1f} kN, Bolt UR={bolt_ur:.3f}, Panel Zone UR={pz_ur:.3f}",
            si_units="[kN, kNm, mm, MPa]",
            code_standard="AISC 360 / IS 800",
            code_edition="2022 / 2007",
            code_clause="Ch. J10 / Cl. 10.4",
            demand_value=ur,
            capacity_value=1.0,
            utilization_ratio=ur,
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return TeklaConnectionShopPayload(
        connection_type="haunched_knee",
        title="Tekla-Grade Haunched Moment Knee Detail",
        utilization_ratio=ur,
        passed=passed,
        governing_check="end_plate_bolts" if bolt_ur >= pz_ur else "column_panel_zone",
        summary_metrics={
            "total_knee_depth_mm": d_total,
            "tension_demand_kn": t_demand_kn,
            "bolt_tension_cap_kn": bolt_tension_cap,
            "panel_zone_cap_kn": v_pz_cap,
            "bolt_ur": bolt_ur,
            "panel_zone_ur": pz_ur,
        },
        svg=svg,
        dxf_ac1015=dxf_str,
        audit_entries=entries,
    )
