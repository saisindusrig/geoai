"""Transportation, Bridges, Railways, Tunnels & Aviation Universal Catalog (Plan 07 §7.1-7.5).

Covers Collection 7 transport/aviation/underground groups (COMP-C07-001..004, COMP-C07-008)
across 5 families:
  1. Bridges & Viaducts (`bridges`)
  2. Roads, Highways & Interchanges (`roads`)
  3. Railways, Metro & Cableways (`railways`)
  4. Tunnels & Underground Works (`tunnels`)
  5. Aviation Civil Infrastructure (`aviation`)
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

TRANSPORT_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "bridges", "label": "Bridges & Viaducts", "discipline": "STR"},
    {"id": "roads", "label": "Roads & Highways", "discipline": "CIV"},
    {"id": "railways", "label": "Railways, Metro & Cableways", "discipline": "CIV"},
    {"id": "tunnels", "label": "Tunnels & Underground Works", "discipline": "STR"},
    {"id": "aviation", "label": "Aviation Civil Infrastructure", "discipline": "CIV"},
)


def _tv(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    length: float | None = None,
    dia: float | None = None,
    od: float | None = None,
    wall: float | None = None,
    tunnel_od_m: float | None = None,
    lining_m: float | None = None,
    gauge_m: float | None = None,
    superelev_pct: float | None = None,
    clearance_m: float | None = None,
    layers_m: list[float] | None = None,
    grade: str = "Transport Civil Std",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "length_mm": length,
        "diameter_mm": dia,
        "outer_diameter_mm": od,
        "wall_thickness_mm": wall,
        "tunnel_outer_diameter_m": tunnel_od_m,
        "lining_thickness_m": lining_m,
        "track_gauge_m": gauge_m,
        "superelevation_pct": superelev_pct,
        "vertical_clearance_m": clearance_m,
        "layer_thicknesses_m": layers_m,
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


def _app(color: str, roughness: float = 0.62, metalness: float = 0.12, finish: str = "civil_infra") -> dict[str, Any]:
    return {
        "color": color,
        "roughness": roughness,
        "metalness": metalness,
        "finish": finish,
    }


TRANSPORT_CATALOG_ITEMS: list[dict[str, Any]] = [
    # =========================================================================
    # 7.1 BRIDGES & VIADUCTS (bridges)
    # =========================================================================
    {
        "catalog_id": "tr.bridge.psc_i_girder",
        "family": "bridges",
        "discipline": "STR",
        "name": "Precast PSC I-Girder Span & Deck",
        "profile": "transport_deck_span",
        "category": "deck",
        "structural_tier": "decks_slabs",
        "layer_group": "girders",
        "ifc_entity": "IfcBridgePart",
        "ifc_predefined_type": "SUPERSTRUCTURE",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_25_60",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["AASHTO LRFD", "IRC:112", "EN 1992-2"],
        "material": _mat("conc-m50-psc", "concrete", "IRC:112 / EN 1992", 2500.0, "prestressed_concrete"),
        "appearance": _app("#CBD5E1", 0.72, 0.08, "precast_concrete"),
        "variants": [
            _tv("PSC-30M-12W", "30m Span / 12.0m Deck (4 Girders)", w=12000, h=1850, thk=250, length=30000, clearance_m=5.5, grade="M50 PSC"),
            _tv("PSC-40M-16W", "40m Span / 16.0m Dual-Carriage Deck", w=16000, h=2200, thk=280, length=40000, clearance_m=5.5, grade="M55 PSC"),
        ],
    },
    {
        "catalog_id": "tr.bridge.box_girder",
        "family": "bridges",
        "discipline": "STR",
        "name": "Cellular Box-Girder Superstructure",
        "profile": "transport_deck_span",
        "category": "deck",
        "structural_tier": "decks_slabs",
        "layer_group": "girders",
        "ifc_entity": "IfcBridgePart",
        "ifc_predefined_type": "SUPERSTRUCTURE",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_25_60",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["AASHTO LRFD", "IRC:112", "AISC 360"],
        "material": _mat("conc-m60-box", "concrete", "EN 1992-2 / AASHTO", 2500.0, "cast_in_situ_box"),
        "appearance": _app("#94A3B8", 0.65, 0.14, "box_girder"),
        "variants": [
            _tv("BOX-CONC-35M", "Concrete Segmental Box (35m x 12.5m)", w=12500, h=2400, thk=320, length=35000, clearance_m=6.0, grade="M60 Concrete"),
            _tv("BOX-COMP-50M", "Composite Steel-Concrete Box (50m x 14m)", w=14000, h=2800, thk=300, length=50000, clearance_m=6.5, grade="S355/M50"),
        ],
    },
    {
        "catalog_id": "tr.bridge.cable_stay_pylon",
        "family": "bridges",
        "discipline": "STR",
        "name": "Cable-Stayed / Suspension Tower & Stay Cable",
        "profile": "transport_cable_stay",
        "category": "cables",
        "structural_tier": "primary_structural_core",
        "layer_group": "cables",
        "ifc_entity": "IfcTendon",
        "ifc_predefined_type": "STAY",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_25_60",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["PTI DC45.1", "FIB Bulletin 89"],
        "material": _mat("steel-1860mpa-strand", "steel", "EN 10138 / ASTM A416", STEEL_DENSITY_KG_M3, "hdpe_sheathed_strand"),
        "appearance": _app("#F8FAFC", 0.35, 0.45, "hdpe_cable"),
        "variants": [
            _tv("STAY-37S-HDPE", "37-Strand HDPE Stay Cable (D160)", w=160, h=160, thk=160, length=55000, dia=160, grade="1860 MPa"),
            _tv("STAY-61S-HDPE", "61-Strand Heavy Stay Cable (D200)", w=200, h=200, thk=200, length=85000, dia=200, grade="1860 MPa"),
            _tv("PYLON-AFRAME-45M", "A-Frame / H-Frame Bridge Pylon Tower (45m)", w=12000, h=45000, thk=2800, length=3200, grade="M50 Concrete / S355"),
        ],
    },
    {
        "catalog_id": "tr.bridge.pier_hammerhead",
        "family": "bridges",
        "discipline": "STR",
        "name": "Bridge Pier, Hammerhead Cap & Bearing Assembly",
        "profile": "rcc_column",
        "category": "piers",
        "structural_tier": "primary_structural_core",
        "layer_group": "piers",
        "ifc_entity": "IfcColumn",
        "ifc_predefined_type": "PIER",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_15",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["IRC:78", "AASHTO LRFD", "EN 1337 Bearings"],
        "material": _mat("conc-m45-pier", "concrete", "IRC:112 / ACI 318", 2450.0, "fair_faced_concrete"),
        "appearance": _app("#9CA3AF", 0.78, 0.05, "pier_concrete"),
        "variants": [
            _tv("PIER-CIRC-1800", "Circular Pier D1800 + Hammerhead Cap", w=1800, h=1800, thk=1800, length=10000, dia=1800, grade="M45"),
            _tv("PIER-RECT-2400", "Rect Wall Pier 2400x1400 + POT Bearings", w=2400, h=1400, thk=1400, length=12000, grade="M45"),
            _tv("POT-BRG-4500KN", "POT / Elastomeric Bridge Bearing (4500 kN)", w=850, h=240, thk=850, length=850, grade="EN 1337 / S355"),
        ],
    },
    {
        "catalog_id": "tr.bridge.abutment_approach",
        "family": "bridges",
        "discipline": "STR",
        "name": "Bridge Abutment, Wing Wall & Approach Slab",
        "profile": "structural_footing",
        "category": "abutments",
        "structural_tier": "subsurface_foundation",
        "layer_group": "abutments",
        "ifc_entity": "IfcWall",
        "ifc_predefined_type": "RETAININGWALL",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_20_50",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["IRC:78", "AASHTO LRFD Sec 11"],
        "material": _mat("conc-m35-abut", "concrete", "IRC:112", 2400.0, "structural_concrete"),
        "appearance": _app("#A8A29E", 0.85, 0.04, "abutment_concrete"),
        "variants": [
            _tv("ABUT-CANT-12M", "Cantilever Abutment + 45deg Wing Walls (12m)", w=12000, h=1200, thk=7500, length=5000, grade="M35"),
            _tv("ABUT-INTEG-15M", "Integral Abutment + 5m Approach Slab (15m)", w=15000, h=1100, thk=6500, length=5500, grade="M40"),
        ],
    },
    {
        "catalog_id": "tr.bridge.expansion_barrier",
        "family": "bridges",
        "discipline": "STR",
        "name": "Modular Expansion Joint, NJ Barrier & Deck Drain",
        "profile": "transport_barrier",
        "category": "barriers",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "barriers",
        "ifc_entity": "IfcRailing",
        "ifc_predefined_type": "GUARDRAIL",
        "uniformat_code": "G20",
        "uniclass_code": "Pr_25_30",
        "coverage_registry_ids": ["COMP-C07-001", "COMP-C07-002"],
        "standards": ["IRC:5 / MASH TL-4", "EN 1317"],
        "material": _mat("conc-m40-barrier", "concrete", "MASH / IRC:5", 2400.0, "slipform_barrier"),
        "appearance": _app("#E2E8F0", 0.78, 0.05, "barrier_concrete"),
        "variants": [
            _tv("BARR-NJ-TL4", "New Jersey Crash Barrier (810mm H)", w=450, h=810, thk=450, length=12000, grade="M40 TL-4"),
            _tv("EXP-MOD-160", "Modular Strip-Seal Expansion Joint (160mm Movement)", w=12000, h=220, thk=480, length=480, grade="S355/EPDM"),
        ],
    },
    # =========================================================================
    # 7.2 ROADS, HIGHWAYS & INTERCHANGES (roads)
    # =========================================================================
    {
        "catalog_id": "tr.road.flexible_pavement",
        "family": "roads",
        "discipline": "CIV",
        "name": "Multi-Layer Flexible Highway Pavement (GSB/WMM/DBM/BC)",
        "profile": "transport_pavement_segment",
        "category": "road",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "asphalt",
        "ifc_entity": "IfcCourse",
        "ifc_predefined_type": "PAVEMENT",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_12",
        "coverage_registry_ids": ["COMP-C07-002"],
        "standards": ["IRC:37-2018", "AASHTO Pavement Guide"],
        "material": _mat("asphalt-bc-dbm", "asphalt", "IRC:37 / ASTM D6927", 2320.0, "bituminous_wearing"),
        "appearance": _app("#334155", 0.88, 0.02, "asphalt_wearing"),
        "variants": [
            _tv("HWY-4LANE-FLEX", "4-Lane Divided (14m CW, 620mm Pavement)", w=14000, h=620, thk=620, length=25000, layers_m=[0.25, 0.25, 0.08, 0.04], superelev_pct=4.0, grade="VG-40 BC/DBM"),
            _tv("HWY-6LANE-EXP", "6-Lane Expressway (21m CW, 700mm Heavy Duty)", w=21000, h=700, thk=700, length=25000, layers_m=[0.30, 0.25, 0.10, 0.05], superelev_pct=5.0, grade="PMB-40 HD"),
        ],
    },
    {
        "catalog_id": "tr.road.rigid_pavement",
        "family": "roads",
        "discipline": "CIV",
        "name": "Rigid Concrete Pavement (DLC + PQC + Dowel Baskets)",
        "profile": "transport_pavement_segment",
        "category": "road",
        "structural_tier": "decks_slabs",
        "layer_group": "concrete_pavement",
        "ifc_entity": "IfcSlab",
        "ifc_predefined_type": "BASESLAB",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_14",
        "coverage_registry_ids": ["COMP-C07-002"],
        "standards": ["IRC:58-2015", "ACI 325.12R"],
        "material": _mat("conc-pqc-m40", "concrete", "IRC:58 PQC", 2400.0, "tined_concrete"),
        "appearance": _app("#D6D3D1", 0.84, 0.03, "tined_pqc"),
        "variants": [
            _tv("PQC-280-DLC150", "280mm PQC + 150mm DLC + 150mm GSB", w=10500, h=580, thk=580, length=25000, layers_m=[0.15, 0.15, 0.28], superelev_pct=3.5, grade="M40 PQC"),
        ],
    },
    {
        "catalog_id": "tr.road.roundabout_interchange",
        "family": "roads",
        "discipline": "CIV",
        "name": "Channelized Roundabout & Interchange Ramp Geometry",
        "profile": "transport_pavement_segment",
        "category": "road",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "interchange",
        "ifc_entity": "IfcRoadPart",
        "ifc_predefined_type": "INTERSECTION",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_12",
        "coverage_registry_ids": ["COMP-C07-002"],
        "standards": ["FHWA Roundabout Guide", "IRC:65"],
        "material": _mat("asphalt-bc-dbm", "asphalt", "IRC:37", 2320.0, "asphalt_curb"),
        "appearance": _app("#475569", 0.86, 0.02, "asphalt_wearing"),
        "variants": [
            _tv("RDBT-40M-2L", "40m OD Two-Lane Circulatory Roundabout", w=40000, h=550, thk=550, length=40000, layers_m=[0.20, 0.23, 0.12], grade="VG-40"),
            _tv("RAMP-7.5M-LOOP", "7.5m Directional Interchange Ramp (e=7%)", w=7500, h=550, thk=550, length=20000, superelev_pct=7.0, layers_m=[0.20, 0.23, 0.12], grade="VG-40"),
        ],
    },
    {
        "catalog_id": "tr.road.barrier_gantry_drain",
        "family": "roads",
        "discipline": "CIV",
        "name": "W-Beam Guardrail, Saucer Drain & Overhead Signage Gantry",
        "profile": "transport_barrier",
        "category": "barriers",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "roadside",
        "ifc_entity": "IfcSign",
        "ifc_predefined_type": "TRAFFIC",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_30",
        "coverage_registry_ids": ["COMP-C07-002"],
        "standards": ["EN 1317", "AASHTO M180"],
        "material": _mat("steel-galv-wbeam", "steel", "AASHTO M180 / IS 5986", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#94A3B8", 0.38, 0.78, "galvanized_steel"),
        "variants": [
            _tv("WBEAM-4M-POST", "W-Beam Guardrail (312mm x 750mm H)", w=312, h=750, thk=312, length=4000, grade="Q235 Galv"),
            _tv("GANTRY-16M-PORTAL", "Highway Portal Signage Gantry (16m Span)", w=16000, h=6200, thk=600, length=600, clearance_m=5.5, grade="E350 Galv"),
        ],
    },
    # =========================================================================
    # 7.3 RAILWAYS, METRO & CABLEWAYS (railways)
    # =========================================================================
    {
        "catalog_id": "tr.rail.track_ballasted",
        "family": "railways",
        "discipline": "CIV",
        "name": "Ballasted Track Assembly (Granite Ballast, PSC Sleepers & 60E1 Rails)",
        "profile": "transport_rail_segment",
        "category": "rail_track",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "railway_track",
        "ifc_entity": "IfcRail",
        "ifc_predefined_type": "RAIL",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_20",
        "coverage_registry_ids": ["COMP-C07-003"],
        "standards": ["EN 13674-1 (60E1)", "IRS Track Manual", "AREMA"],
        "material": _mat("steel-r260-rail", "steel", "EN 13674 R260 / IRS T-12", STEEL_DENSITY_KG_M3, "rolled_rail_steel"),
        "appearance": _app("#64748B", 0.34, 0.85, "rail_steel"),
        "variants": [
            _tv("RAIL-SG-1435", "Standard Gauge 1435mm 60E1 Ballasted Track", w=3400, h=620, thk=300, length=25000, gauge_m=1.435, grade="R260 / M55 Sleeper"),
            _tv("RAIL-BG-1676", "Broad Gauge 1676mm 60E1 Heavy Haul Track", w=3700, h=650, thk=350, length=25000, gauge_m=1.676, grade="R350HT / M60 Sleeper"),
        ],
    },
    {
        "catalog_id": "tr.rail.slab_track",
        "family": "railways",
        "discipline": "CIV",
        "name": "Ballastless Metro/HSR Slab Track with Direct Fastening",
        "profile": "transport_rail_segment",
        "category": "rail_track",
        "structural_tier": "decks_slabs",
        "layer_group": "slab_track",
        "ifc_entity": "IfcTrackElement",
        "ifc_predefined_type": "TRACKSLAB",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_20",
        "coverage_registry_ids": ["COMP-C07-003"],
        "standards": ["EN 16432", "DIN V 4549", "RDSO Metro"],
        "material": _mat("conc-m50-trackslab", "concrete", "EN 16432 C45/55", 2450.0, "precision_slab"),
        "appearance": _app("#CBD5E1", 0.65, 0.08, "slab_concrete"),
        "variants": [
            _tv("SLABTRK-1435-PLINTH", "Metro Slab Track 1435mm (2400mm x 320mm Slab)", w=2400, h=320, thk=320, length=25000, gauge_m=1.435, grade="C45/55 Slab"),
        ],
    },
    {
        "catalog_id": "tr.rail.ohe_mast",
        "family": "railways",
        "discipline": "MEP",
        "name": "25kV OHE Galvanized Mast, Cantilever & Catenary Assembly",
        "profile": "transport_mast",
        "category": "ohe_catenary",
        "structural_tier": "primary_structural_core",
        "layer_group": "ohe",
        "ifc_entity": "IfcPole",
        "ifc_predefined_type": "CATENARYPOLE",
        "uniformat_code": "D50",
        "uniclass_code": "Pr_65_70",
        "coverage_registry_ids": ["COMP-C07-003"],
        "standards": ["EN 50119", "CORE OHE Standards"],
        "material": _mat("steel-galv-ohe", "steel", "EN 50119 / IS 2062 Galv", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#CBD5E1", 0.35, 0.82, "galv_mast"),
        "variants": [
            _tv("OHE-BFD-8.8M", "BFB 152x152 OHE Mast (8.8m H, 5.5m Contact Wire)", w=240, h=8800, thk=240, length=8800, clearance_m=5.5, grade="E250 Galv"),
            _tv("CABLEWAY-PYLON-22M", "Ropeway Steel Lattice Pylon (22m H)", w=2200, h=22000, thk=2200, length=22000, clearance_m=18.0, grade="E350 Galv"),
        ],
    },
    {
        "catalog_id": "tr.rail.station_turnout",
        "family": "railways",
        "discipline": "CIV",
        "name": "Railway Turnout, Buffer Stop & Station Platform Canopy",
        "profile": "transport_deck_span",
        "category": "station_platform",
        "structural_tier": "decks_slabs",
        "layer_group": "stations",
        "ifc_entity": "IfcFacilityPart",
        "ifc_predefined_type": "PLATFORM",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_20",
        "coverage_registry_ids": ["COMP-C07-003"],
        "standards": ["EN 13232", "NFPA 130"],
        "material": _mat("conc-m40-plat", "concrete", "EN 1992", 2400.0, "tactile_platform"),
        "appearance": _app("#E5E7EB", 0.72, 0.10, "station_platform"),
        "variants": [
            _tv("PLAT-METRO-140M", "Metro Station Island Platform & Canopy Segment", w=10000, h=1100, thk=350, length=25000, clearance_m=4.8, grade="M40 / Steel Canopy"),
            _tv("TURNOUT-1IN12", "1-in-12 Curved Switch Turnout Assembly (36m)", w=4200, h=380, thk=380, length=36000, gauge_m=1.435, grade="R260 Manganese"),
        ],
    },
    # =========================================================================
    # 7.4 TUNNELS & UNDERGROUND WORKS (tunnels)
    # =========================================================================
    {
        "catalog_id": "tr.tunnel.tbm_segment_ring",
        "family": "tunnels",
        "discipline": "STR",
        "name": "Bored TBM Bolted Precast Segmental Concrete Ring",
        "profile": "transport_tunnel_ring",
        "category": "tunnel_lining",
        "structural_tier": "primary_structural_core",
        "layer_group": "tunnel_rings",
        "ifc_entity": "IfcWall",
        "ifc_predefined_type": "SOLIDWALL",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_90",
        "coverage_registry_ids": ["COMP-C07-004"],
        "standards": ["ITAtech Segmental Guidelines", "DAUB", "ACI 533.5R"],
        "material": _mat("conc-m55-frc", "concrete", "EN 206 C50/60 FRC", 2450.0, "fiber_reinforced_precast"),
        "appearance": _app("#94A3B8", 0.74, 0.06, "precast_ring"),
        "variants": [
            _tv("TBM-6.4M-320", "Metro TBM Ring (6.4m OD / 320mm Thk / 1.5m W)", w=6400, h=6400, thk=320, length=1500, od=6400, wall=320, tunnel_od_m=6.4, lining_m=0.32, grade="C50/60 FRC"),
            _tv("TBM-11.2M-450", "Highway TBM Ring (11.2m OD / 450mm Thk / 2.0m W)", w=11200, h=11200, thk=450, length=2000, od=11200, wall=450, tunnel_od_m=11.2, lining_m=0.45, grade="C55/67 FRC"),
            _tv("WATER-TBM-4.2M", "Water Conveyance TBM Ring (4.2m OD / 250mm Thk)", w=4200, h=4200, thk=250, length=1200, od=4200, wall=250, tunnel_od_m=4.2, lining_m=0.25, grade="C50 Sulfate-Res"),
        ],
    },
    {
        "catalog_id": "tr.tunnel.cut_and_cover_box",
        "family": "tunnels",
        "discipline": "STR",
        "name": "Cut-and-Cover Twin-Cell RC Tunnel Box & Portal",
        "profile": "transport_deck_span",
        "category": "tunnel_box",
        "structural_tier": "primary_structural_core",
        "layer_group": "tunnel_boxes",
        "ifc_entity": "IfcSlab",
        "ifc_predefined_type": "ROOF",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_90",
        "coverage_registry_ids": ["COMP-C07-004"],
        "standards": ["FHWA Road Tunnel Manual", "EN 1992-1-1"],
        "material": _mat("conc-m45-waterproof", "concrete", "EN 1992 Watertight", 2450.0, "cast_in_situ_box"),
        "appearance": _app("#78716C", 0.80, 0.05, "tunnel_box"),
        "variants": [
            _tv("CNC-SINGLE-10M", "Single-Cell Box Tunnel (10m x 7.2m, 650mm Wall)", w=10000, h=7200, thk=650, length=20000, clearance_m=5.5, grade="M45 Crystalline"),
            _tv("CNC-TWIN-20M", "Twin-Cell Metro Cut-and-Cover Box (20m x 7.5m)", w=20000, h=7500, thk=750, length=20000, clearance_m=5.8, grade="M45 Crystalline"),
        ],
    },
    {
        "catalog_id": "tr.tunnel.natm_rib_portal",
        "family": "tunnels",
        "discipline": "STR",
        "name": "NATM Steel Rib / Lattice Girder, Rock Bolts & Ventilation Shaft",
        "profile": "transport_tunnel_ring",
        "category": "tunnel_support",
        "structural_tier": "primary_structural_core",
        "layer_group": "natm_support",
        "ifc_entity": "IfcMember",
        "ifc_predefined_type": "ARCHRIB",
        "uniformat_code": "A10",
        "uniclass_code": "Ss_25_90",
        "coverage_registry_ids": ["COMP-C07-004"],
        "standards": ["OEGG NATM Guideline", "FHWA Tunnel Manual"],
        "material": _mat("conc-shotcrete-steel", "concrete", "EN 14487 Shotcrete", 2350.0, "fiber_shotcrete"),
        "appearance": _app("#A1A1AA", 0.88, 0.08, "shotcrete_arch"),
        "variants": [
            _tv("NATM-9.6M-RIB", "NATM Shotcrete + HEB160 Arch Ring (9.6m OD, 250mm)", w=9600, h=9600, thk=250, length=1500, od=9600, wall=250, tunnel_od_m=9.6, lining_m=0.25, grade="C35/45 SFRS"),
            _tv("VENT-SHAFT-8M", "Vertical Ventilation Shaft Ring (8.0m OD, 500mm)", w=8000, h=8000, thk=500, length=3000, od=8000, wall=500, tunnel_od_m=8.0, lining_m=0.50, grade="C40/50"),
        ],
    },
    # =========================================================================
    # 7.5 AVIATION CIVIL INFRASTRUCTURE (aviation)
    # =========================================================================
    {
        "catalog_id": "tr.aviation.runway_pavement",
        "family": "aviation",
        "discipline": "CIV",
        "name": "ICAO Code 4F Graded Runway / Taxiway Pavement & Markings",
        "profile": "transport_pavement_segment",
        "category": "runway",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "airfield_pavement",
        "ifc_entity": "IfcCourse",
        "ifc_predefined_type": "PAVEMENT",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_18",
        "coverage_registry_ids": ["COMP-C07-008"],
        "standards": ["ICAO Annex 14 Vol I", "FAA AC 150/5320-6G"],
        "material": _mat("conc-pqc-airfield", "concrete", "FAA P-501 / Marshall Asphalt", 2420.0, "grooved_runway"),
        "appearance": _app("#475569", 0.84, 0.03, "runway_surface"),
        "variants": [
            _tv("RWY-45M-CODE4E", "45m Wide Runway + 7.5m Shoulders (850mm Layers)", w=60000, h=850, thk=850, length=50000, layers_m=[0.30, 0.30, 0.15, 0.10], grade="FAA P-401 / P-501"),
            _tv("TWY-23M-TAXI", "23m Wide Taxiway + Shoulders (780mm Layers)", w=38000, h=780, thk=780, length=40000, layers_m=[0.28, 0.28, 0.14, 0.08], grade="FAA P-401"),
        ],
    },
    {
        "catalog_id": "tr.aviation.apron_helipad",
        "family": "aviation",
        "discipline": "CIV",
        "name": "Aircraft Apron / Helipad TLOF & Jet Blast Deflector",
        "profile": "transport_deck_span",
        "category": "apron",
        "structural_tier": "decks_slabs",
        "layer_group": "apron_helipad",
        "ifc_entity": "IfcSlab",
        "ifc_predefined_type": "BASESLAB",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_18",
        "coverage_registry_ids": ["COMP-C07-008"],
        "standards": ["ICAO Annex 14 Vol II (Heliports)", "FAA AC 150/5390-2D"],
        "material": _mat("conc-m45-apron", "concrete", "FAA P-501 Fuel-Resistant", 2420.0, "fuel_resistant_pqc"),
        "appearance": _app("#94A3B8", 0.78, 0.05, "apron_pqc"),
        "variants": [
            _tv("APRON-60x60-420", "Heavy Widebody Concrete Apron Stand (60x60m, 420mm PQC)", w=60000, h=420, thk=60000, length=60000, grade="P-501 M45"),
            _tv("HELIPAD-24M-TLOF", "24m FATO/TLOF Concrete Helipad Deck", w=24000, h=350, thk=24000, length=24000, clearance_m=3.0, grade="M40 Heliport"),
        ],
    },
    {
        "catalog_id": "tr.aviation.papi_radome_aerobridge",
        "family": "aviation",
        "discipline": "MEP",
        "name": "PAPI Approach Light Array, Aerobridge & ATC Radome",
        "profile": "transport_mast",
        "category": "airfield_equipment",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "airfield_equipment",
        "ifc_entity": "IfcBuildingElementProxy",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "G30",
        "uniclass_code": "Pr_70_70",
        "coverage_registry_ids": ["COMP-C07-008"],
        "standards": ["ICAO Annex 14", "FAA AC 150/5345-28"],
        "material": _mat("steel-composite-airside", "composite", "ICAO / FAA Airside", 2800.0, "aviation_white_yellow"),
        "appearance": _app("#FACC15", 0.42, 0.35, "airfield_safety"),
        "variants": [
            _tv("PAPI-4BOX-ARRAY", "4-Unit PAPI Precision Slope Indicator Row", w=6000, h=900, thk=700, length=6000, grade="FAA L-880"),
            _tv("RADOME-ATC-11M", "Geodesic ATC Radar Dome on Tower Pedestal (11m D)", w=11000, h=18000, thk=11000, length=11000, clearance_m=12.0, grade="GRP Radome"),
            _tv("AEROBRIDGE-28M", "Telescopic Passenger Boarding Bridge (28m)", w=2600, h=2800, thk=2800, length=28000, clearance_m=4.5, grade="Steel/Glazed"),
        ],
    },
    # =========================================================================
    # 7.6 LOD 350-400 BRIDGE HARDWARE, RAIL TURNOUTS, TUNNEL & AIRSIDE SKUs
    # =========================================================================
    {
        "catalog_id": "tr.bridge.pot_bearing",
        "family": "bridges",
        "discipline": "STR",
        "name": "Pot, Sliding & Laminated Elastomeric Bridge Bearing",
        "profile": "bridge_pot_bearing",
        "category": "bearings",
        "structural_tier": "internal_structural_detail",
        "layer_group": "bearings",
        "ifc_entity": "IfcBearing",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "B10",
        "uniclass_code": "Pr_20_85_08",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["EN 1337-3/5", "IRC:83 Pt II/III", "AASHTO LRFD"],
        "material": _mat("steel-elastomer-brg", "steel", "S355J2 + EPDM/PTFE", STEEL_DENSITY_KG_M3, "galv_ptfe_bearing"),
        "appearance": _app("#334155", 0.35, 0.80, "machined_steel_bearing"),
        "variants": [
            _tv("POT-FIXED-3000KN", "Fixed Spherical Pot Bearing (3000 kN Vertical)", w=760, h=210, thk=760, length=760, grade="EN 1337-5 S355"),
            _tv("POT-SLIDE-5000KN", "Guided PTFE Sliding Pot Bearing (5000 kN)", w=960, h=245, thk=960, length=960, grade="EN 1337-5 PTFE"),
            _tv("ELAST-NEOPRENE-500X400", "Laminated Neoprene Elastomeric Bearing Pad (500x400x84mm)", w=500, h=110, thk=400, length=400, grade="IRC:83 Shore-60 Neoprene"),
        ],
    },
    {
        "catalog_id": "tr.bridge.modular_finger_joint",
        "family": "bridges",
        "discipline": "STR",
        "name": "Bridge Finger & Modular Expansion Joint Assembly",
        "profile": "bridge_finger_joint",
        "category": "expansion_joints",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "expansion_joints",
        "ifc_entity": "IfcCivilElement",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "B10",
        "uniclass_code": "Pr_20_85_28",
        "coverage_registry_ids": ["COMP-C07-001"],
        "standards": ["IRC:SP:69", "AASHTO LRFD Sec 14", "ETAG 032"],
        "material": _mat("steel-finger-joint", "steel", "EN 10025 S355J2+N", STEEL_DENSITY_KG_M3, "duplex_zinc_epoxy"),
        "appearance": _app("#475569", 0.32, 0.85, "cast_steel_joint"),
        "variants": [
            _tv("FINGER-160MM-12M", "Cantilever Steel Finger Expansion Joint (+/-160mm, 12m)", w=12000, h=220, thk=920, length=920, grade="S355 Cantilever Finger"),
            _tv("MODULAR-240MM-12M", "3-Cell Modular Strip-Seal Expansion Joint (240mm, 12m)", w=12000, h=260, thk=780, length=780, grade="S355/EPDM ETAG 032"),
        ],
    },
    {
        "catalog_id": "tr.bridge.twin_arm_light_mast",
        "family": "bridges",
        "discipline": "MEP",
        "name": "Twin-Arm & Single-Arm Bridge / Highway LED Light Mast",
        "profile": "bridge_light_mast",
        "category": "lighting",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "lighting",
        "ifc_entity": "IfcLightFixture",
        "ifc_predefined_type": "STREETLIGHT",
        "uniformat_code": "G40",
        "uniclass_code": "Pr_70_70_48",
        "coverage_registry_ids": ["COMP-C07-001", "COMP-C07-002"],
        "standards": ["EN 40-5", "IS 2713", "BS 5489"],
        "material": _mat("steel-oct-mast", "steel", "HDG Octagonal S275JR", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#64748B", 0.34, 0.78, "galv_street_mast"),
        "variants": [
            _tv("MAST-TWIN-12M", "12m Twin-Arm Highway Median LED Streetlight Mast", w=3400, h=12000, thk=360, length=3400, grade="EN 40 HDG 2x150W LED"),
            _tv("MAST-SINGLE-10M", "10m Single-Bracket Bridge Deck Light Column", w=2100, h=10000, thk=320, length=2100, grade="EN 40 HDG 120W LED"),
        ],
    },
    {
        "catalog_id": "tr.bridge.thrie_pedestrian_rail",
        "family": "bridges",
        "discipline": "STR",
        "name": "Bridge Thrie-Beam Containment & Pedestrian Parapet Railing",
        "profile": "railing_guard",
        "category": "railing",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "railings",
        "ifc_entity": "IfcRailing",
        "ifc_predefined_type": "GUARDRAIL",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_25_60_35",
        "coverage_registry_ids": ["COMP-C07-001", "COMP-C07-002"],
        "standards": ["EN 1317-2 H2/N2", "MASH TL-4", "IRC:5"],
        "material": _mat("steel-galv-rail", "steel", "HDG S275/S355", STEEL_DENSITY_KG_M3, "hot_dip_galv"),
        "appearance": _app("#94A3B8", 0.36, 0.82, "galv_guardrail"),
        "variants": [
            _tv("THRIE-BEAM-BRIDGE-4M", "H2 Thrie-Beam Bridge Containment Railing (4m Bay)", w=320, h=1150, thk=320, length=4000, grade="EN 1317 H2"),
            _tv("PED-PARAPET-RAIL-3M", "Galvanized Picket Pedestrian Bridge Parapet (1.2m H)", w=140, h=1200, thk=140, length=3000, grade="IRC:5 1.2m Picket"),
        ],
    },
    {
        "catalog_id": "tr.rail.turnout_frog",
        "family": "railways",
        "discipline": "CIV",
        "name": "Railway Switch Turnout, Crossing Frog & Check-Rail Assembly",
        "profile": "rail_turnout_frog",
        "category": "rail_track",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "railways",
        "ifc_entity": "IfcTrackElement",
        "ifc_predefined_type": "SWITCH",
        "uniformat_code": "G20",
        "uniclass_code": "Ss_30_16_70",
        "coverage_registry_ids": ["COMP-C07-003"],
        "standards": ["EN 13232", "AREMA", "IRS T-12 / RDSO"],
        "material": _mat("steel-manganese-frog", "steel", "Hadfield Mn13 + R260", STEEL_DENSITY_KG_M3, "cast_mn_steel"),
        "appearance": _app("#475569", 0.32, 0.88, "rail_steel"),
        "variants": [
            _tv("TURNOUT-1IN12-60E1", "1-in-12 Fan-Shaped Turnout & CMS Frog (60E1)", w=3600, h=220, thk=3600, length=12000, gauge_m=1.435, grade="60E1 R260/Mn13"),
            _tv("TURNOUT-1IN8.5-60E1", "1-in-8.5 Yard Turnout & Split Check-Rail Set", w=3400, h=220, thk=3400, length=9000, gauge_m=1.676, grade="60E1 Broad Gauge"),
        ],
    },
    {
        "catalog_id": "tr.tunnel.jet_fan_assembly",
        "family": "tunnels",
        "discipline": "MEP",
        "name": "Tunnel Longitudinal Impulse Jet Fan & Silencer Assembly",
        "profile": "tunnel_jet_fan",
        "category": "mep_hvac",
        "structural_tier": "mepf_services",
        "layer_group": "mep_hvac",
        "ifc_entity": "IfcFan",
        "ifc_predefined_type": "TUBEAXIAL",
        "uniformat_code": "D30",
        "uniclass_code": "Pr_65_67_30",
        "coverage_registry_ids": ["COMP-C07-004"],
        "standards": ["EN 12101-3 300C/2h", "PIARC Road Tunnels", "NFPA 502"],
        "material": _mat("ss-galv-jetfan", "steel", "EN 12101-3 F300 / SS316", STEEL_DENSITY_KG_M3, "epoxy_galv_fan"),
        "appearance": _app("#64748B", 0.30, 0.82, "axial_fan_shroud"),
        "variants": [
            _tv("JETFAN-DN1120-37KW", "DN1120 Reversible Tunnel Impulse Jet Fan (37 kW, 1300 N Thrust)", w=1320, h=1320, thk=1320, length=3800, dia=1120, grade="EN 12101 F300"),
            _tv("JETFAN-DN1250-55KW", "DN1250 Highway Bore Jet Fan + Silencers (55 kW)", w=1480, h=1480, thk=1480, length=4200, dia=1250, grade="NFPA 502 Reversible"),
        ],
    },
    {
        "catalog_id": "tr.aviation.aerobridge",
        "family": "aviation",
        "discipline": "MEP",
        "name": "Apron-Drive Telescopic Passenger Boarding Bridge (Aerobridge)",
        "profile": "aviation_aerobridge",
        "category": "airfield_equipment",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "airfield_equipment",
        "ifc_entity": "IfcTransportElement",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "D10",
        "uniclass_code": "Ss_80_50",
        "coverage_registry_ids": ["COMP-C07-008"],
        "standards": ["NFPA 415", "EN 1915-2", "ICAO Annex 14"],
        "material": _mat("steel-glass-pbb", "steel", "Steel Corrugated / Glazed PBB", STEEL_DENSITY_KG_M3, "aviation_cladding"),
        "appearance": _app("#CBD5E1", 0.32, 0.70, "aerobridge_tunnel"),
        "variants": [
            _tv("PBB-TELESCOPIC-28M", "Twin-Tunnel Corrugated Apron-Drive Aerobridge (28m)", w=2600, h=5200, thk=2600, length=18000, grade="Steel S355 PBB"),
            _tv("PBB-GLASS-35M", "Curtain-Glazed Widebody Boarding Bridge (35m)", w=2800, h=5600, thk=2800, length=22000, grade="Tempered Laminated PBB"),
        ],
    },
    {
        "catalog_id": "tr.aviation.papi_ils_mast",
        "family": "aviation",
        "discipline": "MEP",
        "name": "Airside 4-Box PAPI Bar & Frangible ILS Glide-Slope Mast",
        "profile": "aviation_aerobridge",
        "category": "airfield_equipment",
        "structural_tier": "outer_envelope_finishes",
        "layer_group": "airfield_equipment",
        "ifc_entity": "IfcSign",
        "ifc_predefined_type": "PICTORIAL",
        "uniformat_code": "G40",
        "uniclass_code": "Pr_70_70_04",
        "coverage_registry_ids": ["COMP-C07-008"],
        "standards": ["ICAO Annex 14 Vol I", "FAA AC 150/5345-28H"],
        "material": _mat("al-frangible-airside", "composite", "Frangible GFRP + Yellow Coat", 2200.0, "aviation_yellow"),
        "appearance": _app("#FACC15", 0.40, 0.35, "airfield_yellow"),
        "variants": [
            _tv("PAPI-4UNIT-BAR", "ICAO 4-Light PAPI Precision Approach Path Bar", w=7500, h=850, thk=1200, length=7500, grade="FAA L-880 Style A"),
            _tv("ILS-GLIDESLOPE-MAST", "Frangible 14m ILS Glide-Path Dipole Antenna Mast", w=2400, h=14000, thk=1200, length=2400, grade="ICAO Frangible GFRP"),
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
            "diameter_mm": var.get("diameter_mm"),
            "outer_diameter_mm": var.get("outer_diameter_mm"),
            "wall_thickness_mm": var.get("wall_thickness_mm"),
            "tunnel_outer_diameter_m": var.get("tunnel_outer_diameter_m"),
            "lining_thickness_m": var.get("lining_thickness_m"),
            "track_gauge_m": var.get("track_gauge_m"),
            "superelevation_pct": var.get("superelevation_pct"),
            "vertical_clearance_m": var.get("vertical_clearance_m"),
            "layer_thicknesses_m": var.get("layer_thicknesses_m"),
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
            connections={"attachment_points": ["station_anchor", "corridor_link"], "compatible_interfaces": [raw_item["family"], "alignment"]},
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
            construction={"installation_stage": "civil_infrastructure", "assembly_role": raw_item["family"]},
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
def build_transport_catalog() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for raw in TRANSPORT_CATALOG_ITEMS:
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
        "plan": "PLAN_07",
        "families": list(TRANSPORT_FAMILIES),
        "count": len(items),
        "items": items,
    }


def list_transport_catalog(*, family: str | None = None, query: str = "") -> dict[str, Any]:
    cat = build_transport_catalog()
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


def get_transport_catalog_entry(catalog_id: str, variant_id: str | None = None) -> dict[str, Any] | None:
    cat = build_transport_catalog()
    for item in cat["items"]:
        if item["catalog_id"] == catalog_id:
            if not variant_id:
                return item
            for v in item["variants"]:
                if v["variant_id"] == variant_id:
                    return {**item, "selected_variant": v}
            return {**item, "selected_variant": item["variants"][0]}
    return None


def write_transport_catalog_json(out_path: str) -> dict[str, Any]:
    data = build_transport_catalog()
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return data
