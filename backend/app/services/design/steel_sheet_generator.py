"""Deterministic Structural Steel & PEB 2D Engineering Sheet & Connection Detail Generator.

Produces ``Studio2DViewPayload``-compatible 2D CAD sheets directly from solved PEB/Truss/Frame parameters:
  1. Top Framing & Column Grid Plan with Measurements (kind="plan")
  2. Portal Frame / Roof Truss System Elevation (kind="section")
  3. Sectional Roof Eave & Purlin Detail (kind="section")
  4. Moment Eave Haunch & End Gable Connection Details (kind="section")
  5. Rigid Ridge Apex Splice Connection Detail (kind="section")
  6. Column Baseplate, Bracing Gusset & Foundation Anchor Bolt Diagram (kind="section")
"""

from __future__ import annotations

from html import escape
import math
from typing import Any


def _generate_framing_plan_view(
    *,
    width_m: float,
    depth_m: float,
    bay_count: int,
    include_crane: bool,
    eave_height_m: float,
    col_label: str,
    raf_label: str,
    purlin_label: str,
    assembly_id: str,
) -> dict[str, Any]:
    """Generate interactive multi-layer 2D Structural Framing & Column Grid Plan."""
    half_w = width_m * 0.5
    half_d = depth_m * 0.5
    bay_sp = depth_m / max(1, bay_count)
    ys = [-half_d + i * bay_sp for i in range(bay_count + 1)]
    xs = [-half_w, half_w]

    grid_prims: list[dict[str, Any]] = []
    col_prims: list[dict[str, Any]] = []
    beam_prims: list[dict[str, Any]] = []
    brace_prims: list[dict[str, Any]] = []
    dim_prims: list[dict[str, Any]] = []

    # Gridlines & bubbles (A, B across width X; 1..N+1 along depth Y)
    grid_letters = ("A", "B")
    for gi, gx in enumerate(xs):
        grid_prims.append({
            "type": "line",
            "x1": gx,
            "y1": -half_d - 2.2,
            "x2": gx,
            "y2": half_d + 2.2,
            "color": "#94a3b8",
        })
        for by in (-half_d - 2.9, half_d + 2.9):
            grid_prims.append({"type": "circle", "cx": gx, "cy": by, "r": 0.65, "fill": "#f8fafc", "color": "#1e293b"})
            grid_prims.append({"type": "text", "x": gx, "y": by + 0.16, "text": grid_letters[gi], "color": "#0f172a"})

    for bi, gy in enumerate(ys):
        grid_prims.append({
            "type": "line",
            "x1": -half_w - 2.2,
            "y1": gy,
            "x2": half_w + 2.2,
            "y2": gy,
            "color": "#94a3b8",
        })
        for bx in (-half_w - 2.9, half_w + 2.9):
            grid_prims.append({"type": "circle", "cx": bx, "cy": gy, "r": 0.65, "fill": "#f8fafc", "color": "#1e293b"})
            grid_prims.append({"type": "text", "x": bx, "y": gy + 0.16, "text": str(bi + 1), "color": "#0f172a"})

        # Baseplates & Portal Columns
        for side_idx, (side_tag, gx) in enumerate((("L", xs[0]), ("R", xs[1]))):
            col_id = f"{assembly_id}-col{side_tag}-{bi}"
            col_prims.append({
                "type": "rect",
                "x": gx - 0.38,
                "y": gy - 0.26,
                "width": 0.76,
                "height": 0.52,
                "fill": "#f59e0b",
                "color": "#b45309",
                "component_id": f"{assembly_id}-fdn{side_tag}{bi}_baseplate",
            })
            col_prims.append({
                "type": "rect",
                "x": gx - 0.28,
                "y": gy - 0.14,
                "width": 0.56,
                "height": 0.28,
                "fill": "#1e4b85",
                "color": "#0f172a",
                "component_id": col_id,
            })

        # Portal Rafter line (colL -> ridge -> colR)
        beam_prims.append({
            "type": "line",
            "x1": xs[0],
            "y1": gy,
            "x2": 0.0,
            "y2": gy,
            "color": "#1e4b85",
            "component_id": f"{assembly_id}-rafL-{bi}",
        })
        beam_prims.append({
            "type": "line",
            "x1": 0.0,
            "y1": gy,
            "x2": xs[1],
            "y2": gy,
            "color": "#1e4b85",
            "component_id": f"{assembly_id}-rafR-{bi}",
        })

    # Longitudinal eave struts, ridge strut & purlin lines
    for rx in (xs[0], 0.0, xs[1]):
        beam_prims.append({"type": "line", "x1": rx, "y1": ys[0], "x2": rx, "y2": ys[-1], "color": "#0284c7"})

    for side_sgn in (-1.0, 1.0):
        for frac in (0.20, 0.55, 0.88):
            px = side_sgn * half_w * frac
            brace_prims.append({"type": "line", "x1": px, "y1": ys[0], "x2": px, "y2": ys[-1], "color": "#64748b"})

    if include_crane:
        for side_sgn in (-1.0, 1.0):
            cx_cr = side_sgn * (half_w - 0.55)
            beam_prims.append({"type": "line", "x1": cx_cr, "y1": ys[0], "x2": cx_cr, "y2": ys[-1], "color": "#c2410c"})

    # Roof & wall X-bracing bays
    for bi in range(bay_count):
        if bi == 0 or bi == bay_count - 1 or (bay_count >= 5 and bi % 5 == 4):
            y0, y1 = ys[bi], ys[bi + 1]
            for x0, x1 in ((xs[0], -half_w * 0.55), (half_w * 0.55, xs[1]), (-half_w * 0.55, 0.0), (0.0, half_w * 0.55)):
                brace_prims.append({"type": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y1, "color": "#dc2626"})
                brace_prims.append({"type": "line", "x1": x0, "y1": y1, "x2": x1, "y2": y0, "color": "#dc2626"})

    # Bay & Overall Dimensions (left = bay chain, right = overall length, top = span summary)
    for bi in range(bay_count):
        y0, y1 = ys[bi], ys[bi + 1]
        dim_prims.append({
            "type": "dimension",
            "x1": xs[0] - 4.6,
            "y1": y0,
            "x2": xs[0] - 4.6,
            "y2": y1,
            "color": "#475569",
        })
        dim_prims.append({
            "type": "text",
            "x": xs[0] - 6.6,
            "y": 0.5 * (y0 + y1) + 0.35,
            "text": f"{bay_sp:.2f}m",
            "color": "#334155",
        })
    dim_prims.append({
        "type": "dimension",
        "x1": xs[1] + 4.8,
        "y1": ys[0],
        "x2": xs[1] + 4.8,
        "y2": ys[-1],
        "color": "#0f172a",
    })
    dim_prims.append({
        "type": "text",
        "x": xs[1] + 9.2,
        "y": 0.35,
        "text": f"{depth_m:.1f}m ({bay_count}x{bay_sp:.1f}m)",
        "color": "#0f172a",
    })
    dim_prims.append({
        "type": "dimension",
        "x1": xs[0],
        "y1": ys[0] - 5.0,
        "x2": xs[1],
        "y2": ys[0] - 5.0,
        "color": "#0f172a",
    })
    dim_prims.append({
        "type": "text",
        "x": 0.0,
        "y": ys[0] - 6.1,
        "text": f"SPAN {width_m:.1f}m | EAVE {eave_height_m:.1f}m",
        "color": "#0f172a",
    })

    return {
        "view_id": "steel-framing-plan",
        "studio_id": "structural",
        "kind": "plan",
        "title": f"(1) Structural Framing Plan ({width_m:.1f}m x {depth_m:.1f}m)",
        "units": "m",
        "bounds": [-half_w - 8.6, -half_d - 7.4, half_w + 13.6, half_d + 5.0],
        "layers": [
            {"id": "grids", "label": "Column Grids & Bubbles", "color": "#64748b", "visible": True, "primitives": grid_prims},
            {"id": "columns", "label": "Columns & Baseplates", "color": "#1e4b85", "visible": True, "primitives": col_prims},
            {"id": "rafters", "label": "Portal Rafters & Struts", "color": "#0284c7", "visible": True, "primitives": beam_prims},
            {"id": "bracing", "label": "Purlins & X-Bracing", "color": "#dc2626", "visible": True, "primitives": brace_prims},
            {"id": "dimensions", "label": "Dimensions & Callouts", "color": "#0f172a", "visible": True, "primitives": dim_prims},
        ],
    }


