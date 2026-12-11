"""Alignment-driven local centerline helpers for procedural 3D generation."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass

from app.services.design.geometry_utils import box, line_length_lnglat, line_to_local_xy

logger = logging.getLogger(__name__)

MIN_ALIGNMENT_LENGTH_M = 5.0


@dataclass(frozen=True)
class AlignmentContext:
    """Resolved alignment for segment-based corridor geometry."""

    mode: str  # "alignment" | "straight"
    length_m: float
    centerline_xy: list[tuple[float, float]]
    center_lng: float
    center_lat: float
    coords_lnglat: list[list[float]]


def parse_linestring_coords(alignment_geojson: dict | None) -> list[list[float]] | None:
    if not alignment_geojson or alignment_geojson.get("type") != "LineString":
        return None
    coords = alignment_geojson.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return None
    parsed: list[list[float]] = []
    for pt in coords:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return None
        parsed.append([float(pt[0]), float(pt[1])])
    return parsed


def alignment_length_m(alignment_geojson: dict | None) -> float | None:
    coords = parse_linestring_coords(alignment_geojson)
    if coords is None:
        return None
    return float(line_length_lnglat(coords))


def polyline_length_xy(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        total += math.hypot(x1 - x0, y1 - y0)
    return total


def _bearing_deg(x0: float, y0: float, x1: float, y1: float) -> float:
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def _wrap_angle_deg(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def smooth_centerline_xy(
    points: list[tuple[float, float]],
    *,
    max_step_m: float = 7.0,
    fillet_radius_m: float = 45.0,
) -> list[tuple[float, float]]:
    """Replace sharp PI bends with tangent-preserving circular arc curves."""
    if len(points) < 3:
        return list(points)

    clean: list[tuple[float, float]] = [points[0]]
    for pt in points[1:]:
        if math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) >= 1e-3:
            clean.append(pt)
    if len(clean) < 3:
        return clean

    out: list[tuple[float, float]] = [clean[0]]
    for i in range(1, len(clean) - 1):
        p_prev = clean[i - 1]
        p_curr = clean[i]
        p_next = clean[i + 1]

        vx_in, vy_in = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        vx_out, vy_out = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        len_in = math.hypot(vx_in, vy_in)
        len_out = math.hypot(vx_out, vy_out)
        if len_in < 1e-3 or len_out < 1e-3:
            out.append(p_curr)
            continue

        ux_in, uy_in = vx_in / len_in, vy_in / len_in
        ux_out, uy_out = vx_out / len_out, vy_out / len_out
        dot = max(-1.0, min(1.0, ux_in * ux_out + uy_in * uy_out))
        delta = math.acos(dot)

        if delta < math.radians(1.0):
            out.append(p_curr)
            continue

        tan_half = math.tan(delta / 2.0)
        max_tangent = 0.45 * min(len_in, len_out)
        tangent_dist = min(fillet_radius_m * tan_half, max_tangent)
        if tangent_dist < 1.0:
            out.append(p_curr)
            continue

        eff_radius = tangent_dist / tan_half
        pc = (p_curr[0] - tangent_dist * ux_in, p_curr[1] - tangent_dist * uy_in)
        pt = (p_curr[0] + tangent_dist * ux_out, p_curr[1] + tangent_dist * uy_out)

        cross = ux_in * uy_out - uy_in * ux_out
        turn_sign = 1.0 if cross >= 0.0 else -1.0
        # Left normal of incoming tangent points toward circle center when turning left (+1)
        cx = pc[0] - turn_sign * eff_radius * uy_in
        cy = pc[1] + turn_sign * eff_radius * ux_in

        ang_start = math.atan2(pc[1] - cy, pc[0] - cx)
        arc_len = eff_radius * delta
        n_steps = max(4, min(48, math.ceil(arc_len / max(2.0, max_step_m))))

        if math.hypot(pc[0] - out[-1][0], pc[1] - out[-1][1]) >= 1e-3:
            out.append(pc)
        for s_idx in range(1, n_steps):
            frac = s_idx / n_steps
            ang = ang_start + turn_sign * delta * frac
            out.append((cx + eff_radius * math.cos(ang), cy + eff_radius * math.sin(ang)))
        if math.hypot(pt[0] - out[-1][0], pt[1] - out[-1][1]) >= 1e-3:
            out.append(pt)

    if math.hypot(clean[-1][0] - out[-1][0], clean[-1][1] - out[-1][1]) >= 1e-3:
        out.append(clean[-1])
    return out


def refine_polyline_for_vertical_ramps(
    points: list[tuple[float, float]],
    total_length_m: float,
    ramp_len_m: float,
    *,
    max_ramp_step_m: float = 8.0,
) -> list[tuple[float, float]]:
    """Subdivide polyline segments overlapping entry/exit vertical approach ramps."""
    if len(points) < 2 or ramp_len_m <= 1e-3 or total_length_m <= 1e-3:
        return list(points)

    xy_total = polyline_length_xy(points)
    if xy_total <= 1e-3:
        return list(points)

    scale = total_length_m / xy_total
    out: list[tuple[float, float]] = [points[0]]
    cum_st = 0.0
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        seg_xy = math.hypot(x1 - x0, y1 - y0)
        if seg_xy < 1e-6:
            continue
        seg_st = seg_xy * scale
        st0 = cum_st
        st1 = cum_st + seg_st
        cum_st = st1

        in_entry = st0 < ramp_len_m
        in_exit = st1 > (total_length_m - ramp_len_m)
        if (in_entry or in_exit) and seg_st > max_ramp_step_m:
            n_sub = max(2, min(48, math.ceil(seg_st / max_ramp_step_m)))
            for k in range(1, n_sub):
                t = k / n_sub
                out.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
        out.append((x1, y1))
    return out


def insert_station_breakpoints(
    points: list[tuple[float, float]],
    total_length_m: float,
    break_stations: list[float],
    *,
    max_seg_m: float = 16.0,
) -> list[tuple[float, float]]:
    """Split polyline at exact pier/pylon support chainages and subdivide long chords so straight girder segments meet every bearing with 0.0mm vertical chord error."""
    if len(points) < 2 or total_length_m <= 1e-3:
        return list(points)
    xy_total = polyline_length_xy(points)
    if xy_total <= 1e-3:
        return list(points)

    scale = total_length_m / xy_total
    targets = sorted({round(max(0.0, min(total_length_m, float(s))), 4) for s in break_stations if 0.05 < float(s) < total_length_m - 0.05})
    out: list[tuple[float, float]] = [points[0]]
    cum_st = 0.0
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        seg_xy = math.hypot(x1 - x0, y1 - y0)
        if seg_xy < 1e-6:
            continue
        seg_st = seg_xy * scale
        st0 = cum_st
        st1 = cum_st + seg_st
        cum_st = st1

        # Collect mandatory station breakpoints inside (st0, st1), then subdivide any sub-interval > max_seg_m
        inner = [s for s in targets if st0 + 0.05 < s < st1 - 0.05]
        sub_bounds = [st0] + inner + [st1]
        for b_idx in range(len(sub_bounds) - 1):
            sa = sub_bounds[b_idx]
            sb = sub_bounds[b_idx + 1]
            sub_len = sb - sa
            n_sub = max(1, min(64, math.ceil(sub_len / max(4.0, max_seg_m))))
            for k in range(1, n_sub + 1):
                st_k = sa + (sb - sa) * (k / n_sub)
                tk = (st_k - st0) / seg_st
                pt_k = (x0 + tk * (x1 - x0), y0 + tk * (y1 - y0))
                if math.hypot(pt_k[0] - out[-1][0], pt_k[1] - out[-1][1]) >= 1e-3:
                    out.append(pt_k)
    return out


def polyline_segments(points: list[tuple[float, float]]) -> list[dict]:
    """Segment metadata for corridor meshing: length, midpoint, bearing, turn angles."""
    segments: list[dict] = []
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        length_m = math.hypot(x1 - x0, y1 - y0)
        if length_m < 1e-6:
            continue
        segments.append(
            {
                "length_m": length_m,
                "mid_x": (x0 + x1) / 2,
                "mid_y": (y0 + y1) / 2,
                "bearing_deg": _bearing_deg(x0, y0, x1, y1),
                "start": (x0, y0),
                "end": (x1, y1),
                "station_m": 0.0,
                "start_station_m": 0.0,
                "end_station_m": 0.0,
                "start_turn_deg": 0.0,
                "end_turn_deg": 0.0,
            }
        )
    for i in range(len(segments) - 1):
        turn = _wrap_angle_deg(segments[i + 1]["bearing_deg"] - segments[i]["bearing_deg"])
        segments[i]["end_turn_deg"] = turn
        segments[i + 1]["start_turn_deg"] = turn
    return segments


def assign_segment_stations(
    segments: list[dict],
    points: list[tuple[float, float]],
    total_length_m: float,
) -> None:
    """Map each segment start/midpoint/end to chainage (m) along alignment."""
    xy_total = polyline_length_xy(points)
    cumulative = 0.0
    for seg in segments:
        st0 = (cumulative / xy_total * total_length_m) if xy_total > 1e-6 else 0.0
        mid_xy = cumulative + seg["length_m"] / 2
        st_mid = (mid_xy / xy_total * total_length_m) if xy_total > 1e-6 else 0.0
        cumulative += seg["length_m"]
        st1 = (cumulative / xy_total * total_length_m) if xy_total > 1e-6 else 0.0
        seg["start_station_m"] = st0
        seg["station_m"] = st_mid
        seg["end_station_m"] = st1


def sample_station(
    points: list[tuple[float, float]],
    station_m: float,
) -> tuple[float, float, float]:
    """Return (x, y, bearing_deg) at distance station_m from polyline start."""
    if not points:
        return 0.0, 0.0, 0.0
    if len(points) == 1:
        return points[0][0], points[0][1], 0.0

    remaining = max(0.0, station_m)
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        if remaining <= seg_len or i == len(points) - 2:
            t = 0.0 if seg_len < 1e-6 else min(1.0, remaining / seg_len)
            return (
                x0 + t * (x1 - x0),
                y0 + t * (y1 - y0),
                _bearing_deg(x0, y0, x1, y1),
            )
        remaining -= seg_len
    x0, y0 = points[-2]
    x1, y1 = points[-1]
    return x1, y1, _bearing_deg(x0, y0, x1, y1)


def pier_stations(
    total_length_m: float,
    pier_count: int,
    avoid_zones: list[dict] | None = None,
) -> list[float]:
    if pier_count <= 1:
        return [0.0]
    if pier_count == 2:
        return [0.0, total_length_m]
    step = total_length_m / (pier_count - 1)
    stations = [i * step for i in range(pier_count)]
    if not avoid_zones:
        return stations

    zones: list[tuple[float, float]] = []
    for z in avoid_zones:
        try:
            st = float(z["station_m"])
            hw = max(2.0, float(z.get("half_width_m", 8.0)))
            zones.append((st - hw, st + hw))
        except (KeyError, TypeError, ValueError):
            continue
    if not zones:
        return stations

    def _in_zone(pos: float) -> tuple[float, float] | None:
        for lo, hi in zones:
            if lo <= pos <= hi:
                return (lo, hi)
        return None

    min_edge = min(8.0, total_length_m * 0.1)
    adjusted = [stations[0]]
    for s in stations[1:-1]:
        hit = _in_zone(s)
        if hit is None:
            adjusted.append(s)
            continue
        lo, hi = hit
        candidates = sorted((lo - 1.5, hi + 1.5), key=lambda c: abs(c - s))
        chosen = s
        for cand in candidates:
            if min_edge <= cand <= total_length_m - min_edge and _in_zone(cand) is None:
                chosen = round(cand, 2)
                break
        adjusted.append(chosen)
    adjusted.append(stations[-1])
    return sorted(adjusted)


def corridor_segment_boxes(
    segments: list[dict],
    *,
    width_m: float,
    thickness_m: float,
    z_center: float | list[float] | Callable[[dict], float],
    layer: str,
    name_prefix: str,
    z_at_station: Callable[[float], float] | None = None,
) -> list[dict]:
    """Place rotated/sloped box primitives along each centerline segment with curve mitering."""
    if isinstance(z_center, list):
        z_values = z_center
    elif callable(z_center):
        z_values = [float(z_center(seg)) for seg in segments]
    else:
        z_values = [float(z_center) for _ in segments]

    objects: list[dict] = []
    for idx, seg in enumerate(segments):
        seg_len = float(seg["length_m"])
        bearing = float(seg["bearing_deg"])
        brad = math.radians(bearing)

        start_turn = abs(float(seg.get("start_turn_deg", 0.0)))
        end_turn = abs(float(seg.get("end_turn_deg", 0.0)))
        extra_start = min(seg_len * 0.35, width_m * 0.5 * math.tan(math.radians(min(60.0, start_turn) / 2.0)))
        extra_end = min(seg_len * 0.35, width_m * 0.5 * math.tan(math.radians(min(60.0, end_turn) / 2.0)))
        render_len = seg_len + extra_start + extra_end
        shift_along = (extra_end - extra_start) / 2.0
        mx = float(seg["mid_x"]) + shift_along * math.cos(brad)
        my = float(seg["mid_y"]) + shift_along * math.sin(brad)

        mz = z_values[idx]
        pitch_deg = 0.0
        if z_at_station is not None:
            st0 = float(seg.get("start_station_m", seg.get("station_m", 0.0)))
            st1 = float(seg.get("end_station_m", seg.get("station_m", 0.0)))
            z0 = float(z_at_station(st0))
            z1 = float(z_at_station(st1))
            dz = z1 - z0
            if abs(dz) > 1e-4 and seg_len > 1e-4:
                pitch_deg = -math.degrees(math.atan2(dz, seg_len))
                render_len = math.hypot(render_len, dz)
                # Keep z_values[idx] as the base center Z (offset by z_fn vs z_at_station)
                # Wait: z_values[idx] is evaluated at midpoint; (z0+z1)/2 matches linear chord center.
                mz = (z0 + z1) / 2.0 + (z_values[idx] - float(z_at_station(float(seg.get("station_m", (st0 + st1) / 2.0)))))

        obj = box(
            f"{name_prefix}_{idx + 1}",
            layer,
            (mx, my, mz),
            (render_len, width_m, thickness_m),
            rotation_z_deg=bearing,
        )
        if abs(pitch_deg) > 0.05:
            obj["rotation_deg"] = (0.0, round(pitch_deg, 3), round(bearing, 3))
        objects.append(obj)
    return objects


def offset_corridor_segment_boxes(
    segments: list[dict],
    *,
    offset_m: float,
    side: str,
    width_m: float,
    thickness_m: float,
    z_center: float | list[float] | Callable[[dict], float],
    layer: str,
    name_prefix: str,
    z_at_station: Callable[[float], float] | None = None,
) -> list[dict]:
    """Corridor boxes miter-offset perpendicular to each segment centerline."""
    if not segments:
        return []

    sign = 1.0 if side == "left" else -1.0
    normals: list[tuple[float, float]] = []
    for seg in segments:
        rad = math.radians(seg["bearing_deg"])
        normals.append((-math.sin(rad) * sign, math.cos(rad) * sign))

    n_pts = len(segments) + 1
    raw_pts = [segments[0]["start"]] + [seg["end"] for seg in segments]
    offset_pts: list[tuple[float, float]] = []
    for i in range(n_pts):
        px, py = raw_pts[i]
        if i == 0:
            nx, ny = normals[0]
            miter = 1.0
        elif i == n_pts - 1:
            nx, ny = normals[-1]
            miter = 1.0
        else:
            ax, ay = normals[i - 1]
            bx, by = normals[i]
            sx, sy = ax + bx, ay + by
            slen = math.hypot(sx, sy)
            if slen < 1e-6:
                nx, ny = bx, by
                miter = 1.0
            else:
                nx, ny = sx / slen, sy / slen
                dot = max(0.5, nx * bx + ny * by)
                miter = min(1.8, 1.0 / dot)
        offset_pts.append((px + nx * offset_m * miter, py + ny * offset_m * miter))

    shifted: list[dict] = []
    for idx, seg in enumerate(segments):
        x0, y0 = offset_pts[idx]
        x1, y1 = offset_pts[idx + 1]
        olen = math.hypot(x1 - x0, y1 - y0)
        if olen < 1e-6:
            mx, my = offset_point(seg["mid_x"], seg["mid_y"], seg["bearing_deg"], offset_m, side)
            shifted.append({**seg, "mid_x": mx, "mid_y": my})
        else:
            obearing = _bearing_deg(x0, y0, x1, y1)
            shifted.append(
                {
                    **seg,
                    "length_m": olen,
                    "mid_x": (x0 + x1) / 2.0,
                    "mid_y": (y0 + y1) / 2.0,
                    "bearing_deg": obearing,
                    "start": (x0, y0),
                    "end": (x1, y1),
                }
            )
    return corridor_segment_boxes(
        shifted,
        width_m=width_m,
        thickness_m=thickness_m,
        z_center=z_center,
        layer=layer,
        name_prefix=name_prefix,
        z_at_station=z_at_station,
    )


def offset_point(x: float, y: float, bearing_deg: float, offset_m: float, side: str) -> tuple[float, float]:
    """Offset point perpendicular to bearing. side='left'|'right'."""
    rad = math.radians(bearing_deg)
    sign = 1.0 if side == "left" else -1.0
    nx = -math.sin(rad) * sign
    ny = math.cos(rad) * sign
    return x + nx * offset_m, y + ny * offset_m


def resolve_alignment_context(
    alignment_geojson: dict | None,
    center_lng: float | None,
    center_lat: float | None,
    *,
    min_length_m: float = MIN_ALIGNMENT_LENGTH_M,
) -> AlignmentContext | None:
    coords = parse_linestring_coords(alignment_geojson)
    if coords is None:
        return None

    length_m = float(line_length_lnglat(coords))
    if length_m < min_length_m:
        logger.info(
            "Alignment too short (%.1fm < %.1fm); will use straight fallback",
            length_m,
            min_length_m,
        )
        return None

    lngs = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    anchor_lng = center_lng if center_lng is not None else (min(lngs) + max(lngs)) / 2
    anchor_lat = center_lat if center_lat is not None else (min(lats) + max(lats)) / 2

    centerline_xy = line_to_local_xy(coords, anchor_lng, anchor_lat)
    xy_length = polyline_length_xy(centerline_xy)
    if xy_length < min_length_m:
        logger.info(
            "Local centerline too short (%.1fm); will use straight fallback",
            xy_length,
        )
        return None

    return AlignmentContext(
        mode="alignment",
        length_m=length_m,
        centerline_xy=centerline_xy,
        center_lng=anchor_lng,
        center_lat=anchor_lat,
        coords_lnglat=coords,
    )
