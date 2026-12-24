"""Build a multi-layer BIM-grade GLB model with true 2D polygon extrusions, glTF PBR materials, and nested 5-tier hierarchy."""

from __future__ import annotations

import hashlib
import json
import math
import struct
from typing import Any

import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial

from app.services.design.cad_geometry_engine import build_cad_universal_mesh
from app.services.design.geometry_utils import LAYER_COLORS
from app.services.design.layer_taxonomy import classify_layer

_Z_UP_TO_Y_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])

PREVIEW_SKIP_LAYERS = {
    "barrier", "barriers", "drains", "drainage", "facade", "manholes",
    "markings", "rebar_cages", "pt_ducts", "lighting", "bolts_fasteners", "shear_studs",
}


def _earclip_triangulate_2d(raw_pts: list[list[float] | tuple[float, float]]) -> tuple[list[tuple[float, float]], list[tuple[int, int, int]]] | None:
    """Pure-Python 2D simple-polygon ear-clipping triangulator (handles concave I-sections, C-channels, hammerhead caps, NJ barriers)."""
    pts: list[tuple[float, float]] = []
    for p in raw_pts:
        pt = (float(p[0]), float(p[1]))
        if not pts or (abs(pt[0] - pts[-1][0]) > 1e-7 or abs(pt[1] - pts[-1][1]) > 1e-7):
            pts.append(pt)
    if len(pts) >= 2 and abs(pts[0][0] - pts[-1][0]) <= 1e-7 and abs(pts[0][1] - pts[-1][1]) <= 1e-7:
        pts.pop()
    n = len(pts)
    if n < 3:
        return None

    # Signed shoelace area; enforce CCW orientation
    area2 = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    if abs(area2) < 1e-8:
        return None
    if area2 < 0.0:
        pts.reverse()

    def cross2(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    def point_in_tri(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
        c1 = cross2(ax, ay, bx, by, px, py)
        c2 = cross2(bx, by, cx, cy, px, py)
        c3 = cross2(cx, cy, ax, ay, px, py)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    indices = list(range(n))
    tris: list[tuple[int, int, int]] = []
    guard = 0
    max_iters = n * n + 16
    eps = 1e-10

    while len(indices) > 3 and guard < max_iters:
        guard += 1
        m = len(indices)
        ear_found = False
        for k in range(m):
            i_prev = indices[(k - 1) % m]
            i_curr = indices[k]
            i_next = indices[(k + 1) % m]
            ax, ay = pts[i_prev]
            bx, by = pts[i_curr]
            cx, cy = pts[i_next]
            cr = cross2(ax, ay, bx, by, cx, cy)
            if cr <= eps:
                continue
            blocked = False
            for idx_other in indices:
                if idx_other in (i_prev, i_curr, i_next):
                    continue
                px, py = pts[idx_other]
                if point_in_tri(px, py, ax, ay, bx, by, cx, cy):
                    blocked = True
                    break
            if not blocked:
                tris.append((i_prev, i_curr, i_next))
                indices.pop(k)
                ear_found = True
                break
        if not ear_found:
            if eps > -1e-11:
                eps = -1e-11
            else:
                break

    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))
    if not tris:
        return None
    return pts, tris


def _extrude_polygon_mesh(raw_pts: list[list[float] | tuple[float, float]], height: float) -> trimesh.Trimesh | None:
    """Build a watertight 3D extruded prism centered at z in [-height/2, +height/2] with crisp flat-shaded facets."""
    tri_res = _earclip_triangulate_2d(raw_pts)
    if tri_res is None:
        return None
    pts, tris = tri_res
    n = len(pts)
    hz = max(0.005, float(height)) * 0.5

    # Build unmerged per-face vertices so 90-degree steel flanges, webs & hammerhead caps get crisp CAD normals
    verts: list[list[float]] = []
    faces: list[list[int]] = []

    # Top cap (+Z outward)
    for a, b, c in tris:
        base = len(verts)
        verts.append([pts[a][0], pts[a][1], hz])
        verts.append([pts[b][0], pts[b][1], hz])
        verts.append([pts[c][0], pts[c][1], hz])
        faces.append([base, base + 1, base + 2])

    # Bottom cap (-Z outward)
    for a, b, c in tris:
        base = len(verts)
        verts.append([pts[a][0], pts[a][1], -hz])
        verts.append([pts[c][0], pts[c][1], -hz])
        verts.append([pts[b][0], pts[b][1], -hz])
        faces.append([base, base + 1, base + 2])

    # Side walls (CCW loop -> outward normal (dy, -dx, 0))
    for i in range(n):
        j = (i + 1) % n
        x0, y0 = pts[i]
        x1, y1 = pts[j]
        base = len(verts)
        verts.append([x0, y0, -hz])
        verts.append([x1, y1, -hz])
        verts.append([x1, y1, hz])
        verts.append([x0, y0, hz])
        faces.append([base, base + 1, base + 2])
        faces.append([base, base + 2, base + 3])

    return trimesh.Trimesh(
        vertices=np.asarray(verts, dtype=np.float64),
        faces=np.asarray(faces, dtype=np.int64),
        process=False,
    )


def _object_world_matrix_zup(obj: dict) -> np.ndarray:
    """Return the 4x4 Z-up world transform (Translation @ Rotation @ Scale) for an object or component."""
    tf = obj.get("transform") if isinstance(obj.get("transform"), dict) else {}
    rot_mat = np.eye(4, dtype=np.float64)
    rot_deg = obj.get("rotation_deg") if "rotation_deg" in obj else tf.get("rotation_deg")
    rot = obj.get("rotation_z_deg", 0.0)
    if rot_deg is not None:
        axes = "rxyz" if (obj.get("metadata") or {}).get("source") == "assistant_supervised_primitive" else "sxyz"
        rot_mat = trimesh.transformations.euler_matrix(*np.radians(rot_deg), axes=axes)
    elif rot:
        rot_mat = trimesh.transformations.rotation_matrix(np.radians(rot), [0, 0, 1])
    center = obj.get("center") or tf.get("position") or [0.0, 0.0, 0.0]
    trans_mat = trimesh.transformations.translation_matrix(
        [float(center[0]), float(center[1]), float(center[2])]
    )
    scale = tf.get("scale") or obj.get("scale")
    if isinstance(scale, (list, tuple)) and len(scale) >= 3 and any(abs(float(s) - 1.0) > 1e-6 for s in scale[:3]):
        scale_mat = np.diag([float(scale[0]), float(scale[1]), float(scale[2]), 1.0])
        return trans_mat @ rot_mat @ scale_mat
    return trans_mat @ rot_mat


def _apply_rotation_and_center(mesh: trimesh.Trimesh, obj: dict) -> trimesh.Trimesh:
    mesh.apply_transform(_object_world_matrix_zup(obj))
    return mesh


def _make_box_local(obj: dict) -> trimesh.Trimesh:
    ext = obj.get("size") or (obj.get("geometry") or {}).get("size") or [1.0, 1.0, 1.0]
    return trimesh.creation.box(extents=ext)


def _make_box(obj: dict) -> trimesh.Trimesh:
    return _apply_rotation_and_center(_make_box_local(obj), obj)


def _make_extrusion_local(obj: dict) -> trimesh.Trimesh:
    pts = obj.get("footprint_xy")
    height = float(obj.get("height_m") or (obj.get("size") or [1, 1, 1])[2])
    if isinstance(pts, list) and len(pts) >= 3:
        mesh = _extrude_polygon_mesh(pts, height)
        if mesh is not None:
            return mesh
    return _make_box_local(obj)


def _make_extrusion(obj: dict) -> trimesh.Trimesh:
    return _apply_rotation_and_center(_make_extrusion_local(obj), obj)


def _make_cylinder(obj: dict, *, sections: int) -> trimesh.Trimesh:
    start = np.array(obj["start"], dtype=float)
    end = np.array(obj["end"], dtype=float)
    if np.allclose(start, end):
        end = start + np.array([0.0, 0.0, 0.05])
    return trimesh.creation.cylinder(radius=float(obj.get("radius_m") or 0.5), segment=np.vstack([start, end]), sections=sections)