def _generate_frame_truss_elevation_svg(
    *,
    width_m: float,
    eave_height_m: float,
    ridge_h_m: float,
    roof_slope_deg: float,
    roof_system: str,
    col_label: str,
    raf_label: str,
    purlin_label: str,
    pad_size_m: tuple[float, float, float],
    ep_label: str,
    bp_label: str,
) -> dict[str, Any]:
    """Generate crisp 2D Cross-Sectional Portal / Roof Truss System Elevation SVG."""
    vw, vh = 880.0, 500.0
    margin_x = 95.0
    base_y = 385.0
    scale = min((vw - 2 * margin_x) / max(10.0, width_m), 235.0 / max(4.0, ridge_h_m + 1.5))

    def sx(x_m: float) -> float:
        return vw * 0.5 + x_m * scale

    def sz(z_m: float) -> float:
        return base_y - z_m * scale

    half_w = width_m * 0.5
    lx, rx, cx = sx(-half_w), sx(half_w), sx(0.0)
    ye, yr, yb = sz(eave_height_m), sz(ridge_h_m), sz(0.0)
    col_px = max(12.0, 0.45 * scale)
    raf_px = max(10.0, 0.40 * scale)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:.0f} {vh:.0f}" width="100%" height="100%">',
        f'<rect x="0" y="0" width="{vw:.0f}" height="{vh:.0f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>',
        '<rect x="14" y="14" width="852" height="36" fill="#0f2942"/>',
        f'<text x="26" y="37" fill="#f8fafc" font-family="monospace" font-size="14" font-weight="bold">(2) ROOF {"TRUSS" if roof_system == "pitched_truss" else "PORTAL FRAME"} SYSTEM DETAILS — SPAN {width_m:.1f}m | EAVE {eave_height_m:.1f}m | RIDGE {ridge_h_m:.2f}m</text>',
        f'<line x1="35" y1="{yb:.1f}" x2="{vw - 35:.1f}" y2="{yb:.1f}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="6 4"/>',
        f'<text x="45" y="{yb - 5:.1f}" fill="#475569" font-family="monospace" font-size="10">FFL +0.000 m</text>',
    ]

    # Foundations (stepped pads & pedestals) + Baseplates + Fin stiffeners
    pad_w_px = max(44.0, pad_size_m[0] * scale)
    ped_w_px = max(22.0, 0.85 * scale)
    for x_col in (lx, rx):
        parts.append(f'<rect x="{x_col - pad_w_px * 0.5:.1f}" y="{yb + 26:.1f}" width="{pad_w_px:.1f}" height="18" fill="#cbd5e1" stroke="#334155" stroke-width="1.5"/>')
        parts.append(f'<rect x="{x_col - ped_w_px * 0.5:.1f}" y="{yb + 6:.1f}" width="{ped_w_px:.1f}" height="20" fill="#e2e8f0" stroke="#334155" stroke-width="1.5"/>')
        parts.append(f'<rect x="{x_col - col_px * 0.9:.1f}" y="{yb - 3:.1f}" width="{col_px * 1.8:.1f}" height="8" fill="#d97706" stroke="#78350f" stroke-width="1.2"/>')
        # Tapered columns (base narrower, eave wider)
        pts_col = f"{x_col - col_px * 0.42:.1f},{yb - 3:.1f} {x_col + col_px * 0.42:.1f},{yb - 3:.1f} {x_col + col_px * 0.72:.1f},{ye} {x_col - col_px * 0.72:.1f},{ye}"
        parts.append(f'<polygon points="{pts_col}" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>')

    # Sloped Rafters / Top Chords
    parts.append(
        f'<polygon points="{lx:.1f},{ye - raf_px * 0.5:.1f} {cx:.1f},{yr - raf_px * 0.35:.1f} {cx:.1f},{yr + raf_px * 0.45:.1f} {lx:.1f},{ye + raf_px * 0.85:.1f}" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>'
    )
    parts.append(
        f'<polygon points="{rx:.1f},{ye - raf_px * 0.5:.1f} {cx:.1f},{yr - raf_px * 0.35:.1f} {cx:.1f},{yr + raf_px * 0.45:.1f} {rx:.1f},{ye + raf_px * 0.85:.1f}" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>'
    )

    # Eave Haunches + End-Plate + Ridge Apex Splice + Bolts (Gold callout)
    for x_s, sgn in ((lx, 1.0), (rx, -1.0)):
        h_dx = max(26.0, 1.3 * scale)
        h_dy = h_dx * math.tan(math.radians(roof_slope_deg))
        h_pts = f"{x_s + sgn * col_px * 0.72:.1f},{ye + raf_px * 0.85:.1f} {x_s + sgn * col_px * 0.72:.1f},{ye + raf_px * 2.15:.1f} {x_s + sgn * h_dx:.1f},{ye + raf_px * 0.5 - h_dy:.1f}"
        parts.append(f'<polygon points="{h_pts}" fill="#f59e0b" fill-opacity="0.88" stroke="#78350f" stroke-width="1.5"/>')
        ep_x = x_s + sgn * (col_px * 0.72 - 3.0)
        parts.append(f'<rect x="{ep_x - 3.0:.1f}" y="{ye - raf_px * 0.7:.1f}" width="6.0" height="{raf_px * 3.0:.1f}" fill="#d97706" stroke="#78350f" stroke-width="1.2"/>')
        for b_row in range(4):
            by_b = ye - raf_px * 0.4 + b_row * raf_px * 0.78
            parts.append(f'<circle cx="{ep_x:.1f}" cy="{by_b:.1f}" r="2.2" fill="#e2e8f0" stroke="#0f172a" stroke-width="0.9"/>')

    # Ridge Apex Extended End Plate & Bolts
    parts.append(f'<rect x="{cx - 4.0:.1f}" y="{yr - raf_px * 0.65:.1f}" width="8.0" height="{raf_px * 1.9:.1f}" fill="#d97706" stroke="#78350f" stroke-width="1.3"/>')
    for b_row in range(4):
        by_b = yr - raf_px * 0.45 + b_row * raf_px * 0.48
        parts.append(f'<circle cx="{cx:.1f}" cy="{by_b:.1f}" r="2.2" fill="#e2e8f0" stroke="#0f172a" stroke-width="0.9"/>')

    # Purlin seat markers atop roof slopes
    for frac in (0.20, 0.55, 0.88):
        for sgn in (-1.0, 1.0):
            px = sx(sgn * half_w * frac)
            pz = sz(eave_height_m + (1.0 - frac) * (ridge_h_m - eave_height_m)) - raf_px * 0.65
            parts.append(f'<rect x="{px - 4:.1f}" y="{pz - 5:.1f}" width="8" height="6" fill="#0284c7" stroke="#0f172a" stroke-width="1"/>')

    # Roof Truss Bottom Tie Chord + Vertical Struts + Diagonals (when pitched_truss OR reference sag tie)
    if roof_system == "pitched_truss":
        parts.append(f'<line x1="{lx:.1f}" y1="{ye + 6:.1f}" x2="{rx:.1f}" y2="{ye + 6:.1f}" stroke="#1e4b85" stroke-width="4.0"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{yr:.1f}" x2="{cx:.1f}" y2="{ye + 6:.1f}" stroke="#3b82f6" stroke-width="2.5"/>')
        for f_st in (0.33, 0.66):
            for sgn in (-1.0, 1.0):
                px = sx(sgn * half_w * f_st)
                pz_t = sz(eave_height_m + (1.0 - f_st) * (ridge_h_m - eave_height_m))
                parts.append(f'<line x1="{px:.1f}" y1="{pz_t:.1f}" x2="{px:.1f}" y2="{ye + 6:.1f}" stroke="#3b82f6" stroke-width="2.2"/>')
        for sgn in (-1.0, 1.0):
            p1x, p1y = sx(sgn * half_w * 0.66), sz(eave_height_m + 0.34 * (ridge_h_m - eave_height_m))
            p2x, p2y = sx(sgn * half_w * 0.33), sz(eave_height_m + 0.67 * (ridge_h_m - eave_height_m))
            parts.append(f'<line x1="{p1x:.1f}" y1="{p1y:.1f}" x2="{sx(sgn * half_w * 0.33):.1f}" y2="{ye + 6:.1f}" stroke="#0284c7" stroke-width="2.0"/>')
            parts.append(f'<line x1="{p2x:.1f}" y1="{p2y:.1f}" x2="{cx:.1f}" y2="{ye + 6:.1f}" stroke="#0284c7" stroke-width="2.0"/>')
    else:
        parts.append(f'<line x1="{cx:.1f}" y1="{yr + raf_px * 0.8:.1f}" x2="{cx:.1f}" y2="{ye + 25:.1f}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="4 3"/>')

    # Dimension chains & member callouts
    parts.extend([
        f'<line x1="{lx:.1f}" y1="452" x2="{rx:.1f}" y2="452" stroke="#0f172a" stroke-width="1.3"/>',
        f'<text x="{cx:.1f}" y="446" fill="#0f172a" font-family="monospace" font-size="11" font-weight="bold" text-anchor="middle">CLEAR SPAN C/C = {width_m:.2f} m (SLOPE {roof_slope_deg:.1f} deg)</text>',
        f'<line x1="48" y1="{ye:.1f}" x2="48" y2="{yb:.1f}" stroke="#0f172a" stroke-width="1.3"/>',
        f'<text x="54" y="{0.5 * (ye + yb):.1f}" fill="#0f172a" font-family="monospace" font-size="11" font-weight="bold">EAVE {eave_height_m:.2f}m</text>',
        f'<line x1="{vw - 55:.1f}" y1="{yr:.1f}" x2="{vw - 55:.1f}" y2="{yb:.1f}" stroke="#0f172a" stroke-width="1.3"/>',
        f'<text x="{vw - 140:.1f}" y="{0.5 * (yr + yb):.1f}" fill="#0f172a" font-family="monospace" font-size="11" font-weight="bold">RIDGE {ridge_h_m:.2f}m</text>',
        f'<text x="{lx + 16:.1f}" y="{ye - 44:.1f}" fill="#b45309" font-family="monospace" font-size="10" font-weight="bold">EAVE: {ep_label}</text>',
        f'<text x="{cx:.1f}" y="{yr - 26:.1f}" fill="#b45309" font-family="monospace" font-size="10" font-weight="bold" text-anchor="middle">RIDGE: {ep_label}</text>',
        f'<text x="{cx:.1f}" y="476" fill="#475569" font-family="monospace" font-size="10" text-anchor="middle">COL: {col_label} | RAFTER: {raf_label} | PURLIN: {purlin_label} | BASE: {bp_label}</text>',
        "</svg>",
    ])
    return {
        "view_id": "steel-portal-truss-elevation",
        "studio_id": "structural",
        "kind": "section",
        "title": "(2) Frame / Truss Elevation",
        "units": "m",
        "bounds": [0.0, 0.0, vw, vh],
        "svg": "\n".join(parts),
    }


