"""Strict Pydantic v2 schemas for the StruvoCivil R6 Engineering Governance Kernel."""

from __future__ import annotations

import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

InputSourceLiteral = Literal[
    "USER",
    "SITE_DATA",
    "CODE_TABLE",
    "CAD_PARSED",
    "IFC_PARSED",
    "IMAGE_ESTIMATED",
    "ASSUMED",
]

CoverageStatusLiteral = Literal["SUPPORTED", "PARTIAL", "UNSUPPORTED"]

DesignReadinessLiteral = Literal[
    "CONCEPTUAL",
    "PRELIMINARY",
    "DETAILED",
    "COMPUTATIONALLY_VERIFIED",
    "PROFESSIONALLY_APPROVED",
]

CheckStatusLiteral = Literal["PASS", "WARNING", "FAIL", "BLOCKED", "UNSUPPORTED"]

StudioLiteral = Literal["architecture", "structural", "mepf", "civil"]

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _validate_finite_nested(value: Any, path: str = "") -> Any:
    """Recursively reject NaN, +Inf, and -Inf inside nested dicts/lists/tuples/sets."""
    if isinstance(value, float):
        if not math.isfinite(value):
            loc = path or "value"
            raise ValueError(f"Non-finite float value {value!r} is forbidden at '{loc}'.")
        return value
    if isinstance(value, dict):
        for k, v in value.items():
            sub_path = f"{path}.{k}" if path else str(k)
            _validate_finite_nested(v, sub_path)
        return value
    if isinstance(value, (list, tuple, set, frozenset)):
        for idx, item in enumerate(value):
            sub_path = f"{path}[{idx}]"
            _validate_finite_nested(item, sub_path)
        return value
    return value


class StrictModel(BaseModel):
    """Base governance model enforcing closed schemas and finite IEEE-754 floats."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class AuditInputItem(StrictModel):
    name: str = Field(min_length=1)
    value: float | int | str | bool
    unit: str
    source: InputSourceLiteral
    source_ref: str | None = None
    source_sha256: str | None = None

    @field_validator("value")
    @classmethod
    def _validate_finite_numeric(cls, v: float | int | str | bool) -> float | int | str | bool:
        if isinstance(v, float) and not math.isfinite(v):
            raise ValueError("AuditInputItem.value must be finite.")
        return v

    @field_validator("source_sha256")
    @classmethod
    def _validate_sha256_hex(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not _SHA256_HEX_RE.fullmatch(v):
            raise ValueError("source_sha256 must be a 64-character hexadecimal SHA-256 digest.")
        return v.lower()


class CalculationAuditEntry(StrictModel):
    check_id: str = Field(min_length=1)
    discipline: str = Field(min_length=1)
    title: str = Field(min_length=1)
    inputs: list[AuditInputItem] = Field(default_factory=list)
    formula: str = Field(min_length=1)
    substitution: str = Field(min_length=1)
    si_units: str = Field(min_length=1)
    code_standard: str = Field(min_length=1)
    code_edition: str = Field(min_length=1)
    code_clause: str = Field(min_length=1)
    demand_value: float
    capacity_value: float
    utilization_ratio: float
    status: CheckStatusLiteral
    assumptions: list[str] = Field(default_factory=list)
    coverage: CoverageStatusLiteral = "SUPPORTED"
    solver_version: str = Field(min_length=1)
    timestamp_utc: str = Field(min_length=1)

    @field_validator("demand_value", "capacity_value", "utilization_ratio")
    @classmethod
    def _validate_finite_floats(cls, v: float) -> float:
        if not math.isfinite(float(v)):
            raise ValueError("Calculation numeric fields must be finite float64 values.")
        return float(v)


class CodeCoverageRecord(StrictModel):
    code_id: str = Field(min_length=1)
    jurisdiction: str = Field(min_length=1)
    standard: str = Field(min_length=1)
    edition: str = Field(min_length=1)
    amendments: list[str] = Field(default_factory=list)
    catalog_edition: str | None = None
    check_coverage: dict[str, CoverageStatusLiteral] = Field(default_factory=dict)
    unsupported_reasons: dict[str, str] = Field(default_factory=dict)


class IndependentCheckDelta(StrictModel):
    check_id: str = Field(min_length=1)
    primary_value: float
    independent_value: float
    rel_diff: float = Field(ge=0.0)
    tolerance: float = Field(default=0.005, gt=0.0)
    passed: bool
    note: str = ""

    @field_validator("primary_value", "independent_value", "rel_diff", "tolerance")
    @classmethod
    def _validate_finite(cls, v: float) -> float:
        if not math.isfinite(float(v)):
            raise ValueError("Delta numeric values must be finite.")
        return float(v)


class IndependentVerificationResult(StrictModel):
    verifier_id: str = Field(min_length=1)
    verifier_version: str = Field(min_length=1)
    passed: bool
    global_equilibrium_residual_kn: float = Field(ge=0.0)
    mass_reconciliation_rel_diff: float = Field(default=0.0, ge=0.0)
    deltas: list[IndependentCheckDelta] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)

    @field_validator("global_equilibrium_residual_kn", "mass_reconciliation_rel_diff")
    @classmethod
    def _validate_finite(cls, v: float) -> float:
        if not math.isfinite(float(v)):
            raise ValueError("Verification numeric values must be finite.")
        return float(v)


class DependencyImpactRecord(StrictModel):
    trigger_node: str = Field(min_length=1)
    dirty_nodes: list[str] = Field(default_factory=list)
    recalculated_nodes: list[str] = Field(default_factory=list)
    timestamp_utc: str = Field(min_length=1)


class ImmutableUserConstraints(StrictModel):
    footprint_width_m: float | None = Field(default=None, gt=0.0)
    footprint_depth_m: float | None = Field(default=None, gt=0.0)
    clear_eave_height_m: float | None = Field(default=None, gt=0.0)
    crane_capacity_t: float | None = Field(default=None, ge=0.0)
    crane_hook_height_m: float | None = Field(default=None, gt=0.0)
    enclosed: bool | None = None
    bay_count: int | None = Field(default=None, ge=1)
    mezzanine_clear_height_m: float | None = Field(default=None, gt=0.0)
    custom_locked_fields: dict[str, Any] = Field(default_factory=dict)

    @field_validator("custom_locked_fields")
    @classmethod
    def _validate_custom_locked_fields_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        _validate_finite_nested(v, "custom_locked_fields")
        return v


class EscalationOption(StrictModel):
    option_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    plain_english_explanation: str = Field(min_length=1)
    patch_hint: dict[str, Any] = Field(default_factory=dict)

    @field_validator("patch_hint")
    @classmethod
    def _validate_patch_hint_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        _validate_finite_nested(v, "patch_hint")
        return v


class EscalationReport(StrictModel):
    escalated: bool
    reason_plain_english: str = Field(min_length=1)
    violated_or_blocked_checks: list[str] = Field(default_factory=list)
    preserved_constraints: list[str] = Field(default_factory=list)
    safe_options: list[EscalationOption] = Field(default_factory=list)


class GovernanceReport(StrictModel):
    readiness_state: DesignReadinessLiteral
    readiness_blockers: list[str] = Field(default_factory=list)
    compliance_claim_allowed: bool
    compliance_disclaimer: str = Field(min_length=1)
    assumed_inputs: list[str] = Field(default_factory=list)
    code_coverage: list[CodeCoverageRecord] = Field(default_factory=list)
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)
    independent_verification: IndependentVerificationResult | None = None
    dependency_trace: list[DependencyImpactRecord] = Field(default_factory=list)
    solver_version: str = Field(min_length=1)