def _make_universal_hardware_mesh_local(
    obj: dict,
    *,
    sections: int,
    hw_cache: dict[tuple[Any, ...], trimesh.Trimesh],
    strict: bool = False,
) -> trimesh.Trimesh | None:
    """Build (or clone from cache) a detailed local-space hardware mesh for universal components."""
    univ = obj.get("universal")
    geom = (univ.get("geometry") or {}) if isinstance(univ, dict) else {}
    profile = str(geom.get("profile") or "").lower()
    if "_native_mesh" in obj:
        # Avoid 7,800+ triangle NURBS boolean-sphere explosions on tiny 18 cm MERO space-frame balls in GLB
        # while keeping exact B-Rep solids intact for STEP/analytical metrics.
        raw_native = obj["_native_mesh"]
        if profile == "mero_node" and len(raw_native.get("triangles") or ()) > 1000:
            r_s = max(0.04, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 180.0) / 2000.0)
            return trimesh.creation.icosphere(subdivisions=2, radius=r_s)
        return build_cad_universal_mesh(obj)
    if not isinstance(univ, dict):
        return None
    if not profile:
        return None

    identity = univ.get("identity") or {}
    cl_raw = geom.get("centerline_m")
    cl_key = tuple(tuple(round(float(x), 4) for x in pt) for pt in cl_raw) if isinstance(cl_raw, list) else None
    shell_raw = geom.get("shell_grid")
    shell_sig = (
        tuple(
            tuple(tuple(round(float(v), 3) for v in pt[:3]) for pt in row)
            for row in shell_raw
        )
        if isinstance(shell_raw, list) and len(shell_raw) >= 2 and isinstance(shell_raw[0], list)
        else None
    )
    fr_raw = geom.get("freeform_recipe")
    fr_sig = json.dumps(fr_raw, sort_keys=True, allow_nan=False) if isinstance(fr_raw, dict) else None
    key = (
        identity.get("catalog_id"),
        identity.get("variant"),
        profile,
        geom.get("section_shape"),
        geom.get("diameter_mm"),
        geom.get("length_mm"),
        geom.get("thickness_mm"),
        geom.get("width_mm"),
        geom.get("height_mm"),
        geom.get("outer_diameter_mm"),
        geom.get("inner_diameter_mm"),
        geom.get("head_width_mm"),
        geom.get("head_height_mm"),
        geom.get("nut_height_mm"),
        geom.get("flange_width_mm"),
        geom.get("web_thickness_mm"),
        geom.get("flange_thickness_mm"),
        geom.get("wall_thickness_mm"),
        geom.get("start_depth_mm"),
        geom.get("end_depth_mm"),
        geom.get("root_radius_mm"),
        geom.get("toe_radius_mm"),
        geom.get("flange_taper_deg"),
        geom.get("filleted"),
        geom.get("vent_hole_dia_mm"),
        geom.get("snipe_mm"),
        geom.get("rbs_cut_depth_mm"),
        geom.get("opening_pitch_mm"),
        geom.get("web_hole_dia_mm"),
        geom.get("thread_pitch_mm"),
        geom.get("lip_mm"),
        cl_key,
        shell_sig,
        fr_sig,
        sections,
    )
    template = hw_cache.get(key) if not strict else None
    if template is None:
        cad_built = build_cad_universal_mesh(obj, sections=sections, detailed=(sections >= 12), strict=strict)
        if cad_built is not None:
            hw_cache[key] = cad_built
            return cad_built.copy()

        parts: list[trimesh.Trimesh] = []
        d_m = float(geom.get("diameter_mm") or 20.0) / 1000.0
        l_m = float(geom.get("length_mm") or 70.0) / 1000.0
        hw_m = float(geom.get("head_width_mm") or (d_m * 1000.0 * 1.55)) / 1000.0
        hh_m = float(geom.get("head_height_mm") or (d_m * 1000.0 * 0.65)) / 1000.0
        circ_sec = max(8, min(sections, 20))

        if profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor", "shear_stud", "rivet", "nail"):
            shank = trimesh.creation.cylinder(
                radius=max(0.001, d_m * 0.5),
                segment=np.array([[0.0, 0.0, -l_m * 0.5], [0.0, 0.0, l_m * 0.5]]),
                sections=circ_sec,
            )
            parts.append(shank)
            head_sec = circ_sec if profile in ("socket_screw", "shear_stud", "tc_bolt", "rivet") else 6
            head_r = max(0.002, (hw_m / math.sqrt(3.0)) if head_sec == 6 else hw_m * 0.5)
            head = trimesh.creation.cylinder(
                radius=head_r,
                segment=np.array([[0.0, 0.0, l_m * 0.5], [0.0, 0.0, l_m * 0.5 + hh_m]]),
                sections=head_sec,
            )
            parts.append(head)
        elif profile in ("hex_nut", "lock_nut", "channel_nut"):
            nh_m = float(geom.get("nut_height_mm") or geom.get("thickness_mm") or 18.0) / 1000.0
            nut_r = max(0.003, hw_m / math.sqrt(3.0))
            pts_outer = [(nut_r * math.cos(a), nut_r * math.sin(a)) for a in (i * math.pi / 3.0 for i in range(6))]
            bore_r = max(0.001, d_m * 0.5)
            # Represent nut as faceted hex ring (outer prism) or annular cylinder if earclip handles ring
            nut_body = trimesh.creation.cylinder(
                radius=nut_r,
                segment=np.array([[0.0, 0.0, -nh_m * 0.5], [0.0, 0.0, nh_m * 0.5]]),
                sections=6,
            )
            collar = trimesh.creation.cylinder(
                radius=max(bore_r * 1.15, nut_r * 0.88),
                segment=np.array([[0.0, 0.0, -nh_m * 0.55], [0.0, 0.0, nh_m * 0.55]]),
                sections=circ_sec,
            )
            parts.extend([nut_body, collar])
            _ = pts_outer
        elif profile in ("flat_washer", "lock_washer", "sealing_washer", "gasket"):
            od_m = float(geom.get("outer_diameter_mm") or geom.get("width_mm") or 37.0) / 1000.0
            id_m = float(geom.get("inner_diameter_mm") or 22.0) / 1000.0
            t_m = float(geom.get("thickness_mm") or 4.0) / 1000.0
            washer_body = trimesh.creation.annulus(
                r_min=max(0.001, id_m * 0.5),
                r_max=max(0.003, od_m * 0.5),
                height=max(0.001, t_m),
                sections=circ_sec,
            )
            parts.append(washer_body)
        elif profile in ("steel_plate", "shim_pack"):
            w_m = float(geom.get("width_mm") or 300.0) / 1000.0
            h_m = float(geom.get("height_mm") or 300.0) / 1000.0
            t_m = float(geom.get("thickness_mm") or 16.0) / 1000.0
            parts.append(trimesh.creation.box(extents=[max(0.005, w_m), max(0.005, h_m), max(0.002, t_m)]))
        elif profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel", "pt_tendon", "pt_duct", "sleeve_blockout"):
            rad_m = max(0.003, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 20.0) / 2000.0)
            if isinstance(cl_raw, list) and len(cl_raw) >= 2:
                seg_sec = max(8, min(sections, 14))
                for idx_pt in range(len(cl_raw) - 1):
                    p0 = np.array(cl_raw[idx_pt], dtype=float)
                    p1 = np.array(cl_raw[idx_pt + 1], dtype=float)
                    if not np.allclose(p0, p1):
                        parts.append(trimesh.creation.cylinder(radius=rad_m, segment=np.vstack([p0, p1]), sections=seg_sec))
            else:
                parts.append(
                    trimesh.creation.cylinder(
                        radius=rad_m,
                        segment=np.array([[0.0, 0.0, -l_m * 0.5], [0.0, 0.0, l_m * 0.5]]),
                        sections=circ_sec,
                    )
                )
        elif profile == "coupler":
            od_m = float(geom.get("outer_diameter_mm") or (d_m * 1000.0 * 1.45)) / 1000.0
            parts.append(
                trimesh.creation.cylinder(
                    radius=max(0.005, od_m * 0.5),
                    segment=np.array([[0.0, 0.0, -l_m * 0.5], [0.0, 0.0, l_m * 0.5]]),
                    sections=circ_sec,
                )
            )
        elif profile == "pt_anchorage":
            w_m = float(geom.get("width_mm") or 300.0) / 1000.0
            h_m = float(geom.get("height_mm") or 300.0) / 1000.0
            t_m = float(geom.get("thickness_mm") or 400.0) / 1000.0
            parts.append(trimesh.creation.box(extents=[0.04, max(0.05, w_m), max(0.05, h_m)]))
            parts.append(trimesh.creation.cone(radius=max(0.04, min(w_m, h_m) * 0.35), height=max(0.1, t_m), sections=circ_sec))
        elif profile == "sloped_footing":
            w_m = float(geom.get("width_mm") or 2400.0) / 1000.0
            h_m = float(geom.get("height_mm") or 2400.0) / 1000.0
            t_m = float(geom.get("thickness_mm") or 600.0) / 1000.0
            tw_m = float(geom.get("top_width_mm") or w_m * 450.0) / 1000.0
            th_m = float(geom.get("top_height_mm") or h_m * 450.0) / 1000.0
            verts = np.array([
                [-w_m * 0.5, -h_m * 0.5, -t_m * 0.5],
                [w_m * 0.5, -h_m * 0.5, -t_m * 0.5],
                [w_m * 0.5, h_m * 0.5, -t_m * 0.5],
                [-w_m * 0.5, h_m * 0.5, -t_m * 0.5],
                [-tw_m * 0.5, -th_m * 0.5, t_m * 0.5],
                [tw_m * 0.5, -th_m * 0.5, t_m * 0.5],
                [tw_m * 0.5, th_m * 0.5, t_m * 0.5],
                [-tw_m * 0.5, th_m * 0.5, t_m * 0.5],
            ], dtype=float)
            faces = np.array([
                [0, 2, 1], [0, 3, 2],
                [4, 5, 6], [4, 6, 7],
                [0, 1, 5], [0, 5, 4],
                [1, 2, 6], [1, 6, 5],
                [2, 3, 7], [2, 7, 6],
                [3, 0, 4], [3, 4, 7],
            ], dtype=int)
            parts.append(trimesh.Trimesh(vertices=verts, faces=faces, process=True))
        elif profile == "ring_foundation":
            od_m = float(geom.get("outer_diameter_mm") or 8000.0) / 1000.0
            id_m = float(geom.get("inner_diameter_mm") or 0.0) / 1000.0
            t_m = float(geom.get("thickness_mm") or 850.0) / 1000.0
            if id_m > 10.0:
                parts.append(trimesh.creation.annulus(r_min=id_m * 0.5, r_max=od_m * 0.5, height=t_m, sections=circ_sec))
            else:
                parts.append(trimesh.creation.cylinder(radius=od_m * 0.5, height=t_m, sections=circ_sec))
        elif profile in ("pile", "helical_pile", "micropile", "caisson"):
            rad_m = max(0.05, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 600.0) / 2000.0)
            pl_m = max(0.3, float(geom.get("length_mm") or geom.get("thickness_mm") or 12000.0) / 1000.0)
            parts.append(trimesh.creation.cylinder(radius=rad_m, segment=np.array([[0.0, 0.0, -pl_m * 0.5], [0.0, 0.0, pl_m * 0.5]]), sections=circ_sec))
            if profile == "helical_pile":
                parts.append(trimesh.creation.annulus(r_min=rad_m * 0.9, r_max=rad_m * 2.2, height=0.025, sections=circ_sec))
        elif profile == "terrain_surface" and isinstance(geom.get("elevation_grid"), list) and len(geom["elevation_grid"]) >= 2:
            grid = geom["elevation_grid"]
            rows_n, cols_n = len(grid), len(grid[0])
            w_m = float(geom.get("width_mm") or 20000.0) / 1000.0
            h_m = float(geom.get("height_mm") or 20000.0) / 1000.0
            mean_z = float(sum(sum(r) for r in grid) / max(1, rows_n * cols_n))
            gverts = []
            for rr in range(rows_n):
                py = -h_m * 0.5 + h_m * (rr / (rows_n - 1))
                for cc in range(cols_n):
                    px = -w_m * 0.5 + w_m * (cc / (cols_n - 1))
                    gverts.append([px, py, float(grid[rr][cc]) - mean_z])
            gfaces = []
            for rr in range(rows_n - 1):
                for cc in range(cols_n - 1):
                    v0 = rr * cols_n + cc
                    v1 = v0 + 1
                    v2 = (rr + 1) * cols_n + cc
                    v3 = v2 + 1
                    gfaces.append([v0, v1, v3])
                    gfaces.append([v0, v3, v2])
            parts.append(trimesh.Trimesh(vertices=np.asarray(gverts, dtype=float), faces=np.asarray(gfaces, dtype=int), process=False))
        elif profile in ("i_section", "h_section", "plate_girder", "castellated_beam"):
            d_s = float(geom.get("height_mm") or 400.0) / 1000.0
            bf_s = float(geom.get("flange_width_mm") or geom.get("width_mm") or 160.0) / 1000.0
            tw_s = max(0.005, float(geom.get("web_thickness_mm") or 9.0) / 1000.0)
            tf_s = max(0.008, float(geom.get("flange_thickness_mm") or 14.0) / 1000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 6000.0) / 1000.0)
            hw_s = max(0.04, d_s - 2.0 * tf_s)
            bot_fl = trimesh.creation.box(extents=[bf_s, tf_s, L_s])
            bot_fl.apply_translation([0.0, -(d_s - tf_s) * 0.5, 0.0])
            top_fl = trimesh.creation.box(extents=[bf_s, tf_s, L_s])
            top_fl.apply_translation([0.0, (d_s - tf_s) * 0.5, 0.0])
            web = trimesh.creation.box(extents=[tw_s, hw_s, L_s])
            parts.extend([bot_fl, top_fl, web])
        elif profile == "tapered_peb":
            d0 = float(geom.get("start_depth_mm") or 300.0) / 1000.0
            d1 = float(geom.get("end_depth_mm") or 650.0) / 1000.0
            bf_s = float(geom.get("flange_width_mm") or geom.get("width_mm") or 200.0) / 1000.0
            tf_s = max(0.008, float(geom.get("flange_thickness_mm") or 10.0) / 1000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 7500.0) / 1000.0)
            # Tapered box frustum approximating web + flanges cleanly along local Z
            v = np.array([
                [-bf_s * 0.5, -d0 * 0.5, -L_s * 0.5],
                [bf_s * 0.5, -d0 * 0.5, -L_s * 0.5],
                [bf_s * 0.5, d0 * 0.5, -L_s * 0.5],
                [-bf_s * 0.5, d0 * 0.5, -L_s * 0.5],
                [-bf_s * 0.5, -d1 * 0.5, L_s * 0.5],
                [bf_s * 0.5, -d1 * 0.5, L_s * 0.5],
                [bf_s * 0.5, d1 * 0.5, L_s * 0.5],
                [-bf_s * 0.5, d1 * 0.5, L_s * 0.5],
            ], dtype=float)
            f = np.array([
                [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
                [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
            ], dtype=int)
            parts.append(trimesh.Trimesh(vertices=v, faces=f, process=True))
            _ = tf_s
        elif profile in ("c_channel", "l_angle", "t_section"):
            d_s = float(geom.get("height_mm") or 200.0) / 1000.0
            bf_s = float(geom.get("flange_width_mm") or geom.get("leg_width_mm") or geom.get("width_mm") or 100.0) / 1000.0
            t_s = max(0.003, float(geom.get("web_thickness_mm") or geom.get("thickness_mm") or 6.0) / 1000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 6000.0) / 1000.0)
            if profile == "c_channel":
                web = trimesh.creation.box(extents=[t_s, d_s, L_s])
                web.apply_translation([-bf_s * 0.5 + t_s * 0.5, 0.0, 0.0])
                top_f = trimesh.creation.box(extents=[bf_s, t_s, L_s])
                top_f.apply_translation([0.0, d_s * 0.5 - t_s * 0.5, 0.0])
                bot_f = trimesh.creation.box(extents=[bf_s, t_s, L_s])
                bot_f.apply_translation([0.0, -d_s * 0.5 + t_s * 0.5, 0.0])
                parts.extend([web, top_f, bot_f])
            elif profile == "l_angle":
                leg_v = trimesh.creation.box(extents=[t_s, d_s, L_s])
                leg_v.apply_translation([-bf_s * 0.5 + t_s * 0.5, 0.0, 0.0])
                leg_h = trimesh.creation.box(extents=[bf_s, t_s, L_s])
                leg_h.apply_translation([0.0, -d_s * 0.5 + t_s * 0.5, 0.0])
                parts.extend([leg_v, leg_h])
            else:
                fl_t = trimesh.creation.box(extents=[bf_s, t_s, L_s])
                fl_t.apply_translation([0.0, d_s * 0.5 - t_s * 0.5, 0.0])
                stem = trimesh.creation.box(extents=[t_s, max(0.02, d_s - t_s), L_s])
                stem.apply_translation([0.0, -t_s * 0.5, 0.0])
                parts.extend([fl_t, stem])
        elif profile in ("shs_tube", "rhs_tube"):
            w_s = max(0.03, float(geom.get("width_mm") or 150.0) / 1000.0)
            h_s = max(0.03, float(geom.get("height_mm") or 150.0) / 1000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 6000.0) / 1000.0)
            parts.append(trimesh.creation.box(extents=[w_s, h_s, L_s]))
        elif profile in ("chs_tube", "cable_stay"):
            rad_s = max(0.012, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 168.3) / 2000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 6000.0) / 1000.0)
            parts.append(trimesh.creation.cylinder(radius=rad_s, segment=np.array([[0.0, 0.0, -L_s * 0.5], [0.0, 0.0, L_s * 0.5]]), sections=circ_sec))
        elif profile in ("rcc_column", "rcc_beam", "glulam_member"):
            w_s = max(0.08, float(geom.get("width_mm") or 300.0) / 1000.0)
            h_s = max(0.08, float(geom.get("height_mm") or 450.0) / 1000.0)
            L_s = max(0.2, float(geom.get("length_mm") or 3600.0) / 1000.0)
            parts.append(trimesh.creation.box(extents=[w_s, h_s, L_s]))
        elif profile == "mero_node":
            r_s = max(0.04, float(geom.get("outer_diameter_mm") or geom.get("diameter_mm") or 180.0) / 2000.0)
            parts.append(trimesh.creation.icosphere(subdivisions=2, radius=r_s))
        elif profile in ("hypar_shell", "dome_shell", "tensile_membrane") and isinstance(shell_raw, list) and len(shell_raw) >= 2 and len(shell_raw[0]) >= 2:
            rows_n, cols_n = len(shell_raw), len(shell_raw[0])
            pos_ref = (obj.get("center") or [0.0, 0.0, 0.0])
            ox_s, oy_s, oz_s = float(pos_ref[0]), float(pos_ref[1]), float(pos_ref[2])
            gverts = []
            for rr in range(rows_n):
                for cc in range(cols_n):
                    pt = shell_raw[rr][cc]
                    gverts.append([float(pt[0]) - ox_s, float(pt[1]) - oy_s, float(pt[2]) - oz_s])
            gfaces = []
            for rr in range(rows_n - 1):
                for cc in range(cols_n - 1):
                    v0 = rr * cols_n + cc
                    v1 = v0 + 1
                    v2 = (rr + 1) * cols_n + cc
                    v3 = v2 + 1
                    gfaces.append([v0, v1, v3])
                    gfaces.append([v0, v3, v2])
            parts.append(trimesh.Trimesh(vertices=np.asarray(gverts, dtype=float), faces=np.asarray(gfaces, dtype=int), process=False))
        elif profile == "curtain_wall":
            l_s = max(0.3, float(geom.get("length_mm") or geom.get("width_mm") or 6000.0) / 1000.0)
            h_s = max(0.3, float(geom.get("height_mm") or 3600.0) / 1000.0)
            t_s = max(0.05, float(geom.get("thickness_mm") or 160.0) / 1000.0)
            # Pane + vertical mullions + horizontal transoms
            parts.append(trimesh.creation.box(extents=[l_s, t_s * 0.25, h_s]))
            m_sp = max(0.6, float(geom.get("mullion_spacing_m") or 1.5))
            t_sp = max(0.6, float(geom.get("transom_spacing_m") or 1.2))
            n_m = max(2, min(16, int(round(l_s / m_sp)) + 1))
            for mi in range(n_m):
                mx = -l_s * 0.5 + (l_s * mi) / max(1, n_m - 1)
                mull = trimesh.creation.box(extents=[0.06, t_s, h_s])
                mull.apply_translation([mx, 0.0, 0.0])
                parts.append(mull)
            n_t = max(2, min(12, int(round(h_s / t_sp)) + 1))
            for ti in range(n_t):
                tz = -h_s * 0.5 + (h_s * ti) / max(1, n_t - 1)
                tr = trimesh.creation.box(extents=[l_s, t_s * 0.8, 0.06])
                tr.apply_translation([0.0, 0.0, tz])
                parts.append(tr)
        elif profile in ("door_assembly", "window_assembly"):
            op_w = max(0.3, float(geom.get("opening_width_m") or (geom.get("width_mm") or 1000.0) / 1000.0))
            op_h = max(0.3, float(geom.get("opening_height_m") or (geom.get("height_mm") or 2100.0) / 1000.0))
            t_s = max(0.05, float(geom.get("thickness_mm") or 120.0) / 1000.0)
            # Outer perimeter jambs + head + leaf/glazing panel
            j_l = trimesh.creation.box(extents=[0.06, t_s, op_h])
            j_l.apply_translation([-op_w * 0.5 + 0.03, 0.0, 0.0])
            j_r = trimesh.creation.box(extents=[0.06, t_s, op_h])
            j_r.apply_translation([op_w * 0.5 - 0.03, 0.0, 0.0])
            hd = trimesh.creation.box(extents=[op_w, t_s, 0.06])
            hd.apply_translation([0.0, 0.0, op_h * 0.5 - 0.03])
            leaf = trimesh.creation.box(extents=[max(0.1, op_w - 0.1), 0.04, max(0.1, op_h - 0.08)])
            parts.extend([j_l, j_r, hd, leaf])
        elif profile == "railing_guard":
            l_s = max(0.5, float(geom.get("length_mm") or geom.get("width_mm") or 4000.0) / 1000.0)
            h_s = max(0.4, float(geom.get("height_mm") or 1100.0) / 1000.0)
            t_s = max(0.03, float(geom.get("thickness_mm") or 50.0) / 1000.0)
            rail = trimesh.creation.box(extents=[l_s, t_s * 1.4, 0.05])
            rail.apply_translation([0.0, 0.0, h_s * 0.5 - 0.025])
            panel = trimesh.creation.box(extents=[l_s, t_s * 0.4, h_s * 0.85])
            panel.apply_translation([0.0, 0.0, -0.04])
            parts.extend([rail, panel])
        elif profile == "elevator_system":
            w_s = max(0.6, float(geom.get("width_mm") or 2100.0) / 1000.0)
            l_s = max(0.6, float(geom.get("length_mm") or 2100.0) / 1000.0)
            h_s = max(2.0, float(geom.get("height_mm") or 12000.0) / 1000.0)
            # 4 guide columns + cabin box
            for sx in (-w_s * 0.45, w_s * 0.45):
                for sy in (-l_s * 0.45, l_s * 0.45):
                    g = trimesh.creation.box(extents=[0.1, 0.1, h_s])
                    g.apply_translation([sx, sy, 0.0])
                    parts.append(g)
            cab = trimesh.creation.box(extents=[w_s * 0.78, l_s * 0.78, 2.5])
            cab.apply_translation([0.0, 0.0, -h_s * 0.25])
            parts.append(cab)
        elif profile == "mep_duct_rect":
            dw_s = max(0.08, float(geom.get("duct_width_mm") or geom.get("width_mm") or 500.0) / 1000.0)
            dh_s = max(0.08, float(geom.get("duct_height_mm") or geom.get("height_mm") or 300.0) / 1000.0)
            if isinstance(cl_raw, list) and len(cl_raw) >= 2:
                pos_ref = obj.get("center") or [0.0, 0.0, 0.0]
                ox_d, oy_d, oz_d = float(pos_ref[0]), float(pos_ref[1]), float(pos_ref[2])
                for idx_pt in range(len(cl_raw) - 1):
                    p0 = np.array([float(cl_raw[idx_pt][0]) - ox_d, float(cl_raw[idx_pt][1]) - oy_d, float(cl_raw[idx_pt][2]) - oz_d], dtype=float)
                    p1 = np.array([float(cl_raw[idx_pt + 1][0]) - ox_d, float(cl_raw[idx_pt + 1][1]) - oy_d, float(cl_raw[idx_pt + 1][2]) - oz_d], dtype=float)
                    dvec = p1 - p0
                    slen = float(np.linalg.norm(dvec))
                    if slen < 0.02:
                        continue
                    seg_b = trimesh.creation.box(extents=[dw_s, dh_s, slen])
                    rot_mat = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], dvec / slen)
                    seg_b.apply_transform(rot_mat)
                    seg_b.apply_translation((p0 + p1) * 0.5)
                    parts.append(seg_b)
            else:
                parts.append(trimesh.creation.box(extents=[l_m, dw_s, dh_s]))
        elif profile in ("mep_pipe", "mep_duct_round", "mep_cable_tray"):
            rad_s = max(0.02, float(geom.get("nominal_dia_mm") or geom.get("outer_diameter_mm") or geom.get("width_mm") or 120.0) / 2000.0)
            if isinstance(cl_raw, list) and len(cl_raw) >= 2:
                pos_ref = obj.get("center") or [0.0, 0.0, 0.0]
                ox_d, oy_d, oz_d = float(pos_ref[0]), float(pos_ref[1]), float(pos_ref[2])
                for idx_pt in range(len(cl_raw) - 1):
                    p0 = np.array([float(cl_raw[idx_pt][0]) - ox_d, float(cl_raw[idx_pt][1]) - oy_d, float(cl_raw[idx_pt][2]) - oz_d], dtype=float)
                    p1 = np.array([float(cl_raw[idx_pt + 1][0]) - ox_d, float(cl_raw[idx_pt + 1][1]) - oy_d, float(cl_raw[idx_pt + 1][2]) - oz_d], dtype=float)
                    if np.linalg.norm(p1 - p0) >= 0.02:
                        if profile == "mep_cable_tray":
                            tw_s = max(0.08, float(geom.get("width_mm") or 300.0) / 1000.0)
                            th_s = max(0.04, float(geom.get("height_mm") or 75.0) / 1000.0)
                            slen = float(np.linalg.norm(p1 - p0))
                            seg_t = trimesh.creation.box(extents=[tw_s, th_s, slen])
                            seg_t.apply_transform(trimesh.geometry.align_vectors([0.0, 0.0, 1.0], (p1 - p0) / slen))
                            seg_t.apply_translation((p0 + p1) * 0.5)
                            parts.append(seg_t)
                        else:
                            parts.append(trimesh.creation.cylinder(radius=rad_s, segment=np.vstack([p0, p1]), sections=max(8, min(sections, 14))))
            else:
                parts.append(trimesh.creation.cylinder(radius=rad_s, segment=np.array([[0.0, 0.0, -l_m * 0.5], [0.0, 0.0, l_m * 0.5]]), sections=circ_sec))
        elif profile == "threaded_rod":
            parts.append(
                trimesh.creation.cylinder(
                    radius=max(0.001, d_m * 0.5),
                    segment=np.array([[0.0, 0.0, -l_m * 0.5], [0.0, 0.0, l_m * 0.5]]),
                    sections=circ_sec,
                )
            )
        else:
            if strict:
                from app.domain.routing_errors import UnsupportedCadProfileError
                raise UnsupportedCadProfileError(
                    "The GLB exporter could not tessellate this component profile.",
                    details={"profile": profile, "catalog_id": identity.get("catalog_id"), "component": obj.get("name")},
                )
            sz = obj.get("size") or [0.05, 0.05, 0.05]
            parts.append(trimesh.creation.box(extents=sz))

        if not parts:
            return None
        template = parts[0] if len(parts) == 1 else trimesh.util.concatenate(parts)
        hw_cache[key] = template

    return template.copy()


