"""Multi-Discipline BIM Coordination, External IFC Federation, Issue Tracking & BCF 2.1 API Routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.project_access import require_project_access
from app.core.security import get_current_user
from app.db.models import BimCoordinationIssue, FederatedModel, ModelRevision, ProjectEvent, ProjectHead, User
from app.db.session import get_db
from app.services.audit import log_audit_event
from app.services.assistant.storage import lock_project
from app.services.ingestion.gateway import ingest_attachment
from app.services.ingestion.store import AttachmentRejectedError
from app.services.design.bim_coordination import (
    DISCIPLINE_LABELS,
    DISCIPLINES,
    classify_bim_discipline,
    run_bim_clash_detection,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.iso19650_cde import evaluate_cde_transition
from app.services.design.lod_sequencing_reality import set_viewport_resolution
from app.services.exports.bcf_export import build_bcf21_zip, build_coordination_csv
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_import import parse_ifc_to_components

router = APIRouter(prefix="/api/projects/{project_id}", tags=["bim-coordination"])

VALID_STATUSES = {"open", "in_review", "resolved", "approved_exception"}
VALID_SEVERITIES = {"critical", "major", "minor"}


class RunClashConfig(BaseModel):
    hard_tolerance_mm: float = Field(default=10.0, ge=0.0, le=500.0)
    clearance_mm: float = Field(default=45.0, ge=0.0, le=2000.0)


class IssueUpdateRequest(BaseModel):
    status: str | None = None
    severity: str | None = None
    assigned_to: str | None = Field(default=None, max_length=120)
    comment: str | None = Field(default=None, max_length=2000)
    comment_author: str | None = Field(default=None, max_length=120)


class ManualIssueCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=280)
    description: str = Field(default="", max_length=4000)
    discipline_a: str = Field(default="STR", max_length=16)
    discipline_b: str = Field(default="MEP", max_length=16)
    severity: str = Field(default="major", max_length=24)
    assigned_to: str | None = Field(default=None, max_length=120)
    component_a_id: str = Field(default="", max_length=180)
    component_b_id: str = Field(default="", max_length=180)
    centroid_xyz: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])


class ViewportResolutionRequest(BaseModel):
    resolution: str = Field(pattern="^(simplified|standard|detailed)$")


class CdeEvaluateRequest(BaseModel):
    target_state: str
    suitability_code: str | None = None
    open_comments: list[dict[str, Any]] | None = None
    container_id: str | None = None
    revision_code: str | None = None
    national_annex: str | None = None
    intended_purpose: str | None = None


class FederatedVisibilityPatch(BaseModel):
    visible: bool


def _ensure_bim_tables(db: Session) -> None:
    bind = db.get_bind()
    BimCoordinationIssue.__table__.create(bind=bind, checkfirst=True)
    FederatedModel.__table__.create(bind=bind, checkfirst=True)
    ProjectHead.__table__.create(bind=bind, checkfirst=True)
    ProjectEvent.__table__.create(bind=bind, checkfirst=True)


def _collect_project_components(db: Session, project_id: int) -> list[dict[str, Any]]:
    rev = _latest_revision(db, project_id)
    native_comps = (
        (rev.document_json.get("components") or rev.document_json.get("objects") or [])
        if (rev and isinstance(rev.document_json, dict))
        else []
    )
    fed_rows = (
        db.query(FederatedModel)
        .filter(FederatedModel.project_id == project_id)
        .order_by(FederatedModel.id.asc())
        .all()
    )
    all_comps: list[dict[str, Any]] = [c for c in native_comps if isinstance(c, dict)]
    for fm in fed_rows:
        if fm.visible and isinstance(fm.components_json, list):
            all_comps.extend(c for c in fm.components_json if isinstance(c, dict))
    return all_comps


def _emit_clash_updated_event(
    db: Session,
    *,
    project_id: int,
    actor_id: int,
    revision_id: int | None,
    payload: dict[str, Any],
) -> ProjectEvent:
    lock_project(db, project_id)
    head = db.get(ProjectHead, project_id, populate_existing=True)
    if head is None:
        head = ProjectHead(
            project_id=project_id,
            head_revision_id=revision_id,
            head_etag="",
            collaborative_mode=False,
            event_sequence=0,
        )
        db.add(head)
        db.flush()
    max_seq = db.query(func.max(ProjectEvent.sequence)).filter(ProjectEvent.project_id == project_id).scalar() or 0
    next_seq = max(int(head.event_sequence or 0), int(max_seq)) + 1
    head.event_sequence = next_seq
    ev = ProjectEvent(
        project_id=project_id,
        sequence=next_seq,
        event_type="clash.updated",
        revision_id=revision_id,
        etag=head.head_etag or "",
        actor_id=actor_id,
        payload_json=payload,
    )
    db.add(ev)
    db.commit()
    return ev


def _serialize_issue(issue: BimCoordinationIssue) -> dict[str, Any]:
    c_xyz = issue.centroid_xyz_json if isinstance(issue.centroid_xyz_json, list) and len(issue.centroid_xyz_json) >= 3 else [0.0, 0.0, 0.0]
    comments = issue.comments_json if isinstance(issue.comments_json, list) else []
    return {
        "id": issue.id,
        "projectId": issue.project_id,
        "revisionId": issue.revision_id,
        "clash_key": issue.clash_key,
        "clashKey": issue.clash_key,
        "title": issue.title,
        "description": issue.description or "",
        "discipline_a": issue.discipline_a,
        "discipline_b": issue.discipline_b,
        "disciplineA": issue.discipline_a,
        "disciplineB": issue.discipline_b,
        "clash_type": issue.clash_type,
        "clashType": issue.clash_type,
        "severity": issue.severity,
        "status": issue.status,
        "assigned_to": issue.assigned_to or "",
        "assignedTo": issue.assigned_to or "",
        "component_a_id": issue.component_a_id or "",
        "component_b_id": issue.component_b_id or "",
        "componentAId": issue.component_a_id or "",
        "componentBId": issue.component_b_id or "",
        "component_a_name": issue.component_a_name or issue.component_a_id or "",
        "component_b_name": issue.component_b_name or issue.component_b_id or "",
        "componentAName": issue.component_a_name or issue.component_a_id or "",
        "componentBName": issue.component_b_name or issue.component_b_id or "",
        "centroid_xyz": [float(c_xyz[0]), float(c_xyz[1]), float(c_xyz[2])],
        "centroidXyz": [float(c_xyz[0]), float(c_xyz[1]), float(c_xyz[2])],
        "penetration_mm": round(float(issue.penetration_mm or 0.0), 1),
        "penetrationMm": round(float(issue.penetration_mm or 0.0), 1),
        "viewpoint": issue.viewpoint_json or {},
        "comments": comments,
        "created_at": issue.created_at.isoformat() if issue.created_at else None,
        "updated_at": issue.updated_at.isoformat() if issue.updated_at else None,
    }


def _serialize_federated_model(fm: FederatedModel, *, include_components: bool = False) -> dict[str, Any]:
    offset = fm.offset_xyz_json if isinstance(fm.offset_xyz_json, list) and len(fm.offset_xyz_json) >= 3 else [0.0, 0.0, 0.0]
    out: dict[str, Any] = {
        "id": fm.id,
        "projectId": fm.project_id,
        "name": fm.name,
        "discipline": fm.discipline,
        "sourceFilename": fm.source_filename or "",
        "offsetXyz": [float(offset[0]), float(offset[1]), float(offset[2])],
        "rotationZDeg": float(fm.rotation_z_deg or 0.0),
        "componentCount": int(fm.component_count or 0),
        "visible": bool(fm.visible),
        "createdAt": fm.created_at.isoformat() if fm.created_at else None,
    }
    if include_components:
        out["components"] = fm.components_json if isinstance(fm.components_json, list) else []
    return out


def _evaluate_connectivity_health(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Run lightweight connectivity QA so floating/disconnected parts penalize readinessScore."""
    if not components:
        return {"connectivityIssueCount": 0, "floatingComponentIds": []}
    try:
        qa = evaluate_pre_save_bim_qa(
            {"components": [c for c in components if isinstance(c, dict)]},
            strict_catalog_identity=False,
            check_clashes=False,
            check_connectivity=True,
            check_rebar=False,
            check_4d=False,
        )
    except Exception:
        return {"connectivityIssueCount": 0, "floatingComponentIds": []}
    floating_ids = [
        str(v.get("component_id"))
        for v in (qa.get("violations") or [])
        if isinstance(v, dict) and v.get("gate") == "structural_connectivity" and v.get("component_id")
    ]
    return {
        "connectivityIssueCount": len(floating_ids),
        "floatingComponentIds": floating_ids,
    }


