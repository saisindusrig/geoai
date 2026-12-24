"""Black-box end-to-end acceptance tests for Milestone M6:
Unified Studio API, 4 Discipline AI Adapters, Jargon Guard & Assistant Wiring.

Validates contracts specified in SPEC.md §3.3, §3.3b, §5 M6, and §7.6:
1. Authenticated TestClient coverage for /api/projects/{id}/studios/* (401/404 auth/ownership,
   manifest, pre-run empty schedules/2d-views/landxml 404, POST /{studio}/run across all 4
   studios with 6-gate BIM QA, IndependentVerifier, CalculationAuditEntry, plain-English
   OwnerSummary, CDE WIP/S0 + prior-studio snapshot preservation, LandXML 1.2 export,
   and POST /propagate).
2. Discipline adapter registry (`architecture`, `structural`, `mepf`, `civil`, `steel`),
   plain-English jargon checks on questions & owner summaries, all 7 new strict tools in
   `site_tools.py` & `autonomous_agent.py`, `Context`/`Turn` (`active_studio`), `turn_tools`,
   `prompts.SYSTEM`, and mocked `/api/assistant/turn` execution.
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.api.routes import site_assistant as assistant_route
from app.api.routes.studios import StudioRunPayload
from app.core.config import settings
from app.core.security import create_access_token
from app.db.models import ModelRevision, Project, User
from app.services.assistant import autonomous_agent, prompts, site_provider, site_tools
from app.services.assistant.discipline_intelligence import (
    DisciplineIntelligenceAdapter,
    get_discipline_adapter,
)
from app.services.assistant.jargon_linter import lint_plain_english
from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter
from app.services.assistant.studio_intelligence_adapters import (
    ArchitectureIntelligenceAdapter,
    CivilInfraIntelligenceAdapter,
    MepfIntelligenceAdapter,
    StructuralIntelligenceAdapter,
    run_studio_pipeline,
)
from app.services.governance.solver_guard import SolverIsolationError


def _seed_users_and_projects(db_session) -> tuple[Project, Project]:
    u1 = db_session.get(User, 1)
    if u1 is None:
        u1 = User(id=1, name="Owner One", email="owner1@studios.test", role="admin", plan="admin")
        db_session.add(u1)
    u2 = db_session.get(User, 2)
    if u2 is None:
        u2 = User(id=2, name="Owner Two", email="owner2@studios.test", role="user", plan="free")
        db_session.add(u2)
    db_session.flush()

    p1 = Project(
        user_id=1,
        name="Unified 4-Studio Hub",
        project_type="building",
        location_name="Pune",
        center_lat=18.5204,
        center_lng=73.8567,
    )
    p2 = Project(
        user_id=2,
        name="Foreign Project",
        project_type="road",
        location_name="Delhi",
        center_lat=28.6139,
        center_lng=77.2090,
    )
    db_session.add_all([p1, p2])
    db_session.commit()
    db_session.refresh(p1)
    db_session.refresh(p2)
    return p1, p2


# ---------------------------------------------------------------------------
# 1. Unified Studios API Routes (Auth, Ownership, All 4 Studios, LandXML, DAG)
# ---------------------------------------------------------------------------


def test_studios_api_auth_and_cross_user_ownership(client, db_session, monkeypatch):
    p1, _p2 = _seed_users_and_projects(db_session)

    # Unauthenticated requests blocked (401) when AUTH_REQUIRE_JWT=True
    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", True)
    assert client.get(f"/api/projects/{p1.id}/studios/manifest").status_code == 401
    assert client.post(f"/api/projects/{p1.id}/studios/architecture/run", json={}).status_code == 401

    # Valid bearer token for user 2 cannot access user 1's project (404)
    tok_u2 = create_access_token(2)
    h_u2 = {"Authorization": f"Bearer {tok_u2}"}
    assert client.get(f"/api/projects/{p1.id}/studios/manifest", headers=h_u2).status_code == 404
    assert client.post(f"/api/projects/{p1.id}/studios/structural/run", json={}, headers=h_u2).status_code == 404
    assert client.get(f"/api/projects/{p1.id}/studios/mepf/schedules", headers=h_u2).status_code == 404
    assert client.get(f"/api/projects/{p1.id}/studios/civil/2d-views", headers=h_u2).status_code == 404
    assert client.get(f"/api/projects/{p1.id}/studios/civil/exports/landxml", headers=h_u2).status_code == 404
    assert (
        client.post(
            f"/api/projects/{p1.id}/studios/propagate",
            json={"trigger_node": "arch_spatial_program_and_massing"},
            headers=h_u2,
        ).status_code
        == 404
    )


def test_studios_api_e2e_all_4_studios_persistence_landxml_and_propagate(client, db_session):
    p1, _p2 = _seed_users_and_projects(db_session)

    # 1. Pre-run manifest & empty schedules/views/404 LandXML
    man_resp = client.get(f"/api/projects/{p1.id}/studios/manifest")
    assert man_resp.status_code == 200, man_resp.text
    man = man_resp.json()
    assert man["project_id"] == p1.id
    assert man["default_studio"] == "architecture"
    assert [s["studio_id"] for s in man["studios"]] == ["architecture", "structural", "mepf", "civil"]
    assert len(man["dag_nodes"]) == 24
    assert len(man["dag_edges"]) == 29
    assert man["latest_revision_id"] is None

    for studio in ("architecture", "structural", "mepf", "civil"):
        r_sched = client.get(f"/api/projects/{p1.id}/studios/{studio}/schedules")
        assert r_sched.status_code == 200
        assert r_sched.json() == {"studio_id": studio, "schedules": []}

        r_views = client.get(f"/api/projects/{p1.id}/studios/{studio}/2d-views")
        assert r_views.status_code == 200
        assert r_views.json() == {"studio_id": studio, "views": []}

    assert client.get(f"/api/projects/{p1.id}/studios/civil/exports/landxml").status_code == 404

    # 2. Run all 4 studios sequentially and verify shared contracts + snapshot preservation
    run_prompts = {
        "architecture": ("IN", "3-storey 24m x 16m business office building in Pune"),
        "structural": ("US", "3-storey RCC building frame with mat foundation"),
        "mepf": ("IN", "Commercial office HVAC, plumbing, fire sprinkler and electrical SLD"),
        "civil": ("IN", "680m 4-lane highway corridor with drainage, bridge span and slope check"),
    }

    last_rev_id: int | None = None
    for studio, (jur, prompt) in run_prompts.items():
        resp = client.post(
            f"/api/projects/{p1.id}/studios/{studio}/run",
            json={"jurisdiction": jur, "prompt": prompt, "persist_revision": True},
        )
        assert resp.status_code == 200, f"{studio} run failed: {resp.text}"
        payload = StudioRunPayload.model_validate(resp.json())
        last_rev_id = payload.revision_id

        assert payload.studio_id == studio
        assert payload.project_id == p1.id
        assert payload.revision_id is not None
        assert payload.readiness_state != "PROFESSIONALLY_APPROVED"
        assert payload.bim_qa.get("passed") is True, f"{studio} BIM QA failed: {payload.bim_qa}"
        assert payload.independent_verification.passed is True, (
            f"{studio} independent verifier failed: {payload.independent_verification.blockers}"
        )
        assert len(payload.governance.audit_entries) >= 1
        assert len(payload.views_2d) >= 1
        assert len(payload.schedules) >= 1

        owner_text = " ".join(
            str(payload.owner_summary.get(k) or "")
            for k in ("title", "plain_english_overview", "dimensions_summary", "safety_status_plain", "signoff_notice")
        )
        assert lint_plain_english(owner_text).passed is True

    # Latest ModelRevision preserves ALL 4 studio snapshots with CDE WIP / S0
    assert last_rev_id is not None
    db_session.expire_all()
    latest_rev = db_session.get(ModelRevision, last_rev_id)
    assert latest_rev is not None
    meta = (latest_rev.document_json or {}).get("metadata") or {}
    assert meta.get("cde_state") == "WIP"
    assert meta.get("cde_suitability") == "S0"
    assert isinstance(meta.get("governance"), dict)
    assert len(meta["governance"].get("audit_entries") or []) >= 1
    assert meta["governance"].get("readiness_state") != "PROFESSIONALLY_APPROVED"
    assert set((meta.get("studios") or {}).keys()) == {"architecture", "structural", "mepf", "civil"}

    # 3. Post-run schedules, 2D views & LandXML 1.2 export
    for studio in ("architecture", "structural", "mepf", "civil"):
        r_sched = client.get(f"/api/projects/{p1.id}/studios/{studio}/schedules")
        assert r_sched.status_code == 200
        assert len(r_sched.json()["schedules"]) >= 1

        r_views = client.get(f"/api/projects/{p1.id}/studios/{studio}/2d-views")
        assert r_views.status_code == 200
        assert len(r_views.json()["views"]) >= 1

    xml_resp = client.get(f"/api/projects/{p1.id}/studios/civil/exports/landxml")
    assert xml_resp.status_code == 200, xml_resp.text
    assert "application/xml" in xml_resp.headers.get("content-type", "")
    root = ET.fromstring(xml_resp.text)
    assert root.tag.endswith("LandXML")

    # 4. Cross-discipline DAG propagation
    prop_resp = client.post(
        f"/api/projects/{p1.id}/studios/propagate",
        json={"trigger_node": "arch_spatial_program_and_massing", "recalculate": True},
    )
    assert prop_resp.status_code == 200, prop_resp.text
    prop = prop_resp.json()
    assert prop["trigger_studio"] == "architecture"
    assert set(prop["affected_studios"]) == {"architecture", "structural", "mepf"}
    assert "frame_topology_and_2nd_order_analysis" in prop["dirty_nodes"]
    assert "mepf_plenum_clearance_and_clashes" in prop["dirty_nodes"]
    assert "site_survey_and_terrain" not in prop["dirty_nodes"]
    # Fake no-op identity lambdas removed: only nodes executed by a real solver are reported as recalculated.
    assert prop["recalculated_nodes"] == []

    # Manifest now reflects dirty_dag_nodes and latest_revision_id
    man_after = client.get(f"/api/projects/{p1.id}/studios/manifest").json()
    assert man_after["latest_revision_id"] == last_rev_id
    assert man_after["dirty_dag_nodes"] == prop["dirty_nodes"]


# ---------------------------------------------------------------------------
# 2. Discipline Adapters, Plain-English Guard, 7 Tools & Assistant /turn
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key,expected_cls",
    [
        ("architecture", ArchitectureIntelligenceAdapter),
        ("structural", StructuralIntelligenceAdapter),
        ("mepf", MepfIntelligenceAdapter),
        ("civil", CivilInfraIntelligenceAdapter),
        ("steel", SteelIntelligenceAdapter),
    ],
)
def test_discipline_intelligence_registers_4_studios_and_preserves_steel(key: str, expected_cls: type):
    adapter = get_discipline_adapter(key)
    assert isinstance(adapter, DisciplineIntelligenceAdapter)
    assert isinstance(adapter, expected_cls)


@pytest.mark.parametrize("studio_id", ["architecture", "structural", "mepf", "civil"])
def test_all_4_studio_adapters_pass_plain_english_questions_and_owner_summary(studio_id: str):
    adapter = get_discipline_adapter(studio_id)
    basis = adapter.infer_design_basis("Design a facility in Pune", {"city": "Pune"}, [])
    questions = adapter.detect_missing_decisions(basis, [])
    assert len(questions) >= 1
    for q in questions:
        q_txt = f"{q.question} {q.why_it_matters} {' '.join(q.options)}"
        assert lint_plain_english(q_txt).passed is True

    res = run_studio_pipeline(studio_id=studio_id, prompt=f"Design {studio_id} model in Pune", jurisdiction="IN")  # type: ignore[arg-type]
    owner = res["owner_summary"]
    owner_txt = " ".join(
        [
            owner.title,
            owner.plain_english_overview,
            owner.dimensions_summary,
            owner.safety_status_plain,
            owner.signoff_notice,
        ]
    )
    assert lint_plain_english(owner_txt).passed is True
    assert res["governance"].readiness_state != "PROFESSIONALLY_APPROVED"


def test_7_studio_tools_strict_schemas_and_execution(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    p1, _p2 = _seed_users_and_projects(db_session)

    expected_tools = {
        "design_architecture_studio",
        "design_structural_studio",
        "design_mepf_studio",
        "design_civil_infra_studio",
        "switch_active_studio",
        "propagate_cross_discipline_changes",
        "generate_studio_2d_sheet",
    }
    assert expected_tools.issubset(set(site_tools.REGISTRY.keys()))

    # Autonomous agent phase allowlists
    assert {
        "design_architecture_studio",
        "design_structural_studio",
        "design_mepf_studio",
        "design_civil_infra_studio",
        "propagate_cross_discipline_changes",
    }.issubset(autonomous_agent._EXECUTE_TOOLS)
    assert {"switch_active_studio", "generate_studio_2d_sheet"}.issubset(autonomous_agent._PLAN_TOOLS)

    # Strict schema checks (extra="forbid", constraints) & non-finite float rejection in execution
    for tool_name in expected_tools:
        schema_cls = site_tools.REGISTRY[tool_name][0]
        with pytest.raises(ValidationError):
            schema_cls(unexpected_extra_field=123)
    with pytest.raises(ValidationError):
        site_tools.REGISTRY["design_architecture_studio"][0](project_id=0)
    with pytest.raises(ValidationError):
        site_tools.REGISTRY["design_architecture_studio"][0](jurisdiction="MARS")

    req = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Switch to MEPF studio and generate SLD",
        page=f"/projects/{p1.id}/workspace",
        project_id=p1.id,
        active_studio="mepf",
    )

    # Forged LLM capacity/UR/approval rejected by solver guard
    with pytest.raises((SolverIsolationError, ValueError)):
        site_tools.execute(
            "design_structural_studio",
            {"project_id": p1.id, "prompt": "Design frame", "ur_max": 0.45, "readiness_state": "PROFESSIONALLY_APPROVED"},
            db_session,
            1,
            req,
        )

    # Non-finite float parameter rejected deterministically
    with pytest.raises((ValidationError, ValueError)):
        site_tools.execute(
            "design_architecture_studio",
            {"project_id": p1.id, "prompt": "test", "parameters": {"building_width_m": math.nan}},
            db_session,
            1,
            req,
        )

    # switch_active_studio MUST return kind="studio_switch" (NOT "workspace_action")
    sw = site_tools.execute(
        "switch_active_studio",
        {"project_id": p1.id, "studio_id": "civil", "viewport_mode": "cesium"},
        db_session,
        1,
        req,
    )
    assert sw["kind"] == "studio_switch"
    assert sw["studio_id"] == "civil"
    assert sw["viewport_mode"] == "cesium"
    assert sw["saved"] is False

    # design_architecture_studio stages a DraftGateway proposal and returns dual_audience_report
    arch_out = site_tools.execute(
        "design_architecture_studio",
        {"project_id": p1.id, "prompt": "3-storey 24m x 16m office in Pune", "jurisdiction": "IN"},
        db_session,
        1,
        req,
    )
    assert arch_out["kind"] == "dual_audience_report"
    assert arch_out["studio_id"] == "architecture"
    assert arch_out["saved"] is False
    assert arch_out["requiresApproval"] is True
    assert str(arch_out.get("draftId") or "").startswith("drft-")
    assert bool(arch_out.get("packageHash"))
    assert arch_out["qaGate"]["passed"] is True
    assert db_session.query(ModelRevision).filter(ModelRevision.project_id == p1.id).count() == 0

    from app.services.assistant.draft_service import AssistantDraftService

    accepted_arch = AssistantDraftService().accept_draft(
        db_session,
        1,
        arch_out["draftId"],
        client_request_id=f"accept-{uuid4().hex[:12]}",
        target="project_head",
        expected_package_hash=arch_out["packageHash"],
        include_execution_result=True,
    )
    assert accepted_arch.get("modelRevisionId") is not None
    assert db_session.get(ModelRevision, accepted_arch["modelRevisionId"]) is not None
    assert db_session.query(ModelRevision).filter(ModelRevision.project_id == p1.id).count() >= 1

    # generate_studio_2d_sheet returns kind="studio_2d_sheet"
    sheet_out = site_tools.execute(
        "generate_studio_2d_sheet",
        {"project_id": p1.id, "studio_id": "architecture", "view_kind": "plan"},
        db_session,
        1,
        req,
    )
    assert sheet_out["kind"] == "studio_2d_sheet"
    assert sheet_out["studio_id"] == "architecture"
    assert "view" in sheet_out and sheet_out["view"]["kind"] == "plan"

    # propagate_cross_discipline_changes returns kind="cross_discipline_propagation"
    prop_out = site_tools.execute(
        "propagate_cross_discipline_changes",
        {"project_id": p1.id, "trigger_node": "arch_spatial_program_and_massing", "recalculate": True},
        db_session,
        1,
        req,
    )
    assert prop_out["kind"] == "cross_discipline_propagation"
    assert set(prop_out["affected_studios"]) == {"architecture", "structural", "mepf"}


def test_assistant_turn_context_pruning_prompts_and_mocked_studio_turn(client, db_session, tmp_path, monkeypatch):
    p1, _p2 = _seed_users_and_projects(db_session)

    # SYSTEM prompt contains Unified 4-Studio Routing Protocol
    assert "Unified 4-Studio Routing Protocol" in prompts.SYSTEM
    assert "design_architecture_studio" in prompts.SYSTEM
    assert "design_civil_infra_studio" in prompts.SYSTEM

    # Context / Turn strict schema with active_studio
    ctx = assistant_route.Context(page="/dashboard", active_studio="structural")
    assert ctx.active_studio == "structural"
    with pytest.raises(ValidationError):
        assistant_route.Context(page="/dashboard", active_studio="invalid_studio")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        assistant_route.Context(page="/dashboard", extra_field="forbidden")  # type: ignore[call-arg]

    # turn_tools retains studio tools when active_studio or studio intent is present
    t_studio = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Run HVAC cooling load and electrical SLD",
        page=f"/projects/{p1.id}/workspace",
        project_id=p1.id,
        active_studio="mepf",
    )
    tool_names = {t["function"]["name"] for t in assistant_route.turn_tools(t_studio)}
    assert {"design_mepf_studio", "switch_active_studio", "generate_studio_2d_sheet"}.issubset(tool_names)

    # Read-only view query includes switch_active_studio & generate_studio_2d_sheet
    t_read_sheet = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Show the studio 2D plan sheet",
        page=f"/projects/{p1.id}/workspace",
        project_id=p1.id,
    )
    read_names = {t["function"]["name"] for t in assistant_route.turn_tools(t_read_sheet)}
    assert {"switch_active_studio", "generate_studio_2d_sheet"}.issubset(read_names)

    # Mocked POST /api/assistant/turn executing switch_active_studio
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "assistant_hist.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def fake_catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(assistant_route.gemini, "available_assistant_models", fake_catalogue)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))

    async def mock_stream(messages, model, tools):
        has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
        if tools and not has_tool_result:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Switching to Architecture Studio.",
                    "tool_calls": [
                        {
                            "id": "call-sw-1",
                            "type": "function",
                            "function": {
                                "name": "switch_active_studio",
                                "arguments": json.dumps({"project_id": p1.id, "studio_id": "architecture", "viewport_mode": "split_2d_3d"}),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 10, "completion_tokens": 8},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Switched to Architecture Studio split 2D/3D view."},
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }

    monkeypatch.setattr(site_provider, "stream", mock_stream)

    turn_resp = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "Switch to Architecture Studio in split 2D/3D mode",
            "page": f"/projects/{p1.id}/workspace",
            "project_id": p1.id,
            "active_studio": "structural",
        },
    )
    assert turn_resp.status_code == 200, turn_resp.text
    events = [json.loads(line[6:]) for line in turn_resp.text.split("\n\n") if line.startswith("data: ")]
    tool_results = [ev for ev in events if ev.get("type") == "tool_result"]
    assert len(tool_results) == 1
    assert tool_results[0]["ok"] is True
    assert tool_results[0]["result"]["kind"] == "studio_switch"
    assert tool_results[0]["result"]["studio_id"] == "architecture"
    assert events[-1]["task"]["status"] == "SUCCEEDED"


def test_studio_review_proposal_and_approve_proposal_e2e(client, db_session, tmp_path, monkeypatch):
    p1, _p2 = _seed_users_and_projects(db_session)

    # 1. Direct dispatch_model_tool / proposal() for REVIEW_REQUIRED studio tool
    req = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Design a 3-storey 24m x 16m office building in Pune",
        page=f"/projects/{p1.id}/workspace",
        project_id=p1.id,
        revision_id=None,
        dirty=True,
        active_studio="architecture",
    )
    prop = site_tools.dispatch_model_tool(
        "design_architecture_studio",
        {"project_id": p1.id, "prompt": "3-storey 24m x 16m office in Pune", "jurisdiction": "IN"},
        db_session,
        1,
        req,
    )
    assert prop["kind"] == "review_proposal"
    assert prop["requiresApproval"] is True
    assert prop["studio_id"] == "architecture"
    assert prop["qaGate"]["passed"] is True
    assert prop["saved"] is False
    assert isinstance(prop.get("proposalId"), str) and len(prop["proposalId"]) == 64

    # 2. Mocked /api/assistant/turn -> review_proposal -> POST /api/assistant/approve-proposal
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "approve_hist.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def fake_catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(assistant_route.gemini, "available_assistant_models", fake_catalogue)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))

    async def mock_arch_turn(messages, model, tools):
        has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
        if tools and not has_tool_result:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Prepared Architecture Studio proposal for review.",
                    "tool_calls": [
                        {
                            "id": "call-arch-prop-1",
                            "type": "function",
                            "function": {
                                "name": "design_architecture_studio",
                                "arguments": json.dumps(
                                    {
                                        "project_id": p1.id,
                                        "prompt": "3-storey 24m x 16m office in Pune",
                                        "jurisdiction": "IN",
                                    }
                                ),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 10, "completion_tokens": 8},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Review and approve the Architecture Studio card below."},
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }

    monkeypatch.setattr(site_provider, "stream", mock_arch_turn)

    task_id = str(uuid4())
    turn_resp = client.post(
        "/api/assistant/turn",
        json={
            "request_id": task_id,
            "message": "Design a 3-storey 24m x 16m office building in Pune",
            "page": f"/projects/{p1.id}/workspace",
            "project_id": p1.id,
            "revision_id": None,
            "dirty": True,
            "active_studio": "architecture",
        },
    )
    assert turn_resp.status_code == 200, turn_resp.text
    events = [json.loads(line[6:]) for line in turn_resp.text.split("\n\n") if line.startswith("data: ")]
    tool_results = [ev for ev in events if ev.get("type") == "tool_result"]
    assert len(tool_results) == 1
    assert tool_results[0]["ok"] is True
    prop_res = tool_results[0]["result"]
    assert prop_res["kind"] == "review_proposal"
    proposal_id = prop_res["proposalId"]

    approve_resp = client.post(
        "/api/assistant/approve-proposal",
        json={
            "page": f"/projects/{p1.id}/workspace",
            "project_id": p1.id,
            "revision_id": None,
            "dirty": True,
            "active_studio": "architecture",
            "task_id": task_id,
            "proposal_id": proposal_id,
            "approve": True,
        },
    )
    assert approve_resp.status_code == 200, approve_resp.text
    approved = approve_resp.json()
    assert approved["kind"] == "dual_audience_report"
    assert approved["studio_id"] == "architecture"
    assert approved["saved"] is True
    assert approved["revisionId"] is not None

    db_session.expire_all()
    saved_rev = db_session.get(ModelRevision, approved["revisionId"])
    assert saved_rev is not None
    saved_meta = (saved_rev.document_json or {}).get("metadata") or {}
    assert isinstance(saved_meta.get("governance"), dict)
    assert "architecture" in (saved_meta.get("studios") or {})


def test_studios_api_warehouse_9m_arch_scenario_id_and_dag_propagation(client, db_session):
    p1, _p2 = _seed_users_and_projects(db_session)

    # 1. Architecture 40m x 25m x 9m industrial warehouse passes cleanly (no HTTP 500)
    arch_resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={
            "jurisdiction": "IN",
            "prompt": "40m x 25m x 9m industrial warehouse",
            "parameters": {
                "floors": 1,
                "floor_height_m": 9.0,
                "footprint_width_m": 40.0,
                "footprint_depth_m": 25.0,
                "wwr": 0.35,
                "occupancy": "industrial",
            },
            "persist_revision": True,
        },
    )
    assert arch_resp.status_code == 200, arch_resp.text
    arch_payload = StudioRunPayload.model_validate(arch_resp.json())
    assert arch_payload.scenario_id is not None
    assert arch_payload.revision_id is not None
    assert arch_payload.revision_number == 1

    # 2. Structural run targeting the same scenario_id appends revision 2 and inherits snapshots
    struct_resp = client.post(
        f"/api/projects/{p1.id}/studios/structural/run",
        json={
            "jurisdiction": "IN",
            "prompt": "25m span x 40m PEB steel warehouse",
            "parameters": {"span_m": 25.0, "length_m": 40.0, "eave_height_m": 9.0},
            "persist_revision": True,
            "scenario_id": arch_payload.scenario_id,
        },
    )
    assert struct_resp.status_code == 200, struct_resp.text
    struct_payload = StudioRunPayload.model_validate(struct_resp.json())
    assert struct_payload.scenario_id == arch_payload.scenario_id
    assert struct_payload.revision_number == 2

    # 3. Re-running upstream Architecture marks downstream Structural DAG nodes dirty automatically
    arch_rerun = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={
            "jurisdiction": "IN",
            "parameters": {"floors": 1, "floor_height_m": 10.0, "footprint_width_m": 40.0, "footprint_depth_m": 25.0},
            "persist_revision": True,
            "scenario_id": arch_payload.scenario_id,
        },
    )
    assert arch_rerun.status_code == 200, arch_rerun.text
    arch_rerun_payload = StudioRunPayload.model_validate(arch_rerun.json())
    assert "frame_topology_and_2nd_order_analysis" in arch_rerun_payload.dirty_dag_nodes

    # 4. Invalid physical dimensions return clean 422 instead of 500
    bad_resp = client.post(
        f"/api/projects/{p1.id}/studios/architecture/run",
        json={"jurisdiction": "IN", "parameters": {"floor_height_m": -5.0}},
    )
    assert bad_resp.status_code == 422


def test_steel_proposal_approve_succeeds_across_different_timestamps(client, db_session, monkeypatch):
    p1, _p2 = _seed_users_and_projects(db_session)

    async def mock_steel_turn(messages, model, tools=None, reasoning_effort="medium"):
        if tools:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-steel-1",
                            "type": "function",
                            "function": {
                                "name": "design_steel_structure",
                                "arguments": json.dumps(
                                    {
                                        "project_id": p1.id,
                                        "prompt": "40m x 25m x 9m steel PEB warehouse",
                                        "width_m": 25.0,
                                        "depth_m": 40.0,
                                        "eave_height_m": 9.0,
                                        "ask_clarification_if_needed": False,
                                    }
                                ),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 10, "completion_tokens": 8},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Review and approve the PEB steel warehouse."},
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }

    monkeypatch.setattr(site_provider, "stream", mock_steel_turn)

    task_id = str(uuid4())
    turn_resp = client.post(
        "/api/assistant/turn",
        json={
            "request_id": task_id,
            "message": "Design a 40m x 25m x 9m steel PEB warehouse",
            "page": f"/projects/{p1.id}/workspace",
            "project_id": p1.id,
            "revision_id": None,
            "dirty": True,
            "active_studio": "structural",
        },
    )
    assert turn_resp.status_code == 200, turn_resp.text
    events = [json.loads(line[6:]) for line in turn_resp.text.split("\n\n") if line.startswith("data: ")]
    prop_ev = next(ev for ev in events if ev.get("type") == "tool_result" and ev.get("ok"))
    proposal_id = prop_ev["result"]["proposalId"]

    approve_resp = client.post(
        "/api/assistant/approve-proposal",
        json={
            "page": f"/projects/{p1.id}/workspace",
            "project_id": p1.id,
            "revision_id": None,
            "dirty": True,
            "active_studio": "structural",
            "task_id": task_id,
            "proposal_id": proposal_id,
            "approve": True,
        },
    )
    assert approve_resp.status_code == 200, approve_resp.text
    approved = approve_resp.json()
    assert approved["kind"] == "dual_audience_steel_report"
    assert approved["saved"] is True
    assert approved["revisionId"] is not None
