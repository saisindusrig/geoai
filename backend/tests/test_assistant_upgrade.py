"""Tests for the Antigravity UI & Reliability Upgrade (Workstreams 1 & 2)."""
import copy
import json
import math
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.routes import site_assistant as route
from app.services.assistant import site_provider, site_store, site_tools
from app.domain.universal_blueprint import UniversalStructureBlueprint
from test_site_assistant import assistant, frames, payload
from test_site_workspace import site_db  # noqa: F401 - pytest fixture required by assistant fixture


def test_search_universal_library_batch_queries(assistant):
    c, db, m, app = assistant
    req = route.Turn(**payload(message="Search universal components"))
    res = site_tools.dispatch_model_tool(
        "search_universal_library",
        {
            "queries": [
                "arch",
                "truss",
                "pad_footing",
                "glazing",
                "rebar",
                "cable",
                "baseplate",
                "canopy",
            ],
            "limit": 20,
            "compact": True,
        },
        db,
        1,
        req,
    )
    assert res["batchMode"] is True
    assert res["queriesRun"] == [
        "arch",
        "truss",
        "pad_footing",
        "glazing",
        "rebar",
        "cable",
        "baseplate",
        "canopy",
    ]
    assert res["totalUnique"] >= 1
    assert isinstance(res["items"], list) and len(res["items"]) >= 1
    catalog_ids = [item.get("catalog_id") for item in res["items"]]
    # Deduplicated: no duplicate catalog_ids returned in batch
    assert len(catalog_ids) == len(set(catalog_ids))


def test_propose_engineering_plan_alias_normalization_and_limits(assistant):
    c, db, m, app = assistant
    # Replay Project 51 Task 3 failure shape: long project_brief (> 1500 chars),
    # long structural_system (> 160 chars), blank-string key "", sku/element aliases.
    long_brief = "Bespoke feline biomimetic cultural pavilion spanning 12m over sloped park terrain. " * 26
    assert len(long_brief) > 1500
    long_system = (
        "Hybrid Triangulated Steel Space-Frame & Parabolic Rib Vault with Suspended Tensioned Tail Cantilever, "
        "Glazed Atrium Apertures, Reinforced Folded-Plate Ear Skylights, and Battered Piers on Pile Caps."
    )
    assert len(long_system) > 160

    plan_args = {
        "title": "Feline Biomimetic Cultural Pavilion",
        "project_brief": long_brief,
        "morphology_decomposition": [
            "Parabolic steel spine ribs",
            "Triangulated space-frame ear skylights",
            "Cantilevered tail canopy",
        ],
        "structural_system": long_system,
        "load_path": ["Envelope", "Ribs", "Piers", "Pile Caps", "Soil"],
        "universal_components": [
            {
                "": "",
                "sku": "str_steel_hollow_section",
                "variant": "SHS-150X150X6",
                "element": "Primary arch rib",
                "notes": "Main spine vault rib",
                "extra_cost_hint": "steel-heavy",
            },
            {
                "part_id": "geo.foundation.pile_cap",
                "name": "Battered pier foundation",
                "description": "Resists uplift under ULS-4",
            },
        ],
        "design_code": "IS 456 / IS 800",
        "extra_unlisted_field": "ignored cleanly on plan",
    }
    validated = site_tools.ProposeEngineeringPlan.model_validate(plan_args)
    assert validated.universal_components[0].catalog_id == "str_steel_hollow_section"
    assert validated.universal_components[0].variant_id == "SHS-150X150X6"
    assert validated.universal_components[0].role == "Primary arch rib"
    assert "extra_cost_hint=steel-heavy" in validated.universal_components[0].rationale
    assert validated.universal_components[1].catalog_id == "geo.foundation.pile_cap"

    # Strictness MUST remain untouched on SimulateUniversalBlueprint, SynthesizeUniversalStructure, and UniversalStructureBlueprint
    with pytest.raises(ValidationError):
        site_tools.SimulateUniversalBlueprint.model_validate({"blueprint": {}, "unexpected": 1})
    with pytest.raises(ValidationError):
        site_tools.SynthesizeUniversalStructure.model_validate({"blueprint": {}, "unexpected": 1})
    with pytest.raises(ValidationError):
        UniversalStructureBlueprint.model_validate(
            {
                "title": "Test",
                "nodes": [{"id": "n1", "xyz_m": [0.0, 0.0, 0.0]}],
                "members": [],
                "extra_forbidden": True,
            }
        )
    with pytest.raises(ValidationError):
        UniversalStructureBlueprint.model_validate(
            {
                "title": "Test",
                "soil_bearing_kpa": math.nan,
                "nodes": [{"id": "n1", "xyz_m": [0.0, 0.0, 0.0]}],
                "members": [],
            }
        )


