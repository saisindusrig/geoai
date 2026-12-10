"""Composable parametric 3D primitive & assembly builders for universal_compiler."""

from __future__ import annotations

import math
from typing import Any

from app.services.design.layer_taxonomy import classify_layer


def _round3(vec: tuple[float, ...] | list[float]) -> list[float]:
    return [round(float(v), 4) for v in vec]


def prim_box(
    name: str,
    layer: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    rotation_deg: tuple[float, float, float] | None = None,
    parent_id: str | None = None,
    quantity_included: bool | None = None,
    volume_factor: float = 1.0,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = classify_layer(layer)
    obj: dict[str, Any] = {
        "kind": "box",
        "name": name,
        "layer": layer,
        "structural_tier": spec.tier,
        "layer_group": spec.group,
        "material_family": spec.material_family,
        "parent_id": parent_id,
        "center": _round3(center),
        "size": [max(0.02, round(float(v), 4)) for v in size],
        "rotation_z_deg": round(float(rotation_z_deg), 3),
        "rgba": list(spec.rgba),
        "material": spec.material_dict(),
        "quantity_included": spec.quantity_included if quantity_included is None else quantity_included,
        "volume_factor": volume_factor,
    }
    if rotation_deg is not None:
        obj["rotation_deg"] = _round3(rotation_deg)
    if meta:
        obj["metadata"] = dict(meta)
    return obj


def prim_cylinder(
    name: str,
    layer: str,
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    radius_m: float,
    *,
    parent_id: str | None = None,
    quantity_included: bool | None = None,
    volume_factor: float = 1.0,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = classify_layer(layer)
    obj: dict[str, Any] = {
        "kind": "cylinder",
        "name": name,
        "layer": layer,
        "structural_tier": spec.tier,
        "layer_group": spec.group,
        "material_family": spec.material_family,
        "parent_id": parent_id,
        "start": _round3(start),
        "end": _round3(end),
        "radius_m": max(0.015, round(float(radius_m), 4)),
        "rgba": list(spec.rgba),
        "material": spec.material_dict(),
        "quantity_included": spec.quantity_included if quantity_included is None else quantity_included,
        "volume_factor": volume_factor,
    }
    if meta:
        obj["metadata"] = dict(meta)
    return obj


def polygon_area_xy(footprint_xy: list[list[float]] | list[tuple[float, float]]) -> float:
    if len(footprint_xy) < 3:
        return 0.0
    area = 0.0
    n = len(footprint_xy)
    for i in range(n):
        x1, y1 = footprint_xy[i][0], footprint_xy[i][1]
        x2, y2 = footprint_xy[(i + 1) % n][0], footprint_xy[(i + 1) % n][1]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def prim_extrusion(
    name: str,
    layer: str,
    footprint_xy: list[tuple[float, float]],
    height_m: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    rotation_z_deg: float = 0.0,
    rotation_deg: tuple[float, float, float] | None = None,
    parent_id: str | None = None,
    quantity_included: bool | None = None,
    volume_factor: float = 1.0,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = classify_layer(layer)
    xs = [float(p[0]) for p in footprint_xy]
    ys = [float(p[1]) for p in footprint_xy]
    w = max(0.05, round(max(xs) - min(xs), 4)) if xs else 1.0
    d = max(0.05, round(max(ys) - min(ys), 4)) if ys else 1.0
    h = max(0.03, round(float(height_m), 4))
    obj: dict[str, Any] = {
        "kind": "extrusion",
        "name": name,
        "layer": layer,
        "structural_tier": spec.tier,
        "layer_group": spec.group,
        "material_family": spec.material_family,
        "parent_id": parent_id,
        "center": _round3(center),
        "size": [w, d, h],
        "footprint_xy": [[round(float(x), 4), round(float(y), 4)] for x, y in footprint_xy],
        "height_m": h,
        "rotation_z_deg": round(float(rotation_z_deg), 3),
        "rgba": list(spec.rgba),
        "material": spec.material_dict(),
        "quantity_included": spec.quantity_included if quantity_included is None else quantity_included,
        "volume_factor": volume_factor,
    }
    if rotation_deg is not None:
        obj["rotation_deg"] = _round3(rotation_deg)
    if meta:
        obj["metadata"] = dict(meta)
    return obj


def build_batched_rebar_cage(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    rotation_deg: tuple[float, float, float] | None = None,
    parent_id: str | None = None,
    bar_radius_m: float = 0.022,
    cover_m: float = 0.05,
    include_seismic_hooks: bool = True,
    include_l_hooks: bool = False,
    bar_dia_mm: int = 20,
    stirrup_dia_mm: int = 10,
) -> dict[str, Any]:
    """Mathematically accurate 3D rectangular rebar cage (exact cover, 8 main bars, 135-deg seismic stirrup hooks, optional 90-deg L-bent dowels)."""
    sx, sy, sz = (max(0.2, float(v)) for v in size)
    cov_x = min(cover_m, sx * 0.16)
    cov_y = min(cover_m, sy * 0.16)
    cov_z = min(cover_m, sz * 0.16)
    hx, hy, hz = max(0.05, sx * 0.5 - cov_x), max(0.05, sy * 0.5 - cov_y), max(0.05, sz * 0.5 - cov_z)
    cx, cy, cz = center
    rz = math.radians(rotation_deg[2] if rotation_deg else rotation_z_deg)
    ry = math.radians(rotation_deg[1] if rotation_deg else 0.0)
    rx = math.radians(rotation_deg[0] if rotation_deg else 0.0)
    cz_r, sz_r = math.cos(rz), math.sin(rz)
    cy_r, sy_r = math.cos(ry), math.sin(ry)
    cx_r, sx_r = math.cos(rx), math.sin(rx)

    def xform(lx: float, ly: float, lz: float) -> list[float]:
        # Apply Rx -> Ry -> Rz then translate
        y1, z1 = ly * cx_r - lz * sx_r, ly * sx_r + lz * cx_r
        x2, z2 = lx * cy_r + z1 * sy_r, -lx * sy_r + z1 * cy_r
        x3, y3 = x2 * cz_r - y1 * sz_r, x2 * sz_r + y1 * cz_r
        return [round(cx + x3, 3), round(cy + y3, 3), round(cz + z2, 3)]

    def _stirrup_fractions(span_len: float) -> list[float]:
        # Dense confinement stirrups near both ends (plastic hinge zones) + uniform mid-span spacing
        n_mid = max(3, min(10, int(round(span_len / 1.1))))
        fracs = {-0.46, -0.38, 0.38, 0.46}
        for i in range(n_mid):
            t = -0.30 + 0.60 * (i / max(1, n_mid - 1))
            fracs.add(round(t, 3))
        return sorted(fracs)

    segments: list[dict[str, Any]] = []
    seismic_hook_count = 0
    l_hook_count = 0
    if sz >= sx and sz >= sy:
        # Vertical member (column / rectangular pier / pylon)
        member_axis = "Z"
        bar_xy = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy), (0.0, -hy), (0.0, hy), (-hx, 0.0), (hx, 0.0)]
        l_leg = min(0.32, max(0.16, min(hx, hy) * 0.55))
        for dx, dy in bar_xy:
            segments.append({"kind": "cylinder", "start": xform(dx, dy, -hz), "end": xform(dx, dy, hz), "radius_m": bar_radius_m})
            if include_l_hooks:
                mag = math.hypot(dx, dy) or 1.0
                ox, oy = (dx / mag) * l_leg, (dy / mag) * l_leg
                segments.append({"kind": "cylinder", "start": xform(dx, dy, -hz), "end": xform(dx + ox, dy + oy, -hz), "radius_m": bar_radius_m})
                l_hook_count += 1
        fracs = _stirrup_fractions(sz)
        hook_len = min(0.16, min(hx, hy) * 0.42)
        for ri, frac in enumerate(fracs):
            lz = sz * frac
            corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
            for idx in range(4):
                p1, p2 = corners[idx], corners[(idx + 1) % 4]
                segments.append({"kind": "cylinder", "start": xform(p1[0], p1[1], lz), "end": xform(p2[0], p2[1], lz), "radius_m": bar_radius_m * 0.68})
            if include_seismic_hooks:
                # Alternating corner 135-degree inward seismic hook into confined concrete core
                c_pt = corners[ri % 4]
                in_x = -math.copysign(hook_len * 0.707, c_pt[0])
                in_y = -math.copysign(hook_len * 0.707, c_pt[1])
                segments.append({"kind": "cylinder", "start": xform(c_pt[0], c_pt[1], lz), "end": xform(c_pt[0] + in_x, c_pt[1] + in_y, lz), "radius_m": bar_radius_m * 0.64})
                seismic_hook_count += 1
        ring_count = len(fracs)
    elif sy >= sx:
        # Transverse member along Y (pier cap / Y-beam)
        member_axis = "Y"
        bar_xz = [(-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz), (0.0, -hz), (0.0, hz), (-hx, 0.0), (hx, 0.0)]
        for dx, dz in bar_xz:
            segments.append({"kind": "cylinder", "start": xform(dx, -hy, dz), "end": xform(dx, hy, dz), "radius_m": bar_radius_m})
        fracs = _stirrup_fractions(sy)
        hook_len = min(0.16, min(hx, hz) * 0.42)
        for ri, frac in enumerate(fracs):
            ly = sy * frac
            corners = [(-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz)]
            for idx in range(4):
                p1, p2 = corners[idx], corners[(idx + 1) % 4]
                segments.append({"kind": "cylinder", "start": xform(p1[0], ly, p1[1]), "end": xform(p2[0], ly, p2[1]), "radius_m": bar_radius_m * 0.68})
            if include_seismic_hooks:
                c_pt = corners[ri % 4]
                in_x = -math.copysign(hook_len * 0.707, c_pt[0])
                in_z = -math.copysign(hook_len * 0.707, c_pt[1])
                segments.append({"kind": "cylinder", "start": xform(c_pt[0], ly, c_pt[1]), "end": xform(c_pt[0] + in_x, ly, c_pt[1] + in_z), "radius_m": bar_radius_m * 0.64})
                seismic_hook_count += 1
        ring_count = len(fracs)
    else:
        # Longitudinal member along X (box web / X-beam / plinth beam)
        member_axis = "X"
        bar_yz = [(-hy, -hz), (hy, -hz), (hy, hz), (-hy, hz), (0.0, -hz), (0.0, hz), (-hy, 0.0), (hy, 0.0)]
        for dy, dz in bar_yz:
            segments.append({"kind": "cylinder", "start": xform(-hx, dy, dz), "end": xform(hx, dy, dz), "radius_m": bar_radius_m})
        fracs = _stirrup_fractions(sx)
        hook_len = min(0.16, min(hy, hz) * 0.42)
        for ri, frac in enumerate(fracs):
            lx = sx * frac
            corners = [(-hy, -hz), (hy, -hz), (hy, hz), (-hy, hz)]
            for idx in range(4):
                p1, p2 = corners[idx], corners[(idx + 1) % 4]
                segments.append({"kind": "cylinder", "start": xform(lx, p1[0], p1[1]), "end": xform(lx, p2[0], p2[1]), "radius_m": bar_radius_m * 0.68})
            if include_seismic_hooks:
                c_pt = corners[ri % 4]
                in_y = -math.copysign(hook_len * 0.707, c_pt[0])
                in_z = -math.copysign(hook_len * 0.707, c_pt[1])
                segments.append({"kind": "cylinder", "start": xform(lx, c_pt[0], c_pt[1]), "end": xform(lx, c_pt[0] + in_y, c_pt[1] + in_z), "radius_m": bar_radius_m * 0.64})
                seismic_hook_count += 1
        ring_count = len(fracs)

    return prim_box(
        name,
        "rebar_cages",
        center,
        (hx * 2.0, hy * 2.0, hz * 2.0),
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rotation_deg,
        parent_id=parent_id,
        quantity_included=False,
        meta={
            "batched_segments": segments,
            "internal_detail": True,
            "rebar_bar_count": 8,
            "stirrup_rings": ring_count,
            "seismic_hooks_135": seismic_hook_count,
            "l_hooks_90": l_hook_count,
            "bar_dia_mm": bar_dia_mm,
            "stirrup_dia_mm": stirrup_dia_mm,
            "member_axis": member_axis,
            "cover_m": cover_m,
        },
    )


def build_circular_column_cage(
    name: str,
    center_xy: tuple[float, float],
    z_bottom: float,
    z_top: float,
    column_radius_m: float,
    *,
    cover_m: float = 0.05,
    starter_dowel_m: float = 0.45,
    n_bars: int = 10,
    bar_radius_m: float = 0.022,
) -> dict[str, Any]:
    """Mathematically accurate circular pier/column rebar cage (exact cover, circumferential bars, closed circular hoops + dowels)."""
    cx, cy = center_xy
    r = max(0.12, column_radius_m - min(cover_m, column_radius_m * 0.22))
    z_dowel_top = z_top + max(0.15, starter_dowel_m)
    height = max(0.5, z_dowel_top - z_bottom)
    cz = (z_bottom + z_dowel_top) * 0.5

    segments: list[dict[str, Any]] = []
    l_leg = min(0.32, max(0.18, r * 0.42))
    for bi in range(n_bars):
        ang = (2.0 * math.pi * bi) / n_bars
        ca, sa = math.cos(ang), math.sin(ang)
        bx, by = round(cx + r * ca, 3), round(cy + r * sa, 3)
        z_bot = round(z_bottom + 0.08, 3)
        z_top_d = round(z_dowel_top, 3)
        segments.append({
            "kind": "cylinder",
            "start": [bx, by, z_bot],
            "end": [bx, by, z_top_d],
            "radius_m": bar_radius_m,
        })
        # 90-deg radially splayed L-bent anchorage legs at bottom (into pile cap) and top (into pier cap)
        lx_out, ly_out = round(cx + (r + l_leg) * ca, 3), round(cy + (r + l_leg) * sa, 3)
        segments.append({"kind": "cylinder", "start": [bx, by, z_bot], "end": [lx_out, ly_out, z_bot], "radius_m": bar_radius_m})
        segments.append({"kind": "cylinder", "start": [bx, by, z_top_d], "end": [lx_out, ly_out, z_top_d], "radius_m": bar_radius_m})

    # Circular confinement hoops (denser at bottom & top plastic hinge zones) + 135-deg inward lock-hooks
    clear_h = max(0.4, z_top - z_bottom - 0.16)
    n_mid = max(4, min(10, int(round(clear_h / 0.75))))
    z_levels = sorted({
        round(z_bottom + 0.12, 3),
        round(z_bottom + 0.35, 3),
        round(z_top - 0.35, 3),
        round(z_top - 0.12, 3),
        *[round(z_bottom + 0.12 + clear_h * (i / max(1, n_mid - 1)), 3) for i in range(n_mid)],
    })
    ring_sides = 10
    hook_in = min(0.18, r * 0.32)
    for zi, zl in enumerate(z_levels):
        for si in range(ring_sides):
            a0 = (2.0 * math.pi * si) / ring_sides
            a1 = (2.0 * math.pi * ((si + 1) % ring_sides)) / ring_sides
            segments.append({
                "kind": "cylinder",
                "start": [round(cx + (r + 0.014) * math.cos(a0), 3), round(cy + (r + 0.014) * math.sin(a0), 3), zl],
                "end": [round(cx + (r + 0.014) * math.cos(a1), 3), round(cy + (r + 0.014) * math.sin(a1), 3), zl],
                "radius_m": bar_radius_m * 0.64,
            })
        # Staggered 135-deg seismic lock hook into circular core
        ha = (2.0 * math.pi * (zi % ring_sides)) / ring_sides
        hx0, hy0 = round(cx + (r + 0.014) * math.cos(ha), 3), round(cy + (r + 0.014) * math.sin(ha), 3)
        hx1, hy1 = round(cx + (r - hook_in) * math.cos(ha + 0.35), 3), round(cy + (r - hook_in) * math.sin(ha + 0.35), 3)
        segments.append({"kind": "cylinder", "start": [hx0, hy0, zl], "end": [hx1, hy1, zl], "radius_m": bar_radius_m * 0.60})

    return prim_box(
        name,
        "rebar_cages",
        (cx, cy, cz),
        (r * 2.08, r * 2.08, height),
        quantity_included=False,
        meta={
            "batched_segments": segments,
            "internal_detail": True,
            "circular_pier_cage": True,
            "rebar_bar_count": n_bars,
            "hoop_rings": len(z_levels),
            "seismic_hooks_135": len(z_levels),
            "l_hooks_90": n_bars * 2,
            "bar_dia_mm": 25,
            "stirrup_dia_mm": 12,
            "cover_m": cover_m,
        },
    )


def build_rebar_mat(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    rotation_deg: tuple[float, float, float] | None = None,
    cover_m: float = 0.05,
    bar_radius_m: float = 0.018,
    max_bars_per_dir: int = 8,
    double_layer: bool = True,
) -> dict[str, Any]:
    """Mathematically accurate 2-way orthogonal rebar mesh (top+bottom for slabs/caps/rafts, or front+back for walls/abutments)."""
    sx, sy, sz = (max(0.16, float(v)) for v in size)
    cov_x = min(cover_m, sx * 0.16)
    cov_y = min(cover_m, sy * 0.16)
    cov_z = min(cover_m, sz * 0.18)
    hx, hy, hz = max(0.04, sx * 0.5 - cov_x), max(0.04, sy * 0.5 - cov_y), max(0.04, sz * 0.5 - cov_z)
    cx, cy, cz = center
    rz = math.radians(rotation_deg[2] if rotation_deg else rotation_z_deg)
    ry = math.radians(rotation_deg[1] if rotation_deg else 0.0)
    rx = math.radians(rotation_deg[0] if rotation_deg else 0.0)
    cz_r, sz_r = math.cos(rz), math.sin(rz)
    cy_r, sy_r = math.cos(ry), math.sin(ry)
    cx_r, sx_r = math.cos(rx), math.sin(rx)

    def xform(lx: float, ly: float, lz: float) -> list[float]:
        y1, z1 = ly * cx_r - lz * sx_r, ly * sx_r + lz * cx_r
        x2, z2 = lx * cy_r + z1 * sy_r, -lx * sy_r + z1 * cy_r
        x3, y3 = x2 * cz_r - y1 * sz_r, x2 * sz_r + y1 * cz_r
        return [round(cx + x3, 3), round(cy + y3, 3), round(cz + z2, 3)]

    segments: list[dict[str, Any]] = []
    # Determine thin axis (Z = horizontal slab/cap/raft; X or Y = vertical wall/abutment)
    if sz <= sx and sz <= sy:
        nx = max(3, min(max_bars_per_dir, int(round(sy / 1.1)) + 1))
        ny = max(3, min(max_bars_per_dir, int(round(sx / 1.1)) + 1))
        z_layers = (-hz, hz) if (double_layer and sz >= 0.18) else (0.0,)
        for lz in z_layers:
            for i in range(nx):
                ly = -hy + (2.0 * hy) * (i / max(1, nx - 1))
                segments.append({"kind": "cylinder", "start": xform(-hx, ly, lz), "end": xform(hx, ly, lz), "radius_m": bar_radius_m})
            for j in range(ny):
                lx = -hx + (2.0 * hx) * (j / max(1, ny - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, -hy, lz + (0.015 if lz < 0 else -0.015)), "end": xform(lx, hy, lz + (0.015 if lz < 0 else -0.015)), "radius_m": bar_radius_m * 0.9})
        # Vertical corner tie pins between top & bottom mat
        if len(z_layers) == 2:
            for px in (-hx, hx):
                for py in (-hy, hy):
                    segments.append({"kind": "cylinder", "start": xform(px, py, -hz), "end": xform(px, py, hz), "radius_m": bar_radius_m * 0.75})
    elif sx <= sy:
        # Vertical wall thin in X (e.g., bridge abutment stem / W shear wall)
        n_vert = max(3, min(max_bars_per_dir, int(round(sy / 1.0)) + 1))
        n_horiz = max(3, min(max_bars_per_dir, int(round(sz / 0.9)) + 1))
        x_layers = (-hx, hx) if (double_layer and sx >= 0.24) else (0.0,)
        for lx in x_layers:
            for i in range(n_vert):
                ly = -hy + (2.0 * hy) * (i / max(1, n_vert - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, ly, -hz), "end": xform(lx, ly, hz), "radius_m": bar_radius_m})
            for j in range(n_horiz):
                lz = -hz + (2.0 * hz) * (j / max(1, n_horiz - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, -hy, lz), "end": xform(lx, hy, lz), "radius_m": bar_radius_m * 0.85})
    else:
        # Vertical wall thin in Y (e.g., N/S shear core wall / wingwall)
        n_vert = max(3, min(max_bars_per_dir, int(round(sx / 1.0)) + 1))
        n_horiz = max(3, min(max_bars_per_dir, int(round(sz / 0.9)) + 1))
        y_layers = (-hy, hy) if (double_layer and sy >= 0.24) else (0.0,)
        for ly in y_layers:
            for i in range(n_vert):
                lx = -hx + (2.0 * hx) * (i / max(1, n_vert - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, ly, -hz), "end": xform(lx, ly, hz), "radius_m": bar_radius_m})
            for j in range(n_horiz):
                lz = -hz + (2.0 * hz) * (j / max(1, n_horiz - 1))
                segments.append({"kind": "cylinder", "start": xform(-hx, ly, lz), "end": xform(hx, ly, lz), "radius_m": bar_radius_m * 0.85})

    return prim_box(
        name,
        "rebar_cages",
        center,
        (hx * 2.0, hy * 2.0, hz * 2.0),
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rotation_deg,
        quantity_included=False,
        meta={"batched_segments": segments, "internal_detail": True, "rebar_mat": True, "double_layer": double_layer, "cover_m": cover_m},
    )


