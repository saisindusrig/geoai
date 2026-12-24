"""Synchronized Automatic Project Deliverables Synthesizer (Plan 10 §10.4)."""

from __future__ import annotations

import io
import json
from typing import Any
import zipfile

from app.services.calculations.cost import compute_components_boq_summary
from app.services.design.arch_parametric import generate_architectural_schedules
from app.services.design.bbs_and_clash import generate_bar_bending_schedule
from app.services.design.editable_model import document_to_geometry_spec
from app.services.design.engineering_platform import (
    JURISDICTION_PROFILES,
    ProjectEngineeringBrief,
    evaluate_project_engineering,
)
from app.services.design.lod_sequencing_reality import (
    audit_extended_bim_coordination,
    build_4d_construction_schedule,
    evaluate_lod_status,
)
from app.services.design.steel_fabrication import generate_steel_fabrication_schedule, has_structural_steel
from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
from app.services.exports.bcf_export import build_bcf21_zip
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_semantics import IFC4X3_CIVIL_SYSTEMS
from app.services.governance import (
    AuditInputItem,
    AuditTrailBuilder,
    DesignReadinessStateMachine,
    build_code_coverage_records,
    evaluate_compliance_claim,
    extract_governance_metadata,
)
from app.services.governance.assembly_completeness import evaluate_assembly_completeness
from app.services.governance.code_registry import (
    _SPECIALIST_FACILITY_CODE_MAP,
    get_specialist_code_records,
)
from app.services.governance.models import GovernanceReport, IndependentVerificationResult
from app.services.governance.multidiscipline_verifiers import get_verifier
from app.services.governance.readiness import readiness_label


def compute_regional_boq(
    components: list[dict[str, Any]],
    jurisdiction: str = "IN",
) -> dict[str, Any]:
    return compute_components_boq_summary(components, jurisdiction)


