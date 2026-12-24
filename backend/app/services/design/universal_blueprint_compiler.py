"""Universal Blueprint Compiler (Phase 2).

Compiles any `UniversalStructureBlueprint` (arbitrary 3D node-member-surface
topology) into 100% real Universal Component Library elements across Structural,
Geotechnical, Architectural, Connection, and Rebar Detailing domains, ready for:
  - Closed-loop 12-DOF 3D Direct Stiffness FEA (`engineering_verification_loop.py`)
  - Watertight GLB (`gltf_export.py`), IFC4 (`ifc_export.py`), STEP, DXF, and BOQ
  - Three.js & CesiumJS 3D rendering (`structural-geometry.ts`, `sandbox-cesium.ts`)
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.core.engineering_constants import (
    GAMMA_WATER_KN_M3,
    RCC_DENSITY_KG_M3,
    TIMBER_GRADES_MPA,
)
from app.domain.universal_blueprint import (
    BlueprintMember,
    BlueprintNode,
    BlueprintSurface,
    UniversalStructureBlueprint,
)
from app.services.design.arch_catalog import (
    _arch_by_id,
    build_arch_component,
)
from app.services.design.blueprint_lod_detailer import detail_compiled_blueprint
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.rebar_member_integration import build_code_profiled_member_cage
from app.services.design.structural_catalog import (
    _catalog_by_id as _structural_catalog_by_id,
    build_structural_component,
)
from app.services.design.structural_frames import (
    _line_member,
    _rotation_deg_from_endpoints,
)


def _v_add(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _v_sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v_scale(a: tuple[float, float, float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _v_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _v_lerp(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def sample_member_curve_points(
    p_i: tuple[float, float, float],
    p_j: tuple[float, float, float],
    member: BlueprintMember,
) -> list[tuple[float, float, float]]:
    """Sample 3D centerline points for straight, parabolic, catenary, or cubic Bezier members."""
    if member.curve_type == "straight":
        return [p_i, p_j]

    n_seg = max(2, int(member.curve_segments or 6))
    ts = [k / n_seg for k in range(n_seg + 1)]
    ctrl = list(member.curve_control_pts_m or [])

    if member.curve_type == "parabolic_arch":
        if ctrl:
            # Quadratic curve passing through midpoint ctrl[0] at t=0.5:
            # P(0.5) = 0.25*P0 + 0.5*C + 0.25*P1 => C = 2*M - 0.5*(P0 + P1)
            mid_target = ctrl[0]
            c_pt = (
                2.0 * mid_target[0] - 0.5 * (p_i[0] + p_j[0]),
                2.0 * mid_target[1] - 0.5 * (p_i[1] + p_j[1]),
                2.0 * mid_target[2] - 0.5 * (p_i[2] + p_j[2]),
            )
            pts = []
            for t in ts:
                u = 1.0 - t
                pts.append(
                    (
                        round(u * u * p_i[0] + 2.0 * u * t * c_pt[0] + t * t * p_j[0], 4),
                        round(u * u * p_i[1] + 2.0 * u * t * c_pt[1] + t * t * p_j[1], 4),
                        round(u * u * p_i[2] + 2.0 * u * t * c_pt[2] + t * t * p_j[2], 4),
                    )
                )
            return pts
        rise = float(member.curve_rise_m if member.curve_rise_m is not None else max(0.8, 0.22 * _v_dist(p_i, p_j)))
        return [
            (
                round(p_i[0] + (p_j[0] - p_i[0]) * t, 4),
                round(p_i[1] + (p_j[1] - p_i[1]) * t, 4),
                round(p_i[2] + (p_j[2] - p_i[2]) * t + 4.0 * t * (1.0 - t) * rise, 4),
            )
            for t in ts
        ]

    if member.curve_type == "catenary_arch":
        if ctrl:
            mid_lin = _v_lerp(p_i, p_j, 0.5)
            offset_vec = _v_sub(ctrl[0], mid_lin)
        else:
            rise = float(member.curve_rise_m if member.curve_rise_m is not None else max(0.8, 0.25 * _v_dist(p_i, p_j)))
            offset_vec = (0.0, 0.0, rise)
        a_param = 1.65
        denom = math.cosh(a_param) - 1.0
        pts = []
        for t in ts:
            s = 2.0 * t - 1.0
            arch_factor = 1.0 - (math.cosh(a_param * s) - 1.0) / denom
            base = _v_lerp(p_i, p_j, t)
            pts.append(
                (
                    round(base[0] + offset_vec[0] * arch_factor, 4),
                    round(base[1] + offset_vec[1] * arch_factor, 4),
                    round(base[2] + offset_vec[2] * arch_factor, 4),
                )
            )
        return pts

    # cubic_bezier
    if len(ctrl) >= 2:
        c1, c2 = ctrl[0], ctrl[1]
    elif len(ctrl) == 1:
        # Elevate quadratic control point to cubic
        c1 = _v_add(_v_scale(p_i, 1.0 / 3.0), _v_scale(ctrl[0], 2.0 / 3.0))
        c2 = _v_add(_v_scale(p_j, 1.0 / 3.0), _v_scale(ctrl[0], 2.0 / 3.0))
    else:
        rise = float(member.curve_rise_m if member.curve_rise_m is not None else 0.15 * _v_dist(p_i, p_j))
        c1 = _v_add(_v_lerp(p_i, p_j, 1.0 / 3.0), (0.0, 0.0, rise))
        c2 = _v_add(_v_lerp(p_i, p_j, 2.0 / 3.0), (0.0, 0.0, rise))

    pts = []
    for t in ts:
        u = 1.0 - t
        u2, u3 = u * u, u * u * u
        t2, t3 = t * t, t * t * t
        pts.append(
            (
                round(u3 * p_i[0] + 3.0 * u2 * t * c1[0] + 3.0 * u * t2 * c2[0] + t3 * p_j[0], 4),
                round(u3 * p_i[1] + 3.0 * u2 * t * c1[1] + 3.0 * u * t2 * c2[1] + t3 * p_j[1], 4),
                round(u3 * p_i[2] + 3.0 * u2 * t * c1[2] + 3.0 * u * t2 * c2[2] + t3 * p_j[2], 4),
            )
        )
    return pts


def _build_surface_grid(
    surface: BlueprintSurface,
    node_xyz: dict[str, tuple[float, float, float]],
) -> list[list[tuple[float, float, float]]]:
    """Generate a structured M x N world-coordinate grid for any polygon or curved shell."""
    if surface.grid_xyz_m is not None:
        return [
            [(round(p[0], 4), round(p[1], 4), round(p[2], 4)) for p in row]
            for row in surface.grid_xyz_m
        ]

    b_pts = [node_xyz[nid] for nid in surface.boundary_node_ids]
    n_sub = max(2, int(surface.mesh_subdivisions or 4))
    rise = float(surface.curvature_rise_m or 0.0)

    # Compute average polygon normal for optional crown rise
    arr = np.asarray(b_pts, dtype=float)
    centroid = arr.mean(axis=0)
    poly_n = np.zeros(3, dtype=float)
    for k in range(len(b_pts)):
        v1 = arr[k] - centroid
        v2 = arr[(k + 1) % len(b_pts)] - centroid
        poly_n += np.cross(v1, v2)
    n_mag = float(np.linalg.norm(poly_n))
    unit_n = (poly_n / n_mag) if n_mag > 1e-8 else np.array([0.0, 0.0, 1.0])
    if unit_n[2] < -0.1:
        unit_n = -unit_n

    grid: list[list[tuple[float, float, float]]] = []
    if len(b_pts) == 3:
        # Triangular plate (e.g. cat ear folded plate or glazed eye):
        # Keep a tiny 1.5% tip bevel at u=1 so both OpenCASCADE loft and Trimesh stay non-degenerate.
        p0, p1, p2 = np.asarray(b_pts[0]), np.asarray(b_pts[1]), np.asarray(b_pts[2])
        for r in range(n_sub + 1):
            u = (r / n_sub) * 0.985
            row: list[tuple[float, float, float]] = []
            for c in range(n_sub + 1):
                v = c / n_sub
                base = (1.0 - v) * p0 + v * p1
                pt = (1.0 - u) * base + u * p2
                if abs(rise) > 1e-5:
                    bump = rise * 16.0 * (u / 0.985) * (1.0 - u / 0.985) * v * (1.0 - v)
                    pt = pt + bump * unit_n
                row.append((round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)))
            grid.append(row)
        return grid

    if len(b_pts) == 4:
        # Quad Coons patch
        p00, p01, p11, p10 = (np.asarray(b_pts[i]) for i in range(4))
        for r in range(n_sub + 1):
            u = r / n_sub
            row = []
            for c in range(n_sub + 1):
                v = c / n_sub
                pt = (
                    (1.0 - u) * (1.0 - v) * p00
                    + (1.0 - u) * v * p01
                    + u * v * p11
                    + u * (1.0 - v) * p10
                )
                if abs(rise) > 1e-5:
                    pt = pt + (rise * 16.0 * u * (1.0 - u) * v * (1.0 - v)) * unit_n
                row.append((round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)))
            grid.append(row)
        return grid

    # General N-gon (N >= 5): radial structured grid from inner core ring (3% of radius) to perimeter
    n_ring = max(2, n_sub)
    n_ang = len(b_pts)
    for r in range(n_ring + 1):
        u = 0.03 + 0.97 * (r / n_ring)
        row = []
        for c in range(n_ang + 1):
            perim = arr[c % n_ang]
            pt = centroid + u * (perim - centroid)
            if abs(rise) > 1e-5:
                pt = pt + (rise * (1.0 - u * u)) * unit_n
            row.append((round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)))
        grid.append(row)
    return grid


def _surface_grid_metrics(
    grid: list[list[tuple[float, float, float]]],
) -> dict[str, Any]:
    pts = np.asarray(grid, dtype=float)
    rows, cols = int(pts.shape[0]), int(pts.shape[1])
    area = 0.0
    proj_x = 0.0
    proj_y = 0.0
    proj_z = 0.0
    for r in range(rows - 1):
        for c in range(cols - 1):
            p00, p01, p10, p11 = pts[r, c], pts[r, c + 1], pts[r + 1, c], pts[r + 1, c + 1]
            c1 = np.cross(p01 - p00, p11 - p00)
            c2 = np.cross(p11 - p00, p10 - p00)
            for cr in (c1, c2):
                a_tri = 0.5 * float(np.linalg.norm(cr))
                area += a_tri
                proj_x += 0.5 * abs(float(cr[0]))
                proj_y += 0.5 * abs(float(cr[1]))
                proj_z += 0.5 * abs(float(cr[2]))
    flat = pts.reshape(-1, 3)
    lo = flat.min(axis=0)
    hi = flat.max(axis=0)
    center = (0.5 * (lo + hi)).tolist()
    span = np.maximum(0.05, hi - lo).tolist()
    return {
        "area_m2": round(max(0.05, area), 4),
        "proj_x_m2": round(proj_x, 4),
        "proj_y_m2": round(proj_y, 4),
        "proj_z_m2": round(proj_z, 4),
        "center_m": (round(center[0], 4), round(center[1], 4), round(center[2], 4)),
        "size_m": (round(span[0], 4), round(span[1], 4), round(span[2], 4)),
    }


def _surface_density_kg_m3(surface: BlueprintSurface) -> float:
    if surface.kind == "glazing_curtain":
        return RCC_DENSITY_KG_M3
    if surface.kind == "tensile_membrane":
        return 1450.0
    if surface.kind == "clt_deck":
        return TIMBER_GRADES_MPA["GL32h"]["density_kg_m3"]
    if surface.kind == "cladding":
        return 1650.0
    return RCC_DENSITY_KG_M3  # concrete thin_shell / folded_plate / slab


def _build_surface_component(
    surface: BlueprintSurface,
    grid: list[list[tuple[float, float, float]]],
    metrics: dict[str, Any],
    assembly_id: str,
) -> dict[str, Any]:
    cx, cy, cz = metrics["center_m"]
    sx, sy, sz = metrics["size_m"]
    thk_mm = float(surface.thickness_mm)
    area_m2 = float(metrics["area_m2"])
    cid = surface.catalog_id

    if surface.kind in ("glazing_curtain", "cladding") or cid.startswith("arch_"):
        arch_map = _arch_by_id()
        if cid in arch_map:
            arch_cid = cid
        elif surface.kind == "glazing_curtain" or "curtain" in cid or "glaz" in cid:
            arch_cid = "arch_curtain_wall"
        elif "roof" in cid:
            arch_cid = "arch_roofing_waterproof"
        else:
            arch_cid = "arch_cladding_louvers"
        comp = build_arch_component(
            catalog_id=arch_cid,
            component_id=f"{assembly_id}_surf_{surface.id}",
            variant_id=surface.variant_id,
            name=surface.name or f"Surface {surface.id}",
            position_m=(cx, cy, cz),
            dimension_overrides_mm={
                "width_mm": round(max(sx, 0.2) * 1000.0, 1),
                "height_mm": round(max(sz, sy, 0.2) * 1000.0, 1),
                "length_mm": round(max(sx, sy, 0.2) * 1000.0, 1),
                "thickness_mm": round(thk_mm, 1),
            },
            assembly_id=assembly_id,
            assembly_role=surface.kind,
        )
        comp["universal"]["geometry"]["shell_grid"] = grid
        if (surface.variant_id and "FREEFORM-SHELL" in surface.variant_id.upper()) or (
            comp.get("universal", {}).get("geometry", {}).get("profile") == "freeform_shell"
        ):
            local_grid = [
                [
                    [round(pt[0] - cx, 4), round(pt[1] - cy, 4), round(pt[2] - cz, 4)]
                    for pt in row
                ]
                for row in grid
            ]
            comp["universal"]["geometry"]["freeform_recipe"] = {
                "operation": "freeform_shell",
                "shell_grid_m": local_grid,
                "shell_thickness_mm": round(thk_mm, 1),
            }
        comp["geometry"] = {"kind": "box", "size": [round(sx, 4), round(sy, 4), round(max(sz, thk_mm / 1000.0), 4)]}
        comp["universal"]["quantities"]["area_m2"] = area_m2
        comp["universal"]["quantities"]["volume_m3"] = round(area_m2 * thk_mm / 1000.0, 4)
        comp["universal"]["quantities"]["mass_kg"] = round(
            area_m2 * (thk_mm / 1000.0) * _surface_density_kg_m3(surface), 2
        )
    else:
        str_map = {
            "thin_shell": ("str_longspan_dome_shell", "HYPAR-16X16X120", "hypar_shell", "shells"),
            "folded_plate": ("str_longspan_dome_shell", "HYPAR-16X16X120", "hypar_shell", "shells"),
            "slab": ("str_rcc_slab", "RCC-SLAB-150", "rcc_slab", "slabs"),
            "clt_deck": ("str_timber_clt_panel", "CLT-5PLY-175", "clt_panel", "timber"),
            "tensile_membrane": ("str_longspan_tensile_roof", "PTFE-CANOPY-14X14", "tensile_membrane", "shells"),
            "cladding": ("str_longspan_dome_shell", "HYPAR-16X16X120", "hypar_shell", "cladding"),
        }
        default_cid, default_vid, prof, layer = str_map.get(
            surface.kind, ("str_longspan_dome_shell", "HYPAR-16X16X120", "hypar_shell", "shells")
        )
        use_cid = cid if cid in _structural_catalog_by_id() else default_cid
        use_vid = surface.variant_id or (default_vid if use_cid == default_cid else None)
        comp = build_structural_component(
            catalog_id=use_cid,
            component_id=f"{assembly_id}_surf_{surface.id}",
            variant_id=use_vid,
            name=surface.name or f"Surface {surface.id}",
            layer=layer,
            category=surface.kind if surface.kind in ("slab", "cladding") else "shells",
            position_m=(cx, cy, cz),
            profile_override=prof,
            dimension_overrides_mm={
                "width_mm": round(max(sx, 0.2) * 1000.0, 1),
                "height_mm": round(max(sy, 0.2) * 1000.0, 1),
                "thickness_mm": round(thk_mm, 1),
            },
            shell_grid=grid,
            assembly_id=assembly_id,
            assembly_role=surface.kind,
        )
        if use_vid and "FREEFORM-SHELL" in str(use_vid).upper():
            local_grid = [
                [
                    [round(pt[0] - cx, 4), round(pt[1] - cy, 4), round(pt[2] - cz, 4)]
                    for pt in row
                ]
                for row in grid
            ]
            comp["universal"]["geometry"]["profile"] = "freeform_shell"
            comp["universal"]["geometry"]["freeform_recipe"] = {
                "operation": "freeform_shell",
                "shell_grid_m": local_grid,
                "shell_thickness_mm": round(thk_mm, 1),
            }
        comp["geometry"] = {"kind": "box", "size": [round(sx, 4), round(sy, 4), round(max(sz, thk_mm / 1000.0), 4)]}
        comp["universal"]["quantities"]["area_m2"] = area_m2
        comp["universal"]["quantities"]["volume_m3"] = round(area_m2 * thk_mm / 1000.0, 4)
        comp["universal"]["quantities"]["mass_kg"] = round(
            area_m2 * (thk_mm / 1000.0) * _surface_density_kg_m3(surface), 2
        )

    # Apply distinct architectural finishes onto surface components so zinc/glazing/slabs render faithfully
    _surf_material_presets: dict[str, dict[str, Any]] = {
        "glazing_curtain": {
            "name": "Architectural Structural Glazing",
            "family": "glass",
            "color": "#8cc8e8",
            "opacity": 0.42,
            "roughness": 0.12,
            "metalness": 0.08,
        },
        "cladding": {
            "name": "Standing-Seam Weathered Zinc",
            "family": "metal",
            "color": "#7d8894",
            "opacity": 1.0,
            "roughness": 0.42,
            "metalness": 0.55,
        },
        "thin_shell": {
            "name": "Architectural Roof Shell",
            "family": "composite",
            "color": "#8c96a2",
            "opacity": 1.0,
            "roughness": 0.48,
            "metalness": 0.35,
        },
        "slab": {
            "name": "Cast-in-Place RCC Slab",
            "family": "concrete",
            "color": "#b8b4aa",
            "opacity": 1.0,
            "roughness": 0.78,
            "metalness": 0.02,
        },
    }
    preset = _surf_material_presets.get(surface.kind)
    if preset:
        mat_now = dict(comp.get("material") or {})
        mat_now.update(preset)
        comp["material"] = mat_now
        comp["material_family"] = preset["family"]
        uni_vis = comp.setdefault("universal", {}).setdefault("visualization", {}).setdefault("appearance", {})
        uni_vis["color"] = preset["color"]
        uni_vis["opacity"] = preset["opacity"]

    meta = comp.setdefault("metadata", {})
    meta.update(
        {
            "blueprint_surface_id": surface.id,
            "blueprint_group": surface.group,
            "surface_kind": surface.kind,
            "surface_area_m2": area_m2,
            "support_node_ids": list(surface.support_node_ids or surface.boundary_node_ids),
            "boundary_node_ids": list(surface.boundary_node_ids),
        }
    )
    return comp


_CATALOG_ALIASES: dict[str, tuple[str, str]] = {
    "str_steel_column": ("str_steel_i_section", "ISHB-350"),
    "str_steel_w_col": ("str_steel_i_section", "ISHB-350"),
    "str_steel_beam": ("str_steel_i_section", "ISMB-300"),
    "str_steel_i_beam": ("str_steel_i_section", "ISMB-300"),
    "str_steel_girder": ("str_steel_i_section", "ISMB-400"),
    "str_steel_bracing": ("str_steel_hollow_section", "CHS-168X6"),
    "str_steel_brace": ("str_steel_hollow_section", "CHS-168X6"),
    "str_steel_arch": ("str_steel_hollow_section", "CHS-168X6"),
    "str_steel_chs": ("str_steel_hollow_section", "CHS-168X6"),
    "str_steel_rhs": ("str_steel_hollow_section", "RHS-200X100X6"),
    "str_steel_shs": ("str_steel_hollow_section", "SHS-150X150X6"),
    "str_steel_truss": ("str_steel_hollow_section", "SHS-150X150X6"),
    "str_steel_purlin": ("str_steel_purlin_spaceframe", "Z-PURLIN-200X2.5"),
    "str_steel_spaceframe": ("str_steel_purlin_spaceframe", "MERO-BALL-180"),
    "str_steel_tapered": ("str_steel_peb_tapered", "PEB-RAF-650-350"),
    "str_steel_cable": ("str_longspan_tensile_roof", "STAY-CABLE-36MM"),
    "str_tie_beam": ("str_rcc_beam", "RCC-BM-230X400"),
}

_FAMILY_FALLBACK_HEX: dict[str, str] = {
    "steel": "#4b5a68",
    "metal": "#7d8894",
    "aluminum": "#8c99a6",
    "concrete": "#b8b4aa",
    "glass": "#8cc8e8",
    "timber": "#9c7248",
    "composite": "#85919e",
    "rebar": "#a85432",
    "soil": "#997653",
}


def _ensure_component_material(comp: dict[str, Any]) -> None:
    """Guarantee every compiled component has a valid top-level `material` dict with a `#RRGGBB` hex color."""
    uni = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    uni_app = ((uni.get("visualization") or {}).get("appearance") or {}) if isinstance(uni.get("visualization"), dict) else {}
    uni_mat = (uni.get("material") or {}) if isinstance(uni.get("material"), dict) else {}
    cat_low = str(comp.get("category") or "").lower()
    fam = str(
        comp.get("material_family")
        or (comp.get("material") or {}).get("family") if isinstance(comp.get("material"), dict) else ""
        or uni_mat.get("family")
        or ("glass" if "glaz" in cat_low or "curtain" in cat_low else "concrete" if "foot" in cat_low or "pile" in cat_low or "slab" in cat_low else "steel")
    ).strip() or "steel"

    default_hex = (
        "#8cc8e8" if fam.lower() == "glass" or "glaz" in cat_low or "curtain" in cat_low
        else "#7d8894" if "cladding" in cat_low or "roof" in cat_low
        else "#a85432" if "rebar" in cat_low
        else _FAMILY_FALLBACK_HEX.get(fam.lower(), "#64748b")
    )
    app_color = uni_app.get("color")
    fallback_hex = str(app_color).strip() if isinstance(app_color, str) and app_color.strip().startswith("#") else default_hex

    raw_mat = comp.get("material")
    mat = dict(raw_mat) if isinstance(raw_mat, dict) else {}
    raw_color = mat.get("color")
    if not isinstance(raw_color, str) or not raw_color.strip().startswith("#"):
        mat["color"] = fallback_hex
    mat.setdefault("name", str(uni_mat.get("grade") or comp.get("name") or fam.title()))
    mat.setdefault("family", fam)
    if "opacity" not in mat:
        if "opacity" in uni_app:
            mat["opacity"] = float(uni_app["opacity"])
        elif fam.lower() == "glass" or "glaz" in cat_low or "curtain" in cat_low:
            mat["opacity"] = 0.42
        else:
            mat["opacity"] = 1.0
    if fam.lower() == "rebar" or "rebar" in cat_low:
        mat.setdefault("roughness", float(uni_app.get("roughness", 0.44)))
        mat.setdefault("metalness", float(uni_app.get("metalness", 0.72)))
    else:
        mat.setdefault("roughness", float(uni_app.get("roughness", 0.5)))
        mat.setdefault("metalness", float(uni_app.get("metalness", 0.25 if fam.lower() in ("steel", "metal") else 0.05)))
    comp["material"] = mat
    comp.setdefault("material_family", fam)


def _resolve_member_catalog(member: BlueprintMember) -> tuple[str, str | None, str | None, dict[str, float]]:
    """Map blueprint member catalog/role onto verified Structural Catalog ID, variant, profile, and section overrides."""
    str_cat = _structural_catalog_by_id()
    cid = member.catalog_id
    vid = member.variant_id
    prof_override: str | None = None
    auto_dims: dict[str, float] = {}

    if member.role == "cable" or (vid and "STAY-" in vid.upper() and ("HDPE" in vid.upper() or "CABLE" in vid.upper())):
        # Never allow unknown cable variant_ids (e.g. STAY-61S-HDPE) to fall back to variant[0] PTFE-CANOPY-14X14 (14m!)
        if vid and ("61S" in vid.upper() or "D200" in vid.upper()):
            auto_dims = {"diameter_mm": 200.0, "outer_diameter_mm": 200.0, "width_mm": 200.0, "height_mm": 200.0}
        elif vid and ("37S" in vid.upper() or "D160" in vid.upper()):
            auto_dims = {"diameter_mm": 160.0, "outer_diameter_mm": 160.0, "width_mm": 160.0, "height_mm": 160.0}
        entry_c = str_cat.get(cid) if cid in str_cat else str_cat.get("str_longspan_tensile_roof")
        valid_cable_vids = {
            v["variant_id"]
            for v in (entry_c or {}).get("variants", [])
            if "CABLE" in v["variant_id"].upper() or "STAY" in v["variant_id"].upper()
        } or {"STAY-CABLE-36MM"}
        if cid not in str_cat:
            cid = "str_longspan_tensile_roof"
        if not vid or vid not in valid_cable_vids:
            vid = "STAY-CABLE-36MM"
        prof_override = "cable_stay"
        return cid, vid, prof_override, auto_dims

    if cid not in str_cat and cid.startswith("tr.bridge."):
        from app.services.design.transport_catalog import get_transport_catalog_entry

        tr_entry = get_transport_catalog_entry(cid, vid)
        tr_var = (tr_entry or {}).get("selected_variant") or {}
        if cid in ("tr.bridge.box_girder", "tr.bridge.psc_i_girder"):
            w_mm = float(tr_var.get("width_mm") or (12500.0 if "box" in cid else 2200.0))
            h_mm = float(tr_var.get("height_mm") or (2600.0 if "box" in cid else 1800.0))
            t_mm = float(tr_var.get("thickness_mm") or 280.0)
            auto_dims = {
                "width_mm": w_mm,
                "height_mm": h_mm,
                "start_depth_mm": h_mm,
                "end_depth_mm": h_mm,
                "flange_width_mm": w_mm,
                "flange_thickness_mm": max(36.0, min(120.0, t_mm * 0.25)),
                "web_thickness_mm": max(24.0, min(90.0, t_mm * 0.20)),
                "wall_thickness_mm": max(28.0, min(250.0, t_mm)),
            }
            return "str_steel_peb_tapered", "PLATE-GIRDER-900", None, auto_dims
        if cid in ("tr.bridge.cable_stay_pylon", "tr.bridge.pier_hammerhead", "tr.bridge.abutment_approach"):
            # Pylon / pier leg cross-section (use thickness_mm x length_mm for leg section rather than full 45m tower height)
            leg_w = float(tr_var.get("thickness_mm") or 2400.0)
            leg_h = float(tr_var.get("length_mm") or 3000.0)
            if leg_h > 8000.0:
                leg_h = leg_w
            auto_dims = {
                "width_mm": max(1200.0, min(6000.0, leg_w)),
                "height_mm": max(1200.0, min(6000.0, leg_h)),
            }
            return "str_rcc_column", "RCC-COL-600X600", None, auto_dims

    if cid not in str_cat and cid in _CATALOG_ALIASES:
        cid, alias_vid = _CATALOG_ALIASES[cid]
        vid = vid or alias_vid

    if cid not in str_cat:
        # Sensible fallback based on role — strictly verified registered catalog IDs
        role_defaults = {
            "column": ("str_rcc_column", "RCC-COL-400X400"),
            "beam": ("str_steel_i_section", "ISMB-300"),
            "arch_rib": ("str_steel_hollow_section", "RHS-200X100X6"),
            "brace": ("str_steel_hollow_section", "CHS-168X6"),
            "diagrid": ("str_steel_hollow_section", "CHS-168X6"),
            "cantilever": ("str_steel_i_section", "ISMB-400"),
            "chord": ("str_steel_hollow_section", "SHS-150X150X6"),
            "tie_beam": ("str_rcc_beam", "RCC-BM-230X400"),
            "strut": ("str_steel_hollow_section", "CHS-168X6"),
            "pile": ("str_rcc_column", "RCC-COL-CIR-600"),
        }
        cid, default_vid = role_defaults.get(member.role, ("str_steel_hollow_section", "SHS-150X150X6"))
        vid = vid or default_vid

    # Ensure variant_id belongs to the resolved catalog entry so we never silently mis-resolve
    entry = str_cat.get(cid)
    if entry and vid:
        valid_vids = {v["variant_id"] for v in entry.get("variants", [])}
        if vid not in valid_vids and entry.get("variants"):
            vid = entry["variants"][0]["variant_id"]
    return cid, vid, prof_override, auto_dims


def _is_rcc_member(comp: dict[str, Any]) -> bool:
    u = comp.get("universal") or {}
    mat = (u.get("material") or {}).get("family", "")
    cid = (u.get("identity") or {}).get("catalog_id", "")
    prof = (u.get("geometry") or {}).get("profile", "")
    return mat == "concrete" or cid.startswith("str_rcc_") or prof in ("rcc_column", "rcc_beam", "rcc_slab")


def _is_steel_member(comp: dict[str, Any]) -> bool:
    u = comp.get("universal") or {}
    mat = (u.get("material") or {}).get("family", "")
    cid = (u.get("identity") or {}).get("catalog_id", "")
    return mat == "steel" or cid.startswith("str_steel_")


PAD_SPACING_FRACTION = 0.85
MIN_CLAMPED_PAD_M = 0.6


def support_footprint_limits(blueprint: UniversalStructureBlueprint) -> dict[str, float]:
    """Max plan side (m) for each grounded support's footing so neighbours never overlap.

    Closely spaced supports (e.g. atrium mullion sills ~1.1 m apart) previously received
    2.2 m pads that hard-clashed with each other in the pre-save BIM QA gate. The side is
    clamped to 0.85 x the nearest same-level (|dz| <= 1.0 m) support spacing.
    """
    grounded = [bn for bn in blueprint.nodes if bn.restraint != "none"]
    limits: dict[str, float] = {}
    for a in grounded:
        ax, ay, az = (float(v) for v in a.xyz_m)
        nearest: float | None = None
        for b in grounded:
            if b.id == a.id:
                continue
            bx, by, bz = (float(v) for v in b.xyz_m)
            if abs(bz - az) > 1.0:
                continue
            d = math.hypot(bx - ax, by - ay)
            if d < 1e-6:
                continue
            if nearest is None or d < nearest:
                nearest = d
        if nearest is not None:
            limits[a.id] = max(MIN_CLAMPED_PAD_M, round(PAD_SPACING_FRACTION * nearest, 2))
    return limits


def clamp_foundation_specs_to_spacing(
    blueprint: UniversalStructureBlueprint,
    foundation_specs: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Clamp pad / cap plan dimensions in-place to the support spacing limits. Returns clamp rows."""
    rows: list[dict[str, Any]] = []
    limits = support_footprint_limits(blueprint)
    for nid, spec in foundation_specs.items():
        cap = limits.get(nid)
        if cap is None or not isinstance(spec, dict) or spec.get("kind") == "tension_piles":
            # Pile caps keep their pile-group geometry (shrinking the cap would collapse adjacent
            # pile groups onto each other); only shallow pads / ballast blocks are clamped.
            continue
        keys = ("width_m", "length_m")
        for key in keys:
            val = spec.get(key)
            if isinstance(val, (int, float)) and float(val) > cap:
                rows.append({"node_id": nid, "field": key, "before": float(val), "after": cap})
                spec[key] = cap
    return rows


