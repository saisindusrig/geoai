"""Directed dependency DAG for associative dimensions, hatches, and room/opening tags."""

from __future__ import annotations

from collections import deque
import math
from typing import Any

from shapely.geometry import Polygon

from app.services.cad_kernel.geometry import tessellate_polyline
from app.services.cad_kernel.models import (
    Arc2D,
    CadDocumentV1,
    Circle2D,
    Dimension2D,
    Hatch2D,
    Line2D,
    MText2D,
    Opening2D,
    Point2D,
    Polyline2D,
    RoomZone2D,
    Text2D,
    Wall2D,
)
from app.services.cad_kernel.topology import _wall_point_and_tangent


class AssociativityGraph:
    """Directed acyclic dependency graph mapping host IDs -> dependent entity IDs."""

    def __init__(self, doc: CadDocumentV1) -> None:
        self.edges: dict[str, set[str]] = {}
        self._build(doc)

    def _add_edge(self, host_id: str, dep_id: str) -> None:
        if host_id and dep_id and host_id != dep_id:
            self.edges.setdefault(host_id, set()).add(dep_id)

    def _build(self, doc: CadDocumentV1) -> None:
        for op in doc.openings:
            self._add_edge(op.host_wall_id, op.entity_id)
        for rm in doc.rooms:
            for wid in rm.wall_ids:
                self._add_edge(wid, rm.entity_id)
                self._add_edge(wid, rm.room_id)
        for ent in doc.entities:
            if isinstance(ent, (Dimension2D, Hatch2D)):
                for hid in ent.associated_entity_ids:
                    self._add_edge(hid, ent.entity_id)
            elif isinstance(ent, (Text2D, MText2D)):
                rm_ref = ent.xdata.get("room_tag_for")
                if isinstance(rm_ref, str) and rm_ref:
                    self._add_edge(rm_ref, ent.entity_id)
                op_ref = ent.xdata.get("opening_tag_for")
                if isinstance(op_ref, str) and op_ref:
                    self._add_edge(op_ref, ent.entity_id)

    def dependents_of(self, seed_ids: set[str]) -> list[str]:
        """Return BFS-ordered dependent entity IDs affected by seed_ids (cycle-safe)."""
        visited: set[str] = set()
        order: list[str] = []
        queue: deque[str] = deque(sorted(seed_ids))
        while queue:
            cur = queue.popleft()
            for dep in sorted(self.edges.get(cur, set())):
                if dep not in visited:
                    visited.add(dep)
                    order.append(dep)
                    queue.append(dep)
        return order


def compute_dimension_measurement(dim: Dimension2D) -> tuple[float, str]:
    """Compute exact SI measurement and formatted label for Dimension2D."""
    if dim.dim_kind == "aligned":
        val = math.hypot(dim.p2[0] - dim.p1[0], dim.p2[1] - dim.p1[1])
        lbl = dim.override_text if dim.override_text is not None else f"{val:.2f} m"
        return val, lbl
    if dim.dim_kind == "linear":
        dx = abs(dim.p2[0] - dim.p1[0])
        dy = abs(dim.p2[1] - dim.p1[1])
        val = dx if dx >= dy else dy
        lbl = dim.override_text if dim.override_text is not None else f"{val:.2f} m"
        return val, lbl
    if dim.dim_kind == "angular":
        if dim.p3 is None:
            return 0.0, dim.override_text or "0.0 deg"
        v1x, v1y = dim.p1[0] - dim.p2[0], dim.p1[1] - dim.p2[1]
        v2x, v2y = dim.p3[0] - dim.p2[0], dim.p3[1] - dim.p2[1]
        n1 = max(1e-12, math.hypot(v1x, v1y))
        n2 = max(1e-12, math.hypot(v2x, v2y))
        cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (n1 * n2)))
        deg = math.degrees(math.acos(cos_a))
        lbl = dim.override_text if dim.override_text is not None else f"{deg:.1f} deg"
        return deg, lbl
    if dim.dim_kind == "radial":
        val = math.hypot(dim.p2[0] - dim.p1[0], dim.p2[1] - dim.p1[1])
        lbl = dim.override_text if dim.override_text is not None else f"R{val:.2f} m"
        return val, lbl
    # diameter
    val = 2.0 * math.hypot(dim.p2[0] - dim.p1[0], dim.p2[1] - dim.p1[1])
    lbl = dim.override_text if dim.override_text is not None else f"D{val:.2f} m"
    return val, lbl


