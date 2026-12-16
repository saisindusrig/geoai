"""Public, hackathon-focused API for the StruvoCivil concept studio."""

from fastapi import APIRouter, Depends, HTTPException, Request
from app.core.security import get_current_user_id, get_current_user
from app.db.session import get_db
from app.services.ai.provider import AssistantProviderError
from pydantic import BaseModel, Field

from app.services.ai.civicspan import (
    BridgePlan,
    BridgeSpec,
    ConstructionPlan,
    ConstructionSpec,
    ConstructionType,
    SiteContext,
    plan_bridge,
    plan_construction,
)

router = APIRouter(prefix="/api/geoai", tags=["geoai"])


class BridgePlanRequest(BaseModel):
    prompt: str = Field(min_length=8, max_length=1200)
    cloud: bool = Field(default=False, strict=True)
    site: SiteContext
    current_spec: BridgeSpec | None = None


class ConstructionPlanRequest(BaseModel):
    project_type: ConstructionType
    request: str = Field(min_length=8, max_length=1200)
    cloud: bool = Field(default=False, strict=True)
    site: SiteContext
    current_spec: ConstructionSpec | None = None


def _owner(cloud, request, db):
    if not cloud:
        return None
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer ") or not auth[7:].strip():
        raise HTTPException(401, "Sign in to use cloud planning.")
    actor = get_current_user_id(authorization=auth, x_mock_user_id=None, db=db)
    return get_current_user(actor, db).id


@router.post("/plan", response_model=BridgePlan)
async def create_or_modify_bridge(payload: BridgePlanRequest, request: Request, db=Depends(get_db)):
    try:
        plan, provider = await plan_bridge(payload.prompt, payload.site, payload.current_spec, owner=_owner(payload.cloud, request, db))
        plan.warnings.append(f"Planner: {provider}. Conceptual visualization only; not engineering advice.")
        return plan
    except HTTPException:
        raise
    except AssistantProviderError as exc:
        denied = exc.code in ("BUDGET_REQUIRED", "CLOUD_DISABLED", "MODEL_PRICE_REQUIRED")
        raise HTTPException(403 if denied else 503, {"code":exc.code, "message":"Cloud planning unavailable."}) from exc
    except Exception as exc:
        raise HTTPException(502, "The AI planner could not create a safe bridge specification.") from exc


@router.post("/concept", response_model=ConstructionPlan)
async def create_or_modify_construction_concept(payload: ConstructionPlanRequest, request: Request, db=Depends(get_db)):
    try:
        plan, provider = await plan_construction(
            payload.project_type, payload.request, payload.site, payload.current_spec, owner=_owner(payload.cloud, request, db)
        )
        plan.warnings.append(f"Planner: {provider}. Conceptual visualization only; not engineering advice.")
        return plan
    except HTTPException:
        raise
    except AssistantProviderError as exc:
        denied = exc.code in ("BUDGET_REQUIRED", "CLOUD_DISABLED", "MODEL_PRICE_REQUIRED")
        raise HTTPException(403 if denied else 503, {"code":exc.code, "message":"Cloud planning unavailable."}) from exc
    except Exception as exc:
        raise HTTPException(502, "The AI planner could not create a safe construction concept.") from exc