def _compute_issue_summary(
    issues: list[BimCoordinationIssue],
    *,
    connectivity_health: dict[str, Any] | None = None,
) -> dict[str, Any]:
    matrix: dict[str, dict[str, int]] = {d1: {d2: 0 for d2 in DISCIPLINES} for d1 in DISCIPLINES}
    severity_counts = {"critical": 0, "major": 0, "minor": 0}
    status_counts = {"open": 0, "in_review": 0, "resolved": 0, "approved_exception": 0}
    active_count = 0

    for iss in issues:
        st = iss.status if iss.status in status_counts else "open"
        status_counts[st] = status_counts.get(st, 0) + 1
        if st in ("open", "in_review"):
            active_count += 1
            da = iss.discipline_a if iss.discipline_a in matrix else "STR"
            db_code = iss.discipline_b if iss.discipline_b in matrix else "MEP"
            matrix[da][db_code] += 1
            if da != db_code:
                matrix[db_code][da] += 1
            sev = iss.severity if iss.severity in severity_counts else "major"
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

    conn = connectivity_health or {"connectivityIssueCount": 0, "floatingComponentIds": []}
    conn_count = int(conn.get("connectivityIssueCount") or 0)
    penalty = (
        18 * severity_counts.get("critical", 0)
        + 7 * severity_counts.get("major", 0)
        + 2 * severity_counts.get("minor", 0)
        + 15 * conn_count
    )
    readiness_score = max(0, min(100, 100 - penalty))
    return {
        "matrix": matrix,
        "severityCounts": severity_counts,
        "statusCounts": status_counts,
        "activeClashCount": active_count,
        "connectivityIssueCount": conn_count,
        "floatingComponentIds": list(conn.get("floatingComponentIds") or []),
        "readinessScore": readiness_score,
    }


