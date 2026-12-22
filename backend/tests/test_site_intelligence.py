from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services.assistant import site_intelligence, site_tools


def _make_line_project():
    return SimpleNamespace(
        id=8,
        name="Bridge Final Verify",
        project_type="flyover",
        alignment_geojson={
            "type": "LineString",
            "coordinates": [
                [77.5900, 12.9700],
                [77.5920, 12.9700],
            ],
        },
        boundary_geojson=None,
        center_lat=12.9700,
        center_lng=77.5910,
    )


async def _mock_osm_payload(bbox):
    return {
        "mock": False,
        "features": [
            {
                "type": "Feature",
                "properties": {"waterway": "river", "name": "Vrishabhavathi River"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5910, 12.9690],
                        [77.5910, 12.9710],
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {"highway": "primary", "name": "MG Road"},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [77.5905, 12.9690],
                        [77.5905, 12.9710],
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {"building": "commercial", "name": "Metro Depot"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [77.5914, 12.9698],
                            [77.5916, 12.9698],
                            [77.5916, 12.9702],
                            [77.5914, 12.9702],
                            [77.5914, 12.9698],
                        ]
                    ],
                },
            },
        ],
    }


async def _mock_undulating_elevations(points, project_id=None, pre_resolved=None):
    assert project_id == 8
    n = len(points)
    elevs = [900.0 + 12.0 * (i / max(1, n - 1)) for i in range(n)]
    return {"elevations_m": elevs, "assumed": False, "provider": "test-dem", "accuracy_tier": "DRONE_DEM", "source_type": "SITE_DATA", "readiness": "PRELIMINARY"}


def test_analyze_site_detects_crossings_and_terrain():
    project = _make_line_project()
    with (
        patch("app.services.geospatial.osm_overpass.fetch_osm_features", side_effect=_mock_osm_payload),
        patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_undulating_elevations),
    ):
        result = site_intelligence.analyze_site(project, buffer_m=250.0)

    assert result["ok"] is True
    crossings = result["crossings"]
    assert len(crossings["waterways"]) == 1
    assert len(crossings["roads"]) == 1
    assert len(crossings["buildings"]) == 1
    for group in ("waterways", "roads", "buildings"):
        assert crossings[group][0]["crossingStationM"] is not None

    terrain = result["terrainProfile"]
    assert terrain["minElevationM"] == 900.0
    assert terrain["maxElevationM"] == 912.0
    assert terrain["reliefM"] == 12.0
    assert terrain["slopePct"] > 0
    assert terrain["gradeClass"] == "steep"
    assert terrain["sourceType"] == "SITE_DATA"
    assert terrain["readiness"] == "PRELIMINARY"
    assert terrain["accuracyTier"] == "DRONE_DEM"
    assert len(result["recommendations"]) >= 4


def test_plan_earthworks_computes_cut_and_fill():
    project = _make_line_project()
    with patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_undulating_elevations):
        result = site_intelligence.plan_earthworks(project)

    assert result["ok"] is True
    assert 900.0 <= result["targetElevationM"] <= 912.0
    assert result["estimatedCutM3"] > 0
    assert result["estimatedFillM3"] > 0
    assert result["maxCutDepthM"] > 0
    assert result["maxFillHeightM"] > 0


def test_site_tools_execute_analyze_and_earthworks():
    project = _make_line_project()
    db = MagicMock()
    owner = SimpleNamespace(id=1)
    request = SimpleNamespace(
        project_id=8,
        page="workspace",
        selected_ids=[],
        revision_id=None,
        client_context={},
        unsaved_changes=False,
    )

    with (
        patch("app.services.geospatial.osm_overpass.fetch_osm_features", side_effect=_mock_osm_payload),
        patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_undulating_elevations),
        patch("app.services.geospatial.terrain.authorize_project_dem_access", return_value=None),
        patch("app.services.assistant.site_tools.get_owned_project", return_value=project),
        patch("app.services.assistant.site_tools.context", return_value={"project": {"id": 8}}),
    ):
        analyze_res = site_tools.execute(
            "analyze_site_context",
            {"project_id": 8, "buffer_m": 250.0},
            db,
            owner,
            request,
        )
        earth_res = site_tools.execute(
            "plan_earthworks_grading",
            {"project_id": 8},
            db,
            owner,
            request,
        )

    assert analyze_res["ok"] is True
    assert "crossings" in analyze_res
    assert earth_res["ok"] is True
    assert "estimatedCutM3" in earth_res
