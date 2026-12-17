"""Exact IEEE-754 float64 SI Constants, Material Grades & Fastener/Washer Specs (IS 800:2007 / IS 2062:2011).

Working units for member and connection math: [N, mm, MPa, N*mm, rad] in IEEE-754 float64.
All schemas inherit from StrictModel (ConfigDict(extra="forbid", allow_inf_nan=False)).
"""

from __future__ import annotations

import math
from typing import Final

from pydantic import Field

from app.services.governance.models import StrictModel

# ==============================================================================
# 1. Fundamental IEEE-754 float64 Steel Constants (IS 800:2007 Cl. 2.2.4)
# ==============================================================================
STEEL_E_MPA: Final[float] = 200_000.0
STEEL_MU_ELASTIC: Final[float] = 0.30
STEEL_MU_PLASTIC: Final[float] = 0.50
STEEL_G_MPA: Final[float] = STEEL_E_MPA / (2.0 * (1.0 + STEEL_MU_ELASTIC))  # 76923.07692307692
STEEL_RHO_KG_M3: Final[float] = 7850.0
STEEL_RHO_KG_MM3: Final[float] = 7.85e-6
STEEL_UNIT_WEIGHT_KN_M3: Final[float] = 78.5
STEEL_ALPHA_T: Final[float] = 12e-6

# ==============================================================================
# 2. IS 800:2007 Table 5 Partial Safety Factors
# ==============================================================================
GAMMA_M0: Final[float] = 1.10
GAMMA_M1: Final[float] = 1.25
GAMMA_MB: Final[float] = 1.25
GAMMA_MF_SLS: Final[float] = 1.10
GAMMA_MF_ULS: Final[float] = 1.25
GAMMA_MW_SHOP: Final[float] = 1.25
GAMMA_MW_SITE: Final[float] = 1.50
GAMMA_MR_SHOP: Final[float] = 1.25
GAMMA_MR_SITE: Final[float] = 1.50
GAMMA_MC_CCD: Final[float] = 1.50
GAMMA_V_STUD: Final[float] = 1.25


class IS800SafetyFactors(StrictModel):
    gamma_m0: float = GAMMA_M0
    gamma_m1: float = GAMMA_M1
    gamma_mb: float = GAMMA_MB
    gamma_mf_sls: float = GAMMA_MF_SLS
    gamma_mf_uls: float = GAMMA_MF_ULS
    gamma_mw_shop: float = GAMMA_MW_SHOP
    gamma_mw_site: float = GAMMA_MW_SITE
    gamma_mr_shop: float = GAMMA_MR_SHOP
    gamma_mr_site: float = GAMMA_MR_SITE
    gamma_mc_ccd: float = GAMMA_MC_CCD
    gamma_v_stud: float = GAMMA_V_STUD


IS800_TABLE5: Final[IS800SafetyFactors] = IS800SafetyFactors()

# IS 800 Table 26 Fatigue Partial Safety Factors gamma_mft
GAMMA_MFT_TABLE: Final[dict[str, float]] = {
    "fail_safe_normal": 1.10,
    "fail_safe_critical": 1.25,
    "non_fail_safe_normal": 1.25,
    "non_fail_safe_critical": 1.35,
}


# ==============================================================================
# 3. IS 2062:2011 Thickness-Tiered Grades & Specialty Steel Grades (Sec. 2 & 15.1)
# ==============================================================================
class SteelGradeTableEntry(StrictModel):
    grade: str
    standard: str
    fy_lt_20_mpa: float
    fy_20_to_40_mpa: float
    fy_gt_40_mpa: float
    fu_mpa: float
    min_elongation_pct: float
    sub_grades: list[str] = Field(default_factory=list)
    specialty_family: str = "carbon"
    sacrificial_thickness_mm: float = 0.0
    ramberg_osgood_n: float | None = None
    e_mpa: float = STEEL_E_MPA
    dielectric_isolation_required: bool = False


class SteelMaterialProperties(StrictModel):
    grade: str
    sub_grade: str | None = None
    z_quality: str | None = None
    thickness_mm: float
    fy_mpa: float
    fu_mpa: float
    e_mpa: float = STEEL_E_MPA
    g_mpa: float = STEEL_G_MPA
    mu_elastic: float = STEEL_MU_ELASTIC
    rho_kg_m3: float = STEEL_RHO_KG_M3
    epsilon: float
    sacrificial_thickness_mm: float = 0.0
    effective_thickness_mm: float
    dielectric_isolation_required: bool = False
    z_quality_mandatory: bool = False
    weld_notes: list[str] = Field(default_factory=list)


