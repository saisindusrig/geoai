"""Declarative, Versioned Reinforcement Code Profiles & Standards Hierarchy (Handbook Ch. 2, 5, 6, 8, 9, 10).

Strictly separates structural design rules, detailing presentation, bar scheduling/fabrication,
material specifications, and construction tolerances across jurisdictions without silent cross-code mixing.
Every rule profile records exact code editions, amendments, units, jurisdiction, and effective date.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from app.core.engineering_constants import (
    CONCRETE_GRADES_IS456,
    IS456_NOMINAL_COVER_MM,
    REBAR_GRADES_MPA,
    STEEL_DENSITY_KG_M3,
)

CodeProfileId = Literal[
    "IN_IS456_2000_IS13920_2016",
    "US_ACI318_25_CRSI_31",
    "UK_BS_EN1992_BS8666_2020",
    "EU_EN1992_ISO3766_2003",
]

ExposureClass = Literal[
    "mild",
    "moderate",
    "severe",
    "very_severe",
    "extreme",
    "against_earth",
]

JurisdictionCode = Literal["IN", "US", "UK", "EU"]


@dataclass(frozen=True)
class MandrelRule:
    small_bar_threshold_mm: float
    small_bar_mandrel_factor: float  # inner mandrel diameter = factor * d
    large_bar_mandrel_factor: float
    stirrup_mandrel_factor: float
    stirrup_large_threshold_mm: float
    stirrup_large_mandrel_factor: float
    min_straight_before_bend_d: float
    clause_ref: str

    def inner_mandrel_diameter_mm(self, dia_mm: float, *, is_stirrup_or_tie: bool = False) -> float:
        d = max(4.0, float(dia_mm))
        if is_stirrup_or_tie:
            fac = self.stirrup_mandrel_factor if d <= self.stirrup_large_threshold_mm else self.stirrup_large_mandrel_factor
            return round(fac * d, 2)
        fac = self.small_bar_mandrel_factor if d <= self.small_bar_threshold_mm else self.large_bar_mandrel_factor
        return round(fac * d, 2)


@dataclass(frozen=True)
class FabricationToleranceRule:
    standard_ref: str
    cut_length_tol_mm: float
    bent_dim_le_1000_mm: float
    bent_dim_1000_to_2000_mm: float
    bent_dim_gt_2000_mm: float
    overall_link_tol_mm: float
    hook_extension_tol_mm: float
    placement_cover_plus_mm: float
    placement_cover_minus_mm: float
    placement_bar_pos_mm: float
    placement_lap_minus_mm: float
    formwork_tol_mm: float

    def bent_dim_tolerance_mm(self, dim_mm: float) -> float:
        if dim_mm <= 1000.0:
            return self.bent_dim_le_1000_mm
        if dim_mm <= 2000.0:
            return self.bent_dim_1000_to_2000_mm
        return self.bent_dim_gt_2000_mm


@dataclass(frozen=True)
class CodeProfile:
    profile_id: CodeProfileId
    jurisdiction: JurisdictionCode
    name: str
    concrete_design_code: str
    concrete_edition: str
    seismic_code: str
    seismic_edition: str
    material_standard: str
    scheduling_standard: str
    scheduling_guide: str | None
    amendments: tuple[str, ...]
    effective_date: str
    units: str
    density_kg_m3: float
    # Nominal unit mass table (kg/m) keyed by standard diameter mm
    nominal_mass_kg_per_m: dict[int, float]
    allowed_rebar_grades: tuple[str, ...]
    yield_mpa_by_grade: dict[str, float]
    # Concrete cover (mm) mapped from exposure/casting condition -> member defaults
    nominal_cover_mm: dict[str, int]
    cover_reference_surface: Literal["outer_link_surface", "outer_bar_surface"]
    cover_clause: str
    # Bond stress table MPa for plain bars in tension (IS 456) or base factor
    plain_bond_tau_bd_mpa: dict[str, float]
    deformed_bond_multiplier: float
    compression_bond_multiplier: float
    bundled_ld_factors: dict[int, float]  # n_bars -> multiplier (1, 2, 3, 4)
    # Reinforcement ratios
    column_rho_min: float
    column_rho_max: float
    column_rho_max_lap_section: float
    beam_rho_max: float
    slab_rho_min_deformed: float
    slab_rho_min_mild: float
    beam_side_face_web_depth_mm: float
    # Clear spacing & crack control limits
    min_abs_clear_spacing_mm: float
    agg_clearance_adder_mm: float
    min_vertical_layer_gap_mm: float
    slab_max_spacing_mm: float
    slab_max_spacing_factor_d: float
    beam_stirrup_max_mid_mm: float
    column_tie_max_spacing_mm: float
    column_unsupported_bar_limit_mm: float
    # Seismic rules
    seismic_beam_first_stirrup_max_mm: float
    seismic_beam_hinge_d_mult: float
    seismic_beam_min_pos_neg_ratio: float
    seismic_beam_hook_angle_deg: float
    seismic_beam_hook_min_d: float
    seismic_beam_hook_min_mm: float
    seismic_col_lo_min_mm: float
    seismic_col_so_max_mm: float
    seismic_col_so_b_divisor: float
    seismic_col_so_db_mult: float
    # Bending / mandrel / schedule & tolerances
    mandrel: MandrelRule
    tolerances: FabricationToleranceRule
    max_stock_bar_length_m: float
    allowed_shape_codes: tuple[str, ...]
    anchorage_clause: str
    seismic_clause: str
    spacing_clause: str


_METRIC_NOMINAL_MASS = {
    6: 0.222,
    8: 0.395,
    10: 0.617,
    12: 0.888,
    16: 1.580,
    20: 2.466,
    22: 2.980,
    25: 3.853,
    28: 4.830,
    32: 6.313,
    36: 7.990,
    40: 9.865,
}

# ASTM bar equivalent sizes rounded to mm for multi-code lookup
_US_NOMINAL_MASS = {
    **_METRIC_NOMINAL_MASS,
    10: 0.560,   # #3 (9.5 mm)
    13: 0.994,   # #4 (12.7 mm)
    16: 1.552,   # #5 (15.9 mm)
    19: 2.235,   # #6 (19.1 mm)
    22: 3.042,   # #7 (22.2 mm)
    25: 3.973,   # #8 (25.4 mm)
    29: 5.060,   # #9 (28.7 mm)
    32: 6.404,   # #10 (32.3 mm)
    36: 7.907,   # #11 (35.8 mm)
}


CODE_PROFILES: dict[CodeProfileId, CodeProfile] = {
    "IN_IS456_2000_IS13920_2016": CodeProfile(
        profile_id="IN_IS456_2000_IS13920_2016",
        jurisdiction="IN",
        name="India BIS (IS 456:2000 + IS 13920:2016 + IS 1786:2008 + IS 2502)",
        concrete_design_code="IS 456",
        concrete_edition="IS 456:2000 (BIS Rev 2025)",
        seismic_code="IS 13920",
        seismic_edition="IS 13920:2016 (Rev 2021 w/ Amend 1 & 2)",
        material_standard="IS 1786:2008",
        scheduling_standard="IS 2502:1963 (Reaffirmed 2020)",
        scheduling_guide="SP 34:1987 Handbook on Concrete Reinforcement & Detailing",
        amendments=("IS 13920 Amend 1 (2017)", "IS 13920 Amend 2 (2020)"),
        effective_date="2026-12-15",
        units="mm",
        density_kg_m3=STEEL_DENSITY_KG_M3,
        nominal_mass_kg_per_m=_METRIC_NOMINAL_MASS,
        allowed_rebar_grades=("Fe415", "Fe415D", "Fe500", "Fe500D", "Fe550D", "Fe600"),
        yield_mpa_by_grade={
            "Fe415": REBAR_GRADES_MPA["Fe415"]["fy"],
            "Fe415D": REBAR_GRADES_MPA["Fe415"]["fy"],
            "Fe500": REBAR_GRADES_MPA["Fe500"]["fy"],
            "Fe500D": REBAR_GRADES_MPA["Fe500D"]["fy"],
            "Fe550D": REBAR_GRADES_MPA["Fe550D"]["fy"],
            "Fe600": 600.0,
        },
        nominal_cover_mm={
            "mild": int(IS456_NOMINAL_COVER_MM["mild"]),
            "moderate": int(IS456_NOMINAL_COVER_MM["moderate"]),
            "severe": int(IS456_NOMINAL_COVER_MM["severe"]),
            "very_severe": int(IS456_NOMINAL_COVER_MM["very_severe"]),
            "extreme": int(IS456_NOMINAL_COVER_MM["extreme"]),
            "against_earth": int(IS456_NOMINAL_COVER_MM["earth_cast_footing"]),
            "column_min": 40,     # IS 456 Cl. 26.4.2.1
            "beam_min": 25,       # IS 456 Table 16 Mild (30mm typical moderate)
            "slab_min": int(IS456_NOMINAL_COVER_MM["mild"]),
            "footing_blinding_min": int(IS456_NOMINAL_COVER_MM["very_severe"]),
            "footing_earth_min": int(IS456_NOMINAL_COVER_MM["earth_cast_footing"]),
            "pile_min": int(IS456_NOMINAL_COVER_MM["very_severe"]),
            "wall_min": 25,
        },
        cover_reference_surface="outer_link_surface",
        cover_clause="IS 456:2000 Cl. 26.4 & Table 16",
        plain_bond_tau_bd_mpa={k: v.tau_bd_plain_mpa for k, v in CONCRETE_GRADES_IS456.items()},
        deformed_bond_multiplier=1.6,
        compression_bond_multiplier=1.25,
        bundled_ld_factors={1: 1.0, 2: 1.10, 3: 1.20, 4: 1.33},
        column_rho_min=0.008,
        column_rho_max=0.06,
        column_rho_max_lap_section=0.04,
        beam_rho_max=0.04,
        slab_rho_min_deformed=0.0012,
        slab_rho_min_mild=0.0015,
        beam_side_face_web_depth_mm=750.0,
        min_abs_clear_spacing_mm=25.0,
        agg_clearance_adder_mm=5.0,
        min_vertical_layer_gap_mm=15.0,
        slab_max_spacing_mm=300.0,
        slab_max_spacing_factor_d=3.0,
        beam_stirrup_max_mid_mm=300.0,
        column_tie_max_spacing_mm=300.0,
        column_unsupported_bar_limit_mm=300.0,
        seismic_beam_first_stirrup_max_mm=50.0,
        seismic_beam_hinge_d_mult=2.0,
        seismic_beam_min_pos_neg_ratio=0.5,
        seismic_beam_hook_angle_deg=135.0,
        seismic_beam_hook_min_d=10.0,
        seismic_beam_hook_min_mm=75.0,
        seismic_col_lo_min_mm=450.0,
        seismic_col_so_max_mm=100.0,
        seismic_col_so_b_divisor=4.0,
        seismic_col_so_db_mult=6.0,
        mandrel=MandrelRule(
            small_bar_threshold_mm=16.0,
            small_bar_mandrel_factor=4.0,
            large_bar_mandrel_factor=7.0,
            stirrup_mandrel_factor=2.0,
            stirrup_large_threshold_mm=16.0,
            stirrup_large_mandrel_factor=4.0,
            min_straight_before_bend_d=4.0,
            clause_ref="IS 2502:1963 Table II / IS 456 Cl. 26.2.2",
        ),
        tolerances=FabricationToleranceRule(
            standard_ref="IS 2502 / IS 456 Cl. 11.3",
            cut_length_tol_mm=25.0,
            bent_dim_le_1000_mm=5.0,
            bent_dim_1000_to_2000_mm=10.0,
            bent_dim_gt_2000_mm=15.0,
            overall_link_tol_mm=5.0,
            hook_extension_tol_mm=10.0,
            placement_cover_plus_mm=10.0,
            placement_cover_minus_mm=0.0,  # Negative tolerance must NEVER reduce below minimum cover (IS 456 Cl. 11.3 / Cl. 26.4)
            placement_bar_pos_mm=10.0,
            placement_lap_minus_mm=20.0,
            formwork_tol_mm=5.0,
        ),
        max_stock_bar_length_m=12.0,
        allowed_shape_codes=("00", "11", "12", "13", "21", "25", "26", "31", "41", "51", "52", "63", "67", "77", "98", "99"),
        anchorage_clause="IS 456:2000 Cl. 26.2.1 & Cl. 26.2.5",
        seismic_clause="IS 13920:2016 Cl. 6, 7, 9 & 10",
        spacing_clause="IS 456:2000 Cl. 26.3",
    ),
    "US_ACI318_25_CRSI_31": CodeProfile(
        profile_id="US_ACI318_25_CRSI_31",
        jurisdiction="US",
        name="United States ACI (ACI CODE-318-25 + ACI PRC-315-18 + CRSI 31st Ed.)",
        concrete_design_code="ACI 318",
        concrete_edition="ACI CODE-318-25",
        seismic_code="ACI 318 Ch. 18",
        seismic_edition="ACI CODE-318-25 Ch. 18",
        material_standard="ASTM A615 / ASTM A706",
        scheduling_standard="CRSI Manual of Standard Practice, 31st Ed. (2024)",
        scheduling_guide="ACI PRC-315-18 Guide to Presenting Reinforcing Steel Design Details",
        amendments=(),
        effective_date="2026-12-15",
        units="mm",
        density_kg_m3=STEEL_DENSITY_KG_M3,
        nominal_mass_kg_per_m=_US_NOMINAL_MASS,
        allowed_rebar_grades=("Gr40", "Gr60", "Gr80", "Gr100"),
        yield_mpa_by_grade={"Gr40": 276.0, "Gr60": 414.0, "Gr80": 552.0, "Gr100": 690.0},
        nominal_cover_mm={
            "mild": 20,           # Non-exposed slabs/walls <= #11 bar
            "moderate": 40,       # Beams/columns not exposed (1.5 in ~ 38-40mm)
            "severe": 50,         # Exposed to weather/earth #6-#18 (2 in ~ 50mm)
            "very_severe": 50,
            "extreme": 75,
            "against_earth": 75,  # Cast against & permanently in contact with ground (3 in = 75mm)
            "column_min": 40,
            "beam_min": 40,
            "slab_min": 20,
            "footing_blinding_min": 50,
            "footing_earth_min": 75,
            "pile_min": 75,
            "wall_min": 20,
        },
        cover_reference_surface="outer_link_surface",
        cover_clause="ACI CODE-318-25 Table 20.5.1.3.1",
        plain_bond_tau_bd_mpa={"M20": 1.25, "M25": 1.45, "M30": 1.60, "M35": 1.75, "M40": 1.90, "M45": 2.00, "M50": 2.10, "M60": 2.20},
        deformed_bond_multiplier=1.6,
        compression_bond_multiplier=1.25,
        bundled_ld_factors={1: 1.0, 2: 1.0, 3: 1.20, 4: 1.33},  # ACI 318 Cl. 25.6.1.5
        column_rho_min=0.01,   # ACI 318 Cl. 10.6.1.1 (1% minimum)
        column_rho_max=0.08,   # ACI 318 Cl. 10.6.1.1 (8% maximum, practically <=4% at laps)
        column_rho_max_lap_section=0.04,
        beam_rho_max=0.025,
        slab_rho_min_deformed=0.0018,  # ACI 318 Table 24.4.3.2
        slab_rho_min_mild=0.0020,
        beam_side_face_web_depth_mm=900.0,  # ACI 318 Cl. 9.7.2.3 skin reinforcement
        min_abs_clear_spacing_mm=25.0,
        agg_clearance_adder_mm=8.0,  # 4/3 d_agg approximation -> max(25mm, db, 1.33 d_agg)
        min_vertical_layer_gap_mm=25.0,
        slab_max_spacing_mm=450.0,
        slab_max_spacing_factor_d=3.0,
        beam_stirrup_max_mid_mm=300.0,
        column_tie_max_spacing_mm=300.0,
        column_unsupported_bar_limit_mm=150.0,  # ACI 318 Cl. 25.7.2.3 (150mm clear without lateral support)
        seismic_beam_first_stirrup_max_mm=50.0,
        seismic_beam_hinge_d_mult=2.0,
        seismic_beam_min_pos_neg_ratio=0.5,
        seismic_beam_hook_angle_deg=135.0,
        seismic_beam_hook_min_d=6.0,   # ACI 318 Cl. 25.3.2 (max(6db, 75mm))
        seismic_beam_hook_min_mm=75.0,
        seismic_col_lo_min_mm=450.0,
        seismic_col_so_max_mm=150.0,
        seismic_col_so_b_divisor=4.0,
        seismic_col_so_db_mult=6.0,
        mandrel=MandrelRule(
            small_bar_threshold_mm=25.0,   # Up to #8 (25.4mm) -> 6db
            small_bar_mandrel_factor=6.0,
            large_bar_mandrel_factor=8.0,  # #9-#11 -> 8db
            stirrup_mandrel_factor=4.0,    # #3-#5 ties/stirrups -> 4db
            stirrup_large_threshold_mm=16.0,
            stirrup_large_mandrel_factor=6.0,
            min_straight_before_bend_d=4.0,
            clause_ref="ACI CODE-318-25 Table 25.3.1 & Table 25.3.2",
        ),
        tolerances=FabricationToleranceRule(
            standard_ref="CRSI MSP 31st Ed. / ACI 117",
            cut_length_tol_mm=25.0,
            bent_dim_le_1000_mm=13.0,  # +-1/2 inch typical US fabrication
            bent_dim_1000_to_2000_mm=13.0,
            bent_dim_gt_2000_mm=25.0,
            overall_link_tol_mm=10.0,
            hook_extension_tol_mm=13.0,
            placement_cover_plus_mm=10.0,
            placement_cover_minus_mm=10.0,  # subject to min cover envelope check
            placement_bar_pos_mm=13.0,
            placement_lap_minus_mm=25.0,
            formwork_tol_mm=6.0,
        ),
        max_stock_bar_length_m=12.19,  # 40 ft standard stock bar (60 ft special)
        allowed_shape_codes=("00", "11", "12", "13", "21", "25", "26", "31", "41", "51", "52", "63", "67", "77", "98", "99"),
        anchorage_clause="ACI CODE-318-25 Ch. 25.4 & Ch. 25.5",
        seismic_clause="ACI CODE-318-25 Ch. 18",
        spacing_clause="ACI CODE-318-25 Ch. 25.2",
    ),
    "UK_BS_EN1992_BS8666_2020": CodeProfile(
        profile_id="UK_BS_EN1992_BS8666_2020",
        jurisdiction="UK",
        name="United Kingdom BSI (BS EN 1992-1-1 UK NA + BS 8666:2020)",
        concrete_design_code="BS EN 1992-1-1",
        concrete_edition="BS EN 1992-1-1:2004+A1:2014 + UK NA",
        seismic_code="BS EN 1998-1 (PD 6698)",
        seismic_edition="BS EN 1998-1 + PD 6698",
        material_standard="BS 4449:2005+A3:2016 (B500B / B500C)",
        scheduling_standard="BS 8666:2020",
        scheduling_guide="IStructE / Concrete Society Standard Method of Detailing",
        amendments=("BS 8666:2020 supersedes BS 8666:2005",),
        effective_date="2026-12-15",
        units="mm",
        density_kg_m3=STEEL_DENSITY_KG_M3,
        nominal_mass_kg_per_m=_METRIC_NOMINAL_MASS,
        allowed_rebar_grades=("B500A", "B500B", "B500C"),
        yield_mpa_by_grade={"B500A": 500.0, "B500B": 500.0, "B500C": 500.0},
        nominal_cover_mm={
            "mild": 25,          # XC1: c_min,dur=15 + delta_c_dev=10 = 25mm
            "moderate": 35,      # XC3/XC4: 25 + 10 = 35mm
            "severe": 45,        # XD1/XS1: 35 + 10 = 45mm
            "very_severe": 55,   # XD3/XS3: 45 + 10 = 55mm
            "extreme": 65,
            "against_earth": 75, # EC2 §4.4.1.3(4) cast against unevenly prepared ground -> k2=75mm
            "column_min": 35,
            "beam_min": 35,
            "slab_min": 25,
            "footing_blinding_min": 50,
            "footing_earth_min": 75,
            "pile_min": 75,
            "wall_min": 30,
        },
        cover_reference_surface="outer_link_surface",
        cover_clause="BS EN 1992-1-1 §4.4.1 (c_nom = c_min + delta_c_dev)",
        plain_bond_tau_bd_mpa={"M20": 1.3, "M25": 1.5, "M30": 1.7, "M35": 1.9, "M40": 2.1, "M45": 2.2, "M50": 2.3, "M60": 2.5},
        deformed_bond_multiplier=1.6,
        compression_bond_multiplier=1.25,
        bundled_ld_factors={1: 1.0, 2: 1.10, 3: 1.25, 4: 1.40},
        column_rho_min=0.002,   # EC2 §9.5.2 (practically 0.4% UK NA)
        column_rho_max=0.04,    # EC2 §9.5.2(3) (0.04 away from laps, 0.08 at laps)
        column_rho_max_lap_section=0.08,
        beam_rho_max=0.04,
        slab_rho_min_deformed=0.0013,
        slab_rho_min_mild=0.0015,
        beam_side_face_web_depth_mm=1000.0,
        min_abs_clear_spacing_mm=20.0,
        agg_clearance_adder_mm=5.0,
        min_vertical_layer_gap_mm=20.0,
        slab_max_spacing_mm=300.0,
        slab_max_spacing_factor_d=3.0,
        beam_stirrup_max_mid_mm=300.0,
        column_tie_max_spacing_mm=300.0,
        column_unsupported_bar_limit_mm=150.0,
        seismic_beam_first_stirrup_max_mm=50.0,
        seismic_beam_hinge_d_mult=2.0,
        seismic_beam_min_pos_neg_ratio=0.5,
        seismic_beam_hook_angle_deg=135.0,
        seismic_beam_hook_min_d=10.0,
        seismic_beam_hook_min_mm=75.0,
        seismic_col_lo_min_mm=450.0,
        seismic_col_so_max_mm=100.0,
        seismic_col_so_b_divisor=3.0,
        seismic_col_so_db_mult=6.0,
        mandrel=MandrelRule(
            small_bar_threshold_mm=16.0,
            small_bar_mandrel_factor=4.0,   # BS 8666:2020 Table 2
            large_bar_mandrel_factor=7.0,
            stirrup_mandrel_factor=4.0,
            stirrup_large_threshold_mm=16.0,
            stirrup_large_mandrel_factor=7.0,
            min_straight_before_bend_d=5.0,
            clause_ref="BS 8666:2020 Table 2 / EN 1992-1-1 §8.3",
        ),
        tolerances=FabricationToleranceRule(
            standard_ref="BS 8666:2020 Table 4 & BS EN 13670",
            cut_length_tol_mm=25.0,
            bent_dim_le_1000_mm=5.0,
            bent_dim_1000_to_2000_mm=5.0,
            bent_dim_gt_2000_mm=10.0,
            overall_link_tol_mm=5.0,
            hook_extension_tol_mm=10.0,
            placement_cover_plus_mm=10.0,
            placement_cover_minus_mm=5.0,
            placement_bar_pos_mm=10.0,
            placement_lap_minus_mm=20.0,
            formwork_tol_mm=5.0,
        ),
        max_stock_bar_length_m=12.0,
        allowed_shape_codes=("00", "11", "12", "13", "14", "15", "21", "25", "26", "31", "41", "51", "52", "63", "67", "77", "98", "99"),
        anchorage_clause="BS EN 1992-1-1 §8.4 & §8.7",
        seismic_clause="BS EN 1998-1 §5.4 / §5.5",
        spacing_clause="BS EN 1992-1-1 §8.2",
    ),
    "EU_EN1992_ISO3766_2003": CodeProfile(
        profile_id="EU_EN1992_ISO3766_2003",
        jurisdiction="EU",
        name="Eurocode (EN 1992-1-1 + EN 1998-1 + ISO 3766:2003)",
        concrete_design_code="EN 1992-1-1",
        concrete_edition="EN 1992-1-1:2004+A1:2014 (Eurocode 2)",
        seismic_code="EN 1998-1",
        seismic_edition="EN 1998-1:2004 (DCM / DCH)",
        material_standard="EN 10080 (B500B / B500C)",
        scheduling_standard="ISO 3766:2003 (Confirmed June 2026)",
        scheduling_guide="ISO 3766 Simplified Representation & Scheduling",
        amendments=("ISO 3766:2003 R2026",),
        effective_date="2026-12-15",
        units="mm",
        density_kg_m3=STEEL_DENSITY_KG_M3,
        nominal_mass_kg_per_m=_METRIC_NOMINAL_MASS,
        allowed_rebar_grades=("B500A", "B500B", "B500C"),
        yield_mpa_by_grade={"B500A": 500.0, "B500B": 500.0, "B500C": 500.0},
        nominal_cover_mm={
            "mild": 25,
            "moderate": 35,
            "severe": 45,
            "very_severe": 55,
            "extreme": 65,
            "against_earth": 75,
            "column_min": 35,
            "beam_min": 35,
            "slab_min": 25,
            "footing_blinding_min": 50,
            "footing_earth_min": 75,
            "pile_min": 75,
            "wall_min": 30,
        },
        cover_reference_surface="outer_link_surface",
        cover_clause="EN 1992-1-1 §4.4.1",
        plain_bond_tau_bd_mpa={"M20": 1.3, "M25": 1.5, "M30": 1.7, "M35": 1.9, "M40": 2.1, "M45": 2.2, "M50": 2.3, "M60": 2.5},
        deformed_bond_multiplier=1.6,
        compression_bond_multiplier=1.25,
        bundled_ld_factors={1: 1.0, 2: 1.10, 3: 1.25, 4: 1.40},
        column_rho_min=0.002,
        column_rho_max=0.04,
        column_rho_max_lap_section=0.08,
        beam_rho_max=0.04,
        slab_rho_min_deformed=0.0013,
        slab_rho_min_mild=0.0015,
        beam_side_face_web_depth_mm=1000.0,
        min_abs_clear_spacing_mm=20.0,
        agg_clearance_adder_mm=5.0,
        min_vertical_layer_gap_mm=20.0,
        slab_max_spacing_mm=300.0,
        slab_max_spacing_factor_d=3.0,
        beam_stirrup_max_mid_mm=300.0,
        column_tie_max_spacing_mm=300.0,
        column_unsupported_bar_limit_mm=150.0,
        seismic_beam_first_stirrup_max_mm=50.0,
        seismic_beam_hinge_d_mult=2.0,
        seismic_beam_min_pos_neg_ratio=0.5,
        seismic_beam_hook_angle_deg=135.0,
        seismic_beam_hook_min_d=10.0,
        seismic_beam_hook_min_mm=75.0,
        seismic_col_lo_min_mm=450.0,
        seismic_col_so_max_mm=100.0,
        seismic_col_so_b_divisor=3.0,
        seismic_col_so_db_mult=6.0,
        mandrel=MandrelRule(
            small_bar_threshold_mm=16.0,
            small_bar_mandrel_factor=4.0,
            large_bar_mandrel_factor=7.0,
            stirrup_mandrel_factor=4.0,
            stirrup_large_threshold_mm=16.0,
            stirrup_large_mandrel_factor=7.0,
            min_straight_before_bend_d=5.0,
            clause_ref="EN 1992-1-1 Table 8.1N & ISO 3766:2003",
        ),
        tolerances=FabricationToleranceRule(
            standard_ref="EN 13670 Execution Class 2 & ISO 3766",
            cut_length_tol_mm=25.0,
            bent_dim_le_1000_mm=5.0,
            bent_dim_1000_to_2000_mm=10.0,
            bent_dim_gt_2000_mm=15.0,
            overall_link_tol_mm=5.0,
            hook_extension_tol_mm=10.0,
            placement_cover_plus_mm=10.0,
            placement_cover_minus_mm=5.0,
            placement_bar_pos_mm=10.0,
            placement_lap_minus_mm=20.0,
            formwork_tol_mm=5.0,
        ),
        max_stock_bar_length_m=12.0,
        allowed_shape_codes=("00", "11", "12", "13", "21", "25", "26", "31", "41", "51", "52", "63", "67", "77", "98", "99"),
        anchorage_clause="EN 1992-1-1 §8.4 & §8.7",
        seismic_clause="EN 1998-1 §5.4 / §5.5",
        spacing_clause="EN 1992-1-1 §8.2",
    ),
}

_JURISDICTION_DEFAULT_PROFILE: dict[str, CodeProfileId] = {
    "IN": "IN_IS456_2000_IS13920_2016",
    "US": "US_ACI318_25_CRSI_31",
    "UK": "UK_BS_EN1992_BS8666_2020",
    "EU": "EU_EN1992_ISO3766_2003",
}


def resolve_code_profile(
    code_profile_id: str | None = None,
    *,
    jurisdiction: str | None = None,
) -> CodeProfile:
    """Resolve an explicit CodeProfile without mixing rules across national systems."""
    if code_profile_id:
        key = str(code_profile_id).strip()
        if key in CODE_PROFILES:
            return CODE_PROFILES[key]  # type: ignore[index]
        # Allow short jurisdiction code aliases safely
        up = key.upper()
        if up in _JURISDICTION_DEFAULT_PROFILE:
            return CODE_PROFILES[_JURISDICTION_DEFAULT_PROFILE[up]]
        raise ValueError(f"Unsupported reinforcement CodeProfile: {code_profile_id!r}. No cross-code fallback allowed.")
    jur = (jurisdiction or "IN").strip().upper()
    if jur not in _JURISDICTION_DEFAULT_PROFILE:
        raise ValueError(f"Unsupported jurisdiction for reinforcement CodeProfile: {jurisdiction!r}")
    return CODE_PROFILES[_JURISDICTION_DEFAULT_PROFILE[jur]]


def resolve_nominal_mass_kg_per_m(dia_mm: float, profile: CodeProfile) -> float:
    """Return nominal mass per metre (kg/m) from profile's material product standard, or exact steel area fallback."""
    key = int(round(float(dia_mm)))
    if abs(float(dia_mm) - key) <= 0.35 and key in profile.nominal_mass_kg_per_m:
        return profile.nominal_mass_kg_per_m[key]
    return round(STEEL_DENSITY_KG_M3 * (3.141592653589793 * ((float(dia_mm) / 1000.0) * 0.5) ** 2), 4)