def compile_universal_blueprint(
    blueprint: UniversalStructureBlueprint,
    *,
    assembly_id: str | None = None,
    foundation_specs: dict[str, dict[str, Any]] | None = None,
    member_design_forces: dict[str, dict[str, float]] | None = None,
    include_subsystems: bool = True,
) -> dict[str, Any]:
    """Compile a `UniversalStructureBlueprint` into Universal Component dicts + analytical mesh metadata.

    Parameters
    ----------
    blueprint:
        Arbitrary 3D nodes, straight/curved members, surfaces, and site/load criteria.
    foundation_specs:
        Optional per-support-node sizing produced by `engineering_verification_loop.py`
        (e.g., `{"paw_fl": {"kind": "pad", "width_m": 2.4, "depth_m": 0.65}}` or
        `{"tail_anchor": {"kind": "tension_piles", "cap_width_m": 2.6, "pile_count": 4, "pile_length_m": 12.0}}`).
    member_design_forces:
        Optional solved FEA envelope forces keyed by `blueprint_member_id` or component ID,
        passed into `build_code_profiled_member_cage(..., design_forces=...)` for RCC members.
    include_subsystems:
        Set False during fast inner FEA iterations if only frame+surface analysis is needed;
        set True for final compiled output with foundations, connections, tie beams, and rebar.
    """
    blueprint = expand_parametric_blueprint(blueprint)
    asm = assembly_id or f"ubp_{abs(hash(blueprint.title)) % 100000:05d}"
    ox, oy, oz = blueprint.origin_m

    # 1. Build analytical integer node table (blueprint nodes first, then curve subdivision nodes)
    node_id_to_int: dict[str, int] = {}
    int_to_node_id: dict[int, str] = {}
    node_xyz_world: dict[str, tuple[float, float, float]] = {}
    int_node_xyz: dict[int, tuple[float, float, float]] = {}
    int_node_restraint: dict[int, str] = {}
    node_nodal_loads: dict[int, dict[str, list[float]]] = {}

    next_nid = 1
    for bn in blueprint.nodes:
        nid = next_nid
        next_nid += 1
        wx = round(ox + bn.xyz_m[0], 4)
        wy = round(oy + bn.xyz_m[1], 4)
        wz = round(oz + bn.xyz_m[2], 4)
        node_id_to_int[bn.id] = nid
        int_to_node_id[nid] = bn.id
        node_xyz_world[bn.id] = (wx, wy, wz)
        int_node_xyz[nid] = (wx, wy, wz)
        int_node_restraint[nid] = bn.restraint
        node_nodal_loads[nid] = {
            "DL": [float(bn.point_load_kn[0]), float(bn.point_load_kn[1]), float(bn.point_load_kn[2])],
            "LL": [float(bn.live_point_load_kn[0]), float(bn.live_point_load_kn[1]), float(bn.live_point_load_kn[2])],
            "WL": [float(bn.wind_point_load_kn[0]), float(bn.wind_point_load_kn[1]), float(bn.wind_point_load_kn[2])],
        }

    components: list[dict[str, Any]] = []
    frame_components: list[dict[str, Any]] = []
    member_segments_map: dict[str, list[dict[str, Any]]] = {}
    node_degree: dict[str, int] = {bn.id: 0 for bn in blueprint.nodes}
    node_has_steel: dict[str, bool] = {bn.id: False for bn in blueprint.nodes}
    node_has_moment_steel: dict[str, bool] = {bn.id: False for bn in blueprint.nodes}

    # 2. Compile straight & curved members into real Universal Structural Components
    for bm in blueprint.members:
        p_i = node_xyz_world[bm.node_i]
        p_j = node_xyz_world[bm.node_j]
        pts = sample_member_curve_points(p_i, p_j, bm)
        cid, vid, prof_override, auto_dims = _resolve_member_catalog(bm)
        eff_dims: dict[str, float] | None = None
        if auto_dims or bm.dimension_overrides_mm:
            eff_dims = dict(auto_dims)
            if bm.dimension_overrides_mm:
                eff_dims.update(bm.dimension_overrides_mm)

        seg_node_ints: list[int] = [node_id_to_int[bm.node_i]]
        for k in range(1, len(pts) - 1):
            inid = next_nid
            next_nid += 1
            int_node_xyz[inid] = pts[k]
            int_node_restraint[inid] = "none"
            node_nodal_loads[inid] = {"DL": [0.0, 0.0, 0.0], "LL": [0.0, 0.0, 0.0], "WL": [0.0, 0.0, 0.0]}
            seg_node_ints.append(inid)
        seg_node_ints.append(node_id_to_int[bm.node_j])

        node_degree[bm.node_i] = node_degree.get(bm.node_i, 0) + 1
        node_degree[bm.node_j] = node_degree.get(bm.node_j, 0) + 1

        seg_comps: list[dict[str, Any]] = []
        n_segs = len(pts) - 1
        for s_idx in range(n_segs):
            a_pt = pts[s_idx]
            b_pt = pts[s_idx + 1]
            if _v_dist(a_pt, b_pt) < 1e-4:
                continue
            ni = seg_node_ints[s_idx]
            nj = seg_node_ints[s_idx + 1]
            rel_i = bm.end_release_i if s_idx == 0 else "fixed"
            rel_j = bm.end_release_j if s_idx == n_segs - 1 else "fixed"
            # Support restraint attached to first segment touching a restrained node
            restraint_tag: str | None = None
            if s_idx == 0 and int_node_restraint.get(ni, "none") != "none":
                restraint_tag = int_node_restraint[ni]

            comp_id = f"{asm}_m_{bm.id}" if n_segs == 1 else f"{asm}_m_{bm.id}_s{s_idx + 1}"
            comp_name = (bm.name or f"{bm.role.title()} {bm.id}") + (f" [{s_idx + 1}/{n_segs}]" if n_segs > 1 else "")

            geom_a_pt = a_pt
            geom_b_pt = b_pt
            if bm.role == "tie_beam" and abs(a_pt[2] - oz) <= 0.15 and abs(b_pt[2] - oz) <= 0.15:
                # Place grade/sub-grade tie beams cleanly beneath the ground slab soffit (matching auto tie-beams)
                geom_a_pt = (a_pt[0], a_pt[1], round(a_pt[2] - 0.22, 4))
                geom_b_pt = (b_pt[0], b_pt[1], round(b_pt[2] - 0.22, 4))

            comp = _line_member(
                catalog_id=cid,
                component_id=comp_id,
                variant_id=vid,
                name=comp_name,
                start_pt_m=geom_a_pt,
                end_pt_m=geom_b_pt,
                node_i=ni,
                node_j=nj,
                assembly_id=asm,
                assembly_role=bm.role,
                support_restraint=restraint_tag,
                end_release_i=rel_i,
                end_release_j=rel_j,
                load_udl_kn_m=float(bm.load_udl_kn_m),
                dim_overrides=dict(eff_dims) if eff_dims else None,
                profile_override=prof_override,
                extras={
                    "blueprint_member_id": bm.id,
                    "blueprint_role": bm.role,
                    "blueprint_group": bm.group,
                    "section_name": vid or cid,
                    "curve_type": bm.curve_type,
                    "segment_index": s_idx,
                    "segment_count": n_segs,
                    "live_udl_kn_m": float(bm.live_udl_kn_m),
                    "tension_only": bm.role == "cable",
                },
            )
            seg_len = _v_dist(a_pt, b_pt)
            geom = comp.get("geometry")
            if isinstance(geom, dict) and isinstance(geom.get("size"), list) and len(geom["size"]) >= 3:
                if float(geom["size"][2] or 0.0) < 0.85 * seg_len:
                    geom["size"] = [geom["size"][0], geom["size"][1], round(seg_len, 4)]
            seg_comps.append(comp)
            components.append(comp)
            frame_components.append(comp)

            if _is_steel_member(comp):
                node_has_steel[bm.node_i] = True
                node_has_steel[bm.node_j] = True
                if bm.end_release_i == "fixed" and bm.role in ("beam", "arch_rib", "cantilever", "column"):
                    node_has_moment_steel[bm.node_i] = True
                if bm.end_release_j == "fixed" and bm.role in ("beam", "arch_rib", "cantilever", "column"):
                    node_has_moment_steel[bm.node_j] = True

        member_segments_map[bm.id] = seg_comps

    # 3. Compile surfaces into watertight shell_grid Universal Components & accumulate tributary loads
    surface_components: list[dict[str, Any]] = []
    surface_load_summary: list[dict[str, Any]] = []
    for surf in blueprint.surfaces:
        grid = _build_surface_grid(surf, node_xyz_world)
        metrics = _surface_grid_metrics(grid)
        s_comp = _build_surface_component(surf, grid, metrics, asm)
        components.append(s_comp)
        surface_components.append(s_comp)

        area_m2 = float(metrics["area_m2"])
        rho = _surface_density_kg_m3(surf)
        sw_kn_m2 = (float(surf.thickness_mm) / 1000.0) * rho * GAMMA_WATER_KN_M3 / 1000.0 if surf.include_self_weight else 0.0
        dl_total_kn = area_m2 * (sw_kn_m2 + float(surf.dead_load_kn_m2))
        ll_total_kn = area_m2 * float(surf.live_load_kn_m2)
        wl_x_kn = float(metrics["proj_x_m2"]) * float(surf.wind_pressure_kn_m2)
        wl_y_kn = float(metrics["proj_y_m2"]) * float(surf.wind_pressure_kn_m2)
        wl_uplift_kn = float(metrics["proj_z_m2"]) * float(surf.wind_pressure_kn_m2) * 0.70

        supp_ids = list(surf.support_node_ids or surf.boundary_node_ids)
        valid_supp_ints = [node_id_to_int[nid] for nid in supp_ids if nid in node_id_to_int]
        if valid_supp_ints:
            w = 1.0 / len(valid_supp_ints)
            for snid in valid_supp_ints:
                node_nodal_loads[snid]["DL"][2] -= dl_total_kn * w
                node_nodal_loads[snid]["LL"][2] -= ll_total_kn * w
                node_nodal_loads[snid]["WL"][0] += wl_x_kn * w
                node_nodal_loads[snid]["WL"][1] += wl_y_kn * w
                node_nodal_loads[snid]["WL"][2] += wl_uplift_kn * w

        surface_load_summary.append(
            {
                "surface_id": surf.id,
                "kind": surf.kind,
                "area_m2": area_m2,
                "dl_kn": round(dl_total_kn, 2),
                "ll_kn": round(ll_total_kn, 2),
                "wl_x_kn": round(wl_x_kn, 2),
                "wl_y_kn": round(wl_y_kn, 2),
                "wl_uplift_kn": round(wl_uplift_kn, 2),
                "support_node_count": len(valid_supp_ints),
            }
        )

    # 4. Automatic Engineering Subsystems (Foundations, Tie Beams, Connections, Rebar Cages)
    subsystem_counts = {"foundations": 0, "piles": 0, "tie_beams": 0, "connections": 0, "rebar_cages": 0}
    foundation_components: list[dict[str, Any]] = []
    if include_subsystems:
        fspecs = foundation_specs or {}
        grounded_nodes = [bn for bn in blueprint.nodes if bn.restraint != "none"]
        footprint_limits = support_footprint_limits(blueprint)

        # 4a. Foundations (Shallow Pad OR Tension Pile Cap + Piles OR Counterweight Ballast)
        if blueprint.subsystems.auto_foundations:
            for bn in grounded_nodes:
                wx, wy, wz = node_xyz_world[bn.id]
                spec_f = fspecs.get(bn.id) or {}
                f_kind = spec_f.get("kind") or (
                    "tension_piles" if blueprint.subsystems.foundation_system == "pile_cap" else "pad"
                )
                if f_kind == "tension_piles":
                    cap_w_m = float(spec_f.get("cap_width_m") or 2.6)
                    if bn.id in footprint_limits:
                        cap_w_m = min(cap_w_m, max(MIN_CLAMPED_PAD_M, footprint_limits[bn.id]))
                    cap_h_m = float(spec_f.get("cap_depth_m") or 1.0)
                    pile_len_m = float(spec_f.get("pile_length_m") or 12.0)
                    pile_dia_mm = float(spec_f.get("pile_dia_mm") or 600.0)
                    pile_count = max(1, int(spec_f.get("pile_count") or 4))
                    if cap_w_m < 1.15:
                        pile_count = 1
                        pile_dia_mm = min(pile_dia_mm, max(300.0, round(cap_w_m * 500.0, 1)))
                        pile_offsets = [(0.0, 0.0)]
                    elif cap_w_m < 1.80:
                        pile_count = min(pile_count, 2)
                        pile_dia_mm = min(pile_dia_mm, 380.0)
                        pile_r = 0.5 * (pile_dia_mm / 1000.0)
                        off = max(pile_r + 0.06, min(0.26 * cap_w_m, 0.5 * cap_w_m - pile_r - 0.04))
                        pile_offsets = [(-off, 0.0), (off, 0.0)] if pile_count == 2 else [(0.0, 0.0)]
                    else:
                        pile_count = min(pile_count, 4)
                        if cap_w_m < 2.2:
                            pile_dia_mm = min(pile_dia_mm, 500.0)
                        pile_r = 0.5 * (pile_dia_mm / 1000.0)
                        off = max(pile_r + 0.08, min(0.30 * cap_w_m, 0.5 * cap_w_m - pile_r - 0.05))
                        pile_offsets = (
                            [(-off, -off), (off, -off), (off, off), (-off, off)]
                            if pile_count >= 4
                            else [(-off, 0.0), (off, 0.0)]
                        )

                    cap = build_geotech_component(
                        "geo.deep.caisson_cap",
                        component_id=f"{asm}_pilecap_{bn.id}",
                        variant_id="PILECAP-3.2x3.2x1.1",
                        name_override=f"Tension Pile Cap @ {bn.id}",
                        position_m=(wx, wy, round(wz - 0.5 * cap_h_m, 4)),
                        custom_dimensions={
                            "width_mm": round(cap_w_m * 1000.0, 1),
                            "height_mm": round(cap_w_m * 1000.0, 1),
                            "thickness_mm": round(cap_h_m * 1000.0, 1),
                            "length_mm": round(cap_h_m * 1000.0, 1),
                            "diameter_mm": round(cap_w_m * 1000.0, 1),
                        },
                        assembly_id=asm,
                        assembly_role="tension_pile_cap",
                    )
                    cap["geometry"] = {"kind": "box", "size": [round(cap_w_m, 3), round(cap_w_m, 3), round(cap_h_m, 3)]}
                    cap.setdefault("metadata", {}).update(
                        {
                            "support_node_id": bn.id,
                            "foundation_kind": "tension_piles",
                            "uplift_mitigation": "tension_piles",
                            "pile_count": pile_count,
                            "soil_bearing_kpa": blueprint.soil_bearing_kpa,
                            "soil_bearing_source": blueprint.soil_bearing_source,
                        }
                    )
                    components.append(cap)
                    foundation_components.append(cap)
                    subsystem_counts["foundations"] += 1

                    for pi, (dxp, dyp) in enumerate(pile_offsets[:pile_count], start=1):
                        pile = build_geotech_component(
                            "geo.deep.pile",
                            component_id=f"{asm}_pile_{bn.id}_{pi}",
                            variant_id="BORED-D600-15M",
                            name_override=f"Tension Bored Pile #{pi} @ {bn.id}",
                            position_m=(round(wx + dxp, 4), round(wy + dyp, 4), round(wz - cap_h_m - 0.5 * pile_len_m, 4)),
                            custom_dimensions={
                                "diameter_mm": round(pile_dia_mm, 1),
                                "length_mm": round(pile_len_m * 1000.0, 1),
                            },
                            host_component_id=cap["id"],
                            assembly_id=asm,
                            assembly_role="tension_pile",
                        )
                        pile.setdefault("metadata", {}).update(
                            {
                                "support_node_id": bn.id,
                                "uplift_tension_pile": True,
                            }
                        )
                        components.append(pile)
                        subsystem_counts["piles"] += 1
                else:
                    pad_w_m = float(spec_f.get("width_m") or 2.2)
                    pad_l_m = float(spec_f.get("length_m") or pad_w_m)
                    if bn.id in footprint_limits:
                        pad_w_m = min(pad_w_m, footprint_limits[bn.id])
                        pad_l_m = min(pad_l_m, footprint_limits[bn.id])
                    pad_t_m = float(spec_f.get("depth_m") or (1.1 if f_kind == "counterweight_ballast" else 0.55))
                    pad = build_geotech_component(
                        "geo.shallow.pad_footing",
                        component_id=f"{asm}_pad_{bn.id}",
                        variant_id="PAD-FLAT-2x2",
                        name_override=(
                            f"Counterweight Ballast Block @ {bn.id}"
                            if f_kind == "counterweight_ballast"
                            else f"Spread Pad Footing @ {bn.id}"
                        ),
                        position_m=(wx, wy, round(wz - 0.5 * pad_t_m, 4)),
                        custom_dimensions={
                            "width_mm": round(pad_w_m * 1000.0, 1),
                            "height_mm": round(pad_l_m * 1000.0, 1),
                            "thickness_mm": round(pad_t_m * 1000.0, 1),
                            "top_width_mm": round(pad_w_m * 1000.0, 1),
                            "top_height_mm": round(pad_l_m * 1000.0, 1),
                        },
                        assembly_id=asm,
                        assembly_role="counterweight_ballast" if f_kind == "counterweight_ballast" else "pad_footing",
                    )
                    pad["geometry"] = {"kind": "box", "size": [round(pad_w_m, 3), round(pad_l_m, 3), round(pad_t_m, 3)]}
                    pad.setdefault("metadata", {}).update(
                        {
                            "support_node_id": bn.id,
                            "foundation_kind": f_kind,
                            "soil_bearing_kpa": blueprint.soil_bearing_kpa,
                            "soil_bearing_source": blueprint.soil_bearing_source,
                        }
                    )
                    components.append(pad)
                    foundation_components.append(pad)
                    subsystem_counts["foundations"] += 1

        # 4b. Grade Tie Beams connecting adjacent grounded supports on the same elevation
        if blueprint.subsystems.auto_grade_tie_beams and len(grounded_nodes) >= 2:
            existing_pairs = {
                tuple(sorted((m.node_i, m.node_j))) for m in blueprint.members
            }
            existing_tie_segs = [
                (node_xyz_world[m.node_i], node_xyz_world[m.node_j], m.node_i, m.node_j)
                for m in blueprint.members
                if m.role == "tie_beam" and m.node_i in node_xyz_world and m.node_j in node_xyz_world
            ]

            def _seg2d_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
                vx, vy = b[0] - a[0], b[1] - a[1]
                l2 = vx * vx + vy * vy
                if l2 < 1e-8:
                    return math.hypot(p[0] - a[0], p[1] - a[1])
                t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2))
                return math.hypot(p[0] - (a[0] + t * vx), p[1] - (a[1] + t * vy))

            def _segs_cross_or_overlap_xy(
                pa: tuple[float, float, float],
                pb: tuple[float, float, float],
                qa: tuple[float, float, float],
                qb: tuple[float, float, float],
            ) -> bool:
                for frac in (0.20, 0.50, 0.80):
                    pt_p = (pa[0] + frac * (pb[0] - pa[0]), pa[1] + frac * (pb[1] - pa[1]))
                    if _seg2d_dist(pt_p, (qa[0], qa[1]), (qb[0], qb[1])) <= 0.45:
                        return True
                    pt_q = (qa[0] + frac * (qb[0] - qa[0]), qa[1] + frac * (qb[1] - qa[1]))
                    if _seg2d_dist(pt_q, (pa[0], pa[1]), (pb[0], pb[1])) <= 0.45:
                        return True
                # 2D proper segment crossing check
                ax, ay, bx, by = pa[0], pa[1], pb[0], pb[1]
                cx, cy, dx, dy = qa[0], qa[1], qb[0], qb[1]
                def ccw(p1x: float, p1y: float, p2x: float, p2y: float, p3x: float, p3y: float) -> float:
                    return (p3y - p1y) * (p2x - p1x) - (p2y - p1y) * (p3x - p1x)
                d1 = ccw(ax, ay, bx, by, cx, cy)
                d2 = ccw(ax, ay, bx, by, dx, dy)
                d3 = ccw(cx, cy, dx, dy, ax, ay)
                d4 = ccw(cx, cy, dx, dy, bx, by)
                if ((d1 > 1e-4 and d2 < -1e-4) or (d1 < -1e-4 and d2 > 1e-4)) and ((d3 > 1e-4 and d4 < -1e-4) or (d3 < -1e-4 and d4 > 1e-4)):
                    return True
                return False

            def _acute_at_shared_node(
                a_id: str,
                b_id: str,
                pa: tuple[float, float, float],
                pb: tuple[float, float, float],
                qa: tuple[float, float, float],
                qb: tuple[float, float, float],
                qi: str,
                qj: str,
            ) -> bool:
                """Reject a tie beam leaving a shared support within ~26 deg of an existing one.

                Two 230 mm grade beams fanning out of one pad at an acute angle overlap over most
                of their length (hard STR x STR clash). Directions are taken *away* from the shared
                node, so a straight continuation (A-B-C, 180 deg) is still allowed.
                """
                shared = {a_id, b_id} & {qi, qj}
                if len(shared) != 1:
                    return False
                s_id = next(iter(shared))
                origin = pa if s_id == a_id else pb
                p_far = pb if s_id == a_id else pa
                q_far = qb if s_id == qi else qa
                v1 = (p_far[0] - origin[0], p_far[1] - origin[1])
                v2 = (q_far[0] - origin[0], q_far[1] - origin[1])
                n1, n2 = math.hypot(*v1), math.hypot(*v2)
                if n1 < 1e-6 or n2 < 1e-6:
                    return False
                return (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2) >= 0.90

            # Connect each grounded node to its 2 nearest grounded neighbors at similar Z (within 1.0 m)
            tie_pairs: set[tuple[str, str]] = set()
            for a in grounded_nodes:
                pa = node_xyz_world[a.id]
                neighbors = [
                    (b, _v_dist(pa, node_xyz_world[b.id]))
                    for b in grounded_nodes
                    if b.id != a.id and abs(node_xyz_world[b.id][2] - pa[2]) <= 1.0
                ]
                neighbors.sort(key=lambda item: item[1])
                for b, dist in neighbors[:2]:
                    if 1.0 <= dist <= 28.0:
                        pair = tuple(sorted((a.id, b.id)))
                        if pair in existing_pairs:
                            continue
                        pb = node_xyz_world[b.id]
                        if any(
                            _segs_cross_or_overlap_xy(pa, pb, ea, eb)
                            for ea, eb, ni, nj in existing_tie_segs
                        ):
                            continue
                        if any(
                            _acute_at_shared_node(a.id, b.id, pa, pb, ea, eb, ni, nj)
                            for ea, eb, ni, nj in existing_tie_segs
                        ):
                            continue
                        tie_pairs.add(pair)
                        existing_tie_segs.append((pa, pb, a.id, b.id))
            for idx_tb, (na_id, nb_id) in enumerate(sorted(tie_pairs), start=1):
                pa = node_xyz_world[na_id]
                pb = node_xyz_world[nb_id]
                tb = _line_member(
                    catalog_id="str_rcc_beam",
                    component_id=f"{asm}_tiebeam_{idx_tb}",
                    variant_id="RCC-BM-230X400",
                    name=f"Grade Tie Beam {na_id}-{nb_id}",
                    start_pt_m=(pa[0], pa[1], round(pa[2] - 0.2, 4)),
                    end_pt_m=(pb[0], pb[1], round(pb[2] - 0.2, 4)),
                    node_i=node_id_to_int[na_id],
                    node_j=node_id_to_int[nb_id],
                    assembly_id=asm,
                    assembly_role="grade_tie_beam",
                    layer="plinth_beams",
                    category="plinth_beams",
                    extras={"blueprint_group": "substructure", "non_primary_tie": True},
                )
                components.append(tb)
                subsystem_counts["tie_beams"] += 1

        # 4c. Steel Connections (Baseplates at grounded steel supports, MERO/Gusset at multi-member nodes)
        if blueprint.subsystems.auto_connections:
            for bn in grounded_nodes:
                if node_has_steel.get(bn.id):
                    wx, wy, wz = node_xyz_world[bn.id]
                    bp_vid = "BP-600X600X32-6M27" if bn.restraint == "fixed" else "BP-450X450X25-4M24"
                    bp = build_structural_component(
                        catalog_id="str_conn_baseplate",
                        component_id=f"{asm}_bp_{bn.id}",
                        variant_id=bp_vid,
                        name=f"Column Base Plate @ {bn.id}",
                        position_m=(wx, wy, round(wz + 0.015, 4)),
                        assembly_id=asm,
                        assembly_role="base_plate",
                    )
                    components.append(bp)
                    subsystem_counts["connections"] += 1

            for bn in blueprint.nodes:
                if bn.restraint != "none" or not node_has_steel.get(bn.id):
                    continue
                deg = node_degree.get(bn.id, 0)
                wx, wy, wz = node_xyz_world[bn.id]
                if deg >= 3:
                    node_conn = build_structural_component(
                        catalog_id="str_steel_purlin_spaceframe",
                        component_id=f"{asm}_node_{bn.id}",
                        variant_id="MERO-BALL-180",
                        name=f"Space-Frame Node @ {bn.id}",
                        layer="connections",
                        category="steel_connection",
                        position_m=(wx, wy, wz),
                        profile_override="mero_node",
                        assembly_id=asm,
                        assembly_role="spaceframe_node",
                    )
                    components.append(node_conn)
                    subsystem_counts["connections"] += 1
                elif deg == 2 and node_has_moment_steel.get(bn.id):
                    ep = build_structural_component(
                        catalog_id="str_conn_moment_endplate",
                        component_id=f"{asm}_mep_{bn.id}",
                        variant_id="MEP-240X520X22-8M20",
                        name=f"Moment End-Plate @ {bn.id}",
                        position_m=(wx, wy, wz),
                        assembly_id=asm,
                        assembly_role="moment_endplate",
                    )
                    components.append(ep)
                    subsystem_counts["connections"] += 1

        # 4d. Code-Profiled RCC Rebar Cages driven by solved FEA envelope forces (quantity_included=False!)
        if blueprint.subsystems.auto_rebar_cages:
            forces_map = member_design_forces or {}
            rc_cages: list[dict[str, Any]] = []

            # Rebar cages for RCC frame members
            for comp in frame_components:
                if not _is_rcc_member(comp):
                    continue
                u = comp["universal"]
                g = u["geometry"]
                bm_id = str((comp.get("metadata") or {}).get("blueprint_member_id") or comp["id"])
                role = str((comp.get("metadata") or {}).get("blueprint_role") or "beam")
                length_m = max(0.4, float(g.get("length_mm") or 3000.0) / 1000.0)
                w_m = max(0.2, float(g.get("width_mm") or 350.0) / 1000.0)
                h_m = max(0.2, float(g.get("height_mm") or 450.0) / 1000.0)
                pos = tuple(float(v) for v in (comp["transform"]["position"])[:3])
                rot = tuple(float(v) for v in (comp["transform"]["rotation_deg"])[:3])
                mtype = "column" if role in ("column", "pile", "strut") else "beam"
                df = forces_map.get(bm_id) or forces_map.get(comp["id"])
                cage_prim = build_code_profiled_member_cage(
                    name=f"{comp['id']}_rebar",
                    center=pos,
                    size=(w_m, h_m, length_m),
                    member_type=mtype,
                    code_profile_id=blueprint.subsystems.rebar_code_profile_id,
                    seismic_zone=blueprint.subsystems.seismic_zone,
                    exposure_class=blueprint.subsystems.exposure_class,
                    rotation_deg=rot,
                    parent_id=comp["id"],
                    has_structural_analysis_forces=bool(df),
                    design_forces=df,
                )
                rc_cages.append(_prim_box_to_component(cage_prim))

            # Rebar cages for RCC footings & pile caps
            for fcomp in foundation_components:
                sz = fcomp["geometry"]["size"]
                pos = tuple(float(v) for v in (fcomp["transform"]["position"])[:3])
                nid = str((fcomp.get("metadata") or {}).get("support_node_id") or fcomp["id"])
                df = forces_map.get(f"support:{nid}") or forces_map.get(fcomp["id"])
                cage_prim = build_code_profiled_member_cage(
                    name=f"{fcomp['id']}_rebar",
                    center=pos,
                    size=(float(sz[0]), float(sz[1]), float(sz[2])),
                    cover_m=0.075,
                    member_type="footing",
                    code_profile_id=blueprint.subsystems.rebar_code_profile_id,
                    seismic_zone=blueprint.subsystems.seismic_zone,
                    exposure_class="against_earth",
                    parent_id=fcomp["id"],
                    has_structural_analysis_forces=bool(df),
                    design_forces=df,
                )
                rc_cages.append(_prim_box_to_component(cage_prim))

            components.extend(rc_cages)
            subsystem_counts["rebar_cages"] = len(rc_cages)

    # 4e. Post-FEA Deterministic UCL LOD 300-400 Detailing Pass (strictly gated on include_subsystems)
    detailing_meta: dict[str, Any] = {
        "enabled": False,
        "lod_level": blueprint.detailing.lod_level,
        "typology": "building",
        "added_components": 0,
        "counts": {},
        "skipped_reasons": [],
    }
    if include_subsystems and blueprint.detailing.enabled:
        detail_res = detail_compiled_blueprint(
            blueprint,
            components,
            member_design_forces=member_design_forces,
            foundation_specs=foundation_specs,
        )
        added_comps = detail_res["components"]
        components.extend(added_comps)
        detailing_meta = {
            "enabled": True,
            "lod_level": detail_res["lod_level"],
            "typology": detail_res.get("typology", "building"),
            "added_components": len(added_comps),
            "counts": detail_res["counts"],
            "skipped_reasons": detail_res["skipped_reasons"],
        }

    # Guarantee every compiled component has a valid hex material.color & catalog identity before leaving the compiler
    for comp in components:
        _ensure_component_material(comp)
        ensure_component_identity(comp, in_place=True)

    # Bounding box summary
    all_pts = list(int_node_xyz.values()) or [(0.0, 0.0, 0.0)]
    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    zs = [p[2] for p in all_pts]

    return {
        "assembly_id": asm,
        "title": blueprint.title,
        "structural_system": blueprint.structural_system,
        "design_code": blueprint.design_code,
        "soil_bearing_kpa": blueprint.soil_bearing_kpa,
        "soil_bearing_source": blueprint.soil_bearing_source,
        "disclaimer": blueprint.disclaimer,
        "components": components,
        "frame_components": frame_components,
        "surface_components": surface_components,
        "foundation_components": foundation_components,
        "node_id_to_int": node_id_to_int,
        "int_to_node_id": int_to_node_id,
        "node_xyz_world": node_xyz_world,
        "int_node_xyz": int_node_xyz,
        "int_node_restraint": int_node_restraint,
        "node_nodal_loads": node_nodal_loads,
        "surface_load_summary": surface_load_summary,
        "subsystem_counts": subsystem_counts,
        "detailing": detailing_meta,
        "bounds_m": {
            "min": [round(min(xs), 3), round(min(ys), 3), round(min(zs), 3)],
            "max": [round(max(xs), 3), round(max(ys), 3), round(max(zs), 3)],
            "span_x_m": round(max(xs) - min(xs), 3),
            "span_y_m": round(max(ys) - min(ys), 3),
            "height_z_m": round(max(zs) - min(zs), 3),
        },
        "component_count": len(components),
    }


