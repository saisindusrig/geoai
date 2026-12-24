"""Deterministic 3-way DXF & CAD2D kernel merge producing DraftConflictContract records.

Compares (base_doc, current_doc ["mine"], incoming_dxf_or_doc ["ai"]) by stable
entity_id (and handle/geometry fallback), auto-merges non-conflicting edits,
preserves omitted stairs, keeps dual uncertain items, isolates ambiguous
linework onto ``A-REF-IMPORT``, computes rich visual diff metadata, and builds
per-conflict resolution patch sets for ``keep_mine | use_ai | keep_both | manual_merge``.
"""

from __future__ import annotations

import copy
from typing import Any

from app.domain.assistant_drafts import ConflictResolutionOption, DraftConflictContract
from app.services.cad_kernel.dxf_codec import _entity_to_add_op, import_from_dxf
from app.services.cad_kernel.identity import make_stable_id
from app.services.cad_kernel.models import (
    AddWallOp,
    Arc2D,
    BSpline2D,
    BlockInsert,
    CadCommandOp,
    CadDocumentV1,
    Circle2D,
    DeleteEntitiesOp,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    Leader2D,
    Line2D,
    MText2D,
    Opening2D,
    Polyline2D,
    RevisionCloud2D,
    SectionCutMarker2D,
    Text2D,
    Wall2D,
)

REFERENCE_IMPORT_LAYER = "A-REF-IMPORT"
RESOLUTION_OPTIONS: list[ConflictResolutionOption] = [
    "keep_mine",
    "use_ai",
    "keep_both",
    "manual_merge",
]


def _round_sig(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 6)
    if isinstance(val, list):
        return [_round_sig(v) for v in val]
    if isinstance(val, tuple):
        return [_round_sig(v) for v in val]
    if isinstance(val, dict):
        return {k: _round_sig(val[k]) for k in sorted(val)}
    return val


def _item_signature(item: Any) -> dict[str, Any]:
    raw = item.model_dump()
    raw.pop("dxf_handle", None)
    return _round_sig(raw)


def _index_document(doc: CadDocumentV1) -> dict[str, tuple[str, Any]]:
    """Map entity_id -> (bucket: 'wall'|'opening'|'entity', item)."""
    indexed: dict[str, tuple[str, Any]] = {}
    for w in doc.walls:
        indexed[w.entity_id] = ("wall", w)
    for o in doc.openings:
        indexed[o.entity_id] = ("opening", o)
    for e in doc.entities:
        indexed[e.entity_id] = ("entity", e)
    return indexed


def _element_kind(item: Any) -> str:
    if isinstance(item, Wall2D):
        return "wall"
    if isinstance(item, Opening2D):
        return str(item.opening_kind or "opening")
    if isinstance(item, Line2D):
        return "line"
    if isinstance(item, Polyline2D):
        return "polyline"
    if isinstance(item, Arc2D):
        return "arc"
    if isinstance(item, Circle2D):
        return "circle"
    if isinstance(item, Ellipse2D):
        return "ellipse"
    if isinstance(item, BSpline2D):
        return "bspline"
    if isinstance(item, Dimension2D):
        return "dimension"
    if isinstance(item, BlockInsert):
        return "block_insert"
    if isinstance(item, (Text2D, MText2D)):
        return "text"
    return str(getattr(item, "kind", type(item).__name__.lower()))


def _is_stair_item(item: Any) -> bool:
    tokens = [
        str(getattr(item, "entity_id", "")),
        str(getattr(item, "layer", "")),
        str(getattr(item, "block_name", "")),
        str(getattr(item, "tag", "")),
        str(getattr(item, "text", "")),
        str(getattr(item, "assembly_id", "")),
    ]
    joined = " ".join(tokens).lower()
    return "stair" in joined or "staircase" in joined


def _is_uncertain_item(item: Any, explicit_ids: set[str]) -> bool:
    eid = str(getattr(item, "entity_id", ""))
    if eid in explicit_ids:
        return True
    tokens = [
        eid,
        str(getattr(item, "layer", "")),
        str(getattr(item, "block_name", "")),
        str(getattr(item, "tag", "")),
        str(getattr(item, "text", "")),
    ]
    joined = " ".join(tokens).lower()
    if "uncertain" in joined or "low_conf" in joined or "ambiguous_keep" in joined:
        return True
    attrs = getattr(item, "attributes", None)
    if isinstance(attrs, dict):
        conf = str(attrs.get("confidence", "")).lower()
        if conf in {"low", "uncertain", "estimated_low_conf"} or attrs.get("uncertain") in (True, "true", "1"):
            return True
    return False


