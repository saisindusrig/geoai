"""Auditable Engineering Code-Check Dossier, Governance & Engineer Sign-Off API routes."""

from __future__ import annotations

import html
import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.project_access import require_project_access
from app.core.disclaimer import DISCLAIMER
from app.core.security import get_current_user
from app.db.models import AuditLog, DesignScenario, ModelRevision, User
from app.db.session import get_db
from app.services.audit import log_audit_event
from app.services.design.code_checks import DesignBasisConfig, run_engineering_code_audit
from app.services.governance import (
    AuditInputItem,
    AuditTrailBuilder,
    CodeCoverageRecord,
    DesignReadinessLiteral,
    DesignReadinessStateMachine,
    GovernanceReport,
    IndependentVerificationResult,
    build_code_coverage_records,
    evaluate_compliance_claim,
    extract_governance_metadata,
    is_readiness_at_least,
    readiness_label,
)
from app.services.private_publication import document_digest

router = APIRouter(prefix="/api/projects/{project_id}", tags=["engineering-audit"])

_FIRST_FLOAT_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_DETAIL_LAYERS = frozenset(
    {
        "footings",
        "pile_caps",
        "piles",
        "raft",
        "base_plates",
        "gusset_plates",
        "bolts_fasteners",
        "shear_studs",
        "stiffeners",
        "rebar",
        "pedestals",
        "grout_pad",
    }
)
_STRUCTURAL_LAYERS = frozenset(
    {"columns", "beams", "girders", "trusses", "steel", "piers", "pier_caps", "walls", "slabs"}
)


class SignOffRequest(BaseModel):
    reviewer_name: str = Field(min_length=2, max_length=120)
    license_id: str = Field(min_length=2, max_length=80)
    design_code: str = Field(default="IS", max_length=32)
    notes: str = Field(default="", max_length=1000)
    confirmed_site_geotech: bool = False
    document_sha256: str | None = Field(default=None, min_length=64, max_length=64)

    @field_validator("reviewer_name", "license_id")
    @classmethod
    def _strip_and_require_non_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped or len(stripped) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return stripped


def _latest_revision_and_context(
    db: Session,
    project_id: int,
    *,
    revision_id: int | None = None,
) -> tuple[ModelRevision, str, dict[str, Any], list[dict[str, Any]], str]:
    query = db.query(ModelRevision).filter(ModelRevision.project_id == project_id)
    if revision_id is not None:
        query = query.filter(ModelRevision.id == revision_id)
    rev = query.order_by(ModelRevision.id.desc()).first()
    if rev is None or not isinstance(rev.document_json, dict):
        raise HTTPException(404, "No saved 3D model revision exists for this project yet.")
    scen = db.get(DesignScenario, rev.design_scenario_id) if rev.design_scenario_id else None
    meta = rev.document_json.get("metadata") or {}
    scen_params = (scen.input_parameters_json if scen else {}) or {}
    spec_meta = meta.get("design_spec") or scen_params.get("design_spec") or {}
    dims_meta = dict(spec_meta.get("dimensions") or {})
    for k_src, k_dst in (
        ("floors", "floors"),
        ("width_m", "width_m"),
        ("depth_m", "depth_m"),
        ("deck_width_m", "width_m"),
        ("pier_spacing_m", "span_length_m"),
        ("clearance_m", "clearance_m"),
        ("height_m", "height_m"),
    ):
        if k_dst not in dims_meta and scen_params.get(k_src) is not None:
            dims_meta[k_dst] = scen_params[k_src]
    archetype = str(
        meta.get("archetype")
        or spec_meta.get("archetype")
        or scen_params.get("archetype")
        or "bridge_i_girder"
    )
    comps = rev.document_json.get("components") or rev.document_json.get("objects") or []
    doc_sha = document_digest(rev)
    return rev, archetype, dims_meta, comps, doc_sha


def _parse_first_float(raw: Any, default: float = 0.0) -> float:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        f = float(raw)
        return f if math.isfinite(f) else default
    if isinstance(raw, str):
        m = _FIRST_FLOAT_RE.search(raw)
        if m:
            f = float(m.group(0))
            return f if math.isfinite(f) else default
    return default


