"""Deterministic spatial analysis using Shapely + pyproj (with PostGIS option)."""

from __future__ import annotations

import math
from typing import Any

from pyproj import Geod
from shapely.geometry import LineString, Polygon, mapping, shape

GEOD = Geod(ellps="WGS84")


def polygon_metrics(boundary_geojson: dict) -> dict:
    """Geodesic area (sqm) and perimeter (m) of a GeoJSON polygon."""
    geom = shape(boundary_geojson)
    area, perimeter = GEOD.geometry_area_perimeter(geom)
    return {"area_sqm": abs(area), "perimeter_m": perimeter}


def line_length_m(line_geojson: dict) -> float:
    geom = shape(line_geojson)
    return GEOD.geometry_length(geom)


def bbox_with_buffer(geojson: dict, buffer_deg: float = 0.003) -> tuple[float, float, float, float]:
    """(south, west, north, east) bbox expanded by ~300m for context fetch."""
    geom = shape(geojson)
    minx, miny, maxx, maxy = geom.bounds
    return (miny - buffer_deg, minx - buffer_deg, maxy + buffer_deg, maxx + buffer_deg)


def find_intersections(boundary_geojson: dict, features: list[dict]) -> list[dict]:
    """Which OSM features cross/touch the project boundary (clash candidates)."""
    boundary = shape(boundary_geojson)
    clashes = []
    for feature in features:
        try:
            geom = shape(feature["geometry"])
        except Exception:
            continue
        if geom.intersects(boundary):
            props = feature.get("properties", {})
            clashes.append(
                {
                    "category": props.get("category", "unknown"),
                    "name": props.get("name") or "(unnamed)",
                    "osm_id": props.get("osm_id"),
                }
            )
    return clashes


def sample_line_points(line_geojson: dict, num_samples: int = 25) -> list[tuple[float, float]]:
    """Sample (lat, lng) points along a LineString for elevation profiling."""
    if line_geojson.get("type") != "LineString":
        return []
    coords = line_geojson["coordinates"]
    if len(coords) < 2:
        return []
    if num_samples < 2:
        num_samples = 2
    total = line_length_m(line_geojson)
    if total <= 0:
        lng, lat = coords[0]
        return [(lat, lng)]

    targets = [total * i / (num_samples - 1) for i in range(num_samples)]
    points: list[tuple[float, float]] = []
    seg_start = 0.0
    seg_idx = 0
    for target in targets:
        while seg_idx < len(coords) - 1:
            seg_len = line_length_m(
                {"type": "LineString", "coordinates": [coords[seg_idx], coords[seg_idx + 1]]}
            )
            if seg_start + seg_len >= target or seg_idx == len(coords) - 2:
                frac = (target - seg_start) / seg_len if seg_len > 0 else 0
                frac = max(0.0, min(1.0, frac))
                lng = coords[seg_idx][0] + frac * (coords[seg_idx + 1][0] - coords[seg_idx][0])
                lat = coords[seg_idx][1] + frac * (coords[seg_idx + 1][1] - coords[seg_idx][1])
                points.append((lat, lng))
                break
            seg_start += seg_len
            seg_idx += 1
    return points


def slope_percent(elevations_m: list[float], distance_m: float) -> float | None:
    if not elevations_m or distance_m <= 0:
        return None
    rise = max(elevations_m) - min(elevations_m)
    return round(rise / distance_m * 100, 2)


def _meters_to_deg(meters: float, lat: float) -> float:
    cos_lat = max(0.2, math.cos(math.radians(lat)))
    return meters / (111_320.0 * cos_lat)


def _postgis_buffer_geojson(db: Any, geom_geojson: dict, buffer_m: float) -> dict | None:
    """Use PostGIS ST_Buffer(geography) when running on PostgreSQL."""
    try:
        from sqlalchemy import text
        import json

        row = db.execute(
            text(
                "SELECT ST_AsGeoJSON(ST_Buffer(ST_GeomFromGeoJSON(:g)::geography, :m)::geometry)"
            ),
            {"g": json.dumps(geom_geojson), "m": float(buffer_m)},
        ).first()
        if row and row[0]:
            return json.loads(row[0])
    except Exception:
        return None
    return None


