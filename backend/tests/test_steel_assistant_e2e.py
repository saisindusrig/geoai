"""Black-box end-to-end acceptance tests for Milestone M5:
Non-Engineer AI Assistant Intelligence Layer, Zero-Jargon Linter,
SteelIntelligenceAdapter, Governance/Self-Healing Wiring & Deliverables.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import site_assistant as route
from app.core.config import settings
from app.core.security import get_current_user_id
from app.db.session import get_db
from app.services.assistant import site_provider, site_tools
from app.services.design.deliverables_package import build_synchronized_deliverables_package
from app.services.governance.models import GovernanceReport, ImmutableUserConstraints
from app.services.governance.solver_guard import SolverIsolationError
from test_engineering_guidance import prepare
from test_site_workspace import site_db


SHA_SKETCH = "c" * 64
SHA_MESH = "d" * 64


def _to_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    return dict(obj.__dict__)


# ---------------------------------------------------------------------------
# 1. DisciplineIntelligenceAdapter Protocol & Registration
# ---------------------------------------------------------------------------


def test_discipline_adapter_protocol_and_steel_registration():
    from app.services.assistant.discipline_intelligence import (
        DisciplineIntelligenceAdapter,
        get_discipline_adapter,
    )
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    adapter = SteelIntelligenceAdapter()
    assert isinstance(adapter, DisciplineIntelligenceAdapter)
    registered = get_discipline_adapter("steel")
    assert isinstance(registered, SteelIntelligenceAdapter)


# ---------------------------------------------------------------------------
# 2. Site GPS / City Wind & Seismic Auto-Inference + Archetype Selection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "city,lat,lng,expected_vb,expected_zone",
    [
        ("Pune", 18.5204, 73.8567, 44.0, "III"),
        ("Chennai", 13.0827, 80.2707, 50.0, "III"),
        ("Bengaluru", 12.9716, 77.5946, 33.0, "II"),
        ("Delhi", 28.6139, 77.2090, 47.0, "IV"),
    ],
)
def test_site_gps_city_wind_seismic_and_assumed_sbc_inference(
    city: str, lat: float, lng: float, expected_vb: float, expected_zone: str
):
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis(
        prompt=f"30m x 18m warehouse in {city} with 10t overhead crane",
        site_context={"city": city, "center_lat": lat, "center_lng": lng},
        ingested_artifacts=[],
    )
    b = _to_dict(basis)
    assert float(b.get("basic_wind_speed_ms") or b.get("vb_ms")) == pytest.approx(expected_vb, abs=0.5)
    assert str(b.get("seismic_zone")).upper() == expected_zone
    assert "ASSUMED" in json.dumps(b, default=str).upper()
    assert "peb" in str(b.get("archetype")).lower() or "warehouse" in str(b.get("archetype")).lower() or "industrial" in str(b.get("archetype")).lower()


# ---------------------------------------------------------------------------
# 3. Zero-Jargon Linter & Plain-English Clarification Questions
# ---------------------------------------------------------------------------


def test_jargon_linter_blocks_technical_jargon_and_allows_plain_english():
    from app.services.assistant.jargon_linter import lint_plain_english
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    forbidden_samples = [
        "Please confirm the LTB factor C1 for the rafter.",
        "Check bolt prying force Q in the end-plate.",
        "Verify lambda_LT and λLT slenderness before proceeding.",
        "Do you need a panel zone doubler plate for Vpz?",
        "Confirm development length Ld for anchor bars.",
        "Choose buckling class a or c per Perry-Robertson.",
        "Enable Timoshenko shear factor and Bredt-Batho torsion.",
        "Use von Karman effective width with gamma_m0 = 1.10.",
        "Check CCD cone breakout with hsfg bolts and slab base.",
    ]
    for sample in forbidden_samples:
        res = lint_plain_english(sample)
        assert res.passed is False, f"Expected jargon linter to reject: {sample}"
        assert len(res.violations) >= 1

    plain_samples = [
        "Will you have an overhead crane inside? (None / 5t / 10t / 20t)",
        "How tall should the clear inside height be? (6m / 8m / 10m)",
        "Should the building have metal walls vs open shelter?",
        "We automatically used the local wind/earthquake zone for Pune and assumed typical firm soil.",
    ]
    for sample in plain_samples:
        res = lint_plain_english(sample)
        assert res.passed is True, f"Expected plain English to pass: {sample} ({res.violations})"
        assert res.violations == []

    # Missing decisions on ambiguous prompt must yield 2-4 plain-English questions passing the linter
    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis(
        prompt="Build a 30m by 18m steel storage shed in Pune",
        site_context={"city": "Pune", "center_lat": 18.52, "center_lng": 73.85},
        ingested_artifacts=[],
    )
    questions = adapter.detect_missing_decisions(basis, [])
    assert 2 <= len(questions) <= 4
    for q in questions:
        qd = _to_dict(q)
        q_text = f"{qd.get('question', '')} {' '.join(str(o) for o in (qd.get('options') or []))}"
        assert lint_plain_english(q_text).passed is True


# ---------------------------------------------------------------------------
# 4. Deterministic Pipeline, Self-Healing, Constraints & Readiness Caps
# ---------------------------------------------------------------------------


def test_steel_pipeline_verified_and_attachment_readiness_caps():
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    adapter = SteelIntelligenceAdapter()
    constraints = ImmutableUserConstraints(
        footprint_width_m=20.0,
        footprint_depth_m=30.0,
        clear_eave_height_m=8.0,
        crane_capacity_t=10.0,
        enclosed=True,
    )

    # Case A: Verified site/geotech inputs -> COMPUTATIONALLY_VERIFIED (never PROFESSIONALLY_APPROVED)
    verified_basis = adapter.infer_design_basis(
        prompt="20m x 30m steel PEB warehouse in Pune with 8m clear height and 10t overhead crane, confirmed soil SBC 220 kPa",
        site_context={
            "city": "Pune",
            "center_lat": 18.52,
            "center_lng": 73.85,
            "soil_sbc_kpa": 220.0,
            "soil_sbc_provenance": "SITE_DATA",
        },
        ingested_artifacts=[],
    )
    pkg = adapter.execute_deterministic_pipeline(verified_basis, constraints)
    doc = pkg.document if hasattr(pkg, "document") else pkg["document"]
    gov_raw = (doc.get("metadata") or {}).get("governance")
    assert gov_raw is not None
    gov = GovernanceReport.model_validate(gov_raw)
    assert gov.readiness_state == "COMPUTATIONALLY_VERIFIED"
    assert gov.readiness_state != "PROFESSIONALLY_APPROVED"
    assert len(gov.audit_entries) >= 1
    assert gov.independent_verification is not None and gov.independent_verification.passed is True

    # Constraints preserved in final package
    pkg_d = _to_dict(pkg)
    dims = pkg_d.get("resolved_dimensions") or (doc.get("metadata") or {}).get("design_spec", {}).get("dimensions") or {}
    if "width_m" in dims:
        assert float(dims["width_m"]) >= 20.0
    if "depth_m" in dims:
        assert float(dims["depth_m"]) >= 30.0

    # Case B: GEOMETRY_REFERENCE_ONLY mesh attachment caps readiness at CONCEPTUAL/PRELIMINARY
    mesh_basis = adapter.infer_design_basis(
        prompt="Build steel warehouse matching attached 3D mesh envelope in Pune",
        site_context={"city": "Pune", "soil_sbc_kpa": 220.0, "soil_sbc_provenance": "SITE_DATA"},
        ingested_artifacts=[
            {
                "attachment_id": "att-mesh-1",
                "sha256": SHA_MESH,
                "detected_format": "glb",
                "provenance_tag": "GEOMETRY_REFERENCE_ONLY",
                "readiness_cap": "PRELIMINARY",
                "quarantined": False,
                "extracted_facts": {"bounds_m": [20.0, 30.0, 8.5]},
            }
        ],
    )
    pkg_mesh = adapter.execute_deterministic_pipeline(mesh_basis, constraints)
    doc_mesh = pkg_mesh.document if hasattr(pkg_mesh, "document") else pkg_mesh["document"]
    gov_mesh = GovernanceReport.model_validate((doc_mesh.get("metadata") or {})["governance"])
    assert gov_mesh.readiness_state in ("CONCEPTUAL", "PRELIMINARY")

    # Case C: IMAGE_ESTIMATED attachment caps readiness at PRELIMINARY and propagates SHA-256
    img_basis = adapter.infer_design_basis(
        prompt="Build steel warehouse from this hand sketch",
        site_context={"city": "Pune", "soil_sbc_kpa": 220.0, "soil_sbc_provenance": "SITE_DATA"},
        ingested_artifacts=[
            {
                "attachment_id": "att-img-1",
                "sha256": SHA_SKETCH,
                "detected_format": "png",
                "provenance_tag": "IMAGE_ESTIMATED",
                "readiness_cap": "PRELIMINARY",
                "quarantined": False,
                "extracted_facts": {"width_m": 20.0, "depth_m": 30.0},
            }
        ],
    )
    pkg_img = adapter.execute_deterministic_pipeline(img_basis, constraints)
    doc_img = pkg_img.document if hasattr(pkg_img, "document") else pkg_img["document"]
    gov_img = GovernanceReport.model_validate((doc_img.get("metadata") or {})["governance"])
    assert gov_img.readiness_state in ("CONCEPTUAL", "PRELIMINARY")
    all_shas = {inp.source_sha256 for e in gov_img.audit_entries for inp in e.inputs if inp.source_sha256}
    assert SHA_SKETCH in all_shas


# ---------------------------------------------------------------------------
# 5. Dual-Audience Output (Owner Summary + Engineer Deliverables)
# ---------------------------------------------------------------------------


def test_format_dual_audience_output_owner_plain_english_and_engineer_deliverables():
    from app.services.assistant.jargon_linter import lint_plain_english
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis(
        prompt="24m x 30m warehouse in Pune with 8m clear height",
        site_context={"city": "Pune", "center_lat": 18.52, "center_lng": 73.85},
        ingested_artifacts=[],
    )
    constraints = ImmutableUserConstraints(footprint_width_m=24.0, footprint_depth_m=30.0, clear_eave_height_m=8.0)
    pkg = adapter.execute_deterministic_pipeline(basis, constraints)
    report = adapter.format_dual_audience_output(pkg)
    rd = _to_dict(report)

    owner = rd.get("owner_summary") or rd.get("ownerSummary")
    eng = rd.get("engineer_deliverables") or rd.get("engineerDeliverables")
    assert isinstance(owner, dict)
    assert isinstance(eng, dict)

    owner_text = json.dumps(owner, default=str)
    assert lint_plain_english(owner_text).passed is True
    assert owner.get("readiness_state") or owner.get("readiness_badge")
    assert owner.get("assumed_inputs") or "assumed" in owner_text.lower()
    assert "sign" in owner_text.lower() or "licensed" in owner_text.lower() or "engineer" in owner_text.lower()

    assert len(eng.get("audit_entries") or []) >= 1
    assert eng.get("piece_mark_bom") is not None
    assert "ifc" in json.dumps(eng, default=str).lower()
    assert "nc1" in json.dumps(eng, default=str).lower() or "dstv" in json.dumps(eng, default=str).lower()


# ---------------------------------------------------------------------------
# 6. End-to-End Tools, Deliverables & Assistant /turn Integration
# ---------------------------------------------------------------------------


@pytest.fixture
def steel_assistant_client(site_db, tmp_path, monkeypatch):
    prepare(site_db)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "history.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_db] = lambda: site_db
    app.dependency_overrides[get_current_user_id] = lambda: 1

    async def catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(route.gemini, "available_assistant_models", catalogue)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))
    with TestClient(app) as client:
        yield client, site_db, monkeypatch


def test_prompts_solver_guard_deliverables_and_assistant_turn_e2e(steel_assistant_client):
    from app.services.assistant import prompts
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter

    client, db, monkeypatch = steel_assistant_client

    # Prompts include Steel & zero-jargon guidance
    sys_prompt = getattr(prompts, "SYSTEM", "")
    assert "steel" in sys_prompt.lower() or "peb" in sys_prompt.lower()

    # Tool registry exposes design_steel_structure (or unified steel path) and blocks LLM-forged UR/approval
    assert "design_steel_structure" in site_tools.REGISTRY
    turn_req = route.Turn(
        request_id=str(uuid4()),
        message="Design a 24m x 30m PEB warehouse in Pune",
        page="/projects/1/workspace",
        project_id=1,
        revision_id=1,
    )
    with pytest.raises((SolverIsolationError, ValueError)):
        site_tools.execute(
            "design_steel_structure",
            {"prompt": "24m x 30m PEB warehouse", "ur_max": 0.42, "readiness_state": "PROFESSIONALLY_APPROVED"},
            db,
            1,
            turn_req,
        )

    # Deliverables package propagates governance & .nc1 status
    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis("24m x 30m warehouse in Pune", {"city": "Pune"}, [])
    pkg = adapter.execute_deterministic_pipeline(basis, ImmutableUserConstraints(footprint_width_m=24.0, footprint_depth_m=30.0))
    doc = pkg.document if hasattr(pkg, "document") else pkg["document"]
    deliv = build_synchronized_deliverables_package(doc, include_binary_exports=False)
    assert "governance" in deliv
    assert "dstv_nc1_status" in deliv or "nc1" in json.dumps(deliv.get("exports_summary") or deliv, default=str).lower()

    # Mocked LLM calling design_steel_structure via POST /api/assistant/turn
    async def mock_steel_turn(messages, model, tools):
        if tools:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Running deterministic steel warehouse design.",
                    "tool_calls": [
                        {
                            "id": "steel-1",
                            "type": "function",
                            "function": {
                                "name": "design_steel_structure",
                                "arguments": json.dumps(
                                    {
                                        "prompt": "24m x 30m PEB warehouse in Pune with 8m clear height",
                                        "width_m": 24.0,
                                        "depth_m": 30.0,
                                        "eave_height_m": 8.0,
                                        "city": "Pune",
                                    }
                                ),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            }
        else:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Your 24m x 30m steel warehouse design is ready for review.",
                },
                "usage": {"prompt_tokens": 12, "completion_tokens": 10},
            }

    monkeypatch.setattr(site_provider, "stream", mock_steel_turn)
    resp = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "Design a 24m x 30m steel warehouse in Pune with 8m clear height",
            "page": "/projects/1/workspace",
            "project_id": 1,
            "revision_id": 1,
        },
    )
    assert resp.status_code == 200, resp.text
    events = [json.loads(line[6:]) for line in resp.text.split("\n\n") if line.startswith("data: ")]
    tool_results = [ev for ev in events if ev.get("type") == "tool_result"]
    assert len(tool_results) >= 1
    assert tool_results[0]["ok"] is True
    assert events[-1]["task"]["status"] == "SUCCEEDED"


def test_ask_engineering_clarification_tool_rejects_jargon(steel_assistant_client):
    from app.services.assistant.jargon_linter import JargonLintError

    _client, db, _monkeypatch = steel_assistant_client
    turn_req = route.Turn(
        request_id=str(uuid4()),
        message="Design a steel warehouse",
        page="/projects/1/workspace",
        project_id=1,
        revision_id=1,
    )
    jargon_args = {
        "project_id": 1,
        "title": "Confirm framing assumptions",
        "context_summary": "Need confirmation on prying factor C1 and panel zone Vpz.",
        "detected_ambiguities": ["unclear roof pitch"],
        "questions": [
            {
                "id": "q1",
                "question": "Should we use Perry-Robertson buckling class c and lambda_LT?",
                "why_it_matters": "Controls LTB capacity.",
                "options": ["Option A", "Option B"],
                "recommended_index": 0,
            }
        ],
        "next_action_after_answers": "design_steel_structure",
    }
    with pytest.raises((JargonLintError, ValueError)):
        site_tools.execute("ask_engineering_clarification", jargon_args, db, 1, turn_req)


def test_steel_pipeline_failing_then_repaired_preserves_immutable_constraints(monkeypatch):
    from app.services.assistant import steel_intelligence as si

    adapter = si.SteelIntelligenceAdapter()
    constraints = ImmutableUserConstraints(
        footprint_width_m=24.0,
        footprint_depth_m=30.0,
        clear_eave_height_m=8.0,
        crane_capacity_t=10.0,
        enclosed=True,
    )
    basis = adapter.infer_design_basis(
        prompt="24m x 30m PEB warehouse in Pune with 8m clear height and 10t crane, confirmed SBC 220 kPa",
        site_context={"city": "Pune", "soil_sbc_kpa": 220.0, "soil_sbc_provenance": "SITE_DATA"},
        ingested_artifacts=[],
    )

    # Force initial pass (E250BR) to fail Gate 1 overstress once so BoundedSelfHealingLoop triggers repair
    orig_eval = si.evaluate_math_to_bim_gates
    calls = {"count": 0}

    def fail_first_eval(doc, *, require_completeness=True):
        calls["count"] += 1
        res = orig_eval(doc, require_completeness=require_completeness)
        if calls["count"] == 1:
            res = dict(res)
            res["passed"] = False
            res["gate1_locked"] = True
            res["max_ur"] = 1.24
            res["violations"] = [{"code": "GATE1_OVERSTRESS", "severity": "critical", "message": "Initial grade UR 1.24 > 1.0"}]
        return res

    monkeypatch.setattr(si, "evaluate_math_to_bim_gates", fail_first_eval)

    pkg = adapter.execute_deterministic_pipeline(basis, constraints)
    assert pkg.repair_result is not None
    assert pkg.repair_result.converged is True
    assert pkg.repair_result.iterations_used >= 1
    assert pkg.repair_result.iterations_used <= 4
    assert pkg.escalation is None
    assert pkg.governance.readiness_state == "COMPUTATIONALLY_VERIFIED"

    # ImmutableUserConstraints MUST be preserved across the repair cycle
    dims = pkg.resolved_dimensions or (pkg.document.get("metadata") or {}).get("design_spec", {}).get("dimensions") or {}
    assert float(dims.get("width_m", 0.0)) >= 24.0
    assert float(dims.get("depth_m", 0.0)) >= 30.0
    assert float(dims.get("clear_eave_height_m", dims.get("eave_height_m", dims.get("height_m", 0.0)))) >= 8.0
    assert float(pkg.repair_result.final_state.get("crane_capacity_t", 0.0)) >= 10.0
    assert pkg.repair_result.final_state.get("enclosed") is True


def test_format_dual_audience_output_handles_escalation_report_and_lints_jargon():
    from app.services.assistant.jargon_linter import JargonLintError
    from app.services.assistant.steel_intelligence import SteelIntelligenceAdapter
    from app.services.governance.models import EscalationOption, EscalationReport

    adapter = SteelIntelligenceAdapter()
    basis = adapter.infer_design_basis(
        prompt="24m x 30m enclosed PEB warehouse in Pune with 8m clear height and no crane, confirmed SBC 220 kPa",
        site_context={"city": "Pune", "soil_sbc_kpa": 220.0, "soil_sbc_provenance": "SITE_DATA"},
        ingested_artifacts=[],
    )
    pkg = adapter.execute_deterministic_pipeline(basis)

    clean_escalation = EscalationReport(
        escalated=True,
        reason_plain_english="Could not satisfy strength limits automatically without changing your building size or crane choice.",
        violated_or_blocked_checks=["GATE1_OVERSTRESS"],
        preserved_constraints=["24.0 m width", "30.0 m length", "8.0 m clear height"],
        safe_options=[
            EscalationOption(
                option_id="opt_1",
                title="Add an intermediate interior column line",
                plain_english_explanation="Splitting the 24 m span into two 12 m bays keeps your full floor space while reducing frame weight.",
                patch_hint={"bay_split": 2},
            )
        ],
    )
    pkg_with_esc = pkg.model_copy(update={"escalation": clean_escalation})
    dual = adapter.format_dual_audience_output(pkg_with_esc, project_id=1)
    assert dual.escalation is not None
    assert dual.escalation.escalated is True
    assert dual.escalation.reason_plain_english == clean_escalation.reason_plain_english
    assert len(dual.escalation.safe_options) == 1
    assert "safe options" in dual.owner_summary.safety_status_plain.lower()

    # Forbidden jargon in reason_plain_english, safe_options.title, or safe_options.plain_english_explanation must be caught
    bad_reason = clean_escalation.model_copy(
        update={"reason_plain_english": "Beam LTB C1 factor and prying force exceeded limits."}
    )
    with pytest.raises(JargonLintError):
        adapter.format_dual_audience_output(pkg.model_copy(update={"escalation": bad_reason}), project_id=1)

    bad_title = clean_escalation.model_copy(
        update={
            "safe_options": [
                EscalationOption(
                    option_id="opt_bad_title",
                    title="Increase panel zone Vpz doubler plate",
                    plain_english_explanation="Makes the joint stronger without moving walls.",
                )
            ]
        }
    )
    with pytest.raises(JargonLintError):
        adapter.format_dual_audience_output(pkg.model_copy(update={"escalation": bad_title}), project_id=1)

    bad_expl = clean_escalation.model_copy(
        update={
            "safe_options": [
                EscalationOption(
                    option_id="opt_bad_expl",
                    title="Use deeper roof rafters",
                    plain_english_explanation="Reduces Perry-Robertson lambda_LT slenderness under wind.",
                )
            ]
        }
    )
    with pytest.raises(JargonLintError):
        adapter.format_dual_audience_output(pkg.model_copy(update={"escalation": bad_expl}), project_id=1)


def test_design_steel_structure_proposal_returns_engineering_clarification_when_needed(steel_assistant_client):
    from app.services.assistant.steel_intelligence import validate_clarification_questions_plain_english

    _client, db, _monkeypatch = steel_assistant_client
    turn_req = route.Turn(
        request_id=str(uuid4()),
        message="Build a steel warehouse",
        page="/projects/1/workspace",
        project_id=1,
        revision_id=1,
    )
    res = site_tools.proposal(
        "design_steel_structure",
        {
            "project_id": 1,
            "prompt": "Build a steel warehouse",
            "ask_clarification_if_needed": True,
        },
        db,
        1,
        turn_req,
    )
    assert res["kind"] == "engineering_clarification"
    assert res["clarificationRequired"] is True
    assert res["requiresApproval"] is False
    assert res.get("clarificationId")
    assert isinstance(res.get("questions"), list) and len(res["questions"]) >= 1
    assert validate_clarification_questions_plain_english(
        res["questions"],
        title=res.get("title"),
        context_summary=res.get("contextSummary"),
        detected_ambiguities=res.get("detectedAmbiguities"),
    ) == []


def test_design_steel_structure_persists_matching_document_identity_for_workspace(steel_assistant_client):
    from types import SimpleNamespace
    from app.api.routes.model_revisions import revision_out
    from app.db.models import ModelRevision, Project
    from app.services.assistant.draft_service import AssistantDraftService

    _client, db, _monkeypatch = steel_assistant_client
    project = db.get(Project, 1)
    assert project is not None

    turn_req = route.Turn(
        request_id=str(uuid4()),
        message="Design a 24m x 48m enclosed steel PEB warehouse with 8m eave height and no crane",
        page="/projects/1/workspace",
        project_id=1,
        revision_id=1,
    )
    res = site_tools.execute(
        "design_steel_structure",
        {
            "project_id": 1,
            "prompt": turn_req.message,
            "width_m": 24.0,
            "depth_m": 48.0,
            "eave_height_m": 8.0,
            "enclosed": True,
            "ask_clarification_if_needed": False,
        },
        db,
        1,
        turn_req,
    )
    assert res["saved"] is False
    assert res.get("draftId") and res.get("packageHash")
    accepted = AssistantDraftService().accept_draft(
        db,
        1,
        res["draftId"],
        client_request_id=f"accept-{uuid4().hex[:12]}",
        target="project_head",
        expected_package_hash=res["packageHash"],
        include_execution_result=True,
    )
    rev_id = accepted["modelRevisionId"]
    scen_id = accepted["_executionResult"]["scenarioId"]
    rev = db.get(ModelRevision, rev_id)
    assert rev is not None
    assert rev.document_json["schema_version"] == 1
    assert rev.document_json["project_id"] == project.id
    assert rev.document_json["scenario_id"] == scen_id
    assert rev.document_json["project_type"] == project.project_type
    assert isinstance(rev.document_json.get("origin"), dict)

    # Backfill missing scenario_id on older revisions without masking explicit mismatches
    missing_scen = SimpleNamespace(
        id=99,
        project_id=3,
        design_scenario_id=14,
        revision_number=1,
        source="design_steel_structure",
        prompt=None,
        user_id=1,
        created_at=None,
        document_json={"project_id": 3, "components": []},
    )
    out = revision_out(missing_scen)
    assert out["document"]["project_id"] == 3
    assert out["document"]["scenario_id"] == 14
    assert out["document"]["schema_version"] == 1

    mismatch = SimpleNamespace(
        id=100,
        project_id=3,
        design_scenario_id=14,
        revision_number=1,
        source="manual_edit",
        prompt=None,
        user_id=1,
        created_at=None,
        document_json={"project_id": 999, "scenario_id": 888, "components": []},
    )
    out_mismatch = revision_out(mismatch)
    assert out_mismatch["document"]["project_id"] == 999
    assert out_mismatch["document"]["scenario_id"] == 888


def test_peb_warehouse_connections_truss_option_and_2d_detail_sheets():
    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
    from app.services.design.steel_archetypes import build_peb_warehouse
    from app.services.assistant.studio_intelligence_adapters import StructuralIntelligenceAdapter

    expected_view_ids = {
        "steel-framing-plan",
        "steel-portal-truss-elevation",
        "steel-roof-eave-section",
        "steel-moment-eave-detail",
        "steel-ridge-splice-detail",
        "steel-baseplate-anchor-detail",
    }

    peb_doc = build_peb_warehouse(width_m=25.0, depth_m=40.0, eave_height_m=9.0, roof_system="peb_portal")
    peb_comps = {c["id"]: c for c in peb_doc["components"]}

    # Strong-axis column alignment (+/-90 deg Z) + rotated connections + HSFG bolts + leveling anchor nuts
    assert any("-colL-" in cid and abs(c["transform"]["rotation_deg"][2]) == 90.0 for cid, c in peb_comps.items())
    assert any("eave-bolts" in cid and len((c.get("metadata") or {}).get("batched_segments") or []) >= 16 for cid, c in peb_comps.items())
    assert any("ridge-bolts" in cid and len((c.get("metadata") or {}).get("batched_segments") or []) >= 16 for cid, c in peb_comps.items())
    assert any("xbr-bolts" in cid and len((c.get("metadata") or {}).get("batched_segments") or []) >= 8 for cid, c in peb_comps.items())
    assert any("-bp-stiff-" in cid for cid in peb_comps)
    assert any("-col-stiff-" in cid for cid in peb_comps)
    assert any(
        "anchor_bolts" in cid
        and any(seg.get("kind") == "hex_nut" for seg in ((c.get("metadata") or {}).get("batched_segments") or []))
        and any(seg.get("kind") == "washer" for seg in ((c.get("metadata") or {}).get("batched_segments") or []))
        for cid, c in peb_comps.items()
    )

    qa_peb = evaluate_pre_save_bim_qa(peb_doc, strict_catalog_identity=True)
    assert qa_peb["passed"] is True, qa_peb["violations"]

    views_peb = peb_doc["metadata"]["studios"]["structural"]["views_2d"]
    assert {v["view_id"] for v in views_peb} == expected_view_ids

    # Pitched Pratt truss option
    truss_doc = build_peb_warehouse(width_m=25.0, depth_m=40.0, eave_height_m=9.0, roof_system="pitched_truss")
    assert any("-truss-tie-" in c["id"] for c in truss_doc["components"])
    assert any("-truss-diag-" in c["id"] for c in truss_doc["components"])
    qa_truss = evaluate_pre_save_bim_qa(truss_doc, strict_catalog_identity=True)
    assert qa_truss["passed"] is True, qa_truss["violations"]

    # StructuralIntelligenceAdapter delegation returns all 6 sheets
    struct_adapter = StructuralIntelligenceAdapter()
    basis = struct_adapter.infer_design_basis(
        prompt="Design a 40m x 25m x 9m steel PEB warehouse with roof truss detailing",
        site_context={"city": "Pune", "soil_sbc_kpa": 220.0, "soil_sbc_provenance": "SITE_DATA"},
        ingested_artifacts=[],
    )
    pkg = struct_adapter.execute_deterministic_pipeline(basis)
    assert {v["view_id"] for v in (pkg.gate_report.get("views_2d") or [])} == (
        expected_view_ids | {"struct-peb-bmd-sfd", "struct-peb-shell-contour"}
    )


def test_design_steel_structure_returns_structural_2d_sheets_and_hydrates_studio_metadata(steel_assistant_client):
    from app.db.models import ModelRevision
    from app.services.assistant.draft_service import AssistantDraftService

    _client, db, _monkeypatch = steel_assistant_client
    turn_req = route.Turn(
        request_id=str(uuid4()),
        message="Design a 40m x 25m x 9m enclosed steel PEB warehouse",
        page="/projects/1/workspace",
        project_id=1,
        revision_id=1,
    )
    res = site_tools.execute(
        "design_steel_structure",
        {
            "project_id": 1,
            "prompt": turn_req.message,
            "width_m": 25.0,
            "depth_m": 40.0,
            "eave_height_m": 9.0,
            "enclosed": True,
            "ask_clarification_if_needed": False,
        },
        db,
        1,
        turn_req,
    )
    assert res["saved"] is False
    assert res["kind"] == "dual_audience_steel_report"
    assert res["studio_id"] == "structural"
    assert len(res.get("views2d") or []) == 6
    assert {v["view_id"] for v in res["views2d"]} >= {"steel-framing-plan", "steel-moment-eave-detail", "steel-baseplate-anchor-detail"}
    assert len(res.get("schedules") or []) >= 1

    accepted = AssistantDraftService().accept_draft(
        db,
        1,
        res["draftId"],
        client_request_id=f"accept-{uuid4().hex[:12]}",
        target="project_head",
        expected_package_hash=res["packageHash"],
    )
    rev = db.get(ModelRevision, accepted["modelRevisionId"])
    assert rev is not None
    struct_snap = rev.document_json["metadata"]["studios"]["structural"]
    assert len(struct_snap["views_2d"]) == 6
    assert struct_snap["solver_backend"] == "multi_code_steel_solver"
    assert isinstance(struct_snap["owner_summary"], dict) and struct_snap["owner_summary"].get("title")
