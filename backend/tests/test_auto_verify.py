"""Unit tests for the autonomous 5-phase self-audit & auto-repair loop."""

from app.api.routes.site_assistant import Context
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.services import jobs
from app.services.assistant import site_tools


def _seed_project(db_session, *, project_type="bridge", components=None, params=None):
    user = User(email=f"verify_{project_type}_{id(components)}@test.com", name="Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name=f"Verify {project_type}", project_type=project_type)
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    if components is None:
        return user, project, None

    scen = DesignScenario(
        project_id=project.id,
        name="Baseline",
        input_parameters_json=params or {},
        status="completed",
    )
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)

    doc = {
        "units": "metric",
        "components": components,
        "metadata": {"design_parameters": params or {}},
    }
    rev = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc)
    db_session.add(rev)
    db_session.commit()
    db_session.refresh(rev)
    return user, project, rev


def test_auto_verify_no_model_returns_no_model_verdict(db_session):
    user, project, _ = _seed_project(db_session, components=None)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id)

    res = site_tools.execute("verify_and_repair_3d_model", {}, db_session, user.id, req)
    assert res["kind"] == "auto_verify_report"
    assert res["hasModel"] is False
    assert res["overallVerdict"] == "NO_MODEL"
    assert len(res["phases"]) == 5


def test_auto_verify_healthy_bridge_passes_without_repair(db_session):
    comps = [
        {"id": "f1", "name": "Pile Cap 1", "category": "foundations", "geometry": {"kind": "box", "size": [6, 6, 1.5]}, "transform": {"position": [0, 0, -1], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "ab1", "name": "West Abutment", "category": "abutments", "geometry": {"kind": "box", "size": [4, 12, 6]}, "transform": {"position": [-20, 0, 3.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "p1", "name": "Pier 1", "category": "piers", "geometry": {"kind": "box", "size": [2, 2, 7]}, "transform": {"position": [0, 0, 3.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "pc1", "name": "Pier Cap 1", "category": "pier_caps", "geometry": {"kind": "box", "size": [3, 11, 1.4]}, "transform": {"position": [0, 0, 7.2], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "g1", "name": "Box Girder", "category": "girders", "geometry": {"kind": "box", "size": [28, 8, 1.8]}, "transform": {"position": [14, 0, 7.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "d1", "name": "Deck Span 1", "category": "deck", "geometry": {"kind": "box", "size": [28, 12, 0.45]}, "transform": {"position": [14, 0, 8.7], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "d0", "name": "Approach Deck West", "category": "deck", "geometry": {"kind": "box", "size": [22, 12, 0.45]}, "transform": {"position": [-11, 0, 2.0], "rotation_deg": [0, 2.8, 0], "scale": [1, 1, 1]}},
        {"id": "r1", "name": "Pier Rebar Cage", "category": "rebar", "geometry": {"kind": "box", "size": [1.6, 1.6, 6.5]}, "transform": {"position": [0, 0, 3.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
        {"id": "b1", "name": "Crash Barrier", "category": "barriers", "geometry": {"kind": "box", "size": [28, 0.5, 1.1]}, "transform": {"position": [14, 5.7, 9.4], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
    ]
    params = {
        "archetype": "bridge_box_girder",
        "foundation_type": "pile_group",
        "deck_width_m": 12.0,
        "pier_spacing_m": 28.0,
        "clearance_m": 6.0,
        "girder_count": 4,
    }
    user, project, rev = _seed_project(db_session, project_type="bridge", components=comps, params=params)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id, revision_id=rev.id)

    res = site_tools.execute("verify_and_repair_3d_model", {"live_load_kpa": 10.0, "soil_bearing_kpa": 400.0}, db_session, user.id, req)
    assert res["kind"] == "auto_verify_report"
    assert res["overallVerdict"] == "VERIFIED_PASS", res
    assert res["repairsTriggered"] is False
    assert res["repairJobId"] is None
    assert len(res["phases"]) == 5


def test_auto_verify_incomplete_overloaded_bridge_queues_repair(db_session, monkeypatch):
    queued_calls = []

    def fake_submit(**kwargs):
        queued_calls.append(kwargs)
        return "job-repair-001"

    monkeypatch.setattr(jobs, "submit_design_generation", fake_submit)

    # Only a deck slab (missing foundations, piers, rebar, barriers) + very long I-girder span
    comps = [
        {"id": "d1", "name": "Deck Slab", "category": "deck", "geometry": {"kind": "box", "size": [52, 12, 0.45]}, "transform": {"position": [26, 0, 8.7], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}},
    ]
    params = {
        "archetype": "bridge_i_girder",
        "foundation_type": "isolated_footing",
        "deck_width_m": 12.0,
        "pier_spacing_m": 52.0,
        "clearance_m": 6.5,
        "girder_count": 3,
    }
    user, project, rev = _seed_project(db_session, project_type="bridge", components=comps, params=params)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id, revision_id=rev.id)

    review_res = site_tools.execute("verify_and_repair_3d_model", {"live_load_kpa": 24.0, "soil_bearing_kpa": 120.0}, db_session, user.id, req)
    assert review_res["kind"] == "auto_verify_report"
    assert review_res["overallVerdict"] == "NEEDS_REVIEW"
    assert review_res["repairsTriggered"] is False
    assert len(review_res["repairActions"]) >= 1
    assert len(queued_calls) == 0

    res = site_tools.execute("verify_and_repair_3d_model", {"live_load_kpa": 24.0, "soil_bearing_kpa": 120.0, "auto_repair": True}, db_session, user.id, req)
    assert res["kind"] == "auto_verify_report"
    assert res["overallVerdict"] == "AUTO_REPAIR_QUEUED"
    assert res["repairsTriggered"] is True
    assert res["repairJobId"] == "job-repair-001"
    assert len(res["repairActions"]) >= 1
    assert len(queued_calls) == 1
    assert res["phases"][4]["status"] == "repaired"
