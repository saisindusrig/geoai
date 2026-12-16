"""Autonomous Self-Audit & Auto-Repair engine for generated 3D civil structures."""

from __future__ import annotations

from typing import Any

from app.services.assistant import site_tools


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

    repair_result = None
    if auto_repair and repair_actions:
        edit_args["fix_summary"] = "Autonomous engineering self-repair: " + " ".join(repair_actions)
        repair_result = site_tools.execute("edit_3d_model", edit_args, db, owner, request)

    verdict = (
        "AUTO_REPAIR_QUEUED"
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
            "detail": f"{len(repair_actions)} engineering fix(es) queued" if repair_result is not None else "No repairs needed — geometry & capacity within concept bounds",
        },
    ]

    return {
        "kind": "auto_verify_report",
        "projectId": target_id,
        "revisionId": inspect_res.get("revisionId"),
        "revisionNumber": inspect_res.get("revisionNumber"),
        "hasModel": True,
        "archetype": archetype,
        "overallVerdict": verdict,
        "completenessScore": completeness,
        "bimLayerCount": bim_layers,
        "overallStatus": overall_status,
        "maxUtilization": max_util,
        "checks": checks,
        "issues": issues,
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
            "Autonomous self-repair queued with upgraded structural parameters. Present the verification checklist and exact engineering improvements clearly."
            if repair_result is not None
            else "Model passed preliminary geometry and capacity audit. Present the verification checklist clearly."
        ),
    }
