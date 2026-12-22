"""Composable parametric 3D primitive & assembly builders for universal_compiler."""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.services.design.catalog_identity import ensure_component_identity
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
    return ensure_component_identity(obj, in_place=True)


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
    return ensure_component_identity(obj, in_place=True)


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
    return ensure_component_identity(obj, in_place=True)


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
    member_type: str | None = None,
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    concrete_grade: str = "M35",
    rebar_grade: str | None = None,
    exposure_class: str = "moderate",
    seismic_zone: str | None = "III",
    required_ast_mm2: float | None = None,
    has_structural_analysis_forces: bool = False,
    bar_count_override: int | None = None,
    design_forces: dict[str, float] | None = None,
) -> dict[str, Any]:
    from app.services.design.rebar_member_integration import build_code_profiled_member_cage

    return build_code_profiled_member_cage(
        name,
        center,
        size,
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rotation_deg,
        parent_id=parent_id,
        bar_radius_m=bar_radius_m,
        cover_m=cover_m,
        include_seismic_hooks=include_seismic_hooks,
        include_l_hooks=include_l_hooks,
        bar_dia_mm=bar_dia_mm,
        stirrup_dia_mm=stirrup_dia_mm,
        member_type=member_type,
        code_profile_id=code_profile_id,
        jurisdiction=jurisdiction,
        concrete_grade=concrete_grade,
        rebar_grade=rebar_grade,
        exposure_class=exposure_class,
        seismic_zone=seismic_zone,
        required_ast_mm2=required_ast_mm2,
        has_structural_analysis_forces=has_structural_analysis_forces,
        bar_count_override=bar_count_override,
        design_forces=design_forces,
    )


