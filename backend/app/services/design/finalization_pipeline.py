"""One durable finalization path for synchronous and queued generation."""

import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import logging
from pathlib import Path
import struct
from uuid import uuid4

import numpy as np
import trimesh
from sqlalchemy import select

from app.core.config import settings
from app.core.request_context import get_request_id
from app.db.models import (
    AuditLog, DesignScenario, GeneratedFile, ModelPlacement, ModelRevision,
    Project, QuantityEstimate, StructureGeneration, UsageEvent, User,
)
from app.domain.routing_errors import (
    ArtifactPublicationError, FinalizationConflictError, GeneratorExecutionError, UnifiedRoutingError,
)
from app.services import jobs, storage
from app.services.assistant.storage import lock_project
from app.services.design.bim_qa_gate import BimQaGateError, enforce_pre_save_bim_qa
from app.services.design.editable_model import calculate_revision_impact
from app.services.exports.gltf_export import generate_glb
from app.services.private_publication import finish_generated, generated_enabled, reserve_generated
from app.services.usage import enforce_usage_limit


def _resolve_private_store():
    if settings.SECURE_STORAGE_BACKEND == "gcs" and settings.SECURE_STORAGE_BUCKET:
        from app.services import private_gcs

        try:
            return private_gcs.runtime_store()
        except Exception:
            return None
    return None

logger = logging.getLogger(__name__)
_RETRY_DELAY = timedelta(minutes=2)
_MAX_ATTEMPTS = 5
_PENDING = ("PREPARING", "PREPARED", "PUBLISHING", "FAILED_RETRYABLE")


def _now():
    return datetime.now(timezone.utc)


def reserve_generation(db, project, owner_id, prepared, *, scenario_name=None, request=None):
    if project.user_id != owner_id:
        raise FinalizationConflictError("Generation ownership changed. Reload the project.")
    private_store = _resolve_private_store() if generated_enabled() else None
    if generated_enabled() and private_store is None:
        raise ArtifactPublicationError("Unified generation requires a qualified private storage adapter in secure mode.")
    key = (f"caller:{prepared.intent.idempotency_key}" if prepared.intent.idempotency_key
           else f"request:{prepared.generation_request_hash}")
    project_id = project.id
    lock_project(db, project_id)
    previous = db.scalar(select(StructureGeneration).where(
        StructureGeneration.project_id == project_id, StructureGeneration.idempotency_key == key,
    ))
    if previous is not None:
        if previous.generation_request_hash != prepared.generation_request_hash:
            db.rollback()
            raise FinalizationConflictError(
                "The idempotency key already belongs to different generation inputs.",
                suggested_actions=["Reuse the original inputs or provide a new idempotency key."],
            )
        if _is_retryable_sync_failure(previous):
            # A synchronous generation that failed before any artifact or revision existed holds no
            # durable state worth protecting. Re-arm it so a retry re-runs the deterministic build
            # (and fails honestly again if the inputs are still invalid) instead of a permanent
            # "terminal failure" lockout.
            previous.state = "PREPARING"
            previous.dispatch_after = None
            prior_scenario = db.get(DesignScenario, previous.scenario_id)
            if prior_scenario is not None:
                prior_scenario.status = "running"
        db.commit()
        return previous

    owner = db.get(User, owner_id)
    enforce_usage_limit(db, owner, "scenario.created", project_id=project_id, request=request)
    enforce_usage_limit(db, owner, "generation.started", project_id=project_id, request=request)
    payload = prepared.as_dict()
    scenario = DesignScenario(project_id=project_id, name=(scenario_name or prepared.intent.subtype)[:255],
                              input_parameters_json=payload, status="running")
    db.add(scenario)
    db.flush()
    is_async = prepared.intent.execution_mode == "async_job"
    row = StructureGeneration(scenario_id=scenario.id, project_id=project_id, owner_id=owner_id,
                              idempotency_key=key, generation_request_hash=prepared.generation_request_hash,
                              job_id=uuid4().hex if is_async else None, state="PREPARING", intent_json=payload,
                              dispatch_after=_now() + _RETRY_DELAY if is_async else None)
    db.add(row)
    metadata = {"scenario_id": scenario.id, "job_id": row.job_id, "request_id": get_request_id(),
                "capability_id": prepared.capability.capability_id,
                "generation_request_hash": prepared.generation_request_hash}
    for event in ("scenario.created", "generation.started"):
        db.add(UsageEvent(user_id=owner_id, project_id=project_id, event_type=event, metadata_json=metadata))
    db.add(AuditLog(user_id=owner_id, project_id=project_id, action="generation.started",
                    entity_type="design_scenario", entity_id=str(scenario.id), metadata_json=metadata))
    db.commit()
    return row


