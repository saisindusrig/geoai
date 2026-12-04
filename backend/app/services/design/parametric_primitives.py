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
    if meta:
        obj["metadata"] = dict(meta)
    return obj


def build_batched_rebar_cage(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    parent_id: str | None = None,
    bar_radius_m: float = 0.025,
) -> dict[str, Any]:
    """Single composite rebar_cages entity with batched_segments so Cesium keeps 1 draw unit & GLB merges cleanly."""
    sx, sy, sz = (max(0.2, float(v)) for v in size)
    hx, hy, hz = sx * 0.42, sy * 0.42, sz * 0.46
    cx, cy, cz = center
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def xform(lx: float, ly: float, lz: float) -> list[float]:
        return [round(cx + lx * c - ly * s, 3), round(cy + lx * s + ly * c, 3), round(cz + lz, 3)]

    segments: list[dict[str, Any]] = []
    # 4 corner longitudinal bars along primary axis (vertical if tall, X-span if long)
    if sz >= sx and sz >= sy:
        for dx in (-hx, hx):
            for dy in (-hy, hy):
                segments.append({"kind": "cylinder", "start": xform(dx, dy, -hz), "end": xform(dx, dy, hz), "radius_m": bar_radius_m})
        for frac in (-0.35, 0.0, 0.35):
            lz = sz * frac
            corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
            for idx in range(4):
                p1, p2 = corners[idx], corners[(idx + 1) % 4]
                segments.append({"kind": "cylinder", "start": xform(p1[0], p1[1], lz), "end": xform(p2[0], p2[1], lz), "radius_m": bar_radius_m * 0.75})
    else:
        for dy in (-hy, hy):
            for dz in (-hz, hz):
                segments.append({"kind": "cylinder", "start": xform(-hx, dy, dz), "end": xform(hx, dy, dz), "radius_m": bar_radius_m})
        for frac in (-0.35, 0.0, 0.35):
            lx = sx * frac
            corners = [(-hy, -hz), (hy, -hz), (hy, hz), (-hy, hz)]
            for idx in range(4):
                p1, p2 = corners[idx], corners[(idx + 1) % 4]
                segments.append({"kind": "cylinder", "start": xform(lx, p1[0], p1[1]), "end": xform(lx, p2[0], p2[1]), "radius_m": bar_radius_m * 0.75})

    return prim_box(
        name,
        "rebar_cages",
        center,
        (sx * 0.86, sy * 0.86, sz * 0.92),
        rotation_z_deg=rotation_z_deg,
        parent_id=parent_id,
        quantity_included=False,
        meta={"batched_segments": segments, "internal_detail": True},
    )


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
            objs.append(build_batched_rebar_cage(f"{prefix}_cap_rebar", (cx, cy, ground_z - cap_h / 2), (pw, pd, cap_h), rotation_z_deg=rotation_z_deg))
    elif foundation_type == "raft":
        raft_h = max(0.9, min(1.8, depth_m * 0.45))
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - raft_h - 0.05), (pw + 0.4, pd + 0.4, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_raft", "raft", (cx, cy, ground_z - raft_h / 2), (pw, pd, raft_h), rotation_z_deg=rotation_z_deg))
        if include_rebar:
            objs.append(build_batched_rebar_cage(f"{prefix}_raft_rebar", (cx, cy, ground_z - raft_h / 2), (pw * 0.9, pd * 0.9, raft_h), rotation_z_deg=rotation_z_deg))
    else:
        # Stepped footing (lower pad + upper pedestal)
        h1 = min(1.0, depth_m * 0.45)
        h2 = min(0.8, depth_m * 0.35)
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - h1 - h2 - 0.05), (pw + 0.3, pd + 0.3, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_footing_base", "footings", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_footing_step", "footings", (cx, cy, ground_z - h2 / 2), (pw * 0.65, pd * 0.65, h2), rotation_z_deg=rotation_z_deg))
        if include_rebar:
            objs.append(build_batched_rebar_cage(f"{prefix}_footing_rebar", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg))
    return objs
