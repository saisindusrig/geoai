"""Civil-engineering-grade LOD 400 parametric structural steel primitives and connection assemblies.

Generates true extruded I/H-sections (ISMB/ISHB/W-shapes), cold-formed C-channels,
bolted column baseplates with non-shrink grout pads, anchor bolts & wing stiffeners,
extended end-plate moment connections with HSFG bolt clusters & continuity plates,
composite headed Nelson shear studs, double-sided truss node gussets, and plate-girder
web stiffeners with X-type cross-frame diaphragms.
"""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import ISO_METRIC_BOLTS, STEEL_DENSITY_KG_M3, iso_bolt_geometry
from app.services.design.parametric_primitives import prim_box, prim_cylinder, prim_extrusion


def _i_profile_2d(depth_m: float, flange_w_m: float, web_thk: float, flange_thk: float) -> list[tuple[float, float]]:
    """Return 12-point watertight Wide-Flange I/H-section 2D polygon centered at (0, 0).

    u = flange width axis ([-bf/2, +bf/2]), v = web depth axis ([-d/2, +d/2]).
    """
    hd = max(0.06, depth_m * 0.5)
    hf = max(0.04, flange_w_m * 0.5)
    hw = max(0.008, min(hf * 0.45, web_thk * 0.5))
    tf = max(0.010, min(hd * 0.40, flange_thk))
    return [
        (-hf, -hd),
        (hf, -hd),
        (hf, -hd + tf),
        (hw, -hd + tf),
        (hw, hd - tf),
        (hf, hd - tf),
        (hf, hd),
        (-hf, hd),
        (-hf, hd - tf),
        (-hw, hd - tf),
        (-hw, -hd + tf),
        (-hf, -hd + tf),
    ]


def _c_channel_2d(depth_m: float, flange_w_m: float, thk: float) -> list[tuple[float, float]]:
    """Return 8-point cold-formed C-channel 2D polygon centered at (0, 0)."""
    hd = max(0.04, depth_m * 0.5)
    hf = max(0.025, flange_w_m * 0.5)
    t = max(0.006, min(hd * 0.28, hf * 0.35, thk))
    return [
        (-hf, -hd),
        (hf, -hd),
        (hf, -hd + t),
        (-hf + t, -hd + t),
        (-hf + t, hd - t),
        (hf, hd - t),
        (hf, hd),
        (-hf, hd),
    ]


def _i_profile_filleted_2d(
    depth_m: float,
    flange_w_m: float,
    web_thk: float,
    flange_thk: float,
    root_radius_m: float = 0.012,
    toe_radius_m: float = 0.0,
    flange_taper_deg: float = 0.0,
    arc_segs: int = 4,
) -> list[tuple[float, float]]:
    """High-detail Wide-Flange I/H-section polygon with R1 root fillets, R2 toe fillets, and flange taper."""
    hd = max(0.06, depth_m * 0.5)
    hf = max(0.04, flange_w_m * 0.5)
    hw = max(0.008, min(hf * 0.45, web_thk * 0.5))
    tf = max(0.010, min(hd * 0.40, flange_thk))
    rr = max(0.0, min(root_radius_m, hf - hw - 0.002, hd - tf - 0.002))
    r2 = max(0.0, min(toe_radius_m, tf * 0.45, hf - hw - rr - 0.001))
    tan_t = math.tan(math.radians(max(0.0, min(15.0, flange_taper_deg))))
    x_mid = 0.5 * (hf + hw)
    dy_tip = (hf - x_mid) * tan_t
    dy_root = (hw - x_mid) * tan_t
    tf_tip = max(0.004, tf - dy_tip)
    tf_root = min(hd * 0.45, tf - dy_root)

    if rr < 0.002 and r2 < 0.001 and tan_t <= 1e-5:
        return _i_profile_2d(depth_m, flange_w_m, web_thk, flange_thk)

    def _arc(cx: float, cy: float, rad: float, a0: float, a1: float) -> list[tuple[float, float]]:
        return [
            (round(cx + rad * math.cos(a0 + (a1 - a0) * (k / max(1, arc_segs - 1))), 6),
             round(cy + rad * math.sin(a0 + (a1 - a0) * (k / max(1, arc_segs - 1))), 6))
            for k in range(max(2, arc_segs))
        ]

    pts: list[tuple[float, float]] = [(-hf, -hd), (hf, -hd)]
    if r2 >= 0.001:
        pts.extend(_arc(hf - r2, -hd + tf_tip - r2, r2, 0.0, math.pi * 0.5))
    else:
        pts.append((hf, -hd + tf_tip))
    if rr >= 0.002:
        pts.extend(_arc(hw + rr, -hd + tf_root + rr, rr, -math.pi * 0.5, -math.pi))
        pts.extend(_arc(hw + rr, hd - tf_root - rr, rr, math.pi, math.pi * 0.5))
    else:
        pts.extend([(hw, -hd + tf_root), (hw, hd - tf_root)])
    if r2 >= 0.001:
        pts.extend(_arc(hf - r2, hd - tf_tip + r2, r2, -math.pi * 0.5, 0.0))
    else:
        pts.append((hf, hd - tf_tip))
    pts.extend([(hf, hd), (-hf, hd)])
    if r2 >= 0.001:
        pts.extend(_arc(-hf + r2, hd - tf_tip + r2, r2, math.pi, math.pi * 1.5))
    else:
        pts.append((-hf, hd - tf_tip))
    if rr >= 0.002:
        pts.extend(_arc(-hw - rr, hd - tf_root - rr, rr, math.pi * 0.5, 0.0))
        pts.extend(_arc(-hw - rr, -hd + tf_root + rr, rr, 0.0, -math.pi * 0.5))
    else:
        pts.extend([(-hw, hd - tf_root), (-hw, -hd + tf_root)])
    if r2 >= 0.001:
        pts.extend(_arc(-hf + r2, -hd + tf_tip - r2, r2, math.pi * 0.5, math.pi))
    else:
        pts.append((-hf, -hd + tf_tip))
    return pts


def _c_channel_filleted_2d(
    depth_m: float,
    flange_w_m: float,
    thk: float,
    flange_thk: float | None = None,
    root_radius_m: float = 0.008,
    toe_radius_m: float = 0.0,
    flange_taper_deg: float = 0.0,
    arc_segs: int = 4,
) -> list[tuple[float, float]]:
    """High-detail rolled/cold-formed C-channel 2D polygon with R1/R2 fillets and taper."""
    hd = max(0.04, depth_m * 0.5)
    hf = max(0.025, flange_w_m * 0.5)
    tw = max(0.005, min(hf * 0.45, thk))
    tf = max(0.005, min(hd * 0.35, flange_thk if flange_thk is not None else tw))
    rr = max(0.0, min(root_radius_m, hf * 2.0 - tw - 0.002, hd - tf - 0.002))
    r2 = max(0.0, min(toe_radius_m, tf * 0.45))
    tan_t = math.tan(math.radians(max(0.0, min(15.0, flange_taper_deg))))
    x_mid = 0.0
    tf_tip = max(0.004, tf - (hf - x_mid) * tan_t)
    tf_root = min(hd * 0.42, tf - (-hf + tw - x_mid) * tan_t)
    if rr < 0.002 and r2 < 0.001 and tan_t <= 1e-5:
        return _c_channel_2d(depth_m, flange_w_m, tf)

    def _arc(cx: float, cy: float, rad: float, a0: float, a1: float) -> list[tuple[float, float]]:
        return [
            (round(cx + rad * math.cos(a0 + (a1 - a0) * (k / max(1, arc_segs - 1))), 6),
             round(cy + rad * math.sin(a0 + (a1 - a0) * (k / max(1, arc_segs - 1))), 6))
            for k in range(max(2, arc_segs))
        ]

    pts: list[tuple[float, float]] = [(-hf, -hd), (hf, -hd)]
    if r2 >= 0.001:
        pts.extend(_arc(hf - r2, -hd + tf_tip - r2, r2, 0.0, math.pi * 0.5))
    else:
        pts.append((hf, -hd + tf_tip))
    if rr >= 0.002:
        pts.extend(_arc(-hf + tw + rr, -hd + tf_root + rr, rr, -math.pi * 0.5, -math.pi))
        pts.extend(_arc(-hf + tw + rr, hd - tf_root - rr, rr, math.pi, math.pi * 0.5))
    else:
        pts.extend([(-hf + tw, -hd + tf_root), (-hf + tw, hd - tf_root)])
    if r2 >= 0.001:
        pts.extend(_arc(hf - r2, hd - tf_tip + r2, r2, -math.pi * 0.5, 0.0))
    else:
        pts.append((hf, hd - tf_tip))
    pts.extend([(hf, hd), (-hf, hd)])
    return pts


