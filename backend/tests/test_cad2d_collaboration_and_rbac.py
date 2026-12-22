"""Tests for Wave 2: 2D CAD Collaboration API, Two-Tier CAS, If-Match, RBAC, Locks & Pure-Stdlib PDF Underlay."""

from __future__ import annotations

import io
import json
import math
import sys
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.models import (
    CadCommandJournal,
    CadDocumentBlob,
    CadEntityLock,
    CadExternalRef,
    CadSheetPublication,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    User,
)
from app.db.readiness import relational_contract_errors, schema_contract_errors
from app.services.cad_kernel.dxf_codec import export_to_dxf
from app.services.cad_kernel.models import CadDocumentV1, Line2D
from app.services.cad_kernel.pdf_vector_underlay import extract_pdf_vector_underlay
from app.services.cad_kernel.transactions import CadCommandDispatcher
from app.services.ingestion.store import MAX_ATTACHMENT_BYTES


def _seed_project_and_users(db_session):
    owner = db_session.get(User, 1)
    if owner is None:
        owner = User(id=1, name="Owner", email="owner@cad2d.test", role="admin", plan="admin")
        db_session.add(owner)

    editor = db_session.get(User, 2)
    if editor is None:
        editor = User(id=2, name="Arch Editor", email="editor@cad2d.test", role="user", plan="free")
        db_session.add(editor)

    reviewer = db_session.get(User, 3)
    if reviewer is None:
        reviewer = User(id=3, name="Reviewer", email="reviewer@cad2d.test", role="user", plan="free")
        db_session.add(reviewer)

    viewer = db_session.get(User, 4)
    if viewer is None:
        viewer = User(id=4, name="Viewer", email="viewer@cad2d.test", role="user", plan="free")
        db_session.add(viewer)

    outsider = db_session.get(User, 5)
    if outsider is None:
        outsider = User(id=5, name="Outsider", email="outsider@cad2d.test", role="user", plan="free")
        db_session.add(outsider)

    struct_only_editor = db_session.get(User, 6)
    if struct_only_editor is None:
        struct_only_editor = User(id=6, name="Struct Editor", email="struct@cad2d.test", role="user", plan="free")
        db_session.add(struct_only_editor)

    db_session.flush()

    p1 = Project(
        user_id=owner.id,
        name="Blank 2D CAD Project",
        project_type="unclassified",
        center_lat=12.97,
        center_lng=77.59,
    )
    p2 = Project(
        user_id=owner.id,
        name="Second Tenant CAD Project",
        project_type="unclassified",
        center_lat=13.00,
        center_lng=77.60,
    )
    db_session.add_all([p1, p2])
    db_session.flush()

    upsert_project_member(db_session, p1, editor.id, "editor", ["architecture"])
    upsert_project_member(db_session, p1, reviewer.id, "reviewer", [])
    upsert_project_member(db_session, p1, viewer.id, "viewer", ["architecture"])
    upsert_project_member(db_session, p1, struct_only_editor.id, "editor", ["structural"])
    db_session.commit()
    return p1, p2, owner, editor, reviewer, viewer, outsider, struct_only_editor


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


# ---------------------------------------------------------------------------
# 1. F2: Blank-Project Auto-Bootstrap & 2D-Only Checkpoint vs 3D QA Enforce
# ---------------------------------------------------------------------------


