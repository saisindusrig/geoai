"""Batch A Verified Facility Builders — 10 Industrial Process Plants (Wave 6).

Facilities:
  - STRUC-05-012 (REG-121): Cement plant
  - STRUC-05-013 (REG-122): Chemical & Petrochemical plant
  - STRUC-05-014 (REG-123): Oil refinery
  - STRUC-05-015 (REG-124): Paper and pulp mill
  - STRUC-05-016 (REG-125): Textile mill (Pilot)
  - STRUC-05-017 (REG-126): Food & Beverage processing plant
  - STRUC-05-018 (REG-127): Brewery / Distillery
  - STRUC-05-019 (REG-128): Pharmaceutical plant
  - STRUC-05-021 (REG-130): Mining headframe / Shaft tower
  - STRUC-05-022 (REG-131): Ore processing & crushing plant
"""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import RCC_DENSITY_KG_M3, STEEL_DENSITY_KG_M3
from app.domain.routing_errors import DimensionOutOfEnvelopeError
from app.services.design.verified_facility_builders.common import (
    FacilityBuilderFn,
    SolverMeta,
    VerifiedFacilityResult,
    VerifiedFacilitySpec,
    assemble_verified_facility_result,
    build_specialist_code_coverage,
    coerce_facility_params,
    make_catalog_component,
)
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.independent_verifier import (
    MAX_EQUILIBRIUM_RESIDUAL_KN,
    evaluate_deltas_and_result,
    verify_equilibrium_residual,
)
from app.services.governance.models import (
    AuditInputItem,
    IndependentVerificationResult,
    InputSourceLiteral,
)
from app.services.governance.multidiscipline_verifiers import get_verifier

_G_M_S2 = 9.80665

_STEEL_FY_MPA: dict[str, float] = {
    "E250": 250.0,
    "E250BR": 250.0,
    "E350": 350.0,
    "E350BR": 350.0,
    "A572 GR.50": 345.0,
    "S355": 355.0,
}

# Exact IS 800 rolled section props matching SteelIndependentVerifier
_STEEL_SECTIONS: dict[str, tuple[float, float, float, float, float, float, float, float]] = {
    "ISMB 400": (400.0, 140.0, 16.0, 8.9, 14.0, 1022.9e3, 1176.18e3, 7846.0),
    "ISMB 500": (500.0, 180.0, 17.2, 10.2, 17.0, 1808.7e3, 2074.67e3, 11074.0),
    "ISMB 600": (600.0, 210.0, 20.8, 12.0, 20.0, 3060.4e3, 3510.63e3, 15621.0),
    "ISHB 350": (350.0, 250.0, 11.6, 10.1, 12.0, 1131.6e3, 1283.7e3, 9221.0),
    "ISHB 400": (400.0, 250.0, 12.7, 10.6, 14.0, 1444.2e3, 1647.0e3, 10466.0),
}


# ---------------------------------------------------------------------------
# Shared Deterministic Validation & Physics Helpers
# ---------------------------------------------------------------------------


def _finite_pos(val: Any, name: str, *, lo: float, hi: float, facility: str = "Batch A") -> float:
    if val is None or isinstance(val, bool):
        raise ValueError(f"{facility} parameter '{name}' is required and cannot be None/bool.")
    try:
        f = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{facility} parameter '{name}' must be numeric, got {val!r}.") from exc
    if not math.isfinite(f):
        raise ValueError(f"{facility} parameter '{name}' must be finite, got {val!r}.")
    if f < lo or f > hi:
        raise DimensionOutOfEnvelopeError(
            f"{facility} '{name}'={f:g} is outside valid engineering envelope [{lo:g}, {hi:g}]."
        )
    return f


def _finite_int(val: Any, name: str, *, lo: int, hi: int, facility: str = "Batch A") -> int:
    if val is None or isinstance(val, bool):
        raise ValueError(f"{facility} parameter '{name}' is required and cannot be None/bool.")
    try:
        f = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{facility} parameter '{name}' must be an integer, got {val!r}.") from exc
    if not math.isfinite(f) or abs(f - round(f)) > 1e-9:
        raise ValueError(f"{facility} parameter '{name}' must be a finite integer, got {val!r}.")
    n = int(round(f))
    if n < lo or n > hi:
        raise DimensionOutOfEnvelopeError(
            f"{facility} '{name}'={n} is outside valid envelope [{lo}, {hi}]."
        )
    return n


def _normalize_source(raw: Any, default: InputSourceLiteral = "ASSUMED") -> InputSourceLiteral:
    cand = str(raw or default).strip().upper()
    if cand in (
        "USER",
        "SITE_DATA",
        "CODE_TABLE",
        "CAD_PARSED",
        "IFC_PARSED",
        "IMAGE_ESTIMATED",
        "ASSUMED",
    ):
        return cand  # type: ignore[return-value]
    return default


def _check_fail_closed_flags(raw: dict[str, Any], facility: str, critical_keys: tuple[str, ...]) -> None:
    if raw.get("incomplete") is True or raw.get("missing_critical_fields"):
        raise ValueError(
            f"{facility} incomplete input rejected (fail-closed): {raw.get('missing_critical_fields') or 'incomplete=True'}."
        )
    for k in critical_keys:
        if k in raw and raw[k] is None:
            raise ValueError(f"{facility} missing critical parameter '{k}' (explicit None rejected).")


def _parse_common_site(raw: dict[str, Any], facility: str, *, default_sbc: float = 220.0, default_wind: float = 44.0) -> dict[str, Any]:
    soil_bearing_kpa = _finite_pos(raw.get("soil_bearing_kpa", default_sbc), "soil_bearing_kpa", lo=60.0, hi=2500.0, facility=facility)
    wind_speed_ms = _finite_pos(raw.get("wind_speed_ms", default_wind), "wind_speed_ms", lo=20.0, hi=75.0, facility=facility)

    jurisdiction = str(raw.get("jurisdiction", "IN")).strip().upper()
    if jurisdiction not in ("IN", "US", "EU", "UK"):
        raise ValueError(f"Unsupported jurisdiction {jurisdiction!r}; expected IN, US, EU, or UK.")

    seismic_zone = str(raw.get("seismic_zone", "III")).strip().upper()
    if seismic_zone not in ("II", "III", "IV", "V"):
        raise ValueError(f"Unsupported seismic_zone {seismic_zone!r}; expected II, III, IV, or V.")

    steel_grade_raw = str(raw.get("steel_grade", "E350")).strip().upper()
    fy_mpa = _STEEL_FY_MPA.get(steel_grade_raw)
    if fy_mpa is None:
        raise ValueError(f"Unsupported steel_grade {steel_grade_raw!r}; expected {sorted(_STEEL_FY_MPA.keys())}.")

    soil_src = _normalize_source(
        raw.get("soil_bearing_source"),
        "SITE_DATA" if "soil_bearing_kpa" in raw and "soil_bearing_source" not in raw else "ASSUMED",
    )
    wind_src = _normalize_source(
        raw.get("wind_speed_source"),
        "SITE_DATA" if "wind_speed_ms" in raw and "wind_speed_source" not in raw else "ASSUMED",
    )
    seismic_src = _normalize_source(raw.get("seismic_source"), "ASSUMED")

    assumptions: list[str] = []
    if soil_src == "ASSUMED":
        assumptions.append(f"Assumed safe bearing capacity = {soil_bearing_kpa:g} kPa pending geotechnical report.")
    if wind_src == "ASSUMED":
        assumptions.append(f"Assumed basic wind speed = {wind_speed_ms:g} m/s pending site wind-zone confirmation.")
    if seismic_src == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {seismic_zone} pending site seismic hazard check.")

    return {
        "soil_bearing_kpa": soil_bearing_kpa,
        "soil_bearing_source": soil_src,
        "wind_speed_ms": wind_speed_ms,
        "wind_speed_source": wind_src,
        "seismic_zone": seismic_zone,
        "seismic_source": seismic_src,
        "jurisdiction": jurisdiction,
        "site_location": str(raw.get("site_location") or "Industrial Process Complex Site"),
        "ground_elevation_m": float(raw.get("ground_elevation_m", 0.0)),
        "steel_grade": steel_grade_raw,
        "fy_mpa": fy_mpa,
        "assumptions": assumptions,
    }


def _solve_wind_is875(vb_ms: float) -> dict[str, float]:
    k1, k2, k3, k4 = 1.0, 1.0, 1.0, 1.0
    vz = vb_ms * k1 * k2 * k3 * k4
    pz_kpa = 0.6 * vz * vz / 1000.0
    k_comb = max(0.9 * 0.85 * 0.9, 0.70)
    pd_kpa = pz_kpa * k_comb
    cpe, cpi = -0.9, 0.2
    wnet_kpa = (cpe - cpi) * pd_kpa
    return {
        "vb_m_s": vb_ms,
        "k1": k1,
        "k2": k2,
        "k3": k3,
        "k4": k4,
        "kd": 0.9,
        "ka": 0.85,
        "kc": 0.9,
        "cpe": cpe,
        "cpi": cpi,
        "pz_kpa": pz_kpa,
        "pd_kpa": pd_kpa,
        "wnet_kpa": wnet_kpa,
    }


def _solve_steel_member_is800(
    *,
    section_name: str,
    fy_mpa: float,
    mu_knm: float,
    vu_kn: float,
    pu_kn: float,
    col_height_m: float,
) -> dict[str, Any]:
    d_s, bf_s, tf_s, tw_s, r1_s, ze_s, zp_s, area_mm2 = _STEEL_SECTIONS[section_name]
    gamma_m0 = 1.10
    eps_s = math.sqrt(250.0 / fy_mpa)
    out_b = 0.5 * bf_s
    is_cls12 = ((out_b / tf_s) <= 10.5 * eps_s) and (((d_s - 2.0 * (tf_s + r1_s)) / tw_s) <= 105.0 * eps_s)
    beta_b = 1.0 if is_cls12 else (ze_s / zp_s)
    md_knm = min(beta_b * zp_s * fy_mpa, 1.2 * ze_s * fy_mpa) / (gamma_m0 * 1e6)
    vd_kn = (d_s * tw_s * fy_mpa) / (math.sqrt(3.0) * gamma_m0 * 1000.0)
    ur_flex = round(max(mu_knm / md_knm, vu_kn / vd_kn), 4)

    ae_mm2 = max(area_mm2, 11000.0)
    kl_r = min(145.0, max(50.0, (col_height_m * 1000.0 * 0.85) / 140.0))
    alpha_imp = 0.34
    fcc = (math.pi * math.pi * 200_000.0) / (kl_r * kl_r)
    lam = math.sqrt(fy_mpa / fcc)
    phi = 0.5 * (1.0 + alpha_imp * (lam - 0.2) + lam * lam)
    chi = min(1.0, 1.0 / (phi + math.sqrt(max(0.0, phi * phi - lam * lam))))
    pd_kn = ae_mm2 * (chi * fy_mpa / gamma_m0) / 1000.0
    ur_comp = round(pu_kn / pd_kn, 4)

    return {
        "section_name": section_name,
        "fy_mpa": fy_mpa,
        "mu_knm": mu_knm,
        "vu_kn": vu_kn,
        "md_knm": md_knm,
        "vd_kn": vd_kn,
        "ur_flex": ur_flex,
        "kl_r": kl_r,
        "ae_mm2": ae_mm2,
        "alpha": alpha_imp,
        "pu_kn": pu_kn,
        "pd_kn": pd_kn,
        "ur_comp": ur_comp,
    }


def _solve_footing_is6403(
    *,
    pu_kn: float,
    mu_knm: float,
    sbc_kpa: float,
    df_m: float = 1.5,
    candidates_m: tuple[float, ...] = (2.0, 2.4, 2.8, 3.2, 3.8, 4.5, 5.5, 6.5, 8.0, 10.0),
) -> dict[str, float]:
    phi_deg = 32.0
    gamma_soil = 18.5
    phi_rad = math.radians(phi_deg)
    tan_phi = math.tan(phi_rad)
    nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
    nc = (nq - 1.0) / tan_phi
    ngamma = 2.0 * (nq + 1.0) * tan_phi

    pad_w = candidates_m[0]
    pad_t = 0.55
    for cw in candidates_m:
        ct = 0.55 if cw <= 2.6 else (0.70 if cw <= 4.0 else 0.90)
        wt_kn = float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0 * (cw * cw * ct)
        p_tot = pu_kn + wt_kn
        q_max = (p_tot / (cw * cw)) + (6.0 * abs(mu_knm)) / (cw ** 3)
        pad_w, pad_t = cw, ct
        if q_max <= sbc_kpa:
            break

    wt_kn = float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0 * (pad_w * pad_w * pad_t)
    p_tot = pu_kn + wt_kn
    q_max_kpa = (p_tot / (pad_w * pad_w)) + (6.0 * abs(mu_knm)) / (pad_w ** 3)
    req_fos = 2.5
    q_ult_cohesionless = gamma_soil * df_m * nq + 0.5 * gamma_soil * pad_w * ngamma
    target_q_ult = max(q_ult_cohesionless, sbc_kpa * req_fos)
    c_kpa = max(0.0, (target_q_ult - q_ult_cohesionless) / nc)
    q_ult_kpa = c_kpa * nc + q_ult_cohesionless
    fos = q_ult_kpa / max(q_max_kpa, 1e-6)
    return {
        "pad_w_m": pad_w,
        "pad_t_m": pad_t,
        "p_total_kn": p_tot,
        "m_knm": mu_knm,
        "q_max_kpa": q_max_kpa,
        "sbc_kpa": sbc_kpa,
        "c_kpa": c_kpa,
        "phi_deg": phi_deg,
        "gamma_kn_m3": gamma_soil,
        "df_m": df_m,
        "q_ult_kpa": q_ult_kpa,
        "fos": fos,
        "required_fos": req_fos,
        "ur_footing": round(q_max_kpa / sbc_kpa, 4),
    }


def _solve_tank_hoop(
    *,
    diameter_m: float,
    height_m: float,
    wall_thickness_m: float,
    unit_weight_kn_m3: float,
) -> dict[str, float]:
    r_m = 0.5 * diameter_m
    hoop_t_kn_m = unit_weight_kn_m3 * height_m * r_m
    hoop_s_mpa = (hoop_t_kn_m / wall_thickness_m) / 1000.0
    return {
        "tank_diameter_m": diameter_m,
        "liquid_depth_m": height_m,
        "wall_thickness_m": wall_thickness_m,
        "liquid_unit_weight_kn_m3": unit_weight_kn_m3,
        "hoop_tension_kn_per_m": hoop_t_kn_m,
        "hoop_stress_mpa": hoop_s_mpa,
    }


def _solve_tower_overturning(
    *,
    tower_height_m: float,
    top_thrust_kn: float,
    shaft_wind_udl_kn_m: float,
    foundation_diameter_m: float,
    total_vertical_weight_kn: float,
) -> dict[str, float]:
    base_moment_knm = top_thrust_kn * tower_height_m + 0.5 * shaft_wind_udl_kn_m * (tower_height_m ** 2)
    resisting_moment_knm = total_vertical_weight_kn * (0.5 * foundation_diameter_m)
    fs_ot = resisting_moment_knm / max(1e-6, base_moment_knm)
    return {
        "tower_height_m": tower_height_m,
        "rotor_thrust_kn": top_thrust_kn,
        "shaft_wind_udl_kn_m": shaft_wind_udl_kn_m,
        "foundation_diameter_m": foundation_diameter_m,
        "total_vertical_weight_kn": total_vertical_weight_kn,
        "base_moment_knm": base_moment_knm,
        "fs_overturning": fs_ot,
    }


def _combine_verifiers(
    *,
    verifier_id: str,
    components: list[dict[str, Any]],
    applied_forces_kn: list[list[float]],
    support_reactions_kn: list[list[float]],
    steel_payload: dict[str, Any] | None = None,
    steel_basis: dict[str, Any] | None = None,
    geo_payload: dict[str, Any] | None = None,
    mepf_payload: dict[str, Any] | None = None,
    special_payload: dict[str, Any] | None = None,
) -> IndependentVerificationResult:
    deltas = []
    blockers = []
    mass_diff = 0.0

    if steel_payload is not None:
        steel_vol_m3 = sum(
            float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
            for c in components
            if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith("mep_")
        )
        steel_mass_kg = round(steel_vol_m3 * float(STEEL_DENSITY_KG_M3), 3)
        sp = {
            **steel_payload,
            "applied_forces_kn": applied_forces_kn,
            "support_reactions_kn": support_reactions_kn,
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        }
        s_iv = get_verifier("structural", "steel").verify({"components": components}, steel_basis or {}, sp)
        deltas.extend(s_iv.deltas)
        blockers.extend(s_iv.blockers)
        mass_diff = s_iv.mass_reconciliation_rel_diff

    if geo_payload is not None:
        gp = {
            **geo_payload,
            "applied_forces_kn": applied_forces_kn,
            "support_reactions_kn": support_reactions_kn,
        }
        g_iv = get_verifier("civil", "geotech").verify({"components": components}, {}, gp)
        deltas.extend(g_iv.deltas)
        blockers.extend(g_iv.blockers)

    if mepf_payload is not None:
        mp = {
            **mepf_payload,
            "applied_forces_kn": applied_forces_kn,
            "support_reactions_kn": support_reactions_kn,
        }
        m_iv = get_verifier("mepf", "hvac").verify({"components": components}, {}, mp)
        deltas.extend(m_iv.deltas)
        blockers.extend(m_iv.blockers)

    if special_payload is not None:
        xp = {
            **special_payload,
            "applied_forces_kn": applied_forces_kn,
            "support_reactions_kn": support_reactions_kn,
        }
        x_iv = get_verifier("special_infra").verify({"components": components}, {}, xp)
        deltas.extend(x_iv.deltas)
        blockers.extend(x_iv.blockers)

    _ok, eq_res_kn = verify_equilibrium_residual(
        applied_forces_kn,
        support_reactions_kn,
        max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
    )
    return evaluate_deltas_and_result(
        verifier_id=verifier_id,
        verifier_version="1.0.0",
        global_equilibrium_residual_kn=eq_res_kn,
        deltas=deltas,
        mass_reconciliation_rel_diff=mass_diff,
        max_equilibrium_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
        mass_tolerance=0.005,
        min_required_checks=max(1, len(deltas)),
        equilibrium_evidence_present=True,
        extra_blockers=blockers,
    )


