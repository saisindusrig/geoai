"""Wave 6 E2E Tests: Union-Free AI CAD Tools (F1), Phase/Intent/Compaction/Dirty Firewall (F13),
Prompts, Plain-English Guard, and Mocked /api/assistant/turn Execution.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
from uuid import uuid4
import zlib

import httpx
import pytest
from pydantic import ValidationError

from app.api.routes import site_assistant as assistant_route
from app.core.config import settings
from app.db.models import CadCommandJournal, CadSheetPublication, ModelRevision, Project, User
from app.services.ai import gemini
from app.services.assistant import autonomous_agent, prompts, site_provider, site_tools
from app.services.assistant.jargon_linter import assert_plain_english
from app.services.ingestion.gateway import ingest_attachment

_CAD2D_TOOL_NAMES = (
    "cad2d_inspect_document",
    "cad2d_apply_commands",
    "cad2d_calibrate_and_trace_underlay",
    "cad2d_manage_sheet_set",
    "cad2d_preview_bim_sync",
    "cad2d_export_and_publish",
    "cad2d_list_engines",
)


def _seed_project(db_session) -> tuple[Project, User]:
    owner = db_session.get(User, 1)
    if owner is None:
        owner = User(id=1, name="CAD Owner", email="cad-owner@struvo.test", role="admin", plan="admin")
        db_session.add(owner)
        db_session.flush()
    project = Project(
        user_id=owner.id,
        name="Wave 6 CAD Assistant Project",
        project_type="unclassified",
        location_name="Pune",
        center_lat=18.5204,
        center_lng=73.8567,
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    return project, owner


def _make_vector_pdf_bytes() -> bytes:
    stream_text = "q\n0 0 m\n100 0 l\n100 80 l\n0 80 l\nh\nS\nQ\n"
    compressed = zlib.compress(stream_text.encode("latin-1"))
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length " + str(len(compressed)).encode("ascii") + b" /Filter /FlateDecode >>\n"
        b"stream\n" + compressed + b"\nendstream\nendobj\n%%EOF\n"
    )


def _find_multi_branch_unions(node: Any, path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for uk in ("anyOf", "oneOf"):
            if uk in node and isinstance(node[uk], list):
                non_null = [v for v in node[uk] if not (isinstance(v, dict) and v.get("type") == "null")]
                if len(non_null) > 1:
                    hits.append(f"{path}.{uk} ({len(non_null)} non-null branches)")
        for k, v in node.items():
            hits.extend(_find_multi_branch_unions(v, f"{path}.{k}"))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(_find_multi_branch_unions(item, f"{path}[{idx}]"))
    return hits


# ---------------------------------------------------------------------------
# 1. F1: Union-Free Schemas & Losslessness via clean_json_schema_for_gemini()
# ---------------------------------------------------------------------------


def test_f1_cad2d_tool_schemas_union_free_and_gemini_lossless():
    contract_path = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "cad2d-commands.schema.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    env_def = contract["$defs"]["CadToolOpEnvelope"]
    expected_ops = set(env_def["properties"]["op"]["enum"])
    expected_env_fields = set(env_def["properties"].keys())

    for name in _CAD2D_TOOL_NAMES:
        assert name in site_tools.REGISTRY
        schema_cls = site_tools.REGISTRY[name][0]
        raw_schema = schema_cls.model_json_schema()
        multi_unions = _find_multi_branch_unions(raw_schema)
        assert multi_unions == [], f"{name} has multi-branch unions: {multi_unions}"

        cleaned = gemini.clean_json_schema_for_gemini(raw_schema)
        assert cleaned["type"] == "object"
        assert set(cleaned["properties"].keys()) == set(raw_schema["properties"].keys())

        with pytest.raises(ValidationError):
            schema_cls(unexpected_extra_key="forbidden")

    # Verify CadToolOpEnvelope inside cad2d_apply_commands retains 100% of fields and all 27 op enum values
    apply_raw = site_tools.REGISTRY["cad2d_apply_commands"][0].model_json_schema()
    apply_cleaned = gemini.clean_json_schema_for_gemini(apply_raw)
    ops_item_schema = apply_cleaned["properties"]["ops"]["items"]
    assert set(ops_item_schema["properties"].keys()) == expected_env_fields
    assert set(ops_item_schema["properties"]["op"]["enum"]) == expected_ops
    assert "stretch_entities" in ops_item_schema["properties"]["op"]["enum"]
    assert len(ops_item_schema["properties"]["op"]["enum"]) == 27

    # Reject non-finite floats
    with pytest.raises((ValidationError, ValueError)):
        site_tools.REGISTRY["cad2d_apply_commands"][0](
            ops=[{"op": "add_line", "x1": math.nan, "y1": 0.0, "x2": 5.0, "y2": 0.0}]
        )


# ---------------------------------------------------------------------------
# 2. F13: Autonomous Phase Allowlists, Intent Pruning & <= 12 KB Compaction
# ---------------------------------------------------------------------------


def test_f13_autonomous_phases_intent_pruning_and_12kb_compaction():
    # Phase allowlists
    assert {"cad2d_inspect_document", "cad2d_preview_bim_sync", "cad2d_list_engines"}.issubset(
        autonomous_agent._PLAN_TOOLS
    )
    assert {"cad2d_inspect_document", "cad2d_preview_bim_sync", "cad2d_list_engines"}.issubset(
        autonomous_agent._VALIDATE_TOOLS
    )
    assert set(_CAD2D_TOOL_NAMES).issubset(autonomous_agent._EXECUTE_TOOLS)
    assert set(_CAD2D_TOOL_NAMES).issubset(autonomous_agent._SELF_FIX_TOOLS)
    assert not any("commit" in t for t in autonomous_agent._EXECUTE_TOOLS | autonomous_agent._SELF_FIX_TOOLS)

    ctrl = autonomous_agent.AutonomousAgentController(prompt="Draw 2D floor plan", project_id=1)
    assert ctrl.classify_tool_phase("cad2d_inspect_document") == "plan"
    assert ctrl.classify_tool_phase("cad2d_apply_commands") == "execute"
    ctrl.record_tool_outcome("cad2d_apply_commands", True)
    assert ctrl.check_build_outcome() is None  # 2D execution does not falsely fail missing 3D ModelRevision

    # Read-only turn_tools includes cad2d_inspect_document & cad2d_list_engines
    t_read = assistant_route.Turn(
        request_id=str(uuid4()),
        message="List available 2D CAD engines and inspect sheet",
        page="/projects/1/workspace",
        project_id=1,
    )
    read_names = {t["function"]["name"] for t in assistant_route.turn_tools(t_read)}
    assert {"cad2d_inspect_document", "cad2d_list_engines"}.issubset(read_names)

    # _prune_tools_by_intent keeps all 7 cad2d_* tools for CAD/2D/wall/door/underlay/export/architecture intents
    for msg, studio in (
        ("Draw a 2D wall and door on the floor plan", None),
        ("Calibrate PDF underlay and export sheet", None),
        ("Check window placement", None),
        ("Help me draft", "architecture"),
    ):
        turn = assistant_route.Turn(
            request_id=str(uuid4()),
            message=msg,
            page="/projects/1/workspace",
            project_id=1,
            active_studio=studio,  # type: ignore[arg-type]
        )
        pruned_names = {t["function"]["name"] for t in assistant_route._prune_tools_by_intent(site_tools.definitions(), turn)}
        assert set(_CAD2D_TOOL_NAMES).issubset(pruned_names), f"Missing cad2d_* for message={msg!r}"

    # Unrelated structural bridge turn prunes cad2d_* tools
    t_bridge = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Calculate bending moment on bridge pier",
        page="/projects/1/workspace",
        project_id=1,
        active_studio="structural",
    )
    bridge_names = {t["function"]["name"] for t in assistant_route._prune_tools_by_intent(site_tools.definitions(), t_bridge)}
    assert set(_CAD2D_TOOL_NAMES).isdisjoint(bridge_names)

    # Compaction guarantees <= 12_288 bytes (<= 12 KB) and keeps bounded(..., 28000) happy
    huge_ops = [
        {"op": "add_line", "entity_id": f"ln_{i}", "layer": "A-WALL", "start": [float(i), 0.0], "end": [float(i), 5.0]}
        for i in range(250)
    ]
    huge_ghost = {
        "type": "tool_result",
        "name": "cad2d_apply_commands",
        "ok": True,
        "result": {
            "kind": "cad2d_ghost_proposal",
            "tool": "cad2d_apply_commands",
            "projectId": 1,
            "requiresApproval": True,
            "saved": False,
            "dirtyWorkspaceDetected": True,
            "cad_etag": '"cad-1-4-abcdef123456"',
            "journal_seq": 4,
            "proposedOps": huge_ops,
            "opCount": len(huge_ops),
            "document": {"entities": huge_ops * 2},
            "summary": "Prepared 250 lines as ghost proposal.",
        },
    }
    compacted_ghost = assistant_route._compact_tool_result_for_llm(huge_ghost)
    encoded = json.dumps(compacted_ghost, default=str, ensure_ascii=False).encode("utf-8")
    assert len(encoded) <= 12_288
    assert compacted_ghost["result"]["kind"] == "cad2d_ghost_proposal"
    assert compacted_ghost["result"]["dirtyWorkspaceDetected"] is True
    assert compacted_ghost["result"]["requiresApproval"] is True
    assert compacted_ghost["result"]["saved"] is False
    assert compacted_ghost["result"]["cad_etag"] == '"cad-1-4-abcdef123456"'
    assert isinstance(compacted_ghost["result"]["proposedOps"], list)
    assert len(compacted_ghost["result"]["proposedOps"]) > 0
    assert assistant_route.bounded(compacted_ghost, 28000) == compacted_ghost

    huge_inspect = {
        "type": "tool_result",
        "name": "cad2d_inspect_document",
        "ok": True,
        "result": {
            "kind": "cad2d_inspection",
            "projectId": 1,
            "cad_etag": '"cad-1-1-111122223333"',
            "journal_seq": 1,
            "counts": {"entities": 500, "walls": 20},
            "entities_preview": huge_ops * 2,
            "document": {"entities": huge_ops * 3},
            "sheets": [{"sheet_id": f"s{i}", "title": f"Sheet {i}"} for i in range(60)],
            "locks": [{"target_id": f"e{i}"} for i in range(80)],
        },
    }
    compacted_inspect = assistant_route._compact_tool_result_for_llm(huge_inspect)
    assert len(json.dumps(compacted_inspect, default=str, ensure_ascii=False).encode("utf-8")) <= 12_288
    assert "document" not in compacted_inspect["result"]
    assert compacted_inspect["result"]["counts"]["entities"] == 500


# ---------------------------------------------------------------------------
# 3. Dirty=True Ghost Firewall vs Dirty=False CAS Persistence & Tools E2E
# ---------------------------------------------------------------------------


def test_cad2d_dirty_ghost_firewall_vs_clean_cas_persistence_and_invariants(client, db_session, tmp_path, monkeypatch):
    project, owner = _seed_project(db_session)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))

    # A) dirty=True -> ghost proposal ONLY, zero DB mutations!
    dirty_req = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Add perimeter wall and door",
        page=f"/projects/{project.id}/workspace",
        project_id=project.id,
        dirty=True,
        active_studio="architecture",
    )
    ghost_cmd = site_tools.dispatch_model_tool(
        "cad2d_apply_commands",
        {
            "project_id": project.id,
            "ops": [
                {"op": "add_wall", "entity_id": "w_north", "x1": 0.0, "y1": 0.0, "x2": 8.0, "y2": 0.0, "thickness_m": 0.23},
                {"op": "add_opening", "host_wall_id": "w_north", "opening_kind": "door", "offset_m": 0.0, "width_m": 1.0},
            ],
            "command_lines": ["L 0,0 8,0"],
        },
        db_session,
        owner.id,
        dirty_req,
    )
    assert ghost_cmd["kind"] == "cad2d_ghost_proposal"
    assert ghost_cmd["requiresApproval"] is True
    assert ghost_cmd["saved"] is False
    assert ghost_cmd["dirtyWorkspaceDetected"] is True
    assert len(ghost_cmd["proposedOps"]) == 3
    assert_plain_english(ghost_cmd["summary"], context_label="cad2d_apply_commands ghost summary")
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 0

    ghost_sheet = site_tools.dispatch_model_tool(
        "cad2d_manage_sheet_set",
        {
            "project_id": project.id,
            "action": "create",
            "sheet_id": "sheet-plan-1",
            "title": "Level 1 Plan",
            "paper_size": "A2",
            "scale_label": "1:50",
        },
        db_session,
        owner.id,
        dirty_req,
    )
    assert ghost_sheet["kind"] == "cad2d_ghost_proposal"
    assert ghost_sheet["saved"] is False
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 0

    # B) dirty=False -> staged draft via AssistantDraftService, then accepted with If-Match CAS
    clean_req = assistant_route.Turn(
        request_id=str(uuid4()),
        message="Create 4-wall room with door",
        page=f"/projects/{project.id}/workspace",
        project_id=project.id,
        dirty=False,
        active_studio="architecture",
    )
    staged_cmd = site_tools.dispatch_model_tool(
        "cad2d_apply_commands",
        {
            "project_id": project.id,
            "ops": [
                {"op": "add_wall", "entity_id": "w1", "x1": 0.0, "y1": 0.0, "x2": 6.0, "y2": 0.0, "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w2", "x1": 6.0, "y1": 0.0, "x2": 6.0, "y2": 5.0, "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w3", "x1": 6.0, "y1": 5.0, "x2": 0.0, "y2": 5.0, "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_wall", "entity_id": "w4", "x1": 0.0, "y1": 5.0, "x2": 0.0, "y2": 0.0, "thickness_m": 0.23, "is_exterior": True},
                {"op": "add_opening", "entity_id": "d1", "host_wall_id": "w1", "opening_kind": "door", "offset_m": 0.0, "width_m": 1.0},
            ],
            "refresh_topology": True,
        },
        db_session,
        owner.id,
        clean_req,
    )
    assert staged_cmd["kind"] == "cad2d_ghost_proposal"
    assert staged_cmd["saved"] is False
    assert staged_cmd["draftId"].startswith("drft-")
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 0
    assert_plain_english(staged_cmd["summary"], context_label="cad2d_apply_commands summary")

    from fastapi import HTTPException
    from app.services.assistant.draft_service import AssistantDraftService

    draft_svc = AssistantDraftService()
    accept_resp = draft_svc.accept_draft(
        db_session,
        owner.id,
        staged_cmd["draftId"],
        client_request_id="e2e-accept-cmd-1",
        expected_package_hash=staged_cmd["packageHash"],
        include_execution_result=True,
    )
    applied = accept_resp["_executionResult"]
    assert applied["saved"] is True
    assert applied["journal_seq"] == 1
    etag1 = applied["cad_etag"]
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 1

    # Stale If-Match on accept fails closed with HTTP 412
    staged_stale = site_tools.dispatch_model_tool(
        "cad2d_apply_commands",
        {
            "project_id": project.id,
            "ops": [{"op": "add_line", "x1": 1.0, "y1": 1.0, "x2": 2.0, "y2": 2.0}],
        },
        db_session,
        owner.id,
        clean_req,
    )
    with pytest.raises(HTTPException) as stale_exc:
        draft_svc.accept_draft(
            db_session,
            owner.id,
            staged_stale["draftId"],
            client_request_id="e2e-accept-stale-1",
            expected_package_hash=staged_stale["packageHash"],
            if_match='"cad-stale-etag"',
        )
    assert stale_exc.value.status_code == 412

    # C) Inspect document reflects persisted walls, rooms, ADA/egress, constraints & drift
    insp = site_tools.dispatch_model_tool(
        "cad2d_inspect_document",
        {"project_id": project.id, "include_entities": True, "run_topology_checks": True},
        db_session,
        owner.id,
        clean_req,
    )
    assert insp["kind"] == "cad2d_inspection"
    assert insp["cad_etag"] == etag1
    assert insp["counts"]["walls"] == 4
    assert insp["counts"]["openings"] == 1
    assert insp["verification_2d"]["passed"] is True
    assert insp["drift_detected"] is False
    assert "ada_passed" in insp["topology"]
    assert "dof_remaining" in insp["constraints_status"]
    assert_plain_english(insp["summary"], context_label="cad2d_inspect_document summary")

    # D) Underlay 2-point calibration + PDF vector trace (dirty=True ghost & dirty=False persist)
    pdf_bytes = _make_vector_pdf_bytes()
    att = ingest_attachment(pdf_bytes, filename="plan_underlay.pdf", user_id=owner.id, project_id=project.id)

    ghost_trace = site_tools.dispatch_model_tool(
        "cad2d_calibrate_and_trace_underlay",
        {
            "project_id": project.id,
            "attachment_id": att.attachment_id,
            "src_x1": 0.0,
            "src_y1": 0.0,
            "src_x2": 1.0,
            "src_y2": 0.0,
            "dst_x1": 10.0,
            "dst_y1": 10.0,
            "dst_x2": 12.0,
            "dst_y2": 10.0,
            "trace_vectors": True,
        },
        db_session,
        owner.id,
        dirty_req,
    )
    assert ghost_trace["kind"] == "cad2d_ghost_proposal"
    assert ghost_trace["saved"] is False
    assert len(ghost_trace["proposedOps"]) >= 1
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 1

    staged_trace = site_tools.dispatch_model_tool(
        "cad2d_calibrate_and_trace_underlay",
        {
            "project_id": project.id,
            "attachment_id": att.attachment_id,
            "src_x1": 0.0,
            "src_y1": 0.0,
            "src_x2": 1.0,
            "src_y2": 0.0,
            "dst_x1": 10.0,
            "dst_y1": 10.0,
            "dst_x2": 12.0,
            "dst_y2": 10.0,
            "trace_vectors": True,
        },
        db_session,
        owner.id,
        clean_req,
    )
    assert staged_trace["kind"] == "cad2d_ghost_proposal"
    assert staged_trace["saved"] is False
    assert staged_trace["opCount"] >= 1
    assert staged_trace["calibration"]["scale"] == pytest.approx(2.0, rel=1e-4)
    trace_accept = draft_svc.accept_draft(
        db_session,
        owner.id,
        staged_trace["draftId"],
        client_request_id="e2e-accept-trace-1",
        expected_package_hash=staged_trace["packageHash"],
        include_execution_result=True,
    )
    assert trace_accept["_executionResult"]["saved"] is True

    # E) Manage sheet set: rejects PROFESSIONALLY_APPROVED, creates sheet + callout + section marker
    with pytest.raises(ValueError, match="PROFESSIONALLY_APPROVED"):
        site_tools.dispatch_model_tool(
            "cad2d_manage_sheet_set",
            {
                "project_id": project.id,
                "action": "create",
                "sheet_id": "sheet-illegal",
                "title": "Illegal",
                "readiness_state": "PROFESSIONALLY_APPROVED",
            },
            db_session,
            owner.id,
            clean_req,
        )

    staged_sh = site_tools.dispatch_model_tool(
        "cad2d_manage_sheet_set",
        {
            "project_id": project.id,
            "action": "create",
            "sheet_id": "sheet-a2-plan",
            "title": "Architectural Floor Plan",
            "paper_size": "A2",
            "scale_label": "1:50",
            "plot_style": "presentation-color.ctb",
        },
        db_session,
        owner.id,
        clean_req,
    )
    assert staged_sh["saved"] is False
    sh_accept = draft_svc.accept_draft(
        db_session,
        owner.id,
        staged_sh["draftId"],
        client_request_id="e2e-accept-sheet-1",
        expected_package_hash=staged_sh["packageHash"],
        include_execution_result=True,
    )
    assert sh_accept["_executionResult"]["saved"] is True
    assert sh_accept["_executionResult"]["sheet"]["sheet_id"] == "sheet-a2-plan"

    # F) Preview BIM sync: strictly read-only, zero ModelRevision persisted, never PROFESSIONALLY_APPROVED
    rev_count_before = db_session.query(ModelRevision).filter_by(project_id=project.id).count()
    bim_prev = site_tools.dispatch_model_tool(
        "cad2d_preview_bim_sync",
        {"project_id": project.id},
        db_session,
        owner.id,
        clean_req,
    )
    assert bim_prev["kind"] == "cad2d_bim_sync_preview"
    assert bim_prev["saved"] is False
    assert bim_prev["requiresExplicitUserApproval"] is True
    assert bim_prev["readiness_state"] != "PROFESSIONALLY_APPROVED"
    assert db_session.query(ModelRevision).filter_by(project_id=project.id).count() == rev_count_before
    assert_plain_english(bim_prev["summary"], context_label="cad2d_preview_bim_sync summary")

    # G) Export & publish + List engines (honest 503 for missing BYO formats)
    eng = site_tools.dispatch_model_tool(
        "cad2d_list_engines",
        {"project_id": project.id},
        db_session,
        owner.id,
        clean_req,
    )
    assert eng["kind"] == "cad2d_engines"
    eng_ids = {e["engine_id"]: e for e in eng["engines"]}
    assert eng_ids["ezdxf"]["available"] is True
    assert eng_ids["reportlab"]["available"] is True
    assert eng_ids["struvocivil-svg"]["available"] is True

    for fmt in ("dxf", "pdf", "svg", "zip"):
        exp = site_tools.dispatch_model_tool(
            "cad2d_export_and_publish",
            {"project_id": project.id, "format": fmt, "publish_to_cde": (fmt == "pdf")},
            db_session,
            owner.id,
            clean_req,
        )
        assert exp["available"] is True
        assert exp["status_code"] == 200
        assert len(exp["file_sha256"]) == 64
        assert exp["byte_size"] > 0
        assert_plain_english(exp["summary"], context_label=f"cad2d_export_{fmt} summary")
        if fmt == "pdf":
            assert exp["saved"] is False
            assert exp["draftId"].startswith("drft-")
            pub_accept = draft_svc.accept_draft(
                db_session,
                owner.id,
                exp["draftId"],
                client_request_id="e2e-accept-pub-1",
                expected_package_hash=exp["packageHash"],
                include_execution_result=True,
            )
            assert pub_accept["_executionResult"]["published"] is True

    assert db_session.query(CadSheetPublication).filter_by(project_id=project.id).count() == 1

    if not any(e["available"] and "dwg" in (e.get("supported_formats") or []) for e in eng["engines"]):
        dwg_res = site_tools.dispatch_model_tool(
            "cad2d_export_and_publish",
            {"project_id": project.id, "format": "dwg"},
            db_session,
            owner.id,
            clean_req,
        )
        assert dwg_res["available"] is False
        assert dwg_res["status_code"] == 503
        assert dwg_res["error_code"] == "CAD_ENGINE_UNAVAILABLE"
        assert isinstance(dwg_res["available_engines"], list)


# ---------------------------------------------------------------------------
# 4. Prompts & Mocked /api/assistant/turn E2E (dirty=True vs dirty=False)
# ---------------------------------------------------------------------------


def test_prompts_and_mocked_cad2d_assistant_turn_dirty_and_clean(client, db_session, tmp_path, monkeypatch):
    project, _owner = _seed_project(db_session)

    # Prompt contracts
    for sys_txt in (prompts.SYSTEM, assistant_route.SYSTEM):
        assert "2D CAD & Associative BIM Workspace Protocol" in sys_txt
        assert "cad2d_ghost_proposal" in sys_txt
        assert "bim-sync/commit" in sys_txt
        assert "PROFESSIONALLY_APPROVED" in sys_txt

    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "cad2d_hist.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def fake_catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(assistant_route.gemini, "available_assistant_models", fake_catalogue)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))

    async def mock_cad_turn(messages, model, tools):
        has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
        if tools and not has_tool_result:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Drafting the 6m x 4m room walls.",
                    "tool_calls": [
                        {
                            "id": "call-cad2d-1",
                            "type": "function",
                            "function": {
                                "name": "cad2d_apply_commands",
                                "arguments": json.dumps(
                                    {
                                        "project_id": project.id,
                                        "ops": [
                                            {"op": "add_wall", "entity_id": "w_turn_1", "x1": 0.0, "y1": 0.0, "x2": 6.0, "y2": 0.0, "thickness_m": 0.23}
                                        ],
                                    }
                                ),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 12, "completion_tokens": 10},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Prepared the 2D wall update cleanly."},
                "usage": {"prompt_tokens": 14, "completion_tokens": 8},
            }

    monkeypatch.setattr(site_provider, "stream", mock_cad_turn)

    # 1) Turn with dirty=True -> emits cad2d_ghost_proposal and does not touch DB
    resp_dirty = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "Draw a 6m wall on my 2D floor plan",
            "page": f"/projects/{project.id}/workspace",
            "project_id": project.id,
            "dirty": True,
            "active_studio": "architecture",
        },
    )
    assert resp_dirty.status_code == 200, resp_dirty.text
    events_dirty = [json.loads(line[6:]) for line in resp_dirty.text.split("\n\n") if line.startswith("data: ")]
    tr_dirty = next(ev for ev in events_dirty if ev.get("type") == "tool_result")
    assert tr_dirty["ok"] is True
    assert tr_dirty["result"]["kind"] == "cad2d_ghost_proposal"
    assert tr_dirty["result"]["saved"] is False
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 0

    # 2) Turn with dirty=False -> stages draft in /turn, then explicit owner accept persists CAS stroke
    resp_clean = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "Draw a 6m wall on my 2D floor plan",
            "page": f"/projects/{project.id}/workspace",
            "project_id": project.id,
            "dirty": False,
            "active_studio": "architecture",
        },
    )
    assert resp_clean.status_code == 200, resp_clean.text
    events_clean = [json.loads(line[6:]) for line in resp_clean.text.split("\n\n") if line.startswith("data: ")]
    tr_clean = next(ev for ev in events_clean if ev.get("type") == "tool_result")
    assert tr_clean["ok"] is True
    assert tr_clean["result"]["kind"] == "cad2d_ghost_proposal"
    assert tr_clean["result"]["saved"] is False
    draft_id = tr_clean["result"]["draftId"]
    pkg_hash = tr_clean["result"]["packageHash"]
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 0

    accept_http = client.post(
        f"/api/assistant/drafts/{draft_id}/accept",
        json={"clientRequestId": "turn-clean-accept-1", "expectedPackageHash": pkg_hash},
    )
    assert accept_http.status_code == 200, accept_http.text
    assert db_session.query(CadCommandJournal).filter_by(project_id=project.id).count() == 1
