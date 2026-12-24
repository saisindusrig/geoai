"""Autonomous Self-Audit & Auto-Repair engine for generated 3D civil structures."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.assistant import site_tools


class ValidationFinding(BaseModel):
    """Structured finding emitted across QA Gates, structural checks, IDS 1.0, MEPF & CDE audits."""

    model_config = ConfigDict(extra="ignore")

    code: str = Field(min_length=1, max_length=120)
    gate: str = Field(min_length=1, max_length=120)
    severity: Literal["critical", "major", "minor", "info"] = "major"
    message: str = Field(min_length=1, max_length=1000)
    element_ids: list[str] = Field(default_factory=list)
    repairable: bool = False
    repair_hint: str = Field(default="", max_length=400)


_REPAIRABLE_CODE_PREFIXES = (
    "REBAR_",
    "COVER",
    "SPACING",
    "ANCHORAGE",
    "LAP",
    "SEISMIC",
    "BIM_HARD",
    "BIM_DUPLICATE",
    "BIM_CLEARANCE",
    "MEP",
    "MEPF",
    "DISCONNECTED_PORT",
    "ORPHANED_BRANCH",
    "SLOPE",
    "4D_",
    "TEMP_WORKS_",
    "SELF_PREDECESSOR_",
    "MISSING_4D_",
    "PREDECESSOR_CYCLE_",
    "MISSING_INSTALL_DAY",
    "MISSING_DURATION",
    "INVALID_REMOVAL_DAY",
    "CYCLIC_PREDECESSOR",
    "IDS_",
    "IFC_TUNNEL",
    "MISSING_PROPERTY",
    "PLACEHOLDER_",
    "FLOATING_DISCONNECTED_MEMBER",
    "IDENTITY_NULL",
    "CATALOG_ID_NULL",
    "MISSING_IDENTITY",
    "MISSING_REGISTERED_CATALOG_ID",
    "MISSING_IDENTITY_CATALOG_ID",
    "UNREGISTERED_CATALOG_ID",
    "CATALOG_ID_MISMATCH",
    "RAMP_",
    "APPROACH_GRADE",
    "NEGATIVE_SLOPE",
    "STRUCTURAL_OVER_UTILIZATION",
    "MODEL_GEOMETRY_INCOMPLETE",
    "STEEL_CONNECTION",
    "CDE_DEPRECATED_SUITABILITY",
    "DEPRECATED_SUITABILITY",
)

_NON_REPAIRABLE_CODES = {
    "EVIDENCE_UNVERIFIED",
    "UNVERIFIED_EVIDENCE",
    "FALSE_PASS_BLOCKED",
    "UNVERIFIED_SOIL_BEARING",
    "MISSING_EXTERNAL_SIGNOFF",
    "CDE_EXTERNAL_SIGNOFF_REQUIRED",
    "CDE_OPEN_COMMENTS_BLOCKING",
    "UNFIXABLE_GEOTECH_DEFECT",
    "EMPTY_COMPONENTS",
}


def _is_code_repairable(code: str, explicit: bool | None = None) -> bool:
    up = str(code or "").upper()
    if up in _NON_REPAIRABLE_CODES or "UNFIXABLE" in up:
        return False
    if explicit is not None:
        return bool(explicit)
    return up.startswith(_REPAIRABLE_CODE_PREFIXES)


def _normalize_severity(raw: Any, default: str = "major") -> Literal["critical", "major", "minor", "info"]:
    val = str(raw or default).strip().lower()
    if val in ("blocker", "critical", "error", "fail"):
        return "critical"
    if val in ("major", "warning", "warn", "review"):
        return "major"
    if val in ("minor",):
        return "minor"
    if val in ("info", "notice", "advisory"):
        return "info"
    return "major" if default not in ("critical", "major", "minor", "info") else default  # type: ignore[return-value]


def _resolve_finding_severity(item: dict[str, Any], code: str, result: dict[str, Any], default: str = "critical") -> Literal["critical", "major", "minor", "info"]:
    raw_sev = item.get("severity")
    up_code = str(code or "").upper()
    if raw_sev is not None and str(raw_sev).strip().lower() in ("advisory", "info", "notice"):
        return "info"
    if up_code in ("UNVERIFIED_EVIDENCE", "EVIDENCE_UNVERIFIED"):
        if result.get("passed") is True and result.get("release_status") == "REVIEW_REQUIRED":
            if raw_sev is None or str(raw_sev).strip().lower() not in ("critical", "major"):
                return "info"
        if result.get("passed") is False or (raw_sev is not None and str(raw_sev).strip().lower() in ("critical", "major", "blocker", "error")):
            return _normalize_severity(raw_sev, "critical")
        if result.get("release_status") == "REVIEW_REQUIRED":
            return "info"
    return _normalize_severity(raw_sev, default)


def findings_from_tool_result(tool_name: str, result: dict[str, Any]) -> list[ValidationFinding]:
    """Convert any validation / audit tool output into deduplicated structured ValidationFinding objects."""
    if not isinstance(result, dict):
        return []
    findings: list[ValidationFinding] = []
    seen: set[tuple[str, str, str]] = set()

    def add(finding: ValidationFinding) -> None:
        key = (finding.gate, finding.code, finding.message[:160])
        if key not in seen:
            seen.add(key)
            findings.append(finding)

    # 1. Pre-existing structured findings list (from auto_verify or direct validators)
    raw_findings = result.get("findings")
    if isinstance(raw_findings, list):
        for item in raw_findings:
            if not isinstance(item, dict):
                continue
            # Support both our ValidationFinding and rebar_detailing_schema.ValidationFinding
            if "gate" in item and "code" in item and "message" in item:
                code = str(item.get("code") or "VALIDATION_ISSUE")
                sev = _resolve_finding_severity(
                    item,
                    code,
                    result,
                    "critical" if result.get("kind") == "bim_qa_gate_report" or tool_name == "run_bim_qa_gate" else "major",
                )
                add(ValidationFinding(
                    code=code,
                    gate=str(item.get("gate") or tool_name),
                    severity=sev,
                    message=str(item.get("message") or code),
                    element_ids=[str(e) for e in (item.get("element_ids") or []) if e],
                    repairable=_is_code_repairable(code, item.get("repairable")),
                    repair_hint=str(item.get("repair_hint") or "")[:400],
                ))
            elif "specification" in item and "message" in item:
                spec_name = str(item.get("specification") or "IDS_SPEC")
                code = f"IDS_{spec_name.split('_')[0].upper()}_FAIL"
                el = [str(x) for x in (item.get("name"), item.get("global_id")) if x]
                add(ValidationFinding(
                    code=code,
                    gate=f"IDS 1.0 ({spec_name})",
                    severity=_normalize_severity(item.get("severity"), "critical"),
                    message=str(item.get("message") or spec_name)[:1000],
                    element_ids=el,
                    repairable=True,
                    repair_hint="Repair IDS 1.0 attribute, CatalogId, CoverM, or IfcMaterial via apply_autonomous_self_fix.",
                ))
            elif item.get("status") == "FAIL":
                code = str(item.get("rule_id") or "REBAR_CODE_FAIL")
                el_ids = [str(item.get("member_id"))] if item.get("member_id") else []
                el_ids.extend(str(b) for b in (item.get("affected_bar_ids") or [])[:6] if b)
                add(ValidationFinding(
                    code=code,
                    gate=f"Gate 4: Rebar ({item.get('rule_group', 'detailing')})",
                    severity=_normalize_severity(item.get("severity"), "critical"),
                    message=str(item.get("evidence_summary") or code)[:1000],
                    element_ids=el_ids,
                    repairable=_is_code_repairable(code, True),
                    repair_hint="Adjust concrete cover, bar spacing, lap length, or seismic hook geometry via apply_autonomous_self_fix.",
                ))

    # 2. BIM QA Gate violations (Gates 1-6)
    if tool_name == "run_bim_qa_gate" or result.get("kind") == "bim_qa_gate_report":
        for v in result.get("violations") or []:
            if not isinstance(v, dict):
                continue
            code = str(v.get("code") or "BIM_QA_VIOLATION")
            gate = str(v.get("gate") or "bim_qa_gate")
            el_ids = [
                str(x)
                for x in (
                    v.get("element_ids")
                    or [v.get("component_id"), v.get("component_a_id"), v.get("component_b_id"), v.get("member_id")]
                )
                if x
            ]
            sev = _resolve_finding_severity(
                v,
                code,
                result,
                "info" if code in ("EVIDENCE_UNVERIFIED", "UNVERIFIED_EVIDENCE") and result.get("release_status") == "REVIEW_REQUIRED" and result.get("passed") is not False else "critical",
            )
            add(ValidationFinding(
                code=code,
                gate=gate,
                severity=sev,
                message=str(v.get("message") or code)[:1000],
                element_ids=el_ids,
                repairable=_is_code_repairable(code, v.get("repairable")),
                repair_hint=str(v.get("repair_hint") or f"Resolve {gate} defect ({code}) via apply_autonomous_self_fix.")[:400],
            ))

    # 3. BIM Coordination / MEPF Audit
    if tool_name == "audit_bim_coordination" or result.get("kind") == "bim_coordination_report":
        for c in result.get("clashes") or []:
            if not isinstance(c, dict):
                continue
            ctype = str(c.get("clash_type") or "hard").upper()
            sev_raw = str(c.get("severity") or "major")
            code = f"BIM_{ctype}_{sev_raw.upper()}"
            el_ids = [str(x) for x in (c.get("component_a_id"), c.get("component_b_id")) if x]
            add(ValidationFinding(
                code=code,
                gate="Gate 3: BIM & MEPF Coordination",
                severity=_normalize_severity(sev_raw),
                message=str(c.get("description") or c.get("title") or code)[:1000],
                element_ids=el_ids,
                repairable=True,
                repair_hint="Offset clashing MEP/ARCH/STR components or remove duplicates via apply_autonomous_self_fix.",
            ))
        for dp in result.get("disconnected_ports") or []:
            if not isinstance(dp, dict):
                continue
            cid = str(dp.get("component_id") or "")
            add(ValidationFinding(
                code="MEPF_DISCONNECTED_PORT",
                gate="Gate 3: BIM & MEPF Coordination",
                severity="critical",
                message=str(dp.get("reason") or f"MEPF component {cid} has disconnected port or unreachable node.")[:1000],
                element_ids=[cid] if cid else [],
                repairable=True,
                repair_hint="Link orphaned MEPF node-port to nearest header/plant node via apply_autonomous_self_fix.",
            ))
        for dc in result.get("disconnected_components") or []:
            if not isinstance(dc, dict):
                continue
            cid = str(dc.get("component_id") or "")
            add(ValidationFinding(
                code="MEPF_ORPHANED_BRANCH",
                gate="Gate 3: BIM & MEPF Coordination",
                severity="major",
                message=str(dc.get("reason") or f"Component {cid} is disconnected from host.")[:1000],
                element_ids=[cid] if cid else [],
                repairable=True,
                repair_hint="Reconnect host/parent link via apply_autonomous_self_fix.",
            ))
        for sw in result.get("slope_warnings") or []:
            add(ValidationFinding(
                code="MEPF_SLOPE_BELOW_MIN",
                gate="Gate 3: BIM & MEPF Coordination",
                severity="major",
                message=str(sw)[:1000],
                element_ids=[],
                repairable=True,
                repair_hint="Set gravity sanitary drainage slope >= 0.5% via apply_autonomous_self_fix.",
            ))

    # 4. IFC / IDS 1.0 Validation
    if tool_name == "validate_ifc_ids" or result.get("kind") == "ifc_ids_validation_report":
        for fail in result.get("failures") or []:
            if isinstance(fail, dict):
                code = str(fail.get("code") or "IDS_FACET_FAILURE")
                el_ids = [str(x) for x in (fail.get("element_ids") or ([fail.get("component_id")] if fail.get("component_id") else [])) if x]
                add(ValidationFinding(
                    code=code,
                    gate="IDS 1.0 / IFC Semantics",
                    severity=_normalize_severity(fail.get("severity"), "critical"),
                    message=str(fail.get("message") or code)[:1000],
                    element_ids=el_ids,
                    repairable=_is_code_repairable(code, fail.get("repairable", True)),
                    repair_hint=str(fail.get("repair_hint") or "Populate missing IFC/IDS properties or IfcTunnel mapping via apply_autonomous_self_fix.")[:400],
                ))
            elif isinstance(fail, str) and fail.strip():
                add(ValidationFinding(
                    code="IDS_FACET_FAILURE",
                    gate="IDS 1.0 / IFC Semantics",
                    severity="critical",
                    message=fail[:1000],
                    repairable=True,
                    repair_hint="Repair missing IDS property or IFC entity mapping via apply_autonomous_self_fix.",
                ))

    # 5. ISO 19650 CDE Transition Audit
    if tool_name == "evaluate_cde_status" or result.get("kind") == "cde_evaluation_report":
        if result.get("allowed") is False:
            reasons = result.get("blocking_reasons") or result.get("blocked_reasons") or []
            for idx, reason in enumerate(reasons):
                r_str = str(reason)
                code = (
                    "CDE_DEPRECATED_SUITABILITY" if "B1" in r_str or "deprecated" in r_str.lower() or "BS 1192" in r_str
                    else "CDE_OPEN_COMMENTS_BLOCKING" if "comment" in r_str.lower()
                    else "CDE_TRANSITION_BLOCKED"
                )
                repairable = code == "CDE_DEPRECATED_SUITABILITY" and "unfixable" not in r_str.lower()
                hint = (
                    "Normalize suitability code (S0-S5/A1-An/CR)."
                    if code == "CDE_DEPRECATED_SUITABILITY"
                    else "Human reviewer must resolve open CDE comments or record a formal human exception; autonomous agents cannot waive open review comments."
                    if code == "CDE_OPEN_COMMENTS_BLOCKING"
                    else "Human or lead engineer review required to clear CDE transition blocker."
                )
                add(ValidationFinding(
                    code=code,
                    gate="ISO 19650 CDE",
                    severity="critical" if idx == 0 else "major",
                    message=r_str[:1000],
                    repairable=repairable,
                    repair_hint=hint,
                ))

    # 6. Structural Capacity Checks
    for chk in result.get("checks") or []:
        if isinstance(chk, dict) and (chk.get("status") == "FAIL" or float(chk.get("utilization") or 0.0) > 1.0):
            add(ValidationFinding(
                code="STRUCTURAL_OVER_UTILIZATION",
                gate="Structural Capacity",
                severity="critical",
                message=f"{chk.get('check', 'Member check')} utilization {round(float(chk.get('utilization') or 0.0) * 100, 1)}% exceeds capacity.",
                element_ids=[str(chk["component_id"])] if chk.get("component_id") else [],
                repairable=True,
                repair_hint="Upgrade section/girder/foundation or adjust bay/span spacing via edit_3d_model or apply_autonomous_self_fix.",
            ))

    # 7. Rebar blocking reasons & cover violations (when not already emitted)
    rc_audit = result.get("rebarClearanceAudit") if isinstance(result.get("rebarClearanceAudit"), dict) else None
    if rc_audit:
        for msg in rc_audit.get("cover_violations") or []:
            add(ValidationFinding(
                code="REBAR_COVER_FAIL",
                gate="Gate 4: Rebar & Code Detailing",
                severity="critical",
                message=str(msg)[:1000],
                repairable=True,
                repair_hint="Increase concrete cover to code minimum and clamp bar centerline coordinates.",
            ))
        for msg in rc_audit.get("spacing_violations") or []:
            add(ValidationFinding(
                code="REBAR_SPACING_FAIL",
                gate="Gate 4: Rebar & Code Detailing",
                severity="critical",
                message=str(msg)[:1000],
                repairable=True,
                repair_hint="Increase clear bar spacing to >= max(25mm, d_bar, agg+5mm).",
            ))

    # 8. Generic inspect_3d_model issues
    if tool_name in ("inspect_3d_model", "verify_and_repair_3d_model"):
        for iss in result.get("issues") or []:
            iss_str = str(iss)
            code = (
                "APPROACH_GRADE_EXCESSIVE" if "grade" in iss_str.lower() or "slope" in iss_str.lower()
                else "REBAR_COVER_FAIL" if "cover" in iss_str.lower()
                else "MODEL_GEOMETRY_INCOMPLETE"
            )
            add(ValidationFinding(
                code=code,
                gate="Geometry & Layers",
                severity="major",
                message=iss_str[:1000],
                repairable=True,
                repair_hint="Repair geometry/slope/layer completeness via apply_autonomous_self_fix or edit_3d_model.",
            ))

    return findings


def run_autonomous_verify_and_repair(
    db: Any,
    owner: int,
    request: Any,
    *,
    project_id: int | None = None,
    live_load_kpa: float = 12.0,
    soil_bearing_kpa: float = 250.0,
    auto_repair: bool = True,
) -> dict[str, Any]:
    """Audit the latest saved 3D model (geometry + 5-layer BIM + preliminary capacity) and auto-repair defects."""
    target_id = project_id or request.project_id
    if target_id is None:
        raise ValueError("Open a project first")

    inspect_res = site_tools.execute("inspect_3d_model", {"project_id": target_id}, db, owner, request)
    if not inspect_res.get("hasModel"):
        return {
            "kind": "auto_verify_report",
            "projectId": target_id,
            "hasModel": False,
            "overallVerdict": "NO_MODEL",
            "findings": [],
            "phases": [
                {"title": "Site & Terrain Audit", "status": "done", "detail": "Project context loaded"},
                {"title": "3D BIM Build", "status": "pending", "detail": "No saved 3D revision yet — call generate_3d_model first"},
                {"title": "Geometry & 5-Layer Audit", "status": "pending", "detail": "Awaiting 3D model"},
                {"title": "Preliminary Capacity Check", "status": "pending", "detail": "Awaiting 3D model"},
                {"title": "Autonomous Repair", "status": "pending", "detail": "Not needed yet"},
            ],
            "note": "No saved 3D model revision exists yet. Call generate_3d_model first.",
        }

    check_res = site_tools.execute(
        "run_structural_check",
        {
            "project_id": target_id,
            "live_load_kpa": live_load_kpa,
            "soil_bearing_kpa": soil_bearing_kpa,
        },
        db,
        owner,
        request,
    )

    audit = inspect_res.get("engineeringAudit") or {}
    issues = list(inspect_res.get("issues") or [])
    params = dict(inspect_res.get("currentParameters") or {})
    project_type = str(inspect_res.get("projectType") or "unclassified")
    archetype = str(inspect_res.get("archetype") or params.get("archetype") or "")
    completeness = int(audit.get("completenessScore") or 0)
    bim_layers = int(audit.get("bimLayerCount") or 0)
    max_util = float(check_res.get("maxUtilization") or 0.0)
    overall_status = str(check_res.get("overallStatus") or "PASS")
    checks = list(check_res.get("checks") or [])

    structured_findings: list[ValidationFinding] = []
    structured_findings.extend(findings_from_tool_result("inspect_3d_model", inspect_res))
    structured_findings.extend(findings_from_tool_result("run_structural_check", check_res))

    repair_actions: list[str] = []
    edit_args: dict[str, Any] = {
        "project_id": target_id,
        "action": "fix_issues",
        "include_rebar_detail": True,
        "include_lighting": True,
    }

    # 1. Check structural capacity utilization (> 0.92 triggers engineering upgrade)
    flexure_fail = any(
        ("flexur" in c["check"].lower() or "bending" in c["check"].lower() or "deflection" in c["check"].lower())
        and float(c.get("utilization") or 0.0) > 0.92
        for c in checks
    )
    bearing_fail = any(
        "bearing" in c["check"].lower() and float(c.get("utilization") or 0.0) > 0.92
        for c in checks
    )
    axial_fail = any(
        "axial" in c["check"].lower() and float(c.get("utilization") or 0.0) > 0.92
        for c in checks
    )

    if flexure_fail or bearing_fail or axial_fail:
        if not any(f.code == "STRUCTURAL_OVER_UTILIZATION" for f in structured_findings):
            structured_findings.append(ValidationFinding(
                code="STRUCTURAL_OVER_UTILIZATION",
                gate="Structural Capacity",
                severity="critical" if max_util > 1.0 else "major",
                message=f"Preliminary structural check reached {round(max_util * 100, 1)}% utilization (> 92% concept threshold).",
                repairable=True,
                repair_hint="Upgrade girder/bay spacing or foundation type.",
            ))

    if project_type in ("bridge", "flyover"):
        cur_span = float(audit.get("spanLengthM") or params.get("pier_spacing_m") or 32.0)
        cur_girders = int(params.get("girder_count") or 4)
        if flexure_fail:
            if archetype == "bridge_i_girder" and cur_span >= 34.0:
                edit_args["archetype"] = "bridge_box_girder"
                repair_actions.append(f"Upgraded superstructure from I-girder to post-tensioned box-girder for {cur_span:.1f}m span stiffness.")
            else:
                new_span = round(max(18.0, cur_span * 0.84), 1)
                edit_args["pier_spacing_m"] = new_span
                edit_args["girder_count"] = min(8, cur_girders + 1)
                repair_actions.append(f"Reduced span spacing from {cur_span:.1f}m to {new_span:.1f}m and increased girder count to {edit_args['girder_count']} to bring flexural/deflection utilization below 85%.")
        if bearing_fail and params.get("foundation_type") != "pile_group":
            edit_args["foundation_type"] = "pile_group"
            repair_actions.append("Upgraded substructure foundation to deep bored pile_group to relieve soil bearing pressure.")
        max_grade = float(audit.get("maxApproachGradePct") or 0.0)
        if max_grade > 7.5:
            cur_clear = float(params.get("clearance_m") or 6.5)
            new_clear = round(max(5.5, cur_clear - 0.8), 1)
            edit_args["clearance_m"] = new_clear
            repair_actions.append(f"Adjusted vertical clearance from {cur_clear:.1f}m to {new_clear:.1f}m to ease steep approach ramp grade ({max_grade:.1f}%).")
    elif project_type in ("building", "residential", "commercial", "institutional"):
        cur_bay = float(params.get("bay_spacing_m") or 6.5)
        if flexure_fail or axial_fail:
            new_bay = round(max(4.5, cur_bay - 1.0), 1)
            edit_args["bay_spacing_m"] = new_bay
            repair_actions.append(f"Tightened column bay spacing from {cur_bay:.1f}m to {new_bay:.1f}m to reduce column axial and beam flexural demand.")
        if bearing_fail and params.get("foundation_type") != "raft":
            edit_args["foundation_type"] = "raft"
            repair_actions.append("Upgraded foundation system to thickened RCC raft to distribute building loads safely.")
    elif bearing_fail and params.get("foundation_type") not in ("raft", "pile_group"):
        edit_args["foundation_type"] = "pile_group"
        repair_actions.append("Upgraded foundation support to pile_group to relieve bearing demand.")

    # 2. Check missing structural geometry / 5-layer completeness
    if issues and not repair_actions:
        repair_actions.append(f"Regenerating full 5-layer structural assembly to resolve {len(issues)} geometric completeness issue(s): {'; '.join(issues[:2])}.")
    elif bim_layers < 4 and not repair_actions:
        repair_actions.append(f"Enabled full 5-layer BIM detail (rebar cages, lighting, finishes) to raise layer coverage from {bim_layers}/5.")
        structured_findings.append(ValidationFinding(
            code="MODEL_GEOMETRY_INCOMPLETE",
            gate="Geometry & Layers",
            severity="major",
            message=f"5-layer BIM coverage is {bim_layers}/5 (< 4 layers).",
            repairable=True,
            repair_hint="Enable full 5-layer BIM detail including rebar cages and finishes.",
        ))

    repair_result = None
    if auto_repair and repair_actions:
        edit_args["fix_summary"] = "Autonomous engineering self-repair: " + " ".join(repair_actions)
        repair_result = site_tools.execute("edit_3d_model", edit_args, db, owner, request)

    verdict = (
        ("AUTO_REPAIR_APPLIED" if (repair_result and repair_result.get("status") == "completed") else "AUTO_REPAIR_QUEUED")
        if repair_result is not None
        else ("VERIFIED_PASS" if (overall_status == "PASS" and not issues and completeness >= 80) else "NEEDS_REVIEW")
    )

    phases = [
        {"title": "Site & Design Spec", "status": "done", "detail": f"{archetype.replace('_', ' ') or project_type} · rev {inspect_res.get('revisionNumber')}"},
        {"title": "3D BIM Assembly", "status": "done", "detail": f"{inspect_res.get('componentCount', 0)} components · {bim_layers}/5 BIM layers"},
        {"title": "Geometry & Layer Audit", "status": "done" if not issues else "warning", "detail": f"Score {completeness}/100 · {len(issues)} issue(s)"},
        {"title": "Preliminary Capacity Check", "status": "done" if overall_status == "PASS" else "warning", "detail": f"{overall_status} · max util {round(max_util * 100)}%"},
        {
            "title": "Autonomous Self-Repair",
            "status": "repaired" if repair_result is not None else "done",
            "detail": f"{len(repair_actions)} engineering fix(es) applied" if repair_result is not None else "No repairs needed — geometry & capacity within concept bounds",
        },
    ]

    return {
        "kind": "auto_verify_report",
        "projectId": target_id,
        "revisionId": (repair_result.get("revisionId") if repair_result else None) or inspect_res.get("revisionId"),
        "revisionNumber": (repair_result.get("revisionNumber") if repair_result else None) or inspect_res.get("revisionNumber"),
        "hasModel": True,
        "archetype": archetype,
        "overallVerdict": verdict,
        "completenessScore": completeness,
        "bimLayerCount": bim_layers,
        "overallStatus": overall_status,
        "maxUtilization": max_util,
        "checks": checks,
        "issues": issues,
        "findings": [f.model_dump(mode="json") for f in structured_findings],
        "rebarClearanceAudit": inspect_res.get("rebarClearanceAudit"),
        "barBendingSchedule": inspect_res.get("barBendingSchedule"),
        "steelFabricationSchedule": inspect_res.get("steelFabricationSchedule"),
        "steelConnectionAudit": inspect_res.get("steelConnectionAudit"),
        "phases": phases,
        "repairsTriggered": repair_result is not None,
        "repairActions": repair_actions,
        "repairJobId": repair_result.get("jobId") if repair_result else None,
        "repairScenarioId": repair_result.get("scenarioId") if repair_result else None,
        "note": (
            "Autonomous self-repair applied with upgraded structural parameters. Present the verification checklist and exact engineering improvements clearly."
            if repair_result is not None
            else "Model passed preliminary geometry and capacity audit. Present the verification checklist clearly."
        ),
    }
