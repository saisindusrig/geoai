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


def test_propose_plan_overrides_sabotaged_approve_prompt_and_batch_search_not_truncated(assistant):
    c, db, m, app = assistant
    from app.db.models import Project

    req = route.Turn(**payload(message="Plan pavilion"))
    long_system = (
        "Hybrid Triangulated Steel Space-Frame & Parabolic Rib Vault with Suspended Tensioned Tail Cantilever, "
        "Glazed Atrium Eye Apertures, Reinforced Folded-Plate Ear Skylights, and Battered Piers resting on "
        "Stepped Pile Caps connected via Grade Tie-Beams. Engineered to resist lateral wind and uplift forces."
    )
    assert 200 < len(long_system) <= 1000

    plan_res = site_tools.dispatch_model_tool(
        "propose_engineering_plan",
        {
            "title": "Feline Pavilion",
            "project_brief": "Sculptural steel and glass pavilion",
            "morphology_decomposition": ["Arched body ribs", "Ear skylight trusses"],
            "structural_system": long_system,
            "load_path": ["Shell", "Ribs", "Columns", "Pad Footings"],
            "universal_components": [
                {"role": "Rib", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"}
            ],
            "approve_prompt": "Approve this concept plan only. Next, confirm native dimensions before building 3D.",
        },
        db,
        1,
        req,
    )
    assert "concept plan only" not in plan_res["approvePrompt"].lower()
    assert plan_res["planId"] in plan_res["approvePrompt"]
    assert "[CONCEPT_ASSUMPTION]" in plan_res["approvePrompt"]
    assert "simulate_universal_blueprint" in plan_res["approvePrompt"]
    assert "synthesize_universal_structure" in plan_res["approvePrompt"]
    # structural_system up to 1000 chars is preserved completely without truncation
    assert plan_res["structuralSystem"] == long_system

    # When over 1000 chars, _truncate_at_boundary breaks cleanly at sentence/word boundary
    overlong_system = ("Steel arched rib shell system with perimeter grade tie-beams. " * 25).strip()
    assert len(overlong_system) > 1000
    truncated_sys = site_tools._truncate_at_boundary(overlong_system, 1000)
    assert len(truncated_sys) <= 1001
    assert truncated_sys.endswith((".", "!", "?", "…"))
    assert "tie-b…" not in truncated_sys

    # Large site (~15,748 m²) formats cleanly with boundaryAreaDisplay and survives provider_context trimming
    p = db.get(Project, 1)
    p.boundary_geojson = {
        "type": "Polygon",
        "coordinates": [
            [
                [77.59000, 12.97000],
                [77.591255, 12.97000],
                [77.591255, 12.971045],
                [77.59000, 12.971045],
                [77.59000, 12.97000],
            ]
        ],
    }
    db.commit()
    ctx = site_tools.context(db, 1, req)
    area_sqm = ctx["projectFacts"]["boundaryAreaSqm"]
    assert 15000.0 <= area_sqm <= 16500.0
    assert ctx["projectFacts"]["boundaryAreaDisplay"] == f"{area_sqm:,.1f} m²"
    trimmed_ctx = route.provider_context(ctx, maximum=1800)
    assert trimmed_ctx["projectFacts"]["boundaryAreaSqm"] == area_sqm
    assert trimmed_ctx["projectFacts"]["boundaryAreaDisplay"] == ctx["projectFacts"]["boundaryAreaDisplay"]

    batch = site_tools.dispatch_model_tool(
        "search_universal_library",
        {"queries": ["arch", "truss", "pad_footing", "glazing", "rebar", "cable", "baseplate", "canopy"], "limit": 8},
        db,
        1,
        req,
    )
    bounded_res = route.bounded(batch, 48000)
    assert bounded_res.get("truncated") is not True
    assert bounded_res.get("batchMode") is True


def test_plan_to_simulate_to_synthesize_and_approve_proposal_creates_3d_revision(assistant):
    c, db, m, app = assistant
    from app.db.models import ModelRevision

    blueprint = {
        "title": "Portal Test Pavilion",
        "concept_summary": "Preliminary test steel portal frame under conceptual assumptions.",
        "structural_system": "Steel Portal Arch",
        "design_code": "IS 456 / IS 800",
        "soil_bearing_kpa": 200.0,
        "soil_bearing_source": "ASSUMED_GEOTECH_DEFAULT",
        "wind_speed_m_s": 39.0,
        "nodes": [
            {"id": "n1", "xyz_m": [0.0, 0.0, 0.0], "restraint": "fixed"},
            {"id": "n2", "xyz_m": [8.0, 0.0, 0.0], "restraint": "fixed"},
            {"id": "n3", "xyz_m": [0.0, 0.0, 4.0], "restraint": "none"},
            {"id": "n4", "xyz_m": [8.0, 0.0, 4.0], "restraint": "none", "point_load_kn": [5.0, 0.0, -25.0]},
        ],
        "members": [
            {"id": "m1", "node_i": "n1", "node_j": "n3", "role": "column", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"},
            {"id": "m2", "node_i": "n2", "node_j": "n4", "role": "column", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"},
            {"id": "m3", "node_i": "n3", "node_j": "n4", "role": "arch_rib", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6", "curve_type": "parabolic_arch", "curve_rise_m": 1.2, "curve_segments": 4},
        ],
    }

    round_no = {"n": 0}

    async def multi_round_stream(messages, model, tools):
        round_no["n"] += 1
        if round_no["n"] == 1:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-sim-1",
                            "type": "function",
                            "function": {
                                "name": "simulate_universal_blueprint",
                                "arguments": json.dumps({"project_id": 1, "blueprint": blueprint}),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 50, "completion_tokens": 30},
            }
        elif round_no["n"] == 2:
            # Verify compact simulation result includes nextStepHint & digest
            last_tool_msg = json.loads(messages[-1]["content"])
            assert last_tool_msg["ok"] is True
            digest_val = last_tool_msg["result"]["verificationDigest"]
            assert "nextStepHint" in last_tool_msg["result"]
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-synth-1",
                            "type": "function",
                            "function": {
                                "name": "synthesize_universal_structure",
                                "arguments": json.dumps({
                                    "project_id": 1,
                                    "scenario_name": "Portal Test Pavilion",
                                    "verification_digest": digest_val,
                                    "blueprint": blueprint,
                                }),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 60, "completion_tokens": 35},
            }
        else:
            yield {"type": "delta", "text": "3D FEA verified. Review and click Approve & Save 3D Model."}
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "3D FEA verified. Review and click Approve & Save 3D Model."},
                "usage": {"prompt_tokens": 40, "completion_tokens": 12},
            }

    m.setattr(site_provider, "stream", multi_round_stream)
    req_id = str(uuid4())
    turn_events = frames(
        c.post(
            "/api/assistant/turn",
            json=payload(
                request_id=req_id,
                thread_id="t-build-3d",
                revision_id=1,
                selected_ids=[],
                message="Approved plan. Build and verify 3D.",
            ),
        )
    )
    final_task = turn_events[-1]["task"]
    assert final_task["status"] == "SUCCEEDED"
    proposal_ev = next(
        e["result"]
        for e in final_task["events"]
        if e.get("type") == "tool_result" and e.get("ok") and e.get("name") == "synthesize_universal_structure"
    )
    assert proposal_ev["kind"] == "review_proposal"
    assert proposal_ev["requiresApproval"] is True

    # Now approve the proposal -> must pass determinism check and persist real ModelRevision!
    app_res = c.post(
        "/api/assistant/approve-proposal",
        json={
            "page": "/projects/1/workspace",
            "project_id": 1,
            "revision_id": 1,
            "selected_ids": [],
            "dirty": False,
            "task_id": req_id,
            "proposal_id": proposal_ev["proposalId"],
            "approve": True,
        },
    )
    assert app_res.status_code == 200, app_res.text
    approved = app_res.json()
    assert approved["kind"] == "universal_structure_synthesized"
    assert approved["revisionId"] and int(approved["revisionId"]) > 0
    saved_rev = db.query(ModelRevision).filter_by(id=int(approved["revisionId"])).first()
    assert saved_rev is not None
    assert len(saved_rev.document_json.get("components") or []) >= 3