def build_helical_pile_cage(
    name: str,
    center_xy: tuple[float, float],
    z_bottom: float,
    z_top: float,
    pile_radius_m: float,
    *,
    starter_dowel_m: float = 0.55,
    bar_radius_m: float = 0.022,
    cover_m: float = 0.075,
) -> dict[str, Any]:
    """Single batched cylindrical helical rebar cage (75mm pile cover) + starter dowels for EVERY bored cast-in-situ pile."""
    cx, cy = center_xy
    r = max(0.12, pile_radius_m - min(cover_m, pile_radius_m * 0.24))
    z_dowel_top = z_top + max(0.25, starter_dowel_m)
    height = max(0.5, z_dowel_top - z_bottom)
    cz = (z_bottom + z_dowel_top) * 0.5

    segments: list[dict[str, Any]] = []
    n_bars = 8
    l_leg = min(0.32, max(0.18, r * 0.45))
    for bi in range(n_bars):
        ang = (2.0 * math.pi * bi) / n_bars
        ca, sa = math.cos(ang), math.sin(ang)
        bx, by = round(cx + r * ca, 3), round(cy + r * sa, 3)
        z_top_d = round(z_dowel_top, 3)
        segments.append({
            "kind": "cylinder",
            "start": [bx, by, round(z_bottom + 0.12, 3)],
            "end": [bx, by, z_top_d],
            "radius_m": bar_radius_m,
        })
        # Radially splayed 90-deg L-bent starter dowel anchorage into pile cap
        segments.append({
            "kind": "cylinder",
            "start": [bx, by, z_top_d],
            "end": [round(cx + (r + l_leg) * ca, 3), round(cy + (r + l_leg) * sa, 3), z_top_d],
            "radius_m": bar_radius_m,
        })

    # Smooth 7-turn helical spiral confinement along full pile shaft
    spiral_turns = 7
    steps = spiral_turns * 7
    shaft_len = max(0.4, z_top - z_bottom - 0.24)
    prev_pt: list[float] | None = None
    for si in range(steps + 1):
        t = si / steps
        ang = t * spiral_turns * 2.0 * math.pi
        pt = [
            round(cx + (r + 0.015) * math.cos(ang), 3),
            round(cy + (r + 0.015) * math.sin(ang), 3),
            round(z_bottom + 0.12 + t * shaft_len, 3),
        ]
        if prev_pt is not None:
            segments.append({"kind": "cylinder", "start": prev_pt, "end": pt, "radius_m": bar_radius_m * 0.6})
        prev_pt = pt

    return prim_box(
        name,
        "rebar_cages",
        (cx, cy, cz),
        (r * 2.1, r * 2.1, height),
        quantity_included=False,
        meta={
            "batched_segments": segments,
            "internal_detail": True,
            "helical_pile_cage": True,
            "starter_dowels": n_bars,
            "l_hooks_90": n_bars,
            "bar_dia_mm": 25,
            "stirrup_dia_mm": 10,
            "cover_m": cover_m,
        },
    )


