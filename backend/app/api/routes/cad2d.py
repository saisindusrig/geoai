"""Authoritative Multi-Studio Collaboration & Two-Tier CAS Routes for 2D CAD.

Preserves legacy ``/api/v2/projects/{project_id}/cad2d/*`` routes (defaulting to
``studio_id="architecture"``) and exposes studio-scoped routes under
``/api/v2/projects/{project_id}/studios/{studio_id}/cad2d/*``.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Query, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.assistant.storage import lock_project
from app.services.cad_kernel.access import (
    _validate_studio_id,
    acquire_lock,
    release_lock,
    require_cad_access,
)
from app.services.cad_kernel.cad2d_background_check import (
    DEFAULT_MAX_EGRESS_TRAVEL_M,
    DEFAULT_MAX_SEGMENTS,
    DEFAULT_TIME_BUDGET_MS,
    run_background_checks,
)
from app.services.cad_kernel.models import (
    AmbientBackgroundCheckResult,
    CadDocumentV1,
    RepairPreview,
)
from app.services.cad_kernel.service import (
    Cad2DService,
    _commit_cad_delta,
    _load_current_cad_state,
    require_if_match,
)
from app.services.ingestion.store import MAX_ATTACHMENT_BYTES

router = APIRouter(tags=["cad2d"])
legacy_router = APIRouter(prefix="/api/v2/projects/{project_id}/cad2d", tags=["cad2d"])
studio_router = APIRouter(prefix="/api/v2/projects/{project_id}/studios/{studio_id}/cad2d", tags=["cad2d-studio"])


def _get_service() -> Cad2DService:
    return Cad2DService()


def _json_with_cad_etag(payload: dict[str, Any], status_code: int = 200) -> JSONResponse:
    headers: dict[str, str] = {}
    if payload.get("cad_etag"):
        headers["ETag"] = str(payload["cad_etag"])
    return JSONResponse(content=payload, status_code=status_code, headers=headers)


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CadCommandsRequest(_StrictBody):
    commands: list[dict[str, Any]] = Field(min_length=1)
    command_id: str | None = Field(default=None, max_length=160)
    recompute_associativity: bool = True
    refresh_topology: bool = False


class CadCheckpointRequest(_StrictBody):
    prompt: str | None = Field(default=None, max_length=500)
    command_id: str | None = Field(default=None, max_length=160)


class CadHistoryActionRequest(_StrictBody):
    command_id: str | None = Field(default=None, max_length=160)


class CadReconcileHeadRequest(_StrictBody):
    mode: Literal["restore_2d_to_revision", "advance_revision_to_2d"]
    command_id: str | None = Field(default=None, max_length=160)


class CadLockAcquireRequest(_StrictBody):
    target_kind: Literal["entity", "layer", "sheet"]
    target_id: str = Field(min_length=1, max_length=128)
    ttl_seconds: int = Field(default=120, ge=5, le=3600)
    studio_id: str = Field(default="architecture", max_length=32)


class CadLockReleaseRequest(_StrictBody):
    target_kind: Literal["entity", "layer", "sheet"]
    target_id: str = Field(min_length=1, max_length=128)
    force: bool = False
    studio_id: str = Field(default="architecture", max_length=32)


class CadSheetUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    title: str | None = None
    view_kind: str | None = None
    storey_index: int | None = None
    paper_size: str | None = None
    orientation: str | None = None
    scale_label: str | None = None
    plot_style: str | None = None
    frozen: bool | None = None
    activate: bool | None = None


class CadXrefAttachRequest(_StrictBody):
    xref_id: str | None = Field(default=None, max_length=128)
    mode: Literal["overlay", "attach"] = "overlay"
    source_kind: str = "project_sheet"
    source_ref_id: str = ""
    pinned_sha256: str = ""
    offset_xy: tuple[float, float] = (0.0, 0.0)
    rotation_deg: float = 0.0
    scale: float = Field(default=1.0, gt=0.0)
    layer_overrides: dict[str, Any] = Field(default_factory=dict)


class CadUnderlayCalibrateRequest(_StrictBody):
    underlay_id: str | None = None
    pts_src: list[tuple[float, float]] = Field(min_length=2, max_length=2)
    pts_dst: list[tuple[float, float]] = Field(min_length=2, max_length=2)


class CadWasmBridgeDiffRequest(_StrictBody):
    dxf_text: str = Field(min_length=1)
    apply: bool = True
    command_id: str | None = Field(default=None, max_length=160)


class CadBimSyncCommitRequest(_StrictBody):
    command_id: str | None = Field(default=None, max_length=160)
    target: Literal["working_model", "revision"] | None = None


class CadBackgroundCheckRequest(_StrictBody):
    enabled: bool | None = None
    max_segments: int = Field(default=DEFAULT_MAX_SEGMENTS, ge=1, le=100000)
    time_budget_ms: float = Field(default=DEFAULT_TIME_BUDGET_MS, ge=0.0, le=30000.0)
    max_egress_travel_m: float = Field(default=DEFAULT_MAX_EGRESS_TRAVEL_M, gt=0.0, le=500.0)
    dismissed_finding_ids: list[str] = Field(default_factory=list, max_length=500)
    include_doc_snapshots: bool = True


class CadAmbientRepairDismissRequest(_StrictBody):
    finding_id: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, max_length=64)
    affected_entity_ids: list[str] = Field(default_factory=list, max_length=500)
    command_id: str | None = Field(default=None, max_length=160)


def _extract_dismissed_ambient(
    doc: CadDocumentV1,
    extra_finding_ids: list[str] | None = None,
) -> tuple[set[str], set[tuple[str, tuple[str, ...]]]]:
    dismissed_ids: set[str] = {str(fid) for fid in (extra_finding_ids or []) if str(fid).strip()}
    dismissed_keys: set[tuple[str, tuple[str, ...]]] = set()
    raw_list = (doc.metadata or {}).get("dismissed_ambient_findings") if isinstance(doc.metadata, dict) else None
    if isinstance(raw_list, list):
        for item in raw_list:
            if isinstance(item, str) and item.strip():
                dismissed_ids.add(item.strip())
            elif isinstance(item, dict):
                fid = str(item.get("finding_id") or "").strip()
                if fid:
                    dismissed_ids.add(fid)
                code = str(item.get("code") or "").strip()
                eids = tuple(sorted(str(x) for x in (item.get("affected_entity_ids") or []) if x))
                if code and eids:
                    dismissed_keys.add((code, eids))
    return dismissed_ids, dismissed_keys


def _execute_background_check(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    studio_id: str,
    req: CadBackgroundCheckRequest,
) -> dict[str, Any]:
    resolved_studio = _validate_studio_id(studio_id)
    require_cad_access(db, project_id, user_id, min_role="viewer", studio_id=resolved_studio)
    state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
    doc: CadDocumentV1 = state["document"]
    dismissed_ids, dismissed_keys = _extract_dismissed_ambient(doc, req.dismissed_finding_ids)
    res: AmbientBackgroundCheckResult = run_background_checks(
        doc,
        enabled=req.enabled,
        max_segments=req.max_segments,
        time_budget_ms=req.time_budget_ms,
        max_egress_travel_m=req.max_egress_travel_m,
        dismissed_finding_ids=dismissed_ids,
        dismissed_keys=dismissed_keys,
        include_doc_snapshots=req.include_doc_snapshots,
    )
    previews = [RepairPreview.model_validate(p).model_dump(mode="json") for p in res.previews]
    dumped = res.model_dump(mode="json")
    dumped["previews"] = previews
    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "cad_etag": state["cad_etag"],
        **dumped,
    }


def _execute_dismiss_ambient_repair(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    studio_id: str,
    req: CadAmbientRepairDismissRequest,
    if_match: str | None,
) -> JSONResponse:
    resolved_studio = _validate_studio_id(studio_id)
    project, _, _ = require_cad_access(
        db, project_id, user_id, min_role="reviewer", studio_id=resolved_studio
    )
    lock_project(db, project.id)
    state = _load_current_cad_state(db, project.id, studio_id=resolved_studio)
    if if_match is not None:
        require_if_match(if_match, state["cad_etag"], changed_scope="cad2d.ambient_repairs.dismiss")

    cur_doc: CadDocumentV1 = state["document"]
    next_doc = cur_doc.model_copy(deep=True)
    meta = dict(next_doc.metadata or {})
    existing = list(meta.get("dismissed_ambient_findings") or [])
    if not any(
        (isinstance(x, dict) and x.get("finding_id") == req.finding_id) or x == req.finding_id
        for x in existing
    ):
        existing.append(
            {
                "finding_id": req.finding_id,
                "code": req.code,
                "affected_entity_ids": list(req.affected_entity_ids),
            }
        )
    meta["dismissed_ambient_findings"] = existing
    next_doc.metadata = meta

    # Also tag matching entities' xdata without touching any geometric attributes
    affected_set = {str(eid) for eid in req.affected_entity_ids if eid}
    if affected_set:
        for coll in (next_doc.entities, next_doc.walls, next_doc.openings, next_doc.rooms):
            for ent in coll:
                if ent.entity_id in affected_set:
                    xd = deepcopy(getattr(ent, "xdata", None) or {})
                    fids = list(xd.get("dismissed_ambient_finding_ids") or [])
                    if req.finding_id not in fids:
                        fids.append(req.finding_id)
                    xd["dismissed_ambient_finding_ids"] = fids
                    if req.code:
                        codes = list(xd.get("dismissed_ambient_codes") or [])
                        if req.code not in codes:
                            codes.append(req.code)
                        xd["dismissed_ambient_codes"] = codes
                    ent.xdata = xd

    eff_cmd = (req.command_id or "").strip() or f"ambdis-{uuid.uuid4().hex[:16]}"
    next_seq, new_etag, _ = _commit_cad_delta(
        db,
        project=project,
        actor_id=user_id,
        command_id=eff_cmd,
        base_doc=cur_doc,
        base_sha=state["blob_sha256"],
        next_doc=next_doc,
        cur_seq=state["journal_seq"],
        ops_payload={
            "action": "dismiss_ambient_repair",
            "finding_id": req.finding_id,
            "code": req.code,
            "affected_entity_ids": list(req.affected_entity_ids),
        },
        inverse_payload={"action": "restore_ambient_repair", "finding_id": req.finding_id},
        event_summary={
            "action": "dismiss_ambient_repair",
            "finding_id": req.finding_id,
        },
        studio_id=resolved_studio,
        commit=True,
        emit_event=True,
    )
    dismissed_ids, dismissed_keys = _extract_dismissed_ambient(next_doc, [req.finding_id])
    fresh = run_background_checks(
        next_doc,
        enabled=True,
        dismissed_finding_ids=dismissed_ids,
        dismissed_keys=dismissed_keys,
        include_doc_snapshots=False,
    )
    return _json_with_cad_etag(
        {
            "project_id": project.id,
            "studio_id": resolved_studio,
            "finding_id": req.finding_id,
            "dismissed": True,
            "journal_seq": next_seq,
            "cad_etag": new_etag,
            "background_check": fresh.model_dump(mode="json"),
        }
    )


@legacy_router.get("/document")
def get_cad2d_document(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().get_document(db, project_id, current_user.id, studio_id=studio_id)
    return _json_with_cad_etag(payload)


@legacy_router.get("/underlay/federated")
def get_cad2d_federated_underlay(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _get_service().get_federated_underlay(db, project_id, current_user.id, studio_id=studio_id)


@legacy_router.post("/commands")
def post_cad2d_commands(
    project_id: int,
    req: CadCommandsRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    eff_cmd = req.command_id or idempotency_key
    payload = _get_service().apply_commands(
        db,
        project_id,
        current_user.id,
        commands=req.commands,
        if_match=if_match,
        command_id=eff_cmd,
        recompute_associativity=req.recompute_associativity,
        refresh_topology=req.refresh_topology,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/checkpoint")
def post_cad2d_checkpoint(
    project_id: int,
    req: CadCheckpointRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    body = req or CadCheckpointRequest()
    payload = _get_service().checkpoint(
        db,
        project_id,
        current_user.id,
        if_match=if_match,
        prompt=body.prompt,
        command_id=body.command_id or idempotency_key,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/undo")
def post_cad2d_undo(
    project_id: int,
    req: CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    body = req or CadHistoryActionRequest()
    payload = _get_service().undo(
        db,
        project_id,
        current_user.id,
        if_match=if_match,
        command_id=body.command_id or idempotency_key,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/redo")
def post_cad2d_redo(
    project_id: int,
    req: CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    body = req or CadHistoryActionRequest()
    payload = _get_service().redo(
        db,
        project_id,
        current_user.id,
        if_match=if_match,
        command_id=body.command_id or idempotency_key,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/reconcile-head")
def post_cad2d_reconcile_head(
    project_id: int,
    req: CadReconcileHeadRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().reconcile_head(
        db,
        project_id,
        current_user.id,
        mode=req.mode,
        if_match=if_match,
        command_id=req.command_id or idempotency_key,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/locks/acquire")
def post_cad2d_lock_acquire(
    project_id: int,
    req: CadLockAcquireRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return acquire_lock(
        db,
        project_id=project_id,
        user_id=current_user.id,
        target_kind=req.target_kind,
        target_id=req.target_id,
        ttl_seconds=req.ttl_seconds,
        studio_id=req.studio_id,
    )


@legacy_router.post("/locks/release")
def post_cad2d_lock_release(
    project_id: int,
    req: CadLockReleaseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return release_lock(
        db,
        project_id=project_id,
        user_id=current_user.id,
        target_kind=req.target_kind,
        target_id=req.target_id,
        force=req.force,
        studio_id=req.studio_id,
    )


@legacy_router.post("/sheets/{sheet_id}")
def post_cad2d_sheet(
    project_id: int,
    sheet_id: str,
    req: CadSheetUpsertRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().upsert_sheet(
        db,
        project_id,
        current_user.id,
        sheet_id=sheet_id,
        payload=req.model_dump(exclude_none=True),
        if_match=if_match,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.delete("/sheets/{sheet_id}")
def delete_cad2d_sheet(
    project_id: int,
    sheet_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().delete_sheet(
        db,
        project_id,
        current_user.id,
        sheet_id=sheet_id,
        if_match=if_match,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/xrefs/attach")
def post_cad2d_xref_attach(
    project_id: int,
    req: CadXrefAttachRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().attach_xref(
        db,
        project_id,
        current_user.id,
        payload=req.model_dump(),
        if_match=if_match,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/xrefs/{xref_id}/bind")
def post_cad2d_xref_bind(
    project_id: int,
    xref_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().bind_xref(
        db,
        project_id,
        current_user.id,
        xref_id=xref_id,
        if_match=if_match,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/underlays/calibrate")
def post_cad2d_calibrate_underlay(
    project_id: int,
    req: CadUnderlayCalibrateRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().calibrate_underlay(
        db,
        project_id,
        current_user.id,
        underlay_id=req.underlay_id,
        pts_src=req.pts_src,
        pts_dst=req.pts_dst,
        if_match=if_match,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/wasm-bridge/diff")
def post_cad2d_wasm_bridge_diff(
    project_id: int,
    req: CadWasmBridgeDiffRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    payload = _get_service().wasm_bridge_diff(
        db,
        project_id,
        current_user.id,
        dxf_text=req.dxf_text,
        apply=req.apply,
        if_match=if_match,
        command_id=req.command_id or idempotency_key,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/bim-sync/preview")
def post_cad2d_bim_sync_preview(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _get_service().preview_bim_sync(db, project_id, current_user.id, studio_id=studio_id)


@legacy_router.post("/bim-sync/commit")
def post_cad2d_bim_sync_commit(
    project_id: int,
    req: CadBimSyncCommitRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    body = req or CadBimSyncCommitRequest()
    payload = _get_service().commit_bim_sync(
        db,
        project_id,
        current_user.id,
        if_match=if_match,
        command_id=body.command_id or idempotency_key,
        studio_id=studio_id,
        target=body.target,
    )
    return _json_with_cad_etag(payload)


@legacy_router.get("/engines")
def get_cad2d_engines(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _get_service().list_engines(db, project_id, current_user.id, studio_id=studio_id)


@legacy_router.get("/exports/sheet.{ext}")
def get_cad2d_sheet_export(
    project_id: int,
    ext: str,
    sheet_id: str | None = Query(default=None),
    ctb: str | None = Query(default=None),
    publish: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> Response:
    artifact = _get_service().export_sheet(
        db,
        project_id,
        current_user.id,
        ext=ext,
        sheet_id=sheet_id,
        ctb=ctb,
        publish=publish,
        studio_id=studio_id,
    )
    return Response(
        content=artifact.content,
        media_type=artifact.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
            "X-Struvo-Cad2D-Engine": artifact.engine_id,
            "X-Struvo-Cad2D-License": artifact.license_name,
            "X-Struvo-File-SHA256": artifact.file_sha256,
        },
    )


@legacy_router.get("/exports/publish-batch")
def get_cad2d_publish_batch(
    project_id: int,
    ctb: str | None = Query(default=None),
    format: str = Query(default="zip"),
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> Response:
    from app.core.project_access import require_project_access
    from app.db.models import ModelRevision, StudioWorkingModel
    from app.services.governance.export_readiness_gate import ExportReadinessGate

    require_project_access(db, project_id, current_user.id, min_role="viewer")
    has_rev = (
        db.query(ModelRevision.id)
        .filter(ModelRevision.project_id == project_id)
        .first()
        is not None
    )
    gate_mode = "preliminary_preview" if draft_preview else "verified_release"
    if has_rev:
        _, gate_mode = ExportReadinessGate.enforce_export_gate(
            db,
            project_id,
            target_studio=None,
            draft_preview=draft_preview,
            preview_allowed=True,
        )
    elif not draft_preview:
        decision = ExportReadinessGate.evaluate_export_readiness(db, project_id, target_studio=None)
        has_wm = (
            db.query(StudioWorkingModel.id)
            .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == studio_id)
            .first()
            is not None
        )
        effective_blockers = [
            b for b in decision.blockers
            if not (has_wm and b.code == "NO_FEDERATED_MODEL")
        ]
        if effective_blockers:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_BLOCKED_BY_QUALITY_GATE",
                    "message": "2D publish-batch export is blocked by unresolved quality or coordination issues.",
                    "blockers": [b.model_dump(mode="json") for b in effective_blockers],
                    "readiness_state": decision.readiness_state,
                    "blocking_clash_count": decision.blocking_clash_count,
                    "stale_or_failed_studios": list(decision.stale_or_failed_studios),
                },
            )

    res = _get_service().publish_batch(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        ctb=ctb,
        format=format,
        draft_preview=draft_preview,
    )
    if res["format"] == "json":
        headers = {"X-Struvo-Report-Mode": gate_mode}
        if gate_mode == "preliminary_preview":
            headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
        return JSONResponse(
            content={
                "project_id": res["project_id"],
                "studio_id": res["studio_id"],
                "format": res["format"],
                "draft_preview": res["draft_preview"],
                "journal_seq": res["journal_seq"],
                "blob_sha256": res["blob_sha256"],
                "ctb": res["ctb"],
                "sheet_count": res["sheet_count"],
                "publications": res["publications"],
                "manifest": res["manifest"],
            },
            headers=headers,
        )
    artifact = res["artifact"]
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="{artifact.filename}"',
        "X-Struvo-Cad2D-Engine": artifact.engine_id,
        "X-Struvo-Cad2D-License": artifact.license_name,
        "X-Struvo-File-SHA256": artifact.file_sha256,
        "X-Struvo-Studio-Id": res["studio_id"],
        "X-Struvo-Draft-Preview": str(res["draft_preview"]).lower(),
        "X-Struvo-Report-Mode": gate_mode,
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    return Response(
        content=artifact.content,
        media_type=artifact.media_type,
        headers=headers,
    )


@legacy_router.post("/import")
async def post_cad2d_import(
    project_id: int,
    file: UploadFile = File(...),
    mode: str = Form(default="merge"),
    trace_pdf_vectors: bool = Form(default=True),
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_ATTACHMENT_BYTES:
            chunks.append(chunk)
            break
        chunks.append(chunk)
    raw_bytes = b"".join(chunks)
    payload = _get_service().import_file(
        db,
        project_id,
        current_user.id,
        raw_bytes=raw_bytes,
        filename=file.filename or "import.dxf",
        if_match=if_match,
        mode=mode,
        trace_pdf_vectors=trace_pdf_vectors,
        studio_id=studio_id,
    )
    return _json_with_cad_etag(payload)


@legacy_router.post("/background-check")
def post_cad2d_background_check(
    project_id: int,
    req: CadBackgroundCheckRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _execute_background_check(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req or CadBackgroundCheckRequest(),
    )


@legacy_router.get("/background-check")
def get_cad2d_background_check(
    project_id: int,
    enabled: bool | None = Query(default=None),
    include_doc_snapshots: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _execute_background_check(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=CadBackgroundCheckRequest(
            enabled=enabled,
            include_doc_snapshots=include_doc_snapshots,
        ),
    )


@legacy_router.post("/ambient-repairs/dismiss")
def post_cad2d_ambient_repair_dismiss(
    project_id: int,
    req: CadAmbientRepairDismissRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> JSONResponse:
    return _execute_dismiss_ambient_repair(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req,
        if_match=if_match,
    )


class CadSectionSliceRequest(_StrictBody):
    plane: dict[str, Any]
    components: list[dict[str, Any]] | None = None
    commit: bool = False
    plan_sheet_id: str | None = None


def _execute_list_sections(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    studio_id: str,
) -> dict[str, Any]:
    return Cad2DService().list_sections(
        db,
        project_id,
        user_id,
        studio_id=studio_id,
    )


def _execute_slice_section(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    studio_id: str,
    req: CadSectionSliceRequest,
    if_match: str | None,
) -> dict[str, Any]:
    return Cad2DService().slice_section(
        db,
        project_id,
        user_id,
        plane_payload=req.plane,
        components_override=req.components,
        commit=req.commit,
        if_match=if_match,
        plan_sheet_id=req.plan_sheet_id,
        studio_id=studio_id,
    )


@legacy_router.get("/sections")
def get_cad2d_sections(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _execute_list_sections(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
    )


@legacy_router.post("/sections/slice")
def post_cad2d_section_slice(
    project_id: int,
    req: CadSectionSliceRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    studio_id: str = "architecture",
) -> dict[str, Any]:
    return _execute_slice_section(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req,
        if_match=if_match,
    )


# ---------------------------------------------------------------------------
# Studio-Scoped Routes: /api/v2/projects/{project_id}/studios/{studio_id}/cad2d/*
# ---------------------------------------------------------------------------


@studio_router.get("/document")
def get_studio_cad2d_document(
    project_id: int,
    studio_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return get_cad2d_document(project_id=project_id, db=db, current_user=current_user, studio_id=studio_id)


@studio_router.get("/underlay/federated")
def get_studio_cad2d_federated_underlay(
    project_id: int,
    studio_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return get_cad2d_federated_underlay(
        project_id=project_id, db=db, current_user=current_user, studio_id=studio_id
    )


@studio_router.post("/commands")
def post_studio_cad2d_commands(
    project_id: int,
    studio_id: str,
    req: CadCommandsRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_commands(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/checkpoint")
def post_studio_cad2d_checkpoint(
    project_id: int,
    studio_id: str,
    req: CadCheckpointRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_checkpoint(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/undo")
def post_studio_cad2d_undo(
    project_id: int,
    studio_id: str,
    req: CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_undo(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/redo")
def post_studio_cad2d_redo(
    project_id: int,
    studio_id: str,
    req: CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_redo(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/reconcile-head")
def post_studio_cad2d_reconcile_head(
    project_id: int,
    studio_id: str,
    req: CadReconcileHeadRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_reconcile_head(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/locks/acquire")
def post_studio_cad2d_lock_acquire(
    project_id: int,
    studio_id: str,
    req: CadLockAcquireRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return acquire_lock(
        db,
        project_id=project_id,
        user_id=current_user.id,
        target_kind=req.target_kind,
        target_id=req.target_id,
        ttl_seconds=req.ttl_seconds,
        studio_id=studio_id,
    )


@studio_router.post("/locks/release")
def post_studio_cad2d_lock_release(
    project_id: int,
    studio_id: str,
    req: CadLockReleaseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return release_lock(
        db,
        project_id=project_id,
        user_id=current_user.id,
        target_kind=req.target_kind,
        target_id=req.target_id,
        force=req.force,
        studio_id=studio_id,
    )


@studio_router.post("/sheets/{sheet_id}")
def post_studio_cad2d_sheet(
    project_id: int,
    studio_id: str,
    sheet_id: str,
    req: CadSheetUpsertRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_sheet(
        project_id=project_id,
        sheet_id=sheet_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.delete("/sheets/{sheet_id}")
def delete_studio_cad2d_sheet(
    project_id: int,
    studio_id: str,
    sheet_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return delete_cad2d_sheet(
        project_id=project_id,
        sheet_id=sheet_id,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/xrefs/attach")
def post_studio_cad2d_xref_attach(
    project_id: int,
    studio_id: str,
    req: CadXrefAttachRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_xref_attach(
        project_id=project_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/xrefs/{xref_id}/bind")
def post_studio_cad2d_xref_bind(
    project_id: int,
    studio_id: str,
    xref_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_xref_bind(
        project_id=project_id,
        xref_id=xref_id,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/underlays/calibrate")
def post_studio_cad2d_calibrate_underlay(
    project_id: int,
    studio_id: str,
    req: CadUnderlayCalibrateRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_calibrate_underlay(
        project_id=project_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/wasm-bridge/diff")
def post_studio_cad2d_wasm_bridge_diff(
    project_id: int,
    studio_id: str,
    req: CadWasmBridgeDiffRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_wasm_bridge_diff(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/bim-sync/preview")
def post_studio_cad2d_bim_sync_preview(
    project_id: int,
    studio_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return post_cad2d_bim_sync_preview(
        project_id=project_id, db=db, current_user=current_user, studio_id=studio_id
    )


@studio_router.post("/bim-sync/commit")
def post_studio_cad2d_bim_sync_commit(
    project_id: int,
    studio_id: str,
    req: CadBimSyncCommitRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return post_cad2d_bim_sync_commit(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.get("/engines")
def get_studio_cad2d_engines(
    project_id: int,
    studio_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return get_cad2d_engines(project_id=project_id, db=db, current_user=current_user, studio_id=studio_id)


@studio_router.get("/exports/sheet.{ext}")
def get_studio_cad2d_sheet_export(
    project_id: int,
    studio_id: str,
    ext: str,
    sheet_id: str | None = Query(default=None),
    ctb: str | None = Query(default=None),
    publish: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    return get_cad2d_sheet_export(
        project_id=project_id,
        ext=ext,
        sheet_id=sheet_id,
        ctb=ctb,
        publish=publish,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.get("/exports/publish-batch")
def get_studio_cad2d_publish_batch(
    project_id: int,
    studio_id: str,
    ctb: str | None = Query(default=None),
    format: str = Query(default="zip"),
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    return get_cad2d_publish_batch(
        project_id=project_id,
        ctb=ctb,
        format=format,
        draft_preview=draft_preview,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/import")
async def post_studio_cad2d_import(
    project_id: int,
    studio_id: str,
    file: UploadFile = File(...),
    mode: str = Form(default="merge"),
    trace_pdf_vectors: bool = Form(default=True),
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return await post_cad2d_import(
        project_id=project_id,
        file=file,
        mode=mode,
        trace_pdf_vectors=trace_pdf_vectors,
        if_match=if_match,
        db=db,
        current_user=current_user,
        studio_id=studio_id,
    )


@studio_router.post("/background-check")
def post_studio_cad2d_background_check(
    project_id: int,
    studio_id: str,
    req: CadBackgroundCheckRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return _execute_background_check(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req or CadBackgroundCheckRequest(),
    )


@studio_router.get("/background-check")
def get_studio_cad2d_background_check(
    project_id: int,
    studio_id: str,
    enabled: bool | None = Query(default=None),
    include_doc_snapshots: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return _execute_background_check(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=CadBackgroundCheckRequest(
            enabled=enabled,
            include_doc_snapshots=include_doc_snapshots,
        ),
    )


@studio_router.post("/ambient-repairs/dismiss")
def post_studio_cad2d_ambient_repair_dismiss(
    project_id: int,
    studio_id: str,
    req: CadAmbientRepairDismissRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return _execute_dismiss_ambient_repair(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req,
        if_match=if_match,
    )


@studio_router.get("/sections")
def get_studio_cad2d_sections(
    project_id: int,
    studio_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return _execute_list_sections(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
    )


@studio_router.post("/sections/slice")
def post_studio_cad2d_section_slice(
    project_id: int,
    studio_id: str,
    req: CadSectionSliceRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return _execute_slice_section(
        db,
        project_id,
        current_user.id,
        studio_id=studio_id,
        req=req,
        if_match=if_match,
    )


router.include_router(legacy_router)
router.include_router(studio_router)
