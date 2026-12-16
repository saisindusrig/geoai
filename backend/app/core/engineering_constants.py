"""StruvoCivil Central Engineering Constants, Material Tables & Active Code Profiles.

Target repo path: backend/app/core/engineering_constants.py
Units: Strict SI (m, mm, N, kN, MPa, kPa, kg, s, rad) in IEEE-754 float64.
All functions reject NaN/Inf values explicitly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

# ==============================================================================
# 1. Fundamental Physical Constants (SI)
# ==============================================================================
GRAVITY_M_S2: Final[float] = 9.80665
GAMMA_WATER_KN_M3: Final[float] = 9.81
GAMMA_SEAWATER_KN_M3: Final[float] = 10.05
RHO_WATER_KG_M3: Final[float] = 1000.0
RHO_SEAWATER_KG_M3: Final[float] = 1025.0
RHO_AIR_KG_M3: Final[float] = 1.225  # Standard sea level, 15 deg C
NU_WATER_M2_S: Final[float] = 1.004e-6  # 20 deg C
NU_AIR_M2_S: Final[float] = 1.516e-5    # 20 deg C

ALPHA_THERMAL_STEEL_PER_C: Final[float] = 1.2e-5
ALPHA_THERMAL_CONCRETE_PER_C: Final[float] = 1.0e-5
ALPHA_THERMAL_ALUMINUM_PER_C: Final[float] = 2.3e-5

STEEL_DENSITY_KG_M3: Final[float] = 7850.0
STEEL_UNIT_WEIGHT_KN_M3: Final[float] = 77.0
STEEL_E_MPA: Final[float] = 200_000.0
STEEL_NU: Final[float] = 0.30
STEEL_G_MPA: Final[float] = STEEL_E_MPA / (2.0 * (1.0 + STEEL_NU))

RCC_DENSITY_KG_M3: Final[float] = 2500.0
RCC_UNIT_WEIGHT_KN_M3: Final[float] = 25.0
PCC_DENSITY_KG_M3: Final[float] = 2400.0
PCC_UNIT_WEIGHT_KN_M3: Final[float] = 24.0
CONCRETE_NU: Final[float] = 0.20

# ==============================================================================
# 2. Active Design Code Editions Registry (Baseline: December 2026)
# ==============================================================================
ACTIVE_CODE_PROFILES: Final[dict[str, dict[str, str]]] = {
    "IN_IS456_2000_IS13920_2016": {
        "jurisdiction": "IN",
        "concrete": "IS 456:2000 (Reaffirmed 2025)",
        "ductile_seismic": "IS 13920:2016 (Amend 1 & 2)",
        "seismic_loads": "IS 1893 (Part 1):2016 (In force; Nov 2025 edition withdrawn 2026-03-03)",
        "industrial_seismic": "IS 1893 (Part 4):2024",
        "base_isolation": "IS 1893 (Part 6):2022",
        "tall_buildings": "IS 16700:2023",
        "steel": "IS 800:2007",
        "wind": "IS 875 (Part 3):2015",
        "rebar_material": "IS 1786:2008",
        "rebar_couplers": "IS 16172:2023",
        "rebar_bending": "IS 2502:1963",
        "liquid_tanks": "IS 3370:2021",
        "foundations": "IS 6403:1981",
        "bridges": "IRC 6 / IRC 112 / IRC 22 / IRC 78",
        "pavements": "IRC 37 (Flexible) / IRC 58 (Rigid PQC)",
    },
    "US_ACI318_25_AISC360_22": {
        "jurisdiction": "US",
        "concrete": "ACI 318-25",
        "steel": "AISC 360-22",
        "loads": "ASCE 7-22",
        "bridges": "AASHTO LRFD Bridge Design Specifications (10th Ed.)",
        "rebar_bending": "CRSI / ACI 315",
        "airfield": "FAA AC 150/5320-6G",
        "blast": "UFC 3-340-02",
    },
    "UK_BS_EN1992_BS8666_2020": {
        "jurisdiction": "UK",
        "concrete": "BS EN 1992-1-1:2023",
        "steel": "BS EN 1993-1-1",
        "seismic": "BS EN 1998-1",
        "rebar_bending": "BS 8666:2020",
        "marine": "BS 6349 / PIANC",
    },
    "EU_EN1992_ISO3766_2003": {
        "jurisdiction": "EU",
        "concrete": "EN 1992-1-1:2023 (Eurocode 2)",
        "steel": "EN 1993-1-1 (Eurocode 3)",
        "timber": "EN 1995-1-1 (Eurocode 5)",
        "seismic": "EN 1998-1 (Eurocode 8)",
        "rebar_bending": "ISO 3766:2003",
    },
}

# ==============================================================================
# 3. Material Property Tables
# ==============================================================================
@dataclass(frozen=True)
class ConcreteGradeSpec:
    grade: str
    fck_mpa: float
    ec_mpa: float
    fcr_mpa: float
    tau_bd_plain_mpa: float
    density_kg_m3: float = RCC_DENSITY_KG_M3


CONCRETE_GRADES_IS456: Final[dict[str, ConcreteGradeSpec]] = {
    "M20": ConcreteGradeSpec("M20", 20.0, 5000.0 * math.sqrt(20.0), 0.7 * math.sqrt(20.0), 1.2),
    "M25": ConcreteGradeSpec("M25", 25.0, 5000.0 * math.sqrt(25.0), 0.7 * math.sqrt(25.0), 1.4),
    "M30": ConcreteGradeSpec("M30", 30.0, 5000.0 * math.sqrt(30.0), 0.7 * math.sqrt(30.0), 1.5),
    "M35": ConcreteGradeSpec("M35", 35.0, 5000.0 * math.sqrt(35.0), 0.7 * math.sqrt(35.0), 1.7),
    "M40": ConcreteGradeSpec("M40", 40.0, 5000.0 * math.sqrt(40.0), 0.7 * math.sqrt(40.0), 1.9),
    "M45": ConcreteGradeSpec("M45", 45.0, 5000.0 * math.sqrt(45.0), 0.7 * math.sqrt(45.0), 1.9),
    "M50": ConcreteGradeSpec("M50", 50.0, 5000.0 * math.sqrt(50.0), 0.7 * math.sqrt(50.0), 1.9),
    "M60": ConcreteGradeSpec("M60", 60.0, 5000.0 * math.sqrt(60.0), 0.7 * math.sqrt(60.0), 1.9),
}

REBAR_GRADES_MPA: Final[dict[str, dict[str, float]]] = {
    "Fe415": {"fy": 415.0, "fu": 485.0, "es": 200_000.0, "xu_max_d": 0.48},
    "Fe500": {"fy": 500.0, "fu": 545.0, "es": 200_000.0, "xu_max_d": 0.46},
    "Fe500D": {"fy": 500.0, "fu": 565.0, "es": 200_000.0, "xu_max_d": 0.46},
    "Fe550D": {"fy": 550.0, "fu": 600.0, "es": 200_000.0, "xu_max_d": 0.44},
    "ASTM_A615_Gr60": {"fy": 420.0, "fu": 620.0, "es": 200_000.0, "xu_max_d": 0.48},
    "EN_B500B": {"fy": 500.0, "fu": 540.0, "es": 200_000.0, "xu_max_d": 0.45},
}

STRUCTURAL_STEEL_GRADES_MPA: Final[dict[str, dict[str, float]]] = {
    "E250": {"fy": 250.0, "fu": 410.0, "e": 200_000.0},
    "E350": {"fy": 350.0, "fu": 490.0, "e": 200_000.0},
    "E410": {"fy": 410.0, "fu": 540.0, "e": 200_000.0},
    "A36": {"fy": 248.0, "fu": 400.0, "e": 200_000.0},
    "A992": {"fy": 345.0, "fu": 450.0, "e": 200_000.0},
    "S355": {"fy": 355.0, "fu": 510.0, "e": 210_000.0},
}

PT_STRAND_SPEC_MPA: Final[dict[str, float]] = {
    "fpu": 1860.0,
    "fpy": 1670.0,
    "ep": 195_000.0,
    "density_kg_m3": 7850.0,
}

TIMBER_GRADES_MPA: Final[dict[str, dict[str, float]]] = {
    "GL24h": {"fm_k": 24.0, "e0_mean": 11_500.0, "density_kg_m3": 420.0},
    "GL28h": {"fm_k": 28.0, "e0_mean": 12_600.0, "density_kg_m3": 460.0},
    "GL32h": {"fm_k": 32.0, "e0_mean": 14_200.0, "density_kg_m3": 500.0},
}

# ==============================================================================
# 4. ISO 261 / ISO 898-1 Metric Bolt Table (Collection 1)
# ==============================================================================
@dataclass(frozen=True)
class IsoBoltSpec:
    designation: str
    nominal_dia_mm: float
    pitch_mm: float
    hex_flats_s_mm: float
    clearance_hole_mm: float


ISO_METRIC_BOLTS: Final[dict[str, IsoBoltSpec]] = {
    "M8": IsoBoltSpec("M8", 8.0, 1.25, 13.0, 9.0),
    "M10": IsoBoltSpec("M10", 10.0, 1.50, 16.0, 11.0),
    "M12": IsoBoltSpec("M12", 12.0, 1.75, 18.0, 13.0),
    "M16": IsoBoltSpec("M16", 16.0, 2.00, 24.0, 18.0),
    "M20": IsoBoltSpec("M20", 20.0, 2.50, 30.0, 22.0),
    "M24": IsoBoltSpec("M24", 24.0, 3.00, 36.0, 26.0),
    "M27": IsoBoltSpec("M27", 27.0, 3.00, 41.0, 30.0),
    "M30": IsoBoltSpec("M30", 30.0, 3.50, 46.0, 33.0),
    "M36": IsoBoltSpec("M36", 36.0, 4.00, 55.0, 39.0),
    "M42": IsoBoltSpec("M42", 42.0, 4.50, 65.0, 45.0),
    "M48": IsoBoltSpec("M48", 48.0, 5.00, 75.0, 52.0),
}

BOLT_PROPERTY_CLASSES_MPA: Final[dict[str, dict[str, float]]] = {
    "4.6": {"fub": 400.0, "fyb": 240.0},
    "8.8": {"fub": 800.0, "fyb": 640.0},
    "10.9": {"fub": 1000.0, "fyb": 900.0},
    "12.9": {"fub": 1200.0, "fyb": 1080.0},
}

# ==============================================================================
# 5. Rebar Exposure Cover, Seismic Zones & Domain Factors
# ==============================================================================
IS456_NOMINAL_COVER_MM: Final[dict[str, float]] = {
    "mild": 20.0,
    "moderate": 30.0,
    "severe": 45.0,
    "very_severe": 50.0,
    "extreme": 75.0,
    "earth_cast_footing": 75.0,
}

IS1893_SEISMIC_ZONE_FACTOR: Final[dict[str, float]] = {
    "II": 0.10,
    "III": 0.16,
    "IV": 0.24,
    "V": 0.36,
}

HUDSON_KD_FACTORS: Final[dict[str, float]] = {
    "quarrystone_rough_breaking": 2.0,
    "quarrystone_rough_nonbreaking": 4.0,
    "tetrapod_breaking": 7.0,
    "tetrapod_nonbreaking": 8.0,
    "accropode_breaking": 12.0,
    "accropode_nonbreaking": 15.0,
}

RAIL_60E1_SPEC: Final[dict[str, float]] = {
    "area_mm2": 7670.0,
    "iy_mm4": 30.38e6,
    "mass_kg_m": 60.21,
    "bg_gauge_mm": 1750.0,
    "sg_gauge_mm": 1500.0,
}

# ==============================================================================
# 6. Closed-Form Engineering Math Functions (Finite Float64 Guarded)
# ==============================================================================
def _require_finite(*values: float) -> None:
    for v in values:
        if not math.isfinite(v):
            raise ValueError(f"Non-finite engineering value encountered: {v!r}")


def iso_bolt_geometry(nominal_dia_mm: float, pitch_mm: float) -> dict[str, float]:
    """ISO 261 / ISO 898-1 pitch diameter d2, minor core d3, and tensile stress area As."""
    _require_finite(nominal_dia_mm, pitch_mm)
    if nominal_dia_mm <= 0.0 or pitch_mm <= 0.0:
        raise ValueError("Bolt diameter and pitch must be positive.")
    d2 = nominal_dia_mm - 0.649519 * pitch_mm
    d3 = nominal_dia_mm - 1.226869 * pitch_mm
    tensile_stress_area_mm2 = (math.pi / 4.0) * ((d2 + d3) / 2.0) ** 2
    return {
        "d2_mm": d2,
        "d3_mm": d3,
        "tensile_stress_area_mm2": tensile_stress_area_mm2,
    }


def is1786_rebar_unit_mass_kg_m(bar_dia_mm: float) -> float:
    """Nominal rebar unit mass per meter (IS 1786: phi^2 / 162.2)."""
    _require_finite(bar_dia_mm)
    if bar_dia_mm <= 0.0:
        raise ValueError("Bar diameter must be positive.")
    return (bar_dia_mm ** 2) / 162.2


def is456_development_length_mm(
    bar_dia_mm: float,
    concrete_grade: str,
    rebar_grade: str = "Fe500D",
    deformed: bool = True,
    in_compression: bool = False,
    bundle_count: int = 1,
) -> dict[str, float]:
    """IS 456 Cl. 26.2.1 development length Ld in mm."""
    _require_finite(bar_dia_mm)
    c_spec = CONCRETE_GRADES_IS456[concrete_grade]
    fy = REBAR_GRADES_MPA[rebar_grade]["fy"]
    tau_bd = c_spec.tau_bd_plain_mpa
    if deformed:
        tau_bd *= 1.6
    if in_compression:
        tau_bd *= 1.25
    ld_base = (bar_dia_mm * 0.87 * fy) / (4.0 * tau_bd)
    bundle_mult = {1: 1.0, 2: 1.10, 3: 1.20, 4: 1.33}.get(bundle_count, 1.33)
    return {
        "tau_bd_eff_mpa": tau_bd,
        "ld_mm": ld_base * bundle_mult,
    }


def meyerhof_bearing_factors(phi_deg: float) -> dict[str, float]:
    """Meyerhof / IS 6403 bearing capacity factors Nq, Nc, Ngamma."""
    _require_finite(phi_deg)
    phi = math.radians(phi_deg)
    if phi_deg == 0.0:
        return {"Nq": 1.0, "Nc": 5.14, "Ngamma": 0.0}
    nq = math.exp(math.pi * math.tan(phi)) * (math.tan(math.pi / 4.0 + phi / 2.0) ** 2)
    nc = (nq - 1.0) / math.tan(phi)
    ngamma = 2.0 * (nq + 1.0) * math.tan(phi)
    return {"Nq": nq, "Nc": nc, "Ngamma": ngamma}


def usace_gravity_dam_stability(
    height_m: float,
    base_width_m: float,
    headwater_m: float,
    crest_width_m: float = 4.0,
    gamma_concrete_kn_m3: float = 24.0,
    friction_mu: float = 0.70,
    uplift_drain_efficiency: float = 0.0,
) -> dict[str, float]:
    """Closed-form USACE EM 1110-2-2200 gravity dam stability per meter run (trapezoidal section)."""
    _require_finite(height_m, base_width_m, headwater_m, crest_width_m, gamma_concrete_kn_m3, friction_mu)
    # Trapezoid split into upstream vertical rectangle (crest_width_m x height_m) + downstream triangle
    w_rect = gamma_concrete_kn_m3 * crest_width_m * height_m
    x_rect = base_width_m - crest_width_m / 2.0  # lever arm from toe
    b_tri = max(0.0, base_width_m - crest_width_m)
    w_tri = 0.5 * gamma_concrete_kn_m3 * b_tri * height_m
    x_tri = (2.0 / 3.0) * b_tri  # lever arm from toe

    w_total = w_rect + w_tri
    m_res = w_rect * x_rect + w_tri * x_tri

    p_water = 0.5 * GAMMA_WATER_KN_M3 * (headwater_m ** 2)
    m_water = p_water * (headwater_m / 3.0)

    uplift = 0.5 * GAMMA_WATER_KN_M3 * headwater_m * base_width_m * (1.0 - uplift_drain_efficiency)
    m_uplift = uplift * ((2.0 / 3.0) * base_width_m)

    v_net = w_total - uplift
    m_ot = m_water + m_uplift
    m_net = m_res - m_ot
    x_bar = m_net / v_net if v_net > 0 else 0.0
    eccentricity_m = abs(base_width_m / 2.0 - x_bar)

    fs_ot = m_res / m_ot if m_ot > 0 else float("inf")
    fs_sl = (friction_mu * v_net) / p_water if p_water > 0 else float("inf")
    sigma_toe = (v_net / base_width_m) * (1.0 + 6.0 * (base_width_m / 2.0 - x_bar) / base_width_m)
    sigma_heel = (v_net / base_width_m) * (1.0 - 6.0 * (base_width_m / 2.0 - x_bar) / base_width_m)

    return {
        "v_net_kn_m": v_net,
        "p_water_kn_m": p_water,
        "fs_overturning": fs_ot,
        "fs_sliding": fs_sl,
        "eccentricity_m": eccentricity_m,
        "kern_limit_m": base_width_m / 6.0,
        "kern_ok": float(eccentricity_m <= base_width_m / 6.0),
        "sigma_toe_kpa": sigma_toe,
        "sigma_heel_kpa": sigma_heel,
    }


def usbr_ogee_discharge_m3_s(crest_length_m: float, head_m: float, cd: float = 2.18) -> float:
    """USBR Ogee spillway discharge Q = Cd * L * H^(3/2)."""
    _require_finite(crest_length_m, head_m, cd)
    return cd * crest_length_m * (head_m ** 1.5)


def hudson_armor_weight_kn(
    wave_height_m: float,
    gamma_armor_kn_m3: float,
    kd: float,
    cot_alpha: float,
    gamma_seawater_kn_m3: float = GAMMA_SEAWATER_KN_M3,
) -> float:
    """Hudson formula for breakwater armor unit weight (kN)."""
    _require_finite(wave_height_m, gamma_armor_kn_m3, kd, cot_alpha, gamma_seawater_kn_m3)
    sr = gamma_armor_kn_m3 / gamma_seawater_kn_m3
    return (gamma_armor_kn_m3 * (wave_height_m ** 3)) / (kd * ((sr - 1.0) ** 3) * cot_alpha)


def highway_superelevation_sum(speed_kmh: float, radius_m: float) -> float:
    """e + f = V^2 / (127 * R)."""
    _require_finite(speed_kmh, radius_m)
    return (speed_kmh ** 2) / (127.0 * radius_m)


def rail_equilibrium_cant_mm(speed_kmh: float, radius_m: float, gauge_mm: float = 1750.0) -> float:
    """Equilibrium cant C_eq = G * V^2 / (127 * R) in mm."""
    _require_finite(speed_kmh, radius_m, gauge_mm)
    return (gauge_mm * (speed_kmh ** 2)) / (127.0 * radius_m)
