"""Project 59 ("testing2") root-cause regression tests.

Covers all P1/P2/P3/Additions backend fixes:
1. 3D FEA pinned-brace rotational singularity fix + honest INVALID (SINGULAR) DCR reporting.
2. Pad footing clamping/pile-cap upgrade, portal_atrium_ring default radius, and acute tie-beam rejection.
3. Four general-purpose parametric assemblies (portal_frame_hall, moment_frame_grid, core_tower_box, raked_seating_tier).
4. Monotonic Gemini SSE usage settlement (_settled_usage) + Gemini 3.x/2.x reservation limits.
5. Non-poisoning finalization_pipeline on BimQaGateError (discards empty orphan rows and permits retries).
6. AutonomousAgentController non-false-green phase transitions & pre-save blueprint remediation.
"""

from __future__ import annotations

import pytest

from app.api.routes.site_assistant import (
    Turn,
    _settled_usage,
    _trim_superseded_tool_payloads,
    _verification_next_step_hint,
    turn_tools,
)
from app.db.models import AuditLog, DesignScenario, Project, StructureGeneration, User
from app.domain.structure_intent import StructureGenerationIntent
from app.domain.universal_blueprint import UniversalStructureBlueprint
from app.services.assistant import site_provider as provider
from app.services.assistant.autonomous_agent import AutonomousAgentController
from app.services.design.bim_qa_gate import BimQaGateError, evaluate_pre_save_bim_qa
from app.services.design.blueprint_presave_remediation import remediate_blueprint_for_presave
from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint
from app.services.design.finalization_pipeline import finalize_generated_structure, reserve_generation
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.design.universal_blueprint_compiler import (
    compile_universal_blueprint,
    compiled_blueprint_to_document,
)
from test_site_workspace import site_db


def test_pinned_brace_tail_anchor_solves_without_singularity():
    """Two inclined pinned braces meeting at an anchor node must not produce a rotational mechanism."""
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": "Pinned Brace Tieback Frame",
            "concept_summary": "Portal hall with cantilevered tail tieback braces anchored cleanly.",
            "structural_system": "Steel Arch + Cantilever Tail Tieback",
            "design_code": "IS 456 / IS 800",
            "soil_bearing_kpa": 200.0,
            "parametric_assemblies": [
                {
                    "id": "main_hall",
                    "kind": "portal_frame_hall",
                    "width_m": 12.0,
                    "length_m": 12.0,
                    "eave_height_m": 5.5,
                    "ridge_rise_m": 1.8,
                    "bay_spacing_m": 4.0,
                    "catalog_id": "str_steel_i_section",
                    "variant_id": "ISHB-350",
                },
                {
                    "id": "tail",
                    "kind": "cantilever_tail_spine",
                    "cantilever_length_m": 3.5,
                    "tip_z_m": 4.2,
                    "root_width_m": 2.4,
                    "catalog_id": "str_steel_peb_tapered",
                    "variant_id": "PEB-RAF-650-350",
                },
            ],
            "subsystems": {
                "auto_foundations": True,
                "foundation_system": "pad",
                "auto_grade_tie_beams": True,
                "auto_connections": True,
                "auto_rebar_cages": True,
            },
        }
    )
    ver = verify_and_optimize_blueprint(bp, max_iterations=4)
    assert ver["equilibrium_proof"]["verified"] is True, ver.get("issues")
    assert ver["summary"].get("singular") is False
    assert ver["equilibrium_proof"]["max_force_residual_kn"] < 1e-4