def _latest_revision(db: Session, project_id: int) -> ModelRevision | None:
    return (
        db.query(ModelRevision)
        .filter(ModelRevision.project_id == project_id)
        .order_by(ModelRevision.id.desc())
        .first()
    )


@router.get("/bim-coordination/summary")
def get_bim_coordination_summary(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Fetch current BIM coordination issues, federated discipline models, clash matrix, and readiness score."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    _ensure_bim_tables(db)

    rev = _latest_revision(db, project_id)
    native_comps = (rev.document_json.get("components") or rev.document_json.get("objects") or []) if (rev and isinstance(rev.document_json, dict)) else []

    fed_rows = (
        db.query(FederatedModel)
        .filter(FederatedModel.project_id == project_id)
        .order_by(FederatedModel.id.asc())
        .all()
    )
    discipline_counts: dict[str, int] = {d: 0 for d in DISCIPLINES}
    for comp in native_comps:
        if isinstance(comp, dict) and comp.get("visible") is not False:
            d = classify_bim_discipline(comp)
            discipline_counts[d] = discipline_counts.get(d, 0) + 1
    for fm in fed_rows:
        if fm.visible and isinstance(fm.components_json, list):
            for comp in fm.components_json:
                if isinstance(comp, dict):
                    d = classify_bim_discipline(comp)
                    discipline_counts[d] = discipline_counts.get(d, 0) + 1

    issues = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.project_id == project_id)
        .order_by(BimCoordinationIssue.id.asc())
        .all()
    )
    all_conn_comps: list[dict[str, Any]] = [c for c in native_comps if isinstance(c, dict)]
    for fm in fed_rows:
        if fm.visible and isinstance(fm.components_json, list):
            all_conn_comps.extend(c for c in fm.components_json if isinstance(c, dict))
    summary = _compute_issue_summary(issues, connectivity_health=_evaluate_connectivity_health(all_conn_comps))

    return {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id if rev else None,
        "revisionNumber": rev.revision_number if rev else None,
        "disciplines": list(DISCIPLINES),
        "disciplineLabels": DISCIPLINE_LABELS,
        "disciplineCounts": discipline_counts,
        **summary,
        "federatedModels": [_serialize_federated_model(fm) for fm in fed_rows],
        "issues": [_serialize_issue(iss) for iss in issues],
    }


