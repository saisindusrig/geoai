import re

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user_id
from app.db.models import StructureGeneration
from app.db.session import get_db
from app.services import jobs
from app.services.audit import log_audit_event

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _owned_unified_job(db, job_id, user_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        return None
    row = db.scalar(select(StructureGeneration).where(StructureGeneration.job_id == job_id))
    if row and row.owner_id != user_id:
        raise HTTPException(404, "Job not found")
    return row


@router.get("/{job_id}")
def job_status(job_id: str, user_id: int = Depends(get_current_user_id), db: Session = Depends(get_db)):
    row = _owned_unified_job(db, job_id, user_id)
    if row is not None:
        from app.services.design.finalization_pipeline import unified_job_status

        return unified_job_status(row, jobs.public_status(job_id))
    if not jobs.user_can_access_job(job_id, user_id):
        raise HTTPException(404, "Job not found")
    status = jobs.public_status(job_id)
    if status is None:
        raise HTTPException(404, "Job not found")
    return status


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, request: Request, user_id: int = Depends(get_current_user_id), db: Session = Depends(get_db)):
    row = _owned_unified_job(db, job_id, user_id)
    if row is not None:
        from app.services.design.finalization_pipeline import cancel_unified_generation

        status = cancel_unified_generation(db, row)
        if status["status"] == "cancelled":
            jobs.cancel_job(job_id)
            log_audit_event(
                db,
                user_id=user_id,
                action="generation.cancelled",
                entity_type="job",
                entity_id=job_id,
                project_id=row.project_id,
                metadata={"scenario_id": row.scenario_id},
                request=request,
            )
        return status
    if not jobs.user_can_access_job(job_id, user_id):
        raise HTTPException(404, "Job not found")
    job_meta = jobs.get_status(job_id) or {}
    status = jobs.cancel_job(job_id)
    if status is None:
        raise HTTPException(404, "Job not found")
    log_audit_event(
        db,
        user_id=user_id,
        action="generation.cancelled",
        entity_type="job",
        entity_id=job_id,
        project_id=job_meta.get("project_id"),
        metadata={"failed_stage": status.get("failed_stage")},
        request=request,
    )
    return status