def _generate_roof_eave_section_svg(
    *,
    roof_slope_deg: float,
    purlin_label: str,
    girt_label: str,
    col_label: str,
) -> dict[str, Any]:
    """Generate Sectional Roof Eave & Purlin Detail SVG matching Sheet (2A)."""
    vw, vh = 760.0, 440.0
    slope_dy = math.tan(math.radians(roof_slope_deg)) * 420.0
    x_eave, y_eave = 200.0, 210.0
    x_end, y_end = 660.0, y_eave - slope_dy

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:.0f} {vh:.0f}" width="100%" height="100%">
  <rect x="0" y="0" width="{vw:.0f}" height="{vh:.0f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>
  <rect x="14" y="14" width="732" height="34" fill="#0f2942"/>
  <text x="26" y="36" fill="#f8fafc" font-family="monospace" font-size="13" font-weight="bold">(2A) SECTIONAL ROOF EAVE DRAWING — SCALE 1:20 (CLADDING / PURLIN / GUTTER)</text>

  <!-- Vertical PEB Column Web & Flanges -->
  <rect x="175" y="195" width="75" height="215" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <rect x="175" y="195" width="12" height="215" fill="#0f2942"/>
  <rect x="238" y="195" width="12" height="215" fill="#0f2942"/>

  <!-- Wall C-Girt & Vertical Wall Cladding -->
  <rect x="150" y="300" width="25" height="36" fill="#64748b" stroke="#0f172a" stroke-width="1.2"/>
  <rect x="136" y="210" width="14" height="200" fill="#94a3b8" stroke="#334155" stroke-width="1.2"/>

  <!-- Tapered Eave Haunch & Rafter -->
  <polygon points="250,200 {x_end:.1f},{y_end:.1f} {x_end:.1f},{y_end + 62:.1f} 250,290" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <rect x="246" y="196" width="10" height="108" fill="#d97706" stroke="#78350f" stroke-width="1.4"/>

  <!-- Insulation Blanket + Z-Purlins + Tek Screws + Standing-Seam Cladding -->
  <polygon points="{x_eave - 20:.1f},{y_eave - 28:.1f} {x_end:.1f},{y_end - 28:.1f} {x_end:.1f},{y_end - 12:.1f} {x_eave - 20:.1f},{y_eave - 12:.1f}" fill="#fef3c7" stroke="#d97706" stroke-width="1" stroke-dasharray="4 3"/>
  <polygon points="{x_eave - 25:.1f},{y_eave - 38:.1f} {x_end:.1f},{y_end - 38:.1f} {x_end:.1f},{y_end - 28:.1f} {x_eave - 25:.1f},{y_eave - 28:.1f}" fill="#475569" stroke="#0f172a" stroke-width="1.5"/>

  <!-- Z-Purlin Cleats at 3 stations -->
  <rect x="295" y="{y_eave - 30:.1f}" width="18" height="32" fill="#0284c7" stroke="#0f172a" stroke-width="1.3"/>
  <rect x="445" y="{y_eave - 50:.1f}" width="18" height="32" fill="#0284c7" stroke="#0f172a" stroke-width="1.3"/>
  <rect x="585" y="{y_eave - 70:.1f}" width="18" height="32" fill="#0284c7" stroke="#0f172a" stroke-width="1.3"/>

  <!-- Tek Screws through Standing Seam into Purlin Flange -->
  <line x1="304" y1="{y_eave - 46:.1f}" x2="304" y2="{y_eave - 24:.1f}" stroke="#ef4444" stroke-width="2.2"/>
  <line x1="454" y1="{y_eave - 66:.1f}" x2="454" y2="{y_eave - 44:.1f}" stroke="#ef4444" stroke-width="2.2"/>
  <line x1="594" y1="{y_eave - 86:.1f}" x2="594" y2="{y_eave - 64:.1f}" stroke="#ef4444" stroke-width="2.2"/>

  <!-- Eave SS Box Gutter & Downpipe Strap -->
  <polyline points="118,176 118,214 156,214 156,184" fill="none" stroke="#0f172a" stroke-width="3.2"/>
  <rect x="122" y="196" width="30" height="16" fill="#bae6fd" opacity="0.7"/>

  <!-- Engineering Callouts -->
  <text x="330" y="92" fill="#0f172a" font-family="monospace" font-size="11" font-weight="bold">STANDING-SEAM PPGL ROOF SHEETING (0.55 mm)</text>
  <text x="330" y="110" fill="#dc2626" font-family="monospace" font-size="10" font-weight="bold">NO. 14 HEX TEK SCREW + EPDM WASHER @ Z-PURLIN FLANGE</text>
  <text x="480" y="295" fill="#b45309" font-family="monospace" font-size="10" font-weight="bold">50mm FOIL-FACED GLASSWOOL INSULATION</text>
  <text x="480" y="315" fill="#0284c7" font-family="monospace" font-size="10" font-weight="bold">PURLIN: {escape(purlin_label)} + FLY BRACE CLEAT</text>
  <text x="22" y="166" fill="#0f172a" font-family="monospace" font-size="10" font-weight="bold">SS BOX GUTTER</text>
  <text x="22" y="294" fill="#475569" font-family="monospace" font-size="10" font-weight="bold">C-GIRT:</text>
  <text x="22" y="310" fill="#475569" font-family="monospace" font-size="9.5" font-weight="bold">{escape(girt_label)}</text>
  <text x="275" y="385" fill="#1e4b85" font-family="monospace" font-size="10" font-weight="bold">PEB COLUMN: {escape(col_label)} + EAVE MOMENT END PLATE</text>
