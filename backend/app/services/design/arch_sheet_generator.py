"""Associative Architecture 2D Drawing Sheet, SVG, AC1015 DXF & Schedule Generator.

Produces ``Studio2DViewPayload``-compatible 2D views (Floor Plans per storey,
Building Section, Cardinal Elevations N/S/E/W), clean standalone ``<svg>``
drawings, layered AC1015 DXF bytes via ``ezdxf``, and ``StudioSchedulePayload``
tables (Room, Door, Window, Wall Assembly) directly from an ``ArchSpatialModel``.
"""

from __future__ import annotations

from html import escape
import io
import math
from typing import Any, Literal

import ezdxf

from app.services.design.arch_spatial_engine import (
    ArchSpatialModel,
    OpeningScheduleItem,
    RoomZoneSpec,
    WallSegmentSpec,
)


def _svg_header(min_x: float, min_y: float, max_x: float, max_y: float, pad: float = 2.0) -> tuple[str, float, float, float, float]:
    vx0 = min_x - pad
    vy0 = -(max_y + pad)  # Flip Y for upright architectural Y-up coordinates
    vw = max(4.0, (max_x - min_x) + 2.0 * pad)
    vh = max(4.0, (max_y - min_y) + 2.0 * pad)
    hdr = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{vx0:.3f} {vy0:.3f} {vw:.3f} {vh:.3f}" '
        f'width="100%" height="100%" style="background:#0b1120">'
    )
    return hdr, vx0, vy0, vw, vh


def _sy(y: float) -> float:
    """Convert architectural Y-up (meters) to SVG Y-down coordinate."""
    return -y


def _render_layers_to_svg(
    layers: list[dict[str, Any]],
    bounds: list[float],
    title: str,
) -> str:
    min_x, min_y, max_x, max_y = bounds
    span = max(max_x - min_x, max_y - min_y, 8.0)
    pad = max(2.2, span * 0.12)
    hdr, vx0, vy0, vw, vh = _svg_header(min_x, min_y, max_x, max_y, pad=pad)
    parts: list[str] = [
        hdr,
        f'<rect x="{vx0:.3f}" y="{vy0:.3f}" width="{vw:.3f}" height="{vh:.3f}" fill="#0b1120" />',
        f'<text x="{vx0 + pad * 0.25:.3f}" y="{vy0 + pad * 0.42:.3f}" fill="#e2e8f0" '
        f'font-family="monospace" font-size="{max(0.32, span * 0.024):.3f}" font-weight="bold">{escape(title)}</text>',
    ]

    for layer in layers:
        color = str(layer.get("color") or "#cbd5e1")
        lid = escape(str(layer.get("id") or "layer"))
        parts.append(f'<g id="{lid}">')
        for prim in layer.get("primitives") or []:
            ptype = prim.get("type")
            stroke = str(prim.get("color") or color)
            sw = float(prim.get("stroke_width", max(0.03, span * 0.0025)))
            dash = ' stroke-dasharray="0.25 0.18"' if prim.get("dashed") else ""
            if ptype == "rect":
                x = float(prim["x"])
                y = float(prim["y"])
                w = float(prim["width"])
                h = float(prim["height"])
                fill = str(prim.get("fill") or "none")
                parts.append(
                    f'<rect x="{x:.4f}" y="{_sy(y + h):.4f}" width="{w:.4f}" height="{h:.4f}" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="{sw:.4f}"{dash} />'
                )
            elif ptype == "polyline":
                pts = prim.get("points") or []
                if len(pts) >= 2:
                    p_str = " ".join(f"{float(p[0]):.4f},{_sy(float(p[1])):.4f}" for p in pts)
                    fill = str(prim.get("fill") or "none")
                    parts.append(
                        f'<polyline points="{p_str}" fill="{fill}" stroke="{stroke}" '
                        f'stroke-width="{sw:.4f}"{dash} />'
                    )
            elif ptype == "polygon":
                pts = prim.get("points") or []
                if len(pts) >= 3:
                    p_str = " ".join(f"{float(p[0]):.4f},{_sy(float(p[1])):.4f}" for p in pts)
                    fill = str(prim.get("fill") or "none")
                    parts.append(
                        f'<polygon points="{p_str}" fill="{fill}" stroke="{stroke}" '
                        f'stroke-width="{sw:.4f}"{dash} />'
                    )
            elif ptype == "circle":
                cx = float(prim["cx"])
                cy = float(prim["cy"])
                r = float(prim["r"])
                fill = str(prim.get("fill") or "none")
                parts.append(
                    f'<circle cx="{cx:.4f}" cy="{_sy(cy):.4f}" r="{r:.4f}" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="{sw:.4f}" />'
                )
            elif ptype == "text":
                x = float(prim["x"])
                y = float(prim["y"])
                fs = float(prim.get("font_size", max(0.24, span * 0.016)))
                txt = escape(str(prim.get("text") or ""))
                anchor = str(prim.get("anchor") or "middle")
                parts.append(
                    f'<text x="{x:.4f}" y="{_sy(y):.4f}" fill="{stroke}" '
                    f'font-family="monospace" font-size="{fs:.4f}" text-anchor="{anchor}">{txt}</text>'
                )
            elif ptype == "dimension":
                x1, y1 = float(prim["x1"]), float(prim["y1"])
                x2, y2 = float(prim["x2"]), float(prim["y2"])
                lbl = escape(str(prim.get("label") or ""))
                mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
                fs = float(prim.get("font_size", max(0.24, span * 0.015)))
                parts.append(
                    f'<line x1="{x1:.4f}" y1="{_sy(y1):.4f}" x2="{x2:.4f}" y2="{_sy(y2):.4f}" '
                    f'stroke="{stroke}" stroke-width="{sw:.4f}" />'
                )
                parts.append(
                    f'<text x="{mx:.4f}" y="{_sy(my + fs * 0.5):.4f}" fill="{stroke}" '
                    f'font-family="monospace" font-size="{fs:.4f}" text-anchor="middle">{lbl}</text>'
                )
        parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


