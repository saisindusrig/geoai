"""Tests for architectural site analysis physics, setback envelope, synthesis, mistakes audit, routing, and compiler zoning."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from app.api.routes.site_assistant import _compact_tool_result_for_llm, turn_tools
from app.services.assistant import site_intelligence, site_tools
from app.services.assistant.architectural_site_physics import (
    compute_buildable_envelope,
    compute_solar_envelope,
    compute_terrain_watershed,
)
from app.services.design.engineering_brief import build_engineering_brief
from app.services.design.universal_compiler import compile_universal_design


def _make_building_plot():
    # ~40m x 30m parcel centered at 12.9716 N, 77.5946 E
    return SimpleNamespace(
        id=37,
        user_id=1,
        name="Mixed-Use Corner Plot",
        project_type="building",
        units="SI",
        status="draft",
        location_name="Bengaluru",
        alignment_geojson=None,
        boundary_geojson={
            "type": "Polygon",
            "coordinates": [[
                [77.594415, 12.971464],
                [77.594785, 12.971464],
                [77.594785, 12.971736],
                [77.594415, 12.971736],
                [77.594415, 12.971464],
            ]],
        },
        center_lat=12.9716,
        center_lng=77.5946,
    )


async def _mock_urban_osm(bbox):
    return {
        "mock": False,
        "features": [
            {
                "type": "Feature",
                "properties": {"category": "road", "highway": "primary", "name": "MG Road"},
                "geometry": {"type": "LineString", "coordinates": [[77.5940, 12.97141], [77.5952, 12.97141]]},
            },
            {
                "type": "Feature",
                "properties": {"category": "road", "highway": "residential", "name": "Side Lane"},
                "geometry": {"type": "LineString", "coordinates": [[77.59436, 12.9712], [77.59436, 12.9720]]},
            },
            {
                "type": "Feature",
                "properties": {"category": "building", "building": "commercial", "building_levels": "10", "name": "Tall Neighbor South"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[77.5945, 12.97128], [77.5947, 12.97128], [77.5947, 12.97136], [77.5945, 12.97136], [77.5945, 12.97128]]],
                },
            },
            {
                "type": "Feature",
                "properties": {"category": "tree", "natural": "tree", "name": "Mature Rain Tree"},
                "geometry": {"type": "Point", "coordinates": [77.5946, 12.9716]},
            },
        ],
    }


async def _mock_sloped_elevations(points, project_id=None, pre_resolved=None):
    # Tilts down toward South-West (lower lat & lower lng) at ~8% across polygon
    min_lng = min(lng for _, lng in points)
    min_lat = min(lat for lat, _ in points)
    return {
        "elevations_m": [round(915.0 + ((lat - min_lat) * 111000.0) * 0.08, 2) for lat, _ in points],
        "assumed": False,
        "provider": "test-dem",
    }


def test_solar_envelope_hemispheres_and_neighbor_shadow():
    blr = compute_solar_envelope(12.97, 77.59)
    assert abs(blr["winterSolstice"]["noonAltitudeDeg"] - 53.59) < 0.3
    assert blr["equatorFacingSide"] == "S"

    london = compute_solar_envelope(
        51.51,
        -0.12,
        neighbor_buildings=[{"name": "South Tower", "dxM": 0.0, "dyM": -25.0, "distanceM": 15.0, "levels": "10"}],
    )
    assert abs(london["winterSolstice"]["noonAltitudeDeg"] - 15.05) < 0.3
    assert london["overshadowingRisk"] == "HIGH"
    assert len(london["shadowingNeighbors"]) == 1

    sydney = compute_solar_envelope(-33.87, 151.21)
    assert abs(sydney["winterSolstice"]["noonAltitudeDeg"] - 32.69) < 0.3
    assert sydney["equatorFacingSide"] == "N"


def test_terrain_watershed_plane_fit_east_to_west():
    # Plane z = 100 + 0.08 * x (rises East, drains West at 8% slope)
    samples = [(x, y, 100.0 + 0.08 * x) for x in (-20.0, -5.0, 5.0, 20.0) for y in (-15.0, 15.0)]
    ws = compute_terrain_watershed(samples, relief_m=3.2, scalar_slope_pct=None)
    assert 7.5 <= ws["effectiveSlopePct"] <= 8.5
    assert ws["downslopeDirection"] == "W"
    assert abs(ws["downslopeBearingDeg"] - 270.0) < 2.0
    assert ws["stormwaterSwaleSide"] == "W"
    assert ws["plinthStrategy"] == "stepped_split_level"


def test_buildable_envelope_erosion_and_tree_tpz():
    proj = _make_building_plot()
    parcel = site_intelligence.parcel_metrics_from_geojson(proj.boundary_geojson)
    env = compute_buildable_envelope(
        proj.boundary_geojson,
        parcel,
        {"nearestRoads": [{"name": "MG Road", "highway": "primary", "distanceM": 6.0, "direction": "S"}]},
        {"waterways": [], "railways": []},
        tree_points_enu=[(0.0, 0.0)],
    )
    assert env["netBuildableAreaSqm"] < env["grossAreaSqm"]
    assert env["inscribedMaxWidthM"] < parcel["widthM"]
    assert env["inscribedMaxDepthM"] < parcel["depthM"]
    assert env["treeExclusionApplied"] is True
    assert env["frontSetbackAssumedM"] == 6.0
    assert env["primaryFrontageSide"] == "S"


def test_analyze_site_and_explore_architecture_options_synthesis():
    proj = _make_building_plot()
    with (
        patch("app.services.geospatial.osm_overpass.fetch_osm_features", side_effect=_mock_urban_osm),
        patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_sloped_elevations),
        patch("app.services.assistant.site_tools.require_project_access", return_value=(proj, "owner", [])),
        patch(
            "app.services.assistant.site_tools.context",
            return_value={"project": {"id": 37, "revisionId": 1, "stale": False, "selected": [], "documentHash": "h"}},
        ),
    ):
        db = SimpleNamespace()
        req = SimpleNamespace(project_id=37, revision_id=1, selected_ids=[], dirty=False)
        site_res = site_tools.execute("analyze_site_context", {"project_id": 37}, db, 1, req)
        assert site_res["ok"] is True
        assert site_res["terrainProfile"]["sampleCount"] == 36
        assert "architecturalAnalysis" in site_res

        arch_res = site_tools.execute("explore_architecture_options", {"project_id": 37, "target_floors": 7, "program": "office"}, db, 1, req)

    assert arch_res["kind"] == "architectural_site_analysis"
    assert len(arch_res["options"]) == 4
    assert len(arch_res["mistakesAudit"]) == 7
    assert any(b["field"] == "SOIL_BEARING_CAPACITY" and b["status"] == "UNKNOWN" for b in arch_res["evidenceBoundaries"])
    assert arch_res["synthesis"]["primaryEntrySide"] == "S"
    assert len(arch_res["diagramData"]["parcelPolygonEnu"]) >= 3
    for opt in arch_res["options"]:
        assert opt["solarAlignmentScore"] >= 60
        assert "site_bearing_deg=" in opt["generatePrompt"]


def test_turn_tools_keeps_site_planning_tools_and_compaction_preserves_synthesis():
    payload_read = SimpleNamespace(message="How should I analyze this site and avoid common architecture mistakes?")
    allowed = {t["function"]["name"] for t in turn_tools(payload_read)}
    assert {"analyze_site_context", "explore_architecture_options", "plan_earthworks_grading", "prepare_design_brief"} <= allowed
    assert "generate_3d_model" not in allowed

    payload_solar = SimpleNamespace(message="What is the sun path and orientation?")
    allowed_solar = {t["function"]["name"] for t in turn_tools(payload_solar)}
    assert {"analyze_site_context", "explore_architecture_options"} <= allowed_solar

    raw_evt = {
        "type": "tool_result",
        "name": "explore_architecture_options",
        "ok": True,
        "result": {
            "kind": "architectural_site_analysis",
            "synthesis": {"primaryEntrySide": "N"},
            "mistakesAudit": [{"id": "M1_STREET_FRONTAGE", "status": "PASS"}],
            "terrainProfile": {"slopePct": 4.5, "elevationsM": [100.0] * 36},
            "diagramData": {
                "primaryFrontageSide": "N",
                "parcelPolygonEnu": [[0, 0], [10, 0], [10, 10]],
                "buildablePolygonEnu": [[2, 2], [8, 2], [8, 8]],
                "treeCirclesEnu": [[5, 5, 4]],
            },
        },
    }
    compacted = _compact_tool_result_for_llm(raw_evt)["result"]
    assert "synthesis" in compacted
    assert "mistakesAudit" in compacted
    assert "elevationsM" not in compacted["terrainProfile"]
    assert "parcelPolygonEnu" not in compacted["diagramData"]


def test_compiler_zoning_orients_canopy_and_core_to_frontage_and_shading():
    proj = _make_building_plot()
    with (
        patch("app.services.geospatial.osm_overpass.fetch_osm_features", side_effect=_mock_urban_osm),
        patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_sloped_elevations),
    ):
        constraints = site_intelligence.synthesize_site_constraints(proj)

    constraints["primaryFrontageSide"] = "N"
    constraints["serviceCoreSide"] = "E"
    constraints["solarShadingSides"] = ["S", "W"]

    brief = build_engineering_brief(
        proj,
        site_constraints=constraints,
        archetype="building_rcc_frame",
        overrides={"site_bearing_deg": 0.0, "floors": 4, "width_m": 24.0, "depth_m": 18.0},
    )
    assert brief.design_spec.site_constraints.primary_frontage_side == "N"
    assert brief.design_spec.site_constraints.service_core_side == "E"
    assert brief.design_spec.dimensions.length_m == 24.0  # synced with building footprint, not 28.0

    doc = compile_universal_design(brief.design_spec)
    comps = {c["name"]: c for c in doc["geometry_spec"]["objects"]}
    canopy_y = comps["entry_canopy"]["center"][1]
    assert canopy_y > 9.0  # placed on North (+Y) frontage instead of default South (-Y)
    assert comps["shear_core_wall_n"]["center"][0] > 0.0  # shifted toward East service buffer
    assert "solar_hood_south_f1" in comps


def test_site_profile_populates_environmental_and_planning_facts(db_session):
    from app.db.models import Project, User
    from app.domain.site_workspace import SelectionInput
    from app.services.site_profiles.evidence import WGS84
    from app.services.site_profiles.selection import save_selection
    from app.services.site_profiles.service import SiteProfileService

    area = {
        "type": "Polygon",
        "coordinates": [[[77.5944, 12.9714], [77.5948, 12.9714], [77.5948, 12.9718], [77.5944, 12.9718], [77.5944, 12.9714]]],
    }
    db_session.add(User(id=9, name="Arch", email="arch@site.test"))
    db_session.flush()
    db_session.add(Project(id=9, user_id=9, name="ArchPlot", project_type="building", boundary_geojson=area))
    db_session.commit()

    sel = save_selection(db_session, 9, 9, SelectionInput(selection={"kind": "AREA", "geometry": area}, original_crs=WGS84))
    svc = SiteProfileService()
    prep, _ = svc.prepare(db_session, 9, 9, sel["id"])
    svc.build(db_session, 9, prep["id"], prep["jobId"])
    version = svc.read(db_session, 9, prep["id"])["version"]
    env_ids = {f["id"]: f["value"] for f in version["environmentalFacts"]}
    plan_ids = {f["id"]: f["value"] for f in version["planningFacts"]}
    assert {"solarOptimalAxisDeg", "solarWinterNoonAltDeg", "climateRegime", "westThermalRisk"} <= set(env_ids)
    assert "conceptualBuildableRatioPct" in plan_ids


def test_overpass_mirror_failover_on_ban_json_and_initial_concept_proposal(db_session):
    import asyncio
    import httpx
    from app.db.models import Project, User
    from app.services.geospatial import osm_overpass

    calls = []

    def handler(req):
        calls.append(str(req.url))
        if "maps.mail.ru" in str(req.url):
            return httpx.Response(
                200,
                json={"error": "Your queries are permanently banned from overpass-api.de."},
            )
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "way",
                        "id": 101,
                        "tags": {"highway": "primary", "name": "Fallback Road"},
                        "geometry": [{"lon": 77.621, "lat": 12.978}, {"lon": 77.625, "lat": 12.978}],
                    }
                ]
            },
        )

    orig = httpx.AsyncClient
    with patch.object(
        osm_overpass,
        "OVERPASS_URLS",
        ("https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass.kumi.systems/api/interpreter"),
    ):
        with patch.object(httpx, "AsyncClient", lambda **kw: orig(transport=httpx.MockTransport(handler), **kw)):
            geo = asyncio.run(osm_overpass.fetch_osm_features((12.976, 77.621, 12.980, 77.626)))

    assert len(calls) == 2
    assert len(geo["features"]) == 1
    assert geo["features"][0]["properties"]["name"] == "Fallback Road"

    db_session.add(User(id=11, name="Draft", email="draft@site.test"))
    db_session.flush()
    db_session.add(Project(id=38, user_id=11, name="testin1", project_type="building"))
    db_session.commit()

    req_new = SimpleNamespace(
        request_id="00000000-0000-0000-0000-000000000038",
        project_id=38,
        revision_id=None,
        selected_ids=[],
        dirty=True,
    )
    prop = site_tools.dispatch_model_tool(
        "build_master_structure",
        {"project_id": 38, "brief_text": "3-story office building"},
        db_session,
        11,
        req_new,
    )
    assert prop["kind"] == "review_proposal" and prop["requiresApproval"] is True

    try:
        site_tools.dispatch_model_tool(
            "edit_3d_model",
            {"project_id": 38, "action": "fix_issues"},
            db_session,
            11,
            req_new,
        )
        assert False, "edit_3d_model must still fail while dirty"
    except ValueError as exc:
        assert "unsaved model edits" in str(exc)

    # Full HTTP POST /api/assistant/approve-proposal path on new project (revision_id=None)
    import pathlib
    import tempfile
    from uuid import uuid4
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes import site_assistant as route
    from app.core.config import settings
    from app.core.security import get_current_user_id
    from app.db.session import get_db
    from app.services.assistant import site_store

    from app.services.ai import billing as ai_billing

    with tempfile.TemporaryDirectory() as td:
        orig_hist = settings.ASSISTANT_HISTORY_DB
        settings.ASSISTANT_HISTORY_DB = str(pathlib.Path(td) / "hist.db")
        try:
            app = FastAPI()
            app.include_router(route.router)
            app.dependency_overrides[get_db] = lambda: db_session
            app.dependency_overrides[get_current_user_id] = lambda: 11

            tid = str(uuid4())
            turn_req = route.Turn(
                request_id=tid,
                message="build",
                page="/projects/38/workspace",
                project_id=38,
                revision_id=None,
                selected_ids=[],
                dirty=True,
            )
            prop2 = site_tools.dispatch_model_tool(
                "generate_3d_model",
                {"project_id": 38, "structure_type": "building", "archetype": "building_rcc_frame", "floors": 3},
                db_session,
                11,
                turn_req,
            )
            task = {
                "id": tid,
                "request": turn_req.model_dump(),
                "status": "SUCCEEDED",
                "events": [{"type": "tool_result", "name": "generate_3d_model", "ok": True, "result": prop2}],
                "reply": "Proposal ready",
                "model": turn_req.model,
                "requests": [],
            }
            ai_billing.reserve_spend(
                db_session,
                11,
                request_id=tid,
                round_index=0,
                model=turn_req.model,
                reserved_usd=0.01,
                reserved_tokens=10,
                project_id=38,
                task=task,
            )
            ai_billing.finish_spend(db_session, 11, request_id=tid, task=task)

            with (
                patch("app.services.geospatial.osm_overpass.fetch_osm_features", side_effect=_mock_urban_osm),
                patch("app.services.geospatial.terrain.sample_elevations", side_effect=_mock_sloped_elevations),
                TestClient(app) as client,
            ):
                resp = client.post(
                    "/api/assistant/approve-proposal",
                    json={
                        "project_id": 38,
                        "revision_id": None,
                        "selected_ids": [],
                        "dirty": True,
                        "task_id": tid,
                        "proposal_id": prop2["proposalId"],
                        "approve": True,
                    },
                )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["kind"] == "design_generation"
            assert body["saved"] is True
            assert body["revisionId"] is not None
        finally:
            settings.ASSISTANT_HISTORY_DB = orig_hist
