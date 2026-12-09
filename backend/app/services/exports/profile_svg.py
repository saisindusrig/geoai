"""2D engineering longitudinal elevation profile SVG generator."""

from __future__ import annotations

import html
import math
from typing import Any


def generate_profile_svg(geometry_spec: dict[str, Any], *, project_name: str = "StruvoCivil Project") -> bytes:
    """Render an engineering 2D longitudinal profile SVG from geometry_spec."""
    objects = geometry_spec.get("objects") or []
    w, h = 1200, 460
    pad_l, pad_r, pad_t, pad_b = 80, 50, 65, 75
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    deck_pts: list[tuple[float, float, float]] = []
    pier_pts: list[tuple[float, float, float]] = []
    min_x, max_x = float("inf"), float("-inf")
    min_z, max_z = 0.0, 12.0

    for obj in objects:
        layer = str(obj.get("layer") or "")
        name = str(obj.get("name") or "")
        if obj.get("kind") in ("box", "extrusion"):
            cx, cy, cz = [float(v) for v in (obj.get("center") or [0, 0, 0])]
            sx, _, sz = [float(v) for v in (obj.get("size") or [1, 1, 1])]
            min_x = min(min_x, cx - sx / 2)
            max_x = max(max_x, cx + sx / 2)
            min_z = min(min_z, cz - sz / 2)
            max_z = max(max_z, cz + sz / 2)
            if layer in ("deck", "asphalt") or name.startswith("deck_slab"):
                deck_pts.append((cx, cz + sz / 2, cz - sz / 2))
        elif obj.get("kind") == "cylinder":
            s = obj.get("start") or [0, 0, 0]
            e = obj.get("end") or [0, 0, 1]
            min_x = min(min_x, float(s[0]), float(e[0]))
            max_x = max(max_x, float(s[0]), float(e[0]))
            min_z = min(min_z, float(s[2]), float(e[2]))
            max_z = max(max_z, float(s[2]), float(e[2]))
            if layer == "piers":
                pier_pts.append(((float(s[0]) + float(e[0])) / 2, min(float(s[2]), float(e[2])), max(float(s[2]), float(e[2]))))

    if not math.isfinite(min_x) or max_x <= min_x:
        min_x, max_x = -100.0, 100.0
    if max_z <= min_z:
        max_z = min_z + 10.0
    z_pad = max(2.0, (max_z - min_z) * 0.15)
    z0_plot, z1_plot = min_z - z_pad, max_z + z_pad

    def tx(x: float) -> float:
        return pad_l + (x - min_x) / max(1e-3, max_x - min_x) * plot_w

    def tz(z: float) -> float:
        return pad_t + plot_h - (z - z0_plot) / max(1e-3, z1_plot - z0_plot) * plot_h

    deck_pts.sort(key=lambda t: t[0])
    top_poly = " ".join(f"{tx(x):.1f},{tz(zt):.1f}" for x, zt, _ in deck_pts)
    bot_poly = " ".join(f"{tx(x):.1f},{tz(zb):.1f}" for x, _, zb in reversed(deck_pts))

    ground_y = tz(0.0)
    span_len = round(max_x - min_x, 1)
    safe_title = html.escape(project_name)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#0f172a"/>',
        f'<text x="{pad_l}" y="34" fill="#f8fafc" font-family="Arial, sans-serif" font-size="18" font-weight="bold">{safe_title} — Longitudinal Elevation Profile</text>',
        f'<text x="{pad_l}" y="52" fill="#94a3b8" font-family="Arial, sans-serif" font-size="12">Total Projected Span: {span_len} m | Elevation Range: {round(min_z, 1)} m to {round(max_z, 1)} m | Preliminary Concept Drawing</text>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#1e293b" stroke="#334155" stroke-width="1"/>',
    ]

    # Grid lines
    for gi in range(6):
        gx = pad_l + gi * plot_w / 5.0
        st_m = round(gi * span_len / 5.0, 0)
        parts.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t + plot_h}" stroke="#334155" stroke-dasharray="4 4"/>')
        parts.append(f'<text x="{gx:.1f}" y="{pad_t + plot_h + 20}" fill="#94a3b8" font-family="monospace" font-size="11" text-anchor="middle">{int(st_m)} m</text>')

    for zi in range(5):
        zv = z0_plot + zi * (z1_plot - z0_plot) / 4.0
        zy = tz(zv)
        parts.append(f'<line x1="{pad_l}" y1="{zy:.1f}" x2="{pad_l + plot_w}" y2="{zy:.1f}" stroke="#334155" stroke-dasharray="4 4"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{zy + 4:.1f}" fill="#94a3b8" font-family="monospace" font-size="11" text-anchor="end">{zv:.1f} m</text>')

    # Ground line
    parts.append(f'<line x1="{pad_l}" y1="{ground_y:.1f}" x2="{pad_l + plot_w}" y2="{ground_y:.1f}" stroke="#22c55e" stroke-width="2"/>')
    parts.append(f'<text x="{pad_l + 8}" y="{ground_y - 6:.1f}" fill="#22c55e" font-family="Arial, sans-serif" font-size="11">Ground Datum (0.0 m)</text>')

    # Piers
    for px, zb, zt in pier_pts:
        x_px = tx(px)
        parts.append(f'<rect x="{x_px - 3:.1f}" y="{tz(zt):.1f}" width="6" height="{max(2.0, tz(zb) - tz(zt)):.1f}" fill="#94a3b8" stroke="#cbd5e1" stroke-width="0.5"/>')

    # Deck polygon
    if deck_pts:
        parts.append(f'<polygon points="{top_poly} {bot_poly}" fill="#38bdf8" fill-opacity="0.35" stroke="#38bdf8" stroke-width="2"/>')

    parts.append(f'<text x="{w - pad_r}" y="{h - 18}" fill="#64748b" font-family="Arial, sans-serif" font-size="11" text-anchor="end">StruvoCivil Preliminary Engineering Drawing — Not for Construction</text>')
    parts.append("</svg>")
    return "\n".join(parts).encode("utf-8")
