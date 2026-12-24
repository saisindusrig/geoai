"""Architecture, Envelope & Building Systems Universal Catalog (Plan 05 §5.1-5.3).

Covers all 7 groups of Collection 5 (COMP-C05-001 through COMP-C05-007):
  1. Layered Masonry & Partition Walls (`arch_walls_partitions`)
  2. Facades, Curtain Walls, Cladding & Louvers (`arch_facades_cladding`)
  3. Doors, Windows & Architectural Hardware (`arch_doors_windows`)
  4. Roofing, Waterproofing, Floors, Ceilings, Railings & ADA Ramps (`arch_finishes_roofing`)
  5. Built-In Fit-Out, Accessibility, Maintenance & Vertical Transport (`arch_vertical_fitout`)
"""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from typing import Any

from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
    resolve_effective_profile,
)

ARCH_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "arch_walls_partitions", "label": "Walls & Multi-Layer Partitions", "discipline": "ARCH"},
    {"id": "arch_facades_cladding", "label": "Curtain Walls, Cladding & Louvers", "discipline": "ARCH"},
    {"id": "arch_doors_windows", "label": "Doors, Windows & Hardware", "discipline": "ARCH"},
    {"id": "arch_finishes_roofing", "label": "Roofing, Floors, Ceilings & Railings", "discipline": "ARCH"},
    {"id": "arch_vertical_fitout", "label": "Elevators, Fit-Out, ADA & BMU", "discipline": "ARCH"},
)


def _av(
    variant_id: str,
    label: str,
    *,
    w: float | None = None,
    h: float | None = None,
    thk: float | None = None,
    length: float | None = None,
    op_w: float | None = None,
    op_h: float | None = None,
    sill_m: float | None = None,
    mullion_m: float | None = None,
    transom_m: float | None = None,
    pit_m: float | None = None,
    headroom_m: float | None = None,
    clearance_m: tuple[float, float, float] | None = None,
    pitch_deg: float | None = None,
    layers: list[dict[str, Any]] | None = None,
    freeform_recipe: dict[str, Any] | None = None,
    grade: str = "Architectural Spec",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "variant_id": variant_id,
        "label": label,
        "width_mm": w,
        "height_mm": h,
        "thickness_mm": thk,
        "length_mm": length,
        "opening_width_m": op_w,
        "opening_height_m": op_h,
        "sill_height_m": sill_m,
        "mullion_spacing_m": mullion_m,
        "transom_spacing_m": transom_m,
        "pit_depth_m": pit_m,
        "headroom_m": headroom_m,
        "clearance_envelope_m": list(clearance_m) if clearance_m else None,
        "roof_pitch_deg": pitch_deg,
        "wall_layers": layers,
        "grade": grade,
    }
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


def _app(color: str, roughness: float = 0.72, metalness: float = 0.05, finish: str = "architectural") -> dict[str, Any]:
    return {"color": color, "roughness": roughness, "metalness": metalness, "finish": finish}


