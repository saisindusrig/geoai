"""Exact float64 SI-metre analytic 2D CAD geometry kernels and OSNAP solver."""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
import math
from typing import Any, Sequence

from shapely.geometry import LineString, Polygon

from app.services.cad_kernel.identity import new_entity_id
from app.services.cad_kernel.models import (
    LINEAR_TOL_M,
    Arc2D,
    BSpline2D,
    BlockInsert,
    Circle2D,
    DetailCallout2D,
    Dimension2D,
    Ellipse2D,
    Hatch2D,
    Leader2D,
    Line2D,
    MText2D,
    Point2D,
    PolyVertex2D,
    Polyline2D,
    RevisionCloud2D,
    SectionCutMarker2D,
    Text2D,
    Wall2D,
)

ANGLE_TOL_RAD = 1e-9


@dataclass(frozen=True)
class ArcParams:
    center: Point2D
    radius_m: float
    start_rad: float
    end_rad: float
    sweep_rad: float
    start_deg: float
    end_deg: float
    sweep_deg: float
    arc_length_m: float


@dataclass(frozen=True)
class OsnapHit:
    point: Point2D
    mode: str
    entity_id: str
    distance_m: float


def _dist(a: Point2D, b: Point2D) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _dot(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * bx + ay * by


def _cross(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * by - ay * bx


def _normalize_angle_0_2pi(rad: float) -> float:
    two_pi = 2.0 * math.pi
    val = rad % two_pi
    return val if val >= 0.0 else val + two_pi


def angle_in_arc(angle_rad: float, start_deg: float, end_deg: float, tol_rad: float = 1e-7) -> bool:
    """Return True if angle_rad lies on the CCW arc from start_deg to end_deg."""
    a = _normalize_angle_0_2pi(angle_rad)
    s = _normalize_angle_0_2pi(math.radians(start_deg))
    e = _normalize_angle_0_2pi(math.radians(end_deg))
    sweep = (e - s) % (2.0 * math.pi)
    if sweep <= tol_rad:
        sweep = 2.0 * math.pi
    rel = (a - s) % (2.0 * math.pi)
    return rel <= sweep + tol_rad or rel >= (2.0 * math.pi - tol_rad)


def bulge_to_arc(p0: Point2D, p1: Point2D, bulge: float) -> ArcParams:
    """Convert DXF polyline vertex bulge between p0 and p1 into exact circular arc parameters."""
    dx = float(p1[0]) - float(p0[0])
    dy = float(p1[1]) - float(p0[1])
    chord = math.hypot(dx, dy)
    if chord <= LINEAR_TOL_M:
        raise ValueError("Cannot compute bulge arc for coincident endpoints.")
    if abs(bulge) <= 1e-12:
        raise ValueError("Bulge magnitude is zero; segment is linear.")

    theta = 4.0 * math.atan(float(bulge))
    mx = 0.5 * (float(p0[0]) + float(p1[0]))
    my = 0.5 * (float(p0[1]) + float(p1[1]))
    nx = -dy / chord
    ny = dx / chord
    h = 0.25 * chord * (1.0 / float(bulge) - float(bulge))
    cx = mx + h * nx
    cy = my + h * ny
    radius = math.hypot(float(p0[0]) - cx, float(p0[1]) - cy)
    start_rad = math.atan2(float(p0[1]) - cy, float(p0[0]) - cx)
    end_rad = start_rad + theta
    return ArcParams(
        center=(cx, cy),
        radius_m=radius,
        start_rad=start_rad,
        end_rad=end_rad,
        sweep_rad=theta,
        start_deg=math.degrees(start_rad),
        end_deg=math.degrees(end_rad),
        sweep_deg=math.degrees(theta),
        arc_length_m=radius * abs(theta),
    )


def arc_to_bulge(sweep_rad: float) -> float:
    """Compute DXF bulge from signed sweep angle in radians."""
    return math.tan(0.25 * float(sweep_rad))


def arc_points_to_bulge(center: Point2D, p0: Point2D, p1: Point2D, ccw: bool = True) -> float:
    """Compute DXF bulge from arc center and start/end points."""
    a0 = math.atan2(p0[1] - center[1], p0[0] - center[0])
    a1 = math.atan2(p1[1] - center[1], p1[0] - center[0])
    if ccw:
        sweep = (a1 - a0) % (2.0 * math.pi)
        if sweep <= ANGLE_TOL_RAD:
            sweep = 2.0 * math.pi
    else:
        sweep = -((a0 - a1) % (2.0 * math.pi))
        if abs(sweep) <= ANGLE_TOL_RAD:
            sweep = -2.0 * math.pi
    return math.tan(0.25 * sweep)


def tessellate_bulge_segment(
    p0: Point2D,
    p1: Point2D,
    bulge: float,
    max_sagitta_m: float = 0.005,
) -> list[Point2D]:
    """Chord-tessellate a bulge arc segment guaranteeing sagitta <= max_sagitta_m."""
    p0f = (float(p0[0]), float(p0[1]))
    p1f = (float(p1[0]), float(p1[1]))
    if _dist(p0f, p1f) <= LINEAR_TOL_M:
        return [p0f]
    if abs(bulge) <= 1e-12:
        return [p0f, p1f]

    arc = bulge_to_arc(p0f, p1f, bulge)
    r = arc.radius_m
    sag = max(1e-6, float(max_sagitta_m))
    if sag >= r:
        dphi_max = math.pi * 0.5
    else:
        dphi_max = 2.0 * math.acos(max(-1.0, min(1.0, 1.0 - sag / r)))
    n_segs = max(2, int(math.ceil(abs(arc.sweep_rad) / max(1e-6, dphi_max))))
    pts: list[Point2D] = [p0f]
    cx, cy = arc.center
    for i in range(1, n_segs):
        t = i / n_segs
        ang = arc.start_rad + t * arc.sweep_rad
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    pts.append(p1f)
    return pts


def tessellate_arc(
    center: Point2D,
    radius_m: float,
    start_deg: float,
    end_deg: float,
    max_sagitta_m: float = 0.005,
) -> list[Point2D]:
    """Tessellate a CCW Arc2D from start_deg to end_deg with sagitta <= max_sagitta_m."""
    s = math.radians(start_deg)
    e = math.radians(end_deg)
    sweep = (e - s) % (2.0 * math.pi)
    if sweep <= ANGLE_TOL_RAD:
        sweep = 2.0 * math.pi
    sag = max(1e-6, float(max_sagitta_m))
    if sag >= radius_m:
        dphi_max = math.pi * 0.5
    else:
        dphi_max = 2.0 * math.acos(max(-1.0, min(1.0, 1.0 - sag / radius_m)))
    n_segs = max(2, int(math.ceil(sweep / max(1e-6, dphi_max))))
    cx, cy = float(center[0]), float(center[1])
    return [
        (cx + radius_m * math.cos(s + sweep * (i / n_segs)), cy + radius_m * math.sin(s + sweep * (i / n_segs)))
        for i in range(n_segs + 1)
    ]


def tessellate_polyline(
    vertices: Sequence[PolyVertex2D],
    closed: bool = False,
    max_sagitta_m: float = 0.005,
) -> list[Point2D]:
    """Tessellate a Polyline2D (including vertex bulges) into float64 points."""
    if len(vertices) < 2:
        return [(v.x, v.y) for v in vertices]
    pts: list[Point2D] = []
    count = len(vertices) if closed else len(vertices) - 1
    for i in range(count):
        v0 = vertices[i]
        v1 = vertices[(i + 1) % len(vertices)]
        seg_pts = tessellate_bulge_segment((v0.x, v0.y), (v1.x, v1.y), v0.bulge, max_sagitta_m=max_sagitta_m)
        if not pts:
            pts.extend(seg_pts)
        else:
            pts.extend(seg_pts[1:])
    return pts


def _clamped_uniform_knots(n_ctrl: int, degree: int) -> list[float]:
    p = min(degree, n_ctrl - 1)
    n_knots = n_ctrl + p + 1
    n_internal = n_knots - 2 * (p + 1)
    if n_internal <= 0:
        return [0.0] * (p + 1) + [1.0] * (p + 1)
    internal = [i / (n_internal + 1) for i in range(1, n_internal + 1)]
    return [0.0] * (p + 1) + internal + [1.0] * (p + 1)


def _de_boor(
    k: int,
    t: float,
    knots: Sequence[float],
    ctrl: Sequence[tuple[float, float, float]],
    p: int,
) -> tuple[float, float, float]:
    d = [ctrl[j + k - p] for j in range(0, p + 1)]
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            denom = knots[j + 1 + k - r] - knots[j + k - p]
            alpha = (t - knots[j + k - p]) / denom if abs(denom) > 1e-12 else 0.0
            x = (1.0 - alpha) * d[j - 1][0] + alpha * d[j][0]
            y = (1.0 - alpha) * d[j - 1][1] + alpha * d[j][1]
            w = (1.0 - alpha) * d[j - 1][2] + alpha * d[j][2]
            d[j] = (x, y, w)
    return d[p]


def evaluate_bspline(
    control_points: Sequence[Point2D],
    degree: int = 3,
    knots: Sequence[float] | None = None,
    weights: Sequence[float] | None = None,
    num_samples: int = 64,
) -> list[Point2D]:
    """Evaluate a 2D B-Spline / NURBS curve using the De Boor algorithm."""
    n = len(control_points)
    if n < 2:
        return [(float(p[0]), float(p[1])) for p in control_points]
    p = max(1, min(int(degree), n - 1))
    knot_vec = list(knots) if knots is not None else _clamped_uniform_knots(n, p)
    if len(knot_vec) != n + p + 1:
        knot_vec = _clamped_uniform_knots(n, p)
    w_vec = list(weights) if weights is not None and len(weights) == n else [1.0] * n
    homog = [(float(pt[0]) * float(w), float(pt[1]) * float(w), float(w)) for pt, w in zip(control_points, w_vec)]

    t_min = knot_vec[p]
    t_max = knot_vec[n]
    samples = max(2, int(num_samples))
    out: list[Point2D] = []
    for i in range(samples):
        u = t_min + (t_max - t_min) * (i / (samples - 1))
        if i == samples - 1:
            k = n - 1
        else:
            k = p
            while k < n - 1 and not (knot_vec[k] <= u < knot_vec[k + 1]):
                k += 1
        hx, hy, hw = _de_boor(k, u, knot_vec, homog, p)
        if abs(hw) <= 1e-12:
            hw = 1.0
        out.append((hx / hw, hy / hw))
    return out


def intersect_lines(
    a0: Point2D,
    a1: Point2D,
    b0: Point2D,
    b1: Point2D,
    *,
    segment_a: bool = True,
    segment_b: bool = True,
    tol: float = LINEAR_TOL_M,
) -> Point2D | None:
    """Exact analytic 2D line/segment intersection."""
    ax, ay = float(a1[0] - a0[0]), float(a1[1] - a0[1])
    bx, by = float(b1[0] - b0[0]), float(b1[1] - b0[1])
    denom = _cross(ax, ay, bx, by)
    if abs(denom) <= 1e-12:
        return None
    dx, dy = float(b0[0] - a0[0]), float(b0[1] - a0[1])
    t = _cross(dx, dy, bx, by) / denom
    u = _cross(dx, dy, ax, ay) / denom
    len_a = max(1e-9, math.hypot(ax, ay))
    len_b = max(1e-9, math.hypot(bx, by))
    eps_t = tol / len_a
    eps_u = tol / len_b
    if segment_a and (t < -eps_t or t > 1.0 + eps_t):
        return None
    if segment_b and (u < -eps_u or u > 1.0 + eps_u):
        return None
    return (float(a0[0]) + t * ax, float(a0[1]) + t * ay)


def intersect_line_circle(
    p0: Point2D,
    p1: Point2D,
    center: Point2D,
    radius_m: float,
    *,
    segment: bool = True,
    tol: float = LINEAR_TOL_M,
) -> list[Point2D]:
    """Exact analytic line/segment vs circle intersection."""
    dx = float(p1[0] - p0[0])
    dy = float(p1[1] - p0[1])
    fx = float(p0[0] - center[0])
    fy = float(p0[1] - center[1])
    a = dx * dx + dy * dy
    if a <= 1e-15:
        return []
    b = 2.0 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - radius_m * radius_m
    disc = b * b - 4.0 * a * c
    if disc < -tol * a:
        return []
    disc = max(0.0, disc)
    sqrt_d = math.sqrt(disc)
    t_vals = [(-b - sqrt_d) / (2.0 * a)]
    if sqrt_d > 1e-12:
        t_vals.append((-b + sqrt_d) / (2.0 * a))
    eps_t = tol / max(1e-9, math.sqrt(a))
    pts: list[Point2D] = []
    for t in t_vals:
        if segment and (t < -eps_t or t > 1.0 + eps_t):
            continue
        pts.append((float(p0[0]) + t * dx, float(p0[1]) + t * dy))
    return pts


def intersect_circles(c1: Point2D, r1: float, c2: Point2D, r2: float, tol: float = LINEAR_TOL_M) -> list[Point2D]:
    """Exact analytic circle-circle intersection."""
    dx = float(c2[0] - c1[0])
    dy = float(c2[1] - c1[1])
    d = math.hypot(dx, dy)
    if d <= tol or d > r1 + r2 + tol or d < abs(r1 - r2) - tol:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h2 = max(0.0, r1 * r1 - a * a)
    h = math.sqrt(h2)
    px = float(c1[0]) + a * dx / d
    py = float(c1[1]) + a * dy / d
    if h <= tol:
        return [(px, py)]
    rx = -dy * (h / d)
    ry = dx * (h / d)
    return [(px + rx, py + ry), (px - rx, py - ry)]


def _entity_segments(ent: Any) -> list[tuple[Point2D, Point2D]]:
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        if isinstance(ent, Wall2D) and abs(ent.bulge) > 1e-12:
            pts = tessellate_bulge_segment(ent.start, ent.end, ent.bulge)
            return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        return [(ent.start, ent.end)]
    if isinstance(ent, Polyline2D):
        pts = tessellate_polyline(ent.vertices, closed=ent.closed)
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if isinstance(ent, Arc2D):
        pts = tessellate_arc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg)
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if isinstance(ent, BSpline2D):
        pts = evaluate_bspline(ent.control_points, ent.degree, ent.knots, ent.weights)
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if isinstance(ent, Ellipse2D):
        a = math.hypot(ent.major_axis[0], ent.major_axis[1])
        b = a * ent.ratio
        ang0 = math.atan2(ent.major_axis[1], ent.major_axis[0])
        c0, s0 = math.cos(ang0), math.sin(ang0)
        pts: list[Point2D] = []
        n_steps = 48
        for i in range(n_steps + 1):
            t = ent.start_param + (ent.end_param - ent.start_param) * (i / n_steps)
            lx = a * math.cos(t)
            ly = b * math.sin(t)
            pts.append((ent.center[0] + lx * c0 - ly * s0, ent.center[1] + lx * s0 + ly * c0))
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if isinstance(ent, Hatch2D):
        pts = list(ent.outer_loop) + [ent.outer_loop[0]]
        return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    return []


def intersect_entities(ent_a: Any, ent_b: Any) -> list[Point2D]:
    """Compute all exact 2D intersection points between two CAD entities."""
    pts: list[Point2D] = []

    def _dedup_append(p: Point2D) -> None:
        if all(_dist(p, q) > 1e-5 for q in pts):
            pts.append(p)

    # Analytic line/circle/arc pairs
    if isinstance(ent_a, (Line2D, Wall2D)) and isinstance(ent_b, (Line2D, Wall2D)) and getattr(ent_a, "bulge", 0.0) == 0.0 and getattr(ent_b, "bulge", 0.0) == 0.0:
        hit = intersect_lines(ent_a.start, ent_a.end, ent_b.start, ent_b.end)
        return [hit] if hit else []

    if isinstance(ent_a, (Line2D, Wall2D)) and isinstance(ent_b, (Circle2D, Arc2D)) and getattr(ent_a, "bulge", 0.0) == 0.0:
        for p in intersect_line_circle(ent_a.start, ent_a.end, ent_b.center, ent_b.radius_m):
            if isinstance(ent_b, Circle2D) or angle_in_arc(math.atan2(p[1] - ent_b.center[1], p[0] - ent_b.center[0]), ent_b.start_deg, ent_b.end_deg):
                _dedup_append(p)
        return pts

    if isinstance(ent_b, (Line2D, Wall2D)) and isinstance(ent_a, (Circle2D, Arc2D)) and getattr(ent_b, "bulge", 0.0) == 0.0:
        return intersect_entities(ent_b, ent_a)

    if isinstance(ent_a, (Circle2D, Arc2D)) and isinstance(ent_b, (Circle2D, Arc2D)):
        for p in intersect_circles(ent_a.center, ent_a.radius_m, ent_b.center, ent_b.radius_m):
            ok_a = isinstance(ent_a, Circle2D) or angle_in_arc(math.atan2(p[1] - ent_a.center[1], p[0] - ent_a.center[0]), ent_a.start_deg, ent_a.end_deg)
            ok_b = isinstance(ent_b, Circle2D) or angle_in_arc(math.atan2(p[1] - ent_b.center[1], p[0] - ent_b.center[0]), ent_b.start_deg, ent_b.end_deg)
            if ok_a and ok_b:
                _dedup_append(p)
        return pts

    segs_a = _entity_segments(ent_a)
    segs_b = _entity_segments(ent_b)
    if isinstance(ent_b, Circle2D):
        for a0, a1 in segs_a:
            for p in intersect_line_circle(a0, a1, ent_b.center, ent_b.radius_m):
                _dedup_append(p)
        return pts
    if isinstance(ent_a, Circle2D):
        return intersect_entities(ent_b, ent_a)

    for a0, a1 in segs_a:
        for b0, b1 in segs_b:
            hit = intersect_lines(a0, a1, b0, b1)
            if hit is not None:
                _dedup_append(hit)
    return pts


def offset_polyline(
    points: Sequence[Point2D],
    distance_m: float,
    side_point: Point2D | None = None,
    closed: bool = False,
) -> list[Point2D]:
    """Offset an open or closed polyline by distance_m toward side_point (or left normal)."""
    if len(points) < 2:
        return [(float(p[0]), float(p[1])) for p in points]
    dist = abs(float(distance_m))
    if dist <= LINEAR_TOL_M:
        return [(float(p[0]), float(p[1])) for p in points]

    # Determine sign (+1 = left normal, -1 = right normal) from side_point
    sign = 1.0
    if side_point is not None:
        best_d2 = float("inf")
        for i in range(len(points) - 1):
            x0, y0 = points[i]
            x1, y1 = points[i + 1]
            dx, dy = x1 - x0, y1 - y0
            l2 = dx * dx + dy * dy
            if l2 <= 1e-12:
                continue
            t = max(0.0, min(1.0, ((side_point[0] - x0) * dx + (side_point[1] - y0) * dy) / l2))
            px, py = x0 + t * dx, y0 + t * dy
            d2 = (side_point[0] - px) ** 2 + (side_point[1] - py) ** 2
            if d2 < best_d2:
                best_d2 = d2
                cross_val = _cross(dx, dy, side_point[0] - x0, side_point[1] - y0)
                sign = 1.0 if cross_val >= 0.0 else -1.0

    if closed and len(points) >= 3:
        poly = Polygon(points)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.is_empty:
            # Determine if side_point is inside or outside
            if side_point is not None:
                from shapely.geometry import Point as ShPoint

                is_inside = poly.contains(ShPoint(side_point))
                buf_dist = -dist if is_inside else dist
            else:
                buf_dist = dist * sign
            res = poly.buffer(buf_dist, join_style="mitre", mitre_limit=5.0)
            if not res.is_empty:
                geom = res.geoms[0] if hasattr(res, "geoms") else res
                coords = list(geom.exterior.coords)
                return [(float(c[0]), float(c[1])) for c in coords[:-1]]

    # Analytic mitered open-polyline offset
    segs: list[tuple[Point2D, Point2D, Point2D]] = []
    for i in range(len(points) - 1):
        p0 = (float(points[i][0]), float(points[i][1]))
        p1 = (float(points[i + 1][0]), float(points[i + 1][1]))
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        if L <= LINEAR_TOL_M:
            continue
        nx, ny = (-dy / L) * sign * dist, (dx / L) * sign * dist
        segs.append(((p0[0] + nx, p0[1] + ny), (p1[0] + nx, p1[1] + ny), (dx / L, dy / L)))
    if not segs:
        return [(float(p[0]), float(p[1])) for p in points]

    out: list[Point2D] = [segs[0][0]]
    for i in range(len(segs) - 1):
        a0, a1, _ = segs[i]
        b0, b1, _ = segs[i + 1]
        inter = intersect_lines(a0, a1, b0, b1, segment_a=False, segment_b=False)
        if inter is not None and _dist(a1, inter) < 10.0 * dist:
            out.append(inter)
        else:
            out.append(a1)
            out.append(b0)
    out.append(segs[-1][1])
    return out


def _dedup_sorted_params(raw_params: Sequence[float], lo: float, hi: float, eps: float = 1e-6) -> list[float]:
    cleaned = [lo]
    for val in sorted(raw_params):
        if val <= lo + eps or val >= hi - eps:
            continue
        if abs(val - cleaned[-1]) > eps:
            cleaned.append(val)
    if abs(hi - cleaned[-1]) > eps:
        cleaned.append(hi)
    else:
        cleaned[-1] = hi
    return cleaned


def trim_entity_split(target: Any, cutting_entities: Sequence[Any], pick_point: Point2D) -> list[Any]:
    """Trim the sub-segment of target closest to pick_point, returning 1 or 2 resulting pieces.

    An interior cut (between two cutting intersections) splits the entity and retains BOTH
    the left piece ``[0..t_a]`` and the right piece ``[t_b..1]``.
    """
    hits: list[Point2D] = []
    for cutter in cutting_entities:
        if getattr(cutter, "entity_id", None) == getattr(target, "entity_id", None):
            continue
        hits.extend(intersect_entities(target, cutter))
    if not hits:
        return [deepcopy(target)]

    if isinstance(target, Line2D):
        dx = target.end[0] - target.start[0]
        dy = target.end[1] - target.start[1]
        l2 = dx * dx + dy * dy
        if l2 <= 1e-15:
            return [deepcopy(target)]

        def _param(pt: Point2D) -> float:
            return max(0.0, min(1.0, ((pt[0] - target.start[0]) * dx + (pt[1] - target.start[1]) * dy) / l2))

        ts = _dedup_sorted_params([_param(h) for h in hits], 0.0, 1.0)
        if len(ts) < 3:
            return [deepcopy(target)]
        t_pick = _param(pick_point)
        chosen_idx = 0
        best_dist = float("inf")
        for i in range(len(ts) - 1):
            mid = 0.5 * (ts[i] + ts[i + 1])
            d = abs(t_pick - mid)
            if d < best_dist:
                best_dist = d
                chosen_idx = i

        if chosen_idx == 0:
            out = deepcopy(target)
            t_new = ts[1]
            out.start = (target.start[0] + t_new * dx, target.start[1] + t_new * dy)
            return [out]
        if chosen_idx == len(ts) - 2:
            out = deepcopy(target)
            t_new = ts[-2]
            out.end = (target.start[0] + t_new * dx, target.start[1] + t_new * dy)
            return [out]

        # Interior trim: split & retain BOTH left [0..t_a] and right [t_b..1] pieces
        t_a, t_b = ts[chosen_idx], ts[chosen_idx + 1]
        left = deepcopy(target)
        left.end = (target.start[0] + t_a * dx, target.start[1] + t_a * dy)
        right = deepcopy(target)
        right.entity_id = new_entity_id("line")
        right.dxf_handle = None
        right.start = (target.start[0] + t_b * dx, target.start[1] + t_b * dy)
        return [left, right]

    if isinstance(target, Arc2D):
        s_rad = math.radians(target.start_deg)
        sweep = (_normalize_angle_0_2pi(math.radians(target.end_deg)) - _normalize_angle_0_2pi(s_rad)) % (2.0 * math.pi)
        if sweep <= ANGLE_TOL_RAD:
            sweep = 2.0 * math.pi

        def _arc_rel(pt: Point2D) -> float:
            ang = math.atan2(pt[1] - target.center[1], pt[0] - target.center[0])
            return (_normalize_angle_0_2pi(ang) - _normalize_angle_0_2pi(s_rad)) % (2.0 * math.pi)

        rels = _dedup_sorted_params([r for r in (_arc_rel(h) for h in hits) if r <= sweep + 1e-6], 0.0, sweep)
        if len(rels) < 3:
            return [deepcopy(target)]
        r_pick = _arc_rel(pick_point)
        chosen_idx = min(range(len(rels) - 1), key=lambda i: abs(r_pick - 0.5 * (rels[i] + rels[i + 1])))
        if chosen_idx == 0:
            out = deepcopy(target)
            out.start_deg = math.degrees(s_rad + rels[1])
            return [out]
        if chosen_idx == len(rels) - 2:
            out = deepcopy(target)
            out.end_deg = math.degrees(s_rad + rels[-2])
            return [out]

        r_a, r_b = rels[chosen_idx], rels[chosen_idx + 1]
        left = deepcopy(target)
        left.end_deg = math.degrees(s_rad + r_a)
        right = deepcopy(target)
        right.entity_id = new_entity_id("arc")
        right.dxf_handle = None
        right.start_deg = math.degrees(s_rad + r_b)
        return [left, right]

    return [deepcopy(target)]


def trim_entity(target: Any, cutting_entities: Sequence[Any], pick_point: Point2D) -> Any:
    """Trim the sub-segment of target closest to pick_point between intersections.

    Returns a single entity for end trims, or a 2-element list ``[left, right]`` for interior split trims.
    """
    pieces = trim_entity_split(target, cutting_entities, pick_point)
    return pieces[0] if len(pieces) == 1 else pieces


def extend_entity(target: Any, boundary_entities: Sequence[Any], pick_point: Point2D) -> Any:
    """Extend the endpoint of target closest to pick_point to the nearest boundary intersection."""
    if not isinstance(target, Line2D):
        return deepcopy(target)

    dx = target.end[0] - target.start[0]
    dy = target.end[1] - target.start[1]
    L = math.hypot(dx, dy)
    if L <= LINEAR_TOL_M:
        return deepcopy(target)

    extend_end = _dist(pick_point, target.end) <= _dist(pick_point, target.start)
    candidates: list[tuple[float, Point2D]] = []
    for bnd in boundary_entities:
        if getattr(bnd, "entity_id", None) == target.entity_id:
            continue
        if isinstance(bnd, (Line2D, Wall2D)) and getattr(bnd, "bulge", 0.0) == 0.0:
            hit = intersect_lines(target.start, target.end, bnd.start, bnd.end, segment_a=False, segment_b=True)
            if hit is not None:
                t = ((hit[0] - target.start[0]) * dx + (hit[1] - target.start[1]) * dy) / (L * L)
                if extend_end and t > 1.0 + 1e-6:
                    candidates.append((t - 1.0, hit))
                elif not extend_end and t < -1e-6:
                    candidates.append((-t, hit))
        elif isinstance(bnd, Circle2D):
            for hit in intersect_line_circle(target.start, target.end, bnd.center, bnd.radius_m, segment=False):
                t = ((hit[0] - target.start[0]) * dx + (hit[1] - target.start[1]) * dy) / (L * L)
                if extend_end and t > 1.0 + 1e-6:
                    candidates.append((t - 1.0, hit))
                elif not extend_end and t < -1e-6:
                    candidates.append((-t, hit))
        else:
            for b0, b1 in _entity_segments(bnd):
                hit = intersect_lines(target.start, target.end, b0, b1, segment_a=False, segment_b=True)
                if hit is not None:
                    t = ((hit[0] - target.start[0]) * dx + (hit[1] - target.start[1]) * dy) / (L * L)
                    if extend_end and t > 1.0 + 1e-6:
                        candidates.append((t - 1.0, hit))
                    elif not extend_end and t < -1e-6:
                        candidates.append((-t, hit))

    out = deepcopy(target)
    if candidates:
        candidates.sort(key=lambda item: item[0])
        best_pt = candidates[0][1]
        if extend_end:
            out.end = best_pt
        else:
            out.start = best_pt
    return out


def _trim_line_to_point(line: Line2D, corner: Point2D, trim_pt: Point2D) -> Line2D:
    """Keep the endpoint farther from corner and set the nearer endpoint to trim_pt."""
    out = deepcopy(line)
    if _dist(line.start, corner) <= _dist(line.end, corner):
        out.start = trim_pt
    else:
        out.end = trim_pt
    return out


def fillet_lines(line_a: Line2D, line_b: Line2D, radius_m: float) -> tuple[Line2D, Line2D, Arc2D | None]:
    """Fillet two non-parallel lines with radius_m (0.0 => sharp corner trim/extend)."""
    corner = intersect_lines(line_a.start, line_a.end, line_b.start, line_b.end, segment_a=False, segment_b=False)
    if corner is None:
        raise ValueError("Cannot fillet parallel or collinear lines.")
    if radius_m <= LINEAR_TOL_M:
        return _trim_line_to_point(line_a, corner, corner), _trim_line_to_point(line_b, corner, corner), None

    # Unit vectors pointing from corner along the kept portions of line_a and line_b
    far_a = line_a.end if _dist(line_a.end, corner) >= _dist(line_a.start, corner) else line_a.start
    far_b = line_b.end if _dist(line_b.end, corner) >= _dist(line_b.start, corner) else line_b.start
    la = max(1e-9, _dist(corner, far_a))
    lb = max(1e-9, _dist(corner, far_b))
    ua = ((far_a[0] - corner[0]) / la, (far_a[1] - corner[1]) / la)
    ub = ((far_b[0] - corner[0]) / lb, (far_b[1] - corner[1]) / lb)

    cos_ang = max(-0.999999, min(0.999999, _dot(ua[0], ua[1], ub[0], ub[1])))
    theta = math.acos(cos_ang)
    half_theta = 0.5 * theta
    tan_dist = radius_m / math.tan(half_theta)

    t_a = (corner[0] + tan_dist * ua[0], corner[1] + tan_dist * ua[1])
    t_b = (corner[0] + tan_dist * ub[0], corner[1] + tan_dist * ub[1])

    bis_x = ua[0] + ub[0]
    bis_y = ua[1] + ub[1]
    bis_len = max(1e-9, math.hypot(bis_x, bis_y))
    center_dist = radius_m / math.sin(half_theta)
    center = (corner[0] + center_dist * (bis_x / bis_len), corner[1] + center_dist * (bis_y / bis_len))

    ang_a = math.degrees(math.atan2(t_a[1] - center[1], t_a[0] - center[0]))
    ang_b = math.degrees(math.atan2(t_b[1] - center[1], t_b[0] - center[0]))
    # Pick CCW sweep <= 180 deg
    ccw_ab = (ang_b - ang_a) % 360.0
    if ccw_ab <= 180.0:
        start_deg, end_deg = ang_a, ang_b
    else:
        start_deg, end_deg = ang_b, ang_a

    fillet_arc = Arc2D(
        entity_id=new_entity_id("arc"),
        layer=line_a.layer,
        sheet_id=line_a.sheet_id,
        center=center,
        radius_m=float(radius_m),
        start_deg=start_deg,
        end_deg=end_deg,
    )
    return _trim_line_to_point(line_a, corner, t_a), _trim_line_to_point(line_b, corner, t_b), fillet_arc


def chamfer_lines(
    line_a: Line2D,
    line_b: Line2D,
    dist_a: float,
    dist_b: float | None = None,
) -> tuple[Line2D, Line2D, Line2D]:
    """Chamfer two intersecting lines by distances dist_a and dist_b from their corner."""
    db = float(dist_a if dist_b is None else dist_b)
    da = float(dist_a)
    corner = intersect_lines(line_a.start, line_a.end, line_b.start, line_b.end, segment_a=False, segment_b=False)
    if corner is None:
        raise ValueError("Cannot chamfer parallel or collinear lines.")
    far_a = line_a.end if _dist(line_a.end, corner) >= _dist(line_a.start, corner) else line_a.start
    far_b = line_b.end if _dist(line_b.end, corner) >= _dist(line_b.start, corner) else line_b.start
    la = max(1e-9, _dist(corner, far_a))
    lb = max(1e-9, _dist(corner, far_b))
    ua = ((far_a[0] - corner[0]) / la, (far_a[1] - corner[1]) / la)
    ub = ((far_b[0] - corner[0]) / lb, (far_b[1] - corner[1]) / lb)
    p_a = (corner[0] + da * ua[0], corner[1] + da * ua[1])
    p_b = (corner[0] + db * ub[0], corner[1] + db * ub[1])
    chamfer_seg = Line2D(
        entity_id=new_entity_id("line"),
        layer=line_a.layer,
        sheet_id=line_a.sheet_id,
        start=p_a,
        end=p_b,
    )
    return _trim_line_to_point(line_a, corner, p_a), _trim_line_to_point(line_b, corner, p_b), chamfer_seg


def _tx_pt(pt: Point2D, dx: float, dy: float) -> Point2D:
    return (float(pt[0]) + dx, float(pt[1]) + dy)


def _rot_pt(pt: Point2D, pivot: Point2D, angle_deg: float) -> Point2D:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    rx, ry = float(pt[0]) - float(pivot[0]), float(pt[1]) - float(pivot[1])
    return (float(pivot[0]) + rx * c - ry * s, float(pivot[1]) + rx * s + ry * c)


def _scale_pt(pt: Point2D, pivot: Point2D, factor: float) -> Point2D:
    return (
        float(pivot[0]) + (float(pt[0]) - float(pivot[0])) * factor,
        float(pivot[1]) + (float(pt[1]) - float(pivot[1])) * factor,
    )


def _mirror_pt(pt: Point2D, p1: Point2D, p2: Point2D) -> Point2D:
    dx, dy = float(p2[0] - p1[0]), float(p2[1] - p1[1])
    l2 = dx * dx + dy * dy
    if l2 <= 1e-15:
        return (float(pt[0]), float(pt[1]))
    ux, uy = dx / math.sqrt(l2), dy / math.sqrt(l2)
    vx, vy = float(pt[0] - p1[0]), float(pt[1] - p1[1])
    proj = vx * ux + vy * uy
    fx, fy = p1[0] + proj * ux, p1[1] + proj * uy
    return (2.0 * fx - float(pt[0]), 2.0 * fy - float(pt[1]))


def _map_entity_points(entity: Any, fn: Any, *, extra: str | None = None, param: Any = None) -> Any:
    ent = deepcopy(entity)
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        ent.start = fn(ent.start)
        ent.end = fn(ent.end)
        if isinstance(ent, Wall2D) and extra == "mirror":
            ent.bulge = -ent.bulge
        if isinstance(ent, SectionCutMarker2D):
            if ent.path_points:
                ent.path_points = [fn(p) for p in ent.path_points]
            if extra == "rotate" and ent.azimuth_deg is not None:
                ent.azimuth_deg = (float(ent.azimuth_deg) + float(param)) % 360.0
            if extra == "mirror":
                ent.flipped = not ent.flipped
    elif isinstance(ent, Arc2D):
        ent.center = fn(ent.center)
        if extra == "rotate":
            ent.start_deg += float(param)
            ent.end_deg += float(param)
        elif extra == "scale":
            ent.radius_m *= float(param)
        elif extra == "mirror":
            p1, p2 = param
            p_start = (ent.center[0] + ent.radius_m * math.cos(math.radians(ent.start_deg)), ent.center[1] + ent.radius_m * math.sin(math.radians(ent.start_deg)))
            p_end = (ent.center[0] + ent.radius_m * math.cos(math.radians(ent.end_deg)), ent.center[1] + ent.radius_m * math.sin(math.radians(ent.end_deg)))
            c_old = ent.center
            # Mirror points using axis directly (ent.center was already mirrored, recompute from unmirrored or swap)
            ms = fn(p_start)
            me = fn(p_end)
            # Re-center from original not needed if we compute relative to mirrored center:
            # Wait: fn(p_start) used mirrored or axis; fn is _mirror_pt which is stateless!
            ent.start_deg = math.degrees(math.atan2(me[1] - ent.center[1], me[0] - ent.center[0]))
            ent.end_deg = math.degrees(math.atan2(ms[1] - ent.center[1], ms[0] - ent.center[0]))
            _ = c_old
    elif isinstance(ent, (Circle2D, DetailCallout2D)):
        ent.center = fn(ent.center)
        if extra == "scale":
            ent.radius_m *= float(param)
    elif isinstance(ent, Ellipse2D):
        ent.center = fn(ent.center)
        if extra == "rotate":
            ent.major_axis = _rot_pt(ent.major_axis, (0.0, 0.0), float(param))
        elif extra == "scale":
            ent.major_axis = (ent.major_axis[0] * float(param), ent.major_axis[1] * float(param))
    elif isinstance(ent, Polyline2D):
        for v in ent.vertices:
            nx, ny = fn((v.x, v.y))
            v.x, v.y = nx, ny
            if extra == "mirror":
                v.bulge = -v.bulge
    elif isinstance(ent, BSpline2D):
        ent.control_points = [fn(p) for p in ent.control_points]
    elif isinstance(ent, Hatch2D):
        ent.outer_loop = [fn(p) for p in ent.outer_loop]
        ent.islands = [[fn(p) for p in isl] for isl in ent.islands]
    elif isinstance(ent, (Text2D, MText2D)):
        ent.position = fn(ent.position)
        if extra == "rotate":
            ent.rotation_deg += float(param)
        elif extra == "scale":
            ent.height_m *= float(param)
    elif isinstance(ent, BlockInsert):
        ent.insert = fn(ent.insert)
        if extra == "rotate":
            ent.rotation_deg += float(param)
        elif extra == "scale":
            ent.scale_x *= float(param)
            ent.scale_y *= float(param)
    elif isinstance(ent, Dimension2D):
        ent.p1 = fn(ent.p1)
        ent.p2 = fn(ent.p2)
        if ent.p3 is not None:
            ent.p3 = fn(ent.p3)
        if extra == "scale":
            ent.offset_m *= float(param)
    elif isinstance(ent, Leader2D):
        ent.points = [fn(p) for p in ent.points]
    elif isinstance(ent, RevisionCloud2D):
        ent.vertices = [fn(p) for p in ent.vertices]
    return ent


def translate_entity(entity: Any, dx: float, dy: float) -> Any:
    return _map_entity_points(entity, lambda p: _tx_pt(p, dx, dy))


def _pt_in_stretch_window(pt: Point2D, wmin: Point2D, wmax: Point2D, tol: float = 1e-6) -> bool:
    x0, x1 = min(wmin[0], wmax[0]) - tol, max(wmin[0], wmax[0]) + tol
    y0, y1 = min(wmin[1], wmax[1]) - tol, max(wmin[1], wmax[1]) + tol
    return x0 <= float(pt[0]) <= x1 and y0 <= float(pt[1]) <= y1


def stretch_entity(
    entity: Any,
    dx: float,
    dy: float,
    *,
    window_min: Point2D | None = None,
    window_max: Point2D | None = None,
    endpoint_mode: str = "inside_window",
) -> Any:
    """Stretch an entity by shifting selected endpoints/vertices by (dx, dy)."""
    mode = str(endpoint_mode or "inside_window")
    has_win = window_min is not None and window_max is not None

    def _should_move(pt: Point2D, is_start: bool = False, is_end: bool = False) -> bool:
        if mode == "all":
            return True
        if mode == "start":
            return is_start
        if mode == "end":
            return is_end
        if has_win:
            return _pt_in_stretch_window(pt, window_min, window_max)  # type: ignore[arg-type]
        return True

    ent = deepcopy(entity)
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        if _should_move(ent.start, is_start=True, is_end=False):
            ent.start = _tx_pt(ent.start, dx, dy)
        if _should_move(ent.end, is_start=False, is_end=True):
            ent.end = _tx_pt(ent.end, dx, dy)
        if isinstance(ent, SectionCutMarker2D) and ent.path_points:
            n_path = len(ent.path_points)
            ent.path_points = [
                _tx_pt(p, dx, dy) if _should_move(p, is_start=(i == 0), is_end=(i == n_path - 1)) else p
                for i, p in enumerate(ent.path_points)
            ]
    elif isinstance(ent, Polyline2D):
        n = len(ent.vertices)
        for i, v in enumerate(ent.vertices):
            if _should_move((v.x, v.y), is_start=(i == 0), is_end=(i == n - 1)):
                v.x = float(v.x) + dx
                v.y = float(v.y) + dy
    elif isinstance(ent, BSpline2D):
        n = len(ent.control_points)
        ent.control_points = [
            _tx_pt(p, dx, dy) if _should_move(p, is_start=(i == 0), is_end=(i == n - 1)) else p
            for i, p in enumerate(ent.control_points)
        ]
    elif isinstance(ent, Hatch2D):
        ent.outer_loop = [
            _tx_pt(p, dx, dy) if _should_move(p, is_start=(i == 0), is_end=(i == len(ent.outer_loop) - 1)) else p
            for i, p in enumerate(ent.outer_loop)
        ]
        ent.islands = [
            [_tx_pt(p, dx, dy) if _should_move(p) else p for p in isl]
            for isl in ent.islands
        ]
    elif isinstance(ent, Dimension2D):
        if _should_move(ent.p1, is_start=True, is_end=False):
            ent.p1 = _tx_pt(ent.p1, dx, dy)
        if _should_move(ent.p2, is_start=False, is_end=True):
            ent.p2 = _tx_pt(ent.p2, dx, dy)
        if ent.p3 is not None and _should_move(ent.p3):
            ent.p3 = _tx_pt(ent.p3, dx, dy)
    elif isinstance(ent, Leader2D):
        n = len(ent.points)
        ent.points = [
            _tx_pt(p, dx, dy) if _should_move(p, is_start=(i == 0), is_end=(i == n - 1)) else p
            for i, p in enumerate(ent.points)
        ]
    elif isinstance(ent, RevisionCloud2D):
        ent.vertices = [_tx_pt(p, dx, dy) if _should_move(p) else p for p in ent.vertices]
    elif isinstance(ent, (Circle2D, Arc2D, DetailCallout2D, Ellipse2D)):
        if _should_move(ent.center, is_start=True, is_end=True):
            ent.center = _tx_pt(ent.center, dx, dy)
    elif isinstance(ent, (Text2D, MText2D)):
        if _should_move(ent.position, is_start=True, is_end=True):
            ent.position = _tx_pt(ent.position, dx, dy)
    elif isinstance(ent, BlockInsert):
        if _should_move(ent.insert, is_start=True, is_end=True):
            ent.insert = _tx_pt(ent.insert, dx, dy)
    return ent


def rotate_entity(entity: Any, pivot: Point2D, angle_deg: float) -> Any:
    return _map_entity_points(entity, lambda p: _rot_pt(p, pivot, angle_deg), extra="rotate", param=angle_deg)


def scale_entity(entity: Any, pivot: Point2D, factor: float) -> Any:
    if factor <= 0.0:
        raise ValueError("scale factor must be > 0.")
    return _map_entity_points(entity, lambda p: _scale_pt(p, pivot, factor), extra="scale", param=factor)


def mirror_entity(entity: Any, axis_p1: Point2D, axis_p2: Point2D) -> Any:
    if isinstance(entity, Arc2D):
        # Compute start/end points before mirroring center
        s_pt = (
            entity.center[0] + entity.radius_m * math.cos(math.radians(entity.start_deg)),
            entity.center[1] + entity.radius_m * math.sin(math.radians(entity.start_deg)),
        )
        e_pt = (
            entity.center[0] + entity.radius_m * math.cos(math.radians(entity.end_deg)),
            entity.center[1] + entity.radius_m * math.sin(math.radians(entity.end_deg)),
        )
        ent = deepcopy(entity)
        ent.center = _mirror_pt(entity.center, axis_p1, axis_p2)
        ms = _mirror_pt(s_pt, axis_p1, axis_p2)
        me = _mirror_pt(e_pt, axis_p1, axis_p2)
        ent.start_deg = math.degrees(math.atan2(me[1] - ent.center[1], me[0] - ent.center[0]))
        ent.end_deg = math.degrees(math.atan2(ms[1] - ent.center[1], ms[0] - ent.center[0]))
        return ent
    return _map_entity_points(entity, lambda p: _mirror_pt(p, axis_p1, axis_p2), extra="mirror", param=(axis_p1, axis_p2))


def rectangular_array(
    entities: Sequence[Any],
    rows: int,
    cols: int,
    row_spacing_m: float,
    col_spacing_m: float,
) -> list[Any]:
    """Generate a rectangular array of copied entities (excluding the original (0, 0) cell)."""
    clones: list[Any] = []
    for r in range(rows):
        for c in range(cols):
            if r == 0 and c == 0:
                continue
            dx = c * col_spacing_m
            dy = r * row_spacing_m
            for ent in entities:
                cloned = translate_entity(ent, dx, dy)
                cloned.entity_id = new_entity_id(getattr(ent, "kind", "ent"))
                cloned.dxf_handle = None
                clones.append(cloned)
    return clones


def polar_array(
    entities: Sequence[Any],
    center: Point2D,
    count: int,
    total_angle_deg: float = 360.0,
    rotate_items: bool = True,
) -> list[Any]:
    """Generate a polar array of copied entities around center (excluding item 0)."""
    if count < 2:
        return []
    step = total_angle_deg / count if abs(abs(total_angle_deg) - 360.0) <= 1e-6 else total_angle_deg / (count - 1)
    clones: list[Any] = []
    for i in range(1, count):
        ang = i * step
        for ent in entities:
            if rotate_items:
                cloned = rotate_entity(ent, center, ang)
            else:
                # Translate centroid around center without rotating orientation
                cloned = rotate_entity(ent, center, ang)
                if hasattr(cloned, "rotation_deg"):
                    cloned.rotation_deg -= ang
            cloned.entity_id = new_entity_id(getattr(ent, "kind", "ent"))
            cloned.dxf_handle = None
            clones.append(cloned)
    return clones


def _closest_pt_on_segment(p: Point2D, a: Point2D, b: Point2D) -> tuple[Point2D, float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-15:
        return a, _dist(p, a), 0.0
    t_raw = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    t = max(0.0, min(1.0, t_raw))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return proj, _dist(p, proj), t_raw


OSNAP_MODE_WEIGHTS: dict[str, float] = {
    "endpoint": 0.0,
    "center": 0.01,
    "intersection": 0.01,
    "midpoint": 0.02,
    "node": 0.02,
    "perpendicular": 0.03,
    "tangent": 0.03,
    "nearest": 0.08,
}


def _evaluate_bspline_point_and_tangent(
    control_points: Sequence[Point2D],
    degree: int,
    knots: Sequence[float] | None,
    weights: Sequence[float] | None,
    u_norm: float,
) -> tuple[Point2D, Point2D]:
    """Evaluate a point and unit tangent on a 2D B-Spline at normalized parameter u_norm in [0, 1]."""
    n = len(control_points)
    if n < 2:
        p0 = (float(control_points[0][0]), float(control_points[0][1])) if n == 1 else (0.0, 0.0)
        return p0, (1.0, 0.0)
    p = max(1, min(int(degree), n - 1))
    knot_vec = list(knots) if knots is not None else _clamped_uniform_knots(n, p)
    if len(knot_vec) != n + p + 1:
        knot_vec = _clamped_uniform_knots(n, p)
    w_vec = list(weights) if weights is not None and len(weights) == n else [1.0] * n
    homog = [(float(pt[0]) * float(w), float(pt[1]) * float(w), float(w)) for pt, w in zip(control_points, w_vec)]
    t_min = knot_vec[p]
    t_max = knot_vec[n]
    span = max(1e-12, t_max - t_min)

    def _eval_at(u_clamped: float) -> Point2D:
        u_val = t_min + span * max(0.0, min(1.0, u_clamped))
        if u_clamped >= 1.0 - 1e-12:
            k = n - 1
        else:
            k = p
            while k < n - 1 and not (knot_vec[k] <= u_val < knot_vec[k + 1]):
                k += 1
        hx, hy, hw = _de_boor(k, u_val, knot_vec, homog, p)
        if abs(hw) <= 1e-12:
            hw = 1.0
        return (hx / hw, hy / hw)

    u_c = max(0.0, min(1.0, float(u_norm)))
    pt = _eval_at(u_c)
    eps = 1e-4
    pa = _eval_at(max(0.0, u_c - eps))
    pb = _eval_at(min(1.0, u_c + eps))
    tx = pb[0] - pa[0]
    ty = pb[1] - pa[1]
    tlen = math.hypot(tx, ty)
    if tlen <= 1e-12:
        return pt, (1.0, 0.0)
    return pt, (tx / tlen, ty / tlen)


def closest_point_and_tangent_on_bspline(
    bspline: BSpline2D,
    query_xy: Point2D,
    *,
    num_samples: int = 96,
) -> tuple[Point2D, Point2D, float, float]:
    """Return `(closest_xy, unit_tangent_xy, u_norm, distance_m)` on a BSpline2D."""
    samples = max(16, int(num_samples))
    pts = evaluate_bspline(bspline.control_points, bspline.degree, bspline.knots, bspline.weights, num_samples=samples)
    if len(pts) < 2:
        p0 = pts[0] if pts else (0.0, 0.0)
        return p0, (1.0, 0.0), 0.0, _dist(query_xy, p0)

    best_u = 0.0
    best_d = float("inf")
    for i in range(len(pts) - 1):
        _proj, d_seg, t_raw = _closest_pt_on_segment(query_xy, pts[i], pts[i + 1])
        if d_seg < best_d:
            best_d = d_seg
            t_seg = max(0.0, min(1.0, t_raw))
            best_u = (i + t_seg) / (len(pts) - 1)

    lo = max(0.0, best_u - 1.5 / (len(pts) - 1))
    hi = min(1.0, best_u + 1.5 / (len(pts) - 1))
    phi = 0.5 * (math.sqrt(5.0) - 1.0)
    for _ in range(18):
        m1 = hi - phi * (hi - lo)
        m2 = lo + phi * (hi - lo)
        p1, _ = _evaluate_bspline_point_and_tangent(bspline.control_points, bspline.degree, bspline.knots, bspline.weights, m1)
        p2, _ = _evaluate_bspline_point_and_tangent(bspline.control_points, bspline.degree, bspline.knots, bspline.weights, m2)
        if _dist(query_xy, p1) < _dist(query_xy, p2):
            hi = m2
        else:
            lo = m1
    u_star = 0.5 * (lo + hi)
    p_star, tang_star = _evaluate_bspline_point_and_tangent(
        bspline.control_points, bspline.degree, bspline.knots, bspline.weights, u_star
    )
    return p_star, tang_star, u_star, _dist(query_xy, p_star)


def closest_point_and_tangent_on_ellipse(
    ellipse: Ellipse2D,
    query_xy: Point2D,
    *,
    num_samples: int = 96,
) -> tuple[Point2D, Point2D, float, float]:
    """Return `(closest_xy, unit_tangent_xy, param_t, distance_m)` on an Ellipse2D."""
    a = math.hypot(ellipse.major_axis[0], ellipse.major_axis[1])
    b = a * ellipse.ratio
    ang0 = math.atan2(ellipse.major_axis[1], ellipse.major_axis[0])
    c0, s0 = math.cos(ang0), math.sin(ang0)

    def _eval_ell(t_val: float) -> tuple[Point2D, Point2D]:
        ct, st = math.cos(t_val), math.sin(t_val)
        lx, ly = a * ct, b * st
        px = ellipse.center[0] + lx * c0 - ly * s0
        py = ellipse.center[1] + lx * s0 + ly * c0
        dlx, dly = -a * st, b * ct
        tx = dlx * c0 - dly * s0
        ty = dlx * s0 + dly * c0
        tl = math.hypot(tx, ty)
        return (px, py), ((tx / tl, ty / tl) if tl > 1e-12 else (1.0, 0.0))

    n_steps = max(16, int(num_samples))
    t0 = float(ellipse.start_param)
    t1 = float(ellipse.end_param)
    pts = [_eval_ell(t0 + (t1 - t0) * (i / n_steps))[0] for i in range(n_steps + 1)]
    best_t = t0
    best_d = float("inf")
    for i in range(n_steps):
        _proj, d_seg, t_raw = _closest_pt_on_segment(query_xy, pts[i], pts[i + 1])
        if d_seg < best_d:
            best_d = d_seg
            t_seg = max(0.0, min(1.0, t_raw))
            best_t = t0 + (t1 - t0) * ((i + t_seg) / n_steps)

    step_t = abs(t1 - t0) / n_steps
    lo = max(min(t0, t1), best_t - 1.5 * step_t)
    hi = min(max(t0, t1), best_t + 1.5 * step_t)
    phi = 0.5 * (math.sqrt(5.0) - 1.0)
    for _ in range(18):
        m1 = hi - phi * (hi - lo)
        m2 = lo + phi * (hi - lo)
        p1, _ = _eval_ell(m1)
        p2, _ = _eval_ell(m2)
        if _dist(query_xy, p1) < _dist(query_xy, p2):
            hi = m2
        else:
            lo = m1
    t_star = 0.5 * (lo + hi)
    p_star, tang_star = _eval_ell(t_star)
    return p_star, tang_star, t_star, _dist(query_xy, p_star)

_OSNAP_INDEX_CACHE: OrderedDict[tuple[Any, ...], "OsnapSpatialIndex"] = OrderedDict()
_OSNAP_INDEX_CACHE_MAX = 16


def _entity_aabb(ent: Any) -> tuple[float, float, float, float] | None:
    if isinstance(ent, SectionCutMarker2D):
        pts = list(ent.path_points) if ent.path_points else [ent.start, ent.end]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, (Line2D, Wall2D)):
        return (
            min(ent.start[0], ent.end[0]),
            min(ent.start[1], ent.end[1]),
            max(ent.start[0], ent.end[0]),
            max(ent.start[1], ent.end[1]),
        )
    if isinstance(ent, Polyline2D):
        xs = [v.x for v in ent.vertices]
        ys = [v.y for v in ent.vertices]
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
        r = float(ent.radius_m)
        return (ent.center[0] - r, ent.center[1] - r, ent.center[0] + r, ent.center[1] + r)
    if isinstance(ent, Ellipse2D):
        r = math.hypot(ent.major_axis[0], ent.major_axis[1])
        return (ent.center[0] - r, ent.center[1] - r, ent.center[0] + r, ent.center[1] + r)
    if isinstance(ent, BSpline2D):
        xs = [p[0] for p in ent.control_points]
        ys = [p[1] for p in ent.control_points]
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, (Text2D, MText2D)):
        return (ent.position[0], ent.position[1], ent.position[0], ent.position[1])
    if isinstance(ent, BlockInsert):
        return (ent.insert[0], ent.insert[1], ent.insert[0], ent.insert[1])
    if isinstance(ent, Dimension2D):
        xs = [ent.p1[0], ent.p2[0]] + ([ent.p3[0]] if ent.p3 is not None else [])
        ys = [ent.p1[1], ent.p2[1]] + ([ent.p3[1]] if ent.p3 is not None else [])
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, Leader2D):
        xs = [p[0] for p in ent.points]
        ys = [p[1] for p in ent.points]
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, Hatch2D):
        xs = [p[0] for p in ent.outer_loop]
        ys = [p[1] for p in ent.outer_loop]
        return (min(xs), min(ys), max(xs), max(ys))
    if isinstance(ent, RevisionCloud2D):
        xs = [p[0] for p in ent.vertices]
        ys = [p[1] for p in ent.vertices]
        return (min(xs), min(ys), max(xs), max(ys))
    return None


