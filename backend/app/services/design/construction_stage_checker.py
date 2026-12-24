"""4D Construction-Stage Feasibility Checker.

Validates intermediate construction-stage structural stability and physical access:
  - PREMATURE_SHORE_REMOVAL: temporary shoring/formwork removed before supported
    concrete slab/beam curing completes or permanent supports are installed.
  - OBSTRUCTED_ACCESS: crane lift path or equipment rigging corridor blocked by
    already-installed walls, partitions, slabs, or roofs.
"""

from __future__ import annotations

import math
from typing import Any

from app.services.design.editable_model import expand_occurrence_patterns


def _comp_construct(comp: dict[str, Any]) -> dict[str, Any]:
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    con = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    merged = {**meta, **con}
    for k in (
        "is_temporary",
        "temporary_role",
        "install_day",
        "removal_day",
        "duration_days",
        "cure_days",
        "min_cure_days",
        "shore_removal_day",
        "supports_component_ids",
        "shores_component_ids",
        "permanent_support_ids",
        "predecessor_ids",
        "requires_crane_access",
        "access_corridor_box",
        "access_corridor_m",
        "erection_stage",
    ):
        if comp.get(k) is not None:
            merged[k] = comp[k]
    return merged


def _comp_aabb(comp: dict[str, Any]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    tf = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    pos = tf.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
    geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
    if geom.get("kind") == "cylinder" and geom.get("start") and geom.get("end"):
        s, e = geom["start"], geom["end"]
        r = float(geom.get("radius_m") or 0.1)
        return (
            (min(float(s[0]), float(e[0])) - r, min(float(s[1]), float(e[1])) - r, min(float(s[2]), float(e[2])) - r),
            (max(float(s[0]), float(e[0])) + r, max(float(s[1]), float(e[1])) + r, max(float(s[2]), float(e[2])) + r),
        )
    sz = geom.get("size") or [0.5, 0.5, 0.5]
    hx, hy, hz = 0.5 * abs(float(sz[0])), 0.5 * abs(float(sz[1])), 0.5 * abs(float(sz[2]))
    px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
    return ((px - hx, py - hy, pz - hz), (px + hx, py + hy, pz + hz))


def _aabb_overlap(
    a_min: tuple[float, float, float],
    a_max: tuple[float, float, float],
    b_min: tuple[float, float, float],
    b_max: tuple[float, float, float],
    tol: float = 0.01,
) -> bool:
    return (
        a_min[0] < b_max[0] - tol
        and a_max[0] > b_min[0] + tol
        and a_min[1] < b_max[1] - tol
        and a_max[1] > b_min[1] + tol
        and a_min[2] < b_max[2] - tol
        and a_max[2] > b_min[2] + tol
    )


def _xy_overlap(
    a_min: tuple[float, float, float],
    a_max: tuple[float, float, float],
    b_min: tuple[float, float, float],
    b_max: tuple[float, float, float],
    tol: float = 0.05,
) -> bool:
    return (
        a_min[0] < b_max[0] - tol
        and a_max[0] > b_min[0] + tol
        and a_min[1] < b_max[1] - tol
        and a_max[1] > b_min[1] + tol
    )


def _is_active_on_day(con: dict[str, Any], day: float) -> bool:
    inst = con.get("install_day")
    if inst is None:
        return False
    if float(inst) > day + 1e-6:
        return False
    rem = con.get("removal_day")
    if rem is not None and float(rem) <= day + 1e-6:
        return False
    return True


def _is_enclosing_barrier(comp: dict[str, Any]) -> bool:
    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    name = str(comp.get("name") or comp.get("id") or "").strip().lower()
    tok = f"{cat} {name}"
    return any(
        k in tok
        for k in (
            "wall",
            "partition",
            "slab",
            "roof",
            "deck",
            "curtain_wall",
            "cladding",
            "enclosure",
            "ceiling",
        )
    )


def _is_heavy_or_crane_item(comp: dict[str, Any], con: dict[str, Any]) -> bool:
    if con.get("requires_crane_access") is False:
        return False
    if con.get("requires_crane_access") or con.get("access_corridor_box") or con.get("access_corridor_m"):
        return True
    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    name = str(comp.get("name") or comp.get("id") or "").strip().lower()
    tok = f"{cat} {name}"
    if any(
        k in tok
        for k in (
            "ahu",
            "chiller",
            "transformer",
            "generator",
            "switchgear",
            "pump_skid",
            "boiler",
            "cooling_tower",
            "crane_girder",
            "roof_truss",
        )
    ):
        return True
    return False


def check_construction_stage_feasibility(
    document_or_components: dict[str, Any] | list[dict[str, Any]],
) -> dict[str, Any]:
    """Check 4D construction-stage stability (PREMATURE_SHORE_REMOVAL) and access (OBSTRUCTED_ACCESS)."""
    if isinstance(document_or_components, dict):
        components = expand_occurrence_patterns(document_or_components)
    else:
        components = [c for c in document_or_components if isinstance(c, dict)]

    by_id: dict[str, dict[str, Any]] = {}
    con_by_id: dict[str, dict[str, Any]] = {}
    aabb_by_id: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict) or comp.get("visible") is False:
            continue
        cid = str(comp.get("id") or f"components[{idx}]")
        by_id[cid] = comp
        con_by_id[cid] = _comp_construct(comp)
        aabb_by_id[cid] = _comp_aabb(comp)

    violations: list[dict[str, Any]] = []

    # 1. PREMATURE_SHORE_REMOVAL checks
    for cid, comp in by_id.items():
        con = con_by_id[cid]
        cat_tok = f"{comp.get('category', '')} {comp.get('layer', '')} {comp.get('name', '')} {con.get('temporary_role', '')}".lower()
        is_temp = bool(con.get("is_temporary"))
        is_shore = is_temp and any(k in cat_tok for k in ("shore", "shoring", "formwork", "falsework", "prop", "reshor"))

        if is_shore and con.get("removal_day") is not None:
            rem_day = float(con["removal_day"])
            supported_ids: list[str] = []
            for key in ("supports_component_ids", "shores_component_ids"):
                raw_ids = con.get(key)
                if isinstance(raw_ids, (list, tuple)):
                    supported_ids.extend(str(x) for x in raw_ids if str(x) in by_id)
            host_id = ((comp.get("universal") or {}).get("connections") or {}).get("host_component_id") or comp.get("parent_id")
            if host_id and str(host_id) in by_id and str(host_id) not in supported_ids:
                supported_ids.append(str(host_id))

            # Fallback spatial match: find elevated concrete slabs/beams directly above shore if no explicit links
            if not supported_ids:
                s_min, s_max = aabb_by_id[cid]
                for oid, ocomp in by_id.items():
                    if oid == cid or con_by_id[oid].get("is_temporary"):
                        continue
                    o_cat = f"{ocomp.get('category', '')} {ocomp.get('layer', '')} {ocomp.get('name', '')}".lower()
                    if not any(k in o_cat for k in ("slab", "beam", "girder", "deck", "transfer")):
                        continue
                    o_min, o_max = aabb_by_id[oid]
                    if _xy_overlap(s_min, s_max, o_min, o_max) and o_min[2] >= s_max[2] - 0.35 and o_min[2] <= s_max[2] + 0.50:
                        supported_ids.append(oid)

            for sid in supported_ids:
                s_con = con_by_id[sid]
                s_inst = s_con.get("install_day")
                if s_inst is None:
                    continue
                cure_days = float(
                    s_con.get("cure_days")
                    if s_con.get("cure_days") is not None
                    else (s_con.get("min_cure_days") if s_con.get("min_cure_days") is not None else 14.0)
                )
                ready_day = float(s_inst) + cure_days
                if rem_day < ready_day - 1e-6:
                    violations.append(
                        {
                            "gate": "4d_sequencing",
                            "code": "PREMATURE_SHORE_REMOVAL",
                            "severity": "critical",
                            "component_id": cid,
                            "supported_component_id": sid,
                            "shore_removal_day": rem_day,
                            "required_cure_ready_day": ready_day,
                            "message": (
                                f"PREMATURE_SHORE_REMOVAL: Temporary shoring '{cid}' is removed on day {rem_day:g} "
                                f"before supported element '{sid}' reaches required cure readiness on day {ready_day:g} "
                                f"(pour day {float(s_inst):g} + {cure_days:g}d cure)."
                            ),
                        }
                    )
                perm_supports = s_con.get("permanent_support_ids")
                if isinstance(perm_supports, (list, tuple)):
                    for ps_id in perm_supports:
                        ps_con = con_by_id.get(str(ps_id))
                        if ps_con and ps_con.get("install_day") is not None:
                            ps_day = float(ps_con["install_day"])
                            if ps_day > rem_day + 1e-6:
                                violations.append(
                                    {
                                        "gate": "4d_sequencing",
                                        "code": "PREMATURE_SHORE_REMOVAL",
                                        "severity": "critical",
                                        "component_id": cid,
                                        "supported_component_id": sid,
                                        "permanent_support_id": str(ps_id),
                                        "shore_removal_day": rem_day,
                                        "permanent_support_day": ps_day,
                                        "message": (
                                            f"PREMATURE_SHORE_REMOVAL: Shoring '{cid}' removed on day {rem_day:g} "
                                            f"before permanent support '{ps_id}' is installed on day {ps_day:g}."
                                        ),
                                    }
                                )

        # Also catch concrete slab/beam carrying explicit shore_removal_day < install_day + cure_days
        if not is_temp and con.get("shore_removal_day") is not None and con.get("install_day") is not None:
            s_inst = float(con["install_day"])
            cure_days = float(con.get("cure_days") if con.get("cure_days") is not None else 14.0)
            s_rem = float(con["shore_removal_day"])
            if s_rem < s_inst + cure_days - 1e-6:
                violations.append(
                    {
                        "gate": "4d_sequencing",
                        "code": "PREMATURE_SHORE_REMOVAL",
                        "severity": "critical",
                        "component_id": cid,
                        "shore_removal_day": s_rem,
                        "required_cure_ready_day": s_inst + cure_days,
                        "message": (
                            f"PREMATURE_SHORE_REMOVAL: Element '{cid}' strips shoring on day {s_rem:g} "
                            f"before cure completion on day {s_inst + cure_days:g}."
                        ),
                    }
                )

    # 2. OBSTRUCTED_ACCESS checks
    for cid, comp in by_id.items():
        con = con_by_id[cid]
        inst_raw = con.get("install_day")
        if inst_raw is None:
            continue
        inst_day = float(inst_raw)
        if con.get("is_temporary"):
            continue
        if not _is_heavy_or_crane_item(comp, con):
            continue

        c_min, c_max = aabb_by_id[cid]
        corr_box = con.get("access_corridor_box")
        if isinstance(corr_box, dict) and isinstance(corr_box.get("min"), (list, tuple)) and isinstance(corr_box.get("max"), (list, tuple)):
            acc_min = (float(corr_box["min"][0]), float(corr_box["min"][1]), float(corr_box["min"][2]))
            acc_max = (float(corr_box["max"][0]), float(corr_box["max"][1]), float(corr_box["max"][2]))
        else:
            # Default crane / rigging drop-in vertical corridor above target element (+0.2m margin or access_corridor_m)
            pad_xy = float(con.get("access_corridor_m") or 0.15)
            lift_h = float(con.get("crane_lift_clearance_m") or 12.0)
            acc_min = (c_min[0] - pad_xy, c_min[1] - pad_xy, c_max[2] + 0.05)
            acc_max = (c_max[0] + pad_xy, c_max[1] + pad_xy, c_max[2] + lift_h)

        for oid, ocomp in by_id.items():
            if oid == cid:
                continue
            ocon = con_by_id[oid]
            if ocon.get("install_day") is None:
                continue
            if not _is_active_on_day(ocon, inst_day):
                continue
            # Check only elements installed strictly earlier (or on same day if explicitly listed as barrier)
            o_inst = float(ocon["install_day"])
            if o_inst > inst_day - 1e-6:
                continue
            if not _is_enclosing_barrier(ocomp) and not isinstance(corr_box, dict):
                continue

            o_min, o_max = aabb_by_id[oid]
            if _aabb_overlap(acc_min, acc_max, o_min, o_max, tol=0.02):
                violations.append(
                    {
                        "gate": "4d_sequencing",
                        "code": "OBSTRUCTED_ACCESS",
                        "severity": "critical",
                        "component_id": cid,
                        "obstructing_component_id": oid,
                        "target_install_day": inst_day,
                        "obstructor_install_day": o_inst,
                        "message": (
                            f"OBSTRUCTED_ACCESS: Installation/crane access for '{cid}' (day {inst_day:g}) is "
                            f"blocked by '{oid}' already installed on day {o_inst:g}."
                        ),
                    }
                )
                break

    return {
        "passed": len(violations) == 0,
        "checked_components": len(by_id),
        "violation_count": len(violations),
        "violations": violations,
    }
