"""ASCII AutoCAD DXF (AC1015) 3D BIM + 2D General Arrangement (GA) CAD exporter for StruvoCivil."""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

from app.services.design.cad_geometry_engine import build_cad_universal_mesh
from app.services.exports.gltf_export import _earclip_triangulate_2d

_LAYER_COLORS: dict[str, int] = {
    "DECK": 7,
    "SLABS": 7,
    "GIRDERS": 4,
    "BEAMS": 4,
    "COLUMNS": 4,
    "STEEL": 4,
    "TRUSSES": 4,
    "BRACING": 140,
    "PIERS": 3,
    "PIER_CAPS": 3,
    "ABUTMENTS": 6,
    "WINGWALLS": 6,
    "BEARINGS": 2,
    "EXPANSION_JOINTS": 2,
    "CABLES": 2,
    "ASPHALT": 8,
    "BARRIERS": 1,
    "RAILINGS": 1,
    "FOOTINGS": 5,
    "PILES": 5,
    "PILE_CAPS": 5,
    "REBAR_CAGES": 1,
    "BOLTS_FASTENERS": 30,
    "SHEAR_STUDS": 30,
    "GUSSET_PLATES": 4,
    "STIFFENERS": 4,
    "BASE_PLATES": 4,
    "PIPE_DRAIN": 140,
    "DRAINAGE": 140,
    # 2D General Arrangement (GA) Engineering Sheet layers
    "GA_SHEET_BORDER": 7,
    "GA_TITLE_BLOCK": 7,
    "GA_PLAN": 4,
    "GA_ELEVATION": 3,
    "GA_CROSS_SECTION": 2,
    "GA_GRID_DATUM": 8,
    "GA_DIMENSIONS": 1,
    "BBS_SCHEDULE": 7,
}

_SKIP_GA_DETAIL_LAYERS = {
    "REBAR_CAGES",
    "BOLTS_FASTENERS",
    "SHEAR_STUDS",
    "MARKINGS",
    "EXCAVATION",
}


def _dxf_layer(layer: str) -> str:
    clean = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (layer or "MISC").upper())
    return clean[:31] or "MISC"


