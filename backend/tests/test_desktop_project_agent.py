"""Project-agent acceptance tests with isolated stores and mocked inference."""
from copy import deepcopy
import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import project_agent_planner
from app.api.routes.desktop_project_agent import create_router
from app.core.security import get_current_user_id
from app.db.models import ModelRevision, QuantityEstimate
from app.db.session import get_db
from app.services.assistant import site_provider, site_store
from test_site_assistant import assistant  # noqa: F401
from test_site_workspace import site_db  # noqa: F401
from test_supervised_primitive import ARGS, setup


ROOT = "/api/desktop/project-agent"
PROJECT = f"{ROOT}/1"
START = {"prompt": "Inspect the saved model and summarize quantities.", "revision_id": 1}
PREVIEW = {
    "tool": "prepare_primitive_preview",
    "arguments": {key: value for key, value in ARGS.items() if key not in {"project_id", "revision_id"}},
}


def local_client(db, database):
    app = FastAPI()
    app.include_router(create_router(database))
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: 1
    return TestClient(app)


def start(client, payload=START):
    response = client.post(f"{PROJECT}/runs", json=payload)
    assert response.status_code == 201, response.text
    run = response.json()["id"]
    return run, f"{ROOT}/internal/1/{run}"


def test_project_receipts_followup_and_approval_boundaries(site_db, tmp_path):
    revision = setup(site_db)
    source = deepcopy(revision.document_json)
    site_db.add(QuantityEstimate(design_scenario_id=1, model_revision_id=1, concrete_m3=42.25))
    site_db.commit()
    client = local_client(site_db, tmp_path / "project.sqlite")
    assert client.get(PROJECT).json() == {"consent": False, "runs": []}
    assert client.post(f"{PROJECT}/runs", json=START).status_code == 403
    assert client.get(f"{ROOT}/2").status_code == 404
    assert client.put(f"{PROJECT}/consent").status_code == 200

    run, internal = start(client)
    assert client.post(f"{PROJECT}/runs", json=START).status_code == 409
    request = client.get(f"{internal}/request").json()
    assert request == {"request_id": run, "prompt": START["prompt"], "component_counts": {"column": 1}, "follow_up": None}
    assert client.post(f"{internal}/plan", json={"steps": [
        {"tool": "list_components"}, {"tool": "check_layout"}, {"tool": "read_quantities"}, PREVIEW,
    ]}).json() == {"continue": True}
    for more in (True, True, True, False):
        assert client.post(f"{internal}/advance").json() == {"continue": more}
    task = client.get(PROJECT).json()["runs"][0]
    assert task["status"] == "completed" and task["revisionId"] == 1
    assert task["results"][0]["data"]["components"][0]["id"] == "existing"
    assert task["results"][1]["data"]["passed"] is True
    assert task["results"][2]["data"]["quantities"][0] == {"label": "Concrete", "value": 42.25, "unit": "m³"}
    command = client.get(f"{PROJECT}/runs/{run}/preview").json()
    assert command["agentRunId"] == run and command["requiresApproval"]
    assert revision.document_json == source and site_db.query(ModelRevision).count() == 1

    _, followup = start(client, {**START, "previous_id": run, "prompt": "Check those values again."})
    cloud = client.get(f"{followup}/request").json()
    assert cloud["follow_up"]["previous_prompt"] == START["prompt"]
    assert cloud["follow_up"]["previous_tools"][2] == {"tool": "read_quantities", "available": True}
    assert "42.25" not in json.dumps(cloud) and "existing" not in json.dumps(cloud)
    assert client.delete(f"{PROJECT}/consent").json() == {"consent": False}
    assert client.get(f"{followup}/request").status_code == 409
    assert client.post(f"{followup}/plan", json={"steps": [{"tool": "list_components"}]}).status_code == 409

    site_db.add(ModelRevision(project_id=1, design_scenario_id=1, revision_number=2, document_json=source))
    site_db.commit()
    assert client.get(f"{PROJECT}/runs/{run}/preview").status_code == 409


def test_invalid_tools_stop_and_restart(site_db, tmp_path):
    setup(site_db)
    database = tmp_path / "project.sqlite"
    client = local_client(site_db, database)
    client.put(f"{PROJECT}/consent")
    _, internal = start(client)
    assert client.post(f"{internal}/plan", json={"steps": [{"tool": "shell"}]}).status_code == 422
    assert client.post(f"{internal}/plan", json={"steps": [{"tool": "list_components", "arguments": {"project_id": 2}}]}).json() == {"continue": False}
    assert client.get(PROJECT).json()["runs"][0]["results"] == []
    run, internal = start(client)
    assert client.post(f"{internal}/plan", json={"steps": [{"tool": "list_components"}, {"tool": "read_quantities"}]}).status_code == 200
    assert client.post(f"{internal}/advance").json() == {"continue": True}
    assert client.post(f"{PROJECT}/runs/{run}/stop").json()["status"] == "stopped"
    assert client.post(f"{internal}/advance").status_code == 409
    start(client)
    reopened = local_client(site_db, database).get(PROJECT).json()
    assert reopened["consent"] and reopened["runs"][-1]["status"] == "interrupted"
    assert len(reopened["runs"][-2]["results"]) == 1


def test_hosted_planner_validates_payload_and_accounts_without_saving_context(assistant):
    client, _, monkeypatch, app = assistant
    app.include_router(project_agent_planner.router)
    payload = {"request_id": str(uuid4()), "prompt": "Inspect sample project.", "component_counts": {"column": 2}}

    async def stream(messages, model, tools):
        assert tools == []
        sent = json.loads(messages[1]["content"])
        assert sent["request"] == payload["prompt"] and sent["component_counts"] == {"column": 2}
        assert "project_id" not in sent["tool_catalogue"]["list_components"]["arguments"]["properties"]
        yield {"type": "completion", "message": {"content": '{"steps":[{"tool":"list_components"}]}'},
               "usage": {"prompt_tokens": 40, "completion_tokens": 20}}

    monkeypatch.setattr(site_provider, "stream", stream)
    route = "/api/assistant/project-plan"
    assert client.post(route, json={**payload, "full_geometry": {"x": 5}}).status_code == 422
    assert client.post(route, json=payload).json()["steps"] == [{"tool": "list_components", "arguments": {}}]
    assert client.post(route, json=payload).status_code == 409
    assert client.get("/api/assistant/history").json() == {"tasks": []}
    assert site_store.snapshot(1)["daily_requests"] == 1
    with site_store.connection() as connection:
        assert payload["prompt"] not in connection.execute("SELECT payload FROM tasks").fetchone()[0]
