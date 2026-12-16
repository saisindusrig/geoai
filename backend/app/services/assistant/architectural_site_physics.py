"""Architectural Site Analysis Physics: solar geometry, terrain watershed, microclimate, eroded buildable envelope, synthesis, and anti-mistake auditing."""

from __future__ import annotations

import logging
import math
import re
from typing import Any

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

logger = logging.getLogger(__name__)

# Cardinal quadrant unit vectors in local ENU (+X East, +Y North)
_DIR_VECTORS: dict[str, tuple[float, float]] = {
    "N": (0.0, 1.0),
    "NE": (0.7071, 0.7071),
    "E": (1.0, 0.0),
    "SE": (0.7071, -0.7071),
    "S": (0.0, -1.0),
    "SW": (-0.7071, -0.7071),
    "W": (-1.0, 0.0),
    "NW": (-0.7071, 0.7071),
}

_CARDINAL_DIRS: tuple[str, str, str, str] = ("N", "E", "S", "W")


def compass_direction(dx: float, dy: float) -> str:
    """Return 8-point compass direction from local ENU vector (+X East, +Y North)."""
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return "on-site"
    ang = (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((ang + 22.5) // 45.0) % 8]


def _closest_cardinal(direction: str) -> str:
    d = (direction or "S").upper()
    if d in _CARDINAL_DIRS:
        return d
    if d.startswith("N"):
        return "N"
    if d.startswith("S"):
        return "S"
    if d == "E" or d.endswith("E"):
        return "E"
    return "W"


def _opposite_cardinal(direction: str) -> str:
    c = _closest_cardinal(direction)
    return {"N": "S", "S": "N", "E": "W", "W": "E"}[c]


def _meters_per_deg(lat_deg: float) -> tuple[float, float]:
    """WGS84 meridian & parallel meters-per-degree around centroid latitude."""
    phi = math.radians(lat_deg)
    m_per_lat = 111132.92 - 559.82 * math.cos(2.0 * phi) + 1.175 * math.cos(4.0 * phi)
    m_per_lng = max(1000.0, 111412.84 * math.cos(phi) - 93.5 * math.cos(3.0 * phi))
    return m_per_lat, m_per_lng


def _parse_height_m(height_raw: Any, levels_raw: Any) -> tuple[float, str]:
    """Parse building height in metres from OSM `height` or `building:levels` tags."""
    if height_raw is not None:
        m = re.search(r"(\d+(?:\.\d+)?)", str(height_raw))
        if m:
            val = max(2.5, min(600.0, float(m.group(1))))
            return round(val, 2), "OSM_HEIGHT_TAG"
    if levels_raw is not None:
        m = re.search(r"(\d+(?:\.\d+)?)", str(levels_raw))
        if m:
            levels = max(1.0, min(150.0, float(m.group(1))))
            return round(levels * 3.2, 2), "ESTIMATED_FROM_OSM_LEVELS"
    return 6.4, "DEFAULT_ASSUMED_2F"


def _solar_position(lat_deg: float, decl_deg: float, hour_angle_deg: float) -> tuple[float, float]:
    """Return (altitude_deg, clockwise_azimuth_from_north_deg) for solar hour angle."""
    phi = math.radians(lat_deg)
    dec = math.radians(decl_deg)
    w = math.radians(hour_angle_deg)
    sin_alt = max(-1.0, min(1.0, math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(w)))
    alt_deg = math.degrees(math.asin(sin_alt))
    east = -math.cos(dec) * math.sin(w)
    north = math.cos(phi) * math.sin(dec) - math.sin(phi) * math.cos(dec) * math.cos(w)
    az_deg = (math.degrees(math.atan2(east, north)) + 360.0) % 360.0
    return round(alt_deg, 2), round(az_deg, 2)


def _daylight_stats(lat_deg: float, decl_deg: float) -> dict[str, Any]:
    phi = math.radians(lat_deg)
    dec = math.radians(decl_deg)
    cos_phi = max(1e-6, math.cos(phi))
    cos_w0 = max(-1.0, min(1.0, -math.tan(phi) * math.tan(dec)))
    w0 = math.acos(cos_w0)
    daylight_hrs = round((24.0 / math.pi) * w0, 2)
    noon_alt, noon_az = _solar_position(lat_deg, decl_deg, 0.0)
    morning_alt, morning_az = _solar_position(lat_deg, decl_deg, -30.0)  # 10:00 solar
    afternoon_alt, afternoon_az = _solar_position(lat_deg, decl_deg, 45.0)  # 15:00 solar
    cos_sr = max(-1.0, min(1.0, math.sin(dec) / cos_phi))
    sr_az = round(math.degrees(math.acos(cos_sr)), 1)
    ss_az = round(360.0 - sr_az, 1)
    return {
        "declinationDeg": round(decl_deg, 2),
        "noonAltitudeDeg": noon_alt,
        "noonAzimuthDeg": noon_az,
        "sunriseAzimuthDeg": sr_az,
        "sunsetAzimuthDeg": ss_az,
        "daylightHours": daylight_hrs,
        "morning10AltitudeDeg": morning_alt,
        "morning10AzimuthDeg": morning_az,
        "afternoon15AltitudeDeg": afternoon_alt,
        "afternoon15AzimuthDeg": afternoon_az,
    }


def compute_solar_envelope(
    lat_deg: float,
    lng_deg: float,
    parcel_bearing_deg: float = 0.0,
    aspect_ratio: float = 1.2,
    neighbor_buildings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute solstice/equinox sun paths, shadow-throw checks, and optimal passive solar bearing."""
    lat = max(-89.5, min(89.5, float(lat_deg)))
    winter_decl = -23.44 if lat >= 0 else 23.44
    summer_decl = 23.44 if lat >= 0 else -23.44

    winter = _daylight_stats(lat, winter_decl)
    equinox = _daylight_stats(lat, 0.0)
    summer = _daylight_stats(lat, summer_decl)

    equator_facing = "S" if lat >= 10.0 else ("N" if lat <= -10.0 else "N/S Dual")
    equator_side = "S" if lat >= 0 else "N"

    # Evaluate neighbor shadow-throw during Winter Noon and Winter 15:00
    shadowing_neighbors: list[dict[str, Any]] = []
    buildings = neighbor_buildings or []
    w_alt = max(6.0, float(winter["noonAltitudeDeg"]))
    w_az = math.radians(float(winter["noonAzimuthDeg"]))
    shadow_dx_unit = -math.sin(w_az)
    shadow_dy_unit = -math.cos(w_az)

    for b in buildings:
        dx = float(b.get("dxM") or 0.0)
        dy = float(b.get("dyM") or 0.0)
        edge_dist = float(b.get("distanceM") or 0.0)
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            continue
        est_h, h_src = _parse_height_m(b.get("height"), b.get("levels"))
        shadow_len = est_h / math.tan(math.radians(w_alt))
        dist_cent = math.hypot(dx, dy)
        # Unit vector from neighbor toward site center: (-dx, -dy) / dist_cent
        to_site_x, to_site_y = -dx / max(0.1, dist_cent), -dy / max(0.1, dist_cent)
        align_dot = shadow_dx_unit * to_site_x + shadow_dy_unit * to_site_y
        if align_dot >= 0.45 and shadow_len >= max(1.5, edge_dist):
            shadowing_neighbors.append(
                {
                    "name": b.get("name") or "(neighbor)",
                    "direction": b.get("direction") or compass_direction(dx, dy),
                    "distanceM": round(edge_dist, 1),
                    "estimatedHeightM": est_h,
                    "heightSource": h_src,
                    "winterNoonShadowLengthM": round(shadow_len, 1),
                    "penetrationM": round(shadow_len - edge_dist, 1),
                }
            )

    overshadow_risk = "HIGH" if any(n["penetrationM"] >= 6.0 for n in shadowing_neighbors) else (
        "MODERATE" if shadowing_neighbors else "LOW"
    )

    # ENU parcel bearing wrapped to [-90, 90] (0 = E-W long axis; +90/-90 = N-S long axis)
    wrapped_parcel = ((float(parcel_bearing_deg) + 90.0) % 180.0) - 90.0
    if abs(wrapped_parcel) <= 20.0:
        optimal_axis = round(wrapped_parcel, 1)
        orientation_note = f"Parcel axis ({wrapped_parcel:+.1f} deg ENU) already aligns within +/-20 deg of East-West solar axis."
    elif aspect_ratio < 1.38:
        optimal_axis = 0.0
        orientation_note = "Nearly square parcel allows rotating massing cleanly to 0 deg East-West long axis for optimal North/South glazing."
    else:
        # Respect elongated parcel envelope but mitigate West/East heat exposure
        optimal_axis = round(wrapped_parcel, 1)
        orientation_note = (
            f"Elongated parcel ({aspect_ratio:.2f}:1) favors {wrapped_parcel:+.1f} deg alignment with envelope; "
            "buffer exposed East/West flanks using deep shading fins and stair/service cores."
        )

    high_cooling_lat = abs(lat) < 35.0
    west_risk = "HIGH" if (high_cooling_lat or abs(wrapped_parcel) > 35.0) else "MODERATE"
    shading_sides = ["W"]
    if high_cooling_lat:
        shading_sides.append("E")
    if abs(lat) >= 12.0:
        shading_sides.append(equator_side)

    return {
        "latitudeDeg": round(lat, 5),
        "longitudeDeg": round(float(lng_deg), 5),
        "hemisphere": "Northern" if lat >= 0 else "Southern",
        "winterSolstice": winter,
        "equinox": equinox,
        "summerSolstice": summer,
        "equatorFacingSide": equator_side,
        "equatorFacingLabel": equator_facing,
        "optimalSolarAxisDeg": optimal_axis,
        "parcelEnuBearingDeg": round(wrapped_parcel, 1),
        "orientationTradeoffNote": orientation_note,
        "westThermalRisk": west_risk,
        "solarShadingSides": shading_sides,
        "overshadowingRisk": overshadow_risk,
        "shadowingNeighbors": shadowing_neighbors[:4],
    }


def _solve_plane_3x3(pts_xyz: list[tuple[float, float, float]]) -> tuple[float, float, float] | None:
    """Solve least-squares plane z = a*x + b*y + c via Gaussian elimination with ridge fallback."""
    if len(pts_xyz) < 3:
        return None
    sxx = sxy = sx = syy = sy = sxz = syz = sz = 0.0
    n = float(len(pts_xyz))
    for x, y, z in pts_xyz:
        sxx += x * x
        sxy += x * y
        sx += x
        syy += y * y
        sy += y
        sxz += x * z
        syz += y * z
        sz += z
    reg = 1e-6
    A = [
        [sxx + reg, sxy, sx, sxz],
        [sxy, syy + reg, sy, syz],
        [sx, sy, n + reg, sz],
    ]
    for i in range(3):
        piv = max(range(i, 3), key=lambda r: abs(A[r][i]))
        A[i], A[piv] = A[piv], A[i]
        if abs(A[i][i]) < 1e-10:
            return None
        inv = 1.0 / A[i][i]
        for j in range(i, 4):
            A[i][j] *= inv
        for r in range(3):
            if r == i:
                continue
            factor = A[r][i]
            for j in range(i, 4):
                A[r][j] -= factor * A[i][j]
    return float(A[0][3]), float(A[1][3]), float(A[2][3])


def compute_terrain_watershed(
    samples_xyz: list[tuple[float, float, float]],
    relief_m: float,
    scalar_slope_pct: float | None,
) -> dict[str, Any]:
    """Compute slope gradient plane, aspect azimuth, downslope drainage side, and plinth strategy."""
    fit = _solve_plane_3x3(samples_xyz) if len(samples_xyz) >= 4 else None
    if fit is not None:
        a, b, _ = fit
        plane_slope = round(100.0 * math.hypot(a, b), 2)
        if math.hypot(a, b) > 1e-4:
            down_bearing = round((math.degrees(math.atan2(-a, -b)) + 360.0) % 360.0, 1)
            down_dir = compass_direction(-a, -b)
            up_dir = compass_direction(a, b)
        else:
            down_bearing, down_dir, up_dir = 0.0, "flat", "flat"
    else:
        plane_slope = float(scalar_slope_pct or 0.0)
        unmeasured = len(samples_xyz) < 4
        down_bearing = 0.0
        down_dir = "unmeasured" if unmeasured else "flat"
        up_dir = "unmeasured" if unmeasured else "flat"

    eff_slope = max(float(plane_slope or 0.0), float(scalar_slope_pct or 0.0))
    if len(samples_xyz) < 4 and scalar_slope_pct is None:
        plinth = "flat_pad"
        advice = "Terrain elevation unavailable: flat-pad assumption pending ground survey; maintain positive perimeter drainage."
    elif eff_slope < 3.0 and relief_m < 1.5:
        plinth = "flat_pad"
        advice = "Flat grading (<3% slope): standard level plinth with perimeter apron drainage away from walls."
    elif eff_slope < 8.0 and relief_m < 4.5:
        plinth = "gentle_terraced"
        advice = f"Gentle-to-moderate slope ({eff_slope:.1f}% down to {down_dir}): step floor slabs or use cut/fill balanced terraces with upslope catch drain on {up_dir}."
    elif eff_slope < 15.0:
        plinth = "stepped_split_level"
        advice = f"Sloped hillside ({eff_slope:.1f}% down to {down_dir}): split-level terraced plinth with retaining walls and stepped foundation piers."
    else:
        plinth = "steep_retaining_required"
        advice = f"Steep grade ({eff_slope:.1f}% down to {down_dir}): engineered retaining walls, deep piers/piles, and geotechnical slope stability investigation required."

    return {
        "effectiveSlopePct": round(eff_slope, 2),
        "planeGradientSlopePct": round(plane_slope, 2),
        "reliefM": round(float(relief_m), 2),
        "downslopeBearingDeg": down_bearing,
        "downslopeDirection": down_dir,
        "upslopeDirection": up_dir,
        "stormwaterSwaleSide": _closest_cardinal(down_dir) if down_dir not in ("flat", "on-site", "unmeasured") else "S",
        "plinthStrategy": plinth,
        "watershedNote": advice,
    }


def compute_climate_microclimate(
    lat_deg: float,
    lng_deg: float,
    mean_elevation_m: float | None = None,
    wind_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify architectural thermal regime & passive strategies from latitude, elevation, and optional wind rose."""
    abs_lat = abs(float(lat_deg))
    elev = float(mean_elevation_m) if mean_elevation_m is not None else 50.0
    eff_lat = abs_lat + max(0.0, elev - 250.0) / 150.0  # altitude temperature moderation

    if eff_lat < 17.5:
        regime = "TROPICAL_COOLING"
        prevailing_wind = "SW / ENE Trade & Monsoon Corridor (model proxy)"
        shelter_side = "W"
        strategies = [
            "Maximize cross-ventilation apertures facing seasonal breeze corridors.",
            "Deep external roof overhangs (>= 1.2 m) and brise-soleil on East/West walls.",
            "High thermal reflectance roofs and shaded outdoor transition verandas.",
        ]
    elif eff_lat < 29.0:
        regime = "SUBTROPICAL_OR_HIGHLAND" if elev >= 600.0 else "HOT_SUBTROPICAL_COOLING"
        prevailing_wind = "W / SW Seasonal Breeze (model proxy)"
        shelter_side = "W"
        strategies = [
            "Buffer afternoon West solar heat via stair/service core and small punched glazing.",
            "Adopt internal shaded courtyard or vented double-skin facade to lower cooling loads.",
            "Use breathable stack-ventilation shafts and light-colored high-albedo roofs.",
        ]
    elif eff_lat < 48.0:
        regime = "TEMPERATE_MIXED"
        prevailing_wind = "W / NW Prevailing Westerlies (model proxy)"
        shelter_side = "N" if lat_deg >= 0 else "S"
        strategies = [
            "Open primary glazing toward Equator-facing side for low winter passive solar gain.",
            "Tune summer horizontal overhang depth to block high-angle summer solstice sun.",
            "Use evergreen buffer/core mass against cold polar/winter wind side.",
        ]
    else:
        regime = "COLD_HEATING"
        prevailing_wind = "W / NW Winter Storm Axis (model proxy)"
        shelter_side = "N" if lat_deg >= 0 else "S"
        strategies = [
            "Compact building form (low surface-to-volume ratio) to minimize conductive heat loss.",
            "Concentrate habitable triple-glazed rooms toward Equator-facing orientation.",
            "Locate airlock vestibules and service zones on winter-windward side.",
        ]

    src = "LATITUDE_ELEVATION_MODEL"
    if isinstance(wind_override, dict) and wind_override.get("prevailingDirection"):
        prevailing_wind = f"{wind_override['prevailingDirection']} ({wind_override.get('meanSpeedMs', '?')} m/s climatology)"
        src = "EXTERNAL_CLIMATE_NORMAL"

    return {
        "climateRegime": regime,
        "evidenceSource": src,
        "meanElevationM": round(elev, 1) if mean_elevation_m is not None else None,
        "indicativeWindCorridor": prevailing_wind,
        "windShelterSide": shelter_side,
        "passiveStrategies": strategies,
    }


def _road_frontage_setback_m(highway: str) -> float:
    h = (highway or "").lower()
    if h in ("motorway", "trunk", "primary", "primary_link"):
        return 6.0
    if h in ("secondary", "tertiary", "secondary_link", "tertiary_link"):
        return 4.5
    return 3.0


def _is_noisy_highway(highway: str) -> bool:
    return (highway or "").lower() in ("motorway", "trunk", "primary", "secondary")


def compute_buildable_envelope(
    boundary_geojson: dict | None,
    parcel_metrics: dict[str, Any],
    surrounding: dict[str, Any],
    crossings: dict[str, Any],
    tree_points_enu: list[tuple[float, float]] | None = None,
    waterway_lines_enu: list[list[tuple[float, float]]] | None = None,
) -> dict[str, Any]:
    """Erode parcel polygon by hierarchical setbacks, waterway buffers, and in-parcel tree TPZs."""
    pw = float(parcel_metrics.get("widthM") or 30.0)
    pd = float(parcel_metrics.get("depthM") or 30.0)
    gross_area = float(parcel_metrics.get("areaSqm") or (pw * pd))
    c_lat = float(parcel_metrics.get("centerLat") or 0.0)
    c_lng = float(parcel_metrics.get("centerLng") or 0.0)
    m_lat, m_lng = _meters_per_deg(c_lat)

    # Build local ENU polygon around parcel centroid
    poly_m: Polygon | None = None
    if isinstance(boundary_geojson, dict) and boundary_geojson.get("type") == "Polygon":
        ring = (boundary_geojson.get("coordinates") or [[]])[0]
        if len(ring) >= 3:
            pts = [((float(c[0]) - c_lng) * m_lng, (float(c[1]) - c_lat) * m_lat) for c in ring]
            cand = Polygon(pts).buffer(0)
            if isinstance(cand, Polygon) and cand.is_valid and cand.area > 1.0:
                poly_m = cand
    if poly_m is None:
        poly_m = Polygon([(-pw / 2, -pd / 2), (pw / 2, -pd / 2), (pw / 2, pd / 2), (-pw / 2, pd / 2)])
        gross_area = poly_m.area

    roads = surrounding.get("nearestRoads") or []
    nearest_road = roads[0] if roads else {}
    primary_dir = _closest_cardinal(str(nearest_road.get("direction") or "S"))
    primary_hw = str(nearest_road.get("highway") or "residential")
    front_setback = _road_frontage_setback_m(primary_hw)
    side_rear_setback = 3.0

    secondary_dir = _opposite_cardinal(primary_dir)
    for r in roads[1:]:
        d_c = _closest_cardinal(str(r.get("direction") or ""))
        if d_c != primary_dir and float(r.get("distanceM") or 999.0) <= 25.0:
            secondary_dir = d_c
            break

    # Apply base uniform negative setback of side_rear_setback, plus extra front setback along primary road face
    eroded: Any = poly_m.buffer(-side_rear_setback, join_style=2, mitre_limit=2.0)
    extra_front = max(0.0, front_setback - side_rear_setback)
    minx, miny, maxx, maxy = poly_m.bounds
    if extra_front > 0.1 and not eroded.is_empty:
        # Clip strip along the primary street edge inside bbox
        if primary_dir == "S":
            clip = Polygon([(minx - 5, miny - 5), (maxx + 5, miny - 5), (maxx + 5, miny + front_setback), (minx - 5, miny + front_setback)])
        elif primary_dir == "N":
            clip = Polygon([(minx - 5, maxy - front_setback), (maxx + 5, maxy - front_setback), (maxx + 5, maxy + 5), (minx - 5, maxy + 5)])
        elif primary_dir == "E":
            clip = Polygon([(maxx - front_setback, miny - 5), (maxx + 5, miny - 5), (maxx + 5, maxy + 5), (maxx - front_setback, maxy + 5)])
        else:
            clip = Polygon([(minx - 5, miny - 5), (minx + front_setback, miny - 5), (minx + front_setback, maxy + 5), (minx - 5, maxy + 5)])
        eroded = eroded.difference(clip)

    # Subtract waterway 15m hydraulic setback if intersecting waterways exist
    for wpts in waterway_lines_enu or []:
        if len(wpts) >= 2:
            eroded = eroded.difference(LineString(wpts).buffer(15.0))

    # Subtract 4.0 m Tree Protection Zones (TPZ) for mapped in-parcel trees
    tpz_list = list(tree_points_enu or [])
    tree_exclusion_applied = False
    if tpz_list and not eroded.is_empty:
        tpz_union = unary_union([Point(tx, ty).buffer(4.0) for tx, ty in tpz_list])
        cand_after_trees = eroded.difference(tpz_union)
        if isinstance(cand_after_trees, MultiPolygon):
            cand_after_trees = max(cand_after_trees.geoms, key=lambda g: g.area)
        if not cand_after_trees.is_empty and cand_after_trees.area >= 16.0:
            eroded = cand_after_trees
            tree_exclusion_applied = True

    if isinstance(eroded, MultiPolygon) and len(eroded.geoms) > 0:
        eroded = max(eroded.geoms, key=lambda g: g.area)

    envelope_cramped = False
    if eroded.is_empty or eroded.area < 16.0:
        # Micro-parcel fallback: preserve proportional 1.5m envelope and flag warning
        eroded = poly_m.buffer(-1.2, join_style=2, mitre_limit=2.0)
        if eroded.is_empty or eroded.area < 4.0:
            eroded = poly_m.scale(0.75, 0.75, origin="centroid")
        envelope_cramped = True

    net_area = round(max(4.0, float(eroded.area)), 1)
    loss_pct = round(max(0.0, min(95.0, (1.0 - net_area / max(1.0, gross_area)) * 100.0)), 1)
    rect = eroded.minimum_rotated_rectangle
    rcoords = list(rect.exterior.coords) if hasattr(rect, "exterior") else []
    bw, bd, b_deg = max(4.0, pw * 0.72), max(4.0, pd * 0.72), float(parcel_metrics.get("parcelBearingDeg") or 0.0)
    if len(rcoords) >= 4:
        e1x, e1y = rcoords[1][0] - rcoords[0][0], rcoords[1][1] - rcoords[0][1]
        e2x, e2y = rcoords[2][0] - rcoords[1][0], rcoords[2][1] - rcoords[1][1]
        l1, l2 = math.hypot(e1x, e1y), math.hypot(e2x, e2y)
        if l1 >= l2:
            bw, bd, b_deg = l1, l2, math.degrees(math.atan2(e1y, e1x))
        else:
            bw, bd, b_deg = l2, l1, math.degrees(math.atan2(e2y, e2x))

    # Classify noisy vs calm edges
    noisy_edges: list[str] = []
    for r in roads:
        if _is_noisy_highway(str(r.get("highway") or "")) and float(r.get("distanceM") or 999.0) <= 35.0:
            c = _closest_cardinal(str(r.get("direction") or ""))
            if c not in noisy_edges:
                noisy_edges.append(c)
    if crossings.get("railways"):
        noisy_edges.append(_opposite_cardinal(primary_dir))
    calm_edges = [d for d in _CARDINAL_DIRS if d not in noisy_edges]
    if not calm_edges:
        calm_edges = [_opposite_cardinal(primary_dir)]

    def _ring_xy(p: Any) -> list[list[float]]:
        if not isinstance(p, Polygon):
            return []
        coords = list(p.exterior.coords)
        step = max(1, len(coords) // 24)
        return [[round(float(pt[0]), 2), round(float(pt[1]), 2)] for pt in coords[::step][:24]]

    return {
        "grossAreaSqm": round(gross_area, 1),
        "netBuildableAreaSqm": net_area,
        "setbackLossPct": loss_pct,
        "inscribedMaxWidthM": round(max(4.0, bw), 2),
        "inscribedMaxDepthM": round(max(4.0, bd), 2),
        "erodedBearingDeg": round(b_deg, 1),
        "frontSetbackAssumedM": front_setback,
        "sideRearSetbackAssumedM": side_rear_setback,
        "waterwayBufferApplied": bool(waterway_lines_enu),
        "treeExclusionApplied": tree_exclusion_applied,
        "treeProtectionZoneRadiusM": 4.0,
        "envelopeCramped": envelope_cramped,
        "primaryFrontageSide": primary_dir,
        "serviceAccessSide": secondary_dir,
        "noisyEdges": noisy_edges,
        "calmEdges": calm_edges,
        "setbackProvenance": "CONCEPTUAL_SETBACK_ASSUMPTION",
        "parcelPolygonEnu": _ring_xy(poly_m),
        "buildablePolygonEnu": _ring_xy(eroded),
        "treeCirclesEnu": [[round(tx, 2), round(ty, 2), 4.0] for tx, ty in tpz_list[:12]],
    }


def build_site_synthesis(core_elements: dict[str, Any]) -> dict[str, Any]:
    """Translate 8-pillar Core Elements into actionable spatial zoning and design directives."""
    solar = core_elements["solarGeometry"]
    topo = core_elements["topographyWatershed"]
    climate = core_elements["climateMicroclimate"]
    env = core_elements["buildableEnvelope"]
    loc = core_elements["locationContext"]

    primary_entry = env["primaryFrontageSide"]
    service_side = env["serviceAccessSide"]
    noisy = env["noisyEdges"]
    calm = env["calmEdges"]
    eq_side = solar["equatorFacingSide"]

    # Choose service & core buffer side: prefer noisy/West thermal exposure without blocking calm park daylight
    core_candidates = [d for d in noisy if d != primary_entry]
    if core_candidates:
        core_side = core_candidates[0]
    elif "W" in _CARDINAL_DIRS and "W" != primary_entry:
        core_side = "W"
    else:
        core_side = service_side

    quiet_daylight_side = next((d for d in calm if d in (eq_side, "N", "S") and d != core_side), calm[0])

    directives = [
        f"Orientation: Align long facade toward {solar['optimalSolarAxisDeg']:+.1f} deg ENU; {solar['orientationTradeoffNote']}",
        f"Buildable Envelope: Keep ground footprint strictly inside {env['netBuildableAreaSqm']} m2 setback-eroded core ({env['inscribedMaxWidthM']} x {env['inscribedMaxDepthM']} m max) with {env['frontSetbackAssumedM']} m front setback on {primary_entry}.",
        f"Circulation Split: Place public lobby & drop-off along {primary_entry} road edge; route service/loading/parking off {service_side} to prevent pedestrian conflict.",
        f"Thermal & Acoustic Zoning: Cluster stair/elevator core and utility rooms on {core_side} edge (buffers West sun & arterial noise); open primary habitable glazing toward {quiet_daylight_side}.",
        f"Topography & Drainage: {topo['watershedNote']} Keep low stormwater swale/bioswale open along {topo['stormwaterSwaleSide']}.",
    ]
    if solar["shadowingNeighbors"]:
        top_n = solar["shadowingNeighbors"][0]
        directives.append(
            f"Neighbor Shading: {top_n['name']} ({top_n['estimatedHeightM']} m to {top_n['direction']}) throws a {top_n['winterNoonShadowLengthM']} m winter shadow; step upper levels back or lift courtyard glazing."
        )
    if loc["treesInsideParcel"] > 0:
        directives.append(
            f"Tree Preservation: Protect {loc['treesInsideParcel']} mapped on-site tree(s) with 4.0 m root protection zones using Courtyard, L-Shape, or Pavilion massing."
        )

    return {
        "optimalOrientationDeg": solar["optimalSolarAxisDeg"],
        "primaryEntrySide": primary_entry,
        "serviceAccessSide": service_side,
        "serviceCoreSide": core_side,
        "acousticBufferSide": noisy[0] if noisy else core_side,
        "quietDaylightSide": quiet_daylight_side,
        "stormwaterSwaleSide": topo["stormwaterSwaleSide"],
        "plinthStrategy": topo["plinthStrategy"],
        "solarShadingSides": solar["solarShadingSides"],
        "passiveStrategies": climate["passiveStrategies"],
        "designDirectives": directives,
    }


def audit_architectural_mistakes(
    core_elements: dict[str, Any],
    synthesis: dict[str, Any],
    proposed_options: list[dict[str, Any]] | None = None,
    *,
    requested_floors: int | None = None,
) -> list[dict[str, Any]]:
    """Run deterministic 7-rule Common Mistakes check against site constraints and options."""
    loc = core_elements["locationContext"]
    topo = core_elements["topographyWatershed"]
    solar = core_elements["solarGeometry"]
    env = core_elements["buildableEnvelope"]
    eco = core_elements["ecologyAndGround"]
    max_neighbor_floors = int(loc.get("maxNeighborFloors") or 0)
    floors = int(requested_floors or 4)
    slope = float(topo.get("effectiveSlopePct") or 0.0)

    audits: list[dict[str, Any]] = []

    # M1: Street frontage hierarchy & blind back risk
    has_road = loc.get("roadCountNearby", 0) > 0
    audits.append({
        "id": "M1_STREET_FRONTAGE",
        "title": "Street Frontage & Arrival Orientation",
        "severity": "MEDIUM",
        "status": "PASS" if has_road else "WARN",
        "finding": (
            f"Primary street frontage resolved on {synthesis['primaryEntrySide']} edge."
            if has_road
            else "No nearby OSM road mapped; assumed default S frontage pending survey."
        ),
        "remediation": f"Orient active lobby/canopy toward {synthesis['primaryEntrySide']} street line; never turn a blank service back to the main street.",
    })

    # M2: Solar overheating & overshadowing
    m2_risk = solar["overshadowingRisk"] == "HIGH" or (solar["westThermalRisk"] == "HIGH" and not solar["solarShadingSides"])
    m2_status = "RISK" if solar["overshadowingRisk"] == "HIGH" else ("WARN" if solar["westThermalRisk"] == "HIGH" else "PASS")
    audits.append({
        "id": "M2_SOLAR_AND_OVERSHADOWING",
        "title": "Solar Thermal Load & Neighbor Overshadowing",
        "severity": "HIGH",
        "status": m2_status if not m2_risk else "RISK",
        "finding": (
            f"Winter noon sun alt {solar['winterSolstice']['noonAltitudeDeg']} deg; {len(solar['shadowingNeighbors'])} neighbor shadow overlap(s); West thermal risk={solar['westThermalRisk']}."
        ),
        "remediation": f"Minimize unshaded glazing on {'/'.join(solar['solarShadingSides'])}; buffer West wall with stair/service core and external louvers.",
    })

    # M3: Flat z=0 slab on sloped terrain / drainage swale
    m3_status = "RISK" if slope >= 8.0 else ("WARN" if slope >= 4.0 else "PASS")
    audits.append({
        "id": "M3_TOPOGRAPHY_AND_DRAINAGE",
        "title": "Flat-Slab Assumption on Slope & Runoff Swale",
        "severity": "HIGH",
        "status": m3_status,
        "finding": f"Effective terrain slope is {slope:.1f}% (relief {topo['reliefM']} m) sloping down toward {topo['downslopeDirection']}.",
        "remediation": f"Use {topo['plinthStrategy'].replace('_', ' ')} framing instead of flat slab-on-grade and keep stormwater swale clear on {topo['stormwaterSwaleSide']}.",
    })

    # M4: Pedestrian vs vehicle/service circulation collision
    single_access = synthesis["serviceAccessSide"] == synthesis["primaryEntrySide"] or loc.get("roadCountNearby", 0) <= 1
    audits.append({
        "id": "M4_CIRCULATION_SEPARATION",
        "title": "Public Entry vs Service/Loading Separation",
        "severity": "MEDIUM",
        "status": "WARN" if single_access else "PASS",
        "finding": f"Single-frontage parcel requires dedicated internal driveway split away from pedestrian lobby ({synthesis['primaryEntrySide']})."
        if single_access
        else f"Dual separation planned: lobby on {synthesis['primaryEntrySide']}, service lane on {synthesis['serviceAccessSide']}.",
        "remediation": "Separate heavy service/trash/fire access lanes from pedestrian drop-off plaza with >= 6.0 m turning radius.",
    })

    # M5: Setback & tree root trespass
    over_budget = False
    if proposed_options:
        for opt in proposed_options:
            if not opt.get("setbackCompliant", True) or not opt.get("treePreservationOk", True):
                over_budget = True
                break
    m5_status = "RISK" if over_budget else ("WARN" if env["envelopeCramped"] or loc["treesInsideParcel"] > 0 else "PASS")
    audits.append({
        "id": "M5_SETBACK_AND_TREE_TRESPASS",
        "title": "Buildable Setback & Tree Protection Boundary",
        "severity": "HIGH",
        "status": m5_status,
        "finding": f"Net buildable envelope {env['netBuildableAreaSqm']} m2 ({100.0 - env['setbackLossPct']:.1f}% of gross plot); {loc['treesInsideParcel']} tree(s) on site.",
        "remediation": "Keep all footings and slabs inside eroded setback polygon; select Courtyard/L-Shape/Pavilion around 4.0 m tree TPZ circles.",
    })

    # M6: Unverified Geotech / Utilities / Municipal Bylaws
    unknown_keys = eco.get("unknownFieldNames") or []
    audits.append({
        "id": "M6_UNVERIFIED_SITE_BOUNDARIES",
        "title": "Unverified Soil, Groundwater, Utilities & Bylaws",
        "severity": "HIGH",
        "status": "WARN",
        "finding": f"Unverified project fields: {', '.join(unknown_keys) or 'SOIL_BEARING_CAPACITY, GROUNDWATER, UTILITIES, LOCAL_CODE'}.",
        "remediation": "Treat setback/soil/FAR numbers as [PREVIEW_ASSUMPTION] conceptual placeholders until geotechnical borehole, utility trace, and authority zoning checks are supplied.",
    })

    # M7: Context scale shock & acoustic buffer
    scale_shock = max_neighbor_floors > 0 and floors > max(max_neighbor_floors * 2.2, 5)
    m7_status = "WARN" if (scale_shock or bool(env["noisyEdges"])) else "PASS"
    audits.append({
        "id": "M7_SCALE_AND_ACOUSTIC_CONTEXT",
        "title": "Neighbor Height Scale & Acoustic Edge Buffering",
        "severity": "MEDIUM",
        "status": m7_status,
        "finding": f"Max neighbor height ~{max_neighbor_floors or 'unmapped'}F vs planned {floors}F; noisy edges: {', '.join(env['noisyEdges']) or 'none'}.",
        "remediation": "Step upper floors back (`podium_tower`) beside low-rise neighbors and place mechanical/core buffer against noisy arterial corridors.",
    })

    return audits


def build_architectural_site_report(
    *,
    lat_deg: float,
    lng_deg: float,
    boundary_geojson: dict | None,
    parcel_metrics: dict[str, Any],
    surrounding: dict[str, Any],
    crossings: dict[str, Any],
    terrain_profile: dict[str, Any],
    samples_xyz: list[tuple[float, float, float]],
    tree_points_enu: list[tuple[float, float]] | None = None,
    waterway_lines_enu: list[list[tuple[float, float]]] | None = None,
    unknown_fields: list[str] | None = None,
    wind_override: dict[str, Any] | None = None,
    requested_floors: int = 6,
) -> dict[str, Any]:
    """Assemble full 8-Core-Element report, Spatial Synthesis, and 7-Rule Mistakes Audit."""
    pw = float(parcel_metrics.get("widthM") or 30.0)
    pd = float(parcel_metrics.get("depthM") or 30.0)
    aspect_ratio = max(pw, pd) / max(1.0, min(pw, pd))

    # Build neighbor building offsets for shadow throw + context height stats
    m_lat, m_lng = _meters_per_deg(lat_deg)
    raw_buildings = surrounding.get("nearestBuildings") or []
    neighbor_heights: list[int] = []
    for nb in raw_buildings:
        lv_raw = nb.get("levels")
        if lv_raw is not None:
            m = re.search(r"(\d+)", str(lv_raw))
            if m:
                neighbor_heights.append(int(m.group(1)))
        elif nb.get("height"):
            h_m, _ = _parse_height_m(nb.get("height"), None)
            neighbor_heights.append(max(1, round(h_m / 3.2)))

    solar = compute_solar_envelope(
        lat_deg,
        lng_deg,
        parcel_bearing_deg=float(parcel_metrics.get("parcelBearingDeg") or 0.0),
        aspect_ratio=aspect_ratio,
        neighbor_buildings=raw_buildings,
    )
    topo = compute_terrain_watershed(
        samples_xyz,
        relief_m=float(terrain_profile.get("reliefM") or 0.0),
        scalar_slope_pct=terrain_profile.get("slopePct"),
    )
    climate = compute_climate_microclimate(
        lat_deg,
        lng_deg,
        mean_elevation_m=terrain_profile.get("avgElevationM"),
        wind_override=wind_override,
    )
    envelope = compute_buildable_envelope(
        boundary_geojson,
        parcel_metrics,
        surrounding,
        crossings,
        tree_points_enu=tree_points_enu,
        waterway_lines_enu=waterway_lines_enu,
    )

    roads = surrounding.get("nearestRoads") or []
    transit = surrounding.get("nearestTransit") or []
    unknown_list = list(
        unknown_fields
        or ["SOIL_BEARING_CAPACITY", "GROUNDWATER", "UTILITIES", "DESIGN_FLOOD_LEVEL", "LOCAL_CODE", "SURVEY_ACCURACY"]
    )
    core_elements: dict[str, Any] = {
        "locationContext": {
            "centerLat": round(float(lat_deg), 6),
            "centerLng": round(float(lng_deg), 6),
            "roadCountNearby": len(roads),
            "neighborBuildingCount": len(raw_buildings),
            "maxNeighborFloors": max(neighbor_heights) if neighbor_heights else None,
            "medianNeighborFloors": sorted(neighbor_heights)[len(neighbor_heights) // 2] if neighbor_heights else None,
            "treesInsideParcel": int(surrounding.get("treesInsideParcel") or 0),
            "treesNearby": int(surrounding.get("treesNearby") or 0),
            "transitCountNearby": len(transit),
            "landuseZones": list(surrounding.get("landuseZones") or []),
            "greenAreasNearby": list(surrounding.get("greenAreasNearby") or []),
        },
        "topographyWatershed": topo,
        "solarGeometry": solar,
        "climateMicroclimate": climate,
        "ecologyAndGround": {
            "treesInsideParcel": int(surrounding.get("treesInsideParcel") or 0),
            "waterwaysIntersecting": len(crossings.get("waterways") or []),
            "utilitiesMappedCount": len(crossings.get("utilities") or []),
            "unknownFieldNames": unknown_list,
        },
        "circulationAndAccess": {
            "primaryFrontageSide": envelope["primaryFrontageSide"],
            "serviceAccessSide": envelope["serviceAccessSide"],
            "nearestRoads": roads[:3],
            "nearestTransit": transit[:3],
        },
        "buildableEnvelope": {k: v for k, v in envelope.items() if k not in ("parcelPolygonEnu", "buildablePolygonEnu", "treeCirclesEnu")},
        "sensoryAndStreetscape": {
            "noisyEdges": envelope["noisyEdges"],
            "calmEdges": envelope["calmEdges"],
            "greenAreasNearby": list(surrounding.get("greenAreasNearby") or [])[:4],
        },
    }

    synthesis = build_site_synthesis(core_elements)
    audits = audit_architectural_mistakes(core_elements, synthesis, requested_floors=requested_floors)

    diagram_data = {
        "parcelPolygonEnu": envelope["parcelPolygonEnu"],
        "buildablePolygonEnu": envelope["buildablePolygonEnu"],
        "treeCirclesEnu": envelope["treeCirclesEnu"],
        "primaryFrontageSide": envelope["primaryFrontageSide"],
        "serviceAccessSide": envelope["serviceAccessSide"],
        "noisyEdges": envelope["noisyEdges"],
        "downslopeBearingDeg": topo["downslopeBearingDeg"],
        "winterNoonAzimuthDeg": solar["winterSolstice"]["noonAzimuthDeg"],
        "summerNoonAzimuthDeg": solar["summerSolstice"]["noonAzimuthDeg"],
        "optimalSolarAxisDeg": solar["optimalSolarAxisDeg"],
        "halfExtentM": round(max(pw, pd, 16.0) * 0.65, 1),
    }

    evidence_boundaries = [
        {"field": f, "status": "UNKNOWN", "rule": "[PREVIEW_ASSUMPTION] — field survey/report required"}
        for f in unknown_list
    ]

    return {
        "schemaVersion": "architectural-site-analysis/1",
        "coreElements": core_elements,
        "synthesis": synthesis,
        "mistakesAudit": audits,
        "evidenceBoundaries": evidence_boundaries,
        "diagramData": diagram_data,
    }


def _opt_climate_normals_sync(lat: float, lng: float) -> dict[str, Any] | None:
    """Optional non-blocking Open-Meteo wind-rose climatology probe with fast timeout."""
    try:
        import httpx

        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lng:.4f}"
            "&daily=wind_speed_10m_max,wind_direction_10m_dominant&forecast_days=3"
        )
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            return None
        daily = resp.json().get("daily") or {}
        dirs = daily.get("wind_direction_10m_dominant") or []
        spds = daily.get("wind_speed_10m_max") or []
        if not dirs:
            return None
        deg = float(dirs[0])
        rad = math.radians(deg)
        card = compass_direction(math.sin(rad), math.cos(rad))
        spd_ms = round(float(spds[0]) / 3.6, 1) if spds else None
        return {"prevailingDirection": card, "bearingDeg": round(deg, 1), "meanSpeedMs": spd_ms}
    except Exception:
        return None