@router.post("/bim-coordination/run")
def run_project_bim_coordination(
    project_id: int,
    config: RunClashConfig | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Run 3D multi-discipline clash detection across the active model revision + visible federated IFC overlays."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)

    rev = _latest_revision(db, project_id)
    if rev is None or not isinstance(rev.document_json, dict):
        raise HTTPException(404, "No saved 3D model revision exists for this project yet.")

    cfg = config or RunClashConfig()
    native_comps = list(rev.document_json.get("components") or rev.document_json.get("objects") or [])

    fed_rows = (
        db.query(FederatedModel)
        .filter(FederatedModel.project_id == project_id)
        .order_by(FederatedModel.id.asc())
        .all()
    )
    all_comps: list[dict[str, Any]] = list(native_comps)
    for fm in fed_rows:
        if fm.visible and isinstance(fm.components_json, list):
            all_comps.extend(fm.components_json)

    detection = run_bim_clash_detection(
        all_comps,
        hard_tolerance_mm=cfg.hard_tolerance_mm,
        clearance_mm=cfg.clearance_mm,
    )

    existing_issues = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.project_id == project_id)
        .all()
    )
    existing_by_key: dict[str, BimCoordinationIssue] = {
        iss.clash_key: iss for iss in existing_issues if iss.clash_type != "manual"
    }

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    active_keys: set[str] = set()
    new_clash_count = 0
    reopened_count = 0

    for c in detection["clashes"]:
        ck = str(c["clash_key"])
        active_keys.add(ck)
        if ck in existing_by_key:
            iss = existing_by_key[ck]
            iss.revision_id = rev.id
            iss.title = c["title"]
            iss.description = c["description"]
            iss.discipline_a = c["discipline_a"]
            iss.discipline_b = c["discipline_b"]
            iss.clash_type = c["clash_type"]
            iss.component_a_id = c["component_a_id"]
            iss.component_b_id = c["component_b_id"]
            iss.component_a_name = c["component_a_name"]
            iss.component_b_name = c["component_b_name"]
            iss.centroid_xyz_json = c["centroid_xyz"]
            iss.penetration_mm = float(c["penetration_mm"])
            iss.updated_at = now_dt
            if iss.status == "resolved":
                iss.status = "open"
                comments = list(iss.comments_json) if isinstance(iss.comments_json, list) else []
                comments.append(
                    {
                        "author": "StruvoCivil BIM Engine",
                        "text": f"Re-opened automatically in Revision #{rev.revision_number}: clash recurred.",
                        "createdAt": now_iso,
                    }
                )
                iss.comments_json = comments
                reopened_count += 1
        else:
            new_iss = BimCoordinationIssue(
                project_id=project_id,
                revision_id=rev.id,
                clash_key=ck,
                title=c["title"],
                description=c["description"],
                discipline_a=c["discipline_a"],
                discipline_b=c["discipline_b"],
                clash_type=c["clash_type"],
                severity=c["severity"],
                status="open",
                assigned_to=f"{c['discipline_b']} Coordinator",
                component_a_id=c["component_a_id"],
                component_b_id=c["component_b_id"],
                component_a_name=c["component_a_name"],
                component_b_name=c["component_b_name"],
                centroid_xyz_json=c["centroid_xyz"],
                penetration_mm=float(c["penetration_mm"]),
                viewpoint_json={
                    "centroid": c["centroid_xyz"],
                    "cameraOffset": [6.0, -6.0, 4.5],
                },
                comments_json=[],
                created_at=now_dt,
                updated_at=now_dt,
            )
            db.add(new_iss)
            new_clash_count += 1

    # Auto-resolve previously open/in_review automated issues whose clash_key is no longer active
    auto_resolved_count = 0
    for ck, iss in existing_by_key.items():
        if ck not in active_keys and iss.status in ("open", "in_review"):
            iss.status = "resolved"
            iss.revision_id = rev.id
            iss.updated_at = now_dt
            comments = list(iss.comments_json) if isinstance(iss.comments_json, list) else []
            comments.append(
                {
                    "author": "StruvoCivil Auto-Verify",
                    "text": f"Auto-resolved in Revision #{rev.revision_number}: 3D spatial conflict cleared.",
                    "createdAt": now_iso,
                }
            )
            iss.comments_json = comments
            auto_resolved_count += 1

    db.commit()

    all_issues = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.project_id == project_id)
        .order_by(BimCoordinationIssue.id.asc())
        .all()
    )
    summary = _compute_issue_summary(all_issues, connectivity_health=_evaluate_connectivity_health(all_comps))

    _emit_clash_updated_event(
        db,
        project_id=project.id,
        actor_id=user.id,
        revision_id=rev.id,
        payload={
            "action": "run",
            "revision_id": rev.id,
            "active_clash_count": summary["activeClashCount"],
            "new_clash_count": new_clash_count,
            "reopened_count": reopened_count,
            "auto_resolved_count": auto_resolved_count,
            "readiness_score": summary["readinessScore"],
        },
    )

    log_audit_event(
        db,
        user_id=user.id,
        action="bim.coordination.run",
        entity_type="model_revision",
        entity_id=str(rev.id),
        project_id=project.id,
        metadata={
            "revisionId": rev.id,
            "totalComponentsChecked": detection["total_components_checked"],
            "activeClashCount": summary["activeClashCount"],
            "newClashCount": new_clash_count,
            "autoResolvedCount": auto_resolved_count,
            "readinessScore": summary["readinessScore"],
        },
    )

    return {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "disciplines": list(DISCIPLINES),
        "disciplineLabels": DISCIPLINE_LABELS,
        "disciplineCounts": detection["discipline_counts"],
        "totalComponentsChecked": detection["total_components_checked"],
        "hardToleranceMm": detection["hard_tolerance_mm"],
        "clearanceMm": detection["clearance_mm"],
        "newClashCount": new_clash_count,
        "reopenedCount": reopened_count,
        "autoResolvedCount": auto_resolved_count,
        **summary,
        "federatedModels": [_serialize_federated_model(fm) for fm in fed_rows],
        "issues": [_serialize_issue(iss) for iss in all_issues],
    }


