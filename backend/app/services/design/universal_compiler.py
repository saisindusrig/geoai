"""Universal 5-tier multi-layer structural 3D compiler and layer-by-layer BOQ calculator."""

from __future__ import annotations

import math
from typing import Any

from app.services.calculations import concrete as conc_calc
from app.services.design.alignment_geometry import (
    AlignmentContext,
    assign_segment_stations,
    corridor_segment_boxes,
    offset_corridor_segment_boxes,
    offset_point,
    pier_stations,
    polyline_segments,
    refine_polyline_for_vertical_ramps,
    sample_station,
    smooth_centerline_xy,
)
from app.services.design.elevation_profile import ElevationProfile
from app.services.design.geometry_metadata import geometry_spec_metadata
from app.services.design.layer_taxonomy import TIER_LABELS, TIER_ORDER
from app.services.design.parametric_primitives import (
    build_approach_slab_and_embankment,
    build_batched_rebar_cage,
    build_bearing_pedestal_and_shear_keys,
    build_chamfered_pier_column,
    build_circular_column_cage,
    build_foundation_assembly,
    build_modular_expansion_joint,
    build_nj_barrier_segment,
    build_pier_diaphragm_with_manhole,
    build_pt_anchorage_assembly,
    build_rebar_mat,
    build_scour_riprap_apron,
    build_sculpted_hammerhead_pier_cap,
    build_tapered_cantilever_segment,
    build_trapezoidal_box_web_segment,
    polygon_area_xy,
    prim_box,
    prim_cylinder,
    prim_extrusion,
)
from app.services.design.universal_spec import UniversalStructuralSpec


def _ground_z(profile: ElevationProfile | None, station_m: float) -> float:
    if profile is None or profile.mode == "flat":
        return 0.0
    return profile.z_at_station(station_m)


def _seg_boxes(
    name_prefix: str,
    layer: str,
    segments: list[dict],
    width_m: float,
    thickness_m: float,
    *,
    z_fn,
    z_at_station=None,
) -> list[dict]:
    return corridor_segment_boxes(
        segments,
        width_m=width_m,
        thickness_m=thickness_m,
        z_center=z_fn,
        layer=layer,
        name_prefix=name_prefix,
        z_at_station=z_at_station,
    )


def _off_boxes(
    name_prefix: str,
    layer: str,
    segments: list[dict],
    width_m: float,
    thickness_m: float,
    *,
    offset_m: float,
    z_fn,
    z_at_station=None,
) -> list[dict]:
    return offset_corridor_segment_boxes(
        segments,
        offset_m=abs(offset_m),
        side="left" if offset_m >= 0 else "right",
        width_m=width_m,
        thickness_m=thickness_m,
        z_center=z_fn,
        layer=layer,
        name_prefix=name_prefix,
        z_at_station=z_at_station,
    )


def _emit_seg_box(objs: list[dict[str, Any]], box_obj: dict, layer: str, *, quantity_included: bool = True) -> None:
    rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
    objs.append(
        prim_box(
            box_obj["name"],
            layer,
            tuple(box_obj["center"]),
            tuple(box_obj["size"]),
            rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
            rotation_deg=rot3,
            quantity_included=quantity_included,
        )
    )


def _off_pt(x: float, y: float, bearing_deg: float, signed_offset: float) -> tuple[float, float]:
    return offset_point(x, y, bearing_deg, abs(signed_offset), "left" if signed_offset >= 0 else "right")


def _segment_points(
    alignment_ctx: AlignmentContext | None,
    length_m: float,
    *,
    ramp_len_m: float = 0.0,
) -> tuple[list[tuple[float, float]], list[dict], float]:
    if alignment_ctx is not None:
        pts = smooth_centerline_xy(alignment_ctx.centerline_xy, max_step_m=6.0, fillet_radius_m=45.0)
        total_len = alignment_ctx.length_m
    else:
        half = length_m / 2.0
        # Always subdivide into <= 6m segments so haunched soffits & pier bearings meet with 0mm gap
        n_segs = max(8, min(28, int(round(length_m / 6.0))))
        pts = [(-half + length_m * (i / n_segs), 0.0) for i in range(n_segs + 1)]
        total_len = length_m
    if ramp_len_m > 0.0:
        pts = refine_polyline_for_vertical_ramps(pts, total_len, ramp_len_m, max_ramp_step_m=8.0)
    segs = polyline_segments(pts)
    if segs:
        assign_segment_stations(segs, pts, total_len)
        return pts, segs, total_len
    half = length_m / 2.0
    pts = [(-half, 0.0), (half, 0.0)]
    segs = polyline_segments(pts)
    assign_segment_stations(segs, pts, length_m)
    return pts, segs, length_m


