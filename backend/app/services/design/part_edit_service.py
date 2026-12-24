"""Part-level 3-scope editing service with AssistantDraftService isolation, inverse JSON patches, and override locks."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from sqlalchemy.orm import Session

from app.core.engineering_constants import ISO_METRIC_BOLTS
from app.core.project_access import require_project_access, require_project_capability
from app.db.models import AssistantDraftSession, ModelRevision, ProjectHead
from app.domain.assistant_drafts import DraftConflictContract, EditScopeMode
from app.services.assistant.draft_service import AssistantDraftService
from app.services.design.editable_model import (
    expand_occurrence_patterns,
    parse_occurrence_id,
    rehydrate_zone_blobs,
)

MAX_UNDO_STEPS = 60
MAX_UNDO_BYTES = 50 * 1024 * 1024  # 50 MB hard cap across 60 steps


class _PartEditModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        alias_generator=to_camel,
        populate_by_name=True,
    )


class PartEditPreviewRequest(_PartEditModel):
    edit_scope: EditScopeMode
    target_ids: list[str] = Field(min_length=1, max_length=500)
    locked_exception_ids: list[str] = Field(default_factory=list, max_length=500)
    revision_id: int | None = None
    draft_id: str | None = None
    patch: dict[str, Any] | None = None


class PartEditStageRequest(_PartEditModel):
    edit_scope: EditScopeMode
    target_ids: list[str] = Field(min_length=1, max_length=500)
    locked_exception_ids: list[str] = Field(default_factory=list, max_length=500)
    patch: dict[str, Any] = Field(default_factory=dict)
    base_revision_id: int | None = None
    draft_id: str | None = None
    expected_host_snapshot_hash: str | None = None
    studio_id: str | None = None
    target_scope: Literal["project_head", "working_branch"] | None = None
    summary: str | None = Field(default=None, max_length=1000)


class PartEditUndoRequest(_PartEditModel):
    draft_id: str = Field(min_length=1, max_length=128)


class OverrideLockRequest(_PartEditModel):
    locked: bool
    draft_id: str | None = None
    base_revision_id: int | None = None


def _bolt_clearance_hole_mm(nominal_dia_mm: float) -> float:
    key = f"M{int(round(nominal_dia_mm))}"
    if key in ISO_METRIC_BOLTS:
        return float(ISO_METRIC_BOLTS[key].clearance_hole_mm)
    if nominal_dia_mm <= 14.0:
        return nominal_dia_mm + 1.0
    if nominal_dia_mm <= 24.0:
        return nominal_dia_mm + 2.0
    return nominal_dia_mm + 3.0


def _extract_bolt_dia_mm(variant_id: str | None, fallback_dia: float | None = None) -> float | None:
    if variant_id:
        m = re.search(r"M(\d+(?:\.\d+)?)", str(variant_id), re.IGNORECASE)
        if m:
            return float(m.group(1))
    return fallback_dia


def _canonical_json_hash(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _resolve_target_revision(
    db: Session,
    project_id: int,
    revision_id: int | None = None,
) -> ModelRevision | None:
    if revision_id is not None:
        rev = (
            db.query(ModelRevision)
            .filter(ModelRevision.id == revision_id, ModelRevision.project_id == project_id)
            .first()
        )
        if rev is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "REVISION_NOT_FOUND", "message": f"Revision {revision_id} not found."},
            )
        return rev
    head = db.get(ProjectHead, project_id, populate_existing=True)
    if head is not None and head.head_revision_id is not None:
        rev = db.get(ModelRevision, head.head_revision_id)
        if rev is not None and rev.project_id == project_id:
            return rev
    return (
        db.query(ModelRevision)
        .filter(ModelRevision.project_id == project_id)
        .order_by(ModelRevision.revision_number.desc(), ModelRevision.id.desc())
        .first()
    )


def _load_working_document(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    revision_id: int | None = None,
    draft_id: str | None = None,
) -> tuple[dict[str, Any], int | None, dict[str, Any]]:
    """Load current working document (from open draft if provided, else rehydrated ModelRevision)."""
    draft_payload: dict[str, Any] = {}
    if draft_id:
        draft = db.get(AssistantDraftSession, draft_id, populate_existing=True)
        if draft is None or draft.project_id != project_id:
            raise HTTPException(status_code=404, detail={"code": "DRAFT_NOT_FOUND", "message": "Draft not found."})
        svc = AssistantDraftService()
        _, _, draft_payload = svc._latest_version_and_pkg(db, draft.id)
        cand = draft_payload.get("candidate_doc")
        if isinstance(cand, dict):
            base_rev_id = (draft.source_snapshot_json or {}).get("federated_revision_id") or revision_id
            doc = deepcopy(cand)
            if base_rev_id is not None and doc.get("zone_blobs"):
                doc = rehydrate_zone_blobs(db, project_id, int(base_rev_id), doc)
            return doc, base_rev_id, draft_payload

    rev = _resolve_target_revision(db, project_id, revision_id=revision_id)
    if rev is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "MODEL_REVISION_NOT_FOUND", "message": "No model revision exists for project."},
        )
    doc = rehydrate_zone_blobs(db, project_id, rev.id, rev.document_json)
    return doc, rev.id, draft_payload


def _index_occurrences(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    expanded = expand_occurrence_patterns(doc)
    by_id: dict[str, dict[str, Any]] = {}
    for comp in expanded:
        cid = str(comp.get("occurrence_id") or comp.get("id") or "")
        if cid:
            by_id[cid] = comp
    return expanded, by_id


def _occurrence_group_keys(comp: dict[str, Any]) -> tuple[str | None, str | None, str | None, str]:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    uid = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
    uconn = univ.get("connections") if isinstance(univ.get("connections"), dict) else {}

    assembly_id = comp.get("assembly_id") or meta.get("assembly_id")
    host_id = comp.get("host_component_id") or meta.get("host_component_id") or uconn.get("host_component_id")
    type_id = comp.get("type_id") or meta.get("type_id") or uid.get("type_id")
    if not type_id:
        cat = comp.get("catalog_id") or meta.get("catalog_id") or uid.get("catalog_id") or ""
        var = meta.get("variant_id") or uid.get("variant") or ""
        if cat or var:
            type_id = f"{cat}:{var}".strip(":")
        else:
            type_id = str(comp.get("category") or comp.get("id") or "")
    zone_id = str(comp.get("zone_id") or meta.get("zone_id") or uid.get("zone_id") or "default")
    return (
        str(assembly_id) if assembly_id else None,
        str(host_id) if host_id else None,
        str(type_id) if type_id else None,
        zone_id,
    )


def _host_plate_signature(doc: dict[str, Any], host_ids: set[str]) -> tuple[str, dict[str, Any]]:
    """Compute a deterministic snapshot hash over host plates' hole/connection specs."""
    sig_map: dict[str, Any] = {}
    for comp in doc.get("components") or []:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or "")
        cat = str(comp.get("category") or "").lower()
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        is_plate = (
            cid in host_ids
            or "plate" in cat
            or "gusset" in cat
            or bool(meta.get("bolt_holes") or meta.get("holes") or meta.get("hole_dia_mm"))
        )
        if not is_plate:
            continue
        ug = (comp.get("universal") or {}).get("geometry") if isinstance(comp.get("universal"), dict) else {}
        sig_map[cid] = {
            "hole_dia_mm": (ug or {}).get("hole_dia_mm") or meta.get("hole_dia_mm"),
            "hole_rows": (ug or {}).get("hole_rows") or meta.get("hole_rows"),
            "hole_cols": (ug or {}).get("hole_cols") or meta.get("hole_cols"),
            "bolt_holes": meta.get("bolt_holes"),
            "holes": meta.get("holes"),
            "connection_clearance": meta.get("connection_clearance"),
            "geometry": comp.get("geometry"),
            "transform": comp.get("transform"),
        }
    return _canonical_json_hash(sig_map), sig_map