def _wall_rect_poly(w: WallSegmentSpec) -> list[list[float]]:
    x0, y0 = w.start_xy
    x1, y1 = w.end_xy
    dx, dy = x1 - x0, y1 - y0
    L = max(1e-6, math.hypot(dx, dy))
    nx, ny = -dy / L * (0.5 * w.thickness_m), dx / L * (0.5 * w.thickness_m)
    return [
        [round(x0 - nx, 4), round(y0 - ny, 4)],
        [round(x1 - nx, 4), round(y1 - ny, 4)],
        [round(x1 + nx, 4), round(y1 + ny, 4)],
        [round(x0 + nx, 4), round(y0 + ny, 4)],
    ]


def build_floor_plan_view(spatial: ArchSpatialModel, storey_index: int = 0) -> dict[str, Any]:
    """Generate an associative 2D Floor Plan ``Studio2DViewPayload`` dict for one storey."""
    if storey_index < 0 or storey_index >= len(spatial.storeys):
        raise IndexError(f"storey_index {storey_index} out of range [0, {len(spatial.storeys) - 1}].")
    st = spatial.storeys[storey_index]
    spec = spatial.spec
    W, D = spec.building_width_m, spec.building_depth_m
    hw, hd = 0.5 * W, 0.5 * D
    bounds = [-hw, -hd, hw, hd]

    rooms_prims: list[dict[str, Any]] = []
    label_prims: list[dict[str, Any]] = []
    for rm in st.rooms:
        fill = "rgba(56,189,248,0.08)" if rm.zone_type == "corridor" else "rgba(148,163,184,0.06)"
        if rm.zone_type in ("core_stair", "core_elevator"):
            fill = "rgba(251,191,36,0.10)"
        rooms_prims.append({
            "type": "rect",
            "x": rm.x_min_m,
            "y": rm.y_min_m,
            "width": round(rm.x_max_m - rm.x_min_m, 4),
            "height": round(rm.y_max_m - rm.y_min_m, 4),
            "fill": fill,
            "stroke_width": 0.02,
        })
        cx = round(0.5 * (rm.x_min_m + rm.x_max_m), 4)
        cy = round(0.5 * (rm.y_min_m + rm.y_max_m), 4)
        label_prims.append({"type": "text", "x": cx, "y": cy + 0.25, "text": rm.name, "font_size": 0.28})
        label_prims.append({"type": "text", "x": cx, "y": cy - 0.25, "text": f"{rm.area_m2:.1f} m2", "font_size": 0.24})

    ext_wall_prims: list[dict[str, Any]] = []
    int_wall_prims: list[dict[str, Any]] = []
    cw_prims: list[dict[str, Any]] = []
    wall_by_id: dict[str, WallSegmentSpec] = {}
    for w in spatial.walls:
        if w.storey_index != storey_index:
            continue
        wall_by_id[w.wall_id] = w
        poly = _wall_rect_poly(w)
        if w.is_curtain_wall:
            cw_prims.append({"type": "polygon", "points": poly, "fill": "rgba(56,189,248,0.28)", "stroke_width": 0.05})
        elif w.is_exterior:
            ext_wall_prims.append({"type": "polygon", "points": poly, "fill": "#475569", "stroke_width": 0.05})
        else:
            int_wall_prims.append({"type": "polygon", "points": poly, "fill": "#64748b", "stroke_width": 0.035})

    door_prims: list[dict[str, Any]] = []
    win_prims: list[dict[str, Any]] = []
    for op in spatial.openings:
        if op.storey_index != storey_index:
            continue
        host = wall_by_id.get(op.host_wall_id)
        if host is None:
            continue
        x0, y0 = host.start_xy
        x1, y1 = host.end_xy
        dx, dy = x1 - x0, y1 - y0
        L = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux
        wcx = 0.5 * (x0 + x1) + op.offset_m * ux
        wcy = 0.5 * (y0 + y1) + op.offset_m * uy
        half = 0.5 * op.width_m
        p_a = [round(wcx - half * ux, 4), round(wcy - half * uy, 4)]
        p_b = [round(wcx + half * ux, 4), round(wcy + half * uy, 4)]
        if op.kind == "door":
            # Door leaf + swing arc approximation
            leaf_tip = [round(p_a[0] + op.width_m * nx, 4), round(p_a[1] + op.width_m * ny, 4)]
            door_prims.append({"type": "polyline", "points": [p_a, leaf_tip], "stroke_width": 0.04})
            arc_pts = [
                [
                    round(p_a[0] + op.width_m * (math.cos(a) * ux + math.sin(a) * nx), 4),
                    round(p_a[1] + op.width_m * (math.cos(a) * uy + math.sin(a) * ny), 4),
                ]
                for a in [0.0, math.pi / 6.0, math.pi / 3.0, math.pi / 2.0]
            ]
            door_prims.append({"type": "polyline", "points": arc_pts, "stroke_width": 0.025, "dashed": True})
        else:
            off_n = 0.04
            win_prims.append({
                "type": "polyline",
                "points": [
                    [round(p_a[0] + off_n * nx, 4), round(p_a[1] + off_n * ny, 4)],
                    [round(p_b[0] + off_n * nx, 4), round(p_b[1] + off_n * ny, 4)],
                ],
                "stroke_width": 0.04,
            })
            win_prims.append({
                "type": "polyline",
                "points": [
                    [round(p_a[0] - off_n * nx, 4), round(p_a[1] - off_n * ny, 4)],
                    [round(p_b[0] - off_n * nx, 4), round(p_b[1] - off_n * ny, 4)],
                ],
                "stroke_width": 0.04,
            })

    dim_prims: list[dict[str, Any]] = [
        {"type": "dimension", "x1": -hw, "y1": -hd - 1.2, "x2": hw, "y2": -hd - 1.2, "label": f"{W:.2f} m"},
        {"type": "dimension", "x1": hw + 1.2, "y1": -hd, "x2": hw + 1.2, "y2": hd, "label": f"{D:.2f} m"},
    ]
    grid_prims: list[dict[str, Any]] = [
        {"type": "polyline", "points": [[-hw - 0.8, 0.0], [hw + 0.8, 0.0]], "dashed": True, "stroke_width": 0.02},
        {"type": "polyline", "points": [[0.0, -hd - 0.8], [0.0, hd + 0.8]], "dashed": True, "stroke_width": 0.02},
    ]

    layers = [
        {"id": "A-AREA-IDEN", "label": "Room Zones", "color": "#94a3b8", "primitives": rooms_prims + label_prims},
        {"id": "A-GRID", "label": "Structural & Center Grids", "color": "#475569", "primitives": grid_prims},
        {"id": "A-WALL", "label": "Exterior Masonry Walls", "color": "#e2e8f0", "primitives": ext_wall_prims},
        {"id": "A-WALL-INTR", "label": "Interior Partitions", "color": "#cbd5e1", "primitives": int_wall_prims},
        {"id": "A-GLAZ", "label": "Curtain Walls & Windows", "color": "#38bdf8", "primitives": cw_prims + win_prims},
        {"id": "A-DOOR", "label": "Doors & Swings", "color": "#f59e0b", "primitives": door_prims},
        {"id": "A-DIMS", "label": "Dimensions", "color": "#fb7185", "primitives": dim_prims},
    ]
    title = f"Floor Plan — {st.name} (RL +{st.elevation_m:.2f} m)"
    svg = _render_layers_to_svg(layers, bounds, title)

    return {
        "view_id": f"arch_plan_s{storey_index}",
        "studio_id": "architecture",
        "kind": "plan",
        "title": title,
        "units": "m",
        "coord_system": "y_up",
        "bounds": bounds,
        "svg": svg,
        "layers": layers,
        "graph": None,
        "series": None,
        "scalar_grid": None,
    }


