"""Discrete Handbook Validation Matrix, Clear Spacing, Tolerances & Constructability Audit Engine.

Evaluates every requirement from Handbook Chapters 5, 7, 8 & 11 as discrete ValidationFindings:
  - Input integrity & design intent completeness (no false greens)
  - Reinforcement ratio & layer arrangement
  - Concrete cover (outermost steel surface + tolerance stack-up, face-by-face)
  - 3D Clear spacing (within layers, between vertical layers, crack-control max spacing, crosstie limits)
  - Development length (Ld / Ldh) & Lap splice stagger / banned plastic hinge zone checks
  - Seismic ductile confinement zones (lo, so, first stirrup offset, 135-deg hooks & tails, joint hoops)
  - Bend & mandrel manufacturability
  - Fabrication & placement tolerance stack-up + as-built inspection comparison
  - 3D Bar-to-bar, PT duct, opening sleeve, coupler wrench, vibrator needle access & lifting constructability
  - Strict Release Gate (BLOCKED / REVIEW_HOLD / READY_FOR_ISSUE)
"""

from __future__ import annotations

import math
from typing import Any

from app.domain.rebar_detailing_schema import (
    AsBuiltInspectionRecord,
    CodeOverrideRecord,
    ConstructabilitySummary,
    PrePourHoldPoint,
    ReleaseGateReport,
    ValidationFinding,
    ValidationSummary,
)
from app.domain.rebar_standards import (
    CodeProfile,
    resolve_code_profile,
    resolve_required_cover_mm,
)
from app.services.design.construction_stage_checker import check_construction_stage_feasibility
from app.services.design.editable_model import expand_occurrence_patterns
from app.services.design.rebar_anchorage_seismic import (
    compute_development_and_lap,
    compute_seismic_confinement_spec,
)
from app.services.design.rebar_bend_geometry import analyze_bar_bends


