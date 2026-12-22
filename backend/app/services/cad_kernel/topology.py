"""Priority-based multi-layer wall topology, room flood-fill, ADA clearances, and egress pathing."""

from __future__ import annotations

import heapq
import math
from typing import Any, Sequence

from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import polygonize, unary_union

from app.services.cad_kernel.geometry import bulge_to_arc, tessellate_bulge_segment
from app.services.cad_kernel.identity import new_entity_id
from app.services.cad_kernel.models import (
    LINEAR_TOL_M,
    CadDocumentV1,
    Opening2D,
    Point2D,
    RoomZone2D,
    Wall2D,
    WallLayerSpec,
)

ADA_TURNING_RADIUS_M = 0.75  # 1500 mm diameter turning circle
ADA_DOOR_LATCH_PULL_M = 0.45
ADA_DOOR_LATCH_PUSH_M = 0.30
ADA_DOOR_DEPTH_PULL_M = 1.50
ADA_DOOR_DEPTH_PUSH_M = 1.20


def _extract_polygons(geom: Any) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 1e-9 else []
    if isinstance(geom, (MultiPolygon, GeometryCollection)):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_extract_polygons(g))
        return out
    return []


def _wall_centerline_points(wall: Wall2D, max_sagitta_m: float = 0.005) -> list[Point2D]:
    if abs(wall.bulge) > 1e-12:
        return tessellate_bulge_segment(wall.start, wall.end, wall.bulge, max_sagitta_m=max_sagitta_m)
    return [wall.start, wall.end]


def _wall_point_and_tangent(wall: Wall2D, offset_m: float, offset_ref: str = "midpoint") -> tuple[Point2D, Point2D, float]:
    """Return (point, unit_tangent, total_length_m) along straight or curved wall."""
    dx = wall.end[0] - wall.start[0]
    dy = wall.end[1] - wall.start[1]
    chord = math.hypot(dx, dy)
    if chord <= LINEAR_TOL_M:
        return wall.start, (1.0, 0.0), 0.0

    if abs(wall.bulge) <= 1e-12:
        ux, uy = dx / chord, dy / chord
        dist_from_start = (0.5 * chord + offset_m) if offset_ref == "midpoint" else offset_m
        dist_from_start = max(0.0, min(chord, dist_from_start))
        return (wall.start[0] + dist_from_start * ux, wall.start[1] + dist_from_start * uy), (ux, uy), chord

    arc = bulge_to_arc(wall.start, wall.end, wall.bulge)
    total_len = arc.arc_length_m
    dist_from_start = (0.5 * total_len + offset_m) if offset_ref == "midpoint" else offset_m
    dist_from_start = max(0.0, min(total_len, dist_from_start))
    frac = dist_from_start / max(1e-9, total_len)
    ang = arc.start_rad + frac * arc.sweep_rad
    px = arc.center[0] + arc.radius_m * math.cos(ang)
    py = arc.center[1] + arc.radius_m * math.sin(ang)
    sign = 1.0 if arc.sweep_rad >= 0.0 else -1.0
    ux = -math.sin(ang) * sign
    uy = math.cos(ang) * sign
    return (px, py), (ux, uy), total_len


def _strip_polygon(pts: Sequence[Point2D], offset_inner: float, offset_outer: float) -> Polygon | None:
    """Build a valid quad/strip polygon between signed normal offsets [offset_inner, offset_outer].

    Convention: right normal (dy/L, -dx/L) is negative offset (exterior face),
    left normal (-dy/L, dx/L) is positive offset (interior face).
    """
    if len(pts) < 2:
        return None
    left_side: list[Point2D] = []
    right_side: list[Point2D] = []
    n = len(pts)
    for i, p in enumerate(pts):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx1, dy1 = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
            dx2, dy2 = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            l1 = max(1e-9, math.hypot(dx1, dy1))
            l2 = max(1e-9, math.hypot(dx2, dy2))
            dx, dy = dx1 / l1 + dx2 / l2, dy1 / l1 + dy2 / l2
        L = math.hypot(dx, dy)
        if L <= 1e-12:
            continue
        nx, ny = -dy / L, dx / L  # left normal
        left_side.append((p[0] + offset_outer * nx, p[1] + offset_outer * ny))
        right_side.append((p[0] + offset_inner * nx, p[1] + offset_inner * ny))
    ring = left_side + list(reversed(right_side))
    if len(ring) < 3:
        return None
    poly = Polygon(ring)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if isinstance(poly, Polygon) and not poly.is_empty and poly.area > 1e-9:
        return poly
    parts = _extract_polygons(poly)
    return parts[0] if parts else None