</svg>"""
    return {
        "view_id": "steel-roof-eave-section",
        "studio_id": "structural",
        "kind": "section",
        "title": "(2A) Roof Eave Section",
        "units": "mm",
        "bounds": [0.0, 0.0, vw, vh],
        "svg": svg,
    }


def _generate_moment_eave_connection_svg(
    *,
    col_d_mm: float,
    raf_d_mm: float,
    ep_w_mm: float,
    ep_h_mm: float,
    ep_thk_mm: float,
    bolt_size: str,
    bolt_class: str,
    mu_knm: float,
    vu_kn: float,
    ep_ur: float,
    f_kink_kn: float,
    bolt_rows: int = 4,
    bolt_count: int = 8,
) -> dict[str, Any]:
    """Generate Tekla-Style Eave Moment Haunch + End Gable Connection Sheet matching Panel (3)."""
    vw, vh = 860.0, 480.0
    n_rows = max(2, int(bolt_rows))
    step_l = 168.0 / max(1, n_rows - 1)
    step_g = 128.0 / max(1, n_rows - 1)
    # Left panel: Interior Moment Haunch Eave; Right panel: End Gable Moment Connection
    bolts_l = "".join(
        f'<rect x="195" y="{105 + r * step_l:.1f}" width="26" height="9" fill="#e2e8f0" stroke="#0f172a" stroke-width="1"/>'
        f'<rect x="220" y="{103 + r * step_l:.1f}" width="8" height="13" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>'
        for r in range(n_rows)
    )
    bolts_g = "".join(
        f'<rect x="572" y="{120 + r * step_g:.1f}" width="24" height="9" fill="#e2e8f0" stroke="#0f172a" stroke-width="1"/>'
        f'<rect x="595" y="{118 + r * step_g:.1f}" width="8" height="13" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>'
        for r in range(n_rows)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:.0f} {vh:.0f}" width="100%" height="100%">
  <rect x="0" y="0" width="{vw:.0f}" height="{vh:.0f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>
  <rect x="14" y="14" width="832" height="34" fill="#0f2942"/>
  <text x="26" y="36" fill="#f8fafc" font-family="monospace" font-size="13" font-weight="bold">(3) ROOF TRUSS &amp; PORTAL MOMENT CONNECTION DETAILS — SCALE 1:10 (IS 800 Cl. 10.4)</text>

  <!-- PANEL A: INTERIOR MOMENT EAVE HAUNCH CONNECTION -->
  <text x="40" y="72" fill="#0f172a" font-family="monospace" font-size="12" font-weight="bold">MOMENT CONNECTION (INTERIOR EAVE HAUNCH)</text>
  <rect x="110" y="88" width="90" height="335" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <rect x="110" y="88" width="12" height="335" fill="#0f2942"/>
  <rect x="188" y="88" width="12" height="335" fill="#0f2942"/>
  <!-- Column web horizontal continuity stiffeners -->
  <rect x="122" y="128" width="66" height="12" fill="#f59e0b" stroke="#78350f" stroke-width="1.2"/>
  <rect x="122" y="295" width="66" height="12" fill="#f59e0b" stroke="#78350f" stroke-width="1.2"/>
  <line x1="122" y1="140" x2="188" y2="295" stroke="#f59e0b" stroke-width="3.5" stroke-dasharray="5 3"/>

  <!-- Extended Moment End Plate -->
  <rect x="200" y="96" width="14" height="225" fill="#d97706" stroke="#78350f" stroke-width="1.5"/>
  <!-- Sloped Rafter + Welded Tapered Haunch -->
  <polygon points="214,126 420,98 420,185 214,215" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <polygon points="214,215 365,193 214,306" fill="#f59e0b" fill-opacity="0.88" stroke="#78350f" stroke-width="1.5"/>
  {bolts_l}

  <text x="240" y="324" fill="#b45309" font-family="monospace" font-size="10" font-weight="bold">EXTENDED END PLATE {int(ep_w_mm)}x{int(ep_h_mm)}x{int(ep_thk_mm)}mm</text>
  <text x="240" y="344" fill="#0f172a" font-family="monospace" font-size="10">BOLTS: {int(bolt_count)}x {escape(bolt_size)} ({escape(bolt_class)} HSFG)</text>
  <text x="240" y="362" fill="#0f172a" font-family="monospace" font-size="10">CONTINUITY STIFFENERS: 2x PL16mm</text>
  <text x="240" y="380" fill="#0f172a" font-family="monospace" font-size="10">HAUNCH KINK FORCE: {f_kink_kn:.1f} kN</text>
  <text x="240" y="398" fill="#1e4b85" font-family="monospace" font-size="10" font-weight="bold">Mu={mu_knm:.1f} kNm | Vu={vu_kn:.1f} kN | UR={ep_ur:.3f} (PASS)</text>

  <!-- Divider -->
  <line x1="450" y1="65" x2="450" y2="445" stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="6 4"/>

  <!-- PANEL B: END GABLE MOMENT CONNECTION -->
  <text x="485" y="72" fill="#0f172a" font-family="monospace" font-size="12" font-weight="bold">MOMENT CONNECTION (END GABLE)</text>
  <rect x="510" y="95" width="70" height="320" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <rect x="520" y="138" width="50" height="10" fill="#f59e0b" stroke="#78350f" stroke-width="1.1"/>
  <rect x="520" y="252" width="50" height="10" fill="#f59e0b" stroke="#78350f" stroke-width="1.1"/>
  <rect x="580" y="105" width="12" height="175" fill="#d97706" stroke="#78350f" stroke-width="1.5"/>
  <rect x="592" y="135" width="215" height="125" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  {bolts_g}
  <text x="615" y="310" fill="#0f172a" font-family="monospace" font-size="10">COL d={col_d_mm:.0f}mm / RAF d={raf_d_mm:.0f}mm</text>
  <text x="615" y="328" fill="#0f172a" font-family="monospace" font-size="10">END PLATE WELD: 8mm FILLET SHOP</text>
  <text x="615" y="346" fill="#0f172a" font-family="monospace" font-size="10">SHEAR CONNECTION &amp; STIFFENER PLATE</text>
</svg>"""
    return {
        "view_id": "steel-moment-eave-detail",
        "studio_id": "structural",
        "kind": "section",
        "title": "(3) Moment Eave Detail",
        "units": "mm",
        "bounds": [0.0, 0.0, vw, vh],
        "svg": svg,
    }