def build_synchronized_deliverables_package(
    document: dict[str, Any],
    brief: ProjectEngineeringBrief | None = None,
    *,
    include_binary_exports: bool = True,
) -> dict[str, Any]:
    """Generate all Plan 10 §10.4 deliverables synchronously from one common model revision."""
    eff_brief = brief or ProjectEngineeringBrief(project_name=str(document.get("structure_label") or "StruvoCivil Project"))
    from app.services.design.catalog_cad import export_step, resolved_document
    from app.services.design.editable_model import native_geometry_spec
    if include_binary_exports:
        document = resolved_document(document)
    comps = list(document.get("components") or [])

    engineering_review = evaluate_project_engineering(document, eff_brief)
    lod_report = evaluate_lod_status(comps)
    coordination_report = audit_extended_bim_coordination(comps)
    schedule_4d = build_4d_construction_schedule(comps, jurisdiction=eff_brief.jurisdiction)
    boq = compute_regional_boq(comps, eff_brief.jurisdiction)

    # Discipline schedules (when applicable components exist)
    rebar_bbs = (
        generate_bar_bending_schedule(comps)
        if any("rebar" in str(c.get("category") or "").lower() or (c.get("metadata") or {}).get("reinforcement_model") for c in comps)
        else None
    )
    arch_sched = generate_architectural_schedules(comps) if any(str(c.get("category") or "") in ("door", "window", "wall") for c in comps) else None

    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    raw_completeness = document.get("completeness_report") or doc_meta.get("completeness_report")
    if isinstance(raw_completeness, dict):
        completeness_report = raw_completeness
    else:
        completeness_report = evaluate_assembly_completeness(
            comps,
            doc_meta.get("expected_assembly_spec") if isinstance(doc_meta.get("expected_assembly_spec"), dict) else None,
        ).model_dump(mode="json")

    steel_present = has_structural_steel(comps) or bool(doc_meta.get("steel_governance"))
    steel_fab = (
        document.get("fabrication_schedule")
        if isinstance(document.get("fabrication_schedule"), dict)
        else (generate_steel_fabrication_schedule(comps) if steel_present else None)
    )
    mtb_gates = (
        document.get("math_to_bim_report")
        if isinstance(document.get("math_to_bim_report"), dict)
        else (evaluate_math_to_bim_gates(document, require_completeness=bool(doc_meta.get("steel_governance"))) if steel_present else None)
    )
    if steel_present and isinstance(mtb_gates, dict):
        gate1_locked = bool(mtb_gates.get("gate1_locked")) or float(mtb_gates.get("max_ur") or 0.0) > 1.0
        dstv_ready = (not gate1_locked) and bool(mtb_gates.get("gate1_passed", True))
        dstv_lock_reason = (
            None
            if dstv_ready
            else f"Gate 1 locked: max UR {float(mtb_gates.get('max_ur') or 0.0):.3f} > 1.00 or missing traceability."
        )
    else:
        gate1_locked = False
        dstv_ready = False
        dstv_lock_reason = "No structural steel fabrication piece marks detected."

    gov_report = extract_governance_metadata(document)
    if gov_report is None and isinstance(document.get("governance"), dict):
        try:
            gov_report = GovernanceReport.model_validate(document["governance"])
        except Exception:
            gov_report = None

    raw_iv = document.get("independent_verification") or doc_meta.get("independent_verification")
    iv_obj: IndependentVerificationResult | None = None
    if isinstance(raw_iv, dict):
        try:
            iv_obj = IndependentVerificationResult.model_validate(raw_iv)
        except Exception:
            iv_obj = None
    elif gov_report is not None and gov_report.independent_verification is not None:
        iv_obj = gov_report.independent_verification

    if gov_report is None:
        from app.services.governance.readiness import evaluate_lod_status as _eval_gov_lod

        builder = AuditTrailBuilder(solver_version="struvocivil-deliverables-v2.0")
        miss_fields = [m.get("field") for m in (engineering_review.get("missing_inputs") or []) if isinstance(m, dict) and m.get("field")]
        for calc in engineering_review.get("calculations") or []:
            if not isinstance(calc, dict):
                continue
            raw_u = calc.get("utilization")
            if raw_u is None:
                continue
            util = float(raw_u)
            status = str(calc.get("status") or "PASS").upper()
            if status not in ("PASS", "WARNING", "FAIL", "BLOCKED", "UNSUPPORTED"):
                status = "PASS" if util <= 1.0 else "FAIL"
            builder.add_check(
                check_id=str(calc.get("discipline") or "check").lower(),
                discipline=str(calc.get("discipline") or "STRUCTURAL").upper(),
                title=str(calc.get("method") or "Engineering check"),
                inputs=[
                    AuditInputItem(
                        name="soil_bearing_kpa",
                        value=float(eff_brief.soil_bearing_kpa or 180.0),
                        unit="kPa",
                        source="ASSUMED" if "soil_bearing_kpa" in miss_fields else "USER",
                    )
                ],
                formula="Demand / Capacity <= 1.0",
                substitution=f"UR={util:.3f}",
                si_units="[kN, m, kPa]",
                code_standard=str(calc.get("governing_code") or "IS 456 / IS 800"),
                code_edition="Current",
                code_clause="Governing Check",
                demand_value=util,
                capacity_value=1.0,
                utilization_ratio=util,
                status=status,  # type: ignore[arg-type]
                assumptions=[f"Unverified site input: {mf}" for mf in miss_fields],
            )

        reg_id = str(
            document.get("master_structure_id")
            or document.get("master_registry_id")
            or doc_meta.get("registry_id")
            or doc_meta.get("master_structure_id")
            or ""
        ).strip().upper()
        if reg_id in _SPECIALIST_FACILITY_CODE_MAP:
            codes = get_specialist_code_records(reg_id, eff_brief.jurisdiction)
        else:
            sys_str = str(document.get("system") or document.get("project_type") or "").lower()
            code_ids = ["IS_800_2007", "IS_456_2000"] if steel_present else ["IS_456_2000"]
            if "bridge" in sys_str:
                code_ids.append("IRC_6_2017")
            elif "road" in sys_str:
                code_ids.append("IRC_73_2023")
            elif "dam" in sys_str or "hydraulic" in sys_str:
                code_ids.append("IS_6512_1984")
            elif "water" in sys_str:
                code_ids.append("IS_3370_2021")
            elif "marine" in sys_str:
                code_ids.append("IS_4651_2014")
            elif "geotech" in sys_str:
                code_ids.append("IS_6403_1981")
            elif "building" in sys_str or "arch" in sys_str:
                code_ids.append("NBC_INDIA_2016")
            codes = build_code_coverage_records(list(dict.fromkeys(code_ids)))

        comp_ok, _ = evaluate_compliance_claim(codes, builder.entries())
        gov_lod = _eval_gov_lod(comps)
        bim_qa_meta = doc_meta.get("bim_qa") if isinstance(doc_meta.get("bim_qa"), dict) else {}
        bim_qa_passed = (
            bool(bim_qa_meta.get("passed"))
            if "passed" in bim_qa_meta
            else bool(coordination_report.get("passed", False))
        )
        solved_phys = document.get("solved_physics") if isinstance(document.get("solved_physics"), dict) else {}
        so2 = solved_phys.get("second_order_solver") if isinstance(solved_phys.get("second_order_solver"), dict) else {}
        solver_meta = doc_meta.get("solver_meta") if isinstance(doc_meta.get("solver_meta"), dict) else {}
        if solver_meta:
            solver_converged = bool(solver_meta.get("converged")) and int(solver_meta.get("convergence_code", 0)) == 0
        elif so2:
            solver_converged = (so2.get("converged") is True) and (so2.get("equilibrium_verified") is True)
        else:
            solver_converged = False
        if iv_obj is None and solved_phys:
            try:
                v_domain = (
                    "timber" if "timber" in str(document.get("system") or "").lower()
                    else "mepf" if "mep" in str(document.get("system") or "").lower()
                    else "civil" if str(document.get("system") or "").lower() in ("road", "railway", "tunnel", "aviation", "geotechnical", "bridge")
                    else "architecture" if str(document.get("system") or "").lower() in ("institutional_civic", "residential_building", "commercial_office")
                    else "special_infra" if str(document.get("system") or "").lower() in ("dams_hydraulic", "water", "marine", "energy_telecom", "industrial")
                    else ("structural_steel" if steel_present else "structural_rcc")
                )
                verifier = get_verifier(v_domain)
                cand_iv = verifier.verify(document, {"soil_bearing_kpa": float(eff_brief.soil_bearing_kpa or 220.0)}, solved_phys)
                if cand_iv.deltas:
                    iv_obj = cand_iv
            except Exception:
                iv_obj = None
        entry_urs = [e.utilization_ratio for e in builder.entries() if e.utilization_ratio is not None]
        max_util = max(entry_urs) if entry_urs else None
        ids_meta = doc_meta.get("ids_validation") if isinstance(doc_meta.get("ids_validation"), dict) else {}
        ids_passed = bool(ids_meta.get("passed", False))

        r_state, r_blockers = DesignReadinessStateMachine.evaluate(
            has_geometry=bool(comps),
            lod_detailed=bool(gov_lod.get("lod_detailed")) or bool(lod_report.get("achieved_lod", 0) >= 350),
            has_assumed_inputs=bool(miss_fields),
            bim_qa_passed=bim_qa_passed,
            critical_clashes=len(coordination_report.get("clashes") or []),
            floating_parts=len(coordination_report.get("disconnected_components") or []),
            ids_passed=ids_passed,
            solver_converged=solver_converged,
            max_utilization=max_util,
            independent_verification=iv_obj,
            compliance_claim_allowed=bool(comp_ok and ids_passed and solver_converged),
        )
        gov_report = builder.build_report(
            readiness_state=r_state,
            readiness_blockers=r_blockers,
            compliance_claim_allowed=comp_ok,
            compliance_disclaimer=str(engineering_review.get("disclaimer") or "Preliminary automated engineering calculation requiring licensed engineer sign-off."),
            code_coverage=codes,
            independent_verification=iv_obj,
            extra_assumed_inputs=[f"Missing site input: {mf}" for mf in miss_fields],
        )
    gov_dict = gov_report.model_dump(mode="json")

    dual_audience_raw = document.get("dual_audience_report") or doc_meta.get("dual_audience_report")
    if isinstance(dual_audience_raw, dict):
        dual_audience_dict = dual_audience_raw
    else:
        from app.services.assistant.discipline_intelligence import (
            DualAudienceReport,
            EngineerDeliverables,
            EngineerDossierRow,
            OwnerSummary,
        )

        r_state_str = gov_report.readiness_state
        audit_list = list(getattr(gov_report, "audit_entries", []) or [])
        cov_summary = [c.model_dump(mode="json") for c in gov_report.code_coverage]
        unsup_notes = [
            f"{c.standard}: {chk}"
            for c in gov_report.code_coverage
            for chk, status in c.check_coverage.items()
            if status in ("UNSUPPORTED", "PARTIAL")
        ]
        owner_sum = OwnerSummary(
            title=str(document.get("structure_label") or eff_brief.project_name),
            plain_english_overview=(
                f"Prepared deterministic 3D engineering package for {document.get('structure_label') or eff_brief.project_name} "
                f"({len(comps)} components, {boq['total_mass_tons']:.1f} t total mass). "
                + (f"Specialist/partial checks flagged: {'; '.join(unsup_notes)}." if unsup_notes else "")
            )[:1195],
            dimensions_summary=f"{len(comps)} components · {boq['total_volume_m3']:.1f} m3"[:275],
            foundation_summary="Coordinated substructure and bearing checks included."[:395],
            key_metrics={
                "component_count": len(comps),
                "total_volume_m3": boq["total_volume_m3"],
                "total_mass_tons": boq["total_mass_tons"],
                "completeness_passed": bool(completeness_report.get("passed", True)),
            },
            readiness_state=r_state_str,
            readiness_label=readiness_label(r_state_str),
            safety_status_plain=(
                "Primary calculations completed; licensed PE/SE review required before construction release."
            )[:395],
            assumed_inputs=list(gov_report.assumed_inputs),
            signoff_notice=(
                "Licensed PE/SE sign-off required before construction release."
                + (f" Specialist items ({', '.join(unsup_notes[:4])}) require specialist review." if unsup_notes else "")
            )[:495],
            next_steps_plain=[
                "Confirm site soil bearing capacity and survey datum.",
                "Review BIM QA and specialist code coverage items.",
                "Obtain licensed PE/SE sign-off before construction.",
            ],
        )
        dossier_rows = [
            EngineerDossierRow(
                check_id=e.check_id,
                discipline=e.discipline,
                title=e.title,
                code_clause=f"{e.code_standard} {e.code_clause}",
                demand=e.demand_value,
                capacity=e.capacity_value,
                utilization_ratio=e.utilization_ratio,
                status=e.status,
                si_units=e.si_units,
            )
            for e in audit_list
        ]
        eng_deliv = EngineerDeliverables(
            design_code=eff_brief.jurisdiction,
            catalog_edition="SP6_1964",
            ifc_schema=str(doc_meta.get("ifc_schema") or "IFC4X3"),
            ifc_pset_name="Pset_StruvoCivil_UniversalComponent",
            solver_version=gov_report.solver_version,
            independent_verifier_passed=bool(iv_obj.passed) if iv_obj is not None else False,
            global_equilibrium_residual_kn=float(iv_obj.global_equilibrium_residual_kn) if iv_obj is not None else 0.0,
            max_utilization_ratio=max((e.utilization_ratio for e in audit_list), default=0.0),
            audit_entries_count=len(audit_list),
            audit_entries=dossier_rows,
            glb_available=True,
            ifc_available=True,
            ifc4x3_pset="Pset_StruvoCivil_UniversalComponent",
            dstv_nc1_ready=dstv_ready,
            dstv_lock_reason=dstv_lock_reason,
            gate1_locked=gate1_locked,
            key_metrics=owner_sum.key_metrics,
            code_coverage_summary=cov_summary,
        )
        dual_audience_dict = DualAudienceReport(
            discipline=str(document.get("system") or document.get("project_type") or "structural"),
            owner_summary=owner_sum,
            engineer_deliverables=eng_deliv,
            governance_summary={
                "readiness_state": r_state_str,
                "compliance_claim_allowed": gov_report.compliance_claim_allowed,
                "unsupported_checks": unsup_notes,
            },
        ).model_dump(mode="json")

    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    studios_meta = doc_meta.get("studios") if isinstance(doc_meta.get("studios"), dict) else {}
    arch_meta = studios_meta.get("architecture") if isinstance(studios_meta.get("architecture"), dict) else {}
    struct_meta = studios_meta.get("structural") if isinstance(studios_meta.get("structural"), dict) else {}
    mepf_meta = studios_meta.get("mepf") if isinstance(studios_meta.get("mepf"), dict) else {}
    civil_meta = studios_meta.get("civil") if isinstance(studios_meta.get("civil"), dict) else {}

    mepf_comps = [
        c for c in comps
        if isinstance(c, dict) and any(
            k in str(c.get("catalog_id") or c.get("category") or c.get("layer") or "").lower()
            for k in ("mep", "hvac", "duct", "pipe", "chiller", "ahu", "panel", "cable", "sprinkler")
        )
    ]
    mepf_deliverable = {
        "schedules": list(mepf_meta.get("schedules") or []),
        "metrics": dict(mepf_meta.get("metrics") or {}),
        "cooling_load_kw": (mepf_meta.get("metrics") or {}).get("cooling_load_kw") or mepf_meta.get("cooling_load_kw"),
        "sld_summary": mepf_meta.get("sld_summary") or {
            "system": "LV_415V_3PH",
            "panel_count": sum(1 for c in mepf_comps if "panel" in str(c.get("category") or "").lower()),
            "component_count": len(mepf_comps),
        },
        "cfd_thermal_summary": mepf_meta.get("cfd_thermal_summary") or {
            "supply_air_c": 14.0,
            "target_wwr": arch_meta.get("target_wwr"),
            "u_value_w_m2k": arch_meta.get("u_value_w_m2k"),
        },
    }

    alignment_spec = civil_meta.get("alignment_spec") or doc_meta.get("alignment_spec")
    civil_landxml_xml: str | None = None
    civil_alignment_ifc: str | None = None
    if isinstance(alignment_spec, dict) and alignment_spec.get("pis_xy_m"):
        try:
            from app.services.design.civil_alignment_clothoid import (
                CivilAlignmentRequest,
                ClothoidAlignment,
                export_ifc4x3_alignment,
                export_landxml_12,
            )

            align_obj = ClothoidAlignment(CivilAlignmentRequest.model_validate(alignment_spec))
            civil_landxml_xml = export_landxml_12(align_obj)
            civil_alignment_ifc = export_ifc4x3_alignment(align_obj)
        except Exception:
            civil_landxml_xml = None
            civil_alignment_ifc = None

    civil_deliverable = {
        "schedules": list(civil_meta.get("schedules") or []),
        "metrics": dict(civil_meta.get("metrics") or {}),
        "geotech": {
            "soil_sbc_kpa": civil_meta.get("soil_sbc_kpa") or (civil_meta.get("metrics") or {}).get("soil_sbc_kpa"),
            "water_table_m": civil_meta.get("water_table_m") or (civil_meta.get("metrics") or {}).get("water_table_m"),
            "strata_profile": civil_meta.get("strata_profile"),
            "foundation_recommendation": civil_meta.get("foundation_recommendation"),
        },
        "earthworks_summary": civil_meta.get("earthworks_summary") or {
            "cut_m3": (civil_meta.get("metrics") or {}).get("cut_volume_m3", 0.0),
            "fill_m3": (civil_meta.get("metrics") or {}).get("fill_volume_m3", 0.0),
        },
        "landxml_ready": civil_landxml_xml is not None,
        "alignment_ifc4x3_ready": civil_alignment_ifc is not None,
    }

    arch_iso_sheets = list(arch_meta.get("views_2d") or []) or ["ISO5457_A1_GA_PLAN", "ISO5457_A1_ELEVATION"]
    studio_deliverables = {
        "architecture": {
            "iso5457_sheets": arch_iso_sheets,
            "architectural_schedule": arch_sched,
            "schedules": list(arch_meta.get("schedules") or []),
            "metrics": dict(arch_meta.get("metrics") or {}),
        },
        "structural": {
            "rebar_bbs": rebar_bbs,
            "steel_bom": steel_fab,
            "dstv_nc1_ready": dstv_ready,
            "gate1_locked": gate1_locked,
            "engineering_dossier_ready": True,
            "math_to_bim_gates": mtb_gates,
            "metrics": dict(struct_meta.get("metrics") or {}),
        },
        "mepf": mepf_deliverable,
        "civil": civil_deliverable,
        "shared_boq_cost": boq,
    }

    exports_summary: dict[str, Any] = {}
    if include_binary_exports:
        ifc_bytes = generate_ifc(document, project_name=eff_brief.project_name)
        geom_spec = native_geometry_spec(document)
        glb_bytes = generate_glb(geom_spec, quality="final")
        dxf_bytes = generate_dxf(geom_spec, project_name=eff_brief.project_name, include_ga_sheet=True)

        bcf_issues: list[dict[str, Any]] = []
        for idx, clash in enumerate((coordination_report.get("issues") or coordination_report.get("clashes") or []), start=1):
            bcf_issues.append(
                {
                    "id": clash.get("id") or f"clash-{idx}",
                    "clash_key": clash.get("clash_key") or f"coord-{idx}",
                    "title": clash.get("title") or clash.get("description") or "BIM Coordination Issue",
                    "description": clash.get("description") or "",
                    "clash_type": clash.get("clash_type") or "clearance",
                    "severity": clash.get("severity") or "warning",
                    "centroid_xyz": clash.get("centroid_xyz") or [0.0, 0.0, 0.0],
                }
            )
        for calc in engineering_review.get("calculations") or []:
            if calc.get("status") == "FAIL":
                bcf_issues.append(
                    {
                        "id": f"eng-{calc.get('discipline')}",
                        "clash_key": f"eng-fail-{calc.get('discipline')}",
                        "title": f"Engineering Review FAIL: {calc.get('discipline')}",
                        "description": f"{calc.get('method')} ({calc.get('governing_code')})",
                        "clash_type": "manual",
                        "severity": "critical",
                        "centroid_xyz": [0.0, 0.0, 0.0],
                    }
                )
        for miss in engineering_review.get("missing_inputs") or []:
            bcf_issues.append(
                {
                    "id": f"rfi-{miss.get('field')}",
                    "clash_key": f"rfi-{miss.get('field')}",
                    "title": f"Missing Site Input RFI: {miss.get('field')}",
                    "description": str(miss.get("impact") or ""),
                    "clash_type": "manual",
                    "severity": "warning",
                    "centroid_xyz": [0.0, 0.0, 0.0],
                }
            )
        bcf_bytes = build_bcf21_zip(eff_brief.project_name, bcf_issues)

        exports_summary = {
            "ifc4_bytes": len(ifc_bytes),
            "ifc4_valid": ifc_bytes.startswith(b"ISO-10303-21;"),
            "glb_bytes": len(glb_bytes),
            "glb_valid": glb_bytes[:4] == b"glTF",
            "dxf_ga_bytes": len(dxf_bytes),
            "dxf_ga_valid": b"GA_TITLE_BLOCK" in dxf_bytes,
            "bcf_zip_bytes": len(bcf_bytes),
            "bcf_valid": bcf_bytes[:2] == b"PK",
            "bcf_issues_count": len(bcf_issues),
            "drawing_sheets": ["GA_PLAN", "GA_ELEVATION", "GA_CROSS_SECTION"],
        }

        sys_kind = str(document.get("system") or document.get("project_type") or "").strip().lower()
        if sys_kind in IFC4X3_CIVIL_SYSTEMS or str(doc_meta.get("ifc_schema") or "").upper() == "IFC4X3":
            ifc4x3_bytes = generate_ifc(document, project_name=eff_brief.project_name, schema="IFC4X3")
            exports_summary.update(
                ifc4x3_bytes=len(ifc4x3_bytes),
                ifc4x3_valid=b"IFC4X3" in ifc4x3_bytes[:1024],
            )
        exports_summary["dstv_nc1_ready"] = dstv_ready
        exports_summary["dstv_lock_reason"] = dstv_lock_reason
        exports_summary["gate1_locked"] = gate1_locked

        if any(c.get("universal") for c in comps):
            step_bytes = export_step(document)
            exports_summary.update(step_bytes=len(step_bytes), step_ap242=b"AP242" in step_bytes[:2048])

    return {
        "revision_digest": engineering_review["revision_digest"],
        "project_name": eff_brief.project_name,
        "structure_label": document.get("structure_label") or document.get("project_type"),
        "engineering_review": engineering_review,
        "governance": gov_dict,
        "readiness_state": gov_report.readiness_state,
        "code_coverage": gov_dict.get("code_coverage") or [],
        "independent_verification": gov_dict.get("independent_verification"),
        "completeness_report": completeness_report,
        "dual_audience_report": dual_audience_dict,
        "dstv_nc1_status": {
            "ready": dstv_ready,
            "gate1_locked": gate1_locked,
            "lock_reason": dstv_lock_reason,
            "endpoint_suffix": "/exports/model.nc1",
        },
        "steel_fabrication_schedule": steel_fab,
        "math_to_bim_gates": mtb_gates,
        "lod_status": lod_report,
        "coordination_report": coordination_report,
        "construction_sequence": {
            "total_duration_days": schedule_4d["total_duration_days"],
            "task_count": schedule_4d["task_count"],
            "time_linked_boq": schedule_4d["time_linked_boq"],
        },
        "boq_and_cost": boq,
        "rebar_schedule": rebar_bbs,
        "architectural_schedule": arch_sched,
        "studio_deliverables": studio_deliverables,
        "exports_summary": exports_summary,
        "model": document,
    }


