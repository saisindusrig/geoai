"""Versioned editable-model API used by the professional 3D workspace."""

from __future__ import annotations

from typing import Any
from copy import deepcopy

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from app.domain.specialist_preview import SpecialistSaveBinding
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import get_current_user, get_current_user_id
from app.db.models import DesignScenario, GeneratedFile, ModelRevision, QuantityEstimate, User, ModelPlacement, EngineeringAnalysis, EngineeringAuditEvent
from app.db.session import get_db
from app.services.design.editable_model import (
    apply_component_patch,
    build_ai_edit_preview,
    calculate_revision_impact,
    document_to_geometry_spec,
    offload_zone_blobs,
    rehydrate_zone_blobs,
    validate_document,
)
from app.services.exports.gltf_export import generate_glb
from app.services.storage import save_file
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.structural_layout import validate_layout

router = APIRouter(
    prefix="/api/projects/{project_id}/scenarios/{scenario_id}/model-revisions",
    tags=["model-revisions"],
)


class RevisionCreate(BaseModel):
    base_revision_id: int | None = None
    document: dict[str, Any]
    source: str = Field(default="manual_edit", pattern="^(manual_edit|ai_edit|ai_generate|import)$")
    prompt: str | None = Field(default=None, max_length=4000)
    specialist_preview: SpecialistSaveBinding | None = None


class AiEditRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=4000)


def _scenario(db: Session, project_id: int, scenario_id: int) -> DesignScenario:
    scenario = db.get(DesignScenario, scenario_id)
    if scenario is None or scenario.project_id != project_id:
        raise HTTPException(404, "Scenario not found")
    return scenario


def _latest(db: Session, scenario_id: int) -> ModelRevision | None:
    return (
        db.query(ModelRevision)
        .filter(ModelRevision.design_scenario_id == scenario_id)
        .order_by(ModelRevision.revision_number.desc())
        .first()
    )


def revision_out(revision: ModelRevision, *, include_document: bool = True, db: Session | None = None) -> dict[str, Any]:
    result = {
        "id": revision.id,
        "project_id": revision.project_id,
        "scenario_id": revision.design_scenario_id,
        "revision_number": revision.revision_number,
        "source": revision.source,
        "prompt": revision.prompt,
        "user_id": revision.user_id,
        "created_at": revision.created_at,
    }
    if include_document:
        doc = revision.document_json
        if isinstance(doc, dict) and db is not None and doc.get("zone_blobs"):
            doc = rehydrate_zone_blobs(db, revision.project_id, revision.id, doc)
        if isinstance(doc, dict) and (doc.get("project_id") is None or doc.get("scenario_id") is None or doc.get("schema_version") is None):
            doc = dict(doc)
            if doc.get("schema_version") is None:
                doc["schema_version"] = 1
            if doc.get("project_id") is None:
                doc["project_id"] = revision.project_id
            if doc.get("scenario_id") is None:
                doc["scenario_id"] = revision.design_scenario_id
        result["document"] = doc
    return result


@router.get("")
def list_revisions(
    project_id: int,
    scenario_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="viewer")
    _scenario(db, project_id, scenario_id)
    revisions = (
        db.query(ModelRevision)
        .filter(ModelRevision.design_scenario_id == scenario_id)
        .order_by(ModelRevision.revision_number.desc())
        .all()
    )
    return {"revisions": [revision_out(item, include_document=False) for item in revisions]}


@router.get("/latest")
def latest_revision(
    project_id: int,
    scenario_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="viewer")
    _scenario(db, project_id, scenario_id)
    revision = _latest(db, scenario_id)
    if revision is None:
        raise HTTPException(404, "No editable model revision exists for this scenario")
    return revision_out(revision, db=db)