def _z_purlin_2d(depth_m: float, flange_w_m: float, thk: float, lip_m: float = 0.025) -> list[tuple[float, float]]:
    """Return 12-point cold-formed lipped Z-purlin 2D polygon centered at (0, 0)."""
    hd = max(0.04, depth_m * 0.5)
    hf = max(0.025, flange_w_m)
    t = max(0.0018, min(hd * 0.15, hf * 0.25, thk))
    lip = max(t * 2.5, min(hd * 0.45, lip_m))
    return [
        (-hf, -hd + lip),
        (-hf, -hd),
        (t * 0.5, -hd),
        (t * 0.5, hd - t),
        (hf - t, hd - t),
        (hf - t, hd - lip),
        (hf, hd - lip),
        (hf, hd),
        (-t * 0.5, hd),
        (-t * 0.5, -hd + t),
        (-hf + t, -hd + t),
        (-hf + t, -hd + lip),
    ]


def build_i_section_member(
    name: str,
    layer: str,
    center: tuple[float, float, float],
    length_m: float,
    depth_m: float,
    flange_w_m: float,
    *,
    axis: str = "Z",
    web_thk: float | None = None,
    flange_thk: float | None = None,
    rotation_z_deg: float = 0.0,
    pitch_deg: float = 0.0,
    section_label: str = "ISMB 400",
    root_radius_mm: float = 12.0,
    toe_radius_mm: float = 0.0,
    flange_taper_deg: float = 0.0,
    filleted: bool = False,
    rbs_cut_depth_mm: float = 0.0,
    rat_hole_radius_mm: float = 0.0,
    piece_mark: str | None = None,
    coating_spec: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extruded Wide-Flange I/H-section along Z/X/Y (12-pt default or opt-in filleted R1/R2/taper)."""
    tw = web_thk if web_thk is not None else max(0.012, round(depth_m * 0.045, 4))
    tf = flange_thk if flange_thk is not None else max(0.018, round(depth_m * 0.075, 4))
    if filleted:
        poly = _i_profile_filleted_2d(
            depth_m,
            flange_w_m,
            tw,
            tf,
            root_radius_m=max(0.0, root_radius_mm) / 1000.0,
            toe_radius_m=max(0.0, toe_radius_mm) / 1000.0,
            flange_taper_deg=flange_taper_deg,
        )
    else:
        poly = _i_profile_2d(depth_m, flange_w_m, tw, tf)

    axis_u = axis.upper()
    if axis_u == "Z":
        # Vertical column extruded along world Z
        rot_deg: tuple[float, float, float] | None = (0.0, 0.0, rotation_z_deg)
    elif axis_u == "X":
        # Horizontal beam/girder along world X (u -> Y flange width, v -> Z web depth, z -> X span)
        rot_deg = (90.0 + pitch_deg, 0.0, 90.0 + rotation_z_deg)
    else:
        # Horizontal beam along world Y (u -> X flange width, v -> Z web depth, z -> -Y span)
        rot_deg = (90.0 + pitch_deg, 0.0, rotation_z_deg)

    # Exact cross-sectional steel area (m2) including root fillet contribution
    r1_m = max(0.0, float(root_radius_mm)) / 1000.0
    a_fillet = 4.0 * (1.0 - math.pi * 0.25) * (r1_m**2)
    steel_area_m2 = round(2.0 * flange_w_m * tf + max(0.01, depth_m - 2.0 * tf) * tw + a_fillet, 5)
    m: dict[str, Any] = {
        "steel_profile": "I_SECTION",
        "section_label": section_label,
        "member_axis": axis_u,
        "depth_m": round(depth_m, 4),
        "flange_w_m": round(flange_w_m, 4),
        "web_thk_m": round(tw, 4),
        "flange_thk_m": round(tf, 4),
        "root_radius_mm": round(float(root_radius_mm), 2),
        "toe_radius_mm": round(float(toe_radius_mm), 2),
        "flange_taper_deg": round(float(flange_taper_deg), 2),
        "filleted": bool(filleted),
        "length_m": round(length_m, 3),
        "steel_area_m2": steel_area_m2,
    }
    if rbs_cut_depth_mm > 0.0:
        m["rbs_cut_depth_mm"] = round(float(rbs_cut_depth_mm), 2)
    if rat_hole_radius_mm > 0.0:
        m["rat_hole_radius_mm"] = round(float(rat_hole_radius_mm), 2)
    if piece_mark:
        m["piece_mark"] = piece_mark
    if coating_spec:
        m["coating_spec"] = coating_spec
    if meta:
        m.update(meta)
    return prim_extrusion(
        name,
        layer,
        poly,
        max(0.08, length_m),
        center=center,
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rot_deg,
        volume_factor=round(steel_area_m2 / max(1e-4, depth_m * flange_w_m), 4),
        meta=m,
    )


def build_channel_section(
    name: str,
    layer: str,
    center: tuple[float, float, float],
    length_m: float,
    depth_m: float,
    flange_w_m: float,
    *,
    axis: str = "X",
    thk: float | None = None,
    rotation_z_deg: float = 0.0,
    pitch_deg: float = 0.0,
    section_label: str = "ISMC 200",
    root_radius_mm: float = 8.0,
    toe_radius_mm: float = 0.0,
    flange_taper_deg: float = 0.0,
    filleted: bool = False,
    piece_mark: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extruded C-channel profile for purlins, girts, cap channels, and struts (8-pt default or filleted)."""
    t = thk if thk is not None else max(0.008, round(depth_m * 0.055, 4))
    if filleted:
        poly = _c_channel_filleted_2d(
            depth_m,
            flange_w_m,
            t,
            root_radius_m=max(0.0, root_radius_mm) / 1000.0,
            toe_radius_m=max(0.0, toe_radius_mm) / 1000.0,
            flange_taper_deg=flange_taper_deg,
        )
    else:
        poly = _c_channel_2d(depth_m, flange_w_m, t)
    axis_u = axis.upper()
    if axis_u == "X":
        rot_deg = (90.0 + pitch_deg, 0.0, 90.0 + rotation_z_deg)
    elif axis_u == "Y":
        rot_deg = (90.0 + pitch_deg, 0.0, rotation_z_deg)
    else:
        rot_deg = (0.0, 0.0, rotation_z_deg)

    steel_area_m2 = round((depth_m + 2.0 * max(0.01, flange_w_m - t)) * t, 5)
    m: dict[str, Any] = {
        "steel_profile": "C_CHANNEL",
        "section_label": section_label,
        "member_axis": axis_u,
        "root_radius_mm": round(float(root_radius_mm), 2),
        "toe_radius_mm": round(float(toe_radius_mm), 2),
        "flange_taper_deg": round(float(flange_taper_deg), 2),
        "filleted": bool(filleted),
        "length_m": round(length_m, 3),
        "steel_area_m2": steel_area_m2,
    }
    if piece_mark:
        m["piece_mark"] = piece_mark
    if meta:
        m.update(meta)
    return prim_extrusion(
        name,
        layer,
        poly,
        max(0.08, length_m),
        center=center,
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rot_deg,
        volume_factor=round(steel_area_m2 / max(1e-4, depth_m * flange_w_m), 4),
        meta=m,
    )


def build_column_baseplate_assembly(
    prefix: str,
    base_xy: tuple[float, float],
    z_top_of_footing: float,
    col_depth: float,
    col_flange_w: float,
    *,
    rotation_z_deg: float = 0.0,
    n_bolts: int = 4,
    bolt_dia_mm: int = 24,
    plate_thk_m: float | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Exact zero-gap column baseplate assembly: 50mm grout pad -> thick steel baseplate -> batched anchor bolts -> wing stiffeners.

    Returns (objects, z_column_start) so the steel column lands dead-flush on top of the baseplate with 0mm gap.
    """
    cx, cy = base_xy
    grout_h = 0.05
    plate_h = round(max(0.025, float(plate_thk_m)), 4) if plate_thk_m is not None else 0.036
    plate_w = round(max(col_flange_w + 0.28, 0.56), 3)
    plate_d = round(max(col_depth + 0.28, 0.56), 3)
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            round(cx + lx * c - ly * s, 3),
            round(cy + lx * s + ly * c, 3),
            round(lz, 3),
        )

    z_grout_top = z_top_of_footing + grout_h
    z_plate_top = z_grout_top + plate_h

    objs: list[dict[str, Any]] = [
        # 1. 50mm non-shrink cementitious grout pad flush on concrete pedestal/footing
        prim_box(
            f"{prefix}_grout_pad",
            "grout_pad",
            (cx, cy, z_top_of_footing + grout_h * 0.5),
            (plate_w + 0.06, plate_d + 0.06, grout_h),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={"baseplate_grout_pad": True, "z_bottom": round(z_top_of_footing, 4), "z_top": round(z_grout_top, 4)},
        ),
        # 2. Heavy steel baseplate seated dead-flush on grout pad
        prim_box(
            f"{prefix}_baseplate",
            "base_plates",
            (cx, cy, z_grout_top + plate_h * 0.5),
            (plate_w, plate_d, plate_h),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "column_baseplate": True,
                "steel_plate_kg": round(plate_w * plate_d * plate_h * STEEL_DENSITY_KG_M3, 1),
                "z_bottom": round(z_grout_top, 4),
                "z_top": round(z_plate_top, 4),
            },
        ),
    ]

    # 3. Batched anchor bolts (embedded into concrete below + washer/hex nut above baseplate)
    bx_off = plate_w * 0.5 - 0.075
    by_off = plate_d * 0.5 - 0.075
    bolt_coords: list[tuple[float, float]] = [
        (-bx_off, -by_off), (bx_off, -by_off), (bx_off, by_off), (-bx_off, by_off),
    ]
    if n_bolts >= 6:
        bolt_coords.extend([(0.0, -by_off), (0.0, by_off)])
    if n_bolts >= 8:
        bolt_coords.extend([(-bx_off, 0.0), (bx_off, 0.0)])

    bolt_r = max(0.014, (bolt_dia_mm / 1000.0) * 0.55)
    nut_r = bolt_r * 1.75
    segs: list[dict[str, Any]] = []
    for lx, ly in bolt_coords:
        # Threaded anchor rod embedded 0.35m into concrete pedestal and projecting 0.07m above plate
        segs.append({
            "kind": "cylinder",
            "start": list(world_pt(lx, ly, z_top_of_footing - 0.35)),
            "end": list(world_pt(lx, ly, z_plate_top + 0.07)),
            "radius_m": bolt_r,
        })
        # Heavy hex nut + washer sitting flush on top of baseplate
        segs.append({
            "kind": "cylinder",
            "start": list(world_pt(lx, ly, z_plate_top)),
            "end": list(world_pt(lx, ly, z_plate_top + 0.032)),
            "radius_m": nut_r,
        })
    bolt_tag = f"M{bolt_dia_mm}"
    bolt_spec = ISO_METRIC_BOLTS.get(bolt_tag)
    iso_geom = (
        iso_bolt_geometry(bolt_spec.nominal_dia_mm, bolt_spec.pitch_mm)
        if bolt_spec is not None
        else None
    )
    objs.append(
        prim_box(
            f"{prefix}_anchor_bolts",
            "bolts_fasteners",
            (cx, cy, z_plate_top - 0.14),
            (plate_w, plate_d, 0.42),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "batched_segments": segs,
                "anchor_bolt_group": True,
                "bolt_count": len(bolt_coords),
                "bolt_dia_mm": bolt_dia_mm,
                "bolt_grade": "ASTM F1554 Gr.55 / 8.8",
                "fastener_spec": f"M{bolt_dia_mm}×450 ASTM F1554 Gr.8.8 Cast-In Anchor Bolt + Heavy Hex Nut & Washer",
                "fastener_role": "Steel Column Baseplate Holding-Down Anchorage",
                "pretension_kn": 180 if bolt_dia_mm >= 24 else 125,
                "nut_washer_sets": len(bolt_coords) * 2,
                **({"iso_bolt": iso_geom} if iso_geom else {}),
            },
        )
    )

    # 4. Vertical triangular wing stiffener gussets welded between baseplate and column flanges
    stiff_h = 0.22
    stiff_w = max(0.08, (plate_d - col_depth) * 0.46)
    for sy_s in (-1.0, 1.0):
        for sx_s in (-1.0, 1.0):
            sx_pos = sx_s * (col_flange_w * 0.34)
            sy_pos = sy_s * (col_depth * 0.5 + stiff_w * 0.5)
            objs.append(
                prim_box(
                    f"{prefix}_stiff_{int(sx_s>0)}_{int(sy_s>0)}",
                    "gusset_plates",
                    world_pt(sx_pos, sy_pos, z_plate_top + stiff_h * 0.5),
                    (0.022, stiff_w, stiff_h),
                    rotation_z_deg=rotation_z_deg,
                    quantity_included=False,
                    meta={"baseplate_stiffener": True, "steel_plate_kg": round(0.022 * stiff_w * stiff_h * STEEL_DENSITY_KG_M3, 1)},
                )
            )

    return objs, round(z_plate_top, 4)


def build_beam_column_connection(
    prefix: str,
    joint_center: tuple[float, float, float],
    beam_axis: str,
    side_sign: float,
    col_half_w: float,
    beam_depth: float,
    beam_flange_w: float,
    *,
    include_haunch: bool = False,
    include_continuity_plates: bool = True,
    bolt_dia_mm: int = 20,
    plate_thk_m: float | None = None,
) -> list[dict[str, Any]]:
    """Bolted extended end-plate moment connection + batched HSFG bolts + column web continuity plates + optional eave haunch."""
    jx, jy, jz = joint_center
    s = 1.0 if side_sign >= 0 else -1.0
    ep_thk = round(max(0.018, float(plate_thk_m)), 4) if plate_thk_m is not None else 0.026
    ep_h = beam_depth + 0.16
    ep_w = beam_flange_w + 0.06
    objs: list[dict[str, Any]] = []

    if beam_axis.upper() == "X":
        ep_pos = (round(jx + s * (col_half_w + ep_thk * 0.5), 3), jy, jz)
        ep_size = (ep_thk, ep_w, ep_h)
        # 6-bolt HSFG cluster penetrating end-plate and column flange
        bolt_segs = []
        for by in (-ep_w * 0.34, ep_w * 0.34):
            for bz in (-beam_depth * 0.38, 0.0, beam_depth * 0.38):
                bolt_segs.append({
                    "kind": "cylinder",
                    "start": [round(ep_pos[0] - 0.045, 3), round(jy + by, 3), round(jz + bz, 3)],
                    "end": [round(ep_pos[0] + 0.045, 3), round(jy + by, 3), round(jz + bz, 3)],
                    "radius_m": 0.015,
                })
    else:
        ep_pos = (jx, round(jy + s * (col_half_w + ep_thk * 0.5), 3), jz)
        ep_size = (ep_w, ep_thk, ep_h)
        bolt_segs = []
        for bx in (-ep_w * 0.34, ep_w * 0.34):
            for bz in (-beam_depth * 0.38, 0.0, beam_depth * 0.38):
                bolt_segs.append({
                    "kind": "cylinder",
                    "start": [round(jx + bx, 3), round(ep_pos[1] - 0.045, 3), round(jz + bz, 3)],
                    "end": [round(jx + bx, 3), round(ep_pos[1] + 0.045, 3), round(jz + bz, 3)],
                    "radius_m": 0.015,
                })

    objs.append(
        prim_box(
            f"{prefix}_end_plate",
            "gusset_plates",
            ep_pos,
            ep_size,
            quantity_included=False,
            meta={"moment_end_plate": True, "steel_plate_kg": round(ep_thk * ep_w * ep_h * STEEL_DENSITY_KG_M3, 1)},
        )
    )
    hsfg_tag = f"M{bolt_dia_mm}"
    hsfg_spec = ISO_METRIC_BOLTS.get(hsfg_tag)
    hsfg_iso = (
        iso_bolt_geometry(hsfg_spec.nominal_dia_mm, hsfg_spec.pitch_mm)
        if hsfg_spec is not None
        else None
    )
    objs.append(
        prim_box(
            f"{prefix}_hsfg_bolts",
            "bolts_fasteners",
            ep_pos,
            (ep_size[0] + 0.08, ep_size[1] + 0.08, ep_h),
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "hsfg_bolt_group": True,
                "bolt_count": len(bolt_segs),
                "bolt_dia_mm": bolt_dia_mm,
                "bolt_grade": "HSFG Gr.10.9",
                "fastener_spec": f"M{bolt_dia_mm}×85 HSFG Gr.10.9 Preloaded End-Plate Bolt + Hex Nut & 2 Hardened Washers",
                "fastener_role": "Extended End-Plate Moment Frame Connection",
                "pretension_kn": 160 if bolt_dia_mm <= 20 else 220,
                "nut_washer_sets": len(bolt_segs) * 3,
                **({"iso_bolt": hsfg_iso} if hsfg_iso else {}),
            },
        )
    )

    # Column web horizontal continuity plates aligned with beam top & bottom flanges
    if include_continuity_plates:
        for c_tag, fz in (("top", beam_depth * 0.46), ("bot", -beam_depth * 0.46)):
            objs.append(
                prim_box(
                    f"{prefix}_continuity_{c_tag}",
                    "gusset_plates",
                    (jx, jy, round(jz + fz, 3)),
                    (col_half_w * 1.85, col_half_w * 1.85, 0.022),
                    quantity_included=False,
                    meta={"continuity_plate": True, "steel_plate_kg": round((col_half_w * 1.85) ** 2 * 0.022 * STEEL_DENSITY_KG_M3, 1)},
                )
            )

    # Optional welded tapered eave knee haunch (used on PEB/industrial portal frames)
    if include_haunch:
        haunch_len = 1.45
        haunch_d = beam_depth * 0.85
        if beam_axis.upper() == "Y":
            h_poly = [(0.0, 0.0), (s * haunch_len, 0.0), (0.0, -haunch_d)]
            if s < 0:
                h_poly = list(reversed(h_poly))
            objs.append(
                prim_extrusion(
                    f"{prefix}_eave_haunch",
                    "steel",
                    h_poly,
                    beam_flange_w * 0.92,
                    center=(jx, round(jy + s * (col_half_w + ep_thk), 3), round(jz - beam_depth * 0.46, 3)),
                    rotation_deg=(90.0, 0.0, 90.0),
                    meta={"welded_eave_haunch": True, "steel_plate_kg": round(0.5 * haunch_len * haunch_d * 0.018 * STEEL_DENSITY_KG_M3, 1)},
                )
            )
    return objs


def build_composite_shear_studs(
    name: str,
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    *,
    spacing_m: float = 0.85,
    stud_height_m: float = 0.13,
    twin_row_offset_m: float = 0.065,
) -> dict[str, Any]:
    """Batched rows of headed Nelson composite shear studs along a steel beam/girder top flange."""
    sx, sy, sz = start_xyz
    ex, ey, ez = end_xyz
    dx, dy, dz = ex - sx, ey - sy, ez - sz
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    n_pairs = max(3, min(32, int(length / max(0.35, spacing_m))))

    # Transverse unit vector in XY plane for twin stud rows
    horiz = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / horiz, dx / horiz

    segs: list[dict[str, Any]] = []
    for i in range(n_pairs):
        t = (i + 0.5) / n_pairs
        px, py, pz = sx + dx * t, sy + dy * t, sz + dz * t
        for row_s in (-1.0, 1.0):
            rx, ry = round(px + nx * row_s * twin_row_offset_m, 3), round(py + ny * row_s * twin_row_offset_m, 3)
            # Stud shank (19mm dia) + forged head (32mm dia)
            segs.append({"kind": "cylinder", "start": [rx, ry, round(pz, 3)], "end": [rx, ry, round(pz + stud_height_m, 3)], "radius_m": 0.012})
            segs.append({"kind": "cylinder", "start": [rx, ry, round(pz + stud_height_m - 0.018, 3)], "end": [rx, ry, round(pz + stud_height_m, 3)], "radius_m": 0.022})

    cx, cy, cz = (sx + ex) * 0.5, (sy + ey) * 0.5, (sz + ez) * 0.5 + stud_height_m * 0.5
    return prim_box(
        name,
        "shear_studs",
        (cx, cy, cz),
        (max(0.2, abs(dx) + 0.2), max(0.2, abs(dy) + 0.2), stud_height_m + 0.05),
        quantity_included=False,
        meta={
            "batched_segments": segs,
            "composite_shear_studs": True,
            "stud_count": n_pairs * 2,
            "stud_dia_mm": 19,
            "bolt_grade": "ISO 13918 SD1 (fu=450 MPa)",
            "fastener_spec": "Ø19×140mm Headed Nelson Composite Shear Stud (Arc-Welded + Ceramic Ferrule)",
            "fastener_role": "Composite Steel-Concrete Deck Shear Transfer",
        },
    )


def build_truss_node_gusset(
    prefix: str,
    node_xyz: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    plate_w: float = 0.72,
    plate_h: float = 0.56,
    chord_half_w: float = 0.16,
    double_sided: bool = True,
) -> list[dict[str, Any]]:
    """Double-sided bolted truss node gusset plates + batched HSFG bolt cluster."""
    nx, ny, nz = node_xyz
    rad = math.radians(rotation_z_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(nx + lx * c - ly * s, 3), round(ny + lx * s + ly * c, 3), round(nz + lz, 3))

    sides = (-1.0, 1.0) if double_sided else (1.0,)
    objs: list[dict[str, Any]] = []
    for si, side in enumerate(sides):
        objs.append(
            prim_box(
                f"{prefix}_gusset_{si+1}",
                "gusset_plates",
                world_pt(0.0, side * (chord_half_w + 0.012), 0.0),
                (plate_w, 0.022, plate_h),
                rotation_z_deg=rotation_z_deg,
                quantity_included=False,
                meta={"truss_node_gusset": True, "steel_plate_kg": round(plate_w * 0.022 * plate_h * STEEL_DENSITY_KG_M3, 1)},
            )
        )
    # 6-bolt HSFG cluster spanning through both gusset plates & chord web
    bolt_segs: list[dict[str, Any]] = []
    span_y = chord_half_w + 0.04
    for bx in (-plate_w * 0.30, 0.0, plate_w * 0.30):
        for bz in (-plate_h * 0.26, plate_h * 0.26):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(bx, -span_y, bz)),
                "end": list(world_pt(bx, span_y, bz)),
                "radius_m": 0.015,
            })
    objs.append(
        prim_box(
            f"{prefix}_bolts",
            "bolts_fasteners",
            node_xyz,
            (plate_w, span_y * 2.0, plate_h),
            rotation_z_deg=rotation_z_deg,
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "hsfg_bolt_group": True,
                "bolt_count": len(bolt_segs),
                "bolt_dia_mm": 22,
                "bolt_grade": "HSFG Gr.10.9",
                "fastener_spec": "M22×95 HSFG Gr.10.9 Slip-Critical Truss Gusset Bolt + Nut & 2 Washers",
                "fastener_role": "Double-Sided Truss Node Gusset Connection",
                "pretension_kn": 190,
                "nut_washer_sets": len(bolt_segs) * 3,
            },
        )
    )
    return objs


def build_plate_girder_stiffeners_and_crossframe(
    prefix: str,
    station_xyz: tuple[float, float, float],
    girder_offsets: list[float],
    girder_d: float,
    *,
    bearing_deg: float = 0.0,
    is_support: bool = False,
) -> list[dict[str, Any]]:
    """Vertical plate-girder web stiffeners on every girder + true X-type steel cross-frame diaphragms between girders."""
    cx, cy, cz = station_xyz
    rad = math.radians(bearing_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(cx + lx * c - ly * s, 3), round(cy + lx * s + ly * c, 3), round(cz + lz, 3))

    objs: list[dict[str, Any]] = []
    stiff_thk = 0.028 if is_support else 0.018
    stiff_h = max(0.35, girder_d - 0.08)
    for gi, gy in enumerate(girder_offsets):
        objs.append(
            prim_box(
                f"{prefix}_web_stiff_{gi+1}",
                "gusset_plates",
                world_pt(0.0, gy, 0.0),
                (stiff_thk, 0.44, stiff_h),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"plate_girder_stiffener": True, "is_bearing_stiffener": is_support, "steel_plate_kg": round(stiff_thk * 0.44 * stiff_h * STEEL_DENSITY_KG_M3, 1)},
            )
        )

    # True X-type steel cross-frame diaphragms + top/bottom chord struts + central/corner gusset plates between adjacent girders
    hd = girder_d * 0.36
    for gi in range(len(girder_offsets) - 1):
        y0, y1 = girder_offsets[gi], girder_offsets[gi + 1]
        p_bl, p_tl = world_pt(0.0, y0, -hd), world_pt(0.0, y0, hd)
        p_br, p_tr = world_pt(0.0, y1, -hd), world_pt(0.0, y1, hd)
        objs.append(prim_cylinder(f"{prefix}_xf_top_{gi+1}", "diaphragms", p_tl, p_tr, 0.065, meta={"cross_frame_strut": True}))
        objs.append(prim_cylinder(f"{prefix}_xf_bot_{gi+1}", "diaphragms", p_bl, p_br, 0.065, meta={"cross_frame_strut": True}))
        objs.append(prim_cylinder(f"{prefix}_xf_diag_a_{gi+1}", "bracing", p_bl, p_tr, 0.055, meta={"cross_frame_x_brace": True}))
        objs.append(prim_cylinder(f"{prefix}_xf_diag_b_{gi+1}", "bracing", p_tl, p_br, 0.055, meta={"cross_frame_x_brace": True}))
        objs.append(
            prim_box(
                f"{prefix}_xf_gusset_{gi+1}",
                "gusset_plates",
                world_pt(0.0, (y0 + y1) * 0.5, 0.0),
                (0.020, 0.38, 0.34),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"cross_frame_gusset": True, "steel_plate_kg": round(0.020 * 0.38 * 0.34 * STEEL_DENSITY_KG_M3, 1)},
            )
        )
        # 6xM20 HSFG bolt cluster fastening cross-frame X-diagonals & corner tabs to web stiffeners and center gusset
        xf_bolts: list[dict[str, Any]] = []
        ym = (y0 + y1) * 0.5
        for by, bz in ((ym - 0.11, -0.09), (ym + 0.11, 0.09), (y0 + 0.06, -hd), (y0 + 0.06, hd), (y1 - 0.06, -hd), (y1 - 0.06, hd)):
            xf_bolts.append({
                "kind": "cylinder",
                "start": list(world_pt(-0.032, by, bz)),
                "end": list(world_pt(0.032, by, bz)),
                "radius_m": 0.013,
            })
        objs.append(
            prim_box(
                f"{prefix}_xf_bolts_{gi+1}",
                "bolts_fasteners",
                world_pt(0.0, ym, 0.0),
                (0.08, max(0.4, abs(y1 - y0)), girder_d * 0.8),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={
                    "batched_segments": xf_bolts,
                    "hsfg_bolt_group": True,
                    "bolt_count": len(xf_bolts),
                    "bolt_dia_mm": 20,
                    "bolt_grade": "HSFG Gr.10.9",
                    "fastener_spec": "M20×75 HSFG Gr.10.9 Cross-Frame Diaphragm Gusset Bolt + Nut & 2 Washers",
                    "fastener_role": "Cross-Frame Bracing to Web-Stiffener Gusset Connection",
                    "pretension_kn": 160,
                    "nut_washer_sets": len(xf_bolts) * 3,
                },
            )
        )
    return objs


def build_plate_girder_field_splice(
    prefix: str,
    girder_center_xyz: tuple[float, float, float],
    girder_d: float,
    flange_w: float,
    *,
    bearing_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Bolted web + top/bottom flange field splice plates with HSFG Gr.10.9 bolt clusters at span contraflexure points."""
    cx, cy, cz = girder_center_xyz
    rad = math.radians(bearing_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(cx + lx * c - ly * s, 3), round(cy + lx * s + ly * c, 3), round(cz + lz, 3))

    splice_len = 0.72
    web_h = max(0.32, girder_d - 0.16)
    plate_thk = 0.020
    objs: list[dict[str, Any]] = []

    # Double-sided web splice plates + top & bottom outer flange splice plates
    for si, side in enumerate((-1.0, 1.0)):
        objs.append(
            prim_box(
                f"{prefix}_web_splice_{si+1}",
                "gusset_plates",
                world_pt(0.0, side * 0.026, 0.0),
                (splice_len, plate_thk, web_h),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"field_splice_plate": True, "steel_plate_kg": round(splice_len * plate_thk * web_h * STEEL_DENSITY_KG_M3, 1)},
            )
        )
    for tag, fz in (("top", girder_d * 0.5 + 0.012), ("bot", -girder_d * 0.5 - 0.012)):
        objs.append(
            prim_box(
                f"{prefix}_flange_splice_{tag}",
                "gusset_plates",
                world_pt(0.0, 0.0, fz),
                (splice_len * 0.88, flange_w * 0.92, plate_thk),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"field_splice_plate": True, "steel_plate_kg": round(splice_len * 0.88 * flange_w * 0.92 * plate_thk * STEEL_DENSITY_KG_M3, 1)},
            )
        )

    # Batched HSFG bolt cluster (4 columns x 3 web rows + 4 flange bolts)
    bolt_segs: list[dict[str, Any]] = []
    for bx in (-0.24, -0.09, 0.09, 0.24):
        for bz in (-web_h * 0.32, 0.0, web_h * 0.32):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(bx, -0.055, bz)),
                "end": list(world_pt(bx, 0.055, bz)),
                "radius_m": 0.015,
            })
        for fy in (-flange_w * 0.30, flange_w * 0.30):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(bx, fy, -girder_d * 0.5 - 0.036)),
                "end": list(world_pt(bx, fy, -girder_d * 0.5 + 0.048)),
                "radius_m": 0.015,
            })
    objs.append(
        prim_box(
            f"{prefix}_bolts",
            "bolts_fasteners",
            girder_center_xyz,
            (splice_len, flange_w, girder_d + 0.08),
            rotation_z_deg=bearing_deg,
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "hsfg_bolt_group": True,
                "bolt_count": len(bolt_segs),
                "bolt_dia_mm": 24,
                "bolt_grade": "HSFG Gr.10.9",
                "fastener_spec": "M24×100 HSFG Gr.10.9 Slip-Critical Girder Field-Splice Bolt + Nut & 2 Washers",
                "fastener_role": "Plate-Girder Web & Flange Bolted Field Splice",
                "pretension_kn": 220,
                "nut_washer_sets": len(bolt_segs) * 3,
            },
        )
    )
    return objs


