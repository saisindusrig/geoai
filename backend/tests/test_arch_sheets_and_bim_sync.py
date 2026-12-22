"""Wave 4 tests: ISO Sheet Publishing, DXF Blocks, F10 Curved Walls, F7/F11/F12 BIM Sync & F3 OpenBIM IFC."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import zipfile

import ezdxf
import pytest

from app.core.project_access import upsert_project_member
from app.core.security import create_access_token
from app.db.models import (
    CadSheetPublication,
    DesignScenario,
    EngineeringAnalysis,
    GeneratedFile,
    ModelPlacement,
    ModelRevision,
    Project,
    ProjectHead,
    QuantityEstimate,
    User,
)
from app.services.cad_kernel.models import (
    Arc2D,
    BSpline2D,
    CadDocumentV1,
    CadSheetSpec,
    CadXrefSpec,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    Leader2D,
    Opening2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    Wall2D,
)
from app.services.cad_kernel.plot_styles import register_reportlab_cad_font
from app.services.design import arch_dxf_blocks, arch_sheet_publisher
from app.services.design.arch_catalog import build_arch_component
from app.services.design.arch_sheet_generator import arch_spatial_to_cad_document, publish_arch_drawing_set_bundle
from app.services.design.arch_spatial_engine import SpatialProgramSpec, generate_arch_spatial_model
from app.services.design.structural_catalog import build_structural_component
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_plan_to_cad2d, parse_ifc_to_components, parse_ifc_to_glb
from app.services.governance.multidiscipline_verifiers import ArchitectureIndependentVerifier


def _auth_hdr(user_id: int) -> dict[str, str]:
    tok = create_access_token(user_id)
    return {"Authorization": f"Bearer {tok}"}


def _seed_user_and_project(db_session, *, user_id: int = 1, project_type: str = "unclassified"):
    user = db_session.get(User, user_id)
    if user is None:
        user = User(id=user_id, name=f"User {user_id}", email=f"w4_u{user_id}@test.local", role="admin" if user_id == 1 else "user", plan="admin" if user_id == 1 else "free")
        db_session.add(user)
    editor = db_session.get(User, 2)
    if editor is None:
        editor = User(id=2, name="Arch Editor", email="w4_u2@test.local", role="user", plan="free")
        db_session.add(editor)
    db_session.flush()

    proj = Project(
        user_id=user.id,
        name="Wave 4 Architectural BIM Project",
        project_type=project_type,
    )
    db_session.add(proj)
    db_session.flush()
    upsert_project_member(db_session, proj, user.id, "owner", ["architecture", "structural"])
    upsert_project_member(db_session, proj, editor.id, "editor", ["architecture"])
    scen = DesignScenario(project_id=proj.id, name="Baseline")
    db_session.add(scen)
    db_session.commit()
    return user, editor, proj, scen


def _rich_cad_document() -> CadDocumentV1:
    w_s = Wall2D(entity_id="w_south", start=(0.0, 0.0), end=(10.0, 0.0), thickness_m=0.23, height_m=3.2, is_exterior=True)
    w_e = Wall2D(entity_id="w_east", start=(10.0, 0.0), end=(10.0, 8.0), thickness_m=0.23, height_m=3.2, is_exterior=True)
    w_n = Wall2D(entity_id="w_north", start=(10.0, 8.0), end=(0.0, 8.0), thickness_m=0.23, height_m=3.2, is_exterior=True)
    w_w = Wall2D(entity_id="w_west", start=(0.0, 8.0), end=(0.0, 0.0), thickness_m=0.23, height_m=3.2, is_exterior=True)
    w_int = Wall2D(entity_id="w_int", start=(5.0, 0.0), end=(5.0, 8.0), thickness_m=0.125, height_m=3.2, is_exterior=False)

    d1 = Opening2D(entity_id="d_entry", opening_kind="door", host_wall_id="w_south", offset_m=-2.0, width_m=1.0, height_m=2.1, tag="D01")
    win1 = Opening2D(entity_id="win_1", opening_kind="window", host_wall_id="w_north", offset_m=0.0, width_m=1.5, height_m=1.2, sill_height_m=0.9, tag="W01")

    rm1 = RoomZone2D(
        entity_id="rm_1",
        room_id="rm_1",
        name="Studio West",
        zone_type="office",
        polygon_xy=[(0.0, 0.0), (5.0, 0.0), (5.0, 8.0), (0.0, 8.0)],
        area_m2=40.0,
        perimeter_m=26.0,
        ada_turning_circle_ok=True,
    )
    rm2 = RoomZone2D(
        entity_id="rm_2",
        room_id="rm_2",
        name="Studio East",
        zone_type="meeting",
        polygon_xy=[(5.0, 0.0), (10.0, 0.0), (10.0, 8.0), (5.0, 8.0)],
        area_m2=40.0,
        perimeter_m=26.0,
        ada_turning_circle_ok=True,
    )

    entities = [
        Dimension2D(entity_id="dim_1", p1=(0.0, 0.0), p2=(10.0, 0.0), offset_m=-1.2, override_text="10000"),
        Hatch2D(
            entity_id="hatch_1",
            outer_loop=[(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)],
            islands=[[(2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0)]],
        ),
        DetailCallout2D(entity_id="dtl_1", center=(9.5, 0.5), radius_m=1.0, callout_id="D1", target_sheet_id="A-501", target_scale="1:20"),
        SectionCutMarker2D(entity_id="sec_1", start=(-1.0, 4.0), end=(11.0, 4.0), section_label="A-A"),
        RevisionCloud2D(entity_id="rc_1", vertices=[(4.5, 1.0), (5.5, 1.0), (5.5, 3.0), (4.5, 3.0)], revision_tag="P02"),
    ]
    sheets = [
        CadSheetSpec(
            sheet_id="A-101",
            title="Ground Floor Plan",
            view_kind="plan",
            paper_size="A3",
            orientation="landscape",
            scale_label="1:100",
            plot_style="monochrome.ctb",
            suitability_code="S1",
            cde_state="Shared",
            readiness_state="DETAILED",
            title_block={"project_name": "Kaveri Hub", "drawn_by": "StruvoCivil AI", "revision": "P02"},
        ),
        CadSheetSpec(
            sheet_id="A-501",
            title="Wall & Sill Detail",
            view_kind="detail",
            paper_size="A4",
            orientation="portrait",
            scale_label="1:20",
            plot_style="presentation-color.ctb",
            suitability_code="S2",
            cde_state="Shared",
            readiness_state="COMPUTATIONALLY_VERIFIED",
        ),
    ]
    return CadDocumentV1(
        active_sheet_id="A-101",
        walls=[w_s, w_e, w_n, w_w, w_int],
        openings=[d1, win1],
        rooms=[rm1, rm2],
        entities=entities,
        sheets=sheets,
        xrefs=[CadXrefSpec(xref_id="SITE-SURVEY", mode="overlay", source_ref_id="site-01")],
    )


# ---------------------------------------------------------------------------
# 1. ISO 13567 DXF Blocks, ATTDEFs, _ARCHTICK & Hatch Island Loops
# ---------------------------------------------------------------------------


def test_arch_dxf_blocks_iso13567_attdefs_archtick_and_island_hatch():
    dxf_doc = ezdxf.new("R2000")
    msp = dxf_doc.modelspace()
    layers = arch_dxf_blocks.ensure_iso_13567_layers(dxf_doc)

    for required in (
        "A-WALL-FULL",
        "A-WALL-INTR",
        "A-DOOR",
        "A-WIND",
        "A-ANNO-DIMS",
        "A-ANNO-TEXT",
        "A-ANNO-TTLB",
        "A-AREA-ROOM",
        "A-GRID",
        "A-REVCLOUD",
        "A-MARKUP",
        "A-SECT-LINE",
        "A-DETL-CALL",
        "A-XREF",
    ):
        assert required in layers
        assert required in dxf_doc.layers

    door_ins = arch_dxf_blocks.insert_door_block(msp, dxf_doc, position=(2.0, 0.0), width_m=0.90, tag="D01", fire_rating="FD60")
    win_ins = arch_dxf_blocks.insert_window_block(msp, dxf_doc, position=(5.0, 8.0), width_m=1.50, tag="W01")
    wc_ins = arch_dxf_blocks.insert_plumbing_fixture_block(msp, dxf_doc, position=(8.0, 7.0), fixture_type="wc", tag="WC-1")
    na_ins = arch_dxf_blocks.insert_north_arrow(msp, dxf_doc, position=(12.0, 9.0))
    _, sh1, sh2 = arch_dxf_blocks.add_section_cut_marker(msp, dxf_doc, (-1.0, 4.0), (11.0, 4.0), section_id="A", sheet_ref="A-301")
    _, _, dtl_ins = arch_dxf_blocks.add_detail_callout(msp, dxf_doc, center=(9.5, 0.5), detail_id="D1", sheet_ref="A-501", scale_label="1:20")
    dim = arch_dxf_blocks.add_arch_dimension(msp, dxf_doc, (0.0, 0.0), (10.0, 0.0), offset_m=-1.0)
    hatch = arch_dxf_blocks.add_hatch_with_islands(
        msp,
        [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)],
        [[(2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0)]],
    )

    assert "_ARCHTICK" in dxf_doc.blocks
    assert "STRUVO_ARCH" in dxf_doc.dimstyles
    assert dim.dimension.dxf.dimstyle == "STRUVO_ARCH"
    assert door_ins.get_attrib_text("DOOR_TAG") == "D01"
    assert door_ins.get_attrib_text("FIRE_RATING") == "FD60"
    assert win_ins.get_attrib_text("WINDOW_TAG") == "W01"
    assert wc_ins.get_attrib_text("FIXTURE_TAG") == "WC-1"
    assert na_ins.get_attrib_text("NORTH_LABEL") == "N"
    assert sh1.get_attrib_text("SECT_ID") == "A"
    assert sh2.get_attrib_text("SHEET_REF") == "A-301"
    assert dtl_ins.get_attrib_text("SCALE_LABEL") == "1:20"
    assert len(hatch.paths) == 2


# ---------------------------------------------------------------------------
# 2. ISO 5457/7200/19650 Sheet Publisher, CTB, Font Fallback & Batch Publish
# ---------------------------------------------------------------------------


def test_arch_sheet_publisher_iso_standards_ctb_font_fallback_and_batch_zip(client, db_session, tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    cad_doc = _rich_cad_document()
    font_info = register_reportlab_cad_font()
    font_used = font_info["font_name"] if isinstance(font_info, dict) else str(font_info)
    assert font_used in ("Osifont", "Helvetica")

    # Never allow software/AI to auto-stamp PROFESSIONALLY_APPROVED
    bad_sheet = cad_doc.sheets[0].model_copy(update={"readiness_state": "PROFESSIONALLY_APPROVED"})
    with pytest.raises(ValueError, match="PROFESSIONALLY_APPROVED"):
        arch_sheet_publisher.render_sheet_pdf_bytes(cad_doc, bad_sheet, "monochrome.ctb")

    for ctb in ("monochrome.ctb", "grayscale.ctb", "xref-screened-50.ctb", "presentation-color.ctb"):
        for size in ("A0", "A3", "A4"):
            sh = cad_doc.sheets[0].model_copy(update={"paper_size": size, "plot_style": ctb})
            pdf_bytes = arch_sheet_publisher.render_sheet_pdf_bytes(cad_doc, sh, ctb, project_name="Kaveri Hub")
            assert pdf_bytes.startswith(b"%PDF-")
            assert len(pdf_bytes) > 800

    svg_bytes = arch_sheet_publisher.render_sheet_svg_bytes(cad_doc, cad_doc.sheets[0], "presentation-color.ctb", project_name="Kaveri Hub")
    svg_text = svg_bytes.decode("utf-8")
    assert "<svg" in svg_text
    assert "ISO 19650 Shared S1" in svg_text
    assert "Kaveri Hub" in svg_text

    zip_bytes, manifest = arch_sheet_publisher.publish_sheet_batch_zip(
        cad_doc,
        project_id=77,
        project_name="Kaveri Hub",
        revision_id=3,
        journal_seq=9,
        ctb_name="monochrome.ctb",
    )
    assert manifest["project_id"] == 77
    assert len(manifest["sheets"]) == 2
    assert len(manifest["files"]) == 6
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        for entry in manifest["files"]:
            assert entry["name"] in names
            assert hashlib.sha256(zf.read(entry["name"])).hexdigest() == entry["sha256"]

    # Architectural Drawing Set helper
    spatial = generate_arch_spatial_model(SpatialProgramSpec(project_name="Studio Tower", building_width_m=24.0, building_depth_m=16.0, num_storeys=2))
    bundle = publish_arch_drawing_set_bundle(spatial, project_id=77, readiness_state="COMPUTATIONALLY_VERIFIED")
    assert bundle["manifest"]["sheets"][0]["iso_19650"]["readiness_state"] == "COMPUTATIONALLY_VERIFIED"
    assert isinstance(arch_spatial_to_cad_document(spatial), CadDocumentV1)

    # API integration: /cad2d/exports/sheet.zip?publish=true persists CadSheetPublication
    owner, _, proj, _ = _seed_user_and_project(db_session)
    hdr = _auth_hdr(owner.id)
    pub_resp = client.get(
        f"/api/v2/projects/{proj.id}/cad2d/exports/sheet.zip?publish=true&ctb=xref-screened-50.ctb",
        headers=hdr,
    )
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.headers.get("X-Struvo-Cad2D-Engine") == "ezdxf+reportlab"
    pubs = db_session.query(CadSheetPublication).filter_by(project_id=proj.id).all()
    assert len(pubs) == 1
    assert pubs[0].format == "zip"
    assert pubs[0].manifest_json.get("ctb") == "xref-screened-50.ctb"


# ---------------------------------------------------------------------------
# 3. F10 Curved Bulge Walls + F7/F11/F12 BIM Sync Preview & Commit
# ---------------------------------------------------------------------------


def test_bim_sync_curved_bulge_walls_ownership_verification_and_full_finalization(client, db_session, tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    owner, editor, proj, scen = _seed_user_and_project(db_session, project_type="unclassified")
    hdr_owner = _auth_hdr(owner.id)
    hdr_editor = _auth_hdr(editor.id)

    # Seed baseline revision 1 with a non-architecture structural column, ModelPlacement, and COMPLETED EngineeringAnalysis
    str_col = build_structural_component(
        catalog_id="str_rcc_column",
        component_id="str-col-1",
        position_m=(0.0, 0.0, 1.8),
        dimension_overrides_mm={"width_mm": 400, "depth_mm": 400, "height_mm": 3600},
    )
    str_col["metadata"]["owner_studio"] = "structural"
    str_col["metadata"]["ownership"] = {"zone_id": "grid_a1", "owner_studio": "structural", "part_id": "primary_columns"}

    rev1 = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        source="ai_generate",
        user_id=owner.id,
        document_json={
            "schema_version": 1,
            "project_id": proj.id,
            "scenario_id": scen.id,
            "project_type": "building",
            "units": "metric",
            "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 920.0, "heading_deg": 0.0},
            "components": [str_col],
            "metadata": {
                "pipeline": {
                    "parts": {
                        "grid_a1:primary_columns": {"state": "approved", "studio": "structural"},
                    }
                }
            },
        },
    )
    db_session.add(rev1)
    db_session.flush()

    head = ProjectHead(
        project_id=proj.id,
        canonical_scenario_id=scen.id,
        head_revision_id=rev1.id,
        head_etag='"rev-1-seed"',
        collaborative_mode=True,
    )
    db_session.add(head)
    db_session.add(
        ModelPlacement(
            project_id=proj.id,
            model_revision_id=rev1.id,
            anchor_latitude=12.9716,
            anchor_longitude=77.5946,
            anchor_elevation=920.0,
            anchor_heading_deg=0.0,
            anchor_vertical_reference_json={"crs_name": "EPSG:32643"},
            placement_state="VERIFIED",
        )
    )
    db_session.add(
        EngineeringAnalysis(
            project_id=proj.id,
            model_revision_id=rev1.id,
            analysis_type="SEISMIC_EQUIVALENT_STATIC",
            algorithm_version="1.0.0",
            status="COMPLETED",
            result_json={"base_shear_kn": 420.0},
            actor_user_id=owner.id,
        )
    )
    db_session.commit()

    # Draw straight + curved bulge wall + room via CAD 2D API
    doc_get = client.get(f"/api/v2/projects/{proj.id}/cad2d/document", headers=hdr_owner)
    assert doc_get.status_code == 200
    cad_etag = doc_get.json()["cad_etag"]

    cmd_resp = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/commands",
        headers={**hdr_owner, "If-Match": cad_etag},
        json={
            "commands": [
                {"op": "add_wall", "entity_id": "w_curve", "start": [2.0, 2.0], "end": [10.0, 2.0], "thickness_m": 0.23, "bulge": 0.41421356, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_east", "start": [10.0, 2.0], "end": [10.0, 0.0], "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_back", "start": [10.0, 0.0], "end": [2.0, 0.0], "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_west", "start": [2.0, 0.0], "end": [2.0, 2.0], "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_opening", "entity_id": "d_curve_1", "opening_kind": "door", "host_wall_id": "w_back", "offset_m": 0.0, "width_m": 1.0},
            ]
        },
    )
    assert cmd_resp.status_code == 200, cmd_resp.text
    cad_etag = cmd_resp.json()["cad_etag"]

    # Preview verifies F10 sagitta <= 5mm, IoU < 0.88, approved part warning, 6-gate QA & ArchitectureIndependentVerifier
    prev_resp = client.post(f"/api/v2/projects/{proj.id}/cad2d/bim-sync/preview", headers=hdr_owner)
    assert prev_resp.status_code == 200, prev_resp.text
    prev_data = prev_resp.json()
    assert prev_data["curved_wall_count"] == 1
    assert prev_data["curved_tessellated_segments"] >= 4
    assert prev_data["max_sagitta_m"] <= 0.005
    assert prev_data["max_pairwise_aabb_iou"] < 0.88
    assert prev_data["bim_qa_preview"]["passed"] is True
    assert prev_data["bim_qa_preview"]["counts"]["bim_clashes"] == 0
    assert prev_data["independent_verification"]["passed"] is True
    assert len(prev_data["independent_verification"]["deltas"]) >= 4
    assert any("approved" in w.lower() for w in prev_data["approved_part_warnings"])

    # Commit as editor (non-owner) succeeds while preserving structural approved part
    commit_resp = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
        headers={**hdr_editor, "If-Match": cad_etag},
        json={},
    )
    assert commit_resp.status_code == 200, commit_resp.text
    cdata = commit_resp.json()

    db_session.expire_all()
    refreshed_proj = db_session.get(Project, proj.id)
    assert refreshed_proj.project_type == "building"

    new_rev = db_session.get(ModelRevision, cdata["revision_id"])
    assert new_rev is not None
    comp_ids = {c["id"] for c in new_rev.document_json["components"]}
    assert "str-col-1" in comp_ids  # F11 non-architecture preserved verbatim
    assert any(cid.startswith("arch-wall-w_curve-") for cid in comp_ids)
    assert len(new_rev.document_json["walls"]) == 4
    assert len(new_rev.document_json["openings"]) == 1
    assert len(new_rev.document_json["rooms"]) >= 1
    assert len(new_rev.document_json["storeys"]) >= 1
    assert new_rev.document_json["metadata"]["studios"]["architecture"]["synced_from_cad2d"] is True

    # F7 Finalization assertions
    new_placement = db_session.query(ModelPlacement).filter_by(project_id=proj.id, model_revision_id=new_rev.id).one_or_none()
    assert new_placement is not None
    assert (new_placement.anchor_vertical_reference_json or {}).get("crs_name") == "EPSG:32643"
    assert new_placement.placement_state == "VERIFIED"

    old_analysis = db_session.query(EngineeringAnalysis).filter_by(project_id=proj.id, model_revision_id=rev1.id).first()
    assert old_analysis.status == "STALE"

    qty = db_session.query(QuantityEstimate).filter_by(model_revision_id=new_rev.id).one_or_none()
    assert qty is not None

    glb_file = db_session.query(GeneratedFile).filter_by(model_revision_id=new_rev.id, file_type="glb").one_or_none()
    assert glb_file is not None and glb_file.file_url

    # F11 Collaborative approved architecture part conflict fails closed (403 OWNERSHIP_VIOLATION)
    # Mark one architecture part approved on current head revision, then let editor sync changed wall
    from copy import deepcopy
    from sqlalchemy.orm.attributes import flag_modified

    rev_doc = deepcopy(new_rev.document_json)
    rev_doc["metadata"]["pipeline"] = {
        "parts": {
            "storey_0:wall_w_back": {"state": "approved", "studio": "architecture"},
        }
    }
    new_rev.document_json = rev_doc
    flag_modified(new_rev, "document_json")
    db_session.commit()

    cmd2 = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/commands",
        headers={**hdr_editor, "If-Match": cad_etag},
        json={
            "commands": [
                {"op": "move_entities", "entity_ids": ["w_back"], "dx": 0.0, "dy": 0.5},
            ]
        },
    )
    assert cmd2.status_code == 200
    cad_etag2 = cmd2.json()["cad_etag"]

    conflict_commit = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
        headers={**hdr_editor, "If-Match": cad_etag2},
        json={},
    )
    assert conflict_commit.status_code == 403
    assert conflict_commit.json()["detail"]["code"] == "OWNERSHIP_VIOLATION"


def test_architecture_independent_verifier_catches_tampered_metrics():
    tampered = ArchitectureIndependentVerifier().verify(
        document={"rooms": [{"area_m2": 40.0}]},
        design_basis={"plot_area_m2": 100.0, "footprint_area_m2": 50.0, "gross_floor_area_m2": 50.0},
        solver_results={
            "equilibrium_residual_kn": 0.0,
            "plot_area_m2": 100.0,
            "footprint_area_m2": 50.0,
            "gross_floor_area_m2": 50.0,
            "far": 9.99,  # Tampered! True FAR = 0.50
            "ground_coverage_pct": 50.0,
            "total_program_area_m2": 80.0,  # Tampered! Room sums to 40.0
        },
    )
    assert tampered.passed is False
    failed_ids = {d.check_id for d in tampered.deltas if not d.passed}
    assert "arch_far_fsi" in failed_ids
    assert "arch_room_area_conservation_m2" in failed_ids


# ---------------------------------------------------------------------------
# 4. F3 OpenBIM IFC 4x3 Context Separation (WR21) & Zero-1m3-Cube Round-Trip
# ---------------------------------------------------------------------------


def test_f3_openbim_ifc4x3_plan_and_model_contexts_and_safe_import_roundtrip(tmp_path):
    wall_c = build_arch_component(
        catalog_id="arch_masonry_cavity_wall",
        component_id="arch-wall-1",
        position_m=(3.0, 0.0, 1.6),
        dimension_overrides_mm={"length_mm": 6000, "width_mm": 6000, "thickness_mm": 230, "height_mm": 3200},
    )
    col_c = build_structural_component(
        catalog_id="str_rcc_column",
        component_id="str-col-1",
        position_m=(0.0, 0.0, 1.6),
        dimension_overrides_mm={"width_mm": 400, "depth_mm": 400, "height_mm": 3200},
    )
    doc = {
        "schema_version": 1,
        "origin": {"lat": 12.9716, "lng": 77.5946, "elevation_m": 920.0, "heading_deg": 0.0},
        "components": [wall_c, col_c],
    }

    ifc_bytes = generate_ifc(doc, project_name="OpenBIM F3 Test", revision_id=9, schema="IFC4X3")
    ifc_path = tmp_path / "f3_test.ifc"
    ifc_path.write_bytes(ifc_bytes)

    # Validate express_rules=True in isolated subprocess to keep OCCT singletons clean
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import ifcopenshell
import ifcopenshell.validate

model = ifcopenshell.open(sys.argv[1])
log = ifcopenshell.validate.json_logger()
ifcopenshell.validate.validate(model, log, express_rules=True)
assert not log.statements, log.statements[:3]

ctxs = [
    c for c in model.by_type("IfcGeometricRepresentationContext")
    if c.is_a("IfcGeometricRepresentationContext") and not c.is_a("IfcGeometricRepresentationSubContext")
]
ctx_types = {c.ContextType: c.CoordinateSpaceDimension for c in ctxs}
assert ctx_types.get("Model") == 3, ctx_types
assert ctx_types.get("Plan") == 2, ctx_types
sub_ids = {sc.ContextIdentifier for sc in model.by_type("IfcGeometricRepresentationSubContext")}
assert {"Body", "FootPrint", "Axis", "Annotation"} <= sub_ids, sub_ids
""",
            str(ifc_path),
        ],
        check=True,
    )

    # Round-trip import of IFC containing 2D FootPrint + injected IfcAnnotation, IfcGrid, IfcSpace & 2D-only element
    step_text = ifc_bytes.decode("utf-8")
    # Inject synthetic 2D-only IfcAnnotation, IfcGrid, IfcSpace & FootPrint-only IfcWall before ENDSEC;
    injected = """
#90001=IFCCARTESIANPOINT((0.,0.));
#90002=IFCCARTESIANPOINT((6.,0.));
#90003=IFCPOLYLINE((#90001,#90002));
#90004=IFCAXIS2PLACEMENT2D(#90001,$);
#90005=IFCLOCALPLACEMENT($,#90004);
#90006=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Plan',2,1.E-05,#90004,$);
#90007=IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Annotation','Plan',*,*,*,*,#90006,$,.PLAN_VIEW.,$);
#90008=IFCSHAPEREPRESENTATION(#90007,'Annotation','Curve2D',(#90003));
#90009=IFCPRODUCTDEFINITIONSHAPE($,$,(#90008));
#90010=IFCANNOTATION('2A00000000000000000001',$,'North Note',$,$,#90005,#90009);
#90011=IFCSHAPEREPRESENTATION(#90007,'Axis','Curve2D',(#90003));
#90012=IFCPRODUCTDEFINITIONSHAPE($,$,(#90011));
#90013=IFCGRID('2A00000000000000000002',$,'Grid A',$,$,#90005,#90012);
#90014=IFCSPACE('2A00000000000000000003',$,'Room 101',$,$,#90005,#90012,$,.ELEMENT.,.INTERNAL.,$);
#90015=IFCSHAPEREPRESENTATION(#90007,'FootPrint','Curve2D',(#90003));
#90016=IFCPRODUCTDEFINITIONSHAPE($,$,(#90015));
#90017=IFCWALLSTANDARDCASE('2A00000000000000000004',$,'2D-Only Plan Wall',$,$,#90005,#90016,'2d-wall-only',.STANDARD.);
"""
    data_end = step_text.rfind("ENDSEC;")
    assert data_end != -1
    augmented_ifc = (step_text[:data_end] + injected + step_text[data_end:]).encode("utf-8")

    glb_res = parse_ifc_to_glb(augmented_ifc, filename="augmented_f3.ifc")
    # Only the 2 real 3D products appear (wall_c, col_c) — zero 1m3 fallback concrete cubes for 2D/annotation/grid/space!
    assert glb_res["element_count"] == 2
    imported_names = {el["name"] for el in glb_res["elements"]}
    assert "2D-Only Plan Wall" not in imported_names
    assert "North Note" not in imported_names
    assert "Grid A" not in imported_names
    assert "Room 101" not in imported_names

    comps_res = parse_ifc_to_components(augmented_ifc)
    assert len(comps_res) == 2

    plan_res = parse_ifc_plan_to_cad2d(augmented_ifc)
    assert plan_res["plan_entity_count"] >= 4
    assert len(plan_res["cad_document_v1"]["entities"]) >= 4