def _prim_box_to_component(prim: dict[str, Any]) -> dict[str, Any]:
    """Convert a `prim_box` rebar cage geometry object into an EditableModelComponent dict."""
    meta = dict(prim.get("metadata") or {})
    meta["quantity_included"] = False
    meta.setdefault("assembly_role", "rebar_cage")
    comp_out = {
        "id": str(prim["name"]),
        "name": str(prim["name"]),
        "category": "rebar_cages",
        "layer_group": "rebar_cages",
        "structural_tier": "internal_structural_detail",
        "material_family": "rebar",
        "material": {
            "name": "Fe500D Ribbed Rebar",
            "family": "rebar",
            "color": "#a85432",
            "opacity": 1.0,
            "roughness": 0.44,
            "metalness": 0.72,
        },
        "visible": True,
        "locked": False,
        "quantity_included": False,
        "quantity": {"included": False},
        "parent_id": prim.get("parent_id"),
        "transform": {
            "position": list(prim["center"]),
            "rotation_deg": list(prim.get("rotation_deg") or [0.0, 0.0, float(prim.get("rotation_z_deg") or 0.0)]),
            "scale": [1.0, 1.0, 1.0],
        },
        "geometry": {
            "kind": "box",
            "size": list(prim["size"]),
        },
        "metadata": meta,
    }
    comp_out = ensure_component_identity(comp_out, in_place=True)
    uni = comp_out.get("universal")
    if isinstance(uni, dict):
        uni.setdefault("construction", {})["assembly_role"] = "rebar_cage"
    return comp_out