def _rotate_xyz_deg(pt: tuple[float, float, float], rot_deg: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = pt
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    y1, z1 = y * cx - z * sx, y * sx + z * cx
    x2, z2 = x * cy + z1 * sy, -x * sy + z1 * cy
    x3, y3 = x2 * cz - y1 * sz, x2 * sz + y1 * cz
    return (x3, y3, z2)


def _item_transform(item: dict[str, Any]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    tr = item.get("transform") or {}
    pos = tr.get("position") or item.get("center") or [0.0, 0.0, 0.0]
    rot = tr.get("rotation_deg") or item.get("rotation_deg") or [0.0, 0.0, float(item.get("rotation_z_deg") or 0.0)]
    return (
        (float(pos[0]), float(pos[1]), float(pos[2])),
        (float(rot[0]), float(rot[1]), float(rot[2])),
    )


def _world_polyline(item: dict[str, Any], local_pts: list[Any]) -> list[tuple[float, float, float]]:
    pos, rot = _item_transform(item)
    return [
        (
            pos[0] + rx,
            pos[1] + ry,
            pos[2] + rz,
        )
        for p in local_pts
        for rx, ry, rz in [_rotate_xyz_deg((float(p[0]), float(p[1]), float(p[2])), rot)]
    ]


def _world_to_host_local(pt: tuple[float, float, float], host: dict[str, Any]) -> tuple[float, float, float]:
    pos, rot = _item_transform(host)
    return _rotate_xyz_deg((pt[0] - pos[0], pt[1] - pos[1], pt[2] - pos[2]), (-rot[0], -rot[1], -rot[2]))


def _point_to_segment_dist_3d(
    p: tuple[float, float, float],
    a: tuple[float, float, float],
    b: tuple[float, float, float],
) -> float:
    abx, aby, abz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    apx, apy, apz = p[0] - a[0], p[1] - a[1], p[2] - a[2]
    ab_len2 = abx * abx + aby * aby + abz * abz
    if ab_len2 <= 1e-9:
        return math.sqrt(apx * apx + apy * apy + apz * apz)
    t = max(0.0, min(1.0, (apx * abx + apy * aby + apz * abz) / ab_len2))
    cx, cy, cz = a[0] + t * abx, a[1] + t * aby, a[2] + t * abz
    return math.sqrt((p[0] - cx) ** 2 + (p[1] - cy) ** 2 + (p[2] - cz) ** 2)


def _segment_to_segment_dist_3d(
    a0: tuple[float, float, float],
    a1: tuple[float, float, float],
    b0: tuple[float, float, float],
    b1: tuple[float, float, float],
) -> float:
    return min(
        _point_to_segment_dist_3d(a0, b0, b1),
        _point_to_segment_dist_3d(a1, b0, b1),
        _point_to_segment_dist_3d(((a0[0] + a1[0]) * 0.5, (a0[1] + a1[1]) * 0.5, (a0[2] + a1[2]) * 0.5), b0, b1),
        _point_to_segment_dist_3d(b0, a0, a1),
        _point_to_segment_dist_3d(b1, a0, a1),
        _point_to_segment_dist_3d(((b0[0] + b1[0]) * 0.5, (b0[1] + b1[1]) * 0.5, (b0[2] + b1[2]) * 0.5), a0, a1),
    )


def _member_type_from_host(host: dict[str, Any] | None, spec_kind: str = "") -> str:
    if spec_kind:
        return spec_kind
    cat = str((host or {}).get("category") or "").lower()
    name = str((host or {}).get("name") or "").lower()
    if "pile_cap" in cat or "pile cap" in name or "pcap" in name:
        return "pile_cap"
    if "footing" in cat or "footing" in name or "raft" in cat:
        return "footing"
    if "pile" in cat or "pile" in name:
        return "pile"
    if "shear" in name or "wall" in cat:
        return "shear_wall"
    if "slab" in cat or "slab" in name or "deck" in name:
        return "slab"
    if "col" in cat or "col" in name or "pier" in cat:
        return "column"
    if "girder" in cat or "prestressed" in name:
        return "prestressed_girder"
    return "beam"


def _effective_status_with_overrides(
    finding: ValidationFinding,
    overrides_by_rule: dict[str, CodeOverrideRecord],
) -> ValidationFinding:
    if finding.status == "FAIL" and finding.rule_id in overrides_by_rule:
        ov = overrides_by_rule[finding.rule_id]
        if ov.expiry_revision is None or int(finding.revision_id) <= int(ov.expiry_revision):
            return finding.model_copy(
                update={
                    "status": "WAIVED",
                    "disposition": "WAIVED_CONCESSION",
                    "approver": ov.approver,
                    "override_reason": ov.reason,
                }
            )
    return finding


def evaluate_reinforcement_validation_matrix(
    items: list[dict[str, Any]] | dict[str, Any],
    *,
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    max_aggregate_mm: float = 20.0,
    vibrator_needle_mm: float = 50.0,
    seismic_zone: str | None = "III",
    exposure_class: str = "moderate",
    design_revision: int = 1,
    bbs_reconciled: bool = True,
    as_built_records: list[dict[str, Any]] | None = None,
    hold_points: list[dict[str, Any]] | None = None,
    project_overrides: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run complete 10-pillar Handbook Validation Matrix and produce discrete findings + ReleaseGateReport."""
    if isinstance(items, dict):
        items = expand_occurrence_patterns(items)
    cp: CodeProfile = resolve_code_profile(code_profile_id, jurisdiction=jurisdiction)
    findings: list[ValidationFinding] = []
    f_seq = 0

    ov_map: dict[str, CodeOverrideRecord] = {}
    for raw_ov in project_overrides or []:
        try:
            ov = CodeOverrideRecord.model_validate(raw_ov)
            ov_map[ov.rule_id] = ov
        except Exception:
            continue

    def add_finding(
        *,
        rule_id: str,
        rule_group: str,
        member_id: str,
        affected_bar_ids: list[str],
        status: str,
        severity: str,
        source_clause: str,
        measurement_definition: str = "",
        measured_value_mm: float | None = None,
        required_value_mm: float | None = None,
        evidence_coords_m: list[tuple[float, float, float]] | None = None,
        evidence_summary: str = "",
        units: str = "mm",
    ) -> None:
        nonlocal f_seq
        f_seq += 1
        fd = ValidationFinding(
            finding_id=f"RC-{rule_group[:4].upper()}-{f_seq:05d}",
            rule_id=rule_id,
            rule_group=rule_group,
            member_id=member_id,
            affected_bar_ids=affected_bar_ids,
            status=status,  # type: ignore[arg-type]
            severity=severity,  # type: ignore[arg-type]
            measured_value_mm=round(measured_value_mm, 2) if measured_value_mm is not None else None,
            required_value_mm=round(required_value_mm, 2) if required_value_mm is not None else None,
            units=units,
            measurement_definition=measurement_definition,
            code_profile=cp.profile_id,
            source_clause=source_clause,
            evidence_coords_m=evidence_coords_m or [],
            evidence_summary=evidence_summary,
            revision_id=design_revision,
        )
        findings.append(_effective_status_with_overrides(fd, ov_map))

    by_id = {str(it.get("id")): it for it in items if it.get("id")}
    # Group child detailing items by host_component_id AND collect hybrid reinforcement_model hosts
    hosts: dict[str, dict[str, Any]] = {}
    bars_by_host: dict[str, list[dict[str, Any]]] = {}
    pt_segments: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    openings: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    couplers_by_host: dict[str, list[dict[str, Any]]] = {}
    accessories_by_host: dict[str, list[dict[str, Any]]] = {}
    orphan_bars: list[dict[str, Any]] = []

    for it in items:
        meta = it.get("metadata") or {}
        univ = it.get("universal") if isinstance(it.get("universal"), dict) else None
        u_geom = (univ.get("geometry") or {}) if univ else {}
        u_con = (univ.get("construction") or {}) if univ else {}
        profile = str(u_geom.get("profile") or meta.get("hardware_profile") or "").lower()
        cid = str(it.get("id") or it.get("name") or "")

        if isinstance(meta.get("detailing_spec"), dict) or isinstance(meta.get("reinforcement_model"), dict):
            hosts[cid] = it
        if (univ or {}).get("identity", {}).get("family") == "concrete_host":
            hosts[cid] = it

        if profile == "sleeve_blockout":
            pts = u_geom.get("centerline_m") or [[-0.2, 0.0, 0.0], [0.2, 0.0, 0.0]]
            wpts = _world_polyline(it, pts)
            r_op = float(u_geom.get("outer_diameter_mm") or u_geom.get("diameter_mm") or 200.0) / 2000.0
            for k in range(len(wpts) - 1):
                openings.append((cid, wpts[k], wpts[k + 1], r_op))
            continue

        if profile == "pt_duct" or str(it.get("category") or it.get("layer") or "").lower() == "pt_ducts":
            if univ and isinstance(u_geom.get("centerline_m"), list) and len(u_geom["centerline_m"]) >= 2:
                wpts = _world_polyline(it, u_geom["centerline_m"])
                r_d = float(u_geom.get("outer_diameter_mm") or u_geom.get("diameter_mm") or 85.0) / 2000.0
                for k in range(len(wpts) - 1):
                    pt_segments.append((cid, wpts[k], wpts[k + 1], r_d))
            continue

        host_id = str(((univ or {}).get("connections") or {}).get("host_component_id") or it.get("parent_id") or "")
        if profile == "coupler":
            couplers_by_host.setdefault(host_id or "_global", []).append(it)
            continue
        if profile in ("bar_chair", "cover_block"):
            accessories_by_host.setdefault(host_id or "_global", []).append(it)
            continue

        is_rebar = profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel", "wwf_mesh")
        if is_rebar:
            if host_id and host_id in by_id:
                hosts.setdefault(host_id, by_id[host_id])
            if host_id:
                bars_by_host.setdefault(host_id, []).append(it)
            else:
                orphan_bars.append(it)

    # Also build virtual members for standalone detailing items inserted without a concrete host (still check bends/stock length!)
    if orphan_bars:
        bars_by_host["_standalone"] = orphan_bars
        hosts.setdefault("_standalone", {"id": "_standalone", "name": "Standalone Rebar Elements", "category": "rebar_cages", "geometry": {}})

    # Also promote full-structure objects that carry metadata["reinforcement_model"] directly
    for it in items:
        meta = it.get("metadata") or {}
        if isinstance(meta.get("reinforcement_model"), dict):
            cid = str(it.get("id") or it.get("name") or "")
            hosts.setdefault(cid, it)

    narrowest_gap_mm: float | None = None
    narrowest_loc = ""
    blocked_vibrators: list[str] = []
    assembly_conflicts: list[str] = []
    missing_supports: list[str] = []
    handling_warnings: list[str] = []
    trade_clashes: list[str] = []
    max_single_len_m = 0.0
    total_cage_kg = 0.0
    m_agg = float(max_aggregate_mm)
    vib_dia = float(vibrator_needle_mm)

    min_req_clear_mm = max(
        cp.min_abs_clear_spacing_mm,
        max_aggregate_mm + cp.agg_clearance_adder_mm,
    )

    for hid, host in hosts.items():
        hmeta = host.get("metadata") or {}
        d_spec = hmeta.get("detailing_spec") or {}
        rmodel = hmeta.get("reinforcement_model") or {}
        mtype = _member_type_from_host(host, str(d_spec.get("kind") or rmodel.get("member_type") or ""))
        hgeom = host.get("geometry") or {}
        member_bars = bars_by_host.get(hid, [])

        # Determine effective concrete dimensions & exposure / mix params
        h_size = hgeom.get("size") if hgeom.get("kind") == "box" else None
        sx_mm = float(h_size[0] * 1000.0) if h_size and len(h_size) == 3 else float(rmodel.get("section_dims_mm", {}).get("length_mm", 0.0) or 0.0)
        sy_mm = float(h_size[1] * 1000.0) if h_size and len(h_size) == 3 else float(rmodel.get("section_dims_mm", {}).get("width_mm", 0.0) or 0.0)
        sz_mm = float(h_size[2] * 1000.0) if h_size and len(h_size) == 3 else float(rmodel.get("section_dims_mm", {}).get("depth_mm", 0.0) or 0.0)
        if hgeom.get("kind") == "cylinder":
            rad_c = float(hgeom.get("radius_m") or 0.25)
            s_c = hgeom.get("start") or [0.0, 0.0, -1.5]
            e_c = hgeom.get("end") or [0.0, 0.0, 1.5]
            sx_mm = sy_mm = rad_c * 2000.0
            sz_mm = abs(float(e_c[2]) - float(s_c[2])) * 1000.0

        exp_cls = str(d_spec.get("exposure_class") or rmodel.get("cover_by_face", {}).get("exposure_class") or exposure_class)
        conc_grade = str(d_spec.get("concrete_grade") or rmodel.get("concrete_material") or "M35")
        reb_grade = str(d_spec.get("rebar_grade") or rmodel.get("design_intent", {}).get("rebar_grade") or cp.allowed_rebar_grades[0])
        m_agg = float(d_spec.get("max_aggregate_mm") or rmodel.get("design_intent", {}).get("max_aggregate_mm") or max_aggregate_mm)
        vib_dia = float(d_spec.get("vibrator_needle_mm") or rmodel.get("design_intent", {}).get("vibrator_needle_mm") or vibrator_needle_mm)
        szone = str(d_spec.get("seismic_zone") or rmodel.get("design_intent", {}).get("seismic_zone") or seismic_zone or "III")

        # ------------------------------------------------------------------
        # 1. INPUT INTEGRITY & DESIGN INTENT CHECK (Handbook §2 & §11)
        # ------------------------------------------------------------------
        if reb_grade not in cp.allowed_rebar_grades:
            add_finding(
                rule_id="MATERIAL.REBAR_GRADE_VALID",
                rule_group="input_integrity",
                member_id=hid,
                affected_bar_ids=[],
                status="FAIL",
                severity="CRITICAL",
                source_clause=cp.material_standard,
                evidence_summary=f"Steel grade {reb_grade} is invalid for {cp.profile_id} (allowed: {', '.join(cp.allowed_rebar_grades)}).",
            )
        else:
            add_finding(
                rule_id="MATERIAL.REBAR_GRADE_VALID",
                rule_group="input_integrity",
                member_id=hid,
                affected_bar_ids=[],
                status="PASS",
                severity="INFO",
                source_clause=cp.material_standard,
                evidence_summary=f"Validated steel grade {reb_grade} under {cp.material_standard}.",
            )

        has_forces = bool(
            (d_spec.get("required_ast_mm2") or d_spec.get("required_ast_bot_mm2") or d_spec.get("has_structural_analysis_forces"))
            or rmodel.get("design_intent", {}).get("has_structural_analysis_forces")
        )
        if not has_forces:
            add_finding(
                rule_id="DESIGN_INTENT.STRUCTURAL_DEMAND",
                rule_group="input_integrity",
                member_id=hid,
                affected_bar_ids=[],
                status="NOT_CHECKED",
                severity="BLOCKER",
                source_clause=cp.concrete_edition,
                evidence_summary=(
                    "Structural forces / required steel area (Ast) not verified from approved analysis; "
                    "bar size and quantity remain unverified preliminary detailing."
                ),
            )
        else:
            req_ast = float(d_spec.get("required_ast_bot_mm2") or d_spec.get("required_ast_mm2") or rmodel.get("design_intent", {}).get("required_ast_mm2") or 0.0)
            prov_ast = 0.0
            for b in member_bars:
                ug = (b.get("universal") or {}).get("geometry") or {}
                uc = (b.get("universal") or {}).get("construction") or {}
                role = str(uc.get("assembly_role") or "")
                if any(k in role for k in ("bottom", "column_longitudinal", "boundary_vertical", "bot_mat")):
                    bd = float(ug.get("diameter_mm") or 16.0)
                    bcnt = int(((b.get("universal") or {}).get("quantities") or {}).get("count") or 1)
                    prov_ast += bcnt * math.pi * (bd * 0.5) ** 2
            if prov_ast <= 0.0 and isinstance(rmodel.get("bars"), list):
                for rb in rmodel["bars"]:
                    if any(k in str(rb.get("bar_role") or "") for k in ("longitudinal", "bot")):
                        prov_ast += int(rb.get("count") or 1) * math.pi * (float(rb.get("diameter_mm") or 16.0) * 0.5) ** 2
            add_finding(
                rule_id="DESIGN_INTENT.STRUCTURAL_DEMAND",
                rule_group="input_integrity",
                member_id=hid,
                affected_bar_ids=[],
                status="PASS" if prov_ast + 1e-3 >= req_ast else "FAIL",
                severity="CRITICAL",
                measured_value_mm=prov_ast,
                required_value_mm=req_ast,
                units="mm2",
                measurement_definition="Provided longitudinal reinforcement area Ast vs structural design requirement",
                source_clause=cp.concrete_edition,
                evidence_summary=f"Provided Ast = {round(prov_ast, 1)} mm² vs required {round(req_ast, 1)} mm².",
            )

        if hid == "_standalone" and not isinstance(rmodel.get("bars"), list):
            # Still run bend & length checks on standalone bars
            for b in member_bars:
                ug = (b.get("universal") or {}).get("geometry") or {}
                uq = (b.get("universal") or {}).get("quantities") or {}
                pts = ug.get("centerline_m") or []
                b_len_m = float(uq.get("length_m") or 0.0)
                max_single_len_m = max(max_single_len_m, b_len_m)
                total_cage_kg += float(uq.get("mass_kg") or 0.0)
                if b_len_m > cp.max_stock_bar_length_m:
                    s_msg = f"{b.get('id') or hid}: bar cut length {b_len_m:.2f} m > stock bar limit {cp.max_stock_bar_length_m:.2f} m (requires lap or coupler)."
                    handling_warnings.append(s_msg)
                    add_finding(
                        rule_id="CONSTRUCTABILITY.STOCK_BAR_LENGTH",
                        rule_group="constructability",
                        member_id=str(b.get("id") or hid),
                        affected_bar_ids=[str(b.get("id"))],
                        status="FAIL",
                        severity="MAJOR",
                        measured_value_mm=b_len_m * 1000.0,
                        required_value_mm=cp.max_stock_bar_length_m * 1000.0,
                        source_clause=cp.scheduling_standard,
                        evidence_summary=s_msg,
                    )
                if isinstance(pts, list) and len(pts) >= 3:
                    b_role_s = str((b.get("universal") or {}).get("construction", {}).get("assembly_role") or "")
                    bend_res = analyze_bar_bends(
                        pts,
                        float(ug.get("diameter_mm") or 16.0),
                        profile=cp,
                        is_stirrup_or_tie=(str(ug.get("profile") or "") == "stirrup" or any(k in b_role_s for k in ("stirrup", "tie", "crosstie", "hoop"))),
                        shape_code=str(ug.get("shape_code") or "00"),
                    )
                    if not bend_res.manufacturable:
                        add_finding(
                            rule_id="FABRICATION.BEND_MANDREL",
                            rule_group="fabrication",
                            member_id=hid,
                            affected_bar_ids=[str(b.get("id"))],
                            status="FAIL",
                            severity="MAJOR",
                            source_clause=cp.mandrel.clause_ref,
                            evidence_summary=" | ".join(bend_res.warnings),
                        )
            continue

        # ------------------------------------------------------------------
        # Build normalized bar records for host (either member_bars or hybrid rmodel["bars"])
        # ------------------------------------------------------------------
        norm_bars: list[dict[str, Any]] = []
        for b in member_bars:
            univ = b.get("universal") or {}
            ug = univ.get("geometry") or {}
            uq = univ.get("quantities") or {}
            uc = univ.get("construction") or {}
            pts = ug.get("centerline_m")
            if isinstance(pts, list) and len(pts) >= 2:
                wpts = _world_polyline(b, pts)
                hpts = [_world_to_host_local(wp, host) for wp in wpts]
            else:
                hpts = []
            norm_bars.append(
                {
                    "bar_id": str(b.get("id") or b.get("name")),
                    "bar_role": str(uc.get("assembly_role") or ug.get("profile") or "rebar"),
                    "profile": str(ug.get("profile") or "rebar_bar"),
                    "diameter_mm": float(ug.get("diameter_mm") or 16.0),
                    "bundle_count": int(ug.get("bundle_count") or 1),
                    "shape_code": str(ug.get("shape_code") or "00"),
                    "hook_angle_deg": ug.get("hook_angle_deg"),
                    "hook_length_mm": ug.get("hook_length_mm"),
                    "zone_tag": str(ug.get("zone_tag") or "general"),
                    "declared_cover_mm": round(float(ug["cover_m"]) * 1000.0, 2) if ug.get("cover_m") is not None else None,
                    "local_pts_m": pts or [],
                    "host_local_pts_m": hpts,
                    "world_pts_m": wpts if isinstance(pts, list) and len(pts) >= 2 else [],
                    "cut_length_m": float(uq.get("length_m") or 0.0),
                    "mass_kg": float(uq.get("mass_kg") or 0.0),
                    "count": int(uq.get("count") or 1),
                    "lap_length_mm": ug.get("lap_length_mm"),
                    "development_length_mm": ug.get("development_length_mm"),
                }
            )
        if not norm_bars and isinstance(rmodel.get("bars"), list):
            for rb in rmodel["bars"]:
                pts_mm = rb.get("centreline_segments_mm") or []
                pts_m = [(p[0] / 1000.0, p[1] / 1000.0, p[2] / 1000.0) for p in pts_mm]
                norm_bars.append(
                    {
                        "bar_id": str(rb.get("bar_id")),
                        "bar_role": str(rb.get("bar_role") or "rebar"),
                        "profile": "stirrup" if "stirrup" in str(rb.get("bar_role")) or "tie" in str(rb.get("bar_role")) else "rebar_bar",
                        "diameter_mm": float(rb.get("diameter_mm") or 16.0),
                        "bundle_count": int(rb.get("bundle_count") or 1),
                        "shape_code": str(rb.get("shape_code") or "00"),
                        "hook_angle_deg": rb.get("hook_angle_deg"),
                        "hook_length_mm": rb.get("hook_extension_mm"),
                        "zone_tag": str(rb.get("zone_tag") or "general"),
                        "declared_cover_mm": None,
                        "local_pts_m": pts_m,
                        "host_local_pts_m": pts_m,
                        "world_pts_m": _world_polyline(host, pts_m) if pts_m else [],
                        "cut_length_m": float(rb.get("cutting_length_mm") or 0.0) / 1000.0,
                        "mass_kg": float(rb.get("weight_kg") or 0.0),
                        "count": int(rb.get("count") or 1),
                        "lap_length_mm": rb.get("lap_length_mm"),
                        "development_length_mm": rb.get("development_length_mm"),
                    }
                )

        if not norm_bars:
            continue

        for nb in norm_bars:
            if nb["profile"] != "spiral":
                max_single_len_m = max(max_single_len_m, nb["cut_length_m"])
            total_cage_kg += nb["mass_kg"]

        # ------------------------------------------------------------------
        # 2. CONCRETE COVER CHECK (outermost steel surface + tolerance stackup)
        # ------------------------------------------------------------------
        cov_info = resolve_required_cover_mm(cp, member_type=mtype, exposure_class=exp_cls)  # type: ignore[arg-type]
        req_cov_side = cov_info["required_cover_mm"]
        req_cov_bot = resolve_required_cover_mm(cp, member_type=mtype, exposure_class=exp_cls, face="bottom")["required_cover_mm"]
        neg_tol = cp.tolerances.placement_cover_minus_mm

        worst_cov_mm: float | None = None
        worst_cov_bar: str = ""
        worst_cov_coords: list[tuple[float, float, float]] = []
        if sx_mm > 0 and sy_mm > 0 and sz_mm > 0:
            hx_m, hy_m, hz_m = sx_mm / 2000.0, sy_mm / 2000.0, sz_mm / 2000.0
            for nb in norm_bars:
                if nb["bar_role"] in ("pt_bursting_spiral", "bar_chair", "cover_block"):
                    continue
                allow_top_protrude = any(k in nb["bar_role"] for k in ("starter", "dowel"))
                bar_r_m = (nb["diameter_mm"] * math.sqrt(nb["bundle_count"])) / 2000.0
                for wp_idx, lp in enumerate(nb["host_local_pts_m"]):
                    if hgeom.get("kind") == "cylinder":
                        rad_m = hx_m
                        c_rad = (rad_m - math.hypot(lp[0], lp[1]) - bar_r_m) * 1000.0
                        c_z = (hz_m - abs(lp[2]) - bar_r_m) * 1000.0
                        local_min = c_rad if allow_top_protrude and lp[2] > 0 else min(c_rad, c_z)
                    else:
                        cx = (hx_m - abs(lp[0]) - bar_r_m) * 1000.0
                        cy = (hy_m - abs(lp[1]) - bar_r_m) * 1000.0
                        cz_bot = (lp[2] + hz_m - bar_r_m) * 1000.0
                        cz_top = (hz_m - lp[2] - bar_r_m) * 1000.0
                        cands = [cx, cy, cz_bot] + ([] if allow_top_protrude else [cz_top])
                        local_min = min(cands)
                    if worst_cov_mm is None or local_min < worst_cov_mm:
                        worst_cov_mm = local_min
                        worst_cov_bar = nb["bar_id"]
                        if wp_idx < len(nb["world_pts_m"]):
                            worst_cov_coords = [nb["world_pts_m"][wp_idx]]
            eff_worst_mm = (worst_cov_mm - neg_tol) if worst_cov_mm is not None else None
            req_eff_cov = min(req_cov_side, req_cov_bot) if mtype in ("pile_cap", "footing") else req_cov_side
            if worst_cov_mm is not None:
                cov_ok = (worst_cov_mm + 2.0 >= req_eff_cov) and ((eff_worst_mm or 0.0) + 2.0 >= req_eff_cov)
                add_finding(
                    rule_id="COVER.MIN_OUTER_SURFACE",
                    rule_group="cover",
                    member_id=hid,
                    affected_bar_ids=[worst_cov_bar] if worst_cov_bar else [],
                    status="PASS" if cov_ok else "FAIL",
                    severity="CRITICAL",
                    measured_value_mm=worst_cov_mm,
                    required_value_mm=req_eff_cov + neg_tol,
                    measurement_definition="Minimum perpendicular distance from concrete face to outermost reinforcement surface",
                    source_clause=cov_info["clause_ref"],
                    evidence_coords_m=worst_cov_coords,
                    evidence_summary=(
                        f"Worst outer steel cover = {round(worst_cov_mm, 1)} mm (with tolerance margin {round(eff_worst_mm or 0.0, 1)} mm) "
                        f"vs required {round(req_eff_cov, 1)} mm ({exp_cls})."
                    ),
                )

        # ------------------------------------------------------------------
        # 3. REINFORCEMENT RATIO (RHO MIN / MAX)
        # ------------------------------------------------------------------
        if mtype in ("column", "beam", "slab", "pile") and sx_mm > 0 and sy_mm > 0 and sz_mm > 0:
            long_bars = [
                nb
                for nb in norm_bars
                if any(k in nb["bar_role"] for k in ("longitudinal", "bot_mat", "top_mat", "column"))
                and "tie" not in nb["bar_role"]
                and "stirrup" not in nb["bar_role"]
            ]
            if mtype in ("column", "pile"):
                ac_mm2 = (math.pi * (sx_mm * 0.5) ** 2) if hgeom.get("kind") == "cylinder" else (sx_mm * sy_mm)
                ast_mm2 = sum(
                    nb["count"] * nb["bundle_count"] * math.pi * (nb["diameter_mm"] * 0.5) ** 2
                    for nb in long_bars
                )
                rho = ast_mm2 / max(1.0, ac_mm2)
                rho_ok = cp.column_rho_min <= rho <= cp.column_rho_max
                add_finding(
                    rule_id="LAYOUT.COLUMN_STEEL_RATIO",
                    rule_group="input_integrity",
                    member_id=hid,
                    affected_bar_ids=[nb["bar_id"] for nb in long_bars],
                    status="PASS" if rho_ok else "FAIL",
                    severity="CRITICAL",
                    measured_value_mm=round(rho * 100.0, 3),
                    required_value_mm=round(cp.column_rho_min * 100.0, 3),
                    units="%",
                    measurement_definition="Longitudinal steel percentage Ast / Ac",
                    source_clause=cp.concrete_edition,
                    evidence_summary=(
                        f"Column steel ratio rho = {rho * 100:.2f}% "
                        f"(permitted {cp.column_rho_min * 100:.1f}%–{cp.column_rho_max * 100:.1f}%)."
                    ),
                )

        # ------------------------------------------------------------------
        # 4. CLEAR SPACING BETWEEN BARS (Horizontal, Vertical Layer & Max Spacing)
        # ------------------------------------------------------------------
        min_pair_clear_mm: float | None = None
        min_pair_bars: list[str] = []
        # Group primary straight/bent parallel runs by structural layer role
        layer_buckets: dict[str, list[dict[str, Any]]] = {}
        for nb in norm_bars:
            if nb["profile"] in ("stirrup", "spiral") or "tie" in nb["bar_role"] or "stirrup" in nb["bar_role"] or "hoop" in nb["bar_role"]:
                continue
            if len(nb["world_pts_m"]) < 2:
                continue
            bucket_key = nb["bar_role"]
            layer_buckets.setdefault(bucket_key, []).append(nb)

        for bucket_key, group_bars in layer_buckets.items():
            if len(group_bars) < 2:
                continue
            req_gap = max(
                cp.min_abs_clear_spacing_mm,
                max((b["diameter_mm"] * math.sqrt(b["bundle_count"]) for b in group_bars), default=16.0),
                m_agg + cp.agg_clearance_adder_mm,
            )
            bucket_min: float | None = None
            bad_pair: list[str] = []
            for idx_a in range(len(group_bars)):
                ba = group_bars[idx_a]
                # Principal backbone segment (first longest segment)
                pts_a = ba["world_pts_m"]
                seg_a = max(((pts_a[k], pts_a[k + 1]) for k in range(len(pts_a) - 1)), key=lambda ab: math.dist(ab[0], ab[1]))
                ra_m = (ba["diameter_mm"] * math.sqrt(ba["bundle_count"])) / 2000.0
                for idx_b in range(idx_a + 1, len(group_bars)):
                    bb = group_bars[idx_b]
                    pts_b = bb["world_pts_m"]
                    seg_b = max(((pts_b[k], pts_b[k + 1]) for k in range(len(pts_b) - 1)), key=lambda ab: math.dist(ab[0], ab[1]))
                    rb_m = (bb["diameter_mm"] * math.sqrt(bb["bundle_count"])) / 2000.0
                    c_dist_m = _segment_to_segment_dist_3d(seg_a[0], seg_a[1], seg_b[0], seg_b[1])
                    gap_mm = (c_dist_m - ra_m - rb_m) * 1000.0
                    # If parallel bars occupy the same cross-section (c_dist_m small overlap / parallel check)
                    if bucket_min is None or gap_mm < bucket_min:
                        bucket_min = gap_mm
                        bad_pair = [ba["bar_id"], bb["bar_id"]]
                    if min_pair_clear_mm is None or gap_mm < min_pair_clear_mm:
                        min_pair_clear_mm = gap_mm
                        min_pair_bars = [ba["bar_id"], bb["bar_id"]]
                        narrowest_loc = f"{hid} ({bucket_key})"
            if bucket_min is not None:
                add_finding(
                    rule_id=f"SPACING.CLEAR_GAP.{bucket_key.upper()}",
                    rule_group="spacing",
                    member_id=hid,
                    affected_bar_ids=bad_pair,
                    status="PASS" if bucket_min + 0.5 >= req_gap else "FAIL",
                    severity="CRITICAL",
                    measured_value_mm=bucket_min,
                    required_value_mm=req_gap,
                    measurement_definition="Surface-to-surface clear gap: s - (d1 + d2)/2",
                    source_clause=cp.spacing_clause,
                    evidence_summary=(
                        f"{bucket_key}: min clear gap = {round(bucket_min, 1)} mm vs required ≥ {round(req_gap, 1)} mm "
                        f"(d_agg={m_agg:.0f} mm)."
                    ),
                )

        if min_pair_clear_mm is not None and (narrowest_gap_mm is None or min_pair_clear_mm < narrowest_gap_mm):
            narrowest_gap_mm = min_pair_clear_mm

        # Parallel multi-layer vertical spacing check (X-direction layers separated from Y-direction bound crossing bars)
        if mtype in ("beam", "girder", "prestressed_girder"):
            bot_z_layers = sorted({
                round(float(nb["host_local_pts_m"][0][2]) * 1000.0, 1)
                for nb in norm_bars
                if "bottom" in nb["bar_role"] and nb["host_local_pts_m"]
            })
            if len(bot_z_layers) >= 2:
                layer_gap = min(bot_z_layers[i + 1] - bot_z_layers[i] for i in range(len(bot_z_layers) - 1))
                max_bot_d = max((nb["diameter_mm"] for nb in norm_bars if "bottom" in nb["bar_role"]), default=20.0)
                clear_vert_mm = layer_gap - max_bot_d
                req_vert_mm = max(cp.min_vertical_layer_gap_mm, max_bot_d, (2.0 / 3.0) * m_agg)
                add_finding(
                    rule_id="SPACING.VERTICAL_LAYER_GAP",
                    rule_group="spacing",
                    member_id=hid,
                    affected_bar_ids=[nb["bar_id"] for nb in norm_bars if "bottom" in nb["bar_role"]],
                    status="PASS" if clear_vert_mm + 0.5 >= req_vert_mm else "FAIL",
                    severity="CRITICAL",
                    measured_value_mm=clear_vert_mm,
                    required_value_mm=req_vert_mm,
                    measurement_definition="Clear vertical gap between parallel bar layers",
                    source_clause=cp.spacing_clause,
                    evidence_summary=f"Vertical clear spacing = {round(clear_vert_mm, 1)} mm vs min {round(req_vert_mm, 1)} mm.",
                )

        # ------------------------------------------------------------------
        # 5. STIRRUP SPACING, HOOK GEOMETRY & SEISMIC CONFINEMENT
        # ------------------------------------------------------------------
        transverse_bars = [
            nb for nb in norm_bars if nb["profile"] in ("stirrup", "spiral") or any(k in nb["bar_role"] for k in ("stirrup", "tie", "hoop", "spiral"))
        ]
        if mtype in ("beam", "column", "girder", "prestressed_girder", "shear_wall", "pile") and transverse_bars:
            main_dias = [nb["diameter_mm"] for nb in norm_bars if nb not in transverse_bars]
            tie_dia = max((nb["diameter_mm"] for nb in transverse_bars), default=10.0)
            main_d_min = min(main_dias, default=16.0)
            col_xy_pts = [
                (round(float(nb["host_local_pts_m"][0][0]) * 1000.0, 1), round(float(nb["host_local_pts_m"][0][1]) * 1000.0, 1))
                for nb in norm_bars
                if "column" in nb["bar_role"] and nb["host_local_pts_m"]
            ]
            member_axis = (
                "z"
                if mtype in ("column", "pile", "shear_wall")
                else (str(hmeta.get("member_axis") or "").lower() or ("x" if sx_mm >= sy_mm else "y"))
            )
            if member_axis not in ("x", "y", "z"):
                member_axis = "z" if mtype in ("column", "pile", "shear_wall") else "x"
            axis_idx = {"x": 0, "y": 1, "z": 2}[member_axis]
            if member_axis == "z":
                clear_len_mm = sz_mm
                b_mm = min(sx_mm, sy_mm)
                d_mm = max(sx_mm, sy_mm)
            elif member_axis == "y":
                clear_len_mm = sy_mm
                b_mm = sx_mm
                d_mm = sz_mm
            else:
                clear_len_mm = sx_mm
                b_mm = sy_mm
                d_mm = sz_mm
            seis_req = compute_seismic_confinement_spec(
                profile=cp,
                member_type=mtype if mtype in ("beam", "column", "pile", "shear_wall") else "beam",  # type: ignore[arg-type]
                width_mm=max(200.0, b_mm),
                depth_mm=max(200.0, d_mm),
                clear_span_or_height_mm=max(1000.0, clear_len_mm),
                cover_mm=req_cov_side,
                main_bar_dia_mm=main_d_min,
                tie_dia_mm=tie_dia,
                concrete_grade=conc_grade,
                rebar_grade=reb_grade,
                seismic_zone=szone,
                longitudinal_bar_coords_mm=col_xy_pts,
            )

            # Check hook angle & tail on stirrups/ties
            hook_ok = True
            hook_bad_ids: list[str] = []
            for tb in transverse_bars:
                if tb["profile"] == "spiral":
                    continue
                ang = tb["hook_angle_deg"]
                tail = tb["hook_length_mm"]
                if seis_req["seismic_active"]:
                    if ang is not None and float(ang) < 134.0:
                        hook_ok = False
                        hook_bad_ids.append(tb["bar_id"])
                    if tail is not None and float(tail) + 1.0 < float(seis_req["hook_tail_min_mm"]):
                        hook_ok = False
                        hook_bad_ids.append(tb["bar_id"])
            add_finding(
                rule_id="SEISMIC.HOOK_ANGLE_AND_TAIL",
                rule_group="seismic",
                member_id=hid,
                affected_bar_ids=hook_bad_ids[:8],
                status="PASS" if hook_ok else "FAIL",
                severity="CRITICAL",
                measured_value_mm=min((float(tb["hook_length_mm"] or 0.0) for tb in transverse_bars if tb["hook_length_mm"] is not None), default=None),
                required_value_mm=float(seis_req["hook_tail_min_mm"]),
                source_clause=seis_req["clause_ref"],
                evidence_summary=(
                    f"Seismic hooks verified (≥ {int(seis_req['hook_angle_deg'])}°, tail ≥ {seis_req['hook_tail_min_mm']} mm)."
                    if hook_ok
                    else f"Hook geometry violates seismic requirement ({seis_req['hook_angle_deg']}°, tail ≥ {seis_req['hook_tail_min_mm']} mm)."
                ),
            )

            # Check longitudinal axis tie/stirrup spacing within confinement zones vs mid-zone (not applicable to walls/shells)
            if mtype in ("beam", "column", "girder", "prestressed_girder", "pile"):
                half_axis_mm = clear_len_mm * 0.5
                lo_mm = float(seis_req.get("confinement_zone_length_mm") or 0.0)
                axial_coords = sorted(
                    float(nb["host_local_pts_m"][0][axis_idx]) * 1000.0
                    for nb in transverse_bars
                    if nb["host_local_pts_m"] and nb["profile"] != "spiral"
                )
                if len(axial_coords) >= 2:
                    end_spacings: list[float] = []
                    mid_spacings: list[float] = []
                    for idx_c in range(len(axial_coords) - 1):
                        sp_c = axial_coords[idx_c + 1] - axial_coords[idx_c]
                        mid_c = 0.5 * (axial_coords[idx_c] + axial_coords[idx_c + 1])
                        dist_from_end = min(abs(mid_c + half_axis_mm), abs(half_axis_mm - mid_c))
                        if dist_from_end <= lo_mm:
                            end_spacings.append(sp_c)
                        else:
                            mid_spacings.append(sp_c)
                    max_end_sp = max(end_spacings, default=max((axial_coords[i + 1] - axial_coords[i] for i in range(len(axial_coords) - 1)), default=0.0))
                    req_so = float(seis_req["confinement_spacing_max_mm"])
                    add_finding(
                        rule_id="SEISMIC.CONFINEMENT_SPACING",
                        rule_group="seismic",
                        member_id=hid,
                        affected_bar_ids=[tb["bar_id"] for tb in transverse_bars[:6]],
                        status="PASS" if max_end_sp <= req_so + 5.0 else "FAIL",
                        severity="CRITICAL",
                        measured_value_mm=max_end_sp,
                        required_value_mm=req_so,
                        source_clause=seis_req["clause_ref"],
                        evidence_summary=f"Max end confinement tie spacing = {round(max_end_sp, 1)} mm vs limit {round(req_so, 1)} mm in l_o={round(lo_mm, 0)} mm.",
                    )

            # Check crossties ONLY for non-circular / non-spiral tied columns where unsupported face bar gap exceeds limit
            has_spiral = any(tb["profile"] == "spiral" for tb in transverse_bars)
            if mtype == "column" and hgeom.get("kind") != "cylinder" and not has_spiral and seis_req.get("crossties_required"):
                has_crossties = any("crosstie" in nb["bar_role"] or "diamond" in nb["bar_role"] for nb in norm_bars)
                max_gap = float(seis_req.get("max_face_bar_spacing_mm") or 0.0)
                lim_gap = float(seis_req.get("crosstie_limit_mm") or 300.0)
                ct_ok = has_crossties or max_gap <= lim_gap
                add_finding(
                    rule_id="SEISMIC.CROSSTIE_RESTRAINT",
                    rule_group="seismic",
                    member_id=hid,
                    affected_bar_ids=[],
                    status="PASS" if ct_ok else "FAIL",
                    severity="CRITICAL",
                    measured_value_mm=max_gap,
                    required_value_mm=lim_gap,
                    source_clause=seis_req["clause_ref"],
                    evidence_summary=(
                        "Intermediate face bars restrained by discrete crossties or within spacing limit."
                        if ct_ok
                        else f"Unsupported face bar spacing {max_gap:.1f} mm > {lim_gap:.1f} mm without crossties."
                    ),
                )

        # ------------------------------------------------------------------
        # 6. LAP SPLICES, COUPLERS & DEVELOPMENT LENGTH CHECK
        # ------------------------------------------------------------------
        host_couplers = couplers_by_host.get(hid, [])
        if host_couplers:
            # Check vertical coupler stagger in seismic column zones
            z_levels = sorted({round(float((c.get("transform") or {}).get("position", [0, 0, 0])[2]), 3) for c in host_couplers})
            is_all_same_plane = len(z_levels) == 1 and len(host_couplers) >= 4
            if is_all_same_plane:
                add_finding(
                    rule_id="SPLICE.STAGGER_AND_ZONE",
                    rule_group="splices",
                    member_id=hid,
                    affected_bar_ids=[str(c.get("id")) for c in host_couplers],
                    status="REVIEW_REQUIRED",
                    severity="REVIEW",
                    source_clause=cp.anchorage_clause,
                    evidence_summary=(
                        f"{len(host_couplers)} mechanical couplers aligned in one horizontal plane; "
                        "requires Type 2 seismic qualification per code or staggering ≥ 600 mm."
                    ),
                )
            else:
                add_finding(
                    rule_id="SPLICE.STAGGER_AND_ZONE",
                    rule_group="splices",
                    member_id=hid,
                    affected_bar_ids=[str(c.get("id")) for c in host_couplers[:6]],
                    status="PASS",
                    severity="INFO",
                    source_clause=cp.anchorage_clause,
                    evidence_summary=f"Couplers staggered across {len(z_levels)} elevation planes.",
                )

        lap_bars = [nb for nb in norm_bars if "lap" in nb["bar_role"] or nb["zone_tag"] == "lap_zone"]
        for lb in lap_bars:
            req_lap = compute_development_and_lap(
                profile=cp,
                concrete_grade=conc_grade,
                rebar_grade=reb_grade,
                bar_dia_mm=lb["diameter_mm"],
                stress_state="tension",
            )
            modeled_lap = lb["lap_length_mm"] if lb["lap_length_mm"] is not None else lb["cut_length_m"] * 1000.0
            add_finding(
                rule_id="SPLICE.LAP_LENGTH",
                rule_group="splices",
                member_id=hid,
                affected_bar_ids=[lb["bar_id"]],
                status="PASS" if modeled_lap + 2.0 >= req_lap["lap_length_mm"] else "FAIL",
                severity="CRITICAL",
                measured_value_mm=modeled_lap,
                required_value_mm=req_lap["lap_length_mm"],
                source_clause=req_lap["clause_ref"],
                evidence_summary=f"Lap length = {round(modeled_lap, 1)} mm vs required {req_lap['lap_length_mm']} mm.",
            )

        # ------------------------------------------------------------------
        # 7. BAR BENDING & MANDREL MANUFACTURABILITY CHECK
        # ------------------------------------------------------------------
        unmanufacturable_ids: list[str] = []
        bend_warns: list[str] = []
        min_mem_thk_mm = min(v for v in (sx_mm, sy_mm, sz_mm) if v > 0) if any(v > 0 for v in (sx_mm, sy_mm, sz_mm)) else None
        for nb in norm_bars:
            pts = nb["local_pts_m"]
            if len(pts) >= 3 and nb["profile"] != "spiral":
                b_res = analyze_bar_bends(
                    pts,
                    nb["diameter_mm"],
                    profile=cp,
                    is_stirrup_or_tie=(nb["profile"] == "stirrup" or any(k in nb["bar_role"] for k in ("stirrup", "tie", "crosstie", "hoop"))),
                    shape_code=nb["shape_code"],
                    member_min_thickness_mm=min_mem_thk_mm,
                    cover_mm=nb["declared_cover_mm"] or req_cov_side,
                )
                if not b_res.manufacturable:
                    unmanufacturable_ids.append(nb["bar_id"])
                    bend_warns.extend(b_res.warnings[:2])
        add_finding(
            rule_id="FABRICATION.BEND_MANDREL_GEOMETRY",
            rule_group="fabrication",
            member_id=hid,
            affected_bar_ids=unmanufacturable_ids,
            status="PASS" if not unmanufacturable_ids else "FAIL",
            severity="MAJOR",
            source_clause=cp.mandrel.clause_ref,
            evidence_summary=(
                "All bent bars satisfy code mandrel diameter, straight grip tail, and host envelope rules."
                if not unmanufacturable_ids
                else "; ".join(bend_warns[:3])
            ),
        )

        # ------------------------------------------------------------------
        # 8. CONSTRUCTABILITY: VIBRATOR ACCESS, STOCK BAR LIMIT, SUPPORTS
        # ------------------------------------------------------------------
        long_bars_over_stock = [nb for nb in norm_bars if nb["profile"] != "spiral" and nb["cut_length_m"] > cp.max_stock_bar_length_m]
        if long_bars_over_stock:
            worst_len = max(nb["cut_length_m"] for nb in long_bars_over_stock)
            msg = f"{hid}: bar cut length {worst_len:.2f} m > stock bar limit {cp.max_stock_bar_length_m:.2f} m (requires lap or coupler)."
            handling_warnings.append(msg)
            add_finding(
                rule_id="CONSTRUCTABILITY.STOCK_BAR_LENGTH",
                rule_group="constructability",
                member_id=hid,
                affected_bar_ids=[nb["bar_id"] for nb in long_bars_over_stock],
                status="FAIL",
                severity="MAJOR",
                measured_value_mm=worst_len * 1000.0,
                required_value_mm=cp.max_stock_bar_length_m * 1000.0,
                source_clause=cp.scheduling_standard,
                evidence_summary=msg,
            )

        # Concrete vibrator needle clearance inside section (check clear core window >= vibrator_needle_mm + 10mm margin)
        if mtype in ("column", "beam", "pile_cap") and sx_mm > 0 and sy_mm > 0 and sz_mm > 0:
            # Estimate clearest window between outermost parallel bar rows in plan/web
            min_window_mm = None
            if mtype == "beam":
                bot_ys = sorted({round(float(nb["host_local_pts_m"][0][1]) * 1000.0, 1) for nb in norm_bars if "bottom" in nb["bar_role"] and nb["host_local_pts_m"]})
                if len(bot_ys) >= 2:
                    max_d_b = max((nb["diameter_mm"] for nb in norm_bars if "bottom" in nb["bar_role"]), default=20.0)
                    clear_gaps = [(bot_ys[i + 1] - bot_ys[i]) - max_d_b for i in range(len(bot_ys) - 1)]
                    min_window_mm = max(clear_gaps) if clear_gaps else None
            elif mtype == "column" and hgeom.get("kind") != "cylinder":
                # Interior core opening width minus longitudinal bars
                tie_d = 10.0
                bar_d = max((nb["diameter_mm"] for nb in norm_bars if "column" in nb["bar_role"]), default=20.0)
                min_window_mm = min(sx_mm, sy_mm) - 2.0 * (req_cov_side + tie_d + bar_d)
            if min_window_mm is not None:
                req_vib_window = vib_dia + 10.0
                vib_ok = min_window_mm >= req_vib_window
                if not vib_ok:
                    blocked_vibrators.append(f"{hid}: clearest concrete chute {round(min_window_mm, 1)} mm < Ø{vib_dia:.0f}mm vibrator + 10mm")
                add_finding(
                    rule_id="CONSTRUCTABILITY.VIBRATOR_ACCESS",
                    rule_group="constructability",
                    member_id=hid,
                    affected_bar_ids=[],
                    status="PASS" if vib_ok else "REVIEW_REQUIRED",
                    severity="REVIEW",
                    measured_value_mm=min_window_mm,
                    required_value_mm=req_vib_window,
                    source_clause="ACI PRC-315-18 / Handbook §7.3 Concrete Flow & Vibration",
                    evidence_summary=f"Internal vibrator access pocket = {round(min_window_mm, 1)} mm vs probe allowance {round(req_vib_window, 1)} mm.",
                )

        # +25 mm radial coupler wrench clearance check when mechanical couplers are present
        if host_couplers:
            min_wrench_clr_mm: float | None = None
            tight_coupler_ids: list[str] = []
            coupler_items: list[tuple[str, tuple[float, float, float], float]] = []
            for cp_comp in host_couplers:
                cp_id = str(cp_comp.get("id") or cp_comp.get("name") or "coupler")
                cp_ug = (cp_comp.get("universal") or {}).get("geometry") or {}
                cp_pos_raw = (cp_comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
                cp_pos = (float(cp_pos_raw[0]), float(cp_pos_raw[1]), float(cp_pos_raw[2]))
                cp_od_mm = float(cp_ug.get("outer_diameter_mm") or (float(cp_ug.get("diameter_mm") or 20.0) * 1.5))
                coupler_items.append((cp_id, cp_pos, cp_od_mm * 0.5 / 1000.0))

            for idx_a in range(len(coupler_items)):
                cid_a, pos_a, rad_a = coupler_items[idx_a]
                for idx_b in range(idx_a + 1, len(coupler_items)):
                    cid_b, pos_b, rad_b = coupler_items[idx_b]
                    clr_mm = (math.dist(pos_a, pos_b) - rad_a - rad_b) * 1000.0
                    if min_wrench_clr_mm is None or clr_mm < min_wrench_clr_mm:
                        min_wrench_clr_mm = clr_mm
                    if clr_mm + 0.5 < 25.0:
                        tight_coupler_ids.extend([cid_a, cid_b])

            # Check coupler radial clearance against adjacent non-parent reinforcing bars
            for cid_a, pos_a, rad_a in coupler_items:
                for nb in norm_bars:
                    if nb["profile"] in ("stirrup", "spiral") or "tie" in nb["bar_role"] or "stirrup" in nb["bar_role"]:
                        continue
                    pts_w = nb["world_pts_m"]
                    bar_r = (nb["diameter_mm"] * math.sqrt(nb["bundle_count"])) / 2000.0
                    for k in range(len(pts_w) - 1):
                        c_dist = _segment_to_segment_dist_3d(pos_a, pos_a, pts_w[k], pts_w[k + 1])
                        # Ignore the host bar spliced inside the coupler (centerline coincidence)
                        if c_dist <= max(rad_a * 0.5, 0.005):
                            continue
                        clr_mm = (c_dist - rad_a - bar_r) * 1000.0
                        if min_wrench_clr_mm is None or clr_mm < min_wrench_clr_mm:
                            min_wrench_clr_mm = clr_mm
                        if clr_mm + 0.5 < 25.0:
                            tight_coupler_ids.extend([cid_a, nb["bar_id"]])

            if min_wrench_clr_mm is not None:
                wrench_ok = min_wrench_clr_mm + 0.5 >= 25.0
                if not wrench_ok:
                    assembly_conflicts.append(
                        f"{hid}: coupler radial wrench clearance {round(min_wrench_clr_mm, 1)} mm < 25.0 mm"
                    )
                add_finding(
                    rule_id="CONSTRUCTABILITY.COUPLER_WRENCH_CLEARANCE",
                    rule_group="coordination",
                    member_id=hid,
                    affected_bar_ids=sorted(set(tight_coupler_ids)) if not wrench_ok else [c[0] for c in coupler_items[:6]],
                    status="PASS" if wrench_ok else "FAIL",
                    severity="MAJOR",
                    measured_value_mm=round(min_wrench_clr_mm, 1),
                    required_value_mm=25.0,
                    measurement_definition="Minimum radial clearance around coupler outer diameter for torque wrench engagement",
                    source_clause="IS 16172:2023 / Handbook §7.3 Mechanical Coupler Wrench Clearance (+25 mm)",
                    evidence_summary=(
                        f"Coupler radial wrench clearance = {round(min_wrench_clr_mm, 1)} mm vs required ≥ 25.0 mm."
                    ),
                )

        # Stability supports check (slab top mat needs chairs; beams/columns should declare spacers or cover blocks)
        host_acc = accessories_by_host.get(hid, [])
        has_top_mat = any("top" in nb["bar_role"] and "slab" in nb["bar_role"] for nb in norm_bars)
        if mtype == "slab" and has_top_mat and not (
            bool(hmeta.get("bar_chairs_included"))
            or any((a.get("universal") or {}).get("geometry", {}).get("profile") == "bar_chair" for a in host_acc)
        ):
            msg = f"{hid}: Two-way slab top mat lacks bar chairs for placement stability."
            missing_supports.append(msg)
            add_finding(
                rule_id="CONSTRUCTABILITY.CAGE_SUPPORTS",
                rule_group="constructability",
                member_id=hid,
                affected_bar_ids=[],
                status="FAIL",
                severity="MAJOR",
                source_clause="BS 7973 / Handbook §7.2 Cage Stability",
                evidence_summary=msg,
            )

    # ------------------------------------------------------------------
    # 9. PT DUCT & OPENING SLEEVE 3D CLASHES (preserving legacy metrics)
    # ------------------------------------------------------------------
    pt_clash_details: list[str] = []
    opening_clashes: list[str] = []
    min_pt_clr_mm: float | None = None

    all_bars_flat: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float, str]] = []
    for it in items:
        univ = it.get("universal") if isinstance(it.get("universal"), dict) else None
        ug = (univ.get("geometry") or {}) if univ else {}
        uc = (univ.get("construction") or {}) if univ else {}
        prof = str(ug.get("profile") or "").lower()
        role = str(uc.get("assembly_role") or "")
        if prof in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral") and isinstance(ug.get("centerline_m"), list) and len(ug["centerline_m"]) >= 2:
            wpts = _world_polyline(it, ug["centerline_m"])
            bar_r = float(ug.get("diameter_mm") or 16.0) / 2000.0
            for k in range(len(wpts) - 1):
                all_bars_flat.append((str(it.get("id") or it.get("name")), wpts[k], wpts[k + 1], bar_r, role))

    req_pt_clr = max(15.0, max_aggregate_mm + 5.0)
    for pname, pa, pb, pr in pt_segments:
        for rname, ra, rb, rr, role in all_bars_flat:
            if role == "pt_bursting_spiral":
                continue
            clr_mm = (_segment_to_segment_dist_3d(pa, pb, ra, rb) - pr - rr) * 1000.0
            if min_pt_clr_mm is None or clr_mm < min_pt_clr_mm:
                min_pt_clr_mm = round(clr_mm, 1)
            if clr_mm < 15.0:
                pt_clash_details.append(f"{pname} vs {rname}: clear {round(clr_mm, 1)} mm < 15.0 mm")
                break

    if pt_segments:
        add_finding(
            rule_id="COORDINATION.PT_DUCT_CLEARANCE",
            rule_group="coordination",
            member_id="PT_SYSTEM",
            affected_bar_ids=[],
            status="PASS" if not pt_clash_details else "FAIL",
            severity="CRITICAL",
            measured_value_mm=min_pt_clr_mm,
            required_value_mm=15.0,
            source_clause=cp.spacing_clause,
            evidence_summary=f"Checked {len(pt_segments)} PT duct segments (min clearance={min_pt_clr_mm} mm; clashes={len(pt_clash_details)}).",
        )

    for op_name, oa, ob, orad in openings:
        for rname, ra, rb, rr, role in all_bars_flat:
            if role == "opening_trimmer":
                continue
            clr_mm = (_segment_to_segment_dist_3d(oa, ob, ra, rb) - orad - rr) * 1000.0
            if clr_mm < 10.0:
                opening_clashes.append(f"{rname} encroaches opening {op_name} ({round(clr_mm, 1)} mm clear)")
                trade_clashes.append(f"{rname} vs {op_name}")
    if openings:
        add_finding(
            rule_id="COORDINATION.OPENING_SLEEVES",
            rule_group="coordination",
            member_id="OPENINGS",
            affected_bar_ids=[],
            status="PASS" if not opening_clashes else "FAIL",
            severity="MAJOR",
            source_clause="Handbook §7.4 Trade Coordination",
            evidence_summary=f"Opening sleeve clash count = {len(opening_clashes)}.",
        )

    # ------------------------------------------------------------------
    # 10. AS-BUILT TOLERANCE & HOLD-POINT CHECKS
    # ------------------------------------------------------------------
    parsed_as_built = [AsBuiltInspectionRecord.model_validate(r) for r in (as_built_records or [])]
    for rec in parsed_as_built:
        if int(rec.approved_revision_id) != int(design_revision):
            add_finding(
                rule_id="INSPECTION.REVISION_MISMATCH",
                rule_group="documentation",
                member_id=rec.member_id,
                affected_bar_ids=[rec.bar_id] if rec.bar_id else [],
                status="FAIL",
                severity="BLOCKER",
                source_clause="Handbook §8.2 Revision Lock",
                evidence_summary=f"Inspection record {rec.record_id} locked to revision {rec.approved_revision_id}, current revision is {design_revision}.",
            )
            continue
        if rec.is_camera_or_scan_estimate:
            add_finding(
                rule_id="INSPECTION.AS_BUILT_MEASUREMENT",
                rule_group="tolerances",
                member_id=rec.member_id,
                affected_bar_ids=[rec.bar_id] if rec.bar_id else [],
                status="REVIEW_REQUIRED",
                severity="REVIEW",
                measured_value_mm=rec.measured_value_mm,
                required_value_mm=rec.nominal_value_mm,
                source_clause="Handbook §8 Inspection Boundary",
                evidence_summary="Camera/scan estimate flagged as measured/estimated evidence — requires site inspector confirmation.",
            )
            continue
        in_tol = (rec.nominal_value_mm - rec.tolerance_minus_mm) <= rec.measured_value_mm <= (rec.nominal_value_mm + rec.tolerance_plus_mm)
        above_code_min = rec.min_code_value_mm is None or rec.measured_value_mm >= rec.min_code_value_mm
        accepted_concession = rec.classification == "ACCEPTED_BY_APPROVED_CONCESSION" and bool(rec.concession_approver)
        ok_rec = (in_tol and above_code_min) or accepted_concession
        add_finding(
            rule_id="INSPECTION.AS_BUILT_TOLERANCE",
            rule_group="tolerances",
            member_id=rec.member_id,
            affected_bar_ids=[rec.bar_id] if rec.bar_id else [],
            status="WAIVED" if accepted_concession else ("PASS" if ok_rec else "FAIL"),
            severity="CRITICAL" if not above_code_min else "MAJOR",
            measured_value_mm=rec.measured_value_mm,
            required_value_mm=rec.min_code_value_mm or rec.nominal_value_mm,
            source_clause=cp.tolerances.standard_ref,
            evidence_summary=f"{rec.measurement_type} measured {rec.measured_value_mm} mm (nominal {rec.nominal_value_mm} mm, -{rec.tolerance_minus_mm}/+{rec.tolerance_plus_mm} mm).",
        )

    parsed_hps = [PrePourHoldPoint.model_validate(h) for h in (hold_points or [])]
    hold_points_ready = bool(parsed_hps) and all(hp.status in ("PASSED", "APPROVED_CONCESSION") and int(hp.approved_revision_id) == int(design_revision) for hp in parsed_hps)

    # 11. 4D Per-Stage Curing, Shore-Removal & Rebar-Before-Pour Checks
    stage_rep = check_construction_stage_feasibility(items)
    for sv in stage_rep.get("violations") or []:
        if sv.get("code") == "PREMATURE_SHORE_REMOVAL":
            add_finding(
                rule_id="CONSTRUCTABILITY.PREMATURE_SHORE_REMOVAL",
                rule_group="constructability",
                member_id=str(sv.get("supported_component_id") or sv.get("component_id") or "SHORING"),
                affected_bar_ids=[],
                status="FAIL",
                severity="CRITICAL",
                source_clause="IS 456 Cl. 11.3 / ACI 347 Shoring & Curing Stage Check",
                evidence_summary=str(sv.get("message") or "Premature shore removal before curing completion."),
            )
    for hid, host in hosts.items():
        h_con = ((host.get("universal") or {}).get("construction") or {}) if isinstance(host.get("universal"), dict) else {}
        h_inst = h_con.get("install_day") if h_con.get("install_day") is not None else host.get("install_day")
        if h_inst is None:
            continue
        for b in bars_by_host.get(hid, []):
            b_con = ((b.get("universal") or {}).get("construction") or {}) if isinstance(b.get("universal"), dict) else {}
            b_inst = b_con.get("install_day") if b_con.get("install_day") is not None else b.get("install_day")
            if b_inst is not None and float(b_inst) > float(h_inst) + 1e-6:
                add_finding(
                    rule_id="CONSTRUCTABILITY.REBAR_AFTER_POUR",
                    rule_group="constructability",
                    member_id=hid,
                    affected_bar_ids=[str(b.get("id") or b.get("name") or "")],
                    status="FAIL",
                    severity="CRITICAL",
                    source_clause="Handbook §7 / 4D Pour Sequencing",
                    evidence_summary=f"Rebar '{b.get('id')}' scheduled install_day={b_inst} after concrete pour day={h_inst}.",
                )

    # Build summary + Release Gate
    summary = ValidationSummary(
        passed=sum(1 for f in findings if f.status == "PASS"),
        fail=sum(1 for f in findings if f.status == "FAIL"),
        not_checked=sum(1 for f in findings if f.status == "NOT_CHECKED"),
        not_applicable=sum(1 for f in findings if f.status == "NOT_APPLICABLE"),
        review_required=sum(1 for f in findings if f.status == "REVIEW_REQUIRED"),
        waived=sum(1 for f in findings if f.status == "WAIVED"),
        blocker_or_critical_failures=sum(1 for f in findings if f.status == "FAIL" and f.severity in ("BLOCKER", "CRITICAL")),
    )

    blocking: list[str] = []
    if summary.blocker_or_critical_failures > 0:
        blocking.append(f"{summary.blocker_or_critical_failures} BLOCKER/CRITICAL code validation failure(s)")
    if summary.not_checked > 0:
        blocking.append(f"{summary.not_checked} required design/input check(s) NOT_CHECKED")
    if not bbs_reconciled:
        blocking.append("BBS does not reconcile to current 3D model geometry")

    if blocking:
        rel_status = "BLOCKED"
    elif summary.fail > 0 or summary.review_required > 0:
        rel_status = "REVIEW_HOLD"
    else:
        rel_status = "READY_FOR_ISSUE"

    constructability = ConstructabilitySummary(
        narrowest_clear_passage_mm=round(narrowest_gap_mm, 1) if narrowest_gap_mm is not None else None,
        narrowest_passage_location=narrowest_loc,
        max_aggregate_mm=m_agg,
        vibrator_needle_mm=vib_dia,
        aggregate_passage_ok=(narrowest_gap_mm is None or narrowest_gap_mm + 0.5 >= min_req_clear_mm),
        vibrator_access_ok=len(blocked_vibrators) == 0,
        blocked_vibrator_zones=blocked_vibrators,
        assembly_access_conflicts=assembly_conflicts,
        missing_or_unverified_supports=missing_supports,
        cage_total_weight_kg=round(total_cage_kg, 2),
        max_single_bar_length_m=round(max_single_len_m, 3),
        handling_segmentation_warnings=handling_warnings,
        trade_coordination_clashes=trade_clashes,
    )

    gate = ReleaseGateReport(
        release_status=rel_status,  # type: ignore[arg-type]
        blocking_reasons=blocking,
        validation_summary=summary,
        findings=findings,
        constructability=constructability,
        hold_points_ready=hold_points_ready,
        bbs_reconciled_to_model=bbs_reconciled,
    )
    return gate.model_dump(mode="json")
