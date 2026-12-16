"""Hydraulic, Marine, Industrial & Energy Universal Catalog (Plan 08 §8.1-8.5).

Covers Collection 7 remaining infrastructure groups (COMP-C07-005 Dams/Hydraulic,
COMP-C07-006 Coastal/Marine/Offshore, COMP-C07-007 Energy/Power/Telecom,
COMP-C07-009 Water/Wastewater & Solid Waste Treatment) plus Industrial Systems
across 5 families:
  1. Dams, Canals & Hydraulic Works (`dams_hydraulic`)
  2. Water, Wastewater & Environmental (`water_env`)
  3. Coastal, Marine & Offshore Structures (`marine`)
  4. Industrial Process & Storage Systems (`industrial`)
  5. Energy, Power & Telecommunications (`energy_telecom`)
"""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
)

SPECIAL_INFRA_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "dams_hydraulic", "label": "Dams & Hydraulics", "discipline": "STR"},
    {"id": "water_env", "label": "Water & Waste Treatment", "discipline": "ENV"},
    {"id": "marine", "label": "Marine & Offshore", "discipline": "STR"},
    {"id": "industrial", "label": "Industrial & Process", "discipline": "IND"},
    {"id": "energy_telecom", "label": "Energy & Telecom", "discipline": "ENG"},
)


def _sv(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    length: float | None = None,
    od: float | None = None,
    wall: float | None = None,
    crest_w_m: float | None = None,
    crest_el_m: float | None = None,
    water_el_m: float | None = None,
    head_m: float | None = None,
    tank_d_m: float | None = None,
    shell_t_m: float | None = None,
    tower_h_m: float | None = None,
    top_d_m: float | None = None,
    base_d_m: float | None = None,
    armor: str | None = None,
    crane_kn: float | None = None,
    mw: float | None = None,
    grade: str = "Special Civil Spec",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "length_mm": length,
        "outer_diameter_mm": od,
        "wall_thickness_mm": wall,
        "crest_width_m": crest_w_m,
        "crest_elevation_m": crest_el_m,
        "water_level_m": water_el_m,
        "hydraulic_head_m": head_m,
        "tank_diameter_m": tank_d_m,
        "shell_thickness_m": shell_t_m,
        "tower_height_m": tower_h_m,
        "top_diameter_m": top_d_m,
        "base_diameter_m": base_d_m,
        "armor_unit_type": armor,
        "crane_capacity_kn": crane_kn,
        "rated_mw": mw,
        "grade": grade,
    }


def _mat(mat_id: str, family: str, standard: str, density: float, finish: str) -> dict[str, Any]:
    return {
        "material_id": mat_id,
        "family": family,
        "standard": standard,
        "density_kg_m3": density,
        "finish": finish,
    }


def _app(color: str, roughness: float = 0.68, metalness: float = 0.14, finish: str = "heavy_civil") -> dict[str, Any]:
    return {
        "color": color,
        "roughness": roughness,
        "metalness": metalness,
        "finish": finish,
    }


