"""Procedural Real-World CAD Mesh Synthesizer for Universal Components (Backend GLB Engine).

Pure NumPy + Trimesh engine requiring zero optional Shapely/Manifold binaries.
Generates crisp-creased architectural, mechanical, geotechnical, structural, MEPF,
transportation, hydraulic, and temporary-works 3D geometry synchronized with frontend CAD utils.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh

from app.domain.routing_errors import UnsupportedCadProfileError
from app.domain.catalog_geometry import catalog_box_parts, wind_blade_sections
from app.domain.universal_component import resolve_effective_profile, resolve_thread_pitch_mm


def _polygon_signed_area_2d(pts: list[tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def _earclip_2d(poly_pts: list[tuple[float, float]]) -> tuple[list[tuple[float, float]], list[tuple[int, int, int]]]:
    pts = [(float(x), float(y)) for x, y in poly_pts]
    if len(pts) > 3 and abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    if len(pts) < 3:
        return pts, []
    if _polygon_signed_area_2d(pts) < 0.0:
        pts.reverse()

    n = len(pts)
    indices = list(range(n))
    tris: list[tuple[int, int, int]] = []

    def cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def in_tri(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        c1 = cross(a, b, p)
        c2 = cross(b, c, p)
        c3 = cross(c, a, p)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    guard = n * n * 2
    while len(indices) > 3 and guard > 0:
        guard -= 1
        ear_found = False
        m = len(indices)
        for i in range(m):
            ip = indices[(i - 1) % m]
            ic = indices[i]
            inx = indices[(i + 1) % m]
            pa, pb, pc = pts[ip], pts[ic], pts[inx]
            if cross(pa, pb, pc) <= 1e-10:
                continue
            blocked = False
            for j in indices:
                if j in (ip, ic, inx):
                    continue
                if in_tri(pts[j], pa, pb, pc):
                    blocked = True
                    break
            if not blocked:
                tris.append((ip, ic, inx))
                indices.pop(i)
                ear_found = True
                break
        if not ear_found:
            break
    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))
    return pts, tris


def _bridge_hole(outer: list[tuple[float, float]], hole: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Splice an inner CW hole into a CCW outer ring using mutual rightmost visible bridge."""
    if _polygon_signed_area_2d(outer) < 0.0:
        outer = list(reversed(outer))
    if _polygon_signed_area_2d(hole) > 0.0:
        hole = list(reversed(hole))
    # Find rightmost vertex in hole (guaranteed convex/extreme in X) and nearest outer vertex to its right
    h_idx = max(range(len(hole)), key=lambda i: hole[i][0])
    hx, hy = hole[h_idx]
    best_o = min(
        range(len(outer)),
        key=lambda j: (outer[j][0] - hx) ** 2 + (outer[j][1] - hy) ** 2 + (1e6 if outer[j][0] < hx - 1e-6 else 0.0),
    )
    bridged = (
        outer[: best_o + 1]
        + hole[h_idx:]
        + hole[: h_idx + 1]
        + [outer[best_o]]
        + outer[best_o + 1 :]
    )
    return bridged


def extrude_profile_z(
    outer_xy: list[tuple[float, float]],
    depth: float,
    holes_xy: list[list[tuple[float, float]]] | None = None,
    *,
    centered: bool = True,
) -> trimesh.Trimesh:
    """Extrude any 2D polygon (+ optional holes) along local Z with valid closed side walls."""
    ring_loops: list[list[tuple[float, float]]] = [list(outer_xy)]
    merged_ring = list(outer_xy)
    for h in holes_xy or []:
        if len(h) >= 3:
            ring_loops.append(list(h))
            merged_ring = _bridge_hole(merged_ring, h)

    pts2d, cap_tris = _earclip_2d(merged_ring)
    if len(pts2d) < 3 or not cap_tris:
        return trimesh.creation.box(extents=[0.1, 0.1, max(0.01, depth)])

    z0 = -0.5 * depth if centered else 0.0
    z1 = 0.5 * depth if centered else depth

    # Build top + bottom caps using unique vertex sets from cap_tris, plus crisp side quads per original loop
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []

    n_cap = len(pts2d)
    for x, y in pts2d:
        verts.append((x, y, z0))
    for x, y in pts2d:
        verts.append((x, y, z1))
    for a, b, c in cap_tris:
        faces.append((a, c, b))
        faces.append((n_cap + a, n_cap + b, n_cap + c))

    for loop in ring_loops:
        lpts = list(loop)
        if len(lpts) > 2 and abs(lpts[0][0] - lpts[-1][0]) < 1e-9 and abs(lpts[0][1] - lpts[-1][1]) < 1e-9:
            lpts.pop()
        is_hole = loop is not ring_loops[0]
        if (not is_hole and _polygon_signed_area_2d(lpts) < 0) or (is_hole and _polygon_signed_area_2d(lpts) > 0):
            lpts.reverse()
        m = len(lpts)
        base = len(verts)
        for i in range(m):
            x0, y0 = lpts[i]
            x1, y1 = lpts[(i + 1) % m]
            verts.extend([(x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1)])
            vi = base + i * 4
            faces.append((vi, vi + 1, vi + 2))
            faces.append((vi, vi + 2, vi + 3))

    return trimesh.Trimesh(vertices=np.asarray(verts, dtype=float), faces=np.asarray(faces, dtype=int), process=True)


def _lathe_profile(rz_points: list[tuple[float, float]], segs: int = 24) -> trimesh.Trimesh:
    """Revolve piecewise (radius, z) polyline around Z axis into a closed solid mesh."""
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    rings: list[list[int]] = []
    for r, z in rz_points:
        r_cl = max(0.0, float(r))
        if r_cl < 1e-6:
            idx = len(verts)
            verts.append((0.0, 0.0, float(z)))
            rings.append([idx])
        else:
            ring: list[int] = []
            for s in range(segs):
                a = (2.0 * math.pi * s) / segs
                ring.append(len(verts))
                verts.append((r_cl * math.cos(a), r_cl * math.sin(a), float(z)))
            rings.append(ring)
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1 and len(r1) == segs:
            for s in range(segs):
                faces.append((r0[0], r1[(s + 1) % segs], r1[s]))
        elif len(r0) == segs and len(r1) == 1:
            for s in range(segs):
                faces.append((r0[s], r0[(s + 1) % segs], r1[0]))
        elif len(r0) == segs and len(r1) == segs:
            for s in range(segs):
                sn = (s + 1) % segs
                faces.append((r0[s], r0[sn], r1[sn]))
                faces.append((r0[s], r1[sn], r1[s]))
    return trimesh.Trimesh(vertices=np.asarray(verts, dtype=float), faces=np.asarray(faces, dtype=int), process=True)


def _chamfered_hex_prism(s_m: float, h_m: float, bore_r: float = 0.0, double_chamfer: bool = False) -> trimesh.Trimesh:
    hex_r = s_m / math.sqrt(3.0)
    hex_pts = [(hex_r * math.cos(i * math.pi / 3.0), hex_r * math.sin(i * math.pi / 3.0)) for i in range(6)]
    holes = (
        [[(bore_r * math.cos(i * math.pi / 10.0), bore_r * math.sin(i * math.pi / 10.0)) for i in range(20)]]
        if bore_r > 1e-4 and bore_r < s_m * 0.45
        else None
    )
    chamfer_h = min(h_m * 0.18, (hex_r - s_m * 0.5) * math.tan(math.radians(30.0)))
    core_h = max(h_m * 0.4, h_m - chamfer_h * (2.0 if double_chamfer else 1.0))
    body = extrude_profile_z(hex_pts, core_h, holes, centered=True)
    if double_chamfer:
        pass
    else:
        body.apply_translation([0.0, 0.0, -0.5 * chamfer_h])
    parts = [body]
    top_crown = _lathe_profile(
        [(bore_r, 0.5 * h_m - chamfer_h), (s_m * 0.48, 0.5 * h_m), (hex_r * 0.99, 0.5 * h_m - chamfer_h)],
        segs=18,
    ) if bore_r > 1e-4 else _lathe_profile(
        [(0.0, 0.5 * h_m), (s_m * 0.48, 0.5 * h_m), (hex_r * 0.99, 0.5 * h_m - chamfer_h), (0.0, 0.5 * h_m - chamfer_h)],
        segs=18,
    )
    parts.append(top_crown)
    if double_chamfer:
        bot_crown = top_crown.copy()
        bot_crown.apply_transform(trimesh.transformations.rotation_matrix(math.pi, [1.0, 0.0, 0.0]))
        parts.append(bot_crown)
    return trimesh.util.concatenate(parts)


def _helical_prism(r_in: float, r_out: float, wire_h: float, pitch: float, turns: float, radial_segs: int = 24) -> trimesh.Trimesh:
    steps = max(12, int(round(turns * radial_segs)))
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    z_start = -0.5 * turns * pitch
    for i in range(steps + 1):
        t = i / steps
        ang = t * turns * 2.0 * math.pi
        ca, sa = math.cos(ang), math.sin(ang)
        zc = z_start + t * turns * pitch
        verts.extend([
            (r_in * ca, r_in * sa, zc - 0.5 * wire_h),
            (r_out * ca, r_out * sa, zc - 0.5 * wire_h),
            (r_out * ca, r_out * sa, zc + 0.5 * wire_h),
            (r_in * ca, r_in * sa, zc + 0.5 * wire_h),
        ])
    for i in range(steps):
        a, b = i * 4, (i + 1) * 4
        for s in range(4):
            sn = (s + 1) % 4
            faces.append((a + s, b + s, b + sn))
            faces.append((a + s, b + sn, a + sn))
    # End caps
    faces.extend([(0, 2, 1), (0, 3, 2)])
    end = steps * 4
    faces.extend([(end, end + 1, end + 2), (end, end + 2, end + 3)])
    return trimesh.Trimesh(vertices=np.asarray(verts, dtype=float), faces=np.asarray(faces, dtype=int), process=True)


