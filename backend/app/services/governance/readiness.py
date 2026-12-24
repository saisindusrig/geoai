"""Design Readiness Classification State Machine (Non-Forged Governance Tiers)."""

from __future__ import annotations

from typing import Any, Final, Sequence

from app.services.governance.models import (
    DesignReadinessLiteral,
    IndependentVerificationResult,
)


def detect_trimesh_fallback_components(components: Sequence[dict[str, Any]] | None) -> list[str]:
    """Return IDs of any components whose CAD B-Rep fell back to trimesh_fallback or failed worker_brep_valid."""
    bad: list[str] = []
    for idx, comp in enumerate(components or ()):
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or comp.get("name") or f"components[{idx}]")
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        cad = comp.get("cad") if isinstance(comp.get("cad"), dict) else {}
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        u_cad = univ.get("cad") if isinstance(univ.get("cad"), dict) else {}

        is_fallback = False
        for holder in (comp, meta, cad, u_cad):
            if not holder:
                continue
            if str(holder.get("geometry_backend") or "").strip().lower() == "trimesh_fallback":
                is_fallback = True
                break
            if holder.get("worker_brep_valid") is False:
                is_fallback = True
                break
            diag = holder.get("diagnostics") if isinstance(holder.get("diagnostics"), dict) else {}
            if diag.get("worker_brep_valid") is False:
                is_fallback = True
                break
            if str(diag.get("geometry_backend") or "").strip().lower() == "trimesh_fallback":
                is_fallback = True
                break
        if is_fallback:
            bad.append(cid)
    return bad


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


def evaluate_lod_status(components: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Deterministically evaluate achieved LOD level (0/200/300/350/400) from actual component detailing."""
    comps = [c for c in (components or []) if isinstance(c, dict)]
    if not comps:
        return {"lod_level": 0, "lod_detailed": False, "reasons": ["No components present."]}

    total = len(comps)
    with_identity = 0
    with_universal_core = 0
    with_detailing = 0
    with_fab = 0
    has_primary_structural = False

    for c in comps:
        ident = c.get("identity") if isinstance(c.get("identity"), dict) else {}
        if c.get("catalog_id") or ident.get("catalog_id"):
            with_identity += 1
        u = c.get("universal") if isinstance(c.get("universal"), dict) else {}
        if isinstance(u.get("geometry"), dict) and isinstance(u.get("material"), dict) and isinstance(u.get("quantities"), dict):
            with_universal_core += 1
        cat = str(c.get("category") or c.get("layer") or "").lower()
        cid = str(c.get("catalog_id") or ident.get("catalog_id") or "").lower()
        meta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
        if any(k in cat for k in ("col", "beam", "slab", "footing", "foundation", "pier", "girder", "deck", "wall")):
            has_primary_structural = True
        if (
            cid.startswith(("hw.", "det.", "str_conn_"))
            or any(k in cat for k in ("base_plate", "connection", "bolt", "anchor", "rebar", "stirrup", "mep", "pipe", "duct", "barrier", "drain"))
            or any(meta.get(k) for k in ("baseplate", "anchor_bolt", "rebar_cage", "reinforcement_model", "hsfg_bolt_group"))
        ):
            with_detailing += 1
        if meta.get("piece_mark") and (meta.get("section_name") or meta.get("steel_profile")):
            with_fab += 1

    id_ratio = with_identity / total
    univ_ratio = with_universal_core / total
    reasons: list[str] = []
    if id_ratio < 0.8:
        reasons.append(f"Only {with_identity}/{total} components carry registered catalog identity.")
    if univ_ratio < 0.5:
        reasons.append(f"Only {with_universal_core}/{total} components carry universal geometry/material/quantities.")

    if id_ratio < 0.5:
        lod = 200
    elif univ_ratio < 0.5:
        lod = 300
    elif with_fab > 0 and with_detailing > 0:
        from app.services.governance.assembly_completeness import evaluate_assembly_completeness

        completeness = evaluate_assembly_completeness(comps)
        if completeness.passed:
            lod = 400
        else:
            lod = 350
            reasons.extend(completeness.reasons or ["Assembly completeness check did not pass for LOD 400."])
    elif with_detailing > 0 or (not has_primary_structural and univ_ratio >= 0.8):
        lod = 350
    else:
        lod = 300
        reasons.append("Primary structural members lack secondary detailing (baseplates, anchors, rebar, connections, or MEP/civil coordination elements).")

    return {
        "lod_level": lod,
        "lod_detailed": lod >= 350,
        "lod_400_complete": lod >= 400,
        "counts": {
            "total": total,
            "with_identity": with_identity,
            "with_universal_core": with_universal_core,
            "with_detailing": with_detailing,
            "with_fabrication_marks": with_fab,
        },
        "reasons": reasons,
    }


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
        components: Sequence[dict[str, Any]] | None = None,
        has_trimesh_fallback: bool = False,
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
        fallback_ids = detect_trimesh_fallback_components(components)
        if has_trimesh_fallback or fallback_ids:
            sample = ", ".join(fallback_ids[:5]) if fallback_ids else "freeform component"
            verify_blockers.append(
                f"Exact OpenCASCADE B-Rep validation failed (geometry_backend='trimesh_fallback' or worker_brep_valid=False on {sample}); "
                "COMPUTATIONALLY_VERIFIED is blocked."
            )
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
