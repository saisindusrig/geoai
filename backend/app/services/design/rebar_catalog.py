"""Reinforcement, Prestressing & Concrete Detailing Catalog (Plan 02 §2.1-2.3).

Covers Collection 2 (COMP-C02-001 through COMP-C02-006):
  - Straight, L-bent, U-hairpin, cranked, closed 135-deg stirrup & helical spiral bars
  - Welded wire fabric (WWF) sheets & 2-way slab/footing mesh mats
  - Mechanical couplers, swaged sleeves, starter pull-out boxes & safety caps
  - Cover blocks, PVC wheel spacers, bar chairs & continuous high-chair bolsters
  - 7-wire low-relaxation PT strands, round & flat corrugated HDPE/galvanized ducts,
    anchorage trumpets, bearing plates, wedge plates, grout inlets/vents & bursting spirals
  - PVC waterstops, hydrophilic strips, movement joint dowels w/ sleeves & filler boards
  - Precast lifting pins, threaded sockets, leveling shims & opening sleeve blockouts
"""

from __future__ import annotations

import json
import math
from copy import deepcopy
from functools import lru_cache
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
    resolve_effective_profile,
)

DETAILING_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "reinforcement", "label": "Rebar, Stirrups & Mesh", "discipline": "DET"},
    {"id": "splicing_couplers", "label": "Splicing & Couplers", "discipline": "DET"},
    {"id": "cover_accessories", "label": "Chairs, Spacers & Cover", "discipline": "DET"},
    {"id": "prestressing", "label": "Prestressing & Anchorages", "discipline": "DET"},
    {"id": "joints_waterstops", "label": "Joints, Waterstops & Dowels", "discipline": "DET"},
    {"id": "precast_openings", "label": "Embeds, Precast & Openings", "discipline": "DET"},
)


def _dv(
    variant_id: str,
    label: str,
    *,
    d: float | None = None,
    length: float | None = None,
    thk: float | None = None,
    w: float | None = None,
    h: float | None = None,
    od: float | None = None,
    id_mm: float | None = None,
    pitch_x: float | None = None,
    pitch_y: float | None = None,
    strand_count: int | None = None,
    duct_profile: str | None = None,
    shape_code: str | None = None,
    grade: str = "Fe500D",
    yield_mpa: float | None = 500.0,
    tensile_mpa: float | None = 565.0,
    shear_kn: float | None = None,
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "diameter_mm": d,
        "length_mm": length,
        "thickness_mm": thk,
        "width_mm": w,
        "height_mm": h,
        "outer_diameter_mm": od,
        "inner_diameter_mm": id_mm,
        "pitch_x_mm": pitch_x,
        "pitch_y_mm": pitch_y,
        "strand_count": strand_count,
        "duct_profile": duct_profile,
        "shape_code": shape_code,
        "grade": grade,
        "yield_strength_mpa": yield_mpa,
        "tensile_strength_mpa": tensile_mpa,
        "shear_capacity_kn": shear_kn,
    }


def _dentry(
    catalog_id: str,
    name: str,
    family: str,
    profile: str,
    standards: list[str],
    variants: list[dict[str, Any]],
    *,
    material_id: str = "rebar-fe500d",
    material_family: str = "rebar",
    material_standard: str = "IS 1786",
    density: float = STEEL_DENSITY_KG_M3,
    finish: str = "Ribbed deformed bar",
    color: str = "#C2593F",
    roughness: float = 0.42,
    metalness: float = 0.65,
    ifc_entity: str = "IfcReinforcingBar",
    ifc_predefined_type: str = "MAIN",
    uniformat_code: str = "B1010.20",
    uniclass_code: str = "Pr_20_96_70",
    compatible_interfaces: list[str] | None = None,
    layer: str = "rebar_cages",
    installation_stage: str = "reinforcement_fixing",
    included_in_qty: bool = True,
) -> dict[str, Any]:
    return {
        "catalog_id": catalog_id,
        "name": name,
        "family": family,
        "profile": profile,
        "standards": standards,
        "variants": variants,
        "material": {
            "material_id": material_id,
            "family": material_family,
            "standard": material_standard,
            "density_kg_m3": density,
            "finish": finish,
        },
        "appearance": {
            "color": color,
            "roughness": roughness,
            "metalness": metalness,
            "finish": finish,
        },
        "ifc_entity": ifc_entity,
        "ifc_predefined_type": ifc_predefined_type,
        "uniformat_code": uniformat_code,
        "uniclass_code": uniclass_code,
        "compatible_interfaces": compatible_interfaces or ["concrete_host"],
        "layer": layer,
        "structural_tier": "internal_structural_detail",
        "installation_stage": installation_stage,
        "included_in_qty": included_in_qty,
    }


