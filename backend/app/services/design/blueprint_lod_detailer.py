"""Post-FEA Deterministic UCL LOD 300-400 Subsystem & Architectural Detailing Engine.

Runs strictly AFTER structural FEA and member auto-sizing converge (`include_subsystems=True`
and `blueprint.detailing.enabled=True`), synthesizing real Universal Component Library (UCL)
parts across all 5 engineering tiers using actual compiled member depths, footing dimensions,
soffit elevations, and bounding envelopes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from app.domain.universal_blueprint import (
    BlueprintDetailingSpec,
    UniversalStructureBlueprint,
)
from app.services.design.arch_catalog import build_arch_component
from app.services.design.bim_coordination import (
    _SpatialProxy,
    _build_spatial_proxy,
    _obb_obb_metrics,
    _rot_matrix_xyz,
    _segment_obb_metrics,
    _segment_segment_closest,
)
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.hardware_catalog import build_hardware_component
from app.services.design.layer_taxonomy import TIER_LABELS
from app.services.design.mep_catalog import build_mep_component
from app.services.design.structural_catalog import build_structural_component


@dataclass
class _PadInfo:
    comp_id: str
    support_node_id: str
    wx: float
    wy: float
    bottom_z: float
    top_z: float
    width_m: float
    length_m: float
    depth_m: float
    priority: int = 0


@dataclass
class _BaseplateInfo:
    comp_id: str
    support_node_id: str
    wx: float
    wy: float
    wz_pad_top: float
    bp_w: float
    bp_h: float
    is_fixed: bool


@dataclass
class _SteelMemberInfo:
    comp_id: str
    role: str
    start_pt: tuple[float, float, float]
    end_pt: tuple[float, float, float]
    mid_pt: tuple[float, float, float]
    length_m: float
    dz: float
    depth_m: float
    rot_deg: tuple[float, float, float]
    node_i: int | None
    node_j: int | None


@dataclass
class _SlabInfo:
    comp_id: str
    name: str
    min_x: float
    max_x: float
    min_y: float
    max_y: float
    bottom_z: float
    top_z: float


@dataclass
class _StructureContext:
    assembly_id: str
    ground_z: float
    existing_ids: set[str]
    all_proxies: list[_SpatialProxy]
    str_det_proxies: list[_SpatialProxy]
    mep_blockers: list[_SpatialProxy]
    pads: list[_PadInfo]
    baseplates: list[_BaseplateInfo]
    steel_members: list[_SteelMemberInfo]
    mero_points: list[tuple[float, float, float]]
    moment_endplates: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]
    ground_slabs: list[_SlabInfo]
    upper_slabs: list[_SlabInfo]
    frame_bounds: tuple[float, float, float, float, float, float]  # min_x, max_x, min_y, max_y, min_z, max_z
    footing_bounds: tuple[float, float, float, float]  # min_x, max_x, min_y, max_y
    ground_slab_top_z: float
    eave_soffit_z: float
    max_roof_member_top_z: float
    primary_columns_xy: list[tuple[float, float, float]] = field(default_factory=list)
    structure_typology: str = "building"
    has_envelope_shells: bool = False
    footprint_hull_xy: list[tuple[float, float]] = field(default_factory=list)
    entrance_anchor_xy: tuple[float, float, float, float] | None = None
    support_forces: dict[str, dict[str, float]] = field(default_factory=dict)


def _convex_hull_2d(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Monotone-chain 2D convex hull in CCW order."""
    uniq = sorted({(round(float(x), 4), round(float(y), 4)) for x, y in pts})
    if len(uniq) <= 2:
        return uniq

    def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in uniq:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(uniq):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _detect_structure_typology(blueprint: UniversalStructureBlueprint, components: list[dict[str, Any]]) -> str:
    """Classify blueprint typology so bridges/towers/dams never receive indoor office doors, ceiling tiles, or VAVs."""
    text = " ".join(
        [
            str(blueprint.title or ""),
            str(blueprint.concept_summary or ""),
            str(blueprint.structural_system or ""),
        ]
    ).lower()
    member_cids = {str(m.catalog_id or "").lower() for m in blueprint.members}
    has_cables = any(m.role == "cable" for m in blueprint.members)
    if (
        any(cid.startswith("tr.bridge.") for cid in member_cids)
        or any(
            kw in text
            for kw in (
                "cable-stayed",
                "cable stayed",
                "suspension bridge",
                "box girder bridge",
                "box-girder bridge",
                "arch bridge",
                "truss bridge",
                "viaduct",
                "flyover",
                "overpass",
                "footbridge",
                "pylon bridge",
                "highway bridge",
            )
        )
        or ("bridge" in text and "skybridge" not in text and (has_cables or "pylon" in text or "girder" in text or "span" in text))
    ):
        return "bridge"
    if any(kw in text for kw in ("transmission tower", "telecom tower", "lattice mast", "wind turbine", "chimney", "flare stack")):
        return "tower"
    if any(kw in text for kw in ("gravity dam", "arch dam", "spillway", "weir", "barrage", "jetty", "quay wall", "breakwater", "dolphin")):
        return "hydraulic_marine"
    return "building"


def _select_anchor_bolt_cluster(
    t_u_kn: float,
    v_u_kn: float,
    *,
    has_fea_forces: bool,
    is_fixed_bp: bool,
) -> tuple[str, int, dict[str, Any]]:
    """Size cast-in anchor bolts from solved FEA uplift T and base shear V per IS 800:2007 Cl. 10.3."""
    if not has_fea_forces:
        default_n = 6 if is_fixed_bp else 4
        return (
            "M24x450-J",
            default_n,
            {
                "T_kN": 0.0,
                "V_kN": 0.0,
                "n_bolts": default_n,
                "diameter_mm": 24,
                "variant_id": "M24x450-J",
                "utilization": 0.0,
                "code": "IS 800:2007 Cl. 10.3",
                "source": "ASSUMED",
            },
        )
    gamma_mb = 1.25
    # (variant_id, d_mm, fub_mpa, anb_mm2, counts_to_try)
    options = [
        ("M20x400-L", 20, 517.0, 245.0, (4,)),
        ("M24x450-J", 24, 517.0, 353.0, (4, 6)),
        ("M30x600-PLATE", 30, 860.0, 561.0, (6, 8)),
    ]
    t_abs = max(0.0, float(t_u_kn))
    v_abs = max(0.0, float(v_u_kn))
    min_bolts = 6 if is_fixed_bp else 4
    chosen_vid = "M30x600-PLATE"
    chosen_d = 30
    chosen_n = 8
    chosen_util = 0.0
    for vid, d_mm, fub, anb, counts in options:
        t_db_kn = (0.9 * fub * anb) / (gamma_mb * 1000.0)
        v_db_kn = (fub * anb) / (math.sqrt(3.0) * gamma_mb * 1000.0)
        for n_b in counts:
            if n_b < min_bolts:
                continue
            u_comb = (v_abs / max(1e-3, n_b * v_db_kn)) ** 2 + (t_abs / max(1e-3, n_b * t_db_kn)) ** 2
            chosen_vid, chosen_d, chosen_n, chosen_util = vid, d_mm, n_b, round(u_comb, 4)
            if u_comb <= 1.0:
                return (
                    chosen_vid,
                    chosen_n,
                    {
                        "T_kN": round(t_abs, 2),
                        "V_kN": round(v_abs, 2),
                        "n_bolts": chosen_n,
                        "diameter_mm": chosen_d,
                        "variant_id": chosen_vid,
                        "utilization": chosen_util,
                        "code": "IS 800:2007 Cl. 10.3",
                        "source": "FEA_REACTIONS",
                    },
                )
    return (
        chosen_vid,
        chosen_n,
        {
            "T_kN": round(t_abs, 2),
            "V_kN": round(v_abs, 2),
            "n_bolts": chosen_n,
            "diameter_mm": chosen_d,
            "variant_id": chosen_vid,
            "utilization": chosen_util,
            "code": "IS 800:2007 Cl. 10.3",
            "source": "FEA_REACTIONS",
        },
    )


def _v_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _rot_local_offset(rot_deg: tuple[float, float, float], local_xyz: tuple[float, float, float]) -> tuple[float, float, float]:
    u0, u1, u2 = _rot_matrix_xyz(rot_deg[0], rot_deg[1], rot_deg[2])
    return (
        u0[0] * local_xyz[0] + u1[0] * local_xyz[1] + u2[0] * local_xyz[2],
        u0[1] * local_xyz[0] + u1[1] * local_xyz[1] + u2[1] * local_xyz[2],
        u0[2] * local_xyz[0] + u1[2] * local_xyz[1] + u2[2] * local_xyz[2],
    )