def build_pt_anchorage_assembly(
    prefix: str,
    anchor_pos: tuple[float, float, float],
    dir_x: float,
    *,
    rotation_z_deg: float = 0.0,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    """Mathematically accurate Post-Tensioning (PT) anchorage zone: concrete blister, steel bearing plate, trumpet cone & bursting spiral."""
    ax, ay, az = anchor_pos
    sign = 1.0 if dir_x >= 0 else -1.0
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(ax + lx * c - ly * s, 3),
            round(ay + lx * s + ly * c, 3),
            round(az + lz, 3),
        )

    objs: list[dict[str, Any]] = []
    # 1. Concrete anchorage blister / end-block
    objs.append(
        prim_box(
            f"{prefix}_blister",
            "diaphragms",
            world_pt(sign * 0.45, 0.0, 0.0),
            (0.95, 0.72, 0.82),
            rotation_z_deg=rotation_z_deg,
            meta={"pt_anchorage_zone": True, "internal_detail": True},
        )
    )
    # 2. Heavy steel anchorage bearing plate (380x380x45 mm)
    objs.append(
        prim_box(
            f"{prefix}_bearing_plate",
            "base_plates",
            world_pt(sign * 0.04, 0.0, 0.0),
            (0.06, 0.42, 0.42),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={"pt_bearing_plate": True, "internal_detail": True},
        )
    )
    # 3. PT trumpet cone & anchor head
    objs.append(
        prim_cylinder(
            f"{prefix}_trumpet",
            "pt_ducts",
            world_pt(0.0, 0.0, 0.0),
            world_pt(sign * 0.75, 0.0, 0.0),
            0.095,
            quantity_included=False,
            meta={"pt_trumpet": True, "internal_detail": True},
        )
    )
    # 4. Helical bursting-reinforcement spiral + orthogonal splitting grid behind bearing plate
    if include_rebar:
        segs: list[dict[str, Any]] = []
        turns = 5
        steps = turns * 8
        spiral_r = 0.21
        spiral_len = 0.68
        prev: list[float] | None = None
        for si in range(steps + 1):
            t = si / steps
            ang = t * turns * 2.0 * math.pi
            lx = sign * (0.10 + t * spiral_len)
            ly = spiral_r * math.cos(ang)
            lz = spiral_r * math.sin(ang)
            pt = list(world_pt(lx, ly, lz))
            if prev is not None:
                segs.append({"kind": "cylinder", "start": prev, "end": pt, "radius_m": 0.012})
            prev = pt
        # 3 orthogonal splitting-stress grid frames behind spiral
        for gx in (0.28, 0.52, 0.76):
            lx = sign * gx
            for oz in (-0.28, 0.28):
                segs.append({"kind": "cylinder", "start": list(world_pt(lx, -0.28, oz)), "end": list(world_pt(lx, 0.28, oz)), "radius_m": 0.012})
            for oy in (-0.28, 0.28):
                segs.append({"kind": "cylinder", "start": list(world_pt(lx, oy, -0.28)), "end": list(world_pt(lx, oy, 0.28)), "radius_m": 0.012})
        objs.append(
            prim_box(
                f"{prefix}_bursting_rebar",
                "rebar_cages",
                world_pt(sign * 0.45, 0.0, 0.0),
                (0.75, 0.60, 0.60),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": segs,
                    "internal_detail": True,
                    "pt_bursting_spiral": True,
                    "bar_dia_mm": 12,
                    "stirrup_dia_mm": 12,
                    "cover_m": 0.05,
                },
            )
        )
    return objs