IS2062_GRADE_TABLE: Final[dict[str, SteelGradeTableEntry]] = {
    "E250": SteelGradeTableEntry(
        grade="E250",
        standard="IS 2062:2011",
        fy_lt_20_mpa=250.0,
        fy_20_to_40_mpa=240.0,
        fy_gt_40_mpa=230.0,
        fu_mpa=410.0,
        min_elongation_pct=23.0,
        sub_grades=["A", "BR", "B0", "C"],
    ),
    "E275": SteelGradeTableEntry(
        grade="E275",
        standard="IS 2062:2011",
        fy_lt_20_mpa=275.0,
        fy_20_to_40_mpa=265.0,
        fy_gt_40_mpa=255.0,
        fu_mpa=430.0,
        min_elongation_pct=22.0,
        sub_grades=["A", "BR", "B0", "C"],
    ),
    "E300": SteelGradeTableEntry(
        grade="E300",
        standard="IS 2062:2011",
        fy_lt_20_mpa=300.0,
        fy_20_to_40_mpa=290.0,
        fy_gt_40_mpa=280.0,
        fu_mpa=440.0,
        min_elongation_pct=22.0,
        sub_grades=["A", "BR", "B0", "C"],
    ),
    "E350": SteelGradeTableEntry(
        grade="E350",
        standard="IS 2062:2011",
        fy_lt_20_mpa=350.0,
        fy_20_to_40_mpa=330.0,
        fy_gt_40_mpa=320.0,
        fu_mpa=490.0,
        min_elongation_pct=22.0,
        sub_grades=["A", "BR", "B0", "C"],
    ),
    "E410": SteelGradeTableEntry(
        grade="E410",
        standard="IS 2062:2011",
        fy_lt_20_mpa=410.0,
        fy_20_to_40_mpa=390.0,
        fy_gt_40_mpa=380.0,
        fu_mpa=540.0,
        min_elongation_pct=20.0,
        sub_grades=["A", "BR", "B0", "C"],
    ),
    "E450": SteelGradeTableEntry(
        grade="E450",
        standard="IS 2062:2011",
        fy_lt_20_mpa=450.0,
        fy_20_to_40_mpa=430.0,
        fy_gt_40_mpa=420.0,
        fu_mpa=570.0,
        min_elongation_pct=20.0,
        sub_grades=["A", "BR", "D", "E"],
    ),
    # TMCP / Quenched high-strength grades (Sec. 15.1)
    "E450_TMCP": SteelGradeTableEntry(
        grade="E450_TMCP",
        standard="IS 2062:2011 (TMCP)",
        fy_lt_20_mpa=450.0,
        fy_20_to_40_mpa=430.0,
        fy_gt_40_mpa=420.0,
        fu_mpa=590.0,
        min_elongation_pct=19.0,
        sub_grades=["D", "E"],
        specialty_family="tmcp",
    ),
    "E550_TMCP": SteelGradeTableEntry(
        grade="E550_TMCP",
        standard="IS 2062:2011 (TMCP)",
        fy_lt_20_mpa=550.0,
        fy_20_to_40_mpa=530.0,
        fy_gt_40_mpa=510.0,
        fu_mpa=650.0,
        min_elongation_pct=16.0,
        sub_grades=["D", "E"],
        specialty_family="tmcp",
    ),
    "E650_TMCP": SteelGradeTableEntry(
        grade="E650_TMCP",
        standard="IS 2062:2011 (TMCP)",
        fy_lt_20_mpa=650.0,
        fy_20_to_40_mpa=620.0,
        fy_gt_40_mpa=590.0,
        fu_mpa=730.0,
        min_elongation_pct=14.0,
        sub_grades=["D", "E"],
        specialty_family="tmcp",
    ),
    # Weathering steel (Corten, Sec. 15.1)
    "E350W": SteelGradeTableEntry(
        grade="E350W",
        standard="IS 2062 E350W / ASTM A588",
        fy_lt_20_mpa=350.0,
        fy_20_to_40_mpa=330.0,
        fy_gt_40_mpa=320.0,
        fu_mpa=490.0,
        min_elongation_pct=21.0,
        sub_grades=["W"],
        specialty_family="weathering",
        sacrificial_thickness_mm=1.25,
    ),
    # Structural stainless steels (Ramberg-Osgood f0.2, Sec. 15.1)
    "SS304L": SteelGradeTableEntry(
        grade="SS304L",
        standard="EN 1993-1-4 / ASTM A240 304L",
        fy_lt_20_mpa=210.0,
        fy_20_to_40_mpa=200.0,
        fy_gt_40_mpa=190.0,
        fu_mpa=500.0,
        min_elongation_pct=45.0,
        sub_grades=["2B", "HR"],
        specialty_family="stainless",
        ramberg_osgood_n=6.0,
        e_mpa=200_000.0,
        dielectric_isolation_required=True,
    ),
    "SS316L": SteelGradeTableEntry(
        grade="SS316L",
        standard="EN 1993-1-4 / ASTM A240 316L",
        fy_lt_20_mpa=220.0,
        fy_20_to_40_mpa=210.0,
        fy_gt_40_mpa=200.0,
        fu_mpa=520.0,
        min_elongation_pct=40.0,
        sub_grades=["2B", "HR"],
        specialty_family="stainless",
        ramberg_osgood_n=7.0,
        e_mpa=200_000.0,
        dielectric_isolation_required=True,
    ),
    "Duplex2205": SteelGradeTableEntry(
        grade="Duplex2205",
        standard="EN 1993-1-4 / UNS S32205",
        fy_lt_20_mpa=460.0,
        fy_20_to_40_mpa=450.0,
        fy_gt_40_mpa=440.0,
        fu_mpa=640.0,
        min_elongation_pct=25.0,
        sub_grades=["HR"],
        specialty_family="stainless",
        ramberg_osgood_n=8.0,
        e_mpa=200_000.0,
        dielectric_isolation_required=True,
    ),
    # Hollow section grades (IS 1161 / IS 4923)
    "YSt210": SteelGradeTableEntry(
        grade="YSt210",
        standard="IS 1161 / IS 4923",
        fy_lt_20_mpa=210.0,
        fy_20_to_40_mpa=210.0,
        fy_gt_40_mpa=210.0,
        fu_mpa=330.0,
        min_elongation_pct=20.0,
        sub_grades=[],
        specialty_family="hollow",
    ),
    "YSt240": SteelGradeTableEntry(
        grade="YSt240",
        standard="IS 1161 / IS 4923",
        fy_lt_20_mpa=240.0,
        fy_20_to_40_mpa=240.0,
        fy_gt_40_mpa=240.0,
        fu_mpa=410.0,
        min_elongation_pct=17.0,
        sub_grades=[],
        specialty_family="hollow",
    ),
    "YSt310": SteelGradeTableEntry(
        grade="YSt310",
        standard="IS 1161 / IS 4923",
        fy_lt_20_mpa=310.0,
        fy_20_to_40_mpa=310.0,
        fy_gt_40_mpa=310.0,
        fu_mpa=450.0,
        min_elongation_pct=15.0,
        sub_grades=[],
        specialty_family="hollow",
    ),
    "YSt355": SteelGradeTableEntry(
        grade="YSt355",
        standard="IS 4923",
        fy_lt_20_mpa=355.0,
        fy_20_to_40_mpa=355.0,
        fy_gt_40_mpa=355.0,
        fu_mpa=490.0,
        min_elongation_pct=15.0,
        sub_grades=[],
        specialty_family="hollow",
    ),
}