def _is_retryable_sync_failure(row) -> bool:
    return (
        row.state == "FAILED_FINAL"
        and row.job_id is None
        and row.artifact_manifest_json is None
        and row.result_json is None
    )


def _discard_rejected_sync_generation(db, row, error) -> None:
    """Remove the scenario/generation rows of a synchronous build rejected before publication.

    The pre-save QA gate is deterministic for the given inputs, so keeping a FAILED_FINAL row only
    leaves an orphaned failed scenario and locks retries. Nothing was published and no revision was
    written, so the rows are discarded; the rejection itself stays in the audit trail.
    """
    scenario_id, project_id, owner_id = row.scenario_id, row.project_id, row.owner_id
    db.add(AuditLog(user_id=owner_id, project_id=project_id, action="generation.rejected",
                    entity_type="design_scenario", entity_id=str(scenario_id),
                    metadata_json={"scenario_id": scenario_id, "error": error.as_dict(),
                                   "generation_request_hash": row.generation_request_hash,
                                   "discarded": True}))
    db.delete(row)
    db.flush()
    scenario = db.get(DesignScenario, scenario_id)
    if scenario is not None and db.query(ModelRevision).filter_by(design_scenario_id=scenario_id).first() is None:
        db.delete(scenario)


def enqueue_unified_generation(row, *, force=False) -> dict:
    if row.state == "COMPLETE" or not row.job_id:
        return row.result_json or {"status": "pending", "scenario_id": row.scenario_id}
    job_id = row.job_id
    try:
        existing = jobs.get_status(row.job_id)
        if row.state in _PENDING and (force or not existing or existing.get("status") == "failed"):
            submitted = jobs.submit_design_generation(
                project_id=row.project_id,
                scenario_id=row.scenario_id,
                mode=row.intent_json["intent"]["generation_mode"],
                user_id=row.owner_id,
                job_id=row.job_id,
                retry_failed=True,
            )
            if submitted:
                job_id = submitted
    except Exception:
        # The database remains the dispatch authority even if the queue is down.
        logger.exception("Unified generation enqueue deferred scenario=%s", row.scenario_id)
    return {"job_id": job_id, "scenario_id": row.scenario_id,
            "generation_mode": row.intent_json["intent"]["generation_mode"],
            "generation_request_hash": row.generation_request_hash,
            "status": "queued" if row.state in _PENDING else "failed"}


def unified_job_status(row, current_status: dict | None = None) -> dict:
    if row.state == "COMPLETE":
        return {"job_id": row.job_id, "status": "completed", "stage": "completed", "progress": 100,
                "result": row.result_json, "error": None, "project_id": row.project_id}
    if row.state == "CANCELLED":
        return {"job_id": row.job_id, "status": "cancelled", "stage": "cancelled", "progress": 0,
                "result": None, "error": None, "project_id": row.project_id}
    if row.state in ("FAILED_FINAL", "RECONCILIATION_REQUIRED"):
        error = row.last_error_json or {}
        return {"job_id": row.job_id, "status": "failed", "stage": "failed", "progress": 0,
                "error": error.get("message"), "diagnostics": {"routing_error": error},
                "result": None, "project_id": row.project_id}
    if current_status and not jobs.is_terminal(current_status):
        return current_status
    return {"job_id": row.job_id, "status": "queued", "stage": "queued", "progress": 0,
            "message": "Waiting for artifact recovery" if row.state == "FAILED_RETRYABLE" else "Waiting to start",
            "result": None, "error": None, "project_id": row.project_id}