def _compile_bridge_like(
    spec: UniversalStructuralSpec,
    alignment_ctx: AlignmentContext | None,
    elevation_profile: ElevationProfile | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dims = spec.dimensions
    deck_w = dims.width_m
    clearance = max(4.2, dims.clearance_m)
    pier_count = max(2, dims.span_count + 1)
    fd_depth = dims.foundation_depth_m
    deck_thk = 0.42
    asphalt_thk = 0.08
    bearing_h = 0.24
    girder_d = max(1.1, min(3.2, round(dims.span_length_m / 20.0, 2)))
    if spec.archetype == "bridge_truss":
        girder_d = max(2.6, min(5.5, round(dims.span_length_m / 12.0, 2)))

    raw_len = alignment_ctx.length_m if alignment_ctx is not None else dims.length_m
    ramp_len = min(raw_len * 0.24, max(28.0, clearance / 0.055)) if raw_len >= 60.0 else 0.0
    points, segments, length_m = _segment_points(alignment_ctx, dims.length_m, ramp_len_m=ramp_len)
    if ramp_len > 0.0:
        ramp_len = min(length_m * 0.24, max(28.0, clearance / 0.055))

    objs: list[dict[str, Any]] = []
    avoid = spec.site_constraints.avoid_stations or None
    stations = pier_stations(length_m, pier_count, avoid_zones=avoid)

    deck_top_rise = clearance + bearing_h + girder_d + deck_thk - 0.35

    def _ramp_factor(st: float) -> float:
        if ramp_len <= 1e-3:
            return 1.0
        if st <= 0.0 or st >= length_m:
            return 0.0
        if st < ramp_len:
            u = st / ramp_len
            return 3.0 * u * u - 2.0 * u * u * u
        if st > length_m - ramp_len:
            u = (length_m - st) / ramp_len
            return 3.0 * u * u - 2.0 * u * u * u
        return 1.0

    def deck_top_z(st: float) -> float:
        return _ground_z(elevation_profile, st) + 0.35 + _ramp_factor(st) * deck_top_rise

    def deck_center_z(st: float) -> float:
        return deck_top_z(st) - deck_thk / 2.0

    # Parabolically haunched girder depth for continuous box girders (sleek at mid-span, deeper over intermediate piers)
    inner_piers = stations[1:-1] if (spec.archetype == "bridge_box_girder" and len(stations) >= 3) else []
    haunch_half_span = max(8.0, float(dims.span_length_m or 32.0) * 0.34)

    def girder_d_at(st: float) -> float:
        if not inner_piers:
            return girder_d
        min_dist = min(abs(st - pst) for pst in inner_piers)
        # Flat horizontal pier-head bearing table (3.2m half-width) so bearings land dead-flush with 0mm gap
        if min_dist <= 3.2:
            return round(girder_d * 1.36, 3)
        if min_dist >= haunch_half_span:
            return round(girder_d * 0.82, 3)
        u = 1.0 - ((min_dist - 3.2) / max(1.0, haunch_half_span - 3.2))
        # Smooth quadratic parabolic haunch deepening into the pier-head bearing table
        return round(girder_d * (0.82 + 0.54 * u * u), 3)

    def super_base_z(st: float) -> float:
        return deck_top_z(st) - deck_thk - girder_d_at(st)

    # Tier 4 & Tier 5: Continuous deck, cantilevers, asphalt, NJ barriers, railings, markings along alignment
    core_w = max(4.0, deck_w - 2.4)
    cant_w = max(0.8, (deck_w - core_w) / 2.0)

    def deck_z_seg(seg: dict) -> float:
        return deck_center_z(seg["station_m"])

    def cant_z_seg(seg: dict) -> float:
        return deck_center_z(seg["station_m"]) + 0.05

    def asp_z_seg(seg: dict) -> float:
        return deck_top_z(seg["station_m"]) + asphalt_thk / 2.0

    def bar_z_seg(seg: dict) -> float:
        return deck_top_z(seg["station_m"]) + 0.5

    def rail_z_seg(seg: dict) -> float:
        return deck_top_z(seg["station_m"]) + 1.18

    def mark_z_seg(seg: dict) -> float:
        return deck_top_z(seg["station_m"]) + asphalt_thk + 0.01

    for di, box_obj in enumerate(_seg_boxes("deck_slab", "deck", segments, core_w, deck_thk, z_fn=deck_z_seg, z_at_station=deck_top_z)):
        _emit_seg_box(objs, box_obj, "deck")
        if spec.layers.include_rebar_detail:
            rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
            objs.append(build_rebar_mat(f"deck_rebar_{di+1}", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0), rotation_deg=rot3, cover_m=0.035, max_bars_per_dir=7))
    for side_tag, sign in (("left", 1.0), ("right", -1.0)):
        for ci, box_obj in enumerate(_off_boxes(f"cantilever_{side_tag}", "cantilevers", segments, cant_w, 0.28, offset_m=sign * (core_w / 2 + cant_w / 2), z_fn=cant_z_seg, z_at_station=deck_top_z)):
            rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
            pitch = rot3[1] if rot3 else 0.0
            objs.append(
                build_tapered_cantilever_segment(
                    box_obj["name"],
                    tuple(box_obj["center"]),
                    float(box_obj["size"][0]),
                    cant_w,
                    bearing_deg=float(box_obj.get("rotation_z_deg", 0.0)),
                    pitch_deg=pitch,
                    side_sign=sign,
                )
            )
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat(f"cantilever_{side_tag}_rebar_{ci+1}", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0), rotation_deg=rot3, cover_m=0.035, max_bars_per_dir=5, double_layer=False))

    if spec.layers.include_outer_finishes:
        for box_obj in _seg_boxes("road_surface", "asphalt", segments, max(2.0, deck_w - 1.1), asphalt_thk, z_fn=asp_z_seg, z_at_station=deck_top_z):
            _emit_seg_box(objs, box_obj, "asphalt")
        for box_obj in _seg_boxes("centerline_marking", "markings", segments, 0.18, 0.015, z_fn=mark_z_seg, z_at_station=deck_top_z):
            _emit_seg_box(objs, box_obj, "markings", quantity_included=False)
        for side_tag, sign in (("left", 1.0), ("right", -1.0)):
            off = sign * (deck_w / 2 - 0.28)
            for box_obj in _off_boxes(f"barrier_{side_tag}", "barriers", segments, 0.48, 0.95, offset_m=off, z_fn=bar_z_seg, z_at_station=deck_top_z):
                rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
                pitch = rot3[1] if rot3 else 0.0
                objs.append(
                    build_nj_barrier_segment(
                        box_obj["name"],
                        tuple(box_obj["center"]),
                        float(box_obj["size"][0]),
                        bearing_deg=float(box_obj.get("rotation_z_deg", 0.0)),
                        pitch_deg=pitch,
                        side_sign=sign,
                    )
                )
            # Twin horizontal steel guardrail bars (top handrail + mid-rail)
            for box_obj in _off_boxes(f"railing_top_{side_tag}", "railings", segments, 0.09, 0.09, offset_m=off, z_fn=lambda seg: deck_top_z(seg["station_m"]) + 1.32, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "railings")
            for box_obj in _off_boxes(f"railing_mid_{side_tag}", "railings", segments, 0.07, 0.07, offset_m=off, z_fn=lambda seg: deck_top_z(seg["station_m"]) + 1.08, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "railings")
        # Vertical steel guardrail stanchion posts spaced every ~4.0 m along both bridge edges
        post_count = max(4, min(36, int(length_m // 4.0) + 1))
        for pti in range(post_count):
            st_p = pti * (length_m / max(1, post_count - 1))
            ppx, ppy, ppb = sample_station(points, st_p)
            tz_p = deck_top_z(st_p)
            for s_tag, sign in (("l", 1.0), ("r", -1.0)):
                ox, oy = _off_pt(ppx, ppy, ppb, sign * (deck_w / 2 - 0.28))
                objs.append(prim_cylinder(f"railing_post_{s_tag}_{pti+1}", "railings", (ox, oy, tz_p + 0.94), (ox, oy, tz_p + 1.36), 0.042, quantity_included=False, meta={"guardrail_post": True}))
        if deck_w >= 10.0:
            for box_obj in _seg_boxes("median_barrier", "barriers", segments, 0.54, 0.85, z_fn=bar_z_seg, z_at_station=deck_top_z):
                rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
                pitch = rot3[1] if rot3 else 0.0
                objs.append(
                    build_nj_barrier_segment(
                        box_obj["name"],
                        tuple(box_obj["center"]),
                        float(box_obj["size"][0]),
                        bearing_deg=float(box_obj.get("rotation_z_deg", 0.0)),
                        pitch_deg=pitch,
                        is_median=True,
                    )
                )

    # Tier 2 Superstructure per archetype
    if spec.archetype == "bridge_box_girder":
        box_w = max(4.2, deck_w * 0.56)
        # Parabolically haunched trapezoidal hollow box girder: soffit slab + sloped trapezoidal webs w/ internal 45-deg fillets + rebar + twin PT ducts
        for si, box_obj in enumerate(_seg_boxes("box_soffit", "concrete", segments, box_w * 0.64, 0.30, z_fn=lambda seg: super_base_z(seg["station_m"]) + 0.15, z_at_station=lambda st: super_base_z(st) + 0.15)):
            _emit_seg_box(objs, box_obj, "concrete")
            if spec.layers.include_rebar_detail:
                rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
                objs.append(build_rebar_mat(f"box_soffit_rebar_{si+1}", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0), rotation_deg=rot3, cover_m=0.04, max_bars_per_dir=6))
        for web_i, sign in enumerate((-1.0, 1.0)):
            for wi, box_obj in enumerate(_off_boxes(f"box_web_{web_i+1}", "concrete", segments, 0.42, girder_d, offset_m=sign * (box_w * 0.36), z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d_at(seg["station_m"]) / 2, z_at_station=deck_top_z)):
                seg_st = segments[wi]["station_m"] if wi < len(segments) else 0.0
                local_gd = girder_d_at(seg_st)
                rot3 = tuple(box_obj["rotation_deg"]) if "rotation_deg" in box_obj else None
                pitch = rot3[1] if rot3 else 0.0
                objs.append(
                    build_trapezoidal_box_web_segment(
                        box_obj["name"],
                        tuple(box_obj["center"]),
                        float(box_obj["size"][0]),
                        local_gd,
                        bearing_deg=float(box_obj.get("rotation_z_deg", 0.0)),
                        pitch_deg=pitch,
                        side_sign=sign,
                    )
                )
                if spec.layers.include_rebar_detail:
                    # Tilt web rebar cage by exact trapezoidal web batter angle so bars run strictly parallel inside concrete cover
                    batter = min(0.52, local_gd * 0.22)
                    web_roll = round(-sign * math.degrees(math.atan2(2.0 * batter, max(0.5, local_gd))), 2)
                    web_rot3 = (web_roll, pitch, float(box_obj.get("rotation_z_deg", 0.0)))
                    objs.append(build_batched_rebar_cage(f"box_web_{web_i+1}_rebar_{wi+1}", tuple(box_obj["center"]), (float(box_obj["size"][0]), 0.40, max(0.45, local_gd - 0.34)), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0), rotation_deg=web_rot3, cover_m=0.045, bar_radius_m=0.014))
            if spec.layers.include_rebar_detail:
                # Twin-tier parabolic draped post-tensioning tendon ducts centered strictly inside the sloped trapezoidal web
                span_l = max(12.0, float(dims.span_length_m or 32.0))
                def _pt_drape_z(st_val: float, tier_off: float = 0.0) -> float:
                    phase = (st_val % span_l) / span_l
                    parabola = 4.0 * phase * (1.0 - phase)  # 0 at piers, 1 at mid-span
                    gd_v = girder_d_at(st_val)
                    return super_base_z(st_val) + gd_v * (0.72 - 0.44 * parabola) + tier_off

                def _pt_web_off(st_val: float, z_pt: float) -> float:
                    gd_v = max(0.5, girder_d_at(st_val))
                    bat = min(0.52, gd_v * 0.22)
                    z_mid = super_base_z(st_val) + gd_v * 0.5
                    frac = max(-1.0, min(1.0, (z_pt - z_mid) / (gd_v * 0.5)))
                    return sign * (box_w * 0.36 + bat * frac)

                for si, seg in enumerate(segments):
                    st_a = seg.get("start_station_m", seg["station_m"] - seg["length_m"] / 2)
                    st_b = seg.get("end_station_m", seg["station_m"] + seg["length_m"] / 2)
                    ax, ay, ab = sample_station(points, st_a)
                    bx, by, bb = sample_station(points, st_b)
                    zu_a, zu_b = _pt_drape_z(st_a, 0.09), _pt_drape_z(st_b, 0.09)
                    zl_a, zl_b = _pt_drape_z(st_a, -0.09), _pt_drape_z(st_b, -0.09)
                    oua_x, oua_y = _off_pt(ax, ay, ab, _pt_web_off(st_a, zu_a))
                    oub_x, oub_y = _off_pt(bx, by, bb, _pt_web_off(st_b, zu_b))
                    ola_x, ola_y = _off_pt(ax, ay, ab, _pt_web_off(st_a, zl_a))
                    olb_x, olb_y = _off_pt(bx, by, bb, _pt_web_off(st_b, zl_b))
                    objs.append(prim_cylinder(f"pt_duct_{web_i+1}_upper_seg{si+1}", "pt_ducts", (oua_x, oua_y, zu_a), (oub_x, oub_y, zu_b), 0.075, quantity_included=False))
                    objs.append(prim_cylinder(f"pt_duct_{web_i+1}_lower_seg{si+1}", "pt_ducts", (ola_x, ola_y, zl_a), (olb_x, olb_y, zl_b), 0.075, quantity_included=False))
                # Post-tensioning anchorage blocks, steel bearing plates, trumpet cones & bursting spirals at both ends
                for end_tag, st_end, dir_x in (("start", 0.0, 1.0), ("end", length_m, -1.0)):
                    ex, ey, eb = sample_station(points, st_end)
                    oex, oey = _off_pt(ex, ey, eb, sign * (box_w * 0.36))
                    objs.extend(
                        build_pt_anchorage_assembly(
                            f"pt_anchor_w{web_i+1}_{end_tag}",
                            (oex, oey, _pt_drape_z(st_end, 0.01)),
                            dir_x,
                            rotation_z_deg=eb,
                            include_rebar=True,
                        )
                    )
        # Mid-span internal hollow-box transverse diaphragms
        for si in range(len(stations) - 1):
            mid_st = 0.5 * (stations[si] + stations[si + 1])
            mx, my, mb = sample_station(points, mid_st)
            objs.append(prim_box(f"box_mid_diaphragm_{si+1}", "diaphragms", (mx, my, super_base_z(mid_st) + girder_d * 0.5), (0.34, box_w * 0.68, girder_d * 0.78), rotation_z_deg=mb))
    elif spec.archetype == "bridge_truss":
        truss_offsets = [-(deck_w * 0.44), deck_w * 0.44]
        for ti, off in enumerate(truss_offsets):
            # Bottom & top chords along alignment
            for box_obj in _off_boxes(f"truss_bot_chord_{ti+1}", "trusses", segments, 0.38, 0.38, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + 0.2, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "trusses")
            for box_obj in _off_boxes(f"truss_top_chord_{ti+1}", "trusses", segments, 0.38, 0.38, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d + deck_thk + 2.2, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "trusses")
        # Warren verticals & diagonals every ~7m
        panel_n = max(4, min(28, int(length_m / 7.5)))
        for pi in range(panel_n):
            st0 = (pi / panel_n) * length_m
            st1 = ((pi + 1) / panel_n) * length_m
            x0, y0, b0 = sample_station(points, st0)
            x1, y1, b1 = sample_station(points, st1)
            z_bot0 = super_base_z(st0) + 0.2
            z_top0 = super_base_z(st0) + girder_d + deck_thk + 2.2
            z_bot1 = super_base_z(st1) + 0.2
            z_top1 = super_base_z(st1) + girder_d + deck_thk + 2.2
            for ti, off in enumerate(truss_offsets):
                px0, py0 = _off_pt(x0, y0, b0, off)
                px1, py1 = _off_pt(x1, y1, b1, off)
                objs.append(prim_cylinder(f"truss_diag_{ti+1}_{pi+1}", "trusses", (px0, py0, z_bot0 if pi % 2 == 0 else z_top0), (px1, py1, z_top1 if pi % 2 == 0 else z_bot1), 0.14))
                objs.append(prim_cylinder(f"truss_vert_{ti+1}_{pi+1}", "trusses", (px0, py0, z_bot0), (px0, py0, z_top0), 0.13))
            if spec.layers.include_rebar_detail and pi % 2 == 0:
                gx, gy = _off_pt(x0, y0, b0, truss_offsets[0])
                objs.append(prim_box(f"truss_gusset_{pi+1}", "gusset_plates", (gx, gy, z_bot0), (0.65, 0.25, 0.65), rotation_z_deg=b0))
    elif spec.archetype == "bridge_cable_stayed":
        # Girders + central or twin pylons + fan cables
        for gi, off in enumerate((-deck_w * 0.36, 0.0, deck_w * 0.36)):
            for box_obj in _off_boxes(f"edge_girder_{gi+1}", "girders", segments, 0.48, girder_d, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d / 2, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "girders")
        pylon_sts = [length_m * 0.32, length_m * 0.68] if length_m >= 120.0 else [length_m * 0.5]
        for py_i, pst in enumerate(pylon_sts):
            px, py, pb = sample_station(points, pst)
            gz = _ground_z(elevation_profile, pst)
            dz_deck = deck_top_z(pst)
            pylon_top = dz_deck + max(20.0, length_m * 0.18)
            for s_i, side in enumerate((-1.0, 1.0)):
                tx, ty = _off_pt(px, py, pb, side * (deck_w / 2 + 0.5))
                objs.append(prim_box(f"pylon_leg_{py_i+1}_{s_i+1}", "piers", (tx, ty, (gz + pylon_top) / 2), (1.9, 1.55, pylon_top - gz), rotation_z_deg=pb))
                if spec.layers.include_rebar_detail:
                    objs.append(build_batched_rebar_cage(f"pylon_leg_rebar_{py_i+1}_{s_i+1}", (tx, ty, (gz + pylon_top) / 2), (1.9, 1.55, pylon_top - gz), rotation_z_deg=pb, cover_m=0.055, include_l_hooks=True, bar_dia_mm=28, stirrup_dia_mm=12))
                    objs.append(prim_box(f"pylon_anchor_box_{py_i+1}_{s_i+1}", "gusset_plates", (tx, ty, pylon_top - 4.2), (2.05, 1.7, 7.2), rotation_z_deg=pb))
                for k in range(1, 7):
                    for d_sign in (-1.0, 1.0):
                        ast = max(4.0, min(length_m - 4.0, pst + d_sign * k * (length_m * 0.058)))
                        ax, ay, ab = sample_station(points, ast)
                        anchor_x, anchor_y = _off_pt(ax, ay, ab, side * (deck_w / 2 - 0.3))
                        objs.append(prim_cylinder(f"stay_cable_{py_i+1}_{s_i+1}_{k}_{int(d_sign>0)}", "cables", (tx, ty, pylon_top - k * 1.25), (anchor_x, anchor_y, deck_top_z(ast)), 0.075))
            # Upper + mid-height H-frame portal struts
            objs.append(prim_box(f"pylon_crossbeam_top_{py_i+1}", "pier_caps", (px, py, pylon_top - 1.8), (1.5, deck_w + 1.5, 1.5), rotation_z_deg=pb))
            objs.append(prim_box(f"pylon_crossbeam_mid_{py_i+1}", "pier_caps", (px, py, dz_deck + (pylon_top - dz_deck) * 0.45), (1.35, deck_w + 1.4, 1.25), rotation_z_deg=pb))
        if spec.layers.include_rebar_detail:
            for si, seg in enumerate(segments):
                st_a = seg.get("start_station_m", seg["station_m"] - seg["length_m"] / 2)
                st_b = seg.get("end_station_m", seg["station_m"] + seg["length_m"] / 2)
                ax, ay, _ = sample_station(points, st_a)
                bx, by, _ = sample_station(points, st_b)
                objs.append(prim_cylinder(f"cable_deck_pt_{si+1}", "pt_ducts", (ax, ay, super_base_z(st_a) + girder_d * 0.45), (bx, by, super_base_z(st_b) + girder_d * 0.45), 0.085, quantity_included=False))
    elif spec.archetype == "bridge_arch":
        for gi, off in enumerate((-deck_w * 0.35, deck_w * 0.35)):
            for box_obj in _off_boxes(f"tie_girder_{gi+1}", "girders", segments, 0.45, girder_d, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d / 2, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "girders")
        arch_rise = max(9.0, length_m * 0.14)
        arch_steps = 12
        for side_i, side in enumerate((-1.0, 1.0)):
            off = side * (deck_w * 0.42)
            for ai in range(arch_steps):
                t0 = ai / arch_steps
                t1 = (ai + 1) / arch_steps
                st0, st1 = t0 * length_m, t1 * length_m
                z0 = deck_top_z(st0) + 4.0 * arch_rise * t0 * (1.0 - t0)
                z1 = deck_top_z(st1) + 4.0 * arch_rise * t1 * (1.0 - t1)
                x0, y0, b0 = sample_station(points, st0)
                x1, y1, b1 = sample_station(points, st1)
                ox0, oy0 = _off_pt(x0, y0, b0, off)
                ox1, oy1 = _off_pt(x1, y1, b1, off)
                objs.append(prim_cylinder(f"arch_rib_{side_i+1}_{ai+1}", "girders", (ox0, oy0, z0), (ox1, oy1, z1), 0.36))
                if 0 < ai < arch_steps:
                    objs.append(prim_cylinder(f"arch_hanger_{side_i+1}_{ai}", "cables", (ox0, oy0, z0), (ox0, oy0, deck_top_z(st0)), 0.06))
        # Overhead lateral wind-bracing struts connecting the twin arch ribs
        for ai in range(2, arch_steps - 1, 2):
            t0 = ai / arch_steps
            st0 = t0 * length_m
            z0 = deck_top_z(st0) + 4.0 * arch_rise * t0 * (1.0 - t0)
            x0, y0, b0 = sample_station(points, st0)
            lx, ly = _off_pt(x0, y0, b0, -deck_w * 0.42)
            rx, ry = _off_pt(x0, y0, b0, deck_w * 0.42)
            objs.append(prim_cylinder(f"arch_wind_strut_{ai}", "bracing", (lx, ly, z0), (rx, ry, z0), 0.18))
    else:
        # bridge_i_girder / flyover_viaduct
        usable = max(deck_w - 2.2, 2.0)
        g_offs = [0.0] if dims.girder_count <= 1 else [-usable / 2 + i * usable / (dims.girder_count - 1) for i in range(dims.girder_count)]
        for gi, gy in enumerate(g_offs):
            for box_obj in _off_boxes(f"girder_{gi+1}", "girders", segments, 0.45, girder_d, offset_m=gy, z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d / 2, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "girders")
        # Mid-span transverse steel cross-frame diaphragms between I-girders
        for si in range(len(stations) - 1):
            mid_st = 0.5 * (stations[si] + stations[si + 1])
            mx, my, mb = sample_station(points, mid_st)
            objs.append(prim_box(f"mid_cross_frame_{si+1}", "diaphragms", (mx, my, super_base_z(mid_st) + girder_d * 0.5), (0.28, usable, girder_d * 0.72), rotation_z_deg=mb))

    # Piers, abutments, wingwalls, bearings, diaphragms, foundations, rebar cages, drainage, expansion joints, lighting
    for idx, st in enumerate(stations):
        px, py, bearing = sample_station(points, st)
        gz = _ground_z(elevation_profile, st)
        is_end = idx == 0 or idx == len(stations) - 1
        rad = math.radians(bearing)
        nx, ny = -math.sin(rad), math.cos(rad)
        local_clear = super_base_z(st) - bearing_h - gz
        if is_end:
            ab_h = max(1.4, local_clear + deck_thk + girder_d + 0.5)
            ab_top = deck_top_z(st)
            ab_z = ab_top - ab_h / 2
            objs.append(prim_box(f"abutment_{idx+1}", "abutments", (px, py, ab_z), (2.2, deck_w + 0.6, ab_h), rotation_z_deg=bearing))
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat(f"abutment_rebar_{idx+1}", (px, py, ab_z), (2.2, deck_w + 0.6, ab_h), rotation_z_deg=bearing, cover_m=0.05, max_bars_per_dir=8))
            objs.extend(build_modular_expansion_joint(f"expansion_joint_{idx+1}", (px, py, ab_top), deck_w, rotation_z_deg=bearing))
            outward_x = -1.0 if idx == 0 else 1.0
            objs.extend(
                build_approach_slab_and_embankment(
                    f"approach_{idx+1}",
                    (px, py),
                    ab_top,
                    gz,
                    deck_w,
                    outward_x,
                    rotation_z_deg=bearing,
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )
            for s_tag, sign in (("left", 1.0), ("right", -1.0)):
                wx, wy = px + nx * sign * (deck_w / 2 + 0.65), py + ny * sign * (deck_w / 2 + 0.65)
                # True sloped-top trapezoidal retaining wingwall tapering down toward approach embankment
                w_dir = -1.0 if idx == 0 else 1.0
                wing_elev = [
                    (0.0, -ab_h * 0.5),
                    (w_dir * 4.4, -ab_h * 0.5),
                    (w_dir * 4.4, -ab_h * 0.5 + max(0.75, ab_h * 0.28)),
                    (0.0, ab_h * 0.5),
                ]
                if w_dir < 0:
                    wing_elev = list(reversed(wing_elev))
                objs.append(prim_extrusion(f"wingwall_{s_tag}_{idx+1}", "wingwalls", wing_elev, 0.55, center=(wx, wy, ab_z), rotation_deg=(90.0, 0.0, bearing), meta={"sloped_wingwall": True}))
                if spec.layers.include_rebar_detail:
                    objs.append(build_rebar_mat(f"wingwall_{s_tag}_rebar_{idx+1}", (wx + w_dir * math.cos(rad) * 1.8, wy + w_dir * math.sin(rad) * 1.8, ab_z), (3.4, 0.55, ab_h * 0.72), rotation_z_deg=bearing, cover_m=0.05, max_bars_per_dir=5))
            objs.extend(build_foundation_assembly(f"abut_fd_{idx+1}", spec.foundation_type, (px, py), gz, (4.8, deck_w + 1.2), fd_depth, rotation_z_deg=bearing, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=dims.piles_per_cap, include_rebar=spec.layers.include_rebar_detail))
        elif local_clear >= 1.2:
            # Exact zero-gap vertical load-path stack:
            # soffit_z = super_base_z(st) -> bearing_top = soffit_z -> seat_z = soffit_z - bearing_h
            # -> pedestal rises 0.22m above pier_cap_top -> pier_cap_top = seat_z - 0.22 -> col_top = pier_cap_top - cap_depth_center
            ped_h = 0.22
            seat_z = gz + local_clear
            pier_cap_top_z = seat_z - ped_h
            cap_depth_c = 1.35 if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch") else 0.95
            cap_depth_t = 0.68 if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch") else 0.95
            col_off = max(deck_w * 0.24, 1.8)
            col_top = pier_cap_top_z - cap_depth_c
            if col_top - gz > 0.3:
                for s_tag, sign in (("l", 1.0), ("r", -1.0)):
                    cx, cy = px + nx * sign * col_off, py + ny * sign * col_off
                    objs.extend(build_chamfered_pier_column(f"pier_{idx+1}_{s_tag}", (cx, cy), gz, col_top, 0.80, rotation_z_deg=bearing))
                    if spec.layers.include_rebar_detail:
                        objs.append(build_circular_column_cage(f"pier_{idx+1}_rebar_{s_tag}", (cx, cy), gz, col_top, 0.78, cover_m=0.05, starter_dowel_m=0.55))
            if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch"):
                # Hammerhead top_v = 0.42 * cap_depth_c, so center_z = pier_cap_top_z - 0.42 * cap_depth_c places top flush at pier_cap_top_z
                cap_center_z = pier_cap_top_z - 0.42 * cap_depth_c
                objs.append(build_sculpted_hammerhead_pier_cap(f"pier_cap_{idx+1}", (px, py, cap_center_z), deck_w * 0.90, thickness_x=2.45, depth_center=cap_depth_c, depth_tip=cap_depth_t, rotation_z_deg=bearing))
            else:
                cap_center_z = pier_cap_top_z - cap_depth_c * 0.5
                objs.append(prim_box(f"pier_cap_{idx+1}", "pier_caps", (px, py, cap_center_z), (2.4, deck_w * 0.88, cap_depth_c), rotation_z_deg=bearing))
            if spec.layers.include_rebar_detail:
                # Fit pier cap cage strictly inside the upper full-width zone (depth <= cap_depth_t - 0.12) so ZERO bars poke out the tapered soffit
                rebar_h = max(0.38, cap_depth_t - 0.12)
                rebar_cz = pier_cap_top_z - 0.06 - rebar_h * 0.5
                objs.append(build_batched_rebar_cage(f"pier_cap_rebar_{idx+1}", (px, py, rebar_cz), (2.2, deck_w * 0.84, rebar_h), rotation_z_deg=bearing, cover_m=0.045))
            objs.extend(build_foundation_assembly(f"pier_fd_{idx+1}", spec.foundation_type, (px, py), gz, (6.0, max(6.0, deck_w * 0.85)), fd_depth, rotation_z_deg=bearing, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=dims.piles_per_cap, include_rebar=spec.layers.include_rebar_detail))
            objs.extend(build_scour_riprap_apron(f"pier_scour_{idx+1}", (px, py), gz, (6.0, max(6.0, deck_w * 0.85)), rotation_z_deg=bearing))
            if spec.layers.include_outer_finishes:
                dx, dy = px + nx * (deck_w * 0.42), py + ny * (deck_w * 0.42)
                objs.append(prim_cylinder(f"drain_downspout_{idx+1}", "drainage", (dx, dy, gz + 0.2), (dx, dy, deck_top_z(st) - 0.1), 0.11))
        else:
            # Low approach sleeper / embankment tie-in beam
            objs.append(prim_box(f"pier_cap_{idx+1}", "pier_caps", (px, py, gz + max(0.25, local_clear / 2)), (2.0, deck_w * 0.92, 0.75), rotation_z_deg=bearing))

        # Bearings, raised bearing pedestals, jacking pads, seismic shear keys & diaphragm at each elevated support
        if local_clear >= 0.4:
            local_gd = girder_d_at(st)
            if spec.archetype == "bridge_box_girder":
                # Pier diaphragm sits strictly inside the box cell (between soffit top and deck underside)
                diaph_h = max(0.65, local_gd - 0.36)
                diaph_cz = super_base_z(st) + 0.30 + diaph_h * 0.5
                objs.extend(
                    build_pier_diaphragm_with_manhole(
                        f"diaphragm_{idx+1}",
                        (px, py, diaph_cz),
                        max(4.2, deck_w * 0.56) * 0.64,
                        diaph_h,
                        thickness_x=0.62,
                        rotation_z_deg=bearing,
                        include_rebar=spec.layers.include_rebar_detail,
                    )
                )
            else:
                objs.append(prim_box(f"diaphragm_{idx+1}", "diaphragms", (px, py, super_base_z(st) + local_gd / 2), (0.38, deck_w * 0.78, local_gd * 0.82), rotation_z_deg=bearing))
            objs.extend(
                build_bearing_pedestal_and_shear_keys(
                    f"support_{idx+1}",
                    (px, py, gz + local_clear),
                    deck_w,
                    bearing_h,
                    rotation_z_deg=bearing,
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )

    # Deck curb drainage scuppers every ~15 m + cantilever soffit drip grooves
    if spec.layers.include_outer_finishes:
        scupper_count = max(2, min(18, int(length_m // 15) + 1))
        for sci in range(1, scupper_count):
            st_sc = sci * (length_m / scupper_count)
            spx, spy, sb = sample_station(points, st_sc)
            tz_sc = deck_top_z(st_sc)
            for s_tag, sign in (("l", 1.0), ("r", -1.0)):
                ox, oy = _off_pt(spx, spy, sb, sign * (deck_w * 0.5 - 0.62))
                objs.append(
                    prim_cylinder(
                        f"deck_scupper_{s_tag}_{sci}",
                        "drainage",
                        (ox, oy, tz_sc - deck_thk - 0.18),
                        (ox, oy, tz_sc + 0.02),
                        0.085,
                        quantity_included=False,
                        meta={"deck_scupper": True},
                    )
                )

    if spec.layers.include_lighting and spec.layers.include_outer_finishes:
        pole_count = max(2, min(20, int(length_m // 35) + 1))
        for li in range(pole_count):
            st = li * (length_m / max(pole_count - 1, 1))
            px, py, bearing = sample_station(points, st)
            rad = math.radians(bearing)
            nx, ny = -math.sin(rad), math.cos(rad)
            side = 1.0 if li % 2 == 0 else -1.0
            off = side * (deck_w / 2 - 0.35)
            tz = deck_top_z(st)
            lx, ly = px + nx * off, py + ny * off
            objs.append(prim_box(f"light_baseplate_{li+1}", "base_plates", (lx, ly, tz + 0.96), (0.34, 0.34, 0.05), rotation_z_deg=bearing, quantity_included=False))
            objs.append(prim_cylinder(f"light_pole_{li+1}", "lighting", (lx, ly, tz + 0.96), (lx, ly, tz + 6.2), 0.095))
            arm_x, arm_y = lx - side * nx * 1.45, ly - side * ny * 1.45
            objs.append(prim_cylinder(f"light_arm_{li+1}", "lighting", (lx, ly, tz + 6.0), (arm_x, arm_y, tz + 6.38), 0.06))
            objs.append(prim_box(f"light_luminaire_{li+1}", "lighting", (arm_x, arm_y, tz + 6.32), (0.28, 0.58, 0.14), rotation_z_deg=bearing, quantity_included=False, meta={"led_luminaire": True}))

    return objs, {"pier_count": len(stations), "length_m": round(length_m, 2), "archetype": spec.archetype}


def _compile_building_or_shed(spec: UniversalStructuralSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dims = spec.dimensions
    w, d = dims.width_m, dims.depth_m
    is_shed = spec.archetype == "industrial_truss_shed"
    floors = 1 if is_shed else dims.floors
    floor_h = max(5.5, dims.height_m) if is_shed else dims.floor_height_m
    slab_thk = 0.2 if is_shed else 0.18
    total_h = floors * floor_h

    bx = max(2, min(10, round(w / max(dims.bay_spacing_x_m, 3.0)) + 1))
    by = 2 if is_shed else max(2, min(10, round(d / max(dims.bay_spacing_y_m, 3.0)) + 1))
    xs = [-w / 2 + i * w / max(bx - 1, 1) for i in range(bx)]
    ys = [-d / 2 + j * d / max(by - 1, 1) for j in range(by)]

    objs: list[dict[str, Any]] = []
    # Tier 1: Subsurface & Foundations
    if spec.foundation_type in ("raft", "pile_group"):
        objs.extend(build_foundation_assembly("bld_fd", spec.foundation_type, (0.0, 0.0), 0.0, (w + 1.5, d + 1.5), dims.foundation_depth_m, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=9, include_rebar=spec.layers.include_rebar_detail))
    else:
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                objs.extend(build_foundation_assembly(f"col_fd_{i}_{j}", "stepped_footing", (x, y), 0.0, (2.4, 2.4), dims.foundation_depth_m, include_rebar=spec.layers.include_rebar_detail))

    # Perimeter & interior plinth beams at z = -0.22 + internal plinth beam rebar cages
    for y in (ys[0], ys[-1]):
        objs.append(prim_box(f"plinth_x_{round(y,1)}", "plinth_beams", (0.0, y, -0.22), (w, 0.35, 0.45)))
        if spec.layers.include_rebar_detail:
            objs.append(build_batched_rebar_cage(f"plinth_x_rebar_{round(y,1)}", (0.0, y, -0.22), (w, 0.35, 0.45), cover_m=0.04, bar_radius_m=0.016))
    for x in (xs[0], xs[-1]):
        objs.append(prim_box(f"plinth_y_{round(x,1)}", "plinth_beams", (x, 0.0, -0.22), (0.35, d, 0.45)))
        if spec.layers.include_rebar_detail:
            objs.append(build_batched_rebar_cage(f"plinth_y_rebar_{round(x,1)}", (x, 0.0, -0.22), (0.35, d, 0.45), cover_m=0.04, bar_radius_m=0.016))

    col_layer = "steel" if spec.archetype in ("building_steel_frame", "industrial_truss_shed") else "columns"
    beam_layer = "steel" if spec.archetype in ("building_steel_frame", "industrial_truss_shed") else "beams"
    col_sz = 0.48 if floors >= 5 else 0.40

    massing = dims.massing_style if not is_shed else "rectangular"
    # Tier 2 + Tier 3 + Tier 4: Floors, columns, beams, shear core, stairs, rebar cages
    for f in range(floors):
        z0 = f * floor_h
        is_tower = massing == "podium_tower" and floors >= 4 and f >= 2
        fw = round(w * 0.68, 2) if is_tower else w
        fd_m = round(d * 0.68, 2) if is_tower else d
        slab_z = z0 + (0.1 if f == 0 else floor_h - slab_thk / 2)
        if massing == "l_shape" and not is_shed:
            objs.append(prim_box(f"slab_floor_{f+1}_main", "slabs", (0.0, -d * 0.24, slab_z), (w + 0.4, d * 0.52 + 0.4, slab_thk)))
            objs.append(prim_box(f"slab_floor_{f+1}_wing", "slabs", (-w * 0.24, d * 0.24, slab_z), (w * 0.52 + 0.4, d * 0.52 + 0.4, slab_thk)))
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat(f"slab_rebar_f{f+1}_main", (0.0, -d * 0.24, slab_z), (w + 0.4, d * 0.52 + 0.4, slab_thk), cover_m=0.03, max_bars_per_dir=7))
                objs.append(build_rebar_mat(f"slab_rebar_f{f+1}_wing", (-w * 0.24, d * 0.24, slab_z), (w * 0.52 + 0.4, d * 0.52 + 0.4, slab_thk), cover_m=0.03, max_bars_per_dir=6))
        else:
            objs.append(prim_box(f"slab_floor_{f+1}", "slabs", (0.0, 0.0, slab_z), (fw + 0.4, fd_m + 0.4, slab_thk)))
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat(f"slab_rebar_f{f+1}", (0.0, 0.0, slab_z), (fw + 0.4, fd_m + 0.4, slab_thk), cover_m=0.03, max_bars_per_dir=8))
        if not is_shed:
            for i, x in enumerate(xs):
                for j, y in enumerate(ys):
                    if is_tower and (abs(x) > fw / 2 + 0.2 or abs(y) > fd_m / 2 + 0.2):
                        continue
                    if massing == "l_shape" and x > w * 0.05 and y > d * 0.05:
                        continue
                    if massing == "courtyard" and bx >= 4 and by >= 4 and 0 < i < bx - 1 and 0 < j < by - 1:
                        continue
                    objs.append(prim_box(f"col_f{f+1}_{i}_{j}", col_layer, (x, y, z0 + floor_h / 2), (col_sz, col_sz, floor_h)))
                    if f > 0:
                        # Structural column drop-panel / capital at floor soffit
                        objs.append(prim_box(f"drop_panel_f{f+1}_{i}_{j}", "slabs", (x, y, z0 + floor_h - slab_thk - 0.14), (col_sz * 2.4, col_sz * 2.4, 0.18)))
                    if spec.layers.include_rebar_detail and col_layer == "columns":
                        objs.append(build_batched_rebar_cage(f"col_rebar_f{f+1}_{i}_{j}", (x, y, z0 + floor_h / 2), (col_sz, col_sz, floor_h), cover_m=0.04, bar_radius_m=0.016, include_l_hooks=(f == 0), bar_dia_mm=20, stirrup_dia_mm=10))
            # Frame beams along X & Y + full beam flexural/stirrup cages
            for j, y in enumerate(ys):
                if is_tower and abs(y) > fd_m / 2 + 0.2:
                    continue
                objs.append(prim_box(f"beam_x_f{f+1}_{j}", beam_layer, (0.0, y, z0 + floor_h - 0.35), (fw, 0.32, 0.52)))
                if spec.layers.include_rebar_detail and beam_layer == "beams":
                    objs.append(build_batched_rebar_cage(f"beam_x_rebar_f{f+1}_{j}", (0.0, y, z0 + floor_h - 0.35), (fw, 0.32, 0.52), cover_m=0.035, bar_radius_m=0.015))
            for i, x in enumerate(xs):
                if is_tower and abs(x) > fw / 2 + 0.2:
                    continue
                objs.append(prim_box(f"beam_y_f{f+1}_{i}", beam_layer, (x, 0.0, z0 + floor_h - 0.35), (0.32, fd_m, 0.52)))
                if spec.layers.include_rebar_detail and beam_layer == "beams":
                    objs.append(build_batched_rebar_cage(f"beam_y_rebar_f{f+1}_{i}", (x, 0.0, z0 + floor_h - 0.35), (0.32, fd_m, 0.52), cover_m=0.035, bar_radius_m=0.015))
            # Stair flight per story
            if spec.layers.include_stairs and f < floors:
                objs.append(prim_box(f"stair_flight_{f+1}", "stairs", (fw * 0.16, -fd_m * 0.12, z0 + floor_h / 2), (4.2, 2.0, floor_h * 0.55), rotation_deg=(0.0, -28.0, 0.0)))
        else:
            # Portal columns on perimeter lines + Pratt pitched trusses along X bays
            for i, x in enumerate(xs):
                for side_tag, y in (("s", ys[0]), ("n", ys[-1])):
                    objs.append(prim_box(f"portal_col_{side_tag}_{i}", col_layer, (x, y, floor_h / 2), (0.45, 0.45, floor_h)))
                ridge_h = max(1.8, d * 0.12)
                objs.append(prim_box(f"truss_tie_{i}", "trusses", (x, 0.0, floor_h), (0.28, d, 0.32)))
                objs.append(prim_cylinder(f"truss_rafter_l_{i}", "trusses", (x, ys[0], floor_h + 0.15), (x, 0.0, floor_h + ridge_h), 0.16))
                objs.append(prim_cylinder(f"truss_rafter_r_{i}", "trusses", (x, ys[-1], floor_h + 0.15), (x, 0.0, floor_h + ridge_h), 0.16))
                for k in (-0.35, 0.0, 0.35):
                    z_top = floor_h + ridge_h * (1.0 - abs(k) * 2.0)
                    objs.append(prim_cylinder(f"truss_web_{i}_{int((k+1)*10)}", "trusses", (x, k * d, floor_h), (x, k * d, z_top), 0.1))
                if spec.layers.include_rebar_detail:
                    objs.append(prim_box(f"gusset_eave_l_{i}", "gusset_plates", (x, ys[0], floor_h), (0.45, 0.55, 0.55)))
                    objs.append(prim_box(f"gusset_eave_r_{i}", "gusset_plates", (x, ys[-1], floor_h), (0.45, 0.55, 0.55)))

    if is_shed:
        ridge_h = max(1.8, d * 0.12)
        for py_off in (-d * 0.25, 0.0, d * 0.25):
            pz = floor_h + ridge_h * (1.0 - abs(py_off) / (d * 0.5))
            objs.append(prim_box(f"purlin_{int((py_off+50)*10)}", "beams", (0.0, py_off, pz + 0.15), (w + 0.5, 0.22, 0.22)))
        # X-bracing on end bay
        objs.append(prim_cylinder("bay_brace_a", "bracing", (xs[0], ys[0], 0.3), (xs[1], ys[0], floor_h - 0.3), 0.08))
        objs.append(prim_cylinder("bay_brace_b", "bracing", (xs[1], ys[0], 0.3), (xs[0], ys[0], floor_h - 0.3), 0.08))
        if spec.layers.include_outer_finishes:
            slope_deg = math.degrees(math.atan2(ridge_h, d / 2.0))
            half_slope_len = math.hypot(d / 2.0 + 0.6, ridge_h)
            objs.append(prim_box("roof_panel_south", "roofing", (0.0, -d / 4.0, floor_h + ridge_h / 2.0 + 0.25), (w + 0.8, half_slope_len, 0.12), rotation_deg=(slope_deg, 0.0, 0.0)))
            objs.append(prim_box("roof_panel_north", "roofing", (0.0, d / 4.0, floor_h + ridge_h / 2.0 + 0.25), (w + 0.8, half_slope_len, 0.12), rotation_deg=(-slope_deg, 0.0, 0.0)))
            objs.append(prim_box("cladding_west", "cladding", (-w / 2 - 0.12, 0.0, floor_h / 2), (0.14, d, floor_h)))
            objs.append(prim_box("cladding_east", "cladding", (w / 2 + 0.12, 0.0, floor_h / 2), (0.14, d, floor_h)))
    else:
        # Roof slab + shear core + curtain glazing/cladding + entrance canopy
        roof_w = round(w * 0.68, 2) if (massing == "podium_tower" and floors >= 4) else (w + 2.8 if massing == "pavilion" else w)
        roof_d = round(d * 0.68, 2) if (massing == "podium_tower" and floors >= 4) else (d + 2.8 if massing == "pavilion" else d)
        objs.append(prim_box("roof_slab", "roofing", (0.0, 0.0, total_h + slab_thk / 2), (roof_w + 0.4, roof_d + 0.4, slab_thk)))
        if spec.layers.include_shear_core:
            core_w, core_d = min(roof_w * 0.24, 5.5), min(roof_d * 0.28, 6.0)
            objs.append(prim_box("shear_core_wall_n", "shear_core", (0.0, core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.2)))
            objs.append(prim_box("shear_core_wall_s", "shear_core", (0.0, -core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.2)))
            objs.append(prim_box("shear_core_wall_w", "shear_core", (-core_w / 2, 0.0, total_h / 2), (0.32, core_d, total_h + 1.2)))
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat("shear_core_rebar_n", (0.0, core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
                objs.append(build_rebar_mat("shear_core_rebar_s", (0.0, -core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
                objs.append(build_rebar_mat("shear_core_rebar_w", (-core_w / 2, 0.0, total_h / 2), (0.32, core_d, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
        elif spec.archetype == "building_steel_frame":
            objs.append(prim_cylinder("core_brace_1", "bracing", (xs[0], ys[0], 0.2), (xs[1], ys[0], total_h - 0.2), 0.11))
            objs.append(prim_cylinder("core_brace_2", "bracing", (xs[1], ys[0], 0.2), (xs[0], ys[0], total_h - 0.2), 0.11))
        if spec.layers.include_outer_finishes:
            if spec.layers.include_glazing:
                objs.append(prim_box("curtain_glazing_south", "glazing", (0.0, -roof_d / 2 - 0.15, total_h / 2), (roof_w, 0.1, total_h)))
                objs.append(prim_box("curtain_glazing_north", "glazing", (0.0, roof_d / 2 + 0.15, total_h / 2), (roof_w, 0.1, total_h)))
            # Horizontal architectural floor spandrel bands along N/S facades
            for f in range(1, floors + 1):
                sp_z = f * floor_h - 0.18
                objs.append(prim_box(f"spandrel_south_f{f}", "cladding", (0.0, -roof_d / 2 - 0.22, sp_z), (roof_w + 0.3, 0.18, 0.42)))
                objs.append(prim_box(f"spandrel_north_f{f}", "cladding", (0.0, roof_d / 2 + 0.22, sp_z), (roof_w + 0.3, 0.18, 0.42)))
            objs.append(prim_box("cladding_west", "cladding", (-roof_w / 2 - 0.15, 0.0, total_h / 2), (0.14, roof_d, total_h)))
            objs.append(prim_box("cladding_east", "cladding", (roof_w / 2 + 0.15, 0.0, total_h / 2), (0.14, roof_d, total_h)))
            # Rooftop perimeter parapet walls + mechanical core penthouse
            parapet_h = 1.1
            objs.append(prim_box("roof_parapet_s", "roofing", (0.0, -roof_d / 2, total_h + slab_thk + parapet_h / 2), (roof_w + 0.4, 0.24, parapet_h)))
            objs.append(prim_box("roof_parapet_n", "roofing", (0.0, roof_d / 2, total_h + slab_thk + parapet_h / 2), (roof_w + 0.4, 0.24, parapet_h)))
            objs.append(prim_box("roof_parapet_w", "roofing", (-roof_w / 2, 0.0, total_h + slab_thk + parapet_h / 2), (0.24, roof_d + 0.4, parapet_h)))
            objs.append(prim_box("roof_parapet_e", "roofing", (roof_w / 2, 0.0, total_h + slab_thk + parapet_h / 2), (0.24, roof_d + 0.4, parapet_h)))
            objs.append(prim_box("roof_penthouse", "roofing", (0.0, 0.0, total_h + slab_thk + 1.5), (min(roof_w * 0.32, 6.5), min(roof_d * 0.32, 6.5), 2.8)))
            objs.append(prim_box("entry_ramp", "ramps", (0.0, -d / 2 - 2.4, 0.15), (4.8, 3.6, 0.3)))
            objs.append(prim_box("entry_canopy", "roofing", (0.0, -d / 2 - 1.8, floor_h + 0.15), (6.0, 3.4, 0.18)))
            # Ground-floor perimeter plinth protection apron + 4 corner rainwater downpipes
            objs.append(prim_box("plinth_protection_apron", "blinding", (0.0, 0.0, 0.04), (w + 2.2, d + 2.2, 0.08), meta={"plinth_protection_apron": True}))
            for c_tag, cx_s, cy_s in (("sw", -1.0, -1.0), ("se", 1.0, -1.0), ("nw", -1.0, 1.0), ("ne", 1.0, 1.0)):
                rx_p, ry_p = cx_s * (roof_w * 0.5 + 0.18), cy_s * (roof_d * 0.5 + 0.18)
                objs.append(prim_cylinder(f"roof_downpipe_{c_tag}", "drainage", (rx_p, ry_p, 0.1), (rx_p, ry_p, total_h + slab_thk), 0.085, quantity_included=False, meta={"rainwater_downpipe": True}))

    rot_deg = float(dims.site_bearing_deg or 0.0)
    if abs(rot_deg) > 0.05:
        rad = math.radians(rot_deg)
        cr, sr = math.cos(rad), math.sin(rad)

        def _rxy(px: float, py: float) -> tuple[float, float]:
            return (round(px * cr - py * sr, 4), round(px * sr + py * cr, 4))

        for obj in objs:
            if "center" in obj:
                cx, cy, cz = obj["center"]
                rx, ry = _rxy(cx, cy)
                obj["center"] = [rx, ry, cz]
                obj["rotation_z_deg"] = round(float(obj.get("rotation_z_deg") or 0.0) + rot_deg, 3)
                if "rotation_deg" in obj:
                    r0, r1, r2 = obj["rotation_deg"]
                    obj["rotation_deg"] = [r0, r1, round(float(r2) + rot_deg, 3)]
            if "start" in obj and "end" in obj:
                sx, sy, sz = obj["start"]
                ex, ey, ez = obj["end"]
                obj["start"] = [*_rxy(sx, sy), sz]
                obj["end"] = [*_rxy(ex, ey), ez]
            if obj.get("metadata") and isinstance(obj["metadata"].get("batched_segments"), list):
                for seg in obj["metadata"]["batched_segments"]:
                    if "start" in seg and "end" in seg:
                        ssx, ssy, ssz = seg["start"]
                        eex, eey, eez = seg["end"]
                        seg["start"] = [*_rxy(ssx, ssy), ssz]
                        seg["end"] = [*_rxy(eex, eey), eez]

    return objs, {"floors": floors, "footprint_m": [w, d], "column_grid": [bx, by], "archetype": spec.archetype, "massing_style": massing, "site_bearing_deg": rot_deg}


def _compile_civil_or_hydraulic(
    spec: UniversalStructuralSpec,
    alignment_ctx: AlignmentContext | None,
    elevation_profile: ElevationProfile | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dims = spec.dimensions
    objs: list[dict[str, Any]] = []
    if spec.archetype == "water_tank":
        radius = max(3.5, min(14.0, dims.width_m / 2.2))
        stage_h = max(8.0, dims.clearance_m or 12.0)
        tank_h = 4.5
        objs.extend(build_foundation_assembly("tank_fd", spec.foundation_type, (0.0, 0.0), 0.0, (radius * 2.5, radius * 2.5), dims.foundation_depth_m, include_rebar=spec.layers.include_rebar_detail))
        n_cols = 8
        for i in range(n_cols):
            ang = 2 * math.pi * i / n_cols
            cx, cy = radius * 0.85 * math.cos(ang), radius * 0.85 * math.sin(ang)
            objs.append(prim_cylinder(f"staging_col_{i+1}", "columns", (cx, cy, 0.0), (cx, cy, stage_h), 0.35))
        for bz in (stage_h * 0.35, stage_h * 0.7, stage_h):
            objs.append(prim_cylinder(f"ring_beam_{round(bz,1)}", "beams", (0.0, 0.0, bz - 0.25), (0.0, 0.0, bz + 0.25), radius * 0.92))
        objs.append(prim_cylinder("tank_container_shell", "concrete", (0.0, 0.0, stage_h), (0.0, 0.0, stage_h + tank_h), radius))
        objs.append(prim_cylinder("tank_dome_roof", "roofing", (0.0, 0.0, stage_h + tank_h), (0.0, 0.0, stage_h + tank_h + 1.2), radius * 0.96))
        if spec.layers.include_rebar_detail:
            objs.append(build_batched_rebar_cage("tank_wall_rebar", (0.0, 0.0, stage_h + tank_h / 2), (radius * 1.85, radius * 1.85, tank_h)))
        return objs, {"archetype": "water_tank", "radius_m": radius, "staging_m": stage_h}

    points, segments, length_m = _segment_points(alignment_ctx, dims.length_m)
    if spec.archetype == "box_culvert":
        cw = max(4.0, min(18.0, dims.width_m))
        ch = max(2.5, min(6.5, dims.clearance_m or 3.5))
        wt = 0.35
        for box_obj in _seg_boxes("culvert_excavation", "excavation", segments, cw + 1.6, ch + 0.6, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - (ch + 0.6) / 2):
            objs.append(prim_box(box_obj["name"], "excavation", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0)))
        for box_obj in _seg_boxes("culvert_blinding", "blinding", segments, cw + 1.0, 0.1, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - ch - 0.05):
            objs.append(prim_box(box_obj["name"], "blinding", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0)))
        for box_obj in _seg_boxes("culvert_bottom_slab", "raft", segments, cw + 0.6, wt, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - ch + wt / 2):
            objs.append(prim_box(box_obj["name"], "raft", tuple(box_obj["center"]), tuple(box_obj["size"]), rotation_z_deg=box_obj.get("rotation_z_deg", 0.0)))
        ground_fn = lambda st: _ground_z(elevation_profile, st)
        for box_obj in _seg_boxes("culvert_top_slab", "deck", segments, cw + 0.6, wt, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - wt / 2, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "deck")
        for w_i, off in enumerate((-cw / 2, 0.0, cw / 2)):
            for box_obj in _off_boxes(f"culvert_wall_{w_i+1}", "concrete", segments, wt, ch - wt, offset_m=off, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - ch / 2, z_at_station=ground_fn):
                _emit_seg_box(objs, box_obj, "concrete")
        for box_obj in _seg_boxes("culvert_road_top", "asphalt", segments, cw, 0.12, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + 0.06, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "asphalt")
        if spec.layers.include_rebar_detail:
            cx, cy, cb = sample_station(points, length_m / 2)
            objs.append(build_batched_rebar_cage("culvert_cell_rebar", (cx, cy, -ch / 2), (cw * 0.9, min(12.0, length_m * 0.8), ch * 0.9), rotation_z_deg=cb))
        return objs, {"archetype": "box_culvert", "length_m": length_m, "width_m": cw}

    if spec.archetype == "retaining_wall":
        wh = max(3.0, min(12.0, dims.height_m or 5.0))
        ground_fn = lambda st: _ground_z(elevation_profile, st)
        for box_obj in _seg_boxes("ret_excavation", "excavation", segments, 4.0, 1.4, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.7, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "excavation")
        for box_obj in _seg_boxes("ret_blinding", "blinding", segments, 3.6, 0.1, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.95, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "blinding")
        for box_obj in _seg_boxes("ret_base_slab", "footings", segments, 3.4, 0.6, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.6, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "footings")
        for box_obj in _seg_boxes("ret_stem_wall", "concrete", segments, 0.55, wh, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + wh / 2 - 0.3, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "concrete")
        for box_obj in _off_boxes("ret_subdrain", "drainage", segments, 0.25, 0.25, offset_m=0.8, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]), z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "drainage")
        if spec.layers.include_rebar_detail:
            cx, cy, cb = sample_station(points, length_m / 2)
            objs.append(build_batched_rebar_cage("ret_stem_rebar", (cx, cy, wh / 2 - 0.3), (min(12.0, length_m * 0.8), 0.45, wh * 0.9), rotation_z_deg=cb))
        return objs, {"archetype": "retaining_wall", "length_m": length_m, "wall_height_m": wh}

    if spec.archetype == "pipeline_corridor":
        dia = 0.6
        trench_w, trench_d = 1.4, 2.2
        ground_fn = lambda st: _ground_z(elevation_profile, st)
        for box_obj in _seg_boxes("trench_cut", "excavation", segments, trench_w, trench_d, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - trench_d / 2, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "excavation")
        for box_obj in _seg_boxes("bedding_sand", "bedding", segments, trench_w, 0.16, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - trench_d + 0.08, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "bedding")
        for si, seg in enumerate(segments):
            st0 = seg.get("start_station_m", seg["station_m"])
            st1 = seg.get("end_station_m", seg["station_m"])
            gz0 = _ground_z(elevation_profile, st0)
            gz1 = _ground_z(elevation_profile, st1)
            x0, y0 = seg["start"]
            x1, y1 = seg["end"]
            objs.append(prim_cylinder(f"main_pipe_{si+1}", "pipe_drain", (x0, y0, gz0 - trench_d + 0.46), (x1, y1, gz1 - trench_d + 0.46), dia / 2))
        for box_obj in _seg_boxes("trench_backfill", "backfill", segments, trench_w, 1.2, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.6, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "backfill")
        mh_n = max(2, int(length_m // 35) + 1)
        for i in range(mh_n):
            st = i * (length_m / max(1, mh_n - 1))
            mx, my, mb = sample_station(points, st)
            gz = _ground_z(elevation_profile, st)
            objs.append(prim_box(f"manhole_{i+1}", "manhole", (mx, my, gz - trench_d / 2), (1.2, 1.2, trench_d + 0.2), rotation_z_deg=mb))
        return objs, {"archetype": "pipeline_corridor", "length_m": length_m, "pipe_diameter_mm": 600}

    # road_corridor default
    rw = max(7.0, dims.width_m)
    ground_fn = lambda st: _ground_z(elevation_profile, st)
    for box_obj in _seg_boxes("road_formation", "grading", segments, rw + 3.0, 0.3, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.25, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "grading")
    for box_obj in _seg_boxes("road_base_course", "blinding", segments, rw + 2.0, 0.22, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.05, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "blinding")
    for box_obj in _seg_boxes("road_asphalt", "asphalt", segments, rw, 0.1, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + 0.1, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "asphalt")
    for side_tag, sign in (("left", 1.0), ("right", -1.0)):
        for box_obj in _off_boxes(f"shoulder_{side_tag}", "shoulder", segments, 1.2, 0.14, offset_m=sign * (rw / 2 + 0.6), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + 0.06, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "shoulder")
        for box_obj in _off_boxes(f"drain_{side_tag}", "drainage", segments, 0.45, 0.3, offset_m=sign * (rw / 2 + 1.4), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]), z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "drainage")
    return objs, {"archetype": "road_corridor", "length_m": length_m, "width_m": rw}


def _compile_custom_parametric(
    spec: UniversalStructuralSpec,
    alignment_ctx: AlignmentContext | None = None,
    elevation_profile: ElevationProfile | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    objs: list[dict[str, Any]] = []
    modules = spec.custom_modules
    if not modules:
        from app.services.design.universal_spec import default_custom_modules_for_prompt
        modules = default_custom_modules_for_prompt(spec.design_intent, spec.dimensions.length_m, spec.dimensions.width_m)

    for idx, mod in enumerate(modules):
        cx, cy, cz = mod.station_m, mod.offset_y_m, mod.elevation_m
        l, w, h = mod.length_m, mod.width_m, mod.height_m
        rot = mod.rotation_deg
        if mod.role in ("road_corridor", "box_culvert", "culvert_cell", "pipeline_corridor") or (mod.role == "retaining_wall" and alignment_ctx is not None):
            sub_arch = "box_culvert" if mod.role == "culvert_cell" else mod.role
            sub_spec = spec.model_copy(
                update={
                    "archetype": sub_arch,
                    "dimensions": spec.dimensions.model_copy(update={"length_m": l, "width_m": w, "height_m": h}),
                }
            )
            sub_objs, _ = _compile_civil_or_hydraulic(sub_spec, alignment_ctx, elevation_profile)
            for s_obj in sub_objs:
                s_copy = dict(s_obj)
                s_copy["name"] = f"{mod.module_id}_{s_obj['name']}"
                if abs(cy) > 1e-3:
                    if "center" in s_copy:
                        s_copy["center"] = (s_copy["center"][0], s_copy["center"][1] + cy, s_copy["center"][2])
                    if "start" in s_copy:
                        s_copy["start"] = (s_copy["start"][0], s_copy["start"][1] + cy, s_copy["start"][2])
                    if "end" in s_copy:
                        s_copy["end"] = (s_copy["end"][0], s_copy["end"][1] + cy, s_copy["end"][2])
                objs.append(s_copy)
            continue
        if mod.role in ("footbridge_deck", "parking_deck"):
            for lvl in range(mod.levels):
                lz = cz + lvl * h
                layer = "deck" if mod.role == "footbridge_deck" else "slabs"
                objs.append(prim_box(f"{mod.module_id}_slab_{lvl+1}", layer, (cx, cy, lz + 0.2), (l, w, 0.35), rotation_z_deg=rot))
                if mod.role == "footbridge_deck":
                    objs.append(prim_box(f"{mod.module_id}_rail_l", "railings", (cx, cy + w / 2 - 0.15, lz + 0.9), (l, 0.1, 1.05), rotation_z_deg=rot))
                    objs.append(prim_box(f"{mod.module_id}_rail_r", "railings", (cx, cy - w / 2 + 0.15, lz + 0.9), (l, 0.1, 1.05), rotation_z_deg=rot))
            # Support piers/columns under module
            bents = max(2, min(8, round(l / 12.0) + 1))
            for bi in range(bents):
                bx = cx - l / 2 + bi * (l / max(1, bents - 1))
                col_h = max(1.0, cz + (mod.levels - 1) * h)
                objs.append(prim_cylinder(f"{mod.module_id}_pier_{bi+1}", "piers", (bx, cy, 0.0), (bx, cy, col_h), 0.45))
                objs.extend(build_foundation_assembly(f"{mod.module_id}_fd_{bi+1}", spec.foundation_type, (bx, cy), 0.0, (2.6, 2.6), 2.5, include_rebar=spec.layers.include_rebar_detail and bi == 0))
        elif mod.role == "canopy_roof":
            objs.append(prim_box(f"{mod.module_id}_glazing", "glazing", (cx, cy, cz), (l, w, 0.12), rotation_z_deg=rot))
            ribs = max(3, min(16, int(l // 4) + 1))
            for ri in range(ribs):
                rx = cx - l / 2 + ri * (l / max(1, ribs - 1))
                objs.append(prim_box(f"{mod.module_id}_rib_{ri+1}", "trusses", (rx, cy, cz - 0.2), (0.22, w, 0.28), rotation_z_deg=rot))
        elif mod.role == "stair_tower":
            objs.append(prim_box(f"{mod.module_id}_core", "stairs", (cx, cy, cz + h / 2), (l, w, h), rotation_z_deg=rot))
            objs.append(prim_box(f"{mod.module_id}_canopy", "roofing", (cx, cy, cz + h + 0.15), (l + 0.4, w + 0.4, 0.2), rotation_z_deg=rot))
            objs.extend(build_foundation_assembly(f"{mod.module_id}_fd", "stepped_footing", (cx, cy), 0.0, (l + 0.8, w + 0.8), 1.8, include_rebar=spec.layers.include_rebar_detail))
        elif mod.role == "ramp":
            objs.append(prim_box(f"{mod.module_id}_ramp", "ramps", (cx, cy, cz + h / 2), (l, w, 0.35), rotation_deg=(0.0, -10.0, rot)))
        elif mod.role == "retaining_wall":
            objs.append(prim_box(f"{mod.module_id}_wall", "concrete", (cx, cy, cz + h / 2), (l, 0.55, h), rotation_z_deg=rot))
            objs.append(prim_box(f"{mod.module_id}_footing", "footings", (cx, cy, cz - 0.3), (l, 3.0, 0.6), rotation_z_deg=rot))
        elif mod.role == "foundation_pad":
            objs.extend(build_foundation_assembly(f"{mod.module_id}", "raft", (cx, cy), 0.0, (l, w), h, include_rebar=spec.layers.include_rebar_detail))
        elif mod.role in ("truss_span", "portal_bay"):
            objs.append(prim_box(f"{mod.module_id}_span", "trusses", (cx, cy, cz + h / 2), (l, w, h), rotation_z_deg=rot))
            objs.append(prim_box(f"{mod.module_id}_deck", "deck", (cx, cy, cz), (l, w, 0.35), rotation_z_deg=rot))
            objs.append(prim_cylinder(f"{mod.module_id}_pier_w", "piers", (cx - l / 2, cy, 0.0), (cx - l / 2, cy, cz), 0.55))
            objs.append(prim_cylinder(f"{mod.module_id}_pier_e", "piers", (cx + l / 2, cy, 0.0), (cx + l / 2, cy, cz), 0.55))
            if spec.layers.include_rebar_detail:
                objs.append(build_batched_rebar_cage(f"{mod.module_id}_rebar", (cx - l / 2, cy, cz / 2), (0.9, 0.9, cz)))
        else:
            layer = {"concrete": "concrete", "steel": "steel", "glazing": "glazing", "asphalt": "asphalt"}.get(mod.material, "concrete")
            objs.append(prim_box(f"{mod.module_id}_{idx+1}", layer, (cx, cy, cz + h / 2), (l, w, h), rotation_z_deg=rot))

    return objs, {"archetype": "custom_parametric", "module_count": len(modules)}


def _object_volume(obj: dict[str, Any]) -> float:
    kind = obj.get("kind", "box")
    if kind == "extrusion" and obj.get("footprint_xy"):
        area = polygon_area_xy(obj["footprint_xy"])
        return area * float(obj.get("height_m") or obj.get("size", [1, 1, 1])[2])
    if kind in {"box", "extrusion"}:
        sx, sy, sz = obj.get("size", [1.0, 1.0, 1.0])
        return float(sx) * float(sy) * float(sz)
    s = obj.get("start", [0, 0, 0])
    e = obj.get("end", [0, 0, 1])
    length = math.dist(s, e)
    return math.pi * (float(obj.get("radius_m") or 0.5) ** 2) * length


def compute_layer_boq(objects: list[dict[str, Any]], spec: UniversalStructuralSpec) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Compute exact non-double-counted quantities + categorized BOQ inputs across all 5 tiers."""
    conc_subsurface = 0.0
    conc_super = 0.0
    piles_m3 = 0.0
    blinding_m3 = 0.0
    steel_kg = 0.0
    excavation_m3 = 0.0
    backfill_m3 = 0.0
    asphalt_m3 = 0.0
    glazing_sqm = 0.0
    cladding_sqm = 0.0
    roofing_sqm = 0.0
    barrier_m = 0.0
    drainage_m = 0.0
    pipe_len_m = 0.0
    lighting_count = 0

    for obj in objects:
        layer = str(obj.get("layer") or "").lower()
        # NEVER count rebar_cages / pt_ducts / expansion_joints / markings toward concrete_m3
        if layer in {"rebar_cages", "pt_ducts", "expansion_joints", "markings"} or obj.get("quantity_included") is False:
            continue
        vol = _object_volume(obj)
        kind = obj.get("kind", "box")
        if layer == "excavation":
            excavation_m3 += vol
        elif layer in {"backfill", "bedding", "grading", "shoulder"}:
            backfill_m3 += vol
        elif layer == "blinding":
            blinding_m3 += vol
        elif layer == "piles":
            piles_m3 += vol
        elif layer in {"pile_caps", "footings", "raft", "plinth_beams", "abutments", "wingwalls", "foundation", "foundations", "manhole"}:
            conc_subsurface += vol
        elif layer in {"piers", "pier_caps", "columns", "beams", "shear_core", "concrete", "deck", "slabs", "cantilevers", "stairs", "ramps"}:
            conc_super += vol
        elif layer in {"girders", "trusses", "cables", "diaphragms", "bracing", "bearings", "gusset_plates", "steel", "railings"}:
            factor = 0.12 if kind == "box" else (0.75 if layer == "cables" else 0.18)
            steel_kg += vol * 7850.0 * factor
        elif layer in {"asphalt", "road"}:
            asphalt_m3 += vol
        elif layer in {"barrier", "barriers"}:
            barrier_m += float(obj.get("size", [0, 0, 0])[0])
            conc_super += vol * 0.65
        elif layer in {"glazing", "facade"}:
            sx, sy, sz = obj.get("size", [1, 1, 1])
            glazing_sqm += max(sx, sy) * sz
        elif layer == "cladding":
            sx, sy, sz = obj.get("size", [1, 1, 1])
            cladding_sqm += max(sx, sy) * sz
        elif layer == "roofing":
            sx, sy, sz = obj.get("size", [1, 1, 1])
            roofing_sqm += sx * sy
        elif layer == "drainage":
            if kind == "box":
                drainage_m += float(obj.get("size", [0, 0, 0])[0])
            else:
                drainage_m += math.dist(obj["start"], obj["end"])
        elif layer == "lighting" and "pole" in str(obj.get("name", "")):
            lighting_count += 1
        elif "pipe" in layer:
            pipe_len_m += math.dist(obj["start"], obj["end"])

    total_conc = round(conc_subsurface + conc_super + piles_m3, 3)
    rebar_kg = round(total_conc * float(spec.materials.rebar_ratio_kg_per_m3), 1)
    grade = spec.materials.concrete_grade or "M35"
    cement_bags = round(conc_calc.cement_bags(total_conc + blinding_m3, grade), 1)
    formwork_sqm = round(conc_calc.formwork_sqm(conc_subsurface + conc_super), 1)

    quantities = {
        "concrete_m3": total_conc,
        "cement_bags": cement_bags,
        "steel_kg": round(steel_kg, 1),
        "rebar_kg": rebar_kg,
        "excavation_m3": round(excavation_m3, 1),
        "backfill_m3": round(backfill_m3, 1),
        "formwork_sqm": formwork_sqm,
        "asphalt_m3": round(asphalt_m3, 1),
        "pipe_length_m": round(pipe_len_m, 1),
        "pipe_diameter_mm": 600 if pipe_len_m > 0 else 0,
    }

    conc_code = "CONC-M35" if "35" in grade or "40" in grade else "CONC-M25"
    boq_inputs: list[dict[str, Any]] = []
    if excavation_m3 > 0:
        boq_inputs.append({"item_code": "EXC-SOIL", "item_name": "Subsurface foundation & trench excavation", "category": "earthwork", "quantity": round(excavation_m3, 1), "unit": "m3", "assumption": f"{spec.foundation_type} subsurface earthwork"})
    if blinding_m3 > 0:
        boq_inputs.append({"item_code": "CONC-M10-PCC", "item_name": "PCC M10 blinding pad", "category": "earthwork", "quantity": round(blinding_m3, 1), "unit": "m3", "assumption": "100 mm leveling blinding under foundations"})
    if piles_m3 > 0:
        boq_inputs.append({"item_code": "CONC-PILE", "item_name": f"Bored cast-in-situ piles ({grade})", "category": "concrete", "quantity": round(piles_m3, 1), "unit": "m3", "assumption": "Deep pile shaft volume"})
    if conc_subsurface + conc_super > 0:
        boq_inputs.append({"item_code": conc_code, "item_name": f"Structural concrete {grade} (caps/core/deck/slabs)", "category": "concrete", "quantity": round(conc_subsurface + conc_super, 1), "unit": "m3", "assumption": "Compiled structural layers excluding embedded rebar"})
    if rebar_kg > 0:
        boq_inputs.append({"item_code": "STEEL-FE500", "item_name": f"Reinforcement steel {spec.materials.rebar_grade}", "category": "steel", "quantity": rebar_kg, "unit": "kg", "assumption": f"{spec.materials.rebar_ratio_kg_per_m3:.0f} kg/m3 conceptual ratio (rebar_cages layer)"})
    if steel_kg > 0:
        boq_inputs.append({"item_code": "STEEL-STRUCT", "item_name": f"Structural steel ({spec.materials.structural_steel_grade} girders/trusses/bracing)", "category": "steel", "quantity": round(steel_kg, 1), "unit": "kg", "assumption": "Rolled/built-up steel section factor"})
    if formwork_sqm > 0:
        boq_inputs.append({"item_code": "FORMWORK", "item_name": "Structural formwork & shuttering", "category": "concrete", "quantity": formwork_sqm, "unit": "sqm", "assumption": "Conceptual shuttering area"})
    if asphalt_m3 > 0:
        boq_inputs.append({"item_code": "ASPHALT", "item_name": "Bituminous wearing course", "category": "road", "quantity": round(asphalt_m3, 1), "unit": "m3", "assumption": "Deck/road wearing surface"})
    if pipe_len_m > 0:
        boq_inputs.append({"item_code": "PIPE-RCC-600", "item_name": "Drainage / utility pipe 600mm", "category": "pipeline", "quantity": round(pipe_len_m, 1), "unit": "m", "assumption": "Corridor pipeline length"})
    if drainage_m > 0:
        boq_inputs.append({"item_code": "DRAIN-PVC", "item_name": "Stormwater drainage & scupper pipes", "category": "pipeline", "quantity": round(drainage_m, 1), "unit": "m", "assumption": "Deck & site drainage conduits"})
    if barrier_m > 0:
        boq_inputs.append({"item_code": "BARRIER", "item_name": "New Jersey crash barriers", "category": "safety", "quantity": round(barrier_m, 1), "unit": "m", "assumption": "Edge & median barriers"})
    if glazing_sqm > 0:
        boq_inputs.append({"item_code": "GLAZING-CW", "item_name": "Curtain wall architectural glazing", "category": "finishing", "quantity": round(glazing_sqm, 1), "unit": "sqm", "assumption": "Outer building envelope glazing"})
    if cladding_sqm > 0:
        boq_inputs.append({"item_code": "CLADDING-AL", "item_name": "Architectural facade cladding", "category": "finishing", "quantity": round(cladding_sqm, 1), "unit": "sqm", "assumption": "Outer facade panels"})
    if roofing_sqm > 0:
        boq_inputs.append({"item_code": "ROOF-SHEET", "item_name": "Roof deck / metal sheeting", "category": "finishing", "quantity": round(roofing_sqm, 1), "unit": "sqm", "assumption": "Roof covering envelope"})
    if lighting_count > 0:
        boq_inputs.append({"item_code": "LIGHT-POLE", "item_name": "Lighting poles & luminaires", "category": "finishing", "quantity": float(lighting_count), "unit": "nos", "assumption": "Bridge/site lighting poles"})

    layer_breakdown = {
        "subsurface_concrete_m3": round(conc_subsurface + piles_m3, 2),
        "superstructure_concrete_m3": round(conc_super, 2),
        "blinding_pcc_m3": round(blinding_m3, 2),
        "structural_steel_kg": round(steel_kg, 1),
        "rebar_kg": rebar_kg,
        "tiers_present": sorted({o.get("structural_tier", "primary_structural_core") for o in objects}, key=lambda t: TIER_ORDER.index(t) if t in TIER_ORDER else 99),
        "tier_labels": {t: TIER_LABELS.get(t, t) for t in TIER_ORDER},
    }
    return quantities, boq_inputs, layer_breakdown


def compile_universal_design(
    spec: UniversalStructuralSpec,
    *,
    alignment_ctx: AlignmentContext | None = None,
    elevation_profile: ElevationProfile | None = None,
) -> dict[str, Any]:
    """Compile a UniversalStructuralSpec into 5-tier multi-layer geometry and synced BOQ."""
    if spec.archetype in ("bridge_i_girder", "bridge_box_girder", "bridge_truss", "bridge_cable_stayed", "bridge_arch", "flyover_viaduct"):
        objects, derived = _compile_bridge_like(spec, alignment_ctx, elevation_profile)
        driver = ("length_m", derived["length_m"])
    elif spec.archetype in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed"):
        objects, derived = _compile_building_or_shed(spec)
        driver = ("floors", derived["floors"])
    elif spec.archetype == "custom_parametric":
        objects, derived = _compile_custom_parametric(spec, alignment_ctx=alignment_ctx, elevation_profile=elevation_profile)
        driver = ("length_m", spec.dimensions.length_m)
    else:
        objects, derived = _compile_civil_or_hydraulic(spec, alignment_ctx, elevation_profile)
        driver = ("length_m", spec.dimensions.length_m)

    quantities, boq_inputs, layer_breakdown = compute_layer_boq(objects, spec)
    derived["layer_breakdown"] = layer_breakdown

    geometry_mode = "alignment" if alignment_ctx is not None else "straight"
    meta = geometry_spec_metadata(float(derived.get("length_m") or spec.dimensions.length_m), geometry_mode, alignment_ctx, elevation_profile)
    meta["objects"] = objects
    meta["archetype"] = spec.archetype
    meta["foundation_type"] = spec.foundation_type
    meta["layer_breakdown"] = layer_breakdown

    return {
        "quantities": quantities,
        "boq_inputs": boq_inputs,
        "geometry_spec": meta,
        "timeline_driver": driver,
        "derived": derived,
    }
