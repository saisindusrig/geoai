"""3-Phase Saga Assistant Draft Service & Atomic Pre-Project Thread Migration."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from typing import Any, Callable
from uuid import uuid4
import zlib

from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.project_access import (
    ALL_STUDIOS,
    require_project_capability,
)
from app.db.models import (
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    AssistantDraftBlob,
    AssistantDraftSession,
    AssistantDraftVersion,
    AssistantReviewPackage,
    AuditLog,
    Base,
    CadCommandJournal,
    CadEntityLock,
    DesignScenario,
    ModelElementLease,
    ModelPlacement,
    ModelRevision,
    PreProjectConversation,
    PreProjectMessage,
    Project,
    ProjectCreationReceipt,
    ProjectEvent,
    ProjectHead,
    ProjectMember,
    StudioWorkingModel,
)
from app.domain.assistant_drafts import (
    AcceptanceReceiptContract,
    CheckRecordContract,
    DraftConflictContract,
    DraftVersionContract,
    ReviewPackageContract,
    SourceSnapshotContract,
)
from app.services.assistant.artifact_outbox import (
    _fault_hook,
    cleanup_attempt_staging,
    reconcile_receipt,
    stage_artifact_bytes,
)
from app.services.assistant.storage import lock_project
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.ingestion.store import repin_attachments_to_project
from app.services.pipeline.command_service import ProjectCommandService, canonical_hash

logger = logging.getLogger(__name__)

_OPEN_DRAFT_STATUSES = ("ACTIVE", "STALE", "CONFLICT")
_ROLE_MAP = {
    "USER": "USER",
    "HUMAN": "USER",
    "ASSISTANT": "ASSISTANT",
    "MODEL": "ASSISTANT",
    "AI": "ASSISTANT",
    "SYSTEM": "SYSTEM_EVENT",
    "SYSTEM_EVENT": "SYSTEM_EVENT",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utcnow_iso() -> str:
    return _utcnow().isoformat()


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_role(raw_role: str | None) -> str:
    key = str(raw_role or "USER").strip().upper()
    if key in _ROLE_MAP:
        return _ROLE_MAP[key]
    if any(tok in key for tok in ("SYSTEM", "TOOL", "EVENT", "ERROR")):
        return "SYSTEM_EVENT"
    return "USER"


def is_gateway_enabled() -> bool:
    return bool(getattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True))


def cancel_open_drafts_when_gateway_disabled(db: Session) -> int:
    """Cancel all active/stale/conflicted drafts when ASSISTANT_DRAFT_GATEWAY_ENABLED is False."""
    if is_gateway_enabled():
        return 0
    rows = (
        db.query(AssistantDraftSession)
        .filter(AssistantDraftSession.status.in_(_OPEN_DRAFT_STATUSES))
        .all()
    )
    if not rows:
        return 0
    now = _utcnow()
    for row in rows:
        row.status = "CANCELLED_GATEWAY_DISABLED"
        row.updated_at = now
    db.commit()
    return len(rows)


def assert_gateway_enabled_or_503(db: Session) -> None:
    if not is_gateway_enabled():
        cancel_open_drafts_when_gateway_disabled(db)
        raise HTTPException(
            status_code=503,
            detail={
                "code": "DRAFT_GATEWAY_DISABLED",
                "message": "Assistant draft mutations are disabled while ASSISTANT_DRAFT_GATEWAY_ENABLED is false.",
            },
        )


def lock_pre_project_conversation(db: Session, pre_conversation_id: str) -> None:
    """Acquire row/write lock on a pre-project conversation prior to migration or message append."""
    bind = db.get_bind()
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        db.execute(
            sa.text("SELECT id FROM pre_project_conversations WHERE id = :cid FOR UPDATE"),
            {"cid": pre_conversation_id},
        ).first()
        return
    db.execute(
        sa.update(PreProjectConversation)
        .where(PreProjectConversation.id == pre_conversation_id)
        .values(id=PreProjectConversation.id)
    )


def get_or_create_pre_project_conversation(
    db: Session,
    user_id: int,
    *,
    pre_conversation_id: str | None = None,
    title: str | None = None,
) -> PreProjectConversation:
    ttl_days = max(1, int(getattr(settings, "ASSISTANT_PRE_PROJECT_TTL_DAYS", 30) or 30))
    now = _utcnow()
    if pre_conversation_id:
        conv = db.get(PreProjectConversation, pre_conversation_id, populate_existing=True)
        if conv is not None:
            if int(conv.owner_user_id) != int(user_id):
                raise HTTPException(status_code=404, detail="Pre-project conversation not found")
            if conv.status == "expired":
                raise HTTPException(
                    status_code=410,
                    detail={"code": "PRE_PROJECT_CONVERSATION_EXPIRED", "message": "Pre-project conversation expired."},
                )
            return conv

    cid = (pre_conversation_id or "").strip() or f"pre-{uuid4().hex[:16]}"
    conv = PreProjectConversation(
        id=cid,
        owner_user_id=int(user_id),
        title=(title or "New Design Session").strip()[:255] or "New Design Session",
        status="active",
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=ttl_days),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def append_pre_project_message(
    db: Session,
    pre_conv: PreProjectConversation | None = None,
    *,
    user_id: int | None = None,
    pre_conversation_id: str | None = None,
    role: str,
    content: dict[str, Any] | None = None,
    parts: list[dict[str, Any]] | None = None,
    context: dict[str, Any] | None = None,
    client_request_id: str | None = None,
    clarification_state: dict[str, Any] | None = None,
) -> PreProjectMessage:
    if pre_conv is None:
        if not pre_conversation_id:
            raise ValueError("pre_conv or pre_conversation_id is required")
        pre_conv = db.get(PreProjectConversation, pre_conversation_id, populate_existing=True)
        if pre_conv is None or (user_id is not None and int(pre_conv.owner_user_id) != int(user_id)):
            raise HTTPException(status_code=404, detail="Pre-project conversation not found")
    lock_pre_project_conversation(db, pre_conv.id)
    norm_role = _normalize_role(role)
    resolved_content = dict(content) if content is not None else {"parts": list(parts or []), "context": dict(context or {})}
    if client_request_id:
        existing = (
            db.query(PreProjectMessage)
            .filter(
                PreProjectMessage.pre_conversation_id == pre_conv.id,
                PreProjectMessage.client_request_id == client_request_id,
                PreProjectMessage.role == norm_role,
            )
            .first()
        )
        if existing is not None:
            if clarification_state is not None:
                existing.clarification_state_json = clarification_state
                db.commit()
            return existing

    max_seq = (
        db.query(sa.func.max(PreProjectMessage.sequence))
        .filter(PreProjectMessage.pre_conversation_id == pre_conv.id)
        .scalar()
    )
    next_seq = int(max_seq or 0) + 1
    msg = PreProjectMessage(
        id=f"pmsg-{uuid4().hex[:16]}",
        pre_conversation_id=pre_conv.id,
        client_request_id=client_request_id,
        sequence=next_seq,
        role=norm_role,
        content_json=resolved_content,
        clarification_state_json=clarification_state,
        created_at=_utcnow(),
    )
    pre_conv.updated_at = _utcnow()
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def update_pre_project_clarification(
    db: Session,
    user_id: int,
    pre_conversation_id: str,
    *,
    clarification_id: str,
    answers: dict[str, Any],
) -> PreProjectMessage | None:
    conv = db.get(PreProjectConversation, pre_conversation_id)
    if conv is None or int(conv.owner_user_id) != int(user_id):
        raise HTTPException(status_code=404, detail="Pre-project conversation not found")
    lock_pre_project_conversation(db, conv.id)
    msgs = (
        db.query(PreProjectMessage)
        .filter(PreProjectMessage.pre_conversation_id == conv.id)
        .order_by(PreProjectMessage.sequence.desc())
        .all()
    )
    for m in msgs:
        cstate = m.clarification_state_json if isinstance(m.clarification_state_json, dict) else {}
        if cstate.get("clarification_id") == clarification_id or cstate.get("clarificationId") == clarification_id:
            m.clarification_state_json = {**cstate, "answers": answers, "status": "answered"}
            db.commit()
            db.refresh(m)
            return m
    return None


def list_pre_project_messages(
    db: Session,
    user_id: int,
    pre_conversation_id: str,
) -> list[dict[str, Any]]:
    conv = db.get(PreProjectConversation, pre_conversation_id)
    if conv is None or int(conv.owner_user_id) != int(user_id):
        raise HTTPException(status_code=404, detail="Pre-project conversation not found")
    rows = (
        db.query(PreProjectMessage)
        .filter(PreProjectMessage.pre_conversation_id == conv.id)
        .order_by(PreProjectMessage.sequence.asc())
        .all()
    )
    return [
        {
            "id": r.id,
            "preConversationId": r.pre_conversation_id,
            "clientRequestId": r.client_request_id,
            "sequence": int(r.sequence),
            "role": r.role,
            "content": dict(r.content_json or {}),
            "clarificationState": r.clarification_state_json,
            "createdAt": _ensure_utc(r.created_at).isoformat(),
        }
        for r in rows
    ]


def _extract_attachment_ids_from_pre_messages(msgs: list[PreProjectMessage]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for m in msgs:
        cjson = m.content_json if isinstance(m.content_json, dict) else {}
        for aid in cjson.get("attachment_ids") or []:
            s = str(aid).strip()
            if s and s not in seen:
                seen.add(s)
                found.append(s)
        req = cjson.get("request") if isinstance(cjson.get("request"), dict) else {}
        for aid in req.get("attachment_ids") or []:
            s = str(aid).strip()
            if s and s not in seen:
                seen.add(s)
                found.append(s)
    return found


def _compress_payload(payload: dict[str, Any]) -> tuple[str, bytes, int]:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    compressed = zlib.compress(raw, level=6)
    return sha, compressed, len(compressed)


def _decompress_payload(blob: AssistantDraftBlob) -> dict[str, Any]:
    raw = zlib.decompress(blob.payload_bytes) if blob.compression == "zlib" else blob.payload_bytes
    return json.loads(raw.decode("utf-8"))


def _compute_project_input_fingerprint(db: Session, project_id: int) -> str:
    """Compute a deterministic fingerprint of authoritative project/site/survey/memory inputs."""
    proj = db.get(Project, project_id)
    payload: dict[str, Any] = {"project_id": int(project_id)}
    if proj is not None:
        payload["project"] = {
            "project_type": proj.project_type,
            "units": proj.units,
            "location_name": proj.location_name,
            "center_lat": proj.center_lat,
            "center_lng": proj.center_lng,
            "boundary_geojson": proj.boundary_geojson,
            "alignment_geojson": proj.alignment_geojson,
            "engineering_crs_epsg": proj.engineering_crs_epsg,
        }
    try:
        from app.services.assistant.memory import MemoryService

        mem_items = MemoryService().list(db, project_id, status="ACCEPTED")
        payload["accepted_memory"] = [
            {
                "id": m.get("id"),
                "version": m.get("version"),
                "contentHash": m.get("contentHash"),
            }
            for m in mem_items
        ]
    except Exception:
        pass
    try:
        from app.db.models import GroundSample, SurveyDataset

        surveys = (
            db.query(SurveyDataset)
            .filter(SurveyDataset.project_id == project_id)
            .order_by(SurveyDataset.id.asc())
            .all()
        )
        if surveys:
            payload["surveys"] = [
                {
                    "id": s.id,
                    "kind": getattr(s, "kind", None),
                    "name": getattr(s, "name", None),
                    "storage_key": getattr(s, "storage_key", None),
                    "source": getattr(s, "source", None),
                    "accuracy_tier": getattr(s, "accuracy_tier", None),
                    "metadata": getattr(s, "metadata_json", None),
                }
                for s in surveys
            ]
        samples = (
            db.query(GroundSample)
            .filter(GroundSample.project_id == project_id)
            .order_by(GroundSample.id.asc())
            .all()
        )
        if samples:
            payload["ground_samples"] = [
                {
                    "id": gs.id,
                    "longitude": getattr(gs, "longitude", None),
                    "latitude": getattr(gs, "latitude", None),
                    "elevation": getattr(gs, "elevation", None),
                    "status": getattr(gs, "status", None),
                    "source": getattr(gs, "source", None),
                    "vertical_reference": getattr(gs, "vertical_reference_json", None),
                }
                for gs in samples
            ]
    except Exception:
        pass
    return canonical_hash(payload)


def capture_source_snapshot(
    db: Session,
    project_id: int | None,
    *,
    review_branch_parent_revision_id: int | None = None,
    input_fingerprint: str | None = None,
) -> SourceSnapshotContract:
    if project_id is None:
        return SourceSnapshotContract(
            project_id=None,
            federated_revision_id=None,
            federated_etag=None,
            cad_journal_seqs={},
            cad_blob_sha256s={},
            studio_working_etags={},
            captured_at=_utcnow_iso(),
            review_branch_parent_revision_id=review_branch_parent_revision_id,
            input_fingerprint=input_fingerprint,
        )
    head = db.get(ProjectHead, project_id, populate_existing=True)
    cad_seqs: dict[str, int] = {}
    cad_shas: dict[str, str] = {}
    for studio in ALL_STUDIOS:
        latest_cad = (
            db.query(CadCommandJournal)
            .filter(CadCommandJournal.project_id == project_id, CadCommandJournal.studio_id == studio)
            .order_by(CadCommandJournal.journal_seq.desc())
            .first()
        )
        if latest_cad is not None:
            cad_seqs[studio] = int(latest_cad.journal_seq)
            cad_shas[studio] = str(latest_cad.result_blob_sha256)

    working_etags: dict[str, str] = {}
    for wm in db.query(StudioWorkingModel).filter(StudioWorkingModel.project_id == project_id).all():
        working_etags[str(wm.studio_id)] = str(wm.working_etag or "")

    head_rev_id = head.head_revision_id if head is not None else None
    eff_parent_rev = (
        review_branch_parent_revision_id
        if review_branch_parent_revision_id is not None
        else head_rev_id
    )
    eff_input_fp = input_fingerprint or _compute_project_input_fingerprint(db, project_id)

    return SourceSnapshotContract(
        project_id=project_id,
        federated_revision_id=head_rev_id,
        federated_etag=head.head_etag if head is not None else None,
        cad_journal_seqs=cad_seqs,
        cad_blob_sha256s=cad_shas,
        studio_working_etags=working_etags,
        captured_at=_utcnow_iso(),
        review_branch_parent_revision_id=eff_parent_rev,
        input_fingerprint=eff_input_fp,
    )


def _snapshot_without_timestamp(snap: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in (snap or {}).items() if k != "captured_at" and k != "capturedAt"}


def _detect_conflicts(
    db: Session,
    *,
    draft: AssistantDraftSession,
    staged_payload: dict[str, Any],
    user_id: int,
    current_snapshot: SourceSnapshotContract,
) -> list[DraftConflictContract]:
    conflicts: list[DraftConflictContract] = []
    base_snap = dict(draft.source_snapshot_json or {})
    cur_snap_dump = current_snapshot.model_dump(mode="json")

    if draft.project_id is not None:
        base_rev = base_snap.get("federated_revision_id")
        cur_rev = cur_snap_dump.get("federated_revision_id")
        if base_rev != cur_rev and draft.target_scope == "project_head":
            conflicts.append(
                DraftConflictContract(
                    conflict_id=f"conf-rev-{uuid4().hex[:8]}",
                    draft_id=draft.id,
                    studio_id=draft.studio_id or "structural",
                    entity_or_component_id=f"revision:{cur_rev}",
                    conflict_kind="stale_base",
                    description=f"Project head moved from revision {base_rev} to {cur_rev} since this draft was staged.",
                    resolution_options=["keep_mine", "use_ai", "manual_merge"],
                )
            )
        if draft.target_scope == "working_branch":
            base_parent_rev = base_snap.get("review_branch_parent_revision_id")
            cur_parent_rev = cur_snap_dump.get("review_branch_parent_revision_id")
            base_fp = base_snap.get("input_fingerprint")
            cur_fp = cur_snap_dump.get("input_fingerprint")
            if (base_parent_rev is not None and cur_parent_rev is not None and base_parent_rev != cur_parent_rev) or (
                base_fp is not None and cur_fp is not None and base_fp != cur_fp
            ):
                conflicts.append(
                    DraftConflictContract(
                        conflict_id=f"conf-branch-{uuid4().hex[:8]}",
                        draft_id=draft.id,
                        studio_id=draft.studio_id or "structural",
                        entity_or_component_id=f"branch:{draft.studio_id or 'studio'}",
                        conflict_kind="stale_base",
                        description="Preliminary working branch parent revision or site input fingerprint changed since draft was staged.",
                        resolution_options=["keep_mine", "use_ai", "manual_merge"],
                    )
                )
        if draft.studio_id:
            base_seq = (base_snap.get("cad_journal_seqs") or {}).get(draft.studio_id)
            cur_seq = (cur_snap_dump.get("cad_journal_seqs") or {}).get(draft.studio_id)
            if base_seq != cur_seq and str(staged_payload.get("tool_name") or "").startswith("cad2d_"):
                conflicts.append(
                    DraftConflictContract(
                        conflict_id=f"conf-cad-{uuid4().hex[:8]}",
                        draft_id=draft.id,
                        studio_id=draft.studio_id,
                        entity_or_component_id=f"cad_seq:{cur_seq}",
                        conflict_kind="concurrent_manual_edit",
                        description=f"2D CAD journal advanced from seq {base_seq} to {cur_seq}.",
                        resolution_options=["keep_mine", "use_ai", "keep_both"],
                    )
                )
            base_wm = (base_snap.get("studio_working_etags") or {}).get(draft.studio_id)
            cur_wm = (cur_snap_dump.get("studio_working_etags") or {}).get(draft.studio_id)
            if base_wm and cur_wm and base_wm != cur_wm and draft.target_scope == "working_branch":
                conflicts.append(
                    DraftConflictContract(
                        conflict_id=f"conf-wm-{uuid4().hex[:8]}",
                        draft_id=draft.id,
                        studio_id=draft.studio_id,
                        entity_or_component_id=f"working_model:{draft.studio_id}",
                        conflict_kind="stale_base",
                        description=f"{draft.studio_id.title()} studio working model changed since draft was staged.",
                        resolution_options=["keep_mine", "use_ai", "manual_merge"],
                    )
                )

        # Check active foreign leases (3D ModelElementLease and 2D CadEntityLock)
        now = _utcnow()
        touched_ids = set(str(x) for x in (staged_payload.get("touched_ids") or []) if x)
        leases = (
            db.query(ModelElementLease)
            .filter(ModelElementLease.project_id == draft.project_id)
            .all()
        )
        for lease in leases:
            if _ensure_utc(lease.expires_at) <= now or int(lease.holder_user_id) == int(user_id):
                continue
            if not touched_ids or lease.target_id in touched_ids:
                conflicts.append(
                    DraftConflictContract(
                        conflict_id=f"conf-lease-{lease.id}",
                        draft_id=draft.id,
                        studio_id=str(lease.studio_id),
                        entity_or_component_id=str(lease.target_id),
                        conflict_kind="lease_held",
                        description=f"Element '{lease.target_id}' is currently locked by user {lease.holder_user_id}.",
                        resolution_options=["keep_mine", "manual_merge"],
                    )
                )
        cad_locks = (
            db.query(CadEntityLock)
            .filter(CadEntityLock.project_id == draft.project_id)
            .all()
        )
        for lk in cad_locks:
            if _ensure_utc(lk.expires_at) <= now or int(lk.holder_user_id) == int(user_id):
                continue
            if str(staged_payload.get("tool_name") or "").startswith("cad2d_") and (
                not touched_ids or lk.target_id in touched_ids
            ):
                conflicts.append(
                    DraftConflictContract(
                        conflict_id=f"conf-cadlk-{lk.id}",
                        draft_id=draft.id,
                        studio_id=str(lk.studio_id),
                        entity_or_component_id=str(lk.target_id),
                        conflict_kind="lease_held",
                        description=f"2D CAD {lk.target_kind} '{lk.target_id}' is locked by user {lk.holder_user_id}.",
                        resolution_options=["keep_mine", "manual_merge"],
                    )
                )

    return conflicts


class AssistantDraftService:
    """Authoritative 3-Phase Saga gateway for staging, reviewing, and accepting assistant changes."""

    def stage_tool_draft(
        self,
        db: Session,
        *,
        user_id: int,
        project_id: int | None,
        pre_conversation_id: str | None = None,
        tool_name: str,
        arguments: dict[str, Any],
        target_scope: str | None = None,
        studio_id: str | None = None,
        owner_summary: str = "",
        readiness_state: str = "PRELIMINARY",
        changed_2d_count: int = 0,
        changed_3d_count: int = 0,
        assumed_inputs: list[str] | None = None,
        checks: list[dict[str, Any]] | None = None,
        staged_payload_extra: dict[str, Any] | None = None,
        pending_clarification_id: str | None = None,
        draft_id: str | None = None,
        staged_2d_summary: dict[str, Any] | None = None,
        staged_3d_summary: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        assert_gateway_enabled_or_503(db)

        if project_id is not None:
            cap = "cad2d:markup_review" if tool_name == "cad2d_apply_commands" else "draft:create_or_edit"
            require_project_capability(db, project_id, user_id, cap, studio_id=studio_id)

        eff_target = target_scope or (
            "new_project"
            if (project_id is None or tool_name == "create_project")
            else (
                "working_branch"
                if arguments.get("target") in ("working_model", "working_branch")
                else "project_head"
            )
        )
        if eff_target not in ("project_head", "working_branch", "new_project"):
            eff_target = "project_head"

        eff_studio_id = studio_id or (staged_payload_extra or {}).get("studio_id") or arguments.get("studio_id")
        if eff_target == "working_branch" and not eff_studio_id:
            tool_studio_map = {
                "design_architecture_studio": "architecture",
                "design_structural_studio": "structural",
                "design_mepf_studio": "mepf",
                "design_civil_infra_studio": "civil",
            }
            eff_studio_id = tool_studio_map.get(tool_name, "structural")
        studio_id = eff_studio_id

        # Ensure pre_conversation_id exists if pre-project
        if project_id is None and pre_conversation_id is None:
            pre_conv = get_or_create_pre_project_conversation(
                db, user_id, title=str(arguments.get("name") or owner_summary or "New Design Session")[:120]
            )
            pre_conversation_id = pre_conv.id

        explicit_parent_rev = (staged_payload_extra or {}).get("review_branch_parent_revision_id")
        explicit_input_fp = (staged_payload_extra or {}).get("input_fingerprint") or arguments.get("input_fingerprint")
        snap = capture_source_snapshot(
            db,
            project_id,
            review_branch_parent_revision_id=explicit_parent_rev,
            input_fingerprint=str(explicit_input_fp) if explicit_input_fp else None,
        )
        snap_dump = snap.model_dump(mode="json")
        snap_hash = canonical_hash(_snapshot_without_timestamp(snap_dump))

        staged_payload = {
            "tool_name": tool_name,
            "arguments": deepcopy(arguments),
            "studio_id": studio_id,
            **(staged_payload_extra or {}),
        }

        headroom_eval: dict[str, Any] = {"violated": False}
        if project_id is not None and pending_clarification_id is None and not staged_payload.get("clarification_answered"):
            from app.services.governance.revalidation_orchestrator import evaluate_clear_headroom_constraint

            cand_doc = staged_payload.get("candidate_doc") if isinstance(staged_payload.get("candidate_doc"), dict) else {}
            sp_merged: dict[str, Any] = {}
            if isinstance(arguments.get("parameters"), dict):
                sp_merged.update(arguments["parameters"])
            for k in (
                "storey_height_m",
                "floor_to_floor_m",
                "floor_height_m",
                "beam_depth_m",
                "plenum_m",
                "plenum_height_m",
                "mepf_plenum_height_m",
                "beam_soffit_z",
                "immutable_constraints",
            ):
                if arguments.get(k) is not None:
                    sp_merged.setdefault(k, arguments[k])
            if isinstance(staged_payload.get("studio_parameters"), dict):
                sp_merged.update(staged_payload["studio_parameters"])
            recalc_sum = staged_payload.get("recalculation_summary") if isinstance(staged_payload.get("recalculation_summary"), dict) else {}
            wall_m = recalc_sum.get("wall_metrics") if isinstance(recalc_sum.get("wall_metrics"), dict) else {}
            mep_c = recalc_sum.get("mepf_clearance") if isinstance(recalc_sum.get("mepf_clearance"), dict) else {}
            if wall_m.get("min_wall_height_m") is not None and "storey_height_m" not in sp_merged:
                sp_merged["storey_height_m"] = wall_m["min_wall_height_m"]
            if mep_c.get("plenum_allowance_m") is not None and "plenum_m" not in sp_merged:
                sp_merged["plenum_m"] = mep_c["plenum_allowance_m"]
            headroom_eval = evaluate_clear_headroom_constraint(
                db,
                project_id,
                components=list(cand_doc.get("components") or staged_payload.get("components") or []),
                studio_parameters=sp_merged,
                immutable_constraints=staged_payload.get("immutable_constraints") or sp_merged.get("immutable_constraints"),
                doc_metadata=cand_doc.get("metadata") if isinstance(cand_doc.get("metadata"), dict) else None,
            )
            if headroom_eval.get("violated"):
                pending_clarification_id = str(headroom_eval["clarification_id"])
                staged_payload["engineering_clarification"] = headroom_eval

        blob_sha, compressed, byte_len = _compress_payload(staged_payload)
        if db.get(AssistantDraftBlob, blob_sha) is None:
            db.add(
                AssistantDraftBlob(
                    sha256=blob_sha,
                    payload_bytes=compressed,
                    byte_length=byte_len,
                    compression="zlib",
                    created_at=_utcnow(),
                )
            )
            db.flush()

        session_row: AssistantDraftSession | None = None
        if draft_id:
            cand = db.get(AssistantDraftSession, draft_id)
            if cand is not None and int(cand.owner_user_id) == int(user_id) and cand.status in _OPEN_DRAFT_STATUSES:
                session_row = cand

        now = _utcnow()
        if session_row is None:
            session_row = AssistantDraftSession(
                id=f"drft-{uuid4().hex[:16]}",
                project_id=project_id,
                pre_conversation_id=pre_conversation_id,
                owner_user_id=int(user_id),
                studio_id=studio_id,
                target_scope=eff_target,
                status="ACTIVE",
                current_version=1,
                source_snapshot_json=snap_dump,
                created_at=now,
                updated_at=now,
            )
            db.add(session_row)
            db.flush()
            ver_num = 1
        else:
            ver_num = int(session_row.current_version or 1) + 1
            session_row.current_version = ver_num
            session_row.target_scope = eff_target
            session_row.studio_id = studio_id or session_row.studio_id
            session_row.source_snapshot_json = snap_dump
            session_row.status = "ACTIVE"
            session_row.updated_at = now
            db.flush()

        eff_readiness = readiness_state if readiness_state != "PROFESSIONALLY_APPROVED" else "COMPUTATIONALLY_VERIFIED"
        if eff_readiness not in ("CONCEPTUAL", "PRELIMINARY", "DETAILED", "COMPUTATIONALLY_VERIFIED"):
            eff_readiness = "PRELIMINARY"

        norm_checks: list[dict[str, Any]] = []
        for idx, chk in enumerate(checks or []):
            c_obj = CheckRecordContract(
                check_id=str(chk.get("check_id") or f"chk-{idx + 1}"),
                discipline=str(chk.get("discipline") or studio_id or "structural"),
                code_clause=str(chk.get("code_clause") or "Preliminary"),
                status=chk.get("status") if chk.get("status") in ("PASSED", "FAILED", "PARTIAL", "UNSUPPORTED", "PENDING") else "PENDING",
                source=chk.get("source") if chk.get("source") in ("USER", "SITE_DATA", "CODE_TABLE", "CAD_PARSED", "IFC_PARSED", "IMAGE_ESTIMATED", "ASSUMED") else "ASSUMED",
                tolerance=str(chk.get("tolerance") or "standard"),
                verifier_version=str(chk.get("verifier_version") or "1.0.0"),
                amendment=str(chk.get("amendment") or "base"),
                utilization=chk.get("utilization"),
            )
            norm_checks.append(c_obj.model_dump(mode="json"))

        precomputed_conflicts: list[DraftConflictContract] = []
        for raw_c in list(staged_payload.get("precomputed_conflicts") or []):
            if isinstance(raw_c, DraftConflictContract):
                c_dict = raw_c.model_dump(mode="json")
            elif isinstance(raw_c, dict):
                c_dict = dict(raw_c)
            else:
                continue
            c_dict["draft_id"] = session_row.id
            c_dict.setdefault("studio_id", studio_id or session_row.studio_id or "architecture")
            precomputed_conflicts.append(DraftConflictContract.model_validate(c_dict))

        detected_conflicts = _detect_conflicts(
            db,
            draft=session_row,
            staged_payload=staged_payload,
            user_id=user_id,
            current_snapshot=snap,
        )
        seen_cids = {c.conflict_id for c in precomputed_conflicts}
        conflicts = list(precomputed_conflicts) + [c for c in detected_conflicts if c.conflict_id not in seen_cids]
        conflicts_dump = [c.model_dump(mode="json") for c in conflicts]
        if conflicts:
            session_row.status = "CONFLICT"

        pkg_id = f"rpkg-{uuid4().hex[:16]}"
        review_pkg_core = {
            "package_id": pkg_id,
            "draft_id": session_row.id,
            "version_number": ver_num,
            "readiness_state": eff_readiness,
            "owner_summary": (owner_summary or f"Prepared {tool_name.replace('_', ' ')} for review.")[:4000],
            "changed_2d_count": max(0, int(changed_2d_count)),
            "changed_3d_count": max(0, int(changed_3d_count)),
            "assumed_inputs": list(assumed_inputs or [])[:100],
            "checks": norm_checks[:500],
            "conflicts": conflicts_dump[:200],
            "pending_clarification_id": pending_clarification_id,
        }
        package_hash = canonical_hash(
            {
                "draft_id": session_row.id,
                "version_number": ver_num,
                "blob_sha256": blob_sha,
                "snapshot_hash": snap_hash,
                "target_scope": eff_target,
                "readiness_state": eff_readiness,
            }
        )
        review_pkg_contract = ReviewPackageContract.model_validate(
            {**review_pkg_core, "package_hash": package_hash}
        )
        review_pkg_dump = review_pkg_contract.model_dump(mode="json", by_alias=True)

        ver_row = AssistantDraftVersion(
            id=f"dver-{uuid4().hex[:16]}",
            draft_id=session_row.id,
            version_number=ver_num,
            blob_sha256=blob_sha,
            staged_2d_summary_json=staged_2d_summary or {"changed_count": changed_2d_count},
            staged_3d_summary_json=staged_3d_summary or {"changed_count": changed_3d_count},
            conflicts_json=conflicts_dump,
            snapshot_hash=snap_hash,
            package_hash=package_hash,
            created_at=now,
        )
        db.add(ver_row)
        db.flush()

        pkg_row = AssistantReviewPackage(
            id=pkg_id,
            draft_id=session_row.id,
            draft_version_id=ver_row.id,
            package_hash=package_hash,
            readiness_state=eff_readiness,
            payload_json=review_pkg_dump,
            created_at=now,
        )
        db.add(pkg_row)
        if project_id is not None:
            db.add(
                AuditLog(
                    user_id=int(user_id),
                    project_id=project_id,
                    action="assistant.draft_staged",
                    entity_type="assistant_draft",
                    entity_id=session_row.id,
                    metadata_json={
                        "tool_name": tool_name,
                        "version": ver_num,
                        "package_hash": package_hash,
                        "target_scope": eff_target,
                        "pending_clarification_id": pending_clarification_id,
                    },
                )
            )
            if headroom_eval.get("violated") and pending_clarification_id:
                from app.services.studios.federated_bim_service import _emit_project_event

                _emit_project_event(
                    db,
                    project_id=project_id,
                    event_type="engineering_clarification",
                    actor_id=user_id,
                    studio_id=studio_id or "structural",  # type: ignore[arg-type]
                    payload={
                        "kind": "engineering_clarification",
                        "clarificationId": pending_clarification_id,
                        "pending_clarification_id": pending_clarification_id,
                        "draftId": session_row.id,
                        "projectId": project_id,
                        "studioId": studio_id or "structural",
                        "clear_headroom_m": headroom_eval.get("clear_headroom_m"),
                        "required_clear_height_m": headroom_eval.get("required_clear_height_m"),
                        "storey_height_m": headroom_eval.get("storey_height_m"),
                        "beam_depth_m": headroom_eval.get("beam_depth_m"),
                        "plenum_m": headroom_eval.get("plenum_m"),
                        "title": headroom_eval.get("title"),
                        "contextSummary": headroom_eval.get("context_summary"),
                        "questions": headroom_eval.get("questions"),
                        "paused": True,
                    },
                )
        db.commit()
        db.refresh(session_row)

        draft_contract = DraftVersionContract(
            draft_id=session_row.id,
            version_number=ver_num,
            project_id=session_row.project_id,
            pre_conversation_id=session_row.pre_conversation_id,
            target_scope=eff_target,  # type: ignore[arg-type]
            studio_id=session_row.studio_id,
            status=session_row.status,  # type: ignore[arg-type]
            source_snapshot=snap,
            package_hash=package_hash,
            summary=review_pkg_contract.owner_summary,
            created_at=_ensure_utc(session_row.created_at).isoformat(),
        )
        return {
            "draft": draft_contract.model_dump(mode="json", by_alias=True),
            "draftId": session_row.id,
            "versionNumber": ver_num,
            "packageHash": package_hash,
            "targetScope": eff_target,
            "preConversationId": session_row.pre_conversation_id,
            "pendingClarificationId": pending_clarification_id,
            **(
                {"engineeringClarification": headroom_eval}
                if headroom_eval.get("violated")
                else {}
            ),
            "reviewPackage": review_pkg_dump,
            "conflicts": [
                DraftConflictContract.model_validate(c).model_dump(mode="json", by_alias=True)
                for c in conflicts_dump
            ],
            "staged2dSummary": ver_row.staged_2d_summary_json,
            "staged3dSummary": ver_row.staged_3d_summary_json,
            "staged2dDiff": ver_row.staged_2d_summary_json,
            "staged3dDiff": ver_row.staged_3d_summary_json,
        }

    def _authorize_draft_access(
        self,
        db: Session,
        draft: AssistantDraftSession,
        user_id: int,
        capability: str,
    ) -> None:
        if draft.project_id is not None:
            require_project_capability(
                db,
                draft.project_id,
                user_id,
                capability,  # type: ignore[arg-type]
                studio_id=draft.studio_id,
            )
        elif int(draft.owner_user_id) != int(user_id):
            raise HTTPException(status_code=404, detail="Draft not found")

    def _latest_version_and_pkg(
        self, db: Session, draft_id: str
    ) -> tuple[AssistantDraftVersion, AssistantReviewPackage, dict[str, Any]]:
        ver = (
            db.query(AssistantDraftVersion)
            .filter(AssistantDraftVersion.draft_id == draft_id)
            .order_by(AssistantDraftVersion.version_number.desc())
            .first()
        )
        if ver is None:
            raise HTTPException(status_code=404, detail="Draft version not found")
        pkg = (
            db.query(AssistantReviewPackage)
            .filter(AssistantReviewPackage.draft_version_id == ver.id)
            .order_by(AssistantReviewPackage.created_at.desc())
            .first()
        )
        blob = db.get(AssistantDraftBlob, ver.blob_sha256)
        payload = _decompress_payload(blob) if blob is not None else {}
        if pkg is None:
            raise HTTPException(status_code=404, detail="Draft review package not found")
        return ver, pkg, payload

    def list_drafts(
        self,
        db: Session,
        user_id: int,
        *,
        project_id: int | None = None,
        pre_conversation_id: str | None = None,
        status: str | None = "active",
    ) -> list[dict[str, Any]]:
        if not is_gateway_enabled():
            cancel_open_drafts_when_gateway_disabled(db)

        q = db.query(AssistantDraftSession)
        if project_id is not None:
            require_project_capability(db, project_id, user_id, "project:read")
            q = q.filter(AssistantDraftSession.project_id == int(project_id))
        else:
            q = q.filter(AssistantDraftSession.owner_user_id == int(user_id))
            if pre_conversation_id:
                q = q.filter(AssistantDraftSession.pre_conversation_id == pre_conversation_id)

        norm_status = (status or "").strip().upper()
        if norm_status == "ACTIVE":
            q = q.filter(AssistantDraftSession.status.in_(_OPEN_DRAFT_STATUSES))
        elif norm_status and norm_status != "ALL":
            q = q.filter(AssistantDraftSession.status == norm_status)

        sessions = q.order_by(AssistantDraftSession.updated_at.desc()).limit(50).all()
        out: list[dict[str, Any]] = []
        for s in sessions:
            ver = (
                db.query(AssistantDraftVersion)
                .filter(AssistantDraftVersion.draft_id == s.id)
                .order_by(AssistantDraftVersion.version_number.desc())
                .first()
            )
            if ver is None:
                continue
            pkg = (
                db.query(AssistantReviewPackage)
                .filter(AssistantReviewPackage.draft_version_id == ver.id)
                .first()
            )
            snap = SourceSnapshotContract.model_validate(s.source_snapshot_json or {"captured_at": _utcnow_iso()})
            summary = (pkg.payload_json or {}).get("ownerSummary", "") if pkg else ""
            out.append(
                DraftVersionContract(
                    draft_id=s.id,
                    version_number=int(ver.version_number),
                    project_id=s.project_id,
                    pre_conversation_id=s.pre_conversation_id,
                    target_scope=s.target_scope,  # type: ignore[arg-type]
                    studio_id=s.studio_id,
                    status=s.status,  # type: ignore[arg-type]
                    source_snapshot=snap,
                    package_hash=ver.package_hash,
                    summary=str(summary)[:4000],
                    created_at=_ensure_utc(s.created_at).isoformat(),
                ).model_dump(mode="json", by_alias=True)
            )
        return out

    def get_draft_detail(self, db: Session, user_id: int, draft_id: str) -> dict[str, Any]:
        if not is_gateway_enabled():
            cancel_open_drafts_when_gateway_disabled(db)
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        self._authorize_draft_access(db, draft, user_id, "project:read")
        ver, pkg, _ = self._latest_version_and_pkg(db, draft.id)
        snap = SourceSnapshotContract.model_validate(draft.source_snapshot_json or {"captured_at": _utcnow_iso()})
        summary = str((pkg.payload_json or {}).get("ownerSummary") or "")
        draft_contract = DraftVersionContract(
            draft_id=draft.id,
            version_number=int(ver.version_number),
            project_id=draft.project_id,
            pre_conversation_id=draft.pre_conversation_id,
            target_scope=draft.target_scope,  # type: ignore[arg-type]
            studio_id=draft.studio_id,
            status=draft.status,  # type: ignore[arg-type]
            source_snapshot=snap,
            package_hash=ver.package_hash,
            summary=summary[:4000],
            created_at=_ensure_utc(draft.created_at).isoformat(),
        )
        conflicts = [
            DraftConflictContract.model_validate(c).model_dump(mode="json", by_alias=True)
            for c in (ver.conflicts_json or [])
            if isinstance(c, dict)
        ]
        return {
            "draft": draft_contract.model_dump(mode="json", by_alias=True),
            "reviewPackage": dict(pkg.payload_json or {}),
            "conflicts": conflicts,
            "staged2dSummary": ver.staged_2d_summary_json,
            "staged3dSummary": ver.staged_3d_summary_json,
            "staged2dDiff": ver.staged_2d_summary_json,
            "staged3dDiff": ver.staged_3d_summary_json,
        }

    def resolve_conflict(
        self,
        db: Session,
        user_id: int,
        draft_id: str,
        conflict_id: str,
        resolution: str,
        *,
        expected_draft_version: int | None = None,
    ) -> dict[str, Any]:
        assert_gateway_enabled_or_503(db)
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        self._authorize_draft_access(db, draft, user_id, "draft:create_or_edit")
        if draft.status not in _OPEN_DRAFT_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={"code": "DRAFT_NOT_ACTIVE", "message": f"Draft is '{draft.status}' and cannot resolve conflicts."},
            )
        if resolution not in ("keep_mine", "use_ai", "keep_both", "manual_merge"):
            raise HTTPException(status_code=422, detail="Invalid conflict resolution option")

        ver, pkg, staged_payload = self._latest_version_and_pkg(db, draft.id)
        if expected_draft_version is not None and int(ver.version_number) != int(expected_draft_version):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "STALE_DRAFT_VERSION",
                    "message": f"Expected draft version {expected_draft_version}, current is {ver.version_number}.",
                },
            )

        updated_conflicts: list[dict[str, Any]] = []
        found = False
        for c in list(ver.conflicts_json or []):
            if isinstance(c, dict) and c.get("conflict_id") == conflict_id:
                found = True
                c = {**c, "resolved": True, "chosen_resolution": resolution}
            updated_conflicts.append(c)
        if not found:
            raise HTTPException(status_code=404, detail="Conflict not found")

        payload_copy = dict(staged_payload or {})
        conflict_resolutions = payload_copy.get("conflict_resolutions") or {}
        if isinstance(conflict_resolutions, dict) and conflict_resolutions:
            if "base_cad2d_ops" not in payload_copy:
                payload_copy["base_cad2d_ops"] = list(
                    payload_copy.get("auto_merged_ops") or payload_copy.get("cad2d_ops") or []
                )
            chosen_map = dict(payload_copy.get("chosen_resolutions") or {})
            chosen_map[conflict_id] = resolution
            payload_copy["chosen_resolutions"] = chosen_map

            rebuilt_ops: list[dict[str, Any]] = list(payload_copy.get("base_cad2d_ops") or [])
            for c in updated_conflicts:
                if not isinstance(c, dict) or not c.get("resolved"):
                    continue
                cid = str(c.get("conflict_id") or "")
                res_choice = str(c.get("chosen_resolution") or chosen_map.get(cid) or "keep_mine")
                res_ops = (conflict_resolutions.get(cid) or {}).get(res_choice) or []
                rebuilt_ops.extend(list(res_ops))
            payload_copy["cad2d_ops"] = rebuilt_ops

            # Apply rebuilt ops onto base/current CadDocumentV1 and trigger 5-node in-draft DAG
            try:
                from app.services.cad_kernel.models import CadDocumentV1
                from app.services.cad_kernel.service import _load_current_cad_state
                from app.services.cad_kernel.transactions import CadCommandDispatcher
                from app.services.governance.dependency_graph import (
                    StaleDraftVersionError,
                    propagate_draft_mutation,
                )

                eff_studio = str(payload_copy.get("studio_id") or draft.studio_id or "architecture")
                base_doc_dict = payload_copy.get("base_current_doc")
                if isinstance(base_doc_dict, dict):
                    cand_doc = CadDocumentV1.model_validate(base_doc_dict)
                elif draft.project_id is not None:
                    cand_doc = _load_current_cad_state(db, int(draft.project_id), studio_id=eff_studio)["document"]
                else:
                    cand_doc = CadDocumentV1()

                if rebuilt_ops:
                    cand_doc = CadCommandDispatcher().dispatch(
                        cand_doc,
                        rebuilt_ops,
                        recompute_associativity=True,
                        refresh_topology=True,
                    ).document

                payload_copy["candidate_cad_doc"] = cand_doc.model_dump(mode="json")

                dag_res = propagate_draft_mutation(
                    draft_id=draft.id,
                    expected_draft_version=int(expected_draft_version or ver.version_number),
                    actual_draft_version=int(ver.version_number),
                    state={"cad_doc": cand_doc, "db": db, "user_id": user_id},
                )
                payload_copy["recalculation_summary"] = dag_res["recalculation_summary"]
                summary_2d = dict(ver.staged_2d_summary_json or {})
                summary_2d["ops"] = rebuilt_ops
                summary_2d["recalculation_summary"] = dag_res["recalculation_summary"]
                ver.staged_2d_summary_json = summary_2d

                pkg_payload = dict(pkg.payload_json or {})
                pkg_payload["checks"] = [
                    CheckRecordContract.model_validate(chk).model_dump(mode="json", by_alias=True)
                    for chk in dag_res.get("check_records", [])
                ]
                if draft.project_id is not None and not payload_copy.get("clarification_answered"):
                    from app.services.governance.revalidation_orchestrator import evaluate_clear_headroom_constraint

                    recalc_sum = dag_res.get("recalculation_summary") if isinstance(dag_res.get("recalculation_summary"), dict) else {}
                    wall_m = recalc_sum.get("wall_metrics") if isinstance(recalc_sum.get("wall_metrics"), dict) else {}
                    mep_c = recalc_sum.get("mepf_clearance") if isinstance(recalc_sum.get("mepf_clearance"), dict) else {}
                    hr_eval = evaluate_clear_headroom_constraint(
                        db,
                        int(draft.project_id),
                        storey_height_m=wall_m.get("min_wall_height_m"),
                        plenum_m=mep_c.get("plenum_allowance_m"),
                        studio_parameters=payload_copy.get("studio_parameters") if isinstance(payload_copy.get("studio_parameters"), dict) else None,
                    )
                    if hr_eval.get("violated"):
                        clar_id = str(hr_eval["clarification_id"])
                        pkg_payload["pendingClarificationId"] = clar_id
                        pkg_payload["pending_clarification_id"] = clar_id
                        payload_copy["engineering_clarification"] = hr_eval
                        from app.services.studios.federated_bim_service import _emit_project_event

                        _emit_project_event(
                            db,
                            project_id=int(draft.project_id),
                            event_type="engineering_clarification",
                            actor_id=user_id,
                            studio_id=eff_studio,  # type: ignore[arg-type]
                            payload={
                                "kind": "engineering_clarification",
                                "clarificationId": clar_id,
                                "pending_clarification_id": clar_id,
                                "draftId": draft.id,
                                "projectId": int(draft.project_id),
                                "studioId": eff_studio,
                                "clear_headroom_m": hr_eval.get("clear_headroom_m"),
                                "required_clear_height_m": hr_eval.get("required_clear_height_m"),
                                "title": hr_eval.get("title"),
                                "contextSummary": hr_eval.get("context_summary"),
                                "questions": hr_eval.get("questions"),
                                "paused": True,
                            },
                        )
                pkg.payload_json = pkg_payload
            except StaleDraftVersionError as exc:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "STALE_DRAFT_VERSION", "message": str(exc)},
                )

            new_sha, compressed_b, comp_len = _compress_payload(payload_copy)
            if db.get(AssistantDraftBlob, new_sha) is None:
                db.add(
                    AssistantDraftBlob(
                        sha256=new_sha,
                        payload_bytes=compressed_b,
                        byte_length=comp_len,
                        compression="zlib",
                        created_at=_utcnow(),
                    )
                )
                db.flush()
            ver.blob_sha256 = new_sha

        ver.conflicts_json = updated_conflicts
        pkg_payload = dict(pkg.payload_json or {})
        pkg_payload["conflicts"] = [
            DraftConflictContract.model_validate(c).model_dump(mode="json", by_alias=True)
            for c in updated_conflicts
            if isinstance(c, dict)
        ]
        pkg.payload_json = pkg_payload
        if all(bool(c.get("resolved")) for c in updated_conflicts if isinstance(c, dict)):
            draft.status = "ACTIVE"
        draft.updated_at = _utcnow()
        db.commit()
        return self.get_draft_detail(db, user_id, draft.id)

    def answer_clarification(
        self,
        db: Session,
        user_id: int,
        draft_id: str,
        *,
        clarification_id: str,
        answers: dict[str, Any],
    ) -> dict[str, Any]:
        """Record user answer for a pending draft clarification without mutating confirmed memory."""
        assert_gateway_enabled_or_503(db)
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        self._authorize_draft_access(db, draft, user_id, "draft:create_or_edit")
        ver, pkg, staged_payload = self._latest_version_and_pkg(db, draft.id)
        pkg_payload = dict(pkg.payload_json or {})
        pending_id = pkg_payload.get("pendingClarificationId") or pkg_payload.get("pending_clarification_id")
        if pending_id and str(pending_id) != str(clarification_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_ID_MISMATCH",
                    "message": f"Expected clarification_id '{pending_id}', got '{clarification_id}'.",
                },
            )
        pkg_payload["pendingClarificationId"] = None
        pkg_payload["pending_clarification_id"] = None
        pkg.payload_json = pkg_payload

        payload_copy = dict(staged_payload or {})
        payload_copy["clarification_answered"] = True
        payload_copy["clarification_answers"] = dict(answers or {})
        new_sha, compressed_b, comp_len = _compress_payload(payload_copy)
        if db.get(AssistantDraftBlob, new_sha) is None:
            db.add(
                AssistantDraftBlob(
                    sha256=new_sha,
                    payload_bytes=compressed_b,
                    byte_length=comp_len,
                    compression="zlib",
                    created_at=_utcnow(),
                )
            )
            db.flush()
        ver.blob_sha256 = new_sha

        if draft.project_id is not None and draft.studio_id:
            wm = (
                db.query(StudioWorkingModel)
                .filter(
                    StudioWorkingModel.project_id == int(draft.project_id),
                    StudioWorkingModel.studio_id == draft.studio_id,
                )
                .first()
            )
            if wm is not None and isinstance(wm.analysis_snapshot_json, dict):
                snap_copy = dict(wm.analysis_snapshot_json)
                if snap_copy.get("pending_clarification_id") == clarification_id:
                    snap_copy["pending_clarification_id"] = None
                    snap_copy["clarification_answers"] = dict(answers or {})
                    wm.analysis_snapshot_json = snap_copy

        draft.updated_at = _utcnow()
        db.commit()
        return self.get_draft_detail(db, user_id, draft.id)

    def refresh_stale_draft(self, db: Session, user_id: int, draft_id: str) -> dict[str, Any]:
        assert_gateway_enabled_or_503(db)
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        self._authorize_draft_access(db, draft, user_id, "draft:create_or_edit")
        if draft.status not in _OPEN_DRAFT_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={"code": "DRAFT_NOT_ACTIVE", "message": f"Draft is '{draft.status}' and cannot be refreshed."},
            )
        ver, pkg, staged_payload = self._latest_version_and_pkg(db, draft.id)
        cur_snap = capture_source_snapshot(db, draft.project_id)
        cur_snap_dump = cur_snap.model_dump(mode="json")

        # Only report active lease conflicts after rebasing snapshot to current state
        draft.source_snapshot_json = cur_snap_dump
        conflicts = _detect_conflicts(
            db,
            draft=draft,
            staged_payload=staged_payload,
            user_id=user_id,
            current_snapshot=cur_snap,
        )
        conflicts_dump = [c.model_dump(mode="json") for c in conflicts]
        snap_hash = canonical_hash(_snapshot_without_timestamp(cur_snap_dump))
        new_ver_num = int(draft.current_version or 1) + 1
        new_pkg_hash = canonical_hash(
            {
                "draft_id": draft.id,
                "version_number": new_ver_num,
                "blob_sha256": ver.blob_sha256,
                "snapshot_hash": snap_hash,
                "target_scope": draft.target_scope,
                "readiness_state": pkg.readiness_state,
            }
        )
        now = _utcnow()
        new_pkg_id = f"rpkg-{uuid4().hex[:16]}"
        old_pkg_payload = dict(pkg.payload_json or {})
        old_pkg_payload.update(
            {
                "packageId": new_pkg_id,
                "versionNumber": new_ver_num,
                "packageHash": new_pkg_hash,
                "conflicts": [
                    DraftConflictContract.model_validate(c).model_dump(mode="json", by_alias=True)
                    for c in conflicts_dump
                ],
            }
        )
        new_ver = AssistantDraftVersion(
            id=f"dver-{uuid4().hex[:16]}",
            draft_id=draft.id,
            version_number=new_ver_num,
            blob_sha256=ver.blob_sha256,
            staged_2d_summary_json=ver.staged_2d_summary_json,
            staged_3d_summary_json=ver.staged_3d_summary_json,
            conflicts_json=conflicts_dump,
            snapshot_hash=snap_hash,
            package_hash=new_pkg_hash,
            created_at=now,
        )
        db.add(new_ver)
        db.flush()
        db.add(
            AssistantReviewPackage(
                id=new_pkg_id,
                draft_id=draft.id,
                draft_version_id=new_ver.id,
                package_hash=new_pkg_hash,
                readiness_state=pkg.readiness_state,
                payload_json=old_pkg_payload,
                created_at=now,
            )
        )
        draft.current_version = new_ver_num
        draft.status = "CONFLICT" if conflicts else "ACTIVE"
        draft.updated_at = now
        db.commit()
        return self.get_draft_detail(db, user_id, draft.id)

    def dismiss_draft(self, db: Session, user_id: int, draft_id: str) -> dict[str, Any]:
        """Dismiss an open draft without mutating ProjectHead, manual buffers, or ProjectMemory."""
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        self._authorize_draft_access(db, draft, user_id, "draft:create_or_edit")
        if draft.status != "ACCEPTED":
            draft.status = "DISMISSED"
            draft.updated_at = _utcnow()
            db.commit()
            db.refresh(draft)
        return self.get_draft_detail(db, user_id, draft.id)

    def _prepare_phase_a_artifacts(
        self,
        db: Session,
        *,
        draft: AssistantDraftSession,
        staged_payload: dict[str, Any],
        attempt_uuid: str,
    ) -> list[dict[str, Any]]:
        """Phase A: Build/validate binary artifacts & stage bytes to disk before locking."""
        staged_items: list[dict[str, Any]] = []
        scope_id = draft.project_id if draft.project_id is not None else (draft.pre_conversation_id or "pre")
        try:
            # 1. Explicit pre-built binary artifacts in staged_payload (if any)
            explicit_artifacts = staged_payload.get("staged_artifacts")
            if isinstance(explicit_artifacts, dict):
                for kind, raw_b in explicit_artifacts.items():
                    if isinstance(raw_b, (bytes, bytearray)) and len(raw_b) > 0:
                        sp, sha, sz = stage_artifact_bytes(scope_id, draft.id, attempt_uuid, str(kind), bytes(raw_b))
                        staged_items.append({"kind": str(kind), "staged_path": sp, "sha256": sha, "size_bytes": sz})

            # 2. Candidate 3D document -> 6-Gate BIM QA + GLB staging
            cand_doc = staged_payload.get("candidate_doc")
            if isinstance(cand_doc, dict) and (
                cand_doc.get("components") or cand_doc.get("occurrence_patterns") or cand_doc.get("zone_blobs")
            ):
                if cand_doc.get("zone_blobs") and draft.project_id is not None:
                    base_rev_id = (draft.source_snapshot_json or {}).get("federated_revision_id")
                    if base_rev_id is not None:
                        from app.services.design.editable_model import rehydrate_zone_blobs

                        cand_doc = rehydrate_zone_blobs(db, int(draft.project_id), int(base_rev_id), cand_doc)
                bim_qa_mode = str(staged_payload.get("bim_qa_mode") or "enforce")
                if bim_qa_mode == "enforce":
                    qa = evaluate_pre_save_bim_qa(cand_doc, strict_catalog_identity=True)
                    if not qa.get("passed", False):
                        raise HTTPException(
                            status_code=422,
                            detail={
                                "code": "BIM_QA_FAILED",
                                "message": str(qa.get("summary") or "6-Gate Pre-Save BIM QA failed on staged draft."),
                                "qa_report": qa,
                            },
                        )
                if not any(it["kind"] == "glb" for it in staged_items):
                    try:
                        from app.services.design.editable_model import native_geometry_spec
                        from app.services.exports.gltf_export import generate_glb

                        glb_bytes = generate_glb(native_geometry_spec(cand_doc), quality="final")
                        if glb_bytes:
                            sp, sha, sz = stage_artifact_bytes(scope_id, draft.id, attempt_uuid, "glb", glb_bytes)
                            staged_items.append({"kind": "glb", "staged_path": sp, "sha256": sha, "size_bytes": sz})
                    except Exception as exc:
                        logger.debug("Skipping Phase-A GLB generation for staged candidate_doc: %r", exc)

            # 3. 2D CAD sheet export staging when publish_to_cde=True
            if staged_payload.get("tool_name") == "cad2d_export_and_publish" and staged_payload.get("publish_to_cde"):
                fmt = str(staged_payload.get("export_format") or "pdf").lower()
                export_b = staged_payload.get("export_bytes")
                if isinstance(export_b, (bytes, bytearray)) and len(export_b) > 0:
                    sp, sha, sz = stage_artifact_bytes(scope_id, draft.id, attempt_uuid, fmt, bytes(export_b))
                    staged_items.append({"kind": fmt, "staged_path": sp, "sha256": sha, "size_bytes": sz})

            # 4. Deterministic DXF + PDF artifact staging for CAD2D / Golden Thread drafts
            tool_nm = str(staged_payload.get("tool_name") or "")
            if tool_nm in (
                "cad2d_apply_commands",
                "cad2d_dxf_three_way_merge",
                "cad2d_calibrate_and_trace_underlay",
                "cad2d_manage_sheet_set",
            ) or bool(staged_payload.get("stage_cad2d_artifacts")):
                try:
                    from app.services.cad_kernel.dxf_codec import export_to_dxf
                    from app.services.cad_kernel.models import CadDocumentV1, CadSheetSpec
                    from app.services.cad_kernel.service import _load_current_cad_state
                    from app.services.cad_kernel.transactions import CadCommandDispatcher
                    from app.services.design.arch_sheet_publisher import render_sheet_pdf_bytes

                    eff_studio = str(staged_payload.get("studio_id") or draft.studio_id or "architecture")
                    cand_raw = staged_payload.get("candidate_cad_doc") or staged_payload.get("merged_doc")
                    if isinstance(cand_raw, dict):
                        cand_doc = CadDocumentV1.model_validate(cand_raw)
                    else:
                        if draft.project_id is not None:
                            cand_doc = _load_current_cad_state(db, int(draft.project_id), studio_id=eff_studio)["document"]
                        else:
                            cand_doc = CadDocumentV1()
                        cad_ops = list(staged_payload.get("cad2d_ops") or [])
                        if cad_ops:
                            cand_doc = CadCommandDispatcher().dispatch(
                                cand_doc,
                                cad_ops,
                                recompute_associativity=True,
                                refresh_topology=True,
                            ).document

                    if not any(it["kind"] == "dxf" for it in staged_items):
                        dxf_text = export_to_dxf(cand_doc)
                        dxf_bytes = dxf_text.encode("utf-8") if isinstance(dxf_text, str) else bytes(dxf_text)
                        if dxf_bytes:
                            sp, sha, sz = stage_artifact_bytes(scope_id, draft.id, attempt_uuid, "dxf", dxf_bytes)
                            staged_items.append({"kind": "dxf", "staged_path": sp, "sha256": sha, "size_bytes": sz})

                    if not any(it["kind"] == "pdf" for it in staged_items):
                        target_sheet = (
                            cand_doc.sheets[0]
                            if cand_doc.sheets
                            else CadSheetSpec(
                                sheet_id="A-101",
                                title="Architectural CAD Plan",
                                paper_size="A3",
                                scale_label="1:100",
                            )
                        )
                        pdf_bytes = render_sheet_pdf_bytes(
                            cand_doc,
                            target_sheet,
                            cand_doc.plot_style_table or "monochrome.ctb",
                        )
                        if pdf_bytes:
                            sp, sha, sz = stage_artifact_bytes(scope_id, draft.id, attempt_uuid, "pdf", pdf_bytes)
                            staged_items.append({"kind": "pdf", "staged_path": sp, "sha256": sha, "size_bytes": sz})
                except Exception as exc:
                    logger.debug("Skipping Phase-A CAD2D DXF/PDF generation: %r", exc)

            _fault_hook("after_staging")
            return staged_items
        except BaseException:
            cleanup_attempt_staging([it["staged_path"] for it in staged_items])
            raise

    def _migrate_pre_project_in_tx(
        self,
        db: Session,
        *,
        user_id: int,
        pre_conv: PreProjectConversation,
        project: Project,
        package_hash: str,
        creation_client_request_id: str,
    ) -> tuple[str, list[str]]:
        """Atomically migrate pre-project messages to Stage-1 conversation tables inside Phase B."""
        msgs = (
            db.query(PreProjectMessage)
            .filter(PreProjectMessage.pre_conversation_id == pre_conv.id)
            .order_by(PreProjectMessage.sequence.asc())
            .all()
        )
        attachment_ids = _extract_attachment_ids_from_pre_messages(msgs)

        conv_id = f"conv-{uuid4().hex[:16]}"
        proj_convs_tbl = Base.metadata.tables["project_conversations"]
        conv_msgs_tbl = Base.metadata.tables["conversation_messages"]
        now_dt = _utcnow()

        db.execute(
            proj_convs_tbl.insert().values(
                id=conv_id,
                project_id=project.id,
                title=pre_conv.title[:160],
                next_sequence=len(msgs) + 1,
                created_by=user_id,
                created_at=now_dt,
            )
        )

        for idx, pm in enumerate(msgs, start=1):
            norm_role = _normalize_role(pm.role)
            cjson = pm.content_json if isinstance(pm.content_json, dict) else {}
            parts = cjson.get("parts")
            if not isinstance(parts, list) or not parts:
                txt = str(cjson.get("text") or cjson.get("message") or cjson.get("reply") or "")
                parts = [{"kind": "TEXT", "text": txt}] if txt else [{"kind": "TEXT", "text": "(empty)"}]
            ctx = cjson.get("context") if isinstance(cjson.get("context"), dict) else {}
            if pm.clarification_state_json is not None:
                ctx = {**ctx, "clarification_state": pm.clarification_state_json}

            base_req_id = (pm.client_request_id or f"mig-{pm.id}").strip()
            if norm_role == "USER":
                msg_req_id = base_req_id
            else:
                msg_req_id = f"{base_req_id}:{norm_role.lower()}:{idx}"

            db.execute(
                conv_msgs_tbl.insert().values(
                    id=f"cmsg-{uuid4().hex[:16]}",
                    project_id=project.id,
                    conversation_id=conv_id,
                    sequence=idx,
                    role=norm_role,
                    parts=parts,
                    context=ctx,
                    client_request_id=msg_req_id[:128],
                    created_at=_ensure_utc(pm.created_at),
                )
            )

        pre_conv.status = "migrated"
        pre_conv.migrated_project_id = project.id
        pre_conv.migrated_conversation_id = conv_id
        pre_conv.updated_at = _utcnow()

        return conv_id, attachment_ids

    def _execute_staged_domain_write(
        self,
        db: Session,
        *,
        draft: AssistantDraftSession,
        staged_payload: dict[str, Any],
        user_id: int,
        eff_target: str,
        client_request_id: str,
        if_match: str | None = None,
        creation_client_request_id: str | None = None,
        package_hash: str,
    ) -> tuple[int, int | None, int | None, dict[str, Any], list[str]]:
        """Execute staged domain write inside Phase B lock with commit=False, emit_event=False.

        Returns: (project_id, scenario_id, model_revision_id, execution_result, attachment_ids_to_repin)
        """
        tool_name = str(staged_payload.get("tool_name") or "")
        args = dict(staged_payload.get("arguments") or {})
        attachment_ids = [str(a) for a in (staged_payload.get("attachment_ids") or []) if a]

        # A) New Project Creation + Atomic Thread Migration
        if eff_target == "new_project" or draft.project_id is None:
            eff_creation_req_id = creation_client_request_id or client_request_id
            proj_spec = dict(staged_payload.get("project_spec") or {})
            proj_name = str(proj_spec.get("name") or args.get("name") or "New StruvoCivil Project").strip()[:255]
            ptype = str(proj_spec.get("project_type") or args.get("project_type") or "unclassified")
            units = str(proj_spec.get("units") or args.get("units") or "metric")
            proj = Project(
                user_id=user_id,
                name=proj_name,
                project_type=ptype,
                status="draft",
                units=units,
                location_name=proj_spec.get("location_name") or args.get("location_name"),
                center_lat=proj_spec.get("center_lat") if proj_spec.get("center_lat") is not None else args.get("center_lat"),
                center_lng=proj_spec.get("center_lng") if proj_spec.get("center_lng") is not None else args.get("center_lng"),
                boundary_geojson=proj_spec.get("boundary_geojson") or args.get("boundary_geojson"),
                alignment_geojson=proj_spec.get("alignment_geojson") or args.get("alignment_geojson"),
                engineering_crs_epsg=proj_spec.get("engineering_crs_epsg") or args.get("engineering_crs_epsg"),
            )
            db.add(proj)
            db.flush()
            db.add(
                ProjectMember(
                    project_id=proj.id,
                    user_id=user_id,
                    role="owner",
                    allowed_studios_json=list(ALL_STUDIOS),
                )
            )
            scen = DesignScenario(
                project_id=proj.id,
                name=f"{proj.name} Primary",
                input_parameters_json={"source": "assistant_draft_create_project"},
                design_output_json={},
                assumptions_json=[],
                status="ready",
            )
            db.add(scen)
            db.flush()
            head = ProjectHead(
                project_id=proj.id,
                canonical_scenario_id=scen.id,
                head_revision_id=None,
                head_etag='"rev-0-empty"',
                collaborative_mode=False,
                event_sequence=0,
            )
            db.add(head)
            db.flush()

            conv_id: str | None = None
            if draft.pre_conversation_id:
                pre_conv = db.get(PreProjectConversation, draft.pre_conversation_id, populate_existing=True)
                if pre_conv is not None:
                    conv_id, pre_atts = self._migrate_pre_project_in_tx(
                        db,
                        user_id=user_id,
                        pre_conv=pre_conv,
                        project=proj,
                        package_hash=package_hash,
                        creation_client_request_id=eff_creation_req_id,
                    )
                    for a in pre_atts:
                        if a not in attachment_ids:
                            attachment_ids.append(a)

            draft.project_id = proj.id
            lock_project(db, proj.id)

            rev_id: int | None = None
            cand_doc = staged_payload.get("candidate_doc")
            if isinstance(cand_doc, dict) and (cand_doc.get("components") or cand_doc.get("occurrence_patterns")):
                commit_res = ProjectCommandService().commit_external_revision(
                    db,
                    project_id=proj.id,
                    scenario_id=scen.id,
                    actor_id=user_id,
                    document=cand_doc,
                    source=tool_name or "assistant_draft",
                    action=tool_name or "assistant_draft",
                    studio_id=draft.studio_id,
                    command_id=f"drft-{client_request_id}",
                    allow_in_collaborative_mode=True,
                    validate_doc=False,
                    bim_qa_mode=str(staged_payload.get("bim_qa_mode") or "warn"),
                    compute_quantity_estimate=True,
                    commit=False,
                    emit_event=False,
                )
                rev_id = commit_res.revision.id
                if db.query(ModelPlacement).filter_by(model_revision_id=rev_id).first() is None:
                    origin = cand_doc.get("origin") if isinstance(cand_doc.get("origin"), dict) else {}
                    lon = origin.get("lng") if origin.get("lng") is not None else (proj.center_lng if proj.center_lng is not None else 0.0)
                    lat = origin.get("lat") if origin.get("lat") is not None else (proj.center_lat if proj.center_lat is not None else 0.0)
                    elev = origin.get("elevation_m") if origin.get("elevation_m") is not None else (proj.offset_h_m if proj.offset_h_m is not None else 0.0)
                    db.add(
                        ModelPlacement(
                            project_id=proj.id,
                            model_revision_id=rev_id,
                            anchor_longitude=float(lon or 0.0),
                            anchor_latitude=float(lat or 0.0),
                            anchor_elevation=float(elev or 0.0),
                            anchor_heading_deg=float(origin.get("heading_deg") or 0.0),
                            placement_state="LOCKED" if (origin.get("lng") is not None and origin.get("lat") is not None) else "UNPLACED",
                            elevation_resolution="SITE_ORIGIN" if origin.get("elevation_m") is not None else "UNKNOWN",
                        )
                    )
                    db.flush()

            exec_result = {
                "kind": "project_created",
                "project_id": proj.id,
                "projectId": proj.id,
                "name": proj.name,
                "project_type": proj.project_type,
                "scenarioId": scen.id,
                "revisionId": rev_id,
                "modelRevisionId": rev_id,
                "migratedConversationId": conv_id,
                "preConversationId": draft.pre_conversation_id,
                "saved": True,
            }
            db.add(
                ProjectCreationReceipt(
                    id=f"pcr-{uuid4().hex[:16]}",
                    owner_user_id=user_id,
                    creation_client_request_id=eff_creation_req_id,
                    pre_conversation_id=draft.pre_conversation_id,
                    project_id=proj.id,
                    project_conversation_id=conv_id,
                    package_hash=package_hash,
                    response_json=exec_result,
                    created_at=_utcnow(),
                )
            )
            return proj.id, scen.id, rev_id, exec_result, attachment_ids

        proj_id = int(draft.project_id)
        project = db.get(Project, proj_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        # B) 2D CAD tools
        if tool_name in (
            "cad2d_apply_commands",
            "cad2d_dxf_three_way_merge",
            "cad2d_calibrate_and_trace_underlay",
            "cad2d_manage_sheet_set",
            "cad2d_export_and_publish",
            "cad2d_slice_section",
        ):
            from app.services.cad_kernel.service import Cad2DService, _commit_cad_delta, _load_current_cad_state

            cad_svc = Cad2DService()
            eff_studio = str(staged_payload.get("studio_id") or draft.studio_id or "architecture")
            state = _load_current_cad_state(db, proj_id, studio_id=eff_studio)
            eff_if_match = if_match if if_match is not None else state["cad_etag"]

            if tool_name in ("cad2d_apply_commands", "cad2d_dxf_three_way_merge"):
                ops = list(staged_payload.get("cad2d_ops") or [])
                default_topo = True if tool_name == "cad2d_dxf_three_way_merge" else bool(staged_payload.get("refresh_topology", False))
                res = cad_svc.apply_commands(
                    db,
                    proj_id,
                    user_id,
                    commands=ops,
                    if_match=eff_if_match,
                    command_id=f"drft-{client_request_id}",
                    recompute_associativity=bool(args.get("recompute_associativity", True)),
                    refresh_topology=bool(args.get("refresh_topology", default_topo)),
                    studio_id=eff_studio,
                    commit=False,
                    emit_event=False,
                )
                return proj_id, state["scenario_id"], state["revision_id"], {
                    "kind": "cad2d_dxf_merged" if tool_name == "cad2d_dxf_three_way_merge" else "cad2d_commands_applied",
                    "projectId": proj_id,
                    "studio_id": eff_studio,
                    "saved": True,
                    **res,
                }, attachment_ids

            if tool_name == "cad2d_calibrate_and_trace_underlay":
                cur_etag = eff_if_match
                cal = staged_payload.get("cad2d_calibration")
                if isinstance(cal, dict) and cal.get("pts_src") and cal.get("pts_dst"):
                    cal_res = cad_svc.calibrate_underlay(
                        db,
                        proj_id,
                        user_id,
                        underlay_id=cal.get("underlay_id"),
                        pts_src=[tuple(p) for p in cal["pts_src"]],
                        pts_dst=[tuple(p) for p in cal["pts_dst"]],
                        if_match=cur_etag,
                        studio_id=eff_studio,
                        commit=False,
                        emit_event=False,
                    )
                    cur_etag = cal_res["cad_etag"]
                ops = list(staged_payload.get("cad2d_ops") or [])
                cmd_res = None
                if ops:
                    cmd_res = cad_svc.apply_commands(
                        db,
                        proj_id,
                        user_id,
                        commands=ops,
                        if_match=cur_etag,
                        command_id=f"drft-{client_request_id}",
                        studio_id=eff_studio,
                        commit=False,
                        emit_event=False,
                    )
                return proj_id, state["scenario_id"], state["revision_id"], {
                    "kind": "cad2d_underlay_calibrated",
                    "projectId": proj_id,
                    "saved": True,
                    "cad_etag": (cmd_res or {}).get("cad_etag", cur_etag),
                    "journal_seq": (cmd_res or {}).get("journal_seq", state["journal_seq"]),
                }, attachment_ids

            if tool_name == "cad2d_manage_sheet_set":
                sh_action = staged_payload.get("cad2d_sheet_action") or {}
                act = str(sh_action.get("action") or args.get("action") or "create")
                if act in ("add_detail_callout", "add_section_marker"):
                    ops = list(staged_payload.get("cad2d_ops") or [])
                    res = cad_svc.apply_commands(
                        db,
                        proj_id,
                        user_id,
                        commands=ops,
                        if_match=eff_if_match,
                        command_id=f"drft-{client_request_id}",
                        studio_id=eff_studio,
                        commit=False,
                        emit_event=False,
                    )
                elif act == "delete":
                    res = cad_svc.delete_sheet(
                        db,
                        proj_id,
                        user_id,
                        sheet_id=str(sh_action.get("sheet_id")),
                        if_match=eff_if_match,
                        studio_id=eff_studio,
                        commit=False,
                        emit_event=False,
                    )
                else:
                    sh_payload = dict(staged_payload.get("cad2d_sheet") or {})
                    sid_sh = str(sh_payload.pop("sheet_id", sh_action.get("sheet_id") or "sheet-1"))
                    sh_payload["activate"] = True
                    res = cad_svc.upsert_sheet(
                        db,
                        proj_id,
                        user_id,
                        sheet_id=sid_sh,
                        payload=sh_payload,
                        if_match=eff_if_match,
                        studio_id=eff_studio,
                        commit=False,
                        emit_event=False,
                    )
                return proj_id, state["scenario_id"], state["revision_id"], {
                    "kind": "cad2d_sheet_set",
                    "projectId": proj_id,
                    "action": act,
                    "saved": True,
                    **res,
                }, attachment_ids

            if tool_name == "cad2d_export_and_publish":
                art = cad_svc.export_sheet(
                    db,
                    proj_id,
                    user_id,
                    ext=str(staged_payload.get("export_format") or args.get("format") or "pdf"),
                    sheet_id=args.get("sheet_id"),
                    ctb=args.get("ctb_name"),
                    publish=bool(staged_payload.get("publish_to_cde", True)),
                    studio_id=eff_studio,
                    commit=False,
                )
                return proj_id, state["scenario_id"], state["revision_id"], {
                    "kind": "cad2d_export_result",
                    "projectId": proj_id,
                    "available": True,
                    "status_code": 200,
                    "format": args.get("format") or "pdf",
                    "filename": art.filename,
                    "file_sha256": art.file_sha256,
                    "published": True,
                    "saved": True,
                }, attachment_ids

            if tool_name == "cad2d_slice_section":
                from app.services.cad_kernel.models import CadDocumentV1, SectionSliceResult
                from app.services.cad_kernel.section_cut_projector import sync_section_slice_to_document

                cur_doc: CadDocumentV1 = state["document"]
                raw_slice = staged_payload.get("section_slice")
                raw_cad_doc = staged_payload.get("candidate_cad_doc")
                if isinstance(raw_slice, dict):
                    slice_obj = SectionSliceResult.model_validate(raw_slice)
                    next_doc = sync_section_slice_to_document(
                        cur_doc,
                        slice_obj,
                        plan_sheet_id=cur_doc.active_sheet_id,
                    )
                    slice_dump = slice_obj.model_dump(mode="json")
                elif isinstance(raw_cad_doc, dict):
                    next_doc = CadDocumentV1.model_validate(raw_cad_doc)
                    slice_dump = {"section_id": str(args.get("section_id") or "sec-1"), "section_label": str(args.get("section_label") or "A-A"), "sheet_id": str(args.get("sheet_id") or "")}
                else:
                    raise HTTPException(
                        status_code=422,
                        detail={"code": "UNSUPPORTED_DRAFT_PAYLOAD", "message": "Staged cad2d_slice_section draft has no section payload."},
                    )
                next_seq, new_etag, next_sha = _commit_cad_delta(
                    db,
                    project=project,
                    actor_id=user_id,
                    command_id=f"drft-{client_request_id}",
                    base_doc=cur_doc,
                    base_sha=state["blob_sha256"],
                    next_doc=next_doc,
                    cur_seq=state["journal_seq"],
                    ops_payload={
                        "action": "section_slice",
                        "section_id": slice_dump.get("section_id"),
                        "section_label": slice_dump.get("section_label"),
                        "sheet_id": slice_dump.get("sheet_id"),
                    },
                    inverse_payload={
                        "kind": "snapshot_restore",
                        "before_blob_sha256": state["blob_sha256"],
                    },
                    event_summary={
                        "action": "section_slice",
                        "section_id": slice_dump.get("section_id"),
                        "section_label": slice_dump.get("section_label"),
                    },
                    studio_id=eff_studio,
                    commit=False,
                    emit_event=False,
                )
                return proj_id, state["scenario_id"], state["revision_id"], {
                    "kind": "cad2d_section_sliced",
                    "projectId": proj_id,
                    "studio_id": eff_studio,
                    "committed": True,
                    "saved": True,
                    "journal_seq": next_seq,
                    "cad_etag": new_etag,
                    "blob_sha256": next_sha,
                    "slice": slice_dump,
                    "document": next_doc.model_dump(mode="json"),
                }, attachment_ids

        # C) Working branch studio save (FederatedBimService)
        if eff_target == "working_branch":
            eff_branch_studio = draft.studio_id or staged_payload.get("studio_id") or "structural"
            src_snap = dict(draft.source_snapshot_json or {})
            pin_meta = {
                "review_branch_parent_revision_id": src_snap.get("review_branch_parent_revision_id")
                if src_snap.get("review_branch_parent_revision_id") is not None
                else src_snap.get("federated_revision_id"),
                "input_fingerprint": src_snap.get("input_fingerprint"),
            }
            if tool_name in (
                "design_architecture_studio",
                "design_structural_studio",
                "design_mepf_studio",
                "design_civil_infra_studio",
            ):
                from app.api.routes.studios import execute_studio_run_and_persist

                payload = execute_studio_run_and_persist(
                    db=db,
                    project=project,
                    user_id=user_id,
                    studio_id=eff_branch_studio,  # type: ignore[arg-type]
                    jurisdiction=args.get("jurisdiction") or "IN",
                    prompt=args.get("prompt") or "",
                    parameters=args.get("parameters") or {},
                    persist_revision=True,
                    attachment_ids=attachment_ids,
                    target="working_model",
                    if_match=if_match,
                    commit=False,
                    emit_event=False,
                )
                wm_row = (
                    db.query(StudioWorkingModel)
                    .filter(
                        StudioWorkingModel.project_id == proj_id,
                        StudioWorkingModel.studio_id == eff_branch_studio,
                    )
                    .first()
                )
                if wm_row is not None:
                    cur_asnap = dict(wm_row.analysis_snapshot_json or {})
                    cur_asnap.update({k: v for k, v in pin_meta.items() if v is not None})
                    wm_row.analysis_snapshot_json = cur_asnap
                    db.flush()
                return proj_id, payload.scenario_id, payload.revision_id, {
                    "kind": "dual_audience_report",
                    "projectId": proj_id,
                    "studio_id": eff_branch_studio,
                    "etag": payload.etag,
                    "target": "working_model",
                    "saved": True,
                }, attachment_ids

            from app.domain.studio_collaboration import StudioDraftSaveRequest
            from app.services.studios.federated_bim_service import FederatedBimService

            fed_svc = FederatedBimService()
            wm = fed_svc.get_or_init_working_model(db, proj_id, eff_branch_studio, user_id=user_id)
            eff_if_match = if_match if if_match is not None else wm.working_etag
            comps = list((staged_payload.get("candidate_doc") or {}).get("components") or staged_payload.get("components") or [])
            merged_analysis_snap = dict(wm.analysis_snapshot_json or {})
            merged_analysis_snap.update({k: v for k, v in pin_meta.items() if v is not None})
            wm_resp = fed_svc.save_draft(
                db,
                proj_id,
                eff_branch_studio,
                StudioDraftSaveRequest(
                    components=comps,
                    studio_parameters=staged_payload.get("studio_parameters"),
                    analysis_snapshot=merged_analysis_snap,
                    comment=staged_payload.get("comment") or "Accepted from assistant draft",
                ),
                if_match=eff_if_match,
                user_id=user_id,
                commit=False,
                emit_event=False,
            )
            return proj_id, None, None, {
                "kind": "studio_working_draft_saved",
                "projectId": proj_id,
                "studio_id": eff_branch_studio,
                "etag": wm_resp.working_etag,
                "saved": True,
            }, attachment_ids

        # D) Cross-discipline DAG propagation
        if tool_name == "propagate_cross_discipline_changes":
            prop_meta = dict(staged_payload.get("propagation") or {})
            seq = ProjectCommandService().record_dag_propagation(
                db,
                project_id=proj_id,
                actor_id=user_id,
                trigger_node=str(prop_meta.get("trigger_node") or args.get("trigger_node") or ""),
                trigger_studio=str(prop_meta.get("trigger_studio") or "structural"),
                dirty_nodes=list(prop_meta.get("dirty_nodes") or []),
                affected_studios=list(prop_meta.get("affected_studios") or []),
                recalculated_nodes=list(prop_meta.get("recalculated_nodes") or []),
                commit=False,
                emit_event=False,
            )
            return proj_id, None, None, {
                "kind": "cross_discipline_propagation",
                "projectId": proj_id,
                "event_sequence": seq,
                "saved": True,
                **prop_meta,
            }, attachment_ids

        # E) Pipeline part commands (non-approval)
        if tool_name in ("draft_project_concept", "preview_and_plan_pipeline_part", "execute_pipeline_part", "undo_pipeline_part"):
            from app.domain.project_pipeline import (
                ConceptDraftRequest,
                PartExecuteRequest,
                PartPlanRequest,
                PartUndoRequest,
            )

            cmd_svc = ProjectCommandService()
            cmd_id = f"drft-{client_request_id}"
            if tool_name == "draft_project_concept":
                res, etag = cmd_svc.draft_concept(
                    db, proj_id, user_id, ConceptDraftRequest(**{**args, "command_id": cmd_id}),
                    if_match=if_match, commit=False, emit_event=False,
                )
            elif tool_name == "preview_and_plan_pipeline_part":
                res, etag = cmd_svc.plan_part(
                    db, proj_id, user_id, PartPlanRequest(**{**args, "command_id": cmd_id}),
                    if_match=if_match, commit=False, emit_event=False,
                )
            elif tool_name == "execute_pipeline_part":
                res, etag = cmd_svc.execute_part(
                    db, proj_id, user_id, PartExecuteRequest(**{**args, "command_id": cmd_id}),
                    if_match=if_match, commit=False, emit_event=False,
                )
            else:
                res, etag = cmd_svc.undo_command(
                    db, proj_id, user_id, PartUndoRequest(**{**args, "command_id": cmd_id}),
                    if_match=if_match, commit=False, emit_event=False,
                )
            return proj_id, None, res.get("revision_id"), {"kind": "pipeline_stage_update", "etag": etag, "saved": True, **res}, attachment_ids

        # F) Studio design tools -> federated head
        if tool_name in (
            "design_architecture_studio",
            "design_structural_studio",
            "design_mepf_studio",
            "design_civil_infra_studio",
        ):
            from app.api.routes.studios import execute_studio_run_and_persist

            eff_studio = str(staged_payload.get("studio_id") or draft.studio_id or "architecture")
            payload = execute_studio_run_and_persist(
                db=db,
                project=project,
                user_id=user_id,
                studio_id=eff_studio,  # type: ignore[arg-type]
                jurisdiction=args.get("jurisdiction") or "IN",
                prompt=args.get("prompt") or "",
                parameters=args.get("parameters") or {},
                persist_revision=True,
                attachment_ids=attachment_ids,
                target="federated",
                commit=False,
                emit_event=False,
            )
            return proj_id, payload.scenario_id, payload.revision_id, {
                "kind": "dual_audience_report",
                "projectId": proj_id,
                "scenarioId": payload.scenario_id,
                "revisionId": payload.revision_id,
                "modelRevisionId": payload.revision_id,
                "revisionNumber": payload.revision_number or 1,
                "studio_id": payload.studio_id,
                "ownerSummary": payload.owner_summary,
                "engineerDeliverables": payload.engineer_deliverables,
                "etag": payload.etag,
                "saved": True,
            }, attachment_ids

        # G) 3D Revision tools via sole writer ProjectCommandService.commit_external_revision
        cand_doc = staged_payload.get("candidate_doc")
        if isinstance(cand_doc, dict):
            head = db.get(ProjectHead, proj_id, populate_existing=True)
            scen_id = head.canonical_scenario_id if head and head.canonical_scenario_id else None
            if scen_id is None:
                scen = (
                    db.query(DesignScenario)
                    .filter(DesignScenario.project_id == proj_id)
                    .order_by(DesignScenario.id.desc())
                    .first()
                )
                if scen is None:
                    scen = DesignScenario(
                        project_id=proj_id,
                        name=str(staged_payload.get("scenario_name") or f"{tool_name} Draft"),
                        input_parameters_json=dict(args),
                        design_output_json={},
                        assumptions_json=[],
                        status="completed",
                    )
                    db.add(scen)
                    db.flush()
                scen_id = scen.id

            commit_res = ProjectCommandService().commit_external_revision(
                db,
                project_id=proj_id,
                scenario_id=scen_id,
                actor_id=user_id,
                document=cand_doc,
                source=tool_name or "assistant_draft",
                action=tool_name or "assistant_draft",
                studio_id=draft.studio_id,
                prompt=str(args.get("prompt") or args.get("brief_text") or args.get("fix_summary") or tool_name)[:500],
                command_id=f"drft-{client_request_id}",
                allow_in_collaborative_mode=bool(staged_payload.get("allow_in_collaborative_mode", True)),
                validate_doc=bool(staged_payload.get("validate_doc", False)),
                bim_qa_mode=str(staged_payload.get("bim_qa_mode") or "enforce"),
                qa_bypass_reason=staged_payload.get("qa_bypass_reason"),
                compute_quantity_estimate=True,
                commit=False,
                emit_event=False,
            )
            rev_id = commit_res.revision.id

            if db.query(ModelPlacement).filter_by(model_revision_id=rev_id).first() is None:
                origin = cand_doc.get("origin") if isinstance(cand_doc.get("origin"), dict) else {}
                proj_row = db.get(Project, proj_id)
                lon = origin.get("lng") if origin.get("lng") is not None else (proj_row.center_lng if proj_row and proj_row.center_lng is not None else 0.0)
                lat = origin.get("lat") if origin.get("lat") is not None else (proj_row.center_lat if proj_row and proj_row.center_lat is not None else 0.0)
                elev = origin.get("elevation_m") if origin.get("elevation_m") is not None else (proj_row.offset_h_m if proj_row and proj_row.offset_h_m is not None else 0.0)
                db.add(
                    ModelPlacement(
                        project_id=proj_id,
                        model_revision_id=rev_id,
                        anchor_longitude=float(lon or 0.0),
                        anchor_latitude=float(lat or 0.0),
                        anchor_elevation=float(elev or 0.0),
                        anchor_heading_deg=float(origin.get("heading_deg") or 0.0),
                        placement_state="LOCKED" if (origin.get("lng") is not None and origin.get("lat") is not None) else "UNPLACED",
                        elevation_resolution="SITE_ORIGIN" if origin.get("elevation_m") is not None else "UNKNOWN",
                    )
                )
                db.flush()
            result_extra = dict(staged_payload.get("result_template") or {})
            result_extra.update(
                {
                    "projectId": proj_id,
                    "scenarioId": scen_id,
                    "revisionId": rev_id,
                    "modelRevisionId": rev_id,
                    "revisionNumber": commit_res.revision.revision_number,
                    "etag": commit_res.etag,
                    "saved": True,
                }
            )
            return proj_id, scen_id, rev_id, result_extra, attachment_ids

        raise HTTPException(
            status_code=422,
            detail={"code": "UNSUPPORTED_DRAFT_PAYLOAD", "message": f"Staged draft for '{tool_name}' has no executable payload."},
        )

    def accept_draft(
        self,
        db: Session,
        user_id: int,
        draft_id: str,
        *,
        client_request_id: str,
        target: str | None = None,
        expected_package_hash: str | None = None,
        creation_client_request_id: str | None = None,
        if_match: str | None = None,
        commit_fn: Callable[[], dict[str, Any]] | None = None,
        legacy_proposal_id: str | None = None,
        include_execution_result: bool = False,
    ) -> dict[str, Any]:
        assert_gateway_enabled_or_503(db)
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")

        eff_target = target or draft.target_scope
        if eff_target not in ("project_head", "working_branch", "new_project"):
            raise HTTPException(status_code=422, detail=f"Invalid accept target '{eff_target}'.")

        ver, pkg, staged_payload = self._latest_version_and_pkg(db, draft.id)
        eff_pkg_hash = expected_package_hash or ver.package_hash

        # ---- Pre-check Idempotency & RBAC before Phase A file staging ----
        if eff_target == "new_project" or draft.project_id is None:
            if int(draft.owner_user_id) != int(user_id):
                raise HTTPException(status_code=404, detail="Draft not found")
            eff_creation_req_id = creation_client_request_id or client_request_id
            if draft.pre_conversation_id:
                lock_pre_project_conversation(db, draft.pre_conversation_id)
            existing_pcr = (
                db.query(ProjectCreationReceipt)
                .filter(
                    ProjectCreationReceipt.owner_user_id == user_id,
                    ProjectCreationReceipt.creation_client_request_id == eff_creation_req_id,
                )
                .first()
            )
            if existing_pcr is not None:
                if existing_pcr.package_hash == eff_pkg_hash:
                    existing_ar = (
                        db.query(AssistantAcceptanceReceipt)
                        .filter(
                            AssistantAcceptanceReceipt.project_id == existing_pcr.project_id,
                            AssistantAcceptanceReceipt.actor_id == user_id,
                            AssistantAcceptanceReceipt.client_request_id == client_request_id,
                        )
                        .first()
                    )
                    if existing_ar is not None:
                        if existing_ar.publication_state in ("PENDING_ARTIFACTS", "FAILED_RETRYABLE"):
                            existing_ar = reconcile_receipt(db, existing_ar.id, actor_id=user_id)
                        resp = dict(existing_ar.response_json or {})
                        if include_execution_result:
                            resp["_executionResult"] = existing_pcr.response_json
                        return resp
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "IDEMPOTENCY_KEY_REUSE_CONFLICT",
                        "message": "creationClientRequestId was already used with a different payload.",
                    },
                )
        else:
            existing_rec = (
                db.query(AssistantAcceptanceReceipt)
                .filter(
                    AssistantAcceptanceReceipt.project_id == int(draft.project_id),
                    AssistantAcceptanceReceipt.actor_id == user_id,
                    AssistantAcceptanceReceipt.client_request_id == client_request_id,
                )
                .first()
            )
            if existing_rec is not None:
                if existing_rec.package_hash == eff_pkg_hash and existing_rec.accepted_target == eff_target:
                    if existing_rec.publication_state in ("PENDING_ARTIFACTS", "FAILED_RETRYABLE"):
                        existing_rec = reconcile_receipt(db, existing_rec.id, actor_id=user_id)
                    resp = dict(existing_rec.response_json or {})
                    return resp
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "IDEMPOTENCY_KEY_REUSE_CONFLICT",
                        "message": "clientRequestId was already used with a different package hash or target.",
                    },
                )

            if eff_target == "project_head":
                require_project_capability(db, int(draft.project_id), user_id, "draft:accept_project_head")
            else:
                require_project_capability(
                    db, int(draft.project_id), user_id, "draft:accept_working_branch", studio_id=draft.studio_id
                )

        if eff_pkg_hash != ver.package_hash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DRAFT_PACKAGE_HASH_MISMATCH",
                    "message": "Draft review package hash does not match latest staged version.",
                    "expected": ver.package_hash,
                    "received": eff_pkg_hash,
                },
            )

        unresolved = [
            c for c in (ver.conflicts_json or [])
            if isinstance(c, dict) and not bool(c.get("resolved"))
        ]
        if unresolved:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DRAFT_HAS_UNRESOLVED_CONFLICTS",
                    "message": f"Resolve {len(unresolved)} draft conflict(s) before accepting.",
                    "conflicts": unresolved,
                },
            )

        pkg_payload = dict(pkg.payload_json or {})
        pending_clar_id = pkg_payload.get("pendingClarificationId") or pkg_payload.get("pending_clarification_id")
        if pending_clar_id and not staged_payload.get("clarification_answered"):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REQUIRED",
                    "message": "Resolve the pending clear-height clarification before accepting this draft.",
                    "pending_clarification_id": str(pending_clar_id),
                    "draft_id": draft.id,
                },
            )
        if draft.project_id is not None and eff_target == "working_branch" and draft.studio_id:
            wm_check = (
                db.query(StudioWorkingModel)
                .filter(
                    StudioWorkingModel.project_id == int(draft.project_id),
                    StudioWorkingModel.studio_id == draft.studio_id,
                )
                .first()
            )
            if wm_check is not None and isinstance(wm_check.analysis_snapshot_json, dict):
                wm_clar = wm_check.analysis_snapshot_json.get("pending_clarification_id")
                if wm_clar and not staged_payload.get("clarification_answered"):
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "CLARIFICATION_REQUIRED",
                            "message": "Resolve the pending clear-height clarification on this studio branch before accepting.",
                            "pending_clarification_id": str(wm_clar),
                            "draft_id": draft.id,
                        },
                    )

        # ---- Phase A (Pre-Lock, 0 DB mutations) ----
        attempt_uuid = uuid4().hex
        staged_items = self._prepare_phase_a_artifacts(
            db,
            draft=draft,
            staged_payload=staged_payload,
            attempt_uuid=attempt_uuid,
        )
        staged_paths = [it["staged_path"] for it in staged_items]

        # ---- Phase B (Short Locked Transaction) ----
        receipt_id = f"rcpt-{uuid4().hex[:16]}"
        execution_result: dict[str, Any] = {}
        attachment_ids_to_repin: list[str] = []
        created_job_ids: list[str] = []

        try:
            if eff_target == "new_project" or draft.project_id is None:
                eff_creation_req_id = creation_client_request_id or client_request_id
                if draft.pre_conversation_id:
                    lock_pre_project_conversation(db, draft.pre_conversation_id)
                existing_pcr = (
                    db.query(ProjectCreationReceipt)
                    .filter(
                        ProjectCreationReceipt.owner_user_id == user_id,
                        ProjectCreationReceipt.creation_client_request_id == eff_creation_req_id,
                    )
                    .first()
                )
                if existing_pcr is not None:
                    cleanup_attempt_staging(staged_paths)
                    if existing_pcr.package_hash == eff_pkg_hash:
                        existing_ar = (
                            db.query(AssistantAcceptanceReceipt)
                            .filter(
                                AssistantAcceptanceReceipt.project_id == existing_pcr.project_id,
                                AssistantAcceptanceReceipt.actor_id == user_id,
                                AssistantAcceptanceReceipt.client_request_id == client_request_id,
                            )
                            .first()
                        )
                        if existing_ar is not None:
                            if existing_ar.publication_state in ("PENDING_ARTIFACTS", "FAILED_RETRYABLE"):
                                existing_ar = reconcile_receipt(db, existing_ar.id, actor_id=user_id)
                            resp = dict(existing_ar.response_json or {})
                            if include_execution_result:
                                resp["_executionResult"] = existing_pcr.response_json
                            return resp
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "IDEMPOTENCY_KEY_REUSE_CONFLICT",
                            "message": "creationClientRequestId was already used with a different payload.",
                        },
                    )

                if draft.pre_conversation_id:
                    pre_conv_row = db.get(PreProjectConversation, draft.pre_conversation_id, populate_existing=True)
                    dup_pre = (
                        db.query(ProjectCreationReceipt)
                        .filter(ProjectCreationReceipt.pre_conversation_id == draft.pre_conversation_id)
                        .first()
                    )
                    if dup_pre is not None or (pre_conv_row is not None and pre_conv_row.status == "migrated"):
                        cleanup_attempt_staging(staged_paths)
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "code": "PROJECT_ALREADY_CREATED_FROM_CONVERSATION",
                                "message": "A project has already been created from this pre-project conversation.",
                                "project_id": dup_pre.project_id if dup_pre else pre_conv_row.migrated_project_id,
                            },
                        )
            else:
                lock_project(db, int(draft.project_id))
                existing_rec = (
                    db.query(AssistantAcceptanceReceipt)
                    .filter(
                        AssistantAcceptanceReceipt.project_id == int(draft.project_id),
                        AssistantAcceptanceReceipt.actor_id == user_id,
                        AssistantAcceptanceReceipt.client_request_id == client_request_id,
                    )
                    .first()
                )
                if existing_rec is not None:
                    cleanup_attempt_staging(staged_paths)
                    if existing_rec.package_hash == eff_pkg_hash and existing_rec.accepted_target == eff_target:
                        if existing_rec.publication_state in ("PENDING_ARTIFACTS", "FAILED_RETRYABLE"):
                            existing_rec = reconcile_receipt(db, existing_rec.id, actor_id=user_id)
                        return dict(existing_rec.response_json or {})
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "IDEMPOTENCY_KEY_REUSE_CONFLICT",
                            "message": "clientRequestId was already used with a different package hash or target.",
                        },
                    )

                if eff_target == "project_head":
                    require_project_capability(db, int(draft.project_id), user_id, "draft:accept_project_head")
                else:
                    require_project_capability(
                        db, int(draft.project_id), user_id, "draft:accept_working_branch", studio_id=draft.studio_id
                    )

                if draft.status == "STALE":
                    raise HTTPException(
                        status_code=409,
                        detail={"code": "DRAFT_STALE", "message": "Draft is stale; refresh against latest project state first."},
                    )
                cur_snap = capture_source_snapshot(db, int(draft.project_id))
                live_conflicts = _detect_conflicts(
                    db,
                    draft=draft,
                    staged_payload=staged_payload,
                    user_id=user_id,
                    current_snapshot=cur_snap,
                )
                if live_conflicts:
                    if any(c.conflict_kind == "lease_held" for c in live_conflicts):
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "code": "LEASE_CONFLICT",
                                "message": live_conflicts[0].description,
                                "conflicts": [c.model_dump(mode="json") for c in live_conflicts],
                            },
                        )
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "DRAFT_STALE",
                            "message": "Project state changed since draft was staged; refresh draft before accepting.",
                            "conflicts": [c.model_dump(mode="json") for c in live_conflicts],
                        },
                    )

            if commit_fn is not None:
                execution_result = dict(commit_fn() or {})
                eff_proj_id = int(draft.project_id or execution_result.get("projectId") or execution_result.get("project_id"))
                scen_id = execution_result.get("scenarioId") or execution_result.get("scenario_id")
                rev_id = execution_result.get("revisionId") or execution_result.get("modelRevisionId")
            else:
                eff_proj_id, scen_id, rev_id, execution_result, attachment_ids_to_repin = self._execute_staged_domain_write(
                    db,
                    draft=draft,
                    staged_payload=staged_payload,
                    user_id=user_id,
                    eff_target=eff_target,
                    client_request_id=client_request_id,
                    if_match=if_match,
                    creation_client_request_id=creation_client_request_id,
                    package_hash=eff_pkg_hash,
                )

            if rev_id is not None:
                rev_row_for_offload = db.get(ModelRevision, int(rev_id))
                if (
                    rev_row_for_offload is not None
                    and isinstance(rev_row_for_offload.document_json, dict)
                    and rev_row_for_offload.document_json.get("occurrence_patterns")
                ):
                    from sqlalchemy.orm.attributes import flag_modified
                    from app.services.design.editable_model import offload_zone_blobs

                    offloaded = offload_zone_blobs(
                        db,
                        eff_proj_id,
                        rev_row_for_offload.id,
                        rev_row_for_offload.document_json,
                        commit=False,
                    )
                    if offloaded != rev_row_for_offload.document_json:
                        rev_row_for_offload.document_json = offloaded
                        flag_modified(rev_row_for_offload, "document_json")
                        db.flush()

            from app.services.private_publication import document_digest, generated_enabled, reserve_generated

            now = _utcnow()
            for item in staged_items:
                gen_file_id: int | None = None
                if generated_enabled() and rev_id is not None and scen_id is not None:
                    rev_row = db.get(ModelRevision, int(rev_id))
                    if rev_row is not None:
                        raw_b = open(item["staged_path"], "rb").read()
                        gf = reserve_generated(
                            db,
                            user_id,
                            eff_proj_id,
                            int(scen_id),
                            int(rev_id),
                            item["kind"],
                            document_digest(rev_row),
                            raw_b,
                        )
                        gen_file_id = gf.id
                job = ArtifactPublicationJob(
                    id=f"pub-{uuid4().hex[:16]}",
                    receipt_id=receipt_id,
                    project_id=eff_proj_id,
                    model_revision_id=int(rev_id) if rev_id is not None else None,
                    generated_file_id=gen_file_id,
                    artifact_kind=item["kind"],
                    staged_path=item["staged_path"],
                    expected_sha256=item["sha256"],
                    expected_bytes=int(item["size_bytes"]),
                    status="PENDING",
                    attempt_count=0,
                    max_attempts=5,
                    created_at=now,
                )
                db.add(job)
                created_job_ids.append(job.id)

            initial_pub_state = "PENDING_ARTIFACTS" if created_job_ids else "PUBLISHED"
            receipt_contract = AcceptanceReceiptContract(
                receipt_id=receipt_id,
                draft_id=draft.id,
                project_id=eff_proj_id,
                model_revision_id=int(rev_id) if rev_id is not None else None,
                client_request_id=client_request_id,
                accepted_target=eff_target,  # type: ignore[arg-type]
                publication_state=initial_pub_state,  # type: ignore[arg-type]
                pending_artifact_jobs=len(created_job_ids),
                created_at=now.isoformat(),
            )
            receipt_resp = receipt_contract.model_dump(mode="json", by_alias=True)

            receipt_row = AssistantAcceptanceReceipt(
                id=receipt_id,
                project_id=eff_proj_id,
                draft_id=draft.id,
                actor_id=user_id,
                client_request_id=client_request_id,
                accepted_target=eff_target,
                model_revision_id=int(rev_id) if rev_id is not None else None,
                package_hash=eff_pkg_hash,
                publication_state=initial_pub_state,
                response_json=receipt_resp,
                created_at=now,
                published_at=now if not created_job_ids else None,
            )
            db.add(receipt_row)

            draft.status = "ACCEPTED"
            draft.updated_at = now

            head = db.get(ProjectHead, eff_proj_id, populate_existing=True)
            if head is not None:
                head.event_sequence = int(head.event_sequence or 0) + 1
                db.add(
                    ProjectEvent(
                        project_id=eff_proj_id,
                        sequence=head.event_sequence,
                        event_type="assistant.draft_accepted",
                        revision_id=int(rev_id) if rev_id is not None else head.head_revision_id,
                        etag=head.head_etag or '"rev-0-empty"',
                        actor_id=user_id,
                        studio_id=draft.studio_id,
                        payload_json={
                            "receipt": receipt_resp,
                            "receipt_id": receipt_id,
                            "draft_id": draft.id,
                            "accepted_target": eff_target,
                            "revision_id": rev_id,
                            "publication_state": initial_pub_state,
                        },
                    )
                )

            db.add(
                AuditLog(
                    user_id=user_id,
                    project_id=eff_proj_id,
                    action="assistant.draft_accepted",
                    entity_type="assistant_draft",
                    entity_id=draft.id,
                    metadata_json={
                        "receipt_id": receipt_id,
                        "client_request_id": client_request_id,
                        "accepted_target": eff_target,
                        "revision_id": rev_id,
                        "package_hash": eff_pkg_hash,
                    },
                )
            )
            if legacy_proposal_id:
                db.add(
                    AuditLog(
                        user_id=user_id,
                        project_id=eff_proj_id,
                        action="assistant.proposal_approved",
                        entity_type=str(staged_payload.get("tool_name") or "assistant_draft"),
                        entity_id=legacy_proposal_id,
                        metadata_json={
                            "receipt_id": receipt_id,
                            "draft_id": draft.id,
                            "revision_id": rev_id,
                        },
                    )
                )

            _fault_hook("before_commit")
            db.commit()
        except BaseException:
            db.rollback()
            cleanup_attempt_staging(staged_paths)
            raise

        _fault_hook("after_commit_before_publish")

        if attachment_ids_to_repin:
            try:
                repin_attachments_to_project(
                    attachment_ids_to_repin,
                    user_id=user_id,
                    project_id=eff_proj_id,
                )
            except Exception as exc:
                logger.warning("Attachment repin warning for project %s: %r", eff_proj_id, exc)

        # ---- Phase C (Post-Commit Outbox Reconciliation) ----
        if created_job_ids:
            reconciled = reconcile_receipt(db, receipt_id, actor_id=user_id)
            final_resp = dict(reconciled.response_json or receipt_resp)
        else:
            final_resp = receipt_resp

        if include_execution_result:
            final_resp["_executionResult"] = execution_result
        return final_resp

    def get_receipt_contract(self, db: Session, user_id: int, receipt_id: str) -> dict[str, Any]:
        rec = db.get(AssistantAcceptanceReceipt, receipt_id, populate_existing=True)
        if rec is None:
            raise HTTPException(status_code=404, detail="Acceptance receipt not found")
        require_project_capability(db, rec.project_id, user_id, "project:read")
        return dict(rec.response_json or {})
