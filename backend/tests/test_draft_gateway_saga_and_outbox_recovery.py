"""Comprehensive tests for Wave 2 M2.2: 3-Phase Saga, Durable Outbox Recovery, RBAC, Bypass Closure, Billing & Feature-Flag Matrix."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.project_access import ALL_STUDIOS
from app.core.security import get_current_user_id
from app.db.models import (
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    AssistantDraftSession,
    AssistantSpendReservation,
    CadCommandJournal,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectHead,
    ProjectMember,
    User,
)
from app.db.session import get_db
from app.main import app
from app.services.ai import billing as ai_billing
from app.services.assistant import artifact_outbox, site_store, site_tools
from app.services.assistant.artifact_outbox import (
    assert_artifacts_published_or_409,
    fault_hook_context,
    reconcile_pending_outbox,
    reconcile_receipt,
    sweep_orphan_draft_staging,
)
from app.services.assistant.draft_service import (
    AssistantDraftService,
    cancel_open_drafts_when_gateway_disabled,
)


def _seed_project_and_users(db_session):
    owner = User(name="Owner", email="owner_m22@example.test", role="user", plan="pro")
    editor = User(name="Editor", email="editor_m22@example.test", role="user", plan="pro")
    reviewer = User(name="Reviewer", email="reviewer_m22@example.test", role="user", plan="pro")
    viewer = User(name="Viewer", email="viewer_m22@example.test", role="user", plan="pro")
    outsider = User(name="Outsider", email="outsider_m22@example.test", role="user", plan="pro")
    db_session.add_all([owner, editor, reviewer, viewer, outsider])
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name="M2.2 Saga Project",
        project_type="building",
        status="draft",
        units="metric",
        center_lat=12.9716,
        center_lng=77.5946,
        boundary_geojson={
            "type": "Polygon",
            "coordinates": [[[77.592, 12.970], [77.595, 12.970], [77.595, 12.973], [77.592, 12.973], [77.592, 12.970]]],
        },
    )
    db_session.add(proj)
    db_session.flush()

    db_session.add_all([
        ProjectMember(project_id=proj.id, user_id=owner.id, role="owner", allowed_studios_json=list(ALL_STUDIOS)),
        ProjectMember(project_id=proj.id, user_id=editor.id, role="editor", allowed_studios_json=list(ALL_STUDIOS)),
        ProjectMember(project_id=proj.id, user_id=reviewer.id, role="reviewer", allowed_studios_json=list(ALL_STUDIOS)),
        ProjectMember(project_id=proj.id, user_id=viewer.id, role="viewer", allowed_studios_json=list(ALL_STUDIOS)),
    ])

    scen = DesignScenario(
        project_id=proj.id,
        name="Primary",
        input_parameters_json={},
        design_output_json={},
        assumptions_json=[],
        status="ready",
    )
    db_session.add(scen)
    db_session.flush()

    from app.services.design.catalog_identity import ensure_component_identity

    seeded_col = ensure_component_identity(
        {
            "id": "col-1",
            "name": "Column C1",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.4, 0.4, 3.2]},
            "transform": {"position": [0.0, 0.0, 1.6], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "M30 Concrete", "color": "#cbd5e1", "roughness": 0.7, "metalness": 0.1},
        },
        in_place=True,
    )
    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json={
            "schema_version": 1,
            "project_id": proj.id,
            "scenario_id": scen.id,
            "project_type": "building",
            "units": "metric",
            "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 0.0, "heading_deg": 0.0},
            "components": [seeded_col],
            "metadata": {"cde_state": "WIP", "cde_suitability": "S0"},
        },
    )
    db_session.add(rev)
    db_session.flush()

    head = ProjectHead(
        project_id=proj.id,
        canonical_scenario_id=scen.id,
        head_revision_id=rev.id,
        head_etag='"rev-1-seed"',
        collaborative_mode=False,
        event_sequence=1,
    )
    db_session.add(head)
    db_session.commit()
    return {
        "project": proj,
        "scenario": scen,
        "revision": rev,
        "owner": owner,
        "editor": editor,
        "reviewer": reviewer,
        "viewer": viewer,
        "outsider": outsider,
    }


def _stage_sample_3d_draft(db_session, *, user_id: int, project: Project, rev: ModelRevision, label: str = "Patched Col"):
    from app.services.design.catalog_identity import ensure_component_identity

    patched_col = ensure_component_identity(
        {
            "id": "col-1",
            "name": label,
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.45, 0.45, 3.5]},
            "transform": {"position": [1.0, 0.0, 1.75], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "M30 Concrete", "color": "#94a3b8", "roughness": 0.7, "metalness": 0.1},
        },
        in_place=True,
    )
    doc = {
        "schema_version": 1,
        "project_id": project.id,
        "project_type": project.project_type,
        "units": "metric",
        "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": [patched_col],
        "metadata": {"cde_state": "WIP", "cde_suitability": "S0"},
    }
    return AssistantDraftService().stage_tool_draft(
        db_session,
        user_id=user_id,
        project_id=project.id,
        tool_name="edit_3d_model",
        arguments={"action": "edit_component", "component_id": "col-1", "position": [1.0, 0.0, 1.75]},
        owner_summary=f"Stage {label}",
        changed_3d_count=1,
        staged_payload_extra={"candidate_doc": doc, "bim_qa_mode": "warn"},
    )


def _client_for(db_session, user_id: int) -> TestClient:
    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    return TestClient(app)


def test_fault_hooks_and_outbox_recovery_and_409_guards(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    env = _seed_project_and_users(db_session)
    proj, rev, owner = env["project"], env["revision"], env["owner"]
    svc = AssistantDraftService()

    # 0) after_staging fault hook -> cleans up any staged Phase-A temp files
    staged0 = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="AfterStaging")
    from app.services.assistant.artifact_outbox import get_draft_staging_root
    with pytest.raises(RuntimeError, match="fault:after_staging"):
        with fault_hook_context("after_staging"):
            svc.accept_draft(
                db_session,
                owner.id,
                staged0["draftId"],
                client_request_id="req-after-staging",
                expected_package_hash=staged0["packageHash"],
            )
    assert list(get_draft_staging_root().rglob("*")) == [] or all(p.is_dir() for p in get_draft_staging_root().rglob("*"))

    # 1) before_commit fault hook -> clean DB rollback and staged file cleanup
    staged1 = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="BeforeCommit")
    rev_count_before = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    with pytest.raises(RuntimeError, match="fault:before_commit"):
        with fault_hook_context("before_commit"):
            svc.accept_draft(
                db_session,
                owner.id,
                staged1["draftId"],
                client_request_id="req-before-commit",
                expected_package_hash=staged1["packageHash"],
            )
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before
    assert db_session.query(AssistantAcceptanceReceipt).filter_by(client_request_id="req-before-commit").first() is None
    assert db_session.query(ArtifactPublicationJob).count() == 0

    # 2) after_commit_before_publish fault hook -> DB committed with PENDING_ARTIFACTS, export 409, then reconcile_receipt recovers
    staged2 = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="AfterCommit")
    with pytest.raises(RuntimeError, match="fault:after_commit_before_publish"):
        with fault_hook_context("after_commit_before_publish"):
            svc.accept_draft(
                db_session,
                owner.id,
                staged2["draftId"],
                client_request_id="req-after-commit",
                expected_package_hash=staged2["packageHash"],
            )

    rec2 = db_session.query(AssistantAcceptanceReceipt).filter_by(client_request_id="req-after-commit").one()
    assert rec2.publication_state == "PENDING_ARTIFACTS"
    jobs2 = db_session.query(ArtifactPublicationJob).filter_by(receipt_id=rec2.id).all()
    assert len(jobs2) >= 1
    assert all(j.status == "PENDING" for j in jobs2)

    # 409 ARTIFACT_PUBLISHING on direct export guard & HTTP route
    with pytest.raises(HTTPException) as exc_409:
        assert_artifacts_published_or_409(db_session, project_id=proj.id, revision_id=rec2.model_revision_id)
    assert exc_409.value.status_code == 409
    assert exc_409.value.detail["code"] == "ARTIFACT_PUBLISHING"

    with _client_for(db_session, owner.id) as c:
        exp_resp = c.get(f"/api/projects/{proj.id}/exports/model.glb?revision_id={rec2.model_revision_id}")
        assert exp_resp.status_code == 409
        assert exp_resp.json()["detail"]["code"] == "ARTIFACT_PUBLISHING"
        pdf_resp = c.get(
            f"/api/projects/{proj.id}/exports/pdf?mode=exact_revision&scenario_id={env['scenario'].id}&revision_id={rec2.model_revision_id}"
        )
        assert pdf_resp.status_code == 409
        assert pdf_resp.json()["detail"]["code"] == "ARTIFACT_PUBLISHING"
    app.dependency_overrides.clear()

    # Reconcile recovers to PUBLISHED
    reconciled2 = reconcile_receipt(db_session, rec2.id, actor_id=owner.id)
    assert reconciled2.publication_state == "PUBLISHED"
    assert_artifacts_published_or_409(db_session, project_id=proj.id, revision_id=rec2.model_revision_id)

    # 3) during_artifact_publish & during_publish alias fault hooks -> FAILED_RETRYABLE with backoff, then DEAD_LETTER
    staged3 = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="DuringPublish")
    with fault_hook_context("during_publish"):
        resp3 = svc.accept_draft(
            db_session,
            owner.id,
            staged3["draftId"],
            client_request_id="req-during-pub",
            expected_package_hash=staged3["packageHash"],
        )
    assert resp3["publicationState"] == "FAILED_RETRYABLE"
    job3 = db_session.query(ArtifactPublicationJob).filter_by(receipt_id=resp3["receiptId"]).first()
    assert job3 is not None
    assert job3.status == "FAILED_RETRYABLE"
    assert job3.attempt_count == 1
    assert job3.next_retry_at is not None

    # Exhaust attempts -> DEAD_LETTER
    job3.attempt_count = job3.max_attempts - 1
    job3.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()
    with fault_hook_context("during_artifact_publish"):
        reconcile_pending_outbox(db_session)
    db_session.refresh(job3)
    assert job3.status == "DEAD_LETTER"

    # Manual /receipts/{id}/reconcile-artifacts recovers even after fault cleared
    job3.status = "FAILED_RETRYABLE"
    job3.attempt_count = 1
    job3.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    with _client_for(db_session, owner.id) as c:
        rec_resp = c.post(f"/api/assistant/receipts/{resp3['receiptId']}/reconcile-artifacts")
        assert rec_resp.status_code == 200
        assert rec_resp.json()["publicationState"] == "PUBLISHED"
    app.dependency_overrides.clear()

    # 4) after_publish_before_mark_published -> idempotent retry marks PUBLISHED cleanly
    staged4 = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="AfterPublish")
    with fault_hook_context("after_publish_before_mark_published"):
        resp4 = svc.accept_draft(
            db_session,
            owner.id,
            staged4["draftId"],
            client_request_id="req-after-pub",
            expected_package_hash=staged4["packageHash"],
        )
    assert resp4["publicationState"] in ("FAILED_RETRYABLE", "PENDING_ARTIFACTS")
    job4 = db_session.query(ArtifactPublicationJob).filter_by(receipt_id=resp4["receiptId"]).first()
    job4.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    reconciled4 = reconcile_receipt(db_session, resp4["receiptId"], actor_id=owner.id)
    assert reconciled4.publication_state == "PUBLISHED"


def test_sweep_orphan_draft_staging_immunity(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_STAGING_TTL_HOURS", 1)
    env = _seed_project_and_users(db_session)
    proj, rev = env["project"], env["revision"]

    from app.services.assistant.artifact_outbox import get_draft_staging_root

    staging_root = get_draft_staging_root()
    protected_dir = staging_root / "protected-attempt"
    orphan_dir = staging_root / "orphan-attempt"
    protected_dir.mkdir(parents=True, exist_ok=True)
    orphan_dir.mkdir(parents=True, exist_ok=True)
    protected_file = protected_dir / "model.glb"
    orphan_file = orphan_dir / "old.glb"
    protected_file.write_bytes(b"glTF")
    orphan_file.write_bytes(b"junk")

    old_ts = (datetime.now(timezone.utc) - timedelta(hours=5)).timestamp()
    import os
    os.utime(protected_file, (old_ts, old_ts))
    os.utime(protected_dir, (old_ts, old_ts))
    os.utime(orphan_file, (old_ts, old_ts))
    os.utime(orphan_dir, (old_ts, old_ts))

    db_session.add(
        ArtifactPublicationJob(
            id="pub-protected-1",
            receipt_id="rcpt-protected-1",
            project_id=proj.id,
            model_revision_id=rev.id,
            artifact_kind="glb",
            staged_path=str(protected_file),
            expected_sha256="a" * 64,
            expected_bytes=4,
            status="FAILED_RETRYABLE",
            attempt_count=1,
            max_attempts=5,
            created_at=datetime.now(timezone.utc) - timedelta(hours=5),
        )
    )
    db_session.commit()

    sweep_res = sweep_orphan_draft_staging(db_session)
    assert protected_file.exists()
    assert not orphan_dir.exists()
    assert sweep_res >= 1


def test_idempotency_replay_conflict_and_rbac_owner_vs_editor(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    env = _seed_project_and_users(db_session)
    proj, rev, owner, editor, viewer = env["project"], env["revision"], env["owner"], env["editor"], env["viewer"]

    # Viewer cannot stage
    with pytest.raises(HTTPException) as viewer_exc:
        AssistantDraftService().stage_tool_draft(
            db_session,
            user_id=viewer.id,
            project_id=proj.id,
            tool_name="edit_3d_model",
            arguments={},
            owner_summary="Viewer test",
        )
    assert viewer_exc.value.status_code == 403

    # Editor CAN stage draft
    staged = _stage_sample_3d_draft(db_session, user_id=editor.id, project=proj, rev=rev, label="EditorStaged")
    draft_id = staged["draftId"]
    pkg_hash = staged["packageHash"]

    # Editor CANNOT accept to project_head -> 403 OWNER_ACCEPTANCE_REQUIRED
    with _client_for(db_session, editor.id) as c:
        resp_ed = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={"clientRequestId": "crid-ed-1", "target": "project_head", "expectedPackageHash": pkg_hash},
        )
        assert resp_ed.status_code == 403
        assert resp_ed.json()["detail"]["code"] == "OWNER_ACCEPTANCE_REQUIRED"
    app.dependency_overrides.clear()

    # Owner CAN accept to project_head (including discardManualEdits flag) -> 200
    with _client_for(db_session, owner.id) as c:
        resp_ok = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={
                "clientRequestId": "crid-owner-1",
                "target": "project_head",
                "expectedPackageHash": pkg_hash,
                "discardManualEdits": True,
            },
        )
        assert resp_ok.status_code == 200
        body_ok = resp_ok.json()
        assert body_ok["acceptedTarget"] == "project_head"
        from app.db.models import ProjectEvent
        ev_row = (
            db_session.query(ProjectEvent)
            .filter_by(project_id=proj.id, event_type="assistant.draft_accepted")
            .order_by(ProjectEvent.sequence.desc())
            .first()
        )
        assert ev_row is not None
        assert ev_row.payload_json["receipt"]["receiptId"] == body_ok["receiptId"]
        rev_after = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()

        # Idempotent replay with same clientRequestId + same packageHash -> 200 identical receipt, no new revision
        resp_replay = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={"clientRequestId": "crid-owner-1", "target": "project_head", "expectedPackageHash": pkg_hash},
        )
        assert resp_replay.status_code == 200
        assert resp_replay.json()["receiptId"] == body_ok["receiptId"]
        assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_after

        # Reuse same clientRequestId with mismatched packageHash -> 409 IDEMPOTENCY_KEY_REUSE_CONFLICT
        resp_conflict = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={"clientRequestId": "crid-owner-1", "target": "project_head", "expectedPackageHash": "wrong" * 16},
        )
        assert resp_conflict.status_code == 409
        assert resp_conflict.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSE_CONFLICT"
    app.dependency_overrides.clear()


def test_feature_flag_disabled_read_only_matrix_and_self_approval_ban(db_session, monkeypatch):
    env = _seed_project_and_users(db_session)
    proj, rev, owner = env["project"], env["revision"], env["owner"]

    # LLM Self-Approval Hard Ban (403 ASSISTANT_SELF_APPROVAL_FORBIDDEN)
    req_ctx = SimpleNamespace(project_id=proj.id, revision_id=rev.id, selected_ids=[], dirty=False, autonomous_mode=True)
    for banned_tool, tool_args in (
        ("approve_project_concept", {"project_id": proj.id, "note": "auto"}),
        ("approve_pipeline_part", {"project_id": proj.id, "zone_id": "z1", "part_id": "p1", "note": "auto"}),
    ):
        with pytest.raises(HTTPException) as ban_exc:
            site_tools.dispatch_model_tool(banned_tool, tool_args, db_session, owner.id, req_ctx)
        assert ban_exc.value.status_code == 403
        assert ban_exc.value.detail["code"] == "ASSISTANT_SELF_APPROVAL_FORBIDDEN"

    # ask_engineering_clarification stays available in autonomous=True
    from app.api.routes.site_assistant import Turn, _prune_tools_by_intent, turn_tools
    auto_turn = Turn(
        request_id=str(uuid4()),
        project_id=proj.id,
        message="/autonomous design a 30m steel shed",
        autonomous_mode=True,
    )
    tool_names = {t["function"]["name"] for t in turn_tools(auto_turn)}
    assert "ask_engineering_clarification" in tool_names
    assert "approve_project_concept" not in tool_names
    assert "approve_pipeline_part" not in tool_names

    # Stage an open draft while enabled, then flip ASSISTANT_DRAFT_GATEWAY_ENABLED=False
    staged = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="WillCancel")

    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", False)
    ro_names = {t["function"]["name"] for t in turn_tools(auto_turn)}
    assert "edit_3d_model" not in ro_names
    assert "inspect_3d_model" in ro_names

    with _client_for(db_session, owner.id) as c:
        st_resp = c.get("/api/assistant/status")
        assert st_resp.status_code == 200
        assert st_resp.json()["mode"] == "read_only_preview"

        list_resp = c.get(f"/api/assistant/drafts?project_id={proj.id}")
        assert list_resp.status_code == 200

        for path, body in (
            (f"/api/assistant/drafts/{staged['draftId']}/accept", {"clientRequestId": "disabled-1", "expectedPackageHash": staged["packageHash"]}),
            (f"/api/assistant/drafts/{staged['draftId']}/refresh-stale", {}),
            (f"/api/assistant/drafts/{staged['draftId']}/conflicts/c1/resolve", {"resolution": "use_ai"}),
            ("/api/assistant/approve-proposal", {"page": "/dashboard", "project_id": proj.id, "task_id": str(uuid4()), "proposal_id": "a" * 64, "approve": True}),
        ):
            r = c.post(path, json=body)
            assert r.status_code == 503, f"{path} returned {r.status_code}: {r.text}"
            assert r.json()["detail"]["code"] == "DRAFT_GATEWAY_DISABLED"

        # Dismiss MUST still succeed cleanly (200) when gateway is disabled, leaving ProjectHead intact
        head_before = db_session.get(ProjectHead, proj.id).head_revision_id
        dis_resp = c.post(f"/api/assistant/drafts/{staged['draftId']}/dismiss", json={})
        assert dis_resp.status_code == 200
        assert dis_resp.json()["draft"]["status"] == "DISMISSED"
        assert "staged2dDiff" in dis_resp.json()
        assert "staged3dDiff" in dis_resp.json()
        assert db_session.get(ProjectHead, proj.id).head_revision_id == head_before
    app.dependency_overrides.clear()

    # Also verify direct startup sweep cancels an open draft directly
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)
    staged_direct = _stage_sample_3d_draft(db_session, user_id=owner.id, project=proj, rev=rev, label="StartupCancel")
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", False)
    assert cancel_open_drafts_when_gateway_disabled(db_session) >= 1
    assert db_session.get(AssistantDraftSession, staged_direct["draftId"]).status == "CANCELLED_GATEWAY_DISABLED"


def test_direct_write_bypasses_closed_and_no_get_owned_project_leaks(db_session, monkeypatch):
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)
    env = _seed_project_and_users(db_session)
    proj, rev, owner = env["project"], env["revision"], env["owner"]

    rev_count_0 = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    proj_count_0 = db_session.query(Project).count()
    cad_count_0 = db_session.query(CadCommandJournal).filter_by(project_id=proj.id).count()

    req = SimpleNamespace(
        page=f"/projects/{proj.id}/workspace",
        project_id=proj.id,
        revision_id=rev.id,
        selected_ids=[],
        dirty=False,
        autonomous_mode=True,
        attachment_ids=[],
        pre_conversation_id=None,
        draft_id=None,
    )

    # 1. edit_3d_model (edit_component)
    r1 = site_tools.execute(
        "edit_3d_model",
        {"project_id": proj.id, "action": "edit_component", "component_id": "col-1", "position": [2.0, 0.0, 1.6]},
        db_session,
        owner.id,
        req,
    )
    assert r1["saved"] is False and r1["draftId"].startswith("drft-")
    assert "draft" in r1 and "staged2dDiff" in r1 and "staged3dDiff" in r1

    # 2. patch_selected_zone
    r2 = site_tools.execute(
        "patch_selected_zone",
        {"project_id": proj.id, "component_ids": ["col-1"], "translate_m": [0.5, 0.0, 0.0]},
        db_session,
        owner.id,
        req,
    )
    assert r2["saved"] is False and r2["draftId"].startswith("drft-")

    # 3. add_local_civil_feature
    r3 = site_tools.execute(
        "add_local_civil_feature",
        {"project_id": proj.id, "feature_type": "canopy_shelter", "position": [8.0, 8.0, 0.0]},
        db_session,
        owner.id,
        req,
    )
    assert r3["saved"] is False and r3["draftId"].startswith("drft-")

    # 4. propagate_cross_discipline_changes
    r4 = site_tools.execute(
        "propagate_cross_discipline_changes",
        {"project_id": proj.id, "trigger_node": "steel_member_sizing"},
        db_session,
        owner.id,
        req,
    )
    assert r4["saved"] is False and r4["draftId"].startswith("drft-")

    # 5. cad2d_apply_commands even with dirty=False
    r5 = site_tools.execute(
        "cad2d_apply_commands",
        {"project_id": proj.id, "command_lines": ["LINE 0,0 5,0"]},
        db_session,
        owner.id,
        req,
    )
    assert r5["kind"] == "cad2d_ghost_proposal"
    assert r5["saved"] is False and r5["draftId"].startswith("drft-")

    # 6. create_project
    r6 = site_tools.execute(
        "create_project",
        {"name": "Staged Bridge Project", "project_type": "bridge"},
        db_session,
        owner.id,
        req,
    )
    assert r6["kind"] == "project_draft_staged"
    assert r6["saved"] is False and r6["projectId"] is None and r6["draftId"].startswith("drft-")

    # Verify ZERO side-effect mutations persisted to domain tables!
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_0
    assert db_session.query(Project).count() == proj_count_0
    assert db_session.query(CadCommandJournal).filter_by(project_id=proj.id).count() == cad_count_0

    # Static AST/source verification: zero get_owned_project references in M2.2 guarded modules
    backend_root = Path(__file__).resolve().parents[1]
    for rel in (
        "app/services/assistant/site_tools.py",
        "app/services/assistant/workspace_tools.py",
        "app/services/assistant/ownership.py",
        "app/services/sql_recovery.py",
        "app/experimental/cad_artifacts.py",
        "app/experimental/cad_capability.py",
        "app/services/private_publication.py",
    ):
        text = (backend_root / rel).read_text(encoding="utf-8")
        assert "get_owned_project" not in text, f"{rel} still references get_owned_project"


def test_billing_per_user_spend_invariants_and_site_store_retired(db_session):
    u = User(name="BillUser", email="bill_m22@example.test", role="user", plan="pro")
    db_session.add(u)
    db_session.commit()

    # Create a stale RESERVED row (>300s) -> reaped to INTERRUPTED automatically on next spend check
    stale_id = str(uuid4())
    stale_row = AssistantSpendReservation(
        id=f"sres-{uuid4().hex[:16]}",
        user_id=u.id,
        project_id=0,
        request_id=stale_id,
        round_index=0,
        model="gemini-2.5-flash",
        status="RESERVED",
        reserved_usd=0.05,
        actual_usd=None,
        reserved_tokens=1000,
        actual_tokens=None,
        created_at=datetime.now(timezone.utc) - timedelta(seconds=360),
    )
    db_session.add(stale_row)
    db_session.commit()

    snap = ai_billing.spend_snapshot(db_session, u.id)
    db_session.refresh(stale_row)
    assert stale_row.status == "INTERRUPTED"
    assert not snap["active_user"]

    # Retired site_store writes fail with 410 SITE_STORE_RETIRED
    for fn, call_args in (
        (site_store.reserve, (u.id, 0, str(uuid4()), "gemini-2.5-flash", 0.01, 100, {})),
        (site_store.reserve_next, (u.id, str(uuid4()), {"reserved_usd": 0.01, "tokens": 100}, {"requests": []})),
        (site_store.settle, (u.id, str(uuid4()), 0, None, {"requests": [{}]})),
        (site_store.finish, (u.id, str(uuid4()), {})),
        (site_store.archive_thread, (u.id, 1, "th-1")),
    ):
        with pytest.raises(HTTPException) as exc:
            fn(*call_args)
        assert exc.value.status_code == 410
        assert exc.value.detail["code"] == "SITE_STORE_RETIRED"