def _make_universal_hardware_mesh(
    obj: dict,
    *,
    sections: int,
    hw_cache: dict[tuple[Any, ...], trimesh.Trimesh],
    strict: bool = False,
) -> trimesh.Trimesh | None:
    local = _make_universal_hardware_mesh_local(obj, sections=sections, hw_cache=hw_cache, strict=strict)
    if local is None:
        return None
    return _apply_rotation_and_center(local, obj)


def _vectorized_cylinders_mesh(cyl_segs: list[dict], *, sections: int = 8) -> trimesh.Trimesh | None:
    """Build a single watertight Trimesh for N batched cylinder segments in one vectorized NumPy pass."""
    n = len(cyl_segs)
    if n == 0:
        return None
    s = max(4, min(int(sections), 12))
    starts = np.empty((n, 3), dtype=np.float64)
    ends = np.empty((n, 3), dtype=np.float64)
    radii = np.empty(n, dtype=np.float64)
    valid = 0
    for seg in cyl_segs:
        st = seg.get("start")
        en = seg.get("end")
        if st is None or en is None or len(st) < 3 or len(en) < 3:
            continue
        starts[valid] = (float(st[0]), float(st[1]), float(st[2]))
        ends[valid] = (float(en[0]), float(en[1]), float(en[2]))
        radii[valid] = max(0.002, float(seg.get("radius_m") or 0.01))
        valid += 1
    if valid == 0:
        return None
    starts = starts[:valid]
    ends = ends[:valid]
    radii = radii[:valid]

    axis = ends - starts
    lengths = np.linalg.norm(axis, axis=1, keepdims=True)
    degen = lengths[:, 0] < 1e-6
    if np.any(degen):
        ends[degen] = starts[degen] + np.array([0.0, 0.0, 0.05], dtype=np.float64)
        axis = ends - starts
        lengths = np.linalg.norm(axis, axis=1, keepdims=True)
    u = axis / lengths

    ref = np.where(np.abs(u[:, 2:3]) < 0.9, np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]))
    v = np.cross(u, ref)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    w = np.cross(u, v)

    theta = np.linspace(0.0, 2.0 * math.pi, s, endpoint=False)
    cos_t = np.cos(theta)[None, :, None]
    sin_t = np.sin(theta)[None, :, None]
    radial = radii[:, None, None] * (v[:, None, :] * cos_t + w[:, None, :] * sin_t)
    ring0 = starts[:, None, :] + radial
    ring1 = ends[:, None, :] + radial
    verts = np.concatenate([ring0, ring1], axis=1).reshape(-1, 3)

    base_faces_list: list[tuple[int, int, int]] = []
    for i in range(s):
        j = (i + 1) % s
        base_faces_list.append((i, j, s + j))
        base_faces_list.append((i, s + j, s + i))
    for k in range(1, s - 1):
        base_faces_list.append((0, k + 1, k))
        base_faces_list.append((s, s + k, s + k + 1))
    base_faces = np.asarray(base_faces_list, dtype=np.int64)
    offsets = (np.arange(valid, dtype=np.int64) * (2 * s))[:, None, None]
    faces = (base_faces[None, :, :] + offsets).reshape(-1, 3)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