def build_floor_beam_girder_connection(
    prefix: str,
    station_xyz: tuple[float, float, float],
    girder_offsets: list[float],
    floor_beam_depth: float,
    *,
    bearing_deg: float = 0.0,
) -> list[dict[str, Any]]:
    """Bolted double clip-angle / shear end-plate connections fastening transverse steel floor beams to longitudinal plate girders."""
    cx, cy, cz = station_xyz
    rad = math.radians(bearing_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(cx + lx * c - ly * s, 3), round(cy + lx * s + ly * c, 3), round(cz + lz, 3))

    objs: list[dict[str, Any]] = []
    plate_h = max(0.28, floor_beam_depth - 0.08)
    bolt_segs: list[dict[str, Any]] = []
    for gi, gy in enumerate(girder_offsets):
        # Welded/bolted shear connection tab at girder web
        inward = -1.0 if gy > 0.05 else (1.0 if gy < -0.05 else 0.0)
        sides = (inward,) if abs(inward) > 0.5 else (-1.0, 1.0)
        for s_idx, y_dir in enumerate(sides):
            py_local = gy + y_dir * 0.045
            objs.append(
                prim_box(
                    f"{prefix}_clip_{gi+1}_{s_idx+1}",
                    "gusset_plates",
                    world_pt(0.0, py_local, 0.0),
                    (0.18, 0.022, plate_h),
                    rotation_z_deg=bearing_deg,
                    quantity_included=False,
                    meta={"floor_beam_clip_plate": True, "steel_plate_kg": round(0.18 * 0.022 * plate_h * STEEL_DENSITY_KG_M3, 1)},
                )
            )
            for bx in (-0.055, 0.055):
                for bz in (-plate_h * 0.30, plate_h * 0.30):
                    bolt_segs.append({
                        "kind": "cylinder",
                        "start": list(world_pt(bx, py_local - 0.032, bz)),
                        "end": list(world_pt(bx, py_local + 0.032, bz)),
                        "radius_m": 0.014,
                    })
    if bolt_segs:
        span_w = max(0.5, max(girder_offsets) - min(girder_offsets) + 0.2)
        objs.append(
            prim_box(
                f"{prefix}_bolts",
                "bolts_fasteners",
                station_xyz,
                (0.24, span_w, plate_h + 0.06),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={
                    "batched_segments": bolt_segs,
                    "hsfg_bolt_group": True,
                    "bolt_count": len(bolt_segs),
                    "bolt_dia_mm": 22,
                    "bolt_grade": "HSFG Gr.10.9",
                    "fastener_spec": "M22×85 HSFG Gr.10.9 Floor-Beam Shear Clip Bolt + Nut & 2 Washers",
                    "fastener_role": "Transverse Floor-Beam to Longitudinal Plate-Girder Connection",
                    "pretension_kn": 190,
                    "nut_washer_sets": len(bolt_segs) * 3,
                },
            )
        )
    return objs