@router.post("")
def save_revision(
    project_id: int,
    scenario_id: int,
    payload: RevisionCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if_match = request.headers.get("if-match") if (request is not None and "headers" in getattr(request, "scope", {})) else None
    return persist_revision(project_id, scenario_id, payload, db, user, if_match=if_match)


def persist_revision(
    project_id,
    scenario_id,
    payload,
    db,
    user,
    *,
    commit=True,
    lineage_updates=None,
    cad_publication=False,
    publication=None,
    after_flush_doc_updater=None,
    if_match=None,
):
    from app.core.project_access import require_project_access
    from app.services.pipeline.command_service import ProjectCommandService
    from app.services.private_publication import generated_enabled, document_digest, reserve_generated, finish_generated
    from app.services.assistant.storage import lock_project
    lock_project(db, project_id)
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    scenario = _scenario(db, project_id, scenario_id)
    latest = _latest(db, scenario_id)
    latest_id = latest.id if latest else None
    if payload.base_revision_id != latest_id:
        raise HTTPException(
            409,
            detail={
                "message": "The model changed after this editor was opened. Reload the latest revision before saving.",
                "latest_revision_id": latest_id,
            },
        )
    private_store = None
    if generated_enabled():
        # Outer-transaction callers need an explicit post-commit publication
        # coordinator; never commit their transaction implicitly.
        if not commit:
            from app.services.private_publication import PostCommitPublication
            if not isinstance(publication,PostCommitPublication):raise HTTPException(503,'Protected generated publication requires a qualified post-commit coordinator')
            publication.validate(db,user.id,project_id)
        else:
            if publication is not None:raise HTTPException(503,'Outer publication coordinator cannot be used with implicit commit')
            from app.api.routes.files import private_store as make_store
            private_store=make_store()
    if isinstance(payload.document, dict) and payload.document.get("zone_blobs") and latest is not None:
        payload.document = rehydrate_zone_blobs(db, project_id, latest.id, payload.document)
    verified_specialist = None
    if payload.specialist_preview is not None:
        from app.services.assistant.draft_preview import verify_candidate_save
        verified_specialist=verify_candidate_save(db,project_id,scenario_id,payload.specialist_preview,payload.document,payload.base_revision_id)
    errors = validate_document(
        payload.document,
        project_id=project_id,
        scenario_id=scenario_id,
        project_type=project.project_type,
    )
    if errors:
        raise HTTPException(422, detail={"message": "Model validation failed", "errors": errors})
    has_cad = any(c.get("geometry", {}).get("kind") == "cad_mesh" for c in payload.document["components"])
    if has_cad or latest and any(c.get("geometry", {}).get("kind") == "cad_mesh" for c in latest.document_json.get("components", [])):
        from app.experimental.cad_revision import validate_references
        validate_references(db, project_id=project_id, user_id=user.id, document=payload.document, base=latest, publication=cad_publication)
    layout_validation = validate_layout(payload.document)
    from app.api.routes.drawing_cad import validate_save
    validate_save(project_id, latest, payload.document, db, user.id)
    if not layout_validation["passed"]:
        raise HTTPException(422, detail={"message": "Structural layout rule validation failed", "violations": layout_validation["violations"]})
    has_conceptual_platform = (
        payload.source == "manual_edit"
        and bool((payload.document.get("generator_parameters") or {}).get("platform_attachments"))
    )
    has_supervised_primitive = (
        payload.source in ("manual_edit", "ai_edit")
        and any(
            isinstance(c, dict)
            and isinstance(c.get("metadata"), dict)
            and c["metadata"].get("source") == "assistant_supervised_primitive"
            and c["metadata"].get("engineering") == "UNVERIFIED_GEOMETRY_ONLY"
            and (c.get("quantity") or {}).get("included") is False
            for c in payload.document.get("components", [])
        )
    )
    exempt_legacy_component_ids: set[str] = set()
    if (
        (payload.source == "manual_edit" or (payload.source == "ai_edit" and has_supervised_primitive))
        and latest is not None
        and isinstance(latest.document_json, dict)
    ):
        import json as _json

        prev_by_id: dict[str, str] = {}
        for prev_comp in latest.document_json.get("components", []) or []:
            if isinstance(prev_comp, dict) and prev_comp.get("id"):
                prev_by_id[str(prev_comp["id"])] = _json.dumps(
                    prev_comp, sort_keys=True, separators=(",", ":"), default=str
                )
        for cand_comp in payload.document.get("components", []) or []:
            if (
                isinstance(cand_comp, dict)
                and cand_comp.get("id")
                and "identity" not in cand_comp
                and "catalog_id" not in cand_comp
            ):
                cid = str(cand_comp["id"])
                cand_canon = _json.dumps(cand_comp, sort_keys=True, separators=(",", ":"), default=str)
                if prev_by_id.get(cid) == cand_canon:
                    exempt_legacy_component_ids.add(cid)

    doc_meta = payload.document.get("metadata") if isinstance(payload.document.get("metadata"), dict) else {}
    is_stage1_conceptual = any(
        doc_meta.get(k)
        for k in ("ai3dProposalVersionId", "buildingProposalVersionId", "buildingPatchProposalVersionId")
    )
    bim_qa = evaluate_pre_save_bim_qa(
        payload.document,
        strict_catalog_identity=True,
        check_connectivity=(
            payload.source != "manual_edit"
            and not has_cad
            and not has_conceptual_platform
            and not is_stage1_conceptual
            and not has_supervised_primitive
        ),
        check_clashes=(not has_conceptual_platform and not is_stage1_conceptual),
        check_rebar=True,
        exempt_cad_mesh=has_cad,
        exempt_conceptual_platform=(has_conceptual_platform or has_supervised_primitive),
        exempt_legacy_component_ids=exempt_legacy_component_ids,
    )
    if not bim_qa["passed"]:
        raise HTTPException(
            422,
            detail={
                "message": "Pre-Save BIM QA Gate validation failed",
                "summary": bim_qa["summary"],
                "counts": bim_qa["counts"],
                "violations": bim_qa["violations"],
            },
        )
    payload.document = deepcopy(payload.document)
    if isinstance(payload.document.get("structural_layout"), dict):
        payload.document["structural_layout"].pop("approval", None)

    state_holder: dict = {"file_url": None, "private_key": None, "impact": None}

    def _after_flush(revision, doc):
        revision_number = int(revision.revision_number)
        if verified_specialist is not None:
            from app.services.assistant.storage import insert, identity
            for component in verified_specialist["candidate_document"]["components"]:
                if component["id"] not in verified_specialist["added_component_ids"]:continue
                meta=deepcopy(component["metadata"])
                meta["generationModelRevisionId"]=revision.id
                insert(db,"model_object_lineage",id=identity(revision.id,component["id"]),project_id=project_id,
                    asset_id=meta["assetId"],proposal_version_id=verified_specialist["proposal_version_id"],
                    specification_version_id=meta["specificationId"],model_revision_id=revision.id,
                    object_id=component["id"],component_id=component["id"],generator_id="generic-3d",generator_version="1",payload=meta)

        if latest:
            import sqlalchemy as sa
            if sa.inspect(db.connection()).has_table("model_object_lineage"):
                from app.services.assistant.storage import table, insert, identity
                lineage_table = table("model_object_lineage")
                retained = {component["id"] for component in doc["components"]}
                previous = db.execute(sa.select(lineage_table).where(
                    lineage_table.c.project_id == project_id,
                    lineage_table.c.model_revision_id == latest.id,
                )).mappings().all()
                for lineage in previous:
                    if lineage["object_id"] not in retained:
                        continue
                    fields = {key: deepcopy(lineage[key]) for key in (
                        "asset_id", "proposal_version_id", "specification_version_id",
                        "object_id", "component_id", "generator_id", "generator_version", "payload",
                    )}
                    fields["payload"].setdefault("generationModelRevisionId", latest.id)
                    fields["payload"]["previousModelRevisionId"] = latest.id
                    if lineage_updates and lineage["object_id"] in lineage_updates:
                        fields["payload"]["patchProvenance"] = {**lineage_updates[lineage["object_id"]], "resultingModelRevisionId":revision.id}
                    insert(db, "model_object_lineage", id=identity(revision.id, lineage["object_id"]),
                           project_id=project_id, model_revision_id=revision.id, **fields)
            previous_placement = db.query(ModelPlacement).filter_by(project_id=project_id, model_revision_id=latest.id).one_or_none()
            if previous_placement:
                origin_changed = latest.document_json.get("origin") != doc.get("origin")
                fields = {column.name: getattr(previous_placement, column.name) for column in ModelPlacement.__table__.columns
                          if column.name not in {"id", "model_revision_id", "created_at", "updated_at"}}
                fields["placement_state"] = "REVIEW_REQUIRED" if origin_changed else previous_placement.placement_state
                db.add(ModelPlacement(model_revision_id=revision.id, **fields))
            db.query(EngineeringAnalysis).filter_by(project_id=project_id, model_revision_id=latest.id).filter(~EngineeringAnalysis.analysis_type.in_(['DRAWING_REFERENCE','DRAWING_REVIEW','CAD_GEOMETRY_PROPOSAL','CAD_GEOMETRY_AUTHORIZATION'])).update({"status": "STALE"}, synchronize_session=False)
        db.add(EngineeringAuditEvent(project_id=project_id, actor_user_id=user.id, action="model.revision.created",
            before_json={"model_revision_id": latest_id}, after_json={"model_revision_id": revision.id, "source": payload.source}))

        from app.services.design.catalog_cad import resolved_document, WorkerFailure
        from app.services.design.editable_model import native_geometry_spec
        try:
            evaluated = resolved_document(doc)
            render_spec = native_geometry_spec(evaluated)
        except (WorkerFailure, ValueError) as exc:
            raise HTTPException(503 if isinstance(exc,WorkerFailure) else 422,str(exc)) from exc
        impact = calculate_revision_impact(evaluated)
        state_holder["impact"] = impact
        quantities = impact["quantities"]
        layer_q = impact.get("layer_quantities") or {}
        from app.services.calculations import boq as _boq
        boq_inputs = [
            {"item_code": "EXC-SOIL", "item_name": "Foundation excavation", "category": "earthwork", "quantity": quantities.get("excavation_m3", 0.0), "unit": "m3", "assumption": "Derived from model revision"},
            {"item_code": "CONC-M10-PCC", "item_name": "PCC M10 blinding pad", "category": "earthwork", "quantity": layer_q.get("blinding_m3", 0.0), "unit": "m3", "assumption": "Derived from model revision"},
            {"item_code": "BACKFILL", "item_name": "Compacted earth backfill", "category": "earthwork", "quantity": quantities.get("backfill_m3", 0.0), "unit": "m3", "assumption": "Derived from model revision"},
            {"item_code": "CONC-M35" if project.project_type in ("flyover", "bridge") else "CONC-M25", "item_name": "Structural concrete", "category": "concrete", "quantity": quantities.get("concrete_m3", 0.0), "unit": "m3", "assumption": "Derived from model revision"},
            {"item_code": "STEEL-FE500", "item_name": "Reinforcement steel Fe500", "category": "steel", "quantity": quantities.get("rebar_kg", 0.0), "unit": "kg", "assumption": "Derived from model revision"},
            {"item_code": "STEEL-STRUCT", "item_name": "Structural steel (girders/trusses/bracing)", "category": "steel", "quantity": quantities.get("steel_kg", 0.0), "unit": "kg", "assumption": "Derived from model revision"},
            {"item_code": "FORMWORK", "item_name": "Formwork", "category": "concrete", "quantity": quantities.get("formwork_sqm", 0.0), "unit": "sqm", "assumption": "Derived from model revision"},
            {"item_code": "ASPHALT", "item_name": "Wearing coat asphalt", "category": "road", "quantity": quantities.get("asphalt_m3", 0.0), "unit": "m3", "assumption": "Derived from model revision"},
            {"item_code": "PIPE-RCC-600", "item_name": "Pipeline length", "category": "pipeline", "quantity": quantities.get("pipe_length_m", 0.0), "unit": "m", "assumption": "Derived from model revision"},
            {"item_code": "DRAIN-PVC", "item_name": "Stormwater drainage conduits", "category": "pipeline", "quantity": layer_q.get("drainage_m", 0.0), "unit": "m", "assumption": "Derived from model revision"},
            {"item_code": "BARRIER", "item_name": "Crash barriers", "category": "safety", "quantity": layer_q.get("barrier_m", 0.0), "unit": "m", "assumption": "Derived from model revision"},
            {"item_code": "GLAZING-CW", "item_name": "Curtain wall architectural glazing", "category": "finishing", "quantity": layer_q.get("glazing_sqm", 0.0), "unit": "sqm", "assumption": "Derived from model revision"},
            {"item_code": "CLADDING-AL", "item_name": "Architectural facade cladding", "category": "finishing", "quantity": layer_q.get("cladding_sqm", 0.0), "unit": "sqm", "assumption": "Derived from model revision"},
            {"item_code": "ROOF-SHEET", "item_name": "Roof deck / metal sheeting", "category": "finishing", "quantity": layer_q.get("roofing_sqm", 0.0), "unit": "sqm", "assumption": "Derived from model revision"},
            {"item_code": "LIGHT-POLE", "item_name": "Lighting poles & luminaires", "category": "finishing", "quantity": float(layer_q.get("lighting_count", 0)), "unit": "nos", "assumption": "Derived from model revision"},
        ]
        boq_inputs = [row for row in boq_inputs if row["quantity"] > 0]
        boq_result = _boq.build_boq(db, boq_inputs)
        total_est = boq_result["cost_summary"]["total_medium"] or impact["total_cost_estimate"]
        estimate = QuantityEstimate(
            design_scenario_id=scenario_id,
            model_revision_id=revision.id,
            **quantities,
            total_cost_estimate=total_est,
            line_items_json=boq_result["line_items"],
        )
        db.add(estimate)

        spec = document_to_geometry_spec(evaluated)
        deferred = generated_enabled() and not commit
        glb = None if deferred else generate_glb(render_spec, quality="final")
        state_holder["glb"] = glb
        state_holder["deferred"] = deferred
        if deferred:
            file_url = None
        elif private_store is not None:
            pending = reserve_generated(db, user.id, project_id, scenario_id, revision.id, 'glb', document_digest(revision), glb)
            state_holder["private_key"] = pending.metadata_json['key']
            file_url = pending.file_url
        else:
            file_url = save_file(
                f"projects/{project_id}/scenario_{scenario_id}/revision_{revision_number}/model.glb",
                glb,
                "model/gltf-binary",
            )
            db.add(
                GeneratedFile(
                    project_id=project_id,
                    design_scenario_id=scenario_id,
                    model_revision_id=revision.id,
                    file_type="glb",
                    file_url=file_url,
                    metadata_json={"frame": "local_meters", "revision_number": revision_number},
                )
            )
        state_holder["file_url"] = file_url
        design = dict(scenario.design_output_json or {})
        design["geometry_spec"] = spec
        design["editable_model_revision_id"] = revision.id
        design["editable_model_revision_number"] = revision_number
        if isinstance(design.get("calculated"), dict):
            design["calculated"] = {**design["calculated"], "quantities": quantities, "cost_summary": boq_result["cost_summary"]}
        scenario.design_output_json = design

    commit_res = ProjectCommandService().commit_external_revision(
        db,
        project_id=project_id,
        scenario_id=scenario_id,
        actor_id=user.id,
        document=payload.document,
        source=payload.source,
        action="persist_revision",
        prompt=payload.prompt,
        min_role="editor",
        if_match=if_match,
        expected_scenario_base_revision_id=payload.base_revision_id,
        allow_in_collaborative_mode=True,
        preserve_pipeline_metadata=True,
        normalize_document=True,
        validate_doc=False,
        bim_qa_mode="none",
        qa_bypass_reason="pre_validated_in_persist_revision",
        compute_quantity_estimate=False,
        after_flush_doc_updater=after_flush_doc_updater,
        after_flush_hook=_after_flush,
        commit=commit,
    )
    revision = commit_res.revision
    if commit:
        db.refresh(revision)
        if private_store is not None and state_holder["private_key"] is not None:
            finish_generated(db, user.id, project_id, state_holder["private_key"], state_holder["glb"], private_store)
    file_url = state_holder["file_url"]
    impact = state_holder["impact"]
    deferred = bool(state_holder.get("deferred"))
    result = {**revision_out(revision, db=db), "impact": impact, "model_url": file_url, "layout_validation": layout_validation}
    if deferred:
        result['publication_state'] = 'UNCOMMITTED'
        publication.stage(revision, result)
    return result


@router.get("/{revision_id}")
def get_revision(project_id: int, scenario_id: int, revision_id: int,
                 db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user_id, min_role="viewer")
    _scenario(db, project_id, scenario_id)
    revision = db.query(ModelRevision).filter_by(id=revision_id, project_id=project_id, design_scenario_id=scenario_id).one_or_none()
    if revision is None:
        raise HTTPException(404, "Revision not found")
    return revision_out(revision, db=db)


@router.post("/{revision_id}/ai-edit")
def preview_ai_edit(
    project_id: int,
    scenario_id: int,
    revision_id: int,
    payload: AiEditRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    from app.core.project_access import require_project_access
    project, _, _ = require_project_access(db, project_id, user_id, min_role="editor")
    _scenario(db, project_id, scenario_id)
    revision = db.get(ModelRevision, revision_id)
    if revision is None or revision.design_scenario_id != scenario_id:
        raise HTTPException(404, "Model revision not found")
    base_doc = (
        rehydrate_zone_blobs(db, project_id, revision.id, revision.document_json)
        if isinstance(revision.document_json, dict) and revision.document_json.get("zone_blobs")
        else revision.document_json
    )
    preview = build_ai_edit_preview(base_doc, payload.prompt)
    try:
        candidate = apply_component_patch(base_doc, preview["patch"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    errors = validate_document(
        candidate,
        project_id=project_id,
        scenario_id=scenario_id,
        project_type=project.project_type,
    )
    layout_validation = validate_layout(candidate)
    errors.extend(item["message"] for item in layout_validation["violations"])
    return {
        **preview,
        "base_revision_id": revision.id,
        "candidate_document": candidate,
        "validation_errors": errors,
        "impact_preview": calculate_revision_impact(candidate),
    }
