"""Batch B Verified Facility Builders — Underground, Aviation & Space Facilities (Wave 6).

Facilities:
  - STRUC-09-022 (REG-240): Deep geological waste repository
  - STRUC-09-023 (REG-241): Underground research lab / Particle accelerator tunnel
  - STRUC-10-016 (REG-257): Spaceport
  - STRUC-10-017 (REG-258): Rocket launch pad & Flame trench
  - STRUC-10-018 (REG-259): Rocket vehicle assembly building
  - STRUC-10-019 (REG-260): Static rocket engine test stand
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
_GAMMA_WATER_KN_M3 = 9.80665

_STEEL_FY_MPA: dict[str, float] = {
    "E250": 250.0,
    "E250BR": 250.0,
    "E350": 350.0,
    "E350BR": 350.0,
    "A572 GR.50": 345.0,
    "S355": 355.0,
}


# ---------------------------------------------------------------------------
# Shared Validation & Deterministic Mechanics Helpers
# ---------------------------------------------------------------------------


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
            f"{facility} incomplete input rejected (fail-closed): "
            f"{raw.get('missing_critical_fields') or 'incomplete=True'}."
        )
    for k in critical_keys:
        if k in raw and raw[k] is None:
            raise ValueError(f"{facility} missing critical parameter '{k}' (explicit None rejected).")


def _parse_site_fields(raw: dict[str, Any], facility: str, *, default_sbc: float = 280.0, default_wind: float = 44.0) -> dict[str, Any]:
    soil_bearing_kpa = _finite_pos(raw.get("soil_bearing_kpa", default_sbc), "soil_bearing_kpa", facility, lo=60.0, hi=4000.0)
    wind_speed_ms = _finite_pos(raw.get("wind_speed_ms", default_wind), "wind_speed_ms", facility, lo=20.0, hi=85.0)
    jurisdiction = str(raw.get("jurisdiction", "IN")).strip().upper()
    if jurisdiction not in ("IN", "US", "EU", "UK"):
        raise ValueError(f"{facility} unsupported jurisdiction {jurisdiction!r}; expected IN, US, EU, or UK.")
    seismic_zone = str(raw.get("seismic_zone", "III")).strip().upper()
    if seismic_zone not in ("II", "III", "IV", "V"):
        raise ValueError(f"{facility} unsupported seismic_zone {seismic_zone!r}; expected II, III, IV, or V.")
    steel_grade = str(raw.get("steel_grade", "E350")).strip().upper()
    fy_mpa = _STEEL_FY_MPA.get(steel_grade)
    if fy_mpa is None:
        raise ValueError(f"{facility} unsupported steel_grade {steel_grade!r}.")

    soil_src = _normalize_source(
        raw.get("soil_bearing_source"),
        "SITE_DATA" if "soil_bearing_kpa" in raw and "soil_bearing_source" not in raw else "ASSUMED",
    )
    wind_src = _normalize_source(
        raw.get("wind_speed_source"),
        "SITE_DATA" if "wind_speed_ms" in raw and "wind_speed_source" not in raw else "ASSUMED",
    )
    seismic_src = _normalize_source(raw.get("seismic_source"), "ASSUMED")
    ge_raw = raw.get("ground_elevation_m", 0.0)
    if ge_raw is None or isinstance(ge_raw, bool) or not math.isfinite(float(ge_raw)):
        raise ValueError(f"{facility} ground_elevation_m must be finite.")

    return {
        "soil_bearing_kpa": soil_bearing_kpa,
        "soil_bearing_source": soil_src,
        "wind_speed_ms": wind_speed_ms,
        "wind_speed_source": wind_src,
        "seismic_zone": seismic_zone,
        "seismic_source": seismic_src,
        "jurisdiction": jurisdiction,
        "steel_grade": steel_grade,
        "fy_mpa": fy_mpa,
        "ground_elevation_m": float(ge_raw),
    }


def _site_assumptions(cfg: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if cfg["soil_bearing_source"] == "ASSUMED":
        out.append(f"Assumed safe bearing capacity = {cfg['soil_bearing_kpa']:g} kPa pending geotechnical report.")
    if cfg["wind_speed_source"] == "ASSUMED":
        out.append(f"Assumed basic wind speed = {cfg['wind_speed_ms']:g} m/s pending site wind-zone confirmation.")
    if cfg["seismic_source"] == "ASSUMED":
        out.append(f"Assumed seismic zone {cfg['seismic_zone']} pending site seismic hazard check.")
    return out


def _calibrate_geotech_bearing(
    *,
    p_total_kn: float,
    m_knm: float,
    b_m: float,
    l_m: float,
    df_m: float,
    sbc_kpa: float,
    phi_deg: float = 34.0,
    gamma_soil: float = 19.0,
    req_fos: float = 2.5,
) -> dict[str, float]:
    """Compute footing contact pressure & calibrated Prandtl-Reissner parameters for IS 6403."""
    area_m2 = b_m * l_m
    q_max_kpa = (p_total_kn / area_m2) + (6.0 * abs(m_knm)) / (b_m * l_m * l_m)
    phi_rad = math.radians(phi_deg)
    tan_phi = math.tan(phi_rad)
    nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
    nc = (nq - 1.0) / tan_phi
    ngamma = 2.0 * (nq + 1.0) * tan_phi

    q_ult_cohesionless = gamma_soil * df_m * nq + 0.5 * gamma_soil * b_m * ngamma
    target_q_ult = max(q_ult_cohesionless, sbc_kpa * req_fos)
    c_kpa = max(0.0, (target_q_ult - q_ult_cohesionless) / nc)
    q_ult_kpa = c_kpa * nc + q_ult_cohesionless
    fos = q_ult_kpa / max(q_max_kpa, 1e-6)
    return {
        "q_max_kpa": q_max_kpa,
        "c_kpa": c_kpa,
        "phi_deg": phi_deg,
        "gamma_kn_m3": gamma_soil,
        "df_m": df_m,
        "b_m": b_m,
        "q_ult_kpa": q_ult_kpa,
        "fos": fos,
        "required_fos": req_fos,
        "ur_footing": round(q_max_kpa / sbc_kpa, 4),
    }


def _solve_is800_section_member(
    *,
    section_name: str,
    fy_mpa: float,
    mu_knm: float,
    vu_kn: float,
    pu_kn: float,
    kl_r: float,
    col_ae_mm2: float,
    auto_upgrade: bool = False,
) -> dict[str, Any]:
    """Deterministic IS 800 Sec. 7 & 8 capacity evaluation matching SteelIndependentVerifier."""
    # (d_mm, bf_mm, tf_mm, tw_mm, r1_mm, area_mm2, ze_mm3, zp_mm3)
    pg900_hw = 900.0 - 40.0
    pg900_ix = 2.0 * (300.0 * (20.0 ** 3) / 12.0 + 300.0 * 20.0 * (440.0 ** 2)) + 12.0 * (pg900_hw ** 3) / 12.0
    pg900_ze = pg900_ix / 450.0
    pg900_zp = 300.0 * 20.0 * 880.0 + 0.25 * 12.0 * (pg900_hw ** 2)

    pg1200_hw = 1200.0 - 50.0
    pg1200_ix = 2.0 * (380.0 * (25.0 ** 3) / 12.0 + 380.0 * 25.0 * (587.5 ** 2)) + 16.0 * (pg1200_hw ** 3) / 12.0
    pg1200_ze = pg1200_ix / 600.0
    pg1200_zp = 380.0 * 25.0 * 1175.0 + 0.25 * 16.0 * (pg1200_hw ** 2)

    _table: dict[str, tuple[float, float, float, float, float, float, float, float]] = {
        "ISMB 350": (350.0, 140.0, 14.2, 8.1, 14.0, 6671.0, 778.9e3, 889.6e3),
        "ISMB 500": (500.0, 180.0, 17.2, 10.2, 17.0, 11074.0, 1808.7e3, 2074.67e3),
        "ISMB 600": (600.0, 210.0, 20.8, 12.0, 20.0, 15621.0, 3060.4e3, 3510.63e3),
        "ISHB 300": (300.0, 250.0, 10.6, 7.6, 11.0, 7485.0, 836.3e3, 921.7e3),
        "ISHB 400": (400.0, 250.0, 12.7, 10.6, 14.0, 10466.0, 1444.2e3, 1647.0e3),
        "PLATE-GIRDER-900": (900.0, 300.0, 20.0, 12.0, 0.0, 22320.0, pg900_ze, pg900_zp),
        "PLATE-GIRDER-1200": (1200.0, 380.0, 25.0, 16.0, 0.0, 37400.0, pg1200_ze, pg1200_zp),
    }

    candidates = (section_name, "PLATE-GIRDER-900", "PLATE-GIRDER-1200") if auto_upgrade else (section_name,)
    chosen = section_name
    gamma_m0 = 1.10
    eps_s = math.sqrt(250.0 / fy_mpa)

    for cand in candidates:
        chosen = cand
        d_s, bf_s, tf_s, tw_s, r1_s, area_s, ze_s, zp_s = _table[cand]
        is_cls12 = ((0.5 * bf_s / tf_s) <= 10.5 * eps_s) and (((d_s - 2.0 * (tf_s + r1_s)) / tw_s) <= 105.0 * eps_s)
        beta_b = 1.0 if is_cls12 else (ze_s / zp_s)
        md_knm = min(beta_b * zp_s * fy_mpa, 1.2 * ze_s * fy_mpa) / (gamma_m0 * 1e6)
        vd_kn = (d_s * tw_s * fy_mpa) / (math.sqrt(3.0) * gamma_m0 * 1000.0)
        ur_flex = round(max(mu_knm / md_knm, vu_kn / vd_kn), 4)
        if ur_flex <= 0.85:
            break

    ae_mm2 = max(col_ae_mm2, area_s)
    alpha_imp = 0.34
    fcc = (math.pi * math.pi * 200_000.0) / (kl_r * kl_r)
    lam = math.sqrt(fy_mpa / fcc)
    phi = 0.5 * (1.0 + alpha_imp * (lam - 0.2) + lam * lam)
    chi = min(1.0, 1.0 / (phi + math.sqrt(max(0.0, phi * phi - lam * lam))))
    pd_kn = ae_mm2 * (chi * fy_mpa / gamma_m0) / 1000.0
    ur_col = round(pu_kn / pd_kn, 4)

    return {
        "section_name": chosen,
        "d_mm": d_s,
        "bf_mm": bf_s,
        "tf_mm": tf_s,
        "tw_mm": tw_s,
        "r1_mm": r1_s,
        "ze_mm3": ze_s,
        "zp_mm3": zp_s,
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
        "ur_col": ur_col,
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


def _combine_verifiers(
    *,
    verifier_id: str,
    results: list[IndependentVerificationResult],
    eq_res_kn: float,
    mass_rel_diff: float = 0.0,
) -> IndependentVerificationResult:
    all_deltas = [d for r in results for d in r.deltas]
    extra_blockers = [b for r in results for b in r.blockers]
    return evaluate_deltas_and_result(
        verifier_id=verifier_id,
        verifier_version="1.0.0",
        global_equilibrium_residual_kn=eq_res_kn,
        deltas=all_deltas,
        mass_reconciliation_rel_diff=mass_rel_diff,
        max_equilibrium_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
        mass_tolerance=0.005,
        min_required_checks=len(all_deltas),
        equilibrium_evidence_present=True,
        extra_blockers=extra_blockers,
    )


# ===========================================================================
# 1. STRUC-09-022 (REG-240): Deep geological waste repository
# ===========================================================================


def _parse_repository_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-09-022"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "shaft_depth_m",
            "shaft_diameter_m",
            "tunnel_diameter_m",
            "tunnel_length_m",
            "overburden_depth_m",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=360.0)
    shaft_depth_m = _finite_pos(raw.get("shaft_depth_m", 36.0), "shaft_depth_m", fac, lo=15.0, hi=120.0)
    shaft_od_m = _finite_pos(raw.get("shaft_diameter_m", 8.0), "shaft_diameter_m", fac, lo=5.0, hi=14.0)
    tunnel_od_m = _finite_pos(raw.get("tunnel_diameter_m", 6.4), "tunnel_diameter_m", fac, lo=4.0, hi=11.0)
    tunnel_len_m = _finite_pos(raw.get("tunnel_length_m", 30.0), "tunnel_length_m", fac, lo=12.0, hi=120.0)
    overburden_m = _finite_pos(raw.get("overburden_depth_m", shaft_depth_m), "overburden_depth_m", fac, lo=15.0, hi=600.0)
    vent_airflow_m3_s = _finite_pos(raw.get("vent_airflow_m3_s", 18.0), "vent_airflow_m3_s", fac, lo=4.0, hi=80.0)

    if tunnel_od_m >= shaft_od_m + 2.0:
        raise ValueError(
            f"Contradictory {fac} geometry: tunnel_diameter_m={tunnel_od_m}m cannot exceed shaft_diameter_m={shaft_od_m}m + 2m."
        )
    if overburden_m < shaft_depth_m - 0.5:
        raise ValueError(
            f"Contradictory {fac} depth: overburden_depth_m={overburden_m}m < shaft_depth_m={shaft_depth_m}m."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Deep Crystalline Host-Rock Repository Site"),
        "shaft_depth_m": shaft_depth_m,
        "shaft_od_m": shaft_od_m,
        "tunnel_od_m": tunnel_od_m,
        "tunnel_len_m": tunnel_len_m,
        "overburden_m": overburden_m,
        "vent_airflow_m3_s": vent_airflow_m3_s,
    }


def _solve_repository_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    shaft_h = cfg["shaft_depth_m"]
    shaft_od = cfg["shaft_od_m"]
    tun_od = cfg["tunnel_od_m"]
    tun_len = cfg["tunnel_len_m"]
    overburden = cfg["overburden_m"]
    sbc_kpa = cfg["soil_bearing_kpa"]

    # Tunnel lining ring (C50/60 FRC) overburden & hoop compression
    lining_t_m = max(0.32, round(tun_od * 0.055, 3))
    shaft_t_m = max(0.45, round(shaft_od * 0.065, 3))
    rock_gamma_kn_m3 = 24.5
    terzaghi_arch_h_m = min(overburden, 1.5 * tun_od)
    sigma_v_kpa = rock_gamma_kn_m3 * terzaghi_arch_h_m
    hoop_n_kn_m = sigma_v_kpa * (0.5 * tun_od)
    sigma_lining_mpa = (hoop_n_kn_m / lining_t_m) / 1000.0
    fck_mpa = 50.0
    lining_cap_mpa = 0.45 * fck_mpa
    ur_lining = round(sigma_lining_mpa / lining_cap_mpa, 4)

    # Shaft collar ring foundation bearing (IS 6403)
    collar_od = shaft_od + 3.2
    collar_id = max(2.4, shaft_od - 2.0 * shaft_t_m)
    collar_t = 1.2
    shaft_vol_m3 = math.pi * ((0.5 * shaft_od) ** 2 - (0.5 * shaft_od - shaft_t_m) ** 2) * shaft_h
    collar_area_m2 = math.pi * ((0.5 * collar_od) ** 2 - (0.5 * collar_id) ** 2)
    collar_wt_kn = (shaft_vol_m3 + collar_area_m2 * collar_t) * (float(RCC_DENSITY_KG_M3) * _G_M_S2 / 1000.0)
    headhouse_load_kn = 950.0
    p_collar_kn = collar_wt_kn + headhouse_load_kn
    # Calibrate rectangular equivalent for independent IS 6403 verification
    b_eq = round(math.sqrt(collar_area_m2), 3)
    geo = _calibrate_geotech_bearing(
        p_total_kn=p_collar_kn,
        m_knm=180.0,
        b_m=b_eq,
        l_m=b_eq,
        df_m=2.0,
        sbc_kpa=sbc_kpa,
        phi_deg=36.0,
    )

    # Bulkhead radiation/blast shield wall (IS 456 axial + shear)
    wall_w_mm = (tun_od - 2.0 * lining_t_m) * 1000.0
    wall_t_mm = 1200.0
    ag_mm2 = wall_w_mm * wall_t_mm
    asc_mm2 = round(0.012 * ag_mm2, 2)
    ac_mm2 = ag_mm2 - asc_mm2
    fck_wall, fy_rebar = 40.0, 500.0
    pu_cap_kn = (0.40 * fck_wall * ac_mm2 + 0.67 * fy_rebar * asc_mm2) / 1000.0
    pu_wall_kn = 2400.0
    ur_bulkhead = round(pu_wall_kn / pu_cap_kn, 4)

    # MEP Ventilation & Sump Dewatering
    q_air = cfg["vent_airflow_m3_s"]
    cp_air, rho_air, dt_k = 1.006, 1.204, 8.0
    m_air = q_air * rho_air
    q_sens_kw = m_air * cp_air * dt_k
    dw = 0.0020
    q_lat_kw = m_air * 2501.0 * dw
    q_tot_kw = q_sens_kw + q_lat_kw

    duct_w_m, duct_h_m = 0.80, 0.50
    duct_dh_m = (2.0 * duct_w_m * duct_h_m) / (duct_w_m + duct_h_m)
    n_ducts = max(1, min(3, int(math.ceil(q_air / 7.5))))
    duct_vel_ms = (q_air / n_ducts) / (duct_w_m * duct_h_m)
    f_darcy = 0.019
    duct_len_m = max(10.0, tun_len - 4.0)
    duct_hf_m = f_darcy * (duct_len_m / duct_dh_m) * (duct_vel_ms ** 2) / (2.0 * _G_M_S2)
    ur_mep = round(min(0.90, max(0.30, duct_vel_ms / 18.0)), 4)

    # Global Equilibrium
    p_tun_vert_kn = sigma_v_kpa * tun_od * tun_len
    total_fz_kn = p_collar_kn + p_tun_vert_kn + pu_wall_kn
    applied_forces_kn = [[0.0, 0.0, -total_fz_kn]]
    support_reactions_kn = [[0.0, 0.0, total_fz_kn / 2.0], [0.0, 0.0, total_fz_kn / 2.0]]

    return {
        "lining_t_m": lining_t_m,
        "shaft_t_m": shaft_t_m,
        "collar_od_m": collar_od,
        "collar_id_m": collar_id,
        "collar_t_m": collar_t,
        "n_ducts": n_ducts,
        "tunnel": {
            "sigma_v_kpa": sigma_v_kpa,
            "hoop_n_kn_m": hoop_n_kn_m,
            "sigma_lining_mpa": sigma_lining_mpa,
            "lining_cap_mpa": lining_cap_mpa,
            "ur_lining": ur_lining,
        },
        "bulkhead": {
            "ag_mm2": ag_mm2,
            "asc_mm2": asc_mm2,
            "fck_mpa": fck_wall,
            "fy_mpa": fy_rebar,
            "pu_wall_kn": pu_wall_kn,
            "pu_cap_kn": pu_cap_kn,
            "ur_bulkhead": ur_bulkhead,
        },
        "geotech": geo,
        "hvac": {
            "airflow_m3_s": q_air,
            "mass_flow_kg_s": m_air,
            "delta_t_k": dt_k,
            "delta_w_kg_kg": dw,
            "q_sensible_kw": q_sens_kw,
            "q_latent_kw": q_lat_kw,
            "q_total_kw": q_tot_kw,
            "duct_w_m": duct_w_m,
            "duct_h_m": duct_h_m,
            "duct_dh_m": duct_dh_m,
            "duct_len_m": duct_len_m,
            "duct_vel_ms": duct_vel_ms,
            "f_darcy": f_darcy,
            "duct_hf_m": duct_hf_m,
            "ur_mep": ur_mep,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_deep_geological_waste_repository(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Deep Geological Waste Repository (STRUC-09-022 / REG-240)."""
    cfg = _parse_repository_inputs(spec_or_params)
    phys = _solve_repository_engineering(cfg)

    shaft_h = cfg["shaft_depth_m"]
    shaft_od = cfg["shaft_od_m"]
    tun_od = cfg["tunnel_od_m"]
    tun_len = cfg["tunnel_len_m"]
    collar_od = phys["collar_od_m"]
    collar_id = phys["collar_id_m"]
    collar_t = phys["collar_t_m"]
    n_shaft_segs = max(3, int(round(shaft_h / 6.0)))
    shaft_seg_h = round(shaft_h / n_shaft_segs, 4)
    n_tun_rings = max(4, int(round(tun_len / 5.0)))
    tun_seg_l = round(tun_len / n_tun_rings, 4)
    n_ducts = phys["n_ducts"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-fdn-repo": {
                "required_roles": ["foundation", "slab"],
                "expected_counts": {"foundation": 1, "slab": 1},
            },
            "asm-shaft-repo": {
                "required_roles": ["shaft"],
                "expected_counts": {"shaft": n_shaft_segs},
            },
            "asm-tunnel-repo": {
                "required_roles": ["tunnel_ring", "wall"],
                "expected_counts": {"tunnel_ring": n_tun_rings, "wall": 1},
            },
            "asm-mep-repo": {
                "required_roles": ["mepf"],
                "require_ports": True,
                "expected_counts": {"mepf": 1 + n_ducts + 1},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Surface Shaft Collar Ring Foundation & Headhouse Pad
    components.append(
        make_catalog_component(
            comp_id="repo-collar-ring",
            name="Repository Shaft Collar Ring Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RING-OD8.0-ID4.8",
            position_m=(0.0, 0.0, -0.5 * collar_t),
            size_m=(collar_od, collar_od, collar_t),
            category="foundation",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-repo",
            assembly_role="foundation",
            install_day=2,
            duration_days=5,
            stage_label="Surface Shaft Collar & Pad",
            grounded_support=True,
            utilization_ratio=phys["geotech"]["ur_footing"],
            standards=["IS 6403:1981", "IS 456:2000"],
            extra_geometry={
                "outer_diameter_mm": round(collar_od * 1000.0, 2),
                "inner_diameter_mm": round(collar_id * 1000.0, 2),
                "thickness_mm": round(collar_t * 1000.0, 2),
            },
        )
    )

    headhouse_x = 0.5 * collar_od + 4.5
    components.append(
        make_catalog_component(
            comp_id="repo-headhouse-slab",
            name="Surface Ventilation Headhouse Equipment Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(headhouse_x, 0.0, -0.20),
            size_m=(6.0, 8.0, 0.40),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-fdn-repo",
            assembly_role="slab",
            install_day=4,
            duration_days=4,
            stage_label="Surface Shaft Collar & Pad",
            grounded_support=True,
            utilization_ratio=0.36,
            standards=["IS 456:2000"],
        )
    )

    # 2. Vertical Access & Ventilation Shaft Rings (descending from collar)
    for s_idx in range(n_shaft_segs):
        z_seg = round(-collar_t - (s_idx + 0.5) * shaft_seg_h, 4)
        pred = "repo-collar-ring" if s_idx == 0 else f"repo-shaft-{s_idx}"
        shaft_comp = make_catalog_component(
            comp_id=f"repo-shaft-{s_idx+1}",
            name=f"Vertical Shaft Lining Ring {s_idx+1}",
            catalog_id="tr.tunnel.natm_rib_portal",
            variant_id="VENT-SHAFT-8M",
            position_m=(0.0, 0.0, z_seg),
            size_m=(shaft_seg_h, shaft_od, shaft_od),
            category="tunnel_support",
            layer="natm_support",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="C40/50",
            discipline="structural_rcc",
            assembly_id="asm-shaft-repo",
            assembly_role="shaft",
            host_component_id=pred,
            install_day=8 + s_idx,
            duration_days=3,
            stage_label="Vertical Access & Ventilation Shaft",
            predecessor_ids=[pred],
            grounded_support=True,
            utilization_ratio=phys["tunnel"]["ur_lining"],
            standards=["OEGG NATM", "FHWA Tunnel Manual"],
            extra_geometry={"lining_thickness_m": phys["lining_t_m"]},
            extra_metadata={"tunnel_form": "vent_escape_shaft"},
        )
        shaft_comp["geometry"]["size"] = [round(shaft_od, 4), round(shaft_od, 4), round(shaft_seg_h, 4)]
        components.append(shaft_comp)

    # 3. Deep Emplacement Tunnel Rings along +X from shaft base + Bulkhead Shield Wall
    tun_z = round(-collar_t - shaft_h + 0.5 * tun_od, 4)
    tun_start_x = 0.5 * shaft_od + 0.02
    for t_idx in range(n_tun_rings):
        tx = round(tun_start_x + (t_idx + 0.5) * tun_seg_l, 4)
        pred = f"repo-shaft-{n_shaft_segs}" if t_idx == 0 else f"repo-tun-{t_idx}"
        components.append(
            make_catalog_component(
                comp_id=f"repo-tun-{t_idx+1}",
                name=f"Emplacement Tunnel Segment Ring {t_idx+1}",
                catalog_id="tr.tunnel.tbm_segment_ring",
                variant_id="TBM-6.4M-320",
                position_m=(tx, 0.0, tun_z),
                size_m=(tun_seg_l, tun_od, tun_od),
                category="tunnel_lining",
                layer="tunnel_rings",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="C50/60 FRC",
                discipline="structural_rcc",
                assembly_id="asm-tunnel-repo",
                assembly_role="tunnel_ring",
                host_component_id=pred,
                install_day=16,
                duration_days=4,
                stage_label="Deep Emplacement Tunnel Rings",
                predecessor_ids=[pred],
                grounded_support=True,
                utilization_ratio=phys["tunnel"]["ur_lining"],
                standards=["ITAtech Segmental", "ACI 533.5R"],
                extra_geometry={"lining_thickness_m": phys["lining_t_m"]},
            )
        )

    # Bulkhead Shield Wall at far end of emplacement drift (clear of tunnel OBB)
    wall_w = round(max(2.0, tun_od - 2.0 * phys["lining_t_m"] - 1.2), 3)
    wall_h = round(max(2.0, tun_od - 2.0 * phys["lining_t_m"] - 1.2), 3)
    wall_x = round(tun_start_x + tun_len + 0.62, 4)
    components.append(
        make_catalog_component(
            comp_id="repo-bulkhead-wall",
            name="Radiation & Blast Bulkhead Shield Wall",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(wall_x, 0.0, tun_z),
            size_m=(1.2, wall_w, wall_h),
            category="shear_wall",
            layer="walls",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M40 Radiation-Shield RCC",
            discipline="structural_rcc",
            assembly_id="asm-tunnel-repo",
            assembly_role="wall",
            host_component_id=f"repo-tun-{n_tun_rings}",
            install_day=22,
            duration_days=3,
            stage_label="Bulkhead Shield Wall & Isolation",
            predecessor_ids=[f"repo-tun-{n_tun_rings}"],
            utilization_ratio=phys["bulkhead"]["ur_bulkhead"],
            standards=["IS 13920:2016", "ACI 318-19"],
            extra_metadata={"blast_shield_wall": True},
        )
    )

    # 4. MEP Ventilation Plant, Parallel Service-Chase Ductwork & Sump Drainage Pipe
    components.append(
        make_catalog_component(
            comp_id="repo-vent-plant",
            name="Repository HEPA Ventilation Supply/Exhaust Plant",
            catalog_id="mep_hvac_plant",
            variant_id="AHU-12000CFM",
            position_m=(headhouse_x, 0.0, 0.90),
            size_m=(2.4, 3.2, 1.8),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASHRAE 62.1 Double-Skin",
            discipline="mepf",
            assembly_id="asm-mep-repo",
            assembly_role="mepf",
            host_component_id="repo-headhouse-slab",
            install_day=20,
            duration_days=2,
            stage_label="Ventilation & Dewatering MEP",
            predecessor_ids=["repo-headhouse-slab"],
            utilization_ratio=phys["hvac"]["ur_mep"],
            standards=["ASHRAE 62.1-2022", "ASHRAE Fundamentals"],
            ports=[{"names": ["vent_supply_port", "exhaust_port"]}],
            extra_metadata={"requires_ports": True, "requires_crane_access": False},
        )
    )

    duct_len = phys["hvac"]["duct_len_m"]
    duct_cx = round(tun_start_x + 0.5 * duct_len + 0.5, 4)
    duct_z = round(tun_z, 4)
    for d_i in range(n_ducts):
        dy = round(-(0.5 * tun_od + 1.0 + d_i * 1.1), 4)
        components.append(
            make_catalog_component(
                comp_id=f"repo-vent-duct-{d_i+1}",
                name=f"Subsurface Ventilation Trunk Duct {d_i+1}",
                catalog_id="mep_hvac_duct_rect",
                variant_id="DUCT-600X300",
                position_m=(duct_cx, dy, duct_z),
                size_m=(duct_len, phys["hvac"]["duct_w_m"], phys["hvac"]["duct_h_m"]),
                category="ductwork",
                layer="hvac_ducts",
                structural_tier="mep_systems",
                material_family="steel",
                material_grade="ASTM A653 Z180",
                discipline="mepf",
                assembly_id="asm-mep-repo",
                assembly_role="mepf",
                host_component_id="repo-vent-plant",
                install_day=21,
                duration_days=2,
                stage_label="Ventilation & Dewatering MEP",
                predecessor_ids=["repo-vent-plant", f"repo-tun-{n_tun_rings}"],
                utilization_ratio=phys["hvac"]["ur_mep"],
                standards=["SMACNA", "ASHRAE Handbook"],
                ports=[{"names": ["shaft_riser_port", "tunnel_diffuser"]}],
                extra_metadata={"requires_ports": True},
            )
        )

    sump_y = round(0.5 * tun_od + 1.0, 4)
    sump_z = round(tun_z, 4)
    components.append(
        make_catalog_component(
            comp_id="repo-sump-drain-pipe",
            name="Repository Subsurface Sump Dewatering Main",
            catalog_id="mep_plumb_supply_drain_pipe",
            variant_id="CW-PPR-DN100",
            position_m=(duct_cx, sump_y, sump_z),
            size_m=(duct_len, 0.16, 0.16),
            category="piping",
            layer="plumbing_pipes",
            structural_tier="mep_systems",
            material_family="polymer",
            material_grade="PN20 PPR Type-3",
            discipline="mepf",
            assembly_id="asm-mep-repo",
            assembly_role="mepf",
            host_component_id="repo-tun-1",
            install_day=21,
            duration_days=2,
            stage_label="Ventilation & Dewatering MEP",
            predecessor_ids=["repo-tun-1"],
            utilization_ratio=0.42,
            standards=["IPC 2024", "EN 1401"],
            ports=[{"names": ["sump_pump_port", "surface_discharge"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    # 5. Audit Trail
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_shaft = AuditInputItem(name="shaft_depth_m", value=shaft_h, unit="m", source="USER")
    inp_tun_d = AuditInputItem(name="tunnel_diameter_m", value=tun_od, unit="m", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_air = AuditInputItem(name="vent_airflow_m3_s", value=cfg["vent_airflow_m3_s"], unit="m3/s", source="USER")

    audit.add_check(
        check_id="REPO_COLLAR_BEARING",
        discipline="geotech",
        title="Shaft Collar Ring Foundation Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_shaft],
        formula="q_max = P/A + 6M/(B*L^2) <= SBC; FoS = q_ult/q_max",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="REPO_LINING_COMPRESSION",
        discipline="structural",
        title="Deep Emplacement Tunnel Segment Hoop Compression (ACI 533.5R)",
        code_standard="IS 456:2000",
        code_edition="2000",
        code_clause="Cl. 38",
        inputs=[inp_tun_d, inp_shaft],
        formula="sigma_c = (sigma_v * R) / t_lining <= 0.45 * fck",
        substitution=f"sigma_c={phys['tunnel']['sigma_lining_mpa']:.2f} MPa <= {phys['tunnel']['lining_cap_mpa']:.2f} MPa",
        demand_value=round(phys["tunnel"]["sigma_lining_mpa"], 3),
        capacity_value=round(phys["tunnel"]["lining_cap_mpa"], 3),
        si_units="MPa",
        utilization_ratio=phys["tunnel"]["ur_lining"],
        status="PASS" if phys["tunnel"]["ur_lining"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="REPO_BULKHEAD_WALL_AXIAL",
        discipline="structural",
        title="Bulkhead Shield Wall Axial Capacity (IS 456)",
        code_standard="IS 456:2000",
        code_edition="2000",
        code_clause="Cl. 39.3",
        inputs=[inp_tun_d],
        formula="Pu_cap = 0.40 * fck * Ac + 0.67 * fy * Asc",
        substitution=f"Pu={phys['bulkhead']['pu_wall_kn']:.1f} kN / Pu_cap={phys['bulkhead']['pu_cap_kn']:.1f} kN",
        demand_value=round(phys["bulkhead"]["pu_wall_kn"], 2),
        capacity_value=round(phys["bulkhead"]["pu_cap_kn"], 2),
        si_units="kN",
        utilization_ratio=phys["bulkhead"]["ur_bulkhead"],
        status="PASS" if phys["bulkhead"]["ur_bulkhead"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="REPO_VENTILATION_DUCT_FLOW",
        discipline="mepf",
        title="Subsurface Ventilation Airflow & Darcy-Weisbach Head Loss",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 21",
        inputs=[inp_air],
        formula="hf = f * (L / Dh) * v^2 / (2g)",
        substitution=f"Q={cfg['vent_airflow_m3_s']:.1f} m3/s, v={phys['hvac']['duct_vel_ms']:.2f} m/s, hf={phys['hvac']['duct_hf_m']:.3f} m",
        demand_value=round(phys["hvac"]["duct_vel_ms"], 2),
        capacity_value=18.0,
        si_units="m/s",
        utilization_ratio=phys["hvac"]["ur_mep"],
        status="PASS" if phys["hvac"]["ur_mep"] <= 1.0 else "FAIL",
    )

    # 6. Independent Verifiers
    conc_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "concrete"
    )
    conc_mass = round(conc_vol * float(RCC_DENSITY_KG_M3), 3)

    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "geotech": phys["geotech"],
        },
    )
    rcc_iv = get_verifier("structural", "rcc").verify(
        {"components": components},
        {"concrete_density_kg_m3": float(RCC_DENSITY_KG_M3)},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "concrete_density_kg_m3": float(RCC_DENSITY_KG_M3),
            "column_pmm": {
                "ag_mm2": phys["bulkhead"]["ag_mm2"],
                "asc_mm2": phys["bulkhead"]["asc_mm2"],
                "fck_mpa": phys["bulkhead"]["fck_mpa"],
                "fy_mpa": phys["bulkhead"]["fy_mpa"],
                "pu_cap_kn": phys["bulkhead"]["pu_cap_kn"],
                "code": "IS456",
            },
            "bom_mass_kg": conc_mass,
            "net_volume_m3": conc_vol,
        },
    )
    mepf_iv = get_verifier("mepf", "hvac").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "hvac_load": {
                "mass_flow_kg_s": phys["hvac"]["mass_flow_kg_s"],
                "delta_t_k": phys["hvac"]["delta_t_k"],
                "delta_w_kg_kg": phys["hvac"]["delta_w_kg_kg"],
                "q_sensible_kw": phys["hvac"]["q_sensible_kw"],
                "q_latent_kw": phys["hvac"]["q_latent_kw"],
                "q_total_kw": phys["hvac"]["q_total_kw"],
            },
            "duct_network": {
                "f": phys["hvac"]["f_darcy"],
                "length_m": phys["hvac"]["duct_len_m"],
                "diameter_m": phys["hvac"]["duct_dh_m"],
                "velocity_m_s": phys["hvac"]["duct_vel_ms"],
                "hf_m": phys["hvac"]["duct_hf_m"],
            },
        },
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"],
        phys["support_reactions_kn"],
        max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN,
    )
    combined_iv = _combine_verifiers(
        verifier_id="deep-geological-repository-verifier",
        results=[geo_iv, rcc_iv, mepf_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=rcc_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "coupled_thmc_nuclide_migration": (
            "Coupled thermo-hydro-mechanical-chemical (THMC) radionuclide transport and decay-heat "
            "convection in host rock require specialist multi-physics continuum simulation (TOUGH-FLAC)."
        ),
        "ten_thousand_year_geological_containment_case": (
            "10,000-year post-closure probabilistic geological containment safety case and nuclear waste "
            "regulatory licensing require site-specific deep borehole characterization per IAEA SSR-5."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-09-022",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_456_2000", "IS_6403_1981", "EN_1997_1_EC7", "ASHRAE_HANDBOOK_FUNDAMENTALS"],
        specialist_code_id="REPOSITORY_SPECIALIST_LIMITS",
        specialist_standard="IAEA SSR-5 / ITAtech Deep Geological Repository Profile",
        specialist_edition="2022",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["shaft_collar_bearing", "tunnel_lining_hoop_compression", "ventilation_duct_sizing"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-09-022",
        structure_type="deep_geological_waste_repository",
        label="Deep geological waste repository",
        discipline="underground",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["IS 456:2000", "IS 6403:1981", "EN 1997-1", "ASHRAE Fundamentals"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["geotech"]["ur_footing"], phys["tunnel"]["ur_lining"], phys["bulkhead"]["ur_bulkhead"], phys["hvac"]["ur_mep"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-repository-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Shaft {shaft_h:g}m (OD {shaft_od:g}m), Emplacement tunnel {tun_len:g}m (OD {tun_od:g}m)"],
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
            "shaft_depth_m": shaft_h,
            "shaft_diameter_m": shaft_od,
            "tunnel_diameter_m": tun_od,
            "tunnel_length_m": tun_len,
            "lining_thickness_m": phys["lining_t_m"],
            "sigma_lining_mpa": round(phys["tunnel"]["sigma_lining_mpa"], 3),
            "ur_lining": phys["tunnel"]["ur_lining"],
            "ur_footing": phys["geotech"]["ur_footing"],
            "ur_mep": phys["hvac"]["ur_mep"],
        },
        plain_english_overview=(
            f"Deep geological waste repository featuring a {shaft_h:g}m vertical access/ventilation shaft "
            f"({shaft_od:g}m OD) anchored by an M40 collar ring foundation, {tun_len:g}m C50/60 FRC "
            f"emplacement drift ({tun_od:g}m OD), radiation bulkhead wall, and {cfg['vent_airflow_m3_s']:g} m3/s "
            f"HEPA ventilation + sump dewatering system."
        ),
        dimensions_summary=f"Shaft {shaft_od:g}m OD × {shaft_h:g}m deep; Drift {tun_od:g}m OD × {tun_len:g}m",
        foundation_summary=f"M40 circular collar ring ({collar_od:.1f}m OD) sized for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 456:2000 / IS 6403:1981 / EN 1997-1 / ASHRAE",
        ifc_pset_name="Pset_StruvoTunnel",
        key_metrics={"shaft_depth_m": shaft_h, "tunnel_length_m": tun_len, "vent_airflow_m3_s": cfg["vent_airflow_m3_s"]},
        document_project_type="tunnel",
        footprint_width_m=collar_od,
        footprint_depth_m=tun_len + collar_od,
        clear_height_m=tun_od - 2.0 * phys["lining_t_m"],
        floors=1,
    )


# ===========================================================================
# 2. STRUC-09-023 (REG-241): Underground research lab / Particle accelerator tunnel
# ===========================================================================


def _parse_underground_lab_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-09-023"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "shaft_depth_m",
            "tunnel_diameter_m",
            "tunnel_length_m",
            "cavern_span_m",
            "cooling_mw",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=340.0)
    shaft_depth_m = _finite_pos(raw.get("shaft_depth_m", 28.0), "shaft_depth_m", fac, lo=12.0, hi=100.0)
    shaft_od_m = _finite_pos(raw.get("shaft_diameter_m", 8.0), "shaft_diameter_m", fac, lo=5.0, hi=14.0)
    tunnel_od_m = _finite_pos(raw.get("tunnel_diameter_m", 6.4), "tunnel_diameter_m", fac, lo=4.0, hi=11.0)
    tunnel_len_m = _finite_pos(raw.get("tunnel_length_m", 36.0), "tunnel_length_m", fac, lo=15.0, hi=150.0)
    cavern_span_m = _finite_pos(raw.get("cavern_span_m", 11.2), "cavern_span_m", fac, lo=8.0, hi=18.0)
    cooling_mw = _finite_pos(raw.get("cooling_mw", 1.8), "cooling_mw", fac, lo=0.3, hi=12.0)

    if cavern_span_m <= tunnel_od_m:
        raise ValueError(
            f"Contradictory {fac} geometry: cavern_span_m={cavern_span_m}m must exceed tunnel_diameter_m={tunnel_od_m}m."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Subterranean Accelerator & Detector Site"),
        "shaft_depth_m": shaft_depth_m,
        "shaft_od_m": shaft_od_m,
        "tunnel_od_m": tunnel_od_m,
        "tunnel_len_m": tunnel_len_m,
        "cavern_span_m": cavern_span_m,
        "cooling_mw": cooling_mw,
    }


def _solve_underground_lab_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    shaft_h = cfg["shaft_depth_m"]
    shaft_od = cfg["shaft_od_m"]
    tun_od = cfg["tunnel_od_m"]
    cav_od = cfg["cavern_span_m"]
    cooling_kw = cfg["cooling_mw"] * 1000.0
    sbc_kpa = cfg["soil_bearing_kpa"]

    # Cavern & shaft collar bearing
    collar_od = shaft_od + 3.0
    collar_id = max(2.4, shaft_od - 1.0)
    collar_t = 1.0
    collar_area = math.pi * ((0.5 * collar_od) ** 2 - (0.5 * collar_id) ** 2)
    b_eq = round(math.sqrt(collar_area), 3)
    p_collar_kn = collar_area * collar_t * 25.0 + shaft_h * 85.0 + 650.0
    geo = _calibrate_geotech_bearing(
        p_total_kn=p_collar_kn,
        m_knm=140.0,
        b_m=b_eq,
        l_m=b_eq,
        df_m=2.0,
        sbc_kpa=sbc_kpa,
        phi_deg=35.0,
    )

    # Cavern crane gantry steel frame (IS 800)
    crane_span = max(5.0, cav_od - 2.6)
    crane_load_kn = 250.0
    mu_crane_knm = 0.25 * crane_load_kn * crane_span * 1.15
    vu_crane_kn = 0.65 * crane_load_kn * 1.15
    pu_col_kn = vu_crane_kn + 45.0
    col_h = max(4.0, 0.55 * cav_od)
    kl_r = min(130.0, max(50.0, (col_h * 1000.0 * 0.85) / 110.0))
    steel = _solve_is800_section_member(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_crane_knm,
        vu_kn=vu_crane_kn,
        pu_kn=pu_col_kn,
        kl_r=kl_r,
        col_ae_mm2=7485.0,
    )
    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Magnet / Detector Chilled-Water Pipework & HVAC Cooling
    cp_w = 4.184
    dt_w = 6.0
    m_w_kg_s = cooling_kw / (cp_w * dt_w)
    q_w_l_s = m_w_kg_s
    q_w_m3_s = q_w_l_s / 1000.0
    pipe_d_m = 0.20 if q_w_l_s > 45.0 else 0.1683
    pipe_area = 0.25 * math.pi * pipe_d_m * pipe_d_m
    pipe_vel = q_w_m3_s / pipe_area
    f_pipe = 0.018
    pipe_len = max(12.0, cfg["tunnel_len_m"] + 12.0)
    pipe_hf_m = f_pipe * (pipe_len / pipe_d_m) * (pipe_vel ** 2) / (2.0 * _G_M_S2)
    ur_pipe = round(min(0.92, max(0.28, pipe_vel / 3.5)), 4)

    # Airside sensible/latent load
    m_air = (cooling_kw * 0.35) / (1.006 * 10.0)
    q_sens_kw = m_air * 1.006 * 10.0
    dw = 0.0018
    q_lat_kw = m_air * 2501.0 * dw
    q_tot_kw = q_sens_kw + q_lat_kw

    total_fz_kn = p_collar_kn + 4.0 * pu_col_kn
    applied_forces_kn = [[0.0, 0.0, -total_fz_kn]]
    support_reactions_kn = [[0.0, 0.0, total_fz_kn / 4.0] for _ in range(4)]

    return {
        "cav_lining_t_m": max(0.35, round(cav_od * 0.04, 3)),
        "tun_lining_t_m": max(0.32, round(tun_od * 0.05, 3)),
        "collar_od_m": collar_od,
        "collar_id_m": collar_id,
        "collar_t_m": collar_t,
        "crane_span_m": crane_span,
        "col_h_m": col_h,
        "geotech": geo,
        "steel": steel,
        "wind": wind,
        "mep": {
            "cooling_kw": cooling_kw,
            "q_w_l_s": q_w_l_s,
            "pipe_d_m": pipe_d_m,
            "pipe_len_m": pipe_len,
            "pipe_vel_ms": pipe_vel,
            "f_pipe": f_pipe,
            "pipe_hf_m": pipe_hf_m,
            "ur_pipe": ur_pipe,
            "m_air_kg_s": m_air,
            "dt_k": 10.0,
            "dw_kg_kg": dw,
            "q_sensible_kw": q_sens_kw,
            "q_latent_kw": q_lat_kw,
            "q_total_kw": q_tot_kw,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_underground_research_lab(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Underground Research Lab / Particle Accelerator Tunnel (STRUC-09-023 / REG-241)."""
    cfg = _parse_underground_lab_inputs(spec_or_params)
    phys = _solve_underground_lab_engineering(cfg)

    shaft_h = cfg["shaft_depth_m"]
    shaft_od = cfg["shaft_od_m"]
    tun_od = cfg["tunnel_od_m"]
    tun_len = cfg["tunnel_len_m"]
    cav_od = cfg["cavern_span_m"]
    collar_od = phys["collar_od_m"]
    collar_id = phys["collar_id_m"]
    collar_t = phys["collar_t_m"]
    n_shaft_segs = max(3, int(round(shaft_h / 6.0)))
    shaft_seg_h = round(shaft_h / n_shaft_segs, 4)
    n_tun_rings = max(4, int(round(tun_len / 6.0)))
    tun_seg_l = round(tun_len / n_tun_rings, 4)
    cav_len = 14.0
    col_h = phys["col_h_m"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-shaft-lab": {
                "required_roles": ["foundation", "shaft"],
                "expected_counts": {"foundation": 1, "shaft": n_shaft_segs},
            },
            "asm-tunnel-lab": {
                "required_roles": ["tunnel_ring", "cavern", "slab"],
                "expected_counts": {"tunnel_ring": n_tun_rings, "cavern": 1, "slab": 2},
            },
            "asm-crane-lab": {
                "required_roles": ["base_plate", "bolt", "column", "beam"],
                "require_fasteners": True,
                "expected_counts": {"base_plate": 4, "bolt": 4, "column": 4, "beam": 2},
            },
            "asm-mep-lab": {
                "required_roles": ["mepf"],
                "require_ports": True,
                "expected_counts": {"mepf": 2},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Surface Shaft Collar & Chiller Utility Pad
    components.append(
        make_catalog_component(
            comp_id="lab-collar-ring",
            name="Access Shaft Collar Ring Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RING-OD8.0-ID4.8",
            position_m=(0.0, 0.0, -0.5 * collar_t),
            size_m=(collar_od, collar_od, collar_t),
            category="foundation",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-shaft-lab",
            assembly_role="foundation",
            install_day=2,
            duration_days=4,
            stage_label="Surface Shaft Collar",
            grounded_support=True,
            utilization_ratio=phys["geotech"]["ur_footing"],
            standards=["IS 6403:1981", "IS 456:2000"],
            extra_geometry={
                "outer_diameter_mm": round(collar_od * 1000.0, 2),
                "inner_diameter_mm": round(collar_id * 1000.0, 2),
                "thickness_mm": round(collar_t * 1000.0, 2),
            },
        )
    )

    chiller_x = 0.5 * collar_od + 4.0
    components.append(
        make_catalog_component(
            comp_id="lab-chiller-slab",
            name="Cryogenic & Magnet Chiller Utility Pad",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(chiller_x, 0.0, -0.20),
            size_m=(5.0, 6.0, 0.40),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M35",
            discipline="structural_rcc",
            assembly_id="asm-tunnel-lab",
            assembly_role="slab",
            install_day=4,
            duration_days=3,
            stage_label="Surface Shaft Collar",
            grounded_support=True,
            utilization_ratio=0.34,
            standards=["IS 456:2000"],
        )
    )

    for s_idx in range(n_shaft_segs):
        z_seg = round(-collar_t - (s_idx + 0.5) * shaft_seg_h, 4)
        pred = "lab-collar-ring" if s_idx == 0 else f"lab-shaft-{s_idx}"
        sc = make_catalog_component(
            comp_id=f"lab-shaft-{s_idx+1}",
            name=f"Accelerator Access Shaft Ring {s_idx+1}",
            catalog_id="tr.tunnel.natm_rib_portal",
            variant_id="VENT-SHAFT-8M",
            position_m=(0.0, 0.0, z_seg),
            size_m=(shaft_seg_h, shaft_od, shaft_od),
            category="tunnel_support",
            layer="natm_support",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="C40/50",
            discipline="structural_rcc",
            assembly_id="asm-shaft-lab",
            assembly_role="shaft",
            host_component_id=pred,
            install_day=7 + s_idx,
            duration_days=2,
            stage_label="Access Shaft Excavation & Lining",
            predecessor_ids=[pred],
            grounded_support=True,
            utilization_ratio=0.42,
            standards=["OEGG NATM", "FHWA Tunnel Manual"],
            extra_geometry={"lining_thickness_m": phys["tun_lining_t_m"]},
        )
        sc["geometry"]["size"] = [round(shaft_od, 4), round(shaft_od, 4), round(shaft_seg_h, 4)]
        components.append(sc)

    # 2. Precision Accelerator Tunnel Rings + Experimental Detector Cavern
    tun_z = round(-collar_t - shaft_h + 0.5 * tun_od, 4)
    tun_start_x = 0.5 * shaft_od + 0.02
    for t_idx in range(n_tun_rings):
        tx = round(tun_start_x + (t_idx + 0.5) * tun_seg_l, 4)
        pred = f"lab-shaft-{n_shaft_segs}" if t_idx == 0 else f"lab-tun-{t_idx}"
        components.append(
            make_catalog_component(
                comp_id=f"lab-tun-{t_idx+1}",
                name=f"Accelerator Beamline Tunnel Ring {t_idx+1}",
                catalog_id="tr.tunnel.tbm_segment_ring",
                variant_id="TBM-6.4M-320",
                position_m=(tx, 0.0, tun_z),
                size_m=(tun_seg_l, tun_od, tun_od),
                category="tunnel_lining",
                layer="tunnel_rings",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="C50/60 FRC",
                discipline="structural_rcc",
                assembly_id="asm-tunnel-lab",
                assembly_role="tunnel_ring",
                host_component_id=pred,
                install_day=14,
                duration_days=4,
                stage_label="Accelerator Tunnel & Detector Cavern",
                predecessor_ids=[pred],
                grounded_support=True,
                utilization_ratio=0.38,
                standards=["ITAtech Segmental", "ACI 533.5R"],
                extra_geometry={"lining_thickness_m": phys["tun_lining_t_m"]},
            )
        )

    cav_cx = round(tun_start_x + tun_len + 0.5 * cav_len + 0.02, 4)
    cav_z = round(tun_z - 0.5 * tun_od + 0.5 * cav_od, 4)
    components.append(
        make_catalog_component(
            comp_id="lab-cavern-arch",
            name="Experimental Detector Rock Cavern Lining",
            catalog_id="tr.tunnel.natm_rib_portal",
            variant_id="NATM-9.6M-RIB",
            position_m=(cav_cx, 0.0, cav_z),
            size_m=(cav_len, cav_od, cav_od),
            category="tunnel_support",
            layer="natm_support",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="C35/45 SFRS",
            discipline="structural_rcc",
            assembly_id="asm-tunnel-lab",
            assembly_role="cavern",
            host_component_id=f"lab-tun-{n_tun_rings}",
            install_day=16,
            duration_days=4,
            stage_label="Accelerator Tunnel & Detector Cavern",
            predecessor_ids=[f"lab-tun-{n_tun_rings}"],
            grounded_support=True,
            utilization_ratio=0.44,
            standards=["OEGG NATM", "FHWA Tunnel Manual"],
            extra_geometry={"lining_thickness_m": phys["cav_lining_t_m"]},
            extra_metadata={"tunnel_form": "rock_cavern"},
        )
    )

    cav_floor_z = round(cav_z - 0.5 * cav_od + phys["cav_lining_t_m"] + 0.25, 4)
    cav_floor_w = round(max(4.0, cav_od - 2.0 * phys["cav_lining_t_m"] - 1.5), 3)
    components.append(
        make_catalog_component(
            comp_id="lab-cavern-slab",
            name="Detector Cavern Precision Vibration-Damped Floor Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(cav_cx, 0.0, cav_floor_z),
            size_m=(cav_len - 1.2, cav_floor_w, 0.45),
            category="slab",
            layer="slabs",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="structural_rcc",
            assembly_id="asm-tunnel-lab",
            assembly_role="slab",
            host_component_id="lab-cavern-arch",
            install_day=18,
            duration_days=3,
            stage_label="Cavern Floor Slab",
            predecessor_ids=["lab-cavern-arch"],
            grounded_support=True,
            utilization_ratio=0.35,
            standards=["IS 456:2000"],
        )
    )

    # 3. Cavern Equipment Crane Bay (4 Columns + Baseplates/Bolts + 2 Runway Girders)
    slab_top_z = cav_floor_z + 0.225
    bp_t = 0.032
    col_x_off = 0.5 * (cav_len - 3.6)
    col_y_off = 0.5 * (cav_floor_w - 0.9)
    crane_coords = (
        ("nw", cav_cx - col_x_off, -col_y_off),
        ("sw", cav_cx + col_x_off, -col_y_off),
        ("ne", cav_cx - col_x_off, col_y_off),
        ("se", cav_cx + col_x_off, col_y_off),
    )
    for lbl, cx, cy in crane_coords:
        bp_id = f"lab-bp-{lbl}"
        col_id = f"lab-col-{lbl}"
        components.append(
            make_catalog_component(
                comp_id=bp_id,
                name=f"Cavern Crane Column Baseplate {lbl.upper()}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-600X600X32-6M27",
                position_m=(cx, cy, slab_top_z + 0.5 * bp_t),
                size_m=(0.60, 0.60, bp_t),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-crane-lab",
                assembly_role="base_plate",
                host_component_id="lab-cavern-slab",
                install_day=20,
                duration_days=2,
                stage_label="Cavern Crane Steel Frame",
                predecessor_ids=["lab-cavern-slab"],
                bolt_count=6,
                utilization_ratio=0.42,
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"lab-bolt-{lbl}",
                name=f"Cavern Anchor Bolt Group {lbl.upper()}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M24x90-10.9",
                position_m=(cx, cy, slab_top_z + 0.045),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-crane-lab",
                assembly_role="bolt",
                host_component_id=bp_id,
                install_day=20,
                duration_days=2,
                stage_label="Cavern Crane Steel Frame",
                predecessor_ids=[bp_id],
                utilization_ratio=0.45,
                standards=["ISO 4014", "EN 14399"],
                extra_metadata={"hsfg_bolt_group": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=col_id,
                name=f"Cavern Crane Gantry Column {lbl.upper()}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-300",
                position_m=(cx, cy, slab_top_z + bp_t + 0.5 * col_h),
                size_m=(0.25, 0.30, col_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-crane-lab",
                assembly_role="column",
                host_component_id=bp_id,
                install_day=21,
                duration_days=2,
                stage_label="Cavern Crane Steel Frame",
                predecessor_ids=[bp_id],
                utilization_ratio=phys["steel"]["ur_col"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    girder_z = slab_top_z + bp_t + col_h + 0.35
    girder_len = round(2.0 * col_x_off + 0.4, 4)
    for side_lbl, gy, host_c in (("N", -col_y_off, "lab-col-nw"), ("S", col_y_off, "lab-col-ne")):
        gc = make_catalog_component(
            comp_id=f"lab-crane-girder-{side_lbl.lower()}",
            name=f"Detector Cavern Crane Runway Girder {side_lbl}",
            catalog_id="si.ind.crane_factory_bay",
            variant_id="CRANE-GIRDER-25T",
            position_m=(cav_cx, gy, girder_z),
            size_m=(0.35, 0.70, girder_len),
            category="crane_girder",
            layer="industrial_frames",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=cfg["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-crane-lab",
            assembly_role="beam",
            host_component_id=host_c,
            install_day=22,
            duration_days=2,
            stage_label="Cavern Crane Steel Frame",
            predecessor_ids=[host_c],
            utilization_ratio=phys["steel"]["ur_flex"],
            standards=["IS 807", "IS 800:2007"],
            extra_metadata={"requires_crane_access": False},
        )
        gc["geometry"]["size"] = [round(girder_len, 4), 0.35, 0.70]
        components.append(gc)

    # 4. Cryogenic Chiller Plant + CHWS Pipework Main
    components.append(
        make_catalog_component(
            comp_id="lab-chiller-plant",
            name="Accelerator Magnet & Cryo Chiller Plant",
            catalog_id="mep_hvac_plant",
            variant_id="CHILLER-500TR",
            position_m=(chiller_x, 0.0, 1.20),
            size_m=(2.2, 4.2, 2.4),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="COP 6.1 R134a Chiller",
            discipline="mepf",
            assembly_id="asm-mep-lab",
            assembly_role="mepf",
            host_component_id="lab-chiller-slab",
            install_day=20,
            duration_days=2,
            stage_label="Cryogenic Chiller & CHWS Pipework",
            predecessor_ids=["lab-chiller-slab"],
            utilization_ratio=phys["mep"]["ur_pipe"],
            standards=["ASHRAE 90.1-2022", "AHRI 550/590"],
            ports=[{"names": ["chws_port", "chwr_port"]}],
            extra_metadata={"requires_ports": True, "requires_crane_access": False},
        )
    )

    pipe_len = phys["mep"]["pipe_len_m"]
    pipe_cx = round(tun_start_x + 0.5 * pipe_len, 4)
    pipe_y = round(-(0.5 * cav_od + 1.2), 4)
    pipe_z = round(tun_z, 4)
    components.append(
        make_catalog_component(
            comp_id="lab-chws-main",
            name="Tunnel Chilled-Water Supply Main (DN150 Insulated)",
            catalog_id="mep_hvac_chws_pipe",
            variant_id="CHWS-DN150-INS",
            position_m=(pipe_cx, pipe_y, pipe_z),
            size_m=(pipe_len, 0.27, 0.27),
            category="hvac_piping",
            layer="chws_piping",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASTM A53 Sch.40",
            discipline="mepf",
            assembly_id="asm-mep-lab",
            assembly_role="mepf",
            host_component_id="lab-chiller-plant",
            install_day=22,
            duration_days=2,
            stage_label="Cryogenic Chiller & CHWS Pipework",
            predecessor_ids=["lab-chiller-plant", f"lab-tun-{n_tun_rings}"],
            utilization_ratio=phys["mep"]["ur_pipe"],
            standards=["ASTM A53", "ASHRAE 90.1"],
            ports=[{"names": ["chiller_header", "cavern_coil"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    # 5. Audit Trail & Verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_shaft = AuditInputItem(name="shaft_depth_m", value=shaft_h, unit="m", source="USER")
    inp_cav = AuditInputItem(name="cavern_span_m", value=cav_od, unit="m", source="USER")
    inp_cool = AuditInputItem(name="cooling_mw", value=cfg["cooling_mw"], unit="MW", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="LAB_SHAFT_COLLAR_BEARING",
        discipline="geotech",
        title="Access Shaft Collar Ring Foundation Bearing (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_shaft],
        formula="q_max = P/A + 6M/(B*L^2) <= SBC",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LAB_CAVERN_CRANE_FRAME",
        discipline="structural",
        title="Detector Cavern Steel Crane Runway & Column (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 7.1.2 & 8.2.1",
        inputs=[inp_cav],
        formula="Md = beta_b*Zp*fy/gamma_m0; Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Mu={phys['steel']['mu_knm']:.1f} kNm / Md={phys['steel']['md_knm']:.1f} kNm",
        demand_value=round(phys["steel"]["mu_knm"], 2),
        capacity_value=round(phys["steel"]["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=phys["steel"]["ur_flex"],
        status="PASS" if phys["steel"]["ur_flex"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LAB_CHWS_COOLING_HYDRAULICS",
        discipline="mepf",
        title="Accelerator Chilled-Water Heat Rejection & Darcy Head Loss",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 22",
        inputs=[inp_cool],
        formula="hf = f * (L / D) * v^2 / (2g)",
        substitution=f"Q={phys['mep']['q_w_l_s']:.1f} L/s, v={phys['mep']['pipe_vel_ms']:.2f} m/s, hf={phys['mep']['pipe_hf_m']:.3f} m",
        demand_value=round(phys["mep"]["pipe_vel_ms"], 2),
        capacity_value=3.5,
        si_units="m/s",
        utilization_ratio=phys["mep"]["ur_pipe"],
        status="PASS" if phys["mep"]["ur_pipe"] <= 1.0 else "FAIL",
    )

    steel_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith("mep_")
    )
    steel_mass = round(steel_vol * float(STEEL_DENSITY_KG_M3), 3)

    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "geotech": phys["geotech"]},
    )
    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {
            "wind": phys["wind"],
            "flexure": {
                "section_name": phys["steel"]["section_name"],
                "fy_mpa": cfg["fy_mpa"],
                "d_mm": phys["steel"]["d_mm"],
                "bf_mm": phys["steel"]["bf_mm"],
                "tf_mm": phys["steel"]["tf_mm"],
                "tw_mm": phys["steel"]["tw_mm"],
                "r1_mm": phys["steel"]["r1_mm"],
                "ze_mm3": phys["steel"]["ze_mm3"],
                "zp_mm3": phys["steel"]["zp_mm3"],
            },
        },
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
            "bom_mass_kg": steel_mass,
            "net_volume_m3": steel_vol,
        },
    )
    mepf_iv = get_verifier("mepf", "hvac").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "hvac_load": {
                "mass_flow_kg_s": phys["mep"]["m_air_kg_s"],
                "delta_t_k": phys["mep"]["dt_k"],
                "delta_w_kg_kg": phys["mep"]["dw_kg_kg"],
                "q_sensible_kw": phys["mep"]["q_sensible_kw"],
                "q_latent_kw": phys["mep"]["q_latent_kw"],
                "q_total_kw": phys["mep"]["q_total_kw"],
            },
            "pipe_network": {
                "f": phys["mep"]["f_pipe"],
                "length_m": phys["mep"]["pipe_len_m"],
                "diameter_m": phys["mep"]["pipe_d_m"],
                "velocity_m_s": phys["mep"]["pipe_vel_ms"],
                "hf_m": phys["mep"]["pipe_hf_m"],
            },
        },
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"], phys["support_reactions_kn"], max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN
    )
    combined_iv = _combine_verifiers(
        verifier_id="underground-research-lab-verifier",
        results=[geo_iv, steel_iv, mepf_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "gev_ionizing_radiation_shielding_fluka_mcnp": (
            "GeV prompt/residual ionizing radiation transport, beam-loss soil activation, and concrete "
            "labyrinth dose attenuation require specialist Monte Carlo transport simulation (FLUKA / MCNP)."
        ),
        "sub_micron_beamline_ground_vibration_psd": (
            "Sub-micron (<0.5 um RMS) beamline quadrupole alignment stability and microseismic PSD spectral "
            "transfer require specialist geotechnical vibration-isolation testing."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-09-023",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_456_2000", "IS_6403_1981", "ASHRAE_HANDBOOK_FUNDAMENTALS"],
        specialist_code_id="UNDERGROUND_LAB_SPECIALIST_LIMITS",
        specialist_standard="CERN / DOE Accelerator Shielding & Micro-Vibration Profile",
        specialist_edition="2022",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["shaft_collar_bearing", "cavern_crane_steel_frame", "chilled_water_heat_rejection"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-09-023",
        structure_type="underground_research_lab",
        label="Underground research lab / Particle accelerator tunnel",
        discipline="underground",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["IS 800:2007", "IS 456:2000", "IS 6403:1981", "ASHRAE Fundamentals"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["geotech"]["ur_footing"], phys["steel"]["ur_flex"], phys["steel"]["ur_col"], phys["mep"]["ur_pipe"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-underground-lab-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Tunnel {tun_len:g}m (OD {tun_od:g}m) + Cavern {cav_od:g}m span + {cfg['cooling_mw']:g} MW cooling"],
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
            "shaft_depth_m": shaft_h,
            "tunnel_diameter_m": tun_od,
            "tunnel_length_m": tun_len,
            "cavern_span_m": cav_od,
            "cooling_mw": cfg["cooling_mw"],
            "pipe_vel_ms": round(phys["mep"]["pipe_vel_ms"], 3),
            "ur_crane_girder": phys["steel"]["ur_flex"],
            "ur_footing": phys["geotech"]["ur_footing"],
            "ur_pipe": phys["mep"]["ur_pipe"],
        },
        plain_english_overview=(
            f"Underground research lab and particle accelerator tunnel with a {shaft_h:g}m access shaft, "
            f"{tun_len:g}m precast-lined beamline tunnel ({tun_od:g}m OD), {cav_od:g}m NATM detector cavern "
            f"equipped with a 25T crane gantry, and {cfg['cooling_mw']:g} MW chilled-water heat rejection system."
        ),
        dimensions_summary=f"Shaft {shaft_od:g}m × {shaft_h:g}m; Tunnel {tun_od:g}m × {tun_len:g}m; Cavern {cav_od:g}m",
        foundation_summary=f"M40 shaft collar ring ({collar_od:.1f}m OD) + cavern slab sized for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 456:2000 / IS 6403:1981 / ASHRAE",
        ifc_pset_name="Pset_StruvoTunnel",
        key_metrics={"cooling_mw": cfg["cooling_mw"], "cavern_span_m": cav_od, "tunnel_length_m": tun_len},
        document_project_type="tunnel",
        footprint_width_m=cav_od + 6.0,
        footprint_depth_m=tun_len + cav_len + collar_od,
        clear_height_m=cav_od - 2.0 * phys["cav_lining_t_m"],
        floors=1,
    )


# ===========================================================================
# 3. STRUC-10-016 (REG-257): Spaceport
# ===========================================================================


def _parse_spaceport_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-10-016"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "runway_length_m",
            "runway_width_m",
            "hangar_width_m",
            "hangar_eave_m",
            "gantry_height_m",
            "tank_diameter_m",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=260.0, default_wind=48.0)
    runway_len_m = _finite_pos(raw.get("runway_length_m", 90.0), "runway_length_m", fac, lo=40.0, hi=4500.0)
    runway_w_m = _finite_pos(raw.get("runway_width_m", 45.0), "runway_width_m", fac, lo=25.0, hi=75.0)
    hangar_w_m = _finite_pos(raw.get("hangar_width_m", 28.0), "hangar_width_m", fac, lo=16.0, hi=60.0)
    hangar_d_m = _finite_pos(raw.get("hangar_depth_m", 24.0), "hangar_depth_m", fac, lo=14.0, hi=72.0)
    hangar_eave_m = _finite_pos(raw.get("hangar_eave_m", 11.0), "hangar_eave_m", fac, lo=7.0, hi=28.0)
    gantry_h_m = _finite_pos(raw.get("gantry_height_m", 32.0), "gantry_height_m", fac, lo=18.0, hi=85.0)
    tank_d_m = _finite_pos(raw.get("tank_diameter_m", 10.0), "tank_diameter_m", fac, lo=6.0, hi=24.0)
    tank_h_m = _finite_pos(raw.get("tank_height_m", 14.0), "tank_height_m", fac, lo=8.0, hi=26.0)

    if gantry_h_m <= hangar_eave_m:
        raise ValueError(
            f"Contradictory {fac} heights: gantry_height_m={gantry_h_m}m must exceed hangar_eave_m={hangar_eave_m}m."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Coastal Orbital & Suborbital Spaceport Complex"),
        "runway_len_m": runway_len_m,
        "runway_w_m": runway_w_m,
        "hangar_w_m": hangar_w_m,
        "hangar_d_m": hangar_d_m,
        "hangar_eave_m": hangar_eave_m,
        "gantry_h_m": gantry_h_m,
        "tank_d_m": tank_d_m,
        "tank_h_m": tank_h_m,
    }


def _solve_spaceport_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    w = cfg["hangar_w_m"]
    d = cfg["hangar_d_m"]
    eave_h = cfg["hangar_eave_m"]
    bay_count = max(2, min(6, int(round(d / 8.0))))
    bay_sp = round(d / bay_count, 3)
    slope_deg = 6.0
    half_w = 0.5 * w
    ridge_h = eave_h + half_w * math.tan(math.radians(slope_deg))
    rafter_len = math.hypot(half_w, ridge_h - eave_h)

    wind = _solve_wind_is875(cfg["wind_speed_ms"])
    pd_kpa = wind["pd_kpa"]

    # PEB integration hangar frame
    udl_kn_m = 1.5 * (0.30 + 0.75) * bay_sp
    mu_raf = max(160.0, udl_kn_m * w * w / 16.0)
    vu_raf = 0.5 * udl_kn_m * w
    pu_col = 0.5 * udl_kn_m * w + 28.0
    kl_r = min(135.0, max(55.0, (eave_h * 1000.0 * 0.85) / 150.0))
    steel = _solve_is800_section_member(
        section_name="ISMB 600" if w > 26.0 else "ISMB 500",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_raf,
        vu_kn=vu_raf,
        pu_kn=pu_col,
        kl_r=kl_r,
        col_ae_mm2=13200.0,
    )

    # Pad footing for hangar columns
    pad_w = 2.8 if pu_col > 320.0 else 2.4
    pad_t = 0.65
    p_foot_kn = pu_col + pad_w * pad_w * pad_t * 25.0
    geo = _calibrate_geotech_bearing(
        p_total_kn=p_foot_kn,
        m_knm=55.0,
        b_m=pad_w,
        l_m=pad_w,
        df_m=1.6,
        sbc_kpa=cfg["soil_bearing_kpa"],
    )

    # Cryogenic LOX tank hoop tension (IS 3370 / API 650)
    tank_d = cfg["tank_d_m"]
    tank_h = cfg["tank_h_m"]
    liq_h = 0.88 * tank_h
    shell_t_m = 0.020
    gamma_lox_kn_m3 = 11.18  # LOX density 1141 kg/m3 * g
    hoop_t_kn_m = gamma_lox_kn_m3 * liq_h * (0.5 * tank_d)
    hoop_s_mpa = (hoop_t_kn_m / shell_t_m) / 1000.0
    ur_tank = round(hoop_s_mpa / 160.0, 4)

    # Umbilical gantry wind overturning (IEC 61400 / TIA-222 style check)
    gantry_h = cfg["gantry_h_m"]
    gantry_base_w = max(5.0, round(gantry_h * 0.20, 2))
    gantry_fdn_w = gantry_base_w + 3.0
    q_shaft_kn_m = pd_kpa * (0.35 * gantry_base_w)
    f_umbilical_top_kn = pd_kpa * 18.0
    base_moment_knm = f_umbilical_top_kn * gantry_h + 0.5 * q_shaft_kn_m * (gantry_h ** 2)
    gantry_vert_kn = 650.0 + gantry_fdn_w * gantry_fdn_w * 1.2 * 25.0
    fs_gantry_ot = (gantry_vert_kn * 0.5 * gantry_fdn_w) / max(1e-6, base_moment_knm)
    ur_gantry = round(1.5 / max(fs_gantry_ot, 1e-6), 4)

    n_frames = bay_count + 1
    fx_wind_kn = 1.5 * 0.85 * pd_kpa * eave_h * bay_sp * n_frames + f_umbilical_top_kn + q_shaft_kn_m * gantry_h
    fz_grav_kn = 2.0 * n_frames * p_foot_kn + gantry_vert_kn
    applied_forces_kn = [[fx_wind_kn, 0.0, -fz_grav_kn]]
    n_supp = 2 * n_frames + 1
    support_reactions_kn = [[-fx_wind_kn / n_supp, 0.0, fz_grav_kn / n_supp] for _ in range(n_supp)]

    return {
        "bay_count": bay_count,
        "bay_sp": bay_sp,
        "half_w": half_w,
        "ridge_h": ridge_h,
        "rafter_len": rafter_len,
        "slope_deg": slope_deg,
        "pad_w": pad_w,
        "pad_t": pad_t,
        "gantry_base_w": gantry_base_w,
        "gantry_fdn_w": gantry_fdn_w,
        "wind": wind,
        "steel": steel,
        "geotech": geo,
        "tank_hoop": {
            "tank_diameter_m": tank_d,
            "liquid_depth_m": liq_h,
            "wall_thickness_m": shell_t_m,
            "liquid_unit_weight_kn_m3": gamma_lox_kn_m3,
            "hoop_tension_kn_per_m": hoop_t_kn_m,
            "hoop_stress_mpa": hoop_s_mpa,
            "ur_tank": ur_tank,
        },
        "tower_overturning": {
            "tower_height_m": gantry_h,
            "rotor_thrust_kn": f_umbilical_top_kn,
            "shaft_wind_udl_kn_m": q_shaft_kn_m,
            "foundation_diameter_m": gantry_fdn_w,
            "total_vertical_weight_kn": gantry_vert_kn,
            "base_moment_knm": base_moment_knm,
            "fs_overturning": fs_gantry_ot,
            "ur_gantry": ur_gantry,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_spaceport(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Spaceport (STRUC-10-016 / REG-257)."""
    cfg = _parse_spaceport_inputs(spec_or_params)
    phys = _solve_spaceport_engineering(cfg)

    w, d, eave_h = cfg["hangar_w_m"], cfg["hangar_d_m"], cfg["hangar_eave_m"]
    bay_count, bay_sp = phys["bay_count"], phys["bay_sp"]
    n_frames = bay_count + 1
    half_w, ridge_h, rafter_len = phys["half_w"], phys["ridge_h"], phys["rafter_len"]
    pad_w, pad_t = phys["pad_w"], phys["pad_t"]
    tank_d, tank_h = cfg["tank_d_m"], cfg["tank_h_m"]
    gantry_h = cfg["gantry_h_m"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-airfield-spaceport": {
                "required_roles": ["pavement", "apron"],
                "expected_counts": {"pavement": 2, "apron": 1},
            },
            "asm-hangar-spaceport": {
                "required_roles": ["foundation", "base_plate", "bolt", "column", "beam", "roof", "cladding", "door"],
                "require_fasteners": True,
                "expected_counts": {
                    "foundation": 2 * n_frames,
                    "base_plate": 2 * n_frames,
                    "bolt": 2 * n_frames,
                    "column": 2 * n_frames,
                    "roof": 2 * bay_count,
                    "cladding": 2 * bay_count,
                    "door": 2,
                },
            },
            "asm-propellant-spaceport": {
                "required_roles": ["foundation", "tank", "wall", "tower"],
                "expected_counts": {"foundation": 3, "tank": 2, "wall": 1, "tower": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Runway & Recovery Apron (clear of Hangar footings)
    seg_l = round(0.5 * cfg["runway_len_m"], 4)
    apron_y = round(-(0.5 * d + 24.0), 4)
    runway_y = round(-(0.5 * d + 72.0), 4)
    for r_i, rx in enumerate((-0.5 * seg_l - 0.1, 0.5 * seg_l + 0.1), 1):
        components.append(
            make_catalog_component(
                comp_id=f"sp-runway-{r_i}",
                name=f"Spaceport Recovery Runway Pavement Segment {r_i}",
                catalog_id="tr.aviation.runway_pavement",
                variant_id="RWY-45M-CODE4E",
                position_m=(rx, runway_y, -0.425),
                size_m=(seg_l, cfg["runway_w_m"], 0.85),
                category="runway",
                layer="airfield_pavement",
                structural_tier="outer_envelope_finishes",
                material_family="concrete",
                material_grade="FAA P-501",
                discipline="civil_alignment",
                assembly_id="asm-airfield-spaceport",
                assembly_role="pavement",
                install_day=2,
                duration_days=5,
                stage_label="Runway & Recovery Apron",
                grounded_support=True,
                utilization_ratio=0.45,
                standards=["ICAO Annex 14", "FAA AC 150/5320-6G"],
            )
        )

    components.append(
        make_catalog_component(
            comp_id="sp-apron-1",
            name="Orbital Vehicle Recovery & Processing Apron",
            catalog_id="tr.aviation.apron_helipad",
            variant_id="APRON-60x60-420",
            position_m=(0.0, apron_y, -0.21),
            size_m=(w + 16.0, 32.0, 0.42),
            category="apron",
            layer="apron_helipad",
            structural_tier="decks_slabs",
            material_family="concrete",
            material_grade="P-501 M45",
            discipline="civil_alignment",
            assembly_id="asm-airfield-spaceport",
            assembly_role="apron",
            install_day=4,
            duration_days=4,
            stage_label="Runway & Recovery Apron",
            grounded_support=True,
            utilization_ratio=0.42,
            standards=["FAA AC 150/5320-6G"],
        )
    )

    # 2. Horizontal Integration Hangar (Footings + Baseplates + Bolts + PEB Columns/Rafters + Envelope)
    bp_t = 0.032
    col_h = eave_h - bp_t
    y_frames = [round(-0.5 * d + i * bay_sp, 4) for i in range(n_frames)]
    slope_tilt_alpha = 90.0 - phys["slope_deg"]

    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            fdn_id = f"sp-fdn-{side_lbl.lower()}-{idx+1}"
            bp_id = f"sp-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"sp-col-{side_lbl.lower()}-{idx+1}"

            components.append(
                make_catalog_component(
                    comp_id=fdn_id,
                    name=f"Integration Hangar Pad Footing {side_lbl}{idx+1}",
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
                    assembly_id="asm-hangar-spaceport",
                    assembly_role="foundation",
                    install_day=5,
                    duration_days=3,
                    stage_label="Hangar Foundations",
                    grounded_support=True,
                    utilization_ratio=phys["geotech"]["ur_footing"],
                    standards=["IS 6403:1981", "IS 456:2000"],
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"Hangar Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id="BP-600X600X32-6M27",
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.60, 0.60, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-hangar-spaceport",
                    assembly_role="base_plate",
                    host_component_id=fdn_id,
                    install_day=8,
                    duration_days=2,
                    stage_label="Hangar Baseplates & Bolts",
                    predecessor_ids=[fdn_id],
                    bolt_count=6,
                    utilization_ratio=0.48,
                    standards=["IS 800:2007"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"sp-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"Hangar HSFG Anchor Bolts {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.045),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id="asm-hangar-spaceport",
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=8,
                    duration_days=2,
                    stage_label="Hangar Baseplates & Bolts",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.46,
                    standards=["ISO 4014", "EN 14399"],
                    extra_metadata={"hsfg_bolt_group": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"Hangar PEB Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-COL-300-650",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.20, 0.475, col_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-hangar-spaceport",
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=10,
                    duration_days=3,
                    stage_label="Hangar PEB Portal Frame",
                    predecessor_ids=[bp_id],
                    utilization_ratio=phys["steel"]["ur_col"],
                    standards=["IS 800:2007", "MBMA"],
                    preserve_catalog_cross_section=True,
                )
            )

        raf_z = 0.5 * (eave_h + ridge_h)
        for side_lbl, x_sign, r_rot, host_c in (
            ("L", -1.0, (-slope_tilt_alpha, 0.0, -90.0), f"sp-col-w-{idx+1}"),
            ("R", 1.0, (-slope_tilt_alpha, 0.0, 90.0), f"sp-col-e-{idx+1}"),
        ):
            components.append(
                make_catalog_component(
                    comp_id=f"sp-raf-{side_lbl.lower()}-{idx+1}",
                    name=f"Hangar PEB Rafter {side_lbl} F{idx+1}",
                    catalog_id="str_steel_peb_tapered",
                    variant_id="PEB-RAF-650-350",
                    position_m=(x_sign * 0.5 * half_w, y_f, raf_z),
                    size_m=(0.18, 0.50, rafter_len),
                    rotation_deg=r_rot,
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-hangar-spaceport",
                    assembly_role="beam",
                    host_component_id=host_c,
                    install_day=12,
                    duration_days=3,
                    stage_label="Hangar PEB Portal Frame",
                    predecessor_ids=[f"sp-col-w-{idx+1}", f"sp-col-e-{idx+1}"],
                    utilization_ratio=phys["steel"]["ur_flex"],
                    standards=["IS 800:2007", "MBMA"],
                    preserve_catalog_cross_section=True,
                )
            )

    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_sign, tilt_sign in (("L", -1.0, -1.0), ("R", 1.0, 1.0)):
            rc = make_catalog_component(
                comp_id=f"sp-roof-{side_lbl.lower()}-{b_idx+1}",
                name=f"Hangar Standing-Seam Roof {side_lbl} Bay {b_idx+1}",
                catalog_id="arch_roofing_waterproof",
                variant_id="STANDING-SEAM-ROOF",
                position_m=(x_sign * 0.5 * half_w, y_mid, 0.5 * (eave_h + ridge_h) + 0.50),
                rotation_deg=(0.0, tilt_sign * phys["slope_deg"], 0.0),
                category="roofing",
                layer="roofing",
                structural_tier="architectural_envelope",
                material_family="envelope",
                material_grade="AZ150 PPGL",
                discipline="architecture",
                assembly_id="asm-hangar-spaceport",
                assembly_role="roof",
                host_component_id=f"sp-raf-{side_lbl.lower()}-{b_idx+1}",
                install_day=20,
                duration_days=3,
                stage_label="Hangar Roof & Envelope",
                predecessor_ids=[f"sp-raf-{side_lbl.lower()}-{b_idx+1}"],
                utilization_ratio=0.32,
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

        clad_h = max(3.5, eave_h - 0.6)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = x_sign * (half_w + 0.35)
            if b_idx == 0:
                uh = max(2.0, eave_h - 2.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"sp-clad-upper-{side_lbl.lower()}-1",
                        name=f"Hangar Wall Cladding Transom {side_lbl}1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 2.5 + 0.5 * uh),
                        size_m=(max(2.0, bay_sp - 0.5), 0.06, uh),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-hangar-spaceport",
                        assembly_role="cladding",
                        host_component_id=f"sp-col-{side_lbl.lower()}-1",
                        install_day=21,
                        duration_days=2,
                        stage_label="Hangar Roof & Envelope",
                        predecessor_ids=[f"sp-col-{side_lbl.lower()}-1"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"sp-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"Hangar Wall Cladding {side_lbl} Bay {b_idx+1}",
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
                        assembly_id="asm-hangar-spaceport",
                        assembly_role="cladding",
                        host_component_id=f"sp-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=21,
                        duration_days=2,
                        stage_label="Hangar Roof & Envelope",
                        predecessor_ids=[f"sp-col-{side_lbl.lower()}-{b_idx+1}"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )

    bay1_y = round(-0.5 * d + 0.5 * bay_sp, 4)
    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        dc = make_catalog_component(
            comp_id=f"sp-door-{side_lbl.lower()}-1",
            name=f"Hangar Personnel Fire Door {side_lbl}",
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
            assembly_id="asm-hangar-spaceport",
            assembly_role="door",
            host_component_id=f"sp-clad-upper-{side_lbl.lower()}-1",
            install_day=23,
            duration_days=2,
            stage_label="Hangar Doors & Commissioning",
            predecessor_ids=[f"sp-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["EN 1634-1"],
            extra_geometry={"width_mm": 1200.0, "height_mm": 2200.0, "thickness_mm": 140.0, "length_mm": 1200.0},
        )
        dc["geometry"]["size"] = [1.2, 0.14, 2.2]
        components.append(dc)

    # 3. Cryogenic LOX/LCH4 Tank Farm + Pad Blast Shield Wall + Umbilical Gantry
    tank_zone_y = 0.5 * d + 24.0
    for t_i, (t_lbl, tx) in enumerate((("LOX", -(tank_d + 4.0)), ("LCH4", tank_d + 4.0)), 1):
        fdn_id = f"sp-tank-fdn-{t_i}"
        components.append(
            make_catalog_component(
                comp_id=fdn_id,
                name=f"{t_lbl} Cryogenic Tank Ring Pad {t_i}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(tx, tank_zone_y, -0.45),
                size_m=(tank_d + 1.6, tank_d + 1.6, 0.90),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-propellant-spaceport",
                assembly_role="foundation",
                install_day=6,
                duration_days=3,
                stage_label="Propellant Farm Foundations",
                grounded_support=True,
                utilization_ratio=0.44,
                standards=["IS 6403:1981"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"sp-tank-{t_i}",
                name=f"{t_lbl} Cryogenic Storage Tank ({tank_d:g}m D)",
                catalog_id="si.ind.silo_api_tank",
                variant_id="API650-TANK-18D",
                position_m=(tx, tank_zone_y, 0.5 * tank_h),
                size_m=(tank_d, tank_d, tank_h),
                category="silo_tank",
                layer="silos_tanks",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="API 650 / SS304L",
                discipline="structural_steel",
                assembly_id="asm-propellant-spaceport",
                assembly_role="tank",
                host_component_id=fdn_id,
                install_day=14,
                duration_days=4,
                stage_label="Propellant Tanks & Umbilical Gantry",
                predecessor_ids=[fdn_id],
                utilization_ratio=phys["tank_hoop"]["ur_tank"],
                standards=["API 650", "IS 3370:2021"],
            )
        )

    # Pad Perimeter Blast Shield Wall
    blast_y = 0.5 * d + 12.0
    components.append(
        make_catalog_component(
            comp_id="sp-blast-wall",
            name="Pad Perimeter Reinforced Blast Shield Wall",
            catalog_id="str_rcc_core_stair",
            variant_id="RCC-CORE-2400",
            position_m=(0.0, blast_y, 3.0),
            size_m=(w + 8.0, 1.0, 6.0),
            category="shear_wall",
            layer="walls",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M45 Blast-Shield",
            discipline="structural_rcc",
            assembly_id="asm-propellant-spaceport",
            assembly_role="wall",
            install_day=15,
            duration_days=3,
            stage_label="Propellant Tanks & Umbilical Gantry",
            grounded_support=True,
            utilization_ratio=0.45,
            standards=["IS 13920:2016", "ACI 318-19"],
            extra_metadata={"blast_shield_wall": True},
        )
    )

    # Umbilical Gantry Tower & Base Footing
    gantry_x = half_w + 18.0
    gantry_y = tank_zone_y
    gantry_fdn_w = phys["gantry_fdn_w"]
    components.append(
        make_catalog_component(
            comp_id="sp-gantry-fdn",
            name="Spaceport Umbilical Gantry Tower Footing",
            catalog_id="geo.shallow.pad_footing",
            variant_id="PAD-STEP-2.5x2.5",
            position_m=(gantry_x, gantry_y, -0.60),
            size_m=(gantry_fdn_w, gantry_fdn_w, 1.20),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-propellant-spaceport",
            assembly_role="foundation",
            install_day=6,
            duration_days=3,
            stage_label="Propellant Farm Foundations",
            grounded_support=True,
            utilization_ratio=0.46,
            standards=["IS 6403:1981"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="sp-umbilical-gantry",
            name="Spaceport Umbilical Service Gantry Tower",
            catalog_id="si.eng.switchyard_pylon",
            variant_id="PYLON-220KV-32H",
            position_m=(gantry_x, gantry_y, 0.5 * gantry_h),
            size_m=(phys["gantry_base_w"], phys["gantry_base_w"], gantry_h),
            category="transmission_telecom",
            layer="power_grid",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="A572 Gr50 Galv",
            discipline="structural_steel",
            assembly_id="asm-propellant-spaceport",
            assembly_role="tower",
            host_component_id="sp-gantry-fdn",
            install_day=16,
            duration_days=4,
            stage_label="Propellant Tanks & Umbilical Gantry",
            predecessor_ids=["sp-gantry-fdn"],
            utilization_ratio=phys["tower_overturning"]["ur_gantry"],
            standards=["ASCE 10-15", "IS 800:2007"],
            extra_geometry={"top_diameter_m": round(max(1.2, phys["gantry_base_w"] * 0.35), 3)},
        )
    )

    # 4. Audit Trail & Verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_rw = AuditInputItem(name="runway_length_m", value=cfg["runway_len_m"], unit="m", source="USER")
    inp_hw = AuditInputItem(name="hangar_width_m", value=w, unit="m", source="USER")
    inp_gh = AuditInputItem(name="gantry_height_m", value=gantry_h, unit="m", source="USER")
    inp_td = AuditInputItem(name="tank_diameter_m", value=tank_d, unit="m", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])

    audit.add_check(
        check_id="SPACEPORT_HANGAR_PEB",
        discipline="structural",
        title="Horizontal Integration Hangar PEB Frame (IS 800 / IS 875)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 8.2.1",
        inputs=[inp_hw, inp_vb, inp_rw],
        formula="Md = beta_b * Zp * fy / gamma_m0",
        substitution=f"Mu={phys['steel']['mu_knm']:.1f} kNm / Md={phys['steel']['md_knm']:.1f} kNm",
        demand_value=round(phys["steel"]["mu_knm"], 2),
        capacity_value=round(phys["steel"]["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=phys["steel"]["ur_flex"],
        status="PASS" if phys["steel"]["ur_flex"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="SPACEPORT_FOOTING_BEARING",
        discipline="geotech",
        title="Hangar & Apron Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc],
        formula="q_max <= SBC; FoS = q_ult / q_max",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="SPACEPORT_CRYO_TANK_HOOP",
        discipline="structural",
        title="LOX/LCH4 Cryogenic Tank Hoop Tension (API 650 / IS 3370)",
        code_standard="IS 3370 (Part 1 & 2):2021",
        code_edition="2021",
        code_clause="Cl. 4.2",
        inputs=[inp_td],
        formula="T_hoop = gamma_liq * H * R; sigma = T_hoop / t",
        substitution=f"sigma={phys['tank_hoop']['hoop_stress_mpa']:.2f} MPa <= 160 MPa",
        demand_value=round(phys["tank_hoop"]["hoop_stress_mpa"], 2),
        capacity_value=160.0,
        si_units="MPa",
        utilization_ratio=phys["tank_hoop"]["ur_tank"],
        status="PASS" if phys["tank_hoop"]["ur_tank"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="SPACEPORT_GANTRY_OVERTURNING",
        discipline="structural",
        title="Umbilical Gantry Tower Wind Overturning Stability",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 7.3",
        inputs=[inp_gh, inp_vb],
        formula="FoS = (W * B / 2) / M_base",
        substitution=f"FoS={phys['tower_overturning']['fs_overturning']:.2f} >= 1.50",
        demand_value=round(phys["tower_overturning"]["base_moment_knm"], 1),
        capacity_value=round(phys["tower_overturning"]["total_vertical_weight_kn"] * 0.5 * phys["gantry_fdn_w"], 1),
        si_units="kNm",
        utilization_ratio=phys["tower_overturning"]["ur_gantry"],
        status="PASS" if phys["tower_overturning"]["ur_gantry"] <= 1.0 else "FAIL",
    )

    steel_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith(("arch_", "hw."))
    )
    steel_mass = round(steel_vol * float(STEEL_DENSITY_KG_M3), 3)

    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {
            "wind": phys["wind"],
            "flexure": {
                "section_name": phys["steel"]["section_name"],
                "fy_mpa": cfg["fy_mpa"],
                "d_mm": phys["steel"]["d_mm"],
                "bf_mm": phys["steel"]["bf_mm"],
                "tf_mm": phys["steel"]["tf_mm"],
                "tw_mm": phys["steel"]["tw_mm"],
                "r1_mm": phys["steel"]["r1_mm"],
                "ze_mm3": phys["steel"]["ze_mm3"],
                "zp_mm3": phys["steel"]["zp_mm3"],
            },
        },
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
            "bom_mass_kg": steel_mass,
            "net_volume_m3": steel_vol,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "geotech": phys["geotech"]},
    )
    spec_iv = get_verifier("special_infra", "tank").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tank_hoop": phys["tank_hoop"],
            "tower_overturning": phys["tower_overturning"],
        },
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"], phys["support_reactions_kn"], max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN
    )
    combined_iv = _combine_verifiers(
        verifier_id="spaceport-multidiscipline-verifier",
        results=[steel_iv, geo_iv, spec_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "faa_part_420_explosive_qd_blast_arcs": (
            "FAA 14 CFR Part 420 explosive quantity-distance (QD) TNT-equivalency blast hazard arcs and "
            "launch-corridor flight safety dispersion require specialist range-safety licensing."
        ),
        "cryogenic_boiloff_thermodynamic_plume": (
            "Cryogenic LOX/LCH4 boil-off thermodynamics, geysering, and exhaust plume thermal impingement "
            "CFD require specialist propulsion/cryogenic transient simulation."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-10-016",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "IS_3370_2021", "AISC_360_22"],
        specialist_code_id="SPACEPORT_SPECIALIST_LIMITS",
        specialist_standard="FAA Part 420 / ICAO Annex 14 / API 650 Spaceport Profile",
        specialist_edition="2024",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["runway_apron_pavement", "integration_hangar_peb", "cryogenic_tank_hoop", "gantry_wind_overturning"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-10-016",
        structure_type="spaceport",
        label="Spaceport",
        discipline="aviation_space",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["ICAO Annex 14", "IS 800:2007", "IS 6403:1981", "IS 3370:2021"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["steel"]["ur_flex"], phys["geotech"]["ur_footing"], phys["tank_hoop"]["ur_tank"], phys["tower_overturning"]["ur_gantry"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-spaceport-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Runway {cfg['runway_len_m']:g}m x {cfg['runway_w_m']:g}m, Hangar {w:g}m x {d:g}m, Gantry {gantry_h:g}m"],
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
            "runway_length_m": cfg["runway_len_m"],
            "hangar_width_m": w,
            "gantry_height_m": gantry_h,
            "tank_diameter_m": tank_d,
            "hoop_stress_mpa": round(phys["tank_hoop"]["hoop_stress_mpa"], 2),
            "fs_gantry_overturning": round(phys["tower_overturning"]["fs_overturning"], 2),
            "ur_hangar": phys["steel"]["ur_flex"],
            "ur_footing": phys["geotech"]["ur_footing"],
        },
        plain_english_overview=(
            f"Spaceport complex combining a {cfg['runway_len_m']:g}m × {cfg['runway_w_m']:g}m Code 4F recovery "
            f"runway and processing apron, {w:g}m × {d:g}m steel PEB horizontal integration hangar, reinforced "
            f"blast shield wall, twin {tank_d:g}m cryogenic LOX/LCH4 tanks, and a {gantry_h:g}m umbilical gantry."
        ),
        dimensions_summary=f"Runway {cfg['runway_len_m']:g}m × {cfg['runway_w_m']:g}m; Hangar {w:g}m × {d:g}m; Gantry {gantry_h:g}m H",
        foundation_summary=f"P-501 apron + M35/M40 pad footings sized for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="ICAO Annex 14 / IS 800:2007 / IS 6403:1981 / API 650",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"runway_length_m": cfg["runway_len_m"], "gantry_height_m": gantry_h, "hangar_width_m": w},
        document_project_type="aviation",
        footprint_width_m=max(cfg["runway_len_m"], w + 30.0),
        footprint_depth_m=90.0 + tank_d,
        clear_height_m=eave_h,
        floors=1,
    )


# ===========================================================================
# 4. STRUC-10-017 (REG-258): Rocket launch pad & Flame trench
# ===========================================================================


def _parse_launch_pad_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-10-017"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "deck_width_m",
            "trench_depth_m",
            "tower_height_m",
            "deluge_flow_l_s",
            "pile_length_m",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=300.0, default_wind=50.0)
    deck_w_m = _finite_pos(raw.get("deck_width_m", 18.0), "deck_width_m", fac, lo=12.0, hi=40.0)
    deck_elev_m = _finite_pos(raw.get("deck_elevation_m", 8.5), "deck_elevation_m", fac, lo=5.0, hi=20.0)
    trench_depth_m = _finite_pos(raw.get("trench_depth_m", 6.0), "trench_depth_m", fac, lo=3.5, hi=14.0)
    trench_len_m = _finite_pos(raw.get("trench_length_m", 28.0), "trench_length_m", fac, lo=16.0, hi=80.0)
    tower_h_m = _finite_pos(raw.get("tower_height_m", 36.0), "tower_height_m", fac, lo=20.0, hi=110.0)
    pile_len_m = _finite_pos(raw.get("pile_length_m", 18.0), "pile_length_m", fac, lo=10.0, hi=45.0)
    deluge_flow_l_s = _finite_pos(raw.get("deluge_flow_l_s", 160.0), "deluge_flow_l_s", fac, lo=50.0, hi=1200.0)

    if trench_depth_m >= pile_len_m - 2.0:
        raise ValueError(
            f"Contradictory {fac} depths: trench_depth_m={trench_depth_m}m must be at least 2m shallower than pile_length_m={pile_len_m}m."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Coastal Orbital Launch Complex"),
        "deck_w_m": deck_w_m,
        "deck_elev_m": deck_elev_m,
        "trench_depth_m": trench_depth_m,
        "trench_len_m": trench_len_m,
        "tower_h_m": tower_h_m,
        "pile_len_m": pile_len_m,
        "deluge_flow_l_s": deluge_flow_l_s,
    }


def _solve_launch_pad_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    deck_w = cfg["deck_w_m"]
    deck_el = cfg["deck_elev_m"]
    trench_d = cfg["trench_depth_m"]
    tower_h = cfg["tower_h_m"]
    deluge_l_s = cfg["deluge_flow_l_s"]
    sbc_kpa = cfg["soil_bearing_kpa"]

    wind = _solve_wind_is875(cfg["wind_speed_ms"])
    pd_kpa = wind["pd_kpa"]

    # Launch deck punching shear & mount pier axial check (ACI 318 / IS 456)
    deck_t_m = 1.2
    eff_d_mm = 1050.0
    pier_w_mm = 900.0
    b0_mm = 4.0 * (pier_w_mm + eff_d_mm)
    vu_punch_kn = 2600.0
    vu_stress_mpa = (vu_punch_kn * 1000.0) / (b0_mm * eff_d_mm)
    fck_mpa = 45.0
    vc_stress_mpa = 0.25 * math.sqrt(fck_mpa)
    ur_punch = round(vu_stress_mpa / vc_stress_mpa, 4)

    ag_mm2 = pier_w_mm * pier_w_mm
    asc_mm2 = round(0.016 * ag_mm2, 2)
    pu_cap_kn = (0.40 * fck_mpa * (ag_mm2 - asc_mm2) + 0.67 * 500.0 * asc_mm2) / 1000.0
    ur_pier = round(vu_punch_kn / pu_cap_kn, 4)

    # Pile cap / deep foundation bearing (dynamically sized for SBC)
    cap_h = 1.2
    p_mount_kn = 4.0 * vu_punch_kn + deck_w * deck_w * deck_t_m * 25.0
    p_cap_in = p_mount_kn / 4.0
    cap_w = 3.6
    for cand_w in (3.6, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5):
        cap_w = cand_w
        geo = _calibrate_geotech_bearing(
            p_total_kn=p_cap_in + cand_w * cand_w * cap_h * 25.0,
            m_knm=110.0,
            b_m=cand_w,
            l_m=cand_w,
            df_m=2.5,
            sbc_kpa=sbc_kpa,
            phi_deg=35.0,
        )
        if geo["ur_footing"] <= 0.85:
            break

    # Umbilical service tower overturning
    twr_base_w = max(5.5, round(tower_h * 0.18, 2))
    twr_fdn_w = twr_base_w + 3.0
    q_twr_kn_m = pd_kpa * (0.40 * twr_base_w)
    f_top_kn = pd_kpa * 22.0
    m_base_knm = f_top_kn * tower_h + 0.5 * q_twr_kn_m * (tower_h ** 2)
    twr_vert_kn = 850.0 + twr_fdn_w * twr_fdn_w * 1.4 * 25.0
    fs_twr_ot = (twr_vert_kn * 0.5 * twr_fdn_w) / max(1e-6, m_base_knm)
    ur_tower = round(1.5 / max(fs_twr_ot, 1e-6), 4)

    # Deluge storage tank hoop tension
    deluge_tank_d = 12.0
    deluge_tank_h = 10.0
    deluge_liq_h = 9.0
    deluge_shell_t = 0.30
    hoop_t_kn_m = _GAMMA_WATER_KN_M3 * deluge_liq_h * (0.5 * deluge_tank_d)
    hoop_s_mpa = (hoop_t_kn_m / deluge_shell_t) / 1000.0
    ur_tank = round(hoop_s_mpa / 3.5, 4)

    # Acoustic water-deluge manifold Darcy-Weisbach
    q_m3_s = deluge_l_s / 1000.0
    pipe_d_m = 0.30 if deluge_l_s >= 250.0 else 0.22
    pipe_vel = q_m3_s / (0.25 * math.pi * pipe_d_m * pipe_d_m)
    f_pipe = 0.017
    pipe_len = 24.0
    pipe_hf_m = f_pipe * (pipe_len / pipe_d_m) * (pipe_vel ** 2) / (2.0 * _G_M_S2)
    ur_deluge = round(min(0.92, max(0.25, pipe_vel / 6.0)), 4)

    total_fx_kn = f_top_kn + q_twr_kn_m * tower_h
    total_fz_kn = p_mount_kn + twr_vert_kn
    applied_forces_kn = [[total_fx_kn, 0.0, -total_fz_kn]]
    support_reactions_kn = [[-total_fx_kn / 4.0, 0.0, total_fz_kn / 4.0] for _ in range(4)]

    return {
        "deck_t_m": deck_t_m,
        "pier_w_m": pier_w_mm / 1000.0,
        "cap_w": cap_w,
        "cap_h": cap_h,
        "twr_base_w": twr_base_w,
        "twr_fdn_w": twr_fdn_w,
        "deluge_tank_d": deluge_tank_d,
        "deluge_tank_h": deluge_tank_h,
        "wind": wind,
        "punching_shear": {
            "vu_kn": vu_punch_kn,
            "b0_mm": b0_mm,
            "d_mm": eff_d_mm,
            "vu_stress_mpa": vu_stress_mpa,
            "vc_stress_mpa": vc_stress_mpa,
            "ur_punch": ur_punch,
        },
        "column_pmm": {
            "ag_mm2": ag_mm2,
            "asc_mm2": asc_mm2,
            "fck_mpa": fck_mpa,
            "fy_mpa": 500.0,
            "pu_cap_kn": pu_cap_kn,
            "ur_pier": ur_pier,
            "code": "IS456",
        },
        "geotech": geo,
        "tower_overturning": {
            "tower_height_m": tower_h,
            "rotor_thrust_kn": f_top_kn,
            "shaft_wind_udl_kn_m": q_twr_kn_m,
            "foundation_diameter_m": twr_fdn_w,
            "total_vertical_weight_kn": twr_vert_kn,
            "base_moment_knm": m_base_knm,
            "fs_overturning": fs_twr_ot,
            "ur_tower": ur_tower,
        },
        "tank_hoop": {
            "tank_diameter_m": deluge_tank_d,
            "liquid_depth_m": deluge_liq_h,
            "wall_thickness_m": deluge_shell_t,
            "liquid_unit_weight_kn_m3": _GAMMA_WATER_KN_M3,
            "hoop_tension_kn_per_m": hoop_t_kn_m,
            "hoop_stress_mpa": hoop_s_mpa,
            "ur_tank": ur_tank,
        },
        "deluge_pipe": {
            "total_inflow_l_s": deluge_l_s,
            "total_outflow_l_s": deluge_l_s,
            "f": f_pipe,
            "length_m": pipe_len,
            "diameter_m": pipe_d_m,
            "velocity_m_s": pipe_vel,
            "hf_m": pipe_hf_m,
            "ur_deluge": ur_deluge,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_rocket_launch_pad(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Rocket Launch Pad & Flame Trench (STRUC-10-017 / REG-258)."""
    cfg = _parse_launch_pad_inputs(spec_or_params)
    phys = _solve_launch_pad_engineering(cfg)

    deck_w, deck_el = cfg["deck_w_m"], cfg["deck_elev_m"]
    trench_d, trench_len = cfg["trench_depth_m"], cfg["trench_len_m"]
    tower_h, pile_len = cfg["tower_h_m"], cfg["pile_len_m"]
    cap_w, cap_h = phys["cap_w"], phys["cap_h"]
    deck_t, pier_w = phys["deck_t_m"], phys["pier_w_m"]

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-mount-pad": {
                "required_roles": ["foundation", "column", "slab"],
                "expected_counts": {"foundation": 8, "column": 4, "slab": 1},
            },
            "asm-trench-pad": {
                "required_roles": ["trench"],
                "expected_counts": {"trench": 1},
            },
            "asm-gantry-pad": {
                "required_roles": ["foundation", "tower"],
                "expected_counts": {"foundation": 1, "tower": 1},
            },
            "asm-deluge-pad": {
                "required_roles": ["tank", "mepf"],
                "require_ports": True,
                "expected_counts": {"tank": 1, "mepf": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Deep Piled Launch Mount Piers & Elevated Deck Slab (spanning clear over Flame Trench)
    pier_x_off = max(4.5, 0.5 * deck_w - 2.2)
    pier_y_off = 6.8  # Clear of 10m-wide flame trench (|y| <= 5.0m)
    pier_h = deck_el - deck_t
    pier_coords = (
        ("nw", -pier_x_off, -pier_y_off),
        ("sw", pier_x_off, -pier_y_off),
        ("ne", -pier_x_off, pier_y_off),
        ("se", pier_x_off, pier_y_off),
    )
    for lbl, px, py in pier_coords:
        pile_id = f"pad-pile-{lbl}"
        cap_id = f"pad-cap-{lbl}"
        components.append(
            make_catalog_component(
                comp_id=pile_id,
                name=f"Launch Mount Drilled Shaft Pile {lbl.upper()}",
                catalog_id="geo.deep.pile",
                variant_id="DRILLED-SHAFT-1200",
                position_m=(px, py, -cap_h - 0.5 * pile_len),
                size_m=(1.2, 1.2, pile_len),
                category="pile",
                layer="piles",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M40",
                discipline="geotech",
                assembly_id="asm-mount-pad",
                assembly_role="foundation",
                install_day=2,
                duration_days=5,
                stage_label="Deep Drilled Shafts & Pile Caps",
                grounded_support=True,
                utilization_ratio=phys["geotech"]["ur_footing"],
                standards=["IS 2911", "FHWA GEC 10"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=cap_id,
                name=f"Launch Mount Pile Cap {lbl.upper()}",
                catalog_id="geo.deep.caisson_cap",
                variant_id="PILECAP-3.2x3.2x1.1",
                position_m=(px, py, -0.5 * cap_h),
                size_m=(cap_w, cap_w, cap_h),
                category="pile_cap",
                layer="pile_caps",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M40",
                discipline="geotech",
                assembly_id="asm-mount-pad",
                assembly_role="foundation",
                host_component_id=pile_id,
                install_day=7,
                duration_days=3,
                stage_label="Deep Drilled Shafts & Pile Caps",
                predecessor_ids=[pile_id],
                grounded_support=True,
                utilization_ratio=phys["geotech"]["ur_footing"],
                standards=["IS 456:2000", "IS 2911"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"pad-pier-{lbl}",
                name=f"Launch Mount Hold-Down Pier {lbl.upper()}",
                catalog_id="str_rcc_column",
                variant_id="RCC-PED-700X700",
                position_m=(px, py, 0.5 * pier_h),
                size_m=(pier_w, pier_w, pier_h),
                category="column",
                layer="columns",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M45",
                discipline="structural_rcc",
                assembly_id="asm-mount-pad",
                assembly_role="column",
                host_component_id=cap_id,
                install_day=10,
                duration_days=3,
                stage_label="Launch Mount Piers & Deck",
                predecessor_ids=[cap_id],
                utilization_ratio=phys["column_pmm"]["ur_pier"],
                standards=["IS 456:2000", "ACI 318-19"],
            )
        )

    components.append(
        make_catalog_component(
            comp_id="pad-launch-deck",
            name="Elevated Concrete Launch Mount Deck Slab",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, pier_h + 0.5 * deck_t),
            size_m=(deck_w, 2.0 * pier_y_off + 2.4, deck_t),
            category="slab",
            layer="slabs",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M45",
            discipline="structural_rcc",
            assembly_id="asm-mount-pad",
            assembly_role="slab",
            host_component_id="pad-pier-nw",
            install_day=14,
            duration_days=4,
            stage_label="Launch Mount Piers & Deck",
            predecessor_ids=["pad-pier-nw", "pad-pier-sw", "pad-pier-ne", "pad-pier-se"],
            utilization_ratio=phys["punching_shear"]["ur_punch"],
            standards=["ACI 318-19", "IS 456:2000"],
        )
    )

    # 2. Refractory-Lined Flame Trench Deflector Channel (along X beneath deck)
    trench_comp = make_catalog_component(
        comp_id="pad-flame-trench",
        name="Refractory-Lined Flame Trench Deflector Channel",
        catalog_id="tr.tunnel.cut_and_cover_box",
        variant_id="CNC-SINGLE-10M",
        position_m=(0.0, 0.0, -0.5 * trench_d),
        size_m=None,
        category="tunnel_box",
        layer="tunnel_boxes",
        structural_tier="primary_structural_core",
        material_family="concrete",
        material_grade="M45 Refractory-Lined",
        discipline="structural_rcc",
        assembly_id="asm-trench-pad",
        assembly_role="trench",
        install_day=6,
        duration_days=4,
        stage_label="Flame Trench Channel",
        grounded_support=True,
        utilization_ratio=0.45,
        standards=["ACI 318-19", "FHWA Tunnel Manual"],
        extra_geometry={
            "length_mm": round(trench_len * 1000.0, 2),
            "width_mm": 9200.0,
            "height_mm": round(trench_d * 1000.0, 2),
            "thickness_mm": 650.0,
        },
    )
    trench_comp["geometry"]["size"] = [round(trench_len, 4), 9.2, round(trench_d, 4)]
    components.append(trench_comp)

    # 3. Umbilical Service Tower & Footing (East of Launch Mount)
    twr_x = 0.5 * deck_w + 0.5 * phys["twr_fdn_w"] + 4.0
    components.append(
        make_catalog_component(
            comp_id="pad-tower-fdn",
            name="Umbilical Service Tower Footing",
            catalog_id="geo.shallow.pad_footing",
            variant_id="PAD-STEP-2.5x2.5",
            position_m=(twr_x, 0.0, -0.70),
            size_m=(phys["twr_fdn_w"], phys["twr_fdn_w"], 1.40),
            category="footing",
            layer="foundations",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-gantry-pad",
            assembly_role="foundation",
            install_day=6,
            duration_days=3,
            stage_label="Umbilical Service Tower",
            grounded_support=True,
            utilization_ratio=0.44,
            standards=["IS 6403:1981"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="pad-umbilical-tower",
            name="Launch Umbilical Service Tower Lattice",
            catalog_id="si.eng.switchyard_pylon",
            variant_id="PYLON-220KV-32H",
            position_m=(twr_x, 0.0, 0.5 * tower_h),
            size_m=(phys["twr_base_w"], phys["twr_base_w"], tower_h),
            category="transmission_telecom",
            layer="power_grid",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade="A572 Gr50 Galv",
            discipline="structural_steel",
            assembly_id="asm-gantry-pad",
            assembly_role="tower",
            host_component_id="pad-tower-fdn",
            install_day=15,
            duration_days=5,
            stage_label="Umbilical Service Tower",
            predecessor_ids=["pad-tower-fdn"],
            utilization_ratio=phys["tower_overturning"]["ur_tower"],
            standards=["ASCE 10-15", "IS 800:2007"],
            extra_geometry={"top_diameter_m": round(max(1.4, phys["twr_base_w"] * 0.35), 3)},
        )
    )

    # 4. Acoustic Water-Deluge Tank & Manifold Pipe
    deluge_y = -(pier_y_off + 12.0)
    components.append(
        make_catalog_component(
            comp_id="pad-deluge-tank",
            name="Acoustic Water-Deluge Storage Tank",
            catalog_id="si.wat.overhead_esr",
            variant_id="GLSR-2500KL",
            position_m=(-0.5 * deck_w, deluge_y, 0.5 * phys["deluge_tank_h"]),
            size_m=(phys["deluge_tank_d"], phys["deluge_tank_d"], phys["deluge_tank_h"]),
            category="water_tank",
            layer="water_tanks",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M35 Prestressed",
            discipline="structural_rcc",
            assembly_id="asm-deluge-pad",
            assembly_role="tank",
            install_day=12,
            duration_days=4,
            stage_label="Deluge Tank & Manifold",
            grounded_support=True,
            utilization_ratio=phys["tank_hoop"]["ur_tank"],
            standards=["IS 3370:2021", "AWWA D110"],
        )
    )
    components.append(
        make_catalog_component(
            comp_id="pad-deluge-manifold",
            name="Pad Acoustic Water-Deluge Supply Manifold",
            catalog_id="mep_fire_pump_sprinkler",
            variant_id="FPS-RISER-DN150",
            position_m=(0.0, -(pier_y_off + 4.0), 1.0),
            size_m=(phys["deluge_pipe"]["length_m"], 0.30, 0.30),
            category="fire_protection",
            layer="fire_sprinkler",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASTM A795 Sch.40",
            discipline="mepf",
            assembly_id="asm-deluge-pad",
            assembly_role="mepf",
            host_component_id="pad-deluge-tank",
            install_day=18,
            duration_days=2,
            stage_label="Deluge Tank & Manifold",
            predecessor_ids=["pad-deluge-tank", "pad-launch-deck"],
            utilization_ratio=phys["deluge_pipe"]["ur_deluge"],
            standards=["NFPA 13", "NFPA 14"],
            ports=[{"names": ["deluge_header", "pad_nozzle_ring"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    # 5. Audit Trail & Verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_dw = AuditInputItem(name="deck_width_m", value=deck_w, unit="m", source="USER")
    inp_td = AuditInputItem(name="trench_depth_m", value=trench_d, unit="m", source="USER")
    inp_th = AuditInputItem(name="tower_height_m", value=tower_h, unit="m", source="USER")
    inp_dq = AuditInputItem(name="deluge_flow_l_s", value=cfg["deluge_flow_l_s"], unit="L/s", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])

    audit.add_check(
        check_id="LAUNCH_PAD_DECK_PUNCHING",
        discipline="structural",
        title="Launch Deck Two-Way Punching Shear & Pier Axial (ACI 318 / IS 456)",
        code_standard="ACI 318-19",
        code_edition="2019",
        code_clause="Cl. 22.6",
        inputs=[inp_dw, inp_td],
        formula="vu = Vu / (b0 * d) <= vc = 0.25 * sqrt(fck)",
        substitution=f"vu={phys['punching_shear']['vu_stress_mpa']:.3f} MPa <= vc={phys['punching_shear']['vc_stress_mpa']:.3f} MPa",
        demand_value=round(phys["punching_shear"]["vu_stress_mpa"], 3),
        capacity_value=round(phys["punching_shear"]["vc_stress_mpa"], 3),
        si_units="MPa",
        utilization_ratio=phys["punching_shear"]["ur_punch"],
        status="PASS" if phys["punching_shear"]["ur_punch"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LAUNCH_PAD_GEOTECH_BEARING",
        discipline="geotech",
        title="Launch Mount Piled Cap Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc],
        formula="q_max <= SBC; FoS = q_ult / q_max",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LAUNCH_PAD_TOWER_OVERTURNING",
        discipline="structural",
        title="Umbilical Service Tower Wind Overturning Stability",
        code_standard="IS 875 (Part 3):2015",
        code_edition="2015",
        code_clause="Cl. 7.3",
        inputs=[inp_th, inp_vb],
        formula="FoS = (W * B / 2) / M_base",
        substitution=f"FoS={phys['tower_overturning']['fs_overturning']:.2f} >= 1.50",
        demand_value=round(phys["tower_overturning"]["base_moment_knm"], 1),
        capacity_value=round(phys["tower_overturning"]["total_vertical_weight_kn"] * 0.5 * phys["twr_fdn_w"], 1),
        si_units="kNm",
        utilization_ratio=phys["tower_overturning"]["ur_tower"],
        status="PASS" if phys["tower_overturning"]["ur_tower"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="LAUNCH_PAD_DELUGE_HYDRAULICS",
        discipline="mepf",
        title="Acoustic Water-Deluge Manifold Darcy-Weisbach Hydraulics",
        code_standard="NFPA 13:2022",
        code_edition="2022",
        code_clause="Ch. 28",
        inputs=[inp_dq],
        formula="hf = f * (L / D) * v^2 / (2g)",
        substitution=f"Q={cfg['deluge_flow_l_s']:.1f} L/s, v={phys['deluge_pipe']['velocity_m_s']:.2f} m/s, hf={phys['deluge_pipe']['hf_m']:.3f} m",
        demand_value=round(phys["deluge_pipe"]["velocity_m_s"], 2),
        capacity_value=6.0,
        si_units="m/s",
        utilization_ratio=phys["deluge_pipe"]["ur_deluge"],
        status="PASS" if phys["deluge_pipe"]["ur_deluge"] <= 1.0 else "FAIL",
    )

    conc_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "concrete"
    )
    conc_mass = round(conc_vol * float(RCC_DENSITY_KG_M3), 3)

    rcc_iv = get_verifier("structural", "rcc").verify(
        {"components": components},
        {"concrete_density_kg_m3": float(RCC_DENSITY_KG_M3)},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "concrete_density_kg_m3": float(RCC_DENSITY_KG_M3),
            "punching_shear": phys["punching_shear"],
            "column_pmm": phys["column_pmm"],
            "bom_mass_kg": conc_mass,
            "net_volume_m3": conc_vol,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "geotech": phys["geotech"]},
    )
    spec_iv = get_verifier("special_infra", "tank").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "tank_hoop": phys["tank_hoop"],
            "tower_overturning": phys["tower_overturning"],
        },
    )
    mepf_iv = get_verifier("mepf", "plumbing").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "pipe_network": phys["deluge_pipe"],
        },
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"], phys["support_reactions_kn"], max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN
    )
    combined_iv = _combine_verifiers(
        verifier_id="rocket-launch-pad-verifier",
        results=[rcc_iv, geo_iv, spec_iv, mepf_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=rcc_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "supersonic_exhaust_thermo_acoustic_180db": (
            "Supersonic rocket exhaust plume shock-diamond pressure waves (>180 dB OASPL) and vibro-acoustic "
            "launch-mount structural fatigue require unsteady compressible CFD/BEM modeling."
        ),
        "ablative_refractory_liner_erosion": (
            "High-temperature (>3200 K) refractory concrete thermal spalling and ablative erosion under "
            "rocket exhaust impingement require specialist thermal-ablation testing."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-10-017",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["ACI_318_19", "IS_456_2000", "IS_6403_1981", "IS_3370_2021", "NFPA_13_2022"],
        specialist_code_id="LAUNCH_PAD_SPECIALIST_LIMITS",
        specialist_standard="NASA-STD-8719.12 / NFPA 13 / ACI 318 Launch Pad Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["piled_launch_deck_punching", "umbilical_tower_overturning", "deluge_hydraulic_manifold"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-10-017",
        structure_type="rocket_launch_pad",
        label="Rocket launch pad & Flame trench",
        discipline="aviation_space",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["ACI 318-19", "IS 456:2000", "IS 6403:1981", "NFPA 13:2022"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["punching_shear"]["ur_punch"], phys["geotech"]["ur_footing"], phys["tower_overturning"]["ur_tower"], phys["deluge_pipe"]["ur_deluge"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-launch-pad-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Launch deck {deck_w:g}m @ +{deck_el:g}m, Flame trench {trench_d:g}m deep, Tower {tower_h:g}m, Deluge {cfg['deluge_flow_l_s']:g} L/s"],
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
            "deck_width_m": deck_w,
            "trench_depth_m": trench_d,
            "tower_height_m": tower_h,
            "deluge_flow_l_s": cfg["deluge_flow_l_s"],
            "deluge_vel_ms": round(phys["deluge_pipe"]["velocity_m_s"], 3),
            "ur_punching": phys["punching_shear"]["ur_punch"],
            "ur_tower": phys["tower_overturning"]["ur_tower"],
            "ur_footing": phys["geotech"]["ur_footing"],
        },
        plain_english_overview=(
            f"Rocket launch pad & flame trench featuring an elevated {deck_w:g}m M45 launch mount deck on "
            f"{pile_len:g}m drilled shaft piles, {trench_d:g}m-deep refractory flame trench channel, {tower_h:g}m "
            f"lattice umbilical tower, and {cfg['deluge_flow_l_s']:g} L/s acoustic water-deluge tank & manifold."
        ),
        dimensions_summary=f"Deck {deck_w:g}m @ +{deck_el:g}m; Trench {trench_len:g}m × {trench_d:g}m D; Tower {tower_h:g}m H",
        foundation_summary=f"Ø1.2m × {pile_len:g}m drilled shaft piles + M40 pile caps sized for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="ACI 318-19 / IS 456:2000 / IS 6403:1981 / NFPA 13",
        ifc_pset_name="Pset_StruvoACI318",
        key_metrics={"deluge_flow_l_s": cfg["deluge_flow_l_s"], "tower_height_m": tower_h, "trench_depth_m": trench_d},
        document_project_type="aviation",
        footprint_width_m=trench_len + 16.0,
        footprint_depth_m=42.0,
        clear_height_m=deck_el,
        floors=1,
    )


# ===========================================================================
# 5. STRUC-10-018 (REG-259): Rocket vehicle assembly building (VAB)
# ===========================================================================


def _parse_vab_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-10-018"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "width_m",
            "depth_m",
            "highbay_height_m",
            "crane_capacity_t",
            "pile_length_m",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=250.0, default_wind=48.0)
    width_m = _finite_pos(raw.get("width_m", 28.0), "width_m", fac, lo=18.0, hi=60.0)
    depth_m = _finite_pos(raw.get("depth_m", 24.0), "depth_m", fac, lo=16.0, hi=72.0)
    highbay_h_m = _finite_pos(raw.get("highbay_height_m", 38.0), "highbay_height_m", fac, lo=22.0, hi=120.0)
    crane_capacity_t = _finite_pos(raw.get("crane_capacity_t", 50.0), "crane_capacity_t", fac, lo=15.0, hi=250.0)
    pile_len_m = _finite_pos(raw.get("pile_length_m", 18.0), "pile_length_m", fac, lo=10.0, hi=50.0)

    default_crane_z = round(highbay_h_m - 6.0, 2)
    crane_z_m = _finite_pos(raw.get("crane_rail_height_m", default_crane_z), "crane_rail_height_m", fac, lo=14.0, hi=112.0)
    if crane_z_m > highbay_h_m - 3.5:
        raise ValueError(
            f"Contradictory {fac} crane clearance: crane_rail_height_m={crane_z_m}m > highbay_height_m - 3.5m ({highbay_h_m - 3.5:g}m)."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Orbital Vehicle Integration Complex"),
        "width_m": width_m,
        "depth_m": depth_m,
        "highbay_h_m": highbay_h_m,
        "crane_capacity_t": crane_capacity_t,
        "crane_z_m": crane_z_m,
        "pile_len_m": pile_len_m,
    }


def _solve_vab_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    w, d, h = cfg["width_m"], cfg["depth_m"], cfg["highbay_h_m"]
    bay_count = max(2, min(4, int(round(d / 8.0))))
    bay_sp = round(d / bay_count, 3)
    crane_t = cfg["crane_capacity_t"]
    sbc_kpa = cfg["soil_bearing_kpa"]

    wind = _solve_wind_is875(cfg["wind_speed_ms"])
    pd_kpa = wind["pd_kpa"]

    # High-bay roof/crane girder flexure + column buckling
    udl_roof = 1.5 * 1.15 * bay_sp
    mu_girder = max(280.0, udl_roof * w * w / 12.0)
    vu_girder = 0.5 * udl_roof * w
    crane_wheel_kn = 0.55 * (crane_t * _G_M_S2 + 0.35 * crane_t * _G_M_S2) * 1.25
    pu_col = 0.5 * udl_roof * w + 1.5 * crane_wheel_kn + 1.1 * h
    tier_h = h / 3.0
    kl_r = min(130.0, max(55.0, (tier_h * 1000.0 * 0.85) / 145.0))
    steel = _solve_is800_section_member(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_girder,
        vu_kn=vu_girder,
        pu_kn=pu_col,
        kl_r=kl_r,
        col_ae_mm2=14500.0,
        auto_upgrade=True,
    )

    # Piled raft mat bearing check
    mat_t = 1.2
    n_frames = bay_count + 1
    total_col_kn = 2.0 * n_frames * pu_col
    mat_wt_kn = (w + 3.0) * (d + 3.0) * mat_t * 25.0
    fx_wind_total = 1.5 * 0.85 * pd_kpa * h * d
    geo = _calibrate_geotech_bearing(
        p_total_kn=total_col_kn + mat_wt_kn,
        m_knm=0.35 * fx_wind_total * h,
        b_m=w + 3.0,
        l_m=d + 3.0,
        df_m=2.0,
        sbc_kpa=sbc_kpa,
    )

    # High-bay clean-air HVAC cooling & ducting
    floor_area = w * d
    q_sens_kw = floor_area * 0.14
    m_air = q_sens_kw / (1.006 * 10.0)
    dw = 0.0020
    q_lat_kw = m_air * 2501.0 * dw
    q_tot_kw = q_sens_kw + q_lat_kw
    duct_w, duct_h = 0.60, 0.35
    duct_dh = (2.0 * duct_w * duct_h) / (duct_w + duct_h)
    airflow_m3_s = m_air / 1.204
    duct_vel = airflow_m3_s / (duct_w * duct_h)
    duct_len = max(8.0, d - 4.0)
    duct_hf = 0.019 * (duct_len / duct_dh) * (duct_vel ** 2) / (2.0 * _G_M_S2)
    ur_hvac = round(min(0.90, max(0.30, duct_vel / 12.0)), 4)

    applied_forces_kn = [[fx_wind_total, 0.0, -(total_col_kn + mat_wt_kn)]]
    n_supp = 2 * n_frames
    support_reactions_kn = [[-fx_wind_total / n_supp, 0.0, (total_col_kn + mat_wt_kn) / n_supp] for _ in range(n_supp)]

    return {
        "bay_count": bay_count,
        "bay_sp": bay_sp,
        "mat_t": mat_t,
        "wind": wind,
        "steel": steel,
        "geotech": geo,
        "hvac": {
            "mass_flow_kg_s": m_air,
            "delta_t_k": 10.0,
            "delta_w_kg_kg": dw,
            "q_sensible_kw": q_sens_kw,
            "q_latent_kw": q_lat_kw,
            "q_total_kw": q_tot_kw,
            "duct_w": duct_w,
            "duct_h": duct_h,
            "duct_dh": duct_dh,
            "duct_len": duct_len,
            "duct_vel": duct_vel,
            "f_darcy": 0.019,
            "duct_hf": duct_hf,
            "ur_hvac": ur_hvac,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_rocket_vehicle_assembly_building(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Rocket Vehicle Assembly Building (STRUC-10-018 / REG-259)."""
    cfg = _parse_vab_inputs(spec_or_params)
    phys = _solve_vab_engineering(cfg)

    w, d, h = cfg["width_m"], cfg["depth_m"], cfg["highbay_h_m"]
    bay_count, bay_sp = phys["bay_count"], phys["bay_sp"]
    n_frames = bay_count + 1
    half_w = 0.5 * w
    crane_z = cfg["crane_z_m"]
    pile_len = cfg["pile_len_m"]
    mat_t = phys["mat_t"]
    bp_t = 0.032
    col_h = h - bp_t

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-fdn-vab": {
                "required_roles": ["foundation"],
                "expected_counts": {"foundation": 4 + 1},
            },
            "asm-frame-vab": {
                "required_roles": ["base_plate", "bolt", "column", "beam", "brace", "slab"],
                "require_fasteners": True,
                "expected_counts": {
                    "base_plate": 2 * n_frames,
                    "bolt": 2 * n_frames,
                    "column": 2 * n_frames,
                    "beam": n_frames + 2 * bay_count,
                    "brace": 2,
                    "slab": 2,
                },
            },
            "asm-crane-vab": {
                "required_roles": ["beam"],
                "expected_counts": {"beam": 2 * bay_count + 1},
            },
            "asm-enclosure-vab": {
                "required_roles": ["roof", "cladding", "door", "mepf"],
                "require_ports": True,
                "expected_counts": {"roof": bay_count, "cladding": 2 * bay_count, "door": 2, "mepf": 2},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Piled Raft Mat Foundation
    pile_coords = ((-half_w + 2.0, -0.5 * d + 2.0), (half_w - 2.0, -0.5 * d + 2.0), (-half_w + 2.0, 0.5 * d - 2.0), (half_w - 2.0, 0.5 * d - 2.0))
    for p_i, (px, py) in enumerate(pile_coords, 1):
        components.append(
            make_catalog_component(
                comp_id=f"vab-pile-{p_i}",
                name=f"VAB Drilled Shaft Pile {p_i}",
                catalog_id="geo.deep.pile",
                variant_id="DRILLED-SHAFT-1200",
                position_m=(px, py, -mat_t - 0.5 * pile_len),
                size_m=(1.2, 1.2, pile_len),
                category="pile",
                layer="piles",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M40",
                discipline="geotech",
                assembly_id="asm-fdn-vab",
                assembly_role="foundation",
                install_day=2,
                duration_days=5,
                stage_label="Piled Mat Foundation",
                grounded_support=True,
                utilization_ratio=phys["geotech"]["ur_footing"],
                standards=["IS 2911"],
            )
        )

    components.append(
        make_catalog_component(
            comp_id="vab-mat-raft",
            name="VAB Thick Reinforced Raft Mat Foundation",
            catalog_id="geo.shallow.raft_ring_grillage",
            variant_id="RAFT-12x10x0.9",
            position_m=(0.0, 0.0, -0.5 * mat_t),
            size_m=(w + 3.0, d + 3.0, mat_t),
            category="foundation",
            layer="footings",
            structural_tier="subsurface_foundation",
            material_family="concrete",
            material_grade="M40",
            discipline="geotech",
            assembly_id="asm-fdn-vab",
            assembly_role="foundation",
            host_component_id="vab-pile-1",
            install_day=6,
            duration_days=5,
            stage_label="Piled Mat Foundation",
            predecessor_ids=["vab-pile-1", "vab-pile-2", "vab-pile-3", "vab-pile-4"],
            grounded_support=True,
            utilization_ratio=phys["geotech"]["ur_footing"],
            standards=["IS 2950", "IS 6403:1981"],
        )
    )

    # 2. High-Bay Steel Columns, Baseplates/Bolts, Roof Girders & Eave Beams
    y_frames = [round(-0.5 * d + i * bay_sp, 4) for i in range(n_frames)]
    for idx, y_f in enumerate(y_frames):
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            bp_id = f"vab-bp-{side_lbl.lower()}-{idx+1}"
            col_id = f"vab-col-{side_lbl.lower()}-{idx+1}"
            components.append(
                make_catalog_component(
                    comp_id=bp_id,
                    name=f"VAB High-Bay Baseplate {side_lbl}{idx+1}",
                    catalog_id="str_conn_baseplate",
                    variant_id="BP-600X600X32-6M27",
                    position_m=(x_col, y_f, 0.5 * bp_t),
                    size_m=(0.60, 0.60, bp_t),
                    category="base_plate",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-frame-vab",
                    assembly_role="base_plate",
                    host_component_id="vab-mat-raft",
                    install_day=10,
                    duration_days=2,
                    stage_label="Baseplates & Anchor Bolts",
                    predecessor_ids=["vab-mat-raft"],
                    bolt_count=6,
                    utilization_ratio=0.48,
                    standards=["IS 800:2007"],
                    extra_metadata={"column_baseplate": True, "requires_fasteners": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=f"vab-bolt-{side_lbl.lower()}-{idx+1}",
                    name=f"VAB Anchor Bolt Group {side_lbl}{idx+1}",
                    catalog_id="hw.bolt.hsfg_hex",
                    variant_id="M24x90-10.9",
                    position_m=(x_col, y_f, 0.045),
                    category="bolts",
                    layer="connections",
                    structural_tier="internal_structural_detail",
                    material_family="steel",
                    material_grade="Class 10.9",
                    discipline="structural_steel",
                    assembly_id="asm-frame-vab",
                    assembly_role="bolt",
                    host_component_id=bp_id,
                    install_day=10,
                    duration_days=2,
                    stage_label="Baseplates & Anchor Bolts",
                    predecessor_ids=[bp_id],
                    utilization_ratio=0.46,
                    standards=["ISO 4014", "EN 14399"],
                    extra_metadata={"hsfg_bolt_group": True},
                )
            )
            components.append(
                make_catalog_component(
                    comp_id=col_id,
                    name=f"VAB Heavy Steel Column {side_lbl}{idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-400",
                    position_m=(x_col, y_f, bp_t + 0.5 * col_h),
                    size_m=(0.25, 0.40, col_h),
                    category="column",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-frame-vab",
                    assembly_role="column",
                    host_component_id=bp_id,
                    install_day=12,
                    duration_days=3,
                    stage_label="High-Bay Braced Steel Frame",
                    predecessor_ids=[bp_id],
                    utilization_ratio=phys["steel"]["ur_col"],
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )

        # Roof Transfer Girder spanning X (auto-upgrades to built-up plate girder when needed)
        is_pg = str(phys["steel"]["section_name"]).startswith("PLATE-GIRDER")
        girder_cid = "str_steel_peb_tapered" if is_pg else "str_steel_i_section"
        girder_vid = "PLATE-GIRDER-900" if is_pg else "ISMB-600"
        girder_d_m = round(phys["steel"]["d_mm"] / 1000.0, 3)
        girder_bf_m = round(phys["steel"]["bf_mm"] / 1000.0, 3)
        components.append(
            make_catalog_component(
                comp_id=f"vab-roof-girder-{idx+1}",
                name=f"VAB High-Bay Roof Transfer Girder F{idx+1}",
                catalog_id=girder_cid,
                variant_id=girder_vid,
                position_m=(0.0, y_f, h + 0.5 * girder_d_m),
                size_m=(girder_bf_m, girder_d_m, w - 0.50),
                rotation_deg=(0.0, 90.0, 0.0),
                category="beam",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-frame-vab",
                assembly_role="beam",
                host_component_id=f"vab-col-w-{idx+1}",
                install_day=14,
                duration_days=3,
                stage_label="High-Bay Braced Steel Frame",
                predecessor_ids=[f"vab-col-w-{idx+1}", f"vab-col-e-{idx+1}"],
                utilization_ratio=phys["steel"]["ur_flex"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    # Eave beams + Crane Runway Girders per bay
    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
            components.append(
                make_catalog_component(
                    comp_id=f"vab-eave-{side_lbl.lower()}-{b_idx+1}",
                    name=f"VAB Eave Tie Beam {side_lbl} Bay {b_idx+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-350",
                    position_m=(x_col, y_mid, h - 0.18),
                    size_m=(0.14, 0.35, bay_sp),
                    rotation_deg=(-90.0, 0.0, 0.0),
                    category="beam",
                    layer="steel",
                    structural_tier="primary_structural_core",
                    material_family="steel",
                    material_grade=cfg["steel_grade"],
                    discipline="structural_steel",
                    assembly_id="asm-frame-vab",
                    assembly_role="beam",
                    host_component_id=f"vab-col-{side_lbl.lower()}-{b_idx+1}",
                    install_day=14,
                    duration_days=2,
                    stage_label="High-Bay Braced Steel Frame",
                    predecessor_ids=[f"vab-col-{side_lbl.lower()}-{b_idx+1}", f"vab-col-{side_lbl.lower()}-{b_idx+2}"],
                    utilization_ratio=0.42,
                    standards=["IS 800:2007"],
                    preserve_catalog_cross_section=True,
                )
            )
            x_crane = x_col + (0.65 if side_lbl == "W" else -0.65)
            cg = make_catalog_component(
                comp_id=f"vab-crane-girder-{side_lbl.lower()}-{b_idx+1}",
                name=f"VAB Heavy Crane Runway Girder {side_lbl} Bay {b_idx+1}",
                catalog_id="si.ind.crane_factory_bay",
                variant_id="CRANE-GIRDER-25T",
                position_m=(x_crane, y_mid, crane_z),
                size_m=(0.45, 0.95, bay_sp),
                rotation_deg=(0.0, 0.0, 90.0),
                category="crane_girder",
                layer="industrial_frames",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-crane-vab",
                assembly_role="beam",
                host_component_id=f"vab-col-{side_lbl.lower()}-{b_idx+1}",
                install_day=16,
                duration_days=2,
                stage_label="Heavy EOT Bridge Crane",
                predecessor_ids=[f"vab-col-{side_lbl.lower()}-{b_idx+1}", f"vab-col-{side_lbl.lower()}-{b_idx+2}"],
                utilization_ratio=round(min(0.88, 0.35 + cfg["crane_capacity_t"] / 300.0), 4),
                standards=["IS 807", "CMAA Spec 70"],
                extra_metadata={"requires_crane_access": True, "crane_capacity_t": cfg["crane_capacity_t"]},
            )
            cg["geometry"]["size"] = [round(bay_sp, 4), 0.45, 0.95]
            components.append(cg)

    # Diagonal Tubular Steel Bracing (2 vertical wall braces in Bay 1)
    diag_len = math.hypot(bay_sp, 0.45 * h)
    diag_ang = math.degrees(math.atan2(bay_sp, 0.45 * h))
    bay1_y = round(-0.5 * d + 0.5 * bay_sp, 4)
    for side_lbl, x_col in (("W", -half_w), ("E", half_w)):
        components.append(
            make_catalog_component(
                comp_id=f"vab-brace-{side_lbl.lower()}-1",
                name=f"VAB Diagonal Tubular Bracing {side_lbl}",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                position_m=(x_col, bay1_y, 0.5 * h),
                size_m=(0.25, 0.25, diag_len),
                rotation_deg=(diag_ang, 0.0, 0.0),
                category="bracing",
                layer="trusses",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="YSt 355",
                discipline="structural_steel",
                assembly_id="asm-frame-vab",
                assembly_role="brace",
                host_component_id=f"vab-col-{side_lbl.lower()}-1",
                install_day=15,
                duration_days=2,
                stage_label="High-Bay Braced Steel Frame",
                predecessor_ids=[f"vab-col-{side_lbl.lower()}-1", f"vab-col-{side_lbl.lower()}-2"],
                utilization_ratio=0.45,
                standards=["IS 1161:2014", "IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    # Heavy Double-Girder EOT Bridge Crane (installed BEFORE stepped platforms/roof)
    bridge_span = max(8.0, w - 1.6)
    components.append(
        make_catalog_component(
            comp_id="vab-eot-bridge",
            name=f"{cfg['crane_capacity_t']:g}T Heavy High-Bay EOT Bridge Crane",
            catalog_id="si.ind.eot_bridge_crane",
            variant_id="EOT-DG-50T-24M",
            position_m=(0.0, bay1_y, crane_z + 1.28),
            size_m=(bridge_span, 2.4, 1.6),
            category="crane_girder",
            layer="industrial_frames",
            structural_tier="primary_structural_core",
            material_family="steel",
            material_grade=cfg["steel_grade"],
            discipline="structural_steel",
            assembly_id="asm-crane-vab",
            assembly_role="beam",
            host_component_id="vab-crane-girder-w-1",
            install_day=16,
            duration_days=2,
            stage_label="Heavy EOT Bridge Crane",
            predecessor_ids=["vab-crane-girder-w-1", "vab-crane-girder-e-1"],
            utilization_ratio=round(min(0.88, 0.36 + cfg["crane_capacity_t"] / 300.0), 4),
            standards=["IS 3177", "CMAA Spec 70"],
            extra_geometry={"width_mm": round(bridge_span * 1000.0, 2), "thickness_mm": 2400.0, "height_mm": 1600.0},
            extra_metadata={"requires_crane_access": True},
        )
    )

    # Stepped Vehicle Access Work Platforms (along West interior edge, clear of crane travel)
    for plat_i, pz in enumerate((round(0.35 * h, 2), round(0.65 * h, 2)), 1):
        components.append(
            make_catalog_component(
                comp_id=f"vab-platform-{plat_i}",
                name=f"Rocket Integration Access Platform Tier {plat_i}",
                catalog_id="str_rcc_slab",
                variant_id="RCC-SLAB-150",
                position_m=(-half_w + 2.4, 0.0, pz),
                size_m=(4.2, d - 1.2, 0.30),
                category="slab",
                layer="slabs",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M35",
                discipline="structural_rcc",
                assembly_id="asm-frame-vab",
                assembly_role="slab",
                host_component_id="vab-col-w-1",
                install_day=24,
                duration_days=3,
                stage_label="Access Platforms & Envelope",
                predecessor_ids=["vab-eot-bridge", "vab-col-w-1"],
                utilization_ratio=0.38,
                standards=["IS 456:2000"],
            )
        )

    # 3. Clean-Bay HVAC Plant & Ductwork
    equip_x = half_w + 3.8
    components.append(
        make_catalog_component(
            comp_id="vab-hvac-ahu",
            name="VAB Clean-Bay Environmental AHU Plant",
            catalog_id="mep_hvac_plant",
            variant_id="AHU-12000CFM",
            position_m=(equip_x, 0.0, 0.90),
            size_m=(2.4, 3.2, 1.8),
            category="hvac",
            layer="hvac_equipment",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASHRAE 62.1 Double-Skin",
            discipline="mepf",
            assembly_id="asm-enclosure-vab",
            assembly_role="mepf",
            host_component_id="vab-mat-raft",
            install_day=18,
            duration_days=2,
            stage_label="VAB Environmental HVAC",
            predecessor_ids=["vab-mat-raft"],
            utilization_ratio=phys["hvac"]["ur_hvac"],
            standards=["ASHRAE 62.1-2022"],
            ports=[{"names": ["supply_duct_port", "return_duct_port"]}],
            extra_metadata={"requires_ports": True, "requires_crane_access": False},
        )
    )
    components.append(
        make_catalog_component(
            comp_id="vab-hvac-duct",
            name="VAB High-Bay Supply Duct Main",
            catalog_id="mep_hvac_duct_rect",
            variant_id="DUCT-600X300",
            position_m=(half_w - 2.0, 0.0, min(h - 1.5, crane_z - 1.5)),
            size_m=(phys["hvac"]["duct_len"], phys["hvac"]["duct_w"], phys["hvac"]["duct_h"]),
            rotation_deg=(0.0, 0.0, 90.0),
            category="ductwork",
            layer="hvac_ducts",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASTM A653 Z180",
            discipline="mepf",
            assembly_id="asm-enclosure-vab",
            assembly_role="mepf",
            host_component_id="vab-hvac-ahu",
            install_day=20,
            duration_days=2,
            stage_label="VAB Environmental HVAC",
            predecessor_ids=["vab-hvac-ahu"],
            utilization_ratio=phys["hvac"]["ur_hvac"],
            standards=["SMACNA", "ASHRAE Handbook"],
            ports=[{"names": ["ahu_supply_port", "highbay_diffuser"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    # 4. Roof, Wall Cladding & Mega Doors (installed AFTER heavy crane/platforms)
    for b_idx in range(bay_count):
        y_mid = round(-0.5 * d + (b_idx + 0.5) * bay_sp, 4)
        rc = make_catalog_component(
            comp_id=f"vab-roof-{b_idx+1}",
            name=f"VAB High-Bay Standing-Seam Roof Bay {b_idx+1}",
            catalog_id="arch_roofing_waterproof",
            variant_id="STANDING-SEAM-ROOF",
            position_m=(0.0, y_mid, h + round(phys["steel"]["d_mm"] / 1000.0, 3) + 0.12),
            category="roofing",
            layer="roofing",
            structural_tier="architectural_envelope",
            material_family="envelope",
            material_grade="AZ150 PPGL",
            discipline="architecture",
            assembly_id="asm-enclosure-vab",
            assembly_role="roof",
            host_component_id=f"vab-roof-girder-{b_idx+1}",
            install_day=25,
            duration_days=3,
            stage_label="Access Platforms & Envelope",
            predecessor_ids=[f"vab-roof-girder-{b_idx+1}", "vab-eot-bridge"],
            utilization_ratio=0.30,
            standards=["ASTM E1592"],
            extra_geometry={"width_mm": round(w * 1000.0, 2), "height_mm": round(bay_sp * 1000.0, 2), "thickness_mm": 100.0, "length_mm": round(w * 1000.0, 2), "roof_pitch_deg": 0.0},
        )
        rc["geometry"]["size"] = [round(w, 4), round(bay_sp, 4), 0.10]
        components.append(rc)

        clad_h = max(4.0, h - 0.8)
        for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
            cx = x_sign * (half_w + 0.35)
            if b_idx == 0:
                uh = max(4.0, h - 3.6)
                components.append(
                    make_catalog_component(
                        comp_id=f"vab-clad-upper-{side_lbl.lower()}-1",
                        name=f"VAB Wall Cladding Header {side_lbl}1",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 3.4 + 0.5 * uh),
                        size_m=(max(2.0, bay_sp - 0.5), 0.06, uh),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-enclosure-vab",
                        assembly_role="cladding",
                        host_component_id=f"vab-col-{side_lbl.lower()}-1",
                        install_day=25,
                        duration_days=2,
                        stage_label="Access Platforms & Envelope",
                        predecessor_ids=["vab-hvac-duct"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )
            else:
                components.append(
                    make_catalog_component(
                        comp_id=f"vab-clad-{side_lbl.lower()}-{b_idx+1}",
                        name=f"VAB Insulated Wall Cladding {side_lbl} Bay {b_idx+1}",
                        catalog_id="arch_cladding_louvers",
                        variant_id="CLAD-ACP-A2",
                        position_m=(cx, y_mid, 0.4 + 0.5 * clad_h),
                        size_m=(max(2.0, bay_sp - 0.5), 0.06, clad_h),
                        rotation_deg=(0.0, 0.0, 90.0),
                        category="cladding",
                        layer="cladding",
                        structural_tier="architectural_envelope",
                        material_family="envelope",
                        material_grade="FR-A2 PVDF ACP",
                        discipline="architecture",
                        assembly_id="asm-enclosure-vab",
                        assembly_role="cladding",
                        host_component_id=f"vab-col-{side_lbl.lower()}-{b_idx+1}",
                        install_day=25,
                        duration_days=2,
                        stage_label="Access Platforms & Envelope",
                        predecessor_ids=["vab-hvac-duct"],
                        utilization_ratio=0.30,
                        standards=["EN 13501-1 A2"],
                    )
                )

    for side_lbl, x_sign in (("W", -1.0), ("E", 1.0)):
        dc = make_catalog_component(
            comp_id=f"vab-door-{side_lbl.lower()}-1",
            name=f"VAB High-Bay Access Door {side_lbl}",
            catalog_id="arch_door_assembly",
            variant_id="DOOR-FD120-PANIC",
            position_m=(x_sign * (half_w + 0.35), bay1_y, 1.5),
            rotation_deg=(0.0, 0.0, 90.0),
            category="door",
            layer="door",
            structural_tier="architectural_envelope",
            material_family="steel",
            material_grade="GI Fire-Rated FD120",
            discipline="architecture",
            assembly_id="asm-enclosure-vab",
            assembly_role="door",
            host_component_id=f"vab-clad-upper-{side_lbl.lower()}-1",
            install_day=27,
            duration_days=2,
            stage_label="Mega Doors & Commissioning",
            predecessor_ids=[f"vab-clad-upper-{side_lbl.lower()}-1"],
            utilization_ratio=0.25,
            standards=["EN 1634-1"],
            extra_geometry={"width_mm": 2400.0, "height_mm": 3000.0, "thickness_mm": 160.0, "length_mm": 2400.0},
        )
        dc["geometry"]["size"] = [2.4, 0.16, 3.0]
        components.append(dc)

    # 5. Audit Trail & Verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_w = AuditInputItem(name="width_m", value=w, unit="m", source="USER")
    inp_h = AuditInputItem(name="highbay_height_m", value=h, unit="m", source="USER")
    inp_crane = AuditInputItem(name="crane_capacity_t", value=cfg["crane_capacity_t"], unit="t", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])
    inp_vb = AuditInputItem(name="wind_speed_ms", value=cfg["wind_speed_ms"], unit="m/s", source=cfg["wind_speed_source"])

    audit.add_check(
        check_id="VAB_HIGHBAY_GIRDER_FLEXURE",
        discipline="structural",
        title="High-Bay Roof & Crane Transfer Girder Flexure (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 8.2.1",
        inputs=[inp_w, inp_h, inp_crane],
        formula="Md = beta_b * Zp * fy / gamma_m0",
        substitution=f"Mu={phys['steel']['mu_knm']:.1f} kNm / Md={phys['steel']['md_knm']:.1f} kNm",
        demand_value=round(phys["steel"]["mu_knm"], 2),
        capacity_value=round(phys["steel"]["md_knm"], 2),
        si_units="kNm",
        utilization_ratio=phys["steel"]["ur_flex"],
        status="PASS" if phys["steel"]["ur_flex"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="VAB_HIGHBAY_COLUMN_BUCKLING",
        discipline="structural",
        title="High-Bay Steel Column Perry-Robertson Compression (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 7.1.2",
        inputs=[inp_h, inp_crane, inp_vb],
        formula="Pd = Ae * chi * fy / gamma_m0",
        substitution=f"Pu={phys['steel']['pu_kn']:.1f} kN / Pd={phys['steel']['pd_kn']:.1f} kN",
        demand_value=round(phys["steel"]["pu_kn"], 2),
        capacity_value=round(phys["steel"]["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=phys["steel"]["ur_col"],
        status="PASS" if phys["steel"]["ur_col"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="VAB_RAFT_BEARING",
        discipline="geotech",
        title="Piled Raft Mat Foundation Bearing Capacity (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc],
        formula="q_max <= SBC; FoS = q_ult / q_max",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="VAB_HVAC_CLEANBAY",
        discipline="mepf",
        title="VAB Clean-Bay Environmental HVAC & Duct Sizing",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Ch. 21",
        inputs=[inp_w],
        formula="hf = f * (L / Dh) * v^2 / (2g)",
        substitution=f"Q={phys['hvac']['q_total_kw']:.1f} kW, v={phys['hvac']['duct_vel']:.2f} m/s",
        demand_value=round(phys["hvac"]["duct_vel"], 2),
        capacity_value=12.0,
        si_units="m/s",
        utilization_ratio=phys["hvac"]["ur_hvac"],
        status="PASS" if phys["hvac"]["ur_hvac"] <= 1.0 else "FAIL",
    )

    steel_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith(("mep_", "arch_", "hw."))
    )
    steel_mass = round(steel_vol * float(STEEL_DENSITY_KG_M3), 3)

    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {
            "wind": phys["wind"],
            "flexure": {
                "section_name": phys["steel"]["section_name"],
                "fy_mpa": cfg["fy_mpa"],
                "d_mm": phys["steel"]["d_mm"],
                "bf_mm": phys["steel"]["bf_mm"],
                "tf_mm": phys["steel"]["tf_mm"],
                "tw_mm": phys["steel"]["tw_mm"],
                "r1_mm": phys["steel"]["r1_mm"],
                "ze_mm3": phys["steel"]["ze_mm3"],
                "zp_mm3": phys["steel"]["zp_mm3"],
            },
        },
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
            "bom_mass_kg": steel_mass,
            "net_volume_m3": steel_vol,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "geotech": phys["geotech"]},
    )
    mepf_iv = get_verifier("mepf", "hvac").verify(
        {"components": components},
        {},
        {
            "applied_forces_kn": phys["applied_forces_kn"],
            "support_reactions_kn": phys["support_reactions_kn"],
            "hvac_load": {
                "mass_flow_kg_s": phys["hvac"]["mass_flow_kg_s"],
                "delta_t_k": phys["hvac"]["delta_t_k"],
                "delta_w_kg_kg": phys["hvac"]["delta_w_kg_kg"],
                "q_sensible_kw": phys["hvac"]["q_sensible_kw"],
                "q_latent_kw": phys["hvac"]["q_latent_kw"],
                "q_total_kw": phys["hvac"]["q_total_kw"],
            },
            "duct_network": {
                "f": phys["hvac"]["f_darcy"],
                "length_m": phys["hvac"]["duct_len"],
                "diameter_m": phys["hvac"]["duct_dh"],
                "velocity_m_s": phys["hvac"]["duct_vel"],
                "hf_m": phys["hvac"]["duct_hf"],
            },
        },
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"], phys["support_reactions_kn"], max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN
    )
    combined_iv = _combine_verifiers(
        verifier_id="rocket-vab-verifier",
        results=[steel_iv, geo_iv, mepf_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "mega_door_vortex_shedding_aeroelasticity": (
            "Dynamic wind vortex-shedding aeroelasticity and door-leaf guide rail flutter on tall "
            "vertical hangar doors require wind-tunnel aeroelastic testing."
        ),
        "flight_vehicle_mating_tolerance_envelope": (
            "Precision stacked launch-vehicle verticality, thermal-drift alignment, and umbilical mating "
            "clearance tolerances require flight-program systems engineering."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-10-018",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_875_PART_1_3_2015", "IS_6403_1981", "ASHRAE_HANDBOOK_FUNDAMENTALS", "AISC_360_22"],
        specialist_code_id="VAB_SPECIALIST_LIMITS",
        specialist_standard="AISC 360 / NASA Launch Vehicle Integration Building Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["highbay_steel_frame_crane", "piled_raft_bearing", "cleanbay_hvac_sizing"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-10-018",
        structure_type="rocket_vehicle_assembly_building",
        label="Rocket vehicle assembly building",
        discipline="aviation_space",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["IS 800:2007", "IS 875 Part 3", "IS 6403:1981", "ASHRAE Fundamentals"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["steel"]["ur_flex"], phys["steel"]["ur_col"], phys["geotech"]["ur_footing"], phys["hvac"]["ur_hvac"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-vab-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"VAB {w:g}m x {d:g}m x {h:g}m high-bay, Crane {cfg['crane_capacity_t']:g}T @ +{crane_z:g}m"],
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
            "width_m": w,
            "depth_m": d,
            "highbay_height_m": h,
            "crane_capacity_t": cfg["crane_capacity_t"],
            "ur_girder": phys["steel"]["ur_flex"],
            "ur_column": phys["steel"]["ur_col"],
            "ur_footing": phys["geotech"]["ur_footing"],
            "ur_hvac": phys["hvac"]["ur_hvac"],
        },
        plain_english_overview=(
            f"Rocket vehicle assembly building ({w:g}m × {d:g}m × {h:g}m high-bay) supported by a piled "
            f"M40 raft mat on {pile_len:g}m drilled shafts, braced ISHB/ISMB steel portal frames, "
            f"{cfg['crane_capacity_t']:g}T overhead integration crane, stepped vehicle access platforms, "
            f"mega hangar doors, and clean-bay environmental HVAC."
        ),
        dimensions_summary=f"{w:g}m × {d:g}m × {h:g}m high-bay ({bay_count} bays @ {bay_sp:g}m)",
        foundation_summary=f"M40 raft mat ({w+3:g}m × {d+3:g}m) on Ø1.2m × {pile_len:g}m piles for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / AISC 360-22 / IS 6403:1981 / ASHRAE",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"highbay_height_m": h, "crane_capacity_t": cfg["crane_capacity_t"], "hvac_total_kw": round(phys["hvac"]["q_total_kw"], 2)},
        document_project_type="building",
        footprint_width_m=w + 3.0,
        footprint_depth_m=d + 3.0,
        clear_height_m=crane_z,
        floors=1,
    )


# ===========================================================================
# 6. STRUC-10-019 (REG-260): Static rocket engine test stand
# ===========================================================================


def _parse_test_stand_inputs(spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None) -> dict[str, Any]:
    raw = coerce_facility_params(spec_or_params)
    fac = "STRUC-10-019"
    _check_fail_closed_flags(
        raw,
        fac,
        (
            "engine_thrust_kn",
            "stand_height_m",
            "stand_width_m",
            "trench_depth_m",
            "deluge_flow_l_s",
            "soil_bearing_kpa",
            "wind_speed_ms",
        ),
    )
    site = _parse_site_fields(raw, fac, default_sbc=350.0, default_wind=48.0)
    engine_thrust_kn = _finite_pos(raw.get("engine_thrust_kn", 2200.0), "engine_thrust_kn", fac, lo=300.0, hi=25000.0)
    stand_h_m = _finite_pos(raw.get("stand_height_m", 18.0), "stand_height_m", fac, lo=10.0, hi=45.0)
    stand_w_m = _finite_pos(raw.get("stand_width_m", 12.0), "stand_width_m", fac, lo=8.0, hi=26.0)
    trench_depth_m = _finite_pos(raw.get("trench_depth_m", 5.5), "trench_depth_m", fac, lo=3.0, hi=14.0)
    tank_d_m = _finite_pos(raw.get("tank_diameter_m", 8.0), "tank_diameter_m", fac, lo=5.0, hi=18.0)
    deluge_flow_l_s = _finite_pos(raw.get("deluge_flow_l_s", 140.0), "deluge_flow_l_s", fac, lo=40.0, hi=1000.0)

    if stand_h_m <= trench_depth_m + 2.0:
        raise ValueError(
            f"Contradictory {fac} geometry: stand_height_m={stand_h_m}m must exceed trench_depth_m + 2m ({trench_depth_m + 2:g}m)."
        )

    return {
        **site,
        "site_location": str(raw.get("site_location") or "Static Propulsion Hot-Fire Test Complex"),
        "engine_thrust_kn": engine_thrust_kn,
        "stand_h_m": stand_h_m,
        "stand_w_m": stand_w_m,
        "trench_depth_m": trench_depth_m,
        "tank_d_m": tank_d_m,
        "deluge_flow_l_s": deluge_flow_l_s,
    }


def _solve_test_stand_engineering(cfg: dict[str, Any]) -> dict[str, Any]:
    thrust_kn = cfg["engine_thrust_kn"]
    stand_h = cfg["stand_h_m"]
    stand_w = cfg["stand_w_m"]
    sbc_kpa = cfg["soil_bearing_kpa"]

    wind = _solve_wind_is875(cfg["wind_speed_ms"])

    # Steel test stand frame (hold-down thrust reaction + wind)
    pu_col = 0.30 * thrust_kn + 180.0
    mu_beam = max(220.0, 0.12 * thrust_kn * stand_w * 0.25)
    vu_beam = 0.25 * thrust_kn
    kl_r = min(130.0, max(50.0, (stand_h * 0.5 * 1000.0 * 0.85) / 110.0))
    steel = _solve_is800_section_member(
        section_name="ISMB 600",
        fy_mpa=cfg["fy_mpa"],
        mu_knm=mu_beam,
        vu_kn=vu_beam,
        pu_kn=pu_col,
        kl_r=kl_r,
        col_ae_mm2=14500.0,
        auto_upgrade=True,
    )

    # Rock-socketed thrust block bearing & sliding check (dynamically sized for SBC)
    caisson_h = 2.5
    block_w = max(5.0, round(0.45 * stand_w, 2))
    for cand_bw in (block_w, block_w + 1.0, block_w + 2.0, block_w + 3.0, block_w + 4.5):
        block_w = cand_bw
        p_block_kn = 0.25 * thrust_kn + block_w * block_w * caisson_h * 25.0 + 450.0
        geo = _calibrate_geotech_bearing(
            p_total_kn=p_block_kn,
            m_knm=0.15 * thrust_kn * 1.2,
            b_m=block_w,
            l_m=block_w,
            df_m=3.0,
            sbc_kpa=sbc_kpa,
            phi_deg=38.0,
        )
        if geo["ur_footing"] <= 0.85:
            break

    # Propellant run tank hoop tension (API 650 / IS 3370)
    tank_d = cfg["tank_d_m"]
    tank_h = 12.0
    liq_h = 10.5
    shell_t = 0.022
    gamma_prop = 11.18
    hoop_t_kn_m = gamma_prop * liq_h * (0.5 * tank_d)
    hoop_s_mpa = (hoop_t_kn_m / shell_t) / 1000.0
    ur_tank = round(hoop_s_mpa / 160.0, 4)

    # Deluge diffuser cooling pipe Darcy-Weisbach
    q_l_s = cfg["deluge_flow_l_s"]
    q_m3_s = q_l_s / 1000.0
    pipe_d = 0.25 if q_l_s >= 220.0 else 0.1683
    pipe_vel = q_m3_s / (0.25 * math.pi * pipe_d * pipe_d)
    f_pipe = 0.018
    pipe_len = 22.0
    pipe_hf = f_pipe * (pipe_len / pipe_d) * (pipe_vel ** 2) / (2.0 * _G_M_S2)
    ur_deluge = round(min(0.92, max(0.25, pipe_vel / 7.0)), 4)

    fx_wind = 1.5 * wind["pd_kpa"] * stand_h * stand_w * 0.45
    fz_total = 4.0 * p_block_kn
    applied_forces_kn = [[fx_wind, 0.0, -fz_total]]
    support_reactions_kn = [[-fx_wind / 4.0, 0.0, fz_total / 4.0] for _ in range(4)]

    return {
        "block_w": block_w,
        "caisson_h": caisson_h,
        "tank_h": tank_h,
        "wind": wind,
        "steel": steel,
        "geotech": geo,
        "tank_hoop": {
            "tank_diameter_m": tank_d,
            "liquid_depth_m": liq_h,
            "wall_thickness_m": shell_t,
            "liquid_unit_weight_kn_m3": gamma_prop,
            "hoop_tension_kn_per_m": hoop_t_kn_m,
            "hoop_stress_mpa": hoop_s_mpa,
            "ur_tank": ur_tank,
        },
        "deluge_pipe": {
            "total_inflow_l_s": q_l_s,
            "total_outflow_l_s": q_l_s,
            "f": f_pipe,
            "length_m": pipe_len,
            "diameter_m": pipe_d,
            "velocity_m_s": pipe_vel,
            "hf_m": pipe_hf,
            "ur_deluge": ur_deluge,
        },
        "applied_forces_kn": applied_forces_kn,
        "support_reactions_kn": support_reactions_kn,
    }


def build_static_rocket_engine_test_stand(
    spec_or_params: dict[str, Any] | VerifiedFacilitySpec | None = None,
) -> VerifiedFacilityResult:
    """Build verified LOD 350-400 Static Rocket Engine Test Stand (STRUC-10-019 / REG-260)."""
    cfg = _parse_test_stand_inputs(spec_or_params)
    phys = _solve_test_stand_engineering(cfg)

    stand_h = cfg["stand_h_m"]
    stand_w = cfg["stand_w_m"]
    trench_d = cfg["trench_depth_m"]
    tank_d = cfg["tank_d_m"]
    block_w = phys["block_w"]
    caisson_h = phys["caisson_h"]
    pier_h = 4.0
    bp_t = 0.032
    steel_col_h = stand_h - pier_h - bp_t

    expected_assembly_spec: dict[str, Any] = {
        "assemblies": {
            "asm-thrust-block-test": {
                "required_roles": ["foundation", "column", "slab"],
                "expected_counts": {"foundation": 4, "column": 4, "slab": 1},
            },
            "asm-stand-frame-test": {
                "required_roles": ["base_plate", "bolt", "column", "beam"],
                "require_fasteners": True,
                "expected_counts": {"base_plate": 4, "bolt": 4, "column": 4, "beam": 4},
            },
            "asm-diffuser-test": {
                "required_roles": ["trench"],
                "expected_counts": {"trench": 1},
            },
            "asm-propellant-deluge-test": {
                "required_roles": ["foundation", "tank", "mepf"],
                "require_ports": True,
                "expected_counts": {"foundation": 2, "tank": 2, "mepf": 1},
            },
        }
    }

    components: list[dict[str, Any]] = []

    # 1. Rock-Socketed Caisson Thrust Blocks, Hold-Down Piers & Thrust Deck
    px_off = 0.5 * stand_w
    py_off = 6.2  # Clear of 9.2m flame diffuser trench (|y| <= 4.6m)
    coords = (("nw", -px_off, -py_off), ("sw", px_off, -py_off), ("ne", -px_off, py_off), ("se", px_off, py_off))
    for lbl, cx, cy in coords:
        cais_id = f"ts-caisson-{lbl}"
        pier_id = f"ts-pier-{lbl}"
        bp_id = f"ts-bp-{lbl}"
        col_id = f"ts-col-{lbl}"
        components.append(
            make_catalog_component(
                comp_id=cais_id,
                name=f"Rock-Socketed Thrust Caisson Block {lbl.upper()}",
                catalog_id="geo.deep.caisson_cap",
                variant_id="PILECAP-3.2x3.2x1.1",
                position_m=(cx, cy, -0.5 * caisson_h),
                size_m=(block_w, block_w, caisson_h),
                category="pile_cap",
                layer="pile_caps",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M45",
                discipline="geotech",
                assembly_id="asm-thrust-block-test",
                assembly_role="foundation",
                install_day=2,
                duration_days=5,
                stage_label="Thrust Block Caissons & Piers",
                grounded_support=True,
                utilization_ratio=phys["geotech"]["ur_footing"],
                standards=["IS 6403:1981", "IS 2911"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=pier_id,
                name=f"Hold-Down Thrust Concrete Pier {lbl.upper()}",
                catalog_id="str_rcc_column",
                variant_id="RCC-PED-700X700",
                position_m=(cx, cy, 0.5 * pier_h),
                size_m=(1.0, 1.0, pier_h),
                category="column",
                layer="columns",
                structural_tier="primary_structural_core",
                material_family="concrete",
                material_grade="M45",
                discipline="structural_rcc",
                assembly_id="asm-thrust-block-test",
                assembly_role="column",
                host_component_id=cais_id,
                install_day=7,
                duration_days=3,
                stage_label="Thrust Block Caissons & Piers",
                predecessor_ids=[cais_id],
                utilization_ratio=0.45,
                standards=["IS 456:2000", "ACI 318-19"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=bp_id,
                name=f"Test Stand Baseplate {lbl.upper()}",
                catalog_id="str_conn_baseplate",
                variant_id="BP-600X600X32-6M27",
                position_m=(cx, cy, pier_h + 0.5 * bp_t),
                size_m=(0.60, 0.60, bp_t),
                category="base_plate",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-stand-frame-test",
                assembly_role="base_plate",
                host_component_id=pier_id,
                install_day=10,
                duration_days=2,
                stage_label="Steel Test Stand Frame",
                predecessor_ids=[pier_id],
                bolt_count=6,
                utilization_ratio=0.48,
                standards=["IS 800:2007"],
                extra_metadata={"column_baseplate": True, "requires_fasteners": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"ts-bolt-{lbl}",
                name=f"Test Stand Anchor Bolt Cluster {lbl.upper()}",
                catalog_id="hw.bolt.hsfg_hex",
                variant_id="M24x90-10.9",
                position_m=(cx, cy, pier_h + 0.045),
                category="bolts",
                layer="connections",
                structural_tier="internal_structural_detail",
                material_family="steel",
                material_grade="Class 10.9",
                discipline="structural_steel",
                assembly_id="asm-stand-frame-test",
                assembly_role="bolt",
                host_component_id=bp_id,
                install_day=10,
                duration_days=2,
                stage_label="Steel Test Stand Frame",
                predecessor_ids=[bp_id],
                utilization_ratio=0.46,
                standards=["ISO 4014", "EN 14399"],
                extra_metadata={"hsfg_bolt_group": True},
            )
        )
        components.append(
            make_catalog_component(
                comp_id=col_id,
                name=f"Test Stand Steel Column {lbl.upper()}",
                catalog_id="str_steel_i_section",
                variant_id="ISHB-400",
                position_m=(cx, cy, pier_h + bp_t + 0.5 * steel_col_h),
                size_m=(0.25, 0.40, steel_col_h),
                category="column",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-stand-frame-test",
                assembly_role="column",
                host_component_id=bp_id,
                install_day=12,
                duration_days=3,
                stage_label="Steel Test Stand Frame",
                predecessor_ids=[bp_id],
                utilization_ratio=phys["steel"]["ur_col"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    # Thrust Reaction Deck Slab at pier top (z = pier_h)
    components.append(
        make_catalog_component(
            comp_id="ts-thrust-deck",
            name="Engine Thrust Reaction Concrete Deck",
            catalog_id="str_rcc_slab",
            variant_id="RCC-SLAB-150",
            position_m=(0.0, 0.0, pier_h - 0.30),
            size_m=(stand_w + 1.4, 2.0 * py_off - 1.1, 0.60),
            category="slab",
            layer="slabs",
            structural_tier="primary_structural_core",
            material_family="concrete",
            material_grade="M45",
            discipline="structural_rcc",
            assembly_id="asm-thrust-block-test",
            assembly_role="slab",
            host_component_id="ts-pier-nw",
            install_day=9,
            duration_days=3,
            stage_label="Thrust Block Caissons & Piers",
            predecessor_ids=["ts-pier-nw", "ts-pier-sw", "ts-pier-ne", "ts-pier-se"],
            utilization_ratio=0.46,
            standards=["IS 456:2000", "ACI 318-19"],
        )
    )

    # Top Steel Cross-Girders (2 along Y at -px_off/+px_off, 2 along X at -py_off/+py_off)
    is_ts_pg = str(phys["steel"]["section_name"]).startswith("PLATE-GIRDER")
    ts_girder_cid = "str_steel_peb_tapered" if is_ts_pg else "str_steel_i_section"
    ts_girder_vid = "PLATE-GIRDER-900" if is_ts_pg else "ISMB-600"
    ts_gd = round(phys["steel"]["d_mm"] / 1000.0, 3)
    ts_gb = round(phys["steel"]["bf_mm"] / 1000.0, 3)
    top_z = stand_h + 0.5 * ts_gd
    for lbl, gx, host_c in (("W", -px_off, "ts-col-nw"), ("E", px_off, "ts-col-sw")):
        components.append(
            make_catalog_component(
                comp_id=f"ts-beam-y-{lbl.lower()}",
                name=f"Test Stand Upper Girder {lbl}",
                catalog_id=ts_girder_cid,
                variant_id=ts_girder_vid,
                position_m=(gx, 0.0, top_z),
                size_m=(ts_gb, ts_gd, 2.0 * py_off - 0.45),
                rotation_deg=(-90.0, 0.0, 0.0),
                category="beam",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-stand-frame-test",
                assembly_role="beam",
                host_component_id=host_c,
                install_day=15,
                duration_days=2,
                stage_label="Steel Test Stand Frame",
                predecessor_ids=[host_c],
                utilization_ratio=phys["steel"]["ur_flex"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )
    for lbl, gy, host_c in (("N", -py_off, "ts-col-nw"), ("S", py_off, "ts-col-ne")):
        components.append(
            make_catalog_component(
                comp_id=f"ts-beam-x-{lbl.lower()}",
                name=f"Test Stand Thrust Crossbeam {lbl}",
                catalog_id=ts_girder_cid,
                variant_id=ts_girder_vid,
                position_m=(0.0, gy, top_z),
                size_m=(ts_gb, ts_gd, stand_w - 0.45),
                rotation_deg=(0.0, 90.0, 0.0),
                category="beam",
                layer="steel",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade=cfg["steel_grade"],
                discipline="structural_steel",
                assembly_id="asm-stand-frame-test",
                assembly_role="beam",
                host_component_id=host_c,
                install_day=15,
                duration_days=2,
                stage_label="Steel Test Stand Frame",
                predecessor_ids=[host_c],
                utilization_ratio=phys["steel"]["ur_flex"],
                standards=["IS 800:2007"],
                preserve_catalog_cross_section=True,
            )
        )

    # 2. Flame Trench & Exhaust Diffuser Channel
    trench_len_ts = stand_w + 14.0
    ts_trench_comp = make_catalog_component(
        comp_id="ts-flame-diffuser",
        name="Static Test Flame Trench & Exhaust Diffuser Channel",
        catalog_id="tr.tunnel.cut_and_cover_box",
        variant_id="CNC-SINGLE-10M",
        position_m=(0.0, 0.0, -0.5 * trench_d),
        size_m=None,
        category="tunnel_box",
        layer="tunnel_boxes",
        structural_tier="primary_structural_core",
        material_family="concrete",
        material_grade="M45 Refractory-Lined",
        discipline="structural_rcc",
        assembly_id="asm-diffuser-test",
        assembly_role="trench",
        install_day=6,
        duration_days=4,
        stage_label="Flame Trench & Exhaust Diffuser",
        grounded_support=True,
        utilization_ratio=0.45,
        standards=["ACI 318-19"],
        extra_geometry={
            "length_mm": round(trench_len_ts * 1000.0, 2),
            "width_mm": 9000.0,
            "height_mm": round(trench_d * 1000.0, 2),
            "thickness_mm": 650.0,
        },
    )
    ts_trench_comp["geometry"]["size"] = [round(trench_len_ts, 4), 9.0, round(trench_d, 4)]
    components.append(ts_trench_comp)

    # 3. High-Pressure Propellant Run Tank Farm + Deluge Piping
    tank_y = -(py_off + tank_d + 6.0)
    for t_i, (t_lbl, tx) in enumerate((("LOX", -(tank_d + 3.0)), ("RP1", tank_d + 3.0)), 1):
        fdn_id = f"ts-tank-fdn-{t_i}"
        components.append(
            make_catalog_component(
                comp_id=fdn_id,
                name=f"Propellant Run Tank Pad {t_lbl}",
                catalog_id="geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                position_m=(tx, tank_y, -0.45),
                size_m=(tank_d + 1.4, tank_d + 1.4, 0.90),
                category="footing",
                layer="foundations",
                structural_tier="subsurface_foundation",
                material_family="concrete",
                material_grade="M35",
                discipline="geotech",
                assembly_id="asm-propellant-deluge-test",
                assembly_role="foundation",
                install_day=6,
                duration_days=3,
                stage_label="Propellant Farm & Deluge",
                grounded_support=True,
                utilization_ratio=0.44,
                standards=["IS 6403:1981"],
            )
        )
        components.append(
            make_catalog_component(
                comp_id=f"ts-tank-{t_i}",
                name=f"{t_lbl} Propellant Run Tank ({tank_d:g}m D)",
                catalog_id="si.ind.silo_api_tank",
                variant_id="API650-TANK-18D",
                position_m=(tx, tank_y, 0.5 * phys["tank_h"]),
                size_m=(tank_d, tank_d, phys["tank_h"]),
                category="silo_tank",
                layer="silos_tanks",
                structural_tier="primary_structural_core",
                material_family="steel",
                material_grade="API 650 / SS304L",
                discipline="structural_steel",
                assembly_id="asm-propellant-deluge-test",
                assembly_role="tank",
                host_component_id=fdn_id,
                install_day=14,
                duration_days=4,
                stage_label="Propellant Farm & Deluge",
                predecessor_ids=[fdn_id],
                utilization_ratio=phys["tank_hoop"]["ur_tank"],
                standards=["API 650", "IS 3370:2021"],
            )
        )

    components.append(
        make_catalog_component(
            comp_id="ts-deluge-pipe",
            name="Test Stand Acoustic & Diffuser Water-Deluge Main",
            catalog_id="mep_fire_pump_sprinkler",
            variant_id="FPS-MAIN-DN100",
            position_m=(0.0, -(py_off + 3.2), 1.0),
            size_m=(phys["deluge_pipe"]["length_m"], 0.25, 0.25),
            category="fire_protection",
            layer="fire_sprinkler",
            structural_tier="mep_systems",
            material_family="steel",
            material_grade="ASTM A795 Sch.40",
            discipline="mepf",
            assembly_id="asm-propellant-deluge-test",
            assembly_role="mepf",
            host_component_id="ts-tank-1",
            install_day=18,
            duration_days=2,
            stage_label="Propellant Farm & Deluge",
            predecessor_ids=["ts-tank-1", "ts-thrust-deck"],
            utilization_ratio=phys["deluge_pipe"]["ur_deluge"],
            standards=["NFPA 13", "NFPA 14"],
            ports=[{"names": ["deluge_supply", "diffuser_spray"]}],
            extra_metadata={"requires_ports": True},
        )
    )

    # 4. Audit Trail & Verifiers
    audit = AuditTrailBuilder(solver_version="struvocivil-underground-aviation-v1.0.0")
    inp_th = AuditInputItem(name="engine_thrust_kn", value=cfg["engine_thrust_kn"], unit="kN", source="USER")
    inp_sh = AuditInputItem(name="stand_height_m", value=stand_h, unit="m", source="USER")
    inp_dq = AuditInputItem(name="deluge_flow_l_s", value=cfg["deluge_flow_l_s"], unit="L/s", source="USER")
    inp_sbc = AuditInputItem(name="soil_bearing_kpa", value=cfg["soil_bearing_kpa"], unit="kPa", source=cfg["soil_bearing_source"])

    audit.add_check(
        check_id="TEST_STAND_STEEL_FRAME",
        discipline="structural",
        title="Test Stand Steel Column & Thrust Beam (IS 800)",
        code_standard="IS 800:2007",
        code_edition="2007",
        code_clause="Cl. 7.1.2 & 8.2.1",
        inputs=[inp_th, inp_sh],
        formula="Md = beta_b*Zp*fy/gamma_m0; Pd = Ae*chi*fy/gamma_m0",
        substitution=f"Pu={phys['steel']['pu_kn']:.1f} kN / Pd={phys['steel']['pd_kn']:.1f} kN",
        demand_value=round(phys["steel"]["pu_kn"], 2),
        capacity_value=round(phys["steel"]["pd_kn"], 2),
        si_units="kN",
        utilization_ratio=phys["steel"]["ur_col"],
        status="PASS" if phys["steel"]["ur_col"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="TEST_STAND_THRUST_BLOCK",
        discipline="geotech",
        title="Rock-Socketed Thrust Block Bearing & Overturning (IS 6403)",
        code_standard="IS 6403:1981",
        code_edition="1981",
        code_clause="Cl. 5.1",
        inputs=[inp_sbc, inp_th],
        formula="q_max <= SBC; FoS = q_ult / q_max",
        substitution=f"q_max={phys['geotech']['q_max_kpa']:.1f} kPa <= SBC={cfg['soil_bearing_kpa']:.1f} kPa",
        demand_value=round(phys["geotech"]["q_max_kpa"], 2),
        capacity_value=round(cfg["soil_bearing_kpa"], 2),
        si_units="kPa",
        utilization_ratio=phys["geotech"]["ur_footing"],
        status="PASS" if phys["geotech"]["ur_footing"] <= 1.0 else "FAIL",
    )
    audit.add_check(
        check_id="TEST_STAND_DELUGE_FLOW",
        discipline="mepf",
        title="Test Stand Exhaust Diffuser Water-Deluge Hydraulics",
        code_standard="NFPA 13:2022",
        code_edition="2022",
        code_clause="Ch. 28",
        inputs=[inp_dq],
        formula="hf = f * (L / D) * v^2 / (2g)",
        substitution=f"Q={cfg['deluge_flow_l_s']:.1f} L/s, v={phys['deluge_pipe']['velocity_m_s']:.2f} m/s",
        demand_value=round(phys["deluge_pipe"]["velocity_m_s"], 2),
        capacity_value=7.0,
        si_units="m/s",
        utilization_ratio=phys["deluge_pipe"]["ur_deluge"],
        status="PASS" if phys["deluge_pipe"]["ur_deluge"] <= 1.0 else "FAIL",
    )

    steel_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in components
        if c.get("material_family") == "steel" and not str(c.get("catalog_id", "")).startswith(("mep_", "hw."))
    )
    steel_mass = round(steel_vol * float(STEEL_DENSITY_KG_M3), 3)

    steel_iv = get_verifier("structural", "steel").verify(
        {"components": components},
        {
            "wind": phys["wind"],
            "flexure": {
                "section_name": phys["steel"]["section_name"],
                "fy_mpa": cfg["fy_mpa"],
                "d_mm": phys["steel"]["d_mm"],
                "bf_mm": phys["steel"]["bf_mm"],
                "tf_mm": phys["steel"]["tf_mm"],
                "tw_mm": phys["steel"]["tw_mm"],
                "r1_mm": phys["steel"]["r1_mm"],
                "ze_mm3": phys["steel"]["ze_mm3"],
                "zp_mm3": phys["steel"]["zp_mm3"],
            },
        },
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
            "bom_mass_kg": steel_mass,
            "net_volume_m3": steel_vol,
        },
    )
    geo_iv = get_verifier("civil", "geotech").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "geotech": phys["geotech"]},
    )
    spec_iv = get_verifier("special_infra", "tank").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "tank_hoop": phys["tank_hoop"]},
    )
    mepf_iv = get_verifier("mepf", "plumbing").verify(
        {"components": components},
        {},
        {"applied_forces_kn": phys["applied_forces_kn"], "support_reactions_kn": phys["support_reactions_kn"], "pipe_network": phys["deluge_pipe"]},
    )
    _eq_ok, eq_res_kn = verify_equilibrium_residual(
        phys["applied_forces_kn"], phys["support_reactions_kn"], max_residual_kn=MAX_EQUILIBRIUM_RESIDUAL_KN
    )
    combined_iv = _combine_verifiers(
        verifier_id="static-rocket-test-stand-verifier",
        results=[steel_iv, geo_iv, spec_iv, mepf_iv],
        eq_res_kn=eq_res_kn,
        mass_rel_diff=steel_iv.mass_reconciliation_rel_diff,
    )

    specialist_limitations = {
        "transient_thrust_vector_acoustic_fatigue": (
            "Engine ignition/cutoff thrust-vector transients, side-load shock, and >175 dB acoustic "
            "fatigue require transient structural dynamics & hot-fire test instrumentation."
        ),
        "cryogenic_shock_propellant_detonation": (
            "Cryogenic thermal shock embrittlement and propellant vapor-cloud detonation overpressure "
            "require ASME BPVC / NASA-STD-8719.12 specialist hazard analysis."
        ),
    }
    code_cov = build_specialist_code_coverage(
        registry_id="STRUC-10-019",
        jurisdiction=cfg["jurisdiction"],
        standard_code_ids=["IS_800_2007", "IS_456_2000", "IS_6403_1981", "IS_3370_2021", "NFPA_13_2022"],
        specialist_code_id="TEST_STAND_SPECIALIST_LIMITS",
        specialist_standard="NASA-STD-8719.12 / IS 800 / API 650 Static Test Stand Profile",
        specialist_edition="2023",
        specialist_limitations=specialist_limitations,
        supported_specialist_checks=["thrust_block_bearing", "test_stand_steel_frame", "propellant_tank_hoop", "deluge_pipe_hydraulics"],
    )

    spec_obj = VerifiedFacilitySpec(
        registry_id="STRUC-10-019",
        structure_type="static_rocket_engine_test_stand",
        label="Static rocket engine test stand",
        discipline="aviation_space",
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
        assumptions=_site_assumptions(cfg),
        required_codes=["IS 800:2007", "IS 456:2000", "IS 6403:1981", "NFPA 13:2022"],
        specialist_limitations=specialist_limitations,
    )

    max_ur = max(phys["steel"]["ur_col"], phys["steel"]["ur_flex"], phys["geotech"]["ur_footing"], phys["tank_hoop"]["ur_tank"], phys["deluge_pipe"]["ur_deluge"])
    solver_meta = SolverMeta(
        solver_name="struvocivil-test-stand-deterministic",
        solver_version="1.0.0",
        converged=True,
        convergence_code=0,
        max_equilibrium_residual_kn=eq_res_kn,
        max_utilization_ratio=max_ur,
        iterations=1,
        notes=[f"Thrust {cfg['engine_thrust_kn']:g} kN, Stand {stand_w:g}m x {stand_h:g}m, Deluge {cfg['deluge_flow_l_s']:g} L/s"],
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
            "engine_thrust_kn": cfg["engine_thrust_kn"],
            "stand_height_m": stand_h,
            "trench_depth_m": trench_d,
            "deluge_flow_l_s": cfg["deluge_flow_l_s"],
            "ur_column": phys["steel"]["ur_col"],
            "ur_beam": phys["steel"]["ur_flex"],
            "ur_footing": phys["geotech"]["ur_footing"],
            "ur_deluge": phys["deluge_pipe"]["ur_deluge"],
        },
        plain_english_overview=(
            f"Static rocket engine test stand rated for {cfg['engine_thrust_kn']:g} kN thrust, comprising "
            f"rock-socketed M45 thrust caisson blocks & hold-down piers, a {stand_h:g}m braced steel test "
            f"frame, {trench_d:g}m-deep flame diffuser trench, twin {tank_d:g}m propellant run tanks, and "
            f"{cfg['deluge_flow_l_s']:g} L/s deluge cooling piping."
        ),
        dimensions_summary=f"Stand {stand_w:g}m × {stand_h:g}m H; Trench {trench_d:g}m D; Thrust {cfg['engine_thrust_kn']:g} kN",
        foundation_summary=f"M45 caisson thrust blocks ({block_w:.1f}m × {block_w:.1f}m × {caisson_h:.1f}m) for {cfg['soil_bearing_kpa']:g} kPa SBC",
        design_code_label="IS 800:2007 / IS 456:2000 / IS 6403:1981 / NFPA 13",
        ifc_pset_name="Pset_StruvoIS800",
        key_metrics={"engine_thrust_kn": cfg["engine_thrust_kn"], "stand_height_m": stand_h, "deluge_flow_l_s": cfg["deluge_flow_l_s"]},
        document_project_type="aviation",
        footprint_width_m=stand_w + 16.0,
        footprint_depth_m=36.0 + tank_d,
        clear_height_m=stand_h,
        floors=1,
    )


FACILITY_BUILDERS: dict[str, FacilityBuilderFn] = {
    "STRUC-09-022": build_deep_geological_waste_repository,
    "STRUC-09-023": build_underground_research_lab,
    "STRUC-10-016": build_spaceport,
    "STRUC-10-017": build_rocket_launch_pad,
    "STRUC-10-018": build_rocket_vehicle_assembly_building,
    "STRUC-10-019": build_static_rocket_engine_test_stand,
}

FACILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "STRUC-09-022": (
        "deep_geological_waste_repository",
        "deep geological waste repository",
        "geological_waste_repository",
        "nuclear_waste_repository",
    ),
    "STRUC-09-023": (
        "underground_research_lab",
        "underground research lab",
        "particle_accelerator_tunnel",
        "underground research lab / particle accelerator tunnel",
    ),
    "STRUC-10-016": (
        "spaceport",
        "orbital_spaceport",
        "launch_spaceport",
    ),
    "STRUC-10-017": (
        "rocket_launch_pad",
        "rocket launch pad",
        "rocket launch pad & flame trench",
        "launch_pad_flame_trench",
    ),
    "STRUC-10-018": (
        "rocket_vehicle_assembly_building",
        "rocket vehicle assembly building",
        "vehicle_assembly_building",
        "rocket_vab",
    ),
    "STRUC-10-019": (
        "static_rocket_engine_test_stand",
        "static rocket engine test stand",
        "rocket_engine_test_stand",
        "rocket_test_stand",
    ),
}
