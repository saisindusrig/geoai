"""Standardized & custom parametric micro-hardware catalog (Plan 01 §1.3).

Covers all 6 micro-hardware families + connecting steel plates with documented
ISO/DIN/ASTM/IS dimensions, mechanical capacities, IFC classifications, snap points,
and custom dimension overrides with recorded provenance.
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

HARDWARE_FAMILIES: tuple[dict[str, str], ...] = (
    {"id": "screws", "label": "Screws", "discipline": "DET"},
    {"id": "bolts_studs", "label": "Bolts & Studs", "discipline": "DET"},
    {"id": "nuts_washers", "label": "Nuts, Washers & Inserts", "discipline": "DET"},
    {"id": "anchors", "label": "Mechanical & Chemical Anchors", "discipline": "DET"},
    {"id": "nails_rivets_clamps", "label": "Nails, Rivets, Clamps & Channels", "discipline": "DET"},
    {"id": "seals_gaskets", "label": "Seals, Gaskets & Shims", "discipline": "DET"},
    {"id": "plates_assemblies", "label": "Plates & Bolted Assemblies", "discipline": "STR"},
)


def _v(
    variant_id: str,
    label: str,
    *,
    d: float | None = None,
    length: float | None = None,
    thk: float | None = None,
    w: float | None = None,
    h: float | None = None,
    pitch: float | None = None,
    hw: float | None = None,
    hh: float | None = None,
    od: float | None = None,
    id_mm: float | None = None,
    nh: float | None = None,
    grade: str = "Class 10.9",
    tensile_mpa: float | None = 1040.0,
    yield_mpa: float | None = 940.0,
    proof_kn: float | None = None,
    shear_kn: float | None = None,
    hole_dia: float | None = None,
    hole_rows: int | None = None,
    hole_cols: int | None = None,
    pitch_x: float | None = None,
    pitch_y: float | None = None,
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "label": label,
        "diameter_mm": d,
        "length_mm": length,
        "thickness_mm": thk,
        "width_mm": w,
        "height_mm": h,
        "thread_pitch_mm": pitch,
        "head_width_mm": hw,
        "head_height_mm": hh,
        "outer_diameter_mm": od,
        "inner_diameter_mm": id_mm,
        "nut_height_mm": nh,
        "grade": grade,
        "tensile_strength_mpa": tensile_mpa,
        "yield_strength_mpa": yield_mpa,
        "proof_load_kn": proof_kn,
        "shear_capacity_kn": shear_kn,
        "hole_dia_mm": hole_dia,
        "hole_rows": hole_rows,
        "hole_cols": hole_cols,
        "pitch_x_mm": pitch_x,
        "pitch_y_mm": pitch_y,
    }


def _entry(
    catalog_id: str,
    name: str,
    family: str,
    profile: str,
    standards: list[str],
    variants: list[dict[str, Any]],
    *,
    material_id: str = "steel-carbon-10.9",
    material_family: str = "steel",
    material_standard: str = "ISO 898-1",
    density: float = STEEL_DENSITY_KG_M3,
    finish: str = "Hot-dip galvanized",
    color: str = "#475569",
    roughness: float = 0.30,
    metalness: float = 0.86,
    ifc_entity: str = "IfcMechanicalFastener",
    ifc_predefined_type: str = "BOLT",
    uniformat: str = "B1010.10",
    uniclass: str = "Pr_20_29",
    head_type: str | None = None,
    drive_type: str | None = None,
    interfaces: list[str] | None = None,
    layer: str = "bolts_fasteners",
    tier: str = "internal_structural_detail",
    stage: str = "erection_bolting",
    registry_refs: list[str] | None = None,
    description: str = "",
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
        "uniformat_code": uniformat,
        "uniclass_code": uniclass,
        "head_type": head_type,
        "drive_type": drive_type,
        "compatible_interfaces": interfaces or ["bolt_hole", "steel_plate"],
        "layer": layer,
        "structural_tier": tier,
        "installation_stage": stage,
        "registry_refs": registry_refs or ["COMP-C01-001"],
        "description": description,
    }


def build_hardware_catalog() -> list[dict[str, Any]]:
    """Return the canonical list of standardized Plan 01 micro-hardware & plate items."""
    return [
        # --- 1. SCREWS ---
        _entry(
            "hw.screw.wood_csk",
            "Countersunk Wood Screw",
            "screws",
            "screw",
            ["DIN 7997", "DIN 97"],
            [
                _v("4.0x40", "4.0 × 40 mm (Pozi CSK)", d=4.0, length=40.0, pitch=1.8, hw=7.5, hh=2.5, grade="AISI 304", tensile_mpa=520, yield_mpa=210),
                _v("5.0x50", "5.0 × 50 mm (Torx CSK)", d=5.0, length=50.0, pitch=2.2, hw=9.5, hh=3.0, grade="AISI 304", tensile_mpa=520, yield_mpa=210),
                _v("6.0x75", "6.0 × 75 mm (Pozi CSK)", d=6.0, length=75.0, pitch=2.6, hw=11.5, hh=3.6, grade="AISI 304", tensile_mpa=520, yield_mpa=210),
            ],
            material_id="steel-stainless-304",
            material_standard="ISO 3506-1",
            finish="Zinc yellow passivated / SS304",
            color="#94A3B8",
            ifc_predefined_type="SCREW",
            head_type="countersunk",
            drive_type="pozi_torx",
            interfaces=["timber_member", "wood_panel"],
            stage="carpentry_fixing",
            registry_refs=["COMP-C01-001"],
            description="Flat countersunk, round-head, and oval-head wood screws (Phillips, Pozi, Torx, slotted).",
        ),
        _entry(
            "hw.screw.drywall",
            "Drywall Bugle-Head Screw",
            "screws",
            "screw",
            ["ASTM C1002", "ASTM C954"],
            [
                _v("3.5x25-FINE", "3.5 × 25 mm Fine (Metal Stud)", d=3.5, length=25.0, pitch=1.25, hw=8.2, hh=2.8, grade="Phosphate C1022", tensile_mpa=600, yield_mpa=450),
                _v("3.5x35-COARSE", "3.5 × 35 mm Coarse (Timber)", d=3.5, length=35.0, pitch=2.0, hw=8.2, hh=2.8, grade="Phosphate C1022", tensile_mpa=600, yield_mpa=450),
                _v("4.2x45-FINE", "4.2 × 45 mm Fine (Double Board)", d=4.2, length=45.0, pitch=1.4, hw=8.5, hh=3.0, grade="Phosphate C1022", tensile_mpa=600, yield_mpa=450),
            ],
            material_id="steel-c1022-phosphate",
            finish="Black phosphate",
            color="#334155",
            ifc_predefined_type="SCREW",
            head_type="bugle",
            drive_type="phillips_ph2",
            interfaces=["gypsum_board", "lgsf_stud"],
            stage="interior_partitions",
            registry_refs=["COMP-C01-002"],
            description="Drywall bugle-head screws (fine thread for metal studs, coarse thread for timber).",
        ),
        _entry(
            "hw.screw.roofing_tek",
            "Self-Drilling Roofing Tek Screw (EPDM)",
            "screws",
            "screw",
            ["AS 3566", "DIN 7504-K"],
            [
                _v("5.5x35", "5.5 × 35 mm Hex Washer + EPDM", d=5.5, length=35.0, pitch=1.8, hw=8.0, hh=5.2, od=16.0, grade="Class 3 Galv", tensile_mpa=750, yield_mpa=580),
                _v("5.5x50", "5.5 × 50 mm Hex Washer + EPDM", d=5.5, length=50.0, pitch=1.8, hw=8.0, hh=5.2, od=16.0, grade="Class 3 Galv", tensile_mpa=750, yield_mpa=580),
                _v("6.3x65", "6.3 × 65 mm Hex Washer + EPDM", d=6.3, length=65.0, pitch=1.8, hw=9.5, hh=5.8, od=19.0, grade="Class 4 Ruspert", tensile_mpa=800, yield_mpa=620),
                _v("4.8x20-STITCH", "4.8 × 20 mm Cladding Stitching / LGSF", d=4.8, length=20.0, pitch=1.6, hw=8.0, hh=3.5, od=14.0, grade="Class 3 Galv", tensile_mpa=700, yield_mpa=550),
            ],
            finish="Class 3/4 Ruspert + Bonded EPDM",
            color="#64748B",
            ifc_predefined_type="SCREW",
            head_type="hex_washer",
            drive_type="hex_5_16",
            interfaces=["metal_roof_sheet", "purlin", "lgsf_frame"],
            stage="roofing_cladding",
            registry_refs=["COMP-C01-003", "COMP-C01-004"],
            description="Self-drilling roofing Tek screws with hex washer head and bonded EPDM sealing washer, plus LGSF stitching screws.",
        ),
        _entry(
            "hw.screw.concrete_tapcon",
            "Concrete & Masonry Tapcon Screw",
            "screws",
            "screw",
            ["ICC-ES AC193"],
            [
                _v("6.3x45", "6.3 × 45 mm Hex Tapcon", d=6.3, length=45.0, pitch=3.2, hw=9.5, hh=4.8, grade="Climaseal Blue", tensile_mpa=850, yield_mpa=680, shear_kn=5.2),
                _v("6.3x70", "6.3 × 70 mm Hex Tapcon", d=6.3, length=70.0, pitch=3.2, hw=9.5, hh=4.8, grade="Climaseal Blue", tensile_mpa=850, yield_mpa=680, shear_kn=6.8),
                _v("7.5x100", "7.5 × 100 mm Heavy Concrete Screw", d=7.5, length=100.0, pitch=4.0, hw=13.0, hh=6.0, grade="Zinc Flake", tensile_mpa=900, yield_mpa=720, shear_kn=11.4),
            ],
            finish="Climaseal blue coating",
            color="#2563EB",
            ifc_predefined_type="SCREW",
            head_type="hex_flange",
            drive_type="hex",
            interfaces=["concrete_substrate", "masonry_wall"],
            stage="secondary_fixing",
            registry_refs=["COMP-C01-005"],
            description="High-low thread concrete and masonry Tapcon screws.",
        ),
        _entry(
            "hw.screw.coach_lag",
            "Heavy Timber Coach Screw / Lag Bolt",
            "screws",
            "screw",
            ["DIN 571", "ANSI B18.2.1"],
            [
                _v("M8x75", "M8 × 75 mm Coach Screw", d=8.0, length=75.0, pitch=3.6, hw=13.0, hh=5.5, grade="Grade 4.8 HDG", tensile_mpa=420, yield_mpa=340),
                _v("M10x100", "M10 × 100 mm Coach Screw", d=10.0, length=100.0, pitch=4.5, hw=17.0, hh=7.0, grade="Grade 4.8 HDG", tensile_mpa=420, yield_mpa=340),
                _v("M12x150", "M12 × 150 mm Coach Screw", d=12.0, length=150.0, pitch=5.0, hw=19.0, hh=8.0, grade="Grade 4.8 HDG", tensile_mpa=420, yield_mpa=340),
            ],
            finish="Hot-dip galvanized",
            color="#64748B",
            ifc_predefined_type="SCREW",
            head_type="hex",
            drive_type="hex",
            interfaces=["glulam_timber", "steel_bracket"],
            stage="timber_framing",
            registry_refs=["COMP-C01-006"],
            description="Heavy timber coach screws / lag bolts and exterior decking screws.",
        ),
        _entry(
            "hw.screw.machine_socket",
            "Machine & Socket-Head Cap Screw",
            "screws",
            "socket_screw",
            ["ISO 4762", "DIN 912", "ISO 7045"],
            [
                _v("M6x25", "M6 × 25 mm Socket Cap (Cl.12.9)", d=6.0, length=25.0, pitch=1.0, hw=10.0, hh=6.0, grade="Class 12.9", tensile_mpa=1220, yield_mpa=1100, proof_kn=19.5),
                _v("M8x30", "M8 × 30 mm Socket Cap (Cl.12.9)", d=8.0, length=30.0, pitch=1.25, hw=13.0, hh=8.0, grade="Class 12.9", tensile_mpa=1220, yield_mpa=1100, proof_kn=35.5),
                _v("M10x40", "M10 × 40 mm Socket Cap (Cl.12.9)", d=10.0, length=40.0, pitch=1.5, hw=16.0, hh=10.0, grade="Class 12.9", tensile_mpa=1220, yield_mpa=1100, proof_kn=56.3),
                _v("M12x50", "M12 × 50 mm Socket Cap (Cl.12.9)", d=12.0, length=50.0, pitch=1.75, hw=18.0, hh=12.0, grade="Class 12.9", tensile_mpa=1220, yield_mpa=1100, proof_kn=81.8),
            ],
            finish="Black oxide / Zinc plated",
            color="#1E293B",
            ifc_predefined_type="SCREW",
            head_type="socket_cylindrical",
            drive_type="allen_hex",
            interfaces=["tapped_steel", "equipment_base"],
            stage="equipment_mounting",
            registry_refs=["COMP-C01-007", "COMP-C01-008"],
            description="Machine screws, Allen socket-head cap screws, grub set screws, and specialty hanger/eye/security screws.",
        ),
        # --- 2. BOLTS & STUDS ---
        _entry(
            "hw.bolt.hsfg_hex",
            "Structural HSFG Hex Bolt",
            "bolts_studs",
            "hex_bolt",
            ["ISO 4014", "ISO 4017", "EN 14399", "ASTM F3125 A325/A490"],
            [
                _v("M12x50-8.8", "M12 × 50 mm Class 8.8", d=12.0, length=50.0, pitch=1.75, hw=19.0, hh=7.5, grade="Class 8.8", tensile_mpa=800, yield_mpa=640, proof_kn=49.0, shear_kn=37.3),
                _v("M16x60-10.9", "M16 × 60 mm HSFG Class 10.9", d=16.0, length=60.0, pitch=2.0, hw=24.0, hh=10.0, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=130.0, shear_kn=78.5),
                _v("M20x70-10.9", "M20 × 70 mm HSFG Class 10.9", d=20.0, length=70.0, pitch=2.5, hw=30.0, hh=12.5, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=203.0, shear_kn=122.5),
                _v("M20x80-10.9", "M20 × 80 mm HSFG Class 10.9", d=20.0, length=80.0, pitch=2.5, hw=30.0, hh=12.5, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=203.0, shear_kn=122.5),
                _v("M24x90-10.9", "M24 × 90 mm HSFG Class 10.9", d=24.0, length=90.0, pitch=3.0, hw=36.0, hh=15.0, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=293.0, shear_kn=176.5),
                _v("M24x110-10.9", "M24 × 110 mm HSFG Class 10.9", d=24.0, length=110.0, pitch=3.0, hw=36.0, hh=15.0, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=293.0, shear_kn=176.5),
                _v("M30x120-10.9", "M30 × 120 mm HSFG Class 10.9", d=30.0, length=120.0, pitch=3.5, hw=46.0, hh=18.7, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=466.0, shear_kn=280.5),
                _v("M36x150-10.9", "M36 × 150 mm HSFG Class 10.9", d=36.0, length=150.0, pitch=4.0, hw=55.0, hh=22.5, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=678.0, shear_kn=408.0),
            ],
            head_type="heavy_hex",
            drive_type="hex_wrench",
            interfaces=["bolt_hole", "steel_plate", "gusset_plate", "end_plate"],
            registry_refs=["COMP-C01-009"],
            description="High-strength friction-grip (HSFG) structural hex bolts (Classes 8.8, 10.9, 12.9; ASTM A325 / A490).",
        ),
        _entry(
            "hw.bolt.tc_spline",
            "Tension-Control (TC) Twist-Off Bolt",
            "bolts_studs",
            "tc_bolt",
            ["ASTM F1852", "ASTM F2280", "EN 14399-10"],
            [
                _v("M16x65-TC", "M16 × 65 mm TC Spline", d=16.0, length=65.0, pitch=2.0, hw=27.0, hh=10.0, grade="F1852 / 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=130.0),
                _v("M20x75-TC", "M20 × 75 mm TC Spline", d=20.0, length=75.0, pitch=2.5, hw=34.0, hh=12.5, grade="F1852 / 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=203.0),
                _v("M24x90-TC", "M24 × 90 mm TC Spline", d=24.0, length=90.0, pitch=3.0, hw=41.0, hh=15.0, grade="F2280 / 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=293.0),
                _v("BOLT-TC-F1852", "M20 × 75 mm Calibrated TC Bolt (ASTM F1852)", d=20.0, length=75.0, pitch=2.5, hw=34.0, hh=12.5, grade="ASTM F1852 10.9", tensile_mpa=1040, yield_mpa=940, proof_kn=203.0),
            ],
            color="#3B4252",
            head_type="button_dome",
            drive_type="tc_spline",
            interfaces=["bolt_hole", "steel_plate"],
            registry_refs=["COMP-C01-010"],
            description="Calibrated tension-control twist-off spline structural bolts.",
        ),
        _entry(
            "hw.bolt.anchor_cast_in",
            "Cast-In Foundation Anchor Bolt",
            "bolts_studs",
            "anchor_bolt",
            ["ASTM F1554", "IS 5624"],
            [
                _v("M16x300-L", "M16 × 300 mm L-Type Gr.55", d=16.0, length=300.0, pitch=2.0, hw=24.0, hh=10.0, grade="F1554 Gr.55", tensile_mpa=517, yield_mpa=380, proof_kn=81.0),
                _v("M20x400-L", "M20 × 400 mm L-Type Gr.55", d=20.0, length=400.0, pitch=2.5, hw=30.0, hh=12.5, grade="F1554 Gr.55", tensile_mpa=517, yield_mpa=380, proof_kn=127.0),
                _v("M24x450-J", "M24 × 450 mm J-Type Gr.55", d=24.0, length=450.0, pitch=3.0, hw=36.0, hh=15.0, grade="F1554 Gr.55", tensile_mpa=517, yield_mpa=380, proof_kn=182.0),
                _v("M30x600-PLATE", "M30 × 600 mm Plate-Headed Gr.105", d=30.0, length=600.0, pitch=3.5, hw=75.0, hh=22.0, grade="F1554 Gr.105", tensile_mpa=860, yield_mpa=724, proof_kn=410.0),
            ],
            ifc_predefined_type="ANCHORBOLT",
            head_type="l_hook_or_plate",
            interfaces=["base_plate", "concrete_pedestal"],
            stage="foundation_embed",
            registry_refs=["COMP-C01-011"],
            description="Cast-in foundation anchor bolts (L-type, J-type, U-type, plate-headed, swedge, rag bolts).",
        ),
        _entry(
            "hw.stud.threaded_rod",
            "All-Thread Stud Rod & Double-Ended Stud",
            "bolts_studs",
            "threaded_rod",
            ["DIN 975", "DIN 976", "ASTM A193 B7"],
            [
                _v("M10x1000", "M10 × 1000 mm All-Thread Rod", d=10.0, length=1000.0, pitch=1.5, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
                _v("M12x1000", "M12 × 1000 mm All-Thread Rod", d=12.0, length=1000.0, pitch=1.75, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
                _v("M16x1000", "M16 × 1000 mm All-Thread Rod", d=16.0, length=1000.0, pitch=2.0, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
                _v("M20x1000", "M20 × 1000 mm All-Thread Rod", d=20.0, length=1000.0, pitch=2.5, grade="ASTM A193 B7", tensile_mpa=860, yield_mpa=720),
                _v("M24x1000", "M24 × 1000 mm All-Thread Rod", d=24.0, length=1000.0, pitch=3.0, grade="ASTM A193 B7", tensile_mpa=860, yield_mpa=720),
            ],
            ifc_predefined_type="STUD",
            interfaces=["nut", "coupling_nut", "mep_hanger", "flange_joint"],
            registry_refs=["COMP-C01-012"],
            description="Full-thread all-thread stud rods (M6–M48) and double-ended stud bolts.",
        ),
        _entry(
            "hw.stud.shear_nelson",
            "Headed Shear Stud (Nelson Connector)",
            "bolts_studs",
            "shear_stud",
            ["ISO 13918", "AWS D1.1"],
            [
                _v("16x100", "Ø16 × 100 mm Shear Stud", d=16.0, length=100.0, hw=32.0, hh=10.0, grade="S235J2 / SD1", tensile_mpa=450, yield_mpa=350, shear_kn=54.0),
                _v("19x125", "Ø19 × 125 mm Shear Stud", d=19.0, length=125.0, hw=32.0, hh=10.0, grade="S235J2 / SD1", tensile_mpa=450, yield_mpa=350, shear_kn=76.0),
                _v("22x140", "Ø22 × 140 mm Shear Stud", d=22.0, length=140.0, hw=35.0, hh=10.0, grade="S235J2 / SD1", tensile_mpa=450, yield_mpa=350, shear_kn=102.0),
                _v("25x150", "Ø25 × 150 mm Shear Stud", d=25.0, length=150.0, hw=41.0, hh=12.0, grade="S235J2 / SD1", tensile_mpa=450, yield_mpa=350, shear_kn=132.0),
            ],
            color="#94A3B8",
            ifc_predefined_type="SHEARCONNECTOR",
            layer="shear_studs",
            interfaces=["girder_top_flange", "composite_deck"],
            stage="deck_composite_studs",
            registry_refs=["COMP-C01-013"],
            description="Headed shear studs / Nelson shear connectors for composite steel-concrete slabs and bridge decks.",
        ),
        _entry(
            "hw.bolt.specialty",
            "Carriage, Flange, U/J/Eye & Tunnel Bolts",
            "bolts_studs",
            "hex_bolt",
            ["DIN 603", "DIN 6921", "DIN 3570", "DIN 580"],
            [
                _v("M10x80-CARRIAGE", "M10 × 80 mm Carriage Bolt (DIN 603)", d=10.0, length=80.0, pitch=1.5, hw=24.0, hh=5.5, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
                _v("M12x50-FLANGE", "M12 × 50 mm Flange Bolt (DIN 6921)", d=12.0, length=50.0, pitch=1.75, hw=26.0, hh=11.5, grade="Class 10.9", tensile_mpa=1040, yield_mpa=940),
                _v("M16x80-HALFEN", "M16 × 80 mm Halfen T-Bolt", d=16.0, length=80.0, pitch=2.0, hw=33.0, hh=11.0, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
                _v("M24x130-TUNNEL", "M24 × 130 mm Tunnel Segment Bolt", d=24.0, length=130.0, pitch=3.0, hw=36.0, hh=15.0, grade="Class 8.8", tensile_mpa=800, yield_mpa=640),
            ],
            interfaces=["timber_member", "halfen_channel", "tunnel_segment", "pipe_saddle"],
            registry_refs=["COMP-C01-014"],
            description="Carriage bolts, flange bolts, U-bolts, J-bolts, forged eye bolts, T-head Halfen channel bolts, and tunnel segment bolts.",
        ),
        # --- 3. NUTS, WASHERS & INSERTS ---
        _entry(
            "hw.nut.hex_std",
            "Hex & Heavy Hex Structural Nut",
            "nuts_washers",
            "hex_nut",
            ["ISO 4032", "DIN 934", "ASTM A563", "EN 14399-4"],
            [
                _v("M12", "M12 Heavy Hex Nut (s=19, m=10.8)", d=12.0, hw=19.0, nh=10.8, pitch=1.75, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=88.0),
                _v("M16", "M16 Heavy Hex Nut (s=24, m=14.8)", d=16.0, hw=24.0, nh=14.8, pitch=2.0, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=163.0),
                _v("M20", "M20 Heavy Hex Nut (s=30, m=18.0)", d=20.0, hw=30.0, nh=18.0, pitch=2.5, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=255.0),
                _v("M24", "M24 Heavy Hex Nut (s=36, m=21.5)", d=24.0, hw=36.0, nh=21.5, pitch=3.0, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=367.0),
                _v("M30", "M30 Heavy Hex Nut (s=46, m=25.6)", d=30.0, hw=46.0, nh=25.6, pitch=3.5, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=583.0),
                _v("M36", "M36 Heavy Hex Nut (s=55, m=31.0)", d=36.0, hw=55.0, nh=31.0, pitch=4.0, grade="Class 10", tensile_mpa=1040, yield_mpa=None, proof_kn=850.0),
            ],
            ifc_predefined_type="NUT",
            interfaces=["bolt_shank", "threaded_rod", "washer"],
            registry_refs=["COMP-C01-015"],
            description="Standard hex and heavy hex structural nuts (ISO 4032 / ASTM A563).",
        ),
        _entry(
            "hw.nut.locking_inserts",
            "Lock Nuts, Coupling Nuts & Channel/Rivnut Inserts",
            "nuts_washers",
            "lock_nut",
            ["DIN 985", "DIN 980", "DIN 935", "DIN 6334", "ISO 4035"],
            [
                _v("M16-NYLOC", "M16 Nyloc Lock Nut (DIN 985)", d=16.0, hw=24.0, nh=16.0, pitch=2.0, grade="Class 8", tensile_mpa=800, yield_mpa=None),
                _v("M20-NYLOC", "M20 Nyloc Lock Nut (DIN 985)", d=20.0, hw=30.0, nh=20.0, pitch=2.5, grade="Class 10", tensile_mpa=1040, yield_mpa=None),
                _v("M20-JAM", "M20 Thin Jam Lock Nut (ISO 4035)", d=20.0, hw=30.0, nh=10.0, pitch=2.5, grade="Class 04", tensile_mpa=800, yield_mpa=None),
                _v("M16-COUPLING", "M16 Rod Coupling Nut (DIN 6334)", d=16.0, hw=24.0, nh=48.0, pitch=2.0, grade="Class 8", tensile_mpa=800, yield_mpa=None),
                _v("M10-STRUT", "M10 Unistrut Spring Channel Nut", d=10.0, hw=19.0, nh=8.0, pitch=1.5, grade="Carbon Zinc", tensile_mpa=500, yield_mpa=None),
            ],
            ifc_predefined_type="NUT",
            interfaces=["bolt_shank", "threaded_rod", "unistrut_channel"],
            registry_refs=["COMP-C01-015"],
            description="Nyloc, all-metal lock, castle/slotted, jam, coupling, wing, flange, cap, weld, T-nut, Unistrut channel nut & Rivnut.",
        ),
        _entry(
            "hw.washer.structural_flat",
            "Plain & Hardened Structural Flat Washer",
            "nuts_washers",
            "flat_washer",
            ["ISO 7089", "ASTM F436", "EN 14399-6"],
            [
                _v("M12-F436", "M12 Hardened Washer (ID=13, OD=24, t=3.0)", d=12.0, id_mm=13.0, od=24.0, thk=3.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
                _v("M16-F436", "M16 Hardened Washer (ID=17, OD=30, t=4.0)", d=16.0, id_mm=17.0, od=30.0, thk=4.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
                _v("M20-F436", "M20 Hardened Washer (ID=21, OD=37, t=4.0)", d=20.0, id_mm=21.0, od=37.0, thk=4.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
                _v("M24-F436", "M24 Hardened Washer (ID=25, OD=44, t=4.0)", d=24.0, id_mm=25.0, od=44.0, thk=4.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
                _v("M30-F436", "M30 Hardened Washer (ID=31, OD=56, t=5.0)", d=30.0, id_mm=31.0, od=56.0, thk=5.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
                _v("M36-F436", "M36 Hardened Washer (ID=37, OD=66, t=6.0)", d=36.0, id_mm=37.0, od=66.0, thk=6.0, grade="ASTM F436", tensile_mpa=None, yield_mpa=None),
            ],
            color="#64748B",
            ifc_predefined_type="WASHER",
            interfaces=["bolt_head", "nut", "steel_plate"],
            registry_refs=["COMP-C01-016"],
            description="Plain flat washers (ISO 7089) and ASTM F436 / EN 14399-6 hardened structural washers.",
        ),
        _entry(
            "hw.washer.lock_dti_taper",
            "Spring Lock, Star, Belleville, DTI & Tapered Washers",
            "nuts_washers",
            "lock_washer",
            ["DIN 127", "DIN 6798", "DIN 2093", "ASTM F959", "DIN 434"],
            [
                _v("M16-SPRING", "M16 Split Spring Lock Washer (DIN 127)", d=16.0, id_mm=16.5, od=27.4, thk=3.5, grade="Spring Steel", tensile_mpa=None, yield_mpa=None),
                _v("M20-SPRING", "M20 Split Spring Lock Washer (DIN 127)", d=20.0, id_mm=20.5, od=33.6, thk=4.0, grade="Spring Steel", tensile_mpa=None, yield_mpa=None),
                _v("M20-DTI", "M20 Direct Tension Indicator (ASTM F959)", d=20.0, id_mm=21.4, od=38.0, thk=4.5, grade="F959 Type 10.9", tensile_mpa=None, yield_mpa=None),
                _v("WASHER-DTI-F959", "M24 Direct Tension Indicator Washer (ASTM F959)", d=24.0, id_mm=25.4, od=45.0, thk=5.0, grade="F959 Type 10.9", tensile_mpa=None, yield_mpa=None),
                _v("WASHER-IS5374-BEVEL", "M20 Tapered Bevel Washer 8° (IS 5374 / DIN 434)", d=20.0, id_mm=22.0, od=44.0, thk=6.0, grade="IS 5374 Hardened", tensile_mpa=None, yield_mpa=None),
                _v("M20-PLATE-SQ", "M20 Square Plate Washer (DIN 436 58×58×6)", d=20.0, id_mm=22.0, od=58.0, thk=6.0, grade="S235JR", tensile_mpa=None, yield_mpa=None),
            ],
            color="#64748B",
            ifc_predefined_type="WASHER",
            interfaces=["bolt_head", "nut", "channel_flange"],
            registry_refs=["COMP-C01-016"],
            description="Split spring lock, star tooth, wave, Belleville disc, DTI load-indicating, tapered flange, fender & square plate washers.",
        ),
        # --- 4. MECHANICAL & CHEMICAL ANCHORS ---
        _entry(
            "hw.anchor.mechanical_wedge",
            "Mechanical Expansion & Wedge Through-Bolt Anchor",
            "anchors",
            "anchor",
            ["ETA-05/0069", "ACI 355.2"],
            [
                _v("M10x90", "M10 × 90 mm Wedge Anchor", d=10.0, length=90.0, pitch=1.5, hw=17.0, hh=7.0, grade="A4-70 / Zinc", tensile_mpa=700, yield_mpa=450, shear_kn=13.5),
                _v("M12x110", "M12 × 110 mm Wedge Anchor", d=12.0, length=110.0, pitch=1.75, hw=19.0, hh=8.0, grade="A4-70 / Zinc", tensile_mpa=700, yield_mpa=450, shear_kn=19.8),
                _v("M16x140", "M16 × 140 mm Heavy Sleeve / Wedge Anchor", d=16.0, length=140.0, pitch=2.0, hw=24.0, hh=10.0, grade="Class 8.8", tensile_mpa=800, yield_mpa=640, shear_kn=35.2),
                _v("M20x170", "M20 × 170 mm Seismic Undercut Anchor", d=20.0, length=170.0, pitch=2.5, hw=30.0, hh=12.5, grade="Class 8.8", tensile_mpa=800, yield_mpa=640, shear_kn=55.0),
            ],
            ifc_predefined_type="ANCHORBOLT",
            interfaces=["concrete_substrate", "base_plate"],
            stage="post_installed_anchorage",
            registry_refs=["COMP-C01-017"],
            description="Nylon wall plugs, brass knurled, expansion sleeve, wedge through-bolts, drop-in flush & seismic undercut anchors.",
        ),
        _entry(
            "hw.anchor.chemical_stud",
            "Chemical Anchor Threaded Stud & Toggle Anchor",
            "anchors",
            "anchor",
            ["ETAG 001 Option 1", "ACI 318 Ch.17"],
            [
                _v("M12x160-CHEM", "M12 × 160 mm Chemical Anchor Stud", d=12.0, length=160.0, pitch=1.75, hw=19.0, hh=10.0, grade="Class 8.8 + Epoxy", tensile_mpa=800, yield_mpa=640, proof_kn=45.0, shear_kn=27.0),
                _v("M16x190-CHEM", "M16 × 190 mm Chemical Anchor Stud", d=16.0, length=190.0, pitch=2.0, hw=24.0, hh=13.0, grade="Class 8.8 + Epoxy", tensile_mpa=800, yield_mpa=640, proof_kn=78.0, shear_kn=47.0),
                _v("M20x260-CHEM", "M20 × 260 mm Chemical Anchor Stud", d=20.0, length=260.0, pitch=2.5, hw=30.0, hh=16.0, grade="Class 8.8 + Epoxy", tensile_mpa=800, yield_mpa=640, proof_kn=122.0, shear_kn=73.0),
                _v("M24x300-CHEM", "M24 × 300 mm Chemical Anchor Stud", d=24.0, length=300.0, pitch=3.0, hw=36.0, hh=19.0, grade="Class 8.8 + Epoxy", tensile_mpa=800, yield_mpa=640, proof_kn=176.0, shear_kn=105.0),
                _v("M6x80-TOGGLE", "M6 × 80 mm Hollow-Wall Toggle Bolt", d=6.0, length=80.0, pitch=1.0, hw=11.0, hh=5.0, grade="Zinc Plated", tensile_mpa=420, yield_mpa=300),
            ],
            ifc_predefined_type="ANCHORBOLT",
            interfaces=["concrete_substrate", "hollow_block", "base_plate"],
            stage="post_installed_anchorage",
            registry_refs=["COMP-C01-018"],
            description="Chemical anchor threaded studs, hollow-block mesh sleeves, and hollow-wall toggle/Molly anchors.",
        ),
        # --- 5. NAILS, RIVETS, CLAMPS, CHANNELS & RIGGING ---
        _entry(
            "hw.nail.rivet_pin",
            "Nails, Structural Rivets, Drive & Dowel Pins",
            "nails_rivets_clamps",
            "rivet",
            ["ASTM F1667", "ISO 15983", "DIN 7"],
            [
                _v("NAIL-4x100", "Ø4.0 × 100 mm Common / Concrete Nail", d=4.0, length=100.0, hw=9.0, hh=2.0, grade="Hardened Carbon", tensile_mpa=650, yield_mpa=500),
                _v("RIVET-6.4x20", "Ø6.4 × 20 mm Structural Blind Rivet", d=6.4, length=20.0, hw=13.0, hh=2.5, grade="A2 Stainless", tensile_mpa=500, yield_mpa=300, shear_kn=6.2),
                _v("PIN-16x80", "Ø16 × 80 mm Hardened Steel Dowel Pin", d=16.0, length=80.0, hw=16.0, hh=2.0, grade="DIN 6325", tensile_mpa=900, yield_mpa=700, shear_kn=65.0),
            ],
            ifc_predefined_type="RIVET",
            interfaces=["timber_member", "sheet_metal", "clevis_joint"],
            registry_refs=["COMP-C01-019", "COMP-C01-020"],
            description="Common/concrete/brad/duplex nails, solid/blind rivets, Hilti drive pins, and cotter/clevis/roll/dowel pins.",
        ),
        _entry(
            "hw.clamp.pipe_support",
            "Pipe Clamps, Clevis/Riser Hangers & Binding Ties",
            "nails_rivets_clamps",
            "clamp",
            ["MSS SP-58", "UL/FM"],
            [
                _v("DN50-SPLIT", "DN50 Rubber-Lined Split Pipe Clamp", d=60.3, w=85.0, h=75.0, thk=3.0, length=25.0, grade="GI + EPDM", tensile_mpa=380, yield_mpa=250),
                _v("DN100-CLEVIS", "DN100 Clevis Pipe Hanger", d=114.3, w=145.0, h=190.0, thk=4.0, length=32.0, grade="Hot-Dip Galv", tensile_mpa=410, yield_mpa=250),
                _v("DN150-RISER", "DN150 Structural Riser Clamp", d=168.3, w=320.0, h=195.0, thk=6.0, length=38.0, grade="Hot-Dip Galv", tensile_mpa=410, yield_mpa=250),
            ],
            ifc_predefined_type="USERDEFINED",
            interfaces=["pipe_segment", "threaded_rod", "unistrut_channel"],
            stage="mep_supports",
            registry_refs=["COMP-C01-021"],
            description="Rebar binding wire twists, cable ties, saddle/split pipe clamps, clevis/pear/riser hangers.",
        ),
        _entry(
            "hw.channel.unistrut",
            "Slotted Unistrut Channel & Girder/Rigging Hardware",
            "nails_rivets_clamps",
            "unistrut_channel",
            ["BS 6946", "MFMA-4"],
            [
                _v("41x41x2.5-1000", "41 × 41 × 2.5 mm × 1000 mm Slotted Channel", w=41.0, h=41.0, thk=2.5, length=1000.0, grade="Pre-Galv S250GD", tensile_mpa=330, yield_mpa=250),
                _v("41x21x2.0-1000", "41 × 21 × 2.0 mm × 1000 mm Shallow Channel", w=41.0, h=21.0, thk=2.0, length=1000.0, grade="Pre-Galv S250GD", tensile_mpa=330, yield_mpa=250),
                _v("M16-SHACKLE", "M16 Bow Shackle / Turnbuckle Rigging Assembly", d=16.0, w=58.0, h=96.0, thk=16.0, length=120.0, grade="Forged Alloy Gr.6", tensile_mpa=750, yield_mpa=600),
            ],
            ifc_entity="IfcMember",
            ifc_predefined_type="MEMBER",
            interfaces=["channel_nut", "threaded_rod", "girder_flange"],
            stage="mep_supports",
            registry_refs=["COMP-C01-022"],
            description="Slotted Unistrut channels, cantilever arms, girder flange clamps, purlin clips, turnbuckles, wire ropes, and shackles.",
        ),
        # --- 6. SEALS, GASKETS & ACCESSORIES ---
        _entry(
            "hw.seal.epdm_gasket",
            "EPDM Sealing Washer, Flange Gasket & Bearing Pad",
            "seals_gaskets",
            "gasket",
            ["EN 1514-1", "ASTM D2000"],
            [
                _v("M20-EPDM", "M20 Bonded EPDM Sealing Washer (OD=38, t=3)", d=20.0, id_mm=21.0, od=38.0, thk=3.0, grade="EPDM 70 Shore A", tensile_mpa=12.0, yield_mpa=None),
                _v("DN100-FLANGE", "DN100 Full-Face Flange Gasket (ID=115, OD=220, t=3)", d=115.0, id_mm=115.0, od=220.0, thk=3.0, grade="EPDM 70 Shore A", tensile_mpa=12.0, yield_mpa=None),
                _v("PAD-150x150x20", "150 × 150 × 20 mm Neoprene Isolation Pad", w=150.0, h=150.0, thk=20.0, od=150.0, id_mm=0.0, grade="Neoprene 60 Duro", tensile_mpa=14.0, yield_mpa=None),
            ],
            material_id="elastomer-epdm-70a",
            material_family="elastomer",
            material_standard="ASTM D2000",
            density=1250.0,
            finish="Matte black EPDM elastomer",
            color="#1E293B",
            roughness=0.88,
            metalness=0.05,
            ifc_entity="IfcDiscreteAccessory",
            ifc_predefined_type="USERDEFINED",
            interfaces=["flange_joint", "base_plate", "roofing_screw"],
            registry_refs=["COMP-C01-003", "COMP-C01-016"],
            description="Rubber EPDM seals, flange gaskets, neoprene bearing isolation pads, and fastening accessories.",
        ),
        # --- 7. STRUCTURAL PLATES ---
        _entry(
            "hw.plate.structural",
            "Structural Steel Connecting / Base Plate",
            "plates_assemblies",
            "steel_plate",
            ["EN 10025-2", "ASTM A572", "IS 2062"],
            [
                _v("250x250x12-2x2", "250 × 250 × 12 mm (2×2 M16 Holes)", w=250.0, h=250.0, thk=12.0, hole_dia=18.0, hole_rows=2, hole_cols=2, pitch_x=150.0, pitch_y=150.0, grade="S355 / E350", tensile_mpa=490, yield_mpa=355),
                _v("300x300x16-2x2", "300 × 300 × 16 mm (2×2 M20 Holes)", w=300.0, h=300.0, thk=16.0, hole_dia=22.0, hole_rows=2, hole_cols=2, pitch_x=180.0, pitch_y=180.0, grade="S355 / E350", tensile_mpa=490, yield_mpa=355),
                _v("400x400x20-3x2", "400 × 400 × 20 mm (3×2 M20 Holes)", w=400.0, h=400.0, thk=20.0, hole_dia=22.0, hole_rows=3, hole_cols=2, pitch_x=240.0, pitch_y=120.0, grade="S355 / E350", tensile_mpa=490, yield_mpa=355),
                _v("500x500x25-3x3", "500 × 500 × 25 mm (3×3 M24 Holes)", w=500.0, h=500.0, thk=25.0, hole_dia=26.0, hole_rows=3, hole_cols=3, pitch_x=160.0, pitch_y=160.0, grade="S355 / E350", tensile_mpa=490, yield_mpa=355),
            ],
            material_id="steel-plate-e350",
            material_standard="IS 2062 / EN 10025",
            finish="Shop primed / Galvanized",
            color="#64748B",
            roughness=0.34,
            metalness=0.82,
            ifc_entity="IfcPlate",
            ifc_predefined_type="BASE_PLATE",
            layer="gusset_plates",
            tier="primary_structural_core",
            interfaces=["bolt_hole", "column_base", "beam_splice", "washer"],
            registry_refs=["COMP-C04-003"],
            description="Parametric steel splice, gusset, and base plates with coordinated bolt-hole snap points.",
        ),
    ]


@lru_cache(maxsize=1)
def get_hardware_catalog_map() -> dict[str, dict[str, Any]]:
    return {item["catalog_id"]: item for item in build_hardware_catalog()}


def _find_variant(entry: dict[str, Any], variant_id: str | None) -> dict[str, Any]:
    variants = entry["variants"]
    if variant_id:
        for v in variants:
            if v["variant_id"] == variant_id:
                return v
    return variants[0]


def _default_snap_points(profile: str, geom_meta: dict[str, Any]) -> list[dict[str, Any]]:
    if profile == "steel_plate":
        w_m = (geom_meta.get("width_mm") or 300.0) / 1000.0
        h_m = (geom_meta.get("height_mm") or 300.0) / 1000.0
        t_m = (geom_meta.get("thickness_mm") or 16.0) / 1000.0
        rows = int(geom_meta.get("hole_rows") or 2)
        cols = int(geom_meta.get("hole_cols") or 2)
        px = (geom_meta.get("pitch_x_mm") or (w_m * 1000.0 * 0.6)) / 1000.0
        py = (geom_meta.get("pitch_y_mm") or (h_m * 1000.0 * 0.6)) / 1000.0
        snaps: list[dict[str, Any]] = [
            {"id": "top-center", "label": "Plate Top Center", "role": "host_face", "local_m": [0.0, 0.0, round(t_m * 0.5, 5)], "normal_local": [0.0, 0.0, 1.0], "interface_type": "steel_plate"},
            {"id": "bot-center", "label": "Plate Bottom Center", "role": "host_face", "local_m": [0.0, 0.0, round(-t_m * 0.5, 5)], "normal_local": [0.0, 0.0, -1.0], "interface_type": "steel_plate"},
        ]
        for r in range(rows):
            for c in range(cols):
                ox = (c - (cols - 1) / 2.0) * px
                oy = (r - (rows - 1) / 2.0) * py
                snaps.append({
                    "id": f"hole-r{r+1}c{c+1}-top",
                    "label": f"Hole R{r+1}C{c+1} Top",
                    "role": "bolt_hole",
                    "local_m": [round(ox, 5), round(oy, 5), round(t_m * 0.5, 5)],
                    "normal_local": [0.0, 0.0, 1.0],
                    "interface_type": "bolt_hole",
                })
                snaps.append({
                    "id": f"hole-r{r+1}c{c+1}-bot",
                    "label": f"Hole R{r+1}C{c+1} Bottom",
                    "role": "bolt_hole",
                    "local_m": [round(ox, 5), round(oy, 5), round(-t_m * 0.5, 5)],
                    "normal_local": [0.0, 0.0, -1.0],
                    "interface_type": "bolt_hole",
                })
        return snaps
    if profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor"):
        l_m = (geom_meta.get("length_mm") or 70.0) / 1000.0
        return [
            {"id": "bearing-plane", "label": "Head Bearing Plane", "role": "mate_plane", "local_m": [0.0, 0.0, round(l_m * 0.5, 5)], "normal_local": [0.0, 0.0, -1.0], "interface_type": "bolt_hole"},
            {"id": "shank-tip", "label": "Shank Tip", "role": "axis_end", "local_m": [0.0, 0.0, round(-l_m * 0.5, 5)], "normal_local": [0.0, 0.0, -1.0], "interface_type": "nut"},
        ]
    if profile in ("hex_nut", "lock_nut", "flat_washer", "lock_washer", "gasket"):
        h_m = (geom_meta.get("nut_height_mm") or geom_meta.get("thickness_mm") or 10.0) / 1000.0
        return [
            {"id": "mate-bottom", "label": "Bottom Mating Face", "role": "mate_plane", "local_m": [0.0, 0.0, round(-h_m * 0.5, 5)], "normal_local": [0.0, 0.0, -1.0], "interface_type": "bolt_hole"},
            {"id": "mate-top", "label": "Top Mating Face", "role": "mate_plane", "local_m": [0.0, 0.0, round(h_m * 0.5, 5)], "normal_local": [0.0, 0.0, 1.0], "interface_type": "bolt_hole"},
        ]
    return [{"id": "origin", "label": "Component Origin", "role": "attachment", "local_m": [0.0, 0.0, 0.0], "normal_local": [0.0, 0.0, 1.0], "interface_type": "generic"}]


def _bounding_box_m(profile: str, geom_meta: dict[str, Any]) -> list[float]:
    if profile == "steel_plate":
        return [
            max(0.02, round((geom_meta.get("width_mm") or 300.0) / 1000.0, 4)),
            max(0.02, round((geom_meta.get("height_mm") or 300.0) / 1000.0, 4)),
            max(0.004, round((geom_meta.get("thickness_mm") or 16.0) / 1000.0, 4)),
        ]
    if profile in ("unistrut_channel", "clamp"):
        return [
            max(0.02, round((geom_meta.get("length_mm") or 1000.0) / 1000.0, 4)),
            max(0.02, round((geom_meta.get("width_mm") or 41.0) / 1000.0, 4)),
            max(0.02, round((geom_meta.get("height_mm") or 41.0) / 1000.0, 4)),
        ]
    if profile in ("flat_washer", "lock_washer", "sealing_washer", "gasket", "shim_pack"):
        od_m = max(0.01, round((geom_meta.get("outer_diameter_mm") or geom_meta.get("width_mm") or 37.0) / 1000.0, 4))
        t_m = max(0.002, round((geom_meta.get("thickness_mm") or 4.0) / 1000.0, 4))
        return [od_m, od_m, t_m]
    if profile in ("hex_nut", "lock_nut", "channel_nut"):
        s_m = max(0.01, round((geom_meta.get("head_width_mm") or 30.0) / 1000.0 * 1.155, 4))
        m_m = max(0.005, round((geom_meta.get("nut_height_mm") or 18.0) / 1000.0, 4))
        return [s_m, s_m, m_m]
    # Bolts, screws, studs, anchors
    s_m = max(0.01, round((geom_meta.get("head_width_mm") or (geom_meta.get("diameter_mm") or 20.0) * 1.55) / 1000.0 * 1.155, 4))
    hh_m = (geom_meta.get("head_height_mm") or (geom_meta.get("diameter_mm") or 20.0) * 0.65) / 1000.0
    l_m = (geom_meta.get("length_mm") or 70.0) / 1000.0
    return [s_m, s_m, max(0.015, round(l_m + hh_m, 4))]


def build_hardware_component(
    catalog_id: str,
    *,
    component_id: str,
    variant_id: str | None = None,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    custom_dimensions: dict[str, Any] | None = None,
    custom_material: dict[str, Any] | None = None,
    custom_note: str | None = None,
    host_component_id: str | None = None,
    assembly_id: str | None = None,
    assembly_role: str | None = None,
    parent_id: str | None = None,
    count: int = 1,
    name_override: str | None = None,
    requested_lod: int = 400,
) -> dict[str, Any]:
    """Build an EditableModelComponent with full 10-domain UniversalComponentProperties."""
    catalog = get_hardware_catalog_map()
    if catalog_id not in catalog:
        raise KeyError(f"Unknown hardware catalog_id: {catalog_id}")
    entry = deepcopy(catalog[catalog_id])
    variant = deepcopy(_find_variant(entry, variant_id))

    dim_keys = (
        "diameter_mm",
        "length_mm",
        "thickness_mm",
        "width_mm",
        "height_mm",
        "thread_pitch_mm",
        "head_width_mm",
        "head_height_mm",
        "outer_diameter_mm",
        "inner_diameter_mm",
        "nut_height_mm",
        "hole_dia_mm",
        "hole_rows",
        "hole_cols",
        "pitch_x_mm",
        "pitch_y_mm",
    )
    geom_dict: dict[str, Any] = {
        "profile": entry["profile"],
        "head_type": entry.get("head_type"),
        "drive_type": entry.get("drive_type"),
        "dimension_source": "standard_catalog",
        "modified_from_variant": None,
        "custom_note": None,
    }
    for k in dim_keys:
        if variant.get(k) is not None:
            geom_dict[k] = variant[k]

    is_custom = False
    if custom_dimensions:
        for k, val in custom_dimensions.items():
            if val is not None and k in dim_keys and variant.get(k) != val:
                geom_dict[k] = val
                is_custom = True
        if is_custom:
            geom_dict["dimension_source"] = "custom"
            geom_dict["modified_from_variant"] = variant["variant_id"]
            geom_dict["custom_note"] = custom_note or "User-modified parametric dimension"

    mat_dict = deepcopy(entry["material"])
    mat_dict["grade"] = variant.get("grade") or "Standard"
    if custom_material:
        for k in ("material_id", "family", "grade", "standard", "density_kg_m3", "finish"):
            if custom_material.get(k) is not None:
                mat_dict[k] = custom_material[k]

    univ_prelim = UniversalComponentProperties.model_validate(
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
                "position_m": list(position_m),
                "rotation_deg": list(rotation_deg),
                "scale": [1.0, 1.0, 1.0],
                "snap_points": _default_snap_points(entry["profile"], geom_dict),
            },
            "connections": {
                "attachment_points": [s["id"] for s in _default_snap_points(entry["profile"], geom_dict)],
                "host_component_id": host_component_id,
                "compatible_interfaces": entry["compatible_interfaces"],
                "constraints": [],
            },
            "engineering": {
                "yield_strength_mpa": variant.get("yield_strength_mpa"),
                "tensile_strength_mpa": variant.get("tensile_strength_mpa"),
                "proof_load_kn": variant.get("proof_load_kn"),
                "shear_capacity_kn": variant.get("shear_capacity_kn"),
                "standards": entry["standards"],
                "source_type": "custom" if is_custom else "standard_catalog",
                "evidence": (
                    f"Custom override from {variant['variant_id']} ({geom_dict['custom_note']})"
                    if is_custom
                    else f"Standard catalog dimensions ({', '.join(entry['standards'])})"
                ),
                "engineering_status": "custom_dimension_unverified" if is_custom else "catalog_standard_unverified_project",
            },
            "quantities": {
                "count": count,
                "length_m": 0.0,
                "area_m2": 0.0,
                "volume_m3": 0.0,
                "mass_kg": 0.0,
                "unit": "nos",
                "included": True,
            },
            "bim": {
                "ifc_entity": entry["ifc_entity"],
                "ifc_predefined_type": entry["ifc_predefined_type"],
                "properties": {
                    "Standard": ", ".join(entry["standards"]),
                    "Variant": variant["variant_id"],
                    "Grade": mat_dict["grade"],
                    "DimensionSource": geom_dict["dimension_source"],
                },
                "requested_lod": requested_lod,
                "achieved_lod": 400,
                "uniformat_code": entry["uniformat_code"],
                "uniclass_code": entry["uniclass_code"],
            },
            "visualization": {
                "appearance": entry["appearance"],
                "simplified_proxy": {"kind": "box", "size_m": _bounding_box_m(entry["profile"], geom_dict)},
                "xray_layer": {
                    "structural_tier": entry["structural_tier"],
                    "layer_group": "Internal Structural Detail"
                    if entry["structural_tier"] == "internal_structural_detail"
                    else "Primary Structural Core",
                },
                "detail_zoom_threshold_m": 20.0,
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
        univ_prelim.geometry,
        univ_prelim.material.density_kg_m3,
        count=count,
    )
    univ_prelim.quantities.length_m = length_m
    univ_prelim.quantities.area_m2 = area_m2
    univ_prelim.quantities.volume_m3 = volume_m3
    univ_prelim.quantities.mass_kg = mass_kg

    bbox = _bounding_box_m(entry["profile"], geom_dict)
    comp_name = name_override or f"{entry['name']} ({variant['variant_id']})"
    if is_custom and not name_override:
        comp_name = f"{entry['name']} (Custom)"

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": component_id,
            "parent_id": parent_id,
            "name": comp_name,
            "category": entry["layer"],
            "structural_tier": entry["structural_tier"],
            "layer_group": univ_prelim.visualization.xray_layer["layer_group"],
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
            "quantity": {"included": True},
            "metadata": {
                "source": "universal_hardware_catalog",
                "catalog_id": catalog_id,
                "variant_id": variant["variant_id"],
                "hardware_profile": entry["profile"],
                "fastener_spec": f"{entry['name']} {variant['variant_id']}",
                "bolt_dia_mm": geom_dict.get("diameter_mm"),
                "bolt_grade": mat_dict["grade"],
                "steel_plate_kg": mass_kg if entry["profile"] == "steel_plate" else None,
                "assembly_id": assembly_id,
                "assembly_role": assembly_role,
            },
            "universal": univ_prelim.model_dump(mode="json"),
        },
        in_place=True,
    )


def export_hardware_catalog_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "families": list(HARDWARE_FAMILIES),
        "items": build_hardware_catalog(),
    }


if __name__ == "__main__":
    from pathlib import Path

    out_path = Path(__file__).resolve().parents[2] / "core" / "hardware_catalog.json"
    payload = export_hardware_catalog_payload()
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"wrote": str(out_path), "families": len(HARDWARE_FAMILIES), "items": len(payload["items"])}))