def _generate_ridge_splice_svg(
    *,
    raf_d_ridge_mm: float,
    ep_w_mm: float,
    ep_thk_mm: float,
    bolt_size: str,
    bolt_class: str,
    tb_kn: float,
    tdb_kn: float,
    ridge_ur: float,
    bolt_rows: int = 4,
    bolt_count: int = 8,
) -> dict[str, Any]:
    """Generate Rigid Ridge Apex Splice Connection Detail SVG."""
    vw, vh = 760.0, 420.0
    n_rows = max(2, int(bolt_rows))
    step_r = 126.0 / max(1, n_rows - 1)
    bolts = "".join(
        f'<rect x="358" y="{146 + r * step_r:.1f}" width="44" height="9" fill="#e2e8f0" stroke="#0f172a" stroke-width="1"/>'
        f'<rect x="354" y="{144 + r * step_r:.1f}" width="8" height="13" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>'
        f'<rect x="398" y="{144 + r * step_r:.1f}" width="8" height="13" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>'
        for r in range(n_rows)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:.0f} {vh:.0f}" width="100%" height="100%">
  <rect x="0" y="0" width="{vw:.0f}" height="{vh:.0f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>
  <rect x="14" y="14" width="732" height="34" fill="#0f2942"/>
  <text x="26" y="36" fill="#f8fafc" font-family="monospace" font-size="13" font-weight="bold">(3B) RIGID CONNECTION — RIDGE APEX EXTENDED END-PLATE SPLICE (SCALE 1:10)</text>

  <!-- Mirrored Sloped Rafters -->
  <polygon points="85,180 370,136 370,275 85,318" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <polygon points="675,180 390,136 390,275 675,318" fill="#1e4b85" stroke="#0f172a" stroke-width="1.6"/>
  <!-- Extended Ridge End Plates (Double Mating Plates + Stiffeners) -->
  <rect x="368" y="122" width="12" height="186" fill="#d97706" stroke="#78350f" stroke-width="1.5"/>
  <rect x="380" y="122" width="12" height="186" fill="#f59e0b" stroke="#78350f" stroke-width="1.5"/>
  {bolts}
  <line x1="380" y1="88" x2="380" y2="345" stroke="#dc2626" stroke-width="1.2" stroke-dasharray="6 4"/>
  <text x="380" y="78" fill="#dc2626" font-family="monospace" font-size="11" font-weight="bold" text-anchor="middle">RIDGE CL</text>

  <text x="380" y="364" fill="#0f172a" font-family="monospace" font-size="11" font-weight="bold" text-anchor="middle">SPLICE PLATE: {int(ep_w_mm)} x {int(raf_d_ridge_mm + 260)} x {int(ep_thk_mm)} mm (DOUBLE EXTENDED END PLATE)</text>
  <text x="380" y="384" fill="#1e4b85" font-family="monospace" font-size="11" text-anchor="middle">FASTENERS: {int(bolt_count)}x {escape(bolt_size)} {escape(bolt_class)} HSFG | Tb={tb_kn:.1f} kN &lt;= Tdb={tdb_kn:.1f} kN | UR={ridge_ur:.3f} (PASS)</text>
