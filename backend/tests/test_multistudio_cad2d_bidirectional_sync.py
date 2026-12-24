"""Tests for Milestone M2A: Multi-Studio 2D Kernel & Bidirectional Sync."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.models import (
    CadCommandJournal,
    CadDocumentBlob,
    CadSheetPublication,
    ModelElementLease,
    ModelRevision,
    Project,
    ProjectHead,
    StudioWorkingModel,
    User,
)
from app.services.cad_kernel.access import (
    REVIEWER_WRITABLE_LAYERS_BY_STUDIO,
    assert_no_foreign_locks,
)
from app.services.cad_kernel.models import (
    CadDocumentV1,
    CivilAlignment2D,
    CivilBorehole2D,
    CivilCorridorEdge2D,
    CivilDrainageNode2D,
    CivilDrainagePipe2D,
    CivilRetainingWall2D,
    Dimension2D,
    Footing2D,
    MepfCableTray2D,
    MepfDuctRun2D,
    MepfEquipment2D,
    MepfPipeRun2D,
    MepfRiser2D,
    StructuralBeam2D,
    StructuralColumn2D,
    StructuralGrid2D,
    StructuralSlab2D,
    Wall2D,
    default_layers_for_studio,
)
from app.services.cad_kernel.service import Cad2DService, build_federated_2d_underlay
from app.services.cad_kernel.studio_parametric_sync import (
    extract_analytical_overlay,
    project_2d_delta_to_3d_working_model,
    project_3d_delta_to_2d_sheets,
    separate_analytical_and_drafting_views,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.structural_catalog import build_structural_component
from app.services.studios.federated_bim_service import FederatedBimService, StudioDraftSaveRequest


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def _seed_multistudio_project(db_session):
    owner = db_session.get(User, 101)
    if owner is None:
        owner = User(id=101, name="Owner", email="m2a-owner@test.local", role="admin", plan="admin")
        db_session.add(owner)

    struct_ed = db_session.get(User, 102)
    if struct_ed is None:
        struct_ed = User(id=102, name="Struct Eng", email="m2a-struct@test.local", role="user", plan="free")
        db_session.add(struct_ed)

    mepf_ed = db_session.get(User, 103)
    if mepf_ed is None:
        mepf_ed = User(id=103, name="MEPF Eng", email="m2a-mepf@test.local", role="user", plan="free")
        db_session.add(mepf_ed)

    civil_ed = db_session.get(User, 104)
    if civil_ed is None:
        civil_ed = User(id=104, name="Civil Eng", email="m2a-civil@test.local", role="user", plan="free")
        db_session.add(civil_ed)

    reviewer = db_session.get(User, 105)
    if reviewer is None:
        reviewer = User(id=105, name="Reviewer", email="m2a-rev@test.local", role="user", plan="free")
        db_session.add(reviewer)

    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="Multi-Studio M2A Campus",
        project_type="building",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    upsert_project_member(db_session, proj, struct_ed.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, mepf_ed.id, "editor", ["mepf"])
    upsert_project_member(db_session, proj, civil_ed.id, "editor", ["civil"])
    upsert_project_member(db_session, proj, reviewer.id, "reviewer", list(ALL_STUDIOS))
    db_session.commit()
    return proj, owner, struct_ed, mepf_ed, civil_ed, reviewer


def test_discipline_entities_strict_models_and_studio_layers():
    for studio in ALL_STUDIOS:
        layers = default_layers_for_studio(studio)
        layer_ids = {ly.id for ly in layers}
        assert len(layers) >= 4
        if studio == "architecture":
            assert {"A-WALL", "A-REVCLOUD", "A-MARKUP"} <= layer_ids
        elif studio == "structural":
            assert {"S-GRID", "S-COLS", "S-BEAM", "S-SLAB", "S-FNDN", "S-REVCLOUD", "S-MARKUP"} <= layer_ids
        elif studio == "mepf":
            assert {"M-DUCT", "E-TRAY", "P-PIPE", "F-PIPE", "M-EQPM", "M-RISER", "M-REVCLOUD"} <= layer_ids
        elif studio == "civil":
            assert {"C-ALGN", "C-CORR", "C-DRNG", "C-PIPE", "C-WALL", "G-BORE", "C-REVCLOUD"} <= layer_ids

    # StrictModel: extra="forbid" and allow_inf_nan=False
    with pytest.raises(ValidationError):
        StructuralBeam2D(
            entity_id="sb-bad-extra",
            start=(0.0, 0.0),
            end=(6.0, 0.0),
            unexpected_field=123,  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        MepfDuctRun2D(
            entity_id="duct-bad-nan",
            points=[(0.0, 0.0), (float("nan"), 1.0)],
        )

    doc = CadDocumentV1(
        studio_id="structural",
        project_origin_enu={"lng": 77.59, "lat": 12.97, "elevation_m": 920.0, "heading_deg": 0.0},
        entities=[
            StructuralGrid2D(entity_id="sg-1", label="A", start=(0.0, 0.0), end=(12.0, 0.0)),
            StructuralColumn2D(entity_id="sc-1", element_uid="uid-sc-1", center=(0.0, 0.0)),
            StructuralBeam2D(entity_id="sb-1", element_uid="uid-sb-1", start=(0.0, 0.0), end=(6.0, 0.0)),
            StructuralSlab2D(
                entity_id="ss-1",
                element_uid="uid-ss-1",
                polygon_xy=[(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)],
            ),
            Footing2D(entity_id="fn-1", element_uid="uid-fn-1", center=(0.0, 0.0)),
        ],
    )
    assert doc.studio_id == "structural"
    assert doc.project_origin_enu["elevation_m"] == 920.0
    assert any(ly.id == "S-BEAM" for ly in doc.layers)


def test_multistudio_2d_to_3d_working_model_and_strict_catalog_qa(db_session):
    proj, owner, *_ = _seed_multistudio_project(db_session)

    # Pre-seed an existing non-cad2d component in structural StudioWorkingModel to ensure preservation
    manual_core = build_structural_component(
        catalog_id="str_rcc_core_stair",
        component_id="manual-core-1",
        variant_id="RCC-CORE-3X3",
        name="Existing Core Wall",
        layer="shear_core",
        position_m=(20.0, 20.0, 1.8),
        dimension_overrides_mm={"width_mm": 3000.0, "height_mm": 3000.0, "thickness_mm": 3600.0},
    )
    manual_core["metadata"] = {
        **(manual_core.get("metadata") or {}),
        "owner_studio": "structural",
        "source": "manual_3d",
        "element_uid": "manual-core-1",
    }
    existing_swm = StudioWorkingModel(
        project_id=proj.id,
        studio_id="structural",
        status="draft",
        working_revision_number=1,
        working_etag='"swm-structural-1-seed"',
        working_doc_sha256="seedsha",
        authoritative_doc_json={
            "schema_version": 1,
            "project_id": proj.id,
            "scenario_id": 1,
            "project_type": "building",
            "units": "metric",
            "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 0.0, "heading_deg": 0.0},
            "generator_parameters": {},
            "components": [manual_core],
            "metadata": {"studio_id": "structural"},
        },
        pending_ai_proposals_json=[],
        updated_by=owner.id,
    )
    db_session.add(existing_swm)
    db_session.commit()

    studio_docs = {
        "architecture": CadDocumentV1(
            studio_id="architecture",
            walls=[
                Wall2D(entity_id="aw-1", element_uid="uid-aw-1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.25, height_m=3.2),
            ],
        ),
        "structural": CadDocumentV1(
            studio_id="structural",
            entities=[
                StructuralGrid2D(entity_id="sg-a", label="A", start=(-2.0, 0.0), end=(8.0, 0.0)),
                StructuralColumn2D(entity_id="sc-1", element_uid="uid-sc-1", center=(0.0, 0.0), height_m=3.6),
                StructuralBeam2D(entity_id="sb-1", element_uid="uid-sb-1", start=(0.0, 0.0), end=(6.0, 0.0), elevation_m=3.6),
                StructuralSlab2D(
                    entity_id="ss-1",
                    element_uid="uid-ss-1",
                    polygon_xy=[(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)],
                    elevation_m=3.6,
                ),
                Footing2D(entity_id="fn-1", element_uid="uid-fn-1", center=(0.0, 0.0)),
            ],
        ),
        "mepf": CadDocumentV1(
            studio_id="mepf",
            entities=[
                MepfDuctRun2D(entity_id="md-1", element_uid="uid-md-1", points=[(0.0, 1.0), (8.0, 1.0)], elevation_m=2.8),
                MepfPipeRun2D(entity_id="mp-1", element_uid="uid-mp-1", points=[(0.0, 3.0), (8.0, 3.0)], service="plumbing"),
                MepfCableTray2D(entity_id="mt-1", element_uid="uid-mt-1", points=[(0.0, 5.0), (8.0, 5.0)]),
                MepfEquipment2D(entity_id="me-1", element_uid="uid-me-1", center=(12.0, 2.0), tag="AHU-01"),
                MepfRiser2D(entity_id="mr-1", element_uid="uid-mr-1", center=(12.0, 6.0), tag="RS-01"),
            ],
        ),
        "civil": CadDocumentV1(
            studio_id="civil",
            entities=[
                CivilAlignment2D(entity_id="ca-1", pis_xy_m=[(0.0, 0.0), (30.0, 0.0)]),
                CivilCorridorEdge2D(entity_id="cc-1", element_uid="uid-cc-1", points=[(0.0, 0.0), (30.0, 0.0)]),
                CivilDrainageNode2D(entity_id="cdn-1", element_uid="uid-cdn-1", center=(5.0, 8.0), node_name="MH-10"),
                CivilDrainagePipe2D(entity_id="cdp-1", element_uid="uid-cdp-1", start=(5.0, 8.0), end=(25.0, 8.0)),
                CivilRetainingWall2D(entity_id="crw-1", element_uid="uid-crw-1", start=(0.0, -8.0), end=(12.0, -8.0)),
                CivilBorehole2D(entity_id="cbh-1", element_uid="uid-cbh-1", position=(15.0, 15.0), borehole_id="BH-1"),
            ],
        ),
    }

    rev_count_before = db_session.query(ModelRevision).filter(ModelRevision.project_id == proj.id).count()

    for studio, doc in studio_docs.items():
        res = project_2d_delta_to_3d_working_model(db_session, proj.id, studio, doc, owner.id)
        assert res["qa_passed"] is True
        swm_doc = res["document"]
        qa = evaluate_pre_save_bim_qa(swm_doc, strict_catalog_identity=True)
        assert qa["passed"] is True, f"{studio} failed strict catalog QA: {qa}"

        # Every synced component must satisfy comp["id"] == element_uid and metadata["element_uid"]
        synced = [c for c in swm_doc["components"] if (c.get("metadata") or {}).get("source") == "cad2d_studio_sync"]
        assert len(synced) > 0
        for comp in synced:
            uid = comp["metadata"]["element_uid"]
            assert comp["id"] == uid
            assert comp["metadata"]["owner_studio"] == studio

    # Structural working model preserved existing non-cad2d component
    struct_swm = (
        db_session.query(StudioWorkingModel)
        .filter(StudioWorkingModel.project_id == proj.id, StudioWorkingModel.studio_id == "structural")
        .one()
    )
    struct_ids = {c["id"] for c in struct_swm.authoritative_doc_json["components"]}
    assert "manual-core-1" in struct_ids
    assert {"uid-sc-1", "uid-sb-1", "uid-ss-1", "uid-fn-1"} <= struct_ids

    # Single-Writer guarantee: no ModelRevision was created by 2D->3D working model sync
    rev_count_after = db_session.query(ModelRevision).filter(ModelRevision.project_id == proj.id).count()
    assert rev_count_after == rev_count_before


def test_3d_to_2d_incremental_sync_with_associativity_and_analytical_separation(db_session):
    proj, owner, *_ = _seed_multistudio_project(db_session)

    # Seed structural 2D document via Cad2DService so Dimension2D persists in the 2D CAS journal
    svc = Cad2DService()
    doc0 = svc.get_document(db_session, proj.id, owner.id, studio_id="structural")
    svc.apply_commands(
        db_session,
        proj.id,
        owner.id,
        studio_id="structural",
        if_match=doc0["cad_etag"],
        commands=[
            {
                "op": "add_structural_beam",
                "entity_id": "sbm-1",
                "element_uid": "uid-beam-alpha",
                "layer": "S-BEAM",
                "start": [0.0, 0.0],
                "end": [6.0, 0.0],
                "elevation_m": 3.6,
            },
            {
                "op": "add_dimension",
                "entity_id": "dim-beam-1",
                "layer": "S-BEAM",
                "p1": [0.0, 0.0],
                "p2": [6.0, 0.0],
                "offset_m": 0.6,
                "associated_entity_ids": ["sbm-1"],
            },
        ],
    )
    seed_doc = CadDocumentV1.model_validate(
        svc.get_document(db_session, proj.id, owner.id, studio_id="structural")["document"]
    )
    sync_2d_3d = project_2d_delta_to_3d_working_model(db_session, proj.id, "structural", seed_doc, owner.id)
    assert sync_2d_3d["synced_component_count"] == 1

    # Now mutate the 3D beam length from 6m to 9m and add a new 3D column
    updated_beam = dict(sync_2d_3d["document"]["components"][0])
    updated_beam["geometry"] = {
        "shape": "box",
        "size": [9.0, 0.35, 0.55],
        "position": [4.5, 0.0, 3.6],
        "rotation_deg": [0.0, 0.0, 0.0],
    }
    new_col = {
        "id": "uid-col-new",
        "name": "C-NEW",
        "category": "column",
        "layer": "columns",
        "catalog_id": "str_rcc_column",
        "variant_id": "RCC-COL-400X400",
        "geometry": {"shape": "box", "size": [0.4, 0.4, 3.6], "position": [9.0, 0.0, 1.8], "rotation_deg": [0, 0, 0]},
        "metadata": {"element_uid": "uid-col-new", "owner_studio": "structural"},
    }

    res_sync = project_3d_delta_to_2d_sheets(
        db_session,
        proj.id,
        "structural",
        [updated_beam, new_col],
        owner.id,
    )
    assert len(res_sync["created_entity_ids"]) == 1
    assert len(res_sync["updated_entity_ids"]) == 1

    doc_after = CadDocumentV1.model_validate(res_sync["document"])
    beam_ent = next(e for e in doc_after.entities if e.element_uid == "uid-beam-alpha")
    assert isinstance(beam_ent, StructuralBeam2D)
    assert abs((beam_ent.end[0] - beam_ent.start[0]) - 9.0) < 1e-4

    # Verify associative dimension & StudioWorkingModel.cad2d_blob_sha256 updated
    dim_ent = next(e for e in doc_after.entities if e.entity_id == "dim-beam-1")
    assert isinstance(dim_ent, Dimension2D)
    assert abs((dim_ent.measured_value or 0.0) - 9.0) < 1e-4

    swm = (
        db_session.query(StudioWorkingModel)
        .filter(StudioWorkingModel.project_id == proj.id, StudioWorkingModel.studio_id == "structural")
        .one()
    )
    assert swm.cad2d_blob_sha256 == res_sync["blob_sha256"]

    # Analytical vs drafting view separation
    views = separate_analytical_and_drafting_views(doc_after)
    assert views["drafting"]["mutable"] is True
    assert views["analytical"]["mutable"] is False
    assert views["analytical"]["view_kind"] == "analytical_read_only"
    assert len(views["analytical"]["members"]) >= 2
    assert all(m["kind"] in ("beam_axis", "column_axis", "hydraulic_link") for m in views["analytical"]["members"])
    assert extract_analytical_overlay(doc_after)["mutable"] is False


def test_federated_2d_underlay_and_model_element_lease_cross_lock(client, db_session):
    proj, owner, struct_ed, mepf_ed, civil_ed, reviewer = _seed_multistudio_project(db_session)

    # Publish 3D components for architecture, mepf, civil into StudioWorkingModel(status="published")
    arch_doc = CadDocumentV1(
        studio_id="architecture",
        walls=[Wall2D(entity_id="w-arch-1", element_uid="uid-w-arch-1", start=(0.0, 0.0), end=(10.0, 0.0), thickness_m=0.25)],
    )
    mepf_doc = CadDocumentV1(
        studio_id="mepf",
        entities=[MepfDuctRun2D(entity_id="d-1", element_uid="uid-d-1", points=[(1.0, 2.0), (9.0, 2.0)])],
    )
    civil_doc = CadDocumentV1(
        studio_id="civil",
        entities=[CivilDrainageNode2D(entity_id="mh-1", element_uid="uid-mh-1", center=(15.0, 5.0))],
    )
    project_2d_delta_to_3d_working_model(db_session, proj.id, "architecture", arch_doc, owner.id)
    project_2d_delta_to_3d_working_model(db_session, proj.id, "mepf", mepf_doc, mepf_ed.id)
    project_2d_delta_to_3d_working_model(db_session, proj.id, "civil", civil_doc, civil_ed.id)
    for sid in ("architecture", "mepf", "civil"):
        swm = (
            db_session.query(StudioWorkingModel)
            .filter(StudioWorkingModel.project_id == proj.id, StudioWorkingModel.studio_id == sid)
            .one()
        )
        swm.status = "published"
    db_session.commit()

    # Structural studio underlay sees architecture, mepf, civil (NOT structural) as read-only editable=False
    r_underlay = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/underlay/federated",
        headers=_auth_header(struct_ed),
    )
    assert r_underlay.status_code == 200
    body = r_underlay.json()
    assert body["studio_id"] == "structural"
    owners = {it["owner_studio"] for it in body["items"]}
    assert owners == {"architecture", "mepf", "civil"}
    assert all(it["editable"] is False for it in body["items"])
    assert all(it.get("element_uid") for it in body["items"])

    # Also test studio-scoped CAD commands, RBAC, and ModelElementLease blocking 2D edit
    r_doc = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/document",
        headers=_auth_header(struct_ed),
    )
    assert r_doc.status_code == 200
    etag0 = r_doc.headers["ETag"]
    assert any(ly["id"] == "S-BEAM" for ly in r_doc.json()["document"]["layers"])

    # Create a structural beam with explicit element_uid
    r_add = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**_auth_header(struct_ed), "If-Match": etag0},
        json={
            "commands": [
                {
                    "op": "add_structural_beam",
                    "entity_id": "sbm-lock-1",
                    "element_uid": "uid-beam-leased",
                    "layer": "S-BEAM",
                    "start": [0.0, 0.0],
                    "end": [6.0, 0.0],
                }
            ]
        },
    )
    assert r_add.status_code == 200, r_add.text
    etag1 = r_add.headers["ETag"]

    # Reviewer RBAC per studio: allowed on S-REVCLOUD, denied on S-BEAM
    r_rev_bad = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**_auth_header(reviewer), "If-Match": etag1},
        json={"commands": [{"op": "add_line", "layer": "S-BEAM", "start": [0, 0], "end": [1, 1]}]},
    )
    assert r_rev_bad.status_code == 403

    r_rev_ok = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**_auth_header(reviewer), "If-Match": etag1},
        json={"commands": [{"op": "add_text", "layer": "S-REVCLOUD", "position": [1, 1], "text": "Check splice"}]},
    )
    assert r_rev_ok.status_code == 200
    etag2 = r_rev_ok.headers["ETag"]

    # Owner acquires a 3D ModelElementLease on uid-beam-leased
    lease = ModelElementLease(
        project_id=proj.id,
        studio_id="structural",
        scope="component",
        target_id="uid-beam-leased",
        holder_user_id=owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db_session.add(lease)
    db_session.commit()

    # Direct assert_no_foreign_locks call must block struct_ed
    with pytest.raises(HTTPException) as exc_info:
        assert_no_foreign_locks(db_session, proj.id, "structural", ["uid-beam-leased"], struct_ed.id)
    assert exc_info.value.status_code == 409

    # HTTP move_entities touching sbm-lock-1 must return 409 MODEL_ELEMENT_LEASED
    r_move_blocked = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**_auth_header(struct_ed), "If-Match": etag2},
        json={"commands": [{"op": "move_entities", "entity_ids": ["sbm-lock-1"], "dx": 1.0, "dy": 0.0}]},
    )
    assert r_move_blocked.status_code == 409
    assert r_move_blocked.json()["detail"]["code"] == "MODEL_ELEMENT_LEASED"

    # Cross-studio isolation: mepf editor can read/write mepf, but not structural
    r_forbidden = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/document",
        headers=_auth_header(mepf_ed),
    )
    assert r_forbidden.status_code == 403

    r_mepf = client.get(
        f"/api/v2/projects/{proj.id}/studios/mepf/cad2d/document",
        headers=_auth_header(mepf_ed),
    )
    assert r_mepf.status_code == 200
    assert r_mepf.json()["journal_seq"] == 0

    # Sync structural 2D via HTTP /bim-sync/commit -> updates StudioWorkingModel (target="working_model")
    r_sync = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/bim-sync/commit",
        headers={**_auth_header(struct_ed), "If-Match": etag2},
        json={"target": "working_model"},
    )
    assert r_sync.status_code == 200, r_sync.text
    assert r_sync.json()["studio_id"] == "structural"
    assert r_sync.json()["qa_passed"] is True

    # Verify publish-batch (json draft preview + zip persisted publication)
    r_pub_json = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/exports/publish-batch?format=json&draft_preview=true",
        headers=_auth_header(struct_ed),
    )
    assert r_pub_json.status_code == 200
    pub_data = r_pub_json.json()
    assert pub_data["studio_id"] == "structural"
    assert pub_data["draft_preview"] is True
    assert pub_data["publications"][0]["cde_state"] == "WIP"
    assert (
        db_session.query(CadSheetPublication)
        .filter(CadSheetPublication.project_id == proj.id, CadSheetPublication.studio_id == "structural")
        .count()
        == 0
    )

    r_pub_zip = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/exports/publish-batch?format=zip&draft_preview=false",
        headers=_auth_header(struct_ed),
    )
    assert r_pub_zip.status_code == 200
    assert r_pub_zip.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r_pub_zip.content))
    assert any(name.endswith(".dxf") for name in zf.namelist())
    pubs = (
        db_session.query(CadSheetPublication)
        .filter(CadSheetPublication.project_id == proj.id, CadSheetPublication.studio_id == "structural")
        .all()
    )
    assert len(pubs) >= 1
    assert pubs[0].studio_id == "structural"

    # Legacy /cad2d/exports/publish-batch still works for architecture
    r_legacy_pub = client.get(
        f"/api/v2/projects/{proj.id}/cad2d/exports/publish-batch?format=json&draft_preview=true",
        headers=_auth_header(owner),
    )
    assert r_legacy_pub.status_code == 200
    assert r_legacy_pub.json()["studio_id"] == "architecture"

    # Unused helper check: build_federated_2d_underlay works directly too
    underlay_mepf = build_federated_2d_underlay(db_session, proj.id, "mepf")
    assert all(it["owner_studio"] != "mepf" for it in underlay_mepf["items"])
    assert set(REVIEWER_WRITABLE_LAYERS_BY_STUDIO.keys()) == set(ALL_STUDIOS)


def test_mirror_entities_discipline_2d_entity_regression(client, db_session):
    """Regression test: mirror_entities on discipline 2D entities uses axis_p1/axis_p2 cleanly."""
    proj, _owner, struct_ed, *_ = _seed_multistudio_project(db_session)
    hdr = _auth_header(struct_ed)

    r_doc = client.get(f"/api/v2/projects/{proj.id}/studios/structural/cad2d/document", headers=hdr)
    assert r_doc.status_code == 200
    etag = r_doc.headers["ETag"]

    r_add = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={
            "commands": [
                {
                    "op": "add_structural_beam",
                    "entity_id": "sbm-mir-1",
                    "element_uid": "uid-beam-mir-1",
                    "layer": "S-BEAM",
                    "start": [1.0, 2.0],
                    "end": [5.0, 2.0],
                }
            ]
        },
    )
    assert r_add.status_code == 200, r_add.text
    etag = r_add.headers["ETag"]

    # Mirror across X-axis (y = 0) with keep_original=True -> creates mirrored copy at y = -2.0
    r_mir_copy = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={
            "commands": [
                {
                    "op": "mirror_entities",
                    "entity_ids": ["sbm-mir-1"],
                    "axis_p1": [0.0, 0.0],
                    "axis_p2": [10.0, 0.0],
                    "keep_original": True,
                }
            ]
        },
    )
    assert r_mir_copy.status_code == 200, r_mir_copy.text
    copy_data = r_mir_copy.json()
    assert len(copy_data["created_ids"]) == 1
    mir_id = copy_data["created_ids"][0]
    mir_ent = next(e for e in copy_data["document"]["entities"] if e["entity_id"] == mir_id)
    assert mir_ent["start"] == pytest.approx([1.0, -2.0])
    assert mir_ent["end"] == pytest.approx([5.0, -2.0])
    etag = r_mir_copy.headers["ETag"]

    # Mirror across Y-axis (x = 0) with keep_original=False -> updates original in place to x in [-5, -1]
    r_mir_in_place = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={
            "commands": [
                {
                    "op": "mirror_entities",
                    "entity_ids": ["sbm-mir-1"],
                    "axis_p1": [0.0, 0.0],
                    "axis_p2": [0.0, 10.0],
                    "keep_original": False,
                }
            ]
        },
    )
    assert r_mir_in_place.status_code == 200, r_mir_in_place.text
    upd_data = r_mir_in_place.json()
    assert upd_data["modified_ids"] == ["sbm-mir-1"]
    orig_ent = next(e for e in upd_data["document"]["entities"] if e["entity_id"] == "sbm-mir-1")
    assert orig_ent["start"] == pytest.approx([-1.0, 2.0])
    assert orig_ent["end"] == pytest.approx([-5.0, 2.0])


def test_sync_3d_to_2d_reads_transform_and_scale_over_geometry(db_session):
    """Regression test: EditableModelComponent dicts use transform.{position,rotation_deg,scale} with geometry.{kind,size}."""
    proj, owner, struct_ed, *_ = _seed_multistudio_project(db_session)

    # Seed an initial structural beam & column in 2D
    svc = Cad2DService()
    doc0 = svc.get_document(db_session, proj.id, struct_ed.id, studio_id="structural")
    r_init = svc.apply_commands(
        db_session,
        proj.id,
        struct_ed.id,
        studio_id="structural",
        if_match=doc0["cad_etag"],
        commands=[
            {
                "op": "add_structural_beam",
                "entity_id": "sbm-xform-1",
                "element_uid": "uid-beam-xform",
                "layer": "S-BEAM",
                "start": [0.0, 0.0],
                "end": [4.0, 0.0],
                "elevation_m": 3.6,
            }
        ],
    )
    assert r_init["journal_seq"] == 1

    # Save 3D draft using canonical EditableModelComponent shape (geometry has NO position/rotation_deg; transform holds them)
    fed_svc = FederatedBimService()
    existing_draft = fed_svc.get_working_state(db_session, proj.id, "structural", struct_ed.id)
    beam_comp = {
        "id": "uid-beam-xform",
        "name": "Beam XForm",
        "category": "beam",
        "layer": "beams",
        "catalog_id": "str_rcc_beam",
        "variant_id": "RCC-BM-300X500",
        "geometry": {"kind": "box", "size": [4.0, 0.30, 0.50]},
        "transform": {
            "position": [10.0, 5.0, 4.2],
            "rotation_deg": [0.0, 0.0, 90.0],
            "scale": [2.0, 1.0, 1.0],
        },
        "material": {"family": "concrete", "grade": "M30"},
        "visible": True,
        "metadata": {"element_uid": "uid-beam-xform", "owner_studio": "structural"},
    }
    new_col_comp = {
        "id": "uid-col-xform",
        "name": "Column XForm",
        "category": "column",
        "layer": "columns",
        "catalog_id": "str_rcc_column",
        "variant_id": "RCC-COL-400X400",
        "geometry": {"kind": "box", "size": [0.40, 0.40, 3.60]},
        "transform": {
            "position": [10.0, 9.0, 1.8],
            "rotation_deg": [0.0, 0.0, 45.0],
            "scale": [1.5, 1.25, 1.0],
        },
        "material": {"family": "concrete", "grade": "M30"},
        "visible": True,
        "metadata": {"element_uid": "uid-col-xform", "owner_studio": "structural"},
    }
    saved = fed_svc.save_draft(
        db_session,
        proj.id,
        "structural",
        StudioDraftSaveRequest(components=[beam_comp, new_col_comp]),
        if_match=existing_draft.working_etag,
        user_id=struct_ed.id,
    )
    assert saved.working_revision_number >= 2

    # save_draft auto-invoked project_3d_delta_to_2d_sheets -> verify 2D document coordinates/dimensions
    doc_after = CadDocumentV1.model_validate(
        svc.get_document(db_session, proj.id, struct_ed.id, studio_id="structural")["document"]
    )

    # Beam: centered at (10, 5), rotated 90 deg, length = 4.0 * scale[0]=2.0 = 8.0m -> (10, 1) to (10, 9)
    beam_2d = next(e for e in doc_after.entities if e.element_uid == "uid-beam-xform")
    assert isinstance(beam_2d, StructuralBeam2D)
    assert beam_2d.start == pytest.approx((10.0, 1.0), abs=1e-4)
    assert beam_2d.end == pytest.approx((10.0, 9.0), abs=1e-4)
    assert beam_2d.elevation_m == pytest.approx(4.2, abs=1e-4)

    # Synthesized column: center at (10, 9), scaled width/depth (0.60, 0.50), rotation 45 deg
    col_2d = next(e for e in doc_after.entities if e.element_uid == "uid-col-xform")
    assert isinstance(col_2d, StructuralColumn2D)
    assert col_2d.center == pytest.approx((10.0, 9.0), abs=1e-4)
    assert col_2d.width_m == pytest.approx(0.60, abs=1e-4)
    assert col_2d.depth_m == pytest.approx(0.50, abs=1e-4)
    assert col_2d.rotation_deg == pytest.approx(45.0, abs=1e-4)

    # Also verify federated 2D underlay sibling path respects transform.{position,rotation_deg,scale}
    swm = (
        db_session.query(StudioWorkingModel)
        .filter(StudioWorkingModel.project_id == proj.id, StudioWorkingModel.studio_id == "structural")
        .one()
    )
    swm.status = "published"
    db_session.commit()
    underlay = build_federated_2d_underlay(db_session, proj.id, "architecture")
    beam_ul = next(it for it in underlay["items"] if it["element_uid"] == "uid-beam-xform")
    assert beam_ul["kind"] == "line"
    assert beam_ul["start"] == pytest.approx([10.0, 1.0], abs=1e-3)
    assert beam_ul["end"] == pytest.approx([10.0, 9.0], abs=1e-3)


# ---------------------------------------------------------------------------
# Wave 3: All 6 CADCraft Regressions Across All 4 Studios + 5-Node DAG + Saga
# ---------------------------------------------------------------------------


def test_wave3_all_6_cadcraft_regressions_and_multistudio_dag(db_session):
    from types import SimpleNamespace
    from app.db.models import ArtifactPublicationJob
    from app.services.assistant.draft_service import AssistantDraftService
    from app.services.assistant.site_tools import stage_dxf_three_way_merge_draft
    from app.services.cad_kernel.bim_sync import build_synced_bim_document
    from app.services.cad_kernel.dxf_codec import export_to_dxf, import_from_dxf
    from app.services.cad_kernel.models import CadSheetSpec, Opening2D
    from app.services.governance.dependency_graph import (
        DRAFT_RECALC_DAG_EDGES,
        StaleDraftVersionError,
        propagate_draft_mutation,
    )

    proj, owner, struct_ed, mepf_ed, civil_ed, _reviewer = _seed_multistudio_project(db_session)
    cad_svc = Cad2DService()
    users_by_studio = {
        "architecture": owner.id,
        "structural": struct_ed.id,
        "mepf": mepf_ed.id,
        "civil": civil_ed.id,
    }

    # Regression 1 & 3: All 4 studios support wall/opening transform + topology BEFORE associativity
    for studio, uid in users_by_studio.items():
        initial_state = cad_svc.get_document(db_session, proj.id, uid, studio_id=studio)
        created = cad_svc.apply_commands(
            db_session,
            proj.id,
            uid,
            commands=[
                {"op": "add_wall", "entity_id": f"{studio}_w_s", "storey_index": 1, "start": [0.0, 0.0], "end": [6.0, 0.0], "thickness_m": 0.23, "height_m": 3.4},
                {"op": "add_wall", "entity_id": f"{studio}_w_e", "storey_index": 1, "start": [6.0, 0.0], "end": [6.0, 4.0], "thickness_m": 0.23, "height_m": 3.4},
                {"op": "add_wall", "entity_id": f"{studio}_w_n", "storey_index": 1, "start": [6.0, 4.0], "end": [0.0, 4.0], "thickness_m": 0.23, "height_m": 3.4},
                {"op": "add_wall", "entity_id": f"{studio}_w_w", "storey_index": 1, "start": [0.0, 4.0], "end": [0.0, 0.0], "thickness_m": 0.23, "height_m": 3.4},
                {"op": "add_opening", "entity_id": f"{studio}_d1", "host_wall_id": f"{studio}_w_s", "opening_kind": "door", "offset_m": 2.0, "width_m": 1.0, "height_m": 2.1, "tag": "D01"},
                {"op": "add_opening", "entity_id": f"{studio}_win1", "host_wall_id": f"{studio}_w_e", "opening_kind": "window", "offset_m": 2.0, "width_m": 1.8, "height_m": 1.4, "tag": "W01"},
                {"op": "add_dimension", "entity_id": f"{studio}_dim1", "p1": [0.0, 4.0], "p2": [6.0, 4.0], "associated_entity_ids": [f"{studio}_w_n"]},
            ],
            if_match=initial_state["cad_etag"],
            studio_id=studio,
            refresh_topology=True,
            recompute_associativity=True,
        )
        doc_st = CadDocumentV1.model_validate(created["document"])
        assert len(doc_st.rooms) >= 1

        # Move north wall by +2m via move_entities -> topology AND associative dim must update in one command
        moved = cad_svc.apply_commands(
            db_session,
            proj.id,
            uid,
            commands=[{"op": "move_entities", "entity_ids": [f"{studio}_w_n"], "dx": 0.0, "dy": 2.0}],
            if_match=created["cad_etag"],
            studio_id=studio,
            refresh_topology=True,
            recompute_associativity=True,
        )
        assert moved["journal_seq"] == created["journal_seq"] + 1

    # Regression 2: BIM sync preserves storey_index, facade orientation, real door/window variants + tags
    arch_doc = CadDocumentV1.model_validate(
        cad_svc.get_document(db_session, proj.id, owner.id, studio_id="architecture")["document"]
    )
    bim_prev = cad_svc.preview_bim_sync(db_session, proj.id, owner.id, studio_id="architecture")
    assert bim_prev["bim_qa_preview"]["passed"] is True
    doc_3d, _tel = build_synced_bim_document(
        project=proj,
        scenario_id=None,
        cad_doc=arch_doc,
        head_rev=None,
        collaborative_mode=False,
        role="owner",
    )
    comps = doc_3d["components"]
    door_c = next(c for c in comps if c["id"] == "arch-op-architecture_d1")
    win_c = next(c for c in comps if c["id"] == "arch-op-architecture_win1")
    door_spec = next(o for o in doc_3d["openings"] if o["opening_id"] == "architecture_d1")
    win_spec = next(o for o in doc_3d["openings"] if o["opening_id"] == "architecture_win1")
    assert door_c["catalog_id"] == "arch_door_assembly"
    assert door_spec["variant_id"] == "DOOR-RES-1000X2100"
    assert "DOOR-RES-1000X2100" in str(door_c)
    assert door_c["metadata"]["storey_index"] == 1
    assert door_c["metadata"]["tag"] == "D01"
    assert door_spec["facade_cardinal"] == "S"
    assert win_c["catalog_id"] == "arch_window_assembly"
    assert win_spec["variant_id"] == "WIN-SLIDE-1800X1400"
    assert "WIN-SLIDE-1800X1400" in str(win_c)
    assert win_spec["facade_cardinal"] == "E"

    # Regression 4: Minimum 5-node in-draft DAG recalculation + stale draft version guard
    assert len(DRAFT_RECALC_DAG_EDGES) == 4
    dag_res = propagate_draft_mutation(
        draft_id="drft_chk_5node",
        expected_draft_version=1,
        state={"cad_doc": arch_doc, "db": db_session, "user_id": owner.id},
    )
    assert dag_res["recalculated_nodes"] == [
        "arch_2d_walls_openings",
        "arch_room_topology",
        "mepf_clearance_check",
        "boq_quantities",
        "cost_estimate",
    ]
    assert dag_res["elapsed_ms"] < 1500.0
    with pytest.raises(StaleDraftVersionError):
        propagate_draft_mutation(
            draft_id="drft_chk_5node",
            expected_draft_version=1,
            actual_draft_version=2,
            state={"cad_doc": arch_doc},
        )

    # Regression 5 & 6: 3-way DXF merge draft -> resolve_conflict (no ModelRevision write) -> accept_draft stages DXF+PDF outbox jobs
    incoming_doc = arch_doc.model_copy(deep=True)
    incoming_doc.sheets = [CadSheetSpec(sheet_id="A-101", title="Plan", paper_size="A3", scale_label="1:100")]
    for w in incoming_doc.walls:
        if w.entity_id == "architecture_w_s":
            w.end = (7.5, 0.0)
    mine_doc = arch_doc.model_copy(deep=True)
    for w in mine_doc.walls:
        if w.entity_id == "architecture_w_s":
            w.end = (6.5, 0.0)

    revs_before = db_session.query(ModelRevision).filter(ModelRevision.project_id == proj.id).count()
    staged = stage_dxf_three_way_merge_draft(
        db_session,
        owner=owner.id,
        request=SimpleNamespace(project_id=proj.id, pre_conversation_id=None, draft_id=None, attachment_ids=[]),
        project_id=proj.id,
        base_doc=arch_doc,
        current_doc=mine_doc,
        incoming_dxf_or_doc=incoming_doc,
        studio_id="architecture",
    )
    assert len(staged["conflicts"]) == 1
    cid = staged["conflicts"][0]["conflictId"]
    draft_svc = AssistantDraftService()
    resolved = draft_svc.resolve_conflict(
        db_session,
        owner.id,
        staged["draftId"],
        cid,
        "use_ai",
        expected_draft_version=1,
    )
    assert resolved["draft"]["status"] == "ACTIVE"
    assert resolved["staged2dSummary"]["recalculation_summary"]["recalculated_nodes"] == [
        "arch_2d_walls_openings",
        "arch_room_topology",
        "mepf_clearance_check",
        "boq_quantities",
        "cost_estimate",
    ]
    # Zero ModelRevision writes during draft staging or conflict resolution
    assert db_session.query(ModelRevision).filter(ModelRevision.project_id == proj.id).count() == revs_before

    # Accept staged draft -> Phase A/B/C stages & publishes DXF + PDF ArtifactPublicationJob rows
    receipt = draft_svc.accept_draft(
        db_session,
        owner.id,
        staged["draftId"],
        client_request_id="w3-merge-accept-1",
        target="project_head",
        expected_package_hash=staged["packageHash"],
    )
    assert receipt["publicationState"] == "PUBLISHED"
    jobs = (
        db_session.query(ArtifactPublicationJob)
        .filter(ArtifactPublicationJob.receipt_id == receipt["receiptId"])
        .all()
    )
    kinds = {j.artifact_kind for j in jobs}
    assert {"dxf", "pdf"}.issubset(kinds)
    assert all(j.status == "PUBLISHED" and j.expected_bytes > 0 for j in jobs)


def test_wave3_array_entities_and_parse_command_line_walls_touched_all_studios(db_session):
    """array_entities & parse_command_line mutating walls must trigger walls_touched=True across all 4 studios."""
    proj, owner, struct_ed, mepf_ed, civil_ed, _reviewer = _seed_multistudio_project(db_session)
    cad_svc = Cad2DService()
    users_by_studio = {
        "architecture": owner.id,
        "structural": struct_ed.id,
        "mepf": mepf_ed.id,
        "civil": civil_ed.id,
    }

    for studio, uid in users_by_studio.items():
        st0 = cad_svc.get_document(db_session, proj.id, uid, studio_id=studio)
        r1 = cad_svc.apply_commands(
            db_session,
            proj.id,
            uid,
            commands=[
                {"op": "add_wall", "entity_id": f"{studio}_arr_w_s", "start": [0.0, 0.0], "end": [5.0, 0.0], "thickness_m": 0.2},
                {"op": "add_wall", "entity_id": f"{studio}_arr_w_e", "start": [5.0, 0.0], "end": [5.0, 4.0], "thickness_m": 0.2},
                {"op": "add_wall", "entity_id": f"{studio}_arr_w_n", "start": [5.0, 4.0], "end": [0.0, 4.0], "thickness_m": 0.2},
                {"op": "add_wall", "entity_id": f"{studio}_arr_w_w", "start": [0.0, 4.0], "end": [0.0, 0.0], "thickness_m": 0.2},
            ],
            if_match=st0["cad_etag"],
            studio_id=studio,
            refresh_topology=True,
        )
        doc_r1 = CadDocumentV1.model_validate(r1["document"])
        assert len(doc_r1.rooms) == 1

        # Rectangular array creates a 2nd closed bay adjacent at x=[10..15] -> walls_touched=True creates 2nd room!
        r2 = cad_svc.apply_commands(
            db_session,
            proj.id,
            uid,
            commands=[
                {
                    "op": "array_entities",
                    "entity_ids": [f"{studio}_arr_w_s", f"{studio}_arr_w_e", f"{studio}_arr_w_n", f"{studio}_arr_w_w"],
                    "array_kind": "rectangular",
                    "rows": 1,
                    "cols": 2,
                    "row_spacing_m": 0.0,
                    "col_spacing_m": 10.0,
                }
            ],
            if_match=r1["cad_etag"],
            studio_id=studio,
            refresh_topology=True,
        )
        doc_r2 = CadDocumentV1.model_validate(r2["document"])
        assert len(doc_r2.rooms) == 2

        # parse_command_line moving closing north wall away opens first room -> walls_touched=True leaves only 2nd room!
        r3 = cad_svc.apply_commands(
            db_session,
            proj.id,
            uid,
            commands=[{"op": "parse_command_line", "command_line": f"M {studio}_arr_w_n 0,2.0"}],
            if_match=r2["cad_etag"],
            studio_id=studio,
            refresh_topology=True,
        )
        doc_r3 = CadDocumentV1.model_validate(r3["document"])
        assert len(doc_r3.rooms) == 1