def test_blank_project_bootstrap_and_2d_only_checkpoint(client, db_session):
    p1, _p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)

    # Blank project starts with zero DesignScenario / ProjectHead
    assert db_session.query(DesignScenario).filter_by(project_id=p1.id).count() == 0
    assert db_session.get(ProjectHead, p1.id) is None

    doc_resp = client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr)
    assert doc_resp.status_code == 200, doc_resp.text
    doc_data = doc_resp.json()
    assert doc_data["journal_seq"] == 0
    assert doc_data["drift_detected"] is False
    etag0 = doc_data["cad_etag"]
    assert doc_resp.headers.get("ETag") == etag0

    # Add a 2D line via commands
    cmd_resp = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag0},
        json={
            "command_id": "cmd-line-1",
            "commands": [
                {"op": "add_line", "entity_id": "ln_1", "layer": "A-WALL", "start": [0.0, 0.0], "end": [6.0, 0.0]},
            ],
        },
    )
    assert cmd_resp.status_code == 200, cmd_resp.text
    cmd_data = cmd_resp.json()
    assert cmd_data["journal_seq"] == 1
    etag1 = cmd_data["cad_etag"]
    assert etag1 != etag0

    # Verify cad2d.delta_applied ProjectEvent was emitted
    ev = db_session.query(ProjectEvent).filter_by(project_id=p1.id, event_type="cad2d.delta_applied").one()
    assert ev.etag == etag1
    assert ev.payload_json["journal_seq"] == 1

    # Checkpoint succeeds (200 OK) on blank 2D-only project without BIM_QA_FAILED or 404
    chk_resp = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/checkpoint",
        headers={**hdr, "If-Match": etag1},
        json={"prompt": "Initial 2D floorplan draft"},
    )
    assert chk_resp.status_code == 200, chk_resp.text
    chk_data = chk_resp.json()
    assert chk_data["bim_qa_mode"] == "none"
    assert chk_data["revision_id"] > 0
    assert chk_data["drift_detected"] is False

    # Verify DesignScenario & ProjectHead auto-bootstrapped and metadata.cad_2d_ref stamped
    assert db_session.query(DesignScenario).filter_by(project_id=p1.id).count() == 1
    head = db_session.get(ProjectHead, p1.id)
    assert head is not None and head.head_revision_id == chk_data["revision_id"]
    rev = db_session.get(ModelRevision, chk_data["revision_id"])
    assert rev is not None
    assert rev.document_json["components"] == []
    assert rev.document_json["metadata"]["cad_2d_ref"]["journal_seq"] == 1
    assert rev.document_json["metadata"]["cad_2d_ref"]["blob_sha256"] == cmd_data["blob_sha256"]

    # Reject invalid 2D geometry (zero-length wall injected into blob or invalid command) with 422
    bad_cmd = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag1},
        json={"commands": [{"op": "add_line", "entity_id": "ln_bad", "start": [1.0, 1.0], "end": [1.0, 1.0]}]},
    )
    assert bad_cmd.status_code == 200  # Line2D schema allows coincident pts; verifier catches zero length!
    etag2 = bad_cmd.json()["cad_etag"]
    bad_chk = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/checkpoint",
        headers={**hdr, "If-Match": etag2},
        json={},
    )
    assert bad_chk.status_code == 422
    assert bad_chk.json()["detail"]["code"] == "CAD2D_VERIFICATION_FAILED"

    # Undo bad line, then simulate 3D component present on head revision -> bim_qa_mode="enforce" runs
    undo_resp = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/undo",
        headers={**hdr, "If-Match": etag2},
    )
    assert undo_resp.status_code == 200
    etag3 = undo_resp.json()["cad_etag"]

    # Add an invalid 3D component onto rev to confirm checkpoint enforces 6-gate BIM QA when components != []
    bad_3d_doc = dict(rev.document_json)
    bad_3d_doc["components"] = [
        {
            "id": "unregistered-box",
            "name": "Bogus Box",
            "category": "beam",
            "geometry": {"kind": "box", "size": [1.0, 1.0, 1.0]},
            "transform": {"position": [0.0, 0.0, 50.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"family": "concrete", "color": "#cccccc"},
        }
    ]
    rev.document_json = bad_3d_doc
    db_session.commit()

    enforced_chk = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/checkpoint",
        headers={**hdr, "If-Match": etag3},
        json={},
    )
    assert enforced_chk.status_code == 422
    assert enforced_chk.json()["detail"]["code"] == "BIM_QA_FAILED"


# ---------------------------------------------------------------------------
# 2. F6: Multi-Tenant Composite PK (project_id, blob_sha256) & Alembic 017 Parity
# ---------------------------------------------------------------------------