def build_pier_diaphragm_with_manhole(
    prefix: str,
    center: tuple[float, float, float],
    width_y: float,
    height_z: float,
    thickness_x: float = 0.65,
    *,
    rotation_z_deg: float = 0.0,
    manhole_w: float = 1.2,
    manhole_h: float = 1.5,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    """Solid internal pier-line concrete diaphragm framed around a central inspection manhole opening + perimeter trimmer rebar."""
    cx, cy, cz = center
    wy = max(2.4, float(width_y))
    hz = max(1.2, float(height_z))
    tx = max(0.35, float(thickness_x))
    mw = min(manhole_w, wy * 0.36)
    mh = min(manhole_h, hz * 0.62)
    cheek_w = max(0.45, (wy - mw) * 0.5)
    sill_h = max(0.22, (hz - mh) * 0.45)
    head_h = max(0.22, hz - mh - sill_h)

    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(cx + lx * c - ly * s, 3),
            round(cy + lx * s + ly * c, 3),
            round(cz + lz, 3),
        )

    objs: list[dict[str, Any]] = [
        # Left & right diaphragm cheek walls flanking the manhole
        prim_box(
            f"{prefix}_cheek_l",
            "diaphragms",
            world_pt(0.0, -(mw * 0.5 + cheek_w * 0.5), 0.0),
            (tx, cheek_w, hz),
            rotation_z_deg=rotation_z_deg,
            meta={"pier_diaphragm": True, "has_inspection_manhole": True},
        ),
        prim_box(
            f"{prefix}_cheek_r",
            "diaphragms",
            world_pt(0.0, (mw * 0.5 + cheek_w * 0.5), 0.0),
            (tx, cheek_w, hz),
            rotation_z_deg=rotation_z_deg,
            meta={"pier_diaphragm": True, "has_inspection_manhole": True},
        ),
        # Bottom threshold & top header framing the inspection manhole
        prim_box(
            f"{prefix}_manhole_sill",
            "diaphragms",
            world_pt(0.0, 0.0, -hz * 0.5 + sill_h * 0.5),
            (tx, mw, sill_h),
            rotation_z_deg=rotation_z_deg,
            meta={"pier_diaphragm": True, "manhole_frame": True},
        ),
        prim_box(
            f"{prefix}_manhole_head",
            "diaphragms",
            world_pt(0.0, 0.0, hz * 0.5 - head_h * 0.5),
            (tx, mw, head_h),
            rotation_z_deg=rotation_z_deg,
            meta={"pier_diaphragm": True, "manhole_frame": True},
        ),
    ]

    if include_rebar:
        segs: list[dict[str, Any]] = []
        fx = max(0.06, tx * 0.5 - 0.05)
        ym = mw * 0.5 + 0.06
        zm_bot = -hz * 0.5 + sill_h - 0.06
        zm_top = hz * 0.5 - head_h + 0.06
        # Double-curtain manhole perimeter trimmer bars + diagonal corner crack-control bars (strictly inside concrete cover)
        z_lim = hz * 0.44
        for lx in (-fx, fx):
            # Vertical jamb trimmers
            for sy_sign in (-1.0, 1.0):
                segs.append({"kind": "cylinder", "start": list(world_pt(lx, sy_sign * ym, -z_lim)), "end": list(world_pt(lx, sy_sign * ym, z_lim)), "radius_m": 0.016})
                segs.append({"kind": "cylinder", "start": list(world_pt(lx, sy_sign * (ym + 0.14), -z_lim)), "end": list(world_pt(lx, sy_sign * (ym + 0.14), z_lim)), "radius_m": 0.014})
            # Horizontal lintel & sill trimmers
            for lz in (zm_bot, zm_top):
                lz_c = max(-z_lim, min(z_lim, lz))
                segs.append({"kind": "cylinder", "start": list(world_pt(lx, -wy * 0.44, lz_c)), "end": list(world_pt(lx, wy * 0.44, lz_c)), "radius_m": 0.016})
            # 45-deg diagonal corner trimmer bars strictly clamped inside [-z_lim, +z_lim]
            diag = min(0.24, max(0.10, (z_lim - abs(zm_bot)) * 0.85))
            for sy_s in (-1.0, 1.0):
                for sz_s, zc in ((-1.0, zm_bot), (1.0, zm_top)):
                    z_a = max(-z_lim, min(z_lim, zc + sz_s * diag))
                    z_b = max(-z_lim, min(z_lim, zc - sz_s * 0.03))
                    segs.append({
                        "kind": "cylinder",
                        "start": list(world_pt(lx, sy_s * (ym - 0.03), z_a)),
                        "end": list(world_pt(lx, sy_s * (ym + diag), z_b)),
                        "radius_m": 0.014,
                    })
        objs.append(
            prim_box(
                f"{prefix}_manhole_rebar",
                "rebar_cages",
                center,
                (tx * 0.9, wy * 0.92, hz * 0.92),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": segs,
                    "internal_detail": True,
                    "diaphragm_manhole_rebar": True,
                    "bar_dia_mm": 16,
                    "stirrup_dia_mm": 12,
                    "cover_m": 0.05,
                },
            )
        )
    return objs


