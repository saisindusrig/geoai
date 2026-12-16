"""Code-Profiled Member Cage Integration & Component Explosion (Plan 02 / Handbook Layer 6).

Bridges full-structure builders (buildings, bridges, culverts, walls, pier caps) into the
Handbook-aligned reinforcement validation, Bar Bending Schedule (BBS), and detailing pipeline:
  - Builds parametric column/beam/pier-cap cages with strict Appendix A outermost-surface cover
  - Computes multi-code seismic confinement zones (lo, so, first tie <=50mm, 135-deg inward hooks, crossties)
  - Embeds full `ReinforcementMember` + `RebarInstance` traceability on every batched cage
  - Preserves legacy `build_batched_rebar_cage` compatibility (`batched_segments`, `rebar_bar_count=8`, `l_hooks_90`)
  - Supports exploding any hybrid cage into individually selectable `EditableModelComponent` bars
"""

from __future__ import annotations

import math
from typing import Any

from app.core.engineering_constants import REBAR_GRADES_MPA
from app.domain.rebar_detailing_schema import (
    CoverByFaceSpec,
    DesignIntentStatus,
    LocalCoordinateSystem,
    RebarInstance,
    ReinforcementMember,
    ToleranceEnvelope,
)
from app.domain.rebar_standards import (
    CodeProfile,
    resolve_code_profile,
    resolve_nominal_mass_kg_per_m,
    resolve_required_cover_mm,
)
from app.services.design.rebar_anchorage_seismic import (
    _concrete_fck_mpa,
    compute_development_and_lap,
    compute_seismic_confinement_spec,
)
from app.services.design.rebar_bend_geometry import analyze_bar_bends