def test_f6_composite_pk_multi_tenant_isolation_and_schema_parity(client, db_session, tmp_path):
    p1, p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)

    # Identical 2D stroke on Project 1 and Project 2 -> identical blob_sha256, isolated rows
    for pid in (p1.id, p2.id):
        g = client.get(f"/api/v2/projects/{pid}/cad2d/document", headers=hdr).json()
        r = client.post(
            f"/api/v2/projects/{pid}/cad2d/commands",
            headers={**hdr, "If-Match": g["cad_etag"]},
            json={"commands": [{"op": "add_line", "entity_id": "shared_id", "start": [0.0, 0.0], "end": [4.0, 0.0]}]},
        )
        assert r.status_code == 200

    blobs_p1 = db_session.query(CadDocumentBlob).filter_by(project_id=p1.id).all()
    blobs_p2 = db_session.query(CadDocumentBlob).filter_by(project_id=p2.id).all()
    assert len(blobs_p1) == 2 and len(blobs_p2) == 2
    shas_p1 = {b.blob_sha256 for b in blobs_p1}
    shas_p2 = {b.blob_sha256 for b in blobs_p2}
    assert shas_p1 == shas_p2

    # Deleting Project 1 must leave Project 2's blobs intact (tenant isolation)
    db_session.query(CadDocumentBlob).filter_by(project_id=p1.id).delete()
    db_session.commit()
    assert db_session.query(CadDocumentBlob).filter_by(project_id=p1.id).count() == 0
    assert db_session.query(CadDocumentBlob).filter_by(project_id=p2.id).count() == 2

    # Verify Alembic 017 ORM / schema relational parity via readiness.py
    engine = db_session.get_bind()
    inspector = inspect(engine)
    for tbl_name in ("cad_document_blobs", "cad_command_journal", "cad_entity_locks", "cad_external_refs", "cad_sheet_publications"):
        assert inspector.has_table(tbl_name)
    pk_cols = tuple(inspector.get_pk_constraint("cad_document_blobs").get("constrained_columns") or ())
    assert pk_cols == ("project_id", "blob_sha256")
    assert relational_contract_errors(inspector, CadDocumentBlob.__table__) == []
    assert relational_contract_errors(inspector, CadCommandJournal.__table__) == []
    assert relational_contract_errors(inspector, CadEntityLock.__table__) == []
    assert relational_contract_errors(inspector, CadExternalRef.__table__) == []
    # Verify schema_contract_errors fails closed on non-PostgreSQL and matches Base.metadata on Alembic 017
    with engine.connect() as conn:
        assert schema_contract_errors(conn, CadDocumentBlob.metadata, "test", {"017"}) == ["POSTGRESQL_REQUIRED"]


# ---------------------------------------------------------------------------
# 3. F11: Mandatory If-Match (428 / 412) Across ALL Mutating Endpoints & Undo/Redo & Drift Reconcile
# ---------------------------------------------------------------------------


