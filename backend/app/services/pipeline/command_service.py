"""Single authoritative backend command service for the Collaborative Staged Project Pipeline.

Enforces RBAC + per-studio ownership, Stage 0 concept-approval gate, strong ETag / If-Match CAS
via `lock_project`, scoped `(project_id, actor_id, command_id)` idempotency, strict change-set
preservation (zero silent deletions), conflict-aware inverse-patch undo, and ordered `project_events`
emission for live SSE synchronization.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
from typing import Any, Callable
import uuid

logger = logging.getLogger(__name__)

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.project_access import (
    ALL_STUDIOS,
    require_project_access,
    require_project_capability,
    resolve_authorized_service_actor,
)
from app.db.models import (
    AuditLog,
    DesignScenario,
    GeneratedFile,
    ModelRevision,
    PipelineCommand,
    Project,
    ProjectEvent,
    ProjectHead,
    QuantityEstimate,
)
from app.domain.project_pipeline import (
    ApprovalBinding,
    ConceptApproveRequest,
    ConceptBaseline,
    ConceptDraftRequest,
    FinalReleaseRequest,
    OperationPatch,
    PartApproveRequest,
    PartExecuteRequest,
    PartPlanRequest,
    PartPreviewRequest,
    PartRejectRequest,
    PartReviseRequest,
    PartUndoRequest,
    PipelinePartPlan,
    PipelinePartRecord,
    ProjectPipelineState,
    QaCheckLedgerItem,
    ReleaseExportArtifact,
    RestoreSnapshotRequest,
    SharedInterfaceUpdateRequest,
    StudioId,
    ZoneAddRequest,
)
from app.services.assistant.storage import lock_project
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.editable_model import validate_document
from app.services.pipeline.part_slicers import (
    build_deterministic_part_preview,
    build_ghost_preview,
    build_part_components,
    catalog_parts_for_zone,
    part_key,
)


_UNSET: Any = object()


@dataclass(frozen=True)
class ExternalRevisionCommitResult:
    revision: ModelRevision
    head: ProjectHead
    etag: str
    event_sequence: int
    command_id: str
    quantities: dict[str, float]


def _resolve_actor_and_project(
    db: Session,
    *,
    project_id: int,
    actor_id: int | None,
    service_identity: str | None,
    enforce_access: bool,
    min_role: str,
    studio_id: str | None,
) -> tuple[Project, int, str, list[str], bool]:
    """Resolve authenticated actor or allowlisted service identity.

    Never automatically assigns ``project.user_id`` when ``actor_id`` is missing.
    """
    is_service = False
    if actor_id is None:
        if service_identity:
            svc_user = resolve_authorized_service_actor(db, service_identity)
            resolved_actor_id = int(svc_user.id)
            is_service = True
        else:
            raise HTTPException(
                status_code=401,
                detail={
                    "code": "MISSING_ACTOR_IDENTITY",
                    "message": "actor_id is required; provide an authorized user ID or an allowlisted service_identity.",
                },
            )
    else:
        resolved_actor_id = int(actor_id)

    if enforce_access and not is_service:
        project, role, allowed_studios = require_project_access(
            db,
            project_id,
            resolved_actor_id,
            min_role=min_role,  # type: ignore[arg-type]
            studio_id=studio_id,
        )
    else:
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        role = "service" if is_service else "owner"
        allowed_studios = list(ALL_STUDIOS)

    if is_service and resolved_actor_id == project.user_id:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "SERVICE_IDENTITY_OWNER_COLLISION",
                "message": "Service identity must be distinct from the project owner.",
            },
        )
    return project, resolved_actor_id, role, allowed_studios, is_service


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_etag(revision_id: int | None, document: dict[str, Any] | None) -> str:
    if not revision_id or document is None:
        return '"rev-0-empty"'
    return f'"rev-{revision_id}-{canonical_hash(document)[:12]}"'


def _normalize_etag(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val:
        return None
    if val.startswith("W/"):
        val = val[2:].strip()
    return val


def _check_preconditions(
    head: ProjectHead | None,
    *,
    if_match: str | None = None,
    expected_revision_id: int | None = None,
    changed_scope: str | None = None,
) -> None:
    cur_rev_id = head.head_revision_id if head else None
    cur_etag = head.head_etag if (head and head.head_etag) else '"rev-0-empty"'

    norm_if_match = _normalize_etag(if_match)
    if norm_if_match is not None and norm_if_match != "*":
        norm_cur = _normalize_etag(cur_etag)
        if norm_if_match != norm_cur and norm_if_match.strip('"') != (norm_cur or "").strip('"'):
            raise HTTPException(
                status_code=412,
                detail={
                    "code": "PRECONDITION_FAILED",
                    "message": "If-Match ETag does not match the current project head. Refresh and replan before retrying.",
                    "expected_etag": if_match,
                    "current_etag": cur_etag,
                    "current_head_revision_id": cur_rev_id,
                    "changed_scope": changed_scope,
                },
            )
    if expected_revision_id is not None and cur_rev_id != expected_revision_id:
        raise HTTPException(
            status_code=412,
            detail={
                "code": "PRECONDITION_FAILED",
                "message": "expected_revision_id does not match the current project head. Refresh and replan before retrying.",
                "expected_revision_id": expected_revision_id,
                "current_head_revision_id": cur_rev_id,
                "current_etag": cur_etag,
                "changed_scope": changed_scope,
            },
        )


def _compute_quantity_totals(document: dict[str, Any]) -> dict[str, float]:
    conc_m3 = 0.0
    steel_kg = 0.0
    pipe_len_m = 0.0
    asphalt_m3 = 0.0
    excav_m3 = 0.0
    for comp in document.get("components") or []:
        if not isinstance(comp, dict):
            continue
        if comp.get("visible") is False:
            continue
        u = comp.get("universal") or {}
        qty = u.get("quantities") or {}
        if qty.get("included") is False or (comp.get("quantity") or {}).get("included") is False:
            continue
        mat_fam = str((u.get("material") or {}).get("family") or comp.get("material_family") or "").lower()
        cat = str(comp.get("category") or "").lower()
        vol = float(qty.get("volume_m3") or 0.0)
        mass = float(qty.get("mass_kg") or 0.0)
        ln = float(qty.get("length_m") or 0.0)
        if "concrete" in mat_fam:
            conc_m3 += vol
        elif "steel" in mat_fam:
            steel_kg += mass
        elif "asphalt" in mat_fam:
            asphalt_m3 += vol
        elif "earthwork" in mat_fam:
            excav_m3 += vol
        if "pipe" in cat or "piping" in cat or "duct" in cat or "mep" in str((u.get("geometry") or {}).get("profile") or "").lower():
            pipe_len_m += ln
    return {
        "concrete_m3": round(conc_m3, 3),
        "steel_kg": round(steel_kg, 2),
        "pipe_length_m": round(pipe_len_m, 2),
        "asphalt_m3": round(asphalt_m3, 3),
        "excavation_m3": round(excav_m3, 3),
    }


def _check_idempotency(
    db: Session,
    project_id: int,
    actor_id: int,
    command_id: str,
    payload_hash: str,
) -> dict[str, Any] | None:
    existing = (
        db.query(PipelineCommand)
        .populate_existing()
        .filter(
            PipelineCommand.project_id == project_id,
            PipelineCommand.actor_id == actor_id,
            PipelineCommand.command_id == command_id,
        )
        .first()
    )
    if existing is None:
        return None
    if existing.payload_hash != payload_hash:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "IDEMPOTENCY_PAYLOAD_MISMATCH",
                "message": f"command_id '{command_id}' was already used with a different request payload.",
                "command_id": command_id,
            },
        )
    if existing.status == "succeeded" and isinstance(existing.response_json, dict):
        return deepcopy(existing.response_json)
    if existing.status == "failed":
        return None
    raise HTTPException(
        status_code=409,
        detail={
            "code": "COMMAND_IN_PROGRESS",
            "message": f"command_id '{command_id}' is currently running.",
            "command_id": command_id,
        },
    )


def _record_failed_command(
    db: Session,
    *,
    project_id: int,
    actor_id: int,
    command_id: str,
    action: str,
    payload_hash: str,
    base_revision_id: int | None,
    error_detail: dict[str, Any],
) -> None:
    """Persist a traceable failed PipelineCommand row outside any rolled-back transaction."""
    bind = db.get_bind()
    if bind is None:
        return
    SessionCls = sessionmaker(bind=bind, autoflush=False, autocommit=False)
    err_db = SessionCls()
    try:
        existing = (
            err_db.query(PipelineCommand)
            .filter(
                PipelineCommand.project_id == project_id,
                PipelineCommand.actor_id == actor_id,
                PipelineCommand.command_id == command_id,
            )
            .first()
        )
        if existing is None:
            row = PipelineCommand(
                project_id=project_id,
                actor_id=actor_id,
                command_id=command_id,
                action=action,
                payload_hash=payload_hash,
                base_revision_id=base_revision_id,
                result_revision_id=None,
                status="failed",
                error_json=error_detail,
            )
            err_db.add(row)
        else:
            existing.status = "failed"
            existing.error_json = error_detail
        err_db.commit()
    except Exception:
        err_db.rollback()
    finally:
        err_db.close()


def _base_document(project: Project, scenario_id: int, pipeline_state: ProjectPipelineState) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "project_id": project.id,
        "scenario_id": scenario_id,
        "project_type": project.project_type,
        "units": getattr(project, "units", None) or "metric",
        "origin": {
            "lng": float(getattr(project, "origin_lng", None) if getattr(project, "origin_lng", None) is not None else (getattr(project, "center_lng", None) or 0.0)),
            "lat": float(getattr(project, "origin_lat", None) if getattr(project, "origin_lat", None) is not None else (getattr(project, "center_lat", None) or 0.0)),
            "elevation_m": float(getattr(project, "offset_h_m", None) or 0.0),
            "heading_deg": 0.0,
        },
        "generator_parameters": {},
        "components": [],
        "metadata": {
            "source": "collaborative_pipeline",
            "frame": "local_enu_meters",
            "pipeline": pipeline_state.model_dump(mode="json"),
        },
    }


def _build_release_export_artifacts(
    db: Session,
    project_id: int,
    revision_id: int,
) -> list[dict[str, Any]]:
    """Build explicit revision-matched export artifact descriptors without false-pass."""
    existing_rows = (
        db.query(GeneratedFile.file_type, GeneratedFile.file_url, GeneratedFile.metadata_json)
        .filter(
            GeneratedFile.project_id == project_id,
            GeneratedFile.model_revision_id == revision_id,
        )
        .all()
    )
    existing_types: set[str] = set()
    for row in existing_rows:
        if not row or not row[0]:
            continue
        ftype = str(row[0]).strip().lower()
        furl = str(row[1] or "").strip()
        meta = row[2] if isinstance(row[2], dict) else {}
        if not furl:
            continue
        # Never report PENDING/FAILED/UNCOMMITTED private publication reservations as available.
        if "publication_state" in meta and meta.get("publication_state") != "PUBLISHED":
            continue
        if ftype == "private":
            kind = str(meta.get("generated_kind") or "").strip().lower()
            if kind:
                existing_types.add(kind)
        else:
            existing_types.add(ftype)
    specs: list[tuple[str, str, str, set[str]]] = [
        ("glb", "3D Model (GLB)", f"/api/projects/{project_id}/exports/model.glb?revision_id={revision_id}", {"glb", "model.glb"}),
        ("ifc", "BIM Model (IFC4)", f"/api/projects/{project_id}/exports/model.ifc?revision_id={revision_id}", {"ifc", "model.ifc"}),
        ("dstv", "Steel Fabrication (DSTV NC1)", f"/api/projects/{project_id}/exports/model.nc1?revision_id={revision_id}", {"dstv", "nc1", "model.nc1"}),
        ("landxml", "Civil Alignment (LandXML)", f"/api/projects/{project_id}/studios/civil/exports/landxml?revision_id={revision_id}", {"landxml"}),
    ]
    artifacts: list[dict[str, Any]] = []
    for fmt, label, url, aliases in specs:
        status = "available" if (existing_types & aliases) else "not_yet_generated"
        artifacts.append(
            ReleaseExportArtifact(
                format=fmt,  # type: ignore[arg-type]
                label=label,
                url=url,
                revision_id=revision_id,
                status=status,  # type: ignore[arg-type]
            ).model_dump(mode="json")
        )
    return artifacts


def _required_export_formats(doc: dict[str, Any] | None, state: ProjectPipelineState) -> list[str]:
    """Return the required export formats that must be verified PUBLISHED before release is complete."""
    required = ["glb", "ifc"]
    comps = (doc.get("components") or []) if isinstance(doc, dict) else []
    meta = (doc.get("metadata") or {}) if isinstance(doc, dict) else {}
    has_steel = any(
        isinstance(c, dict) and (
            (c.get("metadata") or {}).get("piece_mark")
            or (c.get("metadata") or {}).get("steel_profile")
            or (c.get("metadata") or {}).get("section_name")
        )
        for c in comps
    ) or any(z.typology in ("hangar", "industrial") for z in state.concept.zones)
    if has_steel:
        required.append("dstv")
    civ_snap = (meta.get("studios") or {}).get("civil") or {}
    align_spec = civ_snap.get("alignment_spec") or meta.get("alignment_spec")
    has_alignment = (isinstance(align_spec, dict) and bool(align_spec.get("pis_xy_m"))) or any(
        z.typology in ("road", "bridge", "civil_infra") for z in state.concept.zones
    )
    if has_alignment:
        required.append("landxml")
    return required


def _evaluate_release_completeness(
    db: Session,
    project_id: int,
    revision_id: int,
    doc: dict[str, Any] | None,
    state: ProjectPipelineState,
) -> tuple[list[dict[str, Any]], list[str], bool]:
    artifacts = _build_release_export_artifacts(db, project_id, revision_id)
    avail = {a["format"] for a in artifacts if a.get("status") == "available"}
    required = _required_export_formats(doc, state)
    missing = [fmt for fmt in required if fmt not in avail]
    return artifacts, missing, len(missing) == 0


def _evaluate_pipeline_governance_snapshot(
    doc: dict[str, Any],
    *,
    studio_id: str | None = None,
    state: ProjectPipelineState,
    qa_report: dict[str, Any] | None = None,
    studios: list[str] | None = None,
) -> dict[str, Any]:
    """Run real LOD check, independent verifier(s), and DesignReadinessStateMachine on a pipeline revision."""
    from app.services.governance import (
        DesignReadinessStateMachine,
        evaluate_lod_status,
        get_verifier,
    )

    comps = list(doc.get("components") or [])
    lod_info = evaluate_lod_status(comps)
    has_assumed = bool(state.concept.soil_source and str(state.concept.soil_source).upper() not in ("USER", "SITE_DATA"))
    qa_passed = bool((qa_report or {}).get("passed", False)) if qa_report is not None else False
    counts = (qa_report or {}).get("counts") or {}

    if studios:
        active_studios = list(dict.fromkeys(str(s) for s in studios if s))
    elif studio_id:
        active_studios = [studio_id]
    else:
        part_studios = [
            str(p.owner_studio)
            for p in state.parts.values()
            if p.state != "inapplicable" and p.component_ids
        ]
        zone_studios = [str(z.primary_studio) for z in (state.concept.zones or []) if z.primary_studio]
        active_studios = list(dict.fromkeys(part_studios or zone_studios or ["structural"]))

    primary_studio = active_studios[0]
    has_steel = any(
        isinstance(c, dict)
        and (
            (c.get("metadata") or {}).get("steel_profile")
            or (((c.get("universal") or {}).get("material") or {}).get("family") == "steel" and str(c.get("category") or "").lower() not in ("rebar", "connections", "bolts"))
        )
        for c in comps
    ) or any(str(z.typology or "").lower() in ("hangar", "industrial") for z in (state.concept.zones or []))

    studio_verifications: dict[str, dict[str, Any]] = {}
    verifier_result = None
    verifier_passed = True
    has_verifier_discrepancy = False
    doc_meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    solved_physics = doc.get("solved_physics") if isinstance(doc.get("solved_physics"), dict) else {}
    persisted_solver_results = (
        doc_meta.get("solver_results")
        if isinstance(doc_meta.get("solver_results"), dict)
        else (solved_physics.get("solver_results") if isinstance(solved_physics.get("solver_results"), dict) else {})
    )
    for sid in active_studios:
        discipline: str | None = ("steel" if has_steel else "rcc") if sid == "structural" else None
        studio_solver_in = (
            persisted_solver_results.get(sid)
            if isinstance(persisted_solver_results.get(sid), dict)
            else persisted_solver_results
        )
        try:
            verifier = get_verifier(sid, discipline=discipline)
            res = verifier.verify(doc, {"studio_id": sid, "soil_sbc_kpa": state.concept.soil_sbc_kpa}, studio_solver_in)
            passed = bool(res.passed)
            if not passed and (len(res.deltas) > 0 or bool(studio_solver_in)):
                has_verifier_discrepancy = True
            studio_verifications[sid] = {
                "passed": passed,
                "discipline": discipline,
                "blockers": list(getattr(res, "blockers", []) or []),
            }
            if sid == primary_studio:
                verifier_result = res
            if not passed:
                verifier_passed = False
        except Exception as exc:
            has_verifier_discrepancy = True
            studio_verifications[sid] = {
                "passed": False,
                "discipline": discipline,
                "blockers": [str(exc) or f"Independent verifier failed for studio '{sid}'."],
            }
            verifier_passed = False

    urs: list[float] = []
    for c in comps:
        if not isinstance(c, dict):
            continue
        c_meta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
        u_bim = (c.get("universal") or {}).get("bim") if isinstance(c.get("universal"), dict) else {}
        u_bim_props = u_bim.get("properties") if isinstance(u_bim, dict) and isinstance(u_bim.get("properties"), dict) else {}
        cand_ur = (
            u_bim_props.get("CodeUtilizationRatio")
            if u_bim_props.get("CodeUtilizationRatio") is not None
            else (c_meta.get("utilization_ratio") if c_meta.get("utilization_ratio") is not None else c_meta.get("UR_max"))
        )
        if cand_ur is not None and not isinstance(cand_ur, bool):
            try:
                f_ur = float(cand_ur)
                if math.isfinite(f_ur):
                    urs.append(f_ur)
            except (TypeError, ValueError):
                pass
    max_ur = max(urs) if urs else None

    so2_info = solved_physics.get("second_order_solver") if isinstance(solved_physics.get("second_order_solver"), dict) else {}
    solver_meta = doc_meta.get("solver_meta") if isinstance(doc_meta.get("solver_meta"), dict) else {}
    if solver_meta:
        solver_converged = bool(solver_meta.get("converged")) and int(solver_meta.get("convergence_code", 0)) == 0
    elif so2_info:
        solver_converged = bool(so2_info.get("converged")) and bool(so2_info.get("equilibrium_verified"))
    elif persisted_solver_results:
        solver_converged = bool(persisted_solver_results.get("converged", False)) and int(persisted_solver_results.get("convergence_code", 0)) == 0
    else:
        solver_converged = False

    ids_passed = False
    ids_status = "PENDING"
    if comps and qa_passed:
        try:
            from app.services.exports.ids_validator import validate_ifc_against_ids
            from app.services.exports.ifc_export import generate_ifc

            ifc_bytes = generate_ifc(doc, project_name=str(doc.get("project_name") or "StruvoCivil Pipeline"))
            ids_res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
            ids_passed = bool(ids_res.get("passed"))
            ids_status = "PASSED" if ids_passed else "FAILED"
        except Exception:
            ids_passed = False
            ids_status = "PENDING"

    readiness_state, blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=bool(comps),
        lod_detailed=bool(lod_info["lod_detailed"]),
        has_assumed_inputs=has_assumed,
        bim_qa_passed=qa_passed,
        critical_clashes=int(counts.get("bim_clashes", 0)),
        floating_parts=int(counts.get("structural_connectivity", 0)),
        ids_passed=ids_passed,
        solver_converged=solver_converged,
        max_utilization=max_ur,
        independent_verification=verifier_result if verifier_passed else None,
        compliance_claim_allowed=bool(qa_passed and verifier_passed and ids_passed and not has_assumed),
    )
    snap = {
        "readiness_state": readiness_state,
        "readiness_blockers": blockers,
        "lod_level": int(lod_info["lod_level"]),
        "lod_detailed": bool(lod_info["lod_detailed"]),
        "lod_counts": lod_info.get("counts") or {},
        "verifier_studio": primary_studio,
        "verifier_studios": active_studios,
        "studio_verifications": studio_verifications,
        "verifier_passed": verifier_passed,
        "has_verifier_discrepancy": has_verifier_discrepancy,
        "solver_converged": solver_converged,
        "ids_passed": ids_passed,
        "ids_status": ids_status,
        "max_utilization": round(max_ur, 4) if max_ur is not None else None,
        "evaluated_at": _utcnow_iso(),
    }
    doc.setdefault("metadata", {})["governance_readiness"] = snap
    doc["metadata"]["ids_validation"] = {
        "passed": ids_passed,
        "ruleset": "verified_v2",
        "status": ids_status,
    }
    doc["metadata"]["solver_meta"] = {
        "converged": solver_converged,
        "convergence_code": 0 if solver_converged else 1,
    }
    return snap


def _load_head_and_state(
    db: Session,
    project_id: int,
) -> tuple[ProjectHead | None, ModelRevision | None, dict[str, Any] | None, ProjectPipelineState | None]:
    head = db.get(ProjectHead, project_id, populate_existing=True)
    if head is None or head.head_revision_id is None:
        return head, None, None, None
    rev = db.get(ModelRevision, head.head_revision_id, populate_existing=True)
    if rev is None or not isinstance(rev.document_json, dict):
        return head, rev, None, None
    doc = deepcopy(rev.document_json)
    p_raw = (doc.get("metadata") or {}).get("pipeline")
    if not isinstance(p_raw, dict):
        return head, rev, doc, None
    return head, rev, doc, ProjectPipelineState.model_validate(p_raw)


def _unlock_eligible_parts(state: ProjectPipelineState) -> list[str]:
    unlocked: list[str] = []
    if state.concept.status != "approved":
        return unlocked
    for key, part in state.parts.items():
        if part.state != "locked":
            continue
        prereqs_ok = all(
            (state.parts.get(pk) is not None and state.parts[pk].state in ("approved", "inapplicable"))
            for pk in part.prerequisites
        )
        if prereqs_ok:
            part.state = "pending"
            unlocked.append(key)
    return unlocked


def _mark_dependents_stale(
    state: ProjectPipelineState,
    *,
    trigger_key: str,
    reason: str,
    include_upstream_foundations: bool = False,
) -> list[str]:
    stale_keys: list[str] = []
    queue = [trigger_key]
    visited = {trigger_key}
    while queue:
        cur = queue.pop(0)
        for key, part in state.parts.items():
            if key in visited:
                continue
            if cur in part.prerequisites:
                visited.add(key)
                if part.state in ("approved", "awaiting_review", "planned"):
                    part.state = "stale"
                    part.stale_reason = reason
                    part.updated_at = _utcnow_iso()
                    stale_keys.append(key)
                queue.append(key)
    if include_upstream_foundations and ":" in trigger_key:
        zid, pid = trigger_key.split(":", 1)
        if pid in ("1b_primary_frame", "2c_rooms_partitions"):
            ftg_key = part_key(zid, "1a_foundations")
            ftg = state.parts.get(ftg_key)
            if ftg is not None and ftg.state in ("approved", "awaiting_review", "planned") and ftg_key not in stale_keys:
                ftg.state = "stale"
                ftg.stale_reason = reason
                ftg.updated_at = _utcnow_iso()
                stale_keys.append(ftg_key)
    return stale_keys


def _component_owner_scope(comp: dict[str, Any]) -> tuple[str | None, str | None, str | None, str | None]:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    own = meta.get("ownership") if isinstance(meta.get("ownership"), dict) else {}
    return (
        own.get("zone_id") or meta.get("zone_id"),
        own.get("owner_studio") or meta.get("owner_studio"),
        own.get("part_id") or meta.get("part_id"),
        own.get("source"),
    )


def _commit_revision_atomic(
    db: Session,
    *,
    project: Project,
    head: ProjectHead,
    scenario_id: int,
    actor_id: int,
    command_id: str,
    action: str,
    payload_hash: str,
    base_revision_id: int | None,
    document: dict[str, Any],
    event_type: str,
    zone_id: str | None = None,
    studio_id: str | None = None,
    part_id: str | None = None,
    operation_patch: OperationPatch | None = None,
    event_payload: dict[str, Any] | None = None,
    response_builder: Callable[[ModelRevision, str, int], dict[str, Any]] | None = None,
    pre_commit_hook: Callable[[Session], None] | None = None,
    after_flush_doc_updater: Callable[[ModelRevision, dict[str, Any]], None] | None = None,
    commit: bool = True,
    emit_event: bool = True,
) -> tuple[dict[str, Any], str]:
    """Commit new ModelRevision, QuantityEstimate, AuditLog, PipelineCommand, ProjectHead, ProjectEvent."""
    latest_in_scen = (
        db.query(ModelRevision)
        .filter(ModelRevision.design_scenario_id == scenario_id)
        .order_by(ModelRevision.revision_number.desc())
        .first()
    )
    next_rev_num = (int(latest_in_scen.revision_number) + 1) if (latest_in_scen and latest_in_scen.revision_number) else 1
    document["schema_version"] = 1
    document["project_id"] = project.id
    document["scenario_id"] = scenario_id
    document["project_type"] = project.project_type

    val_errors = validate_document(
        document,
        project_id=project.id,
        scenario_id=scenario_id,
        project_type=project.project_type,
    )
    if val_errors:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_DOCUMENT", "message": "; ".join(val_errors), "errors": val_errors},
        )

    rev = ModelRevision(
        project_id=project.id,
        design_scenario_id=scenario_id,
        revision_number=next_rev_num,
        document_json=document,
        source="collaborative_pipeline",
        prompt=f"{action} {zone_id or ''}:{part_id or ''}".strip(),
        user_id=actor_id,
    )
    db.add(rev)
    db.flush()

    if after_flush_doc_updater is not None:
        after_flush_doc_updater(rev, document)
        rev.document_json = document
        flag_modified(rev, "document_json")

    new_etag = make_etag(rev.id, document)
    qtots = _compute_quantity_totals(document)
    q_row = QuantityEstimate(
        design_scenario_id=scenario_id,
        model_revision_id=rev.id,
        concrete_m3=qtots["concrete_m3"],
        steel_kg=qtots["steel_kg"],
        pipe_length_m=qtots["pipe_length_m"],
        asphalt_m3=qtots["asphalt_m3"],
        excavation_m3=qtots["excavation_m3"],
        line_items_json=[],
    )
    db.add(q_row)

    head.canonical_scenario_id = scenario_id
    head.head_revision_id = rev.id
    head.head_etag = new_etag
    if emit_event:
        head.event_sequence = int(head.event_sequence or 0) + 1
    seq = int(head.event_sequence or 0)

    patch_dump = None
    if operation_patch is not None:
        operation_patch.result_revision_id = rev.id
        patch_dump = operation_patch.model_dump(mode="json")

    response_data = (
        response_builder(rev, new_etag, seq)
        if response_builder is not None
        else {
            "project_id": project.id,
            "revision_id": rev.id,
            "revision_number": rev.revision_number,
            "etag": new_etag,
            "event_sequence": seq,
            "action": action,
            "quantities": qtots,
        }
    )

    existing_failed = (
        db.query(PipelineCommand)
        .filter(
            PipelineCommand.project_id == project.id,
            PipelineCommand.actor_id == actor_id,
            PipelineCommand.command_id == command_id,
            PipelineCommand.status == "failed",
        )
        .first()
    )
    if existing_failed is not None:
        existing_failed.action = action
        existing_failed.payload_hash = payload_hash
        existing_failed.base_revision_id = base_revision_id
        existing_failed.result_revision_id = rev.id
        existing_failed.status = "succeeded"
        existing_failed.operation_patch_json = patch_dump
        existing_failed.response_json = response_data
        existing_failed.error_json = None
    else:
        cmd_row = PipelineCommand(
            project_id=project.id,
            actor_id=actor_id,
            command_id=command_id,
            action=action,
            payload_hash=payload_hash,
            base_revision_id=base_revision_id,
            result_revision_id=rev.id,
            status="succeeded",
            operation_patch_json=patch_dump,
            response_json=response_data,
        )
        db.add(cmd_row)

    if emit_event:
        ev = ProjectEvent(
            project_id=project.id,
            sequence=seq,
            event_type=event_type,
            revision_id=rev.id,
            etag=new_etag,
            actor_id=actor_id,
            zone_id=zone_id,
            studio_id=studio_id,
            part_id=part_id,
            payload_json=event_payload or {"action": action, "revision_id": rev.id},
        )
        db.add(ev)

    audit = AuditLog(
        user_id=actor_id,
        project_id=project.id,
        action=f"pipeline.{action}",
        entity_type="model_revision",
        entity_id=str(rev.id),
        metadata_json={"command_id": command_id, "zone_id": zone_id, "part_id": part_id, "studio_id": studio_id},
    )
    db.add(audit)

    if pre_commit_hook is not None:
        pre_commit_hook(db)

    if commit:
        db.commit()
    else:
        db.flush()
    return response_data, new_etag


class ProjectCommandService:
    """Stateless command service; accepts optional builder/hook overrides for deterministic testing."""

    def __init__(
        self,
        *,
        part_builder: Callable[..., tuple[list[dict[str, Any]], dict[str, Any]]] | None = None,
        qa_evaluator: Callable[..., dict[str, Any]] | None = None,
        pre_commit_hook: Callable[[Session], None] | None = None,
    ) -> None:
        self._part_builder = part_builder or build_part_components
        self._qa_evaluator = qa_evaluator or evaluate_pre_save_bim_qa
        self._pre_commit_hook = pre_commit_hook

    def get_state(self, db: Session, project_id: int, user_id: int) -> tuple[dict[str, Any], str]:
        project, role, allowed_studios = require_project_access(db, project_id, user_id, min_role="viewer")
        head, rev, doc, state = _load_head_and_state(db, project.id)
        etag = head.head_etag if (head and head.head_etag) else '"rev-0-empty"'
        if state is not None and state.final_release_approved and state.final_release_revision_id is not None:
            refreshed, missing, is_complete = _evaluate_release_completeness(
                db, project.id, state.final_release_revision_id, doc, state
            )
            state.final_release_artifacts = [ReleaseExportArtifact.model_validate(a) for a in refreshed]
            state.missing_required_exports = missing
            state.final_release_complete = is_complete
            state.final_release_status = "complete" if is_complete else "pending_exports"
        payload = {
            "project_id": project.id,
            "collaborative_mode": bool(head.collaborative_mode) if head else False,
            "canonical_scenario_id": head.canonical_scenario_id if head else None,
            "head_revision_id": rev.id if rev else None,
            "head_revision_number": rev.revision_number if rev else None,
            "etag": etag,
            "event_sequence": int(head.event_sequence) if head else 0,
            "actor_role": role,
            "actor_allowed_studios": allowed_studios,
            "pipeline": state.model_dump(mode="json") if state else None,
            "quantities": _compute_quantity_totals(doc) if doc else {},
        }
        return payload, etag

    def commit_external_revision(
        self,
        db: Session,
        *,
        project_id: int,
        scenario_id: int,
        actor_id: int | None,
        document: dict[str, Any],
        source: str,
        action: str,
        event_type: str = "model.revision_saved",
        prompt: str | None = None,
        studio_id: str | None = None,
        min_role: str = "editor",
        enforce_access: bool = True,
        service_identity: str | None = None,
        command_id: str | None = None,
        if_match: str | None = None,
        expected_revision_id: int | None = None,
        expected_scenario_base_revision_id: Any = _UNSET,
        allow_in_collaborative_mode: bool = False,
        preserve_pipeline_metadata: bool = True,
        normalize_document: bool = True,
        validate_doc: bool = True,
        bim_qa_mode: str = "enforce",
        qa_bypass_reason: str | None = None,
        bim_qa_kwargs: dict[str, Any] | None = None,
        compute_quantity_estimate: bool = False,
        audit_action: str | None = None,
        event_payload: dict[str, Any] | None = None,
        after_flush_doc_updater: Callable[[ModelRevision, dict[str, Any]], None] | None = None,
        after_flush_hook: Callable[[ModelRevision, dict[str, Any]], None] | None = None,
        pre_commit_hook: Callable[[Session], None] | None = None,
        commit: bool = True,
        emit_event: bool = True,
    ) -> ExternalRevisionCommitResult:
        """Single authoritative gateway for all external ModelRevision writes."""
        project, resolved_actor_id, actor_role, actor_allowed_studios, is_service = _resolve_actor_and_project(
            db,
            project_id=project_id,
            actor_id=actor_id,
            service_identity=service_identity,
            enforce_access=enforce_access,
            min_role=min_role,
            studio_id=studio_id,
        )

        scenario = db.get(DesignScenario, scenario_id)
        if scenario is None or scenario.project_id != project.id:
            raise HTTPException(status_code=404, detail="Design scenario not found")

        lock_project(db, project.id)

        eff_command_id = command_id or f"ext-{action}-{uuid.uuid4().hex[:16]}"
        doc_hash = canonical_hash(document)
        payload_hash = canonical_hash({"action": action, "scenario_id": scenario_id, "source": source, "doc_hash": doc_hash})
        replay = _check_idempotency(db, project.id, resolved_actor_id, eff_command_id, payload_hash)
        if replay is not None:
            replay_rev = db.get(ModelRevision, replay.get("revision_id"), populate_existing=True)
            replay_head = db.get(ProjectHead, project.id, populate_existing=True)
            if replay_rev is not None and replay_head is not None:
                return ExternalRevisionCommitResult(
                    revision=replay_rev,
                    head=replay_head,
                    etag=str(replay.get("etag") or replay_head.head_etag),
                    event_sequence=int(replay.get("event_sequence") or replay_head.event_sequence),
                    command_id=eff_command_id,
                    quantities=dict(replay.get("quantities") or {}),
                )

        head = db.get(ProjectHead, project.id, populate_existing=True)
        if head is None:
            head = ProjectHead(
                project_id=project.id,
                canonical_scenario_id=scenario_id,
                head_revision_id=None,
                head_etag="",
                collaborative_mode=False,
                event_sequence=0,
            )
            db.add(head)
            db.flush()

        _check_preconditions(head, if_match=if_match, expected_revision_id=expected_revision_id, changed_scope=action)

        if head.collaborative_mode and not allow_in_collaborative_mode:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "COLLABORATIVE_REPLACE_DISABLED",
                    "message": "Whole-scene replace is disabled while collaborative pipeline mode is active. Use scoped part commands instead.",
                },
            )

        latest_in_scen = (
            db.query(ModelRevision)
            .filter(ModelRevision.design_scenario_id == scenario_id)
            .order_by(ModelRevision.revision_number.desc())
            .first()
        )
        if expected_scenario_base_revision_id is not _UNSET:
            latest_id = latest_in_scen.id if latest_in_scen is not None else None
            if latest_id != expected_scenario_base_revision_id:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "STALE_BASE_REVISION",
                        "message": "Scenario has a newer revision than base_revision_id. Reload latest revision and retry.",
                        "expected_base_revision_id": expected_scenario_base_revision_id,
                        "current_latest_revision_id": latest_id,
                    },
                )

        doc = deepcopy(document)
        if normalize_document:
            doc["schema_version"] = 1
            doc["project_id"] = project.id
            doc["scenario_id"] = scenario_id
            doc["project_type"] = project.project_type

            if head.collaborative_mode and preserve_pipeline_metadata and head.head_revision_id:
                prev_rev = db.get(ModelRevision, head.head_revision_id, populate_existing=True)
                if prev_rev is not None and isinstance(prev_rev.document_json, dict):
                    prev_pipeline = (prev_rev.document_json.get("metadata") or {}).get("pipeline")
                    if isinstance(prev_pipeline, dict):
                        # External writers do not own pipeline state transitions; always restore
                        # authoritative prev_pipeline so clients cannot forge approvals/release state.
                        doc.setdefault("metadata", {})["pipeline"] = deepcopy(prev_pipeline)
                        if not is_service and actor_role != "owner":
                            prev_comps = {
                                c["id"]: c for c in (prev_rev.document_json.get("components") or [])
                                if isinstance(c, dict) and c.get("id")
                            }
                            new_comps = {
                                c["id"]: c for c in (doc.get("components") or [])
                                if isinstance(c, dict) and c.get("id")
                            }
                            parts_map = prev_pipeline.get("parts") if isinstance(prev_pipeline.get("parts"), dict) else {}
                            for cid, pcomp in prev_comps.items():
                                oz, os_, op, _ = _component_owner_scope(pcomp)
                                if not (oz and os_ and op):
                                    continue
                                pk_ = f"{oz}:{op}"
                                part_state = (parts_map.get(pk_) or {}).get("state") if isinstance(parts_map.get(pk_), dict) else None
                                ncomp = new_comps.get(cid)
                                changed = ncomp is None or canonical_hash(ncomp) != canonical_hash(pcomp)
                                if changed and (os_ not in actor_allowed_studios or part_state == "approved"):
                                    raise HTTPException(
                                        status_code=403,
                                        detail={
                                            "code": "OWNERSHIP_VIOLATION",
                                            "message": f"Cannot modify or delete component '{cid}' owned by '{os_}' (part '{pk_}', state='{part_state}').",
                                        },
                                    )

        if validate_doc:
            val_errors = validate_document(
                doc,
                project_id=project.id,
                scenario_id=scenario_id,
                project_type=project.project_type,
            )
            if val_errors:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "INVALID_DOCUMENT", "message": "; ".join(val_errors), "errors": val_errors},
                )

        qa_report: dict[str, Any] | None = None
        if bim_qa_mode == "none":
            if not (qa_bypass_reason and qa_bypass_reason.strip()):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "QA_BYPASS_REASON_REQUIRED",
                        "message": "bim_qa_mode='none' is disabled by default; provide a non-empty qa_bypass_reason for explicit non-engineering bypasses.",
                    },
                )
        elif bim_qa_mode in ("enforce", "warn"):
            qa_kw = dict(bim_qa_kwargs or {})
            qa_kw.setdefault("strict_catalog_identity", True)
            qa_report = self._qa_evaluator(doc, **qa_kw)
            if not qa_report.get("passed", False):
                if bim_qa_mode == "enforce":
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "BIM_QA_FAILED",
                            "message": "6-Gate Pre-Save BIM QA failed on candidate document.",
                            "qa_report": qa_report,
                        },
                    )
                logger.warning(
                    "BIM QA warning on project=%s action=%s: %s",
                    project.id,
                    action,
                    qa_report.get("summary") or "failed",
                )
        else:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_BIM_QA_MODE", "message": f"Invalid bim_qa_mode '{bim_qa_mode}'."},
            )

        next_rev_num = (int(latest_in_scen.revision_number) + 1) if (latest_in_scen and latest_in_scen.revision_number) else 1
        base_rev_id = head.head_revision_id
        qtots = _compute_quantity_totals(doc) if isinstance(doc, dict) else {}
        rev = ModelRevision(
            project_id=project.id,
            design_scenario_id=scenario_id,
            revision_number=next_rev_num,
            document_json=doc,
            source=source,
            prompt=prompt,
            user_id=resolved_actor_id,
        )
        db.add(rev)
        db.flush()

        if after_flush_doc_updater is not None:
            after_flush_doc_updater(rev, doc)
            rev.document_json = doc
            flag_modified(rev, "document_json")
            db.flush()

        from app.services.design.editable_model import offload_zone_blobs

        if isinstance(doc, dict) and doc.get("occurrence_patterns"):
            rev.document_json = offload_zone_blobs(db, project.id, rev.id, doc, commit=False)
            flag_modified(rev, "document_json")
            db.flush()

        if after_flush_hook is not None:
            after_flush_hook(rev, doc)
            if normalize_document:
                rev.document_json = (
                    offload_zone_blobs(db, project.id, rev.id, doc, commit=False)
                    if isinstance(doc, dict) and doc.get("occurrence_patterns")
                    else doc
                )
                flag_modified(rev, "document_json")

        new_etag = make_etag(rev.id, rev.document_json)
        if compute_quantity_estimate:
            q_row = QuantityEstimate(
                design_scenario_id=scenario_id,
                model_revision_id=rev.id,
                concrete_m3=qtots.get("concrete_m3", 0.0),
                steel_kg=qtots.get("steel_kg", 0.0),
                pipe_length_m=qtots.get("pipe_length_m", 0.0),
                asphalt_m3=qtots.get("asphalt_m3", 0.0),
                excavation_m3=qtots.get("excavation_m3", 0.0),
                line_items_json=[],
            )
            db.add(q_row)

        if head.canonical_scenario_id is None:
            head.canonical_scenario_id = scenario_id
        head.head_revision_id = rev.id
        head.head_etag = new_etag
        if emit_event:
            head.event_sequence = int(head.event_sequence or 0) + 1
        seq = int(head.event_sequence or 0)

        resp_summary = {
            "project_id": project.id,
            "revision_id": rev.id,
            "revision_number": rev.revision_number,
            "etag": new_etag,
            "event_sequence": seq,
            "action": action,
            "quantities": qtots,
        }
        existing_failed = (
            db.query(PipelineCommand)
            .filter(
                PipelineCommand.project_id == project.id,
                PipelineCommand.actor_id == resolved_actor_id,
                PipelineCommand.command_id == eff_command_id,
                PipelineCommand.status == "failed",
            )
            .first()
        )
        if existing_failed is not None:
            existing_failed.action = action[:64]
            existing_failed.payload_hash = payload_hash
            existing_failed.base_revision_id = base_rev_id
            existing_failed.result_revision_id = rev.id
            existing_failed.status = "succeeded"
            existing_failed.response_json = resp_summary
            existing_failed.error_json = None
        else:
            cmd_row = PipelineCommand(
                project_id=project.id,
                actor_id=resolved_actor_id,
                command_id=eff_command_id,
                action=action[:64],
                payload_hash=payload_hash,
                base_revision_id=base_rev_id,
                result_revision_id=rev.id,
                status="succeeded",
                response_json=resp_summary,
            )
            db.add(cmd_row)

        if emit_event:
            ev = ProjectEvent(
                project_id=project.id,
                sequence=seq,
                event_type=event_type[:64],
                revision_id=rev.id,
                etag=new_etag,
                actor_id=resolved_actor_id,
                studio_id=studio_id,
                payload_json=event_payload if event_payload is not None else {"action": action, "source": source, "revision_id": rev.id},
            )
            db.add(ev)

        audit_meta: dict[str, Any] = {
            "command_id": eff_command_id,
            "action": action,
            "source": source,
            "studio_id": studio_id,
            "bim_qa_mode": bim_qa_mode,
        }
        if is_service:
            audit_meta["actor_type"] = "service"
            audit_meta["service_identity"] = service_identity
        if qa_bypass_reason:
            audit_meta["qa_bypass_reason"] = qa_bypass_reason
        if qa_report is not None:
            audit_meta["bim_qa_passed"] = bool(qa_report.get("passed", False))
            if not qa_report.get("passed", False) and qa_report.get("summary"):
                audit_meta["bim_qa_summary"] = str(qa_report["summary"])[:500]
        db.add(
            AuditLog(
                user_id=resolved_actor_id,
                project_id=project.id,
                action=(audit_action or f"model.{action}")[:64],
                entity_type="model_revision",
                entity_id=str(rev.id),
                metadata_json=audit_meta,
            )
        )

        if pre_commit_hook is not None:
            pre_commit_hook(db)

        if commit:
            db.commit()
        else:
            db.flush()

        return ExternalRevisionCommitResult(
            revision=rev,
            head=head,
            etag=new_etag,
            event_sequence=seq,
            command_id=eff_command_id,
            quantities=qtots,
        )

    def record_dag_propagation(
        self,
        db: Session,
        *,
        project_id: int,
        actor_id: int | None,
        trigger_node: str,
        trigger_studio: str,
        dirty_nodes: list[str],
        affected_studios: list[str],
        recalculated_nodes: list[str],
        service_identity: str | None = None,
        enforce_access: bool = True,
        commit: bool = True,
        emit_event: bool = True,
    ) -> int:
        """Record a locked `dag.propagated` ProjectEvent without mutating any ModelRevision.document_json."""
        project, resolved_actor_id, _, _, is_service = _resolve_actor_and_project(
            db,
            project_id=project_id,
            actor_id=actor_id,
            service_identity=service_identity,
            enforce_access=enforce_access,
            min_role="editor",
            studio_id=trigger_studio if trigger_studio in ALL_STUDIOS else None,
        )
        lock_project(db, project.id)
        head = db.get(ProjectHead, project.id, populate_existing=True)
        if head is None:
            head = ProjectHead(
                project_id=project.id,
                head_revision_id=None,
                head_etag="",
                collaborative_mode=False,
                event_sequence=0,
            )
            db.add(head)
            db.flush()
        if emit_event:
            head.event_sequence = int(head.event_sequence or 0) + 1
            seq = head.event_sequence
            payload = {
                "trigger_node": trigger_node,
                "trigger_studio": trigger_studio,
                "dirty_nodes": list(dirty_nodes),
                "affected_studios": list(affected_studios),
                "recalculated_nodes": list(recalculated_nodes),
                "recorded_at": _utcnow_iso(),
                "actor_type": "service" if is_service else "user",
            }
            db.add(
                ProjectEvent(
                    project_id=project.id,
                    sequence=seq,
                    event_type="dag.propagated",
                    revision_id=head.head_revision_id,
                    etag=head.head_etag or '"rev-0-empty"',
                    actor_id=resolved_actor_id,
                    studio_id=trigger_studio if trigger_studio in ALL_STUDIOS else None,
                    payload_json=payload,
                )
            )
        else:
            seq = int(head.event_sequence or 0)
        if commit:
            db.commit()
        else:
            db.flush()
        return seq

    def draft_concept(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: ConceptDraftRequest,
        *,
        if_match: str | None = None,
        commit: bool = True,
        emit_event: bool = True,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="editor")
        payload_hash = canonical_hash({"action": "concept_draft", **req.model_dump(mode="json", exclude={"command_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head = db.get(ProjectHead, project.id, populate_existing=True)
        if head is not None and head.head_revision_id is not None:
            _check_preconditions(head, if_match=if_match)

        if head is None:
            scenario = DesignScenario(
                project_id=project.id,
                name="Collaborative Pipeline Canonical Scenario",
                input_parameters_json={"source": "collaborative_pipeline"},
                design_output_json={},
                assumptions_json=[],
                status="draft",
            )
            db.add(scenario)
            db.flush()
            head = ProjectHead(
                project_id=project.id,
                canonical_scenario_id=scenario.id,
                head_revision_id=None,
                head_etag='"rev-0-empty"',
                collaborative_mode=True,
                event_sequence=0,
            )
            db.add(head)
            db.flush()
        else:
            head.collaborative_mode = True
            if head.canonical_scenario_id is None:
                scenario = DesignScenario(
                    project_id=project.id,
                    name="Collaborative Pipeline Canonical Scenario",
                    input_parameters_json={"source": "collaborative_pipeline"},
                    design_output_json={},
                    assumptions_json=[],
                    status="draft",
                )
                db.add(scenario)
                db.flush()
                head.canonical_scenario_id = scenario.id

        baseline_id = f"concept-{project.id}-{uuid.uuid4().hex[:8]}"
        concept = ConceptBaseline(
            baseline_id=baseline_id,
            title=req.title,
            summary=req.summary,
            status="draft",
            datum_elevation_m=req.datum_elevation_m,
            soil_sbc_kpa=req.soil_sbc_kpa,
            soil_source=req.soil_source,
            wind_speed_ms=req.wind_speed_ms,
            seismic_zone=req.seismic_zone,
            jurisdiction=req.jurisdiction,
            zones=list(req.zones),
            interfaces=list(req.interfaces),
        )
        concept.concept_digest = canonical_hash(concept.model_dump(mode="json", exclude={"concept_digest", "revision_id", "approved_by", "approved_at"}))

        parts_map: dict[str, PipelinePartRecord] = {}
        for z in concept.zones:
            for rec in catalog_parts_for_zone(z, concept_approved=False):
                parts_map[part_key(z.zone_id, rec.part_id)] = rec

        state = ProjectPipelineState(
            stage="concept",
            navigation_mode=req.navigation_mode,
            concept=concept,
            parts=parts_map,
            updated_at=_utcnow_iso(),
        )
        doc = _base_document(project, head.canonical_scenario_id, state)

        try:
            return _commit_revision_atomic(
                db,
                project=project,
                head=head,
                scenario_id=head.canonical_scenario_id,
                actor_id=user_id,
                command_id=req.command_id,
                action="concept_draft",
                payload_hash=payload_hash,
                base_revision_id=head.head_revision_id,
                document=doc,
                event_type="concept.drafted",
                event_payload={"baseline_id": baseline_id, "zone_count": len(concept.zones)},
                response_builder=lambda rev, etag, seq: {
                    "project_id": project.id,
                    "revision_id": rev.id,
                    "revision_number": rev.revision_number,
                    "etag": etag,
                    "event_sequence": seq,
                    "pipeline": state.model_dump(mode="json"),
                    "quantities": _compute_quantity_totals(doc),
                },
                pre_commit_hook=self._pre_commit_hook,
                commit=commit,
                emit_event=emit_event,
            )
        except IntegrityError:
            db.rollback()
            replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
            if replay is not None:
                return replay, str(replay.get("etag") or '"rev-0-empty"')
            raise

    def approve_concept(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: ConceptApproveRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_capability(db, project_id, user_id, "pipeline:approve_gate")
        payload_hash = canonical_hash({"action": "concept_approve", **req.model_dump(mode="json", exclude={"command_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "CONCEPT_NOT_FOUND", "message": "Draft a concept before approving."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        state.concept.status = "approved"
        state.concept.approved_by = user_id
        state.concept.approved_at = _utcnow_iso()
        state.concept.revision_id = rev.id
        state.concept.concept_digest = canonical_hash(
            state.concept.model_dump(mode="json", exclude={"concept_digest", "revision_id", "approved_by", "approved_at"})
        )
        state.updated_at = _utcnow_iso()
        unlocked = _unlock_eligible_parts(state)
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="concept_approve",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="concept.approved",
            event_payload={"baseline_id": state.concept.baseline_id, "unlocked_parts": unlocked, "note": req.note},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "revision_number": r.revision_number,
                "etag": etag,
                "event_sequence": seq,
                "unlocked_parts": unlocked,
                "pipeline": state.model_dump(mode="json"),
                "quantities": _compute_quantity_totals(doc),
            },
            pre_commit_hook=self._pre_commit_hook,
        )

    def add_zone(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: ZoneAddRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        """Append a new zone (e.g., Civil Site / Access Road) without overwriting existing zones or approved parts."""
        project, _, _ = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=req.zone.primary_studio
        )
        payload_hash = canonical_hash({"action": "zone_add", **req.model_dump(mode="json", exclude={"command_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "CONCEPT_NOT_FOUND", "message": "Draft a Stage 0 concept before adding zones."},
            )
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        if any(z.zone_id == req.zone.zone_id for z in state.concept.zones):
            raise HTTPException(
                status_code=409,
                detail={"code": "ZONE_EXISTS", "message": f"Zone '{req.zone.zone_id}' already exists in this project."},
            )

        concept_approved = state.concept.status == "approved"
        state.concept.zones.append(req.zone)
        new_part_keys: list[str] = []
        for rec in catalog_parts_for_zone(req.zone, concept_approved=concept_approved):
            pk = part_key(req.zone.zone_id, rec.part_id)
            state.parts[pk] = rec
            new_part_keys.append(pk)
        if concept_approved:
            _unlock_eligible_parts(state)
        state.concept.concept_digest = canonical_hash(
            state.concept.model_dump(mode="json", exclude={"concept_digest", "revision_id", "approved_by", "approved_at"})
        )
        state.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="zone_add",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="zone.added",
            event_payload={"zone_id": req.zone.zone_id, "typology": req.zone.typology, "parts": new_part_keys},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "revision_number": r.revision_number,
                "etag": etag,
                "event_sequence": seq,
                "zone_id": req.zone.zone_id,
                "added_parts": new_part_keys,
                "pipeline": state.model_dump(mode="json"),
                "quantities": _compute_quantity_totals(doc),
            },
            pre_commit_hook=self._pre_commit_hook,
        )

    def preview_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartPreviewRequest,
    ) -> dict[str, Any]:
        """Strictly read-only preview (0 DB writes)."""
        project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        pk = part_key(req.zone_id, req.part_id)
        part = state.parts.get(pk)
        if part is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        zone = next((z for z in state.concept.zones if z.zone_id == req.zone_id), None)
        if zone is None:
            raise HTTPException(status_code=404, detail={"code": "ZONE_NOT_FOUND", "message": f"Zone '{req.zone_id}' not found."})

        input_digest = canonical_hash({"zone": zone.model_dump(mode="json"), "part_id": part.part_id, "parameters": req.parameters, "base_revision_id": rev.id})
        dep_impacts = [k for k, p in state.parts.items() if pk in p.prerequisites]
        det_preview = build_deterministic_part_preview(
            concept=state.concept,
            zone=zone,
            part=part,
            existing_components=list(doc.get("components") or []),
            parameters=req.parameters,
        )
        ghost = det_preview["ghost_preview"]
        return {
            "project_id": project.id,
            "zone_id": req.zone_id,
            "part_id": req.part_id,
            "owner_studio": part.owner_studio,
            "base_revision_id": rev.id,
            "base_etag": head.head_etag,
            "concept_baseline_id": state.concept.baseline_id,
            "input_digest": input_digest,
            "affected_component_ids": list(part.component_ids),
            "dependency_impacts": dep_impacts,
            "ghost_preview": [g.model_dump(mode="json") for g in ghost],
            "component_count": det_preview["component_count"],
            "quantity_preview": det_preview["quantity_preview"],
            "preview_metrics": det_preview["metrics"],
            "summary": f"Deterministic preview {part.title} in {zone.title} ({det_preview['component_count']} elements; read-only; 0 DB writes).",
        }

    def plan_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartPlanRequest,
        *,
        if_match: str | None = None,
        commit: bool = True,
        emit_event: bool = True,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
        head_ro, rev_ro, doc_ro, state_ro = _load_head_and_state(db, project.id)
        if head_ro is None or rev_ro is None or doc_ro is None or state_ro is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        pk = part_key(req.zone_id, req.part_id)
        part_ro = state_ro.parts.get(pk)
        if part_ro is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        require_project_access(db, project.id, user_id, min_role="editor", studio_id=part_ro.owner_studio)

        payload_hash = canonical_hash({"action": "part_plan", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})
        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)
        part = state.parts[pk]
        if state.concept.status != "approved":
            raise HTTPException(status_code=409, detail={"code": "CONCEPT_APPROVAL_REQUIRED", "message": "Approve the Stage 0 Concept before planning parts."})
        if part.state == "inapplicable":
            raise HTTPException(status_code=409, detail={"code": "PART_INAPPLICABLE", "message": part.inapplicable_reason})
        if part.state == "locked":
            raise HTTPException(status_code=409, detail={"code": "PREREQUISITES_NOT_MET", "message": f"Part '{pk}' is locked until upstream prerequisites are approved."})
        if part.state == "approved":
            raise HTTPException(status_code=409, detail={"code": "PART_APPROVED_REVISION_REQUIRED", "message": "Approved part cannot be replanned directly; call /parts/revise first."})
        zone = next(z for z in state.concept.zones if z.zone_id == req.zone_id)

        plan = PipelinePartPlan(
            plan_id=f"plan-{uuid.uuid4().hex[:8]}",
            base_revision_id=rev.id,
            base_etag=head.head_etag,
            concept_baseline_id=state.concept.baseline_id,
            input_digest=canonical_hash({"zone": zone.model_dump(mode="json"), "part_id": part.part_id, "parameters": req.parameters, "base_revision_id": rev.id}),
            affected_component_ids=list(part.component_ids),
            dependency_impacts=[k for k, p in state.parts.items() if pk in p.prerequisites],
            ghost_preview=build_ghost_preview(
                zone,
                part,
                concept=state.concept,
                existing_components=list(doc.get("components") or []),
                parameters=req.parameters,
            ),
            summary=f"Planned {part.title} in {zone.title} against revision {rev.id}.",
            parameters=dict(req.parameters),
            created_by=user_id,
            created_at=_utcnow_iso(),
        )
        part.plan = plan
        if part.state in ("pending", "failed", "stale", "awaiting_review"):
            part.state = "planned"
        part.updated_at = _utcnow_iso()
        state.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="part_plan",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="part.planned",
            zone_id=req.zone_id,
            studio_id=part.owner_studio,
            part_id=req.part_id,
            event_payload={"plan_id": plan.plan_id},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "etag": etag,
                "event_sequence": seq,
                "plan": plan.model_dump(mode="json"),
                "part": part.model_dump(mode="json"),
                "pipeline": state.model_dump(mode="json"),
            },
            commit=commit,
            emit_event=emit_event,
        )

    def execute_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartExecuteRequest,
        *,
        if_match: str | None = None,
        commit: bool = True,
        emit_event: bool = True,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
        payload_hash = canonical_hash(
            {"action": "part_execute", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})}
        )

        # Fast-path idempotency check before running solvers
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        # Phase 1: Read-only snapshot + validation + solver & 6-Gate QA OUTSIDE lock
        head_ro, rev_ro, doc_ro, state_ro = _load_head_and_state(db, project.id)
        if head_ro is None or rev_ro is None or doc_ro is None or state_ro is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        pk = part_key(req.zone_id, req.part_id)
        part_ro = state_ro.parts.get(pk)
        if part_ro is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        _, actor_role, actor_allowed_studios = require_project_access(db, project.id, user_id, min_role="editor", studio_id=part_ro.owner_studio)

        if state_ro.concept.status != "approved":
            raise HTTPException(status_code=409, detail={"code": "CONCEPT_APPROVAL_REQUIRED", "message": "Approve the Stage 0 Concept before executing parts."})
        if part_ro.state == "approved":
            raise HTTPException(status_code=409, detail={"code": "PART_APPROVED_REVISION_REQUIRED", "message": "Approved part cannot be overwritten directly; call /parts/revise first."})
        if part_ro.state == "inapplicable":
            raise HTTPException(status_code=409, detail={"code": "PART_INAPPLICABLE", "message": part_ro.inapplicable_reason})

        # Check prerequisites unless explicitly bypassed? No, enforce hard prereqs.
        unmet = [
            p for p in part_ro.prerequisites
            if state_ro.parts.get(p) is None or state_ro.parts[p].state not in ("approved", "inapplicable")
        ]
        if unmet:
            raise HTTPException(
                status_code=409,
                detail={"code": "PREREQUISITES_NOT_MET", "message": f"Approve prerequisite parts first: {', '.join(unmet)}", "unmet_prerequisites": unmet},
            )

        _check_preconditions(head_ro, if_match=if_match, expected_revision_id=req.expected_revision_id, changed_scope=pk)

        zone_ro = next(z for z in state_ro.concept.zones if z.zone_id == req.zone_id)
        existing_comps_ro = list(doc_ro.get("components") or [])

        # Determine parts to execute (single or auto-run eligible stage parts up to human approval boundary)
        targets: list[str] = [pk]
        if req.auto_run_stage_parts:
            for k, p in state_ro.parts.items():
                if k == pk:
                    continue
                if p.stage_id == part_ro.stage_id and p.zone_id == part_ro.zone_id and p.state in ("pending", "planned", "stale"):
                    # Enforce per-studio RBAC on every auto-run candidate part
                    if actor_role != "owner" and p.owner_studio not in actor_allowed_studios:
                        continue
                    # Only include if all prerequisites are already met (does NOT auto-approve pk!)
                    if all(state_ro.parts[pr].state in ("approved", "inapplicable") for pr in p.prerequisites if pr in state_ro.parts):
                        targets.append(k)

        built_by_part: dict[str, tuple[list[dict[str, Any]], dict[str, Any]]] = {}
        try:
            for tk in targets:
                tp = state_ro.parts[tk]
                tz = next(z for z in state_ro.concept.zones if z.zone_id == tp.zone_id)
                new_comps, metrics = self._part_builder(
                    concept=state_ro.concept,
                    zone=tz,
                    part=tp,
                    existing_components=existing_comps_ro,
                    parameters=req.parameters if tk == pk else {},
                )
                if not new_comps:
                    err = {"code": "EMPTY_SOLVER_OUTPUT", "message": f"Solver returned 0 components for '{tk}'. Zero-silent-deletion rule preserved existing head.", "part_key": tk}
                    _record_failed_command(db, project_id=project.id, actor_id=user_id, command_id=req.command_id, action="part_execute", payload_hash=payload_hash, base_revision_id=rev_ro.id, error_detail=err)
                    raise HTTPException(status_code=422, detail=err)
                built_by_part[tk] = (new_comps, metrics)
        except HTTPException:
            raise
        except Exception as exc:
            err = {"code": "SOLVER_ERROR", "message": str(exc)}
            _record_failed_command(db, project_id=project.id, actor_id=user_id, command_id=req.command_id, action="part_execute", payload_hash=payload_hash, base_revision_id=rev_ro.id, error_detail=err)
            raise HTTPException(status_code=422, detail=err) from exc

        # Run 6-Gate Pre-Save BIM QA on candidate merged document outside lock
        cand_doc = deepcopy(doc_ro)
        cand_by_id = {c["id"]: c for c in (cand_doc.get("components") or []) if isinstance(c, dict) and c.get("id")}
        for tk, (new_comps, _) in built_by_part.items():
            for c in new_comps:
                cand_by_id[c["id"]] = c
        cand_doc["components"] = list(cand_by_id.values())
        qa_report = self._qa_evaluator(cand_doc, strict_catalog_identity=True)
        if not qa_report.get("passed", True):
            err = {"code": "BIM_QA_FAILED", "message": "6-Gate Pre-Save BIM QA failed on candidate geometry.", "qa_report": qa_report}
            _record_failed_command(db, project_id=project.id, actor_id=user_id, command_id=req.command_id, action="part_execute", payload_hash=payload_hash, base_revision_id=rev_ro.id, error_detail=err)
            raise HTTPException(status_code=422, detail=err)

        # Phase 2: Short locked commit transaction with CAS re-check
        try:
            lock_project(db, project.id)
            replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
            if replay is not None:
                return replay, str(replay.get("etag") or '"rev-0-empty"')

            head, rev, doc, state = _load_head_and_state(db, project.id)
            _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id, changed_scope=pk)
            if rev.id != rev_ro.id:
                raise HTTPException(
                    status_code=412,
                    detail={
                        "code": "PRECONDITION_FAILED",
                        "message": "Project head changed while executing solver. Refresh and replan before retrying.",
                        "current_head_revision_id": rev.id,
                        "current_etag": head.head_etag,
                        "changed_scope": pk,
                    },
                )

            comp_map: dict[str, dict[str, Any]] = {
                c["id"]: deepcopy(c) for c in (doc.get("components") or []) if isinstance(c, dict) and c.get("id")
            }
            created_ids: list[str] = []
            updated_before: dict[str, dict[str, Any]] = {}
            deleted_before: dict[str, dict[str, Any]] = {}
            post_hashes: dict[str, str | None] = {}

            primary_part_before = state.parts[pk].model_dump(mode="json")
            extra_parts_before = {
                tk: state.parts[tk].model_dump(mode="json")
                for tk in targets
                if tk != pk and tk in state.parts
            }

            rechecked_dependencies: list[dict[str, Any]] = []
            notifications: list[dict[str, Any]] = []
            prev_metrics_by_part: dict[str, dict[str, Any]] = {
                tk: dict(state.parts[tk].metrics or {}) for tk in targets if tk in state.parts
            }
            for tk in targets:
                tp = state.parts[tk]
                new_comps, metrics = built_by_part[tk]
                new_ids_for_part: set[str] = set()
                for c in new_comps:
                    cid = str(c["id"])
                    new_ids_for_part.add(cid)
                    if cid in comp_map:
                        oz, os_, op, osrc = _component_owner_scope(comp_map[cid])
                        if osrc == "manual_edit" or (oz, os_, op) != (tp.zone_id, tp.owner_studio, tp.part_id):
                            raise HTTPException(
                                status_code=409,
                                detail={"code": "OWNERSHIP_VIOLATION", "message": f"Component '{cid}' is owned outside ({tp.zone_id}, {tp.owner_studio}, {tp.part_id})."},
                            )
                        updated_before[cid] = deepcopy(comp_map[cid])
                    else:
                        created_ids.append(cid)
                    comp_map[cid] = deepcopy(c)
                    post_hashes[cid] = canonical_hash(comp_map[cid])

                # Explicit deletions only (Zero-Silent-Deletion rule)
                if tk == pk and req.delete_ids:
                    for did in req.delete_ids:
                        if did in comp_map:
                            oz, os_, op, osrc = _component_owner_scope(comp_map[did])
                            if osrc == "manual_edit" or (oz, os_, op) != (tp.zone_id, tp.owner_studio, tp.part_id):
                                raise HTTPException(
                                    status_code=403,
                                    detail={"code": "UNAUTHORIZED_DELETION", "message": f"Cannot delete '{did}' owned outside scope."},
                                )
                            deleted_before[did] = deepcopy(comp_map.pop(did))
                            post_hashes[did] = None

                owned_ids_now = sorted(
                    cid for cid, c in comp_map.items()
                    if _component_owner_scope(c)[:3] == (tp.zone_id, tp.owner_studio, tp.part_id)
                )
                tp.component_ids = owned_ids_now
                tp.output_digest = canonical_hash([comp_map[cid] for cid in owned_ids_now])
                tp.state = "awaiting_review"  # Never auto-approve!
                tp.current_command_id = req.command_id
                tp.stale_reason = ""
                tp.block_reason = ""
                tp.metrics = metrics
                if isinstance((metrics or {}).get("alignment_spec"), dict):
                    doc.setdefault("metadata", {})["alignment_spec"] = deepcopy(metrics["alignment_spec"])
                tp.qa_ledger = [
                    QaCheckLedgerItem(
                        check_id=f"{tk}:bim_qa_6gate",
                        gate="6_gate_bim_qa",
                        status="passed",
                        reason="All 6 deterministic pre-save BIM QA gates passed.",
                    )
                ]
                tp.updated_at = _utcnow_iso()

                # Recheck every affected engineering dependency; use 5% reaction and 10mm soffit thresholds for notifications.
                if tp.part_id in ("1b_primary_frame", "2a_slabs_cores", "2c_rooms_partitions"):
                    ftg_key = part_key(tp.zone_id, "1a_foundations")
                    ftg = state.parts.get(ftg_key)
                    if ftg is not None and ftg.state in ("approved", "awaiting_review", "planned"):
                        prelim = float((ftg.metrics or {}).get("preliminary_reaction_kn") or 0.0)
                        gov = float((metrics or {}).get("governing_reaction_kn") or 0.0)
                        if prelim > 0 and gov > 0 and gov != prelim:
                            rel_delta = abs(gov - prelim) / prelim
                            pct = round((gov - prelim) / prelim * 100.0, 2)
                            exceeds = rel_delta > 0.05
                            rechecked_dependencies.append({
                                "part_key": ftg_key,
                                "studio": "structural",
                                "trigger": tk,
                                "metric": "governing_reaction_kn",
                                "old": prelim,
                                "new": gov,
                                "delta_pct": pct,
                                "exceeds_threshold": exceeds,
                                "status": "rechecked_stale" if exceeds else "rechecked_within_threshold",
                            })
                            if exceeds:
                                reason = f"{tk} reactions changed {pct:+}% ({prelim:.0f} -> {gov:.0f} kN)"
                                ftg.state = "stale"
                                ftg.stale_reason = reason
                                ftg.updated_at = _utcnow_iso()
                                notifications.append({
                                    "kind": "reaction_delta",
                                    "threshold": "5pct",
                                    "trigger": tk,
                                    "target_part": ftg_key,
                                    "notify_studios": ["structural"],
                                    "delta_pct": pct,
                                    "message": reason,
                                })

                if tp.part_id in ("1b_primary_frame", "2a_slabs_cores"):
                    prev_m = prev_metrics_by_part.get(tk) or {}
                    old_soffit = prev_m.get("beam_soffit_z")
                    new_soffit = (metrics or {}).get("beam_soffit_z")
                    if old_soffit is not None and new_soffit is not None and float(new_soffit) != float(old_soffit):
                        drop_m = float(old_soffit) - float(new_soffit)
                        exceeds_soffit = abs(drop_m) >= 0.010
                        for mep_pid in ("3a_risers_mains", "3b_main_trunks", "3c_branches_terminals"):
                            mkey = part_key(tp.zone_id, mep_pid)
                            mpart = state.parts.get(mkey)
                            if mpart is None or mpart.state == "inapplicable":
                                continue
                            will_mark_stale = exceeds_soffit and mpart.state in ("approved", "awaiting_review", "planned")
                            if will_mark_stale:
                                soffit_status = "rechecked_stale"
                            elif exceeds_soffit:
                                soffit_status = "rechecked_not_started"
                            else:
                                soffit_status = "rechecked_within_threshold"
                            rechecked_dependencies.append({
                                "part_key": mkey,
                                "studio": "mepf",
                                "trigger": tk,
                                "metric": "beam_soffit_z",
                                "old": float(old_soffit),
                                "new": float(new_soffit),
                                "drop_m": round(drop_m, 4),
                                "exceeds_threshold": exceeds_soffit,
                                "status": soffit_status,
                            })
                            if will_mark_stale:
                                reason = f"{tk} soffit changed by {round(-drop_m * 1000.0, 1):+} mm"
                                mpart.state = "stale"
                                mpart.stale_reason = reason
                                mpart.updated_at = _utcnow_iso()
                                notifications.append({
                                    "kind": "soffit_change",
                                    "threshold": "10mm",
                                    "trigger": tk,
                                    "target_part": mkey,
                                    "notify_studios": ["mepf"],
                                    "drop_m": round(drop_m, 4),
                                    "message": reason,
                                })

            # Preserve deterministic component ordering by ID
            doc["components"] = [comp_map[cid] for cid in sorted(comp_map.keys())]
            state.stage = part_ro.stage_id
            state.updated_at = _utcnow_iso()
            doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

            patch = OperationPatch(
                action="part_execute",
                zone_id=req.zone_id,
                owner_studio=part_ro.owner_studio,
                part_id=req.part_id,
                base_revision_id=rev.id,
                created_ids=created_ids,
                updated_before=updated_before,
                deleted_before=deleted_before,
                post_hashes=post_hashes,
                part_state_before=primary_part_before,
                extra_parts_before=extra_parts_before,
            )

            def _after_flush(r: ModelRevision, d: dict[str, Any]) -> None:
                for tk in targets:
                    state.parts[tk].current_revision_id = r.id
                _evaluate_pipeline_governance_snapshot(
                    d,
                    studio_id=part_ro.owner_studio,
                    state=state,
                    qa_report=qa_report,
                )
                d.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

            def _build_resp(r: ModelRevision, etag: str, seq: int) -> dict[str, Any]:
                return {
                    "project_id": project.id,
                    "revision_id": r.id,
                    "revision_number": r.revision_number,
                    "etag": etag,
                    "event_sequence": seq,
                    "executed_parts": targets,
                    "paused_for_review": True,
                    "created_ids": created_ids,
                    "updated_ids": list(updated_before.keys()),
                    "deleted_ids": list(deleted_before.keys()),
                    "part": state.parts[pk].model_dump(mode="json"),
                    "pipeline": state.model_dump(mode="json"),
                    "quantities": _compute_quantity_totals(doc),
                    "rechecked_dependencies": rechecked_dependencies,
                    "notifications": notifications,
                }

            return _commit_revision_atomic(
                db,
                project=project,
                head=head,
                scenario_id=head.canonical_scenario_id,
                actor_id=user_id,
                command_id=req.command_id,
                action="part_execute",
                payload_hash=payload_hash,
                base_revision_id=rev.id,
                document=doc,
                event_type="part.executed",
                zone_id=req.zone_id,
                studio_id=part_ro.owner_studio,
                part_id=req.part_id,
                operation_patch=patch,
                event_payload={
                    "executed_parts": targets,
                    "created_count": len(created_ids),
                    "paused_for_review": True,
                    "rechecked_dependencies": rechecked_dependencies,
                    "notifications": notifications,
                },
                response_builder=_build_resp,
                pre_commit_hook=self._pre_commit_hook,
                after_flush_doc_updater=_after_flush,
                commit=commit,
                emit_event=emit_event,
            )
        except IntegrityError:
            db.rollback()
            replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
            if replay is not None:
                return replay, str(replay.get("etag") or '"rev-0-empty"')
            raise
        except HTTPException:
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            err = {"code": "PIPELINE_COMMIT_FAILED", "message": str(exc)}
            _record_failed_command(db, project_id=project.id, actor_id=user_id, command_id=req.command_id, action="part_execute", payload_hash=payload_hash, base_revision_id=rev_ro.id, error_detail=err)
            raise HTTPException(status_code=500, detail=err) from exc

    def approve_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartApproveRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_capability(db, project_id, user_id, "pipeline:approve_gate")
        payload_hash = canonical_hash({"action": "part_approve", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        pk = part_key(req.zone_id, req.part_id)
        part = state.parts.get(pk)
        if part is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        require_project_capability(db, project.id, user_id, "pipeline:approve_gate", studio_id=part.owner_studio)

        if part.state != "awaiting_review":
            raise HTTPException(status_code=409, detail={"code": "INVALID_STATE_TRANSITION", "message": f"Cannot approve part in state '{part.state}'; expected 'awaiting_review'."})

        deps_digest = canonical_hash({
            "concept_digest": state.concept.concept_digest,
            "prereqs": {p: (state.parts[p].output_digest if p in state.parts else "") for p in part.prerequisites},
        })
        now_iso = _utcnow_iso()
        part.approval = ApprovalBinding(
            revision_id=rev.id,
            output_digest=part.output_digest,
            dependency_versions_digest=deps_digest,
            actor_id=user_id,
            approved_at=now_iso,
            note=req.note,
        )
        part.approved_revision_id = rev.id
        part.current_revision_id = rev.id
        part.state = "approved"
        part.review_note = req.note
        part.updated_at = now_iso
        unlocked = _unlock_eligible_parts(state)
        state.updated_at = now_iso
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="part_approve",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="part.approved",
            zone_id=req.zone_id,
            studio_id=part.owner_studio,
            part_id=req.part_id,
            event_payload={"unlocked_parts": unlocked, "output_digest": part.output_digest},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "etag": etag,
                "event_sequence": seq,
                "unlocked_parts": unlocked,
                "part": part.model_dump(mode="json"),
                "pipeline": state.model_dump(mode="json"),
            },
        )

    def reject_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartRejectRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_capability(db, project_id, user_id, "pipeline:approve_gate")
        payload_hash = canonical_hash({"action": "part_reject", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})
        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)
        pk = part_key(req.zone_id, req.part_id)
        part = state.parts.get(pk)
        if part is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        require_project_capability(db, project.id, user_id, "pipeline:approve_gate", studio_id=part.owner_studio)
        if part.state != "awaiting_review":
            raise HTTPException(status_code=409, detail={"code": "INVALID_STATE_TRANSITION", "message": f"Cannot reject part in state '{part.state}'."})
        part.state = "planned"
        part.review_note = req.note
        part.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")
        return _commit_revision_atomic(
            db, project=project, head=head, scenario_id=head.canonical_scenario_id, actor_id=user_id,
            command_id=req.command_id, action="part_reject", payload_hash=payload_hash, base_revision_id=rev.id,
            document=doc, event_type="part.rejected", zone_id=req.zone_id, studio_id=part.owner_studio, part_id=req.part_id,
            event_payload={"note": req.note},
            response_builder=lambda r, etag, seq: {"project_id": project.id, "revision_id": r.id, "etag": etag, "event_sequence": seq, "part": part.model_dump(mode="json"), "pipeline": state.model_dump(mode="json")},
        )

    def revise_part(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartReviseRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="editor")
        payload_hash = canonical_hash({"action": "part_revise", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})
        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)
        pk = part_key(req.zone_id, req.part_id)
        part = state.parts.get(pk)
        if part is None:
            raise HTTPException(status_code=404, detail={"code": "PART_NOT_FOUND", "message": f"Part '{pk}' not found."})
        require_project_access(db, project.id, user_id, min_role="editor", studio_id=part.owner_studio)
        if part.state != "approved":
            raise HTTPException(status_code=409, detail={"code": "INVALID_STATE_TRANSITION", "message": f"Only approved parts can open a revision (current: '{part.state}')."})
        part.state = "planned"  # approved_revision_id retained visibly!
        part.review_note = req.note
        part.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")
        return _commit_revision_atomic(
            db, project=project, head=head, scenario_id=head.canonical_scenario_id, actor_id=user_id,
            command_id=req.command_id, action="part_revise", payload_hash=payload_hash, base_revision_id=rev.id,
            document=doc, event_type="part.revised", zone_id=req.zone_id, studio_id=part.owner_studio, part_id=req.part_id,
            event_payload={"note": req.note, "approved_revision_id": part.approved_revision_id},
            response_builder=lambda r, etag, seq: {"project_id": project.id, "revision_id": r.id, "etag": etag, "event_sequence": seq, "part": part.model_dump(mode="json"), "pipeline": state.model_dump(mode="json")},
        )

    def undo_command(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: PartUndoRequest,
        *,
        if_match: str | None = None,
        commit: bool = True,
        emit_event: bool = True,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="editor")
        payload_hash = canonical_hash({"action": "part_undo", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        q = db.query(PipelineCommand).filter(PipelineCommand.project_id == project.id, PipelineCommand.status == "succeeded")
        if req.target_revision_id is not None:
            q = q.filter(PipelineCommand.result_revision_id == req.target_revision_id)
        elif req.target_command_id is not None:
            q = q.filter(PipelineCommand.command_id == req.target_command_id)
        else:
            raise HTTPException(status_code=422, detail={"code": "MISSING_UNDO_TARGET", "message": "Provide target_revision_id or target_command_id."})
        target_cmd = q.order_by(PipelineCommand.id.desc()).first()
        if target_cmd is None or not isinstance(target_cmd.operation_patch_json, dict):
            raise HTTPException(status_code=404, detail={"code": "UNDO_TARGET_NOT_FOUND", "message": "Target command with reversible patch not found."})

        patch = OperationPatch.model_validate(target_cmd.operation_patch_json)
        if patch.owner_studio:
            require_project_access(db, project.id, user_id, min_role="editor", studio_id=patch.owner_studio)

        comp_map: dict[str, dict[str, Any]] = {
            c["id"]: deepcopy(c) for c in (doc.get("components") or []) if isinstance(c, dict) and c.get("id")
        }

        # Conflict check against post_hashes
        all_touched = list(dict.fromkeys([*patch.created_ids, *patch.updated_before.keys(), *patch.deleted_before.keys()]))
        conflicts: list[str] = []
        for cid in all_touched:
            cur_hash = canonical_hash(comp_map[cid]) if cid in comp_map else None
            expected_hash = patch.post_hashes.get(cid)
            if cur_hash != expected_hash:
                conflicts.append(cid)
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "UNDO_CONFLICT",
                    "message": f"Cannot undo revision {target_cmd.result_revision_id}: {len(conflicts)} component(s) were modified by a later commit.",
                    "conflicting_ids": conflicts,
                    "target_revision_id": target_cmd.result_revision_id,
                    "current_head_revision_id": rev.id,
                },
            )

        # Apply exact inverse patch onto R_head
        for cid in patch.created_ids:
            comp_map.pop(cid, None)
        for cid, before_obj in patch.updated_before.items():
            comp_map[cid] = deepcopy(before_obj)
        for cid, before_obj in patch.deleted_before.items():
            comp_map[cid] = deepcopy(before_obj)

        stale_keys: list[str] = []
        if patch.zone_id and patch.part_id:
            pk = part_key(patch.zone_id, patch.part_id)
            if pk in state.parts:
                if patch.part_state_before:
                    restored = PipelinePartRecord.model_validate(patch.part_state_before)
                    state.parts[pk] = restored
                else:
                    state.parts[pk].state = "pending"
                owned_now = sorted(
                    cid for cid, c in comp_map.items()
                    if _component_owner_scope(c)[:3] == (patch.zone_id, patch.owner_studio, patch.part_id)
                )
                state.parts[pk].component_ids = owned_now
                state.parts[pk].output_digest = canonical_hash([comp_map[cid] for cid in owned_now]) if owned_now else ""
                state.parts[pk].updated_at = _utcnow_iso()
                stale_keys = _mark_dependents_stale(
                    state,
                    trigger_key=pk,
                    reason=f"Upstream part '{pk}' revision {target_cmd.result_revision_id} was undone.",
                    include_upstream_foundations=True,
                )

        # Restore any additional parts touched by an auto_run_stage_parts commit
        for ek, before_raw in (patch.extra_parts_before or {}).items():
            if ek in state.parts and isinstance(before_raw, dict):
                restored_extra = PipelinePartRecord.model_validate(before_raw)
                owned_extra = sorted(
                    cid for cid, c in comp_map.items()
                    if _component_owner_scope(c)[:3] == (restored_extra.zone_id, restored_extra.owner_studio, restored_extra.part_id)
                )
                restored_extra.component_ids = owned_extra
                restored_extra.output_digest = canonical_hash([comp_map[cid] for cid in owned_extra]) if owned_extra else ""
                restored_extra.updated_at = _utcnow_iso()
                state.parts[ek] = restored_extra

        doc["components"] = [comp_map[cid] for cid in sorted(comp_map.keys())]
        # Allow empty components if undoing back to empty concept state
        if not doc["components"]:
            state.stage = "concept"
        state.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="part_undo",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="part.undone",
            zone_id=patch.zone_id,
            studio_id=patch.owner_studio,
            part_id=patch.part_id,
            event_payload={"undone_revision_id": target_cmd.result_revision_id, "stale_parts": stale_keys},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "revision_number": r.revision_number,
                "etag": etag,
                "event_sequence": seq,
                "undone_revision_id": target_cmd.result_revision_id,
                "stale_parts": stale_keys,
                "pipeline": state.model_dump(mode="json"),
                "quantities": _compute_quantity_totals(doc),
            },
            commit=commit,
            emit_event=emit_event,
        )

    def update_shared_interface(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: SharedInterfaceUpdateRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_access(db, project_id, user_id, min_role="viewer")
        payload_hash = canonical_hash({"action": "interface_update", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        iface = next((i for i in state.concept.interfaces if i.interface_id == req.interface_id), None)
        if iface is None:
            raise HTTPException(status_code=404, detail={"code": "INTERFACE_NOT_FOUND", "message": f"Interface '{req.interface_id}' not found."})
        require_project_access(db, project.id, user_id, min_role="editor", studio_id=iface.owner_studio)

        old_datum = iface.datum_elevation_m
        delta_m = abs(float(req.datum_elevation_m) - float(old_datum))
        params_changed = any(iface.parameters.get(k) != v for k, v in (req.parameters or {}).items())
        iface.datum_elevation_m = req.datum_elevation_m
        iface.parameters = {**iface.parameters, **req.parameters}
        iface.version += 1
        iface.updated_at = _utcnow_iso()

        reason = req.reason or f"Shared interface '{iface.interface_id}' datum changed from {old_datum:.3f}m to {req.datum_elevation_m:.3f}m."
        stale_parts: list[str] = []
        rechecked_dependencies: list[dict[str, Any]] = []
        notifications: list[dict[str, Any]] = []
        notify_threshold_met = (delta_m >= 0.010) or params_changed
        notified_studios: set[str] = set()
        for z in state.concept.zones:
            if z.zone_id in iface.referenced_zone_ids:
                z.datum_elevation_m = req.datum_elevation_m
                if delta_m > 0.0 or params_changed:
                    for key, part in state.parts.items():
                        if part.zone_id == z.zone_id and part.state in ("approved", "awaiting_review", "planned"):
                            dep_status = "rechecked_stale" if notify_threshold_met else "rechecked_within_threshold"
                            rechecked_dependencies.append({
                                "part_key": key,
                                "studio": part.owner_studio,
                                "trigger": iface.interface_id,
                                "delta_m": round(delta_m, 4),
                                "params_changed": params_changed,
                                "status": dep_status,
                            })
                            if notify_threshold_met:
                                part.state = "stale"
                                part.stale_reason = reason
                                part.updated_at = _utcnow_iso()
                                stale_parts.append(key)
                                notified_studios.add(part.owner_studio)
        if notify_threshold_met and notified_studios:
            notifications.append({
                "kind": "interface_change",
                "interface_id": iface.interface_id,
                "threshold": "10mm_or_param_diff",
                "delta_m": round(delta_m, 4),
                "notify_studios": sorted(notified_studios),
                "stale_parts": stale_parts,
                "message": reason,
            })

        state.updated_at = _utcnow_iso()
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="interface_update",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="interface.updated",
            studio_id=iface.owner_studio,
            event_payload={
                "interface_id": iface.interface_id,
                "old_datum_m": old_datum,
                "new_datum_m": req.datum_elevation_m,
                "delta_m": round(delta_m, 4),
                "stale_parts": stale_parts,
                "rechecked_dependencies": rechecked_dependencies,
                "notifications": notifications,
            },
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "etag": etag,
                "event_sequence": seq,
                "interface": iface.model_dump(mode="json"),
                "stale_parts": stale_parts,
                "rechecked_dependencies": rechecked_dependencies,
                "notifications": notifications,
                "pipeline": state.model_dump(mode="json"),
            },
        )

    def finalize_release(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: FinalReleaseRequest,
        *,
        if_match: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        project, _, _ = require_project_capability(db, project_id, user_id, "pipeline:approve_gate")
        payload_hash = canonical_hash({"action": "final_release", **req.model_dump(mode="json", exclude={"command_id", "expected_revision_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head, rev, doc, state = _load_head_and_state(db, project.id)
        if head is None or rev is None or doc is None or state is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        _check_preconditions(head, if_match=if_match, expected_revision_id=req.expected_revision_id)

        blockers: list[dict[str, Any]] = []
        if state.concept.status != "approved":
            blockers.append({"kind": "concept", "status": state.concept.status, "reason": "Stage 0 Concept is not approved.", "unblock_role": "reviewer"})

        for key, part in state.parts.items():
            if part.state == "inapplicable":
                continue
            if part.state != "approved":
                blockers.append({
                    "kind": "part",
                    "zone_id": part.zone_id,
                    "part_id": part.part_id,
                    "status": part.state,
                    "reason": part.stale_reason or part.block_reason or f"Part '{key}' is '{part.state}' (must be 'approved').",
                    "unblock_role": f"{part.owner_studio}_reviewer" if part.state == "awaiting_review" else f"{part.owner_studio}_editor",
                })
            for chk in part.qa_ledger:
                if chk.status in ("failed", "deferred"):
                    blockers.append({
                        "kind": "qa_check",
                        "zone_id": part.zone_id,
                        "part_id": part.part_id,
                        "check_id": chk.check_id,
                        "status": chk.status,
                        "reason": chk.reason or f"Check '{chk.check_id}' is '{chk.status}'.",
                        "unblock_role": chk.unblock_role or f"{part.owner_studio}_editor",
                    })

        for chk in state.qa_ledger:
            if chk.status in ("failed", "deferred"):
                blockers.append({
                    "kind": "qa_check",
                    "check_id": chk.check_id,
                    "status": chk.status,
                    "reason": chk.reason or f"Project check '{chk.check_id}' is '{chk.status}'.",
                    "unblock_role": chk.unblock_role or "owner",
                })

        if blockers:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RELEASE_BLOCKED",
                    "message": f"Final release blocked by {len(blockers)} unresolved item(s).",
                    "blockers": blockers,
                },
            )

        # Require verified export files before declaring release complete.
        # If caller explicitly requires verified exports now, check against the current head/release revision.
        check_rev_id = state.final_release_revision_id if (state.final_release_approved and state.final_release_revision_id) else rev.id
        pre_artifacts, pre_missing, pre_complete = _evaluate_release_completeness(db, project.id, check_rev_id, doc, state)
        if req.require_verified_exports and not pre_complete:
            export_blockers = [
                {
                    "kind": "export",
                    "format": fmt,
                    "revision_id": check_rev_id,
                    "status": "not_yet_generated",
                    "reason": f"Required export '{fmt}' has not been generated and verified (PUBLISHED) for revision {check_rev_id}.",
                    "unblock_role": "viewer",
                }
                for fmt in pre_missing
            ]
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RELEASE_BLOCKED",
                    "message": f"Final release cannot be declared complete: {len(export_blockers)} required export file(s) missing or unverified.",
                    "blockers": export_blockers,
                    "missing_required_exports": pre_missing,
                },
            )

        # If already approved and all required exports for the bound release revision are verified,
        # return the completed state without minting an empty new revision that would reset status.
        if state.final_release_approved and state.final_release_revision_id and pre_complete:
            state.final_release_artifacts = [ReleaseExportArtifact.model_validate(a) for a in pre_artifacts]
            state.missing_required_exports = []
            state.final_release_complete = True
            state.final_release_status = "complete"
            return (
                {
                    "project_id": project.id,
                    "revision_id": check_rev_id,
                    "etag": head.head_etag,
                    "event_sequence": int(head.event_sequence or 0),
                    "final_release_approved": True,
                    "final_release_complete": True,
                    "final_release_status": "complete",
                    "missing_required_exports": [],
                    "export_artifacts": list(pre_artifacts),
                    "pipeline": state.model_dump(mode="json"),
                },
                head.head_etag,
            )

        bind_existing_verified = bool(req.require_verified_exports and pre_complete)
        state.final_release_approved = True
        state.final_release_complete = bind_existing_verified
        state.final_release_status = "complete" if bind_existing_verified else "pending_exports"
        state.stage = "final_release"
        state.updated_at = _utcnow_iso()
        release_qa_report = self._qa_evaluator(doc, strict_catalog_identity=True)
        gov_snap = _evaluate_pipeline_governance_snapshot(
            doc,
            state=state,
            qa_report=release_qa_report,
        )
        if not gov_snap["verifier_passed"] and (gov_snap.get("has_verifier_discrepancy") or req.require_verified_exports):
            verifier_blockers = [
                {
                    "kind": "verifier",
                    "studio_id": sid,
                    "status": "failed",
                    "reason": "; ".join(info.get("blockers") or []) or f"Independent verifier failed for '{sid}'.",
                    "unblock_role": f"{sid}_reviewer",
                }
                for sid, info in (gov_snap.get("studio_verifications") or {}).items()
                if not info.get("passed")
            ]
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RELEASE_BLOCKED",
                    "message": f"Final release blocked by {len(verifier_blockers)} failed independent verifier check(s).",
                    "blockers": verifier_blockers,
                },
            )
        doc.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        artifacts_holder: list[dict[str, Any]] = []

        def _bind_release_revision(r: ModelRevision, d: dict[str, Any]) -> None:
            target_rel_rev_id = check_rev_id if bind_existing_verified else r.id
            state.final_release_revision_id = target_rel_rev_id
            artifacts, missing, is_complete = _evaluate_release_completeness(db, project.id, target_rel_rev_id, d, state)
            artifacts_holder.clear()
            artifacts_holder.extend(artifacts)
            state.final_release_artifacts = [ReleaseExportArtifact.model_validate(a) for a in artifacts]
            state.missing_required_exports = missing
            state.final_release_complete = is_complete
            state.final_release_status = "complete" if is_complete else "pending_exports"
            d.setdefault("metadata", {})["pipeline"] = state.model_dump(mode="json")

        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="final_release",
            payload_hash=payload_hash,
            base_revision_id=rev.id,
            document=doc,
            event_type="pipeline.final_released",
            event_payload={"note": req.note, "final_release_status": state.final_release_status},
            after_flush_doc_updater=_bind_release_revision,
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "etag": etag,
                "event_sequence": seq,
                "final_release_approved": True,
                "final_release_complete": state.final_release_complete,
                "final_release_status": state.final_release_status,
                "missing_required_exports": list(state.missing_required_exports),
                "export_artifacts": list(artifacts_holder),
                "pipeline": state.model_dump(mode="json"),
            },
        )

    def restore_snapshot(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        req: RestoreSnapshotRequest,
    ) -> tuple[dict[str, Any], str]:
        """Explicit owner-only whole-project snapshot restoration (creates a new head revision)."""
        project, _, _ = require_project_access(db, project_id, user_id, min_role="owner")
        payload_hash = canonical_hash({"action": "restore_snapshot", **req.model_dump(mode="json", exclude={"command_id"})})

        lock_project(db, project.id)
        replay = _check_idempotency(db, project.id, user_id, req.command_id, payload_hash)
        if replay is not None:
            return replay, str(replay.get("etag") or '"rev-0-empty"')

        head = db.get(ProjectHead, project.id, populate_existing=True)
        if head is None:
            raise HTTPException(status_code=404, detail={"code": "PIPELINE_NOT_INITIALIZED", "message": "Pipeline not initialized."})
        target_rev = db.get(ModelRevision, req.target_revision_id)
        if target_rev is None or target_rev.project_id != project.id or not isinstance(target_rev.document_json, dict):
            raise HTTPException(status_code=404, detail={"code": "REVISION_NOT_FOUND", "message": "Target revision not found."})
        doc = deepcopy(target_rev.document_json)
        return _commit_revision_atomic(
            db,
            project=project,
            head=head,
            scenario_id=head.canonical_scenario_id or target_rev.design_scenario_id,
            actor_id=user_id,
            command_id=req.command_id,
            action="restore_snapshot",
            payload_hash=payload_hash,
            base_revision_id=head.head_revision_id,
            document=doc,
            event_type="pipeline.snapshot_restored",
            event_payload={"restored_from_revision_id": target_rev.id, "reason": req.reason},
            response_builder=lambda r, etag, seq: {
                "project_id": project.id,
                "revision_id": r.id,
                "etag": etag,
                "event_sequence": seq,
                "restored_from_revision_id": target_rev.id,
            },
        )
