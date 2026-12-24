"""Independent Verification Protocol & Equilibrium/Tolerance Helpers."""

from __future__ import annotations

import math
from typing import Any, Protocol, Sequence, runtime_checkable

from app.services.governance.models import (
    IndependentCheckDelta,
    IndependentVerificationResult,
)

DEFAULT_REL_TOLERANCE = 0.005  # 0.5%
MAX_EQUILIBRIUM_RESIDUAL_KN = 1e-4

DISCIPLINE_TOLERANCES: dict[str, dict[str, float]] = {
    "equilibrium": {"residual_kn": 1e-4, "moment_knm": 1e-4},
    "steel": {"rel_diff": 0.005, "mass_rel_diff": 0.005, "clearance_mm": 0.0},
    "rcc": {"rel_diff": 0.01, "mass_rel_diff": 0.005, "cover_mm": 0.0},
    "timber": {"rel_diff": 0.01, "mass_rel_diff": 0.005},
    "geotech": {"bearing_fos": 0.015, "settlement": 0.02, "earthwork": 0.01},
    "mepf": {"hydraulic_electrical": 0.02, "thermal": 0.03, "clearance": 0.0},
    "civil": {"stationing_m": 1e-3, "bridge_envelope": 0.01, "hydrology": 0.02, "earthwork": 0.01},
    "architecture": {"linear_m": 1e-3, "area": 0.001, "physics": 0.005, "egress_mm": 0.0},
    "special_infra": {"rel_diff": 0.01},
}


@runtime_checkable
class IndependentVerifier(Protocol):
    """Independent checker contract decoupled from the primary sizing/generation engine."""

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        ...


def compute_relative_diff(primary_value: float, independent_value: float) -> float:
    """Compute relative difference |primary - independent| / max(|independent|, |primary|, 1e-12)."""
    p = float(primary_value)
    ind = float(independent_value)
    if not (math.isfinite(p) and math.isfinite(ind)):
        raise ValueError("Cannot compare non-finite check values.")
    denom = abs(ind)
    if denom <= 1e-12:
        if abs(p) <= 1e-12:
            return 0.0
        denom = max(abs(p), 1e-12)
    return abs(p - ind) / denom


def compare_check_delta(
    check_id: str,
    primary_value: float,
    independent_value: float,
    *,
    tolerance: float = DEFAULT_REL_TOLERANCE,
    note: str = "",
) -> IndependentCheckDelta:
    """Compare a primary solver value against an independent calculation within tolerance."""
    rel_diff = compute_relative_diff(primary_value, independent_value)
    return IndependentCheckDelta(
        check_id=check_id,
        primary_value=float(primary_value),
        independent_value=float(independent_value),
        rel_diff=rel_diff,
        tolerance=float(tolerance),
        passed=rel_diff <= float(tolerance),
        note=note,
    )


def _sum_force_vectors(
    vectors: Sequence[float] | Sequence[Sequence[float]],
) -> tuple[float, float, float]:
    if not vectors:
        return (0.0, 0.0, 0.0)
    first = vectors[0]
    if isinstance(first, (int, float)) and not isinstance(first, bool):
        if len(vectors) != 3:
            raise ValueError("Force vector must have 3 components (Fx, Fy, Fz).")
        fx, fy, fz = (float(vectors[0]), float(vectors[1]), float(vectors[2]))
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            raise ValueError("Force vector components must be finite.")
        return (fx, fy, fz)

    sx, sy, sz = 0.0, 0.0, 0.0
    for vec in vectors:
        if not isinstance(vec, Sequence) or len(vec) < 3:
            raise ValueError("Each force vector in sequence must have at least 3 components.")
        fx, fy, fz = float(vec[0]), float(vec[1]), float(vec[2])
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            raise ValueError("Force vector components must be finite.")
        sx += fx
        sy += fy
        sz += fz
    return (sx, sy, sz)


def verify_equilibrium_residual(
    applied_forces_kn: Sequence[float] | Sequence[Sequence[float]],
    support_reactions_kn: Sequence[float] | Sequence[Sequence[float]],
    *,
    max_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
) -> tuple[bool, float]:
    """Verify global static equilibrium |sum(F_applied) + sum(R_support)| < max_residual_kn."""
    afx, afy, afz = _sum_force_vectors(applied_forces_kn)
    rfx, rfy, rfz = _sum_force_vectors(support_reactions_kn)
    residual = max(abs(afx + rfx), abs(afy + rfy), abs(afz + rfz))
    return (residual < float(max_residual_kn), residual)


def evaluate_deltas_and_result(
    *,
    verifier_id: str,
    verifier_version: str,
    global_equilibrium_residual_kn: float,
    deltas: list[IndependentCheckDelta],
    mass_reconciliation_rel_diff: float = 0.0,
    max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    mass_tolerance: float = DEFAULT_REL_TOLERANCE,
    min_required_checks: int = 1,
    equilibrium_evidence_present: bool = True,
    extra_blockers: Sequence[str] | None = None,
) -> IndependentVerificationResult:
    """Aggregate equilibrium, mass reconciliation, and check deltas into IndependentVerificationResult.

    Fails closed when ``len(deltas) < min_required_checks`` or when required
    equilibrium evidence is missing.
    """
    res_kn = float(global_equilibrium_residual_kn)
    mass_diff = float(mass_reconciliation_rel_diff)
    if not (math.isfinite(res_kn) and math.isfinite(mass_diff)):
        raise ValueError("Equilibrium residual and mass diff must be finite.")

    blockers: list[str] = []
    if not equilibrium_evidence_present:
        blockers.append(
            "Equilibrium proof or applied/reaction forces missing; cannot verify static equilibrium."
        )
    if len(deltas) < int(min_required_checks):
        blockers.append(
            f"Independent verification requires at least {int(min_required_checks)} check delta(s), "
            f"got {len(deltas)} (fail-closed)."
        )
    if res_kn >= float(max_equilibrium_residual_kn):
        blockers.append(
            f"Global equilibrium residual {res_kn:.6g} kN >= {max_equilibrium_residual_kn:.6g} kN limit."
        )
    if mass_diff > float(mass_tolerance):
        blockers.append(
            f"Mass reconciliation discrepancy {mass_diff:.4%} exceeds {mass_tolerance:.2%} tolerance."
        )
    for d in deltas:
        if not d.passed:
            blockers.append(
                f"Independent check '{d.check_id}' diverged by {d.rel_diff:.4%} (tolerance {d.tolerance:.2%})."
            )
    for eb in extra_blockers or ():
        if eb and eb not in blockers:
            blockers.append(str(eb))

    return IndependentVerificationResult(
        verifier_id=verifier_id,
        verifier_version=verifier_version,
        passed=len(blockers) == 0,
        global_equilibrium_residual_kn=res_kn,
        mass_reconciliation_rel_diff=mass_diff,
        deltas=list(deltas),
        blockers=blockers,
    )