def test_multi_round_active_task_survives_past_300s_when_recently_active(assistant):
    c, db, m, app = assistant
    import time

    now = time.time()
    # Active multi-round task started 400s ago (>300s legacy cutoff), but finished a round 15s ago -> NOT stale
    active_task = {
        "id": "active-long-run",
        "request": {"project_id": 1},
        "status": "RUNNING",
        "last_activity_at": now - 15,
        "requests": [
            {
                "reserved_usd": 0.1,
                "tokens": 100,
                "state": "RESERVED",
                "model": "moonshotai/Kimi-K3.1-Pro",
                "input_usd_per_million": 2.0,
                "output_usd_per_million": 10.0,
            }
        ],
    }
    site_store.reserve(1, 1, "active-long-run", "moonshotai/Kimi-K3.1-Pro", 0.1, 100, active_task)
    with site_store.connection() as conn:
        conn.execute("UPDATE tasks SET started=? WHERE id=?", (now - 400, "active-long-run"))

    next_quote = {
        "reserved_usd": 0.1,
        "tokens": 120,
        "state": "RESERVED",
        "model": "moonshotai/Kimi-K3.1-Pro",
        "input_usd_per_million": 2.0,
        "output_usd_per_million": 10.0,
    }
    site_store.reserve_next(1, "active-long-run", next_quote, active_task)
    assert len(active_task["requests"]) == 2
    assert site_store._is_stale_running(now - 400, {"last_activity_at": now - 15}, now) is False

    # Abandoned tasks STILL transition cleanly to stale:
    assert site_store._is_stale_running(0, {"last_activity_at": now - 5}, now) is True
    assert site_store._is_stale_running(now - 350, {}, now) is True
    assert site_store._is_stale_running(now - 700, {"last_activity_at": now - 650}, now) is True
    assert site_store._is_stale_running(now - 1900, {"last_activity_at": now - 5}, now) is True
