"""Unit tests for Wave 5 hardened autonomous budgets, numerical/QA separation, and non-repairable S3 CDE comments."""

from __future__ import annotations

from types import SimpleNamespace

from app.services.assistant.auto_verify import ValidationFinding, findings_from_tool_result
from app.services.assistant.autonomous_agent import (
    MAX_AUTONOMOUS_STEPS,
    MAX_SELF_FIX_ITERATIONS,
    AutonomousAgentController,
)
from app.services.governance.self_healing import (
    MAX_REPAIR_ITERATIONS,
    BoundedSelfHealingLoop,
    RepairBudget,
)


def test_autonomous_controller_enforces_12_step_and_4_repair_bounds():
    assert MAX_AUTONOMOUS_STEPS == 12
    assert MAX_SELF_FIX_ITERATIONS == 4

    ctrl = AutonomousAgentController(
        prompt="Build bridge",
        project_id=1,
        revision_id=1,
        max_steps=99,
        max_self_fix_iterations=99,
    )
    assert ctrl.state.max_steps == 12
    assert ctrl.state.max_self_fix_iterations == 4

    # Advance 12 steps -> step 13 is blocked and escalates
    for idx in range(12):
        ctrl.transition_to("execute" if idx < 11 else "validate", message=f"Step {idx + 1}")
    assert ctrl.state.step_index == 12
    assert ctrl.should_finalize() is True

    ctrl.transition_to("self_fix", message="Attempt step 13")
    assert ctrl.state.step_index == 12
    assert ctrl.state.budget_exhausted is True
    assert ctrl.state.escalated is True

    # Self-fix cap = 4; 5th call cannot increment past 4 and escalates
    ctrl2 = AutonomousAgentController(prompt="Fix building", project_id=1, revision_id=1)
    for i in range(4):
        f = ValidationFinding(
            code=f"REBAR_DEFECT_{i}",
            gate="rebar",
            severity="critical",
            message=f"Defect {i}",
            repairable=True,
        )
        ctrl2.record_validation([f], revision_id=i + 1)
        ev = ctrl2.record_self_fix({
            "revisionId": i + 2,
            "before_failures": [f"REBAR_DEFECT_{i}"],
            "after_failures": [f"REBAR_DEFECT_{i + 1}"],
            "changes": [{"field": "cover", "step": i + 1}],
            "resolved": False,
        })
        assert ev.attempt == i + 1
    assert ctrl2.state.self_fix_attempt == 4

    ev5 = ctrl2.record_self_fix({
        "revisionId": 6,
        "before_failures": ["REBAR_DEFECT_4"],
        "after_failures": [],
        "changes": [{"field": "cover"}],
        "resolved": True,
    })
    assert ctrl2.state.self_fix_attempt == 4
    assert ctrl2.state.budget_exhausted is True
    assert ctrl2.state.escalated is True
    assert ev5.resolved is False
    assert ev5.changes == []


def test_nested_delegation_cannot_reset_autonomous_or_self_healing_budgets():
    exec_ctx = SimpleNamespace(project_id=1, revision_id=1)
    parent = AutonomousAgentController(
        prompt="Parent workflow",
        project_id=1,
        revision_id=1,
        exec_context=exec_ctx,
    )
    for _ in range(5):
        parent.transition_to("execute")
    for i in range(2):
        parent.record_validation(
            [ValidationFinding(code=f"ERR_{i}", gate="qa", severity="critical", message=f"m{i}", repairable=True)],
            revision_id=i + 1,
        )
        parent.record_self_fix({
            "revisionId": i + 2,
            "before_failures": [f"ERR_{i}"],
            "after_failures": [f"ERR_{i + 1}"],
            "changes": [{"i": i}],
            "resolved": False,
        })

    assert parent.state.step_index == 5
    assert parent.state.self_fix_attempt == 2

    # Spawned sub-controller AND controller initialized from exec_context share the same budget ledger
    child = parent.spawn_subcontroller(prompt="Nested sub-agent", max_steps=12, max_self_fix_iterations=4)
    sibling = AutonomousAgentController(prompt="Context sibling", exec_context=exec_ctx, max_steps=12, max_self_fix_iterations=4)
    assert child.state.delegation_depth == 1
    assert child.state.step_index == 5
    assert child.state.self_fix_attempt == 2

    for i in range(2, 4):
        child.record_validation(
            [ValidationFinding(code=f"ERR_{i}", gate="qa", severity="critical", message=f"m{i}", repairable=True)],
            revision_id=i + 1,
        )
        child.record_self_fix({
            "revisionId": i + 2,
            "before_failures": [f"ERR_{i}"],
            "after_failures": [f"ERR_{i + 1}"],
            "changes": [{"i": i}],
            "resolved": False,
        })

    assert child.state.self_fix_attempt == 4
    assert parent.state.self_fix_attempt == 4
    assert sibling.state.self_fix_attempt == 4

    # Attempting one more repair in sibling/child fails closed without resetting budget
    sibling.record_self_fix({
        "revisionId": 99,
        "before_failures": ["ERR_4"],
        "after_failures": [],
        "changes": [{"i": 99}],
        "resolved": True,
    })
    assert sibling.state.budget_exhausted is True
    assert sibling.state.self_fix_attempt == 4
    assert parent.state.self_fix_attempt == 4

    # BoundedSelfHealingLoop nested delegation via RepairBudget / spawn_subloop
    assert MAX_REPAIR_ITERATIONS == 4
    shared = RepairBudget(max_iterations=MAX_REPAIR_ITERATIONS)
    outer = BoundedSelfHealingLoop(budget=shared)

    def _eval_idx(st):
        return [{"check_id": f"chk_{st.get('n', 0)}", "status": "FAIL", "message": f"Fail {st.get('n', 0)}"}]

    def _repair_with_nested(st, _failures, step):
        nxt = {**st, "n": step}
        if step == 2:
            # Nested sub-loop attempts to run a full 4-iteration budget, but only 2 remain!
            sub = outer.spawn_subloop(max_iterations=4)
            sub_res = sub.run(
                {"n": 100},
                _eval_idx,
                lambda s, _f, k: {**s, "n": 100 + k},
            )
            assert sub_res.converged is False
            assert sub_res.iterations_used <= 4
        return nxt

    outer_res = outer.run({"n": 0}, _eval_idx, _repair_with_nested)
    assert outer_res.converged is False
    assert shared.iterations_used == 4
    assert outer_res.iterations_used == 4


