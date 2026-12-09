"""Tests for Watershed & Spatial Clash Engine (spatial_analysis.build_spatial_hazards)."""

from __future__ import annotations

from app.services.geospatial.spatial_analysis import build_spatial_hazards


def test_build_spatial_hazards_generates_catchment_slope_corridor_and_setback():
    site_alignment = {
        "type": "LineString",
        "coordinates": [[77.5940, 12.9710], [77.5960, 12.9710]],
    }
    context_features = [
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[77.5945, 12.9705], [77.5945, 12.9715]]},
            "properties": {"category": "waterway", "name": "Vrishabhavathi Stream"},
        },
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[77.5950, 12.9705], [77.5950, 12.9715]]},
            "properties": {"category": "railway", "name": "South Western Rail"},
        },
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[77.5954, 12.9709], [77.5956, 12.9709], [77.5956, 12.9711], [77.5954, 12.9711], [77.5954, 12.9709]]],
            },
            "properties": {"category": "building", "name": "Adjacent Warehouse"},
        },
    ]
    # 3x3 elevation grid with a steep >15% drop and low-point ponding sink
    elev_grid = [
        [925.0, 912.0, 910.0],
        [924.0, 911.0, 908.0],
        [923.0, 910.0, 905.0],
    ]
    grid_bounds = (12.9705, 77.5940, 12.9715, 77.5960)

    res = build_spatial_hazards(
        site_geojson=site_alignment,
        context_features=context_features,
        elevation_grid=elev_grid,
        grid_bounds=grid_bounds,
        waterway_buffer_m=50.0,
    )

    assert res["type"] == "FeatureCollection"
    summary = res["summary"]
    assert summary["waterway_catchment"] >= 1
    assert summary["corridor_clash"] >= 1
    assert summary["building_setback"] >= 1
    assert summary["steep_slope"] >= 1

    types = {f["properties"]["hazard_type"] for f in res["features"]}
    assert {"waterway_catchment", "corridor_clash", "building_setback", "steep_slope"}.issubset(types)

    rail_feat = next(f for f in res["features"] if f["properties"]["hazard_type"] == "corridor_clash")
    assert "7.25 m Electrified Rail Clearance" in rail_feat["properties"]["rule_or_threshold"]

    water_feat = next(
        f
        for f in res["features"]
        if f["properties"]["hazard_type"] == "waterway_catchment"
        and "Waterway Buffer" in f["properties"]["title"]
    )
    assert "50 m Hydraulic Setback" in water_feat["properties"]["rule_or_threshold"]
