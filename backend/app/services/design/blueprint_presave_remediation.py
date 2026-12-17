"""Pre-save blueprint auto-remediation for autonomous mode.

Repairs blueprint-level mechanisms and BIM QA blockers *before* any ModelRevision exists, so an
autonomous build that hit a singular solve or pre-save clash can be fixed and re-verified instead of
leaving orphaned failed scenarios. Every change is deterministic and reported as a diff row.
"""

from __future__ import annotations

from typing import Any

from app.domain.universal_blueprint import UniversalStructureBlueprint

MAX_REMEDIATION_PASSES = 3


def _qa_for(verification: dict[str, Any]) -> dict[str, Any]:
    from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa

    doc = verification.get("document")
    if not isinstance(doc, dict) or not doc.get("components"):
        return {"passed": False, "violations": [{"gate": "empty_model", "code": "EMPTY_COMPONENTS", "message": "No compiled components."}],
                "counts": {}, "summary": "Blueprint did not compile to any components."}
    return evaluate_pre_save_bim_qa(doc)


def _failure_codes(verification: dict[str, Any], qa: dict[str, Any]) -> list[str]:
    codes: list[str] = []
    if (verification.get("summary") or {}).get("singular"):
        codes.append("FEA_SINGULAR_MECHANISM")
    eq = verification.get("equilibrium_proof") or {}
    if isinstance(eq, dict) and eq.get("verified") is False:
        codes.append("EQUILIBRIUM_NOT_VERIFIED")
    for v in qa.get("violations") or []:
        if isinstance(v, dict):
            codes.append(str(v.get("code") or "QA_FAIL"))
    return codes


def _clash_component_ids(qa: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for v in qa.get("violations") or []:
        if isinstance(v, dict) and v.get("gate") == "bim_clashes":
            for key in ("component_a_id", "component_b_id"):
                if v.get(key):
                    ids.append(str(v[key]))
    return ids


def remediate_blueprint_for_presave(blueprint_payload: dict[str, Any], *, max_iterations: int = 4) -> dict[str, Any]:
    """Iteratively repair a blueprint until it verifies (non-singular) and passes the pre-save QA gate."""
    from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint
    from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint

    working = expand_parametric_blueprint(UniversalStructureBlueprint.model_validate(blueprint_payload).model_copy(deep=True))
    verification = verify_and_optimize_blueprint(working, max_iterations=max_iterations)
    qa = _qa_for(verification)
    before = _failure_codes(verification, qa)
    changes: list[dict[str, Any]] = []

    for pass_no in range(1, MAX_REMEDIATION_PASSES + 1):
        singular = bool((verification.get("summary") or {}).get("singular"))
        if not singular and qa.get("passed"):
            break
        applied = False
        if singular:
            # Make pure-pin joints determinate: fix pinned supports and one end of pin-pin members.
            for node in working.nodes:
                if node.restraint == "pinned":
                    node.restraint = "fixed"
                    changes.append({"pass": pass_no, "target": node.id, "category": "support_fixity",
                                    "change": "restraint pinned -> fixed", "reason": "Singular stiffness (mechanism)"})
                    applied = True
            for member in working.members:
                if member.role != "cable" and member.end_release_i == "pinned" and member.end_release_j == "pinned":
                    member.end_release_i = "fixed"
                    changes.append({"pass": pass_no, "target": member.id, "category": "connection_fixity",
                                    "change": "end_release_i pinned -> fixed", "reason": "Singular stiffness (mechanism)"})
                    applied = True
        clash_ids = _clash_component_ids(qa)
        if clash_ids and any("tiebeam" in cid for cid in clash_ids) and working.subsystems.auto_grade_tie_beams:
            working.subsystems.auto_grade_tie_beams = False
            changes.append({"pass": pass_no, "target": "subsystems.auto_grade_tie_beams", "category": "bim_clash",
                            "change": "auto grade tie beams disabled", "reason": "Grade tie beams clash with footings/other tie beams"})
            applied = True
        if clash_ids and any("_pad_" in cid for cid in clash_ids) and working.subsystems.foundation_system != "pile_cap":
            # Remaining pad overlaps (supports closer than ~0.7 m): switch to compact pile caps.
            working.subsystems.foundation_system = "pile_cap"
            changes.append({"pass": pass_no, "target": "subsystems.foundation_system", "category": "bim_clash",
                            "change": "pad footings -> pile caps", "reason": "Overlapping pad footings at closely spaced supports"})
            applied = True
        if not applied:
            break
        verification = verify_and_optimize_blueprint(working, max_iterations=max_iterations)
        qa = _qa_for(verification)

    after = _failure_codes(verification, qa)
    optimized = verification.get("optimized_blueprint") or working.model_dump(mode="json")
    eq = verification.get("equilibrium_proof") or {}
    return {
        "before_failures": before,
        "after_failures": after,
        "changes": changes,
        "resolved": not after,
        "remediatedBlueprint": optimized,
        "verification": {
            "status": verification.get("status"),
            "passed": bool(verification.get("passed")),
            "equilibrium_verified": bool(eq.get("verified")) if isinstance(eq, dict) else False,
            "singular": bool((verification.get("summary") or {}).get("singular")),
            "max_member_dcr": (verification.get("summary") or {}).get("max_member_dcr"),
            "issues": list(verification.get("issues") or [])[:8],
        },
        "qaGate": {
            "passed": bool(qa.get("passed")),
            "counts": qa.get("counts"),
            "summary": qa.get("summary"),
            "violations": list(qa.get("violations") or [])[:12],
        },
    }
