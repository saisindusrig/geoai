"""Multi-Code Auditable Structural Design Engine (IS / US ACI-AISC-ASCE / Eurocode).

Couples directly with `structural_solver.py` (3D 12-DOF direct stiffness matrix solver)
to evaluate real ULS & SLS load combinations with explicit code clauses, formulas,
numerical substitutions, provenance tags, geotechnical/scour checks, and a per-component
utilization map for the 3D viewport heatmap.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.engineering_constants import (
    CONCRETE_GRADES_IS456,
    GAMMA_WATER_KN_M3,
    IS1893_SEISMIC_ZONE_FACTOR,
    ISO_METRIC_BOLTS,
    PCC_UNIT_WEIGHT_KN_M3,
    REBAR_GRADES_MPA,
    STEEL_E_MPA,
    STRUCTURAL_STEEL_GRADES_MPA,
    iso_bolt_geometry,
)
from app.services.design.bbs_and_clash import check_internal_rebar_clearances, generate_bar_bending_schedule
from app.services.design.steel_fabrication import (
    check_steel_connections_and_load_path,
    generate_steel_fabrication_schedule,
    has_structural_steel,
)
from app.services.design.structural_solver import solve_compiled_structure

SEISMIC_ZONE_Z = dict(IS1893_SEISMIC_ZONE_FACTOR)
CONCRETE_FCK = {k: v.fck_mpa for k, v in CONCRETE_GRADES_IS456.items() if v.fck_mpa >= 25.0}
STEEL_FY = {
    **{k: v["fy"] for k, v in STRUCTURAL_STEEL_GRADES_MPA.items()},
    "E300": 300.0,
    "A36": 250.0,
}
REBAR_FY = {
    "Fe415": REBAR_GRADES_MPA["Fe415"]["fy"],
    "Fe500": REBAR_GRADES_MPA["Fe500"]["fy"],
    "Fe500D": REBAR_GRADES_MPA["Fe500D"]["fy"],
    "Fe550D": REBAR_GRADES_MPA["Fe550D"]["fy"],
    "Gr60": 414.0,
}


class DesignBasisConfig(BaseModel):
    design_code: Literal["IS", "US", "EUROCODE"] = "IS"
    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500D"
    steel_grade: str = "E350"
    seismic_zone: Literal["II", "III", "IV", "V"] = "III"
    basic_wind_speed_ms: float = Field(default=44.0, ge=25.0, le=70.0)
    soil_sbc_kpa: float = Field(default=220.0, ge=50.0, le=1200.0)
    soil_sbc_provenance: Literal["ASSUMED", "MEASURED_GEOTECH"] = "ASSUMED"
    soil_type: Literal["soft_clay", "medium_sand", "dense_sand", "weathered_rock", "hard_rock"] = "medium_sand"
    spt_n_value: int = Field(default=28, ge=2, le=100)
    water_table_depth_m: float = Field(default=4.5, ge=0.0, le=50.0)
    pile_diameter_m: float = Field(default=0.80, ge=0.30, le=2.50)
    live_load_kpa: float = Field(default=4.0, ge=0.5, le=40.0)
    river_discharge_m3s_per_m: float = Field(default=6.0, ge=1.0, le=120.0)
    silt_factor: float = Field(default=1.0, ge=0.4, le=2.5)


def _status(util: float, warn: float = 0.85) -> str:
    if util <= warn:
        return "PASS"
    if util <= 1.0:
        return "WARNING"
    return "FAIL"


def _code_refs(code: str) -> dict[str, str]:
    c = code.upper()
    if c == "US":
        return {
            "suite": "ACI 318-19 / AISC 360-22 / ASCE 7-22 / AASHTO LRFD",
            "steel_col": "AISC 360-22 Ch. E3 & H1-1a",
            "steel_beam": "AISC 360-22 Ch. F2 & G2",
            "steel_conn": "AISC 360-22 Ch. J3 & DG-1",
            "rcc_col": "ACI 318-19 Cl. 22.4.2",
            "rcc_beam": "ACI 318-19 Cl. 22.2 & 22.5",
            "drift": "ASCE 7-22 Table 12.12-1 (0.020h)",
            "defl": "ASCE 7 / AASHTO LRFD (L/360 bldg, L/800 bridge)",
            "fdn": "ACI 318-19 Ch. 13 & ASCE 7-22",
            "pile": "FHWA GEC-10 / AASHTO LRFD Cl. 10.8.3",
            "moving": "AASHTO LRFD Cl. 3.6.1.2 (HL-93 Truck + Lane, IM=1.33)",
            "wind_up": "ASCE 7-22 Ch. 27 & Ch. 30 (Roof Uplift C&C)",
            "scour": "FHWA HEC-18 / Lacey Scour Check",
        }
    if c == "EUROCODE":
        return {
            "suite": "EN 1992-1-1 / EN 1993-1-1 / EN 1997-1 / EN 1998-1",
            "steel_col": "EN 1993-1-1 Cl. 6.3.1 & 6.3.3",
            "steel_beam": "EN 1993-1-1 Cl. 6.2.5 & 6.2.6",
            "steel_conn": "EN 1993-1-8 Cl. 3.6 & 6.2.5",
            "rcc_col": "EN 1992-1-1 Cl. 6.1",
            "rcc_beam": "EN 1992-1-1 Cl. 6.1 & 6.2",
            "drift": "EN 1998-1 Cl. 4.4.3.2 (0.005h)",
            "defl": "EN 1992 / EN 1993 (L/300 bldg, L/600 bridge)",
            "fdn": "EN 1997-1 Cl. 6.5 (Geotechnical)",
            "pile": "EN 1997-1 Cl. 7.6.2 (Bored Pile Resistance)",
            "moving": "EN 1991-2 Cl. 4.3.2 (Load Model 1 TS + UDL)",
            "wind_up": "EN 1991-1-4 Cl. 7.2.5 (Duo-Pitch Roof Suction)",
            "scour": "EN 1991-1-6 / Lacey Scour Check",
        }
    return {
        "suite": "IS 456:2000 / IS 800:2007 / IS 1893:2016 / IS 875 / IRC:6 & IRC:112",
        "steel_col": "IS 800:2007 Cl. 7.1.2 & Cl. 9.3.1",
        "steel_beam": "IS 800:2007 Cl. 8.2.1 & Cl. 8.4",
        "steel_conn": "IS 800:2007 Cl. 7.4 & Cl. 10.4.3",
        "rcc_col": "IS 456:2000 Cl. 39.3 & Cl. 39.6",
        "rcc_beam": "IS 456:2000 Cl. 38.1 & Cl. 40.4 (IRC:112 Cl. 8.2)",
        "drift": "IS 1893:2016 Cl. 7.11.1.1 (0.004h)",
        "defl": "IS 456 Cl. 23.2 / IS 800 Table 6 / IRC:112 (L/300–L/800)",
        "fdn": "IS 456 Cl. 34 / IS 6403 / IS 1904",
        "pile": "IS 2911 (Part 1/Sec 2):2010 Annex B (Bored Cast-in-Situ Piles)",
        "moving": "IRC:6:2017 Cl. 204 & Cl. 208 (Class 70R Moving Vehicle Train)",
        "wind_up": "IS 875 (Part 3):2015 Cl. 7.3.3 (Roof Wind Uplift Cpe - Cpi)",
        "scour": "IRC:78 Cl. 703.2.2.1 (Lacey's Scour Depth)",
    }


def _moving_load_span_envelope(
    span_m: float,
    deck_w_m: float,
    span_count: int,
    design_code: str,
) -> dict[str, Any]:
    """Step code-prescribed multi-axle vehicle trains across the span influence line (0.25 m step)."""
    L = max(6.0, float(span_m))
    code = design_code.upper()
    if code == "US":
        vehicle_name = "AASHTO HL-93 Truck (325 kN) + 9.3 kN/m Lane"
        axles_kn = [35.0, 145.0, 145.0]
        offsets_m = [0.0, 4.30, 8.60]
        impact_factor = 1.33
        lane_udl_kn_m = 9.3
        gamma_dl, gamma_ll = 1.25, 1.75
    elif code == "EUROCODE":
        vehicle_name = "EN 1991-2 LM1 Tandem (600 kN) + UDL1"
        axles_kn = [300.0, 300.0]
        offsets_m = [0.0, 1.20]
        impact_factor = 1.00  # Dynamic amplification is built into LM1 characteristic values
        lane_udl_kn_m = 27.0  # 3.0 m notional lane * 9.0 kN/m2
        gamma_dl, gamma_ll = 1.35, 1.35
    else:
        vehicle_name = "IRC Class 70R Wheeled (7-Axle, 1000 kN)"
        axles_kn = [80.0, 120.0, 120.0, 170.0, 170.0, 170.0, 170.0]
        offsets_m = [0.0, 3.96, 5.48, 7.61, 9.13, 12.18, 13.55]
        impact_factor = round(min(1.25, max(1.088, 1.0 + 4.5 / (6.0 + L))), 3)
        lane_udl_kn_m = 0.0
        gamma_dl, gamma_ll = 1.35, 1.50

    train_len = offsets_m[-1]
    step = 0.25
    n_steps = int(math.ceil((L + train_len) / step)) + 1
    max_m_ss = 0.0
    max_v_ss = 0.0
    # Evaluate bending moment at critical stations s in [0.35L .. 0.65L] for every lead-axle position
    eval_pts = [L * f for f in (0.40, 0.45, 0.50, 0.55, 0.60)]
    for si in range(n_steps):
        x_lead = -train_len + si * step
        v_left = 0.0
        v_right = 0.0
        for p_kn, off in zip(axles_kn, offsets_m):
            xa = x_lead + off
            if 0.0 <= xa <= L:
                v_left += p_kn * (L - xa) / L
                v_right += p_kn * xa / L
        max_v_ss = max(max_v_ss, v_left, v_right)
        for s_pt in eval_pts:
            m_here = 0.0
            for p_kn, off in zip(axles_kn, offsets_m):
                xa = x_lead + off
                if 0.0 <= xa <= L:
                    if xa <= s_pt:
                        m_here += p_kn * xa * (L - s_pt) / L
                    else:
                        m_here += p_kn * (L - xa) * s_pt / L
            if m_here > max_m_ss:
                max_m_ss = m_here

    cont_factor = 0.84 if span_count >= 2 else 1.00
    lanes_half_deck = max(1.0, min(2.0, (deck_w_m * 0.5) / 3.75)) * 0.85  # Courbon transverse distribution
    m_lane_ss = 0.125 * lane_udl_kn_m * (L ** 2)
    v_lane_ss = 0.5 * lane_udl_kn_m * L

    m_ll_half = cont_factor * lanes_half_deck * (max_m_ss * impact_factor + m_lane_ss)
    v_ll_half = lanes_half_deck * (max_v_ss * impact_factor + v_lane_ss)

    # Half-deck permanent dead load (240mm RC slab + 75mm asphalt + crash barrier + girder self-weight)
    w_dl_half = (deck_w_m * 0.5) * (0.24 * 25.0 + 0.075 * 23.0 + 1.45) + 3.8
    dl_m_coeff = 0.095 if span_count >= 2 else 0.125
    m_dl_half = dl_m_coeff * w_dl_half * (L ** 2)
    v_dl_half = (0.58 if span_count >= 2 else 0.50) * w_dl_half * L

    m_uls = round(gamma_dl * m_dl_half + gamma_ll * m_ll_half, 1)
    v_uls = round(gamma_dl * v_dl_half + gamma_ll * v_ll_half, 1)
    return {
        "vehicleName": vehicle_name,
        "impactFactor": impact_factor,
        "rawAxleMomentKnm": round(max_m_ss, 1),
        "liveMomentHalfDeckKnm": round(m_ll_half, 1),
        "deadMomentHalfDeckKnm": round(m_dl_half, 1),
        "ulsEnvelopeMomentKnm": m_uls,
        "ulsEnvelopeShearKn": v_uls,
        "comboLabel": f"{gamma_dl:.2f}DL + {gamma_ll:.2f}(LL_veh * IM)",
    }


def _evaluate_geotech_piles(
    items: list[dict[str, Any]],
    *,
    cfg: DesignBasisConfig,
    is_bridge: bool,
    p_serv_kn: float,
) -> dict[str, Any]:
    """Compute SPT-N & soil-strata driven bored pile capacity (skin + end bearing) and elastic settlement."""
    # Detect compiled pile geometry when present
    pile_lengths: list[float] = []
    pile_radii: list[float] = []
    pile_count_total = 0
    cap_count = 0
    for it in items:
        lyr = str(it.get("layer") or it.get("category") or "").lower()
        if lyr == "pile_caps" or lyr == "footings":
            cap_count += 1
        elif lyr == "piles":
            pile_count_total += 1
            geom = it.get("geometry") or it
            if geom.get("start") and geom.get("end"):
                s0, s1 = geom["start"], geom["end"]
                plen = math.sqrt(sum((float(s1[k]) - float(s0[k])) ** 2 for k in range(3)))
                if plen > 1.0:
                    pile_lengths.append(plen)
                if geom.get("radius_m"):
                    pile_radii.append(float(geom["radius_m"]))
            elif geom.get("size"):
                sz = geom["size"]
                pile_lengths.append(float(sz[2]))
                pile_radii.append(float(sz[0]) * 0.5)

    D_p = round(sum(pile_radii) / len(pile_radii) * 2.0, 2) if pile_radii else cfg.pile_diameter_m
    D_p = max(0.40, min(2.20, D_p))
    L_p = round(sum(pile_lengths) / len(pile_lengths), 2) if pile_lengths else (14.0 if is_bridge else 10.0)
    n_piles_group = (
        max(2, round(pile_count_total / max(1, cap_count)))
        if (pile_count_total > 0 and cap_count > 0)
        else (6 if is_bridge else 4)
    )

    N_val = cfg.spt_n_value
    wt_m = cfg.water_table_depth_m
    k_wt = 0.75 if wt_m < 2.5 else (0.88 if wt_m < 6.0 else 1.00)
    st = cfg.soil_type

    if st == "soft_clay":
        cu = max(20.0, 5.5 * N_val)
        qs_kpa = round(0.68 * cu, 1)
        qp_kpa = round(9.0 * cu, 1)
        Es_kpa = 650.0 * cu
        strata_desc = f"Soft-to-Firm Cohesive Clay (c_u={cu:.0f} kPa, SPT N={N_val})"
    elif st == "dense_sand":
        qs_kpa = round(min(130.0, 2.4 * max(25, N_val) * k_wt), 1)
        qp_kpa = round(min(11000.0, 380.0 * max(25, N_val) * k_wt), 1)
        Es_kpa = 1600.0 * max(25, N_val)
        strata_desc = f"Dense Granular Sand / Gravel (SPT N={N_val}, WT={wt_m:.1f}m)"
    elif st == "weathered_rock":
        qs_kpa = 165.0
        qp_kpa = 4800.0
        Es_kpa = 180000.0
        strata_desc = f"Weathered Rock Socket (RQD ~45%, SPT N={N_val})"
    elif st == "hard_rock":
        qs_kpa = 320.0
        qp_kpa = 9600.0
        Es_kpa = 450000.0
        strata_desc = "Sound Hard Rock Socket (RQD >75%)"
    else:
        # medium_sand
        qs_kpa = round(min(105.0, 2.0 * N_val * k_wt), 1)
        qp_kpa = round(min(8500.0, 310.0 * N_val * k_wt), 1)
        Es_kpa = 1250.0 * N_val
        strata_desc = f"Medium-Dense Alluvial Sand (SPT N={N_val}, WT={wt_m:.1f}m)"

    A_shaft = math.pi * D_p * L_p
    A_tip = math.pi * (D_p ** 2) * 0.25
    Q_skin_kn = round(qs_kpa * A_shaft, 1)
    Q_tip_kn = round(qp_kpa * A_tip, 1)
    Q_ult_single = round(Q_skin_kn + Q_tip_kn, 1)
    fs_pile = 2.5
    Q_allow_single = round(Q_ult_single / fs_pile, 1)
    group_eff = 0.88 if n_piles_group >= 4 else 0.94
    Q_allow_group = round(n_piles_group * group_eff * Q_allow_single, 1)

    # Elastic pile settlement (axial shortening + Poulos tip-soil elastic displacement)
    P_per_pile = max(10.0, p_serv_kn / max(1, n_piles_group))
    Ec_kpa = 29_500_000.0
    s_elastic_shaft_mm = (P_per_pile * L_p * 0.60) / (A_tip * Ec_kpa) * 1000.0
    s_soil_mm = (P_per_pile / (D_p * max(5000.0, Es_kpa))) * 0.75 * 1000.0
    settlement_mm = round(s_elastic_shaft_mm + s_soil_mm, 2)
    allow_settlement_mm = 38.0 if is_bridge else 25.0

    cap_util = round(p_serv_kn / max(1.0, Q_allow_group), 3)
    set_util = round(settlement_mm / allow_settlement_mm, 3)
    gov_util = max(cap_util, set_util)

    return {
        "soilType": st,
        "strataDescription": strata_desc,
        "sptN": N_val,
        "waterTableDepthM": wt_m,
        "pileDiameterM": D_p,
        "pileLengthM": L_p,
        "pilesPerGroup": n_piles_group,
        "unitSkinFrictionKpa": qs_kpa,
        "unitEndBearingKpa": qp_kpa,
        "singlePileSkinKn": Q_skin_kn,
        "singlePileTipKn": Q_tip_kn,
        "singlePileAllowableKn": Q_allow_single,
        "groupAllowableKn": Q_allow_group,
        "serviceDemandKn": round(p_serv_kn, 1),
        "estimatedSettlementMm": settlement_mm,
        "allowableSettlementMm": allow_settlement_mm,
        "capacityUtilization": cap_util,
        "settlementUtilization": set_util,
        "governingUtilization": gov_util,
    }


def _find_steel_member_dims(items: list[dict[str, Any]], prefixes: tuple[str, ...], fallback_d: float, fallback_bf: float) -> tuple[float, float, float, float, str]:
    for it in items:
        name = str(it.get("name") or "")
        meta = it.get("metadata") or {}
        if name.startswith(prefixes) and meta.get("steel_profile") == "I_SECTION":
            d = float(meta.get("depth_m") or fallback_d)
            bf = float(meta.get("flange_w_m") or fallback_bf)
            tw = float(meta.get("web_thk_m") or max(0.012, d * 0.045))
            tf = float(meta.get("flange_thk_m") or max(0.018, d * 0.075))
            return d, bf, tw, tf, str(meta.get("section_label") or "ISMB")
    return fallback_d, fallback_bf, max(0.012, fallback_d * 0.045), max(0.018, fallback_d * 0.075), "ISMB"


def run_engineering_code_audit(
    items: list[dict[str, Any]],
    *,
    archetype: str,
    dims: dict[str, Any],
    config: DesignBasisConfig | None = None,
) -> dict[str, Any]:
    """Run full coupled 3D solver + multi-code auditable checks + BBS/Steel/Clash audits + component utilization map."""
    cfg = config or DesignBasisConfig()
    refs = _code_refs(cfg.design_code)
    fck = CONCRETE_FCK.get(cfg.concrete_grade, 35.0)
    fy_steel = STEEL_FY.get(cfg.steel_grade, 350.0)
    fy_rebar = REBAR_FY.get(cfg.rebar_grade, 500.0)
    zone_z = SEISMIC_ZONE_Z.get(cfg.seismic_zone, 0.16)
    # IS 875 Part 3 basic design wind pressure p_z = 0.6 * V_z^2 (in Pa -> kPa)
    wind_p_kpa = round(0.6 * (cfg.basic_wind_speed_ms ** 2) / 1000.0, 2)

    is_bridge = archetype.startswith("bridge_") or archetype in ("flyover_viaduct",)
    is_steel_primary = archetype in ("building_steel_frame", "industrial_truss_shed", "bridge_truss", "bridge_i_girder")
    is_shed = archetype == "industrial_truss_shed"
    is_retaining = archetype in ("retaining_wall", "dam")

    # 1. Run coupled 3D 12-DOF direct stiffness matrix solver (for frame/bridge structures)
    solver_res = None
    if not is_retaining:
        solver_res = solve_compiled_structure(
            items,
            archetype=archetype,
            dims=dims,
            concrete_fck_mpa=fck,
            steel_fy_mpa=fy_steel,
            live_load_kpa=cfg.live_load_kpa,
            seismic_zone_factor=zone_z,
            wind_pressure_kpa=wind_p_kpa,
            design_code=cfg.design_code,
        )

    checks: list[dict[str, Any]] = []
    role_utils: dict[str, dict[str, Any]] = {}

    if is_retaining:
        wall_h = float(dims.get("height_m") or 8.0)
        base_w = max(wall_h * 0.72, float(dims.get("width_m") or wall_h * 0.75))
        ka_gamma = GAMMA_WATER_KN_M3 if archetype == "dam" else 6.0
        h_ed = round(0.5 * ka_gamma * (wall_h ** 2), 1)
        w_conc = round(0.58 * base_w * wall_h * PCC_UNIT_WEIGHT_KN_M3, 1)
        mu = 0.58
        h_rd = round(w_conc * mu, 1)
        fs_slide = round(h_rd / max(1.0, h_ed), 2)
        slide_util = round(1.5 / max(0.01, fs_slide), 3)
        m_ot = round(h_ed * (wall_h / 3.0), 1)
        m_res = round(w_conc * (base_w * 0.62), 1)
        fs_ot = round(m_res / max(1.0, m_ot), 2)
        ot_util = round(2.0 / max(0.01, fs_ot), 3)
        ecc = max(0.0, base_w * 0.5 - (m_res - m_ot) / max(1.0, w_conc))
        q_max = round((w_conc / max(1.0, base_w)) * (1.0 + 6.0 * ecc / max(0.5, base_w)), 1)
        bear_util = round(q_max / cfg.soil_sbc_kpa, 3)

        checks.extend([
            {
                "id": "base_sliding",
                "check": "Base Sliding Stability (FS >= 1.5)",
                "codeClause": refs["fdn"],
                "governingCombo": "1.0DL + 1.0H_earth/hydro",
                "formula": "FS_slide = (mu * W) / H_ed >= 1.50",
                "substitution": f"({mu} * {w_conc} kN) / {h_ed} kN = {fs_slide} (req >= 1.50)",
                "demand": f"{h_ed} kN",
                "capacity": f"{h_rd} kN (FS={fs_slide})",
                "utilization": slide_util,
                "status": _status(slide_util, 0.90),
                "provenance": "CODE_COMPUTED",
            },
            {
                "id": "overturning",
                "check": "Overturning Stability (FS >= 2.0)",
                "codeClause": refs["fdn"],
                "governingCombo": "1.0DL + 1.0H_earth/hydro",
                "formula": "FS_ot = M_res / M_ot >= 2.00",
                "substitution": f"{m_res} / {m_ot} = {fs_ot} (req >= 2.00)",
                "demand": f"{m_ot} kN·m",
                "capacity": f"{m_res} kN·m (FS={fs_ot})",
                "utilization": ot_util,
                "status": _status(ot_util, 0.90),
                "provenance": "CODE_COMPUTED",
            },
            {
                "id": "toe_bearing",
                "check": "Toe Bearing Pressure & Middle-Third Eccentricity",
                "codeClause": refs["fdn"],
                "governingCombo": "SLS Service",
                "formula": "q_max = (W/B)*(1 + 6e/B) <= SBC",
                "substitution": f"e={ecc:.2f} m (B/6={base_w/6:.2f} m), q_max={q_max} kPa vs SBC={cfg.soil_sbc_kpa} kPa",
                "demand": f"{q_max} kPa",
                "capacity": f"{cfg.soil_sbc_kpa} kPa",
                "utilization": bear_util,
                "status": _status(bear_util, 0.90),
                "provenance": cfg.soil_sbc_provenance,
            },
        ])
        role_utils["wall"] = {"utilization": max(slide_util, ot_util), "status": _status(max(slide_util, ot_util), 0.90), "codeClause": refs["fdn"]}
        role_utils["foundation"] = {"utilization": bear_util, "status": _status(bear_util, 0.90), "codeClause": refs["fdn"]}
    else:
        assert solver_res is not None
        env = solver_res["envelope"]
        drift = solver_res["driftSummary"]
        gamma_m0 = 1.10 if cfg.design_code == "IS" else (1.00 if cfg.design_code == "EUROCODE" else 1.0 / 0.90)

        # ---- A. PRIMARY VERTICAL MEMBERS (Steel Columns vs RCC Columns / Bridge Piers) ----
        if is_steel_primary and not is_bridge:
            col_d, col_bf, col_tw, col_tf, col_lbl = _find_steel_member_dims(items, ("portal_col_", "col_f"), 0.45, 0.30)
            col_h = float(dims.get("floor_height_m") or (8.0 if is_shed else 3.8))
            hw = max(0.02, col_d - 2.0 * col_tf)
            A_m2 = 2.0 * col_bf * col_tf + hw * col_tw
            Iy = (col_bf * col_d**3 - (col_bf - col_tw) * hw**3) / 12.0
            Iz = (2.0 * col_tf * col_bf**3 + hw * col_tw**3) / 12.0
            r_min = math.sqrt(min(Iy, Iz) / max(1e-6, A_m2))
            kl_r = (0.85 * col_h) / max(0.01, r_min)
            # Perry-Robertson buckling curve (IS 800 Table 9c / AISC E3)
            f_cc = (math.pi ** 2 * STEEL_E_MPA) / max(1.0, kl_r ** 2)  # MPa
            lam = math.sqrt(fy_steel / max(1.0, f_cc))
            phi = 0.5 * (1.0 + 0.34 * max(0.0, lam - 0.2) + lam ** 2)
            chi = min(1.0, 1.0 / (phi + math.sqrt(max(1e-6, phi ** 2 - lam ** 2))))
            f_cd = chi * fy_steel / gamma_m0  # MPa
            P_d_kn = round(A_m2 * f_cd * 1000.0, 1)
            Zp_m3 = col_bf * col_tf * (col_d - col_tf) + 0.25 * col_tw * (hw ** 2)
            M_d_knm = round(Zp_m3 * (fy_steel / gamma_m0) * 1000.0, 1)
            col_util = round(env["maxColAxialKn"] / max(1.0, P_d_kn) + env["maxColMomentKnm"] / max(1.0, M_d_knm), 3)
            checks.append({
                "id": "steel_col_buckling",
                "check": f"Steel Column Buckling & P-M Interaction ({col_lbl})",
                "codeClause": refs["steel_col"],
                "governingCombo": env["governingColCombo"],
                "formula": "P_d = A_e * chi * f_y / gamma_m0;  N_Ed/P_d + M_Ed/M_d <= 1.0",
                "substitution": f"A={A_m2*1e4:.1f} cm², KL/r={kl_r:.1f}, lambda={lam:.2f}, chi={chi:.2f}, f_cd={f_cd:.1f} MPa -> P_d={P_d_kn} kN, M_d={M_d_knm} kN·m",
                "demand": f"N={env['maxColAxialKn']} kN, M={env['maxColMomentKnm']} kN·m",
                "capacity": f"P_d={P_d_kn} kN, M_d={M_d_knm} kN·m",
                "utilization": col_util,
                "status": _status(col_util),
                "provenance": "CODE_COMPUTED",
            })
            role_utils["column"] = {
                "utilization": col_util,
                "status": _status(col_util),
                "governingCombo": env["governingColCombo"],
                "N_kn": env["maxColAxialKn"],
                "V_kn": env["maxColShearKn"],
                "M_knm": env["maxColMomentKnm"],
                "codeClause": refs["steel_col"],
            }
        else:
            # RCC Column or Bridge Pier (IS 456 Cl. 39.3 / ACI 318 Cl. 22.4)
            if is_bridge:
                pier_d = 1.45
                Ag_m2 = math.pi * (pier_d * 0.5) ** 2
                label = f"Pier Ø{pier_d:.2f}m"
            else:
                floors = int(dims.get("floors") or 4)
                col_sz = 0.55 if floors >= 8 else (0.48 if floors >= 5 else 0.40)
                Ag_m2 = col_sz * col_sz
                label = f"RCC Column {int(col_sz*1000)}×{int(col_sz*1000)}mm"
            p_steel = 0.02  # 2% longitudinal reinforcement ratio
            Ac_m2 = Ag_m2 * (1.0 - p_steel)
            Asc_m2 = Ag_m2 * p_steel
            # IS 456 Cl. 39.3: Pu = 0.4 fck Ac + 0.67 fy Asc (in kN)
            P_u_kn = round((0.40 * fck * Ac_m2 + 0.67 * fy_rebar * Asc_m2) * 1000.0, 1)
            M_u_cap = round(0.14 * fck * (Ag_m2 ** 1.5) * 1000.0, 1)
            # Bearing-supported bridge piers carry horizontal seismic/wind shear * H + bearing eccentricity (not monolithic girder gravity thrust)
            pier_h = float(dims.get("clearance_m") or 6.5)
            eq_base_shear = float((solver_res.get("seismicEquilibriumProof") or {}).get("totalBaseShearReactionKn") or 0.0)
            n_sup = max(2, int(solver_res.get("nodeCount") or 6) // 2)
            v_lat_pier = 1.5 * (eq_base_shear / n_sup)
            m_design_col = (
                round(v_lat_pier * pier_h + env["maxColAxialKn"] * 0.05, 1)
                if is_bridge
                else env["maxColMomentKnm"]
            )
            col_util = round(env["maxColAxialKn"] / max(1.0, P_u_kn) + 0.65 * m_design_col / max(1.0, M_u_cap), 3)
            checks.append({
                "id": "rcc_col_axial",
                "check": f"{label} Axial-Flexural Interaction",
                "codeClause": refs["rcc_col"],
                "governingCombo": env["governingColCombo"],
                "formula": "P_u = 0.40*f_ck*A_c + 0.67*f_y*A_sc;  N_Ed/P_u + 0.65*M_Ed/M_u <= 1.0",
                "substitution": f"f_ck={fck} MPa, f_y={fy_rebar} MPa, A_g={Ag_m2:.3f} m² (2% rebar) -> P_u={P_u_kn} kN",
                "demand": f"N={env['maxColAxialKn']} kN, M={m_design_col} kN·m",
                "capacity": f"P_u={P_u_kn} kN, M_u={M_u_cap} kN·m",
                "utilization": col_util,
                "status": _status(col_util),
                "provenance": "CODE_COMPUTED",
            })
            role_utils["column"] = {
                "utilization": col_util,
                "status": _status(col_util),
                "governingCombo": env["governingColCombo"],
                "N_kn": env["maxColAxialKn"],
                "V_kn": env["maxColShearKn"],
                "M_knm": env["maxColMomentKnm"],
                "codeClause": refs["rcc_col"],
            }

        # ---- B. PRIMARY FLEXURAL MEMBERS (Steel Beams/Plate Girders vs RCC Beams/Box Girders) ----
        if is_steel_primary:
            b_prefix = ("girder_", "truss_bot_chord_") if is_bridge else ("truss_tie_", "beam_x_f")
            b_d, b_bf, b_tw, b_tf, b_lbl = _find_steel_member_dims(items, b_prefix, 1.4 if is_bridge else 0.48, 0.52 if is_bridge else 0.24)
            hw = max(0.05, b_d - 2.0 * b_tf)
            Zp_m3 = b_bf * b_tf * (b_d - b_tf) + 0.25 * b_tw * (hw ** 2)
            # Scale for multi-girder half-deck in bridge solver
            n_g_scale = max(1, int(dims.get("girder_count") or 4) // 2) if is_bridge else 1
            M_d_knm = round(n_g_scale * Zp_m3 * (fy_steel / gamma_m0) * 1000.0, 1)
            V_d_kn = round(n_g_scale * (b_d * b_tw) * (fy_steel / (math.sqrt(3.0) * gamma_m0)) * 1000.0, 1)
            m_util = round(env["maxBeamMomentKnm"] / max(1.0, M_d_knm), 3)
            v_util = round(env["maxBeamShearKn"] / max(1.0, V_d_kn), 3)
            checks.append({
                "id": "steel_beam_flexure",
                "check": f"Steel Flexural Capacity ({b_lbl})",
                "codeClause": refs["steel_beam"],
                "governingCombo": env["governingBeamCombo"],
                "formula": "M_d = Z_p * f_y / gamma_m0",
                "substitution": f"Z_p={Zp_m3*1e6:.0f} cm³, f_y={fy_steel} MPa, gamma_m0={gamma_m0:.2f} -> M_d={M_d_knm} kN·m",
                "demand": f"{env['maxBeamMomentKnm']} kN·m",
                "capacity": f"{M_d_knm} kN·m",
                "utilization": m_util,
                "status": _status(m_util),
                "provenance": "CODE_COMPUTED",
            })
            checks.append({
                "id": "steel_web_shear",
                "check": f"Steel Web Shear Capacity ({b_lbl})",
                "codeClause": refs["steel_beam"],
                "governingCombo": env["governingBeamCombo"],
                "formula": "V_d = (d * t_w) * f_y / (sqrt(3) * gamma_m0)",
                "substitution": f"A_v={b_d*b_tw*1e4:.1f} cm², f_y={fy_steel} MPa -> V_d={V_d_kn} kN",
                "demand": f"{env['maxBeamShearKn']} kN",
                "capacity": f"{V_d_kn} kN",
                "utilization": v_util,
                "status": _status(v_util),
                "provenance": "CODE_COMPUTED",
            })
            role_utils["beam"] = {
                "utilization": max(m_util, v_util),
                "status": _status(max(m_util, v_util)),
                "governingCombo": env["governingBeamCombo"],
                "N_kn": 0.0,
                "V_kn": env["maxBeamShearKn"],
                "M_knm": env["maxBeamMomentKnm"],
                "codeClause": refs["steel_beam"],
            }
        else:
            if is_bridge:
                deck_w = float(dims.get("width_m") or 12.0)
                span_l = float(dims.get("span_length_m") or (float(dims.get("length_m") or 60.0) / max(1, int(dims.get("span_count") or 2))))
                b_eff = deck_w * 0.5 * 0.55
                d_eff = float(dims.get("girder_depth_m") or max(1.4, round(span_l / 20.0, 2))) - 0.12
                lbl = f"PSC/RCC Box Girder (d={d_eff+0.12:.2f}m)"
            else:
                b_eff = 0.32
                d_eff = 0.47
                lbl = "RCC Frame Beam (320×520mm)"
            # IS 456 Cl. 38.1 / Annex G: M_u,lim = 0.138 fck b d^2 (doubly reinforced/PSC allows ~1.6x)
            mult = 1.85 if is_bridge else 1.25
            M_u_knm = round(mult * 0.138 * fck * b_eff * (d_eff ** 2) * 1000.0, 1)
            tau_c_max = min(4.0, 0.62 * math.sqrt(fck))
            V_u_kn = round(0.55 * tau_c_max * b_eff * d_eff * 1000.0, 1)
            m_util = round(env["maxBeamMomentKnm"] / max(1.0, M_u_knm), 3)
            v_util = round(env["maxBeamShearKn"] / max(1.0, V_u_kn), 3)
            checks.append({
                "id": "rcc_beam_flexure",
                "check": f"{lbl} Flexural Capacity",
                "codeClause": refs["rcc_beam"],
                "governingCombo": env["governingBeamCombo"],
                "formula": "M_u = k * 0.138 * f_ck * b * d²",
                "substitution": f"f_ck={fck} MPa, b={b_eff:.2f} m, d={d_eff:.2f} m -> M_u={M_u_knm} kN·m",
                "demand": f"{env['maxBeamMomentKnm']} kN·m",
                "capacity": f"{M_u_knm} kN·m",
                "utilization": m_util,
                "status": _status(m_util),
                "provenance": "CODE_COMPUTED",
            })
            checks.append({
                "id": "rcc_beam_shear",
                "check": f"{lbl} Shear Capacity",
                "codeClause": refs["rcc_beam"],
                "governingCombo": env["governingBeamCombo"],
                "formula": "V_u = 0.55 * tau_c,max * b * d",
                "substitution": f"tau_c,max={tau_c_max:.2f} MPa, b={b_eff:.2f} m, d={d_eff:.2f} m -> V_u={V_u_kn} kN",
                "demand": f"{env['maxBeamShearKn']} kN",
                "capacity": f"{V_u_kn} kN",
                "utilization": v_util,
                "status": _status(v_util),
                "provenance": "CODE_COMPUTED",
            })
            role_utils["beam"] = {
                "utilization": max(m_util, v_util),
                "status": _status(max(m_util, v_util)),
                "governingCombo": env["governingBeamCombo"],
                "N_kn": 0.0,
                "V_kn": env["maxBeamShearKn"],
                "M_knm": env["maxBeamMomentKnm"],
                "codeClause": refs["rcc_beam"],
            }

        # ---- C. STEEL BASEPLATE BEARING & HSFG BOLT CONNECTION CHECKS ----
        if is_steel_primary and not is_bridge:
            plate_area_m2 = 0.78 * 0.78
            bear_stress_mpa = env["maxSupportFzKn"] / (plate_area_m2 * 1000.0)
            allow_bear_mpa = round(0.45 * fck, 2)  # IS 456 Cl. 34.4 / IS 800 Cl. 7.4
            bp_util = round(bear_stress_mpa / max(0.5, allow_bear_mpa), 3)
            # 6 x M20 Gr.10.9 HSFG bolt group shear capacity (~115 kN/bolt)
            v_bolt_cap = round(6 * 115.0, 1)
            bolt_util = round(env["maxBeamShearKn"] / v_bolt_cap, 3)
            checks.append({
                "id": "steel_baseplate_bearing",
                "check": "Column Baseplate Concrete Bearing & Uplift",
                "codeClause": refs["steel_conn"],
                "governingCombo": env["governingFoundationCombo"],
                "formula": "sigma_b = N_u / (B * N) <= 0.45 * f_ck",
                "substitution": f"{env['maxSupportFzKn']} kN / 0.608 m² = {bear_stress_mpa:.2f} MPa vs 0.45*{fck}={allow_bear_mpa} MPa (min Fz={env['minSupportFzKn']} kN)",
                "demand": f"{bear_stress_mpa:.2f} MPa",
                "capacity": f"{allow_bear_mpa} MPa",
                "utilization": bp_util,
                "status": _status(bp_util),
                "provenance": "CODE_COMPUTED",
            })
            checks.append({
                "id": "hsfg_bolt_group",
                "check": "HSFG Gr.10.9 Moment End-Plate Bolt Shear",
                "codeClause": refs["steel_conn"],
                "governingCombo": env["governingBeamCombo"],
                "formula": "V_Ed <= n_bolts * V_dsb (6 x M20 Gr.10.9)",
                "substitution": f"{env['maxBeamShearKn']} kN vs 6 * 115.0 kN = {v_bolt_cap} kN",
                "demand": f"{env['maxBeamShearKn']} kN",
                "capacity": f"{v_bolt_cap} kN",
                "utilization": bolt_util,
                "status": _status(bolt_util),
                "provenance": "CODE_COMPUTED",
            })
            role_utils["connection"] = {
                "utilization": max(bp_util, bolt_util),
                "status": _status(max(bp_util, bolt_util)),
                "governingCombo": env["governingFoundationCombo"],
                "N_kn": env["maxSupportFzKn"],
                "V_kn": env["maxBeamShearKn"],
                "M_knm": env["maxSupportMomentKnm"],
                "codeClause": refs["steel_conn"],
            }

        # ---- D. SEISMIC INTER-STORY DRIFT & SLS DEFLECTION ----
        drift_util = round(drift["maxInterStoryDriftRatio"] / max(1e-5, drift["allowableDriftRatio"]), 3)
        checks.append({
            "id": "seismic_drift",
            "check": "Lateral Inter-Story / Pier Drift Ratio (3D Solver)",
            "codeClause": refs["drift"],
            "governingCombo": drift["governingCombo"],
            "formula": "Delta / h <= allowable_drift",
            "substitution": f"max_lat={drift['maxLateralDispMm']} mm, drift={drift['maxInterStoryDriftRatio']:.5f} vs limit={drift['allowableDriftRatio']:.4f}",
            "demand": f"{drift['maxInterStoryDriftRatio']:.5f} ({drift['maxLateralDispMm']} mm)",
            "capacity": f"{drift['allowableDriftRatio']:.4f}",
            "utilization": drift_util,
            "status": _status(drift_util, 0.90),
            "provenance": "CODE_COMPUTED",
        })

        span_ref = (
            float(dims.get("span_length_m") or (float(dims.get("length_m") or 60.0) / max(1, int(dims.get("span_count") or 2))))
            if is_bridge
            else float(dims.get("depth_m") or 18.0) / max(1, int(dims.get("bay_count_y") or (1 if is_shed else 3)))
        )
        allow_defl_mm = round((span_ref * 1000.0) / (800.0 if is_bridge else 360.0), 1)
        defl_mm = solver_res["slsMaxVerticalDispMm"]
        defl_util = round(defl_mm / max(1.0, allow_defl_mm), 3)
        checks.append({
            "id": "sls_deflection",
            "check": "Serviceability Vertical Deflection (SLS)",
            "codeClause": refs["defl"],
            "governingCombo": "1.0(DL + LL) (SLS)",
            "formula": "delta_SLS <= L / 800 (bridge) or L / 360 (building)",
            "substitution": f"delta_SLS={defl_mm} mm vs limit={allow_defl_mm} mm (L={span_ref:.1f} m)",
            "demand": f"{defl_mm} mm",
            "capacity": f"{allow_defl_mm} mm",
            "utilization": defl_util,
            "status": _status(defl_util, 0.90),
            "provenance": "CODE_COMPUTED",
        })

        # ---- E. GEOTECHNICAL BEARING & RIVER BRIDGE LACEY SCOUR DEPTH ----
        deck_w_f = float(dims.get("width_m") or 12.0)
        fdn_B = 5.2 if is_bridge else 2.8
        fdn_L = max(5.5, deck_w_f * 0.85) if is_bridge else 2.8
        fdn_A = fdn_B * fdn_L
        # Unfactored service reaction ~ Fz / 1.45
        P_serv = env["maxSupportFzKn"] / 1.45
        M_serv = env["maxSupportMomentKnm"] / 1.45
        ecc = M_serv / max(1.0, P_serv)
        q_max = round((P_serv / fdn_A) * (1.0 + min(1.5, 6.0 * ecc / fdn_B)), 1)
        fdn_util = round(q_max / cfg.soil_sbc_kpa, 3)
        checks.append({
            "id": "foundation_bearing",
            "check": "Foundation Bearing Pressure with Moment Eccentricity",
            "codeClause": refs["fdn"],
            "governingCombo": "SLS Service (Unfactored)",
            "formula": "q_max = (P/A) * (1 + 6e/B) <= SBC",
            "substitution": f"P={P_serv:.1f} kN, M={M_serv:.1f} kN·m, e={ecc:.2f} m, A={fdn_A:.1f} m² -> q_max={q_max} kPa vs SBC={cfg.soil_sbc_kpa} kPa",
            "demand": f"{q_max} kPa",
            "capacity": f"{cfg.soil_sbc_kpa} kPa",
            "utilization": fdn_util,
            "status": _status(fdn_util, 0.90),
            "provenance": cfg.soil_sbc_provenance,
        })
        role_utils["foundation"] = {
            "utilization": fdn_util,
            "status": _status(fdn_util, 0.90),
            "governingCombo": "SLS Service",
            "N_kn": round(P_serv, 1),
            "V_kn": env["maxSupportShearKn"],
            "M_knm": round(M_serv, 1),
            "codeClause": refs["fdn"],
        }

        if is_bridge:
            # IRC:78 Cl. 703.2.2.1 Lacey's mean scour depth d_sm = 1.34 * (q^2 / f)^(1/3); max pier scour = 2.0 * d_sm
            d_sm = 1.34 * ((cfg.river_discharge_m3s_per_m ** 2) / cfg.silt_factor) ** (1.0 / 3.0)
            max_scour_m = round(2.0 * d_sm, 2)
            fdn_depth_m = float(dims.get("foundation_depth_m") or 14.0)
            req_embed_m = round(max_scour_m * 1.33, 2)
            scour_util = round(req_embed_m / max(1.0, fdn_depth_m), 3)
            checks.append({
                "id": "bridge_scour_depth",
                "check": "River Pier Scour Depth & Grip Length (Lacey's Formula)",
                "codeClause": refs["scour"],
                "governingCombo": "Design Flood (100-yr HFL)",
                "formula": "d_sm = 1.34*(q²/f)^(1/3);  D_req = 1.33 * (2.0 * d_sm) <= D_pile",
                "substitution": f"q={cfg.river_discharge_m3s_per_m} m³/s/m, f={cfg.silt_factor} -> d_sm={d_sm:.2f} m, D_req={req_embed_m} m vs D_pile={fdn_depth_m} m",
                "demand": f"{req_embed_m} m required embedment",
                "capacity": f"{fdn_depth_m} m pile/well depth",
                "utilization": scour_util,
                "status": _status(scour_util, 0.90),
                "provenance": "ASSUMED",
            })

            # ---- F. BRIDGE MOVING-LOAD VEHICLE INFLUENCE-LINE ENVELOPE ----
            span_count_br = max(1, int(dims.get("span_count") or 3))
            span_l_br = float(
                dims.get("span_length_m")
                or (float(dims.get("length_m") or 90.0) / span_count_br)
            )
            mv_env = _moving_load_span_envelope(span_l_br, deck_w_f, span_count_br, cfg.design_code)
            # Compare against half-deck girder flexural capacity computed in Section B (composite steel girder gains 1.28x composite action)
            base_girder_cap = M_d_knm if is_steel_primary else M_u_knm
            comp_girder_cap = round(base_girder_cap * (1.28 if is_steel_primary else 1.15), 1)
            mv_util = round(mv_env["ulsEnvelopeMomentKnm"] / max(1.0, comp_girder_cap), 3)
            checks.append({
                "id": "moving_load_envelope",
                "check": f"Moving-Load Vehicle Influence Envelope ({mv_env['vehicleName']})",
                "codeClause": refs["moving"],
                "governingCombo": mv_env["comboLabel"],
                "formula": "M_u,env = gamma_DL*M_DL + gamma_LL*(M_axle,max * IM + M_lane) <= M_Rd,comp",
                "substitution": (
                    f"L={span_l_br:.1f}m, M_axle={mv_env['rawAxleMomentKnm']} kN·m, IM={mv_env['impactFactor']} "
                    f"-> M_LL={mv_env['liveMomentHalfDeckKnm']} kN·m, M_DL={mv_env['deadMomentHalfDeckKnm']} kN·m "
                    f"-> M_u={mv_env['ulsEnvelopeMomentKnm']} kN·m vs M_Rd={comp_girder_cap} kN·m"
                ),
                "demand": f"{mv_env['ulsEnvelopeMomentKnm']} kN·m (V={mv_env['ulsEnvelopeShearKn']} kN)",
                "capacity": f"{comp_girder_cap} kN·m",
                "utilization": mv_util,
                "status": _status(mv_util),
                "provenance": "CODE_COMPUTED",
            })
            if "beam" in role_utils and mv_util > role_utils["beam"]["utilization"]:
                role_utils["beam"]["utilization"] = mv_util
                role_utils["beam"]["status"] = _status(mv_util)

        # ---- G. ROOF WIND UPLIFT SUCTION CHECK (INDUSTRIAL TRUSS SHEDS & STEEL ROOFS) ----
        if is_shed or archetype == "building_steel_frame":
            # Net wind uplift suction C_pe = -0.80, C_pi = +0.50 -> |C_p,net| = 1.30
            cp_net = 1.30 if is_shed else 1.10
            g_roof_kpa = 0.35 if is_shed else 3.40
            gamma_w = 1.50
            net_uplift_kpa = round(max(0.05, gamma_w * cp_net * wind_p_kpa - 0.90 * g_roof_kpa), 2)
            bay_x = float(dims.get("width_m") or 24.0) / max(1, int(dims.get("bay_count_x") or 3))
            purlin_sp = 1.50 if is_shed else 2.40
            w_up_kn_m = round(net_uplift_kpa * purlin_sp, 2)
            m_up_knm = round(0.10 * w_up_kn_m * (bay_x ** 2), 2)
            m_purlin_cap = round((24.5 if is_shed else 68.0) * (fy_steel / 350.0), 2)
            up_util = round(m_up_knm / max(0.5, m_purlin_cap), 3)
            checks.append({
                "id": "wind_uplift_roof",
                "check": "Roof Wind Uplift Suction & Purlin Hold-Down Check",
                "codeClause": refs["wind_up"],
                "governingCombo": "0.90DL - 1.50WL_uplift",
                "formula": "p_net = 1.50*(|C_pe| + C_pi)*p_z - 0.90*g_roof;  M_up = 0.10*w_up*L_bay² <= M_d,purlin",
                "substitution": (
                    f"p_z={wind_p_kpa} kPa, C_p,net={cp_net:.2f}, g_roof={g_roof_kpa} kPa -> p_net={net_uplift_kpa} kPa, "
                    f"M_up={m_up_knm} kN·m (L_bay={bay_x:.1f}m) vs M_d={m_purlin_cap} kN·m"
                ),
                "demand": f"{m_up_knm} kN·m ({net_uplift_kpa} kPa net suction)",
                "capacity": f"{m_purlin_cap} kN·m",
                "utilization": up_util,
                "status": _status(up_util),
                "provenance": "CODE_COMPUTED",
            })

        # ---- H. BOREHOLE / SPT-N DRIVEN GEOTECHNICAL PILE CAPACITY & SETTLEMENT ----
        geotech_summary = _evaluate_geotech_piles(
            items,
            cfg=cfg,
            is_bridge=is_bridge,
            p_serv_kn=P_serv,
        )
        checks.append({
            "id": "geotech_pile_settlement",
            "check": f"Bored Pile Group Capacity & Elastic Settlement ({geotech_summary['pilesPerGroup']}×Ø{geotech_summary['pileDiameterM']:.2f}m)",
            "codeClause": refs["pile"],
            "governingCombo": "SLS Geotechnical Service",
            "formula": "Q_all = n*eta*(q_s*A_s + q_p*A_p)/2.5 >= P_serv;  s_el <= s_allow",
            "substitution": (
                f"{geotech_summary['strataDescription']}, L={geotech_summary['pileLengthM']}m -> "
                f"Q_skin={geotech_summary['singlePileSkinKn']} kN, Q_tip={geotech_summary['singlePileTipKn']} kN, "
                f"Q_group={geotech_summary['groupAllowableKn']} kN vs P={geotech_summary['serviceDemandKn']} kN; "
                f"s_el={geotech_summary['estimatedSettlementMm']} mm <= {geotech_summary['allowableSettlementMm']} mm"
            ),
            "demand": f"P={geotech_summary['serviceDemandKn']} kN, s={geotech_summary['estimatedSettlementMm']} mm",
            "capacity": f"Q_all={geotech_summary['groupAllowableKn']} kN, s_lim={geotech_summary['allowableSettlementMm']} mm",
            "utilization": geotech_summary["governingUtilization"],
            "status": _status(geotech_summary["governingUtilization"], 0.90),
            "provenance": cfg.soil_sbc_provenance,
        })
        if "foundation" in role_utils and geotech_summary["governingUtilization"] > role_utils["foundation"]["utilization"]:
            role_utils["foundation"]["utilization"] = geotech_summary["governingUtilization"]
            role_utils["foundation"]["status"] = _status(geotech_summary["governingUtilization"], 0.90)

    if is_retaining:
        geotech_summary = _evaluate_geotech_piles(
            items,
            cfg=cfg,
            is_bridge=False,
            p_serv_kn=w_conc,
        )

    # 2. Build Per-Component Utilization Map for the 3D Viewport Heatmap (index by both name and EditableModelComponent id)
    comp_utils: dict[str, dict[str, Any]] = {}
    for it in items:
        cname = str(it.get("name") or "")
        cid = str(it.get("id") or "")
        layer = str(it.get("layer") or it.get("category") or "").lower()
        if not cname and not cid:
            continue
        assigned: dict[str, Any] | None = None
        if layer in ("columns", "piers", "pier_caps") or (layer == "steel" and (cname.startswith("col_") or cname.startswith("portal_col_"))):
            assigned = role_utils.get("column")
        elif layer in ("beams", "girders", "trusses", "diaphragms", "steel", "bracing"):
            assigned = role_utils.get("beam")
        elif layer in ("base_plates", "gusset_plates", "bolts_fasteners", "shear_studs", "bearings", "stiffeners", "grout_pad", "expansion_joints"):
            assigned = role_utils.get("connection") or role_utils.get("beam") or role_utils.get("column")
        elif layer in ("footings", "pile_caps", "piles", "raft", "abutments", "wingwalls", "plinth_beams"):
            assigned = role_utils.get("foundation")
        elif layer in ("walls", "shear_core"):
            assigned = role_utils.get("wall")
        if assigned is not None:
            if cname:
                comp_utils[cname] = assigned
            if cid:
                comp_utils[cid] = assigned

    # 3. Run 3D Detailing & Fabrication Audits (BBS, Rebar/PT Clash, Steel Fabrication, Zero-Gap Audit)
    rebar_audit = check_internal_rebar_clearances(items)
    bbs = generate_bar_bending_schedule(items)
    has_steel = has_structural_steel(items)
    steel_fab = generate_steel_fabrication_schedule(items, steel_grade=cfg.steel_grade) if has_steel else None
    steel_audit = check_steel_connections_and_load_path(items) if has_steel else None

    connection_design_summary: dict[str, Any] | None = None
    if has_steel and solver_res is not None:
        env_c = solver_res["envelope"]
        n_girders_c = max(1, int(dims.get("girder_count") or 4)) if is_bridge else 1
        girder_dist = 1.15 / n_girders_c if (is_bridge and n_girders_c > 1) else 1.0
        v_member_kn = env_c["maxBeamShearKn"] * girder_dist
        m_member_knm = env_c["maxBeamMomentKnm"] * girder_dist

        bolt_dia_mm = 24 if is_bridge else 20
        n_bolts_conn = 16 if is_bridge else 6
        bolt_pitch_mm = ISO_METRIC_BOLTS[f"M{bolt_dia_mm}"].pitch_mm
        a_bolt_mm2 = iso_bolt_geometry(float(bolt_dia_mm), bolt_pitch_mm)["tensile_stress_area_mm2"]
        v_dsb_kn = round((1000.0 / (math.sqrt(3.0) * 1.25)) * (a_bolt_mm2 * 1e-3), 1)
        t_db_kn = round((0.90 * 1000.0 / 1.25) * (a_bolt_mm2 * 1e-3), 1)
        v_per_bolt = round(v_member_kn / max(1, n_bolts_conn * (2 if is_bridge else 1)), 1)
        lever_z_m = 1.35 if is_bridge else 0.36
        t_per_bolt = round((m_member_knm * 0.22) / max(0.2, lever_z_m * max(2, n_bolts_conn // 2)), 1)
        # Combined shear + tension-prying interaction (IS 800 Cl. 10.4.6 / AISC J3.7): (Vsb/Vdsb)^2 + (Tb/Tdb)^2 <= 1.0
        bolt_interaction = round((v_per_bolt / max(1.0, v_dsb_kn)) ** 2 + (t_per_bolt / max(1.0, t_db_kn)) ** 2, 3)

        weld_size_mm = 8 if is_bridge else 6
        throat_mm = round(0.70 * weld_size_mm, 2)
        weld_len_mm = 1800.0 if is_bridge else 680.0
        fu_weld = 490.0 if fy_steel >= 340.0 else 410.0
        f_wd_mpa = round(fu_weld / (math.sqrt(3.0) * 1.25), 1)
        tau_weld_mpa = round((v_member_kn * 1000.0) / max(100.0, 2.0 * throat_mm * weld_len_mm), 1)
        weld_util = round(tau_weld_mpa / max(1.0, f_wd_mpa), 3)

        grout_bear_mpa = round(env_c["maxSupportFzKn"] / ((1.45 if is_bridge else 0.608) * 1000.0), 2)
        grout_cap_mpa = round(0.45 * fck, 2)
        grout_util = round(grout_bear_mpa / max(1.0, grout_cap_mpa), 3)

        connection_design_summary = {
            "boltSpec": f"{n_bolts_conn}×M{bolt_dia_mm} HSFG Property Class 10.9",
            "boltShearDemandKn": v_per_bolt,
            "boltShearCapacityKn": v_dsb_kn,
            "boltTensionPryingKn": t_per_bolt,
            "boltTensionCapacityKn": t_db_kn,
            "boltCombinedInteraction": bolt_interaction,
            "filletWeldSizeMm": weld_size_mm,
            "filletWeldThroatMm": throat_mm,
            "weldStressMpa": tau_weld_mpa,
            "weldAllowableMpa": f_wd_mpa,
            "weldUtilization": weld_util,
            "groutBearingMpa": grout_bear_mpa,
            "groutAllowableMpa": grout_cap_mpa,
            "groutUtilization": grout_util,
            "status": _status(max(bolt_interaction, weld_util, grout_util)),
        }

    statuses = [c["status"] for c in checks]
    overall = "FAIL" if "FAIL" in statuses else ("WARNING" if "WARNING" in statuses else "PASS")
    max_util = max((c["utilization"] for c in checks), default=0.0)

    return {
        "overallStatus": overall,
        "maxUtilization": round(max_util, 3),
        "designBasis": {
            "designCode": cfg.design_code,
            "codeSuite": refs["suite"],
            "concreteGrade": cfg.concrete_grade,
            "concreteFckMpa": fck,
            "rebarGrade": cfg.rebar_grade,
            "steelGrade": cfg.steel_grade,
            "steelFyMpa": fy_steel,
            "seismicZone": cfg.seismic_zone,
            "seismicZoneFactorZ": zone_z,
            "basicWindSpeedMs": cfg.basic_wind_speed_ms,
            "designWindPressureKpa": wind_p_kpa,
            "soilSbcKpa": cfg.soil_sbc_kpa,
            "soilSbcProvenance": cfg.soil_sbc_provenance,
            "soilType": cfg.soil_type,
            "sptNValue": cfg.spt_n_value,
            "waterTableDepthM": cfg.water_table_depth_m,
            "liveLoadKpa": cfg.live_load_kpa,
        },
        "solverSummary": solver_res,
        "checks": checks,
        "geotechSummary": geotech_summary,
        "connectionDesignSummary": connection_design_summary,
        "rebarClearanceAudit": rebar_audit,
        "barBendingSchedule": bbs,
        "steelFabricationSchedule": steel_fab,
        "steelConnectionAudit": steel_audit,
        "componentUtilizations": comp_utils,
        "disclaimer": (
            "Auditable engineering calculation output generated from 3D direct stiffness analysis and "
            f"{refs['suite']} equations. Site soil SBC and geotechnical parameters marked ASSUMED "
            "must be verified against a project-specific geotechnical report and stamped by a licensed Engineer of Record."
        ),
    }