def _extend_endpoints_for_joins(
    wall: Wall2D,
    all_walls: Sequence[Wall2D],
    tol_m: float = 0.02,
) -> tuple[list[Point2D], dict[str, list[Point2D]]]:
    """Extend centerline endpoints slightly at L/T junctions so mitered/trimmed joins close cleanly."""
    pts = list(_wall_centerline_points(wall))
    if len(pts) < 2:
        return pts, {}

    meta: dict[str, list[Point2D]] = {"l_nodes": [], "t_nodes": []}
    start_ext = 0.0
    end_ext = 0.0

    for other in all_walls:
        if other.entity_id == wall.entity_id or other.storey_index != wall.storey_index:
            continue
        other_line = LineString(_wall_centerline_points(other))
        for ep_idx, ep in enumerate((pts[0], pts[-1])):
            d_start = math.hypot(ep[0] - other.start[0], ep[1] - other.start[1])
            d_end = math.hypot(ep[0] - other.end[0], ep[1] - other.end[1])
            if d_start <= tol_m or d_end <= tol_m:
                meta["l_nodes"].append(ep)
                ext = 0.5 * other.thickness_m
                if ep_idx == 0:
                    start_ext = max(start_ext, ext)
                else:
                    end_ext = max(end_ext, ext)
            elif other_line.distance(Point(ep)) <= tol_m:
                meta["t_nodes"].append(ep)
                ext = 0.5 * other.thickness_m
                if ep_idx == 0:
                    start_ext = max(start_ext, ext)
                else:
                    end_ext = max(end_ext, ext)

    if start_ext > 0.0 and len(pts) >= 2:
        dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        L = max(1e-9, math.hypot(dx, dy))
        pts[0] = (pts[0][0] - start_ext * (dx / L), pts[0][1] - start_ext * (dy / L))
    if end_ext > 0.0 and len(pts) >= 2:
        dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        L = max(1e-9, math.hypot(dx, dy))
        pts[-1] = (pts[-1][0] + end_ext * (dx / L), pts[-1][1] + end_ext * (dy / L))
    return pts, meta


def _wall_layer_offsets(wall: Wall2D) -> list[tuple[WallLayerSpec, float, float]]:
    """Return [(layer_spec, y_inner_neg, y_outer_pos)] ordered from exterior (-t/2) to interior (+t/2)."""
    if not wall.wall_layers:
        default_spec = WallLayerSpec(
            name=wall.material or "wall_core",
            thickness_m=wall.thickness_m,
            priority=100,
            material_family=wall.material or "masonry",
            wraps_at_openings=False,
        )
        return [(default_spec, -0.5 * wall.thickness_m, 0.5 * wall.thickness_m)]

    total_spec_t = sum(ly.thickness_m for ly in wall.wall_layers)
    scale = wall.thickness_m / total_spec_t if total_spec_t > 1e-9 else 1.0
    cursor = -0.5 * wall.thickness_m
    out: list[tuple[WallLayerSpec, float, float]] = []
    for ly in wall.wall_layers:
        t = ly.thickness_m * scale
        out.append((ly, cursor, cursor + t))
        cursor += t
    return out


def _opening_slot_polygon(wall: Wall2D, op: Opening2D, pad_thickness_m: float = 0.004) -> tuple[Polygon, Polygon | None, list[Polygon]]:
    """Build opening cutout polygon and optional jamb-wrap cap polygons."""
    pt, (ux, uy), _ = _wall_point_and_tangent(wall, op.offset_m, op.offset_reference)
    nx, ny = -uy, ux
    hw = 0.5 * op.width_m
    ht = 0.5 * wall.thickness_m + pad_thickness_m
    slot = Polygon([
        (pt[0] - hw * ux - ht * nx, pt[1] - hw * uy - ht * ny),
        (pt[0] + hw * ux - ht * nx, pt[1] + hw * uy - ht * ny),
        (pt[0] + hw * ux + ht * nx, pt[1] + hw * uy + ht * ny),
        (pt[0] - hw * ux + ht * nx, pt[1] - hw * uy + ht * ny),
    ])
    wrap_caps: list[Polygon] = []
    ht_exact = 0.5 * wall.thickness_m
    cap_w = min(0.025, 0.1 * op.width_m)
    for sign in (-1.0, 1.0):
        jx = pt[0] + sign * hw * ux
        jy = pt[1] + sign * hw * uy
        cap = Polygon([
            (jx - sign * cap_w * ux - ht_exact * nx, jy - sign * cap_w * uy - ht_exact * ny),
            (jx - ht_exact * nx, jy - ht_exact * ny),
            (jx + ht_exact * nx, jy + ht_exact * ny),
            (jx - sign * cap_w * ux + ht_exact * nx, jy - sign * cap_w * uy + ht_exact * ny),
        ])
        if cap.is_valid and cap.area > 1e-9:
            wrap_caps.append(cap)
    return slot, slot.buffer(0), wrap_caps