@router.get("/bim-coordination/issues")
def list_bim_coordination_issues(
    project_id: int,
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    discipline: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List tracked BIM coordination issues with optional status, severity, or discipline filters."""
    require_project_access(db, project_id, user.id, min_role="viewer")
    _ensure_bim_tables(db)

    q = db.query(BimCoordinationIssue).filter(BimCoordinationIssue.project_id == project_id)
    if status and status != "all":
        q = q.filter(BimCoordinationIssue.status == status.strip().lower())
    if severity and severity != "all":
        q = q.filter(BimCoordinationIssue.severity == severity.strip().lower())
    if discipline and discipline != "all":
        d_up = discipline.strip().upper()
        q = q.filter((BimCoordinationIssue.discipline_a == d_up) | (BimCoordinationIssue.discipline_b == d_up))

    rows = q.order_by(BimCoordinationIssue.id.asc()).all()
    return {
        "projectId": project_id,
        "count": len(rows),
        "issues": [_serialize_issue(r) for r in rows],
    }


@router.post("/bim-coordination/issues")
def create_manual_coordination_issue(
    project_id: int,
    payload: ManualIssueCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a manual BCF-style coordination RFI / observation issue."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)

    rev = _latest_revision(db, project_id)
    da = payload.discipline_a.strip().upper()
    db_code = payload.discipline_b.strip().upper()
    if da not in DISCIPLINES:
        da = "STR"
    if db_code not in DISCIPLINES:
        db_code = "MEP"
    sev = payload.severity.strip().lower()
    if sev not in VALID_SEVERITIES:
        sev = "major"

    c_xyz = (
        [float(payload.centroid_xyz[0]), float(payload.centroid_xyz[1]), float(payload.centroid_xyz[2])]
        if len(payload.centroid_xyz) >= 3
        else [0.0, 0.0, 0.0]
    )
    now_dt = datetime.now(timezone.utc)
    iss = BimCoordinationIssue(
        project_id=project.id,
        revision_id=rev.id if rev else None,
        clash_key=f"manual-{uuid4().hex[:12]}",
        title=payload.title.strip(),
        description=payload.description.strip(),
        discipline_a=da,
        discipline_b=db_code,
        clash_type="manual",
        severity=sev,
        status="open",
        assigned_to=(payload.assigned_to or f"{db_code} Coordinator").strip(),
        component_a_id=payload.component_a_id.strip(),
        component_b_id=payload.component_b_id.strip(),
        component_a_name=payload.component_a_id.strip(),
        component_b_name=payload.component_b_id.strip(),
        centroid_xyz_json=c_xyz,
        penetration_mm=0.0,
        viewpoint_json={"centroid": c_xyz, "cameraOffset": [6.0, -6.0, 4.5]},
        comments_json=[],
        created_at=now_dt,
        updated_at=now_dt,
    )
    db.add(iss)
    db.commit()
    db.refresh(iss)
    return _serialize_issue(iss)


@router.patch("/bim-coordination/issues/{issue_id}")
def update_bim_coordination_issue(
    project_id: int,
    issue_id: int,
    payload: IssueUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update issue status, assignee, severity, or append a coordination comment."""
    require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)

    iss = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.id == issue_id, BimCoordinationIssue.project_id == project_id)
        .first()
    )
    if iss is None:
        raise HTTPException(404, "BIM coordination issue not found.")

    prev_status = iss.status
    if payload.status is not None:
        norm_st = payload.status.strip().lower()
        if norm_st not in VALID_STATUSES:
            raise HTTPException(400, f"Invalid status '{payload.status}'. Expected one of {sorted(VALID_STATUSES)}.")
        iss.status = norm_st

    if payload.severity is not None:
        norm_sev = payload.severity.strip().lower()
        if norm_sev not in VALID_SEVERITIES:
            raise HTTPException(400, f"Invalid severity '{payload.severity}'. Expected one of {sorted(VALID_SEVERITIES)}.")
        iss.severity = norm_sev

    if payload.assigned_to is not None:
        iss.assigned_to = payload.assigned_to.strip()

    if payload.comment and payload.comment.strip():
        comments = list(iss.comments_json) if isinstance(iss.comments_json, list) else []
        author = (payload.comment_author or getattr(user, "full_name", None) or getattr(user, "email", None) or "BIM Coordinator")
        comments.append(
            {
                "author": str(author),
                "text": payload.comment.strip(),
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }
        )
        iss.comments_json = comments

    iss.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(iss)

    all_issues = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.project_id == project_id)
        .all()
    )
    all_comps = _collect_project_components(db, project_id)
    summary = _compute_issue_summary(all_issues, connectivity_health=_evaluate_connectivity_health(all_comps))

    if payload.status is not None or iss.status != prev_status:
        _emit_clash_updated_event(
            db,
            project_id=project_id,
            actor_id=user.id,
            revision_id=iss.revision_id,
            payload={
                "action": "issue_status_updated",
                "issue_id": iss.id,
                "clash_key": iss.clash_key,
                "previous_status": prev_status,
                "status": iss.status,
                "active_clash_count": summary["activeClashCount"],
                "readiness_score": summary["readinessScore"],
            },
        )

    return {
        "issue": _serialize_issue(iss),
        "readinessScore": summary["readinessScore"],
        "activeClashCount": summary["activeClashCount"],
        "statusCounts": summary["statusCounts"],
    }