def cancel_unified_generation(db, generation):
    row = _lock_generation(db, generation.project_id, generation.scenario_id)
    if row.state in _PENDING:
        row.state = "CANCELLED"
        row.dispatch_after = None
        db.get(DesignScenario, row.scenario_id).status = "cancelled"
    db.commit()
    return unified_job_status(row)


def run_unified_design_job(project_id: int, scenario_id: int, job_id: str) -> dict:
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        generation = db.get(StructureGeneration, scenario_id)
        project = db.get(Project, project_id)
        if not project or not generation or generation.project_id != project_id or generation.job_id != job_id:
            raise FinalizationConflictError("The job does not match a durable generation request.")
        generation.dispatch_after = _now() + timedelta(seconds=settings.GENERATION_JOB_TIMEOUT_SECONDS) + _RETRY_DELAY
        db.commit()
        return finalize_generated_structure(db, project, generation, job_id=job_id)


def validate_generated_glb(data: bytes) -> None:
    if len(data) < 20 or struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise GeneratorExecutionError("The generated GLB has an invalid binary header.")
    scene = trimesh.load_scene(BytesIO(data), file_type="glb", process=False)
    if not scene.geometry or any(
        mesh.is_empty or len(mesh.faces) == 0 or not np.isfinite(mesh.vertices).all()
        or mesh.faces.min() < 0 or mesh.faces.max() >= len(mesh.vertices) for mesh in scene.geometry.values()
    ):
        raise GeneratorExecutionError("The generated GLB has missing or invalid geometry.")


def _publish_verified(key: str, data: bytes, digest: str) -> str:
    try:
        url = storage.save_file(key, data, "model/gltf-binary")
        mode = storage.storage_mode()
        if mode == "s3":
            saved = storage._get_s3().get_object(Bucket=settings.S3_BUCKET, Key=key)
            with saved["Body"] as stream:
                actual_digest = sha256(stream.read()).hexdigest()
        elif mode == "gcs":
            result = storage.read_staging_gcs_file(key)
            actual_digest = sha256(result[0]).hexdigest() if result else None
        else:
            actual_digest = sha256((Path(settings.LOCAL_STORAGE_DIR) / key).read_bytes()).hexdigest()
        if digest != actual_digest:
            raise ValueError("Published bytes differ from the prepared artifact")
        return url
    except Exception as exc:
        raise ArtifactPublicationError("Generated artifact publication needs to be retried.") from exc


def _lock_generation(db, project_id, scenario_id):
    lock_project(db, project_id)
    row = db.get(StructureGeneration, scenario_id, populate_existing=True)
    if row is None or row.project_id != project_id:
        raise FinalizationConflictError("The generation request is no longer available for this project.")
    return row