class OsnapSpatialIndex:
    """Uniform 2D grid hash index accelerating solve_osnap to sub-millisecond lookups at 25k+ entities."""

    def __init__(self, entities: Sequence[Any], cell_size_m: float = 2.0) -> None:
        self.entities: list[Any] = list(entities)
        self.cell_size_m: float = max(0.25, float(cell_size_m))
        self.grid: dict[tuple[int, int], list[int]] = {}
        self.oversized: list[int] = []
        inv = 1.0 / self.cell_size_m
        for idx, ent in enumerate(self.entities):
            bb = _entity_aabb(ent)
            if bb is None:
                continue
            gx0 = int(math.floor(bb[0] * inv))
            gy0 = int(math.floor(bb[1] * inv))
            gx1 = int(math.floor(bb[2] * inv))
            gy1 = int(math.floor(bb[3] * inv))
            if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 400:
                self.oversized.append(idx)
                continue
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    self.grid.setdefault((gx, gy), []).append(idx)

    @classmethod
    def from_entities(cls, entities: Sequence[Any], *, cell_size_m: float = 2.0) -> "OsnapSpatialIndex":
        return cls(entities, cell_size_m=cell_size_m)

    def query(self, x: float, y: float, tolerance_m: float) -> list[Any]:
        inv = 1.0 / self.cell_size_m
        gx0 = int(math.floor((x - tolerance_m) * inv))
        gy0 = int(math.floor((y - tolerance_m) * inv))
        gx1 = int(math.floor((x + tolerance_m) * inv))
        gy1 = int(math.floor((y + tolerance_m) * inv))
        seen: set[int] = set(self.oversized)
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                bucket = self.grid.get((gx, gy))
                if bucket:
                    seen.update(bucket)
        return [self.entities[i] for i in seen]