def test_provider_degeneration_guard(assistant):
    c, db, m, app = assistant

    async def degenerated(messages, model, tools):
        yield {
            "type": "completion",
            "message": {
                "role": "assistant",
                "content": "Sure{comma} I will{comma} do that{semi} right now{point} okay{colon} yes{comma}",
            },
            "usage": {"prompt_tokens": 20, "completion_tokens": 12},
        }

    m.setattr(site_provider, "stream", degenerated)
    events = frames(c.post("/api/assistant/turn", json=payload(message="Analyze this pavilion")))
    last_task = events[-1]["task"]
    assert last_task["status"] == "FAILED"
    assert last_task["error_code"] == "PROVIDER_DEGENERATION"

    # Also seed a legacy SUCCEEDED row in SQLite containing corrupted {comma} output AND system-prompt echo,
    # and verify the next turn filters those out when assembling provider history messages.
    legacy_bad_id = str(uuid4())
    site_store.reserve(
        1,
        1,
        legacy_bad_id,
        "zai-org/GLM-5.3-Flash",
        0.001,
        100,
        {
            "id": legacy_bad_id,
            "thread_id": "t-filter",
            "request": payload(request_id=legacy_bad_id, thread_id="t-filter", message="Legacy broken turn"),
            "status": "RUNNING",
            "events": [],
            "reply": "",
        },
    )
    site_store.finish(
        1,
        legacy_bad_id,
        {
            "id": legacy_bad_id,
            "thread_id": "t-filter",
            "request": payload(request_id=legacy_bad_id, thread_id="t-filter", message="Legacy broken turn"),
            "status": "SUCCEEDED",
            "events": [],
            "reply": "Bad{comma} tokens{comma} everywhere{semi} still{point} bad{comma}",
        },
    )

    seen_messages = []

    async def capture_clean(messages, model, tools):
        seen_messages.append(copy.deepcopy(messages))
        yield {"type": "delta", "text": "Clean follow-up"}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Clean follow-up"},
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        }

    m.setattr(site_provider, "stream", capture_clean)
    clean_events = frames(c.post("/api/assistant/turn", json=payload(thread_id="t-filter", message="Summarize status")))
    assert clean_events[-1]["task"]["status"] == "SUCCEEDED"
    flattened = json.dumps(seen_messages[0])
    assert "Legacy broken turn" not in flattened
    assert "{comma}" not in flattened


def test_plan_to_build_memory_handoff(assistant):
    c, db, m, app = assistant
    tid = "thread-handoff-01"

    async def round_plan(messages, model, tools):
        if tools:
            plan_payload = {
                "title": "Feline Pavilion",
                "project_brief": "Sculptural pavilion concept",
                "morphology_decomposition": ["Arch ribs", "Ear skylights"],
                "structural_system": "Triangulated Steel Arch",
                "load_path": ["Envelope", "Arch Ribs", "Footings"],
                "universal_components": [
                    {"role": "Arch rib", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"}
                ],
            }
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-plan-1",
                            "type": "function",
                            "function": {"name": "propose_engineering_plan", "arguments": json.dumps(plan_payload)},
                        }
                    ],
                },
                "usage": {"prompt_tokens": 15, "completion_tokens": 10},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Plan ready for approval."},
                "usage": {"prompt_tokens": 15, "completion_tokens": 6},
            }

    m.setattr(site_provider, "stream", round_plan)
    turn1 = frames(
        c.post(
            "/api/assistant/turn",
            json=payload(thread_id=tid, message="Design a cat-shaped pavilion and draft an Engineering Plan"),
        )
    )
    assert turn1[-1]["task"]["status"] == "SUCCEEDED"
    assert any(ev.get("type") == "engineering_plan" for ev in turn1[-1]["task"]["events"])

    captured_turn2_msgs = []

    async def turn2_build(messages, model, tools):
        captured_turn2_msgs.append(copy.deepcopy(messages))
        yield {"type": "delta", "text": "Proceeding with approved plan."}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Proceeding with approved plan."},
            "usage": {"prompt_tokens": 20, "completion_tokens": 6},
        }

    m.setattr(site_provider, "stream", turn2_build)
    turn2 = frames(
        c.post(
            "/api/assistant/turn",
            json=payload(thread_id=tid, message="Approved plan for Cat Pavilion. Build and verify 3D model."),
        )
    )
    assert turn2[-1]["task"]["status"] == "SUCCEEDED"
    assistant_msgs = [msg["content"] for msg in captured_turn2_msgs[0] if msg["role"] == "assistant"]
    assert assistant_msgs
    parsed = json.loads(assistant_msgs[-1])
    assert parsed["historical_engineering_plan"]["title"] == "Feline Pavilion"
    assert parsed["historical_engineering_plan"]["universalComponents"][0]["catalog_id"] == "str_steel_hollow_section"