def build_section_view(spatial: ArchSpatialModel) -> dict[str, Any]:
    """Generate a longitudinal Building Section ``Studio2DViewPayload`` dict."""
    spec = spatial.spec
    W = spec.building_width_m
    hw = 0.5 * W
    total_h = spec.num_storeys * spec.floor_to_floor_m
    roof_h = 0.25 if spec.roof_type == "flat" else min(3.5, 0.5 * spec.building_depth_m * math.tan(math.radians(max(5.0, spec.roof_pitch_deg))))
    bounds = [-hw, -0.5, hw, total_h + roof_h]

    slab_prims: list[dict[str, Any]] = []
    wall_prims: list[dict[str, Any]] = []
    datum_prims: list[dict[str, Any]] = [
        {"type": "polyline", "points": [[-hw - 2.0, 0.0], [hw + 2.0, 0.0]], "stroke_width": 0.04},
        {"type": "text", "x": -hw - 1.2, "y": 0.25, "text": "NGL +0.00m", "font_size": 0.26, "anchor": "start"},
    ]

    for st in spatial.storeys:
        z0 = st.elevation_m
        slab_prims.append({
            "type": "rect",
            "x": -hw,
            "y": z0,
            "width": W,
            "height": st.slab_thickness_m,
            "fill": "#64748b",
            "stroke_width": 0.04,
        })
        wall_prims.append({
            "type": "rect",
            "x": -hw,
            "y": z0 + st.slab_thickness_m,
            "width": spec.wall_assembly.thickness_m,
            "height": st.clear_height_m,
            "fill": "#cbd5e1",
            "stroke_width": 0.04,
        })
        wall_prims.append({
            "type": "rect",
            "x": hw - spec.wall_assembly.thickness_m,
            "y": z0 + st.slab_thickness_m,
            "width": spec.wall_assembly.thickness_m,
            "height": st.clear_height_m,
            "fill": "#cbd5e1",
            "stroke_width": 0.04,
        })
        datum_prims.append({
            "type": "polyline",
            "points": [[-hw - 1.5, z0], [hw + 1.5, z0]],
            "dashed": True,
            "stroke_width": 0.02,
        })
        datum_prims.append({
            "type": "text",
            "x": hw + 1.4,
            "y": z0 + 0.2,
            "text": f"{st.name} +{z0:.2f}m",
            "font_size": 0.24,
            "anchor": "end",
        })

    # Roof silhouette
    roof_prims: list[dict[str, Any]] = []
    if spec.roof_type == "flat":
        roof_prims.append({
            "type": "rect",
            "x": -hw - 0.2,
            "y": total_h,
            "width": W + 0.4,
            "height": 0.22,
            "fill": "#94a3b8",
            "stroke_width": 0.04,
        })
    else:
        roof_prims.append({
            "type": "polygon",
            "points": [[-hw - 0.4, total_h], [0.0, total_h + roof_h], [hw + 0.4, total_h]],
            "fill": "rgba(148,163,184,0.35)",
            "stroke_width": 0.05,
        })

    dim_prims: list[dict[str, Any]] = [
        {"type": "dimension", "x1": -hw - 1.0, "y1": 0.0, "x2": -hw - 1.0, "y2": total_h, "label": f"H={total_h:.2f}m"},
        {"type": "dimension", "x1": -hw, "y1": -0.35, "x2": hw, "y2": -0.35, "label": f"W={W:.2f}m"},
    ]

    layers = [
        {"id": "A-SECT-SLAB", "label": "Floor Slabs", "color": "#94a3b8", "primitives": slab_prims},
        {"id": "A-SECT-WALL", "label": "Cut Walls & Cores", "color": "#e2e8f0", "primitives": wall_prims},
        {"id": "A-ROOF", "label": "Roof Profile", "color": "#38bdf8", "primitives": roof_prims},
        {"id": "A-GRID", "label": "Floor Level Datums", "color": "#64748b", "primitives": datum_prims},
        {"id": "A-DIMS", "label": "Section Dimensions", "color": "#fb7185", "primitives": dim_prims},
    ]
    title = f"Longitudinal Building Section A-A ({spec.num_storeys} Storeys)"
    svg = _render_layers_to_svg(layers, bounds, title)

    return {
        "view_id": "arch_section_aa",
        "studio_id": "architecture",
        "kind": "section",
        "title": title,
        "units": "m",
        "coord_system": "y_up",
        "bounds": bounds,
        "svg": svg,
        "layers": layers,
        "graph": None,
        "series": None,
        "scalar_grid": None,
    }


