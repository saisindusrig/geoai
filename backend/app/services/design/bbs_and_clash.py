"""Auto Bar Bending Schedule (BBS), 3D Clearance / Validation Matrix & Host Sync (Handbook Ch. 5–11).

Supports seamlessly:
  - Plan 02 individually inspectable `universal` reinforcement, PT tendon, coupler, cover, & interface components
  - Hybrid `reinforcement_model` Parametric Member Cages embedded on full-structure concrete hosts
  - Legacy batched assemblies (`batched_segments` on compiler objects / revisions)
"""

from __future__ import annotations

import csv
import io
import math
from copy import deepcopy
from typing import Any

from app.core.engineering_constants import (
    STEEL_DENSITY_KG_M3,
    is1786_rebar_unit_mass_kg_m,
)
from app.domain.rebar_standards import (
    CodeProfile,
    resolve_code_profile,
    resolve_nominal_mass_kg_per_m,
    resolve_required_cover_mm,
)
from app.domain.universal_component import UniversalGeometryMeta, compute_bar_cut_length_m
from app.services.design.rebar_bend_geometry import analyze_bar_bends, generate_shape_diagram_data
from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix


def _seg_len(seg: dict[str, Any]) -> float:
    s = seg.get("start") or [0.0, 0.0, 0.0]
    e = seg.get("end") or [0.0, 0.0, 0.0]
    return math.sqrt((e[0] - s[0]) ** 2 + (e[1] - s[1]) ** 2 + (e[2] - s[2]) ** 2)


def _extract_meta(item: dict[str, Any]) -> dict[str, Any]:
    meta = item.get("metadata")
    if isinstance(meta, dict):
        return meta
    geom = item.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("metadata"), dict):
        return geom["metadata"]
    return {}


def _extract_name(item: dict[str, Any]) -> str:
    return str(item.get("name") or item.get("id") or "").lower()


def _extract_layer(item: dict[str, Any]) -> str:
    return str(item.get("layer") or item.get("category") or "").lower()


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
    out: list[tuple[float, float, float]] = []
    for p in local_pts:
        rx, ry, rz = _rotate_xyz_deg((float(p[0]), float(p[1]), float(p[2])), rot)
        out.append((pos[0] + rx, pos[1] + ry, pos[2] + rz))
    return out


def _world_to_host_local(pt: tuple[float, float, float], host: dict[str, Any]) -> tuple[float, float, float]:
    pos, rot = _item_transform(host)
    dx, dy, dz = pt[0] - pos[0], pt[1] - pos[1], pt[2] - pos[2]
    return _rotate_xyz_deg((dx, dy, dz), (-rot[0], -rot[1], -rot[2]))


def _classify_rebar_family(name: str, meta: dict[str, Any], univ: dict[str, Any] | None = None) -> tuple[str, str, int, str]:
    """Return (bar_mark_prefix, element_group, default_dia_mm, shape_code)."""
    if univ:
        u_geom = univ.get("geometry") or {}
        u_con = univ.get("construction") or {}
        bm = str(u_geom.get("bar_mark") or meta.get("bar_mark") or "")
        sc = str(u_geom.get("shape_code") or meta.get("shape_code") or "")
        role = str(u_con.get("assembly_role") or "")
        dia = int(u_geom.get("diameter_mm") or meta.get("bar_dia_mm") or 16)
        if bm and sc:
            return (bm, role.replace("_", " ").title() or "Reinforcement Bars", dia, sc)
    if meta.get("pt_bursting_spiral") or "bursting" in name:
        return ("B-PT", "PT Anchorage Bursting Spirals & Grids", 12, "77 (Helical Spiral + Grid)")
    if meta.get("diaphragm_manhole_rebar") or "manhole" in name:
        return ("B-DIA", "Pier Diaphragm Manhole Trimmers", 16, "00/11 (Perimeter + 45° Corner)")
    if meta.get("helical_pile_cage") or "pile_rebar" in name or "pile-rebar" in name:
        return ("B-PIL", "Bored Pile Helical Cages & L-Dowels", 25, "11/77 (L-Dowel + Spiral)")
    if meta.get("circular_pier_cage") or ("pier" in name and "cap" not in name):
        return ("B-PIR", "Circular Pier Cages & Seismic Hoops", 25, "11/77 (L-Dowel + 135° Hoop)")
    if "pier_cap" in name or "pier-cap" in name:
        return ("B-PCP", "Hammerhead Pier Cap Cages", 25, "51 (Closed Stirrup + 135° Hook)")
    if "cap_rebar" in name or "cap-rebar" in name or "pile-cap" in name or "pile cap" in name or "footing" in name or "raft" in name:
        return ("B-FND", "Pile Cap / Footing / Raft Mats", 20, "00/11 (2-Way Double Mat)")
    if "abutment" in name or "wingwall" in name:
        return ("B-ABT", "Abutment & Wingwall Curtains", 16, "00 (Double Curtain Mesh)")
    if "box_web" in name or "box-web" in name or "girder" in name:
        return ("B-WEB", "Box/Girder Web Cages & Stirrups", 20, "51 (Closed Stirrup + 135° Hook)")
    if "box_soffit" in name or "box-soffit" in name:
        return ("B-SOF", "Box-Girder Bottom Soffit Mats", 16, "00 (2-Way Double Mat)")
    if "deck" in name or "cantilever" in name:
        return ("B-DCK", "Bridge Deck & Cantilever Mats", 16, "00 (2-Way Deck Mesh)")
    if "shear_core" in name or "shear-core" in name or "swall" in name:
        return ("B-SHR", "Shear Core Wall Curtains", 16, "00 (Double Curtain Mesh)")
    if "col_rebar" in name or "col-rebar" in name or "col-bar" in name or "column" in name or "pylon" in name:
        return ("B-COL", "Columns & Pylons", 20, "11/51 (L-Hook + 135° Tie)")
    if "beam" in name or "plinth" in name:
        return ("B-BM", "Beams & Plinth Beams", 16, "51 (Closed Stirrup + 135° Hook)")
    if "slab" in name:
        return ("B-SLB", "Floor Slabs", 12, "00 (2-Way Slab Mesh)")
    if "dowel" in name:
        return ("B-DWL", "Movement Joint Dowels", 32, "00 (Plain Dowel Bar)")
    return ("B-GEN", "General Structural Reinforcement", 16, "00 (Straight/Standard)")