def _make_batched_mesh(obj: dict, *, sections: int) -> trimesh.Trimesh | None:
    meta = obj.get("metadata") or {}
    segments = obj.get("segments") or meta.get("batched_segments")
    if not isinstance(segments, list) or not segments:
        return None
    parts: list[trimesh.Trimesh] = []
    cyl_segs: list[dict] = []
    thin_segs: list[dict] = []
    layer_low = str(obj.get("layer") or "").lower()
    is_rebar = layer_low in ("rebar_cages", "pt_ducts")
    seg_sections = 4 if is_rebar else max(6, min(sections, 10))
    for seg in segments:
        try:
            if seg.get("kind") == "box":
                parts.append(_make_box(seg))
            elif is_rebar:
                st = seg.get("start")
                en = seg.get("end")
                rad = float(seg.get("radius_m") or 0.01)
                if st is not None and en is not None and len(st) >= 3 and len(en) >= 3:
                    dx = float(en[0]) - float(st[0])
                    dy = float(en[1]) - float(st[1])
                    dz = float(en[2]) - float(st[2])
                    slen = math.sqrt(dx * dx + dy * dy + dz * dz)
                    # Skip microscopic <= 18 mm bend fillet sub-chords in GLB display when cage is dense
                    if slen < 0.018 and len(segments) > 120:
                        continue
                if rad <= 0.0065:
                    thin_segs.append(seg)
                else:
                    cyl_segs.append(seg)
            else:
                cyl_segs.append(seg)
        except Exception:
            continue
    if cyl_segs:
        cyl_mesh = _vectorized_cylinders_mesh(cyl_segs, sections=seg_sections)
        if cyl_mesh is not None:
            parts.append(cyl_mesh)
    if thin_segs:
        thin_mesh = _vectorized_cylinders_mesh(thin_segs, sections=4)
        if thin_mesh is not None:
            parts.append(thin_mesh)
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    try:
        return trimesh.util.concatenate(parts)
    except Exception:
        return parts[0]