def finalize_generated_structure(db, project, generation: StructureGeneration, *, job_id=None, pre_persist_doc_transform=None) -> dict:
    from app.services.design.unified_router import UnifiedStructureRouter, restore_prepared

    project_id, scenario_id = project.id, generation.scenario_id
    if generation.state == "COMPLETE":
        return generation.result_json
    if generation.state == "CANCELLED":
        raise jobs.JobCancelledError("Job cancelled")
    if generation.state == "FAILED_FINAL":
        raise FinalizationConflictError("This generation reached a terminal failure.",
                                        details={"failure": generation.last_error_json})

    try:
        jobs.ensure_not_cancelled(job_id)
        private_store = _resolve_private_store() if generated_enabled() else None
        if generated_enabled() and private_store is None:
            raise ArtifactPublicationError("Unified generation requires a qualified private storage adapter in secure mode.")
        payload = generation.intent_json
        scenario = db.get(DesignScenario, scenario_id)
        prepared = restore_prepared(payload)
        if job_id:
            jobs.update_job(job_id, stage="generating_layout", message="Generating validated structure geometry")
        document, output = UnifiedStructureRouter.build_model(project, scenario, prepared)
        document.setdefault("metadata", {}).setdefault("cde_state", "WIP")
        document["metadata"].setdefault("cde_suitability", "S0")
        if pre_persist_doc_transform is not None:
            transformed = pre_persist_doc_transform(document)
            if transformed is not None:
                document = transformed
        enforce_pre_save_bim_qa(
            document,
            strict_catalog_identity=True,
            check_connectivity=True,
            check_clashes=True,
            check_rebar=True,
        )
        geometry = output["geometry_spec"]
        impact = calculate_revision_impact(document, jurisdiction=prepared.intent.design_basis.jurisdiction)
        from app.services.design.master_build_pipeline import build_0_to_100_stages
        stages = build_0_to_100_stages(document["components"], prepared.intent.subtype)
        document["metadata"]["build_stages"] = stages
        excavation = [obj for obj in geometry["objects"] if str(obj.get("layer", "")).lower() in {
            "excavation", "excavation_cut", "earthwork_excavation"}
            or "excavation_pit" == (obj.get("universal") or {}).get("construction", {}).get("assembly_role")]
        main = [obj for obj in geometry["objects"] if obj not in excavation] if excavation else geometry["objects"]
        artifacts = {"glb": generate_glb({**geometry, "objects": main}, strict=True)}
        if excavation:
            artifacts["excavation_glb"] = generate_glb({"objects": excavation}, strict=True)
        manifest = {}
        for kind, data in artifacts.items():
            validate_generated_glb(data)
            checksum = sha256(data).hexdigest()
            manifest[kind] = {"sha256": checksum, "size_bytes": len(data),
                              "key": f"projects/{project_id}/scenario_{scenario_id}/artifacts/{checksum}/{kind}.glb"}

        row = _lock_generation(db, project_id, scenario_id)
        if row.state == "COMPLETE":
            db.commit()
            return row.result_json
        if row.state == "CANCELLED":
            raise jobs.JobCancelledError("Job cancelled")
        if row.artifact_manifest_json and row.artifact_manifest_json != manifest:
            raise FinalizationConflictError("Retry produced different bytes for an existing artifact manifest.")
        row.artifact_manifest_json = manifest
        row.state = "PREPARED"
        db.commit()

        # Keep this database write lock through publication and row creation.
        # A crash leaves PREPARED and any complete objects are safe to replay by digest.
        row = _lock_generation(db, project_id, scenario_id)
        if row.state == "COMPLETE":
            db.commit()
            return row.result_json
        if row.state == "CANCELLED":
            raise jobs.JobCancelledError("Job cancelled")
        jobs.ensure_not_cancelled(job_id)
        if job_id:
            jobs.update_job(job_id, stage="saving_result", message="Publishing and verifying generated artifacts")
        row.state = "PUBLISHING"
        if private_store is not None:
            result = _persist_result(
                db, row, scenario, prepared, document, output, impact, stages, manifest,
                {kind: "/files/" + info["key"] for kind, info in manifest.items()},
                private_publish_artifacts=artifacts,
            )
            db.commit()
            for gf in db.query(GeneratedFile).filter_by(design_scenario_id=scenario.id).all():
                kind = gf.file_type
                if (
                    kind in artifacts
                    and isinstance(gf.metadata_json, dict)
                    and gf.metadata_json.get("key")
                    and gf.metadata_json.get("publication_state") != "PUBLISHED"
                ):
                    finish_generated(db, row.owner_id, row.project_id, gf.metadata_json["key"], artifacts[kind], private_store)
            return result
        urls = {kind: _publish_verified(info["key"], artifacts[kind], info["sha256"]) for kind, info in manifest.items()}
        jobs.ensure_not_cancelled(job_id)
        result = _persist_result(db, row, scenario, prepared, document, output, impact, stages, manifest, urls)
        db.commit()
        return result
    except jobs.JobCancelledError:
        db.rollback()
        row = _lock_generation(db, project_id, scenario_id)
        if row.state != "COMPLETE":
            row.state = "CANCELLED"
            row.dispatch_after = None
            db.get(DesignScenario, scenario_id).status = "cancelled"
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        error = exc if isinstance(exc, UnifiedRoutingError) else GeneratorExecutionError("Structure finalization failed.")
        row = _lock_generation(db, project_id, scenario_id)
        if row.state == "COMPLETE":
            db.commit()
            return row.result_json
        if row.state == "CANCELLED":
            db.commit()
            raise jobs.JobCancelledError("Job cancelled") from exc
        if (
            isinstance(exc, BimQaGateError)
            and row.job_id is None
            and row.artifact_manifest_json is None
            and row.result_json is None
        ):
            _discard_rejected_sync_generation(db, row, error)
            db.commit()
            raise
        row.attempts += 1
        row.last_error_json = error.as_dict()
        if isinstance(error, FinalizationConflictError) and row.artifact_manifest_json is not None:
            row.state = "RECONCILIATION_REQUIRED"
            row.dispatch_after = None
        elif isinstance(error, ArtifactPublicationError) and row.attempts < _MAX_ATTEMPTS:
            row.state = "FAILED_RETRYABLE"
            row.dispatch_after = _now() + _RETRY_DELAY if row.job_id else None
        else:
            row.state = "FAILED_FINAL"
            row.dispatch_after = None
            db.get(DesignScenario, scenario_id).status = "failed"
        db.commit()
        if error is exc:
            raise
        logger.exception("Unified generation finalization failed project=%s scenario=%s", project_id, scenario_id)
        raise error from exc