def _legacy_build_batched_rebar_cage_unused(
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
    bar_dia_mm: int = 25,
    stirrup_dia_mm: int = 12,
    concrete_grade: str = "M35",
    rebar_grade: str = "Fe500D",
    required_ast_mm2: float | None = None,
    has_structural_analysis_forces: bool = False,
    design_forces: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Mathematically accurate circular pier/column rebar cage (exact cover, circumferential bars, closed circular hoops + dowels)."""
    cx, cy = center_xy
    r = max(0.12, column_radius_m - min(cover_m, column_radius_m * 0.22))
    z_dowel_top = z_top + max(0.15, starter_dowel_m)
    height = max(0.5, z_dowel_top - z_bottom)
    cz = (z_bottom + z_dowel_top) * 0.5

    eff_has_forces = bool(has_structural_analysis_forces or design_forces is not None)
    eff_req_ast = float(required_ast_mm2) if required_ast_mm2 is not None else None
    if eff_req_ast is None and design_forces:
        n_u = abs(float(design_forces.get("N_u_kn") or design_forces.get("N_kn") or 0.0))
        m_ux = abs(float(design_forces.get("M_ux_knm") or design_forces.get("M_knm") or 0.0))
        v_u = abs(float(design_forces.get("V_u_kn") or design_forces.get("V_kn") or 0.0))
        ag_mm2 = math.pi * ((column_radius_m * 1000.0) ** 2)
        d_col_mm = max(300.0, column_radius_m * 2000.0)
        eff_req_ast = round(max(0.008 * ag_mm2, ((n_u * 0.35 + (m_ux * 1000.0) / (0.4 * d_col_mm) + v_u * 0.45) * 1.15)), 1)

    eff_bar_dia = int(bar_dia_mm)
    eff_n_bars = int(n_bars)
    if eff_req_ast is not None and eff_req_ast > 0.0:
        provided = eff_n_bars * math.pi * ((eff_bar_dia * 0.5) ** 2)
        if provided < eff_req_ast:
            for cand_dia in (eff_bar_dia, 28, 32):
                area_one = math.pi * ((cand_dia * 0.5) ** 2)
                needed_n = max(eff_n_bars, int(math.ceil(eff_req_ast / area_one)))
                if needed_n <= 24:
                    eff_bar_dia = max(eff_bar_dia, cand_dia)
                    eff_n_bars = needed_n
                    break
            else:
                eff_bar_dia = max(eff_bar_dia, 32)
                eff_n_bars = max(eff_n_bars, min(28, int(math.ceil(eff_req_ast / (math.pi * (16.0 ** 2))))))

    eff_bar_radius_m = max(float(bar_radius_m), (eff_bar_dia / 2000.0) * 1.4)

    segments: list[dict[str, Any]] = []
    l_leg = min(0.32, max(0.18, r * 0.42))
    for bi in range(eff_n_bars):
        ang = (2.0 * math.pi * bi) / eff_n_bars
        ca, sa = math.cos(ang), math.sin(ang)
        bx, by = round(cx + r * ca, 3), round(cy + r * sa, 3)
        z_bot = round(z_bottom + 0.08, 3)
        z_top_d = round(z_dowel_top, 3)
        segments.append({
            "kind": "cylinder",
            "start": [bx, by, z_bot],
            "end": [bx, by, z_top_d],
            "radius_m": eff_bar_radius_m,
        })
        # 90-deg radially splayed L-bent anchorage legs at bottom (into pile cap) and top (into pier cap)
        lx_out, ly_out = round(cx + (r + l_leg) * ca, 3), round(cy + (r + l_leg) * sa, 3)
        segments.append({"kind": "cylinder", "start": [bx, by, z_bot], "end": [lx_out, ly_out, z_bot], "radius_m": eff_bar_radius_m})
        segments.append({"kind": "cylinder", "start": [bx, by, z_top_d], "end": [lx_out, ly_out, z_top_d], "radius_m": eff_bar_radius_m})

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
                "radius_m": eff_bar_radius_m * 0.64,
            })
        # Staggered 135-deg seismic lock hook into circular core
        ha = (2.0 * math.pi * (zi % ring_sides)) / ring_sides
        hx0, hy0 = round(cx + (r + 0.014) * math.cos(ha), 3), round(cy + (r + 0.014) * math.sin(ha), 3)
        hx1, hy1 = round(cx + (r - hook_in) * math.cos(ha + 0.35), 3), round(cy + (r - hook_in) * math.sin(ha + 0.35), 3)
        segments.append({"kind": "cylinder", "start": [hx0, hy0, zl], "end": [hx1, hy1, zl], "radius_m": eff_bar_radius_m * 0.60})

    meta_out: dict[str, Any] = {
        "batched_segments": segments,
        "internal_detail": True,
        "circular_pier_cage": True,
        "rebar_bar_count": eff_n_bars,
        "hoop_rings": len(z_levels),
        "seismic_hooks_135": len(z_levels),
        "l_hooks_90": eff_n_bars * 2,
        "bar_dia_mm": eff_bar_dia,
        "stirrup_dia_mm": int(stirrup_dia_mm),
        "concrete_grade": concrete_grade,
        "rebar_grade": rebar_grade,
        "cover_m": cover_m,
        "has_structural_analysis_forces": eff_has_forces,
    }
    if eff_req_ast is not None:
        meta_out["required_ast_mm2"] = round(eff_req_ast, 1)
    if design_forces:
        meta_out["design_forces"] = dict(design_forces)

    return prim_box(
        name,
        "rebar_cages",
        (cx, cy, cz),
        (r * 2.08, r * 2.08, height),
        quantity_included=False,
        meta=meta_out,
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
    z_layer_select: str | None = None,
    bar_dia_mm: float = 12.0,
    spacing_mm: float | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Mathematically accurate 2-way orthogonal rebar mesh (top+bottom for slabs/caps/rafts, or front+back for walls/abutments)."""
    sx, sy, sz = (max(0.16, float(v)) for v in size)
    # Inset mat bar centerlines by (clear cover + bar radius + tolerance margin) so outer surface cover complies strictly
    model_bar_r_m = 0.006
    req_cl_inset_m = max(float(cover_m), 0.020) + model_bar_r_m + 0.006
    cov_x = min(req_cl_inset_m, max(0.025, sx * 0.30))
    cov_y = min(req_cl_inset_m, max(0.025, sy * 0.30))
    cov_z = min(req_cl_inset_m, max(0.025, sz * 0.30))
    hx, hy, hz = max(0.03, sx * 0.5 - cov_x), max(0.03, sy * 0.5 - cov_y), max(0.03, sz * 0.5 - cov_z)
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

    from app.services.design.rebar_member_integration import _polyline_segments, build_mat_reinforcement_model

    main_r_vis = min(float(bar_radius_m), 0.008)
    dist_r_vis = min(main_r_vis * 0.85, 0.0055)
    bar_chairs_included = False
    u_edge_count = 0

    segments: list[dict[str, Any]] = []
    local_polylines: list[tuple[list[tuple[float, float, float]], str, float]] = []
    # Determine thin axis (Z = horizontal slab/cap/raft; X or Y = vertical wall/abutment)
    if sz <= sx and sz <= sy:
        nx = max(3, min(max_bars_per_dir, int(round(sy / 1.1)) + 1))
        ny = max(3, min(max_bars_per_dir, int(round(sx / 1.1)) + 1))
        if z_layer_select == "top":
            z_layers: tuple[float, ...] = (hz,)
        elif z_layer_select == "bottom":
            z_layers = (-hz,)
        else:
            z_layers = (-hz, hz) if (double_layer and sz >= 0.14) else (0.0,)
        for lz in z_layers:
            base_role = "slab_bottom" if lz <= 0 else "slab_top"
            for i in range(nx):
                ly = -hy + (2.0 * hy) * (i / max(1, nx - 1))
                segments.append({"kind": "cylinder", "start": xform(-hx, ly, lz), "end": xform(hx, ly, lz), "radius_m": main_r_vis})
                local_polylines.append(([(-hx, ly, lz), (hx, ly, lz)], f"{base_role}_x", float(bar_dia_mm)))
            for j in range(ny):
                lx = -hx + (2.0 * hx) * (j / max(1, ny - 1))
                lz2 = lz + (0.014 if lz < 0 else -0.014)
                segments.append({"kind": "cylinder", "start": xform(lx, -hy, lz2), "end": xform(lx, hy, lz2), "radius_m": dist_r_vis})
                local_polylines.append(([(lx, -hy, lz2), (lx, hy, lz2)], f"{base_role}_y", max(10.0, float(bar_dia_mm) - 2.0)))
        # Perimeter U-hairpin edge closures + internal bar-chair supports on 2-layer slabs
        if len(z_layers) == 2 and (hx >= 0.45 and hy >= 0.45):
            bar_chairs_included = True
            u_leg = min(0.45, max(0.24, min(hx, hy) * 0.25))
            u_bend_r = 0.018
            edge_specs: list[list[tuple[float, float, float]]] = []
            for frac in (-0.65, 0.0, 0.65):
                ye = round(hy * frac, 4)
                xe = round(hx * frac, 4)
                edge_specs.append([(-hx + u_leg, ye, -hz), (-hx, ye, -hz), (-hx, ye, hz), (-hx + u_leg, ye, hz)])
                edge_specs.append([(hx - u_leg, ye, -hz), (hx, ye, -hz), (hx, ye, hz), (hx - u_leg, ye, hz)])
                edge_specs.append([(xe, -hy + u_leg, -hz), (xe, -hy, -hz), (xe, -hy, hz), (xe, -hy + u_leg, hz)])
                edge_specs.append([(xe, hy - u_leg, -hz), (xe, hy, -hz), (xe, hy, hz), (xe, hy - u_leg, hz)])
            for u_local in edge_specs:
                local_polylines.append((u_local, "slab_edge_u", 10.0))
                u_world = [tuple(xform(*p)) for p in u_local]
                segments.extend(_polyline_segments(u_world, dist_r_vis, bend_radius_m=u_bend_r))
                u_edge_count += 1
            for px in (-hx * 0.55, hx * 0.55):
                for py in (-hy * 0.55, hy * 0.55):
                    segments.append({"kind": "cylinder", "start": xform(px - 0.06, py, -hz), "end": xform(px, py, hz), "radius_m": 0.004})
                    segments.append({"kind": "cylinder", "start": xform(px + 0.06, py, -hz), "end": xform(px, py, hz), "radius_m": 0.004})
    elif sx <= sy:
        # Vertical wall thin in X (e.g., bridge abutment stem / W shear wall)
        n_vert = max(3, min(max_bars_per_dir, int(round(sy / 1.0)) + 1))
        n_horiz = max(3, min(max_bars_per_dir, int(round(sz / 0.9)) + 1))
        x_layers = (-hx, hx) if (double_layer and sx >= 0.24) else (0.0,)
        for lx in x_layers:
            for i in range(n_vert):
                ly = -hy + (2.0 * hy) * (i / max(1, n_vert - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, ly, -hz), "end": xform(lx, ly, hz), "radius_m": main_r_vis})
                local_polylines.append(([(lx, ly, -hz), (lx, ly, hz)], "curtain_vertical", 12.0))
            for j in range(n_horiz):
                lz = -hz + (2.0 * hz) * (j / max(1, n_horiz - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, -hy, lz), "end": xform(lx, hy, lz), "radius_m": dist_r_vis})
                local_polylines.append(([(lx, -hy, lz), (lx, hy, lz)], "curtain_horizontal", 10.0))
    else:
        # Vertical wall thin in Y (e.g., N/S shear core wall / wingwall)
        n_vert = max(3, min(max_bars_per_dir, int(round(sx / 1.0)) + 1))
        n_horiz = max(3, min(max_bars_per_dir, int(round(sz / 0.9)) + 1))
        y_layers = (-hy, hy) if (double_layer and sy >= 0.24) else (0.0,)
        for ly in y_layers:
            for i in range(n_vert):
                lx = -hx + (2.0 * hx) * (i / max(1, n_vert - 1))
                segments.append({"kind": "cylinder", "start": xform(lx, ly, -hz), "end": xform(lx, ly, hz), "radius_m": main_r_vis})
                local_polylines.append(([(lx, ly, -hz), (lx, ly, hz)], "curtain_vertical", 12.0))
            for j in range(n_horiz):
                lz = -hz + (2.0 * hz) * (j / max(1, n_horiz - 1))
                segments.append({"kind": "cylinder", "start": xform(-hx, ly, lz), "end": xform(hx, ly, lz), "radius_m": dist_r_vis})
                local_polylines.append(([(-hx, ly, lz), (hx, ly, lz)], "curtain_horizontal", 10.0))

    rot_eff = rotation_deg if rotation_deg is not None else (0.0, 0.0, float(rotation_z_deg))
    rmodel = build_mat_reinforcement_model(
        name=name,
        center=center,
        size_m=(sx, sy, sz),
        rotation_deg=rot_eff,
        cover_m=cover_m,
        bar_dia_mm=float(bar_dia_mm),
        double_layer=double_layer and z_layer_select is None,
        local_bar_polylines_m=local_polylines,
    )

    meta_out = {
        "batched_segments": segments,
        "internal_detail": True,
        "rebar_mat": True,
        "double_layer": double_layer,
        "u_hairpin_edge_closures": u_edge_count,
        "bar_chairs_included": bar_chairs_included,
        "universal_catalog_refs": ["det.rebar.wwf_mesh", "det.rebar.u_hairpin", "det.cover.chair_spacer"] if u_edge_count else ["det.rebar.wwf_mesh"],
        "cover_m": cover_m,
        "bar_dia_mm": float(bar_dia_mm),
        **({"spacing_mm": float(spacing_mm)} if spacing_mm is not None else {}),
        "reinforcement_model": rmodel,
        **(extra_meta or {}),
    }

    return prim_box(
        name,
        "rebar_cages",
        center,
        (sx, sy, sz),
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rotation_deg,
        quantity_included=False,
        meta=meta_out,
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
    hz = max(0.45, float(height_z))
    tx = max(0.35, float(thickness_x))
    mw = min(manhole_w, wy * 0.36)
    mh = min(manhole_h, hz * 0.56)
    cheek_w = max(0.45, (wy - mw) * 0.5)
    sill_h = max(0.12, (hz - mh) * 0.45)
    head_h = max(0.12, hz - mh - sill_h)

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
    footing_thickness_m: float | None = None,
    design_forces: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    cx, cy = center_xy
    pw, pd = plan_size
    objs: list[dict[str, Any]] = []
    cap_h = round(max(0.60, float(footing_thickness_m)), 3) if footing_thickness_m is not None else min(1.8, max(0.8, depth_m * 0.25))
    fdn_meta = {"footing_design_forces": dict(design_forces)} if design_forces else None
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
        objs.append(prim_box(f"{prefix}_pile_cap", "pile_caps", (cx, cy, ground_z - cap_h / 2), (pw, pd, cap_h), rotation_z_deg=rotation_z_deg, meta=fdn_meta))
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
        raft_h = round(max(0.65, float(footing_thickness_m)), 3) if footing_thickness_m is not None else max(0.9, min(1.8, depth_m * 0.45))
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - raft_h - 0.05), (pw + 0.4, pd + 0.4, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_raft", "raft", (cx, cy, ground_z - raft_h / 2), (pw, pd, raft_h), rotation_z_deg=rotation_z_deg, meta=fdn_meta))
        if include_rebar:
            objs.append(build_rebar_mat(f"{prefix}_raft_rebar", (cx, cy, ground_z - raft_h / 2), (pw, pd, raft_h), rotation_z_deg=rotation_z_deg, cover_m=0.075, max_bars_per_dir=10))
    else:
        # Stepped footing (lower pad + upper pedestal)
        if footing_thickness_m is not None:
            h1 = round(max(0.45, float(footing_thickness_m)), 3)
            h2 = round(max(0.45, h1 * 0.65), 3)
        else:
            h1 = min(1.0, depth_m * 0.45)
            h2 = min(0.8, depth_m * 0.35)
        objs.append(prim_box(f"{prefix}_blinding", "blinding", (cx, cy, ground_z - h1 - h2 - 0.05), (pw + 0.3, pd + 0.3, 0.1), rotation_z_deg=rotation_z_deg))
        objs.append(prim_box(f"{prefix}_footing_base", "footings", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg, meta=fdn_meta))
        objs.append(prim_box(f"{prefix}_footing_step", "footings", (cx, cy, ground_z - h2 / 2), (pw * 0.65, pd * 0.65, h2), rotation_z_deg=rotation_z_deg, meta=fdn_meta))
        if include_rebar:
            objs.append(build_rebar_mat(f"{prefix}_footing_rebar", (cx, cy, ground_z - h2 - h1 / 2), (pw, pd, h1), rotation_z_deg=rotation_z_deg, cover_m=0.075, max_bars_per_dir=6))
            objs.append(
                build_batched_rebar_cage(
                    f"{prefix}_pedestal_rebar",
                    (cx, cy, ground_z - h2 / 2),
                    (pw * 0.65, pd * 0.65, h2),
                    rotation_z_deg=rotation_z_deg,
                    cover_m=0.05,
                    member_type="column",
                    has_structural_analysis_forces=bool(design_forces),
                    design_forces=design_forces,
                )
            )
    return objs


def build_bearing_pedestal_and_shear_keys(
    prefix: str,
    seat_center: tuple[float, float, float],
    deck_w: float,
    bearing_h: float,
    *,
    bearing_offsets: list[float] | None = None,
    girder_pitch_deg: float = 0.0,
    ped_h: float = 0.22,
    include_shear_keys: bool = True,
    rotation_z_deg: float = 0.0,
    include_rebar: bool = True,
) -> list[dict[str, Any]]:
    """Zero-gap bridge bearing load-path stack under EVERY girder/chord centerline:
    RC pedestal -> 30mm non-shrink epoxy grout pad -> steel masonry plate -> 4xM30 anchor bolts/nuts/washers
    -> Pot-PTFE guided-sliding bearing -> pitch-matched bevelled steel sole plate -> 4xM24 HSFG girder flange bolts,
    plus pier-cap-flush hydraulic jacking pads and elastomeric-buffered concrete seismic shear keys.
    """
    cx, cy, seat_z = seat_center
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(cx + lx * c - ly * s, 3),
            round(cy + lx * s + ly * c, 3),
            round(seat_z + lz, 3),
        )

    offsets = list(bearing_offsets) if bearing_offsets else [-deck_w * 0.26, deck_w * 0.26]
    objs: list[dict[str, Any]] = []
    grout_h = 0.030
    masonry_h = 0.035
    sole_h = 0.045
    pot_top_lz = max(grout_h + masonry_h + 0.055, bearing_h - sole_h)

    for b_i, by_off in enumerate(offsets):
        # 1. Raised reinforced concrete bearing pedestal seated flush on pier cap / abutment / crossbeam top (lz = -ped_h .. 0.0)
        if ped_h >= 0.05:
            ped_center = world_pt(0.0, by_off, -ped_h * 0.5)
            objs.append(
                prim_box(
                    f"{prefix}_pedestal_{b_i+1}",
                    "pier_caps",
                    ped_center,
                    (1.02, 1.02, ped_h),
                    rotation_z_deg=rotation_z_deg,
                    meta={"bearing_pedestal": True, "z_bottom": round(seat_z - ped_h, 4), "z_top": round(seat_z, 4)},
                )
            )
            if include_rebar and ped_h >= 0.14:
                objs.append(
                    build_rebar_mat(
                        f"{prefix}_pedestal_rebar_{b_i+1}",
                        ped_center,
                        (1.02, 1.02, ped_h),
                        rotation_z_deg=rotation_z_deg,
                        cover_m=0.04,
                        max_bars_per_dir=4,
                        double_layer=False,
                    )
                )

        # 2. 30mm non-shrink epoxy bearing grout pad seated dead-flush on pedestal top (lz = 0.0 .. 0.030)
        objs.append(
            prim_box(
                f"{prefix}_bearing_grout_{b_i+1}",
                "grout_pad",
                world_pt(0.0, by_off, grout_h * 0.5),
                (0.88, 0.88, grout_h),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"bearing_grout_pad": True},
            )
        )

        # 3. Lower steel masonry bearing plate (lz = 0.030 .. 0.065) + 4xM30 holding-down anchor bolts, washers & hex nuts
        objs.append(
            prim_box(
                f"{prefix}_bearing_masonry_plate_{b_i+1}",
                "base_plates",
                world_pt(0.0, by_off, grout_h + masonry_h * 0.5),
                (0.82, 0.82, masonry_h),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"bearing_masonry_plate": True, "steel_plate_kg": round(0.82 * 0.82 * masonry_h * STEEL_DENSITY_KG_M3, 1)},
            )
        )
        m_top = grout_h + masonry_h
        anc_segs: list[dict[str, Any]] = []
        embed_lz = -min(0.20, max(0.10, ped_h * 0.85))
        for lx_a in (-0.33, 0.33):
            for ly_a in (-0.33, 0.33):
                # M30 threaded anchor bolt embedded into RC pedestal
                anc_segs.append({
                    "kind": "cylinder",
                    "start": list(world_pt(lx_a, by_off + ly_a, embed_lz)),
                    "end": list(world_pt(lx_a, by_off + ly_a, m_top + 0.052)),
                    "radius_m": 0.016,
                })
                # Hardened washer + heavy hex nut flush on masonry plate
                anc_segs.append({
                    "kind": "cylinder",
                    "start": list(world_pt(lx_a, by_off + ly_a, m_top)),
                    "end": list(world_pt(lx_a, by_off + ly_a, m_top + 0.030)),
                    "radius_m": 0.028,
                })
        objs.append(
            prim_box(
                f"{prefix}_bearing_anchor_bolts_{b_i+1}",
                "bolts_fasteners",
                world_pt(0.0, by_off, (embed_lz + m_top + 0.05) * 0.5),
                (0.80, 0.80, (m_top + 0.05) - embed_lz),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": anc_segs,
                    "anchor_bolt_group": True,
                    "bolt_count": 4,
                    "bolt_dia_mm": 30,
                    "bolt_grade": "ASTM F1554 Gr.8.8",
                    "fastener_spec": "M30×350 ASTM F1554 Gr.8.8 Bearing Masonry-Plate Anchor Bolt + Heavy Hex Nut & Washer",
                    "fastener_role": "Pot-PTFE Bearing Masonry Plate Holding-Down Anchorage",
                    "pretension_kn": 225,
                    "nut_washer_sets": 8,
                },
            )
        )

        # 4. Pot-PTFE cylindrical guided-sliding bearing body + stainless sliding plate
        objs.append(
            prim_cylinder(
                f"{prefix}_bearing_{b_i+1}",
                "bearings",
                world_pt(0.0, by_off, m_top),
                world_pt(0.0, by_off, pot_top_lz),
                0.31,
                meta={"elastomeric_bearing": True, "pot_ptfe_bearing": True, "girder_offset_m": round(by_off, 3)},
            )
        )

        # 5. Bevelled / tapered upper steel sole plate matching girder_pitch_deg so top meets girder soffit at lz = bearing_h with 0.0mm gap
        sole_len = 0.78
        sole_w = 0.72
        # dz_half along +lx: pitch_deg = -degrees(atan2(dz, L)) => dz/dx = -tan(radians(girder_pitch_deg))
        dz_half = -0.5 * sole_len * math.tan(math.radians(max(-8.0, min(8.0, girder_pitch_deg))))
        if abs(dz_half) > 0.002:
            # Extruded along transverse Y (width sole_w); profile u = lx, v = lz relative to pot_top_lz
            sole_bot = 0.0
            sole_top_neg = max(0.018, (bearing_h - pot_top_lz) - dz_half)
            sole_top_pos = max(0.018, (bearing_h - pot_top_lz) + dz_half)
            sole_poly = [
                (-sole_len * 0.5, sole_bot),
                (sole_len * 0.5, sole_bot),
                (sole_len * 0.5, sole_top_pos),
                (-sole_len * 0.5, sole_top_neg),
            ]
            objs.append(
                prim_extrusion(
                    f"{prefix}_bearing_sole_plate_{b_i+1}",
                    "base_plates",
                    sole_poly,
                    sole_w,
                    center=world_pt(0.0, by_off, pot_top_lz),
                    rotation_deg=(90.0, 0.0, rotation_z_deg),
                    quantity_included=False,
                    meta={"bearing_sole_plate": True, "tapered_wedge_sole_plate": True, "steel_plate_kg": round(sole_len * sole_w * sole_h * STEEL_DENSITY_KG_M3, 1)},
                )
            )
        else:
            objs.append(
                prim_box(
                    f"{prefix}_bearing_sole_plate_{b_i+1}",
                    "base_plates",
                    world_pt(0.0, by_off, (pot_top_lz + bearing_h) * 0.5),
                    (sole_len, sole_w, max(0.025, bearing_h - pot_top_lz)),
                    rotation_z_deg=rotation_z_deg,
                    quantity_included=False,
                    meta={"bearing_sole_plate": True, "steel_plate_kg": round(sole_len * sole_w * sole_h * STEEL_DENSITY_KG_M3, 1)},
                )
            )

        # 6. 4xM24 HSFG Gr.10.9 sole-plate-to-girder bottom-flange clamping bolts + hex nuts & washers
        sole_bolts: list[dict[str, Any]] = []
        for lx_s in (-0.25, 0.25):
            dz_local = (lx_s / (0.5 * sole_len)) * dz_half
            for ly_s in (-0.17, 0.17):
                sole_bolts.append({
                    "kind": "cylinder",
                    "start": list(world_pt(lx_s, by_off + ly_s, pot_top_lz - 0.012)),
                    "end": list(world_pt(lx_s, by_off + ly_s, bearing_h + dz_local + 0.052)),
                    "radius_m": 0.014,
                })
                sole_bolts.append({
                    "kind": "cylinder",
                    "start": list(world_pt(lx_s, by_off + ly_s, bearing_h + dz_local + 0.026)),
                    "end": list(world_pt(lx_s, by_off + ly_s, bearing_h + dz_local + 0.048)),
                    "radius_m": 0.023,
                })
        objs.append(
            prim_box(
                f"{prefix}_bearing_sole_bolts_{b_i+1}",
                "bolts_fasteners",
                world_pt(0.0, by_off, bearing_h),
                (0.62, 0.48, 0.14),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": sole_bolts,
                    "hsfg_bolt_group": True,
                    "bolt_count": 4,
                    "bolt_dia_mm": 24,
                    "bolt_grade": "HSFG Gr.10.9",
                    "fastener_spec": "M24×110 HSFG Gr.10.9 Sole-Plate-to-Girder Flange Clamping Bolt + Nut & 2 Washers",
                    "fastener_role": "Bearing Top Sole Plate to Girder Bottom Flange Connection",
                    "pretension_kn": 220,
                    "nut_washer_sets": 12,
                },
            )
        )

    # 7. Pier-cap-flush steel hydraulic jacking pads & transverse concrete seismic shear keys with elastomeric buffers
    max_off = max(abs(y) for y in offsets) if offsets else deck_w * 0.26
    for j_i, b_sign in enumerate((-1.0, 1.0)):
        j_off = b_sign * max(0.75, max_off - 0.88)
        objs.append(
            prim_box(
                f"{prefix}_jacking_pad_{j_i+1}",
                "base_plates",
                world_pt(0.0, j_off, -ped_h + 0.02),
                (0.52, 0.52, 0.04),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"jacking_pocket": True, "steel_plate_kg": round(0.52 * 0.52 * 0.04 * STEEL_DENSITY_KG_M3, 1)},
            )
        )
        if include_shear_keys:
            sk_off = b_sign * min(deck_w * 0.46, max_off + 0.72)
            sk_h = ped_h + bearing_h + 0.34
            sk_cz = -ped_h + sk_h * 0.5
            objs.append(
                prim_box(
                    f"{prefix}_seismic_shear_key_{j_i+1}",
                    "pier_caps",
                    world_pt(0.0, sk_off, sk_cz),
                    (0.78, 0.46, sk_h),
                    rotation_z_deg=rotation_z_deg,
                    meta={"seismic_shear_key": True, "z_bottom": round(seat_z - ped_h, 4)},
                )
            )
            # Neoprene elastomeric seismic buffer pad facing outer girder + 4xM24 anchor dowels
            buf_y = sk_off - b_sign * 0.25
            objs.append(
                prim_box(
                    f"{prefix}_shear_key_buffer_{j_i+1}",
                    "bearings",
                    world_pt(0.0, buf_y, bearing_h + 0.14),
                    (0.62, 0.045, 0.32),
                    rotation_z_deg=rotation_z_deg,
                    quantity_included=False,
                    meta={"seismic_buffer_pad": True},
                )
            )
            sk_bolts: list[dict[str, Any]] = []
            for lx_k in (-0.20, 0.20):
                for lz_k in (bearing_h + 0.04, bearing_h + 0.24):
                    sk_bolts.append({
                        "kind": "cylinder",
                        "start": list(world_pt(lx_k, sk_off - b_sign * 0.29, lz_k)),
                        "end": list(world_pt(lx_k, sk_off + b_sign * 0.05, lz_k)),
                        "radius_m": 0.014,
                    })
            objs.append(
                prim_box(
                    f"{prefix}_shear_key_bolts_{j_i+1}",
                    "bolts_fasteners",
                    world_pt(0.0, buf_y, bearing_h + 0.14),
                    (0.55, 0.36, 0.32),
                    rotation_z_deg=rotation_z_deg,
                    quantity_included=False,
                    meta={
                        "batched_segments": sk_bolts,
                        "anchor_bolt_group": True,
                        "bolt_count": 4,
                        "bolt_dia_mm": 24,
                        "bolt_grade": "ASTM F1554 Gr.8.8",
                        "fastener_spec": "M24×320 Gr.8.8 Seismic Buffer Plate Epoxy Anchor Bolt + Hex Nut & Washer",
                        "fastener_role": "Seismic Shear-Key Elastomeric Buffer Retainer Anchorage",
                        "pretension_kn": 140,
                        "nut_washer_sets": 8,
                    },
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

    objs = [
        prim_box(f"{prefix}_edge_beam_a", "expansion_joints", world_pt(-0.14, 0.0, 0.01), (0.10, deck_w, 0.14), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
        prim_box(f"{prefix}_seal_strip", "expansion_joints", world_pt(0.0, 0.0, 0.02), (0.16, deck_w, 0.08), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
        prim_box(f"{prefix}_edge_beam_b", "expansion_joints", world_pt(0.14, 0.0, 0.01), (0.10, deck_w, 0.14), rotation_z_deg=rotation_z_deg, quantity_included=False, meta={"modular_expansion_joint": True}),
    ]
    # Welded Ø16x220mm sinuous anchor loop studs & M12 leveling screws anchoring both expansion-joint edge beams into concrete
    n_studs_side = max(6, min(18, int(deck_w // 0.85)))
    stud_segs: list[dict[str, Any]] = []
    for si in range(n_studs_side):
        ly = -deck_w * 0.44 + (deck_w * 0.88) * (si / max(1, n_studs_side - 1))
        for side_x in (-1.0, 1.0):
            stud_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(side_x * 0.14, ly, -0.04)),
                "end": list(world_pt(side_x * 0.34, ly, -0.14)),
                "radius_m": 0.010,
            })
    objs.append(
        prim_box(
            f"{prefix}_anchor_studs",
            "bolts_fasteners",
            world_pt(0.0, 0.0, -0.08),
            (0.72, deck_w * 0.92, 0.18),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "batched_segments": stud_segs,
                "composite_shear_studs": True,
                "stud_count": len(stud_segs),
                "stud_dia_mm": 16,
                "bolt_grade": "ISO 13918 Fe 500 Weldable Anchor Loop",
                "fastener_spec": "Ø16×220mm Welded Expansion-Joint Anchor Loop Stud + M12 Leveling Screw",
                "fastener_role": "Modular Expansion-Joint Edge-Beam Concrete Anchorage",
            },
        )
    )
    return objs


def build_approach_slab_and_embankment(
    prefix: str,
    abutment_xy: tuple[float, float],
    deck_top_z: float,
    ground_z: float,
    deck_w: float,
    outward_dir_x: float,
    *,
    shelf_top_z: float | None = None,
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

    # Abutment dirt-wall (ballast backwall rising flush from abutment bearing shelf up to deck_top_z) + approach-slab corbel
    dw_bot = shelf_top_z if shelf_top_z is not None else (deck_top_z - 1.45)
    dw_h = max(1.1, deck_top_z - dw_bot)
    objs.append(
        prim_box(
            f"{prefix}_dirt_wall",
            "abutments",
            world_pt(sign * 0.92, 0.0, dw_bot + dw_h * 0.5),
            (0.52, deck_w + 0.6, dw_h),
            rotation_z_deg=rotation_z_deg,
            meta={"abutment_dirt_wall": True},
        )
    )
    objs.append(
        prim_box(
            f"{prefix}_approach_corbel",
            "abutments",
            world_pt(sign * 1.36, 0.0, deck_top_z - 0.56),
            (0.46, deck_w - 0.4, 0.38),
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
    min_flat_half_width: float | None = None,
    rotation_z_deg: float = 0.0,
) -> dict[str, Any]:
    """Sculpted tapered-soffit hammerhead pier cap whose flat bottom soffit table spans fully across outer pier column capitals (0mm gap)."""
    hw = cap_w * 0.5
    req_flat = float(min_flat_half_width) if min_flat_half_width is not None else hw * 0.64
    mid_w = min(max(0.5, hw - 0.18), max(hw * 0.64, req_flat))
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
        meta={
            "sculpted_hammerhead_cap": True,
            "flat_soffit_half_w_m": round(mid_w, 3),
            "z_top": round(center[2] + top_v, 4),
            "z_soffit": round(center[2] + bot_c, 4),
        },
    )


def build_chamfered_pier_column(
    prefix: str,
    center_xy: tuple[float, float],
    z_bottom: float,
    z_top: float,
    radius_m: float = 0.80,
    *,
    rotation_z_deg: float = 0.0,
    include_cap_bolts: bool = True,
) -> list[dict[str, Any]]:
    """Chamfered octagonal pier column shaft + flared capital collar + grouted cap shear ring & 8xM28 anchor dowels + river cutwater plinth."""
    cx, cy = center_xy
    h = max(0.6, z_top - z_bottom)

    def _oct(r: float) -> list[tuple[float, float]]:
        k = r * 0.4142
        return [(-k, -r), (k, -r), (r, -k), (r, k), (k, r), (-k, r), (-r, k), (-r, -k)]

    plinth_h = min(0.65, h * 0.16)
    cap_h = min(0.55, h * 0.14)
    objs = [
        # Main chamfered octagonal pier shaft
        prim_extrusion(
            f"{prefix}_col",
            "piers",
            _oct(radius_m),
            h,
            center=(cx, cy, (z_bottom + z_top) * 0.5),
            rotation_z_deg=rotation_z_deg,
            meta={"chamfered_octagonal_pier": True, "z_bottom": round(z_bottom, 4), "z_top": round(z_top, 4)},
        ),
        # Tapered river cutwater / scour base collar plinth
        prim_extrusion(f"{prefix}_plinth", "piers", _oct(radius_m * 1.24), plinth_h, center=(cx, cy, z_bottom + plinth_h * 0.5), rotation_z_deg=rotation_z_deg, meta={"pier_cutwater_plinth": True}),
        # Flared architectural pier capital seated dead-flush under hammerhead cap soffit (z_top)
        prim_extrusion(
            f"{prefix}_capital",
            "piers",
            _oct(radius_m * 1.20),
            cap_h,
            center=(cx, cy, z_top - cap_h * 0.5),
            rotation_z_deg=rotation_z_deg,
            meta={"pier_flared_capital": True, "z_top": round(z_top, 4)},
        ),
    ]
    if include_cap_bolts:
        # Steel/grouted column-head confinement collar plate + 8xM28 high-tensile threaded dowel couplers locking column into pier cap & pile cap
        dowel_segs: list[dict[str, Any]] = []
        r_ring = radius_m * 0.82
        for k_ang in range(8):
            ang = math.radians(k_ang * 45.0 + rotation_z_deg)
            bx = round(cx + r_ring * math.cos(ang), 3)
            by = round(cy + r_ring * math.sin(ang), 3)
            dowel_segs.append({
                "kind": "cylinder",
                "start": [bx, by, round(z_top - 0.36, 3)],
                "end": [bx, by, round(z_top + 0.42, 3)],
                "radius_m": 0.018,
            })
            # Mechanical threaded bar coupler sleeve at column-to-cap interface
            dowel_segs.append({
                "kind": "cylinder",
                "start": [bx, by, round(z_top - 0.045, 3)],
                "end": [bx, by, round(z_top + 0.045, 3)],
                "radius_m": 0.028,
            })
        objs.append(
            prim_box(
                f"{prefix}_cap_dowels",
                "bolts_fasteners",
                (cx, cy, round(z_top + 0.03, 3)),
                (radius_m * 1.8, radius_m * 1.8, 0.78),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": dowel_segs,
                    "anchor_bolt_group": True,
                    "bolt_count": 8,
                    "bolt_dia_mm": 28,
                    "bolt_grade": "ISO 15835 Gr.500 / B500B Threaded Bar Coupler",
                    "fastener_spec": "M28 Mechanical Rebar Coupler + High-Tensile Column-to-Pier-Cap Anchor Dowel",
                    "fastener_role": "Pier Column Capital to Hammerhead Pier-Cap Moment/Shear Continuity",
                    "nut_washer_sets": 8,
                },
            )
        )
    return objs


def build_pier_drainage_assembly(
    prefix: str,
    pier_xy: tuple[float, float],
    deck_top_z: float,
    pier_cap_soffit_z: float,
    ground_z: float,
    deck_w: float,
    col_off: float,
    col_radius: float = 0.80,
    *,
    side_sign: float = 1.0,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Clamped bridge deck-to-pier storm drainage system (ZERO floating pipes):
    deck gutter scupper hopper -> sloped lateral collector pipe under cantilever & pier cap
    -> vertical downpipe routed flush down pier column outer face -> galvanized U-bolt pipe-clamp brackets
    with 2xM12 stainless anchor screws every 2.0m -> 45-deg bottom splash discharge shoe.
    """
    px, py = pier_xy
    sgn = 1.0 if side_sign >= 0 else -1.0
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(px + lx * c - ly * s, 3),
            round(py + lx * s + ly * c, 3),
            round(lz, 3),
        )

    y_scupper = sgn * (deck_w * 0.5 - 0.62)
    y_col_face = sgn * (col_off + col_radius)
    y_pipe = sgn * (col_off + col_radius + 0.13)
    z_hopper_bot = deck_top_z - 0.52
    z_elbow = min(z_hopper_bot - 0.15, pier_cap_soffit_z - 0.18)
    z_shoe_top = ground_z + 0.55

    objs: list[dict[str, Any]] = [
        # 1. Cast-iron deck gutter scupper grate & collector hopper box beneath deck edge
        prim_cylinder(
            f"{prefix}_scupper_inlet",
            "drainage",
            world_pt(0.0, y_scupper, z_hopper_bot),
            world_pt(0.0, y_scupper, deck_top_z + 0.01),
            0.095,
            quantity_included=False,
            meta={"deck_scupper": True},
        ),
        # 2. Sloped Ø160mm lateral collector pipe routing rainwater inward under pier cap soffit to pier column face
        prim_cylinder(
            f"{prefix}_collector_pipe",
            "drainage",
            world_pt(0.0, y_scupper, z_hopper_bot),
            world_pt(0.0, y_pipe, z_elbow),
            0.085,
            quantity_included=False,
            meta={"drainage_collector_pipe": True},
        ),
    ]
    if z_elbow > z_shoe_top + 0.25:
        # 3. Vertical Ø160mm downpipe running flush down pier column shaft + 45-deg bottom discharge elbow
        objs.append(
            prim_cylinder(
                f"{prefix}_downpipe",
                "drainage",
                world_pt(0.0, y_pipe, z_shoe_top),
                world_pt(0.0, y_pipe, z_elbow),
                0.085,
                meta={"clamped_pier_downpipe": True},
            )
        )
        objs.append(
            prim_cylinder(
                f"{prefix}_splash_shoe",
                "drainage",
                world_pt(0.0, y_pipe, z_shoe_top),
                world_pt(0.0, y_pipe + sgn * 0.32, ground_z + 0.22),
                0.085,
                quantity_included=False,
                meta={"drainage_discharge_shoe": True},
            )
        )

        # 4. Galvanized steel U-bolt stand-off pipe-clamp brackets + 2xM12 A4-80 stainless expansion anchor screws every ~2.0m
        run_h = z_elbow - z_shoe_top
        n_clamps = max(2, min(16, int(run_h // 2.0) + 1))
        clamp_segs: list[dict[str, Any]] = []
        for ci in range(n_clamps):
            zc = z_shoe_top + 0.25 + (max(0.1, run_h - 0.45)) * (ci / max(1, n_clamps - 1))
            # Stand-off bracket plate bridging column concrete face to pipe centerline
            clamp_segs.append({
                "kind": "box",
                "center": list(world_pt(0.0, 0.5 * (y_col_face + y_pipe), zc)),
                "size": [0.22, abs(y_pipe - y_col_face) + 0.04, 0.045],
                "rotation_z_deg": rotation_z_deg,
            })
            # Circular U-bolt strap collar embracing the Ø160mm downpipe
            clamp_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(0.0, y_pipe, zc - 0.025)),
                "end": list(world_pt(0.0, y_pipe, zc + 0.025)),
                "radius_m": 0.105,
            })
            # 2xM12 stainless expansion anchor screws + hex nuts embedded into pier column shaft
            for lx_s in (-0.075, 0.075):
                clamp_segs.append({
                    "kind": "cylinder",
                    "start": list(world_pt(lx_s, y_col_face - sgn * 0.08, zc)),
                    "end": list(world_pt(lx_s, y_col_face + sgn * 0.045, zc)),
                    "radius_m": 0.009,
                })
        # Also 1 under-soffit collector hanger strap + 2xM12 expansion screws into pier cap soffit
        y_mid_coll = 0.5 * (y_scupper + y_pipe)
        z_mid_coll = 0.5 * (z_hopper_bot + z_elbow)
        clamp_segs.append({
            "kind": "cylinder",
            "start": list(world_pt(0.0, y_mid_coll, z_mid_coll)),
            "end": list(world_pt(0.0, y_mid_coll, pier_cap_soffit_z + 0.04)),
            "radius_m": 0.014,
        })
        total_m12_screws = (n_clamps + 1) * 2
        objs.append(
            prim_box(
                f"{prefix}_pipe_clamps",
                "bolts_fasteners",
                world_pt(0.0, y_pipe, 0.5 * (z_shoe_top + z_elbow)),
                (0.28, 0.35, max(0.5, run_h)),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={
                    "batched_segments": clamp_segs,
                    "pipe_clamp_fasteners": True,
                    "clamp_bracket_count": n_clamps + 1,
                    "bolt_count": total_m12_screws,
                    "bolt_dia_mm": 12,
                    "bolt_grade": "ISO 3506 A4-80 Stainless",
                    "fastener_spec": "M12×110 A4-80 Stainless Wedge Anchor Screw + Galvanized U-Bolt Pipe Clamp",
                    "fastener_role": "Storm-Drainage Downpipe & Collector Bracket Fastening to Pier Column",
                    "pretension_kn": 28,
                    "nut_washer_sets": total_m12_screws * 2,
                },
            )
        )
    return objs


def build_guardrail_stanchion_assembly(
    prefix: str,
    base_xyz: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Bridge parapet guardrail stanchion post seated flush on NJ barrier top table with 150x150x12mm steel baseplate,
    4xM16 chemical anchor bolts/nuts, and 2xM10 rail saddle clamp screws.
    """
    bx, by, bz = base_xyz
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(bx + lx * c - ly * s, 3), round(by + lx * s + ly * c, 3), round(bz + lz, 3))

    bolt_segs: list[dict[str, Any]] = []
    # 4xM16 chemical anchor bolts at corners of 150x150mm baseplate
    for lx_b in (-0.055, 0.055):
        for ly_b in (-0.055, 0.055):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(lx_b, ly_b, -0.11)),
                "end": list(world_pt(lx_b, ly_b, 0.028)),
                "radius_m": 0.010,
            })
    # 2xM10 saddle clamp screws securing mid-rail (+0.13m) and top handrail (+0.37m)
    for rz_c in (0.13, 0.37):
        bolt_segs.append({
            "kind": "cylinder",
            "start": list(world_pt(0.0, -0.052, rz_c)),
            "end": list(world_pt(0.0, 0.052, rz_c)),
            "radius_m": 0.008,
        })
    return [
        prim_box(
            f"{prefix}_baseplate",
            "base_plates",
            (bx, by, round(bz + 0.007, 3)),
            (0.16, 0.16, 0.014),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={"guardrail_baseplate": True, "steel_plate_kg": round(0.16 * 0.16 * 0.014 * STEEL_DENSITY_KG_M3, 2)},
        ),
        prim_cylinder(
            prefix,
            "railings",
            (bx, by, round(bz + 0.014, 3)),
            (bx, by, round(bz + 0.42, 3)),
            0.038,
            quantity_included=False,
            meta={"guardrail_post": True},
        ),
        prim_box(
            f"{prefix}_bolts",
            "bolts_fasteners",
            (bx, by, round(bz + 0.14, 3)),
            (0.16, 0.16, 0.48),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "anchor_bolt_group": True,
                "bolt_count": 4,
                "clamp_screw_count": 2,
                "bolt_dia_mm": 16,
                "bolt_grade": "ISO 898-1 Gr.8.8 HDG",
                "fastener_spec": "M16×160 Gr.8.8 HDG Parapet Chemical Anchor Bolt + Nut & M10 Rail Saddle Screws",
                "fastener_role": "Guardrail Stanchion Baseplate & Handrail Clamp Fastening",
                "pretension_kn": 65,
                "nut_washer_sets": 10,
            },
        ),
    ]


