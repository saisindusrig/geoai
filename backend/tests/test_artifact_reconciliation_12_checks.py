"""Wave 8 Tests: 12-Check Cross-Artifact Reconciliation Across Rotated, Mirrored & Offset Assemblies."""

from __future__ import annotations

from copy import deepcopy

import pytest

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.services.cad_kernel.models import (
    CadDocumentV1,
    Dimension2D,
    Line2D,
    RoomZone2D,
    Wall2D,
)
from app.services.design.editable_model import document_to_geometry_spec
from app.services.exports.artifact_reconciliation import (
    POS_TOL_3D_M,
    ROT_TOL_DEG,
    run_artifact_reconciliation,
)
from app.services.exports.gltf_export import generate_glb


def _build_rotated_mirrored_offset_steel_and_rcc_doc() -> tuple[dict, CadDocumentV1]:
    col_vol = 0.30 * 0.025 * 4.5
    col_mass = round(col_vol * STEEL_DENSITY_KG_M3, 3)
    bp_vol = 0.45 * 0.45 * 0.025
    bp_mass = round(bp_vol * STEEL_DENSITY_KG_M3, 3)
    ft_vol = 2.0 * 2.0 * 0.5
    ft_mass = round(ft_vol * 2400.0, 3)

    doc = {
        "schema_version": 1,
        "project_id": 42,
        "scenario_id": 7,
        "project_type": "building",
        "units": "metric",
        "origin": {
            "lat": 12.971598,
            "lng": 77.594566,
            "elevation_m": 920.0,
            "heading_deg": 22.5,
        },
        "components": [
            {
                "id": "footing-offset-1",
                "name": "Offset Pad Footing",
                "category": "footings",
                "catalog_id": "geo.shallow.pad_footing",
                "identity": {"component_id": "footing-offset-1", "catalog_id": "geo.shallow.pad_footing", "variant": "PAD-FLAT-2x2"},
                "structural_tier": "subsurface_foundation",
                "layer_group": "substructure",
                "material_family": "concrete",
                "visible": True,
                "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
                "transform": {"position": [125.0, -45.0, 11.75], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": ft_vol, "mass_kg": ft_mass, "length_m": 0.5},
                "metadata": {"catalog_id": "geo.shallow.pad_footing", "variant_id": "PAD-FLAT-2x2"},
            },
            {
                "id": "col-rot-1",
                "name": "Rotated Steel Column Plate C-1",
                "category": "columns",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "col-rot-1", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "primary_structural_core",
                "layer_group": "primary_structure",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.30, 0.025, 4.5]},
                "transform": {"position": [125.0, -45.0, 14.25], "rotation_deg": [5.0, -7.5, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": col_vol, "mass_kg": col_mass, "length_m": 4.5},
                "metadata": {
                    "catalog_id": "str_steel_i_section",
                    "variant_id": "ISMB-300",
                    "thickness_mm": 25.0,
                    "width_mm": 300.0,
                    "length_mm": 4500.0,
                    "piece_mark": "C-1",
                    "UR_max": 0.68,
                },
            },
            {
                "id": "col-mirrored-2",
                "name": "Mirrored Steel Column Plate C-1",
                "category": "columns",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "col-mirrored-2", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "primary_structural_core",
                "layer_group": "primary_structure",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.30, 0.025, 4.5]},
                "transform": {"position": [131.0, -45.0, 14.25], "rotation_deg": [-5.0, 7.5, 145.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": col_vol, "mass_kg": col_mass, "length_m": 4.5},
                "metadata": {
                    "catalog_id": "str_steel_i_section",
                    "variant_id": "ISMB-300",
                    "thickness_mm": 25.0,
                    "width_mm": 300.0,
                    "length_mm": 4500.0,
                    "piece_mark": "C-1",
                    "mirrored_from": "col-rot-1",
                    "UR_max": 0.68,
                },
            },
            {
                "id": "bp-1",
                "name": "Baseplate BP-1",
                "category": "base_plates",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "bp-1", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "internal_structural_detail",
                "layer_group": "connections",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.45, 0.45, 0.025]},
                "transform": {"position": [125.0, -45.0, 12.0125], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": bp_vol, "mass_kg": bp_mass, "length_m": 0.45},
                "metadata": {
                    "column_baseplate": True,
                    "piece_mark": "BP-1",
                    "thickness_mm": 25.0,
                    "width_mm": 450.0,
                    "length_mm": 450.0,
                    "bolt_count": 4,
                    "bolt_dia_mm": 20.0,
                    "hole_dia_mm": 22.0,
                    "UR_max": 0.55,
                },
            },
        ],
        "type_definitions": {
            "bolt_m20": {
                "name": "Anchor Bolt M20",
                "category": "bolts_fasteners",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M12x50-8.8",
                "structural_tier": "internal_structural_detail",
                "layer_group": "connections",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.03, 0.03, 0.08]},
                "unit_quantities": {"volume_m3": 5.6e-5, "mass_kg": 0.44, "length_m": 0.08},
                "metadata": {"catalog_id": "hw.bolt.hsfg_hex", "variant_id": "M12x50-8.8", "bolt_dia_mm": 20.0},
            }
        },
        "occurrence_patterns": [
            {
                "pattern_id": "anchor_bolts_rot",
                "type_id": "bolt_m20",
                "zone_id": "zone_00",
                "category": "bolts_fasteners",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M12x50-8.8",
                "kind": "grid",
                "count": 4,
                "base_transform": {
                    "position": [125.0, -45.0, 12.02],
                    "rotation_deg": [0.0, 0.0, 35.0],
                    "scale": [1.0, 1.0, 1.0],
                },
                "grid": {"cols": 2, "rows": 2, "pitch_x_m": 0.25, "pitch_y_m": 0.25, "centered": True},
                "metadata": {"connected_element_ids": ["col-rot-1", "bp-1"]},
            }
        ],
        "structural_layout": {"assumptions": ["SBC 220 kPa assumed"], "rule_preset": "IS_800"},
        "metadata": {"steel_governance": True},
    }

    cad_doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w2", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23),
        ],
        rooms=[
            RoomZone2D(
                entity_id="rm_1",
                room_id="r1",
                name="Hall A",
                polygon_xy=[(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)],
                area_m2=24.0,
                perimeter_m=20.0,
            )
        ],
        entities=[
            Line2D(entity_id="ln1", start=(0.0, 0.0), end=(6.0, 4.0)),
            Dimension2D(entity_id="dim1", p1=(0.0, 0.0), p2=(6.0, 0.0), offset_m=-0.7, associated_entity_ids=["w1"]),
        ],
    )
    return doc, cad_doc