def resolve_wall_joins(
    walls: Sequence[Wall2D],
    openings: Sequence[Opening2D] | None = None,
) -> dict[str, Any]:
    """Compute priority-ordered multi-layer wall joins, L/T/X intersections, and opening jamb wraps."""
    ops_by_wall: dict[str, list[Opening2D]] = {}
    for op in openings or []:
        ops_by_wall.setdefault(op.host_wall_id, []).append(op)

    wall_by_id = {w.entity_id: w for w in walls}
    l_nodes: list[Point2D] = []
    t_nodes: list[Point2D] = []

    def _add_unique_pt(bucket: list[Point2D], pt: Point2D) -> None:
        if all(math.hypot(pt[0] - q[0], pt[1] - q[1]) > 0.03 for q in bucket):
            bucket.append(pt)

    # Pre-detect through-wall status: a wall whose interior contains another wall's endpoint
    through_walls: set[str] = set()
    wall_lines = {w.entity_id: LineString(_wall_centerline_points(w)) for w in walls}
    for w in walls:
        line_w = wall_lines[w.entity_id]
        for other in walls:
            if other.entity_id == w.entity_id or other.storey_index != w.storey_index:
                continue
            for ep in (other.start, other.end):
                if (
                    math.hypot(ep[0] - w.start[0], ep[1] - w.start[1]) > 0.03
                    and math.hypot(ep[0] - w.end[0], ep[1] - w.end[1]) > 0.03
                    and line_w.distance(Point(ep)) <= 0.02
                ):
                    through_walls.add(w.entity_id)

    # Collect raw layer strips across all walls
    raw_items: list[dict[str, Any]] = []
    for w in walls:
        ext_pts, node_meta = _extend_endpoints_for_joins(w, walls)
        for p in node_meta["l_nodes"]:
            _add_unique_pt(l_nodes, p)
        for p in node_meta["t_nodes"]:
            _add_unique_pt(t_nodes, p)

        # Keep unextended end-cut envelope for T-junction subtraction if wall is through-wall
        for layer_spec, off_in, off_out in _wall_layer_offsets(w):
            poly = _strip_polygon(ext_pts, off_in, off_out)
            if poly is None:
                continue
            raw_items.append({
                "wall": w,
                "wall_id": w.entity_id,
                "layer_name": layer_spec.name,
                "priority": int(layer_spec.priority),
                "is_through": w.entity_id in through_walls,
                "is_exterior": w.is_exterior,
                "wraps_at_openings": layer_spec.wraps_at_openings,
                "polygon": poly,
            })

    # Order by (priority ascending = higher precedence, through-wall first, exterior first)
    raw_items.sort(key=lambda it: (it["priority"], not it["is_through"], not it["is_exterior"], it["wall_id"]))

    resolved_items: list[dict[str, Any]] = []
    # Track occupied footprint per priority tier so same-priority L-corners merge cleanly
    # while lower-priority walls/layers are trimmed by higher-priority occupied geometry.
    higher_occupied: Any = None
    priority_tiers: dict[int, list[dict[str, Any]]] = {}
    for it in raw_items:
        priority_tiers.setdefault(it["priority"], []).append(it)

    for prio in sorted(priority_tiers.keys()):
        tier_items = priority_tiers[prio]
        # Within same priority tier, through-walls cut abutting walls first
        tier_through = [it for it in tier_items if it["is_through"]]
        tier_abut = [it for it in tier_items if not it["is_through"]]
        tier_occupied: Any = None

        for group in (tier_through, tier_abut):
            group_polys: list[Any] = []
            for it in group:
                geom = it["polygon"]
                if higher_occupied is not None:
                    geom = geom.difference(higher_occupied)
                if tier_occupied is not None:
                    # Only subtract other walls' through geometry in the same tier
                    geom = geom.difference(tier_occupied)
                parts = _extract_polygons(geom)
                if not parts:
                    continue
                clean_geom = unary_union(parts)
                if not clean_geom.is_valid:
                    clean_geom = clean_geom.buffer(0)
                resolved_items.append({**it, "geometry": clean_geom})
                group_polys.append(clean_geom)
            if group_polys:
                tier_union = unary_union(group_polys)
                tier_occupied = tier_union if tier_occupied is None else unary_union([tier_occupied, tier_union])

        if tier_occupied is not None:
            higher_occupied = tier_occupied if higher_occupied is None else unary_union([higher_occupied, tier_occupied])

    # Apply opening cutouts and optional jamb wraps
    by_wall_layers: dict[str, list[dict[str, Any]]] = {}
    jamb_wrapped_openings: list[str] = []
    for item in resolved_items:
        wid = item["wall_id"]
        wall = wall_by_id[wid]
        geom = item["geometry"]
        for op in ops_by_wall.get(wid, []):
            slot, _, wrap_caps = _opening_slot_polygon(wall, op)
            geom = geom.difference(slot)
            if item["wraps_at_openings"] and wrap_caps:
                # Wrap caps around opening jambs without protruding outside wall
                wall_hull = _strip_polygon(_wall_centerline_points(wall), -0.5 * wall.thickness_m, 0.5 * wall.thickness_m)
                for cap in wrap_caps:
                    clipped_cap = cap.difference(slot)
                    if wall_hull is not None:
                        clipped_cap = clipped_cap.intersection(wall_hull)
                    if not clipped_cap.is_empty:
                        geom = unary_union([geom, clipped_cap])
                if op.entity_id not in jamb_wrapped_openings:
                    jamb_wrapped_openings.append(op.entity_id)
        if not geom.is_valid:
            geom = geom.buffer(0)
        item["geometry"] = geom
        by_wall_layers.setdefault(wid, []).append(item)

    all_polys = [it["geometry"] for it in resolved_items if it["geometry"] is not None and not it["geometry"].is_empty]
    walls_union = unary_union(all_polys) if all_polys else Polygon()
    if not walls_union.is_valid:
        walls_union = walls_union.buffer(0)

    # Per-layer union polygons (e.g. brick_outer, cavity, masonry_core)
    layer_unions: dict[str, Any] = {}
    for it in resolved_items:
        lname = it["layer_name"]
        layer_unions.setdefault(lname, []).append(it["geometry"])
    layer_unions_resolved = {
        lname: unary_union(geoms) for lname, geoms in layer_unions.items() if geoms
    }

    per_wall_geometries: dict[str, Any] = {}
    for wid, items in by_wall_layers.items():
        geoms = [it["geometry"] for it in items if not it["geometry"].is_empty]
        per_wall_geometries[wid] = unary_union(geoms) if geoms else Polygon()

    return {
        "walls_union": walls_union,
        "total_area_m2": float(walls_union.area) if walls_union else 0.0,
        "per_wall_geometries": per_wall_geometries,
        "layer_unions": layer_unions_resolved,
        "l_junctions": l_nodes,
        "t_junctions": t_nodes,
        "joined_node_count": len(l_nodes) + len(t_nodes),
        "jamb_wrapped_openings": jamb_wrapped_openings,
        "jamb_wrap_supported": True,
        "is_valid": bool(walls_union.is_valid),
    }


