"""Atomic CAD command dispatcher, F1 envelope converter, and exact undo/redo patch engine."""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Sequence

from pydantic import Field, TypeAdapter

from app.services.cad_kernel.associativity import compute_dimension_measurement, recompute_dependents
from app.services.cad_kernel.command_parser import parse_command_line, parse_command_lines
from app.services.cad_kernel.constraints import ConstraintSolveResult, solve_constraints
from app.services.cad_kernel.geometry import (
    chamfer_lines,
    extend_entity,
    fillet_lines,
    mirror_entity,
    offset_polyline,
    polar_array,
    rectangular_array,
    rotate_entity,
    scale_entity,
    stretch_entity,
    tessellate_polyline,
    translate_entity,
    trim_entity_split,
)
from app.services.cad_kernel.identity import HandleAllocator, new_entity_id
from app.services.cad_kernel.models import (
    Arc2D,
    BSpline2D,
    BlockInsert,
    CadCommandOp,
    CadConstraint,
    CadDocumentV1,
    CadEntity,
    CadToolOpEnvelope,
    Circle2D,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    LayerDef,
    Leader2D,
    Line2D,
    MText2D,
    Opening2D,
    PolyVertex2D,
    Polyline2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    StrictModel,
    Text2D,
    Wall2D,
    _validate_finite_nested,
)
from app.services.cad_kernel.topology import _wall_point_and_tangent, evaluate_document_topology

_COMMAND_OP_ADAPTER = TypeAdapter(CadCommandOp)
_ENTITY_ADAPTER = TypeAdapter(CadEntity)


class OperationPatch(StrictModel):
    """Exact reversible document delta supporting deterministic undo and redo."""

    added_entities: list[dict[str, Any]] = Field(default_factory=list)
    removed_entities: list[dict[str, Any]] = Field(default_factory=list)
    updated_entities: list[dict[str, Any]] = Field(default_factory=list)  # {"before": ..., "after": ...} or raw target state
    added_walls: list[dict[str, Any]] = Field(default_factory=list)
    removed_walls: list[dict[str, Any]] = Field(default_factory=list)
    updated_walls: list[dict[str, Any]] = Field(default_factory=list)
    added_openings: list[dict[str, Any]] = Field(default_factory=list)
    removed_openings: list[dict[str, Any]] = Field(default_factory=list)
    updated_openings: list[dict[str, Any]] = Field(default_factory=list)
    rooms_before: list[dict[str, Any]] | None = None
    rooms_after: list[dict[str, Any]] | None = None
    added_constraints: list[dict[str, Any]] = Field(default_factory=list)
    removed_constraints: list[dict[str, Any]] = Field(default_factory=list)
    added_layers: list[dict[str, Any]] = Field(default_factory=list)
    removed_layers: list[dict[str, Any]] = Field(default_factory=list)
    updated_layers: list[dict[str, Any]] = Field(default_factory=list)


class DispatchResult(StrictModel):
    document: CadDocumentV1
    applied_count: int
    created_ids: list[str]
    modified_ids: list[str]
    deleted_ids: list[str]
    associative_updated_ids: list[str]
    constraint_result: ConstraintSolveResult | None = None
    forward_patch: OperationPatch
    inverse_patch: OperationPatch


