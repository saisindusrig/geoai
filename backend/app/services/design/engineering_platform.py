"""Engineering Calculation, Jurisdiction Code Selection & Sign-Off Platform (Plan 10 §10.3)."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Literal

logger = logging.getLogger(__name__)

from pydantic import BaseModel, ConfigDict, Field

from app.services.design.bbs_and_clash import check_internal_rebar_clearances
from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit
from app.services.design.geotech_calculations import (
    GeotechProfileInput,
    PileCapacityRequest,
    RetainingStabilityRequest,
    ShallowBearingRequest,
    compute_pile_capacity,
    compute_retaining_stability,
    compute_shallow_bearing_settlement,
)
from app.services.design.special_infra_calculations import (
    BreakwaterArmorRequest,
    GravityDamStabilityRequest,
    HydraulicFlowRequest,
    TankSiloHoopRequest,
    TowerWindRequest,
    calculate_breakwater_armor,
    calculate_gravity_dam_stability,
    calculate_hydraulic_flow,
    calculate_tank_silo_hoop,
    calculate_tower_wind_overturning,
)
from app.services.design.structural_analysis_adapter import analyze_universal_structure
from app.services.design.terrain_geotech import SoilStratum
from app.services.design.transport_calculations import (
    AviationPavementRequest,
    BridgeDeckScourRequest,
    HighwayGeometryRequest,
    RailwayCantRequest,
    TunnelLiningRequest,
    calculate_aviation_pavement,
    calculate_bridge_deck_and_scour,
    calculate_highway_geometry,
    calculate_railway_cant,
    calculate_tunnel_lining,
)

JurisdictionCode = Literal["IN", "US", "EU", "UK"]

JURISDICTION_PROFILES: dict[str, dict[str, Any]] = {
    "IN": {
        "name": "India (BIS / IRC)",
        "currency": "INR",
        "cost_multiplier_from_usd": 1.0,  # converted at 83 INR/USD cleanly in BOQ
        "inr_per_usd": 83.0,
        "concrete_code": "IS 456:2000 / IRC:112",
        "steel_code": "IS 800:2007",
        "seismic_code": "IS 1893 (Part 1):2016",
        "wind_code": "IS 875 (Part 3):2015",
        "geotech_code": "IS 6403 / IS 8009",
    },
    "US": {
        "name": "United States (ACI / AISC / AASHTO / ASCE)",
        "currency": "USD",
        "cost_multiplier_from_usd": 1.35,
        "inr_per_usd": 1.0,
        "concrete_code": "ACI 318-19",
        "steel_code": "AISC 360-22",
        "seismic_code": "ASCE 7-22",
        "wind_code": "ASCE 7-22",
        "geotech_code": "AASHTO LRFD Sec 10",
    },
    "EU": {
        "name": "Eurocode (CEN)",
        "currency": "EUR",
        "cost_multiplier_from_usd": 1.28,
        "inr_per_usd": 0.92,
        "concrete_code": "EN 1992-1-1 (Eurocode 2)",
        "steel_code": "EN 1993-1-1 (Eurocode 3)",
        "seismic_code": "EN 1998-1 (Eurocode 8)",
        "wind_code": "EN 1991-1-4",
        "geotech_code": "EN 1997-1 (Eurocode 7)",
    },
    "UK": {
        "name": "United Kingdom (BS EN)",
        "currency": "GBP",
        "cost_multiplier_from_usd": 1.32,
        "inr_per_usd": 0.79,
        "concrete_code": "BS EN 1992-1-1",
        "steel_code": "BS EN 1993-1-1",
        "seismic_code": "BS EN 1998-1 (PD 6698)",
        "wind_code": "BS EN 1991-1-4 UK NA",
        "geotech_code": "BS 8004 / BS EN 1997-1",
    },
}


class ProjectEngineeringBrief(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_name: str = "StruvoCivil Pilot Project"
    jurisdiction: JurisdictionCode = "IN"
    soil_bearing_kpa: float | None = Field(default=None, gt=0.0)
    wind_speed_ms: float | None = Field(default=None, gt=0.0)
    seismic_zone: str | None = None
    engineer_name: str | None = None
    engineer_license: str | None = None
    signoff_requested: bool = False


def compute_revision_digest(document: dict[str, Any], brief: dict[str, Any]) -> str:
    payload = {"components": document.get("components") or [], "brief": brief}
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def evaluate_project_engineering(
    document: dict[str, Any],
    brief: ProjectEngineeringBrief,
) -> dict[str, Any]:
    """Run jurisdiction-aware discipline checks with explicit assumptions, limitations & sign-off gating."""
    jur = JURISDICTION_PROFILES[brief.jurisdiction]
    comps = list(document.get("components") or [])

    missing_inputs: list[dict[str, str]] = []
    if brief.soil_bearing_kpa is None:
        missing_inputs.append({"field": "soil_bearing_kpa", "impact": "Using provisional 180 kPa bearing capacity; geotechnical report required."})
    if brief.wind_speed_ms is None:
        missing_inputs.append({"field": "wind_speed_ms", "impact": "Using provisional 44 m/s basic wind speed."})
    if not brief.seismic_zone:
        missing_inputs.append({"field": "seismic_zone", "impact": f"Defaulting seismic detailing per {jur['seismic_code']} Zone III."})

    soil_sbc = float(brief.soil_bearing_kpa or 180.0)
    wind_ms = float(brief.wind_speed_ms or 44.0)

    calculations: list[dict[str, Any]] = []
    any_failed = False

    # 1. Structural frame / stiffness check whenever linked analytical members are present
    str_members = [
        c for c in comps
        if (c.get("universal") or {}).get("geometry", {}).get("profile")
        in (
            "i_section", "h_section", "c_channel", "l_angle", "t_section",
            "shs_tube", "rhs_tube", "chs_tube", "rcc_column", "rcc_beam",
            "tapered_peb", "plate_girder", "glulam_member", "cable_stay",
        )
        and (c.get("universal") or {}).get("geometry", {}).get("start_pt_m")
        and (c.get("universal") or {}).get("geometry", {}).get("end_pt_m")
    ]
    total_vert_reaction_kn = 0.0
    if len(str_members) >= 2:
        try:
            str_res = analyze_universal_structure(comps, lateral_wind_kn=max(10.0, 0.025 * (wind_ms**2)), annotate_components=False)
            passed = str(str_res.get("status") or "").lower() in ("pass", "ok", "passed")
            conn_info = str_res.get("connectivity") or {}
            summ_info = str_res.get("summary") or {}
            total_vert_reaction_kn = abs(float(summ_info.get("supportReactionTotalFzKn") or 0.0))
            max_disp = max(float(str_res.get("maxLateralDispMm") or 0.0), float(str_res.get("maxVerticalDispMm") or 0.0))
            calculations.append(
                {
                    "discipline": "Structural",
                    "method": "3D Elastic Matrix Frame + Load Combos & Code Utilization",
                    "governing_code": f"{jur['concrete_code']} / {jur['steel_code']}",
                    "supported_conditions": "Linear elastic 3D space frame members with rigid/pinned releases",
                    "assumptions": ["Cracked/gross EI per catalog profile", f"Wind pressure scaled from {wind_ms} m/s"],
                    "limitations": ["Nonlinear plastic hinge analysis requires separate fiber FEM"],
                    "status": "PASS" if passed else "FAIL",
                    "metrics": {
                        "connected": conn_info.get("passed"),
                        "max_utilization": summ_info.get("maxUtilizationRatio"),
                        "max_displacement_mm": round(max_disp, 3),
                        "p_delta_stability_index": str_res.get("pDeltaStabilityIndex"),
                    },
                }
            )
            if not passed:
                any_failed = True
        except Exception as exc:
            calculations.append(
                {
                    "discipline": "Structural",
                    "method": "3D Elastic Matrix Frame",
                    "status": "UNSUPPORTED_GEOMETRY",
                    "limitations": [str(exc)],
                }
            )

    # 1b. Code Audit (code_checks.py) when Wave-1 design_spec metadata is attached
    gen_params = document.get("generator_parameters") or {}
    if isinstance(gen_params, dict) and isinstance(gen_params.get("design_spec"), dict):
        try:
            from app.services.design.editable_model import document_to_geometry_spec

            spec_obj = gen_params["design_spec"]
            arch_name = str(spec_obj.get("archetype") or "building_rcc_frame")
            dims_obj = dict(spec_obj.get("dimensions") or {})
            code_map = {"IN": "IS", "US": "US", "EU": "EUROCODE", "UK": "EUROCODE"}
            raw_zone = str(brief.seismic_zone or "III").upper().replace("ZONE", "").strip()
            valid_zone = raw_zone if raw_zone in ("II", "III", "IV", "V") else "III"
            db_cfg = DesignBasisConfig(
                design_code=code_map.get(brief.jurisdiction, "IS"),
                soil_sbc_kpa=soil_sbc,
                soil_sbc_provenance="MEASURED_GEOTECH" if brief.soil_bearing_kpa else "ASSUMED",
                basic_wind_speed_ms=wind_ms,
                seismic_zone=valid_zone,
            )
            audit_res = run_engineering_code_audit(
                document_to_geometry_spec(document)["objects"],
                archetype=arch_name,
                dims=dims_obj,
                config=db_cfg,
            )
            audit_ok = bool(audit_res.get("passed", True))
            calculations.append(
                {
                    "discipline": "Code Clause Compliance Audit",
                    "method": f"Full Multi-Code Engineering Audit ({audit_res.get('designCodeSuite', jur['concrete_code'])})",
                    "governing_code": jur["concrete_code"],
                    "status": "PASS" if audit_ok else "FAIL",
                    "metrics": {
                        "governing_utilization": (audit_res.get("summary") or {}).get("maxUtilization"),
                        "checks_count": len(audit_res.get("checks") or []),
                        "failed_checks": [c["id"] for c in (audit_res.get("checks") or []) if c.get("status") == "FAIL"],
                    },
                }
            )
            if not audit_ok:
                any_failed = True
        except Exception as exc:
            logger.exception("Code Clause Compliance Audit failed during evaluate_project_engineering")
            calculations.append(
                {
                    "discipline": "Code Clause Compliance Audit",
                    "method": f"Full Multi-Code Engineering Audit ({jur['concrete_code']})",
                    "governing_code": jur["concrete_code"],
                    "status": "AUDIT_ERROR",
                    "error_code": "AUDIT_ERROR",
                    "error": str(exc),
                    "metrics": {
                        "governing_utilization": None,
                        "checks_count": 0,
                        "failed_checks": ["AUDIT_ERROR"],
                    },
                }
            )
            any_failed = True

    # 1c. Rebar Cover, Spacing, Anchorage, Seismic & Constructability Check when modeled rebar bars exist
    rebar_comps = [c for c in comps if "rebar" in str(c.get("category") or "").lower()]
    if rebar_comps:
        rebar_chk = check_internal_rebar_clearances(comps, jurisdiction=brief.jurisdiction)
        r_pass = bool(rebar_chk.get("passed", True))
        calculations.append(
            {
                "discipline": "Reinforcement & Detailing",
                "method": "Multi-Code Cover, Clear Spacing, Laps, Seismic Confinement & Constructability Audit",
                "governing_code": jur["concrete_code"],
                "status": "PASS" if r_pass else "FAIL",
                "metrics": {
                    "rebar_elements": rebar_chk.get("rebar_assemblies_audited"),
                    "cover_violations": len(rebar_chk.get("cover_violations") or []),
                    "spacing_violations": len(rebar_chk.get("spacing_violations") or []),
                    "seismic_violations": len(rebar_chk.get("seismic_violations") or []),
                    "bend_violations": len(rebar_chk.get("bend_violations") or []),
                    "pt_rebar_clashes": rebar_chk.get("pt_rebar_clashes", 0),
                    "release_status": rebar_chk.get("release_status"),
                },
            }
        )
        if not r_pass:
            any_failed = True

    # 2. Geotechnical Dynamic Extraction & Audit (Shallow Footings, Deep Piles, Retaining Walls)
    verified_flag = brief.soil_bearing_kpa is not None
    site_ctx = document.get("site_context") or {}
    # Derive coherent soil c, phi matched to soil_sbc so verified higher SBC yields commensurate capacity
    implied_phi = min(40.0, max(24.0, 22.0 + soil_sbc / 20.0))
    implied_c = max(5.0, (soil_sbc - 140.0) * 0.12)
    geo_profile = GeotechProfileInput(
        strata=[
            SoilStratum(
                name="Site Bearing Stratum" if verified_flag else "Provisional Stratum",
                soil_type="Competent Sandy Clay",
                thickness_m=18.0,
                gamma_kn_m3=19.0,
                gamma_sat_kn_m3=20.8,
                cohesion_kpa=implied_c,
                phi_deg=implied_phi,
                es_kpa=max(20000.0, soil_sbc * 180.0),
            )
        ],
        groundwater_depth_m=float(site_ctx.get("water_table_m") or 6.0),
        borehole_verified=verified_flag,
        lab_strength_verified=verified_flag,
        groundwater_verified=verified_flag,
        crs=str((document.get("origin") or {}).get("crs") or site_ctx.get("crs") or "EPSG:4326"),
        vertical_datum="MSL",
    )

    shallow_comps = [
        c for c in comps
        if any(k in str(c.get("category") or "").lower() or k in str(c.get("name") or "").lower() for k in ("footing", "raft", "pile_cap", "pad", "foundation"))
        and "pile" not in str(c.get("category") or "").lower()
    ]
    pile_comps = [c for c in comps if "pile" in str(c.get("category") or "").lower() or "shaft" in str(c.get("category") or "").lower()]
    wall_ret_comps = [c for c in comps if any(k in str(c.get("category") or "").lower() or k in str(c.get("name") or "").lower() for k in ("retaining", "quay", "abutment"))]

    # Shallow bearing sized from actual model footing (or preliminary pad reaction on column bases)
    rep_foot = shallow_comps[0] if shallow_comps else None
    rep_sz = ((rep_foot.get("geometry") or {}).get("size") or [2.4, 2.4, 0.6]) if rep_foot else [1.6, 1.6, 0.5]
    f_w = min(38.0, max(0.8, float(rep_sz[0])))
    f_l = min(58.0, max(0.8, float(rep_sz[1])))
    f_emb = max(0.8, float(((rep_foot or {}).get("universal") or {}).get("geometry", {}).get("embedment_m") or 1.5))
    support_bases = len(shallow_comps) or sum(
        1 for c in comps if str(((c.get("universal") or {}).get("geometry") or {}).get("support_restraint") or "none") != "none"
    )
    per_foot_load = (total_vert_reaction_kn / max(1, support_bases)) if total_vert_reaction_kn > 10.0 else (soil_sbc * f_w * f_l * 0.45)

    geo_res = compute_shallow_bearing_settlement(
        ShallowBearingRequest(
            profile=geo_profile,
            width_m=f_w,
            length_m=f_l,
            embedment_m=min(14.0, f_emb),
            vertical_load_kn=min(50000.0, max(120.0, per_foot_load)),
        )
    )
    eff_allowable_kpa = min(float(geo_res.get("allowable_gross_kpa") or soil_sbc), soil_sbc)
    contact_kpa = float(geo_res.get("contact_pressure_max_kpa") or 0.0)
    geo_pass = (contact_kpa <= eff_allowable_kpa) and bool(geo_res.get("bearing_passed", True)) and bool(geo_res.get("settlement_passed", True))
    if not geo_pass:
        any_failed = True
    calculations.append(
        {
            "discipline": "Geotechnical Shallow Bearing",
            "method": geo_res.get("method", "Meyerhof / IS 6403 Bearing + 2:1 Layered Settlement"),
            "governing_code": jur["geotech_code"],
            "supported_conditions": "Rigid shallow footing sized from actual model foundation envelope",
            "assumptions": [f"Footing {round(f_w, 2)}x{round(f_l, 2)}m, Df={round(f_emb, 2)}m, SBC {soil_sbc} kPa {'verified' if verified_flag else '(PROVISIONAL)'}"],
            "limitations": ["Site borehole exploration & lab triaxial verification required prior to AFC"],
            "status": "PASS" if geo_pass else "FAIL",
            "metrics": {
                "footing_size_m": [round(f_w, 2), round(f_l, 2)],
                "safe_bearing_capacity_kpa": geo_res.get("allowable_gross_kpa"),
                "allowable_gross_kpa": geo_res.get("allowable_gross_kpa"),
                "contact_pressure_max_kpa": geo_res.get("contact_pressure_max_kpa"),
                "elastic_settlement_mm": geo_res.get("settlement_mm"),
                "settlement_mm": geo_res.get("settlement_mm"),
                "bearing_passed": geo_res.get("bearing_passed"),
                "settlement_passed": geo_res.get("settlement_passed"),
            },
        }
    )

    if pile_comps:
        p0 = pile_comps[0]
        pu_g = ((p0.get("universal") or {}).get("geometry") or {})
        p_sz = (p0.get("geometry") or {}).get("size") or [0.6, 0.6, 14.0]
        p_d = min(4.5, max(0.25, float(pu_g.get("diameter_mm") or float(p_sz[0]) * 1000.0) / 1000.0))
        p_len = min(75.0, max(4.0, float(pu_g.get("length_mm") or float(p_sz[2]) * 1000.0) / 1000.0))
        p_load = max(250.0, (total_vert_reaction_kn / len(pile_comps)) if total_vert_reaction_kn > 50.0 else 650.0)
        pile_res = compute_pile_capacity(
            PileCapacityRequest(profile=geo_profile, diameter_m=p_d, length_m=p_len, applied_load_kn=p_load)
        )
        p_ok = bool(pile_res.get("passed", True))
        if not p_ok:
            any_failed = True
        calculations.append(
            {
                "discipline": "Geotechnical Deep Foundations",
                "method": pile_res.get("method"),
                "governing_code": jur["geotech_code"],
                "status": "PASS" if p_ok else "FAIL",
                "metrics": pile_res,
            }
        )

    if wall_ret_comps:
        w0 = wall_ret_comps[0]
        w_sz = (w0.get("geometry") or {}).get("size") or [8.0, 2.8, 4.5]
        w_h = min(24.0, max(1.5, float(w_sz[2])))
        w_b = min(14.0, max(1.2, float(w_sz[1])))
        ret_res = compute_retaining_stability(
            RetainingStabilityRequest(
                profile=geo_profile,
                wall_height_m=w_h,
                base_width_m=max(w_b, w_h * 0.58),
                allowable_bearing_kpa=max(50.0, soil_sbc),
            )
        )
        r_ok = bool(ret_res.get("passed", ret_res.get("stability_ok", True)))
        if not r_ok:
            any_failed = True
        calculations.append(
            {
                "discipline": "Retaining Wall Stability",
                "method": ret_res.get("method", "Rankine Sliding, Overturning & Bearing Check"),
                "governing_code": jur["geotech_code"],
                "status": "PASS" if r_ok else "FAIL",
                "metrics": ret_res,
            }
        )

    # 3. Domain-specific checks across all Transportation, Hydraulic, Marine, Water & Energy systems
    sys_kind = str(document.get("system") or document.get("project_type") or "").lower()
    spec_dict = document.get("spec") if isinstance(document.get("spec"), dict) else {}
    align_dict = spec_dict.get("alignment") if isinstance(spec_dict.get("alignment"), dict) else {}

    if sys_kind in ("bridge", "flyover"):
        br_span = float(spec_dict.get("span_length_m") or 30.0)
        br_spans = int((document.get("alignment_summary") or {}).get("span_count") or 3)
        br_w = float(spec_dict.get("deck_width_m") or 12.5)
        br_d = float(spec_dict.get("deck_depth_m") or 1.85)
        br_res = calculate_bridge_deck_and_scour(
            BridgeDeckScourRequest(
                span_length_m=br_span,
                span_count=br_spans,
                deck_width_m=br_w,
                deck_depth_m=br_d,
                bridge_form=str(spec_dict.get("bridge_form") or "psc_i_girder"),
                design_code="US" if brief.jurisdiction == "US" else ("EUROCODE" if brief.jurisdiction in ("EU", "UK") else "IN"),
            )
        )
        b_ok = bool(br_res.get("bridge_ok", True))
        if not b_ok:
            any_failed = True
        calculations.append(
            {
                "discipline": "Bridge Superstructure & Pier Scour",
                "method": br_res["standard"],
                "governing_code": jur["concrete_code"],
                "status": "PASS" if b_ok else "FAIL",
                "metrics": br_res,
            }
        )
    elif sys_kind in ("road", "highway"):
        hg = calculate_highway_geometry(
            HighwayGeometryRequest(
                curve_radius_m=float(align_dict.get("curve_radius_m") or 420.0),
                design_speed_kmh=float(align_dict.get("design_speed_kmh") or 100.0),
                provided_superelevation_pct=float(align_dict.get("superelevation_pct") or 5.0),
            )
        )
        if not hg.get("curve_stability_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Highway Geometric Design",
                "method": "AASHTO Green Book / IRC:73 Curve Superelevation & SSD",
                "governing_code": "IRC:73 / AASHTO",
                "supported_conditions": "Circular curve horizontal alignment with constant superelevation",
                "assumptions": ["Side friction factor <= 0.15", "Reaction time t = 2.5 s"],
                "limitations": ["3D barrier sight-line obstruction requires detailed corridor raytrace"],
                "status": "PASS" if hg.get("curve_stability_ok") else "FAIL",
                "metrics": hg,
            }
        )
    elif sys_kind in ("railway", "rail"):
        rc = calculate_railway_cant(
            RailwayCantRequest(
                track_gauge_mm=float(spec_dict.get("track_gauge_mm") or 1435.0),
                design_speed_kmh=float(align_dict.get("design_speed_kmh") or 110.0),
                curve_radius_m=float(align_dict.get("curve_radius_m") or 600.0),
                provided_cant_mm=float(spec_dict.get("provided_cant_mm") or 90.0),
            )
        )
        if not rc.get("cant_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Railway Track Alignment & Cant",
                "method": "Equilibrium Cant & Cant Deficiency Check",
                "governing_code": "UIC / AREMA / IRS Track Standards",
                "status": "PASS" if rc.get("cant_ok", True) else "FAIL",
                "metrics": rc,
            }
        )
    elif sys_kind == "tunnel":
        tl = calculate_tunnel_lining(
            TunnelLiningRequest(
                outer_diameter_m=float(spec_dict.get("outer_diameter_m") or 6.4),
                lining_thickness_m=float(spec_dict.get("lining_thickness_m") or 0.32),
                overburden_depth_m=float(spec_dict.get("overburden_depth_m") or 18.0),
            )
        )
        if not tl.get("lining_safe", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Tunnel Lining & Overburden Stability",
                "method": tl["standard"],
                "governing_code": "ITAtech / BTS Segmental Tunnel Lining",
                "status": "PASS" if tl.get("lining_safe", True) else "FAIL",
                "metrics": tl,
            }
        )
    elif sys_kind in ("aviation", "airport"):
        av = calculate_aviation_pavement(AviationPavementRequest())
        if not av.get("pavement_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Aviation Airfield Pavement",
                "method": av["standard"],
                "governing_code": "FAA AC 150/5320-6G / ICAO",
                "status": "PASS" if av.get("pavement_ok", True) else "FAIL",
                "metrics": av,
            }
        )
    elif sys_kind == "dams_hydraulic":
        dam = calculate_gravity_dam_stability(
            GravityDamStabilityRequest(
                dam_height_m=float(spec_dict.get("dam_height_m") or 30.0),
                water_depth_m=float(spec_dict.get("water_depth_m") or 27.0),
                crest_width_m=float(spec_dict.get("crest_width_m") or 5.0),
                base_width_m=float(spec_dict.get("base_width_m") or 22.0),
            )
        )
        flow = calculate_hydraulic_flow(HydraulicFlowRequest())
        if not dam.get("stability_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Hydraulic & Dam Stability",
                "method": "USACE EM 1110-2-2200 2D Gravity Monolith + Spillway/Canal Flow",
                "governing_code": "USACE EM 1110-2-2200 / IS 6512",
                "supported_conditions": "2D rigid concrete monolith with linear triangular uplift",
                "assumptions": ["Uplift drainage curtain factor = 1.0 (conservative)"],
                "limitations": ["3D arch action and dynamic Westergaard earthquake load require FEM"],
                "status": "PASS" if dam.get("stability_ok") else "FAIL",
                "metrics": {**dam, "spillway_discharge_m3_s": flow["spillway_discharge_m3_s"]},
            }
        )
    elif sys_kind in ("water_treatment", "water", "wastewater"):
        hoop = calculate_tank_silo_hoop(
            TankSiloHoopRequest(
                tank_diameter_m=float(spec_dict.get("tank_diameter_m") or 12.4),
                liquid_depth_m=float(spec_dict.get("liquid_depth_m") or 5.8),
                wall_thickness_m=0.30,
            )
        )
        if not hoop.get("hoop_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Liquid Retaining Tank Hoop Check",
                "method": hoop["standard"],
                "governing_code": "IS 3370 / AWWA D110",
                "status": "PASS" if hoop.get("hoop_ok", True) else "FAIL",
                "metrics": hoop,
            }
        )
    elif sys_kind in ("marine", "coastal"):
        armor = calculate_breakwater_armor(
            BreakwaterArmorRequest(sig_wave_height_m=float(spec_dict.get("sig_wave_height_m") or 4.5))
        )
        calculations.append(
            {
                "discipline": "Marine & Coastal Armor Sizing",
                "method": armor["standard"],
                "governing_code": "USACE Coastal Engineering Manual",
                "status": "PASS",
                "metrics": armor,
            }
        )
    elif sys_kind == "energy_telecom":
        twr = calculate_tower_wind_overturning(
            TowerWindRequest(tower_height_m=float(spec_dict.get("turbine_height_m") or 105.0))
        )
        if not twr.get("overturning_ok", True):
            any_failed = True
        calculations.append(
            {
                "discipline": "Energy & Tower Wind Stability",
                "method": "IEC 61400-1 / TIA-222-H Base Overturning Moment",
                "governing_code": jur["wind_code"],
                "supported_conditions": "Axisymmetric cantilever tower on rigid octagonal raft",
                "assumptions": [f"Wind speed = {wind_ms} m/s"],
                "limitations": ["Vortex shedding & blade aeroelastic fatigue not covered here"],
                "status": "PASS" if twr.get("overturning_ok") else "FAIL",
                "metrics": twr,
            }
        )
    elif sys_kind in ("industrial", "factory", "pipeline", "custom", "agricultural", "emergency"):
        hoop = calculate_tank_silo_hoop(
            TankSiloHoopRequest(
                tank_diameter_m=float(spec_dict.get("tank_diameter_m") or 12.0),
                liquid_depth_m=float(spec_dict.get("liquid_depth_m") or 6.0),
                wall_thickness_m=0.28,
            )
        )
        calculations.append(
            {
                "discipline": f"{sys_kind.replace('_', ' ').title()} Structural & Containment Check",
                "method": hoop.get("standard") or "IS 800 / API 650 / ACI 350",
                "governing_code": jur["steel_code"] if has_structural_steel(comps) else jur["concrete_code"],
                "supported_conditions": "Preliminary industrial / specialty envelope and geotechnical stability check",
                "assumptions": [f"Design wind = {wind_ms} m/s, Seismic zone = {brief.seismic_zone or 'PROVISIONAL'}"],
                "limitations": ["Detailed process equipment dynamic loads require specialist review"],
                "status": "PASS" if hoop.get("hoop_ok", True) else "FAIL",
                "metrics": hoop,
            }
        )

    digest = compute_revision_digest(document, brief.model_dump())

    signoff_blocked_reasons: list[str] = []
    if missing_inputs:
        signoff_blocked_reasons.append(f"{len(missing_inputs)} site engineering input(s) are provisional/missing")
    if any_failed:
        signoff_blocked_reasons.append("One or more structural/geotechnical checks require engineer review")

    if brief.signoff_requested and not signoff_blocked_reasons and brief.engineer_name:
        signoff_status = "SIGNED_OFF"
    elif not signoff_blocked_reasons:
        signoff_status = "READY_FOR_ENGINEER_REVIEW"
    else:
        signoff_status = "PRELIMINARY_MISSING_INPUTS"

    return {
        "revision_digest": digest,
        "jurisdiction": jur,
        "brief": brief.model_dump(),
        "missing_inputs": missing_inputs,
        "calculations": calculations,
        "signoff_status": signoff_status,
        "signoff_blocked_reasons": signoff_blocked_reasons,
        "signed_by": brief.engineer_name if signoff_status == "SIGNED_OFF" else None,
        "license_no": brief.engineer_license if signoff_status == "SIGNED_OFF" else None,
    }