def detect_rooms_from_walls(
    walls: Sequence[Wall2D],
    existing_rooms: Sequence[RoomZone2D] | None = None,
    walls_union: Any = None,
    storey_index: int = 0,
    snap_tol_m: float = 0.02,
) -> list[RoomZone2D]:
    """Flood-fill closed wall cycles using shapely.ops.polygonize and compute net areas."""
    storey_walls = [w for w in walls if w.storey_index == storey_index]
    if len(storey_walls) < 3:
        return []

    if walls_union is None:
        walls_union = resolve_wall_joins(storey_walls)["walls_union"]

    # Snap near-coincident endpoints before noding
    endpoints: list[Point2D] = []
    for w in storey_walls:
        endpoints.extend([w.start, w.end])

    def _snap(pt: Point2D) -> Point2D:
        for ref in endpoints:
            if math.hypot(pt[0] - ref[0], pt[1] - ref[1]) <= snap_tol_m:
                return ref
        return pt

    lines: list[LineString] = []
    for w in storey_walls:
        pts = _wall_centerline_points(w)
        pts[0] = _snap(pts[0])
        pts[-1] = _snap(pts[-1])
        if len(pts) >= 2:
            lines.append(LineString(pts))

    noded = unary_union(lines)
    raw_cycles = list(polygonize(noded))
    if not raw_cycles:
        return []

    # Exclude outer bounding shell if polygonize only returned faces inside
    # Each minimal face from polygonize is a candidate room; subtract walls_union for net area
    existing = list(existing_rooms or [])
    detected: list[RoomZone2D] = []
    used_existing: set[str] = set()

    for idx, cycle in enumerate(raw_cycles):
        if cycle.area < 0.25:
            continue
        net_geom = cycle.difference(walls_union) if walls_union is not None and not walls_union.is_empty else cycle
        net_polys = [p for p in _extract_polygons(net_geom) if p.area >= 0.25]
        if not net_polys:
            continue
        main_poly = max(net_polys, key=lambda p: p.area)
        coords = [(float(x), float(y)) for x, y in list(main_poly.exterior.coords)[:-1]]
        if len(coords) < 3:
            continue

        # Match existing RoomZone2D by centroid containment or IoU
        matched: RoomZone2D | None = None
        best_iou = 0.0
        for ex in existing:
            if ex.room_id in used_existing or ex.storey_index != storey_index:
                continue
            ex_poly = Polygon(ex.polygon_xy)
            if not ex_poly.is_valid:
                ex_poly = ex_poly.buffer(0)
            inter = main_poly.intersection(ex_poly).area
            union_a = main_poly.union(ex_poly).area
            iou = inter / union_a if union_a > 1e-9 else 0.0
            if iou > best_iou and iou >= 0.25:
                best_iou = iou
                matched = ex

        if matched is not None:
            used_existing.add(matched.room_id)
            room_id = matched.room_id
            entity_id = matched.entity_id
            name = matched.name
            zone_type = matched.zone_type
            tag = matched.tag
        else:
            room_id = f"room_s{storey_index}_{idx + 1}"
            entity_id = new_entity_id("room")
            name = f"Room {idx + 1}"
            zone_type = "office"
            tag = f"R{idx + 1:02d}"

        # Find bounding walls touching this cycle
        wall_ids = [
            w.entity_id
            for w in storey_walls
            if cycle.boundary.distance(LineString(_wall_centerline_points(w))) <= 0.05
            and cycle.boundary.intersection(LineString(_wall_centerline_points(w)).buffer(0.05)).length > 0.1
        ]

        detected.append(
            RoomZone2D(
                entity_id=entity_id,
                room_id=room_id,
                name=name,
                zone_type=zone_type,
                storey_id=f"storey-{storey_index}",
                storey_index=storey_index,
                polygon_xy=coords,
                area_m2=round(float(main_poly.area), 6),
                perimeter_m=round(float(main_poly.length), 6),
                tag=tag,
                wall_ids=wall_ids,
            )
        )
    return detected