def _rot_zyx(px: float, py: float, pz: float, rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[float, float, float]:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # Rz * Ry * Rx
    y1, z1 = py * cx - pz * sx, py * sx + pz * cx
    x1 = px
    x2, z2 = x1 * cy + z1 * sy, -x1 * sy + z1 * cy
    y2 = y1
    x3, y3 = x2 * cz - y2 * sz, x2 * sz + y2 * cz
    return x3, y3, z2


def _write_3dface(out: list[str], layer: str, pts: list[tuple[float, float, float]]) -> None:
    p0, p1, p2 = pts[0], pts[1], pts[2]
    p3 = pts[3] if len(pts) >= 4 else pts[2]
    out.extend([
        "0", "3DFACE",
        "8", layer,
        "10", f"{p0[0]:.4f}", "20", f"{p0[1]:.4f}", "30", f"{p0[2]:.4f}",
        "11", f"{p1[0]:.4f}", "21", f"{p1[1]:.4f}", "31", f"{p1[2]:.4f}",
        "12", f"{p2[0]:.4f}", "22", f"{p2[1]:.4f}", "32", f"{p2[2]:.4f}",
        "13", f"{p3[0]:.4f}", "23", f"{p3[1]:.4f}", "33", f"{p3[2]:.4f}",
    ])


def _write_line(out: list[str], layer: str, start: tuple[float, float, float], end: tuple[float, float, float]) -> None:
    out.extend([
        "0", "LINE",
        "8", layer,
        "10", f"{start[0]:.4f}", "20", f"{start[1]:.4f}", "30", f"{start[2]:.4f}",
        "11", f"{end[0]:.4f}", "21", f"{end[1]:.4f}", "31", f"{end[2]:.4f}",
    ])


def _write_rect_2d(out: list[str], layer: str, x0: float, y0: float, x1: float, y1: float) -> None:
    _write_line(out, layer, (x0, y0, 0.0), (x1, y0, 0.0))
    _write_line(out, layer, (x1, y0, 0.0), (x1, y1, 0.0))
    _write_line(out, layer, (x1, y1, 0.0), (x0, y1, 0.0))
    _write_line(out, layer, (x0, y1, 0.0), (x0, y0, 0.0))


def _write_text(
    out: list[str],
    layer: str,
    x: float,
    y: float,
    height: float,
    text: str,
    rotation_deg: float = 0.0,
) -> None:
    clean_txt = str(text).replace("\n", " ").replace("\r", "").strip()
    if not clean_txt:
        return
    out.extend([
        "0", "TEXT",
        "8", layer,
        "10", f"{x:.4f}",
        "20", f"{y:.4f}",
        "30", "0.0000",
        "40", f"{max(0.15, height):.4f}",
        "50", f"{rotation_deg:.2f}",
        "1", clean_txt[:240],
    ])


def _write_dim_h(
    out: list[str],
    layer: str,
    x0: float,
    x1: float,
    y_ref: float,
    y_dim: float,
    label: str,
    txt_h: float,
) -> None:
    tick = txt_h * 0.45
    _write_line(out, layer, (x0, y_ref, 0.0), (x0, y_dim + (tick if y_dim >= y_ref else -tick), 0.0))
    _write_line(out, layer, (x1, y_ref, 0.0), (x1, y_dim + (tick if y_dim >= y_ref else -tick), 0.0))
    _write_line(out, layer, (x0, y_dim, 0.0), (x1, y_dim, 0.0))
    # 45-degree architectural ticks
    _write_line(out, layer, (x0 - tick, y_dim - tick, 0.0), (x0 + tick, y_dim + tick, 0.0))
    _write_line(out, layer, (x1 - tick, y_dim - tick, 0.0), (x1 + tick, y_dim + tick, 0.0))
    mid_x = 0.5 * (x0 + x1) - len(label) * txt_h * 0.28
    _write_text(out, layer, mid_x, y_dim + txt_h * 0.35, txt_h, label)


def _write_dim_v(
    out: list[str],
    layer: str,
    y0: float,
    y1: float,
    x_ref: float,
    x_dim: float,
    label: str,
    txt_h: float,
) -> None:
    tick = txt_h * 0.45
    _write_line(out, layer, (x_ref, y0, 0.0), (x_dim + (tick if x_dim >= x_ref else -tick), y0, 0.0))
    _write_line(out, layer, (x_ref, y1, 0.0), (x_dim + (tick if x_dim >= x_ref else -tick), y1, 0.0))
    _write_line(out, layer, (x_dim, y0, 0.0), (x_dim, y1, 0.0))
    _write_line(out, layer, (x_dim - tick, y0 - tick, 0.0), (x_dim + tick, y0 + tick, 0.0))
    _write_line(out, layer, (x_dim - tick, y1 - tick, 0.0), (x_dim + tick, y1 + tick, 0.0))
    mid_y = 0.5 * (y0 + y1) - txt_h * 0.35
    _write_text(out, layer, x_dim + txt_h * 0.45, mid_y, txt_h, label)


def _ortho_basis(u2: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    zx, zy, zz = u2
    if abs(zz) < 0.99:
        rx, ry, rz = -zy, zx, 0.0
    else:
        rx, ry, rz = 1.0, 0.0, 0.0
    dot = rx * zx + ry * zy + rz * zz
    rx, ry, rz = rx - dot * zx, ry - dot * zy, rz - dot * zz
    mag = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
    u0 = (rx / mag, ry / mag, rz / mag)
    u1 = (
        zy * u0[2] - zz * u0[1],
        zz * u0[0] - zx * u0[2],
        zx * u0[1] - zy * u0[0],
    )
    return u0, u1


def generate_dxf(
    geometry_spec: dict[str, Any],
    *,
    project_name: str = "StruvoCivil Engineering Model",
    include_ga_sheet: bool = True,
) -> bytes:
    """Serialize geometry_spec into an AutoCAD DXF with true 3D BIM extrusions + 2D General Arrangement (GA) views."""
    objects = list(geometry_spec.get("objects") or [])
    if geometry_spec.get("occurrence_patterns") and not any(
        isinstance(o, dict) and o.get("occurrence_id") for o in objects
    ):
        from app.services.design.editable_model import document_to_geometry_spec

        objects = list(document_to_geometry_spec(geometry_spec).get("objects") or [])
    ga_layers = [
        "GA_SHEET_BORDER",
        "GA_TITLE_BLOCK",
        "GA_PLAN",
        "GA_ELEVATION",
        "GA_CROSS_SECTION",
        "GA_GRID_DATUM",
        "GA_DIMENSIONS",
        "BBS_SCHEDULE",
    ] if include_ga_sheet else []
    model_layers = {_dxf_layer(str(o.get("layer") or "MISC")) for o in objects}
    layers = sorted(model_layers.union(ga_layers)) or ["0"]

    out: list[str] = [
        "0", "SECTION",
        "2", "HEADER",
        "9", "$ACADVER", "1", "AC1015",
        "9", "$INSUNITS", "70", "6",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "TABLES",
        "0", "TABLE",
        "2", "LAYER",
        "70", str(len(layers)),
    ]
    for lyr in layers:
        color = _LAYER_COLORS.get(lyr, 7)
        out.extend(["0", "LAYER", "2", lyr, "70", "0", "62", str(color), "6", "CONTINUOUS"])
    out.extend(["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"])

    # Collect world AABBs per object for 2D GA orthographic projection
    ga_boxes: list[tuple[str, float, float, float, float, float, float]] = []

    for obj in objects:
        lyr = _dxf_layer(str(obj.get("layer") or "MISC"))
        kind = obj.get("kind", "box")
        meta = obj.get("metadata") or {}
        batched_segments = obj.get("segments") or meta.get("batched_segments")

        if "_native_mesh" not in obj and isinstance(batched_segments, list) and len(batched_segments) > 0:
            for seg in batched_segments:
                if not isinstance(seg, dict):
                    continue
                if seg.get("kind") == "box":
                    sc = seg.get("center") or [0.0, 0.0, 0.0]
                    ss = seg.get("size") or [0.05, 0.05, 0.05]
                    _write_line(
                        out,
                        lyr,
                        (float(sc[0]) - float(ss[0]) * 0.5, float(sc[1]), float(sc[2])),
                        (float(sc[0]) + float(ss[0]) * 0.5, float(sc[1]), float(sc[2])),
                    )
                else:
                    s0 = seg.get("start") or [0.0, 0.0, 0.0]
                    s1 = seg.get("end") or [0.0, 0.0, 0.05]
                    _write_line(
                        out,
                        lyr,
                        (float(s0[0]), float(s0[1]), float(s0[2])),
                        (float(s1[0]), float(s1[1]), float(s1[2])),
                    )
            continue

        if kind == "extrusion" and isinstance(obj.get("footprint_xy"), list) and len(obj["footprint_xy"]) >= 3:
            cx, cy, cz = [float(v) for v in (obj.get("center") or [0.0, 0.0, 0.0])]
            height = float(obj.get("height_m") or (obj.get("size") or [1.0, 1.0, 1.0])[2])
            rot3 = obj.get("rotation_deg") or [0.0, 0.0, float(obj.get("rotation_z_deg") or 0.0)]
            rx, ry, rz = float(rot3[0]), float(rot3[1]), float(rot3[2])
            hz = height * 0.5

            tri_res = _earclip_triangulate_2d(obj["footprint_xy"])
            if tri_res is not None:
                pts_2d, tris = tri_res
                n_pts = len(pts_2d)
                bot_w: list[tuple[float, float, float]] = []
                top_w: list[tuple[float, float, float]] = []
                for ux, uy in pts_2d:
                    bx, by, bz = _rot_zyx(ux, uy, -hz, rx, ry, rz)
                    tx, ty, tz = _rot_zyx(ux, uy, hz, rx, ry, rz)
                    bot_w.append((cx + bx, cy + by, cz + bz))
                    top_w.append((cx + tx, cy + ty, cz + tz))

                for a, b, c in tris:
                    _write_3dface(out, lyr, [top_w[a], top_w[b], top_w[c]])
                    _write_3dface(out, lyr, [bot_w[a], bot_w[c], bot_w[b]])
                for i in range(n_pts):
                    j = (i + 1) % n_pts
                    _write_3dface(out, lyr, [bot_w[i], bot_w[j], top_w[j], top_w[i]])

                all_w = bot_w + top_w
                if lyr not in _SKIP_GA_DETAIL_LAYERS:
                    ga_boxes.append((
                        lyr,
                        min(p[0] for p in all_w), max(p[0] for p in all_w),
                        min(p[1] for p in all_w), max(p[1] for p in all_w),
                        min(p[2] for p in all_w), max(p[2] for p in all_w),
                    ))
                continue

        if kind in ("box", "extrusion"):
            cx, cy, cz = [float(v) for v in (obj.get("center") or [0.0, 0.0, 0.0])]
            sx, sy, sz = [float(v) for v in (obj.get("size") or [1.0, 1.0, 1.0])]
            rot3 = obj.get("rotation_deg") or [0.0, 0.0, float(obj.get("rotation_z_deg") or 0.0)]
            rx, ry, rz = float(rot3[0]), float(rot3[1]), float(rot3[2])
            cad_mesh = (
                build_cad_universal_mesh(obj, sections=10, detailed=False)
                if isinstance(obj.get("universal"), dict)
                else None
            )
            if cad_mesh is not None and len(cad_mesh.vertices) >= 3 and len(cad_mesh.faces) >= 1 and ("_native_mesh" in obj or len(cad_mesh.faces)<=1500):
                verts_l = cad_mesh.vertices.tolist()
                w = [
                    tuple(a + b for a, b in zip((cx, cy, cz), _rot_zyx(float(vx), float(vy), float(vz), rx, ry, rz)))
                    for vx, vy, vz in verts_l
                ]
                for face in cad_mesh.faces.tolist():
                    if len(face) >= 3:
                        _write_3dface(out, lyr, [w[int(face[0])], w[int(face[1])], w[int(face[2])]])
            else:
                hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
                local = [
                    (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                    (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
                ]
                w = [
                    tuple(a + b for a, b in zip((cx, cy, cz), _rot_zyx(lx, ly, lz, rx, ry, rz)))
                    for lx, ly, lz in local
                ]
                faces = [
                    [w[0], w[1], w[2], w[3]],
                    [w[4], w[5], w[6], w[7]],
                    [w[0], w[1], w[5], w[4]],
                    [w[1], w[2], w[6], w[5]],
                    [w[2], w[3], w[7], w[6]],
                    [w[3], w[0], w[4], w[7]],
                ]
                for f in faces:
                    _write_3dface(out, lyr, f)
            if lyr not in _SKIP_GA_DETAIL_LAYERS and w:
                ga_boxes.append((
                    lyr,
                    min(p[0] for p in w), max(p[0] for p in w),
                    min(p[1] for p in w), max(p[1] for p in w),
                    min(p[2] for p in w), max(p[2] for p in w),
                ))
        elif kind in ("cylinder", "sweep"):
            s = obj.get("start") or [0.0, 0.0, 0.0]
            e = obj.get("end") or [0.0, 0.0, 1.0]
            sx0, sy0, sz0 = float(s[0]), float(s[1]), float(s[2])
            ex0, ey0, ez0 = float(e[0]), float(e[1]), float(e[2])
            r = max(0.015, float(obj.get("radius_m") or 0.25))
            _write_line(out, lyr, (sx0, sy0, sz0), (ex0, ey0, ez0))
            dx, dy, dz = ex0 - sx0, ey0 - sy0, ez0 - sz0
            seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
            if seg_len > 1e-4:
                u2 = (dx / seg_len, dy / seg_len, dz / seg_len)
                u0, u1 = _ortho_basis(u2)
                n_sides = 8
                ring_s: list[tuple[float, float, float]] = []
                ring_e: list[tuple[float, float, float]] = []
                for k in range(n_sides):
                    ang = 2.0 * math.pi * k / n_sides
                    ca, sa = math.cos(ang) * r, math.sin(ang) * r
                    ox = ca * u0[0] + sa * u1[0]
                    oy = ca * u0[1] + sa * u1[1]
                    oz = ca * u0[2] + sa * u1[2]
                    ring_s.append((sx0 + ox, sy0 + oy, sz0 + oz))
                    ring_e.append((ex0 + ox, ey0 + oy, ez0 + oz))
                for k in range(n_sides):
                    kn = (k + 1) % n_sides
                    _write_3dface(out, lyr, [ring_s[k], ring_s[kn], ring_e[kn], ring_e[k]])
                if lyr not in _SKIP_GA_DETAIL_LAYERS:
                    all_c = ring_s + ring_e
                    ga_boxes.append((
                        lyr,
                        min(p[0] for p in all_c), max(p[0] for p in all_c),
                        min(p[1] for p in all_c), max(p[1] for p in all_c),
                        min(p[2] for p in all_c), max(p[2] for p in all_c),
                    ))

    # Emit 2D General Arrangement (GA) Orthographic Engineering Sheet (Plan + Longitudinal Elevation + Cross-Section + Title Block)
    if include_ga_sheet and ga_boxes:
        min_x = min(b[1] for b in ga_boxes)
        max_x = max(b[2] for b in ga_boxes)
        min_y = min(b[3] for b in ga_boxes)
        max_y = max(b[4] for b in ga_boxes)
        min_z = min(b[5] for b in ga_boxes)
        max_z = max(b[6] for b in ga_boxes)

        span_x = max(2.0, max_x - min_x)
        span_y = max(2.0, max_y - min_y)
        span_z = max(2.0, max_z - min_z)
        txt_h = round(max(0.45, min(2.2, max(span_x, span_y) * 0.022)), 2)
        pad = max(6.0, txt_h * 8.0)

        # Position GA sheet cleanly below 3D model footprint on Z=0 plane
        sheet_top_y = min_y - pad * 2.2
        elev_base_y = sheet_top_y - pad - span_z
        plan_base_y = elev_base_y - pad * 1.6 - span_y

        # 1. Longitudinal Elevation (X -> sheet X, Z -> sheet Y)
        elev_origin_x = min_x
        elev_datum_y = elev_base_y - min_z  # world Z=0 line on elevation view
        for _, bx0, bx1, _, _, bz0, bz1 in ga_boxes:
            _write_rect_2d(
                out,
                "GA_ELEVATION",
                bx0,
                elev_datum_y + bz0,
                bx1,
                elev_datum_y + bz1,
            )
        # Datum RL 0.000m line & RL markers
        _write_line(out, "GA_GRID_DATUM", (min_x - pad * 0.4, elev_datum_y, 0.0), (max_x + pad * 0.4, elev_datum_y, 0.0))
        _write_text(out, "GA_DIMENSIONS", min_x - pad * 0.38, elev_datum_y + txt_h * 0.25, txt_h * 0.8, "DATUM RL +0.000m")
        _write_text(out, "GA_DIMENSIONS", min_x - pad * 0.38, elev_datum_y + max_z + txt_h * 0.25, txt_h * 0.8, f"TOP RL {max_z:+.3f}m")
        if min_z < -0.1:
            _write_text(out, "GA_DIMENSIONS", min_x - pad * 0.38, elev_datum_y + min_z - txt_h * 1.0, txt_h * 0.8, f"FOUND. RL {min_z:+.3f}m")

        # Chainage / Grid station ticks along X
        n_stations = min(8, max(2, int(round(span_x / 15.0))))
        for si in range(n_stations + 1):
            frac = si / max(1, n_stations)
            sx_pos = min_x + frac * span_x
            ch_val = frac * span_x
            ch_km = int(ch_val // 1000)
            ch_m = ch_val - ch_km * 1000
            _write_line(
                out,
                "GA_GRID_DATUM",
                (sx_pos, elev_base_y - txt_h * 1.4, 0.0),
                (sx_pos, elev_base_y + span_z + txt_h * 0.8, 0.0),
            )
            _write_text(
                out,
                "GA_GRID_DATUM",
                sx_pos - txt_h * 1.2,
                elev_base_y - txt_h * 2.5,
                txt_h * 0.72,
                f"Ch.{ch_km}+{ch_m:06.2f}",
            )

        _write_dim_h(
            out,
            "GA_DIMENSIONS",
            min_x,
            max_x,
            elev_base_y + span_z,
            elev_base_y + span_z + txt_h * 2.6,
            f"OVERALL LENGTH = {span_x:.2f} m",
            txt_h * 0.9,
        )
        _write_dim_v(
            out,
            "GA_DIMENSIONS",
            elev_base_y,
            elev_base_y + span_z,
            max_x,
            max_x + txt_h * 2.8,
            f"TOTAL HEIGHT = {span_z:.2f} m",
            txt_h * 0.9,
        )
        _write_text(
            out,
            "GA_TITLE_BLOCK",
            elev_origin_x,
            elev_base_y - txt_h * 4.2,
            txt_h * 1.15,
            "1. LONGITUDINAL GENERAL ARRANGEMENT ELEVATION (SCALE 1:1 METERS)",
        )

        # 2. Plan View (X -> sheet X, Y -> sheet Y)
        plan_shift_y = plan_base_y - min_y
        for _, bx0, bx1, by0, by1, bz0, bz1 in ga_boxes:
            if bz1 >= -0.25:  # Superstructure & ground-level footprint in plan
                _write_rect_2d(
                    out,
                    "GA_PLAN",
                    bx0,
                    plan_shift_y + by0,
                    bx1,
                    plan_shift_y + by1,
                )
        # Longitudinal centerline in Plan
        mid_world_y = 0.5 * (min_y + max_y)
        _write_line(
            out,
            "GA_GRID_DATUM",
            (min_x - pad * 0.35, plan_shift_y + mid_world_y, 0.0),
            (max_x + pad * 0.35, plan_shift_y + mid_world_y, 0.0),
        )
        _write_dim_v(
            out,
            "GA_DIMENSIONS",
            plan_base_y,
            plan_base_y + span_y,
            max_x,
            max_x + txt_h * 2.8,
            f"WIDTH = {span_y:.2f} m",
            txt_h * 0.9,
        )
        _write_text(
            out,
            "GA_TITLE_BLOCK",
            min_x,
            plan_base_y - txt_h * 2.6,
            txt_h * 1.15,
            "2. STRUCTURAL GENERAL ARRANGEMENT PLAN (SCALE 1:1 METERS)",
        )

        # 3. Transverse Cross-Section View (placed to the right of Elevation: Y -> sheet X, Z -> sheet Y)
        sec_origin_x = max_x + pad * 1.8
        sec_shift_x = sec_origin_x - min_y
        mid_x_world = 0.5 * (min_x + max_x)
        slice_half = max(2.5, span_x * 0.12)
        sec_boxes = [b for b in ga_boxes if b[2] >= mid_x_world - slice_half and b[1] <= mid_x_world + slice_half] or ga_boxes
        for _, _, _, by0, by1, bz0, bz1 in sec_boxes:
            _write_rect_2d(
                out,
                "GA_CROSS_SECTION",
                sec_shift_x + by0,
                elev_datum_y + bz0,
                sec_shift_x + by1,
                elev_datum_y + bz1,
            )
        _write_line(
            out,
            "GA_GRID_DATUM",
            (sec_origin_x - txt_h * 1.5, elev_datum_y, 0.0),
            (sec_origin_x + span_y + txt_h * 1.5, elev_datum_y, 0.0),
        )
        _write_dim_h(
            out,
            "GA_DIMENSIONS",
            sec_origin_x,
            sec_origin_x + span_y,
            elev_base_y + span_z,
            elev_base_y + span_z + txt_h * 2.6,
            f"SECTION WIDTH = {span_y:.2f} m",
            txt_h * 0.9,
        )
        _write_text(
            out,
            "GA_TITLE_BLOCK",
            sec_origin_x,
            elev_base_y - txt_h * 4.2,
            txt_h * 1.15,
            "3. TYPICAL TRANSVERSE CROSS-SECTION A-A",
        )

        # 4. Engineering Sheet Border & Title Block
        sheet_x0 = min_x - pad * 0.8
        sheet_x1 = max(max_x + pad * 1.2, sec_origin_x + span_y + pad * 0.9)
        sheet_y0 = plan_base_y - pad * 1.1
        sheet_y1 = elev_base_y + span_z + pad * 0.9
        _write_rect_2d(out, "GA_SHEET_BORDER", sheet_x0, sheet_y0, sheet_x1, sheet_y1)

        tb_w = min(max(24.0, txt_h * 26.0), (sheet_x1 - sheet_x0) * 0.48)
        tb_h = max(7.0, txt_h * 6.8)
        tb_x0 = sheet_x1 - tb_w - txt_h * 0.8
        tb_y0 = sheet_y0 + txt_h * 0.8
        _write_rect_2d(out, "GA_TITLE_BLOCK", tb_x0, tb_y0, tb_x0 + tb_w, tb_y0 + tb_h)
        _write_line(out, "GA_TITLE_BLOCK", (tb_x0, tb_y0 + tb_h * 0.62, 0.0), (tb_x0 + tb_w, tb_y0 + tb_h * 0.62, 0.0))
        _write_line(out, "GA_TITLE_BLOCK", (tb_x0, tb_y0 + tb_h * 0.30, 0.0), (tb_x0 + tb_w, tb_y0 + tb_h * 0.30, 0.0))

        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        _write_text(out, "GA_TITLE_BLOCK", tb_x0 + txt_h * 0.6, tb_y0 + tb_h * 0.74, txt_h * 0.95, f"PROJECT: {project_name}")
        _write_text(
            out,
            "GA_TITLE_BLOCK",
            tb_x0 + txt_h * 0.6,
            tb_y0 + tb_h * 0.41,
            txt_h * 0.75,
            f"DWG: 3D BIM + GENERAL ARRANGEMENT (PLAN, ELEVATION, SECTION) | UNITS: METERS",
        )
        _write_text(
            out,
            "GA_TITLE_BLOCK",
            tb_x0 + txt_h * 0.6,
            tb_y0 + tb_h * 0.10,
            txt_h * 0.70,
            f"ENGINEERED BY: STRUVOCIVIL BIM | DATE: {date_str} | ENTITIES: {len(objects)}",
        )

        # 5. Embedded Bar Bending Schedule (BBS) Summary Block when reinforcement is present
        from app.services.design.bbs_and_clash import generate_bar_bending_schedule

        bbs_data = generate_bar_bending_schedule(objects)
        bbs_rows = list(bbs_data.get("rows") or [])
        if bbs_rows:
            sched_x0 = sheet_x1 + pad * 0.6
            sched_y1 = sheet_y1
            row_h = max(1.4, txt_h * 2.1)
            sched_w = max(26.0, txt_h * 34.0)
            max_show = min(len(bbs_rows), 14)
            sched_h = row_h * (max_show + 3)
            _write_rect_2d(out, "BBS_SCHEDULE", sched_x0, sched_y1 - sched_h, sched_x0 + sched_w, sched_y1)
            _write_text(
                out,
                "BBS_SCHEDULE",
                sched_x0 + txt_h * 0.6,
                sched_y1 - row_h * 0.75,
                txt_h * 0.85,
                f"BAR BENDING SCHEDULE ({bbs_data.get('code_profile_id', 'IS 456/2502')} | {bbs_data.get('total_weight_kg', 0)} KG)",
            )
            _write_text(
                out,
                "BBS_SCHEDULE",
                sched_x0 + txt_h * 0.6,
                sched_y1 - row_h * 1.75,
                txt_h * 0.65,
                "MARK | DIA | SHAPE | QTY | CUT(m) | WT(kg)",
            )
            for idx_b, row in enumerate(bbs_rows[:max_show], start=2):
                ry = sched_y1 - row_h * (idx_b + 0.75)
                line_txt = (
                    f"{row.get('bar_mark', '')} | T{row.get('bar_dia_mm', '')} | "
                    f"SC-{row.get('shape_code', '00')} | x{row.get('segment_count', 0)} | "
                    f"{row.get('cut_length_per_bar_m', 0):.2f} | {row.get('total_weight_kg', 0):.1f}"
                )
                _write_text(out, "BBS_SCHEDULE", sched_x0 + txt_h * 0.6, ry, txt_h * 0.62, line_txt)

    out.extend(["0", "ENDSEC", "0", "EOF"])
    return ("\n".join(out) + "\n").encode("ascii", errors="replace")
