"""Unit tests for Pillar 4 Multi-Option Site Trade-Off Studio."""

from app.api.routes.site_assistant import Context
from app.db.models import Project, User
from app.services.assistant import site_tools


def _seed(db_session, *, project_type="bridge"):
    user = User(email=f"tradeoff_{project_type}@test.com", name="Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    proj = Project(
        user_id=user.id,
        name=f"Tradeoff {project_type}",
        project_type=project_type,
        location_name="Pune Corridor",
    )
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)
    return user, proj


def test_bridge_tradeoffs_returns_3_options_with_cost_carbon_schedule_and_prompts(db_session):
    user, proj = _seed(db_session, project_type="bridge")
    req = Context(page=f"/projects/{proj.id}/workspace", project_id=proj.id)

    res = site_tools.execute("generate_site_tradeoffs", {"priority": "lowest_cost", "deck_width_m": 14.0}, db_session, user.id, req)
    assert res["kind"] == "tradeoff_studio"
    assert res["domain"] == "bridge"
    assert len(res["options"]) == 3

    recommended = [o for o in res["options"] if o["recommended"]]
    assert len(recommended) == 1
    cheapest = min(res["options"], key=lambda o: o["costCrInr"])
    assert recommended[0]["id"] == cheapest["id"]

    for opt in res["options"]:
        assert opt["costCrInr"] > 0
        assert opt["concreteM3"] > 0
        assert opt["steelTonnes"] > 0
        assert opt["embodiedCarbonTco2e"] > 0
        assert opt["durationMonths"] > 0
        assert "Generate Option" in opt["generatePrompt"]


def test_building_tradeoffs_fastest_schedule_recommends_steel_frame(db_session):
    user, proj = _seed(db_session, project_type="building")
    req = Context(page=f"/projects/{proj.id}/workspace", project_id=proj.id)

    res = site_tools.execute("generate_site_tradeoffs", {"floors": 6, "priority": "fastest_schedule"}, db_session, user.id, req)
    assert res["kind"] == "tradeoff_studio"
    assert res["domain"] == "building"
    assert len(res["options"]) == 3

    recommended = next(o for o in res["options"] if o["recommended"])
    assert recommended["archetype"] == "building_steel_frame"
    fastest = min(res["options"], key=lambda o: o["durationMonths"])
    assert recommended["id"] == fastest["id"]
