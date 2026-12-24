"""Deterministic tests for the 6-phase Autonomous Multi-Step & Self-Fix Engineering Agent."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import site_assistant as route
from app.core.config import settings
from app.core.security import get_current_user_id
from app.db.models import AuditLog, DesignScenario, ModelRevision, Project
from app.db.session import get_db
from app.services.assistant import site_provider, site_tools
from app.services.assistant.auto_verify import ValidationFinding, findings_from_tool_result
from app.services.assistant.autonomous_agent import AutonomousAgentController
from app.services.design.catalog_identity import ensure_component_identity
from test_engineering_guidance import prepare
from test_site_workspace import site_db


@pytest.fixture
def autonomous_client(site_db, tmp_path, monkeypatch):
    prepare(site_db)
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "history.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 5.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 2_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_db] = lambda: site_db
    app.dependency_overrides[get_current_user_id] = lambda: 1

    async def catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(route.gemini, "available_assistant_models", catalogue)

    def network_forbidden(*a, **k):
        raise AssertionError("Unmocked network forbidden")

    monkeypatch.setattr(httpx, "AsyncClient", network_forbidden)
    with TestClient(app) as client:
        yield client, site_db, monkeypatch, app


def _frames(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.split("\n\n") if line.startswith("data: ")]


def _turn_payload(**changes) -> dict:
    return {
        "request_id": str(uuid4()),
        "message": "Create a project, build an RCC building, validate BIM QA/MEPF/4D/IDS, and self-fix any defects.",
        "page": "/projects/1/workspace",
        "project_id": 1,
        "revision_id": 1,
        "selected_ids": [],
        "dirty": False,
        "autonomous_mode": True,
        "max_self_fix_iterations": 4,
        **changes,
    }


def _defective_bim_document(project_id: int, scenario_id: int) -> dict:
    """Create a realistic EditableModelDocument with injected cover, 4D, MEPF, and IDS defects."""
    beam = ensure_component_identity({
        "id": "beam-1",
        "name": "TBD",  # Defect: banned IDS placeholder name + material grade TBD
        "category": "beams",
        "material_family": "concrete",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [6.0, 0.4, 0.6]},
        "transform": {"position": [0.0, 0.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M35 Concrete", "color": "#94a3b8"},
        "universal": {
            "identity": {"component_id": "beam-1", "catalog_id": "str_rcc_beam", "family": "beams", "variant": "300x600", "revision": 1},
            "geometry": {"profile": "rcc_beam", "length_mm": 6000.0, "width_mm": 400.0, "height_mm": 600.0},
            "material": {"material_id": "conc-m35", "family": "concrete", "grade": "TBD", "density_kg_m3": 2500.0},
            "bim": {"ifc_entity": "IfcBeam", "requested_lod": 350, "achieved_lod": 350},
        },
    })
    footing = ensure_component_identity({
        "id": "footing-1",
        "name": "Pad Footing",
        "category": "footings",
        "material_family": "concrete",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [2.0, 2.0, 0.6]},
        "transform": {"position": [0.0, 0.0, 0.3], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M35 Concrete", "color": "#94a3b8"},
        "universal": {
            "identity": {"component_id": "footing-1", "catalog_id": "str_rcc_footing", "family": "footings", "variant": "2000x2000", "revision": 1},
            "geometry": {"profile": "structural_footing", "length_mm": 2000.0, "width_mm": 2000.0, "height_mm": 600.0},
            "material": {"material_id": "conc-m35", "family": "concrete", "grade": "M35", "density_kg_m3": 2500.0},
            "bim": {"ifc_entity": "IfcFooting", "requested_lod": 300, "achieved_lod": 300},
        },
    })
    col = ensure_component_identity({
        "id": "col-1",
        "name": "Primary Column",
        "category": "columns",
        "material_family": "concrete",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.5, 0.5, 2.4]},
        "transform": {"position": [0.0, 0.0, 1.8], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M35 Concrete", "color": "#94a3b8"},
        "universal": {
            "identity": {"component_id": "col-1", "catalog_id": "str_rcc_column", "family": "columns", "variant": "500x500", "revision": 1},
            "geometry": {"profile": "rcc_column", "length_mm": 2400.0, "width_mm": 500.0, "height_mm": 500.0},
            "material": {"material_id": "conc-m35", "family": "concrete", "grade": "M35", "density_kg_m3": 2500.0},
            "bim": {"ifc_entity": "IfcColumn", "requested_lod": 350, "achieved_lod": 350},
        },
    })
    rebar = ensure_component_identity({
        "id": "rebar-1",
        "name": "Beam Bottom Bar",
        "category": "rebar_cages",
        "material_family": "rebar",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [5.8, 0.02, 0.02]},
        "transform": {"position": [0.0, 0.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Fe500D", "color": "#a85432"},
        "universal": {
            "identity": {"component_id": "rebar-1", "catalog_id": "det_rebar_main", "family": "rebar", "variant": "T16", "revision": 1},
            "geometry": {
                "profile": "rebar_bar",
                "diameter_mm": 16.0,
                "cover_m": 0.012,  # Defect: 12mm < 30/40mm minimum
                "centerline_m": [[-2.95, 0.0, -0.285], [2.95, 0.0, -0.285]],
            },
            "connections": {"host_component_id": "beam-1"},
            "material": {"material_id": "rebar-fe500d", "family": "rebar", "grade": "Fe500D", "density_kg_m3": 7850.0},
            "bim": {"ifc_entity": "IfcReinforcingBar", "requested_lod": 350, "achieved_lod": 350},
        },
    })
    shoring = ensure_component_identity({
        "id": "shoring-1",
        "name": "Temporary Formwork Shoring",
        "category": "temporary_shoring",
        "material_family": "steel",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.3, 0.3, 2.4]},
        "transform": {"position": [1.5, 0.0, 1.8], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Structural Steel", "color": "#64748b"},
        "universal": {
            "identity": {"component_id": "shoring-1", "catalog_id": "tmp_shoring_prop", "family": "temp_works", "variant": "std", "revision": 1},
            "geometry": {"profile": "shs_tube", "length_mm": 2400.0, "width_mm": 300.0, "height_mm": 300.0, "wall_thickness_mm": 12.0},
            "material": {"material_id": "steel-e250", "family": "steel", "grade": "E250", "density_kg_m3": 7850.0},
            "bim": {"ifc_entity": "IfcBuildingElementProxy", "requested_lod": 300, "achieved_lod": 300},
            "construction": {
                "is_temporary": True,
                # Defect: missing install_day / duration_days / removal_day
                "install_day": None,
                "duration_days": None,
                "removal_day": None,
            },
        },
    })
    mep_pipe = ensure_component_identity({
        "id": "pipe-1",
        "name": "Sanitary Drain Line",
        "category": "mep_piping",
        "material_family": "steel",
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [3.0, 0.15, 0.15]},
        "transform": {"position": [3.5, 1.5, 2.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "PVC/Steel Pipe", "color": "#0ea5e9"},
        "universal": {
            "identity": {"component_id": "pipe-1", "catalog_id": "mep_pipe_sanitary", "family": "mep", "variant": "DN150", "revision": 1},
            "geometry": {
                "profile": "mep_pipe",
                "system_id": "PLUMB-SAN",
                "route_slope_pct": 0.1,  # Defect: < 0.5%
                "ports": [{"name": "inlet", "connected_to": None}],  # Defect: disconnected port
            },
            "material": {"material_id": "pvc-sdr35", "family": "steel", "grade": "UPVC", "density_kg_m3": 1400.0},
            "bim": {"ifc_entity": "IfcPipeSegment", "requested_lod": 350, "achieved_lod": 350},
        },
    })
    return {
        "schema_version": 1,
        "project_id": project_id,
        "scenario_id": scenario_id,
        "project_type": "building",
        "units": "metric",
        "components": [footing, col, beam, rebar, shoring, mep_pipe],
        "metadata": {
            "cde_state": "WIP",
            "cde_suitability": "B1",  # Defect: deprecated B1 code
        },
    }


def test_forbidden_consequential_tools_absent_and_new_tools_registered():
    for forbidden in ("save", "run_analysis", "export", "write_file", "approve", "delete"):
        assert forbidden not in site_tools.REGISTRY
    for expected in (
        "create_project",
        "run_bim_qa_gate",
        "validate_ifc_ids",
        "audit_bim_coordination",
        "evaluate_cde_status",
        "set_viewport_resolution",
        "apply_autonomous_self_fix",
    ):
        assert expected in site_tools.REGISTRY


def test_autonomous_multistep_plan_create_execute_validate_selffix_complete(autonomous_client):
    from app.services.assistant.draft_service import AssistantDraftService

    client, db, monkeypatch, _app = autonomous_client
    call_round = {"n": 0}
    created_pid = {"id": None}
    draft_svc = AssistantDraftService()

    async def scripted_gemini(messages, model, tools, **kwargs):
        idx = call_round["n"]
        call_round["n"] += 1

        if idx == 0:
            # Round 0: PLAN + PROJECT_SETUP (create_project stages DraftGateway draft)
            assert tools, "Tools must be enabled during PLAN"
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Planning and creating project.",
                    "tool_calls": [
                        {
                            "id": "call_create_proj",
                            "type": "function",
                            "function": {
                                "name": "create_project",
                                "arguments": json.dumps({
                                    "name": "Autonomous Tower A",
                                    "project_type": "building",
                                    "center_lat": 28.6139,
                                    "center_lng": 77.2090,
                                    "code_profile_id": "IN_IS456_2000_IS13920_2016",
                                }),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 20, "completion_tokens": 12},
            }
            return

        if idx == 1:
            # Round 1: Verify create_project staged without direct DB write, accept draft, then EXECUTE (generate_3d_model)
            last_tool = json.loads(messages[-1]["content"])
            assert "result" in last_tool, f"create_project failed: {last_tool}"
            create_res = last_tool["result"]
            assert create_res["saved"] is False
            assert create_res["draftId"].startswith("drft-")
            assert db.query(Project).filter_by(name="Autonomous Tower A").first() is None

            accepted_proj = draft_svc.accept_draft(
                db,
                1,
                create_res["draftId"],
                client_request_id="auto-wf-accept-create",
                expected_package_hash=create_res["packageHash"],
            )
            pid = accepted_proj["projectId"]
            created_pid["id"] = pid
            assert tools, "Tools must remain active after create_project"
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Building initial WIP 3D model via DraftGateway.",
                    "tool_calls": [
                        {
                            "id": "call_gen_3d",
                            "type": "function",
                            "function": {
                                "name": "generate_3d_model",
                                "arguments": json.dumps({
                                    "project_id": pid,
                                    "structure_type": "building",
                                    "floors": 3,
                                    "building_width_m": 18.0,
                                    "building_depth_m": 14.0,
                                    "prompt_notes": "3-story RCC office building",
                                }),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 25, "completion_tokens": 15},
            }
            return

        if idx == 2:
            # Verify generate_3d_model staged without direct ModelRevision write, accept draft, then inject multi-domain defects
            pid = created_pid["id"]
            last_tool = json.loads(messages[-1]["content"])
            gen_res = last_tool["result"]
            assert gen_res["saved"] is False
            assert gen_res["draftId"].startswith("drft-")
            assert db.query(ModelRevision).filter_by(project_id=pid).count() == 0

            draft_svc.accept_draft(
                db,
                1,
                gen_res["draftId"],
                client_request_id="auto-wf-accept-gen3d",
                expected_package_hash=gen_res["packageHash"],
            )
            rev = db.query(ModelRevision).filter_by(project_id=pid).order_by(ModelRevision.id.desc()).first()
            assert rev is not None
            rev.document_json = _defective_bim_document(pid, rev.design_scenario_id)
            db.commit()

            assert tools, "Tools MUST NOT be cut off by summarize after generate_3d_model in autonomous_mode"
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Running BIM QA Gate, coordination, IDS 1.0, and CDE status checks.",
                    "tool_calls": [
                        {"id": "v1", "type": "function", "function": {"name": "run_bim_qa_gate", "arguments": json.dumps({"project_id": pid, "check_4d": True})}},
                        {"id": "v2", "type": "function", "function": {"name": "audit_bim_coordination", "arguments": json.dumps({"project_id": pid})}},
                        {"id": "v3", "type": "function", "function": {"name": "validate_ifc_ids", "arguments": json.dumps({"project_id": pid})}},
                        {"id": "v4", "type": "function", "function": {"name": "evaluate_cde_status", "arguments": json.dumps({"project_id": pid, "target_state": "Shared", "suitability_code": "B1"})}},
                    ],
                },
                "usage": {"prompt_tokens": 30, "completion_tokens": 18},
            }
            return

        if idx == 3:
            # Round 3: SELF_FIX using apply_autonomous_self_fix
            pid = created_pid["id"]
            assert tools, "Tools must remain active after VALIDATE detects repairable findings"
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Applying autonomous self-fix for cover, 4D schedule, MEPF ports/slope, IDS properties, and CDE suitability.",
                    "tool_calls": [
                        {
                            "id": "fix_1",
                            "type": "function",
                            "function": {
                                "name": "apply_autonomous_self_fix",
                                "arguments": json.dumps({
                                    "project_id": pid,
                                    "target_codes": [
                                        "REBAR_COVER_FAIL",
                                        "TEMP_WORKS_INVALID_INSTALL_DAY",
                                        "TEMP_WORKS_INVALID_REMOVAL_DAY",
                                        "MEPF_DISCONNECTED_PORT",
                                        "MEPF_SLOPE_BELOW_MIN",
                                        "IDS_S02_FAIL",
                                        "CDE_DEPRECATED_SUITABILITY",
                                    ],
                                    "fix_summary": "Repair rebar cover, 4D shoring dates, MEPF ports/slope, IDS material grade, and CDE suitability.",
                                    "attempt": 1,
                                }),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 35, "completion_tokens": 18},
            }
            return

        if idx == 4:
            # Round 4: Accept staged self-fix draft, then Re-VALIDATE
            pid = created_pid["id"]
            last_tool = json.loads(messages[-1]["content"])
            fix_res = last_tool["result"]
            assert fix_res["saved"] is False
            assert fix_res["draftId"].startswith("drft-")
            draft_svc.accept_draft(
                db,
                1,
                fix_res["draftId"],
                client_request_id="auto-wf-accept-selffix",
                expected_package_hash=fix_res["packageHash"],
            )
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Re-validating updated WIP ModelRevision.",
                    "tool_calls": [
                        {"id": "rv1", "type": "function", "function": {"name": "run_bim_qa_gate", "arguments": json.dumps({"project_id": pid, "check_4d": True})}},
                        {"id": "rv2", "type": "function", "function": {"name": "audit_bim_coordination", "arguments": json.dumps({"project_id": pid})}},
                        {"id": "rv3", "type": "function", "function": {"name": "validate_ifc_ids", "arguments": json.dumps({"project_id": pid})}},
                    ],
                },
                "usage": {"prompt_tokens": 30, "completion_tokens": 15},
            }
            return

        # Round 5: COMPLETE
        yield {"type": "delta", "text": "Autonomous engineering workflow completed and all detected defects were resolved."}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Autonomous engineering workflow completed and all detected defects were resolved."},
            "usage": {"prompt_tokens": 20, "completion_tokens": 15},
        }

    monkeypatch.setattr(site_provider, "stream", scripted_gemini)

    resp = client.post(
        "/api/assistant/turn",
        json=_turn_payload(project_id=None, revision_id=None),
    )
    assert resp.status_code == 200
    events = _frames(resp)

    phases = [e["phase"] for e in events if e.get("type") == "agent_phase"]
    assert phases[0] == "plan"
    assert "project_setup" in phases
    assert "execute" in phases
    assert "validate" in phases
    assert "self_fix" in phases
    assert phases[-1] == "complete"

    staged_evs = [e for e in events if e.get("type") == "draft_staged"]
    assert [e["tool"] for e in staged_evs] == ["create_project", "generate_3d_model", "apply_autonomous_self_fix"]
    create_tool_ev = next(e for e in events if e.get("type") == "tool_result" and e.get("name") == "create_project")
    assert create_tool_ev["result"]["code_profile"] == "IN_IS456_2000_IS13920_2016"

    findings_ev = [e for e in events if e.get("type") == "validation_finding"]
    finding_codes = {e["code"] for e in findings_ev}
    assert "REBAR_COVER_FAIL" in finding_codes
    assert any(
        c in finding_codes
        for c in ("TEMP_WORKS_INVALID_INSTALL_DAY", "TEMP_WORKS_INVALID_REMOVAL_DAY", "4D_MISSING_SCHEDULE_FIELDS")
    )
    assert "MEPF_DISCONNECTED_PORT" in finding_codes
    assert any(c.startswith("IDS_") for c in finding_codes)
    assert "CDE_DEPRECATED_SUITABILITY" in finding_codes

    sf_events = [e for e in events if e.get("type") == "self_fix_attempt"]
    assert len(sf_events) == 1
    assert sf_events[0]["attempt"] == 1
    assert sf_events[0]["resolved"] is True
    assert sf_events[0]["after_failures"] == []

    final_task = events[-1]["task"]
    assert final_task["status"] == "SUCCEEDED"
    auto_state = final_task["autonomousState"]
    assert auto_state["completed"] is True
    assert auto_state["verified_pass"] is True
    assert auto_state["escalated"] is False
    assert auto_state["stagnated"] is False

    # Verify AuditLog recorded DraftGateway staging & acceptance for the autonomous workflow
    audit_actions = {
        row.action
        for row in db.query(AuditLog).filter_by(project_id=created_pid["id"]).all()
    }
    assert "assistant.draft_accepted" in audit_actions


def test_stagnation_and_max_retry_cap_escalate_without_fabricating_pass(autonomous_client):
    client, db, monkeypatch, _app = autonomous_client

    # Seed a structurally valid document that ONLY lacks verified geotechnical evidence (unfixable blocker)
    rev = db.get(ModelRevision, 1)
    doc = _defective_bim_document(1, 1)
    doc["components"] = doc["components"][:3]  # footing, col, beam (valid connected load path)
    doc["components"][2]["universal"]["material"]["grade"] = "M35"
    doc["metadata"] = {"cde_state": "WIP", "cde_suitability": "S0", "soil_bearing_source": "ASSUMED_GEOTECH_DEFAULT"}
    rev.document_json = doc
    db.commit()

    round_num = {"n": 0}

    async def scripted_stagnating_gemini(messages, model, tools, **kwargs):
        idx = round_num["n"]
        round_num["n"] += 1
        if idx == 0:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Validating with strict verified evidence required.",
                    "tool_calls": [
                        {
                            "id": "qa_1",
                            "type": "function",
                            "function": {
                                "name": "run_bim_qa_gate",
                                "arguments": json.dumps({"project_id": 1, "require_verified_evidence": True}),
                            },
                        }
                    ],
                },
                "usage": None,
            }
            return
        # Expect tools to be cleared because EVIDENCE_UNVERIFIED is non-repairable -> escalated!
        assert tools == [], "Escalated unfixable blocker must clear tools immediately"
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Escalating unverified geotechnical evidence blocker to engineer."},
            "usage": None,
        }

    monkeypatch.setattr(site_provider, "stream", scripted_stagnating_gemini)

    resp = client.post("/api/assistant/turn", json=_turn_payload())
    assert resp.status_code == 200
    events = _frames(resp)
    final_task = events[-1]["task"]
    assert final_task["status"] == "SUCCEEDED"
    assert final_task["autonomousState"]["escalated"] is True
    assert final_task["autonomousState"]["verified_pass"] is False
    assert "Escalated Blocker" in final_task["reply"]


def test_state_machine_stagnation_and_retry_cap_unit():
    ctrl = AutonomousAgentController(prompt="Fix bridge", project_id=1, revision_id=1, max_self_fix_iterations=2)
    f_cover = ValidationFinding(
        code="REBAR_COVER_FAIL",
        gate="rebar_validation",
        severity="critical",
        message="Cover 12mm < 40mm",
        element_ids=["rebar-1"],
        repairable=True,
    )
    has_fail, esc, _ = ctrl.record_validation([f_cover], revision_id=1)
    assert has_fail and not esc

    # Self-fix attempt 1 applies a change, but next validation returns identical failure signature -> stagnation!
    ctrl.record_self_fix({
        "revisionId": 2,
        "before_failures": ["REBAR_COVER_FAIL"],
        "after_failures": ["REBAR_COVER_FAIL"],
        "changes": [{"component_id": "rebar-1", "field": "cover_m"}],
        "resolved": False,
    })
    has_fail2, esc2, reason2 = ctrl.record_validation([f_cover], revision_id=2)
    assert has_fail2 and esc2
    assert ctrl.state.stagnated is True
    assert ctrl.state.verified_pass is False
    assert "Stagnation detected" in (reason2 or "")
    assert ctrl.should_finalize() is True

    # Test max retry cap (=2) when distinct failure signatures appear
    ctrl2 = AutonomousAgentController(prompt="Fix building", project_id=1, revision_id=1, max_self_fix_iterations=2)
    f1 = ValidationFinding(code="REBAR_COVER_FAIL", gate="rebar", severity="critical", message="f1", repairable=True)
    f2 = ValidationFinding(code="4D_MISSING_SCHEDULE_FIELDS", gate="4d", severity="critical", message="f2", repairable=True)
    f3 = ValidationFinding(code="MEPF_DISCONNECTED_PORT", gate="mepf", severity="critical", message="f3", repairable=True)
    ctrl2.record_validation([f1], revision_id=1)
    ctrl2.record_self_fix({"revisionId": 2, "before_failures": ["REBAR_COVER_FAIL"], "after_failures": ["4D_MISSING_SCHEDULE_FIELDS"], "changes": [{"a": 1}], "resolved": False})
    has_fail, esc, _ = ctrl2.record_validation([f2], revision_id=2)
    assert has_fail and not esc
    ctrl2.record_self_fix({"revisionId": 3, "before_failures": ["4D_MISSING_SCHEDULE_FIELDS"], "after_failures": ["MEPF_DISCONNECTED_PORT"], "changes": [{"a": 2}], "resolved": False})
    has_fail, esc, reason = ctrl2.record_validation([f3], revision_id=3)
    assert has_fail and esc
    assert "max self-fix iteration cap (2/2)" in (reason or "")
    assert ctrl2.state.verified_pass is False


def test_viewport_resolution_lod_invariance_and_verify_auto_repair_gate(site_db):
    prepare(site_db)
    rev = site_db.get(ModelRevision, 1)
    rev.document_json = _defective_bim_document(1, 1)
    site_db.commit()

    # Non-autonomous dispatch_model_tool MUST keep auto_repair=False in proposal even if passed in args
    non_auto_req = SimpleNamespace(page="/projects/1/workspace", project_id=1, revision_id=1, selected_ids=[], dirty=False, autonomous_mode=False)
    prop = site_tools.dispatch_model_tool("verify_and_repair_3d_model", {"project_id": 1, "auto_repair": True}, site_db, 1, non_auto_req)
    assert prop["kind"] == "review_proposal"
    assert prop["arguments"]["auto_repair"] is False

    # Direct execute with auto_repair=False triggers no repairs
    exec_non_auto = site_tools.execute("verify_and_repair_3d_model", {"project_id": 1, "auto_repair": False}, site_db, 1, non_auto_req)
    assert exec_non_auto["repairsTriggered"] is False

    # set_viewport_resolution preserves LOD 100-500 invariants
    res_lod = site_tools.execute("set_viewport_resolution", {"project_id": 1, "resolution": "simplified"}, site_db, 1, non_auto_req)
    assert res_lod["render_resolution"] == "simplified"
    assert res_lod["lod_invariant"] is True
    assert res_lod["lod_summary"]["component_count"] == 6
    assert res_lod["lod_summary"]["counts_by_achieved_lod"]["350"] == 4


def test_auto_post_execute_validation_and_selffix_when_llm_stops_early(autonomous_client):
    """Under DraftGateway, build_master_structure stages a draft without direct DB writes; accepting it enables validate -> self_fix -> re-validate."""
    from app.services.assistant.draft_service import AssistantDraftService

    client, db, monkeypatch, _app = autonomous_client
    draft_svc = AssistantDraftService()
    round_num = {"n": 0}
    rev_count_before = db.query(ModelRevision).filter_by(project_id=1).count()

    async def one_shot_build_gemini(messages, model, tools, **kwargs):
        idx = round_num["n"]
        round_num["n"] += 1
        if idx == 0:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Generating 3D structure.",
                    "tool_calls": [
                        {
                            "id": "b1",
                            "type": "function",
                            "function": {
                                "name": "build_master_structure",
                                "arguments": json.dumps({
                                    "project_id": 1,
                                    "brief_text": "Commercial office building",
                                    "floors": 3,
                                }),
                            },
                        }
                    ],
                },
                "usage": None,
            }
            return
        # Verify build_master_structure did NOT write ModelRevision directly
        assert db.query(ModelRevision).filter_by(project_id=1).count() == rev_count_before
        last_tool = json.loads(messages[-1]["content"])
        assert "result" in last_tool, f"build_master_structure failed: {last_tool}"
        build_res = last_tool["result"]
        assert build_res["saved"] is False
        assert build_res["draftId"].startswith("drft-")
        yield {"type": "delta", "text": "Model draft staged."}
        yield {"type": "completion", "message": {"role": "assistant", "content": "Model draft staged."}, "usage": None}

    monkeypatch.setattr(site_provider, "stream", one_shot_build_gemini)
    resp = client.post("/api/assistant/turn", json=_turn_payload())
    assert resp.status_code == 200
    events = _frames(resp)
    phases = [e["phase"] for e in events if e.get("type") == "agent_phase"]
    assert "execute" in phases
    assert phases[-1] == "complete"
    staged_ev = next(e for e in events if e.get("type") == "draft_staged" and e.get("tool") == "build_master_structure")

    # Owner accepts staged build draft -> inject defective document -> deterministic validate -> self_fix -> accept -> pass
    draft_svc.accept_draft(
        db,
        1,
        staged_ev["draftId"],
        client_request_id="auto-early-accept-build",
        expected_package_hash=staged_ev["packageHash"],
    )
    rev = db.query(ModelRevision).filter_by(project_id=1).order_by(ModelRevision.id.desc()).first()
    assert rev is not None and db.query(ModelRevision).filter_by(project_id=1).count() == rev_count_before + 1
    rev.document_json = _defective_bim_document(1, rev.design_scenario_id)
    db.commit()

    req = SimpleNamespace(page="/projects/1/workspace", project_id=1, revision_id=rev.id, selected_ids=[], dirty=False, autonomous_mode=True)
    qa_before = site_tools.execute("run_bim_qa_gate", {"project_id": 1, "check_4d": True, "require_verified_evidence": False}, db, 1, req)
    coord_before = site_tools.execute("audit_bim_coordination", {"project_id": 1}, db, 1, req)
    ids_before = site_tools.execute("validate_ifc_ids", {"project_id": 1}, db, 1, req)
    cur_findings = [
        *findings_from_tool_result("run_bim_qa_gate", qa_before),
        *findings_from_tool_result("audit_bim_coordination", coord_before),
        *findings_from_tool_result("validate_ifc_ids", ids_before),
    ]
    repairable = [f for f in cur_findings if f.severity in ("critical", "major") and f.repairable]
    assert repairable

    fix_res = site_tools.execute(
        "apply_autonomous_self_fix",
        {
            "project_id": 1,
            "findings": [f.model_dump(mode="json") for f in repairable],
            "target_codes": [f.code for f in repairable],
            "attempt": 1,
        },
        db,
        1,
        req,
    )
    assert fix_res["saved"] is False
    assert fix_res["applied"] is True
    assert fix_res["resolved"] is True
    assert fix_res["after_failures"] == []

    draft_svc.accept_draft(
        db,
        1,
        fix_res["draftId"],
        client_request_id="auto-early-accept-fix",
        expected_package_hash=fix_res["packageHash"],
    )
    qa_after = site_tools.execute("run_bim_qa_gate", {"project_id": 1, "check_4d": True, "require_verified_evidence": False}, db, 1, req)
    coord_after = site_tools.execute("audit_bim_coordination", {"project_id": 1}, db, 1, req)
    ids_after = site_tools.execute("validate_ifc_ids", {"project_id": 1}, db, 1, req)
    after_blocking = [
        f
        for f in (
            *findings_from_tool_result("run_bim_qa_gate", qa_after),
            *findings_from_tool_result("audit_bim_coordination", coord_after),
            *findings_from_tool_result("validate_ifc_ids", ids_after),
        )
        if f.severity in ("critical", "major")
    ]
    assert after_blocking == []


def test_gate5_predecessor_cycle_and_cde_s3_comment_selffix(site_db):
    prepare(site_db)
    rev = site_db.get(ModelRevision, 1)
    doc = _defective_bim_document(1, 1)
    # Keep structurally valid base (footing, col, beam) and inject non-temporary predecessor cycle + missing predecessor + S3 open comment
    ftg, col, beam = doc["components"][:3]
    beam["name"] = "Main Beam"
    beam["universal"]["material"]["grade"] = "M35"
    col["universal"]["construction"] = {"predecessor_ids": ["beam-1", "ghost-id"]}
    beam["universal"]["construction"] = {"predecessor_ids": ["col-1", "beam-1"]}
    doc["components"] = [ftg, col, beam]
    doc["metadata"] = {
        "cde_state": "Shared",
        "cde_suitability": "S3",
        "cde_comments": [{"id": "CMT-99", "status": "open", "text": "Verify bearing pad spec"}],
    }
    rev.document_json = doc
    site_db.commit()

    req = SimpleNamespace(page="/projects/1/workspace", project_id=1, revision_id=rev.id, selected_ids=[], dirty=False, autonomous_mode=True)
    qa_before = site_tools.execute("run_bim_qa_gate", {"project_id": 1, "check_4d": True}, site_db, 1, req)
    assert qa_before["passed"] is False
    qa_findings = findings_from_tool_result("run_bim_qa_gate", qa_before)
    assert any(f.gate == "4d_sequencing" and f.repairable for f in qa_findings)

    cde_before = site_tools.execute("evaluate_cde_status", {"project_id": 1, "target_state": "Published", "suitability_code": "A1"}, site_db, 1, req)
    assert cde_before["allowed"] is False

    fix_res = site_tools.execute(
        "apply_autonomous_self_fix",
        {
            "project_id": 1,
            "target_codes": [f.code for f in qa_findings] + ["CDE_OPEN_COMMENTS_BLOCKING"],
            "attempt": 1,
        },
        site_db,
        1,
        req,
    )
    assert fix_res["applied"] is True
    # 4D predecessor cycle is fixed, but open S3 human comment CMT-99 is NEVER waived automatically
    from app.services.assistant.draft_service import AssistantDraftService

    assert fix_res["resolved"] is False
    assert "CDE_OPEN_COMMENTS_BLOCKING" in fix_res["after_failures"]
    draft_detail = AssistantDraftService().get_draft_detail(site_db, 1, fix_res["draftId"])
    assert draft_detail is not None
    assert "Autonomous QA Agent" not in json.dumps(fix_res)

    # Accept the 4D repair draft to verify 4D passes while CDE S3 comment STILL blocks
    AssistantDraftService().accept_draft(
        site_db,
        1,
        fix_res["draftId"],
        client_request_id="req-gate5-4d-only",
        expected_package_hash=fix_res["packageHash"],
    )
    qa_after = site_tools.execute("run_bim_qa_gate", {"project_id": 1, "check_4d": True}, site_db, 1, req)
    assert qa_after["passed"] is True

    # Open S3 review comment MUST remain blocking; synthetic 'Autonomous QA Agent' or mismatched comment_id cannot waive it
    cde_after = site_tools.execute("evaluate_cde_status", {"project_id": 1, "target_state": "Published", "suitability_code": "A1"}, site_db, 1, req)
    assert cde_after["allowed"] is False

    cde_synthetic = site_tools.execute(
        "evaluate_cde_status",
        {
            "project_id": 1,
            "target_state": "Published",
            "suitability_code": "A1",
            "exceptions": [{"comment_id": "CMT-99", "name": "Fake", "owner": "Autonomous QA Agent", "date": "2026-12-24"}],
        },
        site_db,
        1,
        req,
    )
    assert cde_synthetic["allowed"] is False

    cde_wrong_id = site_tools.execute(
        "evaluate_cde_status",
        {
            "project_id": 1,
            "target_state": "Published",
            "suitability_code": "A1",
            "exceptions": [{"comment_id": "CMT-OTHER", "name": "Other Waiver", "owner": "Er. Priya Nair", "date": "2026-12-24"}],
        },
        site_db,
        1,
        req,
    )
    assert cde_wrong_id["allowed"] is False

    # Only an exact comment_id + named human owner + date exception record clears the S3 gate
    cde_human = site_tools.execute(
        "evaluate_cde_status",
        {
            "project_id": 1,
            "target_state": "Published",
            "suitability_code": "A1",
            "exceptions": [{"comment_id": "CMT-99", "name": "Bearing Pad Waiver", "owner": "Er. Priya Nair", "date": "2026-12-24"}],
        },
        site_db,
        1,
        req,
    )
    assert cde_human["allowed"] is True

    # Missing real steel demands (mu_knm/vu_kn) must clear stale ur_max, lock Gate 1, and emit STRUCTURAL_DEMANDS_MISSING
    rev_latest = site_db.query(ModelRevision).filter_by(project_id=1).order_by(ModelRevision.id.desc()).first()
    steel_doc = copy.deepcopy(rev_latest.document_json)
    steel_doc["components"][2]["metadata"] = {
        "section": "ISMB200",
        "ur_max": 0.42,
    }
    rev_latest.document_json = steel_doc
    site_db.commit()
    steel_fix = site_tools.execute(
        "apply_autonomous_self_fix",
        {"project_id": 1, "target_codes": ["STRUCTURAL_OVER_UTILIZATION"], "attempt": 1},
        site_db,
        1,
        req,
    )
    assert steel_fix["resolved"] is False
    assert "STRUCTURAL_DEMANDS_MISSING" in steel_fix["after_failures"]
    assert any(ch.get("field") == "ur_max_cleared" for ch in steel_fix["changes"])
    assert any(ch.get("field") == "math_to_bim_gates" and ch.get("gate1_locked") is True for ch in steel_fix["changes"])


def test_preliminary_advisory_unverified_evidence_does_not_falsely_escalate():
    ctrl = AutonomousAgentController(prompt="Build concept bridge", project_id=1, revision_id=1)
    advisory_report = {
        "passed": True,
        "release_status": "REVIEW_REQUIRED",
        "findings": [
            {
                "gate": "evidence_and_false_pass",
                "code": "UNVERIFIED_EVIDENCE",
                "severity": "advisory",
                "message": "Unverified site/engineering evidence prevents final PASS/SIGNED_OFF: SOIL_BEARING_CAPACITY.",
            }
        ],
        "violations": [],
    }
    findings = findings_from_tool_result("run_bim_qa_gate", advisory_report)
    assert len(findings) == 1
    assert findings[0].severity == "info"
    assert findings[0].repairable is False

    has_fail, should_esc, _ = ctrl.record_validation(findings, revision_id=1, report=advisory_report)
    assert has_fail is False
    assert should_esc is False
    assert ctrl.state.escalated is False
    # Never fabricate PASS when unverified evidence warnings exist
    assert ctrl.state.verified_pass is False
