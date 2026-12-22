import json
import hashlib
from copy import deepcopy
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.routes.estimates import latest_estimate
from app.core.project_access import require_project_access
from app.core.disclaimer import DISCLAIMER
from app.core.security import get_current_user, get_current_user_id
from app.db.models import DesignScenario, GeneratedFile, ModelRevision, SiteAnalysis, User
from app.db.session import get_db
from app.services.exports.csv_export import build_boq_csv
from app.services.exports.dstv_export import (
    DstvExportLockedError,
    DstvPieceMarkNotFoundError,
    generate_dstv_bundle,
)
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.geojson_export import build_geojson
from app.services.exports.pdf_report import build_pdf, build_revision_pdf, revision_report_snapshot
from app.services.exports.profile_svg import generate_profile_svg
from app.services.design.editable_model import document_to_geometry_spec, native_geometry_spec
from app.services.design.catalog_cad import export_step, WorkerFailure
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc
from app.services.storage import normalize_file_url
from app.services.usage import enforce_usage_limit, record_usage_event

router = APIRouter(prefix="/api/projects/{project_id}/exports", tags=["exports"])


def _enforce_export(
    db: Session,
    user: User,
    project_id: int,
    event_type: str,
    request: Request | None = None,
) -> None:
    enforce_usage_limit(db, user, event_type, project_id=project_id, request=request)
    record_usage_event(db, user_id=user.id, event_type=event_type, project_id=project_id)


def _latest_scenario(db: Session, project_id: int) -> DesignScenario | None:
    return (
        db.query(DesignScenario)
        .filter(DesignScenario.project_id == project_id, DesignScenario.status == "completed")
        .order_by(DesignScenario.created_at.desc())
        .first()
    )


def _latest_analysis(db: Session, project_id: int) -> SiteAnalysis | None:
    return (
        db.query(SiteAnalysis)
        .filter(SiteAnalysis.project_id == project_id)
        .order_by(SiteAnalysis.created_at.desc())
        .first()
    )