def compute_bbs_revision_impact(previous_bbs: dict[str, Any] | None, current_bbs: dict[str, Any]) -> dict[str, Any]:
    """Track BBS revision diffs & automatically flag prior issue as SUPERSEDED on bar/weight changes."""
    if not previous_bbs:
        return {"has_prior": False, "prior_superseded": False, "changes": []}
    prev_rows = {
        (r.get("bar_mark"), r.get("bar_dia_mm"), r.get("shape_code")): r
        for r in (previous_bbs.get("rows") or [])
    }
    curr_rows = {
        (r.get("bar_mark"), r.get("bar_dia_mm"), r.get("shape_code")): r
        for r in (current_bbs.get("rows") or [])
    }
    changes: list[dict[str, Any]] = []
    for k, cr in curr_rows.items():
        pr = prev_rows.get(k)
        if pr is None:
            changes.append({"type": "ADDED", "bar_mark": k[0], "dia_mm": k[1], "delta_kg": cr.get("total_weight_kg")})
        elif abs(float(pr.get("total_weight_kg") or 0.0) - float(cr.get("total_weight_kg") or 0.0)) > 0.05 or pr.get("segment_count") != cr.get("segment_count"):
            changes.append({
                "type": "MODIFIED",
                "bar_mark": k[0],
                "dia_mm": k[1],
                "prev_kg": pr.get("total_weight_kg"),
                "curr_kg": cr.get("total_weight_kg"),
            })
    for k, pr in prev_rows.items():
        if k not in curr_rows:
            changes.append({"type": "REMOVED", "bar_mark": k[0], "dia_mm": k[1], "prev_kg": pr.get("total_weight_kg")})
    return {
        "has_prior": True,
        "prior_revision_id": previous_bbs.get("revision_id"),
        "prior_superseded": len(changes) > 0,
        "prior_status_after_change": "SUPERSEDED" if changes else previous_bbs.get("issue_status", "DRAFT"),
        "changes": changes,
    }


