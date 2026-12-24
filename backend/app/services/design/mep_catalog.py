"""Complete MEPF & Smart Infrastructure Universal Catalog (Plan 06 §6.1-6.5).

Covers all 18 groups of Collection 6 (COMP-C06-001 through COMP-C06-018) across 5 families:
  1. Mechanical & HVAC (`mep_hvac`)
  2. Electrical & LV Systems (`mep_electrical`)
  3. Plumbing, Drainage & Process (`mep_plumbing`)
  4. Fire Protection & Life Safety (`mep_fire`)
  5. Smart Infrastructure, Solar PV & Buried Utilities (`mep_smart_renewables`)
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

MEP_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "mep_hvac", "label": "Mechanical & HVAC", "discipline": "MEP"},
    {"id": "mep_electrical", "label": "Electrical & LV", "discipline": "MEP"},
    {"id": "mep_plumbing", "label": "Plumbing & Drainage", "discipline": "MEP"},
    {"id": "mep_fire", "label": "Fire Protection", "discipline": "MEP"},
    {"id": "mep_smart_renewables", "label": "Smart, Solar & Buried", "discipline": "MEP"},
)


def _mv(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    length: float | None = None,
    dw: float | None = None,
    dh: float | None = None,
    dn: float | None = None,
    wall: float | None = None,
    insul: float | None = None,
    slope: float | None = None,
    flow: float | None = None,
    flow_unit: str | None = None,
    v_v: float | None = None,
    i_a: float | None = None,
    clearance_m: tuple[float, float, float] | None = None,
    grade: str = "MEPF Standard Spec",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "length_mm": length,
        "duct_width_mm": dw,
        "duct_height_mm": dh,
        "nominal_dia_mm": dn,
        "wall_thickness_mm": wall,
        "insulation_mm": insul,
        "route_slope_pct": slope,
        "flow_rate": flow,
        "flow_rate_unit": flow_unit,
        "voltage_v": v_v,
        "current_a": i_a,
        "maintenance_clearance_m": list(clearance_m) if clearance_m else None,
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


def _app(color: str, roughness: float = 0.42, metalness: float = 0.65, finish: str = "mep_service") -> dict[str, Any]:
    return {"color": color, "roughness": roughness, "metalness": metalness, "finish": finish}


MEP_CATALOG_SEED: tuple[dict[str, Any], ...] = (
    # --- 1. MECHANICAL & HVAC ---
    {
        "catalog_id": "mep_hvac_plant",
        "name": "Chiller Plant / Cooling Tower / Air Handling Unit (AHU & FCU)",
        "family": "mep_hvac",
        "profile": "mep_equipment",
        "service_discipline": "HVAC",
        "default_system_id": "HVAC-SA",
        "registry_ids": ["COMP-C06-001", "COMP-C06-002"],
        "standards": ["ASHRAE 90.1", "AHRI 550/590"],
        "ifc_entity": "IFCFLOWTERMINAL",
        "ifc_predefined_type": "AIRCONDITIONINGUNIT",
        "uniformat_code": "D3030",
        "uniclass_code": "Pr_65_65_04",
        "default_layer": "hvac_equipment",
        "default_category": "hvac",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["supply_duct_port", "return_duct_port", "chws_port", "lv_feed"],
        "material": _mat("hvac-coated-steel", "steel", "SMACNA / AHRI", 2800.0, "Powder-coated galvanized plant casing"),
        "appearance": _app("#2596be", roughness=0.40, metalness=0.55, finish="hvac_cyan"),
        "variants": [
            _mv("AHU-12000CFM", "12,000 CFM Double-Skin AHU (w/ 1.2m Coil Pull Clearance)", w=2400, h=1800, thk=3200, length=3200, flow=5660.0, flow_unit="L/s", v_v=415, i_a=42, clearance_m=(1.2, 1.0, 0.6), grade="ASHRAE 62.1 Double-Skin"),
            _mv("CHILLER-500TR", "500 TR Water-Cooled Centrifugal Chiller + Pumps", w=2200, h=2400, thk=4200, length=4200, flow=84.0, flow_unit="L/s", v_v=415, i_a=420, clearance_m=(1.5, 1.2, 1.0), grade="COP 6.1 R134a Chiller"),
            _mv("VRF-FCU-CASSETTE", "4-Way Cassette FCU / VRF Indoor Unit", w=840, h=290, thk=840, length=840, flow=450.0, flow_unit="L/s", v_v=230, i_a=1.5, clearance_m=(0.6, 0.6, 0.5), grade="Inverter VRF Indoor"),
        ],
    },
    {
        "catalog_id": "mep_hvac_duct_rect",
        "name": "Galvanized Rectangular HVAC Duct, Dampers & Trapeze Hanger",
        "family": "mep_hvac",
        "profile": "mep_duct_rect",
        "service_discipline": "HVAC",
        "default_system_id": "HVAC-SA",
        "registry_ids": ["COMP-C06-003", "COMP-C06-004"],
        "standards": ["SMACNA Duct Construction", "ASHRAE Fundamentals", "UL 555"],
        "ifc_entity": "IFCFLOWSEGMENT",
        "ifc_predefined_type": "DUCT",
        "uniformat_code": "D3040",
        "uniclass_code": "Pr_65_65_25",
        "default_layer": "hvac_ducts",
        "default_category": "ductwork",
        "unit": "m",
        "included_in_qty": True,
        "compatible_interfaces": ["ahu_supply_port", "vcd_damper", "diffuser_tap", "trapeze_hanger"],
        "material": _mat("gi-duct-z180", "steel", "ASTM A653 / IS 277 Z180", STEEL_DENSITY_KG_M3, "Lock-forming GI w/ TDC flanges"),
        "appearance": _app("#38bdf8", roughness=0.34, metalness=0.78, finish="galvanized_duct"),
        "variants": [
            _mv("DUCT-600X300", "600x300 mm Galvanized Supply Main Duct (1.0mm)", w=600, h=300, dw=600, dh=300, wall=1.0, insul=25.0, length=6000, flow=1100.0, flow_unit="L/s", grade="20G SMACNA + 25mm Nitrile"),
            _mv("DUCT-400X250", "400x250 mm Branch / Return Duct (0.8mm)", w=400, h=250, dw=400, dh=250, wall=0.8, insul=19.0, length=6000, flow=550.0, flow_unit="L/s", grade="22G SMACNA"),
        ],
    },
    {
        "catalog_id": "mep_hvac_chws_pipe",
        "name": "Insulated Chilled-Water Pipe, Round Spiral Duct & Diffuser",
        "family": "mep_hvac",
        "profile": "mep_pipe",
        "service_discipline": "HVAC",
        "default_system_id": "HVAC-CHWS",
        "registry_ids": ["COMP-C06-003", "COMP-C06-004"],
        "standards": ["ASTM A53 Sch.40", "ASHRAE 90.1"],
        "ifc_entity": "IFCFLOWSEGMENT",
        "ifc_predefined_type": "PIPE",
        "uniformat_code": "D3040",
        "uniclass_code": "Pr_65_52_63",
        "default_layer": "chws_piping",
        "default_category": "hvac_piping",
        "unit": "m",
        "included_in_qty": True,
        "compatible_interfaces": ["chiller_header", "ahu_coil_port", "vibration_isolator"],
        "material": _mat("ms-erw-sch40", "steel", "ASTM A53 Gr.B Sch.40", STEEL_DENSITY_KG_M3, "Armacell NBR thermal insulation cladding"),
        "appearance": _app("#0284c7", roughness=0.45, metalness=0.45, finish="insulated_chws"),
        "variants": [
            _mv("CHWS-DN150-INS", "DN150 (168.3mm) Chilled-Water Supply Main + 50mm Insul", dn=168.3, wall=7.11, insul=50.0, length=6000, flow=35.0, flow_unit="L/s", grade="Sch.40 Carbon Steel + PUF"),
            _mv("SPIRAL-DIA315", "Ø315 mm Spiral Round Exhaust / Fresh-Air Duct", dn=315.0, wall=0.8, insul=0.0, length=6000, flow=650.0, flow_unit="L/s", grade="Spiral Lock-Seam GI"),
        ],
    },
    # --- 2. ELECTRICAL & LV ---
    {
        "catalog_id": "mep_elec_switchgear",
        "name": "Cast-Resin Transformer, MDB Switchgear & Busbar Riser",
        "family": "mep_electrical",
        "profile": "mep_equipment",
        "service_discipline": "Electrical",
        "default_system_id": "ELEC-MDB",
        "registry_ids": ["COMP-C06-005", "COMP-C06-008"],
        "standards": ["IEC 61439-1", "NFPA 70 (NEC)", "IS 8623"],
        "ifc_entity": "IFCDISTRIBUTIONCONTROLELEMENT",
        "ifc_predefined_type": "SWITCHGEAR",
        "uniformat_code": "D5010",
        "uniclass_code": "Pr_60_70_22",
        "default_layer": "electrical_panels",
        "default_category": "electrical",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["cable_tray_riser", "busbar_port", "earthing_grid"],
        "material": _mat("switchgear-steel-cu", "steel", "IEC 61439 Form 4b", 3500.0, "RAL 7035 Electrostatic Epoxy + Cu Bus"),
        "appearance": _app("#eab308", roughness=0.38, metalness=0.60, finish="switchgear_amber"),
        "variants": [
            _mv("MDB-2500A-415V", "2500A 415V 3-Ph Main Distribution Board (1.5m Arc Clearance)", w=2600, h=2200, thk=1000, length=2600, v_v=415, i_a=2500, clearance_m=(1.5, 1.0, 0.8), grade="IEC 61439 Form 4b Cu"),
            _mv("TX-1600KVA-CRT", "1600 kVA 11kV/415V Cast-Resin Dry Transformer", w=1800, h=2100, thk=1400, length=1800, v_v=11000, i_a=2220, clearance_m=(1.5, 1.2, 1.0), grade="AN/AF IP20 Class F"),
        ],
    },
    {
        "catalog_id": "mep_elec_cable_tray",
        "name": "Perforated / Ladder GI Cable Tray, Conduit & Luminaires",
        "family": "mep_electrical",
        "profile": "mep_cable_tray",
        "service_discipline": "Electrical",
        "default_system_id": "ELEC-LV",
        "registry_ids": ["COMP-C06-006", "COMP-C06-007", "COMP-C06-009"],
        "standards": ["IEC 61537", "NEMA VE 1", "BS 4568"],
        "ifc_entity": "IFCFLOWSEGMENT",
        "ifc_predefined_type": "CABLECARRIERSEGMENT",
        "uniformat_code": "D5020",
        "uniclass_code": "Pr_65_70_11",
        "default_layer": "cable_trays",
        "default_category": "electrical_tray",
        "unit": "m",
        "included_in_qty": True,
        "compatible_interfaces": ["mdb_feeder_port", "floor_db", "trapeze_hanger"],
        "material": _mat("hdg-tray-2mm", "steel", "BS EN ISO 1461 HDG", STEEL_DENSITY_KG_M3, "Hot-dip galvanized perforated steel"),
        "appearance": _app("#f59e0b", roughness=0.35, metalness=0.80, finish="cable_tray_gold"),
        "variants": [
            _mv("TRAY-300X75-PERF", "300x75x2.0 mm Perforated Power Cable Tray", w=300, h=75, wall=2.0, length=6000, v_v=415, i_a=400, grade="HDG 2.0mm NEMA VE1"),
            _mv("LADDER-600X100-HV", "600x100x2.5 mm Heavy Cable Ladder Rack", w=600, h=100, wall=2.5, length=6000, v_v=11000, i_a=800, grade="Heavy Ladder HDG"),
        ],
    },
    # --- 3. PLUMBING & DRAINAGE ---
    {
        "catalog_id": "mep_plumb_pump_tank",
        "name": "Domestic Booster Pump Skid, Tanks, Manholes & Sanitary Fixtures",
        "family": "mep_plumbing",
        "profile": "mep_equipment",
        "service_discipline": "Plumbing",
        "default_system_id": "PLUMB-CW",
        "registry_ids": ["COMP-C06-010", "COMP-C06-011", "COMP-C06-012", "COMP-C06-016"],
        "standards": ["IPC 2021", "IS 1172", "EN 806"],
        "ifc_entity": "IFCFLOWTERMINAL",
        "ifc_predefined_type": "PUMP",
        "uniformat_code": "D2020",
        "uniclass_code": "Pr_65_53_96",
        "default_layer": "plumbing_equipment",
        "default_category": "plumbing",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["cw_suction", "cw_discharge", "san_drain", "hv_feed"],
        "material": _mat("ss316-pump-skid", "steel", "EN 10088 SS316", 3100.0, "Stainless booster skid & GRP sectional tank"),
        "appearance": _app("#16a34a", roughness=0.40, metalness=0.50, finish="plumbing_green"),
        "variants": [
            _mv("BOOSTER-VFD-2X10LS", "Duplex VFD Domestic Water Booster Pump Skid (10 L/s @ 4.5 bar)", w=1400, h=1300, thk=1800, length=1800, flow=10.0, flow_unit="L/s", v_v=415, i_a=18, clearance_m=(1.0, 0.9, 0.6), grade="SS316 Multistage VFD"),
            _mv("GRP-TANK-20KL", "20,000L Sectional GRP Potable Storage Tank", w=4000, h=2000, thk=2500, length=4000, flow=20.0, flow_unit="L/s", clearance_m=(1.0, 0.8, 0.8), grade="WRAS Food-Grade GRP"),
            _mv("MANHOLE-IC-900", "900x900 mm Inspection Chamber w/ DI Cover", w=900, h=1200, thk=900, length=900, clearance_m=(0.9, 0.9, 1.5), grade="IS 1726 Heavy Duty DI"),
        ],
    },
    {
        "catalog_id": "mep_plumb_supply_drain_pipe",
        "name": "Water Supply Copper/PPR Pipe & Sloped Gravity Sanitary/Storm Drain",
        "family": "mep_plumbing",
        "profile": "mep_pipe",
        "service_discipline": "Plumbing",
        "default_system_id": "PLUMB-SAN",
        "registry_ids": ["COMP-C06-010", "COMP-C06-011", "COMP-C06-012", "COMP-C06-015"],
        "standards": ["ASTM B88", "IS 4985 / EN 1401", "Manning Open Channel"],
        "ifc_entity": "IFCFLOWSEGMENT",
        "ifc_predefined_type": "PIPE",
        "uniformat_code": "D2030",
        "uniclass_code": "Pr_65_52_24",
        "default_layer": "plumbing_pipes",
        "default_category": "piping",
        "unit": "m",
        "included_in_qty": True,
        "compatible_interfaces": ["pump_header", "fixture_drop", "inspection_chamber"],
        "material": _mat("hdpe-upvc-pn10", "polymer", "EN 1401 SN8 / PPR PN20", 1400.0, "Green PPR supply / Terracotta HDPE drain"),
        "appearance": _app("#22c55e", roughness=0.45, metalness=0.10, finish="plumbing_pipe"),
        "variants": [
            _mv("CW-PPR-DN100", "DN100 PPR Cold/Hot Water Supply Header", dn=110.0, wall=10.0, length=6000, slope=0.0, flow=10.0, flow_unit="L/s", grade="PN20 PPR Type-3"),
            _mv("SAN-UPVC-DN160-1PCT", "DN160 Gravity Sanitary Soil Main (1.0% Slope)", dn=160.0, wall=4.7, length=6000, slope=1.0, flow=15.0, flow_unit="L/s", grade="SN8 uPVC SWR"),
            _mv("GAS-CU-DN50", "DN50 Yellow-Coded Piped Natural Gas Main w/ Solenoid", dn=54.0, wall=2.0, length=6000, slope=0.0, flow=5.0, flow_unit="L/s", grade="ASTM B88 Type K Cu"),
        ],
    },
    # --- 4. FIRE PROTECTION ---
    {
        "catalog_id": "mep_fire_pump_sprinkler",
        "name": "NFPA Fire Pump Set, Sprinkler Distribution Main & Penetration Collar",
        "family": "mep_fire",
        "profile": "mep_pipe",
        "service_discipline": "Fire",
        "default_system_id": "FIRE-FPS",
        "registry_ids": ["COMP-C06-013", "COMP-C06-014"],
        "standards": ["NFPA 13", "NFPA 14", "UL 1479 Firestop"],
        "ifc_entity": "IFCFLOWSEGMENT",
        "ifc_predefined_type": "SPRINKLER",
        "uniformat_code": "D4010",
        "uniclass_code": "Pr_65_54_31",
        "default_layer": "fire_sprinkler",
        "default_category": "fire_protection",
        "unit": "m",
        "included_in_qty": True,
        "compatible_interfaces": ["fire_pump_riser", "sprinkler_head", "firestop_sleeve"],
        "material": _mat("fire-red-sch40", "steel", "ASTM A795 Sch.40", STEEL_DENSITY_KG_M3, "RAL 3000 Fire-Red Epoxy"),
        "appearance": _app("#dc2626", roughness=0.38, metalness=0.55, finish="fire_red"),
        "variants": [
            _mv("FPS-MAIN-DN100", "DN100 (114.3mm) Wet Sprinkler Distribution Main", dn=114.3, wall=6.02, length=6000, flow=32.0, flow_unit="L/s", grade="UL/FM Listed Sch.40"),
            _mv("FPS-RISER-DN150", "DN150 Fire Hydrant & Wet Riser Standpipe", dn=168.3, wall=7.11, length=6000, flow=50.0, flow_unit="L/s", grade="UL/FM NFPA 14"),
            _mv("FIRESTOP-SLV-160", "Intumescent 2-Hr Firestop Collar & Wall Penetration Sleeve", dn=160.0, wall=8.0, length=300, grade="UL 1479 2-Hr EI120"),
        ],
    },
    # --- 5. SMART SYSTEMS, SOLAR & BURIED CORRIDORS ---
    {
        "catalog_id": "mep_smart_bms_shm",
        "name": "BMS DDC Controller, SHM Strain/Tilt Sensor & Access Control Gate",
        "family": "mep_smart_renewables",
        "profile": "mep_terminal",
        "service_discipline": "Smart",
        "default_system_id": "SMART-BMS",
        "registry_ids": ["COMP-C06-009", "COMP-C06-014"],
        "standards": ["BACnet ISO 16484", "IEC 62443"],
        "ifc_entity": "IFCDISTRIBUTIONCONTROLELEMENT",
        "ifc_predefined_type": "CONTROLLER",
        "uniformat_code": "D5090",
        "uniclass_code": "Pr_75_51_12",
        "default_layer": "smart_sensors",
        "default_category": "smart_infrastructure",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["bacnet_bus", "structural_column_face", "fire_alarm_loop"],
        "material": _mat("smart-enclosure-al", "steel", "IP65 Aluminum / BACnet", 2400.0, "Industrial IP65 Enclosure"),
        "appearance": _app("#9333ea", roughness=0.35, metalness=0.50, finish="smart_violet"),
        "variants": [
            _mv("BMS-DDC-32IO", "BMS BACnet Field Controller Panel (1.0m Service Front)", w=600, h=800, thk=250, length=600, v_v=24, i_a=5, clearance_m=(1.0, 0.5, 0.5), grade="BACnet MS/TP + IP"),
            _mv("SHM-VW-STRAIN", "Structural Health Vibrating-Wire Strain & Tilt Node", w=180, h=120, thk=80, length=180, v_v=12, i_a=0.5, grade="IP68 Geokon/Campbell SHM"),
            _mv("PIEZO-GW-SENSOR", "Subsurface Vibrating-Wire Piezometer & Air Quality Node", w=200, h=250, thk=150, length=200, v_v=24, i_a=1.0, grade="IP68 LoRaWAN + Modbus"),
        ],
    },
    {
        "catalog_id": "mep_solar_bess_buried",
        "name": "Rooftop Solar PV Array, BESS Container & Buried Utility Duct Bank",
        "family": "mep_smart_renewables",
        "profile": "mep_equipment",
        "service_discipline": "Smart",
        "default_system_id": "RENEW-PV",
        "registry_ids": ["COMP-C06-017", "COMP-C06-018"],
        "standards": ["IEC 61215", "NFPA 855 BESS", "IEEE 525"],
        "ifc_entity": "IFCELECTRICGENERATOR",
        "ifc_predefined_type": "SOLARPANEL",
        "uniformat_code": "D5090",
        "uniclass_code": "Pr_60_70_65",
        "default_layer": "solar_renewables",
        "default_category": "solar_pv",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["inverter_dc_port", "mdb_ac_tie_in", "buried_duct_bank"],
        "material": _mat("pv-mono-perc-al", "composite", "IEC 61215 / 61730", 1900.0, "Tempered AR Glass + Anodized Al Rail"),
        "appearance": _app("#1e3a8a", roughness=0.22, metalness=0.55, finish="photovoltaic_blue"),
        "variants": [
            _mv("PV-ARRAY-10KWP", "10 kWp Rooftop Bifacial Solar PV Skid (4x4.5m)", w=4500, h=450, thk=4000, length=4500, v_v=800, i_a=15, clearance_m=(0.8, 0.8, 1.0), grade="550Wp Mono-PERC Tier-1"),
            _mv("BESS-500KWH-SKID", "500 kWh LFP Battery Storage + PCS Inverter Skid", w=2400, h=2600, thk=6000, length=6000, v_v=415, i_a=650, clearance_m=(1.5, 1.5, 1.0), grade="NFPA 855 Liquid-Cooled LFP"),
            _mv("DUCTBANK-4X160-UG", "4-Way 160mm Buried HV/Fiber Concrete Encased Duct Bank", w=600, h=500, thk=6000, length=6000, clearance_m=(0.5, 0.5, 1.2), grade="M20 Concrete Encased HDPE"),
        ],
    },
    # --- 6. GRANULAR LOD 350-400 INLINE VALVES, TERMINALS, BUSBARS & SHM ---
    {
        "catalog_id": "mep.hvac.vav_diffuser",
        "name": "HVAC VAV Terminal Box & 4-Way Swirl / Linear Slot Air Diffuser",
        "family": "mep_hvac",
        "profile": "mep_inline_valve",
        "service_discipline": "HVAC",
        "default_system_id": "HVAC-SA",
        "registry_ids": ["COMP-C06-003"],
        "standards": ["ASHRAE 70", "AHRI 880"],
        "ifc_entity": "IFCAIRTERMINAL",
        "ifc_predefined_type": "DIFFUSER",
        "uniformat_code": "D3040",
        "uniclass_code": "Pr_70_65_04",
        "default_layer": "mep_hvac",
        "default_category": "hvac_terminals",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["rectangular_duct", "suspended_ceiling_grid"],
        "material": _mat("al-powdercoat-diff", "steel", "Extruded Al Powder-Coated White", 2700.0, "powdercoat_white"),
        "appearance": _app("#E2E8F0", roughness=0.35, metalness=0.25, finish="matte_white_al"),
        "variants": [
            _mv("DIFFUSER-VAV-600X600", "600x600mm 4-Way Louver Ceiling Diffuser + VAV Actuator Box", w=600, h=280, thk=600, length=600, flow=0.35, flow_unit="m3/s", grade="AHRI 880 / ASHRAE 70"),
            _mv("DIFFUSER-LINEAR-1200", "1200mm 4-Slot Linear Architectural Plenums Diffuser", w=260, h=220, thk=1200, length=1200, flow=0.24, flow_unit="m3/s", grade="Powdercoated Al"),
        ],
    },
    {
        "catalog_id": "mep.plumb.gate_check_valve",
        "name": "Flanged Resilient Gate Valve & Swing Check (NRV) Pipe Valve",
        "family": "mep_plumbing",
        "profile": "mep_inline_valve",
        "service_discipline": "Plumbing",
        "default_system_id": "PLUMB-CW",
        "registry_ids": ["COMP-C06-007", "COMP-C06-008"],
        "standards": ["EN 1171", "BS 5163 PN16", "IS 14846"],
        "ifc_entity": "IFCVALVE",
        "ifc_predefined_type": "ISOLATING",
        "uniformat_code": "D2020",
        "uniclass_code": "Pr_65_54_96",
        "default_layer": "mep_plumbing",
        "default_category": "plumbing_valves",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["flanged_pipe_dn150", "pump_header"],
        "material": _mat("di-epoxy-valve", "steel", "GGG50 Ductile Iron / EPDM Disc", 7100.0, "fusion_epoxy_blue"),
        "appearance": _app("#0284C7", roughness=0.40, metalness=0.55, finish="epoxy_blue_valve"),
        "variants": [
            _mv("VALVE-GATE-DN150-PN16", "DN150 PN16 Resilient-Seated Handwheel Gate Valve", w=285, h=520, thk=285, length=356, dn=150.0, grade="BS 5163 PN16"),
            _mv("VALVE-NRV-DN200-PN16", "DN200 PN16 Bolted-Bonnet Swing Check Non-Return Valve", w=340, h=380, thk=340, length=495, dn=200.0, grade="IS 5312 / BS 1868"),
        ],
    },
    {
        "catalog_id": "mep.fire.sprinkler_hydrant",
        "name": "UL/FM K80 Sprinkler Pendant Drop & External Pillar Fire Hydrant",
        "family": "mep_fire",
        "profile": "mep_inline_valve",
        "service_discipline": "Fire",
        "default_system_id": "FIRE-FPS",
        "registry_ids": ["COMP-C06-009"],
        "standards": ["NFPA 13", "NFPA 24 / UL 246", "IS 908"],
        "ifc_entity": "IFCFIRESUPPRESSIONTERMINAL",
        "ifc_predefined_type": "SPRINKLER",
        "uniformat_code": "D4010",
        "uniclass_code": "Pr_70_55_31",
        "default_layer": "mep_fire",
        "default_category": "fire_terminals",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["branch_tee", "yard_ring_main"],
        "material": _mat("red-enamel-fire", "steel", "Brass/CI Epoxy Safety Red", 7800.0, "safety_red_enamel"),
        "appearance": _app("#DC2626", roughness=0.35, metalness=0.60, finish="fire_red_enamel"),
        "variants": [
            _mv("SPRINKLER-PENDANT-K80", "K80 Standard-Response Pendent Sprinkler + Escutcheon", w=110, h=140, thk=110, length=110, dn=25.0, flow=80.0, flow_unit="L/min", grade="UL/FM 68C Glass Bulb"),
            _mv("HYDRANT-PILLAR-DN100", "DN100 2-Way External Pillar Fire Hydrant + Storz Outlets", w=320, h=950, thk=320, length=320, dn=100.0, flow=30.0, flow_unit="L/s", grade="NFPA 24 / IS 908"),
        ],
    },
    {
        "catalog_id": "mep.elec.busbar_riser",
        "name": "1600A-2500A Sandwich Rising Main Busbar Trunking & Tap-Off Box",
        "family": "mep_electrical",
        "profile": "mep_inline_valve",
        "service_discipline": "Electrical",
        "default_system_id": "ELEC-LV",
        "registry_ids": ["COMP-C06-004", "COMP-C06-005"],
        "standards": ["IEC 61439-6", "UL 857"],
        "ifc_entity": "IFCCABLECARRIERSEGMENT",
        "ifc_predefined_type": "CONDUITSEGMENT",
        "uniformat_code": "D5020",
        "uniclass_code": "Pr_65_70_11",
        "default_layer": "mep_electrical",
        "default_category": "electrical_busway",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["lv_switchboard", "riser_shaft_bracket"],
        "material": _mat("cu-al-busway", "steel", "Al/Cu Sandwich Busbars in IP55 Housing", 4800.0, "epoxy_slate"),
        "appearance": _app("#F59E0B", roughness=0.34, metalness=0.72, finish="copper_clad_busway"),
        "variants": [
            _mv("BUSBAR-AL-1600A-3M", "1600A 4P Aluminum Rising Main Busbar + Tap-Off (3.0m)", w=220, h=3000, thk=180, length=220, v_v=415, i_a=1600, grade="IEC 61439-6 IP55"),
            _mv("BUSBAR-CU-2500A-3M", "2500A 4P Electrolytic Copper Busway Riser Section (3.0m)", w=250, h=3000, thk=210, length=250, v_v=415, i_a=2500, grade="IEC 61439-6 Cu"),
        ],
    },
    {
        "catalog_id": "mep.shm.sensor_station",
        "name": "SHM MEMS Tri-Axial Tilt/Accelerometer & Ultrasonic Weather Station",
        "family": "mep_smart_renewables",
        "profile": "mep_inline_valve",
        "service_discipline": "Smart",
        "default_system_id": "SMART-SHM",
        "registry_ids": ["COMP-C10-001", "COMP-C10-002"],
        "standards": ["IS 1893 SHM", "FHWA Bridges SHM", "WMO No. 8"],
        "ifc_entity": "IFCSENSOR",
        "ifc_predefined_type": "MOVEMENTSENSOR",
        "uniformat_code": "D5090",
        "uniclass_code": "Pr_75_51_52",
        "default_layer": "smart_sensors",
        "default_category": "smart_infrastructure",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["structural_pier_face", "pylon_crown", "modbus_rtu"],
        "material": _mat("ss316-shm-sensor", "steel", "SS316/Anodized Al IP68", 3500.0, "anodized_teal"),
        "appearance": _app("#0D9488", roughness=0.30, metalness=0.65, finish="shm_sensor_teal"),
        "variants": [
            _mv("SHM-TILT-ACCEL-NODE", "MEMS Tri-Axial Accelerometer + Biaxial Tiltmeter + Antenna", w=220, h=340, thk=160, length=220, v_v=24, i_a=0.4, grade="IP68 +/-2g MEMS"),
            _mv("SHM-WEATHER-MAST", "Ultrasonic 2D Anemometer, Rain/Temp Weather Mast (2.5m)", w=480, h=2500, thk=480, length=480, v_v=24, i_a=0.8, grade="WMO IP67 Mast"),
        ],
    },
)


def list_mep_catalog(
    family: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    items = [deepcopy(it) for it in MEP_CATALOG_SEED]
    if family:
        items = [it for it in items if it["family"] == family]
    if query:
        q = query.strip().lower()
        items = [
            it
            for it in items
            if q in it["name"].lower()
            or q in it["catalog_id"].lower()
            or any(q in v["label"].lower() for v in it["variants"])
        ]
    return {
        "families": list(MEP_FAMILIES),
        "count": len(items),
        "items": items,
    }


def export_mep_catalog_json(path: str) -> None:
    payload = {
        "version": "1.0.0",
        "families": list(MEP_FAMILIES),
        "items": list(MEP_CATALOG_SEED),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)


@lru_cache(maxsize=1)
def _mep_by_id() -> dict[str, dict[str, Any]]:
    return {it["catalog_id"]: it for it in MEP_CATALOG_SEED}


def build_mep_component(
    *,
    catalog_id: str,
    component_id: str,
    variant_id: str | None = None,
    name: str | None = None,
    layer: str | None = None,
    category: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    centerline_m: list[tuple[float, float, float]] | None = None,
    system_id: str | None = None,
    ports: list[dict[str, Any]] | None = None,
    dimension_overrides_mm: dict[str, Any] | None = None,
    floor_index: int | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    installation_stage: str = "mepf_first_second_fix",
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry = _mep_by_id().get(catalog_id)
    if entry is None:
        raise ValueError(f"Unknown mep catalog_id: {catalog_id}")
    if variant_id:
        variant = next((v for v in entry["variants"] if v["variant_id"] == variant_id), None)
        if variant is None:
            raise ValueError(f"Unknown variant_id '{variant_id}' for catalog_id '{catalog_id}'")
    else:
        variant = entry["variants"][0]

    ov = dimension_overrides_mm or {}
    if centerline_m and len(centerline_m) >= 2:
        xs = [p[0] for p in centerline_m]
        ys = [p[1] for p in centerline_m]
        zs = [p[2] for p in centerline_m]
        if position_m == (0.0, 0.0, 0.0):
            position_m = (
                round(0.5 * (min(xs) + max(xs)), 4),
                round(0.5 * (min(ys) + max(ys)), 4),
                round(0.5 * (min(zs) + max(zs)), 4),
            )

    w_mm = ov.get("width_mm", variant.get("width_mm"))
    h_mm = ov.get("height_mm", variant.get("height_mm"))
    t_mm = ov.get("thickness_mm", variant.get("thickness_mm"))
    l_mm = ov.get("length_mm", variant.get("length_mm"))
    dw_mm = ov.get("duct_width_mm", variant.get("duct_width_mm"))
    dh_mm = ov.get("duct_height_mm", variant.get("duct_height_mm"))
    dn_mm = ov.get("nominal_dia_mm", variant.get("nominal_dia_mm"))

    geom_raw: dict[str, Any] = {
        "profile": entry["profile"],
        "width_mm": w_mm,
        "height_mm": h_mm,
        "thickness_mm": t_mm,
        "length_mm": l_mm,
        "centerline_m": centerline_m,
        "system_id": system_id or entry["default_system_id"],
        "service_discipline": entry["service_discipline"],
        "ports": ports or [],
        "route_slope_pct": ov.get("route_slope_pct", variant.get("route_slope_pct")),
        "duct_width_mm": dw_mm,
        "duct_height_mm": dh_mm,
        "nominal_dia_mm": dn_mm,
        "wall_thickness_mm": ov.get("wall_thickness_mm", variant.get("wall_thickness_mm")),
        "insulation_mm": ov.get("insulation_mm", variant.get("insulation_mm")),
        "flow_rate": ov.get("flow_rate", variant.get("flow_rate")),
        "flow_rate_unit": variant.get("flow_rate_unit"),
        "voltage_v": variant.get("voltage_v"),
        "current_a": variant.get("current_a"),
        "maintenance_clearance_m": variant.get("maintenance_clearance_m"),
        "floor_index": floor_index,
        "dimension_source": "custom" if ov else "standard_catalog",
    }

    tmp = UniversalComponentProperties.model_validate({
        "identity": {
            "component_id": component_id,
            "catalog_id": catalog_id,
            "family": entry["family"],
            "variant": variant["variant_id"],
            "revision": 1,
        },
        "geometry": geom_raw,
        "material": {**entry["material"], "grade": variant.get("grade") or "MEPF Spec"},
    })
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(tmp.geometry, entry["material"]["density_kg_m3"], 1)

    if centerline_m and len(centerline_m) >= 2:
        xs = [p[0] for p in centerline_m]
        ys = [p[1] for p in centerline_m]
        zs = [p[2] for p in centerline_m]
        sec_w = max(0.08, float(dw_mm or dn_mm or w_mm or 200.0) / 1000.0)
        sec_h = max(0.08, float(dh_mm or dn_mm or h_mm or 200.0) / 1000.0)
        bbox = [
            round(max(sec_w, max(xs) - min(xs) + sec_w * 0.5), 4),
            round(max(sec_w, max(ys) - min(ys) + sec_w * 0.5), 4),
            round(max(sec_h, max(zs) - min(zs) + sec_h * 0.5), 4),
        ]
    else:
        sx = max(0.1, float(w_mm or dw_mm or dn_mm or 600.0) / 1000.0)
        sy = max(0.1, float(t_mm or l_mm or 600.0) / 1000.0)
        sz = max(0.1, float(h_mm or dh_mm or dn_mm or 600.0) / 1000.0)
        bbox = [round(sx, 4), round(sy, 4), round(sz, 4)]

    universal = {
        "identity": {
            "component_id": component_id,
            "catalog_id": catalog_id,
            "family": entry["family"],
            "variant": variant["variant_id"],
            "revision": 1,
        },
        "geometry": tmp.geometry.model_dump(),
        "material": {
            **entry["material"],
            "grade": variant.get("grade") or "MEPF Spec",
        },
        "placement": {
            "position_m": [round(float(v), 4) for v in position_m],
            "rotation_deg": [round(float(v), 2) for v in rotation_deg],
            "scale": [1.0, 1.0, 1.0],
            "local_axes": {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
            "snap_points": [
                {"id": p.get("id", f"port-{idx}"), "label": p.get("label", "Service Port"), "role": "service_port", "local_m": p.get("pt_m", [0, 0, 0]), "normal_local": [1.0, 0.0, 0.0], "interface_type": tmp.geometry.system_id or "mep"}
                for idx, p in enumerate(ports or [{"id": "port_1", "label": "Primary Service Port"}])
            ],
        },
        "connections": {
            "attachment_points": [p.get("id", "port_1") for p in (ports or [{"id": "port_1"}])],
            "host_component_id": host_component_id,
            "compatible_interfaces": list(entry["compatible_interfaces"]),
            "constraints": (
                [{"constraint_type": "host_face", "target_component_id": host_component_id, "offset_m": [0.0, 0.0, 0.0]}]
                if host_component_id
                else []
            ),
        },
        "engineering": {
            "standards": list(entry["standards"]),
            "source_type": "custom" if ov else "standard_catalog",
            "evidence": f"Plan 06 MEPF service ({variant['label']}, sys={tmp.geometry.system_id})",
            "engineering_status": "catalog_standard_unverified_project",
            "missing_evidence": [],
        },
        "quantities": {
            "count": 1,
            "length_m": length_m,
            "area_m2": area_m2,
            "volume_m3": vol_m3,
            "mass_kg": mass_kg,
            "unit": entry["unit"],
            "included": entry["included_in_qty"],
        },
        "bim": {
            "ifc_entity": entry["ifc_entity"],
            "ifc_predefined_type": entry["ifc_predefined_type"],
            "properties": {
                "Standard": ", ".join(entry["standards"]),
                "Variant": variant["variant_id"],
                "SystemId": tmp.geometry.system_id,
                "ServiceDiscipline": entry["service_discipline"],
                **({"NominalDiaMm": dn_mm} if dn_mm else {}),
                **({"DuctSizeMm": f"{dw_mm}x{dh_mm}"} if dw_mm and dh_mm else {}),
                **({"FlowRate": tmp.geometry.flow_rate} if tmp.geometry.flow_rate is not None else {}),
                **({"VoltageV": tmp.geometry.voltage_v} if tmp.geometry.voltage_v is not None else {}),
                **({"MaintenanceClearanceM": tmp.geometry.maintenance_clearance_m} if tmp.geometry.maintenance_clearance_m else {}),
            },
            "requested_lod": 350,
            "achieved_lod": 350,
            "uniformat_code": entry["uniformat_code"],
            "uniclass_code": entry["uniclass_code"],
        },
        "visualization": {
            "appearance": dict(entry["appearance"]),
            "simplified_proxy": {"kind": "box", "size_m": bbox},
            "xray_layer": {"structural_tier": "mepf_services", "layer_group": "MEPF & Smart Infrastructure"},
            "detail_zoom_threshold_m": 25.0,
        },
        "construction": {
            "installation_stage": installation_stage,
            "assembly_id": assembly_id,
            "assembly_role": assembly_role,
            "parent_id": host_component_id,
        },
    }

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "name": name or variant["label"],
            "category": category or entry["default_category"],
            "layer": layer or entry["default_layer"],
            "layer_group": "MEPF & Smart Infrastructure",
            "structural_tier": "mepf_services",
            "material_family": entry["material"]["family"],
            "transform": {
                "position": [round(float(v), 4) for v in position_m],
                "rotation_deg": [round(float(v), 2) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "dimensions": {
                "length_m": bbox[0],
                "width_m": bbox[1],
                "height_m": bbox[2],
                "thickness_m": bbox[2],
            },
            "geometry": {"kind": "box", "size": bbox},
            "metadata": {
                "catalog_id": catalog_id,
                "variant_id": variant["variant_id"],
                "system_id": tmp.geometry.system_id,
                "service_discipline": entry["service_discipline"],
                "floor_index": floor_index,
                **(extras or {}),
            },
            "universal": universal,
        },
        in_place=True,
    )
