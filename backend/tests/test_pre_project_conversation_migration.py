"""Tests for Wave 2 M2.2: Pre-Project Conversation Persistence, Atomic Thread Migration, Attachment Re-pinning & Idempotency."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.core.security import get_current_user_id
from app.db.models import (
    PreProjectConversation,
    PreProjectMessage,
    Project,
    ProjectCreationReceipt,
    ProjectHead,
    ProjectMember,
    User,
)
from app.db.session import get_db
from app.main import app
from app.services.assistant.draft_service import (
    AssistantDraftService,
    append_pre_project_message,
    get_or_create_pre_project_conversation,
    list_pre_project_messages,
    lock_pre_project_conversation,
)
from app.services.ingestion import ingest_attachment, store as ingestion_store


def _client_for(db_session, user_id: int) -> TestClient:
    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    return TestClient(app)


def test_pre_project_role_normalization_and_atomic_migration_with_attachments(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    owner = User(name="PreOwner", email="pre_owner@example.test", role="user", plan="pro")
    db_session.add(owner)
    db_session.commit()

    # Ingest a pre-project attachment (project_id=None)
    att = ingest_attachment(
        b"%PDF-1.4\n%Pre-project concept brief\n",
        filename="concept.pdf",
        user_id=owner.id,
        project_id=None,
    )
    assert ingestion_store.get_attachment_summary(att.attachment_id, user_id=owner.id, project_id=None).attachment_id == att.attachment_id

    conv = get_or_create_pre_project_conversation(db_session, owner.id, title="Pre-Project Truss Hall")
    lock_pre_project_conversation(db_session, conv.id)

    m1 = append_pre_project_message(
        db_session,
        user_id=owner.id,
        pre_conversation_id=conv.id,
        role="user",
        parts=[{"text": "Design a 24m PEB hall"}],
        context={"attachment_ids": [att.attachment_id]},
        client_request_id="turn-1",
    )
    # Idempotent replay on same client_request_id + normalized role
    m1_dup = append_pre_project_message(
        db_session,
        user_id=owner.id,
        pre_conversation_id=conv.id,
        role="USER",
        parts=[{"text": "Design a 24m PEB hall"}],
        client_request_id="turn-1",
    )
    assert m1_dup.id == m1.id
    assert m1.role == "USER"
    assert m1.sequence == 1

    m2 = append_pre_project_message(
        db_session,
        user_id=owner.id,
        pre_conversation_id=conv.id,
        role="assistant",
        parts=[{"text": "Please confirm wind speed and clear height."}],
        clarification_state={"clarificationId": "clr-1", "questions": [{"id": "q1"}]},
        client_request_id="turn-1:assistant",
    )
    assert m2.role == "ASSISTANT"
    assert m2.sequence == 2

    m3 = append_pre_project_message(
        db_session,
        user_id=owner.id,
        pre_conversation_id=conv.id,
        role="tool_error",
        parts=[{"text": "Transient timeout logged."}],
        client_request_id="turn-1:sys",
    )
    assert m3.role == "SYSTEM_EVENT"
    assert m3.sequence == 3
    db_session.commit()

    msgs_before = list_pre_project_messages(db_session, owner.id, conv.id)
    assert [m["role"] for m in msgs_before] == ["USER", "ASSISTANT", "SYSTEM_EVENT"]

    # Stage a create_project draft bound to pre_conversation_id + attachment
    svc = AssistantDraftService()
    staged = svc.stage_tool_draft(
        db_session,
        user_id=owner.id,
        project_id=None,
        pre_conversation_id=conv.id,
        tool_name="create_project",
        arguments={"name": "Migrated Truss Hall", "project_type": "building", "units": "metric"},
        target_scope="new_project",
        owner_summary="Create Migrated Truss Hall project",
        staged_payload_extra={
            "project_spec": {"name": "Migrated Truss Hall", "project_type": "building", "units": "metric"},
            "attachment_ids": [att.attachment_id],
        },
    )
    draft_id = staged["draftId"]
    pkg_hash = staged["packageHash"]

    with _client_for(db_session, owner.id) as c:
        resp = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={
                "clientRequestId": "accept-create-1",
                "creationClientRequestId": "create-req-1",
                "target": "new_project",
                "expectedPackageHash": pkg_hash,
            },
        )
        assert resp.status_code == 200, resp.text
        receipt = resp.json()
        new_proj_id = receipt["projectId"]
        assert new_proj_id > 0

        # Verify project, owner ProjectMember, ProjectHead, ProjectCreationReceipt created atomically
        assert db_session.get(Project, new_proj_id) is not None
        pm_row = (
            db_session.query(ProjectMember)
            .filter_by(project_id=new_proj_id, user_id=owner.id, role="owner")
            .first()
        )
        assert pm_row is not None
        assert db_session.get(ProjectHead, new_proj_id) is not None
        pcr = (
            db_session.query(ProjectCreationReceipt)
            .filter_by(owner_user_id=owner.id, creation_client_request_id="create-req-1")
            .one()
        )
        assert pcr.project_id == new_proj_id

        # Verify PreProjectConversation marked migrated & ProjectConversationMessage rows inserted in sequence order
        db_session.refresh(conv)
        assert conv.status == "migrated"
        assert conv.migrated_project_id == new_proj_id
        assert conv.migrated_conversation_id == pcr.project_conversation_id

        migrated_rows = db_session.execute(
            text(
                "SELECT sequence, role, client_request_id FROM conversation_messages "
                "WHERE conversation_id = :cid ORDER BY sequence ASC"
            ),
            {"cid": conv.migrated_conversation_id},
        ).fetchall()
        assert [(r[0], r[1]) for r in migrated_rows] == [(1, "USER"), (2, "ASSISTANT"), (3, "SYSTEM_EVENT")]
        # Distinct client_request_id values
        req_ids = [r[2] for r in migrated_rows]
        assert len(set(req_ids)) == 3

        # Verify attachment was re-pinned to the newly created project!
        import pytest as _pytest
        assert ingestion_store.get_attachment_summary(att.attachment_id, user_id=owner.id, project_id=new_proj_id).attachment_id == att.attachment_id
        with _pytest.raises(ingestion_store.AttachmentAccessError):
            ingestion_store.get_attachment_summary(att.attachment_id, user_id=owner.id, project_id=new_proj_id + 9999)

        # Replay with same creationClientRequestId + expectedPackageHash -> 200 idempotent replay (no duplicate project!)
        proj_count_before = db_session.query(Project).count()
        replay_resp = c.post(
            f"/api/assistant/drafts/{draft_id}/accept",
            json={
                "clientRequestId": "accept-create-1",
                "creationClientRequestId": "create-req-1",
                "target": "new_project",
                "expectedPackageHash": pkg_hash,
            },
        )
        assert replay_resp.status_code == 200
        assert replay_resp.json()["projectId"] == new_proj_id
        assert db_session.query(Project).count() == proj_count_before

        # Attempting a SECOND project creation from the same already-migrated pre_conversation_id -> 409 PROJECT_ALREADY_CREATED_FROM_CONVERSATION
        staged2 = svc.stage_tool_draft(
            db_session,
            user_id=owner.id,
            project_id=None,
            pre_conversation_id=conv.id,
            tool_name="create_project",
            arguments={"name": "Duplicate Project", "project_type": "building", "units": "metric"},
            target_scope="new_project",
            staged_payload_extra={"project_spec": {"name": "Duplicate Project", "project_type": "building", "units": "metric"}},
        )
        dup_resp = c.post(
            f"/api/assistant/drafts/{staged2['draftId']}/accept",
            json={
                "clientRequestId": "accept-create-2",
                "creationClientRequestId": "create-req-2",
                "target": "new_project",
                "expectedPackageHash": staged2["packageHash"],
            },
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["detail"]["code"] == "PROJECT_ALREADY_CREATED_FROM_CONVERSATION"

        # Project with immutable Stage-1 conversation_messages returns clean 409 (respecting Stage-1 immutability),
        # while a project without immutable Stage-1 rows referenced by PreProjectConversation cleans back-refs & deletes 204!
        del_imm = c.delete(f"/api/projects/{new_proj_id}?force=true")
        assert del_imm.status_code == 409

        p_plain = Project(user_id=owner.id, name="Plain Migrated Ref", project_type="building", status="draft", units="metric")
        db_session.add(p_plain)
        db_session.flush()
        from datetime import datetime, timedelta, timezone
        conv_plain = PreProjectConversation(
            id="pre-plain-del",
            owner_user_id=owner.id,
            title="Plain",
            status="migrated",
            migrated_project_id=p_plain.id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        db_session.add(conv_plain)
        db_session.commit()

        del_resp = c.delete(f"/api/projects/{p_plain.id}?force=true")
        assert del_resp.status_code == 204, del_resp.text
        db_session.refresh(conv_plain)
        assert conv_plain.migrated_project_id is None
        assert conv_plain.migrated_conversation_id is None
    app.dependency_overrides.clear()
