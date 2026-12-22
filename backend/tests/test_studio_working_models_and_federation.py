"""Tests for Milestone M1: Four-Studio Federated BIM DB, Service & API (§3 & §7.2)."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.core.config import BACKEND_DIR, settings
from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.init_db import _migrate_sqlite_schema
from app.db.models import (
    BimCoordinationIssue,
    CadCommandJournal,
    CadDocumentBlob,
    CadEntityLock,
    CadExternalRef,
    CadSheetPublication,
    ModelElementLease,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioPresence,
    StudioPublishHistory,
    StudioRevalidationRun,
    StudioWorkingModel,
    User,
)
from app.db.readiness import relational_contract_errors


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _arch_wall(comp_id: str = "arch-wall-1", *, x: float = 5.0, y: float = 0.0, length: float = 4.0) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Exterior Wall {comp_id}",
        "category": "wall",
        "catalog_id": "arch_masonry_cavity_wall",
        "identity": {"component_id": comp_id, "catalog_id": "arch_masonry_cavity_wall"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [length, 0.23, 3.0]},
        "transform": {"position": [x, y, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "AAC Masonry", "family": "masonry", "color": "#E7DFD1", "roughness": 0.8, "metalness": 0.0},
    }


def _str_column(comp_id: str = "str-col-1", *, x: float = 0.0, y: float = 0.0, h: float = 3.2) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"RCC Column {comp_id}",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_column"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.45, 0.45, h]},
        "transform": {"position": [x, y, h / 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "family": "concrete", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
    }


def _mep_duct(comp_id: str = "mep-duct-1", *, x: float = 2.0, y: float = 2.0, z: float = 2.8) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Supply Duct {comp_id}",
        "category": "mep",
        "catalog_id": "mep_hvac_duct",
        "identity": {"component_id": comp_id, "catalog_id": "mep_hvac_duct"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.5, 0.4, 0.3]},
        "transform": {"position": [x, y, z], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "GI Sheet", "family": "steel", "color": "#38bdf8", "roughness": 0.4, "metalness": 0.7},
    }


def _civil_footing(comp_id: str = "civ-ftg-1", *, x: float = 0.0, y: float = 0.0) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Pad Footing {comp_id}",
        "category": "footings",
        "catalog_id": "geo.shallow.pad_footing",
        "identity": {"component_id": comp_id, "catalog_id": "geo.shallow.pad_footing"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.8, 1.8, 0.5]},
        "transform": {"position": [x, y, -0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M25 Concrete", "family": "concrete", "color": "#8C9AAB", "roughness": 0.85, "metalness": 0.0},
    }


def _seed_project_team(db_session):
    owner = User(id=101, name="Project Owner", email="owner@studio.test", role="admin", plan="admin")
    arch_ed = User(id=102, name="Arch Editor", email="arch@studio.test", role="user", plan="free")
    arch_ed2 = User(id=103, name="Arch Editor 2", email="arch2@studio.test", role="user", plan="free")
    str_ed = User(id=104, name="Struct Editor", email="struct@studio.test", role="user", plan="free")
    mep_ed = User(id=105, name="MEPF Editor", email="mepf@studio.test", role="user", plan="free")
    reviewer = User(id=106, name="Lead Reviewer", email="reviewer@studio.test", role="user", plan="free")
    viewer = User(id=107, name="Client Viewer", email="viewer@studio.test", role="user", plan="free")
    outsider = User(id=108, name="Outsider", email="outsider@studio.test", role="user", plan="free")
    db_session.add_all([owner, arch_ed, arch_ed2, str_ed, mep_ed, reviewer, viewer, outsider])
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="Four-Studio Federated Tower",
        project_type="unclassified",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    upsert_project_member(db_session, proj, arch_ed.id, "editor", ["architecture"])
    upsert_project_member(db_session, proj, arch_ed2.id, "editor", ["architecture"])
    upsert_project_member(db_session, proj, str_ed.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, mep_ed.id, "editor", ["mepf"])
    upsert_project_member(db_session, proj, reviewer.id, "reviewer", [])
    upsert_project_member(db_session, proj, viewer.id, "viewer", list(ALL_STUDIOS))
    db_session.commit()

    return {
        "project": proj,
        "owner": owner,
        "arch_ed": arch_ed,
        "arch_ed2": arch_ed2,
        "str_ed": str_ed,
        "mep_ed": mep_ed,
        "reviewer": reviewer,
        "viewer": viewer,
        "outsider": outsider,
    }


def test_isolated_drafts_etag_cas_and_ownership_violation(client, db_session):
    team = _seed_project_team(db_session)
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    arch2_hdr = _auth(team["arch_ed2"])
    str_hdr = _auth(team["str_ed"])
    viewer_hdr = _auth(team["viewer"])

    # Viewer cannot save draft (403)
    wm_arch = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr)
    assert wm_arch.status_code == 200, wm_arch.text
    arch_etag0 = wm_arch.json()["working_etag"]
    assert wm_arch.headers.get("ETag") == arch_etag0

    r_viewer = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**viewer_hdr, "If-Match": arch_etag0},
        json={"components": [_arch_wall()]},
    )
    assert r_viewer.status_code == 403

    # Missing If-Match -> 428; stale If-Match -> 412
    r_missing = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers=arch_hdr,
        json={"components": [_arch_wall()]},
    )
    assert r_missing.status_code == 428

    r_stale = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": '"wip-stale-999"'},
        json={"components": [_arch_wall()]},
    )
    assert r_stale.status_code == 412

    # Cross-studio mutation: Arch editor tries to submit a Structural component -> 403 OWNERSHIP_VIOLATION
    r_wrong_owner = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_etag0},
        json={"components": [_str_column()]},
    )
    assert r_wrong_owner.status_code == 403
    assert r_wrong_owner.json()["detail"]["code"] == "OWNERSHIP_VIOLATION"

    # Cross-studio route access: Arch editor tries to edit Structural studio -> 403 STUDIO_ACCESS_DENIED
    wm_str = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr)
    assert wm_str.status_code == 200
    str_etag0 = wm_str.json()["working_etag"]
    r_denied_studio = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**arch_hdr, "If-Match": str_etag0},
        json={"components": [_str_column()]},
    )
    assert r_denied_studio.status_code == 403
    assert r_denied_studio.json()["detail"]["code"] == "STUDIO_ACCESS_DENIED"

    # Valid isolated draft saves on Arch & Structural create 0 ModelRevisions and emit studio.draft_saved
    r_save_arch = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_etag0},
        json={
            "components": [_arch_wall("w-arch-1", x=5.0, y=0.0)],
            "studio_parameters": {"target_wwr": 0.30},
            "comment": "Initial layout draft",
        },
    )
    assert r_save_arch.status_code == 200, r_save_arch.text
    arch_etag1 = r_save_arch.json()["working_etag"]
    assert r_save_arch.json()["working_revision_number"] == 2
    assert r_save_arch.json()["status"] == "draft"
    assert r_save_arch.json()["authoritative_doc"]["components"][0]["metadata"]["element_uid"] == "w-arch-1"

    r_save_str = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str_etag0},
        json={"components": [_str_column("c-str-1", x=0.0, y=0.0)]},
    )
    assert r_save_str.status_code == 200, r_save_str.text

    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == 0
    draft_events = (
        db_session.query(ProjectEvent)
        .filter_by(project_id=proj.id, event_type="studio.draft_saved")
        .all()
    )
    assert len(draft_events) == 2

    # Same-studio concurrency: Arch Editor 2 using stale arch_etag0 gets 412 PRECONDITION_FAILED
    r_conflict = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch2_hdr, "If-Match": arch_etag0},
        json={"components": [_arch_wall("w-arch-2", x=6.0, y=0.0)]},
    )
    assert r_conflict.status_code == 412
    assert r_conflict.json()["detail"]["code"] == "PRECONDITION_FAILED"

    # Strict DTO validation: extra field or NaN rejected with 422
    r_extra = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_etag1},
        json={"components": [_arch_wall()], "unexpected_field": True},
    )
    assert r_extra.status_code == 422

    # Reusing another studio's element_uid even with Arch catalog fails with 403 OWNERSHIP_VIOLATION
    hijacked = _arch_wall("c-str-1", x=8.0, y=0.0)
    r_uid_hijack = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_etag1},
        json={"components": [hijacked]},
    )
    assert r_uid_hijack.status_code == 403
    assert r_uid_hijack.json()["detail"]["code"] == "OWNERSHIP_VIOLATION"


def test_disjoint_multi_studio_publish_merge_qa_and_pull_preserves_draft(client, db_session):
    team = _seed_project_team(db_session)
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    str_hdr = _auth(team["str_ed"])
    mep_hdr = _auth(team["mep_ed"])

    # Prepare drafts in Arch, Structural, and MEPF simultaneously
    arch0 = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    str0 = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    mep0 = client.get(f"/api/v2/projects/{proj.id}/studios/mepf/working-model", headers=mep_hdr).json()

    arch_save = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch0["working_etag"]},
        json={"components": [_arch_wall("w-1", x=5.0, y=0.0)]},
    ).json()
    str_save = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str0["working_etag"]},
        json={"components": [_str_column("c-1", x=0.0, y=0.0)]},
    ).json()
    mep_save = client.put(
        f"/api/v2/projects/{proj.id}/studios/mepf/draft",
        headers={**mep_hdr, "If-Match": mep0["working_etag"]},
        json={"components": [_mep_duct("d-1", x=2.0, y=2.0, z=2.8)]},
    ).json()

    # Empty publish fails 6-gate BIM QA (422 BIM_QA_FAILED) on a fresh bad draft
    bad_mep = deepcopy(_mep_duct("d-bad"))
    del bad_mep["identity"]
    mep_bad_save = client.put(
        f"/api/v2/projects/{proj.id}/studios/mepf/draft",
        headers={**mep_hdr, "If-Match": mep_save["working_etag"]},
        json={"components": [bad_mep]},
    ).json()
    r_qa_fail = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/publish",
        headers={**mep_hdr, "If-Match": mep_bad_save["working_etag"]},
        json={"comment": "Should fail QA"},
    )
    assert r_qa_fail.status_code == 422
    assert r_qa_fail.json()["detail"]["code"] == "BIM_QA_FAILED"
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == 0

    # Restore valid MEPF draft so MEPF stays uncommitted ("draft") while Arch & Structural publish
    mep_save = client.put(
        f"/api/v2/projects/{proj.id}/studios/mepf/draft",
        headers={**mep_hdr, "If-Match": mep_bad_save["working_etag"]},
        json={"components": [_mep_duct("d-1", x=2.0, y=2.0, z=2.8)]},
    ).json()

    # 1. Arch publishes -> promotes project_type unclassified -> building, creates Rev 1
    pub_arch = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_save["working_etag"]},
        json={"comment": "Publish Arch shell"},
    )
    assert pub_arch.status_code == 200, pub_arch.text
    assert pub_arch.headers.get("ETag") == pub_arch.json()["working_etag"]
    assert pub_arch.json()["status"] == "published"
    rev1_id = pub_arch.json()["federated_head_revision_id"]
    assert rev1_id is not None

    db_session.refresh(proj)
    assert proj.project_type == "building"

    # 2. Structural publishes simultaneously with its original str_save working_etag (NO 412!)
    pub_str = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": str_save["working_etag"]},
        json={"comment": "Publish Structural frame"},
    )
    assert pub_str.status_code == 200, pub_str.text
    rev2_id = pub_str.json()["federated_head_revision_id"]
    assert rev2_id > rev1_id

    # Federated Rev 2 MUST contain BOTH Arch AND Structural components verbatim!
    rev2 = db_session.get(ModelRevision, rev2_id)
    uids = {c["metadata"]["element_uid"] for c in rev2.document_json["components"]}
    assert uids == {"w-1", "c-1"}
    assert "architecture" in rev2.document_json["metadata"]["studios"]
    assert "structural" in rev2.document_json["metadata"]["studios"]

    # 3. MEPF still has status == "draft" (NEVER overwritten!) and sees has_upstream_updates == True
    mep_state = client.get(f"/api/v2/projects/{proj.id}/studios/mepf/working-model", headers=mep_hdr).json()
    assert mep_state["status"] == "draft"
    assert mep_state["has_upstream_updates"] is True
    assert len(mep_state["upstream_update_summaries"]) >= 1
    assert {c["id"] for c in mep_state["federated_underlay_components"]} == {"w-1", "c-1"}

    # MEPF pulls upstream updates while preserving uncommitted draft edits
    pulled = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/pull",
        headers=mep_hdr,
        json={"preserve_draft": True},
    )
    assert pulled.status_code == 200, pulled.text
    p_data = pulled.json()
    assert p_data["has_upstream_updates"] is False
    assert p_data["base_federated_revision_id"] == rev2_id
    assert [c["id"] for c in p_data["authoritative_doc"]["components"]] == ["d-1"]
    assert {c["id"] for c in p_data["federated_underlay_components"]} == {"w-1", "c-1"}


def test_compare_approve_reject_stale_and_forward_rollback(client, db_session):
    team = _seed_project_team(db_session)
    proj = team["project"]
    owner_hdr = _auth(team["owner"])
    arch_hdr = _auth(team["arch_ed"])
    str_hdr = _auth(team["str_ed"])
    rev_hdr = _auth(team["reviewer"])

    # Arch publishes v1 (w-1 at x=5.0)
    arch0 = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    arch_d1 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch0["working_etag"]},
        json={"components": [_arch_wall("w-1", x=5.0, y=0.0), _arch_wall("w-2", x=10.0, y=0.0)]},
    ).json()
    arch_p1 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d1["working_etag"]},
        json={"comment": "Arch v1"},
    ).json()
    rev1_id = arch_p1["federated_head_revision_id"]

    # Structural publishes v1
    str0 = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    str_d1 = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str0["working_etag"]},
        json={"components": [_str_column("c-1", x=0.0, y=0.0)]},
    ).json()
    str_p1 = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": str_d1["working_etag"]},
        json={"comment": "Struct v1"},
    ).json()
    rev2_id = str_p1["federated_head_revision_id"]

    # Editor cannot approve (403 INSUFFICIENT_PROJECT_ROLE)
    r_ed_approve = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=str_hdr,
        json={"note": "Self approve attempt"},
    )
    assert r_ed_approve.status_code == 403
    assert r_ed_approve.json()["detail"]["code"] == "INSUFFICIENT_PROJECT_ROLE"

    # Approval blocked when a blocking open clash exists (409 APPROVAL_BLOCKED)
    clash_issue = BimCoordinationIssue(
        project_id=proj.id,
        revision_id=rev2_id,
        clash_key="test-str-mep-clash",
        title="Column clashes with duct",
        discipline_a="STR",
        discipline_b="MEP",
        clash_type="hard",
        severity="critical",
        status="open",
        component_a_id="c-1",
        component_b_id="d-99",
    )
    db_session.add(clash_issue)
    db_session.commit()

    r_clash_block = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=rev_hdr,
        json={"note": "Blocked by clash"},
    )
    assert r_clash_block.status_code == 409
    assert r_clash_block.json()["detail"]["code"] == "APPROVAL_BLOCKED"

    # Resolve clash -> approve succeeds; also check running revalidation blocks approval
    clash_issue.status = "resolved"
    reval_run = StudioRevalidationRun(
        project_id=proj.id,
        trigger_studio="architecture",
        target_studio="structural",
        source_federated_revision_id=rev2_id,
        status="running",
    )
    db_session.add(reval_run)
    db_session.commit()

    r_reval_block = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=rev_hdr,
        json={"note": "Blocked by revalidation"},
    )
    assert r_reval_block.status_code == 409
    assert r_reval_block.json()["detail"]["code"] == "APPROVAL_BLOCKED"

    reval_run.status = "passed"
    db_session.commit()

    r_approve_str = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=rev_hdr,
        json={"note": "Struct looks good"},
    )
    assert r_approve_str.status_code == 200, r_approve_str.text
    assert r_approve_str.json()["status"] == "approved"

    # Editor cannot overwrite approved Structural slice (409 APPROVED_SLICE_REOPEN_REQUIRED)
    r_pub_approved = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": r_approve_str.json()["working_etag"]},
        json={"comment": "Overwrite approved"},
    )
    assert r_pub_approved.status_code == 409
    assert r_pub_approved.json()["detail"]["code"] == "APPROVED_SLICE_REOPEN_REQUIRED"

    # Arch saves a modified draft (move w-1, remove w-2, add w-3) and compares draft vs base
    arch_d2 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_p1["working_etag"]},
        json={"components": [_arch_wall("w-1", x=6.5, y=0.0), _arch_wall("w-3", x=12.0, y=0.0)]},
    ).json()

    diff_draft = client.get(
        f"/api/v2/projects/{proj.id}/studios/architecture/compare?compare_draft=true",
        headers=arch_hdr,
    )
    assert diff_draft.status_code == 200, diff_draft.text
    dd = diff_draft.json()
    assert dd["added_count"] == 1
    assert dd["removed_count"] == 1
    assert dd["modified_count"] == 1
    by_uid = {item["element_uid"]: item for item in dd["items"]}
    assert by_uid["w-3"]["change_type"] == "added"
    assert by_uid["w-2"]["change_type"] == "removed"
    assert by_uid["w-1"]["change_type"] == "modified"
    assert by_uid["w-1"]["transform_delta"]["after"]["position"][0] == 6.5

    # Arch publishes v2 -> creates rev3, marks approved Structural as "stale"
    arch_p2 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d2["working_etag"]},
        json={"comment": "Arch v2"},
    ).json()
    rev3_id = arch_p2["federated_head_revision_id"]

    str_after_arch = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/working-model",
        headers=str_hdr,
    ).json()
    assert str_after_arch["status"] == "stale"

    # Cross-revision diff
    rev_diff = client.get(
        f"/api/v2/projects/{proj.id}/studios/revisions/diff?from_rev={rev1_id}&to_rev={rev3_id}",
        headers=rev_hdr,
    )
    assert rev_diff.status_code == 200
    assert rev_diff.json()["added_count"] >= 1  # c-1 and w-3

    # Reviewer rejects Arch v2 with reason
    r_reject = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/reject",
        headers=rev_hdr,
        json={"reason": "Corridor wall w-3 blocks exit width"},
    )
    assert r_reject.status_code == 200, r_reject.text
    assert r_reject.json()["status"] == "rejected"
    assert (
        db_session.query(ProjectEvent)
        .filter_by(project_id=proj.id, event_type="studio.rejected", studio_id="architecture")
        .count()
        == 1
    )

    # Studio-scoped rollback of Arch to rev1 creates NEW forward immutable rev4 keeping Structural c-1 intact!
    rev_count_before = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    r_rollback = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/rollback",
        headers=arch_hdr,
        json={"target_revision_id": rev1_id, "scope": "studio", "reason": "Revert Arch to v1"},
    )
    assert r_rollback.status_code == 200, r_rollback.text
    rev_count_after = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    assert rev_count_after == rev_count_before + 1
    rev4_id = r_rollback.json()["federated_head_revision_id"]
    assert rev4_id > rev3_id
    rev4 = db_session.get(ModelRevision, rev4_id)
    uids_rev4 = {c["metadata"]["element_uid"] for c in rev4.document_json["components"]}
    assert uids_rev4 == {"w-1", "w-2", "c-1"}

    # Federated rollback requires owner (403 for editor, 200 for owner)
    r_fed_rb_ed = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/rollback",
        headers=arch_hdr,
        json={"target_revision_id": rev2_id, "scope": "federated", "reason": "Editor attempt"},
    )
    assert r_fed_rb_ed.status_code == 403
    r_fed_rb_own = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/rollback",
        headers=owner_hdr,
        json={"target_revision_id": rev2_id, "scope": "federated", "reason": "Owner restore"},
    )
    assert r_fed_rb_own.status_code == 200

    # History & overview
    hist = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/history", headers=rev_hdr)
    assert hist.status_code == 200
    actions = [h["action"] for h in hist.json()]
    assert "publish" in actions and "reject" in actions and "rollback" in actions

    ov = client.get(f"/api/v2/projects/{proj.id}/studios/overview", headers=rev_hdr)
    assert ov.status_code == 200
    assert set(ov.json()["studios"].keys()) == set(ALL_STUDIOS)


def test_proposals_presence_and_cross_modal_leases(client, db_session):
    team = _seed_project_team(db_session)
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    arch2_hdr = _auth(team["arch_ed2"])
    str_hdr = _auth(team["str_ed"])

    # Presence heartbeat & list
    hb = client.post(
        f"/api/v2/projects/{proj.id}/studios/presence/heartbeat",
        headers=arch_hdr,
        json={"studio_id": "architecture", "workflow_stage": "design", "selected_element_uid": "w-1"},
    )
    assert hb.status_code == 200, hb.text
    assert len(hb.json()) == 1
    assert hb.json()[0]["selected_element_uid"] == "w-1"

    plist = client.get(f"/api/v2/projects/{proj.id}/studios/presence?studio_id=architecture", headers=str_hdr)
    assert plist.status_code == 200 and len(plist.json()) == 1

    # Seed draft & PendingAiProposal
    wm0 = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    wm1 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": wm0["working_etag"]},
        json={"components": [_arch_wall("w-1", x=5.0, y=0.0)]},
    ).json()

    wm_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="architecture").one()
    wm_row.pending_ai_proposals_json = [
        {
            "proposal_id": "prop-1",
            "source_studio": "mepf",
            "target_studio": "architecture",
            "title": "Shift partition wall 0.5m east",
            "plain_english_summary": "Move wall w-1 by 0.5m to clear main HVAC riser.",
            "severity": "major",
            "proposed_component_patches": [
                {"element_uid": "w-1", "transform": {"position": [5.5, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}}
            ],
            "proposed_parameter_patches": {"corridor_width_m": 2.0},
            "affected_element_uids": ["w-1"],
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        {
            "proposal_id": "prop-2",
            "source_studio": "structural",
            "target_studio": "architecture",
            "title": "Optional skylight tweak",
            "plain_english_summary": "Minor skylight offset.",
            "severity": "minor",
            "proposed_component_patches": [],
            "proposed_parameter_patches": {},
            "affected_element_uids": [],
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    ]
    db_session.commit()

    # Apply prop-1 mutates draft ONLY (0 ModelRevisions) and bumps working_etag
    applied = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/proposals/prop-1/apply",
        headers=arch_hdr,
    )
    assert applied.status_code == 200, applied.text
    a_data = applied.json()
    assert a_data["working_etag"] != wm1["working_etag"]
    assert a_data["authoritative_doc"]["components"][0]["transform"]["position"][0] == 5.5
    assert a_data["authoritative_doc"]["studio_parameters"]["corridor_width_m"] == 2.0
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == 0

    dismissed = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/proposals/prop-2/dismiss",
        headers=arch_hdr,
    )
    assert dismissed.status_code == 200
    statuses = {p["proposal_id"]: p["status"] for p in dismissed.json()["pending_ai_proposals"]}
    assert statuses == {"prop-1": "applied_to_draft", "prop-2": "dismissed"}

    # Leases: Arch Ed 1 acquires lease on w-1 -> Arch Ed 2 gets 409 LEASE_CONFLICT on acquire & save_draft
    lk = client.post(
        f"/api/v2/projects/{proj.id}/studios/leases/acquire",
        headers=arch_hdr,
        json={"studio_id": "architecture", "scope": "component", "target_id": "w-1", "ttl_seconds": 120},
    )
    assert lk.status_code == 200 and lk.json()["acquired"] is True

    lk2 = client.post(
        f"/api/v2/projects/{proj.id}/studios/leases/acquire",
        headers=arch2_hdr,
        json={"studio_id": "architecture", "scope": "component", "target_id": "w-1"},
    )
    assert lk2.status_code == 409

    draft_blocked = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch2_hdr, "If-Match": a_data["working_etag"]},
        json={"components": [_arch_wall("w-1", x=9.0, y=0.0)]},
    )
    assert draft_blocked.status_code == 409
    assert draft_blocked.json()["detail"]["code"] == "LEASE_CONFLICT"

    rel = client.post(
        f"/api/v2/projects/{proj.id}/studios/leases/release",
        headers=arch_hdr,
        json={"studio_id": "architecture", "scope": "component", "target_id": "w-1"},
    )
    assert rel.status_code == 200 and rel.json()["released"] is True

    # Cross-modal lock: CadEntityLock held by Arch Ed 1 blocks Arch Ed 2's 3D draft edit
    cad_lock = CadEntityLock(
        project_id=proj.id,
        studio_id="architecture",
        target_kind="entity",
        target_id="w-1",
        holder_user_id=team["arch_ed"].id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db_session.add(cad_lock)
    db_session.commit()

    cross_blocked = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch2_hdr, "If-Match": a_data["working_etag"]},
        json={"components": [_arch_wall("w-1", x=9.0, y=0.0)]},
    )
    assert cross_blocked.status_code == 409
    assert cross_blocked.json()["detail"]["code"] == "LEASE_CONFLICT"


def test_alembic_018_upgrade_and_init_db_sqlite_migration(tmp_path, monkeypatch):
    # 1a. Fresh 001 -> 018 Alembic upgrade on SQLite
    fresh_file = tmp_path / "alembic_fresh_018.sqlite"
    fresh_url = f"sqlite:///{fresh_file.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", fresh_url)
    fresh_cfg = AlembicConfig()
    fresh_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    fresh_cfg.set_main_option("sqlalchemy.url", fresh_url)
    alembic_command.upgrade(fresh_cfg, "018")
    fresh_eng = create_engine(fresh_url)
    fresh_insp = inspect(fresh_eng)
    for orm_cls in (
        StudioWorkingModel,
        StudioPublishHistory,
        StudioRevalidationRun,
        ModelElementLease,
        StudioPresence,
        CadDocumentBlob,
        CadCommandJournal,
        CadEntityLock,
        CadExternalRef,
        CadSheetPublication,
    ):
        errs = relational_contract_errors(fresh_insp, orm_cls.__table__)
        assert errs == [], f"Relational contract errors on fresh {orm_cls.__tablename__}: {errs}"
    fresh_eng.dispose()

    # 1b. Simulate pre-018 database at revision 017 (without studio_id on CAD tables and nullable studio_id on cad_entity_locks)
    db_file = tmp_path / "alembic_018.sqlite"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", db_url)

    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    alembic_command.upgrade(cfg, "016")

    eng = create_engine(db_url)
    with eng.begin() as conn:
        for tbl in (
            "studio_presence",
            "model_element_leases",
            "studio_revalidation_runs",
            "studio_publish_history",
            "studio_working_models",
            "cad_sheet_publications",
            "cad_external_refs",
            "cad_entity_locks",
            "cad_command_journal",
            "cad_document_blobs",
        ):
            conn.execute(text(f"DROP TABLE IF EXISTS {tbl}"))
        conn.execute(
            text(
                """
                CREATE TABLE cad_document_blobs (
                    project_id INTEGER NOT NULL,
                    blob_sha256 VARCHAR(64) NOT NULL,
                    schema_version VARCHAR(24) NOT NULL,
                    compression VARCHAR(16) NOT NULL,
                    byte_size INTEGER NOT NULL,
                    entity_count INTEGER NOT NULL,
                    sheet_count INTEGER NOT NULL,
                    payload_bytes BLOB NOT NULL,
                    created_at DATETIME NOT NULL,
                    PRIMARY KEY (project_id, blob_sha256),
                    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE cad_command_journal (
                    id INTEGER NOT NULL PRIMARY KEY,
                    project_id INTEGER NOT NULL,
                    journal_seq INTEGER NOT NULL,
                    command_id VARCHAR(160) NOT NULL,
                    actor_id INTEGER NOT NULL,
                    base_blob_sha256 VARCHAR(64) NOT NULL,
                    result_blob_sha256 VARCHAR(64) NOT NULL,
                    cad_etag VARCHAR(128) NOT NULL,
                    ops_json JSON NOT NULL,
                    inverse_patch_json JSON NOT NULL,
                    created_at DATETIME NOT NULL,
                    CONSTRAINT uq_cad_journal_seq UNIQUE (project_id, journal_seq),
                    CONSTRAINT uq_cad_journal_idempotency UNIQUE (project_id, actor_id, command_id),
                    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE,
                    FOREIGN KEY(actor_id) REFERENCES users (id)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE cad_entity_locks (
                    id INTEGER NOT NULL PRIMARY KEY,
                    project_id INTEGER NOT NULL,
                    target_kind VARCHAR(16) NOT NULL,
                    target_id VARCHAR(128) NOT NULL,
                    holder_user_id INTEGER NOT NULL,
                    studio_id VARCHAR(32),
                    expires_at DATETIME NOT NULL,
                    created_at DATETIME NOT NULL,
                    CONSTRAINT uq_cad_entity_lock_target UNIQUE (project_id, target_kind, target_id),
                    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE,
                    FOREIGN KEY(holder_user_id) REFERENCES users (id)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE cad_external_refs (
                    id INTEGER NOT NULL PRIMARY KEY,
                    project_id INTEGER NOT NULL,
                    xref_id VARCHAR(128) NOT NULL,
                    mode VARCHAR(16) NOT NULL,
                    source_kind VARCHAR(32) NOT NULL,
                    source_ref_id VARCHAR(128) NOT NULL,
                    pinned_sha256 VARCHAR(64) NOT NULL,
                    transform_json JSON NOT NULL,
                    layer_overrides_json JSON NOT NULL,
                    status VARCHAR(24) NOT NULL,
                    created_at DATETIME NOT NULL,
                    CONSTRAINT uq_cad_xref_id UNIQUE (project_id, xref_id),
                    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE cad_sheet_publications (
                    id INTEGER NOT NULL PRIMARY KEY,
                    project_id INTEGER NOT NULL,
                    revision_id INTEGER,
                    sheet_id VARCHAR(128) NOT NULL,
                    container_id VARCHAR(160) NOT NULL,
                    cde_state VARCHAR(24) NOT NULL,
                    suitability_code VARCHAR(8) NOT NULL,
                    readiness_state VARCHAR(32) NOT NULL,
                    engine_id VARCHAR(32) NOT NULL,
                    format VARCHAR(16) NOT NULL,
                    file_sha256 VARCHAR(64) NOT NULL,
                    manifest_json JSON NOT NULL,
                    actor_id INTEGER NOT NULL,
                    created_at DATETIME NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE,
                    FOREIGN KEY(revision_id) REFERENCES model_revisions (id),
                    FOREIGN KEY(actor_id) REFERENCES users (id)
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO users (id, name, email, role, plan) VALUES (1, 'Owner', 'u@t.local', 'admin', 'admin')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO projects (id, user_id, name, project_type, status, units, accuracy_tier, survey_mode_enabled) "
                "VALUES (1, 1, 'MigProj', 'unclassified', 'draft', 'metric', 'visual', 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO cad_entity_locks (project_id, target_kind, target_id, holder_user_id, studio_id, expires_at, created_at) "
                "VALUES (1, 'entity', 'e1', 1, NULL, '2030-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        )

    alembic_command.stamp(cfg, "017")
    alembic_command.upgrade(cfg, "018")

    inspector = inspect(eng)
    for tbl in (
        "studio_working_models",
        "studio_publish_history",
        "studio_revalidation_runs",
        "model_element_leases",
        "studio_presence",
    ):
        assert inspector.has_table(tbl), f"Missing table {tbl} after 018 upgrade"

    for orm_cls in (
        StudioWorkingModel,
        StudioPublishHistory,
        StudioRevalidationRun,
        ModelElementLease,
        StudioPresence,
        CadDocumentBlob,
        CadCommandJournal,
        CadEntityLock,
        CadExternalRef,
        CadSheetPublication,
    ):
        errs = relational_contract_errors(inspector, orm_cls.__table__)
        assert errs == [], f"Relational contract errors on {orm_cls.__tablename__}: {errs}"

    with eng.connect() as conn:
        studio_val = conn.execute(text("SELECT studio_id FROM cad_entity_locks WHERE target_id = 'e1'")).scalar()
        assert studio_val == "architecture"
        cols_lock = {c["name"]: c for c in inspector.get_columns("cad_entity_locks")}
        assert cols_lock["studio_id"]["nullable"] is False
    eng.dispose()

    # 2. Test init_db._migrate_sqlite_schema idempotency on legacy SQLite schema missing studio_id
    legacy_file = tmp_path / "legacy_init.sqlite"
    legacy_url = f"sqlite:///{legacy_file.as_posix()}"
    legacy_eng = create_engine(legacy_url)
    with legacy_eng.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(255), email VARCHAR(255))"))
        conn.execute(text("CREATE TABLE projects (id INTEGER PRIMARY KEY, user_id INTEGER, name VARCHAR(255))"))
        conn.execute(
            text(
                "CREATE TABLE cad_document_blobs (project_id INTEGER, blob_sha256 VARCHAR(64), PRIMARY KEY (project_id, blob_sha256))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE cad_command_journal (id INTEGER PRIMARY KEY, project_id INTEGER, journal_seq INTEGER)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE cad_entity_locks (id INTEGER PRIMARY KEY, project_id INTEGER, target_kind VARCHAR(16), target_id VARCHAR(128), studio_id VARCHAR(32))"
            )
        )
        conn.execute(
            text("INSERT INTO cad_entity_locks (project_id, target_kind, target_id, studio_id) VALUES (1, 'entity', 'x1', NULL)")
        )
        conn.execute(
            text("CREATE TABLE cad_external_refs (id INTEGER PRIMARY KEY, project_id INTEGER, xref_id VARCHAR(128))")
        )
        conn.execute(
            text("CREATE TABLE cad_sheet_publications (id INTEGER PRIMARY KEY, project_id INTEGER, sheet_id VARCHAR(128))")
        )

    import app.db.init_db as init_db_mod

    monkeypatch.setattr(init_db_mod, "engine", legacy_eng)
    monkeypatch.setattr(init_db_mod, "IS_POSTGRES", False)
    _migrate_sqlite_schema()
    _migrate_sqlite_schema()  # Second call must remain idempotent

    leg_insp = inspect(legacy_eng)
    for tbl in (
        "cad_document_blobs",
        "cad_command_journal",
        "cad_entity_locks",
        "cad_external_refs",
        "cad_sheet_publications",
    ):
        col_names = {c["name"] for c in leg_insp.get_columns(tbl)}
        assert "studio_id" in col_names, f"_migrate_sqlite_schema missed studio_id on {tbl}"
    with legacy_eng.connect() as conn:
        assert conn.execute(text("SELECT studio_id FROM cad_entity_locks WHERE target_id = 'x1'")).scalar() == "architecture"
    legacy_eng.dispose()


def test_presence_heartbeat_handles_concurrent_duplicate_insert(client, db_session, tmp_path, monkeypatch):
    """React StrictMode double-mount race on StudioPresence must update idempotently without IntegrityError 500."""
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    import app.services.studios.federated_bim_service as fed_mod
    from app.db.models import Base
    from app.db.session import get_db
    from app.main import app

    team = _seed_project_team(db_session)
    proj = team["project"]
    arch_ed = team["arch_ed"]
    arch_hdr = _auth(arch_ed)

    # Seed an existing StudioPresence row via the API first
    r0 = client.post(
        f"/api/v2/projects/{proj.id}/studios/presence/heartbeat",
        headers=arch_hdr,
        json={"studio_id": "architecture", "workflow_stage": "plan", "selected_element_uid": "w-init"},
    )
    assert r0.status_code == 200, r0.text

    # Force the first StudioPresence lookup inside heartbeat_presence to return None so the INSERT
    # path collides with the existing (project_id, user_id, studio_id) UNIQUE constraint and
    # exercises the begin_nested() + IntegrityError recovery branch deterministically.
    missed_once = {"done": False}

    class _RaceQueryProxy:
        def __init__(self, inner):
            self._inner = inner

        def filter(self, *args, **kwargs):
            return _RaceQueryProxy(self._inner.filter(*args, **kwargs))

        def first(self):
            if not missed_once["done"]:
                missed_once["done"] = True
                return None
            return self._inner.first()

        def __getattr__(self, name):
            return getattr(self._inner, name)

    orig_require = fed_mod.require_project_access

    def _racy_access(db, *args, **kwargs):
        res = orig_require(db, *args, **kwargs)
        orig_q = db.query

        def _wrapped_query(entity, *qargs, **qkwargs):
            q = orig_q(entity, *qargs, **qkwargs)
            if entity is StudioPresence and not missed_once["done"]:
                return _RaceQueryProxy(q)
            return q

        monkeypatch.setattr(db, "query", _wrapped_query)
        return res

    monkeypatch.setattr(fed_mod, "require_project_access", _racy_access)

    r_race = client.post(
        f"/api/v2/projects/{proj.id}/studios/presence/heartbeat",
        headers=arch_hdr,
        json={"studio_id": "architecture", "workflow_stage": "review", "selected_element_uid": "w-race"},
    )
    assert r_race.status_code == 200, r_race.text
    assert missed_once["done"] is True
    items = r_race.json()
    arch_item = next(p for p in items if p["user_id"] == arch_ed.id and p["studio_id"] == "architecture")
    assert arch_item["workflow_stage"] == "review"
    assert arch_item["selected_element_uid"] == "w-race"

    # Unchanged heartbeat must NOT emit a redundant presence.updated ProjectEvent
    monkeypatch.undo()
    ev_count_before = db_session.query(ProjectEvent).filter_by(project_id=proj.id, event_type="presence.updated").count()
    r_same = client.post(
        f"/api/v2/projects/{proj.id}/studios/presence/heartbeat",
        headers=arch_hdr,
        json={"studio_id": "architecture", "workflow_stage": "review", "selected_element_uid": "w-race"},
    )
    assert r_same.status_code == 200
    assert (
        db_session.query(ProjectEvent).filter_by(project_id=proj.id, event_type="presence.updated").count()
        == ev_count_before
    )

    # Also verify simultaneous double-mount calls over HTTP using independent sessions per thread
    race_db_path = tmp_path / "presence_race.sqlite"
    race_eng = create_engine(
        f"sqlite:///{race_db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=race_eng)
    RaceSession = sessionmaker(bind=race_eng)
    with RaceSession() as seed_s:
        race_team = _seed_project_team(seed_s)
        race_proj_id = race_team["project"].id
        race_user_id = race_team["arch_ed"].id
        race_hdr = _auth(race_team["arch_ed"])

    prev_override = app.dependency_overrides.get(get_db)

    def _thread_safe_db():
        s = RaceSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _thread_safe_db
    try:
        with TestClient(app) as tc:
            def _send(stage: str):
                return tc.post(
                    f"/api/v2/projects/{race_proj_id}/studios/presence/heartbeat",
                    headers=race_hdr,
                    json={"studio_id": "structural", "workflow_stage": stage, "selected_element_uid": "c-1"},
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_send, "design")
                f2 = pool.submit(_send, "analyze")
                res1, res2 = f1.result(), f2.result()
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    assert res1.status_code == 200, res1.text
    assert res2.status_code == 200, res2.text
    with RaceSession() as check_s:
        rows = (
            check_s.query(StudioPresence)
            .filter_by(project_id=race_proj_id, user_id=race_user_id, studio_id="structural")
            .all()
        )
        assert len(rows) == 1
    race_eng.dispose()