def build_elevation_view(
    spatial: ArchSpatialModel,
    cardinal: Literal["N", "S", "E", "W"] = "S",
) -> dict[str, Any]:
    """Generate a Cardinal Elevation ``Studio2DViewPayload`` dict (N, S, E, or W)."""
    spec = spatial.spec
    span = spec.building_width_m if cardinal in ("N", "S") else spec.building_depth_m
    hs = 0.5 * span
    total_h = spec.num_storeys * spec.floor_to_floor_m
    roof_h = 0.25 if spec.roof_type == "flat" else min(3.5, 0.5 * span * math.tan(math.radians(max(5.0, spec.roof_pitch_deg))))
    bounds = [-hs, 0.0, hs, total_h + roof_h]

    is_cw = cardinal in spec.curtain_wall_facades
    facade_prims: list[dict[str, Any]] = [
        {
            "type": "rect",
            "x": -hs,
            "y": 0.0,
            "width": span,
            "height": total_h,
            "fill": "rgba(56,189,248,0.18)" if is_cw else "rgba(226,232,240,0.08)",
            "stroke_width": 0.05,
        }
    ]
    glazing_prims: list[dict[str, Any]] = []
    door_prims: list[dict[str, Any]] = []
    datum_prims: list[dict[str, Any]] = []

    for st in spatial.storeys:
        z0 = st.elevation_m
        datum_prims.append({
            "type": "polyline",
            "points": [[-hs - 1.2, z0], [hs + 1.2, z0]],
            "dashed": True,
            "stroke_width": 0.02,
        })
        if is_cw:
            # Draw 1.5m curtain-wall mullion & transom lines
            n_mull = max(2, int(round(span / 1.5)))
            for mi in range(1, n_mull):
                mx = -hs + span * (mi / n_mull)
                glazing_prims.append({
                    "type": "polyline",
                    "points": [[mx, z0], [mx, z0 + st.floor_to_floor_m]],
                    "stroke_width": 0.025,
                })
            for tz in (1.2, 2.4):
                if tz < st.floor_to_floor_m:
                    glazing_prims.append({
                        "type": "polyline",
                        "points": [[-hs, z0 + tz], [hs, z0 + tz]],
                        "stroke_width": 0.025,
                    })

    # Openings on this facade
    wall_by_id = {w.wall_id: w for w in spatial.walls}
    for op in spatial.openings:
        if op.facade_cardinal != cardinal:
            continue
        st = spatial.storeys[op.storey_index]
        z_bot = st.elevation_m + st.slab_thickness_m + op.sill_height_m
        x_pos = op.offset_m
        if cardinal in ("N", "W"):
            x_pos = -op.offset_m
        rect = {
            "type": "rect",
            "x": round(x_pos - 0.5 * op.width_m, 4),
            "y": round(z_bot, 4),
            "width": round(op.width_m, 4),
            "height": round(op.height_m, 4),
            "fill": "rgba(56,189,248,0.35)" if op.kind == "window" else "rgba(245,158,11,0.35)",
            "stroke_width": 0.035,
        }
        if op.kind == "door":
            door_prims.append(rect)
        else:
            glazing_prims.append(rect)

    # Roof cap
    if spec.roof_type != "flat":
        facade_prims.append({
            "type": "polygon",
            "points": [[-hs - 0.3, total_h], [0.0, total_h + roof_h], [hs + 0.3, total_h]],
            "fill": "rgba(148,163,184,0.30)",
            "stroke_width": 0.05,
        })

    dim_prims = [
        {"type": "dimension", "x1": hs + 0.9, "y1": 0.0, "x2": hs + 0.9, "y2": total_h, "label": f"{total_h:.2f}m"},
        {"type": "dimension", "x1": -hs, "y1": -0.6, "x2": hs, "y2": -0.6, "label": f"{span:.2f}m"},
    ]
    _ = wall_by_id
    layers = [
        {"id": "A-ELEV-WALL", "label": "Facade Massing", "color": "#e2e8f0", "primitives": facade_prims},
        {"id": "A-GLAZ", "label": "Glazing & Mullions", "color": "#38bdf8", "primitives": glazing_prims},
        {"id": "A-DOOR", "label": "Doors", "color": "#f59e0b", "primitives": door_prims},
        {"id": "A-GRID", "label": "Storey Datums", "color": "#64748b", "primitives": datum_prims},
        {"id": "A-DIMS", "label": "Elevation Dimensions", "color": "#fb7185", "primitives": dim_prims},
    ]
    dir_names = {"N": "North", "S": "South", "E": "East", "W": "West"}
    title = f"{dir_names[cardinal]} Elevation ({cardinal})"
    svg = _render_layers_to_svg(layers, bounds, title)

    return {
        "view_id": f"arch_elev_{cardinal.lower()}",
        "studio_id": "architecture",
        "kind": "elevation",
        "title": title,
        "units": "m",
        "coord_system": "y_up",
        "bounds": bounds,
        "svg": svg,
        "layers": layers,
        "graph": None,
        "series": None,
        "scalar_grid": None,
    }