Z_QUALITY_GRADES: Final[dict[str, float]] = {
    "Z15": 15.0,  # >= 15% min reduction of area in short-transverse Z-tensile test
    "Z25": 25.0,
    "Z35": 35.0,
}


def _normalize_grade_key(grade: str) -> tuple[str, str | None, str | None]:
    """Parse designations like 'E250BR', 'IS2062_E350C', 'E350_Z25', 'SS316L'."""
    raw = str(grade).strip().replace("IS2062_", "").replace("IS 2062 ", "").strip()
    z_qual: str | None = None
    for z in ("Z35", "Z25", "Z15"):
        if z in raw.upper():
            z_qual = z
            raw = raw.upper().replace(f"_{z}", "").replace(z, "").strip("_ ")
            break

    upper = raw.upper()
    if upper in ("SS304L", "304L"):
        return "SS304L", None, z_qual
    if upper in ("SS316L", "316L"):
        return "SS316L", None, z_qual
    if upper in ("DUPLEX2205", "2205"):
        return "Duplex2205", None, z_qual
    if upper.startswith("YST"):
        digits = "".join(c for c in upper if c.isdigit())
        return f"YSt{digits}", None, z_qual

    for base in ("E450_TMCP", "E550_TMCP", "E650_TMCP", "E350W", "E250", "E275", "E300", "E350", "E410", "E450"):
        if upper == base:
            return base, None, z_qual
        if upper.startswith(base):
            suffix = upper[len(base) :].lstrip("_- ")
            return base, suffix or None, z_qual

    if upper in ("E550", "E650"):
        return f"{upper}_TMCP", None, z_qual
    raise KeyError(f"Unknown IS 2062 / specialty steel grade: {grade!r}")


