"""Deterministic Engineering Audit Trail Builder & Pre-Save Metadata Binder."""

from __future__ import annotations

import math
import re
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    CodeCoverageRecord,
    CoverageStatusLiteral,
    DependencyImpactRecord,
    DesignReadinessLiteral,
    GovernanceReport,
    IndependentVerificationResult,
)

FILE_DERIVED_SOURCES: frozenset[str] = frozenset(
    {"CAD_PARSED", "IFC_PARSED", "IMAGE_ESTIMATED"}
)
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class AuditTrailError(ValueError):
    """Raised when an audit entry violates float64 finiteness or SHA-256 provenance rules."""


def validate_finite_float64(value: float | int, label: str = "value") -> float:
    """Ensure numeric value is a finite IEEE-754 float64."""
    if isinstance(value, bool):
        raise AuditTrailError(f"{label} must be a numeric float64 value, got bool.")
    try:
        fval = float(value)
    except (TypeError, ValueError) as exc:
        raise AuditTrailError(f"{label} is not convertible to float64: {exc}") from exc
    if not math.isfinite(fval):
        raise AuditTrailError(f"{label} must be finite (got {value!r}).")
    return fval


def _validate_input_item(item: AuditInputItem) -> None:
    if isinstance(item.value, (int, float)) and not isinstance(item.value, bool):
        validate_finite_float64(item.value, label=f"input '{item.name}'")

    if item.source in FILE_DERIVED_SOURCES:
        if not item.source_sha256 or not _SHA256_HEX_RE.fullmatch(item.source_sha256):
            raise AuditTrailError(
                f"Input '{item.name}' with source '{item.source}' requires a valid 64-hex source_sha256."
            )
    elif item.source_sha256 is not None and not _SHA256_HEX_RE.fullmatch(item.source_sha256):
        raise AuditTrailError(
            f"Input '{item.name}' has malformed source_sha256 '{item.source_sha256}'."
        )


def _validate_entry(entry: CalculationAuditEntry) -> None:
    validate_finite_float64(entry.demand_value, label=f"{entry.check_id}.demand_value")
    validate_finite_float64(entry.capacity_value, label=f"{entry.check_id}.capacity_value")
    validate_finite_float64(entry.utilization_ratio, label=f"{entry.check_id}.utilization_ratio")
    for inp in entry.inputs:
        _validate_input_item(inp)


class AuditTrailBuilder:
    """Collects validated CalculationAuditEntry records and builds GovernanceReport snapshots."""

    def __init__(self, solver_version: str) -> None:
        if not isinstance(solver_version, str) or not solver_version.strip():
            raise AuditTrailError("solver_version must be a non-empty string.")
        self.solver_version = solver_version.strip()
        self._entries: list[CalculationAuditEntry] = []

    def add_entry(self, entry: CalculationAuditEntry) -> CalculationAuditEntry:
        _validate_entry(entry)
        self._entries.append(entry)
        return entry

    def add_check(
        self,
        *,
        check_id: str,
        discipline: str,
        title: str,
        inputs: list[AuditInputItem],
        formula: str,
        substitution: str,
        si_units: str,
        code_standard: str,
        code_edition: str,
        code_clause: str,
        demand_value: float,
        capacity_value: float,
        utilization_ratio: float,
        status: CheckStatusLiteral,
        assumptions: list[str] | None = None,
        coverage: CoverageStatusLiteral = "SUPPORTED",
        timestamp_utc: str | None = None,
    ) -> CalculationAuditEntry:
        entry = CalculationAuditEntry(
            check_id=check_id,
            discipline=discipline,
            title=title,
            inputs=list(inputs),
            formula=formula,
            substitution=substitution,
            si_units=si_units,
            code_standard=code_standard,
            code_edition=code_edition,
            code_clause=code_clause,
            demand_value=validate_finite_float64(demand_value, f"{check_id}.demand_value"),
            capacity_value=validate_finite_float64(capacity_value, f"{check_id}.capacity_value"),
            utilization_ratio=validate_finite_float64(utilization_ratio, f"{check_id}.utilization_ratio"),
            status=status,
            assumptions=list(assumptions or []),
            coverage=coverage,
            solver_version=self.solver_version,
            timestamp_utc=timestamp_utc or datetime.now(timezone.utc).isoformat(),
        )
        return self.add_entry(entry)

    def entries(self) -> list[CalculationAuditEntry]:
        return list(self._entries)

    def assumed_inputs(self) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for entry in self._entries:
            for inp in entry.inputs:
                if inp.source in ("ASSUMED", "IMAGE_ESTIMATED"):
                    label = f"{inp.name} ({inp.source})"
                    if label not in seen:
                        seen.add(label)
                        result.append(label)
            for assumption in entry.assumptions:
                if assumption and assumption not in seen:
                    seen.add(assumption)
                    result.append(assumption)
        return result

    def build_report(
        self,
        *,
        readiness_state: DesignReadinessLiteral,
        readiness_blockers: list[str] | None = None,
        compliance_claim_allowed: bool,
        compliance_disclaimer: str,
        code_coverage: list[CodeCoverageRecord] | None = None,
        independent_verification: IndependentVerificationResult | None = None,
        dependency_trace: list[DependencyImpactRecord] | None = None,
        extra_assumed_inputs: list[str] | None = None,
    ) -> GovernanceReport:
        if str(readiness_state).strip().upper() == "PROFESSIONALLY_APPROVED":
            from app.services.governance.readiness import ReadinessViolationError

            raise ReadinessViolationError(
                "AuditTrailBuilder.build_report cannot assign PROFESSIONALLY_APPROVED; "
                "use POST /api/projects/{project_id}/engineering-signoff."
            )
        assumed = self.assumed_inputs()
        for item in extra_assumed_inputs or []:
            if item and item not in assumed:
                assumed.append(item)

        return GovernanceReport(
            readiness_state=readiness_state,
            readiness_blockers=list(readiness_blockers or []),
            compliance_claim_allowed=compliance_claim_allowed,
            compliance_disclaimer=compliance_disclaimer,
            assumed_inputs=assumed,
            code_coverage=list(code_coverage or []),
            audit_entries=self.entries(),
            independent_verification=independent_verification,
            dependency_trace=list(dependency_trace or []),
            solver_version=self.solver_version,
        )


def attach_governance_metadata(
    document: dict[str, Any],
    report: GovernanceReport,
) -> dict[str, Any]:
    """Attach GovernanceReport under ``document['metadata']['governance']`` prior to revision persistence.

    Returns a copied document dictionary so already-persisted revisions are never mutated in place.
    """
    if not isinstance(document, dict):
        raise AuditTrailError("document must be a dict.")
    updated = deepcopy(document)
    meta = dict(updated.get("metadata") or {})
    meta["governance"] = report.model_dump(mode="json")
    updated["metadata"] = meta
    return updated


def extract_governance_metadata(document: dict[str, Any]) -> GovernanceReport | None:
    """Read and validate a stored ``metadata['governance']`` report if present."""
    if not isinstance(document, dict):
        return None
    meta = document.get("metadata")
    if not isinstance(meta, dict):
        return None
    raw = meta.get("governance")
    if not isinstance(raw, dict):
        return None
    return GovernanceReport.model_validate(raw)
