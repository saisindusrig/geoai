"""Wave 1 / Phase 0 Capability Baseline, 775 Stable Refs, 17 Discrete IDs & Default-Deny Admission Tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.coverage_registry import load_coverage_registry
from app.core.generator_capabilities import (
    CATEGORY_EXAMPLE_IDS_17,
    GATED_23_IDS,
    GENERATOR_CAPABILITY_MATRIX,
    PROMOTED_23_IDS,
    REGISTRY_GENERATION_CONTRACTS,
    REGISTRY_TEST_REFS,
)
from app.domain.routing_errors import (
    AmbiguousStructureIntentError,
    UnifiedRoutingError,
    UnsupportedStructureTypeError,
)
from app.domain.structure_intent import StructureGenerationIntent
from app.domain.universal_blueprint import (
    BlueprintMember,
    BlueprintNode,
    UniversalStructureBlueprint,
)
from app.services.assistant import site_tools
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    interpret_structure_request,
    orchestrate_structure_from_brief,
)
from app.services.design.mega_project_composer import (
    MegaProjectSpec,
    MegaProjectZoneSpec,
    compile_mega_project,
)
from app.services.design.unified_router import UnifiedStructureRouter

BASELINE_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "assistant_qualification_baseline.json"

EXPECTED_CATEGORY_EXAMPLE_IDS_17: dict[int, str] = {
    1: "STRUC-01-001",
    2: "STRUC-02-001",
    3: "STRUC-03-001",
    4: "STRUC-04-003",
    5: "STRUC-05-005",
    6: "STRUC-06-002",
    7: "STRUC-07-004",
    8: "STRUC-08-011",
    9: "STRUC-09-004",
    10: "STRUC-10-004",
    11: "STRUC-11-001",
    12: "STRUC-12-004",
    13: "STRUC-13-010",
    14: "STRUC-14-005",
    15: "STRUC-15-001",
    16: "STRUC-16-001",
    17: "STRUC-17-010",
}

EXPECTED_GATED_23_IDS: frozenset[str] = frozenset({
    "STRUC-05-012",
    "STRUC-05-013",
    "STRUC-05-014",
    "STRUC-05-015",
    "STRUC-05-016",
    "STRUC-05-017",
    "STRUC-05-018",
    "STRUC-05-019",
    "STRUC-05-021",
    "STRUC-05-022",
    "STRUC-09-022",
    "STRUC-09-023",
    "STRUC-10-016",
    "STRUC-10-017",
    "STRUC-10-018",
    "STRUC-10-019",
    "STRUC-12-044",
    "STRUC-13-004",
    "STRUC-13-032",
    "STRUC-14-003",
    "STRUC-14-004",
    "STRUC-17-003",
    "STRUC-17-015",
})


def _sample_blueprint(title: str, *, concept_summary: str = "Bespoke structural frame", structural_system: str = "Steel Frame") -> UniversalStructureBlueprint:
    return UniversalStructureBlueprint(
        title=title,
        concept_summary=concept_summary,
        structural_system=structural_system,
        nodes=[
            BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="n2", xyz_m=(8.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="n3", xyz_m=(0.0, 0.0, 4.5), restraint="none"),
            BlueprintNode(id="n4", xyz_m=(8.0, 0.0, 4.5), restraint="none"),
        ],
        members=[
            BlueprintMember(id="c1", node_i="n1", node_j="n3", role="column", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
            BlueprintMember(id="c2", node_i="n2", node_j="n4", role="column", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
            BlueprintMember(id="b1", node_i="n3", node_j="n4", role="beam", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        ],
    )


def test_phase0_assistant_qualification_baseline_fixture_present_and_well_formed():
    assert BASELINE_FIXTURE_PATH.exists(), f"Missing baseline fixture: {BASELINE_FIXTURE_PATH}"
    data = json.loads(BASELINE_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert data["schema_version"]
    assert data["captured_at_utc"]
    assert data["alembic_head"] == "018"
    assert data["registry_snapshot"]["total_contracts"] == 775
    assert data["registry_snapshot"]["catalog_count"] == 9
    assert data["registry_snapshot"]["gated_23_unbound_count"] == 23

    scenarios = data["scenarios"] if "scenarios" in data else data["phase0_baseline_scenarios"]
    for key in (
        "new_or_revised_project",
        "incomplete_survey",
        "invalid_file",
        "mismatched_scale",
        "stale_draft",
        "non_converging_solver",
    ):
        assert key in scenarios, f"Missing baseline scenario '{key}'"

    pre_failures = data["backend_wave1_existing_tests"]["isolated_test_env_rerun_of_6_failing_files"]["pre_existing_failures"]
    assert isinstance(pre_failures, list)


def test_775_stable_refs_9_catalogs_and_17_discrete_category_ids():
    registry = load_coverage_registry()
    entries = registry["entries"]
    assert len(entries) == 775

    expected_refs = [f"REG-{i:03d}" for i in range(1, 776)]
    actual_refs = [e["test_ref"] for e in entries]
    assert actual_refs == expected_refs
    assert len(set(actual_refs)) == 775

    assert len(REGISTRY_GENERATION_CONTRACTS) == 775
    assert len(REGISTRY_TEST_REFS) == 775
    assert set(REGISTRY_TEST_REFS.values()) == set(expected_refs)
    for e in entries:
        contract = REGISTRY_GENERATION_CONTRACTS[e["registry_id"]]
        assert e["test_ref"] == contract.test_ref
        assert e["disposition"] == contract.disposition

    # Verify 9 JSON native catalogs intact
    core_dir = Path(__file__).resolve().parents[1] / "app" / "core"
    catalog_files = sorted(p for p in core_dir.glob("*catalog.json") if "master" not in p.name)
    assert len(catalog_files) == 9

    # Verify no personal Downloads path remains in coverage_registry.py
    cov_src = (core_dir / "coverage_registry.py").read_text(encoding="utf-8")
    assert "C:\\Users\\ADMIN\\Downloads" not in cov_src
    assert "Downloads\\" not in cov_src

    # Verify all 17 exact discrete category example IDs
    assert CATEGORY_EXAMPLE_IDS_17 == EXPECTED_CATEGORY_EXAMPLE_IDS_17
    router = UnifiedStructureRouter()
    for cat_num, rid in CATEGORY_EXAMPLE_IDS_17.items():
        contract = REGISTRY_GENERATION_CONTRACTS[rid]
        assert contract.category_number == cat_num
        assert contract.disposition == "generation"
        resolved, cap = router.resolve_intent(StructureGenerationIntent(master_registry_id=rid))
        assert resolved.master_registry_id == contract.canonical_registry_id
        assert cap.capability_id in GENERATOR_CAPABILITY_MATRIX


def test_promoted_23_ids_exact_set_and_positive_admission_across_entrypoints():
    assert PROMOTED_23_IDS == EXPECTED_GATED_23_IDS
    assert len(PROMOTED_23_IDS) == 23
    assert GATED_23_IDS == frozenset()
    assert {"STRUC-05-021", "STRUC-05-022"}.issubset(PROMOTED_23_IDS)

    router = UnifiedStructureRouter()
    site_proj = SimpleNamespace(
        id=101,
        project_type="unclassified",
        center_lng=77.59,
        center_lat=12.97,
        origin_lng=None,
        origin_lat=None,
        offset_h_m=None,
        alignment_geojson=None,
    )

    for rid in sorted(PROMOTED_23_IDS):
        contract = REGISTRY_GENERATION_CONTRACTS[rid]
        assert contract.disposition == "generation"
        assert len(contract.capability_ids) >= 1

        # 1. UnifiedStructureRouter.resolve_intent & prepare
        resolved, cap = router.resolve_intent(StructureGenerationIntent(master_registry_id=rid))
        assert resolved.master_registry_id == rid
        assert cap.capability_id in GENERATOR_CAPABILITY_MATRIX
        prepared = router.prepare(site_proj, StructureGenerationIntent(master_registry_id=rid))
        assert prepared.capability.capability_id == cap.capability_id

        # 2. assistant_design_orchestrator.interpret_structure_request
        interp = interpret_structure_request("generate facility", master_registry_id=rid)
        assert interp["matched_registry_id"] == rid


def test_struc_05_016_textile_mill_verified_positive_changed_and_incomplete(db_session):
    router = UnifiedStructureRouter()
    resolved, cap = router.resolve_intent(StructureGenerationIntent(master_registry_id="STRUC-05-016"))
    assert resolved.master_registry_id == "STRUC-05-016"
    assert cap.capability_id == "textile_mill"

    interp = interpret_structure_request("Textile mill spinning and weaving factory")
    assert interp["matched_registry_id"] == "STRUC-05-016"

    orch = orchestrate_structure_from_brief(
        AssistantDesignRequest(brief_text="Design a textile mill facility", include_binary_exports=False)
    )
    assert orch["interpretation"]["matched_registry_id"] == "STRUC-05-016"
    assert orch["governance"]["compliance_claim_allowed"] is False
    assert orch["readiness_state"] != "PROFESSIONALLY_APPROVED"
    assert orch["dual_audience_report"]["owner_summary"]["plain_english_overview"]
    assert any(
        cov == "UNSUPPORTED"
        for rec in orch["code_coverage"]
        for cov in rec["check_coverage"].values()
    )

    # Changed-input recalculation & fail-closed on incomplete input
    from tests.verified_facility_test_helpers import (
        verify_facility_changed_input,
        verify_facility_fail_closed,
    )

    verify_facility_changed_input(
        "STRUC-05-016",
        {"width_m": 22.0, "bay_count": 4, "crane_capacity_t": 8.0, "soil_bearing_kpa": 240.0},
        {"width_m": 30.0, "bay_count": 5, "crane_capacity_t": 15.0, "soil_bearing_kpa": 160.0},
    )
    verify_facility_fail_closed("STRUC-05-016", {"incomplete": True})

    # Mega-project zone admission succeeds positively for STRUC-05-016
    compiled = compile_mega_project(
        MegaProjectSpec(
            project_title="Textile Complex",
            zones=[
                MegaProjectZoneSpec(
                    zone_id="tex_z",
                    title="Textile Mill",
                    kind="master_structure",
                    registry_id="STRUC-05-016",
                )
            ],
        )
    )
    assert compiled["qa_gate"]["passed"] is True
    assert compiled["zone_summaries"][0]["masterRegistryId"] == "STRUC-05-016"


@pytest.mark.parametrize(
    "blocked_id",
    ["COMP-C01-001", "COMP-C08-004", "ASSET-lamp_post", "STRUC-99-999"],
)
def test_non_generatable_and_unknown_registry_ids_fail_closed(blocked_id):
    router = UnifiedStructureRouter()
    with pytest.raises(UnsupportedStructureTypeError):
        router.resolve_intent(StructureGenerationIntent(master_registry_id=blocked_id))
    with pytest.raises(UnsupportedStructureTypeError):
        interpret_structure_request("generate item", master_registry_id=blocked_id)
    with pytest.raises(UnsupportedStructureTypeError):
        orchestrate_structure_from_brief(
            AssistantDesignRequest(brief_text="generate item", master_registry_id=blocked_id, include_binary_exports=False)
        )
    with pytest.raises(UnsupportedStructureTypeError):
        compile_mega_project(
            MegaProjectSpec(
                project_title=f"Blocked {blocked_id}",
                zones=[
                    MegaProjectZoneSpec(
                        zone_id="z_blocked",
                        title=f"Blocked {blocked_id}",
                        kind="master_structure",
                        registry_id=blocked_id,
                    )
                ],
            )
        )


def test_invalid_blueprint_topology_and_compiler_bypasses_fail_closed(db_session):
    router = UnifiedStructureRouter()
    req_ctx = SimpleNamespace(project_id=None, page="/", selected_ids=[], revision_id=None, dirty=False)

    invalid_bp_dict = {
        "title": "Invalid Single-Node Topology",
        "concept_summary": "Missing second node and members",
        "nodes": [{"id": "n1", "xyz_m": [0.0, 0.0, 0.0], "restraint": "fixed"}],
        "members": [],
        "parametric_assemblies": [],
    }
    invalid_bp = UniversalStructureBlueprint.model_construct(
        title="Invalid Single-Node Topology",
        concept_summary="Missing second node and members",
        nodes=[BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed")],
        members=[],
        parametric_assemblies=[],
    )

    with pytest.raises(UnsupportedStructureTypeError):
        router.resolve_intent(
            StructureGenerationIntent(
                capability_id="compiler.universal_blueprint",
                brief="Custom shell",
                design_spec={"blueprint": invalid_bp_dict},
            )
        )

    with pytest.raises((UnsupportedStructureTypeError, ValueError)):
        site_tools.execute(
            "simulate_universal_blueprint",
            {"blueprint": invalid_bp_dict},
            db_session,
            1,
            req_ctx,
        )

    with pytest.raises(UnsupportedStructureTypeError):
        compile_mega_project(
            MegaProjectSpec.model_construct(
                project_title="Invalid Blueprint Mega Test",
                project_summary="",
                jurisdiction="IN",
                soil_bearing_kpa=200.0,
                wind_speed_ms=39.0,
                seismic_zone="III",
                auto_separate_overlapping_zones=True,
                zones=[
                    MegaProjectZoneSpec.model_construct(
                        zone_id="z_invalid_bp",
                        title="Invalid Blueprint",
                        kind="universal_blueprint",
                        registry_id=None,
                        brief_text="",
                        params={},
                        blueprint=invalid_bp,
                        origin_m=(0.0, 0.0, 0.0),
                        yaw_deg=0.0,
                        fixed_origin=False,
                        allow_overlap_with_zone_ids=[],
                    )
                ],
            )
        )

    for bad_prompt in ("quantum fusion manifold", "unlicensed plutonium enrichment cascade"):
        with pytest.raises(UnifiedRoutingError):
            router.resolve_intent(StructureGenerationIntent(brief=bad_prompt))
        with pytest.raises(UnifiedRoutingError):
            interpret_structure_request(bad_prompt)
        with pytest.raises(UnsupportedStructureTypeError):
            router.resolve_intent(
                StructureGenerationIntent(
                    capability_id="compiler.custom_parametric",
                    brief=bad_prompt,
                    design_spec={"custom_modules": [{"module_id": "m1", "name": bad_prompt, "role": "hull"}]},
                )
            )


def test_unrecognized_arbitrary_prompts_and_generic_compiler_briefs_fail_closed():
    router = UnifiedStructureRouter()
    for bad_brief in (
        "quantum flux manifold",
        "quantum fusion manifold",
        "unlicensed plutonium enrichment cascade",
        "अनजान अजीब संरचना xyz",
        "blargle floozy structure",
    ):
        with pytest.raises(AmbiguousStructureIntentError):
            router.resolve_intent(StructureGenerationIntent(brief=bad_brief))
        with pytest.raises(AmbiguousStructureIntentError):
            interpret_structure_request(bad_brief)
        with pytest.raises(UnsupportedStructureTypeError):
            router.resolve_intent(
                StructureGenerationIntent(
                    capability_id="compiler.universal_blueprint",
                    brief=bad_brief,
                )
            )


def test_zone_isolated_admission_lets_independent_supported_zones_proceed():
    invalid_bp = UniversalStructureBlueprint.model_construct(
        title="Disconnected Single Node",
        concept_summary="Invalid topology",
        nodes=[BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed")],
        members=[],
        parametric_assemblies=[],
    )
    spec = MegaProjectSpec.model_construct(
        project_title="Mixed Site Complex",
        project_summary="",
        jurisdiction="IN",
        soil_bearing_kpa=200.0,
        wind_speed_ms=39.0,
        seismic_zone="III",
        auto_separate_overlapping_zones=True,
        zones=[
            MegaProjectZoneSpec(
                zone_id="supported_office",
                title="Site Operations Office",
                kind="master_structure",
                registry_id="STRUC-02-001",
                params={"floors": 2, "width_m": 16.0, "depth_m": 12.0},
                origin_m=(0.0, 0.0, 0.0),
            ),
            MegaProjectZoneSpec(
                zone_id="supported_mining",
                title="Mining Headframe",
                kind="master_structure",
                registry_id="STRUC-05-021",
                origin_m=(60.0, 0.0, 0.0),
            ),
            MegaProjectZoneSpec.model_construct(
                zone_id="blocked_invalid_bp",
                title="Invalid Blueprint Zone",
                kind="universal_blueprint",
                registry_id=None,
                brief_text="",
                params={},
                blueprint=invalid_bp,
                origin_m=(120.0, 0.0, 0.0),
                yaw_deg=0.0,
                fixed_origin=False,
                allow_overlap_with_zone_ids=[],
            ),
            MegaProjectZoneSpec(
                zone_id="blocked_comp",
                title="Composition Only Form Liner",
                kind="master_structure",
                registry_id="COMP-C08-004",
                origin_m=(180.0, 0.0, 0.0),
            ),
        ],
    )

    # Default mode fails closed on the first blocked zone
    with pytest.raises(UnsupportedStructureTypeError):
        compile_mega_project(spec)

    # Zone-isolated admission quarantines blocked zones and compiles supported zones cleanly
    result = compile_mega_project(spec, zone_isolated_admission=True)
    assert len(result["zone_summaries"]) == 2
    assert {z["zoneId"] for z in result["zone_summaries"]} == {"supported_office", "supported_mining"}
    assert len(result["blocked_zones"]) == 2
    assert {b["zoneId"] for b in result["blocked_zones"]} == {"blocked_invalid_bp", "blocked_comp"}
    assert result["component_count"] > 0
    assert result["qa_gate"]["passed"] is True


def test_timber_glulam_routes_to_glulam_clt_hall_not_building_rcc_frame():
    router = UnifiedStructureRouter()
    resolved, capability = router.resolve_intent(
        StructureGenerationIntent(brief="mass timber glulam commercial office building"),
        "building",
    )
    assert capability.capability_id == "glulam_clt_hall"
    assert resolved.capability_id == "glulam_clt_hall"
    assert resolved.structure_form == "glulam_clt_hall"