def test_bim_sync_commit_preserves_blob_sha256_for_reconcile_restore(client, db_session):
    """Regression: bim-sync/commit must stamp blob_sha256 in cad_2d_ref so restore_2d_to_revision does not wipe 2D walls."""
    owner, _editor, proj, _scen = _seed_user_and_project(db_session, project_type="unclassified")
    hdr = _auth_hdr(owner.id)

    doc0 = client.get(f"/api/v2/projects/{proj.id}/cad2d/document", headers=hdr)
    assert doc0.status_code == 200
    etag0 = doc0.json()["cad_etag"]

    cmd1 = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag0},
        json={
            "commands": [
                {"op": "add_wall", "entity_id": "w_n", "start": [0.0, 5.0], "end": [6.0, 5.0], "thickness_m": 0.23, "height_m": 3.2, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_s", "start": [0.0, 0.0], "end": [6.0, 0.0], "thickness_m": 0.23, "height_m": 3.2, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_w", "start": [0.0, 0.0], "end": [0.0, 5.0], "thickness_m": 0.23, "height_m": 3.2, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w_e", "start": [6.0, 0.0], "end": [6.0, 5.0], "thickness_m": 0.23, "height_m": 3.2, "is_exterior": True},
            ]
        },
    )
    assert cmd1.status_code == 200, cmd1.text
    etag1 = cmd1.json()["cad_etag"]
    blob1 = cmd1.json()["blob_sha256"]

    sync_resp = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
        headers={**hdr, "If-Match": etag1},
        json={},
    )
    assert sync_resp.status_code == 200, sync_resp.text
    rev = db_session.get(ModelRevision, sync_resp.json()["revision_id"])
    assert rev is not None
    cad_ref = (rev.document_json.get("metadata") or {}).get("cad_2d_ref") or {}
    assert cad_ref.get("blob_sha256") == blob1

    # Mutate 2D document -> drift_detected becomes True
    cmd2 = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag1},
        json={"commands": [{"op": "add_line", "entity_id": "ln_drift", "start": [1.0, 1.0], "end": [4.0, 1.0]}]},
    )
    assert cmd2.status_code == 200, cmd2.text
    etag2 = cmd2.json()["cad_etag"]
    assert client.get(f"/api/v2/projects/{proj.id}/cad2d/document", headers=hdr).json()["drift_detected"] is True

    # Restore 2D to synced revision -> must restore the 4 walls, NOT an empty CadDocumentV1
    rec_resp = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/reconcile-head",
        headers={**hdr, "If-Match": etag2},
        json={"mode": "restore_2d_to_revision"},
    )
    assert rec_resp.status_code == 200, rec_resp.text
    rec_data = rec_resp.json()
    assert rec_data["drift_detected"] is False
    assert len(rec_data["document"]["walls"]) == 4
    assert len(rec_data["document"]["entities"]) == 0