def _chamfered_fillet_rect_pts(w: float, h: float, r_c: float, arc_segs: int = 4) -> list[tuple[float, float]]:
    rc = min(r_c, w * 0.45, h * 0.45)
    hw, hh = 0.5 * w, 0.5 * h
    if rc <= 1e-5:
        return [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    pts: list[tuple[float, float]] = []
    corners = [
        (hw - rc, hh - rc, 0.0, math.pi * 0.5),
        (-hw + rc, hh - rc, math.pi * 0.5, math.pi),
        (-hw + rc, -hh + rc, math.pi, math.pi * 1.5),
        (hw - rc, -hh + rc, math.pi * 1.5, math.pi * 2.0),
    ]
    for cx, cy, a0, a1 in corners:
        for k in range(arc_segs + 1):
            a = a0 + (a1 - a0) * (k / arc_segs)
            pts.append((cx + rc * math.cos(a), cy + rc * math.sin(a)))
    return pts


def _swept_tube_path(
    pts: list[list[float] | tuple[float, float, float]],
    radius: float,
    segs: int = 12,
    *,
    bend_radius_m: float | None = None,
) -> trimesh.Trimesh:
    if len(pts) < 2:
        return trimesh.creation.cylinder(radius=radius, height=0.1, sections=segs)
    # Build smooth tangent polyline by inserting true circular mandrel-arc points at bends
    dense: list[np.ndarray] = [np.asarray(pts[0], dtype=float)]
    r_centerline = max(radius * 1.5, bend_radius_m if bend_radius_m is not None else radius * 2.5)
    for i in range(1, len(pts) - 1):
        p_prev = dense[-1]
        p_curr = np.asarray(pts[i], dtype=float)
        p_next = np.asarray(pts[i + 1], dtype=float)
        v1 = p_curr - p_prev
        v2 = p_next - p_curr
        l1, l2 = float(np.linalg.norm(v1)), float(np.linalg.norm(v2))
        if l1 < 1e-5 or l2 < 1e-5:
            if float(np.linalg.norm(p_curr - p_prev)) > 1e-5:
                dense.append(p_curr)
            continue
        u1, u2 = v1 / l1, v2 / l2
        dot = float(np.clip(np.dot(u1, u2), -0.9999, 0.9999))
        theta = math.acos(dot)
        if 0.03 < theta < math.pi - 0.02:
            tan_half = math.tan(theta * 0.5)
            t_dist = min(l1 * 0.45, l2 * 0.45, r_centerline * tan_half)
            r_eff = t_dist / max(1e-4, tan_half)
            a_pt = p_curr - u1 * t_dist
            n_in = u2 - dot * u1
            n_norm = float(np.linalg.norm(n_in))
            if t_dist > 1e-4 and n_norm > 1e-6:
                n_in = n_in / n_norm
                arc_center = a_pt + r_eff * n_in
                rad_start = a_pt - arc_center
                for k in range(7):
                    ang = (theta * k) / 6.0
                    dense.append(arc_center + rad_start * math.cos(ang) + u1 * (r_eff * math.sin(ang)))
            else:
                dense.append(p_curr)
        else:
            dense.append(p_curr)
    dense.append(np.asarray(pts[-1], dtype=float))

    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    up = np.array([0.0, 0.0, 1.0])
    for idx, pt in enumerate(dense):
        if idx == 0:
            tangent = dense[1] - dense[0]
        elif idx == len(dense) - 1:
            tangent = dense[-1] - dense[-2]
        else:
            tangent = dense[idx + 1] - dense[idx - 1]
        nrm = float(np.linalg.norm(tangent))
        tz = tangent / nrm if nrm > 1e-7 else up
        ref = np.array([1.0, 0.0, 0.0]) if abs(tz[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
        tx = np.cross(ref, tz)
        tx /= max(1e-8, float(np.linalg.norm(tx)))
        ty = np.cross(tz, tx)
        for s in range(segs):
            a = (2.0 * math.pi * s) / segs
            v = pt + radius * (math.cos(a) * tx + math.sin(a) * ty)
            verts.append((float(v[0]), float(v[1]), float(v[2])))
    for i in range(len(dense) - 1):
        a0, b0 = i * segs, (i + 1) * segs
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append((a0 + s, a0 + sn, b0 + sn))
            faces.append((a0 + s, b0 + sn, b0 + s))
    # Cap start and end
    c_start = len(verts)
    verts.append((float(dense[0][0]), float(dense[0][1]), float(dense[0][2])))
    c_end = len(verts)
    verts.append((float(dense[-1][0]), float(dense[-1][1]), float(dense[-1][2])))
    last_ring = (len(dense) - 1) * segs
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append((c_start, sn, s))
        faces.append((c_end, last_ring + s, last_ring + sn))
    return trimesh.Trimesh(vertices=np.asarray(verts, dtype=float), faces=np.asarray(faces, dtype=int), process=True)


def _rolled_i_shape_pts(
    bf: float,
    d: float,
    tw: float,
    tf: float,
    r1: float,
    r2: float = 0.0,
    taper_deg: float = 0.0,
) -> list[tuple[float, float]]:
    hf, hd, hw = 0.5 * bf, 0.5 * d, 0.5 * tw
    rr = min(r1, max(0.0, hf - hw - 0.002), max(0.0, hd - tf - 0.002))
    rt = max(0.0, min(r2, tf * 0.45, max(0.0, hf - hw - rr - 0.001)))
    tan_t = math.tan(math.radians(max(0.0, min(15.0, taper_deg))))
    x_mid = 0.5 * (hf + hw)
    tf_tip = max(0.004, tf - (hf - x_mid) * tan_t)
    tf_root = min(hd * 0.45, tf - (hw - x_mid) * tan_t)
    if rr < 0.002 and rt < 0.001 and tan_t <= 1e-5:
        return [
            (-hf, -hd), (hf, -hd), (hf, -hd + tf), (hw, -hd + tf),
            (hw, hd - tf), (hf, hd - tf), (hf, hd), (-hf, hd),
            (-hf, hd - tf), (-hw, hd - tf), (-hw, -hd + tf), (-hf, -hd + tf),
        ]
    pts: list[tuple[float, float]] = [(-hf, -hd), (hf, -hd)]
    if rt >= 0.001:
        for k in range(3):
            a = 0.0 + (math.pi * 0.5) * (k / 2.0)
            pts.append((hf - rt + rt * math.cos(a), -hd + tf_tip - rt + rt * math.sin(a)))
    else:
        pts.append((hf, -hd + tf_tip))
    if rr >= 0.002:
        pts.append((hw + rr, -hd + tf_root))
        for cx, cy, a0, a1 in [
            (hw + rr, -hd + tf_root + rr, -math.pi * 0.5, -math.pi),
            (hw + rr, hd - tf_root - rr, math.pi, math.pi * 0.5),
        ]:
            for k in range(4):
                a = a0 + (a1 - a0) * (k / 3.0)
                pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    else:
        pts.extend([(hw, -hd + tf_root), (hw, hd - tf_root)])
    if rt >= 0.001:
        for k in range(3):
            a = -math.pi * 0.5 + (math.pi * 0.5) * (k / 2.0)
            pts.append((hf - rt + rt * math.cos(a), hd - tf_tip + rt + rt * math.sin(a)))
    else:
        pts.append((hf, hd - tf_tip))
    pts.extend([(hf, hd), (-hf, hd)])
    if rt >= 0.001:
        for k in range(3):
            a = math.pi + (math.pi * 0.5) * (k / 2.0)
            pts.append((-hf + rt + rt * math.cos(a), hd - tf_tip + rt + rt * math.sin(a)))
    else:
        pts.append((-hf, hd - tf_tip))
    if rr >= 0.002:
        for cx, cy, a0, a1 in [
            (-hw - rr, hd - tf_root - rr, math.pi * 0.5, 0.0),
            (-hw - rr, -hd + tf_root + rr, 0.0, -math.pi * 0.5),
        ]:
            for k in range(4):
                a = a0 + (a1 - a0) * (k / 3.0)
                pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    else:
        pts.extend([(-hw, hd - tf_root), (-hw, -hd + tf_root)])
    if rt >= 0.001:
        for k in range(3):
            a = math.pi * 0.5 + (math.pi * 0.5) * (k / 2.0)
            pts.append((-hf + rt + rt * math.cos(a), -hd + tf_tip - rt + rt * math.sin(a)))
    else:
        pts.append((-hf, -hd + tf_tip))
    return pts


def _rolled_c_channel_pts(
    bf: float,
    d: float,
    tw: float,
    tf: float,
    r1: float,
    r2: float = 0.0,
    taper_deg: float = 0.0,
) -> list[tuple[float, float]]:
    hf, hd = 0.5 * bf, 0.5 * d
    rr = min(r1, max(0.0, bf - tw - 0.002), max(0.0, hd - tf - 0.002))
    rt = max(0.0, min(r2, tf * 0.45, max(0.0, bf - tw - rr - 0.001)))
    tan_t = math.tan(math.radians(max(0.0, min(15.0, taper_deg))))
    tf_tip = max(0.004, tf - hf * tan_t)
    tf_root = min(hd * 0.42, tf - (-hf + tw) * tan_t)
    if rr < 0.002 and rt < 0.001 and tan_t <= 1e-5:
        return [
            (-hf, -hd), (hf, -hd), (hf, -hd + tf), (-hf + tw, -hd + tf),
            (-hf + tw, hd - tf), (hf, hd - tf), (hf, hd), (-hf, hd),
        ]
    pts: list[tuple[float, float]] = [(-hf, -hd), (hf, -hd)]
    if rt >= 0.001:
        for k in range(3):
            a = 0.0 + (math.pi * 0.5) * (k / 2.0)
            pts.append((hf - rt + rt * math.cos(a), -hd + tf_tip - rt + rt * math.sin(a)))
    else:
        pts.append((hf, -hd + tf_tip))
    if rr >= 0.002:
        for cx, cy, a0, a1 in [
            (-hf + tw + rr, -hd + tf_root + rr, -math.pi * 0.5, -math.pi),
            (-hf + tw + rr, hd - tf_root - rr, math.pi, math.pi * 0.5),
        ]:
            for k in range(4):
                a = a0 + (a1 - a0) * (k / 3.0)
                pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    else:
        pts.extend([(-hf + tw, -hd + tf_root), (-hf + tw, hd - tf_root)])
    if rt >= 0.001:
        for k in range(3):
            a = -math.pi * 0.5 + (math.pi * 0.5) * (k / 2.0)
            pts.append((hf - rt + rt * math.cos(a), hd - tf_tip + rt + rt * math.sin(a)))
    else:
        pts.append((hf, hd - tf_tip))
    pts.extend([(hf, hd), (-hf, hd)])
    return pts


def _wind_blade(length: float, root_chord: float, tip_chord: float) -> trimesh.Trimesh:
    rings = wind_blade_sections(length, root_chord, tip_chord)
    spans, samples = len(rings) - 1, len(rings[0])
    vertices = [vertex for ring in rings for vertex in ring]
    faces = []
    for span in range(spans):
        root = span * samples
        tip = root + samples
        for index in range(samples):
            next_index = (index + 1) % samples
            faces.extend([(root + index, tip + next_index, root + next_index),
                          (root + index, tip + index, tip + next_index)])
    for index in range(1, samples - 1):
        faces.extend([(0, index, index + 1),
                      (spans * samples, spans * samples + index + 1, spans * samples + index)])
    return trimesh.Trimesh(vertices=vertices, faces=faces)


def _build_thickened_shell_grid_mesh(
    shell_grid: list[list[list[float] | tuple[float, float, float]]],
    pos_ref: list[float] | tuple[float, float, float],
    thickness_m: float,
) -> trimesh.Trimesh:
    """Build a watertight thickened 3D shell mesh (top + normal-offset bottom + closed rim).

    Coordinates in `shell_grid` are world ENU meters; `pos_ref` is subtracted so the
    returned Trimesh is in the component's local frame (matching Three.js and CesiumJS).
    """
    pts = np.asarray(shell_grid, dtype=float)
    if pts.ndim != 3 or pts.shape[0] < 2 or pts.shape[1] < 2 or pts.shape[2] < 3:
        return trimesh.creation.box(extents=[1.0, 1.0, max(0.02, thickness_m)])
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    ref = np.asarray(pos_ref[:3], dtype=float)
    local = pts[:, :, :3] - ref[None, None, :]
    thk = max(0.015, float(thickness_m))

    # Accumulate area-weighted vertex normals aligned with CCW cell winding
    normals = np.zeros((rows, cols, 3), dtype=float)
    fallback_n = np.array([0.0, 0.0, 1.0], dtype=float)
    for r in range(rows - 1):
        for c in range(cols - 1):
            p00 = local[r, c]
            p01 = local[r, c + 1]
            p10 = local[r + 1, c]
            p11 = local[r + 1, c + 1]
            n1 = np.cross(p01 - p00, p11 - p00)
            n2 = np.cross(p11 - p00, p10 - p00)
            if float(np.linalg.norm(n1)) > 1e-10:
                normals[r, c] += n1
                normals[r, c + 1] += n1
                normals[r + 1, c + 1] += n1
            if float(np.linalg.norm(n2)) > 1e-10:
                normals[r, c] += n2
                normals[r + 1, c + 1] += n2
                normals[r + 1, c] += n2
    n_sum = normals.reshape(-1, 3).sum(axis=0)
    if float(np.linalg.norm(n_sum)) > 1e-9:
        fallback_n = n_sum / float(np.linalg.norm(n_sum))
    for r in range(rows):
        for c in range(cols):
            mag = float(np.linalg.norm(normals[r, c]))
            normals[r, c] = (normals[r, c] / mag) if mag > 1e-9 else fallback_n

    half_t = 0.5 * thk
    top_v = (local + half_t * normals).reshape(-1, 3)
    bot_v = (local - half_t * normals).reshape(-1, 3)
    verts = np.vstack([top_v, bot_v])
    n_top = rows * cols

    def _tid(r: int, c: int) -> int:
        return r * cols + c

    def _bid(r: int, c: int) -> int:
        return n_top + r * cols + c

    faces: list[list[int]] = []

    def _add_tri(i0: int, i1: int, i2: int) -> None:
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        if float(np.linalg.norm(np.cross(v1 - v0, v2 - v0))) > 1e-10:
            faces.append([i0, i1, i2])

    for r in range(rows - 1):
        for c in range(cols - 1):
            t00, t01, t10, t11 = _tid(r, c), _tid(r, c + 1), _tid(r + 1, c), _tid(r + 1, c + 1)
            b00, b01, b10, b11 = _bid(r, c), _bid(r, c + 1), _bid(r + 1, c), _bid(r + 1, c + 1)
            _add_tri(t00, t01, t11)
            _add_tri(t00, t11, t10)
            _add_tri(b00, b11, b01)
            _add_tri(b00, b10, b11)

    # Closed perimeter rim along all 4 boundaries (outward CCW)
    for c in range(cols - 1):
        _add_tri(_tid(0, c), _bid(0, c), _bid(0, c + 1))
        _add_tri(_tid(0, c), _bid(0, c + 1), _tid(0, c + 1))
        _add_tri(_tid(rows - 1, c), _tid(rows - 1, c + 1), _bid(rows - 1, c + 1))
        _add_tri(_tid(rows - 1, c), _bid(rows - 1, c + 1), _bid(rows - 1, c))
    for r in range(rows - 1):
        _add_tri(_tid(r, 0), _tid(r + 1, 0), _bid(r + 1, 0))
        _add_tri(_tid(r, 0), _bid(r + 1, 0), _bid(r, 0))
        _add_tri(_tid(r, cols - 1), _bid(r, cols - 1), _bid(r + 1, cols - 1))
        _add_tri(_tid(r, cols - 1), _bid(r + 1, cols - 1), _tid(r + 1, cols - 1))

    if not faces:
        return trimesh.creation.box(extents=[1.0, 1.0, thk])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=True)
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def _build_detailed_shell_grid_mesh(
    shell_grid: list[Any],
    pos_ref: list[float] | tuple[float, ...],
    thickness_m: float,
    *,
    profile: str = "",
    catalog_id: str = "",
    variant_id: str = "",
    detailed: bool = True,
) -> trimesh.Trimesh:
    base_mesh = _build_thickened_shell_grid_mesh(shell_grid, pos_ref, thickness_m)
    if not detailed:
        return base_mesh
    pts = np.asarray(shell_grid, dtype=float)
    if pts.ndim != 3 or pts.shape[0] < 2 or pts.shape[1] < 2 or pts.shape[2] < 3:
        return base_mesh
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    ref = np.asarray(pos_ref[:3], dtype=float)
    local = pts[:, :, :3] - ref[None, None, :]
    thk = max(0.015, float(thickness_m))

    normals = np.zeros((rows, cols, 3), dtype=float)
    fallback_n = np.array([0.0, 0.0, 1.0], dtype=float)
    for r in range(rows - 1):
        for c in range(cols - 1):
            p00, p01, p10, p11 = local[r, c], local[r, c + 1], local[r + 1, c], local[r + 1, c + 1]
            n1 = np.cross(p01 - p00, p11 - p00)
            n2 = np.cross(p11 - p00, p10 - p00)
            if float(np.linalg.norm(n1)) > 1e-10:
                normals[r, c] += n1
                normals[r, c + 1] += n1
                normals[r + 1, c + 1] += n1
            if float(np.linalg.norm(n2)) > 1e-10:
                normals[r, c] += n2
                normals[r + 1, c + 1] += n2
                normals[r + 1, c] += n2
    n_sum = normals.reshape(-1, 3).sum(axis=0)
    if float(np.linalg.norm(n_sum)) > 1e-9:
        fallback_n = n_sum / float(np.linalg.norm(n_sum))
    for r in range(rows):
        for c in range(cols):
            mag = float(np.linalg.norm(normals[r, c]))
            normals[r, c] = (normals[r, c] / mag) if mag > 1e-9 else fallback_n

    bars: list[trimesh.Trimesh] = [base_mesh]

    def _add_bar(a: np.ndarray, b: np.ndarray, na: np.ndarray, nb: np.ndarray, radius_m: float, offset_m: float) -> None:
        pa = a + na * offset_m
        pb = b + nb * offset_m
        if float(np.linalg.norm(pb - pa)) <= 0.015:
            return
        bars.append(
            trimesh.creation.cylinder(
                radius=max(0.008, radius_m),
                segment=np.array([pa, pb], dtype=float),
                sections=4,
            )
        )

    vid_u = (variant_id or "").upper()
    is_louver = profile == "louver_screen" or catalog_id == "arch_cladding_louvers" or "LOUVER" in vid_u
    is_seam_roof = profile == "roof_assembly" or catalog_id == "arch_roofing_waterproof" or "SEAM" in vid_u

    if profile == "curtain_wall" or catalog_id == "arch_curtain_wall":
        off = 0.5 * thk + 0.018
        for c in range(cols):
            for r in range(rows - 1):
                _add_bar(local[r, c], local[r + 1, c], normals[r, c], normals[r + 1, c], 0.030, off)
        for r in range(rows):
            for c in range(cols - 1):
                _add_bar(local[r, c], local[r, c + 1], normals[r, c], normals[r, c + 1], 0.024, off * 0.85)
    elif is_louver:
        n_blades = 4
        off = 0.5 * thk + 0.025
        for b_i in range(1, n_blades + 1):
            frac = b_i / (n_blades + 1)
            r_pos = frac * (rows - 1)
            r0 = min(rows - 2, int(r_pos))
            alpha = r_pos - r0
            for c in range(cols - 1):
                pa = (1.0 - alpha) * local[r0, c] + alpha * local[r0 + 1, c]
                pb = (1.0 - alpha) * local[r0, c + 1] + alpha * local[r0 + 1, c + 1]
                na = (1.0 - alpha) * normals[r0, c] + alpha * normals[r0 + 1, c]
                nb = (1.0 - alpha) * normals[r0, c + 1] + alpha * normals[r0 + 1, c + 1]
                _add_bar(pa, pb, na, nb, 0.028, off)
    elif is_seam_roof:
        off = 0.5 * thk + 0.020
        n_seams = max(cols, min(7, cols * 2 - 1))
        for s_i in range(n_seams):
            c_pos = (s_i / max(1, n_seams - 1)) * (cols - 1)
            c0 = min(cols - 2, int(c_pos))
            beta = c_pos - c0
            for r in range(rows - 1):
                pa = (1.0 - beta) * local[r, c0] + beta * local[r, c0 + 1]
                pb = (1.0 - beta) * local[r + 1, c0] + beta * local[r + 1, c0 + 1]
                na = (1.0 - beta) * normals[r, c0] + beta * normals[r + 1, c0]
                nb = (1.0 - beta) * normals[r, c0 + 1] + beta * normals[r + 1, c0 + 1]
                _add_bar(pa, pb, na, nb, 0.022, off)

    return bars[0] if len(bars) == 1 else trimesh.util.concatenate(bars)


def _build_freeform_recipe_mesh(
    profile: str,
    geom: dict[str, Any],
    obj: dict[str, Any],
    w_m: float,
    h_m: float,
    l_m: float,
    t_m: float,
    *,
    detailed: bool,
) -> trimesh.Trimesh:
    """Build watertight Trimesh for freeform_loft/revolve/sweep/shell/boolean matching OCP B-Rep."""
    from app.services.design.arch_freeform_cad import (
        _build_primitive_trimesh,
        _dedupe_loop,
        _polygon_signed_area_xy,
        _resample_closed_loop_2d,
        _revolve_trimesh,
        _skin_rings_watertight,
        _sweep_trimesh,
        _voxel_boolean_trimesh,
    )

    fr = geom.get("freeform_recipe") if isinstance(geom.get("freeform_recipe"), dict) else {}

    if profile == "freeform_shell":
        grid_m = fr.get("shell_grid_m") or geom.get("shell_grid")
        thk_m = max(0.015, float(fr.get("shell_thickness_mm") or t_m * 1000.0) / 1000.0)
        if isinstance(grid_m, list) and len(grid_m) >= 2 and isinstance(grid_m[0], list) and len(grid_m[0]) >= 2:
            if fr.get("shell_grid_m"):
                pos_ref: list[float] | tuple[float, ...] = [0.0, 0.0, 0.0]
            else:
                pos_ref = (
                    obj.get("center")
                    or (obj.get("transform") or {}).get("position")
                    or ((obj.get("universal") or {}).get("placement") or {}).get("position_m")
                    or [0.0, 0.0, 0.0]
                )
            return _build_thickened_shell_grid_mesh(grid_m, pos_ref, thk_m)
        fallback_grid = [
            [[float(x), float(y), 0.4 * float(x) * float(y) / max(1.0, w_m)] for x in np.linspace(-0.5 * w_m, 0.5 * w_m, 7)]
            for y in np.linspace(-0.5 * h_m, 0.5 * h_m, 7)
        ]
        return _build_thickened_shell_grid_mesh(fallback_grid, [0.0, 0.0, 0.0], thk_m)

    if profile == "freeform_loft":
        profiles = fr.get("profiles_xy_or_xyz_m")
        heights_m = fr.get("heights_m")
        if not profiles or len(profiles) < 2:
            return trimesh.creation.box(extents=[w_m, h_m, max(0.02, t_m)])
        has_z = len(profiles[0][0]) >= 3
        if not has_z:
            if heights_m is None:
                heights_m = [float(i) * 3.5 for i in range(len(profiles))]
            if len(heights_m) != len(profiles):
                raise ValueError("heights_m length must match profiles length.")
        raw_loops = [_dedupe_loop(np.asarray(pr, dtype=np.float64)) for pr in profiles]
        n_target = max(len(pr) for pr in raw_loops)
        same_count = len({len(pr) for pr in raw_loops}) == 1
        rings_3d: list[np.ndarray] = []
        rings_2d: list[np.ndarray] = []
        for idx, loop in enumerate(raw_loops):
            loop_n = loop if same_count else _resample_closed_loop_2d(loop, n_target)
            xy = loop_n[:, :2]
            if _polygon_signed_area_xy(xy) < 0.0:
                loop_n = loop_n[::-1].copy()
                xy = loop_n[:, :2]
            if has_z and loop_n.shape[1] >= 3:
                ring3 = loop_n[:, :3]
            else:
                z_val = float(heights_m[idx])
                ring3 = np.column_stack([xy, np.full(len(xy), z_val, dtype=np.float64)])
            rings_3d.append(ring3)
            rings_2d.append(xy)

        k_edge = 8 if detailed else 3

        def _subdiv_ring(pts3: np.ndarray) -> np.ndarray:
            out_pts: list[np.ndarray] = []
            m = len(pts3)
            for i_e in range(m):
                a_p, b_p = pts3[i_e], pts3[(i_e + 1) % m]
                for s_e in range(k_edge):
                    t_e = s_e / k_edge
                    out_pts.append((1.0 - t_e) * a_p + t_e * b_p)
            return np.asarray(out_pts, dtype=np.float64)

        sub_rings_3d = [_subdiv_ring(r) for r in rings_3d]
        sub_steps = 8 if detailed else 3
        dense_rings: list[np.ndarray] = [sub_rings_3d[0]]
        for r_idx in range(len(sub_rings_3d) - 1):
            r0, r1 = sub_rings_3d[r_idx], sub_rings_3d[r_idx + 1]
            for s_idx in range(1, sub_steps + 1):
                alpha = s_idx / sub_steps
                dense_rings.append((1.0 - alpha) * r0 + alpha * r1)
        verts, faces = _skin_rings_watertight(
            dense_rings,
            cap_start_2d=sub_rings_3d[0][:, :2],
            cap_end_2d=sub_rings_3d[-1][:, :2],
        )
        mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
        trimesh.repair.fix_normals(mesh)
        if mesh.volume < 0:
            mesh.invert()
        return mesh

    if profile == "freeform_revolve":
        prof_rz = fr.get("profile_rz_m")
        if not prof_rz or len(prof_rz) < 3:
            r_in = max(0.25, w_m * 0.25)
            r_out = max(r_in + 0.1, w_m * 0.5)
            prof_rz = [[r_in, -0.5 * h_m], [r_out, -0.5 * h_m], [r_out, 0.5 * h_m], [r_in, 0.5 * h_m]]
        angle_deg = float(fr.get("angle_deg") or 360.0)
        axis = str(fr.get("axis") or "z").lower()
        if axis not in ("x", "y", "z"):
            axis = "z"
        raw_segs = int(fr.get("segments") or 32)
        segs = max(64, raw_segs) if detailed else max(24, raw_segs)
        verts, faces = _revolve_trimesh(prof_rz, angle_deg, segs, axis)  # type: ignore[arg-type]
        mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
        trimesh.repair.fix_normals(mesh)
        if mesh.volume < 0:
            mesh.invert()
        return mesh

    if profile == "freeform_sweep":
        sec_xy = fr.get("section_xy_m") or [
            [-0.5 * w_m, -0.5 * h_m],
            [0.5 * w_m, -0.5 * h_m],
            [0.5 * w_m, 0.5 * h_m],
            [-0.5 * w_m, 0.5 * h_m],
        ]
        spine_pts = fr.get("spine_points_m") or [[-0.5 * l_m, 0.0, 0.0], [0.5 * l_m, 0.0, 0.0]]
        twist_deg = float(fr.get("twist_deg") or 0.0)
        segs = max(32, len(spine_pts) * 8) if detailed else max(12, len(spine_pts) * 4)
        verts, faces = _sweep_trimesh(sec_xy, [list(pt) for pt in spine_pts], segs, twist_deg)
        mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
        trimesh.repair.fix_normals(mesh)
        if mesh.volume < 0:
            mesh.invert()
        return mesh

    if profile == "freeform_boolean":
        bop = str(fr.get("boolean_op") or "difference").lower()
        spec_a = fr.get("shape_a") or {"kind": "box", "center_m": [0.0, 0.0, 0.0], "size_m": [w_m, h_m, t_m]}
        spec_b = fr.get("shape_b") or {"kind": "box", "center_m": [0.0, 0.0, 0.0], "size_m": [0.5 * w_m, 0.5 * h_m, t_m + 0.1]}

        ka = str(spec_a.get("kind") or "box").lower()
        kb = str(spec_b.get("kind") or "box").lower()
        if ka == "box" and kb in ("box", "cylinder"):
            import shapely
            from shapely.geometry import Point, box as shapely_box

            ca = [float(v) for v in (spec_a.get("center_m") or spec_a.get("center") or (0.0, 0.0, 0.0))]
            sa = [float(v) for v in (spec_a.get("size_m") or spec_a.get("size") or (w_m, h_m, t_m))]
            cb = [float(v) for v in (spec_b.get("center_m") or spec_b.get("center") or (0.0, 0.0, 0.0))]
            if kb == "box":
                sb = [float(v) for v in (spec_b.get("size_m") or spec_b.get("size") or (0.5 * w_m, 0.5 * h_m, t_m))]
            else:
                rb = float(spec_b.get("radius_m") or 1.0)
                hb = float(spec_b.get("height_m") or 1.0)
                sb = [2.0 * rb, 2.0 * rb, hb]

            cand_axes = (2,) if kb == "cylinder" else (2, 1, 0)
            for ax_idx in cand_axes:
                a_lo, a_hi = ca[ax_idx] - 0.5 * sa[ax_idx], ca[ax_idx] + 0.5 * sa[ax_idx]
                b_lo, b_hi = cb[ax_idx] - 0.5 * sb[ax_idx], cb[ax_idx] + 0.5 * sb[ax_idx]
                if bop == "difference" and b_lo <= a_lo + 1e-6 and b_hi >= a_hi - 1e-6:
                    u_idx, v_idx = ((0, 1) if ax_idx == 2 else ((0, 2) if ax_idx == 1 else (1, 2)))
                    pa_2d = shapely_box(
                        ca[u_idx] - 0.5 * sa[u_idx],
                        ca[v_idx] - 0.5 * sa[v_idx],
                        ca[u_idx] + 0.5 * sa[u_idx],
                        ca[v_idx] + 0.5 * sa[v_idx],
                    )
                    if kb == "cylinder":
                        pb_2d = Point(cb[u_idx], cb[v_idx]).buffer(float(spec_b.get("radius_m") or 1.0), quad_segs=16)
                    else:
                        pb_2d = shapely_box(
                            cb[u_idx] - 0.5 * sb[u_idx],
                            cb[v_idx] - 0.5 * sb[v_idx],
                            cb[u_idx] + 0.5 * sb[u_idx],
                            cb[v_idx] + 0.5 * sb[v_idx],
                        )
                    diff_poly = pa_2d.difference(pb_2d)
                    polys = list(getattr(diff_poly, "geoms", [diff_poly]))
                    ext_meshes: list[trimesh.Trimesh] = []
                    for poly in polys:
                        if poly.is_empty or poly.area <= 1e-8:
                            continue
                        depth = sa[ax_idx]
                        z0, z1 = -0.5 * depth, 0.5 * depth
                        v_list: list[tuple[float, float, float]] = []
                        f_list: list[tuple[int, int, int]] = []
                        # Triangulate 2D polygon with holes via Shapely CDT
                        cdt = shapely.constrained_delaunay_triangles(poly)
                        for tri_geom in getattr(cdt, "geoms", []):
                            coords = list(tri_geom.exterior.coords)[:-1]
                            if len(coords) != 3:
                                continue
                            (x0, y0), (x1, y1), (x2, y2) = coords
                            area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
                            if abs(area2) <= 1e-12:
                                continue
                            if area2 < 0.0:
                                (x1, y1), (x2, y2) = (x2, y2), (x1, y1)
                            b_idx = len(v_list)
                            v_list.extend([(x0, y0, z0), (x1, y1, z0), (x2, y2, z0)])
                            f_list.append((b_idx, b_idx + 2, b_idx + 1))
                            t_idx = len(v_list)
                            v_list.extend([(x0, y0, z1), (x1, y1, z1), (x2, y2, z1)])
                            f_list.append((t_idx, t_idx + 1, t_idx + 2))
                        # Side walls for exterior (CCW) and interiors (CW)
                        loops: list[list[tuple[float, float]]] = [
                            [(float(x), float(y)) for x, y in poly.exterior.coords[:-1]]
                        ]
                        for ir in poly.interiors:
                            loops.append([(float(x), float(y)) for x, y in ir.coords[:-1]])
                        for l_idx, lpts in enumerate(loops):
                            is_hole = l_idx > 0
                            if (not is_hole and _polygon_signed_area_2d(lpts) < 0.0) or (
                                is_hole and _polygon_signed_area_2d(lpts) > 0.0
                            ):
                                lpts = list(reversed(lpts))
                            m_l = len(lpts)
                            for i_l in range(m_l):
                                x0, y0 = lpts[i_l]
                                x1, y1 = lpts[(i_l + 1) % m_l]
                                w_base = len(v_list)
                                v_list.extend([(x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1)])
                                f_list.append((w_base, w_base + 1, w_base + 2))
                                f_list.append((w_base, w_base + 2, w_base + 3))
                        em = trimesh.Trimesh(
                            vertices=np.asarray(v_list, dtype=np.float64),
                            faces=np.asarray(f_list, dtype=np.int64),
                            process=True,
                        )
                        if ax_idx == 2:
                            em.apply_translation([0.0, 0.0, ca[2]])
                        elif ax_idx == 1:
                            em.apply_transform(trimesh.transformations.rotation_matrix(-math.pi * 0.5, [1.0, 0.0, 0.0]))
                            em.apply_translation([0.0, ca[1], 0.0])
                        else:
                            em.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                            em.apply_translation([ca[0], 0.0, 0.0])
                        ext_meshes.append(em)
                    if ext_meshes:
                        res_m = ext_meshes[0] if len(ext_meshes) == 1 else trimesh.util.concatenate(ext_meshes)
                        trimesh.repair.fix_normals(res_m)
                        if res_m.volume < 0:
                            res_m.invert()
                        return res_m

        ma = _build_primitive_trimesh(spec_a)
        mb = _build_primitive_trimesh(spec_b)
        res = _voxel_boolean_trimesh(bop, ma, mb)  # type: ignore[arg-type]
        trimesh.repair.fix_normals(res)
        if res.volume < 0:
            res.invert()
        return res

    raise ValueError(f"Unsupported freeform profile '{profile}'.")


def build_cad_universal_mesh(
    obj: dict[str, Any],
    *,
    sections: int = 16,
    detailed: bool = True,
    strict: bool = True,
) -> trimesh.Trimesh | None:
    """Build exact CAD Trimesh for ANY Universal Component profile across all 9 collections."""
    if "_native_mesh" in obj:
        mesh = obj["_native_mesh"]
        built = trimesh.Trimesh(vertices=mesh["positions"], faces=mesh["triangles"], process=True)
        if built.is_empty or len(built.faces) == 0:
            built = trimesh.Trimesh(vertices=mesh["positions"], faces=mesh["triangles"], process=False)
        return built
    univ = obj.get("universal")
    if not isinstance(univ, dict):
        return None
    geom = univ.get("geometry") or {}
    ident = univ.get("identity") or {}
    catalog_id = str(ident.get("catalog_id") or "")
    variant_id = str(ident.get("variant") or "")
    profile = resolve_effective_profile(str(geom.get("profile") or ""), catalog_id, variant_id)
    if not profile:
        if strict:
            raise UnsupportedCadProfileError(
                "Component universal geometry is missing a CAD profile.",
                details={"catalog_id": catalog_id, "variant_id": variant_id, "component": obj.get("name")},
            )
        return None

    size = obj.get("size") or (obj.get("geometry") or {}).get("size") or [1.0, 1.0, 1.0]
    w_m = max(0.01, float(geom.get("width_mm") or float(size[0]) * 1000.0) / 1000.0)
    h_m = max(0.01, float(geom.get("height_mm") or float(size[1]) * 1000.0) / 1000.0)
    l_m = max(0.01, float(geom.get("length_mm") or float(size[2]) * 1000.0) / 1000.0)
    t_m = max(0.002, float(geom.get("thickness_mm") or 12.0) / 1000.0)
    d_m = max(0.003, float(geom.get("diameter_mm") or 20.0) / 1000.0)
    od_m = max(0.006, float(geom.get("outer_diameter_mm") or d_m * 1850.0) / 1000.0)
    id_m = max(0.0, float(geom.get("inner_diameter_mm") or d_m * 1050.0) / 1000.0)
    circ_sec = max(12, min(sections, 24)) if detailed else max(8, min(sections, 12))
    parts: list[trimesh.Trimesh] = []
    wall_thickness = float(geom.get("lining_thickness_m") or t_m)
    explicit_parts = catalog_box_parts(profile, variant_id, l_m, w_m, h_m, wall_thickness)
    if explicit_parts:
        for extents, position in explicit_parts:
            part = trimesh.creation.box(extents=extents)
            part.apply_translation(position)
            parts.append(part)
        return parts[0] if len(parts) == 1 else trimesh.util.concatenate(parts)

    # 1. HARDWARE FASTENERS, PLATES & CHANNELS
    if profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor", "shear_stud", "rivet", "nail"):
        hw_m = max(d_m * 1.25, float(geom.get("head_width_mm") or d_m * 1550.0) / 1000.0)
        hh_m = max(0.002, float(geom.get("head_height_mm") or d_m * 650.0) / 1000.0)
        pitch_m = resolve_thread_pitch_mm(d_m * 1000.0, geom.get("thread_pitch_mm")) / 1000.0
        r_nom = d_m * 0.5
        r_root = max(r_nom * 0.65, r_nom - 0.55 * pitch_m)
        if detailed and profile in ("hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor"):
            t_len = min(l_m * 0.85, max(pitch_m * 3.0, l_m * 0.68))
            g_len = max(0.0, l_m - t_len)
            rz: list[tuple[float, float]] = [(0.0, -0.5 * l_m), (r_root * 0.72, -0.5 * l_m)]
            if profile == "screw":
                rz = [(0.0, -0.5 * l_m), (r_root, -0.5 * l_m + min(l_m * 0.16, d_m * 1.6))]
            n_grooves = max(4, min(14, int(t_len / max(0.001, pitch_m))))
            z_cur = rz[-1][1]
            z_thread_top = -0.5 * l_m + t_len
            step_z = max(0.0005, (z_thread_top - z_cur) / n_grooves)
            for _ in range(n_grooves):
                rz.extend([(r_nom, z_cur + 0.35 * step_z), (r_root, z_cur + 0.75 * step_z)])
                z_cur += step_z
            rz.extend([(r_nom, z_thread_top), (r_nom, 0.5 * l_m + (0.0 if g_len >= 0 else 0.0)), (0.0, 0.5 * l_m)])
            parts.append(_lathe_profile(rz, segs=circ_sec))
        else:
            parts.append(trimesh.creation.cylinder(radius=r_nom, segment=np.array([[0.0, 0.0, -0.5 * l_m], [0.0, 0.0, 0.5 * l_m]]), sections=circ_sec))

        if profile in ("hex_bolt", "anchor_bolt"):
            head = _chamfered_hex_prism(hw_m, hh_m, double_chamfer=False)
            head.apply_translation([0.0, 0.0, 0.5 * (l_m + hh_m)])
            parts.append(head)
        elif profile == "socket_screw":
            ring_outer = [(hw_m * 0.5 * math.cos(i * math.pi / 10.0), hw_m * 0.5 * math.sin(i * math.pi / 10.0)) for i in range(20)]
            ring_bore = [(hw_m * 0.28 * math.cos(i * math.pi / 3.0), hw_m * 0.28 * math.sin(i * math.pi / 3.0)) for i in range(6)]
            wall = extrude_profile_z(ring_outer, hh_m * 0.55, [ring_bore], centered=False)
            wall.apply_translation([0.0, 0.0, 0.5 * l_m + hh_m * 0.45])
            base_cap = trimesh.creation.cylinder(radius=hw_m * 0.5, height=hh_m * 0.45, sections=circ_sec)
            base_cap.apply_translation([0.0, 0.0, 0.5 * l_m + hh_m * 0.225])
            parts.extend([base_cap, wall])
        elif profile == "screw" and "csk" in catalog_id or "drywall" in catalog_id:
            cone = _lathe_profile([(0.0, 0.5 * l_m), (r_nom, 0.5 * l_m), (hw_m * 0.52, 0.5 * l_m + hh_m), (0.0, 0.5 * l_m + hh_m)], segs=circ_sec)
            parts.append(cone)
        elif profile == "tc_bolt":
            dome = _lathe_profile([(0.0, 0.5 * l_m), (hw_m * 0.52, 0.5 * l_m), (hw_m * 0.46, 0.5 * l_m + hh_m * 0.7), (hw_m * 0.25, 0.5 * l_m + hh_m), (0.0, 0.5 * l_m + hh_m)], segs=circ_sec)
            spline = trimesh.creation.cylinder(radius=r_nom * 0.75, height=hh_m * 0.7, sections=12)
            spline.apply_translation([0.0, 0.0, -0.5 * l_m - hh_m * 0.35])
            parts.extend([dome, spline])
        else:
            cap = trimesh.creation.cylinder(radius=hw_m * 0.5, height=hh_m, sections=circ_sec)
            cap.apply_translation([0.0, 0.0, 0.5 * (l_m + hh_m)])
            parts.append(cap)

        if profile in ("anchor", "anchor_bolt"):
            sleeve = trimesh.creation.annulus(r_min=r_nom * 1.02, r_max=r_nom * 1.28, height=l_m * 0.28, sections=circ_sec)
            sleeve.apply_translation([0.0, 0.0, -0.32 * l_m])
            parts.append(sleeve)

    elif profile in ("hex_nut", "lock_nut", "channel_nut"):
        hw_m = max(d_m * 1.25, float(geom.get("head_width_mm") or d_m * 1550.0) / 1000.0)
        nh_m = max(0.003, float(geom.get("nut_height_mm") or t_m * 1000.0) / 1000.0)
        parts.append(_chamfered_hex_prism(hw_m, nh_m, bore_r=d_m * 0.5, double_chamfer=True))
        if profile == "lock_nut":
            nylon = trimesh.creation.annulus(r_min=d_m * 0.48, r_max=hw_m * 0.44, height=nh_m * 0.24, sections=circ_sec)
            nylon.apply_translation([0.0, 0.0, 0.5 * nh_m * 0.85])
            parts.append(nylon)
    elif profile == "threaded_rod":
        pitch_m = resolve_thread_pitch_mm(d_m * 1000.0, geom.get("thread_pitch_mm")) / 1000.0
        r_nom = d_m * 0.5
        r_root = max(r_nom * 0.68, r_nom - 0.5 * pitch_m)
        if detailed:
            n_g = max(8, min(20, int(l_m / max(0.002, pitch_m))))
            dz = l_m / n_g
            rz = [(0.0, -0.5 * l_m)]
            for k in range(n_g):
                zc = -0.5 * l_m + k * dz
                rz.extend([(r_root, zc), (r_nom, zc + 0.5 * dz)])
            rz.extend([(r_root, 0.5 * l_m), (0.0, 0.5 * l_m)])
            parts.append(_lathe_profile(rz, segs=circ_sec))
        else:
            parts.append(trimesh.creation.cylinder(radius=r_nom, height=l_m, sections=circ_sec))
    elif profile in ("flat_washer", "sealing_washer", "gasket"):
        r_out = max(0.004, od_m * 0.5)
        r_in = max(0.002, min(r_out * 0.85, id_m * 0.5))
        parts.append(trimesh.creation.annulus(r_min=r_in, r_max=r_out, height=t_m, sections=circ_sec))
    elif profile == "lock_washer":
        r_out = max(0.005, od_m * 0.5)
        r_in = max(0.002, min(r_out * 0.8, id_m * 0.5))
        parts.append(_helical_prism(r_in, r_out, t_m, t_m * 1.45, 0.94, radial_segs=circ_sec))
    elif profile in ("steel_plate", "gusset_plate", "shim_pack"):
        rows = max(0, int(geom.get("hole_rows") or 0))
        cols = max(0, int(geom.get("hole_cols") or 0))
        hr = max(0.003, float(geom.get("hole_dia_mm") or 22.0) / 2000.0)
        holes_xy: list[list[tuple[float, float]]] = []
        if detailed and rows > 0 and cols > 0 and hr * 2.2 < min(w_m, h_m):
            px = float(geom.get("pitch_x_mm") or w_m * 600.0) / 1000.0
            py = float(geom.get("pitch_y_mm") or h_m * 600.0) / 1000.0
            for ri in range(rows):
                for ci in range(cols):
                    ox = (ci - (cols - 1) * 0.5) * px
                    oy = (ri - (rows - 1) * 0.5) * py
                    if abs(ox) + hr < 0.48 * w_m and abs(oy) + hr < 0.48 * h_m:
                        holes_xy.append([(ox + hr * math.cos(k * math.pi / 6.0), oy + hr * math.sin(k * math.pi / 6.0)) for k in range(12)])
        if detailed:
            vent_dia = float(geom.get("vent_hole_dia_mm") or 0.0)
            if vent_dia > 0.0:
                vr = max(0.010, vent_dia / 2000.0)
                if vr * 2.2 < min(w_m, h_m):
                    holes_xy.append([(vr * math.cos(k * math.pi / 6.0), vr * math.sin(k * math.pi / 6.0)) for k in range(12)])
        if profile == "gusset_plate":
            outer = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.5 * w_m, 0.0), (-0.15 * w_m, 0.5 * h_m), (-0.5 * w_m, 0.5 * h_m)]
        else:
            snipe = float(geom.get("snipe_mm") or 0.0) / 1000.0
            ch_r = snipe if snipe > 0.002 else min(0.015, 0.06 * min(w_m, h_m))
            outer = _chamfered_fillet_rect_pts(w_m, h_m, ch_r, arc_segs=2)
        parts.append(extrude_profile_z(outer, t_m, holes_xy, centered=True))
    elif profile in ("unistrut_channel", "z_purlin"):
        wt = min(0.008, max(0.0018, float(geom.get("web_thickness_mm") or geom.get("thickness_mm") or t_m * 1000.0) / 1000.0))
        hh = 0.5 * h_m
        if profile == "z_purlin":
            bf = max(0.025, float(geom.get("flange_width_mm") or w_m * 1000.0) / 1000.0)
            lip = max(wt * 2.5, min(0.45 * h_m, float(geom.get("lip_mm") or 20.0) / 1000.0))
            pts2 = [
                (-bf, -hh + lip), (-bf, -hh), (wt * 0.5, -hh), (wt * 0.5, hh - wt),
                (bf - wt, hh - wt), (bf - wt, hh - lip), (bf, hh - lip), (bf, hh),
                (-wt * 0.5, hh), (-wt * 0.5, -hh + wt), (-bf + wt, -hh + wt), (-bf + wt, -hh + lip),
            ]
        else:
            hw = 0.5 * w_m
            lip = min(0.014, w_m * 0.28)
            pts2 = [
                (-hw, -hh), (hw, -hh), (hw, hh), (hw - lip, hh), (hw - lip, hh - wt),
                (hw - wt, hh - wt), (hw - wt, -hh + wt), (-hw + wt, -hh + wt),
                (-hw + wt, hh - wt), (-hw + lip, hh - wt), (-hw + lip, hh), (-hw, hh),
            ]
        parts.append(extrude_profile_z(pts2, l_m, centered=True))
    elif profile == "clamp":
        u_loop = [(0.5 * w_m * math.cos(a), 0.5 * w_m * math.sin(a), 0.0) for a in np.linspace(0.0, math.pi, 11)]
        u_pts = [[0.5 * w_m, -0.4 * h_m, 0.0], *u_loop, [-0.5 * w_m, -0.4 * h_m, 0.0]]
        parts.append(_swept_tube_path(u_pts, radius=max(0.005, d_m * 0.4), segs=10))
        saddle = trimesh.creation.box(extents=[w_m * 1.2, 0.03, 0.014])
        saddle.apply_translation([0.0, -0.25 * h_m, 0.0])
        parts.append(saddle)

    # 2. REBAR, SPIRAL, PT ANCHORAGES & DETAILING
    elif profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "dowel", "pt_tendon", "pt_duct"):
        rad_m = max(0.003, float(geom.get("outer_diameter_mm") or d_m * 1000.0) / 2000.0)
        cl = geom.get("centerline_m")
        if isinstance(cl, list) and len(cl) >= 2:
            if not catalog_id or catalog_id.startswith("det."):
                rel_pts = [[float(p[0]), float(p[1]), float(p[2])] for p in cl]
            else:
                pos_ref = obj.get("center") or [0.0, 0.0, 0.0]
                rel_pts = [[float(p[0]) - float(pos_ref[0]), float(p[1]) - float(pos_ref[1]), float(p[2]) - float(pos_ref[2])] for p in cl]
            bend_r_m = (
                float(geom["bend_radius_mm"]) / 1000.0
                if geom.get("bend_radius_mm") is not None
                else ((float(geom["mandrel_factor"]) * 0.5 + 0.5) * d_m if geom.get("mandrel_factor") is not None else None)
            )
            parts.append(_swept_tube_path(rel_pts, rad_m, segs=max(8, circ_sec // 2), bend_radius_m=bend_r_m))
        elif profile == "stirrup":
            vid_up = str(geom.get("variant_id") or (obj.get("universal") or {}).get("identity", {}).get("variant") or "").upper()
            if "DIA" in vid_up:
                rh = max(0.08, min(w_m, h_m) * 0.44)
                st_pts = [[0.0, -rh, 0.0], [rh, 0.0, 0.0], [0.0, rh, 0.0], [-rh, 0.0, 0.0], [0.0, -rh, 0.0]]
            else:
                st_pts = [[-0.45 * w_m, -0.45 * h_m, 0.0], [0.45 * w_m, -0.45 * h_m, 0.0], [0.45 * w_m, 0.45 * h_m, 0.0], [-0.45 * w_m, 0.45 * h_m, 0.0], [-0.45 * w_m, -0.45 * h_m, 0.0]]
            parts.append(_swept_tube_path(st_pts, rad_m, segs=8, bend_radius_m=d_m * 1.5))
        elif profile == "cranked_bar":
            rise = max(0.18, min(l_m * 0.35, h_m))
            cr_pts = [[-0.5 * l_m, 0.0, -0.5 * rise], [-0.5 * rise, 0.0, -0.5 * rise], [0.5 * rise, 0.0, 0.5 * rise], [0.5 * l_m, 0.0, 0.5 * rise]]
            parts.append(_swept_tube_path(cr_pts, rad_m, segs=8, bend_radius_m=d_m * 2.5))
        elif profile == "u_bar":
            span_w = max(0.18, w_m)
            leg_u = max(0.22, l_m * 0.45)
            u_pts = [[-0.5 * span_w, 0.0, leg_u], [-0.5 * span_w, 0.0, -0.2 * leg_u], [0.5 * span_w, 0.0, -0.2 * leg_u], [0.5 * span_w, 0.0, leg_u]]
            parts.append(_swept_tube_path(u_pts, rad_m, segs=8, bend_radius_m=d_m * 2.5))
        elif profile == "l_bar":
            leg_b = max(0.25, w_m)
            l_pts = [[-0.5 * l_m, 0.0, -0.4 * leg_b], [0.5 * l_m, 0.0, -0.4 * leg_b], [0.5 * l_m, 0.0, 0.6 * leg_b]]
            parts.append(_swept_tube_path(l_pts, rad_m, segs=8, bend_radius_m=d_m * 2.5))
        else:
            parts.append(trimesh.creation.cylinder(radius=rad_m, height=l_m, sections=circ_sec))
    elif profile == "spiral":
        coil_r = max(0.08, od_m * 0.5)
        pitch_m = max(0.04, float(geom.get("pitch_x_mm") or 120.0) / 1000.0)
        turns = max(2.0, min(18.0, l_m / pitch_m))
        parts.append(_helical_prism(coil_r - d_m * 0.5, coil_r + d_m * 0.5, d_m, pitch_m, turns, radial_segs=18))
    elif profile == "pt_anchorage":
        plate = extrude_profile_z(_chamfered_fillet_rect_pts(w_m, h_m, 0.02, 2), 0.038, centered=True)
        trumpet = _lathe_profile([(0.02, -0.5 * t_m), (min(w_m, h_m) * 0.16, -0.5 * t_m), (min(w_m, h_m) * 0.34, 0.0), (0.02, 0.0)], segs=16)
        parts.extend([plate, trumpet])
    elif profile == "waterstop":
        hw = 0.5 * w_m
        bulb = min(0.018, t_m * 2.2)
        ws_pts = [(-hw, -0.5 * t_m), (-bulb, -0.5 * t_m), (0.0, -bulb), (bulb, -0.5 * t_m), (hw, -0.5 * t_m), (hw, 0.5 * t_m), (bulb, 0.5 * t_m), (0.0, bulb), (-bulb, 0.5 * t_m), (-hw, 0.5 * t_m)]
        parts.append(extrude_profile_z(ws_pts, l_m, centered=True))

    # 3. GEOTECHNICAL & FOUNDATIONS
    elif profile in ("pile", "helical_pile", "micropile", "caisson"):
        rad_m = max(0.05, od_m * 0.5 if "caisson" in profile else d_m * 0.5)
        if profile == "caisson" and id_m > 0.1:
            parts.append(trimesh.creation.annulus(r_min=min(rad_m * 0.85, id_m * 0.5), r_max=rad_m, height=l_m, sections=circ_sec))
        else:
            parts.append(trimesh.creation.cylinder(radius=rad_m, height=l_m, sections=circ_sec))
        if profile == "helical_pile":
            parts.append(_helical_prism(rad_m * 0.95, rad_m * 2.4, 0.018, rad_m * 0.75, 1.05, radial_segs=20))
    elif profile == "sheet_pile_wall":
        u_w = 0.6
        n_cells = max(1, min(12, int(round(w_m / u_w))))
        zw_pts: list[tuple[float, float]] = []
        x0 = -0.5 * n_cells * u_w
        hd = min(0.24, h_m * 0.5)
        wt = max(0.01, t_m * 0.04)
        for ci in range(n_cells):
            cx = x0 + ci * u_w
            zw_pts.extend([(cx, -hd), (cx + 0.25 * u_w, -hd), (cx + 0.45 * u_w, hd), (cx + 0.85 * u_w, hd), (cx + u_w, -hd)])
        back = [(px, py - wt) for px, py in reversed(zw_pts)]
        parts.append(extrude_profile_z(zw_pts + back, l_m, centered=True))
    elif profile in ("sloped_footing", "ring_foundation"):
        if profile == "ring_foundation":
            if id_m > 0.05:
                parts.append(trimesh.creation.annulus(r_min=min(od_m * 0.48, id_m * 0.5), r_max=od_m * 0.5, height=t_m, sections=circ_sec))
            else:
                parts.append(trimesh.creation.cylinder(radius=od_m * 0.5, height=t_m, sections=circ_sec))
        else:
            tw = float(geom.get("top_width_mm") or w_m * 450.0) / 1000.0
            th = float(geom.get("top_height_mm") or h_m * 450.0) / 1000.0
            v = np.array([
                [-0.5 * w_m, -0.5 * h_m, -0.5 * t_m], [0.5 * w_m, -0.5 * h_m, -0.5 * t_m], [0.5 * w_m, 0.5 * h_m, -0.5 * t_m], [-0.5 * w_m, 0.5 * h_m, -0.5 * t_m],
                [-0.5 * tw, -0.5 * th, 0.5 * t_m], [0.5 * tw, -0.5 * th, 0.5 * t_m], [0.5 * tw, 0.5 * th, 0.5 * t_m], [-0.5 * tw, 0.5 * th, 0.5 * t_m],
            ])
            f = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])
            parts.append(trimesh.Trimesh(vertices=v, faces=f, process=True))

    # 4. STRUCTURAL STEEL, RCC, TIMBER & LONG-SPAN
    elif profile in ("i_section", "h_section", "plate_girder", "castellated_beam"):
        bf = max(0.05, float(geom.get("flange_width_mm") or w_m * 1000.0) / 1000.0)
        d_s = max(0.08, float(geom.get("height_mm") or h_m * 1000.0) / 1000.0)
        tw = max(0.004, float(geom.get("web_thickness_mm") or 9.0) / 1000.0)
        tf = max(0.006, float(geom.get("flange_thickness_mm") or 14.0) / 1000.0)
        r1 = float(geom.get("root_radius_mm") or 12.0) / 1000.0
        r2 = float(geom.get("toe_radius_mm") or 0.0) / 1000.0
        taper_deg = float(geom.get("flange_taper_deg") or 0.0)
        if profile == "castellated_beam":
            # Build top fl + bot fl + perforated web extruded along flange-normal (X axis)
            top_f = trimesh.creation.box(extents=[bf, tf, l_m]); top_f.apply_translation([0.0, 0.5 * (d_s - tf), 0.0])
            bot_f = trimesh.creation.box(extents=[bf, tf, l_m]); bot_f.apply_translation([0.0, -0.5 * (d_s - tf), 0.0])
            parts.extend([top_f, bot_f])
            hw_w = max(0.04, d_s - 2.0 * tf)
            web_outer = [(-0.5 * l_m, -0.5 * hw_w), (0.5 * l_m, -0.5 * hw_w), (0.5 * l_m, 0.5 * hw_w), (-0.5 * l_m, 0.5 * hw_w)]
            hr_h = min(0.4 * hw_w, (geom.get("web_hole_dia_mm") or d_s * 540.0) / 2000.0)
            pitch_h = max(hr_h * 2.5, (geom.get("opening_pitch_mm") or hr_h * 3000.0) / 1000.0)
            n_h = max(2, min(14, int(l_m / pitch_h)))
            holes_w = []
            for hi in range(n_h):
                hx = -0.5 * l_m + ((hi + 0.5) / n_h) * l_m
                holes_w.append([(hx + hr_h * math.cos(k * math.pi / 3.0), hr_h * math.sin(k * math.pi / 3.0)) for k in range(6)])
            web_m = extrude_profile_z(web_outer, tw, holes_w, centered=True)
            web_m.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            parts.append(web_m)
        else:
            parts.append(extrude_profile_z(_rolled_i_shape_pts(bf, d_s, tw, tf, r1, r2=r2, taper_deg=taper_deg), l_m, centered=True))
            if profile == "plate_girder":
                n_stiff = max(3, min(12, int(l_m / 1.5) + 1))
                for si in range(n_stiff):
                    sz = -0.5 * l_m + (si / max(1, n_stiff - 1)) * (l_m - 0.04)
                    st = trimesh.creation.box(extents=[bf * 0.96, d_s - 2.0 * tf, 0.014])
                    st.apply_translation([0.0, 0.0, sz])
                    parts.append(st)
    elif profile == "tapered_peb":
        d0 = max(0.1, float(geom.get("start_depth_mm") or 300.0) / 1000.0)
        d1 = max(0.1, float(geom.get("end_depth_mm") or 650.0) / 1000.0)
        bf = max(0.05, float(geom.get("flange_width_mm") or w_m * 1000.0) / 1000.0)
        tw = max(0.005, float(geom.get("web_thickness_mm") or 8.0) / 1000.0)
        tf = max(0.006, float(geom.get("flange_thickness_mm") or 12.0) / 1000.0)
        slope_ang = math.atan2(0.5 * (d1 - d0), l_m)
        fl_len = math.sqrt(l_m**2 + (0.5 * (d1 - d0)) ** 2)
        for sign in (-1.0, 1.0):
            fl = trimesh.creation.box(extents=[bf, tf, fl_len])
            fl.apply_transform(trimesh.transformations.rotation_matrix(-sign * slope_ang, [1.0, 0.0, 0.0]))
            fl.apply_translation([0.0, sign * 0.25 * (d0 + d1), 0.0])
            parts.append(fl)
        web_pts = [(-0.5 * l_m, -0.5 * d0), (0.5 * l_m, -0.5 * d1), (0.5 * l_m, 0.5 * d1), (-0.5 * l_m, 0.5 * d0)]
        web_m = extrude_profile_z(web_pts, tw, centered=True)
        web_m.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
        parts.append(web_m)
    elif profile in ("c_channel", "l_angle", "t_section", "shs_tube", "rhs_tube"):
        bf = max(0.04, float(geom.get("flange_width_mm") or geom.get("leg_width_mm") or w_m * 1000.0) / 1000.0)
        tw = max(0.004, float(geom.get("web_thickness_mm") or geom.get("wall_thickness_mm") or 8.0) / 1000.0)
        tf = max(0.005, float(geom.get("flange_thickness_mm") or tw * 1000.0) / 1000.0)
        if profile == "c_channel":
            r1_c = float(geom.get("root_radius_mm") or 8.0) / 1000.0
            r2_c = float(geom.get("toe_radius_mm") or 0.0) / 1000.0
            taper_c = float(geom.get("flange_taper_deg") or 0.0)
            pts2 = _rolled_c_channel_pts(bf, h_m, tw, tf, r1_c if detailed else 0.0, r2=r2_c if detailed else 0.0, taper_deg=taper_c if detailed else 0.0)
            parts.append(extrude_profile_z(pts2, l_m, centered=True))
        elif profile == "l_angle":
            pts2 = [(-0.5 * bf, -0.5 * h_m), (0.5 * bf, -0.5 * h_m), (0.5 * bf, -0.5 * h_m + tw), (-0.5 * bf + tw, -0.5 * h_m + tw), (-0.5 * bf + tw, 0.5 * h_m), (-0.5 * bf, 0.5 * h_m)]
            parts.append(extrude_profile_z(pts2, l_m, centered=True))
        elif profile == "t_section":
            pts2 = [(-0.5 * bf, 0.5 * h_m - tf), (-0.5 * tw, 0.5 * h_m - tf), (-0.5 * tw, -0.5 * h_m), (0.5 * tw, -0.5 * h_m), (0.5 * tw, 0.5 * h_m - tf), (0.5 * bf, 0.5 * h_m - tf), (0.5 * bf, 0.5 * h_m), (-0.5 * bf, 0.5 * h_m)]
            parts.append(extrude_profile_z(pts2, l_m, centered=True))
        else:
            ro_c = min(2.0 * tw, 0.25 * min(w_m, h_m))
            outer = _chamfered_fillet_rect_pts(w_m, h_m, ro_c, 3)
            inner = _chamfered_fillet_rect_pts(max(0.01, w_m - 2.0 * tw), max(0.01, h_m - 2.0 * tw), max(0.0, ro_c - tw), 3)
            parts.append(extrude_profile_z(outer, l_m, [inner], centered=True))
    elif profile == "hollow_core_slab":
        outer = [(-0.5 * w_m, -0.5 * t_m), (0.5 * w_m, -0.5 * t_m), (0.5 * w_m, 0.5 * t_m), (-0.5 * w_m, 0.5 * t_m)]
        n_v = max(2, min(8, int(w_m / max(0.18, t_m * 0.85))))
        vr = min(0.34 * t_m, w_m / (n_v * 3.0))
        holes_s = [[(-0.5 * w_m + ((i + 0.5) / n_v) * w_m + vr * math.cos(k * math.pi / 6.0), vr * math.sin(k * math.pi / 6.0)) for k in range(12)] for i in range(n_v)]
        m = extrude_profile_z(outer, h_m, holes_s, centered=True)
        m.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [1.0, 0.0, 0.0]))
        parts.append(m)
    elif profile == "waffle_slab":
        top = trimesh.creation.box(extents=[w_m, h_m, min(0.1, t_m * 0.45)])
        top.apply_translation([0.0, 0.0, 0.5 * t_m - 0.04])
        parts.append(top)
        for rx in np.linspace(-0.4 * w_m, 0.4 * w_m, 3):
            rib = trimesh.creation.box(extents=[0.14, h_m, t_m * 0.7])
            rib.apply_translation([float(rx), 0.0, -0.1 * t_m])
            parts.append(rib)
        for ry in np.linspace(-0.4 * h_m, 0.4 * h_m, 3):
            rib = trimesh.creation.box(extents=[w_m, 0.14, t_m * 0.7])
            rib.apply_translation([0.0, float(ry), -0.1 * t_m])
            parts.append(rib)

    # 5. MEPF ELBOWS, FLANGES & CABLE TRAYS
    elif profile in ("mep_pipe", "mep_duct_round", "mep_duct_rect", "mep_cable_tray"):
        cl = geom.get("centerline_m")
        if profile in ("mep_pipe", "mep_duct_round"):
            rad_s = max(0.02, float(geom.get("nominal_dia_mm") or od_m * 1000.0) / 2000.0)
            if isinstance(cl, list) and len(cl) >= 2:
                pos_ref = obj.get("center") or [0.0, 0.0, 0.0]
                rel = [[float(p[0]) - float(pos_ref[0]), float(p[1]) - float(pos_ref[1]), float(p[2]) - float(pos_ref[2])] for p in cl]
                parts.append(_swept_tube_path(rel, rad_s, segs=12))
            else:
                parts.append(trimesh.creation.cylinder(radius=rad_s, segment=np.array([[-0.5 * l_m, 0.0, 0.0], [0.5 * l_m, 0.0, 0.0]]), sections=circ_sec))
                for sx in (-0.48 * l_m, 0.48 * l_m):
                    flg = trimesh.creation.annulus(r_min=rad_s * 0.9, r_max=rad_s * 1.55, height=max(0.016, rad_s * 0.25), sections=circ_sec)
                    flg.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                    flg.apply_translation([sx, 0.0, 0.0])
                    parts.append(flg)
        elif profile == "mep_cable_tray":
            tw = max(0.08, w_m)
            th = max(0.04, float(geom.get("height_mm") or 75.0) / 1000.0)
            for sy in (-0.5 * tw, 0.5 * tw):
                rail = trimesh.creation.box(extents=[l_m, 0.012, th])
                rail.apply_translation([0.0, sy, 0.0])
                parts.append(rail)
            n_r = max(3, min(14, int(l_m / 0.3)))
            for ri in range(n_r):
                rx = -0.5 * l_m + ((ri + 0.5) / n_r) * l_m
                rung = trimesh.creation.box(extents=[0.025, tw, 0.015])
                rung.apply_translation([rx, 0.0, -0.45 * th])
                parts.append(rung)
        else:
            dw = max(0.08, float(geom.get("duct_width_mm") or w_m * 1000.0) / 1000.0)
            dh = max(0.08, float(geom.get("duct_height_mm") or h_m * 1000.0) / 1000.0)
            parts.append(trimesh.creation.box(extents=[l_m, dw, dh]))
            for sx in (-0.49 * l_m, 0.49 * l_m):
                collar = trimesh.creation.box(extents=[0.028, dw + 0.05, dh + 0.05])
                collar.apply_translation([sx, 0.0, 0.0])
                parts.append(collar)

    # 6. TRANSPORTATION (RAILS, BARRIERS, TBM TUNNELS, DECKS)
    elif profile == "transport_rail_segment":
        gauge = max(0.9, float(geom.get("track_gauge_m") or 1.435))
        ballast = extrude_profile_z([(-0.5 * w_m, 0.0), (0.5 * w_m, 0.0), (0.5 * w_m - 0.35, 0.3), (-0.5 * w_m + 0.35, 0.3)], l_m, centered=True)
        ballast.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
        ballast.apply_translation([0.0, 0.0, -0.25])
        parts.append(ballast)
        rail_pts = [(-0.075, 0.0), (0.075, 0.0), (0.075, 0.015), (0.012, 0.032), (0.008, 0.125), (0.036, 0.138), (0.036, 0.172), (-0.036, 0.172), (-0.036, 0.138), (-0.008, 0.125), (-0.012, 0.032), (-0.075, 0.015)]
        for sign in (-0.5, 0.5):
            r_ext = extrude_profile_z(rail_pts, l_m, centered=True)
            r_ext.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            r_ext.apply_translation([0.0, sign * gauge, 0.14])
            parts.append(r_ext)
        n_sl = max(3, min(14, int(l_m / 0.8)))
        for si in range(n_sl):
            slp = trimesh.creation.box(extents=[0.24, gauge + 0.85, 0.18])
            slp.apply_translation([-0.5 * l_m + ((si + 0.5) / n_sl) * l_m, 0.0, 0.05])
            parts.append(slp)
    elif profile == "transport_barrier":
        nj_pts = [(-0.3 * w_m, -0.5 * h_m), (0.3 * w_m, -0.5 * h_m), (0.28 * w_m, -0.35 * h_m), (0.14 * w_m, -0.15 * h_m), (0.1 * w_m, 0.5 * h_m), (-0.1 * w_m, 0.5 * h_m), (-0.14 * w_m, -0.15 * h_m), (-0.28 * w_m, -0.35 * h_m)]
        b_ext = extrude_profile_z(nj_pts, l_m, centered=True)
        b_ext.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
        parts.append(b_ext)
    elif profile == "expansion_joint":
        left_beam = trimesh.creation.box(extents=[max(0.08, l_m * 0.34), w_m, h_m])
        left_beam.apply_translation([-0.32 * l_m, 0.0, 0.0])
        right_beam = trimesh.creation.box(extents=[max(0.08, l_m * 0.34), w_m, h_m])
        right_beam.apply_translation([0.32 * l_m, 0.0, 0.0])
        seal = trimesh.creation.box(extents=[max(0.06, l_m * 0.34), w_m, h_m * 0.62])
        parts.extend([left_beam, right_beam, seal])
    elif profile == "bridge_bearing":
        sole = trimesh.creation.box(extents=[l_m, w_m, max(0.02, h_m * 0.24)])
        sole.apply_translation([0.0, 0.0, 0.38 * h_m])
        pot = trimesh.creation.cylinder(radius=max(0.06, min(l_m, w_m) * 0.42), height=max(0.04, h_m * 0.52), sections=circ_sec)
        base_pl = trimesh.creation.box(extents=[l_m, w_m, max(0.02, h_m * 0.24)])
        base_pl.apply_translation([0.0, 0.0, -0.38 * h_m])
        parts.extend([sole, pot, base_pl])
    elif profile == "transport_tunnel_ring":
        od_t = max(1.5, float(geom.get("tunnel_outer_diameter_m") or od_m))
        lt_t = max(0.15, float(geom.get("lining_thickness_m") or 0.32))
        ring = trimesh.creation.annulus(r_min=max(0.5, 0.5 * od_t - lt_t), r_max=0.5 * od_t, height=l_m, sections=28)
        ring.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
        parts.append(ring)

    # 7. SPECIAL INFRA & TEMP WORKS
    elif profile == "hyd_dam_monolith":
        b_top = min(w_m, max(2.0, float(geom.get("crest_width_m") or 5.0)))
        dam_pts = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.32 * w_m, -0.25 * h_m), (-0.5 * w_m + b_top, 0.5 * h_m), (-0.5 * w_m, 0.5 * h_m)]
        d_ext = extrude_profile_z(dam_pts, l_m, centered=True)
        d_ext.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
        parts.append(d_ext)
    elif profile in ("ind_silo_cooling_tower", "wat_tank_shell", "eng_wind_tower"):
        r_bot = max(0.5, float(geom.get("base_diameter_m") or geom.get("tank_diameter_m") or w_m) * 0.5)
        r_top = max(0.4, float(geom.get("top_diameter_m") or r_bot * 2.0) * 0.5)
        twr_h = max(1.0, float(geom.get("tower_height_m") or h_m))
        if profile == "eng_wind_tower" and "FOUND-OCT" in variant_id:
            octagon = [(r_bot * math.cos(i * math.pi / 4), r_bot * math.sin(i * math.pi / 4)) for i in range(8)]
            parts.append(extrude_profile_z(octagon, twr_h, centered=True))
        elif profile == "ind_silo_cooling_tower" and r_bot > r_top * 1.12:
            # True hyperbolic cooling tower outer profile via Lathe
            z_t = twr_h * 0.72
            b_p = z_t / math.sqrt(max(0.08, (r_bot / max(0.5, r_top)) ** 2 - 1.0))
            rz_pts = [(0.0, -0.5 * twr_h)]
            for k in range(13):
                zk = (k / 12.0) * twr_h
                rk = r_top * math.sqrt(1.0 + ((zk - z_t) / b_p) ** 2)
                rz_pts.append((rk, zk - 0.5 * twr_h))
            rz_pts.append((0.0, 0.5 * twr_h))
            parts.append(_lathe_profile(rz_pts, segs=circ_sec))
        else:
            rz_pts = [(0.0, -0.5 * twr_h), (r_bot, -0.5 * twr_h), (r_top, 0.5 * twr_h), (0.0, 0.5 * twr_h)]
            parts.append(_lathe_profile(rz_pts, segs=circ_sec))
            if profile == "eng_wind_tower":
                nacelle = trimesh.creation.box(extents=[r_top * 3.1, r_top * 1.3, r_top * 1.3])
                nacelle.apply_translation([0.0, 0.0, 0.5 * twr_h + r_top * 0.65])
                parts.append(nacelle)
                spinner = trimesh.creation.cone(radius=r_top * 0.65, height=r_top * 1.25, sections=16)
                spinner.apply_translation([0.0, 0.0, -r_top * 0.625])
                spinner.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                spinner.apply_translation([r_top * 1.9, 0.0, 0.5 * twr_h + r_top * 0.65])
                parts.append(spinner)
                bl_len = max(10.0, twr_h * 0.42)
                for b in range(3):
                    ang = (b * 2.0 * math.pi) / 3.0
                    blade = _wind_blade(bl_len, r_top * 0.9, r_top * 0.25)
                    blade.apply_transform(trimesh.transformations.rotation_matrix(ang, [1.0, 0.0, 0.0]))
                    blade.apply_translation([r_top * 1.65, 0.0, 0.5 * twr_h + r_top * 0.65])
                    parts.append(blade)
    elif profile == "mar_breakwater_armor":
        leg_r = max(0.2, w_m * 0.16)
        leg_l = max(0.6, h_m * 0.56)
        for dx, dy, dz in [(0, 0, 1), (0.94, 0, -0.33), (-0.47, 0.81, -0.33), (-0.47, -0.81, -0.33)]:
            vec = np.array([dx, dy, dz], dtype=float)
            vec /= float(np.linalg.norm(vec))
            pod = trimesh.creation.cylinder(radius=leg_r, segment=np.array([[0.0, 0.0, 0.0], vec * leg_l]), sections=12)
            tip = trimesh.creation.icosphere(subdivisions=1, radius=leg_r * 0.92)
            tip.apply_translation(vec * leg_l)
            parts.extend([pod, tip])
    elif profile in ("eng_lattice_pylon", "tower_crane", "scaffolding_bay"):
        r_b = max(0.5, w_m * 0.5)
        r_t = max(0.25, float(geom.get("top_diameter_m") or 1.4) * 0.5)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                p0 = np.array([sx * r_b, sy * r_b, -0.5 * h_m])
                p1 = np.array([sx * r_t, sy * r_t, 0.5 * h_m])
                parts.append(trimesh.creation.cylinder(radius=max(0.04, r_b * 0.06), segment=np.vstack([p0, p1]), sections=6))
        n_bays = max(3, min(10, int(h_m / max(1.2, r_b * 1.4))))
        for bi in range(n_bays):
            f0, f1 = bi / n_bays, (bi + 1) / n_bays
            z0 = (-0.5 + f0) * h_m
            z1 = (-0.5 + f1) * h_m
            r0 = r_b + (r_t - r_b) * f0
            r1 = r_b + (r_t - r_b) * f1
            for sgn in (-1.0, 1.0):
                parts.append(trimesh.creation.cylinder(radius=max(0.025, r_b * 0.035), segment=np.array([[-r0, sgn * r0, z0], [r1, sgn * r1, z1]]), sections=6))
                parts.append(trimesh.creation.cylinder(radius=max(0.025, r_b * 0.035), segment=np.array([[sgn * r0, -r0, z0], [sgn * r1, r1, z1]]), sections=6))
        if profile == "tower_crane":
            jib = trimesh.creation.box(extents=[max(8.0, l_m), 1.1, 1.4])
            jib.apply_translation([0.22 * l_m, 0.0, 0.5 * h_m + 0.7])
            cw = trimesh.creation.box(extents=[max(4.0, l_m * 0.28), 1.6, 1.8])
            cw.apply_translation([-0.38 * l_m, 0.0, 0.5 * h_m + 0.9])
            apex = trimesh.creation.cone(radius=max(0.6, r_t * 1.1), height=max(2.5, h_m * 0.14), sections=4)
            apex.apply_translation([0.0, 0.0, 0.5 * h_m + max(2.5, h_m * 0.14) * 0.5 + 1.2])
            parts.extend([jib, cw, apex])
        elif profile == "scaffolding_bay":
            deck_p = trimesh.creation.box(extents=[w_m * 0.95, w_m * 0.95, 0.045])
            deck_p.apply_translation([0.0, 0.0, 0.5 * h_m - 0.95])
            parts.append(deck_p)

    # 8. COMPLETE 100% CATALOG COVERAGE FOR ALL REMAINING PROFILES (Zero Generic Fallback)
    elif profile in ("bar_chair", "cover_block", "coupler", "precast_embed", "sleeve_blockout", "wwf_mesh"):
        if profile == "bar_chair":
            for a in (0.0, 2.094, 4.188):
                leg = trimesh.creation.cylinder(radius=max(0.004, d_m * 0.3), segment=np.array([[0.0, 0.0, 0.5 * h_m], [0.5 * w_m * math.cos(a), 0.5 * w_m * math.sin(a), -0.5 * h_m]]), sections=8)
                parts.append(leg)
            saddle = trimesh.creation.annulus(r_min=d_m * 0.45, r_max=max(0.015, d_m * 0.85), height=0.012, sections=10)
            saddle.apply_translation([0.0, 0.0, 0.5 * h_m])
            parts.append(saddle)
        elif profile == "cover_block":
            top_w, bot_w = w_m * 0.72, w_m
            pts = [(-0.5 * bot_w, -0.5 * h_m), (0.5 * bot_w, -0.5 * h_m), (0.5 * top_w, 0.5 * h_m), (-0.5 * top_w, 0.5 * h_m)]
            blk = extrude_profile_z(pts, t_m, centered=True)
            parts.append(blk)
        elif profile == "coupler":
            rad_o = max(0.012, od_m * 0.5)
            rad_i = max(0.005, min(rad_o * 0.72, id_m * 0.5))
            parts.append(trimesh.creation.annulus(r_min=rad_i, r_max=rad_o, height=l_m, sections=6 if "hex" in variant_id else circ_sec))
        elif profile == "precast_embed":
            plate = extrude_profile_z(_chamfered_fillet_rect_pts(w_m, h_m, 0.01, 2), t_m, centered=True)
            parts.append(plate)
            for sx in (-0.3 * w_m, 0.3 * w_m):
                stud = trimesh.creation.cylinder(radius=max(0.006, d_m * 0.5), segment=np.array([[sx, 0.0, 0.0], [sx, 0.0, -max(0.06, l_m)]]), sections=10)
                head = trimesh.creation.cylinder(radius=max(0.011, d_m * 0.9), height=0.014, sections=10)
                head.apply_translation([sx, 0.0, -max(0.06, l_m)])
                parts.extend([stud, head])
        elif profile == "sleeve_blockout":
            parts.append(trimesh.creation.annulus(r_min=max(0.02, od_m * 0.42), r_max=max(0.025, od_m * 0.5), height=l_m, sections=circ_sec))
        else:  # wwf_mesh
            px = max(0.08, float(geom.get("pitch_x_mm") or 150.0) / 1000.0)
            py = max(0.08, float(geom.get("pitch_y_mm") or 150.0) / 1000.0)
            wr = max(0.003, d_m * 0.5)
            nx = max(2, min(14, int(w_m / px) + 1))
            ny = max(2, min(14, int(h_m / py) + 1))
            for ix in range(nx):
                x0 = -0.5 * w_m + (ix / max(1, nx - 1)) * w_m
                parts.append(trimesh.creation.cylinder(radius=wr, segment=np.array([[x0, -0.5 * h_m, wr], [x0, 0.5 * h_m, wr]]), sections=6))
            for iy in range(ny):
                y0 = -0.5 * h_m + (iy / max(1, ny - 1)) * h_m
                parts.append(trimesh.creation.cylinder(radius=wr, segment=np.array([[-0.5 * w_m, y0, -wr], [0.5 * w_m, y0, -wr]]), sections=6))

    elif profile in ("concrete_member", "structural_footing", "retaining_wall", "excavation_cut", "soil_stratum", "terrain_surface"):
        if profile == "retaining_wall":
            toe_l = w_m * 0.25
            stem_t = max(0.22, t_m)
            rw_pts = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m + 0.14 * h_m), (-0.5 * w_m + toe_l + stem_t, -0.5 * h_m + 0.14 * h_m), (-0.5 * w_m + toe_l + stem_t * 0.85, 0.5 * h_m), (-0.5 * w_m + toe_l, 0.5 * h_m), (-0.5 * w_m + toe_l, -0.5 * h_m + 0.14 * h_m), (-0.5 * w_m, -0.5 * h_m + 0.14 * h_m)]
            rw = extrude_profile_z(rw_pts, l_m, centered=True)
            rw.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            parts.append(rw)
        elif profile == "excavation_cut":
            bw = 0.65
            v = np.array([
                [-0.5 * w_m, -0.5 * h_m, 0.5 * t_m], [0.5 * w_m, -0.5 * h_m, 0.5 * t_m], [0.5 * w_m, 0.5 * h_m, 0.5 * t_m], [-0.5 * w_m, 0.5 * h_m, 0.5 * t_m],
                [-0.5 * bw * w_m, -0.5 * bw * h_m, -0.5 * t_m], [0.5 * bw * w_m, -0.5 * bw * h_m, -0.5 * t_m], [0.5 * bw * w_m, 0.5 * bw * h_m, -0.5 * t_m], [-0.5 * bw * w_m, 0.5 * bw * h_m, -0.5 * t_m],
            ])
            f = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6], [0, 5, 1], [0, 4, 5], [1, 6, 2], [1, 5, 6], [2, 7, 3], [2, 6, 7], [3, 4, 0], [3, 7, 4]])
            parts.append(trimesh.Trimesh(vertices=v, faces=f, process=True))
        elif profile in ("soil_stratum", "terrain_surface"):
            nx, ny = 8, 8
            xs = np.linspace(-0.5 * w_m, 0.5 * w_m, nx)
            ys = np.linspace(-0.5 * h_m, 0.5 * h_m, ny)
            verts = []
            for j, y0 in enumerate(ys):
                for i, x0 in enumerate(xs):
                    dz = 0.08 * t_m * math.sin(x0 * 0.8) * math.cos(y0 * 0.8)
                    verts.append([x0, y0, 0.5 * t_m + dz])
            for j, y0 in enumerate(ys):
                for i, x0 in enumerate(xs):
                    verts.append([x0, y0, -0.5 * t_m])
            faces = []
            stride = nx
            bot = nx * ny
            for j in range(ny - 1):
                for i in range(nx - 1):
                    a, b, c, d = j * stride + i, j * stride + i + 1, (j + 1) * stride + i + 1, (j + 1) * stride + i
                    faces.extend([[a, b, c], [a, c, d], [bot + a, bot + c, bot + b], [bot + a, bot + d, bot + c]])
            parts.append(trimesh.Trimesh(vertices=np.array(verts), faces=np.array(faces), process=True))
        else:
            pad = extrude_profile_z(_chamfered_fillet_rect_pts(w_m, h_m, 0.04, 2), max(0.25, t_m * 0.65), centered=True)
            pad.apply_translation([0.0, 0.0, -0.18 * t_m])
            ped = extrude_profile_z(_chamfered_fillet_rect_pts(w_m * 0.45, h_m * 0.45, 0.02, 2), max(0.2, t_m * 0.4), centered=True)
            ped.apply_translation([0.0, 0.0, 0.25 * t_m])
            parts.extend([pad, ped])

    elif profile in ("chs_tube", "mero_node", "rcc_beam", "rcc_column", "rcc_slab", "clt_panel", "glulam_member", "dome_shell", "hypar_shell", "cable_stay", "tensile_membrane"):
        if (
            profile in ("dome_shell", "hypar_shell", "tensile_membrane", "rcc_slab", "clt_panel")
            and isinstance(geom.get("shell_grid"), list)
            and len(geom["shell_grid"]) >= 2
        ):
            pos_ref = obj.get("center") or (univ.get("placement") or {}).get("position_m") or [0.0, 0.0, 0.0]
            parts.append(_build_thickened_shell_grid_mesh(geom["shell_grid"], pos_ref, max(0.02, t_m)))
        elif profile == "chs_tube":
            r_o = max(0.025, od_m * 0.5)
            wt = max(0.003, float(geom.get("wall_thickness_mm") or 8.0) / 1000.0)
            parts.append(trimesh.creation.annulus(r_min=max(0.005, r_o - wt), r_max=r_o, height=l_m, sections=circ_sec))
        elif profile == "mero_node":
            rad_n = max(0.045, d_m * 0.5)
            parts.append(trimesh.creation.icosphere(subdivisions=2, radius=rad_n))
            for ax in ([1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0.7, 0, 0.7], [-0.7, 0, 0.7]):
                v = np.array(ax, dtype=float)
                v /= float(np.linalg.norm(v))
                parts.append(trimesh.creation.cylinder(radius=rad_n * 0.34, segment=np.array([[0.0, 0.0, 0.0], v * rad_n * 1.9]), sections=8))
        elif profile == "dome_shell":
            r_d = max(1.0, w_m * 0.5)
            rz_d = [(0.0, 0.0)]
            for k in range(11):
                ang = (k / 10.0) * (math.pi * 0.46)
                rz_d.append((r_d * math.cos(ang) * 0.96, h_m * math.sin(ang) * 0.92))
            for k in range(10, -1, -1):
                ang = (k / 10.0) * (math.pi * 0.46)
                rz_d.append((r_d * math.cos(ang), h_m * math.sin(ang)))
            parts.append(_lathe_profile(rz_d, segs=max(16, circ_sec)))
        elif profile in ("hypar_shell", "tensile_membrane"):
            nx, ny = 8, 8
            xs = np.linspace(-0.5 * w_m, 0.5 * w_m, nx)
            ys = np.linspace(-0.5 * h_m, 0.5 * h_m, ny)
            thk_s = max(0.04, t_m)
            verts = []
            for sgn in (0.5, -0.5):
                for y0 in ys:
                    for x0 in xs:
                        z_h = ((2.0 * x0 / w_m) * (2.0 * y0 / h_m)) * (0.42 * l_m if profile == "hypar_shell" else 0.35 * l_m)
                        verts.append([x0, y0, z_h + sgn * thk_s])
            faces = []
            stride = nx
            bot = nx * ny
            for j in range(ny - 1):
                for i in range(nx - 1):
                    a, b, c, d = j * stride + i, j * stride + i + 1, (j + 1) * stride + i + 1, (j + 1) * stride + i
                    faces.extend([[a, b, c], [a, c, d], [bot + a, bot + c, bot + b], [bot + a, bot + d, bot + c]])
            parts.append(trimesh.Trimesh(vertices=np.array(verts), faces=np.array(faces), process=True))
        elif profile == "cable_stay":
            rad_c = max(0.025, d_m * 0.5)
            parts.append(trimesh.creation.cylinder(radius=rad_c, height=l_m, sections=circ_sec))
            for sz in (-0.48 * l_m, 0.48 * l_m):
                c_soc = _lathe_profile([(0.0, sz - 0.15), (rad_c * 1.9, sz - 0.15), (rad_c * 1.2, sz + 0.15), (0.0, sz + 0.15)], segs=12)
                parts.append(c_soc)
        else:  # rcc_beam, rcc_column, rcc_slab, clt_panel, glulam_member
            ch = min(0.025, 0.04 * min(w_m, h_m))
            sec_pts = _chamfered_fillet_rect_pts(w_m, h_m, ch, arc_segs=1)
            parts.append(extrude_profile_z(sec_pts, l_m, centered=True))

    elif profile in (
        "cladding_panel", "curtain_wall", "door_assembly", "drywall_partition",
        "elevator_system", "fitout_module", "floor_finish", "louver_screen", "masonry_wall",
        "railing_guard", "roof_assembly", "window_assembly",
    ):
        if (
            profile in ("curtain_wall", "cladding_panel", "roof_assembly", "louver_screen")
            and isinstance(geom.get("shell_grid"), list)
            and len(geom["shell_grid"]) >= 2
        ):
            pos_ref = obj.get("center") or obj.get("position") or ((obj.get("transform") or {}).get("position")) or (univ.get("placement") or {}).get("position_m") or [0.0, 0.0, 0.0]
            parts.append(
                _build_detailed_shell_grid_mesh(
                    geom["shell_grid"],
                    pos_ref,
                    max(0.02, t_m),
                    profile=profile,
                    catalog_id=catalog_id,
                    variant_id=variant_id,
                    detailed=detailed,
                )
            )
        elif profile in ("window_assembly", "curtain_wall", "door_assembly"):
            fw = 0.075
            outer = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.5 * w_m, 0.5 * h_m), (-0.5 * w_m, 0.5 * h_m)]
            inner = [(-0.5 * w_m + fw, -0.5 * h_m + fw), (0.5 * w_m - fw, -0.5 * h_m + fw), (0.5 * w_m - fw, 0.5 * h_m - fw), (-0.5 * w_m + fw, 0.5 * h_m - fw)]
            frame = extrude_profile_z(outer, t_m, [inner], centered=True)
            pane = trimesh.creation.box(extents=[max(0.05, w_m - 2 * fw), max(0.05, h_m - 2 * fw), max(0.012, t_m * 0.25)])
            parts.extend([frame, pane])
            if profile == "curtain_wall":
                for mx in np.linspace(-0.25 * w_m, 0.25 * w_m, 2):
                    mul = trimesh.creation.box(extents=[0.055, h_m - 2 * fw, t_m * 1.15])
                    mul.apply_translation([float(mx), 0.0, 0.0])
                    parts.append(mul)
        elif profile == "railing_guard":
            top_r = trimesh.creation.cylinder(radius=0.025, segment=np.array([[-0.5 * l_m, 0.0, 0.5 * h_m], [0.5 * l_m, 0.0, 0.5 * h_m]]), sections=10)
            mid_r = trimesh.creation.cylinder(radius=0.016, segment=np.array([[-0.5 * l_m, 0.0, 0.05 * h_m], [0.5 * l_m, 0.0, 0.05 * h_m]]), sections=8)
            parts.extend([top_r, mid_r])
            n_p = max(2, min(8, int(l_m / 1.2) + 1))
            for pi in range(n_p):
                xp = -0.5 * l_m + (pi / max(1, n_p - 1)) * l_m
                parts.append(trimesh.creation.box(extents=[0.04, 0.04, h_m]))
                parts[-1].apply_translation([xp, 0.0, 0.0])
        elif profile == "elevator_system":
            outer = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.5 * w_m, 0.5 * h_m), (-0.5 * w_m, 0.5 * h_m)]
            inner = [(-0.5 * w_m + 0.18, -0.5 * h_m + 0.18), (0.5 * w_m - 0.18, -0.5 * h_m + 0.18), (0.5 * w_m - 0.18, 0.5 * h_m - 0.18), (-0.5 * w_m + 0.18, 0.5 * h_m - 0.18)]
            parts.append(extrude_profile_z(outer, l_m, [inner], centered=True))
            cabin = trimesh.creation.box(extents=[w_m * 0.7, h_m * 0.7, min(2.4, l_m * 0.22)])
            parts.append(cabin)
        else:
            if profile == "roof_assembly" and "GUTTER" in (variant_id or "").upper():
                wall = max(0.002, min(0.010, min(w_m, t_m) * 0.04))
                hw_g = 0.5 * w_m
                ht_g = 0.5 * t_m
                u_pts = [
                    (-hw_g, -ht_g),
                    (hw_g, -ht_g),
                    (hw_g, ht_g),
                    (hw_g - wall, ht_g),
                    (hw_g - wall, -ht_g + wall),
                    (-hw_g + wall, -ht_g + wall),
                    (-hw_g + wall, ht_g),
                    (-hw_g, ht_g),
                ]
                u_mesh = extrude_profile_z(u_pts, h_m, centered=True)
                u_mesh.apply_transform(trimesh.transformations.rotation_matrix(-math.pi * 0.5, [1.0, 0.0, 0.0]))
                parts.append(u_mesh)
            else:
                slab = extrude_profile_z(_chamfered_fillet_rect_pts(w_m, h_m, 0.008, 1), t_m, centered=True)
                parts.append(slab)
                if profile == "roof_assembly":
                    n_ribs = max(3, min(10, int(w_m / 0.25)))
                    rib_h = t_m * 0.45
                    for ri in range(n_ribs):
                        xr = -0.45 * w_m + (ri / max(1, n_ribs - 1)) * (0.9 * w_m)
                        seam = trimesh.creation.box(extents=[0.025, h_m, rib_h])
                        seam.apply_translation([xr, 0.0, 0.5 * t_m + 0.5 * rib_h])
                        parts.append(seam)

    elif profile in ("mep_equipment", "mep_terminal"):
        body = extrude_profile_z(_chamfered_fillet_rect_pts(w_m, l_m, min(0.03, 0.04 * min(w_m, l_m)), 2), h_m, centered=True)
        parts.append(body)
        if profile == "mep_equipment":
            port = trimesh.creation.cylinder(radius=min(w_m, h_m) * 0.16, height=w_m * 0.22, sections=12)
            port.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            port.apply_translation([0.5 * w_m + 0.06, 0.0, 0.15 * h_m])
            plinth = trimesh.creation.box(extents=[w_m * 1.06, l_m * 1.06, min(0.15, h_m * 0.1)])
            plinth.apply_translation([0.0, 0.0, -0.5 * h_m])
            parts.extend([port, plinth])
        else:
            probe = trimesh.creation.cylinder(radius=max(0.01, min(w_m, l_m) * 0.14), height=max(0.05, h_m * 0.8), sections=8)
            probe.apply_translation([0.0, 0.0, -0.75 * h_m])
            parts.append(probe)

    elif profile in ("transport_deck_span", "transport_pavement_segment", "transport_mast", "transport_cable_stay"):
        if profile == "transport_deck_span":
            box_outer = [(-0.5 * w_m, 0.5 * h_m), (0.5 * w_m, 0.5 * h_m), (0.5 * w_m, 0.35 * h_m), (0.34 * w_m, 0.3 * h_m), (0.28 * w_m, -0.5 * h_m), (-0.28 * w_m, -0.5 * h_m), (-0.34 * w_m, 0.3 * h_m), (-0.5 * w_m, 0.35 * h_m)]
            box_void = [(-0.22 * w_m, -0.35 * h_m), (0.22 * w_m, -0.35 * h_m), (0.25 * w_m, 0.3 * h_m), (-0.25 * w_m, 0.3 * h_m)]
            deck = extrude_profile_z(box_outer, l_m, [box_void], centered=True)
            deck.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            parts.append(deck)
        elif profile == "transport_pavement_segment":
            for li, frac, off in ((0, 0.35, -0.32 * t_m), (1, 0.38, 0.05 * t_m), (2, 0.27, 0.38 * t_m)):
                lyr_m = trimesh.creation.box(extents=[l_m, w_m * (1.06 - li * 0.03), max(0.04, t_m * frac)])
                lyr_m.apply_translation([0.0, 0.0, off])
                parts.append(lyr_m)
        elif profile == "transport_mast":
            shaft = trimesh.creation.cylinder(radius=max(0.06, d_m * 0.5), height=h_m, sections=circ_sec)
            cant = trimesh.creation.box(extents=[max(1.5, w_m), 0.18, 0.22])
            cant.apply_translation([0.45 * w_m, 0.0, 0.36 * h_m])
            parts.extend([shaft, cant])
        else:  # transport_cable_stay pylon tower (H-frame / A-frame straddling bridge deck)
            leg_x = max(0.45, min(t_m, l_m))
            leg_y = max(0.45, w_m * 0.18)
            pylon_l = trimesh.creation.box(extents=[leg_x, leg_y, h_m])
            pylon_l.apply_translation([0.0, -0.36 * w_m, 0.0])
            pylon_r = trimesh.creation.box(extents=[leg_x, leg_y, h_m])
            pylon_r.apply_translation([0.0, 0.36 * w_m, 0.0])
            cross_top = trimesh.creation.box(extents=[leg_x * 0.88, w_m * 0.78, max(0.6, h_m * 0.07)])
            cross_top.apply_translation([0.0, 0.0, 0.36 * h_m])
            cross_mid = trimesh.creation.box(extents=[leg_x * 0.85, w_m * 0.76, max(0.5, h_m * 0.06)])
            cross_mid.apply_translation([0.0, 0.0, -0.08 * h_m])
            parts.extend([pylon_l, pylon_r, cross_top, cross_mid])

    elif profile in ("eng_solar_array", "hyd_penstock", "hyd_canal_lining", "formwork_panel", "trench_shoring", "batching_plant"):
        if profile == "eng_solar_array":
            post = trimesh.creation.cylinder(radius=0.08, height=h_m * 0.75, sections=10)
            post.apply_translation([0.0, 0.0, -0.1 * h_m])
            panel = trimesh.creation.box(extents=[w_m, l_m, 0.06])
            panel.apply_transform(trimesh.transformations.rotation_matrix(0.35, [0.0, 1.0, 0.0]))
            panel.apply_translation([0.0, 0.0, 0.28 * h_m])
            parts.extend([post, panel])
        elif profile == "hyd_penstock":
            r_o = max(0.25, od_m * 0.5)
            wt = max(0.012, float(geom.get("wall_thickness_mm") or 18.0) / 1000.0)
            tube = trimesh.creation.annulus(r_min=max(0.1, r_o - wt), r_max=r_o, height=l_m, sections=circ_sec)
            tube.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            parts.append(tube)
            for sx in (-0.33 * l_m, 0.33 * l_m):
                ring = trimesh.creation.annulus(r_min=r_o * 0.98, r_max=r_o * 1.12, height=0.08, sections=circ_sec)
                ring.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                ring.apply_translation([sx, 0.0, 0.0])
                parts.append(ring)
        elif profile == "hyd_canal_lining":
            tw = 0.5 * w_m
            bw = 0.28 * w_m
            wt = max(0.12, t_m)
            cn_pts = [(-tw, 0.5 * h_m), (-bw, -0.5 * h_m), (bw, -0.5 * h_m), (tw, 0.5 * h_m), (tw - wt, 0.5 * h_m), (bw - wt * 0.6, -0.5 * h_m + wt), (-bw + wt * 0.6, -0.5 * h_m + wt), (-tw + wt, 0.5 * h_m)]
            cn = extrude_profile_z(cn_pts, l_m, centered=True)
            cn.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            parts.append(cn)
        elif profile == "formwork_panel":
            vid_fw = variant_id.upper()
            if "CHAMFER" in vid_fw:
                tri = [(-0.5 * w_m, -0.5 * t_m), (0.5 * w_m, -0.5 * t_m), (-0.5 * w_m, 0.5 * t_m)]
                parts.append(extrude_profile_z(tri, h_m, centered=True))
            elif "DRIP" in vid_fw:
                trap = [(-0.5 * w_m, -0.5 * t_m), (0.5 * w_m, -0.5 * t_m), (0.32 * w_m, 0.5 * t_m), (-0.32 * w_m, 0.5 * t_m)]
                parts.append(extrude_profile_z(trap, h_m, centered=True))
            elif "LINER" in vid_fw:
                parts.append(trimesh.creation.box(extents=[w_m, 0.45 * t_m, h_m], transform=trimesh.transformations.translation_matrix([0.0, -0.275 * t_m, 0.0])))
                for ri in range(8):
                    rx = (-3.5 + ri) * (w_m / 9.0)
                    parts.append(trimesh.creation.box(extents=[w_m / 18.0, 0.55 * t_m, h_m], transform=trimesh.transformations.translation_matrix([rx, 0.225 * t_m, 0.0])))
            else:
                fw = min(0.04, 0.2 * min(w_m, h_m))
                outer = [(-0.5 * w_m, -0.5 * h_m), (0.5 * w_m, -0.5 * h_m), (0.5 * w_m, 0.5 * h_m), (-0.5 * w_m, 0.5 * h_m)]
                inner = [(-0.5 * w_m + fw, -0.5 * h_m + fw), (0.5 * w_m - fw, -0.5 * h_m + fw), (0.5 * w_m - fw, 0.5 * h_m - fw), (-0.5 * w_m + fw, 0.5 * h_m - fw)]
                rim = extrude_profile_z(outer, max(0.065, t_m), [inner], centered=True)
                face_p = trimesh.creation.box(extents=[w_m * 0.96, h_m * 0.96, 0.008])
                face_p.apply_translation([0.0, 0.0, 0.5 * max(0.065, t_m) - 0.004])
                parts.extend([rim, face_p])
        elif profile == "trench_shoring":
            for sy in (-0.45 * w_m, 0.45 * w_m):
                pnl = trimesh.creation.box(extents=[l_m, 0.1, h_m])
                pnl.apply_translation([0.0, sy, 0.0])
                parts.append(pnl)
            for sx in (-0.32 * l_m, 0.32 * l_m):
                for sz in (-0.25 * h_m, 0.25 * h_m):
                    strut = trimesh.creation.cylinder(radius=0.065, segment=np.array([[sx, -0.45 * w_m, sz], [sx, 0.45 * w_m, sz]]), sections=8)
                    parts.append(strut)
        else:  # batching_plant
            for si, sx in enumerate((-0.28 * w_m, 0.28 * w_m)):
                silo = trimesh.creation.cylinder(radius=w_m * 0.16, height=h_m * 0.72, sections=14)
                silo.apply_translation([sx, 0.0, 0.12 * h_m])
                parts.append(silo)
            mixer = trimesh.creation.box(extents=[w_m * 0.75, l_m * 0.55, h_m * 0.35])
            mixer.apply_translation([0.0, 0.0, -0.25 * h_m])
            parts.append(mixer)

    elif profile in (
        "bridge_pot_bearing", "bridge_finger_joint", "bridge_light_mast",
        "rail_turnout_frog", "tunnel_jet_fan", "aviation_aerobridge",
        "escalator_truss", "eot_bridge_crane", "hyd_radial_gate",
        "mar_fender_bollard", "site_security_fixture", "mep_inline_valve",
    ):
        vid_u = variant_id.upper()
        if profile == "bridge_pot_bearing":
            rad_p = max(0.035, min(l_m, w_m) * 0.40)
            bplate = trimesh.creation.box(extents=[l_m, w_m, max(0.012, h_m * 0.22)])
            bplate.apply_translation([0.0, 0.0, -0.39 * h_m])
            pot = trimesh.creation.cylinder(radius=rad_p, height=max(0.016, h_m * 0.44), sections=circ_sec)
            tplate = trimesh.creation.box(extents=[l_m, w_m, max(0.012, h_m * 0.22)])
            tplate.apply_translation([0.0, 0.0, 0.39 * h_m])
            parts.extend([bplate, pot, tplate])
        elif profile == "bridge_finger_joint":
            for sgn in (-0.37 * l_m, 0.37 * l_m):
                eb = trimesh.creation.box(extents=[max(0.03, l_m * 0.26), w_m, h_m])
                eb.apply_translation([sgn, 0.0, 0.0])
                parts.append(eb)
            n_f = 8
            pitch_y = w_m / (n_f + 1)
            for fi in range(n_f):
                fy = -0.5 * w_m + (fi + 1) * pitch_y
                side = -1.0 if fi % 2 == 0 else 1.0
                fg = trimesh.creation.box(extents=[max(0.024, l_m * 0.34), max(0.016, pitch_y * 0.44), max(0.012, h_m * 0.32)])
                fg.apply_translation([side * 0.06 * l_m, fy, 0.32 * h_m])
                parts.append(fg)
        elif profile == "bridge_light_mast":
            pole_r = max(0.045, min(t_m, 0.42) * 0.5)
            pole = trimesh.creation.cone(radius=pole_r, height=max(0.5, h_m - 0.04), sections=8)
            pole.apply_translation([0.0, 0.0, -0.5 * h_m + 0.04])
            parts.append(pole)
            fl = trimesh.creation.box(extents=[max(0.28, pole_r * 3.2), max(0.28, pole_r * 3.2), 0.04])
            fl.apply_translation([0.0, 0.0, -0.5 * h_m + 0.02])
            parts.append(fl)
            arm_len = max(0.6, w_m * 0.45)
            for sgn in ((-1.0, 1.0) if "TWIN" in vid_u else (1.0,)):
                arm = trimesh.creation.box(extents=[arm_len, max(0.05, pole_r * 0.45), max(0.06, pole_r * 0.5)])
                arm.apply_translation([sgn * arm_len * 0.52, 0.0, 0.44 * h_m])
                lum = trimesh.creation.box(extents=[max(0.26, arm_len * 0.28), max(0.14, pole_r * 1.1), max(0.07, pole_r * 0.45)])
                lum.apply_translation([sgn * arm_len * 0.96, 0.0, 0.42 * h_m])
                parts.extend([arm, lum])
        elif profile == "rail_turnout_frog":
            n_s = max(6, min(14, int(l_m / 0.8)))
            for si in range(n_s):
                sx = -0.45 * l_m + (si / max(1, n_s - 1)) * 0.90 * l_m
                slp = trimesh.creation.box(extents=[0.24, w_m * 0.92, max(0.04, h_m * 0.36)])
                slp.apply_translation([sx, 0.0, -0.32 * h_m])
                parts.append(slp)
            for sy in (-0.28 * w_m, 0.28 * w_m):
                rl = trimesh.creation.box(extents=[l_m, max(0.065, w_m * 0.045), max(0.04, h_m * 0.48)])
                rl.apply_translation([0.0, sy, 0.25 * h_m])
                parts.append(rl)
            div = trimesh.creation.cylinder(radius=max(0.035, w_m * 0.025), segment=np.array([[-0.38 * l_m, -0.26 * w_m, 0.25 * h_m], [0.42 * l_m, 0.28 * w_m, 0.25 * h_m]]), sections=6)
            parts.append(div)
        elif profile == "tunnel_jet_fan":
            r_o = max(0.12, d_m * 0.5)
            wt = max(0.016, r_o * 0.08)
            shroud = trimesh.creation.annulus(r_min=max(0.05, r_o - wt), r_max=r_o, height=l_m * 0.92, sections=circ_sec)
            shroud.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            hub = trimesh.creation.cylinder(radius=max(0.035, r_o * 0.32), height=l_m * 0.36, sections=10)
            hub.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
            yoke = trimesh.creation.box(extents=[l_m * 0.26, r_o * 1.1, max(0.04, h_m * 0.12)])
            yoke.apply_translation([0.0, 0.0, r_o + max(0.02, h_m * 0.07)])
            parts.extend([shroud, hub, yoke])
        elif profile == "aviation_aerobridge":
            if "PAPI" in vid_u:
                for x in np.linspace(-0.36 * l_m, 0.36 * l_m, 4):
                    bx = trimesh.creation.box(extents=[max(0.3, l_m / 6.0), max(0.25, t_m), max(0.2, h_m * 0.75)])
                    bx.apply_translation([float(x), 0.0, 0.0])
                    parts.append(bx)
            elif "ILS" in vid_u:
                parts.append(trimesh.creation.cylinder(radius=max(0.06, t_m * 0.18), height=h_m, sections=10))
                bar = trimesh.creation.box(extents=[w_m, max(0.08, t_m * 0.22), max(0.12, h_m * 0.04)])
                bar.apply_translation([0.0, 0.0, 0.40 * h_m])
                parts.append(bar)
            else:
                rot = trimesh.creation.cylinder(radius=max(0.35, w_m * 0.28), height=h_m * 0.92, sections=14)
                rot.apply_translation([-0.42 * l_m, 0.0, -0.04 * h_m])
                tun = trimesh.creation.box(extents=[l_m * 0.86, w_m, max(0.6, h_m * 0.44)])
                tun.apply_translation([0.04 * l_m, 0.0, 0.20 * h_m])
                bogie = trimesh.creation.cylinder(radius=max(0.18, w_m * 0.12), height=h_m * 0.58, sections=10)
                bogie.apply_translation([0.34 * l_m, 0.0, -0.20 * h_m])
                parts.extend([rot, tun, bogie])
        elif profile == "escalator_truss":
            for sy in (-0.46 * w_m, 0.46 * w_m):
                parts.append(trimesh.creation.cylinder(radius=max(0.035, w_m * 0.035), segment=np.array([[-0.44 * l_m, sy, -0.40 * h_m], [0.44 * l_m, sy, 0.40 * h_m]]), sections=8))
                parts.append(trimesh.creation.cylinder(radius=max(0.024, w_m * 0.024), segment=np.array([[-0.44 * l_m, sy, -0.18 * h_m], [0.44 * l_m, sy, 0.62 * h_m]]), sections=8))
            for si in range(7):
                fx = (si + 0.5) / 7.0 - 0.5
                st = trimesh.creation.box(extents=[l_m * 0.09, w_m * 0.72, max(0.06, h_m * 0.04)])
                st.apply_translation([fx * 0.72 * l_m, 0.0, fx * 0.72 * h_m])
                parts.append(st)
        elif profile == "eot_bridge_crane":
            for sy in (-0.28 * t_m, 0.28 * t_m):
                gd = trimesh.creation.box(extents=[w_m, max(0.18, t_m * 0.20), max(0.28, h_m * 0.54)])
                gd.apply_translation([0.0, sy, 0.08 * h_m])
                parts.append(gd)
            for sx in (-0.47 * w_m, 0.47 * w_m):
                et = trimesh.creation.box(extents=[max(0.26, w_m * 0.06), t_m, max(0.22, h_m * 0.44)])
                et.apply_translation([sx, 0.0, 0.04 * h_m])
                parts.append(et)
            crab = trimesh.creation.box(extents=[max(0.45, w_m * 0.12), t_m * 0.46, max(0.22, h_m * 0.28)])
            crab.apply_translation([0.0, 0.0, 0.38 * h_m])
            hook = trimesh.creation.box(extents=[max(0.22, w_m * 0.05), max(0.16, t_m * 0.14), max(0.18, h_m * 0.22)])
            hook.apply_translation([0.0, 0.0, -0.32 * h_m])
            parts.extend([crab, hook])
        elif profile == "hyd_radial_gate":
            if "SLUICE" in vid_u:
                leaf = trimesh.creation.box(extents=[w_m * 0.88, max(0.08, t_m * 0.48), h_m * 0.78])
                leaf.apply_translation([0.0, 0.0, -0.08 * h_m])
                parts.append(leaf)
                for sx in (-0.47 * w_m, 0.47 * w_m):
                    gpost = trimesh.creation.box(extents=[max(0.12, w_m * 0.06), t_m, h_m])
                    gpost.apply_translation([sx, 0.0, 0.0])
                    parts.append(gpost)
            else:
                for k in range(4):
                    ang = (-1.5 + k) * 0.28
                    seg = trimesh.creation.box(extents=[w_m * 0.24, max(0.08, t_m * 0.08), h_m * 0.88])
                    seg.apply_translation([(-1.5 + k) * w_m * 0.24, 0.38 * t_m - 0.16 * t_m * abs(ang), 0.04 * h_m])
                    parts.append(seg)
                for sgn in (-1.0, 1.0):
                    parts.append(trimesh.creation.cylinder(radius=max(0.06, w_m * 0.025), segment=np.array([[sgn * 0.36 * w_m, 0.28 * t_m, 0.25 * h_m], [sgn * 0.44 * w_m, -0.44 * t_m, -0.10 * h_m]]), sections=8))
                    parts.append(trimesh.creation.cylinder(radius=max(0.06, w_m * 0.025), segment=np.array([[sgn * 0.36 * w_m, 0.28 * t_m, -0.25 * h_m], [sgn * 0.44 * w_m, -0.44 * t_m, -0.10 * h_m]]), sections=8))
        elif profile == "mar_fender_bollard":
            if "BOLLARD" in vid_u:
                bp = trimesh.creation.box(extents=[w_m, t_m, max(0.03, h_m * 0.14)])
                bp.apply_translation([0.0, 0.0, -0.43 * h_m])
                col = trimesh.creation.cylinder(radius=max(0.045, min(w_m, t_m) * 0.22), height=h_m * 0.62, sections=12)
                col.apply_translation([0.0, 0.0, -0.06 * h_m])
                horn = trimesh.creation.cylinder(radius=max(0.04, min(w_m, t_m) * 0.18), height=max(0.12, w_m * 0.88), sections=12)
                horn.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                horn.apply_translation([0.0, 0.0, 0.34 * h_m])
                parts.extend([bp, col, horn])
            else:
                fc = trimesh.creation.cylinder(radius=max(0.05, min(w_m, h_m) * 0.28), height=t_m * 0.72, sections=12)
                fc.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [1.0, 0.0, 0.0]))
                fc.apply_translation([0.0, -0.14 * t_m, 0.0])
                pan = trimesh.creation.box(extents=[w_m, max(0.04, t_m * 0.22), h_m])
                pan.apply_translation([0.0, 0.39 * t_m, 0.0])
                parts.extend([fc, pan])
        elif profile == "site_security_fixture":
            if "BOLLARD" in vid_u:
                col = trimesh.creation.cylinder(radius=max(0.04, min(w_m, t_m) * 0.42), height=h_m, sections=12)
                parts.append(col)
            elif "BARRIER" in vid_u:
                cab = trimesh.creation.box(extents=[max(0.24, min(0.48, l_m * 0.10)), t_m, h_m])
                cab.apply_translation([-0.45 * l_m, 0.0, 0.0])
                arm = trimesh.creation.box(extents=[max(0.4, l_m * 0.86), max(0.04, t_m * 0.22), max(0.045, h_m * 0.09)])
                arm.apply_translation([0.06 * l_m, 0.0, 0.34 * h_m])
                parts.extend([cab, arm])
            elif "MANHOLE" in vid_u or "CATCH" in vid_u:
                r_o = max(0.12, min(w_m, t_m) * 0.48)
                ring = trimesh.creation.annulus(r_min=max(0.06, r_o * 0.78), r_max=r_o, height=h_m * 0.90, sections=14)
                ring.apply_translation([0.0, 0.0, -0.05 * h_m])
                lid = trimesh.creation.cylinder(radius=r_o * 0.88, height=max(0.025, h_m * 0.08), sections=14)
                lid.apply_translation([0.0, 0.0, 0.46 * h_m])
                parts.extend([ring, lid])
            else:
                parts.append(trimesh.creation.box(extents=[l_m * 0.85, max(0.02, t_m * 0.72), max(0.024, h_m * 0.75)]))
        else:  # mep_inline_valve
            if "VALVE" in vid_u:
                body_r = max(0.035, min(w_m, h_m) * 0.30)
                bd = trimesh.creation.cylinder(radius=body_r, height=l_m * 0.84, sections=12)
                bd.apply_transform(trimesh.transformations.rotation_matrix(math.pi * 0.5, [0.0, 1.0, 0.0]))
                stem = trimesh.creation.cylinder(radius=max(0.012, body_r * 0.24), height=max(0.04, h_m * 0.45), sections=8)
                stem.apply_translation([0.0, 0.0, 0.22 * h_m])
                whl = trimesh.creation.cylinder(radius=max(0.06, w_m * 0.42), height=max(0.016, h_m * 0.06), sections=14)
                whl.apply_translation([0.0, 0.0, 0.45 * h_m])
                parts.extend([bd, stem, whl])
            else:
                parts.append(trimesh.creation.box(extents=[w_m, t_m, h_m * 0.80]))
                top_f = trimesh.creation.cylinder(radius=max(0.02, min(w_m, t_m) * 0.28), height=max(0.03, h_m * 0.35), sections=10)
                top_f.apply_translation([0.0, 0.0, 0.35 * h_m])
                parts.append(top_f)

    elif profile in (
        "freeform_loft",
        "freeform_revolve",
        "freeform_sweep",
        "freeform_shell",
        "freeform_boolean",
    ):
        parts.append(_build_freeform_recipe_mesh(profile, geom, obj, w_m, h_m, l_m, t_m, detailed=detailed))

    if not parts:
        if strict:
            raise UnsupportedCadProfileError(
                "The CAD engine could not tessellate this component profile.",
                details={"profile": profile, "catalog_id": catalog_id, "variant_id": variant_id},
            )
        return None
    return parts[0] if len(parts) == 1 else trimesh.util.concatenate(parts)