def _rotate_xyz_deg(pt: tuple[float, float, float], rot_deg: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = pt
    rx, ry, rz = (math.radians(float(a)) for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    y1, z1 = y * cx - z * sx, y * sx + z * cx
    x2, z2 = x * cy + z1 * sy, -x * sy + z1 * cy
    x3, y3 = x2 * cz - y1 * sz, x2 * sz + y1 * cz
    return (x3, y3, z2)


def _infer_member_type(name: str, sx: float, sy: float, sz: float, explicit: str | None) -> str:
    if explicit:
        return explicit.lower()
    low = (name or "").lower()
    if any(k in low for k in ("col", "pier", "pedestal")) and "cap" not in low:
        return "column"
    if any(k in low for k in ("beam", "plinth", "pier_cap", "cap", "girder", "web")):
        return "beam"
    if any(k in low for k in ("wall", "core", "ret_stem")):
        return "shear_wall"
    if sz >= sx * 1.4 and sz >= sy * 1.4:
        return "column"
    if sx >= max(sy, sz) * 1.4 or sy >= max(sx, sz) * 1.4:
        return "beam"
    return "column"


def _infer_axis(sx: float, sy: float, sz: float, member_type: str) -> str:
    if member_type == "column":
        return "z"
    if sx >= sy and sx >= sz:
        return "x"
    if sy >= sx and sy >= sz:
        return "y"
    return "z"


def _station_positions(length_m: float, first_offset_m: float, lo_m: float, so_m: float, s_mid_m: float) -> list[tuple[float, str]]:
    """Generate sorted longitudinal hoop/stirrup station coordinates along [-L/2, +L/2] with confinement zones."""
    half = length_m * 0.5
    if half <= first_offset_m + 0.02:
        return [(0.0, "end_confinement_i")]
    s_start = -half + first_offset_m
    s_end = half - first_offset_m
    stations: list[tuple[float, str]] = []

    lo_eff = min(lo_m, length_m * 0.50)
    zone_i_end = min(0.0, s_start + lo_eff)
    zone_j_start = max(0.0, s_end - lo_eff)

    # When both end confinement zones meet or overlap (short columns/piers/pedestals),
    # distribute ties uniformly across the full clear length at <= so_m spacing.
    if zone_j_start <= zone_i_end + 1e-4 or (s_end - s_start) <= 2.0 * lo_m + 1e-4:
        span = max(0.0, s_end - s_start)
        n_gaps = max(1, int(math.ceil(span / max(0.04, so_m))))
        step = span / n_gaps
        for k in range(n_gaps + 1):
            pos = round(s_start + k * step, 4)
            tag = "end_confinement_i" if pos <= 0.0 else "end_confinement_j"
            stations.append((pos, tag))
        return stations

    # End confinement i
    cur = s_start
    while cur <= zone_i_end + 1e-4:
        stations.append((round(cur, 4), "end_confinement_i"))
        cur += so_m

    # Mid span
    cur_mid = stations[-1][0] + s_mid_m if stations else s_start + s_mid_m
    while cur_mid < zone_j_start - 0.02:
        stations.append((round(cur_mid, 4), "mid_span"))
        cur_mid += s_mid_m

    # End confinement j (reverse from far face so end stirrup is always within first_offset_m)
    j_pts: list[float] = []
    cur_j = s_end
    while cur_j >= zone_j_start - 1e-4:
        j_pts.append(round(cur_j, 4))
        cur_j -= so_m
    for jp in reversed(j_pts):
        if not stations or jp - stations[-1][0] >= 0.035:
            stations.append((jp, "end_confinement_j"))

    return stations


def _polyline_segments(
    world_pts: list[tuple[float, float, float]],
    radius_m: float,
    *,
    bend_radius_m: float = 0.0,
    arc_steps: int = 3,
) -> list[dict[str, Any]]:
    eff_steps = arc_steps if bend_radius_m >= 0.035 else min(arc_steps, 2)
    if len(world_pts) >= 3 and bend_radius_m > 1e-4 and eff_steps >= 2:
        pts_eff: list[tuple[float, float, float]] = [world_pts[0]]
        for idx in range(1, len(world_pts) - 1):
            p_prev = pts_eff[-1]
            p_curr = world_pts[idx]
            p_next = world_pts[idx + 1]
            vin = (p_curr[0] - p_prev[0], p_curr[1] - p_prev[1], p_curr[2] - p_prev[2])
            vout = (p_next[0] - p_curr[0], p_next[1] - p_curr[1], p_next[2] - p_curr[2])
            lin = math.sqrt(vin[0] * vin[0] + vin[1] * vin[1] + vin[2] * vin[2])
            lout = math.sqrt(vout[0] * vout[0] + vout[1] * vout[1] + vout[2] * vout[2])
            if lin < 1e-4 or lout < 1e-4:
                continue
            uin = (vin[0] / lin, vin[1] / lin, vin[2] / lin)
            uout = (vout[0] / lout, vout[1] / lout, vout[2] / lout)
            cos_t = max(-0.9999, min(0.9999, uin[0] * uout[0] + uin[1] * uout[1] + uin[2] * uout[2]))
            theta = math.acos(cos_t)
            if theta > 0.05 and theta < math.pi - 0.02:
                tan_half = math.tan(theta * 0.5)
                t_max = min(lin * 0.45, lout * 0.45)
                trim = min(bend_radius_m * tan_half, t_max)
                r_eff = trim / max(1e-4, tan_half)
                if trim > 1e-4 and r_eff > 1e-4:
                    p_before = (p_curr[0] - trim * uin[0], p_curr[1] - trim * uin[1], p_curr[2] - trim * uin[2])
                    nin_raw = (uout[0] - cos_t * uin[0], uout[1] - cos_t * uin[1], uout[2] - cos_t * uin[2])
                    nlen = math.sqrt(nin_raw[0] * nin_raw[0] + nin_raw[1] * nin_raw[1] + nin_raw[2] * nin_raw[2])
                    if nlen > 1e-5:
                        nin = (nin_raw[0] / nlen, nin_raw[1] / nlen, nin_raw[2] / nlen)
                        arc_c = (p_before[0] + r_eff * nin[0], p_before[1] + r_eff * nin[1], p_before[2] + r_eff * nin[2])
                        r_st = (p_before[0] - arc_c[0], p_before[1] - arc_c[1], p_before[2] - arc_c[2])
                        pts_eff.append(p_before)
                        for s_i in range(1, eff_steps + 1):
                            ang = (theta * s_i) / eff_steps
                            ca, sa = math.cos(ang), math.sin(ang)
                            pts_eff.append((
                                arc_c[0] + ca * r_st[0] + r_eff * sa * uin[0],
                                arc_c[1] + ca * r_st[1] + r_eff * sa * uin[1],
                                arc_c[2] + ca * r_st[2] + r_eff * sa * uin[2],
                            ))
                        continue
            pts_eff.append(p_curr)
        pts_eff.append(world_pts[-1])
        world_pts = pts_eff

    segs: list[dict[str, Any]] = []
    for k in range(len(world_pts) - 1):
        p0, p1 = world_pts[k], world_pts[k + 1]
        if math.dist(p0, p1) > 1e-4:
            segs.append(
                {
                    "kind": "cylinder",
                    "start": [round(p0[0], 4), round(p0[1], 4), round(p0[2], 4)],
                    "end": [round(p1[0], 4), round(p1[1], 4), round(p1[2], 4)],
                    "radius_m": round(float(radius_m), 5),
                }
            )
    return segs


def _append_rebar_instance(
    *,
    bar_id: str,
    member_id: str,
    bar_mark: str,
    bar_role: str,
    zone_tag: str,
    local_pts_m: list[tuple[float, float, float]],
    dia_mm: float,
    shape_code: str,
    cp: CodeProfile,
    rebar_grade: str,
    tol_env: ToleranceEnvelope,
    is_stirrup: bool,
    cover_mm: float,
    lap_mm: float | None = None,
    ld_mm: float | None = None,
    hook_angle_deg: float | None = None,
    hook_ext_mm: float | None = None,
    layer_index: int = 1,
    bundle_count: int = 1,
    assembly_order: int = 1,
    design_ref: str = "full_structure_parametric_cage",
) -> tuple[RebarInstance, dict[str, Any]]:
    bend = analyze_bar_bends(
        local_pts_m,
        dia_mm,
        profile=cp,
        is_stirrup_or_tie=is_stirrup,
        shape_code=shape_code,
        cover_mm=cover_mm,
    )
    unit_mass = resolve_nominal_mass_kg_per_m(dia_mm, cp)
    cut_m = bend.true_arc_cut_length_mm / 1000.0
    wt = round(cut_m * unit_mass, 3)
    rb = RebarInstance(
        bar_id=bar_id,
        member_id=member_id,
        bar_mark=bar_mark,
        bar_role=bar_role,
        zone_tag=zone_tag,
        layer_index=layer_index,
        diameter_mm=float(dia_mm),
        steel_grade=rebar_grade,
        product_standard=cp.material_standard,
        centreline_segments_mm=[(round(p[0] * 1000.0, 2), round(p[1] * 1000.0, 2), round(p[2] * 1000.0, 2)) for p in local_pts_m],
        bend_events=bend.bend_events,
        shape_code=shape_code,
        shape_standard=cp.scheduling_standard,
        schedule_dimensions_mm=bend.schedule_dimensions_mm,
        cutting_length_mm=round(bend.true_arc_cut_length_mm, 1),
        nominal_mass_kg_per_m=unit_mass,
        weight_kg=wt,
        count=1,
        quantity_group_id=f"{member_id}:{bar_mark}",
        bundle_count=bundle_count,
        lap_length_mm=lap_mm,
        development_length_mm=ld_mm,
        hook_angle_deg=hook_angle_deg,
        hook_extension_mm=hook_ext_mm,
        assembly_order=assembly_order,
        design_source_reference=design_ref,
        tolerances=tol_env,
    )
    return rb, {"bend": bend, "unit_mass": unit_mass}


def build_code_profiled_member_cage(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    rotation_z_deg: float = 0.0,
    rotation_deg: tuple[float, float, float] | None = None,
    parent_id: str | None = None,
    bar_radius_m: float = 0.022,
    cover_m: float | None = None,
    include_seismic_hooks: bool = True,
    include_l_hooks: bool = False,
    bar_dia_mm: int = 20,
    stirrup_dia_mm: int = 10,
    member_type: str | None = None,
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    concrete_grade: str = "M35",
    rebar_grade: str | None = None,
    exposure_class: str = "moderate",
    seismic_zone: str | None = "III",
    bar_count_override: int | None = None,
    required_ast_mm2: float | None = None,
    has_structural_analysis_forces: bool = False,
    design_forces: dict[str, float] | None = None,
    max_aggregate_mm: float = 20.0,
    vibrator_needle_mm: float = 50.0,
) -> dict[str, Any]:
    """Generate a full-structure rebar cage with Appendix A surface cover, code confinement, and BBS traceability."""
    from app.services.design.parametric_primitives import prim_box

    cp = resolve_code_profile(code_profile_id, jurisdiction=jurisdiction)
    grade_use = rebar_grade or (
        "Fe500D" if "Fe500D" in cp.allowed_rebar_grades else cp.allowed_rebar_grades[-1]
    )
    sx, sy, sz = (max(0.18, float(v)) for v in size)
    mtype = _infer_member_type(name, sx, sy, sz, member_type)
    axis = _infer_axis(sx, sy, sz, mtype)
    rot_eff = rotation_deg if rotation_deg is not None else (0.0, 0.0, float(rotation_z_deg))

    # Derive required Ast from solved FEA envelope forces (N_u, M_ux, M_uy, V_u) when provided
    clean_forces: dict[str, float] | None = None
    if isinstance(design_forces, dict) and design_forces:
        n_u_kn = abs(float(design_forces.get("N_u_kn", design_forces.get("N_kn", 0.0))))
        m_ux_knm = abs(float(design_forces.get("M_ux_knm", design_forces.get("M_knm", 0.0))))
        m_uy_knm = abs(float(design_forces.get("M_uy_knm", 0.0)))
        v_u_kn = abs(float(design_forces.get("V_u_kn", design_forces.get("V_kn", 0.0))))
        clean_forces = {
            "N_u_kn": round(n_u_kn, 2),
            "M_ux_knm": round(m_ux_knm, 2),
            "M_uy_knm": round(m_uy_knm, 2),
            "V_u_kn": round(v_u_kn, 2),
        }
        has_structural_analysis_forces = True
        if required_ast_mm2 is None:
            fy_mpa = cp.yield_mpa_by_grade.get(grade_use) or (REBAR_GRADES_MPA.get(grade_use) or {}).get("fy", 500.0)
            fck_mpa = max(20.0, _concrete_fck_mpa(concrete_grade))
            b_mm = (sy if axis == "x" else sx) * 1000.0
            d_eff_mm = max(120.0, (sz if axis != "z" else sy) * 1000.0 - max(25.0, float(cover_m if cover_m is not None else 0.04) * 1000.0) - 20.0)
            m_tot_nmm = math.hypot(m_ux_knm, m_uy_knm) * 1.0e6
            ast_flex = m_tot_nmm / max(1.0, 0.87 * fy_mpa * 0.82 * d_eff_mm)
            ast_min = (cp.column_rho_min * b_mm * (d_eff_mm + 45.0)) if mtype == "column" else (0.85 * b_mm * d_eff_mm / fy_mpa)
            ast_axial = max(0.0, (n_u_kn * 1000.0 - 0.35 * fck_mpa * b_mm * (d_eff_mm + 45.0)) / max(1.0, 0.67 * fy_mpa)) if mtype == "column" else 0.0
            required_ast_mm2 = round(max(ast_min, ast_flex, ast_axial), 1)

    # Nominal sizes & effective cover (preserve true bar diameter contrast in 3D/X-Ray viewport)
    main_d_mm = float(max(10, bar_dia_mm))
    if required_ast_mm2 is not None and required_ast_mm2 > 0:
        n_base = max(8, int(bar_count_override or 8))
        for cand_d in (12.0, 16.0, 20.0, 25.0, 32.0):
            if cand_d < main_d_mm:
                continue
            if n_base * math.pi * (cand_d * 0.5) ** 2 >= required_ast_mm2:
                main_d_mm = cand_d
                break
        else:
            main_d_mm = 32.0
            need_n = int(math.ceil(required_ast_mm2 / (math.pi * 16.0 ** 2)))
            bar_count_override = max(n_base, min(16, need_n))
    tie_d_mm = float(max(8, stirrup_dia_mm))
    main_r_vis = main_d_mm / 2000.0
    tie_r_vis = tie_d_mm / 2000.0

    cov_info = resolve_required_cover_mm(cp, member_type=mtype, exposure_class=exposure_class)  # type: ignore[arg-type]
    req_cov_mm = cov_info["required_cover_mm"]
    eff_cover_m = (req_cov_mm / 1000.0) if cover_m is None else float(cover_m)
    cov_m = max(0.015, eff_cover_m)
    cov_mm = round(cov_m * 1000.0, 1)

    # Clear length & transverse dimensions
    if axis == "x":
        length_m, width_m, depth_m = sx, sy, sz
    elif axis == "y":
        length_m, width_m, depth_m = sy, sx, sz
    else:
        length_m, width_m, depth_m = sz, sx, sy

    length_mm = length_m * 1000.0
    width_mm = width_m * 1000.0
    depth_mm = depth_m * 1000.0

    seis = compute_seismic_confinement_spec(
        profile=cp,
        member_type="column" if mtype == "column" else "beam",
        width_mm=width_mm,
        depth_mm=depth_mm,
        clear_span_or_height_mm=length_mm,
        cover_mm=cov_mm,
        main_bar_dia_mm=main_d_mm,
        tie_dia_mm=tie_d_mm,
        concrete_grade=concrete_grade,
        rebar_grade=grade_use,
        seismic_zone=seismic_zone,
    )
    anch = compute_development_and_lap(
        profile=cp,
        concrete_grade=concrete_grade,
        rebar_grade=grade_use,
        bar_dia_mm=main_d_mm,
        stress_state="compression" if mtype == "column" else "tension",
        is_top_bar=(mtype == "beam"),
    )

    tol_env = ToleranceEnvelope(
        standard_ref=cp.tolerances.standard_ref,
        cut_length_tol_mm=cp.tolerances.cut_length_tol_mm,
        bent_dim_tol_mm=cp.tolerances.bent_dim_le_1000_mm,
        overall_link_tol_mm=cp.tolerances.overall_link_tol_mm,
        hook_extension_tol_mm=cp.tolerances.hook_extension_tol_mm,
        placement_cover_plus_mm=cp.tolerances.placement_cover_plus_mm,
        placement_cover_minus_mm=cp.tolerances.placement_cover_minus_mm,
        placement_bar_pos_mm=cp.tolerances.placement_bar_pos_mm,
        placement_lap_minus_mm=cp.tolerances.placement_lap_minus_mm,
        formwork_tol_mm=cp.tolerances.formwork_tol_mm,
    )

    # Strict Appendix A outermost steel centerline offsets
    tie_d_m = tie_d_mm / 1000.0
    main_d_m = main_d_mm / 1000.0
    link_half_w = max(0.03, width_m * 0.5 - cov_m - tie_d_m * 0.5)
    link_half_d = max(0.03, depth_m * 0.5 - cov_m - tie_d_m * 0.5)
    main_half_w = max(0.025, width_m * 0.5 - cov_m - tie_d_m - main_d_m * 0.5)
    main_half_d = max(0.025, depth_m * 0.5 - cov_m - tie_d_m - main_d_m * 0.5)
    end_clear = min(length_m * 0.28, cov_m + main_d_m * 0.5)
    half_l = max(0.10, length_m * 0.5 - end_clear)

    def to_world(pt: tuple[float, float, float]) -> tuple[float, float, float]:
        rx, ry, rz = _rotate_xyz_deg(pt, rot_eff)
        return (center[0] + rx, center[1] + ry, center[2] + rz)

    segments: list[dict[str, Any]] = []
    bars: list[RebarInstance] = []
    cx_w, cy_w, cz_w = center
    l_hooks_90 = 0
    seismic_hook_count = 0

    def local_from_uab(u: float, a: float, b: float) -> tuple[float, float, float]:
        """Map (longitudinal u, transverse a, transverse b) -> local (x, y, z)."""
        if axis == "x":
            return (u, a, b)
        if axis == "y":
            return (a, u, b)
        return (a, b, u)

    # 1. Longitudinal bars (preserving 8-bar rectangular grid compatibility on columns & standard beams)
    # For box-girder webs carrying central y=0 post-tensioning ducts, distribute web face bars along +-main_half_w to keep the PT corridor clear.
    is_pt_box_web = "box_web" in (name or "").lower()
    if is_pt_box_web:
        long_coords_ab = [
            (-main_half_w, -main_half_d, "longitudinal_bottom", 1),
            (main_half_w, -main_half_d, "longitudinal_bottom", 1),
            (main_half_w, main_half_d, "longitudinal_top", 2),
            (-main_half_w, main_half_d, "longitudinal_top", 2),
            (-main_half_w, -main_half_d * 0.35, "longitudinal_side_face", 3),
            (main_half_w, -main_half_d * 0.35, "longitudinal_side_face", 3),
            (-main_half_w, main_half_d * 0.35, "longitudinal_side_face", 3),
            (main_half_w, main_half_d * 0.35, "longitudinal_side_face", 3),
        ]
    else:
        long_coords_ab = [
            (-main_half_w, -main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_bottom", 1),
            (main_half_w, -main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_bottom", 1),
            (main_half_w, main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_top", 2),
            (-main_half_w, main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_top", 2),
            (0.0, -main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_bottom", 1),
            (0.0, main_half_d, "longitudinal_column" if mtype == "column" else "longitudinal_top", 2),
            (-main_half_w, 0.0, "longitudinal_column" if mtype == "column" else "longitudinal_side_face", 3),
            (main_half_w, 0.0, "longitudinal_column" if mtype == "column" else "longitudinal_side_face", 3),
        ]
    if bar_count_override is not None and bar_count_override > 8:
        n_bot = 3 + (bar_count_override - 8)
        bot_role = "longitudinal_column" if mtype == "column" else "longitudinal_bottom"
        long_coords_ab = [item for item in long_coords_ab if abs(item[1] - (-main_half_d)) > 1e-6]
        min_clear_m = max(main_d_m, (max_aggregate_mm + 5.0) / 1000.0, 0.025)
        max_per_row = max(2, int(math.floor((2.0 * main_half_w) / max(1e-4, main_d_m + min_clear_m))) + 1)
        row1_n = min(n_bot, max_per_row)
        row2_n = max(0, n_bot - row1_n)
        for k in range(row1_n):
            t_pos = -main_half_w + (2.0 * main_half_w) * (k / max(1, row1_n - 1))
            long_coords_ab.append((round(t_pos, 4), -main_half_d, bot_role, 1))
        if row2_n > 0:
            pb_row2 = round(-main_half_d + max(0.05, main_d_m + min_clear_m), 4)
            if row2_n == 1:
                long_coords_ab.append((0.0, pb_row2, bot_role, 2))
            else:
                for k in range(row2_n):
                    t_pos = -main_half_w + (2.0 * main_half_w) * (k / (row2_n - 1))
                    long_coords_ab.append((round(t_pos, 4), pb_row2, bot_role, 2))

    r_cl_main_m = (
        cp.mandrel.inner_mandrel_diameter_mm(main_d_mm, is_stirrup_or_tie=False) * 0.5 + main_d_mm * 0.5
    ) / 1000.0
    min_legal_l_leg_m = max(
        0.10,
        r_cl_main_m / 0.46 + 0.005,
        r_cl_main_m + (cp.mandrel.min_straight_before_bend_d + 0.6) * main_d_m,
    )
    hook_leg_m = max(0.14, 12.0 * main_d_m, min_legal_l_leg_m)
    for idx, (pa, pb, role, lidx) in enumerate(long_coords_ab, start=1):
        # Slight inward offset on L-hook foot so starter anchor points toward column core while respecting cover & mandrel rules
        pts_local = [local_from_uab(-half_l, pa, pb), local_from_uab(half_l, pa, pb)]
        shape_c = "00"
        h_ang = None
        h_ext = None
        if include_l_hooks:
            da = -math.copysign(1.0, pa) if abs(pa) > 1e-4 else 0.0
            db = -math.copysign(1.0, pb) if abs(pb) > 1e-4 else 0.0
            if abs(da) < 1e-6 and abs(db) < 1e-6:
                da = -1.0
            d_mag = max(1e-6, math.hypot(da, db))
            ua, ub = da / d_mag, db / d_mag

            def _max_inward_step(dir_a: float, dir_b: float) -> float:
                sa = ((main_half_w - pa) / dir_a if dir_a > 1e-6 else (-main_half_w - pa) / dir_a if dir_a < -1e-6 else 1e9)
                sb = ((main_half_d - pb) / dir_b if dir_b > 1e-6 else (-main_half_d - pb) / dir_b if dir_b < -1e-6 else 1e9)
                return max(0.02, min(sa, sb))

            max_step = _max_inward_step(ua, ub)
            if max_step + 1e-4 < min_legal_l_leg_m:
                # Fall back to perpendicular or diagonal direction inside the wider dimension while staying inside cover
                candidates = []
                if abs(pa) <= 1e-4:
                    candidates.append((1.0 if idx % 2 == 0 else -1.0, 0.0))
                if abs(pb) <= 1e-4:
                    candidates.append((0.0, 1.0 if idx % 2 == 0 else -1.0))
                for sx_c in (-1.0, 1.0):
                    for sy_c in (-1.0, 1.0):
                        candidates.append((sx_c / math.sqrt(2.0), sy_c / math.sqrt(2.0)))
                best_pair = (ua, ub)
                best_step = max_step
                for ca, cb in candidates:
                    c_step = _max_inward_step(ca, cb)
                    if c_step > best_step:
                        best_step = c_step
                        best_pair = (ca, cb)
                ua, ub, max_step = best_pair[0], best_pair[1], best_step

            step = min(max_step, hook_leg_m)
            in_a = round(pa + ua * step, 4)
            in_b = round(pb + ub * step, 4)
            pts_local = [local_from_uab(-half_l, in_a, in_b)] + pts_local
            shape_c = "11"
            h_ang = 90.0
            h_ext = round(math.hypot(in_a - pa, in_b - pb) * 1000.0, 1)
            l_hooks_90 += 1
        elif mtype == "beam" and not is_pt_box_web and role == "longitudinal_top" and abs(pa) > 1e-4 and length_m >= 2.0:
            # Beam top corner bars anchor downward with 90-deg L/U-hooks into end column joint cores
            beam_drop = min(main_half_d * 1.45, max(0.16, 10.0 * main_d_m))
            hook_pb = pb - beam_drop
            pts_local = [local_from_uab(-half_l, pa, hook_pb)] + pts_local + [local_from_uab(half_l, pa, hook_pb)]
            shape_c = "21"
            h_ang = 90.0
            h_ext = round(beam_drop * 1000.0, 1)
            l_hooks_90 += 2

        stagger_zone = "lap_zone_staggered" if (mtype == "column" and idx % 2 == 0 and length_m >= 2.2) else "general"
        rb, rb_info = _append_rebar_instance(
            bar_id=f"{name}:L{idx}",
            member_id=name,
            bar_mark=f"M-{idx:02d}",
            bar_role=role,
            zone_tag=stagger_zone,
            local_pts_m=pts_local,
            dia_mm=main_d_mm,
            shape_code=shape_c,
            cp=cp,
            rebar_grade=grade_use,
            tol_env=tol_env,
            is_stirrup=False,
            cover_mm=cov_mm,
            lap_mm=anch["lap_length_mm"],
            ld_mm=anch["development_length_ld_mm"],
            hook_angle_deg=h_ang,
            hook_ext_mm=h_ext,
            layer_index=lidx,
            assembly_order=1,
        )
        bars.append(rb)
        world_pts = [to_world(p) for p in pts_local]
        r_bend_main = rb_info["bend"].centerline_bend_radius_mm / 1000.0 if rb_info["bend"].bend_events else 0.0
        segments.extend(_polyline_segments(world_pts, main_r_vis, bend_radius_m=r_bend_main))

    # 1b. Continuous 45-deg Cranked / Bent-Up Shear Bar (Shape 41) in standard RC beams
    if mtype == "beam" and not is_pt_box_web and length_m >= 2.8 and depth_m >= 0.45:
        crank_d_mm = max(12.0, min(16.0, main_d_mm - 4.0))
        cr_pb_bot = -main_half_d + 0.048
        cr_pb_top = main_half_d - 0.048
        if cr_pb_top - cr_pb_bot >= 0.16:
            rise = cr_pb_top - cr_pb_bot
            q_u = min(half_l * 0.55, max(rise * 0.8 + 0.25, half_l * 0.42))
            u_left_hi = -q_u - rise * 0.5
            u_left_lo = -q_u + rise * 0.5
            u_right_lo = q_u - rise * 0.5
            u_right_hi = q_u + rise * 0.5
            if u_left_hi > -half_l + 0.18 and u_right_lo > u_left_lo + 0.20:
                cr_pts = [
                    local_from_uab(-half_l * 0.94, 0.0, cr_pb_top),
                    local_from_uab(u_left_hi, 0.0, cr_pb_top),
                    local_from_uab(u_left_lo, 0.0, cr_pb_bot),
                    local_from_uab(u_right_lo, 0.0, cr_pb_bot),
                    local_from_uab(u_right_hi, 0.0, cr_pb_top),
                    local_from_uab(half_l * 0.94, 0.0, cr_pb_top),
                ]
                rb_cr, cr_info = _append_rebar_instance(
                    bar_id=f"{name}:CR1",
                    member_id=name,
                    bar_mark="CR-01",
                    bar_role="shear_bent_up",
                    zone_tag="shear_zone",
                    local_pts_m=cr_pts,
                    dia_mm=crank_d_mm,
                    shape_code="41",
                    cp=cp,
                    rebar_grade=grade_use,
                    tol_env=tol_env,
                    is_stirrup=False,
                    cover_mm=cov_mm,
                    lap_mm=anch["lap_length_mm"],
                    ld_mm=anch["development_length_ld_mm"],
                    layer_index=3,
                    assembly_order=1,
                )
                bars.append(rb_cr)
                r_bend_cr = cr_info["bend"].centerline_bend_radius_mm / 1000.0 if cr_info["bend"].bend_events else 0.0
                segments.extend(_polyline_segments([to_world(p) for p in cr_pts], crank_d_mm / 2000.0, bend_radius_m=r_bend_cr))

    # 2. Transverse Closed Stirrups / Ties with Confinement Zones (lo, so, first tie <= 50mm, 135-deg inward hooks)
    first_off_m = min(0.048, float(seis.get("first_tie_offset_max_mm", 50.0)) / 1000.0)
    lo_m = float(seis.get("confinement_zone_length_mm", 600.0)) / 1000.0
    so_m = max(0.075, min(0.15, float(seis.get("confinement_spacing_max_mm", 100.0)) / 1000.0))
    s_mid_m = max(0.12, min(0.28, float(seis.get("mid_zone_spacing_max_mm", 200.0)) / 1000.0))

    # Cap total visual segment count while preserving true end confinement spacing across full l_o
    stations = _station_positions(length_m - 2.0 * cov_m, first_off_m, lo_m, so_m, s_mid_m)
    if len(stations) > 26 and mtype != "beam":
        # Keep ALL confinement zone stations within l_o near both ends; thin only redundant mid-zone links
        end_i = [s for s in stations if s[1] == "end_confinement_i"]
        end_j = [s for s in stations if s[1] == "end_confinement_j"]
        mids = [s for s in stations if s[1] == "mid_span"]
        step_m = max(1, len(mids) // 6)
        stations = end_i + mids[::step_m] + end_j

    r_cl_tie_m = (
        cp.mandrel.inner_mandrel_diameter_mm(tie_d_mm, is_stirrup_or_tie=True) * 0.5 + tie_d_mm * 0.5
    ) / 1000.0
    # OpenCASCADE fillet tangent at 135 deg bend is r_cl * tan(67.5 deg) = 2.4142 * r_cl.
    # Guarantee straight hook leg >= tangent + max(4.5 * tie_d, 45 mm) so both IS 13920 135-deg
    # seismic tail and IS 2502 / BS 8666 minimum 4d machine pin-grip clearance pass cleanly.
    tangent_135_m = r_cl_tie_m * math.tan(math.radians(67.5))
    min_bend_135_m = max(
        tangent_135_m / 0.46 + 0.005,
        tangent_135_m + max(0.050, (cp.mandrel.min_straight_before_bend_d + 0.6) * tie_d_m),
    )
    min_hook_leg_m = max(
        float(seis.get("hook_tail_min_mm", max(10.0 * tie_d_mm, 75.0))) / 1000.0,
        min_bend_135_m,
    )
    hook_ext_mm = round(min_hook_leg_m * 1000.0, 1)
    min_hook_in_m = min_hook_leg_m / math.sqrt(2.0)
    hook_in_m = min(
        link_half_w * 1.75,
        link_half_d * 1.75,
        min_hook_in_m,
    )
    hook_off_m = tie_d_m * 1.1  # slight axial offset to avoid overlapping adjacent hook leg
    use_135 = bool(include_seismic_hooks and seis.get("seismic_active", True))

    for ri, (u_pos, z_tag) in enumerate(stations, start=1):
        corners = [
            (-link_half_w, -link_half_d),
            (link_half_w, -link_half_d),
            (link_half_w, link_half_d),
            (-link_half_w, link_half_d),
        ]
        # Rotate closed stirrup start corner so 135-deg seismic hooks alternate around perimeter corners
        c_idx = (ri - 1) % 4 if use_135 else 0
        c0 = corners[c_idx]
        c1 = corners[(c_idx + 1) % 4]
        c2 = corners[(c_idx + 2) % 4]
        c3 = corners[(c_idx + 3) % 4]

        in_dir_0 = (-math.copysign(hook_in_m, c0[0]), -math.copysign(hook_in_m, c0[1]))
        if use_135:
            pts_t = [
                local_from_uab(u_pos - hook_off_m * 0.5, c0[0] + in_dir_0[0], c0[1] + in_dir_0[1]),
                local_from_uab(u_pos - hook_off_m * 0.5, c0[0], c0[1]),
                local_from_uab(u_pos, c1[0], c1[1]),
                local_from_uab(u_pos, c2[0], c2[1]),
                local_from_uab(u_pos, c3[0], c3[1]),
                local_from_uab(u_pos + hook_off_m * 0.5, c0[0], c0[1]),
                local_from_uab(u_pos + hook_off_m * 0.5, c0[0] + in_dir_0[0], c0[1] + in_dir_0[1]),
            ]
            seismic_hook_count += 2
            s_code = "51"
            h_deg = 135.0
        else:
            pts_t = [
                local_from_uab(u_pos, c0[0], c0[1]),
                local_from_uab(u_pos, c1[0], c1[1]),
                local_from_uab(u_pos, c2[0], c2[1]),
                local_from_uab(u_pos, c3[0], c3[1]),
                local_from_uab(u_pos, c0[0], c0[1]),
            ]
            s_code = "51"
            h_deg = 90.0

        rb_t, t_info = _append_rebar_instance(
            bar_id=f"{name}:T{ri}",
            member_id=name,
            bar_mark="S-01" if "confinement" in z_tag else "S-02",
            bar_role="column_tie" if mtype == "column" else "shear_stirrup",
            zone_tag=z_tag,
            local_pts_m=pts_t,
            dia_mm=tie_d_mm,
            shape_code=s_code,
            cp=cp,
            rebar_grade=grade_use,
            tol_env=tol_env,
            is_stirrup=True,
            cover_mm=cov_mm,
            hook_angle_deg=h_deg,
            hook_ext_mm=hook_ext_mm,
            layer_index=0,
            assembly_order=2,
        )
        bars.append(rb_t)
        world_t = [to_world(p) for p in pts_t]
        r_bend_tie = t_info["bend"].centerline_bend_radius_mm / 1000.0 if t_info["bend"].bend_events else r_cl_tie_m
        segments.extend(_polyline_segments(world_t, tie_r_vis, bend_radius_m=r_bend_tie))

        # Add orthogonal crossties in confinement zones when unsupported face spacing requires restraint
        if seis.get("crossties_required") and "confinement" in z_tag:
            min_hk_c = min_hook_leg_m / math.sqrt(2.0)
            hk_c = min(
                link_half_w * 1.75,
                link_half_d * 0.94,
                max(min_hk_c, hook_in_m),
            )
            ct_pts = [
                local_from_uab(u_pos + tie_d_m, -link_half_w + hk_c, -hk_c),
                local_from_uab(u_pos + tie_d_m, -link_half_w, 0.0),
                local_from_uab(u_pos + tie_d_m, link_half_w, 0.0),
                local_from_uab(u_pos + tie_d_m, link_half_w - hk_c, hk_c),
            ]
            rb_ct, ct_info = _append_rebar_instance(
                bar_id=f"{name}:CT{ri}",
                member_id=name,
                bar_mark="CT-01",
                bar_role="crosstie",
                zone_tag=z_tag,
                local_pts_m=ct_pts,
                dia_mm=tie_d_mm,
                shape_code="21",
                cp=cp,
                rebar_grade=grade_use,
                tol_env=tol_env,
                is_stirrup=True,
                cover_mm=cov_mm,
                hook_angle_deg=135.0,
                hook_ext_mm=hook_ext_mm,
                layer_index=0,
                assembly_order=3,
            )
            bars.append(rb_ct)
            r_bend_ct = ct_info["bend"].centerline_bend_radius_mm / 1000.0 if ct_info["bend"].bend_events else r_cl_tie_m
            segments.extend(_polyline_segments([to_world(p) for p in ct_pts], tie_r_vis * 0.92, bend_radius_m=r_bend_ct))

            # Add alternating 45-deg Diamond Inner Core Hoop tying mid-face longitudinal bars in genuine slender columns
            dia_side_len_m = math.hypot(link_half_w, link_half_d)
            theta_dia_rad = math.pi - math.atan2(max(1e-4, link_half_w), max(1e-4, link_half_d))
            trim_dia_m = r_cl_tie_m * math.tan(theta_dia_rad * 0.5)
            req_dia_leg_m = max(
                min_hook_leg_m,
                trim_dia_m / 0.46 + 0.005,
                trim_dia_m + max(0.050, (cp.mandrel.min_straight_before_bend_d + 0.6) * tie_d_m),
            )
            if (
                mtype == "column"
                and length_m >= 1.2
                and min(width_m, depth_m) >= 0.36
                and max(width_m, depth_m) / max(0.1, min(width_m, depth_m)) <= 2.2
                and ri % 2 == 0
                and dia_side_len_m >= req_dia_leg_m * 0.98
                and req_dia_leg_m <= link_half_d * 1.75
            ):
                # Diamond hoop hook runs straight along local b-axis sized cleanly for shallow/acute mandrel tangent
                hk_d = req_dia_leg_m
                u_dia = u_pos + tie_d_m * 1.15
                dia_pts = [
                    local_from_uab(u_dia - hook_off_m * 0.45, 0.0, -link_half_d + hk_d),
                    local_from_uab(u_dia - hook_off_m * 0.45, 0.0, -link_half_d),
                    local_from_uab(u_dia, link_half_w, 0.0),
                    local_from_uab(u_dia, 0.0, link_half_d),
                    local_from_uab(u_dia, -link_half_w, 0.0),
                    local_from_uab(u_dia + hook_off_m * 0.45, 0.0, -link_half_d),
                    local_from_uab(u_dia + hook_off_m * 0.45, 0.0, -link_half_d + hk_d),
                ]
                rb_dia, dia_info = _append_rebar_instance(
                    bar_id=f"{name}:D{ri}",
                    member_id=name,
                    bar_mark="S-03",
                    bar_role="column_tie",
                    zone_tag=z_tag,
                    local_pts_m=dia_pts,
                    dia_mm=tie_d_mm,
                    shape_code="51",
                    cp=cp,
                    rebar_grade=grade_use,
                    tol_env=tol_env,
                    is_stirrup=True,
                    cover_mm=cov_mm,
                    hook_angle_deg=135.0,
                    hook_ext_mm=round(hk_d * 1000.0, 1),
                    layer_index=0,
                    assembly_order=3,
                )
                bars.append(rb_dia)
                r_bend_dia = dia_info["bend"].centerline_bend_radius_mm / 1000.0 if dia_info["bend"].bend_events else r_cl_tie_m
                segments.extend(_polyline_segments([to_world(p) for p in dia_pts], tie_r_vis * 0.92, bend_radius_m=r_bend_dia))
        elif mtype == "beam" and not is_pt_box_web and "confinement" in z_tag and ri % 2 == 1 and link_half_d >= 0.14:
            # Beam confinement zones get interior vertical crossties restraining top & bottom middle bars.
            # Hook legs project at 45 deg (0.707*hk_b in both a and b), so lateral clearance permits up to 1.75*link_half_w.
            min_hk_b = min_hook_leg_m / math.sqrt(2.0)
            hk_b = min(link_half_w * 1.75, link_half_d * 1.75, max(min_hk_b, 0.088))
            ct_b_pts = [
                local_from_uab(u_pos + tie_d_m, -hk_b * 0.707, link_half_d - hk_b * 0.707),
                local_from_uab(u_pos + tie_d_m, 0.0, link_half_d),
                local_from_uab(u_pos + tie_d_m, 0.0, -link_half_d),
                local_from_uab(u_pos + tie_d_m, hk_b * 0.707, -link_half_d + hk_b * 0.707),
            ]
            rb_cb, cb_info = _append_rebar_instance(
                bar_id=f"{name}:CTB{ri}",
                member_id=name,
                bar_mark="CT-02",
                bar_role="crosstie",
                zone_tag=z_tag,
                local_pts_m=ct_b_pts,
                dia_mm=tie_d_mm,
                shape_code="21",
                cp=cp,
                rebar_grade=grade_use,
                tol_env=tol_env,
                is_stirrup=True,
                cover_mm=cov_mm,
                hook_angle_deg=135.0,
                hook_ext_mm=hook_ext_mm,
                layer_index=0,
                assembly_order=3,
            )
            bars.append(rb_cb)
            r_bend_cb = cb_info["bend"].centerline_bend_radius_mm / 1000.0 if cb_info["bend"].bend_events else r_cl_tie_m
            segments.extend(_polyline_segments([to_world(p) for p in ct_b_pts], tie_r_vis * 0.92, bend_radius_m=r_bend_cb))

    # Build ReinforcementMember payload
    total_cage_wt = round(sum(b.weight_kg * b.count for b in bars), 2)
    max_bar_len_m = round(max((b.cutting_length_mm / 1000.0 for b in bars), default=0.0), 3)
    req_cov_ok = cov_mm >= req_cov_mm
    missing_inputs = []
    if not has_structural_analysis_forces or required_ast_mm2 is None:
        missing_inputs.append("APPROVED_DESIGN_FORCES_OR_AST")

    prov_ast = round(
        sum(
            b.count * math.pi * (b.diameter_mm * 0.5) ** 2
            for b in bars
            if "longitudinal" in b.bar_role
        ),
        1,
    )
    rmodel = ReinforcementMember(
        member_id=name,
        host_geometry_id=parent_id or name,
        member_type=mtype,
        local_coordinate_system=LocalCoordinateSystem(origin_m=center, rotation_deg=rot_eff),
        section_dims_mm={
            "length_mm": round(sx * 1000.0, 1),
            "width_mm": round(sy * 1000.0, 1),
            "depth_mm": round(sz * 1000.0, 1),
        },
        concrete_material=concrete_grade,
        cover_by_face=CoverByFaceSpec(
            top_mm=cov_mm,
            bottom_mm=cov_mm,
            left_mm=cov_mm,
            right_mm=cov_mm,
            end_i_mm=cov_mm,
            end_j_mm=cov_mm,
            exposure_class=exposure_class,
            casting_condition="against_ground" if exposure_class == "against_earth" else "formed",
            cover_reference_surface=cp.cover_reference_surface,
        ),
        code_profile_id=cp.profile_id,
        design_intent=DesignIntentStatus(
            has_structural_analysis_forces=bool(has_structural_analysis_forces),
            required_ast_mm2=required_ast_mm2,
            provided_ast_mm2=prov_ast,
            seismic_zone=seismic_zone,
            seismic_ductility_required=bool(seis.get("seismic_active", True)),
            concrete_grade=concrete_grade,
            rebar_grade=grade_use,
            max_aggregate_mm=max_aggregate_mm,
            vibrator_needle_mm=vibrator_needle_mm,
            missing_design_inputs=missing_inputs,
        ),
        bars=bars,
        handling_weight_kg=total_cage_wt,
        max_bar_length_m=max_bar_len_m,
        cage_segmentation_required=max_bar_len_m > cp.max_stock_bar_length_m,
    ).model_dump(mode="json")

    _role_to_cat = {
        "shear_stirrup": "det.rebar.stirrup_closed",
        "column_tie": "det.rebar.double_stirrup",
        "crosstie": "det.rebar.crosstie_seismic",
        "shear_bent_up": "det.rebar.cranked_shear",
        "slab_edge_u": "det.rebar.u_hairpin",
    }
    universal_refs = sorted({_role_to_cat.get(b.bar_role, "det.rebar.bent_l_u" if b.shape_code != "00" else "det.rebar.longitudinal") for b in bars})

    return prim_box(
        name,
        "rebar_cages",
        center,
        (sx, sy, sz),
        rotation_z_deg=rotation_z_deg,
        rotation_deg=rotation_deg,
        parent_id=parent_id,
        quantity_included=False,
        meta={
            "batched_segments": segments,
            "internal_detail": True,
            "rebar_bar_count": len(long_coords_ab),
            "stirrup_rings": len(stations),
            "seismic_hooks_135": seismic_hook_count,
            "l_hooks_90": l_hooks_90,
            "bar_dia_mm": int(main_d_mm),
            "stirrup_dia_mm": int(tie_d_mm),
            "member_axis": axis,
            "cover_m": round(cov_m, 4),
            "cover_reference_surface": cp.cover_reference_surface,
            "code_profile_id": cp.profile_id,
            "required_cover_mm": req_cov_mm,
            "cover_compliant": req_cov_ok,
            "has_structural_analysis_forces": bool(has_structural_analysis_forces),
            **({"design_forces": clean_forces} if clean_forces else {}),
            "reinforcement_model": rmodel,
            "universal_catalog_refs": universal_refs,
            "detailing_spec": {
                "kind": mtype,
                "concrete_grade": concrete_grade,
                "rebar_grade": grade_use,
                "code_profile_id": cp.profile_id,
                "exposure_class": exposure_class,
                "seismic_zone": seismic_zone or "III",
                "max_aggregate_mm": max_aggregate_mm,
                "vibrator_needle_mm": vibrator_needle_mm,
                "required_ast_mm2": required_ast_mm2,
                "has_structural_analysis_forces": bool(has_structural_analysis_forces),
                "design_forces": clean_forces,
                "universal_catalog_refs": universal_refs,
            },
        },
    )


def build_mat_reinforcement_model(
    *,
    name: str,
    center: tuple[float, float, float],
    size_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float],
    cover_m: float,
    bar_dia_mm: float,
    double_layer: bool,
    local_bar_polylines_m: list[tuple[list[tuple[float, float, float]], str, float]],
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    concrete_grade: str = "M35",
    rebar_grade: str | None = None,
    exposure_class: str = "moderate",
    seismic_zone: str | None = "III",
) -> dict[str, Any]:
    """Attach a typed ReinforcementMember model to a 2-way slab/wall/footing/cap mat."""
    cp = resolve_code_profile(code_profile_id, jurisdiction=jurisdiction)
    grade_use = rebar_grade or (
        "Fe500D" if "Fe500D" in cp.allowed_rebar_grades else cp.allowed_rebar_grades[-1]
    )
    cov_mm = round(max(0.015, float(cover_m)) * 1000.0, 1)
    sx, sy, sz = (float(v) for v in size_m)
    mtype = "slab" if sz <= sx and sz <= sy else "shear_wall"
    tol_env = ToleranceEnvelope(
        standard_ref=cp.tolerances.standard_ref,
        cut_length_tol_mm=cp.tolerances.cut_length_tol_mm,
        bent_dim_tol_mm=cp.tolerances.bent_dim_le_1000_mm,
        overall_link_tol_mm=cp.tolerances.overall_link_tol_mm,
        hook_extension_tol_mm=cp.tolerances.hook_extension_tol_mm,
        placement_cover_plus_mm=cp.tolerances.placement_cover_plus_mm,
        placement_cover_minus_mm=cp.tolerances.placement_cover_minus_mm,
        placement_bar_pos_mm=cp.tolerances.placement_bar_pos_mm,
        placement_lap_minus_mm=cp.tolerances.placement_lap_minus_mm,
        formwork_tol_mm=cp.tolerances.formwork_tol_mm,
    )
    anch = compute_development_and_lap(
        profile=cp,
        concrete_grade=concrete_grade,
        rebar_grade=grade_use,
        bar_dia_mm=bar_dia_mm,
        stress_state="tension",
    )
    bars: list[RebarInstance] = []
    for idx, (pts_local, role, d_mm) in enumerate(local_bar_polylines_m, start=1):
        sc_use = "21" if len(pts_local) == 4 else ("11" if len(pts_local) == 3 else "00")
        mark_use = (
            "U-EDGE"
            if role == "slab_edge_u"
            else (f"MAT-{idx:02d}" if idx <= 4 else ("MAT-X" if "x" in role else "MAT-Y"))
        )
        rb, _ = _append_rebar_instance(
            bar_id=f"{name}:M{idx}",
            member_id=name,
            bar_mark=mark_use,
            bar_role=role,
            zone_tag="edge_closure" if role == "slab_edge_u" else ("double_mat" if double_layer else "single_mat"),
            local_pts_m=pts_local,
            dia_mm=d_mm,
            shape_code=sc_use,
            cp=cp,
            rebar_grade=grade_use,
            tol_env=tol_env,
            is_stirrup=(role == "slab_edge_u"),
            cover_mm=cov_mm,
            lap_mm=anch["lap_length_mm"],
            ld_mm=anch["development_length_ld_mm"],
            layer_index=1 if "bot" in role else 2,
            assembly_order=2 if role == "slab_edge_u" else 1,
        )
        bars.append(rb)
    wt = round(sum(b.weight_kg * b.count for b in bars), 2)
    max_len = round(max((b.cutting_length_mm / 1000.0 for b in bars), default=0.0), 3)
    return ReinforcementMember(
        member_id=name,
        host_geometry_id=name,
        member_type=mtype,
        local_coordinate_system=LocalCoordinateSystem(origin_m=center, rotation_deg=rotation_deg),
        section_dims_mm={"length_mm": round(sx * 1000.0, 1), "width_mm": round(sy * 1000.0, 1), "depth_mm": round(sz * 1000.0, 1)},
        concrete_material=concrete_grade,
        cover_by_face=CoverByFaceSpec(
            top_mm=cov_mm,
            bottom_mm=cov_mm,
            left_mm=cov_mm,
            right_mm=cov_mm,
            end_i_mm=cov_mm,
            end_j_mm=cov_mm,
            exposure_class=exposure_class,
            casting_condition="against_ground" if exposure_class == "against_earth" else "formed",
            cover_reference_surface=cp.cover_reference_surface,
        ),
        code_profile_id=cp.profile_id,
        design_intent=DesignIntentStatus(
            has_structural_analysis_forces=False,
            seismic_zone=seismic_zone,
            seismic_ductility_required=str(seismic_zone or "III").upper() not in ("NONE", "N/A", "0", "I"),
            concrete_grade=concrete_grade,
            rebar_grade=grade_use,
            missing_design_inputs=["APPROVED_DESIGN_FORCES_OR_AST"],
        ),
        bars=bars,
        handling_weight_kg=wt,
        max_bar_length_m=max_len,
        cage_segmentation_required=max_len > cp.max_stock_bar_length_m,
    ).model_dump(mode="json")


def explode_member_cage_to_components(
    document: dict[str, Any],
    member_component_id: str,
) -> dict[str, Any]:
    """Explode a hybrid `reinforcement_model` cage on a host/batched object into individually selectable bar components."""
    from app.services.design.rebar_catalog import build_detailing_component

    components = list(document.get("components") or [])
    target: dict[str, Any] | None = None
    for comp in components:
        if str(comp.get("id") or comp.get("name") or "") == member_component_id:
            target = comp
            break

    if target is None:
        raise ValueError(f"Component '{member_component_id}' not found in document.")

    meta = target.get("metadata") or {}
    rmodel = meta.get("reinforcement_model")
    if not isinstance(rmodel, dict) or not isinstance(rmodel.get("bars"), list) or not rmodel["bars"]:
        raise ValueError(f"Component '{member_component_id}' does not contain an explodable reinforcement_model.")

    # Avoid creating duplicate bars if already exploded onto document
    existing_ids = {str(c.get("id") or "") for c in components}
    tr = target.get("transform") or {}
    origin = tuple(float(v) for v in (tr.get("position") or [0.0, 0.0, 0.0])[:3])
    rot = tuple(float(v) for v in (tr.get("rotation_deg") or [0.0, 0.0, 0.0])[:3])
    code_pid = str(rmodel.get("code_profile_id") or "IN_IS456_2000_IS13920_2016")
    cov_spec = rmodel.get("cover_by_face") or {}
    cov_m = float(cov_spec.get("side_mm") or cov_spec.get("left_mm") or 40.0) / 1000.0
    member_id = str(rmodel.get("member_id") or member_component_id)
    host_raw = str(rmodel.get("host_geometry_id") or member_component_id)
    host_id = host_raw if host_raw in existing_ids else member_component_id

    created: list[dict[str, Any]] = []
    for idx, rb in enumerate(rmodel["bars"], start=1):
        bar_cid = f"{member_component_id}__bar_{idx:03d}"
        if bar_cid in existing_ids:
            continue
        pts_mm = rb.get("centreline_segments_mm") or []
        if len(pts_mm) < 2:
            continue
        pts_m_raw = [[float(p[0]) / 1000.0, float(p[1]) / 1000.0, float(p[2]) / 1000.0] for p in pts_mm]
        # Center each bar's local centerline at its centroid and move the offset into position_m
        # so identical stirrups/crossties share a single instanced native CAD / IFC4 / GPU mesh.
        cx = sum(p[0] for p in pts_m_raw) / len(pts_m_raw)
        cy = sum(p[1] for p in pts_m_raw) / len(pts_m_raw)
        cz = sum(p[2] for p in pts_m_raw) / len(pts_m_raw)
        pts_m = [[round(p[0] - cx, 4), round(p[1] - cy, 4), round(p[2] - cz, 4)] for p in pts_m_raw]
        rx_r, ry_r, rz_r = (math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2]))
        sx_r, cx_r = math.sin(rx_r), math.cos(rx_r)
        sy_r, cy_r = math.sin(ry_r), math.cos(ry_r)
        sz_r, cz_r = math.sin(rz_r), math.cos(rz_r)
        # Extrinsic XYZ (intrinsic ZYX): Rz @ Ry @ Rx
        y1 = cx_r * cy - sx_r * cz
        z1 = sx_r * cy + cx_r * cz
        x2 = cy_r * cx + sy_r * z1
        z2 = -sy_r * cx + cy_r * z1
        ox = cz_r * x2 - sz_r * y1
        oy = sz_r * x2 + cz_r * y1
        oz = z2
        bar_pos = (round(origin[0] + ox, 5), round(origin[1] + oy, 5), round(origin[2] + oz, 5))
        dia = int(round(float(rb.get("diameter_mm") or 16.0)))
        role = str(rb.get("bar_role") or "longitudinal_column")
        shape_c = str(rb.get("shape_code") or "00")

        if role in ("shear_stirrup", "column_tie", "joint_hoop", "boundary_tie"):
            cat_id = "det.rebar.double_stirrup" if str(rb.get("bar_mark") or "") == "S-03" else "det.rebar.stirrup_closed"
        elif role == "crosstie":
            cat_id = "det.rebar.crosstie_seismic"
        elif role == "shear_bent_up" or shape_c == "41":
            cat_id = "det.rebar.cranked_shear"
        elif role == "slab_edge_u" or shape_c == "21":
            cat_id = "det.rebar.u_hairpin"
        elif shape_c in ("11", "12"):
            cat_id = "det.rebar.bent_l_u"
        else:
            cat_id = "det.rebar.longitudinal"

        custom_dims: dict[str, Any] = {
            "diameter_mm": dia,
            "shape_code": shape_c,
        }
        bend_evs = rb.get("bend_events") or []
        if bend_evs:
            ev0 = bend_evs[0]
            if ev0.get("centerline_radius_mm") is not None:
                custom_dims["bend_radius_mm"] = float(ev0["centerline_radius_mm"])
            if ev0.get("mandrel_diameter_mm") is not None and dia > 0:
                custom_dims["mandrel_factor"] = round(float(ev0["mandrel_diameter_mm"]) / float(dia), 2)
        if rb.get("lap_length_mm") is not None:
            custom_dims["lap_length_mm"] = float(rb["lap_length_mm"])
        if rb.get("development_length_mm") is not None:
            custom_dims["development_length_mm"] = float(rb["development_length_mm"])
        if rb.get("hook_angle_deg") is not None:
            custom_dims["hook_angle_deg"] = float(rb["hook_angle_deg"])
        if rb.get("hook_extension_mm") is not None:
            custom_dims["hook_length_mm"] = float(rb["hook_extension_mm"])

        tol_dict = rb.get("tolerances") or {}
        bar_comp = build_detailing_component(
            cat_id,
            component_id=bar_cid,
            position_m=bar_pos,
            rotation_deg=(rot[0], rot[1], rot[2]),
            centerline_m=pts_m,
            custom_dimensions=custom_dims,
            host_component_id=host_id,
            assembly_id=member_id,
            assembly_role=role,
            bar_mark=str(rb.get("bar_mark") or f"B-{idx:02d}"),
            shape_code=shape_c,
            cover_m=cov_m,
            code_profile_id=code_pid,
            shape_standard=rb.get("shape_standard"),
            schedule_dimensions_mm=rb.get("schedule_dimensions_mm"),
            bend_events=bend_evs or None,
            cover_reference_surface=cov_spec.get("cover_reference_surface"),
            bundle_count=rb.get("bundle_count"),
            zone_tag=str(rb.get("zone_tag") or "general"),
            lap_length_mm=rb.get("lap_length_mm"),
            development_length_mm=rb.get("development_length_mm"),
            hook_angle_deg=rb.get("hook_angle_deg"),
            hook_length_mm=rb.get("hook_extension_mm"),
            assembly_order=rb.get("assembly_order"),
            fabrication_tolerance_mm=tol_dict.get("cut_length_tol_mm"),
            placement_tolerance_mm=tol_dict.get("placement_bar_pos_mm"),
            design_source_reference=rb.get("design_source_reference"),
            requested_lod=350,
        )
        bar_comp.setdefault("metadata", {})["exploded_from_member_id"] = member_component_id
        created.append(bar_comp)

    updated_components = components + created
    updated_doc = {**document, "components": updated_components}
    return {
        "member_component_id": member_component_id,
        "member_id": member_id,
        "host_geometry_id": host_id,
        "exploded_count": len(created),
        "components": created,
        "updated_document": updated_doc,
    }