def _persist_result(
    db, row, scenario, prepared, document, output, impact, stages, manifest, urls, *,
    private_publish_artifacts: dict[str, bytes] | None = None,
):
    existing_rev = db.query(ModelRevision).filter_by(design_scenario_id=scenario.id).order_by(ModelRevision.id.desc()).first()
    if existing_rev is not None:
        revision = existing_rev
    else:
        from app.services.pipeline.command_service import ProjectCommandService
        revision = ProjectCommandService().commit_external_revision(
            db,
            project_id=row.project_id,
            scenario_id=scenario.id,
            actor_id=row.owner_id,
            service_identity="system_worker" if row.owner_id is None else None,
            document=document,
            source="ai_generate",
            action="finalization_pipeline",
            prompt=prepared.intent.brief or None,
            allow_in_collaborative_mode=False,
            validate_doc=False,
            bim_qa_mode="none",
            qa_bypass_reason="pre_validated_in_finalization_pipeline",
            commit=False,
        ).revision
    frame = prepared.site.coordinate_frame
    has_anchor = frame.origin_longitude is not None and frame.origin_latitude is not None
    placement_state = "REVIEW_REQUIRED" if has_anchor else "UNPLACED"
    if frame.vertical.elevation_m is not None:
        elev_resolution = (
            "VERIFIED"
            if frame.vertical.kind != "unknown" and bool(frame.vertical.datum_id and frame.vertical.source)
            else "UNVERIFIED"
        )
    else:
        elev_resolution = "UNKNOWN"
    if db.query(ModelPlacement).filter_by(model_revision_id=revision.id).first() is None:
        db.add(ModelPlacement(
            project_id=row.project_id, model_revision_id=revision.id,
            anchor_longitude=frame.origin_longitude if frame.origin_longitude is not None else 0.0,
            anchor_latitude=frame.origin_latitude if frame.origin_latitude is not None else 0.0,
            anchor_elevation=frame.vertical.elevation_m,
            placement_state=placement_state, elevation_resolution=elev_resolution,
            anchor_vertical_reference_json=frame.vertical.model_dump(mode="json"),
            elevation_provenance_json={"site_snapshot_hash": prepared.site.site_snapshot_hash},
        ))
    quantities = impact.get("quantities") or {}
    columns = {name: quantities[name] for name in ("concrete_m3", "cement_bags", "steel_kg", "rebar_kg",
               "excavation_m3", "backfill_m3", "formwork_sqm", "asphalt_m3", "pipe_length_m", "pipe_diameter_mm")
               if name in quantities}
    if db.query(QuantityEstimate).filter_by(model_revision_id=revision.id).first() is None:
        db.add(QuantityEstimate(design_scenario_id=scenario.id, model_revision_id=revision.id, **columns,
                                total_cost_estimate=impact.get("total_cost_estimate") or 0.0,
                                line_items_json=impact.get("line_items") or []))
    final_urls = dict(urls)
    for kind, file_url in urls.items():
        if db.query(GeneratedFile).filter_by(model_revision_id=revision.id, file_type=kind).first() is not None:
            continue
        if private_publish_artifacts is not None and kind in private_publish_artifacts:
            from app.services.private_publication import document_digest
            gf = reserve_generated(db, row.owner_id, row.project_id, scenario.id, revision.id, kind, document_digest(revision), private_publish_artifacts[kind])
            final_urls[kind] = gf.file_url
        else:
            db.add(GeneratedFile(project_id=row.project_id, design_scenario_id=scenario.id, model_revision_id=revision.id,
                                 file_type=kind, file_url=file_url, metadata_json={**manifest[kind], "frame": "local_meters"}))
    result = {"status": "completed", "scenario_id": scenario.id, "model_revision_id": revision.id,
              "revision_number": revision.revision_number, "final_glb_url": final_urls["glb"],
              "generation_mode": prepared.intent.generation_mode, "capability_id": prepared.capability.capability_id,
              "engineering_evaluation": output["engineering_evaluation"], "build_stages": stages,
              "ifc_export_url": f"/api/projects/{row.project_id}/exports/model.ifc?revision_id={revision.id}",
              "site_snapshot_hash": prepared.site.site_snapshot_hash, "generation_request_hash": row.generation_request_hash}
    if "excavation_glb" in final_urls:
        result["excavation_glb_url"] = final_urls["excavation_glb"]
    scenario.design_output_json = {**output, **result, "site_context": prepared.site.as_dict()}
    scenario.assumptions_json = ["Preliminary model. Defaults and missing inputs are recorded in the generation brief."]
    scenario.status = "completed"
    proj_row = db.get(Project, row.project_id)
    if proj_row is not None:
        proj_row.status = "designed"
    db.add(AuditLog(user_id=row.owner_id, project_id=row.project_id, action="generation.completed",
                    entity_type="model_revision", entity_id=str(revision.id),
                    metadata_json={"scenario_id": scenario.id, "generation_request_hash": row.generation_request_hash}))
    row.result_json = result
    row.state = "COMPLETE"
    row.dispatch_after = None
    return result


async def drain_unified_generation_outbox() -> None:
    """Recover jobs interrupted before enqueue or artifact publication."""
    from app.db.session import SessionLocal

    while True:
        await asyncio.sleep(15)
        try:
            with SessionLocal() as db:
                rows = db.scalars(select(StructureGeneration).where(
                    StructureGeneration.job_id.is_not(None), StructureGeneration.dispatch_after <= _now(),
                    StructureGeneration.state.in_(("PREPARING", "PREPARED", "FAILED_RETRYABLE")),
                ).order_by(StructureGeneration.dispatch_after).limit(20).with_for_update(skip_locked=True)).all()
                for row in rows:
                    row.dispatch_after = _now() + _RETRY_DELAY
                db.commit()
                for row in rows:
                    current = jobs.get_status(row.job_id)
                    enqueue_unified_generation(row, force=bool(current and not jobs.is_terminal(current)))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Unified generation outbox drain failed")