def recommended_z_quality(thickness_mm: float, through_thickness_tension: bool = False) -> str | None:
    """Return mandatory Z-quality grade (Z15/Z25/Z35) per IS 2062 / EN 10164 for thick plates."""
    t = float(thickness_mm)
    if not math.isfinite(t) or t <= 0.0:
        raise ValueError("thickness_mm must be finite and positive.")
    if t >= 40.0 and through_thickness_tension:
        return "Z35"
    if t >= 25.0 and through_thickness_tension:
        return "Z25"
    if t >= 25.0:
        return "Z15"
    return None


def get_steel_fy_fu(grade: str, thickness_mm: float = 12.0) -> tuple[float, float]:
    """Return thickness-tiered (fy_mpa, fu_mpa) per IS 2062:2011."""
    t = float(thickness_mm)
    if not math.isfinite(t) or t <= 0.0:
        raise ValueError("thickness_mm must be finite and positive.")
    base, sub, _ = _normalize_grade_key(grade)
    entry = IS2062_GRADE_TABLE[base]
    if t < 20.0:
        fy = entry.fy_lt_20_mpa
    elif t <= 40.0:
        fy = entry.fy_20_to_40_mpa
    else:
        fy = entry.fy_gt_40_mpa
    fu = entry.fu_mpa
    if base == "E450" and sub in ("D", "E"):
        fu = 590.0
    return float(fy), float(fu)


def get_steel_fy_mpa(grade: str, thickness_mm: float = 12.0) -> float:
    """Return IS 2062:2011 thickness-tiered yield stress fy (MPa)."""
    fy, _ = get_steel_fy_fu(grade, thickness_mm)
    return fy


def get_steel_fu_mpa(grade: str, thickness_mm: float = 12.0) -> float:
    """Return IS 2062:2011 ultimate tensile strength fu (MPa)."""
    _, fu = get_steel_fy_fu(grade, thickness_mm)
    return fu


def get_steel_grade_properties(
    grade: str,
    thickness_mm: float = 12.0,
    sub_grade: str | None = None,
    z_quality: str | None = None,
    *,
    through_thickness_tension: bool = False,
    exposed_faces: int = 0,
) -> SteelMaterialProperties:
    """Return full material properties including thickness tier, epsilon, Z-quality, and specialty rules."""
    t = float(thickness_mm)
    if not math.isfinite(t) or t <= 0.0:
        raise ValueError("thickness_mm must be finite and positive.")
    base, parsed_sub, parsed_z = _normalize_grade_key(grade)
    entry = IS2062_GRADE_TABLE[base]
    eff_sub = sub_grade or parsed_sub
    eff_z = z_quality or parsed_z or recommended_z_quality(t, through_thickness_tension=through_thickness_tension)
    fy, fu = get_steel_fy_fu(grade, t)
    eps = math.sqrt(250.0 / fy)
    sacrificial = entry.sacrificial_thickness_mm * max(0, int(exposed_faces))
    eff_t = max(1.0, t - sacrificial)
    notes: list[str] = []
    if entry.specialty_family == "tmcp":
        notes.append("Controlled low-hydrogen H4/H5 consumables & strict preheat/interpass limits (IS 9595 / AWS D1.1).")
    elif entry.specialty_family == "weathering":
        notes.append("Use Type-3 weathering HSFG bolts; eliminate water-trapping crevices; avoid >0.5 mg/m2/day Cl-.")
    elif entry.specialty_family == "stainless":
        notes.append("Use Ramberg-Osgood secant modulus for buckling; electrically isolate from carbon steel with PTFE/neoprene.")
    if eff_z is not None and t >= 25.0:
        notes.append(f"Through-thickness {eff_z} ultrasonic lamination scan recommended for t={t:.1f} mm.")
    return SteelMaterialProperties(
        grade=base,
        sub_grade=eff_sub,
        z_quality=eff_z,
        thickness_mm=t,
        fy_mpa=fy,
        fu_mpa=fu,
        e_mpa=entry.e_mpa,
        g_mpa=entry.e_mpa / (2.0 * (1.0 + STEEL_MU_ELASTIC)),
        mu_elastic=STEEL_MU_ELASTIC,
        rho_kg_m3=STEEL_RHO_KG_M3,
        epsilon=eps,
        sacrificial_thickness_mm=sacrificial,
        effective_thickness_mm=eff_t,
        dielectric_isolation_required=entry.dielectric_isolation_required,
        z_quality_mandatory=(t >= 25.0 and through_thickness_tension),
        weld_notes=notes,
    )


