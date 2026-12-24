"""6-Phase Autonomous Multi-Step & Iterative Self-Fix State Machine for StruvoCivil Assistant."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.assistant.auto_verify import ValidationFinding, findings_from_tool_result

AgentPhaseLiteral = Literal["plan", "project_setup", "execute", "validate", "self_fix", "complete"]

PHASE_ORDER: tuple[AgentPhaseLiteral, ...] = (
    "plan",
    "project_setup",
    "execute",
    "validate",
    "self_fix",
    "complete",
)

MAX_AUTONOMOUS_STEPS = 12
MAX_SELF_FIX_ITERATIONS = 4

_PLAN_TOOLS = frozenset({
    "ask_engineering_clarification",
    "propose_engineering_plan",
    "prepare_design_brief",
    "analyze_site_context",
    "plan_earthworks_grading",
    "explore_architecture_options",
    "generate_site_tradeoffs",
    "search_universal_library",
    "record_drawing_brief",
    "simulate_universal_blueprint",
    "plan_bespoke_project",
    "switch_active_studio",
    "generate_studio_2d_sheet",
    "cad2d_inspect_document",
    "cad2d_preview_bim_sync",
    "cad2d_list_engines",
})

_SETUP_TOOLS = frozenset({"create_project"})

_EXECUTE_TOOLS = frozenset({
    "generate_3d_model",
    "build_master_structure",
    "design_steel_structure",
    "design_architecture_studio",
    "design_structural_studio",
    "design_mepf_studio",
    "design_civil_infra_studio",
    "propagate_cross_discipline_changes",
    "compose_mega_project",
    "synthesize_universal_structure",
    "edit_3d_model",
    "patch_selected_zone",
    "add_local_civil_feature",
    "insert_universal_component",
    "explode_rebar_cage",
    "cad2d_inspect_document",
    "cad2d_apply_commands",
    "cad2d_calibrate_and_trace_underlay",
    "cad2d_manage_sheet_set",
    "cad2d_slice_section",
    "cad2d_preview_bim_sync",
    "cad2d_export_and_publish",
    "cad2d_list_engines",
})

_VALIDATE_TOOLS = frozenset({
    "run_bim_qa_gate",
    "validate_ifc_ids",
    "audit_bim_coordination",
    "evaluate_cde_status",
    "inspect_3d_model",
    "run_structural_check",
    "audit_reinforcement",
    "verify_and_repair_3d_model",
    "cad2d_inspect_document",
    "cad2d_preview_bim_sync",
    "cad2d_list_engines",
})

_SELF_FIX_TOOLS = frozenset({
    "apply_autonomous_self_fix",
    "cad2d_inspect_document",
    "cad2d_apply_commands",
    "cad2d_calibrate_and_trace_underlay",
    "cad2d_manage_sheet_set",
    "cad2d_slice_section",
    "cad2d_preview_bim_sync",
    "cad2d_export_and_publish",
    "cad2d_list_engines",
})


class TaskPlanStep(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    phase: AgentPhaseLiteral
    target_tool: str | None = None
    expected_gate: str | None = None
    status: Literal["pending", "in_progress", "done", "failed", "skipped"] = "pending"
    detail: str = ""


class AgentPhaseEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Literal["agent_phase"] = "agent_phase"
    phase: AgentPhaseLiteral
    step_index: int = Field(ge=0, le=MAX_AUTONOMOUS_STEPS)
    plan: list[TaskPlanStep] = Field(default_factory=list)
    message: str = ""


class ValidationFindingEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Literal["validation_finding"] = "validation_finding"
    gate: str
    severity: Literal["critical", "major", "minor", "info"]
    code: str
    message: str
    element_ids: list[str] = Field(default_factory=list)
    repairable: bool = False
    repair_hint: str = ""


class SelfFixAttemptEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Literal["self_fix_attempt"] = "self_fix_attempt"
    attempt: int = Field(ge=1, le=MAX_SELF_FIX_ITERATIONS)
    max_attempts: int = Field(ge=1, le=MAX_SELF_FIX_ITERATIONS)
    root_cause: str
    target_action: str
    before_failures: list[str] = Field(default_factory=list)
    after_failures: list[str] = Field(default_factory=list)
    resolved: bool = False
    changes: list[dict[str, Any]] = Field(default_factory=list)


class AutonomousRunState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    phase: AgentPhaseLiteral = "plan"
    step_index: int = Field(default=0, ge=0, le=MAX_AUTONOMOUS_STEPS)
    max_steps: int = Field(default=MAX_AUTONOMOUS_STEPS, ge=1, le=MAX_AUTONOMOUS_STEPS)
    self_fix_attempt: int = Field(default=0, ge=0, le=MAX_SELF_FIX_ITERATIONS)
    max_self_fix_iterations: int = Field(default=MAX_SELF_FIX_ITERATIONS, ge=0, le=MAX_SELF_FIX_ITERATIONS)
    numerical_iterations_used: int = Field(default=0, ge=0)
    delegation_depth: int = Field(default=0, ge=0)
    budget_exhausted: bool = False
    active_project_id: int | None = None
    active_revision_id: int | None = None
    last_validated_revision_id: int | None = None
    has_executed_mutation: bool = False
    has_validated: bool = False
    plan: list[TaskPlanStep] = Field(default_factory=list)
    findings: list[ValidationFinding] = Field(default_factory=list)
    self_fix_history: list[SelfFixAttemptEvent] = Field(default_factory=list)
    executed_tools: list[str] = Field(default_factory=list)
    failure_signatures: list[str] = Field(default_factory=list)
    stagnated: bool = False
    escalated: bool = False
    escalation_reason: str | None = None
    completed: bool = False
    verified_pass: bool = False
    unverified_evidence_warnings: list[str] = Field(default_factory=list)


class AutonomousBudgetLedger:
    """Non-resettable shared budget ledger inherited across nested sub-controllers."""

    def __init__(
        self,
        *,
        max_steps: int = MAX_AUTONOMOUS_STEPS,
        max_self_fix_iterations: int = MAX_SELF_FIX_ITERATIONS,
    ) -> None:
        self.max_steps: int = max(1, min(MAX_AUTONOMOUS_STEPS, int(max_steps)))
        self.max_self_fix_iterations: int = max(0, min(MAX_SELF_FIX_ITERATIONS, int(max_self_fix_iterations)))
        self.steps_used: int = 0
        self.self_fix_iterations_used: int = 0
        self.numerical_iterations_used: int = 0
        self._controllers: list[AutonomousAgentController] = []

    def bind(self, controller: AutonomousAgentController) -> None:
        if controller not in self._controllers:
            self._controllers.append(controller)
        self.sync_controller(controller)

    def sync_controller(self, controller: AutonomousAgentController) -> None:
        controller.state.max_steps = self.max_steps
        controller.state.max_self_fix_iterations = self.max_self_fix_iterations
        controller.state.step_index = min(self.max_steps, self.steps_used)
        controller.state.self_fix_attempt = min(self.max_self_fix_iterations, self.self_fix_iterations_used)
        controller.state.numerical_iterations_used = self.numerical_iterations_used

    def sync_all(self) -> None:
        for ctrl in self._controllers:
            self.sync_controller(ctrl)


def _normalize_finding_message(f: ValidationFinding) -> str:
    """Normalize Steel UR/connection/Gate 1-3 messages so minor numeric drift does not mask stagnation."""
    code_up = str(f.code or "").upper()
    gate_up = str(f.gate or "").upper()
    msg = str(f.message or "")[:160]
    if (
        code_up.startswith(("GATE1", "GATE2", "GATE3", "STEEL_", "STRUCTURAL_OVER_UTILIZATION"))
        or "MATH_TO_BIM" in gate_up
        or "STEEL" in gate_up
    ):
        import re as _re

        # Normalize floating-point UR/clearance values to 2 decimals to detect true stagnation
        msg = _re.sub(r"(\d+\.\d{2})\d+", r"\1", msg)
    return msg


def compute_failure_signature(findings: list[ValidationFinding]) -> str:
    """Return a deterministic signature of blocking (critical/major) findings for stagnation detection."""
    blocking = [f for f in findings if f.severity in ("critical", "major")]
    if not blocking:
        return ""
    normalized = sorted(
        {
            (
                f.gate,
                f.code,
                tuple(sorted(f.element_ids)),
                _normalize_finding_message(f),
            )
            for f in blocking
        }
    )
    encoded = json.dumps(normalized, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:20]


def build_default_plan(prompt: str, *, has_project: bool) -> list[TaskPlanStep]:
    """Create the initial 6-phase task plan for autonomous multi-step engineering execution."""
    needs_setup = not has_project or any(
        tok in prompt.lower()
        for tok in ("new project", "create project", "create a project", "initialize project")
    )
    steps: list[TaskPlanStep] = [
        TaskPlanStep(
            id="step_plan",
            title="Plan engineering workflow & design basis",
            phase="plan",
            target_tool="propose_engineering_plan",
            expected_gate="Design Basis & Catalog Mapping",
            status="in_progress",
        ),
        TaskPlanStep(
            id="step_project_setup",
            title="Initialize project with CRS, code profile & ISO 19650 WIP container",
            phase="project_setup",
            target_tool="create_project",
            expected_gate="ISO 19650 WIP Setup",
            status="pending" if needs_setup else "skipped",
            detail="" if needs_setup else "Using active project context",
        ),
        TaskPlanStep(
            id="step_execute",
            title="Generate & persist synchronous WIP 3D structural/BIM model",
            phase="execute",
            target_tool="build_master_structure",
            expected_gate="WIP ModelRevision Persisted",
            status="pending",
        ),
        TaskPlanStep(
            id="step_validate",
            title="Validate QA Gates 1-6, MEPF coordination, IDS 1.0 & CDE status",
            phase="validate",
            target_tool="run_bim_qa_gate",
            expected_gate="Pre-Save QA / Coordination / IDS / CDE",
            status="pending",
        ),
        TaskPlanStep(
            id="step_self_fix",
            title="Iteratively self-fix detected defects & re-validate",
            phase="self_fix",
            target_tool="apply_autonomous_self_fix",
            expected_gate="Zero Critical/Major Findings",
            status="pending",
        ),
        TaskPlanStep(
            id="step_complete",
            title="Finalize verified engineering report or escalate blockers",
            phase="complete",
            target_tool=None,
            expected_gate="Verified Summary",
            status="pending",
        ),
    ]
    return steps


class AutonomousAgentController:
    """Bounded 6-phase state machine controlling autonomous multi-step execution & self-fix."""

    def __init__(
        self,
        *,
        prompt: str,
        project_id: int | None = None,
        revision_id: int | None = None,
        max_steps: int = MAX_AUTONOMOUS_STEPS,
        max_self_fix_iterations: int = MAX_SELF_FIX_ITERATIONS,
        parent_controller: AutonomousAgentController | None = None,
        budget_ledger: AutonomousBudgetLedger | None = None,
        exec_context: Any = None,
    ) -> None:
        if parent_controller is not None:
            ledger = parent_controller._budget
            delegation_depth = parent_controller.state.delegation_depth + 1
        elif budget_ledger is not None:
            ledger = budget_ledger
            delegation_depth = 1
        elif exec_context is not None and isinstance(getattr(exec_context, "_autonomous_budget", None), AutonomousBudgetLedger):
            ledger = exec_context._autonomous_budget
            delegation_depth = 1
        else:
            ledger = AutonomousBudgetLedger(
                max_steps=max_steps,
                max_self_fix_iterations=max_self_fix_iterations,
            )
            delegation_depth = 0
            if exec_context is not None:
                try:
                    setattr(exec_context, "_autonomous_budget", ledger)
                except Exception:
                    pass

        self._budget = ledger
        self.parent_controller = parent_controller
        self.state = AutonomousRunState(
            phase="plan",
            step_index=min(ledger.max_steps, ledger.steps_used),
            max_steps=ledger.max_steps,
            self_fix_attempt=min(ledger.max_self_fix_iterations, ledger.self_fix_iterations_used),
            max_self_fix_iterations=ledger.max_self_fix_iterations,
            numerical_iterations_used=ledger.numerical_iterations_used,
            delegation_depth=delegation_depth,
            active_project_id=project_id,
            active_revision_id=revision_id,
            plan=build_default_plan(prompt, has_project=project_id is not None),
        )
        self._budget.bind(self)
        self._current_round_findings: list[ValidationFinding] = []
        self._ran_fix_since_last_validate: bool = False
        self._phase_ok: set[str] = set()
        self._phase_failed: set[str] = set()
        self._attempted_execute: bool = False
        self._last_execute_error: str | None = None

    def spawn_subcontroller(
        self,
        *,
        prompt: str,
        project_id: int | None = None,
        revision_id: int | None = None,
        max_steps: int = MAX_AUTONOMOUS_STEPS,
        max_self_fix_iterations: int = MAX_SELF_FIX_ITERATIONS,
    ) -> AutonomousAgentController:
        """Delegate to a nested sub-controller while strictly inheriting the non-resettable root budget."""
        _ = (max_steps, max_self_fix_iterations)
        return AutonomousAgentController(
            prompt=prompt,
            project_id=project_id if project_id is not None else self.state.active_project_id,
            revision_id=revision_id if revision_id is not None else self.state.active_revision_id,
            parent_controller=self,
        )

    def record_numerical_iterations(self, iterations: int, *, solver: str | None = None) -> int:
        """Track inner FEA/fixed-point iterations separately from the 4-repair structural/QA budget."""
        _ = solver
        delta = max(0, int(iterations))
        if delta > 0:
            self._budget.numerical_iterations_used += delta
            self._budget.sync_all()
        return self.state.numerical_iterations_used

    def _extract_numerical_iterations(self, result: dict[str, Any]) -> None:
        if not isinstance(result, dict):
            return
        for key in ("numerical_iterations_used", "solver_iterations", "fea_iterations", "fixed_point_iterations"):
            raw = result.get(key)
            if raw is not None and not isinstance(raw, bool):
                try:
                    val = int(raw)
                except (TypeError, ValueError):
                    continue
                if val > 0:
                    self.record_numerical_iterations(val, solver=key)
                    break

    def record_tool_outcome(self, tool_name: str, ok: bool, *, error: str | None = None, args: dict[str, Any] | None = None) -> None:
        """Track real tool outcomes so phases are only marked done when a tool actually succeeded."""
        phase = self.classify_tool_phase(tool_name, args)
        if phase == "execute" and not tool_name.startswith("cad2d_"):
            self._attempted_execute = True
            if not ok:
                self._last_execute_error = (error or f"{tool_name} failed")[:400]
        if ok:
            if phase != "execute" or tool_name.startswith("cad2d_"):
                # Execute success for 3D builds is decided by record_execution (a persisted revision).
                self._phase_ok.add(phase)
        else:
            self._phase_failed.add(phase)
            self._update_plan_step(phase, "failed", detail=(error or f"{tool_name} failed")[:240])

    def check_build_outcome(self) -> str | None:
        """Escalate when an attempted autonomous build ended without any active model revision."""
        if self.state.escalated or not self._attempted_execute or self.state.active_revision_id is not None:
            return None
        reason = "Autonomous build ended without a saved model revision"
        if self._last_execute_error:
            reason += f": {self._last_execute_error}"
        self.state.escalated = True
        self.state.escalation_reason = reason[:600]
        self._update_plan_step("execute", "failed", detail=reason)
        return self.state.escalation_reason

    def _update_plan_step(
        self,
        phase: AgentPhaseLiteral,
        status: Literal["pending", "in_progress", "done", "failed", "skipped"],
        *,
        detail: str | None = None,
    ) -> None:
        for step in self.state.plan:
            if step.phase == phase:
                step.status = status
                if detail is not None:
                    step.detail = detail[:240]

    def transition_to(
        self,
        new_phase: AgentPhaseLiteral,
        *,
        message: str = "",
        advance_step: bool = True,
    ) -> AgentPhaseEvent:
        prev_phase = self.state.phase
        if prev_phase != new_phase and prev_phase != "complete":
            # Only a phase whose tools actually succeeded is "done"; never auto-promote unexecuted or
            # failed phases (the UI previously showed execute=done with zero saved models).
            for step in self.state.plan:
                if step.phase == prev_phase and step.status == "in_progress":
                    if prev_phase in self._phase_failed and prev_phase not in self._phase_ok:
                        step.status = "failed"
                    elif prev_phase in self._phase_ok or prev_phase == "plan":
                        step.status = "done"
                    else:
                        step.status = "pending"
        self.state.phase = new_phase
        if advance_step:
            if new_phase != "complete" and self._budget.steps_used >= self._budget.max_steps:
                self.state.budget_exhausted = True
                if not self.state.escalated:
                    self.state.escalated = True
                    self.state.escalation_reason = (
                        f"Reached max autonomous step cap ({self._budget.max_steps}/{self._budget.max_steps})."
                    )
            elif self._budget.steps_used < self._budget.max_steps:
                self._budget.steps_used += 1
                self._budget.sync_all()
        for step in self.state.plan:
            if step.phase == new_phase:
                if new_phase == "complete":
                    step.status = "failed" if self.state.escalated else "done"
                elif step.status not in ("done", "failed"):
                    step.status = "in_progress"
                elif step.status == "failed":
                    # Re-entering a failed phase (retry) makes it active again.
                    step.status = "in_progress"
                    self._phase_failed.discard(new_phase)
        if new_phase == "complete":
            self.state.completed = True
            for step in self.state.plan:
                if step.status in ("pending", "in_progress"):
                    step.status = "skipped"
        return AgentPhaseEvent(
            phase=new_phase,
            step_index=self.state.step_index,
            plan=[s.model_copy() for s in self.state.plan],
            message=message,
        )

    def classify_tool_phase(self, tool_name: str, args: dict[str, Any] | None = None) -> AgentPhaseLiteral:
        if tool_name in _SETUP_TOOLS:
            return "project_setup"
        if tool_name.startswith("cad2d_"):
            if tool_name in ("cad2d_inspect_document", "cad2d_preview_bim_sync", "cad2d_list_engines"):
                if self.state.phase == "validate" or self.state.has_executed_mutation:
                    return "validate"
                return "plan"
            if self.state.phase in ("validate", "self_fix") and self.state.has_executed_mutation:
                return "self_fix"
            return "execute"
        if tool_name in _SELF_FIX_TOOLS:
            return "self_fix"
        if tool_name == "verify_and_repair_3d_model" and bool((args or {}).get("auto_repair")):
            return "self_fix"
        if tool_name in _VALIDATE_TOOLS:
            return "validate"
        if tool_name in _EXECUTE_TOOLS:
            return "execute"
        if tool_name in _PLAN_TOOLS:
            return "plan"
        return self.state.phase

    def begin_validation_round(self) -> None:
        self._current_round_findings = []

    def record_project_created(self, result: dict[str, Any]) -> None:
        pid = result.get("project_id") or result.get("projectId")
        if pid is not None:
            self.state.active_project_id = int(pid)
        self.state.executed_tools.append("create_project")
        self._update_plan_step(
            "project_setup",
            "done",
            detail=f"Project #{pid} ({result.get('crs', 'WGS84')}, {result.get('cde_state', 'WIP')})",
        )

    def record_execution(self, tool_name: str, result: dict[str, Any]) -> None:
        self.state.executed_tools.append(tool_name)
        self._extract_numerical_iterations(result)
        rev_id = result.get("revisionId") or result.get("modelRevisionId")
        if rev_id is not None:
            self.state.active_revision_id = int(rev_id)
            self.state.has_executed_mutation = True
            self.state.has_validated = False
            self._phase_ok.add("execute")
            self._phase_failed.discard("execute")
            self._update_plan_step(
                "execute",
                "done",
                detail=f"{tool_name} -> rev {rev_id} (WIP)",
            )
        else:
            # No revision persisted (e.g. proposal only / blocked save): not a completed execute step.
            self._update_plan_step(
                "execute",
                "in_progress",
                detail=f"{tool_name} returned without a persisted revision",
            )

    def record_validation(
        self,
        findings: list[ValidationFinding],
        *,
        revision_id: int | None = None,
        report: dict[str, Any] | None = None,
        accumulate_round: bool = True,
    ) -> tuple[bool, bool, str | None]:
        """Record findings from validation tools and evaluate pass/fix/stagnation/escalation."""
        self.state.has_validated = True
        if revision_id is not None:
            self.state.last_validated_revision_id = int(revision_id)

        if accumulate_round:
            existing_keys = {(f.gate, f.code, f.message[:160]) for f in self._current_round_findings}
            for f in findings:
                k = (f.gate, f.code, f.message[:160])
                if k not in existing_keys:
                    existing_keys.add(k)
                    self._current_round_findings.append(f)
            active_findings = list(self._current_round_findings)
        else:
            active_findings = list(findings)

        self.state.findings = active_findings
        if isinstance(report, dict) and report.get("release_status") == "REVIEW_REQUIRED":
            ev_entries = [
                *(report.get("findings") or []),
                *(report.get("violations") or []),
                *(report.get("advisory_findings") or []),
            ]
            for v in ev_entries:
                if isinstance(v, dict) and str(v.get("code") or "").upper() in (
                    "EVIDENCE_UNVERIFIED",
                    "UNVERIFIED_EVIDENCE",
                    "FALSE_PASS_BLOCKED",
                ):
                    msg = str(v.get("message") or "Site evidence unverified")
                    if msg not in self.state.unverified_evidence_warnings:
                        self.state.unverified_evidence_warnings.append(msg)

        blocking = [f for f in active_findings if f.severity in ("critical", "major")]
        if not blocking:
            self.state.verified_pass = len(self.state.unverified_evidence_warnings) == 0
            self._update_plan_step("validate", "done", detail="0 critical/major blocking findings")
            return False, False, None

        self.state.verified_pass = False
        sig = compute_failure_signature(active_findings)
        prev_sig = self.state.failure_signatures[-1] if self.state.failure_signatures else ""

        if self._ran_fix_since_last_validate and sig and sig == prev_sig:
            self.state.stagnated = True
            self.state.escalated = True
            self.state.escalation_reason = (
                "Stagnation detected: identical blocking validation failures persisted after self-fix "
                f"({len(blocking)} blocking finding(s): {', '.join(f.code for f in blocking[:4])})."
            )
            self._update_plan_step("validate", "failed", detail=self.state.escalation_reason)
            self._update_plan_step("self_fix", "failed", detail="Stagnation guard halted retries")
            return True, True, self.state.escalation_reason

        if self._ran_fix_since_last_validate or not self.state.failure_signatures:
            self.state.failure_signatures.append(sig)
            self._ran_fix_since_last_validate = False

        unfixable = [f for f in blocking if not f.repairable]
        if unfixable and len(unfixable) == len(blocking):
            self.state.escalated = True
            self.state.escalation_reason = (
                "Unfixable blocker(s) require external engineering input/sign-off: "
                + "; ".join(f"{f.code}: {f.message[:120]}" for f in unfixable[:3])
            )
            self._update_plan_step("validate", "failed", detail=self.state.escalation_reason)
            self._update_plan_step("self_fix", "skipped", detail="No automatically repairable findings")
            return True, True, self.state.escalation_reason

        if self.state.self_fix_attempt >= self.state.max_self_fix_iterations:
            self.state.escalated = True
            self.state.escalation_reason = (
                f"Reached max self-fix iteration cap ({self.state.max_self_fix_iterations}/{self.state.max_self_fix_iterations}) "
                f"with {len(blocking)} remaining blocking finding(s)."
            )
            self._update_plan_step("validate", "failed", detail=self.state.escalation_reason)
            return True, True, self.state.escalation_reason

        self._update_plan_step(
            "validate",
            "failed",
            detail=f"{len(blocking)} blocking finding(s): {', '.join(f.code for f in blocking[:3])}",
        )
        return True, False, None

    def record_self_fix(self, result: dict[str, Any]) -> SelfFixAttemptEvent:
        self._extract_numerical_iterations(result)
        if self._budget.self_fix_iterations_used >= self._budget.max_self_fix_iterations:
            self.state.budget_exhausted = True
            self.state.escalated = True
            self.state.escalation_reason = (
                f"Reached max self-fix iteration cap ({self._budget.max_self_fix_iterations}/{self._budget.max_self_fix_iterations}) "
                "and cannot reset budget via nested delegation."
            )
            self._update_plan_step("self_fix", "failed", detail=self.state.escalation_reason)
            self._budget.sync_all()
            return SelfFixAttemptEvent(
                attempt=max(1, self._budget.self_fix_iterations_used),
                max_attempts=max(1, self._budget.max_self_fix_iterations),
                root_cause=str(result.get("root_cause") or result.get("rootCause") or self.state.escalation_reason)[:400],
                target_action=str(result.get("target_action") or result.get("targetAction") or "apply_autonomous_self_fix")[:240],
                before_failures=[str(x) for x in (result.get("before_failures") or result.get("beforeFailures") or [])],
                after_failures=[str(x) for x in (result.get("after_failures") or result.get("afterFailures") or [])],
                resolved=False,
                changes=[],
            )
        self._budget.self_fix_iterations_used += 1
        self._budget.sync_all()
        attempt_num = max(1, self.state.self_fix_attempt)
        rev_id = result.get("revisionId") or result.get("modelRevisionId")
        if rev_id is not None:
            self.state.active_revision_id = int(rev_id)
            self.state.has_validated = False
        self._ran_fix_since_last_validate = True
        self.state.executed_tools.append("apply_autonomous_self_fix")

        before_f = [str(x) for x in (result.get("before_failures") or result.get("beforeFailures") or [])]
        after_f = [str(x) for x in (result.get("after_failures") or result.get("afterFailures") or [])]
        changes = list(result.get("changes") or [])
        resolved = bool(result.get("resolved", len(after_f) == 0 and len(before_f) > 0))

        ev = SelfFixAttemptEvent(
            attempt=attempt_num,
            max_attempts=max(1, self.state.max_self_fix_iterations),
            root_cause=str(result.get("root_cause") or result.get("rootCause") or "Detected QA / Rulebook defect")[:400],
            target_action=str(result.get("target_action") or result.get("targetAction") or "apply_autonomous_self_fix")[:240],
            before_failures=before_f,
            after_failures=after_f,
            resolved=resolved,
            changes=changes,
        )
        self.state.self_fix_history.append(ev)

        if not changes and before_f:
            # Self-fix could not apply any mutation — avoid infinite loop
            self.state.stagnated = True
            self.state.escalated = True
            self.state.escalation_reason = (
                "Self-fix could not mutate unfixable defect(s): " + "; ".join(before_f[:3])
            )
            self._update_plan_step("self_fix", "failed", detail=self.state.escalation_reason)
        else:
            self._update_plan_step(
                "self_fix",
                "done" if resolved else "in_progress",
                detail=f"Attempt {attempt_num}/{self.state.max_self_fix_iterations}: {len(changes)} change(s)",
            )
        return ev

    def should_finalize(self) -> bool:
        self._budget.sync_controller(self)
        if self.state.completed or self.state.escalated or self.state.stagnated or self.state.budget_exhausted:
            return True
        if self._budget.steps_used >= self._budget.max_steps or self.state.step_index >= self.state.max_steps:
            return True
        if self.state.phase == "validate" and self.state.has_validated:
            blocking = [f for f in self.state.findings if f.severity in ("critical", "major")]
            if not blocking:
                return True
        return False

    def run_post_execute_validation_and_fix(
        self,
        db: Any,
        owner: int,
        exec_context: Any,
        *,
        emit_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Run deterministic VALIDATE -> SELF_FIX -> VALIDATE loop on the active WIP revision."""
        from app.services.assistant import site_tools

        emitted: list[dict[str, Any]] = []

        def emit(ev: dict[str, Any]) -> None:
            emitted.append(ev)
            if emit_event is not None:
                emit_event(ev)

        if self.state.active_project_id is None or self.state.active_revision_id is None:
            return emitted
        if self.state.escalated or self.state.stagnated:
            return emitted
        if exec_context is not None and not hasattr(exec_context, "_autonomous_budget"):
            try:
                setattr(exec_context, "_autonomous_budget", self._budget)
            except Exception:
                pass

        def _validate_once() -> tuple[bool, bool, list[ValidationFinding]]:
            phase_ev = self.transition_to("validate", message="Running deterministic BIM QA, coordination & IDS validation")
            emit(phase_ev.model_dump(mode="json"))
            self.begin_validation_round()
            pid = self.state.active_project_id
            all_findings: list[ValidationFinding] = []
            qa_rep: dict[str, Any] | None = None
            for vtool, vargs in (
                ("run_bim_qa_gate", {"project_id": pid, "check_4d": True, "require_verified_evidence": False}),
                ("audit_bim_coordination", {"project_id": pid}),
                ("validate_ifc_ids", {"project_id": pid}),
            ):
                try:
                    res = site_tools.execute(vtool, vargs, db, owner, exec_context)
                except Exception as exc:
                    f = ValidationFinding(
                        code="VALIDATION_TOOL_ERROR",
                        gate=vtool,
                        severity="major",
                        message=str(exc)[:400],
                        repairable=False,
                    )
                    all_findings.append(f)
                    emit(ValidationFindingEvent(**f.model_dump(mode="json")).model_dump(mode="json"))
                    continue
                if vtool == "run_bim_qa_gate":
                    qa_rep = res
                extracted = findings_from_tool_result(vtool, res)
                for f in extracted:
                    all_findings.append(f)
                    emit(ValidationFindingEvent(**f.model_dump(mode="json")).model_dump(mode="json"))
            has_fail, should_esc, _ = self.record_validation(
                all_findings,
                revision_id=self.state.active_revision_id,
                report=qa_rep,
                accumulate_round=False,
            )
            return has_fail, should_esc, all_findings

        has_fail, should_esc, cur_findings = _validate_once()
        while (
            has_fail
            and not should_esc
            and self.state.self_fix_attempt < self.state.max_self_fix_iterations
            and self.state.step_index < self.state.max_steps
        ):
            repairable_findings = [f for f in cur_findings if f.severity in ("critical", "major") and f.repairable]
            if not repairable_findings:
                break
            sf_phase_ev = self.transition_to(
                "self_fix",
                message=f"Self-fix iteration {self.state.self_fix_attempt + 1}/{self.state.max_self_fix_iterations}",
            )
            emit(sf_phase_ev.model_dump(mode="json"))
            fix_res = site_tools.execute(
                "apply_autonomous_self_fix",
                {
                    "project_id": self.state.active_project_id,
                    "findings": [f.model_dump(mode="json") for f in repairable_findings],
                    "target_codes": [f.code for f in repairable_findings],
                    "attempt": min(MAX_SELF_FIX_ITERATIONS, self.state.self_fix_attempt + 1),
                    "fix_summary": "Autonomous self-fix for: " + ", ".join(f.code for f in repairable_findings[:5]),
                },
                db,
                owner,
                exec_context,
            )
            sf_ev = self.record_self_fix(fix_res)
            emit(sf_ev.model_dump(mode="json"))
            if getattr(exec_context, "revision_id", None) is not None and fix_res.get("revisionId"):
                exec_context.revision_id = fix_res["revisionId"]
            if self.state.escalated or self.state.stagnated:
                break
            has_fail, should_esc, cur_findings = _validate_once()

        return emitted