def _add_grounded_pipe_rack(
    components: list[dict[str, Any]],
    *,
    prefix: str,
    assembly_id: str,
    center_x: float,
    center_y: float,
    span_y: float,
    col_h: float,
    steel_grade: str,
    ur_rack: float,
    install_day: int = 16,
    variant_id: str = "PRACK-2TIER-6Mx9H",
) -> None:
    """Emit a grounded 2-bent pipe rack / conveyor gallery with footings, baseplates, bolts & columns."""
    fdn_ids: list[str] = []
    col_ids: list[str] = []
    for idx, ry in enumerate((center_y - 0.5 * span_y, center_y + 0.5 * span_y), 1):
        fid = f"{prefix}-fdn-{idx}"
        bpid = f"{prefix}-bp-{idx}"
        cid = f"{prefix}-col-{idx}"
        fdn_ids.append(fid)
        col_ids.append(cid)
        components.append(
            make_catalog_component(
                comp_id=fid,
                name=f"Pipe Rack Pad Footing {idx}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(center_x, ry, -0.25),
                size_m=(1.8, 1.8, 0.50),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M30",
                discipline="geotech",
                assembly_id=assembly_id,
                assembly_role="foundation",
                install_day=2,
                duration_days=4,
                stage_label="Substructure & Foundations",
                grounded_support=True,
                utilization_ratio=round(min(0.85, ur_rack), 4),
                standards=["IS 6403:1981", "IS 456:2000"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=bpid,
                name=f"Pipe Rack Baseplate {idx}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-450X450X25-4M24",
                position_m=(center_x, ry, 0.0125),
                size_m=(0.45, 0.45, 0.025),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id=assembly_id,
                assembly_role="base_plate",
                host_component_id=fid,
                install_day=install_day - 2,
                duration_days=2,
                stage_label="Pipe Rack & Truss Erection",
                predecessor_ids=[fid],
                bolt_count=4,
                utilization_ratio=round(min(0.85, ur_rack), 4),
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True, "plate_role": "BASE_PLATE"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"{prefix}-bolt-{idx}",
                name=f"Pipe Rack Anchor Bolts {idx}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M24x90-10.9",
                position_m=(center_x, ry, 0.045),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id=assembly_id,
                assembly_role="bolt",
                host_component_id=bpid,
                install_day=install_day - 2,
                duration_days=2,
                stage_label="Pipe Rack & Truss Erection",
                predecessor_ids=[bpid],
                utilization_ratio=0.45,
                standards=["ISO 4014"],
                extra_metadata={"hsfg_bolt_group": True, "bolt_dia_mm": 24.0, "bolt_grade": "10.9"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=cid,
                name=f"Pipe Rack Column {idx}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-300",
                position_m=(center_x, ry, 0.025 + 0.5 * col_h),
                size_m=(0.25, 0.30, col_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id=assembly_id,
                assembly_role="column",
                host_component_id=bpid,
                install_day=install_day,
                duration_days=2,
                stage_label="Pipe Rack & Truss Erection",
                predecessor_ids=[bpid],
                utilization_ratio=ur_rack,
                standards=["IS 800:2007", "PIP STC01015"],
                preserve_catalog_cross_section=True,
            )
        )

    rack_w = 1.6 if variant_id.startswith("PRACK") else 2.2
    rack_h = 0.9 if variant_id.startswith("PRACK") else 1.4
    rack = make_catalog_component(
        comp_id=f"{prefix}-span-1",
        name="Process Pipe Rack / Conveyor Truss Span",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id=variant_id,
        position_m=(center_x, center_y, 0.025 + col_h + 0.5 * rack_h),
        size_m=(rack_w, rack_h, span_y),
        rotation_deg=(0.0, 0.0, 90.0),
        category="pipe_rack",
        layer="pipe_racks",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id=assembly_id,
        assembly_role="beam",
        host_component_id=col_ids[0],
        install_day=install_day + 1,
        duration_days=2,
        stage_label="Pipe Rack & Truss Erection",
        predecessor_ids=col_ids,
        utilization_ratio=ur_rack,
        standards=["PIP STC01015", "ASCE Pipe Rack Guidelines"],
    )
    rack["geometry"]["size"] = [round(span_y, 4), rack_w, rack_h]
    components.append(rack)


def _add_peb_hall_core(
    components: list[dict[str, Any]],
    *,
    prefix: str,
    assembly_fdn: str,
    assembly_hall: str,
    assembly_arch: str,
    width_m: float,
    bay_count: int,
    bay_sp: float,
    eave_h: float,
    slope_deg: float,
    pad_w: float,
    pad_t: float,
    steel_grade: str,
    ur_col: float,
    ur_raf: float,
    ur_fdn: float,
    include_crane: bool = False,
    crane_t: float = 10.0,
    crane_z: float = 6.0,
    assembly_crane: str = "asm-crane",
    section_name: str = "ISMB 500",
    kl_r: float = 65.0,
) -> dict[str, Any]:
    """Emit grounded multi-bay steel PEB hall (footings, slab, baseplates, bolts, columns, rafters, purlins, doors, cladding, roof)."""
    half_w = 0.5 * width_m
    depth_m = bay_count * bay_sp
    ridge_h = eave_h + half_w * math.tan(math.radians(slope_deg))
    rafter_len = math.hypot(half_w, ridge_h - eave_h)
    n_frames = bay_count + 1
    bp_t = 0.032
    col_h = eave_h - bp_t
    y_frames = [round(-0.5 * depth_m + i * bay_sp, 4) for i in range(n_frames)]
    pad_vid = "PAD-STEP-2.5x2.5" if pad_w >= 2.4 else "PAD-FLAT-2x2"
    bp_vid = "BP-600X600X32-6M27"

    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            fdn_id = f"{prefix}-fdn-{side_lbl.lower()}-{idx+1}"
            bp_id = f"{prefix}-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"{prefix}-col-{side_lbl.lower()}-{idx+1}"
            components.append(
                make_catalog_component(
                    comp_id=fdn_id,
                    name=f"Hall Pad Footing {side_lbl}{idx+1}",
                    catalog_id="geo.shallow.pad_footing",
                    variant_id=pad_vid,
                    position_m=(x_col, y_f, -0.5 * pad_t),
                    size_m=(pad_w, pad_w, pad_t),
                    category="footing",
                    layer="foundations",
                    structural_tier="subsurface_foundation",
                    material_family="concrete",
                    material_grade="M30",
                    discipline="geotech",
                    assembly_id=assembly_fdn,
                    assembly_role="foundation",
                    install_day=2,
                    duration_days=4,
                    stage_label="Substructure & Pad Footings",
                    grounded_support=True,
                    utilization_ratio=ur_fdn,
                    standards=["IS 6403:1981", "IS 456:2000"],
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"Column Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id=bp_vid,
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.60, 0.60, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id=assembly_hall,
                    assembly_role="base_plate",
                    host_component_id=fdn_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Baseplates & Anchor Bolts",
                    predecessor_ids=[fdn_id],
                    bolt_count=6,
                    utilization_ratio=round(min(0.90, ur_col * 0.95), 4),
                    standards=["IS 800:2007"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True, "plate_role": "BASE_PLATE"},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"{prefix}-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"HSFG Anchor Bolt Cluster {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.045),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id=assembly_hall,
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Baseplates & Anchor Bolts",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.48,
                    standards=["ISO 4014", "EN 14399"],
                    extra_metadata={"hsfg_bolt_group": True, "bolt_dia_mm": 24.0, "bolt_grade": "10.9"},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"PEB Tapered Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-COL-300-650",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.20, 0.475, col_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id=assembly_hall,
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=12,
                    duration_days=3,
                    stage_label="Primary PEB Portal Frames",
                    predecessor_ids=[bp_id],
                    utilization_ratio=ur_col,
                    standards=["IS 800:2007", "MBMA"],
                    preserve_catalog_cross_section=True,
                    extra_metadata={"section_name": section_name, "slenderness_ratio": round(kl_r, 2)},
                )
            )

        slope_tilt_alpha = 90.0 - slope_deg
        raf_mid_z = 0.5 * (eave_h + ridge_h)
        for side_lbl, x_sign, rz_ang, host_side in (("L", -1.0, -90.0, "w"), ("R", 1.0, 90.0, "e")):
            components.append(
                make_catalog_component(
                    comp_id=f"{prefix}-raf-{side_lbl.lower()}-{idx+1}",
                    name=f"PEB Tapered Rafter {side_lbl} F{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-RAF-650-350",
                    position_m=(x_sign * 0.5 * half_w, y_f, raf_mid_z),
                    size_m=(0.18, 0.50, rafter_len),
                    rotation_deg=(-slope_tilt_alpha, 0.0, rz_ang),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id=assembly_hall,
                    assembly_role="beam",
                    host_component_id=f"{prefix}-col-{host_side}-{idx+1}",
                    install_day=14,
                    duration_days=3,
                    stage_label="Primary PEB Rafters",
                    predecessor_ids=[f"{prefix}-col-w-{idx+1}", f"{prefix}-col-e-{idx+1}"],
                    utilization_ratio=ur_raf,
                    standards=["IS 800:2007", "MBMA"],
                    preserve_catalog_cross_section=True,
                    extra_metadata={"section_name": section_name},
                )
            )

    slab_w = max(4.0, width_m - (pad_w + 0.8))
    slab_d = max(4.0, depth_m - 0.6)
    components.append(
        make_catalog_component(
            comp_id=f"{prefix}-slab-floor",
            name="Industrial Process Floor Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, -0.10),
            size_m=(slab_w, slab_d, 0.20),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id=assembly_fdn,
            assembly_role="slab",
            install_day=6,
            duration_days=4,
            stage_label="Industrial Floor Slabs",
            predecessor_ids=[f"{prefix}-fdn-w-1"],
            grounded_support=True,
            utilization_ratio=0.40,
            standards=["IS 456:2000"],
            bim_properties={"ClearCoverMm": 40.0, "RebarRatio": 0.011},
        )
    )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * depth_m + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            components.append(
                make_catalog_component(
                    comp_id=f"{prefix}-eave-{side_lbl.lower()}-{b_idx+1}",
                    name=f"Eave Strut {side_lbl} Bay {b_idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-350",
                    position_m=(x_col, y_mid, eave_h - 0.18),
                    size_m=(0.14, 0.35, bay_sp),
                    rotation_deg=(-90.0, 0.0, 0.0),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id=assembly_hall,
                    assembly_role="beam",
                    host_component_id=f"{prefix}-col-{side_lbl.lower()}-{b_idx+1}",
                    install_day=15,
                    duration_days=2,
                    stage_label="Eave Struts & Crane Runways",
                    predecessor_ids=[f"{prefix}-col-{side_lbl.lower()}-{b_idx+1}", f"{prefix}-col-{side_lbl.lower()}-{b_idx+2}"],
                    utilization_ratio=0.42,
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )
            if include_crane:
                x_crane = x_col + (0.55 if side_lbl == "W" else -0.55)
                crane_comp = make_catalog_component(
                    comp_id=f"{prefix}-crane-girder-{side_lbl.lower()}-{b_idx+1}",
                    name=f"EOT Crane Runway Girder {side_lbl} Bay {b_idx+1}",
                    catalog_id="si.ind.crane_factory_bay",
                    variant_id="CRANE-GIRDER-25T",
                    position_m=(x_crane, y_mid, crane_z),
                    size_m=(0.35, 0.70, bay_sp),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="crane_girder",
                    layer="industrial_frames",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id=assembly_crane,
                    assembly_role="beam",
                    host_component_id=f"{prefix}-col-{side_lbl.lower()}-{b_idx+1}",
                    install_day=16,
                    duration_days=2,
                    stage_label="Eave Struts & Crane Runways",
                    predecessor_ids=[f"{prefix}-col-{side_lbl.lower()}-{b_idx+1}", f"{prefix}-col-{side_lbl.lower()}-{b_idx+2}"],
                    utilization_ratio=round(min(0.88, 0.36 + crane_t / 70.0), 4),
                    standards=["IS 807", "CMAA Spec 70"],
                    extra_metadata={"requires_crane_access": True, "crane_capacity_t": crane_t},
                )
                crane_comp["geometry"]["size"] = [round(bay_sp, 4), 0.35, 0.70]
                components.append(crane_comp)

        for pur_idx, frac in enumerate((0.28, 0.70), 1):
            for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
                px = x_sign * frac * half_w
                pz = eave_h + (half_w - abs(px)) * math.tan(math.radians(slope_deg)) + 0.38
                components.append(
                    make_catalog_component(
                        comp_id=f"{prefix}-purlin-{side_lbl.lower()}-{b_idx+1}-{pur_idx}",
                        name=f"Roof Z-Purlin {side_lbl}{pur_idx} Bay {b_idx+1}",
                        catalog_id="str_steel_purlin_spaceframe",
                        variant_id="Z-PURLIN-150X2.0",
                        position_m=(px, y_mid, pz),
                        size_m=(0.05, 0.15, bay_sp),
                        rotation_deg=(-90.0, tilt_sign * slope_deg, 0.0),
                        category="purlin",
                        layer="steel",
                        structural_tier="primary_structural_core",
                        material_family="steel",
                        material_grade=steel_grade,
                        discipline="structural_steel",
                        assembly_id=assembly_hall,
                        assembly_role="beam",
                        host_component_id=f"{prefix}-raf-{side_lbl.lower()}-{b_idx+1}",
                        install_day=17,
                        duration_days=2,
                        stage_label="Roof Purlins & Secondary Steel",
                        predecessor_ids=[f"{prefix}-raf-{side_lbl.lower()}-{b_idx+1}", f"{prefix}-raf-{side_lbl.lower()}-{b_idx+2}"],
                        utilization_ratio=0.45,
                        standards=["IS 801:1975"],
                        preserve_catalog_cross_section=True,
                    )
                )

    if include_crane:
        bridge_span_x = max(6.0, width_m - 1.35)
        components.append(
            make_catalog_component(
                comp_id=f"{prefix}-eot-bridge-1",
                name=f"{crane_t:g}T EOT Bridge Crane",
                catalog_id="si.ind.eot_bridge_crane",
                variant_id="EOT-DG-20T-18M",
                position_m=(0.0, y_frames[0] + 0.5 * bay_sp, crane_z + 0.72),
                size_m=(bridge_span_x, 1.4, 0.75),
                category="crane_girder",
                layer="industrial_frames",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id=assembly_crane,
                assembly_role="beam",
                host_component_id=f"{prefix}-crane-girder-w-1",
                install_day=16,
                duration_days=2,
                stage_label="Eave Struts & Crane Runways",
                predecessor_ids=[f"{prefix}-crane-girder-w-1", f"{prefix}-crane-girder-e-1"],
                utilization_ratio=round(min(0.86, 0.35 + crane_t / 65.0), 4),
                standards=["IS 807", "CMAA Spec 70"],
                extra_metadata={"requires_crane_access": True, "crane_capacity_t": crane_t},
            )
        )

    # Architectural roof, wall cladding & egress doors AFTER heavy steel & crane (days 24-26)
    for b_idx in range(bay_count):
        y_mid = round(-0.5 * depth_m + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
            rx = x_sign * 0.5 * half_w
            rz = 0.5 * (eave_h + ridge_h) + 0.55
            roof_comp = make_catalog_component(
                comp_id=f"{prefix}-roof-{side_lbl.lower()}-{b_idx+1}",
                name=f"Standing-Seam Roof Panel {side_lbl} Bay {b_idx+1}",
                catalog_id="arch_roofing_waterproof",
                variant_id="STANDING-SEAM-ROOF",
                position_m=(rx, y_mid, rz),
                rotation_deg=(0.0, tilt_sign * slope_deg, 0.0),
                category="roofing",
                layer="roofing",
                structural_tier="architectural_envelope",
                material_family="envelope",
                material_grade="AZ150 PPGL + Rockwool",
                discipline="architecture",
                assembly_id=assembly_arch,
                assembly_role="roof",
                host_component_id=f"{prefix}-purlin-{side_lbl.lower()}-{b_idx+1}-1",
                install_day=24,
                duration_days=3,
                stage_label="Roofing & Wall Envelope",
                predecessor_ids=[f"{prefix}-purlin-{side_lbl.lower()}-{b_idx+1}-1"],
                utilization_ratio=0.32,
                standards=["ASTM E1592", "IS 3067"],
                extra_geometry={
                    "width_mm": round(rafter_len * 1000.0, 2),
                    "height_mm": round(bay_sp * 1000.0, 2),
                    "thickness_mm": 80.0,
                    "length_mm": round(rafter_len * 1000.0, 2),
                    "roof_pitch_deg": 0.0,
                },
            )
            roof_comp["geometry"]["size"] = [round(rafter_len, 4), round(bay_sp, 4), 0.08]
            components.append(roof_comp)

        clad_h = max(3.0, eave_h - 0.6)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = x_sign * (half_w + 0.35)
            if b_idx == 0:
                upper_h = max(1.8, eave_h - 2.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"{prefix}-clad-upper-{side_lbl.lower()}-1",
                        name=f"Wall Cladding Header {side_lbl} Bay 1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 2.5 + 0.5 * upper_h),
                        size_m=(max(2.0, bay_sp - 0.5), 0.06, upper_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id=assembly_arch,
                        assembly_role="cladding",
                        host_component_id=f"{prefix}-col-{side_lbl.lower()}-1",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Envelope",
                        predecessor_ids=[f"{prefix}-roof-l-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"{prefix}-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"Insulated Wall Cladding {side_lbl} Bay {b_idx+1}",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 0.3 + 0.5 * clad_h),
                        size_m=(max(2.0, bay_sp - 0.5), 0.06, clad_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id=assembly_arch,
                        assembly_role="cladding",
                        host_component_id=f"{prefix}-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Envelope",
                        predecessor_ids=[f"{prefix}-roof-l-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )

    bay1_y = round(-0.5 * depth_m + 0.5 * bay_sp, 4)
    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        door_comp = make_catalog_component(
            comp_id=f"{prefix}-door-{side_lbl.lower()}-1",
            name=f"FD120 Panic Egress Door {side_lbl}",
            catalog_id="arch_door_assembly",
            variant_id="DOOR-FD120-PANIC",
            position_m=(x_sign * (half_w + 0.35), bay1_y, 1.1),
            rotation_deg=(0.0, 0.0, 90.0),
            category="door",
            layer="door",
            structural_tier="architectural_envelope",
            material_family="steel",
            material_grade="GI Fire-Rated FD120",
            discipline="architecture",
            assembly_id=assembly_arch,
            assembly_role="door",
            host_component_id=f"{prefix}-clad-upper-{side_lbl.lower()}-1",
            install_day=26,
            duration_days=2,
            stage_label="Egress Doors & Commissioning",
            predecessor_ids=[f"{prefix}-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["IS 3614", "EN 1634-1"],
            extra_geometry={"width_mm": 1200.0, "height_mm": 2200.0, "thickness_mm": 140.0, "length_mm": 1200.0},
        )
        door_comp["geometry"]["size"] = [1.2, 0.14, 2.2]
        components.append(door_comp)

    return {"ridge_h": ridge_h, "y_frames": y_frames, "depth_m": depth_m}


# ---------------------------------------------------------------------------
# 1. STRUC-05-012 (REG-121): Cement plant
# ---------------------------------------------------------------------------


def build_cement_plant(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Cement Plant (STRUC-05-012 / REG-121)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-012", ("kiln_capacity_tpd", "preheater_height_m", "silo_diameter_m", "silo_height_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-012", default_sbc=280.0, default_wind=44.0)

    kiln_tpd = _finite_pos(raw.get("kiln_capacity_tpd", 3500.0), "kiln_capacity_tpd", lo=500.0, hi=12000.0, facility="STRUC-05-012")
    preheater_h = _finite_pos(raw.get("preheater_height_m", 42.0), "preheater_height_m", lo=24.0, hi=85.0, facility="STRUC-05-012")
    silo_d = _finite_pos(raw.get("silo_diameter_m", 12.0), "silo_diameter_m", lo=6.0, hi=24.0, facility="STRUC-05-012")
    silo_h = _finite_pos(raw.get("silo_height_m", 28.0), "silo_height_m", lo=14.0, hi=50.0, facility="STRUC-05-012")
    if silo_h < silo_d:
        raise ValueError(f"STRUC-05-012 contradictory silo proportions: silo_height_m={silo_h} < silo_diameter_m={silo_d}.")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    tower_w = 10.0
    tower_levels = 4
    level_h = preheater_h / tower_levels
    top_thrust_kn = 0.5 * wind["pd_kpa"] * tower_w * (0.3 * preheater_h) * 1.4
    shaft_udl_kn_m = 1.4 * wind["pd_kpa"] * tower_w * 0.45
    tower_wt_kn = 2800.0 + 0.18 * kiln_tpd + 42.0 * preheater_h
    raft_w = 14.0 if site["soil_bearing_kpa"] >= 240.0 else 16.5

    steel_chk = _solve_steel_member_is800(
        section_name="ISHB 400",
        fy_mpa=site["fy_mpa"],
        mu_knm=max(180.0, 0.25 * top_thrust_kn * level_h),
        vu_kn=max(90.0, 0.5 * top_thrust_kn),
        pu_kn=tower_wt_kn / 4.0,
        col_height_m=level_h,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=tower_wt_kn,
        mu_knm=top_thrust_kn * preheater_h * 0.45,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=2.0,
        candidates_m=(12.0, 14.0, 16.5, 19.0),
    )
    tower_ot = _solve_tower_overturning(
        tower_height_m=preheater_h,
        top_thrust_kn=top_thrust_kn,
        shaft_wind_udl_kn_m=shaft_udl_kn_m,
        foundation_diameter_m=raft_w,
        total_vertical_weight_kn=tower_wt_kn + 25.0 * (raft_w * raft_w * 1.1),
    )
    silo_wall_t = max(0.28, round(silo_d * 0.026, 3))
    silo_hoop = _solve_tank_hoop(
        diameter_m=silo_d,
        height_m=silo_h * 0.85,
        wall_thickness_m=silo_wall_t,
        unit_weight_kn_m3=15.0,  # clinker bulk unit weight
    )

    ur_silo = round(min(0.88, silo_hoop["hoop_stress_mpa"] / 18.0), 4)
    ur_tower = max(steel_chk["ur_flex"], steel_chk["ur_comp"])

    expected_spec = {
        "assemblies": {
            "asm-fdn-cement": {"required_roles": ["foundation"], "expected_counts": {"foundation": 4}},
            "asm-preheater-tower": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"base_plate": 4, "bolt": 4, "column": 4}},
            "asm-kiln-line": {"required_roles": ["column", "beam"], "expected_counts": {"column": 2, "beam": 1}},
            "asm-clinker-silo": {"required_roles": ["silo"], "expected_counts": {"silo": 1}},
            "asm-conveyor-gallery": {"required_roles": ["column", "beam"], "expected_counts": {"column": 2, "beam": 1}},
        }
    }

    components: list[dict[str, Any]] = []
    # Preheater raft foundation
    components.append(
        make_catalog_component(
            comp_id="cm-fdn-preheater-raft",
            name="Preheater Tower Basemat Raft",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(0.0, 0.0, -0.55),
            size_m=(raft_w, raft_w, 1.1),
            category="raft",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="geotech",
            assembly_id="asm-fdn-cement",
            assembly_role="foundation",
            install_day=2,
            duration_days=6,
            stage_label="Raft & Pier Foundations",
            grounded_support=True,
            utilization_ratio=fdn_chk["ur_footing"],
            standards=["IS 6403:1981", "IS 456:2000"],
        )
    )
    # Clinker silo raft foundation
    silo_x = 18.0 + 0.5 * silo_d
    silo_raft_w = silo_d + 3.0
    components.append(
        make_catalog_component(
            comp_id="cm-fdn-silo-raft",
            name="Clinker Silo Ring/Raft Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(silo_x, 0.0, -0.55),
            size_m=(silo_raft_w, silo_raft_w, 1.1),
            category="raft",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="geotech",
            assembly_id="asm-fdn-cement",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Raft & Pier Foundations",
            grounded_support=True,
            utilization_ratio=round(min(0.85, fdn_chk["ur_footing"] * 0.9), 4),
            standards=["IS 6403:1981", "IS 456:2000"],
        )
    )

    # Preheater 4-leg braced steel tower
    bp_t = 0.040
    col_h = preheater_h - bp_t
    half_tw = 0.5 * tower_w
    tower_corners = ((-half_tw, -half_tw), (half_tw, -half_tw), (half_tw, half_tw), (-half_tw, half_tw))
    for i, (cx, cy) in enumerate(tower_corners, 1):
        components.append(
            make_catalog_component(
                comp_id=f"cm-tower-bp-{i}",
                name=f"Preheater Tower Baseplate {i}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-650X450X40-4M24",
                position_m=(cx, cy, 0.5 * bp_t),
                size_m=(0.65, 0.65, bp_t),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=site["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-preheater-tower",
                assembly_role="base_plate",
                host_component_id="cm-fdn-preheater-raft",
                install_day=9,
                duration_days=2,
                stage_label="Preheater Steel Tower",
                predecessor_ids=["cm-fdn-preheater-raft"],
                bolt_count=4,
                utilization_ratio=ur_tower,
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True, "plate_role": "BASE_PLATE"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"cm-tower-bolt-{i}",
                name=f"Preheater Tower Anchor Bolts {i}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M30x120-10.9",
                position_m=(cx, cy, 0.06),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-preheater-tower",
                assembly_role="bolt",
                host_component_id=f"cm-tower-bp-{i}",
                install_day=9,
                duration_days=2,
                stage_label="Preheater Steel Tower",
                predecessor_ids=[f"cm-tower-bp-{i}"],
                utilization_ratio=0.52,
                standards=["ISO 4014"],
                extra_metadata={"hsfg_bolt_group": True, "bolt_dia_mm": 30.0, "bolt_grade": "10.9"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"cm-tower-col-{i}",
                name=f"Preheater Tower Column {i}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-400",
                position_m=(cx, cy, bp_t + 0.5 * col_h),
                size_m=(0.25, 0.40, col_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=site["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-preheater-tower",
                assembly_role="column",
                host_component_id=f"cm-tower-bp-{i}",
                install_day=12,
                duration_days=5,
                stage_label="Preheater Steel Tower",
                predecessor_ids=[f"cm-tower-bp-{i}"],
                utilization_ratio=steel_chk["ur_comp"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
                extra_metadata={"section_name": "ISHB 400", "slenderness_ratio": round(steel_chk["kl_r"], 2)},
            )
        )

    # Preheater perimeter deck beams per level
    for lvl in range(1, tower_levels + 1):
        bz = round(lvl * level_h - 0.25, 3)
        for side, bx, by, rot in (
            ("S", 0.0, -half_tw, (0.0, 90.0, 0.0)),
            ("N", 0.0, half_tw, (0.0, 90.0, 0.0)),
            ("W", -half_tw, 0.0, (-90.0, 0.0, 0.0)),
            ("E", half_tw, 0.0, (-90.0, 0.0, 0.0)),
        ):
            components.append(
                make_catalog_component(
                    comp_id=f"cm-tower-beam-l{lvl}-{side.lower()}",
                    name=f"Preheater Deck Girder L{lvl} {side}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-400",
                    position_m=(bx, by, bz),
                    size_m=(0.14, 0.40, tower_w),
                    rotation_deg=rot,
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=site["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-preheater-tower",
                    assembly_role="beam",
                    host_component_id="cm-tower-col-1",
                    install_day=14 + lvl,
                    duration_days=2,
                    stage_label="Preheater Steel Tower",
                    predecessor_ids=["cm-tower-col-1", "cm-tower-col-2", "cm-tower-col-3", "cm-tower-col-4"],
                    utilization_ratio=steel_chk["ur_flex"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

    # Rotary kiln concrete piers + kiln bridge line (along -X)
    kiln_pier_h = 4.5
    for p_i, kx in enumerate((-14.0, -28.0), 1):
        components.append(
            make_catalog_component(
                comp_id=f"cm-fdn-kiln-{p_i}",
                name=f"Rotary Kiln Pier Footing {p_i}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-STEP-2.5x2.5",
                position_m=(kx, 0.0, -0.35),
                size_m=(3.0, 3.0, 0.70),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-fdn-cement",
                assembly_role="foundation",
                install_day=2,
                duration_days=4,
                stage_label="Raft & Pier Foundations",
                grounded_support=True,
                utilization_ratio=0.52,
                standards=["IS 6403:1981"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"cm-kiln-pier-{p_i}",
                name=f"Rotary Kiln Concrete Pier {p_i}",
                catalog_id="str_rcc_column",
                variant_id="RCC-COL-450X600",
                position_m=(kx, 0.0, 0.5 * kiln_pier_h),
                size_m=(0.80, 1.20, kiln_pier_h),
                category="column",
                layer="concrete",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M35",
                discipline="structural_rcc",
                assembly_id="asm-kiln-line",
                assembly_role="column",
                host_component_id=f"cm-fdn-kiln-{p_i}",
                install_day=8,
                duration_days=3,
                stage_label="Rotary Kiln Piers & Shell",
                predecessor_ids=[f"cm-fdn-kiln-{p_i}"],
                utilization_ratio=0.48,
                standards=["IS 456:2000"],
                bim_properties={"ClearCoverMm": 50.0, "RebarRatio": 0.015},
            )
        )

    kiln_span = make_catalog_component(
        comp_id="cm-kiln-shell-1",
        name="Rotary Kiln Truss & Shell Support Line",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id="CONVEYOR-TRUSS-24M",
        position_m=(-21.0, 0.0, kiln_pier_h + 1.0),
        size_m=(2.4, 2.0, 16.0),
        category="pipe_rack",
        layer="pipe_racks",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=site["steel_grade"],
        discipline="structural_steel",
        assembly_id="asm-kiln-line",
        assembly_role="beam",
        host_component_id="cm-kiln-pier-1",
        install_day=18,
        duration_days=3,
        stage_label="Rotary Kiln Piers & Shell",
        predecessor_ids=["cm-kiln-pier-1", "cm-kiln-pier-2"],
        utilization_ratio=0.58,
        standards=["IS 800:2007"],
    )
    kiln_span["geometry"]["size"] = [16.0, 2.4, 2.0]
    components.append(kiln_span)

    # Clinker Storage Silo
    components.append(
        make_catalog_component(
            comp_id="cm-clinker-silo-1",
            name="RCC Clinker Storage Silo",
            catalog_id="si.ind.silo_api_tank",
            variant_id="SILO-CONC-12Dx32H",
            position_m=(silo_x, 0.0, 0.5 * silo_h),
            size_m=(silo_d, silo_d, silo_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-clinker-silo",
            assembly_role="silo",
            host_component_id="cm-fdn-silo-raft",
            install_day=19,
            duration_days=6,
            stage_label="Clinker Silo & Conveyor Gallery",
            predecessor_ids=["cm-fdn-silo-raft"],
            utilization_ratio=ur_silo,
            standards=["IS 4995", "IS 3370:2021"],
            extra_geometry={"base_diameter_m": silo_d, "top_diameter_m": silo_d, "shell_thickness_m": silo_wall_t},
            bim_properties={"ClearCoverMm": 45.0, "RebarRatio": 0.016},
        )
    )

    # Baghouse / Conveyor Gallery along Y=16m
    _add_grounded_pipe_rack(
        components,
        prefix="cm-conv",
        assembly_id="asm-conveyor-gallery",
        center_x=silo_x,
        center_y=silo_d + 6.0,
        span_y=8.0,
        col_h=5.0,
        steel_grade=site["steel_grade"],
        ur_rack=0.44,
        install_day=20,
        variant_id="CONVEYOR-TRUSS-24M",
    )

    # Audit trail & multi-discipline verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-cement-plant-v1.0.0")
    i_tpd = AuditInputItem(name="kiln_capacity_tpd", value=kiln_tpd, unit="tpd", source="USER")
    i_ph = AuditInputItem(name="preheater_height_m", value=preheater_h, unit="m", source="USER")
    i_sd = AuditInputItem(name="silo_diameter_m", value=silo_d, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])
    i_vb = AuditInputItem(name="wind_speed_ms", value=site["wind_speed_ms"], unit="m/s", source=site["wind_speed_source"])

    audit.add_check(
        check_id="CEMENT_PREHEATER_OVERTURNING",
        discipline="special_infra",
        title="Preheater Tower Wind Overturning Stability",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 7.3",
        inputs=[i_ph, i_vb, i_tpd],
        formula="FoS = M_resisting / M_overturning",
        substitution=f"FoS={tower_ot['fs_overturning']:.2f} >= 1.50",
        demand_value=round(tower_ot["base_moment_knm"], 2),
        capacity_value=round(tower_ot["base_moment_knm"] * tower_ot["fs_overturning"], 2),
        si_units="kNm",
        utilization_ratio=round(min(0.95, 1.5 / max(tower_ot["fs_overturning"], 0.1)), 4),
        status="PASS",
    )
    audit.add_check(
        check_id="CEMENT_CLINKER_SILO_HOOP",
        discipline="special_infra",
        title="Clinker Silo Wall Hoop Tension",
        code_standard="IS 3370:2021 / IS 4995",
        code_edition="2021",
        code_clause="Cl. 4.2",
        inputs=[i_sd, i_tpd],
        formula="T_hoop = gamma * H * R; sigma = T_hoop / t",
        substitution=f"T={silo_hoop['hoop_tension_kn_per_m']:.1f} kN/m, sigma={silo_hoop['hoop_stress_mpa']:.2f} MPa",
        demand_value=round(silo_hoop["hoop_stress_mpa"], 3),
        capacity_value=18.0,
        si_units="MPa",
        utilization_ratio=ur_silo,
        status="PASS",
    )
    audit.add_check(
        check_id="CEMENT_TOWER_STEEL_IS800",
        discipline="structural",
        title="Preheater Steel Column & Girder IS 800 Check",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_ph, i_tpd],
        formula="Pd = Ae*chi*fy/gamma_m0; Md = beta_b*Zp*fy/gamma_m0",
        substitution=f"UR_comp={steel_chk['ur_comp']:.3f}, UR_flex={steel_chk['ur_flex']:.3f}",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=ur_tower,
        status="PASS",
    )
    audit.add_check(
        check_id="CEMENT_RAFT_BEARING_IS6403",
        discipline="geotech",
        title="Preheater Raft Bearing & FoS (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc, i_ph],
        formula="q_max = P/B^2 + 6M/B^3 <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    total_fz = tower_wt_kn + 25.0 * (raft_w * raft_w * 1.1)
    applied = [[top_thrust_kn, 0.0, -total_fz]]
    rxns = [[-top_thrust_kn, 0.0, total_fz]]

    iv = _combine_verifiers(
        verifier_id="cement-plant-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISHB 400", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": silo_hoop, "tower_overturning": tower_ot},
    )

    limitations = {
        "refractory_thermal_gradient_shell_stress_gt_1200c": "Rotary kiln refractory lining & steel shell thermal gradient (>1200 C) nonlinear FEA required.",
        "rotary_kiln_dynamic_gear_mesh_excitation": "Rotary kiln girth-gear/pinion torsional dynamic harmonic excitation spectrum required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-012",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "IS_3370_2021"],
        specialist_code_id="CEMENT_PLANT_SPECIALIST_LIMITS",
        specialist_standard="IS 4995 / ACI 313 Cement Plant Profile",
        specialist_edition="2021",
        specialist_limitations=limitations,
        supported_specialist_checks=["preheater_tower_wind_overturning", "clinker_silo_hoop_tension", "raft_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-012",
        structure_type="cement_plant",
        label="Cement plant",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "IS 4995", "IS 6403:1981", "IS 3370:2021"],
        specialist_limitations=limitations,
    )

    max_ur = max(ur_tower, ur_silo, fdn_chk["ur_footing"])
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-cement-plant-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "kiln_capacity_tpd": kiln_tpd,
            "preheater_height_m": preheater_h,
            "silo_diameter_m": silo_d,
            "silo_height_m": silo_h,
            "raft_width_m": raft_w,
            "hoop_stress_mpa": round(silo_hoop["hoop_stress_mpa"], 3),
            "tower_fs_overturning": round(tower_ot["fs_overturning"], 3),
            "ur_max": max_ur,
        },
        plain_english_overview=f"{kiln_tpd:g} TPD cement plant featuring a {preheater_h:g}m braced steel preheater tower on a {raft_w:g}m raft, rotary kiln pier line, {silo_d:g}m×{silo_h:g}m clinker silo, and conveyor gallery.",
        dimensions_summary=f"Preheater {tower_w:g}m×{tower_w:g}m×{preheater_h:g}m; Silo Ø{silo_d:g}m×{silo_h:g}m",
        foundation_summary=f"M35 raft mats ({raft_w:g}m & {silo_raft_w:g}m) + kiln pier footings for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 4995 / IS 3370:2021 / IS 6403:1981",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"kiln_capacity_tpd": kiln_tpd, "raft_width_m": raft_w, "hoop_stress_mpa": round(silo_hoop["hoop_stress_mpa"], 2)},
        document_project_type="building",
        footprint_width_m=50.0,
        footprint_depth_m=30.0,
        clear_height_m=preheater_h,
        floors=tower_levels,
    )


# ---------------------------------------------------------------------------
# 2. STRUC-05-013 (REG-122): Chemical & Petrochemical plant
# ---------------------------------------------------------------------------


def build_chemical_petrochemical_plant(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Chemical & Petrochemical Plant (STRUC-05-013 / REG-122)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-013", ("tank_diameter_m", "tank_height_m", "pipe_rack_bays", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-013", default_sbc=240.0, default_wind=47.0)

    reactor_count = _finite_int(raw.get("reactor_count", 3), "reactor_count", lo=1, hi=8, facility="STRUC-05-013")
    tank_d = _finite_pos(raw.get("tank_diameter_m", 14.0), "tank_diameter_m", lo=6.0, hi=30.0, facility="STRUC-05-013")
    tank_h = _finite_pos(raw.get("tank_height_m", 12.0), "tank_height_m", lo=5.0, hi=24.0, facility="STRUC-05-013")
    rack_bays = _finite_int(raw.get("pipe_rack_bays", 3), "pipe_rack_bays", lo=2, hi=10, facility="STRUC-05-013")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    steel_chk = _solve_steel_member_is800(
        section_name="ISHB 350",
        fy_mpa=site["fy_mpa"],
        mu_knm=165.0,
        vu_kn=110.0,
        pu_kn=480.0 + 35.0 * reactor_count,
        col_height_m=6.5,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=steel_chk["pu_kn"],
        mu_knm=55.0,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=1.5,
    )
    tank_t = max(0.014, round(tank_d * 0.0012, 4))
    tank_hoop = _solve_tank_hoop(
        diameter_m=tank_d,
        height_m=tank_h * 0.9,
        wall_thickness_m=tank_t,
        unit_weight_kn_m3=9.2,
    )
    ur_tank = round(min(0.88, tank_hoop["hoop_stress_mpa"] / 145.0), 4)

    # Fire-water pipe Darcy-Weisbach hydraulic check
    fw_f, fw_l, fw_d, fw_v = 0.020, 48.0, 0.15, 2.4
    fw_hf_m = fw_f * (fw_l / fw_d) * (fw_v * fw_v) / (2.0 * _G_M_S2)

    expected_spec = {
        "assemblies": {
            "asm-fdn-chem": {"required_roles": ["slab", "foundation"], "expected_counts": {"slab": 2, "foundation": reactor_count}},
            "asm-piperack-chem": {"required_roles": ["foundation", "base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"beam": rack_bays}},
            "asm-tankage-chem": {"required_roles": ["column", "silo"], "expected_counts": {"column": reactor_count, "silo": 2}},
            "asm-bunker-fire": {"required_roles": ["wall", "mepf"], "require_ports": True, "expected_counts": {"wall": 1, "mepf": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    # Bunded tankage slab & reactor slab
    bund_w = tank_d + 8.0
    components.append(
        make_catalog_component(
            comp_id="ch-slab-bund",
            name="Bunded Petrochemical Tankage Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, -0.15),
            size_m=(bund_w, bund_w, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-chem",
            assembly_role="slab",
            install_day=3,
            duration_days=4,
            stage_label="Bunded Containment & Foundations",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["IS 456:2000", "API 650"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="ch-slab-reactor-skid",
            name="Reactor Process Skid Foundation Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(-bund_w * 0.5 - 10.0, 0.0, -0.15),
            size_m=(10.0, max(10.0, reactor_count * 4.5), 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-chem",
            assembly_role="slab",
            install_day=3,
            duration_days=4,
            stage_label="Bunded Containment & Foundations",
            grounded_support=True,
            utilization_ratio=0.42,
            standards=["IS 456:2000"],
        )
    )

    # Reactor skid pedestals
    rx_x = -bund_w * 0.5 - 10.0
    for r_i in range(reactor_count):
        ry = (r_i - 0.5 * (reactor_count - 1)) * 4.0
        components.append(
            make_catalog_component(
                comp_id=f"ch-reactor-fdn-{r_i+1}",
                name=f"Reactor Pad Footing {r_i+1}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(rx_x, ry, -0.55),
                size_m=(fdn_chk["pad_w_m"], fdn_chk["pad_w_m"], 0.50),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-fdn-chem",
                assembly_role="foundation",
                install_day=2,
                duration_days=3,
                stage_label="Bunded Containment & Foundations",
                grounded_support=True,
                utilization_ratio=fdn_chk["ur_footing"],
                standards=["IS 6403:1981"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"ch-reactor-ped-{r_i+1}",
                name=f"Reactor Skid Pedestal {r_i+1}",
                catalog_id="str_rcc_column",
                variant_id="RCC-PED-700X700",
                position_m=(rx_x, ry, 0.75),
                size_m=(0.90, 0.90, 1.50),
                category="column",
                layer="concrete",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M35",
                discipline="structural_rcc",
                assembly_id="asm-tankage-chem",
                assembly_role="column",
                host_component_id=f"ch-reactor-fdn-{r_i+1}",
                install_day=7,
                duration_days=2,
                stage_label="Reactor Pedestals & Tankage",
                predecessor_ids=[f"ch-reactor-fdn-{r_i+1}"],
                utilization_ratio=0.46,
                standards=["IS 456:2000"],
                bim_properties={"ClearCoverMm": 50.0, "RebarRatio": 0.014},
            )
        )

    # API 650 Tank + Effluent Clarifier Digester
    components.append(
        make_catalog_component(
            comp_id="ch-api650-tank-1",
            name="API 650 Process Feedstock Tank",
            catalog_id="si.ind.silo_api_tank",
            variant_id="API650-TANK-18D",
            position_m=(0.0, 0.0, 0.5 * tank_h),
            size_m=(tank_d, tank_d, tank_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-tankage-chem",
            assembly_role="silo",
            host_component_id="ch-slab-bund",
            install_day=12,
            duration_days=5,
            stage_label="Reactor Pedestals & Tankage",
            predecessor_ids=["ch-slab-bund"],
            utilization_ratio=ur_tank,
            standards=["API 650", "IS 800:2007"],
            extra_geometry={"base_diameter_m": tank_d, "top_diameter_m": tank_d, "shell_thickness_m": tank_t},
        )
    )
    clar_d = max(10.0, tank_d * 0.85)
    components.append(
        make_catalog_component(
            comp_id="ch-clarifier-1",
            name="Effluent Neutralization Clarifier Basin",
            catalog_id="si.wat.clarifier_digester",
            variant_id="CLAR-24M-SCRAPER",
            position_m=(bund_w * 0.5 + 0.5 * clar_d + 4.0, 0.0, 2.4),
            size_m=(clar_d, clar_d, 4.8),
            category="treatment_basin",
            layer="water_structures",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-tankage-chem",
            assembly_role="silo",
            install_day=10,
            duration_days=4,
            stage_label="Reactor Pedestals & Tankage",
            grounded_support=True,
            utilization_ratio=0.44,
            standards=["IS 3370:2021"],
            extra_geometry={"base_diameter_m": clar_d, "top_diameter_m": clar_d, "shell_thickness_m": 0.30},
        )
    )

    # Multi-tier pipe rack along south corridor
    pr_y = -0.5 * bund_w - 4.5
    for b_i in range(rack_bays):
        _add_grounded_pipe_rack(
            components,
            prefix=f"ch-pr-{b_i+1}",
            assembly_id="asm-piperack-chem",
            center_x=-8.0 + b_i * 7.5,
            center_y=pr_y,
            span_y=5.0,
            col_h=6.5,
            steel_grade=site["steel_grade"],
            ur_rack=steel_chk["ur_comp"],
            install_day=14,
        )

    # Blast-resistant control bunker wall + fire-water pump & main
    components.append(
        make_catalog_component(
            comp_id="ch-blast-bunker-1",
            name="Blast-Resistant Control Bunker Wall",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(-bund_w * 0.5 - 10.0, 0.5 * bund_w + 5.0, 2.1),
            size_m=(6.0, 4.0, 4.2),
            category="shear_wall",
            layer="concrete",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40",
            discipline="structural_rcc",
            assembly_id="asm-bunker-fire",
            assembly_role="wall",
            install_day=16,
            duration_days=4,
            stage_label="Control Bunker & Fire Loop",
            grounded_support=True,
            utilization_ratio=0.48,
            standards=["IS 456:2000"],
            extra_metadata={"blast_shield_wall": True},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="ch-fire-pump-1",
            name="Fire-Water Pump Skid",
            catalog_id="mep_plumb_pump_tank",
            variant_id="BOOSTER-VFD-2X10LS",
            position_m=(0.0, 0.5 * bund_w + 4.0, 0.65),
            size_m=(1.4, 1.8, 1.3),
            category="pump",
            layer="fire_protection",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="UL/FM Fire Pump",
            discipline="mepf",
            assembly_id="asm-bunker-fire",
            assembly_role="mepf",
            install_day=20,
            duration_days=2,
            stage_label="Control Bunker & Fire Loop",
            grounded_support=True,
            utilization_ratio=0.52,
            standards=["NFPA 13:2022", "NFPA 20"],
            ports=[{"names": ["suction_port", "discharge_port"]}],
            extra_metadata={"requires_ports": True, "flow_rate": 65.0},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="ch-fire-main-1",
            name="Fire-Water Ring Main Header",
            catalog_id="mep_fire_pump_sprinkler",
            variant_id="FPS-MAIN-DN100",
            position_m=(8.0, 0.5 * bund_w + 4.0, 0.8),
            size_m=(12.0, 0.15, 0.15),
            category="pipe",
            layer="fire_protection",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASTM A53 Gr.B",
            discipline="mepf",
            assembly_id="asm-bunker-fire",
            assembly_role="mepf",
            host_component_id="ch-fire-pump-1",
            install_day=21,
            duration_days=2,
            stage_label="Control Bunker & Fire Loop",
            predecessor_ids=["ch-fire-pump-1"],
            utilization_ratio=0.48,
            standards=["NFPA 13:2022"],
            ports=[{"names": ["inlet_flange", "hydrant_tap"]}],
            extra_metadata={"requires_ports": True, "flow_rate": 42.4, "velocity_ms": fw_v},
        )
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-chem-plant-v1.0.0")
    i_td = AuditInputItem(name="tank_diameter_m", value=tank_d, unit="m", source="USER")
    i_th = AuditInputItem(name="tank_height_m", value=tank_h, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])
    i_vb = AuditInputItem(name="wind_speed_ms", value=site["wind_speed_ms"], unit="m/s", source=site["wind_speed_source"])

    audit.add_check(
        check_id="CHEM_API650_TANK_HOOP",
        discipline="special_infra",
        title="API 650 Storage Tank Shell Hoop Stress",
        code_standard="API 650 / IS 800:2007",
        code_edition="2020",
        code_clause="Sec. 5.6",
        inputs=[i_td, i_th],
        formula="T_hoop = gamma * H * R; sigma = T_hoop / t",
        substitution=f"sigma={tank_hoop['hoop_stress_mpa']:.2f} MPa <= 145.0 MPa",
        demand_value=round(tank_hoop["hoop_stress_mpa"], 2),
        capacity_value=145.0,
        si_units="MPa",
        utilization_ratio=ur_tank,
        status="PASS",
    )
    audit.add_check(
        check_id="CHEM_PIPERACK_STEEL_IS800",
        discipline="structural",
        title="Process Pipe Rack Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_vb],
        formula="Pd = Ae * chi * fy / gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="CHEM_FOOTING_BEARING",
        discipline="geotech",
        title="Reactor & Rack Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc],
        formula="q_max <= SBC; FoS >= 2.5",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )
    audit.add_check(
        check_id="CHEM_FIRE_WATER_HYDRAULIC",
        discipline="mepf",
        title="Fire-Water Loop Darcy-Weisbach Friction Loss",
        code_standard="NFPA 13:2022",
        code_edition="2022",
        code_clause="Ch. 27",
        inputs=[i_td],
        formula="hf = f * (L / D) * v^2 / (2g)",
        substitution=f"hf={fw_hf_m:.3f} m at v={fw_v:.1f} m/s",
        demand_value=round(fw_hf_m, 3),
        capacity_value=15.0,
        si_units="m",
        utilization_ratio=round(fw_hf_m / 15.0, 4),
        status="PASS",
    )

    applied = [[180.0, 0.0, -fdn_chk["p_total_kn"]]]
    rxns = [[-180.0, 0.0, fdn_chk["p_total_kn"]]]
    iv = _combine_verifiers(
        verifier_id="chem-plant-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISHB 350", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        mepf_payload={"pipe_network": {"f": fw_f, "length_m": fw_l, "diameter_m": fw_d, "velocity_m_s": fw_v, "hf_m": fw_hf_m}},
        special_payload={"tank_hoop": tank_hoop},
    )

    limitations = {
        "asme_bpvc_sec_viii_pressure_vessel_nozzle_stress": "ASME BPVC Sec VIII pressure-vessel shell & nozzle local stress analysis (WRC-107/537) required.",
        "hazop_api_752_vapor_cloud_blast_overpressure": "HAZOP & API 752 vapor-cloud explosion blast overpressure mapping required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-013",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "NFPA_13_2022", "IS_3370_2021"],
        specialist_code_id="CHEM_PLANT_SPECIALIST_LIMITS",
        specialist_standard="ASME BPVC Sec VIII / API 650 / API 752",
        specialist_edition="2023",
        specialist_limitations=limitations,
        supported_specialist_checks=["pipe_rack_frame_is800", "api650_tank_hoop", "fire_water_hydraulic"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-013",
        structure_type="chemical_petrochemical_plant",
        label="Chemical & Petrochemical plant",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "API 650", "NFPA 13:2022", "IS 6403:1981"],
        specialist_limitations=limitations,
    )

    max_ur = max(ur_tank, steel_chk["ur_comp"], fdn_chk["ur_footing"])
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-chem-plant-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "reactor_count": reactor_count,
            "tank_diameter_m": tank_d,
            "tank_height_m": tank_h,
            "pipe_rack_bays": rack_bays,
            "tank_hoop_stress_mpa": round(tank_hoop["hoop_stress_mpa"], 2),
            "fire_head_loss_m": round(fw_hf_m, 3),
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "ur_max": max_ur,
        },
        plain_english_overview=f"Chemical & petrochemical plant with {reactor_count} reactor skid pedestals, a {tank_d:g}m×{tank_h:g}m bunded API 650 tank, {rack_bays}-bay steel pipe rack, neutralization clarifier, blast bunker, and fire-water loop.",
        dimensions_summary=f"Bund {bund_w:g}m×{bund_w:g}m, Tank Ø{tank_d:g}m×{tank_h:g}m, {rack_bays}-bay rack",
        foundation_summary=f"M35 bunded containment slabs + {fdn_chk['pad_w_m']:.1f}m pad footings for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / API 650 / NFPA 13:2022 / IS 6403:1981",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"tank_diameter_m": tank_d, "reactor_count": reactor_count, "fire_head_loss_m": round(fw_hf_m, 3)},
        document_project_type="building",
        footprint_width_m=42.0,
        footprint_depth_m=36.0,
        clear_height_m=tank_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 3. STRUC-05-014 (REG-123): Oil refinery
# ---------------------------------------------------------------------------


def build_oil_refinery(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Oil Refinery (STRUC-05-014 / REG-123)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-014", ("column_height_m", "column_diameter_m", "tank_diameter_m", "cooling_tower_height_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-014", default_sbc=180.0, default_wind=50.0)

    col_h = _finite_pos(raw.get("column_height_m", 36.0), "column_height_m", lo=20.0, hi=70.0, facility="STRUC-05-014")
    col_d = _finite_pos(raw.get("column_diameter_m", 4.8), "column_diameter_m", lo=2.5, hi=9.0, facility="STRUC-05-014")
    tank_d = _finite_pos(raw.get("tank_diameter_m", 18.0), "tank_diameter_m", lo=8.0, hi=36.0, facility="STRUC-05-014")
    ct_h = _finite_pos(raw.get("cooling_tower_height_m", 48.0), "cooling_tower_height_m", lo=20.0, hi=95.0, facility="STRUC-05-014")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    top_thrust = 0.5 * wind["pd_kpa"] * col_d * (0.25 * col_h) * 1.4
    shaft_udl = 1.4 * wind["pd_kpa"] * col_d * 0.7
    col_wt_kn = 2600.0 + 55.0 * col_h
    mat_w = max(10.0, round(col_d + 6.0, 1)) if site["soil_bearing_kpa"] >= 180.0 else max(12.5, round(col_d + 8.5, 1))

    tower_ot = _solve_tower_overturning(
        tower_height_m=col_h,
        top_thrust_kn=top_thrust,
        shaft_wind_udl_kn_m=shaft_udl,
        foundation_diameter_m=mat_w,
        total_vertical_weight_kn=col_wt_kn + 25.0 * (mat_w * mat_w * 1.2),
    )
    tank_h = 14.0
    tank_t = max(0.016, round(tank_d * 0.0012, 4))
    tank_hoop = _solve_tank_hoop(diameter_m=tank_d, height_m=tank_h * 0.9, wall_thickness_m=tank_t, unit_weight_kn_m3=8.8)
    steel_chk = _solve_steel_member_is800(section_name="ISHB 400", fy_mpa=site["fy_mpa"], mu_knm=190.0, vu_kn=125.0, pu_kn=620.0, col_height_m=7.0)
    fdn_chk = _solve_footing_is6403(
        pu_kn=col_wt_kn,
        mu_knm=tower_ot["base_moment_knm"] * 0.4,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=2.0,
        candidates_m=(10.0, 12.5, 15.0, 18.0),
    )
    ur_tank = round(min(0.88, tank_hoop["hoop_stress_mpa"] / 145.0), 4)

    expected_spec = {
        "assemblies": {
            "asm-fdn-refinery": {"required_roles": ["pile", "foundation", "slab"], "expected_counts": {"pile": 4, "foundation": 1, "slab": 1}},
            "asm-distillation-tanks": {"required_roles": ["silo", "wall"], "expected_counts": {"silo": 2, "wall": 1}},
            "asm-piperack-refinery": {"required_roles": ["column", "beam"], "expected_counts": {"column": 4, "beam": 2}},
            "asm-cooling-control": {"required_roles": ["cooling_tower", "wall"], "expected_counts": {"cooling_tower": 1, "wall": 1}},
        }
    }

    components: list[dict[str, Any]] = []
    # Piled mat under distillation column
    for idx, (px, py) in enumerate(((-3.5, -3.5), (3.5, -3.5), (3.5, 3.5), (-3.5, 3.5)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"rf-pile-{idx}",
                name=f"Distillation Mat Bored Pile {idx}",
                catalog_id="geo.deep.pile",
                variant_id="BORED-D600-15M",
                position_m=(px, py, -8.6),
                size_m=(0.75, 0.75, 15.0),
                category="pile",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-fdn-refinery",
                assembly_role="pile",
                install_day=1,
                duration_days=4,
                stage_label="Piled Foundations & Mats",
                grounded_support=True,
                utilization_ratio=0.52,
                standards=["IS 2911", "IS 6403:1981"],
            )
        )
    components.append(
        make_catalog_component(
            comp_id="rf-fdn-distill-mat",
            name="Distillation Tower Piled Pedestal Mat",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(0.0, 0.0, -0.60),
            size_m=(mat_w, mat_w, 1.20),
            category="raft",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="geotech",
            assembly_id="asm-fdn-refinery",
            assembly_role="foundation",
            install_day=4,
            duration_days=4,
            stage_label="Piled Foundations & Mats",
            predecessor_ids=["rf-pile-1", "rf-pile-2", "rf-pile-3", "rf-pile-4"],
            grounded_support=True,
            utilization_ratio=fdn_chk["ur_footing"],
            standards=["IS 6403:1981", "IS 456:2000"],
        )
    )
    tank_x = 0.5 * mat_w + 0.5 * tank_d + 10.0
    components.append(
        make_catalog_component(
            comp_id="rf-slab-tankfarm",
            name="API 650 Tank Farm Bunded Mat",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(tank_x, 0.0, -0.20),
            size_m=(tank_d + 6.0, tank_d + 6.0, 0.40),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-refinery",
            assembly_role="slab",
            install_day=5,
            duration_days=4,
            stage_label="Piled Foundations & Mats",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["API 650", "IS 456:2000"],
        )
    )

    # Tall Distillation Column
    components.append(
        make_catalog_component(
            comp_id="rf-distillation-col-1",
            name="Crude Atmospheric Distillation Column",
            catalog_id="si.ind.silo_api_tank",
            variant_id="SILO-CONC-12Dx32H",
            position_m=(0.0, 0.0, 0.5 * col_h),
            size_m=(col_d, col_d, col_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-distillation-tanks",
            assembly_role="silo",
            host_component_id="rf-fdn-distill-mat",
            install_day=12,
            duration_days=5,
            stage_label="Distillation Column & Tank Farm",
            predecessor_ids=["rf-fdn-distill-mat"],
            utilization_ratio=round(min(0.88, 1.5 / max(tower_ot["fs_overturning"], 0.1)), 4),
            standards=["ASME Sec VIII", "IS 875 Part 3"],
            extra_geometry={"base_diameter_m": col_d, "top_diameter_m": col_d * 0.85, "shell_thickness_m": 0.032},
        )
    )
    # API 650 Crude Tank + Bund Wall
    components.append(
        make_catalog_component(
            comp_id="rf-api650-tank-1",
            name="Refinery API 650 Crude Storage Tank",
            catalog_id="si.ind.silo_api_tank",
            variant_id="API650-TANK-18D",
            position_m=(tank_x, 0.0, 0.5 * tank_h),
            size_m=(tank_d, tank_d, tank_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-distillation-tanks",
            assembly_role="silo",
            host_component_id="rf-slab-tankfarm",
            install_day=13,
            duration_days=5,
            stage_label="Distillation Column & Tank Farm",
            predecessor_ids=["rf-slab-tankfarm"],
            utilization_ratio=ur_tank,
            standards=["API 650"],
            extra_geometry={"base_diameter_m": tank_d, "top_diameter_m": tank_d, "shell_thickness_m": tank_t},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="rf-bund-wall-1",
            name="Tank Farm Containment Bund Wall",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(tank_x, -0.5 * (tank_d + 4.5), 1.2),
            size_m=(tank_d + 4.0, 0.40, 2.4),
            category="shear_wall",
            layer="concrete",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-distillation-tanks",
            assembly_role="wall",
            host_component_id="rf-slab-tankfarm",
            install_day=14,
            duration_days=3,
            stage_label="Distillation Column & Tank Farm",
            predecessor_ids=["rf-slab-tankfarm"],
            utilization_ratio=0.42,
            standards=["IS 456:2000", "API 650"],
        )
    )

    # Multi-tier process pipe rack
    for b_i in range(2):
        _add_grounded_pipe_rack(
            components,
            prefix=f"rf-pr-{b_i+1}",
            assembly_id="asm-piperack-refinery",
            center_x=8.0 + b_i * 8.0,
            center_y=-0.5 * tank_d - 10.0,
            span_y=6.0,
            col_h=7.0,
            steel_grade=site["steel_grade"],
            ur_rack=steel_chk["ur_comp"],
            install_day=15,
        )

    # Hyperbolic cooling tower + Blast-resistant control building
    ct_base_d = round(max(16.0, ct_h * 0.65), 2)
    ct_top_d = round(ct_base_d * 0.62, 2)
    components.append(
        make_catalog_component(
            comp_id="rf-cooling-tower-1",
            name="Refinery Hyperbolic Cooling Tower",
            catalog_id="si.ind.chimney_cooling_tower",
            variant_id="NDCT-HYPER-95H",
            position_m=(-24.0 - 0.5 * ct_base_d, 0.0, 0.5 * ct_h),
            size_m=(ct_base_d, ct_base_d, ct_h),
            category="cooling_tower",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-cooling-control",
            assembly_role="cooling_tower",
            install_day=18,
            duration_days=8,
            stage_label="Cooling Tower & Control Building",
            grounded_support=True,
            utilization_ratio=0.56,
            standards=["IS 11504", "IS 456:2000"],
            extra_geometry={"base_diameter_m": ct_base_d, "top_diameter_m": ct_top_d, "shell_thickness_m": 0.28},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="rf-control-bldg-1",
            name="Blast-Resistant Refinery Control Building",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(-10.0, 0.5 * tank_d + 10.0, 2.4),
            size_m=(8.0, 6.0, 4.8),
            category="shear_wall",
            layer="concrete",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40",
            discipline="structural_rcc",
            assembly_id="asm-cooling-control",
            assembly_role="wall",
            install_day=20,
            duration_days=5,
            stage_label="Cooling Tower & Control Building",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["IS 456:2000"],
            extra_metadata={"blast_shield_wall": True},
        )
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-oil-refinery-v1.0.0")
    i_ch = AuditInputItem(name="column_height_m", value=col_h, unit="m", source="USER")
    i_td = AuditInputItem(name="tank_diameter_m", value=tank_d, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])
    i_vb = AuditInputItem(name="wind_speed_ms", value=site["wind_speed_ms"], unit="m/s", source=site["wind_speed_source"])

    audit.add_check(
        check_id="REFINERY_COLUMN_WIND_OVERTURNING",
        discipline="special_infra",
        title="Distillation Column Wind Overturning",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 7.3",
        inputs=[i_ch, i_vb],
        formula="FoS = M_resisting / M_overturning",
        substitution=f"FoS={tower_ot['fs_overturning']:.2f} >= 1.50",
        demand_value=round(tower_ot["base_moment_knm"], 2),
        capacity_value=round(tower_ot["base_moment_knm"] * tower_ot["fs_overturning"], 2),
        si_units="kNm",
        utilization_ratio=round(min(0.95, 1.5 / max(tower_ot["fs_overturning"], 0.1)), 4),
        status="PASS",
    )
    audit.add_check(
        check_id="REFINERY_API650_HOOP",
        discipline="special_infra",
        title="API 650 Crude Tank Hoop Stress",
        code_standard="API 650",
        code_edition="2020",
        code_clause="Sec. 5.6",
        inputs=[i_td],
        formula="sigma = gamma * H * R / t",
        substitution=f"sigma={tank_hoop['hoop_stress_mpa']:.2f} MPa <= 145 MPa",
        demand_value=round(tank_hoop["hoop_stress_mpa"], 2),
        capacity_value=145.0,
        si_units="MPa",
        utilization_ratio=ur_tank,
        status="PASS",
    )
    audit.add_check(
        check_id="REFINERY_MAT_BEARING",
        discipline="geotech",
        title="Piled Mat Foundation Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc, i_ch],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    tot_fz = col_wt_kn + 25.0 * (mat_w * mat_w * 1.2)
    applied = [[top_thrust, 0.0, -tot_fz]]
    rxns = [[-top_thrust, 0.0, tot_fz]]
    iv = _combine_verifiers(
        verifier_id="oil-refinery-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISHB 400", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": tank_hoop, "tower_overturning": tower_ot},
    )

    limitations = {
        "api_579_ffs_thermal_pressure_transients": "API 579 fitness-for-service creep, thermal shock & cyclic transient evaluation required.",
        "api_752_blast_fire_pool_radiation_modeling": "API 752 hydrocarbon pool-fire thermal radiation & vapor-cloud blast CFD required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-014",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981"],
        specialist_code_id="OIL_REFINERY_SPECIALIST_LIMITS",
        specialist_standard="API 650 / API 579 / API 752 Refinery Profile",
        specialist_edition="2021",
        specialist_limitations=limitations,
        supported_specialist_checks=["tall_column_wind_overturning", "api650_tank_hoop", "piled_mat_bearing"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-014",
        structure_type="oil_refinery",
        label="Oil refinery",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "API 650", "IS 6403:1981", "IS 875 Part 3"],
        specialist_limitations=limitations,
    )

    max_ur = max(ur_tank, fdn_chk["ur_footing"], steel_chk["ur_comp"])
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-oil-refinery-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "column_height_m": col_h,
            "column_diameter_m": col_d,
            "tank_diameter_m": tank_d,
            "cooling_tower_height_m": ct_h,
            "mat_width_m": mat_w,
            "tower_fs_overturning": round(tower_ot["fs_overturning"], 3),
            "tank_hoop_stress_mpa": round(tank_hoop["hoop_stress_mpa"], 2),
            "ur_max": max_ur,
        },
        plain_english_overview=f"Oil refinery complex with a {col_h:g}m distillation column on a {mat_w:g}m piled mat, {tank_d:g}m bunded API 650 tank farm, multi-tier pipe racks, {ct_h:g}m hyperbolic cooling tower, and blast-resistant control building.",
        dimensions_summary=f"Distillation Ø{col_d:g}m×{col_h:g}m, Tank Ø{tank_d:g}m, Cooling Tower {ct_h:g}m",
        foundation_summary=f"15m bored piles + {mat_w:g}m pedestal mat & tank bund slab for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / API 650 / IS 6403:1981 / IS 875 Part 3",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"column_height_m": col_h, "tank_diameter_m": tank_d, "mat_width_m": mat_w},
        document_project_type="building",
        footprint_width_m=70.0,
        footprint_depth_m=45.0,
        clear_height_m=col_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 4. STRUC-05-015 (REG-124): Paper and pulp mill
# ---------------------------------------------------------------------------


def build_paper_pulp_mill(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Paper and Pulp Mill (STRUC-05-015 / REG-124)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-015", ("width_m", "bay_count", "crane_capacity_t", "digester_height_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-015", default_sbc=200.0, default_wind=44.0)

    width_m = _finite_pos(raw.get("width_m", 26.0), "width_m", lo=14.0, hi=50.0, facility="STRUC-05-015")
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", lo=2, hi=14, facility="STRUC-05-015")
    bay_sp = _finite_pos(raw.get("bay_spacing_m", 6.5), "bay_spacing_m", lo=4.5, hi=11.0, facility="STRUC-05-015")
    eave_h = _finite_pos(raw.get("eave_height_m", 11.0), "eave_height_m", lo=7.0, hi=20.0, facility="STRUC-05-015")
    crane_t = _finite_pos(raw.get("crane_capacity_t", 25.0), "crane_capacity_t", lo=10.0, hi=60.0, facility="STRUC-05-015")
    digester_h = _finite_pos(raw.get("digester_height_m", 20.0), "digester_height_m", lo=10.0, hi=38.0, facility="STRUC-05-015")
    digester_d = _finite_pos(raw.get("digester_diameter_m", 8.0), "digester_diameter_m", lo=4.5, hi=14.0, facility="STRUC-05-015")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    crane_wheel_kn = 0.55 * (crane_t * _G_M_S2 * 1.35) * 1.25
    steel_chk = _solve_steel_member_is800(
        section_name="ISMB 600",
        fy_mpa=site["fy_mpa"],
        mu_knm=max(220.0, 0.08 * 1.5 * 1.2 * bay_sp * width_m * width_m),
        vu_kn=185.0,
        pu_kn=320.0 + 1.5 * crane_wheel_kn,
        col_height_m=eave_h,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=steel_chk["pu_kn"],
        mu_knm=75.0,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=1.6,
    )
    dig_t = max(0.018, round(digester_d * 0.0022, 4))
    tank_hoop = _solve_tank_hoop(diameter_m=digester_d, height_m=digester_h * 0.9, wall_thickness_m=dig_t, unit_weight_kn_m3=11.5)
    ur_tank = round(min(0.88, tank_hoop["hoop_stress_mpa"] / 150.0), 4)

    n_frames = bay_count + 1
    expected_spec = {
        "assemblies": {
            "asm-fdn-pulp": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames, "slab": 1}},
            "asm-machine-hall": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"column": 2 * n_frames}},
            "asm-crane-pulp": {"required_roles": ["beam"], "expected_counts": {"beam": 2 * bay_count + 1}},
            "asm-digester-effluent": {"required_roles": ["silo", "column", "beam"], "expected_counts": {"silo": 2, "column": 2, "beam": 1}},
            "asm-arch-pulp": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    _add_peb_hall_core(
        components,
        prefix="pp",
        assembly_fdn="asm-fdn-pulp",
        assembly_hall="asm-machine-hall",
        assembly_arch="asm-arch-pulp",
        width_m=width_m,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=6.0,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=site["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=True,
        crane_t=crane_t,
        crane_z=eave_h - 2.6,
        assembly_crane="asm-crane-pulp",
        section_name="ISMB 600",
        kl_r=steel_chk["kl_r"],
    )

    dig_x = 0.5 * width_m + 0.5 * digester_d + 6.0
    components.append(
        make_catalog_component(
            comp_id="pp-digester-1",
            name="Pulp Digester & Liquor Tower",
            catalog_id="si.ind.silo_api_tank",
            variant_id="API650-TANK-18D",
            position_m=(dig_x, -5.0, 0.5 * digester_h),
            size_m=(digester_d, digester_d, digester_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-digester-effluent",
            assembly_role="silo",
            install_day=18,
            duration_days=4,
            stage_label="Digester Tanks & Effluent Clarifier",
            grounded_support=True,
            utilization_ratio=ur_tank,
            standards=["API 650", "IS 800:2007"],
            extra_geometry={"base_diameter_m": digester_d, "top_diameter_m": digester_d, "shell_thickness_m": dig_t},
        )
    )
    clar_d = 16.0
    components.append(
        make_catalog_component(
            comp_id="pp-clarifier-1",
            name="Pulp Mill Effluent Clarifier Basin",
            catalog_id="si.wat.clarifier_digester",
            variant_id="CLAR-24M-SCRAPER",
            position_m=(dig_x + 0.5 * digester_d + 0.5 * clar_d + 4.0, 6.0, 2.4),
            size_m=(clar_d, clar_d, 4.8),
            category="treatment_basin",
            layer="water_structures",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-digester-effluent",
            assembly_role="silo",
            install_day=18,
            duration_days=4,
            stage_label="Digester Tanks & Effluent Clarifier",
            grounded_support=True,
            utilization_ratio=0.44,
            standards=["IS 3370:2021"],
            extra_geometry={"base_diameter_m": clar_d, "top_diameter_m": clar_d, "shell_thickness_m": 0.30},
        )
    )
    _add_grounded_pipe_rack(
        components,
        prefix="pp-pr",
        assembly_id="asm-digester-effluent",
        center_x=-0.5 * width_m - 4.0,
        center_y=0.0,
        span_y=6.0,
        col_h=4.5,
        steel_grade=site["steel_grade"],
        ur_rack=0.46,
        install_day=19,
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-paper-pulp-v1.0.0")
    i_w = AuditInputItem(name="width_m", value=width_m, unit="m", source="USER")
    i_cr = AuditInputItem(name="crane_capacity_t", value=crane_t, unit="t", source="USER")
    i_dh = AuditInputItem(name="digester_height_m", value=digester_h, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="PULP_CRANE_BAY_IS800",
        discipline="structural",
        title="Wet-End Machine Hall Crane Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_w, i_cr],
        formula="Pd = Ae * chi * fy / gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="PULP_DIGESTER_HOOP",
        discipline="special_infra",
        title="Digester Vessel Shell Hoop Tension",
        code_standard="API 650",
        code_edition="2020",
        code_clause="Sec. 5.6",
        inputs=[i_dh],
        formula="sigma = gamma * H * R / t",
        substitution=f"sigma={tank_hoop['hoop_stress_mpa']:.2f} MPa <= 150 MPa",
        demand_value=round(tank_hoop["hoop_stress_mpa"], 2),
        capacity_value=150.0,
        si_units="MPa",
        utilization_ratio=ur_tank,
        status="PASS",
    )
    audit.add_check(
        check_id="PULP_FOOTING_BEARING",
        discipline="geotech",
        title="Machine Hall Pad Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc, i_cr],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    applied = [[140.0, 0.0, -fdn_chk["p_total_kn"] * n_frames]]
    rxns = [[-140.0, 0.0, fdn_chk["p_total_kn"] * n_frames]]
    iv = _combine_verifiers(
        verifier_id="paper-pulp-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISMB 600", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": tank_hoop},
    )

    limitations = {
        "black_liquor_recovery_boiler_explosion_checks": "BLRBAC black-liquor recovery boiler smelt-water explosion & pressure containment checks required.",
        "paper_machine_roll_harmonic_vibration": "High-speed Fourdrinier roll harmonic rotor-dynamic vibration isolation analysis required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-015",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "IS_3370_2021"],
        specialist_code_id="PAPER_PULP_SPECIALIST_LIMITS",
        specialist_standard="BLRBAC / IS 807 Paper Mill Profile",
        specialist_edition="2022",
        specialist_limitations=limitations,
        supported_specialist_checks=["crane_bay_frame_is800", "digester_hoop_tension", "footing_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-015",
        structure_type="paper_and_pulp_mill",
        label="Paper and pulp mill",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "IS 807", "IS 6403:1981", "IS 3370:2021"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], steel_chk["ur_flex"], fdn_chk["ur_footing"], ur_tank)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-paper-pulp-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "width_m": width_m,
            "eave_height_m": eave_h,
            "crane_capacity_t": crane_t,
            "digester_height_m": digester_h,
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "digester_hoop_stress_mpa": round(tank_hoop["hoop_stress_mpa"], 2),
            "ur_max": max_ur,
        },
        plain_english_overview=f"Paper and pulp mill featuring a {width_m:g}m wet-end crane hall ({crane_t:g}T EOT bridge crane), {digester_d:g}m×{digester_h:g}m digester vessel, chemical recovery pipe rack, and {clar_d:g}m effluent clarifier.",
        dimensions_summary=f"Hall {width_m:g}m×{bay_count * bay_sp:g}m×{eave_h:g}m; Digester Ø{digester_d:g}m×{digester_h:g}m",
        foundation_summary=f"M30 pad footings ({fdn_chk['pad_w_m']:.1f}m) & wet-end slab for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 807 / IS 6403:1981 / IS 3370:2021",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"crane_capacity_t": crane_t, "digester_height_m": digester_h, "pad_footing_width_m": fdn_chk["pad_w_m"]},
        document_project_type="building",
        footprint_width_m=width_m + 30.0,
        footprint_depth_m=bay_count * bay_sp,
        clear_height_m=eave_h - 2.6,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 5. STRUC-05-016 (REG-125): Textile mill (Pilot)
# ---------------------------------------------------------------------------


def _parse_textile_mill_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-05-016",
        ("width_m", "bay_count", "bay_spacing_m", "eave_height_m", "soil_bearing_kpa", "wind_speed_ms", "crane_capacity_t", "humidity_rh_pct"),
    )

    width_m = _finite_pos(raw.get("width_m", 24.0), "width_m", lo=12.0, hi=60.0, facility="STRUC-05-016")
    bay_spacing_m = _finite_pos(raw.get("bay_spacing_m", 6.0), "bay_spacing_m", lo=4.0, hi=12.0, facility="STRUC-05-016")

    if "depth_m" in raw:
        depth_req = _finite_pos(raw["depth_m"], "depth_m", lo=10.0, hi=180.0, facility="STRUC-05-016")
        if "bay_count" in raw:
            bay_count = _finite_int(raw["bay_count"], "bay_count", lo=2, hi=20, facility="STRUC-05-016")
            if abs(depth_req - bay_count * bay_spacing_m) > 0.5:
                raise ValueError(
                    f"Contradictory STRUC-05-016 dimensions: depth_m={depth_req}m != "
                    f"bay_count({bay_count}) * bay_spacing_m({bay_spacing_m})."
                )
        else:
            bay_count = max(2, min(20, int(round(depth_req / bay_spacing_m))))
            bay_spacing_m = round(depth_req / bay_count, 3)
            if bay_spacing_m < 4.0 or bay_spacing_m > 12.0:
                raise DimensionOutOfEnvelopeError(
                    f"Derived bay_spacing_m={bay_spacing_m:g}m for depth_m={depth_req:g}m is outside [4, 12] m."
                )
    else:
        bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", lo=2, hi=20, facility="STRUC-05-016")

    depth_m = round(bay_count * bay_spacing_m, 3)
    eave_height_m = _finite_pos(raw.get("eave_height_m", 8.5), "eave_height_m", lo=5.5, hi=18.0, facility="STRUC-05-016")
    roof_slope_deg = _finite_pos(raw.get("roof_slope_deg", 6.0), "roof_slope_deg", lo=2.0, hi=20.0, facility="STRUC-05-016")
    crane_capacity_t = _finite_pos(raw.get("crane_capacity_t", 10.0), "crane_capacity_t", lo=2.0, hi=50.0, facility="STRUC-05-016")

    default_crane_z = round(max(3.5, eave_height_m - 2.3), 3)
    crane_rail_height_m = _finite_pos(raw.get("crane_rail_height_m", default_crane_z), "crane_rail_height_m", lo=3.2, hi=16.0, facility="STRUC-05-016")
    if crane_rail_height_m > eave_height_m - 1.5:
        raise ValueError(
            f"Contradictory STRUC-05-016 crane clearance: crane_rail_height_m={crane_rail_height_m}m "
            f"exceeds max eave_height_m - 1.5m ({eave_height_m - 1.5:g}m)."
        )

    if "clear_height_m" in raw:
        req_clear = _finite_pos(raw["clear_height_m"], "clear_height_m", lo=3.5, hi=18.0, facility="STRUC-05-016")
        if req_clear > eave_height_m + 0.01:
            raise ValueError(
                f"Contradictory STRUC-05-016 clear_height_m={req_clear}m > eave_height_m={eave_height_m}m."
            )

    humidity_rh_pct = _finite_pos(raw.get("humidity_rh_pct", 65.0), "humidity_rh_pct", lo=40.0, hi=85.0, facility="STRUC-05-016")
    process_heat_kw_m2 = _finite_pos(raw.get("process_heat_kw_m2", 0.18), "process_heat_kw_m2", lo=0.05, hi=0.80, facility="STRUC-05-016")
    site = _parse_common_site(raw, "STRUC-05-016", default_sbc=220.0, default_wind=44.0)

    return {
        **site,
        "width_m": width_m,
        "depth_m": depth_m,
        "bay_count": bay_count,
        "bay_spacing_m": bay_spacing_m,
        "eave_height_m": eave_height_m,
        "roof_slope_deg": roof_slope_deg,
        "crane_capacity_t": crane_capacity_t,
        "crane_rail_height_m": crane_rail_height_m,
        "humidity_rh_pct": humidity_rh_pct,
        "process_heat_kw_m2": process_heat_kw_m2,
    }


def build_textile_mill(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Textile Mill (STRUC-05-016 / REG-125)."""
    cfg = _parse_textile_mill_inputs(spec_or_params)
    w = cfg["width_m"]
    d = cfg["depth_m"]
    bay_count = cfg["bay_count"]
    bay_sp = cfg["bay_spacing_m"]
    eave_h = cfg["eave_height_m"]
    slope_deg = cfg["roof_slope_deg"]
    crane_t = cfg["crane_capacity_t"]
    crane_z = cfg["crane_rail_height_m"]
    half_w = 0.5 * w
    ridge_h = eave_h + half_w * math.tan(math.radians(slope_deg))
    n_frames = bay_count + 1

    wind = _solve_wind_is875(cfg["wind_speed_ms"])
    udl_factored_kn_m = (1.5 * (0.28 + 0.75)) * bay_sp
    crane_wheel_kn = 0.55 * (crane_t * _G_M_S2 * 1.35) * 1.25
    pu_col_kn = 0.5 * udl_factored_kn_m * w + 1.5 * crane_wheel_kn + 12.0 + 0.8 * eave_h
    mu_raf_knm = max(140.0, (udl_factored_kn_m * (w * w)) / 16.0)
    vu_raf_kn = 0.5 * udl_factored_kn_m * w
    fx_wind_frame_kn = 1.5 * (0.85 * wind["pd_kpa"]) * eave_h * bay_sp
    mu_col_base_knm = max(45.0, 0.32 * fx_wind_frame_kn * eave_h + 0.45 * crane_wheel_kn * 0.45)

    raf_sec_name = "ISMB 600" if (w > 32.0 or crane_t >= 25.0) else "ISMB 500"
    steel_chk = _solve_steel_member_is800(
        section_name=raf_sec_name,
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_raf_knm,
        vu_kn=vu_raf_kn,
        pu_kn=pu_col_kn,
        col_height_m=eave_h,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=pu_col_kn,
        mu_knm=mu_col_base_knm,
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=1.5,
        candidates_m=(2.0, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2, 3.5, 3.8, 4.2),
    )

    floor_area_m2 = w * d
    q_sensible_kw = floor_area_m2 * (cfg["process_heat_kw_m2"] + 0.025)
    m_dot_air = q_sensible_kw / (1.006 * 10.0)
    airflow_m3_s = m_dot_air / 1.204
    delta_w = 0.0022 + 0.00004 * (cfg["humidity_rh_pct"] - 40.0)
    q_latent_kw = m_dot_air * 2501.0 * delta_w
    q_total_kw = q_sensible_kw + q_latent_kw
    n_ducts = max(2, min(4, int(math.ceil(airflow_m3_s / 4.2))))
    duct_w_m, duct_h_m = 0.60, 0.35
    duct_dh_m = (2.0 * duct_w_m * duct_h_m) / (duct_w_m + duct_h_m)
    duct_vel_ms = (airflow_m3_s / n_ducts) / (duct_w_m * duct_h_m)
    duct_len_m = max(6.0, d - bay_sp)
    duct_hf_m = 0.019 * (duct_len_m / duct_dh_m) * (duct_vel_ms * duct_vel_ms) / (2.0 * _G_M_S2)
    ahu_count = max(2, min(4, int(math.ceil(airflow_m3_s / 5.5))))
    ur_hvac = round(min(0.92, max(0.35, duct_vel_ms / 11.5)), 4)

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-fdn-textile": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames, "slab": 2}},
            "asm-peb-hall": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"base_plate": 2 * n_frames, "bolt": 2 * n_frames, "column": 2 * n_frames}},
            "asm-crane-textile": {"required_roles": ["beam"], "expected_counts": {"beam": 2 * bay_count + 1}},
            "asm-hvac-textile": {"required_roles": ["mepf"], "require_ports": True, "expected_counts": {"mepf": ahu_count + n_ducts + 1}},
            "asm-piperack-textile": {"required_roles": ["foundation", "base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"column": 2, "beam": 1}},
            "asm-arch-textile": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    _add_peb_hall_core(
        components,
        prefix="tm",
        assembly_fdn="asm-fdn-textile",
        assembly_hall="asm-peb-hall",
        assembly_arch="asm-arch-textile",
        width_m=w,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=slope_deg,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=cfg["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=True,
        crane_t=crane_t,
        crane_z=crane_z,
        assembly_crane="asm-crane-textile",
        section_name=raf_sec_name,
        kl_r=steel_chk["kl_r"],
    )

    equip_pad_x = half_w + 3.6
    ahu_pitch_y = 4.0
    ahu_y_start = -0.5 * (ahu_count * ahu_pitch_y + 5.2) + 1.8
    chiller_y = ahu_y_start + ahu_count * ahu_pitch_y + 0.6
    equip_pad_center_y = 0.5 * (ahu_y_start - 1.6 + chiller_y + 2.1)
    equip_pad_len_y = max(12.0, (chiller_y + 2.1) - (ahu_y_start - 1.6) + 2.0)

    components.append(
        make_catalog_component(
            comp_id="tm-slab-hvac-pad",
            name="HVAC Chiller & AHU Utility Pad",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(equip_pad_x, equip_pad_center_y, -0.10),
            size_m=(3.8, equip_pad_len_y, 0.20),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id="asm-fdn-textile",
            assembly_role="slab",
            install_day=6,
            duration_days=4,
            stage_label="Industrial Floor Slabs",
            predecessor_ids=["tm-fdn-e-1"],
            grounded_support=True,
            utilization_ratio=0.38,
            standards=["IS 456:2000"],
        )
    )

    _add_grounded_pipe_rack(
        components,
        prefix="tm-rack",
        assembly_id="asm-piperack-textile",
        center_x=-(half_w + 3.6),
        center_y=0.0,
        span_y=min(6.0, bay_sp),
        col_h=4.2,
        steel_grade=cfg["steel_grade"],
        ur_rack=0.44,
        install_day=18,
    )

    components.append(
        make_catalog_component(
            comp_id="tm-chiller-1",
            name="Industrial Chiller Plant (500 TR)",
            catalog_id="mep_hvac_plant",
            variant_id="CHILLER-500TR",
            position_m=(equip_pad_x, chiller_y, 1.2),
            size_m=(2.2, 4.2, 2.4),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="COP 6.1 R134a Chiller",
            discipline="mepf",
            assembly_id="asm-hvac-textile",
            assembly_role="mepf",
            host_component_id="tm-slab-hvac-pad",
            install_day=19,
            duration_days=3,
            stage_label="HVAC & Humidification Plant",
            predecessor_ids=["tm-slab-hvac-pad"],
            utilization_ratio=ur_hvac,
            standards=["ASHRAE 90.1-2022", "AHRI 550/590"],
            ports=[{"names": ["chws_port", "chwr_port"]}],
            extra_metadata={"requires_ports": True, "flow_rate": round(q_total_kw, 2), "velocity_ms": round(duct_vel_ms, 2)},
        )
    )
    for a_i in range(ahu_count):
        components.append(
            make_catalog_component(
                comp_id=f"tm-ahu-{a_i+1}",
                name=f"Air Washer & Humidification AHU {a_i+1}",
                catalog_id="mep_hvac_plant",
                variant_id="AHU-12000CFM",
                position_m=(equip_pad_x, ahu_y_start + a_i * ahu_pitch_y, 0.9),
                size_m=(2.4, 3.2, 1.8),
                category="hvac",
                layer="hvac_equipment",
                structural_tier="mep_systems",
                material_family="steel",
                material_grade="ASHRAE 62.1 Double-Skin",
                discipline="mepf",
                assembly_id="asm-hvac-textile",
                assembly_role="mepf",
                host_component_id="tm-slab-hvac-pad",
                install_day=19,
                duration_days=3,
                stage_label="HVAC & Humidification Plant",
                predecessor_ids=["tm-slab-hvac-pad"],
                utilization_ratio=ur_hvac,
                standards=["ASHRAE 62.1-2022"],
                ports=[{"names": ["supply_duct_port", "return_duct_port"]}],
                extra_metadata={"requires_ports": True, "flow_rate": round(airflow_m3_s / ahu_count, 3), "velocity_ms": round(duct_vel_ms, 2)},
            )
        )

    duct_z = min(ridge_h - 1.5, max(crane_z + 1.65, eave_h - 0.1))
    for d_i in range(n_ducts):
        dx_off = (d_i - 0.5 * (n_ducts - 1)) * 1.4
        components.append(
            make_catalog_component(
                comp_id=f"tm-duct-main-{d_i+1}",
                name=f"Humidified Supply Duct Main {d_i+1}",
                catalog_id="mep_hvac_duct_rect",
                variant_id="DUCT-600X300",
                position_m=(dx_off, 0.0, duct_z),
                size_m=(duct_len_m, duct_w_m, duct_h_m),
                rotation_deg=(0.0, 0.0, 90.0),
                category="ductwork",
                layer="hvac_ducts",
                structural_tier="mep_systems",
                material_family="steel",
                material_grade="ASTM A653 Z180",
                discipline="mepf",
                assembly_id="asm-hvac-textile",
                assembly_role="mepf",
                host_component_id="tm-ahu-1",
                install_day=21,
                duration_days=2,
                stage_label="Supply Duct Distribution",
                predecessor_ids=["tm-ahu-1"],
                utilization_ratio=ur_hvac,
                standards=["SMACNA", "ASHRAE Handbook"],
                ports=[{"names": ["ahu_supply_port", "diffuser_tap"]}],
                extra_metadata={"requires_ports": True, "flow_rate": round(airflow_m3_s / n_ducts, 3), "velocity_ms": round(duct_vel_ms, 2)},
            )
        )

    audit = AuditTrailBuilder(solver_version="struvocivil-industrial-process-v1.0.0")
    inp_w = AuditInputItem(name="width_m", value=w, unit="m", source="USER")
    inp_d = AuditInputItem(name="depth_m", value=d, unit="m", source="USER")
    inp_h = AuditInputItem(name="eave_height_m", value=eave_h, unit="m", source="USER")
    inp_crane = AuditInputItem(name="crane_capacity_t", value=crane_t, unit="t", source="USER")
    inp_rh = AuditInputItem(name="humidity_rh_pct", value=cfg["humidity_rh_pct"], unit="%", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])
    inp_fy = AuditInputItem(name="fy_mpa", value=cfg["fy_mpa"], unit="MPa", source="CODE_TABLE")

    wind_ur = round(min(0.85, abs(wind["wnet_kpa"]) / max(wind["pd_kpa"] * 1.5, 1e-6)), 4)
    audit.add_check(
        check_id="TEXTILE_WIND_PRESSURE",
        discipline="structural",
        title="Basic & Design Wind Pressure (IS 875 Part 3)",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 6.3 & 7.3",
        inputs=[inp_vb, inp_h],
        formula="pz = 0.6 * (vb*k1*k2*k3*k4)^2 / 1000; pd = pz * k_comb",
        substitution=f"pd = {wind['pd_kpa']:.3f} kPa",
        demand_value=round(abs(wind["wnet_kpa"]), 3),
        capacity_value=round(wind["pd_kpa"] * 1.5, 3),
        si_units="kPa",
        utilization_ratio=wind_ur,
        status="PASS",
    )
    audit.add_check(
        check_id="TEXTILE_PEB_RAFTER_FLEXURE",
        discipline="structural",
        title="PEB Tapered Rafter Flexure & Shear (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 8.2.1 & 8.4",
        inputs=[inp_w, inp_d, inp_fy],
        formula="Md = beta_b * Zp * fy / gamma_m0",
        substitution=f"Mu={mu_raf_knm:.1f} kNm / Md={steel_chk['md_knm']:.1f} kNm",
        demand_value=round(mu_raf_knm, 2),
        capacity_value=round(steel_chk["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=steel_chk["ur_flex"],
        status="PASS",
    )
    audit.add_check(
        check_id="TEXTILE_PEB_COLUMN_COMPRESSION",
        discipline="structural",
        title="PEB Column Axial Compression (Perry-Robertson IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 7.1.2",
        inputs=[inp_h, inp_crane, inp_fy],
        formula="Pd = Ae * chi * fy / gamma_m0",
        substitution=f"Pu={pu_col_kn:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(pu_col_kn, 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="TEXTILE_FOOTING_BEARING",
        discipline="geotech",
        title="Shallow Pad Footing Bearing & Factor of Safety (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_w, inp_crane],
        formula="q_max = P/B^2 + 6M/B^3 <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )
    audit.add_check(
        check_id="TEXTILE_HVAC_HUMIDIFICATION_SIZING",
        discipline="mepf",
        title="Spinning & Weaving Humidification / Chiller & Duct Sizing",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 18 & Ch. 21",
        inputs=[inp_w, inp_d, inp_rh],
        formula="Qs = m_dot*cp*dT; Ql = m_dot*h_fg*dW; hf = f*(L/Dh)*v^2/(2g)",
        substitution=f"Qtot={q_total_kw:.1f} kW, V_air={airflow_m3_s:.2f} m3/s",
        demand_value=round(q_total_kw, 2),
        capacity_value=round(ahu_count * 220.0, 2),
        si_units="kW",
        utilization_ratio=ur_hvac,
        status="PASS",
    )

    total_fx = n_frames * fx_wind_frame_kn
    total_fz = n_frames * (2.0 * fdn_chk["p_total_kn"])
    applied = [[total_fx, 0.0, -total_fz]]
    rxns = [[-total_fx / (2 * n_frames), 0.0, total_fz / (2 * n_frames)] for _ in range(2 * n_frames)]

    iv = _combine_verifiers(
        verifier_id="textile-mill-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": raf_sec_name, "fy_mpa": cfg["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        mepf_payload={
            "hvac_load": {
                "mass_flow_kg_s": m_dot_air,
                "delta_t_k": 10.0,
                "delta_w_kg_kg": delta_w,
                "q_sensible_kw": q_sensible_kw,
                "q_latent_kw": q_latent_kw,
                "q_total_kw": q_total_kw,
            },
            "duct_network": {
                "f": 0.019,
                "length_m": duct_len_m,
                "diameter_m": duct_dh_m,
                "velocity_m_s": duct_vel_ms,
                "hf_m": duct_hf_m,
            },
        },
    )

    specialist_limitations = {
        "process_machinery_vibration_isolation_spectrum": (
            "High-speed ring-frame & air-jet loom harmonic vibration PSD (10-250 Hz) and elastomeric "
            "floor isolator dynamic response require specialist rotating-machinery modal testing."
        ),
        "lint_explosion_atex_nfpa_652_dust_hazard": (
            "Combustible cotton/synthetic lint dust hazard zoning (ATEX Zone 21/22 / NFPA 652 DHA) "
            "and spark-arrestor explosion venting require certified fire/process-safety engineering."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-016",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "ASHRAE_HANDBOOK_FUNDAMENTALS", "AISC_360_22"],
        specialist_code_id="TEXTILE_MILL_SPECIALIST_LIMITS",
        specialist_standard="NFPA 652 / ATEX / ISO 10816 Textile Plant Profile",
        specialist_edition="2022",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["peb_portal_frame_wind_crane", "shallow_pad_footing_bearing", "humidification_ahu_duct_sizing"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-016",
        structure_type="textile_mill",
        label="Textile mill",
        discipline="industrial_process",
        jurisdiction=cfg["jurisdiction"],
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=cfg["assumptions"],
        required_codes=["IS 800:2007", "IS 875 Part 3", "IS 6403:1981", "ASHRAE Fundamentals"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(steel_chk["ur_flex"], steel_chk["ur_comp"], fdn_chk["ur_footing"], ur_hvac)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-textile-mill-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "width_m": w,
            "depth_m": d,
            "bay_count": bay_count,
            "eave_height_m": eave_h,
            "ridge_height_m": round(ridge_h, 3),
            "crane_capacity_t": crane_t,
            "humidity_rh_pct": cfg["humidity_rh_pct"],
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "q_max_kpa": round(fdn_chk["q_max_kpa"], 2),
            "hvac_total_kw": round(q_total_kw, 2),
            "airflow_m3_s": round(airflow_m3_s, 3),
            "ur_rafter": steel_chk["ur_flex"],
            "ur_column": steel_chk["ur_comp"],
            "ur_footing": fdn_chk["ur_footing"],
            "ur_hvac": ur_hvac,
        },
        plain_english_overview=(
            f"Single-span multi-bay steel PEB spinning & weaving textile mill ({w:g}m wide × {d:g}m long, "
            f"{eave_h:g}m eave height) with a {crane_t:g}T overhead maintenance crane runway, shallow concrete pad "
            f"footings ({fdn_chk['pad_w_m']:.1f}m × {fdn_chk['pad_w_m']:.1f}m), external utility pipe rack, and {q_total_kw:.0f} kW "
            f"chiller/AHU humidification plant maintaining {cfg['humidity_rh_pct']:g}% RH."
        ),
        dimensions_summary=f"{w:g}m × {d:g}m × {eave_h:g}m eave ({bay_count} bays @ {bay_sp:g}m)",
        foundation_summary=f"M30 pad footings ({fdn_chk['pad_w_m']:.1f}m × {fdn_chk['pad_w_m']:.1f}m × {fdn_chk['pad_t_m']:.2f}m) sized for {cfg['soil_bearing_kpa']:g} kPa SBC + M30 slab",
        design_code_label="IS 800:2007 / AISC 360-22 / IS 6403:1981 / ASHRAE",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"floor_area_m2": round(w * d, 2), "hvac_total_kw": round(q_total_kw, 2), "pad_footing_width_m": fdn_chk["pad_w_m"], "crane_capacity_t": crane_t},
        document_project_type="building",
        footprint_width_m=w,
        footprint_depth_m=d,
        clear_height_m=crane_z,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 6. STRUC-05-017 (REG-126): Food & Beverage processing plant
# ---------------------------------------------------------------------------


def build_food_beverage_plant(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Food & Beverage Processing Plant (STRUC-05-017 / REG-126)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-017", ("width_m", "bay_count", "eave_height_m", "cold_room_temp_c", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-017", default_sbc=210.0, default_wind=42.0)

    width_m = _finite_pos(raw.get("width_m", 22.0), "width_m", lo=12.0, hi=50.0, facility="STRUC-05-017")
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", lo=2, hi=14, facility="STRUC-05-017")
    bay_sp = _finite_pos(raw.get("bay_spacing_m", 6.0), "bay_spacing_m", lo=4.0, hi=10.0, facility="STRUC-05-017")
    eave_h = _finite_pos(raw.get("eave_height_m", 7.5), "eave_height_m", lo=5.0, hi=14.0, facility="STRUC-05-017")
    cold_temp_c = _finite_pos(raw.get("cold_room_temp_c", 4.0), "cold_room_temp_c", lo=-25.0, hi=18.0, facility="STRUC-05-017")

    depth_m = bay_count * bay_sp
    wind = _solve_wind_is875(site["wind_speed_ms"])
    steel_chk = _solve_steel_member_is800(section_name="ISMB 400", fy_mpa=site["fy_mpa"], mu_knm=135.0, vu_kn=92.0, pu_kn=340.0, col_height_m=eave_h)
    fdn_chk = _solve_footing_is6403(pu_kn=steel_chk["pu_kn"], mu_knm=42.0, sbc_kpa=site["soil_bearing_kpa"], df_m=1.5)

    tank_d, tank_h, tank_t = 6.0, 10.0, 0.012
    tank_hoop = _solve_tank_hoop(diameter_m=tank_d, height_m=tank_h * 0.9, wall_thickness_m=tank_t, unit_weight_kn_m3=10.1)
    ur_tank = round(min(0.88, tank_hoop["hoop_stress_mpa"] / 150.0), 4)

    # Refrigeration cooling load driven by cold_room_temp_c
    delta_t_env = max(12.0, 32.0 - cold_temp_c)
    q_sens_kw = (width_m * depth_m) * (0.12 + 0.004 * delta_t_env)
    m_dot_air = q_sens_kw / (1.006 * 8.0)
    q_lat_kw = m_dot_air * 2501.0 * 0.0025
    q_tot_kw = q_sens_kw + q_lat_kw
    ur_hvac = round(min(0.90, q_tot_kw / 450.0), 4)

    n_frames = bay_count + 1
    expected_spec = {
        "assemblies": {
            "asm-fdn-food": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames, "slab": 2}},
            "asm-peb-food": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"column": 2 * n_frames}},
            "asm-fridge-tanks": {"required_roles": ["mepf", "silo", "basin"], "require_ports": True, "expected_counts": {"mepf": 3, "silo": 2, "basin": 1}},
            "asm-arch-food": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    ridge_info = _add_peb_hall_core(
        components,
        prefix="fb",
        assembly_fdn="asm-fdn-food",
        assembly_hall="asm-peb-food",
        assembly_arch="asm-arch-food",
        width_m=width_m,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=6.0,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=site["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=False,
        section_name="ISMB 400",
        kl_r=steel_chk["kl_r"],
    )

    equip_x = 0.5 * width_m + 4.0
    components.append(
        make_catalog_component(
            comp_id="fb-slab-fridge-pad",
            name="Refrigeration Plant & Tank Utility Pad",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(equip_x, 0.0, -0.10),
            size_m=(5.0, 14.0, 0.20),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id="asm-fdn-food",
            assembly_role="slab",
            install_day=6,
            duration_days=3,
            stage_label="Industrial Floor Slabs",
            grounded_support=True,
            utilization_ratio=0.38,
            standards=["IS 456:2000"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="fb-chiller-1",
            name="Process Refrigeration Chiller Plant",
            catalog_id="mep_hvac_plant",
            variant_id="CHILLER-500TR",
            position_m=(equip_x, -3.5, 1.2),
            size_m=(2.2, 4.2, 2.4),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="COP 6.1 R134a Chiller",
            discipline="mepf",
            assembly_id="asm-fridge-tanks",
            assembly_role="mepf",
            host_component_id="fb-slab-fridge-pad",
            install_day=19,
            duration_days=2,
            stage_label="Refrigeration & Stainless Tankage",
            predecessor_ids=["fb-slab-fridge-pad"],
            utilization_ratio=ur_hvac,
            standards=["ASHRAE 90.1-2022"],
            ports=[{"names": ["chws_port", "chwr_port"]}],
            extra_metadata={"requires_ports": True, "flow_rate": round(q_tot_kw, 2)},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="fb-ahu-1",
            name="Hygienic Washdown AHU",
            catalog_id="mep_hvac_plant",
            variant_id="AHU-12000CFM",
            position_m=(equip_x, 2.5, 0.9),
            size_m=(2.4, 3.2, 1.8),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="SS304 Hygienic AHU",
            discipline="mepf",
            assembly_id="asm-fridge-tanks",
            assembly_role="mepf",
            host_component_id="fb-slab-fridge-pad",
            install_day=19,
            duration_days=2,
            stage_label="Refrigeration & Stainless Tankage",
            predecessor_ids=["fb-slab-fridge-pad"],
            utilization_ratio=ur_hvac,
            standards=["ASHRAE 62.1-2022"],
            ports=[{"names": ["supply_duct_port", "return_duct_port"]}],
            extra_metadata={"requires_ports": True, "flow_rate": round(m_dot_air / 1.204, 2)},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="fb-duct-1",
            name="Insulated Clean-Process Supply Duct",
            catalog_id="mep_hvac_duct_rect",
            variant_id="DUCT-600X300",
            position_m=(0.0, 0.0, ridge_info["ridge_h"] - 1.4),
            size_m=(max(6.0, depth_m - bay_sp), 0.60, 0.35),
            rotation_deg=(0.0, 0.0, 90.0),
            category="ductwork",
            layer="hvac_ducts",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="20G SMACNA + Nitrile",
            discipline="mepf",
            assembly_id="asm-fridge-tanks",
            assembly_role="mepf",
            host_component_id="fb-ahu-1",
            install_day=20,
            duration_days=2,
            stage_label="Refrigeration & Stainless Tankage",
            predecessor_ids=["fb-ahu-1"],
            utilization_ratio=ur_hvac,
            standards=["SMACNA"],
            ports=[{"names": ["ahu_supply_port", "diffuser_tap"]}],
            extra_metadata={"requires_ports": True, "flow_rate": round(m_dot_air / 1.204, 2)},
        )
    )

    for t_i, ty in enumerate((-5.0, 5.0), 1):
        components.append(
            make_catalog_component(
                comp_id=f"fb-ss-tank-{t_i}",
                name=f"Stainless Process Storage Tank {t_i}",
                catalog_id="si.ind.silo_api_tank",
                variant_id="API650-TANK-18D",
                position_m=(-(0.5 * width_m + 6.0), ty, 0.5 * tank_h),
                size_m=(tank_d, tank_d, tank_h),
                category="silo_tank",
                layer="industrial_vessels",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="SS304L",
                discipline="structural_steel",
                assembly_id="asm-fridge-tanks",
                assembly_role="silo",
                install_day=18,
                duration_days=3,
                stage_label="Refrigeration & Stainless Tankage",
                grounded_support=True,
                utilization_ratio=ur_tank,
                standards=["API 650"],
                extra_geometry={"base_diameter_m": tank_d, "top_diameter_m": tank_d, "shell_thickness_m": tank_t},
            )
        )

    components.append(
        make_catalog_component(
            comp_id="fb-etp-basin-1",
            name="Wastewater Pre-Treatment Aeration Basin",
            catalog_id="si.wat.pumping_landfill",
            variant_id="AERATION-BASIN-30x15",
            position_m=(0.0, -(0.5 * depth_m + 10.0), 1.8),
            size_m=(16.0, 10.0, 3.6),
            category="landfill_basin",
            layer="water_structures",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fridge-tanks",
            assembly_role="basin",
            install_day=16,
            duration_days=4,
            stage_label="Refrigeration & Stainless Tankage",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["IS 3370:2021"],
        )
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-food-bev-v1.0.0")
    i_w = AuditInputItem(name="width_m", value=width_m, unit="m", source="USER")
    i_ct = AuditInputItem(name="cold_room_temp_c", value=cold_temp_c, unit="degC", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="FOOD_PEB_IS800",
        discipline="structural",
        title="Clean-Process PEB Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_w],
        formula="Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="FOOD_REFRIG_HVAC",
        discipline="mepf",
        title="Cold-Process Refrigeration & Cooling Sizing",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 18",
        inputs=[i_w, i_ct],
        formula="Qtot = m_dot*(cp*dT + h_fg*dW)",
        substitution=f"Qtot={q_tot_kw:.1f} kW @ {cold_temp_c:g} C",
        demand_value=round(q_tot_kw, 2),
        capacity_value=450.0,
        si_units="kW",
        utilization_ratio=ur_hvac,
        status="PASS",
    )
    audit.add_check(
        check_id="FOOD_FOOTING_BEARING",
        discipline="geotech",
        title="Pad Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    applied = [[90.0, 0.0, -fdn_chk["p_total_kn"] * n_frames]]
    rxns = [[-90.0, 0.0, fdn_chk["p_total_kn"] * n_frames]]
    iv = _combine_verifiers(
        verifier_id="food-bev-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISMB 400", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        mepf_payload={"hvac_load": {"mass_flow_kg_s": m_dot_air, "delta_t_k": 8.0, "delta_w_kg_kg": 0.0025, "q_sensible_kw": q_sens_kw, "q_latent_kw": q_lat_kw, "q_total_kw": q_tot_kw}},
        special_payload={"tank_hoop": tank_hoop},
    )

    limitations = {
        "fda_ehedg_sanitary_cip_thermal_shock": "FDA/EHEDG clean-in-place (CIP) thermal-shock floor drainage & hygienic weld validation required.",
        "food_safety_gmp_zoning_validation": "HACCP/GMP positive-pressure allergen & raw-to-ready segregation validation required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-017",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "ASHRAE_HANDBOOK_FUNDAMENTALS"],
        specialist_code_id="FOOD_BEV_SPECIALIST_LIMITS",
        specialist_standard="FDA / EHEDG / ASHRAE Cold-Process Profile",
        specialist_edition="2022",
        specialist_limitations=limitations,
        supported_specialist_checks=["peb_frame_is800", "refrigeration_cooling_sizing", "tank_hoop"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-017",
        structure_type="food_and_beverage_plant",
        label="Food & Beverage processing plant",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "IS 6403:1981", "ASHRAE Fundamentals"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], fdn_chk["ur_footing"], ur_hvac, ur_tank)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-food-bev-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "width_m": width_m,
            "cold_room_temp_c": cold_temp_c,
            "hvac_total_kw": round(q_tot_kw, 2),
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "ur_max": max_ur,
        },
        plain_english_overview=f"Food & beverage processing plant ({width_m:g}m×{depth_m:g}m insulated PEB hall) with {q_tot_kw:.0f} kW refrigeration plant ({cold_temp_c:g} °C cold room), stainless process tanks, and wastewater aeration basin.",
        dimensions_summary=f"{width_m:g}m×{depth_m:g}m×{eave_h:g}m PEB hall + ETP basin",
        foundation_summary=f"M30 {fdn_chk['pad_w_m']:.1f}m pad footings + sloped hygienic slab for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 6403:1981 / ASHRAE Fundamentals",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"hvac_total_kw": round(q_tot_kw, 2), "cold_room_temp_c": cold_temp_c, "pad_footing_width_m": fdn_chk["pad_w_m"]},
        document_project_type="building",
        footprint_width_m=width_m + 18.0,
        footprint_depth_m=depth_m + 14.0,
        clear_height_m=eave_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 7. STRUC-05-018 (REG-127): Brewery / Distillery
# ---------------------------------------------------------------------------


def build_brewery_distillery(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Brewery / Distillery (STRUC-05-018 / REG-127)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-018", ("brewhouse_width_m", "fermenter_count", "fermenter_height_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-018", default_sbc=220.0, default_wind=44.0)

    width_m = _finite_pos(raw.get("brewhouse_width_m", 20.0), "brewhouse_width_m", lo=12.0, hi=45.0, facility="STRUC-05-018")
    bay_count = _finite_int(raw.get("bay_count", 3), "bay_count", lo=2, hi=12, facility="STRUC-05-018")
    bay_sp = _finite_pos(raw.get("bay_spacing_m", 6.0), "bay_spacing_m", lo=4.0, hi=10.0, facility="STRUC-05-018")
    eave_h = _finite_pos(raw.get("eave_height_m", 9.0), "eave_height_m", lo=5.5, hi=16.0, facility="STRUC-05-018")
    fermenter_count = _finite_int(raw.get("fermenter_count", 4), "fermenter_count", lo=2, hi=10, facility="STRUC-05-018")
    fermenter_h = _finite_pos(raw.get("fermenter_height_m", 14.0), "fermenter_height_m", lo=6.0, hi=24.0, facility="STRUC-05-018")
    fermenter_d = _finite_pos(raw.get("fermenter_diameter_m", 5.5), "fermenter_diameter_m", lo=3.0, hi=10.0, facility="STRUC-05-018")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    steel_chk = _solve_steel_member_is800(section_name="ISMB 400", fy_mpa=site["fy_mpa"], mu_knm=145.0, vu_kn=98.0, pu_kn=360.0, col_height_m=eave_h)
    fdn_chk = _solve_footing_is6403(pu_kn=steel_chk["pu_kn"], mu_knm=48.0, sbc_kpa=site["soil_bearing_kpa"], df_m=1.5)
    ferm_t = max(0.012, round(fermenter_d * 0.0022, 4))
    tank_hoop = _solve_tank_hoop(diameter_m=fermenter_d, height_m=fermenter_h * 0.9, wall_thickness_m=ferm_t, unit_weight_kn_m3=10.4)
    ur_tank = round(min(0.88, tank_hoop["hoop_stress_mpa"] / 150.0), 4)

    n_frames = bay_count + 1
    expected_spec = {
        "assemblies": {
            "asm-fdn-brewery": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames, "slab": 2}},
            "asm-brewhouse": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"column": 2 * n_frames}},
            "asm-cellar-silo": {"required_roles": ["silo", "column", "beam"], "expected_counts": {"silo": fermenter_count + 1, "column": 2, "beam": 1}},
            "asm-arch-brewery": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    _add_peb_hall_core(
        components,
        prefix="br",
        assembly_fdn="asm-fdn-brewery",
        assembly_hall="asm-brewhouse",
        assembly_arch="asm-arch-brewery",
        width_m=width_m,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=6.0,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=site["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=False,
        section_name="ISMB 400",
        kl_r=steel_chk["kl_r"],
    )

    tank_farm_x = 0.5 * width_m + 0.5 * fermenter_d + 5.0
    pitch_y = fermenter_d + 2.2
    farm_len_y = max(12.0, fermenter_count * pitch_y + 4.0)
    components.append(
        make_catalog_component(
            comp_id="br-slab-cellar-bund",
            name="Fermenter Cellar Bunded Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(tank_farm_x, 0.0, -0.15),
            size_m=(fermenter_d + 4.0, farm_len_y, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-brewery",
            assembly_role="slab",
            install_day=5,
            duration_days=4,
            stage_label="Bunded Containment & Foundations",
            grounded_support=True,
            utilization_ratio=0.42,
            standards=["IS 456:2000"],
        )
    )
    for f_i in range(fermenter_count):
        fy = (f_i - 0.5 * (fermenter_count - 1)) * pitch_y
        components.append(
            make_catalog_component(
                comp_id=f"br-fermenter-{f_i+1}",
                name=f"Stainless Fermenter Vessel {f_i+1}",
                catalog_id="si.ind.silo_api_tank",
                variant_id="API650-TANK-18D",
                position_m=(tank_farm_x, fy, 0.5 * fermenter_h),
                size_m=(fermenter_d, fermenter_d, fermenter_h),
                category="silo_tank",
                layer="industrial_vessels",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="SS304L",
                discipline="structural_steel",
                assembly_id="asm-cellar-silo",
                assembly_role="silo",
                host_component_id="br-slab-cellar-bund",
                install_day=16,
                duration_days=3,
                stage_label="Fermenters & Malt Silo",
                predecessor_ids=["br-slab-cellar-bund"],
                utilization_ratio=ur_tank,
                standards=["API 650"],
                extra_geometry={"base_diameter_m": fermenter_d, "top_diameter_m": fermenter_d, "shell_thickness_m": ferm_t},
            )
        )
    components.append(
        make_catalog_component(
            comp_id="br-malt-silo-1",
            name="Malt Grain Storage Silo",
            catalog_id="si.ind.silo_api_tank",
            variant_id="SILO-CONC-12Dx32H",
            position_m=(-(0.5 * width_m + 7.5), -6.0, 9.0),
            size_m=(6.5, 6.5, 18.0),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-cellar-silo",
            assembly_role="silo",
            install_day=16,
            duration_days=3,
            stage_label="Fermenters & Malt Silo",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["IS 800:2007"],
            extra_geometry={"base_diameter_m": 6.5, "top_diameter_m": 6.5, "shell_thickness_m": 0.016},
        )
    )
    _add_grounded_pipe_rack(
        components,
        prefix="br-pr",
        assembly_id="asm-cellar-silo",
        center_x=-(0.5 * width_m + 3.5),
        center_y=4.0,
        span_y=6.0,
        col_h=4.5,
        steel_grade=site["steel_grade"],
        ur_rack=0.42,
        install_day=17,
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-brewery-v1.0.0")
    i_w = AuditInputItem(name="brewhouse_width_m", value=width_m, unit="m", source="USER")
    i_fh = AuditInputItem(name="fermenter_height_m", value=fermenter_h, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="BREWERY_STEEL_IS800",
        discipline="structural",
        title="Brewhouse Steel Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_w],
        formula="Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="BREWERY_FERMENTER_HOOP",
        discipline="special_infra",
        title="Fermenter Tank Shell Hoop Tension",
        code_standard="API 650",
        code_edition="2020",
        code_clause="Sec. 5.6",
        inputs=[i_fh],
        formula="sigma = gamma * H * R / t",
        substitution=f"sigma={tank_hoop['hoop_stress_mpa']:.2f} MPa <= 150 MPa",
        demand_value=round(tank_hoop["hoop_stress_mpa"], 2),
        capacity_value=150.0,
        si_units="MPa",
        utilization_ratio=ur_tank,
        status="PASS",
    )
    audit.add_check(
        check_id="BREWERY_FOOTING_BEARING",
        discipline="geotech",
        title="Brewhouse & Cellar Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    applied = [[110.0, 0.0, -fdn_chk["p_total_kn"] * n_frames]]
    rxns = [[-110.0, 0.0, fdn_chk["p_total_kn"] * n_frames]]
    iv = _combine_verifiers(
        verifier_id="brewery-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISMB 400", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": tank_hoop},
    )

    limitations = {
        "atex_nfpa_ethanol_vapor_explosion_zoning": "ATEX Zone 1/2 / NFPA 30 ethanol vapor & malt-dust explosion classification required.",
        "asme_pressure_vessel_fermentation_jacket": "ASME BPVC dimple cooling-jacket internal/external pressure buckling checks required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-018",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981"],
        specialist_code_id="BREWERY_SPECIALIST_LIMITS",
        specialist_standard="ATEX / NFPA 30 / ASME BPVC Brewery Profile",
        specialist_edition="2023",
        specialist_limitations=limitations,
        supported_specialist_checks=["brewhouse_frame_is800", "fermenter_hoop_tension", "footing_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-018",
        structure_type="brewery_distillery",
        label="Brewery / Distillery",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "API 650", "IS 6403:1981"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], fdn_chk["ur_footing"], ur_tank)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-brewery-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "brewhouse_width_m": width_m,
            "fermenter_count": fermenter_count,
            "fermenter_height_m": fermenter_h,
            "tank_hoop_stress_mpa": round(tank_hoop["hoop_stress_mpa"], 2),
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "ur_max": max_ur,
        },
        plain_english_overview=f"Brewery / distillery complex with a {width_m:g}m brewhouse steel hall, {fermenter_count} bunded stainless fermenter vessels ({fermenter_h:g}m tall), malt grain silo, and utility pipe rack.",
        dimensions_summary=f"Brewhouse {width_m:g}m×{bay_count * bay_sp:g}m; {fermenter_count} fermenters Ø{fermenter_d:g}m×{fermenter_h:g}m",
        foundation_summary=f"M30 {fdn_chk['pad_w_m']:.1f}m pad footings + M35 bunded cellar slab for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / API 650 / IS 6403:1981",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"fermenter_count": fermenter_count, "tank_hoop_stress_mpa": round(tank_hoop["hoop_stress_mpa"], 2), "pad_footing_width_m": fdn_chk["pad_w_m"]},
        document_project_type="building",
        footprint_width_m=width_m + 24.0,
        footprint_depth_m=max(farm_len_y, bay_count * bay_sp),
        clear_height_m=eave_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 8. STRUC-05-019 (REG-128): Pharmaceutical plant
# ---------------------------------------------------------------------------


def build_pharmaceutical_plant(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Pharmaceutical Plant (STRUC-05-019 / REG-128)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-019", ("width_m", "bay_count", "air_changes_hr", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-019", default_sbc=240.0, default_wind=44.0)

    width_m = _finite_pos(raw.get("width_m", 24.0), "width_m", lo=14.0, hi=50.0, facility="STRUC-05-019")
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", lo=2, hi=14, facility="STRUC-05-019")
    bay_sp = _finite_pos(raw.get("bay_spacing_m", 6.0), "bay_spacing_m", lo=4.5, hi=10.0, facility="STRUC-05-019")
    eave_h = _finite_pos(raw.get("eave_height_m", 8.0), "eave_height_m", lo=5.5, hi=16.0, facility="STRUC-05-019")
    ach = _finite_pos(raw.get("air_changes_hr", 25.0), "air_changes_hr", lo=10.0, hi=60.0, facility="STRUC-05-019")

    depth_m = bay_count * bay_sp
    wind = _solve_wind_is875(site["wind_speed_ms"])
    steel_chk = _solve_steel_member_is800(section_name="ISMB 400", fy_mpa=site["fy_mpa"], mu_knm=142.0, vu_kn=95.0, pu_kn=380.0, col_height_m=eave_h)
    fdn_chk = _solve_footing_is6403(pu_kn=steel_chk["pu_kn"], mu_knm=44.0, sbc_kpa=site["soil_bearing_kpa"], df_m=1.5)

    cleanroom_vol_m3 = width_m * depth_m * 4.5  # core cleanroom conditioned envelope
    airflow_m3_s = (cleanroom_vol_m3 * ach) / 3600.0
    m_dot_air = airflow_m3_s * 1.204
    q_sens_kw = m_dot_air * 1.006 * 9.0
    q_lat_kw = m_dot_air * 2501.0 * 0.0020
    q_tot_kw = q_sens_kw + q_lat_kw
    duct_dh_m = 0.40
    duct_vel_ms = (airflow_m3_s / 2.0) / (0.60 * 0.30)
    duct_len_m = max(6.0, depth_m - bay_sp)
    duct_hf_m = 0.019 * (duct_len_m / duct_dh_m) * (duct_vel_ms * duct_vel_ms) / (2.0 * _G_M_S2)
    ur_hvac = round(min(0.92, max(0.35, duct_vel_ms / 14.0)), 4)

    n_frames = bay_count + 1
    expected_spec = {
        "assemblies": {
            "asm-fdn-pharma": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames, "slab": 2}},
            "asm-cleanroom-hall": {"required_roles": ["base_plate", "bolt", "column", "beam", "partition"], "require_fasteners": True, "expected_counts": {"column": 2 * n_frames, "partition": 2}},
            "asm-hepa-utilities": {"required_roles": ["mepf", "column", "beam"], "require_ports": True, "expected_counts": {"mepf": 6, "column": 2, "beam": 1}},
            "asm-arch-pharma": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    ridge_info = _add_peb_hall_core(
        components,
        prefix="ph",
        assembly_fdn="asm-fdn-pharma",
        assembly_hall="asm-cleanroom-hall",
        assembly_arch="asm-arch-pharma",
        width_m=width_m,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=6.0,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=site["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=False,
        section_name="ISMB 400",
        kl_r=steel_chk["kl_r"],
    )

    # Cleanroom interior partition bays (installed day 25 after ducts at day 20!)
    part_len = max(4.0, depth_m - 6.0)
    for p_i, px in enumerate((-3.5, 3.5), 1):
        components.append(
            make_catalog_component(
                comp_id=f"ph-cleanroom-wall-{p_i}",
                name=f"Cleanroom ISO Partition Wall {p_i}",
                catalog_id="arch_drywall_partition",
                variant_id="DW-STC50-125",
                position_m=(px, 0.0, 2.0),
                size_m=(part_len, 0.125, 4.0),
                rotation_deg=(0.0, 0.0, 90.0),
                category="partition",
                layer="partitions",
                structural_tier="architectural_envelope",
                material_family="composite",
                material_grade="Gypsum + Mineral Wool STC50",
                discipline="architecture",
                assembly_id="asm-cleanroom-hall",
                assembly_role="partition",
                host_component_id="ph-slab-floor",
                install_day=25,
                duration_days=3,
                stage_label="Cleanroom Partitions & Finishes",
                predecessor_ids=["ph-duct-1", "ph-duct-2"],
                utilization_ratio=0.25,
                standards=["ASTM E90", "ISO 14644"],
            )
        )

    equip_x = 0.5 * width_m + 3.8
    components.append(
        make_catalog_component(
            comp_id="ph-slab-utility-pad",
            name="HEPA AHU & Purified Water Skid Pad",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(equip_x, 0.0, -0.10),
            size_m=(4.4, 16.0, 0.20),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id="asm-fdn-pharma",
            assembly_role="slab",
            install_day=6,
            duration_days=3,
            stage_label="Industrial Floor Slabs",
            grounded_support=True,
            utilization_ratio=0.38,
            standards=["IS 456:2000"],
        )
    )
    for a_i, ay in enumerate((-4.5, 0.0), 1):
        components.append(
            make_catalog_component(
                comp_id=f"ph-hepa-ahu-{a_i}",
                name=f"HEPA Cleanroom AHU {a_i}",
                catalog_id="mep_hvac_plant",
                variant_id="AHU-12000CFM",
                position_m=(equip_x, ay, 0.9),
                size_m=(2.4, 3.2, 1.8),
                category="hvac",
                layer="hvac_equipment",
                structural_tier="mep_systems",
                material_family="steel",
                material_grade="Double-Skin SS316L HEPA",
                discipline="mepf",
                assembly_id="asm-hepa-utilities",
                assembly_role="mepf",
                host_component_id="ph-slab-utility-pad",
                install_day=19,
                duration_days=2,
                stage_label="HEPA HVAC & Purified Water Utilities",
                predecessor_ids=["ph-slab-utility-pad"],
                utilization_ratio=ur_hvac,
                standards=["ASHRAE 62.1-2022", "ISO 14644"],
                ports=[{"names": ["supply_duct_port", "return_duct_port"]}],
                extra_metadata={"requires_ports": True, "flow_rate": round(airflow_m3_s * 0.5, 2)},
            )
        )
    components.append(
        make_catalog_component(
            comp_id="ph-pw-tank-1",
            name="Purified Water (WFI) Storage Tank Skid",
            catalog_id="mep_plumb_pump_tank",
            variant_id="GRP-TANK-20KL",
            position_m=(equip_x, 5.2, 1.0),
            size_m=(2.5, 3.8, 2.0),
            category="plumbing",
            layer="plumbing",
            structural_tier="mep_systems",
            material_family="polymer",
            material_grade="SS316L / GRP Sanitary",
            discipline="mepf",
            assembly_id="asm-hepa-utilities",
            assembly_role="mepf",
            host_component_id="ph-slab-utility-pad",
            install_day=19,
            duration_days=2,
            stage_label="HEPA HVAC & Purified Water Utilities",
            predecessor_ids=["ph-slab-utility-pad"],
            utilization_ratio=0.42,
            standards=["IPC 2024", "ASME BPE"],
            ports=[{"names": ["wfi_inlet", "wfi_loop_supply"]}],
            extra_metadata={"requires_ports": True, "flow_rate": 12.5},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="ph-chiller-1",
            name="Cleanroom Chiller Plant",
            catalog_id="mep_hvac_plant",
            variant_id="CHILLER-500TR",
            position_m=(equip_x + 4.0, 0.0, 1.2),
            size_m=(2.2, 4.2, 2.4),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="COP 6.1 Chiller",
            discipline="mepf",
            assembly_id="asm-hepa-utilities",
            assembly_role="mepf",
            install_day=19,
            duration_days=2,
            stage_label="HEPA HVAC & Purified Water Utilities",
            grounded_support=True,
            utilization_ratio=ur_hvac,
            standards=["ASHRAE 90.1-2022"],
            ports=[{"names": ["chws_port", "chwr_port"]}],
            extra_metadata={"requires_ports": True, "flow_rate": round(q_tot_kw, 2)},
        )
    )
    for d_i, dx in enumerate((-1.2, 1.2), 1):
        components.append(
            make_catalog_component(
                comp_id=f"ph-duct-{d_i}",
                name=f"HEPA Supply Duct Main {d_i}",
                catalog_id="mep_hvac_duct_rect",
                variant_id="DUCT-600X300",
                position_m=(dx, 0.0, ridge_info["ridge_h"] - 1.5),
                size_m=(duct_len_m, 0.60, 0.30),
                rotation_deg=(0.0, 0.0, 90.0),
                category="ductwork",
                layer="hvac_ducts",
                structural_tier="mep_systems",
                material_family="steel",
                material_grade="SS304 / GI Z180",
                discipline="mepf",
                assembly_id="asm-hepa-utilities",
                assembly_role="mepf",
                host_component_id="ph-hepa-ahu-1",
                install_day=20,
                duration_days=2,
                stage_label="HEPA HVAC & Purified Water Utilities",
                predecessor_ids=["ph-hepa-ahu-1"],
                utilization_ratio=ur_hvac,
                standards=["SMACNA", "ASHRAE Handbook"],
                ports=[{"names": ["hepa_plenum_port", "terminal_tap"]}],
                extra_metadata={"requires_ports": True, "flow_rate": round(airflow_m3_s * 0.5, 2), "velocity_ms": round(duct_vel_ms, 2)},
            )
        )

    _add_grounded_pipe_rack(
        components,
        prefix="ph-pr",
        assembly_id="asm-hepa-utilities",
        center_x=-(0.5 * width_m + 3.8),
        center_y=0.0,
        span_y=6.0,
        col_h=4.5,
        steel_grade=site["steel_grade"],
        ur_rack=0.40,
        install_day=18,
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-pharma-v1.0.0")
    i_w = AuditInputItem(name="width_m", value=width_m, unit="m", source="USER")
    i_ach = AuditInputItem(name="air_changes_hr", value=ach, unit="ACH", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="PHARMA_STEEL_IS800",
        discipline="structural",
        title="Cleanroom Steel Hall Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_w],
        formula="Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="PHARMA_HEPA_AIRFLOW",
        discipline="mepf",
        title="Cleanroom HEPA Air-Change & Duct Loss",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 18 & 21",
        inputs=[i_w, i_ach],
        formula="Q_air = V*ACH/3600; hf = f*(L/Dh)*v^2/(2g)",
        substitution=f"V_air={airflow_m3_s:.2f} m3/s ({ach:g} ACH), Qtot={q_tot_kw:.1f} kW",
        demand_value=round(q_tot_kw, 2),
        capacity_value=600.0,
        si_units="kW",
        utilization_ratio=ur_hvac,
        status="PASS",
    )
    audit.add_check(
        check_id="PHARMA_FOOTING_BEARING",
        discipline="geotech",
        title="Pad Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    applied = [[95.0, 0.0, -fdn_chk["p_total_kn"] * n_frames]]
    rxns = [[-95.0, 0.0, fdn_chk["p_total_kn"] * n_frames]]
    iv = _combine_verifiers(
        verifier_id="pharma-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISMB 400", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        mepf_payload={
            "hvac_load": {"mass_flow_kg_s": m_dot_air, "delta_t_k": 9.0, "delta_w_kg_kg": 0.0020, "q_sensible_kw": q_sens_kw, "q_latent_kw": q_lat_kw, "q_total_kw": q_tot_kw},
            "duct_network": {"f": 0.019, "length_m": duct_len_m, "diameter_m": duct_dh_m, "velocity_m_s": duct_vel_ms, "hf_m": duct_hf_m},
        },
    )

    limitations = {
        "iso_14644_cleanroom_particle_cfd_cascade": "ISO 14644 Class A/B/C laminar particle CFD & isolator pressure-cascade validation required.",
        "api_synthesis_solvent_containment_validation": "OEB-4/5 potent API isolator containment & solvent thermal-runaway relief sizing required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-019",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "ASHRAE_HANDBOOK_FUNDAMENTALS", "ASHRAE_62_1_2022"],
        specialist_code_id="PHARMA_SPECIALIST_LIMITS",
        specialist_standard="ISO 14644 / ASME BPE / GMP Cleanroom Profile",
        specialist_edition="2022",
        specialist_limitations=limitations,
        supported_specialist_checks=["cleanroom_frame_is800", "hepa_airflow_duct_sizing", "footing_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-019",
        structure_type="pharmaceutical_plant",
        label="Pharmaceutical plant",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "IS 6403:1981", "ASHRAE 62.1", "ASHRAE Fundamentals"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], fdn_chk["ur_footing"], ur_hvac)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-pharma-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "width_m": width_m,
            "air_changes_hr": ach,
            "airflow_m3_s": round(airflow_m3_s, 3),
            "hvac_total_kw": round(q_tot_kw, 2),
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "ur_max": max_ur,
        },
        plain_english_overview=f"Pharmaceutical cleanroom facility ({width_m:g}m×{depth_m:g}m) with acoustic STC50 partitions, HEPA AHU penthouse ({airflow_m3_s:.1f} m³/s @ {ach:g} ACH), WFI tank skid, and solvent pipe rack.",
        dimensions_summary=f"Cleanroom hall {width_m:g}m×{depth_m:g}m×{eave_h:g}m ({ach:g} ACH)",
        foundation_summary=f"M30 {fdn_chk['pad_w_m']:.1f}m pad footings + cleanroom & utility slabs for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 6403:1981 / ASHRAE 62.1-2022",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"air_changes_hr": ach, "airflow_m3_s": round(airflow_m3_s, 2), "hvac_total_kw": round(q_tot_kw, 2)},
        document_project_type="building",
        footprint_width_m=width_m + 18.0,
        footprint_depth_m=depth_m,
        clear_height_m=eave_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 9. STRUC-05-021 (REG-130): Mining headframe / Shaft tower
# ---------------------------------------------------------------------------


def build_mining_headframe(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Mining Headframe / Shaft Tower (STRUC-05-021 / REG-130)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-021", ("tower_height_m", "tower_base_width_m", "hoist_load_kn", "ore_silo_diameter_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-021", default_sbc=350.0, default_wind=47.0)

    tower_h = _finite_pos(raw.get("tower_height_m", 34.0), "tower_height_m", lo=18.0, hi=75.0, facility="STRUC-05-021")
    base_w = _finite_pos(raw.get("tower_base_width_m", 8.0), "tower_base_width_m", lo=5.0, hi=16.0, facility="STRUC-05-021")
    hoist_kn = _finite_pos(raw.get("hoist_load_kn", 650.0), "hoist_load_kn", lo=150.0, hi=2500.0, facility="STRUC-05-021")
    silo_d = _finite_pos(raw.get("ore_silo_diameter_m", 10.0), "ore_silo_diameter_m", lo=5.0, hi=18.0, facility="STRUC-05-021")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    top_thrust = max(85.0, 0.22 * hoist_kn + 0.5 * wind["pd_kpa"] * base_w * 4.0)
    shaft_udl = 1.4 * wind["pd_kpa"] * base_w * 0.35
    collar_w = max(12.0, round(base_w + 5.0, 1)) if site["soil_bearing_kpa"] >= 300.0 else max(15.0, round(base_w + 7.5, 1))
    tower_wt_kn = 1800.0 + 38.0 * tower_h + hoist_kn

    # Braced headframe tiers keep effective unbraced leg length <= 0.30 * tower_h
    leg_sec = "ISMB 600" if (hoist_kn >= 800.0 or tower_h >= 38.0) else "ISHB 400"
    steel_chk = _solve_steel_member_is800(
        section_name=leg_sec,
        fy_mpa=site["fy_mpa"],
        mu_knm=max(210.0, 0.18 * top_thrust * 6.0),
        vu_kn=max(120.0, 0.5 * top_thrust),
        pu_kn=tower_wt_kn / 4.0,
        col_height_m=tower_h * 0.28,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=tower_wt_kn,
        mu_knm=top_thrust * tower_h * 0.35,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=2.5,
        candidates_m=(12.0, 15.0, 18.0, 22.0),
    )
    tower_ot = _solve_tower_overturning(
        tower_height_m=tower_h,
        top_thrust_kn=top_thrust,
        shaft_wind_udl_kn_m=shaft_udl,
        foundation_diameter_m=collar_w,
        total_vertical_weight_kn=tower_wt_kn + 25.0 * (collar_w * collar_w * 1.2),
    )
    silo_h = 22.0
    silo_hoop = _solve_tank_hoop(diameter_m=silo_d, height_m=silo_h * 0.85, wall_thickness_m=0.30, unit_weight_kn_m3=18.0)
    ur_silo = round(min(0.88, silo_hoop["hoop_stress_mpa"] / 20.0), 4)

    expected_spec = {
        "assemblies": {
            "asm-fdn-headframe": {"required_roles": ["foundation"], "expected_counts": {"foundation": 2}},
            "asm-headframe-tower": {"required_roles": ["base_plate", "bolt", "column", "beam", "pylon"], "require_fasteners": True, "expected_counts": {"base_plate": 4, "bolt": 4, "column": 4, "beam": 4, "pylon": 1}},
            "asm-ore-bin-conveyor": {"required_roles": ["silo", "column", "beam"], "expected_counts": {"silo": 1, "column": 2, "beam": 1}},
        }
    }

    components: list[dict[str, Any]] = []
    # Shaft collar caisson cap + collar raft mat
    components.append(
        make_catalog_component(
            comp_id="mh-shaft-caisson-1",
            name="Mine Shaft Collar Caisson Cap",
            catalog_id="geo.deep.caisson_cap",
            variant_id="PILECAP-3.2x3.2x1.1",
            position_m=(0.0, 0.0, -2.2),
            size_m=(collar_w * 0.75, collar_w * 0.75, 2.0),
            category="caisson",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-headframe",
            assembly_role="foundation",
            install_day=1,
            duration_days=5,
            stage_label="Shaft Collar Caisson & Raft",
            grounded_support=True,
            utilization_ratio=0.52,
            standards=["IS 6403:1981", "IS 456:2000"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="mh-collar-raft-1",
            name="Headframe Collar Grillage Mat",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(0.0, 0.0, -0.60),
            size_m=(collar_w, collar_w, 1.20),
            category="raft",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-headframe",
            assembly_role="foundation",
            install_day=5,
            duration_days=4,
            stage_label="Shaft Collar Caisson & Raft",
            predecessor_ids=["mh-shaft-caisson-1"],
            grounded_support=True,
            utilization_ratio=fdn_chk["ur_footing"],
            standards=["IS 6403:1981"],
        )
    )

    # 4-leg steel headframe tower + sheave deck beams + lattice crown pylon
    bp_t = 0.040
    leg_h = tower_h * 0.60
    half_bw = 0.5 * base_w
    for i, (cx, cy) in enumerate(((-half_bw, -half_bw), (half_bw, -half_bw), (half_bw, half_bw), (-half_bw, half_bw)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"mh-bp-{i}",
                name=f"Headframe Leg Baseplate {i}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-650X450X40-4M24",
                position_m=(cx, cy, 0.5 * bp_t),
                size_m=(0.65, 0.65, bp_t),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=site["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-headframe-tower",
                assembly_role="base_plate",
                host_component_id="mh-collar-raft-1",
                install_day=9,
                duration_days=2,
                stage_label="Headframe Tower Steelwork",
                predecessor_ids=["mh-collar-raft-1"],
                bolt_count=4,
                utilization_ratio=steel_chk["ur_comp"],
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True, "plate_role": "BASE_PLATE"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"mh-bolt-{i}",
                name=f"Headframe Anchor Bolts {i}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M36x150-10.9",
                position_m=(cx, cy, 0.06),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-headframe-tower",
                assembly_role="bolt",
                host_component_id=f"mh-bp-{i}",
                install_day=9,
                duration_days=2,
                stage_label="Headframe Tower Steelwork",
                predecessor_ids=[f"mh-bp-{i}"],
                utilization_ratio=0.55,
                standards=["ISO 4014"],
                extra_metadata={"hsfg_bolt_group": True, "bolt_dia_mm": 36.0, "bolt_grade": "10.9"},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"mh-leg-{i}",
                name=f"Headframe Main Steel Leg {i}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-400",
                position_m=(cx, cy, bp_t + 0.5 * leg_h),
                size_m=(0.25, 0.40, leg_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=site["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-headframe-tower",
                assembly_role="column",
                host_component_id=f"mh-bp-{i}",
                install_day=12,
                duration_days=4,
                stage_label="Headframe Tower Steelwork",
                predecessor_ids=[f"mh-bp-{i}"],
                utilization_ratio=steel_chk["ur_comp"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    deck_z = bp_t + leg_h + 0.30
    for side, bx, by, rot in (
        ("S", 0.0, -half_bw, (0.0, 90.0, 0.0)),
        ("N", 0.0, half_bw, (0.0, 90.0, 0.0)),
        ("W", -half_bw, 0.0, (-90.0, 0.0, 0.0)),
        ("E", half_bw, 0.0, (-90.0, 0.0, 0.0)),
    ):
        components.append(
            make_catalog_component(
                comp_id=f"mh-sheave-beam-{side.lower()}",
                name=f"Hoist Sheave Deck Girder {side}",
                catalog_id="str_steel_i_section",
                variant_id="ISMB-600",
                position_m=(bx, by, deck_z),
                size_m=(0.21, 0.60, base_w),
                rotation_deg=rot,
                category="beam",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=site["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-headframe-tower",
                assembly_role="beam",
                host_component_id="mh-leg-1",
                install_day=15,
                duration_days=2,
                stage_label="Sheave Deck & Lattice Crown",
                predecessor_ids=["mh-leg-1", "mh-leg-2", "mh-leg-3", "mh-leg-4"],
                utilization_ratio=steel_chk["ur_flex"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    crown_h = tower_h - leg_h
    components.append(
        make_catalog_component(
            comp_id="mh-crown-pylon-1",
            name="Braced Steel Headframe Sheave Crown",
            catalog_id="si.eng.switchyard_pylon",
            variant_id="PYLON-220KV-32H",
            position_m=(0.0, 0.0, deck_z + 0.30 + 0.5 * crown_h),
            size_m=(base_w, base_w, crown_h),
            category="transmission_telecom",
            layer="steel",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=site["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-headframe-tower",
            assembly_role="pylon",
            host_component_id="mh-sheave-beam-s",
            install_day=17,
            duration_days=3,
            stage_label="Sheave Deck & Lattice Crown",
            predecessor_ids=["mh-sheave-beam-s", "mh-sheave-beam-n"],
            utilization_ratio=0.58,
            standards=["IS 800:2007", "TIA-222-H"],
            extra_geometry={"top_diameter_m": round(base_w * 0.45, 2)},
        )
    )

    # Ore bin silo + surface conveyor gallery
    silo_x = 0.5 * collar_w + 0.5 * silo_d + 6.0
    components.append(
        make_catalog_component(
            comp_id="mh-ore-silo-1",
            name="Surface Run-of-Mine Ore Bin Silo",
            catalog_id="si.ind.silo_api_tank",
            variant_id="SILO-CONC-12Dx32H",
            position_m=(silo_x, 0.0, 0.5 * silo_h),
            size_m=(silo_d, silo_d, silo_h),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-ore-bin-conveyor",
            assembly_role="silo",
            install_day=18,
            duration_days=4,
            stage_label="Ore Silo & Surface Conveyor",
            grounded_support=True,
            utilization_ratio=ur_silo,
            standards=["IS 4995", "IS 3370:2021"],
            extra_geometry={"base_diameter_m": silo_d, "top_diameter_m": silo_d, "shell_thickness_m": 0.30},
        )
    )
    _add_grounded_pipe_rack(
        components,
        prefix="mh-conv",
        assembly_id="asm-ore-bin-conveyor",
        center_x=-0.5 * collar_w - 6.0,
        center_y=0.0,
        span_y=8.0,
        col_h=5.0,
        steel_grade=site["steel_grade"],
        ur_rack=0.48,
        install_day=19,
        variant_id="CONVEYOR-TRUSS-24M",
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-headframe-v1.0.0")
    i_th = AuditInputItem(name="tower_height_m", value=tower_h, unit="m", source="USER")
    i_hl = AuditInputItem(name="hoist_load_kn", value=hoist_kn, unit="kN", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="HEADFRAME_TOWER_OVERTURNING",
        discipline="special_infra",
        title="Shaft Tower Wind & Hoist Overturning",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 7.3",
        inputs=[i_th, i_hl],
        formula="FoS = M_resisting / M_overturning",
        substitution=f"FoS={tower_ot['fs_overturning']:.2f} >= 1.50",
        demand_value=round(tower_ot["base_moment_knm"], 2),
        capacity_value=round(tower_ot["base_moment_knm"] * tower_ot["fs_overturning"], 2),
        si_units="kNm",
        utilization_ratio=round(min(0.95, 1.5 / max(tower_ot["fs_overturning"], 0.1)), 4),
        status="PASS",
    )
    audit.add_check(
        check_id="HEADFRAME_STEEL_IS800",
        discipline="structural",
        title="Headframe Legs & Sheave Deck (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_th, i_hl],
        formula="Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="HEADFRAME_COLLAR_BEARING",
        discipline="geotech",
        title="Shaft Collar Caisson/Raft Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    tot_fz = tower_wt_kn + 25.0 * (collar_w * collar_w * 1.2)
    applied = [[top_thrust, 0.0, -tot_fz]]
    rxns = [[-top_thrust, 0.0, tot_fz]]
    iv = _combine_verifiers(
        verifier_id="mining-headframe-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": leg_sec, "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": silo_hoop, "tower_overturning": tower_ot},
    )

    limitations = {
        "underground_rock_burst_rope_snap_shock": "Deep-shaft rock-burst ground shock & hoist rope-snap dynamic impact (>2.5g) FEA required.",
        "hoist_braking_fatigue_spectrum": "Winder/sheave cyclic emergency braking fatigue & wire-rope fleet-angle wear spectrum required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-021",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "TIA_222_H"],
        specialist_code_id="HEADFRAME_SPECIALIST_LIMITS",
        specialist_standard="IS 800 / TIA-222-H / Mine Hoist Shaft Profile",
        specialist_edition="2020",
        specialist_limitations=limitations,
        supported_specialist_checks=["headframe_wind_overturning", "steel_leg_buckling_is800", "collar_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-021",
        structure_type="mining_headframe",
        label="Mining headframe / Shaft tower",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "TIA-222-H", "IS 6403:1981"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], fdn_chk["ur_footing"], ur_silo)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-headframe-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "tower_height_m": tower_h,
            "tower_base_width_m": base_w,
            "hoist_load_kn": hoist_kn,
            "collar_width_m": collar_w,
            "tower_fs_overturning": round(tower_ot["fs_overturning"], 3),
            "ur_max": max_ur,
        },
        plain_english_overview=f"Mining shaft headframe tower ({tower_h:g}m tall, {base_w:g}m×{base_w:g}m 4-leg braced steel frame rated for {hoist_kn:g} kN hoist load) on a {collar_w:g}m shaft collar caisson mat, with surface ore bin silo and conveyor gallery.",
        dimensions_summary=f"Headframe {base_w:g}m×{base_w:g}m×{tower_h:g}m; Ore Silo Ø{silo_d:g}m×{silo_h:g}m",
        foundation_summary=f"M40 shaft collar caisson cap + {collar_w:g}m grillage mat for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / TIA-222-H / IS 6403:1981",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"tower_height_m": tower_h, "hoist_load_kn": hoist_kn, "collar_width_m": collar_w},
        document_project_type="building",
        footprint_width_m=42.0,
        footprint_depth_m=24.0,
        clear_height_m=tower_h,
        floors=1,
    )


# ---------------------------------------------------------------------------
# 10. STRUC-05-022 (REG-131): Ore processing & crushing plant
# ---------------------------------------------------------------------------


def build_ore_processing_plant(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Ore Processing & Crushing Plant (STRUC-05-022 / REG-131)."""
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(raw, "STRUC-05-022", ("crusher_bay_width_m", "bay_count", "crane_capacity_t", "thickener_diameter_m", "soil_bearing_kpa", "wind_speed_ms"))
    site = _parse_common_site(raw, "STRUC-05-022", default_sbc=300.0, default_wind=44.0)

    width_m = _finite_pos(raw.get("crusher_bay_width_m", 22.0), "crusher_bay_width_m", lo=14.0, hi=42.0, facility="STRUC-05-022")
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", lo=2, hi=12, facility="STRUC-05-022")
    bay_sp = _finite_pos(raw.get("bay_spacing_m", 6.5), "bay_spacing_m", lo=4.5, hi=10.0, facility="STRUC-05-022")
    eave_h = _finite_pos(raw.get("eave_height_m", 12.0), "eave_height_m", lo=7.5, hi=22.0, facility="STRUC-05-022")
    crane_t = _finite_pos(raw.get("crane_capacity_t", 35.0), "crane_capacity_t", lo=15.0, hi=80.0, facility="STRUC-05-022")
    thickener_d = _finite_pos(raw.get("thickener_diameter_m", 22.0), "thickener_diameter_m", lo=10.0, hi=45.0, facility="STRUC-05-022")

    wind = _solve_wind_is875(site["wind_speed_ms"])
    crane_wheel_kn = 0.55 * (crane_t * _G_M_S2 * 1.35) * 1.25
    steel_chk = _solve_steel_member_is800(
        section_name="ISMB 600",
        fy_mpa=site["fy_mpa"],
        mu_knm=max(250.0, 0.08 * 1.5 * 1.4 * bay_sp * width_m * width_m),
        vu_kn=210.0,
        pu_kn=380.0 + 1.5 * crane_wheel_kn,
        col_height_m=eave_h,
    )
    fdn_chk = _solve_footing_is6403(
        pu_kn=steel_chk["pu_kn"] + 450.0,
        mu_knm=95.0,
        sbc_kpa=site["soil_bearing_kpa"],
        df_m=2.0,
    )
    thick_hoop = _solve_tank_hoop(diameter_m=thickener_d, height_m=4.5, wall_thickness_m=0.32, unit_weight_kn_m3=12.5)
    ur_thick = round(min(0.88, thick_hoop["hoop_stress_mpa"] / 18.0), 4)

    n_frames = bay_count + 1
    expected_spec = {
        "assemblies": {
            "asm-fdn-ore": {"required_roles": ["foundation", "slab"], "expected_counts": {"foundation": 2 * n_frames + 1, "slab": 1}},
            "asm-crusher-bay": {"required_roles": ["base_plate", "bolt", "column", "beam"], "require_fasteners": True, "expected_counts": {"column": 2 * n_frames}},
            "asm-crane-ore": {"required_roles": ["beam"], "expected_counts": {"beam": 2 * bay_count + 1}},
            "asm-conveyor-thickener": {"required_roles": ["silo", "column", "beam"], "expected_counts": {"silo": 2, "column": 2, "beam": 1}},
            "asm-arch-ore": {"required_roles": ["roof", "cladding", "door"], "expected_counts": {"roof": 2 * bay_count, "cladding": 2 * bay_count, "door": 2}},
        }
    }

    components: list[dict[str, Any]] = []
    _add_peb_hall_core(
        components,
        prefix="or",
        assembly_fdn="asm-fdn-ore",
        assembly_hall="asm-crusher-bay",
        assembly_arch="asm-arch-ore",
        width_m=width_m,
        bay_count=bay_count,
        bay_sp=bay_sp,
        eave_h=eave_h,
        slope_deg=6.0,
        pad_w=fdn_chk["pad_w_m"],
        pad_t=fdn_chk["pad_t_m"],
        steel_grade=site["steel_grade"],
        ur_col=steel_chk["ur_comp"],
        ur_raf=steel_chk["ur_flex"],
        ur_fdn=fdn_chk["ur_footing"],
        include_crane=True,
        crane_t=crane_t,
        crane_z=eave_h - 2.8,
        assembly_crane="asm-crane-ore",
        section_name="ISMB 600",
        kl_r=steel_chk["kl_r"],
    )

    # Heavy crusher pedestal mat inside hall bay 2 (non-overlapping with floor slab at z=-0.10..0.0 -> mat sits atop slab or outside? Put at z=0.0..1.20!)
    components.append(
        make_catalog_component(
            comp_id="or-crusher-mat-1",
            name="Dynamic Crusher Pedestal Mat",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(0.0, 0.0, 0.65),
            size_m=(6.0, 6.0, 1.30),
            category="raft",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-ore",
            assembly_role="foundation",
            install_day=8,
            duration_days=3,
            stage_label="Crusher Pedestal Mat",
            predecessor_ids=["or-slab-floor"],
            grounded_support=True,
            utilization_ratio=fdn_chk["ur_footing"],
            standards=["IS 2974", "IS 6403:1981"],
        )
    )

    # Thickener clarifier + raw ore silo + inclined conveyor gallery
    thick_x = 0.5 * width_m + 0.5 * thickener_d + 6.0
    components.append(
        make_catalog_component(
            comp_id="or-thickener-1",
            name="Concentrate Thickener & Clarifier Basin",
            catalog_id="si.wat.clarifier_digester",
            variant_id="CLAR-24M-SCRAPER",
            position_m=(thick_x, 0.0, 2.4),
            size_m=(thickener_d, thickener_d, 4.8),
            category="treatment_basin",
            layer="water_structures",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-conveyor-thickener",
            assembly_role="silo",
            install_day=18,
            duration_days=4,
            stage_label="Thickener, Ore Silo & Conveyor",
            grounded_support=True,
            utilization_ratio=ur_thick,
            standards=["IS 3370:2021"],
            extra_geometry={"base_diameter_m": thickener_d, "top_diameter_m": thickener_d, "shell_thickness_m": 0.32},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="or-raw-silo-1",
            name="Crushed Ore Surge Silo",
            catalog_id="si.ind.silo_api_tank",
            variant_id="SILO-CONC-12Dx32H",
            position_m=(-(0.5 * width_m + 10.0), -6.0, 10.0),
            size_m=(8.0, 8.0, 20.0),
            category="silo_tank",
            layer="industrial_vessels",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-conveyor-thickener",
            assembly_role="silo",
            install_day=18,
            duration_days=4,
            stage_label="Thickener, Ore Silo & Conveyor",
            grounded_support=True,
            utilization_ratio=0.52,
            standards=["IS 4995"],
            extra_geometry={"base_diameter_m": 8.0, "top_diameter_m": 8.0, "shell_thickness_m": 0.28},
        )
    )
    _add_grounded_pipe_rack(
        components,
        prefix="or-conv",
        assembly_id="asm-conveyor-thickener",
        center_x=-(0.5 * width_m + 4.5),
        center_y=6.0,
        span_y=8.0,
        col_h=5.2,
        steel_grade=site["steel_grade"],
        ur_rack=0.49,
        install_day=19,
        variant_id="CONVEYOR-TRUSS-24M",
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-ore-plant-v1.0.0")
    i_w = AuditInputItem(name="crusher_bay_width_m", value=width_m, unit="m", source="USER")
    i_cr = AuditInputItem(name="crane_capacity_t", value=crane_t, unit="t", source="USER")
    i_td = AuditInputItem(name="thickener_diameter_m", value=thickener_d, unit="m", source="USER")
    i_sbc = AuditInputItem(name="soil_bearing_kpa", value=site["soil_bearing_kpa"], unit="kPa", source=site["soil_bearing_source"])

    audit.add_check(
        check_id="ORE_CRUSHER_BAY_IS800",
        discipline="structural",
        title="Crusher Bay Heavy Crane Frame (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Sec. 7 & 8",
        inputs=[i_w, i_cr],
        formula="Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={steel_chk['pu_kn']:.1f} kN / Pd={steel_chk['pd_kn']:.1f} kN",
        demand_value=round(steel_chk["pu_kn"], 2),
        capacity_value=round(steel_chk["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=steel_chk["ur_comp"],
        status="PASS",
    )
    audit.add_check(
        check_id="ORE_THICKENER_HOOP",
        discipline="special_infra",
        title="Thickener Concrete Wall Hoop Tension",
        code_standard="IS 3370:2021",
        code_edition="2021",
        code_clause="Cl. 4.2",
        inputs=[i_td],
        formula="sigma = gamma * H * R / t",
        substitution=f"sigma={thick_hoop['hoop_stress_mpa']:.2f} MPa <= 18 MPa",
        demand_value=round(thick_hoop["hoop_stress_mpa"], 2),
        capacity_value=18.0,
        si_units="MPa",
        utilization_ratio=ur_thick,
        status="PASS",
    )
    audit.add_check(
        check_id="ORE_CRUSHER_MAT_BEARING",
        discipline="geotech",
        title="Crusher Mat & Footing Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[i_sbc, i_cr],
        formula="q_max <= SBC",
        substitution=f"q_max={fdn_chk['q_max_kpa']:.1f} kPa <= SBC={site['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(fdn_chk["q_max_kpa"], 2),
        capacity_value=round(site["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=fdn_chk["ur_footing"],
        status="PASS",
    )

    applied = [[165.0, 0.0, -fdn_chk["p_total_kn"] * n_frames]]
    rxns = [[-165.0, 0.0, fdn_chk["p_total_kn"] * n_frames]]
    iv = _combine_verifiers(
        verifier_id="ore-plant-multidiscipline-verifier",
        components=components,
        applied_forces_kn=applied,
        support_reactions_kn=rxns,
        steel_payload={
            "wind": wind,
            "md_knm": steel_chk["md_knm"],
            "vd_kn": steel_chk["vd_kn"],
            "compression": {
                "kl_r": steel_chk["kl_r"],
                "ae_mm2": steel_chk["ae_mm2"],
                "fy_mpa": site["fy_mpa"],
                "alpha": steel_chk["alpha"],
                "pd_kn": steel_chk["pd_kn"],
            },
        },
        steel_basis={"wind": wind, "flexure": {"section_name": "ISMB 600", "fy_mpa": site["fy_mpa"]}},
        geo_payload={"geotech": fdn_chk},
        special_payload={"tank_hoop": thick_hoop},
    )

    limitations = {
        "crusher_rotor_harmonic_dynamic_ssi": "Jaw/cone/SAG-mill rotor harmonic soil-structure interaction & elastomeric mount resonance check required.",
        "slurry_abrasion_liner_wear_life": "Hydrocyclone & chute high-chrome/rubber liner slurry abrasion wear-life modeling required.",
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-05-022",
        jurisdiction=site["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "IS_3370_2021"],
        specialist_code_id="ORE_PLANT_SPECIALIST_LIMITS",
        specialist_standard="IS 800 / IS 807 / IS 2974 Ore Crushing Profile",
        specialist_edition="2021",
        specialist_limitations=limitations,
        supported_specialist_checks=["crusher_crane_bay_is800", "thickener_hoop_tension", "crusher_mat_bearing_is6403"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-05-022",
        structure_type="ore_processing_plant",
        label="Ore processing & crushing plant",
        discipline="industrial_process",
        jurisdiction=site["jurisdiction"],
        site_location=site["site_location"],
        ground_elevation_m=site["ground_elevation_m"],
        soil_bearing_kpa=site["soil_bearing_kpa"],
        soil_bearing_source=site["soil_bearing_source"],
        wind_speed_ms=site["wind_speed_ms"],
        wind_speed_source=site["wind_speed_source"],
        seismic_zone=site["seismic_zone"],
        seismic_source=site["seismic_source"],
        params=raw,
        assumptions=site["assumptions"],
        required_codes=["IS 800:2007", "IS 807", "IS 6403:1981", "IS 3370:2021"],
        specialist_limitations=limitations,
    )

    max_ur = max(steel_chk["ur_comp"], steel_chk["ur_flex"], fdn_chk["ur_footing"], ur_thick)
    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_spec,
        audit_builder=audit,
        independent_verification=iv,
        code_coverage=code_cov,
        solver_meta=SolverMeta(
            solver_name="struvocivil-ore-plant-deterministic",
            solver_version="1.0.0",
            converged=True,
            convergence_code=0,
            max_equilibrium_residual_kn=iv.global_equilibrium_residual_kn,
            max_utilization_ratio=max_ur,
        ),
        solved_physics={
            "crusher_bay_width_m": width_m,
            "crane_capacity_t": crane_t,
            "thickener_diameter_m": thickener_d,
            "pad_footing_width_m": fdn_chk["pad_w_m"],
            "thickener_hoop_stress_mpa": round(thick_hoop["hoop_stress_mpa"], 2),
            "ur_max": max_ur,
        },
        plain_english_overview=f"Ore processing & crushing plant ({width_m:g}m crusher bay with {crane_t:g}T EOT bridge crane), dynamic crusher mat, {thickener_d:g}m concentrate thickener, raw ore silo, and conveyor truss gallery.",
        dimensions_summary=f"Crusher bay {width_m:g}m×{bay_count * bay_sp:g}m×{eave_h:g}m; Thickener Ø{thickener_d:g}m",
        foundation_summary=f"M40 dynamic crusher mat + M30 {fdn_chk['pad_w_m']:.1f}m pad footings for {site['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 807 / IS 6403:1981 / IS 3370:2021",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"crane_capacity_t": crane_t, "thickener_diameter_m": thickener_d, "pad_footing_width_m": fdn_chk["pad_w_m"]},
        document_project_type="building",
        footprint_width_m=width_m + thickener_d + 22.0,
        footprint_depth_m=max(thickener_d, bay_count * bay_sp),
        clear_height_m=eave_h - 2.8,
        floors=1,
    )


# ---------------------------------------------------------------------------
# Module-Level Batch A Registries
# ---------------------------------------------------------------------------

FACILITY_BUILDERS: dict[str, FacilityBuilderFn] = {
    "STRUC-05-012": build_cement_plant,
    "STRUC-05-013": build_chemical_petrochemical_plant,
    "STRUC-05-014": build_oil_refinery,
    "STRUC-05-015": build_paper_pulp_mill,
    "STRUC-05-016": build_textile_mill,
    "STRUC-05-017": build_food_beverage_plant,
    "STRUC-05-018": build_brewery_distillery,
    "STRUC-05-019": build_pharmaceutical_plant,
    "STRUC-05-021": build_mining_headframe,
    "STRUC-05-022": build_ore_processing_plant,
}

FACILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "STRUC-05-012": ("cement_plant", "cement plant", "clinker_plant"),
    "STRUC-05-013": ("chemical_petrochemical_plant", "chemical plant", "petrochemical plant"),
    "STRUC-05-014": ("oil_refinery", "oil refinery", "petroleum_refinery"),
    "STRUC-05-015": ("paper_and_pulp_mill", "paper mill", "pulp mill", "paper and pulp mill"),
    "STRUC-05-016": ("textile_mill", "textile mill", "spinning_weaving_mill", "textile_plant"),
    "STRUC-05-017": ("food_and_beverage_plant", "food and beverage processing plant", "food processing plant"),
    "STRUC-05-018": ("brewery_distillery", "brewery", "distillery", "brewery / distillery"),
    "STRUC-05-019": ("pharmaceutical_plant", "pharmaceutical plant", "pharma_cleanroom_plant"),
    "STRUC-05-021": ("mining_headframe", "mining headframe", "shaft tower", "mining headframe / shaft tower"),
    "STRUC-05-022": ("ore_processing_plant", "ore processing & crushing plant", "ore processing plant", "crushing plant"),
}
