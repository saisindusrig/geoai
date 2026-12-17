"""Gate 2 challenger regression tests for Gemini edge cases and M2/M3 Rulebook integration."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routes import system as sys_route
from app.core.config import settings
from app.db.models import Base, DesignScenario, ModelRevision, Project, User
from app.services.ai import gemini
from app.services.assistant import site_tools
from app.services.assistant.auto_verify import findings_from_tool_result
from app.services.design import bim_qa_gate
from app.services.design.catalog_identity import ensure_component_identity
from app.services.exports.ids_validator import DEFAULT_IDS_PATH


def test_gemini_nested_schema_cyclic_ref_multiturn_and_split_utf8_sse(monkeypatch):
    tools = [
        {
            "type": "function",
            "function": {
                "name": "nested_probe",
                "description": "Nested schema edge probe",
                "parameters": {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$id": "https://struvocivil.local/nested.json",
                    "type": "object",
                    "additionalProperties": False,
                    "$defs": {
                        "Node": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                            "properties": {
                                "id": {"type": "string"},
                                "kind": {"const": "member"},
                                "weight": {"anyOf": [{"type": "number", "exclusiveMinimum": 0}, {"type": "null"}]},
                                "child": {"$ref": "#/$defs/Node"},
                            },
                            "required": ["id"],
                        }
                    },
                    "properties": {
                        "nodes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "node": {"$ref": "#/$defs/Node"},
                                    "tags": {"type": ["array", "null"], "items": {"type": "string"}},
                                },
                            },
                        }
                    },
                    "required": ["nodes"],
                },
            },
        }
    ]
    g_tools = gemini.openai_tools_to_gemini(tools)
    decl = g_tools[0]["functionDeclarations"][0]
    raw = json.dumps(decl)
    for forbidden in ('"$schema"', '"$id"', '"$defs"', '"additionalProperties"', '"exclusiveMinimum"', '"$ref"'):
        assert forbidden not in raw

    sys_inst, contents = gemini.openai_messages_to_gemini([
        {"role": "system", "content": [{"type": "text", "text": "Sys A"}, {"type": "text", "text": "Sys B"}]},
        {"role": "user", "content": [{"type": "text", "text": "Check"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "tc1", "type": "function", "function": {"name": "tool_a", "arguments": '{"x":1}'}},
                {"id": "tc2", "type": "function", "function": {"name": "tool_b", "arguments": "not-json"}},
            ],
        },
        {"role": "tool", "tool_call_id": "tc1", "content": "[1, 2, 3]"},
        {"role": "tool", "tool_call_id": "tc2", "content": "plain text result"},
    ])
    assert sys_inst == {"parts": [{"text": "Sys A\n\nSys B"}]}
    assert len(contents) == 3
    assert contents[1]["role"] == "model"
    assert contents[2]["role"] == "user" and len(contents[2]["parts"]) == 2

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AQ.Ab8RN6SyntheticProbeKey1234567890abcdef")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    sse_payload = (
        'data: {"modelVersion":"gemini-2.5-flash","candidates":[{"content":{"parts":[{"thought":true,"text":"Think 1"}]}}]}\r\n\r\n'
        'data: {"candidates":[{"content":{"parts":[{"thought":true,"text":"Think 2"},{"text":""}]}}]}\n\n'
        'data: {"candidates":[{"content":{"parts":[{"text":"Café €"}]}}]}\n\n'
        'data: {"candidates":[{"content":{"parts":[{"text":" done"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":4,"thoughtsTokenCount":7,"totalTokenCount":23}}\n\n'
        'data: [DONE]\n\n'
    ).encode("utf-8")
    slices = [sse_payload[i : i + 7] for i in range(0, len(sse_payload), 7)]

    class SplitStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for chunk in slices:
                yield chunk

    orig_client = httpx.AsyncClient
    with patch.object(httpx, "AsyncClient", lambda **kw: orig_client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, stream=SplitStream())), **kw)):
        events = asyncio.run(_collect_sse())

    assert len([e for e in events if e["type"] == "progress"]) == 1
    assert [e["text"] for e in events if e["type"] == "delta"] == ["Café €", " done"]
    assert events[-1]["message"]["content"] == "Café € done"
    assert events[-1]["usage"]["completion_tokens_details"] == {"reasoning_tokens": 7}

    with patch.object(
        httpx,
        "AsyncClient",
        lambda **kw: orig_client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    401,
                    json={"error": {"status": "UNAUTHENTICATED", "message": f"Invalid key {settings.GEMINI_API_KEY}"}},
                )
            ),
            **kw,
        ),
    ):
        hc = asyncio.run(gemini.health_check())
    hc_str = json.dumps(hc)
    assert hc["configured"] is True
    assert "AQ." not in hc_str and "SyntheticProbeKey" not in hc_str

    app = FastAPI()
    app.include_router(sys_route.router)
    with patch.object(httpx, "AsyncClient", lambda **kw: orig_client(transport=httpx.MockTransport(lambda _r: httpx.Response(404)), **kw)):
        with TestClient(app) as tc:
            sys_res = tc.get("/api/system/status")
    assert sys_res.status_code == 200
    sys_str = json.dumps(sys_res.json())
    assert sys_res.json()["ai"]["gemini_configured"] is True
    assert "nebius" not in sys_str.lower()
    assert "AQ." not in sys_str and "SyntheticProbeKey" not in sys_str


async def _collect_sse():
    return [ev async for ev in gemini.stream_generate_content([{"role": "user", "content": "hi"}])]


def test_validate_ifc_ids_with_explicit_ids_path():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        user = User(email="ids.regression@struvocivil.test", name="IDS Tester", password_hash="x")
        db.add(user)
        db.flush()
        proj = Project(user_id=user.id, name="IDS Explicit Path Bldg", project_type="building", center_lat=12.97, center_lng=77.59)
        db.add(proj)
        db.flush()
        scen = DesignScenario(project_id=proj.id, name="Base", input_parameters_json={}, status="completed")
        db.add(scen)
        db.flush()
        rev = ModelRevision(
            project_id=proj.id,
            design_scenario_id=scen.id,
            revision_number=1,
            document_json={
                "components": [{
                    "id": "beam-1",
                    "name": "Beam B1",
                    "category": "beams",
                    "geometry": {"kind": "box", "size": [6.0, 0.3, 0.5]},
                    "transform": {"position": [0.0, 0.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "material": {"name": "M35 Concrete"},
                }]
            },
        )
        db.add(rev)
        db.commit()
        req = SimpleNamespace(page="/projects/1/workspace", project_id=proj.id, revision_id=rev.id, selected_ids=[], dirty=False, autonomous_mode=True)
        res = site_tools.execute("validate_ifc_ids", {"project_id": proj.id, "ids_path": str(DEFAULT_IDS_PATH)}, db, user.id, req)
        assert res["validatorSource"] == "ids_validator"
        assert res["passed"] is True
    finally:
        db.close()


def test_gate5_temp_works_repairable_and_gate6_soil_bearing_source():
    doc = {
        "project_type": "building",
        "components": [
            ensure_component_identity({
                "id": "ftg-1",
                "name": "Pad Footing",
                "category": "footings",
                "catalog_id": "geo.shallow.pad_footing",
                "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
                "transform": {"position": [0.0, 0.0, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "universal": {"identity": {"catalog_id": "geo.shallow.pad_footing"}},
            }),
            ensure_component_identity({
                "id": "tw-1",
                "name": "Temp Shoring",
                "category": "temporary_shoring",
                "catalog_id": "tmp_shoring_prop",
                "geometry": {"kind": "box", "size": [0.3, 0.3, 2.0]},
                "transform": {"position": [0.0, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "universal": {
                    "identity": {"catalog_id": "tmp_shoring_prop"},
                    "construction": {"is_temporary": True, "install_day": None, "duration_days": None, "removal_day": None},
                },
            }),
        ],
        "metadata": {"cde_state": "WIP", "soil_bearing_source": "ASSUMED_GEOTECH_DEFAULT"},
    }
    qa_report = bim_qa_gate.run_bim_qa_gate(doc, check_4d=True, require_verified_evidence=True)
    findings = findings_from_tool_result("run_bim_qa_gate", qa_report)

    temp_findings = [f for f in findings if f.gate == "4d_sequencing"]
    assert temp_findings, "Expected Gate 5 4D finding for missing temporary works schedule"
    assert all(f.repairable is True for f in temp_findings), f"Gate 5 findings must be repairable: {temp_findings}"

    ev_findings = [f for f in findings if f.code in ("UNVERIFIED_EVIDENCE", "EVIDENCE_UNVERIFIED")]
    assert ev_findings, f"Expected UNVERIFIED_EVIDENCE when metadata.soil_bearing_source == ASSUMED_GEOTECH_DEFAULT; got {[f.code for f in findings]}"
    assert ev_findings[0].repairable is False


def test_coupler_wrench_clearance_and_usibd_loa30_default_tolerance():
    from copy import deepcopy
    from app.services.design.lod_sequencing_reality import (
        RealityCaptureRequest,
        SurveyPointSample,
        analyze_reality_capture_deviation,
    )
    from app.services.design.rebar_generator import ReinforcedColumnSpec, generate_reinforced_column
    from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix

    col = generate_reinforced_column(
        ReinforcedColumnSpec(
            assembly_id="cw-reg",
            include_couplers=True,
            has_structural_analysis_forces=True,
            required_ast_mm2=1200.0,
        )
    )
    ok_res = evaluate_reinforcement_validation_matrix(col["components"])
    cw_ok = [f for f in ok_res["findings"] if f["rule_id"] == "CONSTRUCTABILITY.COUPLER_WRENCH_CLEARANCE"]
    assert cw_ok and cw_ok[0]["status"] == "PASS"

    tight = deepcopy(col["components"])
    couplers = [c for c in tight if (c.get("universal") or {}).get("geometry", {}).get("profile") == "coupler"]
    assert len(couplers) >= 2
    couplers[1]["transform"]["position"] = list(couplers[0]["transform"]["position"])
    couplers[1]["transform"]["position"][0] += 0.035
    bad_res = evaluate_reinforcement_validation_matrix(tight)
    cw_bad = [f for f in bad_res["findings"] if f["rule_id"] == "CONSTRUCTABILITY.COUPLER_WRENCH_CLEARANCE"]
    assert cw_bad and cw_bad[0]["status"] == "FAIL" and cw_bad[0]["measured_value_mm"] < 25.0

    comp = {
        "id": "c1",
        "geometry": {"kind": "box", "size": [1.0, 1.0, 1.0]},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
    }
    pt = SurveyPointSample(point_id="p1", component_id="c1", x_m=0.520, y_m=0.0, z_m=0.0)
    rc_crit = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=[comp], survey_points=[pt], element_criticality="critical")
    )
    assert rc_crit["tolerance_mm"] == 15.0
    assert rc_crit["usibd_loa"]["target_loa"] == "LOA30"
    assert rc_crit["out_of_tolerance_count"] == 1

    rc_sec = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=[comp], survey_points=[pt], element_criticality="secondary")
    )
    assert rc_sec["tolerance_mm"] == 50.0
    assert rc_sec["usibd_loa"]["target_loa"] == "LOA20"
    assert rc_sec["out_of_tolerance_count"] == 0
