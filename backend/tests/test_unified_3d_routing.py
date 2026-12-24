from types import SimpleNamespace
from time import monotonic, sleep

import pytest
from pydantic import ValidationError

from app.core.generator_capabilities import GENERATOR_CAPABILITY_MATRIX
from app.domain.routing_errors import AmbiguousStructureIntentError, DimensionOutOfEnvelopeError, UnsupportedStructureTypeError
from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.exports.gltf_export import generate_glb


def test_explicit_id_wins_and_alias_resolves():
    intent = StructureGenerationIntent(master_registry_id="STRUC-12-008", brief="railway and office building")
    resolved, capability = UnifiedStructureRouter().resolve_intent(intent, "road")
    assert resolved.master_registry_id == "STRUC-12-009"
    assert capability.capability_id == "elevated_reservoir"


def test_low_confidence_or_multiple_families_do_not_generate():
    with pytest.raises(AmbiguousStructureIntentError) as missing:
        UnifiedStructureRouter().resolve_intent(StructureGenerationIntent(brief="something big"), "building")
    assert missing.value.as_dict()["details"]["candidates"] == []
    with pytest.raises(AmbiguousStructureIntentError) as several:
        UnifiedStructureRouter().resolve_intent(StructureGenerationIntent(brief="office building and bored tunnel"))
    assert {item["registry_id"] for item in several.value.details["candidates"]} == {"STRUC-02-001", "ASSET-tunnel"}


@pytest.mark.parametrize(
    "brief",
    [
        "Pre-engineered steel warehouse (30.0 m clear span x 60.0 m length, 9.0 m eave height, 6.0 m bay spacing)",
        "Pre-engineered building (PEB) steel warehouse for logistics and storage",
        "Steel warehouse 24m x 48m",
    ],
)
def test_steel_warehouse_briefs_resolve_to_steel_peb_shed_without_ambiguity(brief):
    resolved, capability = UnifiedStructureRouter().resolve_intent(
        StructureGenerationIntent(brief=brief),
        "warehouse",
    )
    assert resolved.master_registry_id in {"STRUC-05-003", "STRUC-05-005"}
    assert capability.capability_id == "steel_peb_shed"


def test_reference_and_dimension_failures_are_explicit():
    resolved_nuc, cap_nuc = UnifiedStructureRouter().resolve_intent(
        StructureGenerationIntent(master_registry_id="STRUC-14-004")
    )
    assert resolved_nuc.master_registry_id == "STRUC-14-004"
    assert cap_nuc.capability_id == "nuclear_power_plant"
    for blocked in ("COMP-C01-001", "COMP-C08-004", "ASSET-lamp_post", "STRUC-99-999"):
        with pytest.raises(UnsupportedStructureTypeError):
            UnifiedStructureRouter().resolve_intent(StructureGenerationIntent(master_registry_id=blocked))
    with pytest.raises(ValidationError):
        DimensionSpecification(values={"width_m": "12.0"})
    with pytest.raises(DimensionOutOfEnvelopeError) as error:
        GENERATOR_CAPABILITY_MATRIX["commercial_office"].validate_dimensions({"width_m": 100})
    assert error.value.details["violations"][0]["bounds"]["max_val"] == 45


