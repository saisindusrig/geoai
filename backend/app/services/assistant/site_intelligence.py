"""Site intelligence: OSM crossing detection, terrain profiling, and earthworks leveling advice."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from shapely.geometry import LineString, Polygon, shape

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
    for iy in range(4):
        for ix in range(4):
            lng = minx + (maxx - minx) * ix / 3
            lat = miny + (maxy - miny) * iy / 3
            pts.append((lat, lng))
    span_m = max(1.0, spatial_analysis.line_length_m({"type": "LineString", "coordinates": [[minx, miny], [maxx, maxy]]}))
    return pts, span_m


def _classify_features(geom: dict, features: list[dict]) -> dict[str, Any]:
    target = shape(geom)
    length_m = spatial_analysis.line_length_m(geom) if geom.get("type") == "LineString" else 0.0
    crossings: dict[str, list[dict[str, Any]]] = {"waterways": [], "roads": [], "railways": [], "buildings": [], "other": []}
    nearby_counts: dict[str, int] = {"waterways": 0, "roads": 0, "railways": 0, "buildings": 0, "other": 0}

    for feat in features:
        props = feat.get("properties") or {}
        raw_cat = str(props.get("category") or "").lower()
        if raw_cat in ("water", "waterway") or props.get("waterway"):
            bucket = "waterways"
        elif raw_cat == "road" or props.get("highway"):
            bucket = "roads"
        elif raw_cat == "railway" or props.get("railway"):
            bucket = "railways"
        elif raw_cat == "building" or props.get("building"):
            bucket = "buildings"
        else:
            bucket = "other"
        nearby_counts[bucket] += 1
        try:
            fgeom = shape(feat["geometry"])
        except Exception:
            continue
        if not fgeom.intersects(target):
            continue
        entry: dict[str, Any] = {
            "name": props.get("name") or "(unnamed)",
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
        if len(crossings[bucket]) < 15:
            crossings[bucket].append(entry)

    return {"crossings": crossings, "nearbyCounts": nearby_counts}


def _terrain_summary(project: Any, geom: dict) -> dict[str, Any]:
    pts, span_m = _sample_points_for_project(project, geom)
    if not pts:
        return {"available": False, "provider": "NONE", "reason": "No coordinates to sample"}
    res = _run_async(terrain.sample_elevations(pts))
    raw = [float(e) for e in (res.get("elevations_m") or []) if e is not None]
    if not raw:
        return {"available": False, "provider": res.get("provider", "NONE"), "assumed": True}
    min_e = round(min(raw), 2)
    max_e = round(max(raw), 2)
    avg_e = round(sum(raw) / len(raw), 2)
    relief = round(max_e - min_e, 2)
    slope = spatial_analysis.slope_percent(raw, span_m)
    if relief < 1.5 and (slope is None or slope < 2.0):
        grade_class = "flat"
        leveling = "Minimal earthworks needed; standard shallow leveling pad is sufficient."
    elif relief < 6.0 and (slope is None or slope < 6.0):
        grade_class = "moderate"
        leveling = "Moderate ground undulation: use balanced cut/fill pad leveling for buildings/roads, or stepped pier heights for bridges."
    else:
        grade_class = "steep"
        leveling = "Significant terrain relief/slope: plan earth surface grading (cut/fill terraces or retaining walls) before civil work, and adapt pier/foundation depths to slope."
    return {
        "available": True,
        "provider": res.get("provider", "open-elevation"),
        "assumed": bool(res.get("assumed", False)),
        "sampleCount": len(raw),
        "minElevationM": min_e,
        "maxElevationM": max_e,
        "avgElevationM": avg_e,
        "reliefM": relief,
        "slopePct": slope,
        "gradeClass": grade_class,
        "levelingAdvice": leveling,
        "elevationsM": [round(v, 2) for v in raw],
    }


def analyze_site(project: Any, buffer_m: float = 250.0) -> dict[str, Any]:
    """Analyze OSM crossings/features and terrain elevation profile for a project site."""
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

    features = osm.get("features") or []
    classified = _classify_features(geom, features)

    try:
        terr = _terrain_summary(project, geom)
    except Exception as exc:
        degraded_reasons.append(f"Elevation lookup unavailable ({str(exc)[:100]})")
        terr = {"available": False, "provider": "NONE", "assumed": True}

    crossings = classified["crossings"]
    recs: list[str] = []
    if crossings["waterways"]:
        recs.append("Waterway/river crosses site: keep piers out of main channel, add scour-protected foundations, and verify hydraulic clearance (>= 6–8 m).")
    if crossings["roads"]:
        recs.append("Existing road crosses alignment: maintain >= 5.5 m vertical clearance and place piers outside roadway lanes.")
    if crossings["railways"]:
        recs.append("Railway corridor intersects site: maintain >= 7.0 m vertical clearance and clear span across tracks.")
    if crossings["buildings"]:
        recs.append("Existing building footprint intersects site: review setback, realignment, or site clearance before construction.")
    if terr.get("available"):
        recs.append(terr["levelingAdvice"])
    elif degraded_reasons:
        recs.append("External terrain/OSM lookup timed out or was rate-limited; using safe conceptual site metrics fallback.")

    return {
        "ok": True,
        "osmSource": "fallback" if degraded_reasons else ("mock" if osm.get("mock") else "overpass"),
        "degraded": bool(degraded_reasons),
        "fallbackReason": "; ".join(degraded_reasons) if degraded_reasons else None,
        "bufferM": buffer_m,
        "crossings": crossings,
        "nearbyFeatureCounts": classified["nearbyCounts"],
        "terrainProfile": terr,
        "recommendations": recs,
    }


def plan_earthworks(
    project: Any,
    target_elevation_m: float | None = None,
    pad_width_m: float | None = None,
) -> dict[str, Any]:
    """Compute a conceptual cut/fill earth-surface leveling plan for the project site."""
    geom = _site_geometry(project)
    if not geom:
        return {"ok": False, "reason": "Project has no site geometry or coordinates."}

    terr = _terrain_summary(project, geom)
    if not terr.get("available"):
        return {"ok": False, "reason": "Terrain elevation samples unavailable for this site."}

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

    return {
        "ok": True,
        "conceptualOnly": True,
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


def synthesize_site_constraints(project: Any, buffer_m: float = 250.0) -> dict[str, Any]:
    """Synthesize actionable engineering constraints (clearances, avoid stations, earthworks, bias) with graceful fallback."""
    alignment = getattr(project, "alignment_geojson", None)
    boundary = getattr(project, "boundary_geojson", None)
    alignment_length_m = round(spatial_analysis.line_length_m(alignment), 1) if isinstance(alignment, dict) and alignment.get("type") == "LineString" else None
    boundary_area_sqm = round(spatial_analysis.polygon_metrics(boundary)["area_sqm"], 1) if isinstance(boundary, dict) and boundary.get("type") == "Polygon" else None

    try:
        site_info = analyze_site(project, buffer_m=buffer_m)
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
        "reliefM": float(terr.get("reliefM") or 0.0),
        "slopePct": terr.get("slopePct"),
        "gradeClass": str(terr.get("gradeClass") or "flat"),
        "maxFillHeightM": max_fill_m,
        "earthworkStrategy": earthwork_strategy,
        "recommendations": list(site_info.get("recommendations") or []),
    }
