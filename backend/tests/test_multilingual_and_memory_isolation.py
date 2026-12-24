"""Wave 4 W4-M3 tests: multilingual unit parser, 4 regex bug fixes, routing, and Stage-1 memory isolation."""

from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.routes import site_assistant as assistant_route
from app.core.config import settings
from app.core.security import get_current_user, get_current_user_id
from app.db.models import AssistantDraftSession, Project, User
from app.db.session import get_db
from app.domain.site_workspace import ConfirmAssumptionInput, MemoryInput
from app.main import app
from app.services.assistant import site_provider, site_tools
from app.services.assistant.memory import MemoryService
from app.services.assistant.steel_intelligence import (
    SteelIntelligenceAdapter,
    _parse_steel_prompt_dimensions,
)
from app.services.assistant.studio_intelligence_adapters import _parse_dimensions_from_prompt
from app.services.assistant.unit_parser import (
    format_dual_unit,
    normalize_numeric_text,
    parse_areas,
    parse_dimension_pairs,
    parse_floor_count,
)
from app.services.design.semantic_intent import extract_numeric_parameters
from test_engineering_guidance import prepare
from test_site_workspace import site_db


# ---------------------------------------------------------------------------
# 1. All 4 "30 x 60 feet" regex bug fixes + multilingual / Indic digits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "prompt",
    [
        "Design a 30 x 60 feet warehouse",
        "Build 30 × 60 ft shed",
        "30 x 60 fit ka godam banao",
        "३० × ६० फीट का स्टील शेड",
        "30 × 60 అడుగులు ఇల్లు",
        "30 × 60 அடி கட்டிடம்",
        "30' x 60' industrial hall",
    ],
)
def test_all_four_30x60_feet_bugs_fixed_and_multilingual(prompt):
    # Bug 1: semantic_intent.extract_numeric_parameters
    sem = extract_numeric_parameters(prompt)
    assert sem["width_m"] == pytest.approx(9.144, abs=1e-4), prompt
    assert sem["depth_m"] == pytest.approx(18.288, abs=1e-4), prompt

    # Bug 2: steel_intelligence._parse_steel_prompt_dimensions
    steel_dims = _parse_steel_prompt_dimensions(prompt)
    assert steel_dims["footprint_width_m"] == pytest.approx(9.144, abs=1e-4), prompt
    assert steel_dims["footprint_depth_m"] == pytest.approx(18.288, abs=1e-4), prompt

    # Bug 4: studio_intelligence_adapters._parse_dimensions_from_prompt
    studio_dims = _parse_dimensions_from_prompt(prompt)
    assert studio_dims["width_m"] == pytest.approx(9.144, abs=1e-4), prompt
    assert studio_dims["depth_m"] == pytest.approx(18.288, abs=1e-4), prompt


def test_bug3_steel_intelligence_snippet_30x60_feet():
    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis(
        "Steel warehouse from uploaded drawing",
        ingested_artifacts=[
            {
                "attachment_id": "att-1",
                "sha256": "a" * 64,
                "provenance_tag": "CAD_PARSED",
                "extracted_facts": {"text_snippets": ["Warehouse footprint 30 x 60 feet"]},
            }
        ],
    )
    assert basis.footprint_width_m == pytest.approx(9.144, abs=1e-4)
    assert basis.footprint_depth_m == pytest.approx(18.288, abs=1e-4)


def test_indic_digits_decimals_areas_and_dual_unit_formatting():
    # Hindi, Telugu, Tamil, Kannada, Malayalam, Gujarati, Bengali, Punjabi digits
    assert normalize_numeric_text("३०,५ × ६०,५") == "30.5 × 60.5"
    assert normalize_numeric_text("౩౦ x ౬౦") == "30 x 60"
    assert normalize_numeric_text("௩௦ x ௬௦") == "30 x 60"
    assert normalize_numeric_text("೩೦ x ೬೦") == "30 x 60"
    assert normalize_numeric_text("൩൦ x ൬൦") == "30 x 60"
    assert normalize_numeric_text("૩૦ x ૬૦") == "30 x 60"
    assert normalize_numeric_text("৩০ x ৬০") == "30 x 60"
    assert normalize_numeric_text("੩੦ x ੬੦") == "30 x 60"

    pairs = parse_dimension_pairs("३०,५ × ६० फीट")
    assert len(pairs) == 1
    assert pairs[0].width_m == pytest.approx(30.5 * 0.3048, abs=1e-5)
    assert pairs[0].depth_m == pytest.approx(60.0 * 0.3048, abs=1e-5)

    assert parse_floor_count("३ मंजिला इमारत") == 3
    assert parse_floor_count("3 manzil ghar") == 3
    areas = parse_areas("1800 sq ft and 2 cent")
    assert areas[0].area_m2 == pytest.approx(1800 * (0.3048 ** 2), abs=1e-4)
    assert areas[1].area_m2 == pytest.approx(2 * 40.468564224, abs=1e-4)

    assert format_dual_unit((9.144, 18.288), "ft") == "30 × 60 ft (9.144 × 18.288 m)"
    assert format_dual_unit(9.144, "ft") == "30 ft (9.144 m)"