def _latest_signoff_receipt(
    db: Session,
    project_id: int,
    revision_id: int,
    doc_sha: str,
) -> dict[str, Any] | None:
    logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.project_id == project_id,
            AuditLog.action == "engineering.signoff",
            AuditLog.entity_type == "model_revision",
            AuditLog.entity_id == str(revision_id),
        )
        .order_by(AuditLog.id.desc())
        .all()
    )
    for row in logs:
        meta = row.metadata_json
        if isinstance(meta, dict) and str(meta.get("documentSha256") or "").lower() == doc_sha.lower():
            return meta
    return None


def _build_fallback_governance(
    rev: ModelRevision,
    archetype: str,
    dims_meta: dict[str, Any],
    comps: list[dict[str, Any]],
    *,
    cfg: DesignBasisConfig | None = None,
    audit_out: dict[str, Any] | None = None,
) -> GovernanceReport:
    effective_cfg = cfg or DesignBasisConfig()
    computed = audit_out or run_engineering_code_audit(
        comps,
        archetype=archetype,
        dims=dims_meta,
        config=effective_cfg,
    )

    doc = rev.document_json if isinstance(rev.document_json, dict) else {}
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    basis = computed.get("designBasis") or {}
    code_suite = str(basis.get("codeSuite") or effective_cfg.design_code)

    builder = AuditTrailBuilder(solver_version="struvocivil-code-checks-v1")
    for ck in computed.get("checks") or []:
        prov = str(ck.get("provenance") or "ASSUMED").upper()
        if prov == "MEASURED_GEOTECH":
            input_source = "SITE_DATA"
        elif prov == "CODE_COMPUTED":
            input_source = "CODE_TABLE"
        else:
            input_source = "ASSUMED"

        util = float(ck.get("utilization") or 0.0)
        if not math.isfinite(util):
            util = 0.0
        demand_val = _parse_first_float(ck.get("demand"), util)
        cap_val = _parse_first_float(ck.get("capacity"), 1.0)
        if cap_val <= 0.0:
            cap_val = 1.0

        status_raw = str(ck.get("status") or "PASS").upper()
        status = status_raw if status_raw in ("PASS", "WARNING", "FAIL", "BLOCKED", "UNSUPPORTED") else "WARNING"

        builder.add_check(
            check_id=str(ck.get("id") or "check"),
            discipline="GEOTECH" if "geotech" in str(ck.get("id") or "").lower() else "STRUCTURAL",
            title=str(ck.get("check") or "Engineering Check"),
            inputs=[
                AuditInputItem(
                    name=f"{ck.get('id', 'check')}_governing_basis",
                    value=str(basis.get("soilSbcKpa") or effective_cfg.soil_sbc_kpa),
                    unit="kPa",
                    source=input_source,  # type: ignore[arg-type]
                    source_ref=str(ck.get("governingCombo") or "DesignBasis"),
                )
            ],
            formula=str(ck.get("formula") or "demand <= capacity"),
            substitution=str(ck.get("substitution") or f"UR = {util:.3f}"),
            si_units="[N, mm, MPa, kN, kPa, kNm]",
            code_standard=str(effective_cfg.design_code),
            code_edition=code_suite,
            code_clause=str(ck.get("codeClause") or "N/A"),
            demand_value=demand_val,
            capacity_value=cap_val,
            utilization_ratio=util,
            status=status,  # type: ignore[arg-type]
            assumptions=(
                ["Soil bearing capacity marked ASSUMED pending geotechnical report."]
                if input_source == "ASSUMED"
                else []
            ),
            coverage="SUPPORTED",
        )

    has_steel = bool(computed.get("steelFabricationSchedule"))
    if effective_cfg.design_code.upper() == "IS" and has_steel:
        code_coverage = build_code_coverage_records(
            [
                "IS_800_2007",
                "IS_2062_2011",
                "IS_808_1989",
                "SP_6_1_1964",
                "IS_875_PART_1_3_2015",
                "IS_1893_PART_1_2016",
                "IS_456_2000",
            ]
        )
    else:
        code_coverage = [
            CodeCoverageRecord(
                code_id=f"{effective_cfg.design_code.upper()}_AUDIT_SUITE",
                jurisdiction=effective_cfg.design_code.upper(),
                standard=code_suite,
                edition=code_suite,
                amendments=[],
                check_coverage={
                    str(ck.get("id") or f"check_{idx}"): "SUPPORTED"
                    for idx, ck in enumerate(computed.get("checks") or [])
                },
                unsupported_reasons={},
            )
        ]

    claim_allowed, claim_blockers = evaluate_compliance_claim(code_coverage, builder.entries())

    layers = {
        str(c.get("layer") or c.get("category") or c.get("layer_group") or "").lower()
        for c in comps
        if isinstance(c, dict)
    }
    bim_qa = meta.get("bim_qa") if isinstance(meta.get("bim_qa"), dict) else {}
    rebar_audit = computed.get("rebarClearanceAudit") or {}
    steel_audit = computed.get("steelConnectionAudit") or {}

    if "passed" in bim_qa:
        bim_qa_passed = bool(bim_qa.get("passed")) and str(bim_qa.get("release_status") or "").upper() != "BLOCKED"
    else:
        bim_qa_passed = (
            str(rebar_audit.get("release_status") or "").upper() != "BLOCKED"
            and steel_audit.get("passed", True) is not False
            and len(comps) >= 3
        )

    lod_detailed = bool(
        meta.get("lod_detailed")
        or (int(meta.get("lod_level") or 0) >= 350)
        or (bool(layers & _STRUCTURAL_LAYERS) and bool(layers & _DETAIL_LAYERS))
        or (computed.get("barBendingSchedule") is not None and len(comps) >= 4)
    )
    geometry_ref_only = bool(
        meta.get("geometry_reference_only")
        or any(
            isinstance(c, dict)
            and isinstance(c.get("metadata"), dict)
            and c["metadata"].get("provenance_tag") == "GEOMETRY_REFERENCE_ONLY"
            for c in comps
        )
    )
    is_massing = str(meta.get("engineering_status") or "").lower() == "conceptual_unverified"
    has_assumed = (
        str(basis.get("soilSbcProvenance") or "ASSUMED").upper() == "ASSUMED"
        or len(builder.assumed_inputs()) > 0
    )

    solver_summary = computed.get("solverSummary") or {}
    eq_proof = solver_summary.get("equilibriumProof") or {}
    solver_converged = bool(eq_proof.get("verified"))
    max_util = float(computed.get("maxUtilization") or 0.0)

    indep_raw = meta.get("independent_verification")
    indep_ver = (
        IndependentVerificationResult.model_validate(indep_raw)
        if isinstance(indep_raw, dict)
        else None
    )

    readiness_state, readiness_blockers = DesignReadinessStateMachine.evaluate(
        has_geometry=len(comps) > 0,
        is_massing_only=is_massing,
        geometry_reference_only=geometry_ref_only,
        lod_detailed=lod_detailed,
        has_assumed_inputs=has_assumed,
        bim_qa_passed=bim_qa_passed,
        critical_clashes=int(rebar_audit.get("pt_rebar_clashes") or 0),
        floating_parts=int(bim_qa.get("floating_parts") or 0),
        ids_passed=bool(meta.get("ids_passed", False)),
        solver_converged=solver_converged,
        max_utilization=max_util,
        independent_verification=indep_ver,
        compliance_claim_allowed=claim_allowed,
    )

    all_blockers = list(dict.fromkeys(readiness_blockers + claim_blockers))
    return builder.build_report(
        readiness_state=readiness_state,
        readiness_blockers=all_blockers,
        compliance_claim_allowed=claim_allowed,
        compliance_disclaimer=str(computed.get("disclaimer") or DISCLAIMER),
        code_coverage=code_coverage,
        independent_verification=indep_ver,
        dependency_trace=[],
    )


