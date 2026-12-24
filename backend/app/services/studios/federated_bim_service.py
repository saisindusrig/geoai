"""Four-Studio Federated BIM Service (M1).

Manages isolated per-studio working models (`StudioWorkingModel`), cross-modal
advisory leases (`ModelElementLease` + `CadEntityLock`), live presence
(`StudioPresence`), disjoint-ownership federation merges via the sole writer
`ProjectCommandService.commit_external_revision(...)`, element-UID revision
diffs, AI proposal drafts, approval/rejection gates, and forward-immutable
rollbacks.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.project_access import (
    ALL_STUDIOS,
    require_project_access,
    require_project_capability,
)
from app.db.models import (
    BimCoordinationIssue,
    CadDocumentBlob,
    CadEntityLock,
    DesignScenario,
    ModelElementLease,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioPresence,
    StudioPublishHistory,
    StudioRevalidationRun,
    StudioWorkingModel,
    User,
)
from app.domain.studio_collaboration import (
    ElementDiffItem,
    ExportBlockerItem,
    ExportGateDecision,
    ModelDiffResponse,
    ModelLeaseRequest,
    ModelLeaseResponse,
    PendingAiProposal,
    StudioApprovalRequest,
    StudioDraftSaveRequest,
    StudioOverviewCard,
    StudioOverviewResponse,
    StudioPermissions,
    StudioPresenceHeartbeatRequest,
    StudioPresenceItem,
    StudioPublishHistoryItem,
    StudioPublishRequest,
    StudioPullRequest,
    StudioRejectRequest,
    StudioRollbackRequest,
    StudioStatusLiteral,
    StudioWorkingStateResponse,
)
from app.services.assistant.storage import lock_project
from app.services.design.bim_coordination import classify_bim_discipline, run_bim_clash_detection
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.governance.dependency_graph import (
    MULTIDISCIPLINE_DEPENDENCY_GRAPH,
    studio_for_node,
)
from app.services.governance.models import DesignReadinessLiteral, StudioLiteral
from app.services.governance.readiness import evaluate_lod_status
from app.services.pipeline.command_service import (
    ProjectCommandService,
    canonical_hash,
)

_STUDIO_TO_BIM_DISCIPLINES: dict[StudioLiteral, frozenset[str]] = {
    "architecture": frozenset({"ARCH"}),
    "structural": frozenset({"STR", "DET"}),
    "mepf": frozenset({"MEP"}),
    "civil": frozenset({"GEO"}),
}

_STUDIO_TRIGGER_NODES: dict[StudioLiteral, str] = {
    "architecture": "arch_spatial_program_and_massing",
    "structural": "frame_topology_and_2nd_order_analysis",
    "mepf": "mepf_hvac_plumbing_fire_networks",
    "civil": "geotech_stratigraphy_and_fem",
}

_PRESENCE_TTL_SECONDS = 300


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utcnow_iso() -> str:
    return _utcnow().isoformat()


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_working_etag(studio_id: str, working_revision_number: int, doc_sha256: str) -> str:
    return f'"wip-{studio_id}-{working_revision_number}-{doc_sha256[:12]}"'


def _normalize_etag(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val:
        return None
    if val.startswith("W/"):
        val = val[2:].strip()
    return val


def _require_if_match(if_match: str | None, current_etag: str, *, changed_scope: str) -> None:
    norm_if = _normalize_etag(if_match)
    if norm_if is None:
        raise HTTPException(
            status_code=428,
            detail={
                "code": "PRECONDITION_REQUIRED",
                "message": "If-Match header is required on mutating studio endpoints.",
                "current_etag": current_etag,
                "changed_scope": changed_scope,
            },
        )
    if norm_if == "*":
        return
    norm_cur = _normalize_etag(current_etag) or ""
    if norm_if != norm_cur and norm_if.strip('"') != norm_cur.strip('"'):
        raise HTTPException(
            status_code=412,
            detail={
                "code": "PRECONDITION_FAILED",
                "message": "If-Match ETag does not match current studio working model. Refresh and retry.",
                "expected_etag": if_match,
                "current_etag": current_etag,
                "changed_scope": changed_scope,
            },
        )


def _validate_studio_id(studio_id: str) -> StudioLiteral:
    norm = (studio_id or "").strip().lower()
    if norm not in ALL_STUDIOS:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_STUDIO_ID",
                "message": f"Invalid studio_id '{studio_id}'. Must be one of {list(ALL_STUDIOS)}.",
            },
        )
    return norm  # type: ignore[return-value]


def get_element_uid(comp: dict[str, Any]) -> str:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    uid = meta.get("element_uid") or comp.get("id") or ""
    return str(uid).strip()


def classify_component_owner(comp: dict[str, Any]) -> StudioLiteral:
    """Deterministically classify a 3D component to its owning studio."""
    if not isinstance(comp, dict):
        return "structural"

    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    ownership = meta.get("ownership") if isinstance(meta.get("ownership"), dict) else {}
    explicit = ownership.get("owner_studio") or meta.get("owner_studio") or comp.get("owner_studio")
    if isinstance(explicit, str) and explicit.strip().lower() in ALL_STUDIOS:
        return explicit.strip().lower()  # type: ignore[return-value]

    ident = comp.get("identity") if isinstance(comp.get("identity"), dict) else {}
    univ_ident = ((comp.get("universal") or {}).get("identity") or {}) if isinstance(comp.get("universal"), dict) else {}
    catalog_id = str(
        comp.get("catalog_id") or ident.get("catalog_id") or univ_ident.get("catalog_id") or ""
    ).strip().lower()

    if catalog_id.startswith("arch_"):
        return "architecture"
    if catalog_id.startswith(("str_", "hw.", "det.")):
        return "structural"
    if catalog_id.startswith("mep_"):
        return "mepf"
    if catalog_id.startswith(("geo.", "tr.", "sp.", "civil")):
        return "civil"

    discipline = str(comp.get("discipline") or meta.get("discipline") or "").strip().upper()
    if discipline == "ARCH":
        return "architecture"
    if discipline in ("STR", "DET"):
        return "structural"
    if discipline == "MEP":
        return "mepf"
    if discipline == "GEO":
        return "civil"

    cat = str(comp.get("category") or comp.get("layer") or comp.get("layer_group") or "").strip().lower()
    cid = str(comp.get("id") or comp.get("name") or "").strip().lower()
    tokens = f"{cat} {cid}"

    if any(tok in tokens for tok in ("mep_", "mepf", "hvac", "plumbing", "electrical", "cable_tray", "conduit", "sprinkler", "fire_")) or re.search(
        r"(?<![a-z])(mep|pipe|pipes|duct|ducts)(?![a-z])", tokens
    ):
        if "pt_duct" not in tokens and "pt-duct" not in tokens:
            return "mepf"

    if any(
        tok in tokens
        for tok in (
            "civil",
            "roads",
            "road_",
            "bridges",
            "bridge_",
            "drainage",
            "alignment",
            "corridor",
            "geotech",
            "strata",
            "borehole",
            "terrain",
            "excavation",
            "backfill",
            "embankment",
            "subbase",
            "subgrade",
            "culvert",
            "retaining",
            "railway",
            "tunnel",
        )
    ):
        return "civil"

    if any(
        tok in tokens
        for tok in (
            "arch",
            "wall",
            "door",
            "window",
            "roof",
            "room",
            "cladding",
            "glazing",
            "curtain_wall",
            "facade",
            "stair",
            "railing",
            "partition",
            "skylight",
            "canopy",
            "ceiling",
        )
    ):
        return "architecture"

    if any(
        tok in tokens
        for tok in (
            "str_",
            "columns",
            "column",
            "beams",
            "beam",
            "slabs",
            "slab",
            "trusses",
            "truss",
            "girder",
            "steel",
            "rebar",
            "bolt",
            "baseplate",
            "base_plate",
            "gusset",
            "stiffener",
            "footing",
            "pile",
            "pedestal",
        )
    ):
        return "structural"

    # Fall back to BIM discipline classifier
    bim_disc = classify_bim_discipline(comp)
    if bim_disc == "ARCH":
        return "architecture"
    if bim_disc == "MEP":
        return "mepf"
    if bim_disc == "GEO":
        return "civil"
    return "structural"


def _stamp_component_ownership(comp: dict[str, Any], studio_id: StudioLiteral, index: int) -> dict[str, Any]:
    out = deepcopy(comp)
    meta = out.get("metadata") if isinstance(out.get("metadata"), dict) else {}
    raw_uid = meta.get("element_uid") or out.get("id") or f"{studio_id}-comp-{index + 1}"
    uid = str(raw_uid).strip()
    out["id"] = uid
    meta["element_uid"] = uid
    meta["owner_studio"] = studio_id
    ownership = meta.get("ownership") if isinstance(meta.get("ownership"), dict) else {}
    ownership["owner_studio"] = studio_id
    meta["ownership"] = ownership
    out["metadata"] = meta
    if "visible" not in out:
        out["visible"] = True
    return out


def _build_default_authoritative_doc(
    components: list[dict[str, Any]] | None = None,
    studio_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    smeta = dict(studio_meta or {})
    return {
        "components": list(components or []),
        "studio_parameters": dict(smeta.get("studio_parameters") or {}),
        "overlays": dict(smeta.get("overlays") or {}),
        "views_2d": list(smeta.get("views_2d") or []),
        "schedules": list(smeta.get("schedules") or []),
        "governance": dict(smeta.get("governance") or {}),
    }


def _compute_studio_permissions(role: str, allowed_studios: list[str], studio_id: StudioLiteral) -> StudioPermissions:
    is_owner = role == "owner"
    can_edit_studio = is_owner or (role == "editor" and studio_id in allowed_studios)
    can_review_studio = is_owner or (role == "reviewer" and (not allowed_studios or studio_id in allowed_studios))
    return StudioPermissions(
        role=role,
        can_view=True,
        can_edit=can_edit_studio,
        can_publish=can_edit_studio,
        can_approve=can_review_studio,
        can_reject=can_review_studio,
        can_rollback=can_edit_studio,
        allowed_studios=list(allowed_studios),
    )


def _require_reviewer_or_owner(
    db: Session,
    project_id: int,
    user_id: int,
    studio_id: StudioLiteral,
) -> tuple[Project, str, list[str]]:
    return require_project_capability(
        db,
        project_id,
        user_id,
        "studio:technical_review",
        studio_id=studio_id,
    )


def _ensure_scenario_and_head(db: Session, project: Project, *, collaborative_mode: bool = True) -> tuple[DesignScenario, ProjectHead]:
    head = db.get(ProjectHead, project.id, populate_existing=True)
    scenario: DesignScenario | None = None
    if head is not None and head.canonical_scenario_id is not None:
        cand = db.get(DesignScenario, head.canonical_scenario_id)
        if cand is not None and cand.project_id == project.id:
            scenario = cand
    if scenario is None:
        scenario = (
            db.query(DesignScenario)
            .filter(DesignScenario.project_id == project.id)
            .order_by(DesignScenario.id.asc())
            .first()
        )
    if scenario is None:
        scenario = DesignScenario(
            project_id=project.id,
            name="Federated Four-Studio Scenario",
            input_parameters_json={"source": "federated_bim"},
            design_output_json={},
            assumptions_json=[],
            status="ready",
        )
        db.add(scenario)
        db.flush()
    if head is None:
        head = ProjectHead(
            project_id=project.id,
            canonical_scenario_id=scenario.id,
            head_revision_id=None,
            head_etag='"rev-0-empty"',
            collaborative_mode=collaborative_mode,
            event_sequence=0,
        )
        db.add(head)
        db.flush()
    elif head.canonical_scenario_id is None:
        head.canonical_scenario_id = scenario.id
        db.flush()
    return scenario, head


def _get_head_and_revision(db: Session, project_id: int) -> tuple[ProjectHead | None, ModelRevision | None]:
    head = db.get(ProjectHead, project_id, populate_existing=True)
    head_rev: ModelRevision | None = None
    if head is not None and head.head_revision_id is not None:
        head_rev = db.get(ModelRevision, head.head_revision_id, populate_existing=True)
    if head_rev is None:
        head_rev = (
            db.query(ModelRevision)
            .filter(ModelRevision.project_id == project_id)
            .order_by(ModelRevision.id.desc())
            .first()
        )
    return head, head_rev


def _emit_project_event(
    db: Session,
    *,
    project_id: int,
    event_type: str,
    actor_id: int | None,
    studio_id: StudioLiteral | None = None,
    revision_id: int | None = None,
    etag: str | None = None,
    payload: dict[str, Any] | None = None,
    default_collaborative_mode: bool = True,
) -> ProjectEvent:
    lock_project(db, project_id)
    head = db.get(ProjectHead, project_id, populate_existing=True)
    if head is None:
        head = ProjectHead(
            project_id=project_id,
            canonical_scenario_id=None,
            head_revision_id=revision_id,
            head_etag=etag or '"rev-0-empty"',
            collaborative_mode=bool(default_collaborative_mode),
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
        event_type=event_type[:64],
        revision_id=revision_id if revision_id is not None else head.head_revision_id,
        etag=etag or head.head_etag or '"rev-0-empty"',
        actor_id=actor_id,
        studio_id=studio_id,
        payload_json=payload or {},
    )
    db.add(ev)
    db.flush()
    try:
        from app.services.governance.revalidation_orchestrator import notify_sse_wakeup

        notify_sse_wakeup(project_id, event_type, sequence=int(ev.sequence))
    except Exception:
        pass
    return ev


def _purge_expired_leases(db: Session, project_id: int, now: datetime) -> None:
    for row in db.query(ModelElementLease).filter(ModelElementLease.project_id == project_id).all():
        if _ensure_utc(row.expires_at) <= now:
            db.delete(row)
    for row in db.query(CadEntityLock).filter(CadEntityLock.project_id == project_id).all():
        if _ensure_utc(row.expires_at) <= now:
            db.delete(row)
    db.flush()


def _serialize_clash_issue(iss: BimCoordinationIssue) -> dict[str, Any]:
    return {
        "id": iss.id,
        "clash_key": iss.clash_key,
        "title": iss.title,
        "description": iss.description or "",
        "discipline_a": iss.discipline_a,
        "discipline_b": iss.discipline_b,
        "clash_type": iss.clash_type,
        "severity": iss.severity,
        "status": iss.status,
        "component_a_id": iss.component_a_id,
        "component_b_id": iss.component_b_id,
        "centroid_xyz": iss.centroid_xyz_json or [0.0, 0.0, 0.0],
        "penetration_mm": float(iss.penetration_mm or 0.0),
    }


def _issue_touches_studio(iss: BimCoordinationIssue, studio_id: StudioLiteral, studio_uids: set[str]) -> bool:
    discs = _STUDIO_TO_BIM_DISCIPLINES[studio_id]
    if iss.discipline_a in discs or iss.discipline_b in discs:
        return True
    if iss.component_a_id in studio_uids or iss.component_b_id in studio_uids:
        return True
    return False


def _sync_bim_clashes(
    db: Session,
    *,
    project_id: int,
    revision_id: int,
    revision_number: int,
    components: list[dict[str, Any]],
) -> dict[str, int]:
    detection = run_bim_clash_detection(components)
    existing_issues = (
        db.query(BimCoordinationIssue)
        .filter(BimCoordinationIssue.project_id == project_id)
        .all()
    )
    existing_by_key: dict[str, BimCoordinationIssue] = {
        iss.clash_key: iss for iss in existing_issues if iss.clash_type != "manual"
    }

    now_dt = _utcnow()
    now_iso = now_dt.isoformat()
    active_keys: set[str] = set()
    new_count = 0
    reopened_count = 0
    auto_resolved_count = 0

    for c in detection.get("clashes") or []:
        ck = str(c["clash_key"])
        active_keys.add(ck)
        if ck in existing_by_key:
            iss = existing_by_key[ck]
            iss.revision_id = revision_id
            iss.title = c["title"]
            iss.description = c["description"]
            iss.discipline_a = c["discipline_a"]
            iss.discipline_b = c["discipline_b"]
            iss.clash_type = c["clash_type"]
            iss.severity = c["severity"]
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
                        "text": f"Re-opened automatically in Revision #{revision_number}: clash recurred.",
                        "createdAt": now_iso,
                    }
                )
                iss.comments_json = comments
                reopened_count += 1
        else:
            db.add(
                BimCoordinationIssue(
                    project_id=project_id,
                    revision_id=revision_id,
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
                    viewpoint_json={"centroid": c["centroid_xyz"], "cameraOffset": [6.0, -6.0, 4.5]},
                    comments_json=[],
                    created_at=now_dt,
                    updated_at=now_dt,
                )
            )
            new_count += 1

    for ck, iss in existing_by_key.items():
        if ck not in active_keys and iss.status in ("open", "in_review"):
            iss.status = "resolved"
            iss.revision_id = revision_id
            iss.updated_at = now_dt
            comments = list(iss.comments_json) if isinstance(iss.comments_json, list) else []
            comments.append(
                {
                    "author": "StruvoCivil Auto-Verify",
                    "text": f"Auto-resolved in Revision #{revision_number}: 3D spatial conflict cleared.",
                    "createdAt": now_iso,
                }
            )
            iss.comments_json = comments
            auto_resolved_count += 1

    db.flush()
    active_blocking = (
        db.query(BimCoordinationIssue)
        .filter(
            BimCoordinationIssue.project_id == project_id,
            BimCoordinationIssue.status.in_(("open", "in_review")),
            BimCoordinationIssue.severity.in_(("critical", "major")),
        )
        .count()
    )
    return {
        "new_clashes": new_count,
        "reopened_clashes": reopened_count,
        "auto_resolved_clashes": auto_resolved_count,
        "blocking_clash_count": int(active_blocking),
    }


def _compute_component_diff(
    from_comps: list[dict[str, Any]],
    to_comps: list[dict[str, Any]],
    *,
    open_issues: list[BimCoordinationIssue] | None = None,
) -> tuple[int, int, int, list[ElementDiffItem]]:
    from_map: dict[str, dict[str, Any]] = {}
    for c in from_comps:
        if isinstance(c, dict):
            uid = get_element_uid(c)
            if uid:
                from_map[uid] = c

    to_map: dict[str, dict[str, Any]] = {}
    for c in to_comps:
        if isinstance(c, dict):
            uid = get_element_uid(c)
            if uid:
                to_map[uid] = c

    clash_counts: dict[str, int] = {}
    for iss in open_issues or []:
        if iss.status in ("open", "in_review"):
            if iss.component_a_id:
                clash_counts[iss.component_a_id] = clash_counts.get(iss.component_a_id, 0) + 1
            if iss.component_b_id:
                clash_counts[iss.component_b_id] = clash_counts.get(iss.component_b_id, 0) + 1

    items: list[ElementDiffItem] = []
    added_count = 0
    removed_count = 0
    modified_count = 0

    all_uids = sorted(set(from_map.keys()) | set(to_map.keys()))
    for uid in all_uids:
        old_c = from_map.get(uid)
        new_c = to_map.get(uid)
        if old_c is None and new_c is not None:
            added_count += 1
            items.append(
                ElementDiffItem(
                    element_uid=uid,
                    name=str(new_c.get("name") or uid),
                    owner_studio=classify_component_owner(new_c),
                    change_type="added",
                    transform_delta={"before": None, "after": new_c.get("transform")},
                    parameter_deltas={},
                    clash_impact_count=clash_counts.get(uid, 0),
                )
            )
        elif old_c is not None and new_c is None:
            removed_count += 1
            items.append(
                ElementDiffItem(
                    element_uid=uid,
                    name=str(old_c.get("name") or uid),
                    owner_studio=classify_component_owner(old_c),
                    change_type="removed",
                    transform_delta={"before": old_c.get("transform"), "after": None},
                    parameter_deltas={},
                    clash_impact_count=clash_counts.get(uid, 0),
                )
            )
        elif old_c is not None and new_c is not None:
            if canonical_hash(old_c) == canonical_hash(new_c):
                continue
            modified_count += 1
            old_t = old_c.get("transform")
            new_t = new_c.get("transform")
            t_delta = {"before": old_t, "after": new_t} if canonical_hash(old_t) != canonical_hash(new_t) else None
            p_deltas: dict[str, dict[str, Any]] = {}
            for key in ("name", "category", "catalog_id", "geometry", "material", "identity", "universal"):
                if canonical_hash(old_c.get(key)) != canonical_hash(new_c.get(key)):
                    p_deltas[key] = {"before": old_c.get(key), "after": new_c.get(key)}
            items.append(
                ElementDiffItem(
                    element_uid=uid,
                    name=str(new_c.get("name") or old_c.get("name") or uid),
                    owner_studio=classify_component_owner(new_c),
                    change_type="modified",
                    transform_delta=t_delta,
                    parameter_deltas=p_deltas,
                    clash_impact_count=clash_counts.get(uid, 0),
                )
            )

    return added_count, removed_count, modified_count, items


def _downstream_studios_for_publish(studio_id: StudioLiteral) -> list[StudioLiteral]:
    from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator

    return RevalidationOrchestrator.downstream_studios_for_publish(
        studio_id,
        trigger_node=_STUDIO_TRIGGER_NODES.get(studio_id),
    )


class FederatedBimService:
    """Authoritative orchestrator for isolated studio working models and federated BIM merges."""

    def get_or_init_working_model(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        user_id: int | None = None,
    ) -> StudioWorkingModel:
        sid = _validate_studio_id(studio_id)
        existing = (
            db.query(StudioWorkingModel)
            .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == sid)
            .first()
        )
        if existing is not None:
            return existing

        _, head_rev = _get_head_and_revision(db, project_id)
        studio_comps: list[dict[str, Any]] = []
        studio_meta: dict[str, Any] = {}
        base_rev_id: int | None = None
        pub_rev_id: int | None = None
        init_status: StudioStatusLiteral = "draft"

        if head_rev is not None and isinstance(head_rev.document_json, dict):
            base_rev_id = head_rev.id
            raw_comps = head_rev.document_json.get("components") or []
            for idx, comp in enumerate(raw_comps):
                if isinstance(comp, dict) and classify_component_owner(comp) == sid:
                    studio_comps.append(_stamp_component_ownership(comp, sid, idx))
            studios_meta = (head_rev.document_json.get("metadata") or {}).get("studios") or {}
            if isinstance(studios_meta, dict) and isinstance(studios_meta.get(sid), dict):
                studio_meta = deepcopy(studios_meta[sid])
            if studio_comps:
                pub_rev_id = head_rev.id
                init_status = "published"

        auth_doc = _build_default_authoritative_doc(studio_comps, studio_meta)
        doc_sha = _canonical_sha256(auth_doc)
        etag = make_working_etag(sid, 1, doc_sha)

        row = StudioWorkingModel(
            project_id=project_id,
            studio_id=sid,
            status=init_status,
            working_revision_number=1,
            working_etag=etag,
            working_doc_sha256=doc_sha,
            base_federated_revision_id=base_rev_id,
            published_federated_revision_id=pub_rev_id,
            authoritative_doc_json=auth_doc,
            pending_ai_proposals_json=[],
            updated_by=user_id,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row
        except IntegrityError:
            found = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == sid)
                .first()
            )
            if found is None:
                raise
            return found

    def _latest_revalidation_status(self, db: Session, project_id: int, studio_id: StudioLiteral) -> str:
        run = (
            db.query(StudioRevalidationRun)
            .filter(
                StudioRevalidationRun.project_id == project_id,
                StudioRevalidationRun.target_studio == studio_id,
                StudioRevalidationRun.status != "superseded",
            )
            .order_by(StudioRevalidationRun.id.desc())
            .first()
        )
        return str(run.status) if run is not None else "idle"

    def _derive_readiness_state(
        self,
        *,
        head_doc: dict[str, Any] | None = None,
        components: list[dict[str, Any]],
        qa_passed: bool,
        blocking_clashes: int,
        is_approved: bool = False,
        reval_status: str = "idle",
    ) -> DesignReadinessLiteral:
        from app.services.governance.export_readiness_gate import _derive_readiness_state as _gate_derive_readiness

        _ = is_approved
        return _gate_derive_readiness(
            head_doc=head_doc,
            components=components,
            qa_passed=qa_passed,
            blocking_clashes=blocking_clashes,
            no_blockers=True,
            reval_blocked=reval_status in ("queued", "running", "attention_required", "failed"),
            has_unverified_assumed=False,
        )

    def _evaluate_gate_internal(
        self,
        db: Session,
        project_id: int,
        *,
        target_studio: StudioLiteral | None = None,
    ) -> ExportGateDecision:
        """Delegate export & approval gate evaluation to M3 ExportReadinessGate."""
        from app.services.governance.export_readiness_gate import ExportReadinessGate

        return ExportReadinessGate.evaluate_export_readiness(
            db,
            project_id,
            target_studio=target_studio,
        )

    def _active_presence_items(
        self,
        db: Session,
        project_id: int,
        *,
        studio_id: StudioLiteral | None = None,
    ) -> list[StudioPresenceItem]:
        cutoff = _utcnow() - timedelta(seconds=_PRESENCE_TTL_SECONDS)
        q = db.query(StudioPresence).filter(StudioPresence.project_id == project_id)
        if studio_id is not None:
            q = q.filter(StudioPresence.studio_id == studio_id)
        rows = q.order_by(StudioPresence.last_seen_at.desc()).all()
        items: list[StudioPresenceItem] = []
        for row in rows:
            if _ensure_utc(row.last_seen_at) < cutoff:
                continue
            u = db.get(User, row.user_id)
            items.append(
                StudioPresenceItem(
                    user_id=row.user_id,
                    user_name=u.name if u else f"User {row.user_id}",
                    user_email=u.email if u else "",
                    studio_id=row.studio_id,  # type: ignore[arg-type]
                    workflow_stage=row.workflow_stage,  # type: ignore[arg-type]
                    selected_element_uid=row.selected_element_uid,
                    last_seen_at=_ensure_utc(row.last_seen_at).isoformat(),
                )
            )
        return items

    def _build_working_state_response(
        self,
        db: Session,
        project_id: int,
        wm: StudioWorkingModel,
        *,
        role: str,
        allowed_studios: list[str],
    ) -> StudioWorkingStateResponse:
        sid: StudioLiteral = wm.studio_id  # type: ignore[assignment]
        head, head_rev = _get_head_and_revision(db, project_id)
        head_rev_id = head_rev.id if head_rev is not None else None
        has_upstream_updates = bool(
            head_rev_id is not None and wm.base_federated_revision_id != head_rev_id
        )

        upstream_summaries: list[str] = []
        if has_upstream_updates and head_rev_id is not None:
            hist_q = (
                db.query(StudioPublishHistory)
                .filter(
                    StudioPublishHistory.project_id == project_id,
                    StudioPublishHistory.action == "publish",
                    StudioPublishHistory.studio_id != sid,
                )
            )
            if wm.base_federated_revision_id is not None:
                hist_q = hist_q.filter(StudioPublishHistory.federated_revision_id > wm.base_federated_revision_id)
            for h in hist_q.order_by(StudioPublishHistory.id.desc()).limit(10).all():
                upstream_summaries.append(
                    f"{h.studio_id.title()} published revision #{h.federated_revision_id}"
                    + (f": {h.comment}" if h.comment else "")
                )

        underlay: list[dict[str, Any]] = []
        shared_ctx: dict[str, Any] = {}
        if head_rev is not None and isinstance(head_rev.document_json, dict):
            shared_ctx = {
                "origin": deepcopy(head_rev.document_json.get("origin") or {}),
                "project_type": head_rev.document_json.get("project_type"),
                "studios_metadata": {
                    k: v
                    for k, v in ((head_rev.document_json.get("metadata") or {}).get("studios") or {}).items()
                    if k != sid and isinstance(v, dict)
                },
            }
            for comp in head_rev.document_json.get("components") or []:
                if isinstance(comp, dict) and classify_component_owner(comp) != sid:
                    c_copy = deepcopy(comp)
                    c_copy.setdefault("metadata", {})["read_only_underlay"] = True
                    underlay.append(c_copy)

        studio_comps = list((wm.authoritative_doc_json or {}).get("components") or [])
        studio_uids = {get_element_uid(c) for c in studio_comps if isinstance(c, dict)}
        open_issues = (
            db.query(BimCoordinationIssue)
            .filter(
                BimCoordinationIssue.project_id == project_id,
                BimCoordinationIssue.status.in_(("open", "in_review")),
            )
            .order_by(BimCoordinationIssue.id.asc())
            .all()
        )
        open_clashes_for_studio = [
            _serialize_clash_issue(iss)
            for iss in open_issues
            if _issue_touches_studio(iss, sid, studio_uids)
        ]

        reval_status = self._latest_revalidation_status(db, project_id, sid)
        proposals = [
            PendingAiProposal.model_validate(p)
            for p in (wm.pending_ai_proposals_json or [])
            if isinstance(p, dict)
        ]
        gate = self._evaluate_gate_internal(db, project_id, target_studio=sid)

        return StudioWorkingStateResponse(
            project_id=project_id,
            studio_id=sid,
            status=wm.status,  # type: ignore[arg-type]
            working_revision_number=int(wm.working_revision_number or 1),
            working_etag=wm.working_etag,
            working_doc_sha256=wm.working_doc_sha256,
            base_federated_revision_id=wm.base_federated_revision_id,
            federated_head_revision_id=head_rev_id,
            has_upstream_updates=has_upstream_updates,
            upstream_update_summaries=upstream_summaries,
            authoritative_doc=deepcopy(wm.authoritative_doc_json or _build_default_authoritative_doc()),
            federated_underlay_components=underlay,
            shared_interface_context=shared_ctx,
            open_clashes_for_studio=open_clashes_for_studio,
            revalidation_status=reval_status,
            pending_ai_proposals=proposals,
            readiness_state=gate.readiness_state if gate.eligible or studio_comps else "CONCEPTUAL",
            export_eligible=gate.eligible,
            export_blockers=gate.blockers,
            permissions=_compute_studio_permissions(role, allowed_studios, sid),
        )

    def get_working_state(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = require_project_access(db, project_id, user_id, min_role="viewer")
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        db.commit()
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def get_overview(
        self,
        db: Session,
        project_id: int,
        user_id: int,
    ) -> StudioOverviewResponse:
        require_project_access(db, project_id, user_id, min_role="viewer")
        head, head_rev = _get_head_and_revision(db, project_id)
        head_rev_id = head_rev.id if head_rev is not None else None
        head_etag = head.head_etag if (head is not None and head.head_etag) else '"rev-0-empty"'

        open_issues = (
            db.query(BimCoordinationIssue)
            .filter(
                BimCoordinationIssue.project_id == project_id,
                BimCoordinationIssue.status.in_(("open", "in_review")),
            )
            .all()
        )
        all_presence = self._active_presence_items(db, project_id)
        cards: dict[StudioLiteral, StudioOverviewCard] = {}

        for sid in ALL_STUDIOS:
            wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
            comps = list((wm.authoritative_doc_json or {}).get("components") or [])
            uids = {get_element_uid(c) for c in comps if isinstance(c, dict)}
            clash_count = sum(1 for iss in open_issues if _issue_touches_studio(iss, sid, uids))
            reval_status = self._latest_revalidation_status(db, project_id, sid)
            studio_gate = self._evaluate_gate_internal(db, project_id, target_studio=sid)
            pending_count = sum(
                1
                for p in (wm.pending_ai_proposals_json or [])
                if isinstance(p, dict) and p.get("status", "pending") == "pending"
            )
            cards[sid] = StudioOverviewCard(
                studio_id=sid,
                status=wm.status,  # type: ignore[arg-type]
                working_revision_number=int(wm.working_revision_number or 1),
                working_etag=wm.working_etag,
                base_federated_revision_id=wm.base_federated_revision_id,
                published_federated_revision_id=wm.published_federated_revision_id,
                has_upstream_updates=bool(head_rev_id is not None and wm.base_federated_revision_id != head_rev_id),
                open_clashes_count=clash_count,
                revalidation_status=reval_status,
                readiness_state=studio_gate.readiness_state if comps else "CONCEPTUAL",
                pending_proposals_count=pending_count,
                active_collaborators=[p for p in all_presence if p.studio_id == sid],
            )

        db.commit()
        overall_gate = self._evaluate_gate_internal(db, project_id, target_studio=None)
        return StudioOverviewResponse(
            project_id=project_id,
            federated_head_revision_id=head_rev_id,
            federated_head_etag=head_etag,
            export_eligible=overall_gate.eligible,
            export_blockers=overall_gate.blockers,
            studios=cards,
        )

    def _validate_draft_ownership(
        self,
        db: Session,
        project_id: int,
        studio_id: StudioLiteral,
        components: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        # Collect element_uids owned by other studios in working models & federated head
        foreign_owners: dict[str, StudioLiteral] = {}
        _, head_rev = _get_head_and_revision(db, project_id)
        if head_rev is not None and isinstance(head_rev.document_json, dict):
            for c in head_rev.document_json.get("components") or []:
                if isinstance(c, dict):
                    owner = classify_component_owner(c)
                    if owner != studio_id:
                        uid = get_element_uid(c)
                        if uid:
                            foreign_owners[uid] = owner
        for other_wm in (
            db.query(StudioWorkingModel)
            .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id != studio_id)
            .all()
        ):
            for c in (other_wm.authoritative_doc_json or {}).get("components") or []:
                if isinstance(c, dict):
                    uid = get_element_uid(c)
                    if uid:
                        foreign_owners[uid] = other_wm.studio_id  # type: ignore[assignment]

        normalized: list[dict[str, Any]] = []
        seen_uids: set[str] = set()
        for idx, raw in enumerate(components):
            if not isinstance(raw, dict):
                raise HTTPException(
                    status_code=422,
                    detail={"code": "INVALID_COMPONENT", "message": f"components[{idx}] must be an object."},
                )
            classified = classify_component_owner(raw)
            if classified != studio_id:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "OWNERSHIP_VIOLATION",
                        "message": (
                            f"Component '{raw.get('id') or raw.get('name') or idx}' classifies to '{classified}' "
                            f"studio and cannot be edited inside '{studio_id}'."
                        ),
                        "owner_studio": classified,
                        "target_studio": studio_id,
                    },
                )
            stamped = _stamp_component_ownership(raw, studio_id, idx)
            uid = get_element_uid(stamped)
            if uid in foreign_owners:
                owner = foreign_owners[uid]
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "OWNERSHIP_VIOLATION",
                        "message": f"Element '{uid}' is owned by '{owner}' studio and cannot be mutated by '{studio_id}'.",
                        "element_uid": uid,
                        "owner_studio": owner,
                        "target_studio": studio_id,
                    },
                )
            if uid in seen_uids:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "DUPLICATE_ELEMENT_UID", "message": f"Duplicate element_uid '{uid}' in draft."},
                )
            seen_uids.add(uid)
            normalized.append(stamped)
        return normalized

    def _check_cross_leases_for_draft(
        self,
        db: Session,
        *,
        project_id: int,
        studio_id: StudioLiteral,
        user_id: int,
        old_comps: list[dict[str, Any]],
        new_comps: list[dict[str, Any]],
    ) -> None:
        now = _utcnow()
        _purge_expired_leases(db, project_id, now)

        old_by_uid = {get_element_uid(c): c for c in old_comps if isinstance(c, dict) and get_element_uid(c)}
        new_by_uid = {get_element_uid(c): c for c in new_comps if isinstance(c, dict) and get_element_uid(c)}

        mutated_uids: set[str] = set()
        mutated_layers: set[str] = set()
        mutated_zones: set[str] = set()

        for uid in set(old_by_uid.keys()) | set(new_by_uid.keys()):
            o = old_by_uid.get(uid)
            n = new_by_uid.get(uid)
            if o is None or n is None or canonical_hash(o) != canonical_hash(n):
                mutated_uids.add(uid)
                for c in (o, n):
                    if isinstance(c, dict):
                        cat = str(c.get("category") or c.get("layer") or "").strip()
                        if cat:
                            mutated_layers.add(cat)
                        meta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
                        for cad_key in ("cad_wall_id", "cad2d_entity_id"):
                            if meta.get(cad_key):
                                mutated_uids.add(str(meta[cad_key]))
                        zid = (meta.get("ownership") or {}).get("zone_id") or meta.get("zone_id")
                        if zid:
                            mutated_zones.add(str(zid))

        if not mutated_uids and not mutated_layers and not mutated_zones:
            return

        active_leases = (
            db.query(ModelElementLease)
            .filter(ModelElementLease.project_id == project_id, ModelElementLease.studio_id == studio_id)
            .all()
        )
        for lease in active_leases:
            if int(lease.holder_user_id) == int(user_id):
                continue
            hit = (
                (lease.scope in ("entity", "component") and lease.target_id in mutated_uids)
                or (lease.scope == "layer" and lease.target_id in mutated_layers)
                or (lease.scope == "zone" and lease.target_id in mutated_zones)
            )
            if hit:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "LEASE_CONFLICT",
                        "message": f"{lease.scope.title()} '{lease.target_id}' is currently leased by user {lease.holder_user_id}.",
                        "scope": lease.scope,
                        "target_id": lease.target_id,
                        "holder_user_id": lease.holder_user_id,
                        "expires_at": _ensure_utc(lease.expires_at).isoformat(),
                    },
                )

        active_cad_locks = (
            db.query(CadEntityLock)
            .filter(CadEntityLock.project_id == project_id, CadEntityLock.studio_id == studio_id)
            .all()
        )
        for lk in active_cad_locks:
            if int(lk.holder_user_id) == int(user_id):
                continue
            hit = (
                (lk.target_kind == "entity" and lk.target_id in mutated_uids)
                or (lk.target_kind == "layer" and lk.target_id in mutated_layers)
            )
            if hit:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "LEASE_CONFLICT",
                        "message": f"2D CAD {lk.target_kind} '{lk.target_id}' is locked by user {lk.holder_user_id}.",
                        "scope": lk.target_kind,
                        "target_id": lk.target_id,
                        "holder_user_id": lk.holder_user_id,
                        "expires_at": _ensure_utc(lk.expires_at).isoformat(),
                    },
                )

    def save_draft(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioDraftSaveRequest,
        *,
        if_match: str | None,
        user_id: int,
        commit: bool = True,
        emit_event: bool = True,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=sid
        )
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        _require_if_match(if_match, wm.working_etag, changed_scope=f"studio:{sid}:draft")

        normalized_comps = self._validate_draft_ownership(db, project_id, sid, req.components)
        old_comps = list((wm.authoritative_doc_json or {}).get("components") or [])
        self._check_cross_leases_for_draft(
            db,
            project_id=project_id,
            studio_id=sid,
            user_id=user_id,
            old_comps=old_comps,
            new_comps=normalized_comps,
        )

        auth_doc = deepcopy(wm.authoritative_doc_json or _build_default_authoritative_doc())
        auth_doc["components"] = normalized_comps
        if req.studio_parameters is not None:
            auth_doc["studio_parameters"] = deepcopy(req.studio_parameters)
        if req.analysis_snapshot is not None:
            wm.analysis_snapshot_json = deepcopy(req.analysis_snapshot)

        new_rev_num = int(wm.working_revision_number or 1) + 1
        new_sha = _canonical_sha256(auth_doc)
        new_etag = make_working_etag(sid, new_rev_num, new_sha)

        wm.authoritative_doc_json = auth_doc
        wm.working_revision_number = new_rev_num
        wm.working_doc_sha256 = new_sha
        wm.working_etag = new_etag
        wm.status = "draft"
        wm.updated_by = user_id
        wm.updated_at = _utcnow()

        if emit_event:
            _emit_project_event(
                db,
                project_id=project_id,
                event_type="studio.draft_saved",
                actor_id=user_id,
                studio_id=sid,
                etag=new_etag,
                payload={
                    "studio_id": sid,
                    "working_revision_number": new_rev_num,
                    "component_count": len(normalized_comps),
                    "comment": req.comment,
                },
            )
        if commit:
            db.commit()
            db.refresh(wm)
        else:
            db.flush()
        if (
            normalized_comps
            and db.query(CadDocumentBlob.project_id)
            .filter(CadDocumentBlob.project_id == project_id, CadDocumentBlob.studio_id == sid)
            .first()
            is not None
        ):
            from app.services.cad_kernel.studio_parametric_sync import project_3d_delta_to_2d_sheets

            project_3d_delta_to_2d_sheets(db, project_id, sid, normalized_comps, user_id)
            if commit:
                db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def sync_3d_to_2d(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        components: list[dict[str, Any]],
        user_id: int,
    ) -> dict[str, Any]:
        sid = _validate_studio_id(studio_id)
        require_project_access(db, project_id, user_id, min_role="editor", studio_id=sid)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        normalized_comps = self._validate_draft_ownership(db, project_id, sid, components)
        old_comps = list((wm.authoritative_doc_json or {}).get("components") or [])
        self._check_cross_leases_for_draft(
            db,
            project_id=project_id,
            studio_id=sid,
            user_id=user_id,
            old_comps=old_comps,
            new_comps=normalized_comps,
        )
        # Also verify no foreign leases/CAD locks exist on any explicitly synced targets even if identical to draft
        self._check_cross_leases_for_draft(
            db,
            project_id=project_id,
            studio_id=sid,
            user_id=user_id,
            old_comps=[],
            new_comps=normalized_comps,
        )
        from app.services.cad_kernel.studio_parametric_sync import project_3d_delta_to_2d_sheets

        return project_3d_delta_to_2d_sheets(db, project_id, sid, normalized_comps, user_id)

    def _schedule_revalidation_after_publish(
        self,
        db: Session,
        *,
        project_id: int,
        publish_history_id: int | None,
        trigger_studio: StudioLiteral,
        federated_revision_id: int,
        actor_id: int | None = None,
    ) -> None:
        """Schedule publish-triggered downstream revalidation DAG via M3 RevalidationOrchestrator."""
        from app.core.config import settings
        from app.services.governance.revalidation_orchestrator import (
            RevalidationOrchestrator,
            _is_in_memory_sqlite,
        )

        use_arq = bool(getattr(settings, "USE_ARQ_WORKER", False))
        run_inline = (not use_arq) and _is_in_memory_sqlite(db)
        if not use_arq and not run_inline:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                run_inline = True

        RevalidationOrchestrator.schedule_after_publish(
            db,
            project_id,
            publish_history_id,
            trigger_studio,
            federated_revision_id,
            actor_id=actor_id,
            run_inline=run_inline,
            dispatch_async=not run_inline,
        )

    def publish_studio(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioPublishRequest,
        *,
        if_match: str | None,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        project, role, allowed_studios = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=sid
        )

        lock_project(db, project.id)
        wm = self.get_or_init_working_model(db, project.id, sid, user_id=user_id)
        _require_if_match(if_match, wm.working_etag, changed_scope=f"studio:{sid}:publish")

        scenario, head = _ensure_scenario_and_head(db, project, collaborative_mode=True)
        head_rev = (
            db.get(ModelRevision, head.head_revision_id, populate_existing=True)
            if head.head_revision_id is not None
            else None
        )

        # Approved slice reopen guard: remains protected across other studios' publishes
        is_approved_slice = (wm.status == "approved") or (
            wm.approved_at is not None and wm.published_federated_revision_id is not None
        )
        if is_approved_slice:
            if role not in ("owner", "reviewer") or not req.confirm_reopen_approved:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "APPROVED_SLICE_REOPEN_REQUIRED",
                        "message": (
                            f"{sid.title()} studio is currently approved. "
                            "A project owner or reviewer must confirm reopening before publishing changes."
                        ),
                        "studio_id": sid,
                    },
                )

        # Promote unclassified project_type before commit_external_revision(normalize_document=True)
        if str(project.project_type or "").strip().lower() == "unclassified":
            project.project_type = "road" if sid == "civil" else "building"
            db.flush()

        # Disjoint ownership merge onto current federated head
        if head_rev is not None and isinstance(head_rev.document_json, dict):
            merged_doc = deepcopy(head_rev.document_json)
            existing_comps = list(merged_doc.get("components") or [])
        else:
            merged_doc = {
                "schema_version": 1,
                "project_id": project.id,
                "scenario_id": scenario.id,
                "project_type": project.project_type,
                "units": getattr(project, "units", None) or "metric",
                "origin": {
                    "lng": float(
                        project.origin_lng
                        if getattr(project, "origin_lng", None) is not None
                        else (getattr(project, "center_lng", None) or 0.0)
                    ),
                    "lat": float(
                        project.origin_lat
                        if getattr(project, "origin_lat", None) is not None
                        else (getattr(project, "center_lat", None) or 0.0)
                    ),
                    "elevation_m": float(getattr(project, "offset_h_m", None) or 0.0),
                    "heading_deg": 0.0,
                },
                "generator_parameters": {},
                "components": [],
                "metadata": {"source": "studio_federated_publish", "frame": "local_enu_meters", "studios": {}},
            }
            existing_comps = []

        other_comps = [
            deepcopy(c)
            for c in existing_comps
            if isinstance(c, dict) and classify_component_owner(c) != sid
        ]
        raw_studio_comps = list((wm.authoritative_doc_json or {}).get("components") or [])
        studio_comps = self._validate_draft_ownership(db, project.id, sid, raw_studio_comps)
        merged_comps = [*other_comps, *studio_comps]

        merged_doc["project_id"] = project.id
        merged_doc["scenario_id"] = scenario.id
        merged_doc["project_type"] = project.project_type
        merged_doc["components"] = merged_comps

        # Sync studio metadata cleanly while preserving other studios' slices verbatim
        doc_meta = merged_doc.setdefault("metadata", {})
        studios_meta = dict(doc_meta.get("studios") or {})
        auth_doc = wm.authoritative_doc_json or {}
        prev_studio_snap = dict(studios_meta.get(sid) or {})
        snap_gov = dict(auth_doc.get("governance") or {})
        new_studio_snap: dict[str, Any] = {
            **prev_studio_snap,
            "studio_id": sid,
            "working_revision_number": int(wm.working_revision_number or 1),
            "working_doc_sha256": wm.working_doc_sha256,
            "component_count": len(studio_comps),
            "studio_parameters": deepcopy(auth_doc.get("studio_parameters") or {}),
            "views_2d": deepcopy(auth_doc.get("views_2d") or []),
            "schedules": deepcopy(auth_doc.get("schedules") or []),
            "overlays": deepcopy(auth_doc.get("overlays") or {}),
            "published_at": _utcnow_iso(),
        }
        if snap_gov.get("readiness_state"):
            new_studio_snap["readiness_state"] = snap_gov["readiness_state"]
        auth_studio_snap = auth_doc.get("studio_snapshot") if isinstance(auth_doc.get("studio_snapshot"), dict) else {}
        for src_snap in (auth_studio_snap, wm.analysis_snapshot_json):
            if isinstance(src_snap, dict):
                for k in ("owner_summary", "engineer_deliverables", "metrics", "alignment_spec", "readiness_state"):
                    if k in src_snap and src_snap[k] is not None:
                        new_studio_snap[k] = deepcopy(src_snap[k])
        if sid == "civil" and new_studio_snap.get("alignment_spec") is not None:
            doc_meta["alignment_spec"] = deepcopy(new_studio_snap["alignment_spec"])
        studios_meta[sid] = new_studio_snap
        doc_meta["studios"] = studios_meta

        # Enforce non-clash 6-gate Pre-Save BIM QA before touching federated head;
        # cross-studio 3D clashes commit into federated revision so BimCoordinationIssue,
        # RevalidationOrchestrator, PendingAiProposal, and ExportReadinessGate handle them cleanly.
        qa_report = evaluate_pre_save_bim_qa(merged_doc, strict_catalog_identity=True)
        qa_counts = qa_report.get("counts") or {}
        non_clash_violations = (
            not studio_comps
            or any(
                int(qa_counts.get(k) or 0) > 0
                for k in (
                    "empty_model",
                    "identity_and_catalog",
                    "structural_connectivity",
                    "rebar_validation",
                    "4d_sequencing",
                    "evidence_and_false_pass",
                    "math_to_bim_gates",
                )
            )
            or any(str(v.get("gate") or "").lower() != "bim_clashes" for v in (qa_report.get("violations") or []))
        )
        if not qa_report.get("passed", False) and non_clash_violations:
            blockers = [
                {
                    "gate": v.get("gate"),
                    "code": v.get("code"),
                    "component_id": v.get("component_id") or v.get("component_a_id"),
                    "message": v.get("message"),
                }
                for v in (qa_report.get("violations") or [])
            ]
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "BIM_QA_FAILED",
                    "message": qa_report.get("summary") or "6-Gate Pre-Save BIM QA failed on federated merge.",
                    "qa_report": qa_report,
                    "blockers": blockers,
                },
            )
        publish_qa_mode = "warn" if (not qa_report.get("passed", True)) else "enforce"

        # Diff summary against previous federated slice for StudioPublishHistory
        prev_studio_comps = [
            c for c in existing_comps if isinstance(c, dict) and classify_component_owner(c) == sid
        ]
        added_n, removed_n, modified_n, _ = _compute_component_diff(prev_studio_comps, studio_comps)

        clash_sync_holder: dict[str, int] = {}

        def _after_flush_clash_sync(rev: ModelRevision, doc: dict[str, Any]) -> None:
            sync_stats = _sync_bim_clashes(
                db,
                project_id=project.id,
                revision_id=rev.id,
                revision_number=rev.revision_number,
                components=list(doc.get("components") or []),
            )
            clash_sync_holder.update(sync_stats)

        commit_res = ProjectCommandService().commit_external_revision(
            db,
            project_id=project.id,
            scenario_id=scenario.id,
            actor_id=user_id,
            document=merged_doc,
            source="studio_federated_publish",
            action=f"studio_{sid}_publish",
            event_type="studio.published",
            prompt=req.comment or f"Published {sid} studio working model",
            studio_id=sid,
            min_role="editor",
            command_id=req.command_id,
            allow_in_collaborative_mode=True,
            preserve_pipeline_metadata=True,
            normalize_document=True,
            validate_doc=True,
            bim_qa_mode=publish_qa_mode,
            event_payload={
                "studio_id": sid,
                "working_revision_number": int(wm.working_revision_number or 1),
                "added_count": added_n,
                "removed_count": removed_n,
                "modified_count": modified_n,
                "comment": req.comment,
            },
            after_flush_hook=_after_flush_clash_sync,
            commit=False,
        )

        # Supersede any older queued/running revalidations targeting this newly-published studio
        for old_run in (
            db.query(StudioRevalidationRun)
            .filter(
                StudioRevalidationRun.project_id == project.id,
                StudioRevalidationRun.target_studio == sid,
                StudioRevalidationRun.status.in_(("queued", "running")),
            )
            .all()
        ):
            old_run.status = "superseded"

        wm.status = "published"
        wm.published_federated_revision_id = commit_res.revision.id
        wm.base_federated_revision_id = commit_res.revision.id
        wm.approved_by = None
        wm.approved_at = None
        wm.rejection_reason = None
        if isinstance(wm.analysis_snapshot_json, dict) and wm.analysis_snapshot_json:
            updated_asnap = dict(wm.analysis_snapshot_json)
            updated_asnap["review_branch_parent_revision_id"] = commit_res.revision.id
            updated_asnap.pop("pending_clarification_id", None)
            wm.analysis_snapshot_json = updated_asnap
        wm.updated_by = user_id
        wm.updated_at = _utcnow()

        impacted_studios = _downstream_studios_for_publish(sid)
        marked_stale: list[str] = []
        for other_sid in ALL_STUDIOS:
            if other_sid == sid:
                continue
            other_wm = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project.id, StudioWorkingModel.studio_id == other_sid)
                .first()
            )
            if other_wm is None:
                continue
            # NEVER overwrite uncommitted "draft" or "rejected" status!
            if other_wm.status in ("draft", "rejected"):
                continue
            if other_sid in impacted_studios:
                if other_wm.status == "approved":
                    other_wm.status = "stale"
                    marked_stale.append(other_sid)
                elif other_wm.status == "published":
                    other_wm.status = "needs_pull"

        blocking_clashes = int(clash_sync_holder.get("blocking_clash_count", 0))
        pub_hist = StudioPublishHistory(
            project_id=project.id,
            studio_id=sid,
            action="publish",
            working_revision_number=int(wm.working_revision_number or 1),
            federated_revision_id=commit_res.revision.id,
            diff_summary_json={
                "added": added_n,
                "removed": removed_n,
                "modified": modified_n,
                "impacted_studios": impacted_studios,
                "marked_stale": marked_stale,
            },
            qa_passed=bool(qa_report.get("passed", True)),
            blocking_clash_count=blocking_clashes,
            actor_id=user_id,
            comment=req.comment,
        )
        db.add(pub_hist)
        db.flush()

        _emit_project_event(
            db,
            project_id=project.id,
            event_type="clash.updated",
            actor_id=user_id,
            studio_id=sid,
            revision_id=commit_res.revision.id,
            etag=commit_res.etag,
            payload={
                "action": "studio_publish_clash_sync",
                "studio_id": sid,
                "revision_id": commit_res.revision.id,
                **clash_sync_holder,
            },
        )
        if impacted_studios:
            _emit_project_event(
                db,
                project_id=project.id,
                event_type="dependency.impacted",
                actor_id=user_id,
                studio_id=sid,
                revision_id=commit_res.revision.id,
                etag=commit_res.etag,
                payload={
                    "trigger_studio": sid,
                    "impacted_studios": impacted_studios,
                    "marked_stale": marked_stale,
                    "federated_revision_id": commit_res.revision.id,
                },
            )

        self._schedule_revalidation_after_publish(
            db,
            project_id=project.id,
            publish_history_id=pub_hist.id,
            trigger_studio=sid,
            federated_revision_id=commit_res.revision.id,
            actor_id=user_id,
        )

        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project.id, wm, role=role, allowed_studios=allowed_studios)

    def pull_federated_updates(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioPullRequest,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=sid
        )
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        _, head_rev = _get_head_and_revision(db, project_id)

        if head_rev is not None:
            wm.base_federated_revision_id = head_rev.id
            if not req.preserve_draft and isinstance(head_rev.document_json, dict):
                pulled_comps = [
                    _stamp_component_ownership(c, sid, idx)
                    for idx, c in enumerate(head_rev.document_json.get("components") or [])
                    if isinstance(c, dict) and classify_component_owner(c) == sid
                ]
                auth_doc = deepcopy(wm.authoritative_doc_json or _build_default_authoritative_doc())
                auth_doc["components"] = pulled_comps
                new_rev = int(wm.working_revision_number or 1) + 1
                new_sha = _canonical_sha256(auth_doc)
                wm.authoritative_doc_json = auth_doc
                wm.working_revision_number = new_rev
                wm.working_doc_sha256 = new_sha
                wm.working_etag = make_working_etag(sid, new_rev, new_sha)
            if wm.status == "needs_pull":
                wm.status = "published" if wm.published_federated_revision_id == head_rev.id else "draft"

        wm.updated_by = user_id
        wm.updated_at = _utcnow()
        db.add(
            StudioPublishHistory(
                project_id=project_id,
                studio_id=sid,
                action="pull",
                working_revision_number=int(wm.working_revision_number or 1),
                federated_revision_id=head_rev.id if head_rev else None,
                diff_summary_json={"preserve_draft": bool(req.preserve_draft)},
                qa_passed=True,
                blocking_clash_count=0,
                actor_id=user_id,
                comment="Pulled federated upstream updates",
            )
        )
        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def compare_models(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str | None = None,
        from_rev: int | None = None,
        to_rev: int | None = None,
        compare_draft: bool = False,
    ) -> ModelDiffResponse:
        require_project_access(db, project_id, user_id, min_role="viewer")
        sid = _validate_studio_id(studio_id) if studio_id is not None else None

        def _rev_comps(rev_id: int | None) -> list[dict[str, Any]]:
            if rev_id is None:
                return []
            r = db.get(ModelRevision, rev_id)
            if r is None or r.project_id != project_id or not isinstance(r.document_json, dict):
                raise HTTPException(
                    status_code=404,
                    detail={"code": "REVISION_NOT_FOUND", "message": f"Model revision {rev_id} not found."},
                )
            comps = [c for c in (r.document_json.get("components") or []) if isinstance(c, dict)]
            if sid is not None:
                comps = [c for c in comps if classify_component_owner(c) == sid]
            return comps

        open_issues = (
            db.query(BimCoordinationIssue)
            .filter(
                BimCoordinationIssue.project_id == project_id,
                BimCoordinationIssue.status.in_(("open", "in_review")),
            )
            .all()
        )

        if compare_draft:
            if sid is None:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "STUDIO_REQUIRED", "message": "studio_id is required when compare_draft=true."},
                )
            wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
            if from_rev is not None:
                base_id = from_rev
            elif wm.base_federated_revision_id is not None:
                base_id = wm.base_federated_revision_id
            else:
                _, head_rev_for_diff = _get_head_and_revision(db, project_id)
                base_id = head_rev_for_diff.id if head_rev_for_diff is not None else None
            from_comps = _rev_comps(base_id)
            to_comps = [
                c
                for c in ((wm.authoritative_doc_json or {}).get("components") or [])
                if isinstance(c, dict)
            ]
            from_label = f"rev-{base_id or 0}"
            to_label = f"draft-{sid}-v{wm.working_revision_number}"
        else:
            revs = (
                db.query(ModelRevision)
                .filter(ModelRevision.project_id == project_id)
                .order_by(ModelRevision.id.asc())
                .all()
            )
            eff_to = to_rev if to_rev is not None else (revs[-1].id if revs else None)
            if from_rev is not None:
                eff_from = from_rev
            else:
                earlier = [r.id for r in revs if eff_to is not None and r.id < eff_to]
                eff_from = earlier[-1] if earlier else None
            from_comps = _rev_comps(eff_from)
            to_comps = _rev_comps(eff_to)
            from_label = f"rev-{eff_from or 0}"
            to_label = f"rev-{eff_to or 0}"

        added_n, removed_n, modified_n, items = _compute_component_diff(
            from_comps, to_comps, open_issues=open_issues
        )
        return ModelDiffResponse(
            project_id=project_id,
            studio_id=sid,
            from_label=from_label,
            to_label=to_label,
            added_count=added_n,
            removed_count=removed_n,
            modified_count=modified_n,
            items=items,
        )

    def approve_studio(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioApprovalRequest,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = _require_reviewer_or_owner(db, project_id, user_id, sid)
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)

        gate = self._evaluate_gate_internal(db, project_id, target_studio=sid)
        if not gate.eligible:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "APPROVAL_BLOCKED",
                    "message": f"Cannot approve {sid} studio: {len(gate.blockers)} unresolved gate blocker(s).",
                    "blockers": [b.model_dump(mode="json") for b in gate.blockers],
                },
            )

        now_dt = _utcnow()
        wm.status = "approved"
        wm.approved_by = user_id
        wm.approved_at = now_dt
        wm.rejection_reason = None
        wm.updated_by = user_id
        wm.updated_at = now_dt

        db.add(
            StudioPublishHistory(
                project_id=project_id,
                studio_id=sid,
                action="approve",
                working_revision_number=int(wm.working_revision_number or 1),
                federated_revision_id=wm.published_federated_revision_id,
                diff_summary_json={"readiness_state": gate.readiness_state},
                qa_passed=gate.qa_passed,
                blocking_clash_count=gate.blocking_clash_count,
                actor_id=user_id,
                comment=req.note,
            )
        )
        _emit_project_event(
            db,
            project_id=project_id,
            event_type="studio.approved",
            actor_id=user_id,
            studio_id=sid,
            revision_id=wm.published_federated_revision_id,
            payload={
                "studio_id": sid,
                "approved_by": user_id,
                "note": req.note,
                "federated_revision_id": wm.published_federated_revision_id,
            },
        )
        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def reject_studio(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioRejectRequest,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = _require_reviewer_or_owner(db, project_id, user_id, sid)
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)

        wm.status = "rejected"
        wm.rejection_reason = req.reason
        wm.approved_by = None
        wm.approved_at = None
        wm.updated_by = user_id
        wm.updated_at = _utcnow()

        db.add(
            StudioPublishHistory(
                project_id=project_id,
                studio_id=sid,
                action="reject",
                working_revision_number=int(wm.working_revision_number or 1),
                federated_revision_id=wm.published_federated_revision_id,
                diff_summary_json={"reason": req.reason},
                qa_passed=True,
                blocking_clash_count=0,
                actor_id=user_id,
                comment=req.reason,
            )
        )
        _emit_project_event(
            db,
            project_id=project_id,
            event_type="studio.rejected",
            actor_id=user_id,
            studio_id=sid,
            revision_id=wm.published_federated_revision_id,
            payload={
                "studio_id": sid,
                "rejected_by": user_id,
                "reason": req.reason,
            },
        )
        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def rollback_studio(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        req: StudioRollbackRequest,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        if req.scope == "federated":
            project, role, allowed_studios = require_project_access(db, project_id, user_id, min_role="owner")
        else:
            project, role, allowed_studios = require_project_access(
                db, project_id, user_id, min_role="editor", studio_id=sid
            )

        lock_project(db, project.id)
        target_rev = db.get(ModelRevision, req.target_revision_id)
        if target_rev is None or target_rev.project_id != project.id or not isinstance(target_rev.document_json, dict):
            raise HTTPException(
                status_code=404,
                detail={"code": "REVISION_NOT_FOUND", "message": f"Target revision {req.target_revision_id} not found."},
            )

        scenario, head = _ensure_scenario_and_head(db, project, collaborative_mode=True)
        _, head_rev = _get_head_and_revision(db, project.id)
        wm = self.get_or_init_working_model(db, project.id, sid, user_id=user_id)

        if req.scope == "federated":
            restored_doc = deepcopy(target_rev.document_json)
            restored_doc["project_id"] = project.id
            restored_doc["scenario_id"] = scenario.id
            restored_doc["project_type"] = project.project_type
        else:
            # Extract target studio slice from target_rev and merge onto current head
            target_slice = [
                _stamp_component_ownership(c, sid, idx)
                for idx, c in enumerate(target_rev.document_json.get("components") or [])
                if isinstance(c, dict) and classify_component_owner(c) == sid
            ]
            if head_rev is not None and isinstance(head_rev.document_json, dict):
                restored_doc = deepcopy(head_rev.document_json)
                other_comps = [
                    deepcopy(c)
                    for c in (restored_doc.get("components") or [])
                    if isinstance(c, dict) and classify_component_owner(c) != sid
                ]
            else:
                restored_doc = deepcopy(target_rev.document_json)
                other_comps = []

            restored_doc["project_id"] = project.id
            restored_doc["scenario_id"] = scenario.id
            restored_doc["project_type"] = project.project_type
            restored_doc["components"] = [*other_comps, *target_slice]
            target_studios_meta = ((target_rev.document_json.get("metadata") or {}).get("studios") or {})
            if isinstance(target_studios_meta, dict) and isinstance(target_studios_meta.get(sid), dict):
                restored_doc.setdefault("metadata", {}).setdefault("studios", {})[sid] = deepcopy(
                    target_studios_meta[sid]
                )

        clash_sync_holder: dict[str, int] = {}

        def _after_flush_clash_sync(rev: ModelRevision, doc: dict[str, Any]) -> None:
            sync_stats = _sync_bim_clashes(
                db,
                project_id=project.id,
                revision_id=rev.id,
                revision_number=rev.revision_number,
                components=list(doc.get("components") or []),
            )
            clash_sync_holder.update(sync_stats)

        commit_res = ProjectCommandService().commit_external_revision(
            db,
            project_id=project.id,
            scenario_id=scenario.id,
            actor_id=user_id,
            document=restored_doc,
            source="studio_rollback",
            action=f"studio_{sid}_rollback",
            event_type="studio.rolled_back",
            prompt=f"Rollback ({req.scope}) to revision #{target_rev.id}: {req.reason}",
            studio_id=sid,
            min_role="owner" if req.scope == "federated" else "editor",
            command_id=req.command_id,
            allow_in_collaborative_mode=True,
            preserve_pipeline_metadata=True,
            normalize_document=True,
            validate_doc=True,
            bim_qa_mode="enforce",
            event_payload={
                "studio_id": sid,
                "scope": req.scope,
                "target_revision_id": target_rev.id,
                "reason": req.reason,
            },
            after_flush_hook=_after_flush_clash_sync,
            commit=False,
        )

        # Update working model for sid (and all studios if scope=="federated")
        studios_to_sync = ALL_STUDIOS if req.scope == "federated" else (sid,)
        for sync_sid in studios_to_sync:
            swm = self.get_or_init_working_model(db, project.id, sync_sid, user_id=user_id)
            new_slice = [
                _stamp_component_ownership(c, sync_sid, idx)
                for idx, c in enumerate(restored_doc.get("components") or [])
                if isinstance(c, dict) and classify_component_owner(c) == sync_sid
            ]
            auth_doc = deepcopy(swm.authoritative_doc_json or _build_default_authoritative_doc())
            auth_doc["components"] = new_slice
            new_rev_num = int(swm.working_revision_number or 1) + 1
            new_sha = _canonical_sha256(auth_doc)
            swm.authoritative_doc_json = auth_doc
            swm.working_revision_number = new_rev_num
            swm.working_doc_sha256 = new_sha
            swm.working_etag = make_working_etag(sync_sid, new_rev_num, new_sha)
            swm.base_federated_revision_id = commit_res.revision.id
            swm.published_federated_revision_id = commit_res.revision.id
            swm.status = "published"
            swm.approved_by = None
            swm.approved_at = None
            swm.rejection_reason = None
            swm.updated_by = user_id
            swm.updated_at = _utcnow()

        impacted_studios = _downstream_studios_for_publish(sid) if req.scope == "studio" else []
        marked_stale: list[str] = []
        for other_sid in impacted_studios:
            other_wm = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project.id, StudioWorkingModel.studio_id == other_sid)
                .first()
            )
            if other_wm is not None and other_wm.status == "approved":
                other_wm.status = "stale"
                marked_stale.append(other_sid)

        db.refresh(wm)
        rb_hist = StudioPublishHistory(
            project_id=project.id,
            studio_id=sid,
            action="rollback",
            working_revision_number=int(wm.working_revision_number or 1),
            federated_revision_id=commit_res.revision.id,
            diff_summary_json={
                "scope": req.scope,
                "target_revision_id": target_rev.id,
                "marked_stale": marked_stale,
            },
            qa_passed=True,
            blocking_clash_count=int(clash_sync_holder.get("blocking_clash_count", 0)),
            actor_id=user_id,
            comment=req.reason,
        )
        db.add(rb_hist)
        db.flush()
        if marked_stale:
            _emit_project_event(
                db,
                project_id=project.id,
                event_type="dependency.impacted",
                actor_id=user_id,
                studio_id=sid,
                revision_id=commit_res.revision.id,
                etag=commit_res.etag,
                payload={"trigger_studio": sid, "marked_stale": marked_stale, "reason": "rollback"},
            )

        self._schedule_revalidation_after_publish(
            db,
            project_id=project.id,
            publish_history_id=rb_hist.id,
            trigger_studio=sid,
            federated_revision_id=commit_res.revision.id,
            actor_id=user_id,
        )

        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project.id, wm, role=role, allowed_studios=allowed_studios)

    def get_history(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        user_id: int,
        *,
        limit: int = 50,
    ) -> list[StudioPublishHistoryItem]:
        sid = _validate_studio_id(studio_id)
        require_project_access(db, project_id, user_id, min_role="viewer")
        rows = (
            db.query(StudioPublishHistory)
            .filter(StudioPublishHistory.project_id == project_id, StudioPublishHistory.studio_id == sid)
            .order_by(StudioPublishHistory.id.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        return [
            StudioPublishHistoryItem(
                id=r.id,
                project_id=r.project_id,
                studio_id=r.studio_id,  # type: ignore[arg-type]
                action=r.action,
                working_revision_number=r.working_revision_number,
                federated_revision_id=r.federated_revision_id,
                diff_summary=dict(r.diff_summary_json or {}),
                qa_passed=bool(r.qa_passed),
                blocking_clash_count=int(r.blocking_clash_count or 0),
                actor_id=r.actor_id,
                comment=r.comment,
                created_at=_ensure_utc(r.created_at).isoformat(),
            )
            for r in rows
        ]

    def apply_proposal_to_draft(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        proposal_id: str,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=sid
        )
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        if wm.status == "approved" and role not in ("owner", "reviewer"):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "APPROVED_SLICE_REOPEN_REQUIRED",
                    "message": (
                        f"{sid.title()} studio is currently approved. "
                        "A project owner or reviewer must reopen it before applying proposal edits."
                    ),
                    "studio_id": sid,
                },
            )
        proposals = list(wm.pending_ai_proposals_json or [])
        target_idx = next(
            (i for i, p in enumerate(proposals) if isinstance(p, dict) and p.get("proposal_id") == proposal_id),
            None,
        )
        if target_idx is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "PROPOSAL_NOT_FOUND", "message": f"Proposal '{proposal_id}' not found."},
            )
        prop = dict(proposals[target_idx])
        if prop.get("status") != "pending":
            raise HTTPException(
                status_code=409,
                detail={"code": "PROPOSAL_NOT_PENDING", "message": f"Proposal '{proposal_id}' is '{prop.get('status')}'."},
            )

        auth_doc = deepcopy(wm.authoritative_doc_json or _build_default_authoritative_doc())
        comps = list(auth_doc.get("components") or [])
        old_comps = deepcopy(comps)
        by_uid = {get_element_uid(c): c for c in comps if isinstance(c, dict) and get_element_uid(c)}
        for idx, patch in enumerate(prop.get("proposed_component_patches") or []):
            if not isinstance(patch, dict):
                continue
            uid = str(patch.get("element_uid") or patch.get("id") or "").strip()
            if uid and uid in by_uid:
                target_c = by_uid[uid]
                if "transform" in patch and isinstance(patch["transform"], dict):
                    target_c["transform"] = {**(target_c.get("transform") or {}), **patch["transform"]}
                if "geometry" in patch and isinstance(patch["geometry"], dict):
                    target_c["geometry"] = {**(target_c.get("geometry") or {}), **patch["geometry"]}
                if "metadata" in patch and isinstance(patch["metadata"], dict):
                    target_c["metadata"] = {**(target_c.get("metadata") or {}), **patch["metadata"]}
                target_c.setdefault("metadata", {})["element_uid"] = uid
                by_uid[uid] = _stamp_component_ownership(target_c, sid, idx)

        patched_comps = list(by_uid.values())
        self._check_cross_leases_for_draft(
            db,
            project_id=project_id,
            studio_id=sid,
            user_id=user_id,
            old_comps=old_comps,
            new_comps=patched_comps,
        )

        if isinstance(prop.get("proposed_parameter_patches"), dict) and prop["proposed_parameter_patches"]:
            auth_doc["studio_parameters"] = {
                **(auth_doc.get("studio_parameters") or {}),
                **prop["proposed_parameter_patches"],
            }

        auth_doc["components"] = patched_comps
        prop["status"] = "applied_to_draft"
        proposals[target_idx] = prop

        new_rev_num = int(wm.working_revision_number or 1) + 1
        new_sha = _canonical_sha256(auth_doc)
        new_etag = make_working_etag(sid, new_rev_num, new_sha)

        wm.authoritative_doc_json = auth_doc
        wm.pending_ai_proposals_json = proposals
        wm.working_revision_number = new_rev_num
        wm.working_doc_sha256 = new_sha
        wm.working_etag = new_etag
        wm.status = "draft"
        wm.updated_by = user_id
        wm.updated_at = _utcnow()

        _emit_project_event(
            db,
            project_id=project_id,
            event_type="studio.draft_saved",
            actor_id=user_id,
            studio_id=sid,
            etag=new_etag,
            payload={"studio_id": sid, "proposal_id": proposal_id, "working_revision_number": new_rev_num},
        )
        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def dismiss_proposal(
        self,
        db: Session,
        project_id: int,
        studio_id: str,
        proposal_id: str,
        user_id: int,
    ) -> StudioWorkingStateResponse:
        sid = _validate_studio_id(studio_id)
        _, role, allowed_studios = require_project_access(
            db, project_id, user_id, min_role="editor", studio_id=sid
        )
        lock_project(db, project_id)
        wm = self.get_or_init_working_model(db, project_id, sid, user_id=user_id)
        proposals = list(wm.pending_ai_proposals_json or [])
        target_idx = next(
            (i for i, p in enumerate(proposals) if isinstance(p, dict) and p.get("proposal_id") == proposal_id),
            None,
        )
        if target_idx is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "PROPOSAL_NOT_FOUND", "message": f"Proposal '{proposal_id}' not found."},
            )
        prop = dict(proposals[target_idx])
        prop["status"] = "dismissed"
        proposals[target_idx] = prop
        wm.pending_ai_proposals_json = proposals
        wm.updated_by = user_id
        wm.updated_at = _utcnow()
        db.commit()
        db.refresh(wm)
        return self._build_working_state_response(db, project_id, wm, role=role, allowed_studios=allowed_studios)

    def heartbeat_presence(
        self,
        db: Session,
        project_id: int,
        req: StudioPresenceHeartbeatRequest,
        user_id: int,
    ) -> list[StudioPresenceItem]:
        require_project_access(db, project_id, user_id, min_role="viewer")
        sid = _validate_studio_id(req.studio_id)
        now = _utcnow()
        row = (
            db.query(StudioPresence)
            .filter(
                StudioPresence.project_id == project_id,
                StudioPresence.user_id == user_id,
                StudioPresence.studio_id == sid,
            )
            .first()
        )
        presence_changed = False
        if row is None:
            row = StudioPresence(
                project_id=project_id,
                user_id=user_id,
                studio_id=sid,
                workflow_stage=req.workflow_stage,
                selected_element_uid=req.selected_element_uid,
                last_seen_at=now,
            )
            try:
                with db.begin_nested():
                    db.add(row)
                    db.flush()
                presence_changed = True
            except IntegrityError:
                row = (
                    db.query(StudioPresence)
                    .filter(
                        StudioPresence.project_id == project_id,
                        StudioPresence.user_id == user_id,
                        StudioPresence.studio_id == sid,
                    )
                    .first()
                )
                if row is None:
                    raise
                presence_changed = (
                    row.workflow_stage != req.workflow_stage
                    or row.selected_element_uid != req.selected_element_uid
                )
                row.workflow_stage = req.workflow_stage
                row.selected_element_uid = req.selected_element_uid
                row.last_seen_at = now
                db.flush()
        else:
            presence_changed = (
                row.workflow_stage != req.workflow_stage
                or row.selected_element_uid != req.selected_element_uid
            )
            row.workflow_stage = req.workflow_stage
            row.selected_element_uid = req.selected_element_uid
            row.last_seen_at = now
            db.flush()
        if presence_changed:
            _emit_project_event(
                db,
                project_id=project_id,
                event_type="presence.updated",
                actor_id=user_id,
                studio_id=sid,
                payload={
                    "user_id": user_id,
                    "studio_id": sid,
                    "workflow_stage": req.workflow_stage,
                    "selected_element_uid": req.selected_element_uid,
                },
            )
        db.commit()
        return self._active_presence_items(db, project_id)

    def list_presence(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        *,
        studio_id: str | None = None,
    ) -> list[StudioPresenceItem]:
        require_project_access(db, project_id, user_id, min_role="viewer")
        sid = _validate_studio_id(studio_id) if studio_id is not None else None
        return self._active_presence_items(db, project_id, studio_id=sid)

    def acquire_lease(
        self,
        db: Session,
        project_id: int,
        req: ModelLeaseRequest,
        user_id: int,
    ) -> ModelLeaseResponse:
        sid = _validate_studio_id(req.studio_id)
        require_project_access(db, project_id, user_id, min_role="editor", studio_id=sid)
        now = _utcnow()
        _purge_expired_leases(db, project_id, now)
        expires = now + timedelta(seconds=max(5, min(int(req.ttl_seconds), 3600)))

        # Cross-check CadEntityLock
        cad_kind = "entity" if req.scope == "component" else req.scope
        if cad_kind in ("entity", "layer", "sheet"):
            cad_lock = (
                db.query(CadEntityLock)
                .filter(
                    CadEntityLock.project_id == project_id,
                    CadEntityLock.studio_id == sid,
                    CadEntityLock.target_kind == cad_kind,
                    CadEntityLock.target_id == req.target_id,
                )
                .first()
            )
            if cad_lock is not None and int(cad_lock.holder_user_id) != int(user_id):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "LEASE_CONFLICT",
                        "message": f"2D CAD {cad_kind} '{req.target_id}' is locked by user {cad_lock.holder_user_id}.",
                        "scope": req.scope,
                        "target_id": req.target_id,
                        "holder_user_id": cad_lock.holder_user_id,
                    },
                )

        existing = (
            db.query(ModelElementLease)
            .filter(
                ModelElementLease.project_id == project_id,
                ModelElementLease.studio_id == sid,
                ModelElementLease.scope == req.scope,
                ModelElementLease.target_id == req.target_id,
            )
            .first()
        )
        if existing is not None:
            if int(existing.holder_user_id) != int(user_id):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "LEASE_CONFLICT",
                        "message": f"{req.scope.title()} '{req.target_id}' is already leased by user {existing.holder_user_id}.",
                        "scope": req.scope,
                        "target_id": req.target_id,
                        "holder_user_id": existing.holder_user_id,
                        "expires_at": _ensure_utc(existing.expires_at).isoformat(),
                    },
                )
            existing.expires_at = expires
            lease_row = existing
        else:
            lease_row = ModelElementLease(
                project_id=project_id,
                studio_id=sid,
                scope=req.scope,
                target_id=req.target_id,
                holder_user_id=user_id,
                expires_at=expires,
            )
            try:
                with db.begin_nested():
                    db.add(lease_row)
                    db.flush()
            except IntegrityError:
                existing = (
                    db.query(ModelElementLease)
                    .filter(
                        ModelElementLease.project_id == project_id,
                        ModelElementLease.studio_id == sid,
                        ModelElementLease.scope == req.scope,
                        ModelElementLease.target_id == req.target_id,
                    )
                    .first()
                )
                if existing is None:
                    raise
                if int(existing.holder_user_id) != int(user_id):
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "LEASE_CONFLICT",
                            "message": f"{req.scope.title()} '{req.target_id}' is already leased by user {existing.holder_user_id}.",
                            "scope": req.scope,
                            "target_id": req.target_id,
                            "holder_user_id": existing.holder_user_id,
                            "expires_at": _ensure_utc(existing.expires_at).isoformat(),
                        },
                    )
                existing.expires_at = expires
                lease_row = existing
                db.flush()

        _emit_project_event(
            db,
            project_id=project_id,
            event_type="lease.updated",
            actor_id=user_id,
            studio_id=sid,
            payload={"action": "acquired", "scope": req.scope, "target_id": req.target_id, "holder_user_id": user_id},
        )
        db.commit()
        db.refresh(lease_row)
        return ModelLeaseResponse(
            lease_id=lease_row.id,
            project_id=project_id,
            studio_id=sid,
            scope=req.scope,
            target_id=req.target_id,
            holder_user_id=lease_row.holder_user_id,
            expires_at=_ensure_utc(lease_row.expires_at).isoformat(),
            acquired=True,
        )

    def release_lease(
        self,
        db: Session,
        project_id: int,
        req: ModelLeaseRequest,
        user_id: int,
        *,
        force: bool = False,
    ) -> ModelLeaseResponse:
        sid = _validate_studio_id(req.studio_id)
        _, role, _ = require_project_access(db, project_id, user_id, min_role="editor", studio_id=sid)
        if force and role != "owner":
            raise HTTPException(
                status_code=403,
                detail={"code": "FORCE_UNLOCK_OWNER_ONLY", "message": "Only project owner may force-release leases."},
            )
        _purge_expired_leases(db, project_id, _utcnow())
        existing = (
            db.query(ModelElementLease)
            .filter(
                ModelElementLease.project_id == project_id,
                ModelElementLease.studio_id == sid,
                ModelElementLease.scope == req.scope,
                ModelElementLease.target_id == req.target_id,
            )
            .first()
        )
        if existing is None:
            db.commit()
            return ModelLeaseResponse(
                project_id=project_id,
                studio_id=sid,
                scope=req.scope,
                target_id=req.target_id,
                holder_user_id=user_id,
                released=False,
                reason="not_leased",
            )
        if int(existing.holder_user_id) != int(user_id) and not force:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "LEASE_HELD_BY_OTHER",
                    "message": f"{req.scope.title()} '{req.target_id}' is held by user {existing.holder_user_id}.",
                    "holder_user_id": existing.holder_user_id,
                },
            )
        forced = bool(force and int(existing.holder_user_id) != int(user_id))
        db.delete(existing)
        _emit_project_event(
            db,
            project_id=project_id,
            event_type="lease.updated",
            actor_id=user_id,
            studio_id=sid,
            payload={"action": "released", "scope": req.scope, "target_id": req.target_id, "forced": forced},
        )
        db.commit()
        return ModelLeaseResponse(
            project_id=project_id,
            studio_id=sid,
            scope=req.scope,
            target_id=req.target_id,
            holder_user_id=user_id,
            released=True,
            forced=forced,
        )