def envelope_to_command_ops(envelope: CadToolOpEnvelope | dict[str, Any]) -> list[CadCommandOp]:
    """Convert a flat, union-free CadToolOpEnvelope (F1) into strict CadCommandOp instances."""
    env = envelope if isinstance(envelope, CadToolOpEnvelope) else CadToolOpEnvelope.model_validate(envelope)
    op = env.op
    layer = env.layer
    sheet_id = env.sheet_id

    if op == "parse_command_line":
        lines = list(env.command_lines or [])
        if env.text:
            lines.append(env.text)
        if not lines:
            raise ValueError("parse_command_line envelope requires command_lines or text.")
        return parse_command_lines(lines, active_layer=layer or "0", active_sheet_id=sheet_id)

    if op == "add_line":
        p1 = env.points_xy[0] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x1 or 0.0), float(env.y1 or 0.0))
        p2 = env.points_xy[1] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x2 or 0.0), float(env.y2 or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_line",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "start": p1,
            "end": p2,
        })]

    if op == "add_polyline":
        pts = env.points_xy or [(float(env.x1 or 0.0), float(env.y1 or 0.0)), (float(env.x2 or 0.0), float(env.y2 or 0.0))]
        bulges = env.bulges or [0.0] * len(pts)
        verts = [
            {"x": pt[0], "y": pt[1], "bulge": float(bulges[i]) if i < len(bulges) else 0.0}
            for i, pt in enumerate(pts)
        ]
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_polyline",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "vertices": verts,
            "closed": bool(env.closed) if env.closed is not None else False,
        })]

    if op == "add_arc":
        cx = float(env.cx if env.cx is not None else (env.x1 or 0.0))
        cy = float(env.cy if env.cy is not None else (env.y1 or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_arc",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "center": (cx, cy),
            "radius_m": float(env.radius_m or 1.0),
            "start_deg": float(env.start_deg or 0.0),
            "end_deg": float(env.end_deg if env.end_deg is not None else 90.0),
        })]

    if op == "add_circle":
        cx = float(env.cx if env.cx is not None else (env.x1 or 0.0))
        cy = float(env.cy if env.cy is not None else (env.y1 or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_circle",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "center": (cx, cy),
            "radius_m": float(env.radius_m or 1.0),
        })]

    if op == "add_ellipse":
        cx = float(env.cx if env.cx is not None else (env.x1 or 0.0))
        cy = float(env.cy if env.cy is not None else (env.y1 or 0.0))
        mx = float(env.x2 if env.x2 is not None else (env.radius_m or 1.0))
        my = float(env.y2 or 0.0)
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_ellipse",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "center": (cx, cy),
            "major_axis": (mx, my),
            "ratio": float(env.factor if env.factor is not None else 0.5),
        })]

    if op == "add_bspline":
        pts = env.points_xy or [(float(env.x1 or 0.0), float(env.y1 or 0.0)), (float(env.x2 or 1.0), float(env.y2 or 0.0))]
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_bspline",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "control_points": pts,
        })]

    if op == "add_hatch":
        pts = env.points_xy or []
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_hatch",
            "entity_id": env.entity_id,
            "layer": layer or "A-WALL-PATT",
            "sheet_id": sheet_id,
            "outer_loop": pts,
            "angle_deg": float(env.angle_deg or 0.0),
            "scale": float(env.factor or 1.0),
        })]

    if op == "add_text":
        px = float(env.x1 if env.x1 is not None else (env.cx or 0.0))
        py = float(env.y1 if env.y1 is not None else (env.cy or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_text",
            "entity_id": env.entity_id,
            "layer": layer or "A-ANNO-TEXT",
            "sheet_id": sheet_id,
            "position": (px, py),
            "text": env.text or "",
            "height_m": float(env.height_m or 0.25),
            "rotation_deg": float(env.angle_deg or 0.0),
        })]

    if op == "add_block_insert":
        px = float(env.x1 if env.x1 is not None else (env.cx or 0.0))
        py = float(env.y1 if env.y1 is not None else (env.cy or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_block_insert",
            "entity_id": env.entity_id,
            "layer": layer or "0",
            "sheet_id": sheet_id,
            "block_name": env.block_name or "SYM_DEFAULT",
            "insert": (px, py),
            "rotation_deg": float(env.angle_deg or 0.0),
        })]

    if op == "add_dimension":
        p1 = env.points_xy[0] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x1 or 0.0), float(env.y1 or 0.0))
        p2 = env.points_xy[1] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x2 or 0.0), float(env.y2 or 0.0))
        p3 = env.points_xy[2] if env.points_xy and len(env.points_xy) >= 3 else None
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_dimension",
            "entity_id": env.entity_id,
            "layer": layer or "A-DIMS",
            "sheet_id": sheet_id,
            "dim_kind": env.dim_kind or "aligned",
            "p1": p1,
            "p2": p2,
            "p3": p3,
            "offset_m": float(env.offset_m if env.offset_m is not None else 0.6),
            "override_text": env.text,
            "associated_entity_ids": list(env.entity_ids or []),
        })]

    if op == "add_leader":
        pts = env.points_xy or [(float(env.x1 or 0.0), float(env.y1 or 0.0)), (float(env.x2 or 1.0), float(env.y2 or 1.0))]
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_leader",
            "entity_id": env.entity_id,
            "layer": layer or "A-ANNO-NOTE",
            "sheet_id": sheet_id,
            "points": pts,
            "text": env.text or "",
        })]

    if op == "add_revision_cloud":
        pts = env.points_xy or []
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_revision_cloud",
            "entity_id": env.entity_id,
            "layer": layer or "A-REVCLOUD",
            "sheet_id": sheet_id,
            "vertices": pts,
            "revision_tag": env.text or "REV-1",
        })]

    if op == "add_detail_callout":
        cx = float(env.cx if env.cx is not None else (env.x1 or 0.0))
        cy = float(env.cy if env.cy is not None else (env.y1 or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_detail_callout",
            "entity_id": env.entity_id,
            "layer": layer or "A-ANNO-SYMB",
            "sheet_id": sheet_id,
            "center": (cx, cy),
            "radius_m": float(env.radius_m or 0.5),
            "callout_id": env.text or "D1",
        })]

    if op == "add_section_cut_marker":
        pts = list(env.points_xy or [])
        p1 = pts[0] if len(pts) >= 2 else (float(env.x1 or 0.0), float(env.y1 or 0.0))
        p2 = pts[-1] if len(pts) >= 2 else (float(env.x2 or 0.0), float(env.y2 or 0.0))
        payload_sec: dict[str, Any] = {
            "op": "add_section_cut_marker",
            "entity_id": env.entity_id,
            "layer": layer or "A-ANNO-SYMB",
            "sheet_id": sheet_id,
            "start": p1,
            "end": p2,
            "section_label": env.text or "A-A",
        }
        if len(pts) >= 3:
            payload_sec["path_points"] = pts
            payload_sec["is_curved"] = bool(env.closed) if env.closed is not None else True
        if env.angle_deg is not None:
            payload_sec["azimuth_deg"] = float(env.angle_deg) % 360.0
        if env.factor is not None and 5.0 <= float(env.factor) <= 175.0:
            payload_sec["pitch_deg"] = float(env.factor)
        if env.offset_m is not None and 0.1 < float(env.offset_m) <= 500.0:
            payload_sec["cut_depth_m"] = float(env.offset_m)
        return [_COMMAND_OP_ADAPTER.validate_python(payload_sec)]

    if op == "add_wall":
        p1 = env.points_xy[0] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x1 or 0.0), float(env.y1 or 0.0))
        p2 = env.points_xy[1] if env.points_xy and len(env.points_xy) >= 2 else (float(env.x2 or 0.0), float(env.y2 or 0.0))
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_wall",
            "entity_id": env.entity_id,
            "layer": layer or "A-WALL",
            "sheet_id": sheet_id,
            "storey_index": int(env.storey_index or 0),
            "start": p1,
            "end": p2,
            "thickness_m": float(env.thickness_m or 0.23),
            "height_m": float(env.height_m or 3.2),
            "bulge": float(env.bulge or 0.0),
            "is_exterior": bool(True if env.is_exterior is None else env.is_exterior),
        })]

    if op == "add_opening":
        okind = env.opening_kind if env.opening_kind in ("door", "window", "opening") else "door"
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_opening",
            "entity_id": env.entity_id,
            "layer": layer or ("A-DOOR" if okind == "door" else "A-GLAZ"),
            "sheet_id": sheet_id,
            "host_wall_id": env.host_wall_id or "",
            "opening_kind": okind,
            "offset_m": float(env.offset_m or 0.0),
            "width_m": float(env.width_m or (0.9 if okind == "door" else 1.5)),
            "height_m": float(env.height_m or (2.1 if okind == "door" else 1.2)),
            "tag": env.text or "",
        })]

    if op == "move_entities":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "move_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
            "dx": float(env.dx or 0.0),
            "dy": float(env.dy or 0.0),
        })]

    if op == "stretch_entities":
        payload_st: dict[str, Any] = {
            "op": "stretch_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
            "dx": float(env.dx or 0.0),
            "dy": float(env.dy or 0.0),
            "endpoint_mode": env.endpoint_mode or "inside_window",
        }
        if env.window_min is not None:
            payload_st["window_min"] = env.window_min
        if env.window_max is not None:
            payload_st["window_max"] = env.window_max
        return [_COMMAND_OP_ADAPTER.validate_python(payload_st)]

    if op == "rotate_entities":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "rotate_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
            "pivot": (float(env.cx or 0.0), float(env.cy or 0.0)),
            "angle_deg": float(env.angle_deg or 0.0),
        })]

    if op == "scale_entities":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "scale_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
            "pivot": (float(env.cx or 0.0), float(env.cy or 0.0)),
            "factor": float(env.factor or 1.0),
        })]

    if op == "mirror_entities":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "mirror_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
            "axis_p1": (float(env.x1 or 0.0), float(env.y1 or 0.0)),
            "axis_p2": (float(env.x2 or 1.0), float(env.y2 or 0.0)),
        })]

    if op == "offset_entity":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "offset_entity",
            "entity_id": env.entity_id or "",
            "distance_m": float(env.distance_m or 0.2),
            "side_point": (float(env.x1 or 0.0), float(env.y1 or 0.0)),
        })]

    if op == "fillet_entities":
        eids = list(env.entity_ids or [])
        if len(eids) < 2:
            raise ValueError("fillet_entities envelope requires 2 entity_ids.")
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "fillet_entities",
            "entity_id_a": eids[0],
            "entity_id_b": eids[1],
            "radius_m": float(env.radius_m or 0.0),
        })]

    if op == "delete_entities":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "delete_entities",
            "entity_ids": list(env.entity_ids or ([env.entity_id] if env.entity_id else [])),
        })]

    if op == "add_constraint":
        return [_COMMAND_OP_ADAPTER.validate_python({
            "op": "add_constraint",
            "constraint": {
                "constraint_id": env.entity_id or new_entity_id("con"),
                "kind": env.constraint_kind or "horizontal",
                "entity_ids": list(env.entity_ids or []),
                "target_value": env.target_value,
            },
        })]

    if op == "solve_constraints":
        return [_COMMAND_OP_ADAPTER.validate_python({"op": "solve_constraints"})]

    raise ValueError(f"Unsupported CadToolOpEnvelope op: {op!r}")


