"""Design Readiness Classification State Machine (Non-Forged Governance Tiers)."""

from __future__ import annotations

from typing import Final

from app.services.governance.models import (
    DesignReadinessLiteral,
    IndependentVerificationResult,
)


class ReadinessViolationError(ValueError):
    """Raised when an automated/AI caller attempts to forge or assign PROFESSIONALLY_APPROVED."""


READINESS_ORDER: Final[tuple[DesignReadinessLiteral, ...]] = (
    "CONCEPTUAL",
    "PRELIMINARY",
    "DETAILED",
    "COMPUTATIONALLY_VERIFIED",
    "PROFESSIONALLY_APPROVED",
)

_READINESS_RANK: Final[dict[str, int]] = {
    state: idx for idx, state in enumerate(READINESS_ORDER)
}

READINESS_LABELS: Final[dict[DesignReadinessLiteral, str]] = {
    "CONCEPTUAL": "CONCEPTUAL — Massing / Unconfirmed Reference Only",
    "PRELIMINARY": "PRELIMINARY — Initial Sizing with Assumed or Partial Inputs",
    "DETAILED": "DETAILED — LOD 350-400 Geometry & Detailing Complete",
    "COMPUTATIONALLY_VERIFIED": "COMPUTATIONALLY_VERIFIED — Pending Licensed PE/SE Review",
    "PROFESSIONALLY_APPROVED": "PROFESSIONALLY_APPROVED — Licensed Engineer Sign-Off Recorded",
}


def readiness_label(state: DesignReadinessLiteral) -> str:
    return READINESS_LABELS[state]


def is_readiness_at_least(
    state: str,
    minimum: DesignReadinessLiteral = "DETAILED",
) -> bool:
    if state not in _READINESS_RANK:
        return False
    return _READINESS_RANK[state] >= _READINESS_RANK[minimum]


class DesignReadinessStateMachine:
    """Evaluates non-forged automated readiness tiers up to COMPUTATIONALLY_VERIFIED."""

    @staticmethod
    def evaluate(
        *,
        requested_state: str | None = None,
        has_geometry: bool = True,
        is_massing_only: bool = False,
        geometry_reference_only: bool = False,
        unconfirmed_sketch: bool = False,
        lod_detailed: bool = False,
        has_assumed_inputs: bool = False,
        bim_qa_passed: bool = False,
        critical_clashes: int = 0,
        floating_parts: int = 0,
        ids_passed: bool = False,
        solver_converged: bool = False,
        max_utilization: float | None = None,
        independent_verification: IndependentVerificationResult | None = None,
        compliance_claim_allowed: bool | None = None,
    ) -> tuple[DesignReadinessLiteral, list[str]]:
        """Evaluate readiness state and return ``(state, blockers_to_higher_tier)``.

        Strictly forbids automated assignment of ``PROFESSIONALLY_APPROVED`` by raising
        ``ReadinessViolationError``.
        """
        if requested_state is not None and str(requested_state).strip().upper() == "PROFESSIONALLY_APPROVED":
            raise ReadinessViolationError(
                "PROFESSIONALLY_APPROVED is strictly forbidden via AI, tools, or automated evaluation; "
                "use POST /api/projects/{project_id}/engineering-signoff with licensed PE/SE credentials."
            )

        blockers: list[str] = []

        # 1. Conceptual cap conditions
        if not has_geometry:
            blockers.append("No 3D structural geometry is present.")
            return ("CONCEPTUAL", blockers)
        if is_massing_only:
            blockers.append("Model is conceptual massing/intent only without engineered members.")
            return ("CONCEPTUAL", blockers)
        if unconfirmed_sketch:
            blockers.append("Uploaded sketch or image dimensions are unconfirmed.")
            return ("CONCEPTUAL", blockers)
        if geometry_reference_only and not solver_converged:
            blockers.append(
                "Raw mesh input is tagged GEOMETRY_REFERENCE_ONLY and cannot be treated as engineered elements."
            )
            return ("CONCEPTUAL", blockers)

        # 2. Preliminary cap conditions
        if geometry_reference_only:
            blockers.append(
                "Raw mesh reference limits readiness to PRELIMINARY until mapped to typed structural elements."
            )
            return ("PRELIMINARY", blockers)

        if has_assumed_inputs:
            blockers.append(
                "Unverified ASSUMED or IMAGE_ESTIMATED inputs are present; field confirmation is required."
            )
        if not lod_detailed:
            blockers.append("LOD 350-400 detailing (connections, baseplates, foundations, rebar) is incomplete.")
        if not bim_qa_passed:
            blockers.append("6-Gate Pre-Save BIM QA has not passed.")
        if critical_clashes > 0:
            blockers.append(f"{critical_clashes} critical BIM clash(es) remain unresolved.")
        if floating_parts > 0:
            blockers.append(f"{floating_parts} floating or disconnected component(s) detected.")

        if blockers:
            return ("PRELIMINARY", blockers)

        # 3. Check promotion from DETAILED -> COMPUTATIONALLY_VERIFIED
        verify_blockers: list[str] = []
        if not solver_converged:
            verify_blockers.append("Deterministic structural solver has not converged.")
        if max_utilization is None:
            verify_blockers.append("Governing maximum utilization ratio is missing.")
        elif max_utilization > 1.0:
            verify_blockers.append(
                f"Maximum utilization ratio ({max_utilization:.3f}) exceeds 1.00."
            )
        if independent_verification is None:
            verify_blockers.append("Independent verifier check has not been executed.")
        elif not independent_verification.passed:
            verify_blockers.extend(
                independent_verification.blockers
                or ["Independent verifier did not pass within tolerance."]
            )
        if not ids_passed:
            verify_blockers.append("IFC / IDS 1.0 semantic validation has not passed.")
        if compliance_claim_allowed is False:
            verify_blockers.append("Code compliance claim guard returned False.")

        if verify_blockers:
            return ("DETAILED", verify_blockers)

        return ("COMPUTATIONALLY_VERIFIED", ["Pending Licensed PE/SE Review"])