def test_numerical_iterations_separated_from_4_repair_budget():
    ctrl = AutonomousAgentController(prompt="Design steel frame", project_id=1, revision_id=1)

    # 50 inner FEA/fixed-point iterations do NOT consume any of the 4 structural/QA repair attempts
    ctrl.record_numerical_iterations(30, solver="p_delta_fea")
    ctrl.record_execution("design_steel_structure", {"revisionId": 10, "fea_iterations": 20})
    assert ctrl.state.numerical_iterations_used == 50
    assert ctrl.state.self_fix_attempt == 0

    # All 4 structural/QA self-fix attempts remain available
    for i in range(4):
        ctrl.record_validation(
            [ValidationFinding(code=f"STEEL_CONN_{i}", gate="steel", severity="critical", message=f"conn {i}", repairable=True)],
            revision_id=10 + i,
        )
        ctrl.record_self_fix({
            "revisionId": 11 + i,
            "before_failures": [f"STEEL_CONN_{i}"],
            "after_failures": [f"STEEL_CONN_{i + 1}"],
            "changes": [{"section": f"ISMB{350 + i * 50}"}],
            "numerical_iterations_used": 10,
            "resolved": False,
        })
    assert ctrl.state.self_fix_attempt == 4
    assert ctrl.state.numerical_iterations_used == 90

    # BoundedSelfHealingLoop also separates numerical_iterations_used from iterations_used (<= 4)
    loop = BoundedSelfHealingLoop(max_iterations=4)
    res = loop.run(
        {"n": 0},
        lambda st: [] if st["n"] >= 2 else [{"check_id": f"c_{st['n']}", "status": "FAIL", "message": "ur>1"}],
        lambda st, _f, step: {**st, "n": step, "_numerical_iterations_delta": 25},
    )
    assert res.converged is True
    assert res.iterations_used == 2
    assert res.numerical_iterations_used == 50


def test_cde_open_comments_blocking_is_non_repairable_and_escalates():
    cde_report = {
        "kind": "cde_evaluation_report",
        "allowed": False,
        "current_state": "Shared",
        "target_state": "Published",
        "suitability_code": "A1",
        "blocking_reasons": [
            "1 open S3 review comment(s) block promotion to Published without formal exception records."
        ],
    }
    findings = findings_from_tool_result("evaluate_cde_status", cde_report)
    assert len(findings) == 1
    assert findings[0].code == "CDE_OPEN_COMMENTS_BLOCKING"
    assert findings[0].repairable is False

    # Even if an upstream payload marks CDE_OPEN_COMMENTS_BLOCKING as repairable=True, auto_verify forces False
    forced = findings_from_tool_result(
        "evaluate_cde_status",
        {
            "findings": [
                {
                    "gate": "ISO 19650 CDE",
                    "code": "CDE_OPEN_COMMENTS_BLOCKING",
                    "severity": "critical",
                    "message": "Open human comment CMT-1",
                    "repairable": True,
                }
            ]
        },
    )
    assert len(forced) == 1
    assert forced[0].repairable is False

    # AutonomousAgentController escalates immediately instead of entering self_fix
    ctrl = AutonomousAgentController(prompt="Publish model", project_id=1, revision_id=1)
    has_fail, should_esc, reason = ctrl.record_validation(findings, revision_id=1)
    assert has_fail is True
    assert should_esc is True
    assert ctrl.state.escalated is True
    assert "CDE_OPEN_COMMENTS_BLOCKING" in (reason or "")
    self_fix_step = next(s for s in ctrl.state.plan if s.phase == "self_fix")
    assert self_fix_step.status == "skipped"

    # Deprecated B1 suitability code remains repairable
    dep_findings = findings_from_tool_result(
        "evaluate_cde_status",
        {
            "kind": "cde_evaluation_report",
            "allowed": False,
            "blocking_reasons": ["Deprecated suitability code 'B1' (B1-Bn banned under ISO 19650)."],
        },
    )
    assert dep_findings[0].code == "CDE_DEPRECATED_SUITABILITY"
    assert dep_findings[0].repairable is True