def build_foundation_assembly(
    prefix: str,
    foundation_type: str,
    center_xy: tuple[float, float],
    ground_z: float,
    plan_size: tuple[float, float],
    depth_m: float,
    *,
    rotation_z_deg: float = 0.0,
    pile_diameter_m: float = 1.0,
    piles_per_cap: int = 4,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    cx, cy = center_xy
    pw, pd = plan_size
    objs: list[dict[str, Any]] = []
    cap_h = min(1.8, max(0.8, depth_m * 0.25))
    objs.append(
        prim_box(
            f"{prefix}_excavation",
            "excavation",
            (cx, cy, ground_z - cap_h / 2 - 0.1),
            (pw + 1.0, pd + 1.0, cap_h + 0.3),
            rotation_z_deg=rotation_z_deg,
        )
    )
    if foundation_type == "pile_group":
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - cap_h - 0.05), (pw + 0.3, pd + 0.3, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_pile_cap", "pile_caps", (cx, cy, ground_z - cap_h / 2), (pw, pd, cap_h), rotation_z_deg=rotation_z_deg))
        cols = 2 if piles_per_cap <= 4 else 3
        rows = 2
        rad = math.radians(rotation_z_deg)
        c, s = math.cos(rad), math.sin(rad)
        for ix in range(cols):
            for iy in range(rows):
                lx = (-pw * 0.32) + (pw * 0.64) * (ix / max(1, cols - 1))
                ly = (-pd * 0.32) + (pd * 0.64) * (iy / max(1, rows - 1))
                px, py = cx + lx * c - ly * s, cy + lx * s + ly * c
                objs.append(
                    prim_cylinder(
                        f"{prefix}_pile_{ix}_{iy}",
                        "piles",
                        (px, py, ground_z - depth_m),
                        (px, py, ground_z - cap_h + 0.1),
                        pile_diameter_m / 2,
                    )
                )
                if include_rebar:
                    objs.append(
                        build_helical_pile_cage(
                            f"{prefix}_pile_rebar_{ix}_{iy}",
                            (px, py),
                            ground_z - depth_m,
                            ground_z - cap_h + 0.1,
                            pile_diameter_m / 2,
                            starter_dowel_m=min(0.65, cap_h * 0.55),
                        )
                    )
        if include_rebar:
            objs.append(build_rebar_mat(f"{prefix}_cap_rebar", (cx, cy, ground_z - cap_h / 2), (pw, pd, cap_h), rotation_z_deg=rotation_z_deg, cover_m=0.075, max_bars_per_dir=7))
    elif foundation_type == "raft":
        raft_h = max(0.9, min(1.8, depth_m * 0.45))
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - raft_h - 0.05), (pw + 0.4, pd + 0.4, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_raft", "raft", (cx, cy, ground_z - raft_h / 2), (pw, pd, raft_h), rotation_z_deg=rotation_z_deg))
        if include_rebar:
            objs.append(build_rebar_mat(f"{prefix}_raft_rebar", (cx, cy, ground_z - raft_h / 2), (pw, pd, raft_h), rotation_z_deg=rotation_z_deg, cover_m=0.075, max_bars_per_dir=10))
    else:
        # Stepped footing (lower pad + upper pedestal)
        h1 = min(1.0, depth_m * 0.45)
        h2 = min(0.8, depth_m * 0.35)
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - h1 - h2 - 0.05), (pw + 0.3, pd + 0.3, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_footing_base", "footings", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_footing_step", "footings", (cx, cy, ground_z - h2 / 2), (pw * 0.65, pd * 0.65, h2), rotation_z_deg=rotation_z_deg))
        if include_rebar:
            objs.append(build_rebar_mat(f"{prefix}_footing_rebar", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg, cover_m=0.075, max_bars_per_dir=6))
            objs.append(build_batched_rebar_cage(f"{prefix}_pedestal_rebar", (cx, cy, ground_z - h2 / 2), (pw * 0.65, pd * 0.65, h2), rotation_z_deg=rotation_z_deg, cover_m=0.05))
    return objs


