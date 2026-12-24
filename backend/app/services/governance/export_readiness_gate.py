"""Multi-studio Export Readiness & Sign-Off Quality Gate (M3).

Evaluates whether a federated project revision (or studio deliverable) is safe
to approve, sign off, or export for construction / fabrication.

Hard checks:
1. 6-gate Pre-Save BIM QA (`passed == True`, `strict_catalog_identity == True`,
   `floating_parts == 0`) for studio/BIM-QA-managed revisions.
2. Zero unresolved `critical` or blocking `major` `BimCoordinationIssue` rows
   (`status in ("open", "in_review")`).
3. Zero `StudioRevalidationRun` rows in `("queued", "running", "attention_required", "failed")`
   and no impacted/blocked `StudioWorkingModel` states (`stale`, `rejected`, `needs_pull`,
   plus unpublished `draft` when approving a specific studio).
4. When `require_professional_approval=True`: zero unverified critical `ASSUMED`
   inputs and `readiness_state >= COMPUTATIONALLY_VERIFIED`.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.project_access import ALL_STUDIOS
from app.db.models import (
    AssistantDraftSession,
    AssistantReviewPackage,
    AuditLog,
    BimCoordinationIssue,
    ModelRevision,
    ProjectHead,
    StudioRevalidationRun,
    StudioWorkingModel,
)
from app.domain.studio_collaboration import (
    ExportBlockerItem,
    ExportGateDecision,
)
from app.services.design.bim_coordination import classify_bim_discipline
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.governance.audit_trail import extract_governance_metadata
from app.services.governance.code_registry import evaluate_compliance_claim
from app.services.governance.models import (
    DesignReadinessLiteral,
    IndependentVerificationResult,
    StudioLiteral,
)
from app.services.governance.readiness import (
    DesignReadinessStateMachine,
    detect_trimesh_fallback_components,
    evaluate_lod_status,
    is_readiness_at_least,
)

_STUDIO_TO_BIM_DISCIPLINES: dict[StudioLiteral, frozenset[str]] = {
    "architecture": frozenset({"ARCH"}),
    "structural": frozenset({"STR", "DET"}),
    "mepf": frozenset({"MEP"}),
    "civil": frozenset({"GEO"}),
}

_CRITICAL_ASSUMED_PREFIXES = (
    "soil_sbc",
    "water_table",
    "geotech",
    "sbc",
    "bearing_capacity",
    "seismic",
    "wind",
    "live_load",
)


def _get_head_and_target_revision(
    db: Session,
    project_id: int,
    *,
    revision_id: int | None = None,
) -> tuple[ProjectHead | None, ModelRevision | None]:
    head = db.get(ProjectHead, project_id)
    if revision_id is not None:
        rev = (
            db.query(ModelRevision)
            .filter(ModelRevision.id == revision_id, ModelRevision.project_id == project_id)
            .first()
        )
        return head, rev
    if head is not None and head.head_revision_id is not None:
        rev = db.get(ModelRevision, head.head_revision_id)
        if rev is not None and rev.project_id == project_id:
            return head, rev
    rev = (
        db.query(ModelRevision)
        .filter(ModelRevision.project_id == project_id)
        .order_by(ModelRevision.revision_number.desc(), ModelRevision.id.desc())
        .first()
    )
    return head, rev


def _classify_owner_safe(comp: dict[str, Any]) -> StudioLiteral:
    from app.services.studios.federated_bim_service import classify_component_owner

    return classify_component_owner(comp)


def _element_uid_safe(comp: dict[str, Any]) -> str:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    return str(meta.get("element_uid") or comp.get("id") or "").strip()


def _issue_touches_studio(iss: BimCoordinationIssue, studio_id: StudioLiteral, studio_uids: set[str]) -> bool:
    discs = _STUDIO_TO_BIM_DISCIPLINES[studio_id]
    if iss.discipline_a in discs or iss.discipline_b in discs:
        return True
    if iss.component_a_id in studio_uids or iss.component_b_id in studio_uids:
        return True
    return False


def _studio_for_discipline(disc: str) -> StudioLiteral | None:
    d = (disc or "").upper()
    if d == "ARCH":
        return "architecture"
    if d in ("STR", "DET"):
        return "structural"
    if d == "MEP":
        return "mepf"
    if d == "GEO":
        return "civil"
    return None


def _latest_revalidation_status(db: Session, project_id: int, studio_id: StudioLiteral) -> str:
    run = (
        db.query(StudioRevalidationRun)
        .filter(
            StudioRevalidationRun.project_id == project_id,
            StudioRevalidationRun.target_studio == studio_id,
            StudioRevalidationRun.status != "superseded",
        )
        .order_by(StudioRevalidationRun.id.desc())
        .first()
    )
    return str(run.status) if run is not None else "idle"


def _derive_readiness_state(
    *,
    head_doc: dict[str, Any] | None = None,
    components: list[dict[str, Any]],
    qa_passed: bool,
    blocking_clashes: int,
    floating_parts: int = 0,
    no_blockers: bool,
    reval_blocked: bool,
    has_unverified_assumed: bool,
) -> DesignReadinessLiteral:
    if not components:
        return "CONCEPTUAL"

    doc = head_doc if isinstance(head_doc, dict) else {}
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    gov = extract_governance_metadata(doc)
    lod_info = evaluate_lod_status(components)

    is_massing = str(meta.get("engineering_status") or "").lower() == "conceptual_unverified"
    geom_ref_only = bool(
        meta.get("geometry_reference_only")
        or any(
            isinstance(c, dict)
            and isinstance(c.get("metadata"), dict)
            and c["metadata"].get("provenance_tag") == "GEOMETRY_REFERENCE_ONLY"
            for c in components
        )
    )

    indep_ver: IndependentVerificationResult | None = None
    if gov is not None and gov.independent_verification is not None:
        indep_ver = gov.independent_verification
    elif isinstance(meta.get("independent_verification"), dict):
        try:
            indep_ver = IndependentVerificationResult.model_validate(meta["independent_verification"])
        except Exception:
            indep_ver = None

    solved_phys = doc.get("solved_physics") if isinstance(doc.get("solved_physics"), dict) else {}
    so2 = solved_phys.get("second_order_solver") if isinstance(solved_phys.get("second_order_solver"), dict) else {}
    solver_meta = meta.get("solver_meta") if isinstance(meta.get("solver_meta"), dict) else {}
    if solver_meta:
        solver_converged = bool(solver_meta.get("converged")) and int(solver_meta.get("convergence_code", 0)) == 0
    elif so2:
        solver_converged = (so2.get("converged") is True) and (so2.get("equilibrium_verified") is True)
    else:
        solver_converged = False

    ids_meta = meta.get("ids_validation") if isinstance(meta.get("ids_validation"), dict) else {}
    if "passed" in ids_meta:
        ids_passed = bool(ids_meta.get("passed")) and str(ids_meta.get("ruleset") or "") == "verified_v2"
    else:
        ids_passed = False

    max_ur: float | None = None
    if gov is not None and gov.audit_entries:
        max_ur = max(float(e.utilization_ratio) for e in gov.audit_entries)
    elif solved_phys.get("ur_max") is not None:
        try:
            max_ur = float(solved_phys["ur_max"])
        except (TypeError, ValueError):
            max_ur = None
    elif isinstance(meta.get("governance_readiness"), dict) and meta["governance_readiness"].get("max_utilization") is not None:
        try:
            max_ur = float(meta["governance_readiness"]["max_utilization"])
        except (TypeError, ValueError):
            max_ur = None

    compliance_allowed: bool | None = None
    if gov is not None and gov.code_coverage:
        claim_ok, _ = evaluate_compliance_claim(gov.code_coverage, gov.audit_entries)
        compliance_allowed = bool(claim_ok and gov.compliance_claim_allowed)

    has_assumed = bool(
        has_unverified_assumed
        or (gov is not None and bool(gov.assumed_inputs))
    )
    lod_detailed = bool(
        meta.get("lod_detailed")
        or (int(meta.get("lod_level") or 0) >= 350)
        or lod_info.get("lod_detailed")
    )
    doc_fallback = (
        str(meta.get("geometry_backend") or "").strip().lower() == "trimesh_fallback"
        or (isinstance(meta.get("diagnostics"), dict) and meta["diagnostics"].get("worker_brep_valid") is False)
        or meta.get("worker_brep_valid") is False
    )
    fallback_comps = detect_trimesh_fallback_components(components)

    state, _blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=bool(components),
        is_massing_only=is_massing,
        geometry_reference_only=geom_ref_only,
        lod_detailed=lod_detailed,
        has_assumed_inputs=has_assumed,
        bim_qa_passed=bool(qa_passed and no_blockers and not reval_blocked),
        critical_clashes=int(blocking_clashes),
        floating_parts=int(floating_parts),
        ids_passed=ids_passed,
        solver_converged=solver_converged,
        max_utilization=max_ur,
        independent_verification=indep_ver,
        compliance_claim_allowed=compliance_allowed,
        components=components,
        has_trimesh_fallback=bool(doc_fallback or fallback_comps),
    )
    return state


def _find_unverified_critical_assumed(
    head_doc: dict[str, Any],
    *,
    confirmed_site_geotech: bool = False,
) -> list[str]:
    found: list[str] = []
    gov = extract_governance_metadata(head_doc)
    if gov is not None and gov.assumed_inputs:
        for item in gov.assumed_inputs:
            lower = str(item).strip().lower()
            if confirmed_site_geotech and any(k in lower for k in ("soil", "sbc", "geotech", "water_table", "bearing")):
                continue
            if any(tok in lower for tok in _CRITICAL_ASSUMED_PREFIXES):
                found.append(str(item))

    meta = head_doc.get("metadata") if isinstance(head_doc.get("metadata"), dict) else {}
    studios_meta = meta.get("studios") if isinstance(meta.get("studios"), dict) else {}
    civil_meta = studios_meta.get("civil") if isinstance(studios_meta.get("civil"), dict) else {}
    prov = str(civil_meta.get("soil_sbc_provenance") or "").strip().upper()
    if prov == "ASSUMED" and not confirmed_site_geotech and "soil_sbc_kpa" not in found:
        found.append("soil_sbc_kpa (ASSUMED)")
    return found


class ExportReadinessGate:
    """Centralized quality, coordination, and readiness gate for approvals and exports."""

    @staticmethod
    def evaluate_export_readiness(
        db: Session,
        project_id: int,
        *,
        target_studio: StudioLiteral | None = None,
        revision_id: int | None = None,
        require_professional_approval: bool = False,
        allow_preliminary_preview: bool = False,
        confirmed_site_geotech: bool = False,
        export_tier: str | None = None,
    ) -> ExportGateDecision:
        head, target_rev = _get_head_and_target_revision(db, project_id, revision_id=revision_id)
        blockers: list[ExportBlockerItem] = []

        head_doc = (
            target_rev.document_json
            if (target_rev is not None and isinstance(target_rev.document_json, dict))
            else None
        )
        all_comps = list(head_doc.get("components") or []) if head_doc else []
        meta = (head_doc.get("metadata") if isinstance(head_doc.get("metadata"), dict) else {}) if head_doc else {}

        has_studio_working_models = (
            db.query(StudioWorkingModel.id)
            .filter(StudioWorkingModel.project_id == project_id)
            .first()
            is not None
        )
        is_studio_managed = bool(
            has_studio_working_models
            or (isinstance(meta.get("studios"), dict) and bool(meta.get("studios")))
            or isinstance(meta.get("bim_qa"), dict)
            or (head is not None and bool(head.collaborative_mode))
        )

        # 1. 6-gate Pre-Save BIM QA (always evaluated on non-empty models)
        qa_passed = False
        floating_parts_count = 0
        if head_doc is None or not all_comps:
            blockers.append(
                ExportBlockerItem(
                    code="NO_FEDERATED_MODEL",
                    severity="critical",
                    title="No published federated model",
                    plain_english_reason="Publish at least one studio model before approving or exporting.",
                    target_studio=target_studio or "architecture",
                    target_stage="design",
                    unblock_role="editor",
                )
            )
        else:
            explicit_bim_qa = meta.get("bim_qa") if isinstance(meta.get("bim_qa"), dict) else None
            if explicit_bim_qa is not None and (
                explicit_bim_qa.get("passed") is False
                or str(explicit_bim_qa.get("release_status") or "").upper() == "BLOCKED"
            ):
                qa_passed = False
                floating_parts_count = int(explicit_bim_qa.get("floating_parts", 0) or 0)
                blockers.append(
                    ExportBlockerItem(
                        code="BIM_QA_FAILED",
                        severity="critical",
                        title="Quality assurance check failed",
                        plain_english_reason="Model failed Pre-Save BIM QA checks.",
                        target_studio=target_studio or "structural",
                        target_stage="review",
                        unblock_role="editor",
                    )
                )
            else:
                qa_report = evaluate_pre_save_bim_qa(head_doc, strict_catalog_identity=True)
                qa_passed = bool(qa_report.get("passed", False))
                floating_parts_count = int(
                    qa_report.get("floating_parts_count")
                    if qa_report.get("floating_parts_count") is not None
                    else (qa_report.get("counts") or {}).get("structural_connectivity", 0)
                )
                if not qa_passed or floating_parts_count > 0:
                    qa_passed = False
                    violations = list(qa_report.get("violations") or [])
                    if not violations and floating_parts_count > 0:
                        violations = [
                            {
                                "code": "FLOATING_PART",
                                "message": f"{floating_parts_count} floating or disconnected component(s) found in model.",
                            }
                        ]
                    for v in violations[:5]:
                        cid = str(v.get("component_id") or v.get("component_a_id") or "")
                        inferred_studio = target_studio
                        if inferred_studio is None and cid:
                            for c in all_comps:
                                if isinstance(c, dict) and _element_uid_safe(c) == cid:
                                    inferred_studio = _classify_owner_safe(c)
                                    break
                        blockers.append(
                            ExportBlockerItem(
                                code=str(v.get("code") or "BIM_QA_FAILED"),
                                severity="critical",
                                title="Quality assurance check failed",
                                plain_english_reason=str(v.get("message") or "Model failed 6-Gate Pre-Save BIM QA."),
                                target_studio=inferred_studio or "architecture",
                                target_stage="review",
                                focus_element_uids=[cid] if cid else [],
                                unblock_role="editor",
                            )
                        )

        # 2. Unresolved critical or blocking major BIM coordination clashes
        open_issues = (
            db.query(BimCoordinationIssue)
            .filter(
                BimCoordinationIssue.project_id == project_id,
                BimCoordinationIssue.status.in_(("open", "in_review")),
                BimCoordinationIssue.severity.in_(("critical", "major")),
            )
            .all()
        )
        relevant_issues: list[BimCoordinationIssue] = []
        if target_studio is not None:
            studio_uids = {
                _element_uid_safe(c)
                for c in all_comps
                if isinstance(c, dict) and _classify_owner_safe(c) == target_studio
            }
            for iss in open_issues:
                if _issue_touches_studio(iss, target_studio, studio_uids):
                    relevant_issues.append(iss)
        else:
            relevant_issues = list(open_issues)

        for iss in relevant_issues:
            uids = [u for u in (iss.component_a_id, iss.component_b_id) if u]
            issue_studio = target_studio or _studio_for_discipline(iss.discipline_b) or _studio_for_discipline(iss.discipline_a) or "mepf"
            blockers.append(
                ExportBlockerItem(
                    code="BLOCKING_CLASH",
                    severity="critical" if iss.severity == "critical" else "major",
                    title=iss.title or "Unresolved 3D coordination clash",
                    plain_english_reason=(
                        iss.description
                        or f"Resolve {iss.severity} clash between {iss.discipline_a} and {iss.discipline_b}."
                    ),
                    target_studio=issue_studio,
                    target_stage="review",
                    focus_element_uids=uids,
                    unblock_role="editor",
                )
            )

        # 3. Studio working-model status & downstream revalidation state
        studios_to_check: tuple[StudioLiteral, ...] = (target_studio,) if target_studio else ALL_STUDIOS
        stale_or_failed: list[StudioLiteral] = []
        target_rev_id = target_rev.id if target_rev is not None else None
        reval_blocked = False

        for sid in studios_to_check:
            wm = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == sid)
                .first()
            )
            if target_studio is not None:
                if wm is None:
                    stale_or_failed.append(sid)
                    blockers.append(
                        ExportBlockerItem(
                            code="STUDIO_NOT_PUBLISHED",
                            severity="critical",
                            title=f"{sid.title()} studio has not been published",
                            plain_english_reason=f"Publish {sid} studio before approving or exporting.",
                            target_studio=sid,
                            target_stage="design",
                            unblock_role="editor",
                        )
                    )
                elif wm.status in ("draft", "rejected", "stale", "needs_pull") or wm.published_federated_revision_id != target_rev_id:
                    stale_or_failed.append(sid)
                    blockers.append(
                        ExportBlockerItem(
                            code=f"STUDIO_{wm.status.upper()}",
                            severity="critical",
                            title=f"{sid.title()} studio is {wm.status}",
                            plain_english_reason=(
                                f"{sid.title()} studio must be published to the latest federated revision "
                                f"(current status: {wm.status})."
                            ),
                            target_studio=sid,
                            target_stage="review" if wm.status in ("stale", "rejected") else "design",
                            unblock_role="editor",
                        )
                    )
            else:
                if wm is not None and wm.status in ("stale", "rejected", "needs_pull"):
                    stale_or_failed.append(sid)
                    blockers.append(
                        ExportBlockerItem(
                            code=f"STUDIO_{wm.status.upper()}",
                            severity="critical",
                            title=f"{sid.title()} studio requires attention ({wm.status})",
                            plain_english_reason=f"{sid.title()} studio is marked '{wm.status}' and must be re-published or resolved.",
                            target_studio=sid,
                            target_stage="review",
                            unblock_role="editor",
                        )
                    )

            reval_status = _latest_revalidation_status(db, project_id, sid)
            if reval_status in ("queued", "running", "attention_required", "failed"):
                reval_blocked = True
                if sid not in stale_or_failed:
                    stale_or_failed.append(sid)
                blockers.append(
                    ExportBlockerItem(
                        code=f"REVALIDATION_{reval_status.upper()}",
                        severity="critical",
                        title=f"{sid.title()} revalidation is {reval_status}",
                        plain_english_reason=f"Downstream revalidation for {sid} is '{reval_status}'.",
                        target_studio=sid,
                        target_stage="review",
                        unblock_role="editor",
                    )
                )

            if target_studio is not None:
                open_studio_branches = (
                    db.query(AssistantDraftSession)
                    .filter(
                        AssistantDraftSession.project_id == project_id,
                        AssistantDraftSession.studio_id == sid,
                        AssistantDraftSession.target_scope == "working_branch",
                        AssistantDraftSession.status.in_(("ACTIVE", "STALE", "CONFLICT")),
                    )
                    .all()
                )
                asnap = wm.analysis_snapshot_json if (wm is not None and isinstance(wm.analysis_snapshot_json, dict)) else {}
                branch_stale_or_clar = bool(
                    open_studio_branches
                    or asnap.get("pending_clarification_id")
                    or (
                        target_rev_id is not None
                        and asnap.get("review_branch_parent_revision_id") is not None
                        and int(asnap["review_branch_parent_revision_id"]) != int(target_rev_id)
                        and (wm is None or wm.status != "published")
                    )
                )
                if branch_stale_or_clar:
                    if sid not in stale_or_failed:
                        stale_or_failed.append(sid)
                    blockers.append(
                        ExportBlockerItem(
                            code="UNMERGED_PRELIMINARY_BRANCH",
                            severity="critical",
                            title=f"{sid.title()} studio has an unmerged preliminary branch",
                            plain_english_reason=(
                                f"Merge or dismiss open preliminary drafts and clarifications in {sid} studio before approving."
                            ),
                            target_studio=sid,
                            target_stage="review",
                            unblock_role="editor",
                        )
                    )

        # 3b. Whole-facility authority: fail closed with PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY
        # whenever target_studio=None sees unapproved, partial, pending, or stale-branch studios.
        if target_studio is None:
            all_wms = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project_id)
                .all()
            )
            open_drafts = (
                db.query(AssistantDraftSession)
                .filter(
                    AssistantDraftSession.project_id == project_id,
                    AssistantDraftSession.status.in_(("ACTIVE", "STALE", "CONFLICT")),
                )
                .all()
            )
            partial_reasons: list[str] = []

            for d in open_drafts:
                if d.target_scope == "working_branch":
                    partial_reasons.append(
                        f"Unmerged preliminary branch '{d.id}' in {d.studio_id or 'studio'}"
                    )
                else:
                    snap_d = d.source_snapshot_json if isinstance(d.source_snapshot_json, dict) else {}
                    p_rev = snap_d.get("review_branch_parent_revision_id")
                    if target_rev_id is not None and p_rev is not None and int(p_rev) != int(target_rev_id):
                        partial_reasons.append(
                            f"Stale preliminary branch '{d.id}' pinned to revision {p_rev}"
                        )
                latest_pkg = (
                    db.query(AssistantReviewPackage)
                    .filter(AssistantReviewPackage.draft_id == d.id)
                    .order_by(AssistantReviewPackage.created_at.desc())
                    .first()
                )
                if latest_pkg is not None and isinstance(latest_pkg.payload_json, dict):
                    if latest_pkg.payload_json.get("pendingClarificationId") or latest_pkg.payload_json.get("pending_clarification_id"):
                        partial_reasons.append(f"Unresolved clarification on draft '{d.id}'")

            for wm_item in all_wms:
                asnap = wm_item.analysis_snapshot_json if isinstance(wm_item.analysis_snapshot_json, dict) else {}
                if asnap.get("pending_clarification_id"):
                    partial_reasons.append(
                        f"{wm_item.studio_id.title()} studio has an unresolved engineering clarification"
                    )
                p_rev = asnap.get("review_branch_parent_revision_id")
                if (
                    target_rev_id is not None
                    and p_rev is not None
                    and int(p_rev) != int(target_rev_id)
                    and wm_item.status != "published"
                ):
                    partial_reasons.append(
                        f"{wm_item.studio_id.title()} preliminary branch is pinned to stale revision {p_rev}"
                    )

            if all_wms and any(w.status == "approved" for w in all_wms):
                unapproved = sorted(
                    {w.studio_id for w in all_wms if w.status != "approved"}
                    | (set(ALL_STUDIOS) - {w.studio_id for w in all_wms})
                )
                if unapproved:
                    partial_reasons.append(
                        f"Only partial studio review completed; unapproved studios: {', '.join(unapproved)}"
                    )

            if require_professional_approval or export_tier == "construction_release":
                if export_tier == "construction_release" and is_studio_managed:
                    if not all_wms or len(all_wms) < len(ALL_STUDIOS) or any(w.status != "approved" for w in all_wms):
                        partial_reasons.append(
                            "Construction release requires all four studios to be approved"
                        )
                has_clash_or_attn = bool(relevant_issues) or any(
                    _latest_revalidation_status(db, project_id, s) in ("attention_required", "failed")
                    for s in ALL_STUDIOS
                )
                for w in all_wms:
                    if w.status in ("draft", "stale", "rejected"):
                        partial_reasons.append(f"{w.studio_id.title()} studio is {w.status}")
                    elif w.status == "needs_pull" and not has_clash_or_attn:
                        partial_reasons.append(f"{w.studio_id.title()} studio is needs_pull")
                if any(_latest_revalidation_status(db, project_id, s) in ("queued", "running") for s in ALL_STUDIOS):
                    partial_reasons.append("Downstream cross-discipline revalidation is still pending")

            if partial_reasons:
                blockers.append(
                    ExportBlockerItem(
                        code="PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY",
                        severity="critical",
                        title="Partial or preliminary review cannot approve whole facility",
                        plain_english_reason="; ".join(dict.fromkeys(partial_reasons))[:500],
                        target_studio="structural",
                        target_stage="review",
                        unblock_role="reviewer",
                    )
                )

        # 4. Professional approval checks (ASSUMED inputs + B-Rep validity + readiness >= COMPUTATIONALLY_VERIFIED)
        doc_fallback = (
            str(meta.get("geometry_backend") or "").strip().lower() == "trimesh_fallback"
            or (isinstance(meta.get("diagnostics"), dict) and meta["diagnostics"].get("worker_brep_valid") is False)
            or meta.get("worker_brep_valid") is False
        )
        fallback_comps = detect_trimesh_fallback_components(all_comps)
        if (require_professional_approval or export_tier == "construction_release") and (doc_fallback or fallback_comps):
            blockers.append(
                ExportBlockerItem(
                    code="TRIMESH_FALLBACK_BLOCKED_FOR_RELEASE",
                    severity="critical",
                    title="Exact OpenCASCADE B-Rep validation required",
                    plain_english_reason=(
                        "One or more freeform components used trimesh_fallback or failed worker_brep_valid; "
                        "construction release and verified approval are blocked."
                    ),
                    target_studio=target_studio or "structural",
                    target_stage="review",
                    focus_element_uids=fallback_comps[:5],
                    unblock_role="reviewer",
                )
            )

        unverified_assumed = (
            _find_unverified_critical_assumed(head_doc or {}, confirmed_site_geotech=confirmed_site_geotech)
            if (require_professional_approval and head_doc is not None)
            else []
        )
        if require_professional_approval and unverified_assumed:
            blockers.append(
                ExportBlockerItem(
                    code="UNVERIFIED_ASSUMED_INPUTS",
                    severity="critical",
                    title="Unconfirmed assumed engineering inputs",
                    plain_english_reason=(
                        "Confirm assumed site inputs before professional sign-off: "
                        + ", ".join(unverified_assumed[:5])
                    ),
                    target_studio="civil",
                    target_stage="plan",
                    unblock_role="reviewer",
                )
            )

        readiness = _derive_readiness_state(
            head_doc=head_doc,
            components=all_comps,
            qa_passed=qa_passed,
            blocking_clashes=len(relevant_issues),
            floating_parts=floating_parts_count,
            no_blockers=len(blockers) == 0,
            reval_blocked=reval_blocked,
            has_unverified_assumed=bool(unverified_assumed),
        )

        if require_professional_approval and not is_readiness_at_least(readiness, "COMPUTATIONALLY_VERIFIED"):
            if not any(b.code == "READINESS_NOT_VERIFIED" for b in blockers):
                blockers.append(
                    ExportBlockerItem(
                        code="READINESS_NOT_VERIFIED",
                        severity="critical",
                        title=f"Readiness is {readiness}",
                        plain_english_reason=(
                            f"Model readiness must reach COMPUTATIONALLY_VERIFIED before professional approval "
                            f"(current: {readiness})."
                        ),
                        target_studio=target_studio or "structural",
                        target_stage="review",
                        unblock_role="reviewer",
                    )
                )

        eligible = True if allow_preliminary_preview else (len(blockers) == 0)
        return ExportGateDecision(
            eligible=eligible,
            blockers=blockers,
            readiness_state=readiness,
            qa_passed=qa_passed,
            blocking_clash_count=len(relevant_issues),
            stale_or_failed_studios=stale_or_failed,
        )

    @staticmethod
    def enforce_export_gate(
        db: Session,
        project_id: int,
        *,
        target_studio: StudioLiteral | None = None,
        revision_id: int | None = None,
        require_professional_approval: bool = False,
        draft_preview: bool = False,
        preview_allowed: bool = True,
        confirmed_site_geotech: bool = False,
        export_tier: str | None = None,
    ) -> tuple[ExportGateDecision, Literal["verified_release", "preliminary_preview"]]:
        eff_req_prof = bool(require_professional_approval or export_tier == "construction_release")
        decision = ExportReadinessGate.evaluate_export_readiness(
            db,
            project_id,
            target_studio=target_studio,
            revision_id=revision_id,
            require_professional_approval=eff_req_prof,
            allow_preliminary_preview=False,
            confirmed_site_geotech=confirmed_site_geotech,
            export_tier=export_tier,
        )
        if decision.eligible:
            return decision, "verified_release"
        if draft_preview and preview_allowed:
            return decision, "preliminary_preview"
        has_partial_review = any(
            b.code == "PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY"
            for b in decision.blockers
        )
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY" if has_partial_review else "EXPORT_BLOCKED_BY_QUALITY_GATE",
                "message": (
                    "Whole-facility release or sign-off is blocked because one or more studios or preliminary branches are unapproved, partial, pending, or stale."
                    if has_partial_review
                    else "Export is blocked until unresolved quality, clash, or revalidation blockers are cleared."
                ),
                "blockers": [b.model_dump() for b in decision.blockers],
                "readiness_state": decision.readiness_state,
                "blocking_clash_count": decision.blocking_clash_count,
                "stale_or_failed_studios": list(decision.stale_or_failed_studios),
            },
        )


def resolve_export_tier_mode(
    db: Session,
    project_id: int,
    *,
    revision_id: int | None = None,
    decision: ExportGateDecision | None = None,
    draft_preview: bool = False,
) -> Literal["preliminary_preview", "computationally_verified_working", "construction_release"]:
    """Classify export tier into preliminary_preview, computationally_verified_working, or construction_release."""
    if draft_preview:
        return "preliminary_preview"
    eff_decision = decision or ExportReadinessGate.evaluate_export_readiness(
        db, project_id, revision_id=revision_id
    )
    if not eff_decision.eligible:
        return "preliminary_preview"

    _, target_rev = _get_head_and_target_revision(db, project_id, revision_id=revision_id)
    if target_rev is not None and isinstance(target_rev.document_json, dict):
        from app.services.private_publication import document_digest

        doc_sha = document_digest(target_rev)
        comps = list(target_rev.document_json.get("components") or [])
        meta = target_rev.document_json.get("metadata") if isinstance(target_rev.document_json.get("metadata"), dict) else {}
        doc_fallback = (
            str(meta.get("geometry_backend") or "").strip().lower() == "trimesh_fallback"
            or (isinstance(meta.get("diagnostics"), dict) and meta["diagnostics"].get("worker_brep_valid") is False)
            or meta.get("worker_brep_valid") is False
        )
        if doc_fallback or detect_trimesh_fallback_components(comps):
            return "preliminary_preview"
        ids_meta = meta.get("ids_validation") if isinstance(meta.get("ids_validation"), dict) else {}
        ids_v2_ok = bool(ids_meta.get("passed")) and str(ids_meta.get("ruleset") or "") == "verified_v2"
        signoffs = (
            db.query(AuditLog)
            .filter(
                AuditLog.project_id == project_id,
                AuditLog.action == "engineering.signoff",
                AuditLog.entity_type == "model_revision",
                AuditLog.entity_id == str(target_rev.id),
            )
            .order_by(AuditLog.id.desc())
            .all()
        )
        has_exact_signoff = any(
            isinstance(r.metadata_json, dict)
            and str(r.metadata_json.get("documentSha256") or "").lower() == doc_sha.lower()
            and str(r.metadata_json.get("status") or "").upper() == "PROFESSIONALLY_APPROVED"
            for r in signoffs
        )
        if has_exact_signoff and ids_v2_ok and is_readiness_at_least(eff_decision.readiness_state, "COMPUTATIONALLY_VERIFIED"):
            return "construction_release"

    if is_readiness_at_least(eff_decision.readiness_state, "COMPUTATIONALLY_VERIFIED"):
        return "computationally_verified_working"
    return "preliminary_preview"


def evaluate_export_readiness(
    db: Session,
    project_id: int,
    *,
    target_studio: StudioLiteral | None = None,
    revision_id: int | None = None,
    require_professional_approval: bool = False,
    allow_preliminary_preview: bool = False,
    confirmed_site_geotech: bool = False,
) -> ExportGateDecision:
    return ExportReadinessGate.evaluate_export_readiness(
        db,
        project_id,
        target_studio=target_studio,
        revision_id=revision_id,
        require_professional_approval=require_professional_approval,
        allow_preliminary_preview=allow_preliminary_preview,
        confirmed_site_geotech=confirmed_site_geotech,
    )