def test_mandatory_if_match_428_and_412_across_all_mutating_endpoints(client, db_session):
    p1, _p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)
    stale_hdr = {**hdr, "If-Match": '"cad-stale-etag"'}

    mutating_calls = [
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/commands", {"json": {"commands": [{"op": "add_line", "start": [0, 0], "end": [1, 0]}]}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/checkpoint", {"json": {}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/undo", {"json": {}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/redo", {"json": {}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/reconcile-head", {"json": {"mode": "advance_revision_to_2d"}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/sheets/sheet-a2", {"json": {"title": "A2 Plan"}}),
        ("DELETE", f"/api/v2/projects/{p1.id}/cad2d/sheets/sheet-plan-0", {}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/xrefs/attach", {"json": {"xref_id": "xr1", "source_ref_id": "s1"}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/xrefs/xr1/bind", {}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/underlays/calibrate", {"json": {"pts_src": [[0, 0], [1, 0]], "pts_dst": [[0, 0], [2, 0]]}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/wasm-bridge/diff", {"json": {"dxf_text": export_to_dxf(CadDocumentV1())}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/bim-sync/commit", {"json": {}}),
        ("POST", f"/api/v2/projects/{p1.id}/cad2d/import", {"files": {"file": ("plan.dxf", export_to_dxf(CadDocumentV1(), as_bytes=True), "application/dxf")}}),
    ]

    for method, url, kwargs in mutating_calls:
        r_missing = client.request(method, url, headers=hdr, **kwargs)
        assert r_missing.status_code == 428, f"{method} {url} missing If-Match -> {r_missing.status_code}: {r_missing.text}"

        r_empty = client.request(method, url, headers={**hdr, "If-Match": "   "}, **kwargs)
        assert r_empty.status_code == 428, f"{method} {url} empty If-Match -> {r_empty.status_code}"

        r_stale = client.request(method, url, headers=stale_hdr, **kwargs)
        assert r_stale.status_code == 412, f"{method} {url} stale If-Match -> {r_stale.status_code}: {r_stale.text}"


def test_undo_redo_and_3d_undo_drift_reconciliation(client, db_session):
    p1, _p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)

    etag = client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr).json()["cad_etag"]

    # Stroke 1 -> Checkpoint R1
    r1_cmd = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={"commands": [{"op": "add_line", "entity_id": "ln_a", "start": [0, 0], "end": [5, 0]}]},
    )
    assert r1_cmd.status_code == 200
    etag = r1_cmd.json()["cad_etag"]
    chk1 = client.post(f"/api/v2/projects/{p1.id}/cad2d/checkpoint", headers={**hdr, "If-Match": etag}, json={})
    assert chk1.status_code == 200
    rev1_id = chk1.json()["revision_id"]

    # Stroke 2 -> Undo -> Redo -> Checkpoint R2
    r2_cmd = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={"commands": [{"op": "add_line", "entity_id": "ln_b", "start": [5, 0], "end": [5, 4]}]},
    )
    etag = r2_cmd.json()["cad_etag"]
    assert len(r2_cmd.json()["document"]["entities"]) == 2

    u = client.post(f"/api/v2/projects/{p1.id}/cad2d/undo", headers={**hdr, "If-Match": etag})
    assert u.status_code == 200
    etag = u.json()["cad_etag"]
    assert len(u.json()["document"]["entities"]) == 1

    rd = client.post(f"/api/v2/projects/{p1.id}/cad2d/redo", headers={**hdr, "If-Match": etag})
    assert rd.status_code == 200
    etag = rd.json()["cad_etag"]
    assert len(rd.json()["document"]["entities"]) == 2

    chk2 = client.post(f"/api/v2/projects/{p1.id}/cad2d/checkpoint", headers={**hdr, "If-Match": etag}, json={})
    assert chk2.status_code == 200
    rev2_id = chk2.json()["revision_id"]
    assert rev2_id != rev1_id

    # Simulate 3D pipeline undo reverting ProjectHead back to R1 (journal_seq=4 vs R1 cad_2d_ref.journal_seq=1)
    head = db_session.get(ProjectHead, p1.id)
    head.head_revision_id = rev1_id
    db_session.commit()

    drifted = client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr).json()
    assert drifted["drift_detected"] is True
    assert drifted["journal_seq"] == 4

    # Mode 1: restore_2d_to_revision -> restores 2D doc back to R1 (1 entity) & clears drift
    rec_restore = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/reconcile-head",
        headers={**hdr, "If-Match": drifted["cad_etag"]},
        json={"mode": "restore_2d_to_revision"},
    )
    assert rec_restore.status_code == 200, rec_restore.text
    assert rec_restore.json()["drift_detected"] is False
    assert len(rec_restore.json()["document"]["entities"]) == 1
    etag = rec_restore.json()["cad_etag"]

    # Add stroke again -> drift becomes True (head is still R1 while journal moved ahead) -> advance_revision_to_2d
    r3_cmd = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={"commands": [{"op": "add_line", "entity_id": "ln_c", "start": [0, 4], "end": [5, 4]}]},
    )
    etag = r3_cmd.json()["cad_etag"]
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr).json()["drift_detected"] is True

    rec_adv = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/reconcile-head",
        headers={**hdr, "If-Match": etag},
        json={"mode": "advance_revision_to_2d"},
    )
    assert rec_adv.status_code == 200, rec_adv.text
    assert rec_adv.json()["drift_detected"] is False
    assert rec_adv.json()["revision_id"] > rev2_id
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr).json()["drift_detected"] is False