def export_arch_sheets_dxf(
    spatial: ArchSpatialModel,
    views: list[dict[str, Any]] | None = None,
) -> bytes:
    """Export architectural plans, section, and elevations to layered AC1015 DXF bytes."""
    sheet_views = views or [
        build_floor_plan_view(spatial, 0),
        build_section_view(spatial),
        build_elevation_view(spatial, "S"),
    ]
    doc = ezdxf.new("R2000")  # AC1015
    doc.header["$INSUNITS"] = 6  # Meters
    msp = doc.modelspace()

    from app.services.design.arch_dxf_blocks import (
        add_arch_dimension,
        build_door_block,
        build_window_block,
        ensure_arch_dimstyle,
        ensure_iso_13567_layers,
        insert_north_arrow,
    )

    ensure_iso_13567_layers(doc)
    ensure_arch_dimstyle(doc, unit_scale=1000.0)
    build_door_block(doc)
    build_window_block(doc)

    layer_aci: dict[str, int] = {
        "A-WALL": 7,
        "A-WALL-INTR": 8,
        "A-GLAZ": 4,
        "A-DOOR": 2,
        "A-AREA-IDEN": 9,
        "A-GRID": 8,
        "A-DIMS": 1,
        "A-ROOF": 3,
        "A-SECT-SLAB": 7,
        "A-SECT-WALL": 7,
        "A-ELEV-WALL": 7,
        "A-TTLB": 7,
    }
    for lyr, aci in layer_aci.items():
        if lyr not in doc.layers:
            doc.layers.add(lyr, color=aci)

    cursor_y = 0.0
    for v_idx, view in enumerate(sheet_views):
        b = view["bounds"]
        vw = max(4.0, b[2] - b[0])
        vh = max(4.0, b[3] - b[1])
        ox = -b[0]
        oy = cursor_y - b[1]

        msp.add_text(
            str(view["title"]),
            height=0.45,
            dxfattribs={"layer": "A-TTLB", "insert": (0.0, cursor_y + vh + 0.9)},
        )
        if v_idx == 0:
            insert_north_arrow(msp, doc, position=(vw + 1.5, cursor_y + vh - 0.8), scale=1.0)
        for layer in view.get("layers") or []:
            lid = str(layer.get("id") or "0")[:31]
            if lid not in doc.layers:
                doc.layers.add(lid, color=layer_aci.get(lid, 7))
            for prim in layer.get("primitives") or []:
                ptype = prim.get("type")
                if ptype == "rect":
                    x, y = float(prim["x"]) + ox, float(prim["y"]) + oy
                    w, h = float(prim["width"]), float(prim["height"])
                    msp.add_lwpolyline(
                        [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                        close=True,
                        dxfattribs={"layer": lid},
                    )
                elif ptype == "polygon":
                    pts = [(float(p[0]) + ox, float(p[1]) + oy) for p in (prim.get("points") or [])]
                    if len(pts) >= 3:
                        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": lid})
                elif ptype == "polyline":
                    pts = [(float(p[0]) + ox, float(p[1]) + oy) for p in (prim.get("points") or [])]
                    if len(pts) >= 2:
                        msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": lid})
                elif ptype == "circle":
                    msp.add_circle(
                        (float(prim["cx"]) + ox, float(prim["cy"]) + oy),
                        float(prim["r"]),
                        dxfattribs={"layer": lid},
                    )
                elif ptype == "text":
                    msp.add_text(
                        str(prim.get("text") or ""),
                        height=max(0.18, float(prim.get("font_size", 0.25))),
                        dxfattribs={"layer": lid, "insert": (float(prim["x"]) + ox, float(prim["y"]) + oy)},
                    )
                elif ptype == "dimension":
                    p1 = (float(prim["x1"]) + ox, float(prim["y1"]) + oy)
                    p2 = (float(prim["x2"]) + ox, float(prim["y2"]) + oy)
                    msp.add_line(p1, p2, dxfattribs={"layer": lid})
                    msp.add_text(
                        str(prim.get("label") or ""),
                        height=0.25,
                        dxfattribs={"layer": lid, "insert": (0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]) + 0.15)},
                    )
        cursor_y += vh + 6.0

    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("ascii", errors="replace")


