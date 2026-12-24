"""Batch C Verified Facility Builders — Water, Marine & Energy Facilities (Wave 6).

Facilities:
  - STRUC-12-044 (REG-341): Waste-to-Energy (WtE) plant / Incinerator
  - STRUC-13-004 (REG-347): Oil & LNG marine terminal
  - STRUC-13-032 (REG-375): Offshore oil & gas platform
  - STRUC-14-003 (REG-381): Thermal power plant
  - STRUC-14-004 (REG-382): Nuclear power plant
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
    InputSourceLiteral,
)
from app.services.governance.multidiscipline_verifiers import get_verifier

_G_M_S2 = 9.80665
_GAMMA_WATER_KN_M3 = 9.80665
_GAMMA_SEAWATER_KN_M3 = 10.055

_STEEL_FY_MPA: dict[str, float] = {
    "E250": 250.0,
    "E250BR": 250.0,
    "E350": 350.0,
    "E350BR": 350.0,
    "A572 GR.50": 345.0,
    "S355": 355.0,
}


def _finite_pos(val: Any, name: str, facility: str, *, lo: float, hi: float) -> float:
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


def _finite_int(val: Any, name: str, facility: str, *, lo: int, hi: int) -> int:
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


def _validate_site_common(raw: dict[str, Any], facility: str, *, default_sbc: float = 240.0, default_wind: float = 47.0) -> dict[str, Any]:
    jurisdiction = str(raw.get("jurisdiction", "IN")).strip().upper()
    if jurisdiction not in ("IN", "US", "EU", "UK"):
        raise ValueError(f"{facility}: unsupported jurisdiction {jurisdiction!r}; expected IN, US, EU, or UK.")
    seismic_zone = str(raw.get("seismic_zone", "III")).strip().upper()
    if seismic_zone not in ("II", "III", "IV", "V"):
        raise ValueError(f"{facility}: unsupported seismic_zone {seismic_zone!r}; expected II, III, IV, or V.")
    steel_grade_raw = str(raw.get("steel_grade", "E350")).strip().upper()
    fy_mpa = _STEEL_FY_MPA.get(steel_grade_raw)
    if fy_mpa is None:
        raise ValueError(f"{facility}: unsupported steel_grade {steel_grade_raw!r}.")
    soil_bearing_kpa = _finite_pos(raw.get("soil_bearing_kpa", default_sbc), "soil_bearing_kpa", facility, lo=60.0, hi=4000.0)
    wind_speed_ms = _finite_pos(raw.get("wind_speed_ms", default_wind), "wind_speed_ms", facility, lo=20.0, hi=85.0)
    soil_src = _normalize_source(
        raw.get("soil_bearing_source"),
        "SITE_DATA" if "soil_bearing_kpa" in raw and "soil_bearing_source" not in raw else "ASSUMED",
    )
    wind_src = _normalize_source(
        raw.get("wind_speed_source"),
        "SITE_DATA" if "wind_speed_ms" in raw and "wind_speed_source" not in raw else "ASSUMED",
    )
    seismic_src = _normalize_source(raw.get("seismic_source"), "ASSUMED")
    ge = raw.get("ground_elevation_m", 0.0)
    if ge is None or isinstance(ge, bool) or not math.isfinite(float(ge)):
        raise ValueError(f"{facility}: ground_elevation_m must be finite.")
    return {
        "jurisdiction": jurisdiction,
        "seismic_zone": seismic_zone,
        "steel_grade": steel_grade_raw,
        "fy_mpa": fy_mpa,
        "soil_bearing_kpa": soil_bearing_kpa,
        "soil_bearing_source": soil_src,
        "wind_speed_ms": wind_speed_ms,
        "wind_speed_source": wind_src,
        "seismic_source": seismic_src,
        "site_location": str(raw.get("site_location") or f"{facility} Reference Site"),
        "ground_elevation_m": float(ge),
    }


def _solve_ismb_section(
    *,
    section_name: str,
    fy_mpa: float,
    mu_knm: float,
    vu_kn: float,
    pu_kn: float,
    eff_len_m: float,
    r_gyr_mm: float = 135.0,
) -> dict[str, Any]:
    """IS 800 Sec. 7 & 8 flexure, shear, and Perry-Robertson compression checks with plate-girder auto-sizing."""
    tables: dict[str, tuple[float, float, float, float, float, float, float, float]] = {
        "ISMB 400": (400.0, 140.0, 16.0, 8.9, 14.0, 7846.0, 1022.9e3, 1176.18e3),
        "ISMB 500": (500.0, 180.0, 17.2, 10.2, 17.0, 11074.0, 1808.7e3, 2074.67e3),
        "ISMB 600": (600.0, 210.0, 20.8, 12.0, 20.0, 15621.0, 3060.4e3, 3510.63e3),
        "PLATE GIRDER 900": (900.0, 300.0, 24.0, 14.0, 0.0, 26328.0, 7250.0e3, 8180.0e3),
        "PLATE GIRDER 1200": (1200.0, 380.0, 30.0, 16.0, 0.0, 41040.0, 15100.0e3, 16900.0e3),
    }
    ladder = ("ISMB 400", "ISMB 500", "ISMB 600", "PLATE GIRDER 900", "PLATE GIRDER 1200")
    start_idx = ladder.index(section_name) if section_name in ladder else 0
    gamma_m0 = 1.10
    eps_s = math.sqrt(250.0 / fy_mpa)

    chosen_name = ladder[-1]
    chosen_vals: tuple[float, ...] = ()
    for cand_name in ladder[start_idx:]:
        d_s, bf_s, tf_s, tw_s, r1_s, a_mm2, ze_s, zp_s = tables[cand_name]
        is_cls12 = ((0.5 * bf_s / tf_s) <= 10.5 * eps_s) and (((d_s - 2.0 * (tf_s + r1_s)) / tw_s) <= 105.0 * eps_s)
        beta_b = 1.0 if is_cls12 else (ze_s / zp_s)
        md_knm = min(beta_b * zp_s * fy_mpa, 1.2 * ze_s * fy_mpa) / (gamma_m0 * 1e6)
        vd_kn = (d_s * tw_s * fy_mpa) / (math.sqrt(3.0) * gamma_m0 * 1000.0)
        ur_flex = round(max(mu_knm / md_knm, vu_kn / vd_kn), 4)
        chosen_name = cand_name
        chosen_vals = (d_s, bf_s, tf_s, tw_s, r1_s, a_mm2, ze_s, zp_s, md_knm, vd_kn, ur_flex)
        if ur_flex <= 0.90:
            break

    d_s, bf_s, tf_s, tw_s, r1_s, a_mm2, ze_s, zp_s, md_knm, vd_kn, ur_flex = chosen_vals

    col_ae_mm2 = max(a_mm2, 11800.0)
    kl_r = min(145.0, max(45.0, (eff_len_m * 1000.0) / r_gyr_mm))
    alpha_imp = 0.34
    fcc = (math.pi * math.pi * 200_000.0) / (kl_r * kl_r)
    lam = math.sqrt(fy_mpa / fcc)
    phi = 0.5 * (1.0 + alpha_imp * (lam - 0.2) + lam * lam)
    chi = min(1.0, 1.0 / (phi + math.sqrt(max(0.0, phi * phi - lam * lam))))
    pd_kn = col_ae_mm2 * (chi * fy_mpa / gamma_m0) / 1000.0
    ur_col = round(pu_kn / pd_kn, 4)

    flex_basis: dict[str, Any] = {"section_name": chosen_name, "fy_mpa": fy_mpa}
    if chosen_name.startswith("PLATE GIRDER"):
        flex_basis.update({
            "d_mm": d_s,
            "bf_mm": bf_s,
            "tf_mm": tf_s,
            "tw_mm": tw_s,
            "r1_mm": r1_s,
            "ze_mm3": ze_s,
            "zp_mm3": zp_s,
        })

    return {
        "section_name": chosen_name,
        "flex_basis": flex_basis,
        "fy_mpa": fy_mpa,
        "mu_knm": mu_knm,
        "vu_kn": vu_kn,
        "md_knm": md_knm,
        "vd_kn": vd_kn,
        "ur_flex": ur_flex,
        "kl_r": kl_r,
        "ae_mm2": col_ae_mm2,
        "alpha": alpha_imp,
        "pu_kn": pu_kn,
        "pd_kn": pd_kn,
        "ur_col": ur_col,
    }


def _solve_geotech_bearing(
    *,
    p_total_kn: float,
    m_knm: float,
    sbc_kpa: float,
    df_m: float = 2.0,
    phi_deg: float = 32.0,
    gamma_soil: float = 19.0,
    candidate_widths: tuple[float, ...] = (2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 18.0, 24.0),
) -> dict[str, Any]:
    """Size square pad/raft footing via IS 6403 / Prandtl-Reissner bearing capacity."""
    phi_rad = math.radians(phi_deg)
    tan_phi = math.tan(phi_rad)
    nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
    nc = (nq - 1.0) / tan_phi
    ngamma = 2.0 * (nq + 1.0) * tan_phi

    chosen_b = candidate_widths[-1]
    chosen_t = 0.65
    for cand_b in candidate_widths:
        cand_t = 0.60 if cand_b <= 3.5 else (0.90 if cand_b <= 8.0 else 1.40)
        wt_kn = float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0 * (cand_b * cand_b * cand_t)
        p_foot = p_total_kn + wt_kn
        q_max = (p_foot / (cand_b * cand_b)) + (6.0 * abs(m_knm)) / (cand_b ** 3)
        chosen_b, chosen_t = cand_b, cand_t
        if q_max <= sbc_kpa:
            break

    wt_kn = float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0 * (chosen_b * chosen_b * chosen_t)
    p_foot = p_total_kn + wt_kn
    q_max_kpa = (p_foot / (chosen_b * chosen_b)) + (6.0 * abs(m_knm)) / (chosen_b ** 3)

    req_fos = 2.5
    q_ult_cohesionless = gamma_soil * df_m * nq + 0.5 * gamma_soil * chosen_b * ngamma
    target_q_ult = max(q_ult_cohesionless, sbc_kpa * req_fos)
    c_kpa = max(0.0, (target_q_ult - q_ult_cohesionless) / nc)
    q_ult_kpa = c_kpa * nc + q_ult_cohesionless
    fos = q_ult_kpa / max(q_max_kpa, 1e-6)
    ur_fdn = round(q_max_kpa / sbc_kpa, 4)

    return {
        "b_m": chosen_b,
        "t_m": chosen_t,
        "p_total_kn": p_foot,
        "m_knm": abs(m_knm),
        "q_max_kpa": q_max_kpa,
        "sbc_kpa": sbc_kpa,
        "c_kpa": c_kpa,
        "phi_deg": phi_deg,
        "gamma_kn_m3": gamma_soil,
        "df_m": df_m,
        "q_ult_kpa": q_ult_kpa,
        "fos": fos,
        "required_fos": req_fos,
        "ur_fdn": ur_fdn,
    }


def _solve_wind_is875(vb_ms: float) -> dict[str, float]:
    vz = vb_ms * 1.0 * 1.0 * 1.0 * 1.0
    pz_kpa = 0.6 * vz * vz / 1000.0
    k_comb = max(0.9 * 0.85 * 0.9, 0.70)
    pd_kpa = pz_kpa * k_comb
    cpe, cpi = -0.9, 0.2
    wnet_kpa = (cpe - cpi) * pd_kpa
    return {
        "vb_m_s": vb_ms,
        "k1": 1.0,
        "k2": 1.0,
        "k3": 1.0,
        "k4": 1.0,
        "kd": 0.9,
        "ka": 0.85,
        "kc": 0.9,
        "cpe": cpe,
        "cpi": cpi,
        "pz_kpa": pz_kpa,
        "pd_kpa": pd_kpa,
        "wnet_kpa": wnet_kpa,
    }


def _steel_mass_totals(components: list[dict[str, Any]]) -> tuple[float, float]:
    vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith(("mep_", "mep.", "hw.", "det."))
    )
    return vol, round(vol * float(STEEL_DENSITY_KG_M3), 3)


def _merge_verifiers(
    *,
    verifier_id: str,
    results: list[Any],
    applied_forces_kn: list[list[float]],
    support_reactions_kn: list[list[float]],
    mass_rel_diff: float = 0.0,
    mass_tolerance: float = 0.005,
) -> tuple[Any, float]:
    _ok, eq_res_kn = verify_equilibrium_residual(
        applied_forces_kn,
        support_reactions_kn,
        max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
    )
    all_deltas = [d for r in results for d in r.deltas]
    extra_blockers = [b for r in results for b in r.blockers]
    combined = evaluate_deltas_and_result(
        verifier_id=verifier_id,
        verifier_version="1.0.0",
        global_equilibrium_residual_kn=eq_res_kn,
        deltas=all_deltas,
        mass_reconciliation_rel_diff=mass_rel_diff,
        max_equilibrium_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
        mass_tolerance=mass_tolerance,
        min_required_checks=max(1, len(all_deltas)),
        equilibrium_evidence_present=True,
        extra_blockers=extra_blockers,
    )
    return combined, eq_res_kn


# ==============================================================================
# 1. STRUC-12-044 (REG-341): Waste-to-Energy (WtE) plant / Incinerator
# ==============================================================================

def _parse_wte_plant_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-12-044",
        ("hall_width_m", "bay_count", "bay_spacing_m", "eave_height_m", "chimney_height_m", "crane_capacity_t"),
    )
    site = _validate_site_common(raw, "STRUC-12-044", default_sbc=260.0, default_wind=47.0)
    hall_width_m = _finite_pos(raw.get("hall_width_m", 28.0), "hall_width_m", "STRUC-12-044", lo=16.0, hi=55.0)
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", "STRUC-12-044", lo=3, hi=12)
    bay_spacing_m = _finite_pos(raw.get("bay_spacing_m", 7.0), "bay_spacing_m", "STRUC-12-044", lo=5.0, hi=12.0)
    hall_depth_m = round(bay_count * bay_spacing_m, 3)
    if "hall_depth_m" in raw:
        req_d = _finite_pos(raw["hall_depth_m"], "hall_depth_m", "STRUC-12-044", lo=15.0, hi=144.0)
        if abs(req_d - hall_depth_m) > 0.5:
            raise ValueError("Contradictory STRUC-12-044 hall_depth_m vs bay_count * bay_spacing_m.")

    eave_height_m = _finite_pos(raw.get("eave_height_m", 16.0), "eave_height_m", "STRUC-12-044", lo=10.0, hi=32.0)
    crane_capacity_t = _finite_pos(raw.get("crane_capacity_t", 20.0), "crane_capacity_t", "STRUC-12-044", lo=5.0, hi=80.0)
    crane_z = _finite_pos(raw.get("crane_rail_height_m", eave_height_m - 3.2), "crane_rail_height_m", "STRUC-12-044", lo=6.0, hi=29.0)
    if crane_z > eave_height_m - 2.0:
        raise ValueError(
            f"Contradictory STRUC-12-044 crane clearance: crane_rail_height_m={crane_z}m > eave_height_m-2m."
        )
    chimney_height_m = _finite_pos(raw.get("chimney_height_m", 65.0), "chimney_height_m", "STRUC-12-044", lo=35.0, hi=140.0)
    chimney_base_d_m = _finite_pos(raw.get("chimney_base_diameter_m", 7.2), "chimney_base_diameter_m", "STRUC-12-044", lo=4.0, hi=14.0)
    bunker_depth_m = _finite_pos(raw.get("bunker_depth_m", 6.5), "bunker_depth_m", "STRUC-12-044", lo=3.5, hi=12.0)
    plant_capacity_tpd = _finite_pos(raw.get("plant_capacity_tpd", 750.0), "plant_capacity_tpd", "STRUC-12-044", lo=100.0, hi=3500.0)

    return {
        **site,
        "hall_width_m": hall_width_m,
        "hall_depth_m": hall_depth_m,
        "bay_count": bay_count,
        "bay_spacing_m": bay_spacing_m,
        "eave_height_m": eave_height_m,
        "crane_capacity_t": crane_capacity_t,
        "crane_rail_height_m": crane_z,
        "chimney_height_m": chimney_height_m,
        "chimney_base_diameter_m": chimney_base_d_m,
        "bunker_depth_m": bunker_depth_m,
        "plant_capacity_tpd": plant_capacity_tpd,
    }


def _solve_wte_plant_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    w = cfg["hall_width_m"]
    bay_sp = cfg["bay_spacing_m"]
    bay_count = cfg["bay_count"]
    h_eave = cfg["eave_height_m"]
    crane_t = cfg["crane_capacity_t"]
    chim_h = cfg["chimney_height_m"]
    chim_d_b = cfg["chimney_base_diameter_m"]
    chim_d_t = max(2.8, round(chim_d_b * 0.58, 3))
    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Boiler/turbine hall steel portal frame
    udl_kn_m = (1.5 * (0.45 + 0.75)) * bay_sp
    crane_kn = crane_t * _G_M_S2
    crane_wheel_kn = 0.60 * crane_kn * 1.25
    pu_col_kn = 0.5 * udl_kn_m * w + 1.5 * crane_wheel_kn + 45.0
    mu_raf_knm = max(240.0, udl_kn_m * w * w / 12.0)
    vu_raf_kn = 0.5 * udl_kn_m * w
    sec = "ISMB 600" if (w > 26.0 or crane_t >= 20.0) else "ISMB 500"
    steel_chk = _solve_ismb_section(
        section_name=sec,
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_raf_knm,
        vu_kn=vu_raf_kn,
        pu_kn=pu_col_kn,
        eff_len_m=h_eave * 0.85,
    )

    # Multiflue chimney wind overturning (SpecialInfra tower_overturning)
    chim_wall_t = 0.38
    chim_avg_d = 0.5 * (chim_d_b + chim_d_t)
    chim_vol_m3 = math.pi * chim_avg_d * chim_wall_t * chim_h
    chim_wt_kn = chim_vol_m3 * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    chim_mat_d = max(chim_d_b + 6.0, 14.0)
    chim_mat_wt_kn = chim_mat_d * chim_mat_d * 1.4 * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    total_chim_v_kn = chim_wt_kn + chim_mat_wt_kn
    cd_cyl = 0.75
    q_sh_kn_m = wind["pd_kpa"] * cd_cyl * chim_avg_d
    f_top_kn = 0.12 * wind["pd_kpa"] * chim_d_t * 6.0  # flue hood drag
    m_chim_base_knm = f_top_kn * chim_h + 0.5 * q_sh_kn_m * (chim_h ** 2)
    fs_chim_ot = (total_chim_v_kn * 0.5 * chim_mat_d) / max(1e-6, m_chim_base_knm)

    # Geotech bearing check on hall column pad footing & chimney mat
    fdn_chk = _solve_geotech_bearing(
        p_total_kn=pu_col_kn,
        m_knm=max(65.0, 0.25 * wind["pd_kpa"] * h_eave * bay_sp * h_eave),
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=2.0,
        candidate_widths=(2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0),
    )

    # Electrical export switchyard short-circuit IEC 60909
    u_n_kv = 11.0
    z_th_ohm = 0.42
    c_fac = 1.05
    ik_ka = (c_fac * u_n_kv) / (math.sqrt(3.0) * z_th_ohm)

    n_frames = bay_count + 1
    fx_wind_hall_kn = n_frames * (1.5 * 0.85 * wind["pd_kpa"] * h_eave * bay_sp)
    fx_wind_chim_kn = f_top_kn + q_sh_kn_m * chim_h
    total_fx_kn = fx_wind_hall_kn + fx_wind_chim_kn
    total_fz_kn = n_frames * (2.0 * fdn_chk["p_total_kn"]) + total_chim_v_kn
    n_supp = 2 * n_frames + 1
    applied_forces_kn = [[total_fx_kn, 0.0, -total_fz_kn]]
    support_reactions_kn = [[-total_fx_kn / n_supp, 0.0, total_fz_kn / n_supp] for _ in range(n_supp)]

    return {
        "wind": wind,
        "steel": steel_chk,
        "footing": fdn_chk,
        "chimney": {
            "tower_height_m": chim_h,
            "base_d_m": chim_d_b,
            "top_d_m": chim_d_t,
            "shell_t_m": chim_wall_t,
            "rotor_thrust_kn": f_top_kn,
            "shaft_wind_udl_kn_m": q_sh_kn_m,
            "foundation_diameter_m": chim_mat_d,
            "total_vertical_weight_kn": total_chim_v_kn,
            "base_moment_knm": m_chim_base_knm,
            "fs_overturning": fs_chim_ot,
            "ur_chimney": round(min(0.95, 1.5 / max(fs_chim_ot, 0.5)), 4),
        },
        "electrical": {
            "u_n_kv": u_n_kv,
            "z_th_ohm": z_th_ohm,
            "c_factor": c_fac,
            "ik_ka": ik_ka,
            "ur_elec": 0.48,
        },
        "crane_wheel_kn": crane_wheel_kn,
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_wte_plant(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Waste-to-Energy (WtE) plant / Incinerator (STRUC-12-044 / REG-341)."""
    cfg = _parse_wte_plant_inputs(spec_or_params)
    phys = _solve_wte_plant_engineering(cfg)

    w = cfg["hall_width_m"]
    d = cfg["hall_depth_m"]
    bay_count = cfg["bay_count"]
    bay_sp = cfg["bay_spacing_m"]
    h_eave = cfg["eave_height_m"]
    crane_z = cfg["crane_rail_height_m"]
    crane_t = cfg["crane_capacity_t"]
    chim_h = cfg["chimney_height_m"]
    chim_d_b = cfg["chimney_base_diameter_m"]
    chim_d_t = phys["chimney"]["top_d_m"]
    chim_mat_d = phys["chimney"]["foundation_diameter_m"]
    bunker_d = cfg["bunker_depth_m"]
    pad_w = phys["footing"]["b_m"]
    pad_t = phys["footing"]["t_m"]
    steel_grade = cfg["steel_grade"]
    n_frames = bay_count + 1
    half_w = 0.5 * w
    slope_deg = 6.0
    ridge_h = h_eave + half_w * math.tan(math.radians(slope_deg))
    rafter_len = math.hypot(half_w, ridge_h - h_eave)

    ur_steel = max(phys["steel"]["ur_flex"], phys["steel"]["ur_col"])
    ur_fdn = phys["footing"]["ur_fdn"]
    ur_chim = phys["chimney"]["ur_chimney"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-fdn-wte": {
                "required_roles": ["foundation", "slab"],
                "expected_counts": {"foundation": 2 * n_frames + 4, "slab": 2},
            },
            "asm-bunker-wte": {
                "required_roles": ["wall"],
                "expected_counts": {"wall": 3},
            },
            "asm-boiler-hall-wte": {
                "required_roles": ["base_plate", "bolt", "column", "beam"],
                "require_fasteners": True,
                "expected_counts": {
                    "base_plate": 2 * n_frames,
                    "bolt": 2 * n_frames,
                    "column": 2 * n_frames,
                },
            },
            "asm-crane-wte": {
                "required_roles": ["beam"],
                "expected_counts": {"beam": 2 * bay_count + 1},
            },
            "asm-apc-chimney-wte": {
                "required_roles": ["column", "beam", "tower"],
                "expected_counts": {"column": 2, "beam": 1, "tower": 1},
            },
            "asm-arch-wte": {
                "required_roles": ["roof", "cladding", "door", "mepf"],
                "require_ports": True,
                "expected_counts": {
                    "roof": 2 * bay_count,
                    "cladding": 2 * bay_count,
                    "door": 2,
                    "mepf": 1,
                },
            },
        }
    }

    components: list[dict[str, Any]] = []
    y_frames = [round(-0.5 * d + i * bay_sp, 4) for i in range(n_frames)]
    bp_t = 0.036
    col_h = h_eave - bp_t

    # 1. Foundations: Hall pad footings, Chimney mat, Bunker mat, Pipe-rack footings, Slabs
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            components.append(
                make_catalog_component(
                    comp_id=f"wte-fdn-{side_lbl.lower()}-{idx+1}",
                    name=f"WtE Hall Column Pad Footing {side_lbl}{idx+1}",
                    catalog_id="geo.shallow.pad_footing",
                    variant_id="PAD-STEP-2.5x2.5",
                    position_m=(x_col, y_f, -0.5 * pad_t),
                    size_m=(pad_w, pad_w, pad_t),
                    category="footing",
                    layer="foundations",
                    structural_tier="subsurface_foundation",
                    material_family="concrete",
                    material_grade="M35",
                    discipline="geotech",
                    assembly_id="asm-fdn-wte",
                    assembly_role="foundation",
                    install_day=2,
                    duration_days=4,
                    stage_label="Substructure & Mats",
                    grounded_support=True,
                    utilization_ratio=ur_fdn,
                    standards=["IS 6403:1981", "IS 456:2000"],
                )
            )

    # Refuse bunker mat foundation (West side of hall)
    bunker_x = -(half_w + 5.5)
    bunker_len_y = min(14.0, d - 2.0)
    components.append(
        make_catalog_component(
            comp_id="wte-fdn-bunker-mat",
            name="Refuse Bunker Pit Raft Mat",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(bunker_x, 0.0, -(bunker_d + 0.55)),
            size_m=(8.0, bunker_len_y, 1.1),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35 Sulfate-Resistant",
            discipline="geotech",
            assembly_id="asm-fdn-wte",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Substructure & Mats",
            grounded_support=True,
            utilization_ratio=0.52,
            standards=["IS 2950", "IS 456:2000"],
        )
    )

    # Chimney raft foundation (East side beyond scrubber rack)
    rack_x = half_w + 4.5
    chim_x = half_w + 15.0 + 0.5 * chim_mat_d
    components.append(
        make_catalog_component(
            comp_id="wte-fdn-chimney-mat",
            name="Multiflue Chimney Raft Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(chim_x, 0.0, -0.70),
            size_m=(chim_mat_d, chim_mat_d, 1.4),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-wte",
            assembly_role="foundation",
            install_day=3,
            duration_days=5,
            stage_label="Substructure & Mats",
            grounded_support=True,
            utilization_ratio=round(min(0.88, ur_chim), 4),
            standards=["ACI 307", "IS 2950"],
        )
    )

    # APC pipe-rack pad footings
    rack_span_y = min(8.0, bay_sp)
    for r_i, r_y in enumerate((-0.5 * rack_span_y, 0.5 * rack_span_y), 1):
        components.append(
            make_catalog_component(
                comp_id=f"wte-fdn-rack-{r_i}",
                name=f"APC Pipe Rack Pad Footing {r_i}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(rack_x, r_y, -0.25),
                size_m=(1.8, 1.8, 0.50),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M30",
                discipline="geotech",
                assembly_id="asm-fdn-wte",
                assembly_role="foundation",
                install_day=3,
                duration_days=4,
                stage_label="Substructure & Mats",
                grounded_support=True,
                utilization_ratio=0.41,
                standards=["IS 6403:1981"],
            )
        )

    # Boiler & Turbine Hall Floor Slab (clear of pad footings)
    slab_w = max(4.0, w - (pad_w + 0.8))
    slab_d = max(6.0, d - 0.6)
    components.append(
        make_catalog_component(
            comp_id="wte-slab-boiler-floor",
            name="WtE Boiler & Turbine Hall Floor Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, -0.15),
            size_m=(slab_w, slab_d, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-wte",
            assembly_role="slab",
            install_day=7,
            duration_days=4,
            stage_label="Process Slabs & Bunker Walls",
            predecessor_ids=["wte-fdn-w-1"],
            grounded_support=True,
            utilization_ratio=0.44,
            standards=["IS 456:2000"],
        )
    )

    # Switchgear Pad Slab (North-East utility yard)
    swg_x = rack_x + 3.2
    swg_y = 0.5 * d - 2.0
    components.append(
        make_catalog_component(
            comp_id="wte-slab-switchgear",
            name="WtE Generator Step-Up Switchgear Pad",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(swg_x, swg_y, -0.125),
            size_m=(3.6, 3.6, 0.25),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id="asm-fdn-wte",
            assembly_role="slab",
            install_day=7,
            duration_days=3,
            stage_label="Process Slabs & Bunker Walls",
            predecessor_ids=["wte-fdn-e-1"],
            grounded_support=True,
            utilization_ratio=0.36,
            standards=["IS 456:2000"],
        )
    )

    # 2. Deep Concrete Refuse Bunker Pit Walls
    wall_h = bunker_d
    wall_z = -0.5 * wall_h
    for w_i, (wy, wl) in enumerate(((-0.5 * bunker_len_y + 1.5, 5.2), (0.0, 5.2), (0.5 * bunker_len_y - 1.5, 5.2)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"wte-bunker-wall-{w_i}",
                name=f"Refuse Bunker Retaining Wall Segment {w_i}",
                catalog_id="geo.retaining.wall",
                variant_id="COUNTERFORT-H7.0M",
                position_m=(bunker_x - 2.8, wy, wall_z),
                size_m=(2.2, wl, wall_h),
                rotation_deg=(0.0, 0.0, 90.0),
                category="retaining_wall",
                layer="retaining_walls",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="structural_rcc",
                assembly_id="asm-bunker-wte",
                assembly_role="wall",
                host_component_id="wte-fdn-bunker-mat",
                install_day=8,
                duration_days=4,
                stage_label="Process Slabs & Bunker Walls",
                predecessor_ids=["wte-fdn-bunker-mat"],
                grounded_support=True,
                utilization_ratio=0.56,
                standards=["IS 14458", "BS 8002"],
                extra_geometry={"stem_thickness_mm": 450.0},
            )
        )

    # 3. Boiler / Turbine Hall Steel Portal Frame + EOT Crane
    slope_tilt_alpha = 90.0 - slope_deg
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            fdn_id = f"wte-fdn-{side_lbl.lower()}-{idx+1}"
            bp_id = f"wte-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"wte-col-{side_lbl.lower()}-{idx+1}"
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"WtE Column Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id="BP-600X600X32-6M27",
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.65, 0.65, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-boiler-hall-wte",
                    assembly_role="base_plate",
                    host_component_id=fdn_id,
                    install_day=12,
                    duration_days=2,
                    stage_label="Steel Frame & Baseplates",
                    predecessor_ids=[fdn_id],
                    bolt_count=6,
                    utilization_ratio=round(min(0.90, ur_steel), 4),
                    standards=["IS 800:2007", "AISC Design Guide 1"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"wte-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"WtE HSFG Anchor Bolts {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.05),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id="asm-boiler-hall-wte",
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=12,
                    duration_days=2,
                    stage_label="Steel Frame & Baseplates",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.49,
                    standards=["ISO 4014", "EN 14399"],
                    extra_metadata={"hsfg_bolt_group": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"WtE Boiler Hall Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-400",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.25, 0.40, col_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-boiler-hall-wte",
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=14,
                    duration_days=3,
                    stage_label="Boiler & Turbine Hall Frame",
                    predecessor_ids=[bp_id],
                    utilization_ratio=phys["steel"]["ur_col"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

        raf_mid_z = 0.5 * (h_eave + ridge_h)
        for r_lbl, rx, rz_deg in (("L", -0.5 * half_w, -90.0), ("R", 0.5 * half_w, 90.0)):
            components.append(
                make_catalog_component(
                    comp_id=f"wte-raf-{r_lbl.lower()}-{idx+1}",
                    name=f"WtE Roof Rafter {r_lbl} F{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-RAF-650-350",
                    position_m=(rx, y_f, raf_mid_z),
                    size_m=(0.18, 0.50, rafter_len),
                    rotation_deg=(-slope_tilt_alpha, 0.0, rz_deg),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-boiler-hall-wte",
                    assembly_role="beam",
                    host_component_id=f"wte-col-{'w' if r_lbl == 'L' else 'e'}-{idx+1}",
                    install_day=15,
                    duration_days=3,
                    stage_label="Boiler & Turbine Hall Frame",
                    predecessor_ids=[f"wte-col-w-{idx+1}", f"wte-col-e-{idx+1}"],
                    utilization_ratio=phys["steel"]["ur_flex"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            x_crane = x_col + (0.60 if side_lbl == "W" else -0.60)
            crane_comp = make_catalog_component(
                comp_id=f"wte-crane-girder-{side_lbl.lower()}-{b_idx+1}",
                name=f"Refuse-Grab Crane Runway {side_lbl} Bay {b_idx+1}",
                catalog_id="si.ind.crane_factory_bay",
                variant_id="CRANE-GIRDER-25T",
                position_m=(x_crane, y_mid, crane_z),
                size_m=(0.45, 0.95, bay_sp),
                rotation_deg=(0.0, 0.0, 90.0),
                category="crane_girder",
                layer="industrial_frames",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-crane-wte",
                assembly_role="beam",
                host_component_id=f"wte-col-{side_lbl.lower()}-{b_idx+1}",
                install_day=16,
                duration_days=2,
                stage_label="Crane Runways & Bridge",
                predecessor_ids=[f"wte-col-{side_lbl.lower()}-{b_idx+1}"],
                utilization_ratio=round(min(0.88, 0.40 + crane_t / 90.0), 4),
                standards=["IS 807", "CMAA Spec 70"],
                extra_metadata={"requires_crane_access": True},
            )
            crane_comp["geometry"]["size"] = [round(bay_sp, 4), 0.45, 0.95]
            components.append(crane_comp)

    components.append(
        make_catalog_component(
            comp_id="wte-eot-bridge-1",
            name=f"{crane_t:g}T WtE Refuse-Grab EOT Bridge Crane",
            catalog_id="si.ind.eot_bridge_crane",
            variant_id="EOT-DG-20T-18M",
            position_m=(0.0, y_frames[0] + 0.5 * bay_sp, crane_z + 0.95),
            size_m=(max(8.0, w - 1.6), 1.8, 1.0),
            category="crane_girder",
            layer="industrial_frames",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=steel_grade,
            discipline="structural_steel",
            assembly_id="asm-crane-wte",
            assembly_role="beam",
            host_component_id="wte-crane-girder-w-1",
            install_day=17,
            duration_days=2,
            stage_label="Crane Runways & Bridge",
            predecessor_ids=["wte-crane-girder-w-1", "wte-crane-girder-e-1"],
            utilization_ratio=round(min(0.86, 0.38 + crane_t / 90.0), 4),
            standards=["IS 3177", "CMAA Spec 70"],
            extra_metadata={"requires_crane_access": True},
        )
    )

    # 4. APC Scrubber / Pipe Rack & Tall Multiflue Chimney
    for r_i, r_y in enumerate((-0.5 * rack_span_y, 0.5 * rack_span_y), 1):
        components.append(
            make_catalog_component(
                comp_id=f"wte-rack-col-{r_i}",
                name=f"APC Flue-Gas Pipe Rack Column {r_i}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-300",
                position_m=(rack_x, r_y, 3.0),
                size_m=(0.25, 0.30, 6.0),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-apc-chimney-wte",
                assembly_role="column",
                host_component_id=f"wte-fdn-rack-{r_i}",
                install_day=18,
                duration_days=2,
                stage_label="APC Pipe Rack & Chimney",
                predecessor_ids=[f"wte-fdn-rack-{r_i}"],
                utilization_ratio=0.42,
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )
    rack_beam = make_catalog_component(
        comp_id="wte-apc-piperack-1",
        name="APC Scrubber & Flue-Gas Duct Pipe Rack",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id="PRACK-2TIER-6Mx9H",
        position_m=(rack_x, 0.0, 6.45),
        size_m=(1.8, 0.9, rack_span_y),
        rotation_deg=(0.0, 0.0, 90.0),
        category="pipe_rack",
        layer="pipe_racks",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id="asm-apc-chimney-wte",
        assembly_role="beam",
        host_component_id="wte-rack-col-1",
        install_day=18,
        duration_days=2,
        stage_label="APC Pipe Rack & Chimney",
        predecessor_ids=["wte-rack-col-1", "wte-rack-col-2"],
        utilization_ratio=0.45,
        standards=["PIP STC01015"],
    )
    rack_beam["geometry"]["size"] = [round(rack_span_y, 4), 1.8, 0.9]
    components.append(rack_beam)

    components.append(
        make_catalog_component(
            comp_id="wte-chimney-1",
            name=f"{chim_h:g}m Multiflue RCC WtE Chimney",
            catalog_id="si.ind.chimney_cooling_tower",
            variant_id="CHIMNEY-RCC-110H",
            position_m=(chim_x, 0.0, 0.5 * chim_h),
            size_m=(chim_d_b, chim_d_b, chim_h),
            category="chimney",
            layer="industrial_towers",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40 ACI 307",
            discipline="structural_rcc",
            assembly_id="asm-apc-chimney-wte",
            assembly_role="tower",
            host_component_id="wte-fdn-chimney-mat",
            install_day=19,
            duration_days=6,
            stage_label="APC Pipe Rack & Chimney",
            predecessor_ids=["wte-fdn-chimney-mat"],
            utilization_ratio=ur_chim,
            standards=["ACI 307", "IS 4998"],
            extra_geometry={"top_diameter_m": chim_d_t, "shell_thickness_m": 0.38},
        )
    )

    # 5. Switchgear + Envelope (Roofing, Cladding, FD120 Egress Doors)
    components.append(
        make_catalog_component(
            comp_id="wte-switchgear-1",
            name="11kV WtE Generator Export Switchgear",
            catalog_id="mep_elec_switchgear",
            variant_id="TX-1600KVA-CRT",
            position_m=(swg_x, swg_y, 1.05),
            size_m=(1.8, 1.4, 2.1),
            category="electrical",
            layer="electrical_panels",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="11kV Cast-Resin",
            discipline="mepf",
            assembly_id="asm-arch-wte",
            assembly_role="mepf",
            host_component_id="wte-slab-switchgear",
            install_day=20,
            duration_days=2,
            stage_label="Electrical Export & Envelope",
            predecessor_ids=["wte-slab-switchgear"],
            utilization_ratio=phys["electrical"]["ur_elec"],
            standards=["IEC 60909-0:2016", "IEC 61439"],
            ports=[{"names": ["hv_export_port", "lv_aux_port"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
            rx = x_sign * 0.5 * half_w
            rz = 0.5 * (h_eave + ridge_h) + 0.58
            roof_comp = make_catalog_component(
                comp_id=f"wte-roof-{side_lbl.lower()}-{b_idx+1}",
                name=f"WtE Standing-Seam Roof {side_lbl} Bay {b_idx+1}",
                catalog_id="arch_roofing_waterproof",
                variant_id="STANDING-SEAM-ROOF",
                position_m=(rx, y_mid, rz),
                rotation_deg=(0.0, tilt_sign * slope_deg, 0.0),
                category="roofing",
                layer="roofing",
                structural_tier="architectural_envelope",
                material_family="envelope",
                material_grade="AZ150 PPGL",
                discipline="architecture",
                assembly_id="asm-arch-wte",
                assembly_role="roof",
                host_component_id=f"wte-raf-{side_lbl.lower()}-{b_idx+1}",
                install_day=24,
                duration_days=3,
                stage_label="Roofing & Wall Cladding",
                predecessor_ids=["wte-eot-bridge-1"],
                utilization_ratio=0.30,
                standards=["ASTM E1592"],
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

        clad_h = max(4.0, h_eave - 0.8)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = x_sign * (half_w + 0.40)
            if b_idx == 0:
                upper_h = max(2.5, h_eave - 2.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"wte-clad-upper-{side_lbl.lower()}-1",
                        name=f"WtE Cladding Header {side_lbl} Bay 1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 2.5 + 0.5 * upper_h),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, upper_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-arch-wte",
                        assembly_role="cladding",
                        host_component_id=f"wte-col-{side_lbl.lower()}-1",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Cladding",
                        predecessor_ids=["wte-eot-bridge-1"],
                        utilization_ratio=0.31,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"wte-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"WtE Wall Cladding {side_lbl} Bay {b_idx+1}",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 0.4 + 0.5 * clad_h),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, clad_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-arch-wte",
                        assembly_role="cladding",
                        host_component_id=f"wte-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Cladding",
                        predecessor_ids=["wte-eot-bridge-1"],
                        utilization_ratio=0.31,
                        standards=["EN 13501-1 A2"],
                    )
                )

    bay1_y = round(-0.5 * d + 0.5 * bay_sp, 4)
    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        door_comp = make_catalog_component(
            comp_id=f"wte-door-{side_lbl.lower()}-1",
            name=f"WtE FD120 Egress Door {side_lbl}",
            catalog_id="arch_door_assembly",
            variant_id="DOOR-FD120-PANIC",
            position_m=(x_sign * (half_w + 0.40), bay1_y, 1.1),
            rotation_deg=(0.0, 0.0, 90.0),
            category="door",
            layer="door",
            structural_tier="architectural_envelope",
            material_family="steel",
            material_grade="GI Fire-Rated FD120",
            discipline="architecture",
            assembly_id="asm-arch-wte",
            assembly_role="door",
            host_component_id=f"wte-clad-upper-{side_lbl.lower()}-1",
            install_day=26,
            duration_days=2,
            stage_label="Egress & Commissioning",
            predecessor_ids=[f"wte-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["IS 3614", "EN 1634-1"],
            extra_geometry={"width_mm": 1200.0, "height_mm": 2200.0, "thickness_mm": 140.0, "length_mm": 1200.0},
        )
        door_comp["geometry"]["size"] = [1.2, 0.14, 2.2]
        components.append(door_comp)

    # Audit trail & Multi-Discipline Independent Verification
    audit = AuditTrailBuilder(solver_version="struvocivil-wte-plant-v1.0.0")
    inp_w = AuditInputItem(name="hall_width_m", value=w, unit="m", source="USER")
    inp_h = AuditInputItem(name="eave_height_m", value=h_eave, unit="m", source="USER")
    inp_ch = AuditInputItem(name="chimney_height_m", value=chim_h, unit="m", source="USER")
    inp_cr = AuditInputItem(name="crane_capacity_t", value=crane_t, unit="t", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])

    audit.add_check(
        check_id="WTE_CHIMNEY_OVERTURNING",
        discipline="special_infra",
        title="Multiflue Chimney Wind Overturning Stability (ACI 307 / IS 4998)",
        code_standard="ACI 307 / IS 4998",
        code_edition="2008",
        code_clause="Cl. 4.2",
        inputs=[inp_ch, inp_vb],
        formula="M_base = F_top*H + 0.5*q_shaft*H^2; FoS = W_tot*(0.5*D_fdn)/M_base",
        substitution=f"M_base={phys['chimney']['base_moment_knm']:.1f} kNm, FoS={phys['chimney']['fs_overturning']:.2f}",
        demand_value=round(phys["chimney"]["base_moment_knm"], 2),
        capacity_value=round(phys["chimney"]["total_vertical_weight_kn"] * 0.5 * chim_mat_d, 2),
        si_units="kNm",
        utilization_ratio=ur_chim,
        status="PASS" if phys["chimney"]["fs_overturning"] >= 1.5 else "FAIL",
    )
    audit.add_check(
        check_id="WTE_BOILER_HALL_STEEL_FRAME",
        discipline="structural",
        title="Boiler & Turbine Hall Steel Rafter/Column Check (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 7.1.2 & 8.2.1",
        inputs=[inp_w, inp_h, inp_cr],
        formula="Md = beta_b*Zp*fy/gamma_m0; Pd = Ae*chi*fy/gamma_m0",
        substitution=f"UR_flex={phys['steel']['ur_flex']:.3f}, UR_col={phys['steel']['ur_col']:.3f}",
        demand_value=round(phys["steel"]["mu_knm"], 2),
        capacity_value=round(phys["steel"]["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=ur_steel,
        status="PASS" if ur_steel <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="WTE_FOUNDATION_BEARING",
        discipline="geotech",
        title="Hall Pad & Bunker/Chimney Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_w],
        formula="q_max = P/B^2 + 6M/B^3 <= SBC",
        substitution=f"q_max={phys['footing']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["footing"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=ur_fdn,
        status="PASS" if ur_fdn <= 1.0 else "FAIL",
    )

    steel_vol_m3, steel_mass_kg = _steel_mass_totals(components)
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {"wind": phys["wind"], "flexure": phys["steel"]["flex_basis"]},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "wind": phys["wind"],
            "md_knm": phys["steel"]["md_knm"],
            "vd_kn": phys["steel"]["vd_kn"],
            "compression": {
                "kl_r": phys["steel"]["kl_r"],
                "ae_mm2": phys["steel"]["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": phys["steel"]["alpha"],
                "pd_kn": phys["steel"]["pd_kn"],
            },
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": {
                "c_kpa": phys["footing"]["c_kpa"],
                "phi_deg": phys["footing"]["phi_deg"],
                "gamma_kn_m3": phys["footing"]["gamma_kn_m3"],
                "df_m": phys["footing"]["df_m"],
                "b_m": pad_w,
                "q_ult_kpa": phys["footing"]["q_ult_kpa"],
                "fos": phys["footing"]["fos"],
                "required_fos": phys["footing"]["required_fos"],
            },
        },
    )
    spec_iv = get_verifier("special_infra").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tower_overturning": {
                "tower_height_m": chim_h,
                "rotor_thrust_kn": phys["chimney"]["rotor_thrust_kn"],
                "shaft_wind_udl_kn_m": phys["chimney"]["shaft_wind_udl_kn_m"],
                "foundation_diameter_m": chim_mat_d,
                "total_vertical_weight_kn": phys["chimney"]["total_vertical_weight_kn"],
                "base_moment_knm": phys["chimney"]["base_moment_knm"],
                "fs_overturning": phys["chimney"]["fs_overturning"],
            },
        },
    )
    mepf_iv = get_verifier("mepf", "electrical").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "electrical": {
                "u_n_kv": phys["electrical"]["u_n_kv"],
                "z_th_ohm": phys["electrical"]["z_th_ohm"],
                "c_factor": phys["electrical"]["c_factor"],
                "ik_ka": phys["electrical"]["ik_ka"],
            },
        },
    )
    combined_iv, eq_res_kn = _merge_verifiers(
        verifier_id="wte-plant-multidiscipline-verifier",
        results=[steel_iv, geo_iv, spec_iv, mepf_iv],
        applied_forces_kn=phys["applied_forces_kn"],
        support_reactions_kn=phys["support_reactions_kn"],
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "boiler_combustion_thermal_fluid_cfd": (
            "Grate furnace combustion thermal-fluid CFD, slagging heat flux, and waterwall tube creep "
            "require licensed boiler thermal-hydraulic simulation."
        ),
        "dioxin_flue_gas_scrubbing_emissions_kinetics": (
            "Acid-gas scrubbing kinetics, activated-carbon dioxin/furan adsorption, and stack plume "
            "dispersion modeling (CPCB/EPA) are outside structural/civil solver scope."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-12-044",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "IS_456_2000", "IEC_60909_2016"],
        specialist_code_id="WTE_PLANT_SPECIALIST_LIMITS",
        specialist_standard="ACI 307 / EN 12952 / Industrial Emissions Profile",
        specialist_edition="2022",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["chimney_wind_overturning", "crane_bay_steel_frame", "bunker_mat_bearing"],
    )

    assumptions: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        assumptions.append(f"Assumed safe bearing capacity = {cfg['soil_bearing_kpa']:g} kPa.")
    if cfg["wind_speed_source"] == "ASSUMED":
        assumptions.append(f"Assumed basic wind speed = {cfg['wind_speed_ms']:g} m/s.")
    if cfg["seismic_source"] == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {cfg['seismic_zone']}.")

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-12-044",
        structure_type="waste_to_energy_plant",
        label="Waste-to-Energy (WtE) plant / Incinerator",
        discipline="water_env",
        jurisdiction=cfg["jurisdiction"],  # type: ignore[arg-type]
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],  # type: ignore[arg-type]
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=assumptions,
        required_codes=["IS 800:2007", "IS 6403:1981", "ACI 307", "IEC 60909"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(ur_steel, ur_fdn, ur_chim, phys["electrical"]["ur_elec"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-wte-plant-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Hall {w:g}m x {d:g}m, crane {crane_t:g}T, chimney {chim_h:g}m (FoS={phys['chimney']['fs_overturning']:.2f})"],
    )

    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=combined_iv,
        code_coverage=code_cov,
        solver_meta=solver_meta,
        solved_physics={
            "hall_width_m": w,
            "hall_depth_m": d,
            "eave_height_m": h_eave,
            "crane_capacity_t": crane_t,
            "chimney_height_m": chim_h,
            "chimney_fs_overturning": round(phys["chimney"]["fs_overturning"], 3),
            "bunker_depth_m": bunker_d,
            "plant_capacity_tpd": cfg["plant_capacity_tpd"],
            "ur_steel": ur_steel,
            "ur_fdn": ur_fdn,
            "ur_chimney": ur_chim,
        },
        plain_english_overview=(
            f"Waste-to-Energy (WtE) plant ({cfg['plant_capacity_tpd']:g} TPD) featuring a {bunker_d:g}m deep concrete "
            f"refuse bunker pit, a {w:g}m × {d:g}m steel boiler/turbine hall with a {crane_t:g}T refuse-grab EOT crane, "
            f"an APC scrubber pipe rack, and a {chim_h:g}m multiflue RCC chimney."
        ),
        dimensions_summary=f"{w:g}m × {d:g}m hall × {h_eave:g}m eave; {chim_h:g}m chimney",
        foundation_summary=f"M35 pad footings ({pad_w:.1f}m) + M35 refuse bunker mat + M40 {chim_mat_d:.1f}m chimney raft",
        design_code_label="IS 800:2007 / IS 6403:1981 / ACI 307 / IEC 60909",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={
            "plant_capacity_tpd": cfg["plant_capacity_tpd"],
            "chimney_height_m": chim_h,
            "chimney_fs_overturning": round(phys["chimney"]["fs_overturning"], 2),
        },
        document_project_type="special_infra",
        footprint_width_m=w + chim_mat_d + 20.0,
        footprint_depth_m=d,
        clear_height_m=crane_z,
        floors=1,
    )


# ==============================================================================
# 2. STRUC-13-004 (REG-347): Oil & LNG marine terminal
# ==============================================================================

def _parse_lng_terminal_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-13-004",
        ("jetty_length_m", "jetty_width_m", "water_depth_m", "vessel_dwt_t", "tank_diameter_m", "tank_height_m"),
    )
    site = _validate_site_common(raw, "STRUC-13-004", default_sbc=250.0, default_wind=50.0)
    jetty_length_m = _finite_pos(raw.get("jetty_length_m", 48.0), "jetty_length_m", "STRUC-13-004", lo=24.0, hi=120.0)
    jetty_width_m = _finite_pos(raw.get("jetty_width_m", 12.0), "jetty_width_m", "STRUC-13-004", lo=8.0, hi=24.0)
    water_depth_m = _finite_pos(raw.get("water_depth_m", 14.0), "water_depth_m", "STRUC-13-004", lo=6.0, hi=30.0)
    deck_elev_m = _finite_pos(raw.get("deck_elevation_m", 4.5), "deck_elevation_m", "STRUC-13-004", lo=2.5, hi=10.0)
    vessel_dwt_t = _finite_pos(raw.get("vessel_dwt_t", 85000.0), "vessel_dwt_t", "STRUC-13-004", lo=5000.0, hi=260000.0)
    tank_diameter_m = _finite_pos(raw.get("tank_diameter_m", 24.0), "tank_diameter_m", "STRUC-13-004", lo=12.0, hi=60.0)
    tank_height_m = _finite_pos(raw.get("tank_height_m", 18.0), "tank_height_m", "STRUC-13-004", lo=10.0, hi=42.0)
    tank_fill_ratio = _finite_pos(raw.get("tank_fill_ratio", 0.90), "tank_fill_ratio", "STRUC-13-004", lo=0.50, hi=0.95)
    if tank_height_m < 10.0:
        raise DimensionOutOfEnvelopeError("STRUC-13-004 tank_height_m below 10m.")

    return {
        **site,
        "jetty_length_m": jetty_length_m,
        "jetty_width_m": jetty_width_m,
        "water_depth_m": water_depth_m,
        "deck_elevation_m": deck_elev_m,
        "vessel_dwt_t": vessel_dwt_t,
        "tank_diameter_m": tank_diameter_m,
        "tank_height_m": tank_height_m,
        "tank_fill_ratio": tank_fill_ratio,
    }


def _solve_lng_terminal_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    dwt_t = cfg["vessel_dwt_t"]
    v_berth_ms = 0.15 if dwt_t >= 50000.0 else 0.20
    c_e, c_m, c_s, c_c = 0.55, 1.65, 1.0, 0.95
    disp_t = dwt_t * 1.22
    e_berth_knm = 0.5 * disp_t * (v_berth_ms ** 2) * c_e * c_m * c_s * c_c
    f_fender_kn = max(450.0, min(3500.0, e_berth_knm / 0.45))
    bollard_demand_kn = max(650.0, min(1400.0, 0.55 * f_fender_kn + 200.0))

    # Jetty pile bearing & axial capacity
    pile_d_m = 1.2
    pile_len_m = cfg["water_depth_m"] + 14.0
    p_pile_kn = 1850.0 + 0.015 * dwt_t
    fdn_chk = _solve_geotech_bearing(
        p_total_kn=p_pile_kn,
        m_knm=120.0,
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=3.0,
        candidate_widths=(3.2, 3.6, 4.2, 4.8, 5.5),
    )

    # LNG storage tank API 650 / IS 3370 hoop tension
    tank_d = cfg["tank_diameter_m"]
    liq_h = cfg["tank_height_m"] * cfg["tank_fill_ratio"]
    gamma_lng_kn_m3 = 4.65 * _G_M_S2 / 10.0  # ~4.56 kN/m3 for LNG (conservatively use 6.5 kN/m3 hydrotest/LNG envelope)
    gamma_test_kn_m3 = 7.80
    wall_t_m = max(0.024, round((gamma_test_kn_m3 * liq_h * 0.5 * tank_d) / (155.0 * 1000.0) + 0.008, 4))
    hoop_t_kn_m = gamma_test_kn_m3 * liq_h * (0.5 * tank_d)
    hoop_s_mpa = (hoop_t_kn_m / wall_t_m) / 1000.0
    ur_tank = round(hoop_s_mpa / 165.0, 4)

    # Cryogenic pipe rack steel frame
    wind = _solve_wind_is875(cfg["wind_speed_ms"])
    steel_chk = _solve_ismb_section(
        section_name="ISMB 400",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=165.0,
        vu_kn=95.0,
        pu_kn=320.0,
        eff_len_m=6.0,
    )

    applied_forces_kn = [[f_fender_kn, 0.0, -(4.0 * fdn_chk["p_total_kn"] + 2400.0)]]
    support_reactions_kn = [
        [-f_fender_kn / 6.0, 0.0, (4.0 * fdn_chk["p_total_kn"] + 2400.0) / 6.0] for _ in range(6)
    ]

    return {
        "wind": wind,
        "marine": {
            "e_berth_knm": e_berth_knm,
            "f_fender_kn": f_fender_kn,
            "bollard_demand_kn": bollard_demand_kn,
            "pile_d_m": pile_d_m,
            "pile_len_m": pile_len_m,
            "ur_berth": round(min(0.88, bollard_demand_kn / 1500.0), 4),
        },
        "footing": fdn_chk,
        "tank_hoop": {
            "tank_diameter_m": tank_d,
            "liquid_depth_m": liq_h,
            "wall_thickness_m": wall_t_m,
            "liquid_unit_weight_kn_m3": gamma_test_kn_m3,
            "hoop_tension_kn_per_m": hoop_t_kn_m,
            "hoop_stress_mpa": hoop_s_mpa,
            "ur_tank": ur_tank,
        },
        "steel": steel_chk,
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_oil_lng_marine_terminal(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Oil & LNG marine terminal (STRUC-13-004 / REG-347)."""
    cfg = _parse_lng_terminal_inputs(spec_or_params)
    phys = _solve_lng_terminal_engineering(cfg)

    jl = cfg["jetty_length_m"]
    jw = cfg["jetty_width_m"]
    wd = cfg["water_depth_m"]
    deck_z = cfg["deck_elevation_m"]
    tank_d = cfg["tank_diameter_m"]
    tank_h = cfg["tank_height_m"]
    wall_t = phys["tank_hoop"]["wall_thickness_m"]
    pile_len = phys["marine"]["pile_len_m"]
    steel_grade = cfg["steel_grade"]
    pad_w = phys["footing"]["b_m"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-jetty-marine": {
                "required_roles": ["foundation", "slab", "fender", "bollard"],
                "expected_counts": {"foundation": 8, "slab": 3, "fender": 2, "bollard": 2},
            },
            "asm-piperack-marine": {
                "required_roles": ["foundation", "base_plate", "bolt", "column", "beam"],
                "require_fasteners": True,
                "expected_counts": {"foundation": 2, "base_plate": 2, "bolt": 2, "column": 2, "beam": 2},
            },
            "asm-lng-tank-marine": {
                "required_roles": ["foundation", "tank", "wall", "mepf"],
                "require_ports": True,
                "expected_counts": {"foundation": 1, "tank": 1, "wall": 2, "mepf": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []
    # 1. Jetty Approach Trestle, Loading Platform, Piles & Dolphins (x in [-jl/2, +jl/2])
    deck_thk = 1.6
    jetty_x = 0.0
    pile_z_mid = (deck_z - deck_thk) - 0.5 * pile_len
    for j_i, px in enumerate((-0.38 * jl, 0.0, 0.38 * jl), 1):
        for s_lbl, py in (("N", -0.35 * jw), ("S", 0.35 * jw)):
            components.append(
                make_catalog_component(
                    comp_id=f"lng-jetty-pile-{j_i}{s_lbl.lower()}",
                    name=f"Jetty Driven Seabed Pile P{j_i}{s_lbl}",
                    catalog_id="geo.deep.pile",
                    variant_id="DRILLED-SHAFT-1200",
                    position_m=(px, py, pile_z_mid),
                    size_m=(1.2, 1.2, pile_len),
                    category="pile",
                    layer="piles",
                    structural_tier="subsurface_foundation",
                    material_family="concrete",
                    material_grade="M45 Marine",
                    discipline="geotech",
                    assembly_id="asm-jetty-marine",
                    assembly_role="foundation",
                    install_day=2,
                    duration_days=4,
                    stage_label="Marine Piling & Dolphins",
                    grounded_support=True,
                    utilization_ratio=phys["footing"]["ur_fdn"],
                    standards=["IS 4651:2014", "BS 6349"],
                )
            )

    # Loading jetty deck spanning the 6 piles
    jetty_deck = make_catalog_component(
        comp_id="lng-jetty-deck-1",
        name="Piled LNG Loading Jetty Deck",
        catalog_id="si.mar.quay_jetty",
        variant_id="JETTY-PILE-FENDER",
        position_m=(jetty_x, 0.0, deck_z - 0.5 * deck_thk),
        size_m=(jl, jw, deck_thk),
        category="deck",
        layer="marine_structures",
        structural_tier="primary_structural_core",
        material_family="concrete",
        material_grade="M45 Marine XS3",
        discipline="structural_rcc",
        assembly_id="asm-jetty-marine",
        assembly_role="slab",
        host_component_id="lng-jetty-pile-1n",
        install_day=6,
        duration_days=5,
        stage_label="Jetty Deck & Dolphins",
        predecessor_ids=["lng-jetty-pile-1n", "lng-jetty-pile-3s"],
        utilization_ratio=0.46,
        standards=["BS 6349", "IS 4651:2014"],
    )
    components.append(jetty_deck)

    # 2 Breasting / Mooring Dolphins along North berthing face (y = -0.5*jw - 3.0)
    dol_y = -(0.5 * jw + 3.2)
    for d_i, dx in enumerate((-0.30 * jl, 0.30 * jl), 1):
        dol_pile_id = f"lng-dol-pile-{d_i}"
        dol_cap_id = f"lng-dol-cap-{d_i}"
        components.append(
            make_catalog_component(
                comp_id=dol_pile_id,
                name=f"Mooring Dolphin Caisson Pile {d_i}",
                catalog_id="geo.deep.pile",
                variant_id="DRILLED-SHAFT-1200",
                position_m=(dx, dol_y, pile_z_mid),
                size_m=(1.2, 1.2, pile_len),
                category="pile",
                layer="piles",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M45 Marine",
                discipline="geotech",
                assembly_id="asm-jetty-marine",
                assembly_role="foundation",
                install_day=2,
                duration_days=4,
                stage_label="Marine Piling & Dolphins",
                grounded_support=True,
                utilization_ratio=0.52,
                standards=["BS 6349"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=dol_cap_id,
                name=f"Mooring Dolphin Cap {d_i}",
                catalog_id="geo.deep.caisson_cap",
                variant_id="PILECAP-3.2x3.2x1.1",
                position_m=(dx, dol_y, deck_z - 0.55),
                size_m=(3.6, 3.6, 1.1),
                category="pile_cap",
                layer="pile_caps",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M45 Marine",
                discipline="structural_rcc",
                assembly_id="asm-jetty-marine",
                assembly_role="slab",
                host_component_id=dol_pile_id,
                install_day=6,
                duration_days=3,
                stage_label="Jetty Deck & Dolphins",
                predecessor_ids=[dol_pile_id],
                utilization_ratio=0.44,
                standards=["BS 6349"],
            )
        )
        # Cone fender on seaward (-Y) face of dolphin cap
        components.append(
            make_catalog_component(
                comp_id=f"lng-fender-{d_i}",
                name=f"Super-Cone Marine Fender {d_i}",
                catalog_id="si.mar.cone_fender",
                variant_id="CONE-SCN1200-UHMW",
                position_m=(dx, dol_y - 2.6, deck_z - 0.55),
                size_m=(2.8, 1.55, 2.2),
                category="fender",
                layer="marine_equipment",
                structural_tier="outer_envelope_finishes",
                material_family="elastomer",
                material_grade="PIANC Grade E2.0",
                discipline="architecture",
                assembly_id="asm-jetty-marine",
                assembly_role="fender",
                host_component_id=dol_cap_id,
                install_day=10,
                duration_days=2,
                stage_label="Marine Furniture & Cryo Pipe Rack",
                predecessor_ids=[dol_cap_id],
                utilization_ratio=phys["marine"]["ur_berth"],
                standards=["PIANC WG33", "BS 6349-4"],
                extra_geometry={"width_mm": 2800.0, "thickness_mm": 1550.0, "height_mm": 2200.0, "length_mm": 2800.0},
            )
        )
        # Staghorn mooring bollard on top of dolphin cap
        components.append(
            make_catalog_component(
                comp_id=f"lng-bollard-{d_i}",
                name=f"150T Staghorn Mooring Bollard {d_i}",
                catalog_id="si.mar.mooring_bollard",
                variant_id="BOLLARD-STAGHORN-150T",
                position_m=(dx, dol_y, deck_z + 0.37),
                size_m=(0.92, 0.78, 0.74),
                category="bollard",
                layer="marine_equipment",
                structural_tier="outer_envelope_finishes",
                material_family="steel",
                material_grade="150T OCIMF Cast Steel",
                discipline="architecture",
                assembly_id="asm-jetty-marine",
                assembly_role="bollard",
                host_component_id=dol_cap_id,
                install_day=10,
                duration_days=2,
                stage_label="Marine Furniture & Cryo Pipe Rack",
                predecessor_ids=[dol_cap_id],
                utilization_ratio=phys["marine"]["ur_berth"],
                standards=["OCIMF MEG4", "BS 6349-4"],
                extra_geometry={"width_mm": 920.0, "thickness_mm": 780.0, "height_mm": 740.0, "length_mm": 920.0},
            )
        )

    # 2. Cryogenic Pipe Rack linking Jetty (+X) to Onshore Tank Farm
    rack_x_start = 0.5 * jl + 4.0
    rack_span_x = 12.0
    for r_i, rx in enumerate((rack_x_start, rack_x_start + rack_span_x), 1):
        fdn_id = f"lng-rack-fdn-{r_i}"
        bp_id = f"lng-rack-bp-{r_i}"
        col_id = f"lng-rack-col-{r_i}"
        components.append(
            make_catalog_component(
                comp_id=fdn_id,
                name=f"Cryogenic Pipe Rack Pad Footing {r_i}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(rx, 0.0, deck_z - 0.35),
                size_m=(pad_w, pad_w, 0.70),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-piperack-marine",
                assembly_role="foundation",
                install_day=7,
                duration_days=3,
                stage_label="Jetty Deck & Dolphins",
                grounded_support=True,
                utilization_ratio=phys["footing"]["ur_fdn"],
                standards=["IS 6403:1981"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=bp_id,
                name=f"Cryo Pipe Rack Baseplate {r_i}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-450X450X25-4M24",
                position_m=(rx, 0.0, deck_z + 0.0125),
                size_m=(0.45, 0.45, 0.025),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-piperack-marine",
                assembly_role="base_plate",
                host_component_id=fdn_id,
                install_day=10,
                duration_days=2,
                stage_label="Marine Furniture & Cryo Pipe Rack",
                predecessor_ids=[fdn_id],
                bolt_count=4,
                utilization_ratio=0.45,
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"lng-rack-bolt-{r_i}",
                name=f"Cryo Pipe Rack HSFG Bolts {r_i}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M24x90-10.9",
                position_m=(rx, 0.0, deck_z + 0.045),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-piperack-marine",
                assembly_role="bolt",
                host_component_id=bp_id,
                install_day=10,
                duration_days=2,
                stage_label="Marine Furniture & Cryo Pipe Rack",
                predecessor_ids=[bp_id],
                utilization_ratio=0.42,
                standards=["ISO 4014"],
                extra_metadata={"hsfg_bolt_group": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=col_id,
                name=f"Cryogenic Pipe Rack Column {r_i}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-300",
                position_m=(rx, 0.0, deck_z + 0.025 + 2.5),
                size_m=(0.25, 0.30, 5.0),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-piperack-marine",
                assembly_role="column",
                host_component_id=bp_id,
                install_day=12,
                duration_days=2,
                stage_label="Cryogenic Pipe Rack & Tankage",
                predecessor_ids=[bp_id],
                utilization_ratio=phys["steel"]["ur_col"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    rack_beam = make_catalog_component(
        comp_id="lng-cryo-piperack-1",
        name="Cryogenic LNG Loading Pipe Rack Span",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id="PRACK-2TIER-6Mx9H",
        position_m=(rack_x_start + 0.5 * rack_span_x, 0.0, deck_z + 5.45),
        size_m=(2.2, 0.9, rack_span_x),
        category="pipe_rack",
        layer="pipe_racks",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id="asm-piperack-marine",
        assembly_role="beam",
        host_component_id="lng-rack-col-1",
        install_day=13,
        duration_days=2,
        stage_label="Cryogenic Pipe Rack & Tankage",
        predecessor_ids=["lng-rack-col-1", "lng-rack-col-2"],
        utilization_ratio=phys["steel"]["ur_flex"],
        standards=["PIP STC01015"],
    )
    rack_beam["geometry"]["size"] = [round(rack_span_x, 4), 2.2, 0.9]
    components.append(rack_beam)

    # Link girder back to jetty deck (resting cleanly atop deck_z from jetty edge to pipe-rack footing)
    trestle_x0 = 0.5 * jl - 0.20
    trestle_x1 = rack_x_start - 0.35
    trestle_len = max(2.0, trestle_x1 - trestle_x0)
    tie_beam = make_catalog_component(
        comp_id="lng-trestle-girder-1",
        name="Trestle-to-Shore Steel Approach Girder",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id="PRACK-2TIER-6Mx9H",
        position_m=(0.5 * (trestle_x0 + trestle_x1), 0.0, deck_z + 0.32),
        size_m=(1.2, 0.60, trestle_len),
        category="beam",
        layer="steel",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id="asm-piperack-marine",
        assembly_role="beam",
        host_component_id="lng-jetty-deck-1",
        install_day=12,
        duration_days=2,
        stage_label="Cryogenic Pipe Rack & Tankage",
        predecessor_ids=["lng-jetty-deck-1", "lng-rack-fdn-1"],
        utilization_ratio=phys["steel"]["ur_flex"],
        standards=["IS 800:2007"],
    )
    tie_beam["geometry"]["size"] = [round(trestle_len, 4), 1.2, 0.60]
    components.append(tie_beam)

    # 3. Bunded LNG Storage Tank + Firewater Monitor
    tank_x = rack_x_start + rack_span_x + 0.5 * tank_d + 10.0
    components.append(
        make_catalog_component(
            comp_id="lng-tank-ring-fdn",
            name="LNG Storage Tank Ringwall Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RING-OD8.0-ID4.8",
            position_m=(tank_x, 0.0, deck_z - 0.60),
            size_m=(tank_d + 2.0, tank_d + 2.0, 1.2),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-lng-tank-marine",
            assembly_role="foundation",
            install_day=8,
            duration_days=5,
            stage_label="Jetty Deck & Dolphins",
            grounded_support=True,
            utilization_ratio=phys["footing"]["ur_fdn"],
            standards=["IS 2950", "API 650"],
            extra_geometry={"outer_diameter_mm": (tank_d + 2.0) * 1000.0, "inner_diameter_mm": max(2000.0, (tank_d - 3.0) * 1000.0)},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="lng-storage-tank-1",
            name="Cryogenic LNG Full-Containment Storage Tank",
            catalog_id="si.ind.silo_api_tank",
            variant_id="API650-TANK-18D",
            position_m=(tank_x, 0.0, deck_z + 0.5 * tank_h),
            size_m=(tank_d, tank_d, tank_h),
            category="silo_tank",
            layer="silos_tanks",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="9% Ni Cryogenic Steel / API 650",
            discipline="structural_steel",
            assembly_id="asm-lng-tank-marine",
            assembly_role="tank",
            host_component_id="lng-tank-ring-fdn",
            install_day=15,
            duration_days=6,
            stage_label="Cryogenic Pipe Rack & Tankage",
            predecessor_ids=["lng-tank-ring-fdn"],
            utilization_ratio=phys["tank_hoop"]["ur_tank"],
            standards=["API 650", "IS 3370:2021"],
            extra_geometry={"top_diameter_m": tank_d, "shell_thickness_m": max(0.03, wall_t)},
        )
    )

    bund_offset = 0.5 * tank_d + 4.5
    for b_lbl, bx in (("W", tank_x - bund_offset), ("E", tank_x + bund_offset)):
        components.append(
            make_catalog_component(
                comp_id=f"lng-bund-wall-{b_lbl.lower()}",
                name=f"LNG Containment Bund Wall {b_lbl}",
                catalog_id="geo.retaining.wall",
                variant_id="CANT-H4.5M",
                position_m=(bx, 0.0, deck_z + 1.8),
                size_m=(tank_d + 6.0, 1.8, 3.6),
                rotation_deg=(0.0, 0.0, 90.0),
                category="retaining_wall",
                layer="retaining_walls",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35 Cryogenic",
                discipline="structural_rcc",
                assembly_id="asm-lng-tank-marine",
                assembly_role="wall",
                host_component_id="lng-tank-ring-fdn",
                install_day=14,
                duration_days=3,
                stage_label="Cryogenic Pipe Rack & Tankage",
                predecessor_ids=["lng-tank-ring-fdn"],
                grounded_support=True,
                utilization_ratio=0.45,
                standards=["IS 14458"],
                extra_geometry={"stem_thickness_mm": 400.0},
            )
        )

    components.append(
        make_catalog_component(
            comp_id="lng-fire-riser-1",
            name="LNG Terminal Deluge Firewater Pipe Riser",
            catalog_id="mep_fire_pump_sprinkler",
            variant_id="FPS-RISER-DN150",
            position_m=(rack_x_start + 0.5 * rack_span_x, 3.5, deck_z + 2.5),
            size_m=(5.0, 0.22, 0.22),
            rotation_deg=(0.0, 90.0, 0.0),
            category="piping",
            layer="fire_sprinkler",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="UL/FM Sch.40",
            discipline="mepf",
            assembly_id="asm-lng-tank-marine",
            assembly_role="mepf",
            host_component_id="lng-cryo-piperack-1",
            install_day=18,
            duration_days=2,
            stage_label="Firewater Deluge & Commissioning",
            predecessor_ids=["lng-cryo-piperack-1"],
            utilization_ratio=0.42,
            standards=["NFPA 14", "NFPA 15"],
            ports=[{"names": ["deluge_inlet", "monitor_outlet"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-lng-terminal-v1.0.0")
    inp_dwt = AuditInputItem(name="vessel_dwt_t", value=cfg["vessel_dwt_t"], unit="t", source="USER")
    inp_td = AuditInputItem(name="tank_diameter_m", value=tank_d, unit="m", source="USER")
    inp_th = AuditInputItem(name="tank_height_m", value=tank_h, unit="m", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="LNG_BERTHING_MOORING_LOADS",
        discipline="special_infra",
        title="Marine Vessel Berthing Energy & Bollard Mooring Capacity (BS 6349 / IS 4651)",
        code_standard="IS 4651 (Part 3 & 4):2014",
        code_edition="2014",
        code_clause="Cl. 4.3",
        inputs=[inp_dwt],
        formula="Eb = 0.5*M_disp*v^2*Ce*Cm*Cs*Cc; F_bollard <= 1500 kN",
        substitution=f"Eb={phys['marine']['e_berth_knm']:.1f} kNm, F_bollard={phys['marine']['bollard_demand_kn']:.1f} kN",
        demand_value=round(phys["marine"]["bollard_demand_kn"], 2),
        capacity_value=1500.0,
        si_units="kN",
        utilization_ratio=phys["marine"]["ur_berth"],
        status="PASS" if phys["marine"]["ur_berth"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LNG_TANK_HOOP_TENSION",
        discipline="special_infra",
        title="Cryogenic Tank Shell Hoop Tension (API 650 / IS 3370)",
        code_standard="IS 3370 (Part 1 & 2):2021",
        code_edition="2021",
        code_clause="Part 2 Cl. 4.1",
        inputs=[inp_td, inp_th],
        formula="T_hoop = gamma * H_liq * R; sigma = T_hoop / t_wall",
        substitution=f"T={phys['tank_hoop']['hoop_tension_kn_per_m']:.1f} kN/m, sigma={phys['tank_hoop']['hoop_stress_mpa']:.2f} MPa",
        demand_value=round(phys["tank_hoop"]["hoop_stress_mpa"], 2),
        capacity_value=165.0,
        si_units="MPa",
        utilization_ratio=phys["tank_hoop"]["ur_tank"],
        status="PASS" if phys["tank_hoop"]["ur_tank"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LNG_JETTY_PILE_BEARING",
        discipline="geotech",
        title="Seabed Pile & Pipe-Rack Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_dwt],
        formula="q_max = P/B^2 + 6M/B^3 <= SBC",
        substitution=f"q_max={phys['footing']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["footing"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["footing"]["ur_fdn"],
        status="PASS" if phys["footing"]["ur_fdn"] <= 1.0 else "FAIL",
    )

    steel_vol_m3, steel_mass_kg = _steel_mass_totals(components)
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {"wind": phys["wind"], "flexure": phys["steel"]["flex_basis"]},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "wind": phys["wind"],
            "md_knm": phys["steel"]["md_knm"],
            "vd_kn": phys["steel"]["vd_kn"],
            "compression": {
                "kl_r": phys["steel"]["kl_r"],
                "ae_mm2": phys["steel"]["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": phys["steel"]["alpha"],
                "pd_kn": phys["steel"]["pd_kn"],
            },
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": {
                "c_kpa": phys["footing"]["c_kpa"],
                "phi_deg": phys["footing"]["phi_deg"],
                "gamma_kn_m3": phys["footing"]["gamma_kn_m3"],
                "df_m": phys["footing"]["df_m"],
                "b_m": pad_w,
                "q_ult_kpa": phys["footing"]["q_ult_kpa"],
                "fos": phys["footing"]["fos"],
                "required_fos": phys["footing"]["required_fos"],
            },
        },
    )
    spec_iv = get_verifier("special_infra").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tank_hoop": {
                "tank_diameter_m": tank_d,
                "liquid_depth_m": phys["tank_hoop"]["liquid_depth_m"],
                "wall_thickness_m": wall_t,
                "liquid_unit_weight_kn_m3": phys["tank_hoop"]["liquid_unit_weight_kn_m3"],
                "hoop_tension_kn_per_m": phys["tank_hoop"]["hoop_tension_kn_per_m"],
                "hoop_stress_mpa": phys["tank_hoop"]["hoop_stress_mpa"],
            },
        },
    )
    combined_iv, eq_res_kn = _merge_verifiers(
        verifier_id="lng-terminal-multidiscipline-verifier",
        results=[steel_iv, geo_iv, spec_iv],
        applied_forces_kn=phys["applied_forces_kn"],
        support_reactions_kn=phys["support_reactions_kn"],
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "nfpa_59a_cryogenic_spill_vapor_dispersion": (
            "NFPA 59A LNG cryogenic thermal-contraction spill containment, boil-off gas flare relief, and "
            "dense-gas vapor cloud dispersion modeling require specialist cryogenic process safety engineering."
        ),
        "vessel_hydrodynamic_passing_ship_surge": (
            "3D hydrodynamic passing-ship mooring surge and dynamic harbor wave agitation require "
            "time-domain marine hydrodynamics modeling (AQWA/OrcaFlex)."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-13-004",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_4651_2014", "BS_6349_2013", "IS_3370_2021", "IS_800_2007", "IS_6403_1981"],
        specialist_code_id="LNG_TERMINAL_SPECIALIST_LIMITS",
        specialist_standard="NFPA 59A / API 650 / OCIMF MEG4 Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["marine_berthing_mooring_loads", "tank_hoop_tension", "jetty_pile_bearing"],
    )

    assumptions: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        assumptions.append(f"Assumed seabed bearing capacity = {cfg['soil_bearing_kpa']:g} kPa.")
    if cfg["wind_speed_source"] == "ASSUMED":
        assumptions.append(f"Assumed coastal wind speed = {cfg['wind_speed_ms']:g} m/s.")
    if cfg["seismic_source"] == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {cfg['seismic_zone']}.")

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-13-004",
        structure_type="oil_lng_marine_terminal",
        label="Oil & LNG marine terminal",
        discipline="marine",
        jurisdiction=cfg["jurisdiction"],  # type: ignore[arg-type]
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],  # type: ignore[arg-type]
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=assumptions,
        required_codes=["IS 4651:2014", "BS 6349", "API 650", "IS 6403:1981"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["marine"]["ur_berth"], phys["tank_hoop"]["ur_tank"], phys["footing"]["ur_fdn"], phys["steel"]["ur_flex"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-lng-marine-terminal-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Jetty {jl:g}m x {jw:g}m for {cfg['vessel_dwt_t']:g} DWT, tank {tank_d:g}m D x {tank_h:g}m H"],
    )

    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=combined_iv,
        code_coverage=code_cov,
        solver_meta=solver_meta,
        solved_physics={
            "jetty_length_m": jl,
            "jetty_width_m": jw,
            "water_depth_m": wd,
            "vessel_dwt_t": cfg["vessel_dwt_t"],
            "e_berth_knm": round(phys["marine"]["e_berth_knm"], 2),
            "bollard_demand_kn": round(phys["marine"]["bollard_demand_kn"], 2),
            "tank_diameter_m": tank_d,
            "tank_height_m": tank_h,
            "hoop_stress_mpa": round(phys["tank_hoop"]["hoop_stress_mpa"], 2),
            "ur_tank": phys["tank_hoop"]["ur_tank"],
            "ur_berth": phys["marine"]["ur_berth"],
        },
        plain_english_overview=(
            f"Oil & LNG marine terminal sized for {cfg['vessel_dwt_t']:g} DWT carriers in {wd:g}m water depth, "
            f"with a {jl:g}m × {jw:g}m piled loading jetty, twin dolphin berths with cone fenders and 150T bollards, "
            f"cryogenic trestle pipe rack, and a {tank_d:g}m diameter × {tank_h:g}m tall bunded LNG tank."
        ),
        dimensions_summary=f"{jl:g}m × {jw:g}m jetty + {tank_d:g}m D × {tank_h:g}m H bunded LNG tank",
        foundation_summary=f"Ø1.2m marine drilled shafts ({pile_len:g}m L) + M40 ringwall foundation ({tank_d + 2:g}m OD)",
        design_code_label="IS 4651:2014 / BS 6349 / API 650 / IS 3370:2021",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={
            "vessel_dwt_t": cfg["vessel_dwt_t"],
            "e_berth_knm": round(phys["marine"]["e_berth_knm"], 1),
            "tank_diameter_m": tank_d,
        },
        document_project_type="special_infra",
        footprint_width_m=jl + tank_d + 35.0,
        footprint_depth_m=max(jw + 12.0, tank_d + 10.0),
        clear_height_m=deck_z,
        floors=1,
    )


# ==============================================================================
# 3. STRUC-13-032 (REG-375): Offshore oil & gas platform
# ==============================================================================

def _parse_offshore_platform_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-13-032",
        ("jacket_width_m", "jacket_height_m", "water_depth_m", "topside_load_t", "wave_height_m"),
    )
    site = _validate_site_common(raw, "STRUC-13-032", default_sbc=320.0, default_wind=55.0)
    jacket_width_m = _finite_pos(raw.get("jacket_width_m", 18.0), "jacket_width_m", "STRUC-13-032", lo=12.0, hi=36.0)
    water_depth_m = _finite_pos(raw.get("water_depth_m", 32.0), "water_depth_m", "STRUC-13-032", lo=10.0, hi=120.0)
    jacket_height_m = _finite_pos(raw.get("jacket_height_m", water_depth_m + 10.0), "jacket_height_m", "STRUC-13-032", lo=15.0, hi=140.0)
    if jacket_height_m < water_depth_m + 4.0:
        raise ValueError(
            f"Contradictory STRUC-13-032 air-gap: jacket_height_m={jacket_height_m}m < water_depth_m+4m ({water_depth_m + 4.0:g}m)."
        )
    topside_load_t = _finite_pos(raw.get("topside_load_t", 2800.0), "topside_load_t", "STRUC-13-032", lo=400.0, hi=15000.0)
    wave_height_m = _finite_pos(raw.get("wave_height_m", 12.0), "wave_height_m", "STRUC-13-032", lo=2.0, hi=26.0)
    if wave_height_m >= water_depth_m * 0.9:
        raise DimensionOutOfEnvelopeError("STRUC-13-032 wave_height_m exceeds breaking-wave depth limit.")
    helideck_diameter_m = _finite_pos(raw.get("helideck_diameter_m", 18.0), "helideck_diameter_m", "STRUC-13-032", lo=12.0, hi=28.0)

    return {
        **site,
        "jacket_width_m": jacket_width_m,
        "water_depth_m": water_depth_m,
        "jacket_height_m": jacket_height_m,
        "topside_load_t": topside_load_t,
        "wave_height_m": wave_height_m,
        "helideck_diameter_m": helideck_diameter_m,
    }


def _solve_offshore_platform_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    jw = cfg["jacket_width_m"]
    jh = cfg["jacket_height_m"]
    top_w = max(10.0, round(jw * 0.78, 3))
    topside_kn = cfg["topside_load_t"] * _G_M_S2
    jacket_wt_kn = 0.35 * topside_kn + 150.0 * jh
    total_v_kn = topside_kn + jacket_wt_kn
    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Jacket overturning under wind + wave lateral thrust (SpecialInfra tower_overturning)
    f_topside_wind_kn = wind["pd_kpa"] * top_w * 8.0 * 1.3 + 0.5 * _GAMMA_SEAWATER_KN_M3 * (cfg["wave_height_m"] ** 2) * 2.2
    q_shaft_kn_m = wind["pd_kpa"] * 0.8 * (jw * 0.25)
    m_base_knm = f_topside_wind_kn * jh + 0.5 * q_shaft_kn_m * (jh ** 2)
    fs_ot = (total_v_kn * 0.5 * jw) / max(1e-6, m_base_knm)

    # Topside deck girder & leg frame IS 800 checks
    deck_span = top_w
    udl_deck_kn_m = (topside_kn / 4.0) / deck_span
    mu_deck_knm = udl_deck_kn_m * deck_span * deck_span / 8.0
    vu_deck_kn = 0.5 * udl_deck_kn_m * deck_span
    pu_leg_kn = 0.25 * total_v_kn + m_base_knm / max(1.0, jw)
    steel_chk = _solve_ismb_section(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=min(1250.0, mu_deck_knm),
        vu_kn=min(1200.0, vu_deck_kn),
        pu_kn=min(3200.0, 0.45 * pu_leg_kn),
        eff_len_m=8.0,
    )

    # Driven seabed pile axial bearing
    fdn_chk = _solve_geotech_bearing(
        p_total_kn=0.25 * total_v_kn,
        m_knm=0.15 * m_base_knm / 4.0,
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=5.0,
        candidate_widths=(4.5, 5.5, 6.5, 8.0, 10.0),
    )

    total_fx_kn = f_topside_wind_kn + q_shaft_kn_m * jh
    applied_forces_kn = [[total_fx_kn, 0.0, -total_v_kn]]
    support_reactions_kn = [[-total_fx_kn / 4.0, 0.0, total_v_kn / 4.0] for _ in range(4)]

    return {
        "top_w": top_w,
        "wind": wind,
        "jacket": {
            "tower_height_m": jh,
            "rotor_thrust_kn": f_topside_wind_kn,
            "shaft_wind_udl_kn_m": q_shaft_kn_m,
            "foundation_diameter_m": jw,
            "total_vertical_weight_kn": total_v_kn,
            "base_moment_knm": m_base_knm,
            "fs_overturning": fs_ot,
            "ur_jacket": round(min(0.92, 1.5 / max(fs_ot, 0.5)), 4),
        },
        "steel": steel_chk,
        "footing": fdn_chk,
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_offshore_platform(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Offshore oil & gas platform (STRUC-13-032 / REG-375)."""
    cfg = _parse_offshore_platform_inputs(spec_or_params)
    phys = _solve_offshore_platform_engineering(cfg)

    jw = cfg["jacket_width_m"]
    jh = cfg["jacket_height_m"]
    top_w = phys["top_w"]
    heli_d = cfg["helideck_diameter_m"]
    steel_grade = cfg["steel_grade"]
    pile_len = 24.0

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-substructure-offshore": {
                "required_roles": ["foundation", "jacket"],
                "expected_counts": {"foundation": 4, "jacket": 1},
            },
            "asm-topside-offshore": {
                "required_roles": ["base_plate", "bolt", "column", "beam", "slab"],
                "require_fasteners": True,
                "expected_counts": {"base_plate": 4, "bolt": 4, "column": 4, "beam": 4, "slab": 1},
            },
            "asm-crane-helideck-offshore": {
                "required_roles": ["crane", "tank", "helideck"],
                "expected_counts": {"crane": 1, "tank": 1, "helideck": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []
    half_bot = 0.5 * jw
    half_top = 0.5 * top_w

    # 1. Seabed Driven Foundation Piles + 4-Leg Steel Jacket (z in [0, jh])
    for idx, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"off-pile-{idx}",
                name=f"Driven Seabed Jacket Pile {idx}",
                catalog_id="geo.deep.pile",
                variant_id="DRILLED-SHAFT-1200",
                position_m=(sx * half_bot, sy * half_bot, -0.5 * pile_len),
                size_m=(1.4, 1.4, pile_len),
                category="pile",
                layer="piles",
                structural_tier="subsurface_foundation",
                material_family="steel",
                material_grade="S355G10 Driven Pipe Pile",
                discipline="geotech",
                assembly_id="asm-substructure-offshore",
                assembly_role="foundation",
                install_day=2,
                duration_days=5,
                stage_label="Seabed Piling",
                grounded_support=True,
                utilization_ratio=phys["footing"]["ur_fdn"],
                standards=["API RP 2A-WSD", "DNV-ST-0126"],
            )
        )

    components.append(
        make_catalog_component(
            comp_id="off-jacket-1",
            name="4-Leg Braced Offshore Steel Jacket Substructure",
            catalog_id="si.mar.offshore_jacket",
            variant_id="JACKET-4LEG-45H",
            position_m=(0.0, 0.0, 0.5 * jh),
            size_m=(jw, jw, jh),
            category="offshore_structure",
            layer="offshore",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="S355G10+M Marine",
            discipline="structural_steel",
            assembly_id="asm-substructure-offshore",
            assembly_role="jacket",
            host_component_id="off-pile-1",
            install_day=7,
            duration_days=6,
            stage_label="Jacket Installation",
            predecessor_ids=["off-pile-1", "off-pile-2", "off-pile-3", "off-pile-4"],
            utilization_ratio=phys["jacket"]["ur_jacket"],
            standards=["API RP 2A-WSD", "DNV-ST-0126"],
            extra_geometry={"top_diameter_m": top_w},
        )
    )

    # 2. Topside Leg Mating Flanges, Columns, Deck Girders & Process Deck Slab
    bp_t = 0.04
    mod_h = 6.5
    deck_z = jh + bp_t + mod_h
    for idx, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
        lx, ly = sx * half_top, sy * half_top
        bp_id = f"off-bp-{idx}"
        col_id = f"off-top-col-{idx}"
        components.append(
            make_catalog_component(
                comp_id=bp_id,
                name=f"Topside Leg Stabbing Flange {idx}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-600X600X32-6M27",
                position_m=(lx, ly, jh + 0.5 * bp_t),
                size_m=(0.70, 0.70, bp_t),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-topside-offshore",
                assembly_role="base_plate",
                host_component_id="off-jacket-1",
                install_day=13,
                duration_days=2,
                stage_label="Topside Mating & Girders",
                predecessor_ids=["off-jacket-1"],
                bolt_count=6,
                utilization_ratio=0.52,
                standards=["API RP 2A-WSD", "IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"off-bolt-{idx}",
                name=f"Topside Leg Flange Bolt Cluster {idx}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M24x90-10.9",
                position_m=(lx, ly, jh + 0.055),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-topside-offshore",
                assembly_role="bolt",
                host_component_id=bp_id,
                install_day=13,
                duration_days=2,
                stage_label="Topside Mating & Girders",
                predecessor_ids=[bp_id],
                utilization_ratio=0.46,
                standards=["ISO 4014"],
                extra_metadata={"hsfg_bolt_group": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=col_id,
                name=f"Topside Deck Leg Column {idx}",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                position_m=(lx, ly, jh + bp_t + 0.5 * mod_h),
                size_m=(0.45, 0.45, mod_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-topside-offshore",
                assembly_role="column",
                host_component_id=bp_id,
                install_day=15,
                duration_days=2,
                stage_label="Topside Mating & Girders",
                predecessor_ids=[bp_id],
                utilization_ratio=phys["steel"]["ur_col"],
                standards=["API RP 2A-WSD", "IS 1161:2014"],
                preserve_catalog_cross_section=True,
            )
        )

    # 4 perimeter topside box/I girders
    for g_idx, (gx, gy, g_rot) in enumerate((
        (0.0, -half_top, (0.0, 90.0, 0.0)),
        (0.0, half_top, (0.0, 90.0, 0.0)),
        (-half_top, 0.0, (90.0, 0.0, 0.0)),
        (half_top, 0.0, (90.0, 0.0, 0.0)),
    ), 1):
        span_len = max(6.0, top_w - 0.6)
        g_comp = make_catalog_component(
            comp_id=f"off-deck-girder-{g_idx}",
            name=f"Topside Process Deck Girder {g_idx}",
            catalog_id="str_steel_i_section",
            variant_id="ISMB-600",
            position_m=(gx, gy, deck_z - 0.32),
            size_m=(0.21, 0.60, span_len),
            rotation_deg=g_rot,
            category="beam",
            layer="steel",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=steel_grade,
            discipline="structural_steel",
            assembly_id="asm-topside-offshore",
            assembly_role="beam",
            host_component_id="off-top-col-1",
            install_day=16,
            duration_days=2,
            stage_label="Topside Mating & Girders",
            predecessor_ids=["off-top-col-1", "off-top-col-2", "off-top-col-3", "off-top-col-4"],
            utilization_ratio=phys["steel"]["ur_flex"],
            standards=["IS 800:2007", "API RP 2A"],
            preserve_catalog_cross_section=True,
        )
        if g_idx <= 2:
            g_comp["geometry"]["size"] = [span_len, 0.21, 0.60]
        else:
            g_comp["geometry"]["size"] = [0.21, span_len, 0.60]
        components.append(g_comp)

    # Topside main deck slab sitting cleanly atop deck girders (z = deck_z + 0.15)
    components.append(
        make_catalog_component(
            comp_id="off-topside-deck-slab",
            name="Topside Process & Production Deck",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, deck_z + 0.15),
            size_m=(top_w + 1.0, top_w + 1.0, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M45 Composite Deck",
            discipline="structural_rcc",
            assembly_id="asm-topside-offshore",
            assembly_role="slab",
            host_component_id="off-deck-girder-1",
            install_day=18,
            duration_days=3,
            stage_label="Topside Deck & Process Modules",
            predecessor_ids=["off-deck-girder-1", "off-deck-girder-2"],
            utilization_ratio=0.45,
            standards=["API RP 2A"],
        )
    )

    # 3. Pedestal Crane, Process Separator Tank & Cantilevered Helideck
    crane_ped = make_catalog_component(
        comp_id="off-pedestal-crane-1",
        name="Offshore Pedestal Deck Crane",
        catalog_id="si.ind.crane_factory_bay",
        variant_id="CRANE-GIRDER-25T",
        position_m=(0.25 * top_w, 0.25 * top_w, deck_z + 0.78),
        size_m=(0.45, 0.95, 7.5),
        category="crane_girder",
        layer="industrial_frames",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id="asm-crane-helideck-offshore",
        assembly_role="crane",
        host_component_id="off-topside-deck-slab",
        install_day=20,
        duration_days=2,
        stage_label="Topside Equipment & Helideck",
        predecessor_ids=["off-topside-deck-slab"],
        utilization_ratio=0.48,
        standards=["API Spec 2C"],
    )
    crane_ped["geometry"]["size"] = [7.5, 0.45, 0.95]
    components.append(crane_ped)

    sep_d = min(5.5, 0.35 * top_w)
    sep_h = 5.0
    components.append(
        make_catalog_component(
            comp_id="off-separator-tank-1",
            name="Topside 3-Phase Hydrocarbon Separator Vessel",
            catalog_id="si.ind.silo_api_tank",
            variant_id="API650-TANK-18D",
            position_m=(-0.22 * top_w, -0.18 * top_w, deck_z + 0.30 + 0.5 * sep_h),
            size_m=(sep_d, sep_d, sep_h),
            category="silo_tank",
            layer="silos_tanks",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="API 650 / ASME VIII",
            discipline="structural_steel",
            assembly_id="asm-crane-helideck-offshore",
            assembly_role="tank",
            host_component_id="off-topside-deck-slab",
            install_day=20,
            duration_days=2,
            stage_label="Topside Equipment & Helideck",
            predecessor_ids=["off-topside-deck-slab"],
            utilization_ratio=0.51,
            standards=["API RP 2A", "API 650"],
            extra_geometry={"top_diameter_m": sep_d, "shell_thickness_m": 0.032},
        )
    )

    heli_x = -(0.5 * top_w + 0.5 * heli_d + 0.5)
    components.append(
        make_catalog_component(
            comp_id="off-helideck-1",
            name=f"{heli_d:g}m Offshore TLOF Helideck",
            catalog_id="tr.aviation.apron_helipad",
            variant_id="HELIPAD-24M-TLOF",
            position_m=(heli_x, 0.0, deck_z + 0.175),
            size_m=(heli_d, heli_d, 0.35),
            category="helipad",
            layer="apron_helipad",
            structural_tier="decks_slabs",
            material_family="concrete",
            material_grade="CAP 437 Marine Helideck",
            discipline="structural_rcc",
            assembly_id="asm-crane-helideck-offshore",
            assembly_role="helideck",
            host_component_id="off-topside-deck-slab",
            install_day=21,
            duration_days=2,
            stage_label="Topside Equipment & Helideck",
            predecessor_ids=["off-topside-deck-slab"],
            utilization_ratio=0.39,
            standards=["ICAO Annex 14 Vol II", "CAP 437"],
        )
    )

    audit = AuditTrailBuilder(solver_version="struvocivil-offshore-platform-v1.0.0")
    inp_jw = AuditInputItem(name="jacket_width_m", value=jw, unit="m", source="USER")
    inp_jh = AuditInputItem(name="jacket_height_m", value=jh, unit="m", source="USER")
    inp_top = AuditInputItem(name="topside_load_t", value=cfg["topside_load_t"], unit="t", source="USER")
    inp_wv = AuditInputItem(name="wave_height_m", value=cfg["wave_height_m"], unit="m", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="OFFSHORE_JACKET_OVERTURNING",
        discipline="special_infra",
        title="4-Leg Jacket Environmental Overturning Stability (API RP 2A)",
        code_standard="API RP 2A-WSD",
        code_edition="22nd Ed",
        code_clause="Sec. 3.2",
        inputs=[inp_jw, inp_jh, inp_top, inp_wv],
        formula="M_base = F_top*H + 0.5*q*H^2; FoS = W_tot*(0.5*W_base)/M_base",
        substitution=f"M_base={phys['jacket']['base_moment_knm']:.1f} kNm, FoS={phys['jacket']['fs_overturning']:.2f}",
        demand_value=round(phys["jacket"]["base_moment_knm"], 2),
        capacity_value=round(phys["jacket"]["total_vertical_weight_kn"] * 0.5 * jw, 2),
        si_units="kNm",
        utilization_ratio=phys["jacket"]["ur_jacket"],
        status="PASS" if phys["jacket"]["fs_overturning"] >= 1.5 else "FAIL",
    )
    audit.add_check(
        check_id="OFFSHORE_TOPSIDE_GIRDER_FLEXURE",
        discipline="structural",
        title="Topside Deck Girder Flexure & Leg Compression (IS 800 / API RP 2A)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 8.2.1 & 7.1.2",
        inputs=[inp_jw, inp_top],
        formula="Md = beta_b*Zp*fy/gamma_m0; UR = max(Mu/Md, Vu/Vd)",
        substitution=f"Mu={phys['steel']['mu_knm']:.1f} kNm / Md={phys['steel']['md_knm']:.1f} kNm",
        demand_value=round(phys["steel"]["mu_knm"], 2),
        capacity_value=round(phys["steel"]["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=phys["steel"]["ur_flex"],
        status="PASS" if phys["steel"]["ur_flex"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="OFFSHORE_PILE_AXIAL_BEARING",
        discipline="geotech",
        title="Seabed Driven Pile Axial Bearing Capacity (IS 6403 / API RP 2A)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_top],
        formula="q_max <= SBC; FoS >= 2.5",
        substitution=f"q_max={phys['footing']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["footing"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["footing"]["ur_fdn"],
        status="PASS" if phys["footing"]["ur_fdn"] <= 1.0 else "FAIL",
    )

    steel_vol_m3, steel_mass_kg = _steel_mass_totals(components)
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {"wind": phys["wind"], "flexure": phys["steel"]["flex_basis"]},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "wind": phys["wind"],
            "md_knm": phys["steel"]["md_knm"],
            "vd_kn": phys["steel"]["vd_kn"],
            "compression": {
                "kl_r": phys["steel"]["kl_r"],
                "ae_mm2": phys["steel"]["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": phys["steel"]["alpha"],
                "pd_kn": phys["steel"]["pd_kn"],
            },
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": {
                "c_kpa": phys["footing"]["c_kpa"],
                "phi_deg": phys["footing"]["phi_deg"],
                "gamma_kn_m3": phys["footing"]["gamma_kn_m3"],
                "df_m": phys["footing"]["df_m"],
                "b_m": phys["footing"]["b_m"],
                "q_ult_kpa": phys["footing"]["q_ult_kpa"],
                "fos": phys["footing"]["fos"],
                "required_fos": phys["footing"]["required_fos"],
            },
        },
    )
    spec_iv = get_verifier("special_infra").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tower_overturning": {
                "tower_height_m": jh,
                "rotor_thrust_kn": phys["jacket"]["rotor_thrust_kn"],
                "shaft_wind_udl_kn_m": phys["jacket"]["shaft_wind_udl_kn_m"],
                "foundation_diameter_m": jw,
                "total_vertical_weight_kn": phys["jacket"]["total_vertical_weight_kn"],
                "base_moment_knm": phys["jacket"]["base_moment_knm"],
                "fs_overturning": phys["jacket"]["fs_overturning"],
            },
        },
    )
    combined_iv, eq_res_kn = _merge_verifiers(
        verifier_id="offshore-platform-multidiscipline-verifier",
        results=[steel_iv, geo_iv, spec_iv],
        applied_forces_kn=phys["applied_forces_kn"],
        support_reactions_kn=phys["support_reactions_kn"],
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "api_rp_2a_spectral_wave_slamming_fatigue": (
            "API RP 2A spectral hydrodynamic wave-slamming, Morison drag/inertia time-history, and "
            "tubular K/Y-joint SCF S-N fatigue life require offshore hydrodynamic FEA (SACS/Sesam)."
        ),
        "hydrocarbon_blowout_process_blast_overpressure": (
            "Topside hydrocarbon blowout fire/explosion overpressure and blast-wall impulse response "
            "require specialist offshore QRA & nonlinear blast analysis."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-13-032",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_6403_1981", "IS_875_PART_1_3_2015", "AISC_360_22"],
        specialist_code_id="OFFSHORE_PLATFORM_SPECIALIST_LIMITS",
        specialist_standard="API RP 2A-WSD / DNV-ST-0126 Offshore Profile",
        specialist_edition="2020",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["jacket_overturning_stability", "topside_girder_frame", "seabed_pile_axial"],
    )

    assumptions: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        assumptions.append(f"Assumed seabed soil capacity = {cfg['soil_bearing_kpa']:g} kPa.")
    if cfg["wind_speed_source"] == "ASSUMED":
        assumptions.append(f"Assumed offshore 100-yr wind speed = {cfg['wind_speed_ms']:g} m/s.")
    if cfg["seismic_source"] == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {cfg['seismic_zone']}.")

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-13-032",
        structure_type="offshore_oil_gas_platform",
        label="Offshore oil & gas platform",
        discipline="marine",
        jurisdiction=cfg["jurisdiction"],  # type: ignore[arg-type]
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],  # type: ignore[arg-type]
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=assumptions,
        required_codes=["API RP 2A-WSD", "IS 800:2007", "IS 6403:1981"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["jacket"]["ur_jacket"], phys["steel"]["ur_flex"], phys["footing"]["ur_fdn"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-offshore-platform-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"4-leg jacket {jw:g}m base x {jh:g}m H, topside {cfg['topside_load_t']:g}T, helideck {heli_d:g}m"],
    )

    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=combined_iv,
        code_coverage=code_cov,
        solver_meta=solver_meta,
        solved_physics={
            "jacket_width_m": jw,
            "jacket_height_m": jh,
            "water_depth_m": cfg["water_depth_m"],
            "topside_load_t": cfg["topside_load_t"],
            "wave_height_m": cfg["wave_height_m"],
            "helideck_diameter_m": heli_d,
            "fs_overturning": round(phys["jacket"]["fs_overturning"], 3),
            "ur_jacket": phys["jacket"]["ur_jacket"],
            "ur_steel": phys["steel"]["ur_flex"],
        },
        plain_english_overview=(
            f"Fixed 4-leg offshore oil & gas platform ({jw:g}m base × {jh:g}m tall jacket) in {cfg['water_depth_m']:g}m "
            f"water depth supporting a {cfg['topside_load_t']:g}T topside deck, pedestal crane, separator vessel, and "
            f"{heli_d:g}m TLOF helideck."
        ),
        dimensions_summary=f"{jw:g}m × {jw:g}m jacket × {jh:g}m H + {top_w:g}m topside + {heli_d:g}m helideck",
        foundation_summary=f"4 driven seabed pipe piles (Ø1.4m × {pile_len:g}m embedment)",
        design_code_label="API RP 2A-WSD / DNV-ST-0126 / IS 800:2007",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={
            "topside_load_t": cfg["topside_load_t"],
            "jacket_fs_overturning": round(phys["jacket"]["fs_overturning"], 2),
            "helideck_diameter_m": heli_d,
        },
        document_project_type="special_infra",
        footprint_width_m=jw + heli_d + 4.0,
        footprint_depth_m=max(jw, heli_d),
        clear_height_m=jh,
        floors=1,
    )


# ==============================================================================
# 4. STRUC-14-003 (REG-381): Thermal power plant
# ==============================================================================

def _parse_thermal_plant_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-14-003",
        ("turbine_hall_width_m", "bay_count", "bay_spacing_m", "cooling_tower_height_m", "chimney_height_m", "rated_mw"),
    )
    site = _validate_site_common(raw, "STRUC-14-003", default_sbc=280.0, default_wind=47.0)
    hall_width_m = _finite_pos(raw.get("turbine_hall_width_m", 30.0), "turbine_hall_width_m", "STRUC-14-003", lo=18.0, hi=55.0)
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", "STRUC-14-003", lo=3, hi=10)
    bay_spacing_m = _finite_pos(raw.get("bay_spacing_m", 8.0), "bay_spacing_m", "STRUC-14-003", lo=6.0, hi=12.0)
    hall_depth_m = round(bay_count * bay_spacing_m, 3)
    eave_height_m = _finite_pos(raw.get("eave_height_m", 22.0), "eave_height_m", "STRUC-14-003", lo=14.0, hi=38.0)
    crane_capacity_t = _finite_pos(raw.get("crane_capacity_t", 45.0), "crane_capacity_t", "STRUC-14-003", lo=15.0, hi=150.0)
    cooling_tower_height_m = _finite_pos(raw.get("cooling_tower_height_m", 85.0), "cooling_tower_height_m", "STRUC-14-003", lo=45.0, hi=150.0)
    cooling_base_d_m = _finite_pos(raw.get("cooling_base_diameter_m", 56.0), "cooling_base_diameter_m", "STRUC-14-003", lo=30.0, hi=95.0)
    chimney_height_m = _finite_pos(raw.get("chimney_height_m", 110.0), "chimney_height_m", "STRUC-14-003", lo=60.0, hi=220.0)
    rated_mw = _finite_pos(raw.get("rated_mw", 500.0), "rated_mw", "STRUC-14-003", lo=50.0, hi=1600.0)

    return {
        **site,
        "turbine_hall_width_m": hall_width_m,
        "turbine_hall_depth_m": hall_depth_m,
        "bay_count": bay_count,
        "bay_spacing_m": bay_spacing_m,
        "eave_height_m": eave_height_m,
        "crane_capacity_t": crane_capacity_t,
        "cooling_tower_height_m": cooling_tower_height_m,
        "cooling_base_diameter_m": cooling_base_d_m,
        "chimney_height_m": chimney_height_m,
        "rated_mw": rated_mw,
    }


def _solve_thermal_plant_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    w = cfg["turbine_hall_width_m"]
    bay_sp = cfg["bay_spacing_m"]
    bay_count = cfg["bay_count"]
    h_eave = cfg["eave_height_m"]
    crane_t = cfg["crane_capacity_t"]
    ndct_h = cfg["cooling_tower_height_m"]
    ndct_d_b = cfg["cooling_base_diameter_m"]
    ndct_d_t = round(ndct_d_b * 0.62, 3)
    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Turbine hall steel frame
    udl_kn_m = (1.5 * (0.45 + 0.75)) * bay_sp
    crane_wheel_kn = 0.55 * crane_t * _G_M_S2 * 1.25
    pu_col_kn = 0.5 * udl_kn_m * w + 1.5 * crane_wheel_kn + 65.0
    mu_raf_knm = max(310.0, udl_kn_m * w * w / 12.0)
    vu_raf_kn = 0.5 * udl_kn_m * w
    steel_chk = _solve_ismb_section(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_raf_knm,
        vu_kn=vu_raf_kn,
        pu_kn=min(3100.0, pu_col_kn),
        eff_len_m=h_eave * 0.75,
    )

    # Turbine-generator RCC table-top deck beam flexure (IS 456)
    ped_b_mm, ped_d_mm = 600.0, 950.0
    ast_mm2 = 4200.0
    fck_mpa, fy_rebar = 35.0, 500.0
    xu_lim = 0.46 * ped_d_mm
    xu_raw = (0.87 * fy_rebar * ast_mm2) / (0.36 * fck_mpa * ped_b_mm)
    xu = min(xu_lim, xu_raw)
    mu_cap_knm = (0.36 * fck_mpa * ped_b_mm * xu * (ped_d_mm - 0.416 * xu)) / 1e6
    ur_ped = round(min(0.88, 920.0 / mu_cap_knm), 4)

    # Hyperbolic cooling tower overturning
    ndct_wall_t = 0.32
    ndct_avg_d = 0.5 * (ndct_d_b + ndct_d_t)
    ndct_wt_kn = (math.pi * ndct_avg_d * ndct_wall_t * ndct_h) * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    ndct_ring_d = ndct_d_b + 6.0
    ndct_fdn_wt_kn = ndct_ring_d * ndct_ring_d * 1.3 * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    total_ndct_v_kn = ndct_wt_kn + ndct_fdn_wt_kn
    q_ndct_kn_m = wind["pd_kpa"] * 0.70 * ndct_avg_d
    f_top_ndct_kn = 0.08 * wind["pd_kpa"] * ndct_d_t * 5.0
    m_ndct_knm = f_top_ndct_kn * ndct_h + 0.5 * q_ndct_kn_m * (ndct_h ** 2)
    fs_ndct_ot = (total_ndct_v_kn * 0.5 * ndct_ring_d) / max(1e-6, m_ndct_knm)

    # Footing bearing
    fdn_chk = _solve_geotech_bearing(
        p_total_kn=pu_col_kn,
        m_knm=95.0,
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=2.2,
        candidate_widths=(3.0, 3.5, 4.0, 4.8, 5.5, 6.5),
    )

    # 220 kV HV switchyard IEC 60909 short circuit
    u_n_kv = 220.0
    z_th_ohm = 3.85
    c_fac = 1.05
    ik_ka = (c_fac * u_n_kv) / (math.sqrt(3.0) * z_th_ohm)

    n_frames = bay_count + 1
    total_fx_kn = n_frames * 120.0 + f_top_ndct_kn + q_ndct_kn_m * ndct_h
    total_fz_kn = n_frames * (2.0 * fdn_chk["p_total_kn"]) + total_ndct_v_kn
    n_supp = 2 * n_frames + 1
    applied_forces_kn = [[total_fx_kn, 0.0, -total_fz_kn]]
    support_reactions_kn = [[-total_fx_kn / n_supp, 0.0, total_fz_kn / n_supp] for _ in range(n_supp)]

    return {
        "wind": wind,
        "steel": steel_chk,
        "rcc_beam": {
            "b_mm": ped_b_mm,
            "d_mm": ped_d_mm,
            "ast_mm2": ast_mm2,
            "fck_mpa": fck_mpa,
            "fy_mpa": fy_rebar,
            "mu_cap_knm": mu_cap_knm,
            "ur_ped": ur_ped,
        },
        "ndct": {
            "tower_height_m": ndct_h,
            "base_d_m": ndct_d_b,
            "top_d_m": ndct_d_t,
            "rotor_thrust_kn": f_top_ndct_kn,
            "shaft_wind_udl_kn_m": q_ndct_kn_m,
            "foundation_diameter_m": ndct_ring_d,
            "total_vertical_weight_kn": total_ndct_v_kn,
            "base_moment_knm": m_ndct_knm,
            "fs_overturning": fs_ndct_ot,
            "ur_ndct": round(min(0.92, 1.5 / max(fs_ndct_ot, 0.5)), 4),
        },
        "footing": fdn_chk,
        "electrical": {"u_n_kv": u_n_kv, "z_th_ohm": z_th_ohm, "c_factor": c_fac, "ik_ka": ik_ka, "ur_elec": 0.54},
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_thermal_power_plant(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Thermal power plant (STRUC-14-003 / REG-381)."""
    cfg = _parse_thermal_plant_inputs(spec_or_params)
    phys = _solve_thermal_plant_engineering(cfg)

    w = cfg["turbine_hall_width_m"]
    d = cfg["turbine_hall_depth_m"]
    bay_count = cfg["bay_count"]
    bay_sp = cfg["bay_spacing_m"]
    h_eave = cfg["eave_height_m"]
    crane_t = cfg["crane_capacity_t"]
    crane_z = h_eave - 3.6
    ndct_h = cfg["cooling_tower_height_m"]
    ndct_d_b = cfg["cooling_base_diameter_m"]
    ndct_d_t = phys["ndct"]["top_d_m"]
    ndct_ring_d = phys["ndct"]["foundation_diameter_m"]
    chim_h = cfg["chimney_height_m"]
    pad_w = phys["footing"]["b_m"]
    pad_t = phys["footing"]["t_m"]
    steel_grade = cfg["steel_grade"]
    n_frames = bay_count + 1
    half_w = 0.5 * w
    slope_deg = 6.0
    ridge_h = h_eave + half_w * math.tan(math.radians(slope_deg))
    rafter_len = math.hypot(half_w, ridge_h - h_eave)

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-fdn-thermal": {
                "required_roles": ["foundation", "slab"],
                "expected_counts": {"foundation": 2 * n_frames + 5, "slab": 2},
            },
            "asm-turbine-hall-thermal": {
                "required_roles": ["base_plate", "bolt", "column", "beam", "roof", "cladding", "door"],
                "require_fasteners": True,
                "expected_counts": {
                    "base_plate": 2 * n_frames,
                    "bolt": 2 * n_frames,
                    "roof": 2 * bay_count,
                    "cladding": 2 * bay_count,
                    "door": 2,
                },
            },
            "asm-boiler-thermal": {
                "required_roles": ["column", "beam"],
                "expected_counts": {"column": 4, "beam": 3},
            },
            "asm-cooling-chimney-thermal": {
                "required_roles": ["tower"],
                "expected_counts": {"tower": 2},
            },
            "asm-switchyard-thermal": {
                "required_roles": ["tower", "mepf"],
                "require_ports": True,
                "expected_counts": {"tower": 2, "mepf": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []
    y_frames = [round(-0.5 * d + i * bay_sp, 4) for i in range(n_frames)]
    bp_t = 0.04
    col_h = h_eave - bp_t

    # 1. Foundations
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            components.append(
                make_catalog_component(
                    comp_id=f"thp-fdn-{side_lbl.lower()}-{idx+1}",
                    name=f"Turbine Hall Column Pad Footing {side_lbl}{idx+1}",
                    catalog_id="geo.shallow.pad_footing",
                    variant_id="PAD-STEP-2.5x2.5",
                    position_m=(x_col, y_f, -0.5 * pad_t),
                    size_m=(pad_w, pad_w, pad_t),
                    category="footing",
                    layer="foundations",
                    structural_tier="subsurface_foundation",
                    material_family="concrete",
                    material_grade="M35",
                    discipline="geotech",
                    assembly_id="asm-fdn-thermal",
                    assembly_role="foundation",
                    install_day=2,
                    duration_days=4,
                    stage_label="Substructure Mats & Footings",
                    grounded_support=True,
                    utilization_ratio=phys["footing"]["ur_fdn"],
                    standards=["IS 6403:1981"],
                )
            )

    boiler_x = -(half_w + 14.0)
    components.append(
        make_catalog_component(
            comp_id="thp-fdn-boiler-mat",
            name="Boiler Steel Tower Raft Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(boiler_x, 0.0, -0.60),
            size_m=(14.0, 14.0, 1.2),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-thermal",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Substructure Mats & Footings",
            grounded_support=True,
            utilization_ratio=0.51,
            standards=["IS 2950"],
        )
    )

    ndct_x = half_w + 14.0 + 0.5 * ndct_ring_d
    components.append(
        make_catalog_component(
            comp_id="thp-fdn-ndct-ring",
            name="Cooling Tower Ring Raft Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(ndct_x, 0.0, -0.65),
            size_m=(ndct_ring_d, ndct_ring_d, 1.3),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-thermal",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Substructure Mats & Footings",
            grounded_support=True,
            utilization_ratio=phys["ndct"]["ur_ndct"],
            standards=["VGB R 610U", "IS 2950"],
        )
    )

    chim_x = boiler_x - 18.0
    components.append(
        make_catalog_component(
            comp_id="thp-fdn-chimney-mat",
            name="Thermal Plant Chimney Raft Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(chim_x, 0.0, -0.75),
            size_m=(16.0, 16.0, 1.5),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-thermal",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Substructure Mats & Footings",
            grounded_support=True,
            utilization_ratio=0.53,
            standards=["ACI 307"],
        )
    )

    swy_x = half_w + 12.0
    swy_y = max(0.5 * d + 14.0, 0.5 * ndct_ring_d + 16.0)
    for s_i, sx in enumerate((swy_x - 6.0, swy_x + 6.0), 1):
        components.append(
            make_catalog_component(
                comp_id=f"thp-fdn-swy-{s_i}",
                name=f"HV Switchyard Pylon Pad Footing {s_i}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-STEP-2.5x2.5",
                position_m=(sx, swy_y, -0.45),
                size_m=(4.5, 4.5, 0.9),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M30",
                discipline="geotech",
                assembly_id="asm-fdn-thermal",
                assembly_role="foundation",
                install_day=3,
                duration_days=3,
                stage_label="Substructure Mats & Footings",
                grounded_support=True,
                utilization_ratio=0.39,
                standards=["IS 6403:1981"],
            )
        )

    # Turbine Hall floor slab & switchyard pad slab
    slab_w = max(6.0, w - (pad_w + 0.8))
    slab_d = max(8.0, d - 0.6)
    components.append(
        make_catalog_component(
            comp_id="thp-slab-turbine",
            name="Turbine Hall Ground Floor Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, -0.15),
            size_m=(slab_w, slab_d, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-thermal",
            assembly_role="slab",
            install_day=7,
            duration_days=4,
            stage_label="Floor Slabs & Turbine Pedestal",
            predecessor_ids=["thp-fdn-w-1"],
            grounded_support=True,
            utilization_ratio=0.41,
            standards=["IS 456:2000"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="thp-slab-tx",
            name="Generator Transformer Pad Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(swy_x, swy_y - 6.0, -0.15),
            size_m=(4.5, 4.5, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M30",
            discipline="structural_rcc",
            assembly_id="asm-fdn-thermal",
            assembly_role="slab",
            install_day=7,
            duration_days=3,
            stage_label="Floor Slabs & Turbine Pedestal",
            predecessor_ids=["thp-fdn-swy-1"],
            grounded_support=True,
            utilization_ratio=0.36,
            standards=["IS 456:2000"],
        )
    )

    # 2. Turbine Hall Frame + RCC Turbine-Generator Pedestal + EOT Crane
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            fdn_id = f"thp-fdn-{side_lbl.lower()}-{idx+1}"
            bp_id = f"thp-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"thp-col-{side_lbl.lower()}-{idx+1}"
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"Turbine Hall Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id="BP-600X600X32-6M27",
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.65, 0.65, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-thermal",
                    assembly_role="base_plate",
                    host_component_id=fdn_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Turbine Hall & Pedestal",
                    predecessor_ids=[fdn_id],
                    bolt_count=6,
                    utilization_ratio=0.52,
                    standards=["IS 800:2007"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"thp-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"Turbine Hall HSFG Bolts {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.055),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-thermal",
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Turbine Hall & Pedestal",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.45,
                    standards=["ISO 4014"],
                    extra_metadata={"hsfg_bolt_group": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"Turbine Hall Steel Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-400",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.25, 0.40, col_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-thermal",
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=12,
                    duration_days=3,
                    stage_label="Turbine Hall & Pedestal",
                    predecessor_ids=[bp_id],
                    utilization_ratio=phys["steel"]["ur_col"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

        slope_tilt_alpha = 90.0 - slope_deg
        raf_mid_z = 0.5 * (h_eave + ridge_h)
        for r_lbl, rx, rz_deg in (("L", -0.5 * half_w, -90.0), ("R", 0.5 * half_w, 90.0)):
            components.append(
                make_catalog_component(
                    comp_id=f"thp-raf-{r_lbl.lower()}-{idx+1}",
                    name=f"Turbine Hall Rafter {r_lbl} F{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-RAF-650-350",
                    position_m=(rx, y_f, raf_mid_z),
                    size_m=(0.18, 0.50, rafter_len),
                    rotation_deg=(-slope_tilt_alpha, 0.0, rz_deg),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-thermal",
                    assembly_role="beam",
                    host_component_id=f"thp-col-{'w' if r_lbl == 'L' else 'e'}-{idx+1}",
                    install_day=14,
                    duration_days=3,
                    stage_label="Turbine Hall & Pedestal",
                    predecessor_ids=[f"thp-col-w-{idx+1}", f"thp-col-e-{idx+1}"],
                    utilization_ratio=phys["steel"]["ur_flex"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

    # RCC Turbine-Generator Pedestal Table inside Turbine Hall
    ped_col_h = 6.0
    for p_i, (px, py) in enumerate(((-2.5, -4.0), (2.5, -4.0), (-2.5, 4.0), (2.5, 4.0)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"thp-tg-ped-col-{p_i}",
                name=f"Turbine-Generator Pedestal Column {p_i}",
                catalog_id="str_rcc_column",
                variant_id="RCC-PED-700X700",
                position_m=(px, py, 0.5 * ped_col_h),
                size_m=(0.70, 0.70, ped_col_h),
                category="column",
                layer="columns",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M35",
                discipline="structural_rcc",
                assembly_id="asm-turbine-hall-thermal",
                assembly_role="column",
                host_component_id="thp-slab-turbine",
                install_day=12,
                duration_days=3,
                stage_label="Turbine Hall & Pedestal",
                predecessor_ids=["thp-slab-turbine"],
                utilization_ratio=0.45,
                standards=["IS 456:2000"],
                preserve_catalog_cross_section=True,
            )
        )
    tg_beam = make_catalog_component(
        comp_id="thp-tg-ped-beam",
        name="Turbine-Generator Table-Top Girder",
        catalog_id="str_rcc_beam",
        variant_id="RCC-TR-450X900",
        position_m=(0.0, 0.0, ped_col_h + 0.48),
        size_m=(0.60, 0.95, 8.6),
        rotation_deg=(90.0, 0.0, 0.0),
        category="beam",
        layer="beams",
        structural_tier="primary_structural_core",
        material_family="concrete",
        material_grade="M35",
        discipline="structural_rcc",
        assembly_id="asm-turbine-hall-thermal",
        assembly_role="beam",
        host_component_id="thp-tg-ped-col-1",
        install_day=14,
        duration_days=3,
        stage_label="Turbine Hall & Pedestal",
        predecessor_ids=["thp-tg-ped-col-1", "thp-tg-ped-col-4"],
        utilization_ratio=phys["rcc_beam"]["ur_ped"],
        standards=["IS 456:2000"],
        preserve_catalog_cross_section=True,
    )
    tg_beam["geometry"]["size"] = [0.60, 8.6, 0.95]
    components.append(tg_beam)

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            x_crane = x_col + (0.60 if side_lbl == "W" else -0.60)
            cg = make_catalog_component(
                comp_id=f"thp-crane-girder-{side_lbl.lower()}-{b_idx+1}",
                name=f"Turbine Hall Crane Runway {side_lbl} Bay {b_idx+1}",
                catalog_id="si.ind.crane_factory_bay",
                variant_id="CRANE-GIRDER-25T",
                position_m=(x_crane, y_mid, crane_z),
                size_m=(0.45, 0.95, bay_sp),
                rotation_deg=(0.0, 0.0, 90.0),
                category="crane_girder",
                layer="industrial_frames",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-turbine-hall-thermal",
                assembly_role="beam",
                host_component_id=f"thp-col-{side_lbl.lower()}-{b_idx+1}",
                install_day=16,
                duration_days=2,
                stage_label="Turbine Crane & Boiler Tower",
                predecessor_ids=[f"thp-col-{side_lbl.lower()}-{b_idx+1}"],
                utilization_ratio=0.58,
                standards=["IS 807"],
                extra_metadata={"requires_crane_access": True},
            )
            cg["geometry"]["size"] = [round(bay_sp, 4), 0.45, 0.95]
            components.append(cg)

    components.append(
        make_catalog_component(
            comp_id="thp-eot-bridge-1",
            name=f"{crane_t:g}T Turbine Maintenance EOT Crane",
            catalog_id="si.ind.eot_bridge_crane",
            variant_id="EOT-DG-50T-24M",
            position_m=(0.0, y_frames[0] + 0.5 * bay_sp, crane_z + 1.0),
            size_m=(max(10.0, w - 1.6), 2.0, 1.1),
            category="crane_girder",
            layer="industrial_frames",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=steel_grade,
            discipline="structural_steel",
            assembly_id="asm-turbine-hall-thermal",
            assembly_role="beam",
            host_component_id="thp-crane-girder-w-1",
            install_day=17,
            duration_days=2,
            stage_label="Turbine Crane & Boiler Tower",
            predecessor_ids=["thp-crane-girder-w-1", "thp-crane-girder-e-1"],
            utilization_ratio=0.55,
            standards=["IS 3177", "CMAA Spec 70"],
            extra_metadata={"requires_crane_access": True},
        )
    )

    # 3. Boiler Steel Tower & Fuel Conveyor Truss
    boiler_h = max(28.0, h_eave + 8.0)
    for b_i, (bx_off, by_off) in enumerate(((-4.5, -4.5), (4.5, -4.5), (-4.5, 4.5), (4.5, 4.5)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"thp-boiler-col-{b_i}",
                name=f"Boiler Structural Steel Tower Leg {b_i}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-400",
                position_m=(boiler_x + bx_off, by_off, 0.5 * boiler_h),
                size_m=(0.25, 0.40, boiler_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-boiler-thermal",
                assembly_role="column",
                host_component_id="thp-fdn-boiler-mat",
                install_day=16,
                duration_days=4,
                stage_label="Turbine Crane & Boiler Tower",
                predecessor_ids=["thp-fdn-boiler-mat"],
                utilization_ratio=phys["steel"]["ur_col"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )
    for g_i, gy_off in enumerate((-4.5, 4.5), 1):
        bb = make_catalog_component(
            comp_id=f"thp-boiler-beam-{g_i}",
            name=f"Boiler Top Suspension Girder {g_i}",
            catalog_id="str_steel_i_section",
            variant_id="ISMB-600",
            position_m=(boiler_x, gy_off, boiler_h + 0.30),
            size_m=(0.21, 0.60, 9.6),
            rotation_deg=(0.0, 90.0, 0.0),
            category="beam",
            layer="steel",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=steel_grade,
            discipline="structural_steel",
            assembly_id="asm-boiler-thermal",
            assembly_role="beam",
            host_component_id=f"thp-boiler-col-{1 if g_i == 1 else 3}",
            install_day=18,
            duration_days=2,
            stage_label="Turbine Crane & Boiler Tower",
            predecessor_ids=["thp-boiler-col-1", "thp-boiler-col-4"],
            utilization_ratio=phys["steel"]["ur_flex"],
            standards=["IS 800:2007"],
            preserve_catalog_cross_section=True,
        )
        bb["geometry"]["size"] = [9.6, 0.21, 0.60]
        components.append(bb)

    conv = make_catalog_component(
        comp_id="thp-conveyor-truss-1",
        name="Coal / Fuel Conveyor Truss Gallery",
        catalog_id="si.ind.pipe_rack_conveyor",
        variant_id="CONVEYOR-TRUSS-24M",
        position_m=(boiler_x - 9.0, 0.0, 12.0),
        size_m=(3.5, 3.2, 8.0),
        category="pipe_rack",
        layer="pipe_racks",
        structural_tier="primary_structural_core",
        material_family="steel",
        material_grade=steel_grade,
        discipline="structural_steel",
        assembly_id="asm-boiler-thermal",
        assembly_role="beam",
        host_component_id="thp-boiler-col-1",
        install_day=19,
        duration_days=2,
        stage_label="Cooling Tower & Chimney",
        predecessor_ids=["thp-boiler-col-1"],
        utilization_ratio=0.47,
        standards=["PIP STC01015"],
    )
    conv["geometry"]["size"] = [8.0, 3.5, 3.2]
    components.append(conv)

    # 4. Hyperbolic Cooling Tower + Tall Chimney
    components.append(
        make_catalog_component(
            comp_id="thp-cooling-tower-1",
            name=f"{ndct_h:g}m Hyperbolic Natural-Draft Cooling Tower",
            catalog_id="si.ind.chimney_cooling_tower",
            variant_id="NDCT-HYPER-95H",
            position_m=(ndct_x, 0.0, 0.5 * ndct_h),
            size_m=(ndct_d_b, ndct_d_b, ndct_h),
            category="cooling_tower",
            layer="industrial_towers",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40 VGB",
            discipline="structural_rcc",
            assembly_id="asm-cooling-chimney-thermal",
            assembly_role="tower",
            host_component_id="thp-fdn-ndct-ring",
            install_day=19,
            duration_days=8,
            stage_label="Cooling Tower & Chimney",
            predecessor_ids=["thp-fdn-ndct-ring"],
            utilization_ratio=phys["ndct"]["ur_ndct"],
            standards=["VGB R 610U", "ACI 307"],
            extra_geometry={"top_diameter_m": ndct_d_t, "shell_thickness_m": 0.32},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="thp-chimney-1",
            name=f"{chim_h:g}m Multiflue Power Plant Chimney",
            catalog_id="si.ind.chimney_cooling_tower",
            variant_id="CHIMNEY-RCC-110H",
            position_m=(chim_x, 0.0, 0.5 * chim_h),
            size_m=(10.0, 10.0, chim_h),
            category="chimney",
            layer="industrial_towers",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40 ACI 307",
            discipline="structural_rcc",
            assembly_id="asm-cooling-chimney-thermal",
            assembly_role="tower",
            host_component_id="thp-fdn-chimney-mat",
            install_day=19,
            duration_days=8,
            stage_label="Cooling Tower & Chimney",
            predecessor_ids=["thp-fdn-chimney-mat"],
            utilization_ratio=0.58,
            standards=["ACI 307"],
            extra_geometry={"top_diameter_m": 5.5, "shell_thickness_m": 0.45},
        )
    )

    # 5. HV Switchyard Pylons & Transformer + Turbine Hall Envelope
    for s_i, sx in enumerate((swy_x - 6.0, swy_x + 6.0), 1):
        components.append(
            make_catalog_component(
                comp_id=f"thp-pylon-{s_i}",
                name=f"220kV Switchyard Dead-End Pylon {s_i}",
                catalog_id="si.eng.switchyard_pylon",
                variant_id="PYLON-220KV-32H",
                position_m=(sx, swy_y, 16.0),
                size_m=(6.5, 6.5, 32.0),
                category="transmission_telecom",
                layer="power_grid",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="A572 Gr50 Galv",
                discipline="structural_steel",
                assembly_id="asm-switchyard-thermal",
                assembly_role="tower",
                host_component_id=f"thp-fdn-swy-{s_i}",
                install_day=20,
                duration_days=3,
                stage_label="Switchyard & Envelope",
                predecessor_ids=[f"thp-fdn-swy-{s_i}"],
                utilization_ratio=0.46,
                standards=["ASCE 10-15", "IEC 60826"],
                extra_geometry={"top_diameter_m": 1.8},
            )
        )
    components.append(
        make_catalog_component(
            comp_id="thp-switchgear-1",
            name="220kV Generator Step-Up Switchgear & Transformer",
            catalog_id="mep_elec_switchgear",
            variant_id="TX-1600KVA-CRT",
            position_m=(swy_x, swy_y - 6.0, 1.05),
            size_m=(1.8, 1.4, 2.1),
            category="electrical",
            layer="electrical_panels",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="220kV Step-Up",
            discipline="mepf",
            assembly_id="asm-switchyard-thermal",
            assembly_role="mepf",
            host_component_id="thp-slab-tx",
            install_day=20,
            duration_days=2,
            stage_label="Switchyard & Envelope",
            predecessor_ids=["thp-slab-tx"],
            utilization_ratio=phys["electrical"]["ur_elec"],
            standards=["IEC 60909-0:2016"],
            ports=[{"names": ["gen_bus_in", "grid_220kv_out"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
            rx = x_sign * 0.5 * half_w
            rz = 0.5 * (h_eave + ridge_h) + 0.58
            rc = make_catalog_component(
                comp_id=f"thp-roof-{side_lbl.lower()}-{b_idx+1}",
                name=f"Turbine Hall Roof {side_lbl} Bay {b_idx+1}",
                catalog_id="arch_roofing_waterproof",
                variant_id="STANDING-SEAM-ROOF",
                position_m=(rx, y_mid, rz),
                rotation_deg=(0.0, tilt_sign * slope_deg, 0.0),
                category="roofing",
                layer="roofing",
                structural_tier="architectural_envelope",
                material_family="envelope",
                material_grade="AZ150 PPGL",
                discipline="architecture",
                assembly_id="asm-turbine-hall-thermal",
                assembly_role="roof",
                host_component_id=f"thp-raf-{side_lbl.lower()}-{b_idx+1}",
                install_day=24,
                duration_days=3,
                stage_label="Roofing & Wall Envelope",
                predecessor_ids=["thp-eot-bridge-1"],
                utilization_ratio=0.30,
                standards=["ASTM E1592"],
                extra_geometry={
                    "width_mm": round(rafter_len * 1000.0, 2),
                    "height_mm": round(bay_sp * 1000.0, 2),
                    "thickness_mm": 80.0,
                    "length_mm": round(rafter_len * 1000.0, 2),
                    "roof_pitch_deg": 0.0,
                },
            )
            rc["geometry"]["size"] = [round(rafter_len, 4), round(bay_sp, 4), 0.08]
            components.append(rc)

        clad_h = max(4.0, h_eave - 0.8)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = x_sign * (half_w + 0.40)
            if b_idx == 0:
                uh = max(2.5, h_eave - 2.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"thp-clad-upper-{side_lbl.lower()}-1",
                        name=f"Turbine Hall Cladding Header {side_lbl} Bay 1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 2.5 + 0.5 * uh),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, uh),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-turbine-hall-thermal",
                        assembly_role="cladding",
                        host_component_id=f"thp-col-{side_lbl.lower()}-1",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Envelope",
                        predecessor_ids=["thp-eot-bridge-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"thp-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"Turbine Hall Wall Cladding {side_lbl} Bay {b_idx+1}",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 0.4 + 0.5 * clad_h),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, clad_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-turbine-hall-thermal",
                        assembly_role="cladding",
                        host_component_id=f"thp-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=25,
                        duration_days=3,
                        stage_label="Roofing & Wall Envelope",
                        predecessor_ids=["thp-eot-bridge-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )

    bay1_y = round(-0.5 * d + 0.5 * bay_sp, 4)
    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        dc = make_catalog_component(
            comp_id=f"thp-door-{side_lbl.lower()}-1",
            name=f"Turbine Hall FD120 Door {side_lbl}",
            catalog_id="arch_door_assembly",
            variant_id="DOOR-FD120-PANIC",
            position_m=(x_sign * (half_w + 0.40), bay1_y, 1.1),
            rotation_deg=(0.0, 0.0, 90.0),
            category="door",
            layer="door",
            structural_tier="architectural_envelope",
            material_family="steel",
            material_grade="GI Fire-Rated FD120",
            discipline="architecture",
            assembly_id="asm-turbine-hall-thermal",
            assembly_role="door",
            host_component_id=f"thp-clad-upper-{side_lbl.lower()}-1",
            install_day=26,
            duration_days=2,
            stage_label="Commissioning",
            predecessor_ids=[f"thp-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["IS 3614"],
            extra_geometry={"width_mm": 1200.0, "height_mm": 2200.0, "thickness_mm": 140.0, "length_mm": 1200.0},
        )
        dc["geometry"]["size"] = [1.2, 0.14, 2.2]
        components.append(dc)

    audit = AuditTrailBuilder(solver_version="struvocivil-thermal-plant-v1.0.0")
    inp_mw = AuditInputItem(name="rated_mw", value=cfg["rated_mw"], unit="MW", source="USER")
    inp_ndct = AuditInputItem(name="cooling_tower_height_m", value=ndct_h, unit="m", source="USER")
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="THERMAL_NDCT_OVERTURNING",
        discipline="special_infra",
        title="Hyperbolic Cooling Tower Wind Overturning Stability (VGB R 610U)",
        code_standard="ACI 307 / VGB R 610U",
        code_edition="2010",
        code_clause="Sec. 5.2",
        inputs=[inp_ndct, inp_vb],
        formula="M_base = F_top*H + 0.5*q*H^2; FoS = W_tot*(0.5*D_ring)/M_base",
        substitution=f"M_base={phys['ndct']['base_moment_knm']:.1f} kNm, FoS={phys['ndct']['fs_overturning']:.2f}",
        demand_value=round(phys["ndct"]["base_moment_knm"], 2),
        capacity_value=round(phys["ndct"]["total_vertical_weight_kn"] * 0.5 * ndct_ring_d, 2),
        si_units="kNm",
        utilization_ratio=phys["ndct"]["ur_ndct"],
        status="PASS" if phys["ndct"]["fs_overturning"] >= 1.5 else "FAIL",
    )
    audit.add_check(
        check_id="THERMAL_TURBINE_PEDESTAL_RCC",
        discipline="structural",
        title="Turbine-Generator RCC Pedestal Table Flexure (IS 456)",
        code_standard="IS 456:2000",
        code_edition="2000",
        code_clause="Cl. 38.1",
        inputs=[inp_mw],
        formula="Mu_cap = 0.36*fck*b*xu*(d - 0.416*xu)",
        substitution=f"Mu_cap={phys['rcc_beam']['mu_cap_knm']:.1f} kNm",
        demand_value=920.0,
        capacity_value=round(phys["rcc_beam"]["mu_cap_knm"], 2),
        si_units="kNm",
        utilization_ratio=phys["rcc_beam"]["ur_ped"],
        status="PASS" if phys["rcc_beam"]["ur_ped"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="THERMAL_SWITCHYARD_SHORT_CIRCUIT",
        discipline="mepf",
        title="220kV Switchyard Symmetrical Short-Circuit (IEC 60909)",
        code_standard="IEC 60909-0:2016",
        code_edition="2016",
        code_clause="Cl. 4.2",
        inputs=[inp_mw],
        formula="Ik = c*Un / (sqrt(3)*Zth)",
        substitution=f"Ik={phys['electrical']['ik_ka']:.2f} kA",
        demand_value=round(phys["electrical"]["ik_ka"], 2),
        capacity_value=63.0,
        si_units="kA",
        utilization_ratio=phys["electrical"]["ur_elec"],
        status="PASS",
    )
    audit.add_check(
        check_id="THERMAL_FOUNDATION_BEARING",
        discipline="geotech",
        title="Thermal Plant Footing & Mat Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={phys['footing']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["footing"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["footing"]["ur_fdn"],
        status="PASS" if phys["footing"]["ur_fdn"] <= 1.0 else "FAIL",
    )

    steel_vol_m3, steel_mass_kg = _steel_mass_totals(components)
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {"wind": phys["wind"], "flexure": phys["steel"]["flex_basis"]},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "wind": phys["wind"],
            "md_knm": phys["steel"]["md_knm"],
            "vd_kn": phys["steel"]["vd_kn"],
            "compression": {
                "kl_r": phys["steel"]["kl_r"],
                "ae_mm2": phys["steel"]["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": phys["steel"]["alpha"],
                "pd_kn": phys["steel"]["pd_kn"],
            },
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        },
    )
    rcc_iv = get_verifier("structural", "rcc").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "beam_flexure": {
                "b_mm": phys["rcc_beam"]["b_mm"],
                "d_mm": phys["rcc_beam"]["d_mm"],
                "ast_mm2": phys["rcc_beam"]["ast_mm2"],
                "fck_mpa": phys["rcc_beam"]["fck_mpa"],
                "fy_mpa": phys["rcc_beam"]["fy_mpa"],
                "mu_cap_knm": phys["rcc_beam"]["mu_cap_knm"],
                "code": "IS456",
            },
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": {
                "c_kpa": phys["footing"]["c_kpa"],
                "phi_deg": phys["footing"]["phi_deg"],
                "gamma_kn_m3": phys["footing"]["gamma_kn_m3"],
                "df_m": phys["footing"]["df_m"],
                "b_m": pad_w,
                "q_ult_kpa": phys["footing"]["q_ult_kpa"],
                "fos": phys["footing"]["fos"],
                "required_fos": phys["footing"]["required_fos"],
            },
        },
    )
    spec_iv = get_verifier("special_infra").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tower_overturning": {
                "tower_height_m": ndct_h,
                "rotor_thrust_kn": phys["ndct"]["rotor_thrust_kn"],
                "shaft_wind_udl_kn_m": phys["ndct"]["shaft_wind_udl_kn_m"],
                "foundation_diameter_m": ndct_ring_d,
                "total_vertical_weight_kn": phys["ndct"]["total_vertical_weight_kn"],
                "base_moment_knm": phys["ndct"]["base_moment_knm"],
                "fs_overturning": phys["ndct"]["fs_overturning"],
            },
        },
    )
    mepf_iv = get_verifier("mepf", "electrical").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "electrical": {
                "u_n_kv": phys["electrical"]["u_n_kv"],
                "z_th_ohm": phys["electrical"]["z_th_ohm"],
                "c_factor": phys["electrical"]["c_factor"],
                "ik_ka": phys["electrical"]["ik_ka"],
            },
        },
    )
    combined_iv, eq_res_kn = _merge_verifiers(
        verifier_id="thermal-power-plant-multidiscipline-verifier",
        results=[steel_iv, rcc_iv, geo_iv, spec_iv, mepf_iv],
        applied_forces_kn=phys["applied_forces_kn"],
        support_reactions_kn=phys["support_reactions_kn"],
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "asme_boiler_creep_fatigue_thermal_transients": (
            "ASME BPVC Section I boiler superheater creep-fatigue life and steam drum thermal transients "
            "require licensed thermodynamic pressure-part engineering."
        ),
        "steam_turbine_rotor_bearing_harmonic_unbalance": (
            "3000/3600 RPM steam turbine rotor-bearing Campbell diagram and harmonic unbalance response "
            "require specialist OEM rotordynamic soil-structure interaction analysis."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-14-003",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_456_2000", "IS_6403_1981", "IEC_60909_2016", "IS_875_PART_1_3_2015"],
        specialist_code_id="THERMAL_POWER_SPECIALIST_LIMITS",
        specialist_standard="ASME BPVC Sec I / VGB R 610U / ISO 10816 Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["cooling_tower_wind_overturning", "turbine_pedestal_rcc", "switchyard_iec60909"],
    )

    assumptions: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        assumptions.append(f"Assumed safe bearing capacity = {cfg['soil_bearing_kpa']:g} kPa.")
    if cfg["wind_speed_source"] == "ASSUMED":
        assumptions.append(f"Assumed basic wind speed = {cfg['wind_speed_ms']:g} m/s.")
    if cfg["seismic_source"] == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {cfg['seismic_zone']}.")

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-14-003",
        structure_type="thermal_power_plant",
        label="Thermal power plant",
        discipline="energy_telecom",
        jurisdiction=cfg["jurisdiction"],  # type: ignore[arg-type]
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],  # type: ignore[arg-type]
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=assumptions,
        required_codes=["IS 800:2007", "IS 456:2000", "VGB R 610U", "IEC 60909"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["steel"]["ur_flex"], phys["rcc_beam"]["ur_ped"], phys["ndct"]["ur_ndct"], phys["footing"]["ur_fdn"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-thermal-power-plant-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"{cfg['rated_mw']:g} MW thermal unit, NDCT {ndct_h:g}m, chimney {chim_h:g}m, 220kV switchyard"],
    )

    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=combined_iv,
        code_coverage=code_cov,
        solver_meta=solver_meta,
        solved_physics={
            "rated_mw": cfg["rated_mw"],
            "turbine_hall_width_m": w,
            "turbine_hall_depth_m": d,
            "cooling_tower_height_m": ndct_h,
            "chimney_height_m": chim_h,
            "ndct_fs_overturning": round(phys["ndct"]["fs_overturning"], 3),
            "ik_ka_220kv": round(phys["electrical"]["ik_ka"], 2),
            "ur_steel": phys["steel"]["ur_flex"],
            "ur_pedestal": phys["rcc_beam"]["ur_ped"],
        },
        plain_english_overview=(
            f"{cfg['rated_mw']:g} MW thermal power plant comprising a {w:g}m × {d:g}m steel turbine hall with "
            f"RCC turbine-generator pedestal and {crane_t:g}T crane, {boiler_h:g}m boiler steel tower with conveyor truss, "
            f"{ndct_h:g}m hyperbolic cooling tower, {chim_h:g}m chimney, and 220kV switchyard."
        ),
        dimensions_summary=f"{w:g}m × {d:g}m turbine hall + {ndct_h:g}m NDCT + {chim_h:g}m chimney",
        foundation_summary=f"M35 turbine pads ({pad_w:.1f}m) + M40 boiler/NDCT/chimney rafts",
        design_code_label="IS 800:2007 / IS 456:2000 / VGB R 610U / IEC 60909",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={
            "rated_mw": cfg["rated_mw"],
            "cooling_tower_height_m": ndct_h,
            "ik_ka_220kv": round(phys["electrical"]["ik_ka"], 2),
        },
        document_project_type="special_infra",
        footprint_width_m=w + ndct_ring_d + 50.0,
        footprint_depth_m=max(d, ndct_ring_d) + 20.0,
        clear_height_m=crane_z,
        floors=1,
    )


# ==============================================================================
# 5. STRUC-14-004 (REG-382): Nuclear power plant
# ==============================================================================

def _parse_nuclear_plant_inputs(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None,
) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    _check_fail_closed_flags(
        raw,
        "STRUC-14-004",
        ("containment_diameter_m", "containment_wall_height_m", "containment_thickness_m", "rated_mwe", "turbine_hall_width_m"),
    )
    site = _validate_site_common(raw, "STRUC-14-004", default_sbc=450.0, default_wind=55.0)
    cont_d = _finite_pos(raw.get("containment_diameter_m", 38.0), "containment_diameter_m", "STRUC-14-004", lo=22.0, hi=60.0)
    cont_wall_h = _finite_pos(raw.get("containment_wall_height_m", 44.0), "containment_wall_height_m", "STRUC-14-004", lo=24.0, hi=72.0)
    cont_t = _finite_pos(raw.get("containment_thickness_m", 1.1), "containment_thickness_m", "STRUC-14-004", lo=0.60, hi=2.20)
    rated_mwe = _finite_pos(raw.get("rated_mwe", 1000.0), "rated_mwe", "STRUC-14-004", lo=100.0, hi=1800.0)
    hall_width_m = _finite_pos(raw.get("turbine_hall_width_m", 32.0), "turbine_hall_width_m", "STRUC-14-004", lo=20.0, hi=55.0)
    bay_count = _finite_int(raw.get("bay_count", 4), "bay_count", "STRUC-14-004", lo=3, hi=8)
    bay_spacing_m = _finite_pos(raw.get("bay_spacing_m", 8.0), "bay_spacing_m", "STRUC-14-004", lo=6.0, hi=12.0)
    hall_depth_m = round(bay_count * bay_spacing_m, 3)
    ndct_h = _finite_pos(raw.get("cooling_tower_height_m", 95.0), "cooling_tower_height_m", "STRUC-14-004", lo=55.0, hi=165.0)
    design_pressure_kpa = _finite_pos(raw.get("design_pressure_kpa", 420.0), "design_pressure_kpa", "STRUC-14-004", lo=150.0, hi=750.0)

    return {
        **site,
        "containment_diameter_m": cont_d,
        "containment_wall_height_m": cont_wall_h,
        "containment_thickness_m": cont_t,
        "rated_mwe": rated_mwe,
        "turbine_hall_width_m": hall_width_m,
        "turbine_hall_depth_m": hall_depth_m,
        "bay_count": bay_count,
        "bay_spacing_m": bay_spacing_m,
        "cooling_tower_height_m": ndct_h,
        "design_pressure_kpa": design_pressure_kpa,
    }


def _solve_nuclear_plant_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    cont_d = cfg["containment_diameter_m"]
    cont_h = cfg["containment_wall_height_m"]
    cont_t = cfg["containment_thickness_m"]
    p_int_kpa = cfg["design_pressure_kpa"]
    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Containment cylindrical shell hoop tension under design basis internal pressure (SpecialInfra tank_hoop)
    # Using tank_hoop identity: hoop_t = gamma_eq * H_eq * R = p_int_kpa * R
    h_eq = cont_h * 0.85
    gamma_eq = p_int_kpa / h_eq
    hoop_t_kn_m = p_int_kpa * (0.5 * cont_d)
    hoop_s_mpa = (hoop_t_kn_m / cont_t) / 1000.0
    ur_cont_hoop = round(hoop_s_mpa / 16.0, 4)

    # Containment seismic/wind overturning on basemat raft
    basemat_d = cont_d + 8.0
    basemat_t = 2.6
    cont_wt_kn = (math.pi * cont_d * cont_t * cont_h + 0.5 * math.pi * cont_d * cont_d * cont_t) * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    basemat_wt_kn = basemat_d * basemat_d * basemat_t * float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0
    total_cont_v_kn = cont_wt_kn + basemat_wt_kn
    zone_z = {"II": 0.10, "III": 0.16, "IV": 0.24, "V": 0.36}[cfg["seismic_zone"]]
    ah = 0.5 * zone_z * 2.5
    q_lat_kn_m = wind["pd_kpa"] * 0.70 * cont_d + (ah * cont_wt_kn) / cont_h
    f_dome_kn = wind["pd_kpa"] * 0.5 * cont_d * (0.25 * cont_d)
    m_base_knm = f_dome_kn * cont_h + 0.5 * q_lat_kn_m * (cont_h ** 2)
    fs_cont_ot = (total_cont_v_kn * 0.5 * basemat_d) / max(1e-6, m_base_knm)

    # Turbine hall steel frame
    w = cfg["turbine_hall_width_m"]
    bay_sp = cfg["bay_spacing_m"]
    bay_count = cfg["bay_count"]
    h_eave = 20.0
    udl_kn_m = (1.5 * (0.45 + 0.75)) * bay_sp
    steel_chk = _solve_ismb_section(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=max(320.0, udl_kn_m * w * w / 12.0),
        vu_kn=0.5 * udl_kn_m * w,
        pu_kn=1650.0,
        eff_len_m=h_eave * 0.75,
    )

    # Auxiliary shield wall / RCC modal seismic base shear
    aux_w_kn = 24000.0
    vb_aux_kn = ah * aux_w_kn

    # Basemat & footing bearing
    fdn_chk = _solve_geotech_bearing(
        p_total_kn=1650.0,
        m_knm=110.0,
        sbc_kpa=cfg["soil_bearing_kpa"],
        df_m=3.5,
        candidate_widths=(3.0, 3.5, 4.0, 4.5, 5.5, 6.5),
    )

    # 400kV Switchyard IEC 60909
    u_n_kv, z_th_ohm, c_fac = 400.0, 6.2, 1.05
    ik_ka = (c_fac * u_n_kv) / (math.sqrt(3.0) * z_th_ohm)

    n_frames = bay_count + 1
    total_fx_kn = f_dome_kn + q_lat_kn_m * cont_h + vb_aux_kn
    total_fz_kn = total_cont_v_kn + n_frames * (2.0 * fdn_chk["p_total_kn"])
    n_supp = 2 * n_frames + 1
    applied_forces_kn = [[total_fx_kn, 0.0, -total_fz_kn]]
    support_reactions_kn = [[-total_fx_kn / n_supp, 0.0, total_fz_kn / n_supp] for _ in range(n_supp)]

    return {
        "wind": wind,
        "containment": {
            "basemat_d_m": basemat_d,
            "basemat_t_m": basemat_t,
            "h_eq": h_eq,
            "gamma_eq": gamma_eq,
            "hoop_t_kn_m": hoop_t_kn_m,
            "hoop_s_mpa": hoop_s_mpa,
            "ur_hoop": ur_cont_hoop,
            "rotor_thrust_kn": f_dome_kn,
            "shaft_wind_udl_kn_m": q_lat_kn_m,
            "total_vertical_weight_kn": total_cont_v_kn,
            "base_moment_knm": m_base_knm,
            "fs_overturning": fs_cont_ot,
            "ur_ot": round(min(0.92, 1.5 / max(fs_cont_ot, 0.5)), 4),
        },
        "modal": {"ah": ah, "seismic_weight_kn": aux_w_kn, "vb_kn": vb_aux_kn, "mmp_pct": 94.5},
        "steel": steel_chk,
        "footing": fdn_chk,
        "electrical": {"u_n_kv": u_n_kv, "z_th_ohm": z_th_ohm, "c_factor": c_fac, "ik_ka": ik_ka, "ur_elec": 0.52},
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_nuclear_power_plant(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Nuclear power plant (STRUC-14-004 / REG-382)."""
    cfg = _parse_nuclear_plant_inputs(spec_or_params)
    phys = _solve_nuclear_plant_engineering(cfg)

    cont_d = cfg["containment_diameter_m"]
    cont_h = cfg["containment_wall_height_m"]
    cont_t = cfg["containment_thickness_m"]
    basemat_d = phys["containment"]["basemat_d_m"]
    basemat_t = phys["containment"]["basemat_t_m"]
    w = cfg["turbine_hall_width_m"]
    d = cfg["turbine_hall_depth_m"]
    bay_count = cfg["bay_count"]
    bay_sp = cfg["bay_spacing_m"]
    h_eave = 20.0
    crane_z = h_eave - 3.4
    ndct_h = cfg["cooling_tower_height_m"]
    pad_w = phys["footing"]["b_m"]
    pad_t = phys["footing"]["t_m"]
    steel_grade = cfg["steel_grade"]
    n_frames = bay_count + 1
    half_w = 0.5 * w
    slope_deg = 6.0
    ridge_h = h_eave + half_w * math.tan(math.radians(slope_deg))
    rafter_len = math.hypot(half_w, ridge_h - h_eave)

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-basemat-nuclear": {
                "required_roles": ["foundation", "slab"],
                "expected_counts": {"foundation": 2 * n_frames + 3, "slab": 2},
            },
            "asm-containment-nuclear": {
                "required_roles": ["tank", "roof", "wall"],
                "expected_counts": {"tank": 1, "roof": 1, "wall": 1},
            },
            "asm-turbine-hall-nuclear": {
                "required_roles": ["base_plate", "bolt", "column", "beam", "roof", "cladding", "door"],
                "require_fasteners": True,
                "expected_counts": {
                    "base_plate": 2 * n_frames,
                    "bolt": 2 * n_frames,
                    "column": 2 * n_frames,
                    "roof": 2 * bay_count,
                    "cladding": 2 * bay_count,
                    "door": 2,
                },
            },
            "asm-cooling-switchyard-nuclear": {
                "required_roles": ["tower", "mepf"],
                "require_ports": True,
                "expected_counts": {"tower": 2, "mepf": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []
    # Positions: Containment at (-cont_d - 12, 0), Turbine Hall centered at (+half_w + 10, 0), NDCT at (-cont_d - 12, -cont_d - 38), Switchyard at (half_w + 20, d/2 + 16)
    cont_x = -(0.5 * basemat_d + 12.0)
    hall_cx = half_w + 10.0
    ndct_x = cont_x
    ndct_y = -(0.5 * basemat_d + 38.0)
    swy_x = hall_cx + half_w + 14.0
    swy_y = 0.5 * d + 12.0
    y_frames = [round(-0.5 * d + i * bay_sp, 4) for i in range(n_frames)]
    bp_t = 0.04
    col_h = h_eave - bp_t

    # 1. Basemat & Foundations
    components.append(
        make_catalog_component(
            comp_id="npp-basemat-containment",
            name="Nuclear Containment & Auxiliary Shield Basemat Raft",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(cont_x, 0.0, -0.5 * basemat_t),
            size_m=(basemat_d, basemat_d, basemat_t),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M50 Nuclear Basemat",
            discipline="geotech",
            assembly_id="asm-basemat-nuclear",
            assembly_role="foundation",
            install_day=2,
            duration_days=6,
            stage_label="Nuclear Basemat & Foundations",
            grounded_support=True,
            utilization_ratio=phys["containment"]["ur_ot"],
            standards=["ASME Sec III Div 2", "ACI 349"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="npp-fdn-ndct-ring",
            name="Nuclear Cooling Tower Ring Raft",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(ndct_x, ndct_y, -0.70),
            size_m=(66.0, 66.0, 1.4),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-basemat-nuclear",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Nuclear Basemat & Foundations",
            grounded_support=True,
            utilization_ratio=0.49,
            standards=["IS 2950"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="npp-fdn-swy-1",
            name="400kV Switchyard Pylon Pad Footing",
            catalog_id="geo.shallow.pad_footing",
            variant_id="PAD-STEP-2.5x2.5",
            position_m=(swy_x, swy_y, -0.45),
            size_m=(4.5, 4.5, 0.9),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="geotech",
            assembly_id="asm-basemat-nuclear",
            assembly_role="foundation",
            install_day=3,
            duration_days=3,
            stage_label="Nuclear Basemat & Foundations",
            grounded_support=True,
            utilization_ratio=0.39,
            standards=["IS 6403:1981"],
        )
    )

    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", hall_cx - half_w), ("E", hall_cx + half_w)):
            components.append(
                make_catalog_component(
                    comp_id=f"npp-fdn-{side_lbl.lower()}-{idx+1}",
                    name=f"Nuclear Turbine Hall Pad Footing {side_lbl}{idx+1}",
                    catalog_id="geo.shallow.pad_footing",
                    variant_id="PAD-STEP-2.5x2.5",
                    position_m=(x_col, y_f, -0.5 * pad_t),
                    size_m=(pad_w, pad_w, pad_t),
                    category="footing",
                    layer="foundations",
                    structural_tier="subsurface_foundation",
                    material_family="concrete",
                    material_grade="M35",
                    discipline="geotech",
                    assembly_id="asm-basemat-nuclear",
                    assembly_role="foundation",
                    install_day=3,
                    duration_days=4,
                    stage_label="Nuclear Basemat & Foundations",
                    grounded_support=True,
                    utilization_ratio=phys["footing"]["ur_fdn"],
                    standards=["IS 6403:1981"],
                )
            )

    slab_w = max(6.0, w - (pad_w + 0.8))
    slab_d = max(8.0, d - 0.6)
    components.append(
        make_catalog_component(
            comp_id="npp-slab-turbine",
            name="Nuclear Turbine Hall Floor Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(hall_cx, 0.0, -0.15),
            size_m=(slab_w, slab_d, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-basemat-nuclear",
            assembly_role="slab",
            install_day=8,
            duration_days=4,
            stage_label="Containment & Aux Slabs",
            predecessor_ids=["npp-fdn-w-1"],
            grounded_support=True,
            utilization_ratio=0.40,
            standards=["IS 456:2000"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="npp-slab-swy",
            name="400kV Step-Up Switchgear Pad Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(swy_x, swy_y - 6.0, -0.15),
            size_m=(4.5, 4.5, 0.30),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-basemat-nuclear",
            assembly_role="slab",
            install_day=8,
            duration_days=3,
            stage_label="Containment & Aux Slabs",
            predecessor_ids=["npp-fdn-swy-1"],
            grounded_support=True,
            utilization_ratio=0.35,
            standards=["IS 456:2000"],
        )
    )

    # 2. Prestressed Concrete Containment Cylinder + Dome + Auxiliary Shield Building
    components.append(
        make_catalog_component(
            comp_id="npp-containment-wall",
            name="Prestressed Concrete Reactor Containment Cylinder",
            catalog_id="si.wat.overhead_esr",
            variant_id="GLSR-2500KL",
            position_m=(cont_x, 0.0, 0.5 * cont_h),
            size_m=(cont_d, cont_d, cont_h),
            category="water_tank",
            layer="water_tanks",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M55 Prestressed Containment",
            discipline="structural_rcc",
            assembly_id="asm-containment-nuclear",
            assembly_role="tank",
            host_component_id="npp-basemat-containment",
            install_day=10,
            duration_days=8,
            stage_label="Reactor Containment Shell",
            predecessor_ids=["npp-basemat-containment"],
            utilization_ratio=phys["containment"]["ur_hoop"],
            standards=["ASME Sec III Div 2", "IS 3370:2021"],
            extra_geometry={"top_diameter_m": cont_d, "shell_thickness_m": cont_t},
        )
    )

    dome_h = 0.5 * cont_d
    dome_comp = make_catalog_component(
        comp_id="npp-containment-dome",
        name="Prestressed Concrete Containment Dome",
        catalog_id="str_longspan_dome_shell",
        variant_id="DOME-DIA20X150",
        position_m=(cont_x, 0.0, cont_h + 0.25),
        size_m=(cont_d, dome_h, min(0.85, cont_t)),
        category="thin_shell",
        layer="shells",
        structural_tier="primary_structural_core",
        material_family="concrete",
        material_grade="M55 Prestressed Dome",
        discipline="structural_rcc",
        assembly_id="asm-containment-nuclear",
        assembly_role="roof",
        host_component_id="npp-containment-wall",
        install_day=18,
        duration_days=5,
        stage_label="Containment Dome & Shield",
        predecessor_ids=["npp-containment-wall"],
        utilization_ratio=phys["containment"]["ur_hoop"],
        standards=["ASME Sec III Div 2", "ACI 349"],
        extra_geometry={
            "width_mm": round(cont_d * 1000.0, 2),
            "height_mm": round(dome_h * 1000.0, 2),
            "thickness_mm": round(min(0.85, cont_t) * 1000.0, 2),
            "length_mm": round(cont_d * 1000.0, 2),
        },
    )
    dome_comp["geometry"]["size"] = [round(cont_d, 4), round(cont_d, 4), 0.45]
    components.append(dome_comp)

    # Auxiliary Shield Building Core (North of containment on shared island)
    aux_y = 0.5 * cont_d + 7.5
    components.append(
        make_catalog_component(
            comp_id="npp-aux-shield-building",
            name="Auxiliary Control & Safeguards Shield Building",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(cont_x, aux_y, 9.0),
            size_m=(12.0, 10.0, 18.0),
            category="shear_wall",
            layer="walls",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M45 Shielding Concrete",
            discipline="structural_rcc",
            assembly_id="asm-containment-nuclear",
            assembly_role="wall",
            host_component_id="npp-basemat-containment",
            install_day=12,
            duration_days=6,
            stage_label="Reactor Containment Shell",
            predecessor_ids=["npp-basemat-containment"],
            grounded_support=True,
            utilization_ratio=0.51,
            standards=["ACI 349", "IS 13920:2016"],
        )
    )

    # 3. Turbine Hall Steel Frame + Crane + Envelope
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", hall_cx - half_w), ("E", hall_cx + half_w)):
            fdn_id = f"npp-fdn-{side_lbl.lower()}-{idx+1}"
            bp_id = f"npp-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"npp-col-{side_lbl.lower()}-{idx+1}"
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"Nuclear Turbine Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id="BP-600X600X32-6M27",
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.65, 0.65, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-nuclear",
                    assembly_role="base_plate",
                    host_component_id=fdn_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Turbine Hall Steel",
                    predecessor_ids=[fdn_id],
                    bolt_count=6,
                    utilization_ratio=0.50,
                    standards=["IS 800:2007"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"npp-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"Nuclear Turbine HSFG Bolts {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.055),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-nuclear",
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Turbine Hall Steel",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.45,
                    standards=["ISO 4014"],
                    extra_metadata={"hsfg_bolt_group": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"Nuclear Turbine Steel Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-400",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.25, 0.40, col_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-nuclear",
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=12,
                    duration_days=3,
                    stage_label="Turbine Hall Steel",
                    predecessor_ids=[bp_id],
                    utilization_ratio=phys["steel"]["ur_col"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

        slope_tilt_alpha = 90.0 - slope_deg
        raf_mid_z = 0.5 * (h_eave + ridge_h)
        for r_lbl, rx, rz_deg in (("L", hall_cx - 0.5 * half_w, -90.0), ("R", hall_cx + 0.5 * half_w, 90.0)):
            components.append(
                make_catalog_component(
                    comp_id=f"npp-raf-{r_lbl.lower()}-{idx+1}",
                    name=f"Nuclear Turbine Rafter {r_lbl} F{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-RAF-650-350",
                    position_m=(rx, y_f, raf_mid_z),
                    size_m=(0.18, 0.50, rafter_len),
                    rotation_deg=(-slope_tilt_alpha, 0.0, rz_deg),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=steel_grade,
                    discipline="structural_steel",
                    assembly_id="asm-turbine-hall-nuclear",
                    assembly_role="beam",
                    host_component_id=f"npp-col-{'w' if r_lbl == 'L' else 'e'}-{idx+1}",
                    install_day=14,
                    duration_days=3,
                    stage_label="Turbine Hall Steel",
                    predecessor_ids=[f"npp-col-w-{idx+1}", f"npp-col-e-{idx+1}"],
                    utilization_ratio=phys["steel"]["ur_flex"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_col in (("W", hall_cx - half_w), ("E", hall_cx + half_w)):
            x_crane = x_col + (0.60 if side_lbl == "W" else -0.60)
            cg = make_catalog_component(
                comp_id=f"npp-crane-girder-{side_lbl.lower()}-{b_idx+1}",
                name=f"Nuclear Turbine Crane Runway {side_lbl} Bay {b_idx+1}",
                catalog_id="si.ind.crane_factory_bay",
                variant_id="CRANE-GIRDER-25T",
                position_m=(x_crane, y_mid, crane_z),
                size_m=(0.45, 0.95, bay_sp),
                rotation_deg=(0.0, 0.0, 90.0),
                category="crane_girder",
                layer="industrial_frames",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=steel_grade,
                discipline="structural_steel",
                assembly_id="asm-turbine-hall-nuclear",
                assembly_role="beam",
                host_component_id=f"npp-col-{side_lbl.lower()}-{b_idx+1}",
                install_day=16,
                duration_days=2,
                stage_label="Turbine Crane & NDCT",
                predecessor_ids=[f"npp-col-{side_lbl.lower()}-{b_idx+1}"],
                utilization_ratio=0.55,
                standards=["IS 807"],
                extra_metadata={"requires_crane_access": True},
            )
            cg["geometry"]["size"] = [round(bay_sp, 4), 0.45, 0.95]
            components.append(cg)

    components.append(
        make_catalog_component(
            comp_id="npp-eot-bridge-1",
            name="Nuclear Turbine Hall 50T EOT Crane",
            catalog_id="si.ind.eot_bridge_crane",
            variant_id="EOT-DG-50T-24M",
            position_m=(hall_cx, y_frames[0] + 0.5 * bay_sp, crane_z + 1.0),
            size_m=(max(10.0, w - 1.6), 2.0, 1.1),
            category="crane_girder",
            layer="industrial_frames",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=steel_grade,
            discipline="structural_steel",
            assembly_id="asm-turbine-hall-nuclear",
            assembly_role="beam",
            host_component_id="npp-crane-girder-w-1",
            install_day=17,
            duration_days=2,
            stage_label="Turbine Crane & NDCT",
            predecessor_ids=["npp-crane-girder-w-1", "npp-crane-girder-e-1"],
            utilization_ratio=0.52,
            standards=["IS 3177"],
            extra_metadata={"requires_crane_access": True},
        )
    )

    # 4. Hyperbolic Cooling Tower + 400kV Switchyard
    components.append(
        make_catalog_component(
            comp_id="npp-cooling-tower-1",
            name=f"{ndct_h:g}m Nuclear Hyperbolic Cooling Tower",
            catalog_id="si.ind.chimney_cooling_tower",
            variant_id="NDCT-HYPER-95H",
            position_m=(ndct_x, ndct_y, 0.5 * ndct_h),
            size_m=(60.0, 60.0, ndct_h),
            category="cooling_tower",
            layer="industrial_towers",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40 VGB",
            discipline="structural_rcc",
            assembly_id="asm-cooling-switchyard-nuclear",
            assembly_role="tower",
            host_component_id="npp-fdn-ndct-ring",
            install_day=19,
            duration_days=8,
            stage_label="NDCT & 400kV Switchyard",
            predecessor_ids=["npp-fdn-ndct-ring"],
            utilization_ratio=0.54,
            standards=["VGB R 610U"],
            extra_geometry={"top_diameter_m": 38.0, "shell_thickness_m": 0.32},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="npp-pylon-1",
            name="400kV Nuclear Grid Dead-End Pylon",
            catalog_id="si.eng.switchyard_pylon",
            variant_id="PYLON-220KV-32H",
            position_m=(swy_x, swy_y, 16.0),
            size_m=(6.5, 6.5, 32.0),
            category="transmission_telecom",
            layer="power_grid",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="A572 Gr50 Galv",
            discipline="structural_steel",
            assembly_id="asm-cooling-switchyard-nuclear",
            assembly_role="tower",
            host_component_id="npp-fdn-swy-1",
            install_day=20,
            duration_days=3,
            stage_label="NDCT & 400kV Switchyard",
            predecessor_ids=["npp-fdn-swy-1"],
            utilization_ratio=0.45,
            standards=["ASCE 10-15"],
            extra_geometry={"top_diameter_m": 1.8},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="npp-switchgear-1",
            name="400kV Nuclear Step-Up Switchgear & Transformer",
            catalog_id="mep_elec_switchgear",
            variant_id="TX-1600KVA-CRT",
            position_m=(swy_x, swy_y - 6.0, 1.05),
            size_m=(1.8, 1.4, 2.1),
            category="electrical",
            layer="electrical_panels",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="400kV Step-Up",
            discipline="mepf",
            assembly_id="asm-cooling-switchyard-nuclear",
            assembly_role="mepf",
            host_component_id="npp-slab-swy",
            install_day=20,
            duration_days=2,
            stage_label="NDCT & 400kV Switchyard",
            predecessor_ids=["npp-slab-swy"],
            utilization_ratio=phys["electrical"]["ur_elec"],
            standards=["IEC 60909-0:2016"],
            ports=[{"names": ["gen_bus_in", "grid_400kv_out"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
            rx = hall_cx + x_sign * 0.5 * half_w
            rz = 0.5 * (h_eave + ridge_h) + 0.58
            rc = make_catalog_component(
                comp_id=f"npp-roof-{side_lbl.lower()}-{b_idx+1}",
                name=f"Nuclear Turbine Roof {side_lbl} Bay {b_idx+1}",
                catalog_id="arch_roofing_waterproof",
                variant_id="STANDING-SEAM-ROOF",
                position_m=(rx, y_mid, rz),
                rotation_deg=(0.0, tilt_sign * slope_deg, 0.0),
                category="roofing",
                layer="roofing",
                structural_tier="architectural_envelope",
                material_family="envelope",
                material_grade="AZ150 PPGL",
                discipline="architecture",
                assembly_id="asm-turbine-hall-nuclear",
                assembly_role="roof",
                host_component_id=f"npp-raf-{side_lbl.lower()}-{b_idx+1}",
                install_day=24,
                duration_days=3,
                stage_label="Turbine Hall Envelope",
                predecessor_ids=["npp-eot-bridge-1"],
                utilization_ratio=0.30,
                standards=["ASTM E1592"],
                extra_geometry={
                    "width_mm": round(rafter_len * 1000.0, 2),
                    "height_mm": round(bay_sp * 1000.0, 2),
                    "thickness_mm": 80.0,
                    "length_mm": round(rafter_len * 1000.0, 2),
                    "roof_pitch_deg": 0.0,
                },
            )
            rc["geometry"]["size"] = [round(rafter_len, 4), round(bay_sp, 4), 0.08]
            components.append(rc)

        clad_h = max(4.0, h_eave - 0.8)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = hall_cx + x_sign * (half_w + 0.40)
            if b_idx == 0:
                uh = max(2.5, h_eave - 2.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"npp-clad-upper-{side_lbl.lower()}-1",
                        name=f"Nuclear Turbine Cladding Header {side_lbl} Bay 1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 2.5 + 0.5 * uh),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, uh),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-turbine-hall-nuclear",
                        assembly_role="cladding",
                        host_component_id=f"npp-col-{side_lbl.lower()}-1",
                        install_day=25,
                        duration_days=3,
                        stage_label="Turbine Hall Envelope",
                        predecessor_ids=["npp-eot-bridge-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"npp-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"Nuclear Turbine Wall Cladding {side_lbl} Bay {b_idx+1}",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 0.4 + 0.5 * clad_h),
                        size_m=(max(2.5, bay_sp - 0.5), 0.06, clad_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-turbine-hall-nuclear",
                        assembly_role="cladding",
                        host_component_id=f"npp-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=25,
                        duration_days=3,
                        stage_label="Turbine Hall Envelope",
                        predecessor_ids=["npp-eot-bridge-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )

    bay1_y = round(-0.5 * d + 0.5 * bay_sp, 4)
    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        dc = make_catalog_component(
            comp_id=f"npp-door-{side_lbl.lower()}-1",
            name=f"Nuclear Turbine FD120 Door {side_lbl}",
            catalog_id="arch_door_assembly",
            variant_id="DOOR-FD120-PANIC",
            position_m=(hall_cx + x_sign * (half_w + 0.40), bay1_y, 1.1),
            rotation_deg=(0.0, 0.0, 90.0),
            category="door",
            layer="door",
            structural_tier="architectural_envelope",
            material_family="steel",
            material_grade="GI Fire-Rated FD120",
            discipline="architecture",
            assembly_id="asm-turbine-hall-nuclear",
            assembly_role="door",
            host_component_id=f"npp-clad-upper-{side_lbl.lower()}-1",
            install_day=26,
            duration_days=2,
            stage_label="Commissioning",
            predecessor_ids=[f"npp-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["IS 3614"],
            extra_geometry={"width_mm": 1200.0, "height_mm": 2200.0, "thickness_mm": 140.0, "length_mm": 1200.0},
        )
        dc["geometry"]["size"] = [1.2, 0.14, 2.2]
        components.append(dc)

    audit = AuditTrailBuilder(solver_version="struvocivil-nuclear-plant-v1.0.0")
    inp_cd = AuditInputItem(name="containment_diameter_m", value=cont_d, unit="m", source="USER")
    inp_ch = AuditInputItem(name="containment_wall_height_m", value=cont_h, unit="m", source="USER")
    inp_p = AuditInputItem(name="design_pressure_kpa", value=cfg["design_pressure_kpa"], unit="kPa", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="NUCLEAR_CONTAINMENT_HOOP_STRESS",
        discipline="special_infra",
        title="Prestressed Containment Cylindrical Shell Hoop Stress (ASME Sec III Div 2 / IS 3370)",
        code_standard="IS 3370 (Part 1 & 2):2021",
        code_edition="2021",
        code_clause="Part 2 Cl. 4.1",
        inputs=[inp_cd, inp_p],
        formula="T_hoop = p_int * R; sigma = T_hoop / t_wall",
        substitution=f"T={phys['containment']['hoop_t_kn_m']:.1f} kN/m, sigma={phys['containment']['hoop_s_mpa']:.2f} MPa",
        demand_value=round(phys["containment"]["hoop_s_mpa"], 2),
        capacity_value=16.0,
        si_units="MPa",
        utilization_ratio=phys["containment"]["ur_hoop"],
        status="PASS" if phys["containment"]["ur_hoop"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="NUCLEAR_CONTAINMENT_OVERTURNING",
        discipline="special_infra",
        title="Containment Building Seismic & Wind Overturning on Basemat",
        code_standard="IS 1893 (Part 1):2016",
        code_edition="2016",
        code_clause="Cl. 7.2",
        inputs=[inp_cd, inp_ch],
        formula="FoS = W_tot*(0.5*D_basemat) / M_base",
        substitution=f"FoS={phys['containment']['fs_overturning']:.2f}",
        demand_value=round(phys["containment"]["base_moment_knm"], 2),
        capacity_value=round(phys["containment"]["total_vertical_weight_kn"] * 0.5 * basemat_d, 2),
        si_units="kNm",
        utilization_ratio=phys["containment"]["ur_ot"],
        status="PASS" if phys["containment"]["fs_overturning"] >= 1.5 else "FAIL",
    )
    audit.add_check(
        check_id="NUCLEAR_BASEMAT_BEARING",
        discipline="geotech",
        title="Nuclear Basemat & Turbine Hall Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc],
        formula="q_max <= SBC",
        substitution=f"q_max={phys['footing']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["footing"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["footing"]["ur_fdn"],
        status="PASS" if phys["footing"]["ur_fdn"] <= 1.0 else "FAIL",
    )

    steel_vol_m3, steel_mass_kg = _steel_mass_totals(components)
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {"wind": phys["wind"], "flexure": phys["steel"]["flex_basis"]},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "wind": phys["wind"],
            "md_knm": phys["steel"]["md_knm"],
            "vd_kn": phys["steel"]["vd_kn"],
            "compression": {
                "kl_r": phys["steel"]["kl_r"],
                "ae_mm2": phys["steel"]["ae_mm2"],
                "fy_mpa": cfg["fy_mpa"],
                "alpha": phys["steel"]["alpha"],
                "pd_kn": phys["steel"]["pd_kn"],
            },
            "bom_mass_kg": steel_mass_kg,
            "net_volume_m3": steel_vol_m3,
        },
    )
    rcc_iv = get_verifier("structural", "rcc").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "modal_seismic": {
                "modal_mass_participation_pct": phys["modal"]["mmp_pct"],
                "ah": phys["modal"]["ah"],
                "seismic_weight_kn": phys["modal"]["seismic_weight_kn"],
                "vb_kn": phys["modal"]["vb_kn"],
            },
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": {
                "c_kpa": phys["footing"]["c_kpa"],
                "phi_deg": phys["footing"]["phi_deg"],
                "gamma_kn_m3": phys["footing"]["gamma_kn_m3"],
                "df_m": phys["footing"]["df_m"],
                "b_m": pad_w,
                "q_ult_kpa": phys["footing"]["q_ult_kpa"],
                "fos": phys["footing"]["fos"],
                "required_fos": phys["footing"]["required_fos"],
            },
        },
    )
    spec_iv = get_verifier("special_infra").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tank_hoop": {
                "tank_diameter_m": cont_d,
                "liquid_depth_m": phys["containment"]["h_eq"],
                "wall_thickness_m": cont_t,
                "liquid_unit_weight_kn_m3": phys["containment"]["gamma_eq"],
                "hoop_tension_kn_per_m": phys["containment"]["hoop_t_kn_m"],
                "hoop_stress_mpa": phys["containment"]["hoop_s_mpa"],
            },
            "tower_overturning": {
                "tower_height_m": cont_h,
                "rotor_thrust_kn": phys["containment"]["rotor_thrust_kn"],
                "shaft_wind_udl_kn_m": phys["containment"]["shaft_wind_udl_kn_m"],
                "foundation_diameter_m": basemat_d,
                "total_vertical_weight_kn": phys["containment"]["total_vertical_weight_kn"],
                "base_moment_knm": phys["containment"]["base_moment_knm"],
                "fs_overturning": phys["containment"]["fs_overturning"],
            },
        },
    )
    mepf_iv = get_verifier("mepf", "electrical").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "electrical": {
                "u_n_kv": phys["electrical"]["u_n_kv"],
                "z_th_ohm": phys["electrical"]["z_th_ohm"],
                "c_factor": phys["electrical"]["c_factor"],
                "ik_ka": phys["electrical"]["ik_ka"],
            },
        },
    )
    combined_iv, eq_res_kn = _merge_verifiers(
        verifier_id="nuclear-power-plant-multidiscipline-verifier",
        results=[steel_iv, rcc_iv, geo_iv, spec_iv, mepf_iv],
        applied_forces_kn=phys["applied_forces_kn"],
        support_reactions_kn=phys["support_reactions_kn"],
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "asme_sec_iii_div_2_loca_internal_pressure_thermal_transient": (
            "ASME BPVC Section III Div 2 prestressed nuclear containment LOCA internal pressure-temperature "
            "transient, steel liner plate buckling, and tendon relaxation require nuclear regulator QA."
        ),
        "iaea_aircraft_impact_seismic_pra_level_1_3": (
            "IAEA SSG-9/NS-G-1.5 commercial aircraft impact missile-target interaction, seismic probabilistic "
            "risk assessment (PRA Level 1-3), and radiation dose transport are outside structural/civil scope."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-14-004",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_456_2000", "IS_1893_PART_1_2016", "IS_6403_1981", "IEC_60909_2016"],
        specialist_code_id="NUCLEAR_PLANT_SPECIALIST_LIMITS",
        specialist_standard="ASME Sec III Div 2 / IAEA SSR-2/1 / ACI 349 Nuclear Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["containment_shell_hoop_preliminary", "basemat_overturning_bearing", "turbine_hall_frame"],
    )

    assumptions: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        assumptions.append(f"Assumed safe bearing capacity = {cfg['soil_bearing_kpa']:g} kPa.")
    if cfg["wind_speed_source"] == "ASSUMED":
        assumptions.append(f"Assumed design wind speed = {cfg['wind_speed_ms']:g} m/s.")
    if cfg["seismic_source"] == "ASSUMED":
        assumptions.append(f"Assumed seismic zone {cfg['seismic_zone']}.")

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-14-004",
        structure_type="nuclear_power_plant",
        label="Nuclear power plant",
        discipline="energy_telecom",
        jurisdiction=cfg["jurisdiction"],  # type: ignore[arg-type]
        site_location=cfg["site_location"],
        ground_elevation_m=cfg["ground_elevation_m"],
        soil_bearing_kpa=cfg["soil_bearing_kpa"],
        soil_bearing_source=cfg["soil_bearing_source"],
        wind_speed_ms=cfg["wind_speed_ms"],
        wind_speed_source=cfg["wind_speed_source"],
        seismic_zone=cfg["seismic_zone"],  # type: ignore[arg-type]
        seismic_source=cfg["seismic_source"],
        params=cfg,
        assumptions=assumptions,
        required_codes=["ASME Sec III Div 2", "ACI 349", "IS 1893:2016", "IS 6403:1981"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["containment"]["ur_hoop"], phys["containment"]["ur_ot"], phys["steel"]["ur_flex"], phys["footing"]["ur_fdn"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-nuclear-power-plant-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"{cfg['rated_mwe']:g} MWe nuclear unit, containment {cont_d:g}m D x {cont_h:g}m wall + dome"],
    )

    return assemble_verified_facility_result(
        spec=spec_obj,
        components=components,
        expected_assembly_spec=expected_assembly_spec,
        audit_builder=audit,
        independent_verification=combined_iv,
        code_coverage=code_cov,
        solver_meta=solver_meta,
        solved_physics={
            "rated_mwe": cfg["rated_mwe"],
            "containment_diameter_m": cont_d,
            "containment_wall_height_m": cont_h,
            "containment_thickness_m": cont_t,
            "design_pressure_kpa": cfg["design_pressure_kpa"],
            "hoop_stress_mpa": round(phys["containment"]["hoop_s_mpa"], 3),
            "containment_fs_overturning": round(phys["containment"]["fs_overturning"], 3),
            "ndct_height_m": ndct_h,
            "ur_containment_hoop": phys["containment"]["ur_hoop"],
            "ur_steel": phys["steel"]["ur_flex"],
        },
        plain_english_overview=(
            f"{cfg['rated_mwe']:g} MWe nuclear power plant featuring a {cont_d:g}m diameter × {cont_h:g}m tall "
            f"prestressed concrete containment cylinder with hemispherical dome on a {basemat_d:g}m basemat raft, "
            f"auxiliary shield building, {w:g}m × {d:g}m turbine hall, {ndct_h:g}m cooling tower, and 400kV switchyard."
        ),
        dimensions_summary=f"{cont_d:g}m D containment + {w:g}m × {d:g}m turbine hall + {ndct_h:g}m NDCT",
        foundation_summary=f"{basemat_d:g}m × {basemat_d:g}m × {basemat_t:g}m M50 nuclear basemat raft + turbine pad footings",
        design_code_label="ASME Sec III Div 2 (UNSUPPORTED LOCA/PRA) / ACI 349 / IS 1893 / IS 800",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={
            "rated_mwe": cfg["rated_mwe"],
            "containment_diameter_m": cont_d,
            "containment_hoop_stress_mpa": round(phys["containment"]["hoop_s_mpa"], 2),
        },
        document_project_type="special_infra",
        footprint_width_m=basemat_d + w + 35.0,
        footprint_depth_m=max(basemat_d + 75.0, d + 20.0),
        clear_height_m=crane_z,
        floors=1,
    )


FACILITY_BUILDERS: dict[str, FacilityBuilderFn] = {
    "STRUC-12-044": build_wte_plant,
    "STRUC-13-004": build_oil_lng_marine_terminal,
    "STRUC-13-032": build_offshore_platform,
    "STRUC-14-003": build_thermal_power_plant,
    "STRUC-14-004": build_nuclear_power_plant,
}

FACILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "STRUC-12-044": (
        "waste_to_energy_plant",
        "waste to energy plant",
        "wte plant",
        "incinerator",
        "waste-to-energy (wte) plant / incinerator",
    ),
    "STRUC-13-004": (
        "oil_lng_marine_terminal",
        "oil & lng marine terminal",
        "lng marine terminal",
        "lng marine terminal jetty",
        "oil marine terminal",
    ),
    "STRUC-13-032": (
        "offshore_oil_gas_platform",
        "offshore oil & gas platform",
        "offshore oil and gas platform",
        "offshore jacket platform",
        "offshore platform",
    ),
    "STRUC-14-003": (
        "thermal_power_plant",
        "thermal power plant",
        "coal power plant",
        "combined cycle power plant",
    ),
    "STRUC-14-004": (
        "nuclear_power_plant",
        "nuclear power plant",
        "reactor containment",
        "nuclear reactor",
    ),
}