def check_ada_turning_circles(
    rooms: Sequence[RoomZone2D],
    walls_union: Any,
    walls: Sequence[Wall2D],
    openings: Sequence[Opening2D],
    *,
    turning_radius_m: float = ADA_TURNING_RADIUS_M,
) -> dict[str, Any]:
    """Verify 1500 mm (r=0.75 m) ADA turning circles in rooms and door latch maneuvering clearances."""
    room_checks: list[dict[str, Any]] = []
    for rm in rooms:
        poly = Polygon(rm.polygon_xy)
        if not poly.is_valid:
            poly = poly.buffer(0)
        eroded = poly.buffer(-turning_radius_m)
        parts = _extract_polygons(eroded)
        if parts:
            best = max(parts, key=lambda p: p.area)
            rep = best.representative_point()
            center: Point2D | None = (float(rep.x), float(rep.y))
            passed = True
            rm.ada_turning_circle_ok = True
            rm.ada_circle_center = center
        else:
            center = None
            passed = False
            rm.ada_turning_circle_ok = False
            rm.ada_circle_center = None
        room_checks.append({
            "room_id": rm.room_id,
            "name": rm.name,
            "passed": passed,
            "required_diameter_m": 2.0 * turning_radius_m,
            "circle_center": list(center) if center else None,
            "circle_radius_m": turning_radius_m,
        })

    wall_by_id = {w.entity_id: w for w in walls}
    door_checks: list[dict[str, Any]] = []
    for op in openings:
        if op.opening_kind != "door":
            continue
        host = wall_by_id.get(op.host_wall_id)
        if host is None:
            continue
        pt, (ux, uy), _ = _wall_point_and_tangent(host, op.offset_m, op.offset_reference)
        nx, ny = -uy, ux
        # Pull side is swing_inward direction (+normal) or opposite (-normal)
        pull_sign = 1.0 if op.swing_inward else -1.0
        push_sign = -pull_sign
        latch_sign = 1.0 if op.swing_side == "left" else -1.0
        hw = 0.5 * op.width_m

        # Pull-side maneuvering zone: width = op.width_m + 0.45 m latch clearance, depth = 1.50 m outside wall thickness
        ht = 0.5 * host.thickness_m + 0.02
        pull_u0 = -hw if latch_sign > 0 else -(hw + ADA_DOOR_LATCH_PULL_M)
        pull_u1 = (hw + ADA_DOOR_LATCH_PULL_M) if latch_sign > 0 else hw
        pull_zone = Polygon([
            (pt[0] + pull_u0 * ux + pull_sign * ht * nx, pt[1] + pull_u0 * uy + pull_sign * ht * ny),
            (pt[0] + pull_u1 * ux + pull_sign * ht * nx, pt[1] + pull_u1 * uy + pull_sign * ht * ny),
            (pt[0] + pull_u1 * ux + pull_sign * (ht + ADA_DOOR_DEPTH_PULL_M) * nx, pt[1] + pull_u1 * uy + pull_sign * (ht + ADA_DOOR_DEPTH_PULL_M) * ny),
            (pt[0] + pull_u0 * ux + pull_sign * (ht + ADA_DOOR_DEPTH_PULL_M) * nx, pt[1] + pull_u0 * uy + pull_sign * (ht + ADA_DOOR_DEPTH_PULL_M) * ny),
        ])

        push_u0 = -hw if latch_sign > 0 else -(hw + ADA_DOOR_LATCH_PUSH_M)
        push_u1 = (hw + ADA_DOOR_LATCH_PUSH_M) if latch_sign > 0 else hw
        push_zone = Polygon([
            (pt[0] + push_u0 * ux + push_sign * ht * nx, pt[1] + push_u0 * uy + push_sign * ht * ny),
            (pt[0] + push_u1 * ux + push_sign * ht * nx, pt[1] + push_u1 * uy + push_sign * ht * ny),
            (pt[0] + push_u1 * ux + push_sign * (ht + ADA_DOOR_DEPTH_PUSH_M) * nx, pt[1] + push_u1 * uy + push_sign * (ht + ADA_DOOR_DEPTH_PUSH_M) * ny),
            (pt[0] + push_u0 * ux + push_sign * (ht + ADA_DOOR_DEPTH_PUSH_M) * nx, pt[1] + push_u0 * uy + push_sign * (ht + ADA_DOOR_DEPTH_PUSH_M) * ny),
        ])

        pull_blocked = walls_union is not None and not walls_union.is_empty and pull_zone.intersection(walls_union).area > 1e-3
        push_blocked = walls_union is not None and not walls_union.is_empty and push_zone.intersection(walls_union).area > 1e-3
        width_ok = op.width_m >= 0.85  # >= 850 mm clear door leaf (900 mm nominal)
        passed = width_ok and not pull_blocked and not push_blocked
        door_checks.append({
            "opening_id": op.entity_id,
            "tag": op.tag or op.entity_id,
            "width_m": op.width_m,
            "width_ok": width_ok,
            "pull_latch_clearance_m": ADA_DOOR_LATCH_PULL_M,
            "push_latch_clearance_m": ADA_DOOR_LATCH_PUSH_M,
            "pull_clear": not pull_blocked,
            "push_clear": not push_blocked,
            "passed": passed,
        })

    return {
        "passed": all(r["passed"] for r in room_checks) and all(d["passed"] for d in door_checks),
        "room_checks": room_checks,
        "door_checks": door_checks,
    }