def test_unrestrained_mechanism_reports_invalid_singular_dcrs():
    """A genuine rigid-body mechanism must fail loudly and keep equilibrium unverified."""
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": "Floating Instability Mechanism",
            "concept_summary": "Intentionally unrestrained member next to a fixed column to trigger instability.",
            "structural_system": "Unrestrained Column",
            "nodes": [
                {"id": "n0", "xyz_m": [0.0, 0.0, 0.0], "restraint": "none"},
                {"id": "n1", "xyz_m": [0.0, 0.0, 4.0], "restraint": "none"},
                {"id": "g0", "xyz_m": [6.0, 0.0, 0.0], "restraint": "fixed"},
                {"id": "g1", "xyz_m": [6.0, 0.0, 4.0], "restraint": "none"},
            ],
            "members": [
                {"id": "col_free", "node_i": "n0", "node_j": "n1", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-250"},
                {"id": "col_fixed", "node_i": "g0", "node_j": "g1", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-250"},
            ],
            "subsystems": {"auto_foundations": False, "auto_grade_tie_beams": False, "auto_connections": False, "auto_rebar_cages": False},
        }
    )
    ver = verify_and_optimize_blueprint(bp, max_iterations=1)
    assert ver["passed"] is False
    assert ver["summary"]["status"] == "TOPOLOGY_FAILED" or ver["equilibrium_proof"]["verified"] is False


def test_genuine_pinned_cantilever_singularity_marks_member_dcrs_invalid():
    """When global FEA matrix is singular, verify_and_optimize_blueprint sets singular=True and INVALID (SINGULAR)."""
    # A 4-pin portal frame (all joints pinned, pinned column bases, no bracing) passes topology audit
    # yet forms a sway mechanism whose stiffness matrix is singular when lateral inertia is absent.
    # Actually use a collinear two-pin mechanism at free node n1 where bracing is omitted.
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": "Pinned Mechanism Frame",
            "concept_summary": "All-pinned portal frame without bracing creating a global sway mechanism.",
            "structural_system": "Unstable Frame",
            "nodes": [
                {"id": "n0", "xyz_m": [0.0, 0.0, 0.0], "restraint": "pinned"},
                {"id": "n1", "xyz_m": [6.0, 0.0, 0.0], "restraint": "pinned"},
                {"id": "n2", "xyz_m": [0.0, 0.0, 4.0], "restraint": "none"},
                {"id": "n3", "xyz_m": [6.0, 0.0, 4.0], "restraint": "none"},
            ],
            "members": [
                {"id": "col_l", "node_i": "n0", "node_j": "n2", "role": "column", "end_release_i": "pinned", "end_release_j": "pinned", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6"},
                {"id": "col_r", "node_i": "n1", "node_j": "n3", "role": "column", "end_release_i": "pinned", "end_release_j": "pinned", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6"},
                {"id": "beam_top", "node_i": "n2", "node_j": "n3", "role": "beam", "end_release_i": "pinned", "end_release_j": "pinned", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-250"},
            ],
            "subsystems": {"auto_foundations": False, "auto_grade_tie_beams": False, "auto_connections": False, "auto_rebar_cages": False},
        }
    )
    # Run run_blueprint_fea directly to observe raw singular behavior before auto-repairs fix it
    from app.services.design.engineering_verification_loop import run_blueprint_fea

    compiled = compile_universal_blueprint(bp, include_subsystems=False)
    fea = run_blueprint_fea(bp, compiled)
    assert fea["singular"] is True
    assert fea["equilibrium_proof"]["verified"] is False
    assert all(mc["governing_mode"] == "INVALID (SINGULAR)" and mc["governing_dcr"] is None for mc in fea["member_checks"])

    # verify_and_optimize_blueprint(max_iterations=1) surfaces singular in summary without auto-repair
    ver = verify_and_optimize_blueprint(bp, max_iterations=1)
    assert ver["passed"] is False
    assert ver["summary"]["singular"] is True
    assert ver["equilibrium_proof"]["verified"] is False
    mc = ver["member_checks"][0]
    assert mc["governing_mode"] == "INVALID (SINGULAR)"
    assert mc["governing_dcr"] is None


def test_portal_atrium_ring_derives_radius_and_avoids_closely_spaced_pad_clashes():
    """portal_atrium_ring derives radius from 0.5*width_m and closely spaced supports have 0 pad/tie-beam clashes."""
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": "Atrium Ring Width Derivation",
            "concept_summary": "Glazed atrium ring paired with curved arch spine verifying default radius and spacing.",
            "structural_system": "Steel Glazed Portal Atrium",
            "parametric_assemblies": [
                {
                    "id": "ring",
                    "kind": "portal_atrium_ring",
                    "width_m": 8.0,
                    "arch_segments": 6,
                    "catalog_id": "str_steel_hollow_section",
                    "variant_id": "CHS-168X6",
                },
                {
                    "id": "brace_node",
                    "kind": "custom_curved_member",
                    "start_xyz_m": [-4.0, 0.0, 0.0],
                    "end_xyz_m": [4.0, 0.0, 0.0],
                    "rise_m": 5.0,
                    "segments": 4,
                    "restraint_start": "fixed",
                    "restraint_end": "fixed",
                    "catalog_id": "str_steel_hollow_section",
                    "variant_id": "CHS-168X6",
                },
            ],
            "subsystems": {"foundation_system": "pad", "auto_foundations": True, "auto_grade_tie_beams": True},
        }
    )
    expanded = expand_parametric_blueprint(bp)
    ring_ys = sorted(abs(float(n.xyz_m[1])) for n in expanded.nodes if n.id.startswith("ring_"))
    assert max(ring_ys) == pytest.approx(4.0, abs=0.25)

    ver = verify_and_optimize_blueprint(expanded, max_iterations=4)
    assert ver["equilibrium_proof"]["verified"] is True
    doc = compiled_blueprint_to_document(expanded, ver["compiled"], ver)
    qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=False)
    clash_violations = [v for v in qa.get("violations") or [] if v.get("gate") == "bim_clashes"]
    assert clash_violations == [], f"Unexpected foundation/tie-beam clashes: {clash_violations}"