def build_bridge_light_pole_assembly(
    prefix: str,
    base_xyz: tuple[float, float, float],
    *,
    side_sign: float = 1.0,
    rotation_z_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Barrier-top bridge street-light mast with compact barrier-matched steel saddle baseplate (zero overhang),
    4 welded gusset ribs, 4xM20 Gr.8.8 anchor bolts + double leveling nuts, mast-arm flange bolts & LED luminaire.
    """
    lx, ly, bz = base_xyz
    sgn = 1.0 if side_sign >= 0 else -1.0
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(px_l: float, py_l: float, pz_l: float) -> tuple[float, float, float]:
        return (round(lx + px_l * c - py_l * s, 3), round(ly + px_l * s + py_l * c, 3), round(bz + pz_l, 3))

    bolt_segs: list[dict[str, Any]] = []
    # 4xM20 anchor bolts + double leveling/lock hex nuts on 260x200mm barrier-top baseplate
    for px_b in (-0.095, 0.095):
        for py_b in (-0.072, 0.072):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(px_b, py_b, -0.22)),
                "end": list(world_pt(px_b, py_b, 0.055)),
                "radius_m": 0.012,
            })
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(px_b, py_b, 0.022)),
                "end": list(world_pt(px_b, py_b, 0.046)),
                "radius_m": 0.020,
            })
    # 4 vertical triangular/plate gusset stiffener ribs welded between pole shaft and saddle baseplate
    for gx_b in (-0.085, 0.085):
        bolt_segs.append({
            "kind": "box",
            "center": list(world_pt(gx_b, 0.0, 0.095)),
            "size": [0.06, 0.014, 0.15],
            "rotation_z_deg": rotation_z_deg,
        })
    arm_end = world_pt(0.0, -sgn * 1.45, 5.42)
    return [
        prim_box(
            f"{prefix}_baseplate",
            "base_plates",
            (lx, ly, round(bz + 0.011, 3)),
            (0.26, 0.20, 0.022),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={"light_pole_baseplate": True, "non_structural_accessory": True, "steel_plate_kg": round(0.26 * 0.20 * 0.022 * STEEL_DENSITY_KG_M3, 2)},
        ),
        prim_box(
            f"{prefix}_anchor_bolts",
            "bolts_fasteners",
            (lx, ly, round(bz + 0.02, 3)),
            (0.26, 0.20, 0.36),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "anchor_bolt_group": True,
                "bolt_count": 4,
                "clamp_screw_count": 4,
                "bolt_dia_mm": 20,
                "bolt_grade": "ASTM F1554 Gr.8.8 HDG",
                "fastener_spec": "M20×300 Gr.8.8 HDG Light-Mast Anchor Bolt + Double Leveling Hex Nuts & 4×M12 Arm Clamp Screws",
                "fastener_role": "Lighting Mast Saddle Baseplate & Luminaire Arm Fastening",
                "pretension_kn": 105,
                "nut_washer_sets": 12,
            },
        ),
        prim_cylinder(f"{prefix}_pole", "lighting", (lx, ly, round(bz + 0.022, 3)), (lx, ly, round(bz + 5.25, 3)), 0.088),
        prim_cylinder(f"{prefix}_arm", "lighting", (lx, ly, round(bz + 5.05, 3)), arm_end, 0.055),
        prim_box(
            f"{prefix}_luminaire",
            "lighting",
            (arm_end[0], arm_end[1], round(arm_end[2] - 0.06, 3)),
            (0.28, 0.56, 0.13),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={"led_luminaire": True},
        ),
    ]


def build_steel_column_pedestal_and_stepped_footing(
    name_prefix: str = "col_A1",
    xy: tuple[float, float] = (0.0, 0.0),
    base_z_m: float = 0.0,
    *,
    col_depth_m: float = 0.35,
    col_flange_m: float = 0.25,
    baseplate_size_m: tuple[float, float, float] = (0.65, 0.45, 0.040),
    grout_thickness_m: float = 0.040,
    pedestal_size_m: tuple[float, float, float] = (0.85, 0.65, 0.70),
    footing_step_size_m: tuple[float, float, float] = (1.60, 1.40, 0.30),
    footing_base_size_m: tuple[float, float, float] = (2.40, 2.20, 0.45),
    pcc_thickness_m: float = 0.10,
    shear_lug_size_m: tuple[float, float, float] = (0.25, 0.032, 0.090),
    anchor_bolt_dia_mm: int = 24,
    anchor_bolt_count: int = 4,
    embedment_m: float = 0.45,
    cover_footing_m: float = 0.075,
    cover_pedestal_m: float = 0.040,
    top_mat_dia_mm: int = 12,
    bottom_mat_dia_mm: int = 16,
    mat_spacing_mm: int = 150,
    rotation_z_deg: float = 0.0,
    assembly_id: str | None = None,
    design_forces: dict[str, float] | None = None,
    math_to_bim: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """LOD 350-400 zero-gap steel column foundation stack:
    Baseplate (with >=50mm vent hole when Bp>600mm) + Cast-in Anchor Bolts & Template Plate +
    Welded Shear Key Lug in Grouted Pocket + Non-Shrink Grout Bed (25-50mm) + RCC Pedestal w/ Cage & Ties +
    Stepped RCC Footing + PCC Blinding + Separate Top Rebar Mat (12Ø @ 150 c/c) & Bottom Rebar Mat (16Ø @ 150 c/c).
    """
    from app.services.design.catalog_identity import ensure_component_identity

    cx, cy = float(xy[0]), float(xy[1])
    bp_w = max(float(baseplate_size_m[0]), float(col_flange_m) + 0.22)
    bp_d = max(float(baseplate_size_m[1]), float(col_depth_m) + 0.22)
    bp_t = float(baseplate_size_m[2])
    t_grout = max(0.025, min(0.050, float(grout_thickness_m)))
    ped_w = max(float(pedestal_size_m[0]), bp_w + 0.20)
    ped_d = max(float(pedestal_size_m[1]), bp_d + 0.20)
    ped_h = max(0.35, float(pedestal_size_m[2]))
    step_w, step_d, step_h = float(footing_step_size_m[0]), float(footing_step_size_m[1]), max(0.20, float(footing_step_size_m[2]))
    pad_w, pad_d, pad_h = float(footing_base_size_m[0]), float(footing_base_size_m[1]), max(0.35, float(footing_base_size_m[2]))
    pcc_t = max(0.075, float(pcc_thickness_m))
    lug_w, lug_t, lug_d = float(shear_lug_size_m[0]), float(shear_lug_size_m[1]), float(shear_lug_size_m[2])

    z_bp_top = float(base_z_m)
    z_bp_bot = z_bp_top - bp_t
    z_grout_bot = z_bp_bot - t_grout
    z_ped_top = z_grout_bot
    z_ped_bot = z_ped_top - ped_h
    z_step_bot = z_ped_bot - step_h
    z_pad_bot = z_step_bot - pad_h
    z_pcc_bot = z_pad_bot - pcc_t

    rad = math.radians(rotation_z_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def _wxy(lx: float, ly: float) -> tuple[float, float]:
        return (round(cx + lx * ca - ly * sa, 4), round(cy + lx * sa + ly * ca, 4))

    vent_dia_mm = 50.0 if max(bp_w, bp_d) > 0.60 else 0.0
    bp_area_net = max(0.01, bp_w * bp_d - (math.pi * (vent_dia_mm / 2000.0) ** 2 if vent_dia_mm else 0.0))
    bp_vol_mm3 = bp_area_net * bp_t * 1e9
    bp_mass_kg = round(bp_vol_mm3 * 7.85e-6, 3)

    lug_vol_mm3 = lug_w * lug_t * lug_d * 1e9
    lug_mass_kg = round(lug_vol_mm3 * 7.85e-6, 3)

    bp_meta: dict[str, Any] = {
        "baseplate": True,
        "piece_mark": "BP-1",
        "catalog_id": "str_conn_baseplate",
        "variant_id": "BP-650X450X40-4M24" if max(bp_w, bp_d) >= 0.60 else "BP-450X450X25-4M24",
        "z_bottom": round(z_bp_bot, 4),
        "z_top": round(z_bp_top, 4),
        "net_volume_mm3": round(bp_vol_mm3, 2),
        "mass_kg": bp_mass_kg,
        "steel_plate_kg": bp_mass_kg,
        "cg_xyz_m": [round(cx, 4), round(cy, 4), round(z_bp_bot + bp_t * 0.5, 4)],
        "erection_shim_mm": 6.0,
        "coating_spec": "Blast Sa 2.5 + 80um Zinc Phosphate Primer (ISO 12944 C3); contact faces masked",
    }
    if vent_dia_mm > 0:
        bp_meta["vent_hole_dia_mm"] = vent_dia_mm
    if assembly_id:
        bp_meta["assembly_id"] = assembly_id
    if math_to_bim:
        bp_meta["math_to_bim"] = dict(math_to_bim)

    bp_obj = prim_box(
        f"{name_prefix}_baseplate",
        "base_plates",
        (cx, cy, round(z_bp_bot + bp_t * 0.5, 4)),
        (bp_w, bp_d, bp_t),
        rotation_z_deg=rotation_z_deg,
        quantity_included=False,
        meta=bp_meta,
    )

    grout_obj = prim_box(
        f"{name_prefix}_grout_bed",
        "grout_bed",
        (cx, cy, round(z_grout_bot + t_grout * 0.5, 4)),
        (bp_w + 0.04, bp_d + 0.04, t_grout),
        rotation_z_deg=rotation_z_deg,
        quantity_included=False,
        meta={
            "grout_bed": True,
            "grout_thickness_mm": round(t_grout * 1000.0, 1),
            "grout_grade": "M50 Non-Shrink Cementitious Grout",
            "catalog_id": "str_conn_baseplate",
            "variant_id": "GROUT-BED-NS40",
            "z_bottom": round(z_grout_bot, 4),
            "z_top": round(z_bp_bot, 4),
            **({"assembly_id": assembly_id} if assembly_id else {}),
        },
    )
    grout_obj["material_family"] = "concrete"

    lug_obj = prim_box(
        f"{name_prefix}_shear_lug",
        "gusset_plates",
        (cx, cy, round(z_bp_bot - lug_d * 0.5, 4)),
        (lug_w, lug_t, lug_d),
        rotation_z_deg=rotation_z_deg,
        quantity_included=False,
        meta={
            "shear_lug": True,
            "stiffener": True,
            "piece_mark": "SL-1",
            "catalog_id": "str_conn_baseplate",
            "variant_id": "SHEAR-LUG-PL32X250",
            "grouted_shear_pocket_mm": [round((lug_w + 0.08) * 1000, 1), round((lug_t + 0.08) * 1000, 1), round((lug_d + 0.03) * 1000, 1)],
            "net_volume_mm3": round(lug_vol_mm3, 2),
            "mass_kg": lug_mass_kg,
            "steel_plate_kg": lug_mass_kg,
            "cg_xyz_m": [round(cx, 4), round(cy, 4), round(z_bp_bot - lug_d * 0.5, 4)],
            **({"assembly_id": assembly_id} if assembly_id else {}),
        },
    )

    # Cast-in anchor bolts + leveling nuts + washers + top heavy hex nuts + template plate
    cols_ab = 2
    rows_ab = max(2, math.ceil(anchor_bolt_count / 2))
    bx_off = min(bp_w * 0.5 - 0.050, max(col_flange_m * 0.5 + 0.055, bp_w * 0.34))
    by_off = min(bp_d * 0.5 - 0.050, max(col_depth_m * 0.5 + 0.055, bp_d * 0.32))
    x_coords = [-bx_off, bx_off]
    y_coords = [(-by_off + (2.0 * by_off) * (r / max(1, rows_ab - 1))) for r in range(rows_ab)]
    bolt_segs: list[dict[str, Any]] = []
    bolt_r_m = max(0.010, (anchor_bolt_dia_mm / 2000.0))
    nut_af = round(bolt_r_m * 3.1, 4)
    nut_h = round(max(0.014, bolt_r_m * 1.65), 4)
    w_outer = round(bolt_r_m * 2.1, 4)
    w_inner = round(bolt_r_m * 1.08, 4)
    z_anch_bot = z_ped_top - embedment_m
    z_anch_top = z_bp_top + 0.068
    for lx in x_coords:
        for ly in y_coords:
            wx, wy = _wxy(lx, ly)
            # Threaded anchor rod shank
            bolt_segs.append({"kind": "cylinder", "start": [wx, wy, round(z_anch_bot, 4)], "end": [wx, wy, round(z_anch_top, 4)], "radius_m": bolt_r_m})
            # Leveling washer + hex leveling nut under baseplate (Diagram 4A)
            bolt_segs.append({"kind": "washer", "center": [wx, wy, round(z_bp_bot - 0.003, 4)], "outer_radius_m": w_outer, "inner_radius_m": w_inner, "thickness_m": 0.006})
            bolt_segs.append({"kind": "hex_nut", "center": [wx, wy, round(z_bp_bot - 0.006 - nut_h * 0.5, 4)], "across_flats_m": nut_af, "height_m": nut_h, "bore_radius_m": bolt_r_m * 0.9})
            # Hardened top washer + primary heavy hex nut + jam lock nut
            bolt_segs.append({"kind": "washer", "center": [wx, wy, round(z_bp_top + 0.003, 4)], "outer_radius_m": w_outer, "inner_radius_m": w_inner, "thickness_m": 0.006})
            bolt_segs.append({"kind": "hex_nut", "center": [wx, wy, round(z_bp_top + 0.006 + nut_h * 0.5, 4)], "across_flats_m": nut_af, "height_m": nut_h, "bore_radius_m": bolt_r_m * 0.9})
            bolt_segs.append({"kind": "hex_nut", "center": [wx, wy, round(z_bp_top + 0.006 + nut_h * 1.45, 4)], "across_flats_m": nut_af, "height_m": round(nut_h * 0.72, 4), "bore_radius_m": bolt_r_m * 0.9})
    # Thin anchor setting template plate embedded near pedestal top
    bolt_segs.append({
        "kind": "box",
        "center": [round(cx, 4), round(cy, 4), round(z_ped_top - 0.04, 4)],
        "size": [round(bp_w * 0.92, 4), round(bp_d * 0.92, 4), 0.006],
        "rotation_z_deg": rotation_z_deg,
    })

    anchor_obj = prim_box(
        f"{name_prefix}_anchor_bolts",
        "bolts_fasteners",
        (cx, cy, round(0.5 * (z_anch_bot + z_anch_top), 4)),
        (bp_w, bp_d, round(z_anch_top - z_anch_bot, 4)),
        rotation_z_deg=rotation_z_deg,
        quantity_included=False,
        meta={
            "batched_segments": bolt_segs,
            "anchor_bolt_group": True,
            "template_plate_included": True,
            "leveling_nuts_included": True,
            "bolt_count": len(x_coords) * len(y_coords),
            "bolt_dia_mm": int(anchor_bolt_dia_mm),
            "bolt_grade": "ASTM F1554 Gr.55 / IS 5624",
            "fastener_spec": f"M{anchor_bolt_dia_mm}x{int((z_anch_top - z_anch_bot) * 1000)} Cast-In Anchor Bolt + Leveling Nut + Template Plate + Heavy Hex Nuts/Washers",
            "catalog_id": "hw.bolt.anchor_cast_in",
            "variant_id": "M24x450-J" if anchor_bolt_dia_mm == 24 else "M20x400-L",
            "connection_clearance": {
                "bolt_diameter_mm": float(anchor_bolt_dia_mm),
                "hole_diameter_mm": float(anchor_bolt_dia_mm + 4),
                "pitch_mm": round(min(2.0 * bx_off, 2.0 * by_off) * 1000.0, 1),
                "edge_distance_mm": round(min(bp_w * 0.5 - bx_off, bp_d * 0.5 - by_off) * 1000.0, 1),
                "wrench_clearance_mm": 125.0,
                "grip_length_mm": round((bp_t + t_grout) * 1000.0, 1),
                "shank_grip_ok": True,
                "erection_shim_mm": round(max(5.0, t_grout * 1000.0 * 0.15), 1),
            },
            **({"assembly_id": assembly_id} if assembly_id else {}),
        },
    )

    ped_obj = prim_box(
        f"{name_prefix}_pedestal",
        "pedestals",
        (cx, cy, round(z_ped_bot + ped_h * 0.5, 4)),
        (ped_w, ped_d, ped_h),
        rotation_z_deg=rotation_z_deg,
        meta={
            "rcc_pedestal": True,
            "catalog_id": "str_rcc_column",
            "variant_id": "RCC-PED-700X700",
            "z_bottom": round(z_ped_bot, 4),
            "z_top": round(z_ped_top, 4),
            **({"assembly_id": assembly_id} if assembly_id else {}),
        },
    )
    ped_obj["material_family"] = "concrete"

    ped_cage = build_batched_rebar_cage(
        f"{name_prefix}_pedestal_rebar_cage",
        (cx, cy, round(z_ped_bot + ped_h * 0.5, 4)),
        (ped_w, ped_d, ped_h),
        rotation_z_deg=rotation_z_deg,
        cover_m=cover_pedestal_m,
        member_type="column",
        has_structural_analysis_forces=bool(design_forces),
        design_forces=design_forces,
    )
    ped_cage["meta"] = ped_cage.get("meta") or {}
    ped_cage.setdefault("metadata", {})["pedestal_rebar_cage"] = True

    step_obj = prim_box(
        f"{name_prefix}_footing_step",
        "footings",
        (cx, cy, round(z_step_bot + step_h * 0.5, 4)),
        (step_w, step_d, step_h),
        rotation_z_deg=rotation_z_deg,
        meta={
            "stepped_footing": True,
            "footing_step": True,
            "catalog_id": "geo.shallow.pad_footing",
            "z_bottom": round(z_step_bot, 4),
            "z_top": round(z_ped_bot, 4),
            **({"assembly_id": assembly_id} if assembly_id else {}),
            **({"footing_design_forces": dict(design_forces)} if design_forces else {}),
        },
    )
    step_obj["material_family"] = "concrete"

    pad_obj = prim_box(
        f"{name_prefix}_footing_pad",
        "footings",
        (cx, cy, round(z_pad_bot + pad_h * 0.5, 4)),
        (pad_w, pad_d, pad_h),
        rotation_z_deg=rotation_z_deg,
        meta={
            "stepped_footing": True,
            "footing_base_pad": True,
            "catalog_id": "geo.shallow.pad_footing",
            "z_bottom": round(z_pad_bot, 4),
            "z_top": round(z_step_bot, 4),
            **({"assembly_id": assembly_id} if assembly_id else {}),
            **({"footing_design_forces": dict(design_forces)} if design_forces else {}),
        },
    )
    pad_obj["material_family"] = "concrete"

    top_mat_obj = build_rebar_mat(
        f"{name_prefix}_footing_top_mat",
        (cx, cy, round(z_pad_bot + pad_h * 0.5, 4)),
        (pad_w, pad_d, pad_h),
        rotation_z_deg=rotation_z_deg,
        cover_m=cover_footing_m,
        bar_radius_m=float(top_mat_dia_mm) / 2000.0,
        max_bars_per_dir=max(4, min(10, int(round(max(pad_w, pad_d) / (mat_spacing_mm / 1000.0))))),
        double_layer=True,
        z_layer_select="top",
        bar_dia_mm=float(top_mat_dia_mm),
        spacing_mm=float(mat_spacing_mm),
        extra_meta={
            "mat_position": "top_mat",
            "rebar_spec": f"{int(top_mat_dia_mm)}Ø @ {int(mat_spacing_mm)} c/c (Top Mat)",
            "host_component_id": f"{name_prefix}_footing_pad",
        },
    )

    bot_mat_obj = build_rebar_mat(
        f"{name_prefix}_footing_bottom_mat",
        (cx, cy, round(z_pad_bot + pad_h * 0.5, 4)),
        (pad_w, pad_d, pad_h),
        rotation_z_deg=rotation_z_deg,
        cover_m=cover_footing_m,
        bar_radius_m=float(bottom_mat_dia_mm) / 2000.0,
        max_bars_per_dir=max(4, min(10, int(round(max(pad_w, pad_d) / (mat_spacing_mm / 1000.0))))),
        double_layer=True,
        z_layer_select="bottom",
        bar_dia_mm=float(bottom_mat_dia_mm),
        spacing_mm=float(mat_spacing_mm),
        extra_meta={
            "mat_position": "bottom_mat",
            "rebar_spec": f"{int(bottom_mat_dia_mm)}Ø @ {int(mat_spacing_mm)} c/c (Bottom Mat)",
            "host_component_id": f"{name_prefix}_footing_pad",
        },
    )

    pcc_obj = prim_box(
        f"{name_prefix}_pcc_blinding",
        "blinding",
        (cx, cy, round(z_pcc_bot + pcc_t * 0.5, 4)),
        (pad_w + 0.30, pad_d + 0.30, pcc_t),
        rotation_z_deg=rotation_z_deg,
        meta={
            "pcc_blinding": True,
            "concrete_grade": "M15 PCC Blinding",
            "catalog_id": "geo.shallow.pad_footing",
            "z_bottom": round(z_pcc_bot, 4),
            "z_top": round(z_pad_bot, 4),
            **({"assembly_id": assembly_id} if assembly_id else {}),
        },
    )
    pcc_obj["material_family"] = "concrete"

    from app.services.design.layer_taxonomy import classify_layer

    parts = [
        bp_obj,
        grout_obj,
        lug_obj,
        anchor_obj,
        ped_obj,
        ped_cage,
        step_obj,
        pad_obj,
        top_mat_obj,
        bot_mat_obj,
        pcc_obj,
    ]
    for p in parts:
        layer = str(p.get("layer") or p.get("category") or "foundation")
        layer_info = classify_layer(layer)
        cid = str(p.get("id") or p.get("name") or f"{name_prefix}_part")
        p["id"] = cid
        p.setdefault("parent_id", None)
        p.setdefault("category", layer)
        p.setdefault("layer", layer)
        p.setdefault("structural_tier", layer_info.tier)
        p.setdefault("layer_group", layer_info.group)
        p.setdefault("material_family", layer_info.material_family)
        p.setdefault("visible", True)
        p.setdefault("locked", False)
        if not isinstance(p.get("geometry"), dict):
            sz = [max(1e-4, float(v)) for v in (p.get("size") or [0.1, 0.1, 0.1])]
            p["geometry"] = {"kind": str(p.get("kind") or "box"), "size": sz}
        if not isinstance(p.get("transform"), dict):
            pos = [float(v) for v in (p.get("center") or [cx, cy, z_bp_bot])]
            rz = float(p.get("rotation_z_deg") or 0.0)
            p["transform"] = {
                "position": pos,
                "rotation_deg": [0.0, 0.0, rz],
                "scale": [1.0, 1.0, 1.0],
            }
        if not isinstance(p.get("material"), dict):
            p["material"] = layer_info.material_dict()
        if not isinstance(p.get("quantity"), dict):
            p["quantity"] = {"included": bool(p.get("quantity_included", True))}
        meta_d = p.get("metadata") if isinstance(p.get("metadata"), dict) else {}
        if not p.get("catalog_id") and isinstance(meta_d.get("catalog_id"), str):
            p["catalog_id"] = meta_d["catalog_id"]
        ensure_component_identity(p, project_type="building", in_place=True)
    return parts


# Re-export LOD 400 structural steel primitives & connection assemblies
from app.services.design.steel_primitives import (  # noqa: E402, F401
    build_beam_column_connection,
    build_channel_section,
    build_column_baseplate_assembly,
    build_composite_shear_studs,
    build_floor_beam_girder_connection,
    build_i_section_member,
    build_plate_girder_field_splice,
    build_plate_girder_stiffeners_and_crossframe,
    build_pylon_cable_saddle_box,
    build_stay_cable_deck_anchorage,
    build_truss_node_gusset,
)