def generate_bar_bending_schedule(
    items: list[dict[str, Any]],
    *,
    steel_grade: str = "Fe500D",
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    package_ref: str = "BBS-PKG-01",
    revision_id: int | str = 1,
    issue_status: str = "DRAFT",
    previous_bbs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a fabrication-grade Bar Bending Schedule reconciled to 3D bars with SVG diagrams & change control."""
    cp: CodeProfile = resolve_code_profile(code_profile_id, jurisdiction=jurisdiction)
    groups: dict[str, dict[str, Any]] = {}
    pt_rows: list[dict[str, Any]] = []
    couplers: dict[str, int] = {}
    joint_accessories: list[dict[str, Any]] = []
    total_kg = 0.0
    total_bars = 0
    total_seismic_hooks = 0
    total_l_hooks = 0
    pt_total_kg = 0.0

    # Check if hybrid cages contain individually expanded children so we never double-count!
    hosts_with_expanded_children: set[str] = set()
    for it in items:
        univ = it.get("universal") if isinstance(it.get("universal"), dict) else None
        if univ:
            hid = (univ.get("connections") or {}).get("host_component_id")
            prof = str((univ.get("geometry") or {}).get("profile") or "").lower()
            if hid and prof in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral"):
                hosts_with_expanded_children.add(str(hid))

    for item in items:
        layer = _extract_layer(item)
        name = _extract_name(item)
        meta = _extract_meta(item)
        univ = item.get("universal") if isinstance(item.get("universal"), dict) else None
        u_geom = (univ.get("geometry") or {}) if univ else {}
        u_qty = (univ.get("quantities") or {}) if univ else {}
        u_con = (univ.get("construction") or {}) if univ else {}
        profile = str(u_geom.get("profile") or meta.get("hardware_profile") or "").lower()

        if profile == "pt_tendon":
            t_len = float(u_qty.get("length_m") or 0.0)
            t_kg = float(u_qty.get("mass_kg") or 0.0)
            pt_total_kg += t_kg
            pt_rows.append(
                {
                    "component_id": item.get("id"),
                    "variant": (univ.get("identity") or {}).get("variant"),
                    "strand_count": int(u_geom.get("strand_count") or 12),
                    "length_m": round(t_len, 3),
                    "weight_kg": round(t_kg, 2),
                }
            )
            continue

        if profile == "coupler":
            var = str((univ.get("identity") or {}).get("variant") or "CPL")
            couplers[var] = couplers.get(var, 0) + int(u_qty.get("count") or 1)
            continue

        if profile in ("waterstop", "joint_filler", "precast_embed", "pt_anchorage", "sleeve_blockout", "bar_chair", "cover_block"):
            joint_accessories.append(
                {
                    "component_id": item.get("id"),
                    "profile": profile,
                    "variant": (univ.get("identity") or {}).get("variant") if univ else None,
                    "length_m": round(float(u_qty.get("length_m") or 0.0), 3),
                    "mass_kg": round(float(u_qty.get("mass_kg") or 0.0), 2),
                }
            )
            continue

        # Support hybrid ReinforcementMember payloads on non-expanded concrete/batched objects
        rmodel = meta.get("reinforcement_model")
        comp_id = str(item.get("id") or item.get("name") or "")
        if isinstance(rmodel, dict) and isinstance(rmodel.get("bars"), list) and rmodel["bars"] and comp_id not in hosts_with_expanded_children:
            mem_id = str(rmodel.get("member_id") or comp_id)
            for rb in rmodel["bars"]:
                bar_dia_mm = int(round(float(rb.get("diameter_mm") or 16.0)))
                grade = str(rb.get("steel_grade") or steel_grade)
                shape_code = str(rb.get("shape_code") or "00")
                mark = str(rb.get("bar_mark") or "B-GEN-01")
                role_lbl = str(rb.get("bar_role") or "Reinforcement").replace("_", " ").title()
                cut_len_m = float(rb.get("cutting_length_mm") or 1000.0) / 1000.0
                cnt = int(rb.get("count") or 1)
                unit_wt = resolve_nominal_mass_kg_per_m(bar_dia_mm, cp) if code_profile_id or jurisdiction else is1786_rebar_unit_mass_kg_m(float(bar_dia_mm))
                bar_kg = cut_len_m * cnt * unit_wt
                sched_dims = rb.get("schedule_dimensions_mm") or {"A": round(cut_len_m * 1000.0, 1)}
                dm_mm = cp.mandrel.inner_mandrel_diameter_mm(bar_dia_mm, is_stirrup_or_tie=("stirrup" in str(rb.get("bar_role")) or "tie" in str(rb.get("bar_role"))))

                key = f"{mark}|{bar_dia_mm}|{shape_code}|{grade}|{round(cut_len_m, 3)}"
                entry = groups.setdefault(
                    key,
                    {
                        "bar_mark": mark,
                        "element_group": role_lbl,
                        "member_ids": [],
                        "zone_tags": [],
                        "steel_grade": grade,
                        "material_standard": cp.material_standard,
                        "bar_dia_mm": bar_dia_mm,
                        "shape_code": shape_code,
                        "shape_standard": cp.scheduling_standard,
                        "schedule_dimensions_mm": sched_dims,
                        "mandrel_diameter_mm": dm_mm,
                        "fabrication_tolerance_mm": cp.tolerances.cut_length_tol_mm,
                        "hook_angle_deg": rb.get("hook_angle_deg"),
                        "shape_diagram_svg": generate_shape_diagram_data(shape_code, sched_dims, diameter_mm=bar_dia_mm, mandrel_diameter_mm=dm_mm, hook_angle_deg=rb.get("hook_angle_deg")),
                        "assembly_count": 0,
                        "segment_count": 0,
                        "total_length_m": 0.0,
                        "total_weight_kg": 0.0,
                        "cut_length_per_bar_m": round(cut_len_m, 3),
                        "unit_weight_kg_per_m": round(unit_wt, 3),
                        "traceable_bar_ids": [],
                    },
                )
                if mem_id not in entry["member_ids"]:
                    entry["member_ids"].append(mem_id)
                ztag = str(rb.get("zone_tag") or "general")
                if ztag not in entry["zone_tags"]:
                    entry["zone_tags"].append(ztag)
                entry["traceable_bar_ids"].append(str(rb.get("bar_id") or mem_id))
                entry["assembly_count"] += cnt
                entry["segment_count"] += cnt
                entry["total_length_m"] += cut_len_m * cnt
                entry["total_weight_kg"] += bar_kg
                total_kg += bar_kg
                total_bars += cnt
                if "135" in shape_code or rb.get("hook_angle_deg") == 135:
                    total_seismic_hooks += cnt
                elif shape_code in ("11", "21"):
                    total_l_hooks += cnt
            continue

        is_univ_rebar = profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel", "wwf_mesh")
        segs = meta.get("batched_segments")

        if is_univ_rebar and univ is not None:
            mark_prefix, group_label, default_dia, shape_code = _classify_rebar_family(name, meta, univ)
            bar_dia_mm = int(u_geom.get("diameter_mm") or default_dia)
            grade = str((univ.get("material") or {}).get("grade") or steel_grade)
            cnt = int(u_qty.get("count") or 1)

            geom_obj = UniversalGeometryMeta.model_validate(u_geom)
            cut_len_m = compute_bar_cut_length_m(geom_obj) if profile != "wwf_mesh" else float(u_qty.get("length_m") or 0.0)
            total_bar_len_m = cut_len_m * cnt
            if profile == "dowel":
                unit_wt = math.pi * ((bar_dia_mm / 1000.0) * 0.5) ** 2 * STEEL_DENSITY_KG_M3
            elif code_profile_id or jurisdiction:
                unit_wt = resolve_nominal_mass_kg_per_m(bar_dia_mm, cp)
            else:
                unit_wt = is1786_rebar_unit_mass_kg_m(float(bar_dia_mm))
            bar_kg = total_bar_len_m * unit_wt

            sched_dims = u_geom.get("schedule_dimensions_mm")
            dm_mm = cp.mandrel.inner_mandrel_diameter_mm(bar_dia_mm, is_stirrup_or_tie=(profile == "stirrup"))
            if not isinstance(sched_dims, dict) or not sched_dims:
                pts = u_geom.get("centerline_m")
                if isinstance(pts, list) and len(pts) >= 2:
                    b_res = analyze_bar_bends(pts, bar_dia_mm, profile=cp, is_stirrup_or_tie=(profile == "stirrup"), shape_code=shape_code)
                    sched_dims = b_res.schedule_dimensions_mm
                    dm_mm = b_res.mandrel_diameter_mm
                else:
                    sched_dims = {"A": round(cut_len_m * 1000.0, 1)}

            # Deduplicate only when bar mark, dia, shape, grade, AND cut length truly match (Handbook §9.1)
            key = f"{mark_prefix}|{bar_dia_mm}|{shape_code}|{grade}|{round(cut_len_m, 3)}"
            entry = groups.setdefault(
                key,
                {
                    "bar_mark": mark_prefix if "-" in mark_prefix else f"{mark_prefix}-01",
                    "element_group": group_label,
                    "member_ids": [],
                    "zone_tags": [],
                    "steel_grade": grade,
                    "material_standard": cp.material_standard,
                    "bar_dia_mm": bar_dia_mm,
                    "shape_code": shape_code,
                    "shape_standard": u_geom.get("shape_standard") or cp.scheduling_standard,
                    "schedule_dimensions_mm": sched_dims,
                    "mandrel_diameter_mm": round(dm_mm, 1),
                    "fabrication_tolerance_mm": u_geom.get("fabrication_tolerance_mm") or cp.tolerances.cut_length_tol_mm,
                    "hook_angle_deg": u_geom.get("hook_angle_deg"),
                    "shape_diagram_svg": generate_shape_diagram_data(
                        shape_code, sched_dims, diameter_mm=bar_dia_mm, mandrel_diameter_mm=dm_mm, hook_angle_deg=u_geom.get("hook_angle_deg")
                    ),
                    "assembly_count": 0,
                    "segment_count": 0,
                    "total_length_m": 0.0,
                    "total_weight_kg": 0.0,
                    "cut_length_per_bar_m": round(cut_len_m, 3),
                    "unit_weight_kg_per_m": round(unit_wt, 3),
                    "traceable_bar_ids": [],
                },
            )
            host_ref = str((univ.get("connections") or {}).get("host_component_id") or u_con.get("assembly_id") or item.get("id") or "")
            if host_ref and host_ref not in entry["member_ids"]:
                entry["member_ids"].append(host_ref)
            ztag = str(u_geom.get("zone_tag") or "general")
            if ztag not in entry["zone_tags"]:
                entry["zone_tags"].append(ztag)
            entry["traceable_bar_ids"].append(str(item.get("id") or name))
            entry["assembly_count"] += cnt
            entry["segment_count"] += cnt
            entry["total_length_m"] += total_bar_len_m
            entry["total_weight_kg"] += bar_kg
            total_kg += bar_kg
            total_bars += cnt
            if "135" in shape_code or u_geom.get("hook_angle_deg") == 135:
                total_seismic_hooks += cnt
            elif shape_code in ("11", "21"):
                total_l_hooks += cnt
            continue

        if layer != "rebar_cages" and "rebar" not in name and not segs:
            continue
        if not isinstance(segs, list) or not segs:
            continue

        mark_prefix, group_label, default_dia, shape_code = _classify_rebar_family(name, meta)
        bar_dia_mm = int(meta.get("bar_dia_mm") or default_dia)
        unit_wt_kg_per_m = is1786_rebar_unit_mass_kg_m(float(bar_dia_mm))
        assembly_len_m = sum(_seg_len(seg) for seg in segs)
        assembly_kg = assembly_len_m * unit_wt_kg_per_m
        dm_mm = cp.mandrel.inner_mandrel_diameter_mm(bar_dia_mm, is_stirrup_or_tie=("stirrup" in shape_code.lower() or "tie" in shape_code.lower()))
        avg_seg_m = assembly_len_m / max(1, len(segs))
        sched_dims = {"A": round(avg_seg_m * 1000.0, 1)}

        entry = groups.setdefault(
            mark_prefix,
            {
                "bar_mark": f"{mark_prefix}-01",
                "element_group": group_label,
                "member_ids": [],
                "zone_tags": ["batched_cage"],
                "steel_grade": steel_grade,
                "material_standard": cp.material_standard,
                "bar_dia_mm": bar_dia_mm,
                "shape_code": shape_code,
                "shape_standard": cp.scheduling_standard,
                "schedule_dimensions_mm": sched_dims,
                "mandrel_diameter_mm": round(dm_mm, 1),
                "fabrication_tolerance_mm": cp.tolerances.cut_length_tol_mm,
                "hook_angle_deg": 135.0 if "135" in shape_code else None,
                "shape_diagram_svg": generate_shape_diagram_data(shape_code, sched_dims, diameter_mm=bar_dia_mm, mandrel_diameter_mm=dm_mm),
                "assembly_count": 0,
                "segment_count": 0,
                "total_length_m": 0.0,
                "total_weight_kg": 0.0,
                "unit_weight_kg_per_m": round(unit_wt_kg_per_m, 3),
                "traceable_bar_ids": [],
            },
        )
        if comp_id and comp_id not in entry["member_ids"]:
            entry["member_ids"].append(comp_id)
        entry["traceable_bar_ids"].append(comp_id or name)
        entry["assembly_count"] += 1
        entry["segment_count"] += len(segs)
        entry["total_length_m"] += assembly_len_m
        entry["total_weight_kg"] += assembly_kg
        total_kg += assembly_kg
        total_bars += len(segs)
        total_seismic_hooks += int(meta.get("seismic_hooks_135") or 0)
        total_l_hooks += int(meta.get("l_hooks_90") or 0)

    schedule_rows: list[dict[str, Any]] = []
    for row in sorted(groups.values(), key=lambda r: r["total_weight_kg"], reverse=True):
        avg_cut = row["total_length_m"] / max(1, row["segment_count"])
        cut_val = row.get("cut_length_per_bar_m") or round(avg_cut, 3)
        schedule_rows.append(
            {
                **row,
                "cut_length_per_bar_m": round(float(cut_val), 3),
                "avg_segment_length_m": round(avg_cut, 3),
                "total_length_m": round(row["total_length_m"], 2),
                "total_weight_kg": round(row["total_weight_kg"], 2),
                "total_weight_tonnes": round(row["total_weight_kg"] / 1000.0, 4),
            }
        )

    payload = {
        "package_ref": package_ref,
        "revision_id": revision_id,
        "issue_status": issue_status,
        "code_profile_id": cp.profile_id,
        "steel_grade": steel_grade,
        "standard": cp.scheduling_standard,
        "rounding_policy": "Internal full float64 precision; output rounded to 0.001 m length, 0.01 kg mass, 0.0001 t.",
        "row_count": len(schedule_rows),
        "total_assemblies": sum(r["assembly_count"] for r in schedule_rows),
        "total_bar_segments": total_bars,
        "total_seismic_hooks_135": total_seismic_hooks,
        "total_l_hooks_90": total_l_hooks,
        "total_weight_kg": round(total_kg, 2),
        "total_weight_tonnes": round(total_kg / 1000.0, 4),
        "rows": schedule_rows,
        "pt_tendons": {"count": len(pt_rows), "total_weight_kg": round(pt_total_kg, 2), "items": pt_rows},
        "couplers": couplers,
        "joint_and_embed_accessories": joint_accessories,
    }
    payload["revision_impact"] = compute_bbs_revision_impact(previous_bbs, payload)
    return payload


def export_bbs_csv(bbs_payload: dict[str, Any]) -> str:
    """Serialize Bar Bending Schedule into a standardized CSV table for fabrication."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Package", "Revision", "Status", "CodeProfile", "BarMark", "MemberIDs", "Zone",
        "Group", "Grade", "DiaMm", "ShapeCode", "ShapeStandard", "DimensionsMm",
        "MandrelDiaMm", "TolMm", "Qty", "CutLenM", "TotalLenM", "UnitWtKgM", "TotalWeightKg", "TraceableBarIDs",
    ])
    pkg = bbs_payload.get("package_ref", "BBS-PKG-01")
    rev = bbs_payload.get("revision_id", 1)
    st = bbs_payload.get("issue_status", "DRAFT")
    prof = bbs_payload.get("code_profile_id", "")
    for row in bbs_payload.get("rows") or []:
        dims_str = ";".join(f"{k}={v}" for k, v in (row.get("schedule_dimensions_mm") or {}).items())
        writer.writerow([
            pkg, rev, st, prof,
            row.get("bar_mark"),
            "|".join(row.get("member_ids") or []),
            "|".join(row.get("zone_tags") or []),
            row.get("element_group"),
            row.get("steel_grade"),
            row.get("bar_dia_mm"),
            row.get("shape_code"),
            row.get("shape_standard"),
            dims_str,
            row.get("mandrel_diameter_mm"),
            row.get("fabrication_tolerance_mm"),
            row.get("segment_count"),
            row.get("cut_length_per_bar_m"),
            row.get("total_length_m"),
            row.get("unit_weight_kg_per_m"),
            row.get("total_weight_kg"),
            "|".join((row.get("traceable_bar_ids") or [])[:25]),
        ])
    return buf.getvalue()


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
    )