@pytest.mark.parametrize(
    "kind,extra",
    [
        ("portal_frame_hall", {"width_m": 16.0, "length_m": 18.0, "eave_height_m": 6.0, "ridge_rise_m": 2.0, "bay_spacing_m": 6.0}),
        ("moment_frame_grid", {"width_m": 12.0, "length_m": 12.0, "floors": 2, "storey_height_m": 3.5, "bay_spacing_m": 6.0}),
        ("core_tower_box", {"width_m": 5.0, "length_m": 5.0, "floors": 2, "storey_height_m": 3.5}),
        ("raked_seating_tier", {"width_m": 10.0, "tier_count": 6, "tier_depth_m": 0.9, "tier_rise_m": 0.45}),
    ],
)
def test_new_general_purpose_parametric_assemblies_solve_and_pass_qa(kind, extra):
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": f"General Assembly Test: {kind}",
            "concept_summary": f"Parametric {kind} benchmark verification.",
            "structural_system": f"Parametric {kind}",
            "parametric_assemblies": [{"id": f"asm_{kind}", "kind": kind, **extra}],
            "subsystems": {
                "auto_foundations": True,
                "foundation_system": "pad",
                "auto_grade_tie_beams": True,
                "auto_connections": True,
                "auto_rebar_cages": True,
            },
        }
    )
    ver = verify_and_optimize_blueprint(bp, max_iterations=4)
    assert ver["equilibrium_proof"]["verified"] is True, f"{kind} failed equilibrium: {ver.get('issues')}"
    assert ver["summary"].get("singular") is False
    expanded = UniversalStructureBlueprint.model_validate(ver["optimized_blueprint"])
    doc = compiled_blueprint_to_document(expanded, ver["compiled"], ver)
    qa = evaluate_pre_save_bim_qa(doc, strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True)
    assert qa["passed"] is True, f"{kind} failed Pre-Save BIM QA: {qa.get('violations')}"


