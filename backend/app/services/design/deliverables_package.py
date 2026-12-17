"""Synchronized Automatic Project Deliverables Synthesizer (Plan 10 §10.4)."""

from __future__ import annotations

from typing import Any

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
    if gov_report is None:
        builder = AuditTrailBuilder(solver_version="struvocivil-deliverables-v2.0")
        miss_fields = [m.get("field") for m in (engineering_review.get("missing_inputs") or []) if isinstance(m, dict) and m.get("field")]
        for calc in engineering_review.get("calculations") or []:
            if not isinstance(calc, dict):
                continue
            util = float(calc.get("utilization") or 0.5)
            status = str(calc.get("status") or "PASS").upper()
            if status not in ("PASS", "WARNING", "FAIL", "BLOCKED", "UNSUPPORTED"):
                status = "PASS" if util <= 1.0 else "FAIL"
            builder.add_check(
                check_id=str(calc.get("discipline") or "check").lower(),
                discipline=str(calc.get("discipline") or "STRUCTURAL").upper(),
                title=str(calc.get("method") or "Engineering check"),
                inputs=[
                    AuditInputItem(
                        name=f"soil_bearing_kpa",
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
        codes = build_code_coverage_records(["IS_800_2007", "IS_456_2000"] if steel_present else ["IS_456_2000"])
        comp_ok, _ = evaluate_compliance_claim(codes, builder.entries())
        r_state, r_blockers = DesignReadinessStateMachine.evaluate(
            has_geometry=bool(comps),
            lod_detailed=bool(lod_report.get("achieved_lod", 300) >= 350),
            has_assumed_inputs=bool(miss_fields),
            bim_qa_passed=bool(coordination_report.get("passed", True)),
            critical_clashes=len(coordination_report.get("clashes") or []),
            floating_parts=len(coordination_report.get("disconnected_components") or []),
            ids_passed=False,
            solver_converged=True,
            max_utilization=max([e.utilization_ratio for e in builder.entries()], default=0.5),
            independent_verification=None,
            compliance_claim_allowed=comp_ok,
        )
        gov_report = builder.build_report(
            readiness_state=r_state,
            readiness_blockers=r_blockers,
            compliance_claim_allowed=comp_ok,
            compliance_disclaimer=str(engineering_review.get("disclaimer") or "Preliminary automated engineering calculation requiring licensed engineer sign-off."),
            code_coverage=codes,
            extra_assumed_inputs=[f"Missing site input: {mf}" for mf in miss_fields],
        )
    gov_dict = gov_report.model_dump(mode="json")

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
        "exports_summary": exports_summary,
        "model": document,
    }