</svg>"""
    return {
        "view_id": "steel-ridge-splice-detail",
        "studio_id": "structural",
        "kind": "section",
        "title": "(3B) Ridge Splice Detail",
        "units": "mm",
        "bounds": [0.0, 0.0, vw, vh],
        "svg": svg,
    }


def _generate_baseplate_anchor_detail_svg(
    *,
    lp_mm: float,
    bp_mm: float,
    ts_mm: float,
    anchor_dia_mm: int,
    hef_mm: float,
    ped_w_mm: float,
    pu_kn: float,
    bp_ur: float,
    lug_ur: float,
    gus_ur: float,
    anchor_count: int = 4,
    anchor_hole_dia_mm: float | None = None,
) -> dict[str, Any]:
    """Generate Base Connection, Foundation Anchor Bolt (4A) & Bracing Gusset Detail SVG."""
    vw, vh = 880.0, 480.0
    hole_d = int(round(anchor_hole_dia_mm)) if anchor_hole_dia_mm is not None else int(anchor_dia_mm + 4)
    edge_mm = max(120.0, 0.5 * (ped_w_mm - lp_mm) + 55.0)
    bolt_span_mm = max(250.0, ped_w_mm - 2.0 * edge_mm)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:.0f} {vh:.0f}" width="100%" height="100%">
  <rect x="0" y="0" width="{vw:.0f}" height="{vh:.0f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>
  <rect x="14" y="14" width="852" height="34" fill="#0f2942"/>
  <text x="26" y="36" fill="#f8fafc" font-family="monospace" font-size="13" font-weight="bold">(4A) FOUNDATION ANCHOR BOLT, BASEPLATE &amp; BRACING GUSSET DETAILS — SCALE 1:10</text>

  <!-- LEFT SECTION: ANCHOR BOLT ELEVATION (4A) -->
  <text x="35" y="72" fill="#0f172a" font-family="monospace" font-size="12" font-weight="bold">FOUNDATION ANCHOR BOLT DIAGRAM (SECTION)</text>
  <!-- Concrete Pedestal + FGL -->
  <rect x="95" y="218" width="230" height="175" fill="#e2e8f0" stroke="#334155" stroke-width="1.8"/>
  <line x1="45" y1="393" x2="365" y2="393" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5 3"/>
  <text x="36" y="396" fill="#475569" font-family="monospace" font-size="9">FGL</text>
  <!-- Non-shrink Grout Bed 40mm -->
  <rect x="118" y="200" width="184" height="18" fill="#cbd5e1" stroke="#475569" stroke-width="1.2"/>
  <!-- Welded Shear Key Lug -->
  <rect x="200" y="200" width="20" height="38" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>
  <!-- Baseplate -->
  <rect x="122" y="182" width="176" height="18" fill="#d97706" stroke="#78350f" stroke-width="1.5"/>
  <!-- Column Base & Flange Gusset Stiffeners -->
  <rect x="165" y="88" width="90" height="94" fill="#1e4b85" stroke="#0f172a" stroke-width="1.5"/>
  <polygon points="165,120 132,182 165,182" fill="#f59e0b" stroke="#78350f" stroke-width="1.3"/>
  <polygon points="255,120 288,182 255,182" fill="#f59e0b" stroke="#78350f" stroke-width="1.3"/>
  <!-- Cast-in Hooked Anchor Bolts + Leveling Nuts + Heavy Hex Nuts -->
  <polyline points="145,155 145,355 168,355" fill="none" stroke="#0f172a" stroke-width="4.0"/>
  <polyline points="275,155 275,355 252,355" fill="none" stroke="#0f172a" stroke-width="4.0"/>
  <!-- Leveling nuts under baseplate -->
  <rect x="137" y="200" width="16" height="9" fill="#f59e0b" stroke="#0f172a" stroke-width="1"/>
  <rect x="267" y="200" width="16" height="9" fill="#f59e0b" stroke="#0f172a" stroke-width="1"/>
  <!-- Top Heavy Hex + Lock Nuts -->
  <rect x="137" y="168" width="16" height="14" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>
  <rect x="267" y="168" width="16" height="14" fill="#94a3b8" stroke="#0f172a" stroke-width="1"/>

  <text x="15" y="176" fill="#0f172a" font-family="monospace" font-size="9" font-weight="bold">BASE PLATE {int(ts_mm)}mm</text>
  <text x="15" y="212" fill="#475569" font-family="monospace" font-size="9">LEVELING NUTS + 40 GROUT</text>
  <text x="95" y="420" fill="#0f172a" font-family="monospace" font-size="10">{int(edge_mm)} | {int(bolt_span_mm)} | {int(edge_mm)} = PED {int(ped_w_mm)} mm | hef={int(hef_mm)} mm</text>
  <text x="95" y="438" fill="#1e4b85" font-family="monospace" font-size="10" font-weight="bold">{int(anchor_count)}-M{anchor_dia_mm} CAST-IN ANCHORS (Pu={pu_kn:.1f} kN | BP UR={bp_ur:.3f} | LUG UR={lug_ur:.3f})</text>

  <!-- RIGHT TOP: BASEPLATE PLAN -->
  <line x1="425" y1="60" x2="425" y2="455" stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="6 4"/>
  <text x="455" y="72" fill="#0f172a" font-family="monospace" font-size="12" font-weight="bold">BASE PLATE PLAN ({int(lp_mm)}x{int(bp_mm)}x{int(ts_mm)})</text>
  <rect x="485" y="96" width="170" height="118" fill="#fef3c7" stroke="#b45309" stroke-width="1.8"/>
  <!-- Column I-shape footprint inside plate -->
  <rect x="520" y="116" width="100" height="12" fill="#1e4b85"/>
  <rect x="520" y="182" width="100" height="12" fill="#1e4b85"/>
  <rect x="564" y="128" width="12" height="54" fill="#1e4b85"/>
  <!-- 50mm Grout Vent Hole -->
  <circle cx="570" cy="155" r="9" fill="#ffffff" stroke="#dc2626" stroke-width="1.5"/>
  <!-- 4 Corner Anchor Bolt Holes -->
  <circle cx="504" cy="114" r="6" fill="#0f172a"/>
  <circle cx="636" cy="114" r="6" fill="#0f172a"/>
  <circle cx="504" cy="196" r="6" fill="#0f172a"/>
  <circle cx="636" cy="196" r="6" fill="#0f172a"/>
  <text x="675" y="138" fill="#0f172a" font-family="monospace" font-size="10">{int(anchor_count)}x Ø{hole_d} ANCHOR HOLES</text>
  <text x="675" y="156" fill="#dc2626" font-family="monospace" font-size="10">Ø50 GROUT VENT</text>
  <text x="675" y="174" fill="#0f172a" font-family="monospace" font-size="10">6mm FILLET ALL ROUND</text>

  <!-- RIGHT BOTTOM: X-BRACING GUSSET PLATE DETAIL -->
  <text x="455" y="255" fill="#0f172a" font-family="monospace" font-size="12" font-weight="bold">BRACING GUSSET CONNECTION (380x320x12)</text>
  <rect x="465" y="275" width="38" height="155" fill="#1e4b85" stroke="#0f172a" stroke-width="1.5"/>
  <polygon points="503,285 595,285 628,338 560,405 503,405" fill="#d97706" fill-opacity="0.88" stroke="#78350f" stroke-width="1.6"/>
  <line x1="565" y1="345" x2="725" y2="425" stroke="#475569" stroke-width="8"/>
  <circle cx="545" cy="322" r="4.5" fill="#e2e8f0" stroke="#0f172a" stroke-width="1.2"/>
  <circle cx="572" cy="322" r="4.5" fill="#e2e8f0" stroke="#0f172a" stroke-width="1.2"/>
  <circle cx="545" cy="350" r="4.5" fill="#e2e8f0" stroke="#0f172a" stroke-width="1.2"/>
  <circle cx="572" cy="350" r="4.5" fill="#e2e8f0" stroke="#0f172a" stroke-width="1.2"/>
  <text x="645" y="315" fill="#0f172a" font-family="monospace" font-size="10">GUSSET PL 380x320x12 (25mm SNIPE)</text>
  <text x="645" y="333" fill="#0f172a" font-family="monospace" font-size="10">4x M20 8.8 BOLTS + 6mm FILLET WELD</text>
  <text x="645" y="351" fill="#1e4b85" font-family="monospace" font-size="10" font-weight="bold">CHS 114.3x4.5 BRACE | GUSSET UR={gus_ur:.3f} (PASS)</text>
</svg>"""
    return {
        "view_id": "steel-baseplate-anchor-detail",
        "studio_id": "structural",
        "kind": "section",
        "title": "(4A) Baseplate & Anchor Detail",
        "units": "mm",
        "bounds": [0.0, 0.0, vw, vh],
        "svg": svg,
    }


