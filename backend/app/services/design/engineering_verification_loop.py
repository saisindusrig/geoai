"""Closed-Loop Mathematical FEA, Stability Proof & Autonomous Self-Repair Engine (Phase 3).

Takes any `UniversalStructureBlueprint`, proves topological reachability to ground,
solves a multi-load-case 12-DOF 3D Direct Stiffness FEA across ULS/SLS combinations,
enforces global force & moment equilibrium, overturning/sliding/P-Delta stability,
tension-only cable behavior, zero soil-tension foundation design (switching uplift
supports to tension piles or counterweight ballast rather than widening shallow pads),
and runs up to 4 deterministic autonomous auto-sizing iterations with a transparent
Auto-Sizing Diff Table before feeding solved FEA forces into code-profiled rebar cages.
"""

from __future__ import annotations

import copy
import math
from collections import deque
from typing import Any

import numpy as np

from app.core.engineering_constants import (
    GAMMA_WATER_KN_M3,
    RCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
    TIMBER_GRADES_MPA,
)
from app.domain.universal_blueprint import (
    BlueprintMember,
    UniversalStructureBlueprint,
)
from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_structural_section_properties,
)
from app.services.design.bbs_and_clash import (
    check_internal_rebar_clearances,
    generate_bar_bending_schedule,
)
from app.services.design.structural_analysis_adapter import (
    AnalyticalMember,
    AnalyticalNode,
    _material_moduli,
    solve_3d_frame_with_releases,
)
from app.services.design.universal_blueprint_compiler import (
    clamp_foundation_specs_to_spacing,
    compile_universal_blueprint,
    compiled_blueprint_to_document,
    support_footprint_limits,
)

# Ordered deterministic Universal Catalog upsizing progressions (catalog_id, variant_id)
_STEEL_TUBE_LADDER: list[tuple[str, str]] = [
    ("str_steel_hollow_section", "CHS-168X6"),
    ("str_steel_hollow_section", "SHS-150X150X6"),
    ("str_steel_hollow_section", "RHS-200X100X6"),
    ("str_steel_i_section", "ISMB-300"),
    ("str_steel_i_section", "ISMB-400"),
    ("str_steel_i_section", "W18X50"),
    ("str_steel_peb_tapered", "PLATE-GIRDER-900"),
]

_STEEL_BEAM_LADDER: list[tuple[str, str]] = [
    ("str_steel_i_section", "ISMB-300"),
    ("str_steel_i_section", "ISMB-400"),
    ("str_steel_i_section", "ISHB-350"),
    ("str_steel_i_section", "W18X50"),
    ("str_steel_peb_tapered", "PLATE-GIRDER-900"),
]

_RCC_BEAM_LADDER: list[tuple[str, str]] = [
    ("str_rcc_beam", "RCC-BM-230X400"),
    ("str_rcc_beam", "RCC-BM-300X500"),
    ("str_rcc_beam", "RCC-TR-450X900"),
]

_RCC_COL_LADDER: list[tuple[str, str]] = [
    ("str_rcc_column", "RCC-COL-400X400"),
    ("str_rcc_column", "RCC-COL-450X600"),
    ("str_rcc_column", "RCC-PED-700X700"),
]

_TIMBER_LADDER: list[tuple[str, str]] = [
    ("str_timber_glulam", "GL28H-200X640"),
    ("str_timber_glulam", "GL32H-240X900-ARCH"),
]

_RESTRAINT_DOFS: dict[str, int] = {
    "none": 0,
    "roller_z": 1,
    "roller": 1,
    "roller_x": 2,
    "roller_y": 2,
    "pinned": 3,
    "fixed": 6,
}


def audit_blueprint_topology(blueprint: UniversalStructureBlueprint) -> dict[str, Any]:
    """Graph reachability & support kinematics audit — detects every floating node/member/surface."""
    adj: dict[str, set[str]] = {n.id: set() for n in blueprint.nodes}
    for m in blueprint.members:
        adj[m.node_i].add(m.node_j)
        adj[m.node_j].add(m.node_i)

    grounded = [n.id for n in blueprint.nodes if n.restraint != "none"]
    visited: set[str] = set()
    q: deque[str] = deque(grounded)
    for g in grounded:
        visited.add(g)
    while q:
        cur = q.popleft()
        for nb in adj.get(cur, ()):
            if nb not in visited:
                visited.add(nb)
                q.append(nb)

    floating_nodes = sorted(n.id for n in blueprint.nodes if n.id not in visited)
    floating_members = sorted(
        m.id for m in blueprint.members if m.node_i not in visited or m.node_j not in visited
    )
    floating_surfaces: list[str] = []
    for s in blueprint.surfaces:
        s_refs = list(s.support_node_ids or s.boundary_node_ids)
        if not s_refs or any(nid not in visited for nid in s_refs):
            floating_surfaces.append(s.id)

    total_restraint_dofs = sum(_RESTRAINT_DOFS.get(n.restraint, 0) for n in blueprint.nodes)
    issues: list[str] = []
    if not grounded:
        issues.append("No grounded support nodes defined (at least 1 fixed or 3 non-collinear pinned supports required).")
    if total_restraint_dofs < 6:
        issues.append(
            f"Insufficient global support restraints ({total_restraint_dofs} DOFs restrained; minimum 6 required for 3D static stability)."
        )
    if floating_nodes:
        issues.append(f"Disconnected/floating nodes with no load path to ground: {', '.join(floating_nodes)}")
    if floating_members:
        issues.append(f"Disconnected/floating members: {', '.join(floating_members)}")
    if floating_surfaces:
        issues.append(f"Unsupported/floating surfaces: {', '.join(floating_surfaces)}")

    return {
        "passed": len(issues) == 0,
        "node_count": len(blueprint.nodes),
        "member_count": len(blueprint.members),
        "surface_count": len(blueprint.surfaces),
        "grounded_node_ids": sorted(grounded),
        "restrained_dof_count": total_restraint_dofs,
        "floating_node_ids": floating_nodes,
        "floating_member_ids": floating_members,
        "floating_surface_ids": sorted(floating_surfaces),
        "issues": issues,
    }


def compute_overturning_safety_factor(
    gravity_points: list[tuple[float, float, float, float]],
    lateral_points: list[tuple[float, float, float, float, float, float]],
    support_xy_z: list[tuple[float, float, float]],
    *,
    gravity_factor: float = 0.9,
    tension_anchors: list[tuple[float, float, float, float]] | None = None,
) -> dict[str, Any]:
    """Exact overturning & sliding stability calculation about the support footprint edges.

    Parameters
    ----------
    gravity_points:
        List of `(x, y, z, weight_kn)` where `weight_kn >= 0` is downward dead weight.
    lateral_points:
        List of `(x, y, z, fx_kn, fy_kn, fz_uplift_kn)` where `fz_uplift_kn >= 0` is upward suction.
    support_xy_z:
        List of `(x, y, z)` coordinates of grounded supports.
    """
    if not support_xy_z:
        return {
            "overturning_fs": 0.0,
            "sliding_fs": 0.0,
            "resisting_moment_knm": 0.0,
            "overturning_moment_knm": 0.0,
            "governing_edge": "none",
            "passed": False,
        }

    xs = [p[0] for p in support_xy_z]
    ys = [p[1] for p in support_xy_z]
    z_base = min(p[2] for p in support_xy_z)
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)

    total_dl = sum(max(0.0, g[3]) for g in gravity_points)
    total_uplift = sum(max(0.0, lp[5]) for lp in lateral_points)
    total_fx = sum(lp[3] for lp in lateral_points)
    total_fy = sum(lp[4] for lp in lateral_points)
    v_base = math.hypot(total_fx, total_fy)

    edges = [
        ("+X_leeward", "x", x_max, 1.0),
        ("-X_leeward", "x", x_min, -1.0),
        ("+Y_leeward", "y", y_max, 1.0),
        ("-Y_leeward", "y", y_min, -1.0),
    ]

    best_edge = "+X_leeward"
    min_fs_ot = 999.0
    gov_m_res = 0.0
    gov_m_ot = 0.0

    for label, axis, edge_coord, sign in edges:
        m_res = 0.0
        m_ot = 0.0
        for gx, gy, _gz, w_kn in gravity_points:
            if w_kn <= 0.0:
                continue
            coord = gx if axis == "x" else gy
            signed_arm = sign * (edge_coord - coord)
            if signed_arm >= 0.0:
                m_res += gravity_factor * w_kn * signed_arm
            else:
                # Overhanging gravity past the tipping edge contributes to overturning
                m_ot += w_kn * abs(signed_arm)

        # Tension pile anchors provide verified tie-down resisting moment about the tipping edge
        for ax, ay, _az, t_cap_kn in (tension_anchors or ()):
            if t_cap_kn <= 0.0:
                continue
            coord = ax if axis == "x" else ay
            arm = max(0.0, sign * (edge_coord - coord))
            m_res += t_cap_kn * arm

        for lx, ly, lz, fx, fy, fz_up in lateral_points:
            h_arm = max(0.0, lz - z_base)
            lat_f = (sign * fx) if axis == "x" else (sign * fy)
            if lat_f > 0.0:
                m_ot += lat_f * h_arm
            if fz_up > 0.0:
                coord = lx if axis == "x" else ly
                up_arm = max(0.0, sign * (edge_coord - coord))
                m_ot += fz_up * up_arm

        if m_ot > 1e-6:
            fs_edge = m_res / m_ot
            if fs_edge < min_fs_ot:
                min_fs_ot = fs_edge
                best_edge = label
                gov_m_res = m_res
                gov_m_ot = m_ot

    if min_fs_ot >= 999.0:
        # No overturning moment applied — compute resisting moment about +X edge for reporting
        gov_m_res = sum(gravity_factor * max(0.0, g[3]) * max(0.0, x_max - g[0]) for g in gravity_points)
        gov_m_ot = 0.0

    net_down = max(0.0, gravity_factor * total_dl - total_uplift)
    mu_friction = 0.45
    # Deep tension piles also provide lateral dowel/soil shear resistance (conservative 25% of uplift capacity)
    pile_lateral_kn = sum(0.25 * max(0.0, ta[3]) for ta in (tension_anchors or ()))
    fs_sl = ((mu_friction * net_down + pile_lateral_kn) / v_base) if v_base > 1e-6 else 999.0

    return {
        "overturning_fs": round(min(999.0, min_fs_ot), 4),
        "sliding_fs": round(min(999.0, fs_sl), 4),
        "resisting_moment_knm": round(gov_m_res, 3),
        "overturning_moment_knm": round(gov_m_ot, 3),
        "governing_edge": best_edge,
        "total_dead_weight_kn": round(total_dl, 3),
        "total_base_shear_kn": round(v_base, 3),
        "passed": (min_fs_ot >= 1.5) and (fs_sl >= 1.5),
    }