def resolve_required_cover_mm(
    profile: CodeProfile,
    *,
    member_type: str = "beam",
    exposure_class: ExposureClass = "moderate",
    face: str = "side",
    fire_rating_min: int | None = None,
) -> dict[str, Any]:
    """Compute required cover (mm) per face, exposure, and casting condition with clause trace."""
    mtype = member_type.lower()
    exp_cov = float(profile.nominal_cover_mm.get(exposure_class, 30))
    mem_key = {
        "beam": "beam_min",
        "girder": "beam_min",
        "prestressed_girder": "beam_min",
        "column": "column_min",
        "pier": "column_min",
        "slab": "slab_min",
        "footing": "footing_earth_min" if (exposure_class == "against_earth" or face in ("bottom", "soil")) else "footing_blinding_min",
        "pile_cap": "footing_earth_min" if face in ("bottom", "soil") else "footing_blinding_min",
        "pile": "pile_min",
        "shear_wall": "wall_min",
    }.get(mtype, "beam_min")
    mem_min = float(profile.nominal_cover_mm.get(mem_key, 30))
    req = max(exp_cov, mem_min)
    if exposure_class == "against_earth" or face == "soil":
        req = max(req, float(profile.nominal_cover_mm.get("against_earth", 75)))
    if fire_rating_min is not None and fire_rating_min >= 120:
        # High fire resistance (2 hr+): enforce minimum 35-45mm per beam/col/slab envelope
        fire_min = 45.0 if "beam" in mtype or "col" in mtype else 35.0
        req = max(req, fire_min)
    return {
        "required_cover_mm": req,
        "exposure_cover_mm": exp_cov,
        "member_min_cover_mm": mem_min,
        "reference_surface": profile.cover_reference_surface,
        "clause_ref": profile.cover_clause,
    }


def serialize_code_profile_summary(profile: CodeProfile) -> dict[str, Any]:
    return {
        "profile_id": profile.profile_id,
        "jurisdiction": profile.jurisdiction,
        "name": profile.name,
        "concrete_design_code": profile.concrete_design_code,
        "concrete_edition": profile.concrete_edition,
        "seismic_code": profile.seismic_code,
        "seismic_edition": profile.seismic_edition,
        "material_standard": profile.material_standard,
        "scheduling_standard": profile.scheduling_standard,
        "scheduling_guide": profile.scheduling_guide,
        "amendments": list(profile.amendments),
        "effective_date": profile.effective_date,
        "units": profile.units,
        "allowed_rebar_grades": list(profile.allowed_rebar_grades),
        "cover_reference_surface": profile.cover_reference_surface,
        "mandrel_clause": profile.mandrel.clause_ref,
        "tolerance_standard": profile.tolerances.standard_ref,
    }