ARCH_CATALOG_SEED: tuple[dict[str, Any], ...] = (
    # --- 1. LAYERED MASONRY & PARTITIONS ---
    {
        "catalog_id": "arch_masonry_cavity_wall",
        "name": "Multi-Layer Exterior Masonry / Cavity Wall (AAC/Brick + Render)",
        "family": "arch_walls_partitions",
        "profile": "masonry_wall",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-001"],
        "standards": ["IS 2185", "ASTM C90", "EN 771-4"],
        "ifc_entity": "IFCWALLSTANDARDCASE",
        "ifc_predefined_type": "SOLIDWALL",
        "uniformat_code": "B2010",
        "uniclass_code": "Pr_20_93_52",
        "default_layer": "wall",
        "default_category": "wall",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["door_frame", "window_frame", "slab_soffit", "skirting"],
        "material": _mat("aac-masonry-200", "masonry", "IS 2185 Part 3", 650.0, "Exterior sand-cement + interior gypsum plaster"),
        "appearance": _app("#d7cfc4", roughness=0.86, metalness=0.02, finish="plastered_masonry"),
        "variants": [
            _av(
                "EXT-AAC-230-CAVITY",
                "230 mm Multi-Layer Exterior AAC Cavity Wall (15mm ext + 200mm AAC + 15mm int)",
                w=6000, h=3450, thk=230, length=6000,
                layers=[
                    {"name": "Exterior Acrylic Render", "thickness_mm": 15, "material": "cement_render"},
                    {"name": "AAC Autoclaved Block + Bed Mortar", "thickness_mm": 200, "material": "aac_block"},
                    {"name": "Interior Gypsum Skim Plaster", "thickness_mm": 15, "material": "gypsum_plaster"},
                ],
                grade="AAC 4 MPa + Polymer Render",
            ),
            _av(
                "EXT-BRICK-250",
                "250 mm Clay Brick Wall + 15mm Exterior/Interior Render",
                w=6000, h=3450, thk=250, length=6000,
                layers=[
                    {"name": "Weatherproof Sand-Cement Render", "thickness_mm": 20, "material": "cement_render"},
                    {"name": "Burnt Clay Brickwork (1:6 Mortar)", "thickness_mm": 215, "material": "clay_brick"},
                    {"name": "Interior Cement Plaster", "thickness_mm": 15, "material": "cement_plaster"},
                ],
                grade="Class 10 Clay Brick",
            ),
        ],
    },
    {
        "catalog_id": "arch_drywall_partition",
        "name": "Acoustic Steel-Stud Drywall & Mineral-Wool Partition",
        "family": "arch_walls_partitions",
        "profile": "drywall_partition",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-001"],
        "standards": ["ASTM C754", "EN 520"],
        "ifc_entity": "IFCWALLSTANDARDCASE",
        "ifc_predefined_type": "PARTITIONING",
        "uniformat_code": "C1010",
        "uniclass_code": "Ss_25_10_32",
        "default_layer": "wall",
        "default_category": "partition",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["door_frame", "ceiling_track", "floor_track"],
        "material": _mat("gypsum-cstud-125", "composite", "EN 520 Type F / ASTM C1396", 820.0, "Latex paint on double gypsum board"),
        "appearance": _app("#eceef0", roughness=0.80, metalness=0.02, finish="painted_gypsum"),
        "variants": [
            _av(
                "DW-STC50-125",
                "125 mm Double-Board Acoustic Drywall (75mm C-Stud + Mineral Wool)",
                w=5000, h=3450, thk=125, length=5000,
                layers=[
                    {"name": "Double 12.5mm Fire-Rated Gypsum Board", "thickness_mm": 25, "material": "gypsum_board"},
                    {"name": "75mm GI C-Stud + 50mm Mineral Wool", "thickness_mm": 75, "material": "steel_stud_wool"},
                    {"name": "Double 12.5mm Fire-Rated Gypsum Board", "thickness_mm": 25, "material": "gypsum_board"},
                ],
                grade="STC 50 Fire-Rated Drywall",
            ),
            _av(
                "INT-AAC-115",
                "115 mm Internal Single-Brick / AAC Block Partition",
                w=5000, h=3450, thk=115, length=5000,
                layers=[
                    {"name": "Interior Gypsum Plaster", "thickness_mm": 12.5, "material": "gypsum_plaster"},
                    {"name": "100mm AAC Partition Block", "thickness_mm": 90, "material": "aac_block"},
                    {"name": "Interior Gypsum Plaster", "thickness_mm": 12.5, "material": "gypsum_plaster"},
                ],
                grade="AAC 100mm Partition",
            ),
        ],
    },
    # --- 2. FACADES, CURTAIN WALLS & CLADDING ---
    {
        "catalog_id": "arch_curtain_wall",
        "name": "Unitized / Stick Aluminum Curtain Wall (DGU Glazing & Mullions)",
        "family": "arch_facades_cladding",
        "profile": "curtain_wall",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-002"],
        "standards": ["EN 13830", "ASTM E330", "CWCT"],
        "ifc_entity": "IFCCURTAINWALL",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "B2020",
        "uniclass_code": "Ss_25_10_20",
        "default_layer": "glazing",
        "default_category": "glazing",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["slab_edge_anchor", "halfen_channel", "louver_bracket"],
        "material": _mat("dgu-low-e-6063", "glazing", "EN 1279 Low-E DGU + 6063-T6 Mullion", 2500.0, "Anodized dark-bronze & blue-green DGU"),
        "appearance": _app("#4b83a6", roughness=0.14, metalness=0.35, finish="double_glazed_curtain_wall"),
        "variants": [
            _av("CW-UNIT-1.5X3.6", "Unitized DGU Curtain Wall Bay (1.5m Mullion Grid)", w=6000, h=3600, thk=160, length=6000, mullion_m=1.5, transom_m=1.2, grade="6063-T6 + 24mm Low-E DGU"),
            _av("CW-SPIDER-POINT", "Structural Point-Fixed Spider Glass Facade", w=4500, h=4200, thk=180, length=4500, mullion_m=1.5, transom_m=1.4, grade="SS316 Spider + 19mm Laminated"),
            _av(
                "CW-FREEFORM-SHELL",
                "Freeform Curved Glazed Diagrid Shell Facade",
                w=8000, h=4800, thk=160, length=8000, mullion_m=1.6, transom_m=1.2,
                freeform_recipe={
                    "operation": "freeform_shell",
                    "shell_grid_m": [
                        [[-4.0 + (8.0 * c / 3.0), round(0.8 * (1.0 - ((-4.0 + (8.0 * c / 3.0)) / 4.0) ** 2), 4), round(1.6 * r, 4)] for c in range(4)]
                        for r in range(4)
                    ],
                    "shell_thickness_mm": 160.0,
                },
                grade="6063-T6 + Curved Low-E DGU",
            ),
            _av(
                "CW-FREEFORM-LOFT",
                "Lofted Twisted Glazed Facade Massing",
                w=10000, h=12000, thk=180, length=10000, mullion_m=1.5, transom_m=1.5,
                freeform_recipe={
                    "operation": "freeform_loft",
                    "profiles_xy_or_xyz_m": [
                        [[-5.0, -4.0], [5.0, -4.0], [5.0, 4.0], [-5.0, 4.0]],
                        [[-4.2, -4.8], [4.8, -3.2], [4.2, 4.8], [-4.8, 3.2]],
                        [[-3.0, -5.0], [5.0, -2.0], [3.0, 5.0], [-5.0, 2.0]],
                    ],
                    "heights_m": [0.0, 6.0, 12.0],
                    "ruled": True,
                    "closed": True,
                },
                grade="6063-T6 + Twisted DGU Facade",
            ),
        ],
    },
    {
        "catalog_id": "arch_cladding_louvers",
        "name": "Ventilated Dry-Stone / ACP Cladding & Aluminum Sunshade Louvers",
        "family": "arch_facades_cladding",
        "profile": "cladding_panel",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-002"],
        "standards": ["ASTM E84", "EN 13501-1 A2"],
        "ifc_entity": "IFCPLATE",
        "ifc_predefined_type": "CLADDING",
        "uniformat_code": "B2010",
        "uniclass_code": "Pr_25_71_14",
        "default_layer": "cladding",
        "default_category": "cladding",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["halfen_channel", "ss_z_bracket"],
        "material": _mat("acp-fr-a2", "envelope", "EN 13501-1 Class A2 FR", 1650.0, "PVDF charcoal metallic / brushed granite"),
        "appearance": _app("#5d6673", roughness=0.36, metalness=0.65, finish="pvdf_cladding"),
        "variants": [
            _av("CLAD-ACP-A2", "4mm FR-A2 ACP Panel w/ GI Sub-Frame (6x3.6m)", w=6000, h=3600, thk=50, length=6000, grade="FR-A2 PVDF ACP"),
            _av("CLAD-GRANITE-30", "30mm Ventilated Dry Granite Cladding + SS Z-Brackets", w=4000, h=3600, thk=65, length=4000, grade="Flamed Grey Granite + SS304"),
            _av("LOUVER-BRISE-SOLEIL", "Extruded Aluminum Aerofoil Sunshade Louver Screen", w=3000, h=1200, thk=150, length=3000, grade="6063-T5 Anodized"),
            _av(
                "CLAD-FREEFORM-SWEEP",
                "Swept Parametric Brise-Soleil Ribbon Fin",
                w=350, h=120, thk=120, length=8000,
                freeform_recipe={
                    "operation": "freeform_sweep",
                    "section_xy_m": [[-0.175, -0.06], [0.175, -0.06], [0.175, 0.06], [-0.175, 0.06]],
                    "spine_points_m": [[-4.0, 0.0, 0.0], [-1.5, 0.8, 0.4], [1.5, 0.8, 0.4], [4.0, 0.0, 0.0]],
                    "twist_deg": 15.0,
                },
                grade="6063-T5 Swept Louver",
            ),
            _av(
                "CLAD-FREEFORM-REVOLVE",
                "Revolved Rotunda Cladding Drum",
                w=8400, h=4200, thk=120, length=8400,
                freeform_recipe={
                    "operation": "freeform_revolve",
                    "profile_rz_m": [[3.88, 0.0], [4.0, 0.0], [4.2, 2.1], [3.9, 4.2], [3.78, 4.2], [4.08, 2.1]],
                    "angle_deg": 360.0,
                    "axis": "z",
                    "segments": 32,
                },
                grade="FR-A2 Curved Cladding",
            ),
            _av(
                "CLAD-FREEFORM-BOOLEAN",
                "Sculpted Perforated Cladding Massing",
                w=6000, h=3600, thk=200, length=6000,
                freeform_recipe={
                    "operation": "freeform_boolean",
                    "boolean_op": "difference",
                    "shape_a": {"kind": "box", "center_m": [0.0, 0.0, 0.0], "size_m": [6.0, 0.2, 3.6]},
                    "shape_b": {"kind": "box", "center_m": [0.0, 0.0, 0.0], "size_m": [2.2, 0.6, 1.8]},
                },
                grade="FR-A2 Perforated Cladding",
            ),
        ],
    },
    # --- 3. DOORS, WINDOWS & HARDWARE ---
    {
        "catalog_id": "arch_door_assembly",
        "name": "Framed Flush / Fire-Rated Door w/ Architectural Hardware",
        "family": "arch_doors_windows",
        "profile": "door_assembly",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-003"],
        "standards": ["IS 3614", "EN 1634-1", "EN 1154"],
        "ifc_entity": "IFCDOOR",
        "ifc_predefined_type": "DOOR",
        "uniformat_code": "C1020",
        "uniclass_code": "Pr_30_59_24",
        "default_layer": "door",
        "default_category": "door",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["masonry_opening", "drywall_opening", "door_closer"],
        "material": _mat("timber-door-teak", "timber", "IS 2202 / BS EN 1634", 720.0, "Veneered hardwood / powder-coated steel"),
        "appearance": _app("#8c5832", roughness=0.58, metalness=0.08, finish="teak_veneer_door"),
        "variants": [
            _av("DOOR-RES-1000X2100", "1000x2100 mm Entrance Flush Door + Frame & Mortise Lock", w=1000, h=2100, thk=125, length=1000, op_w=1.0, op_h=2.1, sill_m=0.0, grade="Solid Core + SS304 Hardware"),
            _av("DOOR-INT-900X2100", "900x2100 mm Internal Bedroom/Washroom Door", w=900, h=2100, thk=110, length=900, op_w=0.9, op_h=2.1, sill_m=0.0, grade="Timber Frame + Concealed Hinges"),
            _av("DOOR-FD120-PANIC", "1200x2200 mm 2-Hr Fire-Rated Steel Exit Door + Panic Bar", w=1200, h=2200, thk=140, length=1200, op_w=1.2, op_h=2.2, sill_m=0.0, grade="GI Fire-Rated FD120"),
        ],
    },
    {
        "catalog_id": "arch_window_assembly",
        "name": "Sliding / Casement Aluminum-uPVC Window w/ DGU Glass",
        "family": "arch_doors_windows",
        "profile": "window_assembly",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-003"],
        "standards": ["EN 14351-1", "ASTM E283"],
        "ifc_entity": "IFCWINDOW",
        "ifc_predefined_type": "WINDOW",
        "uniformat_code": "B2020",
        "uniclass_code": "Pr_30_59_98",
        "default_layer": "window",
        "default_category": "window",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["masonry_opening", "sill_flashing"],
        "material": _mat("al-upvc-window", "glazing", "EN 14351-1 Thermal Break", 2400.0, "Powder-coated aluminum frame + clear DGU"),
        "appearance": _app("#72b3d4", roughness=0.16, metalness=0.25, finish="clear_dgu_window"),
        "variants": [
            _av("WIN-SLIDE-1800X1400", "1800x1400 mm 3-Track Sliding Window (900mm Sill)", w=1800, h=1400, thk=105, length=1800, op_w=1.8, op_h=1.4, sill_m=0.9, grade="Thermal-Break Al + 20mm DGU"),
            _av("WIN-CASE-1200X1500", "1200x1500 mm Tilt-Turn Casement Window (900mm Sill)", w=1200, h=1500, thk=90, length=1200, op_w=1.2, op_h=1.5, sill_m=0.9, grade="uPVC Steel-Reinforced DGU"),
            _av("WIN-VENT-600X600", "600x600 mm Washroom Top-Hung Louver Ventilator", w=600, h=600, thk=90, length=600, op_w=0.6, op_h=0.6, sill_m=1.5, grade="Frosted Toughened Glass"),
        ],
    },
    # --- 4. ROOFING, FLOORS, CEILINGS & RAILINGS ---
    {
        "catalog_id": "arch_roofing_waterproof",
        "name": "Insulated Standing-Seam Roof / Terrace Waterproofing & Gutter",
        "family": "arch_finishes_roofing",
        "profile": "roof_assembly",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-004"],
        "standards": ["ASTM E1592", "IS 3067", "EN 1396"],
        "ifc_entity": "IFCROOF",
        "ifc_predefined_type": "FLAT_ROOF",
        "uniformat_code": "B3010",
        "uniclass_code": "Ss_30_10_70",
        "default_layer": "roofing",
        "default_category": "roofing",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["parapet_flashing", "eave_gutter", "terrace_slab"],
        "material": _mat("terrace-wp-xps", "envelope", "IS 3067 + ASTM C578 XPS", 1850.0, "SBS membrane + 75mm XPS + UV screed"),
        "appearance": _app("#9aa6b2", roughness=0.62, metalness=0.18, finish="cool_roof_screed"),
        "variants": [
            _av("ROOF-TERRACE-WP", "Terrace SBS Waterproofing + 75mm XPS + Protection Screed", w=6000, h=6000, thk=135, length=6000, pitch_deg=1.5, grade="SBS + XPS + M20 Screed"),
            _av("ROOF-SEAM-PPGL", "Standing-Seam PPGL 0.6mm Insulated Roof Panel (10°)", w=6000, h=6000, thk=80, length=6000, pitch_deg=10.0, grade="AZ150 PPGL + PIR Core"),
            _av("STANDING-SEAM-ROOF", "0.6mm AZ150 PPGL Standing-Seam Roof Panel + 75mm Rockwool", w=6000, h=6000, thk=80, length=6000, pitch_deg=10.0, grade="AZ150 PPGL + Rockwool"),
            _av("BOX-GUTTER-SS", "2.0mm SS304 Eave Box Gutter (450x300x6000 mm)", w=450, h=6000, thk=250, length=6000, pitch_deg=0.0, grade="SS304 2mm Folded Gutter"),
        ],
    },
    {
        "catalog_id": "arch_floor_ceiling_finish",
        "name": "Vitrified Tile / Raised Floor & Suspended Acoustic T-Grid Ceiling",
        "family": "arch_finishes_roofing",
        "profile": "floor_finish",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-004"],
        "standards": ["IS 15622", "EN 13964", "CISCA"],
        "ifc_entity": "IFCCOVERING",
        "ifc_predefined_type": "FLOORING",
        "uniformat_code": "C3020",
        "uniclass_code": "Ss_30_20_30",
        "default_layer": "finishes",
        "default_category": "floor_finish",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["structural_slab_top", "slab_soffit"],
        "material": _mat("porcelain-screed", "masonry", "IS 15622 Group BIa", 2150.0, "Honed porcelain tile on polymer bed"),
        "appearance": _app("#e2ddd3", roughness=0.45, metalness=0.02, finish="vitrified_tile"),
        "variants": [
            _av("FLR-VITRIFIED-600", "600x600 mm Vitrified Porcelain Tile + 40mm Screed", w=5000, h=5000, thk=52, length=5000, grade="GVT Porcelain + C2TE Adhesive"),
            _av("FLR-RAISED-ACCESS", "600x600 mm Steel Raised Access Floor (450mm Pedestals)", w=6000, h=6000, thk=40, length=6000, grade="FS 1000 Cal-Silicate Panel"),
            _av("CLG-TGRID-ACOUSTIC", "Exposed 24mm T-Grid Suspended Mineral Acoustic Ceiling", w=5000, h=5000, thk=18, length=5000, grade="NRC 0.70 Mineral Fiber"),
        ],
    },
    {
        "catalog_id": "arch_railing_ada_ramp",
        "name": "Laminated Glass / SS Balustrade & Accessible 1:12 ADA Ramp",
        "family": "arch_finishes_roofing",
        "profile": "railing_guard",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-004", "COMP-C05-006"],
        "standards": ["IBC 1015", "ADA 405", "IS 16651"],
        "ifc_entity": "IFCRAILING",
        "ifc_predefined_type": "BALUSTRADE",
        "uniformat_code": "C2010",
        "uniclass_code": "Ss_25_60_05",
        "default_layer": "railings",
        "default_category": "railing",
        "unit": "m2",
        "included_in_qty": True,
        "compatible_interfaces": ["balcony_slab_edge", "stair_stringer", "entry_plaza"],
        "material": _mat("ss316-glass-rail", "steel", "SS 316 + 13.52mm PVB Laminated Glass", 2800.0, "Brushed SS316 & low-iron safety glass"),
        "appearance": _app("#90c2d8", roughness=0.18, metalness=0.55, finish="ss_laminated_glass"),
        "variants": [
            _av("RAIL-GLASS-1100", "1.1 m Toughened Laminated Glass Balustrade + SS Top Cap", w=4000, h=1100, thk=50, length=4000, grade="13.52mm PVB + SS316"),
            _av("RAMP-ADA-1TO12", "1.5 m Wide 1:12 Accessible Concrete Ramp + Double Handrail", w=1500, h=1200, thk=180, length=6000, pitch_deg=4.76, grade="Broom Concrete + SS Grab Rails"),
        ],
    },
    # --- 5. VERTICAL TRANSPORTATION, FIT-OUT & MAINTENANCE ---
    {
        "catalog_id": "arch_elevator_escalator",
        "name": "Passenger MRL Elevator Core & Commercial Escalator Assembly",
        "family": "arch_vertical_fitout",
        "profile": "elevator_system",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-003", "COMP-C05-005"],
        "standards": ["EN 81-20/50", "ASME A17.1", "IS 14665"],
        "ifc_entity": "IFCTRANSPORTELEMENT",
        "ifc_predefined_type": "ELEVATOR",
        "uniformat_code": "D1010",
        "uniclass_code": "Ss_80_50_25",
        "default_layer": "vertical_transport",
        "default_category": "elevator",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["elevator_shaft_core", "lobby_landing", "maintenance_access"],
        "material": _mat("elevator-ss-truss", "steel", "EN 81-20 Brushed SS304 + Guide Rails", 3200.0, "Hairline stainless steel cab + T89 guides"),
        "appearance": _app("#8ea2b6", roughness=0.30, metalness=0.80, finish="brushed_ss304"),
        "variants": [
            _av("ELEV-MRL-13P", "13-Passenger (1000kg) MRL Elevator + Shaft & Guides (Pit 1.5m, Headroom 4.5m)", w=2100, h=12000, thk=2100, length=2100, pit_m=1.5, headroom_m=4.5, clearance_m=(2.1, 2.1, 1.5), grade="EN 81-20 MRL 1.75 m/s"),
            _av("ESC-30DEG-1000", "30° Commercial Escalator Truss Assembly (1000mm Step)", w=1600, h=4200, thk=8200, length=8200, pitch_deg=30.0, clearance_m=(2.4, 2.5, 2.4), grade="EN 115-1 Heavy Duty"),
        ],
    },
    {
        "catalog_id": "arch_fitout_ada_maintenance",
        "name": "Modular Fit-Out Core, ADA Grab Hardware & Rooftop BMU Davit",
        "family": "arch_vertical_fitout",
        "profile": "fitout_module",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-005", "COMP-C05-006", "COMP-C05-007"],
        "standards": ["EN 795 Class A/C", "ADA 604/609", "BS EN 1808"],
        "ifc_entity": "IFCFURNISHINGELEMENT",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "E2010",
        "uniclass_code": "Pr_40_30_20",
        "default_layer": "fitout",
        "default_category": "fitout",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["washroom_partition", "roof_parapet", "parking_slab"],
        "material": _mat("phenolic-ss316", "composite", "12mm Compact HPL + SS316", 1400.0, "High-pressure phenolic & marine SS316"),
        "appearance": _app("#c49a6c", roughness=0.45, metalness=0.25, finish="hpl_ss316"),
        "variants": [
            _av("FIT-WASHROOM-ADA", "Modular Accessible Washroom Cubicle + Vanity + SS Grab Bars", w=2200, h=2100, thk=1800, length=2200, grade="12mm Compact HPL + SS316 ADA"),
            _av("PARK-STOP-GUARD", "Parking Wheel Stopper + Column Corner Guard Kit", w=1830, h=100, thk=150, length=1830, grade="Recycled EPDM + High-Vis Chevron"),
            _av("BMU-DAVIT-EN795", "Rooftop Facade BMU Davit Arm & Fall-Arrest Lifeline Anchor", w=1400, h=2200, thk=400, length=1400, grade="Hot-Dip Galv Steel + EN 795"),
        ],
    },
    # --- 6. COLLECTION 9 CONVEYING & COLLECTION 11 SITEWORKS (LOD 350-400) ---
    {
        "catalog_id": "arch.conv.traction_elevator",
        "name": "MRL / Gearless Traction Passenger & Service Elevator Assembly",
        "family": "arch_vertical_fitout",
        "profile": "elevator_system",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C09-001"],
        "standards": ["EN 81-20/50", "ASME A17.1", "IS 14665"],
        "ifc_entity": "IFCTRANSPORTELEMENT",
        "ifc_predefined_type": "ELEVATOR",
        "uniformat_code": "D1010",
        "uniclass_code": "Ss_80_50_25",
        "default_layer": "vertical_transport",
        "default_category": "elevator",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["elevator_shaft_core", "lobby_landing"],
        "material": _mat("elevator-ss-truss", "steel", "EN 81-20 Brushed SS304 + T89 Rails", 3200.0, "brushed_ss304"),
        "appearance": _app("#8ea2b6", roughness=0.30, metalness=0.80, finish="brushed_ss304"),
        "variants": [
            _av("ELEV-MRL-13P-1000KG", "13P (1000kg) MRL Traction Elevator + CWT & Guides", w=2100, h=12000, thk=2100, length=2100, pit_m=1.5, headroom_m=4.5, grade="EN 81-20 MRL"),
            _av("ELEV-SERVICE-2500KG", "2500kg Heavy Service / Bed Elevator Assembly", w=2600, h=15000, thk=2800, length=2800, pit_m=1.8, headroom_m=4.8, grade="EN 81-20 Heavy"),
        ],
    },
    {
        "catalog_id": "arch.conv.escalator_truss",
        "name": "30-Deg Commercial Escalator & Moving Walk Truss Assembly",
        "family": "arch_vertical_fitout",
        "profile": "escalator_truss",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C09-002"],
        "standards": ["EN 115-1", "ASME A17.1 Sec 6.1"],
        "ifc_entity": "IFCTRANSPORTELEMENT",
        "ifc_predefined_type": "ESCALATOR",
        "uniformat_code": "D1020",
        "uniclass_code": "Ss_80_50_28",
        "default_layer": "vertical_transport",
        "default_category": "escalator",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["structural_slab_opening", "lobby_landing"],
        "material": _mat("esc-truss-glass", "steel", "Structural RHS Truss + 10mm Balustrade", 2900.0, "brushed_ss304"),
        "appearance": _app("#94A3B8", roughness=0.26, metalness=0.72, finish="escalator_steel_glass"),
        "variants": [
            _av("ESC-30DEG-1000MM-4.5M", "30-Deg Commercial Escalator (1000mm Step, 4.5m Rise)", w=1650, h=4500, thk=9800, length=9800, pitch_deg=30.0, grade="EN 115-1"),
            _av("TRAVEL-12DEG-1200MM-18M", "12-Deg Moving Walkway Travellator (1200mm, 18m Span)", w=1850, h=3800, thk=18000, length=18000, pitch_deg=12.0, grade="EN 115-1"),
        ],
    },
    {
        "catalog_id": "arch.hw.mortise_closer_hinge",
        "name": "Door Closer, Mortise Lockset & Fire-Rated Panic Hardware Kit",
        "family": "arch_doors_windows",
        "profile": "site_security_fixture",
        "discipline": "ARCH",
        "registry_ids": ["COMP-C05-003"],
        "standards": ["EN 1154", "EN 1125", "ANSI/BHMA A156.4"],
        "ifc_entity": "IFCDISCRETEACCESSORY",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "C1020",
        "uniclass_code": "Pr_30_36",
        "default_layer": "hardware",
        "default_category": "architectural_hardware",
        "unit": "set",
        "included_in_qty": True,
        "compatible_interfaces": ["door_leaf", "door_frame"],
        "material": _mat("ss316-arch-hw", "steel", "Brushed SS 316 / Diecast Al", 7850.0, "satin_ss316"),
        "appearance": _app("#CBD5E1", roughness=0.25, metalness=0.88, finish="satin_stainless"),
        "variants": [
            _av("HARDWARE-CLOSER-EN4", "Cam-Action Door Closer EN 3-6 + Concealed Slide Arm", w=260, h=70, thk=60, length=460, grade="EN 1154 Grade 4"),
            _av("HARDWARE-PANIC-BAR", "UL/EN 1125 Rim Panic Exit Touchbar & External Trim", w=1050, h=140, thk=85, length=1050, grade="EN 1125 Fire Rated"),
        ],
    },
    {
        "catalog_id": "arch.site.hydraulic_bollard",
        "name": "PAS 68 / K12 Hydraulic Rising & Fixed Stainless Security Bollard",
        "family": "arch_vertical_fitout",
        "profile": "site_security_fixture",
        "discipline": "SITE",
        "registry_ids": ["COMP-C11-001", "COMP-C11-002"],
        "standards": ["ASTM F2656 K12/M50", "BSI PAS 68", "IWA 14-1"],
        "ifc_entity": "IFCFURNISHINGELEMENT",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "G2080",
        "uniclass_code": "Pr_45_31_08",
        "default_layer": "site_furniture",
        "default_category": "siteworks",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["pavement_subbase", "security_line"],
        "material": _mat("ss316-k12-bollard", "steel", "SS316 Sleeve / 25mm Core Tube", 7850.0, "brushed_ss316"),
        "appearance": _app("#94A3B8", roughness=0.28, metalness=0.85, finish="ss_security_bollard"),
        "variants": [
            _av("BOLLARD-HYD-K12-275", "Dia 275mm x 900mm H Retractable Hydraulic K12 Bollard", w=275, h=900, thk=275, length=275, grade="ASTM F2656 M50/K12"),
            _av("BOLLARD-FIXED-SS-220", "Dia 220mm x 1000mm H Fixed SS316 Security Bollard + LED Ring", w=220, h=1000, thk=220, length=220, grade="PAS 68 SS316"),
        ],
    },
    {
        "catalog_id": "arch.site.boom_barrier",
        "name": "Automated Access Control Boom Gate & ANPR Pedestal",
        "family": "arch_vertical_fitout",
        "profile": "site_security_fixture",
        "discipline": "SITE",
        "registry_ids": ["COMP-C10-003", "COMP-C11-001"],
        "standards": ["EN 13241", "UL 325"],
        "ifc_entity": "IFCACTUATOR",
        "ifc_predefined_type": "USERDEFINED",
        "uniformat_code": "G2080",
        "uniclass_code": "Pr_75_30",
        "default_layer": "site_furniture",
        "default_category": "siteworks",
        "unit": "unit",
        "included_in_qty": True,
        "compatible_interfaces": ["security_island", "anpr_controller"],
        "material": _mat("steel-al-barrier", "steel", "Powder-Coated Steel + Al Boom", 2800.0, "safety_orange_al"),
        "appearance": _app("#F97316", roughness=0.40, metalness=0.55, finish="hi_vis_orange"),
        "variants": [
            _av("BARRIER-BOOM-6M", "6.0 m Articulated Security Boom Gate + Induction Loop", w=6000, h=1100, thk=420, length=6000, grade="IP54 Brushless 24V"),
            _av("BARRIER-TOLL-4M", "4.0 m High-Speed Toll Lane Carbon Boom Barrier (0.8s)", w=4000, h=1050, thk=380, length=4000, grade="High-Speed Toll UL325"),
        ],
    },
    {
        "catalog_id": "arch.site.street_luminaire",
        "name": "Exterior Solar / Grid LED Roadway & Campus Street Luminaire",
        "family": "arch_vertical_fitout",
        "profile": "bridge_light_mast",
        "discipline": "SITE",
        "registry_ids": ["COMP-C11-002"],
        "standards": ["EN 40", "IES RP-8", "IP66 IK09"],
        "ifc_entity": "IFCLIGHTFIXTURE",
        "ifc_predefined_type": "STREETLIGHT",
        "uniformat_code": "G4020",
        "uniclass_code": "Pr_70_70_48",
        "default_layer": "lighting",
        "default_category": "lighting",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["site_footing", "plaza_paving"],
        "material": _mat("galv-al-luminaire", "steel", "HDG Octagonal Pole + Diecast Al", 5400.0, "charcoal_powdercoat"),
        "appearance": _app("#475569", roughness=0.38, metalness=0.72, finish="powdercoat_anthracite"),
        "variants": [
            _av("LUMINAIRE-SOLAR-8M", "8m All-in-One Solar LED Campus Streetlight Column", w=1800, h=8000, thk=280, length=1800, grade="120W LiFePO4 Solar LED"),
            _av("LUMINAIRE-TWIN-10M", "10m Twin-Arm Boulevard LED Lighting Pole", w=3000, h=10000, thk=320, length=3000, grade="EN 40 2x100W LED"),
        ],
    },
    {
        "catalog_id": "arch.site.catch_basin_manhole",
        "name": "Precast RCC Stormwater Manhole & Catch-Basin Grating Chamber",
        "family": "arch_vertical_fitout",
        "profile": "site_security_fixture",
        "discipline": "SITE",
        "registry_ids": ["COMP-C11-002"],
        "standards": ["EN 124 D400", "IS 12592", "ASTM C478"],
        "ifc_entity": "IFCDISTRIBUTIONCHAMBERELEMENT",
        "ifc_predefined_type": "MANHOLE",
        "uniformat_code": "G3030",
        "uniclass_code": "Ss_50_30_45",
        "default_layer": "manholes",
        "default_category": "manholes",
        "unit": "ea",
        "included_in_qty": True,
        "compatible_interfaces": ["storm_drain_pipe", "pavement_top"],
        "material": _mat("rcc-di-manhole", "concrete", "M35 Precast RCC + DI D400 Frame", 2450.0, "precast_rcc_di"),
        "appearance": _app("#64748B", roughness=0.75, metalness=0.12, finish="precast_chamber"),
        "variants": [
            _av("MANHOLE-RCC-1200", "DN1200 Precast Circular Inspection Manhole + D400 Cover", w=1500, h=2200, thk=1500, length=1500, grade="EN 124 D400 / ASTM C478"),
            _av("CATCH-BASIN-900", "900x900 Precast Roadway Catch Basin + Heavy DI Grating", w=1100, h=1500, thk=1100, length=1100, grade="IS 12592 HD-20"),
        ],
    },
)