def test_api_runs_queued_generation_and_reads_durable_job_result(generation_store, monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import settings
    from app.core.security import get_current_user, get_current_user_id
    from app.db import session
    from app.db.models import Project, User
    from app.main import app
    from app.services import jobs

    sessions, project_id = generation_store
    with sessions() as db:
        owner_id = db.get(Project, project_id).user_id
        user = db.get(User, owner_id)
        db.expunge(user)

    def get_test_db():
        with sessions() as db:
            yield db

    monkeypatch.setattr(session, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "USE_ARQ_WORKER", False)
    monkeypatch.setattr(jobs, "_get_redis", lambda: None)
    monkeypatch.setitem(app.dependency_overrides, session.get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setitem(app.dependency_overrides, get_current_user_id, lambda: owner_id)
    client = TestClient(app)
    endpoint = f"/api/projects/{project_id}/design/generate"
    rejected = client.post(endpoint, json={"intent": {"brief": "something big"}})
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["error_code"] == "AMBIGUOUS_STRUCTURE_INTENT"

    request = {"intent": {"capability_id": "isolated_footing", "execution_mode": "async_job", "idempotency_key": "api-test"}}
    accepted = client.post(endpoint, json=request)
    assert accepted.status_code == 200, accepted.text
    job_id = accepted.json()["job_id"]
    expiry = monotonic() + 15
    while monotonic() < expiry:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] in {"completed", "failed"}:
            break
        sleep(0.05)
    assert status["status"] == "completed", status
    jobs._memory_store.pop(job_id, None)
    saved = client.get(f"/api/jobs/{job_id}").json()
    assert saved["status"] == "completed"
    assert saved["result"]["scenario_id"] == accepted.json()["scenario_id"]
    assert saved["result"]["model_revision_id"] == status["result"]["model_revision_id"]


@pytest.mark.parametrize("capability_id", list(GENERATOR_CAPABILITY_MATRIX))
def test_bound_generator_builds_editable_geometry_and_decodable_glb(capability_id, monkeypatch):
    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    project = SimpleNamespace(
        id=1, project_type="unclassified", center_lng=77.0, center_lat=12.0,
        origin_lng=None, origin_lat=None, offset_h_m=None,
        alignment_geojson={"type": "LineString", "coordinates": [[77.0, 12.0], [77.001, 12.001]]},
    )
    spec = {"custom_modules": [{"module_id": "deck", "name": "Deck", "role": "footbridge_deck"}]} if capability_id == "compiler.custom_parametric" else None
    router = UnifiedStructureRouter()
    prepared = router.prepare(project, StructureGenerationIntent(capability_id=capability_id, design_spec=spec))
    document, output = router.build_model(project, SimpleNamespace(id=2, input_parameters_json={}), prepared)
    assert document["project_type"] == "unclassified"
    assert len(document["components"]) > 0
    assert output["engineering_evaluation"]["requires_professional_signoff"]
    validate_generated_glb(generate_glb(output["geometry_spec"], strict=True))


def test_all_master_structures_and_aliases_resolve_cleanly():
    from app.core.coverage_registry import load_coverage_registry
    from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS

    router = UnifiedStructureRouter()
    registry = load_coverage_registry()
    master_entries = [e for e in registry["entries"] if e["source_document"] == "master_structures"]
    assert len(master_entries) == 476

    alias_count = 0
    gen_count = 0
    comp_only_count = 0
    gated_ids: list[str] = []
    for entry in master_entries:
        rid = entry["registry_id"]
        contract = REGISTRY_GENERATION_CONTRACTS[rid]
        if entry.get("duplicate_of"):
            alias_count += 1
        if contract.disposition == "generation":
            resolved, cap = router.resolve_intent(StructureGenerationIntent(master_registry_id=rid))
            assert resolved.master_registry_id == contract.canonical_registry_id
            assert cap.capability_id in contract.capability_ids
            gen_count += 1
        elif contract.disposition == "composition_only":
            comp_only_count += 1
            with pytest.raises(UnsupportedStructureTypeError):
                router.resolve_intent(StructureGenerationIntent(master_registry_id=rid))
        else:
            gated_ids.append(rid)
            with pytest.raises(UnsupportedStructureTypeError):
                router.resolve_intent(StructureGenerationIntent(master_registry_id=rid))
    assert alias_count == 20
    assert gen_count == 476
    assert comp_only_count == 0
    assert len(gated_ids) == 0
    assert gen_count + comp_only_count + len(gated_ids) == 476
    for c08_id in ("COMP-C08-001", "COMP-C08-002", "COMP-C08-003", "COMP-C08-004", "COMP-C08-005", "COMP-C08-006"):
        assert REGISTRY_GENERATION_CONTRACTS[c08_id].disposition == "composition_only"


def test_legacy_api_and_site_tools_route_through_unified_router(generation_store, sample_alignment, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.core.config import settings
    from app.core.security import get_current_user, get_current_user_id
    from app.db import session
    from app.db.models import ModelPlacement, ModelRevision, Project, StructureGeneration, User
    from app.main import app
    from app.services import jobs
    from app.services.assistant import site_tools

    sessions, project_id = generation_store
    with sessions() as db:
        owner_id = db.get(Project, project_id).user_id
        user = db.get(User, owner_id)
        db.expunge(user)
        unclassified = Project(name="Unclassified site", user_id=owner_id, project_type="unclassified")
        db.add(unclassified)
        db.flush()
        unclassified_id = unclassified.id
        bridge_proj = Project(
            name="Unified bridge",
            user_id=owner_id,
            project_type="bridge",
            center_lng=77.5947,
            center_lat=12.9717,
            alignment_geojson=sample_alignment,
        )
        db.add(bridge_proj)
        db.commit()
        bridge_id = bridge_proj.id

    def get_test_db():
        with sessions() as db:
            yield db

    monkeypatch.setattr(session, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "USE_ARQ_WORKER", False)
    monkeypatch.setattr(jobs, "_get_redis", lambda: None)
    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    monkeypatch.setitem(app.dependency_overrides, session.get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setitem(app.dependency_overrides, get_current_user_id, lambda: owner_id)
    client = TestClient(app)

    # Site-reference asset must still return exact bare 422 message when no intent is supplied
    bad = client.post(f"/api/projects/{unclassified_id}/design/generate", json={"scenario_name": "Bad", "parameters": {}})
    assert bad.status_code == 422
    assert bad.json()["detail"]["message"] == "This asset is a site reference; engineering generation is not supported."

    # brief_only mode via unified intent validates without creating DB rows
    brief = client.post(
        f"/api/projects/{project_id}/design/generate",
        json={"intent": {"capability_id": "isolated_footing", "execution_mode": "brief_only"}},
    )
    assert brief.status_code == 200
    assert brief.json()["status"] == "brief_ready"

    # Legacy non-intent POST /design/generate routes via UnifiedStructureRouter and queues StructureGeneration
    legacy_resp = client.post(
        f"/api/projects/{project_id}/design/generate",
        json={"scenario_name": "Legacy unified", "parameters": {"floors": 3}, "generation_mode": "balanced"},
    )
    assert legacy_resp.status_code == 200, legacy_resp.text
    job_id = legacy_resp.json()["job_id"]
    expiry = monotonic() + 15
    status = {}
    while monotonic() < expiry:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] in {"completed", "failed"}:
            break
        sleep(0.05)
    assert status["status"] == "completed", status

    with sessions() as db:
        sg = db.get(StructureGeneration, legacy_resp.json()["scenario_id"])
        assert sg is not None and sg.state == "COMPLETE"
        rev = db.get(ModelRevision, status["result"]["model_revision_id"])
        assert rev is not None
        placement = db.scalar(select(ModelPlacement).where(ModelPlacement.model_revision_id == rev.id))
        assert placement is not None
        assert placement.placement_state == "REVIEW_REQUIRED"
        assert db.get(Project, project_id).status == "designed"

    # site_tools legacy generate_3d_model & edit_3d_model route via UnifiedStructureRouter and preserve project_type
    with sessions() as db:
        req_ctx = SimpleNamespace(
            project_id=bridge_id,
            page=f"/projects/{bridge_id}/workspace",
            selected_ids=[],
            revision_id=None,
            dirty=False,
        )
        gen_out = site_tools.execute(
            "generate_3d_model",
            {"project_id": bridge_id, "structure_type": "building", "floors": 3},
            db,
            owner_id,
            req_ctx,
        )
        assert gen_out["kind"] == "design_generation"
        assert gen_out.get("generationRequestHash")
        assert db.get(Project, bridge_id).project_type == "bridge"
        from app.db.models import AssistantDraftSession

        assert gen_out.get("draftId") is not None
        assert db.get(AssistantDraftSession, gen_out["draftId"]) is not None


def test_capability_admission_and_timber_glulam_routing():
    router = UnifiedStructureRouter()
    resolved, capability = router.resolve_intent(
        StructureGenerationIntent(brief="mass timber glulam office building"),
        "building",
    )
    assert capability.capability_id == "glulam_clt_hall"
    assert resolved.structure_form == "glulam_clt_hall"

    # Disambiguation: underground research lab / particle accelerator tunnel -> STRUC-09-023 vs synchrotron -> STRUC-17-015
    res_tunnel, cap_tunnel = router.resolve_intent(
        StructureGenerationIntent(brief="particle accelerator tunnel")
    )
    assert res_tunnel.master_registry_id == "STRUC-09-023"
    assert cap_tunnel.capability_id == "underground_research_lab"

    res_lab, _ = router.resolve_intent(StructureGenerationIntent(brief="underground research lab"))
    assert res_lab.master_registry_id == "STRUC-09-023"

    res_syn, cap_syn = router.resolve_intent(StructureGenerationIntent(brief="synchrotron facility"))
    assert res_syn.master_registry_id == "STRUC-17-015"
    assert cap_syn.capability_id == "particle_accelerator_synchrotron"

    # Ampersand normalization in _words(): "Offshore oil & gas platform" -> STRUC-13-032
    for offshore_brief in ("Offshore oil & gas platform", "Design an Offshore oil & gas platform"):
        res_off, cap_off = router.resolve_intent(StructureGenerationIntent(brief=offshore_brief))
        assert res_off.master_registry_id == "STRUC-13-032"
        assert cap_off.capability_id == "offshore_oil_gas_platform"

    # Invalid blueprint topology & non-generatable entries fail closed
    with pytest.raises(UnsupportedStructureTypeError):
        router.resolve_intent(
            StructureGenerationIntent(
                capability_id="compiler.universal_blueprint",
                brief="Invalid single-node shell",
                design_spec={
                    "blueprint": {
                        "title": "Invalid Single-Node Topology",
                        "concept_summary": "No members",
                        "nodes": [{"id": "n1", "xyz_m": [0, 0, 0], "restraint": "fixed"}],
                        "members": [],
                    }
                },
            )
        )
    with pytest.raises(UnsupportedStructureTypeError):
        router.resolve_intent(StructureGenerationIntent(master_registry_id="COMP-C01-001"))
    with pytest.raises(UnsupportedStructureTypeError):
        router.resolve_intent(StructureGenerationIntent(master_registry_id="ASSET-lamp_post"))