def compiled_blueprint_to_document(
    blueprint: UniversalStructureBlueprint,
    compiled: dict[str, Any],
    verification: dict[str, Any] | None = None,
    *,
    project_id: int = 1,
    scenario_id: int = 1,
) -> dict[str, Any]:
    """Wrap a compiled Universal Blueprint into a complete EditableModelDocument + geometry_spec."""
    components = list(compiled["components"])
    bounds = compiled["bounds_m"]
    objects: list[dict[str, Any]] = []
    for c in components:
        tr = c.get("transform") or {}
        g = c.get("geometry") or {}
        obj: dict[str, Any] = {
            "id": c["id"],
            "name": c.get("name") or c["id"],
            "type": g.get("kind", "box"),
            "layer": c.get("layer_group") or c.get("category") or "structural",
            "category": c.get("category") or "structural",
            "center": list(tr.get("position") or [0.0, 0.0, 0.0]),
            "size": list(g.get("size") or [0.5, 0.5, 0.5]),
            "rotation_deg": list(tr.get("rotation_deg") or [0.0, 0.0, 0.0]),
            "material": c.get("material") or c.get("material_family") or "steel",
            "quantity_included": bool(c.get("quantity_included", True)),
            "metadata": dict(c.get("metadata") or {}),
        }
        if c.get("structural_tier"):
            obj["structural_tier"] = c["structural_tier"]
        if c.get("layer_group"):
            obj["layer_group"] = c["layer_group"]
        if c.get("material_family"):
            obj["material_family"] = c["material_family"]
        if isinstance(c.get("catalog_id"), str):
            obj["catalog_id"] = c["catalog_id"]
        if isinstance(c.get("identity"), dict):
            obj["identity"] = dict(c["identity"])
        if c.get("universal") is not None:
            obj["universal"] = c["universal"]
        objects.append(obj)

    geometry_spec = {
        "schema_version": 2,
        "archetype": "universal_blueprint",
        "title": blueprint.title,
        "structural_system": blueprint.structural_system,
        "units": "m",
        "objects": objects,
        "bounds_m": bounds,
    }
    return {
        "schema_version": 2,
        "project_id": project_id,
        "scenario_id": scenario_id,
        "project_type": "universal_blueprint",
        "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": components,
        "geometry_spec": geometry_spec,
        "metadata": {
            "source": "universal_blueprint_compiler",
            "title": blueprint.title,
            "structural_system": blueprint.structural_system,
            "design_code": blueprint.design_code,
            "soil_bearing_kpa": blueprint.soil_bearing_kpa,
            "soil_bearing_source": blueprint.soil_bearing_source,
            "disclaimer": blueprint.disclaimer,
            "subsystem_counts": compiled["subsystem_counts"],
            "detailing": compiled.get("detailing"),
            "bounds_m": bounds,
            "verification_summary": (verification or {}).get("summary"),
        },
    }