def _build_detailing_items() -> list[dict[str, Any]]:
    rebar_stds = ["IS 1786", "IS 2502", "BS 8666", "ACI 318"]
    return [
        # 1. Straight, Bent & Stirrup Bars (COMP-C02-001)
        _dentry(
            "det.rebar.longitudinal",
            "Longitudinal Ribbed Rebar",
            "reinforcement",
            "rebar_bar",
            rebar_stds,
            [
                _dv("T10", "T10 (10 mm · Fe500D)", d=10, length=6000, shape_code="00"),
                _dv("T12", "T12 (12 mm · Fe500D)", d=12, length=6000, shape_code="00"),
                _dv("T16", "T16 (16 mm · Fe500D)", d=16, length=9000, shape_code="00"),
                _dv("T20", "T20 (20 mm · Fe500D)", d=20, length=12000, shape_code="00"),
                _dv("T25", "T25 (25 mm · Fe500D)", d=25, length=12000, shape_code="00"),
                _dv("T32", "T32 (32 mm · Fe500D)", d=32, length=12000, shape_code="00"),
                _dv("T40", "T40 (40 mm · Fe500D)", d=40, length=12000, shape_code="00"),
            ],
            compatible_interfaces=["concrete_host", "coupler", "cover_block"],
        ),
        _dentry(
            "det.rebar.bent_l_u",
            "Bent L-Bar / U-Hairpin / Cranked Bar",
            "reinforcement",
            "l_bar",
            rebar_stds,
            [
                _dv("L16-1200x400", "L-Bar T16 (1200×400 mm · Shape 11)", d=16, length=1600, shape_code="11"),
                _dv("L20-1500x500", "L-Bar T20 (1500×500 mm · Shape 11)", d=20, length=2000, shape_code="11"),
                _dv("U12-300x600", "U-Hairpin T12 (300×600 mm · Shape 21)", d=12, length=1500, shape_code="21"),
                _dv("U16-400x800", "U-Hairpin T16 (400×800 mm · Shape 21)", d=16, length=2000, shape_code="21"),
                _dv("CR20-CRANK", "Cranked Shear Bar T20 (Shape 41)", d=20, length=3200, shape_code="41"),
            ],
            color="#D97706",
            compatible_interfaces=["concrete_host", "coupler"],
        ),
        _dentry(
            "det.rebar.u_hairpin",
            "Open U-Link & Slab Edge U-Hairpin",
            "reinforcement",
            "u_bar",
            rebar_stds,
            [
                _dv("U8-220x400", "Open U-Link T8 (220×400 mm · Shape 21)", d=8, w=220, length=400, shape_code="21"),
                _dv("U12-300x600", "U-Hairpin T12 (300×600 mm · Shape 21)", d=12, w=300, length=600, shape_code="21"),
                _dv("U16-350x800", "Slab Edge U-Hairpin T16 (350×800 mm · Shape 21)", d=16, w=350, length=800, shape_code="21"),
                _dv("U20-450x1000", "Heavy Cantilever U-Closure T20 (450×1000 mm · Shape 21)", d=20, w=450, length=1000, shape_code="21"),
            ],
            ifc_predefined_type="EDGE",
            color="#E07A22",
            compatible_interfaces=["concrete_host", "longitudinal_bar"],
        ),
        _dentry(
            "det.rebar.cranked_shear",
            "45° Cranked / Bent-Up Shear Bar",
            "reinforcement",
            "cranked_bar",
            rebar_stds,
            [
                _dv("CR16-2400x350", "Cranked Shear Bar T16 (2400×350 mm · 45°)", d=16, length=2400, h=350, shape_code="41"),
                _dv("CR20-3200x450", "Cranked Shear Bar T20 (3200×450 mm · 45°)", d=20, length=3200, h=450, shape_code="41"),
                _dv("CR25-4000x550", "Cranked Girder Bar T25 (4000×550 mm · 45°)", d=25, length=4000, h=550, shape_code="41"),
            ],
            ifc_predefined_type="SHEAR",
            color="#F59E0B",
            compatible_interfaces=["concrete_host", "coupler"],
        ),
        _dentry(
            "det.rebar.crosstie_seismic",
            "Seismic Crosstie (135° / 135° Single-Leg Link)",
            "reinforcement",
            "u_bar",
            ["IS 13920", "ACI 318", "IS 2502"],
            [
                _dv("CT8-250", "Seismic Crosstie T8 (250 mm · 135° Hooks)", d=8, w=250, length=250, shape_code="21"),
                _dv("CT10-350", "Seismic Crosstie T10 (350 mm · 135° Hooks)", d=10, w=350, length=350, shape_code="21"),
                _dv("CT12-450", "Seismic Crosstie T12 (450 mm · 135° Hooks)", d=12, w=450, length=450, shape_code="21"),
            ],
            ifc_predefined_type="LIGATURE",
            color="#FB923C",
            compatible_interfaces=["concrete_host", "longitudinal_bar"],
        ),
        _dentry(
            "det.rebar.double_stirrup",
            "4-Legged Inner Core & Diamond Seismic Tie",
            "reinforcement",
            "stirrup",
            ["IS 13920", "IS 2502", "ACI 318"],
            [
                _dv("DS10-180x440", "Inner Core Closed Link T10 (180×440 mm · 135°)", d=10, w=180, h=440, shape_code="51"),
                _dv("DIA10-350x350", "Diamond Seismic Link T10 (350×350 mm · 135°)", d=10, w=350, h=350, shape_code="51"),
                _dv("DIA12-450x450", "Diamond Core Hoop T12 (450×450 mm · 135°)", d=12, w=450, h=450, shape_code="51"),
            ],
            ifc_predefined_type="SHEAR",
            color="#C2410C",
            compatible_interfaces=["concrete_host", "longitudinal_bar"],
        ),
        _dentry(
            "det.rebar.dowels_starter",
            "Column & Footing L-Bent Starter Dowel",
            "reinforcement",
            "l_bar",
            rebar_stds,
            [
                _dv("DW16-1200x350", "Footing L-Dowel T16 (1200×350 mm · Shape 11)", d=16, w=350, length=1200, shape_code="11"),
                _dv("DW20-1500x400", "Column Starter L-Dowel T20 (1500×400 mm · Shape 11)", d=20, w=400, length=1500, shape_code="11"),
                _dv("DW25-1800x450", "Pier Starter L-Dowel T25 (1800×450 mm · Shape 11)", d=25, w=450, length=1800, shape_code="11"),
            ],
            ifc_predefined_type="ANCHORING",
            color="#EA580C",
            compatible_interfaces=["concrete_host", "coupler"],
        ),
        _dentry(
            "det.rebar.stirrup_closed",
            "Closed 135° Seismic Stirrup / Tie",
            "reinforcement",
            "stirrup",
            ["IS 13920", "IS 2502", "ACI 318"],
            [
                _dv("T8-230x400", "Stirrup T8 (230×400 mm · 135° Hook)", d=8, w=230, h=400, shape_code="51"),
                _dv("T10-280x500", "Stirrup T10 (280×500 mm · 135° Hook)", d=10, w=280, h=500, shape_code="51"),
                _dv("T12-380x680", "Stirrup T12 (380×680 mm · 135° Hook)", d=12, w=380, h=680, shape_code="51"),
                _dv("T10-DIA-350", "Diamond Tie T10 (350×350 mm)", d=10, w=350, h=350, shape_code="51"),
            ],
            ifc_predefined_type="SHEAR",
            color="#EA580C",
            compatible_interfaces=["concrete_host", "longitudinal_bar"],
        ),
        _dentry(
            "det.rebar.spiral_helical",
            "Circular Helical Spiral / Hoop Cage",
            "reinforcement",
            "spiral",
            ["IS 2502", "IS 13920", "ACI 318"],
            [
                _dv("T10-D500-P100", "Spiral T10 Ø500 @ 100 c/c", d=10, od=500, length=3000, pitch_x=100, shape_code="77"),
                _dv("T12-D700-P100", "Spiral T12 Ø700 @ 100 c/c", d=12, od=700, length=4000, pitch_x=100, shape_code="77"),
                _dv("T16-D1000-P125", "Spiral T16 Ø1000 @ 125 c/c", d=16, od=1000, length=6000, pitch_x=125, shape_code="77"),
            ],
            ifc_predefined_type="SPIRAL",
            color="#DC2626",
        ),
        _dentry(
            "det.rebar.wwf_mesh",
            "Welded Wire Fabric (WWF) / Mesh Sheet",
            "reinforcement",
            "wwf_mesh",
            ["IS 1566", "BS 4483", "ASTM A1064"],
            [
                _dv("A142-6@200", "A142 (Ø6 @ 200×200 · 2.4×4.8 m)", d=6, w=2400, h=4800, pitch_x=200, pitch_y=200, shape_code="99"),
                _dv("A252-8@200", "A252 (Ø8 @ 200×200 · 2.4×4.8 m)", d=8, w=2400, h=4800, pitch_x=200, pitch_y=200, shape_code="99"),
                _dv("A393-10@200", "A393 (Ø10 @ 200×200 · 2.4×4.8 m)", d=10, w=2400, h=4800, pitch_x=200, pitch_y=200, shape_code="99"),
                _dv("B503-8@100x200", "B503 Structural Mesh (Ø8×100 / Ø8×200 · 2.4×4.8 m)", d=8, w=2400, h=4800, pitch_x=100, pitch_y=200, shape_code="99"),
                _dv("B785-10@100x200", "B785 Heavy Shear Mesh (Ø10×100 / Ø10×200 · 2.4×4.8 m)", d=10, w=2400, h=4800, pitch_x=100, pitch_y=200, shape_code="99"),
            ],
            ifc_entity="IfcReinforcingMesh",
            ifc_predefined_type="NOTDEFINED",
            color="#B45309",
        ),
        # 2. Splicing & Continuity (COMP-C02-002)
        _dentry(
            "det.splice.mechanical_coupler",
            "Mechanical Threaded / Swaged Rebar Coupler",
            "splicing_couplers",
            "coupler",
            ["IS 16172", "ACI 318 Type 2", "BS 8110"],
            [
                _dv("CPL-T16", "Parallel Thread Coupler Ø16", d=16, od=25, length=56, grade="C45 Steel", yield_mpa=600, tensile_mpa=750),
                _dv("CPL-T20", "Parallel Thread Coupler Ø20", d=20, od=30, length=64, grade="C45 Steel", yield_mpa=600, tensile_mpa=750),
                _dv("CPL-T25", "Parallel Thread Coupler Ø25", d=25, od=36, length=74, grade="C45 Steel", yield_mpa=600, tensile_mpa=750),
                _dv("CPL-T32", "Grouted / Swaged Sleeve Ø32", d=32, od=56, length=240, grade="Ductile Cast", yield_mpa=580, tensile_mpa=720),
            ],
            material_id="steel-coupler-c45",
            material_family="steel",
            material_standard="IS 16172",
            finish="Machined C45 Steel",
            color="#0284C7",
            roughness=0.28,
            metalness=0.88,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="BRACKET",
            layer="bolts_fasteners",
            included_in_qty=True,
        ),
        # 3. Cover & Positioning Accessories (COMP-C02-003)
        _dentry(
            "det.cover.chair_spacer",
            "Bar Chair, Cover Block & Wheel Spacer",
            "cover_accessories",
            "bar_chair",
            ["BS 7973", "IS 456"],
            [
                _dv("CHAIR-H75", "High-Chair Bolster H=75 mm", d=6, w=120, h=75, thk=6, grade="Galv Wire", yield_mpa=350, tensile_mpa=420),
                _dv("CHAIR-H125", "Continuous Top-Mesh Chair H=125 mm", d=8, w=150, h=125, thk=8, grade="Galv Wire", yield_mpa=350, tensile_mpa=420),
                _dv("BLOCK-50", "Mortar Cover Block 50×50×50 mm", w=50, h=50, thk=50, grade="M50 Mortar", yield_mpa=None, tensile_mpa=None),
                _dv("WHEEL-40", "Circular PVC Wheel Spacer 40 mm Cover", d=20, od=100, thk=15, grade="Heavy PVC", yield_mpa=None, tensile_mpa=None),
            ],
            material_id="accessory-cover",
            material_family="polymer",
            material_standard="BS 7973",
            density=1450.0,
            finish="Industrial PVC / Galvanized Chair",
            color="#64748B",
            roughness=0.65,
            metalness=0.1,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="SHOE",
            included_in_qty=False,
        ),
        # 4. Prestressing Systems (COMP-C02-004)
        _dentry(
            "det.pt.strand_tendon",
            "7-Wire Low-Relaxation Prestressing Tendon",
            "prestressing",
            "pt_tendon",
            ["ASTM A416", "IS 14268", "EN 10138"],
            [
                _dv("4S15.2", "4×Ø15.2 mm 7-Wire Tendon", d=15.2, strand_count=4, length=12000, grade="1860 MPa", yield_mpa=1670, tensile_mpa=1860),
                _dv("7S15.2", "7×Ø15.2 mm 7-Wire Tendon", d=15.2, strand_count=7, length=24000, grade="1860 MPa", yield_mpa=1670, tensile_mpa=1860),
                _dv("12S15.7", "12×Ø15.7 mm 7-Wire Tendon", d=15.7, strand_count=12, length=32000, grade="1860 MPa", yield_mpa=1670, tensile_mpa=1860),
                _dv("19S15.7", "19×Ø15.7 mm 7-Wire Tendon", d=15.7, strand_count=19, length=40000, grade="1860 MPa", yield_mpa=1670, tensile_mpa=1860),
            ],
            material_id="strand-1860mpa",
            material_standard="ASTM A416",
            finish="7-wire helical bright strand",
            color="#EAB308",
            roughness=0.25,
            metalness=0.9,
            ifc_entity="IfcTendon",
            ifc_predefined_type="POST_TENSIONING",
            layer="pt_ducts",
            installation_stage="post_tensioning",
        ),
        _dentry(
            "det.pt.duct",
            "Corrugated HDPE / Galvanized PT Duct",
            "prestressing",
            "pt_duct",
            ["EN 523", "fib Bulletin 75"],
            [
                _dv("FLAT-75x22", "Flat HDPE Slab Duct 75×22 mm (4S)", w=75, h=22, thk=2.0, length=12000, duct_profile="flat", grade="HDPE", yield_mpa=None, tensile_mpa=None),
                _dv("RND-65", "Round HDPE Duct Ø65 mm (7S)", d=65, od=70, thk=2.5, length=24000, duct_profile="round", grade="HDPE", yield_mpa=None, tensile_mpa=None),
                _dv("RND-85", "Round Corrugated Steel Duct Ø85 mm (12S)", d=85, od=90, thk=2.5, length=32000, duct_profile="round", grade="GI Steel", yield_mpa=None, tensile_mpa=None),
                _dv("RND-105", "Round Corrugated Duct Ø105 mm (19S)", d=105, od=110, thk=2.8, length=40000, duct_profile="round", grade="HDPE", yield_mpa=None, tensile_mpa=None),
            ],
            material_id="duct-hdpe",
            material_family="polymer",
            material_standard="fib Bulletin 75",
            density=960.0,
            finish="Corrugated HDPE / GI sheath",
            color="#CA8A04",
            roughness=0.45,
            metalness=0.2,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="NOTDEFINED",
            layer="pt_ducts",
            installation_stage="post_tensioning",
        ),
        _dentry(
            "det.pt.anchorage",
            "PT Live/Dead Anchorage, Trumpet & Grout Vent",
            "prestressing",
            "pt_anchorage",
            ["ETAG 013", "IS 1343", "AASHTO LRFD"],
            [
                _dv("ANC-7S15", "7-Strand Cast Trumpet + Wedge Plate", w=260, h=260, thk=420, grade="GGG50 Ductile Iron", yield_mpa=320, tensile_mpa=500),
                _dv("ANC-12S15", "12-Strand Cast Trumpet + Wedge Plate", w=340, h=340, thk=520, grade="GGG50 Ductile Iron", yield_mpa=320, tensile_mpa=500),
                _dv("ANC-DEAD-12S", "12-Strand Dead-End Onion Bulb Anchor", w=320, h=320, thk=380, grade="1860 MPa / Steel", yield_mpa=355, tensile_mpa=500),
                _dv("GROUT-VENT-25", "Grout Inlet / Air-Bleed Vent Tube Ø25 mm", d=25, od=25, length=450, w=50, h=50, thk=450, grade="HDPE Tube", yield_mpa=None, tensile_mpa=None),
            ],
            material_id="steel-anchor-cast",
            material_family="steel",
            material_standard="ETAG 013",
            finish="Cast ductile iron + steel wedge plate",
            color="#334155",
            roughness=0.35,
            metalness=0.82,
            ifc_entity="IfcTendonAnchor",
            ifc_predefined_type="TENSIONING_END",
            layer="base_plates",
            installation_stage="post_tensioning",
        ),
        # 5. Waterproofing Joints & Dowels (COMP-C02-005)
        _dentry(
            "det.joint.waterstop",
            "PVC Waterstop, Swelling Strip & Joint Filler",
            "joints_waterstops",
            "waterstop",
            ["IS 12200", "ASTM D5385"],
            [
                _dv("PVC-CB-250", "Center-Bulb Expansion Waterstop 250×8 mm", w=250, thk=8, length=3000, grade="Plasticized PVC", yield_mpa=None, tensile_mpa=14),
                _dv("PVC-DB-200", "Dumbbell Construction Waterstop 200×6 mm", w=200, thk=6, length=3000, grade="Plasticized PVC", yield_mpa=None, tensile_mpa=14),
                _dv("HYDRO-20x10", "Hydrophilic Bentonite/Polymer Strip 20×10", w=20, thk=10, length=5000, grade="Hydrophilic Rubber", yield_mpa=None, tensile_mpa=None),
                _dv("FILLER-25x300", "Compressible Bitumen Fiberboard 25×300", w=300, thk=25, length=3000, grade="Bitumen Fiberboard", yield_mpa=None, tensile_mpa=None),
            ],
            material_id="pvc-waterstop",
            material_family="polymer",
            material_standard="IS 12200",
            density=1320.0,
            finish="Extruded ribbed PVC",
            color="#2563EB",
            roughness=0.55,
            metalness=0.0,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="NOTDEFINED",
            layer="expansion_joints",
            installation_stage="joint_sealing",
        ),
        _dentry(
            "det.joint.dowel_sleeve",
            "Smooth Movement Dowel Bar w/ Debonding Sleeve",
            "joints_waterstops",
            "dowel",
            ["IRC 58", "BS EN 13877", "ACI 360"],
            [
                _dv("DWL-25x500", "Plain Dowel Ø25×500 mm + PVC Sleeve", d=25, length=500, grade="Fe250 Mild Steel", yield_mpa=250, tensile_mpa=410, shape_code="00"),
                _dv("DWL-32x500", "Plain Dowel Ø32×500 mm + PVC Sleeve", d=32, length=500, grade="Fe250 Mild Steel", yield_mpa=250, tensile_mpa=410, shape_code="00"),
                _dv("DWL-38x550", "Heavy Slab Dowel Ø38×550 mm + Cap", d=38, length=550, grade="Fe250 Mild Steel", yield_mpa=250, tensile_mpa=410, shape_code="00"),
            ],
            material_id="steel-dowel-fe250",
            material_family="steel",
            material_standard="IRC 58",
            finish="Bright mild steel + debonding PVC sleeve",
            color="#0EA5E9",
            roughness=0.3,
            metalness=0.85,
            ifc_entity="IfcReinforcingBar",
            ifc_predefined_type="ANCHORING",
            layer="expansion_joints",
            installation_stage="joint_sealing",
        ),
        # 6. Precast Embeds & Opening Sleeves (COMP-C02-006 / 2.3)
        _dentry(
            "det.embed.precast_lifting",
            "Precast Lifting Anchor, Socket & Weld Embed",
            "precast_openings",
            "precast_embed",
            ["VDI/BV-BS 6205", "AS 3850"],
            [
                _dv("LIFT-2.5T-170", "Spherical-Head Pin 2.5t (170 mm)", d=16, w=70, h=70, thk=170, grade="S355/40Cr", shear_kn=25),
                _dv("LIFT-5.0T-240", "Spherical-Head Pin 5.0t (240 mm)", d=22, w=95, h=95, thk=240, grade="S355/40Cr", shear_kn=50),
                _dv("SOCK-M20-2.5T", "Threaded Lifting Socket M20 w/ Crossbar", d=28, w=45, h=45, thk=120, grade="Galv Steel", shear_kn=25),
                _dv("EMBED-PL-200", "Weldable Embed Plate 200×200×12 w/ Studs", w=200, h=200, thk=12, grade="S355", shear_kn=65),
            ],
            material_id="steel-precast-embed",
            material_family="steel",
            material_standard="VDI/BV-BS 6205",
            finish="Zinc-plated forged alloy",
            color="#475569",
            roughness=0.32,
            metalness=0.86,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="ANCHORPLATE",
            layer="base_plates",
            installation_stage="precast_erection",
        ),
        _dentry(
            "det.opening.sleeve_blockout",
            "Service Opening / Sleeve Blockout Assembly",
            "precast_openings",
            "sleeve_blockout",
            ["ACI 318", "IS 456"],
            [
                _dv("SLV-R150-300", "Circular Steel Sleeve Ø150×300 mm", d=150, od=156, thk=3.0, length=300, grade="Galv Steel", yield_mpa=250, tensile_mpa=410),
                _dv("SLV-R250-400", "Circular Steel Sleeve Ø250×400 mm", d=250, od=258, thk=4.0, length=400, grade="Galv Steel", yield_mpa=250, tensile_mpa=410),
                _dv("BLK-400x400", "Rectangular MEP Blockout 400×400×300", w=400, h=400, thk=4.0, length=300, grade="Formwork Frame", yield_mpa=250, tensile_mpa=410),
            ],
            material_id="steel-sleeve",
            material_family="steel",
            material_standard="ACI 318",
            finish="Galvanized steel sleeve",
            color="#F43F5E",
            roughness=0.4,
            metalness=0.6,
            ifc_entity="IfcOpeningElement",
            ifc_predefined_type="OPENING",
            layer="drains",
            installation_stage="formwork_embed",
            included_in_qty=False,
        ),
    ]