def ramberg_osgood_strain(
    stress_mpa: float,
    f02_mpa: float,
    e_mpa: float = STEEL_E_MPA,
    n_ro: float = 6.0,
) -> float:
    """Nonlinear Ramberg-Osgood stress-strain response for structural stainless steel (EN 1993-1-4)."""
    sig = float(stress_mpa)
    if not (math.isfinite(sig) and math.isfinite(f02_mpa) and math.isfinite(e_mpa) and math.isfinite(n_ro)):
        raise ValueError("Ramberg-Osgood inputs must be finite.")
    if f02_mpa <= 0.0 or e_mpa <= 0.0 or n_ro <= 0.0:
        raise ValueError("f02_mpa, e_mpa, and n_ro must be positive.")
    return abs(sig) / e_mpa + 0.002 * ((abs(sig) / f02_mpa) ** n_ro)


# ==============================================================================
# 4. IS 1367 / IS 3757 / IS 4000 Bolts, Specialty Fasteners & Washers (Sec. 8, 11)
# ==============================================================================
class BoltDimensionSpec(StrictModel):
    designation: str
    nominal_dia_mm: float
    hole_dia_mm: float
    pitch_mm: float
    asb_mm2: float
    anb_mm2: float
    hex_flats_mm: float
    csk_depth_mm: float = 0.0


class BoltPropertyClassSpec(StrictModel):
    property_class: str
    standard: str
    fub_mpa: float
    fyb_mpa: float
    is_hsfg: bool = False
    is_countersunk: bool = False
    is_tc_bolt: bool = False
    is_blind_hollow: bool = False
    tension_reduction_factor: float = 1.0
    bearing_thickness_deduction_factor: float = 0.0
    wrench_clearance_mm: float = 0.0
    outer_hole_factor: float = 1.0


class WasherSpec(StrictModel):
    code: str
    standard: str
    description: str
    bevel_deg: float = 0.0
    flange_angle_deg: float = 90.0
    feeler_gap_dry_mm: float | None = None
    feeler_gap_silicone_mm: float | None = None


class TekScrewSpec(StrictModel):
    gauge: str
    shank_dia_mm: float
    washer_dia_mm: float
    max_substrate_mm: float = 12.5


def bolt_clearance_hole_mm(nominal_dia_mm: float) -> float:
    """Standard clearance hole diameter d0 per IS 800:2007 Table 19."""
    d = float(nominal_dia_mm)
    if not math.isfinite(d) or d <= 0.0:
        raise ValueError("nominal_dia_mm must be positive.")
    if d <= 14.0:
        return d + 1.0
    if d <= 24.0:
        return d + 2.0
    return d + 3.0


