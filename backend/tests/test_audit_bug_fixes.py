"""Comprehensive regression tests for Milestone M0 (Backend Audit Bug Fixes & Contract Hardening)."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import ifcopenshell
import pytest
from fastapi import HTTPException

from app.api.routes import site_assistant as assistant_route
from app.api.routes.studios import StudioRunPayload
from app.core.config import settings
from app.core.security import create_access_token
from app.db.models import (
    DesignScenario,
    GeneratedFile,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    User,
)
from app.services.assistant import site_tools
from app.services.assistant.studio_intelligence_adapters import (
    MepfIntelligenceAdapter,
    StructuralIntelligenceAdapter,
    run_studio_pipeline,
)
from app.services.design.arch_physics_and_code import (
    code_limits_for_occupancy,
    evaluate_arch_physics_and_code,
)
from app.services.design.arch_spatial_engine import (
    SpatialProgramSpec,
    generate_arch_spatial_model,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.editable_model import geometry_spec_to_document
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec
from app.services.governance.multidiscipline_verifiers import ArchitectureIndependentVerifier
from app.services.ingestion.bim_cad_3d_ingestor import ingest_ifc
from app.services.ingestion.gateway import ingest_attachment


def _seed_users_and_projects(db_session) -> tuple[Project, Project]:
    u1 = db_session.get(User, 1)
    if u1 is None:
        u1 = User(id=1, name="Owner One", email="m0-owner1@struvocivil.test", role="admin", plan="admin")
        db_session.add(u1)
    u2 = db_session.get(User, 2)
    if u2 is None:
        u2 = User(id=2, name="Owner Two", email="m0-owner2@struvocivil.test", role="user", plan="free")
        db_session.add(u2)
    db_session.flush()

    p1 = Project(
        user_id=1,
        name="M0 Audit Project",
        project_type="building",
        location_name="Pune",
        center_lat=18.5204,
        center_lng=73.8567,
    )
    p2 = Project(
        user_id=2,
        name="Foreign M0 Project",
        project_type="building",
        location_name="Delhi",
        center_lat=28.6139,
        center_lng=77.2090,
    )
    db_session.add_all([p1, p2])
    db_session.commit()
    db_session.refresh(p1)
    db_session.refresh(p2)
    return p1, p2


def _make_valid_ifc4_bytes() -> bytes:
    f = ifcopenshell.file(schema="IFC4")
    proj = f.createIfcProject(ifcopenshell.guid.new(), Name="M0 Multi-Discipline")
    site = f.createIfcSite(ifcopenshell.guid.new(), Name="Site")
    bldg = f.createIfcBuilding(ifcopenshell.guid.new(), Name="Building")
    storey = f.createIfcBuildingStorey(ifcopenshell.guid.new(), Name="Level 1", Elevation=0.0)
    col = f.createIfcColumn(ifcopenshell.guid.new(), Name="C-1")
    beam = f.createIfcBeam(ifcopenshell.guid.new(), Name="B-1")
    door = f.createIfcDoor(ifcopenshell.guid.new(), Name="D-1")
    win = f.createIfcWindow(ifcopenshell.guid.new(), Name="W-1")
    pipe = f.createIfcPipeSegment(ifcopenshell.guid.new(), Name="P-1")
    duct = f.createIfcDuctSegment(ifcopenshell.guid.new(), Name="DU-1")
    mat = f.createIfcMaterial(Name="Concrete M30")
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=proj, RelatedObjects=[site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[bldg])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=bldg, RelatedObjects=[storey])
    f.createIfcRelContainedInSpatialStructure(
        ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=[col, beam, door, win, pipe, duct],
    )
    f.createIfcRelAssociatesMaterial(
        ifcopenshell.guid.new(),
        RelatedObjects=[col, beam],
        RelatingMaterial=mat,
    )
    return f.to_string().encode("utf-8")


# ---------------------------------------------------------------------------
# 1. OccupancyGroupLiteral & Per-Occupancy Code Limits (§2.1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("occupancy_group", ["educational", "storage"])
def test_educational_and_storage_spatial_model_and_code_limits(occupancy_group: str):
    spec = SpatialProgramSpec(
        jurisdiction="IN",
        occupancy_group=occupancy_group,  # type: ignore[arg-type]
        num_storeys=2,
        building_width_m=24.0,
        building_depth_m=16.0,
        plot_width_m=36.0,
        plot_depth_m=26.0,
    )
    spatial = generate_arch_spatial_model(spec)
    assert spatial.metrics["area_balance_residual_m2"] == 0.0
    zone_types = {r.zone_type for r in spatial.rooms}
    if occupancy_group == "educational":
        assert "classroom" in zone_types
    else:
        assert "storage" in zone_types

    qa = evaluate_pre_save_bim_qa(spatial.document, strict_catalog_identity=True)
    assert qa["passed"] is True, qa["violations"]

    report = evaluate_arch_physics_and_code(spatial)
    ver = ArchitectureIndependentVerifier().verify(
        spatial.document,
        report.design_basis,
        report.solver_results,
    )
    assert ver.passed is True, ver.blockers

    in_lim = code_limits_for_occupancy("educational", "IN")
    us_lim = code_limits_for_occupancy("educational", "US")
    st_lim = code_limits_for_occupancy("storage", "IN")
    assert in_lim.max_travel_distance_m == pytest.approx(22.5)
    assert in_lim.occupant_load_factor_m2_per_person == pytest.approx(4.0)
    assert us_lim.max_travel_distance_m == pytest.approx(45.0)
    assert st_lim.max_travel_distance_m == pytest.approx(30.0)
    assert st_lim.occupant_load_factor_m2_per_person == pytest.approx(30.0)


@pytest.mark.parametrize(
    "prompt_text,occ_param",
    [
        ("2-storey school building in Pune", "school"),
        ("3-storey educational campus block", "educational"),
        ("2-storey warehouse distribution building", "warehouse"),
        ("Single-storey storage facility", "storage"),
    ],
)
def test_architecture_studio_run_accepts_school_educational_warehouse_storage(
    client,
    db_session,
    prompt_text: str,
    occ_param: str,
):
    p1, _ = _seed_users_and_projects(db_session)
    resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={
            "jurisdiction": "IN",
            "prompt": prompt_text,
            "parameters": {"occupancy_group": occ_param, "floors": 2},
            "persist_revision": True,
        },
    )
    assert resp.status_code == 200, resp.text
    payload = StudioRunPayload.model_validate(resp.json())
    assert payload.bim_qa.get("passed") is True
    assert payload.independent_verification.passed is True


# ---------------------------------------------------------------------------
# 2. Upstream Studio Reads, Attachment Forwarding & alignment.ifc (§2.2)
# ---------------------------------------------------------------------------


def test_mepf_and_structural_consume_real_upstream_context_and_tag_fallbacks():
    # 1. MEPF without upstream context tags fallback assumptions as ASSUMED
    mepf_default = run_studio_pipeline(
        studio_id="mepf",
        prompt="Office building MEPF systems",
        jurisdiction="IN",
    )
    assumed_joined = " ".join(mepf_default["basis"].assumed_inputs)
    assert "ASSUMED" in assumed_joined
    assert mepf_default["studio_metadata"]["consumed_architecture_rooms"] is False
    assert mepf_default["studio_metadata"]["consumed_structural_soffit"] is False

    # 2. MEPF with real Architecture rooms/U-value/WWR & Structural beam_soffit_z
    upstream_ctx = {
        "architecture": {
            "footprint_width_m": 30.0,
            "footprint_depth_m": 20.0,
            "num_storeys": 2,
            "floor_to_floor_m": 4.2,
            "target_wwr": 0.55,
            "u_value_w_m2k": 0.30,
            "rooms": [
                {
                    "room_id": "rm_s0_class",
                    "name": "High Density Classroom",
                    "zone_type": "classroom",
                    "storey_index": 0,
                    "area_m2": 220.0,
                    "clear_height_m": 4.0,
                    "occupancy_load_factor_m2_per_person": 4.0,
                    "x_min_m": -15.0,
                    "x_max_m": 15.0,
                    "y_min_m": -10.0,
                    "y_max_m": 0.0,
                },
                {
                    "room_id": "rm_s1_class",
                    "name": "Upper Classroom",
                    "zone_type": "classroom",
                    "storey_index": 1,
                    "area_m2": 220.0,
                    "clear_height_m": 4.0,
                    "occupancy_load_factor_m2_per_person": 4.0,
                    "x_min_m": -15.0,
                    "x_max_m": 15.0,
                    "y_min_m": -10.0,
                    "y_max_m": 0.0,
                },
            ],
        },
        "structural": {
            "beam_soffit_z": 3.05,
            "storey_height_m": 4.2,
        },
    }
    mepf_up = MepfIntelligenceAdapter()
    basis_up = mepf_up.infer_design_basis("MEPF design", upstream_context=upstream_ctx)
    pkg_up = mepf_up.execute_deterministic_pipeline(basis_up, upstream_context=upstream_ctx)
    assert pkg_up.gate_report["studio_metadata"]["consumed_architecture_rooms"] is True
    assert pkg_up.gate_report["studio_metadata"]["consumed_structural_soffit"] is True
    assert pkg_up.gate_report["studio_metadata"]["duct_plenum_z_m"] < 3.05
    assert pkg_up.bim_qa_report.get("passed") is True
    assert pkg_up.governance.independent_verification.passed is True

    # 3. Structural consumes real Civil SBC/water_table/foundation_recommendation + Arch dims
    struct_adapter = StructuralIntelligenceAdapter()
    civil_low_sbc_ctx = {
        "architecture": {
            "footprint_width_m": 24.0,
            "footprint_depth_m": 16.0,
            "num_storeys": 4,
            "floor_to_floor_m": 4.0,
        },
        "civil": {
            "soil_sbc_kpa": 85.0,
            "water_table_m": 1.0,
            "strata_profile": "Soft marine clay",
            "foundation_recommendation": "pile",
        },
    }
    s_basis = struct_adapter.infer_design_basis("4-storey RCC frame", upstream_context=civil_low_sbc_ctx)
    assert s_basis.soil_bearing_kpa == pytest.approx(85.0)
    assert s_basis.soil_bearing_source == "SITE_DATA"
    s_pkg = struct_adapter.execute_deterministic_pipeline(s_basis, upstream_context=civil_low_sbc_ctx)
    assert s_pkg.resolved_dimensions["foundation_system"] == "pile"
    assert s_pkg.resolved_dimensions["foundation_variant_id"] == "PILECAP-3.2x3.2x1.1"
    catalog_ids = {c["catalog_id"] for c in s_pkg.document["components"]}
    assert "geo.deep.caisson_cap" in catalog_ids
    assert "geo.deep.pile" in catalog_ids
    assert s_pkg.bim_qa_report.get("passed") is True

    # Moderate SBC selects stepped pad instead of flat 2x2 pad
    civil_mod_sbc_ctx = {
        "civil": {
            "soil_sbc_kpa": 145.0,
            "water_table_m": 5.0,
            "foundation_recommendation": "stepped_pad",
        }
    }
    s_mod_basis = struct_adapter.infer_design_basis("3-storey RCC frame", upstream_context=civil_mod_sbc_ctx)
    s_mod_pkg = struct_adapter.execute_deterministic_pipeline(s_mod_basis, upstream_context=civil_mod_sbc_ctx)
    assert s_mod_pkg.resolved_dimensions["foundation_system"] == "stepped_pad"
    assert s_mod_pkg.resolved_dimensions["foundation_variant_id"] == "PAD-STEP-2.5x2.5"
    assert s_mod_pkg.bim_qa_report.get("passed") is True


def test_studios_attachment_ids_idor_working_model_and_alignment_ifc(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    p1, p2 = _seed_users_and_projects(db_session)

    # Ingest a valid IFC attachment for User 1 on Project 1
    ifc_bytes = _make_valid_ifc4_bytes()
    att1 = ingest_attachment(ifc_bytes, filename="ref_model.ifc", user_id=1, project_id=p1.id)
    # Ingest an attachment for User 2 on Project 2
    att2 = ingest_attachment(ifc_bytes, filename="foreign_model.ifc", user_id=2, project_id=p2.id)

    # IDOR: User 1 cannot pass User 2's attachment_id (403)
    idor_resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={"prompt": "Office building", "attachment_ids": [att2.attachment_id]},
    )
    assert idor_resp.status_code == 403

    # Missing attachment_id -> 404
    miss_resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={"prompt": "Office building", "attachment_ids": ["nonexistent-att-id"]},
    )
    assert miss_resp.status_code == 404

    # target="working_model" executes gracefully without mutating ModelRevision
    before_revs = db_session.query(ModelRevision).filter_by(project_id=p1.id).count()
    wm_resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={
            "prompt": "2-storey school in Pune",
            "attachment_ids": [att1.attachment_id],
            "target": "working_model",
        },
    )
    assert wm_resp.status_code == 200, wm_resp.text
    assert db_session.query(ModelRevision).filter_by(project_id=p1.id).count() == before_revs

    # All 4 studios forward attachment_ids cleanly and preserve sha256 provenance
    for studio, prompt in (
        ("architecture", "3-storey 24m x 16m office building"),
        ("civil", "600m highway corridor"),
        ("structural", "3-storey RCC building frame"),
        ("mepf", "Office HVAC, electrical & plumbing"),
    ):
        r = client.post(
            f"/api/projects/{p1.id}/studios/{studio}/run",
            json={
                "jurisdiction": "IN",
                "prompt": prompt,
                "attachment_ids": [att1.attachment_id],
                "persist_revision": True,
            },
        )
        assert r.status_code == 200, f"{studio}: {r.text}"
        data = r.json()
        assert data["revision_id"] is not None
        rev = db_session.get(ModelRevision, data["revision_id"])
        assert rev is not None
        meta = (rev.document_json or {}).get("metadata") or {}
        assert att1.sha256 in (meta.get("source_sha256s") or [])
        assert att1.attachment_id in (meta.get("ingested_attachment_ids") or [])

    # site_tools.execute also supports attachment_ids & target
    turn_req = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Run architecture studio with attachment",
        page=f"/projects/{p1.id}/workspace",
        project_id=p1.id,
        active_studio="architecture",
    )
    tool_res = site_tools.execute(
        "design_architecture_studio",
        {
            "project_id": p1.id,
            "prompt": "2-storey school in Pune",
            "attachment_ids": [att1.attachment_id],
            "target": "federated",
        },
        db_session,
        1,
        turn_req,
    )
    assert tool_res["saved"] is True
    tool_rev = db_session.get(ModelRevision, tool_res["revisionId"])
    assert att1.sha256 in ((tool_rev.document_json or {}).get("metadata") or {}).get("source_sha256s", [])

    # Civil alignment.ifc export returns IFC4X3 STEP + provenance headers + GeneratedFile receipt
    ifc_resp = client.get(f"/api/projects/{p1.id}/studios/civil/exports/alignment.ifc")
    assert ifc_resp.status_code == 200, ifc_resp.text
    assert "ISO-10303-21;" in ifc_resp.text
    assert "IFCALIGNMENT" in ifc_resp.text
    assert "IFC4X3" in ifc_resp.text
    assert ifc_resp.headers.get("x-struvo-file-sha256") == hashlib.sha256(ifc_resp.content).hexdigest()
    assert ifc_resp.headers.get("x-struvo-file-id") is not None


# ---------------------------------------------------------------------------
# 3. BIM Coordination, Exports /dxf, Multi-Discipline IFC & Upload Gateways (§2.3)
# ---------------------------------------------------------------------------


def test_bim_coordination_patch_no_nameerror_emits_clash_updated_and_gateway_blocks_spoof(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    p1, _ = _seed_users_and_projects(db_session)

    # Seed valid model revision using compile_universal_design so /exports/dxf works too
    spec = UniversalStructuralSpec(
        project_type="building",
        archetype="building_steel_frame",
        dimensions={"floors": 2, "width_m": 16.0, "depth_m": 12.0, "floor_height_m": 3.6},
    )
    geom_spec = compile_universal_design(spec)["geometry_spec"]
    scen = DesignScenario(project_id=p1.id, name="Base", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)
    doc = geometry_spec_to_document(p1, scen, geom_spec)
    # Use ProjectCommandService to respect single ModelRevision writer invariant
    from app.services.pipeline.command_service import ProjectCommandService

    commit = ProjectCommandService().commit_external_revision(
        db_session,
        project_id=p1.id,
        scenario_id=scen.id,
        actor_id=1,
        document=doc,
        source="studio_pipeline",
        action="seed_test",
        allow_in_collaborative_mode=True,
        validate_doc=False,
    )
    rev_id = commit.revision.id

    # 1. Spoofed IFC upload to /bim-coordination/federate-ifc rejected with 422
    spoof_resp = client.post(
        f"/api/projects/{p1.id}/bim-coordination/federate-ifc",
        json={"filename": "spoof.ifc", "discipline": "MEP", "ifc_text": "NOT AN IFC FILE AT ALL"},
    )
    assert spoof_resp.status_code == 422, spoof_resp.text

    # 2. Run clash detection -> emits clash.updated ProjectEvent
    run_resp = client.post(f"/api/projects/{p1.id}/bim-coordination/run", json={})
    assert run_resp.status_code == 200, run_resp.text
    ev_run = (
        db_session.query(ProjectEvent)
        .filter(ProjectEvent.project_id == p1.id, ProjectEvent.event_type == "clash.updated")
        .all()
    )
    assert len(ev_run) >= 1

    # 3. Create manual issue & PATCH status -> no NameError on all_comps and emits clash.updated
    create_resp = client.post(
        f"/api/projects/{p1.id}/bim-coordination/issues",
        json={"title": "Pipe vs Beam Clearance", "discipline_a": "STR", "discipline_b": "MEP"},
    )
    assert create_resp.status_code == 200, create_resp.text
    issue_id = create_resp.json()["id"]

    patch_resp = client.patch(
        f"/api/projects/{p1.id}/bim-coordination/issues/{issue_id}",
        json={"status": "resolved", "comment": "Rerouted duct below soffit."},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["issue"]["status"] == "resolved"

    ev_after = (
        db_session.query(ProjectEvent)
        .filter(ProjectEvent.project_id == p1.id, ProjectEvent.event_type == "clash.updated")
        .order_by(ProjectEvent.sequence.asc())
        .all()
    )
    assert len(ev_after) >= 2
    assert ev_after[-1].payload_json.get("action") == "issue_status_updated"
    assert ev_after[-1].payload_json.get("status") == "resolved"
    head = db_session.get(ProjectHead, p1.id)
    assert head is not None and head.event_sequence >= ev_after[-1].sequence

    # 4. GET /exports/dxf returns 200 valid DXF (not 501)
    dxf_resp = client.get(f"/api/projects/{p1.id}/exports/dxf?revision_id={rev_id}")
    assert dxf_resp.status_code == 200, dxf_resp.text
    assert "application/dxf" in dxf_resp.headers.get("content-type", "")
    assert "SECTION" in dxf_resp.text and "EOF" in dxf_resp.text


def test_bim_cad_3d_ingestor_records_discipline_counts():
    ifc_bytes = _make_valid_ifc4_bytes()
    sha = hashlib.sha256(ifc_bytes).hexdigest()
    summary = ingest_ifc(
        ifc_bytes,
        attachment_id="att-multi-disc-1",
        filename="multi_disc.ifc",
        sha256=sha,
    )
    assert summary.quarantined is False
    dc = summary.extracted_facts.get("discipline_counts") or {}
    assert dc.get("structural", 0) >= 2
    assert dc.get("architecture", 0) >= 2
    assert dc.get("mepf", 0) >= 2
    assert "civil" in dc


def test_import_routes_enforce_magic_bytes_and_sha256_provenance(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    p1, _ = _seed_users_and_projects(db_session)

    # 1. /import-ifc rejects spoofed PNG bytes renamed to .ifc with 422
    png_spoof = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    r_ifc_bad = client.post(
        f"/api/projects/{p1.id}/import-ifc",
        files={"file": ("spoof.ifc", png_spoof, "application/octet-stream")},
    )
    assert r_ifc_bad.status_code == 422

    # Valid 3D IFC returns GLB + source_sha256 provenance
    from test_bim_coordination import SAMPLE_MEP_IFC

    ifc_3d_bytes = SAMPLE_MEP_IFC.encode("utf-8")
    r_ifc_ok = client.post(
        f"/api/projects/{p1.id}/import-ifc",
        files={"file": ("valid_3d.ifc", ifc_3d_bytes, "application/octet-stream")},
    )
    assert r_ifc_ok.status_code == 200, r_ifc_ok.text
    assert r_ifc_ok.json().get("source_sha256") == hashlib.sha256(ifc_3d_bytes).hexdigest()

    # 1b. /survey/import enforces magic-byte firewall & SHA-256 provenance (with PostGIS check stubbed on SQLite)
    import app.api.routes.survey as survey_route

    monkeypatch.setattr(survey_route, "require_postgis", lambda: None)
    r_surv_bad = client.post(
        f"/api/projects/{p1.id}/survey/import",
        data={"format": "gcp_csv", "name": "SpoofGCP"},
        files={"file": ("spoof.csv", png_spoof, "text/csv")},
    )
    assert r_surv_bad.status_code == 422

    r_surv_bad_tif = client.post(
        f"/api/projects/{p1.id}/survey/import",
        data={"format": "geotiff", "name": "SpoofTif"},
        files={"file": ("spoof.tif", b"%PDF-1.4\nfake", "image/tiff")},
    )
    assert r_surv_bad_tif.status_code == 422

    gcp_csv = b"name,lng,lat\nGCP1,73.8567,18.5204\n"
    r_surv_ok = client.post(
        f"/api/projects/{p1.id}/survey/import",
        data={"format": "gcp_csv", "name": "GoodGCP"},
        files={"file": ("gcp.csv", gcp_csv, "text/csv")},
    )
    assert r_surv_ok.status_code == 200, r_surv_ok.text
    assert r_surv_ok.json().get("source_sha256") == hashlib.sha256(gcp_csv).hexdigest()

    # 2. /survey-dem rejects spoofed .tif and .csv with binary header
    r_dem_bad_tif = client.post(
        f"/api/projects/{p1.id}/survey-dem",
        files={"file": ("spoof.tif", b"%PDF-1.4\nfake", "image/tiff")},
    )
    assert r_dem_bad_tif.status_code == 422

    r_dem_bad_csv = client.post(
        f"/api/projects/{p1.id}/survey-dem",
        files={"file": ("spoof.csv", png_spoof, "text/csv")},
    )
    assert r_dem_bad_csv.status_code == 422

    dem_csv = b"lat,lng,elev\n18.5200,73.8560,560.0\n18.5205,73.8565,562.5\n18.5210,73.8570,564.0\n18.5215,73.8575,565.5\n"
    r_dem_ok = client.post(
        f"/api/projects/{p1.id}/survey-dem",
        files={"file": ("site_dem.csv", dem_csv, "text/csv")},
    )
    assert r_dem_ok.status_code == 200, r_dem_ok.text
    assert r_dem_ok.json().get("source_sha256") == hashlib.sha256(dem_csv).hexdigest()

    # 3. /engineering/study/drawings/import rejects spoofed .dxf via gateway
    scen = DesignScenario(project_id=p1.id, name="Draw", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)
    from app.services.pipeline.command_service import ProjectCommandService

    rev = ProjectCommandService().commit_external_revision(
        db_session,
        project_id=p1.id,
        scenario_id=scen.id,
        actor_id=1,
        document={
            "schema_version": 1,
            "project_id": p1.id,
            "scenario_id": scen.id,
            "project_type": "building",
            "units": "metric",
            "metadata": {"drawing_review": True},
            "components": [],
        },
        source="studio_pipeline",
        action="seed_draw",
        allow_in_collaborative_mode=True,
        validate_doc=False,
        bim_qa_mode="none",
        qa_bypass_reason="unit test fixture for drawing import",
    ).revision

    r_draw_bad = client.post(
        f"/api/projects/{p1.id}/engineering/study/drawings/import",
        data={"model_revision_id": str(rev.id), "classification": "SYNTHETIC_VERIFICATION"},
        files={"file": ("spoof.dxf", png_spoof, "application/dxf")},
    )
    assert r_draw_bad.status_code == 422

    from test_drawing_strength import FILE as REAL_DXF_FILE

    dxf_bytes = REAL_DXF_FILE.read_bytes()
    r_draw_ok = client.post(
        f"/api/projects/{p1.id}/engineering/study/drawings/import",
        data={"model_revision_id": str(rev.id), "classification": "SYNTHETIC_VERIFICATION"},
        files={"file": (REAL_DXF_FILE.name, dxf_bytes, "application/dxf")},
    )
    assert r_draw_ok.status_code == 200, r_draw_ok.text
    assert r_draw_ok.json()["result"]["source_sha256"] == hashlib.sha256(dxf_bytes).hexdigest()