def build_stay_cable_deck_anchorage(
    prefix: str,
    girder_attach_xyz: tuple[float, float, float],
    pylon_anchor_xyz: tuple[float, float, float],
    *,
    side_sign: float,
    bearing_deg: float = 0.0,
    girder_d: float = 1.6,
    outreach_m: float = 1.75,
    strand_count: int = 37,
) -> tuple[list[dict[str, Any]], tuple[float, float, float]]:
    """LOD 400 stay-cable deck anchorage: bolted steel outrigger delta-bracket (12xM22 HSFG bolts to edge girder)
    projecting outboard beneath the cantilever soffit past the barrier edge + inclined steel guide sleeve
    + elastomeric internal damper + multi-strand wedge anchor head & threaded ring nut aligned along the 3D cable vector.
    """
    gx, gy, gz = girder_attach_xyz
    rad = math.radians(bearing_deg)
    c, s = math.cos(rad), math.sin(rad)
    sgn = 1.0 if side_sign >= 0 else -1.0

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(gx + lx * c - ly * s, 3), round(gy + lx * s + ly * c, 3), round(gz + lz, 3))

    # Outrigger delta-bracket projects outboard beneath the cantilever soffit so stay cables clear the deck fascia & crash barriers cleanly
    reach = max(0.85, outreach_m)
    out_off = sgn * reach
    anchor_base = world_pt(0.0, out_off, 0.06)
    px, py, pz = pylon_anchor_xyz
    dx, dy, dz = px - anchor_base[0], py - anchor_base[1], pz - anchor_base[2]
    dist = max(1.0, math.sqrt(dx * dx + dy * dy + dz * dz))
    ux, uy, uz = dx / dist, dy / dist, dz / dist

    objs: list[dict[str, Any]] = []
    brk_h = max(0.68, min(1.15, girder_d * 0.62))
    # 1. Twin vertical steel delta-gusset webs + outboard anchor blister bolted to edge girder web beneath cantilever soffit
    for wi, lx_off in enumerate((-0.26, 0.26)):
        objs.append(
            prim_box(
                f"{prefix}_delta_web_{wi+1}",
                "gusset_plates",
                world_pt(lx_off, sgn * (reach * 0.52), -0.04),
                (0.026, reach + 0.12, brk_h),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"stay_outrigger_gusset": True, "steel_plate_kg": round(0.026 * (reach + 0.12) * brk_h * STEEL_DENSITY_KG_M3, 1)},
            )
        )
    objs.append(
        prim_box(
            f"{prefix}_outrigger_housing",
            "gusset_plates",
            world_pt(0.0, sgn * (reach - 0.12), 0.02),
            (0.58, 0.58, brk_h * 0.78),
            rotation_z_deg=bearing_deg,
            quantity_included=False,
            meta={"stay_anchor_blister": True, "steel_plate_kg": round(0.58 * 0.58 * 0.032 * 4 * STEEL_DENSITY_KG_M3, 1)},
        )
    )

    # 2. 12xM22 HSFG Gr.10.9 bolt cluster bolting outrigger end-plate directly to edge plate-girder web & stiffener
    bolt_segs: list[dict[str, Any]] = []
    for lx_b in (-0.20, -0.07, 0.07, 0.20):
        for lz_b in (-brk_h * 0.34, 0.0, brk_h * 0.34):
            bolt_segs.append({
                "kind": "cylinder",
                "start": list(world_pt(lx_b, -sgn * 0.04, lz_b)),
                "end": list(world_pt(lx_b, sgn * 0.09, lz_b)),
                "radius_m": 0.015,
            })
    objs.append(
        prim_box(
            f"{prefix}_girder_bolts",
            "bolts_fasteners",
            world_pt(0.0, sgn * 0.03, 0.0),
            (0.52, 0.18, brk_h),
            rotation_z_deg=bearing_deg,
            quantity_included=False,
            meta={
                "batched_segments": bolt_segs,
                "hsfg_bolt_group": True,
                "bolt_count": len(bolt_segs),
                "bolt_dia_mm": 22,
                "bolt_grade": "HSFG Gr.10.9",
                "fastener_spec": "M22×95 HSFG Gr.10.9 Stay-Outrigger Bracket Bolt + Hex Nut & 2 Washers",
                "fastener_role": "Stay-Cable Deck Outrigger Bracket to Edge Plate-Girder Connection",
                "pretension_kn": 190,
                "nut_washer_sets": len(bolt_segs) * 3,
            },
        )
    )

    # 3. Inclined steel guide pipe + internal elastomeric friction damper + neoprene boot + bottom multi-strand wedge head & lock nut
    back_pt = (
        round(anchor_base[0] - ux * 0.52, 3),
        round(anchor_base[1] - uy * 0.52, 3),
        round(anchor_base[2] - uz * 0.52, 3),
    )
    pipe_exit = (
        round(anchor_base[0] + ux * 1.65, 3),
        round(anchor_base[1] + uy * 1.65, 3),
        round(anchor_base[2] + uz * 1.65, 3),
    )
    damper_exit = (
        round(anchor_base[0] + ux * 1.92, 3),
        round(anchor_base[1] + uy * 1.92, 3),
        round(anchor_base[2] + uz * 1.92, 3),
    )
    wedge_cap_end = (
        round(anchor_base[0] - ux * 0.84, 3),
        round(anchor_base[1] - uy * 0.84, 3),
        round(anchor_base[2] - uz * 0.84, 3),
    )
    objs.append(
        prim_cylinder(
            f"{prefix}_guide_pipe",
            "steel",
            back_pt,
            pipe_exit,
            0.135,
            quantity_included=False,
            meta={"stay_guide_pipe": True, "steel_plate_kg": 118.0},
        )
    )
    objs.append(
        prim_cylinder(
            f"{prefix}_damper_boot",
            "bearings",
            pipe_exit,
            damper_exit,
            0.155,
            quantity_included=False,
            meta={"stay_elastomeric_damper": True},
        )
    )
    # Multi-strand wedge anchor socket + threaded ring nut + 6xM16 damper flange cap screws
    anchor_hdw_segs = [
        # Bearing collar & threaded adjustable ring nut under outrigger socket
        {"kind": "cylinder", "start": list(back_pt), "end": [round(back_pt[0] - ux * 0.16, 3), round(back_pt[1] - uy * 0.16, 3), round(back_pt[2] - uz * 0.16, 3)], "radius_m": 0.185},
        # Multi-strand wedge plate + greased corrosion protection cap
        {"kind": "cylinder", "start": [round(back_pt[0] - ux * 0.16, 3), round(back_pt[1] - uy * 0.16, 3), round(back_pt[2] - uz * 0.16, 3)], "end": list(wedge_cap_end), "radius_m": 0.145},
    ]
    objs.append(
        prim_box(
            f"{prefix}_wedge_socket",
            "bolts_fasteners",
            back_pt,
            (0.45, 0.45, 0.45),
            quantity_included=False,
            meta={
                "batched_segments": anchor_hdw_segs,
                "cable_wedge_anchorage": True,
                "bolt_count": 1,
                "bolt_dia_mm": 165,
                "bolt_grade": "EN 10138 / PTI Stay-Anchorage 1860 MPa",
                "fastener_spec": f"{strand_count}-Strand (Ø15.7mm) Stay-Cable Wedge Anchor Head + Threaded Ring Nut & 6×M16 Cap Screws",
                "fastener_role": "Stay-Cable Deck Multi-Strand Wedge Socket & Tension Ring Nut",
                "cable_strands": strand_count,
                "cap_screw_count": 6,
            },
        )
    )
    # Return cable start slightly inside the damper boot so there is 0.0mm visual or physical discontinuity
    socket_pt = (
        round(anchor_base[0] + ux * 1.78, 3),
        round(anchor_base[1] + uy * 1.78, 3),
        round(anchor_base[2] + uz * 1.78, 3),
    )
    return objs, socket_pt


