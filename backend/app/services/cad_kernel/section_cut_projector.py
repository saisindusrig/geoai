"""Deterministic 3D-to-2D curved, oblique, and multi-named section slicer.

Pure NumPy + Trimesh implementation: NEVER imports OCP, build123d, or ifcopenshell
so it remains strictly isolated from dual-OCCT DLL boundaries inside FastAPI.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import trimesh

from app.services.cad_kernel.geometry import evaluate_bspline
from app.services.cad_kernel.models import (
    BSpline2D,
    CadDocumentV1,
    CadSheetSpec,
    Hatch2D,
    LayerDef,
    Line2D,
    Point2D,
    PolyVertex2D,
    Polyline2D,
    SectionCutMarker2D,
    SectionPlaneSpec,
    SectionSliceResult,
    Text2D,
    new_entity_id,
)
from app.services.design.cad_geometry_engine import build_cad_universal_mesh


def _object_world_matrix_zup(comp: dict[str, Any]) -> np.ndarray:
    """Build 4x4 world matrix in Z-up CAD coordinates matching gltf_export convention."""
    tf = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    center = comp.get("center") or tf.get("position") or [0.0, 0.0, 0.0]
    rot_deg = comp.get("rotation_deg") or tf.get("rotation_deg") or [0.0, 0.0, 0.0]
    scale = tf.get("scale") or comp.get("scale") or [1.0, 1.0, 1.0]

    cx, cy, cz = (float(center[0]), float(center[1]), float(center[2])) if len(center) >= 3 else (0.0, 0.0, 0.0)
    rx, ry, rz = (
        (math.radians(float(rot_deg[0])), math.radians(float(rot_deg[1])), math.radians(float(rot_deg[2])))
        if len(rot_deg) >= 3
        else (0.0, 0.0, 0.0)
    )
    sx, sy, sz = (float(scale[0]), float(scale[1]), float(scale[2])) if len(scale) >= 3 else (1.0, 1.0, 1.0)

    trans_m = trimesh.transformations.translation_matrix([cx, cy, cz])
    rot_m = trimesh.transformations.euler_matrix(rx, ry, rz, axes="sxyz")
    scale_m = np.diag([sx, sy, sz, 1.0])
    return trans_m @ rot_m @ scale_m


def _component_world_mesh(comp: dict[str, Any]) -> trimesh.Trimesh | None:
    """Extract a Z-up world-space trimesh for any universal component."""
    try:
        mesh = build_cad_universal_mesh(comp, strict=False)
    except Exception:
        mesh = None
    if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        dims = comp.get("dimensions") or comp.get("size") or {}
        if isinstance(dims, dict):
            dx = float(dims.get("length_m") or dims.get("width_m") or dims.get("x") or 0.0)
            dy = float(dims.get("depth_m") or dims.get("width_m") or dims.get("y") or 0.0)
            dz = float(dims.get("height_m") or dims.get("thickness_m") or dims.get("z") or 0.0)
            if dx > 1e-4 and dy > 1e-4 and dz > 1e-4:
                mesh = trimesh.creation.box(extents=[dx, dy, dz])
    if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        return None
    world_mesh = mesh.copy()
    world_mesh.apply_transform(_object_world_matrix_zup(comp))
    return world_mesh


def _normalize(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        return fallback.copy()
    return v / n


def _basis_from_plane(plane: SectionPlaneSpec) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (origin, tangent_u, vertical_v, normal_n) right-handed section basis."""
    origin = np.array(plane.origin_xyz_m, dtype=float)
    if plane.normal_3d is not None:
        n = _normalize(np.array(plane.normal_3d, dtype=float), np.array([0.0, 1.0, 0.0]))
    else:
        az = math.radians(float(plane.azimuth_deg))
        pt = math.radians(float(plane.pitch_deg))
        sin_p = math.sin(pt)
        cos_p = math.cos(pt)
        n = _normalize(
            np.array([-math.sin(az) * sin_p, math.cos(az) * sin_p, cos_p], dtype=float),
            np.array([0.0, 1.0, 0.0]),
        )
    if plane.flipped:
        n = -n

    world_up = np.array([0.0, 0.0, 1.0], dtype=float)
    if abs(float(np.dot(n, world_up))) > 0.985:
        world_up = np.array([0.0, 1.0, 0.0], dtype=float)

    u = _normalize(np.cross(world_up, n), np.array([1.0, 0.0, 0.0]))
    v = _normalize(np.cross(n, u), np.array([0.0, 0.0, 1.0]))
    if v[2] < 0.0 and abs(float(np.dot(n, np.array([0.0, 0.0, 1.0])))) < 0.985:
        u = -u
        v = -v
    return origin, u, v, n