# ---------------------------------------------------------------------------
# 4. RBAC (Viewer / Reviewer / Editor / Owner) & Lease Locks (409 / Force-Unlock)
# ---------------------------------------------------------------------------


def test_rbac_roles_and_lease_locks(client, db_session):
    p1, _p2, owner, editor, reviewer, viewer, outsider, struct_editor = _seed_project_and_users(db_session)

    # Outsider cannot even read (404)
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=_auth(outsider)).status_code == 404

    # Studio-scoped editor without 'architecture' denied (403)
    etag = client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=_auth(owner)).json()["cad_etag"]
    r_struct = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(struct_editor), "If-Match": etag},
        json={"commands": [{"op": "add_line", "layer": "A-WALL", "start": [0, 0], "end": [2, 0]}]},
    )
    assert r_struct.status_code == 403

    # Viewer can read & export (publish=false), cannot publish (publish=true -> 403) or mutate
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=_auth(viewer)).status_code == 200
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.dxf", headers=_auth(viewer)).status_code == 200
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.pdf?publish=false", headers=_auth(viewer)).status_code == 200
    assert client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.pdf?publish=true", headers=_auth(viewer)).status_code == 403
    assert db_session.query(CadSheetPublication).filter_by(project_id=p1.id).count() == 0

    # Editor succeeds on publish=true and records CadSheetPublication
    ed_pub = client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.pdf?publish=true", headers=_auth(editor))
    assert ed_pub.status_code == 200, ed_pub.text
    assert db_session.query(CadSheetPublication).filter_by(project_id=p1.id).count() == 1
    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(viewer), "If-Match": etag},
        json={"commands": [{"op": "add_line", "start": [0, 0], "end": [2, 0]}]},
    ).status_code == 403

    # Reviewer CAN add revision cloud on A-REVCLOUD & markup on A-MARKUP, CANNOT draw walls or edit layer 0
    rev_ok = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(reviewer), "If-Match": etag},
        json={
            "commands": [
                {
                    "op": "add_revision_cloud",
                    "entity_id": "rc_1",
                    "layer": "A-REVCLOUD",
                    "vertices": [[0, 0], [2, 0], [2, 2]],
                },
                {
                    "op": "add_text",
                    "entity_id": "mk_1",
                    "layer": "A-MARKUP",
                    "position": [1.0, 1.0],
                    "text": "Check clearance",
                },
            ]
        },
    )
    assert rev_ok.status_code == 200, rev_ok.text
    etag = rev_ok.json()["cad_etag"]

    rev_denied = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(reviewer), "If-Match": etag},
        json={"commands": [{"op": "add_wall", "start": [0, 0], "end": [4, 0], "thickness_m": 0.23}]},
    )
    assert rev_denied.status_code == 403

    # Editor draws a line on A-WALL, cannot freeze sheet or bind XREF
    ed_ok = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(editor), "If-Match": etag},
        json={"commands": [{"op": "add_line", "entity_id": "ed_ln", "layer": "A-WALL", "start": [0, 0], "end": [5, 0]}]},
    )
    assert ed_ok.status_code == 200, ed_ok.text
    etag = ed_ok.json()["cad_etag"]

    # Editor cannot freeze sheet (403); Owner can freeze sheet (200), after which Editor is blocked (403)
    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/sheets/sheet-plan-0",
        headers={**_auth(editor), "If-Match": etag},
        json={"frozen": True},
    ).status_code == 403

    freeze_ok = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/sheets/sheet-plan-0",
        headers={**_auth(owner), "If-Match": etag},
        json={"frozen": True},
    )
    assert freeze_ok.status_code == 200
    etag = freeze_ok.json()["cad_etag"]

    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(editor), "If-Match": etag},
        json={"commands": [{"op": "add_line", "layer": "A-WALL", "start": [0, 1], "end": [3, 1]}]},
    ).status_code == 403

    unfreeze_ok = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/sheets/sheet-plan-0",
        headers={**_auth(owner), "If-Match": etag},
        json={"frozen": False},
    )
    assert unfreeze_ok.status_code == 200
    etag = unfreeze_ok.json()["cad_etag"]

    # XREF attach (editor OK) vs XREF bind (owner only)
    xr_attach = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/xrefs/attach",
        headers={**_auth(editor), "If-Match": etag},
        json={"xref_id": "xref-grid", "mode": "overlay", "source_ref_id": "sheet-grid"},
    )
    assert xr_attach.status_code == 200
    etag = xr_attach.json()["cad_etag"]

    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/xrefs/xref-grid/bind",
        headers={**_auth(editor), "If-Match": etag},
    ).status_code == 403

    xr_bind = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/xrefs/xref-grid/bind",
        headers={**_auth(owner), "If-Match": etag},
    )
    assert xr_bind.status_code == 200
    assert xr_bind.json()["mode"] == "bind"
    etag = xr_bind.json()["cad_etag"]

    # Lease locks: editor acquires lock on ed_ln -> owner gets 409 on acquire & 409 on edit
    lk = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/locks/acquire",
        headers=_auth(editor),
        json={"target_kind": "entity", "target_id": "ed_ln", "ttl_seconds": 60},
    )
    assert lk.status_code == 200

    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/locks/acquire",
        headers=_auth(owner),
        json={"target_kind": "entity", "target_id": "ed_ln"},
    ).status_code == 409

    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(owner), "If-Match": etag},
        json={"commands": [{"op": "move_entities", "entity_ids": ["ed_ln"], "dx": 1.0, "dy": 0.0}]},
    ).status_code == 409

    # Non-owner cannot force-unlock; owner CAN force-unlock
    assert client.post(
        f"/api/v2/projects/{p1.id}/cad2d/locks/release",
        headers=_auth(reviewer),
        json={"target_kind": "entity", "target_id": "ed_ln", "force": True},
    ).status_code == 403

    rel = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/locks/release",
        headers=_auth(owner),
        json={"target_kind": "entity", "target_id": "ed_ln", "force": True},
    )
    assert rel.status_code == 200 and rel.json()["forced"] is True

    # TTL expiry automatically frees lock
    expired_lock = CadEntityLock(
        project_id=p1.id,
        target_kind="entity",
        target_id="ed_ln",
        holder_user_id=editor.id,
        studio_id="architecture",
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
    )
    db_session.add(expired_lock)
    db_session.commit()

    mv_ok = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**_auth(owner), "If-Match": etag},
        json={"commands": [{"op": "move_entities", "entity_ids": ["ed_ln"], "dx": 1.0, "dy": 0.0}]},
    )
    assert mv_ok.status_code == 200