def _rotation_deg_from_vec(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    dx, dy, dz = vec
    ln = math.sqrt(dx * dx + dy * dy + dz * dz)
    if ln < 1e-6:
        return (0.0, 0.0, 0.0)
    ez = (dx / ln, dy / ln, dz / ln)
    if abs(ez[2]) > 0.99:
        ex = (1.0, 0.0, 0.0)
    else:
        ex_raw = (-ez[1], ez[0], 0.0)
        en = math.sqrt(ex_raw[0] ** 2 + ex_raw[1] ** 2) or 1.0
        ex = (ex_raw[0] / en, ex_raw[1] / en, 0.0)
    ey = (
        ez[1] * ex[2] - ez[2] * ex[1],
        ez[2] * ex[0] - ez[0] * ex[2],
        ez[0] * ex[1] - ez[1] * ex[0],
    )
    pitch = math.asin(max(-1.0, min(1.0, -ex[2])))
    if math.cos(pitch) > 1e-6:
        roll = math.atan2(ey[2], ez[2])
        yaw = math.atan2(ex[1], ex[0])
    else:
        roll = 0.0
        yaw = math.atan2(-ey[0], ey[1])
    return (round(math.degrees(roll), 2), round(math.degrees(pitch), 2), round(math.degrees(yaw), 2))


def _aabb_gap_m(a: _SpatialProxy, b: _SpatialProxy) -> float:
    gx = max(0.0, max(a.aabb_min[0] - b.aabb_max[0], b.aabb_min[0] - a.aabb_max[0]))
    gy = max(0.0, max(a.aabb_min[1] - b.aabb_max[1], b.aabb_min[1] - a.aabb_max[1]))
    gz = max(0.0, max(a.aabb_min[2] - b.aabb_max[2], b.aabb_min[2] - a.aabb_max[2]))
    return math.sqrt(gx * gx + gy * gy + gz * gz)


def _exact_proxy_gap_m(a: _SpatialProxy, b: _SpatialProxy) -> float:
    if a.shape == "segment" and b.shape == "segment":
        dist, _ = _segment_segment_closest(a.seg_start, a.seg_end, b.seg_start, b.seg_end)
        return dist - (a.radius_m + b.radius_m)
    if a.shape == "segment" and b.shape == "obb":
        pen, _ = _segment_obb_metrics(a, b)
        return -pen
    if a.shape == "obb" and b.shape == "segment":
        pen, _ = _segment_obb_metrics(b, a)
        return -pen
    pen, _ = _obb_obb_metrics(a, b)
    return -pen


def _register_proxy(ctx: _StructureContext, comp: dict[str, Any]) -> None:
    p = _build_spatial_proxy(comp, len(ctx.all_proxies))
    if p is None:
        return
    ctx.all_proxies.append(p)
    if p.discipline in ("STR", "DET"):
        ctx.str_det_proxies.append(p)
    if p.discipline in ("STR", "DET", "ARCH", "MEP"):
        ctx.mep_blockers.append(p)


def _has_clearance(
    comp: dict[str, Any],
    blockers: list[_SpatialProxy],
    min_gap_m: float,
    *,
    ignore_ids: set[str] | None = None,
) -> bool:
    cand = _build_spatial_proxy(comp, 0)
    if cand is None:
        return False
    broad = min_gap_m + 0.04
    for b in blockers:
        if ignore_ids and b.comp_id in ignore_ids:
            continue
        if _aabb_gap_m(cand, b) > broad:
            continue
        if _exact_proxy_gap_m(cand, b) < min_gap_m:
            return False
    return True


def _normalize_detailed_component(
    comp: dict[str, Any],
    *,
    tier: str,
    layer: str,
    category: str,
    discipline: str,
    quantity_included: bool | None = None,
    installation_stage: str | None = None,
    grounded_support: bool = False,
    non_structural_accessory: bool = False,
) -> dict[str, Any]:
    comp["discipline"] = discipline
    meta = comp.setdefault("metadata", {})
    meta["discipline"] = discipline
    if non_structural_accessory:
        meta["non_structural_accessory"] = True
    if grounded_support:
        meta["grounded_support"] = True

    tier_label = TIER_LABELS.get(tier, TIER_LABELS["outer_envelope_finishes"])
    comp["structural_tier"] = tier
    comp["layer"] = layer
    comp["category"] = category
    comp["layer_group"] = tier_label
    comp["visible"] = True
    comp.setdefault("locked", False)

    univ = comp.setdefault("universal", {})
    vis = univ.setdefault("visualization", {})
    vis["xray_layer"] = {
        "structural_tier": tier,
        "layer_group": tier_label,
    }
    if installation_stage:
        univ.setdefault("construction", {})["installation_stage"] = installation_stage

    if quantity_included is not None:
        flag = bool(quantity_included)
        comp["quantity_included"] = flag
        comp["quantity"] = {"included": flag}
        meta["quantity_included"] = flag
        univ.setdefault("quantities", {})["included"] = flag
    elif isinstance(comp.get("quantity"), dict):
        comp.setdefault("quantity_included", bool(comp["quantity"].get("included", True)))
    else:
        u_inc = bool((univ.get("quantities") or {}).get("included", True))
        comp["quantity_included"] = u_inc
        comp["quantity"] = {"included": u_inc}

    mat = comp.get("material") if isinstance(comp.get("material"), dict) else {}
    mat.pop("color_hex", None)
    if not isinstance(mat.get("color"), str) or not str(mat.get("color")).startswith("#"):
        app_col = (vis.get("appearance") or {}).get("color")
        mat["color"] = str(app_col) if isinstance(app_col, str) and app_col.startswith("#") else "#94A3B8"
    if not mat.get("family"):
        mat["family"] = str(comp.get("material_family") or (univ.get("material") or {}).get("family") or "steel")
    comp["material"] = mat
    comp["material_family"] = str(comp.get("material_family") or mat["family"])

    return ensure_component_identity(comp, in_place=True)


def _extract_structural_context(
    blueprint: UniversalStructureBlueprint,
    components: list[dict[str, Any]],
    *,
    member_design_forces: dict[str, dict[str, float]] | None = None,
    foundation_specs: dict[str, dict[str, Any]] | None = None,
) -> _StructureContext:
    typology = _detect_structure_typology(blueprint, components)
    support_forces: dict[str, dict[str, float]] = {}
    if isinstance(member_design_forces, dict):
        for k, fdict in member_design_forces.items():
            if isinstance(k, str) and k.startswith("support:") and isinstance(fdict, dict):
                nid = k.split("support:", 1)[1]
                support_forces[nid] = {
                    "T_u_kn": float(fdict.get("T_u_kn") or 0.0),
                    "V_u_kn": float(fdict.get("V_u_kn") or 0.0),
                    "N_u_kn": float(fdict.get("N_u_kn") or 0.0),
                }
    if isinstance(foundation_specs, dict):
        for nid, fsp in foundation_specs.items():
            if isinstance(fsp, dict) and ("net_uplift_kn" in fsp or "max_shear_kn" in fsp):
                cur = support_forces.setdefault(str(nid), {"T_u_kn": 0.0, "V_u_kn": 0.0, "N_u_kn": 0.0})
                cur["T_u_kn"] = max(cur["T_u_kn"], float(fsp.get("net_uplift_kn") or 0.0))
                cur["V_u_kn"] = max(cur["V_u_kn"], float(fsp.get("max_shear_kn") or 0.0))
    asm = f"ubp_{abs(hash(blueprint.title)) % 100000:05d}"
    for c in components:
        u_con = ((c.get("universal") or {}).get("construction") or {}) if isinstance(c.get("universal"), dict) else {}
        cand_asm = u_con.get("assembly_id") or (c.get("metadata") or {}).get("assembly_id")
        if isinstance(cand_asm, str) and cand_asm.strip():
            asm = cand_asm.strip()
            break

    ground_z = float(blueprint.origin_m[2])
    grounded_zs = [float(n.xyz_m[2]) + ground_z for n in blueprint.nodes if n.restraint != "none"]
    if grounded_zs:
        ground_z = min(grounded_zs)

    existing_ids: set[str] = set()
    all_proxies: list[_SpatialProxy] = []
    str_det_proxies: list[_SpatialProxy] = []
    mep_blockers: list[_SpatialProxy] = []

    pads: list[_PadInfo] = []
    baseplates: list[_BaseplateInfo] = []
    steel_members: list[_SteelMemberInfo] = []
    mero_points: list[tuple[float, float, float]] = []
    moment_endplates: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]] = []
    ground_slabs: list[_SlabInfo] = []
    upper_slabs: list[_SlabInfo] = []
    primary_columns_xy: list[tuple[float, float, float]] = []

    frame_xs: list[float] = []
    frame_ys: list[float] = []
    frame_zs: list[float] = []
    foot_xs: list[float] = []
    foot_ys: list[float] = []
    horiz_beam_bottoms: list[float] = []
    roof_tops: list[float] = []
    hull_seed_xy: list[tuple[float, float]] = [
        (float(blueprint.origin_m[0] + n.xyz_m[0]), float(blueprint.origin_m[1] + n.xyz_m[1]))
        for n in blueprint.nodes
        if n.restraint != "none"
    ]
    envelope_shell_count = 0
    ground_glazing_pts: list[tuple[float, float]] = []

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        cid_str = str(comp.get("id") or "")
        if cid_str:
            existing_ids.add(cid_str)
        is_lod_comp = ":lod:" in cid_str

        proxy = _build_spatial_proxy(comp, idx)
        if proxy is not None:
            all_proxies.append(proxy)
            if proxy.discipline in ("STR", "DET"):
                str_det_proxies.append(proxy)
            if proxy.discipline in ("STR", "DET", "ARCH", "MEP"):
                mep_blockers.append(proxy)

        if is_lod_comp:
            continue

        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        ident = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
        u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
        u_mat = univ.get("material") if isinstance(univ.get("material"), dict) else {}
        u_con = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        cat_id = str(comp.get("catalog_id") or ident.get("catalog_id") or "")
        var_id = str(ident.get("variant") or meta.get("variant_id") or "")
        role = str(meta.get("blueprint_role") or u_con.get("assembly_role") or "")
        comp_cat_l = str(comp.get("category") or "").lower()
        comp_layer_l = str(comp.get("layer") or "").lower()
        pos = tuple(float(v) for v in ((comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0])[:3])
        rot = tuple(float(v) for v in ((comp.get("transform") or {}).get("rotation_deg") or [0.0, 0.0, 0.0])[:3])
        size = list((comp.get("geometry") or {}).get("size") or [0.5, 0.5, 0.5])

        if cat_id in ("geo.shallow.pad_footing", "geo.deep.caisson_cap"):
            w_m = float(size[0])
            l_m = float(size[1])
            d_m = float(size[2])
            supp_id = str(meta.get("support_node_id") or cid_str)
            prio = 0 if any(k in supp_id.lower() for k in ("pier", "paw", "col", "b")) else 1
            pads.append(
                _PadInfo(
                    comp_id=cid_str,
                    support_node_id=supp_id,
                    wx=pos[0],
                    wy=pos[1],
                    bottom_z=round(pos[2] - 0.5 * d_m, 4),
                    top_z=round(pos[2] + 0.5 * d_m, 4),
                    width_m=w_m,
                    length_m=l_m,
                    depth_m=d_m,
                    priority=prio,
                )
            )
            foot_xs.extend([pos[0] - 0.5 * w_m, pos[0] + 0.5 * w_m])
            foot_ys.extend([pos[1] - 0.5 * l_m, pos[1] + 0.5 * l_m])
        elif (
            cat_id == "str_conn_baseplate"
            and comp_cat_l != "grout_pad"
            and comp_layer_l != "grout_pad"
            and role != "grout_pad"
        ):
            supp_id = str(meta.get("support_node_id") or cid_str.split("_bp_")[-1])
            is_fixed = "600X600" in var_id.upper()
            bp_w = float(u_geom.get("width_mm") or (600.0 if is_fixed else 450.0)) / 1000.0
            bp_h = float(u_geom.get("height_mm") or (600.0 if is_fixed else 450.0)) / 1000.0
            baseplates.append(
                _BaseplateInfo(
                    comp_id=cid_str,
                    support_node_id=supp_id,
                    wx=pos[0],
                    wy=pos[1],
                    wz_pad_top=round(pos[2] - 0.015, 4),
                    bp_w=bp_w,
                    bp_h=bp_h,
                    is_fixed=is_fixed,
                )
            )
        elif var_id == "MERO-BALL-180" or u_geom.get("profile") == "mero_node":
            mero_points.append(pos)
        elif cat_id == "str_conn_moment_endplate":
            moment_endplates.append((cid_str, pos, rot))

        # Frame steel members
        mat_fam = str(comp.get("material_family") or u_mat.get("family") or "").lower()
        if mat_fam == "steel" and u_geom.get("start_pt_m") and u_geom.get("end_pt_m"):
            p0 = tuple(float(v) for v in u_geom["start_pt_m"][:3])
            p1 = tuple(float(v) for v in u_geom["end_pt_m"][:3])
            seg_len = _v_dist(p0, p1)
            depth_m = max(0.12, float(u_geom.get("height_mm") or u_geom.get("outer_diameter_mm") or 250.0) / 1000.0)
            dz = abs(p1[2] - p0[2])
            steel_members.append(
                _SteelMemberInfo(
                    comp_id=cid_str,
                    role=role or "beam",
                    start_pt=p0,
                    end_pt=p1,
                    mid_pt=((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5, (p0[2] + p1[2]) * 0.5),
                    length_m=seg_len,
                    dz=dz,
                    depth_m=depth_m,
                    rot_deg=rot,
                    node_i=u_geom.get("analytical_node_i"),
                    node_j=u_geom.get("analytical_node_j"),
                )
            )

        # Detect curved / lofted shell_grid envelope panels so Tier 5 does not drop floating flat bbox rectangles
        shell_grid = u_geom.get("shell_grid")
        if (
            isinstance(shell_grid, list)
            and len(shell_grid) >= 2
            and isinstance(shell_grid[0], list)
            and (
                cat_id in ("arch_curtain_wall", "arch_roofing_waterproof", "arch_cladding_louvers")
                or comp_cat_l in ("glazing", "glazing_curtain", "cladding", "roofing")
                or role in ("glazing_curtain", "cladding")
            )
        ):
            envelope_shell_count += 1
            comp["structural_tier"] = "outer_envelope_finishes"
            comp.setdefault("layer_group", TIER_LABELS["outer_envelope_finishes"])
            vis_sh = univ.setdefault("visualization", {})
            vis_sh.setdefault("xray_layer", {})["structural_tier"] = "outer_envelope_finishes"
            if cat_id == "arch_curtain_wall" or comp_cat_l in ("glazing", "glazing_curtain"):
                u_geom.setdefault("mullion_spacing_m", 1.4)
                u_geom.setdefault("transom_spacing_m", 1.2)
            min_shell_z = float("inf")
            shell_ground_xy: list[tuple[float, float]] = []
            for row in shell_grid:
                for pt in row:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 3:
                        px, py, pz = float(pt[0]), float(pt[1]), float(pt[2])
                        min_shell_z = min(min_shell_z, pz)
                        if pz <= ground_z + 1.2:
                            hull_seed_xy.append((px, py))
                            shell_ground_xy.append((px, py))
            if (cat_id == "arch_curtain_wall" or comp_cat_l in ("glazing", "glazing_curtain")) and min_shell_z <= ground_z + 0.65:
                ground_glazing_pts.extend(shell_ground_xy)

        # Slabs
        if (comp.get("category") or "").lower() in ("slab", "slabs") or role == "slab":
            if proxy is not None:
                s_info = _SlabInfo(
                    comp_id=cid_str,
                    name=str(comp.get("name") or cid_str),
                    min_x=proxy.aabb_min[0],
                    max_x=proxy.aabb_max[0],
                    min_y=proxy.aabb_min[1],
                    max_y=proxy.aabb_max[1],
                    bottom_z=proxy.aabb_min[2],
                    top_z=proxy.aabb_max[2],
                )
                if s_info.bottom_z <= ground_z + 0.5:
                    ground_slabs.append(s_info)
                else:
                    upper_slabs.append(s_info)

        # Track frame bounds from superstructure STR/ARCH proxies (excluding deep piles & tie beams underground)
        if proxy is not None and proxy.discipline in ("STR", "ARCH") and role not in ("tension_pile", "grade_tie_beam", "tie_beam"):
            if proxy.aabb_max[2] >= ground_z - 0.15 and proxy.role not in ("foundation", "cap"):
                frame_xs.extend([proxy.aabb_min[0], proxy.aabb_max[0]])
                frame_ys.extend([proxy.aabb_min[1], proxy.aabb_max[1]])
                frame_zs.extend([proxy.aabb_min[2], proxy.aabb_max[2]])
                if role == "column":
                    primary_columns_xy.append((pos[0], pos[1], proxy.aabb_max[2]))
                if role in ("beam", "cantilever", "chord") and proxy.aabb_min[2] > ground_z + 1.8:
                    if abs(proxy.seg_end[2] - proxy.seg_start[2]) < 0.35 or (proxy.aabb_max[2] - proxy.aabb_min[2]) < 0.85:
                        horiz_beam_bottoms.append(proxy.aabb_min[2])
                        roof_tops.append(proxy.aabb_max[2])

    if not frame_xs:
        frame_xs = [float(n.xyz_m[0]) for n in blueprint.nodes] or [-3.0, 3.0]
        frame_ys = [float(n.xyz_m[1]) for n in blueprint.nodes] or [-3.0, 3.0]
        frame_zs = [float(n.xyz_m[2]) for n in blueprint.nodes] or [0.0, 3.8]
    if not foot_xs:
        foot_xs = list(frame_xs)
        foot_ys = list(frame_ys)

    frame_bounds = (
        round(min(frame_xs), 4),
        round(max(frame_xs), 4),
        round(min(frame_ys), 4),
        round(max(frame_ys), 4),
        round(min(frame_zs), 4),
        round(max(frame_zs), 4),
    )
    footing_bounds = (
        round(min(foot_xs), 4),
        round(max(foot_xs), 4),
        round(min(foot_ys), 4),
        round(max(foot_ys), 4),
    )

    ground_slab_top_z = max((s.top_z for s in ground_slabs), default=ground_z + 0.08)
    if horiz_beam_bottoms:
        eave_soffit_z = min(z for z in horiz_beam_bottoms if z > ground_z + 2.0) if any(z > ground_z + 2.0 for z in horiz_beam_bottoms) else max(horiz_beam_bottoms)
    else:
        eave_soffit_z = max(ground_z + 3.0, frame_bounds[5] - 0.6)

    max_roof_member_top_z = max(roof_tops, default=frame_bounds[5])

    pads.sort(key=lambda p: (p.priority, p.wx, p.wy, p.comp_id))
    baseplates.sort(key=lambda b: (b.wx, b.wy, b.comp_id))
    steel_members.sort(key=lambda m: (-m.length_m, m.comp_id))

    footprint_hull_xy = _convex_hull_2d(hull_seed_xy)
    entrance_anchor_xy: tuple[float, float, float, float] | None = None
    if footprint_hull_xy:
        cx_h = sum(p[0] for p in footprint_hull_xy) / len(footprint_hull_xy)
        cy_h = sum(p[1] for p in footprint_hull_xy) / len(footprint_hull_xy)
        if ground_glazing_pts:
            # Snap entrance to the centroid of the primary front (-X) ground-touching glazing shell (e.g. Eye Atrium)
            min_gx = min(p[0] for p in ground_glazing_pts)
            front_glaz = [p for p in ground_glazing_pts if p[0] <= min_gx + 2.2]
            ex = sum(p[0] for p in front_glaz) / len(front_glaz)
            ey = sum(p[1] for p in front_glaz) / len(front_glaz)
        else:
            # Default front entrance at minimum-X hull vertex
            front_v = min(footprint_hull_xy, key=lambda p: (p[0], abs(p[1] - cy_h)))
            ex, ey = front_v
        vx, vy = ex - cx_h, ey - cy_h
        vmag = math.hypot(vx, vy)
        nx_e, ny_e = ((vx / vmag), (vy / vmag)) if vmag > 1e-4 else (-1.0, 0.0)
        # Project onto nearest hull segment so door sits cleanly on the footprint_hull boundary
        if len(footprint_hull_xy) >= 3:
            best_pt = (ex, ey)
            best_d = float("inf")
            for i_h in range(len(footprint_hull_xy)):
                a_h = footprint_hull_xy[i_h]
                b_h = footprint_hull_xy[(i_h + 1) % len(footprint_hull_xy)]
                dx_h, dy_h = b_h[0] - a_h[0], b_h[1] - a_h[1]
                l2_h = dx_h * dx_h + dy_h * dy_h
                t_h = 0.0 if l2_h < 1e-8 else max(0.0, min(1.0, ((ex - a_h[0]) * dx_h + (ey - a_h[1]) * dy_h) / l2_h))
                proj = (a_h[0] + t_h * dx_h, a_h[1] + t_h * dy_h)
                d_h = math.hypot(proj[0] - ex, proj[1] - ey)
                if d_h < best_d:
                    best_d = d_h
                    best_pt = proj
            ex, ey = best_pt
            vx, vy = ex - cx_h, ey - cy_h
            vmag = math.hypot(vx, vy)
            if vmag > 1e-4:
                nx_e, ny_e = vx / vmag, vy / vmag
        entrance_anchor_xy = (round(ex, 4), round(ey, 4), round(nx_e, 4), round(ny_e, 4))

    return _StructureContext(
        assembly_id=asm,
        ground_z=ground_z,
        existing_ids=existing_ids,
        all_proxies=all_proxies,
        str_det_proxies=str_det_proxies,
        mep_blockers=mep_blockers,
        pads=pads,
        baseplates=baseplates,
        steel_members=steel_members,
        mero_points=mero_points,
        moment_endplates=moment_endplates,
        ground_slabs=ground_slabs,
        upper_slabs=upper_slabs,
        frame_bounds=frame_bounds,
        footing_bounds=footing_bounds,
        ground_slab_top_z=ground_slab_top_z,
        eave_soffit_z=eave_soffit_z,
        max_roof_member_top_z=max_roof_member_top_z,
        primary_columns_xy=primary_columns_xy,
        structure_typology=typology,
        has_envelope_shells=(
            envelope_shell_count >= 4
            or any(
                a.kind in ("ribbed_arch_shell", "portal_atrium_ring", "space_frame_skylight")
                for a in blueprint.parametric_assemblies
            )
        ),
        footprint_hull_xy=footprint_hull_xy,
        entrance_anchor_xy=entrance_anchor_xy,
        support_forces=support_forces,
    )


def _next_id(ctx: _StructureContext, tier_tag: str, item_key: str, idx: int) -> str | None:
    cid = f"{ctx.assembly_id}:lod:{tier_tag}:{item_key}:{idx}"
    if cid in ctx.existing_ids:
        return None
    ctx.existing_ids.add(cid)
    return cid


def _build_tier1_subsurface(
    ctx: _StructureContext,
    spec: BlueprintDetailingSpec,
    remaining_budget: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not spec.subsurface_detail or remaining_budget <= 0:
        return [], []
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    lod = spec.lod_level

    # Cap per-pad subsurface items on dense multi-assembly foundations so downstream tiers fit within hidden_cap
    pad_cap = min(len(ctx.pads), max(4, min(14, spec.max_detailing_components // 12)))
    bp_cap = min(len(ctx.baseplates), max(4, min(14, spec.max_detailing_components // 12)))

    # 1. Blinding PCC M15 beds beneath pads/pile caps (LOD300/350/400)
    for idx, pad in enumerate(ctx.pads[:pad_cap], start=1):
        if len(out) >= remaining_budget:
            break
        cid = _next_id(ctx, "t1", "blinding", idx)
        if cid is None:
            continue
        bw = round(pad.width_m + 0.20, 3)
        bl = round(pad.length_m + 0.20, 3)
        thk = 0.075
        comp = build_geotech_component(
            "geo.earthwork.excavation_fill",
            component_id=cid,
            variant_id="BLINDING-PCC",
            name_override=f"PCC M15 Blinding @ {pad.support_node_id}",
            position_m=(pad.wx, pad.wy, round(pad.bottom_z - 0.5 * thk, 4)),
            custom_dimensions={
                "width_mm": round(bw * 1000.0, 1),
                "height_mm": round(bl * 1000.0, 1),
                "thickness_mm": round(thk * 1000.0, 1),
            },
            custom_material={
                "material_id": "concrete-m15-pcc",
                "family": "concrete",
                "grade": "M15 PCC",
                "standard": "IS 456 / BS 8004",
                "density_kg_m3": 2400.0,
                "finish": "Lean PCC blinding bed",
            },
            host_component_id=pad.comp_id,
            assembly_id=ctx.assembly_id,
            assembly_role="blinding",
            layer_override="blinding",
            color_override="#A3A8AE",
            included_override=True,
        )
        comp["geometry"] = {"kind": "box", "size": [bw, bl, thk]}
        _normalize_detailed_component(
            comp,
            tier="subsurface_foundation",
            layer="blinding",
            category="blinding",
            discipline="GEO",
            quantity_included=True,
            installation_stage="earthworks",
        )
        out.append(comp)
        _register_proxy(ctx, comp)

    # 2. Excavation & Backfill pits per pad/pile cap
    for idx, pad in enumerate(ctx.pads[:pad_cap], start=1):
        if len(out) >= remaining_budget:
            break
        ex_w = round(pad.width_m + 0.60, 3)
        ex_l = round(pad.length_m + 0.60, 3)
        blinding_bottom = pad.bottom_z - 0.075
        depth = round(max(0.35, ctx.ground_z - blinding_bottom), 3)
        cut_vol = round(ex_w * ex_l * depth, 4)

        cid_ex = _next_id(ctx, "t1", "excavation", idx)
        if cid_ex is not None:
            comp_ex = build_geotech_component(
                "geo.earthwork.excavation_fill",
                component_id=cid_ex,
                variant_id="EXCAV-PIT-3x3",
                name_override=f"Foundation Excavation Pit @ {pad.support_node_id}",
                position_m=(pad.wx, pad.wy, round(blinding_bottom + 0.5 * depth, 4)),
                custom_dimensions={
                    "width_mm": round(ex_w * 1000.0, 1),
                    "height_mm": round(ex_l * 1000.0, 1),
                    "thickness_mm": round(depth * 1000.0, 1),
                },
                embedment_m=depth,
                cut_volume_m3=cut_vol,
                host_component_id=pad.comp_id,
                assembly_id=ctx.assembly_id,
                assembly_role="excavation",
                layer_override="excavation",
                included_override=True,
            )
            comp_ex["geometry"] = {"kind": "box", "size": [ex_w, ex_l, depth]}
            _normalize_detailed_component(
                comp_ex,
                tier="subsurface_foundation",
                layer="excavation",
                category="excavation",
                discipline="GEO",
                quantity_included=True,
                installation_stage="earthworks",
            )
            out.append(comp_ex)
            _register_proxy(ctx, comp_ex)

        if lod in ("LOD350", "LOD400") and len(out) < remaining_budget and idx <= min(pad_cap, 10):
            cid_bf = _next_id(ctx, "t1", "backfill", idx)
            if cid_bf is not None:
                pad_vol = pad.width_m * pad.length_m * pad.depth_m
                blind_vol = (pad.width_m + 0.20) * (pad.length_m + 0.20) * 0.075
                fill_vol = round(max(0.05, cut_vol - pad_vol - blind_vol), 4)
                bf_h = round(max(0.20, depth * 0.60), 3)
                comp_bf = build_geotech_component(
                    "geo.earthwork.excavation_fill",
                    component_id=cid_bf,
                    variant_id="BACKFILL-3x3",
                    name_override=f"Compacted Pit Backfill @ {pad.support_node_id}",
                    position_m=(pad.wx, pad.wy, round(ctx.ground_z - 0.5 * bf_h, 4)),
                    custom_dimensions={
                        "width_mm": round(ex_w * 1000.0, 1),
                        "height_mm": round(ex_l * 1000.0, 1),
                        "thickness_mm": round(bf_h * 1000.0, 1),
                    },
                    fill_volume_m3=fill_vol,
                    host_component_id=pad.comp_id,
                    assembly_id=ctx.assembly_id,
                    assembly_role="backfill",
                    layer_override="backfill",
                    color_override="#968264",
                    included_override=True,
                )
                comp_bf["geometry"] = {"kind": "box", "size": [ex_w, ex_l, bf_h]}
                _normalize_detailed_component(
                    comp_bf,
                    tier="subsurface_foundation",
                    layer="backfill",
                    category="backfill",
                    discipline="GEO",
                    quantity_included=True,
                    installation_stage="earthworks",
                )
                out.append(comp_bf)
                _register_proxy(ctx, comp_bf)

    # 3. Non-shrink grout pads beneath grounded steel baseplates (LOD300/350/400)
    for idx, bp in enumerate(ctx.baseplates[:bp_cap], start=1):
        if len(out) >= remaining_budget:
            break
        cid = _next_id(ctx, "t1", "grout_pad", idx)
        if cid is None:
            continue
        gw = round((0.66 if bp.is_fixed else 0.51), 3)
        gh = gw
        thk = 0.025
        comp = build_structural_component(
            catalog_id="str_conn_baseplate",
            component_id=cid,
            variant_id="GROUT-BED-NS40",
            name=f"Non-Shrink Cementitious Grout @ {bp.support_node_id}",
            layer="grout_pad",
            category="grout_pad",
            position_m=(bp.wx, bp.wy, round(bp.wz_pad_top + 0.0025, 4)),
            dimension_overrides_mm={
                "width_mm": round(gw * 1000.0, 1),
                "height_mm": round(gh * 1000.0, 1),
                "thickness_mm": 25.0,
            },
            host_component_id=bp.comp_id,
            assembly_id=ctx.assembly_id,
            assembly_role="grout_pad",
            installation_stage="substructure_foundations",
        )
        comp["geometry"] = {"kind": "box", "size": [gw, gh, thk]}
        comp["material"] = {
            "name": "Non-Shrink Cementitious Grout",
            "family": "concrete",
            "color": "#9CA3AF",
            "roughness": 0.90,
            "metalness": 0.0,
        }
        comp["material_family"] = "concrete"
        comp["universal"]["material"]["family"] = "concrete"
        comp["universal"]["material"]["grade"] = "M50 Non-Shrink Grout"
        u_bim = comp["universal"].setdefault("bim", {})
        u_bim["ifc_entity"] = "IfcDiscreteAccessory"
        u_bim["ifc_predefined_type"] = "SHIM"
        u_bim.setdefault("properties", {}).update(
            {
                "ifc_entity": "IFCDISCRETEACCESSORY",
                "ifc_predefined_type": "SHIM",
            }
        )
        comp.setdefault("metadata", {})["ifc_entity"] = "IFCDISCRETEACCESSORY"
        comp["metadata"]["ifc_predefined_type"] = "SHIM"
        _normalize_detailed_component(
            comp,
            tier="subsurface_foundation",
            layer="grout_pad",
            category="grout_pad",
            discipline="DET",
            quantity_included=False,
            installation_stage="substructure_foundations",
        )
        out.append(comp)
        _register_proxy(ctx, comp)

    # 4. Stormwater catch basin / manhole outside perimeter (LOD350: 1, LOD400: 2)
    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        fx0, fx1, fy0, fy1 = ctx.footing_bounds
        bx0, bx1, by0, by1, _, _ = ctx.frame_bounds
        outer_x_hi = max(fx1, bx1) + 2.8
        outer_x_lo = min(fx0, bx0) - 2.8
        outer_y_lo = min(fy0, by0) - 2.8
        outer_y_hi = max(fy1, by1) + 2.8
        cb_candidates = [
            (outer_x_hi, outer_y_lo),
            (outer_x_lo, outer_y_hi),
            (outer_x_hi, outer_y_hi),
            (outer_x_lo, outer_y_lo),
            (outer_x_hi + 2.0, outer_y_lo - 2.0),
        ]
        cb_target = 2 if lod == "LOD400" else 1
        cb_placed = 0
        for cx, cy in cb_candidates:
            if cb_placed >= cb_target or len(out) >= remaining_budget:
                break
            cid = _next_id(ctx, "t1", "catch_basin", cb_placed + 1)
            if cid is None:
                continue
            comp = build_arch_component(
                catalog_id="arch.site.catch_basin_manhole",
                component_id=cid,
                variant_id="CATCH-BASIN-900",
                name=f"Stormwater Catch Basin #{cb_placed + 1}",
                layer="manhole",
                category="manhole",
                position_m=(round(cx, 3), round(cy, 3), round(ctx.ground_z - 0.45, 4)),
                assembly_id=ctx.assembly_id,
                assembly_role="catch_basin_manhole",
                installation_stage="substructure_foundations",
            )
            comp["geometry"] = {"kind": "box", "size": [1.1, 1.1, 1.5]}
            _normalize_detailed_component(
                comp,
                tier="subsurface_foundation",
                layer="manhole",
                category="manhole",
                discipline="GEO",
                quantity_included=False,
                installation_stage="substructure_foundations",
                non_structural_accessory=True,
            )
            if _has_clearance(comp, ctx.all_proxies, 0.80):
                out.append(comp)
                _register_proxy(ctx, comp)
                cb_placed += 1
            else:
                ctx.existing_ids.discard(cid)
        if cb_placed == 0:
            skipped.append("catch_basin_1: perimeter clearance insufficient")

    return out, skipped


def _build_tier2_3_connections(
    ctx: _StructureContext,
    spec: BlueprintDetailingSpec,
    remaining_budget: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not spec.connection_detail or remaining_budget <= 0:
        return [], []
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    lod = spec.lod_level

    plate_anchors: list[tuple[str, tuple[float, float, float], tuple[float, float, float]]] = list(ctx.moment_endplates)

    # 5. Cast-in foundation anchor bolt clusters (LOD350/400) — IS 800 Cl. 10.3 physics-sized when FEA forces exist
    if lod in ("LOD350", "LOD400") and ctx.baseplates:
        anchor_cap = min(24 if spec.max_detailing_components <= 200 else 28, max(0, remaining_budget - len(out)))
        n_bps = len(ctx.baseplates)
        offsets_8 = [
            (-0.18, -0.18), (0.0, -0.18), (0.18, -0.18), (0.18, 0.0),
            (0.18, 0.18), (0.0, 0.18), (-0.18, 0.18), (-0.18, 0.0),
        ]
        offsets_6 = [(-0.18, -0.16), (0.0, -0.16), (0.18, -0.16), (0.18, 0.16), (0.0, 0.16), (-0.18, 0.16)]
        offsets_4 = [(-0.16, -0.16), (0.16, -0.16), (0.16, 0.16), (-0.16, 0.16)]
        offsets_2 = [(-0.16, -0.16), (0.16, 0.16)]
        bolt_idx = 0
        for bp in ctx.baseplates:
            s_forces = ctx.support_forces.get(bp.support_node_id)
            has_f = s_forces is not None
            b_vid, req_n, d_check = _select_anchor_bolt_cluster(
                (s_forces or {}).get("T_u_kn", 0.0),
                (s_forces or {}).get("V_u_kn", 0.0),
                has_fea_forces=has_f,
                is_fixed_bp=bp.is_fixed,
            )
            if n_bps > 8 and anchor_cap < n_bps * 4 and not has_f:
                offs = offsets_2
            elif req_n >= 8 and anchor_cap >= n_bps * 6:
                offs = offsets_8
            elif req_n >= 6 and anchor_cap >= n_bps * 4:
                offs = offsets_6
            elif anchor_cap >= n_bps * 4:
                offs = offsets_4
            else:
                offs = offsets_2
            embed_z = -0.26 if "M30" in b_vid else (-0.18 if "M20" in b_vid else -0.20)
            for dx, dy in offs:
                if bolt_idx >= anchor_cap or len(out) >= remaining_budget:
                    break
                bolt_idx += 1
                cid = _next_id(ctx, "t2", "anchor_bolt", bolt_idx)
                if cid is None:
                    continue
                comp = build_hardware_component(
                    "hw.bolt.anchor_cast_in",
                    component_id=cid,
                    variant_id=b_vid,
                    position_m=(round(bp.wx + dx, 4), round(bp.wy + dy, 4), round(bp.wz_pad_top + embed_z, 4)),
                    host_component_id=bp.comp_id,
                    assembly_id=ctx.assembly_id,
                    assembly_role="anchor_bolt",
                    name_override=f"Cast-In Anchor Bolt {b_vid.split('x')[0]} @ {bp.support_node_id}",
                )
                _normalize_detailed_component(
                    comp,
                    tier="internal_structural_detail",
                    layer="anchor_bolts",
                    category="anchor_bolts",
                    discipline="DET",
                    quantity_included=False,
                    installation_stage="foundation_embed",
                )
                comp.setdefault("metadata", {})["design_check"] = dict(d_check)
                comp["universal"]["geometry"]["thread_length_mm"] = 12.0
                out.append(comp)
                _register_proxy(ctx, comp)

    # 6. Gusset & stiffener plates at multi-member steel nodes (LOD300/350/400)
    node_adj: dict[int, list[_SteelMemberInfo]] = {}
    for sm in ctx.steel_members:
        if sm.node_i is not None:
            node_adj.setdefault(sm.node_i, []).append(sm)
        if sm.node_j is not None:
            node_adj.setdefault(sm.node_j, []).append(sm)

    gusset_cap = min(12 if spec.max_detailing_components <= 200 else 16, max(0, remaining_budget - len(out)))
    g_count = 0
    seen_gusset_keys: set[tuple[int, str]] = set()
    for nid, mems in sorted(node_adj.items()):
        if g_count >= gusset_cap or len(out) >= remaining_budget:
            break
        deg = len(mems)
        if deg < 2:
            continue
        preferred = [m for m in mems if m.role in ("brace", "arch_rib", "chord", "diagrid", "strut")]
        candidates = preferred or ([m for m in mems if m.role != "column"] if deg >= 2 else [])
        for sm in candidates:
            if g_count >= gusset_cap or len(out) >= remaining_budget:
                break
            if sm.length_m < 0.70 or (nid, sm.comp_id) in seen_gusset_keys:
                continue
            seen_gusset_keys.add((nid, sm.comp_id))
            # Pick node end
            p_node = sm.start_pt if sm.node_i == nid else sm.end_pt
            p_far = sm.end_pt if sm.node_i == nid else sm.start_pt
            vx, vy, vz = p_far[0] - p_node[0], p_far[1] - p_node[1], p_far[2] - p_node[2]
            vn = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
            ux, uy, uz = vx / vn, vy / vn, vz / vn
            offset_d = 0.24
            gx = p_node[0] + ux * offset_d
            gy = p_node[1] + uy * offset_d
            gz = p_node[2] + uz * offset_d
            # Ensure clear of MERO nodes (r = 0.09m)
            if any(_v_dist((gx, gy, gz), mp) < 0.19 for mp in ctx.mero_points):
                offset_d = 0.30
                gx = p_node[0] + ux * offset_d
                gy = p_node[1] + uy * offset_d
                gz = p_node[2] + uz * offset_d
            g_count += 1
            cid = _next_id(ctx, "t2", "gusset", g_count)
            if cid is None:
                break  # Already detailed on a prior pass; keep 1 gusset per node
            rot = _rotation_deg_from_vec((ux, uy, uz))
            comp = build_structural_component(
                catalog_id="str_conn_gusset_splice",
                component_id=cid,
                variant_id="GUSSET-380X320X12",
                name=f"Node Gusset Plate #{g_count}",
                layer="gussets",
                category="gussets",
                position_m=(round(gx, 4), round(gy, 4), round(gz, 4)),
                rotation_deg=rot,
                host_component_id=sm.comp_id,
                assembly_id=ctx.assembly_id,
                assembly_role="gusset_plate",
                installation_stage="erection_bolting",
            )
            _normalize_detailed_component(
                comp,
                tier="internal_structural_detail",
                layer="gussets",
                category="gussets",
                discipline="DET",
                quantity_included=True,
                installation_stage="erection_bolting",
            )
            out.append(comp)
            _register_proxy(ctx, comp)
            plate_anchors.append((cid, (gx, gy, gz), rot))
            break  # 1 gusset per multi-member node keeps density balanced

    # 7. Structural bolted splice plates (LOD350/400)
    if lod in ("LOD350", "LOD400"):
        splice_cap = min(8 if spec.max_detailing_components <= 200 else 12, max(0, remaining_budget - len(out)))
        long_beams = [
            sm for sm in ctx.steel_members
            if sm.role in ("beam", "cantilever", "chord") and sm.length_m >= 5.5
            and all(_v_dist(sm.mid_pt, mp) >= 0.30 for mp in ctx.mero_points)
        ]
        if len(long_beams) < 2:
            fallback_beams = [
                sm for sm in ctx.steel_members
                if sm.role in ("beam", "cantilever", "arch_rib") and 1.6 <= sm.length_m < 5.5
                and sm.mid_pt[2] > ctx.ground_z + 1.2
                and all(_v_dist(sm.mid_pt, mp) >= 0.30 for mp in ctx.mero_points)
            ]
            long_beams.extend(fallback_beams)
        s_count = 0
        for sm in long_beams:
            if s_count >= splice_cap or len(out) >= remaining_budget:
                break
            s_count += 1
            cid = _next_id(ctx, "t2", "splice_plate", s_count)
            if cid is None:
                continue
            # Offset to flange/web side so it sits flush at mid-span
            pos = (round(sm.mid_pt[0], 4), round(sm.mid_pt[1], 4), round(sm.mid_pt[2], 4))
            comp = build_hardware_component(
                "hw.plate.structural",
                component_id=cid,
                variant_id="300x300x16-2x2",
                position_m=pos,
                rotation_deg=sm.rot_deg,
                host_component_id=sm.comp_id,
                assembly_id=ctx.assembly_id,
                assembly_role="splice_plate",
                name_override=f"Bolted Splice Plate #{s_count}",
            )
            _normalize_detailed_component(
                comp,
                tier="internal_structural_detail",
                layer="gusset_plates",
                category="gusset_plates",
                discipline="DET",
                quantity_included=True,
                installation_stage="erection_bolting",
            )
            out.append(comp)
            _register_proxy(ctx, comp)
            plate_anchors.append((cid, pos, sm.rot_deg))

    # 8. HSFG hex bolt groups on gusset / splice / moment end-plates (LOD350/400)
    if lod in ("LOD350", "LOD400") and plate_anchors:
        hsfg_cap = min(24 if spec.max_detailing_components <= 200 else 40, max(0, remaining_budget - len(out)))
        per_plate = 4 if lod == "LOD400" else 2
        local_offs = [(-0.08, -0.08, 0.0), (0.08, 0.08, 0.0), (-0.08, 0.08, 0.0), (0.08, -0.08, 0.0)][:per_plate]
        h_count = 0
        for p_id, p_pos, p_rot in plate_anchors:
            for l_off in local_offs:
                if h_count >= hsfg_cap or len(out) >= remaining_budget:
                    break
                h_count += 1
                cid = _next_id(ctx, "t2", "hsfg_bolt", h_count)
                if cid is None:
                    continue
                w_off = _rot_local_offset(p_rot, l_off)
                b_pos = (round(p_pos[0] + w_off[0], 4), round(p_pos[1] + w_off[1], 4), round(p_pos[2] + w_off[2], 4))
                comp = build_hardware_component(
                    "hw.bolt.hsfg_hex",
                    component_id=cid,
                    variant_id="M20x70-10.9",
                    position_m=b_pos,
                    rotation_deg=p_rot,
                    host_component_id=p_id,
                    assembly_id=ctx.assembly_id,
                    assembly_role="hsfg_bolt",
                    name_override=f"HSFG Bolt M20x70 #{h_count}",
                )
                _normalize_detailed_component(
                    comp,
                    tier="internal_structural_detail",
                    layer="bolts_fasteners",
                    category="bolts",
                    discipline="DET",
                    quantity_included=False,
                    installation_stage="erection_bolting",
                )
                comp["universal"]["geometry"]["thread_length_mm"] = 10.0
                out.append(comp)
                _register_proxy(ctx, comp)

    # 9. Composite Nelson shear studs along horizontal steel beams (LOD350/400)
    if lod in ("LOD350", "LOD400"):
        stud_cap = min(18 if spec.max_detailing_components <= 200 else 36, max(0, remaining_budget - len(out)))
        horiz_beams = [
            sm for sm in ctx.steel_members
            if sm.role in ("beam", "cantilever") and sm.dz < 0.25 and sm.length_m >= 2.5
        ]
        n_per_beam = 6 if lod == "LOD400" else 3
        fracs = [0.18 + (0.64 * k / max(1, n_per_beam - 1)) for k in range(n_per_beam)]
        st_count = 0
        for sm in horiz_beams:
            if st_count >= stud_cap or len(out) >= remaining_budget:
                break
            z_top = sm.mid_pt[2] + 0.5 * sm.depth_m + 0.06
            for f in fracs:
                if st_count >= stud_cap or len(out) >= remaining_budget:
                    break
                st_count += 1
                cid = _next_id(ctx, "t3", "shear_stud", st_count)
                if cid is None:
                    continue
                sx = sm.start_pt[0] + f * (sm.end_pt[0] - sm.start_pt[0])
                sy = sm.start_pt[1] + f * (sm.end_pt[1] - sm.start_pt[1])
                comp = build_hardware_component(
                    "hw.stud.shear_nelson",
                    component_id=cid,
                    variant_id="19x125",
                    position_m=(round(sx, 4), round(sy, 4), round(z_top, 4)),
                    host_component_id=sm.comp_id,
                    assembly_id=ctx.assembly_id,
                    assembly_role="shear_stud",
                    name_override=f"Composite Shear Stud 19x125 #{st_count}",
                )
                _normalize_detailed_component(
                    comp,
                    tier="internal_structural_detail",
                    layer="shear_studs",
                    category="shear_studs",
                    discipline="DET",
                    quantity_included=False,
                    installation_stage="deck_composite_studs",
                )
                out.append(comp)
                _register_proxy(ctx, comp)

    return out, skipped


def _build_tier4_decks_interior(
    ctx: _StructureContext,
    spec: BlueprintDetailingSpec,
    remaining_budget: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not spec.interior_detail or remaining_budget <= 0:
        return [], []
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    lod = spec.lod_level

    bx0, bx1, by0, by1, _, _ = ctx.frame_bounds
    fx0, fx1, fy0, fy1 = ctx.footing_bounds
    span_x = max(1.0, bx1 - bx0)
    span_y = max(1.0, by1 - by0)
    cx_frame = 0.5 * (bx0 + bx1)
    cy_frame = 0.5 * (by0 + by1)
    outer_x_lo = min(bx0, fx0)
    outer_y_lo = min(by0, fy0)
    outer_y_hi = max(by1, fy1)

    # 10. RCC Core Stair / Mezzanine Flight or Entrance Plinth Stair (LOD300/350/400)
    stair_placed = False
    valid_upper = [s for s in ctx.upper_slabs if s.top_z - ctx.ground_slab_top_z > 1.8]
    if valid_upper and len(out) < remaining_budget:
        ms = min(valid_upper, key=lambda s: s.top_z)
        rise = ms.top_z - ctx.ground_slab_top_z
        run_m = round(min(3.4, max(2.2, rise * 1.05)), 3)
        stair_w = 1.05
        stair_thk = 0.175
        pitch_deg = round(math.degrees(math.atan2(rise, run_m)), 2)
        z_mid = round(ctx.ground_slab_top_z + 0.5 * rise, 4)

        # Try clear positions around the upper/mezzanine slab perimeter so flight never hits mezzanine columns/beams
        stair_candidates = [
            (0.5 * (ms.min_x + ms.max_x), ms.min_y - 0.75, 0.0, (pitch_deg, 0.0, 0.0)),
            (0.5 * (ms.min_x + ms.max_x), ms.max_y + 0.75, 0.0, (-pitch_deg, 0.0, 0.0)),
            (ms.min_x - 0.5 * run_m - 0.35, 0.5 * (ms.min_y + ms.max_y), 90.0, (pitch_deg, 0.0, 90.0)),
            (ms.max_x + 0.5 * run_m + 0.35, 0.5 * (ms.min_y + ms.max_y), -90.0, (pitch_deg, 0.0, -90.0)),
        ]
        for sx, sy, _, rot_s in stair_candidates:
            cid = _next_id(ctx, "t4", "stair", 1)
            if cid is None:
                break
            comp = build_structural_component(
                catalog_id="str_rcc_core_stair",
                component_id=cid,
                variant_id="RCC-STAIR-1200",
                name="Mezzanine RCC Stair Flight",
                layer="stairs",
                category="stairs",
                position_m=(round(sx, 3), round(sy, 3), z_mid),
                rotation_deg=rot_s,
                dimension_overrides_mm={
                    "width_mm": round(stair_w * 1000.0, 1),
                    "height_mm": round(run_m * 1000.0, 1),
                    "thickness_mm": round(stair_thk * 1000.0, 1),
                },
                assembly_id=ctx.assembly_id,
                assembly_role="stair_flight",
                installation_stage="superstructure_slabs",
            )
            _normalize_detailed_component(
                comp,
                tier="decks_slabs",
                layer="stairs",
                category="stairs",
                discipline="STR",
                quantity_included=True,
                installation_stage="superstructure_slabs",
                grounded_support=True,
            )
            if _has_clearance(comp, ctx.str_det_proxies, 0.06):
                out.append(comp)
                _register_proxy(ctx, comp)
                stair_placed = True
                break
            ctx.existing_ids.discard(cid)

    if not stair_placed and len(out) < remaining_budget:
        # Compact 3-step entrance plinth stair outside entrance bay
        plinth_cands = [
            (outer_x_lo - 1.1, cy_frame - 1.6),
            (outer_x_lo - 1.1, cy_frame + 1.6),
            (cx_frame - 1.6, outer_y_lo - 1.1),
            (outer_x_lo - 2.2, cy_frame),
        ]
        for sx, sy in plinth_cands:
            cid = _next_id(ctx, "t4", "stair", 1)
            if cid is None:
                break
            comp = build_structural_component(
                catalog_id="str_rcc_core_stair",
                component_id=cid,
                variant_id="RCC-STAIR-1200",
                name="Entrance Plinth RCC Stair",
                layer="stairs",
                category="stairs",
                position_m=(round(sx, 3), round(sy, 3), round(ctx.ground_z + 0.23, 4)),
                dimension_overrides_mm={
                    "width_mm": 1200.0,
                    "height_mm": 1050.0,
                    "thickness_mm": 450.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="entrance_stair",
                installation_stage="superstructure_slabs",
            )
            _normalize_detailed_component(
                comp,
                tier="decks_slabs",
                layer="stairs",
                category="stairs",
                discipline="STR",
                quantity_included=True,
                installation_stage="superstructure_slabs",
                grounded_support=True,
            )
            if _has_clearance(comp, ctx.str_det_proxies, 0.08):
                out.append(comp)
                _register_proxy(ctx, comp)
                stair_placed = True
                break
            ctx.existing_ids.discard(cid)
        if not stair_placed:
            skipped.append("str_rcc_core_stair: no clash-free bay or plinth slot found")

    # 11. Accessible 1:12 ADA Ramp + Glass/SS Guardrails (LOD350/400)
    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        if ctx.has_envelope_shells and ctx.entrance_anchor_xy is not None:
            ex_a, ey_a, nx_a, ny_a = ctx.entrance_anchor_xy
            tx_a, ty_a = -ny_a, nx_a
            ramp_cands = [
                (ex_a + nx_a * 2.4 + tx_a * 1.6, ey_a + ny_a * 2.4 + ty_a * 1.6),
                (ex_a + nx_a * 2.4 - tx_a * 1.6, ey_a + ny_a * 2.4 - ty_a * 1.6),
                (ex_a + nx_a * 3.1, ey_a + ny_a * 3.1),
            ]
        else:
            ramp_cands = [
                (outer_x_lo - 2.0, cy_frame + 1.8),
                (outer_x_lo - 2.4, cy_frame - 1.8),
                (outer_x_lo - 3.2, cy_frame),
                (cx_frame, outer_y_lo - 2.2),
            ]
        ramp_placed = False
        for rx, ry in ramp_cands:
            cid_r = _next_id(ctx, "t4", "ada_ramp", 1)
            if cid_r is None:
                break
            comp_r = build_arch_component(
                catalog_id="arch_railing_ada_ramp",
                component_id=cid_r,
                variant_id="RAMP-ADA-1TO12",
                name="Accessible 1:12 Entry ADA Ramp",
                layer="railings",
                category="railings",
                position_m=(round(rx, 3), round(ry, 3), round(ctx.ground_z + 0.18, 4)),
                dimension_overrides_mm={
                    "length_mm": 3200.0,
                    "width_mm": 1400.0,
                    "height_mm": 340.0,
                    "thickness_mm": 180.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="ada_ramp",
                installation_stage="envelope_and_fitout",
            )
            _normalize_detailed_component(
                comp_r,
                tier="decks_slabs",
                layer="railings",
                category="railings",
                discipline="ARCH",
                quantity_included=True,
                installation_stage="envelope_and_fitout",
            )
            if _has_clearance(comp_r, ctx.str_det_proxies, 0.08):
                out.append(comp_r)
                _register_proxy(ctx, comp_r)
                ramp_placed = True
                break
            ctx.existing_ids.discard(cid_r)
        if not ramp_placed:
            skipped.append("ada_ramp: no clash-free exterior approach slot")

        # Perimeter / Mezzanine Guardrails
        rail_cands: list[tuple[float, float, float, float, tuple[float, float, float]]] = []
        if valid_upper:
            ms = valid_upper[0]
            rz = round(ms.top_z + 0.62, 4)
            rx_span = max(1.4, min(3.4, (ms.max_x - ms.min_x) - 0.6))
            ry_span = max(1.4, min(3.0, (ms.max_y - ms.min_y) - 0.6))
            rail_cands.extend([
                (0.5 * (ms.min_x + ms.max_x), ms.min_y + 0.15, rz, rx_span, (0.0, 0.0, 0.0)),
                (0.5 * (ms.min_x + ms.max_x), ms.max_y - 0.15, rz, rx_span, (0.0, 0.0, 0.0)),
                (ms.min_x + 0.15, 0.5 * (ms.min_y + ms.max_y), rz, ry_span, (0.0, 0.0, 90.0)),
                (ms.max_x - 0.15, 0.5 * (ms.min_y + ms.max_y), rz, ry_span, (0.0, 0.0, 90.0)),
            ])
        else:
            rz = round(ctx.ground_z + 0.60, 4)
            rail_cands.extend([
                (outer_x_lo - 0.45, cy_frame - 1.6, rz, 2.2, (0.0, 0.0, 90.0)),
                (outer_x_lo - 0.45, cy_frame + 1.6, rz, 2.2, (0.0, 0.0, 90.0)),
            ])

        rail_limit = 3 if lod == "LOD400" else 2
        r_idx = 0
        for rlx, rly, rlz, r_len, r_rot in rail_cands:
            if r_idx >= rail_limit or len(out) >= remaining_budget:
                break
            cid_rl = _next_id(ctx, "t4", "guardrail", r_idx + 1)
            if cid_rl is None:
                continue
            comp_rl = build_arch_component(
                catalog_id="arch_railing_ada_ramp",
                component_id=cid_rl,
                variant_id="RAIL-GLASS-1100",
                name=f"Laminated Glass Guardrail #{r_idx + 1}",
                layer="railings",
                category="railings",
                position_m=(round(rlx, 3), round(rly, 3), rlz),
                rotation_deg=r_rot,
                dimension_overrides_mm={
                    "length_mm": round(r_len * 1000.0, 1),
                    "height_mm": 1100.0,
                    "thickness_mm": 50.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="guardrail",
                installation_stage="envelope_and_fitout",
            )
            _normalize_detailed_component(
                comp_rl,
                tier="decks_slabs",
                layer="railings",
                category="railings",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
            )
            upper_slab_ids = {s.comp_id for s in valid_upper}
            if _has_clearance(comp_rl, ctx.str_det_proxies, 0.06, ignore_ids=upper_slab_ids):
                out.append(comp_rl)
                _register_proxy(ctx, comp_rl)
                r_idx += 1
            else:
                ctx.existing_ids.discard(cid_rl)

    # 12. Vitrified Tile Floor Finish & Acoustic T-Grid Ceiling (LOD300 floor / LOD350+ floor+ceiling)
    if len(out) < remaining_budget:
        flr_w = round(max(1.2, min(4.2, span_x * 0.42)), 3)
        flr_l = round(max(1.2, min(3.6, span_y * 0.36)), 3)
        flr_z = round(ctx.ground_slab_top_z + 0.025, 4)
        flr_cands: list[tuple[float, float, float, float]] = [
            (cx_frame, cy_frame, flr_w, flr_l),
            (cx_frame - 0.22 * span_x, cy_frame, min(flr_w, 2.4), min(flr_l, 2.2)),
            (cx_frame + 0.22 * span_x, cy_frame, min(flr_w, 2.4), min(flr_l, 2.2)),
            (cx_frame, cy_frame - 0.18 * span_y, min(flr_w, 2.0), min(flr_l, 1.6)),
        ]
        if valid_upper:
            ms0 = valid_upper[0]
            mcx = 0.5 * (ms0.min_x + ms0.max_x)
            mcy = 0.5 * (ms0.min_y + ms0.max_y)
            mw = max(1.0, (ms0.max_x - ms0.min_x) - 0.7)
            ml = max(1.0, (ms0.max_y - ms0.min_y) - 0.7)
            flr_cands.insert(1, (mcx, mcy, min(mw, 2.2), min(ml, 1.6)))
            for s in valid_upper:
                scx = 0.5 * (s.min_x + s.max_x)
                scy = 0.5 * (s.min_y + s.max_y)
                flr_cands.append((scx, scy, min(2.0, max(1.0, (s.max_x - s.min_x) - 0.7)), min(1.5, max(0.9, (s.max_y - s.min_y) - 0.7))))
        flr_placed = False
        for fx, fy, fw, fl in flr_cands:
            cid_f = _next_id(ctx, "t4", "floor_finish", 1)
            if cid_f is None:
                break
            comp_f = build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=cid_f,
                variant_id="FLR-VITRIFIED-600",
                name="Vitrified Porcelain Floor Finish",
                layer="floor_finish",
                category="floor_finish",
                position_m=(round(fx, 3), round(fy, 3), flr_z),
                dimension_overrides_mm={
                    "width_mm": round(fw * 1000.0, 1),
                    "length_mm": round(fl * 1000.0, 1),
                    "height_mm": round(fl * 1000.0, 1),
                    "thickness_mm": 40.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="floor_finish",
                installation_stage="envelope_and_fitout",
            )
            comp_f["geometry"] = {"kind": "box", "size": [fw, fl, 0.04]}
            comp_f["material"]["family"] = "envelope"
            comp_f["material_family"] = "envelope"
            comp_f["universal"]["material"]["family"] = "envelope"
            _normalize_detailed_component(
                comp_f,
                tier="decks_slabs",
                layer="floor_finish",
                category="floor_finish",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
            )
            ground_slab_ids = {s.comp_id for s in ctx.ground_slabs}
            if _has_clearance(comp_f, ctx.str_det_proxies, 0.06, ignore_ids=ground_slab_ids):
                out.append(comp_f)
                _register_proxy(ctx, comp_f)
                flr_placed = True
                break
            ctx.existing_ids.discard(cid_f)
        if not flr_placed:
            skipped.append("floor_finish: no clear interior bay found")

    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        clg_w = round(max(1.2, min(3.8, span_x * 0.36)), 3)
        clg_l = round(max(1.2, min(3.2, span_y * 0.30)), 3)
        clg_z = round(ctx.eave_soffit_z - 0.24, 4)
        clg_cands: list[tuple[float, float, float, float, float]] = [
            (cx_frame, cy_frame, clg_w, clg_l, clg_z),
            (cx_frame, cy_frame, min(clg_w, 2.2), min(clg_l, 1.8), clg_z - 0.15),
            (cx_frame - 0.18 * span_x, cy_frame, min(clg_w, 2.0), min(clg_l, 1.6), clg_z),
        ]
        if valid_upper:
            for s in valid_upper:
                scx = 0.5 * (s.min_x + s.max_x)
                scy = 0.5 * (s.min_y + s.max_y)
                sw = min(2.0, max(1.0, (s.max_x - s.min_x) - 0.8))
                sl = min(1.5, max(0.9, (s.max_y - s.min_y) - 0.8))
                clg_cands.insert(0, (scx, scy, sw, sl, round(s.bottom_z - 0.48, 3)))
        clg_placed = False
        for gx, gy, gw, gl, gz in clg_cands:
            if gz <= ctx.ground_slab_top_z + 2.0:
                continue
            cid_c = _next_id(ctx, "t4", "ceiling_finish", 1)
            if cid_c is None:
                break
            comp_c = build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=cid_c,
                variant_id="CLG-TGRID-ACOUSTIC",
                name="Suspended Acoustic T-Grid Ceiling",
                layer="ceiling_finish",
                category="ceiling_finish",
                position_m=(round(gx, 3), round(gy, 3), round(gz, 4)),
                dimension_overrides_mm={
                    "width_mm": round(gw * 1000.0, 1),
                    "length_mm": round(gl * 1000.0, 1),
                    "height_mm": round(gl * 1000.0, 1),
                    "thickness_mm": 20.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="ceiling_finish",
                installation_stage="envelope_and_fitout",
            )
            comp_c["geometry"] = {"kind": "box", "size": [gw, gl, 0.02]}
            comp_c["material"]["family"] = "envelope"
            comp_c["material_family"] = "envelope"
            comp_c["universal"]["material"]["family"] = "envelope"
            _normalize_detailed_component(
                comp_c,
                tier="decks_slabs",
                layer="ceiling_finish",
                category="ceiling_finish",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
            )
            if _has_clearance(comp_c, ctx.str_det_proxies, 0.12):
                out.append(comp_c)
                _register_proxy(ctx, comp_c)
                clg_placed = True
                break
            ctx.existing_ids.discard(cid_c)
        if not clg_placed:
            skipped.append("ceiling_finish: insufficient clearance below soffit")

    return out, skipped


def _build_tier5_envelope(
    ctx: _StructureContext,
    spec: BlueprintDetailingSpec,
    remaining_budget: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not spec.envelope_detail or remaining_budget <= 0:
        return [], []
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    lod = spec.lod_level

    bx0, bx1, by0, by1, _, bz1 = ctx.frame_bounds
    fx0, fx1, fy0, fy1 = ctx.footing_bounds
    cx_frame = 0.5 * (bx0 + bx1)
    cy_frame = 0.5 * (by0 + by1)
    span_x = max(1.5, bx1 - bx0)
    span_y = max(1.5, by1 - by0)
    door_proxies: list[_SpatialProxy] = []

    # 14. Entrance Door Assembly (LOD300/350/400) — must have >= 0.08m clearance vs ALL STR/DET!
    door_z_bot = max(ctx.ground_slab_top_z + 0.08, ctx.ground_z + 0.22)
    door_h = min(2.10, max(1.85, ctx.eave_soffit_z - door_z_bot - 0.18))
    door_z = round(door_z_bot + 0.5 * door_h, 4)

    if ctx.has_envelope_shells and ctx.entrance_anchor_xy is not None:
        ex_d, ey_d, nx_d, ny_d = ctx.entrance_anchor_xy
        yaw_d = round(math.degrees(math.atan2(ny_d, nx_d)) + 90.0, 2)
        door_cands = [
            (ex_d + nx_d * 0.14, ey_d + ny_d * 0.14, (0.0, 0.0, yaw_d), 0.95),
            (ex_d + nx_d * 0.30, ey_d + ny_d * 0.30, (0.0, 0.0, yaw_d), 1.00),
            (ex_d - nx_d * 0.14, ey_d - ny_d * 0.14, (0.0, 0.0, yaw_d), 0.90),
            (ex_d + nx_d * 0.45, ey_d + ny_d * 0.45, (0.0, 0.0, yaw_d), 1.00),
        ]
    else:
        door_cands = [
            # Primary front entrance (-X facade) with slight outward vestibule offset options
            (bx0, cy_frame, (0.0, 0.0, 90.0), 0.90),
            (bx0 - 0.28, cy_frame, (0.0, 0.0, 90.0), 1.00),
            (bx0 + 0.25, cy_frame, (0.0, 0.0, 90.0), 0.90),
            (cx_frame, by0, (0.0, 0.0, 0.0), 1.00),
            (cx_frame, by0 - 0.28, (0.0, 0.0, 0.0), 1.00),
            (bx0 - 0.55, cy_frame, (0.0, 0.0, 90.0), 1.00),
        ]
    door_placed = False
    for dx, dy, drot, dw in door_cands:
        if len(out) >= remaining_budget:
            break
        cid_d = _next_id(ctx, "t5", "door", 1)
        if cid_d is None:
            break
        comp_d = build_arch_component(
            catalog_id="arch_door_assembly",
            component_id=cid_d,
            variant_id="DOOR-RES-1000X2100",
            name="Primary Entrance Door Assembly",
            layer="doors",
            category="doors",
            position_m=(round(dx, 3), round(dy, 3), door_z),
            rotation_deg=drot,
            opening_width_m=dw,
            opening_height_m=round(door_h, 3),
            dimension_overrides_mm={
                "width_mm": round(dw * 1000.0, 1),
                "length_mm": round(dw * 1000.0, 1),
                "height_mm": round(door_h * 1000.0, 1),
                "thickness_mm": 125.0,
            },
            assembly_id=ctx.assembly_id,
            assembly_role="entrance_door",
            installation_stage="envelope_and_fitout",
        )
        _normalize_detailed_component(
            comp_d,
            tier="outer_envelope_finishes",
            layer="doors",
            category="doors",
            discipline="ARCH",
            quantity_included=False,
            installation_stage="envelope_and_fitout",
        )
        if _has_clearance(comp_d, ctx.str_det_proxies, 0.08):
            out.append(comp_d)
            _register_proxy(ctx, comp_d)
            dp = _build_spatial_proxy(comp_d, 0)
            if dp is not None:
                door_proxies.append(dp)
            door_placed = True
            break
        ctx.existing_ids.discard(cid_d)

    if lod == "LOD400" and len(out) < remaining_budget and not ctx.has_envelope_shells:
        sec_cands = [
            (cx_frame, by1 + 0.28, (0.0, 0.0, 0.0), 1.10),
            (bx1 + 0.28, cy_frame, (0.0, 0.0, 90.0), 1.10),
            (cx_frame, by0 - 0.28, (0.0, 0.0, 0.0), 1.10),
        ]
        for dx, dy, drot, dw in sec_cands:
            cid_d2 = _next_id(ctx, "t5", "door", 2)
            if cid_d2 is None:
                break
            comp_d2 = build_arch_component(
                catalog_id="arch_door_assembly",
                component_id=cid_d2,
                variant_id="DOOR-FD120-PANIC",
                name="Secondary Fire-Rated Exit Door",
                layer="doors",
                category="doors",
                position_m=(round(dx, 3), round(dy, 3), door_z),
                rotation_deg=drot,
                opening_width_m=dw,
                opening_height_m=round(door_h, 3),
                dimension_overrides_mm={
                    "width_mm": round(dw * 1000.0, 1),
                    "length_mm": round(dw * 1000.0, 1),
                    "height_mm": round(door_h * 1000.0, 1),
                    "thickness_mm": 140.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="exit_door",
                installation_stage="envelope_and_fitout",
            )
            _normalize_detailed_component(
                comp_d2,
                tier="outer_envelope_finishes",
                layer="doors",
                category="doors",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
            )
            if _has_clearance(comp_d2, ctx.str_det_proxies + door_proxies, 0.08):
                out.append(comp_d2)
                _register_proxy(ctx, comp_d2)
                dp2 = _build_spatial_proxy(comp_d2, 0)
                if dp2 is not None:
                    door_proxies.append(dp2)
                break
            ctx.existing_ids.discard(cid_d2)

    if not door_placed:
        skipped.append("arch_door_assembly: no clash-free perimeter bay found")

    # 13. Curtain Wall Mullions & Glazed Envelope Bays (skipped when curved shell_grid panels already carry mullions)
    cw_z_bot = ctx.ground_slab_top_z + 0.25
    cw_h = round(min(2.6, max(1.6, ctx.eave_soffit_z - cw_z_bot - 0.22)), 3)
    cw_z = round(cw_z_bot + 0.5 * cw_h, 4)
    cw_cands = (
        []
        if ctx.has_envelope_shells
        else [
            (cx_frame, by0, (0.0, 0.0, 0.0), min(3.2, max(1.6, span_x * 0.35))),
            (cx_frame, by1, (0.0, 0.0, 0.0), min(3.2, max(1.6, span_x * 0.35))),
            (bx1, cy_frame, (0.0, 0.0, 90.0), min(2.8, max(1.6, span_y * 0.32))),
            (bx0, cy_frame - 0.28 * span_y, (0.0, 0.0, 90.0), min(2.0, max(1.2, span_y * 0.22))),
            (bx0, cy_frame + 0.28 * span_y, (0.0, 0.0, 90.0), min(2.0, max(1.2, span_y * 0.22))),
        ]
    )
    cw_limit = 4 if lod == "LOD400" else (3 if lod == "LOD350" else 2)
    cw_idx = 0
    for gx, gy, grot, gw in cw_cands:
        if cw_idx >= cw_limit or len(out) >= remaining_budget:
            break
        cid_cw = _next_id(ctx, "t5", "curtain_wall", cw_idx + 1)
        if cid_cw is None:
            continue
        comp_cw = build_arch_component(
            catalog_id="arch_curtain_wall",
            component_id=cid_cw,
            variant_id="CW-UNIT-1.5X3.6",
            name=f"Unitized Curtain Wall Bay #{cw_idx + 1}",
            layer="glazing",
            category="glazing",
            position_m=(round(gx, 3), round(gy, 3), cw_z),
            rotation_deg=grot,
            dimension_overrides_mm={
                "width_mm": round(gw * 1000.0, 1),
                "length_mm": round(gw * 1000.0, 1),
                "height_mm": round(cw_h * 1000.0, 1),
                "thickness_mm": 150.0,
            },
            assembly_id=ctx.assembly_id,
            assembly_role="curtain_wall",
            installation_stage="envelope_and_fitout",
        )
        comp_cw["material"] = {
            "name": "Architectural Structural Glazing",
            "family": "glazing",
            "color": "#8cc8e8",
            "opacity": 0.42,
            "roughness": 0.12,
            "metalness": 0.08,
        }
        comp_cw["material_family"] = "glazing"
        comp_cw["universal"]["visualization"]["appearance"] = {
            "color": "#8cc8e8",
            "opacity": 0.42,
            "roughness": 0.12,
            "metalness": 0.08,
            "finish": "double_glazed_curtain_wall",
        }
        _normalize_detailed_component(
            comp_cw,
            tier="outer_envelope_finishes",
            layer="glazing",
            category="glazing",
            discipline="ARCH",
            quantity_included=True,
            installation_stage="envelope_and_fitout",
        )
        if _has_clearance(comp_cw, ctx.str_det_proxies + door_proxies, 0.06):
            out.append(comp_cw)
            _register_proxy(ctx, comp_cw)
            cw_idx += 1
        else:
            ctx.existing_ids.discard(cid_cw)

    # 15. Standing-Seam Roof Panel (skipped when curved shell_grid roof panels already carry standing-seam ribs)
    if len(out) < remaining_budget and not ctx.has_envelope_shells:
        roof_w = round(min(span_x * 0.72, 6.0), 3)
        roof_l = round(min(span_y * 0.72, 6.0), 3)
        roof_cands = [
            (cx_frame, cy_frame, roof_w, roof_l, ctx.max_roof_member_top_z + 0.09),
            (cx_frame, cy_frame, min(roof_w, 4.2), min(roof_l, 4.2), bz1 + 0.09),
        ]
        roof_placed = False
        for rx, ry, rw, rl, rz in roof_cands:
            cid_rf = _next_id(ctx, "t5", "roofing", 1)
            if cid_rf is None:
                break
            comp_rf = build_arch_component(
                catalog_id="arch_roofing_waterproof",
                component_id=cid_rf,
                variant_id="ROOF-SEAM-PPGL",
                name="Standing-Seam PPGL Roof Assembly",
                layer="roofing",
                category="roofing",
                position_m=(round(rx, 3), round(ry, 3), round(rz, 4)),
                dimension_overrides_mm={
                    "width_mm": round(rw * 1000.0, 1),
                    "length_mm": round(rl * 1000.0, 1),
                    "height_mm": round(rl * 1000.0, 1),
                    "thickness_mm": 80.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="roofing_panel",
                installation_stage="envelope_and_fitout",
            )
            comp_rf["geometry"] = {"kind": "box", "size": [rw, rl, 0.08]}
            comp_rf["material"] = {
                "name": "Standing-Seam PPGL Metal Roof",
                "family": "metal",
                "color": "#7d8894",
                "opacity": 1.0,
                "roughness": 0.42,
                "metalness": 0.55,
            }
            comp_rf["material_family"] = "metal"
            comp_rf["universal"]["visualization"]["appearance"] = {
                "color": "#7d8894",
                "opacity": 1.0,
                "roughness": 0.42,
                "metalness": 0.55,
                "finish": "standing_seam_ppgl",
            }
            _normalize_detailed_component(
                comp_rf,
                tier="outer_envelope_finishes",
                layer="roofing",
                category="roofing",
                discipline="ARCH",
                quantity_included=True,
                installation_stage="envelope_and_fitout",
            )
            if _has_clearance(comp_rf, ctx.str_det_proxies, 0.06):
                out.append(comp_rf)
                _register_proxy(ctx, comp_rf)
                roof_placed = True
                break
            ctx.existing_ids.discard(cid_rf)
        if not roof_placed:
            skipped.append("arch_roofing_waterproof: no clash-free roof bay found")

    # 16. Exterior Shading Louver Bands (skipped when curved shell_grid skylight panels already carry louver blades)
    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget and not ctx.has_envelope_shells:
        louv_z = round(min(ctx.eave_soffit_z - 0.55, door_z_bot + door_h + 0.35), 4)
        if louv_z < ctx.ground_z + 1.8:
            louv_z = round(ctx.ground_z + 2.2, 4)
        louv_cands = [
            (cx_frame, by0 - 0.35, (0.0, 0.0, 0.0), min(2.8, span_x * 0.32)),
            (cx_frame, by1 + 0.35, (0.0, 0.0, 0.0), min(2.8, span_x * 0.32)),
            (bx0 - 0.35, cy_frame - 0.25 * span_y, (0.0, 0.0, 90.0), min(2.0, span_y * 0.22)),
            (bx1 + 0.35, cy_frame, (0.0, 0.0, 90.0), min(2.4, span_y * 0.25)),
        ]
        louv_limit = 3 if lod == "LOD400" else 2
        lv_idx = 0
        for lx, ly, lrot, lw in louv_cands:
            if lv_idx >= louv_limit or len(out) >= remaining_budget:
                break
            cid_lv = _next_id(ctx, "t5", "louvers", lv_idx + 1)
            if cid_lv is None:
                continue
            comp_lv = build_arch_component(
                catalog_id="arch_cladding_louvers",
                component_id=cid_lv,
                variant_id="LOUVER-BRISE-SOLEIL",
                name=f"Sunshade Brise-Soleil Louver #{lv_idx + 1}",
                layer="cladding",
                category="cladding",
                position_m=(round(lx, 3), round(ly, 3), louv_z),
                rotation_deg=lrot,
                dimension_overrides_mm={
                    "width_mm": round(lw * 1000.0, 1),
                    "length_mm": round(lw * 1000.0, 1),
                    "height_mm": 900.0,
                    "thickness_mm": 140.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="sunshade_louver",
                installation_stage="envelope_and_fitout",
            )
            _normalize_detailed_component(
                comp_lv,
                tier="outer_envelope_finishes",
                layer="cladding",
                category="cladding",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
            )
            if _has_clearance(comp_lv, ctx.str_det_proxies + door_proxies, 0.06):
                out.append(comp_lv)
                _register_proxy(ctx, comp_lv)
                lv_idx += 1
            else:
                ctx.existing_ids.discard(cid_lv)

    # 21b. Exterior Hydraulic Security Bollards (LOD350/400, include_site_furniture=True)
    if spec.include_site_furniture and lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        bol_z = round(ctx.ground_z + 0.455, 4)
        if ctx.has_envelope_shells and ctx.entrance_anchor_xy is not None:
            ex_b, ey_b, nx_b, ny_b = ctx.entrance_anchor_xy
            tx_b, ty_b = -ny_b, nx_b
            bol_cands = [
                (ex_b + nx_b * 1.85 - tx_b * 2.2, ey_b + ny_b * 1.85 - ty_b * 2.2),
                (ex_b + nx_b * 1.85 + tx_b * 2.2, ey_b + ny_b * 1.85 + ty_b * 2.2),
                (ex_b + nx_b * 1.85 - tx_b * 3.3, ey_b + ny_b * 1.85 - ty_b * 3.3),
                (ex_b + nx_b * 1.85 + tx_b * 3.3, ey_b + ny_b * 1.85 + ty_b * 3.3),
            ]
        else:
            plaza_x = min(bx0, fx0) - 1.85
            bol_cands = [(plaza_x, by) for by in (cy_frame - 2.4, cy_frame + 2.4, cy_frame - 3.6, cy_frame + 3.6)]
        bol_limit = 4 if lod == "LOD400" else 2
        b_idx = 0
        for bx_p, by in bol_cands:
            if b_idx >= bol_limit or len(out) >= remaining_budget:
                break
            cid_b = _next_id(ctx, "t5", "bollard", b_idx + 1)
            if cid_b is None:
                continue
            comp_b = build_arch_component(
                catalog_id="arch.site.hydraulic_bollard",
                component_id=cid_b,
                variant_id="BOLLARD-HYD-K12-275",
                name=f"Security Hydraulic Bollard #{b_idx + 1}",
                layer="street_furniture",
                category="street_furniture",
                position_m=(round(bx_p, 3), round(by, 3), bol_z),
                assembly_id=ctx.assembly_id,
                assembly_role="security_bollard",
                installation_stage="envelope_and_fitout",
            )
            comp_b["geometry"] = {"kind": "box", "size": [0.275, 0.275, 0.90]}
            _normalize_detailed_component(
                comp_b,
                tier="outer_envelope_finishes",
                layer="street_furniture",
                category="street_furniture",
                discipline="ARCH",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
                non_structural_accessory=True,
            )
            if _has_clearance(comp_b, ctx.all_proxies, 0.60):
                out.append(comp_b)
                _register_proxy(ctx, comp_b)
                b_idx += 1
            else:
                ctx.existing_ids.discard(cid_b)

    return out, skipped


def _build_tier5_mepf(
    ctx: _StructureContext,
    spec: BlueprintDetailingSpec,
    remaining_budget: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not spec.mepf_detail or remaining_budget <= 0:
        return [], []
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    lod = spec.lod_level

    bx0, bx1, by0, by1, _, _ = ctx.frame_bounds
    fx0, fx1, fy0, fy1 = ctx.footing_bounds
    cx_frame = 0.5 * (bx0 + bx1)
    cy_frame = 0.5 * (by0 + by1)
    span_x = max(2.0, bx1 - bx0)
    span_y = max(2.0, by1 - by0)

    # Determine safe service corridor Z cleanly below eave soffit & ceiling
    ceiling_z = ctx.eave_soffit_z
    if ctx.upper_slabs:
        ceiling_z = max(ctx.eave_soffit_z, min(s.bottom_z for s in ctx.upper_slabs) - 0.30)
    service_z = round(max(ctx.ground_slab_top_z + 1.85, ceiling_z - 0.60), 3)
    if service_z <= ctx.ground_slab_top_z + 1.2:
        service_z = round(ctx.ground_slab_top_z + 1.8, 3)

    # 17. Plumbing Riser & Branch (LOD300 riser / LOD350+ riser+branch)
    riser_x = round(bx0 + 0.22 * span_x, 3)
    riser_y = round(cy_frame + 0.12 * span_y, 3)
    riser_z0 = round(ctx.ground_slab_top_z + 0.18, 3)
    riser_z1 = round(max(riser_z0 + 1.2, service_z - 0.15), 3)

    riser_cands: list[tuple[float, float]] = [
        (riser_x, riser_y),
        (cx_frame - 0.12 * span_x, cy_frame + 0.08 * span_y),
        (cx_frame + 0.12 * span_x, cy_frame - 0.08 * span_y),
        (cx_frame - 0.06 * span_x, cy_frame - 0.12 * span_y),
        (cx_frame + 0.06 * span_x, cy_frame + 0.12 * span_y),
        (bx0 + 0.16 * span_x, by1 - 0.18 * span_y),
    ]
    if ctx.upper_slabs:
        for s in ctx.upper_slabs:
            riser_cands.insert(1, (round(0.5 * (s.min_x + s.max_x), 3), round(0.5 * (s.min_y + s.max_y), 3)))

    plumb_riser_placed = False
    for rx, ry in riser_cands:
        if len(out) >= remaining_budget:
            break
        cid_pr = _next_id(ctx, "t5", "plumb_riser", 1)
        if cid_pr is None:
            break
        comp_pr = build_mep_component(
            catalog_id="mep_plumb_supply_drain_pipe",
            component_id=cid_pr,
            variant_id="SAN-UPVC-DN160-1PCT",
            name="Service Riser - Plumbing Supply",
            layer="mep_plumbing",
            category="mep_plumbing",
            centerline_m=[(rx, ry, riser_z0), (rx, ry, riser_z1)],
            assembly_id=ctx.assembly_id,
            assembly_role="plumbing_riser",
        )
        _normalize_detailed_component(
            comp_pr,
            tier="outer_envelope_finishes",
            layer="mep_plumbing",
            category="mep_plumbing",
            discipline="MEP",
            quantity_included=False,
            installation_stage="mepf_first_second_fix",
        )
        if _has_clearance(comp_pr, ctx.mep_blockers, 0.12):
            out.append(comp_pr)
            _register_proxy(ctx, comp_pr)
            riser_x, riser_y = rx, ry
            plumb_riser_placed = True
            break
        ctx.existing_ids.discard(cid_pr)
    if not plumb_riser_placed:
        skipped.append("mep_plumb_riser: no 0.12m-clear riser zone")

    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        br_len = round(min(2.6, max(1.2, span_x * 0.28)), 3)
        for z_try in (service_z, service_z - 0.35, ctx.ground_slab_top_z + 2.0):
            for x_base, y_off in (
                (riser_x + 0.25, 0.0),
                (cx_frame - 0.5 * br_len, 0.45),
                (cx_frame - 0.5 * br_len, -0.45),
            ):
                cid_pb = _next_id(ctx, "t5", "plumb_branch", 1)
                if cid_pb is None:
                    break
                x0 = round(x_base, 3)
                x1 = round(x0 + br_len, 3)
                yy = round((riser_y if x_base > cx_frame - 10 else cy_frame) + y_off, 3)
                zz = round(z_try, 3)
                comp_pb = build_mep_component(
                    catalog_id="mep_plumb_supply_drain_pipe",
                    component_id=cid_pb,
                    variant_id="CW-PPR-DN100",
                    name="Domestic Cold Water Header Branch",
                    layer="mep_plumbing",
                    category="mep_plumbing",
                    centerline_m=[(x0, yy, zz), (x1, yy, zz)],
                    assembly_id=ctx.assembly_id,
                    assembly_role="plumbing_branch",
                )
                _normalize_detailed_component(
                    comp_pb,
                    tier="outer_envelope_finishes",
                    layer="mep_plumbing",
                    category="mep_plumbing",
                    discipline="MEP",
                    quantity_included=False,
                    installation_stage="mepf_first_second_fix",
                )
                if _has_clearance(comp_pb, ctx.mep_blockers, 0.12):
                    out.append(comp_pb)
                    _register_proxy(ctx, comp_pb)
                    break
                ctx.existing_ids.discard(cid_pb)
            else:
                continue
            break

    # 18. Electrical Cable Tray Riser & Trunk (LOD300 riser / LOD350+ riser+trunk)
    tray_x = round(riser_x + 0.65, 3)
    tray_y = round(riser_y, 3)
    tray_h = round(max(1.2, riser_z1 - riser_z0), 3)
    tray_z_mid = round(0.5 * (riser_z0 + riser_z1), 4)
    if len(out) < remaining_budget:
        for tx_c, ty_c in (
            (tray_x, tray_y),
            (riser_x - 0.65, riser_y),
            (riser_x, riser_y - 0.65),
            (riser_x, riser_y + 0.65),
            (cx_frame + 0.10 * span_x, cy_frame - 0.08 * span_y),
        ):
            cid_tr = _next_id(ctx, "t5", "elec_riser", 1)
            if cid_tr is None:
                break
            tx, ty = round(tx_c, 3), round(ty_c, 3)
            comp_tr = build_mep_component(
                catalog_id="mep_elec_cable_tray",
                component_id=cid_tr,
                variant_id="TRAY-300X75-PERF",
                name="Service Riser - Electrical Tray",
                layer="mep_electrical",
                category="mep_electrical",
                position_m=(tx, ty, tray_z_mid),
                rotation_deg=(0.0, -90.0, 0.0),
                dimension_overrides_mm={
                    "length_mm": round(tray_h * 1000.0, 1),
                    "width_mm": 300.0,
                    "height_mm": 75.0,
                },
                assembly_id=ctx.assembly_id,
                assembly_role="electrical_riser",
            )
            comp_tr["geometry"] = {"kind": "box", "size": [tray_h, 0.30, 0.075]}
            _normalize_detailed_component(
                comp_tr,
                tier="outer_envelope_finishes",
                layer="mep_electrical",
                category="mep_electrical",
                discipline="MEP",
                quantity_included=False,
                installation_stage="mepf_first_second_fix",
            )
            if _has_clearance(comp_tr, ctx.mep_blockers, 0.12):
                out.append(comp_tr)
                _register_proxy(ctx, comp_tr)
                tray_x, tray_y = tx, ty
                break
            ctx.existing_ids.discard(cid_tr)

    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        trunk_len = round(min(2.6, max(1.2, span_x * 0.28)), 3)
        for z_t in (service_z - 0.28, service_z - 0.60, ctx.ground_slab_top_z + 1.65):
            for tcx_try, tcy_try in (
                (tray_x + 0.30 + 0.5 * trunk_len, tray_y),
                (cx_frame, cy_frame - 0.55),
                (cx_frame, cy_frame + 0.55),
            ):
                cid_tt = _next_id(ctx, "t5", "elec_trunk", 1)
                if cid_tt is None:
                    break
                tcx = round(tcx_try, 3)
                tcy = round(tcy_try, 3)
                tcz = round(z_t, 3)
                comp_tt = build_mep_component(
                    catalog_id="mep_elec_cable_tray",
                    component_id=cid_tt,
                    variant_id="TRAY-300X75-PERF",
                    name="LV Power Cable Tray Trunk",
                    layer="mep_electrical",
                    category="mep_electrical",
                    position_m=(tcx, tcy, tcz),
                    dimension_overrides_mm={
                        "length_mm": round(trunk_len * 1000.0, 1),
                        "width_mm": 300.0,
                        "height_mm": 75.0,
                    },
                    assembly_id=ctx.assembly_id,
                    assembly_role="electrical_trunk",
                )
                comp_tt["geometry"] = {"kind": "box", "size": [trunk_len, 0.30, 0.075]}
                _normalize_detailed_component(
                    comp_tt,
                    tier="outer_envelope_finishes",
                    layer="mep_electrical",
                    category="mep_electrical",
                    discipline="MEP",
                    quantity_included=False,
                    installation_stage="mepf_first_second_fix",
                )
                if _has_clearance(comp_tt, ctx.mep_blockers, 0.12):
                    out.append(comp_tt)
                    _register_proxy(ctx, comp_tt)
                    break
                ctx.existing_ids.discard(cid_tt)
            else:
                continue
            break

    # 19. HVAC VAV Diffusers (LOD350: 2-4, LOD400: 4-6)
    diff_centers: list[tuple[float, float]] = []
    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        diff_z = round(max(ctx.ground_slab_top_z + 1.85, ceiling_z - 0.56), 3)
        diff_cands = [
            (cx_frame - 0.16 * span_x, cy_frame - 0.14 * span_y),
            (cx_frame + 0.16 * span_x, cy_frame - 0.14 * span_y),
            (cx_frame - 0.16 * span_x, cy_frame + 0.14 * span_y),
            (cx_frame + 0.16 * span_x, cy_frame + 0.14 * span_y),
            (cx_frame, cy_frame - 0.16 * span_y),
            (cx_frame, cy_frame + 0.16 * span_y),
        ]
        if ctx.upper_slabs:
            for s in ctx.upper_slabs:
                diff_cands.insert(0, (round(0.5 * (s.min_x + s.max_x), 3), round(0.5 * (s.min_y + s.max_y), 3)))
        diff_limit = 4 if lod == "LOD400" else 2
        d_idx = 0
        for vx, vy in diff_cands:
            if d_idx >= diff_limit or len(out) >= remaining_budget:
                break
            cid_v = _next_id(ctx, "t5", "vav_diffuser", d_idx + 1)
            if cid_v is None:
                continue
            comp_v = build_mep_component(
                catalog_id="mep.hvac.vav_diffuser",
                component_id=cid_v,
                variant_id="DIFFUSER-VAV-600X600",
                name=f"HVAC VAV Ceiling Diffuser #{d_idx + 1}",
                layer="mep_hvac",
                category="mep_hvac",
                position_m=(round(vx, 3), round(vy, 3), diff_z),
                assembly_id=ctx.assembly_id,
                assembly_role="hvac_diffuser",
            )
            _normalize_detailed_component(
                comp_v,
                tier="outer_envelope_finishes",
                layer="mep_hvac",
                category="mep_hvac",
                discipline="MEP",
                quantity_included=False,
                installation_stage="mepf_first_second_fix",
            )
            if _has_clearance(comp_v, ctx.mep_blockers, 0.12):
                out.append(comp_v)
                _register_proxy(ctx, comp_v)
                diff_centers.append((vx, vy))
                d_idx += 1
            else:
                ctx.existing_ids.discard(cid_v)

    # 20. Fire Sprinkler Pendants >= 0.80m from VAV diffusers (LOD350: 2-4, LOD400: 4-6)
    if lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        spr_z = round(max(ctx.ground_slab_top_z + 1.85, ceiling_z - 0.50), 3)
        spr_cands = [
            (cx_frame - 0.24 * span_x, cy_frame + 0.05 * span_y),
            (cx_frame + 0.24 * span_x, cy_frame - 0.05 * span_y),
            (cx_frame - 0.08 * span_x, cy_frame + 0.22 * span_y),
            (cx_frame + 0.08 * span_x, cy_frame - 0.22 * span_y),
            (cx_frame, cy_frame),
            (cx_frame - 0.24 * span_x, cy_frame - 0.22 * span_y),
        ]
        spr_limit = 4 if lod == "LOD400" else 2
        s_idx = 0
        for sx, sy in spr_cands:
            if s_idx >= spr_limit or len(out) >= remaining_budget:
                break
            if any(math.hypot(sx - dx, sy - dy) < 0.80 for dx, dy in diff_centers):
                continue
            cid_s = _next_id(ctx, "t5", "sprinkler", s_idx + 1)
            if cid_s is None:
                continue
            comp_s = build_mep_component(
                catalog_id="mep.fire.sprinkler_hydrant",
                component_id=cid_s,
                variant_id="SPRINKLER-PENDANT-K80",
                name=f"Fire Sprinkler K80 Pendant #{s_idx + 1}",
                layer="mep_fire",
                category="mep_fire",
                position_m=(round(sx, 3), round(sy, 3), spr_z),
                assembly_id=ctx.assembly_id,
                assembly_role="fire_sprinkler",
            )
            _normalize_detailed_component(
                comp_s,
                tier="outer_envelope_finishes",
                layer="mep_fire",
                category="mep_fire",
                discipline="MEP",
                quantity_included=False,
                installation_stage="mepf_first_second_fix",
            )
            if _has_clearance(comp_s, ctx.mep_blockers, 0.12):
                out.append(comp_s)
                _register_proxy(ctx, comp_s)
                s_idx += 1
            else:
                ctx.existing_ids.discard(cid_s)

    # 21a. Exterior Solar Street Luminaires >= 2.2m outside perimeter & footings (LOD350: 2, LOD400: 4)
    if spec.include_site_furniture and lod in ("LOD350", "LOD400") and len(out) < remaining_budget:
        lx_lo = min(bx0, fx0) - 4.4
        lx_hi = max(bx1, fx1) + 4.4
        ly_lo = min(by0, fy0) - 4.4
        ly_hi = max(by1, fy1) + 4.4
        lum_z = round(ctx.ground_z + 4.005, 4)
        if ctx.has_envelope_shells and ctx.entrance_anchor_xy is not None:
            ex_l, ey_l, nx_l, ny_l = ctx.entrance_anchor_xy
            tx_l, ty_l = -ny_l, nx_l
            lum_cands = [
                (ex_l + nx_l * 3.8 - tx_l * 3.6, ey_l + ny_l * 3.8 - ty_l * 3.6),
                (ex_l + nx_l * 3.8 + tx_l * 3.6, ey_l + ny_l * 3.8 + ty_l * 3.6),
                (ex_l + nx_l * 5.2 - tx_l * 4.8, ey_l + ny_l * 5.2 - ty_l * 4.8),
                (ex_l + nx_l * 5.2 + tx_l * 4.8, ey_l + ny_l * 5.2 + ty_l * 4.8),
            ]
        else:
            lum_cands = [
                (lx_lo, ly_lo),
                (lx_hi, ly_hi),
                (lx_lo, ly_hi),
                (lx_hi, ly_lo),
                (cx_frame, ly_lo - 1.5),
                (cx_frame, ly_hi + 1.5),
            ]
        lum_limit = 4 if lod == "LOD400" else 2
        l_idx = 0
        for lx, ly in lum_cands:
            if l_idx >= lum_limit or len(out) >= remaining_budget:
                break
            cid_l = _next_id(ctx, "t5", "luminaire", l_idx + 1)
            if cid_l is None:
                continue
            comp_l = build_arch_component(
                catalog_id="arch.site.street_luminaire",
                component_id=cid_l,
                variant_id="LUMINAIRE-SOLAR-8M",
                name=f"Site Solar Street Luminaire #{l_idx + 1}",
                layer="lighting",
                category="lighting",
                position_m=(round(lx, 3), round(ly, 3), lum_z),
                assembly_id=ctx.assembly_id,
                assembly_role="site_luminaire",
                installation_stage="envelope_and_fitout",
            )
            comp_l["geometry"] = {"kind": "box", "size": [1.8, 0.35, 8.0]}
            _normalize_detailed_component(
                comp_l,
                tier="outer_envelope_finishes",
                layer="lighting",
                category="lighting",
                discipline="MEP",
                quantity_included=False,
                installation_stage="envelope_and_fitout",
                non_structural_accessory=True,
            )
            if _has_clearance(comp_l, ctx.all_proxies, 0.60):
                out.append(comp_l)
                _register_proxy(ctx, comp_l)
                l_idx += 1
            else:
                ctx.existing_ids.discard(cid_l)

    return out, skipped


def detail_compiled_blueprint(
    blueprint: UniversalStructureBlueprint,
    components: list[dict[str, Any]],
    *,
    member_design_forces: dict[str, dict[str, float]] | None = None,
    foundation_specs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministically generate LOD 300-400 UCL subsystem & architectural components post-FEA."""
    spec = blueprint.detailing
    ctx = _extract_structural_context(
        blueprint,
        components,
        member_design_forces=member_design_forces,
        foundation_specs=foundation_specs,
    )
    budget = int(spec.max_detailing_components)

    added: list[dict[str, Any]] = []
    skipped_reasons: list[str] = []
    counts: dict[str, int] = {
        "subsurface_foundation": 0,
        "internal_structural_detail": 0,
        "decks_slabs": 0,
        "outer_envelope_finishes": 0,
        "total": 0,
    }

    if not spec.enabled or budget <= 0:
        return {
            "components": [],
            "counts": counts,
            "lod_level": spec.lod_level,
            "typology": ctx.structure_typology,
            "skipped_reasons": ["detailing disabled"],
            "envelope_bounds_m": {
                "min_x": ctx.frame_bounds[0],
                "max_x": ctx.frame_bounds[1],
                "min_y": ctx.frame_bounds[2],
                "max_y": ctx.frame_bounds[3],
                "min_z": ctx.frame_bounds[4],
                "max_z": ctx.frame_bounds[5],
            },
        }

    # Strict idempotency: if this assembly already contains post-FEA :lod: detailing components, do not append a second pass
    if any(isinstance(c, dict) and ":lod:" in str(c.get("id") or "") for c in components):
        return {
            "components": [],
            "counts": counts,
            "lod_level": spec.lod_level,
            "typology": ctx.structure_typology,
            "skipped_reasons": ["already detailed"],
            "envelope_bounds_m": {
                "min_x": ctx.frame_bounds[0],
                "max_x": ctx.frame_bounds[1],
                "min_y": ctx.frame_bounds[2],
                "max_y": ctx.frame_bounds[3],
                "min_z": ctx.frame_bounds[4],
                "max_z": ctx.frame_bounds[5],
            },
        }

    # Typology gating: non-building civil structures (bridges, towers, dams/marine) never receive indoor office parts
    is_non_building_civil = ctx.structure_typology in ("bridge", "tower", "hydraulic_marine")
    eff_spec = (
        spec.model_copy(
            update={
                "interior_detail": False,
                "envelope_detail": False,
                "mepf_detail": False,
            }
        )
        if is_non_building_civil
        else spec
    )
    if is_non_building_civil:
        skipped_reasons.append(
            f"typology={ctx.structure_typology}: suppressed building-only interior/envelope/indoor-MEPF detailing"
        )

    # Reserve at least 32% of budget for visible Tier 4/5 detailing on buildings when budget >= 40
    has_visible_tiers = eff_spec.interior_detail or eff_spec.envelope_detail or eff_spec.mepf_detail
    hidden_cap = int(max(18, round(budget * 0.68))) if (has_visible_tiers and budget >= 40) else budget

    # Strict priority order: Tier 1 -> Tier 2/3 (within hidden_cap) -> Tier 4 -> Tier 5 Arch -> Tier 5 MEPF & Site
    t1, sk1 = _build_tier1_subsurface(ctx, eff_spec, max(0, hidden_cap - len(added)))
    added.extend(t1)
    skipped_reasons.extend(sk1)
    counts["subsurface_foundation"] += len(t1)

    t23, sk23 = _build_tier2_3_connections(ctx, eff_spec, max(0, hidden_cap - len(added)))
    added.extend(t23)
    skipped_reasons.extend(sk23)
    counts["internal_structural_detail"] += len(t23)

    t4, sk4 = _build_tier4_decks_interior(ctx, eff_spec, max(0, budget - len(added)))
    added.extend(t4)
    skipped_reasons.extend(sk4)
    counts["decks_slabs"] += len(t4)

    t5_arch, sk5a = _build_tier5_envelope(ctx, eff_spec, max(0, budget - len(added)))
    added.extend(t5_arch)
    skipped_reasons.extend(sk5a)
    counts["outer_envelope_finishes"] += len(t5_arch)

    t5_mep, sk5m = _build_tier5_mepf(ctx, eff_spec, max(0, budget - len(added)))
    added.extend(t5_mep)
    skipped_reasons.extend(sk5m)
    counts["outer_envelope_finishes"] += len(t5_mep)

    for comp in added:
        cat_key = str(comp.get("category") or "other")
        counts[cat_key] = counts.get(cat_key, 0) + 1
    counts["total"] = len(added)

    return {
        "components": added,
        "counts": counts,
        "lod_level": spec.lod_level,
        "typology": ctx.structure_typology,
        "skipped_reasons": skipped_reasons,
        "envelope_bounds_m": {
            "min_x": ctx.frame_bounds[0],
            "max_x": ctx.frame_bounds[1],
            "min_y": ctx.frame_bounds[2],
            "max_y": ctx.frame_bounds[3],
            "min_z": ctx.frame_bounds[4],
            "max_z": ctx.frame_bounds[5],
        },
    }