def _cad_export(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    except WorkerFailure as exc:
        raise HTTPException(503,str(exc)) from exc


@router.get("/model.step")
def export_model_step(
    project_id: int, request: Request, revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    from app.services.governance.export_readiness_gate import ExportReadinessGate
    from app.services.private_publication import document_digest, generated_enabled

    require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        query = query.filter(ModelRevision.id == revision_id)
    revision = query.order_by(ModelRevision.created_at.desc(),ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404,"No editable model revision is available")
    if generated_enabled() and revision.document_json.get("structural_layout"):
        from app.api.routes.structural_layout import require_layout_approval
        require_layout_approval(db,revision)
    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project_id,
        revision_id=revision.id,
        draft_preview=draft_preview,
        preview_allowed=True,
    )
    _enforce_export(db,user,project_id,"export.glb",request=request)
    data = _cad_export(export_step,revision.document_json)
    headers = {
        "Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff",
        "X-Struvo-Document-SHA256":document_digest(revision),"X-Struvo-Revision-Id":str(revision.id),
        "X-Struvo-File-SHA256":hashlib.sha256(data).hexdigest(),
        "X-Struvo-Project-Id":str(project_id),"X-Struvo-Scenario-Id":str(revision.design_scenario_id),
        "X-Struvo-Report-Mode": gate_mode,
        "Content-Disposition":f"attachment; filename=project_{project_id}_revision_{revision.revision_number}.step",
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    return Response(data,media_type="application/step",headers=headers)


@router.get("/model.glb")
def export_model_glb(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export an immutable editable-model revision as a semantic GLB."""
    from app.core.project_access import require_project_access
    require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        revision = query.filter(ModelRevision.id == revision_id).first()
    else:
        revision = query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")
    from app.services.private_publication import generated_enabled, generated_export, document_digest, record_local_export_receipt
    layout_cfg = revision.document_json.get("structural_layout")
    if generated_enabled() and isinstance(layout_cfg, dict) and layout_cfg:
        from app.api.routes.structural_layout import require_layout_approval
        require_layout_approval(db, revision)
    store=None
    if generated_enabled():
        from app.api.routes.files import private_store
        store=private_store()
    digest=document_digest(revision)
    captured=deepcopy(revision.document_json)
    _enforce_export(db, user, project_id, "export.glb", request=request)
    receipt=None
    if store is not None:
        receipt,data=generated_export(db,user.id,project_id,revision.design_scenario_id,revision.id,'glb',digest,
            lambda:generate_glb(_cad_export(native_geometry_spec,captured),quality='final'),store)
    else:
        data = generate_glb(_cad_export(native_geometry_spec,captured), quality="final")
        receipt = record_local_export_receipt(
            db,
            project_id=project_id,
            scenario_id=revision.design_scenario_id,
            revision_id=revision.id,
            revision_number=int(revision.revision_number),
            kind="glb",
            digest=digest,
            data=data,
            media_type="model/gltf-binary",
            filename="model.glb",
        )
    return Response(
        data,
        media_type="model/gltf-binary",
        headers={
            'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
            'X-Struvo-Document-SHA256':digest,'X-Struvo-Revision-Id':str(revision.id),
            'X-Struvo-File-SHA256':hashlib.sha256(data).hexdigest(),
            'X-Struvo-Project-Id':str(project_id),'X-Struvo-Scenario-Id':str(revision.design_scenario_id),
            **({'X-Struvo-File-Id':str(receipt.id),'Content-Location':receipt.file_url} if receipt else {}),
            "Content-Disposition": (
                f"attachment; filename=project_{project_id}_revision_{revision.revision_number}.glb"
            )
        },
    )


@router.get("/model.ifc")
def export_model_ifc(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export an immutable editable-model revision as a 5-tier georeferenced IFC4 STEP file."""
    from app.core.project_access import require_project_access
    from app.services.governance.export_readiness_gate import ExportReadinessGate

    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        revision = query.filter(ModelRevision.id == revision_id).first()
    else:
        revision = query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")
    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project_id,
        revision_id=revision.id,
        draft_preview=draft_preview,
        preview_allowed=True,
    )
    from app.services.private_publication import document_digest, generated_enabled, generated_export, record_local_export_receipt

    digest = document_digest(revision)
    captured = deepcopy(revision.document_json)
    _enforce_export(db, user, project_id, "export.glb", request=request)
    def _build_ifc() -> bytes:
        return _cad_export(
            generate_ifc,
            captured,
            project_name=project.name or f"Project {project_id}",
            revision_id=revision.id,
            fallback_lat=project.origin_lat if project.origin_lat is not None else project.center_lat,
            fallback_lng=project.origin_lng if project.origin_lng is not None else project.center_lng,
            fallback_elev_m=project.offset_h_m,
        )
    receipt = None
    if generated_enabled():
        from app.api.routes.files import private_store
        receipt, data = generated_export(
            db, user.id, project_id, revision.design_scenario_id, revision.id, "ifc", digest,
            _build_ifc, private_store(), filename_override="model.ifc", media_type="application/x-step",
        )
    else:
        data = _build_ifc()
        receipt = record_local_export_receipt(
            db,
            project_id=project_id,
            scenario_id=revision.design_scenario_id,
            revision_id=revision.id,
            revision_number=int(revision.revision_number),
            kind="ifc",
            digest=digest,
            data=data,
            media_type="application/x-step",
            filename="model.ifc",
        )
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Struvo-Document-SHA256": digest,
        "X-Struvo-Revision-Id": str(revision.id),
        "X-Struvo-File-SHA256": hashlib.sha256(data).hexdigest(),
        "X-Struvo-Project-Id": str(project_id),
        "X-Struvo-Scenario-Id": str(revision.design_scenario_id),
        "X-Struvo-Report-Mode": gate_mode,
        **({"X-Struvo-File-Id": str(receipt.id), "Content-Location": receipt.file_url} if receipt else {}),
        "Content-Disposition": (
            f"attachment; filename=project_{project_id}_revision_{revision.revision_number}.ifc"
        ),
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    return Response(
        data,
        media_type="application/x-step",
        headers=headers,
    )


@router.get("/model.nc1")
def export_model_nc1(
    project_id: int,
    request: Request,
    piece_mark: str | None = None,
    revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export deterministic ASCII CNC DSTV (.nc1) single part or .zip bundle gated by Gate 1."""
    from app.core.project_access import require_project_access
    from app.services.governance.export_readiness_gate import ExportReadinessGate

    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        revision = query.filter(ModelRevision.id == revision_id).first()
    else:
        revision = query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")
    from app.services.private_publication import document_digest, generated_enabled, generated_export, record_local_export_receipt

    digest = document_digest(revision)
    captured = deepcopy(revision.document_json)
    try:
        built_data, media_type, filename = generate_dstv_bundle(
            captured,
            piece_mark=piece_mark,
            project_name=project.name or f"Project {project_id}",
            revision_number=revision.revision_number,
        )
    except DstvExportLockedError as exc:
        raise HTTPException(422, str(exc)) from exc
    except DstvPieceMarkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project_id,
        revision_id=revision.id,
        draft_preview=draft_preview,
        preview_allowed=True,
    )
    _enforce_export(db, user, project_id, "export.glb", request=request)
    receipt = None
    data = built_data
    if piece_mark is None:
        store_fname = "model_nc1.zip" if filename.lower().endswith(".zip") else "model.nc1"
        if generated_enabled():
            from app.api.routes.files import private_store
            receipt, data = generated_export(
                db, user.id, project_id, revision.design_scenario_id, revision.id, "nc1", digest,
                lambda: built_data, private_store(), filename_override=store_fname, media_type=media_type,
            )
            media_type = (receipt.metadata_json or {}).get("media_type") or media_type
        else:
            receipt = record_local_export_receipt(
                db,
                project_id=project_id,
                scenario_id=revision.design_scenario_id,
                revision_id=revision.id,
                revision_number=int(revision.revision_number),
                kind="nc1",
                digest=digest,
                data=data,
                media_type=media_type,
                filename=store_fname,
            )
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Struvo-Document-SHA256": digest,
        "X-Struvo-Revision-Id": str(revision.id),
        "X-Struvo-File-SHA256": hashlib.sha256(data).hexdigest(),
        "X-Struvo-Project-Id": str(project_id),
        "X-Struvo-Scenario-Id": str(revision.design_scenario_id),
        "X-Struvo-Report-Mode": gate_mode,
        **({"X-Struvo-File-Id": str(receipt.id), "Content-Location": receipt.file_url} if receipt else {}),
        "Content-Disposition": f"attachment; filename={filename}",
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    return Response(
        data,
        media_type=media_type,
        headers=headers,
    )


@router.get("/deliverables.zip")
def export_deliverables_zip(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export full 4-studio deliverables ZIP package gated by ExportReadinessGate."""
    from app.services.design.deliverables_package import build_multi_studio_deliverables_zip_bytes
    from app.services.governance.export_readiness_gate import ExportReadinessGate
    from app.services.private_publication import document_digest

    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        revision = query.filter(ModelRevision.id == revision_id).first()
    else:
        revision = query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")

    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project_id,
        revision_id=revision.id,
        draft_preview=draft_preview,
        preview_allowed=True,
    )
    _enforce_export(db, user, project_id, "export.glb", request=request)
    zip_bytes = build_multi_studio_deliverables_zip_bytes(
        deepcopy(revision.document_json),
        project_name=project.name or f"Project {project_id}",
        preliminary_stamp=(gate_mode == "preliminary_preview"),
    )
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Struvo-Document-SHA256": document_digest(revision),
        "X-Struvo-Revision-Id": str(revision.id),
        "X-Struvo-File-SHA256": hashlib.sha256(zip_bytes).hexdigest(),
        "X-Struvo-Project-Id": str(project_id),
        "X-Struvo-Scenario-Id": str(revision.design_scenario_id),
        "X-Struvo-Report-Mode": gate_mode,
        "Content-Disposition": f"attachment; filename=project_{project_id}_revision_{revision.revision_number}_deliverables.zip",
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    return Response(zip_bytes, media_type="application/zip", headers=headers)


@router.get("/model.dxf")
def export_model_dxf(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export an immutable editable-model revision as an AutoCAD-compatible 3D DXF."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    revision = query.filter(ModelRevision.id == revision_id).first() if revision_id is not None else query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")
    _enforce_export(db, user, project_id, "export.glb", request=request)
    data = generate_dxf(
        _cad_export(native_geometry_spec,revision.document_json),
        project_name=project.name or f"Project {project_id}",
    )
    return Response(
        data,
        media_type="application/dxf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"attachment; filename=project_{project_id}_revision_{revision.revision_number}.dxf",
        },
    )


@router.get("/profile.svg")
def export_profile_svg(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export a 2D longitudinal elevation profile SVG drawing for the active revision."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    revision = query.filter(ModelRevision.id == revision_id).first() if revision_id is not None else query.order_by(ModelRevision.created_at.desc(), ModelRevision.id.desc()).first()
    if revision is None:
        raise HTTPException(404, "No editable model revision is available")
    _enforce_export(db, user, project_id, "export.glb", request=request)
    data = generate_profile_svg(document_to_geometry_spec(deepcopy(revision.document_json)), project_name=project.name or f"Project {project_id}")
    return Response(
        data,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"attachment; filename=project_{project_id}_profile_rev_{revision.revision_number}.svg",
        },
    )


@router.get("/csv")
def export_csv(
    project_id: int,
    request: Request,
    scenario_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_project_access(db, project_id, user.id, min_role="viewer")
    if scenario_id is not None:
        scenario = db.query(DesignScenario).filter(DesignScenario.id == scenario_id, DesignScenario.project_id == project_id).first()
        if scenario is None:
            raise HTTPException(404, "Scenario not found")
    estimate = latest_estimate(db, project_id, scenario_id)
    if scenario_id is not None and estimate is None:
        raise HTTPException(404, "No recorded estimate for the selected scenario")
    _enforce_export(db, user, project_id, "export.csv", request=request)
    if estimate is None:
        fallback = "item_name,quantity,unit,rate,amount,note\n"
        fallback += f'"No estimate available",0,ea,0,0,"{DISCLAIMER}"\n'
        return Response(fallback, media_type="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=boq_project_{project_id}.csv"})
    data = build_boq_csv(estimate.line_items_json or [], DISCLAIMER)
    return Response(data, media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=boq_project_{project_id}_scenario_{estimate.design_scenario_id}.csv",
                             "X-Struvo-Project-Id": str(project_id), "X-Struvo-Scenario-Id": str(estimate.design_scenario_id),
                             "X-Struvo-Estimate-Id": str(estimate.id)})