def _extract_blueprint_analytical_model(
    blueprint: UniversalStructureBlueprint,
    compiled: dict[str, Any],
    *,
    include_member_self_weight: bool = True,
) -> tuple[list[AnalyticalNode], list[AnalyticalMember], dict[str, dict[str, Any]]]:
    """Build exact AnalyticalNode & AnalyticalMember arrays + per-segment metadata."""
    nodes: list[AnalyticalNode] = []
    for nid, (x, y, z) in sorted(compiled["int_node_xyz"].items()):
        nodes.append(
            AnalyticalNode(
                id=nid,
                x=float(x),
                y=float(y),
                z=float(z),
                restraint=str(compiled["int_node_restraint"].get(nid) or "none"),
            )
        )

    members: list[AnalyticalMember] = []
    seg_meta: dict[str, dict[str, Any]] = {}

    for comp in compiled["frame_components"]:
        u = comp.get("universal") or {}
        geom_dict = u.get("geometry") or {}
        sp = geom_dict.get("start_pt_m")
        ep = geom_dict.get("end_pt_m")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) == 3 and len(ep) == 3):
            continue
        nid_i = int(geom_dict["analytical_node_i"])
        nid_j = int(geom_dict["analytical_node_j"])

        ug = UniversalGeometryMeta.model_validate(geom_dict)
        props = compute_structural_section_properties(ug)
        mat = u.get("material") or {}
        eng = u.get("engineering") or {}
        fam = str(mat.get("family") or "steel")
        density = float(mat.get("density_kg_m3") or (RCC_DENSITY_KG_M3 if fam == "concrete" else (TIMBER_GRADES_MPA["GL32h"]["density_kg_m3"] if fam == "timber" else STEEL_DENSITY_KG_M3)))
        fy = float(eng.get("yield_strength_mpa") or (30.0 if fam == "concrete" else (28.0 if fam == "timber" else 350.0)))
        E_kpa, G_kpa = _material_moduli(fam, fy)

        meta = comp.get("metadata") or {}
        role = str(meta.get("blueprint_role") or (u.get("construction") or {}).get("assembly_role") or "beam")
        if role == "cable":
            # High-tensile spiral strand cable: Es = 165 GPa, negligible bending stiffness
            E_kpa = 165_000_000.0
            G_kpa = 63_000_000.0
            fy = max(fy, 1570.0)

        d_m = (
            ((float(geom_dict["start_depth_mm"]) + float(geom_dict["end_depth_mm"])) * 0.5 / 1000.0)
            if (geom_dict.get("start_depth_mm") and geom_dict.get("end_depth_mm"))
            else float(geom_dict.get("height_mm") or geom_dict.get("outer_diameter_mm") or geom_dict.get("diameter_mm") or 300.0) / 1000.0
        )
        w_m = float(geom_dict.get("width_mm") or geom_dict.get("flange_width_mm") or geom_dict.get("outer_diameter_mm") or 200.0) / 1000.0

        w_sw = (props["A_m2"] * density * GAMMA_WATER_KN_M3 / 1000.0) if include_member_self_weight else 0.0
        w_dl_sup = float(geom_dict.get("load_udl_kn_m") or 0.0)
        w_ll = float(meta.get("live_udl_kn_m") or 0.0)

        am = AnalyticalMember(
            component_id=str(comp["id"]),
            name=str(comp.get("name") or comp["id"]),
            material_family=fam,
            yield_mpa=fy,
            role=role,
            node_i=nid_i,
            node_j=nid_j,
            E_kpa=E_kpa,
            G_kpa=G_kpa,
            A_m2=props["A_m2"],
            Iy_m4=props["Iy_m4"],
            Iz_m4=props["Iz_m4"],
            J_m4=props["J_m4"],
            Zy_m3=props["Zy_m3"],
            Zz_m3=props["Zz_m3"],
            width_m=max(0.02, w_m),
            depth_m=max(0.02, d_m),
            end_release_i="pinned" if role == "cable" else str(geom_dict.get("end_release_i") or "fixed"),
            end_release_j="pinned" if role == "cable" else str(geom_dict.get("end_release_j") or "fixed"),
            udl_z_kn_m=w_sw + w_dl_sup,
        )
        members.append(am)
        seg_meta[am.component_id] = {
            "blueprint_member_id": str(meta.get("blueprint_member_id") or am.component_id),
            "role": role,
            "tension_only": bool(meta.get("tension_only") or role == "cable"),
            "w_dl_kn_m": w_sw + w_dl_sup,
            "w_ll_kn_m": w_ll,
            "w_sw_kn_m": w_sw,
            "density_kg_m3": density,
            "catalog_id": str((u.get("identity") or {}).get("catalog_id") or ""),
            "variant_id": str((u.get("identity") or {}).get("variant") or ""),
            "group": str(meta.get("blueprint_group") or "primary"),
        }

    return nodes, members, seg_meta