def _group_opening_summary_rows(
    openings: list[OpeningScheduleItem],
    kind: Literal["door", "window"],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, float, float], dict[str, Any]] = {}
    for op in openings:
        if op.kind != kind:
            continue
        mark = str(getattr(op, "tag", "") or op.opening_id or op.variant_id)
        w = round(float(op.width_m), 2)
        h = round(float(op.height_m), 2)
        key = (mark, w, h)
        if key not in grouped:
            grouped[key] = {
                "mark": mark,
                "variant": op.variant_id,
                "width_m": w,
                "height_m": h,
                "count": 0,
                "opening_ids": [],
                "label": f"{mark}×0",
            }
        grouped[key]["count"] += 1
        grouped[key]["opening_ids"].append(op.opening_id)
        grouped[key]["label"] = f"{mark}×{grouped[key]['count']}"
    return sorted(grouped.values(), key=lambda r: (r["mark"], r["width_m"], r["height_m"]))


def generate_arch_door_summary_schedule(spatial: ArchSpatialModel) -> dict[str, Any]:
    """Build grouped Door Type Summary Schedule (e.g. D01×2, D02×1)."""
    summary_rows = _group_opening_summary_rows(list(spatial.openings), "door")
    return {
        "schedule_id": "arch_door_summary_schedule",
        "studio_id": "architecture",
        "title": "Door Type Summary Schedule",
        "columns": [
            {"key": "mark", "label": "Mark"},
            {"key": "variant", "label": "Assembly"},
            {"key": "width_m", "label": "Width", "unit": "m", "numeric": True},
            {"key": "height_m", "label": "Height", "unit": "m", "numeric": True},
            {"key": "count", "label": "Qty", "numeric": True},
            {"key": "label", "label": "Summary"},
        ],
        "rows": summary_rows,
    }


def generate_arch_schedules(spatial: ArchSpatialModel) -> list[dict[str, Any]]:
    """Build Room, Door, Window, and Wall Assembly ``StudioSchedulePayload`` dicts."""
    room_rows: list[dict[str, Any]] = []
    seen_room_keys: set[tuple[Any, ...]] = set()
    for rm in spatial.rooms:
        rm_key = (
            rm.storey_index,
            round(rm.x_min_m, 3),
            round(rm.y_min_m, 3),
            round(rm.x_max_m, 3),
            round(rm.y_max_m, 3),
            rm.name.strip().lower(),
        )
        if rm_key in seen_room_keys:
            continue
        seen_room_keys.add(rm_key)
        occ = round(rm.area_m2 / rm.occupancy_load_factor_m2_per_person, 1) if rm.occupancy_load_factor_m2_per_person > 0 else 0.0
        room_rows.append({
            "component_id": rm.room_id,
            "room_id": rm.room_id,
            "name": rm.name,
            "zone_type": rm.zone_type,
            "storey": rm.storey_index + 1,
            "area_m2": round(rm.area_m2, 2),
            "clear_height_m": round(rm.clear_height_m, 2),
            "occupant_load": occ,
        })

    door_rows: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    openings_by_wall: dict[str, list[OpeningScheduleItem]] = {}
    for op in spatial.openings:
        openings_by_wall.setdefault(op.host_wall_id, []).append(op)
        if op.kind == "door":
            door_rows.append({
                "component_id": op.opening_id,
                "door_id": op.opening_id,
                "variant": op.variant_id,
                "storey": op.storey_index + 1,
                "room": op.room_name or "-",
                "width_m": round(op.width_m, 2),
                "height_m": round(op.height_m, 2),
                "fire_rating_min": op.fire_rating_min,
                "accessible": op.accessible,
                "host_wall_id": op.host_wall_id,
            })
        else:
            window_rows.append({
                "component_id": op.opening_id,
                "window_id": op.opening_id,
                "variant": op.variant_id,
                "storey": op.storey_index + 1,
                "facade": op.facade_cardinal,
                "width_m": round(op.width_m, 2),
                "height_m": round(op.height_m, 2),
                "sill_m": round(op.sill_height_m, 2),
                "area_m2": round(op.width_m * op.height_m, 2),
                "u_value_w_m2k": round(op.u_value_w_m2k, 2),
                "shgc": round(op.shgc, 2),
            })

    door_summary_rows = _group_opening_summary_rows(list(spatial.openings), "door")
    window_summary_rows = _group_opening_summary_rows(list(spatial.openings), "window")

    ext_u = round(spatial.spec.wall_assembly.u_value_w_m2k(), 3)
    wall_rows: list[dict[str, Any]] = []
    for w in spatial.walls:
        gross = w.length_m * w.height_m
        deduct = sum(op.width_m * op.height_m for op in openings_by_wall.get(w.wall_id, []))
        net = max(0.05, gross - deduct)
        wall_rows.append({
            "component_id": w.wall_id,
            "wall_id": w.wall_id,
            "assembly_id": w.assembly_id,
            "storey": w.storey_index + 1,
            "facade": w.facade_cardinal,
            "length_m": round(w.length_m, 2),
            "thickness_mm": round(w.thickness_m * 1000.0, 0),
            "gross_area_m2": round(gross, 2),
            "net_area_m2": round(net, 2),
            "u_value_w_m2k": spatial.spec.glazing_u_value_w_m2k if w.is_curtain_wall else (ext_u if w.is_exterior else 1.85),
        })

    return [
        {
            "schedule_id": "arch_room_schedule",
            "studio_id": "architecture",
            "title": "Room & Zone Area Schedule",
            "columns": [
                {"key": "room_id", "label": "Room ID"},
                {"key": "name", "label": "Room Name"},
                {"key": "zone_type", "label": "Zone"},
                {"key": "storey", "label": "Level", "numeric": True},
                {"key": "area_m2", "label": "Area", "unit": "m2", "numeric": True},
                {"key": "clear_height_m", "label": "Clear H", "unit": "m", "numeric": True},
                {"key": "occupant_load", "label": "Occupants", "numeric": True},
            ],
            "rows": room_rows,
        },
        {
            "schedule_id": "arch_door_schedule",
            "studio_id": "architecture",
            "title": "Door Schedule",
            "columns": [
                {"key": "door_id", "label": "Door ID"},
                {"key": "variant", "label": "Assembly"},
                {"key": "storey", "label": "Level", "numeric": True},
                {"key": "room", "label": "Room"},
                {"key": "width_m", "label": "Width", "unit": "m", "numeric": True},
                {"key": "height_m", "label": "Height", "unit": "m", "numeric": True},
                {"key": "fire_rating_min", "label": "Fire Rating", "unit": "min", "numeric": True},
                {"key": "accessible", "label": "ADA"},
            ],
            "rows": door_rows,
            "summary_rows": door_summary_rows,
        },
        {
            "schedule_id": "arch_window_schedule",
            "studio_id": "architecture",
            "title": "Window & Glazing Schedule",
            "columns": [
                {"key": "window_id", "label": "Window ID"},
                {"key": "variant", "label": "Type"},
                {"key": "storey", "label": "Level", "numeric": True},
                {"key": "facade", "label": "Facade"},
                {"key": "width_m", "label": "Width", "unit": "m", "numeric": True},
                {"key": "height_m", "label": "Height", "unit": "m", "numeric": True},
                {"key": "sill_m", "label": "Sill", "unit": "m", "numeric": True},
                {"key": "area_m2", "label": "Area", "unit": "m2", "numeric": True},
                {"key": "u_value_w_m2k", "label": "U-Value", "unit": "W/m2K", "numeric": True},
                {"key": "shgc", "label": "SHGC", "numeric": True},
            ],
            "rows": window_rows,
            "summary_rows": window_summary_rows,
        },
        {
            "schedule_id": "arch_wall_assembly_schedule",
            "studio_id": "architecture",
            "title": "Wall & Facade Assembly Schedule",
            "columns": [
                {"key": "wall_id", "label": "Wall ID"},
                {"key": "assembly_id", "label": "Assembly"},
                {"key": "storey", "label": "Level", "numeric": True},
                {"key": "facade", "label": "Facade"},
                {"key": "length_m", "label": "Length", "unit": "m", "numeric": True},
                {"key": "thickness_mm", "label": "Thk", "unit": "mm", "numeric": True},
                {"key": "gross_area_m2", "label": "Gross Area", "unit": "m2", "numeric": True},
                {"key": "net_area_m2", "label": "Net Area", "unit": "m2", "numeric": True},
                {"key": "u_value_w_m2k", "label": "U-Value", "unit": "W/m2K", "numeric": True},
            ],
            "rows": wall_rows,
        },
    ]


