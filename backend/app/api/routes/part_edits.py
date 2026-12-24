"""API routes for 3-scope part-level editing, draft-isolated staging, undo, and override locks."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.security import get_current_user_id
from app.db.session import get_db
from app.services.design.part_edit_service import (
    OverrideLockRequest,
    PartEditPreviewRequest,
    PartEditService,
    PartEditStageRequest,
    PartEditUndoRequest,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["part-edits"])
_service = PartEditService()


@router.post("/part-edits/preview-scope")
def preview_part_edit_scope(
    project_id: int,
    payload: PartEditPreviewRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.preview_scope(db, project_id, user_id, payload)


@router.post("/part-edits/stage")
def stage_part_edits(
    project_id: int,
    payload: PartEditStageRequest,
    if_match: str | None = Header(default=None, alias="If-Match"),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.stage_part_edits(db, project_id, user_id, payload, if_match=if_match)


@router.post("/part-edits/undo")
def undo_part_edit(
    project_id: int,
    payload: PartEditUndoRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.undo_part_edit(db, project_id, user_id, payload)


@router.patch("/occurrences/{occurrence_id}/override-lock")
def toggle_occurrence_override_lock(
    project_id: int,
    occurrence_id: str,
    payload: OverrideLockRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    return _service.toggle_occurrence_override_lock(db, project_id, user_id, occurrence_id, payload)