def list_arch_catalog(
    family: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    items = [deepcopy(it) for it in ARCH_CATALOG_SEED]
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
        "families": list(ARCH_FAMILIES),
        "count": len(items),
        "items": items,
    }


def export_arch_catalog_json(path: str) -> None:
    payload = {
        "version": "1.0.0",
        "families": list(ARCH_FAMILIES),
        "items": list(ARCH_CATALOG_SEED),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)


@lru_cache(maxsize=1)
def _arch_by_id() -> dict[str, dict[str, Any]]:
    return {it["catalog_id"]: it for it in ARCH_CATALOG_SEED}


def build_arch_component(
    *,
    catalog_id: str,
    component_id: str,
    variant_id: str | None = None,
    name: str | None = None,
    layer: str | None = None,
    category: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    dimension_overrides_mm: dict[str, Any] | None = None,
    hosted_openings: list[dict[str, Any]] | None = None,
    opening_width_m: float | None = None,
    opening_height_m: float | None = None,
    sill_height_m: float | None = None,
    wall_offset_m: float | None = None,
    room_name: str | None = None,
    room_zone: str | None = None,
    floor_index: int | None = None,
    mullion_spacing_m: float | None = None,
    transom_spacing_m: float | None = None,
    pit_depth_m: float | None = None,
    headroom_m: float | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    installation_stage: str = "envelope_and_fitout",
    freeform_recipe: dict[str, Any] | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry = _arch_by_id().get(catalog_id)
    if entry is None:
        raise ValueError(f"Unknown arch catalog_id: {catalog_id}")
    variant = next((v for v in entry["variants"] if v["variant_id"] == variant_id), None) if variant_id else entry["variants"][0]
    if variant is None:
        variant = entry["variants"][0]

    ov = dimension_overrides_mm or {}
    profile = resolve_effective_profile(entry["profile"], catalog_id, variant["variant_id"])
    op_w = (
        opening_width_m
        if opening_width_m is not None
        else (float(ov["width_mm"]) / 1000.0 if ov.get("width_mm") is not None else variant.get("opening_width_m"))
    )
    op_h = (
        opening_height_m
        if opening_height_m is not None
        else (float(ov["height_mm"]) / 1000.0 if ov.get("height_mm") is not None else variant.get("opening_height_m"))
    )
    w_mm = ov.get("width_mm", op_w * 1000.0 if op_w else variant.get("width_mm"))
    h_mm = ov.get("height_mm", op_h * 1000.0 if op_h else variant.get("height_mm"))
    l_mm = ov.get("length_mm", op_w * 1000.0 if op_w else variant.get("length_mm"))
    t_mm = ov.get("thickness_mm", variant.get("thickness_mm"))
    recipe = ov.get("freeform_recipe") or freeform_recipe or variant.get("freeform_recipe")

    geom_raw: dict[str, Any] = {
        "profile": profile,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "thickness_mm": t_mm,
        "length_mm": l_mm,
        "wall_layers": ov.get("wall_layers", variant.get("wall_layers")),
        "hosted_openings": hosted_openings or [],
        "opening_width_m": op_w,
        "opening_height_m": op_h,
        "sill_height_m": sill_height_m if sill_height_m is not None else variant.get("sill_height_m"),
        "wall_offset_m": wall_offset_m,
        "room_name": room_name,
        "room_zone": room_zone,
        "floor_index": floor_index,
        "mullion_spacing_m": mullion_spacing_m if mullion_spacing_m is not None else variant.get("mullion_spacing_m"),
        "transom_spacing_m": transom_spacing_m if transom_spacing_m is not None else variant.get("transom_spacing_m"),
        "pit_depth_m": pit_depth_m if pit_depth_m is not None else variant.get("pit_depth_m"),
        "headroom_m": headroom_m if headroom_m is not None else variant.get("headroom_m"),
        "clearance_envelope_m": variant.get("clearance_envelope_m"),
        "roof_pitch_deg": ov.get("roof_pitch_deg", variant.get("roof_pitch_deg")),
        "freeform_recipe": recipe,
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
        "material": {**entry["material"], "grade": variant.get("grade") or "Architectural Spec"},
    })
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(tmp.geometry, entry["material"]["density_kg_m3"], 1)
    tmp.geometry.net_area_m2 = area_m2

    if profile in ("masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel", "louver_screen", "door_assembly", "window_assembly", "railing_guard"):
        # Plan-view X=length, Y=thickness, Z=height
        sx = max(0.05, float(l_mm or w_mm or 3000.0) / 1000.0)
        sy = max(0.03, float(t_mm or 150.0) / 1000.0)
        sz = max(0.05, float(h_mm or 3000.0) / 1000.0)
    else:
        sx = max(0.05, float(w_mm or 3000.0) / 1000.0)
        sy = max(0.05, float(l_mm or h_mm or 3000.0) / 1000.0)
        sz = max(0.02, float(t_mm or h_mm or 150.0) / 1000.0)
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
            "grade": variant.get("grade") or "Architectural Spec",
        },
        "placement": {
            "position_m": [round(float(v), 4) for v in position_m],
            "rotation_deg": [round(float(v), 2) for v in rotation_deg],
            "scale": [1.0, 1.0, 1.0],
            "local_axes": {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
            "snap_points": [
                {"id": "origin", "label": "Element Reference", "role": "host_face", "local_m": [0.0, 0.0, 0.0], "normal_local": [0.0, 0.0, 1.0], "interface_type": profile},
            ],
        },
        "connections": {
            "attachment_points": ["origin"],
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
            "evidence": f"Plan 05 Architectural assembly ({variant['label']})",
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
                "NetAreaM2": area_m2,
                **({"FloorIndex": floor_index} if floor_index is not None else {}),
                **({"RoomName": room_name} if room_name else {}),
                **({"RoomZone": room_zone} if room_zone else {}),
                **({"MullionSpacingM": tmp.geometry.mullion_spacing_m} if tmp.geometry.mullion_spacing_m else {}),
                **({"TransomSpacingM": tmp.geometry.transom_spacing_m} if tmp.geometry.transom_spacing_m else {}),
                **({"HeadroomM": tmp.geometry.headroom_m} if tmp.geometry.headroom_m is not None else {}),
                **({"PitDepthM": tmp.geometry.pit_depth_m} if tmp.geometry.pit_depth_m is not None else {}),
            },
            "requested_lod": 350,
            "achieved_lod": 350,
            "uniformat_code": entry["uniformat_code"],
            "uniclass_code": entry["uniclass_code"],
        },
        "visualization": {
            "appearance": dict(entry["appearance"]),
            "simplified_proxy": {"kind": "box", "size_m": bbox},
            "xray_layer": {"structural_tier": "outer_envelope_finishes", "layer_group": "Architecture & Envelope"},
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
            "name": name or variant["label"],
            "category": category or entry["default_category"],
            "layer": layer or entry["default_layer"],
            "layer_group": "Architecture & Envelope",
            "structural_tier": "outer_envelope_finishes",
            "material_family": mat_entry["family"],
            "material": {
                "name": variant.get("label") or entry.get("name") or mat_entry["family"].title(),
                "family": mat_entry["family"],
                "grade": variant.get("grade") or "Architectural Spec",
                "color": str(app_vis.get("color") or ("#8cc8e8" if mat_entry["family"] == "glass" else "#8f99a3")),
                "opacity": float(app_vis.get("opacity", 0.42 if mat_entry["family"] == "glass" else 1.0)),
                "roughness": float(app_vis.get("roughness", 0.15 if mat_entry["family"] == "glass" else 0.5)),
                "metalness": float(app_vis.get("metalness", 0.05 if mat_entry["family"] == "glass" else 0.25)),
            },
            "transform": {
                "position": [round(float(v), 4) for v in position_m],
                "rotation_deg": [round(float(v), 2) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "dimensions": {
                "length_m": bbox[0],
                "width_m": bbox[1],
                "height_m": bbox[2],
                "thickness_m": round(sy, 4),
            },
            "geometry": {"kind": "box", "size": bbox},
            "metadata": {
                "catalog_id": catalog_id,
                "variant_id": variant["variant_id"],
                "floor_index": floor_index,
                "room_name": room_name,
                "room_zone": room_zone,
                **(extras or {}),
            },
            "universal": universal,
        },
        in_place=True,
    )
