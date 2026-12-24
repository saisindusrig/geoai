"""Bridge, Road, Railway, Tunnel & Aviation Engineering Calculation Adapters (Plan 07 / Phase 4).

Provides deterministic closed-form engineering modules complementing geotech and special-infra:
  - Bridges: AASHTO HL-93 / IRC Class 70R / EN LM1 moving-load deck flexure,
    thermal expansion joint stroke demand, and Lacey / IRC:78 pier scour & pile grip depth
  - Aviation: Westergaard / FAA AC 150/5320-6G rigid PCC runway pavement flexural check
  - Re-exports Road (SSD / Superelevation), Railway (Equilibrium Cant), and Tunnel (Ring Hoop) adapters
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import (
    ALPHA_THERMAL_CONCRETE_PER_C,
    ALPHA_THERMAL_STEEL_PER_C,
)
from app.services.design.code_checks import _moving_load_span_envelope
from app.services.design.transport_alignment import (
    HighwayGeometryRequest,
    RailwayCantRequest,
    TunnelLiningRequest,
    calculate_highway_geometry,
    calculate_railway_cant,
    calculate_tunnel_lining,
)


class BridgeDeckScourRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    span_length_m: float = Field(default=30.0, gt=4.0, le=500.0)
    span_count: int = Field(default=3, ge=1, le=50)
    deck_width_m: float = Field(default=12.5, gt=2.0, le=45.0)
    deck_depth_m: float = Field(default=1.85, gt=0.4, le=12.0)
    bridge_form: str = "psc_i_girder"
    design_code: str = "IN"
    temp_range_c: float = Field(default=40.0, gt=5.0, le=90.0)
    expansion_capacity_mm: float = Field(default=160.0, gt=10.0)
    discharge_intensity_m2_s: float = Field(default=6.5, ge=0.0)
    silt_factor: float = Field(default=1.1, gt=0.2)
    pile_embedment_m: float = Field(default=12.0, gt=1.0)


def calculate_bridge_deck_and_scour(req: BridgeDeckScourRequest) -> dict[str, Any]:
    """Evaluate bridge moving-load moment utilization, expansion joint stroke, and Lacey scour grip."""
    total_len_m = req.span_length_m * req.span_count
    # Use cable-stayed / suspension effective stay-assisted span reduction (~0.42x unassisted span)
    eff_span = req.span_length_m * (0.42 if req.bridge_form in ("cable_stayed", "suspension") else 1.0)
    mv = _moving_load_span_envelope(eff_span, req.deck_width_m, req.span_count, req.design_code)

    # Half-deck prestressed / box-girder flexural resistance (IRC:112 / AASHTO LRFD)
    z_arm = max(0.35, 0.86 * req.deck_depth_m)
    pt_area_half_m2 = max(0.008, (req.deck_width_m * 0.5) * max(0.24, req.deck_depth_m * 0.25) * 0.011)
    fpk_design_kpa = 1280_000.0  # 1860 MPa strand / phi*0.85
    m_cap_knm = pt_area_half_m2 * fpk_design_kpa * z_arm
    moment_util = float(mv["ulsEnvelopeMomentKnm"]) / max(1.0, m_cap_knm)

    # Thermal joint stroke across half expansion length (2 end expansion joints share movement)
    bf_low = (req.bridge_form or "").lower()
    is_steel_super = any(k in bf_low for k in ("steel", "plate_girder", "truss", "i_girder", "cable_stayed", "suspension")) and "psc" not in bf_low
    alpha_deck = ALPHA_THERMAL_STEEL_PER_C if is_steel_super else ALPHA_THERMAL_CONCRETE_PER_C
    thermal_stroke_mm = alpha_deck * req.temp_range_c * (total_len_m * 0.5) * 1000.0
    joint_util = thermal_stroke_mm / max(1.0, req.expansion_capacity_mm)

    # Lacey normal regime scour (IRC:78 Cl. 703.2.2.1): R = 1.35 * (q^2 / f)^(1/3); local pier max ~ 2.0*R
    if req.discharge_intensity_m2_s > 0.1:
        r_lacey = 1.35 * ((req.discharge_intensity_m2_s**2) / req.silt_factor) ** (1.0 / 3.0)
        max_scour_m = 1.65 * r_lacey
        min_grip_m = 3.0
        scour_ok = req.pile_embedment_m >= (max_scour_m + min_grip_m)
    else:
        max_scour_m = 0.0
        scour_ok = True

    return {
        "standard": f"AASHTO HL-93 / IRC:6 / IRC:78 ({mv['vehicleName']})",
        "uls_moment_demand_knm": mv["ulsEnvelopeMomentKnm"],
        "half_deck_moment_capacity_knm": round(m_cap_knm, 1),
        "moment_utilization": round(moment_util, 3),
        "thermal_movement_mm": round(thermal_stroke_mm, 2),
        "expansion_capacity_mm": req.expansion_capacity_mm,
        "joint_utilization": round(joint_util, 3),
        "max_scour_depth_m": round(max_scour_m, 2),
        "pile_embedment_m": req.pile_embedment_m,
        "bridge_ok": moment_util <= 1.0 and joint_util <= 1.0 and scour_ok,
    }


class AviationPavementRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    slab_thickness_m: float = Field(default=0.42, gt=0.12, le=1.5)
    concrete_ec_mpa: float = Field(default=31000.0, gt=15000.0)
    poisson_ratio: float = Field(default=0.15, ge=0.1, le=0.25)
    subgrade_k_mpa_m: float = Field(default=80.0, gt=15.0)
    wheel_load_kn: float = Field(default=245.0, gt=20.0)
    tire_pressure_mpa: float = Field(default=1.45, gt=0.3)
    modulus_rupture_mpa: float = Field(default=4.5, gt=2.0)


def calculate_aviation_pavement(req: AviationPavementRequest) -> dict[str, Any]:
    """Westergaard / FAA AC 150/5320-6G rigid runway & apron PCC pavement flexural fatigue check."""
    h_mm = req.slab_thickness_m * 1000.0
    k_n_mm3 = req.subgrade_k_mpa_m / 1000.0
    l_mm = ((req.concrete_ec_mpa * (h_mm**3)) / max(1e-9, 12.0 * (1.0 - req.poisson_ratio**2) * k_n_mm3)) ** 0.25
    a_mm = math.sqrt((req.wheel_load_kn * 1000.0) / max(0.05, math.pi * req.tire_pressure_mpa))
    b_mm = math.sqrt(1.6 * a_mm * a_mm + h_mm * h_mm) - 0.675 * h_mm if a_mm < 1.724 * h_mm else a_mm

    # Westergaard interior + edge critical stress factor (FAA rigid design uses ~0.75 edge transfer)
    sigma_edge_mpa = (
        0.75 * 0.529 * (1.0 + 0.54 * req.poisson_ratio) * (req.wheel_load_kn * 1000.0 / max(1.0, h_mm**2))
        * (math.log10((req.concrete_ec_mpa * h_mm**3) / max(1e-6, k_n_mm3 * b_mm**4)) + math.log10(b_mm) - 0.4048)
    )
    sigma_edge_mpa = max(0.25, sigma_edge_mpa)
    allowable_fatigue_mpa = req.modulus_rupture_mpa / 1.30
    stress_ratio = sigma_edge_mpa / max(0.1, allowable_fatigue_mpa)

    return {
        "standard": "FAA AC 150/5320-6G / ICAO ACN-PCN Westergaard Slab",
        "radius_relative_stiffness_m": round(l_mm / 1000.0, 3),
        "flexural_stress_mpa": round(sigma_edge_mpa, 3),
        "allowable_fatigue_mpa": round(allowable_fatigue_mpa, 3),
        "pcn_utilization": round(stress_ratio, 3),
        "pavement_ok": stress_ratio <= 1.0,
    }


__all__ = [
    "AviationPavementRequest",
    "BridgeDeckScourRequest",
    "HighwayGeometryRequest",
    "RailwayCantRequest",
    "TunnelLiningRequest",
    "calculate_aviation_pavement",
    "calculate_bridge_deck_and_scour",
    "calculate_highway_geometry",
    "calculate_railway_cant",
    "calculate_tunnel_lining",
]
