"""API routes for Allowlisted Standards Lookup, Impact Assessment & Status."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.project_access import require_project_capability
from app.core.security import get_current_user_id
from app.db.models import ReferenceSourceRecord
from app.db.session import get_db
from app.services.governance.models import StrictModel, StudioLiteral
from app.services.governance.standards_impact import (
    CURRENT_SOLVER_VERSION,
    StandardCandidateInput,
    StandardsImpactAssessmentResult,
    assess_standards_impact,
)
from app.services.governance.standards_lookup import (
    StandardLookupQuery,
    StandardsLookupSecurityError,
    StandardsNetworkError,
    StandardsSanitizationError,
    lookup_standard,
)

router = APIRouter(prefix="/api/projects/{project_id}/standards", tags=["standards"])

SIGNOFF_NON_TRANSFER_WARNING = "Existing PE/SE sign-off does not transfer"


class StandardsImpactAssessRequest(StrictModel):
    revision_id: int | None = Field(default=None, gt=0)
    code_ids: list[str] | None = Field(default=None, max_length=100)
    candidates: list[StandardCandidateInput] | None = Field(default=None, max_length=100)
    studio_id: StudioLiteral | None = None
    stage_draft: bool = True
    offline_only: bool | None = None
    assessment_date: str | None = Field(default=None, max_length=32)
    current_solver_version: str = Field(default=CURRENT_SOLVER_VERSION, min_length=1, max_length=64)


def _serialize_assessment(res: StandardsImpactAssessmentResult) -> dict[str, Any]:
    return {
        "projectId": res.project_id,
        "revisionId": res.revision_id,
        "jurisdiction": res.jurisdiction,
        "currentSolverVersion": res.current_solver_version,
        "savedSolverVersion": res.saved_solver_version,
        "items": [item.model_dump(mode="json", by_alias=True) for item in res.items],
        "signoffTransferred": False,
        "signoffWarning": SIGNOFF_NON_TRANSFER_WARNING,
        "priorSignoffPresent": res.prior_signoff_present,
        "priorSignoffInvalidated": res.prior_signoff_invalidated,
        "complianceClaimBlocked": res.compliance_claim_blocked,
        "blockedClauses": list(res.blocked_clauses),
        "advisoryNotices": list(res.advisory_notices),
        "unresolvedQuestions": list(res.unresolved_questions),
        "stagedDraftId": res.staged_draft_id,
        "stagedDraft": res.staged_draft,
        "evidenceIds": list(res.evidence_ids),
    }


@router.post("/lookup")
def lookup_project_standard(
    project_id: int,
    payload: StandardLookupQuery,
    offline_only: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> dict[str, Any]:
    require_project_capability(db, project_id, user_id, "project:read")
    try:
        result = lookup_standard(db, payload, offline_only=offline_only)
    except StandardsLookupSecurityError as exc:
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": str(exc)}) from exc
    except StandardsSanitizationError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc
    return result.model_dump(mode="json")


@router.post("/assess-impact")
def assess_project_standards_impact(
    project_id: int,
    payload: StandardsImpactAssessRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> dict[str, Any]:
    capability = "draft:create_or_edit" if payload.stage_draft else "project:read"
    require_project_capability(db, project_id, user_id, capability, studio_id=payload.studio_id)
    try:
        result = assess_standards_impact(
            db,
            project_id=project_id,
            revision_id=payload.revision_id,
            candidates=payload.candidates,
            code_ids=payload.code_ids,
            current_solver_version=payload.current_solver_version,
            assessment_date=payload.assessment_date,
            actor_id=user_id,
            studio_id=payload.studio_id,
            stage_draft=payload.stage_draft,
            offline_only=payload.offline_only,
        )
        db.commit()
    except StandardsLookupSecurityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": str(exc)}) from exc
    except StandardsSanitizationError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc
    return _serialize_assessment(result)


@router.get("/status")
def get_project_standards_status(
    project_id: int,
    revision_id: int | None = Query(default=None, gt=0),
    offline_only: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> dict[str, Any]:
    require_project_capability(db, project_id, user_id, "project:read")
    eff_offline = True if offline_only is None else bool(offline_only)
    live_fallback_reason: str | None = None
    try:
        result = assess_standards_impact(
            db,
            project_id=project_id,
            revision_id=revision_id,
            stage_draft=False,
            record_evidence=False,
            emit_events=False,
            offline_only=eff_offline,
        )
    except (StandardsLookupSecurityError, StandardsNetworkError) as exc:
        if offline_only is True:
            raise HTTPException(
                status_code=400 if isinstance(exc, StandardsLookupSecurityError) else 503,
                detail={"code": getattr(exc, "code", "STANDARDS_UNAVAILABLE"), "message": str(exc)},
            ) from exc
        live_fallback_reason = str(exc)
        result = assess_standards_impact(
            db,
            project_id=project_id,
            revision_id=revision_id,
            stage_draft=False,
            record_evidence=False,
            emit_events=False,
            offline_only=True,
        )
    cached_rows = (
        db.query(ReferenceSourceRecord)
        .order_by(ReferenceSourceRecord.retrieved_at.desc())
        .limit(50)
        .all()
    )
    out = _serialize_assessment(result)
    if live_fallback_reason is not None:
        out["advisoryNotices"] = [*out.get("advisoryNotices", []), f"Live standards check unavailable ({live_fallback_reason}); showing cached/offline status."]
        out["liveFetchFallbackReason"] = live_fallback_reason
    out["offlineOnly"] = eff_offline
    out["cacheTtlSeconds"] = int(getattr(settings, "STANDARDS_CACHE_TTL_SECONDS", 86400))
    out["cachedRecordCount"] = len(cached_rows)
    out["cachedSources"] = [
        {
            "id": r.id,
            "sourceKey": r.source_key,
            "publisher": r.publisher,
            "domain": r.domain,
            "jurisdiction": r.jurisdiction,
            "standardName": r.standard_name,
            "edition": r.edition,
            "amendment": r.amendment,
            "localAdoptionStatus": r.local_adoption_status,
            "accessRights": r.access_rights,
            "status": r.status,
            "contentSha256": r.content_sha256,
            "supersededById": r.superseded_by_id,
        }
        for r in cached_rows
    ]
    return out