def _resolve_governance_for_revision(
    db: Session,
    project_id: int,
    rev: ModelRevision,
    archetype: str,
    dims_meta: dict[str, Any],
    comps: list[dict[str, Any]],
    doc_sha: str,
    *,
    cfg: DesignBasisConfig | None = None,
    audit_out: dict[str, Any] | None = None,
) -> tuple[GovernanceReport, DesignReadinessLiteral, dict[str, Any] | None]:
    persisted = extract_governance_metadata(rev.document_json)
    gov = persisted or _build_fallback_governance(
        rev,
        archetype,
        dims_meta,
        comps,
        cfg=cfg,
        audit_out=audit_out,
    )
    signoff_receipt = _latest_signoff_receipt(db, project_id, rev.id, doc_sha)
    if signoff_receipt is not None:
        effective_readiness: DesignReadinessLiteral = "PROFESSIONALLY_APPROVED"
    elif gov.readiness_state == "PROFESSIONALLY_APPROVED":
        # Unbacked persisted PROFESSIONALLY_APPROVED without an AuditLog receipt must be capped
        effective_readiness = (
            "COMPUTATIONALLY_VERIFIED"
            if (gov.independent_verification is not None and gov.independent_verification.passed)
            else "DETAILED"
        )
    else:
        effective_readiness = gov.readiness_state
    return gov, effective_readiness, signoff_receipt