class CadCommandDispatcher:
    """Deterministic atomic command executor with exact inverse OperationPatch generation."""

    def dispatch(
        self,
        doc: CadDocumentV1,
        ops: Sequence[CadCommandOp | CadToolOpEnvelope | dict[str, Any]],
        *,
        recompute_associativity: bool = True,
        refresh_topology: bool = False,
    ) -> DispatchResult:
        next_doc = doc.model_copy(deep=True)
        before_entities = {e.entity_id: e.model_dump() for e in next_doc.entities}
        before_walls = {w.entity_id: w.model_dump() for w in next_doc.walls}
        before_openings = {o.entity_id: o.model_dump() for o in next_doc.openings}
        before_rooms = [r.model_dump() for r in next_doc.rooms]
        before_constraints = {c.constraint_id: c.model_dump() for c in next_doc.constraints}
        before_layers = {ly.id: ly.model_dump() for ly in next_doc.layers}

        allocator = HandleAllocator.from_document(next_doc)
        parsed_ops: list[CadCommandOp] = []
        for raw_op in ops:
            if isinstance(raw_op, CadToolOpEnvelope):
                parsed_ops.extend(envelope_to_command_ops(raw_op))
            elif isinstance(raw_op, dict):
                if "op" in raw_op:
                    try:
                        parsed_ops.append(_COMMAND_OP_ADAPTER.validate_python(raw_op))
                    except Exception:
                        parsed_ops.extend(envelope_to_command_ops(raw_op))
                else:
                    raise ValueError("Command dict missing 'op' discriminator.")
            else:
                parsed_ops.append(raw_op)

        # Expand any parse_command_line ops inline
        flat_ops: list[CadCommandOp] = []
        last_pt = (0.0, 0.0)
        for item in parsed_ops:
            if item.op == "parse_command_line":
                res = parse_command_line(
                    item.command_line,
                    last_point=last_pt,
                    active_sheet_id=next_doc.active_sheet_id,
                )
                last_pt = res["last_point"]
                flat_ops.extend(res["ops"])
            else:
                flat_ops.append(item)

        dirty_ids: set[str] = set()
        created_ids: list[str] = []
        modified_ids: list[str] = []
        deleted_ids: list[str] = []
        constraint_res: ConstraintSolveResult | None = None
        walls_touched = False

        def _find_ent(eid: str) -> tuple[str, int, Any] | None:
            for idx, e in enumerate(next_doc.entities):
                if e.entity_id == eid:
                    return "entity", idx, e
            for idx, w in enumerate(next_doc.walls):
                if w.entity_id == eid:
                    return "wall", idx, w
            for idx, op_item in enumerate(next_doc.openings):
                if op_item.entity_id == eid:
                    return "opening", idx, op_item
            return None

        def _existing_entity_ids() -> set[str]:
            ids: set[str] = {e.entity_id for e in next_doc.entities}
            ids.update(w.entity_id for w in next_doc.walls)
            ids.update(o.entity_id for o in next_doc.openings)
            ids.update(r.entity_id for r in next_doc.rooms)
            ids.update(b.name for b in next_doc.blocks)
            return ids

        def _register_ent(ent: Any, kind_bucket: str = "entity") -> str:
            if not getattr(ent, "entity_id", None):
                ent.entity_id = new_entity_id(getattr(ent, "kind", "ent"))
            if ent.entity_id in _existing_entity_ids():
                raise ValueError(f"Duplicate entity_id '{ent.entity_id}' already exists in document.")
            ent.dxf_handle = allocator.allocate(getattr(ent, "dxf_handle", None))
            if kind_bucket == "wall":
                next_doc.walls.append(ent)
            elif kind_bucket == "opening":
                next_doc.openings.append(ent)
            else:
                next_doc.entities.append(ent)
            created_ids.append(ent.entity_id)
            dirty_ids.add(ent.entity_id)
            return ent.entity_id

        for cmd in flat_ops:
            op_name = cmd.op
            if op_name == "add_line":
                ent = Line2D(
                    entity_id=cmd.entity_id or new_entity_id("line"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    start=cmd.start,
                    end=cmd.end,
                )
                _register_ent(ent)
            elif op_name == "add_polyline":
                ent = Polyline2D(
                    entity_id=cmd.entity_id or new_entity_id("pline"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    vertices=deepcopy(cmd.vertices),
                    closed=cmd.closed,
                )
                _register_ent(ent)
            elif op_name == "add_arc":
                ent = Arc2D(
                    entity_id=cmd.entity_id or new_entity_id("arc"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    center=cmd.center,
                    radius_m=cmd.radius_m,
                    start_deg=cmd.start_deg,
                    end_deg=cmd.end_deg,
                )
                _register_ent(ent)
            elif op_name == "add_circle":
                ent = Circle2D(
                    entity_id=cmd.entity_id or new_entity_id("cir"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    center=cmd.center,
                    radius_m=cmd.radius_m,
                )
                _register_ent(ent)
            elif op_name == "add_ellipse":
                ent = Ellipse2D(
                    entity_id=cmd.entity_id or new_entity_id("ell"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    center=cmd.center,
                    major_axis=cmd.major_axis,
                    ratio=cmd.ratio,
                    start_param=cmd.start_param,
                    end_param=cmd.end_param,
                )
                _register_ent(ent)
            elif op_name == "add_bspline":
                ent = BSpline2D(
                    entity_id=cmd.entity_id or new_entity_id("spl"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    control_points=list(cmd.control_points),
                    degree=cmd.degree,
                )
                _register_ent(ent)
            elif op_name == "add_hatch":
                ent = Hatch2D(
                    entity_id=cmd.entity_id or new_entity_id("hatch"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    pattern=cmd.pattern,
                    scale=cmd.scale,
                    angle_deg=cmd.angle_deg,
                    outer_loop=list(cmd.outer_loop),
                    islands=[list(isl) for isl in cmd.islands],
                )
                _register_ent(ent)
            elif op_name == "add_text":
                cls_txt = MText2D if cmd.multiline else Text2D
                ent = cls_txt(
                    entity_id=cmd.entity_id or new_entity_id("txt"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    position=cmd.position,
                    text=cmd.text,
                    height_m=cmd.height_m,
                    rotation_deg=cmd.rotation_deg,
                    annotative_scales=list(cmd.annotative_scales),
                )
                _register_ent(ent)
            elif op_name == "add_block_insert":
                ent = BlockInsert(
                    entity_id=cmd.entity_id or new_entity_id("blk"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    block_name=cmd.block_name,
                    insert=cmd.insert,
                    scale_x=cmd.scale_x,
                    scale_y=cmd.scale_y,
                    rotation_deg=cmd.rotation_deg,
                    attributes=dict(cmd.attributes),
                )
                _register_ent(ent)
            elif op_name == "add_dimension":
                ent = Dimension2D(
                    entity_id=cmd.entity_id or new_entity_id("dim"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    dim_kind=cmd.dim_kind,
                    p1=cmd.p1,
                    p2=cmd.p2,
                    p3=cmd.p3,
                    offset_m=cmd.offset_m,
                    arrow_style=cmd.arrow_style,
                    override_text=cmd.override_text,
                    associated_entity_ids=list(cmd.associated_entity_ids),
                )
                val, lbl = compute_dimension_measurement(ent)
                ent.measured_value = round(val, 6)
                ent.label_text = lbl
                _register_ent(ent)
            elif op_name == "add_leader":
                ent = Leader2D(
                    entity_id=cmd.entity_id or new_entity_id("ldr"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    points=list(cmd.points),
                    text=cmd.text,
                )
                _register_ent(ent)
            elif op_name == "add_revision_cloud":
                ent = RevisionCloud2D(
                    entity_id=cmd.entity_id or new_entity_id("rev"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    vertices=list(cmd.vertices),
                    arc_chord_m=cmd.arc_chord_m,
                    revision_tag=cmd.revision_tag,
                )
                _register_ent(ent)
            elif op_name == "add_detail_callout":
                ent = DetailCallout2D(
                    entity_id=cmd.entity_id or new_entity_id("det"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    center=cmd.center,
                    radius_m=cmd.radius_m,
                    callout_id=cmd.callout_id,
                    target_sheet_id=cmd.target_sheet_id,
                    target_scale=cmd.target_scale,
                )
                _register_ent(ent)
            elif op_name == "add_section_cut_marker":
                ent = SectionCutMarker2D(
                    entity_id=cmd.entity_id or new_entity_id("sec"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    start=cmd.start,
                    end=cmd.end,
                    section_label=cmd.section_label,
                    view_direction=cmd.view_direction,
                    path_points=list(cmd.path_points),
                    is_curved=bool(cmd.is_curved),
                    pitch_deg=float(cmd.pitch_deg),
                    azimuth_deg=cmd.azimuth_deg,
                    flipped=bool(cmd.flipped),
                    cut_depth_m=float(cmd.cut_depth_m),
                )
                _register_ent(ent)
            elif op_name == "add_wall":
                w = Wall2D(
                    entity_id=cmd.entity_id or new_entity_id("wall"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    storey_index=cmd.storey_index,
                    storey_id=f"storey-{cmd.storey_index}",
                    start=cmd.start,
                    end=cmd.end,
                    thickness_m=cmd.thickness_m,
                    height_m=cmd.height_m,
                    bulge=cmd.bulge,
                    is_exterior=cmd.is_exterior,
                    assembly_id=cmd.assembly_id,
                    wall_layers=deepcopy(cmd.wall_layers),
                )
                _register_ent(w, kind_bucket="wall")
                walls_touched = True
            elif op_name == "add_opening":
                if not any(w.entity_id == cmd.host_wall_id for w in next_doc.walls):
                    raise ValueError(f"Opening references missing host_wall_id '{cmd.host_wall_id}'.")
                op_ent = Opening2D(
                    entity_id=cmd.entity_id or new_entity_id("op"),
                    layer=cmd.layer,
                    sheet_id=cmd.sheet_id or next_doc.active_sheet_id,
                    host_wall_id=cmd.host_wall_id,
                    opening_kind=cmd.opening_kind,
                    offset_m=cmd.offset_m,
                    width_m=cmd.width_m,
                    height_m=cmd.height_m,
                    sill_height_m=cmd.sill_height_m,
                    swing_side=cmd.swing_side,
                    swing_inward=cmd.swing_inward,
                    accessible=cmd.accessible,
                    is_exit=cmd.is_exit,
                    tag=cmd.tag,
                )
                _register_ent(op_ent, kind_bucket="opening")
                walls_touched = True
            elif op_name in ("move_entities", "stretch_entities", "rotate_entities", "scale_entities", "mirror_entities"):
                id_set = set(cmd.entity_ids)

                def _transform_opening(op_item: Opening2D, mode_name: str, command: Any) -> Opening2D:
                    nxt_op = op_item.model_copy(deep=True)
                    host = next((w for w in next_doc.walls if w.entity_id == nxt_op.host_wall_id), None)
                    host_also_selected = nxt_op.host_wall_id in id_set
                    if host is None:
                        return nxt_op
                    wall_len = max(1e-6, math.hypot(host.end[0] - host.start[0], host.end[1] - host.start[1]))
                    half_w = 0.5 * nxt_op.width_m

                    if host_also_selected:
                        if mode_name == "scale_entities":
                            f = float(command.factor)
                            nxt_op.width_m = max(0.1, nxt_op.width_m * f)
                            nxt_op.offset_m = nxt_op.offset_m * f
                            half_w = 0.5 * nxt_op.width_m
                        elif mode_name == "mirror_entities":
                            nxt_op.swing_side = "right" if nxt_op.swing_side == "left" else "left"
                    else:
                        pt_world, (ux, uy), _ = _wall_point_and_tangent(host, nxt_op.offset_m, nxt_op.offset_reference)
                        if mode_name == "move_entities":
                            new_pt = (pt_world[0] + float(command.dx), pt_world[1] + float(command.dy))
                        elif mode_name == "stretch_entities":
                            wmin, wmax = command.window_min, command.window_max
                            ep_mode = str(command.endpoint_mode or "inside_window")
                            move_pt = ep_mode == "all" or (
                                wmin is None or wmax is None
                            ) or (
                                min(wmin[0], wmax[0]) - 1e-6 <= pt_world[0] <= max(wmin[0], wmax[0]) + 1e-6
                                and min(wmin[1], wmax[1]) - 1e-6 <= pt_world[1] <= max(wmin[1], wmax[1]) + 1e-6
                            )
                            new_pt = (pt_world[0] + float(command.dx), pt_world[1] + float(command.dy)) if move_pt else pt_world
                        elif mode_name == "rotate_entities":
                            rad = math.radians(float(command.angle_deg))
                            c, s = math.cos(rad), math.sin(rad)
                            rx, ry = pt_world[0] - float(command.pivot[0]), pt_world[1] - float(command.pivot[1])
                            new_pt = (float(command.pivot[0]) + rx * c - ry * s, float(command.pivot[1]) + rx * s + ry * c)
                        elif mode_name == "scale_entities":
                            f = float(command.factor)
                            new_pt = (
                                float(command.pivot[0]) + (pt_world[0] - float(command.pivot[0])) * f,
                                float(command.pivot[1]) + (pt_world[1] - float(command.pivot[1])) * f,
                            )
                            nxt_op.width_m = max(0.1, nxt_op.width_m * f)
                            half_w = 0.5 * nxt_op.width_m
                        else:
                            p1, p2 = command.axis_p1, command.axis_p2
                            adx, ady = float(p2[0] - p1[0]), float(p2[1] - p1[1])
                            l2 = adx * adx + ady * ady
                            if l2 > 1e-15:
                                aux, auy = adx / math.sqrt(l2), ady / math.sqrt(l2)
                                proj = (pt_world[0] - p1[0]) * aux + (pt_world[1] - p1[1]) * auy
                                fx, fy = p1[0] + proj * aux, p1[1] + proj * auy
                                new_pt = (2.0 * fx - pt_world[0], 2.0 * fy - pt_world[1])
                            else:
                                new_pt = pt_world
                            nxt_op.swing_side = "right" if nxt_op.swing_side == "left" else "left"

                        # Project new_pt back onto host wall centerline
                        wx, wy = host.end[0] - host.start[0], host.end[1] - host.start[1]
                        w_len = max(1e-9, math.hypot(wx, wy))
                        wux, wuy = wx / w_len, wy / w_len
                        dist_from_start = (new_pt[0] - host.start[0]) * wux + (new_pt[1] - host.start[1]) * wuy
                        if nxt_op.offset_reference == "start":
                            nxt_op.offset_m = round(dist_from_start, 6)
                        else:
                            nxt_op.offset_m = round(dist_from_start - 0.5 * w_len, 6)

                    # Clamp inside host wall span if wall is wide enough
                    if wall_len >= nxt_op.width_m:
                        if nxt_op.offset_reference == "start":
                            nxt_op.offset_m = max(half_w, min(wall_len - half_w, nxt_op.offset_m))
                        else:
                            max_off = max(0.0, 0.5 * wall_len - half_w)
                            nxt_op.offset_m = max(-max_off, min(max_off, nxt_op.offset_m))
                    return nxt_op

                for eid in cmd.entity_ids:
                    found = _find_ent(eid)
                    if found is None:
                        continue
                    bucket, idx, ent = found
                    if bucket == "opening":
                        transformed = _transform_opening(ent, op_name, cmd)
                        if op_name == "mirror_entities" and cmd.keep_original:
                            transformed.entity_id = new_entity_id("op")
                            transformed.dxf_handle = None
                            _register_ent(transformed, kind_bucket="opening")
                            walls_touched = True
                            continue
                        next_doc.openings[idx] = transformed
                        walls_touched = True
                        modified_ids.append(eid)
                        dirty_ids.add(eid)
                        continue

                    if op_name == "move_entities":
                        transformed = translate_entity(ent, cmd.dx, cmd.dy)
                    elif op_name == "stretch_entities":
                        transformed = stretch_entity(
                            ent,
                            cmd.dx,
                            cmd.dy,
                            window_min=cmd.window_min,
                            window_max=cmd.window_max,
                            endpoint_mode=cmd.endpoint_mode,
                        )
                    elif op_name == "rotate_entities":
                        transformed = rotate_entity(ent, cmd.pivot, cmd.angle_deg)
                    elif op_name == "scale_entities":
                        transformed = scale_entity(ent, cmd.pivot, cmd.factor)
                    else:
                        transformed = mirror_entity(ent, cmd.axis_p1, cmd.axis_p2)
                        if cmd.keep_original:
                            transformed.entity_id = new_entity_id(getattr(ent, "kind", "ent"))
                            transformed.dxf_handle = None
                            _register_ent(transformed, kind_bucket=bucket)
                            if bucket == "wall":
                                walls_touched = True
                            continue
                    if bucket == "wall":
                        next_doc.walls[idx] = transformed
                        walls_touched = True
                        for op_item in next_doc.openings:
                            if op_item.host_wall_id == eid:
                                dirty_ids.add(op_item.entity_id)
                    elif bucket == "entity":
                        next_doc.entities[idx] = transformed
                    modified_ids.append(eid)
                    dirty_ids.add(eid)
            elif op_name == "copy_entities":
                for eid in cmd.entity_ids:
                    found = _find_ent(eid)
                    if found is None:
                        continue
                    bucket, _, ent = found
                    if bucket == "opening":
                        cloned = ent.model_copy(deep=True)
                        cloned.entity_id = new_entity_id("op")
                        cloned.dxf_handle = None
                        _register_ent(cloned, kind_bucket="opening")
                        walls_touched = True
                        continue
                    cloned = translate_entity(ent, cmd.dx, cmd.dy)
                    cloned.entity_id = new_entity_id(getattr(ent, "kind", "ent"))
                    cloned.dxf_handle = None
                    _register_ent(cloned, kind_bucket=bucket)
                    if bucket == "wall":
                        walls_touched = True
            elif op_name == "array_entities":
                sources = []
                for eid in cmd.entity_ids:
                    found = _find_ent(eid)
                    if found is not None and found[0] in ("entity", "wall"):
                        sources.append((found[0], found[2]))
                raw_ents = [s[1] for s in sources]
                if cmd.array_kind == "rectangular":
                    clones = rectangular_array(raw_ents, cmd.rows, cmd.cols, cmd.row_spacing_m, cmd.col_spacing_m)
                else:
                    clones = polar_array(raw_ents, cmd.center, cmd.count, cmd.total_angle_deg)
                for c in clones:
                    _register_ent(c, kind_bucket="wall" if isinstance(c, Wall2D) else "entity")
                    if isinstance(c, Wall2D):
                        walls_touched = True
            elif op_name == "offset_entity":
                found = _find_ent(cmd.entity_id)
                if found is not None:
                    _, _, ent = found
                    if isinstance(ent, Line2D):
                        pts = offset_polyline([ent.start, ent.end], cmd.distance_m, side_point=cmd.side_point)
                        new_ent = Line2D(entity_id=new_entity_id("line"), layer=ent.layer, sheet_id=ent.sheet_id, start=pts[0], end=pts[1])
                        _register_ent(new_ent)
                    elif isinstance(ent, Polyline2D):
                        pts = offset_polyline(tessellate_polyline(ent.vertices, closed=ent.closed), cmd.distance_m, side_point=cmd.side_point, closed=ent.closed)
                        verts = [PolyVertex2D(x=p[0], y=p[1]) for p in pts]
                        new_ent = Polyline2D(entity_id=new_entity_id("pline"), layer=ent.layer, sheet_id=ent.sheet_id, vertices=verts, closed=ent.closed)
                        _register_ent(new_ent)
                    elif isinstance(ent, Circle2D):
                        dc = math.hypot(cmd.side_point[0] - ent.center[0], cmd.side_point[1] - ent.center[1])
                        new_r = max(1e-4, ent.radius_m + (-cmd.distance_m if dc < ent.radius_m else cmd.distance_m))
                        new_ent = Circle2D(entity_id=new_entity_id("cir"), layer=ent.layer, sheet_id=ent.sheet_id, center=ent.center, radius_m=new_r)
                        _register_ent(new_ent)
            elif op_name == "fillet_entities":
                fa = _find_ent(cmd.entity_id_a)
                fb = _find_ent(cmd.entity_id_b)
                if fa is not None and fb is not None and isinstance(fa[2], Line2D) and isinstance(fb[2], Line2D):
                    la_new, lb_new, arc_new = fillet_lines(fa[2], fb[2], cmd.radius_m)
                    next_doc.entities[fa[1]] = la_new
                    next_doc.entities[fb[1]] = lb_new
                    modified_ids.extend([la_new.entity_id, lb_new.entity_id])
                    dirty_ids.update([la_new.entity_id, lb_new.entity_id])
                    if arc_new is not None:
                        _register_ent(arc_new)
            elif op_name == "chamfer_entities":
                fa = _find_ent(cmd.entity_id_a)
                fb = _find_ent(cmd.entity_id_b)
                if fa is not None and fb is not None and isinstance(fa[2], Line2D) and isinstance(fb[2], Line2D):
                    la_new, lb_new, ch_new = chamfer_lines(fa[2], fb[2], cmd.distance_a, cmd.distance_b)
                    next_doc.entities[fa[1]] = la_new
                    next_doc.entities[fb[1]] = lb_new
                    modified_ids.extend([la_new.entity_id, lb_new.entity_id])
                    dirty_ids.update([la_new.entity_id, lb_new.entity_id])
                    _register_ent(ch_new)
            elif op_name == "trim_entity":
                ft = _find_ent(cmd.target_id)
                if ft is not None and ft[0] == "entity":
                    cutters = [f[2] for cid in cmd.cutting_ids if (f := _find_ent(cid)) is not None]
                    pieces = trim_entity_split(ft[2], cutters, cmd.pick_point)
                    if pieces:
                        next_doc.entities[ft[1]] = pieces[0]
                        modified_ids.append(pieces[0].entity_id)
                        dirty_ids.add(pieces[0].entity_id)
                        for extra_piece in pieces[1:]:
                            _register_ent(extra_piece)
            elif op_name == "extend_entity":
                ft = _find_ent(cmd.target_id)
                if ft is not None and ft[0] == "entity":
                    bounds = [f[2] for bid in cmd.boundary_ids if (f := _find_ent(bid)) is not None]
                    extended = extend_entity(ft[2], bounds, cmd.pick_point)
                    next_doc.entities[ft[1]] = extended
                    modified_ids.append(extended.entity_id)
                    dirty_ids.add(extended.entity_id)
            elif op_name == "delete_entities":
                del_set = set(cmd.entity_ids)
                next_doc.entities = [e for e in next_doc.entities if e.entity_id not in del_set]
                old_wall_count = len(next_doc.walls)
                old_op_count = len(next_doc.openings)
                next_doc.walls = [w for w in next_doc.walls if w.entity_id not in del_set]
                # Cascade remove openings hosted on deleted walls
                remaining_wall_ids = {w.entity_id for w in next_doc.walls}
                next_doc.openings = [
                    o for o in next_doc.openings if o.entity_id not in del_set and o.host_wall_id in remaining_wall_ids
                ]
                if len(next_doc.walls) != old_wall_count or len(next_doc.openings) != old_op_count:
                    walls_touched = True
                deleted_ids.extend(sorted(del_set))
                dirty_ids.update(del_set)
            elif op_name == "add_constraint":
                next_doc.constraints.append(cmd.constraint.model_copy(deep=True))
            elif op_name == "solve_constraints":
                constraint_res = solve_constraints(next_doc)
                dirty_ids.update(constraint_res.updated_entity_ids)
                modified_ids.extend(constraint_res.updated_entity_ids)
            elif op_name == "set_layer":
                existing_ly = next((ly for ly in next_doc.layers if ly.id == cmd.layer_id), None)
                if existing_ly is None:
                    next_doc.layers.append(
                        LayerDef(
                            id=cmd.layer_id,
                            name=cmd.name or cmd.layer_id,
                            color_hex=cmd.color_hex or "#0f172a",
                            lineweight_mm=cmd.lineweight_mm or 0.25,
                            frozen=bool(cmd.frozen) if cmd.frozen is not None else False,
                            locked=bool(cmd.locked) if cmd.locked is not None else False,
                        )
                    )
                else:
                    if cmd.name is not None:
                        existing_ly.name = cmd.name
                    if cmd.color_hex is not None:
                        existing_ly.color_hex = cmd.color_hex
                    if cmd.lineweight_mm is not None:
                        existing_ly.lineweight_mm = cmd.lineweight_mm
                    if cmd.frozen is not None:
                        existing_ly.frozen = cmd.frozen
                    if cmd.locked is not None:
                        existing_ly.locked = cmd.locked

        if refresh_topology and walls_touched:
            evaluate_document_topology(next_doc)
            for rm in next_doc.rooms:
                dirty_ids.add(rm.entity_id)
                dirty_ids.add(rm.room_id)

        assoc_updated: list[str] = []
        if recompute_associativity and dirty_ids:
            assoc_updated = recompute_dependents(next_doc, dirty_ids)

        # Enforce finite float64 invariants across resulting document
        _validate_finite_nested(next_doc.model_dump(), "CadDocumentV1")

        # Build exact forward & inverse OperationPatch
        after_entities = {e.entity_id: e.model_dump() for e in next_doc.entities}
        after_walls = {w.entity_id: w.model_dump() for w in next_doc.walls}
        after_openings = {o.entity_id: o.model_dump() for o in next_doc.openings}
        after_rooms = [r.model_dump() for r in next_doc.rooms]
        after_constraints = {c.constraint_id: c.model_dump() for c in next_doc.constraints}
        after_layers = {ly.id: ly.model_dump() for ly in next_doc.layers}

        def _diff_maps(before_m: dict[str, dict], after_m: dict[str, dict]) -> tuple[list, list, list, list]:
            added = [after_m[k] for k in after_m if k not in before_m]
            removed = [before_m[k] for k in before_m if k not in after_m]
            upd_fwd = [after_m[k] for k in after_m if k in before_m and after_m[k] != before_m[k]]
            upd_inv = [before_m[k] for k in after_m if k in before_m and after_m[k] != before_m[k]]
            return added, removed, upd_fwd, upd_inv

        ent_add, ent_rem, ent_ufwd, ent_uinv = _diff_maps(before_entities, after_entities)
        wal_add, wal_rem, wal_ufwd, wal_uinv = _diff_maps(before_walls, after_walls)
        opn_add, opn_rem, opn_ufwd, opn_uinv = _diff_maps(before_openings, after_openings)
        con_add, con_rem, _, _ = _diff_maps(before_constraints, after_constraints)
        lay_add, lay_rem, lay_ufwd, lay_uinv = _diff_maps(before_layers, after_layers)

        rooms_changed = before_rooms != after_rooms

        forward_patch = OperationPatch(
            added_entities=ent_add,
            removed_entities=ent_rem,
            updated_entities=ent_ufwd,
            added_walls=wal_add,
            removed_walls=wal_rem,
            updated_walls=wal_ufwd,
            added_openings=opn_add,
            removed_openings=opn_rem,
            updated_openings=opn_ufwd,
            rooms_before=before_rooms if rooms_changed else None,
            rooms_after=after_rooms if rooms_changed else None,
            added_constraints=con_add,
            removed_constraints=con_rem,
            added_layers=lay_add,
            removed_layers=lay_rem,
            updated_layers=lay_ufwd,
        )
        inverse_patch = OperationPatch(
            added_entities=ent_rem,
            removed_entities=ent_add,
            updated_entities=ent_uinv,
            added_walls=wal_rem,
            removed_walls=wal_add,
            updated_walls=wal_uinv,
            added_openings=opn_rem,
            removed_openings=opn_add,
            updated_openings=opn_uinv,
            rooms_before=after_rooms if rooms_changed else None,
            rooms_after=before_rooms if rooms_changed else None,
            added_constraints=con_rem,
            removed_constraints=con_add,
            added_layers=lay_rem,
            removed_layers=lay_add,
            updated_layers=lay_uinv,
        )

        return DispatchResult(
            document=next_doc,
            applied_count=len(flat_ops),
            created_ids=created_ids,
            modified_ids=sorted(set(modified_ids)),
            deleted_ids=deleted_ids,
            associative_updated_ids=assoc_updated,
            constraint_result=constraint_res,
            forward_patch=forward_patch,
            inverse_patch=inverse_patch,
        )

    def apply_patch(self, doc: CadDocumentV1, patch: OperationPatch | dict[str, Any]) -> CadDocumentV1:
        """Apply an OperationPatch (e.g. inverse_patch for undo or forward_patch for redo)."""
        p = patch if isinstance(patch, OperationPatch) else OperationPatch.model_validate(patch)
        next_doc = doc.model_copy(deep=True)

        rem_ent_ids = {item["entity_id"] for item in p.removed_entities}
        next_doc.entities = [e for e in next_doc.entities if e.entity_id not in rem_ent_ids]
        upd_ent_map = {item["entity_id"]: _ENTITY_ADAPTER.validate_python(item) for item in p.updated_entities}
        next_doc.entities = [upd_ent_map.get(e.entity_id, e) for e in next_doc.entities]
        existing_ent_ids = {e.entity_id for e in next_doc.entities}
        for item in p.added_entities:
            if item["entity_id"] not in existing_ent_ids:
                next_doc.entities.append(_ENTITY_ADAPTER.validate_python(item))

        rem_wall_ids = {item["entity_id"] for item in p.removed_walls}
        next_doc.walls = [w for w in next_doc.walls if w.entity_id not in rem_wall_ids]
        upd_wall_map = {item["entity_id"]: Wall2D.model_validate(item) for item in p.updated_walls}
        next_doc.walls = [upd_wall_map.get(w.entity_id, w) for w in next_doc.walls]
        existing_wall_ids = {w.entity_id for w in next_doc.walls}
        for item in p.added_walls:
            if item["entity_id"] not in existing_wall_ids:
                next_doc.walls.append(Wall2D.model_validate(item))

        rem_op_ids = {item["entity_id"] for item in p.removed_openings}
        next_doc.openings = [o for o in next_doc.openings if o.entity_id not in rem_op_ids]
        upd_op_map = {item["entity_id"]: Opening2D.model_validate(item) for item in p.updated_openings}
        next_doc.openings = [upd_op_map.get(o.entity_id, o) for o in next_doc.openings]
        existing_op_ids = {o.entity_id for o in next_doc.openings}
        for item in p.added_openings:
            if item["entity_id"] not in existing_op_ids:
                next_doc.openings.append(Opening2D.model_validate(item))

        if p.rooms_after is not None:
            next_doc.rooms = [RoomZone2D.model_validate(r) for r in p.rooms_after]

        rem_con_ids = {item["constraint_id"] for item in p.removed_constraints}
        next_doc.constraints = [c for c in next_doc.constraints if c.constraint_id not in rem_con_ids]
        existing_con_ids = {c.constraint_id for c in next_doc.constraints}
        for item in p.added_constraints:
            if item["constraint_id"] not in existing_con_ids:
                next_doc.constraints.append(CadConstraint.model_validate(item))

        rem_lay_ids = {item["id"] for item in p.removed_layers}
        next_doc.layers = [ly for ly in next_doc.layers if ly.id not in rem_lay_ids]
        upd_lay_map = {item["id"]: LayerDef.model_validate(item) for item in p.updated_layers}
        next_doc.layers = [upd_lay_map.get(ly.id, ly) for ly in next_doc.layers]
        existing_lay_ids = {ly.id for ly in next_doc.layers}
        for item in p.added_layers:
            if item["id"] not in existing_lay_ids:
                next_doc.layers.append(LayerDef.model_validate(item))

        return next_doc