# ---------------------------------------------------------------------------
# 5. F14: Pure-Stdlib PDF Vector Underlay Parser (Zero pypdf/PyPDF2/fitz/pymupdf)
# ---------------------------------------------------------------------------


def _build_ctm_vector_pdf() -> bytes:
    stream_txt = (
        "q\n"
        "1 0 0 1 100 200 cm\n"
        "2 0 0 2 0 0 cm\n"
        "0 0 m 50 0 l S\n"
        "0 0 50 25 re S\n"
        "0 0 m 10 20 30 20 40 0 c S\n"
        "Q\n"
    ).encode("latin-1")
    compressed = zlib.compress(stream_txt)
    pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n"
        b"4 0 obj << /Filter /FlateDecode /Length "
        + str(len(compressed)).encode("ascii")
        + b" >>\nstream\n"
        + compressed
        + b"\nendstream endobj\n%%EOF\n"
    )
    return pdf


def test_f14_pure_stdlib_pdf_vector_underlay_with_blocked_libs(monkeypatch):
    for blocked in ("pypdf", "pypdf2", "PyPDF2", "fitz", "pymupdf"):
        monkeypatch.setitem(sys.modules, blocked, None)

    pdf_bytes = _build_ctm_vector_pdf()
    res = extract_pdf_vector_underlay(pdf_bytes, unit_scale_m=1.0)
    assert res["is_vector"] is True
    assert res["path_count"] == 3  # 1 Line2D + 1 rect Polyline2D + 1 cubic Bezier Polyline2D
    assert isinstance(res["entities"][0], Line2D)
    # CTM translated (0,0)->(100,200) and scaled (50,0)->(100,0) => (100,200)->(200,200)
    assert math.isclose(res["entities"][0].start[0], 100.0, abs_tol=1e-6)
    assert math.isclose(res["entities"][0].start[1], 200.0, abs_tol=1e-6)
    assert math.isclose(res["entities"][0].end[0], 200.0, abs_tol=1e-6)
    assert math.isclose(res["entities"][0].end[1], 200.0, abs_tol=1e-6)
    assert res["bbox"][0] == pytest.approx(100.0)
    assert res["bbox"][1] == pytest.approx(200.0)
    assert res["bbox"][2] == pytest.approx(200.0)
    assert res["bbox"][3] >= 250.0


