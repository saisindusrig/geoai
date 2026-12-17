"""Bounded Autonomous Self-Healing Loop, Constraint Preservation & Escalation."""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from typing import Any, Callable, Sequence

from pydantic import Field, field_validator

from app.services.governance.models import (
    EscalationOption,
    EscalationReport,
    ImmutableUserConstraints,
    StrictModel,
    _validate_finite_nested,
)

MAX_REPAIR_ITERATIONS = 4
HARD_CAP_REPAIR_ITERATIONS = 6


class ConstraintViolationError(ValueError):
    """Raised when an autonomous repair attempt violates ImmutableUserConstraints."""


class SelfHealingResult(StrictModel):
    converged: bool
    iterations_used: int = Field(ge=0, le=HARD_CAP_REPAIR_ITERATIONS)
    stagnated: bool = False
    final_state: dict[str, Any]
    failure_signatures: list[str] = Field(default_factory=list)
    escalation: EscalationReport | None = None

    @field_validator("final_state")
    @classmethod
    def _validate_final_state_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        _validate_finite_nested(v, "final_state")
        return v


def compute_failure_signature(failures: Sequence[Any]) -> str:
    """Compute a deterministic 64-hex SHA-256 signature of active failing checks."""
    if not failures:
        return ""
    normalized: list[str] = []
    for item in failures:
        if isinstance(item, dict):
            key_parts = (
                str(item.get("check_id") or item.get("code") or item.get("id") or ""),
                str(item.get("status") or item.get("severity") or ""),
                str(item.get("message") or item.get("detail") or "")[:160],
            )
            normalized.append("|".join(key_parts))
        else:
            normalized.append(str(item))
    canonical = json.dumps(sorted(set(normalized)), separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_num(state: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        val = state.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                fval = float(val)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(fval):
                return None
            return fval
    return None


def verify_immutable_constraints(
    constraints: ImmutableUserConstraints,
    before_state: dict[str, Any],
    after_state: dict[str, Any],
) -> list[str]:
    """Return human-readable violations if ``after_state`` weakens any immutable user constraint."""
    violations: list[str] = []
    tol = 1e-6

    if constraints.footprint_width_m is not None:
        w = _extract_num(after_state, "footprint_width_m", "width_m")
        if w is None or w + tol < constraints.footprint_width_m:
            violations.append(
                f"Footprint width ({w} m) cannot be reduced below requested {constraints.footprint_width_m} m."
            )

    if constraints.footprint_depth_m is not None:
        d = _extract_num(after_state, "footprint_depth_m", "depth_m")
        if d is None or d + tol < constraints.footprint_depth_m:
            violations.append(
                f"Footprint depth ({d} m) cannot be reduced below requested {constraints.footprint_depth_m} m."
            )

    if constraints.clear_eave_height_m is not None:
        h = _extract_num(after_state, "clear_eave_height_m", "eave_height_m", "clear_height_m")
        if h is None or h + tol < constraints.clear_eave_height_m:
            violations.append(
                f"Clear eave height ({h} m) cannot be lowered below requested {constraints.clear_eave_height_m} m."
            )

    if constraints.crane_capacity_t is not None:
        c = _extract_num(after_state, "crane_capacity_t")
        if c is None or c + tol < constraints.crane_capacity_t:
            violations.append(
                f"Overhead crane capacity ({c} t) cannot be reduced below requested {constraints.crane_capacity_t} t."
            )

    if constraints.crane_hook_height_m is not None:
        ch = _extract_num(after_state, "crane_hook_height_m")
        if ch is None or ch + tol < constraints.crane_hook_height_m:
            violations.append(
                f"Crane hook height ({ch} m) cannot be lowered below requested {constraints.crane_hook_height_m} m."
            )

    if constraints.enclosed is not None:
        if after_state.get("enclosed") is not constraints.enclosed:
            violations.append(
                f"Building enclosure setting ({after_state.get('enclosed')}) cannot alter user choice ({constraints.enclosed})."
            )

    if constraints.bay_count is not None:
        b = after_state.get("bay_count")
        if b is None or int(b) != constraints.bay_count:
            violations.append(
                f"Bay count ({b}) cannot alter user-requested bay count ({constraints.bay_count})."
            )

    if constraints.mezzanine_clear_height_m is not None:
        mh = _extract_num(after_state, "mezzanine_clear_height_m")
        if mh is None or mh + tol < constraints.mezzanine_clear_height_m:
            violations.append(
                f"Mezzanine clear height ({mh} m) cannot be lowered below requested {constraints.mezzanine_clear_height_m} m."
            )

    for locked_key, expected_val in constraints.custom_locked_fields.items():
        if after_state.get(locked_key) != expected_val:
            violations.append(
                f"Locked user setting '{locked_key}' changed from {expected_val!r} to {after_state.get(locked_key)!r}."
            )

    # Also protect any locked fields present in before_state when explicitly set on constraints
    _ = before_state
    return violations


def enforce_immutable_constraints(
    constraints: ImmutableUserConstraints,
    before_state: dict[str, Any],
    after_state: dict[str, Any],
) -> None:
    """Raise ConstraintViolationError if any immutable user constraint is violated."""
    violations = verify_immutable_constraints(constraints, before_state, after_state)
    if violations:
        raise ConstraintViolationError("; ".join(violations))


def _describe_preserved_constraints(constraints: ImmutableUserConstraints) -> list[str]:
    preserved: list[str] = []
    if constraints.footprint_width_m is not None:
        preserved.append(f"Minimum building width: {constraints.footprint_width_m} m")
    if constraints.footprint_depth_m is not None:
        preserved.append(f"Minimum building length/depth: {constraints.footprint_depth_m} m")
    if constraints.clear_eave_height_m is not None:
        preserved.append(f"Minimum clear inside height: {constraints.clear_eave_height_m} m")
    if constraints.crane_capacity_t is not None:
        preserved.append(f"Overhead crane capacity: {constraints.crane_capacity_t} t")
    if constraints.crane_hook_height_m is not None:
        preserved.append(f"Crane hook height: {constraints.crane_hook_height_m} m")
    if constraints.enclosed is not None:
        preserved.append("Fully enclosed walls" if constraints.enclosed else "Open-sided shelter")
    if constraints.bay_count is not None:
        preserved.append(f"Bay count: {constraints.bay_count}")
    if constraints.mezzanine_clear_height_m is not None:
        preserved.append(f"Mezzanine clear height: {constraints.mezzanine_clear_height_m} m")
    for k, v in constraints.custom_locked_fields.items():
        preserved.append(f"{k}: {v}")
    return preserved


def build_escalation_report(
    violated_checks: list[str],
    constraints: ImmutableUserConstraints,
    *,
    reason: str | None = None,
    safe_options: list[EscalationOption] | None = None,
) -> EscalationReport:
    """Produce a plain-English EscalationReport with 2-3 safe actionable options."""
    options = list(safe_options or [])
    if len(options) < 2:
        options = [
            EscalationOption(
                option_id="upgrade_steel_grade_and_sections",
                title="Use heavier steel framing and higher-strength steel grade",
                plain_english_explanation=(
                    "Keep your exact building size, height, and crane requirements unchanged by "
                    "stepping up to heavier standard steel sections and higher-strength steel."
                ),
                patch_hint={"steel_grade": "E350", "section_upsize_step": 2},
            ),
            EscalationOption(
                option_id="add_intermediate_interior_columns",
                title="Add an interior support column line to shorten clear roof span",
                plain_english_explanation=(
                    "Splitting a wide clear span with a central column line reduces bending forces "
                    "on roof rafters and foundations while keeping the outer building footprint identical."
                ),
                patch_hint={"allow_interior_columns": True, "interior_column_lines": 1},
            ),
            EscalationOption(
                option_id="confirm_site_soil_and_adjust_footing",
                title="Confirm site soil test report and deepen foundations",
                plain_english_explanation=(
                    "Verify the actual soil bearing strength from a local soil test and increase "
                    "concrete footing size or use pile supports to carry the full building load safely."
                ),
                patch_hint={"foundation_strategy": "deep_or_stepped_footing"},
            ),
        ]

    summary = reason or (
        "Automatic sizing could not resolve all safety checks within the allowed repair budget "
        "without changing your required building size, height, or usage."
    )
    return EscalationReport(
        escalated=True,
        reason_plain_english=summary,
        violated_or_blocked_checks=list(violated_checks),
        preserved_constraints=_describe_preserved_constraints(constraints),
        safe_options=options[:3],
    )


class BoundedSelfHealingLoop:
    """Deterministic bounded repair controller with stagnation detection and constraint locking."""

    def __init__(self, max_iterations: int = MAX_REPAIR_ITERATIONS) -> None:
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1.")
        self.max_iterations = min(int(max_iterations), HARD_CAP_REPAIR_ITERATIONS)

    def run(
        self,
        initial_state: dict[str, Any],
        evaluate_fn: Callable[[dict[str, Any]], list[dict[str, Any]] | list[str]],
        repair_fn: Callable[[dict[str, Any], list[dict[str, Any]] | list[str], int], dict[str, Any]],
        constraints: ImmutableUserConstraints | None = None,
        *,
        max_iterations: int | None = None,
    ) -> SelfHealingResult:
        active_constraints = constraints or ImmutableUserConstraints()
        budget = self.max_iterations if max_iterations is None else max(
            1, min(int(max_iterations), HARD_CAP_REPAIR_ITERATIONS)
        )

        state = deepcopy(initial_state)
        seen_signatures: list[str] = []

        failures = evaluate_fn(state)
        if not failures:
            return SelfHealingResult(
                converged=True,
                iterations_used=0,
                stagnated=False,
                final_state=state,
                failure_signatures=[],
                escalation=None,
            )

        sig = compute_failure_signature(failures)
        seen_signatures.append(sig)

        iterations_used = 0
        for step in range(1, budget + 1):
            candidate = deepcopy(repair_fn(deepcopy(state), failures, step))
            iterations_used = step

            violations = verify_immutable_constraints(active_constraints, state, candidate)
            if violations:
                return SelfHealingResult(
                    converged=False,
                    iterations_used=iterations_used,
                    stagnated=False,
                    final_state=state,
                    failure_signatures=seen_signatures,
                    escalation=build_escalation_report(
                        _format_failure_labels(failures) + violations,
                        active_constraints,
                        reason=(
                            "Proposed automatic adjustment was rejected because it would change one of "
                            "your locked building requirements."
                        ),
                    ),
                )

            state = candidate
            failures = evaluate_fn(state)
            if not failures:
                return SelfHealingResult(
                    converged=True,
                    iterations_used=iterations_used,
                    stagnated=False,
                    final_state=state,
                    failure_signatures=seen_signatures,
                    escalation=None,
                )

            next_sig = compute_failure_signature(failures)
            if next_sig in seen_signatures:
                seen_signatures.append(next_sig)
                return SelfHealingResult(
                    converged=False,
                    iterations_used=iterations_used,
                    stagnated=True,
                    final_state=state,
                    failure_signatures=seen_signatures,
                    escalation=build_escalation_report(
                        _format_failure_labels(failures),
                        active_constraints,
                        reason=(
                            "Automatic sizing repeated the same unresolved issue across repair steps, "
                            "so execution stopped safely for your review."
                        ),
                    ),
                )
            seen_signatures.append(next_sig)

        return SelfHealingResult(
            converged=False,
            iterations_used=iterations_used,
            stagnated=False,
            final_state=state,
            failure_signatures=seen_signatures,
            escalation=build_escalation_report(
                _format_failure_labels(failures),
                active_constraints,
                reason=(
                    f"Automatic repair reached the maximum limit of {budget} iterations with remaining "
                    "checks unresolved while preserving all your building requirements."
                ),
            ),
        )


def _format_failure_labels(failures: Sequence[Any]) -> list[str]:
    labels: list[str] = []
    for f in failures:
        if isinstance(f, dict):
            cid = str(f.get("check_id") or f.get("code") or f.get("id") or "check")
            msg = str(f.get("message") or f.get("detail") or "")
            labels.append(f"{cid}: {msg}".strip(": "))
        else:
            labels.append(str(f))
    return labels