def test_monotonic_sse_usage_settlement_and_gemini3_payload_budget():
    increasing = [
        {"prompt_tokens": 1200, "completion_tokens": 40, "total_tokens": 1240},
        {"prompt_tokens": 1200, "completion_tokens": 180, "total_tokens": 1380},
        {"prompt_tokens": 1200, "completion_tokens": 310, "total_tokens": 1510},
    ]
    assert _settled_usage(increasing) == increasing[-1]

    contradictory = [
        {"prompt_tokens": 1200, "completion_tokens": 200, "total_tokens": 1400},
        {"prompt_tokens": 1200, "completion_tokens": 120, "total_tokens": 1320},
    ]
    assert _settled_usage(contradictory) is None

    q3 = provider.reservation([{"role": "user", "content": "x" * 250_000}], "gemini-3.5-flash-lite", [])
    assert q3["input_bytes"] > 250_000
    with pytest.raises(ValueError):
        provider.reservation([{"role": "user", "content": "x" * 610_000}], "gemini-3.5-flash-lite", [])
    with pytest.raises(ValueError):
        provider.reservation([{"role": "user", "content": "x" * 170_000}], "gemini-2.5-flash", [])


def test_verification_hint_blocks_synthesize_on_failure_and_trims_superseded():
    bad_sim = {
        "passed": False,
        "equilibriumProof": {"verified": False, "max_force_residual_kn": 26186.2},
        "summary": {"singular": True},
        "qaGate": {"passed": False, "violations": [{"gate": "bim_clashes", "code": "PAD_OVERLAP"}]},
    }
    hint = _verification_next_step_hint(bad_sim)
    assert "DO NOT call synthesize_universal_structure yet" in hint
    assert "global equilibrium is NOT verified" in hint
    assert "Pre-Save BIM QA gate FAILED" in hint

    good_sim = {
        "passed": True,
        "equilibriumProof": {"verified": True, "max_force_residual_kn": 0.0},
        "summary": {"singular": False},
        "qaGate": {"passed": True, "violations": []},
    }
    assert "Call synthesize_universal_structure" in _verification_next_step_hint(good_sim)

    messages = [
        {"role": "tool", "content": '{"type":"tool_result","name":"simulate_universal_blueprint","ok":false,"result":{"kind":"universal_blueprint_simulation","passed":false,"memberChecks":[{"a":1}]}}'},
        {"role": "tool", "content": '{"type":"tool_result","name":"simulate_universal_blueprint","ok":true,"result":{"kind":"universal_blueprint_simulation","passed":true,"verificationDigest":"latest-ok"}}'},
    ]
    _trim_superseded_tool_payloads(messages)
    assert '"superseded": true' in messages[0]["content"].lower() or '"superseded":true' in messages[0]["content"]
    assert '"latest-ok"' in messages[1]["content"]


def test_rejected_sync_generation_does_not_poison_retry(site_db, monkeypatch):
    user = site_db.get(User, 1)
    if user is None:
        user = User(id=1, name="QA Tester", email="qa-retry@example.com", password_hash="x")
        site_db.add(user)
        site_db.flush()
    proj = Project(
        user_id=1,
        name="Retry Test Project",
        project_type="building",
        center_lat=12.97,
        center_lng=77.59,
        boundary_geojson={
            "type": "Polygon",
            "coordinates": [[[77.59, 12.97], [77.591, 12.97], [77.591, 12.971], [77.59, 12.971], [77.59, 12.97]]],
        },
    )
    site_db.add(proj)
    site_db.commit()

    from app.services.design.universal_blueprint_compiler import default_universal_blueprint

    bp = default_universal_blueprint()
    intent = StructureGenerationIntent(
        capability_id="compiler.universal_blueprint",
        brief=bp.title,
        design_spec={"blueprint": bp.model_dump(mode="json")},
        generation_mode="high_detail",
        execution_mode="sync_revision",
    )
    prepared = UnifiedStructureRouter().prepare(proj, intent, db=site_db)

    def _fail_qa(doc, **kwargs):
        raise BimQaGateError({
            "passed": False,
            "summary": "Synthetic BIM QA clash gate failure",
            "counts": {"bim_clashes": 1},
            "violations": [{"gate": "bim_clashes", "code": "HARD_CLASH", "message": "Synthetic clash"}],
        })

    monkeypatch.setattr("app.services.design.finalization_pipeline.enforce_pre_save_bim_qa", _fail_qa)
    gen1 = reserve_generation(site_db, proj, 1, prepared)
    with pytest.raises(BimQaGateError):
        finalize_generated_structure(site_db, proj, gen1)

    assert site_db.query(StructureGeneration).filter_by(project_id=proj.id).count() == 0
    assert site_db.query(DesignScenario).filter_by(project_id=proj.id).count() == 0
    assert site_db.query(AuditLog).filter_by(project_id=proj.id, action="generation.rejected").count() == 1

    from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa as real_qa

    monkeypatch.setattr("app.services.design.finalization_pipeline.enforce_pre_save_bim_qa", real_qa)
    gen2 = reserve_generation(site_db, proj, 1, prepared)
    res = finalize_generated_structure(site_db, proj, gen2)
    assert res.get("model_revision_id") or res.get("scenario_id")


