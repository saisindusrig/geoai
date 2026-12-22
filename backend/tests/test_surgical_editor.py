"""Unit tests for surgical area/component editing and local civil feature insertion."""

from app.api.routes.site_assistant import Context
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.services.assistant import site_tools
from app.services.design.catalog_identity import ensure_component_identity


def _seed_model(db_session):
    user = User(email="surgical@test.com", name="Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="Surgical Bridge", project_type="bridge")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    scen = DesignScenario(project_id=project.id, name="Baseline", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)

    doc = {
        "units": "metric",
        "components": [
            {
                "id": "pier-1",
                "name": "Pier 1 Column",
                "category": "piers",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [2.0, 2.0, 8.0]},
                "transform": {"position": [10.0, 0.0, 4.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "material": {"name": "RCC M35", "color": "#cbd5e1", "roughness": 0.7, "metalness": 0.1},
            },
            {
                "id": "pier-2",
                "name": "Pier 2 Column",
                "category": "piers",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [2.0, 2.0, 8.0]},
                "transform": {"position": [40.0, 0.0, 4.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "material": {"name": "RCC M35", "color": "#cbd5e1", "roughness": 0.7, "metalness": 0.1},
            },
            {
                "id": "deck-span-2",
                "name": "Deck Span 2",
                "category": "deck",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [30.0, 12.0, 0.5]},
                "transform": {"position": [25.0, 0.0, 9.0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "material": {"name": "RCC Deck", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
            },
        ],
    }
    for comp in doc["components"]:
        ensure_component_identity(comp, in_place=True)
    rev = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc)
    db_session.add(rev)
    db_session.commit()
    db_session.refresh(rev)
    return user, project, rev


def test_patch_selected_zone_modifies_only_selected_and_preserves_rest(db_session):
    user, project, rev = _seed_model(db_session)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id, revision_id=rev.id, selected_ids=["deck-span-2"])

    res = site_tools.execute(
        "patch_selected_zone",
        {
            "use_current_selection": True,
            "scale_size": [1.0, 1.25, 1.0],
            "translate_m": [0.0, 0.0, 1.5],
            "patch_summary": "Widen Span 2 deck by 25% and raise by 1.5m",
        },
        db_session,
        user.id,
        req,
    )
    assert res["kind"] == "model_updated"
    assert res["affectedCount"] == 1
    assert res["revisionNumber"] == 2

    latest = db_session.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
    comps = {c["id"]: c for c in latest.document_json["components"]}
    assert comps["deck-span-2"]["geometry"]["size"] == [30.0, 15.0, 0.5]
    assert comps["deck-span-2"]["transform"]["position"] == [25.0, 0.0, 10.5]
    # Untouched piers remain identical
    assert comps["pier-1"]["transform"]["position"] == [10.0, 0.0, 4.0]
    assert comps["pier-2"]["transform"]["position"] == [40.0, 0.0, 4.0]


def test_patch_zone_by_enu_bounds_targets_spatial_area(db_session):
    user, project, rev = _seed_model(db_session)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id, revision_id=rev.id)

    res = site_tools.execute(
        "patch_selected_zone",
        {
            "zone_bounds": {"min_x": 35.0, "max_x": 50.0},
            "set_color": "#0d9488",
            "patch_summary": "Highlight east pier zone",
        },
        db_session,
        user.id,
        req,
    )
    assert res["affectedCount"] == 1
    assert res["affectedComponentIds"] == ["pier-2"]


def test_add_local_civil_feature_inserts_multicomponent_assembly(db_session):
    user, project, rev = _seed_model(db_session)
    req = Context(page=f"/projects/{project.id}/workspace", project_id=project.id, revision_id=rev.id)

    res = site_tools.execute(
        "add_local_civil_feature",
        {
            "feature_type": "retaining_wall",
            "position": [0.0, 14.0, 0.0],
            "length_m": 20.0,
            "width_m": 4.0,
            "height_m": 5.0,
            "yaw_deg": 15.0,
            "label": "North Slope Wall",
        },
        db_session,
        user.id,
        req,
    )
    assert res["kind"] == "model_updated"
    assert res["featureType"] == "retaining_wall"
    assert res["addedCount"] >= 5
    assert res["revisionNumber"] == 2

    latest = db_session.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
    # Original 3 components + newly added retaining wall assembly
    assert len(latest.document_json["components"]) == 3 + res["addedCount"]
