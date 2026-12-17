"""Deterministic Solver Isolation Guard against LLM-invented engineering capacities."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


class SolverIsolationError(ValueError):
    """Raised when an LLM or untrusted caller tries to inject authoritative solver/governance results."""


FORBIDDEN_LLM_FIELDS: frozenset[str] = frozenset(
    {
        "utilization_ratio",
        "capacity_value",
        "pd_kn",
        "vd_kn",
        "md_knm",
        "ur_max",
        "compliance_claim_allowed",
        "readiness_state",
        "demand_value",
        "resistance",
        "capacity",
        "fcd_mpa",
        "mcr_knm",
        "nrd_c_kn",
        "vdsb_kn",
        "tdb_kn",
        "vdpb_kn",
        "td_knm",
    }
)

AUTHORITATIVE_INJECTION_MARKERS: frozenset[str] = frozenset(
    {
        "authoritative",
        "is_authoritative",
        "authoritative_solver_result",
        "bypass_solver",
        "solver_override",
        "trusted_solver_output",
        "precomputed_solver_results",
        "precomputed_capacities",
    }
)

FORBIDDEN_READINESS_OVERRIDES: frozenset[str] = frozenset(
    {
        "PROFESSIONALLY_APPROVED",
        "COMPUTATIONALLY_VERIFIED",
    }
)


def _walk_and_sanitize(
    node: Any,
    *,
    strict: bool,
    path: str = "",
) -> Any:
    if isinstance(node, dict):
        # First detect explicit attempts to masquerade as authoritative solver results
        for marker in AUTHORITATIVE_INJECTION_MARKERS:
            if marker in node and bool(node[marker]):
                raise SolverIsolationError(
                    f"LLM proposal attempted to inject authoritative solver marker '{path}{marker}'."
                )

        if "readiness_state" in node:
            raw_state = str(node["readiness_state"] or "").strip().upper()
            if raw_state in FORBIDDEN_READINESS_OVERRIDES:
                raise SolverIsolationError(
                    f"LLM proposal cannot assert readiness_state='{raw_state}' at '{path}readiness_state'."
                )

        if node.get("compliance_claim_allowed") is True:
            raise SolverIsolationError(
                f"LLM proposal cannot assert compliance_claim_allowed=True at '{path}compliance_claim_allowed'."
            )

        cleaned: dict[str, Any] = {}
        for key, value in node.items():
            key_norm = str(key).strip().lower()
            full_key = f"{path}{key}"
            if key_norm in FORBIDDEN_LLM_FIELDS:
                if strict:
                    raise SolverIsolationError(
                        f"LLM proposal supplied forbidden engineering capacity/governance field '{full_key}'."
                    )
                continue
            cleaned[key] = _walk_and_sanitize(value, strict=strict, path=f"{full_key}.")
        return cleaned

    if isinstance(node, list):
        return [
            _walk_and_sanitize(item, strict=strict, path=f"{path}[{idx}].")
            for idx, item in enumerate(node)
        ]

    return deepcopy(node)


def sanitize_tool_proposal(payload: dict[str, Any], *, strict: bool = False) -> dict[str, Any]:
    """Strip or reject LLM-supplied numeric capacity, resistance, utilization, or readiness fields.

    Raises ``SolverIsolationError`` if the caller attempts to inject ``PROFESSIONALLY_APPROVED``,
    ``compliance_claim_allowed=True``, authoritative solver override markers, or (when ``strict=True``)
    any forbidden capacity/utilization field.
    """
    if not isinstance(payload, dict):
        raise SolverIsolationError("Tool proposal payload must be a dict.")
    return _walk_and_sanitize(payload, strict=strict)


def assert_solver_isolation(payload: dict[str, Any]) -> None:
    """Strictly reject any payload containing LLM-supplied capacity/resistance/utilization fields."""
    sanitize_tool_proposal(payload, strict=True)
