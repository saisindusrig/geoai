"""Hydraulic, Marine, Tank/Silo & Wind/Tower Engineering Calculations (Plan 08 §8.1-8.5)."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, Field


class GravityDamStabilityRequest(BaseModel):
    dam_height_m: float = Field(default=30.0, gt=2.0)
    water_depth_m: float = Field(default=27.0, gt=0.5)
    crest_width_m: float = Field(default=5.0, gt=0.5)
    base_width_m: float = Field(default=22.0, gt=2.0)
    concrete_gamma_kn_m3: float = Field(default=24.0, gt=15.0)
    water_gamma_kn_m3: float = Field(default=9.81, gt=5.0)
    friction_coeff: float = Field(default=0.70, gt=0.2)
    base_cohesion_kpa: float = Field(default=150.0, ge=0.0)
    uplift_factor: float = Field(default=1.0, ge=0.0, le=1.0)


def calculate_gravity_dam_stability(req: GravityDamStabilityRequest) -> dict[str, Any]:
    """USACE EM 1110-2-2200 / IS 6512 2D gravity dam stability per meter length."""
    H_dam = req.dam_height_m
    H_w = min(req.dam_height_m, req.water_depth_m)
    B = max(req.crest_width_m, req.base_width_m)
    b_top = req.crest_width_m
    b_slope = max(0.0, B - b_top)

    # Vertical self-weight about downstream toe (x = 0 at heel, x = B at toe)
    w_rect = b_top * H_dam * req.concrete_gamma_kn_m3
    x_rect = B - 0.5 * b_top  # lever arm from toe

    w_tri = 0.5 * b_slope * H_dam * req.concrete_gamma_kn_m3
    x_tri = (2.0 / 3.0) * b_slope if b_slope > 0 else 0.0  # lever arm from toe

    W_total = w_rect + w_tri
    M_stab_weight = w_rect * x_rect + w_tri * x_tri

    # Full triangular uplift (1 at heel -> 0 at toe), scaled by uplift_factor
    U = 0.5 * req.water_gamma_kn_m3 * H_w * B * req.uplift_factor
    x_u = (2.0 / 3.0) * B
    M_ot_uplift = U * x_u

    # Horizontal hydrostatic thrust
    P_h = 0.5 * req.water_gamma_kn_m3 * (H_w**2)
    y_h = H_w / 3.0
    M_ot_hydro = P_h * y_h

    sum_V = W_total - U
    sum_M_ot = M_ot_hydro + M_ot_uplift
    fs_overturning = M_stab_weight / max(1e-6, sum_M_ot)
    shear_resistance = max(0.0, sum_V) * req.friction_coeff + req.base_cohesion_kpa * B
    fs_sliding = shear_resistance / max(1e-6, P_h)

    # Resultant location from toe: x_res = (M_stab_weight - sum_M_ot) / sum_V
    x_res = (M_stab_weight - sum_M_ot) / max(1e-6, sum_V)
    eccentricity_m = abs(0.5 * B - x_res)
    middle_third_ok = eccentricity_m <= (B / 6.0) + 1e-6

    return {
        "standard": "USACE EM 1110-2-2200 / IS 6512",
        "self_weight_kn_m": round(W_total, 3),
        "hydrostatic_thrust_kn_m": round(P_h, 3),
        "uplift_force_kn_m": round(U, 3),
        "net_vertical_kn_m": round(sum_V, 3),
        "fs_overturning": round(fs_overturning, 3),
        "fs_sliding": round(fs_sliding, 3),
        "eccentricity_m": round(eccentricity_m, 4),
        "middle_third_limit_m": round(B / 6.0, 4),
        "no_tension_ok": middle_third_ok,
        "stability_ok": fs_overturning >= 1.5 and fs_sliding >= 1.5 and middle_third_ok,
    }


class HydraulicFlowRequest(BaseModel):
    spillway_coeff_cd: float = Field(default=2.1, gt=0.5)
    spillway_length_m: float = Field(default=24.0, gt=0.5)
    spillway_head_m: float = Field(default=3.2, gt=0.05)
    canal_bottom_width_m: float = Field(default=6.0, gt=0.2)
    canal_depth_m: float = Field(default=3.0, gt=0.1)
    canal_side_slope_z: float = Field(default=1.5, ge=0.0)
    canal_bed_slope: float = Field(default=0.0005, gt=1e-6)
    manning_n: float = Field(default=0.015, gt=0.005)


def calculate_hydraulic_flow(req: HydraulicFlowRequest) -> dict[str, Any]:
    """USBR Ogee spillway discharge & Manning open-channel trapezoidal canal flow."""
    q_spillway = req.spillway_coeff_cd * req.spillway_length_m * (req.spillway_head_m**1.5)
    b = req.canal_bottom_width_m
    y = req.canal_depth_m
    z = req.canal_side_slope_z
    area = (b + z * y) * y
    wetted_p = b + 2.0 * y * math.sqrt(1.0 + z * z)
    r_h = area / max(1e-6, wetted_p)
    v_canal = (1.0 / req.manning_n) * (r_h ** (2.0 / 3.0)) * math.sqrt(req.canal_bed_slope)
    q_canal = area * v_canal
    return {
        "standard": "USBR Spillway / Manning Open Channel",
        "spillway_discharge_m3_s": round(q_spillway, 3),
        "canal_area_m2": round(area, 3),
        "canal_wetted_perimeter_m": round(wetted_p, 3),
        "canal_hydraulic_radius_m": round(r_h, 4),
        "canal_velocity_m_s": round(v_canal, 3),
        "canal_discharge_m3_s": round(q_canal, 3),
    }


class BreakwaterArmorRequest(BaseModel):
    sig_wave_height_m: float = Field(default=4.5, gt=0.2)
    armor_unit_density_kg_m3: float = Field(default=2400.0, gt=1500.0)
    seawater_density_kg_m3: float = Field(default=1025.0, gt=950.0)
    hudson_kd: float = Field(default=7.0, gt=0.5)  # ~7.0-8.0 Tetrapod trunk, ~2.0-4.0 rock
    cot_alpha: float = Field(default=2.0, gt=0.5)


def calculate_breakwater_armor(req: BreakwaterArmorRequest) -> dict[str, Any]:
    """USACE Shore Protection / CEM Hudson Breakwater Armor Sizing."""
    Sr = req.armor_unit_density_kg_m3 / req.seawater_density_kg_m3
    gamma_r_kn = (req.armor_unit_density_kg_m3 * 9.81) / 1000.0
    denom = req.hudson_kd * ((Sr - 1.0) ** 3) * req.cot_alpha
    unit_weight_kn = (gamma_r_kn * (req.sig_wave_height_m**3)) / max(1e-6, denom)
    unit_mass_kg = (unit_weight_kn * 1000.0) / 9.81
    nom_dia_m = (unit_mass_kg / req.armor_unit_density_kg_m3) ** (1.0 / 3.0)
    return {
        "standard": "USACE CEM / Shore Protection Hudson Formula",
        "relative_density_sr": round(Sr, 4),
        "required_unit_weight_kn": round(unit_weight_kn, 3),
        "required_unit_mass_tons": round(unit_mass_kg / 1000.0, 3),
        "nominal_armor_size_m": round(nom_dia_m, 3),
    }


class TankSiloHoopRequest(BaseModel):
    tank_diameter_m: float = Field(default=12.4, gt=1.0)
    liquid_depth_m: float = Field(default=6.0, gt=0.5)
    wall_thickness_m: float = Field(default=0.24, gt=0.005)
    liquid_unit_weight_kn_m3: float = Field(default=9.81, gt=1.0)
    allowable_hoop_mpa: float = Field(default=1.5, gt=0.1)  # IS 3370 uncracked concrete ~1.5 MPa; steel higher


def calculate_tank_silo_hoop(req: TankSiloHoopRequest) -> dict[str, Any]:
    """Ring hoop tension & stress check for cylindrical tanks & circular basins."""
    r_m = req.tank_diameter_m * 0.5
    p_base_kpa = req.liquid_unit_weight_kn_m3 * req.liquid_depth_m
    hoop_tension_kn_m = p_base_kpa * r_m
    hoop_stress_mpa = (hoop_tension_kn_m / req.wall_thickness_m) / 1000.0
    return {
        "standard": "IS 3370 / AWWA D110 Ring Tension",
        "hydrostatic_base_kpa": round(p_base_kpa, 3),
        "hoop_tension_kn_per_m": round(hoop_tension_kn_m, 3),
        "hoop_stress_mpa": round(hoop_stress_mpa, 4),
        "allowable_hoop_mpa": req.allowable_hoop_mpa,
        "hoop_ok": hoop_stress_mpa <= req.allowable_hoop_mpa,
    }


class TowerWindRequest(BaseModel):
    tower_height_m: float = Field(default=105.0, gt=5.0)
    rotor_thrust_kn: float = Field(default=620.0, ge=0.0)
    shaft_wind_udl_kn_m: float = Field(default=4.5, ge=0.0)
    foundation_diameter_m: float = Field(default=20.0, gt=2.0)
    total_vertical_weight_kn: float = Field(default=14500.0, gt=100.0)


def calculate_tower_wind_overturning(req: TowerWindRequest) -> dict[str, Any]:
    """Wind turbine / transmission tower cantilever overturning & base stability."""
    m_rotor = req.rotor_thrust_kn * req.tower_height_m
    m_shaft = 0.5 * req.shaft_wind_udl_kn_m * (req.tower_height_m**2)
    m_base = m_rotor + m_shaft
    m_resist = req.total_vertical_weight_kn * (req.foundation_diameter_m * 0.5)
    fs_ot = m_resist / max(1e-6, m_base)
    ecc_m = m_base / max(1e-6, req.total_vertical_weight_kn)
    return {
        "standard": "IEC 61400-1 / TIA-222-H Cantilever Overturning",
        "base_moment_knm": round(m_base, 2),
        "resisting_moment_knm": round(m_resist, 2),
        "fs_overturning": round(fs_ot, 3),
        "eccentricity_m": round(ecc_m, 3),
        "overturning_ok": fs_ot >= 1.5,
    }
