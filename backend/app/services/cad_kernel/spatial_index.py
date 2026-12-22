"""High-speed shapely.STRtree spatial index for point, window, and crossing queries."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.strtree import STRtree

from app.services.cad_kernel.geometry import (
    evaluate_bspline,
    tessellate_arc,
    tessellate_bulge_segment,
    tessellate_polyline,
)
from app.services.cad_kernel.models import (
    Arc2D,
    BSpline2D,
    BlockInsert,
    CadDocumentV1,
    Circle2D,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    Leader2D,
    Line2D,
    MText2D,
    Polyline2D,
    RevisionCloud2D,
    RoomZone2D,
    SectionCutMarker2D,
    Text2D,
    UnderlayRef2D,
    Wall2D,
)


def entity_to_shapely(ent: Any) -> Any | None:
    """Convert any 2D CAD entity into an exact Shapely geometry."""
    if isinstance(ent, Line2D):
        return LineString([ent.start, ent.end])
    if isinstance(ent, Wall2D):
        pts = tessellate_bulge_segment(ent.start, ent.end, ent.bulge) if abs(ent.bulge) > 1e-12 else [ent.start, ent.end]
        return LineString(pts).buffer(0.5 * ent.thickness_m, cap_style="flat")
    if isinstance(ent, SectionCutMarker2D):
        return LineString([ent.start, ent.end])
    if isinstance(ent, Polyline2D):
        pts = tessellate_polyline(ent.vertices, closed=ent.closed)
        return Polygon(pts) if ent.closed and len(pts) >= 3 else LineString(pts)
    if isinstance(ent, Arc2D):
        return LineString(tessellate_arc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg))
    if isinstance(ent, (Circle2D, DetailCallout2D)):
        return Point(ent.center).buffer(ent.radius_m)
    if isinstance(ent, Ellipse2D):
        a = math.hypot(ent.major_axis[0], ent.major_axis[1])
        b = a * ent.ratio
        ang0 = math.atan2(ent.major_axis[1], ent.major_axis[0])
        pts = []
        for i in range(33):
            t = ent.start_param + (ent.end_param - ent.start_param) * (i / 32.0)
            lx = a * math.cos(t)
            ly = b * math.sin(t)
            rx = ent.center[0] + lx * math.cos(ang0) - ly * math.sin(ang0)
            ry = ent.center[1] + lx * math.sin(ang0) + ly * math.cos(ang0)
            pts.append((rx, ry))
        return LineString(pts)
    if isinstance(ent, BSpline2D):
        return LineString(evaluate_bspline(ent.control_points, ent.degree, ent.knots, ent.weights, num_samples=32))
    if isinstance(ent, Hatch2D):
        return Polygon(ent.outer_loop, holes=ent.islands if ent.islands else None)
    if isinstance(ent, (Text2D, MText2D)):
        return Point(ent.position)
    if isinstance(ent, BlockInsert):
        return Point(ent.insert)
    if isinstance(ent, Dimension2D):
        pts = [ent.p1, ent.p2] + ([ent.p3] if ent.p3 is not None else [])
        return LineString(pts)
    if isinstance(ent, Leader2D):
        return LineString(ent.points)
    if isinstance(ent, RevisionCloud2D):
        return Polygon(ent.vertices)
    if isinstance(ent, RoomZone2D):
        return Polygon(ent.polygon_xy)
    if isinstance(ent, UnderlayRef2D):
        return Point(ent.origin_xy)
    return None


class SpatialIndex:
    """STRtree-backed spatial index supporting < 10 ms queries on 50,000+ entities."""

    def __init__(self, entity_ids: Sequence[str], geometries: Sequence[Any]) -> None:
        self._ids: list[str] = list(entity_ids)
        self._geoms: list[Any] = list(geometries)
        self._tree: STRtree | None = STRtree(self._geoms) if self._geoms else None

    @classmethod
    def from_entities(cls, items: Sequence[Any]) -> "SpatialIndex":
        ids: list[str] = []
        geoms: list[Any] = []
        line_ids: list[str] = []
        line_coords: list[tuple[tuple[float, float], tuple[float, float]]] = []

        for item in items:
            eid = getattr(item, "entity_id", None)
            if not eid:
                continue
            if isinstance(item, Line2D):
                line_ids.append(eid)
                line_coords.append((item.start, item.end))
            else:
                g = entity_to_shapely(item)
                if g is not None and not g.is_empty:
                    ids.append(eid)
                    geoms.append(g)

        if line_coords:
            arr = np.asarray(line_coords, dtype=np.float64)
            bulk_lines = shapely.linestrings(arr)
            ids.extend(line_ids)
            geoms.extend(bulk_lines.tolist())

        return cls(ids, geoms)

    @classmethod
    def from_document(cls, doc: CadDocumentV1, *, include_rooms: bool = True) -> "SpatialIndex":
        items: list[Any] = []
        items.extend(doc.entities)
        items.extend(doc.walls)
        if include_rooms:
            items.extend(doc.rooms)
        return cls.from_entities(items)

    def __len__(self) -> int:
        return len(self._ids)

    def query_point(self, x: float, y: float, tolerance_m: float = 0.1) -> list[str]:
        if self._tree is None:
            return []
        probe = Point(float(x), float(y)).buffer(max(1e-6, float(tolerance_m)))
        idxs = self._tree.query(probe, predicate="intersects")
        return [self._ids[int(i)] for i in idxs]

    def query_crossing(self, xmin: float, ymin: float, xmax: float, ymax: float) -> list[str]:
        if self._tree is None:
            return []
        rect = box(min(xmin, xmax), min(ymin, ymax), max(xmin, xmax), max(ymin, ymax))
        idxs = self._tree.query(rect, predicate="intersects")
        return [self._ids[int(i)] for i in idxs]

    def query_window(self, xmin: float, ymin: float, xmax: float, ymax: float) -> list[str]:
        if self._tree is None:
            return []
        rect = box(min(xmin, xmax), min(ymin, ymax), max(xmin, xmax), max(ymin, ymax))
        idxs = self._tree.query(rect, predicate="covers")
        return [self._ids[int(i)] for i in idxs]

    def nearest(self, x: float, y: float, max_distance_m: float | None = None) -> tuple[str, float] | None:
        if self._tree is None or not self._geoms:
            return None
        pt = Point(float(x), float(y))
        idx = int(self._tree.nearest(pt))
        dist = float(pt.distance(self._geoms[idx]))
        if max_distance_m is not None and dist > max_distance_m:
            return None
        return self._ids[idx], dist