def _filter_objects(objects: list[dict], quality: str) -> list[dict]:
    if quality != "preview":
        return objects
    filtered = []
    for obj in objects:
        layer = str(obj.get("layer", "")).lower()
        if layer in PREVIEW_SKIP_LAYERS:
            continue
        filtered.append(obj)
    return filtered or objects[: min(8, len(objects))]


def _merge_boxes(meshes: list[trimesh.Trimesh]) -> trimesh.Trimesh | None:
    if len(meshes) < 2:
        return None
    try:
        return trimesh.util.concatenate(meshes)
    except Exception:
        return None


def _resolve_color(obj: dict, quality: str) -> tuple[int, int, int, int]:
    if isinstance(obj.get("rgba"), (list, tuple)) and len(obj["rgba"]) == 4:
        color = tuple(int(c) for c in obj["rgba"])
    else:
        layer = str(obj.get("layer", ""))
        base = LAYER_COLORS.get(layer) or classify_layer(layer).rgba
        mat_dict = obj.get("material")
        if isinstance(mat_dict, dict):
            hex_col = str(mat_dict.get("color") or "").strip()
            r_c, g_c, b_c = base[0], base[1], base[2]
            if len(hex_col) == 7 and hex_col.startswith("#"):
                try:
                    r_c, g_c, b_c = int(hex_col[1:3], 16), int(hex_col[3:5], 16), int(hex_col[5:7], 16)
                except ValueError:
                    pass
            raw_op = mat_dict.get("opacity")
            a_c = (
                max(13, min(255, int(round(float(raw_op) * 255.0))))
                if isinstance(raw_op, (int, float)) and not isinstance(raw_op, bool)
                else base[3]
            )
            color = (r_c, g_c, b_c, a_c)
        else:
            color = base
    if quality == "preview":
        return (color[0], color[1], color[2], min(color[3], 180))
    return color