def _min_req_cover_m(name: str, host: dict[str, Any] | None, *, code_profile_id: str | None = None, jurisdiction: str | None = None) -> float:
    if code_profile_id or jurisdiction:
        cp = resolve_code_profile(code_profile_id, jurisdiction=jurisdiction)
        hcat = str((host or {}).get("category") or "").lower()
        mtype = "pile" if "pile" in hcat and "cap" not in hcat else ("pile_cap" if "cap" in hcat or "foot" in hcat else ("slab" if "slab" in hcat else "beam"))
        return resolve_required_cover_mm(cp, member_type=mtype)["required_cover_mm"] / 1000.0
    hcat = str((host or {}).get("category") or "").lower()
    if any(k in name or k in hcat for k in ("pile", "footing", "raft", "pcap")):
        return 0.05
    if any(k in name or k in hcat for k in ("slab", "deck", "cantilever")):
        return 0.02
    return 0.03


def _host_cover_violation(item: dict[str, Any], host: dict[str, Any], local_pts: list[Any], bar_radius_m: float, min_req: float) -> str | None:
    geom = host.get("geometry") or {}
    wpts = _world_polyline(item, local_pts)
    role = str(((item.get("universal") or {}).get("construction") or {}).get("assembly_role") or "")
    allow_top_protrusion = "starter" in role or "dowel" in role
    if geom.get("kind") == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
        hx, hy, hz = float(geom["size"][0]) * 0.5, float(geom["size"][1]) * 0.5, float(geom["size"][2]) * 0.5
        for p in wpts:
            lx, ly, lz = _world_to_host_local(p, host)
            cx = hx - abs(lx) - bar_radius_m
            cy = hy - abs(ly) - bar_radius_m
            cz_bot = lz + hz - bar_radius_m
            cz_top = hz - lz - bar_radius_m
            if cx < min_req - 0.002 or cy < min_req - 0.002 or cz_bot < min_req - 0.002 or (not allow_top_protrusion and cz_top < min_req - 0.002):
                actual_mm = int(round(min(cx, cy, cz_bot, cz_top if not allow_top_protrusion else 1.0) * 1000.0))
                return f"{item.get('id')}: geometric cover {actual_mm}mm < code minimum {int(min_req * 1000)}mm in host {host.get('id')}"
    elif geom.get("kind") == "cylinder":
        rad = float(geom.get("radius_m") or 0.25)
        start = geom.get("start") or [0.0, 0.0, -1.0]
        end = geom.get("end") or [0.0, 0.0, 1.0]
        hz = abs(float(end[2]) - float(start[2])) * 0.5
        for p in wpts:
            lx, ly, lz = _world_to_host_local(p, host)
            cr = rad - math.hypot(lx, ly) - bar_radius_m
            cz = hz - abs(lz) - bar_radius_m
            if cr < min_req - 0.002 or (not allow_top_protrusion and cz < min_req - 0.002):
                actual_mm = int(round(min(cr, cz) * 1000.0))
                return f"{item.get('id')}: radial/end cover {actual_mm}mm < code minimum {int(min_req * 1000)}mm in host {host.get('id')}"
    return None