# ---------------------------------------------------------------------------
# 2. Language-Agnostic Capability & Session-State Routing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "msg",
    [
        "३० × ६० फीट स्टील शेड बनाओ",
        "30 × 60 అడుగులు ఇల్లు డిజైన్ చేయండి",
        "30 x 60 அடி கட்டிடம் வடிவமை",
        "30 x 60 fit ka warehouse design karo",
    ],
)
def test_language_agnostic_routing_keeps_studio_cad2d_and_generation_tools(msg):
    turn = assistant_route.Turn(
        request_id=str(uuid4()),
        message=msg,
        page="/projects/1/workspace",
        project_id=1,
    )
    names = {t["function"]["name"] for t in assistant_route.turn_tools(turn)}
    assert {
        "build_master_structure",
        "design_architecture_studio",
        "design_structural_studio",
        "cad2d_apply_commands",
        "analyze_site_context",
    }.issubset(names)
    assert "approve_project_concept" not in names
    assert "approve_pipeline_part" not in names


# ---------------------------------------------------------------------------
# 3. Live Stage-1 Project Memory, Retract, Confirm-Assumption & Isolation
# ---------------------------------------------------------------------------


@pytest.fixture
def memory_client(site_db, monkeypatch):
    prepare(site_db)
    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", False)
    monkeypatch.setattr(settings, "FIREBASE_AUTH_ENABLED", False)
    user1 = site_db.get(User, 1)
    if user1 is None:
        user1 = User(id=1, name="Owner", email="owner@struvocivil.local", role="admin", plan="admin")
        site_db.add(user1)
    if site_db.get(Project, 3) is None:
        site_db.add(Project(id=3, name="Second Project User 1", user_id=1, project_type="building"))
    site_db.commit()
    app.dependency_overrides[get_db] = lambda: site_db
    app.dependency_overrides[get_current_user_id] = lambda: 1
    app.dependency_overrides[get_current_user] = lambda: site_db.get(User, 1)
    with TestClient(app) as client:
        yield client, site_db
    app.dependency_overrides.clear()


def test_retract_and_confirm_assumption_atomic_idempotent_and_draft_stale(memory_client):
    client, db = memory_client
    svc = MemoryService()

    # 1. Creating an ASSUMPTION auto-populates rationale & confirmationRequirement
    assump = svc.create(
        db,
        1,
        1,
        MemoryInput(
            client_request_id="assump-sbc",
            content={
                "kind": "ASSUMPTION",
                "statement": "Soil SBC assumed at 150 kPa",
                "impact": "Controls footing size",
                "scope": "PROJECT",
            },
        ),
    )
    assert assump["status"] == "PROPOSED"
    assert assump["content"]["rationale"]
    assert assump["content"]["confirmationRequirement"]

    # Stage an open draft session to verify confirmation marks it STALE
    draft = AssistantDraftSession(
        id="drft-mem-stale-1",
        project_id=1,
        owner_user_id=1,
        studio_id="structural",
        target_scope="project_head",
        status="ACTIVE",
        current_version=1,
        source_snapshot_json={"project_id": 1},
    )
    db.add(draft)
    db.commit()

    # 2. Retract endpoint transitions ACCEPTED -> RETRACTED
    req = svc.create(
        db,
        1,
        1,
        MemoryInput(
            client_request_id="req-clear-h",
            content={
                "kind": "REQUIREMENT",
                "key": "clear.height",
                "constraint": {"operator": "MIN", "value": 8.0, "unit": "m"},
                "hardness": "HARD",
            },
        ),
    )
    svc.transition(db, 1, 1, req["id"], 1, "accept", "PROPOSED")
    ret_resp = client.post(
        f"/api/projects/1/memory/{req['id']}/versions/1/retract",
        json={"expectedStatus": "ACCEPTED"},
    )
    assert ret_resp.status_code == 200, ret_resp.text
    assert ret_resp.json()["status"] == "RETRACTED"

    # Re-retracting is idempotent (200 RETRACTED), while accepting a RETRACTED item fails with 409
    ret_again = client.post(
        f"/api/projects/1/memory/{req['id']}/versions/1/retract",
        json={"expectedStatus": "RETRACTED"},
    )
    assert ret_again.status_code == 200
    assert ret_again.json()["status"] == "RETRACTED"
    accept_retracted = client.post(
        f"/api/projects/1/memory/{req['id']}/versions/1/accept",
        json={"expectedStatus": "PROPOSED"},
    )
    assert accept_retracted.status_code == 409

    # 3. Confirm assumption atomically supersedes assumption, creates new USER_CONFIRMED requirement, marks draft STALE
    confirm_body = {
        "assumptionItemId": assump["id"],
        "assumptionVersion": 1,
        "confirmedValue": 220.0,
        "unit": "kPa",
        "clientRequestId": "confirm-sbc-1",
    }
    res1 = client.post("/api/projects/1/memory/confirm-assumption", json=confirm_body)
    assert res1.status_code == 200, res1.text
    confirmed = res1.json()
    assert confirmed["id"] != assump["id"]
    assert confirmed["status"] == "ACCEPTED"
    assert confirmed["content"]["kind"] == "REQUIREMENT"
    assert confirmed["content"]["source"] == "USER_CONFIRMED"
    assert confirmed["content"]["confirmedFromAssumptionId"] == assump["id"]
    assert confirmed["content"]["constraint"]["value"] == 220.0
    assert confirmed["content"]["constraint"]["unit"] == "kPa"

    # Assumption is now SUPERSEDED
    all_p1 = client.get("/api/projects/1/memory").json()["items"]
    assump_after = next(i for i in all_p1 if i["id"] == assump["id"])
    assert assump_after["status"] == "SUPERSEDED"

    # Open draft session was marked STALE
    db.expire_all()
    assert db.get(AssistantDraftSession, "drft-mem-stale-1").status == "STALE"

    # Idempotency check BEFORE transition: exact replay returns 200 with same versionId
    res_replay = client.post("/api/projects/1/memory/confirm-assumption", json=confirm_body)
    assert res_replay.status_code == 200
    assert res_replay.json()["versionId"] == confirmed["versionId"]

    # Same clientRequestId with different confirmedValue returns 409 IDEMPOTENCY_CONFLICT
    res_conflict = client.post(
        "/api/projects/1/memory/confirm-assumption",
        json={**confirm_body, "confirmedValue": 250.0},
    )
    assert res_conflict.status_code == 409
    assert res_conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"

    # Cross-user isolation: Project 2 (owned by user 2) returns 404
    assert client.get("/api/projects/2/memory").status_code == 404
    # Project-switch isolation: Project 3 (owned by user 1) sees zero items from Project 1
    p3_items = client.get("/api/projects/3/memory").json()["items"]
    assert p3_items == []