def compute_egress_travel_paths(
    rooms: Sequence[RoomZone2D],
    walls: Sequence[Wall2D],
    openings: Sequence[Opening2D],
    *,
    walls_union: Any = None,
    max_travel_m: float = 45.0,
    grid_step_m: float = 0.25,
) -> dict[str, Any]:
    """Compute shortest walkable egress polylines from each room to the nearest exit door."""
    if not rooms or not walls:
        return {"passed": True, "max_travel_limit_m": max_travel_m, "paths": []}

    if walls_union is None:
        walls_union = resolve_wall_joins(walls, openings)["walls_union"]

    wall_by_id = {w.entity_id: w for w in walls}
    exit_doors = [op for op in openings if op.opening_kind == "door" and op.is_exit]
    if not exit_doors:
        exit_doors = [
            op
            for op in openings
            if op.opening_kind == "door"
            and op.host_wall_id in wall_by_id
            and wall_by_id[op.host_wall_id].is_exterior
        ]
    if not exit_doors:
        return {
            "passed": False,
            "max_travel_limit_m": max_travel_m,
            "error": "No exit doors defined or found on exterior walls.",
            "paths": [],
        }

    # Build walkable obstacle geometry = walls_union minus generous door pass-through boxes
    door_passages: list[Polygon] = []
    for op in openings:
        if op.opening_kind != "door" or op.host_wall_id not in wall_by_id:
            continue
        host = wall_by_id[op.host_wall_id]
        slot, _, _ = _opening_slot_polygon(host, op, pad_thickness_m=0.25)
        door_passages.append(slot)
    obstacle_geom = walls_union
    if door_passages and obstacle_geom is not None and not obstacle_geom.is_empty:
        obstacle_geom = obstacle_geom.difference(unary_union(door_passages))

    all_polys = [Polygon(rm.polygon_xy) for rm in rooms]
    env_poly = unary_union(all_polys)
    if walls_union is not None and not walls_union.is_empty:
        env_poly = unary_union([env_poly, walls_union])
    minx, miny, maxx, maxy = env_poly.bounds
    pad = 0.5
    minx -= pad
    miny -= pad
    maxx += pad
    maxy += pad

    step = max(0.15, float(grid_step_m))
    nx_cells = max(4, min(260, int(math.ceil((maxx - minx) / step)) + 1))
    ny_cells = max(4, min(260, int(math.ceil((maxy - miny) / step)) + 1))
    step_x = (maxx - minx) / max(1, nx_cells - 1)
    step_y = (maxy - miny) / max(1, ny_cells - 1)

    def _cell_xy(ix: int, iy: int) -> Point2D:
        return (minx + ix * step_x, miny + iy * step_y)

    def _xy_cell(pt: Point2D) -> tuple[int, int]:
        ix = max(0, min(nx_cells - 1, int(round((pt[0] - minx) / step_x))))
        iy = max(0, min(ny_cells - 1, int(round((pt[1] - miny) / step_y))))
        return ix, iy

    blocked = [[False] * ny_cells for _ in range(nx_cells)]
    if obstacle_geom is not None and not obstacle_geom.is_empty:
        from shapely import prepared

        prep_obs = prepared.prep(obstacle_geom)
        for ix in range(nx_cells):
            cx = minx + ix * step_x
            for iy in range(ny_cells):
                cy = miny + iy * step_y
                if prep_obs.intersects(Point(cx, cy)):
                    blocked[ix][iy] = True

    # Multi-source Dijkstra from all exit door midpoints
    dist_grid = [[float("inf")] * ny_cells for _ in range(nx_cells)]
    parent_grid: dict[tuple[int, int], tuple[int, int] | None] = {}
    exit_source: dict[tuple[int, int], str] = {}
    pq: list[tuple[float, int, int]] = []

    for ex in exit_doors:
        host = wall_by_id[ex.host_wall_id]
        pt, _, _ = _wall_point_and_tangent(host, ex.offset_m, ex.offset_reference)
        sx, sy = _xy_cell(pt)
        # Ensure seed cell and immediate neighbors in door opening are unblocked
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx_i, ny_i = sx + dx, sy + dy
                if 0 <= nx_i < nx_cells and 0 <= ny_i < ny_cells:
                    blocked[nx_i][ny_i] = False
        dist_grid[sx][sy] = 0.0
        parent_grid[(sx, sy)] = None
        exit_source[(sx, sy)] = ex.entity_id
        heapq.heappush(pq, (0.0, sx, sy))

    neighbors = [
        (-1, 0, step_x),
        (1, 0, step_x),
        (0, -1, step_y),
        (0, 1, step_y),
        (-1, -1, math.hypot(step_x, step_y)),
        (1, -1, math.hypot(step_x, step_y)),
        (-1, 1, math.hypot(step_x, step_y)),
        (1, 1, math.hypot(step_x, step_y)),
    ]

    while pq:
        d, ix, iy = heapq.heappop(pq)
        if d > dist_grid[ix][iy] + 1e-9:
            continue
        for dx, dy, cost in neighbors:
            nx_i, ny_i = ix + dx, iy + dy
            if not (0 <= nx_i < nx_cells and 0 <= ny_i < ny_cells):
                continue
            if blocked[nx_i][ny_i]:
                continue
            # Prevent diagonal corner cutting through blocked orthogonal neighbors
            if dx != 0 and dy != 0 and (blocked[ix + dx][iy] or blocked[ix][iy + dy]):
                continue
            nd = d + cost
            if nd < dist_grid[nx_i][ny_i] - 1e-9:
                dist_grid[nx_i][ny_i] = nd
                parent_grid[(nx_i, ny_i)] = (ix, iy)
                exit_source[(nx_i, ny_i)] = exit_source[(ix, iy)]
                heapq.heappush(pq, (nd, nx_i, ny_i))

    def _los_clear(a: Point2D, b: Point2D) -> bool:
        if obstacle_geom is None or obstacle_geom.is_empty:
            return True
        return not LineString([a, b]).intersects(obstacle_geom)

    def _smooth_polyline(pts: list[Point2D]) -> list[Point2D]:
        if len(pts) <= 2:
            return pts
        smoothed = [pts[0]]
        idx = 0
        while idx < len(pts) - 1:
            far = len(pts) - 1
            while far > idx + 1 and not _los_clear(pts[idx], pts[far]):
                far -= 1
            smoothed.append(pts[far])
            idx = far
        return smoothed

    paths: list[dict[str, Any]] = []
    all_passed = True
    for rm in rooms:
        rm_poly = Polygon(rm.polygon_xy)
        rep = rm_poly.representative_point()
        rx, ry = _xy_cell((float(rep.x), float(rep.y)))
        if blocked[rx][ry] or math.isinf(dist_grid[rx][ry]):
            # Find nearest reachable unblocked cell inside room
            best_cell = None
            best_d = float("inf")
            for ix in range(max(0, rx - 4), min(nx_cells, rx + 5)):
                for iy in range(max(0, ry - 4), min(ny_cells, ry + 5)):
                    if not blocked[ix][iy] and not math.isinf(dist_grid[ix][iy]):
                        cd = math.hypot((ix - rx) * step_x, (iy - ry) * step_y)
                        if cd < best_d:
                            best_d = cd
                            best_cell = (ix, iy)
            if best_cell is not None:
                rx, ry = best_cell

        if math.isinf(dist_grid[rx][ry]):
            all_passed = False
            paths.append({
                "room_id": rm.room_id,
                "name": rm.name,
                "exit_opening_id": None,
                "polyline": [],
                "travel_distance_m": float("inf"),
                "passed": False,
            })
            continue

        raw_pts: list[Point2D] = [(float(rep.x), float(rep.y))]
        cur: tuple[int, int] | None = (rx, ry)
        while cur is not None:
            raw_pts.append(_cell_xy(cur[0], cur[1]))
            cur = parent_grid.get(cur)
        ex_id = exit_source[(rx, ry)]
        ex_host = wall_by_id[next(e.host_wall_id for e in exit_doors if e.entity_id == ex_id)]
        ex_op = next(e for e in exit_doors if e.entity_id == ex_id)
        ex_pt, _, _ = _wall_point_and_tangent(ex_host, ex_op.offset_m, ex_op.offset_reference)
        raw_pts.append(ex_pt)
        poly_pts = _smooth_polyline(raw_pts)
        travel_m = sum(
            math.hypot(poly_pts[i + 1][0] - poly_pts[i][0], poly_pts[i + 1][1] - poly_pts[i][1])
            for i in range(len(poly_pts) - 1)
        )
        ok = travel_m <= max_travel_m
        if not ok:
            all_passed = False
        paths.append({
            "room_id": rm.room_id,
            "name": rm.name,
            "exit_opening_id": ex_id,
            "polyline": [[round(p[0], 4), round(p[1], 4)] for p in poly_pts],
            "travel_distance_m": round(travel_m, 4),
            "passed": ok,
        })

    return {
        "passed": all_passed,
        "max_travel_limit_m": max_travel_m,
        "paths": paths,
    }