SPECIAL_INFRA_CATALOG_ITEMS: list[dict[str, Any]] = [
    # =========================================================================
    # 8.1 DAMS, CANALS & HYDRAULIC WORKS (dams_hydraulic)
    # =========================================================================
    {
        "catalog_id": "si.hyd.gravity_dam_monolith",
        "family": "dams_hydraulic",
        "discipline": "STR",
        "name": "Mass Concrete Gravity / Arch / Buttress Dam Monolith",
        "profile": "hyd_dam_monolith",
        "category": "dam_body",
        "structural_tier": "primary_structural_core",
        "layer_group": "dams",
        "ifc_entity": "IfcWall",
        "ifc_predefined_type": "RETAININGWALL",
        "uniformat_code": "G90",
        "uniclass_code": "Ss_25_70",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["USACE EM 1110-2-2200", "IS 6512", "USBR Gravity Dams"],
        "material": _mat("conc-mass-m25", "concrete", "IS 6512 Mass Concrete", 2400.0, "mass_concrete"),
        "appearance": _app("#9CA3AF", 0.85, 0.04, "mass_concrete"),
        "variants": [
            _sv("DAM-GRAV-30H", "Gravity Monolith 30m H (Crest 5m, Base 22m)", w=22000, h=30000, thk=22000, length=15000, crest_w_m=5.0, crest_el_m=30.0, water_el_m=27.0, head_m=27.0, grade="M25 Mass Conc"),
            _sv("DAM-EMB-25H", "Zoned Rockfill Embankment 25m H + Clay Core", w=95000, h=25000, thk=95000, length=30000, crest_w_m=8.0, crest_el_m=25.0, water_el_m=22.0, head_m=22.0, grade="Zoned Rockfill"),
        ],
    },
    {
        "catalog_id": "si.hyd.spillway_gate",
        "family": "dams_hydraulic",
        "discipline": "STR",
        "name": "Ogee Spillway Chute, Radial Tainter Gate & Stilling Basin",
        "profile": "hyd_dam_monolith",
        "category": "spillway",
        "structural_tier": "primary_structural_core",
        "layer_group": "spillways",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "SPILLWAY",
        "uniformat_code": "G90",
        "uniclass_code": "Ss_50_30",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["USBR Design of Small Dams", "IS 6934", "DIN 19704"],
        "material": _mat("conc-m40-abr", "concrete", "ACI 210R Cavitation-Res", 2450.0, "hydraulic_concrete"),
        "appearance": _app("#60A5FA", 0.55, 0.18, "spillway_gate"),
        "variants": [
            _sv("OGEE-12M-TAINTER", "Ogee Spillway Bay 12m + Radial Gate", w=20000, h=24000, thk=20000, length=12000, crest_w_m=6.0, water_el_m=22.0, head_m=3.2, grade="M40 / S355 Gate"),
            _sv("STILL-BASIN-III", "USBR Type III Stilling Basin + Baffle Blocks", w=26000, h=3000, thk=26000, length=16000, crest_w_m=24000, grade="M40 Reinforced"),
        ],
    },
    {
        "catalog_id": "si.hyd.penstock_surge",
        "family": "dams_hydraulic",
        "discipline": "STR",
        "name": "Steel Penstock with Stiffener Rings & Surge Tank",
        "profile": "hyd_penstock",
        "category": "penstock",
        "structural_tier": "primary_structural_core",
        "layer_group": "penstocks",
        "ifc_entity": "IfcPipeSegment",
        "ifc_predefined_type": "RIGIDSEGMENT",
        "uniformat_code": "G30",
        "uniclass_code": "Ss_50_40",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["ASCE Manuals & Reports No. 79", "ASME BPVC Sec VIII"],
        "material": _mat("steel-s355-pen", "steel", "ASTM A516 Gr70 / EN 10025", STEEL_DENSITY_KG_M3, "epoxy_steel"),
        "appearance": _app("#38BDF8", 0.38, 0.72, "coated_steel"),
        "variants": [
            _sv("PEN-3.2M-32MM", "High-Head Steel Penstock (3.2m OD, 32mm Thk)", w=3200, h=3200, thk=3200, length=24000, od=3200, wall=32, shell_t_m=0.032, head_m=120.0, grade="S355/A516"),
            _sv("INTAKE-TOWER-28M", "Submerged Intake Tower + Trash Racks (6m D)", w=6000, h=28000, thk=6000, length=6000, od=6000, wall=500, tank_d_m=6.0, shell_t_m=0.5, tower_h_m=28.0, grade="M40/SS316"),
        ],
    },
    {
        "catalog_id": "si.hyd.canal_lock",
        "family": "dams_hydraulic",
        "discipline": "CIV",
        "name": "Trapezoidal Lined Canal, Regulator, Aqueduct & Navigation Lock",
        "profile": "hyd_canal_lining",
        "category": "canal",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "canals",
        "ifc_entity": "IfcCourse",
        "ifc_predefined_type": "CANAL",
        "uniformat_code": "G90",
        "uniclass_code": "Ss_50_20",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["IS 3873 Canal Lining", "USACE EM 1110-2-2602"],
        "material": _mat("conc-m25-lining", "concrete", "IS 3873", 2400.0, "slipform_canal"),
        "appearance": _app("#CBD5E1", 0.78, 0.05, "canal_lining"),
        "variants": [
            _sv("CANAL-12M-LINED", "Lined Power Canal Seg (12m Top W x 4.5m D)", w=12000, h=4500, thk=200, length=25000, grade="M25 Slipform"),
            _sv("LOCK-18M-CHAMBER", "Navigation Lock Chamber & Miter Gates (18m W)", w=20000, h=14000, thk=2500, length=45000, grade="M35 Marine"),
        ],
    },
    # =========================================================================
    # 8.2 WATER, WASTEWATER & ENVIRONMENTAL INFRASTRUCTURE (water_env)
    # =========================================================================
    {
        "catalog_id": "si.wat.overhead_esr",
        "family": "water_env",
        "discipline": "STR",
        "name": "Intze Overhead Water Tank (ESR) & Staging Tower",
        "profile": "wat_tank_shell",
        "category": "water_tank",
        "structural_tier": "primary_structural_core",
        "layer_group": "water_tanks",
        "ifc_entity": "IfcTank",
        "ifc_predefined_type": "VESSEL",
        "uniformat_code": "G30",
        "uniclass_code": "Ss_55_30",
        "coverage_registry_ids": ["COMP-C07-009"],
        "standards": ["IS 3370", "AWWA D110", "ACI 350"],
        "material": _mat("conc-m35-wt", "concrete", "IS 3370 Water-Retaining", 2450.0, "watertight_concrete"),
        "appearance": _app("#E0F2FE", 0.62, 0.08, "water_tower"),
        "variants": [
            _sv("ESR-1000KL-18M", "1000 KL Intze Tank (12.4m D, 18m Staging)", w=12400, h=25000, thk=240, length=12400, tank_d_m=12.4, shell_t_m=0.24, tower_h_m=25.0, water_el_m=23.5, head_m=6.0, grade="M35 Liquid-Ret"),
            _sv("GLSR-2500KL", "2500 KL Circular Ground Reservoir (22m D)", w=22000, h=7000, thk=300, length=22000, tank_d_m=22.0, shell_t_m=0.30, tower_h_m=7.0, head_m=6.5, grade="M35 Prestressed"),
        ],
    },
    {
        "catalog_id": "si.wat.clarifier_digester",
        "family": "water_env",
        "discipline": "ENV",
        "name": "Circular Clarifier Basin, Scraper Bridge & Anaerobic Digester",
        "profile": "wat_tank_shell",
        "category": "treatment_basin",
        "structural_tier": "primary_structural_core",
        "layer_group": "treatment_plant",
        "ifc_entity": "IfcTank",
        "ifc_predefined_type": "STORAGE",
        "uniformat_code": "G30",
        "uniclass_code": "Ss_55_50",
        "coverage_registry_ids": ["COMP-C07-009"],
        "standards": ["ACI 350 Environmental", "CPHEEO Manual", "EN 12255"],
        "material": _mat("conc-m35-sulfate", "concrete", "ACI 350 Sulfate-Res", 2450.0, "epoxy_lined"),
        "appearance": _app("#94A3B8", 0.66, 0.12, "treatment_concrete"),
        "variants": [
            _sv("CLAR-24M-SCRAPER", "24m Radial Clarifier Basin + Steel Scraper Bridge", w=24000, h=4800, thk=300, length=24000, tank_d_m=24.0, shell_t_m=0.30, tower_h_m=4.8, grade="M35/SS304"),
            _sv("DIGEST-EGG-16M", "Anaerobic Digester Cylinder/Egg (16m D x 18m H)", w=16000, h=18000, thk=400, length=16000, tank_d_m=16.0, shell_t_m=0.40, tower_h_m=18.0, grade="M40 Gas-Tight"),
        ],
    },
    {
        "catalog_id": "si.wat.pumping_landfill",
        "family": "water_env",
        "discipline": "ENV",
        "name": "Pumping Station, Aeration Basin & Sanitary Landfill Liner Cell",
        "profile": "hyd_canal_lining",
        "category": "landfill_basin",
        "structural_tier": "subsurface_foundation",
        "layer_group": "environmental",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "G30",
        "uniclass_code": "Ss_55_70",
        "coverage_registry_ids": ["COMP-C07-009"],
        "standards": ["USEPA Subtitle D", "CPCB Landfill Guidelines"],
        "material": _mat("hdpe-clay-liner", "polymer", "GRI GM13 HDPE / Clay", 1650.0, "geomembrane_cell"),
        "appearance": _app("#334155", 0.85, 0.05, "landfill_liner"),
        "variants": [
            _sv("LANDFILL-60x40-HDPE", "Composite Clay + 2.0mm HDPE Landfill Cell (60x40m)", w=40000, h=1200, thk=1200, length=60000, grade="GRI GM13 HDPE"),
            _sv("AERATION-BASIN-30x15", "Diffused Aeration & Filter Basin (30x15x5.5m)", w=15000, h=5500, thk=350, length=30000, grade="M35 ACI 350"),
        ],
    },
    # =========================================================================
    # 8.3 COASTAL, MARINE & OFFSHORE STRUCTURES (marine)
    # =========================================================================
    {
        "catalog_id": "si.mar.quay_jetty",
        "family": "marine",
        "discipline": "STR",
        "name": "Piled / Caisson Quay Wall, Jetty Deck, Fender & Mooring Bollard",
        "profile": "structural_footing",
        "category": "quay_wall",
        "structural_tier": "primary_structural_core",
        "layer_group": "marine_structures",
        "ifc_entity": "IfcWall",
        "ifc_predefined_type": "RETAININGWALL",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_80",
        "coverage_registry_ids": ["COMP-C07-006"],
        "standards": ["BS 6349 Maritime Structures", "PIANC Guidelines"],
        "material": _mat("conc-m45-marine", "concrete", "BS 6349 XS3 Marine", 2450.0, "marine_concrete"),
        "appearance": _app("#78716C", 0.82, 0.06, "marine_quay"),
        "variants": [
            _sv("QUAY-CAISSON-16M", "Concrete Caisson Quay Wall Unit (20m L x 14m W x 16m H)", w=14000, h=16000, thk=14000, length=20000, water_el_m=12.0, grade="XS3 M45 Marine"),
            _sv("JETTY-PILE-FENDER", "Piled Trestle Jetty Deck + Cone Fender + 100t Bollard", w=12000, h=2200, thk=12000, length=24000, grade="M45/Rubber"),
        ],
    },
    {
        "catalog_id": "si.mar.breakwater_tetrapod",
        "family": "marine",
        "discipline": "STR",
        "name": "Rubble-Mound Breakwater Core & Precast Tetrapod Armor Unit",
        "profile": "mar_breakwater_armor",
        "category": "breakwater",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "breakwater",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "BREAKWATER",
        "uniformat_code": "G90",
        "uniclass_code": "Ss_50_80",
        "coverage_registry_ids": ["COMP-C07-006"],
        "standards": ["USACE Shore Protection / CEM", "CIRIA Rock Manual"],
        "material": _mat("conc-m40-armor", "concrete", "CEM Breakwater Armor", 2400.0, "tetrapod_armor"),
        "appearance": _app("#A8A29E", 0.90, 0.03, "armor_stone"),
        "variants": [
            _sv("BW-TETRAPOD-12T", "12-Ton Precast Concrete Tetrapod Armor Unit", w=3200, h=3000, thk=3200, length=3200, armor="Tetrapod-12t", grade="M40 Fiber-Conc"),
            _sv("BW-MOUND-30M", "Rubble-Mound Breakwater Section (30m Base x 10m H)", w=30000, h=10000, thk=30000, length=25000, armor="Quarry+Tetrapod", grade="Granite/M40"),
        ],
    },
    {
        "catalog_id": "si.mar.offshore_jacket",
        "family": "marine",
        "discipline": "STR",
        "name": "Offshore Wind Monopile / Steel Jacket & Topside Deck",
        "profile": "wat_tank_shell",
        "category": "offshore_structure",
        "structural_tier": "primary_structural_core",
        "layer_group": "offshore",
        "ifc_entity": "IfcPile",
        "ifc_predefined_type": "DRIVEN",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_85",
        "coverage_registry_ids": ["COMP-C07-006"],
        "standards": ["DNV-ST-0126", "API RP 2A-WSD"],
        "material": _mat("steel-s355ml-off", "steel", "EN 10225 S355G10+M", STEEL_DENSITY_KG_M3, "marine_epoxy_yellow"),
        "appearance": _app("#EAB308", 0.42, 0.65, "offshore_yellow"),
        "variants": [
            _sv("MONOPILE-7.5M-55H", "Offshore XXL Monopile + Transition Piece (7.5m D)", w=7500, h=55000, thk=85, length=7500, tank_d_m=7.5, base_d_m=7.5, top_d_m=6.5, shell_t_m=0.085, tower_h_m=55.0, water_el_m=32.0, grade="S355G10"),
            _sv("JACKET-4LEG-45H", "4-Leg Braced Offshore Jacket Substructure", w=18000, h=45000, thk=45, length=18000, tank_d_m=18.0, shell_t_m=0.35, tower_h_m=45.0, grade="S355J2"),
        ],
    },
    # =========================================================================
    # 8.4 INDUSTRIAL PROCESS & STORAGE SYSTEMS (industrial)
    # =========================================================================
    {
        "catalog_id": "si.ind.crane_factory_bay",
        "family": "industrial",
        "discipline": "IND",
        "name": "Heavy Industrial Factory Bay with EOT Crane Girder Runway",
        "profile": "i_section",
        "category": "crane_bay",
        "structural_tier": "primary_structural_core",
        "layer_group": "industrial_frames",
        "ifc_entity": "IfcBeam",
        "ifc_predefined_type": "JOIST",
        "uniformat_code": "B10",
        "uniclass_code": "Ss_25_30",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["IS 807", "CMAA Spec 70", "AISC Design Guide 7"],
        "material": _mat("steel-e350-crane", "steel", "IS 2062 E350 / ASTM A992", STEEL_DENSITY_KG_M3, "industrial_yellow"),
        "appearance": _app("#F59E0B", 0.38, 0.72, "crane_girder"),
        "variants": [
            _sv("CRANE-GIRDER-25T", "250 kN EOT Crane Runway Box/Plate Girder (8m Bay)", w=450, h=950, thk=24, length=8000, crane_kn=250.0, grade="E350 Welded"),
        ],
    },
    {
        "catalog_id": "si.ind.silo_api_tank",
        "family": "industrial",
        "discipline": "IND",
        "name": "Cylindrical Cement Silo & API 650 Steel Bulk Storage Tank",
        "profile": "ind_silo_cooling_tower",
        "category": "silo_tank",
        "structural_tier": "primary_structural_core",
        "layer_group": "silos_tanks",
        "ifc_entity": "IfcTank",
        "ifc_predefined_type": "STORAGE",
        "uniformat_code": "G30",
        "uniclass_code": "Ss_55_30",
        "coverage_registry_ids": ["COMP-C07-009"],
        "standards": ["ACI 313 Silos", "API 650 Storage Tanks"],
        "material": _mat("steel-api650", "steel", "API 650 / ACI 313", STEEL_DENSITY_KG_M3, "industrial_coated"),
        "appearance": _app("#CBD5E1", 0.44, 0.58, "tank_steel"),
        "variants": [
            _sv("API650-TANK-18D", "API 650 Atmospheric Steel Tank (18m D x 14m H)", w=18000, h=14000, thk=16, length=18000, base_d_m=18.0, top_d_m=18.0, shell_t_m=0.016, tower_h_m=14.0, grade="A36/A516"),
            _sv("SILO-CONC-12Dx32H", "Slipformed Concrete Material Silo (12m D x 32m H)", w=12000, h=32000, thk=320, length=12000, base_d_m=12.0, top_d_m=12.0, shell_t_m=0.32, tower_h_m=32.0, grade="M40 ACI 313"),
        ],
    },
    {
        "catalog_id": "si.ind.pipe_rack_conveyor",
        "family": "industrial",
        "discipline": "IND",
        "name": "Multi-Tier Process Pipe Rack & Enclosed Conveyor Truss Gallery",
        "profile": "i_section",
        "category": "pipe_rack",
        "structural_tier": "primary_structural_core",
        "layer_group": "pipe_racks",
        "ifc_entity": "IfcMember",
        "ifc_predefined_type": "TRUSS",
        "uniformat_code": "B10",
        "uniclass_code": "Ss_25_35",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["PIP STC01015", "ASCE Pipe Rack Guidelines"],
        "material": _mat("steel-galv-rack", "steel", "ASTM A992 / IS 2062", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#64748B", 0.40, 0.78, "galv_steel"),
        "variants": [
            _sv("PRACK-2TIER-6Mx9H", "Two-Tier Steel Pipe Rack Module (6m W x 9m H)", w=6000, h=9000, thk=350, length=8000, grade="E350 Galv"),
            _sv("CONVEYOR-TRUSS-24M", "Inclined Belt Conveyor Truss Gallery Span (24m)", w=4200, h=3800, thk=250, length=24000, grade="E350 Tubular"),
        ],
    },
    {
        "catalog_id": "si.ind.chimney_cooling_tower",
        "family": "industrial",
        "discipline": "IND",
        "name": "Hyperbolic Natural-Draft Cooling Tower & Tall RCC Chimney",
        "profile": "ind_silo_cooling_tower",
        "category": "cooling_tower",
        "structural_tier": "primary_structural_core",
        "layer_group": "industrial_towers",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "COOLINGTOWER",
        "uniformat_code": "D30",
        "uniclass_code": "Ss_65_40",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["ACI 307 Chimneys", "VGB R 610U Cooling Towers"],
        "material": _mat("conc-m40-shell", "concrete", "ACI 307 / VGB", 2450.0, "slipform_shell"),
        "appearance": _app("#D6D3D1", 0.78, 0.05, "cooling_shell"),
        "variants": [
            _sv("NDCT-HYPER-95H", "Hyperbolic Cooling Tower (68m Base, 42m Top, 95m H)", w=68000, h=95000, thk=280, length=68000, base_d_m=68.0, top_d_m=42.0, shell_t_m=0.28, tower_h_m=95.0, grade="M40 VGB"),
            _sv("CHIMNEY-RCC-110H", "Multiflue RCC Industrial Chimney (10m Base, 5m Top, 110m H)", w=10000, h=110000, thk=420, length=10000, base_d_m=10.0, top_d_m=5.0, shell_t_m=0.42, tower_h_m=110.0, grade="M40 ACI 307"),
        ],
    },
    # =========================================================================
    # 8.5 ENERGY, POWER & TELECOMMUNICATIONS INFRASTRUCTURE (energy_telecom)
    # =========================================================================
    {
        "catalog_id": "si.eng.solar_pv_tracker",
        "family": "energy_telecom",
        "discipline": "ENG",
        "name": "Utility-Scale Solar PV Single-Axis Tracker & BESS Container Pad",
        "profile": "eng_solar_array",
        "category": "solar_pv",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "solar_energy",
        "ifc_entity": "IfcSolarDevice",
        "ifc_predefined_type": "SOLARPANEL",
        "uniformat_code": "D50",
        "uniclass_code": "Pr_60_70",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["IEC 61215 / 61730", "ASCE 7 Wind on PV"],
        "material": _mat("si-pv-galv", "composite", "IEC 61215 Mono-PERC/Galv", 2400.0, "pv_glass_dark"),
        "appearance": _app("#1E3A8A", 0.25, 0.45, "solar_panel"),
        "variants": [
            _sv("PV-TRACKER-2P-28M", "Single-Axis 2P Solar Tracker Table (28m x 4.4m, 25kWp)", w=4400, h=2100, thk=120, length=28000, mw=0.025, grade="Galv Steel + Mono-Si"),
            _sv("BESS-40FT-4MWH", "Utility BESS 40ft Container & Concrete Skid Pad", w=2440, h=2900, thk=2440, length=12200, mw=4.0, grade="UL 9540A / M35 Pad"),
        ],
    },
    {
        "catalog_id": "si.eng.wind_turbine",
        "family": "energy_telecom",
        "discipline": "ENG",
        "name": "Onshore Wind Turbine Tubular Tower, Nacelle & 3-Blade Rotor",
        "profile": "eng_wind_tower",
        "category": "wind_turbine",
        "structural_tier": "primary_structural_core",
        "layer_group": "wind_energy",
        "ifc_entity": "IfcTower",
        "ifc_predefined_type": "WINDTURBINE",
        "uniformat_code": "D50",
        "uniclass_code": "Ss_65_60",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["IEC 61400-1", "DNV-ST-0126"],
        "material": _mat("steel-s355-wtg", "steel", "EN 10025 S355J2 / GFRP", STEEL_DENSITY_KG_M3, "turbine_white"),
        "appearance": _app("#F8FAFC", 0.35, 0.25, "turbine_coating"),
        "variants": [
            _sv("WTG-4.2MW-105H", "4.2 MW Wind Turbine (105m Hub, 4.5m Base, 3.0m Top)", w=4500, h=105000, thk=35, length=4500, base_d_m=4.5, top_d_m=3.0, shell_t_m=0.035, tower_h_m=105.0, mw=4.2, grade="S355J2+GFRP"),
            _sv("WTG-FOUND-OCT20M", "Octagon Raft WTG Foundation + Anchor Bolt Cage (20m)", w=20000, h=3200, thk=20000, length=20000, base_d_m=20.0, top_d_m=6.0, shell_t_m=3.2, tower_h_m=3.2, grade="M45 Anchor Cage"),
        ],
    },
    {
        "catalog_id": "si.eng.switchyard_pylon",
        "family": "energy_telecom",
        "discipline": "ENG",
        "name": "HV Lattice Transmission Pylon, Switchyard Gantry & Telecom Tower",
        "profile": "eng_lattice_pylon",
        "category": "transmission_telecom",
        "structural_tier": "primary_structural_core",
        "layer_group": "power_grid",
        "ifc_entity": "IfcTower",
        "ifc_predefined_type": "TRANSMISSION",
        "uniformat_code": "D50",
        "uniclass_code": "Ss_65_50",
        "coverage_registry_ids": ["COMP-C07-007"],
        "standards": ["ASCE 10-15", "TIA-222-H", "IEC 60826"],
        "material": _mat("steel-galv-lattice", "steel", "ASTM A572 Gr50 / IS 802", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#94A3B8", 0.36, 0.80, "galv_lattice"),
        "variants": [
            _sv("PYLON-220KV-32H", "220kV Double-Circuit Lattice Pylon (32m H)", w=6500, h=32000, thk=6500, length=6500, tower_h_m=32.0, base_d_m=6.5, top_d_m=1.8, grade="A572 Gr50 Galv"),
            _sv("GANTRY-AIS-132KV", "132/220kV Switchyard Gantry Beam + Circuit Breaker", w=14000, h=11000, thk=800, length=14000, tower_h_m=11.0, grade="E350 Galv"),
            _sv("TELECOM-4LEG-45H", "45m Self-Supporting Telecom Tower + RF Sector Array", w=5200, h=45000, thk=5200, length=5200, tower_h_m=45.0, base_d_m=5.2, top_d_m=1.2, grade="TIA-222-H"),
        ],
    },
    # =========================================================================
    # 8.6 LOD 350-400 HYDRAULIC GATES, MARINE FENDERS/BOLLARDS & EOT CRANES
    # =========================================================================
    {
        "catalog_id": "si.ind.eot_bridge_crane",
        "family": "industrial",
        "discipline": "MEP",
        "name": "Double-Girder Overhead Travelling (EOT) Bridge Crane + Hoist",
        "profile": "eot_bridge_crane",
        "category": "crane_conveying",
        "structural_tier": "mepf_services",
        "layer_group": "industrial_equipment",
        "ifc_entity": "IfcTransportElement",
        "ifc_predefined_type": "CRANEWAY",
        "uniformat_code": "D1090",
        "uniclass_code": "Ss_80_50_20",
        "coverage_registry_ids": ["COMP-C09-003"],
        "standards": ["IS 3177", "CMAA Spec 70", "FEM 1.001"],
        "material": _mat("steel-crane-yellow", "steel", "E350 / DIN 15018 Crane Girder", STEEL_DENSITY_KG_M3, "safety_yellow_enamel"),
        "appearance": _app("#EAB308", 0.36, 0.78, "crane_yellow"),
        "variants": [
            _sv("EOT-DG-20T-18M", "20T Double-Girder EOT Bridge Crane + Crab Hoist (18m Span)", w=18000, h=2200, thk=3600, length=18000, crane_kn=200.0, grade="IS 3177 M5"),
            _sv("EOT-DG-50T-24M", "50T Heavy Industrial EOT Bridge Crane + Trolley (24m Span)", w=24000, h=2800, thk=4200, length=24000, crane_kn=500.0, grade="FEM 2m M7"),
        ],
    },
    {
        "catalog_id": "si.hyd.radial_tainter_gate",
        "family": "dams_hydraulic",
        "discipline": "STR",
        "name": "Spillway Radial (Tainter) Crest Gate & Trunnion Arm Assembly",
        "profile": "hyd_radial_gate",
        "category": "hydraulic_gates",
        "structural_tier": "primary_structural_core",
        "layer_group": "hydraulics",
        "ifc_entity": "IfcValve",
        "ifc_predefined_type": "SLUICEGATE",
        "uniformat_code": "G30",
        "uniclass_code": "Pr_65_54_95",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["IS 4623", "USACE EM 1110-2-2702", "DIN 19704"],
        "material": _mat("steel-hyd-gate", "steel", "IS 2062 E350 / ASTM A572", STEEL_DENSITY_KG_M3, "coal_tar_epoxy"),
        "appearance": _app("#0EA5E9", 0.38, 0.76, "hydraulic_blue"),
        "variants": [
            _sv("TAINTER-12X10M", "12m x 10m Curved Spillway Radial Tainter Gate + Trunnions", w=12000, h=10000, thk=4200, length=4200, head_m=10.0, grade="IS 4623 E350"),
            _sv("TAINTER-15X12M", "15m x 12m High-Head Spillway Tainter Gate + Arms", w=15000, h=12000, thk=5200, length=5200, head_m=12.0, grade="DIN 19704"),
        ],
    },
    {
        "catalog_id": "si.hyd.vertical_lift_gate",
        "family": "dams_hydraulic",
        "discipline": "STR",
        "name": "Vertical Fixed-Wheel Sluice Gate, Guides & Hoist Frame",
        "profile": "hyd_radial_gate",
        "category": "hydraulic_gates",
        "structural_tier": "primary_structural_core",
        "layer_group": "hydraulics",
        "ifc_entity": "IfcValve",
        "ifc_predefined_type": "SLUICEGATE",
        "uniformat_code": "G30",
        "uniclass_code": "Pr_65_54_95",
        "coverage_registry_ids": ["COMP-C07-005"],
        "standards": ["IS 5620", "USACE EM 1110-2-2701", "AWWA C561"],
        "material": _mat("steel-sluice-gate", "steel", "SS304 / IS 2062 E350", STEEL_DENSITY_KG_M3, "marine_epoxy"),
        "appearance": _app("#0284C7", 0.36, 0.78, "sluice_gate_steel"),
        "variants": [
            _sv("SLUICE-LIFT-6X8M", "6m x 8m Vertical Fixed-Wheel Intake Sluice Gate", w=6000, h=8000, thk=900, length=6000, head_m=18.0, grade="IS 5620 SS-Clad"),
            _sv("SLUICE-FIXEDWHEEL-10X10M", "10m x 10m Emergency Closure Sluice Gate + Headstock", w=10000, h=10000, thk=1200, length=10000, head_m=24.0, grade="USACE EM 1110"),
        ],
    },
    {
        "catalog_id": "si.mar.cone_fender",
        "family": "marine",
        "discipline": "STR",
        "name": "Super-Cone & Arch Marine Berthing Fender + UHMW-PE Panel",
        "profile": "mar_fender_bollard",
        "category": "marine_structures",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "marine_equipment",
        "ifc_entity": "IfcMarinePart",
        "ifc_predefined_type": "FENDER",
        "uniformat_code": "G20",
        "uniclass_code": "Pr_20_85_51",
        "coverage_registry_ids": ["COMP-C07-006"],
        "standards": ["PIANC 2002 MarCom WG33", "BS 6349-4"],
        "material": _mat("elastomer-uhmw-fender", "elastomer", "Natural Rubber + HDG + UHMW-PE", 1250.0, "marine_rubber_panel"),
        "appearance": _app("#1E293B", 0.72, 0.12, "marine_rubber"),
        "variants": [
            _sv("CONE-SCN1200-UHMW", "SCN1200 Super-Cone Rubber Fender + 2.8m Frontal Panel", w=2800, h=2200, thk=1550, length=2800, grade="PIANC Grade E2.0"),
            _sv("ARCH-FENDER-800", "DA-800 Marine Arch Fender + Steel Face Pad", w=2500, h=960, thk=950, length=2500, grade="BS 6349 Shore-68"),
        ],
    },
    {
        "catalog_id": "si.mar.mooring_bollard",
        "family": "marine",
        "discipline": "STR",
        "name": "Cast-Steel T-Head & Staghorn Marine Mooring Bollard",
        "profile": "mar_fender_bollard",
        "category": "marine_structures",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "marine_equipment",
        "ifc_entity": "IfcMarinePart",
        "ifc_predefined_type": "MOORINGGEAR",
        "uniformat_code": "G20",
        "uniclass_code": "Pr_20_85_53",
        "coverage_registry_ids": ["COMP-C07-006"],
        "standards": ["BS 6349-4", "OCIMF MEG4", "PIANC"],
        "material": _mat("cast-steel-bollard", "steel", "Spheroidal Cast Iron EN-GJS-500 / GS52", STEEL_DENSITY_KG_M3, "marine_yellow_epoxy"),
        "appearance": _app("#D97706", 0.42, 0.72, "marine_bollard_coat"),
        "variants": [
            _sv("BOLLARD-THEAD-100T", "100T T-Head Quay Wall Mooring Bollard + Anchor Studs", w=680, h=620, thk=680, length=680, grade="100T Cast Steel"),
            _sv("BOLLARD-STAGHORN-150T", "150T Twin-Horn Staghorn Ship Mooring Bollard", w=920, h=740, thk=780, length=920, grade="150T OCIMF"),
        ],
    },
]


def _expand_item_variants(raw_item: dict[str, Any]) -> list[dict[str, Any]]:
    expanded: list[dict[str, Any]] = []
    for var in raw_item["variants"]:
        var_id = var["variant_id"]
        geom_kwargs: dict[str, Any] = {
            "profile": raw_item["profile"],
            "width_mm": var.get("width_mm"),
            "height_mm": var.get("height_mm"),
            "thickness_mm": var.get("thickness_mm"),
            "length_mm": var.get("length_mm"),
            "outer_diameter_mm": var.get("outer_diameter_mm"),
            "wall_thickness_mm": var.get("wall_thickness_mm"),
            "crest_width_m": var.get("crest_width_m"),
            "crest_elevation_m": var.get("crest_elevation_m"),
            "water_level_m": var.get("water_level_m"),
            "hydraulic_head_m": var.get("hydraulic_head_m"),
            "tank_diameter_m": var.get("tank_diameter_m"),
            "shell_thickness_m": var.get("shell_thickness_m"),
            "tower_height_m": var.get("tower_height_m"),
            "top_diameter_m": var.get("top_diameter_m"),
            "base_diameter_m": var.get("base_diameter_m"),
            "armor_unit_type": var.get("armor_unit_type"),
            "crane_capacity_kn": var.get("crane_capacity_kn"),
            "rated_mw": var.get("rated_mw"),
        }
        mat_block = deepcopy(raw_item["material"])
        mat_block["grade"] = var.get("grade") or raw_item["material"].get("standard", "Std")
        mat_family = mat_block["family"]

        univ = UniversalComponentProperties(
            identity={
                "component_id": f"{raw_item['catalog_id']}::{var_id}",
                "catalog_id": raw_item["catalog_id"],
                "family": raw_item["family"],
                "variant": var_id,
                "revision": 1,
            },
            geometry=geom_kwargs,
            material=mat_block,
            placement={"position_m": (0.0, 0.0, 0.0), "rotation_deg": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)},
            connections={"attachment_points": ["foundation_interface", "equipment_flange"], "compatible_interfaces": [raw_item["family"], "equipment_pad"]},
            engineering={
                "standards": raw_item["standards"],
                "source_type": "standard_catalog",
                "evidence": f"{raw_item['standards'][0]} · {var['label']}",
                "engineering_status": "catalog_preset",
            },
            quantities={"count": 1, "unit": "ea"},
            bim={
                "ifc_entity": raw_item["ifc_entity"],
                "ifc_predefined_type": raw_item["ifc_predefined_type"],
                "requested_lod": 350,
                "achieved_lod": 300,
                "uniformat_code": raw_item["uniformat_code"],
                "uniclass_code": raw_item["uniclass_code"],
                "properties": {"variant_label": var["label"], "coverage_registry_ids": raw_item["coverage_registry_ids"]},
            },
            visualization={
                "appearance": raw_item["appearance"],
                "xray_layer": {"structural_tier": raw_item["structural_tier"], "layer_group": raw_item["layer_group"]},
                "detail_zoom_threshold_m": 25.0,
            },
            construction={"installation_stage": "specialist_civil", "assembly_role": raw_item["family"]},
        )
        length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(
            univ.geometry,
            mat_block["density_kg_m3"],
            count=1,
        )
        univ_dict = univ.model_dump()
        univ_dict["quantities"].update({"length_m": length_m, "area_m2": area_m2, "volume_m3": vol_m3, "mass_kg": mass_kg})
        expanded.append(
            {
                "variant_id": var_id,
                "label": var["label"],
                "material_family": mat_family,
                "geometry": {k: v for k, v in geom_kwargs.items() if v is not None},
                "quantities": univ_dict["quantities"],
                "universal_template": univ_dict,
            }
        )
    return expanded


@lru_cache(maxsize=1)
def build_special_infra_catalog() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in SPECIAL_INFRA_CATALOG_ITEMS:
        expanded = _expand_item_variants(raw)
        items.append(
            {
                "catalog_id": raw["catalog_id"],
                "family": raw["family"],
                "discipline": raw["discipline"],
                "name": raw["name"],
                "profile": raw["profile"],
                "category": raw["category"],
                "structural_tier": raw["structural_tier"],
                "layer_group": raw["layer_group"],
                "ifc_entity": raw["ifc_entity"],
                "ifc_predefined_type": raw["ifc_predefined_type"],
                "uniformat_code": raw["uniformat_code"],
                "uniclass_code": raw["uniclass_code"],
                "coverage_registry_ids": raw["coverage_registry_ids"],
                "standards": raw["standards"],
                "material": raw["material"],
                "appearance": raw["appearance"],
                "variants": expanded,
            }
        )
    return {
        "schema_version": "1.0.0",
        "plan": "PLAN_08",
        "families": list(SPECIAL_INFRA_FAMILIES),
        "count": len(items),
        "items": items,
    }


def list_special_infra_catalog(*, family: str | None = None, query: str = "") -> dict[str, Any]:
    cat = build_special_infra_catalog()
    q = query.strip().lower()
    fam = (family or "").strip().lower()
    filtered = [
        item
        for item in cat["items"]
        if (not fam or item["family"].lower() == fam)
        and (
            not q
            or q in item["catalog_id"].lower()
            or q in item["name"].lower()
            or q in item["family"].lower()
            or any(q in v["label"].lower() for v in item["variants"])
        )
    ]
    return {
        "families": cat["families"],
        "total_items": len(filtered),
        "items": filtered,
    }


def get_special_infra_catalog_entry(catalog_id: str, variant_id: str | None = None) -> dict[str, Any] | None:
    cat = build_special_infra_catalog()
    for item in cat["items"]:
        if item["catalog_id"] == catalog_id:
            if not variant_id:
                return item
            for v in item["variants"]:
                if v["variant_id"] == variant_id:
                    return {**item, "selected_variant": v}
            return {**item, "selected_variant": item["variants"][0]}
    return None


def write_special_infra_catalog_json(out_path: str) -> dict[str, Any]:
    data = build_special_infra_catalog()
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return data
