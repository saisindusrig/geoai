"""Independent MEPF Engineering Sizing Adapters (Plan 06 §6.6).

Provides textbook-verifiable sizing and hydraulic/electrical checks:
  1. HVAC Duct Equal-Friction Sizing (Darcy-Weisbach + Colebrook + ASHRAE Huebscher D_e)
  2. Plumbing Pressurized Supply (Hazen-Williams) & Gravity Drainage (Manning Open-Channel)
  3. Electrical Feeder Sizing & Voltage Drop (3-Phase / 1-Phase R*cos(phi) + X*sin(phi))
  4. Fire Protection Sprinkler Demand & Residual Pressure (NFPA 13)
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.engineering_constants import (
    GAMMA_WATER_KN_M3,
    NU_AIR_M2_S,
    RHO_AIR_KG_M3,
)


class HvacDuctSizingRequest(BaseModel):
    airflow_l_s: float = Field(gt=0)
    target_friction_pa_m: float = Field(default=1.0, gt=0.05, le=10.0)
    aspect_ratio: float = Field(default=1.5, ge=1.0, le=4.0)
    roughness_mm: float = Field(default=0.09, gt=0.0, le=5.0)


class PlumbingSizingRequest(BaseModel):
    mode: Literal["pressurized_hw", "gravity_manning"] = "pressurized_hw"
    flow_l_s: float = Field(gt=0)
    diameter_mm: float | None = Field(default=None, gt=10.0)
    length_m: float = Field(default=100.0, gt=0.1)
    hazen_williams_c: float = Field(default=130.0, gt=50.0, le=160.0)
    manning_n: float = Field(default=0.013, gt=0.008, le=0.03)
    slope_pct: float = Field(default=1.0, gt=0.05, le=15.0)


class ElectricalFeederRequest(BaseModel):
    phases: Literal[1, 3] = 3
    voltage_v: float = Field(default=415.0, gt=10.0)
    current_a: float = Field(gt=0)
    length_m: float = Field(gt=0.1)
    resistance_ohm_per_km: float = Field(default=0.193, gt=0.0)
    reactance_ohm_per_km: float = Field(default=0.080, ge=0.0)
    power_factor: float = Field(default=0.85, gt=0.1, le=1.0)
    max_vdrop_pct: float = Field(default=3.0, gt=0.5, le=10.0)


class FireSprinklerRequest(BaseModel):
    hazard_density_mm_min: float = Field(default=4.1, gt=1.0, le=25.0)  # Light Hazard 4.1, Ord-1 6.1, Ord-2 8.1
    design_area_m2: float = Field(default=139.0, gt=10.0)  # NFPA 13 1500 ft2 = 139 m2
    main_diameter_mm: float = Field(default=100.0, gt=25.0)
    length_m: float = Field(default=60.0, gt=1.0)
    elevation_head_m: float = Field(default=15.0, ge=0.0)
    hazen_williams_c: float = Field(default=120.0, gt=60.0, le=150.0)


def huebscher_equivalent_diameter_mm(width_mm: float, height_mm: float) -> float:
    """ASHRAE Huebscher circular equivalent diameter: De = 1.30 * (a*b)^0.625 / (a+b)^0.25."""
    return 1.30 * ((width_mm * height_mm) ** 0.625) / ((width_mm + height_mm) ** 0.25)


def size_hvac_duct_equal_friction(req: HvacDuctSizingRequest) -> dict[str, Any]:
    """Size round & rectangular air ducts at equal friction delta_P/L via Darcy-Weisbach."""
    Q = req.airflow_l_s / 1000.0  # m3/s
    rho = RHO_AIR_KG_M3
    nu = NU_AIR_M2_S
    eps = req.roughness_mm / 1000.0

    # Bisection on circular diameter D in [0.05m, 3.0m]
    lo, hi = 0.05, 3.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        area = math.pi * (mid * 0.5) ** 2
        vel = Q / area
        Re = max(3000.0, vel * mid / nu)
        # Swamee-Jain explicit approximation to Colebrook-White
        f = 0.25 / (math.log10((eps / (3.7 * mid)) + (5.74 / (Re**0.9))) ** 2)
        dp_m = f * (1.0 / mid) * (0.5 * rho * vel * vel)
        if dp_m > req.target_friction_pa_m:
            lo = mid
        else:
            hi = mid

    d_exact_mm = 0.5 * (lo + hi) * 1000.0
    # Select matching rectangular duct with same De (D_e = 1.30 * a^1.25 / (a*(1+1/ar))^0.25)
    ar = req.aspect_ratio
    # Start height h_mm and width w_mm = ar * h_mm
    h_lo, h_hi = 50.0, 3000.0
    for _ in range(30):
        h_mid = 0.5 * (h_lo + h_hi)
        if huebscher_equivalent_diameter_mm(h_mid * ar, h_mid) < d_exact_mm:
            h_lo = h_mid
        else:
            h_hi = h_mid
    rect_h_mm = max(100.0, round(0.5 * (h_lo + h_hi) / 50.0) * 50.0)
    rect_w_mm = max(rect_h_mm, round((rect_h_mm * ar) / 50.0) * 50.0)
    de_rect_mm = huebscher_equivalent_diameter_mm(rect_w_mm, rect_h_mm)

    vel_round = Q / (math.pi * ((d_exact_mm / 1000.0) * 0.5) ** 2)
    vel_rect = Q / ((rect_w_mm / 1000.0) * (rect_h_mm / 1000.0))

    return {
        "method": "ASHRAE Equal-Friction Darcy-Weisbach & Huebscher Rectangular Equivalent",
        "airflow_l_s": req.airflow_l_s,
        "target_friction_pa_m": req.target_friction_pa_m,
        "equivalent_round_dia_mm": round(d_exact_mm, 1),
        "recommended_rect_width_mm": rect_w_mm,
        "recommended_rect_height_mm": rect_h_mm,
        "huebscher_de_mm": round(de_rect_mm, 1),
        "round_velocity_ms": round(vel_round, 2),
        "rect_velocity_ms": round(vel_rect, 2),
        "passed": vel_rect <= 10.0,
    }


def size_plumbing_hazen_williams_and_manning(req: PlumbingSizingRequest) -> dict[str, Any]:
    """Compute Hazen-Williams pipe friction loss or Manning gravity drain full capacity & velocity."""
    Q = req.flow_l_s / 1000.0  # m3/s
    if req.mode == "pressurized_hw":
        # Pick smallest standard DN if diameter omitted (keeping V <= 2.2 m/s)
        d_mm = req.diameter_mm
        if d_mm is None:
            for cand in (25.0, 32.0, 40.0, 50.0, 65.0, 80.0, 100.0, 125.0, 150.0, 200.0, 250.0):
                a_c = math.pi * ((cand / 1000.0) * 0.5) ** 2
                if Q / a_c <= 2.2:
                    d_mm = cand
                    break
            if d_mm is None:
                d_mm = 300.0
        D = d_mm / 1000.0
        A = math.pi * (D * 0.5) ** 2
        V = Q / A
        # Exact SI Hazen-Williams: hf = 10.67 * L * Q^1.852 / (C^1.852 * D^4.87)
        hf_m = (10.67 * req.length_m * (Q**1.852)) / ((req.hazen_williams_c**1.852) * (D**4.87))
        dp_kpa = hf_m * GAMMA_WATER_KN_M3
        return {
            "method": "Hazen-Williams Pressurized Pipe Hydraulics",
            "diameter_mm": d_mm,
            "velocity_ms": round(V, 3),
            "head_loss_m": round(hf_m, 4),
            "pressure_drop_kpa": round(dp_kpa, 3),
            "gradient_m_per_100m": round((hf_m / req.length_m) * 100.0, 3),
            "passed": V <= 2.5,
        }

    # Gravity drainage: Manning full-bore capacity Q_full = (1/n) * A * R^(2/3) * S^(1/2)
    S = req.slope_pct / 100.0
    d_mm = req.diameter_mm
    if d_mm is None:
        for cand in (100.0, 110.0, 150.0, 160.0, 200.0, 250.0, 300.0, 400.0, 450.0):
            Dc = cand / 1000.0
            Ac = math.pi * (Dc * 0.5) ** 2
            Rc = Dc * 0.25
            Qc = (1.0 / req.manning_n) * Ac * (Rc ** (2.0 / 3.0)) * math.sqrt(S)
            if Qc >= Q * 1.15:  # keep <= ~85% design capacity margin
                d_mm = cand
                break
        if d_mm is None:
            d_mm = 450.0

    D = d_mm / 1000.0
    A = math.pi * (D * 0.5) ** 2
    R = D * 0.25
    q_full_m3s = (1.0 / req.manning_n) * A * (R ** (2.0 / 3.0)) * math.sqrt(S)
    v_full = q_full_m3s / A
    return {
        "method": "Manning Open-Channel Gravity Drainage",
        "diameter_mm": d_mm,
        "slope_pct": req.slope_pct,
        "full_capacity_l_s": round(q_full_m3s * 1000.0, 3),
        "required_flow_l_s": req.flow_l_s,
        "full_velocity_ms": round(v_full, 3),
        "utilization_ratio": round(Q / max(1e-6, q_full_m3s), 3),
        "self_cleansing_ok": v_full >= 0.75,
        "passed": q_full_m3s >= Q and v_full >= 0.75,
    }


def size_electrical_feeder_voltage_drop(req: ElectricalFeederRequest) -> dict[str, Any]:
    """Compute 3-phase or 1-phase resistive + reactive voltage drop (IEC 60364 / NEC 215)."""
    sin_phi = math.sqrt(max(0.0, 1.0 - req.power_factor * req.power_factor))
    z_eff = req.resistance_ohm_per_km * req.power_factor + req.reactance_ohm_per_km * sin_phi
    mult = math.sqrt(3.0) if req.phases == 3 else 2.0
    v_drop_v = mult * req.current_a * (req.length_m / 1000.0) * z_eff
    v_drop_pct = (v_drop_v / req.voltage_v) * 100.0
    return {
        "method": f"{req.phases}-Phase Copper/Al Feeder Voltage Drop (IEC 60364 / NEC)",
        "voltage_v": req.voltage_v,
        "current_a": req.current_a,
        "length_m": req.length_m,
        "voltage_drop_v": round(v_drop_v, 3),
        "voltage_drop_pct": round(v_drop_pct, 3),
        "max_allowed_pct": req.max_vdrop_pct,
        "passed": v_drop_pct <= req.max_vdrop_pct,
    }


def size_fire_sprinkler_nfpa13(req: FireSprinklerRequest) -> dict[str, Any]:
    """Compute NFPA 13 sprinkler system flow demand & main header pressure requirement."""
    # Q (L/s) = density (mm/min = L/m2/min) * Area (m2) / 60
    q_demand_l_s = (req.hazard_density_mm_min * req.design_area_m2) / 60.0
    Q = q_demand_l_s / 1000.0
    D = req.main_diameter_mm / 1000.0
    hf_m = (10.67 * req.length_m * (Q**1.852)) / ((req.hazen_williams_c**1.852) * (D**4.87))
    friction_kpa = hf_m * GAMMA_WATER_KN_M3
    static_kpa = req.elevation_head_m * GAMMA_WATER_KN_M3
    remote_head_req_kpa = 70.0  # Minimum ~0.7 bar residual at remote K80 head
    pump_duty_kpa = friction_kpa + static_kpa + remote_head_req_kpa
    return {
        "method": "NFPA 13 Density-Area Hydraulic Demand & Hazen-Williams Main",
        "demand_flow_l_s": round(q_demand_l_s, 3),
        "friction_loss_kpa": round(friction_kpa, 2),
        "static_head_kpa": round(static_kpa, 2),
        "required_pump_duty_kpa": round(pump_duty_kpa, 2),
        "required_pump_duty_bar": round(pump_duty_kpa / 100.0, 2),
        "passed": Q / (math.pi * (D * 0.5) ** 2) <= 6.0,
    }
