"""Phase 1 unit tests for UniversalStructuralSpec, EngineeringDesignBrief, and Think-First tools."""

from types import SimpleNamespace

from app.core.disclaimer import DISCLAIMER
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.services.assistant import site_intelligence, site_tools
from app.api.routes.site_assistant import Context
from app.services.assistant.site_tools import GenerateDesign, PrepareDesignBrief
from app.services.design.engineering_brief import build_engineering_brief
from app.services.design.universal_spec import ALL_ARCHETYPES, UniversalStructuralSpec


def test_universal_spec_supports_all_archetypes():
    assert len(ALL_ARCHETYPES) == 15
    for archetype in ALL_ARCHETYPES:
        spec = UniversalStructuralSpec(archetype=archetype)
        assert spec.archetype == archetype
        dumped = spec.model_dump()
        assert dumped["archetype"] == archetype


def test_custom_parametric_supports_unusual_multi_module_assemblies(sample_alignment):
    project = SimpleNamespace(
        id=1,
        name="Canal Crossing",
        project_type="unclassified",
        alignment_geojson=sample_alignment,
        boundary_geojson=None,
    )
    for prompt, expected_roles in (
        ("Design a pedestrian footbridge with curved canopy and stair towers", {"footbridge_deck", "canopy_roof", "stair_tower"}),
        ("Design a 4-level multi-level parking structure with ramp core", {"parking_deck", "ramp", "stair_tower"}),
        ("Design a hybrid bridge with retaining wall approaches", {"portal_bay", "retaining_wall", "foundation_pad"}),
    ):
        brief = build_engineering_brief(project, prompt_notes=prompt)
        assert brief.archetype == "custom_parametric"
        roles = {m.role for m in brief.design_spec.custom_modules}
        assert expected_roles.issubset(roles)
        assert brief.conceptual_only is True
        assert DISCLAIMER in brief.disclaimer


def test_synthesize_site_constraints_graceful_fallback_on_timeout(monkeypatch, sample_alignment, sample_boundary):
    async def boom_osm(_bbox):
        raise TimeoutError("Overpass timed out")

    async def boom_terrain(_pts, project_id=None, pre_resolved=None):
        raise RuntimeError("Elevation service rate limited")

    monkeypatch.setattr(site_intelligence.osm_overpass, "fetch_osm_features", boom_osm)
    monkeypatch.setattr(site_intelligence.terrain, "sample_elevations", boom_terrain)

    project = SimpleNamespace(
        id=7,
        name="Resilient Site",
        alignment_geojson=sample_alignment,
        boundary_geojson=sample_boundary,
        center_lat=12.9715,
        center_lng=77.5945,
    )
    res = site_intelligence.synthesize_site_constraints(project)
    assert res["ok"] is True
    assert res["degraded"] is True
    assert res["fallbackReason"]
    assert res["alignmentLengthM"] > 0
    assert res["boundaryAreaSqm"] > 0


def test_synthesize_site_constraints_extracts_crossing_avoidance(monkeypatch, sample_alignment):
    mid_lon = (sample_alignment["coordinates"][0][0] + sample_alignment["coordinates"][2][0]) / 2
    mid_lat = (sample_alignment["coordinates"][0][1] + sample_alignment["coordinates"][2][1]) / 2

    async def fake_osm(_bbox):
        return {
            "mock": False,
            "features": [
                {
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[mid_lon, mid_lat - 0.002], [mid_lon, mid_lat + 0.002]],
                    },
                    "properties": {"category": "waterway", "name": "Vrishabhavathi River", "osm_id": "w1"},
                }
            ],
        }

    async def fake_terrain(pts, project_id=None, pre_resolved=None):
        return {"provider": "test-dem", "assumed": False, "elevations_m": [900.0 + i * 0.4 for i in range(len(pts))]}

    monkeypatch.setattr(site_intelligence.osm_overpass, "fetch_osm_features", fake_osm)
    monkeypatch.setattr(site_intelligence.terrain, "sample_elevations", fake_terrain)

    project = SimpleNamespace(
        id=8,
        name="River Bridge",
        alignment_geojson=sample_alignment,
        boundary_geojson=None,
        center_lat=mid_lat,
        center_lng=mid_lon,
    )
    res = site_intelligence.synthesize_site_constraints(project)
    assert res["hasWaterwayCrossing"] is True
    assert res["recommendedMinClearanceM"] >= 8.0
    assert len(res["avoidStations"]) == 1
    assert res["avoidStations"][0]["kind"] == "waterways"

    brief = build_engineering_brief(
        project,
        site_constraints=res,
        prompt_notes="Analyze this site and design a bridge over the river with a box-girder main span and pile foundations",
    )
    assert brief.archetype == "bridge_box_girder"
    assert brief.foundation_selection["foundation_type"] == "pile_group"
    assert brief.design_spec.dimensions.clearance_m >= 8.0
    assert len(brief.load_path) >= 3
    assert DISCLAIMER in brief.disclaimer