def test_assistant_turn_wires_accepted_memory_only_and_isolates_personal_preferences(
    memory_client, tmp_path, monkeypatch
):
    client, db = memory_client
    svc = MemoryService()

    # Accepted requirement on Project 1
    acc = svc.create(
        db,
        1,
        1,
        MemoryInput(
            client_request_id="p1-acc",
            content={
                "kind": "REQUIREMENT",
                "key": "bay.spacing",
                "constraint": {"operator": "EQ", "value": 6.0, "unit": "m"},
                "hardness": "HARD",
            },
        ),
    )
    svc.transition(db, 1, 1, acc["id"], 1, "accept", "PROPOSED")

    # Retracted requirement on Project 1 (must NOT be wired as active memory)
    ret = svc.create(
        db,
        1,
        1,
        MemoryInput(
            client_request_id="p1-ret",
            content={
                "kind": "REQUIREMENT",
                "key": "obsolete.width",
                "constraint": {"operator": "EQ", "value": 99.0, "unit": "m"},
                "hardness": "SOFT",
            },
        ),
    )
    svc.transition(db, 1, 1, ret["id"], 1, "accept", "PROPOSED")
    svc.retract(db, 1, 1, ret["id"], 1)

    # Set personal preferences (language/showDualUnits/bilingualDrawingLabels)
    pref_put = client.put(
        "/api/auth/preferences",
        json={
            "preferences": {
                "language": "hi",
                "showDualUnits": True,
                "bilingualDrawingLabels": True,
            }
        },
    )
    assert pref_put.status_code == 200
    assert client.get("/api/projects/1/memory").json()["items"]  # unchanged
    assert client.get("/api/projects/3/memory").json()["items"] == []

    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "hist.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 1.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def fake_catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(assistant_route.gemini, "available_assistant_models", fake_catalogue)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))

    captured_messages: list[dict] = []

    async def mock_stream(messages, model, tools, **kwargs):
        captured_messages.extend(messages)
        yield {"type": "delta", "text": "Noted."}
        yield {"type": "completion", "message": {"role": "assistant", "content": "Noted."}, "usage": {"prompt_tokens": 5, "completion_tokens": 2}}

    monkeypatch.setattr(site_provider, "stream", mock_stream)

    resp = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "३० × ६० फीट स्टील शेड बनाओ",
            "page": "/projects/1/workspace",
            "project_id": 1,
            "revision_id": 1,
            "selected_ids": [],
            "dirty": False,
        },
    )
    assert resp.status_code == 200
    user_msg = json.loads(captured_messages[-1]["content"])
    mem_ids = [m["id"] for m in user_msg["acceptedProjectMemory"]]
    assert acc["id"] in mem_ids
    assert ret["id"] not in mem_ids
    assert user_msg["parsedDimensionsSi"]["footprint_m"]["width_m"] == pytest.approx(9.144, abs=1e-4)
    assert user_msg["parsedDimensionsSi"]["footprint_m"]["depth_m"] == pytest.approx(18.288, abs=1e-4)
    assert user_msg["userPreferences"]["language"] == "hi"
    assert user_msg["userPreferences"]["bilingual_drawing_labels"] is True

    # Raw chat message must NEVER implicitly insert REQUIREMENT rows into Project Memory
    assert len(client.get("/api/projects/1/memory", params={"status": "ACCEPTED"}).json()["items"]) == 1