BOLT_DIMENSIONS_MM: Final[dict[str, BoltDimensionSpec]] = {
    "M12": BoltDimensionSpec(designation="M12", nominal_dia_mm=12.0, hole_dia_mm=13.0, pitch_mm=1.75, asb_mm2=113.1, anb_mm2=84.3, hex_flats_mm=18.0, csk_depth_mm=6.5),
    "M14": BoltDimensionSpec(designation="M14", nominal_dia_mm=14.0, hole_dia_mm=15.0, pitch_mm=2.00, asb_mm2=153.9, anb_mm2=115.0, hex_flats_mm=21.0, csk_depth_mm=7.5),
    "M16": BoltDimensionSpec(designation="M16", nominal_dia_mm=16.0, hole_dia_mm=18.0, pitch_mm=2.00, asb_mm2=201.1, anb_mm2=157.0, hex_flats_mm=24.0, csk_depth_mm=8.8),
    "M20": BoltDimensionSpec(designation="M20", nominal_dia_mm=20.0, hole_dia_mm=22.0, pitch_mm=2.50, asb_mm2=314.2, anb_mm2=245.0, hex_flats_mm=30.0, csk_depth_mm=10.16),
    "M22": BoltDimensionSpec(designation="M22", nominal_dia_mm=22.0, hole_dia_mm=24.0, pitch_mm=2.50, asb_mm2=380.1, anb_mm2=303.0, hex_flats_mm=34.0, csk_depth_mm=11.0),
    "M24": BoltDimensionSpec(designation="M24", nominal_dia_mm=24.0, hole_dia_mm=26.0, pitch_mm=3.00, asb_mm2=452.4, anb_mm2=353.0, hex_flats_mm=36.0, csk_depth_mm=12.0),
    "M27": BoltDimensionSpec(designation="M27", nominal_dia_mm=27.0, hole_dia_mm=30.0, pitch_mm=3.00, asb_mm2=572.6, anb_mm2=459.0, hex_flats_mm=41.0, csk_depth_mm=13.5),
    "M30": BoltDimensionSpec(designation="M30", nominal_dia_mm=30.0, hole_dia_mm=33.0, pitch_mm=3.50, asb_mm2=706.9, anb_mm2=561.0, hex_flats_mm=46.0, csk_depth_mm=15.0),
    "M36": BoltDimensionSpec(designation="M36", nominal_dia_mm=36.0, hole_dia_mm=39.0, pitch_mm=4.00, asb_mm2=1017.9, anb_mm2=817.0, hex_flats_mm=55.0, csk_depth_mm=18.0),
}

BOLT_PROPERTY_CLASSES: Final[dict[str, BoltPropertyClassSpec]] = {
    "4.6": BoltPropertyClassSpec(property_class="4.6", standard="IS 1367", fub_mpa=400.0, fyb_mpa=240.0),
    "8.8": BoltPropertyClassSpec(property_class="8.8", standard="IS 1367", fub_mpa=800.0, fyb_mpa=640.0),
    "8.8S": BoltPropertyClassSpec(property_class="8.8S", standard="IS 3757 / IS 4000", fub_mpa=800.0, fyb_mpa=640.0, is_hsfg=True),
    "10.9": BoltPropertyClassSpec(property_class="10.9", standard="IS 1367", fub_mpa=1000.0, fyb_mpa=900.0),
    "10.9S": BoltPropertyClassSpec(property_class="10.9S", standard="IS 3757 / IS 4000", fub_mpa=1000.0, fyb_mpa=900.0, is_hsfg=True),
    "F1852": BoltPropertyClassSpec(property_class="F1852", standard="ASTM F3125 Gr. F1852 TC", fub_mpa=825.0, fyb_mpa=660.0, is_hsfg=True, is_tc_bolt=True, wrench_clearance_mm=130.0),
    "F2280": BoltPropertyClassSpec(property_class="F2280", standard="ASTM F3125 Gr. F2280 TC", fub_mpa=1035.0, fyb_mpa=900.0, is_hsfg=True, is_tc_bolt=True, wrench_clearance_mm=140.0),
    "ISO10642_8.8": BoltPropertyClassSpec(property_class="ISO10642_8.8", standard="ISO 10642 / IS 800 Cl. 10.2.5", fub_mpa=800.0, fyb_mpa=640.0, is_countersunk=True, tension_reduction_factor=2.0 / 3.0, bearing_thickness_deduction_factor=0.5),
    "ISO10642_10.9": BoltPropertyClassSpec(property_class="ISO10642_10.9", standard="ISO 10642 / IS 800 Cl. 10.2.5", fub_mpa=1000.0, fyb_mpa=900.0, is_countersunk=True, tension_reduction_factor=2.0 / 3.0, bearing_thickness_deduction_factor=0.5),
    "HOLLO_BOLT": BoltPropertyClassSpec(property_class="HOLLO_BOLT", standard="Lindapter Hollo-Bolt (ETA)", fub_mpa=800.0, fyb_mpa=640.0, is_blind_hollow=True, outer_hole_factor=1.6),
    "ISO4762_10.9": BoltPropertyClassSpec(property_class="ISO4762_10.9", standard="ISO 4762 / DIN 912", fub_mpa=1000.0, fyb_mpa=900.0),
    "ISO4762_12.9": BoltPropertyClassSpec(property_class="ISO4762_12.9", standard="ISO 4762 / DIN 912", fub_mpa=1200.0, fyb_mpa=1080.0),
}

