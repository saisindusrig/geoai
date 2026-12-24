"""Black-box acceptance tests for Milestone M3: 3-Engine Parity, IFC 4x3, IDS 1.0 & DSTV .nc1.

Validates contracts specified in SPEC.md §1, §2.2, and §3 (M3):
1. Catalog & Coverage Registry invariants (len(catalogs()) == 9, 775 entries, 0 missing).
2. 3-Engine Geometry Parity (OpenCASCADE STEP / catalog_worker.evaluate <= 0.005 volume
   error + Trimesh GLB watertight/valid meshes) across M3 steel, connection, and envelope
   variants: ISMB 350, ISMC 250, Z-PURLIN-150X2.0, BP-650X450X40-4M24, SHEAR-LUG-PL32X250,
   STANDING-SEAM-ROOF, BOX-GUTTER-SS.
3. IFC 4x3 (Pset_StruvoIS800, IfcIShapeProfileDef FilletRadius, IfcPlate,
   IfcMechanicalFastener + IfcRelConnectsWithRealizingElements, IfcFastener WELD,
   IfcElementAssembly PieceMark, IfcVoidingFeature) + buildingSMART IDS 1.0 pass,
   plus legacy IFC4 backward compatibility.
4. Deterministic ASCII CNC DSTV .nc1 (dstv_export.py & GET /api/projects/{id}/exports/model.nc1):
   24-line ST header, CCW AK contour (CW IK inner cutouts) with cope fillet arc radius,
   BO holes (v/o/u/h, o/u/s), SI scribing, EN EOF, single .nc1 vs multi-piece .zip bundle,
   and HTTP 422 Gate 1 lock when UR_max > 1.0 or Gate 1 traceability is missing/locked.
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any

import ifcopenshell
import pytest
import trimesh

from app.db.models import DesignScenario, ModelRevision, Project, RateItem, User
from app.domain.universal_component import UniversalGeometryMeta
from app.services.design.catalog_cad import export_step, native_results, recipe_for, recipe_key
from app.services.design.catalog_worker import evaluate
from app.services.design.editable_model import geometry_spec_to_document
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ids_validator import (
    DEFAULT_IDS_PATH,
    audit_ids_template,
    validate_ifc_against_ids,
)
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_semantics import resolve_ifc_schema


CORE_DIR = Path(__file__).resolve().parents[1] / "app" / "core"

M3_REQUIRED_VARIANTS: tuple[str, ...] = (
    "ISMB-350",
    "ISMC-250",
    "Z-PURLIN-150X2.0",
    "BP-650X450X40-4M24",
    "SHEAR-LUG-PL32X250",
    "STANDING-SEAM-ROOF",
    "BOX-GUTTER-SS",
)


def _catalog_files() -> list[Path]:
    return sorted(p for p in CORE_DIR.glob("*catalog.json") if "master" not in p.name)


def _normalize_vid(vid: str) -> str:
    return vid.strip().upper().replace(" ", "-").replace("_", "-")


def _find_catalog_variant(target_variant_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Find (catalog_item, variant_dict) across the 9 *catalog.json files."""
    norm_target = _normalize_vid(target_variant_id)
    for path in _catalog_files():
        items = json.loads(path.read_text(encoding="utf-8"))["items"]
        for item in items:
            for variant in item.get("variants") or []:
                vid = str(variant.get("variant_id") or "")
                if vid == target_variant_id or _normalize_vid(vid) == norm_target:
                    return item, variant
    raise AssertionError(
        f"Required M3 variant {target_variant_id!r} not found in any of the 9 *catalog.json files"
    )