# ---------------------------------------------------------------------------
# 6. Import (> 25 MB Rejection), Calibration, WASM Bridge Diff, Exports (503 Honest), & Alias Routes
# ---------------------------------------------------------------------------


def test_import_limit_calibration_wasm_diff_exports_and_aliases(client, db_session, tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    p1, _p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)

    # Alias route parity check + engines status
    eng_resp = client.get(f"/api/v2/projects/{p1.id}/cad2d/engines", headers=hdr)
    assert eng_resp.status_code == 200, eng_resp.text
    eng_ids = {e["engine_id"] for e in eng_resp.json()["engines"]}
    assert {"ezdxf", "reportlab", "struvocivil-svg"}.issubset(eng_ids)

    alias_doc = client.get(f"/api/projects/{p1.id}/studios/architecture/cad2d/document", headers=hdr)
    assert alias_doc.status_code == 200, alias_doc.text
    etag = alias_doc.json()["cad_etag"]

    # > 25 MB upload rejected with 413
    oversized = b"%PDF-1.4\n" + (b"0" * (MAX_ATTACHMENT_BYTES + 1024))
    imp_big = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/import",
        headers={**hdr, "If-Match": etag},
        files={"file": ("huge.pdf", oversized, "application/pdf")},
    )
    assert imp_big.status_code == 413

    # Vector PDF import via pure-stdlib parser
    pdf_bytes = _build_ctm_vector_pdf()
    imp_pdf = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/import",
        headers={**hdr, "If-Match": etag},
        files={"file": ("underlay.pdf", pdf_bytes, "application/pdf")},
    )
    assert imp_pdf.status_code == 200, imp_pdf.text
    assert imp_pdf.json()["extracted"]["path_count"] == 3
    ul_id = imp_pdf.json()["extracted"]["underlay_id"]
    etag = imp_pdf.json()["cad_etag"]

    # 2-point underlay calibration
    cal = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/underlays/calibrate",
        headers={**hdr, "If-Match": etag},
        json={"underlay_id": ul_id, "pts_src": [[0.0, 0.0], [2.0, 0.0]], "pts_dst": [[10.0, 5.0], [10.0, 15.0]]},
    )
    assert cal.status_code == 200, cal.text
    assert cal.json()["transform"]["scale"] == pytest.approx(5.0)
    assert cal.json()["transform"]["rotation_deg"] == pytest.approx(90.0)
    etag = cal.json()["cad_etag"]

    # WASM bridge diff: add a line in DXF and reconcile into kernel
    wasm_doc = CadDocumentV1(entities=[Line2D(entity_id="wasm_ln", start=(0.0, 0.0), end=(8.0, 0.0))])
    dxf_str = export_to_dxf(wasm_doc)
    diff_resp = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/wasm-bridge/diff",
        headers={**hdr, "If-Match": etag},
        json={"dxf_text": dxf_str, "apply": True},
    )
    assert diff_resp.status_code == 200, diff_resp.text
    assert diff_resp.json()["applied"] is True
    assert any(e["entity_id"] == "wasm_ln" for e in diff_resp.json()["document"]["entities"])
    etag = diff_resp.json()["cad_etag"]

    # Exports: DXF, PDF, SVG, ZIP succeed with provenance headers; DWG returns honest 503
    for ext, engine_expect in (("dxf", "ezdxf"), ("pdf", "reportlab"), ("svg", "struvocivil-svg"), ("zip", "ezdxf+reportlab")):
        exp = client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.{ext}", headers=hdr)
        assert exp.status_code == 200, f"Export {ext} failed: {exp.text}"
        assert exp.headers.get("X-Struvo-Cad2D-Engine") == engine_expect
        assert exp.headers.get("X-Struvo-Cad2D-License")
        assert len(exp.headers.get("X-Struvo-File-SHA256", "")) == 64
        assert len(exp.content) > 50

    dwg_exp = client.get(f"/api/v2/projects/{p1.id}/cad2d/exports/sheet.dwg", headers=hdr)
    assert dwg_exp.status_code == 503
    assert dwg_exp.json()["detail"]["code"] == "CAD_ENGINE_UNAVAILABLE"

    # BIM sync preview & commit promotes unclassified -> building and enforces 6-gate BIM QA
    w_resp = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={
            "commands": [
                {"op": "add_wall", "entity_id": "w_sync_1", "start": [0.0, 0.0], "end": [6.0, 0.0], "thickness_m": 0.23},
            ]
        },
    )
    assert w_resp.status_code == 200
    etag = w_resp.json()["cad_etag"]

    prev = client.post(f"/api/v2/projects/{p1.id}/cad2d/bim-sync/preview", headers=hdr)
    assert prev.status_code == 200
    assert prev.json()["wall_count"] == 1

    sync_commit = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/bim-sync/commit",
        headers={**hdr, "If-Match": etag},
        json={},
    )
    assert sync_commit.status_code == 200, sync_commit.text
    db_session.refresh(p1)
    assert p1.project_type == "building"