def default_universal_blueprint() -> UniversalStructureBlueprint:
    """Compact, mathematically verified 3D portal pavilion blueprint for default router smoke checks."""
    return UniversalStructureBlueprint.model_validate(
        {
            "title": "Parametric Steel Portal Pavilion",
            "concept_summary": "Default 6m x 6m braced steel portal pavilion compiled from verified Universal Component Library members.",
            "structural_system": "braced_frame",
            "design_code": "IS 456 / IS 800",
            "soil_bearing_kpa": 200.0,
            "wind_speed_m_s": 39.0,
            "nodes": [
                {"id": "b1", "xyz_m": [-3.0, -3.0, 0.0], "restraint": "fixed"},
                {"id": "b2", "xyz_m": [3.0, -3.0, 0.0], "restraint": "fixed"},
                {"id": "b3", "xyz_m": [3.0, 3.0, 0.0], "restraint": "fixed"},
                {"id": "b4", "xyz_m": [-3.0, 3.0, 0.0], "restraint": "fixed"},
                {"id": "t1", "xyz_m": [-3.0, -3.0, 3.8], "restraint": "none"},
                {"id": "t2", "xyz_m": [3.0, -3.0, 3.8], "restraint": "none"},
                {"id": "t3", "xyz_m": [3.0, 3.0, 3.8], "restraint": "none"},
                {"id": "t4", "xyz_m": [-3.0, 3.0, 3.8], "restraint": "none"},
            ],
            "members": [
                {"id": "c1", "node_i": "b1", "node_j": "t1", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISHB-350"},
                {"id": "c2", "node_i": "b2", "node_j": "t2", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISHB-350"},
                {"id": "c3", "node_i": "b3", "node_j": "t3", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISHB-350"},
                {"id": "c4", "node_i": "b4", "node_j": "t4", "role": "column", "catalog_id": "str_steel_i_section", "variant_id": "ISHB-350"},
                {"id": "bm1", "node_i": "t1", "node_j": "t2", "role": "beam", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-300"},
                {"id": "bm2", "node_i": "t2", "node_j": "t3", "role": "beam", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-300"},
                {"id": "bm3", "node_i": "t3", "node_j": "t4", "role": "beam", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-300"},
                {"id": "bm4", "node_i": "t4", "node_j": "t1", "role": "beam", "catalog_id": "str_steel_i_section", "variant_id": "ISMB-300"},
                {"id": "br1", "node_i": "b1", "node_j": "t2", "role": "brace", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6", "end_release_i": "pinned", "end_release_j": "pinned"},
                {"id": "br2", "node_i": "b4", "node_j": "t3", "role": "brace", "catalog_id": "str_steel_hollow_section", "variant_id": "CHS-168X6", "end_release_i": "pinned", "end_release_j": "pinned"},
            ],
            "surfaces": [
                {
                    "id": "roof_shell",
                    "boundary_node_ids": ["t1", "t2", "t3", "t4"],
                    "kind": "cladding",
                    "catalog_id": "arch_roofing_waterproof",
                    "variant_id": "ROOF-SEAM-PPGL",
                    "thickness_mm": 120.0,
                    "dead_load_kn_m2": 0.8,
                    "live_load_kn_m2": 1.5,
                }
            ],
            "subsystems": {
                "auto_foundations": True,
                "auto_grade_tie_beams": True,
                "auto_connections": True,
                "auto_rebar_cages": True,
            },
        }
    )
