from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.project_access import require_project_access
from app.core.project_catalog import asset_supports_generation
from app.core.generator_capabilities import GENERATOR_CAPABILITY_MATRIX, REGISTRY_GENERATION_CONTRACTS
from app.core.security import get_current_user, get_current_user_id
from app.db.models import DesignScenario, User
from app.db.session import get_db
from app.domain.routing_errors import MissingGeometryOrCrsError
from app.domain.structure_intent import StructureGenerationIntent
from app.services import jobs
from app.services.design.scenario_summary import (
    build_scenario_detail,
    build_scenario_summary,
    compare_scenarios,
)
from app.services.audit import log_audit_event
from app.services.rate_limit import enforce_rate_limit
from app.services.usage import enforce_usage_limit, record_usage_event
from app.services.design.unified_router import UnifiedStructureRouter, intent_from_legacy_parameters

router = APIRouter(prefix="/api/projects/{project_id}", tags=["design"])


class GenerateRequest(BaseModel):
    scenario_name: str = "Scenario 1"
    parameters: dict[str, Any] = {}
    generation_mode: str = "balanced"  # fast_preview | balanced | high_detail
    intent: StructureGenerationIntent | None = None


@router.get("/design/capabilities")
def list_generation_capabilities(project_id: int, db: Session = Depends(get_db),
                                user_id: int = Depends(get_current_user_id)):
    require_project_access(db, project_id, user_id, min_role="viewer")
    entries = []
    for contract in REGISTRY_GENERATION_CONTRACTS.values():
        if not contract.capability_ids:
            continue
        cap = GENERATOR_CAPABILITY_MATRIX[contract.capability_ids[0]]
        entries.append({**asdict(contract), "structure_form": cap.structure_form,
                        "fidelity_tier": cap.fidelity_tier, "requires_alignment": cap.requires_alignment,
                        "dimension_bounds": {name: asdict(bound) for name, bound in cap.dimension_bounds.items()}})
    return {"entries": entries}


class CompareScenariosRequest(BaseModel):
    scenario_ids: list[int] = Field(min_length=2, max_length=4)


class ManualScenarioRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post('/scenarios', status_code=201)
def create_manual_scenario(project_id: int, payload: ManualScenarioRequest,
                          request: Request, db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Create a blank conceptual editing context, never a calculation/job.

    The empty geometry is a draft starter, not a saved model revision. The
    existing explicit model Save route is still the only revision publisher.
    """
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, 'Enter a scenario name')
    enforce_usage_limit(db, user, 'scenario.created', project_id=project.id, request=request)
    scenario = DesignScenario(project_id=project.id, name=name, status='draft',
        input_parameters_json={}, assumptions_json=['Conceptual geometry only; no engineering analysis performed.'],
        design_output_json={'geometry_spec': {'objects': []}, 'source': 'manual_scenario'})
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    record_usage_event(db, user_id=user.id, event_type='scenario.created', project_id=project.id)
    return {'id': scenario.id, 'project_id': project.id, 'name': scenario.name,
            'status': scenario.status, 'model_saved': False, 'calculation_performed': False}


@router.post("/design/generate")
async def generate_design(
    project_id: int,
    payload: GenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    if any(key.startswith("approved_building") or key == "building_spec" for key in payload.parameters):
        raise HTTPException(422, "Use the building plan approval endpoint to build an AI specification.")
    if payload.intent is not None:
        if payload.parameters:
            raise HTTPException(422, "Put canonical generation inputs in the intent object.")
        if payload.intent.execution_mode != "brief_only":
            enforce_rate_limit("generation.start", user_id=user.id, request=request)
        return await run_in_threadpool(UnifiedStructureRouter().dispatch, db, project, user.id,
                                       payload.intent, request, scenario_name=payload.scenario_name)
    explicit_unified = any(
        k in payload.parameters
        for k in (
            "master_registry_id", "registry_id", "asset_catalog_id", "capability_id",
            "structure_form", "archetype", "design_spec", "dimensions",
            "design_basis", "idempotency_key",
        )
    )
    if not asset_supports_generation(project.project_type) and not explicit_unified:
        raise HTTPException(422, "This asset is a site reference; engineering generation is not supported.")
    mode = payload.generation_mode if payload.generation_mode in (
        "fast_preview",
        "balanced",
        "high_detail",
    ) else "balanced"

    enforce_rate_limit("generation.start", user_id=user.id, request=request)
    enforce_usage_limit(db, user, "scenario.created", project_id=project.id, request=request)
    enforce_usage_limit(db, user, "generation.started", project_id=project.id, request=request)

    legacy_intent = intent_from_legacy_parameters(
        project.project_type,
        payload.parameters,
        generation_mode=mode,
        execution_mode="async_job",
    )
    has_site_geometry = bool(
        project.alignment_geojson
        or project.boundary_geojson
        or (project.center_lat is not None and project.center_lng is not None)
        or (project.origin_lat is not None and project.origin_lng is not None)
    )
    try:
        return await run_in_threadpool(
            UnifiedStructureRouter().dispatch,
            db,
            project,
            user.id,
            legacy_intent,
            request,
            scenario_name=payload.scenario_name,
        )
    except MissingGeometryOrCrsError:
        if has_site_geometry or explicit_unified:
            raise

    scenario = DesignScenario(
        project_id=project.id,
        name=payload.scenario_name,
        input_parameters_json={**payload.parameters, "generation_mode": mode},
        status="running",
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    scenario_id = scenario.id
    record_usage_event(
        db,
        user_id=user.id,
        event_type="scenario.created",
        project_id=project.id,
        metadata={"scenario_id": scenario_id},
    )

    job_id = jobs.submit_design_generation(
        project_id=project_id,
        scenario_id=scenario_id,
        mode=mode,
        user_id=user.id,
    )
    record_usage_event(
        db,
        user_id=user.id,
        event_type="generation.started",
        project_id=project_id,
        metadata={"scenario_id": scenario_id, "job_id": job_id, "generation_mode": mode},
    )
    log_audit_event(
        db,
        user_id=user.id,
        action="generation.started",
        entity_type="job",
        entity_id=job_id,
        project_id=project_id,
        metadata={"scenario_id": scenario_id, "generation_mode": mode},
        request=request,
    )
    return {"job_id": job_id, "scenario_id": scenario_id, "status": "queued", "generation_mode": mode}


@router.get("/scenarios")
def list_scenarios(
    project_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    scenarios = (
        db.query(DesignScenario)
        .filter(DesignScenario.project_id == project_id)
        .order_by(DesignScenario.created_at.desc())
        .all()
    )
    summaries = [build_scenario_summary(db, s, project) for s in scenarios]
    return {"summaries": summaries, "scenarios": summaries}


@router.get("/scenarios/{scenario_id}")
def get_scenario_detail(
    project_id: int,
    scenario_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    scenario = db.get(DesignScenario, scenario_id)
    if scenario is None or scenario.project_id != project_id:
        raise HTTPException(404, "Scenario not found")
    return build_scenario_detail(db, scenario, project)


@router.post("/scenarios/compare")
def compare_project_scenarios(
    project_id: int,
    payload: CompareScenariosRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    return compare_scenarios(db, project, payload.scenario_ids)


@router.put("/scenarios/{scenario_id}/assumptions")
def update_assumptions(
    project_id: int,
    scenario_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="editor")
    scenario = db.get(DesignScenario, scenario_id)
    if scenario is None or scenario.project_id != project_id:
        raise HTTPException(404, "Scenario not found")
    assumptions = payload.get("assumptions")
    if not isinstance(assumptions, list):
        raise HTTPException(422, "Body must contain 'assumptions' list")
    scenario.assumptions_json = assumptions
    if scenario.design_output_json:
        design = dict(scenario.design_output_json)
        design["assumptions"] = assumptions
        scenario.design_output_json = design
    db.commit()
    return {"ok": True, "assumptions": assumptions}