def test_bim_sync_preview_handles_empty_and_interior_only_2d_docs(client, db_session):
    """Regression: bim-sync/preview must return 200 (not 500 ValueError) on blank or interior-wall-only 2D docs."""
    owner, _editor, proj, _scen = _seed_user_and_project(db_session, project_type="unclassified")
    hdr = _auth_hdr(owner.id)

    # 1. Blank 2D document (0 walls)
    prev_empty = client.post(f"/api/v2/projects/{proj.id}/cad2d/bim-sync/preview", headers=hdr)
    assert prev_empty.status_code == 200, prev_empty.text
    assert prev_empty.json()["wall_count"] == 0

    # 2. Interior-wall-only 2D document (is_exterior=False -> facade_wall_area_m2 == 0)
    etag0 = client.get(f"/api/v2/projects/{proj.id}/cad2d/document", headers=hdr).json()["cad_etag"]
    cmd = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/commands",
        headers={"If-Match": etag0},
        json={
            "commands": [
                {"op": "add_wall", "entity_id": "w_int_only", "start": [0.0, 0.0], "end": [6.0, 0.0], "thickness_m": 0.125, "height_m": 3.2, "is_exterior": False}
            ]
        },
    )
    assert cmd.status_code == 200, cmd.text
    prev_int = client.post(f"/api/v2/projects/{proj.id}/cad2d/bim-sync/preview", headers=hdr)
    assert prev_int.status_code == 200, prev_int.text
    assert prev_int.json()["wall_count"] == 1
    assert prev_int.json()["ready_to_commit"] is False
    assert prev_int.json()["verifier_passed"] is False
    assert prev_int.json()["errors"]

    # Interior-only commit must fail cleanly with 422 (never unhandled 500 ValueError)
    etag_int = cmd.json()["cad_etag"]
    commit_int = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/bim-sync/commit",
        headers={**hdr, "If-Match": etag_int},
        json={},
    )
    assert commit_int.status_code == 422, commit_int.text
    assert commit_int.json()["detail"]["code"] == "BIM_SYNC_VERIFICATION_FAILED"