def test_duplicate_explicit_entity_id_rejected_on_dispatch(client, db_session):
    p1, _p2, owner, *_ = _seed_project_and_users(db_session)
    hdr = _auth(owner)

    # Unit check on CadCommandDispatcher directly
    doc = CadDocumentV1(entities=[Line2D(entity_id="dup_1", start=(0.0, 0.0), end=(3.0, 0.0))])
    dispatcher = CadCommandDispatcher()
    with pytest.raises(ValueError, match="Duplicate entity_id 'dup_1'"):
        dispatcher.dispatch(
            doc,
            [{"op": "add_line", "entity_id": "dup_1", "start": (0.0, 1.0), "end": (3.0, 1.0)}],
        )

    # API check maps duplicate entity_id ValueError to 422 before checkpoint
    etag = client.get(f"/api/v2/projects/{p1.id}/cad2d/document", headers=hdr).json()["cad_etag"]
    r1 = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={"commands": [{"op": "add_wall", "entity_id": "dup_w", "start": [0.0, 0.0], "end": [4.0, 0.0], "thickness_m": 0.23}]},
    )
    assert r1.status_code == 200
    etag = r1.json()["cad_etag"]

    r_dup = client.post(
        f"/api/v2/projects/{p1.id}/cad2d/commands",
        headers={**hdr, "If-Match": etag},
        json={"commands": [{"op": "add_line", "entity_id": "dup_w", "start": [0.0, 1.0], "end": [4.0, 1.0]}]},
    )
    assert r_dup.status_code == 422
    assert r_dup.json()["detail"]["code"] == "CAD2D_COMMAND_INVALID"