def generate_arch_drawing_set(
    model: ArchSpatialModel | dict[str, Any],
    *,
    include_dxf: bool = True,
    all_storeys: bool = True,
) -> dict[str, Any]:
    """Generate full architectural 2D views (plans, section, 4 cardinal elevations), DXF & schedules."""
    spatial = model if isinstance(model, ArchSpatialModel) else ArchSpatialModel.model_validate(model)
    views: list[dict[str, Any]] = []
    if all_storeys:
        for st in spatial.storeys:
            views.append(build_floor_plan_view(spatial, st.storey_index))
    else:
        views.append(build_floor_plan_view(spatial, 0))
    views.append(build_section_view(spatial))
    for card in ("S", "N", "E", "W"):
        views.append(build_elevation_view(spatial, card))  # type: ignore[arg-type]

    schedules = generate_arch_schedules(spatial)
    dxf_bytes = export_arch_sheets_dxf(spatial, views) if include_dxf else b""
    return {
        "studio_id": "architecture",
        "views_2d": views,
        "schedules": schedules,
        "arch_door_summary_schedule": generate_arch_door_summary_schedule(spatial),
        "dxf_bytes": dxf_bytes,
    }


def arch_spatial_to_cad_document(
    model: ArchSpatialModel | dict[str, Any],
    *,
    readiness_state: str = "PRELIMINARY",
    suitability_code: str = "S0",
    cde_state: str = "WIP",
    project_name: str | None = None,
) -> Any:
    """Convert an ``ArchSpatialModel`` into a ``CadDocumentV1`` for ISO sheet publishing & CAD sync."""
    from app.services.cad_kernel.models import (
        CadDocumentV1,
        CadSheetSpec,
        DetailCallout2D,
        Opening2D,
        RoomZone2D,
        SectionCutMarker2D,
        Wall2D,
    )

    spatial = model if isinstance(model, ArchSpatialModel) else ArchSpatialModel.model_validate(model)
    safe_readiness = readiness_state if readiness_state != "PROFESSIONALLY_APPROVED" else "COMPUTATIONALLY_VERIFIED"
    proj_title = project_name or spatial.spec.project_name

    walls_2d: list[Wall2D] = []
    for w in spatial.walls:
        if w.storey_index != 0:
            continue
        walls_2d.append(
            Wall2D(
                entity_id=w.wall_id,
                layer="A-WALL" if w.is_exterior else "A-WALL-INTR",
                start=(float(w.start_xy[0]), float(w.start_xy[1])),
                end=(float(w.end_xy[0]), float(w.end_xy[1])),
                thickness_m=float(w.thickness_m),
                height_m=float(w.height_m),
                storey_index=int(w.storey_index),
                is_exterior=bool(w.is_exterior),
                assembly_id=w.assembly_id,
            )
        )

    wall_ids_0 = {w.entity_id for w in walls_2d}
    openings_2d: list[Opening2D] = []
    for op in spatial.openings:
        if op.host_wall_id not in wall_ids_0:
            continue
        openings_2d.append(
            Opening2D(
                entity_id=op.opening_id,
                layer="A-DOOR" if op.kind == "door" else "A-GLAZ",
                opening_kind="door" if op.kind == "door" else "window",
                host_wall_id=op.host_wall_id,
                offset_m=float(op.offset_m),
                width_m=float(op.width_m),
                height_m=float(op.height_m),
                sill_height_m=float(op.sill_height_m),
                accessible=bool(op.accessible),
                tag=op.opening_id.upper(),
            )
        )

    rooms_2d: list[RoomZone2D] = []
    seen_room_keys_2d: set[tuple[Any, ...]] = set()
    for rm in spatial.rooms:
        if rm.storey_index != 0:
            continue
        rm_key = (
            int(rm.storey_index),
            round(float(rm.x_min_m), 3),
            round(float(rm.y_min_m), 3),
            round(float(rm.x_max_m), 3),
            round(float(rm.y_max_m), 3),
            rm.name.strip().lower(),
        )
        if rm_key in seen_room_keys_2d:
            continue
        seen_room_keys_2d.add(rm_key)
        poly = [
            (float(rm.x_min_m), float(rm.y_min_m)),
            (float(rm.x_max_m), float(rm.y_min_m)),
            (float(rm.x_max_m), float(rm.y_max_m)),
            (float(rm.x_min_m), float(rm.y_max_m)),
        ]
        perim = 2.0 * ((rm.x_max_m - rm.x_min_m) + (rm.y_max_m - rm.y_min_m))
        rooms_2d.append(
            RoomZone2D(
                entity_id=rm.room_id,
                room_id=rm.room_id,
                name=rm.name,
                zone_type=rm.zone_type,
                storey_index=int(rm.storey_index),
                polygon_xy=poly,
                area_m2=float(rm.area_m2),
                perimeter_m=round(perim, 4),
                ada_turning_circle_ok=bool(getattr(rm, "ada_turning_circle_ok", True)),
            )
        )

    hw = float(spatial.spec.building_width_m) * 0.5
    hd = float(spatial.spec.building_depth_m) * 0.5
    entities = [
        SectionCutMarker2D(
            entity_id="sec_marker_a",
            start=(-hw - 1.5, 0.0),
            end=(hw + 1.5, 0.0),
            section_label="A-A",
        ),
        DetailCallout2D(
            entity_id="dtl_wall_section",
            center=(hw * 0.6, -hd),
            radius_m=1.1,
            callout_id="D1",
            target_sheet_id="A-501",
            target_scale="1:20",
        ),
    ]

    sheets = [
        CadSheetSpec(
            sheet_id="A-101",
            title=f"{proj_title} - Ground Floor Plan",
            view_kind="plan",
            storey_index=0,
            paper_size="A3",
            orientation="landscape",
            scale_label="1:100",
            suitability_code=suitability_code,
            cde_state=cde_state,  # type: ignore[arg-type]
            readiness_state=safe_readiness,  # type: ignore[arg-type]
            title_block={"project_name": proj_title, "sheet_id": "A-101", "revision": "P01"},
        ),
        CadSheetSpec(
            sheet_id="A-501",
            title=f"{proj_title} - Wall Section Detail",
            view_kind="detail",
            storey_index=0,
            paper_size="A3",
            orientation="landscape",
            scale_label="1:20",
            suitability_code=suitability_code,
            cde_state=cde_state,  # type: ignore[arg-type]
            readiness_state=safe_readiness,  # type: ignore[arg-type]
            title_block={"project_name": proj_title, "sheet_id": "A-501", "revision": "P01"},
        ),
    ]

    return CadDocumentV1(
        active_sheet_id="A-101",
        walls=walls_2d,
        openings=openings_2d,
        rooms=rooms_2d,
        entities=entities,
        sheets=sheets,
    )


def publish_arch_drawing_set_bundle(
    model: ArchSpatialModel | dict[str, Any],
    *,
    project_id: int = 1,
    project_name: str | None = None,
    ctb_name: str = "monochrome.ctb",
    readiness_state: str = "PRELIMINARY",
    suitability_code: str = "S0",
    cde_state: str = "WIP",
) -> dict[str, Any]:
    """Publish an ISO 5457/7200/19650 batch ZIP bundle (PDF+DXF+SVG+manifest) from an ``ArchSpatialModel``."""
    from app.services.design.arch_sheet_publisher import publish_sheet_batch_zip

    spatial = model if isinstance(model, ArchSpatialModel) else ArchSpatialModel.model_validate(model)
    cad_doc = arch_spatial_to_cad_document(
        spatial,
        readiness_state=readiness_state,
        suitability_code=suitability_code,
        cde_state=cde_state,
        project_name=project_name,
    )
    zip_bytes, manifest = publish_sheet_batch_zip(
        cad_doc,
        project_id=project_id,
        project_name=project_name or spatial.spec.project_name,
        ctb_name=ctb_name,
    )
    return {
        "cad_document": cad_doc.model_dump(),
        "zip_bytes": zip_bytes,
        "manifest": manifest,
    }