def test_soft_thread_isolation_preserves_immutable_accounting(assistant):
    c, db, m, app = assistant

    async def ok_stream(messages, model, tools):
        yield {"type": "delta", "text": "Thread reply"}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Thread reply"},
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    m.setattr(site_provider, "stream", ok_stream)
    frames(c.post("/api/assistant/turn", json=payload(thread_id="thread-a", message="First topic")))
    frames(c.post("/api/assistant/turn", json=payload(thread_id="thread-b", message="Second topic")))

    snap_before = site_store.snapshot(1)
    assert snap_before["daily_requests"] == 2
    assert snap_before["accounted_usd"] > 0

    threads_before = c.get("/api/assistant/threads?project_id=1").json()["threads"]
    assert {t["thread_id"] for t in threads_before} == {"thread-a", "thread-b"}

    hist_a = c.get("/api/assistant/history?project_id=1&thread_id=thread-a").json()["tasks"]
    hist_b = c.get("/api/assistant/history?project_id=1&thread_id=thread-b").json()["tasks"]
    assert len(hist_a) == 1 and hist_a[0]["request"]["message"] == "First topic"
    assert len(hist_b) == 1 and hist_b[0]["request"]["message"] == "Second topic"

    arch_res = c.post("/api/assistant/threads/thread-a/archive?project_id=1").json()
    assert arch_res["archivedCount"] >= 1
    assert arch_res["accountingPreserved"] is True

    # Archived thread hidden from active listing & default history, unless include_archived=true
    threads_after = c.get("/api/assistant/threads?project_id=1").json()["threads"]
    assert [t["thread_id"] for t in threads_after] == ["thread-b"]
    hist_active = c.get("/api/assistant/history?project_id=1").json()["tasks"]
    assert [t["request"]["thread_id"] for t in hist_active] == ["thread-b"]
    hist_with_archived = c.get("/api/assistant/history?project_id=1&include_archived=true").json()["tasks"]
    assert {t["request"]["thread_id"] for t in hist_with_archived} == {"thread-a", "thread-b"}

    # Critical accounting invariant: archiving NEVER deletes tasks or reduces spent/daily counters
    snap_after = site_store.snapshot(1)
    assert snap_after["daily_requests"] == snap_before["daily_requests"]
    assert snap_after["accounted_usd"] == snap_before["accounted_usd"]
    assert snap_after["accounted_daily_tokens"] == snap_before["accounted_daily_tokens"]


def test_history_strips_raw_viewport_image(assistant):
    c, db, m, app = assistant

    async def ok_stream(messages, model, tools):
        yield {"type": "delta", "text": "Drawing inspected"}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Drawing inspected"},
            "usage": {"prompt_tokens": 12, "completion_tokens": 4},
        }

    m.setattr(site_provider, "stream", ok_stream)
    huge_viewport = "data:image/jpeg;base64," + ("A" * 120000)
    huge_drawing = "data:image/jpeg;base64," + ("B" * 90000)
    compact_thumb = "data:image/jpeg;base64,MINI_THUMB_123"

    r = c.post(
        "/api/assistant/turn",
        json=payload(
            thread_id="thread-img",
            message="Inspect drawing",
            viewport_image=huge_viewport,
            attached_image=huge_drawing,
            attached_image_name="cat_pavilion.webp",
            attached_image_thumb=compact_thumb,
        ),
    )
    events = frames(r)
    assert events[-1]["task"]["status"] == "SUCCEEDED"

    hist = c.get("/api/assistant/history?project_id=1&thread_id=thread-img").json()["tasks"]
    assert len(hist) == 1
    persisted_req = hist[0]["request"]
    assert persisted_req["viewport_image"] is None
    assert persisted_req["attached_image"] is None
    assert persisted_req["attached_image_thumb"] == compact_thumb
    assert persisted_req["attached_image_name"] == "cat_pavilion.webp"
    # Ensure approve_proposal strict Turn validation still succeeds on persisted request
    validated_turn = route.Turn.model_validate(persisted_req)
    assert validated_turn.project_id == 1
