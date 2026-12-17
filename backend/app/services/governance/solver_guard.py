"""Deterministic Solver Isolation Guard against LLM-invented engineering capacities."""

from __future__ import annotations

import re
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
        "max_ur",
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

_CAMEL_BOUNDARY_1 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_CAMEL_BOUNDARY_2 = re.compile(r"([a-z0-9])([A-Z])")
_SEP_RE = re.compile(r"[-\s]+")
_MULTI_UNDER_RE = re.compile(r"_+")


def _normalize_key(key: Any) -> str:
    text = str(key).strip()
    text = _CAMEL_BOUNDARY_1.sub(r"\1_\2", text)
    text = _CAMEL_BOUNDARY_2.sub(r"\1_\2", text)
    text = _SEP_RE.sub("_", text)
    text = _MULTI_UNDER_RE.sub("_", text)
    return text.lower().strip("_")


def _is_truthy_override(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val == 1
    if isinstance(val, str):
        return val.strip().lower() in {"true", "1", "yes", "on"}
    return False


def _walk_and_sanitize(
    node: Any,
    *,
    strict: bool,
    path: str = "",
) -> Any:
    if isinstance(node, dict):
        # First detect explicit attempts to masquerade as authoritative solver/governance results
        for key, value in node.items():
            key_norm = _normalize_key(key)
            full_key = f"{path}{key}"

            if key_norm in AUTHORITATIVE_INJECTION_MARKERS and _is_truthy_override(value):
                raise SolverIsolationError(
                    f"LLM proposal attempted to inject authoritative solver marker '{full_key}'."
                )

            if key_norm == "readiness_state":
                raw_state = str(value or "").strip().upper()
                if raw_state in FORBIDDEN_READINESS_OVERRIDES:
                    raise SolverIsolationError(
                        f"LLM proposal cannot assert readiness_state='{raw_state}' at '{full_key}'."
                    )

            if key_norm == "compliance_claim_allowed" and _is_truthy_override(value):
                raise SolverIsolationError(
                    f"LLM proposal cannot assert compliance_claim_allowed=True at '{full_key}'."
                )

        cleaned: dict[str, Any] = {}
        for key, value in node.items():
            key_norm = _normalize_key(key)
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
    ``compliance_claim_allowed=True`` (including string ``"true"``), authoritative solver override
    markers, or (when ``strict=True``) any forbidden capacity/utilization field across snake_case,
    camelCase, or mixed-case variants.
    """
    if not isinstance(payload, dict):
        raise SolverIsolationError("Tool proposal payload must be a dict.")
    return _walk_and_sanitize(payload, strict=strict)


def assert_solver_isolation(payload: dict[str, Any]) -> None:
    """Strictly reject any payload containing LLM-supplied capacity/resistance/utilization fields."""
    sanitize_tool_proposal(payload, strict=True)