def _pbr_params_for_object(obj: dict, color: tuple[int, int, int, int]) -> tuple[float, float]:
    """Return (metallicFactor, roughnessFactor) honoring component PBR material metadata first."""
    mat_dict = obj.get("material")
    if isinstance(mat_dict, dict):
        raw_m = mat_dict.get("metalness")
        raw_r = mat_dict.get("roughness")
        if (
            isinstance(raw_m, (int, float))
            and not isinstance(raw_m, bool)
            and math.isfinite(float(raw_m))
            and isinstance(raw_r, (int, float))
            and not isinstance(raw_r, bool)
            and math.isfinite(float(raw_r))
        ):
            return (
                max(0.0, min(1.0, float(raw_m))),
                max(0.05, min(1.0, float(raw_r))),
            )
    layer = str(obj.get("layer") or "").lower()
    mat_fam = str(obj.get("material_family") or "").lower()
    meta = obj.get("metadata") or {}
    if layer in ("bolts_fasteners", "shear_studs"):
        return (0.88, 0.28)
    if (
        layer in ("steel", "trusses", "bracing", "gusset_plates", "base_plates", "cables", "railings", "lighting", "steel_beam", "truss_member", "purlin", "steel_connection")
        or meta.get("steel_profile")
        or mat_fam == "steel"
    ):
        return (0.82, 0.34)
    if layer in ("roofing",) or mat_fam in ("metal", "aluminum"):
        return (0.55, 0.42)
    if layer in ("rebar_cages", "pt_ducts") or mat_fam == "rebar":
        return (0.72, 0.44)
    if layer in ("glazing", "window") or mat_fam == "glass" or color[3] < 230:
        return (0.15, 0.16)
    if layer == "cladding":
        return (0.25, 0.55)
    if layer in ("asphalt", "road", "excavation", "grading", "backfill", "bedding", "riprap") or mat_fam in ("asphalt", "earth"):
        return (0.0, 0.94)
    return (0.04, 0.86)


def _get_or_create_pbr_material(
    cache: dict[tuple[str, tuple[int, int, int, int]], PBRMaterial],
    obj: dict,
    color: tuple[int, int, int, int],
) -> PBRMaterial:
    layer = str(obj.get("layer") or "structure").lower()
    metallic, roughness = _pbr_params_for_object(obj, color)
    key = (f"{layer}_{metallic:.2f}_{roughness:.2f}", color)
    if key in cache:
        return cache[key]
    alpha = max(0.05, min(1.0, color[3] / 255.0))
    mat = PBRMaterial(
        name=f"Struvo_{layer}_{color[0]:02x}{color[1]:02x}{color[2]:02x}",
        baseColorFactor=[color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha],
        metallicFactor=metallic,
        roughnessFactor=roughness,
        alphaMode="BLEND" if color[3] < 250 else "OPAQUE",
        doubleSided=bool(color[3] < 250),
    )
    cache[key] = mat
    return mat


def _node_bim_extras(obj: dict, tier: str, layer: str) -> dict[str, Any]:
    meta = obj.get("metadata") or {}
    extras: dict[str, Any] = {
        "component_id": str(obj.get("name") or ""),
        "component_name": str(obj.get("component_name") or obj.get("name") or ""),
        "category": layer,
        "structural_tier": tier,
        "material_family": str(obj.get("material_family") or classify_layer(layer).material_family),
    }
    for k in (
        "section_label",
        "steel_profile",
        "steel_area_m2",
        "bolt_count",
        "bolt_dia_mm",
        "bolt_grade",
        "stud_count",
        "fastener_spec",
        "fastener_role",
        "pretension_kn",
        "nut_washer_sets",
        "cable_strands",
        "clamp_screw_count",
        "catalog_id",
        "variant_id",
        "hardware_profile",
        "assembly_id",
        "assembly_role",
    ):
        if meta.get(k) is not None:
            extras[k] = meta[k]
    univ = obj.get("universal")
    if isinstance(univ, dict):
        identity = univ.get("identity") or {}
        geom = univ.get("geometry") or {}
        qty = univ.get("quantities") or {}
        bim = univ.get("bim") or {}
        eng = univ.get("engineering") or {}
        extras["universal"] = {
            "catalog_id": identity.get("catalog_id"),
            "family": identity.get("family"),
            "variant": identity.get("variant"),
            "revision": identity.get("revision"),
            "profile": geom.get("profile"),
            "dimension_source": geom.get("dimension_source"),
            "mass_kg": qty.get("mass_kg"),
            "volume_m3": qty.get("volume_m3"),
            "ifc_entity": bim.get("ifc_entity"),
            "requested_lod": bim.get("requested_lod"),
            "achieved_lod": bim.get("achieved_lod"),
            "standards": eng.get("standards"),
        }
    return extras


