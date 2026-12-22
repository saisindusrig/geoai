"""Versioned collaborative staged project pipeline routes (/api/v2/projects/{project_id}/...)."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
import time
from typing import Any

from app.core.config import settings

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.core.project_access import require_project_access
from app.core.security import get_current_user_id
from app.db.models import ProjectEvent
from app.db.session import get_db
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    FinalReleaseRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PartPlanRequest,
    PartPreviewRequest,
    PartRejectRequest,
    PartReviseRequest,
    PartUndoRequest,
    RestoreSnapshotRequest,
    SharedInterfaceUpdateRequest,
    ZoneAddRequest,
)
from app.services.pipeline.command_service import ProjectCommandService

router = APIRouter(prefix="/api/v2/projects/{project_id}", tags=["collaborative-pipeline"])


def _get_service() -> ProjectCommandService:
    return ProjectCommandService()


def _json_with_etag(payload: dict[str, Any], etag: str, status_code: int = 200) -> JSONResponse:
    return JSONResponse(content=payload, status_code=status_code, headers={"ETag": etag})


@router.get("/pipeline")
def get_pipeline(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().get_state(db, project_id, user_id)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/concept/draft")
def draft_concept(
    project_id: int,
    req: ConceptDraftRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().draft_concept(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/concept/approve")
def approve_concept(
    project_id: int,
    req: ConceptApproveRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().approve_concept(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/zones")
def add_pipeline_zone(
    project_id: int,
    req: ZoneAddRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().add_zone(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/preview")
def preview_part(
    project_id: int,
    req: PartPreviewRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _get_service().preview_part(db, project_id, user_id, req)


@router.post("/pipeline/parts/plan")
def plan_part(
    project_id: int,
    req: PartPlanRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().plan_part(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/execute")
def execute_part(
    project_id: int,
    req: PartExecuteRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().execute_part(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/approve")
def approve_part(
    project_id: int,
    req: PartApproveRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().approve_part(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/reject")
def reject_part(
    project_id: int,
    req: PartRejectRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().reject_part(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/revise")
def revise_part(
    project_id: int,
    req: PartReviseRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().revise_part(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/parts/undo")
def undo_part(
    project_id: int,
    req: PartUndoRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().undo_command(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/interfaces/update")
def update_interface(
    project_id: int,
    req: SharedInterfaceUpdateRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().update_shared_interface(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/final-release")
def finalize_release(
    project_id: int,
    req: FinalReleaseRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().finalize_release(db, project_id, user_id, req, if_match=if_match)
    return _json_with_etag(payload, etag)


@router.post("/pipeline/restore-snapshot")
def restore_snapshot(
    project_id: int,
    req: RestoreSnapshotRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    payload, etag = _get_service().restore_snapshot(db, project_id, user_id, req)
    return _json_with_etag(payload, etag)


def _serialize_event(ev: ProjectEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "project_id": ev.project_id,
        "sequence": ev.sequence,
        "event_type": ev.event_type,
        "revision_id": ev.revision_id,
        "etag": ev.etag,
        "actor_id": ev.actor_id,
        "zone_id": ev.zone_id,
        "studio_id": ev.studio_id,
        "part_id": ev.part_id,
        "payload": ev.payload_json or {},
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


@contextmanager
def _short_db_session(request: Request):
    """Yield a short-lived DB session closed immediately on exit (0 idle pooled connections during SSE)."""
    override = request.app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        sess = next(gen)
        try:
            yield sess
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
        return
    from app.db.session import SessionLocal
    sess = SessionLocal()
    try:
        yield sess
    finally:
        sess.close()


STUDIO_SSE_EVENT_TYPES: tuple[str, ...] = (
    "studio.draft_saved",
    "studio.published",
    "studio.approved",
    "studio.rejected",
    "studio.rolled_back",
    "clash.updated",
    "revalidation.started",
    "revalidation.completed",
    "revalidation.attention_required",
    "proposal.created",
    "lease.updated",
    "presence.updated",
)


async def _open_redis_pubsub(project_id: int):
    redis_url = (getattr(settings, "REDIS_URL", "") or "").strip()
    if not redis_url:
        return None, None
    try:
        import redis.asyncio as aioredis  # type: ignore[import-untyped]
    except Exception:
        return None, None
    try:
        client = aioredis.from_url(redis_url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
        pubsub = client.pubsub()
        await pubsub.subscribe(f"struvo:project_events:{project_id}")
        return client, pubsub
    except Exception:
        return None, None


@router.get("/events")
async def stream_project_events(
    project_id: int,
    request: Request,
    after_seq: int | None = Query(default=None, ge=0),
    once: bool = Query(default=False, description="Replay missed events once and close (for polling/tests)."),
    last_event_id: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    x_mock_user_id: int | None = Header(default=None),
):
    """SSE endpoint streaming ordered project_events with Redis Pub/Sub wakeup + 250ms DB fallback."""
    with _short_db_session(request) as init_db:
        uid_override = request.app.dependency_overrides.get(get_current_user_id)
        if uid_override is not None:
            user_id = int(uid_override())
        else:
            user_id = int(get_current_user_id(authorization=authorization, x_mock_user_id=x_mock_user_id, db=init_db))
        require_project_access(init_db, project_id, user_id, min_role="viewer")

    cursor = 0
    if after_seq is not None:
        cursor = int(after_seq)
    elif last_event_id is not None:
        try:
            cursor = max(0, int(str(last_event_id).strip()))
        except ValueError:
            cursor = 0

    keepalive_interval_s = 15.0
    recheck_interval_s = 30.0
    poll_interval_s = 0.25

    async def event_generator():
        nonlocal cursor
        last_keepalive = time.monotonic()
        last_recheck = time.monotonic()
        redis_client, pubsub = (None, None) if once else await _open_redis_pubsub(project_id)
        try:
            while True:
                now_m = time.monotonic()
                need_recheck = (not once) and (now_m - last_recheck >= recheck_interval_s)
                revoked = False
                serialized: list[tuple[int, str, dict[str, Any]]] = []
                with _short_db_session(request) as poll_db:
                    if need_recheck:
                        try:
                            require_project_access(poll_db, project_id, user_id, min_role="viewer")
                        except HTTPException:
                            revoked = True
                        last_recheck = now_m
                    if not revoked:
                        rows = (
                            poll_db.query(ProjectEvent)
                            .filter(ProjectEvent.project_id == project_id, ProjectEvent.sequence > cursor)
                            .order_by(ProjectEvent.sequence.asc())
                            .limit(200)
                            .all()
                        )
                        serialized = [(ev.sequence, ev.event_type, _serialize_event(ev)) for ev in rows]

                if revoked:
                    yield f"event: access.revoked\ndata: {json.dumps({'project_id': project_id, 'reason': 'membership_revoked'})}\n\n"
                    break

                for seq, ev_type, payload in serialized:
                    cursor = seq
                    data = json.dumps(payload, separators=(",", ":"), default=str)
                    yield f"id: {seq}\nevent: {ev_type}\ndata: {data}\n\n"
                    last_keepalive = time.monotonic()
                if once:
                    break
                if await request.is_disconnected():
                    break
                if time.monotonic() - last_keepalive >= keepalive_interval_s:
                    yield ": keepalive\n\n"
                    last_keepalive = time.monotonic()
                if pubsub is not None:
                    try:
                        await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
                    except Exception:
                        await asyncio.sleep(poll_interval_s)
                else:
                    await asyncio.sleep(poll_interval_s)
        finally:
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(f"struvo:project_events:{project_id}")
                    await pubsub.close()
                except Exception:
                    pass
            if redis_client is not None:
                try:
                    await redis_client.aclose()
                except Exception:
                    try:
                        await redis_client.close()
                    except Exception:
                        pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