def _overlay_governance_dict(
    gov: GovernanceReport,
    effective_readiness: DesignReadinessLiteral,
) -> dict[str, Any]:
    data = gov.model_dump(mode="json")
    data["readiness_state"] = effective_readiness
    return data


def _render_dossier_markdown(dossier: dict[str, Any]) -> str:
    lines = [
        f"# Engineering Governance & Calculation Dossier — {dossier['projectName']}",
        "",
        f"- **Project ID:** {dossier['projectId']}",
        f"- **Revision:** #{dossier['revisionNumber']} (ID {dossier['revisionId']})",
        f"- **Document SHA-256:** `{dossier['documentSha256']}`",
        f"- **Archetype:** `{dossier['archetype']}`",
        f"- **Readiness State:** **{dossier['readinessLabel']}**",
        f"- **Compliance Claim Allowed:** `{dossier['complianceClaimAllowed']}`",
        f"- **Exported At (UTC):** {dossier['exportedAtUtc']}",
        "",
        "## Compliance Disclaimer",
        dossier["complianceDisclaimer"],
        "",
    ]

    if dossier["assumedInputs"]:
        lines.append("## Assumed / Unverified Inputs")
        for item in dossier["assumedInputs"]:
            lines.append(f"- {item}")
        lines.append("")

    if dossier["signOffReceipt"]:
        so = dossier["signOffReceipt"]
        lines.extend(
            [
                "## Licensed Engineer Sign-Off Receipt",
                f"- **Status:** {so.get('status')}",
                f"- **Reviewer:** {so.get('reviewerName')} ({so.get('licenseId')})",
                f"- **Signed At:** {so.get('signedAt')}",
                f"- **Geotech Confirmed:** {so.get('confirmedSiteGeotech')}",
                "",
            ]
        )

    lines.append("## Code Coverage Matrix")
    for cov in dossier["codeCoverage"]:
        lines.append(f"- **{cov['standard']}** ({cov['edition']}): {json.dumps(cov['check_coverage'])}")
    lines.append("")

    lines.append("## Calculation Audit Trail")
    for entry in dossier["auditEntries"]:
        lines.extend(
            [
                f"### {entry['check_id']} — {entry['title']} [{entry['status']}]",
                f"- **Code:** {entry['code_standard']} / {entry['code_edition']} ({entry['code_clause']})",
                f"- **Formula:** `{entry['formula']}`",
                f"- **Substitution:** {entry['substitution']}",
                f"- **Demand / Capacity / UR:** {entry['demand_value']} / {entry['capacity_value']} / {entry['utilization_ratio']:.3f} ({entry['si_units']})",
            ]
        )
        for inp in entry.get("inputs") or []:
            sha_note = f", sha256={inp['source_sha256']}" if inp.get("source_sha256") else ""
            lines.append(
                f"  - Input `{inp['name']}` = {inp['value']} {inp['unit']} (source={inp['source']}{sha_note})"
            )
        lines.append("")

    if dossier["independentVerification"]:
        iv = dossier["independentVerification"]
        lines.extend(
            [
                "## Independent Verification",
                f"- **Verifier:** {iv['verifier_id']} v{iv['verifier_version']}",
                f"- **Passed:** {iv['passed']}",
                f"- **Global Equilibrium Residual:** {iv['global_equilibrium_residual_kn']} kN",
                f"- **Mass Reconciliation Rel Diff:** {iv['mass_reconciliation_rel_diff']}",
                "",
            ]
        )

    return "\n".join(lines)


