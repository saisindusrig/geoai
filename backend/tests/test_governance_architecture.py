"""Black-box acceptance tests for Milestone M1: R6 Engineering Governance & Audit API.

Validates contracts specified in SPEC.md §1 & §2.1:
1. Strict Pydantic ConfigDict(extra="forbid", allow_inf_nan=False) enforcement.
2. solver_guard.py isolation of LLM-supplied capacities/UR/PROFESSIONALLY_APPROVED.
3. audit_trail.py SHA-256 provenance validation, finite values, SI units, clauses, solver_version.
4. self_healing.py iteration cap, stagnation detection, ImmutableUserConstraints, EscalationReport.
5. dependency_graph.py DAG downstream dirty propagation, recalculation, DependencyImpactRecord.
6. code_registry.py compliance claim gating on coverage and ASSUMED/IMAGE_ESTIMATED inputs.
7. readiness.py state transitions and strict ReadinessViolationError on automated approval.
8. engineering_audit.py routes (POST/GET audit, GET dossier-export, POST signoff & rev immutability).
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import math
from typing import Any

import pytest
from pydantic import ValidationError

from app.db.models import AuditLog, DesignScenario, ModelRevision, Project, User


# ---------------------------------------------------------------------------
# Helpers for black-box contract invocation across clean M1 public interfaces
# ---------------------------------------------------------------------------

SHA_A = "a" * 64
SHA_B = "b" * 64


def _valid_input_item(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "wind_speed_vb",
        "value": 44.0,
        "unit": "m/s",
        "source": "SITE_DATA",
        "source_ref": "IS 875-3 Table 1 (Pune)",
        "source_sha256": None,
    }
    base.update(overrides)
    return base


def _valid_calc_entry(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "check_id": "steel_flexure_rafter",
        "discipline": "STEEL",
        "title": "ISMB 350 Rafter Flexure Check",
        "inputs": [_valid_input_item()],
        "formula": "Md = beta_b * Zp * fy / gamma_m0",
        "substitution": "1.0 * 889.6e3 * 250 / 1.10 = 202.18 kNm",
        "si_units": "[N, mm, MPa, N·mm]",
        "code_standard": "IS 800",
        "code_edition": "2007",
        "code_clause": "Cl. 8.2.1.2",
        "demand_value": 171.0,
        "capacity_value": 202.18,
        "utilization_ratio": 0.846,
        "status": "PASS",
        "assumptions": [],
        "coverage": "SUPPORTED",
        "solver_version": "steel-is800-v1.0.0",
        "timestamp_utc": "2026-12-17T15:00:00+00:00",
    }
    base.update(overrides)
    return base


def _valid_code_coverage(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "code_id": "IS_800_2007",
        "jurisdiction": "IN",
        "standard": "IS 800",
        "edition": "2007",
        "amendments": ["Amendment 1"],
        "catalog_edition": "SP6_1964",
        "check_coverage": {"flexure": "SUPPORTED", "ltb": "SUPPORTED"},
        "unsupported_reasons": {},
    }
    base.update(overrides)
    return base


def _valid_constraints(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "footprint_width_m": 20.0,
        "footprint_depth_m": 40.0,
        "clear_eave_height_m": 8.0,
        "crane_capacity_t": 10.0,
        "crane_hook_height_m": 6.5,
        "enclosed": True,
        "bay_count": 5,
        "mezzanine_clear_height_m": None,
        "custom_locked_fields": {},
    }
    base.update(overrides)
    return base


def _valid_escalation_option(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "option_id": "opt_intermediate_column",
        "title": "Add an interior support column line",
        "plain_english_explanation": "Adding a center support line keeps your 8 m clear height and 10 t crane while reducing roof span forces.",
        "patch_hint": {"interior_column_line": True},
    }
    base.update(overrides)
    return base


def _valid_escalation_report(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "escalated": True,
        "reason_plain_english": "Roof frame still exceeds safe limits after 4 automatic sizing adjustments without shrinking your building.",
        "violated_or_blocked_checks": ["steel_ltb_rafter"],
        "preserved_constraints": ["footprint_width_m=20.0", "clear_eave_height_m=8.0", "crane_capacity_t=10.0"],
        "safe_options": [_valid_escalation_option(), _valid_escalation_option(option_id="opt_truss", title="Switch to deep lattice truss")],
    }
    base.update(overrides)
    return base


def _valid_governance_report(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "readiness_state": "DETAILED",
        "readiness_blockers": [],
        "compliance_claim_allowed": True,
        "compliance_disclaimer": "Pending licensed engineer sign-off.",
        "assumed_inputs": [],
        "code_coverage": [_valid_code_coverage()],
        "audit_entries": [_valid_calc_entry()],
        "independent_verification": None,
        "dependency_trace": [],
        "solver_version": "steel-is800-v1.0.0",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Strict Pydantic ConfigDict(extra="forbid", allow_inf_nan=False)
# ---------------------------------------------------------------------------


def test_strict_pydantic_models_forbid_extra_and_non_finite():
    from app.services.governance.models import (
        AuditInputItem,
        CalculationAuditEntry,
        CodeCoverageRecord,
        EscalationOption,
        EscalationReport,
        GovernanceReport,
        ImmutableUserConstraints,
        IndependentCheckDelta,
        IndependentVerificationResult,
    )
    from app.services.governance.self_healing import SelfHealingResult

    # Valid baseline construction
    assert AuditInputItem(**_valid_input_item()).value == 44.0
    assert CalculationAuditEntry(**_valid_calc_entry()).utilization_ratio == pytest.approx(0.846)
    assert CodeCoverageRecord(**_valid_code_coverage()).standard == "IS 800"
    assert ImmutableUserConstraints(**_valid_constraints()).crane_capacity_t == 10.0
    assert EscalationReport(**_valid_escalation_report()).escalated is True
    assert GovernanceReport(**_valid_governance_report()).readiness_state == "DETAILED"

    # Extra fields must be forbidden on all governance models
    extra_cases = [
        (AuditInputItem, _valid_input_item(unexpected_field="x")),
        (CalculationAuditEntry, _valid_calc_entry(unexpected_field=123)),
        (CodeCoverageRecord, _valid_code_coverage(extra_flag=True)),
        (ImmutableUserConstraints, _valid_constraints(secret_override=99)),
        (EscalationOption, _valid_escalation_option(extra_note="nope")),
        (EscalationReport, _valid_escalation_report(extra_key="bad")),
        (GovernanceReport, _valid_governance_report(extra_key="bad")),
        (
            IndependentCheckDelta,
            {
                "check_id": "c1",
                "primary_value": 100.0,
                "independent_value": 100.1,
                "rel_diff": 0.001,
                "passed": True,
                "rogue": 1,
            },
        ),
        (
            IndependentVerificationResult,
            {
                "verifier_id": "steel_v1",
                "verifier_version": "1.0.0",
                "passed": True,
                "global_equilibrium_residual_kn": 1e-6,
                "mass_reconciliation_rel_diff": 0.001,
                "deltas": [],
                "blockers": [],
                "rogue": True,
            },
        ),
    ]
    for model_cls, payload in extra_cases:
        with pytest.raises(ValidationError):
            model_cls(**payload)

    # Non-finite floats (NaN, +Inf, -Inf) must be forbidden
    for bad_num in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValidationError):
            AuditInputItem(**_valid_input_item(value=bad_num))
        with pytest.raises(ValidationError):
            CalculationAuditEntry(**_valid_calc_entry(demand_value=bad_num))
        with pytest.raises(ValidationError):
            CalculationAuditEntry(**_valid_calc_entry(capacity_value=bad_num))
        with pytest.raises(ValidationError):
            CalculationAuditEntry(**_valid_calc_entry(utilization_ratio=bad_num))
        with pytest.raises(ValidationError):
            ImmutableUserConstraints(**_valid_constraints(footprint_width_m=bad_num))
        with pytest.raises(ValidationError):
            IndependentCheckDelta(
                check_id="c1",
                primary_value=10.0,
                independent_value=10.0,
                rel_diff=bad_num,
                passed=True,
            )
        with pytest.raises(ValidationError):
            IndependentVerificationResult(
                verifier_id="steel_v1",
                verifier_version="1.0.0",
                passed=True,
                global_equilibrium_residual_kn=bad_num,
                mass_reconciliation_rel_diff=0.0,
                deltas=[],
                blockers=[],
            )
        # Nested NaN/Inf inside dict/list fields must also be rejected
        with pytest.raises(ValidationError):
            ImmutableUserConstraints(**_valid_constraints(custom_locked_fields={"nested": {"limit": bad_num}}))
        with pytest.raises(ValidationError):
            EscalationOption(**_valid_escalation_option(patch_hint={"nested": [bad_num]}))
        with pytest.raises(ValidationError):
            SelfHealingResult(
                converged=False,
                iterations_used=1,
                final_state={"nested": {"ur": bad_num}},
            )


# ---------------------------------------------------------------------------
# 2. solver_guard.py
# ---------------------------------------------------------------------------


def test_solver_guard_isolates_llm_capacities_and_approval():
    from app.services.governance.solver_guard import (
        SolverIsolationError,
        assert_solver_isolation,
        sanitize_tool_proposal,
    )

    assert issubclass(SolverIsolationError, ValueError)

    clean_proposal = {
        "span_m": 24.0,
        "bay_spacing_m": 6.0,
        "clear_eave_height_m": 8.0,
        "steel_grade": "E350",
        "enclosed": True,
    }
    sanitized = sanitize_tool_proposal(copy.deepcopy(clean_proposal))
    assert sanitized["span_m"] == 24.0
    assert sanitized["steel_grade"] == "E350"
    assert sanitized["enclosed"] is True

    # Default sanitize_tool_proposal strips LLM-supplied numeric capacity/UR fields (top-level & nested)
    stripped_cases = [
        {"span_m": 24.0, "utilization_ratio": 0.72},
        {"span_m": 24.0, "capacity_value": 450.0},
        {"span_m": 24.0, "pd_kn": 820.0},
        {"span_m": 24.0, "vd_kn": 310.0},
        {"span_m": 24.0, "md_knm": 215.0},
        {"span_m": 24.0, "ur_max": 0.85},
    ]
    for payload in stripped_cases:
        cleaned = sanitize_tool_proposal(copy.deepcopy(payload))
        assert cleaned == {"span_m": 24.0}
        with pytest.raises(SolverIsolationError):
            sanitize_tool_proposal(payload, strict=True)
        with pytest.raises(SolverIsolationError):
            assert_solver_isolation(payload)

    nested_cleaned = sanitize_tool_proposal({"span_m": 24.0, "nested": {"members": [{"section": "ISMB 350", "ur_max": 0.65}]}})
    assert nested_cleaned == {"span_m": 24.0, "nested": {"members": [{"section": "ISMB 350"}]}}
    with pytest.raises(SolverIsolationError):
        sanitize_tool_proposal({"span_m": 24.0, "nested": {"members": [{"ur_max": 0.65}]}}, strict=True)

    # Forged compliance claims, authoritative markers, and PROFESSIONALLY_APPROVED ALWAYS raise SolverIsolationError
    always_rejected = [
        {"span_m": 24.0, "compliance_claim_allowed": True},
        {"span_m": 24.0, "readiness_state": "PROFESSIONALLY_APPROVED"},
        {"span_m": 24.0, "authoritative_solver_result": True},
        {"span_m": 24.0, "nested": {"readiness_state": "PROFESSIONALLY_APPROVED"}},
    ]
    for bad_payload in always_rejected:
        with pytest.raises(SolverIsolationError):
            sanitize_tool_proposal(bad_payload)


# ---------------------------------------------------------------------------
# 3. audit_trail.py
# ---------------------------------------------------------------------------


def test_audit_trail_provenance_sha256_and_finite_validation():
    from app.services.governance.audit_trail import (
        AuditTrailBuilder,
        AuditTrailError,
        attach_governance_metadata,
        extract_governance_metadata,
    )
    from app.services.governance.models import AuditInputItem, CalculationAuditEntry

    builder = AuditTrailBuilder(solver_version="steel-is800-v1.2.0")

    def _check_kwargs(**overrides: Any) -> dict[str, Any]:
        kw = _valid_calc_entry(**overrides)
        kw.pop("solver_version", None)
        return kw

    # File-derived sources REQUIRE valid 64-hex source_sha256
    for file_source in ("CAD_PARSED", "IFC_PARSED", "IMAGE_ESTIMATED"):
        for bad_sha in (None, "", "abc123", "z" * 64, "A" * 63):
            with pytest.raises((AuditTrailError, ValueError, ValidationError)):
                bad_item = AuditInputItem(**_valid_input_item(source=file_source, source_sha256=bad_sha))
                builder.add_check(**_check_kwargs(inputs=[bad_item]))

        good_item = AuditInputItem(**_valid_input_item(source=file_source, source_sha256=SHA_A))
        entry = builder.add_check(**_check_kwargs(check_id=f"chk_{file_source}", inputs=[good_item]))
        assert isinstance(entry, CalculationAuditEntry)
        assert entry.inputs[0].source_sha256 == SHA_A

    # Non-file sources allow source_sha256=None
    for non_file_source in ("USER", "SITE_DATA", "CODE_TABLE", "ASSUMED"):
        item = AuditInputItem(**_valid_input_item(source=non_file_source, source_sha256=None))
        entry = builder.add_check(**_check_kwargs(check_id=f"chk_{non_file_source}", inputs=[item]))
        assert entry.solver_version == "steel-is800-v1.2.0"
        assert entry.si_units
        assert entry.formula
        assert entry.substitution
        assert entry.code_clause
        assert entry.timestamp_utc

    # Non-finite values rejected
    for bad_val in (math.nan, math.inf, -math.inf):
        with pytest.raises((AuditTrailError, ValueError, ValidationError)):
            builder.add_check(**_check_kwargs(demand_value=bad_val))
        with pytest.raises((AuditTrailError, ValueError, ValidationError)):
            builder.add_check(**_check_kwargs(utilization_ratio=bad_val))

    # Build report & attach governance to a fresh document copy without mutating source in place
    doc: dict[str, Any] = {"metadata": {"archetype": "peb_warehouse"}, "components": []}
    report = builder.build_report(
        readiness_state="DETAILED",
        compliance_claim_allowed=False,
        compliance_disclaimer="Pending engineer review.",
    )
    updated_doc = attach_governance_metadata(doc, report)
    assert "governance" not in doc["metadata"]
    assert "governance" in updated_doc["metadata"]
    assert updated_doc["metadata"]["governance"]["solver_version"] == "steel-is800-v1.2.0"
    extracted = extract_governance_metadata(updated_doc)
    assert extracted is not None and extracted.solver_version == "steel-is800-v1.2.0"

    # AuditTrailBuilder.build_report must NEVER allow PROFESSIONALLY_APPROVED
    from app.services.governance.readiness import ReadinessViolationError

    with pytest.raises(ReadinessViolationError):
        builder.build_report(
            readiness_state="PROFESSIONALLY_APPROVED",
            compliance_claim_allowed=False,
            compliance_disclaimer="Forbidden automated approval.",
        )


# ---------------------------------------------------------------------------
# 4. self_healing.py
# ---------------------------------------------------------------------------


def test_self_healing_bounds_stagnation_constraints_and_escalation():
    import app.services.governance.self_healing as sh
    from app.services.governance.models import EscalationReport, ImmutableUserConstraints

    assert hasattr(sh, "MAX_REPAIR_ITERATIONS")
    assert 1 <= sh.MAX_REPAIR_ITERATIONS <= 6

    constraints = ImmutableUserConstraints(**_valid_constraints())
    base_state = {
        "footprint_width_m": 20.0,
        "footprint_depth_m": 40.0,
        "clear_eave_height_m": 8.0,
        "crane_capacity_t": 10.0,
        "crane_hook_height_m": 6.5,
        "enclosed": True,
        "bay_count": 5,
    }

    # Constraint preservation rejects shrinking footprint, lowering eave height, dropping crane, or opening enclosure
    assert sh.verify_immutable_constraints(constraints, base_state, base_state) == []
    assert sh.verify_immutable_constraints(constraints, base_state, {**base_state, "footprint_width_m": 16.0})
    assert sh.verify_immutable_constraints(constraints, base_state, {**base_state, "clear_eave_height_m": 6.5})
    assert sh.verify_immutable_constraints(constraints, base_state, {**base_state, "crane_capacity_t": 5.0})
    assert sh.verify_immutable_constraints(constraints, base_state, {**base_state, "enclosed": False})

    with pytest.raises(sh.ConstraintViolationError):
        sh.enforce_immutable_constraints(constraints, base_state, {**base_state, "footprint_width_m": 16.0})

    loop = sh.BoundedSelfHealingLoop()

    # Case A: Stagnation detection stops early on repeated failure signature and produces EscalationReport
    stagnant_calls = 0

    def _eval_stagnant(_st: dict[str, Any]):
        return [{"check_id": "steel_ltb_rafter", "status": "FAIL", "message": "LTB UR=1.35"}]

    def _repair_stagnant(st: dict[str, Any], _failures, _step: int) -> dict[str, Any]:
        nonlocal stagnant_calls
        stagnant_calls += 1
        return {**st, "attempt": stagnant_calls}

    res_stag = loop.run(base_state, _eval_stagnant, _repair_stagnant, constraints)
    assert res_stag.converged is False
    assert res_stag.stagnated is True
    assert stagnant_calls == 1
    assert isinstance(res_stag.escalation, EscalationReport)
    assert res_stag.escalation.escalated is True
    assert len(res_stag.escalation.safe_options) >= 2

    # Case B: Violation of ImmutableUserConstraints inside repair immediately rejects & escalates
    def _repair_shrink(st: dict[str, Any], _failures, _step: int) -> dict[str, Any]:
        return {**st, "footprint_width_m": 15.0}

    res_viol = loop.run(base_state, _eval_stagnant, _repair_shrink, constraints)
    assert res_viol.converged is False
    assert res_viol.final_state["footprint_width_m"] == 20.0
    assert isinstance(res_viol.escalation, EscalationReport)
    assert res_viol.escalation.escalated is True

    # Case C: Distinct failing signatures exhaust MAX_REPAIR_ITERATIONS and escalate
    eval_idx = 0

    def _eval_changing(st: dict[str, Any]):
        nonlocal eval_idx
        eval_idx += 1
        return [{"check_id": f"check_{eval_idx}", "status": "FAIL", "message": f"Fail step {eval_idx}"}]

    res_cap = loop.run(base_state, _eval_changing, lambda st, _f, step: {**st, "step": step}, constraints)
    assert res_cap.converged is False
    assert res_cap.iterations_used == sh.MAX_REPAIR_ITERATIONS
    assert isinstance(res_cap.escalation, EscalationReport)
    assert res_cap.escalation.escalated is True

    # Direct failure signature hashing determinism
    h1 = sh.compute_failure_signature(["steel_ltb_rafter", "baseplate_uplift"])
    h2 = sh.compute_failure_signature(["baseplate_uplift", "steel_ltb_rafter"])
    h3 = sh.compute_failure_signature(["steel_ltb_rafter"])
    assert isinstance(h1, str) and len(h1) == 64
    assert h1 == h2 and h1 != h3


# ---------------------------------------------------------------------------
# 5. dependency_graph.py
# ---------------------------------------------------------------------------


def test_dependency_graph_mutation_propagation():
    from app.services.governance.dependency_graph import DependencyGraph
    from app.services.governance.models import DependencyImpactRecord

    graph = DependencyGraph()
    expected_downstream_from_member = [
        "steel_connections_and_stiffeners",
        "base_plates_anchors_shear_lugs",
        "rcc_pedestals_and_stepped_footings",
        "foundation_rebar_cages_and_mats",
        "envelope_cladding_gutters",
        "mepf_plenum_clearance_and_clashes",
        "ifc_and_dstv_exports",
        "piece_mark_bom",
    ]
    all_nodes = [
        "site_and_loads",
        "frame_topology_and_2nd_order_analysis",
        "steel_member_sizing",
        *expected_downstream_from_member,
    ]

    recalculated: list[str] = []

    def _make_handler(node_name: str):
        def _handler(st: dict[str, Any]) -> dict[str, Any]:
            recalculated.append(node_name)
            st[f"done_{node_name}"] = True
            return st

        return _handler

    handlers = {n: _make_handler(n) for n in all_nodes}

    # Mutating steel_member_sizing must dirty & recalculate all downstream nodes, NOT upstream
    state: dict[str, Any] = {}
    records = graph.propagate_mutation("steel_member_sizing", state, handlers)
    assert isinstance(records, list) and len(records) >= 1
    assert all(isinstance(r, DependencyImpactRecord) for r in records)

    all_dirty = {n for r in records for n in r.dirty_nodes}
    all_recalc = [n for r in records for n in r.recalculated_nodes]

    for node in expected_downstream_from_member:
        assert node in all_dirty, f"Expected {node} to be marked dirty"
        assert node in all_recalc, f"Expected {node} to be recalculated"
    assert "site_and_loads" not in all_dirty
    assert "frame_topology_and_2nd_order_analysis" not in all_dirty

    # Topological order check: connections -> baseplates -> pedestals -> rebar -> exports/bom
    assert recalculated.index("steel_connections_and_stiffeners") < recalculated.index("base_plates_anchors_shear_lugs")
    assert recalculated.index("base_plates_anchors_shear_lugs") < recalculated.index("rcc_pedestals_and_stepped_footings")
    assert recalculated.index("rcc_pedestals_and_stepped_footings") < recalculated.index("foundation_rebar_cages_and_mats")
    assert recalculated.index("foundation_rebar_cages_and_mats") < recalculated.index("ifc_and_dstv_exports")
    assert recalculated.index("foundation_rebar_cages_and_mats") < recalculated.index("piece_mark_bom")

    # Mutating site_and_loads propagates through the entire DAG
    recalculated.clear()
    records_root = graph.propagate_mutation("site_and_loads", {}, handlers)
    root_dirty = {n for r in records_root for n in r.dirty_nodes}
    for node in ["frame_topology_and_2nd_order_analysis", "steel_member_sizing", *expected_downstream_from_member]:
        assert node in root_dirty


# ---------------------------------------------------------------------------
# 6. code_registry.py
# ---------------------------------------------------------------------------


def test_code_registry_compliance_claim_rules():
    from app.services.governance.code_registry import evaluate_compliance_claim
    from app.services.governance.models import AuditInputItem, CodeCoverageRecord

    def _unpack(res: Any) -> bool:
        return res[0] if isinstance(res, tuple) else bool(res)

    supported_cov = [
        CodeCoverageRecord(**_valid_code_coverage(check_coverage={"flexure": "SUPPORTED", "ltb": "SUPPORTED"}))
    ]
    partial_cov = [
        CodeCoverageRecord(
            **_valid_code_coverage(
                check_coverage={"flexure": "SUPPORTED", "seismic_ductile": "PARTIAL"},
                unsupported_reasons={"seismic_ductile": "Awaiting nonlinear pushover"},
            )
        )
    ]
    unsupported_cov = [
        CodeCoverageRecord(
            **_valid_code_coverage(
                check_coverage={"flexure": "SUPPORTED", "fatigue_crane": "UNSUPPORTED"},
                unsupported_reasons={"fatigue_crane": "Table 26 cycle count missing"},
            )
        )
    ]

    verified_inputs = [
        AuditInputItem(**_valid_input_item(name="wind_vb", source="SITE_DATA")),
        AuditInputItem(**_valid_input_item(name="fy", value=350.0, unit="MPa", source="CODE_TABLE")),
        AuditInputItem(**_valid_input_item(name="span", value=24.0, unit="m", source="USER")),
    ]
    assumed_inputs = [
        *verified_inputs,
        AuditInputItem(**_valid_input_item(name="soil_sbc", value=200.0, unit="kPa", source="ASSUMED")),
    ]
    image_inputs = [
        *verified_inputs,
        AuditInputItem(
            **_valid_input_item(
                name="sketch_span", value=24.0, unit="m", source="IMAGE_ESTIMATED", source_sha256=SHA_B
            )
        ),
    ]

    assert _unpack(evaluate_compliance_claim(code_coverage=supported_cov, governing_inputs=verified_inputs)) is True
    assert _unpack(evaluate_compliance_claim(code_coverage=partial_cov, governing_inputs=verified_inputs)) is False
    assert _unpack(evaluate_compliance_claim(code_coverage=unsupported_cov, governing_inputs=verified_inputs)) is False
    assert _unpack(evaluate_compliance_claim(code_coverage=supported_cov, governing_inputs=assumed_inputs)) is False
    assert _unpack(evaluate_compliance_claim(code_coverage=supported_cov, governing_inputs=image_inputs)) is False


# ---------------------------------------------------------------------------
# 7. readiness.py
# ---------------------------------------------------------------------------


def test_readiness_state_machine_and_approval_guard():
    from app.services.governance.models import IndependentVerificationResult
    from app.services.governance.readiness import DesignReadinessStateMachine, ReadinessViolationError

    sm = DesignReadinessStateMachine()
    iv_ok = IndependentVerificationResult(
        verifier_id="steel_independent_verifier",
        verifier_version="1.0.0",
        passed=True,
        global_equilibrium_residual_kn=1e-6,
        mass_reconciliation_rel_diff=0.001,
        deltas=[],
        blockers=[],
    )

    # Raw mesh GEOMETRY_REFERENCE_ONLY -> CONCEPTUAL
    state, blockers = sm.evaluate(
        geometry_reference_only=True,
        unconfirmed_sketch=False,
        has_assumed_inputs=False,
        lod_detailed=False,
        bim_qa_passed=False,
        ids_passed=False,
        independent_verification=None,
        max_utilization=0.5,
        critical_clashes=0,
        floating_parts=0,
    )
    assert state == "CONCEPTUAL"

    # Unconfirmed sketch -> CONCEPTUAL
    state, _ = sm.evaluate(
        geometry_reference_only=False,
        unconfirmed_sketch=True,
        has_assumed_inputs=True,
        lod_detailed=False,
        bim_qa_passed=False,
        ids_passed=False,
        independent_verification=None,
        max_utilization=0.5,
        critical_clashes=0,
        floating_parts=0,
    )
    assert state == "CONCEPTUAL"

    # Deterministic sizing with ASSUMED inputs (not full verified) -> PRELIMINARY
    state, _ = sm.evaluate(
        geometry_reference_only=False,
        unconfirmed_sketch=False,
        has_assumed_inputs=True,
        lod_detailed=False,
        bim_qa_passed=False,
        ids_passed=False,
        independent_verification=None,
        max_utilization=0.8,
        critical_clashes=0,
        floating_parts=0,
    )
    assert state == "PRELIMINARY"

    # LOD 350-400 + 6-gate BIM QA passed without independent verification -> DETAILED
    state, _ = sm.evaluate(
        geometry_reference_only=False,
        unconfirmed_sketch=False,
        has_assumed_inputs=False,
        lod_detailed=True,
        bim_qa_passed=True,
        ids_passed=False,
        independent_verification=None,
        max_utilization=0.85,
        critical_clashes=0,
        floating_parts=0,
    )
    assert state == "DETAILED"

    # Full deterministic solver + independent verification + BIM QA + IDS 1.0 + UR <= 1.0 -> COMPUTATIONALLY_VERIFIED
    state, blockers = sm.evaluate(
        geometry_reference_only=False,
        unconfirmed_sketch=False,
        has_assumed_inputs=False,
        lod_detailed=True,
        bim_qa_passed=True,
        ids_passed=True,
        solver_converged=True,
        independent_verification=iv_ok,
        max_utilization=0.88,
        critical_clashes=0,
        floating_parts=0,
    )
    assert state == "COMPUTATIONALLY_VERIFIED"
    assert any("pending licensed pe/se review" in b.lower() for b in blockers)

    # Automated attempt to set PROFESSIONALLY_APPROVED must raise ReadinessViolationError
    with pytest.raises(ReadinessViolationError):
        sm.evaluate(
            geometry_reference_only=False,
            unconfirmed_sketch=False,
            has_assumed_inputs=False,
            lod_detailed=True,
            bim_qa_passed=True,
            ids_passed=True,
            solver_converged=True,
            independent_verification=iv_ok,
            max_utilization=0.88,
            critical_clashes=0,
            floating_parts=0,
            requested_state="PROFESSIONALLY_APPROVED",
        )


# ---------------------------------------------------------------------------
# 8. engineering_audit.py API routes
# ---------------------------------------------------------------------------


def _seed_project_revision(
    db_session,
    *,
    readiness_state: str = "DETAILED",
    overall_status: str = "PASS",
    include_governance: bool = True,
) -> tuple[Project, ModelRevision, str]:
    user = db_session.get(User, 1)
    if user is None:
        user = User(id=1, name="Owner", email="owner@example.test", role="admin", plan="admin")
        db_session.add(user)
    other = db_session.get(User, 2)
    if other is None:
        other = User(id=2, name="Other", email="other@example.test", role="user", plan="free")
        db_session.add(other)
    db_session.flush()

    project = Project(
        user_id=1,
        name="Governance PEB Warehouse",
        project_type="building",
        center_lat=18.52,
        center_lng=73.85,
    )
    db_session.add(project)
    db_session.flush()

    scenario = DesignScenario(
        project_id=project.id,
        name="PEB Scenario",
        status="completed",
        input_parameters_json={"archetype": "building_steel_frame", "width_m": 20.0, "depth_m": 40.0, "height_m": 8.0},
    )
    db_session.add(scenario)
    db_session.flush()

    meta: dict[str, Any] = {
        "archetype": "building_steel_frame",
        "design_spec": {"archetype": "building_steel_frame", "dimensions": {"width_m": 20.0, "depth_m": 40.0, "height_m": 8.0}},
    }
    if overall_status == "BLOCKED":
        meta["bim_qa"] = {"passed": False, "release_status": "BLOCKED"}
    if include_governance:
        gov = _valid_governance_report(
            readiness_state=readiness_state,
            readiness_blockers=(["BLOCKED: critical clash"] if overall_status == "BLOCKED" else []),
            compliance_claim_allowed=(readiness_state == "COMPUTATIONALLY_VERIFIED"),
        )
        meta["governance"] = gov

    doc = {
        "metadata": meta,
        "components": [
            {
                "id": "col-1",
                "name": "portal_col_1",
                "layer": "columns",
                "catalog_id": "structural.steel_column",
                "position": [0.0, 0.0, 4.0],
                "dimensions": {"width_m": 0.35, "depth_m": 0.35, "height_m": 8.0},
            },
            {
                "id": "beam-1",
                "name": "rafter_1",
                "layer": "beams",
                "catalog_id": "structural.steel_rafter",
                "position": [5.0, 0.0, 8.0],
                "dimensions": {"width_m": 0.25, "depth_m": 10.0, "height_m": 0.45},
            },
            {
                "id": "ftg-1",
                "name": "footing_1",
                "layer": "footings",
                "catalog_id": "foundation.pad_footing",
                "position": [0.0, 0.0, -0.5],
                "dimensions": {"width_m": 2.0, "depth_m": 2.0, "height_m": 0.6},
            },
        ],
    }
    rev = ModelRevision(
        project_id=project.id,
        design_scenario_id=scenario.id,
        revision_number=1,
        document_json=doc,
        source="ai_generated",
        user_id=1,
    )
    db_session.add(rev)
    db_session.commit()
    db_session.refresh(rev)

    from app.services.private_publication import document_digest

    doc_sha = document_digest(rev)
    return project, rev, doc_sha


def test_engineering_audit_and_dossier_routes(client, db_session):
    project, rev, initial_sha = _seed_project_revision(db_session, readiness_state="COMPUTATIONALLY_VERIFIED")
    original_doc = copy.deepcopy(rev.document_json)

    # POST /engineering-audit preserves existing keys and returns governance payload
    post_resp = client.post(f"/api/projects/{project.id}/engineering-audit", json={})
    assert post_resp.status_code == 200, post_resp.text
    post_data = post_resp.json()
    for expected_key in ("projectId", "projectName", "revisionId", "revisionNumber", "documentSha256", "overallStatus", "checks", "governance"):
        assert expected_key in post_data
    assert post_data["documentSha256"] == initial_sha
    assert post_data["governance"]["readiness_state"] in {
        "CONCEPTUAL", "PRELIMINARY", "DETAILED", "COMPUTATIONALLY_VERIFIED"
    }

    # GET /engineering-audit returns persisted governance + documentSha256 + readinessState
    get_resp = client.get(f"/api/projects/{project.id}/engineering-audit")
    assert get_resp.status_code == 200, get_resp.text
    get_data = get_resp.json()
    assert get_data["documentSha256"] == initial_sha
    assert get_data["readinessState"] == "COMPUTATIONALLY_VERIFIED"
    assert get_data["governance"]["readiness_state"] == "COMPUTATIONALLY_VERIFIED"
    assert len(get_data["governance"]["audit_entries"]) >= 1

    # GET /dossier-export supports JSON and Markdown/HTML
    dossier_json_resp = client.get(f"/api/projects/{project.id}/dossier-export?format=json")
    assert dossier_json_resp.status_code == 200, dossier_json_resp.text
    dossier_json = dossier_json_resp.json()
    assert dossier_json["documentSha256"] == initial_sha
    assert dossier_json["readinessState"] == "COMPUTATIONALLY_VERIFIED"
    assert "governance" in dossier_json

    for fmt in ("markdown", "html"):
        fmt_resp = client.get(f"/api/projects/{project.id}/dossier-export?format={fmt}")
        assert fmt_resp.status_code == 200, fmt_resp.text
        assert initial_sha in fmt_resp.text

    # Cross-user ownership enforcement
    assert client.get(f"/api/projects/{project.id}/engineering-audit", headers={"X-Mock-User-Id": "2"}).status_code == 404
    assert client.get(f"/api/projects/{project.id}/dossier-export", headers={"X-Mock-User-Id": "2"}).status_code == 404

    # ModelRevision.document_json MUST remain unmutated
    db_session.expire_all()
    refreshed_rev = db_session.get(ModelRevision, rev.id)
    assert refreshed_rev.document_json == original_doc


def test_engineering_signoff_gates_and_revision_immutability(client, db_session):
    from datetime import datetime, timedelta, timezone
    from app.services.governance.license_registry import submit_credential, verify_credential

    # Ensure distinct verifying admin user exists (no self-attestation)
    if db_session.get(User, 99) is None:
        db_session.add(User(id=99, name="Registry Admin", email="regadmin@example.test", role="admin", plan="admin"))
        db_session.commit()

    # 1. Conceptual (< COMPUTATIONALLY_VERIFIED) revision must be rejected (409/422)
    proj_conc, rev_conc, sha_conc = _seed_project_revision(db_session, readiness_state="CONCEPTUAL")
    r_conc = client.post(
        f"/api/projects/{proj_conc.id}/engineering-signoff",
        json={
            "revision_id": rev_conc.id,
            "document_sha256": sha_conc,
            "reviewer_name": "Er. A. Kulkarni",
            "license_id": "PE-IN-1024",
            "confirmed_site_geotech": True,
        },
    )
    assert r_conc.status_code in (409, 422), r_conc.text

    # 2. BLOCKED revision must be rejected (422)
    proj_blk, rev_blk, sha_blk = _seed_project_revision(db_session, readiness_state="DETAILED", overall_status="BLOCKED")
    r_blk = client.post(
        f"/api/projects/{proj_blk.id}/engineering-signoff",
        json={
            "revision_id": rev_blk.id,
            "document_sha256": sha_blk,
            "reviewer_name": "Er. A. Kulkarni",
            "license_id": "PE-IN-1024",
            "confirmed_site_geotech": True,
        },
    )
    assert r_blk.status_code in (409, 422), r_blk.text

    # 3. DETAILED (< COMPUTATIONALLY_VERIFIED) revision must be rejected (409 or 422)
    project_det, rev_det, sha_det = _seed_project_revision(db_session, readiness_state="DETAILED")
    r_det = client.post(
        f"/api/projects/{project_det.id}/engineering-signoff",
        json={
            "revision_id": rev_det.id,
            "document_sha256": sha_det,
            "reviewer_name": "Er. A. Kulkarni",
            "license_id": "PE-IN-1024",
            "confirmed_site_geotech": True,
        },
    )
    assert r_det.status_code in (409, 422), r_det.text

    # 4. COMPUTATIONALLY_VERIFIED revision checks
    proj_cv, rev_cv, sha_cv = _seed_project_revision(db_session, readiness_state="COMPUTATIONALLY_VERIFIED")
    # Make components pass strict Pre-Save BIM QA (registered catalog IDs, registered variants, identity, touching z-range)
    cv_doc = copy.deepcopy(rev_cv.document_json)
    cv_doc["components"][0]["catalog_id"] = "str_steel_i_section"
    cv_doc["components"][0]["variant"] = "ISMB-300"
    cv_doc["components"][0].setdefault("metadata", {})["baseplate"] = {"width_mm": 450.0, "thickness_mm": 25.0}
    cv_doc["components"][1]["catalog_id"] = "str_steel_i_section"
    cv_doc["components"][1]["variant"] = "ISMB-300"
    cv_doc["components"][2]["catalog_id"] = "geo.shallow.pad_footing"
    cv_doc["components"][2]["variant"] = "PAD-FLAT-2x2"
    cv_doc["components"][2]["position"] = [0.0, 0.0, -0.3]  # ftg-1 top z=0.0 touches col-1 bottom z=0.0
    for c in cv_doc["components"]:
        var = c.get("variant") or "ISMB-300"
        c["geometry"] = {"kind": "box", "size": [
            c["dimensions"]["width_m"], c["dimensions"]["depth_m"], c["dimensions"]["height_m"]
        ]}
        c["transform"] = {"position": c["position"], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
        c["identity"] = {"component_id": c["id"], "catalog_id": c["catalog_id"], "family": "steel_frame", "variant": var}
        mat_family = "concrete" if "footing" in c["catalog_id"] else "steel"
        mat_grade = "M25" if mat_family == "concrete" else "E350"
        w_m, d_m, h_m = (
            float(c["dimensions"]["width_m"]),
            float(c["dimensions"]["depth_m"]),
            float(c["dimensions"]["height_m"]),
        )
        c["universal"] = {
            "identity": {"component_id": c["id"], "catalog_id": c["catalog_id"], "family": "steel_frame", "variant": var},
            "geometry": {
                "profile": "box",
                "width_mm": w_m * 1000.0,
                "thickness_mm": d_m * 1000.0,
                "height_mm": h_m * 1000.0,
            },
            "material": {"family": mat_family, "grade": mat_grade, "density_kg_m3": 2400.0 if mat_family == "concrete" else 7850.0},
            "quantities": {"volume_m3": round(w_m * d_m * h_m, 4), "mass_kg": round(w_m * d_m * h_m * 2400.0, 2)},
            "bim": {"achieved_lod": 350},
        }
    cv_doc["metadata"]["ids_validation"] = {"passed": True, "ruleset": "verified_v2"}
    cv_doc["metadata"]["solver_meta"] = {"converged": True, "convergence_code": 0}
    cv_doc["metadata"]["governance"] = _valid_governance_report(
        readiness_state="COMPUTATIONALLY_VERIFIED",
        compliance_claim_allowed=True,
        independent_verification={
            "verifier_id": "SteelIndependentVerifier",
            "verifier_version": "1.0.0",
            "passed": True,
            "global_equilibrium_residual_kn": 0.0,
            "deltas": [
                {
                    "check_id": "equilibrium_fy",
                    "primary_value": 100.0,
                    "independent_value": 100.0,
                    "rel_diff": 0.0,
                    "tolerance": 0.005,
                    "passed": True,
                }
            ],
            "blockers": [],
        },
    )
    rev_cv.document_json = cv_doc
    db_session.commit()
    db_session.refresh(rev_cv)
    from app.services.private_publication import document_digest
    sha_cv = document_digest(rev_cv)
    original_doc = copy.deepcopy(rev_cv.document_json)

    # Missing revision_id / document_sha256 rejected (422)
    r_missing_ref = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "confirmed_site_geotech": True,
        },
    )
    assert r_missing_ref.status_code == 422, r_missing_ref.text

    # confirmed_site_geotech=False rejected (422)
    r_no_geo = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": rev_cv.id,
            "document_sha256": sha_cv,
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "confirmed_site_geotech": False,
        },
    )
    assert r_no_geo.status_code == 422, r_no_geo.text

    # Mismatched revision_id -> 409
    r_bad_rev = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": 999999,
            "document_sha256": sha_cv,
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "confirmed_site_geotech": True,
        },
    )
    assert r_bad_rev.status_code == 409, r_bad_rev.text

    # Mismatched document_sha256 rejected (409)
    r_bad_sha = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": rev_cv.id,
            "document_sha256": "0" * 64,
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "confirmed_site_geotech": True,
        },
    )
    assert r_bad_sha.status_code == 409, r_bad_sha.text

    # Raw free-text license_id without a verified license_registry credential -> 403
    r_unverified_lic = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": rev_cv.id,
            "document_sha256": sha_cv,
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "design_code": "IS",
            "confirmed_site_geotech": True,
        },
    )
    assert r_unverified_lic.status_code == 403, r_unverified_lic.text

    # Register and verify credential for user_id=1 by admin user_id=99
    cred = submit_credential(
        db_session,
        user_id=1,
        license_number="SE-IN-2048",
        licensing_authority="IEI India",
        jurisdiction="IS",
        disciplines=["structural"],
        evidence_document_sha256="a" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=365),
    )
    verify_credential(
        db_session,
        credential_id=cred.id,
        admin_user_id=99,
        verification_method="ADMIN_DOCUMENT_ATTESTATION",
    )

    r_ok_sha = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": rev_cv.id,
            "document_sha256": sha_cv,
            "reviewer_name": "Er. B. Deshmukh",
            "license_id": "SE-IN-2048",
            "credential_id": cred.id,
            "design_code": "IS",
            "notes": "Verified foundation SBC from borehole BH-01.",
            "confirmed_site_geotech": True,
        },
    )
    assert r_ok_sha.status_code == 200, r_ok_sha.text
    receipt = r_ok_sha.json()
    assert receipt["revisionId"] == rev_cv.id
    assert receipt["documentSha256"] == sha_cv
    assert receipt["credentialId"] == cred.id
    assert receipt["status"] == "PROFESSIONALLY_APPROVED"
    assert client.get(f"/api/projects/{proj_cv.id}/engineering-audit").json()["readinessState"] == "PROFESSIONALLY_APPROVED"

    # AuditLog stores credential snapshot hash & PROFESSIONALLY_APPROVED
    logs = (
        db_session.query(AuditLog)
        .filter(AuditLog.project_id == proj_cv.id, AuditLog.action == "engineering.signoff")
        .all()
    )
    assert len(logs) >= 1
    latest_meta = logs[-1].metadata_json or {}
    assert latest_meta.get("credentialId") == cred.id
    assert len(str(latest_meta.get("credentialSnapshotHash") or "")) == 64

    # CRITICAL: ModelRevision.document_json and SHA-256 MUST remain identical before & after sign-off
    db_session.expire_all()
    refreshed_rev = db_session.get(ModelRevision, rev_cv.id)
    assert refreshed_rev.document_json == original_doc
    after_sha = document_digest(refreshed_rev)
    assert after_sha == sha_cv

    # Whitespace-only reviewer_name / license_id must be rejected (422)
    from app.api.routes.engineering_audit import SignOffRequest, _resolve_governance_for_revision

    with pytest.raises(ValidationError):
        SignOffRequest(
            revision_id=rev_cv.id,
            document_sha256=sha_cv,
            reviewer_name="   ",
            license_id="SE-IN-2048",
            confirmed_site_geotech=True,
        )
    with pytest.raises(ValidationError):
        SignOffRequest(
            revision_id=rev_cv.id,
            document_sha256=sha_cv,
            reviewer_name="Er. Valid",
            license_id="\t  \n",
            confirmed_site_geotech=True,
        )

    r_ws = client.post(
        f"/api/projects/{proj_cv.id}/engineering-signoff",
        json={
            "revision_id": rev_cv.id,
            "document_sha256": sha_cv,
            "reviewer_name": "   ",
            "license_id": "SE-IN-2048",
            "confirmed_site_geotech": True,
        },
    )
    assert r_ws.status_code == 422

    # Unbacked PROFESSIONALLY_APPROVED persisted in metadata without an AuditLog sign-off receipt MUST be capped
    proj_forged, rev_forged, sha_forged = _seed_project_revision(
        db_session, readiness_state="PROFESSIONALLY_APPROVED"
    )
    _gov, capped_readiness, receipt_none = _resolve_governance_for_revision(
        db_session,
        proj_forged.id,
        rev_forged,
        "building_steel_frame",
        {"width_m": 20.0, "depth_m": 40.0, "height_m": 8.0},
        rev_forged.document_json["components"],
        sha_forged,
    )
    assert receipt_none is None
    assert capped_readiness != "PROFESSIONALLY_APPROVED"
    assert capped_readiness in ("CONCEPTUAL", "PRELIMINARY", "DETAILED", "COMPUTATIONALLY_VERIFIED")
    forged_get = client.get(f"/api/projects/{proj_forged.id}/engineering-audit")
    assert forged_get.status_code == 200
    assert forged_get.json()["readinessState"] != "PROFESSIONALLY_APPROVED"


# ---------------------------------------------------------------------------
# 9. Wave 1 M1.2 Fail-Closed Verifiers, Assembly Completeness, License Registry, IDS v2, Code Registry & Exports
# ---------------------------------------------------------------------------


def test_wave1_fail_closed_verifiers_and_unsupported_discipline():
    from app.services.governance.multidiscipline_verifiers import (
        ArchitectureIndependentVerifier,
        RccStructuralIndependentVerifier,
        UnsupportedDisciplineVerifier,
        VERIFIER_REGISTRY,
        get_verifier,
    )
    from app.services.governance.steel_independent_verifier import SteelIndependentVerifier

    # VERIFIER_REGISTRY keys include Wave 4 timber and special_infra verifiers
    assert set(VERIFIER_REGISTRY.keys()) == {
        "architecture",
        "structural_steel",
        "structural_rcc",
        "timber",
        "mepf",
        "civil",
        "special_infra",
    }

    # Empty payloads fail closed (never 0-delta pass or 0.0 equilibrium residual default)
    steel_empty = SteelIndependentVerifier().verify({}, {}, {})
    assert steel_empty.passed is False
    assert any("missing" in b.lower() or "equilibrium" in b.lower() for b in steel_empty.blockers)

    rcc_empty = RccStructuralIndependentVerifier().verify({}, {}, {})
    assert rcc_empty.passed is False
    assert any("missing" in b.lower() or "equilibrium" in b.lower() for b in rcc_empty.blockers)

    # Architecture area tolerance must be 0.001 (0.1%): a 0.2% area delta must FAIL
    arch_fail = ArchitectureIndependentVerifier().verify(
        {"rooms": [{"area_m2": 100.0}]},
        {},
        {"total_program_area_m2": 100.2},
    )
    assert arch_fail.passed is False

    # Unknown disciplines still fail closed with UnsupportedDisciplineVerifier (while timber now resolves to TimberIndependentVerifier)
    from app.services.governance.timber_and_special_verifiers import TimberIndependentVerifier

    timber_v = get_verifier("structural", "timber")
    assert isinstance(timber_v, TimberIndependentVerifier)
    unknown_v = get_verifier("structural", "unknown_exotic_discipline")
    assert isinstance(unknown_v, UnsupportedDisciplineVerifier)
    unknown_res = unknown_v.verify({}, {}, {"some_check": 1.0})
    assert unknown_res.passed is False
    assert "UNSUPPORTED" in " ".join(unknown_res.blockers)


def test_wave1_assembly_completeness_and_lod400_gating():
    from app.services.governance.assembly_completeness import (
        AssemblyCompletenessReport,
        evaluate_assembly_completeness,
    )
    from app.services.governance.readiness import evaluate_lod_status

    bare_components = [
        {
            "id": "col-1",
            "category": "columns",
            "catalog_id": "str_steel_i_section",
            "metadata": {"assembly_id": "ASM-01", "assembly_role": "column"},
        }
    ]
    report_incomplete = evaluate_assembly_completeness(
        bare_components,
        expected_spec={
            "ASM-01": {
                "roles": {"column": 1, "base_plate": 1, "anchor_bolt": 4},
                "requires_fasteners": True,
            }
        },
    )
    assert isinstance(report_incomplete, AssemblyCompletenessReport)
    assert report_incomplete.passed is False
    assert len(report_incomplete.missing_roles) >= 1
    assert len(report_incomplete.missing_fasteners_or_ports) >= 1

    # Complete assembly with primary + baseplate + anchor bolts
    complete_components = [
        {
            "id": "col-1",
            "category": "columns",
            "catalog_id": "str_steel_i_section",
            "metadata": {"assembly_id": "ASM-01", "assembly_role": "column", "bolt_count": 4},
        },
        {
            "id": "bp-1",
            "category": "plates",
            "catalog_id": "str_base_plate",
            "metadata": {"assembly_id": "ASM-01", "assembly_role": "base_plate", "host_component_id": "col-1"},
        },
        *[
            {
                "id": f"ab-{i}",
                "category": "fasteners",
                "catalog_id": "str_anchor_bolt",
                "metadata": {"assembly_id": "ASM-01", "assembly_role": "anchor_bolt", "host_component_id": "bp-1"},
            }
            for i in range(4)
        ],
    ]
    report_ok = evaluate_assembly_completeness(
        complete_components,
        expected_spec={
            "ASM-01": {
                "roles": {"column": 1, "base_plate": 1, "anchor_bolt": 4},
                "requires_fasteners": True,
            }
        },
    )
    assert report_ok.passed is True

    # Bare primary-only model cannot achieve LOD 400
    lod_bare = evaluate_lod_status([{"id": "c1", "category": "columns", "metadata": {"steel_grade": "E250"}}])
    assert lod_bare["lod_level"] < 400
    assert lod_bare["lod_400_complete"] is False


def test_wave1_license_registry_conflicts_self_attestation_expiry_and_revocation(db_session):
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException
    from app.services.governance.license_registry import (
        resolve_active_credential_for_signoff,
        revoke_credential,
        submit_credential,
        verify_credential,
    )

    u1 = db_session.get(User, 1) or User(id=1, name="Eng1", email="eng1@test.local", role="user", plan="pro")
    u2 = db_session.get(User, 2) or User(id=2, name="Eng2", email="eng2@test.local", role="user", plan="pro")
    adm = db_session.get(User, 99) or User(id=99, name="Adm", email="adm99@test.local", role="admin", plan="admin")
    db_session.add_all([u for u in (u1, u2, adm) if db_session.get(User, u.id) is None])
    db_session.commit()

    cred = submit_credential(
        db_session,
        user_id=1,
        license_number="PE-LIC-7788",
        licensing_authority="NSPE",
        jurisdiction="US",
        disciplines=["structural"],
        evidence_document_sha256="c" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=180),
    )
    assert cred.status == "PENDING_VERIFICATION"

    # Cross-user duplicate license conflict -> 409
    with pytest.raises(HTTPException) as exc_conflict:
        submit_credential(
            db_session,
            user_id=2,
            license_number="pe-lic-7788",
            licensing_authority="nspe",
            jurisdiction="us",
            disciplines=["structural"],
            evidence_document_sha256="d" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=180),
        )
    assert exc_conflict.value.status_code == 409

    # Self-attestation forbidden -> 403
    with pytest.raises(HTTPException) as exc_self:
        verify_credential(
            db_session,
            credential_id=cred.id,
            admin_user_id=1,
            verification_method="ADMIN_DOCUMENT_ATTESTATION",
        )
    assert exc_self.value.status_code == 403

    # Unverified credential rejected for signoff -> 403
    with pytest.raises(HTTPException) as exc_unver:
        resolve_active_credential_for_signoff(db_session, user_id=1, jurisdiction="US", credential_id=cred.id)
    assert exc_unver.value.status_code == 403

    # Admin verifies -> resolves cleanly
    verified = verify_credential(
        db_session,
        credential_id=cred.id,
        admin_user_id=99,
        verification_method="REGISTRY_API",
    )
    assert verified.status == "VERIFIED"
    resolved = resolve_active_credential_for_signoff(db_session, user_id=1, jurisdiction="US", credential_id=cred.id)
    assert resolved.id == cred.id

    # Revoked -> 403
    revoke_credential(db_session, credential_id=cred.id, actor_id=99, reason="Audit suspension")
    with pytest.raises(HTTPException) as exc_rev:
        resolve_active_credential_for_signoff(db_session, user_id=1, jurisdiction="US", credential_id=cred.id)
    assert exc_rev.value.status_code == 403

    # Expired credential -> 403
    exp_cred = submit_credential(
        db_session,
        user_id=2,
        license_number="PE-EXP-001",
        licensing_authority="NSPE",
        jurisdiction="US",
        disciplines=["structural"],
        evidence_document_sha256="e" * 64,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    with pytest.raises(HTTPException) as exc_exp_ver:
        verify_credential(db_session, credential_id=exp_cred.id, admin_user_id=99, verification_method="REGISTRY_API")
    assert exc_exp_ver.value.status_code == 403


def test_wave1_verified_v2_ids_single_facet_disciplines_and_new_code_registry():
    from app.services.exports.ids_validator import VERIFIED_V2_IDS_PATH, validate_ifc_against_ids
    from app.services.exports.ifc_export import generate_ifc
    from app.services.governance.code_registry import REGISTERED_CODES

    assert VERIFIED_V2_IDS_PATH.exists()
    for code_key in (
        "EN_1995_1_1",
        "IS_883_2016",
        "IS_6512_1984",
        "USACE_EM_1110_2_2200",
        "IS_3370_2021",
        "AWWA_D110_2013",
        "IS_4651_2014",
        "BS_6349_2013",
        "IEC_61400_1_2019",
        "TIA_222_H",
        "IRC_SP_114_2018",
    ):
        assert code_key in REGISTERED_CODES

    # Steel-only, Steel-with-welds, RCC-only, MEPF-only, Civil Alignment, and Timber models pass verified_v2 IDS cleanly
    for comp in (
        {
            "id": "steel-c1",
            "name": "Column C1",
            "category": "columns",
            "catalog_id": "str_steel_i_section",
            "geometry": {"kind": "box", "size": [0.3, 0.3, 4.0]},
            "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "E350", "family": "steel"},
            "metadata": {"section_name": "ISMB 300", "utilization_ratio": 0.65, "design_code": "IS 800:2007"},
        },
        {
            "id": "steel-w1",
            "name": "Welded Steel Beam B1",
            "category": "beams",
            "catalog_id": "str_steel_i_section",
            "geometry": {"kind": "box", "size": [4.0, 0.25, 0.35]},
            "transform": {"position": [2.0, 0.0, 4.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "E250", "family": "steel"},
            "metadata": {
                "section_name": "ISMB 350",
                "utilization_ratio": 0.71,
                "design_code": "IS 800:2007",
                "welds": [{"weld_type": "SHOP_WELD", "length_mm": 150.0, "leg_mm": 6.0}],
            },
        },
        {
            "id": "rcc-c1",
            "name": "RCC Column C1",
            "category": "columns",
            "catalog_id": "str_rcc_column",
            "geometry": {"kind": "box", "size": [0.4, 0.4, 3.5]},
            "transform": {"position": [0.0, 0.0, 1.75], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "M30", "family": "concrete"},
            "metadata": {"concrete_grade": "M30", "rebar_grade": "Fe500", "utilization_ratio": 0.55},
        },
        {
            "id": "mep-d1",
            "name": "HVAC Duct D1",
            "category": "mep_hvac",
            "catalog_id": "mep_hvac_duct_rect",
            "geometry": {"kind": "box", "size": [0.6, 0.4, 4.0]},
            "transform": {"position": [0.0, 0.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "GI", "family": "aluminum"},
            "metadata": {"mepf_system": "HVAC", "utilization_ratio": 0.42},
        },
        {
            "id": "civ-road-1",
            "name": "Highway Alignment Segment",
            "category": "road",
            "catalog_id": "civ_road_carriageway",
            "geometry": {"kind": "box", "size": [100.0, 7.5, 0.35]},
            "transform": {"position": [50.0, 0.0, 0.175], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "Asphalt", "family": "composite"},
            "metadata": {
                "discipline": "civil_alignment",
                "design_code": "IRC:SP:84",
                "chainage_start_m": 0.0,
                "chainage_end_m": 100.0,
                "design_speed_kmh": 80.0,
                "superelevation_pct": 3.5,
                "utilization_ratio": 0.60,
            },
        },
        {
            "id": "tim-beam-1",
            "name": "Glulam Beam TB1",
            "category": "beams",
            "catalog_id": "tim_glulam_beam",
            "geometry": {"kind": "box", "size": [6.0, 0.2, 0.45]},
            "transform": {"position": [3.0, 0.0, 3.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "GL24h", "family": "timber"},
            "metadata": {
                "discipline": "timber",
                "design_code": "EN 1995-1-1",
                "timber_grade": "GL24h",
                "service_class": "SC1",
                "moisture_pct": 12.0,
                "load_duration_class": "medium-term",
                "utilization_ratio": 0.58,
            },
        },
    ):
        ifc_bytes = generate_ifc(
            {
                "schema_version": 1,
                "units": "metric",
                "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
                "components": [comp],
                "metadata": {"archetype": "building_steel_frame"},
            },
            project_name="IDS v2 Discipline Check",
        )
        res = validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
        assert res["passed"] is True, f"IDS verified_v2 failed for {comp['id']}: {res}"
        # AchievedLOD defaults to 200 (not 400) when omitted
        assert b"IFCLABEL('200')" in ifc_bytes or b"IFCINTEGER(200)" in ifc_bytes or b"AchievedLOD" in ifc_bytes

    # Negative verified_v2 tests: valid IFC missing Pset_StruvoCivil_UniversalComponent or discipline Pset must FAIL
    base_steel_ifc = generate_ifc(
        {
            "schema_version": 1,
            "units": "metric",
            "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
            "components": [
                {
                    "id": "neg-s1",
                    "name": "Beam B1",
                    "category": "beams",
                    "catalog_id": "str_steel_i_section",
                    "geometry": {"kind": "box", "size": [4.0, 0.25, 0.35]},
                    "transform": {"position": [2.0, 0.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                    "material": {"name": "E250", "family": "steel"},
                    "metadata": {"section_name": "ISMB 350", "utilization_ratio": 0.65, "design_code": "IS 800:2007"},
                }
            ],
            "metadata": {"archetype": "building_steel_frame"},
        },
        project_name="IDS v2 Negative Check",
    )
    bad_ifc_no_universal = base_steel_ifc.replace(b"Pset_StruvoCivil_UniversalComponent", b"Pset_MissingUniversal")
    bad_res_no_univ = validate_ifc_against_ids(bad_ifc_no_universal, ruleset="verified_v2")
    assert bad_res_no_univ["passed"] is False

    bad_ifc_missing_steel_pset = base_steel_ifc.replace(b"Pset_StruvoIS800", b"Pset_MissingSteel")
    bad_res_missing_steel = validate_ifc_against_ids(bad_ifc_missing_steel_pset, ruleset="verified_v2")
    assert bad_res_missing_steel["passed"] is False


def test_wave1_bim_qa_counts_and_preliminary_exports_without_revision(client, db_session):
    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa

    qa_dup = evaluate_pre_save_bim_qa(
        {
            "components": [
                {
                    "id": "dup-1",
                    "catalog_id": "str_rcc_column",
                    "geometry": {"kind": "box", "size": [0.4, 0.4, 3.0]},
                    "transform": {"position": [0.0, 0.0, 1.5]},
                    "material": {"family": "concrete"},
                    "metadata": {"host_component_id": "missing-host"},
                },
                {
                    "id": "dup-1",
                    "catalog_id": "str_rcc_column",
                    "geometry": {"kind": "box", "size": [0.4, 0.4, 3.0]},
                    "transform": {"position": [5.0, 0.0, 1.5]},
                    "material": {"family": "concrete"},
                },
            ]
        },
        strict_catalog_identity=True,
    )
    assert qa_dup["duplicate_id_count"] >= 1
    assert qa_dup["release_eligible"] is False
    assert "floating_parts_count" in qa_dup and "critical_clash_count" in qa_dup

    # Pre-ModelRevision project scenario exports (csv, json, geojson, pdf?mode=latest_saved) emit preliminary_preview stamp
    u = db_session.get(User, 1) or User(id=1, name="PreRev", email="prerev@test.local", role="admin", plan="admin")
    if db_session.get(User, 1) is None:
        db_session.add(u)
        db_session.flush()
    proj = Project(user_id=1, name="Pre-Revision Scenario Only", project_type="building", center_lat=12.97, center_lng=77.59)
    db_session.add(proj)
    db_session.flush()
    scen = DesignScenario(project_id=proj.id, name="Scenario Only", status="completed")
    db_session.add(scen)
    db_session.commit()

    for path in (
        f"/api/projects/{proj.id}/exports/csv",
        f"/api/projects/{proj.id}/exports/json",
        f"/api/projects/{proj.id}/exports/geojson",
        f"/api/projects/{proj.id}/exports/pdf?mode=latest_saved",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} -> {resp.status_code}: {resp.text[:200]}"
        assert resp.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"
        assert "PRELIMINARY" in (resp.headers.get("X-Struvo-Preliminary-Stamp") or "")
        assert resp.headers.get("X-Struvo-Export-Tier") == "preliminary_preview"