def build_bearing_pedestal_and_shear_keys(
    prefix: str,
    seat_center: tuple[float, float, float],
    deck_w: float,
    bearing_h: float,
    *,
    rotation_z_deg: float = 0.0,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    """Raised reinforced bearing pedestals, steel jacking pads, and concrete seismic shear keys/stoppers at a pier/abutment seat."""
    cx, cy, seat_z = seat_center
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(cx + lx * c - ly * s, 3),
            round(cy + lx * s + ly * c, 3),
            round(seat_z + lz, 3),
        )

    ped_h = 0.22
    objs: list[dict[str, Any]] = []
    for b_i, b_sign in enumerate((-1.0, 1.0)):
        by_off = b_sign * (deck_w * 0.26)
        # 1. Raised reinforced concrete bearing pedestal under bearing
        ped_center = world_pt(0.0, by_off, -ped_h * 0.5)
        objs.append(
            prim_box(
                f"{prefix}_pedestal_{b_i+1}",
                "pier_caps",
                ped_center,
                (1.15, 1.15, ped_h),
                rotation_z_deg=rotation_z_deg,
                meta={"bearing_pedestal": True},
            )
        )
        if include_rebar:
            objs.append(
                build_rebar_mat(
                    f"{prefix}_pedestal_rebar_{b_i+1}",
                    ped_center,
                    (1.15, 1.15, ped_h),
                    rotation_z_deg=rotation_z_deg,
                    cover_m=0.04,
                    max_bars_per_dir=4,
                    double_layer=False,
                )
            )
        # 2. Multi-layer pot / elastomeric bearing assembly (masonry plate + cylindrical bearing + top sole plate)
        objs.append(
            prim_box(
                f"{prefix}_bearing_masonry_plate_{b_i+1}",
                "base_plates",
                world_pt(0.0, by_off, 0.025),
                (0.86, 0.86, 0.05),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"bearing_masonry_plate": True},
            )
        )
        objs.append(
            prim_cylinder(
                f"{prefix}_bearing_{b_i+1}",
                "bearings",
                world_pt(0.0, by_off, 0.05),
                world_pt(0.0, by_off, max(0.14, bearing_h - 0.05)),
                0.34,
                meta={"elastomeric_bearing": True},
            )
        )
        objs.append(
            prim_box(
                f"{prefix}_bearing_sole_plate_{b_i+1}",
                "base_plates",
                world_pt(0.0, by_off, max(0.16, bearing_h - 0.025)),
                (0.82, 0.82, 0.05),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"bearing_sole_plate": True},
            )
        )
        # 3. Recessed steel jacking pad adjacent to bearing for future bearing replacement
        objs.append(
            prim_box(
                f"{prefix}_jacking_pad_{b_i+1}",
                "base_plates",
                world_pt(0.0, by_off - b_sign * 0.95, 0.02),
                (0.55, 0.55, 0.04),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"jacking_pocket": True},
            )
        )
        # 4. Concrete seismic shear key / transverse stopper at outer edge of pier cap
        sk_off = b_sign * (deck_w * 0.40)
        objs.append(
            prim_box(
                f"{prefix}_seismic_shear_key_{b_i+1}",
                "pier_caps",
                world_pt(0.0, sk_off, 0.28),
                (0.75, 0.45, 0.62),
                rotation_z_deg=rotation_z_deg,
                meta={"seismic_shear_key": True},
            )
        )
    return objs


