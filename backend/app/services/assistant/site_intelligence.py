"""Site intelligence: OSM crossing detection, terrain profiling, and earthworks leveling advice."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from shapely.geometry import LineString, Polygon, shape

from app.services.assistant.architectural_site_physics import (
    _meters_per_deg,
    _opt_climate_normals_sync,
    build_architectural_site_report,
    compass_direction,
    compute_terrain_watershed,
)
from app.services.geospatial import osm_overpass, spatial_analysis, terrain


def _run_async(coro: Any) -> Any:
    """Run an async geospatial lookup safely from sync or async FastAPI contexts."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result(timeout=35)


def _site_geometry(project: Any) -> dict | None:
    if getattr(project, "alignment_geojson", None):
        return project.alignment_geojson
    if getattr(project, "boundary_geojson", None):
        return project.boundary_geojson
    lat = getattr(project, "center_lat", None)
    lng = getattr(project, "center_lng", None)
    if lat is not None and lng is not None:
        d = 0.001
        return {
            "type": "Polygon",
            "coordinates": [[[lng - d, lat - d], [lng + d, lat - d], [lng + d, lat + d], [lng - d, lat + d], [lng - d, lat - d]]],
        }
    return None


def _sample_points_for_project(project: Any, geom: dict) -> tuple[list[tuple[float, float]], float]:
    alignment = getattr(project, "alignment_geojson", None)
    if alignment and alignment.get("type") == "LineString":
        pts = spatial_analysis.sample_line_points(alignment, num_samples=17)
        length_m = spatial_analysis.line_length_m(alignment)
        return pts, length_m
    poly = shape(geom)
    minx, miny, maxx, maxy = poly.bounds
    pts: list[tuple[float, float]] = []
    grid_n = 6
    for iy in range(grid_n):
        for ix in range(grid_n):
            lng = minx + (maxx - minx) * ix / (grid_n - 1)
            lat = miny + (maxy - miny) * iy / (grid_n - 1)
            pts.append((lat, lng))
    span_m = max(1.0, spatial_analysis.line_length_m({"type": "LineString", "coordinates": [[minx, miny], [maxx, maxy]]}))
    return pts, span_m


def _compass_direction(dx: float, dy: float) -> str:
    return compass_direction(dx, dy)


def parcel_metrics_from_geojson(geom: dict | None) -> dict[str, Any]:
    """Extract parcel area, width, depth, and dominant orientation angle from a Polygon GeoJSON."""
    import math
    if not geom or geom.get("type") != "Polygon":
        return {}
    ring = (geom.get("coordinates") or [[]])[0]
    if len(ring) < 3:
        return {}
    lats = [float(c[1]) for c in ring]
    lngs = [float(c[0]) for c in ring]
    c_lat = sum(lats) / len(lats)
    c_lng = sum(lngs) / len(lngs)
    pts_m: list[tuple[float, float]] | None = None
    if -180.0 <= c_lng <= 180.0 and -90.0 <= c_lat <= 90.0:
        try:
            from app.services.geospatial.crs import estimate_utm_epsg, wgs84_to_project

            epsg = estimate_utm_epsg(c_lng, c_lat)
            e0, n0 = wgs84_to_project(c_lng, c_lat, epsg)
            pts_m = []
            for c in ring:
                e, n = wgs84_to_project(float(c[0]), float(c[1]), epsg)
                pts_m.append((e - e0, n - n0))
        except Exception:
            pts_m = None
    if pts_m is None:
        m_per_lat = 110540.0
        m_per_lng = 111320.0 * max(0.1, math.cos(math.radians(c_lat)))
        pts_m = [((float(c[0]) - c_lng) * m_per_lng, (float(c[1]) - c_lat) * m_per_lat) for c in ring]
    poly_m = Polygon(pts_m)
    area_sqm = round(abs(poly_m.area), 1)
    rect = poly_m.minimum_rotated_rectangle
    rcoords = list(rect.exterior.coords) if hasattr(rect, "exterior") else []
    width_m, depth_m, bearing_deg = 24.0, 18.0, 0.0
    if len(rcoords) >= 4:
        e1x, e1y = rcoords[1][0] - rcoords[0][0], rcoords[1][1] - rcoords[0][1]
        e2x, e2y = rcoords[2][0] - rcoords[1][0], rcoords[2][1] - rcoords[1][1]
        len1 = math.hypot(e1x, e1y)
        len2 = math.hypot(e2x, e2y)
        if len1 >= len2:
            width_m, depth_m = len1, len2
            bearing_deg = math.degrees(math.atan2(e1y, e1x))
        else:
            width_m, depth_m = len2, len1
            bearing_deg = math.degrees(math.atan2(e2y, e2x))
    return {
        "areaSqm": area_sqm,
        "widthM": round(max(4.0, width_m), 2),
        "depthM": round(max(4.0, depth_m), 2),
        "parcelBearingDeg": round(bearing_deg, 2),
        "centerLat": round(c_lat, 6),
        "centerLng": round(c_lng, 6),
    }