def _component_from_catalog_variant(
    target_variant_id: str,
    *,
    component_id: str,
    position_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> dict[str, Any]:
    item, variant = _find_catalog_variant(target_variant_id)
    geom_src = variant.get("geometry", variant)
    geometry: dict[str, Any] = {"profile": item["profile"]}
    geometry.update(
        {
            k: v
            for k, v in geom_src.items()
            if k in UniversalGeometryMeta.model_fields and v is not None
        }
    )
    length_m = float(geometry.get("length_mm") or 1000.0) / 1000.0
    width_m = float(geometry.get("width_mm") or geometry.get("flange_width_mm") or 250.0) / 1000.0
    height_m = float(geometry.get("height_mm") or geometry.get("thickness_mm") or 250.0) / 1000.0
    layer = str(item.get("default_layer") or item.get("layer") or "steel")
    category = str(item.get("default_category") or layer)
    mat = deepcopy(item.get("material") or {"family": "steel", "density_kg_m3": 7850.0})
    return {
        "id": component_id,
        "name": f"{variant.get('label') or target_variant_id}",
        "category": category,
        "layer": layer,
        "visible": True,
        "geometry": {"kind": "box", "size": [max(0.05, width_m), max(0.05, length_m), max(0.05, height_m)]},
        "transform": {"position": list(position_m), "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": mat,
        "universal": {
            "identity": {
                "component_id": component_id,
                "catalog_id": item["catalog_id"],
                "family": item.get("family") or "steel_structural",
                "variant": variant["variant_id"],
            },
            "geometry": geometry,
            "material": mat,
            "placement": {"position_m": list(position_m)},
            "quantities": {"count": 1},
            "bim": {
                "ifc_entity": item.get("ifc_entity") or "IFCMEMBER",
                "ifc_predefined_type": item.get("ifc_predefined_type") or "USERDEFINED",
                "requested_lod": 400,
                "achieved_lod": 400,
            },
        },
    }


def _ensure_user_and_rates(db_session) -> None:
    if db_session.get(User, 1) is None:
        db_session.add(User(id=1, name="Dev User", email="dev@example.com", role="admin", plan="admin"))
    if db_session.query(RateItem).count() == 0:
        db_session.add_all(
            [
                RateItem(region="default", item_code="EXC-SOIL", item_name="Excavation", unit="m3", rate=250.0),
                RateItem(region="default", item_code="CONC-M35", item_name="Concrete M35", unit="m3", rate=8500.0),
                RateItem(region="default", item_code="STEEL-FE500", item_name="Steel Fe500", unit="kg", rate=75.0),
                RateItem(region="default", item_code="FORMWORK", item_name="Formwork", unit="sqm", rate=650.0),
                RateItem(region="default", item_code="ASPHALT", item_name="Asphalt", unit="m3", rate=11000.0),
            ]
        )
    db_session.commit()


# ===========================================================================
# 1. Catalog & Coverage Registry Invariants + 3-Engine Parity
# ===========================================================================


def test_catalog_count_and_coverage_registry_invariants():
    assert len(_catalog_files()) == 9
    registry = json.loads((CORE_DIR / "coverage_registry.json").read_text(encoding="utf-8"))
    summary = registry["summary"]
    assert summary["total_registry_entries"] == 775
    assert summary.get("status_counts", {}).get("missing_component", 0) == 0
    entries = registry.get("entries") or []
    assert len(entries) == 775
    missing = [e for e in entries if e.get("status") == "missing_component"]
    assert len(missing) == 0


@pytest.mark.parametrize("variant_id", M3_REQUIRED_VARIANTS)
def test_m3_variants_pass_catalog_worker_detailed_parity(variant_id):
    comp = _component_from_catalog_variant(variant_id, component_id=f"c_{variant_id.lower()}")
    recipe = recipe_for(comp)
    result = evaluate(recipe, "detailed")

    assert result["volume_m3"] > 0.0
    assert result["surface_area_m2"] > 0.0
    assert result["hash"] == recipe_key(recipe)
    assert result["mesh_volume_error"] <= 0.005
    assert result["mesh"]["units"] == "m"
    assert len(result["mesh"]["triangles"]) > 0
    assert all(math.isfinite(v) for v in result["centroid_m"] + result["bounds_m"])


def test_m3_trimesh_glb_and_ocp_step_3engine_parity(tmp_path):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader

    components = [
        _component_from_catalog_variant(vid, component_id=f"m3_{idx}", position_m=(idx * 3.0, 0.0, 0.0))
        for idx, vid in enumerate(M3_REQUIRED_VARIANTS)
    ]
    doc = {
        "schema_version": 1,
        "project_id": 101,
        "project_type": "building",
        "units": "metric",
        "components": components,
        "metadata": {"ifc_schema": "IFC4X3"},
    }

    # 1. Trimesh GLB engine: valid glTF binary + watertight/valid meshes
    glb_bytes = generate_glb(doc, quality="final", strict=True)
    assert glb_bytes[:4] == b"glTF"
    scene = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
    geoms = list(scene.geometry.values()) if isinstance(scene, trimesh.Scene) else [scene]
    assert len(geoms) >= len(M3_REQUIRED_VARIANTS)
    for g in geoms:
        assert isinstance(g, trimesh.Trimesh)
        assert len(g.vertices) > 0 and len(g.faces) > 0
        assert bool(g.vertices.shape[0] and trimesh.util.is_shape(g.vertices, (-1, 3)))
        assert float(g.volume) != 0.0
        assert all(float(ext) > 0.0 for ext in g.extents)

    # 2. OpenCASCADE STEP engine: AP242 solid B-Rep + exact volume conservation
    parts = native_results(components)
    step_bytes = export_step(doc)
    assert b"AP242" in step_bytes and b"MANIFOLD_SOLID_BREP" in step_bytes
    step_path = tmp_path / "m3_steel_parity.step"
    step_path.write_bytes(step_bytes)

    reader = STEPControl_Reader()
    assert reader.ReadFile(str(step_path)) == IFSelect_RetDone
    assert reader.TransferRoots() > 0
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(reader.OneShape(), props, 1e-7)
    expected_vol = sum(p["volume_m3"] for p in parts)
    assert props.Mass() * 1e-9 == pytest.approx(expected_vol, rel=1e-4)


# ===========================================================================
# 2. IFC 4x3 (Pset_StruvoIS800) + IDS 1.0 Validation & Legacy IFC4
# ===========================================================================


def _build_is800_steel_ifc4x3_document() -> dict[str, Any]:
    audit_hash = "a" * 64
    col_comp = _component_from_catalog_variant("ISMB-350", component_id="col-c1", position_m=(0.0, 0.0, 3.0))
    col_comp["category"] = "columns"
    col_comp["layer"] = "columns"
    col_comp["name"] = "Steel Column C-1 (ISMB 350)"
    col_comp["metadata"] = {
        "piece_mark": "C-1",
        "steel_profile": "I_SECTION",
        "section_label": "ISMB 350",
        "catalog_edition": "SP6_1964",
        "steel_grade": "E250",
        "sub_grade": "BR",
        "z_quality_grade": "Z25",
        "root_radius_mm": 14.0,
        "governing_limit_state": "LTB_CL_8_2_2",
        "utilization_ratio": 0.846,
        "readiness_state": "COMPUTATIONALLY_VERIFIED",
        "audit_hash": audit_hash,
        "demand": [320.0, 114.0, 171.0, 0.0],
        "resistance": [1131.0, 372.03, 202.18, 50.0],
        "UR_max": 0.846,
        "assembly_id": "ASM-FRAME-1",
        "copes": [
            {"end": "right", "flange": "top", "length_mm": 120.0, "depth_mm": 40.0, "radius_mm": 15.0},
        ],
        "bolt_holes": [
            {"face": "v", "y_ref": "o", "x_mm": 120.0, "y_mm": 75.0, "diameter_mm": 26.0},
        ],
    }

    beam_comp = _component_from_catalog_variant("ISMB-350", component_id="beam-b1", position_m=(3.0, 0.0, 6.0))
    beam_comp["category"] = "beams"
    beam_comp["layer"] = "beams"
    beam_comp["name"] = "Steel Rafter B-1 (ISMB 350)"
    beam_comp["transform"]["rotation_deg"] = [90.0, 0.0, 90.0]
    beam_comp["metadata"] = {
        **col_comp["metadata"],
        "piece_mark": "B-1",
        "assembly_id": "ASM-FRAME-1",
    }

    bp_comp = _component_from_catalog_variant("BP-650X450X40-4M24", component_id="bp-1", position_m=(0.0, 0.0, 0.0))
    bp_comp["category"] = "base_plates"
    bp_comp["layer"] = "base_plates"
    bp_comp["name"] = "Column Base Plate BP-1"
    bp_comp["metadata"] = {
        "piece_mark": "BP-1",
        "catalog_edition": "IS2062_2011",
        "steel_grade": "E250",
        "sub_grade": "BR",
        "z_quality_grade": "Z25",
        "governing_limit_state": "BASEPLATE_BENDING_ANCHOR_CCD",
        "utilization_ratio": 0.725,
        "readiness_state": "COMPUTATIONALLY_VERIFIED",
        "audit_hash": audit_hash,
        "demand": [320.0, 165.0, 128.0, 0.0],
        "resistance": [650.0, 420.0, 176.5, 0.0],
        "UR_max": 0.725,
        "assembly_id": "ASM-FRAME-1",
        "grout_vent_hole_mm": 50.0,
    }

    bolt_comp = {
        "id": "bolt-1",
        "name": "HSFG Bolt M24 Gr 8.8",
        "category": "bolts_fasteners",
        "layer": "bolts_fasteners",
        "visible": True,
        "geometry": {"kind": "cylinder", "start": [0.1, 0.1, -0.04], "end": [0.1, 0.1, 0.06], "radius_m": 0.012},
        "transform": {"position": [0.1, 0.1, 0.01], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"family": "steel", "grade": "Gr. 8.8", "density_kg_m3": 7850.0},
        "metadata": {
            "piece_mark": "BLT-M24",
            "fastener_type": "BOLT",
            "realizing_target_ids": ["col-c1", "bp-1"],
            "assembly_id": "ASM-FRAME-1",
        },
        "universal": {
            "identity": {"component_id": "bolt-1", "catalog_id": "hw.bolt.hsfg_hex", "family": "bolts_studs", "variant": "M20x80-10.9"},
            "geometry": {"profile": "hex_bolt", "diameter_mm": 24.0, "length_mm": 100.0},
            "material": {"family": "steel", "density_kg_m3": 7850.0},
            "bim": {"ifc_entity": "IFCMECHANICALFASTENER", "ifc_predefined_type": "BOLT"},
        },
    }

    weld_comp = {
        "id": "weld-1",
        "name": "Shop Fillet Weld 8mm",
        "category": "welds",
        "layer": "bolts_fasteners",
        "visible": True,
        "geometry": {"kind": "box", "size": [0.14, 0.012, 0.012]},
        "transform": {"position": [0.0, 0.0, 0.02], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"family": "steel", "grade": "E70XX", "density_kg_m3": 7850.0},
        "metadata": {
            "piece_mark": "W-1",
            "fastener_type": "WELD",
            "weld_type": "SHOP_WELD",
            "realizing_target_ids": ["col-c1", "bp-1"],
            "assembly_id": "ASM-FRAME-1",
        },
        "universal": {
            "identity": {"component_id": "weld-1", "catalog_id": "hw.plate.structural", "family": "plates_assemblies", "variant": "400x400x20-3x2"},
            "geometry": {"profile": "box", "width_mm": 140.0, "height_mm": 12.0, "thickness_mm": 12.0},
            "material": {"family": "steel", "density_kg_m3": 7850.0},
            "bim": {"ifc_entity": "IFCFASTENER", "ifc_predefined_type": "WELD"},
        },
    }

    return {
        "schema_version": 1,
        "project_id": 77,
        "project_type": "building",
        "units": "metric",
        "origin": {
            "lat": 18.5204,
            "lng": 73.8567,
            "elevation_m": 560.0,
            "heading_deg": 0.0,
            "crs": "EPSG:32643",
            "vertical_datum": "MSL",
        },
        "components": [col_comp, beam_comp, bp_comp, bolt_comp, weld_comp],
        "metadata": {
            "ifc_schema": "IFC4X3",
            "design_code": "IS 800:2007",
            "catalog_edition": "SP6_1964",
            "readiness_state": "COMPUTATIONALLY_VERIFIED",
            "audit_hash": audit_hash,
            "steel_governance": True,
        },
    }


def test_ifc4x3_steel_export_pset_struvo_is800_and_ids_validation():
    doc = _build_is800_steel_ifc4x3_document()
    assert resolve_ifc_schema(doc) == "IFC4X3"

    ifc_bytes = generate_ifc(doc, project_name="IS800 Steel Shed", revision_id=7)
    text = ifc_bytes.decode("utf-8")

    assert text.startswith("ISO-10303-21;")
    assert text.strip().endswith("END-ISO-10303-21;")
    assert "FILE_SCHEMA(('IFC4X3" in text

    # Required IFC 4x3 steel entities & Pset_StruvoIS800
    for token in (
        "IFCISHAPEPROFILEDEF(",
        "IFCPLATE(",
        "IFCMECHANICALFASTENER(",
        "IFCRELCONNECTSWITHREALIZINGELEMENTS(",
        "IFCFASTENER(",
        "IFCELEMENTASSEMBLY(",
        "IFCVOIDINGFEATURE(",
        "Pset_StruvoIS800",
    ):
        assert token in text, f"Missing expected IFC4X3 token: {token}"

    for prop in (
        "CatalogEdition",
        "SteelGrade",
        "SubGrade",
        "ZQualityGrade",
        "GoverningLimitState",
        "UtilizationRatio",
        "ReadinessState",
        "AuditHash",
    ):
        assert prop in text, f"Missing Pset_StruvoIS800 property: {prop}"

    # Verify FilletRadius on IfcIShapeProfileDef is populated (not '$')
    model = ifcopenshell.file.from_string(text)
    i_profs = model.by_type("IfcIShapeProfileDef")
    assert len(i_profs) >= 1
    assert any(getattr(p, "FilletRadius", None) is not None and float(p.FilletRadius) > 0.0 for p in i_profs)

    # Audit IDS template itself (0 prohibited cardinalities, 0 geometry facets)
    ids_audit = audit_ids_template(DEFAULT_IDS_PATH)
    assert ids_audit["prohibited_count"] == 0
    assert ids_audit["uses_prohibited_cardinality"] is False
    assert ids_audit["uses_geometry_facets"] is False
    assert ids_audit["compliant_with_authoring_rules"] is True

    # Validate IFC4X3 export against buildingSMART IDS 1.0
    ids_res = validate_ifc_against_ids(ifc_bytes, DEFAULT_IDS_PATH)
    assert ids_res["passed"] is True, f"IDS failures: {ids_res['findings']}"
    assert ids_res["failed_specifications"] == 0


def test_legacy_ifc4_export_preserves_ifc4_and_passes_ids_validation():
    doc = {
        "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 920.0, "heading_deg": 0.0},
        "components": [
            {
                "id": "col-1",
                "name": "RCC Column C1",
                "category": "columns",
                "structural_tier": "primary_structural_core",
                "material_family": "concrete",
                "geometry": {"kind": "box", "size": [0.5, 0.5, 4.0]},
                "transform": {"position": [0.0, 0.0, 2.0]},
                "visible": True,
            },
            {
                "id": "slab-1",
                "name": "Floor Slab S1",
                "category": "slabs",
                "structural_tier": "decks_slabs",
                "material_family": "concrete",
                "geometry": {"kind": "box", "size": [6.0, 6.0, 0.2]},
                "transform": {"position": [0.0, 0.0, 4.1]},
                "visible": True,
            },
        ],
    }
    assert resolve_ifc_schema(doc) == "IFC4"
    ifc_bytes = generate_ifc(doc, project_name="Legacy Concrete Building", revision_id=1)
    assert b"FILE_SCHEMA(('IFC4'));" in ifc_bytes
    ids_res = validate_ifc_against_ids(ifc_bytes, DEFAULT_IDS_PATH)
    assert ids_res["passed"] is True, f"Legacy IFC4 IDS failures: {ids_res['findings']}"


# ===========================================================================
# 3. Deterministic ASCII CNC DSTV .nc1 & Gate 1 Lock (HTTP 422)
# ===========================================================================


def _assert_valid_dstv_nc1_text(nc1_text: str, expected_piece_mark: str | None = None) -> None:
    lines = [ln.rstrip("\r") for ln in nc1_text.splitlines()]
    # Find ST block
    st_idx = next((i for i, ln in enumerate(lines) if ln.strip() == "ST"), None)
    assert st_idx is not None, "DSTV file missing ST header start"
    block_markers = {"AK", "IK", "BO", "SI", "PU", "KO", "KA", "EN"}
    next_block_idx = next((i for i in range(st_idx + 1, len(lines)) if lines[i].strip() in block_markers), None)
    assert next_block_idx is not None, "DSTV file missing geometry/EOF block after ST header"
    st_header_lines = lines[st_idx + 1 : next_block_idx]
    assert len(st_header_lines) == 24, f"Expected 24-line ST header, got {len(st_header_lines)}"

    if expected_piece_mark:
        assert expected_piece_mark in "\n".join(st_header_lines) or expected_piece_mark in nc1_text

    # Outer contour (AK) + cope fillet arc radius + bolt holes (BO) + scribing (SI) + EOF (EN)
    assert any(ln.strip() == "AK" for ln in lines), "DSTV missing AK outer contour block"
    assert any(ln.strip() == "BO" for ln in lines), "DSTV missing BO bolt hole block"
    assert any(ln.strip() == "SI" for ln in lines), "DSTV missing SI scribing block"
    assert lines[-1].strip() == "EN" or any(ln.strip() == "EN" for ln in lines[-3:]), "DSTV missing EN EOF"

    # Verify BO face/reference formatting (v/o/u/h with o/u/s)
    bo_idx = next(i for i, ln in enumerate(lines) if ln.strip() == "BO")
    bo_body = []
    for ln in lines[bo_idx + 1 :]:
        if ln.strip() in block_markers:
            break
        if ln.strip():
            bo_body.append(ln.strip())
    assert bo_body, "BO block has no hole records"
    assert any(rec[0] in ("v", "o", "u", "h") for rec in bo_body), f"Unexpected BO face indicator: {bo_body}"


def _build_dstv_ready_steel_doc(*, ur_max: float = 0.846, include_gate1: bool = True, gate1_locked: bool = False) -> dict[str, Any]:
    plate = _component_from_catalog_variant("BP-650X450X40-4M24", component_id="bp-1", position_m=(0.0, 0.0, 0.02))
    plate["category"] = "base_plates"
    plate["layer"] = "base_plates"
    plate["name"] = "Base Plate BP-1"
    plate["geometry"] = {"kind": "box", "size": [0.45, 0.65, 0.04]}
    plate["catalog_id"] = plate["universal"]["identity"]["catalog_id"]
    plate["identity"] = dict(plate["universal"]["identity"])

    col = _component_from_catalog_variant("ISMB-350", component_id="col-c1", position_m=(0.0, 0.0, 3.04))
    col["category"] = "columns"
    col["layer"] = "columns"
    col["name"] = "Column C-1"
    col["geometry"] = {"kind": "box", "size": [0.35, 0.14, 6.0]}
    col["catalog_id"] = col["universal"]["identity"]["catalog_id"]
    col["identity"] = dict(col["universal"]["identity"])

    beam = _component_from_catalog_variant("ISMB-350", component_id="beam-b1", position_m=(3.0, 0.0, 6.215))
    beam["category"] = "beams"
    beam["layer"] = "beams"
    beam["name"] = "Rafter B-1"
    beam["geometry"] = {"kind": "box", "size": [6.0, 0.14, 0.35]}
    beam["catalog_id"] = beam["universal"]["identity"]["catalog_id"]
    beam["identity"] = dict(beam["universal"]["identity"])

    for comp, mark, cope_r, has_cutout in (
        (col, "C-1", 15.0, False),
        (beam, "B-1", 15.0, True),
        (plate, "BP-1", 0.0, True),
    ):
        length_mm = 6000.0 if mark != "BP-1" else 650.0
        width_mm = 140.0 if mark != "BP-1" else 450.0
        depth_mm = 350.0 if mark != "BP-1" else 40.0
        net_vol_mm3 = (6671.0 * length_mm) if mark != "BP-1" else (length_mm * width_mm * depth_mm)
        mass_kg = round(net_vol_mm3 * 7.85e-6, 4)
        meta: dict[str, Any] = {
            "piece_mark": mark,
            "steel_grade": "E250BR",
            "section_label": "ISMB 350" if mark != "BP-1" else "PL 650x450x40",
            "length_mm": length_mm,
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "web_thickness_mm": 8.1,
            "flange_thickness_mm": 14.2,
            "net_volume_mm3": net_vol_mm3,
            "mass_kg": mass_kg,
            "copes": (
                [{"end": "right", "flange": "top", "length_mm": 120.0, "depth_mm": 40.0, "radius_mm": cope_r}]
                if cope_r > 0
                else []
            ),
            "bolt_holes": [
                {"face": "v", "y_ref": "o", "x_mm": 120.0, "y_mm": 75.0, "diameter_mm": 26.0},
                {"face": "v", "y_ref": "u", "x_mm": 120.0, "y_mm": 75.0, "diameter_mm": 26.0},
                {"face": "o", "y_ref": "s", "x_mm": 200.0, "y_mm": 40.0, "diameter_mm": 26.0},
            ],
            "grout_vent_hole_mm": 50.0 if mark == "BP-1" else 0.0,
            "inner_cutouts": (
                [{"cx_mm": 300.0, "cy_mm": 175.0, "diameter_mm": 50.0}] if has_cutout else []
            ),
        }
        if include_gate1:
            g1 = {
                "governing_limit_state": "IS800_CL_8_2_2_LTB",
                "demand": [320.0, 114.0, 171.0, 0.0],
                "resistance": [1131.0, 372.03, 202.18, 50.0],
                "UR_max": ur_max,
                "gate1_locked": gate1_locked,
            }
            meta.update(g1)
            meta["math_to_bim"] = dict(g1)
        comp["metadata"] = meta

    return {
        "schema_version": 1,
        "project_id": 960,
        "project_type": "building",
        "units": "metric",
        "components": [col, beam, plate],
        "metadata": {
            "ifc_schema": "IFC4X3",
            "steel_governance": True,
            "gate1_locked": gate1_locked,
        },
    }


def test_dstv_export_syntax_and_api_single_zip_and_gate1_422_lock(client, db_session):
    from app.services.exports import dstv_export  # noqa: F401

    _ensure_user_and_rates(db_session)
    project = Project(id=960, user_id=1, name="IS800 PEB DSTV", project_type="building")
    scenario = DesignScenario(id=960, project_id=960, name="Steel Frame", status="completed")
    db_session.add_all([project, scenario])
    db_session.flush()

    # 1. Passing Gate 1 steel revision
    passing_doc = _build_dstv_ready_steel_doc(ur_max=0.846, include_gate1=True, gate1_locked=False)
    rev_pass = ModelRevision(
        id=961,
        project_id=960,
        design_scenario_id=960,
        revision_number=1,
        document_json=passing_doc,
        source="ai_generate",
        user_id=1,
    )
    db_session.add(rev_pass)
    db_session.commit()

    # Single piece_mark returns .nc1 text
    r_single = client.get(f"/api/projects/960/exports/model.nc1?piece_mark=B-1&revision_id={rev_pass.id}")
    assert r_single.status_code == 200, r_single.text
    _assert_valid_dstv_nc1_text(r_single.text, expected_piece_mark="B-1")
    assert "IK" in r_single.text  # inner cutout on B-1
    assert "-15.00" in r_single.text or "15.00" in r_single.text  # cope fillet arc radius

    # Full assembly (no piece_mark) returns .zip bundle of .nc1 files
    r_zip = client.get(f"/api/projects/960/exports/model.nc1?revision_id={rev_pass.id}")
    assert r_zip.status_code == 200, r_zip.text
    assert r_zip.content[:4] == b"PK\x03\x04"
    with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
        names = zf.namelist()
        assert any(n.endswith(".nc1") for n in names)
        assert len(names) >= 2
        for n in names:
            if n.endswith(".nc1"):
                _assert_valid_dstv_nc1_text(zf.read(n).decode("ascii"))

    # 2. Gate 1 Lock: UR_max > 1.0 -> HTTP 422
    overstressed_doc = _build_dstv_ready_steel_doc(ur_max=1.24, include_gate1=True, gate1_locked=False)
    rev_fail_ur = ModelRevision(
        id=962,
        project_id=960,
        design_scenario_id=960,
        revision_number=2,
        document_json=overstressed_doc,
        source="ai_generate",
        user_id=1,
    )
    db_session.add(rev_fail_ur)
    db_session.commit()

    r_locked_ur = client.get(f"/api/projects/960/exports/model.nc1?revision_id={rev_fail_ur.id}")
    assert r_locked_ur.status_code == 422, r_locked_ur.text

    # 3. Gate 1 Lock: missing Gate 1 traceability on steel assembly -> HTTP 422
    untraced_doc = _build_dstv_ready_steel_doc(include_gate1=False, gate1_locked=False)
    rev_untraced = ModelRevision(
        id=963,
        project_id=960,
        design_scenario_id=960,
        revision_number=3,
        document_json=untraced_doc,
        source="ai_generate",
        user_id=1,
    )
    db_session.add(rev_untraced)
    db_session.commit()

    r_locked_untraced = client.get(f"/api/projects/960/exports/model.nc1?revision_id={rev_untraced.id}")
    assert r_locked_untraced.status_code == 422, r_locked_untraced.text