def _is_ambiguous_reference_item(item: Any, explicit_ids: set[str]) -> bool:
    eid = str(getattr(item, "entity_id", ""))
    if eid in explicit_ids:
        return True
    layer_u = str(getattr(item, "layer", "")).upper()
    if layer_u in {REFERENCE_IMPORT_LAYER, "A-IMPORT-REF", "AMBIGUOUS", "UNMAPPED"}:
        return True
    tokens = [
        eid,
        str(getattr(item, "tag", "")),
        str(getattr(item, "text", "")),
        str(getattr(item, "block_name", "")),
    ]
    joined = " ".join(tokens).lower()
    if "ambiguous" in joined or "ref_import" in joined or "reference_only" in joined:
        return True
    attrs = getattr(item, "attributes", None)
    if isinstance(attrs, dict) and attrs.get("reference_only") in (True, "true", "1"):
        return True
    return False


def _item_bbox(item: Any, walls_by_id: dict[str, Wall2D] | None = None) -> list[float]:
    pts: list[tuple[float, float]] = []
    if isinstance(item, (Wall2D, Line2D, SectionCutMarker2D)):
        pts = [item.start, item.end]
    elif isinstance(item, Opening2D):
        w = (walls_by_id or {}).get(item.host_wall_id)
        if w is not None:
            dx = w.end[0] - w.start[0]
            dy = w.end[1] - w.start[1]
            length = max(1e-6, (dx * dx + dy * dy) ** 0.5)
            ux, uy = dx / length, dy / length
            cx = w.start[0] + ux * item.offset_m
            cy = w.start[1] + uy * item.offset_m
            hw = item.width_m * 0.5
            pts = [(cx - hw, cy - hw), (cx + hw, cy + hw)]
        else:
            pts = [(item.offset_m - item.width_m * 0.5, -0.2), (item.offset_m + item.width_m * 0.5, 0.2)]
    elif isinstance(item, Polyline2D):
        pts = [(v.x, v.y) for v in item.vertices]
    elif isinstance(item, (Arc2D, Circle2D, DetailCallout2D)):
        r = float(item.radius_m)
        pts = [(item.center[0] - r, item.center[1] - r), (item.center[0] + r, item.center[1] + r)]
    elif isinstance(item, Ellipse2D):
        r = max(1e-4, (item.major_axis[0] ** 2 + item.major_axis[1] ** 2) ** 0.5)
        pts = [(item.center[0] - r, item.center[1] - r), (item.center[0] + r, item.center[1] + r)]
    elif isinstance(item, BSpline2D):
        pts = list(item.control_points)
    elif isinstance(item, Hatch2D):
        pts = list(item.outer_loop)
    elif isinstance(item, (Text2D, MText2D)):
        pts = [item.position, (item.position[0] + 0.5, item.position[1] + item.height_m)]
    elif isinstance(item, BlockInsert):
        pts = [item.insert, (item.insert[0] + 0.5, item.insert[1] + 0.5)]
    elif isinstance(item, Dimension2D):
        pts = [item.p1, item.p2] + ([item.p3] if item.p3 is not None else [])
    elif isinstance(item, (Leader2D, RevisionCloud2D)):
        pts = list(item.points if isinstance(item, Leader2D) else item.vertices)

    if not pts:
        return [0.0, 0.0, 0.0, 0.0]
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    return [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)]