def test_building_brief_infers_rcc_office_with_shear_core_and_raft(sample_boundary):
    project = SimpleNamespace(
        id=9,
        name="Tech Park Block",
        project_type="unclassified",
        alignment_geojson=None,
        boundary_geojson=sample_boundary,
        center_lat=12.9715,
        center_lng=77.5945,
    )
    brief = build_engineering_brief(
        project,
        prompt_notes="Design a 6-story RCC office building with a shear core and raft foundation",
    )
    assert brief.archetype == "building_rcc_frame"
    assert brief.design_spec.project_type == "building"
    assert brief.design_spec.dimensions.floors == 6
    assert brief.foundation_selection["foundation_type"] == "raft"
    assert brief.design_spec.layers.include_shear_core is True
    assert any("Shear Core" in step for step in brief.load_path)
    assert DISCLAIMER in brief.disclaimer


def test_site_tools_prepare_brief_and_generate_persists_spec(db_session, monkeypatch, sample_alignment):
    user = User(email="brief@test.com", name="Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(
        user_id=user.id,
        name="ThinkFirst Bridge",
        project_type="bridge",
        alignment_geojson=sample_alignment,
        center_lat=12.9717,
        center_lng=77.5947,
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    monkeypatch.setattr(
        site_intelligence,
        "synthesize_site_constraints",
        lambda _p, buffer_m=250.0, **_kw: {
            "ok": True,
            "degraded": False,
            "alignmentLengthM": 520.0,
            "hasWaterwayCrossing": True,
            "recommendedMinClearanceM": 8.0,
            "avoidStations": [{"station_m": 260.0, "half_width_m": 14.0, "kind": "waterways", "name": "River"}],
            "reliefM": 3.5,
            "gradeClass": "moderate",
            "crossings": {"waterways": [{"name": "River", "crossingStationM": 260.0}], "roads": [], "railways": [], "buildings": []},
        },
    )

    from app.services import jobs
    monkeypatch.setattr(jobs, "submit_design_generation", lambda **_kw: "job-thinkfirst-1")

    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id)
    brief_args = PrepareDesignBrief(
        project_id=project.id,
        prompt_notes="Design a bridge over the river with a box-girder main span and pile foundations",
    ).model_dump()
    brief_res = site_tools.execute("prepare_design_brief", brief_args, db_session, user.id, req)
    assert brief_res["archetype"] == "bridge_box_girder"
    assert brief_res["foundation_selection"]["foundation_type"] == "pile_group"
    assert brief_res["conceptual_only"] is True

    gen_args = GenerateDesign(
        project_id=project.id,
        prompt_notes="Design a bridge over the river with a box-girder main span and pile foundations",
    ).model_dump()
    gen_res = site_tools.execute("generate_3d_model", gen_args, db_session, user.id, req)
    assert gen_res["kind"] == "design_generation"
    assert gen_res["archetype"] == "bridge_box_girder"
    assert gen_res["foundationType"] == "pile_group"
    assert gen_res["engineeringBrief"]["conceptual_only"] is True

    scen = db_session.get(DesignScenario, gen_res["scenarioId"])
    assert scen is not None
    assert scen.input_parameters_json["design_spec"]["archetype"] == "bridge_box_girder"
    assert scen.input_parameters_json["engineering_brief"]["foundation_selection"]["foundation_type"] == "pile_group"

    # Also verify inspect_3d_model exposes embedded metadata brief from ModelRevision
    rev = ModelRevision(
        project_id=project.id,
        design_scenario_id=scen.id,
        revision_number=1,
        source="ai_generate",
        document_json={
            "components": [{"id": "deck", "category": "deck", "transform": {"position": [0, 0, 8]}}],
            "metadata": {
                "archetype": "bridge_box_girder",
                "engineering_brief": scen.input_parameters_json["engineering_brief"],
                "design_spec": scen.input_parameters_json["design_spec"],
            },
        },
    )
    db_session.add(rev)
    db_session.commit()
    insp = site_tools.execute("inspect_3d_model", {"project_id": project.id}, db_session, user.id, req)
    assert insp["hasEngineeringBrief"] is True
    assert insp["archetype"] == "bridge_box_girder"


def test_site_store_allows_four_provider_rounds_for_think_first(monkeypatch, tmp_path):
    from fastapi import HTTPException
    from app.core.config import settings
    from app.services.assistant import site_store

    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "hist.db"))
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_REQUESTS", 100)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1000000)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 50.0)

    quote = {"reserved_usd": 0.01, "tokens": 500, "state": "RESERVED"}
    task = {"id": "t1", "status": "RUNNING", "request": {"q": 1}, "requests": [dict(quote)], "reserved_usd": 0.01}
    assert site_store.reserve(1, 1, "t1", "gemini-2.5-pro", 0.01, 500, task) is None
    assert site_store.MAX_ROUNDS >= 4
    for _ in range(site_store.MAX_ROUNDS - 1):
        site_store.reserve_next(1, "t1", dict(quote), task)
    assert len(task["requests"]) == site_store.MAX_ROUNDS
    try:
        site_store.reserve_next(1, "t1", dict(quote), task)
        assert False, "Exceeding MAX_ROUNDS provider round should be rejected"
    except HTTPException as exc:
        assert exc.status_code == 409