def build_pylon_cable_saddle_box(
    prefix: str,
    leg_xy: tuple[float, float],
    z_box_bottom: float,
    z_box_top: float,
    cable_terminations: list[tuple[float, float, tuple[float, float, float]]],
    *,
    leg_size_xy: tuple[float, float] = (2.1, 1.85),
    bearing_deg: float = 0.0,
    strand_count: int = 37,
) -> list[dict[str, Any]]:
    """Composite steel pylon stay-cable anchor box with recessed inclined bearing plates, internal multi-strand wedge heads
    (0mm back-face protrusion!), and bolted steel inspection cover plates (8xM20 hex bolts).

    cable_terminations: list of (z_anchor, d_sign, deck_socket_xyz) where d_sign in (-1.0, +1.0) indicates longitudinal face.
    """
    lx_c, ly_c = leg_xy
    rad = math.radians(bearing_deg)
    c, s = math.cos(rad), math.sin(rad)

    def world_pt(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (round(lx_c + lx * c - ly * s, 3), round(ly_c + lx * s + ly * c, 3), round(lz, 3))

    box_h = max(1.2, z_box_top - z_box_bottom)
    box_cz = 0.5 * (z_box_bottom + z_box_top)
    leg_dx, leg_dy = leg_size_xy
    objs: list[dict[str, Any]] = [
        # Composite internal/collar steel anchor box integrated into upper pylon tower head
        prim_box(
            f"{prefix}_steel_box",
            "gusset_plates",
            (lx_c, ly_c, round(box_cz, 3)),
            (leg_dx + 0.14, leg_dy + 0.14, box_h),
            rotation_z_deg=bearing_deg,
            quantity_included=False,
            meta={
                "pylon_steel_anchor_box": True,
                "steel_plate_kg": round(2.0 * (leg_dx + leg_dy) * box_h * 0.036 * STEEL_DENSITY_KG_M3, 1),
            },
        )
    ]

    # Recessed bearing sleeves + internal wedge anchor heads strictly inside the pylon face (zero rear protrusion!)
    wedge_segs: list[dict[str, Any]] = []
    half_x = (leg_dx + 0.14) * 0.5
    for z_anc, d_sign, deck_pt in cable_terminations:
        sgn = 1.0 if d_sign >= 0 else -1.0
        face_pt = world_pt(sgn * (half_x + 0.02), 0.0, z_anc)
        dx, dy, dz = deck_pt[0] - face_pt[0], deck_pt[1] - face_pt[1], deck_pt[2] - face_pt[2]
        dist = max(1.0, math.sqrt(dx * dx + dy * dy + dz * dz))
        ux, uy, uz = dx / dist, dy / dist, dz / dist
        # External steel trumpet collar projecting 0.36m toward the stay cable
        collar_end = (round(face_pt[0] + ux * 0.38, 3), round(face_pt[1] + uy * 0.38, 3), round(face_pt[2] + uz * 0.38, 3))
        # Internal recessed multi-strand wedge socket inside the steel box (recessed 0.55m inward, well clear of opposite wall!)
        recess_end = (round(face_pt[0] - ux * 0.52, 3), round(face_pt[1] - uy * 0.52, 3), round(face_pt[2] - uz * 0.52, 3))
        wedge_segs.append({"kind": "cylinder", "start": list(face_pt), "end": list(collar_end), "radius_m": 0.155})
        wedge_segs.append({"kind": "cylinder", "start": list(face_pt), "end": list(recess_end), "radius_m": 0.175})

    if wedge_segs:
        objs.append(
            prim_box(
                f"{prefix}_wedge_heads",
                "bolts_fasteners",
                (lx_c, ly_c, round(box_cz, 3)),
                (leg_dx + 0.6, leg_dy + 0.3, box_h),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={
                    "batched_segments": wedge_segs,
                    "cable_wedge_anchorage": True,
                    "bolt_count": len(cable_terminations),
                    "bolt_dia_mm": 165,
                    "bolt_grade": "EN 10138 / PTI Stay-Anchorage 1860 MPa",
                    "fastener_spec": f"{strand_count}-Strand (Ø15.7mm) Pylon Saddle Wedge Anchor Head + Lock Ring & 6×M16 Cap Screws",
                    "fastener_role": "Pylon Steel Anchor-Box Stay-Cable Termination",
                    "cable_strands": strand_count,
                    "cap_screw_count": len(cable_terminations) * 6,
                },
            )
        )

    # Bolted lateral steel inspection cover plates + 8xM20 Gr.8.8 stainless hex bolts per side
    cover_bolts: list[dict[str, Any]] = []
    half_y = (leg_dy + 0.14) * 0.5
    for si, y_sgn in enumerate((-1.0, 1.0)):
        objs.append(
            prim_box(
                f"{prefix}_access_cover_{si+1}",
                "base_plates",
                world_pt(0.0, y_sgn * (half_y + 0.014), box_cz),
                (leg_dx * 0.68, 0.024, box_h * 0.82),
                rotation_z_deg=bearing_deg,
                quantity_included=False,
                meta={"pylon_inspection_cover": True, "steel_plate_kg": round(leg_dx * 0.68 * 0.024 * box_h * 0.82 * STEEL_DENSITY_KG_M3, 1)},
            )
        )
        for bx in (-leg_dx * 0.28, leg_dx * 0.28):
            for z_frac in (-0.34, -0.11, 0.11, 0.34):
                zb = box_cz + box_h * z_frac
                cover_bolts.append({
                    "kind": "cylinder",
                    "start": list(world_pt(bx, y_sgn * (half_y - 0.02), zb)),
                    "end": list(world_pt(bx, y_sgn * (half_y + 0.048), zb)),
                    "radius_m": 0.014,
                })
    objs.append(
        prim_box(
            f"{prefix}_cover_bolts",
            "bolts_fasteners",
            (lx_c, ly_c, round(box_cz, 3)),
            (leg_dx, leg_dy + 0.24, box_h),
            rotation_z_deg=bearing_deg,
            quantity_included=False,
            meta={
                "batched_segments": cover_bolts,
                "hsfg_bolt_group": True,
                "bolt_count": len(cover_bolts),
                "bolt_dia_mm": 20,
                "bolt_grade": "ISO 3506 A4-80 / Gr.8.8",
                "fastener_spec": "M20×65 A4-80 Stainless Hex Cover Bolt + EPDM Sealing Washer",
                "fastener_role": "Pylon Steel Anchor-Box Inspection Cover Fastening",
                "pretension_kn": 115,
                "nut_washer_sets": len(cover_bolts) * 2,
            },
        )
    )
    return objs


def build_z_purlin_section(
    name: str,
    layer: str,
    center: tuple[float, float, float],
    length_m: float,
    depth_m: float = 0.15,
    flange_w_m: float = 0.05,
    *,
    thk: float = 0.002,
    lip_m: float = 0.025,
    axis: str = "Y",
    rotation_z_deg: float = 0.0,
    pitch_deg: float = 0.0,
    section_label: str = "Z-PURLIN 150x50x25x2.0",
    piece_mark: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cold-formed lipped Z-purlin section (default 150x50x25x2.0) for PEB roofs."""
    poly = _z_purlin_2d(depth_m, flange_w_m, thk, lip_m=lip_m)
    axis_u = axis.upper()
    if axis_u == "X":
        rot_deg = (90.0 + pitch_deg, 0.0, 90.0 + rotation_z_deg)
    elif axis_u == "Y":
        rot_deg = (90.0 + pitch_deg, 0.0, rotation_z_deg)
    else:
        rot_deg = (0.0, 0.0, rotation_z_deg)
    steel_area_m2 = round((max(0.02, depth_m - 2 * thk) + 2 * max(0.01, flange_w_m - thk) + 2 * lip_m) * thk, 6)
    m: dict[str, Any] = {
        "steel_profile": "Z_PURLIN",
        "section_label": section_label,
        "member_axis": axis_u,
        "lip_mm": round(lip_m * 1000.0, 1),
        "length_m": round(length_m, 3),
        "steel_area_m2": steel_area_m2,
    }
    if piece_mark:
        m["piece_mark"] = piece_mark
    if meta:
        m.update(meta)
    return prim_extrusion(
        name,
        layer,
        poly,
        max(0.08, length_m),
        center=center,
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rot_deg,
        volume_factor=round(steel_area_m2 / max(1e-4, depth_m * flange_w_m * 2.0), 4),
        meta=m,
    )