def _resolve_scope(
    doc: dict[str, Any],
    *,
    edit_scope: EditScopeMode,
    target_ids: list[str],
    locked_exception_ids: list[str],
) -> dict[str, Any]:
    expanded, by_id = _index_occurrences(doc)
    missing = [tid for tid in target_ids if tid not in by_id]
    if missing:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "OCCURRENCE_NOT_FOUND",
                "message": f"Unknown target occurrence(s): {', '.join(missing[:5])}",
                "missing_ids": missing,
            },
        )

    explicit_target_set = set(target_ids)
    explicit_locked_set = set(locked_exception_ids)
    overrides = doc.get("overrides") if isinstance(doc.get("overrides"), dict) else {}

    target_assemblies: set[str] = set()
    target_hosts: set[str] = set()
    target_types: set[str] = set()
    for tid in target_ids:
        asm_id, host_id, type_id, _ = _occurrence_group_keys(by_id[tid])
        if asm_id:
            target_assemblies.add(asm_id)
        if host_id:
            target_hosts.add(host_id)
        if type_id:
            target_types.add(type_id)

    matched: list[dict[str, Any]] = []
    for comp in expanded:
        cid = str(comp.get("occurrence_id") or comp.get("id") or "")
        asm_id, host_id, type_id, _ = _occurrence_group_keys(comp)
        if edit_scope == "single_occurrence":
            if cid in explicit_target_set:
                matched.append(comp)
        elif edit_scope == "whole_assembly":
            if (
                cid in explicit_target_set
                or (asm_id is not None and asm_id in target_assemblies)
                or (not target_assemblies and host_id is not None and host_id in target_hosts)
            ):
                matched.append(comp)
        elif edit_scope == "matching_copies":
            if cid in explicit_target_set or (type_id is not None and type_id in target_types):
                matched.append(comp)

    affected_ids: list[str] = []
    locked_ids: list[str] = []
    affected_zones: set[str] = set()
    referenced_hosts: set[str] = set(target_hosts)
    for comp in matched:
        cid = str(comp.get("occurrence_id") or comp.get("id") or "")
        _, host_id, _, zone_id = _occurrence_group_keys(comp)
        if host_id:
            referenced_hosts.add(host_id)
        ov = overrides.get(cid) if isinstance(overrides.get(cid), dict) else {}
        is_locked = bool(comp.get("locked", False) or ov.get("locked", False) or cid in explicit_locked_set)
        if is_locked:
            locked_ids.append(cid)
        else:
            affected_ids.append(cid)
            affected_zones.add(zone_id)

    host_hash, _ = _host_plate_signature(doc, referenced_hosts)
    return {
        "expanded": expanded,
        "by_id": by_id,
        "matched": matched,
        "affected_occurrence_ids": affected_ids,
        "locked_occurrence_ids": locked_ids,
        "affected_zone_ids": sorted(affected_zones),
        "referenced_hosts": referenced_hosts,
        "host_snapshot_hash": host_hash,
    }