def _get_cached_osnap_index(entities: Sequence[Any], doc_hash: str | None = None) -> OsnapSpatialIndex | None:
    if doc_hash is not None:
        key: tuple[Any, ...] = ("doc", doc_hash, len(entities))
    elif len(entities) > 400:
        first_id = getattr(entities[0], "entity_id", None)
        mid_id = getattr(entities[len(entities) // 2], "entity_id", None)
        last_id = getattr(entities[-1], "entity_id", None)
        key = ("seq", id(entities), len(entities), first_id, mid_id, last_id)
    else:
        return None
    cached = _OSNAP_INDEX_CACHE.get(key)
    if cached is not None:
        _OSNAP_INDEX_CACHE.move_to_end(key)
        return cached
    idx = OsnapSpatialIndex.from_entities(entities)
    _OSNAP_INDEX_CACHE[key] = idx
    while len(_OSNAP_INDEX_CACHE) > _OSNAP_INDEX_CACHE_MAX:
        _OSNAP_INDEX_CACHE.popitem(last=False)
    return idx


def solve_osnap(
    cursor_xy: Point2D,
    entities: Sequence[Any],
    modes: Sequence[str] | None = None,
    tolerance_m: float = 0.25,
    ref_point: Point2D | None = None,
    *,
    spatial_index: OsnapSpatialIndex | None = None,
    doc_hash: str | None = None,
) -> OsnapHit | None:
    """Exact float64 OSNAP solver with unified deterministic scoring & spatial index acceleration."""
    active_modes = list(modes) if modes is not None else [
        "endpoint",
        "intersection",
        "midpoint",
        "center",
        "perpendicular",
        "tangent",
        "node",
        "nearest",
    ]
    priority = {m: idx for idx, m in enumerate(active_modes)}
    candidates: list[tuple[float, int, float, float, float, str, OsnapHit]] = []
    tol = max(1e-6, float(tolerance_m))

    def _add(mode: str, pt: Point2D, eid: str) -> None:
        if mode not in priority:
            return
        d = _dist(cursor_xy, pt)
        if d <= tol:
            score = d + OSNAP_MODE_WEIGHTS.get(mode, 0.05)
            candidates.append((
                round(score, 12),
                priority[mode],
                round(d, 12),
                round(float(pt[0]), 12),
                round(float(pt[1]), 12),
                eid,
                OsnapHit(point=pt, mode=mode, entity_id=eid, distance_m=d),
            ))

    eff_index = spatial_index or _get_cached_osnap_index(entities, doc_hash=doc_hash)
    search_entities = eff_index.query(cursor_xy[0], cursor_xy[1], tol) if eff_index is not None else entities

    nearby_for_inter: list[Any] = []
    for ent in search_entities:
        eid = getattr(ent, "entity_id", "")
        if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
            _add("endpoint", ent.start, eid)
            _add("endpoint", ent.end, eid)
            _add("midpoint", (0.5 * (ent.start[0] + ent.end[0]), 0.5 * (ent.start[1] + ent.end[1])), eid)
            proj, d_seg, _ = _closest_pt_on_segment(cursor_xy, ent.start, ent.end)
            if d_seg <= tol:
                nearby_for_inter.append(ent)
                _add("nearest", proj, eid)
            if "perpendicular" in priority and ref_point is not None:
                dx, dy = ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]
                l2 = dx * dx + dy * dy
                if l2 > 1e-15:
                    t = ((ref_point[0] - ent.start[0]) * dx + (ref_point[1] - ent.start[1]) * dy) / l2
                    if 0.0 <= t <= 1.0:
                        perp_pt = (ent.start[0] + t * dx, ent.start[1] + t * dy)
                        _add("perpendicular", perp_pt, eid)
        elif isinstance(ent, Polyline2D):
            for idx, v in enumerate(ent.vertices):
                _add("endpoint", (v.x, v.y), eid)
                if idx < len(ent.vertices) - 1 or ent.closed:
                    v_next = ent.vertices[(idx + 1) % len(ent.vertices)]
                    _add("midpoint", (0.5 * (v.x + v_next.x), 0.5 * (v.y + v_next.y)), eid)
                    proj, d_seg, _ = _closest_pt_on_segment(cursor_xy, (v.x, v.y), (v_next.x, v_next.y))
                    if d_seg <= tol:
                        nearby_for_inter.append(ent)
                        _add("nearest", proj, eid)
        elif isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
            _add("center", ent.center, eid)
            dc = _dist(cursor_xy, ent.center)
            if abs(dc - ent.radius_m) <= tol:
                nearby_for_inter.append(ent)
                if dc > 1e-9:
                    ux, uy = (cursor_xy[0] - ent.center[0]) / dc, (cursor_xy[1] - ent.center[1]) / dc
                    near_pt = (ent.center[0] + ent.radius_m * ux, ent.center[1] + ent.radius_m * uy)
                    if isinstance(ent, (Circle2D, DetailCallout2D)) or angle_in_arc(math.atan2(uy, ux), ent.start_deg, ent.end_deg):
                        _add("nearest", near_pt, eid)
            if isinstance(ent, Arc2D):
                s_rad = math.radians(ent.start_deg)
                e_rad = math.radians(ent.end_deg)
                sweep = (_normalize_angle_0_2pi(e_rad) - _normalize_angle_0_2pi(s_rad)) % (2.0 * math.pi)
                if sweep <= ANGLE_TOL_RAD:
                    sweep = 2.0 * math.pi
                m_rad = s_rad + 0.5 * sweep
                _add("endpoint", (ent.center[0] + ent.radius_m * math.cos(s_rad), ent.center[1] + ent.radius_m * math.sin(s_rad)), eid)
                _add("endpoint", (ent.center[0] + ent.radius_m * math.cos(e_rad), ent.center[1] + ent.radius_m * math.sin(e_rad)), eid)
                _add("midpoint", (ent.center[0] + ent.radius_m * math.cos(m_rad), ent.center[1] + ent.radius_m * math.sin(m_rad)), eid)
        elif isinstance(ent, BSpline2D):
            pts = evaluate_bspline(ent.control_points, ent.degree, ent.knots, ent.weights, num_samples=32)
            if len(pts) >= 2:
                _add("endpoint", pts[0], eid)
                _add("endpoint", pts[-1], eid)
                _add("midpoint", pts[len(pts) // 2], eid)
                best_proj, tang_vec, _u_star, min_d = closest_point_and_tangent_on_bspline(ent, cursor_xy)
                if min_d <= tol:
                    nearby_for_inter.append(ent)
                    _add("nearest", best_proj, eid)
                if "tangent" in priority and ref_point is not None:
                    best_tan_pt: Point2D | None = None
                    best_tan_err = float("inf")
                    for idx_s in range(len(pts)):
                        u_s = idx_s / (len(pts) - 1)
                        p_s, t_s = _evaluate_bspline_point_and_tangent(
                            ent.control_points, ent.degree, ent.knots, ent.weights, u_s
                        )
                        vx, vy = p_s[0] - ref_point[0], p_s[1] - ref_point[1]
                        vl = math.hypot(vx, vy)
                        if vl <= 1e-6:
                            continue
                        cross_err = abs((vx / vl) * t_s[1] - (vy / vl) * t_s[0])
                        if cross_err < 0.08 and _dist(cursor_xy, p_s) <= tol and cross_err < best_tan_err:
                            best_tan_err = cross_err
                            best_tan_pt = p_s
                    if best_tan_pt is not None:
                        _add("tangent", best_tan_pt, eid)
                    elif min_d <= tol and abs((best_proj[0] - ref_point[0]) * tang_vec[1] - (best_proj[1] - ref_point[1]) * tang_vec[0]) <= 0.15 * max(1.0, _dist(ref_point, best_proj)):
                        _add("tangent", best_proj, eid)
                elif "tangent" in priority and min_d <= tol:
                    _add("tangent", best_proj, eid)
        elif isinstance(ent, Ellipse2D):
            _add("center", ent.center, eid)
            best_proj, tang_vec, _t_star, min_d = closest_point_and_tangent_on_ellipse(ent, cursor_xy)
            a = math.hypot(ent.major_axis[0], ent.major_axis[1])
            b = a * ent.ratio
            ang0 = math.atan2(ent.major_axis[1], ent.major_axis[0])
            c0, s0 = math.cos(ang0), math.sin(ang0)
            p_start = (
                ent.center[0] + a * math.cos(ent.start_param) * c0 - b * math.sin(ent.start_param) * s0,
                ent.center[1] + a * math.cos(ent.start_param) * s0 + b * math.sin(ent.start_param) * c0,
            )
            p_end = (
                ent.center[0] + a * math.cos(ent.end_param) * c0 - b * math.sin(ent.end_param) * s0,
                ent.center[1] + a * math.cos(ent.end_param) * s0 + b * math.sin(ent.end_param) * c0,
            )
            if abs((ent.end_param - ent.start_param) - 2.0 * math.pi) > 1e-4:
                _add("endpoint", p_start, eid)
                _add("endpoint", p_end, eid)
            else:
                for q_t in (0.0, 0.5 * math.pi, math.pi, 1.5 * math.pi):
                    _add(
                        "midpoint",
                        (
                            ent.center[0] + a * math.cos(q_t) * c0 - b * math.sin(q_t) * s0,
                            ent.center[1] + a * math.cos(q_t) * s0 + b * math.sin(q_t) * c0,
                        ),
                        eid,
                    )
            if min_d <= tol:
                nearby_for_inter.append(ent)
                _add("nearest", best_proj, eid)
            if "tangent" in priority and ref_point is not None:
                best_tan_pt_e: Point2D | None = None
                best_tan_err_e = float("inf")
                for i_s in range(49):
                    t_s = ent.start_param + (ent.end_param - ent.start_param) * (i_s / 48.0)
                    ct, st = math.cos(t_s), math.sin(t_s)
                    p_s = (
                        ent.center[0] + a * ct * c0 - b * st * s0,
                        ent.center[1] + a * ct * s0 + b * st * c0,
                    )
                    dlx, dly = -a * st, b * ct
                    tx, ty = dlx * c0 - dly * s0, dlx * s0 + dly * c0
                    tl = math.hypot(tx, ty)
                    vx, vy = p_s[0] - ref_point[0], p_s[1] - ref_point[1]
                    vl = math.hypot(vx, vy)
                    if tl <= 1e-9 or vl <= 1e-6:
                        continue
                    cross_err = abs((vx / vl) * (ty / tl) - (vy / vl) * (tx / tl))
                    if cross_err < 0.08 and _dist(cursor_xy, p_s) <= tol and cross_err < best_tan_err_e:
                        best_tan_err_e = cross_err
                        best_tan_pt_e = p_s
                if best_tan_pt_e is not None:
                    _add("tangent", best_tan_pt_e, eid)
                elif min_d <= tol and abs((best_proj[0] - ref_point[0]) * tang_vec[1] - (best_proj[1] - ref_point[1]) * tang_vec[0]) <= 0.15 * max(1.0, _dist(ref_point, best_proj)):
                    _add("tangent", best_proj, eid)
            elif "tangent" in priority and min_d <= tol:
                _add("tangent", best_proj, eid)
        elif isinstance(ent, (Text2D, MText2D)):
            _add("node", ent.position, eid)
        elif isinstance(ent, BlockInsert):
            _add("node", ent.insert, eid)

    if "intersection" in priority and len(nearby_for_inter) >= 2:
        for i in range(len(nearby_for_inter)):
            for j in range(i + 1, len(nearby_for_inter)):
                ea, eb = nearby_for_inter[i], nearby_for_inter[j]
                for pt in intersect_entities(ea, eb):
                    _add("intersection", pt, f"{getattr(ea, 'entity_id', '')}+{getattr(eb, 'entity_id', '')}")

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4], item[5]))
    return candidates[0][6]