def _item_value_summary(item: Any) -> dict[str, Any] | None:
    if item is None:
        return None
    summary: dict[str, Any] = {
        "entity_id": str(getattr(item, "entity_id", "")),
        "kind": _element_kind(item),
        "layer": str(getattr(item, "layer", "0")),
    }
    if isinstance(item, Wall2D):
        summary.update(
            {
                "start": [round(float(item.start[0]), 6), round(float(item.start[1]), 6)],
                "end": [round(float(item.end[0]), 6), round(float(item.end[1]), 6)],
                "thickness_m": round(float(item.thickness_m), 6),
                "height_m": round(float(item.height_m), 6),
            }
        )
    elif isinstance(item, Line2D):
        summary.update(
            {
                "start": [round(float(item.start[0]), 6), round(float(item.start[1]), 6)],
                "end": [round(float(item.end[0]), 6), round(float(item.end[1]), 6)],
            }
        )
    elif isinstance(item, Opening2D):
        summary.update(
            {
                "host_wall_id": item.host_wall_id,
                "opening_kind": item.opening_kind,
                "offset_m": round(float(item.offset_m), 6),
                "width_m": round(float(item.width_m), 6),
                "height_m": round(float(item.height_m), 6),
                "tag": item.tag,
            }
        )
    elif isinstance(item, (Arc2D, Circle2D)):
        summary.update(
            {
                "center": [round(float(item.center[0]), 6), round(float(item.center[1]), 6)],
                "radius_m": round(float(item.radius_m), 6),
            }
        )
    elif isinstance(item, (Text2D, MText2D)):
        summary.update(
            {
                "position": [round(float(item.position[0]), 6), round(float(item.position[1]), 6)],
                "text": item.text,
            }
        )
    elif isinstance(item, BlockInsert):
        summary.update(
            {
                "block_name": item.block_name,
                "insert": [round(float(item.insert[0]), 6), round(float(item.insert[1]), 6)],
            }
        )
    elif isinstance(item, Dimension2D):
        summary.update(
            {
                "p1": [round(float(item.p1[0]), 6), round(float(item.p1[1]), 6)],
                "p2": [round(float(item.p2[0]), 6), round(float(item.p2[1]), 6)],
                "override_text": item.override_text,
            }
        )
    return summary


def _clone_with_layer(item: Any, layer: str) -> Any:
    return item.model_copy(update={"layer": layer})


def _clone_duplicate_ai(item: Any, suffix: str = "__ai") -> Any:
    new_eid = f"{item.entity_id}{suffix}"
    updates: dict[str, Any] = {"entity_id": new_eid, "dxf_handle": None}
    if isinstance(item, Opening2D):
        updates["tag"] = f"{item.tag or 'ALT'}_AI"
    return item.model_copy(update=updates)


def _blend_manual_merge(mine_item: Any, ai_item: Any) -> Any:
    """Create deterministic midpoint/blended merge item when types match."""
    if mine_item is None:
        return ai_item
    if ai_item is None:
        return mine_item
    if type(mine_item) is not type(ai_item):
        return ai_item
    if isinstance(mine_item, Wall2D) and isinstance(ai_item, Wall2D):
        return mine_item.model_copy(
            update={
                "start": (
                    round((mine_item.start[0] + ai_item.start[0]) * 0.5, 6),
                    round((mine_item.start[1] + ai_item.start[1]) * 0.5, 6),
                ),
                "end": (
                    round((mine_item.end[0] + ai_item.end[0]) * 0.5, 6),
                    round((mine_item.end[1] + ai_item.end[1]) * 0.5, 6),
                ),
                "thickness_m": round((mine_item.thickness_m + ai_item.thickness_m) * 0.5, 6),
                "height_m": round((mine_item.height_m + ai_item.height_m) * 0.5, 6),
            }
        )
    if isinstance(mine_item, Line2D) and isinstance(ai_item, Line2D):
        return mine_item.model_copy(
            update={
                "start": (
                    round((mine_item.start[0] + ai_item.start[0]) * 0.5, 6),
                    round((mine_item.start[1] + ai_item.start[1]) * 0.5, 6),
                ),
                "end": (
                    round((mine_item.end[0] + ai_item.end[0]) * 0.5, 6),
                    round((mine_item.end[1] + ai_item.end[1]) * 0.5, 6),
                ),
            }
        )
    if isinstance(mine_item, Opening2D) and isinstance(ai_item, Opening2D):
        return mine_item.model_copy(
            update={
                "offset_m": round((mine_item.offset_m + ai_item.offset_m) * 0.5, 6),
                "width_m": round((mine_item.width_m + ai_item.width_m) * 0.5, 6),
                "height_m": round((mine_item.height_m + ai_item.height_m) * 0.5, 6),
            }
        )
    return ai_item


def _replace_or_remove_ops(
    eid: str,
    target_item: Any | None,
    *,
    hosted_openings: list[Opening2D] | None = None,
) -> list[dict[str, Any]]:
    ops: list[dict[str, Any]] = [
        DeleteEntitiesOp(entity_ids=[eid]).model_dump(mode="json")
    ]
    if target_item is not None:
        add_op = _entity_to_add_op(target_item)
        if add_op is not None:
            ops.append(add_op.model_dump(mode="json"))
        if isinstance(target_item, Wall2D) and hosted_openings:
            for op_ent in hosted_openings:
                op_add = _entity_to_add_op(op_ent)
                if op_add is not None:
                    ops.append(op_add.model_dump(mode="json"))
    return ops