def _apply_override_mutation(
    doc: dict[str, Any],
    *,
    occ_id: str,
    comp: dict[str, Any],
    patch: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply a sparse override or primary-component mutation, returning (forward_op, inverse_op)."""
    parsed = parse_occurrence_id(occ_id)
    if parsed is not None:
        overrides = doc.setdefault("overrides", {})
        had_prev = occ_id in overrides
        prev_ov = deepcopy(overrides.get(occ_id)) if had_prev else None
        new_ov = deepcopy(overrides.get(occ_id)) if had_prev and isinstance(overrides.get(occ_id), dict) else {}

        if "variant_id" in patch and patch["variant_id"] is not None:
            new_ov["variant_id"] = str(patch["variant_id"])
        if "custom_note" in patch:
            new_ov["custom_note"] = patch["custom_note"]
        if "visible" in patch and patch["visible"] is not None:
            new_ov["visible"] = bool(patch["visible"])
        if "locked" in patch and patch["locked"] is not None:
            new_ov["locked"] = bool(patch["locked"])
        if isinstance(patch.get("material"), dict):
            new_ov["material"] = {**(new_ov.get("material") or {}), **deepcopy(patch["material"])}
        if isinstance(patch.get("geometry"), dict):
            new_ov["geometry"] = {**(new_ov.get("geometry") or {}), **deepcopy(patch["geometry"])}
        if isinstance(patch.get("metadata"), dict):
            new_ov["metadata"] = {**(new_ov.get("metadata") or {}), **deepcopy(patch["metadata"])}

        base_tf = deepcopy(comp.get("transform") or {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
        cur_tf = deepcopy(new_ov.get("transform") or base_tf)
        if isinstance(patch.get("transform"), dict):
            ptf = patch["transform"]
            for k in ("position", "rotation_deg", "scale"):
                if ptf.get(k) is not None:
                    cur_tf[k] = [float(v) for v in ptf[k]]
            new_ov["transform"] = cur_tf
        if isinstance(patch.get("transform_delta"), dict):
            dtf = patch["transform_delta"]
            if isinstance(dtf.get("position"), (list, tuple)) and len(dtf["position"]) == 3:
                cur_pos = list(cur_tf.get("position") or [0.0, 0.0, 0.0])
                cur_tf["position"] = [float(cur_pos[i]) + float(dtf["position"][i]) for i in range(3)]
            if isinstance(dtf.get("rotation_deg"), (list, tuple)) and len(dtf["rotation_deg"]) == 3:
                cur_rot = list(cur_tf.get("rotation_deg") or [0.0, 0.0, 0.0])
                cur_tf["rotation_deg"] = [float(cur_rot[i]) + float(dtf["rotation_deg"][i]) for i in range(3)]
            new_ov["transform"] = cur_tf

        overrides[occ_id] = new_ov
        fwd = {"op": "replace" if had_prev else "add", "path": f"/overrides/{occ_id}", "value": deepcopy(new_ov)}
        inv = (
            {"op": "replace", "path": f"/overrides/{occ_id}", "value": prev_ov}
            if had_prev
            else {"op": "remove", "path": f"/overrides/{occ_id}"}
        )
        return fwd, inv

    # Primary component fallback
    target_comp = next((c for c in doc.get("components") or [] if str(c.get("id")) == occ_id), None)
    if target_comp is None:
        raise HTTPException(status_code=404, detail={"code": "COMPONENT_NOT_FOUND", "message": f"Component {occ_id} not found."})

    prev_snap: dict[str, Any] = {}
    next_snap: dict[str, Any] = {}
    for key in ("material", "geometry", "transform", "visible", "locked", "name"):
        if key in patch and patch[key] is not None:
            prev_snap[key] = deepcopy(target_comp.get(key))
            if isinstance(patch[key], dict) and isinstance(target_comp.get(key), dict):
                target_comp[key] = {**target_comp[key], **deepcopy(patch[key])}
            else:
                target_comp[key] = deepcopy(patch[key])
            next_snap[key] = deepcopy(target_comp[key])
    if isinstance(patch.get("transform_delta"), dict):
        if "transform" not in prev_snap:
            prev_snap["transform"] = deepcopy(target_comp.get("transform"))
        tf = dict(target_comp.get("transform") or {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
        dtf = patch["transform_delta"]
        if isinstance(dtf.get("position"), (list, tuple)) and len(dtf["position"]) == 3:
            pos = list(tf.get("position") or [0.0, 0.0, 0.0])
            tf["position"] = [float(pos[i]) + float(dtf["position"][i]) for i in range(3)]
        if isinstance(dtf.get("rotation_deg"), (list, tuple)) and len(dtf["rotation_deg"]) == 3:
            rot = list(tf.get("rotation_deg") or [0.0, 0.0, 0.0])
            tf["rotation_deg"] = [float(rot[i]) + float(dtf["rotation_deg"][i]) for i in range(3)]
        target_comp["transform"] = tf
        next_snap["transform"] = deepcopy(tf)

    fwd = {"op": "replace", "path": f"/components/{occ_id}", "value": next_snap}
    inv = {"op": "replace", "path": f"/components/{occ_id}", "value": prev_snap}
    return fwd, inv


def _apply_json_patch_ops(doc: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    out = deepcopy(doc)
    overrides = out.setdefault("overrides", {})
    by_cid = {str(c.get("id")): c for c in out.get("components") or [] if isinstance(c, dict)}
    for op in ops:
        action = op.get("op")
        path = str(op.get("path") or "")
        if path.startswith("/overrides/"):
            occ_id = path[len("/overrides/"):]
            if action == "remove":
                overrides.pop(occ_id, None)
            else:
                overrides[occ_id] = deepcopy(op.get("value"))
        elif path.startswith("/components/"):
            cid = path[len("/components/"):]
            comp = by_cid.get(cid)
            if comp is not None and isinstance(op.get("value"), dict):
                for k, v in op["value"].items():
                    if v is None and k not in ("visible", "locked"):
                        comp.pop(k, None)
                    else:
                        comp[k] = deepcopy(v)
    return out


def _check_plate_hole_compatibility(
    doc: dict[str, Any],
    *,
    affected_ids: list[str],
    by_id: dict[str, dict[str, Any]],
    patch: dict[str, Any],
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    new_variant = patch.get("variant_id")
    new_dia = _extract_bolt_dia_mm(new_variant)
    if new_dia is None and isinstance(patch.get("geometry"), dict):
        raw_d = patch["geometry"].get("diameter_mm")
        if isinstance(raw_d, (int, float)) and raw_d > 0:
            new_dia = float(raw_d)
    if new_dia is None:
        return checks

    required_hole = _bolt_clearance_hole_mm(new_dia)
    comps_by_id = {str(c.get("id")): c for c in doc.get("components") or [] if isinstance(c, dict)}
    checked_hosts: set[str] = set()
    for occ_id in affected_ids:
        comp = by_id.get(occ_id) or {}
        _, host_id, _, _ = _occurrence_group_keys(comp)
        if not host_id or host_id in checked_hosts:
            continue
        checked_hosts.add(host_id)
        host = comps_by_id.get(host_id)
        if host is None:
            continue
        h_meta = host.get("metadata") if isinstance(host.get("metadata"), dict) else {}
        h_ug = (host.get("universal") or {}).get("geometry") if isinstance(host.get("universal"), dict) else {}
        hole_dia = (h_ug or {}).get("hole_dia_mm") or h_meta.get("hole_dia_mm")
        if hole_dia is None:
            cc = h_meta.get("connection_clearance")
            if isinstance(cc, dict):
                hole_dia = cc.get("hole_diameter_mm")
        if hole_dia is not None:
            hole_f = float(hole_dia)
            passed = hole_f + 1e-6 >= required_hole
            checks.append(
                {
                    "check_id": f"hole-fit-{host_id}",
                    "discipline": "structural",
                    "code_clause": "IS 800:2007 Table 19",
                    "status": "PASSED" if passed else "FAILED",
                    "source": "CODE_TABLE",
                    "tolerance": f"hole_dia={hole_f:.1f}mm >= req={required_hole:.1f}mm",
                    "verifier_version": "4.1.0",
                    "amendment": "2007",
                    "utilization": round(required_hole / max(hole_f, 1e-6), 4),
                }
            )
    return checks


def _trim_undo_stack(stack: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    trimmed = list(stack[-MAX_UNDO_STEPS:])
    while trimmed:
        raw = json.dumps(trimmed, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8")
        if len(raw) <= MAX_UNDO_BYTES:
            return trimmed, len(raw)
        trimmed.pop(0)
    return [], 0


class PartEditService:
    """Coordinates 3-scope part-level previews, draft-isolated staging, inverse-patch undo & override locks."""

    def preview_scope(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        request: PartEditPreviewRequest,
    ) -> dict[str, Any]:
        require_project_access(db, project_id, user_id, min_role="viewer")
        doc, base_rev_id, _ = _load_working_document(
            db,
            project_id,
            user_id,
            revision_id=request.revision_id,
            draft_id=request.draft_id,
        )
        scope = _resolve_scope(
            doc,
            edit_scope=request.edit_scope,
            target_ids=request.target_ids,
            locked_exception_ids=request.locked_exception_ids,
        )
        affected_ids = scope["affected_occurrence_ids"]
        locked_ids = scope["locked_occurrence_ids"]
        before_count = len(scope["matched"])
        if request.patch and request.patch.get("visible") is False:
            after_count = len(locked_ids)
        else:
            after_count = before_count

        return {
            "edit_scope": request.edit_scope,
            "target_ids": list(request.target_ids),
            "affected_occurrence_ids": affected_ids,
            "locked_occurrence_ids": locked_ids,
            "affected_zone_ids": scope["affected_zone_ids"],
            "before_count": before_count,
            "after_count": after_count,
            "base_revision_id": base_rev_id,
            "host_snapshot_hash": scope["host_snapshot_hash"],
            "summary": (
                f"{len(affected_ids)} occurrence(s) will be updated across "
                f"{len(scope['affected_zone_ids'])} zone(s); {len(locked_ids)} locked exception(s) preserved."
            ),
        }

    def stage_part_edits(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        request: PartEditStageRequest,
        *,
        if_match: str | None = None,
    ) -> dict[str, Any]:
        require_project_capability(db, project_id, user_id, "draft:create_or_edit", studio_id=request.studio_id)
        if if_match is not None:
            head = db.get(ProjectHead, project_id, populate_existing=True)
            if head is not None and head.head_etag and if_match != head.head_etag:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "DRAFT_CONFLICT",
                        "message": f"Project head ETag changed (expected {if_match}, current {head.head_etag}).",
                    },
                )

        doc, current_rev_id, prev_draft_payload = _load_working_document(
            db,
            project_id,
            user_id,
            revision_id=None,
            draft_id=request.draft_id,
        )
        scope = _resolve_scope(
            doc,
            edit_scope=request.edit_scope,
            target_ids=request.target_ids,
            locked_exception_ids=request.locked_exception_ids,
        )

        # Detect concurrent plate hole modifications between preview_scope and stage
        if request.base_revision_id is not None and current_rev_id is not None and int(request.base_revision_id) != int(current_rev_id):
            base_rev = _resolve_target_revision(db, project_id, revision_id=request.base_revision_id)
            base_doc = rehydrate_zone_blobs(db, project_id, base_rev.id, base_rev.document_json) if base_rev else doc
            base_host_hash, _ = _host_plate_signature(base_doc, scope["referenced_hosts"])
            if base_host_hash != scope["host_snapshot_hash"]:
                conflict = DraftConflictContract(
                    conflict_id=f"conf-plate-{uuid4().hex[:8]}",
                    draft_id=request.draft_id or "pending",
                    studio_id=request.studio_id or "structural",
                    entity_or_component_id=(sorted(scope["referenced_hosts"]) or ["host_plate"])[0],
                    conflict_kind="concurrent_manual_edit",
                    description="Host plate holes or geometry were modified concurrently after your preview.",
                    resolution_options=["keep_mine", "use_ai", "manual_merge"],
                )
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "DRAFT_CONFLICT",
                        "message": conflict.description,
                        "base_revision_id": request.base_revision_id,
                        "current_revision_id": current_rev_id,
                        "conflicts": [conflict.model_dump(mode="json", by_alias=True)],
                    },
                )

        if request.expected_host_snapshot_hash is not None and request.expected_host_snapshot_hash != scope["host_snapshot_hash"]:
            conflict = DraftConflictContract(
                conflict_id=f"conf-plate-{uuid4().hex[:8]}",
                draft_id=request.draft_id or "pending",
                studio_id=request.studio_id or "structural",
                entity_or_component_id=(sorted(scope["referenced_hosts"]) or ["host_plate"])[0],
                conflict_kind="concurrent_manual_edit",
                description="Host plate holes changed concurrently since preview snapshot.",
                resolution_options=["keep_mine", "use_ai", "manual_merge"],
            )
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DRAFT_CONFLICT",
                    "message": conflict.description,
                    "conflicts": [conflict.model_dump(mode="json", by_alias=True)],
                },
            )

        affected_ids = scope["affected_occurrence_ids"]
        locked_ids = scope["locked_occurrence_ids"]
        working_doc = deepcopy(doc)
        patch_forward: list[dict[str, Any]] = []
        patch_inverse: list[dict[str, Any]] = []

        for occ_id in affected_ids:
            fwd, inv = _apply_override_mutation(
                working_doc,
                occ_id=occ_id,
                comp=scope["by_id"][occ_id],
                patch=request.patch,
            )
            patch_forward.append(fwd)
            patch_inverse.append(inv)

        checks = _check_plate_hole_compatibility(
            working_doc,
            affected_ids=affected_ids,
            by_id=scope["by_id"],
            patch=request.patch,
        )

        prev_stack = list(prev_draft_payload.get("undo_stack") or [])
        prev_stack.append(
            {
                "step_id": f"pstep-{uuid4().hex[:8]}",
                "edit_scope": request.edit_scope,
                "affected_occurrence_ids": affected_ids,
                "patch_forward": patch_forward,
                "patch_inverse": patch_inverse,
            }
        )
        undo_stack, undo_bytes = _trim_undo_stack(prev_stack)

        summary = request.summary or (
            f"Staged {request.edit_scope} edit on {len(affected_ids)} occurrence(s) "
            f"({len(locked_ids)} locked exception(s) preserved)."
        )
        staged = AssistantDraftService().stage_tool_draft(
            db,
            user_id=user_id,
            project_id=project_id,
            tool_name="part_edit_stage",
            arguments={
                "edit_scope": request.edit_scope,
                "target_ids": list(request.target_ids),
                "locked_exception_ids": list(request.locked_exception_ids),
                "patch": deepcopy(request.patch),
            },
            target_scope=request.target_scope or "project_head",
            studio_id=request.studio_id or "structural",
            owner_summary=summary,
            readiness_state="DETAILED",
            changed_3d_count=len(affected_ids),
            checks=checks,
            draft_id=request.draft_id,
            staged_3d_summary={
                "added": 0,
                "modified": len(affected_ids),
                "removed": 0,
                "affected_occurrence_ids": affected_ids,
                "locked_occurrence_ids": locked_ids,
                "affected_zone_ids": scope["affected_zone_ids"],
            },
            staged_payload_extra={
                "candidate_doc": working_doc,
                "touched_ids": affected_ids,
                "patch_forward": patch_forward,
                "patch_inverse": patch_inverse,
                "undo_stack": undo_stack,
                "undo_stack_bytes": undo_bytes,
                "bim_qa_mode": "enforce",
            },
        )
        return {
            **staged,
            "edit_scope": request.edit_scope,
            "affected_occurrence_ids": affected_ids,
            "locked_occurrence_ids": locked_ids,
            "affected_zone_ids": scope["affected_zone_ids"],
            "patch_forward": patch_forward,
            "patch_inverse": patch_inverse,
            "undo_steps": len(undo_stack),
            "undo_stack_bytes": undo_bytes,
            "checks": checks,
        }

    def undo_part_edit(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        request: PartEditUndoRequest,
    ) -> dict[str, Any]:
        require_project_capability(db, project_id, user_id, "draft:create_or_edit")
        draft = db.get(AssistantDraftSession, request.draft_id, populate_existing=True)
        if draft is None or draft.project_id != project_id:
            raise HTTPException(status_code=404, detail={"code": "DRAFT_NOT_FOUND", "message": "Draft not found."})

        svc = AssistantDraftService()
        _, _, prev_payload = svc._latest_version_and_pkg(db, draft.id)
        undo_stack = list(prev_payload.get("undo_stack") or [])
        if not undo_stack:
            raise HTTPException(
                status_code=409,
                detail={"code": "UNDO_STACK_EMPTY", "message": "No part edits left to undo in this draft."},
            )
        last_entry = undo_stack.pop()
        inverse_ops = list(last_entry.get("patch_inverse") or [])
        cand_doc = prev_payload.get("candidate_doc")
        if not isinstance(cand_doc, dict):
            raise HTTPException(status_code=422, detail={"code": "DRAFT_DOC_MISSING", "message": "Draft has no candidate document."})

        reverted_doc = _apply_json_patch_ops(cand_doc, inverse_ops)
        trimmed_stack, undo_bytes = _trim_undo_stack(undo_stack)
        undone_ids = list(last_entry.get("affected_occurrence_ids") or [])

        staged = svc.stage_tool_draft(
            db,
            user_id=user_id,
            project_id=project_id,
            tool_name="part_edit_undo",
            arguments={"draft_id": draft.id, "undone_step_id": last_entry.get("step_id")},
            target_scope=draft.target_scope,
            studio_id=draft.studio_id or "structural",
            owner_summary=f"Undid part edit across {len(undone_ids)} occurrence(s).",
            readiness_state="DETAILED",
            changed_3d_count=len(undone_ids),
            draft_id=draft.id,
            staged_3d_summary={
                "added": 0,
                "modified": len(undone_ids),
                "removed": 0,
                "undone_occurrence_ids": undone_ids,
            },
            staged_payload_extra={
                "candidate_doc": reverted_doc,
                "touched_ids": undone_ids,
                "patch_forward": inverse_ops,
                "patch_inverse": list(last_entry.get("patch_forward") or []),
                "undo_stack": trimmed_stack,
                "undo_stack_bytes": undo_bytes,
                "bim_qa_mode": "enforce",
            },
        )
        return {
            **staged,
            "undone_occurrence_ids": undone_ids,
            "remaining_undo_steps": len(trimmed_stack),
            "undo_stack_bytes": undo_bytes,
        }

    def toggle_occurrence_override_lock(
        self,
        db: Session,
        project_id: int,
        user_id: int,
        occurrence_id: str,
        request: OverrideLockRequest,
    ) -> dict[str, Any]:
        require_project_capability(db, project_id, user_id, "draft:create_or_edit")
        doc, _, prev_payload = _load_working_document(
            db,
            project_id,
            user_id,
            revision_id=request.base_revision_id,
            draft_id=request.draft_id,
        )
        _, by_id = _index_occurrences(doc)
        if occurrence_id not in by_id:
            raise HTTPException(
                status_code=404,
                detail={"code": "OCCURRENCE_NOT_FOUND", "message": f"Occurrence '{occurrence_id}' not found."},
            )

        working_doc = deepcopy(doc)
        parsed = parse_occurrence_id(occurrence_id)
        if parsed is not None:
            overrides = working_doc.setdefault("overrides", {})
            ov = dict(overrides.get(occurrence_id) or {})
            ov["locked"] = bool(request.locked)
            overrides[occurrence_id] = ov
        else:
            for comp in working_doc.get("components") or []:
                if isinstance(comp, dict) and str(comp.get("id")) == occurrence_id:
                    comp["locked"] = bool(request.locked)
                    break

        staged = AssistantDraftService().stage_tool_draft(
            db,
            user_id=user_id,
            project_id=project_id,
            tool_name="occurrence_override_lock",
            arguments={"occurrence_id": occurrence_id, "locked": bool(request.locked)},
            target_scope="project_head",
            studio_id="structural",
            owner_summary=f"{'Locked' if request.locked else 'Unlocked'} occurrence {occurrence_id} against bulk edits.",
            readiness_state="DETAILED",
            changed_3d_count=1,
            draft_id=request.draft_id,
            staged_payload_extra={
                "candidate_doc": working_doc,
                "touched_ids": [occurrence_id],
                "undo_stack": list(prev_payload.get("undo_stack") or []),
                "undo_stack_bytes": int(prev_payload.get("undo_stack_bytes") or 0),
                "bim_qa_mode": "enforce",
            },
        )
        return {
            **staged,
            "occurrence_id": occurrence_id,
            "locked": bool(request.locked),
        }