def _slice_mesh_segments_on_plane(
    vertices: np.ndarray,
    faces: np.ndarray,
    origin: np.ndarray,
    normal: np.ndarray,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Intersect mesh triangles with plane (p - origin) . normal = 0 -> list of 3D segments."""
    tri_verts = vertices[faces]
    d = np.einsum("fki,i->fk", tri_verts - origin, normal)
    eps = 1e-7
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for f_idx in range(tri_verts.shape[0]):
        df = d[f_idx]
        if (df > eps).all() or (df < -eps).all():
            continue
        pts: list[np.ndarray] = []
        verts = tri_verts[f_idx]
        for i in range(3):
            j = (i + 1) % 3
            di, dj = float(df[i]), float(df[j])
            if abs(di) <= eps:
                pts.append(verts[i])
            if (di > eps and dj < -eps) or (di < -eps and dj > eps):
                t = di / (di - dj)
                pts.append(verts[i] + t * (verts[j] - verts[i]))
        if len(pts) >= 2:
            unique_pts: list[np.ndarray] = []
            for p in pts:
                if not any(float(np.linalg.norm(p - q)) < 1e-6 for q in unique_pts):
                    unique_pts.append(p)
            if len(unique_pts) >= 2:
                segments.append((unique_pts[0], unique_pts[1]))
    return segments


def _stitch_segments_2d(
    segments_2d: list[tuple[Point2D, Point2D]],
    *,
    tol: float = 1e-3,
) -> tuple[list[list[Point2D]], list[list[Point2D]]]:
    """Stitch 2D cut segments into closed loops and open polylines."""
    remaining = list(segments_2d)
    closed_loops: list[list[Point2D]] = []
    open_chains: list[list[Point2D]] = []

    def dist(a: Point2D, b: Point2D) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    while remaining:
        p0, p1 = remaining.pop(0)
        chain: list[Point2D] = [p0, p1]
        changed = True
        while changed and remaining:
            changed = False
            for idx, (a, b) in enumerate(remaining):
                if dist(chain[-1], a) <= tol:
                    chain.append(b)
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[-1], b) <= tol:
                    chain.append(a)
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[0], b) <= tol:
                    chain.insert(0, a)
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[0], a) <= tol:
                    chain.insert(0, b)
                    remaining.pop(idx)
                    changed = True
                    break

        if len(chain) >= 3 and dist(chain[0], chain[-1]) <= tol * 5.0:
            if dist(chain[0], chain[-1]) > 1e-6:
                chain[-1] = chain[0]
            closed_loops.append(chain)
        elif len(chain) >= 3 and len(closed_loops) == 0 and len(segments_2d) >= 3:
            if dist(chain[0], chain[-1]) <= 0.15:
                closed_loops.append(chain + [chain[0]])
            else:
                open_chains.append(chain)
        else:
            open_chains.append(chain)

    return closed_loops, open_chains


def _polygon_area_2d(pts: Sequence[Point2D]) -> float:
    if len(pts) < 3:
        return 0.0
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _loop_without_duplicate_end(pts: Sequence[Point2D]) -> list[Point2D]:
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-5:
        return list(pts[:-1])
    return list(pts)


def _to_vertices(pts: Sequence[Point2D]) -> list[PolyVertex2D]:
    return [PolyVertex2D(x=float(x), y=float(y)) for x, y in pts]


def _build_curved_or_multiseg_strips(plane: SectionPlaneSpec) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]]:
    """Build unfolded strips: (seg_start_3d, u, v, n, s_start, seg_len)."""
    pts = list(plane.path_points_xy)
    if plane.is_curved and len(pts) >= 3:
        deg = min(plane.spline_degree, max(1, len(pts) - 1))
        sampled = evaluate_bspline(pts, degree=deg, num_samples=max(16, len(pts) * 6))
    elif len(pts) >= 2:
        sampled = pts
    else:
        return []

    strips: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]] = []
    s_acc = 0.0
    z0 = float(plane.origin_xyz_m[2])
    sign = -1.0 if plane.flipped else 1.0
    for idx in range(len(sampled) - 1):
        a = np.array([float(sampled[idx][0]), float(sampled[idx][1]), z0], dtype=float)
        b = np.array([float(sampled[idx + 1][0]), float(sampled[idx + 1][1]), z0], dtype=float)
        seg = b - a
        seg_len = float(np.linalg.norm(seg[:2]))
        if seg_len < 1e-6:
            continue
        u = seg / seg_len
        n = sign * np.array([-u[1], u[0], 0.0], dtype=float)
        v = np.array([0.0, 0.0, 1.0], dtype=float)
        strips.append((a, u, v, n, s_acc, seg_len))
        s_acc += seg_len
    return strips


def slice_components_by_section_plane(
    components: Sequence[dict[str, Any]],
    plane: SectionPlaneSpec,
    *,
    target_sheet_id: str | None = None,
    plan_sheet_id: str | None = None,
) -> SectionSliceResult:
    """Slice 3D components along an oblique, multi-segment, or curved BSpline section plane."""
    sheet_id = target_sheet_id or plane.sheet_id or f"sheet-sec-{plane.section_label.lower()}"
    marker_sheet_id = plan_sheet_id or "sheet-plan-1"

    cut_hatches: list[Hatch2D] = []
    cut_polylines: list[Polyline2D] = []
    silhouette_lines: list[Line2D] = []
    curved_splines: list[BSpline2D] = []
    datum_texts: list[Text2D] = []
    sliced_component_ids: list[str] = []

    all_x: list[float] = []
    all_y: list[float] = []
    z_levels: set[float] = set()
    total_cut_area = 0.0
    unfolded_length = 0.0

    strips = _build_curved_or_multiseg_strips(plane) if (plane.is_curved or len(plane.path_points_xy) >= 2) else []

    if strips:
        unfolded_length = sum(st[5] for st in strips)
        marker_pts = list(plane.path_points_xy)
        if plane.is_curved and len(marker_pts) >= 3:
            curved_splines.append(
                BSpline2D(
                    entity_id=new_entity_id("bsp"),
                    layer="A-ANNO-SYMB",
                    sheet_id=marker_sheet_id,
                    control_points=marker_pts,
                    degree=min(plane.spline_degree, len(marker_pts) - 1),
                    closed=False,
                )
            )

        for idx, comp in enumerate(components):
            comp_id = str(comp.get("id") or f"comp-{idx + 1}")
            world_mesh = _component_world_mesh(comp)
            if world_mesh is None:
                continue
            verts = np.asarray(world_mesh.vertices, dtype=float)
            faces = np.asarray(world_mesh.faces, dtype=int)
            comp_segments_2d: list[tuple[Point2D, Point2D]] = []
            for a, u, v, n, s_off, s_len in strips:
                segs_3d = _slice_mesh_segments_on_plane(verts, faces, a, n)
                for p0, p1 in segs_3d:
                    u0 = float(np.dot(p0 - a, u))
                    u1 = float(np.dot(p1 - a, u))
                    v0 = float(np.dot(p0 - a, v))
                    v1 = float(np.dot(p1 - a, v))
                    du = u1 - u0
                    dv = v1 - v0
                    if abs(du) <= 1e-9:
                        if u0 < -1e-4 or u0 > s_len + 1e-4:
                            continue
                        ua = max(0.0, min(s_len, u0))
                        ub = ua
                        va, vb = v0, v1
                    else:
                        t_min, t_max = 0.0, 1.0
                        inside = True
                        for p_val, q_val in ((-du, u0), (du, s_len - u0)):
                            if abs(p_val) <= 1e-12:
                                if q_val < -1e-6:
                                    inside = False
                                    break
                            elif p_val < 0.0:
                                r = q_val / p_val
                                if r > t_min:
                                    t_min = r
                            else:
                                r = q_val / p_val
                                if r < t_max:
                                    t_max = r
                        if not inside or t_min > t_max + 1e-7:
                            continue
                        t_min = max(0.0, min(1.0, t_min))
                        t_max = max(0.0, min(1.0, t_max))
                        ua = max(0.0, min(s_len, u0 + t_min * du))
                        ub = max(0.0, min(s_len, u0 + t_max * du))
                        va = v0 + t_min * dv
                        vb = v0 + t_max * dv
                    pt0 = (round(s_off + ua, 5), round(va, 5))
                    pt1 = (round(s_off + ub, 5), round(vb, 5))
                    if math.hypot(pt1[0] - pt0[0], pt1[1] - pt0[1]) > 1e-5:
                        comp_segments_2d.append((pt0, pt1))

            if comp_segments_2d:
                sliced_component_ids.append(comp_id)
                closed_loops, open_chains = _stitch_segments_2d(comp_segments_2d, tol=0.05)
                if open_chains and bool(getattr(world_mesh, "is_watertight", False)):
                    # When a finite curved section path starts or ends strictly inside a watertight
                    # shell/solid, top and bottom skins terminate cleanly at s=0 and s=unfolded_length.
                    # Connect matching pairs at those two section clip boundaries to close the cut loop.
                    cap_added = False
                    for boundary_s in (0.0, unfolded_length):
                        boundary_pts = sorted(
                            (
                                pt
                                for chain in open_chains
                                for pt in (chain[0], chain[-1])
                                if abs(pt[0] - boundary_s) <= 1e-3
                            ),
                            key=lambda p: p[1],
                        )
                        if len(boundary_pts) >= 2 and len(boundary_pts) % 2 == 0:
                            for bi in range(0, len(boundary_pts), 2):
                                p_lo, p_hi = boundary_pts[bi], boundary_pts[bi + 1]
                                if abs(p_hi[1] - p_lo[1]) > 1e-5:
                                    comp_segments_2d.append((p_lo, p_hi))
                                    cap_added = True
                    if cap_added:
                        closed_loops, open_chains = _stitch_segments_2d(comp_segments_2d, tol=0.05)
                for loop in closed_loops:
                    loop_clean = _loop_without_duplicate_end(loop)
                    if len(loop_clean) >= 3:
                        area = _polygon_area_2d(loop_clean)
                        total_cut_area += area
                        cut_hatches.append(
                            Hatch2D(
                                entity_id=new_entity_id("hatch"),
                                layer="A-SECT-PATT",
                                sheet_id=sheet_id,
                                outer_loop=loop_clean,
                                pattern="ANSI31",
                                scale=1.0,
                                angle_deg=45.0,
                            )
                        )
                        cut_polylines.append(
                            Polyline2D(
                                entity_id=new_entity_id("poly"),
                                layer="A-SECT-MCUT",
                                sheet_id=sheet_id,
                                vertices=_to_vertices(loop_clean),
                                closed=True,
                            )
                        )
                        for px, py in loop_clean:
                            all_x.append(px)
                            all_y.append(py)
                            z_levels.add(round(py, 2))
                for chain in open_chains:
                    if len(chain) >= 2:
                        cut_polylines.append(
                            Polyline2D(
                                entity_id=new_entity_id("poly"),
                                layer="A-SECT-MCUT",
                                sheet_id=sheet_id,
                                vertices=_to_vertices(chain),
                                closed=False,
                            )
                        )
                        for px, py in chain:
                            all_x.append(px)
                            all_y.append(py)
                            z_levels.add(round(py, 2))

            bmin, bmax = world_mesh.bounds
            for a, u, v, n, s_off, s_len in strips:
                corners = np.array(
                    [
                        [bmin[0], bmin[1], bmin[2]],
                        [bmax[0], bmin[1], bmin[2]],
                        [bmax[0], bmax[1], bmin[2]],
                        [bmin[0], bmax[1], bmin[2]],
                        [bmin[0], bmin[1], bmax[2]],
                        [bmax[0], bmin[1], bmax[2]],
                        [bmax[0], bmax[1], bmax[2]],
                        [bmin[0], bmax[1], bmax[2]],
                    ],
                    dtype=float,
                )
                rel = corners - a
                dn = np.einsum("ki,i->k", rel, n)
                if np.min(dn) <= plane.cut_depth_m and np.max(dn) >= -plane.slice_thickness_m:
                    us = np.einsum("ki,i->k", rel, u)
                    vs = np.einsum("ki,i->k", rel, v)
                    u_lo, u_hi = max(0.0, float(np.min(us))), min(s_len, float(np.max(us)))
                    v_lo, v_hi = float(np.min(vs)), float(np.max(vs))
                    if u_hi - u_lo > 0.05 and v_hi - v_lo > 0.05:
                        x_lo, x_hi = round(s_off + u_lo, 4), round(s_off + u_hi, 4)
                        y_lo, y_hi = round(v_lo, 4), round(v_hi, 4)
                        silhouette_lines.extend(
                            [
                                Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(x_lo, y_lo), end=(x_hi, y_lo)),
                                Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(x_hi, y_lo), end=(x_hi, y_hi)),
                                Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(x_hi, y_hi), end=(x_lo, y_hi)),
                                Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(x_lo, y_hi), end=(x_lo, y_lo)),
                            ]
                        )
                        all_x.extend([x_lo, x_hi])
                        all_y.extend([y_lo, y_hi])
    else:
        origin, u, v, n = _basis_from_plane(plane)
        for idx, comp in enumerate(components):
            comp_id = str(comp.get("id") or f"comp-{idx + 1}")
            world_mesh = _component_world_mesh(comp)
            if world_mesh is None:
                continue
            verts = np.asarray(world_mesh.vertices, dtype=float)
            faces = np.asarray(world_mesh.faces, dtype=int)
            segs_3d = _slice_mesh_segments_on_plane(verts, faces, origin, n)
            comp_segments_2d: list[tuple[Point2D, Point2D]] = []
            for p0, p1 in segs_3d:
                pt0 = (round(float(np.dot(p0 - origin, u)), 5), round(float(np.dot(p0 - origin, v)), 5))
                pt1 = (round(float(np.dot(p1 - origin, u)), 5), round(float(np.dot(p1 - origin, v)), 5))
                if math.hypot(pt1[0] - pt0[0], pt1[1] - pt0[1]) > 1e-5:
                    comp_segments_2d.append((pt0, pt1))

            if comp_segments_2d:
                sliced_component_ids.append(comp_id)
                closed_loops, open_chains = _stitch_segments_2d(comp_segments_2d, tol=1e-3)
                for loop in closed_loops:
                    loop_clean = _loop_without_duplicate_end(loop)
                    if len(loop_clean) >= 3:
                        area = _polygon_area_2d(loop_clean)
                        total_cut_area += area
                        cut_hatches.append(
                            Hatch2D(
                                entity_id=new_entity_id("hatch"),
                                layer="A-SECT-PATT",
                                sheet_id=sheet_id,
                                outer_loop=loop_clean,
                                pattern="ANSI31",
                                scale=1.0,
                                angle_deg=45.0,
                            )
                        )
                        cut_polylines.append(
                            Polyline2D(
                                entity_id=new_entity_id("poly"),
                                layer="A-SECT-MCUT",
                                sheet_id=sheet_id,
                                vertices=_to_vertices(loop_clean),
                                closed=True,
                            )
                        )
                        for px, py in loop_clean:
                            all_x.append(px)
                            all_y.append(py)
                            z_levels.add(round(py, 2))
                for chain in open_chains:
                    if len(chain) >= 2:
                        cut_polylines.append(
                            Polyline2D(
                                entity_id=new_entity_id("poly"),
                                layer="A-SECT-MCUT",
                                sheet_id=sheet_id,
                                vertices=_to_vertices(chain),
                                closed=False,
                            )
                        )
                        for px, py in chain:
                            all_x.append(px)
                            all_y.append(py)
                            z_levels.add(round(py, 2))

            rel = verts - origin
            dn = np.einsum("ki,i->k", rel, n)
            if np.min(dn) <= plane.cut_depth_m and np.max(dn) >= -plane.slice_thickness_m:
                mask = (dn >= -plane.slice_thickness_m) & (dn <= plane.cut_depth_m)
                sub = rel[mask] if np.any(mask) else rel
                us = np.einsum("ki,i->k", sub, u)
                vs = np.einsum("ki,i->k", sub, v)
                u_lo, u_hi = round(float(np.min(us)), 4), round(float(np.max(us)), 4)
                v_lo, v_hi = round(float(np.min(vs)), 4), round(float(np.max(vs)), 4)
                if u_hi - u_lo > 0.02 and v_hi - v_lo > 0.02:
                    silhouette_lines.extend(
                        [
                            Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(u_lo, v_lo), end=(u_hi, v_lo)),
                            Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(u_hi, v_lo), end=(u_hi, v_hi)),
                            Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(u_hi, v_hi), end=(u_lo, v_hi)),
                            Line2D(entity_id=new_entity_id("line"), layer="A-ELEV-SILH", sheet_id=sheet_id, start=(u_lo, v_hi), end=(u_lo, v_lo)),
                        ]
                    )
                    all_x.extend([u_lo, u_hi])
                    all_y.extend([v_lo, v_hi])

    if all_x and all_y:
        min_x, max_x = min(all_x), max(all_x)
        min_y, max_y = min(all_y), max(all_y)
        if unfolded_length <= 0.0:
            unfolded_length = max(0.0, max_x - min_x)
        bounds_2d: tuple[float, float, float, float] | None = (min_x, min_y, max_x, max_y)
        datum_levels = sorted({round(min_y, 2), round(max_y, 2)}) if not z_levels else sorted(z_levels)[:6]
        for lvl in datum_levels:
            silhouette_lines.append(
                Line2D(
                    entity_id=new_entity_id("line"),
                    layer="A-ANNO-TEXT",
                    sheet_id=sheet_id,
                    start=(round(min_x - 1.5, 4), lvl),
                    end=(round(max_x + 1.5, 4), lvl),
                )
            )
            datum_texts.append(
                Text2D(
                    entity_id=new_entity_id("txt"),
                    layer="A-ANNO-TEXT",
                    sheet_id=sheet_id,
                    position=(round(min_x - 2.4, 4), round(lvl + 0.12, 4)),
                    text=f"EL {lvl:+.2f} m",
                    height_m=0.35,
                    rotation_deg=0.0,
                )
            )
        datum_texts.append(
            Text2D(
                entity_id=new_entity_id("txt"),
                layer="A-ANNO-TEXT",
                sheet_id=sheet_id,
                position=(round((min_x + max_x) * 0.5, 4), round(min_y - 1.4, 4)),
                text=f"SECTION {plane.section_label} ({plane.scale_label})",
                height_m=0.5,
                rotation_deg=0.0,
            )
        )
    else:
        bounds_2d = None

    if len(plane.path_points_xy) >= 2:
        m_start = plane.path_points_xy[0]
        m_end = plane.path_points_xy[-1]
        path_pts = list(plane.path_points_xy)
    else:
        origin, u, _, _ = _basis_from_plane(plane)
        half = max(6.0, unfolded_length * 0.55)
        m_start = (round(float(origin[0] - u[0] * half), 4), round(float(origin[1] - u[1] * half), 4))
        m_end = (round(float(origin[0] + u[0] * half), 4), round(float(origin[1] + u[1] * half), 4))
        path_pts = [m_start, m_end]

    marker = SectionCutMarker2D(
        entity_id=new_entity_id("seccut"),
        layer="A-ANNO-SYMB",
        sheet_id=marker_sheet_id,
        start=m_start,
        end=m_end,
        section_label=plane.section_label,
        view_direction="left" if plane.flipped else "right",
        path_points=path_pts,
        is_curved=plane.is_curved,
        pitch_deg=plane.pitch_deg,
        azimuth_deg=plane.azimuth_deg,
        flipped=plane.flipped,
        cut_depth_m=plane.cut_depth_m,
    )

    return SectionSliceResult(
        section_id=plane.section_id,
        section_label=plane.section_label,
        sheet_id=sheet_id,
        plane=plane,
        marker=marker,
        cut_hatches=cut_hatches,
        cut_polylines=cut_polylines,
        silhouette_lines=silhouette_lines,
        curved_splines=curved_splines,
        datum_texts=datum_texts,
        sliced_component_ids=sliced_component_ids,
        total_cut_area_m2=round(total_cut_area, 6),
        unfolded_length_m=round(unfolded_length, 6),
        bounds_2d=bounds_2d,
    )


def sync_section_slice_to_document(
    doc: CadDocumentV1,
    slice_result: SectionSliceResult,
    *,
    plan_sheet_id: str | None = None,
) -> CadDocumentV1:
    """Upsert section sheet, cut entities, and plan-view SectionCutMarker2D into a CadDocumentV1."""
    updated = doc.model_copy(deep=True)
    sheet_id = slice_result.sheet_id
    marker_sheet = plan_sheet_id or (updated.sheets[0].sheet_id if updated.sheets else "sheet-plan-0")

    existing_layer_ids = {ly.id for ly in updated.layers}
    for req_id, req_name, req_aci, req_lw in (
        ("A-SECT-PATT", "Section Cut Hatch", 8, 0.18),
        ("A-SECT-MCUT", "Section Cut Boundary", 7, 0.50),
        ("A-ELEV-SILH", "Elevation Silhouettes", 9, 0.18),
        ("A-ANNO-TEXT", "Annotation Text", 2, 0.18),
        ("A-ANNO-SYMB", "Annotation Symbols", 3, 0.25),
    ):
        if req_id not in existing_layer_ids:
            updated.layers.append(
                LayerDef(id=req_id, name=req_name, aci_color=req_aci, lineweight_mm=req_lw)
            )
            existing_layer_ids.add(req_id)

    existing_sheet_ids = {s.sheet_id for s in updated.sheets}
    if sheet_id not in existing_sheet_ids:
        updated.sheets.append(
            CadSheetSpec(
                sheet_id=sheet_id,
                title=f"Section {slice_result.section_label}",
                view_kind="section",
                scale_label=slice_result.plane.scale_label,
            )
        )

    updated.entities = [
        e for e in updated.entities
        if getattr(e, "sheet_id", None) != sheet_id
        and not (
            isinstance(e, SectionCutMarker2D)
            and e.section_label == slice_result.section_label
            and getattr(e, "sheet_id", None) == marker_sheet
        )
    ]

    for h in slice_result.cut_hatches:
        updated.entities.append(h)
    for p in slice_result.cut_polylines:
        updated.entities.append(p)
    for ln in slice_result.silhouette_lines:
        updated.entities.append(ln)
    for sp in slice_result.curved_splines:
        updated.entities.append(sp)
    for txt in slice_result.datum_texts:
        updated.entities.append(txt)
    if slice_result.marker is not None:
        m = slice_result.marker.model_copy(update={"sheet_id": marker_sheet})
        updated.entities.append(m)

    return updated