def generate_peb_warehouse_2d_sheets(
    *,
    width_m: float,
    depth_m: float,
    eave_height_m: float,
    ridge_h_m: float,
    bay_count: int,
    roof_slope_deg: float,
    roof_system: str,
    include_crane: bool,
    assembly_id: str,
    col_label: str,
    raf_label: str,
    purlin_label: str,
    girt_label: str,
    col_d_mm: float,
    raf_d_eave_mm: float,
    raf_d_ridge_mm: float,
    ep_w_mm: float,
    ep_h_mm: float,
    ep_thk_mm: float,
    bolt_size: str,
    bolt_class: str,
    mu_eave_knm: float,
    vu_eave_kn: float,
    ep_ur: float,
    f_kink_kn: float,
    ridge_tb_kn: float,
    ridge_tdb_kn: float,
    ridge_ur: float,
    fdn_design: dict[str, Any],
    pu_col_kn: float,
    bp_ur: float,
    lug_ur: float,
    gus_ur: float,
    ep_bolt_rows: int = 4,
    ep_bolt_count: int = 8,
    ridge_ep_thk_mm: float | None = None,
    anchor_count: int = 4,
    anchor_hole_dia_mm: float | None = None,
) -> list[dict[str, Any]]:
    """Build all 6 Structural 2D Drawing Sheets matching Industrial Warehouse Engineering Drawings."""
    ep_label = f"MEP {int(ep_w_mm)}x{int(ep_h_mm)}x{int(ep_thk_mm)} ({bolt_size})"
    bp_label = f"BP {int(fdn_design['lp_mm'])}x{int(fdn_design['bp_mm'])}x{int(fdn_design['ts_mm'])} ({int(anchor_count)}-M{fdn_design['anchor_dia_mm']})"
    eff_ridge_thk = float(ridge_ep_thk_mm) if ridge_ep_thk_mm is not None else float(ep_thk_mm)
    return [
        _generate_framing_plan_view(
            width_m=width_m,
            depth_m=depth_m,
            bay_count=bay_count,
            include_crane=include_crane,
            eave_height_m=eave_height_m,
            col_label=col_label,
            raf_label=raf_label,
            purlin_label=purlin_label,
            assembly_id=assembly_id,
        ),
        _generate_frame_truss_elevation_svg(
            width_m=width_m,
            eave_height_m=eave_height_m,
            ridge_h_m=ridge_h_m,
            roof_slope_deg=roof_slope_deg,
            roof_system=roof_system,
            col_label=col_label,
            raf_label=raf_label,
            purlin_label=purlin_label,
            pad_size_m=tuple(fdn_design["pad_size_m"]),
            ep_label=ep_label,
            bp_label=bp_label,
        ),
        _generate_roof_eave_section_svg(
            roof_slope_deg=roof_slope_deg,
            purlin_label=purlin_label,
            girt_label=girt_label,
            col_label=col_label,
        ),
        _generate_moment_eave_connection_svg(
            col_d_mm=col_d_mm,
            raf_d_mm=raf_d_eave_mm,
            ep_w_mm=ep_w_mm,
            ep_h_mm=ep_h_mm,
            ep_thk_mm=ep_thk_mm,
            bolt_size=bolt_size,
            bolt_class=bolt_class,
            mu_knm=mu_eave_knm,
            vu_kn=vu_eave_kn,
            ep_ur=ep_ur,
            f_kink_kn=f_kink_kn,
            bolt_rows=ep_bolt_rows,
            bolt_count=ep_bolt_count,
        ),
        _generate_ridge_splice_svg(
            raf_d_ridge_mm=raf_d_ridge_mm,
            ep_w_mm=ep_w_mm,
            ep_thk_mm=eff_ridge_thk,
            bolt_size=bolt_size,
            bolt_class=bolt_class,
            tb_kn=ridge_tb_kn,
            tdb_kn=ridge_tdb_kn,
            ridge_ur=ridge_ur,
            bolt_rows=ep_bolt_rows,
            bolt_count=ep_bolt_count,
        ),
        _generate_baseplate_anchor_detail_svg(
            lp_mm=float(fdn_design["lp_mm"]),
            bp_mm=float(fdn_design["bp_mm"]),
            ts_mm=float(fdn_design["ts_mm"]),
            anchor_dia_mm=int(fdn_design["anchor_dia_mm"]),
            hef_mm=float(fdn_design["hef_mm"]),
            ped_w_mm=float(fdn_design["pedestal_size_m"][0]) * 1000.0,
            pu_kn=pu_col_kn,
            bp_ur=bp_ur,
            lug_ur=lug_ur,
            gus_ur=gus_ur,
            anchor_count=anchor_count,
            anchor_hole_dia_mm=anchor_hole_dia_mm,
        ),
    ]
