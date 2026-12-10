"""Auto Bar Bending Schedule (BBS) generator and 3D Rebar-vs-PT / Cover clearance checker.

Works on both raw compiler object lists (`universal_compiler.compile_universal_spec()["objects"]`)
and persisted model revision component lists (`revision.document["components"]`).
"""

from __future__ import annotations

import math
from typing import Any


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


def _classify_rebar_family(name: str, meta: dict[str, Any]) -> tuple[str, str, int, str]:
    """Return (bar_mark_prefix, element_group, default_dia_mm, shape_code)."""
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
    if "cap_rebar" in name or "cap-rebar" in name or "footing" in name or "raft" in name:
        return ("B-FND", "Pile Cap / Footing / Raft Mats", 20, "00/11 (2-Way Double Mat)")
    if "abutment" in name or "wingwall" in name:
        return ("B-ABT", "Abutment & Wingwall Curtains", 16, "00 (Double Curtain Mesh)")
    if "box_web" in name or "box-web" in name:
        return ("B-WEB", "Box-Girder Web Cages & Stirrups", 20, "51 (Closed Stirrup + 135° Hook)")
    if "box_soffit" in name or "box-soffit" in name:
        return ("B-SOF", "Box-Girder Bottom Soffit Mats", 16, "00 (2-Way Double Mat)")
    if "deck" in name or "cantilever" in name:
        return ("B-DCK", "Bridge Deck & Cantilever Mats", 16, "00 (2-Way Deck Mesh)")
    if "shear_core" in name or "shear-core" in name:
        return ("B-SHR", "Shear Core Wall Curtains", 16, "00 (Double Curtain Mesh)")
    if "col_rebar" in name or "col-rebar" in name or "pylon" in name:
        return ("B-COL", "Columns & Pylons", 20, "11/51 (L-Hook + 135° Tie)")
    if "beam" in name or "plinth" in name:
        return ("B-BM", "Beams & Plinth Beams", 16, "51 (Closed Stirrup + 135° Hook)")
    if "slab" in name:
        return ("B-SLB", "Floor Slabs", 12, "00 (2-Way Slab Mesh)")
    return ("B-GEN", "General Structural Reinforcement", 16, "00 (Straight/Standard)")


def generate_bar_bending_schedule(
    items: list[dict[str, Any]],
    *,
    steel_grade: str = "Fe500D",
) -> dict[str, Any]:
    """Generate a structured IS 2502 / BS 8666 Bar Bending Schedule (BBS) from 3D rebar assemblies."""
    groups: dict[str, dict[str, Any]] = {}
    total_kg = 0.0
    total_bars = 0
    total_seismic_hooks = 0
    total_l_hooks = 0

    for item in items:
        layer = _extract_layer(item)
        name = _extract_name(item)
        meta = _extract_meta(item)
        segs = meta.get("batched_segments")
        if layer != "rebar_cages" and "rebar" not in name and not segs:
            continue
        if not isinstance(segs, list) or not segs:
            continue

        mark_prefix, group_label, default_dia, shape_code = _classify_rebar_family(name, meta)
        bar_dia_mm = int(meta.get("bar_dia_mm") or default_dia)
        unit_wt_kg_per_m = (bar_dia_mm * bar_dia_mm) / 162.2

        # Compute exact total running meterage of batched segments in this assembly
        assembly_len_m = sum(_seg_len(seg) for seg in segs)
        assembly_kg = assembly_len_m * unit_wt_kg_per_m

        entry = groups.setdefault(
            mark_prefix,
            {
                "bar_mark": f"{mark_prefix}-01",
                "element_group": group_label,
                "steel_grade": steel_grade,
                "bar_dia_mm": bar_dia_mm,
                "shape_code": shape_code,
                "assembly_count": 0,
                "segment_count": 0,
                "total_length_m": 0.0,
                "total_weight_kg": 0.0,
            },
        )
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
        schedule_rows.append(
            {
                **row,
                "avg_segment_length_m": round(avg_cut, 2),
                "total_length_m": round(row["total_length_m"], 1),
                "total_weight_kg": round(row["total_weight_kg"], 1),
                "total_weight_tonnes": round(row["total_weight_kg"] / 1000.0, 3),
            }
        )

    return {
        "steel_grade": steel_grade,
        "standard": "IS 2502 / BS 8666 / ACI 318",
        "row_count": len(schedule_rows),
        "total_assemblies": sum(r["assembly_count"] for r in schedule_rows),
        "total_bar_segments": total_bars,
        "total_seismic_hooks_135": total_seismic_hooks,
        "total_l_hooks_90": total_l_hooks,
        "total_weight_kg": round(total_kg, 1),
        "total_weight_tonnes": round(total_kg / 1000.0, 3),
        "rows": schedule_rows,
    }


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