def _render_dossier_html(dossier: dict[str, Any]) -> str:
    esc = html.escape
    rows = []
    for entry in dossier["auditEntries"]:
        inputs_html = "".join(
            f"<li><code>{esc(str(i['name']))}</code> = {esc(str(i['value']))} {esc(str(i['unit']))} "
            f"[{esc(str(i['source']))}"
            f"{' · sha256=' + esc(str(i['source_sha256'])) if i.get('source_sha256') else ''}]</li>"
            for i in (entry.get("inputs") or [])
        )
        rows.append(
            f"<tr>"
            f"<td>{esc(entry['check_id'])}</td>"
            f"<td>{esc(entry['title'])}</td>"
            f"<td>{esc(entry['code_clause'])}</td>"
            f"<td><code>{esc(entry['formula'])}</code><br/><small>{esc(entry['substitution'])}</small>"
            f"<ul>{inputs_html}</ul></td>"
            f"<td>{entry['utilization_ratio']:.3f}</td>"
            f"<td><strong>{esc(entry['status'])}</strong></td>"
            f"</tr>"
        )
    signoff = dossier.get("signOffReceipt")
    signoff_html = (
        f"<p><strong>Sign-Off:</strong> {esc(str(signoff.get('status')))} by "
        f"{esc(str(signoff.get('reviewerName')))} ({esc(str(signoff.get('licenseId')))} ) at "
        f"{esc(str(signoff.get('signedAt')))}</p>"
        if signoff
        else "<p><strong>Sign-Off:</strong> Pending Licensed PE/SE Review</p>"
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/>"
        f"<title>Engineering Dossier — {esc(str(dossier['projectName']))}</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:2rem;color:#111}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left;vertical-align:top}</style>"
        "</head><body>"
        f"<h1>Engineering Governance Dossier — {esc(str(dossier['projectName']))}</h1>"
        f"<p><strong>Revision:</strong> #{dossier['revisionNumber']} (ID {dossier['revisionId']}) · "
        f"<strong>Document SHA-256:</strong> <code>{esc(str(dossier['documentSha256']))}</code></p>"
        f"<p><strong>Readiness:</strong> {esc(str(dossier['readinessLabel']))} · "
        f"<strong>Compliance Claim Allowed:</strong> {esc(str(dossier['complianceClaimAllowed']))}</p>"
        f"{signoff_html}"
        f"<p>{esc(str(dossier['complianceDisclaimer']))}</p>"
        "<table><thead><tr><th>Check ID</th><th>Title</th><th>Clause</th><th>Formula & Inputs</th><th>UR</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        "</body></html>"
    )