def _classify_features(geom: dict, features: list[dict]) -> dict[str, Any]:
    import math
    target = shape(geom)
    t_cent = target.centroid
    m_per_lat, m_per_lng = _meters_per_deg(t_cent.y)
    length_m = spatial_analysis.line_length_m(geom) if geom.get("type") == "LineString" else 0.0
    crossings: dict[str, list[dict[str, Any]]] = {"waterways": [], "roads": [], "railways": [], "buildings": [], "trees": [], "utilities": [], "other": []}
    nearby_counts: dict[str, int] = {"waterways": 0, "roads": 0, "railways": 0, "buildings": 0, "trees": 0, "green_cover": 0, "landuse": 0, "utilities": 0, "transit": 0, "other": 0}
    nearest_roads: list[dict[str, Any]] = []
    nearest_buildings: list[dict[str, Any]] = []
    nearest_transit: list[dict[str, Any]] = []
    tree_points_enu: list[tuple[float, float]] = []
    waterway_lines_enu: list[list[tuple[float, float]]] = []
    landuse_tags: set[str] = set()
    green_areas: list[str] = []

    for feat in features:
        props = feat.get("properties") or {}
        raw_cat = str(props.get("category") or "").lower()
        if raw_cat in ("water", "waterway") or props.get("waterway"):
            bucket = "waterways"
        elif raw_cat == "railway" or props.get("railway"):
            bucket = "railways"
        elif raw_cat == "road" or (props.get("highway") and props.get("highway") != "bus_stop"):
            bucket = "roads"
        elif raw_cat == "building" or props.get("building"):
            bucket = "buildings"
        elif raw_cat == "tree" or props.get("natural") == "tree":
            bucket = "trees"
        elif raw_cat in ("utility", "utilities") or props.get("power"):
            bucket = "utilities"
        elif raw_cat in ("transit", "amenity"):
            bucket = "transit"
        elif raw_cat == "green_cover":
            bucket = "green_cover"
        elif raw_cat == "landuse":
            bucket = "landuse"
        else:
            bucket = "other"
        nearby_counts[bucket] += 1
        if props.get("landuse"):
            landuse_tags.add(str(props["landuse"]))
        if props.get("leisure"):
            landuse_tags.add(str(props["leisure"]))
        try:
            fgeom = shape(feat["geometry"])
        except Exception:
            continue

        f_cent = fgeom.centroid
        dx_m = (f_cent.x - t_cent.x) * m_per_lng
        dy_m = (f_cent.y - t_cent.y) * m_per_lat
        # Approximate edge-to-edge distance in meters
        dist_deg = target.distance(fgeom)
        dist_m = round(dist_deg * ((m_per_lat + m_per_lng) / 2.0), 1)
        direction = _compass_direction(dx_m, dy_m)

        if bucket == "roads":
            nearest_roads.append({
                "name": props.get("name") or "(unnamed road)",
                "highway": props.get("highway") or "road",
                "lanes": props.get("lanes") or None,
                "oneway": props.get("oneway") or None,
                "maxspeed": props.get("maxspeed") or None,
                "sidewalk": props.get("sidewalk") or None,
                "distanceM": dist_m,
                "direction": direction,
                "dxM": round(dx_m, 1),
                "dyM": round(dy_m, 1),
            })
        elif bucket == "buildings":
            nearest_buildings.append({
                "name": props.get("name") or "(building)",
                "buildingType": props.get("building") or "yes",
                "levels": props.get("building_levels") or None,
                "height": props.get("height") or None,
                "distanceM": dist_m,
                "direction": direction,
                "dxM": round(dx_m, 1),
                "dyM": round(dy_m, 1),
            })
        elif bucket == "transit":
            nearest_transit.append({
                "name": props.get("name") or props.get("amenity") or props.get("highway") or "transit",
                "kind": props.get("amenity") or props.get("highway") or "transit",
                "distanceM": dist_m,
                "direction": direction,
            })
        elif bucket == "trees" and dist_m <= 2.0:
            tree_points_enu.append((round(dx_m, 2), round(dy_m, 2)))
        elif bucket == "waterways" and dist_m <= 15.0 and isinstance(fgeom, LineString):
            waterway_lines_enu.append(
                [((float(px) - t_cent.x) * m_per_lng, (float(py) - t_cent.y) * m_per_lat) for px, py in fgeom.coords]
            )
        elif bucket == "green_cover" and len(green_areas) < 8:
            label = props.get("name") or props.get("leisure") or props.get("natural") or props.get("landuse") or "green area"
            green_areas.append(f"{label} ({direction}, {dist_m}m)")

        if not fgeom.intersects(target):
            continue
        entry: dict[str, Any] = {
            "name": props.get("name") or f"({bucket})",
            "category": raw_cat or bucket,
            "osmId": props.get("osm_id"),
        }
        if isinstance(target, LineString) and length_m > 0:
            try:
                inter = target.intersection(fgeom)
                if not inter.is_empty:
                    frac = target.project(inter.centroid, normalized=True)
                    entry["crossingStationM"] = round(frac * length_m, 1)
            except Exception:
                pass
        if bucket in crossings and len(crossings[bucket]) < 15:
            crossings[bucket].append(entry)

    nearest_roads.sort(key=lambda r: r["distanceM"])
    nearest_buildings.sort(key=lambda b: b["distanceM"])
    nearest_transit.sort(key=lambda t: t["distanceM"])
    surrounding = {
        "nearestRoads": nearest_roads[:5],
        "nearestBuildings": nearest_buildings[:8],
        "nearestTransit": nearest_transit[:4],
        "treesInsideParcel": len(crossings["trees"]),
        "treesNearby": nearby_counts["trees"],
        "greenAreasNearby": green_areas,
        "landuseZones": sorted(landuse_tags)[:8],
    }
    return {
        "crossings": crossings,
        "nearbyCounts": nearby_counts,
        "surroundingContext": surrounding,
        "_treePointsEnu": tree_points_enu,
        "_waterwayLinesEnu": waterway_lines_enu,
    }