@lru_cache(maxsize=1)
def build_detailing_catalog() -> list[dict[str, Any]]:
    return _build_detailing_items()


@lru_cache(maxsize=1)
def get_detailing_catalog_map() -> dict[str, dict[str, Any]]:
    return {item["catalog_id"]: item for item in build_detailing_catalog()}


def _find_variant(entry: dict[str, Any], variant_id: str | None) -> dict[str, Any]:
    if variant_id:
        for v in entry["variants"]:
            if v["variant_id"] == variant_id:
                return v
    return entry["variants"][0]


def _detailing_bbox_m(profile: str, geom: dict[str, Any]) -> list[float]:
    pts = geom.get("centerline_m")
    if isinstance(pts, list) and len(pts) >= 2:
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        zs = [float(p[2]) for p in pts]
        d_m = max(0.02, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 20.0) / 1000.0)
        return [
            max(0.02, round((max(xs) - min(xs)) + d_m, 4)),
            max(0.02, round((max(ys) - min(ys)) + d_m, 4)),
            max(0.02, round((max(zs) - min(zs)) + d_m, 4)),
        ]
    if profile == "wwf_mesh":
        return [
            max(0.1, round(float(geom.get("width_mm") or 2400.0) / 1000.0, 4)),
            max(0.1, round(float(geom.get("height_mm") or 4800.0) / 1000.0, 4)),
            max(0.015, round(float(geom.get("diameter_mm") or 8.0) / 500.0, 4)),
        ]
    if profile in ("waterstop", "joint_filler", "pt_anchorage", "precast_embed", "bar_chair"):
        return [
            max(0.02, round(float(geom.get("width_mm") or 200.0) / 1000.0, 4)),
            max(0.02, round(float(geom.get("length_mm") or geom.get("height_mm") or 200.0) / 1000.0, 4)),
            max(0.015, round(float(geom.get("thickness_mm") or 50.0) / 1000.0, 4)),
        ]
    d_m = max(0.02, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 20.0) / 1000.0)
    l_m = max(0.04, float(geom.get("length_mm") or 1000.0) / 1000.0)
    return [d_m, d_m, l_m]