def check_internal_rebar_clearances(
    items: list[dict[str, Any]],
    *,
    code_profile_id: str | None = None,
    jurisdiction: str | None = None,
    seismic_zone: str | None = "III",
    exposure_class: str = "moderate",
    design_revision: int = 1,
    max_aggregate_mm: float = 20.0,
    vibrator_needle_mm: float = 50.0,
    as_built_records: list[dict[str, Any]] | None = None,
    hold_points: list[dict[str, Any]] | None = None,
    project_overrides: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit clear cover, bar clear spacing, laps, seismic hooks, bends, PT clearances & constructability."""
    by_id = {str(it.get("id")): it for it in items if it.get("id")}
    cover_violations: list[str] = []
    pt_duct_segments: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    web_rebar_bars: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float, str | None]] = []
    opening_segments: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    all_rebar_segments: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float, str]] = []

    seismic_hooks_135 = 0
    l_hooks_90 = 0
    pt_bursting_zones = 0
    diaphragm_manholes = 0
    rebar_assembly_count = 0

    for item in items:
        layer = _extract_layer(item)
        name = _extract_name(item)
        meta = _extract_meta(item)
        univ = item.get("universal") if isinstance(item.get("universal"), dict) else None
        u_geom = (univ.get("geometry") or {}) if univ else {}
        u_con = (univ.get("construction") or {}) if univ else {}
        profile = str(u_geom.get("profile") or meta.get("hardware_profile") or "").lower()
        role = str(u_con.get("assembly_role") or "")

        if profile == "sleeve_blockout":
            pts = u_geom.get("centerline_m") or [[-0.2, 0.0, 0.0], [0.2, 0.0, 0.0]]
            wpts = _world_polyline(item, pts)
            r_op = float(u_geom.get("outer_diameter_mm") or u_geom.get("diameter_mm") or 200.0) / 2000.0
            for k in range(len(wpts) - 1):
                opening_segments.append((str(item.get("id") or name), wpts[k], wpts[k + 1], r_op))
            continue

        if profile == "pt_duct" or layer == "pt_ducts" or "pt_duct" in name:
            if univ and isinstance(u_geom.get("centerline_m"), list) and len(u_geom["centerline_m"]) >= 2:
                wpts = _world_polyline(item, u_geom["centerline_m"])
                r_duct = float(u_geom.get("outer_diameter_mm") or u_geom.get("diameter_mm") or 85.0) / 2000.0
                for k in range(len(wpts) - 1):
                    pt_duct_segments.append((str(item.get("id") or name), wpts[k], wpts[k + 1], r_duct))
            else:
                s = item.get("start")
                e = item.get("end")
                if isinstance(s, list) and isinstance(e, list) and len(s) == 3 and len(e) == 3:
                    pt_duct_segments.append((name, (float(s[0]), float(s[1]), float(s[2])), (float(e[0]), float(e[1]), float(e[2])), float(item.get("radius_m") or 0.085)))
            continue

        is_univ_rebar = profile in ("rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral")
        if is_univ_rebar or layer == "rebar_cages" or "rebar" in name:
            rebar_assembly_count += 1
            if profile in ("stirrup", "spiral") or u_geom.get("hook_angle_deg") == 135:
                seismic_hooks_135 += 1
            else:
                seismic_hooks_135 += int(meta.get("seismic_hooks_135") or 0)
            l_hooks_90 += 1 if u_geom.get("shape_code") in ("11", "21") else int(meta.get("l_hooks_90") or 0)
            if meta.get("pt_bursting_spiral") or role == "pt_bursting_spiral":
                pt_bursting_zones += 1
            if meta.get("diaphragm_manhole_rebar") or role == "opening_trimmer":
                diaphragm_manholes += 1

            host_id = (univ.get("connections") or {}).get("host_component_id") if univ else None
            host = by_id.get(str(host_id)) if host_id else None
            min_req = _min_req_cover_m(name, host, code_profile_id=code_profile_id, jurisdiction=jurisdiction)

            cov = u_geom.get("cover_m") if u_geom.get("cover_m") is not None else meta.get("cover_m")
            if isinstance(cov, (int, float)) and cov + 1e-6 < min_req:
                cover_violations.append(f"{item.get('id') or name}: declared cover {int(cov * 1000)}mm < code minimum {int(min_req * 1000)}mm")

            if univ and isinstance(u_geom.get("centerline_m"), list) and len(u_geom["centerline_m"]) >= 2:
                bar_r = float(u_geom.get("diameter_mm") or 16.0) / 2000.0
                if host is not None and role != "pt_bursting_spiral":
                    h_viol = _host_cover_violation(item, host, u_geom["centerline_m"], bar_r, min_req)
                    if h_viol:
                        cover_violations.append(h_viol)
                wpts = _world_polyline(item, u_geom["centerline_m"])
                for k in range(len(wpts) - 1):
                    all_rebar_segments.append((str(item.get("id") or name), wpts[k], wpts[k + 1], bar_r, role))
                    if role != "pt_bursting_spiral":
                        web_rebar_bars.append((str(item.get("id") or name), wpts[k], wpts[k + 1], bar_r, host_id))
            elif "box_web" in name or "box-web" in name:
                segs = meta.get("batched_segments") or []
                for seg in segs:
                    if _seg_len(seg) >= 1.5:
                        s, e = seg.get("start"), seg.get("end")
                        if isinstance(s, list) and isinstance(e, list):
                            web_rebar_bars.append((name, (float(s[0]), float(s[1]), float(s[2])), (float(e[0]), float(e[1]), float(e[2])), float(seg.get("radius_m") or 0.018), None))

    pt_clash_count = 0
    pt_clash_details: list[str] = []
    min_pt_rebar_clearance_mm: float | None = None
    for pname, pa, pb, pr in pt_duct_segments:
        for rname, ra, rb, rr, _ in web_rebar_bars:
            if max(abs(pa[0] - ra[0]), abs(pa[1] - ra[1])) > 15.0 and abs((pa[0] + pb[0]) * 0.5 - (ra[0] + rb[0]) * 0.5) > 8.0:
                continue
            center_dist = _segment_to_segment_dist_3d(pa, pb, ra, rb)
            clear_mm = (center_dist - pr - rr) * 1000.0
            if min_pt_rebar_clearance_mm is None or clear_mm < min_pt_rebar_clearance_mm:
                min_pt_rebar_clearance_mm = round(clear_mm, 1)
            if clear_mm < 15.0:
                pt_clash_count += 1
                pt_clash_details.append(f"{pname} vs {rname}: clear {round(clear_mm, 1)}mm < 15.0mm")
                break

    opening_clashes: list[str] = []
    for op_name, oa, ob, orad in opening_segments:
        for rname, ra, rb, rr, role in all_rebar_segments:
            if role == "opening_trimmer":
                continue
            clear_mm = (_segment_to_segment_dist_3d(oa, ob, ra, rb) - orad - rr) * 1000.0
            if clear_mm < 10.0:
                opening_clashes.append(f"{rname} encroaches opening {op_name} ({round(clear_mm, 1)}mm clear)")

    # Run full Handbook discrete validation matrix alongside legacy fields
    val_matrix = evaluate_reinforcement_validation_matrix(
        items,
        code_profile_id=code_profile_id,
        jurisdiction=jurisdiction,
        seismic_zone=seismic_zone,
        exposure_class=exposure_class,
        design_revision=design_revision,
        max_aggregate_mm=max_aggregate_mm,
        vibrator_needle_mm=vibrator_needle_mm,
        as_built_records=as_built_records,
        hold_points=hold_points,
        project_overrides=project_overrides,
    )
    # Include spacing/seismic/bend critical failures into overall pass flag ONLY when universal detailing hosts are present
    has_universal_hosts = any(
        isinstance(it.get("universal"), dict)
        and isinstance((it.get("metadata") or {}).get("detailing_spec"), dict)
        for it in items
    )
    spacing_violations = [
        f["evidence_summary"]
        for f in (val_matrix.get("findings") or [])
        if has_universal_hosts and f.get("status") == "FAIL" and f.get("rule_group") == "spacing"
    ]
    bend_violations = [
        f["evidence_summary"]
        for f in (val_matrix.get("findings") or [])
        if has_universal_hosts and f.get("status") == "FAIL" and f.get("rule_group") == "fabrication"
    ]
    seismic_violations = [
        f["evidence_summary"]
        for f in (val_matrix.get("findings") or [])
        if has_universal_hosts and f.get("status") == "FAIL" and f.get("rule_group") == "seismic"
    ]
    passed = (
        len(cover_violations) == 0
        and pt_clash_count == 0
        and len(opening_clashes) == 0
        and len(spacing_violations) == 0
        and len(bend_violations) == 0
        and len(seismic_violations) == 0
    )

    return {
        "passed": passed,
        "rebar_assemblies_audited": rebar_assembly_count,
        "seismic_hooks_135": seismic_hooks_135,
        "l_hooks_90": l_hooks_90,
        "pt_bursting_zones": pt_bursting_zones,
        "diaphragm_manholes": diaphragm_manholes,
        "cover_violations": cover_violations,
        "spacing_violations": spacing_violations,
        "seismic_violations": seismic_violations,
        "bend_violations": bend_violations,
        "pt_duct_segments_checked": len(pt_duct_segments),
        "pt_rebar_clashes": pt_clash_count,
        "pt_clash_details": pt_clash_details,
        "opening_clashes": opening_clashes,
        "min_pt_rebar_clearance_mm": min_pt_rebar_clearance_mm,
        "release_status": val_matrix["release_status"],
        "blocking_reasons": val_matrix["blocking_reasons"],
        "validation_summary": val_matrix["validation_summary"],
        "findings": val_matrix["findings"],
        "constructability": val_matrix["constructability"],
        "hold_points_ready": val_matrix["hold_points_ready"],
        "bbs_reconciled_to_model": val_matrix["bbs_reconciled_to_model"],
        "disclaimer": val_matrix["disclaimer"],
        "validation_matrix": val_matrix,
        "constructability_report": val_matrix["constructability"],
    }


def _is_override_approved(comp: dict[str, Any]) -> bool:
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    return bool(
        (univ.get("geometry") or {}).get("override_approved")
        or (univ.get("engineering") or {}).get("override_approved")
        or (comp.get("metadata") or {}).get("override_approved")
    )


def sync_reinforcement_to_host(document: dict[str, Any], host_component_id: str | None = None) -> dict[str, Any]:
    """Synchronize child reinforcement to edited host concrete geometry while preserving approved manual overrides."""
    from app.services.design.rebar_generator import (
        PrestressedGirderSpec,
        ReinforcedBeamSpec,
        ReinforcedColumnSpec,
        ReinforcedFootingSpec,
        ReinforcedPileCapSpec,
        ReinforcedPileSpec,
        ReinforcedShearWallSpec,
        ReinforcedSlabSpec,
        generate_prestressed_girder,
        generate_reinforced_beam,
        generate_reinforced_column,
        generate_reinforced_footing,
        generate_reinforced_pile,
        generate_reinforced_pile_cap,
        generate_reinforced_shear_wall,
        generate_reinforced_slab,
    )

    doc = deepcopy(document)
    components = list(doc.get("components") or [])
    hosts: list[dict[str, Any]] = []
    for comp in components:
        meta = comp.get("metadata") or {}
        if isinstance(meta.get("detailing_spec"), dict) and (not host_component_id or comp.get("id") == host_component_id):
            hosts.append(comp)

    if not hosts:
        return {"document": doc, "synced_count": 0, "preserved_overrides": [], "override_conflicts": []}

    prev_bbs = generate_bar_bending_schedule(components)
    preserved_overrides: list[str] = []
    override_conflicts: list[dict[str, Any]] = []
    synced_count = 0

    for host in hosts:
        hid = str(host.get("id"))
        spec_raw = deepcopy(host["metadata"]["detailing_spec"])
        kind = spec_raw.pop("kind", "beam")
        pos, rot = _item_transform(host)
        spec_raw["origin_m"] = pos
        spec_raw["rotation_deg"] = rot
        geom = host.get("geometry") or {}
        if geom.get("kind") == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
            sx, sy, sz = (float(geom["size"][0]), float(geom["size"][1]), float(geom["size"][2]))
            if kind in ("beam", "prestressed_girder"):
                spec_raw["span_m"], spec_raw["width_m"], spec_raw["depth_m"] = sx, sy, sz
            elif kind == "column":
                spec_raw["width_m"], spec_raw["depth_m"], spec_raw["height_m"] = sx, sy, sz
            elif kind == "shear_wall":
                spec_raw["length_m"], spec_raw["thickness_m"], spec_raw["height_m"] = sx, sy, sz
            elif kind == "slab":
                spec_raw["length_x_m"], spec_raw["width_y_m"], spec_raw["thickness_m"] = sx, sy, sz
            elif kind in ("pile_cap", "footing"):
                spec_raw["length_x_m"], spec_raw["width_y_m"], spec_raw["depth_m"] = sx, sy, sz
        elif geom.get("kind") == "cylinder" and kind in ("column", "pile"):
            spec_raw["diameter_m"] = round(float(geom.get("radius_m") or 0.25) * 2.0, 4)
            s = geom.get("start") or [0.0, 0.0, -1.0]
            e = geom.get("end") or [0.0, 0.0, 1.0]
            spec_raw["height_m" if kind == "column" else "length_m"] = round(abs(float(e[2]) - float(s[2])), 4)

        if kind == "beam":
            regen = generate_reinforced_beam(ReinforcedBeamSpec.model_validate(spec_raw))
        elif kind == "column":
            regen = generate_reinforced_column(ReinforcedColumnSpec.model_validate(spec_raw))
        elif kind == "slab":
            regen = generate_reinforced_slab(ReinforcedSlabSpec.model_validate(spec_raw))
        elif kind == "pile_cap":
            regen = generate_reinforced_pile_cap(ReinforcedPileCapSpec.model_validate(spec_raw))
        elif kind == "footing":
            regen = generate_reinforced_footing(ReinforcedFootingSpec.model_validate(spec_raw))
        elif kind == "shear_wall":
            regen = generate_reinforced_shear_wall(ReinforcedShearWallSpec.model_validate(spec_raw))
        elif kind == "pile":
            regen = generate_reinforced_pile(ReinforcedPileSpec.model_validate(spec_raw))
        else:
            regen = generate_prestressed_girder(PrestressedGirderSpec.model_validate(spec_raw))

        existing_children: dict[str, dict[str, Any]] = {}
        for c in components:
            c_host = ((c.get("universal") or {}).get("connections") or {}).get("host_component_id")
            if c_host == hid or c.get("parent_id") == hid:
                existing_children[str(c.get("id"))] = c

        regen_children = {c["id"]: c for c in regen["components"] if c["id"] != hid}
        host["metadata"]["detailing_spec"] = {"kind": kind, **spec_raw}
        if "reinforcement_model" in regen:
            host["metadata"]["reinforcement_model"] = regen["reinforcement_model"]

        min_req = _min_req_cover_m(str(host.get("name") or "").lower(), host, code_profile_id=spec_raw.get("code_profile_id"))
        merged_children: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for cid, fresh_child in regen_children.items():
            seen_ids.add(cid)
            old_child = existing_children.get(cid)
            if old_child is not None and _is_override_approved(old_child):
                preserved = deepcopy(old_child)
                preserved_overrides.append(cid)
                u_geom = (preserved.get("universal") or {}).get("geometry") or {}
                pts = u_geom.get("centerline_m")
                bar_r = float(u_geom.get("diameter_mm") or 16.0) / 2000.0
                conflict = _host_cover_violation(preserved, host, pts, bar_r, min_req) if isinstance(pts, list) else None
                if conflict:
                    preserved.setdefault("universal", {}).setdefault("engineering", {})["engineering_status"] = "host_edit_conflict"
                    preserved["universal"]["engineering"]["conflict_reason"] = conflict
                    override_conflicts.append({"component_id": cid, "host_id": hid, "reason": conflict})
                else:
                    preserved.setdefault("universal", {}).setdefault("engineering", {})["engineering_status"] = "override_approved"
                    preserved["universal"]["engineering"]["conflict_reason"] = None
                merged_children.append(preserved)
            else:
                prev_rev = int(((old_child or {}).get("universal") or {}).get("identity", {}).get("revision") or 0)
                if prev_rev:
                    fresh_child["universal"]["identity"]["revision"] = prev_rev + 1
                merged_children.append(fresh_child)
                synced_count += 1

        for cid, old_child in existing_children.items():
            if cid not in seen_ids and _is_override_approved(old_child):
                preserved = deepcopy(old_child)
                preserved_overrides.append(cid)
                u_geom = (preserved.get("universal") or {}).get("geometry") or {}
                pts = u_geom.get("centerline_m")
                bar_r = float(u_geom.get("diameter_mm") or 16.0) / 2000.0
                conflict = _host_cover_violation(preserved, host, pts, bar_r, min_req) if isinstance(pts, list) else None
                if conflict:
                    preserved.setdefault("universal", {}).setdefault("engineering", {})["engineering_status"] = "host_edit_conflict"
                    preserved["universal"]["engineering"]["conflict_reason"] = conflict
                    override_conflicts.append({"component_id": cid, "host_id": hid, "reason": conflict})
                merged_children.append(preserved)

        next_components: list[dict[str, Any]] = []
        inserted = False
        for c in components:
            c_host = ((c.get("universal") or {}).get("connections") or {}).get("host_component_id")
            if c.get("id") == hid:
                next_components.append(host)
                next_components.extend(merged_children)
                inserted = True
                continue
            if c_host == hid or c.get("parent_id") == hid:
                continue
            next_components.append(c)
        if not inserted:
            next_components.extend(merged_children)
        components = next_components

    doc["components"] = components
    new_bbs = generate_bar_bending_schedule(components, previous_bbs=prev_bbs)
    return {
        "document": doc,
        "synced_count": synced_count,
        "preserved_overrides": preserved_overrides,
        "override_conflicts": override_conflicts,
        "revision_impact": new_bbs.get("revision_impact"),
    }