def _terrain_summary(
    project: Any,
    geom: dict,
    *,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    pts, span_m = _sample_points_for_project(project, geom)
    if not pts:
        return {
            "available": False,
            "provider": "NONE",
            "assumed": True,
            "accuracyTier": "UNKNOWN",
            "sourceType": "ASSUMED",
            "readiness": "CONCEPTUAL",
            "reason": "No coordinates to sample",
        }
    project_id = getattr(project, "id", None)
    # Resolve Tier-1 PostGIS survey terrain synchronously on caller thread before _run_async.
    pre_resolved = terrain.resolve_authoritative_survey_points(
        db, project_id, pts, user_id=user_id
    ) if db is not None and project_id is not None and hasattr(db, "get_bind") else None
    res = _run_async(
        terrain.sample_elevations(
            pts,
            project_id=project_id,
            pre_resolved=pre_resolved,
        )
    )
    raw = [float(e) for e in (res.get("elevations_m") or []) if e is not None]
    if not raw:
        return {
            "available": False,
            "provider": res.get("provider", "NONE"),
            "assumed": True,
            "accuracyTier": res.get("accuracy_tier", "UNKNOWN"),
            "sourceType": "ASSUMED",
            "readiness": "CONCEPTUAL",
            "datumMismatch": bool(res.get("datum_mismatch", False)),
            "combineBlockedReason": res.get("combine_blocked_reason"),
            "referenceSignature": list(res.get("reference_signature") or ("UNKNOWN", "UNKNOWN", "UNKNOWN")),
        }
    cent = shape(geom).centroid
    m_lat, m_lng = _meters_per_deg(cent.y)
    samples_xyz = [
        ((lng - cent.x) * m_lng, (lat - cent.y) * m_lat, float(z))
        for (lat, lng), z in zip(pts, raw)
    ]
    min_e = round(min(raw), 2)
    max_e = round(max(raw), 2)
    avg_e = round(sum(raw) / len(raw), 2)
    relief = round(max_e - min_e, 2)
    slope = spatial_analysis.slope_percent(raw, span_m)
    watershed = compute_terrain_watershed(samples_xyz, relief, slope)
    eff_slope = watershed["effectiveSlopePct"]
    if relief < 1.5 and eff_slope < 2.0:
        grade_class = "flat"
        leveling = "Minimal earthworks needed; standard shallow leveling pad is sufficient."
    elif relief < 6.0 and eff_slope < 6.0:
        grade_class = "moderate"
        leveling = "Moderate ground undulation: use balanced cut/fill pad leveling for buildings/roads, or stepped pier heights for bridges."
    else:
        grade_class = "steep"
        leveling = "Significant terrain relief/slope: plan earth surface grading (cut/fill terraces or retaining walls) before civil work, and adapt pier/foundation depths to slope."
    assumed = bool(res.get("assumed", False))
    return {
        "available": True,
        "provider": res.get("provider", "open-elevation"),
        "assumed": assumed,
        "accuracyTier": res.get("accuracy_tier", "UNKNOWN" if assumed else "EXTERNAL_ESTIMATE"),
        "sourceType": res.get("source_type", "ASSUMED" if assumed else "SITE_DATA"),
        "readiness": res.get("readiness", "CONCEPTUAL" if assumed else "PRELIMINARY"),
        "mixedSources": bool(res.get("mixed_sources", False)),
        "datumMismatch": bool(res.get("datum_mismatch", False)),
        "combineBlockedReason": res.get("combine_blocked_reason"),
        "referenceSignature": list(res.get("reference_signature") or ("UNKNOWN", "UNKNOWN", "UNKNOWN")),
        "pointSources": list(res.get("point_sources") or []),
        "sampleCount": len(raw),
        "minElevationM": min_e,
        "maxElevationM": max_e,
        "avgElevationM": avg_e,
        "reliefM": relief,
        "slopePct": slope,
        "effectiveSlopePct": eff_slope,
        "slopeAspectDeg": watershed["downslopeBearingDeg"],
        "downslopeDirection": watershed["downslopeDirection"],
        "upslopeDirection": watershed["upslopeDirection"],
        "plinthStrategy": watershed["plinthStrategy"],
        "gradeClass": grade_class,
        "levelingAdvice": leveling,
        "elevationsM": [round(v, 2) for v in raw],
        "_rawElevationsResult": res,
        "_samplesXyz": samples_xyz,
    }


def analyze_site(
    project: Any,
    buffer_m: float = 250.0,
    *,
    include_architectural: bool = True,
    include_live_climate: bool = False,
    requested_floors: int = 6,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Analyze OSM crossings/features, terrain slope aspect, and 8-element architectural site synthesis."""
    geom = _site_geometry(project)
    if not geom:
        return {"ok": False, "reason": "Project has no site boundary, alignment, or center coordinates."}

    degraded_reasons: list[str] = []
    osm: dict[str, Any] = {"features": [], "mock": True}
    try:
        buf_deg = max(0.001, min(0.02, float(buffer_m) / 111000.0))
        bbox = spatial_analysis.bbox_with_buffer(geom, buffer_deg=buf_deg)
        osm = _run_async(osm_overpass.fetch_osm_features(bbox))
    except Exception as exc:
        degraded_reasons.append(f"OSM lookup unavailable ({str(exc)[:100]})")

    features = [] if osm.get("mock") else (osm.get("features") or [])
    if osm.get("mock"):
        degraded_reasons.append("OSM public mirrors timed out; identify real roads, canal, buildings, and trees from attached satellite/3D viewport imagery")
    elif osm.get("partialReason"):
        degraded_reasons.append(str(osm["partialReason"]))
    classified = _classify_features(geom, features)

    try:
        terr = _terrain_summary(project, geom, db=db, user_id=user_id)
    except Exception as exc:
        degraded_reasons.append(f"Elevation lookup unavailable ({str(exc)[:100]})")
        terr = {
            "available": False,
            "provider": "NONE",
            "assumed": True,
            "accuracyTier": "UNKNOWN",
            "sourceType": "ASSUMED",
            "readiness": "CONCEPTUAL",
        }

    crossings = classified["crossings"]
    surrounding = classified["surroundingContext"]
    parcel_geom = parcel_metrics_from_geojson(getattr(project, "boundary_geojson", None))
    samples_xyz = list(terr.pop("_samplesXyz", []))
    terr.pop("_rawElevationsResult", None)

    recs: list[str] = []
    if crossings["waterways"]:
        recs.append("Waterway/river crosses site: keep piers out of main channel, add scour-protected foundations, and verify hydraulic clearance (>= 6–8 m).")
    if crossings["roads"]:
        recs.append("Existing road crosses alignment: maintain >= 5.5 m vertical clearance and place piers outside roadway lanes.")
    if crossings["railways"]:
        recs.append("Railway corridor intersects site: maintain >= 7.0 m vertical clearance and clear span across tracks.")
    if crossings["buildings"]:
        recs.append("Existing building footprint intersects site: review setback, realignment, or site clearance before construction.")
    if surrounding["treesInsideParcel"] > 0 or surrounding["treesNearby"] > 0 or surrounding["greenAreasNearby"]:
        recs.append(f"Vegetation context: {surrounding['treesInsideParcel']} mapped tree(s) inside parcel, {surrounding['treesNearby']} nearby — consider courtyard/L-shape massing or setbacks to preserve mature tree canopy.")
    if surrounding["nearestRoads"]:
        nr = surrounding["nearestRoads"][0]
        recs.append(f"Primary road access: {nr['name']} ({nr['highway']}) is {nr['distanceM']} m to the {nr['direction']} — orient main entrance lobby and vehicular drop-off toward {nr['direction']}.")
    if surrounding["nearestBuildings"]:
        nb = surrounding["nearestBuildings"][0]
        recs.append(f"Adjacent structure: {nb['name']} is {nb['distanceM']} m to the {nb['direction']} — maintain fire/daylight setback.")
    if terr.get("available"):
        recs.append(terr["levelingAdvice"])
    elif degraded_reasons:
        recs.append("External terrain/OSM lookup timed out or was rate-limited; using safe conceptual site metrics fallback.")

    cent = shape(geom).centroid
    c_lat = float(parcel_geom.get("centerLat") or getattr(project, "center_lat", None) or cent.y)
    c_lng = float(parcel_geom.get("centerLng") or getattr(project, "center_lng", None) or cent.x)
    arch_report: dict[str, Any] | None = None
    if include_architectural:
        wind_override = _opt_climate_normals_sync(c_lat, c_lng) if include_live_climate else None
        arch_report = build_architectural_site_report(
            lat_deg=c_lat,
            lng_deg=c_lng,
            boundary_geojson=getattr(project, "boundary_geojson", None),
            parcel_metrics=parcel_geom or {"widthM": 30.0, "depthM": 30.0, "areaSqm": 900.0, "parcelBearingDeg": 0.0, "centerLat": c_lat, "centerLng": c_lng},
            surrounding=surrounding,
            crossings=crossings,
            terrain_profile=terr,
            samples_xyz=samples_xyz,
            tree_points_enu=classified.get("_treePointsEnu"),
            waterway_lines_enu=classified.get("_waterwayLinesEnu"),
            wind_override=wind_override,
            requested_floors=requested_floors,
        )

    out: dict[str, Any] = {
        "ok": True,
        "osmSource": "fallback" if degraded_reasons else ("mock" if osm.get("mock") else "overpass"),
        "degraded": bool(degraded_reasons),
        "fallbackReason": "; ".join(degraded_reasons) if degraded_reasons else None,
        "bufferM": buffer_m,
        "parcelGeometry": parcel_geom,
        "crossings": crossings,
        "nearbyFeatureCounts": classified["nearbyCounts"],
        "surroundingContext": surrounding,
        "terrainProfile": terr,
        "recommendations": recs,
    }
    if arch_report is not None:
        out["architecturalAnalysis"] = arch_report
    return out


def plan_earthworks(
    project: Any,
    target_elevation_m: float | None = None,
    pad_width_m: float | None = None,
    *,
    db: Any = None,
    user_id: int | None = None,
    purpose: str = "conceptual",
) -> dict[str, Any]:
    """Compute a conceptual cut/fill earth-surface leveling plan for the project site."""
    geom = _site_geometry(project)
    if not geom:
        return {"ok": False, "reason": "Project has no site geometry or coordinates."}

    terr = _terrain_summary(project, geom, db=db, user_id=user_id)
    raw_elev_res = terr.pop("_rawElevationsResult", None)
    if not terr.get("available"):
        return {
            "ok": False,
            "status": "BLOCKED_UNVERIFIED_TERRAIN" if purpose == "engineering" else "UNAVAILABLE",
            "reason": "Terrain elevation samples unavailable for this site.",
        }
    if purpose == "engineering":
        try:
            terrain.require_engineering_terrain(raw_elev_res or {})
        except terrain.TerrainVerificationError as exc:
            return {
                "ok": False,
                "status": "BLOCKED_UNVERIFIED_TERRAIN",
                "reason": str(exc),
                "accuracyTier": terr.get("accuracyTier"),
                "datumMismatch": bool(terr.get("datumMismatch", False)),
            }

    elevs: list[float] = terr["elevationsM"]
    datum = round(target_elevation_m if target_elevation_m is not None else terr["avgElevationM"], 2)

    if getattr(project, "boundary_geojson", None) and project.boundary_geojson.get("type") == "Polygon":
        area_sqm = spatial_analysis.polygon_metrics(project.boundary_geojson)["area_sqm"]
    elif getattr(project, "alignment_geojson", None) and project.alignment_geojson.get("type") == "LineString":
        length_m = spatial_analysis.line_length_m(project.alignment_geojson)
        width_m = float(pad_width_m or 16.0)
        area_sqm = length_m * width_m
    else:
        area_sqm = 2500.0

    cell_area = area_sqm / max(1, len(elevs))
    cut_m3 = sum(max(0.0, e - datum) * cell_area for e in elevs)
    fill_m3 = sum(max(0.0, datum - e) * cell_area for e in elevs)
    max_cut_m = max((max(0.0, e - datum) for e in elevs), default=0.0)
    max_fill_m = max((max(0.0, datum - e) for e in elevs), default=0.0)

    notes: list[str] = [
        f"Conceptual balanced datum: {datum} m (site ground ranges {terr['minElevationM']} m to {terr['maxElevationM']} m).",
        "Grade in compacted lifts with perimeter surface drainage away from foundations.",
    ]
    if max_cut_m > 2.5 or max_fill_m > 2.5:
        notes.append("Cut/fill depth exceeds 2.5 m in places — consider stepped retaining walls or variable-height piers instead of full-site flattening.")

    if terr.get("accuracyTier") in ("EXTERNAL_ESTIMATE", "UNKNOWN") or terr.get("datumMismatch"):
        notes.append(
            "Warning: Terrain uses unverified external estimates or mismatched/unknown datum/units — conceptual only; upload a verified Drone DEM or activate PostGIS survey terrain before engineering cut/fill."
        )

    return {
        "ok": True,
        "conceptualOnly": True,
        "accuracyTier": terr.get("accuracyTier"),
        "sourceType": terr.get("sourceType"),
        "readiness": terr.get("readiness"),
        "datumMismatch": bool(terr.get("datumMismatch", False)),
        "areaSqm": round(area_sqm, 1),
        "targetElevationM": datum,
        "minGroundM": terr["minElevationM"],
        "maxGroundM": terr["maxElevationM"],
        "maxCutDepthM": round(max_cut_m, 2),
        "maxFillHeightM": round(max_fill_m, 2),
        "estimatedCutM3": round(cut_m3, 1),
        "estimatedFillM3": round(fill_m3, 1),
        "netEarthworksM3": round(cut_m3 - fill_m3, 1),
        "notes": notes,
    }


def synthesize_site_constraints(
    project: Any,
    buffer_m: float = 250.0,
    *,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Synthesize actionable engineering constraints (clearances, avoid stations, earthworks, bias) with graceful fallback."""
    alignment = getattr(project, "alignment_geojson", None)
    boundary = getattr(project, "boundary_geojson", None)
    alignment_length_m = round(spatial_analysis.line_length_m(alignment), 1) if isinstance(alignment, dict) and alignment.get("type") == "LineString" else None
    boundary_area_sqm = round(spatial_analysis.polygon_metrics(boundary)["area_sqm"], 1) if isinstance(boundary, dict) and boundary.get("type") == "Polygon" else None

    try:
        site_info = analyze_site(project, buffer_m=buffer_m, db=db, user_id=user_id)
    except Exception as exc:
        site_info = {
            "ok": False,
            "degraded": True,
            "fallbackReason": f"Site intelligence fallback ({str(exc)[:100]})",
            "crossings": {"waterways": [], "roads": [], "railways": [], "buildings": [], "other": []},
            "terrainProfile": {"available": False, "gradeClass": "flat", "reliefM": 0.0, "slopePct": None},
            "recommendations": ["Using geometric site fallback; verify crossings and ground levels manually."],
        }

    crossings = site_info.get("crossings") or {"waterways": [], "roads": [], "railways": [], "buildings": [], "other": []}
    terr = site_info.get("terrainProfile") or {}
    avoid_stations: list[dict[str, Any]] = []
    min_clearance = 0.0
    for kind, hw, req_clr in (("waterways", 14.0, 8.0), ("railways", 12.0, 7.0), ("roads", 9.0, 5.5)):
        items = crossings.get(kind) or []
        if items:
            min_clearance = max(min_clearance, req_clr)
        for item in items:
            st = item.get("crossingStationM")
            if st is not None:
                avoid_stations.append({
                    "station_m": float(st),
                    "half_width_m": hw,
                    "kind": kind,
                    "name": item.get("name") or kind,
                    "required_clearance_m": req_clr,
                })

    max_fill_m = 0.0
    earthwork_strategy = "Standard localized foundation pad grading."
    if terr.get("available"):
        try:
            ew = plan_earthworks(project)
            if ew.get("ok"):
                max_fill_m = float(ew.get("maxFillHeightM") or 0.0)
                earthwork_strategy = (ew.get("notes") or [earthwork_strategy])[-1]
        except Exception:
            pass
    elif terr.get("levelingAdvice"):
        earthwork_strategy = str(terr["levelingAdvice"])

    arch = site_info.get("architecturalAnalysis") or {}
    arch_synth = arch.get("synthesis") or {}
    arch_env = (arch.get("coreElements") or {}).get("buildableEnvelope") or {}
    arch_topo = (arch.get("coreElements") or {}).get("topographyWatershed") or {}
    arch_audit = arch.get("mistakesAudit") or []

    return {
        "ok": True,
        "degraded": bool(site_info.get("degraded", not site_info.get("ok", True))),
        "fallbackReason": site_info.get("fallbackReason"),
        "alignmentLengthM": alignment_length_m,
        "boundaryAreaSqm": boundary_area_sqm,
        "crossings": crossings,
        "avoidStations": avoid_stations,
        "hasWaterwayCrossing": bool(crossings.get("waterways")),
        "hasRoadCrossing": bool(crossings.get("roads")),
        "hasRailwayCrossing": bool(crossings.get("railways")),
        "hasBuildingConflict": bool(crossings.get("buildings")),
        "recommendedMinClearanceM": min_clearance,
        "reliefM": terr.get("reliefM"),
        "slopePct": terr.get("slopePct"),
        "gradeClass": str(terr.get("gradeClass") or "unknown"),
        "groundElevationKnown": bool(terr.get("available", False)),
        "terrainAccuracyTier": terr.get("accuracyTier", "UNKNOWN"),
        "maxFillHeightM": max_fill_m,
        "earthworkStrategy": earthwork_strategy,
        "recommendations": list(site_info.get("recommendations") or []),
        "netBuildableAreaSqm": arch_env.get("netBuildableAreaSqm"),
        "optimalSolarBearingDeg": arch_synth.get("optimalOrientationDeg"),
        "slopeAspectDeg": arch_topo.get("downslopeBearingDeg"),
        "primaryFrontageSide": arch_synth.get("primaryEntrySide"),
        "serviceCoreSide": arch_synth.get("serviceCoreSide"),
        "solarShadingSides": list(arch_synth.get("solarShadingSides") or []),
        "plinthStrategy": arch_synth.get("plinthStrategy") or "flat_pad",
        "mistakesAvoided": [m["title"] for m in arch_audit if m.get("status") != "PASS"][:5],
        "architecturalAnalysis": arch or None,
    }
