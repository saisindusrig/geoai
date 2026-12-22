"""Entity, layer, and sheet RBAC + advisory lease lock manager for 2D CAD collaboration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.project_access import (
    ALL_STUDIOS,
    ROLE_RANK,
    require_project_access,
    resolve_project_membership,
)
from app.db.models import CadEntityLock, ModelElementLease, Project
from app.services.cad_kernel.models import (
    CadCommandOp,
    CadDocumentV1,
    CadToolOpEnvelope,
)
from app.services.cad_kernel.transactions import envelope_to_command_ops
from app.services.cad_kernel.command_parser import parse_command_line

REVIEWER_WRITABLE_LAYERS_BY_STUDIO: dict[str, frozenset[str]] = {
    "architecture": frozenset({"A-REVCLOUD", "A-MARKUP"}),
    "structural": frozenset({"S-REVCLOUD", "S-MARKUP"}),
    "mepf": frozenset({
        "M-REVCLOUD",
        "M-MARKUP",
        "E-REVCLOUD",
        "E-MARKUP",
        "P-REVCLOUD",
        "P-MARKUP",
        "F-REVCLOUD",
        "F-MARKUP",
    }),
    "civil": frozenset({
        "C-REVCLOUD",
        "C-MARKUP",
        "G-REVCLOUD",
        "G-MARKUP",
    }),
}
REVIEWER_WRITABLE_LAYERS: frozenset[str] = REVIEWER_WRITABLE_LAYERS_BY_STUDIO["architecture"]
REVIEWER_ALLOWED_OPS: frozenset[str] = frozenset({
    "add_revision_cloud",
    "add_leader",
    "add_text",
    "add_line",
    "add_polyline",
    "add_circle",
    "add_arc",
    "add_ellipse",
    "add_bspline",
    "move_entities",
    "rotate_entities",
    "scale_entities",
    "mirror_entities",
    "copy_entities",
    "delete_entities",
    "parse_command_line",
})
VALID_LOCK_KINDS: frozenset[str] = frozenset({"entity", "layer", "sheet"})
DEFAULT_LOCK_TTL_S = 120
MAX_LOCK_TTL_S = 3600


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_studio_id(studio_id: str | None) -> str:
    resolved = (studio_id or "architecture").strip().lower()
    if resolved not in ALL_STUDIOS:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_STUDIO_ID",
                "message": f"Invalid studio_id '{studio_id}'; expected one of {sorted(ALL_STUDIOS)}.",
                "studio_id": studio_id,
            },
        )
    return resolved


def reviewer_writable_layers_for(studio_id: str | None) -> frozenset[str]:
    resolved = _validate_studio_id(studio_id)
    return REVIEWER_WRITABLE_LAYERS_BY_STUDIO.get(resolved, REVIEWER_WRITABLE_LAYERS)


def require_cad_access(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    min_role: str = "viewer",
    studio_id: str | None = "architecture",
) -> tuple[Project, str, list[str]]:
    """Verify project membership, minimum role, and studio access."""
    resolved_studio = _validate_studio_id(studio_id) if studio_id is not None else None
    project, role, allowed_studios = resolve_project_membership(db, project_id, user_id)
    if ROLE_RANK.get(role, -1) < ROLE_RANK.get(min_role, 99):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": f"Role '{role}' cannot perform this action; requires '{min_role}' or higher.",
                "required_role": min_role,
                "actual_role": role,
            },
        )
    if resolved_studio is not None and role != "owner":
        # Reviewers with empty allowed_studios may still annotate on review layers;
        # if explicit studios are assigned, the target studio must be included.
        if role == "reviewer":
            if allowed_studios and resolved_studio not in allowed_studios:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "STUDIO_ACCESS_DENIED",
                        "message": f"User does not have access to the '{resolved_studio}' studio on this project.",
                        "studio_id": resolved_studio,
                        "allowed_studios": allowed_studios,
                    },
                )
        elif resolved_studio not in allowed_studios:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "STUDIO_ACCESS_DENIED",
                    "message": f"User does not have access to the '{resolved_studio}' studio on this project.",
                    "studio_id": resolved_studio,
                    "allowed_studios": allowed_studios,
                },
            )
    return project, role, allowed_studios


def _index_document_targets(
    doc: CadDocumentV1,
) -> tuple[dict[str, tuple[str, str]], dict[str, bool], dict[str, bool]]:
    """Map entity_id -> (layer_id, sheet_id), layer_id -> locked, sheet_id -> frozen."""
    entity_info: dict[str, tuple[str, str]] = {}
    default_sheet = doc.active_sheet_id or "sheet-plan-0"
    for ent in doc.entities:
        entity_info[ent.entity_id] = (ent.layer, ent.sheet_id or default_sheet)
    for w in doc.walls:
        entity_info[w.entity_id] = (w.layer, w.sheet_id or default_sheet)
    for o in doc.openings:
        entity_info[o.entity_id] = (o.layer, o.sheet_id or default_sheet)
    for r in doc.rooms:
        entity_info[r.entity_id] = (r.layer, r.sheet_id or default_sheet)

    locked_layers = {ly.id: bool(ly.locked) for ly in doc.layers}
    frozen_sheets = {sh.sheet_id: bool(sh.frozen) for sh in doc.sheets}
    return entity_info, locked_layers, frozen_sheets


def expand_ops_for_rbac(
    doc: CadDocumentV1,
    raw_ops: Sequence[CadCommandOp | CadToolOpEnvelope | dict[str, Any]],
) -> list[CadCommandOp]:
    """Expand envelopes and CLI command lines into concrete CadCommandOp items for RBAC inspection."""
    from pydantic import TypeAdapter

    op_adapter = TypeAdapter(CadCommandOp)
    parsed: list[CadCommandOp] = []
    for raw in raw_ops:
        if isinstance(raw, CadToolOpEnvelope):
            parsed.extend(envelope_to_command_ops(raw))
        elif isinstance(raw, dict):
            if "op" not in raw:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "INVALID_COMMAND", "message": "Command dict missing 'op' discriminator."},
                )
            try:
                parsed.append(op_adapter.validate_python(raw))
            except Exception:
                try:
                    parsed.extend(envelope_to_command_ops(raw))
                except Exception as exc:
                    raise HTTPException(
                        status_code=422,
                        detail={"code": "INVALID_COMMAND", "message": str(exc)},
                    ) from exc
        else:
            parsed.append(raw)

    flat: list[CadCommandOp] = []
    last_pt = (0.0, 0.0)
    for item in parsed:
        if item.op == "parse_command_line":
            try:
                res = parse_command_line(
                    item.command_line,
                    last_point=last_pt,
                    active_sheet_id=doc.active_sheet_id,
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "COMMAND_PARSE_ERROR", "message": str(exc)},
                ) from exc
            last_pt = res["last_point"]
            flat.extend(res["ops"])
        else:
            flat.append(item)
    return flat


def _extract_touched_targets(
    doc: CadDocumentV1,
    ops: Sequence[CadCommandOp],
) -> tuple[set[str], set[str], set[str]]:
    """Collect touched (entity_ids, layer_ids, sheet_ids) for RBAC and lease-lock enforcement."""
    entity_info, _, _ = _index_document_targets(doc)
    touched_entities: set[str] = set()
    touched_layers: set[str] = set()
    touched_sheets: set[str] = set()
    default_sheet = doc.active_sheet_id or "sheet-plan-0"

    for op in ops:
        op_name = op.op
        if hasattr(op, "layer") and getattr(op, "layer", None):
            touched_layers.add(str(getattr(op, "layer")))
        if hasattr(op, "sheet_id"):
            touched_sheets.add(str(getattr(op, "sheet_id") or default_sheet))

        if op_name == "set_layer":
            touched_layers.add(op.layer_id)
        elif op_name == "add_opening":
            touched_entities.add(op.host_wall_id)
            if op.host_wall_id in entity_info:
                ly, sh = entity_info[op.host_wall_id]
                touched_layers.add(ly)
                touched_sheets.add(sh)
        elif op_name in ("fillet_entities", "chamfer_entities"):
            for eid in (op.entity_id_a, op.entity_id_b):
                touched_entities.add(eid)
                if eid in entity_info:
                    ly, sh = entity_info[eid]
                    touched_layers.add(ly)
                    touched_sheets.add(sh)
        elif op_name == "trim_entity":
            for eid in [op.target_id, *op.cutting_ids]:
                touched_entities.add(eid)
                if eid in entity_info:
                    ly, sh = entity_info[eid]
                    touched_layers.add(ly)
                    touched_sheets.add(sh)
        elif op_name == "extend_entity":
            for eid in [op.target_id, *op.boundary_ids]:
                touched_entities.add(eid)
                if eid in entity_info:
                    ly, sh = entity_info[eid]
                    touched_layers.add(ly)
                    touched_sheets.add(sh)
        elif op_name == "offset_entity":
            touched_entities.add(op.entity_id)
            if op.entity_id in entity_info:
                ly, sh = entity_info[op.entity_id]
                touched_layers.add(ly)
                touched_sheets.add(sh)
        elif op_name == "add_constraint":
            for eid in op.constraint.entity_ids:
                touched_entities.add(eid)
                if eid in entity_info:
                    ly, sh = entity_info[eid]
                    touched_layers.add(ly)
                    touched_sheets.add(sh)
        elif hasattr(op, "entity_ids"):
            for eid in getattr(op, "entity_ids") or []:
                touched_entities.add(eid)
                if eid in entity_info:
                    ly, sh = entity_info[eid]
                    touched_layers.add(ly)
                    touched_sheets.add(sh)

    return touched_entities, touched_layers, touched_sheets


def collect_element_uids(doc: CadDocumentV1, entity_ids: Iterable[str]) -> set[str]:
    """Return all element_uid values associated with the given 2D entity_ids."""
    wanted = set(entity_ids)
    if not wanted:
        return set()
    uids: set[str] = set()
    for collection in (doc.entities, doc.walls, doc.openings, doc.rooms):
        for item in collection:
            if item.entity_id in wanted:
                uid = getattr(item, "element_uid", None)
                if uid:
                    uids.add(str(uid))
    return uids


def check_command_rbac(
    doc: CadDocumentV1,
    *,
    role: str,
    ops: Sequence[CadCommandOp],
    studio_id: str | None = None,
) -> tuple[set[str], set[str], set[str]]:
    """Enforce entity, layer, and sheet RBAC for viewer/reviewer/editor/owner."""
    if role == "viewer":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": "Viewers have read/export-only access and cannot mutate 2D CAD documents.",
            },
        )

    resolved_studio = _validate_studio_id(studio_id or getattr(doc, "studio_id", "architecture"))
    review_layers = reviewer_writable_layers_for(resolved_studio)
    review_layers_label = "/".join(sorted(review_layers))

    entity_info, locked_layers, frozen_sheets = _index_document_targets(doc)
    touched_entities, touched_layers, touched_sheets = _extract_touched_targets(doc, ops)

    if role == "reviewer":
        for op in ops:
            if op.op not in REVIEWER_ALLOWED_OPS:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "RBAC_REVIEWER_OP_DENIED",
                        "message": f"Reviewers may only create or edit markups/revision clouds on {review_layers_label} (denied op '{op.op}').",
                    },
                )
            if hasattr(op, "layer"):
                ly = str(getattr(op, "layer") or "0")
                if ly not in review_layers:
                    raise HTTPException(
                        status_code=403,
                        detail={
                            "code": "RBAC_REVIEWER_LAYER_DENIED",
                            "message": f"Reviewers can only write to {review_layers_label} layers in studio '{resolved_studio}' (got '{ly}').",
                            "layer": ly,
                            "studio_id": resolved_studio,
                        },
                    )
        for eid in touched_entities:
            info = entity_info.get(eid)
            if info is None:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "RBAC_REVIEWER_ENTITY_DENIED",
                        "message": f"Reviewers cannot modify unknown or non-review entity '{eid}'.",
                    },
                )
            if info[0] not in review_layers:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "RBAC_REVIEWER_LAYER_DENIED",
                        "message": f"Reviewers cannot modify entity '{eid}' on layer '{info[0]}'; only {review_layers_label} permitted.",
                        "entity_id": eid,
                        "layer": info[0],
                        "studio_id": resolved_studio,
                    },
                )

    if role != "owner":
        for op in ops:
            if op.op == "set_layer" and (op.locked is not None or op.frozen is not None):
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "OWNER_REQUIRED_FOR_LAYER_LOCK",
                        "message": "Only project owners may lock, unlock, freeze, or unfreeze CAD layers.",
                    },
                )
        for ly in touched_layers:
            if locked_layers.get(ly, False):
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "LAYER_LOCKED",
                        "message": f"Layer '{ly}' is locked; only the project owner can edit or unlock it.",
                        "layer": ly,
                    },
                )
        for sh in touched_sheets:
            if frozen_sheets.get(sh, False):
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "SHEET_FROZEN",
                        "message": f"Sheet '{sh}' is frozen; only the project owner can edit or unfreeze it.",
                        "sheet_id": sh,
                    },
                )

    return touched_entities, touched_layers, touched_sheets


def _purge_expired_locks(
    db: Session,
    project_id: int,
    now: datetime,
    studio_id: str | None = None,
) -> None:
    q = db.query(CadEntityLock).filter(CadEntityLock.project_id == project_id)
    if studio_id is not None:
        q = q.filter(CadEntityLock.studio_id == studio_id)
    for row in q.all():
        if _ensure_utc(row.expires_at) <= now:
            db.delete(row)

    lq = db.query(ModelElementLease).filter(ModelElementLease.project_id == project_id)
    if studio_id is not None:
        lq = lq.filter(ModelElementLease.studio_id == studio_id)
    for lease in lq.all():
        if _ensure_utc(lease.expires_at) <= now:
            db.delete(lease)

    db.flush()


def assert_no_foreign_locks(
    db: Session,
    project_id: int,
    studio_id: str = "architecture",
    target_ids: Iterable[str] | None = None,
    user_id: int | None = None,
    *,
    entity_ids: Iterable[str] = (),
    layer_ids: Iterable[str] = (),
    sheet_ids: Iterable[str] = (),
    element_uids: Iterable[str] = (),
) -> None:
    """Reject mutations if any target holds an active CadEntityLock or ModelElementLease by another user."""
    if user_id is None:
        raise ValueError("user_id is required for assert_no_foreign_locks")
    resolved_studio = _validate_studio_id(studio_id)
    now = _utcnow()
    _purge_expired_locks(db, project_id, now, resolved_studio)

    generic_set = {str(t) for t in (target_ids or ()) if t}
    ent_set = {str(e) for e in entity_ids if e}
    lay_set = {str(l) for l in layer_ids if l}
    sh_set = {str(s) for s in sheet_ids if s}
    uid_set = {str(u) for u in element_uids if u}

    active_locks = (
        db.query(CadEntityLock)
        .filter(
            CadEntityLock.project_id == project_id,
            CadEntityLock.studio_id == resolved_studio,
        )
        .all()
    )
    for lock in active_locks:
        if int(lock.holder_user_id) == int(user_id):
            continue
        if (
            (lock.target_kind == "entity" and lock.target_id in (ent_set | uid_set | generic_set))
            or (lock.target_kind == "layer" and lock.target_id in (lay_set | generic_set))
            or (lock.target_kind == "sheet" and lock.target_id in (sh_set | generic_set))
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ENTITY_LOCKED",
                    "message": f"{lock.target_kind.title()} '{lock.target_id}' is currently locked in studio '{resolved_studio}' by user {lock.holder_user_id}.",
                    "studio_id": resolved_studio,
                    "target_kind": lock.target_kind,
                    "target_id": lock.target_id,
                    "holder_user_id": lock.holder_user_id,
                    "expires_at": _ensure_utc(lock.expires_at).isoformat(),
                },
            )

    active_leases = (
        db.query(ModelElementLease)
        .filter(
            ModelElementLease.project_id == project_id,
            ModelElementLease.studio_id == resolved_studio,
        )
        .all()
    )
    for lease in active_leases:
        if int(lease.holder_user_id) == int(user_id):
            continue
        scope = (lease.scope or "").lower()
        tid = lease.target_id
        matched = (
            (scope in ("entity", "component") and tid in (ent_set | uid_set | generic_set))
            or (scope == "layer" and tid in (lay_set | generic_set))
            or (scope == "sheet" and tid in (sh_set | generic_set))
            or (scope == "zone" and tid in generic_set)
        )
        if matched:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "MODEL_ELEMENT_LEASED",
                    "message": f"3D/cross-modal {scope} lease on '{tid}' in studio '{resolved_studio}' is held by user {lease.holder_user_id}.",
                    "studio_id": resolved_studio,
                    "target_kind": scope,
                    "target_id": tid,
                    "holder_user_id": lease.holder_user_id,
                    "expires_at": _ensure_utc(lease.expires_at).isoformat(),
                },
            )


def acquire_lock(
    db: Session,
    *,
    project_id: int,
    user_id: int,
    target_kind: str,
    target_id: str,
    ttl_seconds: int = DEFAULT_LOCK_TTL_S,
    studio_id: str = "architecture",
) -> dict[str, Any]:
    """Acquire or renew an advisory lease lock in cad_entity_locks."""
    resolved_studio = _validate_studio_id(studio_id)
    kind = (target_kind or "").strip().lower()
    tid = (target_id or "").strip()
    if kind not in VALID_LOCK_KINDS or not tid:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_LOCK_TARGET",
                "message": "target_kind must be 'entity', 'layer', or 'sheet' with a non-empty target_id.",
            },
        )

    _, role, _ = require_cad_access(db, project_id, user_id, min_role="reviewer", studio_id=resolved_studio)
    if role == "reviewer":
        review_layers = reviewer_writable_layers_for(resolved_studio)
        if not (kind == "layer" and tid in review_layers):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "INSUFFICIENT_PROJECT_ROLE",
                    "message": f"Reviewers may only acquire locks on {' or '.join(sorted(review_layers))} layers.",
                },
            )

    ttl = max(5, min(int(ttl_seconds), MAX_LOCK_TTL_S))
    now = _utcnow()
    expires = now + timedelta(seconds=ttl)

    _purge_expired_locks(db, project_id, now, resolved_studio)

    # Prevent acquiring a 2D lock if a foreign 3D/cross-modal lease holds the same target.
    foreign_lease = (
        db.query(ModelElementLease)
        .filter(
            ModelElementLease.project_id == project_id,
            ModelElementLease.studio_id == resolved_studio,
            ModelElementLease.target_id == tid,
        )
        .first()
    )
    if foreign_lease is not None and int(foreign_lease.holder_user_id) != int(user_id):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LOCK_CONFLICT",
                "message": f"Target '{tid}' in studio '{resolved_studio}' holds an active 3D/cross-modal lease by user {foreign_lease.holder_user_id}.",
                "studio_id": resolved_studio,
                "target_kind": foreign_lease.scope,
                "target_id": tid,
                "holder_user_id": foreign_lease.holder_user_id,
                "expires_at": _ensure_utc(foreign_lease.expires_at).isoformat(),
            },
        )

    existing = (
        db.query(CadEntityLock)
        .filter(
            CadEntityLock.project_id == project_id,
            CadEntityLock.studio_id == resolved_studio,
            CadEntityLock.target_kind == kind,
            CadEntityLock.target_id == tid,
        )
        .first()
    )
    if existing is not None:
        if int(existing.holder_user_id) != int(user_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "LOCK_CONFLICT",
                    "message": f"{kind.title()} '{tid}' is already locked by user {existing.holder_user_id}.",
                    "studio_id": resolved_studio,
                    "target_kind": kind,
                    "target_id": tid,
                    "holder_user_id": existing.holder_user_id,
                    "expires_at": _ensure_utc(existing.expires_at).isoformat(),
                },
            )
        existing.expires_at = expires
        existing.studio_id = resolved_studio
        db.commit()
        db.refresh(existing)
        lock_row = existing
    else:
        lock_row = CadEntityLock(
            project_id=project_id,
            target_kind=kind,
            target_id=tid,
            holder_user_id=user_id,
            studio_id=resolved_studio,
            expires_at=expires,
        )
        db.add(lock_row)
        try:
            db.commit()
            db.refresh(lock_row)
        except IntegrityError:
            db.rollback()
            other = (
                db.query(CadEntityLock)
                .filter(
                    CadEntityLock.project_id == project_id,
                    CadEntityLock.studio_id == resolved_studio,
                    CadEntityLock.target_kind == kind,
                    CadEntityLock.target_id == tid,
                )
                .first()
            )
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "LOCK_CONFLICT",
                    "message": f"{kind.title()} '{tid}' is locked by another session.",
                    "studio_id": resolved_studio,
                    "target_kind": kind,
                    "target_id": tid,
                    "holder_user_id": other.holder_user_id if other else None,
                },
            )

    return {
        "project_id": project_id,
        "target_kind": lock_row.target_kind,
        "target_id": lock_row.target_id,
        "holder_user_id": lock_row.holder_user_id,
        "studio_id": lock_row.studio_id,
        "expires_at": _ensure_utc(lock_row.expires_at).isoformat(),
        "acquired": True,
    }


def release_lock(
    db: Session,
    *,
    project_id: int,
    user_id: int,
    target_kind: str,
    target_id: str,
    force: bool = False,
    studio_id: str = "architecture",
) -> dict[str, Any]:
    """Release an advisory lease lock; non-owners cannot force-release another user's lock."""
    resolved_studio = _validate_studio_id(studio_id)
    kind = (target_kind or "").strip().lower()
    tid = (target_id or "").strip()
    if kind not in VALID_LOCK_KINDS or not tid:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_LOCK_TARGET",
                "message": "target_kind must be 'entity', 'layer', or 'sheet' with a non-empty target_id.",
            },
        )

    _, role, _ = require_cad_access(db, project_id, user_id, min_role="reviewer", studio_id=resolved_studio)
    if force and role != "owner":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "FORCE_UNLOCK_OWNER_ONLY",
                "message": "Only the project owner may force-release another user's lock.",
            },
        )

    now = _utcnow()
    _purge_expired_locks(db, project_id, now, resolved_studio)
    existing = (
        db.query(CadEntityLock)
        .filter(
            CadEntityLock.project_id == project_id,
            CadEntityLock.studio_id == resolved_studio,
            CadEntityLock.target_kind == kind,
            CadEntityLock.target_id == tid,
        )
        .first()
    )
    if existing is None:
        db.commit()
        return {
            "project_id": project_id,
            "studio_id": resolved_studio,
            "target_kind": kind,
            "target_id": tid,
            "released": False,
            "reason": "not_locked",
        }

    if int(existing.holder_user_id) != int(user_id) and not force:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LOCK_HELD_BY_OTHER",
                "message": f"{kind.title()} '{tid}' is held by user {existing.holder_user_id}; owner force-release required.",
                "studio_id": resolved_studio,
                "target_kind": kind,
                "target_id": tid,
                "holder_user_id": existing.holder_user_id,
            },
        )

    db.delete(existing)
    db.commit()
    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "target_kind": kind,
        "target_id": tid,
        "released": True,
        "forced": bool(force and int(existing.holder_user_id) != int(user_id)),
    }


def list_active_locks(
    db: Session,
    project_id: int,
    studio_id: str | None = None,
) -> list[dict[str, Any]]:
    now = _utcnow()
    q = db.query(CadEntityLock).filter(CadEntityLock.project_id == project_id)
    resolved_studio: str | None = None
    if studio_id is not None:
        resolved_studio = _validate_studio_id(studio_id)
        q = q.filter(CadEntityLock.studio_id == resolved_studio)
    rows = q.all()
    active: list[dict[str, Any]] = []
    for row in rows:
        exp = _ensure_utc(row.expires_at)
        if exp <= now:
            db.delete(row)
        else:
            active.append({
                "target_kind": row.target_kind,
                "target_id": row.target_id,
                "holder_user_id": row.holder_user_id,
                "studio_id": row.studio_id,
                "expires_at": exp.isoformat(),
            })
    db.flush()
    return active
