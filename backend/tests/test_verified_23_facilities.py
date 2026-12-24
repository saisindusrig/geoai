"""Wave 6 Exit Gate — End-to-End Verification of All 23 Promoted Specialist Facilities."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.generator_capabilities import (
    GATED_23_IDS,
    GENERATOR_CAPABILITY_MATRIX,
    PROMOTED_23_IDS,
    REGISTRY_GENERATION_CONTRACTS,
)
from app.db.models import AssistantDraftBlob, AssistantDraftSession, AssistantDraftVersion, Project, User
from app.domain.routing_errors import AmbiguousStructureIntentError, UnsupportedStructureTypeError
from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent, ValidatedDesignBasis
from app.services.governance.code_registry import evaluate_compliance_claim, get_specialist_code_records
from app.services.assistant import site_tools
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.capability_admission import admit_capability
from app.services.design.catalog_cad import export_step
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.mega_project_composer import (
    MegaProjectSpec,
    MegaProjectZoneSpec,
    compile_mega_project,
)
from app.services.design.structure_assembly_catalog import generate_master_structure
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from tests.verified_facility_test_helpers import (
    verify_facility_end_to_end,
    verify_facility_fail_closed,
)


SYNONYM_ROUTING_CASES: list[tuple[str, str]] = [
    ("cement plant", "STRUC-05-012"),
    ("chemical plant", "STRUC-05-013"),
    ("petrochemical plant", "STRUC-05-013"),
    ("oil refinery", "STRUC-05-014"),
    ("paper mill", "STRUC-05-015"),
    ("pulp mill", "STRUC-05-015"),
    ("textile mill", "STRUC-05-016"),
    ("food and beverage plant", "STRUC-05-017"),
    ("brewery", "STRUC-05-018"),
    ("distillery", "STRUC-05-018"),
    ("pharmaceutical plant", "STRUC-05-019"),
    ("mining headframe", "STRUC-05-021"),
    ("shaft tower", "STRUC-05-021"),
    ("ore processing plant", "STRUC-05-022"),
    ("deep geological waste repository", "STRUC-09-022"),
    ("underground research lab", "STRUC-09-023"),
    ("particle accelerator tunnel", "STRUC-09-023"),
    ("spaceport", "STRUC-10-016"),
    ("rocket launch pad", "STRUC-10-017"),
    ("flame trench", "STRUC-10-017"),
    ("vehicle assembly building", "STRUC-10-018"),
    ("rocket engine test stand", "STRUC-10-019"),
    ("waste to energy plant", "STRUC-12-044"),
    ("wte plant", "STRUC-12-044"),
    ("incinerator", "STRUC-12-044"),
    ("lng marine terminal", "STRUC-13-004"),
    ("offshore oil and gas platform", "STRUC-13-032"),
    ("Offshore oil & gas platform", "STRUC-13-032"),
    ("Design an Offshore oil & gas platform", "STRUC-13-032"),
    ("offshore jacket platform", "STRUC-13-032"),
    ("thermal power plant", "STRUC-14-003"),
    ("coal power plant", "STRUC-14-003"),
    ("nuclear power plant", "STRUC-14-004"),
    ("reactor containment", "STRUC-14-004"),
    ("underground missile silo", "STRUC-17-003"),
    ("particle accelerator", "STRUC-17-015"),
    ("synchrotron facility", "STRUC-17-015"),
]


def test_promotion_invariants_and_empty_gated_set() -> None:
    assert len(PROMOTED_23_IDS) == 23
    assert GATED_23_IDS == frozenset()
    for rid in sorted(PROMOTED_23_IDS):
        contract = REGISTRY_GENERATION_CONTRACTS[rid]
        assert contract.disposition == "generation"
        assert len(contract.capability_ids) >= 1
        assert contract.capability_ids[0] in GENERATOR_CAPABILITY_MATRIX
        decision = admit_capability(master_registry_id=rid, context="test_verified_23")
        assert decision.admitted is True
        assert decision.disposition == "generation"


@pytest.mark.parametrize("phrase,expected_id", SYNONYM_ROUTING_CASES)
def test_natural_language_synonyms_and_disambiguation(phrase: str, expected_id: str) -> None:
    router = UnifiedStructureRouter()
    resolved, cap = router.resolve_intent(StructureGenerationIntent(brief=f"Design a {phrase}"))
    assert resolved.master_registry_id == expected_id
    assert cap.registry_id == expected_id


@pytest.mark.parametrize("registry_id", sorted(PROMOTED_23_IDS))
def test_each_of_23_facilities_e2e_runtime_chain(registry_id: str, db_session) -> None:
    # 1. Direct verified builder + 6-gate QA + completeness + verifier + 3-engine parity (OCP+STEP+GLB+IFC4X3-IDSv2)
    res, parity = verify_facility_end_to_end(registry_id, expect_unsupported_claims=True, check_step=True)
    assert parity["step_bytes_len"] > 0
    assert parity["glb_bytes_len"] > 0
    assert parity["ifc_bytes_len"] > 0
    assert parity["ids_result"]["passed"] is True

    # 2. generate_master_structure dispatch preserves full governance & DualAudienceReport
    master_out = generate_master_structure(
        registry_id,
        {"soil_bearing_kpa": 240.0, "wind_speed_ms": 44.0, "seismic_zone": "III"},
    )
    assert master_out["master_structure_id"] == registry_id
    assert master_out["completeness_report"]["passed"] is True
    assert master_out["independent_verification"]["passed"] is True
    assert master_out["governance"]["compliance_claim_allowed"] is False
    assert master_out["readiness_state"] != "PROFESSIONALLY_APPROVED"
    assert master_out["dual_audience_report"]["owner_summary"]["plain_english_overview"]
    assert master_out["dual_audience_report"]["engineer_deliverables"]["audit_entries_count"] >= 1

    # 3. UnifiedStructureRouter prepare + build_model preserves governance & artifacts
    router = UnifiedStructureRouter()
    site_proj = SimpleNamespace(
        id=200,
        project_type="unclassified",
        center_lng=77.59,
        center_lat=12.97,
        origin_lng=None,
        origin_lat=None,
        offset_h_m=None,
        alignment_geojson=None,
    )
    intent = StructureGenerationIntent(
        master_registry_id=registry_id,
        design_basis=ValidatedDesignBasis(
            jurisdiction="IN",
            soil_bearing_kpa=240.0,
            wind_speed_ms=44.0,
            seismic_zone="III",
        ),
    )
    prepared = router.prepare(site_proj, intent)
    doc, output = router.build_model(site_proj, SimpleNamespace(id=20, input_parameters_json={}), prepared)
    assert len(doc["components"]) == len(master_out["components"])
    assert output["completeness_report"]["passed"] is True
    assert output["independent_verification"]["passed"] is True
    assert output["governance"]["compliance_claim_allowed"] is False
    assert output["dual_audience_report"]["owner_summary"]["plain_english_overview"]
    qa = evaluate_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
        check_4d=True,
    )
    assert qa["passed"] is True
    assert qa["floating_parts_count"] == 0
    assert qa["critical_clash_count"] == 0

    # Reopen artifacts from routed document
    validate_generated_glb(generate_glb(doc, quality="final", strict=True))
    step_bytes = export_step(doc)
    assert b"AP242" in step_bytes
    ifc_bytes = generate_ifc(doc, schema="IFC4X3")
    assert validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")["passed"] is True

    # 4. assistant_design_orchestrator end-to-end
    orch = orchestrate_structure_from_brief(
        AssistantDesignRequest(
            brief_text=f"Design {res.label}",
            master_registry_id=registry_id,
            soil_bearing_kpa=240.0,
            include_binary_exports=False,
        )
    )
    assert orch["interpretation"]["matched_registry_id"] == registry_id
    assert orch["completeness_report"]["passed"] is True
    assert orch["independent_verification"]["passed"] is True
    assert orch["governance"]["compliance_claim_allowed"] is False
    assert orch["readiness_state"] != "PROFESSIONALLY_APPROVED"
    assert orch["dual_audience_report"]["owner_summary"]["plain_english_overview"]
    assert any(
        cov == "UNSUPPORTED"
        for rec in orch["code_coverage"]
        for cov in rec["check_coverage"].values()
    )

    # 5. Fail-closed on incomplete input
    verify_facility_fail_closed(registry_id, {"incomplete": True})


def test_site_tools_build_master_structure_enforces_bim_qa_and_dynamic_readiness(db_session) -> None:
    user = User(name="W6 Tools", email="w6m5-tools@example.com", password_hash="x")
    db_session.add(user)
    db_session.flush()
    proj = Project(
        user_id=user.id,
        name="Wave 6 Specialist Plant",
        project_type="unclassified",
        center_lng=77.59,
        center_lat=12.97,
    )
    db_session.add(proj)
    db_session.commit()

    req = SimpleNamespace(
        project_id=proj.id,
        page=f"/projects/{proj.id}/workspace",
        selected_ids=[],
        revision_id=None,
        dirty=False,
        request_id="req-w6m5-1",
    )
    staged = site_tools.execute(
        "build_master_structure",
        {
            "project_id": proj.id,
            "registry_id": "STRUC-14-004",
            "brief_text": "Nuclear power plant containment complex",
            "soil_bearing_kpa": 300.0,
            "wind_speed_ms": 47.0,
            "seismic_zone": "III",
        },
        db_session,
        user.id,
        req,
    )
    assert staged["kind"] == "master_build_0_to_100"
    assert staged["saved"] is False
    assert staged["requiresApproval"] is True
    assert staged["masterStructureId"] == "STRUC-14-004"
    assert staged["readinessState"] != "PROFESSIONALLY_APPROVED"
    assert staged["complianceClaimAllowed"] is False
    assert staged["qaGate"]["passed"] is True
    assert staged["dualAudienceReport"]["owner_summary"]["plain_english_overview"]
    assert staged["completenessReport"]["passed"] is True
    assert staged["independentVerification"]["passed"] is True

    # Verify staged draft payload tightened bim_qa_mode to "enforce"
    from app.services.assistant.draft_service import _decompress_payload

    draft = db_session.get(AssistantDraftSession, staged["draftId"])
    assert draft is not None
    ver = (
        db_session.query(AssistantDraftVersion)
        .filter_by(draft_id=draft.id, version_number=draft.current_version)
        .one()
    )
    blob = db_session.get(AssistantDraftBlob, ver.blob_sha256)
    assert blob is not None
    draft_payload = _decompress_payload(blob)
    assert draft_payload["bim_qa_mode"] == "enforce"
    cand_doc = draft_payload["candidate_doc"]
    assert cand_doc["metadata"]["ids_validation"]["passed"] is True
    assert cand_doc["metadata"]["ids_validation"]["ruleset"] == "verified_v2"

    # Verify Optional[T] dimension_bounds + build_master_structure honors custom width_m/height_m/floors
    # and GovernanceReport.audit_entries populates DesignReadinessStateMachine max_utilization cleanly.
    tm_bounds = GENERATOR_CAPABILITY_MATRIX["textile_mill"].dimension_bounds
    assert {"width_m", "height_m", "floors"}.issubset(tm_bounds.keys())
    assert tm_bounds["floors"].integral is True
    router = UnifiedStructureRouter()
    tm_prepared = router.prepare(
        proj,
        StructureGenerationIntent(
            master_registry_id="STRUC-05-016",
            dimensions=DimensionSpecification(values={"width_m": 28.0, "height_m": 10.0, "floors": 2}),
        ),
    )
    assert tm_prepared.inputs["width_m"] == 28.0
    assert tm_prepared.inputs["height_m"] == 10.0
    assert tm_prepared.inputs["floors"] == 2

    staged_custom = site_tools.execute(
        "build_master_structure",
        {
            "project_id": proj.id,
            "registry_id": "STRUC-05-016",
            "brief_text": "Textile mill expansion",
            "width_m": 28.0,
            "height_m": 10.0,
            "floors": 2,
            "soil_bearing_kpa": 240.0,
        },
        db_session,
        user.id,
        req,
    )
    assert staged_custom["masterStructureId"] == "STRUC-05-016"
    assert staged_custom["complianceClaimAllowed"] is False
    assert staged_custom["governance"]["audit_entries"]
    max_util = max(float(e["utilization_ratio"]) for e in staged_custom["governance"]["audit_entries"])
    assert max_util > 0.0


def test_mining_and_crusher_specialist_code_coverage_blocks_compliance_claims() -> None:
    for rid in ("STRUC-05-021", "STRUC-05-022"):
        records = get_specialist_code_records(rid, "IN")
        assert any(
            cov == "UNSUPPORTED"
            for rec in records
            for cov in rec.check_coverage.values()
        ), f"{rid} must expose explicit UNSUPPORTED specialist checks"
        allowed, blockers = evaluate_compliance_claim(records)
        assert allowed is False
        assert blockers


def test_negative_non_generatable_and_ambiguous_inputs_fail_closed() -> None:
    router = UnifiedStructureRouter()
    for bad_id in ("COMP-C01-001", "COMP-C08-004", "ASSET-lamp_post", "STRUC-99-999"):
        with pytest.raises(UnsupportedStructureTypeError):
            router.resolve_intent(StructureGenerationIntent(master_registry_id=bad_id))
    for bad_brief in ("quantum fusion manifold", "unlicensed plutonium enrichment cascade"):
        with pytest.raises(AmbiguousStructureIntentError):
            router.resolve_intent(StructureGenerationIntent(brief=bad_brief))
    # Federated mega-project accepts promoted specialist facilities cleanly
    mega = compile_mega_project(
        MegaProjectSpec(
            project_title="Spaceport & Thermal Power Campus",
            zones=[
                MegaProjectZoneSpec(
                    zone_id="launch",
                    title="Spaceport Launch Pad",
                    kind="master_structure",
                    registry_id="STRUC-10-017",
                    origin_m=(0.0, 0.0, 0.0),
                ),
                MegaProjectZoneSpec(
                    zone_id="power",
                    title="Thermal Power Plant",
                    kind="master_structure",
                    registry_id="STRUC-14-003",
                    origin_m=(140.0, 0.0, 0.0),
                ),
            ],
        )
    )
    assert mega["qa_gate"]["passed"] is True
    assert mega["save_blocked"] is False
