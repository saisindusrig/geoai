"""Primary Structural Frame & Connection Universal Catalog (Plan 04 §4.1-4.3).

Covers Collection 4 (COMP-C04-001 through COMP-C04-004):
  - Reinforced Concrete Systems: pedestals, rectangular/circular/L/T columns, beams, solid/flat/waffle slabs, shear walls/cores & stairs
  - Structural Steel & PEB: I/H, C, L, T, SHS/RHS/CHS, tapered PEB frames, trusses, bracing, purlins, plate girders & MERO space frames
  - Steel Connection Assemblies: baseplates, moment end plates & haunches, gussets, splices, shear fin tabs, cleats & stiffeners
  - Timber & Long-Span Structures: glulam beams & arches, CLT panels, joist hangers, domes, barrel/hypar shells & tensile cable/membrane roofs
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
    compute_structural_section_properties,
    resolve_effective_profile,
)

STRUCTURAL_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "rcc_structural", "label": "Reinforced Concrete Frame", "discipline": "STR"},
    {"id": "steel_structural", "label": "Structural Steel & PEB", "discipline": "STR"},
    {"id": "steel_connections", "label": "Steel Connections (LOD 350-400)", "discipline": "STR"},
    {"id": "timber_long_span", "label": "Timber & Long-Span Shells", "discipline": "STR"},
)


def _sv(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    d: float | None = None,
    length: float | None = None,
    od: float | None = None,
    wall: float | None = None,
    bf: float | None = None,
    tw: float | None = None,
    tf: float | None = None,
    start_d: float | None = None,
    end_d: float | None = None,
    leg_w: float | None = None,
    bolt_count: int | None = None,
    weld_leg: float | None = None,
    r1: float | None = None,
    r2: float | None = None,
    taper_deg: float | None = None,
    lip: float | None = None,
    vent_dia: float | None = None,
    freeform_recipe: dict[str, Any] | None = None,
    grade: str = "Fe 500 / M30",
    yield_mpa: float | None = 250.0,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "diameter_mm": d,
        "length_mm": length,
        "outer_diameter_mm": od,
        "wall_thickness_mm": wall,
        "flange_width_mm": bf,
        "web_thickness_mm": tw,
        "flange_thickness_mm": tf,
        "start_depth_mm": start_d,
        "end_depth_mm": end_d,
        "leg_width_mm": leg_w,
        "bolt_count": bolt_count,
        "weld_leg_mm": weld_leg,
        "grade": grade,
        "yield_strength_mpa": yield_mpa,
    }
    if r1 is not None:
        out["root_radius_mm"] = r1
    if r2 is not None:
        out["toe_radius_mm"] = r2
    if taper_deg is not None:
        out["flange_taper_deg"] = taper_deg
    if lip is not None:
        out["lip_mm"] = lip
    if vent_dia is not None:
        out["vent_hole_dia_mm"] = vent_dia
    if freeform_recipe is not None:
        out["freeform_recipe"] = freeform_recipe
    return out


def _mat(mat_id: str, family: str, standard: str, density: float, finish: str) -> dict[str, Any]:
    return {
        "material_id": mat_id,
        "family": family,
        "standard": standard,
        "density_kg_m3": density,
        "finish": finish,
    }


def _app(color: str, roughness: float = 0.55, metalness: float = 0.35, finish: str = "structural") -> dict[str, Any]:
    return {"color": color, "roughness": roughness, "metalness": metalness, "finish": finish}


STRUCTURAL_CATALOG_SEED: tuple[dict[str, Any], ...] = (
    # --- 1. REINFORCED CONCRETE SYSTEMS ---
    {
        "catalog_id": "str_rcc_column",
        "name": "RCC Column & Pedestal (Rect / Circular / L / T)",
        "family": "rcc_structural",
        "profile": "rcc_column",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-001"],
        "standards": ["IS 456:2000", "ACI 318-19"],
        "ifc_entity": "IFCCOLUMN",
        "ifc_predefined_type": "COLUMN",
        "uniformat_code": "B1010",
        "uniclass_code": "Pr_20_85_16",
        "default_layer": "columns",
        "default_category": "column",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["footing_top", "beam_soffit", "drop_panel", "column_capital"],
        "material": _mat("concrete-m30", "concrete", "IS 456 / ACI 318", 2500.0, "Cast-in-place form finish"),
        "appearance": _app("#9aa3ad", roughness=0.82, metalness=0.04, finish="form_concrete"),
        "variants": [
            _sv("RCC-COL-400X400", "400x400 mm Rect Column M30", w=400, h=400, length=3600, grade="M30 Concrete", yield_mpa=30.0),
            _sv("RCC-COL-450X600", "450x600 mm Heavy Rect Column M35", w=450, h=600, length=4200, grade="M35 Concrete", yield_mpa=35.0),
            _sv("RCC-COL-CIR-600", "600 mm Dia Circular Column M35", d=600, w=600, h=600, length=4200, grade="M35 Concrete", yield_mpa=35.0),
            _sv("RCC-PED-700X700", "700x700 mm Column Pedestal M30", w=700, h=700, length=1200, grade="M30 Concrete", yield_mpa=30.0),
        ],
    },
    {
        "catalog_id": "str_rcc_beam",
        "name": "RCC Beam & Transfer Girder",
        "family": "rcc_structural",
        "profile": "rcc_beam",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-001"],
        "standards": ["IS 456:2000", "ACI 318-19"],
        "ifc_entity": "IFCBEAM",
        "ifc_predefined_type": "BEAM",
        "uniformat_code": "B1010",
        "uniclass_code": "Pr_20_85_08",
        "default_layer": "beams",
        "default_category": "beam",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["column_face", "slab_soffit", "transfer_support"],
        "material": _mat("concrete-m30", "concrete", "IS 456 / ACI 318", 2500.0, "Cast-in-place form finish"),
        "appearance": _app("#8e97a3", roughness=0.80, metalness=0.05, finish="form_concrete"),
        "variants": [
            _sv("RCC-BM-300X500", "300x500 mm Primary Beam M30", w=300, h=500, length=6000, grade="M30 Concrete", yield_mpa=30.0),
            _sv("RCC-BM-230X400", "230x400 mm Secondary / Plinth Beam M25", w=230, h=400, length=5000, grade="M25 Concrete", yield_mpa=25.0),
            _sv("RCC-TR-450X900", "450x900 mm Transfer Girder M40", w=450, h=900, length=9000, grade="M40 Concrete", yield_mpa=40.0),
        ],
    },
    {
        "catalog_id": "str_rcc_slab",
        "name": "RCC Slab, Flat Drop Panel & Waffle / Hollow-Core",
        "family": "rcc_structural",
        "profile": "rcc_slab",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-001"],
        "standards": ["IS 456:2000", "ACI 318-19"],
        "ifc_entity": "IFCSLAB",
        "ifc_predefined_type": "FLOOR",
        "uniformat_code": "B1010",
        "uniclass_code": "Pr_20_85_80",
        "default_layer": "slabs",
        "default_category": "slab",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["beam_top", "column_capital", "shear_wall"],
        "material": _mat("concrete-m30", "concrete", "IS 456 / ACI 318", 2500.0, "Power-troweled concrete slab"),
        "appearance": _app("#aeb6c0", roughness=0.78, metalness=0.04, finish="troweled_concrete"),
        "variants": [
            _sv("RCC-SLAB-150", "150 mm Two-Way Solid Slab", w=6000, h=6000, thk=150, grade="M30 Concrete", yield_mpa=30.0),
            _sv("RCC-DROP-2400", "2400x2400x250 mm Flat Slab Drop Panel", w=2400, h=2400, thk=250, grade="M35 Concrete", yield_mpa=35.0),
            _sv("RCC-WAFFLE-400", "400 mm Waffle / Ribbed Slab Module", w=6000, h=6000, thk=400, grade="M35 Concrete", yield_mpa=35.0),
            _sv("PC-HC-200", "1200x200 mm Precast Hollow-Core Plank", w=1200, h=6000, thk=200, grade="M45 Precast", yield_mpa=45.0),
            _sv(
                "RCC-FREEFORM-BOOLEAN",
                "Sculpted Voided RCC Transfer Massing",
                w=8000, h=8000, thk=600, length=8000,
                freeform_recipe={
                    "operation": "freeform_boolean",
                    "boolean_op": "difference",
                    "shape_a": {"kind": "box", "center_m": [0.0, 0.0, 0.0], "size_m": [8.0, 8.0, 0.6]},
                    "shape_b": {"kind": "cylinder", "center_m": [0.0, 0.0, 0.0], "radius_m": 1.6, "height_m": 1.0},
                },
                grade="M40 Sculpted Transfer Slab",
                yield_mpa=40.0,
            ),
        ],
    },
    {
        "catalog_id": "str_rcc_core_stair",
        "name": "RCC Shear Wall, Lift Core & Stair Flight",
        "family": "rcc_structural",
        "profile": "rcc_slab",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-001"],
        "standards": ["IS 13920:2016", "ACI 318-19"],
        "ifc_entity": "IFCWALLSTANDARDCASE",
        "ifc_predefined_type": "SHEAR",
        "uniformat_code": "B1010",
        "uniclass_code": "Pr_20_85_95",
        "default_layer": "walls",
        "default_category": "shear_wall",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["slab_edge", "foundation_raft", "core_corner"],
        "material": _mat("concrete-m35", "concrete", "IS 13920", 2500.0, "Smooth steel-shuttered core"),
        "appearance": _app("#7f8996", roughness=0.80, metalness=0.06, finish="shuttered_concrete"),
        "variants": [
            _sv("RCC-SW-250", "250 mm Shear Wall Panel", w=4000, h=3600, thk=250, grade="M35 Concrete", yield_mpa=35.0),
            _sv("RCC-CORE-2400", "2400x2400 Lift Core Wall Assembly", w=2400, h=3600, thk=250, grade="M35 Concrete", yield_mpa=35.0),
            _sv("RCC-STAIR-1200", "1200 mm Dog-Legged Waist Slab Flight", w=1200, h=3200, thk=175, grade="M30 Concrete", yield_mpa=30.0),
        ],
    },
    # --- 2. STRUCTURAL STEEL & PEB ---
    {
        "catalog_id": "str_steel_i_section",
        "name": "Hot-Rolled Steel I/H Beam & Column (ISMB/ISHB/W)",
        "family": "steel_structural",
        "profile": "i_section",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-002"],
        "standards": ["IS 800:2007", "AISC 360-22", "IS 808"],
        "ifc_entity": "IFCBEAM",
        "ifc_predefined_type": "BEAM",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_42",
        "default_layer": "steel",
        "default_category": "steel_beam",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["baseplate_top", "moment_endplate", "shear_fin_tab"],
        "material": _mat("steel-e350", "steel", "IS 2062 E350 / ASTM A992", STEEL_DENSITY_KG_M3, "Shot-blasted epoxy primer"),
        "appearance": _app("#4f6d8a", roughness=0.38, metalness=0.82, finish="painted_steel"),
        "variants": [
            _sv("ISMB-300", "ISMB 300 (300x140x7.7x13.1)", w=140, h=300, bf=140, tw=7.7, tf=13.1, length=6000, grade="E250", yield_mpa=250.0),
            _sv("ISMB-350", "ISMB 350 (350x140x8.1x14.2)", w=140, h=350, bf=140, tw=8.1, tf=14.2, length=6000, r1=14.0, grade="E250", yield_mpa=250.0),
            _sv("ISMB-400", "ISMB 400 (400x140x8.9x16.0)", w=140, h=400, bf=140, tw=8.9, tf=16.0, length=8000, grade="E350", yield_mpa=350.0),
            _sv("ISMB-500", "ISMB 500 (500x180x10.2x17.2)", w=180, h=500, bf=180, tw=10.2, tf=17.2, length=9000, r1=17.0, grade="E350", yield_mpa=350.0),
            _sv("ISMB-600", "ISMB 600 (600x210x12.0x20.8)", w=210, h=600, bf=210, tw=12.0, tf=20.8, length=10000, r1=20.0, grade="E350", yield_mpa=350.0),
            _sv("ISHB-300", "ISHB 300 Heavy H-Column (300x250x7.6x10.6)", w=250, h=300, bf=250, tw=7.6, tf=10.6, length=6000, r1=11.0, grade="E350", yield_mpa=350.0),
            _sv("ISHB-350", "ISHB 350 Heavy H-Column (350x250x10.1x11.6)", w=250, h=350, bf=250, tw=10.1, tf=11.6, length=6000, grade="E350", yield_mpa=350.0),
            _sv("ISHB-400", "ISHB 400 Heavy H-Column (400x250x10.6x12.7)", w=250, h=400, bf=250, tw=10.6, tf=12.7, length=7500, r1=14.0, grade="E350", yield_mpa=350.0),
            _sv("W18X50", "AISC W18x50 (457x190x9.0x14.5)", w=190, h=457, bf=190, tw=9.0, tf=14.5, length=9000, grade="ASTM A992", yield_mpa=345.0),
        ],
    },
    {
        "catalog_id": "str_steel_open_section",
        "name": "Steel C-Channel, L-Angle & T-Section",
        "family": "steel_structural",
        "profile": "c_channel",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-002"],
        "standards": ["IS 808", "AISC 360-22"],
        "ifc_entity": "IFCMEMBER",
        "ifc_predefined_type": "MEMBER",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_15",
        "default_layer": "steel",
        "default_category": "steel_member",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["gusset_plate", "double_angle_cleat"],
        "material": _mat("steel-e250", "steel", "IS 2062 E250", STEEL_DENSITY_KG_M3, "Hot-dip galvanized / primed"),
        "appearance": _app("#5d7b98", roughness=0.40, metalness=0.80, finish="galvanized_steel"),
        "variants": [
            _sv("ISMC-200", "ISMC 200 C-Channel (200x75x6.1)", w=75, h=200, bf=75, tw=6.1, tf=11.4, length=6000, grade="E250", yield_mpa=250.0),
            _sv("ISMC-250", "ISMC 250 C-Channel (250x80x7.1)", w=80, h=250, bf=80, tw=7.1, tf=14.1, length=6000, r1=12.0, grade="E250", yield_mpa=250.0),
            _sv("ISMC-300", "ISMC 300 C-Channel (300x90x7.6)", w=90, h=300, bf=90, tw=7.6, tf=13.6, length=6000, r1=13.0, grade="E250", yield_mpa=250.0),
            _sv("ISA-100X100X10", "ISA 100x100x10 Equal Angle", w=100, h=100, leg_w=100, tw=10.0, length=4500, grade="E250", yield_mpa=250.0),
            _sv("ISHT-150", "ISHT 150 Split Tee Section", w=200, h=150, bf=200, tw=8.4, tf=10.6, length=6000, grade="E250", yield_mpa=250.0),
        ],
    },
    {
        "catalog_id": "str_steel_hollow_section",
        "name": "Steel SHS / RHS / CHS Tubular Truss & Bracing",
        "family": "steel_structural",
        "profile": "rhs_tube",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-002"],
        "standards": ["IS 4923", "IS 1161", "EN 10210"],
        "ifc_entity": "IFCMEMBER",
        "ifc_predefined_type": "BRACE",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_40",
        "default_layer": "trusses",
        "default_category": "truss_member",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["gusset_plate", "mero_node", "truss_panel_node"],
        "material": _mat("steel-yst310", "steel", "IS 4923 YSt 310", STEEL_DENSITY_KG_M3, "Epoxy finish"),
        "appearance": _app("#44709d", roughness=0.35, metalness=0.85, finish="tubular_steel"),
        "variants": [
            _sv("SHS-150X150X6", "SHS 150x150x6 Square Hollow", w=150, h=150, wall=6.0, length=6000, grade="YSt 310", yield_mpa=310.0),
            _sv("RHS-200X100X6", "RHS 200x100x6 Rectangular Hollow", w=100, h=200, wall=6.0, length=6000, grade="YSt 310", yield_mpa=310.0),
            _sv("CHS-114.3X4.5", "CHS 114.3x4.5 Circular Pipe Strut", od=114.3, w=114.3, h=114.3, wall=4.5, length=6000, grade="YSt 310", yield_mpa=310.0),
            _sv("CHS-168X6", "CHS 168.3x6.3 Circular Pipe Strut", od=168.3, w=168.3, h=168.3, wall=6.3, length=6000, grade="YSt 310", yield_mpa=310.0),
            _sv("CHS-250X12", "CHS 250x12.0 Heavy Circular Arch Tube", od=250.0, w=250.0, h=250.0, wall=12.0, length=6000, grade="YSt 355", yield_mpa=355.0),
        ],
    },
    {
        "catalog_id": "str_steel_peb_tapered",
        "name": "Tapered PEB Portal Member, Plate Girder & Castellated Beam",
        "family": "steel_structural",
        "profile": "tapered_peb",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-002"],
        "standards": ["MBMA", "IS 800:2007", "AISC Design Guide 25"],
        "ifc_entity": "IFCBEAM",
        "ifc_predefined_type": "JOIST",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_64",
        "default_layer": "steel",
        "default_category": "peb_frame",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["baseplate_top", "moment_endplate", "eave_haunch"],
        "material": _mat("steel-345mpa", "steel", "ASTM A572 Gr.50 / E350", STEEL_DENSITY_KG_M3, "Red-oxide PEB enamel"),
        "appearance": _app("#b24339", roughness=0.45, metalness=0.72, finish="peb_enamel"),
        "variants": [
            _sv("PEB-COL-300-650", "PEB Tapered Column (300->650 mm, 200x10 flg)", w=200, h=475, bf=200, start_d=300, end_d=650, tw=8.0, tf=12.0, length=7500, grade="A572 Gr.50", yield_mpa=345.0),
            _sv("PEB-RAF-650-350", "PEB Tapered Rafter (650->350 mm, 180x10 flg)", w=180, h=500, bf=180, start_d=650, end_d=350, tw=6.0, tf=10.0, length=10000, grade="A572 Gr.50", yield_mpa=345.0),
            _sv("PLATE-GIRDER-900", "Built-Up Plate Girder (900x300x12x20)", w=300, h=900, bf=300, start_d=900, end_d=900, tw=12.0, tf=20.0, length=12000, grade="E350", yield_mpa=350.0),
            _sv("CELLULAR-520", "Castellated / Cellular Web Beam (520x180)", w=180, h=520, bf=180, tw=8.0, tf=12.0, length=9000, grade="E350", yield_mpa=350.0),
        ],
    },
    {
        "catalog_id": "str_steel_purlin_spaceframe",
        "name": "PEB Z/C Roof Purlin & MERO Space-Frame Ball Node",
        "family": "steel_structural",
        "profile": "c_channel",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-002"],
        "standards": ["IS 811", "AISI S100", "DIN 18800"],
        "ifc_entity": "IFCMEMBER",
        "ifc_predefined_type": "PURLIN",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_68",
        "default_layer": "steel",
        "default_category": "purlin",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["rafter_top_flange", "spaceframe_tube"],
        "material": _mat("steel-z275", "steel", "IS 277 Z275 / S350GD", STEEL_DENSITY_KG_M3, "Cold-formed galvanized"),
        "appearance": _app("#9cb0c4", roughness=0.32, metalness=0.88, finish="galvanized_zinc"),
        "variants": [
            _sv("Z-PURLIN-150X2.0", "150Z50x25x2.0 Cold-Formed Roof Purlin", w=50, h=150, bf=50, tw=2.0, tf=2.0, lip=25.0, length=6000, grade="S350GD", yield_mpa=350.0),
            _sv("Z-PURLIN-200X2.5", "200Z65x2.5 Cold-Formed Roof Purlin", w=65, h=200, bf=65, tw=2.5, tf=2.5, length=6000, grade="S350GD", yield_mpa=350.0),
            _sv("C-GIRT-175X2.0", "175C60x2.0 Wall Girt / Eave Strut", w=60, h=175, bf=60, tw=2.0, tf=2.0, length=6000, grade="S350GD", yield_mpa=350.0),
            _sv("MERO-BALL-180", "180 mm Dia Forged Steel Space-Frame MERO Node", od=180, d=180, w=180, h=180, length=180, grade="C45 Forged", yield_mpa=450.0),
        ],
    },
    # --- 3. STEEL CONNECTION ASSEMBLIES ---
    {
        "catalog_id": "str_conn_baseplate",
        "name": "Steel Column Base Plate w/ Stiffeners & Anchor Bolts",
        "family": "steel_connections",
        "profile": "steel_plate",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-003"],
        "standards": ["AISC Design Guide 1", "IS 800:2007"],
        "ifc_entity": "IFCPLATE",
        "ifc_predefined_type": "BASE_PLATE",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_76_28",
        "default_layer": "connections",
        "default_category": "steel_connection",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["column_base", "footing_pedestal_top", "anchor_bolt_array"],
        "material": _mat("steel-e350", "steel", "IS 2062 E350", STEEL_DENSITY_KG_M3, "Hot-dip galvanized + 40mm grout"),
        "appearance": _app("#3d5a73", roughness=0.35, metalness=0.88, finish="galvanized_steel"),
        "variants": [
            _sv("BP-450X450X25-4M24", "450x450x25 Base Plate + 4xM24 Anchors", w=450, h=450, thk=25, bolt_count=4, weld_leg=8.0, grade="E350 + Gr.8.8", yield_mpa=350.0),
            _sv("BP-600X600X32-6M27", "600x600x32 Moment Base Plate + 6xM27 Anchors", w=600, h=600, thk=32, bolt_count=6, weld_leg=10.0, grade="E350 + Gr.8.8", yield_mpa=350.0),
            _sv("BP-650X450X40-4M24", "650x450x40 Base Plate w/ 50mm Vent + 4xM24 Anchors", w=650, h=450, thk=40, bolt_count=4, weld_leg=10.0, vent_dia=50.0, grade="E350 + Gr.8.8", yield_mpa=350.0),
            _sv("SHEAR-LUG-PL32X250", "PL32x250 Welded Shear Key Lug (E250BR)", w=250, h=90, thk=32, weld_leg=12.0, grade="E250BR", yield_mpa=250.0),
            _sv("GROUT-BED-NS40", "Non-Shrink Cementitious Grout Bed (40 mm)", w=480, h=480, thk=40, grade="M50 Non-Shrink Grout", yield_mpa=50.0),
        ],
    },
    {
        "catalog_id": "str_conn_moment_endplate",
        "name": "Bolted Moment End-Plate, Haunch & Continuity Stiffener",
        "family": "steel_connections",
        "profile": "steel_plate",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-003"],
        "standards": ["AISC Design Guide 4", "IS 800:2007 Cl.10"],
        "ifc_entity": "IFCPLATE",
        "ifc_predefined_type": "SPLICE_PLATE",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_76_28",
        "default_layer": "connections",
        "default_category": "steel_connection",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["beam_end", "column_flange", "ridge_apex"],
        "material": _mat("steel-e350", "steel", "IS 2062 E350 / HSFG 10.9", STEEL_DENSITY_KG_M3, "Epoxy shop coat"),
        "appearance": _app("#2f4f6f", roughness=0.34, metalness=0.90, finish="machined_steel"),
        "variants": [
            _sv("MEP-240X520X22-8M20", "240x520x22 Extended End Plate (8xM20 10.9)", w=240, h=520, thk=22, bolt_count=8, weld_leg=8.0, grade="E350 + HSFG 10.9", yield_mpa=350.0),
            _sv("HAUNCH-300X850X16", "Tapered Eave Haunch + Stiffener Assembly", w=200, h=850, thk=16, bolt_count=10, weld_leg=8.0, grade="E350", yield_mpa=350.0),
        ],
    },
    {
        "catalog_id": "str_conn_gusset_splice",
        "name": "Truss Gusset Plate, Flange Splice, Fin Plate & Cleat",
        "family": "steel_connections",
        "profile": "gusset_plate",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-003"],
        "standards": ["IS 800:2007", "AISC 360-22 Ch.J"],
        "ifc_entity": "IFCPLATE",
        "ifc_predefined_type": "GUSSET_PLATE",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_76_28",
        "default_layer": "connections",
        "default_category": "steel_connection",
        "unit": "kg",
        "included_in_qty": True,
        "compatible_interfaces": ["truss_node", "beam_web", "bracing_end"],
        "material": _mat("steel-e250", "steel", "IS 2062 E250", STEEL_DENSITY_KG_M3, "Shot-blasted primer"),
        "appearance": _app("#4b647d", roughness=0.38, metalness=0.86, finish="painted_steel"),
        "variants": [
            _sv("GUSSET-380X320X12", "380x320x12 mm Truss / Bracing Gusset", w=380, h=320, thk=12, bolt_count=4, weld_leg=6.0, grade="E250", yield_mpa=250.0),
            _sv("SPLICE-420X240X14", "420x240x14 mm Bolted Flange/Web Splice", w=420, h=240, thk=14, bolt_count=8, weld_leg=0.0, grade="E350", yield_mpa=350.0),
            _sv("FIN-120X280X10", "120x280x10 mm Shear Tab / Double-Angle Cleat", w=120, h=280, thk=10, bolt_count=3, weld_leg=6.0, grade="E250", yield_mpa=250.0),
        ],
    },
    # --- 4. TIMBER & LONG-SPAN SHELLS ---
    {
        "catalog_id": "str_timber_glulam",
        "name": "Structural Glulam Beam & Parabolic Arch",
        "family": "timber_long_span",
        "profile": "glulam_member",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-004"],
        "standards": ["EN 1995-1-1 (Eurocode 5)", "ANSI/AITC A190.1"],
        "ifc_entity": "IFCBEAM",
        "ifc_predefined_type": "BEAM",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_86",
        "default_layer": "timber",
        "default_category": "glulam_member",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["post_base_shoe", "joist_hanger", "apex_pin_joint"],
        "material": _mat("timber-gl28h", "timber", "EN 14080 GL28h", 500.0, "UV clear architectural sealer"),
        "appearance": _app("#c99455", roughness=0.68, metalness=0.02, finish="sealed_glulam"),
        "variants": [
            _sv("GL28H-200X640", "200x640 mm GL28h Long-Span Beam", w=200, h=640, length=12000, grade="GL28h Spruce", yield_mpa=28.0),
            _sv("GL32H-240X900-ARCH", "240x900 mm GL32h Parabolic Arch Rib", w=240, h=900, length=18000, grade="GL32h Spruce", yield_mpa=32.0),
            _sv(
                "GL32H-FREEFORM-SWEEP",
                "Swept Curved Glulam Arch Spine Rib",
                w=240, h=750, thk=240, length=14000,
                freeform_recipe={
                    "operation": "freeform_sweep",
                    "section_xy_m": [[-0.12, -0.375], [0.12, -0.375], [0.12, 0.375], [-0.12, 0.375]],
                    "spine_points_m": [[-7.0, 0.0, 0.0], [-3.5, 0.0, 2.8], [0.0, 0.0, 3.8], [3.5, 0.0, 2.8], [7.0, 0.0, 0.0]],
                    "twist_deg": 0.0,
                },
                grade="GL32h Curved Spruce",
                yield_mpa=32.0,
            ),
        ],
    },
    {
        "catalog_id": "str_timber_clt_panel",
        "name": "Cross-Laminated Timber (CLT) Panel & Steel Hanger",
        "family": "timber_long_span",
        "profile": "clt_panel",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-004"],
        "standards": ["EN 1995-1-1", "PRG 320"],
        "ifc_entity": "IFCSLAB",
        "ifc_predefined_type": "ROOF",
        "uniformat_code": "B1010",
        "uniclass_code": "Pr_20_85_19",
        "default_layer": "timber",
        "default_category": "clt_panel",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["glulam_top", "joist_hanger", "post_shoe"],
        "material": _mat("timber-clt-c24", "timber", "EN 16351 C24 CLT", 500.0, "Kiln-dried sanded CLT"),
        "appearance": _app("#d7ab73", roughness=0.72, metalness=0.02, finish="planed_timber"),
        "variants": [
            _sv("CLT-5PLY-175", "5-Ply 175 mm CLT Roof/Floor Panel (2.4x6m)", w=2400, h=6000, thk=175, grade="C24 CLT 5-Ply", yield_mpa=24.0),
            _sv("CLT-7PLY-245", "7-Ply 245 mm Heavy CLT Deck (2.4x8m)", w=2400, h=8000, thk=245, grade="C24 CLT 7-Ply", yield_mpa=24.0),
        ],
    },
    {
        "catalog_id": "str_longspan_dome_shell",
        "name": "Ribbed / Geodesic Dome, Vault & Hypar Thin Shell",
        "family": "timber_long_span",
        "profile": "hypar_shell",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-004"],
        "standards": ["IS 2210", "ACI 334.1R", "EN 1993-1-6"],
        "ifc_entity": "IFCROOF",
        "ifc_predefined_type": "DOME_ROOF",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_20_85_25",
        "default_layer": "shells",
        "default_category": "thin_shell",
        "unit": "m3",
        "included_in_qty": True,
        "compatible_interfaces": ["edge_beam", "tension_ring", "buttress_support"],
        "material": _mat("concrete-m40-shell", "concrete", "IS 2210 / ACI 334", 2500.0, "Shotcrete / architectural shell"),
        "appearance": _app("#d4d8dd", roughness=0.64, metalness=0.08, finish="architectural_shell"),
        "variants": [
            _sv("HYPAR-16X16X120", "16x16 m Hyperbolic Paraboloid Thin Shell (120mm)", w=16000, h=16000, thk=120, grade="M40 Fiber Shotcrete", yield_mpa=40.0),
            _sv("DOME-DIA20X150", "20 m Dia Ribbed / Spherical Thin Dome (150mm)", w=20000, h=20000, thk=150, grade="M40 Shell Concrete", yield_mpa=40.0),
            _sv(
                "FREEFORM-SHELL-16X16",
                "Freeform Double-Curved Thin Shell (120mm)",
                w=16000, h=16000, thk=120, length=16000,
                freeform_recipe={
                    "operation": "freeform_shell",
                    "shell_grid_m": [
                        [[-8.0 + 4.0 * c, -8.0 + 4.0 * r, round(2.5 - 0.018 * ((-8.0 + 4.0 * c) ** 2 + (-8.0 + 4.0 * r) ** 2), 4)] for c in range(5)]
                        for r in range(5)
                    ],
                    "shell_thickness_mm": 120.0,
                },
                grade="M40 Fiber Shotcrete",
                yield_mpa=40.0,
            ),
            _sv(
                "FREEFORM-REVOLVE-VAULT",
                "Revolved Rotational Pavilion Shell (150mm)",
                w=12000, h=5600, thk=150, length=12000,
                freeform_recipe={
                    "operation": "freeform_revolve",
                    "profile_rz_m": [[5.8, 0.0], [6.0, 0.0], [5.2, 2.5], [3.5, 4.5], [1.2, 5.6], [1.0, 5.6], [3.3, 4.35], [5.0, 2.4]],
                    "angle_deg": 360.0,
                    "axis": "z",
                    "segments": 32,
                },
                grade="M40 Shell Concrete",
                yield_mpa=40.0,
            ),
            _sv(
                "FREEFORM-LOFT-ATRIUM",
                "Lofted Multi-Section Freeform Atrium Shell",
                w=14000, h=12000, thk=200, length=14000,
                freeform_recipe={
                    "operation": "freeform_loft",
                    "profiles_xy_or_xyz_m": [
                        [[7.0, 0.0], [4.95, 4.95], [0.0, 7.0], [-4.95, 4.95], [-7.0, 0.0], [-4.95, -4.95], [0.0, -7.0], [4.95, -4.95]],
                        [[5.5, 1.5], [3.1, 5.1], [-1.5, 5.5], [-5.1, 3.1], [-5.5, -1.5], [-3.1, -5.1], [1.5, -5.5], [5.1, -3.1]],
                        [[4.0, 2.2], [1.4, 4.4], [-2.2, 4.0], [-4.4, 1.4], [-4.0, -2.2], [-1.4, -4.4], [2.2, -4.0], [4.4, -1.4]],
                    ],
                    "heights_m": [0.0, 6.0, 12.0],
                    "ruled": True,
                    "closed": True,
                },
                grade="M40 Architectural Shell",
                yield_mpa=40.0,
            ),
        ],
    },
    {
        "catalog_id": "str_longspan_tensile_roof",
        "name": "Tensile PTFE/ETFE Membrane Roof, Mast & Stay Cable",
        "family": "timber_long_span",
        "profile": "tensile_membrane",
        "discipline": "STR",
        "registry_ids": ["COMP-C04-004"],
        "standards": ["ASCE 55-16", "CEN/TS 19102"],
        "ifc_entity": "IFCROOF",
        "ifc_predefined_type": "FREEFORM",
        "uniformat_code": "B1020",
        "uniclass_code": "Pr_30_59_86",
        "default_layer": "shells",
        "default_category": "tensile_roof",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["mast_head", "turnbuckle_anchor", "catenary_ridge_cable"],
        "material": _mat("ptfe-membrane", "composite", "ASCE 55 Type IV PTFE", 1450.0, "Self-cleaning white PTFE"),
        "appearance": _app("#eef3f8", roughness=0.38, metalness=0.05, finish="ptfe_fabric"),
        "variants": [
            _sv("PTFE-CANOPY-14X14", "14x14 m Anticlastic PTFE Tensile Cone", w=14000, h=14000, thk=1.2, grade="Type IV PTFE Fabric", yield_mpa=140.0),
            _sv("STAY-CABLE-36MM", "36 mm Spiral Strand Stay Cable + Turnbuckle", d=36, length=12000, grade="1770 MPa High-Tensile", yield_mpa=1770.0),
        ],
    },
)


def list_structural_catalog(
    family: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    items = [deepcopy(it) for it in STRUCTURAL_CATALOG_SEED]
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
        "families": list(STRUCTURAL_FAMILIES),
        "count": len(items),
        "items": items,
    }


def export_structural_catalog_json(path: str) -> None:
    payload = {
        "version": "1.0.0",
        "families": list(STRUCTURAL_FAMILIES),
        "items": list(STRUCTURAL_CATALOG_SEED),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)


@lru_cache(maxsize=1)
def _catalog_by_id() -> dict[str, dict[str, Any]]:
    return {it["catalog_id"]: it for it in STRUCTURAL_CATALOG_SEED}


def build_structural_component(
    *,
    catalog_id: str,
    component_id: str,
    variant_id: str | None = None,
    name: str | None = None,
    layer: str | None = None,
    category: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    start_pt_m: tuple[float, float, float] | None = None,
    end_pt_m: tuple[float, float, float] | None = None,
    profile_override: str | None = None,
    section_shape_override: str | None = None,
    dimension_overrides_mm: dict[str, float] | None = None,
    end_release_i: str | None = None,
    end_release_j: str | None = None,
    support_restraint: str | None = None,
    analytical_node_i: int | None = None,
    analytical_node_j: int | None = None,
    load_udl_kn_m: float | None = None,
    shell_grid: list[list[tuple[float, float, float]]] | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    installation_stage: str = "primary_frame_erection",
    code_utilization_ratio: float | None = None,
    freeform_recipe: dict[str, Any] | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry = _catalog_by_id().get(catalog_id)
    if entry is None:
        raise ValueError(f"Unknown structural catalog_id: {catalog_id}")

    variant = next((v for v in entry["variants"] if v["variant_id"] == variant_id), None) if variant_id else entry["variants"][0]
    if variant is None:
        variant = entry["variants"][0]

    ov = dimension_overrides_mm or {}
    profile = profile_override or resolve_effective_profile(entry["profile"], catalog_id, variant["variant_id"])
    section_shape = section_shape_override or profile

    geom_raw: dict[str, Any] = {
        "profile": profile,
        "section_shape": section_shape,
        "width_mm": ov.get("width_mm", variant.get("width_mm")),
        "height_mm": ov.get("height_mm", variant.get("height_mm")),
        "thickness_mm": ov.get("thickness_mm", variant.get("thickness_mm")),
        "diameter_mm": ov.get("diameter_mm", variant.get("diameter_mm")),
        "length_mm": ov.get("length_mm", variant.get("length_mm")),
        "outer_diameter_mm": ov.get("outer_diameter_mm", variant.get("outer_diameter_mm")),
        "wall_thickness_mm": ov.get("wall_thickness_mm", variant.get("wall_thickness_mm")),
        "flange_width_mm": ov.get("flange_width_mm", variant.get("flange_width_mm")),
        "web_thickness_mm": ov.get("web_thickness_mm", variant.get("web_thickness_mm")),
        "flange_thickness_mm": ov.get("flange_thickness_mm", variant.get("flange_thickness_mm")),
        "start_depth_mm": ov.get("start_depth_mm", variant.get("start_depth_mm")),
        "end_depth_mm": ov.get("end_depth_mm", variant.get("end_depth_mm")),
        "leg_width_mm": ov.get("leg_width_mm", variant.get("leg_width_mm")),
        "root_radius_mm": ov.get("root_radius_mm", variant.get("root_radius_mm", 12.0 if profile in ("i_section", "h_section", "c_channel", "l_angle", "t_section") else None)),
        "toe_radius_mm": ov.get("toe_radius_mm", variant.get("toe_radius_mm")),
        "flange_taper_deg": ov.get("flange_taper_deg", variant.get("flange_taper_deg")),
        "lip_mm": ov.get("lip_mm", variant.get("lip_mm")),
        "vent_hole_dia_mm": ov.get("vent_hole_dia_mm", variant.get("vent_hole_dia_mm")),
        "hole_dia_mm": ov.get("hole_dia_mm", variant.get("hole_dia_mm")),
        "hole_rows": ov.get("hole_rows", variant.get("hole_rows")),
        "hole_cols": ov.get("hole_cols", variant.get("hole_cols")),
        "pitch_x_mm": ov.get("pitch_x_mm", variant.get("pitch_x_mm")),
        "pitch_y_mm": ov.get("pitch_y_mm", variant.get("pitch_y_mm")),
        "opening_pitch_mm": ov.get("opening_pitch_mm", variant.get("opening_pitch_mm")),
        "web_hole_dia_mm": ov.get("web_hole_dia_mm", variant.get("web_hole_dia_mm")),
        "stiffener_spacing_mm": ov.get("stiffener_spacing_mm", variant.get("stiffener_spacing_mm")),
        "bolt_count": variant.get("bolt_count"),
        "weld_leg_mm": variant.get("weld_leg_mm"),
        "start_pt_m": start_pt_m,
        "end_pt_m": end_pt_m,
        "end_release_i": end_release_i,
        "end_release_j": end_release_j,
        "support_restraint": support_restraint,
        "analytical_node_i": analytical_node_i,
        "analytical_node_j": analytical_node_j,
        "load_udl_kn_m": load_udl_kn_m,
        "shell_grid": shell_grid,
        "freeform_recipe": ov.get("freeform_recipe") or freeform_recipe or variant.get("freeform_recipe"),
        "dimension_source": "custom" if (ov or freeform_recipe is not None) else "standard_catalog",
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
        "material": {**entry["material"], "grade": variant.get("grade") or "Structural Grade"},
    })
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(tmp.geometry, entry["material"]["density_kg_m3"], 1)
    sec_props = compute_structural_section_properties(tmp.geometry)

    w_m = max(0.05, float((geom_raw["width_mm"] or geom_raw["outer_diameter_mm"] or geom_raw["diameter_mm"] or 300.0) / 1000.0))
    h_m = max(0.05, float((geom_raw["height_mm"] or geom_raw["outer_diameter_mm"] or geom_raw["diameter_mm"] or 400.0) / 1000.0))
    t_m = max(0.02, float((geom_raw["thickness_mm"] or length_m * 1000.0) / 1000.0))
    bbox = [round(w_m, 4), round(h_m, 4), round(t_m, 4)]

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
            "grade": variant.get("grade") or "Structural Grade",
        },
        "placement": {
            "position_m": [round(float(v), 4) for v in position_m],
            "rotation_deg": [round(float(v), 2) for v in rotation_deg],
            "scale": [1.0, 1.0, 1.0],
            "local_axes": {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
            "snap_points": [
                {"id": "node_i", "label": "Start / Base Node", "role": "end_i", "local_m": [0.0, 0.0, -length_m/2], "normal_local": [0.0, 0.0, -1.0], "interface_type": section_shape},
                {"id": "node_j", "label": "End / Top Node", "role": "end_j", "local_m": [0.0, 0.0, length_m/2], "normal_local": [0.0, 0.0, 1.0], "interface_type": section_shape},
            ],
        },
        "connections": {
            "attachment_points": ["node_i", "node_j"],
            "host_component_id": host_component_id,
            "compatible_interfaces": list(entry["compatible_interfaces"]),
            "constraints": (
                [{"constraint_type": "host_face", "target_component_id": host_component_id, "offset_m": [0.0, 0.0, 0.0]}]
                if host_component_id
                else []
            ),
        },
        "engineering": {
            "yield_strength_mpa": variant.get("yield_strength_mpa"),
            "standards": list(entry["standards"]),
            "source_type": "custom" if ov else "standard_catalog",
            "evidence": f"Plan 04 Structural section ({variant['label']}, A={sec_props['A_m2']:.5f} m2)",
            "engineering_status": "analytically_verified" if code_utilization_ratio is not None else "catalog_standard_unverified_project",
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
                "SectionShape": section_shape,
                "AreaM2": sec_props["A_m2"],
                "IyM4": sec_props["Iy_m4"],
                "IzM4": sec_props["Iz_m4"],
                "EndReleaseI": end_release_i or "fixed",
                "EndReleaseJ": end_release_j or "fixed",
                "SupportRestraint": support_restraint or "none",
                **(
                    {"CodeUtilizationRatio": round(code_utilization_ratio, 3)}
                    if code_utilization_ratio is not None
                    else {}
                ),
            },
            "requested_lod": 400,
            "achieved_lod": 400,
            "uniformat_code": entry["uniformat_code"],
            "uniclass_code": entry["uniclass_code"],
        },
        "visualization": {
            "appearance": dict(entry["appearance"]),
            "simplified_proxy": {"kind": "box", "size_m": bbox},
            "xray_layer": {"structural_tier": "primary_structure", "layer_group": "Primary Structural Frame"},
            "detail_zoom_threshold_m": 25.0,
        },
        "construction": {
            "installation_stage": installation_stage,
            "assembly_id": assembly_id,
            "assembly_role": assembly_role,
            "parent_id": host_component_id,
        },
    }

    app_vis = dict(entry["appearance"])
    mat_entry = dict(entry["material"])
    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "name": name or f"{variant['label']}",
            "category": category or entry["default_category"],
            "layer": layer or entry["default_layer"],
            "material_family": mat_entry.get("family", "steel"),
            "material": {
                "name": f"{variant.get('grade') or mat_entry.get('family', 'Structural').title()} {entry.get('family', '').replace('_', ' ').title()}".strip(),
                "family": mat_entry.get("family", "steel"),
                "grade": variant.get("grade") or mat_entry.get("grade") or "Structural Grade",
                "color": str(app_vis.get("color") or "#64748b"),
                "opacity": float(app_vis.get("opacity", 1.0)),
                "roughness": float(app_vis.get("roughness", 0.55)),
                "metalness": float(app_vis.get("metalness", 0.2)),
            },
            "geometry": {"kind": "box", "size": bbox},
            "transform": {
                "position": [round(float(v), 4) for v in position_m],
                "rotation_deg": [round(float(v), 2) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "dimensions": {
                "length_m": length_m,
                "width_m": round(w_m, 4),
                "height_m": round(h_m, 4),
                "thickness_m": round(t_m, 4),
            },
            "metadata": {
                "catalog_id": catalog_id,
                "variant_id": variant["variant_id"],
                "section_shape": section_shape,
                "analytical_node_i": analytical_node_i,
                "analytical_node_j": analytical_node_j,
                **(extras or {}),
            },
            "universal": universal,
        },
        in_place=True,
    )