@router.get("/json")
def export_json(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    _enforce_export(db, user, project_id, "export.json", request=request)
    scenario = _latest_scenario(db, project_id)
    analysis = _latest_analysis(db, project_id)
    estimate = latest_estimate(db, project_id)
    files = db.query(GeneratedFile).filter(GeneratedFile.project_id == project_id).all()
    payload = {
        "disclaimer": DISCLAIMER,
        "project": {
            "id": project.id, "name": project.name, "project_type": project.project_type,
            "status": project.status, "units": project.units,
            "location_name": project.location_name,
            "center_lat": project.center_lat, "center_lng": project.center_lng,
            "boundary_geojson": project.boundary_geojson,
            "alignment_geojson": project.alignment_geojson,
        },
        "site_analysis": {
            "area_sqm": analysis.area_sqm, "perimeter_m": analysis.perimeter_m,
            "elevation_min_m": analysis.elevation_min_m, "elevation_max_m": analysis.elevation_max_m,
            "slope_percent_estimate": analysis.slope_percent_estimate,
            "risks": analysis.risks_json,
        } if analysis else None,
        "scenario": {
            "id": scenario.id, "name": scenario.name,
            "input_parameters": scenario.input_parameters_json,
            "assumptions": scenario.assumptions_json,
        } if scenario else None,
        "design_output": scenario.design_output_json if scenario else None,
        "quantity_estimate": {
            "concrete_m3": estimate.concrete_m3, "cement_bags": estimate.cement_bags,
            "steel_kg": estimate.steel_kg, "excavation_m3": estimate.excavation_m3,
            "backfill_m3": estimate.backfill_m3, "formwork_sqm": estimate.formwork_sqm,
            "asphalt_m3": estimate.asphalt_m3, "pipe_length_m": estimate.pipe_length_m,
            "total_cost_estimate": estimate.total_cost_estimate,
            "line_items": estimate.line_items_json,
        } if estimate else None,
        "generated_files": [
            {
                "file_type": f.metadata_json.get('generated_kind',f.file_type) if isinstance(f.metadata_json,dict) else f.file_type,
                "file_url": normalize_file_url(f.file_url),
                "metadata": f.metadata_json,
            }
            for f in files
            if not isinstance(f.metadata_json,dict) or f.metadata_json.get('private_file_version')!=1
               or f.metadata_json.get('publication_state')=='PUBLISHED'
        ],
    }
    return Response(json.dumps(payload, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f"attachment; filename=project_{project_id}.json"})


@router.get("/geojson")
def export_geojson(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    _enforce_export(db, user, project_id, "export.json", request=request)
    data = build_geojson(project, _latest_analysis(db, project_id))
    return Response(data, media_type="application/geo+json",
                    headers={"Content-Disposition": f"attachment; filename=project_{project_id}.geojson"})


@router.get("/pdf")
def export_pdf(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    mode: Literal["latest_saved", "exact_revision"] = "latest_saved",
    scenario_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
    revision_id: Annotated[int | None, Query(gt=0, le=2147483647)] = None,
):
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    if mode == "exact_revision":
        if scenario_id is None or revision_id is None:
            raise HTTPException(422, "Exact export requires scenario_id and revision_id.")
        scenario = db.query(DesignScenario).filter(DesignScenario.id == scenario_id, DesignScenario.project_id == project_id).first()
        revision = db.query(ModelRevision).filter(ModelRevision.id == revision_id, ModelRevision.project_id == project_id,
                                                 ModelRevision.design_scenario_id == scenario_id).first()
        if scenario is None or revision is None:
            raise HTTPException(404, "Requested report source is unavailable.")
        try:
            snapshot = revision_report_snapshot(project_id, scenario_id, revision)
        except ValueError:
            raise HTTPException(409, "Saved revision cannot provide a supported report snapshot.") from None
        from app.services.private_publication import generated_enabled, generated_export
        store=None
        if generated_enabled():
            from app.api.routes.files import private_store
            store=private_store()
        _enforce_export(db, user, project_id, "export.pdf", request=request)
        if store is not None:
            receipt,data=generated_export(db,user.id,project_id,scenario_id,revision_id,'pdf',snapshot['document_sha256'],
                lambda:build_revision_pdf(snapshot),store)
        else:
            data = build_revision_pdf(snapshot)
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f"attachment; filename=project_{project_id}_scenario_{scenario_id}_revision_{revision_id}.pdf",
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "X-Struvo-Report-Mode": "exact_revision", "X-Struvo-Project-Id": str(project_id),
            "X-Struvo-Scenario-Id": str(scenario_id), "X-Struvo-Revision-Id": str(revision_id),
            "X-Struvo-Document-SHA256": snapshot["document_sha256"],
            "X-Struvo-File-SHA256": hashlib.sha256(data).hexdigest(),
            **({'X-Struvo-File-Id':str(receipt.id),'Content-Location':receipt.file_url} if store is not None else {}),
        })
    if mode != "latest_saved" or revision_id is not None or scenario_id is not None:
        raise HTTPException(422, "Latest-state export does not accept exact source identifiers.")
    from app.services.private_publication import generated_enabled
    if generated_enabled():
        raise HTTPException(409,'Protected publication requires an exact saved revision; mutable planning reports are not revision snapshots')
    from app.services.project_validation import validate_project

    _enforce_export(db, user, project_id, "export.pdf", request=request)
    scenario = _latest_scenario(db, project_id)
    validation = validate_project(db, project)
    # Copy report fields before rendering; no lazy relationship reads in builder.
    def detached(row, fields):
        return SimpleNamespace(**{key: deepcopy(getattr(row, key, None)) for key in fields}) if row is not None else None
    captured_project = detached(project, ("id", "name", "project_type", "units", "location_name", "center_lat", "center_lng", "status", "accuracy_tier"))
    captured_scenario = detached(scenario, ("id", "design_output_json", "assumptions_json"))
    captured_analysis = detached(_latest_analysis(db, project_id), ("area_sqm", "perimeter_m", "elevation_min_m", "elevation_max_m", "slope_percent_estimate"))
    captured_estimate = detached(latest_estimate(db, project_id), ("line_items_json",))
    eng_audit = None
    try:
        from app.api.routes.engineering_audit import _latest_revision_and_context
        from app.services.design.code_checks import run_engineering_code_audit
        _rev, _arch, _dims, _comps, _sha = _latest_revision_and_context(db, project_id)
        if _comps:
            eng_audit = run_engineering_code_audit(_comps, archetype=_arch, dims=_dims)
    except Exception:
        eng_audit = None
    data = build_pdf(
        captured_project, captured_analysis, captured_scenario, captured_estimate,
        validation=deepcopy(validation),
        report_context={"mode":"latest_saved", "project_id":project_id, "scenario_id":captured_scenario.id if captured_scenario else None,
                        "model_revision_id":"not bound", "scope":"project planning state; independent inputs, not an atomic model snapshot"},
        engineering_audit=eng_audit,
    )
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=report_project_{project_id}_latest_saved.pdf",
                             "Cache-Control":"private, no-store", "X-Struvo-Report-Mode":"latest_saved", "X-Struvo-Project-Id":str(project_id)})


