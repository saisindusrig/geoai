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