def build_modular_expansion_joint(
    prefix: str,
    center: tuple[float, float, float],
    deck_w: float,
    *,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Multi-strip modular steel-finger expansion joint with twin edge beams and elastomeric seal."""
    cx, cy, cz = center
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(cx + lx * c - ly * s, 3),
            round(cy + lx * s + ly * c, 3),
            round(cz + lz, 3),
        )

    return [
        prim_box(f"{prefix}_edge_beam_a", "expansion_joints", world_pt(-0.14, 0.0, 0.01), (0.10, deck_w, 0.14), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
        prim_box(f"{prefix}_seal_strip", "expansion_joints", world_pt(0.0, 0.0, 0.02), (0.16, deck_w, 0.08), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
        prim_box(f"{prefix}_edge_beam_b", "expansion_joints", world_pt(0.14, 0.0, 0.01), (0.10, deck_w, 0.14), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
    ]


def build_approach_slab_and_embankment(
    prefix: str,
    abutment_xy: tuple[float, float],
    deck_top_z: float,
    ground_z: float,
    deck_w: float,
    outward_dir_x: float,
    *,
    rotation_z_deg: float = 0.0,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    """Buried RCC approach transition slab (w/ 2-way rebar), granular filter backfill, weep holes & graded approach embankment."""
    ax, ay = abutment_xy
    sign = 1.0 if outward_dir_x >= 0 else -1.0
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(ax + lx * c - ly * s, 3),
            round(ay + lx * s + ly * c, 3),
            round(lz, 3),
        )

    slab_len = 4.5
    slab_thk = 0.30
    slab_center = world_pt(sign * (1.1 + slab_len * 0.5), 0.0, deck_top_z - 0.22)
    objs: list[dict[str, Any]] = [
        prim_box(
            f"{prefix}_approach_slab",
            "slabs",
            slab_center,
            (slab_len, deck_w - 0.4, slab_thk),
            rotation_z_deg=rotation_z_deg,
            meta={"approach_transition_slab": True},
        )
    ]
    if include_rebar:
        objs.append(
            build_rebar_mat(
                f"{prefix}_approach_slab_rebar",
                slab_center,
                (slab_len, deck_w - 0.4, slab_thk),
                rotation_z_deg=rotation_z_deg,
                cover_m=0.05,
                max_bars_per_dir=6,
            )
        )

    # Abutment dirt-wall (backwall) + approach-slab support corbel bracket
    objs.append(
        prim_box(
            f"{prefix}_dirt_wall",
            "abutments",
            world_pt(sign * 0.92, 0.0, deck_top_z - 0.55),
            (0.42, deck_w + 0.4, 1.1),
            rotation_z_deg=rotation_z_deg,
            meta={"abutment_dirt_wall": True},
        )
    )
    objs.append(
        prim_box(
            f"{prefix}_approach_corbel",
            "abutments",
            world_pt(sign * 1.28, 0.0, deck_top_z - 0.56),
            (0.45, deck_w - 0.4, 0.38),
            rotation_z_deg=rotation_z_deg,
            meta={"approach_slab_corbel": True},
        )
    )
    # Granular filter backfill wedge + true 1:1.5 sloped trapezoidal earth embankment behind abutment
    emb_h = max(0.8, deck_top_z - ground_z - 0.35)
    objs.append(
        prim_box(
            f"{prefix}_granular_filter",
            "backfill",
            world_pt(sign * 2.2, 0.0, ground_z + emb_h * 0.5),
            (2.0, deck_w + 0.4, emb_h),
            rotation_z_deg=rotation_z_deg,
            meta={"granular_filter_backfill": True},
        )
    )
    top_hw = deck_w * 0.5 + 0.65
    bot_hw = top_hw + emb_h * 1.45
    emb_profile = [
        (-bot_hw, -emb_h * 0.5),
        (bot_hw, -emb_h * 0.5),
        (top_hw, emb_h * 0.5),
        (-top_hw, emb_h * 0.5),
    ]
    objs.append(
        prim_extrusion(
            f"{prefix}_embankment_prism",
            "grading",
            emb_profile,
            7.2,
            center=world_pt(sign * 6.2, 0.0, ground_z + emb_h * 0.5),
            rotation_deg=(90.0, 0.0, 90.0 + rotation_z_deg),
            meta={"approach_embankment": True, "sloped_trapezoid": True},
        )
    )
    # 3 abutment weep-hole drainage pipes relieving hydrostatic backfill pressure
    weep_z = ground_z + min(0.65, emb_h * 0.35)
    for wi, wy_frac in enumerate((-0.32, 0.0, 0.32)):
        wy = deck_w * wy_frac
        objs.append(
            prim_cylinder(
                f"{prefix}_weep_hole_{wi+1}",
                "drainage",
                world_pt(sign * 1.4, wy, weep_z),
                world_pt(-sign * 1.15, wy, weep_z - 0.05),
                0.06,
                quantity_included=False,
                meta={"abutment_weep_hole": True},
            )
        )
    return objs


def build_scour_riprap_apron(
    prefix: str,
    center_xy: tuple[float, float],
    ground_z: float,
    plan_size: tuple[float, float],
    *,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Chamfered octagonal stone rip-rap scour-protection apron around river/intermediate pier foundations."""
    cx, cy = center_xy
    hx = (plan_size[0] + 2.8) * 0.5
    hy = (plan_size[1] + 2.8) * 0.5
    ch = min(hx, hy) * 0.28
    oct_poly = [
        (-hx + ch, -hy), (hx - ch, -hy), (hx, -hy + ch), (hx, hy - ch),
        (hx - ch, hy), (-hx + ch, hy), (-hx, hy - ch), (-hx, -hy + ch),
    ]
    return [
        prim_extrusion(
            f"{prefix}_riprap_apron",
            "riprap",
            oct_poly,
            0.34,
            center=(cx, cy, ground_z + 0.14),
            rotation_z_deg=rotation_z_deg,
            meta={"scour_protection_apron": True, "chamfered_apron": True},
        )
    ]


def build_nj_barrier_segment(
    name: str,
    center: tuple[float, float, float],
    length_m: float,
    *,
    bearing_deg: float = 0.0,
    pitch_deg: float = 0.0,
    side_sign: float = 1.0,
    is_median: bool = False,
) -> dict[str, Any]:
    """True F-Shape New Jersey crash barrier cross-section swept along a bridge segment."""
    if is_median:
        # Double-sided Jersey median barrier (0.54m base -> 0.20m top, 0.85m high)
        profile = [
            (-0.27, -0.425), (0.27, -0.425), (0.27, -0.345), (0.14, -0.145),
            (0.10, 0.425), (-0.10, 0.425), (-0.14, -0.145), (-0.27, -0.345),
        ]
    else:
        # Single-sided F-shape NJ barrier facing inward toward traffic (-side_sign)
        s = 1.0 if side_sign >= 0 else -1.0
        # Outer face at +s*0.24 (vertical), traffic face at -s*0.24 (sloped Jersey F-profile)
        raw = [
            (-0.24 * s, -0.475),
            (0.24 * s, -0.475),
            (0.24 * s, 0.475),
            (0.02 * s, 0.475),
            (-0.04 * s, -0.145),
            (-0.24 * s, -0.385),
        ]
        profile = raw if s > 0 else list(reversed(raw))
    return prim_extrusion(
        name,
        "barriers",
        profile,
        max(0.2, length_m),
        center=center,
        rotation_deg=(90.0 + pitch_deg, 0.0, 90.0 + bearing_deg),
        meta={"nj_f_shape_barrier": True},
    )


def build_tapered_cantilever_segment(
    name: str,
    center: tuple[float, float, float],
    length_m: float,
    cant_w: float,
    *,
    bearing_deg: float = 0.0,
    pitch_deg: float = 0.0,
    side_sign: float = 1.0,
) -> dict[str, Any]:
    """Tapered-thickness bridge cantilever deck overhang (thick haunched root -> crisp outer drip-edge fascia)."""
    s = 1.0 if side_sign >= 0 else -1.0
    hw = cant_w * 0.5
    # Top surface flat at v = +0.16; root at -s*hw has depth 0.46m (v = -0.30); tip at +s*hw has fascia depth 0.22m (v = -0.06)
    raw = [
        (-hw * s, -0.30),
        (hw * s, -0.06),
        (hw * s, 0.16),
        (-hw * s, 0.16),
    ]
    profile = raw if s > 0 else list(reversed(raw))
    return prim_extrusion(
        name,
        "cantilevers",
        profile,
        max(0.2, length_m),
        center=center,
        rotation_deg=(90.0 + pitch_deg, 0.0, 90.0 + bearing_deg),
        meta={"tapered_cantilever": True},
    )


def build_trapezoidal_box_web_segment(
    name: str,
    center: tuple[float, float, float],
    length_m: float,
    girder_d: float,
    *,
    bearing_deg: float = 0.0,
    pitch_deg: float = 0.0,
    side_sign: float = 1.0,
    web_thk: float = 0.42,
) -> dict[str, Any]:
    """Sloped trapezoidal box-girder web (1:4 batter + 45-deg internal top/bottom haunch fillets)."""
    s = 1.0 if side_sign >= 0 else -1.0
    hd = girder_d * 0.5
    batter = min(0.52, girder_d * 0.22)
    fillet = min(0.32, girder_d * 0.16)
    # Outer sloped web face + inner face with top/bottom 45-deg haunch fillets facing box interior (-s)
    raw = [
        ((-batter - web_thk * 0.5) * s, -hd),
        ((-batter + web_thk * 0.5) * s, -hd),
        ((batter + web_thk * 0.5) * s, hd),
        ((batter - web_thk * 0.5 - fillet) * s, hd),
        ((batter - web_thk * 0.5) * s, hd - fillet),
        ((-batter - web_thk * 0.5) * s, -hd + fillet),
        ((-batter - web_thk * 0.5 - fillet) * s, -hd),
    ]
    profile = raw if s > 0 else list(reversed(raw))
    return prim_extrusion(
        name,
        "concrete",
        profile,
        max(0.2, length_m),
        center=center,
        rotation_deg=(90.0 + pitch_deg, 0.0, 90.0 + bearing_deg),
        meta={"trapezoidal_box_web": True, "has_internal_haunch_fillets": True},
    )


def build_sculpted_hammerhead_pier_cap(
    name: str,
    center: tuple[float, float, float],
    cap_w: float,
    thickness_x: float = 2.4,
    depth_center: float = 1.35,
    depth_tip: float = 0.65,
    *,
    rotation_z_deg: float = 0.0,
) -> dict[str, Any]:
    """Sculpted tapered-soffit hammerhead pier cap (deepest over pier columns, tapering smoothly to wing tips)."""
    hw = cap_w * 0.5
    mid_w = hw * 0.48
    top_v = depth_center * 0.42
    bot_c = top_v - depth_center
    bot_t = top_v - depth_tip
    profile = [
        (-hw, top_v),
        (hw, top_v),
        (hw, bot_t),
        (mid_w, bot_c),
        (-mid_w, bot_c),
        (-hw, bot_t),
    ]
    return prim_extrusion(
        name,
        "pier_caps",
        profile,
        thickness_x,
        center=center,
        rotation_deg=(90.0, 0.0, 90.0 + rotation_z_deg),
        meta={"sculpted_hammerhead_cap": True},
    )


def build_chamfered_pier_column(
    prefix: str,
    center_xy: tuple[float, float],
    z_bottom: float,
    z_top: float,
    radius_m: float = 0.80,
    *,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Chamfered octagonal pier column shaft + flared capital collar + river cutwater base plinth."""
    cx, cy = center_xy
    h = max(0.6, z_top - z_bottom)

    def _oct(r: float) -> list[tuple[float, float]]:
        k = r * 0.4142
        return [(-k, -r), (k, -r), (r, -k), (r, k), (k, r), (-k, r), (-r, k), (-r, -k)]

    plinth_h = min(0.65, h * 0.16)
    cap_h = min(0.55, h * 0.14)
    return [
        # Main chamfered octagonal pier shaft
        prim_extrusion(f"{prefix}_col", "piers", _oct(radius_m), h, center=(cx, cy, (z_bottom + z_top) * 0.5), rotation_z_deg=rotation_z_deg, meta={"chamfered_octagonal_pier": True}),
        # Tapered river cutwater / scour base collar plinth
        prim_extrusion(f"{prefix}_plinth", "piers", _oct(radius_m * 1.24), plinth_h, center=(cx, cy, z_bottom + plinth_h * 0.5), rotation_z_deg=rotation_z_deg, meta={"pier_cutwater_plinth": True}),
        # Flared architectural pier capital under hammerhead cap
        prim_extrusion(f"{prefix}_capital", "piers", _oct(radius_m * 1.20), cap_h, center=(cx, cy, z_top - cap_h * 0.5), rotation_z_deg=rotation_z_deg, meta={"pier_flared_capital": True}),
    ]
