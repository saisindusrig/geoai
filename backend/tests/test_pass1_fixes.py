from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.models import DesignScenario, ModelRevision, Project, QuantityEstimate, RateItem, User
from app.main import app
from app.services.ai import providers
from app.services.assistant import site_store, site_tools
from app.services.design.editable_model import geometry_spec_to_document
from app.services.project_validation import validate_project


def _ensure_user_and_rates(db_session):
    if db_session.get(User, 1) is None:
        db_session.add(User(id=1, name="Dev User", email="dev@example.com", role="admin", plan="admin"))
    if db_session.query(RateItem).count() == 0:
        db_session.add_all([
            RateItem(region="default", item_code="EXC-SOIL", item_name="Excavation", unit="m3", rate=250.0),
            RateItem(region="default", item_code="CONC-M35", item_name="Concrete M35", unit="m3", rate=8500.0),
            RateItem(region="default", item_code="STEEL-FE500", item_name="Steel Fe500", unit="kg", rate=75.0),
            RateItem(region="default", item_code="FORMWORK", item_name="Formwork", unit="sqm", rate=650.0),
            RateItem(region="default", item_code="ASPHALT", item_name="Asphalt", unit="m3", rate=11000.0),
        ])
    db_session.commit()


def test_save_model_glb_export_and_exact_pdf_cors_headers(client, db_session):
    _ensure_user_and_rates(db_session)
    project = Project(
        id=951,
        user_id=1,
        name="Pass1 Bridge",
        project_type="bridge",
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.97]]},
    )
    scenario = DesignScenario(id=952, project_id=951, name="Bridge Scenario", status="completed")
    db_session.add_all([project, scenario])
    db_session.flush()
    doc = geometry_spec_to_document(
        project,
        scenario,
        {"objects": [
            {"kind": "box", "name": "Deck", "layer": "deck", "size": [40, 12, 0.45], "center": [0, 0, 7]},
            {"kind": "box", "name": "Girder", "layer": "steel", "size": [40, 0.45, 1.1], "center": [0, 0, 6.2]},
        ]},
    )
    first_rev = ModelRevision(project_id=951, design_scenario_id=952, revision_number=1, document_json=doc, source="ai_generate", user_id=1)
    db_session.add(first_rev)
    db_session.commit()

    # 1. Save revision succeeds and produces populated QuantityEstimate
    doc["components"][0]["transform"]["position"][2] = 7.5
    save_res = client.post(
        "/api/projects/951/scenarios/952/model-revisions",
        json={"base_revision_id": first_rev.id, "document": doc, "source": "manual_edit"},
    )
    assert save_res.status_code == 200, save_res.text
    rev2_id = save_res.json()["id"]
    latest_est = db_session.query(QuantityEstimate).filter_by(design_scenario_id=952, model_revision_id=rev2_id).first()
    assert latest_est is not None
    assert len(latest_est.line_items_json) >= 3

    # 2. Unverified bridge revision blocks non-preview GLB (409), while ?draft_preview=true returns 200
    glb_blk = client.get(f"/api/projects/951/exports/model.glb?revision_id={rev2_id}")
    assert glb_blk.status_code == 409, glb_blk.text

    glb_res = client.get(f"/api/projects/951/exports/model.glb?revision_id={rev2_id}&draft_preview=true")
    assert glb_res.status_code == 200, glb_res.text
    assert glb_res.headers["content-type"].startswith("model/gltf-binary")
    assert glb_res.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"

    # 3. Exact-revision PDF sets and exposes X-Struvo-* headers over CORS
    pdf_res = client.get(
        f"/api/projects/951/exports/pdf?mode=exact_revision&scenario_id=952&revision_id={rev2_id}&draft_preview=true",
        headers={"Origin": "http://127.0.0.1:3001"},
    )
    assert pdf_res.status_code == 200, pdf_res.text
    assert pdf_res.headers.get("X-Struvo-Revision-Id") == str(rev2_id)
    assert pdf_res.headers.get("X-Struvo-Report-Mode") == "exact_revision"
    exposed = pdf_res.headers.get("access-control-expose-headers", "").lower()
    assert "x-struvo-revision-id" in exposed
    assert "x-struvo-document-sha256" in exposed


