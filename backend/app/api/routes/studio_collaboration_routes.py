"""Four-Studio Federated BIM Collaboration Routes (/api/v2/projects/{project_id}/studios/*)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user_id
from app.db.session import get_db
from app.domain.studio_collaboration import (
    ModelDiffResponse,
    ModelLeaseRequest,
    ModelLeaseResponse,
    StudioApprovalRequest,
    StudioDraftSaveRequest,
    StudioOverviewResponse,
    StudioPresenceHeartbeatRequest,
    StudioPresenceItem,
    StudioPublishHistoryItem,
    StudioPublishRequest,
    StudioPullRequest,
    StudioRejectRequest,
    StudioRollbackRequest,
    StudioWorkingStateResponse,
)
from app.services.governance.models import StudioLiteral
from app.services.studios.federated_bim_service import FederatedBimService

router = APIRouter(
    prefix="/api/v2/projects/{project_id}/studios",
    tags=["studio-collaboration"],
)


def _svc() -> FederatedBimService:
    return FederatedBimService()


# ==============================================================================
# Project-Wide Static Routes (declared before /{studio_id}/... routes)
# ==============================================================================


@router.get("/overview", response_model=StudioOverviewResponse)
def get_studios_overview(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioOverviewResponse:
    return _svc().get_overview(db, project_id, user_id)


@router.get("/revisions/diff", response_model=ModelDiffResponse)
def diff_federated_revisions(
    project_id: int,
    from_rev: int | None = Query(default=None, gt=0),
    to_rev: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> ModelDiffResponse:
    return _svc().compare_models(
        db,
        project_id,
        user_id,
        studio_id=None,
        from_rev=from_rev,
        to_rev=to_rev,
        compare_draft=False,
    )


@router.post("/presence/heartbeat", response_model=list[StudioPresenceItem])
def presence_heartbeat(
    project_id: int,
    req: StudioPresenceHeartbeatRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> list[StudioPresenceItem]:
    return _svc().heartbeat_presence(db, project_id, req, user_id)


@router.get("/presence", response_model=list[StudioPresenceItem])
def list_studio_presence(
    project_id: int,
    studio_id: StudioLiteral | None = Query(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> list[StudioPresenceItem]:
    return _svc().list_presence(db, project_id, user_id, studio_id=studio_id)


@router.post("/leases/acquire", response_model=ModelLeaseResponse)
def acquire_element_lease(
    project_id: int,
    req: ModelLeaseRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> ModelLeaseResponse:
    return _svc().acquire_lease(db, project_id, req, user_id)


@router.post("/leases/release", response_model=ModelLeaseResponse)
def release_element_lease(
    project_id: int,
    req: ModelLeaseRequest,
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> ModelLeaseResponse:
    return _svc().release_lease(db, project_id, req, user_id, force=force)


# ==============================================================================
# Per-Studio Routes
# ==============================================================================


@router.get("/{studio_id}/working-model", response_model=StudioWorkingStateResponse)
def get_studio_working_model(
    project_id: int,
    studio_id: StudioLiteral,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().get_working_state(db, project_id, studio_id, user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.put("/{studio_id}/draft", response_model=StudioWorkingStateResponse)
def save_studio_draft(
    project_id: int,
    studio_id: StudioLiteral,
    req: StudioDraftSaveRequest,
    response: Response,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().save_draft(db, project_id, studio_id, req, if_match=if_match, user_id=user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.post("/{studio_id}/publish", response_model=StudioWorkingStateResponse)
def publish_studio_working_model(
    project_id: int,
    studio_id: StudioLiteral,
    response: Response,
    req: StudioPublishRequest = Body(default_factory=StudioPublishRequest),
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().publish_studio(db, project_id, studio_id, req, if_match=if_match, user_id=user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.post("/{studio_id}/pull", response_model=StudioWorkingStateResponse)
def pull_studio_upstream(
    project_id: int,
    studio_id: StudioLiteral,
    response: Response,
    req: StudioPullRequest = Body(default_factory=StudioPullRequest),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().pull_federated_updates(db, project_id, studio_id, req, user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.get("/{studio_id}/compare", response_model=ModelDiffResponse)
def compare_studio_models(
    project_id: int,
    studio_id: StudioLiteral,
    from_rev: int | None = Query(default=None, gt=0),
    to_rev: int | None = Query(default=None, gt=0),
    compare_draft: bool = Query(default=False),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> ModelDiffResponse:
    return _svc().compare_models(
        db,
        project_id,
        user_id,
        studio_id=studio_id,
        from_rev=from_rev,
        to_rev=to_rev,
        compare_draft=compare_draft,
    )


@router.post("/{studio_id}/approve", response_model=StudioWorkingStateResponse)
def approve_studio_slice(
    project_id: int,
    studio_id: StudioLiteral,
    response: Response,
    req: StudioApprovalRequest = Body(default_factory=StudioApprovalRequest),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().approve_studio(db, project_id, studio_id, req, user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.post("/{studio_id}/reject", response_model=StudioWorkingStateResponse)
def reject_studio_slice(
    project_id: int,
    studio_id: StudioLiteral,
    req: StudioRejectRequest,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().reject_studio(db, project_id, studio_id, req, user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.post("/{studio_id}/rollback", response_model=StudioWorkingStateResponse)
def rollback_studio_slice(
    project_id: int,
    studio_id: StudioLiteral,
    req: StudioRollbackRequest,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().rollback_studio(db, project_id, studio_id, req, user_id)
    response.headers["ETag"] = state.working_etag
    return state


@router.get("/{studio_id}/history", response_model=list[StudioPublishHistoryItem])
def get_studio_history(
    project_id: int,
    studio_id: StudioLiteral,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> list[StudioPublishHistoryItem]:
    return _svc().get_history(db, project_id, studio_id, user_id, limit=limit)


@router.post("/{studio_id}/proposals/{proposal_id}/apply", response_model=StudioWorkingStateResponse)
def apply_ai_proposal_to_draft(
    project_id: int,
    studio_id: StudioLiteral,
    proposal_id: str,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().apply_proposal_to_draft(db, project_id, studio_id, proposal_id, user_id)
    response.headers["ETag"] = state.working_etag
    return state


class StudioSync3dTo2dRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    components: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/{studio_id}/sync-3d-to-2d")
def sync_studio_3d_to_2d(
    project_id: int,
    studio_id: StudioLiteral,
    req: StudioSync3dTo2dRequest,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> dict[str, Any]:
    res = _svc().sync_3d_to_2d(db, project_id, studio_id, req.components, user_id)
    if res.get("cad_etag"):
        response.headers["ETag"] = str(res["cad_etag"])
    return res


@router.post("/{studio_id}/proposals/{proposal_id}/dismiss", response_model=StudioWorkingStateResponse)
def dismiss_ai_proposal(
    project_id: int,
    studio_id: StudioLiteral,
    proposal_id: str,
    response: Response,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> StudioWorkingStateResponse:
    state = _svc().dismiss_proposal(db, project_id, studio_id, proposal_id, user_id)
    response.headers["ETag"] = state.working_etag
    return state
