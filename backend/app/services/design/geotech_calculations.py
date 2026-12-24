"""Project-Specific Geotechnical Calculation Adapters & Evidence Audit (Plan 03 §3.5).

Provides deterministic, benchmarked geotechnical calculation modules:
  1. Evidence completeness auditor (`audit_geotech_evidence`)
  2. Shallow foundation bearing capacity (Meyerhof 1963 / IS 6403 w/ groundwater table factors)
  3. 1D layered elastic settlement + rigid footing contact pressures
  4. Single pile & group axial static capacity (alpha + effective stress + end bearing)
  5. Retaining wall Rankine lateral earth pressure, groundwater thrust, sliding & overturning stability

Missing soil, borehole, or groundwater evidence is always reported explicitly (`missing_evidence`),
leaving automated foundation proposals flagged as `preliminary_unvalidated` until site inputs are verified.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import (
    GAMMA_WATER_KN_M3,
    RCC_UNIT_WEIGHT_KN_M3,
    meyerhof_bearing_factors,
)
from app.services.design.terrain_geotech import SoilStratum


class GeotechProfileInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    strata: list[SoilStratum] = Field(default_factory=list)
    groundwater_depth_m: float | None = Field(default=None, ge=0.0, le=200.0)
    borehole_verified: bool = False
    lab_strength_verified: bool = False
    groundwater_verified: bool = False
    crs: str | None = None
    vertical_datum: str | None = None


class ShallowBearingRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    profile: GeotechProfileInput = Field(default_factory=GeotechProfileInput)
    width_m: float = Field(default=2.0, gt=0.1, le=40.0)
    length_m: float = Field(default=2.0, gt=0.1, le=60.0)
    embedment_m: float = Field(default=1.5, ge=0.0, le=15.0)
    vertical_load_kn: float = Field(default=1200.0, gt=0.0)
    moment_x_knm: float = 0.0
    moment_y_knm: float = 0.0
    factor_of_safety: float = Field(default=2.5, ge=1.2, le=6.0)
    bearing_method: Literal["meyerhof_1963", "is6403_vesic"] = "meyerhof_1963"


class PileCapacityRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    profile: GeotechProfileInput = Field(default_factory=GeotechProfileInput)
    diameter_m: float = Field(default=0.6, gt=0.1, le=5.0)
    length_m: float = Field(default=15.0, gt=1.0, le=80.0)
    applied_load_kn: float = Field(default=1000.0, gt=0.0)
    factor_of_safety: float = Field(default=2.5, ge=1.5, le=6.0)


class RetainingStabilityRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    profile: GeotechProfileInput = Field(default_factory=GeotechProfileInput)
    wall_height_m: float = Field(default=4.5, gt=0.5, le=25.0)
    base_width_m: float = Field(default=2.8, gt=0.4, le=15.0)
    stem_thickness_m: float = Field(default=0.4, gt=0.15, le=4.0)
    base_thickness_m: float = Field(default=0.5, gt=0.15, le=3.0)
    surcharge_kpa: float = Field(default=10.0, ge=0.0, le=200.0)
    base_friction_deg: float | None = Field(default=None, ge=10.0, le=45.0)
    allowable_bearing_kpa: float = Field(default=200.0, gt=10.0, le=5000.0)


def audit_geotech_evidence(profile: GeotechProfileInput) -> list[str]:
    """Identify missing project-specific geotechnical evidence."""
    missing: list[str] = []
    if not profile.strata:
        missing.append("Missing site borehole stratigraphy / soil layer properties (using unverified defaults)")
    if not profile.borehole_verified:
        missing.append("Borehole exploration log not site-verified")
    if not profile.lab_strength_verified:
        missing.append("Soil shear strength (c, phi, cu) / modulus (Es) laboratory test evidence missing")
    if not profile.groundwater_verified or profile.groundwater_depth_m is None:
        missing.append("Observed seasonal groundwater table depth missing")
    if not profile.crs or not profile.vertical_datum:
        missing.append("Coordinate reference system (CRS) or vertical datum not declared")
    return missing


def _bearing_factors_meyerhof(
    phi_deg: float,
    method: Literal["meyerhof_1963", "is6403_vesic"] = "meyerhof_1963",
) -> tuple[float, float, float]:
    phi_clamped = max(0.0, min(48.0, float(phi_deg)))
    factors = meyerhof_bearing_factors(phi_clamped)
    nc = factors["Nc"]
    nq = factors["Nq"]
    if phi_clamped <= 1e-6:
        return (nc, nq, 0.0)
    if method == "is6403_vesic":
        ngamma = factors["Ngamma"]
    else:
        phi_rad = math.radians(phi_clamped)
        ngamma = (nq - 1.0) * math.tan(1.4 * phi_rad)
    return (nc, nq, ngamma)


def compute_shallow_bearing_settlement(req: ShallowBearingRequest) -> dict[str, Any]:
    """Compute Meyerhof shallow bearing capacity w/ groundwater, 2:1 layered settlement, & contact pressures."""
    missing = audit_geotech_evidence(req.profile)
    strata = req.profile.strata or [
        SoilStratum(name="Unverified Default Clay/Sand", soil_type="Assumed", thickness_m=15.0, gamma_kn_m3=18.5, gamma_sat_kn_m3=20.0, cohesion_kpa=15.0, phi_deg=28.0, es_kpa=25000.0)
    ]
    top = strata[0]
    B = min(req.width_m, req.length_m)
    L = max(req.width_m, req.length_m)
    Df = req.embedment_m

    nc, nq, ng = _bearing_factors_meyerhof(top.phi_deg, method=req.bearing_method)
    kp_factor = math.tan(math.radians(45.0 + top.phi_deg * 0.5)) ** 2
    # Meyerhof (1963) shape & depth factors
    sc = 1.0 + 0.2 * kp_factor * (B / L)
    sq = 1.0 if top.phi_deg < 10.0 else 1.0 + 0.1 * kp_factor * (B / L)
    sg = sq
    dc = 1.0 + 0.2 * math.sqrt(kp_factor) * (Df / B)
    dq = 1.0 if top.phi_deg < 10.0 else 1.0 + 0.1 * math.sqrt(kp_factor) * (Df / B)
    dg = dq

    # Groundwater correction factors Rw (overburden zone) and Rw' (wedge below base)
    dw = req.profile.groundwater_depth_m if req.profile.groundwater_depth_m is not None else 100.0
    if dw <= 0.0:
        rw = 0.5
        rw_prime = 0.5
    elif dw < Df:
        rw = 0.5 * (1.0 + dw / max(1e-6, Df))
        rw_prime = 0.5
    elif dw < Df + B:
        rw = 1.0
        rw_prime = 0.5 * (1.0 + (dw - Df) / max(1e-6, B))
    else:
        rw = 1.0
        rw_prime = 1.0

    gamma_eff_base = top.gamma_kn_m3
    q_overburden = gamma_eff_base * Df * rw
    q_ult_gross = top.cohesion_kpa * nc * sc * dc + q_overburden * nq * sq * dq + 0.5 * gamma_eff_base * B * ng * sg * dg * rw_prime
    q_net_ult = max(0.0, q_ult_gross - q_overburden)
    q_allow_gross = q_overburden + (q_net_ult / req.factor_of_safety)

    # Rigid base contact pressures & kern check
    area = req.width_m * req.length_m
    q_avg = req.vertical_load_kn / area
    ex = abs(req.moment_y_knm) / req.vertical_load_kn
    ey = abs(req.moment_x_knm) / req.vertical_load_kn
    ecc_ratio = (ex / req.width_m) + (ey / req.length_m)
    q_max = q_avg * (1.0 + 6.0 * ex / req.width_m + 6.0 * ey / req.length_m)
    q_min = q_avg * (1.0 - 6.0 * ex / req.width_m - 6.0 * ey / req.length_m)

    # 2:1 stress dispersion layered settlement down to influence depth 2B below base
    z_limit = 2.0 * B
    z_cursor = 0.0
    settlement_m = 0.0
    cum_top = 0.0
    for layer in strata:
        layer_bot = cum_top + layer.thickness_m
        overlap_top = max(Df, cum_top)
        overlap_bot = min(Df + z_limit, layer_bot)
        if overlap_bot > overlap_top:
            h_seg = overlap_bot - overlap_top
            z_mid = ((overlap_top + overlap_bot) * 0.5) - Df
            delta_sigma = q_avg * (B * L) / ((B + z_mid) * (L + z_mid))
            settlement_m += (delta_sigma * h_seg) / layer.es_kpa
        z_cursor += layer.thickness_m
        cum_top = layer_bot
        if cum_top >= Df + z_limit:
            break

    settlement_mm = round(settlement_m * 1000.0, 2)
    bearing_fos = q_net_ult / max(1e-6, q_max - q_overburden) if q_max > q_overburden else 99.0

    return {
        "method": "Meyerhof (1963) / IS 6403 Bearing + 2:1 Layered Elastic Settlement",
        "preliminary_unvalidated": bool(missing),
        "engineering_status": "preliminary_unvalidated" if missing else "validated_preliminary_check",
        "missing_evidence": missing,
        "factors": {
            "Nc": round(nc, 3),
            "Nq": round(nq, 3),
            "Ngamma": round(ng, 3),
            "Rw": round(rw, 3),
            "Rw_prime": round(rw_prime, 3),
        },
        "ultimate_gross_kpa": round(q_ult_gross, 2),
        "allowable_gross_kpa": round(q_allow_gross, 2),
        "contact_pressure_max_kpa": round(q_max, 2),
        "contact_pressure_min_kpa": round(q_min, 2),
        "uplift_detected": q_min < 0.0 or ecc_ratio > 1.0 / 6.0,
        "bearing_fos": round(bearing_fos, 2),
        "settlement_mm": settlement_mm,
        "bearing_passed": q_max <= q_allow_gross,
        "settlement_passed": settlement_mm <= 50.0,
    }


def compute_pile_capacity(req: PileCapacityRequest) -> dict[str, Any]:
    """Compute static axial shaft + tip capacity of a single pile across borehole strata & water table."""
    missing = audit_geotech_evidence(req.profile)
    strata = req.profile.strata or [
        SoilStratum(name="Unverified Clay", soil_type="Clay", thickness_m=8.0, gamma_kn_m3=18.5, gamma_sat_kn_m3=19.8, cohesion_kpa=45.0, phi_deg=0.0, es_kpa=20000.0),
        SoilStratum(name="Unverified Sand", soil_type="Sand", thickness_m=15.0, gamma_kn_m3=19.5, gamma_sat_kn_m3=21.0, cohesion_kpa=0.0, phi_deg=34.0, es_kpa=60000.0),
    ]
    d = req.diameter_m
    perim = math.pi * d
    area_tip = math.pi * (d * 0.5) ** 2
    dw = req.profile.groundwater_depth_m if req.profile.groundwater_depth_m is not None else 100.0
    gamma_w = GAMMA_WATER_KN_M3

    shaft_kn = 0.0
    sigma_v_eff = 0.0
    depth_cur = 0.0
    tip_layer = strata[-1]

    for layer in strata:
        if depth_cur >= req.length_m:
            break
        l_end = min(req.length_m, depth_cur + layer.thickness_m)
        dz = l_end - depth_cur
        z_mid = (depth_cur + l_end) * 0.5
        gamma_mid = (layer.gamma_sat_kn_m3 - gamma_w) if z_mid >= dw else layer.gamma_kn_m3
        sigma_mid = sigma_v_eff + gamma_mid * (dz * 0.5)
        sigma_v_eff += gamma_mid * dz

        if layer.phi_deg <= 5.0:
            # Undrained alpha method (alpha ~ 0.55 for firm clays)
            alpha = 0.65 if layer.cohesion_kpa <= 40.0 else (0.45 if layer.cohesion_kpa >= 100.0 else 0.55)
            fs = alpha * layer.cohesion_kpa
        else:
            # Effective-stress beta method (K_s * tan(delta), K_s=1.0, delta=0.75*phi)
            delta = math.radians(0.75 * layer.phi_deg)
            fs = 1.0 * min(sigma_mid, 20.0 * d) * math.tan(delta)

        shaft_kn += perim * dz * fs
        tip_layer = layer
        depth_cur = l_end

    if tip_layer.phi_deg <= 5.0:
        qb_kpa = 9.0 * tip_layer.cohesion_kpa
    else:
        nq = meyerhof_bearing_factors(max(0.0, min(48.0, tip_layer.phi_deg)))["Nq"]
        qb_kpa = min(11000.0, sigma_v_eff * nq)
    tip_kn = area_tip * qb_kpa
    q_ult_kn = shaft_kn + tip_kn
    q_allow_kn = q_ult_kn / req.factor_of_safety

    return {
        "method": "IS 2911 / FHWA Static Alpha-Beta Axial Pile Capacity",
        "preliminary_unvalidated": bool(missing),
        "engineering_status": "preliminary_unvalidated" if missing else "validated_preliminary_check",
        "missing_evidence": missing,
        "shaft_resistance_kn": round(shaft_kn, 2),
        "tip_resistance_kn": round(tip_kn, 2),
        "ultimate_capacity_kn": round(q_ult_kn, 2),
        "allowable_capacity_kn": round(q_allow_kn, 2),
        "applied_load_kn": round(req.applied_load_kn, 2),
        "factor_of_safety": round(q_ult_kn / max(1e-6, req.applied_load_kn), 2),
        "passed": req.applied_load_kn <= q_allow_kn,
    }


def compute_retaining_stability(req: RetainingStabilityRequest) -> dict[str, Any]:
    """Compute Rankine lateral earth pressure, hydrostatic water thrust, sliding & overturning stability."""
    missing = audit_geotech_evidence(req.profile)
    backfill = req.profile.strata[0] if req.profile.strata else SoilStratum(
        name="Unverified Backfill", soil_type="Granular", thickness_m=10.0, gamma_kn_m3=19.0, gamma_sat_kn_m3=20.5, cohesion_kpa=0.0, phi_deg=30.0
    )
    H = req.wall_height_m
    B = req.base_width_m
    phi_rad = math.radians(backfill.phi_deg)
    ka = math.tan(math.radians(45.0) - phi_rad * 0.5) ** 2
    gamma_w = GAMMA_WATER_KN_M3

    dw = req.profile.groundwater_depth_m if req.profile.groundwater_depth_m is not None else H + 10.0
    hw = max(0.0, H - dw)
    h_dry = H - hw

    # Lateral driving forces (per metre run of wall)
    p_surcharge = ka * req.surcharge_kpa * H
    p_soil_dry = 0.5 * ka * backfill.gamma_kn_m3 * (h_dry ** 2)
    sigma_h_top_wet = ka * backfill.gamma_kn_m3 * h_dry
    gamma_sub = max(5.0, backfill.gamma_sat_kn_m3 - gamma_w)
    sigma_h_bot_wet = sigma_h_top_wet + ka * gamma_sub * hw
    p_soil_wet = 0.5 * (sigma_h_top_wet + sigma_h_bot_wet) * hw if hw > 0 else 0.0
    p_water = 0.5 * gamma_w * (hw ** 2)

    total_driving_kn_m = p_surcharge + p_soil_dry + p_soil_wet + p_water
    # Overturning moments about toe (per m)
    m_overturning_knm_m = (
        p_surcharge * (H * 0.5)
        + p_soil_dry * (hw + h_dry / 3.0)
        + (sigma_h_top_wet * hw * (hw * 0.5) + 0.5 * (sigma_h_bot_wet - sigma_h_top_wet) * hw * (hw / 3.0) if hw > 0 else 0.0)
        + p_water * (hw / 3.0)
    )

    # Stabilizing weights (1m strip): concrete stem + base slab + soil over heel
    toe_w = min(B * 0.3, 0.7)
    heel_w = max(0.2, B - toe_w - req.stem_thickness_m)
    w_base = B * req.base_thickness_m * RCC_UNIT_WEIGHT_KN_M3
    w_stem = req.stem_thickness_m * max(0.1, H - req.base_thickness_m) * RCC_UNIT_WEIGHT_KN_M3
    w_soil_heel = heel_w * max(0.1, H - req.base_thickness_m) * backfill.gamma_kn_m3

    total_vertical_kn_m = w_base + w_stem + w_soil_heel
    m_stabilizing_knm_m = (
        w_base * (B * 0.5)
        + w_stem * (toe_w + req.stem_thickness_m * 0.5)
        + w_soil_heel * (toe_w + req.stem_thickness_m + heel_w * 0.5)
    )

    delta_base = math.radians(req.base_friction_deg if req.base_friction_deg is not None else min(backfill.phi_deg, 26.0))
    resisting_slide_kn_m = total_vertical_kn_m * math.tan(delta_base)
    fos_sliding = resisting_slide_kn_m / max(1e-6, total_driving_kn_m)
    fos_overturning = m_stabilizing_knm_m / max(1e-6, m_overturning_knm_m)

    x_res = (m_stabilizing_knm_m - m_overturning_knm_m) / max(1e-6, total_vertical_kn_m)
    ecc = abs(B * 0.5 - x_res)
    q_toe = (total_vertical_kn_m / B) * (1.0 + 6.0 * ecc / B)

    return {
        "method": "Rankine Lateral Earth Pressure + Hydrostatic Thrust & Gravity Equilibrium",
        "preliminary_unvalidated": bool(missing),
        "engineering_status": "preliminary_unvalidated" if missing else "validated_preliminary_check",
        "missing_evidence": missing,
        "Ka": round(ka, 4),
        "total_driving_thrust_kn_per_m": round(total_driving_kn_m, 2),
        "hydrostatic_thrust_kn_per_m": round(p_water, 2),
        "fos_sliding": round(fos_sliding, 2),
        "fos_overturning": round(fos_overturning, 2),
        "toe_bearing_kpa": round(q_toe, 2),
        "allowable_bearing_kpa": round(req.allowable_bearing_kpa, 2),
        "passed": fos_sliding >= 1.5 and fos_overturning >= 2.0 and q_toe <= req.allowable_bearing_kpa,
    }