@router.post("/bim-coordination/federate-ifc")
async def federate_external_ifc_model(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Import and federate an external discipline IFC STEP model (MEP / ARCH / STR / GEO) for 3D clash detection.

    Accepts either `application/json` (`{ filename, discipline, name, ifc_text, offset_xyz, rotation_z_deg }`)
    or `multipart/form-data` (`file`, `discipline`, `name`, `offset_x`, `offset_y`, `offset_z`, `rotation_z_deg`).
    """
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)

    content_type = (request.headers.get("content-type") or "").lower()
    raw_bytes: bytes
    filename = "federated_overlay.ifc"
    discipline = "MEP"
    model_name = ""
    offset_xyz = (0.0, 0.0, 0.0)
    rotation_z_deg = 0.0

    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(400, "Missing 'file' field in multipart IFC upload.")
        raw_bytes = await upload.read()  # type: ignore[misc]
        filename = str(getattr(upload, "filename", None) or filename)
        discipline = str(form.get("discipline") or "MEP").strip().upper()
        model_name = str(form.get("name") or "").strip()
        offset_xyz = (
            float(form.get("offset_x") or 0.0),
            float(form.get("offset_y") or 0.0),
            float(form.get("offset_z") or 0.0),
        )
        rotation_z_deg = float(form.get("rotation_z_deg") or 0.0)
    else:
        body = await request.json()
        if not isinstance(body, dict) or not body.get("ifc_text"):
            raise HTTPException(400, "Expected JSON body with 'ifc_text' containing ISO-10303-21 IFC STEP content.")
        raw_bytes = str(body["ifc_text"]).encode("utf-8")
        filename = str(body.get("filename") or filename)
        discipline = str(body.get("discipline") or "MEP").strip().upper()
        model_name = str(body.get("name") or "").strip()
        off = body.get("offset_xyz")
        if isinstance(off, (list, tuple)) and len(off) >= 3:
            offset_xyz = (float(off[0]), float(off[1]), float(off[2]))
        rotation_z_deg = float(body.get("rotation_z_deg") or 0.0)

    if discipline not in DISCIPLINES:
        discipline = "MEP"
    if not model_name:
        model_name = f"{discipline} Overlay ({filename})"

    ifc_filename = filename if filename.lower().endswith(".ifc") else f"{filename}.ifc"
    try:
        ingested = ingest_attachment(
            raw_bytes,
            filename=ifc_filename,
            user_id=user.id,
            project_id=project.id,
        )
    except AttachmentRejectedError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    prefix = f"fed-{discipline.lower()}-{uuid4().hex[:6]}"
    try:
        parsed_components = parse_ifc_to_components(
            raw_bytes,
            discipline=discipline,
            model_prefix=prefix,
            offset_xyz=offset_xyz,
            rotation_z_deg=rotation_z_deg,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    fm = FederatedModel(
        project_id=project.id,
        name=model_name,
        discipline=discipline,
        source_filename=filename,
        offset_xyz_json=[offset_xyz[0], offset_xyz[1], offset_xyz[2]],
        rotation_z_deg=rotation_z_deg,
        component_count=len(parsed_components),
        components_json=parsed_components,
        visible=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(fm)
    db.commit()
    db.refresh(fm)

    log_audit_event(
        db,
        user_id=user.id,
        action="bim.federate_ifc",
        entity_type="federated_model",
        entity_id=str(fm.id),
        project_id=project.id,
        metadata={
            "name": fm.name,
            "discipline": fm.discipline,
            "filename": filename,
            "componentCount": fm.component_count,
            "source_sha256": ingested.sha256,
            "attachment_id": ingested.attachment_id,
        },
    )

    return _serialize_federated_model(fm, include_components=True)


@router.get("/bim-coordination/federated")
def list_federated_models(
    project_id: int,
    include_components: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List federated external IFC discipline models attached to this project."""
    require_project_access(db, project_id, user.id, min_role="viewer")
    _ensure_bim_tables(db)
    rows = (
        db.query(FederatedModel)
        .filter(FederatedModel.project_id == project_id)
        .order_by(FederatedModel.id.asc())
        .all()
    )
    return {
        "projectId": project_id,
        "federatedModels": [_serialize_federated_model(r, include_components=include_components) for r in rows],
    }


@router.patch("/bim-coordination/federated/{model_id}")
def toggle_federated_model_visibility(
    project_id: int,
    model_id: int,
    payload: FederatedVisibilityPatch,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Toggle visibility/inclusion of a federated discipline model in clash checks."""
    require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)
    fm = (
        db.query(FederatedModel)
        .filter(FederatedModel.id == model_id, FederatedModel.project_id == project_id)
        .first()
    )
    if fm is None:
        raise HTTPException(404, "Federated model not found.")
    fm.visible = bool(payload.visible)
    db.commit()
    db.refresh(fm)
    return _serialize_federated_model(fm)


@router.delete("/bim-coordination/federated/{model_id}")
def delete_federated_model(
    project_id: int,
    model_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Remove a federated external IFC model overlay."""
    require_project_access(db, project_id, user.id, min_role="editor")
    _ensure_bim_tables(db)
    fm = (
        db.query(FederatedModel)
        .filter(FederatedModel.id == model_id, FederatedModel.project_id == project_id)
        .first()
    )
    if fm is None:
        raise HTTPException(404, "Federated model not found.")
    db.delete(fm)
    db.commit()
    return {"deleted": True, "modelId": model_id}


@router.get("/bim-coordination/export.bcfzip")
def export_project_bcf21(
    project_id: int,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download a standards-compliant buildingSMART BCF 2.1 (.bcfzip) package for Revit / Navisworks / Tekla / BIMcollab."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    _ensure_bim_tables(db)

    q = db.query(BimCoordinationIssue).filter(BimCoordinationIssue.project_id == project_id)
    if status and status != "all":
        q = q.filter(BimCoordinationIssue.status == status.strip().lower())
    issues = q.order_by(BimCoordinationIssue.id.asc()).all()

    bcf_bytes = build_bcf21_zip(project.name, [_serialize_issue(iss) for iss in issues])
    filename = f"project_{project.id}_coordination.bcfzip"
    return Response(
        content=bcf_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/bim-coordination/export.csv")
def export_project_coordination_csv(
    project_id: int,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download the BIM coordination clash & issue tracking schedule as a UTF-8 CSV."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    _ensure_bim_tables(db)

    q = db.query(BimCoordinationIssue).filter(BimCoordinationIssue.project_id == project_id)
    if status and status != "all":
        q = q.filter(BimCoordinationIssue.status == status.strip().lower())
    issues = q.order_by(BimCoordinationIssue.id.asc()).all()

    csv_bytes = build_coordination_csv([_serialize_issue(iss) for iss in issues])
    filename = f"project_{project.id}_clash_schedule.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/bim/validate-ifc")
async def validate_project_ifc_ids(
    project_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Validate an uploaded/inline IFC STEP file (or active project IFC export) against buildingSMART IDS 1.0."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    content_type = (request.headers.get("content-type") or "").lower()
    ifc_input: str | bytes | None = None
    ids_path: str | None = None
    schema = "auto"

    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            ifc_input = await upload.read()  # type: ignore[misc]
        if form.get("ids_path"):
            ids_path = str(form.get("ids_path"))
        if form.get("schema"):
            schema = str(form.get("schema"))
    else:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if isinstance(body, dict):
            if body.get("ifc_text"):
                ifc_input = str(body["ifc_text"])
            if body.get("ids_path"):
                ids_path = str(body["ids_path"])
            if body.get("schema"):
                schema = str(body["schema"])

    if ifc_input is None:
        rev = _latest_revision(db, project_id)
        if rev is None or not isinstance(rev.document_json, dict):
            raise HTTPException(400, "No IFC content provided and project has no active model revision.")
        ifc_input = generate_ifc(
            rev.document_json,
            project_name=project.name,
            revision_id=rev.revision_number,
            schema=schema,
        )

    try:
        report = validate_ifc_against_ids(ifc_input, ids_path=ids_path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"IDS validation error: {exc}") from exc

    return {"projectId": project.id, **report}


@router.post("/bim/viewport-resolution")
@router.post("/bim-coordination/viewport-resolution")
def update_project_viewport_resolution(
    project_id: int,
    payload: ViewportResolutionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Switch viewport render resolution without mutating component LOD or engineering quantities."""
    require_project_access(db, project_id, user.id, min_role="editor")
    rev = _latest_revision(db, project_id)
    if rev is None or not isinstance(rev.document_json, dict):
        raise HTTPException(404, "No model revision found for project.")
    try:
        res = set_viewport_resolution(rev.document_json, payload.resolution)  # type: ignore[arg-type]
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "projectId": project_id,
        "revisionId": rev.id,
        "render_resolution": res["render_resolution"],
        "lod_summary": res["lod_summary"],
    }


@router.post("/bim/cde-evaluate")
@router.post("/bim-coordination/cde/evaluate")
def evaluate_project_cde_transition(
    project_id: int,
    payload: CdeEvaluateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Evaluate ISO 19650 CDE transition eligibility for the active project revision."""
    require_project_access(db, project_id, user.id, min_role="editor")
    rev = _latest_revision(db, project_id)
    doc = rev.document_json if (rev and isinstance(rev.document_json, dict)) else {"metadata": {}}
    try:
        result = evaluate_cde_transition(
            doc,
            payload.target_state,
            suitability_code=payload.suitability_code,
            open_comments=payload.open_comments,
            actor=user.email or user.name or f"user:{user.id}",
            container_id=payload.container_id,
            revision_code=payload.revision_code,
            national_annex=payload.national_annex,
            intended_purpose=payload.intended_purpose,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"projectId": project_id, **result}