WASHER_SPECS: Final[dict[str, WasherSpec]] = {
    "IS5374": WasherSpec(
        code="IS5374",
        standard="IS 5374",
        description="Tapered square washer for ISMB sloped flanges (8 deg / 98 deg flange angle, ~14% taper).",
        bevel_deg=8.0,
        flange_angle_deg=98.0,
    ),
    "IS5372": WasherSpec(
        code="IS5372",
        standard="IS 5372",
        description="Tapered square washer for ISMC sloped flanges (6 deg / 96 deg flange angle, ~10.5% taper).",
        bevel_deg=6.0,
        flange_angle_deg=96.0,
    ),
    "ASTM_F959_DTI_DRY": WasherSpec(
        code="ASTM_F959_DTI_DRY",
        standard="ASTM F959 / EN 14399-9",
        description="Direct Tension Indicator washer (dry feeler refusal 0.38 mm); requires flat hardened back-up washer.",
        feeler_gap_dry_mm=0.38,
    ),
    "ASTM_F959_DTI_SILICONE": WasherSpec(
        code="ASTM_F959_DTI_SILICONE",
        standard="ASTM F959 / EN 14399-9",
        description="Direct Tension Indicator washer (silicone-filled feeler refusal 0.13 mm).",
        feeler_gap_silicone_mm=0.13,
    ),
    "IS6649_FLAT": WasherSpec(
        code="IS6649_FLAT",
        standard="IS 6649 / ASTM F436",
        description="Through-hardened flat structural washer.",
    ),
    "NORD_LOCK": WasherSpec(
        code="NORD_LOCK",
        standard="DIN 25201",
        description="Dual-cam wedge-locking anti-vibration washer pair.",
    ),
}

TEK_SCREW_SPECS: Final[dict[str, TekScrewSpec]] = {
    "#10": TekScrewSpec(gauge="#10", shank_dia_mm=4.8, washer_dia_mm=14.0),
    "#12": TekScrewSpec(gauge="#12", shank_dia_mm=5.5, washer_dia_mm=16.0),
    "#14": TekScrewSpec(gauge="#14", shank_dia_mm=6.3, washer_dia_mm=19.0),
}


def tek_screw_pullout_and_pullover_n(
    gauge: str,
    t1_sheet_mm: float,
    fu1_sheet_mpa: float,
    t2_substrate_mm: float,
    fu2_substrate_mpa: float,
) -> tuple[float, float]:
    """Return (Pnot_pullout_N, Pnov_pullover_N) per IS 801 / AISI S100 Sec. 11.1."""
    spec = TEK_SCREW_SPECS[gauge]
    p_not = 0.85 * float(t2_substrate_mm) * spec.shank_dia_mm * float(fu2_substrate_mpa)
    p_nov = 1.50 * float(t1_sheet_mm) * spec.washer_dia_mm * float(fu1_sheet_mpa)
    return p_not, p_nov


def get_bolt_spec(designation: str) -> BoltDimensionSpec:
    key = designation.strip().upper()
    if key not in BOLT_DIMENSIONS_MM:
        raise KeyError(f"Unsupported metric bolt size: {designation!r}")
    return BOLT_DIMENSIONS_MM[key]


def get_bolt_class(property_class: str) -> BoltPropertyClassSpec:
    key = property_class.strip().upper()
    if key not in BOLT_PROPERTY_CLASSES:
        raise KeyError(f"Unsupported bolt property class: {property_class!r}")
    return BOLT_PROPERTY_CLASSES[key]