def _insert_into_doc_dict(doc_dict: dict[str, Any], bucket: str, item: Any) -> None:
    key = {"wall": "walls", "opening": "openings", "entity": "entities"}[bucket]
    doc_dict[key].append(item.model_dump(mode="json"))


def _remove_from_doc_dict(doc_dict: dict[str, Any], eid: str) -> None:
    for key in ("walls", "openings", "entities"):
        doc_dict[key] = [x for x in doc_dict[key] if str(x.get("entity_id")) != eid]


def merge_dxf_three_way(
    base_doc: CadDocumentV1,
    current_doc: CadDocumentV1,
    incoming_dxf_or_doc: str | bytes | CadDocumentV1,
    *,
    draft_id: str,
    studio_id: str = "architecture",
    uncertain_entity_ids: set[str] | None = None,
    reference_only_entity_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Perform a 3-way semantic CAD2D/DXF merge between base, current (mine), and incoming (AI).

    Returns a dictionary containing:
      - ``merged_doc``: resulting ``CadDocumentV1``
      - ``incoming_doc``: parsed ``CadDocumentV1``
      - ``conflicts``: list of ``DraftConflictContract`` (strictly validated)
      - ``ops``: all resulting ``CadCommandOp`` dicts transforming ``current_doc`` -> ``merged_doc``
      - ``auto_merged_ops``: non-conflicting ops automatically applied
      - ``conflict_resolutions``: mapping ``conflict_id -> {keep_mine, use_ai, keep_both, manual_merge}``
      - ``staged_2d_summary``: rich diff summary required by Stage-1/Wave-3 UI & draft gateway
    """
    if isinstance(incoming_dxf_or_doc, CadDocumentV1):
        incoming_doc = incoming_dxf_or_doc
    else:
        incoming_doc = import_from_dxf(incoming_dxf_or_doc, base_doc=base_doc)

    uncertain_set = set(uncertain_entity_ids or ())
    ref_set = set(reference_only_entity_ids or ())

    base_idx = _index_document(base_doc)
    mine_idx = _index_document(current_doc)
    ai_idx = _index_document(incoming_doc)

    def _id_sort_key(entity_id: str) -> tuple[int, str]:
        entry = mine_idx.get(entity_id) or ai_idx.get(entity_id) or base_idx.get(entity_id)
        rank = {"wall": 0, "opening": 1, "entity": 2}.get(entry[0] if entry else "entity", 2)
        return (rank, entity_id)

    all_ids = sorted(set(base_idx) | set(mine_idx) | set(ai_idx), key=_id_sort_key)
    walls_for_bbox: dict[str, Wall2D] = {
        **{w.entity_id: w for w in base_doc.walls},
        **{w.entity_id: w for w in incoming_doc.walls},
        **{w.entity_id: w for w in current_doc.walls},
    }

    merged_dict = current_doc.model_dump(mode="json")
    # Ensure A-REF-IMPORT layer exists when reference items are isolated
    existing_layers = {str(l.get("name")) for l in merged_dict.get("layers", []) if isinstance(l, dict)}

    conflicts: list[DraftConflictContract] = []
    conflict_details_by_id: dict[str, dict[str, Any]] = {}
    conflict_resolutions: dict[str, dict[str, list[dict[str, Any]]]] = {}
    auto_merged_ops: list[dict[str, Any]] = []
    preserved_omitted_ids: list[str] = []
    uncertain_dual_kept_ids: list[str] = []
    reference_only_ids: list[str] = []

    added_ids: list[str] = []
    modified_ids: list[str] = []
    removed_ids: list[str] = []
    overlay_mine_only: list[dict[str, Any]] = []
    overlay_incoming_only: list[dict[str, Any]] = []
    overlay_both_modified: list[dict[str, Any]] = []

    for eid in all_ids:
        b_entry = base_idx.get(eid)
        m_entry = mine_idx.get(eid)
        a_entry = ai_idx.get(eid)

        b_item = b_entry[1] if b_entry else None
        m_item = m_entry[1] if m_entry else None
        a_item = a_entry[1] if a_entry else None

        b_sig = _item_signature(b_item) if b_item is not None else None
        m_sig = _item_signature(m_item) if m_item is not None else None
        a_sig = _item_signature(a_item) if a_item is not None else None

        # Isolate incoming ambiguous reference linework onto A-REF-IMPORT before diffing
        if a_item is not None and _is_ambiguous_reference_item(a_item, ref_set):
            isolated = _clone_with_layer(a_item, REFERENCE_IMPORT_LAYER)
            reference_only_ids.append(eid)
            if m_item is None:
                _insert_into_doc_dict(merged_dict, a_entry[0], isolated)
                add_op = _entity_to_add_op(isolated)
                if add_op is not None:
                    auto_merged_ops.append(add_op.model_dump(mode="json"))
                added_ids.append(eid)
            else:
                # Keep mine untouched and stage ambiguous linework as separate A-REF-IMPORT entity
                dup_ref = _clone_duplicate_ai(isolated, suffix="__ref")
                _insert_into_doc_dict(merged_dict, a_entry[0], dup_ref)
                add_op = _entity_to_add_op(dup_ref)
                if add_op is not None:
                    auto_merged_ops.append(add_op.model_dump(mode="json"))
                added_ids.append(dup_ref.entity_id)
            overlay_incoming_only.append({"entity_id": eid, "layer": REFERENCE_IMPORT_LAYER, "bbox_world": _item_bbox(isolated, walls_for_bbox)})
            continue

        # No changes anywhere
        if m_sig == b_sig and a_sig == b_sig:
            continue

        # Changed ONLY in mine (AI unchanged vs base) -> preserve mine automatically
        if a_sig == b_sig and m_sig != b_sig:
            if m_item is not None:
                overlay_mine_only.append({"entity_id": eid, "kind": _element_kind(m_item), "bbox_world": _item_bbox(m_item, walls_for_bbox)})
            continue

        # Changed ONLY in AI (mine unchanged vs base)
        if m_sig == b_sig and a_sig != b_sig:
            if a_item is None and m_item is not None:
                # AI omitted an existing element: NEVER drop stairs silently!
                if _is_stair_item(m_item):
                    preserved_omitted_ids.append(eid)
                    overlay_mine_only.append({"entity_id": eid, "kind": _element_kind(m_item), "preserved": True, "bbox_world": _item_bbox(m_item, walls_for_bbox)})
                    continue
                _remove_from_doc_dict(merged_dict, eid)
                auto_merged_ops.append(DeleteEntitiesOp(entity_ids=[eid]).model_dump(mode="json"))
                removed_ids.append(eid)
                continue

            if a_item is not None and m_item is None:
                # AI added new element
                if _is_uncertain_item(a_item, uncertain_set):
                    uncertain_dual_kept_ids.append(eid)
                _insert_into_doc_dict(merged_dict, a_entry[0], a_item)
                add_op = _entity_to_add_op(a_item)
                if add_op is not None:
                    auto_merged_ops.append(add_op.model_dump(mode="json"))
                added_ids.append(eid)
                overlay_incoming_only.append({"entity_id": eid, "kind": _element_kind(a_item), "bbox_world": _item_bbox(a_item, walls_for_bbox)})
                continue

            if a_item is not None and m_item is not None:
                # Uncertain incoming edit -> keep BOTH mine and incoming copy!
                if _is_uncertain_item(a_item, uncertain_set) or _is_uncertain_item(m_item, uncertain_set):
                    dup_ai = _clone_duplicate_ai(a_item, suffix="__ai_uncertain")
                    _insert_into_doc_dict(merged_dict, a_entry[0], dup_ai)
                    add_op = _entity_to_add_op(dup_ai)
                    if add_op is not None:
                        auto_merged_ops.append(add_op.model_dump(mode="json"))
                    uncertain_dual_kept_ids.append(eid)
                    added_ids.append(dup_ai.entity_id)
                    overlay_both_modified.append({"entity_id": eid, "kind": _element_kind(a_item), "dual_kept": True, "bbox_world": _item_bbox(a_item, walls_for_bbox)})
                    continue

                # Standard AI-only modification -> auto-merge cleanly
                _remove_from_doc_dict(merged_dict, eid)
                _insert_into_doc_dict(merged_dict, a_entry[0], a_item)
                auto_merged_ops.extend(_replace_or_remove_ops(eid, a_item))
                modified_ids.append(eid)
                overlay_incoming_only.append({"entity_id": eid, "kind": _element_kind(a_item), "bbox_world": _item_bbox(a_item, walls_for_bbox)})
                continue

        # Both sides agree on the exact same mutation
        if m_sig == a_sig:
            continue

        # Check stair preservation even if mine also edited something nearby and AI omitted it
        if a_item is None and m_item is not None and _is_stair_item(m_item):
            preserved_omitted_ids.append(eid)
            overlay_mine_only.append({"entity_id": eid, "kind": _element_kind(m_item), "preserved": True, "bbox_world": _item_bbox(m_item, walls_for_bbox)})
            continue

        # Check uncertain dual-keeping rule when both sides touched an uncertain element
        if (m_item is not None and _is_uncertain_item(m_item, uncertain_set)) or (
            a_item is not None and _is_uncertain_item(a_item, uncertain_set)
        ):
            if m_item is not None and a_item is not None:
                dup_ai = _clone_duplicate_ai(a_item, suffix="__ai_uncertain")
                _insert_into_doc_dict(merged_dict, a_entry[0], dup_ai)
                add_op = _entity_to_add_op(dup_ai)
                if add_op is not None:
                    auto_merged_ops.append(add_op.model_dump(mode="json"))
                uncertain_dual_kept_ids.append(eid)
                added_ids.append(dup_ai.entity_id)
                overlay_both_modified.append({"entity_id": eid, "kind": _element_kind(a_item), "dual_kept": True, "bbox_world": _item_bbox(a_item, walls_for_bbox)})
                continue

        # True 3-way conflict between mine and AI
        if m_item is not None and a_item is not None:
            subtype = "added_both" if b_item is None else "modified_both"
        elif m_item is None and a_item is not None:
            subtype = "mine_deleted_ai_modified"
        else:
            subtype = "ai_deleted_mine_modified"

        ref_item = m_item or a_item or b_item
        kind = _element_kind(ref_item)
        bbox_world = _item_bbox(ref_item, walls_for_bbox)
        conflict_id = make_stable_id("cnf", f"{draft_id}:{eid}")
        contract = DraftConflictContract(
            conflict_id=conflict_id,
            draft_id=draft_id,
            studio_id=studio_id,
            entity_or_component_id=eid,
            conflict_kind="concurrent_manual_edit",
            description=(
                f"Concurrent edit on {kind} '{eid}' ({subtype}): manual draft and incoming DXF differ."
            ),
            resolution_options=list(RESOLUTION_OPTIONS),
            resolved=False,
            chosen_resolution=None,
        )
        conflicts.append(contract)
        conflict_details_by_id[conflict_id] = {
            "entity_id": eid,
            "element_kind": kind,
            "conflict_subtype": subtype,
            "current_value": _item_value_summary(m_item),
            "incoming_value": _item_value_summary(a_item),
            "base_value": _item_value_summary(b_item),
            "bbox_world": bbox_world,
        }
        overlay_both_modified.append(
            {"conflict_id": conflict_id, "entity_id": eid, "kind": kind, "subtype": subtype, "bbox_world": bbox_world}
        )

        # Build deterministic per-resolution CadCommandOp lists (relative to current_doc)
        keep_mine_ops: list[dict[str, Any]] = []
        if a_item is not None:
            use_ai_ops = _replace_or_remove_ops(eid, a_item) if m_item is not None else [
                op.model_dump(mode="json") for op in ([_entity_to_add_op(a_item)] if _entity_to_add_op(a_item) else [])
            ]
        else:
            use_ai_ops = [DeleteEntitiesOp(entity_ids=[eid]).model_dump(mode="json")]

        keep_both_ops: list[dict[str, Any]] = []
        if a_item is not None:
            dup_item = _clone_duplicate_ai(a_item, suffix="__ai") if m_item is not None else a_item
            add_dup = _entity_to_add_op(dup_item)
            if add_dup is not None:
                keep_both_ops.append(add_dup.model_dump(mode="json"))

        blended_item = _blend_manual_merge(m_item, a_item)
        manual_merge_ops = _replace_or_remove_ops(eid, blended_item) if m_item is not None else (
            [op.model_dump(mode="json") for op in ([_entity_to_add_op(blended_item)] if blended_item and _entity_to_add_op(blended_item) else [])]
        )

        conflict_resolutions[conflict_id] = {
            "keep_mine": keep_mine_ops,
            "use_ai": use_ai_ops,
            "keep_both": keep_both_ops,
            "manual_merge": manual_merge_ops,
        }

    if reference_only_ids and REFERENCE_IMPORT_LAYER not in existing_layers:
        merged_dict.setdefault("layers", []).append(
            {
                "id": REFERENCE_IMPORT_LAYER,
                "name": REFERENCE_IMPORT_LAYER,
                "aci_color": 8,
                "color_hex": "#94a3b8",
                "linetype": "DASHED",
                "lineweight_mm": 0.18,
                "frozen": False,
                "locked": False,
            }
        )

    merged_doc = CadDocumentV1.model_validate(merged_dict)

    # Deleting a Wall2D cascades to hosted Opening2D items inside CadCommandDispatcher.
    # Re-add surviving hosted openings immediately after any AddWallOp replacement so
    # doors/windows and room opening pockets are preserved across both auto-merges and
    # wall conflict resolutions.
    merged_openings_by_wall: dict[str, list[Opening2D]] = {}
    for op_ent in merged_doc.openings:
        merged_openings_by_wall.setdefault(op_ent.host_wall_id, []).append(op_ent)

    auto_handled_opening_ids = set(added_ids) | set(modified_ids) | set(removed_ids)
    patched_auto_ops: list[dict[str, Any]] = []
    for op_d in auto_merged_ops:
        patched_auto_ops.append(op_d)
        if op_d.get("op") == "add_wall":
            wid = str(op_d.get("entity_id") or "")
            for op_ent in merged_openings_by_wall.get(wid, []):
                if op_ent.entity_id not in auto_handled_opening_ids:
                    op_add = _entity_to_add_op(op_ent)
                    if op_add is not None:
                        patched_auto_ops.append(op_add.model_dump(mode="json"))
    auto_merged_ops = patched_auto_ops

    for contract in conflicts:
        cid = contract.conflict_id
        wid = contract.entity_or_component_id
        surviving_ops_for_wall = merged_openings_by_wall.get(wid, [])
        if not surviving_ops_for_wall:
            continue
        res_map = conflict_resolutions.get(cid)
        if not isinstance(res_map, dict):
            continue
        for res_key in ("use_ai", "manual_merge"):
            op_list = res_map.get(res_key) or []
            if any(isinstance(x, dict) and x.get("op") == "add_wall" and x.get("entity_id") == wid for x in op_list):
                new_list: list[dict[str, Any]] = []
                for x in op_list:
                    new_list.append(x)
                    if isinstance(x, dict) and x.get("op") == "add_wall" and x.get("entity_id") == wid:
                        for op_ent in surviving_ops_for_wall:
                            op_add = _entity_to_add_op(op_ent)
                            if op_add is not None:
                                new_list.append(op_add.model_dump(mode="json"))
                res_map[res_key] = new_list

    all_ops = copy.deepcopy(auto_merged_ops)
    added_unique = sorted(set(added_ids))
    modified_unique = sorted(set(modified_ids))
    removed_unique = sorted(set(removed_ids))
    staged_2d_summary: dict[str, Any] = {
        "changed_count": len(added_unique) + len(modified_unique) + len(removed_unique) + len(conflicts),
        "added": len(added_unique),
        "modified": len(modified_unique),
        "removed": len(removed_unique),
        "added_ids": added_unique,
        "modified_ids": modified_unique,
        "removed_ids": removed_unique,
        "ops": all_ops,
        "auto_merged_ops": copy.deepcopy(auto_merged_ops),
        "preserved_omitted_ids": sorted(set(preserved_omitted_ids)),
        "uncertain_dual_kept_ids": sorted(set(uncertain_dual_kept_ids)),
        "reference_only_ids": sorted(set(reference_only_ids)),
        "conflict_details_by_id": conflict_details_by_id,
        "overlay_diff": {
            "mine_only": overlay_mine_only,
            "incoming_only": overlay_incoming_only,
            "both_modified": overlay_both_modified,
        },
        "recalculation_summary": None,
    }

    return {
        "merged_doc": merged_doc,
        "incoming_doc": incoming_doc,
        "conflicts": conflicts,
        "ops": all_ops,
        "auto_merged_ops": auto_merged_ops,
        "conflict_resolutions": conflict_resolutions,
        "staged_2d_summary": staged_2d_summary,
    }


__all__ = [
    "REFERENCE_IMPORT_LAYER",
    "RESOLUTION_OPTIONS",
    "merge_dxf_three_way",
]