def test_arch_sheet_publisher_arc2d_ellipse2d_and_full_svg_pdf_zip_export():
    """Verify Arc2D, Ellipse2D, BSpline2D, Leader2D, Dimension2D, Hatch2D, RevisionCloud2D, SectionCutMarker2D in PDF/SVG/ZIP."""
    doc = _rich_cad_document()
    extra_entities = list(doc.entities) + [
        Arc2D(entity_id="arc_1", center=(2.5, 2.5), radius_m=1.2, start_deg=0.0, end_deg=135.0),
        Ellipse2D(entity_id="ell_1", center=(7.5, 5.5), major_axis=(1.5, 0.2), ratio=0.5),
        BSpline2D(entity_id="bsp_1", control_points=[(1.0, 6.0), (3.0, 7.2), (5.0, 5.8), (7.0, 7.0)], degree=3),
        Leader2D(entity_id="ldr_1", points=[(5.0, 4.0), (6.2, 5.0), (7.0, 5.0)], text="CURVE WALL"),
    ]
    rich_doc = doc.model_copy(update={"entities": extra_entities})
    sheet = rich_doc.sheets[0]

    pdf_bytes = arch_sheet_publisher.render_sheet_pdf_bytes(rich_doc, sheet, "presentation-color.ctb", project_name="Arc Test")
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000

    svg_bytes = arch_sheet_publisher.render_sheet_svg_bytes(rich_doc, sheet, "presentation-color.ctb", project_name="Arc Test")
    svg_text = svg_bytes.decode("utf-8")
    assert '<path d="M ' in svg_text and " A " in svg_text
    assert "<ellipse " in svg_text
    assert "CURVE WALL" in svg_text
    assert "10000" in svg_text
    assert "[P02]" in svg_text
    assert "A-A" in svg_text

    zip_bytes, manifest = arch_sheet_publisher.publish_sheet_batch_zip(
        rich_doc,
        project_id=88,
        project_name="Arc Test",
        ctb_name="monochrome.ctb",
    )
    assert len(manifest["files"]) == 6
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert f"{sheet.sheet_id}.pdf" in zf.namelist()
        assert f"{sheet.sheet_id}.svg" in zf.namelist()
        assert f"{sheet.sheet_id}.dxf" in zf.namelist()