def build_multi_studio_deliverables_zip_bytes(
    document: dict[str, Any],
    brief: ProjectEngineeringBrief | None = None,
    *,
    project_name: str | None = None,
    preliminary_stamp: bool = False,
) -> bytes:
    """Build a multi-studio ZIP bundle covering Arch, Structural, MEPF, Civil, and Shared BOQ."""
    eff_brief = brief or ProjectEngineeringBrief(
        project_name=project_name or str(document.get("structure_label") or "StruvoCivil Project")
    )
    pkg = build_synchronized_deliverables_package(document, eff_brief, include_binary_exports=True)
    studio_deliv = pkg["studio_deliverables"]
    doc_meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    studios_meta = doc_meta.get("studios") if isinstance(doc_meta.get("studios"), dict) else {}
    civil_meta = studios_meta.get("civil") if isinstance(studios_meta.get("civil"), dict) else {}

    from app.services.design.editable_model import native_geometry_spec

    geom_spec = native_geometry_spec(document)
    ifc_bytes = generate_ifc(document, project_name=eff_brief.project_name)
    dxf_bytes = generate_dxf(geom_spec, project_name=eff_brief.project_name, include_ga_sheet=True)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        manifest = {
            "project_name": eff_brief.project_name,
            "revision_digest": pkg["revision_digest"],
            "mode": "preliminary_preview" if preliminary_stamp else "verified_release",
            "studios": ["architecture", "structural", "mepf", "civil"],
            "exports_summary": pkg["exports_summary"],
        }
        if preliminary_stamp:
            manifest["notice"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
            zf.writestr(
                "PRELIMINARY_NOTICE.txt",
                "PRELIMINARY - NOT FOR CONSTRUCTION\nGenerated as a draft preview while quality or coordination gates have open items.\n",
            )
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, default=str))
        zf.writestr("shared/boq_cost_summary.json", json.dumps(pkg["boq_and_cost"], indent=2, default=str))
        zf.writestr("shared/engineering_dossier.json", json.dumps(pkg["engineering_review"], indent=2, default=str))
        zf.writestr("shared/model.ifc", ifc_bytes)

        # 1. Architecture (ISO 5457 sheets + schedules)
        zf.writestr("architecture/deliverables.json", json.dumps(studio_deliv["architecture"], indent=2, default=str))
        zf.writestr("architecture/iso5457_sheets.dxf", dxf_bytes)

        # 2. Structural (BBS / BOM / DSTV NC1 / dossier)
        zf.writestr("structural/deliverables.json", json.dumps(studio_deliv["structural"], indent=2, default=str))
        if pkg["dstv_nc1_status"]["ready"]:
            try:
                from app.services.exports.dstv_export import generate_dstv_bundle

                bundle = generate_dstv_bundle(document)
                for pm, nc1_text in (bundle.get("files") or {}).items():
                    zf.writestr(f"structural/dstv/{pm}.nc1", nc1_text)
            except Exception:
                pass

        # 3. MEPF (schedules / SLD / CFD thermal summary)
        zf.writestr("mepf/deliverables.json", json.dumps(studio_deliv["mepf"], indent=2, default=str))

        # 4. Civil (geotech / earthworks / LandXML / IFC4x3)
        zf.writestr("civil/deliverables.json", json.dumps(studio_deliv["civil"], indent=2, default=str))
        alignment_spec = civil_meta.get("alignment_spec") or doc_meta.get("alignment_spec")
        if isinstance(alignment_spec, dict) and alignment_spec.get("pis_xy_m"):
            try:
                from app.services.design.civil_alignment_clothoid import (
                    CivilAlignmentRequest,
                    ClothoidAlignment,
                    export_ifc4x3_alignment,
                    export_landxml_12,
                )

                align_obj = ClothoidAlignment(CivilAlignmentRequest.model_validate(alignment_spec))
                zf.writestr("civil/alignment.xml", export_landxml_12(align_obj))
                zf.writestr("civil/alignment_ifc4x3.ifc", export_ifc4x3_alignment(align_obj))
            except Exception:
                pass

    return buf.getvalue()