def _decompose_matrix_trs(mat: np.ndarray) -> tuple[list[float], list[float], list[float]]:
    """Decompose 4x4 homogeneous matrix into glTF (translation, quaternion_xyzw, scale)."""
    t = [float(mat[0, 3]), float(mat[1, 3]), float(mat[2, 3])]
    c0 = mat[:3, 0]
    c1 = mat[:3, 1]
    c2 = mat[:3, 2]
    sx = float(np.linalg.norm(c0)) or 1.0
    sy = float(np.linalg.norm(c1)) or 1.0
    sz = float(np.linalg.norm(c2)) or 1.0
    if float(np.linalg.det(mat[:3, :3])) < 0.0:
        sx = -sx
    rot_mat = np.eye(4, dtype=np.float64)
    rot_mat[:3, 0] = c0 / sx
    rot_mat[:3, 1] = c1 / sy
    rot_mat[:3, 2] = c2 / sz
    qw, qx, qy, qz = trimesh.transformations.quaternion_from_matrix(rot_mat)
    return t, [float(qx), float(qy), float(qz), float(qw)], [sx, sy, sz]


def _inject_ext_mesh_gpu_instancing(glb_bytes: bytes, batches: dict[str, dict[str, Any]]) -> bytes:
    """Attach glTF 2.0 EXT_mesh_gpu_instancing accessors onto named batch nodes inside a GLB."""
    if not batches or len(glb_bytes) < 20:
        return glb_bytes
    magic, version, total_len = struct.unpack_from("<III", glb_bytes, 0)
    if magic != 0x46546C67 or version != 2:
        return glb_bytes

    offset = 12
    json_bytes = b""
    bin_bytes = b""
    while offset + 8 <= len(glb_bytes):
        chunk_len, chunk_type = struct.unpack_from("<II", glb_bytes, offset)
        offset += 8
        chunk_data = glb_bytes[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            json_bytes = chunk_data
        elif chunk_type == 0x004E4942:  # BIN
            bin_bytes = chunk_data

    if not json_bytes:
        return glb_bytes

    gltf = json.loads(json_bytes.decode("utf-8"))
    ext_used = gltf.setdefault("extensionsUsed", [])
    if "EXT_mesh_gpu_instancing" not in ext_used:
        ext_used.append("EXT_mesh_gpu_instancing")

    bin_buf = bytearray(bin_bytes)
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)

    buffer_views = gltf.setdefault("bufferViews", [])
    accessors = gltf.setdefault("accessors", [])

    def _append_accessor(arr: np.ndarray, acc_type: str, include_minmax: bool = False) -> int:
        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)
        byte_offset = len(bin_buf)
        raw = np.ascontiguousarray(arr, dtype="<f4").tobytes()
        bin_buf.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": byte_offset,
                "byteLength": len(raw),
            }
        )
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": 5126,  # FLOAT
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if include_minmax and arr.shape[0] > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    for node in gltf.get("nodes") or []:
        node_name = node.get("name")
        if node_name not in batches:
            continue
        batch = batches[node_name]
        for tf_key in ("matrix", "translation", "rotation", "scale"):
            node.pop(tf_key, None)
        attrs: dict[str, int] = {
            "TRANSLATION": _append_accessor(batch["translations"], "VEC3", include_minmax=True),
            "ROTATION": _append_accessor(batch["rotations"], "VEC4", include_minmax=False),
        }
        if batch.get("has_non_unit_scale"):
            attrs["SCALE"] = _append_accessor(batch["scales"], "VEC3", include_minmax=False)
        node.setdefault("extensions", {})["EXT_mesh_gpu_instancing"] = {"attributes": attrs}

    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(bin_buf)

    new_json = bytearray(json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
    while len(new_json) % 4 != 0:
        new_json.append(0x20)

    total_size = 12 + 8 + len(new_json) + 8 + len(bin_buf)
    header = struct.pack("<III", 0x46546C67, 2, total_size)
    json_hdr = struct.pack("<II", len(new_json), 0x4E4F534A)
    bin_hdr = struct.pack("<II", len(bin_buf), 0x004E4942)
    return header + json_hdr + bytes(new_json) + bin_hdr + bytes(bin_buf)


def generate_glb(geometry_spec: dict, *, quality: str = "final", strict: bool = False) -> bytes:
    """Export multi-layer GLB with true extruded profiles, glTF PBR materials, nested 5-tier graph, and BIM extras."""
    sections = 12 if quality == "preview" else 28
    raw_items = geometry_spec.get("objects")
    if not raw_items and isinstance(geometry_spec.get("components"), list):
        if geometry_spec.get("occurrence_patterns"):
            from app.services.design.editable_model import expand_occurrence_patterns
            raw_items = expand_occurrence_patterns(geometry_spec)
        else:
            raw_items = geometry_spec.get("components")
    elif not raw_items and geometry_spec.get("occurrence_patterns"):
        from app.services.design.editable_model import expand_occurrence_patterns
        raw_items = expand_occurrence_patterns(geometry_spec)
    objects = _filter_objects(list(raw_items or []), quality)
    scene = trimesh.Scene()
    pier_meshes: list[trimesh.Trimesh] = []
    mat_cache: dict[tuple[str, tuple[int, int, int, int]], PBRMaterial] = {}
    hw_cache: dict[tuple[Any, ...], trimesh.Trimesh] = {}
    shared_geom_keys: set[str] = set()
    created_tiers: set[str] = set()
    created_layer_groups: set[str] = set()
    z2y_inv = _Z_UP_TO_Y_UP.T

    regular_objects: list[dict] = []
    pattern_groups: dict[tuple[Any, ...], list[dict]] = {}
    for obj in objects:
        if obj.get("pattern_id"):
            color = _resolve_color(obj, quality)
            metallic, roughness = _pbr_params_for_object(obj, color)
            meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
            size_val = obj.get("size") or (obj.get("geometry") or {}).get("size")
            size_key = tuple(round(float(v), 6) for v in size_val) if isinstance(size_val, (list, tuple)) else ()
            gkey = (
                str(obj.get("type_id") or obj.get("pattern_id")),
                str(meta.get("variant_id") or ""),
                str(obj.get("kind") or (obj.get("geometry") or {}).get("kind") or "box"),
                size_key,
                str(obj.get("layer") or obj.get("category") or "misc"),
                color,
                round(metallic, 3),
                round(roughness, 3),
            )
            pattern_groups.setdefault(gkey, []).append(obj)
        else:
            regular_objects.append(obj)

    def _build_local_mesh_and_world(obj: dict) -> tuple[trimesh.Trimesh | None, np.ndarray | None]:
        world_zup: np.ndarray | None = None
        mesh = _make_universal_hardware_mesh_local(obj, sections=sections, hw_cache=hw_cache, strict=strict)
        if mesh is not None:
            world_zup = _object_world_matrix_zup(obj)
        if mesh is None:
            mesh = _make_batched_mesh(obj, sections=sections)
            if mesh is not None and not mesh.is_empty:
                ref_center = obj.get("center") or (obj.get("transform") or {}).get("position")
                if isinstance(ref_center, (list, tuple)) and len(ref_center) >= 3:
                    world_zup = _object_world_matrix_zup(obj)
                    mesh.apply_transform(np.linalg.inv(world_zup))
                else:
                    origin = np.asarray(mesh.bounds.mean(axis=0), dtype=np.float64)
                    mesh.apply_translation(-origin)
                    world_zup = trimesh.transformations.translation_matrix(origin)
        if mesh is None:
            kind = obj.get("kind") or (obj.get("geometry") or {}).get("kind") or "box"
            if kind == "extrusion":
                mesh = _make_extrusion_local(obj)
                world_zup = _object_world_matrix_zup(obj)
            elif kind == "box":
                mesh = _make_box_local(obj)
                world_zup = _object_world_matrix_zup(obj)
            elif kind == "cylinder" or not strict:
                mesh = _make_cylinder(obj, sections=sections)
                world_zup = np.eye(4, dtype=np.float64)
            else:
                raise ValueError(f"Unsupported geometry kind: {kind}")
        return mesh, world_zup

    for idx, obj in enumerate(regular_objects):
        try:
            mesh, world_zup = _build_local_mesh_and_world(obj)
        except Exception:
            if strict or "_native_mesh" in obj:
                raise
            continue
        if mesh is None or mesh.is_empty or len(mesh.faces) == 0:
            continue
        color = _resolve_color(obj, quality)
        layer = str(obj.get("layer") or obj.get("category") or "misc")
        tier = str(obj.get("structural_tier") or classify_layer(layer).tier)

        if quality == "preview" and layer == "piers":
            world_mesh = mesh.copy()
            if world_zup is not None:
                world_mesh.apply_transform(world_zup)
            world_mesh.apply_transform(_Z_UP_TO_Y_UP)
            pier_meshes.append(world_mesh)
            continue

        mesh.apply_transform(_Z_UP_TO_Y_UP)
        world_yup = (
            _Z_UP_TO_Y_UP @ world_zup @ z2y_inv
            if world_zup is not None
            else np.eye(4, dtype=np.float64)
        )

        pbr_mat = _get_or_create_pbr_material(mat_cache, obj, color)
        mesh.visual = trimesh.visual.TextureVisuals(material=pbr_mat)

        if tier not in created_tiers:
            scene.graph.update(frame_to=tier, frame_from=scene.graph.base_frame)
            created_tiers.add(tier)
        group_node = f"{tier}/{layer}"
        if group_node not in created_layer_groups:
            scene.graph.update(frame_to=group_node, frame_from=tier)
            created_layer_groups.add(group_node)

        part_id = str(obj.get("name") or f"part_{idx + 1}")
        leaf_node = f"{tier}/{layer}/{part_id}"
        extras = _node_bim_extras(obj, tier, layer)

        # True glTF 2.0 mesh instancing: deduplicate identical local-space mesh + material buffers
        q_verts = np.round(mesh.vertices, 4).astype(np.float32)
        q_faces = np.asarray(mesh.faces, dtype=np.int32)
        sig = hashlib.sha1()
        sig.update(
            f"{pbr_mat.name}|{pbr_mat.metallicFactor:.3f}|{pbr_mat.roughnessFactor:.3f}|{pbr_mat.alphaMode}|"
            f"{q_verts.shape}|{q_faces.shape}".encode("utf-8")
        )
        sig.update(q_verts.tobytes())
        sig.update(q_faces.tobytes())
        geom_key = f"inst_{sig.hexdigest()[:16]}"

        if geom_key not in shared_geom_keys:
            scene.geometry[geom_key] = mesh
            shared_geom_keys.add(geom_key)
        scene.graph.update(
            frame_to=leaf_node,
            frame_from=group_node,
            matrix=world_yup,
            geometry=geom_key,
            metadata=extras,
        )

    instanced_batches: dict[str, dict[str, Any]] = {}
    for b_idx, (_, grp_objs) in enumerate(pattern_groups.items()):
        rep_obj = grp_objs[0]
        try:
            mesh, _ = _build_local_mesh_and_world(rep_obj)
        except Exception:
            if strict or "_native_mesh" in rep_obj:
                raise
            continue
        if mesh is None or mesh.is_empty or len(mesh.faces) == 0:
            continue
        color = _resolve_color(rep_obj, quality)
        layer = str(rep_obj.get("layer") or rep_obj.get("category") or "misc")
        tier = str(rep_obj.get("structural_tier") or classify_layer(layer).tier)

        mesh.apply_transform(_Z_UP_TO_Y_UP)
        pbr_mat = _get_or_create_pbr_material(mat_cache, rep_obj, color)
        mesh.visual = trimesh.visual.TextureVisuals(material=pbr_mat)

        if tier not in created_tiers:
            scene.graph.update(frame_to=tier, frame_from=scene.graph.base_frame)
            created_tiers.add(tier)
        group_node = f"{tier}/{layer}"
        if group_node not in created_layer_groups:
            scene.graph.update(frame_to=group_node, frame_from=tier)
            created_layer_groups.add(group_node)

        q_verts = np.round(mesh.vertices, 4).astype(np.float32)
        q_faces = np.asarray(mesh.faces, dtype=np.int32)
        sig = hashlib.sha1()
        sig.update(
            f"{pbr_mat.name}|{pbr_mat.metallicFactor:.3f}|{pbr_mat.roughnessFactor:.3f}|{pbr_mat.alphaMode}|"
            f"{q_verts.shape}|{q_faces.shape}".encode("utf-8")
        )
        sig.update(q_verts.tobytes())
        sig.update(q_faces.tobytes())
        geom_key = f"inst_{sig.hexdigest()[:16]}"
        if geom_key not in shared_geom_keys:
            scene.geometry[geom_key] = mesh
            shared_geom_keys.add(geom_key)

        n_inst = len(grp_objs)
        translations = np.empty((n_inst, 3), dtype=np.float32)
        rotations = np.empty((n_inst, 4), dtype=np.float32)
        scales = np.empty((n_inst, 3), dtype=np.float32)
        has_non_unit_scale = False
        for i_inst, inst_obj in enumerate(grp_objs):
            world_zup_i = _object_world_matrix_zup(inst_obj)
            world_yup_i = _Z_UP_TO_Y_UP @ world_zup_i @ z2y_inv
            t, q, s = _decompose_matrix_trs(world_yup_i)
            translations[i_inst] = t
            rotations[i_inst] = q
            scales[i_inst] = s
            if abs(s[0] - 1.0) > 1e-4 or abs(s[1] - 1.0) > 1e-4 or abs(s[2] - 1.0) > 1e-4:
                has_non_unit_scale = True

        batch_node = f"{tier}/{layer}/gpu_inst_{b_idx + 1}"
        extras = {
            **_node_bim_extras(rep_obj, tier, layer),
            "type_id": str(rep_obj.get("type_id") or ""),
            "pattern_id": str(rep_obj.get("pattern_id") or ""),
            "instance_count": n_inst,
        }
        scene.graph.update(
            frame_to=batch_node,
            frame_from=group_node,
            matrix=np.eye(4, dtype=np.float64),
            geometry=geom_key,
            metadata=extras,
        )
        instanced_batches[batch_node] = {
            "translations": translations,
            "rotations": rotations,
            "scales": scales,
            "has_non_unit_scale": has_non_unit_scale,
        }

    if quality == "preview" and pier_meshes:
        merged = _merge_boxes(pier_meshes)
        if merged is not None:
            p_col = LAYER_COLORS.get("piers", (150, 150, 158, 255))
            p_mat = _get_or_create_pbr_material(mat_cache, {"layer": "piers", "material_family": "concrete"}, p_col)
            merged.visual = trimesh.visual.TextureVisuals(material=p_mat)
            if "primary_structural_core" not in created_tiers:
                scene.graph.update(frame_to="primary_structural_core", frame_from=scene.graph.base_frame)
            if "primary_structural_core/piers" not in created_layer_groups:
                scene.graph.update(frame_to="primary_structural_core/piers", frame_from="primary_structural_core")
            scene.add_geometry(
                merged,
                node_name="primary_structural_core/piers/merged",
                geom_name="primary_structural_core/piers/merged_mesh",
                parent_node_name="primary_structural_core/piers",
            )

    if len(scene.geometry) == 0:
        if strict:
            raise ValueError("GLB export produced no geometry")
        fallback = trimesh.creation.box(extents=[1, 1, 1])
        fallback.apply_transform(_Z_UP_TO_Y_UP)
        scene.add_geometry(fallback)
    glb_bytes = scene.export(file_type="glb", include_normals=True)
    if instanced_batches:
        glb_bytes = _inject_ext_mesh_gpu_instancing(glb_bytes, instanced_batches)
    return glb_bytes