def _load_combination_factors(design_code: str) -> dict[str, dict[str, float]]:
    if "ACI" in design_code or "AISC" in design_code:
        return {
            "ULS-1": {"DL": 1.2, "LL": 1.6, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
            "ULS-2X": {"DL": 1.2, "LL": 1.0, "WL_X": 1.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
            "ULS-2Y": {"DL": 1.2, "LL": 1.0, "WL_X": 0.0, "WL_Y": 1.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
            "ULS-3X": {"DL": 1.2, "LL": 1.0, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 1.0, "EQ_Y": 0.0},
            "ULS-3Y": {"DL": 1.2, "LL": 1.0, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 1.0},
            "ULS-4": {"DL": 0.9, "LL": 0.0, "WL_X": 1.0, "WL_Y": 0.0, "WL_UP": 1.5, "EQ_X": 0.0, "EQ_Y": 0.0},
            "SLS-1": {"DL": 1.0, "LL": 1.0, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
            "SLS-2X": {"DL": 1.0, "LL": 0.0, "WL_X": 1.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
            "SLS-2Y": {"DL": 1.0, "LL": 0.0, "WL_X": 0.0, "WL_Y": 1.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        }
    return {
        "ULS-1": {"DL": 1.5, "LL": 1.5, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        "ULS-2X": {"DL": 1.2, "LL": 1.2, "WL_X": 1.2, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        "ULS-2Y": {"DL": 1.2, "LL": 1.2, "WL_X": 0.0, "WL_Y": 1.2, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        "ULS-3X": {"DL": 1.2, "LL": 1.2, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 1.2, "EQ_Y": 0.0},
        "ULS-3Y": {"DL": 1.2, "LL": 1.2, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 1.2},
        "ULS-4": {"DL": 0.9, "LL": 0.0, "WL_X": 1.0, "WL_Y": 0.0, "WL_UP": 1.5, "EQ_X": 0.0, "EQ_Y": 0.0},
        "SLS-1": {"DL": 1.0, "LL": 1.0, "WL_X": 0.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        "SLS-2X": {"DL": 1.0, "LL": 0.0, "WL_X": 1.0, "WL_Y": 0.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
        "SLS-2Y": {"DL": 1.0, "LL": 0.0, "WL_X": 0.0, "WL_Y": 1.0, "WL_UP": 0.0, "EQ_X": 0.0, "EQ_Y": 0.0},
    }


def _evaluate_member_dcr(
    m: AnalyticalMember,
    *,
    N_u: float,
    N_axial_min: float,
    N_axial_max: float,
    V_u: float,
    M_uy: float,
    M_uz: float,
    L_eff: float,
    L_defl: float | None = None,
    defl_sls_mm: float,
    role: str,
    tension_only: bool,
) -> dict[str, Any]:
    """Compute governing member strength DCR, buckling check, cable tension-only check, and SLS deflection ratio."""
    # Deflection limits by member role (using full member span L_defl, not halved buckling segment)
    span_defl = float(L_defl if L_defl is not None else L_eff)
    if role == "cantilever":
        defl_denom = 180.0
    elif role in ("glazing_header", "curtain_header"):
        defl_denom = 360.0
    else:
        defl_denom = 250.0
    defl_limit_mm = (span_defl * 1000.0) / defl_denom
    defl_util = defl_sls_mm / max(1.0, defl_limit_mm)

    # Mandatory Safeguard: tension-only cable check
    if tension_only or role == "cable":
        if N_axial_min < -0.5:
            return {
                "strength_dcr": 9.99,
                "deflection_ratio": round(defl_util, 4),
                "governing_dcr": 9.99,
                "governing_mode": "CABLE_COMPRESSION_SLACK",
                "cable_slack": True,
                "min_axial_kn": round(N_axial_min, 3),
                "max_tension_kn": round(max(0.0, N_axial_max), 3),
                "passed": False,
            }
        T_cap_kn = 0.85 * m.A_m2 * (m.yield_mpa * 1000.0) / 1.25
        t_dcr = max(0.0, N_axial_max) / max(1.0, T_cap_kn)
        return {
            "strength_dcr": round(t_dcr, 4),
            "deflection_ratio": round(defl_util, 4),
            "governing_dcr": round(t_dcr, 4),
            "governing_mode": "Cable Axial Tension",
            "cable_slack": False,
            "min_axial_kn": round(N_axial_min, 3),
            "max_tension_kn": round(max(0.0, N_axial_max), 3),
            "passed": t_dcr <= 1.0,
        }

    fam = m.material_family.lower()
    N_comp = max(0.0, -N_axial_min)
    M_comb = math.hypot(M_uy, M_uz)

    # Euler critical buckling load for compression reduction
    I_min = min(m.Iy_m4, m.Iz_m4)
    K_eff = 2.0 if role == "cantilever" else (1.0 if (m.end_release_i == "pinned" or m.end_release_j == "pinned") else 0.85)
    P_euler = (math.pi**2 * m.E_kpa * I_min) / max(1e-4, (K_eff * L_eff) ** 2)

    if fam == "concrete":
        fck = max(20.0, m.yield_mpa)
        b_m, d_m = m.width_m, m.depth_m
        d_eff = max(0.08, d_m - 0.045)
        # Design moment capacity (singly + compression steel ~1.5% limit under IS 456)
        M_cap = max(12.0, 0.148 * fck * 1000.0 * b_m * d_eff * d_eff)
        V_cap = max(20.0, 0.065 * math.sqrt(fck) * 1000.0 * b_m * d_eff * 4.0)
        P_squash = 0.45 * fck * 1000.0 * m.A_m2 + 0.67 * 500_000.0 * (0.015 * m.A_m2)
        P_cap = min(P_squash, 0.65 * P_euler) if N_comp > 1e-3 else P_squash
        pm_dcr = (N_u / max(1.0, P_cap)) + (M_comb / max(1.0, M_cap))
        v_dcr = V_u / max(1.0, V_cap)
    elif fam == "timber":
        fmd = max(14.0, m.yield_mpa) * 0.8 / 1.25
        fvd = 2.5 * 0.8 / 1.25
        fcd = 0.85 * fmd
        M_cap = max(5.0, fmd * 1000.0 * m.Zy_m3)
        V_cap = max(10.0, (2.0 / 3.0) * fvd * 1000.0 * m.A_m2)
        P_squash = fcd * 1000.0 * m.A_m2
        lam_rel = math.sqrt(P_squash / max(1.0, P_euler))
        kc = 1.0 / (0.5 * (1.0 + 0.1 * max(0.0, lam_rel - 0.3) + lam_rel**2) + math.sqrt(max(1e-6, (0.5 * (1.0 + 0.1 * max(0.0, lam_rel - 0.3) + lam_rel**2)) ** 2 - lam_rel**2))) if lam_rel > 0.3 else 1.0
        P_cap = max(1.0, kc * P_squash) if N_comp > 1e-3 else P_squash
        pm_dcr = (N_u / P_cap) + (M_uy / max(1.0, M_cap)) + (M_uz / max(1.0, fmd * 1000.0 * m.Zz_m3))
        v_dcr = V_u / V_cap
    else:
        # Structural steel (IS 800 / AISC 360 interaction with Perry-Robertson / Euler buckling)
        fy_d = max(220.0, m.yield_mpa) * 1000.0 / 1.10
        P_y = fy_d * m.A_m2
        if N_comp > 1e-3:
            lam = math.sqrt(P_y / max(1.0, P_euler))
            phi = 0.5 * (1.0 + 0.34 * max(0.0, lam - 0.2) + lam**2)
            chi = min(1.0, 1.0 / (phi + math.sqrt(max(1e-6, phi**2 - lam**2))))
            P_cap = max(1.0, chi * P_y)
        else:
            P_cap = P_y
        M_cap_y = max(5.0, fy_d * m.Zy_m3 * 1.10)
        M_cap_z = max(5.0, fy_d * m.Zz_m3 * 1.10)
        V_cap = max(10.0, (fy_d / math.sqrt(3.0)) * (0.55 * m.A_m2))
        pm_dcr = (N_u / P_cap) + (M_uy / M_cap_y) + (M_uz / M_cap_z)
        v_dcr = V_u / V_cap

    strength_dcr = max(pm_dcr, v_dcr)
    gov_dcr = max(strength_dcr, defl_util)
    if defl_util > strength_dcr and defl_util > 1.0:
        gov_mode = f"SLS Deflection (L/{int(defl_denom)})"
    elif v_dcr > pm_dcr:
        gov_mode = "Shear"
    else:
        gov_mode = "Combined Axial + Flexure / Buckling"

    return {
        "strength_dcr": round(strength_dcr, 4),
        "deflection_ratio": round(defl_util, 4),
        "deflection_limit_mm": round(defl_limit_mm, 2),
        "governing_dcr": round(gov_dcr, 4),
        "governing_mode": gov_mode,
        "cable_slack": False,
        "passed": (strength_dcr <= 1.0) and (defl_util <= 1.0),
    }


def _evaluate_foundations(
    blueprint: UniversalStructureBlueprint,
    compiled: dict[str, Any],
    foundation_specs: dict[str, dict[str, Any]],
    combo_results: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, float]]]:
    """Check bearing pressure, eccentricity, punching shear, AND zero soil-tension uplift on every support."""
    sbc = float(blueprint.soil_bearing_kpa)
    node_id_to_int = compiled["node_id_to_int"]
    grounded = [bn for bn in blueprint.nodes if bn.restraint != "none"]
    checks: list[dict[str, Any]] = []
    support_design_forces: dict[str, dict[str, float]] = {}

    for bn in grounded:
        nid_int = node_id_to_int[bn.id]
        spec_f = foundation_specs.get(bn.id) or {
            "kind": "tension_piles" if blueprint.subsystems.foundation_system == "pile_cap" else "pad",
            "width_m": 2.2,
            "length_m": 2.2,
            "depth_m": 0.55,
        }
        f_kind = str(spec_f.get("kind") or "pad")

        # Gather service compression, ultimate compression, and ULS-4 uplift reaction
        sls_p_max = 0.0
        sls_mx_max = 0.0
        sls_my_max = 0.0
        uls_p_max = 0.0
        uls_v_max = 0.0
        uls_mx_max = 0.0
        uls_my_max = 0.0
        rz_uls4 = 0.0

        for cname, res in combo_results.items():
            r = (res.get("reactions") or {}).get(nid_int) or {}
            rz = float(r.get("Fz_kn") or 0.0)
            rx = float(r.get("Fx_kn") or 0.0)
            ry = float(r.get("Fy_kn") or 0.0)
            mx = abs(float(r.get("Mx_knm") or 0.0))
            my = abs(float(r.get("My_knm") or 0.0))
            if cname == "ULS-4":
                rz_uls4 = rz
            if cname.startswith("SLS"):
                sls_p_max = max(sls_p_max, max(0.0, rz))
                sls_mx_max = max(sls_mx_max, mx)
                sls_my_max = max(sls_my_max, my)
            else:
                uls_p_max = max(uls_p_max, max(0.0, rz))
                uls_v_max = max(uls_v_max, math.hypot(rx, ry))
                uls_mx_max = max(uls_mx_max, mx)
                uls_my_max = max(uls_my_max, my)

        net_uplift_kn = max(0.0, -rz_uls4)
        support_design_forces[f"support:{bn.id}"] = {
            "N_u_kn": round(uls_p_max, 2),
            "M_ux_knm": round(uls_mx_max, 2),
            "M_uy_knm": round(uls_my_max, 2),
            "V_u_kn": round(uls_v_max, 2),
            "T_u_kn": round(net_uplift_kn, 2),
        }

        if f_kind == "tension_piles":
            footprint_limit = support_footprint_limits(blueprint).get(bn.id)
            cap_w = float(spec_f.get("cap_width_m") or 2.6)
            if footprint_limit is not None:
                cap_w = min(cap_w, max(0.60, footprint_limit))
            cap_d = float(spec_f.get("cap_depth_m") or 1.0)
            pile_n = max(1, int(spec_f.get("pile_count") or 4))
            pile_len = float(spec_f.get("pile_length_m") or 12.0)
            pile_dia_m = float(spec_f.get("pile_dia_mm") or 600.0) / 1000.0
            if cap_w < 1.15:
                pile_n = 1
                pile_dia_m = min(pile_dia_m, max(0.30, round(cap_w * 0.50, 3)))
            elif cap_w < 1.80:
                pile_n = min(pile_n, 2)
                pile_dia_m = min(pile_dia_m, 0.38)
            elif cap_w < 2.20:
                pile_n = min(pile_n, 4)
                pile_dia_m = min(pile_dia_m, 0.50)
            # Skin-friction uplift resistance (conservative f_s = 35 kPa, FS = 2.5) + self-weight of cap/piles
            cap_wt_kn = cap_w * cap_w * cap_d * 24.5
            shaft_area_each = math.pi * pile_dia_m * pile_len
            uplift_cap_kn = 0.9 * cap_wt_kn + pile_n * (shaft_area_each * 35.0 / 2.5)
            # Compression capacity: shaft + end bearing (scaled conservatively with SBC)
            comp_cap_kn = pile_n * (shaft_area_each * 45.0 / 2.5 + (math.pi * 0.25 * pile_dia_m**2) * (sbc * 4.5))
            up_util = net_uplift_kn / max(1.0, uplift_cap_kn)
            comp_util = uls_p_max / max(1.0, comp_cap_kn)
            gov_util = max(up_util, comp_util)
            eq_pressure_kpa = round(sls_p_max / max(0.25, cap_w * cap_w), 2)
            checks.append(
                {
                    "node_id": bn.id,
                    "foundation_kind": "tension_piles",
                    "cap_width_m": round(cap_w, 2),
                    "pile_count": pile_n,
                    "pile_length_m": round(pile_len, 2),
                    "service_compression_kn": round(sls_p_max, 2),
                    "bearing_pressure_kpa": eq_pressure_kpa,
                    "uls4_reaction_kn": round(rz_uls4, 2),
                    "net_uplift_kn": round(net_uplift_kn, 2),
                    "uplift_capacity_kn": round(uplift_cap_kn, 2),
                    "compression_capacity_kn": round(comp_cap_kn, 2),
                    "utilization": round(gov_util, 4),
                    "uplift_soil_tension_violation": False,
                    "soil_bearing_kpa": sbc,
                    "soil_bearing_source": blueprint.soil_bearing_source,
                    "governing_mode": "Tension Pile Uplift" if up_util >= comp_util else "Pile Group Bearing",
                    "passed": gov_util <= 1.0,
                }
            )
        else:
            pad_w = float(spec_f.get("width_m") or 2.2)
            pad_l = float(spec_f.get("length_m") or pad_w)
            pad_d = float(spec_f.get("depth_m") or 0.55)
            pad_wt_kn = pad_w * pad_l * pad_d * 24.5
            area = pad_w * pad_l
            sx_m3 = (pad_l * pad_w * pad_w) / 6.0
            sy_m3 = (pad_w * pad_l * pad_l) / 6.0

            # Zero Soil-Tension Check under ULS-4 (0.9 DL + 1.5 WL_uplift)
            # Net uplift after accounting for 0.9 * footing self-weight
            unbalanced_uplift = net_uplift_kn - (0.9 * pad_wt_kn if f_kind == "counterweight_ballast" else 0.0)
            uplift_violation = (f_kind == "pad" and net_uplift_kn > 0.5) or (
                f_kind == "counterweight_ballast" and unbalanced_uplift > 0.5
            )

            p_total_serv = sls_p_max + pad_wt_kn
            q_max = (p_total_serv / max(0.1, area)) + (sls_my_max / max(0.01, sx_m3)) + (sls_mx_max / max(0.01, sy_m3))
            q_min = (p_total_serv / max(0.1, area)) - (sls_my_max / max(0.01, sx_m3)) - (sls_mx_max / max(0.01, sy_m3))
            ecc_x = sls_my_max / max(1.0, p_total_serv)
            ecc_y = sls_mx_max / max(1.0, p_total_serv)
            ecc_ok = (ecc_x <= pad_w / 6.0 + 1e-4) and (ecc_y <= pad_l / 6.0 + 1e-4) and (q_min >= -1e-3)

            bearing_util = q_max / max(1.0, sbc)
            # Two-way punching shear check at d/2 perimeter (IS 456 Cl. 31.6: tau_c = 0.25*sqrt(fck) MPa)
            d_eff = max(0.20, pad_d - 0.075)
            b0 = 4.0 * (0.45 + d_eff)
            tau_c_kpa = 0.25 * math.sqrt(30.0) * 1000.0
            punch_util = uls_p_max / max(1.0, tau_c_kpa * b0 * d_eff)
            gov_util = max(bearing_util, punch_util, 2.5 if uplift_violation else 0.0, 1.25 if not ecc_ok else 0.0)

            gov_mode = (
                "UPLIFT_SOIL_TENSION"
                if uplift_violation
                else ("Bearing Pressure > SBC" if bearing_util >= punch_util and bearing_util > 1.0 else ("Eccentricity > B/6" if not ecc_ok else ("Punching Shear" if punch_util > 1.0 else "Bearing Pressure OK")))
            )
            checks.append(
                {
                    "node_id": bn.id,
                    "foundation_kind": f_kind,
                    "width_m": round(pad_w, 2),
                    "length_m": round(pad_l, 2),
                    "depth_m": round(pad_d, 2),
                    "service_compression_kn": round(sls_p_max, 2),
                    "uls4_reaction_kn": round(rz_uls4, 2),
                    "net_uplift_kn": round(net_uplift_kn, 2),
                    "bearing_pressure_kpa": round(q_max, 2),
                    "min_bearing_kpa": round(q_min, 2),
                    "soil_bearing_kpa": sbc,
                    "soil_bearing_source": blueprint.soil_bearing_source,
                    "eccentricity_ok": ecc_ok,
                    "punching_shear_util": round(punch_util, 4),
                    "utilization": round(gov_util, 4),
                    "uplift_soil_tension_violation": uplift_violation,
                    "governing_mode": gov_mode,
                    "passed": (not uplift_violation) and ecc_ok and (bearing_util <= 1.0) and (punch_util <= 1.0),
                }
            )

    return checks, support_design_forces


def run_blueprint_fea(
    blueprint: UniversalStructureBlueprint,
    compiled: dict[str, Any],
    *,
    foundation_specs: dict[str, dict[str, Any]] | None = None,
    include_member_self_weight: bool = True,
    include_environmental_loads: bool = True,
) -> dict[str, Any]:
    """Run full multi-load-case 12-DOF 3D DSM FEA, equilibrium, stability, member & foundation checks."""
    nodes, members, seg_meta = _extract_blueprint_analytical_model(
        blueprint, compiled, include_member_self_weight=include_member_self_weight
    )
    node_map_int = {n.id: n for n in nodes}

    # Base nodal loads from blueprint nodes + surface tributaries
    base_loads = compiled["node_nodal_loads"]
    dl_nodal: dict[int, list[float]] = {n.id: list(base_loads.get(n.id, {}).get("DL", [0.0, 0.0, 0.0])) for n in nodes}
    ll_nodal: dict[int, list[float]] = {n.id: list(base_loads.get(n.id, {}).get("LL", [0.0, 0.0, 0.0])) for n in nodes}
    wl_x_nodal: dict[int, list[float]] = {n.id: [0.0, 0.0, 0.0] for n in nodes}
    wl_y_nodal: dict[int, list[float]] = {n.id: [0.0, 0.0, 0.0] for n in nodes}
    wl_up_nodal: dict[int, list[float]] = {n.id: [0.0, 0.0, 0.0] for n in nodes}

    # Wind pressure q_z = 0.6 * 1e-3 * V^2 (kPa)
    q_wind_kpa = 0.6 * 1e-3 * (float(blueprint.wind_speed_m_s) ** 2)
    z_min = min((n.z for n in nodes), default=0.0)
    z_max = max((n.z for n in nodes), default=0.0)
    total_height_m = max(1.0, z_max - z_min)

    for n in nodes:
        raw_wl = base_loads.get(n.id, {}).get("WL", [0.0, 0.0, 0.0])
        wl_x_nodal[n.id][0] += float(raw_wl[0])
        wl_y_nodal[n.id][1] += float(raw_wl[1])
        wl_up_nodal[n.id][2] += max(0.0, float(raw_wl[2]))

    if include_environmental_loads:
        # Add frame projected drag wind on elevated members
        for m in members:
            ni, nj = node_map_int[m.node_i], node_map_int[m.node_j]
            L = math.sqrt((nj.x - ni.x) ** 2 + (nj.y - ni.y) ** 2 + (nj.z - ni.z) ** 2)
            drag_kn = 0.5 * 1.2 * q_wind_kpa * max(m.width_m, m.depth_m) * L
            if ni.restraint == "none":
                wl_x_nodal[ni.id][0] += drag_kn
                wl_y_nodal[ni.id][1] += drag_kn
            if nj.restraint == "none":
                wl_x_nodal[nj.id][0] += drag_kn
                wl_y_nodal[nj.id][1] += drag_kn

    # Compute lumped seismic weights per node (DL + 0.25*LL)
    node_weight_kn: dict[int, float] = {n.id: max(0.0, -dl_nodal[n.id][2] - 0.25 * ll_nodal[n.id][2]) for n in nodes}
    for m in members:
        ni, nj = node_map_int[m.node_i], node_map_int[m.node_j]
        L = math.sqrt((nj.x - ni.x) ** 2 + (nj.y - ni.y) ** 2 + (nj.z - ni.z) ** 2)
        sm = seg_meta[m.component_id]
        w_m_total = max(0.0, (sm["w_dl_kn_m"] + 0.25 * sm["w_ll_kn_m"]) * L)
        node_weight_kn[ni.id] += 0.5 * w_m_total
        node_weight_kn[nj.id] += 0.5 * w_m_total

    eq_x_nodal: dict[int, list[float]] = {n.id: [0.0, 0.0, 0.0] for n in nodes}
    eq_y_nodal: dict[int, list[float]] = {n.id: [0.0, 0.0, 0.0] for n in nodes}
    if include_environmental_loads and blueprint.seismic_zone_factor > 0.0:
        a_h = (blueprint.seismic_zone_factor * 0.5) * (blueprint.importance_factor / blueprint.response_reduction_factor) * 2.5
        total_w = sum(node_weight_kn.values())
        v_seismic = a_h * total_w
        wh2 = {
            n.id: node_weight_kn[n.id] * (max(0.0, n.z - z_min) ** 2)
            for n in nodes
            if n.restraint == "none" and (n.z - z_min) > 0.05
        }
        sum_wh2 = sum(wh2.values())
        if sum_wh2 > 1e-6 and v_seismic > 1e-6:
            for nid, val in wh2.items():
                fi = v_seismic * (val / sum_wh2)
                eq_x_nodal[nid][0] += fi
                eq_y_nodal[nid][1] += fi

    # Solve all governing load combinations
    combos = _load_combination_factors(blueprint.design_code)
    combo_results: dict[str, dict[str, Any]] = {}
    any_singular = False
    max_eq_force_res = 0.0
    max_eq_mom_res = 0.0

    for cname, fac in combos.items():
        nodal6: dict[int, tuple[float, float, float, float, float, float]] = {}
        for n in nodes:
            fx = (
                fac["DL"] * dl_nodal[n.id][0]
                + fac["LL"] * ll_nodal[n.id][0]
                + fac["WL_X"] * wl_x_nodal[n.id][0]
                + fac["WL_Y"] * wl_y_nodal[n.id][0]
                + fac["WL_UP"] * wl_up_nodal[n.id][0]
                + fac["EQ_X"] * eq_x_nodal[n.id][0]
                + fac["EQ_Y"] * eq_y_nodal[n.id][0]
            )
            fy = (
                fac["DL"] * dl_nodal[n.id][1]
                + fac["LL"] * ll_nodal[n.id][1]
                + fac["WL_X"] * wl_x_nodal[n.id][1]
                + fac["WL_Y"] * wl_y_nodal[n.id][1]
                + fac["WL_UP"] * wl_up_nodal[n.id][1]
                + fac["EQ_X"] * eq_x_nodal[n.id][1]
                + fac["EQ_Y"] * eq_y_nodal[n.id][1]
            )
            fz = (
                fac["DL"] * dl_nodal[n.id][2]
                + fac["LL"] * ll_nodal[n.id][2]
                + fac["WL_X"] * wl_x_nodal[n.id][2]
                + fac["WL_Y"] * wl_y_nodal[n.id][2]
                + fac["WL_UP"] * wl_up_nodal[n.id][2]
                + fac["EQ_X"] * eq_x_nodal[n.id][2]
                + fac["EQ_Y"] * eq_y_nodal[n.id][2]
            )
            if abs(fx) > 1e-12 or abs(fy) > 1e-12 or abs(fz) > 1e-12:
                nodal6[n.id] = (fx, fy, fz, 0.0, 0.0, 0.0)

        combo_members: list[AnalyticalMember] = []
        for m in members:
            sm = seg_meta[m.component_id]
            w_eff = fac["DL"] * sm["w_dl_kn_m"] + fac["LL"] * sm["w_ll_kn_m"]
            cm = copy.copy(m)
            cm.udl_z_kn_m = w_eff
            combo_members.append(cm)

        res = solve_3d_frame_with_releases(nodes, combo_members, nodal6, udl_factor=1.0)
        combo_results[cname] = res
        if res.get("singular"):
            any_singular = True
        eqp = res.get("equilibriumProof") or {}
        max_eq_force_res = max(max_eq_force_res, float(eqp.get("maxResidualKn") or 0.0))
        max_eq_mom_res = max(max_eq_mom_res, float(eqp.get("maxMomentResidualKnm") or 0.0))

    # Member envelopes aggregated per blueprint_member_id
    bm_groups: dict[str, list[AnalyticalMember]] = {}
    for m in members:
        bm_id = seg_meta[m.component_id]["blueprint_member_id"]
        bm_groups.setdefault(bm_id, []).append(m)

    member_checks: list[dict[str, Any]] = []
    cable_checks: list[dict[str, Any]] = []
    member_design_forces: dict[str, dict[str, float]] = {}

    sls1_res = combo_results["SLS-1"]
    for bm_id, seg_list in bm_groups.items():
        m0 = seg_list[0]
        sm0 = seg_meta[m0.component_id]
        total_len = sum(
            math.sqrt(
                (node_map_int[s.node_j].x - node_map_int[s.node_i].x) ** 2
                + (node_map_int[s.node_j].y - node_map_int[s.node_i].y) ** 2
                + (node_map_int[s.node_j].z - node_map_int[s.node_i].z) ** 2
            )
            for s in seg_list
        )
        # Span length for SLS deflection check (chord length of member)
        n_start = node_map_int[seg_list[0].node_i]
        n_end = node_map_int[seg_list[-1].node_j]
        chord_len = max(0.3, math.sqrt((n_end.x - n_start.x) ** 2 + (n_end.y - n_start.y) ** 2 + (n_end.z - n_start.z) ** 2))

        n_u_max = 0.0
        n_ax_min = float("inf")
        n_ax_max = float("-inf")
        v_u_max = 0.0
        my_u_max = 0.0
        mz_u_max = 0.0
        gov_combo = "ULS-1"

        for cname, res in combo_results.items():
            mfs = res.get("memberForces") or {}
            for seg in seg_list:
                mf = mfs.get(seg.component_id) or {}
                n_ax = float(mf.get("N_axial_kn") or 0.0)
                n_ax_min = min(n_ax_min, n_ax)
                n_ax_max = max(n_ax_max, n_ax)
                if cname.startswith("ULS"):
                    n_val = abs(float(mf.get("N_kn") or 0.0))
                    v_val = abs(float(mf.get("V_kn") or 0.0))
                    my_val = abs(float(mf.get("M_y_knm") or mf.get("M_knm") or 0.0))
                    mz_val = abs(float(mf.get("M_z_knm") or 0.0))
                    if n_val > n_u_max or my_val > my_u_max:
                        gov_combo = cname
                    n_u_max = max(n_u_max, n_val)
                    v_u_max = max(v_u_max, v_val)
                    my_u_max = max(my_u_max, my_val)
                    mz_u_max = max(mz_u_max, mz_val)

        if not math.isfinite(n_ax_min):
            n_ax_min = 0.0
        if not math.isfinite(n_ax_max):
            n_ax_max = 0.0

        # SLS-1 deflection along member (cantilever tip relative to root; struts/beams use pure flexural sag)
        sls_disps = sls1_res.get("displacements") or {}
        d_i = sls_disps.get(seg_list[0].node_i) or {"uz_mm": 0.0}
        d_j = sls_disps.get(seg_list[-1].node_j) or {"uz_mm": 0.0}
        rel_uz_mm = abs(float(d_j.get("uz_mm") or 0.0) - float(d_i.get("uz_mm") or 0.0))
        seg_flex_max = max(
            (
                float(
                    (sls1_res.get("memberForces") or {}).get(s.component_id, {}).get("flexural_deflection_mm")
                    or (sls1_res.get("memberForces") or {}).get(s.component_id, {}).get("chord_deflection_mm")
                    or 0.0
                )
                for s in seg_list
            ),
            default=0.0,
        )
        if sm0["role"] == "cantilever":
            defl_sls_mm = max(rel_uz_mm, seg_flex_max)
        elif sm0["role"] in ("column", "strut", "brace", "diagrid", "pile", "tie_beam"):
            defl_sls_mm = seg_flex_max
        else:
            # For multi-segment curved arches/beams, measure max interior sag relative to ends
            mid_uz_diffs = [
                abs(
                    float((sls_disps.get(s.node_j) or {}).get("uz_mm") or 0.0)
                    - 0.5 * (float(d_i.get("uz_mm") or 0.0) + float(d_j.get("uz_mm") or 0.0))
                )
                for s in seg_list[:-1]
            ]
            defl_sls_mm = max([seg_flex_max, *mid_uz_diffs])

        check = _evaluate_member_dcr(
            m0,
            N_u=n_u_max,
            N_axial_min=n_ax_min,
            N_axial_max=n_ax_max,
            V_u=v_u_max,
            M_uy=my_u_max,
            M_uz=mz_u_max,
            L_eff=chord_len if len(seg_list) == 1 else max(chord_len * 0.5, total_len / max(1, len(seg_list))),
            L_defl=max(chord_len, total_len),
            defl_sls_mm=defl_sls_mm,
            role=sm0["role"],
            tension_only=sm0["tension_only"],
        )
        entry = {
            "blueprint_member_id": bm_id,
            "role": sm0["role"],
            "catalog_id": sm0["catalog_id"],
            "variant_id": sm0["variant_id"],
            "material_family": m0.material_family,
            "length_m": round(total_len, 3),
            "governing_combo": gov_combo,
            "N_u_kn": round(n_u_max, 3),
            "V_u_kn": round(v_u_max, 3),
            "M_ux_knm": round(my_u_max, 3),
            "M_uy_knm": round(mz_u_max, 3),
            "sls_deflection_mm": round(defl_sls_mm, 3),
            **check,
        }
        member_checks.append(entry)
        if sm0["tension_only"] or sm0["role"] == "cable":
            cable_checks.append(entry)
        member_design_forces[bm_id] = {
            "N_u_kn": round(n_u_max, 3),
            "M_ux_knm": round(my_u_max, 3),
            "M_uy_knm": round(mz_u_max, 3),
            "V_u_kn": round(v_u_max, 3),
        }

    # Foundations & zero soil-tension checks (evaluated before overturning so tension piles contribute tie-down resistance)
    f_checks, supp_forces = _evaluate_foundations(
        blueprint, compiled, foundation_specs or {}, combo_results
    )
    member_design_forces.update(supp_forces)

    node_id_to_int = compiled["node_id_to_int"]
    tension_anchors: list[tuple[float, float, float, float]] = []
    for fc in f_checks:
        if fc.get("foundation_kind") == "tension_piles":
            nid_int = node_id_to_int.get(fc["node_id"])
            if nid_int in node_map_int:
                sn = node_map_int[nid_int]
                tension_anchors.append((sn.x, sn.y, sn.z, float(fc.get("uplift_capacity_kn") or 0.0)))

    # Global overturning, sliding & P-Delta stability
    gravity_pts = [
        (n.x, n.y, n.z, max(0.0, node_weight_kn[n.id]))
        for n in nodes
        if node_weight_kn[n.id] > 1e-6
    ]
    support_pts = [(n.x, n.y, n.z) for n in nodes if n.restraint != "none"]
    lat_wind_x = [
        (n.x, n.y, n.z, wl_x_nodal[n.id][0], wl_x_nodal[n.id][1], wl_up_nodal[n.id][2])
        for n in nodes
    ]
    lat_wind_y = [
        (n.x, n.y, n.z, wl_y_nodal[n.id][0], wl_y_nodal[n.id][1], wl_up_nodal[n.id][2])
        for n in nodes
    ]
    lat_eq_x = [(n.x, n.y, n.z, eq_x_nodal[n.id][0], eq_x_nodal[n.id][1], 0.0) for n in nodes]
    lat_eq_y = [(n.x, n.y, n.z, eq_y_nodal[n.id][0], eq_y_nodal[n.id][1], 0.0) for n in nodes]

    stab_candidates = [
        compute_overturning_safety_factor(
            gravity_pts, lp, support_pts, gravity_factor=0.9, tension_anchors=tension_anchors
        )
        for lp in (lat_wind_x, lat_wind_y, lat_eq_x, lat_eq_y)
    ]
    gov_stab = min(stab_candidates, key=lambda s: min(s["overturning_fs"], s["sliding_fs"]))

    # Drift & P-Delta from SLS-2X / SLS-2Y
    max_lat_mm = max(
        float(combo_results["SLS-2X"].get("maxLateralDispMm") or 0.0),
        float(combo_results["SLS-2Y"].get("maxLateralDispMm") or 0.0),
    )
    drift_ratio = (max_lat_mm / 1000.0) / total_height_m
    drift_limit = 1.0 / 250.0
    drift_ok = drift_ratio <= drift_limit + 1e-6

    p_total_dl = sum(node_weight_kn.values())
    v_lat_max = max(
        float((combo_results["SLS-2X"].get("equilibriumProof") or {}).get("totalLateralLoadKn") or 0.0),
        float((combo_results["SLS-2Y"].get("equilibriumProof") or {}).get("totalLateralLoadKn") or 0.0),
    )
    p_delta_theta = (
        (p_total_dl * (max_lat_mm / 1000.0)) / (v_lat_max * total_height_m)
        if v_lat_max > 1e-4
        else 0.0
    )
    p_delta_ok = p_delta_theta <= 0.10

    max_member_dcr = max((c["governing_dcr"] for c in member_checks if c.get("governing_dcr") is not None), default=0.0)
    equilibrium_ok = (not any_singular) and (max_eq_force_res < 1e-4) and (max_eq_mom_res < 1e-3)
    if any_singular:
        # A singular stiffness matrix solves nothing (u = 0): every derived force/DCR is fictitious.
        # Report the mechanism explicitly instead of publishing fake low utilizations.
        for c in member_checks:
            c["raw_dcr_unreliable"] = c.get("governing_dcr")
            c["governing_dcr"] = None
            c["strength_dcr"] = None
            c["governing_mode"] = "INVALID (SINGULAR)"
            c["dcr_status"] = "INVALID_SINGULAR"
            c["passed"] = False
        max_member_dcr = 0.0
    max_footing_util = max((f["utilization"] for f in f_checks), default=0.0)
    members_ok = all(c["passed"] for c in member_checks)
    cables_ok = all(c["passed"] for c in cable_checks)
    foundations_ok = all(f["passed"] for f in f_checks)

    all_passed = (
        equilibrium_ok
        and members_ok
        and cables_ok
        and foundations_ok
        and drift_ok
        and p_delta_ok
        and gov_stab["passed"]
    )

    return {
        "passed": all_passed,
        "singular": any_singular,
        "equilibrium_proof": {
            "verified": equilibrium_ok,
            "max_force_residual_kn": round(max_eq_force_res, 8),
            "max_moment_residual_knm": round(max_eq_mom_res, 8),
        },
        "stability": {
            **gov_stab,
            "max_lateral_disp_mm": round(max_lat_mm, 3),
            "drift_ratio": round(drift_ratio, 6),
            "drift_limit": round(drift_limit, 6),
            "drift_ok": drift_ok,
            "p_delta_theta": round(p_delta_theta, 5),
            "p_delta_ok": p_delta_ok,
        },
        "max_member_dcr": round(max_member_dcr, 4),
        "max_footing_util": round(max_footing_util, 4),
        "member_checks": member_checks,
        "cable_checks": cable_checks,
        "foundation_checks": f_checks,
        "member_design_forces": member_design_forces,
        "combo_results": combo_results,
    }


def _upsize_member_spec(bm: BlueprintMember, current_dcr: float) -> tuple[bool, str]:
    """Deterministically advance a blueprint member along its Universal Catalog ladder."""
    if bm.role == "cable":
        return False, "Cable slack/compression cannot be solved by upsizing; switch to rigid strut or add prestress."

    cid = bm.catalog_id
    vid = bm.variant_id or ""

    if cid.startswith("str_rcc_column"):
        ladder = _RCC_COL_LADDER
    elif cid.startswith("str_rcc_beam"):
        ladder = _RCC_BEAM_LADDER
    elif cid.startswith("str_timber_"):
        ladder = _TIMBER_LADDER
    elif cid in ("str_steel_hollow_section", "str_steel_open_section"):
        ladder = _STEEL_TUBE_LADDER
    else:
        ladder = _STEEL_BEAM_LADDER

    # Find current rung
    cur_idx = -1
    for i, (lcid, lvid) in enumerate(ladder):
        if lcid == cid and (not vid or lvid == vid):
            cur_idx = i
            break
    if cur_idx < 0:
        for i, (lcid, _lvid) in enumerate(ladder):
            if lcid == cid:
                cur_idx = i
                break

    # Scale rung jump with DCR severity so severe under-sizing converges cleanly within 4 iterations
    step = 4 if current_dcr > 8.0 else (2 if current_dcr > 2.2 else 1)
    if 0 <= cur_idx < len(ladder) - 1:
        next_idx = min(len(ladder) - 1, cur_idx + step)
        new_cid, new_vid = ladder[next_idx]
        old_desc = f"{bm.catalog_id}:{bm.variant_id or 'default'}"
        bm.catalog_id = new_cid
        bm.variant_id = new_vid
        bm.dimension_overrides_mm = None
        return True, f"{old_desc} -> {new_cid}:{new_vid}"

    # Already at top catalog rung -> scale section depth & width via dimension_overrides_mm
    overrides = dict(bm.dimension_overrides_mm or {})
    scale_f = min(1.65, max(1.25, current_dcr ** 0.45))
    cur_h = float(overrides.get("height_mm") or (900.0 if "900" in vid else 600.0))
    cur_w = float(overrides.get("width_mm") or (350.0 if "PLATE" in vid else 450.0))
    new_h = round(min(2400.0, cur_h * scale_f), 1)
    new_w = round(min(1200.0, cur_w * (scale_f ** 0.5)), 1)
    overrides["height_mm"] = new_h
    overrides["width_mm"] = new_w
    if "PLATE" in vid or cid == "str_steel_peb_tapered":
        overrides["start_depth_mm"] = new_h
        overrides["end_depth_mm"] = new_h
        overrides["flange_width_mm"] = new_w
        overrides["flange_thickness_mm"] = round(min(45.0, float(overrides.get("flange_thickness_mm") or 20.0) * 1.25), 1)
        overrides["web_thickness_mm"] = round(min(28.0, float(overrides.get("web_thickness_mm") or 12.0) * 1.2), 1)
    bm.dimension_overrides_mm = overrides
    return True, f"{bm.catalog_id}:{vid} scaled to {new_w:.0f}x{new_h:.0f} mm"


def _apply_auto_repairs(
    blueprint: UniversalStructureBlueprint,
    fea: dict[str, Any],
    foundation_specs: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    """Apply deterministic engineering repairs based on FEA findings. Returns diff rows."""
    changes: list[dict[str, str]] = []
    bm_by_id = {m.id: m for m in blueprint.members}

    # 1. Singularity / mechanism or excessive drift -> fix releases or inject diagonal CHS bracing
    if fea.get("singular") or not fea["stability"]["drift_ok"] or not fea["stability"]["p_delta_ok"]:
        fixed_any = False
        for m in blueprint.members:
            if m.role not in ("cable", "brace") and (m.end_release_i == "pinned" or m.end_release_j == "pinned"):
                m.end_release_i = "fixed"
                m.end_release_j = "fixed"
                changes.append(
                    {
                        "target": m.id,
                        "category": "connection_fixity",
                        "reason": "Mechanism / excessive lateral drift",
                        "change": "end_release pinned -> fixed",
                    }
                )
                fixed_any = True
        if not fixed_any and fea.get("singular"):
            # Remaining mechanism with only pinned braces left: stiffen one end of each brace so the
            # rotational DOFs at pure-pin joints become determinate.
            for m in blueprint.members:
                if m.role == "brace" and m.end_release_i == "pinned" and m.end_release_j == "pinned":
                    m.end_release_i = "fixed"
                    changes.append(
                        {
                            "target": m.id,
                            "category": "connection_fixity",
                            "reason": "Singular stiffness (rotational mechanism at pinned brace joints)",
                            "change": "end_release_i pinned -> fixed",
                        }
                    )
                    fixed_any = True
        if not fixed_any:
            # Inject diagonal CHS bracing across primary unbraced vertical bays
            grounded = [n for n in blueprint.nodes if n.restraint != "none"]
            elevated = [n for n in blueprint.nodes if n.restraint == "none" and n.xyz_m[2] > 1.5]
            existing_pairs = {tuple(sorted((m.node_i, m.node_j))) for m in blueprint.members}
            braces_added = 0
            for gn in grounded:
                for en in elevated:
                    if braces_added >= 2:
                        break
                    horiz = math.hypot(en.xyz_m[0] - gn.xyz_m[0], en.xyz_m[1] - gn.xyz_m[1])
                    dz = en.xyz_m[2] - gn.xyz_m[2]
                    pair = tuple(sorted((gn.id, en.id)))
                    if 1.5 <= horiz <= 12.0 and dz >= 1.5 and pair not in existing_pairs:
                        bid = f"auto_brace_{len(blueprint.members) + 1}"
                        blueprint.members.append(
                            BlueprintMember(
                                id=bid,
                                name=f"Auto Lateral Brace {gn.id}-{en.id}",
                                role="brace",
                                node_i=gn.id,
                                node_j=en.id,
                                catalog_id="str_steel_hollow_section",
                                variant_id="CHS-168X6",
                                end_release_i="pinned",
                                end_release_j="pinned",
                                group="auto_bracing",
                            )
                        )
                        existing_pairs.add(pair)
                        braces_added += 1
                        changes.append(
                            {
                                "target": bid,
                                "category": "lateral_bracing",
                                "reason": f"Drift {fea['stability']['drift_ratio']:.4f} > {fea['stability']['drift_limit']:.4f}",
                                "change": f"Injected CHS-168X6 diagonal brace ({gn.id} -> {en.id})",
                            }
                        )

    # 2. Overstressed or over-deflecting members -> step up Universal Catalog progression
    #    (skipped for a singular solve: its DCRs are invalid and upsizing cannot cure a mechanism)
    upsized_ids: set[str] = set()
    for mc in ([] if fea.get("singular") else fea["member_checks"]):
        if mc["passed"] or mc.get("cable_slack") or mc.get("governing_dcr") is None:
            continue
        bm = bm_by_id.get(mc["blueprint_member_id"])
        if bm is None:
            continue
        ok, desc = _upsize_member_spec(bm, float(mc["governing_dcr"]))
        if ok:
            upsized_ids.add(bm.id)
            changes.append(
                {
                    "target": bm.id,
                    "category": "member_section",
                    "reason": f"{mc['governing_mode']} (DCR={mc['governing_dcr']:.2f})",
                    "change": desc,
                }
            )
        # If a cantilever fails SLS deflection, also stiffen connected back-span / fulcrum members to curb joint rotation
        if bm.role == "cantilever" and "Deflection" in str(mc.get("governing_mode") or ""):
            root_nid = bm.node_i
            for adj in blueprint.members:
                if adj.id in upsized_ids or adj.role in ("cable", "brace"):
                    continue
                if adj.node_i == root_nid or adj.node_j == root_nid:
                    ok_adj, desc_adj = _upsize_member_spec(adj, max(1.3, float(mc["governing_dcr"]) * 0.7))
                    if ok_adj:
                        upsized_ids.add(adj.id)
                        changes.append(
                            {
                                "target": adj.id,
                                "category": "cantilever_backspan_stiffness",
                                "reason": f"Control fulcrum rotation for cantilever '{bm.id}' (DCR={mc['governing_dcr']:.2f})",
                                "change": desc_adj,
                            }
                        )

    # 3. Foundations: ZERO SOIL-TENSION SAFEGUARD + Compression Pad Sizing
    for fc in fea["foundation_checks"]:
        if fc["passed"]:
            continue
        nid = fc["node_id"]
        cur = dict(foundation_specs.get(nid) or {"kind": "pad", "width_m": 2.2, "length_m": 2.2, "depth_m": 0.55})

        if fc.get("uplift_soil_tension_violation"):
            # NEVER widen a shallow pad for uplift! Switch to tension piles (or counterweight ballast if configured).
            net_up = max(10.0, float(fc.get("net_uplift_kn") or 0.0))
            if blueprint.subsystems.uplift_mitigation == "counterweight_ballast":
                req_vol = (1.65 * net_up) / (0.9 * 24.5)
                side = round(max(2.4, (req_vol / 1.4) ** 0.5), 1)
                depth = round(max(1.4, req_vol / (side * side)), 2)
                foundation_specs[nid] = {
                    "kind": "counterweight_ballast",
                    "width_m": side,
                    "length_m": side,
                    "depth_m": depth,
                }
                changes.append(
                    {
                        "target": f"support:{nid}",
                        "category": "foundation_uplift",
                        "reason": f"ULS-4 net uplift {net_up:.1f} kN (zero soil-tension rule)",
                        "change": f"Switched pad -> counterweight ballast ({side:.1f}x{side:.1f}x{depth:.2f} m)",
                    }
                )
            else:
                # Tension piles: geo.deep.caisson_cap + 4x bored piles sized for FS >= 2.5 uplift
                pile_n = 4
                pile_dia_m = 0.6
                # Each pile uplift = pi * D * L * 35 / 2.5 => L = net_up * 1.25 / (4 * pi * 0.6 * 14)
                req_len = max(10.0, math.ceil((1.35 * net_up) / (pile_n * math.pi * pile_dia_m * 14.0)))
                pile_len = float(min(30.0, req_len))
                foundation_specs[nid] = {
                    "kind": "tension_piles",
                    "cap_width_m": 2.8,
                    "cap_depth_m": 1.0,
                    "pile_count": pile_n,
                    "pile_dia_mm": 600.0,
                    "pile_length_m": pile_len,
                }
                changes.append(
                    {
                        "target": f"support:{nid}",
                        "category": "foundation_uplift",
                        "reason": f"ULS-4 net uplift {net_up:.1f} kN (zero soil-tension rule)",
                        "change": f"Switched shallow pad -> geo.deep.caisson_cap + {pile_n}x Ø600×{pile_len:.0f}m tension piles",
                    }
                )
            continue

        if cur.get("kind") == "tension_piles":
            # Increase pile length or count if tension/compression utilization > 1.0
            old_len = float(cur.get("pile_length_m") or 12.0)
            new_len = round(min(32.0, old_len * max(1.25, float(fc["utilization"]) * 1.15)), 1)
            cur["pile_length_m"] = new_len
            foundation_specs[nid] = cur
            changes.append(
                {
                    "target": f"support:{nid}",
                    "category": "foundation_pile",
                    "reason": f"{fc['governing_mode']} (util={fc['utilization']:.2f})",
                    "change": f"Increased tension pile embedment {old_len:.1f}m -> {new_len:.1f}m",
                }
            )
        else:
            # Compression bearing / eccentricity / punching shear -> widen & deepen pad, or upgrade to
            # a spacing-safe compact pile cap when support spacing blocks required pad enlargement.
            old_w = float(cur.get("width_m") or 2.2)
            old_d = float(cur.get("depth_m") or 0.55)
            util = max(1.05, float(fc["utilization"]))
            scale_w = min(2.0, max(1.22, math.sqrt(util) * 1.12))
            new_w = round(math.ceil(old_w * scale_w * 10.0) / 10.0, 2)
            pad_limit = support_footprint_limits(blueprint).get(nid)
            if pad_limit is not None and new_w > pad_limit:
                cap_w = round(min(2.4, max(0.60, pad_limit)), 2)
                pile_n = 4 if cap_w >= 1.8 else (2 if cap_w >= 1.15 else 1)
                pile_dia = 500.0 if cap_w >= 1.8 else (380.0 if cap_w >= 1.15 else min(450.0, round(cap_w * 500.0, 1)))
                serv_kn = max(100.0, float(fc.get("service_compression_kn") or 200.0))
                pile_len = round(min(28.0, max(10.0, math.ceil((1.35 * serv_kn) / (pile_n * 35.0)))), 1)
                foundation_specs[nid] = {
                    "kind": "tension_piles",
                    "cap_width_m": cap_w,
                    "cap_depth_m": 0.9,
                    "pile_count": pile_n,
                    "pile_dia_mm": pile_dia,
                    "pile_length_m": pile_len,
                }
                changes.append(
                    {
                        "target": f"support:{nid}",
                        "category": "foundation_pile",
                        "reason": (
                            f"{fc['governing_mode']} requires {new_w:.2f}m pad, exceeding "
                            f"neighbour spacing limit {pad_limit:.2f}m"
                        ),
                        "change": (
                            f"Upgraded crowded pad ({old_w:.2f}m) -> compact pile cap "
                            f"({cap_w:.2f}x{cap_w:.2f}x0.90m + {pile_n}x D{int(pile_dia)}x{pile_len:.0f}m)"
                        ),
                    }
                )
            else:
                new_d = round(max(old_d + 0.12, 0.24 * new_w), 2)
                foundation_specs[nid] = {
                    "kind": str(cur.get("kind") or "pad"),
                    "width_m": new_w,
                    "length_m": new_w,
                    "depth_m": new_d,
                }
                changes.append(
                    {
                        "target": f"support:{nid}",
                        "category": "foundation_pad",
                        "reason": f"{fc['governing_mode']} (q={fc.get('bearing_pressure_kpa')} vs SBC={blueprint.soil_bearing_kpa} kPa)",
                        "change": f"Enlarged pad {old_w:.2f}x{old_w:.2f}x{old_d:.2f}m -> {new_w:.2f}x{new_w:.2f}x{new_d:.2f}m",
                    }
                )

    return changes


def verify_and_optimize_blueprint(
    blueprint: UniversalStructureBlueprint,
    *,
    max_iterations: int = 4,
    initial_foundation_specs: dict[str, dict[str, Any]] | None = None,
    include_member_self_weight: bool = True,
    include_environmental_loads: bool = True,
    compile_subsystems: bool = True,
) -> dict[str, Any]:
    """Run closed-loop topological audit, multi-load-case FEA, and up to 4 autonomous sizing passes."""
    from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint

    working_bp = expand_parametric_blueprint(blueprint.model_copy(deep=True))
    topo = audit_blueprint_topology(working_bp)
    if not topo["passed"]:
        return {
            "passed": False,
            "status": "TOPOLOGY_FAILED",
            "iterations": [],
            "topology_audit": topo,
            "soil_bearing_kpa": working_bp.soil_bearing_kpa,
            "soil_bearing_source": working_bp.soil_bearing_source,
            "disclaimer": working_bp.disclaimer,
            "issues": list(topo["issues"]),
            "compiled": None,
            "document": None,
            "summary": {
                "passed": False,
                "status": "TOPOLOGY_FAILED",
                "floating_nodes": topo["floating_node_ids"],
                "floating_members": topo["floating_member_ids"],
                "floating_surfaces": topo["floating_surface_ids"],
            },
        }

    # Initialize foundation specs for each grounded support
    fspecs: dict[str, dict[str, Any]] = copy.deepcopy(initial_foundation_specs or {})
    for bn in working_bp.nodes:
        if bn.restraint != "none" and bn.id not in fspecs:
            fspecs[bn.id] = {
                "kind": "tension_piles" if working_bp.subsystems.foundation_system == "pile_cap" else "pad",
                "width_m": 2.0,
                "length_m": 2.0,
                "depth_m": 0.50,
            }

    n_iters = max(1, min(6, int(max_iterations)))
    # Footings may never be wider than the spacing to their nearest same-level neighbour, otherwise
    # adjacent pads hard-clash in the pre-save BIM QA gate. Clamp before FEA so bearing checks use
    # the real (clamped) footprint.
    clamp_foundation_specs_to_spacing(working_bp, fspecs)
    iterations_log: list[dict[str, Any]] = []
    last_fea: dict[str, Any] = {}
    last_compiled: dict[str, Any] = {}

    for it in range(1, n_iters + 1):
        last_compiled = compile_universal_blueprint(
            working_bp,
            foundation_specs=fspecs,
            include_subsystems=False,
        )
        last_fea = run_blueprint_fea(
            working_bp,
            last_compiled,
            foundation_specs=fspecs,
            include_member_self_weight=include_member_self_weight,
            include_environmental_loads=include_environmental_loads,
        )

        row: dict[str, Any] = {
            "iteration": it,
            "passed": last_fea["passed"],
            "equilibrium_verified": last_fea["equilibrium_proof"]["verified"],
            "singular": bool(last_fea.get("singular")),
            "max_member_dcr": last_fea["max_member_dcr"],
            "max_footing_util": last_fea["max_footing_util"],
            "drift_ratio": last_fea["stability"]["drift_ratio"],
            "overturning_fs": last_fea["stability"]["overturning_fs"],
            "sliding_fs": last_fea["stability"]["sliding_fs"],
            "changes": [],
        }
        iterations_log.append(row)

        if last_fea["passed"] or it == n_iters:
            break

        repairs = _apply_auto_repairs(working_bp, last_fea, fspecs)
        clamp_foundation_specs_to_spacing(working_bp, fspecs)
        row["changes"] = repairs
        if not repairs:
            break

    # Final compilation with all subsystems (foundations/piles, tie beams, connections, force-driven RCC rebar)
    final_compiled = compile_universal_blueprint(
        working_bp,
        foundation_specs=fspecs,
        member_design_forces=last_fea.get("member_design_forces"),
        include_subsystems=compile_subsystems,
    )
    _stamp_utilization_telemetry(
        final_compiled["components"],
        last_fea.get("member_checks") or [],
        last_fea.get("foundation_checks") or [],
    )

    rebar_summary: dict[str, Any] | None = None
    rebar_comps = [c for c in final_compiled["components"] if c.get("category") == "rebar_cages"]
    if rebar_comps:
        bbs = generate_bar_bending_schedule(
            final_compiled["components"],
            code_profile_id=working_bp.subsystems.rebar_code_profile_id,
        )
        clearance = check_internal_rebar_clearances(
            final_compiled["components"],
            code_profile_id=working_bp.subsystems.rebar_code_profile_id,
            seismic_zone=working_bp.subsystems.seismic_zone,
        )
        rebar_summary = {
            "cage_count": len(rebar_comps),
            "unique_bar_marks": bbs.get("unique_bar_marks", len(bbs.get("rows", []))),
            "total_weight_kg": bbs.get("total_weight_kg", 0.0),
            "release_status": clearance.get("release_status"),
            "validation_summary": clearance.get("validation_summary"),
            "quantity_included_all_false": all(c.get("quantity_included") is False for c in rebar_comps),
        }

    issues: list[str] = []
    if last_fea.get("singular"):
        issues.append(
            "STRUCTURAL MECHANISM: the global stiffness matrix is singular (unrestrained rigid-body or "
            "rotational mode). No valid displacements, forces or DCRs exist; add restraints/fixity or bracing."
        )
    if not last_fea["equilibrium_proof"]["verified"]:
        issues.append(
            f"Equilibrium residual exceeded tolerance: F={last_fea['equilibrium_proof']['max_force_residual_kn']} kN, M={last_fea['equilibrium_proof']['max_moment_residual_knm']} kNm"
        )
    for mc in last_fea["member_checks"]:
        if not mc["passed"] and mc.get("dcr_status") != "INVALID_SINGULAR":
            issues.append(f"Member '{mc['blueprint_member_id']}' failed {mc['governing_mode']} (DCR={mc['governing_dcr']})")
    for fc in last_fea["foundation_checks"]:
        if not fc["passed"]:
            issues.append(f"Support '{fc['node_id']}' failed {fc['governing_mode']} (util={fc['utilization']})")
    if not last_fea["stability"]["passed"]:
        issues.append(
            f"Global stability failed (FS_ot={last_fea['stability']['overturning_fs']}, FS_sl={last_fea['stability']['sliding_fs']})"
        )
    if not last_fea["stability"]["drift_ok"]:
        issues.append(f"Lateral drift {last_fea['stability']['drift_ratio']} exceeded limit {last_fea['stability']['drift_limit']}")

    status = "PASSED" if last_fea["passed"] else "VERIFICATION_FAILED"
    summary = {
        "passed": last_fea["passed"],
        "status": status,
        "singular": bool(last_fea.get("singular")),
        "iterations_run": len(iterations_log),
        "equilibrium_verified": last_fea["equilibrium_proof"]["verified"],
        "max_force_residual_kn": last_fea["equilibrium_proof"]["max_force_residual_kn"],
        "max_moment_residual_knm": last_fea["equilibrium_proof"]["max_moment_residual_knm"],
        "max_member_dcr": last_fea["max_member_dcr"],
        "max_footing_util": last_fea["max_footing_util"],
        "overturning_fs": last_fea["stability"]["overturning_fs"],
        "sliding_fs": last_fea["stability"]["sliding_fs"],
        "drift_ratio": last_fea["stability"]["drift_ratio"],
        "p_delta_theta": last_fea["stability"]["p_delta_theta"],
        "soil_bearing_kpa": working_bp.soil_bearing_kpa,
        "soil_bearing_source": working_bp.soil_bearing_source,
        "component_count": final_compiled["component_count"],
        "subsystem_counts": final_compiled["subsystem_counts"],
    }

    verification_payload = {
        "passed": last_fea["passed"],
        "status": status,
        "summary": summary,
        "iterations": iterations_log,
        "topology_audit": topo,
        "equilibrium_proof": last_fea["equilibrium_proof"],
        "stability": last_fea["stability"],
        "member_checks": last_fea["member_checks"],
        "cable_checks": last_fea["cable_checks"],
        "foundation_checks": last_fea["foundation_checks"],
        "foundation_specs": fspecs,
        "rebar_summary": rebar_summary,
        "soil_bearing_kpa": working_bp.soil_bearing_kpa,
        "soil_bearing_source": working_bp.soil_bearing_source,
        "disclaimer": working_bp.disclaimer,
        "issues": issues,
        "optimized_blueprint": working_bp.model_dump(mode="json"),
        "compiled": final_compiled,
    }
    # Run general Mindlin-Reissner shell FEA + BespokeIndependentVerifier cross-check when surfaces exist
    if working_bp.surfaces:
        try:
            from app.services.design.bespoke_3d_composer import build_shell_fea_input_from_surface
            from app.services.design.structural_shell_fea import solve_shell_plate_fea
            from app.services.governance.multidiscipline_verifiers import get_verifier

            shell_summaries: list[dict[str, Any]] = []
            first_shell_payload: dict[str, Any] | None = None
            for surf in working_bp.surfaces:
                s_in = build_shell_fea_input_from_surface(
                    surf,
                    allowable_sbc_kpa=working_bp.soil_bearing_kpa,
                    code=working_bp.design_code,
                )
                if s_in is None:
                    continue
                s_res = solve_shell_plate_fea(s_in)
                el0 = s_res.element_results[0] if s_res.element_results else None
                shell_summaries.append({
                    "surface_id": surf.id,
                    "max_deflection_mm": round(s_res.max_deflection_mm, 3),
                    "max_wood_armer_bot_knm_m": round(s_res.max_wood_armer_bot_knm_m, 3),
                    "global_equilibrium_residual_kn": s_res.global_equilibrium_residual_kn,
                })
                if first_shell_payload is None and el0 is not None:
                    first_shell_payload = {
                        "global_equilibrium_residual_kn": s_res.global_equilibrium_residual_kn,
                        "applied_total_fz_kn": s_res.applied_total_fz_kn,
                        "reaction_total_fz_kn": s_res.reaction_total_fz_kn,
                        "mxx_knm_m": el0.mxx_knm_m,
                        "myy_knm_m": el0.myy_knm_m,
                        "mxy_knm_m": el0.mxy_knm_m,
                        "wood_armer_mx_bot": el0.wood_armer.mx_bot_knm_m,
                    }
            if shell_summaries:
                verification_payload["shell_fea_summary"] = shell_summaries
                indep_v = get_verifier("bespoke").verify(
                    {"components": final_compiled["components"]},
                    {},
                    {
                        "global_equilibrium_residual_kn": float(last_fea["equilibrium_proof"]["max_force_residual_kn"]),
                        "stability": last_fea["stability"],
                        "member_summary": {"max_member_dcr": last_fea["max_member_dcr"]},
                        **({"shell_fea": first_shell_payload} if first_shell_payload else {}),
                    },
                )
                verification_payload["independent_verification"] = indep_v.model_dump(mode="json")
        except Exception:
            pass
    verification_payload["document"] = compiled_blueprint_to_document(
        working_bp, final_compiled, verification_payload
    )
    return verification_payload


def _stamp_utilization_telemetry(
    components: list[dict[str, Any]],
    member_checks: list[dict[str, Any]],
    foundation_checks: list[dict[str, Any]],
) -> None:
    """Attach solved FEA DCR / utilization telemetry onto compiled components for 3D heatmap display."""
    member_by_id = {
        str(mc.get("blueprint_member_id")): mc
        for mc in member_checks
        if mc.get("blueprint_member_id") is not None
    }
    footing_by_node = {
        str(fc.get("node_id")): fc
        for fc in foundation_checks
        if fc.get("node_id") is not None
    }
    for comp in components:
        if not isinstance(comp, dict):
            continue
        meta = comp.setdefault("metadata", {})
        bm_id = meta.get("blueprint_member_id")
        support_nid = meta.get("support_node_id")
        dcr_val: float | None = None
        gov_mode: str | None = None
        passed_flag: bool | None = None
        if bm_id is not None and str(bm_id) in member_by_id:
            mc = member_by_id[str(bm_id)]
            if mc.get("governing_dcr") is None:
                meta["governing_mode"] = str(mc.get("governing_mode") or "INVALID (SINGULAR)")
                meta["fea_passed"] = False
                continue
            dcr_val = float(mc.get("governing_dcr") or 0.0)
            gov_mode = str(mc.get("governing_mode") or "")
            passed_flag = bool(mc.get("passed", True))
        elif support_nid is not None and str(support_nid) in footing_by_node:
            fc = footing_by_node[str(support_nid)]
            dcr_val = float(fc.get("utilization") or 0.0)
            gov_mode = str(fc.get("governing_mode") or "")
            passed_flag = bool(fc.get("passed", True))
        if dcr_val is None:
            continue
        rounded = round(dcr_val, 4)
        meta["dcr"] = rounded
        meta["governing_dcr"] = rounded
        meta["utilization_ratio"] = rounded
        if gov_mode:
            meta["governing_mode"] = gov_mode
        if passed_flag is not None:
            meta["fea_passed"] = passed_flag
        uni = comp.get("universal")
        if isinstance(uni, dict):
            bim = uni.setdefault("bim", {})
            if isinstance(bim, dict):
                props = bim.setdefault("properties", {})
                if isinstance(props, dict):
                    props["CodeUtilizationRatio"] = rounded
