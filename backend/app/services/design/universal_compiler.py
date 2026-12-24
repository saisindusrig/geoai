"""Universal 5-tier multi-layer structural 3D compiler and layer-by-layer BOQ calculator."""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import (
    PCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
    TIMBER_GRADES_MPA,
)
from app.services.calculations import concrete as conc_calc
from app.services.design.alignment_geometry import (
    AlignmentContext,
    assign_segment_stations,
    corridor_segment_boxes,
    insert_station_breakpoints,
    offset_corridor_segment_boxes,
    offset_point,
    pier_stations,
    polyline_segments,
    refine_polyline_for_vertical_ramps,
    sample_station,
    smooth_centerline_xy,
)
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.elevation_profile import ElevationProfile
from app.services.design.geometry_metadata import geometry_spec_metadata
from app.services.design.layer_taxonomy import TIER_LABELS, TIER_ORDER
from app.services.design.mep_calculations import (
    PlumbingSizingRequest,
    size_plumbing_hazen_williams_and_manning,
)
from app.services.design.parametric_primitives import (
    build_approach_slab_and_embankment,
    build_batched_rebar_cage,
    build_bearing_pedestal_and_shear_keys,
    build_bridge_light_pole_assembly,
    build_chamfered_pier_column,
    build_circular_column_cage,
    build_foundation_assembly,
    build_guardrail_stanchion_assembly,
    build_modular_expansion_joint,
    build_nj_barrier_segment,
    build_pier_diaphragm_with_manhole,
    build_pier_drainage_assembly,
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
from app.services.design.steel_primitives import (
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
from app.services.design.standard_physics_sizer import (
    size_bridge_physics,
    size_peb_portal_physics,
    size_rcc_frame_physics,
    size_retaining_wall_physics,
    size_road_physics,
    size_water_tank_physics,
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
    break_stations: list[float] | None = None,
) -> tuple[list[tuple[float, float]], list[dict], float]:
    if alignment_ctx is not None:
        pts = smooth_centerline_xy(alignment_ctx.centerline_xy, max_step_m=6.0, fillet_radius_m=45.0)
        total_len = alignment_ctx.length_m
    else:
        half = length_m / 2.0
        n_segs = max(8, min(64, int(round(length_m / 12.0))))
        pts = [(-half + length_m * (i / n_segs), 0.0) for i in range(n_segs + 1)]
        total_len = length_m
    breaks = list(break_stations or ())
    if ramp_len_m > 0.0:
        breaks.extend((ramp_len_m, total_len - ramp_len_m))
    if breaks:
        pts = insert_station_breakpoints(pts, total_len, breaks, max_seg_m=8.0)
    if ramp_len_m > 0.0:
        pts = refine_polyline_for_vertical_ramps(pts, total_len, min(ramp_len_m, total_len * 0.48), max_ramp_step_m=6.0)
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
    bridge_phys = size_bridge_physics(
        bridge_form=spec.archetype,
        span_length_m=dims.span_length_m or 30.0,
        deck_width_m=deck_w,
        deck_depth_m=max(1.1, min(3.2, round(dims.span_length_m / 20.0, 2))),
        girder_count=dims.girder_count,
        vertical_clearance_m=clearance,
        soil_bearing_kpa=float(spec.soil_bearing_kpa or 240.0),
        wind_speed_ms=float(spec.wind_speed_ms or 44.0),
        concrete_grade=spec.materials.concrete_grade or "M40",
    )
    pier_design_forces = (bridge_phys.get("design_forces") or {}).get("pier")
    cap_design_forces = (bridge_phys.get("design_forces") or {}).get("pier_cap")
    girder_d = max(1.1, min(3.2, round(dims.span_length_m / 20.0, 2)))
    if spec.archetype == "bridge_truss":
        girder_d = max(2.6, min(5.5, round(dims.span_length_m / 12.0, 2)))
    elif spec.archetype == "bridge_cable_stayed":
        # Aerodynamic composite steel plate-girder grillage depth (1.6m - 2.4m)
        girder_d = max(1.55, min(2.45, round(max(12.0, deck_w) * 0.15, 2)))
    else:
        girder_d = max(girder_d, float(bridge_phys["recommended_deck_depth_m"]))

    raw_len = alignment_ctx.length_m if alignment_ctx is not None else dims.length_m
    ramp_len = min(raw_len * 0.22, max(28.0, clearance / 0.055)) if raw_len >= 60.0 else 0.0

    avoid = spec.site_constraints.avoid_stations or None
    est_len = raw_len
    pylon_sts: list[float] = []
    if spec.archetype == "bridge_cable_stayed":
        pylon_sts = [round(est_len * 0.30, 3), round(est_len * 0.70, 3)] if est_len >= 120.0 else [round(est_len * 0.50, 3)]

    raw_stations = pier_stations(est_len, pier_count, avoid_zones=avoid)
    if spec.archetype == "bridge_cable_stayed":
        # Keep end abutments + approach viaduct / back-span tie-down anchor piers, but clear the main cable-stayed navigation span & pylon pile caps
        pylon_clear = max(18.0, est_len * 0.042)
        if len(pylon_sts) >= 2:
            p_lo, p_hi = pylon_sts[0], pylon_sts[-1]
            stations = [
                st for idx_s, st in enumerate(raw_stations)
                if idx_s in (0, len(raw_stations) - 1)
                or ((st <= p_lo - pylon_clear or st >= p_hi + pylon_clear) and all(abs(st - pst) >= pylon_clear for pst in pylon_sts))
            ]
        else:
            pst0 = pylon_sts[0]
            stations = [
                st for idx_s, st in enumerate(raw_stations)
                if idx_s in (0, len(raw_stations) - 1) or abs(st - pst0) >= pylon_clear
            ]
    else:
        stations = raw_stations

    points, segments, length_m = _segment_points(
        alignment_ctx,
        dims.length_m,
        ramp_len_m=ramp_len,
        break_stations=sorted(set(stations + pylon_sts)),
    )
    if abs(length_m - est_len) > 0.25:
        if spec.archetype == "bridge_cable_stayed":
            pylon_sts = [round(length_m * 0.30, 3), round(length_m * 0.70, 3)] if length_m >= 120.0 else [round(length_m * 0.50, 3)]
            raw_stations = pier_stations(length_m, pier_count, avoid_zones=avoid)
            pylon_clear = max(18.0, length_m * 0.042)
            if len(pylon_sts) >= 2:
                p_lo, p_hi = pylon_sts[0], pylon_sts[-1]
                stations = [
                    st for idx_s, st in enumerate(raw_stations)
                    if idx_s in (0, len(raw_stations) - 1)
                    or ((st <= p_lo - pylon_clear or st >= p_hi + pylon_clear) and all(abs(st - pst) >= pylon_clear for pst in pylon_sts))
                ]
            else:
                pst0 = pylon_sts[0]
                stations = [
                    st for idx_s, st in enumerate(raw_stations)
                    if idx_s in (0, len(raw_stations) - 1) or abs(st - pst0) >= pylon_clear
                ]
        else:
            stations = pier_stations(length_m, pier_count, avoid_zones=avoid)
        points, segments, length_m = _segment_points(
            alignment_ctx,
            dims.length_m,
            ramp_len_m=ramp_len,
            break_stations=sorted(set(stations + pylon_sts)),
        )
    if ramp_len > 0.0:
        ramp_len = min(length_m * 0.44, max(28.0, (clearance + 1.5) / 0.052))

    objs: list[dict[str, Any]] = []

    # Parabolically haunched girder depth for continuous box girders (sleek at mid-span, deeper over intermediate piers)
    inner_piers = stations[1:-1] if (spec.archetype == "bridge_box_girder" and len(stations) >= 3) else []
    haunch_half_span = max(8.0, float(dims.span_length_m or 32.0) * 0.34)

    def _ramp_factor(st: float) -> float:
        eff_ramp = min(ramp_len, length_m * 0.48)
        if eff_ramp <= 1e-3:
            return 1.0
        d = min(eff_ramp, max(0.0, min(st, length_m - st)))
        s_parab = min(eff_ramp * 0.25, 10.0)
        if s_parab <= 1e-6:
            return min(1.0, max(0.0, d / eff_ramp))
        # Constant-grade (<= 6.0%) approach profile blended via quadratic vertical parabolic fillets:
        # [0, s_parab] entry transition (0.5*k -> k), [s_parab, eff_ramp - s_parab] constant grade k,
        # [eff_ramp - s_parab, eff_ramp] crest parabolic curve (k -> 0).
        norm = eff_ramp - 0.75 * s_parab
        k = 1.0 / max(1e-6, norm)
        if d <= s_parab:
            return k * (0.5 * d + (d * d) / (4.0 * s_parab))
        if d <= eff_ramp - s_parab:
            return k * (d - 0.25 * s_parab)
        t = d - (eff_ramp - s_parab)
        return min(1.0, k * ((eff_ramp - 1.25 * s_parab) + t - (t * t) / (2.0 * s_parab)))

    def girder_d_at(st: float) -> float:
        if spec.archetype == "bridge_cable_stayed" and ramp_len > 0.0:
            approach_depth = min(0.65, girder_d)
            return approach_depth + (girder_d - approach_depth) * _ramp_factor(st)
        if not inner_piers:
            return girder_d
        min_dist = min(abs(st - pst) for pst in inner_piers)
        if min_dist <= 3.2:
            return round(girder_d * 1.36, 3)
        if min_dist >= haunch_half_span:
            return round(girder_d * 0.82, 3)
        u = 1.0 - ((min_dist - 3.2) / max(1.0, haunch_half_span - 3.2))
        return round(girder_d * (0.82 + 0.54 * u * u), 3)

    # Guarantee abutment bridge seats sit cleanly above ground (>= 1.45m clear under bearings) so ZERO girders ever dive underground
    end_seat_clear = 1.45 if spec.archetype == "bridge_cable_stayed" and ramp_len > 0.0 else max(1.45, min(clearance * 0.36, 2.50))
    abut_base_rise = end_seat_clear + bearing_h + girder_d_at(0.0) + deck_thk
    target_mid_rise = max(abut_base_rise, clearance + bearing_h + girder_d + deck_thk)
    deck_top_rise = max(0.0, target_mid_rise - abut_base_rise)

    def deck_top_z(st: float) -> float:
        return _ground_z(elevation_profile, st) + abut_base_rise + _ramp_factor(st) * deck_top_rise

    def deck_center_z(st: float) -> float:
        return deck_top_z(st) - deck_thk / 2.0

    def super_base_z(st: float) -> float:
        return deck_top_z(st) - deck_thk - girder_d_at(st)

    def pitch_at_station(st: float) -> float:
        st_a = max(0.0, st - 0.6)
        st_b = min(length_m, st + 0.6)
        ds = max(0.2, st_b - st_a)
        dz = super_base_z(st_b) - super_base_z(st_a)
        return round(-math.degrees(math.atan2(dz, ds)), 3)

    # Archetype-exact transverse girder/chord bearing offsets so EVERY girder lands dead-center on a bearing sole plate
    if spec.archetype == "bridge_cable_stayed":
        support_bearing_offsets = [round(-deck_w * 0.36, 3), 0.0, round(deck_w * 0.36, 3)]
    elif spec.archetype == "bridge_truss":
        support_bearing_offsets = [round(-deck_w * 0.44, 3), round(deck_w * 0.44, 3)]
    elif spec.archetype == "bridge_arch":
        support_bearing_offsets = [round(-deck_w * 0.35, 3), round(deck_w * 0.35, 3)]
    elif spec.archetype == "bridge_box_girder":
        bw = max(4.2, deck_w * 0.56)
        support_bearing_offsets = [round(-bw * 0.26, 3), round(bw * 0.26, 3)]
    else:
        usable = max(deck_w - 2.2, 2.0)
        support_bearing_offsets = (
            [0.0]
            if dims.girder_count <= 1
            else [round(-usable / 2 + i * usable / (dims.girder_count - 1), 3) for i in range(dims.girder_count)]
        )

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
        return deck_top_z(seg["station_m"]) + 0.475

    def med_bar_z_seg(seg: dict) -> float:
        return deck_top_z(seg["station_m"]) + 0.425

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
            rail_off = sign * (deck_w / 2 - 0.15)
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
            # Twin horizontal steel guardrail bars centered directly over the NJ barrier flat top table
            for box_obj in _off_boxes(f"railing_top_{side_tag}", "railings", segments, 0.08, 0.08, offset_m=rail_off, z_fn=lambda seg: deck_top_z(seg["station_m"]) + 1.32, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "railings")
            for box_obj in _off_boxes(f"railing_mid_{side_tag}", "railings", segments, 0.065, 0.065, offset_m=rail_off, z_fn=lambda seg: deck_top_z(seg["station_m"]) + 1.08, z_at_station=deck_top_z):
                _emit_seg_box(objs, box_obj, "railings")
        # Vertical steel guardrail stanchion posts + 160x160mm steel baseplates + 4xM16 anchor bolts & M10 saddle clamp screws
        post_count = max(4, min(42, int(length_m // 4.5) + 1))
        for pti in range(post_count):
            st_p = pti * (length_m / max(1, post_count - 1))
            ppx, ppy, ppb = sample_station(points, st_p)
            tz_p = deck_top_z(st_p)
            for s_tag, sign in (("l", 1.0), ("r", -1.0)):
                ox, oy = _off_pt(ppx, ppy, ppb, sign * (deck_w / 2 - 0.15))
                objs.extend(
                    build_guardrail_stanchion_assembly(
                        f"railing_post_{s_tag}_{pti+1}",
                        (ox, oy, tz_p + 0.95),
                        rotation_z_deg=ppb,
                    )
                )
        if deck_w >= 10.0:
            for box_obj in _seg_boxes("median_barrier", "barriers", segments, 0.54, 0.85, z_fn=med_bar_z_seg, z_at_station=deck_top_z):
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
            soffit_h = 0.30
            web_clear_off = 0.36
            for wi, box_obj in enumerate(
                _off_boxes(
                    f"box_web_{web_i+1}",
                    "concrete",
                    segments,
                    0.58,
                    max(0.45, girder_d - web_clear_off),
                    offset_m=sign * (box_w * 0.36),
                    z_fn=lambda seg: deck_top_z(seg["station_m"]) - deck_thk - 0.025 - max(0.45, girder_d_at(seg["station_m"]) - web_clear_off) * 0.5,
                    z_at_station=deck_top_z,
                )
            ):
                seg = segments[wi] if wi < len(segments) else {}
                st_a = float(seg.get("start_station_m", seg.get("station_m", 0.0)))
                st_b = float(seg.get("end_station_m", seg.get("station_m", 0.0)))
                seg_dx = max(0.5, st_b - st_a)
                deck_dz = deck_center_z(st_b) - deck_center_z(st_a)
                sof_dz = super_base_z(st_b) - super_base_z(st_a)
                deck_p = -math.degrees(math.atan2(deck_dz, seg_dx))
                sof_p = -math.degrees(math.atan2(sof_dz, seg_dx))
                cos_d = max(0.80, math.cos(math.radians(deck_p)))
                cos_s = max(0.80, math.cos(math.radians(sof_p)))
                mid_st = 0.5 * (st_a + st_b)
                sag_top = max(0.0, 0.5 * (deck_center_z(st_a) + deck_center_z(st_b)) - deck_center_z(mid_st))
                hog_bot = max(0.0, super_base_z(mid_st) - 0.5 * (super_base_z(st_a) + super_base_z(st_b)))
                z_top_a = deck_center_z(st_a) - (deck_thk * 0.5) / cos_d - 0.03 - sag_top
                z_top_b = deck_center_z(st_b) - (deck_thk * 0.5) / cos_d - 0.03 - sag_top
                z_bot_a = super_base_z(st_a) + 0.15 + 0.15 / cos_s + 0.04 + hog_bot
                z_bot_b = super_base_z(st_b) + 0.15 + 0.15 / cos_s + 0.04 + hog_bot
                mid_a = 0.5 * (z_top_a + z_bot_a)
                mid_b = 0.5 * (z_top_b + z_bot_b)
                pitch = -math.degrees(math.atan2(mid_b - mid_a, seg_dx))
                cos_p = max(0.80, math.cos(math.radians(pitch)))
                h_avail = min(z_top_a - z_bot_a, z_top_b - z_bot_b)
                web_h = max(0.35, h_avail * min(cos_p, cos_s) - 0.08)
                web_center = (
                    box_obj["center"][0],
                    box_obj["center"][1],
                    0.5 * (mid_a + mid_b),
                )
                objs.append(
                    build_trapezoidal_box_web_segment(
                        box_obj["name"],
                        web_center,
                        float(box_obj["size"][0]),
                        web_h,
                        bearing_deg=float(box_obj.get("rotation_z_deg", 0.0)),
                        pitch_deg=pitch,
                        side_sign=sign,
                        web_thk=0.58,
                    )
                )
                if spec.layers.include_rebar_detail:
                    # Tilt web rebar cage by exact trapezoidal web batter angle; 0.54m width inside 0.58m web clears twin 150mm PT ducts (>=15mm)
                    batter = min(0.52, web_h * 0.22)
                    web_roll = round(-sign * math.degrees(math.atan2(2.0 * batter, max(0.5, web_h))), 2)
                    web_rot3 = (web_roll, pitch, float(box_obj.get("rotation_z_deg", 0.0)))
                    objs.append(
                        build_batched_rebar_cage(
                            f"box_web_{web_i+1}_rebar_{wi+1}",
                            web_center,
                            (float(box_obj["size"][0]), 0.58, max(0.45, web_h - 0.14)),
                            rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
                            rotation_deg=web_rot3,
                            cover_m=0.045,
                            bar_radius_m=0.014,
                        )
                    )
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
        # Mid-span internal hollow-box transverse diaphragms clear of soffit slab (0.30m) & top deck slab
        for si in range(len(stations) - 1):
            mid_st = 0.5 * (stations[si] + stations[si + 1])
            mx, my, mb = sample_station(points, mid_st)
            st_lo = max(0.0, mid_st - 0.30)
            st_hi = min(length_m, mid_st + 0.30)
            d_bot = max(super_base_z(st_lo), super_base_z(mid_st), super_base_z(st_hi)) + 0.36
            d_top = min(deck_center_z(st_lo), deck_center_z(mid_st), deck_center_z(st_hi)) - deck_thk * 0.5 - 0.06
            d_h = max(0.32, d_top - d_bot)
            objs.append(prim_box(f"box_mid_diaphragm_{si+1}", "diaphragms", (mx, my, d_bot + d_h * 0.5), (0.34, box_w * 0.56, d_h), rotation_z_deg=mb))
    elif spec.archetype == "bridge_truss":
        truss_offsets = [-(deck_w * 0.44), deck_w * 0.44]
        truss_h = girder_d + deck_thk + 2.2
        for ti, off in enumerate(truss_offsets):
            # True 12-point Wide-Flange H-section bottom & top chords along alignment
            for box_obj in _off_boxes(f"truss_bot_chord_{ti+1}", "trusses", segments, 0.40, 0.40, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + 0.20, z_at_station=deck_top_z):
                pitch = box_obj["rotation_deg"][1] if "rotation_deg" in box_obj else 0.0
                objs.append(
                    build_i_section_member(
                        box_obj["name"],
                        "trusses",
                        tuple(box_obj["center"]),
                        box_obj["size"][0],
                        0.40,
                        0.36,
                        axis="X",
                        rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
                        pitch_deg=pitch,
                        section_label="ISHB 400",
                    )
                )
            for box_obj in _off_boxes(f"truss_top_chord_{ti+1}", "trusses", segments, 0.40, 0.40, offset_m=off, z_fn=lambda seg: super_base_z(seg["station_m"]) + truss_h, z_at_station=deck_top_z):
                pitch = box_obj["rotation_deg"][1] if "rotation_deg" in box_obj else 0.0
                objs.append(
                    build_i_section_member(
                        box_obj["name"],
                        "trusses",
                        tuple(box_obj["center"]),
                        box_obj["size"][0],
                        0.40,
                        0.36,
                        axis="X",
                        rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
                        pitch_deg=pitch,
                        section_label="ISHB 400",
                    )
                )
        # Warren verticals, diagonals, double-sided bolted gusset plates, transverse floor beams, stringers & wind bracing
        panel_n = max(4, min(28, int(length_m / 7.5)))
        truss_span_w = abs(truss_offsets[1] - truss_offsets[0])
        for pi in range(panel_n):
            st0 = (pi / panel_n) * length_m
            st1 = ((pi + 1) / panel_n) * length_m
            x0, y0, b0 = sample_station(points, st0)
            x1, y1, b1 = sample_station(points, st1)
            z_bot0 = super_base_z(st0) + 0.20
            z_top0 = super_base_z(st0) + truss_h
            z_bot1 = super_base_z(st1) + 0.20
            z_top1 = super_base_z(st1) + truss_h
            for ti, off in enumerate(truss_offsets):
                px0, py0 = _off_pt(x0, y0, b0, off)
                px1, py1 = _off_pt(x1, y1, b1, off)
                objs.append(prim_cylinder(f"truss_diag_{ti+1}_{pi+1}", "trusses", (px0, py0, z_bot0 if pi % 2 == 0 else z_top0), (px1, py1, z_top1 if pi % 2 == 0 else z_bot1), 0.14))
                objs.append(prim_cylinder(f"truss_vert_{ti+1}_{pi+1}", "trusses", (px0, py0, z_bot0), (px0, py0, z_top0), 0.13))
                # Double-sided bolted gusset plates + HSFG bolts at top and bottom chord nodes
                if spec.layers.include_rebar_detail:
                    objs.extend(build_truss_node_gusset(f"truss_gusset_bot_{ti+1}_{pi+1}", (px0, py0, z_bot0), rotation_z_deg=b0, plate_w=0.78, plate_h=0.58, chord_half_w=0.18))
                    objs.extend(build_truss_node_gusset(f"truss_gusset_top_{ti+1}_{pi+1}", (px0, py0, z_top0), rotation_z_deg=b0, plate_w=0.78, plate_h=0.58, chord_half_w=0.18))
            # Transverse steel I-section floor beam at panel node
            objs.append(
                build_i_section_member(
                    f"truss_floor_beam_{pi+1}",
                    "girders",
                    (x0, y0, z_bot0 + 0.18),
                    truss_span_w,
                    0.46,
                    0.24,
                    axis="Y",
                    rotation_z_deg=b0,
                    section_label="ISMB 450",
                )
            )
            # Overhead portal/sway strut & top lateral wind X-bracing between twin trusses
            lx0, ly0 = _off_pt(x0, y0, b0, truss_offsets[0])
            rx0, ry0 = _off_pt(x0, y0, b0, truss_offsets[1])
            lx1, ly1 = _off_pt(x1, y1, b1, truss_offsets[0])
            rx1, ry1 = _off_pt(x1, y1, b1, truss_offsets[1])
            objs.append(prim_cylinder(f"truss_sway_strut_{pi+1}", "bracing", (lx0, ly0, z_top0), (rx0, ry0, z_top0), 0.12))
            if pi == 0:
                # Portal knee braces at bridge entrance portal
                objs.append(prim_cylinder("truss_portal_knee_l_start", "bracing", (lx0, ly0, z_top0 - 1.3), ((lx0 + rx0) * 0.5 - (rx0 - lx0) * 0.25, (ly0 + ry0) * 0.5 - (ry0 - ly0) * 0.25, z_top0), 0.09))
                objs.append(prim_cylinder("truss_portal_knee_r_start", "bracing", (rx0, ry0, z_top0 - 1.3), ((lx0 + rx0) * 0.5 + (rx0 - lx0) * 0.25, (ly0 + ry0) * 0.5 + (ry0 - ly0) * 0.25, z_top0), 0.09))
            objs.append(prim_cylinder(f"truss_top_wind_a_{pi+1}", "bracing", (lx0, ly0, z_top0), (rx1, ry1, z_top1), 0.075))
            objs.append(prim_cylinder(f"truss_top_wind_b_{pi+1}", "bracing", (rx0, ry0, z_top0), (lx1, ly1, z_top1), 0.075))
            # Lower lateral wind X-bracing under deck
            objs.append(prim_cylinder(f"truss_bot_wind_a_{pi+1}", "bracing", (lx0, ly0, z_bot0), (rx1, ry1, z_bot1), 0.065))
            objs.append(prim_cylinder(f"truss_bot_wind_b_{pi+1}", "bracing", (rx0, ry0, z_bot0), (lx1, ly1, z_bot1), 0.065))
            # Longitudinal steel stringers between floor beams
            st_mid = 0.5 * (st0 + st1)
            xm, ym, bm = sample_station(points, st_mid)
            panel_len = math.hypot(x1 - x0, y1 - y0)
            for si, soff in enumerate((-deck_w * 0.22, 0.0, deck_w * 0.22)):
                sx, sy = _off_pt(xm, ym, bm, soff)
                objs.append(
                    build_i_section_member(
                        f"truss_stringer_{pi+1}_{si+1}",
                        "beams",
                        (sx, sy, super_base_z(st_mid) + 0.36),
                        panel_len,
                        0.30,
                        0.16,
                        axis="X",
                        rotation_z_deg=bm,
                        section_label="ISMB 300",
                    )
                )
        # Closing exit-portal verticals, double-sided node gussets, end floor beam, sway strut & portal knee braces at st = length_m
        xe, ye, be = sample_station(points, length_m)
        z_bote = super_base_z(length_m) + 0.20
        z_tope = super_base_z(length_m) + truss_h
        for ti, off in enumerate(truss_offsets):
            pxe, pye = _off_pt(xe, ye, be, off)
            objs.append(prim_cylinder(f"truss_vert_{ti+1}_{panel_n+1}", "trusses", (pxe, pye, z_bote), (pxe, pye, z_tope), 0.13))
            if spec.layers.include_rebar_detail:
                objs.extend(build_truss_node_gusset(f"truss_gusset_bot_{ti+1}_{panel_n+1}", (pxe, pye, z_bote), rotation_z_deg=be, plate_w=0.78, plate_h=0.58, chord_half_w=0.18))
                objs.extend(build_truss_node_gusset(f"truss_gusset_top_{ti+1}_{panel_n+1}", (pxe, pye, z_tope), rotation_z_deg=be, plate_w=0.78, plate_h=0.58, chord_half_w=0.18))
        objs.append(
            build_i_section_member(
                f"truss_floor_beam_{panel_n+1}",
                "girders",
                (xe, ye, z_bote + 0.18),
                truss_span_w,
                0.46,
                0.24,
                axis="Y",
                rotation_z_deg=be,
                section_label="ISMB 450",
            )
        )
        lxe, lye = _off_pt(xe, ye, be, truss_offsets[0])
        rxe, rye = _off_pt(xe, ye, be, truss_offsets[1])
        objs.append(prim_cylinder(f"truss_sway_strut_{panel_n+1}", "bracing", (lxe, lye, z_tope), (rxe, rye, z_tope), 0.12))
        objs.append(prim_cylinder("truss_portal_knee_l_end", "bracing", (lxe, lye, z_tope - 1.3), ((lxe + rxe) * 0.5 - (rxe - lxe) * 0.25, (lye + rye) * 0.5 - (rye - lye) * 0.25, z_tope), 0.09))
        objs.append(prim_cylinder("truss_portal_knee_r_end", "bracing", (rxe, rye, z_tope - 1.3), ((lxe + rxe) * 0.5 + (rxe - lxe) * 0.25, (lye + rye) * 0.5 + (rye - lye) * 0.25, z_tope), 0.09))
    elif spec.archetype == "bridge_cable_stayed":
        # 1. Three continuous welded 12-point steel plate I-girders + composite Ø19mm Nelson shear studs + HSFG field splices
        cs_flange_w = 0.56
        cs_g_offs = support_bearing_offsets
        for gi, off in enumerate(cs_g_offs):
            for box_obj in _off_boxes(
                f"edge_girder_{gi+1}",
                "girders",
                segments,
                cs_flange_w,
                girder_d,
                offset_m=off,
                z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d / 2,
                z_at_station=super_base_z,
            ):
                pitch = box_obj["rotation_deg"][1] if "rotation_deg" in box_obj else 0.0
                objs.append(
                    build_i_section_member(
                        box_obj["name"],
                        "girders",
                        tuple(box_obj["center"]),
                        box_obj["size"][0],
                        girder_d,
                        cs_flange_w,
                        axis="X",
                        web_thk=0.024,
                        flange_thk=0.044,
                        rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
                        pitch_deg=pitch,
                        section_label=f"WPG-{int(round(girder_d * 1000))}",
                    )
                )
            if spec.layers.include_rebar_detail:
                stud_spans = max(4, min(20, int(round(length_m / 45.0))))
                for s_i in range(stud_spans):
                    st_a = (s_i / stud_spans) * length_m
                    st_b = ((s_i + 1) / stud_spans) * length_m
                    xa, ya, ba = sample_station(points, st_a)
                    xb, yb, bb = sample_station(points, st_b)
                    sxa, sya = _off_pt(xa, ya, ba, off)
                    sxb, syb = _off_pt(xb, yb, bb, off)
                    objs.append(
                        build_composite_shear_studs(
                            f"cs_girder_{gi+1}_studs_{s_i+1}",
                            (sxa, sya, super_base_z(st_a) + girder_d),
                            (sxb, syb, super_base_z(st_b) + girder_d),
                            spacing_m=1.15,
                            stud_height_m=0.14,
                            twin_row_offset_m=0.10,
                        )
                    )
        # Bolted HSFG web & flange field splices along longitudinal girders + bearing stiffeners/cross-frames at supports
        if spec.layers.include_rebar_detail:
            n_sp = max(3, min(14, int(round(length_m / 58.0))))
            for sp_i in range(1, n_sp):
                st_sp = (sp_i / n_sp) * length_m
                if any(abs(st_sp - s_exist) < 6.0 for s_exist in (stations + pylon_sts)):
                    continue
                spx, spy, spb = sample_station(points, st_sp)
                sp_cz = super_base_z(st_sp) + girder_d * 0.5
                for gi, gy in enumerate(cs_g_offs):
                    gx, gy_w = _off_pt(spx, spy, spb, gy)
                    objs.extend(
                        build_plate_girder_field_splice(
                            f"cs_girder_{gi+1}_splice_{sp_i}",
                            (gx, gy_w, sp_cz),
                            girder_d,
                            cs_flange_w,
                            bearing_deg=spb,
                        )
                    )
        for sup_i, st_sup in enumerate(sorted(set(stations + pylon_sts))):
            sx, sy, sb = sample_station(points, st_sup)
            objs.extend(
                build_plate_girder_stiffeners_and_crossframe(
                    f"cs_support_xf_{sup_i+1}",
                    (sx, sy, super_base_z(st_sup) + girder_d * 0.5),
                    cs_g_offs,
                    girder_d,
                    bearing_deg=sb,
                    is_support=True,
                )
            )

        # 2. H-Frame Pylon Towers with Deep Pile-Group Foundations, Lower Deck-Support Cross-Beam + Bearings,
        #    Non-Crossing Semi-Fan Stay Cables, Pylon Steel Saddle Boxes (0mm rear protrusion), and Deck Outrigger Anchorages
        ref_main_span = (pylon_sts[1] - pylon_sts[0]) if len(pylon_sts) >= 2 else length_m * 0.54
        pylon_rise = max(24.0, min(110.0, ref_main_span * 0.25))
        n_stay_pairs = 7 if ref_main_span >= 180.0 else 6
        if len(pylon_sts) >= 2:
            half_main = (pylon_sts[1] - pylon_sts[0]) * 0.5
            back_avail = min(pylon_sts[0], length_m - pylon_sts[-1]) - max(10.0, length_m * 0.02)
            max_cable_reach = max(18.0, min(half_main - max(7.0, ref_main_span * 0.035), back_avail))
        else:
            max_cable_reach = max(18.0, length_m * 0.43)
        min_cable_reach = max(10.0, min(max_cable_reach * 0.22, ref_main_span * 0.065))

        stay_deck_stations: set[float] = set()
        leg_off_abs = deck_w * 0.5 + 1.45
        leg_dx, leg_dy = 2.25, 1.85

        for py_i, pst in enumerate(pylon_sts):
            px, py, pb = sample_station(points, pst)
            gz = _ground_z(elevation_profile, pst)
            dz_deck = deck_top_z(pst)
            soffit_z = super_base_z(pst)
            pylon_top = dz_deck + pylon_rise

            # 2a. Massive Pylon Deep Bored-Pile-Group Foundation + Scour Riprap Cutwater Apron (ZERO floating pylons!)
            pylon_cap_plan = (9.6, leg_off_abs * 2.0 + 4.8)
            objs.extend(
                build_foundation_assembly(
                    f"pylon_fd_{py_i+1}",
                    "pile_group",
                    (px, py),
                    gz,
                    pylon_cap_plan,
                    max(fd_depth * 1.35, 14.0),
                    rotation_z_deg=pb,
                    pile_diameter_m=max(1.4, dims.pile_diameter_m * 1.25),
                    piles_per_cap=9,
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )
            objs.extend(build_scour_riprap_apron(f"pylon_scour_{py_i+1}", (px, py), gz, pylon_cap_plan, rotation_z_deg=pb))

            # 2b. Lower Pylon Portal Cross-Beam + 3 Pot-PTFE Bearings + Anchor/Sole Bolts + Wind-Lock Shear Keys supporting the 3 steel girders
            cb_ped_h = 0.18
            pylon_seat_z = soffit_z - bearing_h
            cb_top_z = pylon_seat_z - cb_ped_h
            cb_depth = max(1.85, girder_d * 0.85)
            cb_span_y = max(deck_w + 1.2, (leg_off_abs - leg_dy * 0.45) * 2.0)
            objs.append(
                prim_box(
                    f"pylon_crossbeam_lower_{py_i+1}",
                    "pier_caps",
                    (px, py, cb_top_z - cb_depth * 0.5),
                    (2.55, cb_span_y, cb_depth),
                    rotation_z_deg=pb,
                    meta={"pylon_deck_crossbeam": True, "z_top": round(cb_top_z, 4)},
                )
            )
            if spec.layers.include_rebar_detail:
                objs.append(
                    build_batched_rebar_cage(
                        f"pylon_crossbeam_lower_rebar_{py_i+1}",
                        (px, py, cb_top_z - cb_depth * 0.5),
                        (2.35, cb_span_y - 0.25, cb_depth - 0.16),
                        rotation_z_deg=pb,
                        cover_m=0.05,
                        design_forces=cap_design_forces,
                    )
                )
            objs.extend(
                build_bearing_pedestal_and_shear_keys(
                    f"pylon_support_{py_i+1}",
                    (px, py, pylon_seat_z),
                    deck_w,
                    bearing_h,
                    bearing_offsets=cs_g_offs,
                    girder_pitch_deg=pitch_at_station(pst),
                    ped_h=cb_ped_h,
                    include_shear_keys=True,
                    rotation_z_deg=pb,
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )

            # 2c. Twin H-Frame Pylon Tower Legs + Base Pedestal Plinths + Starter Dowel Couplers + Stay-Cable Semi-Fan
            z_anc_top = pylon_top - 2.6
            anc_step_z = max(1.25, min(2.15, (pylon_rise * 0.34) / max(1, n_stay_pairs - 1)))
            z_anc_bot = z_anc_top - (n_stay_pairs - 1) * anc_step_z
            z_box_bot = z_anc_bot - 0.95
            z_box_top = z_anc_top + 0.95
            strand_n = 43 if ref_main_span >= 220.0 else 31

            for s_i, side in enumerate((-1.0, 1.0)):
                tx, ty = _off_pt(px, py, pb, side * leg_off_abs)
                # Flared concrete pylon base pedestal plinth seated dead-flush on pile cap at gz
                objs.append(
                    prim_box(
                        f"pylon_base_plinth_{py_i+1}_{s_i+1}",
                        "piers",
                        (tx, ty, gz + 0.90),
                        (leg_dx + 0.85, leg_dy + 0.85, 1.80),
                        rotation_z_deg=pb,
                        meta={"pylon_base_plinth": True, "z_bottom": round(gz, 4)},
                    )
                )
                objs.append(
                    prim_box(
                        f"pylon_leg_{py_i+1}_{s_i+1}",
                        "piers",
                        (tx, ty, (gz + pylon_top) * 0.5),
                        (leg_dx, leg_dy, pylon_top - gz),
                        rotation_z_deg=pb,
                        meta={"pylon_tower_leg": True, "z_bottom": round(gz, 4), "z_top": round(pylon_top, 4)},
                    )
                )
                # Sculpted pylon crown cap + stainless lightning/aviation beacon finial
                objs.append(
                    prim_box(
                        f"pylon_crown_cap_{py_i+1}_{s_i+1}",
                        "pier_caps",
                        (tx, ty, pylon_top + 0.45),
                        (leg_dx + 0.24, leg_dy + 0.24, 0.90),
                        rotation_z_deg=pb,
                        meta={"pylon_crown_cap": True},
                    )
                )
                objs.append(
                    prim_cylinder(
                        f"pylon_beacon_mast_{py_i+1}_{s_i+1}",
                        "lighting",
                        (tx, ty, pylon_top + 0.90),
                        (tx, ty, pylon_top + 3.10),
                        0.065,
                        quantity_included=False,
                        meta={"aviation_beacon_finial": True},
                    )
                )
                if spec.layers.include_rebar_detail:
                    objs.append(
                        build_batched_rebar_cage(
                            f"pylon_leg_rebar_{py_i+1}_{s_i+1}",
                            (tx, ty, (gz + pylon_top) * 0.5),
                            (leg_dx, leg_dy, pylon_top - gz),
                            rotation_z_deg=pb,
                            cover_m=0.06,
                            include_l_hooks=True,
                            bar_dia_mm=32,
                            stirrup_dia_mm=12,
                            design_forces=pier_design_forces,
                        )
                    )
                    # 12xM36 high-strength pylon-base threaded starter bar couplers anchoring tower leg into pile cap
                    p_dowels: list[dict[str, Any]] = []
                    brad_p = math.radians(pb)
                    cp, sp = math.cos(brad_p), math.sin(brad_p)
                    for dx_l in (-leg_dx * 0.36, 0.0, leg_dx * 0.36):
                        for dy_l in (-leg_dy * 0.36, -leg_dy * 0.12, leg_dy * 0.12, leg_dy * 0.36):
                            wx_d = round(tx + dx_l * cp - dy_l * sp, 3)
                            wy_d = round(ty + dx_l * sp + dy_l * cp, 3)
                            p_dowels.append({"kind": "cylinder", "start": [wx_d, wy_d, round(gz - 0.85, 3)], "end": [wx_d, wy_d, round(gz + 1.15, 3)], "radius_m": 0.022})
                            p_dowels.append({"kind": "cylinder", "start": [wx_d, wy_d, round(gz - 0.04, 3)], "end": [wx_d, wy_d, round(gz + 0.08, 3)], "radius_m": 0.034})
                    objs.append(
                        prim_box(
                            f"pylon_base_couplers_{py_i+1}_{s_i+1}",
                            "bolts_fasteners",
                            (tx, ty, gz + 0.15),
                            (leg_dx, leg_dy, 2.0),
                            rotation_z_deg=pb,
                            quantity_included=False,
                            meta={
                                "batched_segments": p_dowels,
                                "anchor_bolt_group": True,
                                "bolt_count": len(p_dowels) // 2,
                                "bolt_dia_mm": 36,
                                "bolt_grade": "ISO 15835 Gr.500 Pylon Splice Coupler",
                                "fastener_spec": "M36 High-Tensile Pylon-to-Pile-Cap Mechanical Splice Coupler & Anchor Dowel",
                                "fastener_role": "Pylon Tower Base Moment Continuity Anchorage to Pile Cap",
                                "nut_washer_sets": len(p_dowels) // 2,
                            },
                        )
                    )

                # Build balanced fore-stay & back-stay cables + deck outrigger delta-brackets + pylon saddle terminations
                leg_terminations: list[tuple[float, float, tuple[float, float, float]]] = []
                brad_p = math.radians(pb)
                cp, sp = math.cos(brad_p), math.sin(brad_p)
                half_face_x = (leg_dx + 0.14) * 0.5 + 0.02

                for k in range(1, n_stay_pairs + 1):
                    # k=1 is highest/longest cable, k=n_stay_pairs is lowest/innermost cable -> true parallel/semi-fan geometry (ZERO crossing even within a fan!)
                    frac = (n_stay_pairs - k) / max(1, n_stay_pairs - 1)
                    reach = min_cable_reach + frac * (max_cable_reach - min_cable_reach)
                    z_pylon_anc = z_anc_top - (k - 1) * anc_step_z
                    for d_sign in (-1.0, 1.0):
                        ast = round(max(6.0, min(length_m - 6.0, pst + d_sign * reach)), 3)
                        stay_deck_stations.add(ast)
                        ax, ay, ab = sample_station(points, ast)
                        # Pylon front anchor face point (strictly on the cable-facing wall, NEVER protruding through back face!)
                        pylon_face_pt = (
                            round(tx + (d_sign * half_face_x) * cp, 3),
                            round(ty + (d_sign * half_face_x) * sp, 3),
                            round(z_pylon_anc, 3),
                        )
                        # Outer face of edge plate girder at station ast; outrigger reaches past deck edge (deck_w*0.5 + 0.45m) beneath cantilever soffit
                        girder_outer_off = deck_w * 0.36 + cs_flange_w * 0.5
                        outreach_m = max(0.95, (deck_w * 0.5 + 0.45) - girder_outer_off)
                        gx_att, gy_att = _off_pt(ax, ay, ab, side * girder_outer_off)
                        girder_att_pt = (gx_att, gy_att, round(super_base_z(ast) + girder_d * 0.44, 3))
                        anc_objs, deck_socket_pt = build_stay_cable_deck_anchorage(
                            f"stay_deck_anc_{py_i+1}_{s_i+1}_{k}_{int(d_sign>0)}",
                            girder_att_pt,
                            pylon_face_pt,
                            side_sign=side,
                            bearing_deg=ab,
                            girder_d=girder_d,
                            outreach_m=outreach_m,
                            strand_count=strand_n,
                        )
                        objs.extend(anc_objs)
                        # High-tensile HDPE-sheathed multi-strand stay cable connecting pylon trumpet collar to deck damper socket
                        dx_c = deck_socket_pt[0] - pylon_face_pt[0]
                        dy_c = deck_socket_pt[1] - pylon_face_pt[1]
                        dz_c = deck_socket_pt[2] - pylon_face_pt[2]
                        dist_c = max(1.0, math.sqrt(dx_c * dx_c + dy_c * dy_c + dz_c * dz_c))
                        pylon_collar_pt = (
                            round(pylon_face_pt[0] + (dx_c / dist_c) * 0.34, 3),
                            round(pylon_face_pt[1] + (dy_c / dist_c) * 0.34, 3),
                            round(pylon_face_pt[2] + (dz_c / dist_c) * 0.34, 3),
                        )
                        objs.append(
                            prim_cylinder(
                                f"stay_cable_{py_i+1}_{s_i+1}_{k}_{int(d_sign>0)}",
                                "cables",
                                pylon_collar_pt,
                                deck_socket_pt,
                                0.082,
                                meta={
                                    "stay_cable": True,
                                    "pylon_index": py_i + 1,
                                    "cable_pair": k,
                                    "direction_sign": int(d_sign),
                                    "deck_station_m": ast,
                                    "strand_count": strand_n,
                                },
                            )
                        )
                        leg_terminations.append((z_pylon_anc, d_sign, deck_socket_pt))

                objs.extend(
                    build_pylon_cable_saddle_box(
                        f"pylon_anchor_box_{py_i+1}_{s_i+1}",
                        (tx, ty),
                        z_box_bot,
                        z_box_top,
                        leg_terminations,
                        leg_size_xy=(leg_dx, leg_dy),
                        bearing_deg=pb,
                        strand_count=strand_n,
                    )
                )

            # Upper & mid-height portal cross-beams spanning strictly between inner faces of the twin pylon legs
            inner_span_y = max(2.0, leg_off_abs * 2.0 - leg_dy)
            z_top_strut = pylon_top - 1.25
            z_mid_strut = dz_deck + max(8.0, (z_box_bot - dz_deck) * 0.52)
            objs.append(prim_box(f"pylon_crossbeam_top_{py_i+1}", "pier_caps", (px, py, z_top_strut), (1.55, inner_span_y, 1.45), rotation_z_deg=pb, meta={"pylon_upper_strut": True}))
            objs.append(prim_box(f"pylon_crossbeam_mid_{py_i+1}", "pier_caps", (px, py, z_mid_strut), (1.42, inner_span_y, 1.30), rotation_z_deg=pb, meta={"pylon_mid_strut": True}))

        # 3. Transverse steel I-section floor beams (ISMB 550) + bolted M22 HSFG girder clip connections at every stay-cable anchor station & intermediate deck panels
        fb_span_y = abs(cs_g_offs[-1] - cs_g_offs[0])
        panel_step = max(8.0, min(14.0, length_m / 65.0))
        extra_fb_sts = [round(i * panel_step, 3) for i in range(1, int(length_m // panel_step) + 1)]
        all_fb_sts: list[float] = []
        for cand_st in sorted(stay_deck_stations.union(extra_fb_sts)):
            if cand_st <= 2.5 or cand_st >= length_m - 2.5:
                continue
            if any(abs(cand_st - ex) < 3.2 for ex in all_fb_sts):
                continue
            all_fb_sts.append(cand_st)
        for fb_i, fst in enumerate(all_fb_sts):
            fx, fy, fb_b = sample_station(points, fst)
            fb_cz = super_base_z(fst) + girder_d * 0.56
            objs.append(
                build_i_section_member(
                    f"cs_floor_beam_{fb_i+1}",
                    "beams",
                    (fx, fy, fb_cz),
                    fb_span_y,
                    0.55,
                    0.24,
                    axis="Y",
                    rotation_z_deg=fb_b,
                    section_label="ISMB 550",
                )
            )
            if spec.layers.include_rebar_detail:
                objs.extend(
                    build_floor_beam_girder_connection(
                        f"cs_fb_conn_{fb_i+1}",
                        (fx, fy, fb_cz),
                        cs_g_offs,
                        0.55,
                        bearing_deg=fb_b,
                    )
                )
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
        # bridge_i_girder / flyover_viaduct — true welded 12-point steel plate girders + composite shear studs + web stiffeners & X-type cross-frames
        g_offs = support_bearing_offsets
        flange_w = 0.52
        for gi, gy in enumerate(g_offs):
            for box_obj in _off_boxes(f"girder_{gi+1}", "girders", segments, flange_w, girder_d, offset_m=gy, z_fn=lambda seg: super_base_z(seg["station_m"]) + girder_d / 2, z_at_station=super_base_z):
                pitch = box_obj["rotation_deg"][1] if "rotation_deg" in box_obj else 0.0
                objs.append(
                    build_i_section_member(
                        box_obj["name"],
                        "girders",
                        tuple(box_obj["center"]),
                        box_obj["size"][0],
                        girder_d,
                        flange_w,
                        axis="X",
                        web_thk=0.022,
                        flange_thk=0.042,
                        rotation_z_deg=box_obj.get("rotation_z_deg", 0.0),
                        pitch_deg=pitch,
                        section_label=f"WPG-{int(round(girder_d * 1000))}",
                    )
                )
            # Composite headed Nelson shear studs along every plate girder top flange into the RCC deck slab
            if spec.layers.include_rebar_detail:
                for si in range(len(stations) - 1):
                    st_a, st_b = stations[si], stations[si + 1]
                    xa, ya, ba = sample_station(points, st_a)
                    xb, yb, bb = sample_station(points, st_b)
                    sxa, sya = _off_pt(xa, ya, ba, gy)
                    sxb, syb = _off_pt(xb, yb, bb, gy)
                    objs.append(
                        build_composite_shear_studs(
                            f"girder_{gi+1}_shear_studs_s{si+1}",
                            (sxa, sya, super_base_z(st_a) + girder_d),
                            (sxb, syb, super_base_z(st_b) + girder_d),
                            spacing_m=0.95,
                            stud_height_m=0.14,
                            twin_row_offset_m=0.09,
                        )
                    )
        # Intermediate vertical web stiffeners + X-type steel cross-frame diaphragms every ~5.0m - 6.0m + bolted field splices at 0.25 * span
        for si in range(len(stations) - 1):
            span_len = max(6.0, stations[si + 1] - stations[si])
            n_intervals = max(4, min(14, int(round(span_len / 5.5))))
            for cf_i in range(1, n_intervals):
                frac = cf_i / n_intervals
                st_cf = stations[si] + frac * span_len
                mx, my, mb = sample_station(points, st_cf)
                objs.extend(
                    build_plate_girder_stiffeners_and_crossframe(
                        f"mid_cross_frame_{si+1}_{cf_i}",
                        (mx, my, super_base_z(st_cf) + girder_d * 0.5),
                        g_offs,
                        girder_d,
                        bearing_deg=mb,
                        is_support=False,
                    )
                )
            # Bolted web & flange field splice plates + HSFG bolts at 0.25 * span contraflexure points
            if spec.layers.include_rebar_detail:
                st_sp = stations[si] + 0.25 * span_len
                spx, spy, spb = sample_station(points, st_sp)
                sp_cz = super_base_z(st_sp) + girder_d * 0.5
                for gi, gy in enumerate(g_offs):
                    gx, gy_w = _off_pt(spx, spy, spb, gy)
                    objs.extend(
                        build_plate_girder_field_splice(
                            f"girder_{gi+1}_splice_s{si+1}",
                            (gx, gy_w, sp_cz),
                            girder_d,
                            flange_w,
                            bearing_deg=spb,
                        )
                    )
        # Heavy bearing stiffeners + end cross-frames at every pier & abutment support station
        for idx_s, st_sup in enumerate(stations):
            sx, sy, sb = sample_station(points, st_sup)
            objs.extend(
                build_plate_girder_stiffeners_and_crossframe(
                    f"support_cross_frame_{idx_s+1}",
                    (sx, sy, super_base_z(st_sup) + girder_d * 0.5),
                    g_offs,
                    girder_d,
                    bearing_deg=sb,
                    is_support=True,
                )
            )

    # Piers, L-shaped bridge-seat abutments, wingwalls, girder-aligned bearings, diaphragms, foundations, rebar, clamped drainage, expansion joints, lighting
    max_b_off = max(abs(y) for y in support_bearing_offsets) if support_bearing_offsets else deck_w * 0.36
    cap_span_w = max(deck_w * 0.96, max_b_off * 2.0 + 2.2)
    for idx, st in enumerate(stations):
        px, py, bearing = sample_station(points, st)
        gz = _ground_z(elevation_profile, st)
        is_end = idx == 0 or idx == len(stations) - 1
        rad = math.radians(bearing)
        nx, ny = -math.sin(rad), math.cos(rad)
        local_clear = super_base_z(st) - bearing_h - gz
        ped_h = 0.22
        seat_z = gz + local_clear
        shelf_top_z = seat_z - ped_h
        if is_end:
            # True L-shaped Bridge-Seat Abutment: Stem wall rising from pile cap (gz) to bearing shelf (shelf_top_z),
            # carrying girder-aligned Pot-PTFE bearings & anchor bolts, backed by full-height dirt backwall, wingwalls & approach embankment
            stem_h = max(1.1, shelf_top_z - gz)
            stem_cz = gz + stem_h * 0.5
            ab_top = deck_top_z(st)
            ab_full_h = max(2.2, ab_top - gz)
            objs.append(
                prim_box(
                    f"abutment_{idx+1}",
                    "abutments",
                    (px, py, stem_cz),
                    (2.45, cap_span_w, stem_h),
                    rotation_z_deg=bearing,
                    meta={"bridge_seat_abutment": True, "z_bottom": round(gz, 4), "z_shelf_top": round(shelf_top_z, 4)},
                )
            )
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat(f"abutment_rebar_{idx+1}", (px, py, stem_cz), (2.45, cap_span_w, stem_h), rotation_z_deg=bearing, cover_m=0.05, max_bars_per_dir=8))
            outward_x = -1.0 if idx == 0 else 1.0
            ej_x = px + math.cos(rad) * outward_x * 0.48
            ej_y = py + math.sin(rad) * outward_x * 0.48
            objs.extend(build_modular_expansion_joint(f"expansion_joint_{idx+1}", (ej_x, ej_y, ab_top), deck_w, rotation_z_deg=bearing))
            objs.extend(
                build_approach_slab_and_embankment(
                    f"approach_{idx+1}",
                    (px, py),
                    ab_top,
                    gz,
                    deck_w,
                    outward_x,
                    shelf_top_z=shelf_top_z,
                    rotation_z_deg=bearing,
                    include_rebar=spec.layers.include_rebar_detail,
                )
            )
            for s_tag, sign in (("left", 1.0), ("right", -1.0)):
                wx, wy = px + nx * sign * (deck_w / 2 + 0.65), py + ny * sign * (deck_w / 2 + 0.65)
                w_dir = -1.0 if idx == 0 else 1.0
                wing_cz = gz + ab_full_h * 0.5
                wing_elev = [
                    (0.0, -ab_full_h * 0.5),
                    (w_dir * 5.2, -ab_full_h * 0.5),
                    (w_dir * 5.2, -ab_full_h * 0.5 + max(0.85, ab_full_h * 0.30)),
                    (0.0, ab_full_h * 0.5 + 0.25),
                ]
                if w_dir < 0:
                    wing_elev = list(reversed(wing_elev))
                objs.append(prim_extrusion(f"wingwall_{s_tag}_{idx+1}", "wingwalls", wing_elev, 0.55, center=(wx, wy, wing_cz), rotation_deg=(90.0, 0.0, bearing), meta={"sloped_wingwall": True}))
                if spec.layers.include_rebar_detail:
                    objs.append(build_rebar_mat(f"wingwall_{s_tag}_rebar_{idx+1}", (wx + w_dir * math.cos(rad) * 2.0, wy + w_dir * math.sin(rad) * 2.0, gz + ab_full_h * 0.38), (3.8, 0.55, ab_full_h * 0.68), rotation_z_deg=bearing, cover_m=0.05, max_bars_per_dir=5))
            objs.extend(build_foundation_assembly(f"abut_fd_{idx+1}", spec.foundation_type, (px, py), gz, (5.2, cap_span_w + 1.0), fd_depth, rotation_z_deg=bearing, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=dims.piles_per_cap, include_rebar=spec.layers.include_rebar_detail))
        elif local_clear >= 1.2:
            # Exact zero-gap vertical load-path stack:
            # soffit_z = super_base_z(st) -> bearing_top = soffit_z -> seat_z = soffit_z - bearing_h
            # -> pedestal rises 0.22m above pier_cap_top -> pier_cap_top = seat_z - 0.22 -> col_top = pier_cap_top - cap_depth_center
            pier_cap_top_z = shelf_top_z
            cap_depth_c = 1.35 if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch") else 0.98
            cap_depth_t = 0.72 if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch") else 0.98
            col_radius = 0.80
            col_off = max(deck_w * 0.24, 1.8)
            col_top = pier_cap_top_z - cap_depth_c
            if col_top - gz > 0.3:
                for s_tag, sign in (("l", 1.0), ("r", -1.0)):
                    cx, cy = px + nx * sign * col_off, py + ny * sign * col_off
                    objs.extend(build_chamfered_pier_column(f"pier_{idx+1}_{s_tag}", (cx, cy), gz, col_top, col_radius, rotation_z_deg=bearing, include_cap_bolts=spec.layers.include_rebar_detail))
                    if spec.layers.include_rebar_detail:
                        objs.append(build_circular_column_cage(f"pier_{idx+1}_rebar_{s_tag}", (cx, cy), gz, col_top, col_radius - 0.02, cover_m=0.05, starter_dowel_m=0.55, has_structural_analysis_forces=True, design_forces=pier_design_forces))
            if spec.archetype in ("bridge_box_girder", "bridge_cable_stayed", "bridge_arch"):
                # Guarantee flat bottom soffit table extends past outer edge of flared pier column capitals (col_off + col_radius*1.25) -> 0.0mm air gap!
                cap_center_z = pier_cap_top_z - 0.42 * cap_depth_c
                objs.append(
                    build_sculpted_hammerhead_pier_cap(
                        f"pier_cap_{idx+1}",
                        (px, py, cap_center_z),
                        cap_span_w,
                        thickness_x=2.50,
                        depth_center=cap_depth_c,
                        depth_tip=cap_depth_t,
                        min_flat_half_width=col_off + col_radius * 1.26,
                        rotation_z_deg=bearing,
                    )
                )
            else:
                cap_center_z = pier_cap_top_z - cap_depth_c * 0.5
                objs.append(prim_box(f"pier_cap_{idx+1}", "pier_caps", (px, py, cap_center_z), (2.45, cap_span_w, cap_depth_c), rotation_z_deg=bearing))
            if spec.layers.include_rebar_detail:
                rebar_h = max(0.38, cap_depth_t - 0.12)
                rebar_cz = pier_cap_top_z - 0.06 - rebar_h * 0.5
                objs.append(build_batched_rebar_cage(f"pier_cap_rebar_{idx+1}", (px, py, rebar_cz), (2.25, cap_span_w * 0.92, rebar_h), rotation_z_deg=bearing, cover_m=0.045, design_forces=cap_design_forces))
            objs.extend(build_foundation_assembly(f"pier_fd_{idx+1}", spec.foundation_type, (px, py), gz, (6.2, max(6.4, cap_span_w * 0.88)), fd_depth, rotation_z_deg=bearing, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=dims.piles_per_cap, include_rebar=spec.layers.include_rebar_detail))
            objs.extend(build_scour_riprap_apron(f"pier_scour_{idx+1}", (px, py), gz, (6.2, max(6.4, cap_span_w * 0.88)), rotation_z_deg=bearing))
            if spec.layers.include_outer_finishes and col_top - gz > 0.8:
                objs.extend(
                    build_pier_drainage_assembly(
                        f"pier_drain_{idx+1}",
                        (px, py),
                        deck_top_z(st),
                        col_top,
                        gz,
                        deck_w,
                        col_off,
                        col_radius,
                        side_sign=1.0 if idx % 2 == 1 else -1.0,
                        rotation_z_deg=bearing,
                    )
                )
        else:
            # Low approach sleeper / embankment tie-in beam
            objs.append(prim_box(f"pier_cap_{idx+1}", "pier_caps", (px, py, shelf_top_z - 0.375), (2.2, cap_span_w, 0.75), rotation_z_deg=bearing))

        # Girder-aligned Pot-PTFE bearings, grout pads, M30 anchor bolts, pitch-matched sole plates, M24 HSFG bolts & pier-flush seismic shear keys at EVERY pier AND abutment
        if local_clear >= 0.4:
            local_gd = girder_d_at(st)
            if spec.archetype == "bridge_box_girder":
                st_lo = max(0.0, st - 0.40)
                st_hi = min(length_m, st + 0.40)
                p_loc = pitch_at_station(st)
                cos_loc = max(0.80, math.cos(math.radians(p_loc)))
                soffit_top_across = max(super_base_z(st_lo), super_base_z(st), super_base_z(st_hi)) + 0.15 + 0.15 / cos_loc
                deck_bot_across = min(deck_center_z(st_lo), deck_center_z(st), deck_center_z(st_hi)) - (deck_thk * 0.5) / cos_loc
                diaph_bot = soffit_top_across + 0.05
                diaph_h = max(0.45, deck_bot_across - 0.05 - diaph_bot)
                diaph_cz = diaph_bot + diaph_h * 0.5
                objs.extend(
                    build_pier_diaphragm_with_manhole(
                        f"diaphragm_{idx+1}",
                        (px, py, diaph_cz),
                        max(4.2, deck_w * 0.56) * 0.64,
                        diaph_h,
                        thickness_x=0.50,
                        rotation_z_deg=bearing,
                        include_rebar=spec.layers.include_rebar_detail,
                    )
                )
            elif spec.archetype not in ("bridge_i_girder", "flyover_viaduct", "bridge_cable_stayed"):
                objs.append(prim_box(f"diaphragm_{idx+1}", "diaphragms", (px, py, super_base_z(st) + local_gd / 2), (0.38, deck_w * 0.78, local_gd * 0.82), rotation_z_deg=bearing))
            objs.extend(
                build_bearing_pedestal_and_shear_keys(
                    f"support_{idx+1}",
                    (px, py, seat_z),
                    deck_w,
                    bearing_h,
                    bearing_offsets=support_bearing_offsets,
                    girder_pitch_deg=pitch_at_station(st),
                    ped_h=ped_h,
                    include_shear_keys=True,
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
            side = 1.0 if li % 2 == 0 else -1.0
            lx, ly = _off_pt(px, py, bearing, side * (deck_w / 2 - 0.15))
            tz = deck_top_z(st)
            objs.extend(
                build_bridge_light_pole_assembly(
                    f"light_mast_{li+1}",
                    (lx, ly, tz + 0.95),
                    side_sign=side,
                    rotation_z_deg=bearing,
                )
            )

    return objs, {"pier_count": len(stations) + len(pylon_sts), "length_m": round(length_m, 2), "archetype": spec.archetype, "solved_physics": bridge_phys}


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

    soil_kpa = float(spec.soil_bearing_kpa or 200.0)
    wind_ms = float(spec.wind_speed_ms or 44.0)
    if is_shed:
        bld_phys = size_peb_portal_physics(
            span_m=max(w, d),
            bays=max(1, bx - 1),
            bay_spacing_m=dims.bay_spacing_x_m or 6.0,
            eave_height_m=floor_h,
            wind_speed_ms=wind_ms,
            soil_bearing_kpa=soil_kpa,
        )
        col_forces = None
        beam_forces = None
        fdn_forces = None
        raw_fdn_side = float((bld_phys.get("footing_size_m") or (2.4, 2.4, 0.6))[0])
        fdn_thk = float((bld_phys.get("footing_size_m") or (2.4, 2.4, 0.6))[2])
        bp_cfg = {
            "n_bolts": max(6, int(bld_phys.get("n_bolts", 6))),
            "bolt_dia_mm": bld_phys.get("bolt_dia_mm", 24),
            "plate_thk_mm": round(float(bld_phys.get("baseplate_thk_m", 0.032)) * 1000.0, 1),
        }
    else:
        bld_phys = size_rcc_frame_physics(
            width_m=w,
            depth_m=d,
            bays_x=max(1, bx - 1),
            bays_y=max(1, by - 1),
            stories=floors,
            floor_height_m=floor_h,
            soil_bearing_kpa=soil_kpa,
            wind_speed_ms=wind_ms,
            seismic_zone=str(spec.seismic_zone or "III"),
            live_load_kpa=float(spec.live_load_kpa or 3.0),
            concrete_grade=spec.materials.concrete_grade or "M30",
            rebar_grade=spec.materials.rebar_grade or "Fe500",
        )
        col_forces = (bld_phys.get("design_forces") or {}).get("column")
        beam_forces = (bld_phys.get("design_forces") or {}).get("beam")
        fdn_forces = (bld_phys.get("design_forces") or {}).get("footing")
        raw_fdn_side = float((bld_phys.get("footing_plan_m") or (2.4, 2.4))[0])
        fdn_thk = float(bld_phys.get("footing_thickness_m") or 0.60)
        bp_cfg = {"n_bolts": 6, "bolt_dia_mm": 24, "plate_thk_mm": 32.0}

    objs: list[dict[str, Any]] = []
    # Tier 1: Subsurface & Foundations
    if spec.foundation_type in ("raft", "pile_group"):
        objs.extend(build_foundation_assembly("bld_fd", spec.foundation_type, (0.0, 0.0), 0.0, (w + 1.5, d + 1.5), dims.foundation_depth_m, footing_thickness_m=fdn_thk, pile_diameter_m=dims.pile_diameter_m, piles_per_cap=9, include_rebar=spec.layers.include_rebar_detail, design_forces=fdn_forces))
    else:
        min_bay_m = min(w / max(1, bx - 1), d / max(1, by - 1))
        fdn_side = round(min(max(2.2, raw_fdn_side), max(1.6, min_bay_m * 0.78)), 2)
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                objs.extend(build_foundation_assembly(f"col_fd_{i}_{j}", "stepped_footing", (x, y), 0.0, (fdn_side, fdn_side), dims.foundation_depth_m, footing_thickness_m=fdn_thk, include_rebar=spec.layers.include_rebar_detail, design_forces=fdn_forces))

    # Perimeter & interior plinth beams at z = -0.22 + internal plinth beam rebar cages
    for y in (ys[0], ys[-1]):
        objs.append(prim_box(f"plinth_x_{round(y,1)}", "plinth_beams", (0.0, y, -0.22), (w, 0.35, 0.45)))
        if spec.layers.include_rebar_detail:
            objs.append(build_batched_rebar_cage(f"plinth_x_rebar_{round(y,1)}", (0.0, y, -0.22), (w, 0.35, 0.45), cover_m=0.04, bar_radius_m=0.016))
    for x in (xs[0], xs[-1]):
        objs.append(prim_box(f"plinth_y_{round(x,1)}", "plinth_beams", (x, 0.0, -0.22), (0.35, d, 0.45)))
        if spec.layers.include_rebar_detail:
            objs.append(build_batched_rebar_cage(f"plinth_y_rebar_{round(x,1)}", (x, 0.0, -0.22), (0.35, d, 0.45), cover_m=0.04, bar_radius_m=0.016))

    is_steel_frame = spec.archetype == "building_steel_frame"
    col_layer = "steel" if spec.archetype in ("building_steel_frame", "industrial_truss_shed") else "columns"
    beam_layer = "steel" if spec.archetype in ("building_steel_frame", "industrial_truss_shed") else "beams"
    col_sz = 0.48 if floors >= 5 else 0.40
    steel_col_d = 0.45 if floors >= 5 else 0.38
    steel_col_bf = 0.30 if floors >= 5 else 0.26
    steel_beam_d = 0.48
    steel_beam_bf = 0.24

    rot_deg = float(dims.site_bearing_deg or 0.0)
    sc = spec.site_constraints
    _card_vecs = {"N": (0.0, 1.0), "E": (1.0, 0.0), "S": (0.0, -1.0), "W": (-1.0, 0.0)}

    def _to_local_face(world_cardinal: str | None) -> tuple[str, float, float]:
        if not world_cardinal or world_cardinal.upper() not in _card_vecs:
            return ("S", 0.0, -1.0)
        wx, wy = _card_vecs[world_cardinal.upper()]
        rad_inv = math.radians(-rot_deg)
        lx = wx * math.cos(rad_inv) - wy * math.sin(rad_inv)
        ly = wx * math.sin(rad_inv) + wy * math.cos(rad_inv)
        if abs(ly) >= abs(lx):
            return ("N" if ly >= 0 else "S", lx, ly)
        return ("E" if lx >= 0 else "W", lx, ly)

    front_face, _, _ = _to_local_face(sc.primary_frontage_side) if sc.primary_frontage_side else ("S", 0.0, -1.0)
    _, core_lx, core_ly = _to_local_face(sc.service_core_side) if sc.service_core_side else ("C", 0.0, 0.0)
    core_dx = round(core_lx * min(w * 0.22, 4.2), 2) if sc.service_core_side else 0.0
    core_dy = round(core_ly * min(d * 0.22, 4.2), 2) if sc.service_core_side else 0.0
    shaded_local_faces = {_to_local_face(s)[0] for s in (sc.solar_shading_sides or [])}

    massing = dims.massing_style if not is_shed else "rectangular"
    # Tier 2 + Tier 3 + Tier 4: Floors, columns, beams, shear core, stairs, rebar cages / LOD 400 steel connections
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
            active_cols: list[tuple[int, int, float, float]] = []
            for i, x in enumerate(xs):
                for j, y in enumerate(ys):
                    if is_tower and (abs(x) > fw / 2 + 0.2 or abs(y) > fd_m / 2 + 0.2):
                        continue
                    if massing == "l_shape" and x > w * 0.05 and y > d * 0.05:
                        continue
                    if massing == "courtyard" and bx >= 4 and by >= 4 and 0 < i < bx - 1 and 0 < j < by - 1:
                        continue
                    active_cols.append((i, j, x, y))
                    if is_steel_frame:
                        col_z_start = z0
                        if f == 0:
                            bp_objs, col_z_start = build_column_baseplate_assembly(
                                f"col_bp_{i}_{j}",
                                (x, y),
                                0.0,
                                steel_col_d,
                                steel_col_bf,
                                n_bolts=6,
                                bolt_dia_mm=24,
                            )
                            objs.extend(bp_objs)
                        col_len = max(0.5, (z0 + floor_h) - col_z_start)
                        objs.append(
                            build_i_section_member(
                                f"col_f{f+1}_{i}_{j}",
                                col_layer,
                                (x, y, round(col_z_start + col_len * 0.5, 4)),
                                col_len,
                                steel_col_d,
                                steel_col_bf,
                                axis="Z",
                                section_label="ISHB 450" if floors >= 5 else "ISHB 400",
                                meta={"z_bottom": round(col_z_start, 4), "z_top": round(z0 + floor_h, 4), "floor": f + 1},
                            )
                        )
                    else:
                        objs.append(prim_box(f"col_f{f+1}_{i}_{j}", col_layer, (x, y, z0 + floor_h / 2), (col_sz, col_sz, floor_h)))
                        if f > 0:
                            # Structural column drop-panel / capital at floor soffit
                            objs.append(prim_box(f"drop_panel_f{f+1}_{i}_{j}", "slabs", (x, y, z0 + floor_h - slab_thk - 0.14), (col_sz * 2.4, col_sz * 2.4, 0.18)))
                        if spec.layers.include_rebar_detail and col_layer == "columns":
                            objs.append(
                                build_batched_rebar_cage(
                                    f"col_rebar_f{f+1}_{i}_{j}",
                                    (x, y, z0 + floor_h / 2),
                                    (col_sz, col_sz, floor_h),
                                    cover_m=0.04,
                                    bar_radius_m=0.016,
                                    include_l_hooks=(f == 0),
                                    bar_dia_mm=20,
                                    stirrup_dia_mm=10,
                                    member_type="column",
                                    concrete_grade=spec.materials.concrete_grade,
                                    rebar_grade=spec.materials.rebar_grade,
                                    design_forces=col_forces,
                                )
                            )
            # Frame beams along X & Y + full beam flexural/stirrup cages OR true steel I-beams + moment connections + shear studs
            beam_top_z = z0 + floor_h - slab_thk
            beam_cz = round(beam_top_z - steel_beam_d * 0.5, 4)
            for j, y in enumerate(ys):
                if is_tower and abs(y) > fd_m / 2 + 0.2:
                    continue
                if is_steel_frame:
                    objs.append(
                        build_i_section_member(
                            f"beam_x_f{f+1}_{j}",
                            beam_layer,
                            (0.0, y, beam_cz),
                            fw,
                            steel_beam_d,
                            steel_beam_bf,
                            axis="X",
                            section_label="ISMB 450",
                        )
                    )
                    if spec.layers.include_rebar_detail:
                        objs.append(
                            build_composite_shear_studs(
                                f"beam_x_studs_f{f+1}_{j}",
                                (-fw * 0.48, y, beam_top_z),
                                (fw * 0.48, y, beam_top_z),
                                spacing_m=0.90,
                                stud_height_m=0.13,
                            )
                        )
                else:
                    objs.append(prim_box(f"beam_x_f{f+1}_{j}", beam_layer, (0.0, y, z0 + floor_h - 0.35), (fw, 0.32, 0.52)))
                    if spec.layers.include_rebar_detail and beam_layer == "beams":
                        objs.append(
                            build_batched_rebar_cage(
                                f"beam_x_rebar_f{f+1}_{j}",
                                (0.0, y, z0 + floor_h - 0.35),
                                (fw, 0.32, 0.52),
                                cover_m=0.035,
                                bar_radius_m=0.015,
                                member_type="beam",
                                concrete_grade=spec.materials.concrete_grade,
                                rebar_grade=spec.materials.rebar_grade,
                                design_forces=beam_forces,
                            )
                        )
            for i, x in enumerate(xs):
                if is_tower and abs(x) > fw / 2 + 0.2:
                    continue
                if is_steel_frame:
                    objs.append(
                        build_i_section_member(
                            f"beam_y_f{f+1}_{i}",
                            beam_layer,
                            (x, 0.0, beam_cz),
                            fd_m,
                            steel_beam_d,
                            steel_beam_bf,
                            axis="Y",
                            section_label="ISMB 450",
                        )
                    )
                    if spec.layers.include_rebar_detail:
                        objs.append(
                            build_composite_shear_studs(
                                f"beam_y_studs_f{f+1}_{i}",
                                (x, -fd_m * 0.48, beam_top_z),
                                (x, fd_m * 0.48, beam_top_z),
                                spacing_m=0.90,
                                stud_height_m=0.13,
                            )
                        )
                else:
                    objs.append(prim_box(f"beam_y_f{f+1}_{i}", beam_layer, (x, 0.0, z0 + floor_h - 0.35), (0.32, fd_m, 0.52)))
                    if spec.layers.include_rebar_detail and beam_layer == "beams":
                        objs.append(
                            build_batched_rebar_cage(
                                f"beam_y_rebar_f{f+1}_{i}",
                                (x, 0.0, z0 + floor_h - 0.35),
                                (0.32, fd_m, 0.52),
                                cover_m=0.035,
                                bar_radius_m=0.015,
                                member_type="beam",
                                concrete_grade=spec.materials.concrete_grade,
                                rebar_grade=spec.materials.rebar_grade,
                                design_forces=beam_forces,
                            )
                        )
            # Extended end-plate moment connections with HSFG bolts + column web continuity plates + perimeter X-bracing with corner gussets
            if is_steel_frame:
                if spec.layers.include_rebar_detail:
                    for ci, cj, cx, cy in active_cols:
                        dirs: list[tuple[str, float]] = []
                        if ci == 0:
                            dirs.append(("e", 1.0))
                        elif ci == len(xs) - 1:
                            dirs.append(("w", -1.0))
                        else:
                            dirs.extend([("w", -1.0), ("e", 1.0)])
                        for d_tag, s_dir in dirs:
                            objs.extend(
                                build_beam_column_connection(
                                    f"conn_x_{d_tag}_f{f+1}_{ci}_{cj}",
                                    (cx, cy, beam_cz),
                                    "X",
                                    s_dir,
                                    steel_col_d * 0.5,
                                    steel_beam_d,
                                    steel_beam_bf,
                                    include_continuity_plates=(d_tag != "w" or len(dirs) == 1),
                                )
                            )
                # Perimeter Concentric X-Bracing on south & north end bays per story + corner & center gusset plates
                if len(xs) >= 2 and not is_tower:
                    for b_tag, by_val in (("s", ys[0]), ("n", ys[-1])):
                        z_lo = z0 + (0.15 if f == 0 else 0.10)
                        z_hi = z0 + floor_h - steel_beam_d * 0.5
                        objs.append(prim_cylinder(f"frame_xbrace_{b_tag}_f{f+1}_a", "bracing", (xs[0], by_val, z_lo), (xs[1], by_val, z_hi), 0.085))
                        objs.append(prim_cylinder(f"frame_xbrace_{b_tag}_f{f+1}_b", "bracing", (xs[1], by_val, z_lo), (xs[0], by_val, z_hi), 0.085))
                        if spec.layers.include_rebar_detail:
                            for g_tag, gx, gz in (
                                ("bl", xs[0] + 0.24, z_lo + 0.18),
                                ("br", xs[1] - 0.24, z_lo + 0.18),
                                ("tl", xs[0] + 0.24, z_hi - 0.18),
                                ("tr", xs[1] - 0.24, z_hi - 0.18),
                                ("mid", (xs[0] + xs[1]) * 0.5, (z_lo + z_hi) * 0.5),
                            ):
                                objs.append(
                                    prim_box(
                                        f"frame_xbrace_gusset_{b_tag}_f{f+1}_{g_tag}",
                                        "gusset_plates",
                                        (gx, by_val, gz),
                                        (0.42, 0.022, 0.36),
                                        quantity_included=False,
                                        meta={"bracing_gusset": True, "steel_plate_kg": round(0.42 * 0.022 * 0.36 * STEEL_DENSITY_KG_M3, 1)},
                                    )
                                )
            # Stair flight per story (placed beside structural/service core zone)
            if spec.layers.include_stairs and f < floors:
                st_x = round(core_dx + fw * 0.16, 3) if sc.service_core_side else fw * 0.16
                st_y = round(core_dy - fd_m * 0.12, 3) if sc.service_core_side else -fd_m * 0.12
                objs.append(prim_box(f"stair_flight_{f+1}", "stairs", (st_x, st_y, z0 + floor_h / 2), (4.2, 2.0, floor_h * 0.55), rotation_deg=(0.0, -28.0, 0.0)))
        else:
            # LOD 400 Industrial Steel Truss Shed: H-section portal columns on bolted baseplates + welded eave haunches + Pratt trusses
            shed_col_d, shed_col_bf = 0.50, 0.30
            ridge_h = max(1.8, d * 0.12)
            for i, x in enumerate(xs):
                for side_tag, y in (("s", ys[0]), ("n", ys[-1])):
                    bp_objs, z_plate_top = build_column_baseplate_assembly(
                        f"portal_bp_{side_tag}_{i}",
                        (x, y),
                        0.0,
                        shed_col_d,
                        shed_col_bf,
                        n_bolts=int(bp_cfg.get("n_bolts", 6)),
                        bolt_dia_mm=int(bp_cfg.get("bolt_dia_mm", 24)),
                        plate_thk_m=float(bp_cfg.get("plate_thk_mm", 28.0)) / 1000.0,
                    )
                    objs.extend(bp_objs)
                    col_len = max(1.0, floor_h - z_plate_top)
                    objs.append(
                        build_i_section_member(
                            f"portal_col_{side_tag}_{i}",
                            col_layer,
                            (x, y, round(z_plate_top + col_len * 0.5, 4)),
                            col_len,
                            shed_col_d,
                            shed_col_bf,
                            axis="Z",
                            section_label="ISHB 450",
                            meta={"z_bottom": round(z_plate_top, 4), "z_top": round(floor_h, 4)},
                        )
                    )
                    # Bolted eave moment connection + welded tapered knee haunch
                    objs.extend(
                        build_beam_column_connection(
                            f"portal_eave_{side_tag}_{i}",
                            (x, y, floor_h - 0.16),
                            "Y",
                            1.0 if side_tag == "s" else -1.0,
                            shed_col_d * 0.5,
                            0.34,
                            0.20,
                            include_haunch=True,
                        )
                    )
                # True I-section bottom tie chord
                objs.append(
                    build_i_section_member(
                        f"truss_tie_{i}",
                        "trusses",
                        (x, 0.0, floor_h),
                        d,
                        0.30,
                        0.18,
                        axis="Y",
                        section_label="ISMB 300",
                    )
                )
                # Pitched top rafters
                objs.append(prim_cylinder(f"truss_rafter_l_{i}", "trusses", (x, ys[0], floor_h + 0.15), (x, 0.0, floor_h + ridge_h), 0.14))
                objs.append(prim_cylinder(f"truss_rafter_r_{i}", "trusses", (x, ys[-1], floor_h + 0.15), (x, 0.0, floor_h + ridge_h), 0.14))
                # Full Pratt truss web verticals & diagonal bracing members
                web_ks = (-0.375, -0.25, -0.125, 0.0, 0.125, 0.25, 0.375)
                for wk_idx, k in enumerate(web_ks):
                    z_top = floor_h + ridge_h * (1.0 - abs(k) * 2.0)
                    objs.append(prim_cylinder(f"truss_web_{i}_{int((k+1)*100)}", "trusses", (x, k * d, floor_h), (x, k * d, z_top), 0.085))
                    if wk_idx < len(web_ks) - 1:
                        k_next = web_ks[wk_idx + 1]
                        z_top_n = floor_h + ridge_h * (1.0 - abs(k_next) * 2.0)
                        if k < 0.0:
                            objs.append(prim_cylinder(f"truss_diag_{i}_{wk_idx}", "trusses", (x, k * d, floor_h), (x, k_next * d, z_top_n), 0.075))
                        else:
                            objs.append(prim_cylinder(f"truss_diag_{i}_{wk_idx}", "trusses", (x, k * d, z_top), (x, k_next * d, floor_h), 0.075))
                # Double-sided bolted gusset plates at eave left, eave right, quarter nodes & ridge apex splice
                if spec.layers.include_rebar_detail:
                    objs.extend(build_truss_node_gusset(f"gusset_eave_l_{i}", (x, ys[0], floor_h), rotation_z_deg=90.0, plate_w=0.62, plate_h=0.52, chord_half_w=0.12))
                    objs.extend(build_truss_node_gusset(f"gusset_eave_r_{i}", (x, ys[-1], floor_h), rotation_z_deg=90.0, plate_w=0.62, plate_h=0.52, chord_half_w=0.12))
                    objs.extend(build_truss_node_gusset(f"gusset_ridge_{i}", (x, 0.0, floor_h + ridge_h), rotation_z_deg=90.0, plate_w=0.72, plate_h=0.54, chord_half_w=0.12))
                    objs.extend(build_truss_node_gusset(f"gusset_qtr_l_{i}", (x, -d * 0.25, floor_h), rotation_z_deg=90.0, plate_w=0.52, plate_h=0.42, chord_half_w=0.11))
                    objs.extend(build_truss_node_gusset(f"gusset_qtr_r_{i}", (x, d * 0.25, floor_h), rotation_z_deg=90.0, plate_w=0.52, plate_h=0.42, chord_half_w=0.11))

    if is_shed:
        ridge_h = max(1.8, d * 0.12)
        # True 8-point C-channel roof purlins (ISMC 150) spaced at realistic ~1.8m - 2.2m intervals across both pitched slopes
        half_slope_horiz = max(3.0, d * 0.5)
        n_half_purlins = max(3, min(14, round(half_slope_horiz / 2.0)))
        purlin_fracs = [round(k * (0.46 / n_half_purlins), 4) for k in range(-n_half_purlins, n_half_purlins + 1)]
        for p_idx, py_frac in enumerate(purlin_fracs):
            py_off = py_frac * d
            pz = floor_h + ridge_h * (1.0 - abs(py_off) / (d * 0.5))
            objs.append(
                build_channel_section(
                    f"purlin_{p_idx+1}",
                    "beams",
                    (0.0, py_off, pz + 0.16),
                    w + 0.5,
                    0.18,
                    0.09,
                    axis="X",
                    section_label="ISMC 150",
                )
            )
        # Longitudinal eave struts + side-wall C-channel girts on south and north walls
        for s_tag, sy_val in (("s", ys[0]), ("n", ys[-1])):
            objs.append(
                build_channel_section(
                    f"eave_strut_{s_tag}",
                    "beams",
                    (0.0, sy_val, floor_h + 0.06),
                    w,
                    0.22,
                    0.10,
                    axis="X",
                    section_label="ISMC 200",
                )
            )
            for gi_z, gz_frac in enumerate((0.30, 0.62)):
                objs.append(
                    build_channel_section(
                        f"wall_girt_{s_tag}_{gi_z+1}",
                        "beams",
                        (0.0, sy_val + (-0.28 if s_tag == "s" else 0.28), floor_h * gz_frac),
                        w,
                        0.16,
                        0.08,
                        axis="X",
                        section_label="ISMC 150",
                    )
                )
        # Wall X-bracing on both south & north end bays + roof-plane wind X-bracing
        if len(xs) >= 2:
            objs.append(prim_cylinder("bay_brace_a", "bracing", (xs[0], ys[0], 0.3), (xs[1], ys[0], floor_h - 0.3), 0.08))
            objs.append(prim_cylinder("bay_brace_b", "bracing", (xs[1], ys[0], 0.3), (xs[0], ys[0], floor_h - 0.3), 0.08))
            objs.append(prim_cylinder("bay_brace_n_a", "bracing", (xs[0], ys[-1], 0.3), (xs[1], ys[-1], floor_h - 0.3), 0.08))
            objs.append(prim_cylinder("bay_brace_n_b", "bracing", (xs[1], ys[-1], 0.3), (xs[0], ys[-1], floor_h - 0.3), 0.08))
            # Roof-plane X-bracing in end bay (south and north slopes)
            objs.append(prim_cylinder("roof_brace_s_a", "bracing", (xs[0], ys[0], floor_h + 0.18), (xs[1], 0.0, floor_h + ridge_h), 0.065))
            objs.append(prim_cylinder("roof_brace_s_b", "bracing", (xs[1], ys[0], floor_h + 0.18), (xs[0], 0.0, floor_h + ridge_h), 0.065))
            objs.append(prim_cylinder("roof_brace_n_a", "bracing", (xs[0], ys[-1], floor_h + 0.18), (xs[1], 0.0, floor_h + ridge_h), 0.065))
            objs.append(prim_cylinder("roof_brace_n_b", "bracing", (xs[1], ys[-1], floor_h + 0.18), (xs[0], 0.0, floor_h + ridge_h), 0.065))
        # Overhead EOT crane-runway corbel brackets & crane runway I-beams for tall industrial bays (>= 7m)
        if floor_h >= 7.0:
            crane_z = round(floor_h * 0.72, 3)
            for s_tag, sy_val, inward in (("s", ys[0], 1.0), ("n", ys[-1], -1.0)):
                crane_y = round(sy_val + inward * 0.65, 3)
                objs.append(
                    build_i_section_member(
                        f"crane_runway_beam_{s_tag}",
                        "steel",
                        (0.0, crane_y, crane_z),
                        w,
                        0.42,
                        0.24,
                        axis="X",
                        section_label="ISMB 400 Crane Girder",
                        meta={"crane_runway": True},
                    )
                )
                for i, x in enumerate(xs):
                    objs.append(
                        prim_box(
                            f"crane_corbel_{s_tag}_{i}",
                            "gusset_plates",
                            (x, round(sy_val + inward * 0.45, 3), round(crane_z - 0.36, 3)),
                            (0.28, 0.72, 0.32),
                            quantity_included=False,
                            meta={"crane_corbel": True, "steel_plate_kg": 95.0},
                        )
                    )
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
            c_dx = max(-(roof_w * 0.5 - core_w * 0.6), min(roof_w * 0.5 - core_w * 0.6, core_dx))
            c_dy = max(-(roof_d * 0.5 - core_d * 0.6), min(roof_d * 0.5 - core_d * 0.6, core_dy))
            objs.append(prim_box("shear_core_wall_n", "shear_core", (c_dx, c_dy + core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.2)))
            objs.append(prim_box("shear_core_wall_s", "shear_core", (c_dx, c_dy - core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.2)))
            objs.append(prim_box("shear_core_wall_w", "shear_core", (c_dx - core_w / 2, c_dy, total_h / 2), (0.32, core_d, total_h + 1.2)))
            if spec.layers.include_rebar_detail:
                objs.append(build_rebar_mat("shear_core_rebar_n", (c_dx, c_dy + core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
                objs.append(build_rebar_mat("shear_core_rebar_s", (c_dx, c_dy - core_d / 2, total_h / 2), (core_w, 0.32, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
                objs.append(build_rebar_mat("shear_core_rebar_w", (c_dx - core_w / 2, c_dy, total_h / 2), (0.32, core_d, total_h + 1.0), cover_m=0.04, max_bars_per_dir=7))
        elif spec.archetype == "building_steel_frame":
            objs.append(prim_cylinder("core_brace_1", "bracing", (xs[0], ys[0], 0.2), (xs[1], ys[0], total_h - 0.2), 0.11))
            objs.append(prim_cylinder("core_brace_2", "bracing", (xs[1], ys[0], 0.2), (xs[0], ys[0], total_h - 0.2), 0.11))
        if spec.layers.include_outer_finishes:
            if spec.layers.include_glazing:
                objs.append(prim_box("curtain_glazing_south", "glazing", (0.0, -roof_d / 2 - 0.15, total_h / 2), (roof_w, 0.1, total_h)))
                objs.append(prim_box("curtain_glazing_north", "glazing", (0.0, roof_d / 2 + 0.15, total_h / 2), (roof_w, 0.1, total_h)))
            # Horizontal architectural floor spandrel bands & passive solar shading fins along N/S facades
            for f in range(1, floors + 1):
                sp_z = f * floor_h - 0.18
                objs.append(prim_box(f"spandrel_south_f{f}", "cladding", (0.0, -roof_d / 2 - 0.22, sp_z), (roof_w + 0.3, 0.18, 0.42)))
                objs.append(prim_box(f"spandrel_north_f{f}", "cladding", (0.0, roof_d / 2 + 0.22, sp_z), (roof_w + 0.3, 0.18, 0.42)))
                if "S" in shaded_local_faces:
                    objs.append(prim_box(f"solar_hood_south_f{f}", "cladding", (0.0, -roof_d / 2 - 0.65, sp_z + 0.12), (roof_w + 0.2, 0.90, 0.10), quantity_included=False, meta={"passive_solar_shading": True}))
                if "N" in shaded_local_faces:
                    objs.append(prim_box(f"solar_hood_north_f{f}", "cladding", (0.0, roof_d / 2 + 0.65, sp_z + 0.12), (roof_w + 0.2, 0.90, 0.10), quantity_included=False, meta={"passive_solar_shading": True}))
            objs.append(prim_box("cladding_west", "cladding", (-roof_w / 2 - 0.15, 0.0, total_h / 2), (0.14, roof_d, total_h)))
            objs.append(prim_box("cladding_east", "cladding", (roof_w / 2 + 0.15, 0.0, total_h / 2), (0.14, roof_d, total_h)))
            # Rooftop perimeter parapet walls + mechanical core penthouse
            parapet_h = 1.1
            objs.append(prim_box("roof_parapet_s", "roofing", (0.0, -roof_d / 2, total_h + slab_thk + parapet_h / 2), (roof_w + 0.4, 0.24, parapet_h)))
            objs.append(prim_box("roof_parapet_n", "roofing", (0.0, roof_d / 2, total_h + slab_thk + parapet_h / 2), (roof_w + 0.4, 0.24, parapet_h)))
            objs.append(prim_box("roof_parapet_w", "roofing", (-roof_w / 2, 0.0, total_h + slab_thk + parapet_h / 2), (0.24, roof_d + 0.4, parapet_h)))
            objs.append(prim_box("roof_parapet_e", "roofing", (roof_w / 2, 0.0, total_h + slab_thk + parapet_h / 2), (0.24, roof_d + 0.4, parapet_h)))
            objs.append(prim_box("roof_penthouse", "roofing", (c_dx if spec.layers.include_shear_core else 0.0, c_dy if spec.layers.include_shear_core else 0.0, total_h + slab_thk + 1.5), (min(roof_w * 0.32, 6.5), min(roof_d * 0.32, 6.5), 2.8)))
            # Orient entry ramp & canopy toward resolved primary frontage edge
            if front_face == "N":
                ramp_c, can_c, ramp_sz, can_sz = (0.0, d / 2 + 2.4, 0.15), (0.0, d / 2 + 1.8, floor_h + 0.15), (4.8, 3.6, 0.3), (6.0, 3.4, 0.18)
            elif front_face == "E":
                ramp_c, can_c, ramp_sz, can_sz = (w / 2 + 2.4, 0.0, 0.15), (w / 2 + 1.8, 0.0, floor_h + 0.15), (3.6, 4.8, 0.3), (3.4, 6.0, 0.18)
            elif front_face == "W":
                ramp_c, can_c, ramp_sz, can_sz = (-w / 2 - 2.4, 0.0, 0.15), (-w / 2 - 1.8, 0.0, floor_h + 0.15), (3.6, 4.8, 0.3), (3.4, 6.0, 0.18)
            else:
                ramp_c, can_c, ramp_sz, can_sz = (0.0, -d / 2 - 2.4, 0.15), (0.0, -d / 2 - 1.8, floor_h + 0.15), (4.8, 3.6, 0.3), (6.0, 3.4, 0.18)
            objs.append(prim_box("entry_ramp", "ramps", ramp_c, ramp_sz, meta={"frontage_face": front_face}))
            objs.append(prim_box("entry_canopy", "roofing", can_c, can_sz, meta={"frontage_face": front_face}))
            # Ground-floor perimeter plinth protection apron + 4 corner rainwater downpipes
            objs.append(prim_box("plinth_protection_apron", "blinding", (0.0, 0.0, 0.04), (w + 2.2, d + 2.2, 0.08), meta={"plinth_protection_apron": True}))
            for c_tag, cx_s, cy_s in (("sw", -1.0, -1.0), ("se", 1.0, -1.0), ("nw", -1.0, 1.0), ("ne", 1.0, 1.0)):
                rx_p, ry_p = cx_s * (roof_w * 0.5 + 0.18), cy_s * (roof_d * 0.5 + 0.18)
                objs.append(prim_cylinder(f"roof_downpipe_{c_tag}", "drainage", (rx_p, ry_p, 0.1), (rx_p, ry_p, total_h + slab_thk), 0.085, quantity_included=False, meta={"rainwater_downpipe": True}))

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

    return objs, {"floors": floors, "footprint_m": [w, d], "column_grid": [bx, by], "archetype": spec.archetype, "massing_style": massing, "site_bearing_deg": rot_deg, "solved_physics": bld_phys}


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
        wt_phys = size_water_tank_physics(tank_diameter_m=radius * 2.0, liquid_depth_m=tank_h)
        objs.extend(build_foundation_assembly("tank_fd", spec.foundation_type, (0.0, 0.0), 0.0, (radius * 2.5, radius * 2.5), dims.foundation_depth_m, include_rebar=spec.layers.include_rebar_detail, design_forces=wt_phys.get("design_forces")))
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
            tank_rebar = build_rebar_mat(
                "tank_wall_rebar",
                (0.0, 0.0, stage_h + tank_h / 2),
                (radius * 1.85, radius * 1.85, tank_h),
                cover_m=0.045,
                max_bars_per_dir=6,
            )
            tank_rebar.setdefault("metadata", {}).update({"member_type": "shear_wall", "host_id": "tank_container_shell"})
            objs.append(tank_rebar)
        return objs, {"archetype": "water_tank", "radius_m": radius, "staging_m": stage_h, "solved_physics": wt_phys}

    points, segments, length_m = _segment_points(alignment_ctx, dims.length_m)
    if spec.archetype == "box_culvert":
        cw = max(4.0, min(18.0, dims.width_m))
        ch = max(2.5, min(6.5, dims.clearance_m or 3.5))
        culv_phys = size_retaining_wall_physics(
            retained_height_m=ch,
            base_width_m=max(2.4, cw * 0.5),
            stem_thickness_m=0.35,
            allowable_bearing_kpa=float(spec.soil_bearing_kpa or 200.0),
        )
        wt = max(0.35, float(culv_phys.get("stem_thickness_m") or 0.35))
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
            objs.append(build_batched_rebar_cage("culvert_cell_rebar", (cx, cy, -ch / 2), (cw * 0.9, min(12.0, length_m * 0.8), ch * 0.9), rotation_z_deg=cb, design_forces=culv_phys.get("design_forces")))
        return objs, {"archetype": "box_culvert", "length_m": length_m, "width_m": cw, "solved_physics": culv_phys}

    if spec.archetype == "retaining_wall":
        wh = max(3.0, min(12.0, dims.height_m or 5.0))
        ret_phys = size_retaining_wall_physics(
            retained_height_m=wh,
            allowable_bearing_kpa=float(spec.soil_bearing_kpa or 200.0),
        )
        eff_base_w = max(3.4, float(ret_phys["base_width_m"]))
        eff_stem_t = max(0.55, float(ret_phys["stem_thickness_m"]))
        eff_base_t = max(0.60, float(ret_phys["base_thickness_m"]))
        ground_fn = lambda st: _ground_z(elevation_profile, st)
        for box_obj in _seg_boxes("ret_excavation", "excavation", segments, eff_base_w + 0.6, 1.4, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.7, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "excavation")
        for box_obj in _seg_boxes("ret_blinding", "blinding", segments, eff_base_w + 0.2, 0.1, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.95, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "blinding")
        for box_obj in _seg_boxes("ret_base_slab", "footings", segments, eff_base_w, eff_base_t, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.6, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "footings")
        for box_obj in _seg_boxes("ret_stem_wall", "concrete", segments, eff_stem_t, wh, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + wh / 2 - 0.3, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "concrete")
        for box_obj in _off_boxes("ret_subdrain", "drainage", segments, 0.25, 0.25, offset_m=0.8, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]), z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "drainage")
        if spec.layers.include_rebar_detail:
            cx, cy, cb = sample_station(points, length_m / 2)
            ret_rebar = build_rebar_mat(
                "ret_stem_rebar",
                (cx, cy, wh / 2 - 0.3),
                (min(12.0, length_m * 0.8), max(0.52, eff_stem_t - 0.03), wh * 0.9),
                rotation_z_deg=cb,
                cover_m=0.045,
                max_bars_per_dir=6,
            )
            ret_rebar.setdefault("metadata", {}).update({"member_type": "shear_wall", "host_id": "ret_stem_wall"})
            objs.append(ret_rebar)
        return objs, {"archetype": "retaining_wall", "length_m": length_m, "wall_height_m": wh, "solved_physics": ret_phys}

    if spec.archetype == "pipeline_corridor":
        pipe_phys = size_plumbing_hazen_williams_and_manning(
            PlumbingSizingRequest(mode="gravity_manning", flow_l_s=120.0, slope_pct=0.5)
        )
        dia = max(0.6, round(float(pipe_phys["diameter_mm"]) / 1000.0, 2))
        trench_w, trench_d = 1.4, 2.2
        ground_fn = lambda st: _ground_z(elevation_profile, st)
        for box_obj in _seg_boxes("trench_cut", "excavation", segments, trench_w, trench_d, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - trench_d / 2, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "excavation")
        for box_obj in _seg_boxes("bedding_sand", "bedding", segments, trench_w, 0.16, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - trench_d + 0.08, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "bedding")
        mh_n = max(2, int(length_m // 35) + 1)
        mh_stations = [i * (length_m / max(1, mh_n - 1)) for i in range(mh_n)]
        pipe_idx = 0
        for si, seg in enumerate(segments):
            st0 = seg.get("start_station_m", seg["station_m"])
            st1 = seg.get("end_station_m", seg["station_m"])
            seg_len = max(0.5, st1 - st0)
            gz0 = _ground_z(elevation_profile, st0)
            gz1 = _ground_z(elevation_profile, st1)
            x0, y0 = seg["start"]
            x1, y1 = seg["end"]
            z0 = gz0 - trench_d + 0.46
            z1 = gz1 - trench_d + 0.46
            # Split/set back pipe ends clear of EVERY manhole chamber box (1.2m wide => 1.15m clearance incl. diagonal)
            intervals: list[tuple[float, float]] = [(0.0, 1.0)]
            for mst in mh_stations:
                if mst + 1.15 <= st0 or mst - 1.15 >= st1:
                    continue
                c0 = max(0.0, (mst - 1.15 - st0) / seg_len)
                c1 = min(1.0, (mst + 1.15 - st0) / seg_len)
                next_iv: list[tuple[float, float]] = []
                for a_t, b_t in intervals:
                    if c1 <= a_t or c0 >= b_t:
                        next_iv.append((a_t, b_t))
                    else:
                        if c0 - a_t > 0.05:
                            next_iv.append((a_t, c0))
                        if b_t - c1 > 0.05:
                            next_iv.append((c1, b_t))
                intervals = next_iv
            for t_start, t_end in intervals:
                if t_end > t_start + 0.05:
                    pipe_idx += 1
                    px0 = x0 + t_start * (x1 - x0)
                    py0 = y0 + t_start * (y1 - y0)
                    pz0 = z0 + t_start * (z1 - z0)
                    px1 = x0 + t_end * (x1 - x0)
                    py1 = y0 + t_end * (y1 - y0)
                    pz1 = z0 + t_end * (z1 - z0)
                    objs.append(prim_cylinder(f"main_pipe_{pipe_idx}", "pipe_drain", (px0, py0, pz0), (px1, py1, pz1), dia / 2))
        for box_obj in _seg_boxes("trench_backfill", "backfill", segments, trench_w, 1.2, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.6, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "backfill")
        for i, st in enumerate(mh_stations):
            mx, my, mb = sample_station(points, st)
            gz = _ground_z(elevation_profile, st)
            objs.append(prim_box(f"manhole_{i+1}", "manhole", (mx, my, gz - trench_d / 2), (1.2, 1.2, trench_d + 0.2), rotation_z_deg=mb))
        return objs, {"archetype": "pipeline_corridor", "length_m": length_m, "pipe_diameter_mm": int(round(dia * 1000)), "solved_physics": pipe_phys}

    # road_corridor default
    rw = max(7.0, dims.width_m)
    rd_phys = size_road_physics(carriageway_width_m=rw)
    ground_fn = lambda st: _ground_z(elevation_profile, st)
    for box_obj in _seg_boxes("road_formation", "grading", segments, rw + 3.0, 0.3, z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.25, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "grading")
    for box_obj in _seg_boxes("road_base_course", "blinding", segments, rw + 2.0, float(rd_phys["recommended_base_thickness_m"]), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) - 0.05, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "blinding")
    for box_obj in _seg_boxes("road_asphalt", "asphalt", segments, rw, float(rd_phys["recommended_surface_thickness_m"]), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + 0.1, z_at_station=ground_fn):
        _emit_seg_box(objs, box_obj, "asphalt")
    for side_tag, sign in (("left", 1.0), ("right", -1.0)):
        for box_obj in _off_boxes(f"shoulder_{side_tag}", "shoulder", segments, 1.2, 0.14, offset_m=sign * (rw / 2 + 0.6), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]) + 0.06, z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "shoulder")
        for box_obj in _off_boxes(f"drain_{side_tag}", "drainage", segments, 0.45, 0.3, offset_m=sign * (rw / 2 + 1.48), z_fn=lambda seg: _ground_z(elevation_profile, seg["station_m"]), z_at_station=ground_fn):
            _emit_seg_box(objs, box_obj, "drainage")
    return objs, {"archetype": "road_corridor", "length_m": length_m, "width_m": rw, "solved_physics": rd_phys}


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

    custom_phys = size_rcc_frame_physics(
        width_m=max(6.0, spec.dimensions.width_m),
        depth_m=max(6.0, spec.dimensions.depth_m),
        stories=max(1, spec.dimensions.floors),
        soil_bearing_kpa=float(spec.soil_bearing_kpa or 200.0),
        wind_speed_ms=float(spec.wind_speed_ms or 44.0),
    )
    return objs, {"archetype": "custom_parametric", "module_count": len(modules), "solved_physics": custom_phys}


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
    timber_m3 = 0.0
    glazing_sqm = 0.0
    cladding_sqm = 0.0
    masonry_sqm = 0.0
    roofing_sqm = 0.0
    mep_len_m = 0.0
    barrier_m = 0.0
    drainage_m = 0.0
    pipe_len_m = 0.0
    lighting_count = 0

    for obj in objects:
        layer = str(obj.get("layer") or "").lower()
        # NEVER count rebar_cages / pt_ducts / expansion_joints / markings toward concrete_m3
        if layer in {"rebar_cages", "pt_ducts", "expansion_joints", "markings"}:
            continue
        if obj.get("quantity_included") is False and layer not in {"masonry_walls", "mep_hvac", "mep_electrical", "mep_plumbing", "mep_fire"}:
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
        elif layer in {"piers", "pier_caps", "columns", "beams", "shear_core", "concrete", "deck", "slabs", "cantilevers", "balconies", "stairs", "ramps"}:
            conc_super += vol
        elif layer == "timber":
            timber_m3 += vol
        elif layer in {"girders", "trusses", "cables", "diaphragms", "bracing", "bearings", "gusset_plates", "steel", "railings"}:
            factor = 0.12 if kind == "box" else (0.75 if layer == "cables" else 0.18)
            steel_kg += vol * STEEL_DENSITY_KG_M3 * factor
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
        elif layer == "masonry_walls":
            sx, sy, sz = obj.get("size", [1, 1, 1])
            masonry_sqm += max(sx, sy) * sz
        elif layer in {"mep_hvac", "mep_electrical", "mep_plumbing", "mep_fire"} and kind == "cylinder":
            mep_len_m += math.dist(obj["start"], obj["end"])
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
    if timber_m3 > 0:
        boq_inputs.append({"item_code": "TIMBER-GLT", "item_name": "Mass timber Glulam / CLT members", "category": "finishing", "quantity": round(timber_m3, 1), "unit": "m3", "assumption": "Engineered glulam & CLT framing"})
    if masonry_sqm > 0:
        boq_inputs.append({"item_code": "MASONRY-WALL", "item_name": "Exterior cavity masonry / brick walling", "category": "finishing", "quantity": round(masonry_sqm, 1), "unit": "sqm", "assumption": "Punched masonry perimeter envelope"})
    if mep_len_m > 0:
        boq_inputs.append({"item_code": "MEPF-RUNS", "item_name": "Coordinated HVAC/Fire/Elec/Plumbing runs", "category": "pipeline", "quantity": round(mep_len_m, 1), "unit": "m", "assumption": "Coordinated multi-floor MEPF network"})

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


def _enrich_compiled_objects_bim(objects: list[dict[str, Any]], spec: UniversalStructuralSpec) -> None:
    """Ensure every compiled Wave-1 object carries standardized BIM, LOD, and quantity metadata."""
    density_map = {
        "concrete": PCC_DENSITY_KG_M3,
        "steel": STEEL_DENSITY_KG_M3,
        "rebar": STEEL_DENSITY_KG_M3,
        "asphalt": 2300.0,
        "earth": 1850.0,
        "glass": 2500.0,
        "timber": TIMBER_GRADES_MPA["GL32h"]["density_kg_m3"],
    }
    for o in objects:
        if not isinstance(o, dict):
            continue
        tier = str(o.get("structural_tier") or "primary_structural_core")
        layer = str(o.get("layer") or "structural")
        mat = str(o.get("material_family") or "concrete")
        lod = 350 if tier in ("internal_structural_detail", "decks_slabs") else 300
        size = o.get("size") or [1.0, 1.0, 1.0]
        if o.get("kind") == "cylinder":
            r = float(o.get("radius_m") or 0.25)
            p0 = o.get("start") or [0.0, 0.0, 0.0]
            p1 = o.get("end") or [0.0, 0.0, 1.0]
            ln = max(0.05, math.sqrt(sum((float(p1[k]) - float(p0[k])) ** 2 for k in range(3))))
            vol = math.pi * r * r * ln
            area = 2.0 * math.pi * r * ln
        elif o.get("kind") == "extrusion" and o.get("footprint_xy"):
            ln = float(o.get("height_m") or size[2] or 1.0)
            a_xy = abs(polygon_area_xy(o["footprint_xy"]))
            vol = a_xy * ln
            area = a_xy
        else:
            ln = max(float(size[0]), float(size[1]), float(size[2]))
            vol = float(size[0]) * float(size[1]) * float(size[2])
            area = max(0.01, float(size[0]) * float(size[1]))
        dens = density_map.get(mat, PCC_DENSITY_KG_M3)
        o.setdefault(
            "quantity",
            {
                "length_m": round(ln, 4),
                "area_m2": round(area, 4),
                "volume_m3": round(vol, 5),
                "mass_kg": round(vol * dens, 3),
                "unit": "m3",
            },
        )
        o.setdefault(
            "bim",
            {
                "requested_lod": lod,
                "achieved_lod": lod,
                "layer": layer,
                "structural_tier": tier,
                "archetype": spec.archetype,
            },
        )
        ensure_component_identity(o, project_type=spec.project_type, in_place=True)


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
        if spec.archetype == "industrial_truss_shed":
            from app.services.design.compositional_builder import augment_industrial_shed

            objects, derived = _compile_building_or_shed(spec)
            objects, derived = augment_industrial_shed(spec, objects, derived)
        else:
            from app.services.design.compositional_builder import compose_building_objects

            objects, derived = compose_building_objects(spec)
        driver = ("floors", derived["floors"])
    elif spec.archetype == "custom_parametric":
        objects, derived = _compile_custom_parametric(spec, alignment_ctx=alignment_ctx, elevation_profile=elevation_profile)
        driver = ("length_m", spec.dimensions.length_m)
    else:
        objects, derived = _compile_civil_or_hydraulic(spec, alignment_ctx, elevation_profile)
        driver = ("length_m", spec.dimensions.length_m)

    _enrich_compiled_objects_bim(objects, spec)
    quantities, boq_inputs, layer_breakdown = compute_layer_boq(objects, spec)
    derived["layer_breakdown"] = layer_breakdown

    geometry_mode = "alignment" if alignment_ctx is not None else "straight"
    meta = geometry_spec_metadata(float(derived.get("length_m") or spec.dimensions.length_m), geometry_mode, alignment_ctx, elevation_profile)
    meta["objects"] = objects
    meta["archetype"] = spec.archetype
    meta["foundation_type"] = spec.foundation_type
    meta["layer_breakdown"] = layer_breakdown
    meta["semantic_profile"] = spec.semantic_profile.model_dump(mode="json")
    if derived.get("solved_physics") is not None:
        meta["solved_physics"] = derived["solved_physics"]

    return {
        "quantities": quantities,
        "boq_inputs": boq_inputs,
        "geometry_spec": meta,
        "timeline_driver": driver,
        "derived": derived,
        "solved_physics": derived.get("solved_physics"),
    }


def compile_bespoke_first_principles(
    plan_or_brief: Any,
    *,
    jurisdiction: str = "IN",
    site_soil_sbc_kpa: float = 180.0,
    wind_speed_ms: float = 44.0,
    seismic_zone: str = "III",
    run_solvers: bool = True,
    run_qa: bool = True,
) -> dict[str, Any]:
    """Compile a bespoke first-principles plan or brief into full 5-tier geometry, BOQ, and solver audit."""
    from app.domain.universal_blueprint import BespokeAssemblyPlan
    from app.services.assistant.bespoke_project_planner import plan_bespoke_project
    from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

    if isinstance(plan_or_brief, BespokeAssemblyPlan):
        plan = plan_or_brief
    elif isinstance(plan_or_brief, dict):
        if "blueprint" in plan_or_brief and "zones" in plan_or_brief:
            plan = BespokeAssemblyPlan.model_validate(plan_or_brief)
        else:
            brief = str(plan_or_brief.get("brief") or plan_or_brief.get("prompt") or "")
            plan = plan_bespoke_project(brief, jurisdiction=jurisdiction)
    else:
        plan = plan_bespoke_project(str(plan_or_brief), jurisdiction=jurisdiction)

    result = compose_bespoke_assembly(
        plan,
        include_subsystems=True,
        run_shell_fea=run_solvers,
        run_dynamics=run_solvers,
        run_geotech=run_solvers,
        run_mepf=run_solvers,
    )
    doc = dict(result.document or {})
    components = list(doc.get("components") or [])
    xs = [float(n.xyz_m[0]) for n in plan.blueprint.nodes] or [0.0, 24.0]
    length_m = max(1.0, max(xs) - min(xs))
    layer_breakdown: dict[str, int] = {}
    for comp in components:
        u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        layer = str(u.get("layer") or "structure")
        layer_breakdown[layer] = layer_breakdown.get(layer, 0) + 1

    meta = geometry_spec_metadata(length_m, "bespoke_first_principles", None, None)
    meta["objects"] = components
    meta["archetype"] = "custom_parametric"
    meta["admission_mode"] = "bespoke_first_principles"
    meta["foundation_type"] = "pad_footing"
    meta["layer_breakdown"] = layer_breakdown
    meta["readiness_state"] = result.readiness_state
    meta["specialist_review_badges"] = list(result.specialist_review_badges)
    solved_physics = {
        "verification": result.verification_summary,
        "shell_fea": result.shell_fea_summary,
        "dynamics": result.dynamics_summary,
        "geotech": result.geotech_summary,
        "mepf": result.mepf_summary,
    }
    meta["solved_physics"] = solved_physics

    return {
        "quantities": {
            "component_count": len(components),
            "zone_count": len(plan.zones),
        },
        "boq_inputs": doc.get("boq_inputs") or {},
        "geometry_spec": meta,
        "timeline_driver": ("zones", len(plan.zones)),
        "derived": {
            "admission_mode": "bespoke_first_principles",
            "readiness_state": result.readiness_state,
            "code_coverage": result.code_coverage,
            "qa_report": result.bim_qa_report,
            "dual_audience_report": (
                result.dual_audience_report.model_dump(mode="json")
                if hasattr(result.dual_audience_report, "model_dump")
                else result.dual_audience_report
            ),
        },
        "solved_physics": solved_physics,
        "composition_result": result,
    }