def evaluate_document_topology(doc: CadDocumentV1, *, max_egress_travel_m: float = 45.0) -> dict[str, Any]:
    """Run wall join resolution, room flood-fill, ADA checks, and egress pathing on a CadDocumentV1."""
    join_res = resolve_wall_joins(doc.walls, doc.openings)
    storeys = sorted({w.storey_index for w in doc.walls}) or [0]
    all_rooms: list[RoomZone2D] = []
    for st in storeys:
        st_walls = [w for w in doc.walls if w.storey_index == st]
        st_ops = [op for op in doc.openings if any(w.entity_id == op.host_wall_id for w in st_walls)]
        st_join = join_res if len(storeys) == 1 else resolve_wall_joins(st_walls, st_ops)
        detected = detect_rooms_from_walls(
            st_walls,
            existing_rooms=doc.rooms,
            walls_union=st_join["walls_union"],
            storey_index=st,
        )
        all_rooms.extend(detected)

    rooms_for_checks = all_rooms if all_rooms else list(doc.rooms)
    ada_res = check_ada_turning_circles(rooms_for_checks, join_res["walls_union"], doc.walls, doc.openings)
    egress_res = compute_egress_travel_paths(
        rooms_for_checks,
        doc.walls,
        doc.openings,
        walls_union=join_res["walls_union"],
        max_travel_m=max_egress_travel_m,
    )
    if all_rooms:
        doc.rooms = all_rooms
    return {
        "wall_joins": {
            "joined_node_count": join_res["joined_node_count"],
            "l_junctions": join_res["l_junctions"],
            "t_junctions": join_res["t_junctions"],
            "total_area_m2": join_res["total_area_m2"],
            "jamb_wrap_supported": join_res["jamb_wrap_supported"],
            "jamb_wrapped_openings": join_res["jamb_wrapped_openings"],
            "is_valid": join_res["is_valid"],
        },
        "rooms": [rm.model_dump() for rm in doc.rooms],
        "ada": ada_res,
        "egress": egress_res,
    }
