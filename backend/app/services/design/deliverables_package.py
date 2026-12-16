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
from app.services.exports.bcf_export import build_bcf21_zip
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_semantics import IFC4X3_CIVIL_SYSTEMS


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
        if sys_kind in IFC4X3_CIVIL_SYSTEMS:
            ifc4x3_bytes = generate_ifc(document, project_name=eff_brief.project_name, schema="IFC4X3")
            exports_summary.update(
                ifc4x3_bytes=len(ifc4x3_bytes),
                ifc4x3_valid=b"IFC4X3" in ifc4x3_bytes[:1024],
            )

        if any(c.get("universal") for c in comps):
            step_bytes = export_step(document)
            exports_summary.update(step_bytes=len(step_bytes), step_ap242=b"AP242" in step_bytes[:2048])

    return {
        "revision_digest": engineering_review["revision_digest"],
        "project_name": eff_brief.project_name,
        "structure_label": document.get("structure_label") or document.get("project_type"),
        "engineering_review": engineering_review,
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