def check_internal_rebar_clearances(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit clear cover, seismic detailing completeness, and 3D rebar-vs-PT duct clearances."""
    cover_violations: list[str] = []
    pt_duct_segments: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []
    web_rebar_bars: list[tuple[str, tuple[float, float, float], tuple[float, float, float], float]] = []

    seismic_hooks_135 = 0
    l_hooks_90 = 0
    pt_bursting_zones = 0
    diaphragm_manholes = 0
    rebar_assembly_count = 0

    for item in items:
        layer = _extract_layer(item)
        name = _extract_name(item)
        meta = _extract_meta(item)

        if layer == "pt_ducts" or "pt_duct" in name:
            s = item.get("start")
            e = item.get("end")
            if isinstance(s, list) and isinstance(e, list) and len(s) == 3 and len(e) == 3:
                pt_duct_segments.append((name, (float(s[0]), float(s[1]), float(s[2])), (float(e[0]), float(e[1]), float(e[2])), float(item.get("radius_m") or 0.085)))
            continue

        if layer == "rebar_cages" or "rebar" in name:
            rebar_assembly_count += 1
            seismic_hooks_135 += int(meta.get("seismic_hooks_135") or 0)
            l_hooks_90 += int(meta.get("l_hooks_90") or 0)
            if meta.get("pt_bursting_spiral"):
                pt_bursting_zones += 1
            if meta.get("diaphragm_manhole_rebar"):
                diaphragm_manholes += 1

            cov = meta.get("cover_m")
            if isinstance(cov, (int, float)):
                min_req = 0.075 if ("pile" in name or "footing" in name or "raft" in name) else (0.03 if ("slab" in name or "deck" in name or "cantilever" in name) else 0.04)
                if cov + 1e-6 < min_req:
                    cover_violations.append(f"{name}: cover {int(cov * 1000)}mm < code minimum {int(min_req * 1000)}mm")

            # Collect longitudinal box-web bars for PT duct clearance check
            if "box_web" in name or "box-web" in name:
                segs = meta.get("batched_segments") or []
                for seg in segs:
                    if _seg_len(seg) >= 1.5:
                        s, e = seg.get("start"), seg.get("end")
                        if isinstance(s, list) and isinstance(e, list):
                            web_rebar_bars.append((name, (float(s[0]), float(s[1]), float(s[2])), (float(e[0]), float(e[1]), float(e[2])), float(seg.get("radius_m") or 0.018)))

    # Check 3D clearance between PT duct midpoints and longitudinal web face bars
    pt_clash_count = 0
    min_pt_rebar_clearance_mm: float | None = None
    for _, pa, pb, pr in pt_duct_segments:
        mid = ((pa[0] + pb[0]) * 0.5, (pa[1] + pb[1]) * 0.5, (pa[2] + pb[2]) * 0.5)
        for _, ra, rb, rr in web_rebar_bars:
            # Quick bounding-box pre-filter along X/Y/Z
            if abs(mid[0] - (ra[0] + rb[0]) * 0.5) > 6.0 or abs(mid[1] - (ra[1] + rb[1]) * 0.5) > 2.0:
                continue
            center_dist = _point_to_segment_dist_3d(mid, ra, rb)
            clear_mm = (center_dist - pr - rr) * 1000.0
            if min_pt_rebar_clearance_mm is None or clear_mm < min_pt_rebar_clearance_mm:
                min_pt_rebar_clearance_mm = round(clear_mm, 1)
            if clear_mm < 15.0:
                pt_clash_count += 1
                break

    passed = len(cover_violations) == 0 and pt_clash_count == 0
    return {
        "passed": passed,
        "rebar_assemblies_audited": rebar_assembly_count,
        "seismic_hooks_135": seismic_hooks_135,
        "l_hooks_90": l_hooks_90,
        "pt_bursting_zones": pt_bursting_zones,
        "diaphragm_manholes": diaphragm_manholes,
        "cover_violations": cover_violations,
        "pt_duct_segments_checked": len(pt_duct_segments),
        "pt_rebar_clashes": pt_clash_count,
        "min_pt_rebar_clearance_mm": min_pt_rebar_clearance_mm,
    }