def _postgis_intersection_geojson(db: Any, g1: dict, g2: dict) -> dict | None:
    """Use PostGIS ST_Intersection when running on PostgreSQL."""
    try:
        from sqlalchemy import text
        import json

        row = db.execute(
            text(
                "SELECT ST_AsGeoJSON(ST_Intersection(ST_GeomFromGeoJSON(:g1), ST_GeomFromGeoJSON(:g2)))"
            ),
            {"g1": json.dumps(g1), "g2": json.dumps(g2)},
        ).first()
        if row and row[0]:
            parsed = json.loads(row[0])
            if parsed.get("coordinates"):
                return parsed
    except Exception:
        return None
    return None


def build_spatial_hazards(
    *,
    site_geojson: dict[str, Any],
    context_features: list[dict[str, Any]],
    elevation_grid: list[list[float | None]] | None = None,
    grid_bounds: tuple[float, float, float, float] | None = None,
    waterway_buffer_m: float = 30.0,
    setback_buffer_m: float = 6.0,
    db: Any = None,
    use_postgis: bool = False,
) -> dict[str, Any]:
    """Build typed GeoJSON hazard & watershed polygons for Cesium terrain draping."""
    site_geom = shape(site_geojson)
    centroid = site_geom.centroid
    ref_lat = float(centroid.y)
    corridor_deg = _meters_to_deg(12.0, ref_lat)
    site_corridor = (
        site_geom.buffer(corridor_deg)
        if site_geom.geom_type in ("LineString", "MultiLineString", "Point")
        else site_geom
    )
    setback_deg = _meters_to_deg(setback_buffer_m, ref_lat)
    site_setback = site_corridor.buffer(setback_deg)

    features_out: list[dict[str, Any]] = []
    counts = {
        "waterway_catchment": 0,
        "steep_slope": 0,
        "corridor_clash": 0,
        "building_setback": 0,
    }

    # 1. Waterway setback buffers + 3. Corridor clashes + 4. Building setback conflicts
    for feat in context_features:
        try:
            raw_geom = feat["geometry"]
            fgeom = shape(raw_geom)
        except Exception:
            continue
        props = feat.get("properties") or {}
        cat = str(props.get("category") or "unknown").lower()
        name = str(props.get("name") or cat.title())

        if cat in ("waterway", "water", "river", "stream", "canal"):
            buf_geojson = (
                _postgis_buffer_geojson(db, raw_geom, waterway_buffer_m)
                if use_postgis and db is not None
                else None
            )
            buf_geom = shape(buf_geojson) if buf_geojson else fgeom.buffer(_meters_to_deg(waterway_buffer_m, ref_lat))
            if buf_geom.intersects(site_setback):
                area_sqm = abs(GEOD.geometry_area_perimeter(buf_geom)[0])
                counts["waterway_catchment"] += 1
                features_out.append({
                    "type": "Feature",
                    "geometry": mapping(buf_geom),
                    "properties": {
                        "hazard_type": "waterway_catchment",
                        "severity": "info",
                        "title": f"Waterway Buffer: {name}",
                        "station_or_area": f"{round(area_sqm):,} m²",
                        "rule_or_threshold": f"{int(waterway_buffer_m)} m Hydraulic Setback",
                        "mitigation": "Preliminary guidance: keep piers/footings outside riparian buffer and verify HFL soffit freeboard >= 1.5 m.",
                    },
                })
        elif cat in ("road", "highway", "railway", "rail", "utility", "power"):
            if fgeom.intersects(site_corridor):
                inter_geojson = (
                    _postgis_intersection_geojson(db, raw_geom, mapping(site_corridor))
                    if use_postgis and db is not None
                    else None
                )
                inter_geom = shape(inter_geojson) if inter_geojson else fgeom.intersection(site_corridor)
                poly = inter_geom.buffer(_meters_to_deg(4.0, ref_lat))
                if not poly.is_empty:
                    counts["corridor_clash"] += 1
                    is_rail = cat in ("railway", "rail")
                    clearance = "7.25 m Electrified Rail Clearance" if is_rail else "5.5 m Vertical Road Clearance" if cat in ("road", "highway") else "3.0 m Utility Corridor Setback"
                    features_out.append({
                        "type": "Feature",
                        "geometry": mapping(poly),
                        "properties": {
                            "hazard_type": "corridor_clash",
                            "severity": "critical",
                            "title": f"{cat.title()} Crossing: {name}",
                            "station_or_area": "Alignment Crossing",
                            "rule_or_threshold": clearance,
                            "mitigation": f"Preliminary guidance: provide clear span or grade separation satisfying {clearance}.",
                        },
                    })
        elif cat in ("building", "buildings"):
            if fgeom.intersects(site_setback):
                area_sqm = abs(GEOD.geometry_area_perimeter(fgeom)[0])
                counts["building_setback"] += 1
                features_out.append({
                    "type": "Feature",
                    "geometry": mapping(fgeom),
                    "properties": {
                        "hazard_type": "building_setback",
                        "severity": "critical",
                        "title": f"Building Setback Conflict: {name}",
                        "station_or_area": f"{round(area_sqm):,} m²",
                        "rule_or_threshold": f"{setback_buffer_m:.0f} m Structural Setback",
                        "mitigation": "Preliminary guidance: adjust alignment/footprint or acquire right-of-way before detailed design.",
                    },
                })

    # 2. Steep slope (>8% & >15%) + local low-point ponding catchment cells from elevation_grid
    if elevation_grid and grid_bounds and len(elevation_grid) >= 2 and len(elevation_grid[0]) >= 2:
        south, west, north, east = grid_bounds
        rows = len(elevation_grid)
        cols = len(elevation_grid[0])
        dx_m = max(1.0, (east - west) / max(1, cols - 1) * 111_320.0 * max(0.2, math.cos(math.radians(ref_lat))))
        dy_m = max(1.0, (north - south) / max(1, rows - 1) * 111_320.0)
        cell_w_deg = (east - west) / max(1, cols - 1)
        cell_h_deg = (north - south) / max(1, rows - 1)

        finite_vals = [
            float(v)
            for row in elevation_grid
            for v in row
            if v is not None and math.isfinite(float(v))
        ]
        low_threshold = (min(finite_vals) + 0.2 * (max(finite_vals) - min(finite_vals))) if finite_vals else None

        for r in range(rows - 1):
            for c in range(cols - 1):
                z00 = elevation_grid[r][c]
                z01 = elevation_grid[r][c + 1]
                z10 = elevation_grid[r + 1][c]
                if z00 is None or z01 is None or z10 is None:
                    continue
                dzdx = (float(z01) - float(z00)) / dx_m
                dzdy = (float(z10) - float(z00)) / dy_m
                slope_pct = math.sqrt(dzdx * dzdx + dzdy * dzdy) * 100.0

                lat_top = north - r * cell_h_deg
                lat_bot = north - (r + 1) * cell_h_deg
                lng_l = west + c * cell_w_deg
                lng_r = west + (c + 1) * cell_w_deg
                cell_poly = Polygon([(lng_l, lat_top), (lng_r, lat_top), (lng_r, lat_bot), (lng_l, lat_bot), (lng_l, lat_top)])

                if slope_pct >= 8.0:
                    is_critical = slope_pct >= 15.0
                    counts["steep_slope"] += 1
                    features_out.append({
                        "type": "Feature",
                        "geometry": mapping(cell_poly),
                        "properties": {
                            "hazard_type": "steep_slope",
                            "severity": "critical" if is_critical else "warning",
                            "title": "Steep Slope Hazard (>15%)" if is_critical else "Moderate Slope (>8%)",
                            "station_or_area": f"{round(dx_m * dy_m):,} m² cell",
                            "rule_or_threshold": f"Slope {slope_pct:.1f}%",
                            "mitigation": "Preliminary guidance: plan retaining wall, stepped foundations, or slope stabilization.",
                        },
                    })
                elif low_threshold is not None and float(z00) <= low_threshold:
                    counts["waterway_catchment"] += 1
                    features_out.append({
                        "type": "Feature",
                        "geometry": mapping(cell_poly),
                        "properties": {
                            "hazard_type": "waterway_catchment",
                            "severity": "info",
                            "title": "Low-Point Drainage / Ponding Basin",
                            "station_or_area": f"Elev {float(z00):.1f} m",
                            "rule_or_threshold": "Lowest 20% Catchment Sink",
                            "mitigation": "Preliminary guidance: provide storm drain culvert or raise subgrade above ponding level.",
                        },
                    })

    return {
        "type": "FeatureCollection",
        "features": features_out,
        "summary": counts,
    }