def recompute_dependents(
    doc: CadDocumentV1,
    dirty_ids: set[str] | None = None,
) -> list[str]:
    """Recompute associative dimensions, hatches, and tags when host geometry changes."""
    by_id: dict[str, Any] = {}
    for ent in doc.entities:
        by_id[ent.entity_id] = ent
    for w in doc.walls:
        by_id[w.entity_id] = w
    for op in doc.openings:
        by_id[op.entity_id] = op
    room_by_key: dict[str, RoomZone2D] = {}
    for rm in doc.rooms:
        by_id[rm.entity_id] = rm
        room_by_key[rm.entity_id] = rm
        room_by_key[rm.room_id] = rm

    if dirty_ids is None:
        target_ids = list(by_id.keys())
    else:
        dag = AssociativityGraph(doc)
        target_ids = dag.dependents_of(dirty_ids)

    updated: list[str] = []
    for tid in target_ids:
        item = by_id.get(tid)
        if item is None:
            continue

        if isinstance(item, Dimension2D):
            hosts = [by_id[hid] for hid in item.associated_entity_ids if hid in by_id]
            if len(hosts) == 1:
                h = hosts[0]
                if isinstance(h, (Line2D, Wall2D)) and item.dim_kind in ("aligned", "linear"):
                    item.p1 = h.start
                    item.p2 = h.end
                elif isinstance(h, (Circle2D, Arc2D)) and item.dim_kind in ("radial", "diameter"):
                    item.p1 = h.center
                    item.p2 = (h.center[0] + h.radius_m, h.center[1])
            elif len(hosts) >= 2 and isinstance(hosts[0], (Line2D, Wall2D)) and isinstance(hosts[1], (Line2D, Wall2D)):
                ha, hb = hosts[0], hosts[1]
                if item.dim_kind == "angular":
                    # Find shared vertex or intersection
                    item.p1 = ha.end
                    item.p2 = ha.start
                    item.p3 = hb.end
                else:
                    item.p1 = ha.start
                    item.p2 = hb.start
            val, lbl = compute_dimension_measurement(item)
            item.measured_value = round(val, 6)
            item.label_text = lbl
            updated.append(item.entity_id)

        elif isinstance(item, Hatch2D) and item.associated_entity_ids:
            hosts = [by_id[hid] for hid in item.associated_entity_ids if hid in by_id]
            if len(hosts) == 1:
                h = hosts[0]
                if isinstance(h, Polyline2D) and len(h.vertices) >= 3:
                    pts = tessellate_polyline(h.vertices, closed=True)
                    if len(pts) >= 3:
                        item.outer_loop = pts
                        updated.append(item.entity_id)
                elif isinstance(h, RoomZone2D) and len(h.polygon_xy) >= 3:
                    item.outer_loop = list(h.polygon_xy)
                    updated.append(item.entity_id)
            elif len(hosts) >= 3 and all(isinstance(h, (Line2D, Wall2D)) for h in hosts):
                loop_pts: list[Point2D] = [hosts[0].start, hosts[0].end]
                remaining = list(hosts[1:])
                while remaining:
                    last = loop_pts[-1]
                    best_i = 0
                    best_d = float("inf")
                    flip = False
                    for idx, seg in enumerate(remaining):
                        d_s = math.hypot(seg.start[0] - last[0], seg.start[1] - last[1])
                        d_e = math.hypot(seg.end[0] - last[0], seg.end[1] - last[1])
                        if d_s < best_d:
                            best_d, best_i, flip = d_s, idx, False
                        if d_e < best_d:
                            best_d, best_i, flip = d_e, idx, True
                    nxt = remaining.pop(best_i)
                    loop_pts.append(nxt.start if flip else nxt.end)
                if len(loop_pts) >= 4 and math.hypot(loop_pts[-1][0] - loop_pts[0][0], loop_pts[-1][1] - loop_pts[0][1]) <= 0.05:
                    loop_pts.pop()
                if len(loop_pts) >= 3:
                    item.outer_loop = loop_pts
                    updated.append(item.entity_id)

        elif isinstance(item, (Text2D, MText2D)):
            rm_ref = item.xdata.get("room_tag_for")
            if isinstance(rm_ref, str) and rm_ref in room_by_key:
                rm = room_by_key[rm_ref]
                poly = Polygon(rm.polygon_xy)
                rep = poly.representative_point() if not poly.is_empty else None
                if rep is not None:
                    item.position = (float(rep.x), float(rep.y))
                item.text = f"{rm.name} ({rm.area_m2:.2f} m2)" if isinstance(item, Text2D) else f"{rm.name}\n{rm.area_m2:.2f} m2"
                updated.append(item.entity_id)
                continue
            op_ref = item.xdata.get("opening_tag_for")
            if isinstance(op_ref, str) and isinstance(by_id.get(op_ref), Opening2D):
                op = by_id[op_ref]
                host_wall = by_id.get(op.host_wall_id)
                if isinstance(host_wall, Wall2D):
                    pt, _, _ = _wall_point_and_tangent(host_wall, op.offset_m, op.offset_reference)
                    item.position = pt
                    item.text = op.tag or op.entity_id
                    updated.append(item.entity_id)

    return updated