def test_all_12_reconciliation_checks_pass_on_rotated_mirrored_offset_assembly() -> None:
    doc, cad_doc = _build_rotated_mirrored_offset_steel_and_rcc_doc()
    report = run_artifact_reconciliation(
        doc,
        project_id=42,
        scenario_id=7,
        revision_id=19,
        revision_number=3,
        project_name="Rotated Mirrored Offset Plant",
        readiness_state="COMPUTATIONALLY_VERIFIED",
        compliance_claim_allowed=False,
        cad_doc=cad_doc,
    )

    assert report.total_checks == 12
    assert len(report.checks) == 12
    assert report.failed_count == 0, [c.model_dump() for c in report.checks if c.status == "FAIL"]
    assert report.passed is True
    assert report.preliminary_watermark_verified is True

    by_num = {c.check_number: c for c in report.checks}
    # Check 1: GLB reopen & EXT_mesh_gpu_instancing parity under rotation + mirror + offset
    assert by_num[1].status == "PASS"
    assert by_num[1].details["has_ext_mesh_gpu_instancing"] is True
    assert by_num[1].details["reopened_count"] == 8
    assert by_num[1].max_pos_delta_m <= POS_TOL_3D_M
    assert by_num[1].max_rot_delta_deg <= ROT_TOL_DEG

    # Check 3: IFC4X3 schema & placements
    assert by_num[3].status == "PASS"
    assert by_num[3].details["schema"].startswith("IFC4X3")

    # Check 4: 2D & 3D DXF $INSUNITS & geometry
    assert by_num[4].status == "PASS"
    assert by_num[4].details["insunits_2d"] == 6
    assert by_num[4].details["insunits_3d"] == 6

    # Check 5: DWG explicit SKIPPED_NO_BINARY when external binary is absent (never silently passes)
    assert by_num[5].status in ("PASS", "SKIPPED_NO_BINARY")
    if by_num[5].status == "SKIPPED_NO_BINARY":
        assert any(r.format_name == "dwg" and r.status == "SKIPPED_NO_BINARY" for r in report.untested_readers)

    # Check 6: PDF report & sheet reopen
    assert by_num[6].status == "PASS"
    assert by_num[6].details["sha256_verified"] is True

    # Check 7: DSTV .nc1 mass <= 0.5% & Gate 1 lock
    assert by_num[7].status == "PASS"
    assert by_num[7].details["gate1_lock_enforced"] is True
    assert by_num[7].details["hole_parity_passed"] is True

    # Check 8, 9, 10, 11, 12
    for num in (8, 9, 10, 11, 12):
        assert by_num[num].status == "PASS"
    assert by_num[9].max_pos_delta_m <= POS_TOL_3D_M
    assert by_num[10].max_pos_delta_m <= POS_TOL_3D_M
    assert by_num[11].details["quantities_bit_identical"] is True
    assert len(report.intentional_simplifications) >= 1
    assert len(report.owner_summary_limitations) >= 1
    assert len(report.engineer_dossier_limitations) >= 1


def test_reconciliation_fails_closed_on_tampered_dxf_units_or_missing_glb_occurrence() -> None:
    doc, cad_doc = _build_rotated_mirrored_offset_steel_and_rcc_doc()
    # Tamper GLB by omitting the anchor bolt pattern
    partial_doc = deepcopy(doc)
    partial_doc["occurrence_patterns"] = []
    tampered_glb = generate_glb(document_to_geometry_spec(partial_doc), quality="final")

    bad_dxf = b"0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1015\n9\n$INSUNITS\n70\n1\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"
    report = run_artifact_reconciliation(
        doc,
        cad_doc=cad_doc,
        glb_bytes=tampered_glb,
        dxf_3d_bytes=bad_dxf,
    )
    by_num = {c.check_number: c for c in report.checks}
    assert report.passed is False
    assert by_num[1].status == "FAIL"
    assert any("GLB_OCCURRENCES_OMITTED" in code for code in by_num[1].error_codes)
    assert by_num[4].status == "FAIL"
    assert any("DXF3D_INSUNITS_MISMATCH" in code for code in by_num[4].error_codes)