@router.get("/dxf")
def export_dxf(
    project_id: int,
    request: Request,
    revision_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return export_model_dxf(
        project_id=project_id,
        request=request,
        revision_id=revision_id,
        db=db,
        user=user,
    )


@router.get("/alpha-map.png")
def export_alpha_map(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from app.services.survey.alpha_raster import generate_alpha_raster
    from app.services.survey.project_helpers import require_postgis, require_survey_tier

    require_postgis()
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    require_survey_tier(project, "gis_grade")
    result = generate_alpha_raster(db, project)
    if not result.get("alpha_png_url"):
        raise HTTPException(503, "PNG preview unavailable; use alpha-map GeoTIFF")
    import httpx

    r = httpx.get(result["alpha_png_url"], follow_redirects=True)
    return Response(r.content, media_type="image/png",
                    headers={"Content-Disposition": f"attachment; filename=alpha_project_{project_id}.png"})


@router.get("/terrain.glb")
def export_terrain_glb(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from app.services.survey.mesh_export import export_terrain_glb as _export
    from app.services.survey.project_helpers import require_postgis, require_survey_tier

    require_postgis()
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    require_survey_tier(project, "survey_grade")
    try:
        url = _export(db, project)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    import httpx

    r = httpx.get(url, follow_redirects=True)
    return Response(r.content, media_type="model/gltf-binary",
                    headers={"Content-Disposition": f"attachment; filename=terrain_project_{project_id}.glb"})


@router.get("/roads.glb")
def export_roads_glb(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from app.services.survey.mesh_export import export_roads_glb as _export
    from app.services.survey.project_helpers import require_postgis, require_survey_tier

    require_postgis()
    project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
    require_survey_tier(project, "gis_grade")
    try:
        url = _export(db, project)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    import httpx

    r = httpx.get(url, follow_redirects=True)
    return Response(r.content, media_type="model/gltf-binary",
                    headers={"Content-Disposition": f"attachment; filename=roads_project_{project_id}.glb"})


@router.get("/accuracy-report.json")
def export_accuracy_report(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    from app.db.models import AccuracyReport

    require_project_access(db, project_id, user_id, min_role="viewer")
    report = (
        db.query(AccuracyReport)
        .filter(AccuracyReport.project_id == project_id)
        .order_by(AccuracyReport.created_at.desc())
        .first()
    )
    if not report:
        raise HTTPException(404, "No accuracy report; run POST /survey/validate first")
    return Response(json.dumps(report.report_json, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f"attachment; filename=accuracy_project_{project_id}.json"})


@router.get("/files")
def list_files(project_id: int, db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    require_project_access(db, project_id, user_id, min_role="viewer")
    files = (
        db.query(GeneratedFile)
        .filter(GeneratedFile.project_id == project_id)
        .order_by(GeneratedFile.created_at.desc())
        .all()
    )
    return [
        {
            "id": f.id,
            "file_type": f.metadata_json.get('generated_kind',f.file_type) if isinstance(f.metadata_json,dict) else f.file_type,
            "file_url": normalize_file_url(f.file_url),
            "scenario_id": f.design_scenario_id,
            "created_at": f.created_at,
        }
        for f in files
        if not isinstance(f.metadata_json,dict) or f.metadata_json.get('private_file_version')!=1
           or f.metadata_json.get('publication_state')=='PUBLISHED'
    ]