@router.post("/engineering-audit")
def run_project_engineering_audit(
    project_id: int,
    config: DesignBasisConfig | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Run coupled 3D direct stiffness analysis + multi-code auditable checks + governance report."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="editor")
    rev, archetype, dims_meta, comps, doc_sha = _latest_revision_and_context(db, project_id)
    cfg = config or DesignBasisConfig()
    audit_out = run_engineering_code_audit(comps, archetype=archetype, dims=dims_meta, config=cfg)

    gov, effective_readiness, signoff_receipt = _resolve_governance_for_revision(
        db,
        project.id,
        rev,
        archetype,
        dims_meta,
        comps,
        doc_sha,
        cfg=cfg,
        audit_out=audit_out,
    )

    return {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        "readinessState": effective_readiness,
        "signOffReceipt": signoff_receipt,
        "governance": _overlay_governance_dict(gov, effective_readiness),
        **audit_out,
    }


@router.get("/engineering-audit")
def get_project_engineering_audit(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return persisted or deterministic read-only GovernanceReport overlaid with AuditLog sign-off."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    rev, archetype, dims_meta, comps, doc_sha = _latest_revision_and_context(db, project_id)

    gov, effective_readiness, signoff_receipt = _resolve_governance_for_revision(
        db,
        project.id,
        rev,
        archetype,
        dims_meta,
        comps,
        doc_sha,
    )

    return {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        "readinessState": effective_readiness,
        "readinessLabel": readiness_label(effective_readiness),
        "signOffReceipt": signoff_receipt,
        "governance": _overlay_governance_dict(gov, effective_readiness),
    }


@router.get("/dossier-export")
def export_engineering_dossier(
    project_id: int,
    format: Literal["json", "markdown", "md", "html"] = Query(default="json"),
    revision_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Export complete JSON/Markdown/HTML engineering calculation & governance dossier."""
    project, _, _ = require_project_access(db, project_id, user.id, min_role="viewer")
    rev, archetype, dims_meta, comps, doc_sha = _latest_revision_and_context(
        db,
        project_id,
        revision_id=revision_id,
    )

    gov, effective_readiness, signoff_receipt = _resolve_governance_for_revision(
        db,
        project.id,
        rev,
        archetype,
        dims_meta,
        comps,
        doc_sha,
    )
    gov_dict = _overlay_governance_dict(gov, effective_readiness)

    dossier: dict[str, Any] = {
        "projectId": project.id,
        "projectName": project.name,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        "exportedAtUtc": datetime.now(timezone.utc).isoformat(),
        "readinessState": effective_readiness,
        "readinessLabel": readiness_label(effective_readiness),
        "complianceClaimAllowed": gov.compliance_claim_allowed,
        "complianceDisclaimer": gov.compliance_disclaimer,
        "assumedInputs": list(gov.assumed_inputs),
        "codeCoverage": gov_dict["code_coverage"],
        "auditEntries": gov_dict["audit_entries"],
        "independentVerification": gov_dict["independent_verification"],
        "dependencyTrace": gov_dict["dependency_trace"],
        "signOffReceipt": signoff_receipt,
        "governance": gov_dict,
    }

    if format in ("markdown", "md"):
        md_body = _render_dossier_markdown(dossier)
        return Response(
            content=md_body,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="project_{project.id}_rev_{rev.revision_number}_dossier.md"',
                "X-Struvo-Document-SHA256": doc_sha,
            },
        )
    if format == "html":
        html_body = _render_dossier_html(dossier)
        return Response(
            content=html_body,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="project_{project.id}_rev_{rev.revision_number}_dossier.html"',
                "X-Struvo-Document-SHA256": doc_sha,
            },
        )
    return dossier


@router.post("/engineering-signoff")
def record_engineering_signoff(
    project_id: int,
    payload: SignOffRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Record an auditable PE/Engineer Review Sign-Off bound to the exact model revision SHA-256."""
    project, role, _ = require_project_access(db, project_id, user.id, min_role="reviewer")
    if role not in ("reviewer", "owner"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": "Only a project reviewer or owner may record a licensed engineering sign-off.",
                "required_role": "reviewer",
                "actual_role": role,
            },
        )
    rev, archetype, dims_meta, comps, doc_sha = _latest_revision_and_context(db, project_id)

    if payload.document_sha256 is not None and payload.document_sha256.lower() != doc_sha.lower():
        raise HTTPException(
            409,
            "Provided document_sha256 does not match the latest saved model revision digest.",
        )

    if payload.confirmed_site_geotech is not True:
        raise HTTPException(
            422,
            "Site geotechnical SBC and soil parameters must be confirmed (confirmed_site_geotech=True) before engineer sign-off.",
        )

    meta = rev.document_json.get("metadata") or {}
    bim_qa = meta.get("bim_qa") if isinstance(meta.get("bim_qa"), dict) else {}
    if str(bim_qa.get("release_status") or "").upper() == "BLOCKED" or str(meta.get("readiness_state") or "").upper() == "BLOCKED":
        raise HTTPException(
            422,
            "Model revision is BLOCKED by BIM QA or readiness checks and cannot be professionally approved.",
        )

    persisted_gov = extract_governance_metadata(rev.document_json)
    if persisted_gov is not None:
        gov = persisted_gov
    else:
        # Legacy revision without persisted governance: engineer confirmed geotech on this request
        legacy_cfg = DesignBasisConfig(
            design_code=payload.design_code.upper() if payload.design_code.upper() in ("IS", "US", "EUROCODE") else "IS",  # type: ignore[arg-type]
            soil_sbc_provenance="MEASURED_GEOTECH",
        )
        gov = _build_fallback_governance(rev, archetype, dims_meta, comps, cfg=legacy_cfg)

    from app.db.models import StudioWorkingModel
    from app.services.governance.export_readiness_gate import ExportReadinessGate

    has_studio_models = (
        db.query(StudioWorkingModel.id)
        .filter(StudioWorkingModel.project_id == project.id)
        .first()
        is not None
    )
    gate_decision = ExportReadinessGate.evaluate_export_readiness(
        db,
        project.id,
        revision_id=rev.id,
        require_professional_approval=has_studio_models,
        confirmed_site_geotech=bool(payload.confirmed_site_geotech),
    )
    if not gate_decision.eligible:
        only_empty_legacy = (
            not has_studio_models
            and len(gate_decision.blockers) == 1
            and gate_decision.blockers[0].code == "NO_FEDERATED_MODEL"
        )
        if not only_empty_legacy:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "EXPORT_BLOCKED_BY_QUALITY_GATE",
                    "message": "Professional engineering sign-off is blocked by unresolved quality, clash, or revalidation blockers.",
                    "blockers": [b.model_dump(mode="json") for b in gate_decision.blockers],
                    "readiness_state": gate_decision.readiness_state,
                    "blocking_clash_count": gate_decision.blocking_clash_count,
                    "stale_or_failed_studios": list(gate_decision.stale_or_failed_studios),
                },
            )

    if any(entry.status == "BLOCKED" for entry in gov.audit_entries):
        raise HTTPException(
            422,
            "One or more engineering checks are BLOCKED; resolve all blockers before professional sign-off.",
        )

    effective_readiness = (
        gate_decision.readiness_state
        if (has_studio_models and is_readiness_at_least(gate_decision.readiness_state, gov.readiness_state))
        else gov.readiness_state
    )
    if not is_readiness_at_least(effective_readiness, "DETAILED"):
        raise HTTPException(
            422,
            f"Model readiness '{effective_readiness}' is below DETAILED and cannot be professionally approved.",
        )

    signed_at = datetime.now(timezone.utc).isoformat()
    receipt = {
        "projectId": project.id,
        "revisionId": rev.id,
        "revisionNumber": rev.revision_number,
        "documentSha256": doc_sha,
        "archetype": archetype,
        "reviewerName": payload.reviewer_name,
        "licenseId": payload.license_id,
        "designCode": payload.design_code,
        "confirmedSiteGeotech": payload.confirmed_site_geotech,
        "notes": payload.notes,
        "signedAt": signed_at,
        "status": "PROFESSIONALLY_APPROVED",
        "readinessState": "PROFESSIONALLY_APPROVED",
        "previousReadinessState": gov.readiness_state,
    }
    log_audit_event(
        db,
        user_id=user.id,
        action="engineering.signoff",
        entity_type="model_revision",
        entity_id=str(rev.id),
        project_id=project.id,
        metadata=receipt,
    )
    return receipt