def test_experimental_cad_capability_returns_200_disabled(client, db_session, monkeypatch):
    _ensure_user_and_rates(db_session)
    monkeypatch.delenv("GEOAI_EXPERIMENTAL_CAD", raising=False)
    db_session.add(Project(id=953, user_id=1, name="Cap Check", project_type="bridge"))
    db_session.commit()
    res = client.get("/api/projects/953/experimental-cad/capability")
    assert res.status_code == 200
    assert res.json()["enabled"] is False


def test_edit_3d_model_clearance_does_not_crash_on_missing_floors(db_session):
    _ensure_user_and_rates(db_session)
    project = Project(
        id=954,
        user_id=1,
        name="Edit Model Bridge",
        project_type="bridge",
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.97]]},
    )
    scenario = DesignScenario(id=955, project_id=954, name="Baseline", status="completed", input_parameters_json={"clearance_m": 6.0})
    db_session.add_all([project, scenario])
    db_session.flush()
    rev = ModelRevision(
        project_id=954,
        design_scenario_id=955,
        revision_number=1,
        document_json=geometry_spec_to_document(project, scenario, {"objects": []}),
        source="ai_generate",
        user_id=1,
    )
    db_session.add(rev)
    db_session.commit()

    owner = 1
    request = SimpleNamespace(project_id=954, page="workspace", selected_ids=[], revision_id=rev.id, client_context={}, unsaved_changes=False)
    with (
        patch("app.services.assistant.site_tools.context", return_value={"project": {"id": 954}}),
        patch("app.services.jobs.submit_design_generation", return_value="job-edit-123"),
    ):
        out = site_tools.execute(
            "edit_3d_model",
            {"project_id": 954, "action": "update_parameters", "clearance_m": 8.5, "fix_summary": "Raise clearance"},
            db_session,
            owner,
            request,
        )
    assert out["kind"] == "design_generation"
    assert out["appliedParameters"]["clearance_m"] == 8.5


def test_deleted_project_clears_assistant_history(client, db_session, tmp_path, monkeypatch):
    _ensure_user_and_rates(db_session)
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "assistant-test.db"))
    project = Project(id=956, user_id=1, name="Temp Delete Project", project_type="bridge")
    db_session.add(project)
    db_session.commit()

    with site_store.connection() as conn:
        conn.execute(
            "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?)",
            ("task-956", 1, 956, 1000.0, "SUCCEEDED", "gemini-2.5-pro", 0.0, 10, '{"id":"task-956","request":{"project_id":956}}'),
        )
    assert len(site_store.history(1, 956)) == 1
    res = client.delete("/api/projects/956")
    assert res.status_code == 204
    assert site_store.history(1, 956) == []


def test_bridge_mock_generate_and_validation_centroid(db_session):
    _ensure_user_and_rates(db_session)
    out = providers._mock_generate("bridge", {"length_m": 150.0, "lanes": 4})
    assert "bridge" in out["summary"].lower()

    project = Project(
        id=957,
        user_id=1,
        name="Centroid Check",
        project_type="bridge",
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.972]]},
    )
    db_session.add(project)
    db_session.commit()
    val = validate_project(db_session, project)
    loc_check = next(c for c in val["checks"] if c["id"] == "location")
    crs_check = next(c for c in val["checks"] if c["id"] == "crs")
    assert loc_check["passed"] is True
    assert crs_check["passed"] is True


def test_unhandled_500_returns_cors_headers():
    with TestClient(app, raise_server_exceptions=False) as err_client:
        with patch("app.api.routes.system._ai_provider_status", side_effect=RuntimeError("boom")):
            res = err_client.get("/api/system/status", headers={"Origin": "http://127.0.0.1:3001"})
    assert res.status_code == 500
    assert res.headers.get("access-control-allow-origin") == "http://127.0.0.1:3001"