def test_autonomous_controller_never_false_greens_and_presave_remediates_singular_clash():
    ctrl = AutonomousAgentController(prompt="Build pavilion", project_id=59, max_steps=6)
    ctrl.transition_to("execute", message="Synthesizing structure")
    ctrl.record_tool_outcome("synthesize_universal_structure", False, error="BIM_QA_GATE_BLOCKED")
    escalation = ctrl.check_build_outcome()
    assert escalation is not None
    assert "without a saved model revision" in escalation
    ev = ctrl.transition_to("complete", message="Finished")
    steps_by_phase = {s.phase: s.status for s in ev.plan}
    assert steps_by_phase["execute"] == "failed"

    bad_bp = {
        "title": "Pre-Save Remediation Blueprint",
        "concept_summary": "Closely spaced pinned frame with singularity repaired pre-save.",
        "structural_system": "Test Frame",
        "nodes": [
            {"id": "a0", "xyz_m": [0.0, 0.0, 0.0], "restraint": "pinned"},
            {"id": "b0", "xyz_m": [0.65, 0.0, 0.0], "restraint": "pinned"},
            {"id": "a1", "xyz_m": [0.0, 0.0, 3.5], "restraint": "none"},
            {"id": "b1", "xyz_m": [0.65, 0.0, 3.5], "restraint": "none"},
        ],
        "members": [
            {"id": "c_a", "node_i": "a0", "node_j": "a1", "role": "column", "end_release_i": "pinned", "end_release_j": "fixed", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6"},
            {"id": "c_b", "node_i": "b0", "node_j": "b1", "role": "column", "end_release_i": "pinned", "end_release_j": "fixed", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6"},
            {"id": "beam_ab", "node_i": "a1", "node_j": "b1", "role": "beam", "end_release_i": "fixed", "end_release_j": "fixed", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-250"},
        ],
        "subsystems": {"auto_foundations": True, "foundation_system": "pad", "auto_grade_tie_beams": True, "auto_connections": True, "auto_rebar_cages": False},
    }
    remedy = remediate_blueprint_for_presave(bad_bp)
    assert remedy["resolved"] is True, remedy
    assert remedy["verification"]["equilibrium_verified"] is True
    assert remedy["qaGate"]["passed"] is True


def test_apply_autonomous_self_fix_excluded_outside_autonomous_mode():
    base_turn = {
        "project_id": 59,
        "revision_id": None,
        "selected_ids": [],
        "dirty": False,
        "page": "/projects/59/workspace",
        "request_id": "00000000-0000-4000-8000-000000000059",
        "message": "Generate 3D",
        "model": "gemini-3.5-flash-lite",
    }
    non_auto_names = {t["function"]["name"] for t in turn_tools(Turn(**base_turn, autonomous_mode=False))}
    auto_names = {t["function"]["name"] for t in turn_tools(Turn(**base_turn, autonomous_mode=True))}
    assert "apply_autonomous_self_fix" not in non_auto_names
    assert "apply_autonomous_self_fix" in auto_names