def build_detailing_component(
    catalog_id: str,
    *,
    component_id: str,
    variant_id: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    centerline_m: list[tuple[float, float, float]] | None = None,
    custom_dimensions: dict[str, Any] | None = None,
    custom_material: dict[str, Any] | None = None,
    custom_note: str | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    parent_id: str | None = None,
    bar_mark: str | None = None,
    shape_code: str | None = None,
    cover_m: float | None = None,
    hook_angle_deg: float | None = None,
    hook_length_mm: float | None = None,
    strand_count: int | None = None,
    override_approved: bool = False,
    count: int = 1,
    name_override: str | None = None,
    requested_lod: int = 400,
    layer_override: str | None = None,
    code_profile_id: str | None = None,
    shape_standard: str | None = None,
    schedule_dimensions_mm: dict[str, float] | None = None,
    bend_events: list[dict[str, Any]] | None = None,
    cover_reference_surface: str | None = None,
    bundle_count: int | None = None,
    bundle_group_id: str | None = None,
    zone_tag: str | None = None,
    lap_length_mm: float | None = None,
    development_length_mm: float | None = None,
    splice_type: str | None = None,
    coupler_class: str | None = None,
    assembly_order: int | None = None,
    fabrication_tolerance_mm: float | None = None,
    placement_tolerance_mm: float | None = None,
    design_source_reference: str | None = None,
) -> dict[str, Any]:
    """Build an individually inspectable Plan 02 detailing EditableModelComponent."""
    catalog = get_detailing_catalog_map()
    if catalog_id not in catalog:
        raise KeyError(f"Unknown detailing catalog_id: {catalog_id}")
    entry = deepcopy(catalog[catalog_id])
    variant = deepcopy(_find_variant(entry, variant_id))

    dim_keys = (
        "diameter_mm",
        "length_mm",
        "thickness_mm",
        "width_mm",
        "height_mm",
        "outer_diameter_mm",
        "inner_diameter_mm",
        "pitch_x_mm",
        "pitch_y_mm",
        "strand_count",
        "duct_profile",
        "shape_code",
        "shape_standard",
        "schedule_dimensions_mm",
        "bend_events",
        "spacing_mm",
        "bend_radius_mm",
        "mandrel_factor",
        "hook_angle_deg",
        "hook_length_mm",
        "cover_m",
        "cover_reference_surface",
        "bundle_count",
        "bundle_group_id",
        "zone_tag",
        "lap_length_mm",
        "development_length_mm",
        "splice_type",
        "coupler_class",
        "assembly_order",
        "fabrication_tolerance_mm",
        "placement_tolerance_mm",
        "code_profile_id",
    )
    eff_profile = resolve_effective_profile(entry["profile"], catalog_id, variant["variant_id"])
    geom_dict: dict[str, Any] = {
        "profile": eff_profile,
        "dimension_source": "standard_catalog",
        "modified_from_variant": None,
        "custom_note": None,
        "override_approved": bool(override_approved),
    }
    for k in dim_keys:
        if variant.get(k) is not None:
            geom_dict[k] = variant[k]
    if bar_mark is not None:
        geom_dict["bar_mark"] = bar_mark
    if shape_code is not None:
        geom_dict["shape_code"] = shape_code
    if cover_m is not None:
        geom_dict["cover_m"] = round(float(cover_m), 4)
    if hook_angle_deg is not None:
        geom_dict["hook_angle_deg"] = float(hook_angle_deg)
    if hook_length_mm is not None:
        geom_dict["hook_length_mm"] = float(hook_length_mm)
    if strand_count is not None:
        geom_dict["strand_count"] = int(strand_count)
    for opt_k, opt_v in (
        ("code_profile_id", code_profile_id),
        ("shape_standard", shape_standard),
        ("schedule_dimensions_mm", schedule_dimensions_mm),
        ("bend_events", bend_events),
        ("cover_reference_surface", cover_reference_surface),
        ("bundle_count", bundle_count),
        ("bundle_group_id", bundle_group_id),
        ("zone_tag", zone_tag),
        ("lap_length_mm", lap_length_mm),
        ("development_length_mm", development_length_mm),
        ("splice_type", splice_type),
        ("coupler_class", coupler_class),
        ("assembly_order", assembly_order),
        ("fabrication_tolerance_mm", fabrication_tolerance_mm),
        ("placement_tolerance_mm", placement_tolerance_mm),
    ):
        if opt_v is not None:
            geom_dict[opt_k] = opt_v
    if centerline_m is not None and len(centerline_m) >= 2:
        geom_dict["centerline_m"] = [[round(float(c), 4) for c in pt] for pt in centerline_m]

    import re

    vid_up = str(variant["variant_id"]).upper()
    if eff_profile in ("l_bar", "u_bar", "cranked_bar", "stirrup") and not geom_dict.get("centerline_m"):
        d_mm = float(geom_dict.get("diameter_mm") or 16.0)
        d_m = d_mm / 1000.0
        dims_m = re.search(r"-(\d+)[xX](\d+)", vid_up)
        if eff_profile == "stirrup":
            geom_dict.setdefault("bend_radius_mm", round(d_mm * 1.5, 2))
            geom_dict.setdefault("mandrel_factor", 2.0)
            hw = max(0.08, (float(geom_dict.get("width_mm") or 300.0) - d_mm) / 2000.0)
            hh = max(0.08, (float(geom_dict.get("height_mm") or 400.0) - d_mm) / 2000.0)
            off = max(0.011, d_m * 1.15)
            if "DIA" in vid_up:
                rh = max(0.11, min(hw, hh))
                hk = max(0.068, d_m * 6.5)
                geom_dict["centerline_m"] = [
                    [0.0, round(-rh + hk, 4), round(-off, 4)],
                    [0.0, round(-rh, 4), round(-off, 4)],
                    [round(rh, 4), 0.0, 0.0],
                    [0.0, round(rh, 4), 0.0],
                    [round(-rh, 4), 0.0, 0.0],
                    [0.0, round(-rh, 4), round(off, 4)],
                    [0.0, round(-rh + hk, 4), round(off, 4)],
                ]
            else:
                hk = min(hw * 0.85, hh * 0.85, max(0.065, d_m * 7.5))
                geom_dict["centerline_m"] = [
                    [round(hw - hk, 4), round(hh - hk, 4), round(-off, 4)],
                    [round(hw, 4), round(hh, 4), round(-off, 4)],
                    [round(-hw, 4), round(hh, 4), 0.0],
                    [round(-hw, 4), round(-hh, 4), 0.0],
                    [round(hw, 4), round(-hh, 4), 0.0],
                    [round(hw, 4), round(hh, 4), round(off, 4)],
                    [round(hw - hk, 4), round(hh - hk, 4), round(off, 4)],
                ]
        elif eff_profile == "cranked_bar":
            span_m = max(1.2, (float(dims_m.group(1)) if dims_m else float(geom_dict.get("length_mm") or 3200.0)) / 1000.0)
            rise_m = max(0.24, min(span_m * 0.35, (float(dims_m.group(2)) if dims_m else float(geom_dict.get("height_mm") or 420.0)) / 1000.0))
            geom_dict["centerline_m"] = [
                [round(-span_m * 0.5, 4), 0.0, round(-rise_m * 0.5, 4)],
                [round(-rise_m * 0.5, 4), 0.0, round(-rise_m * 0.5, 4)],
                [round(rise_m * 0.5, 4), 0.0, round(rise_m * 0.5, 4)],
                [round(span_m * 0.5, 4), 0.0, round(rise_m * 0.5, 4)],
            ]
        elif eff_profile == "u_bar":
            if vid_up.startswith("CT") or catalog_id == "det.rebar.crosstie_seismic":
                geom_dict.setdefault("bend_radius_mm", round(d_mm * 1.5, 2))
                geom_dict.setdefault("mandrel_factor", 2.0)
                w_c = max(0.24, float(geom_dict.get("width_mm") or geom_dict.get("length_mm") or 350.0) / 1000.0)
                hk_c = max(0.068, d_m * 6.5)
                geom_dict["centerline_m"] = [
                    [round(-w_c * 0.5 + hk_c, 4), round(-hk_c, 4), 0.0],
                    [round(-w_c * 0.5, 4), 0.0, 0.0],
                    [round(w_c * 0.5, 4), 0.0, 0.0],
                    [round(w_c * 0.5 - hk_c, 4), round(hk_c, 4), 0.0],
                ]
            else:
                base_m = max(0.20, (float(dims_m.group(1)) if dims_m else float(geom_dict.get("width_mm") or 300.0)) / 1000.0)
                leg_m = max(0.32, (float(dims_m.group(2)) if dims_m else float(geom_dict.get("length_mm") or 600.0)) / 1000.0)
                geom_dict["centerline_m"] = [
                    [round(-base_m * 0.5, 4), 0.0, round(leg_m * 0.6, 4)],
                    [round(-base_m * 0.5, 4), 0.0, round(-leg_m * 0.4, 4)],
                    [round(base_m * 0.5, 4), 0.0, round(-leg_m * 0.4, 4)],
                    [round(base_m * 0.5, 4), 0.0, round(leg_m * 0.6, 4)],
                ]
        elif eff_profile == "l_bar":
            a_m = max(0.4, (float(dims_m.group(1)) if dims_m else float(geom_dict.get("length_mm") or 1200.0)) / 1000.0)
            b_m = max(0.25, (float(dims_m.group(2)) if dims_m else float(geom_dict.get("width_mm") or 400.0)) / 1000.0)
            geom_dict["centerline_m"] = [
                [round(-a_m * 0.5, 4), 0.0, round(-b_m * 0.4, 4)],
                [round(a_m * 0.5, 4), 0.0, round(-b_m * 0.4, 4)],
                [round(a_m * 0.5, 4), 0.0, round(b_m * 0.6, 4)],
            ]

    is_rebar_profile = eff_profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel")
    if is_rebar_profile and code_profile_id:
        from app.domain.rebar_standards import resolve_code_profile
        from app.services.design.rebar_bend_geometry import analyze_bar_bends

        cp = resolve_code_profile(code_profile_id)
        geom_dict.setdefault("shape_standard", cp.scheduling_standard)
        geom_dict.setdefault("cover_reference_surface", cp.cover_reference_surface)
        geom_dict.setdefault("fabrication_tolerance_mm", cp.tolerances.cut_length_tol_mm)
        geom_dict.setdefault("placement_tolerance_mm", cp.tolerances.placement_bar_pos_mm)
        if geom_dict.get("assembly_order") is None:
            geom_dict["assembly_order"] = 2 if eff_profile == "stirrup" else 1
        if isinstance(geom_dict.get("centerline_m"), list) and len(geom_dict["centerline_m"]) >= 2:
            bend_res = analyze_bar_bends(
                geom_dict["centerline_m"],
                float(geom_dict.get("diameter_mm") or 16.0),
                profile=cp,
                is_stirrup_or_tie=(
                    eff_profile == "stirrup"
                    or assembly_role in ("crosstie", "shear_stirrup", "column_tie", "joint_hoop", "boundary_tie")
                ),
                shape_code=str(geom_dict.get("shape_code") or "00"),
                cover_mm=float(geom_dict.get("cover_m") or 0.04) * 1000.0,
            )
            if geom_dict.get("bend_events") is None and bend_res.bend_events:
                geom_dict["bend_events"] = [ev.model_dump(mode="json") for ev in bend_res.bend_events]
            if geom_dict.get("schedule_dimensions_mm") is None:
                geom_dict["schedule_dimensions_mm"] = bend_res.schedule_dimensions_mm
            if geom_dict.get("bend_radius_mm") is None and bend_res.centerline_bend_radius_mm > 0:
                geom_dict["bend_radius_mm"] = bend_res.centerline_bend_radius_mm
            if geom_dict.get("mandrel_factor") is None and bend_res.bend_events:
                dm0 = float(bend_res.bend_events[0].mandrel_diameter_mm or 0.0)
                d_mm = float(geom_dict.get("diameter_mm") or 16.0)
                if dm0 > 0 and d_mm > 0:
                    geom_dict["mandrel_factor"] = round(dm0 / d_mm, 2)

    is_custom = False
    if custom_dimensions:
        for k, val in custom_dimensions.items():
            if val is not None and k in dim_keys and variant.get(k) != val:
                geom_dict[k] = val
                is_custom = True
        if is_custom:
            geom_dict["dimension_source"] = "custom"
            geom_dict["modified_from_variant"] = variant["variant_id"]
            geom_dict["custom_note"] = custom_note or "Engineer-modified detailing parameter"

    mat_dict = deepcopy(entry["material"])
    mat_dict["grade"] = variant.get("grade") or mat_dict.get("material_id") or "Fe500D"
    if custom_material:
        for k in ("material_id", "family", "grade", "standard", "density_kg_m3", "finish"):
            if custom_material.get(k) is not None:
                mat_dict[k] = custom_material[k]

    bbox = _detailing_bbox_m(entry["profile"], geom_dict)
    snaps = [
        {"id": "origin", "label": "Component Origin", "role": "attachment", "local_m": [0.0, 0.0, 0.0], "normal_local": [0.0, 0.0, 1.0], "interface_type": entry["profile"]},
    ]
    if isinstance(geom_dict.get("centerline_m"), list) and len(geom_dict["centerline_m"]) >= 2:
        pts = geom_dict["centerline_m"]
        snaps.append({"id": "bar-start", "label": "Bar Start", "role": "axis_end", "local_m": pts[0], "normal_local": [1.0, 0.0, 0.0], "interface_type": "coupler"})
        snaps.append({"id": "bar-end", "label": "Bar End", "role": "axis_end", "local_m": pts[-1], "normal_local": [1.0, 0.0, 0.0], "interface_type": "coupler"})

    layer = layer_override or entry["layer"]
    included = bool(entry.get("included_in_qty", True))
    univ = UniversalComponentProperties.model_validate(
        {
            "identity": {
                "component_id": component_id,
                "catalog_id": catalog_id,
                "family": entry["family"],
                "variant": variant["variant_id"],
                "revision": 1,
            },
            "geometry": geom_dict,
            "material": mat_dict,
            "placement": {
                "position_m": [round(float(v), 5) for v in position_m],
                "rotation_deg": [round(float(v), 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
                "snap_points": snaps,
            },
            "connections": {
                "attachment_points": [s["id"] for s in snaps],
                "host_component_id": host_component_id,
                "compatible_interfaces": entry["compatible_interfaces"],
                "constraints": (
                    [{"constraint_type": "host_face", "target_component_id": host_component_id, "offset_m": [0.0, 0.0, 0.0]}]
                    if host_component_id
                    else []
                ),
            },
            "engineering": {
                "yield_strength_mpa": variant.get("yield_strength_mpa"),
                "tensile_strength_mpa": variant.get("tensile_strength_mpa"),
                "shear_capacity_kn": variant.get("shear_capacity_kn"),
                "standards": entry["standards"],
                "source_type": "custom" if is_custom else "standard_catalog",
                "evidence": (
                    f"Custom detailing override from {variant['variant_id']}"
                    if is_custom
                    else f"Standard detailing spec ({', '.join(entry['standards'])})"
                ),
                "engineering_status": "override_approved" if override_approved else ("custom_dimension_unverified" if is_custom else "catalog_standard_unverified_project"),
                "override_approved": bool(override_approved),
            },
            "quantities": {
                "count": count,
                "length_m": 0.0,
                "area_m2": 0.0,
                "volume_m3": 0.0,
                "mass_kg": 0.0,
                "unit": "nos",
                "included": included,
            },
            "bim": {
                "ifc_entity": entry["ifc_entity"],
                "ifc_predefined_type": entry["ifc_predefined_type"],
                "properties": {
                    "Standard": ", ".join(entry["standards"]),
                    "Variant": variant["variant_id"],
                    "Grade": mat_dict["grade"],
                    "BarMark": bar_mark or "",
                    "ShapeCode": geom_dict.get("shape_code") or "",
                },
                "requested_lod": requested_lod,
                "achieved_lod": 400,
                "uniformat_code": entry["uniformat_code"],
                "uniclass_code": entry["uniclass_code"],
            },
            "visualization": {
                "appearance": entry["appearance"],
                "simplified_proxy": {"kind": "box", "size_m": bbox},
                "xray_layer": {
                    "structural_tier": entry["structural_tier"],
                    "layer_group": "Internal Structural Detail",
                },
                "detail_zoom_threshold_m": 25.0,
            },
            "construction": {
                "installation_stage": entry["installation_stage"],
                "assembly_id": assembly_id,
                "assembly_role": assembly_role,
                "parent_id": parent_id,
            },
        }
    )

    length_m, area_m2, volume_m3, mass_kg = compute_hardware_volume_and_mass(
        univ.geometry,
        univ.material.density_kg_m3,
        count=count,
    )
    univ.quantities.length_m = length_m
    univ.quantities.area_m2 = area_m2
    univ.quantities.volume_m3 = volume_m3
    univ.quantities.mass_kg = mass_kg

    comp_name = name_override or f"{entry['name']} ({variant['variant_id']})"
    meta: dict[str, Any] = {
        "source": "universal_detailing_catalog",
        "catalog_id": catalog_id,
        "variant_id": variant["variant_id"],
        "hardware_profile": entry["profile"],
        "bar_dia_mm": geom_dict.get("diameter_mm"),
        "bar_mark": bar_mark,
        "shape_code": geom_dict.get("shape_code"),
        "cover_m": geom_dict.get("cover_m"),
        "override_approved": bool(override_approved),
        "assembly_id": assembly_id,
        "assembly_role": assembly_role,
    }
    if design_source_reference:
        meta["design_source_reference"] = design_source_reference
    if code_profile_id:
        meta["code_profile_id"] = code_profile_id
    if mat_dict["family"] == "rebar":
        meta["fastener_spec"] = f"{mat_dict['grade']} Ø{geom_dict.get('diameter_mm') or 16}mm"
    if isinstance(geom_dict.get("centerline_m"), list) and len(geom_dict["centerline_m"]) >= 2:
        pts = geom_dict["centerline_m"]
        rx_r, ry_r, rz_r = (math.radians(float(a)) for a in rotation_deg)
        cx_r, sx_r = math.cos(rx_r), math.sin(rx_r)
        cy_r, sy_r = math.cos(ry_r), math.sin(ry_r)
        cz_r, sz_r = math.cos(rz_r), math.sin(rz_r)

        def _world_pt(pt: list[float] | tuple[float, float, float]) -> list[float]:
            lx, ly, lz = float(pt[0]), float(pt[1]), float(pt[2])
            y1, z1 = ly * cx_r - lz * sx_r, ly * sx_r + lz * cx_r
            x2, z2 = lx * cy_r + z1 * sy_r, -lx * sy_r + z1 * cy_r
            x3, y3 = x2 * cz_r - y1 * sz_r, x2 * sz_r + y1 * cz_r
            return [round(position_m[0] + x3, 4), round(position_m[1] + y3, 4), round(position_m[2] + z2, 4)]

        wpts = [_world_pt(pt) for pt in pts]
        meta["batched_segments"] = [
            {
                "kind": "cylinder",
                "start": wpts[i],
                "end": wpts[i + 1],
                "radius_m": max(0.003, float(geom_dict.get("outer_diameter_mm") or geom_dict.get("diameter_mm") or 16.0) / 2000.0),
            }
            for i in range(len(wpts) - 1)
        ]

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "parent_id": parent_id,
            "name": comp_name,
            "category": layer,
            "structural_tier": entry["structural_tier"],
            "layer_group": "Internal Structural Detail",
            "material_family": mat_dict["family"],
            "visible": True,
            "locked": False,
            "geometry": {"kind": "box", "size": bbox},
            "transform": {
                "position": [round(float(v), 5) for v in position_m],
                "rotation_deg": [round(float(v), 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {
                "name": f"{mat_dict['grade']} ({mat_dict['finish']})",
                "color": entry["appearance"]["color"],
                "roughness": entry["appearance"]["roughness"],
                "metalness": entry["appearance"]["metalness"],
            },
            "quantity": {"included": included},
            "metadata": meta,
            "universal": univ.model_dump(mode="json"),
        },
        in_place=True,
    )


def export_detailing_catalog_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "families": list(DETAILING_FAMILIES),
        "items": build_detailing_catalog(),
    }


if __name__ == "__main__":
    from pathlib import Path

    out_path = Path(__file__).resolve().parents[2] / "core" / "detailing_catalog.json"
    payload = export_detailing_catalog_payload()
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"wrote": str(out_path), "families": len(DETAILING_FAMILIES), "items": len(payload["items"])}))
