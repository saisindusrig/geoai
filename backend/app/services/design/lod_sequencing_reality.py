"""Plan 09 — BIMForum LOD 2025, Extended Coordination, 4D Sequencing & Reality Capture."""

from __future__ import annotations

import logging
import math
from copy import deepcopy
from typing import Any, Literal

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field

from app.services.design.bim_coordination import run_bim_clash_detection

LOD_DEFINITIONS: dict[int, dict[str, str]] = {
    100: {"title": "Conceptual", "intent": "Conceptual representation and indicative quantities"},
    200: {"title": "Approximate Geometry", "intent": "Generic elements with approximate dimensions and placement"},
    300: {"title": "Precise Geometry", "intent": "Measurable design geometry, orientation and placement"},
    350: {"title": "Interface Coordinated", "intent": "Coordinated interfaces between adjoining discipline elements"},
    400: {"title": "Fabrication & Installation", "intent": "Fabrication, detailing, assembly and installation info"},
    500: {"title": "As-Built Field Verified", "intent": "Observed or verified existing conditions with documented accuracy"},
}

from app.services.calculations.cost import (
    CANONICAL_MATERIAL_USD_M3 as DEFAULT_UNIT_RATE_USD_M3,
    resolve_universal_component_cost,
)

STAGE_SEQUENCE_DEFAULTS: tuple[tuple[str, tuple[str, ...], int, int, list[str]], ...] = (
    ("stage_1_site_plant", ("temporary_site_plant", "excavation", "grading", "borehole", "soil_stratum"), 1, 14, []),
    ("stage_2_foundations", ("footing", "pile", "pile_cap", "raft", "abutment", "retaining", "quay", "caisson"), 10, 20, ["stage_1_site_plant"]),
    ("stage_3_primary_frame", ("column", "pier", "beam", "girder", "deck", "slab", "core", "truss", "dam", "tunnel", "monolith", "tower"), 25, 25, ["stage_2_foundations"]),
    ("stage_4_temp_shoring", ("temporary_formwork", "temporary_scaffolding"), 24, 24, ["stage_2_foundations"]),
    ("stage_5_envelope_arch", ("wall", "curtain", "cladding", "door", "window", "roof", "stair", "barrier", "road", "rail", "runway"), 45, 20, ["stage_3_primary_frame"]),
    ("stage_6_mepf_commissioning", ("duct", "pipe", "cable", "equipment", "terminal", "ohe", "solar", "mep", "sensor"), 60, 18, ["stage_5_envelope_arch"]),
)


# =============================================================================
# 9.1 BIMFORUM LOD 2025 & VIEWPORT RESOLUTION INDEPENDENCE
# =============================================================================


_DETAILING_PROFILES: frozenset[str] = frozenset({
    "hex_bolt",
    "tc_bolt",
    "anchor_bolt",
    "shear_stud",
    "hex_nut",
    "lock_nut",
    "channel_nut",
    "washer",
    "flat_washer",
    "lock_washer",
    "steel_plate",
    "gusset_plate",
    "rebar_bar",
    "l_bar",
    "u_bar",
    "cranked_bar",
    "stirrup",
    "spiral",
    "dowel",
    "coupler",
    "pt_tendon",
    "pt_duct",
    "pt_anchorage",
})


def _has_real_detailing(comp: dict[str, Any]) -> bool:
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    bim = univ.get("bim") if isinstance(univ.get("bim"), dict) else {}
    bim_props = bim.get("properties") if isinstance(bim.get("properties"), dict) else {}
    if meta.get("placeholder") or bim_props.get("placeholder"):
        return False
    geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
    constr = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}
    prof = str(geom.get("profile") or "").lower()
    return bool(
        meta.get("detailing_spec")
        or meta.get("assembly_id")
        or constr.get("assembly_id")
        or geom.get("bolt_count")
        or geom.get("hole_rows")
        or geom.get("weld_leg_mm")
        or geom.get("bar_mark")
        or geom.get("centerline_m")
        or geom.get("ports")
        or univ.get("cad")
        or prof in _DETAILING_PROFILES
    )


def evaluate_lod_status(components: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit individual element requested/achieved LOD, TBD notes, and render resolution."""
    from app.services.governance.assembly_completeness import evaluate_assembly_completeness

    completeness = evaluate_assembly_completeness(components)
    by_lod: dict[int, int] = {k: 0 for k in LOD_DEFINITIONS}
    gaps: list[dict[str, Any]] = []
    tbd_records: list[dict[str, Any]] = []
    verified_500_count = 0
    total_volume_m3 = 0.0
    total_mass_kg = 0.0
    lod_400_claimed = 0
    lod_400_downgraded_ids: list[str] = []

    for comp in components:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or "")
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        bim = univ.get("bim") if isinstance(univ.get("bim"), dict) else {}
        qty = univ.get("quantities") if isinstance(univ.get("quantities"), dict) else {}

        req_lod = int(bim.get("requested_lod") or 300)
        raw_ach_lod = int(bim.get("achieved_lod") or 200)
        ach_lod = raw_ach_lod
        if 400 <= raw_ach_lod < 500:
            lod_400_claimed += 1
            if not completeness.passed or not _has_real_detailing(comp):
                ach_lod = 350
                lod_400_downgraded_ids.append(cid)
        render_res = str(bim.get("render_resolution") or "detailed")

        nearest_tier = min(LOD_DEFINITIONS.keys(), key=lambda lv: abs(lv - ach_lod))
        by_lod[nearest_tier] = by_lod.get(nearest_tier, 0) + 1
        if ach_lod >= 500:
            verified_500_count += 1
        if ach_lod < req_lod:
            gaps.append(
                {
                    "component_id": cid,
                    "name": comp.get("name"),
                    "requested_lod": req_lod,
                    "achieved_lod": ach_lod,
                    "render_resolution": render_res,
                }
            )
        tbd_req = bim.get("lod_tbd_requirement")
        if tbd_req:
            tbd_records.append(
                {
                    "component_id": cid,
                    "requirement": tbd_req,
                    "source": bim.get("lod_tbd_source") or "Project BIM Execution Plan",
                }
            )
        total_volume_m3 += float(qty.get("volume_m3") or 0.0)
        total_mass_kg += float(qty.get("mass_kg") or 0.0)

    lod_400_complete = bool(completeness.passed and lod_400_claimed > 0 and not lod_400_downgraded_ids)
    return {
        "specification": "BIMForum LOD Specification 2025",
        "component_count": len(components),
        "counts_by_achieved_lod": {str(k): v for k, v in by_lod.items()},
        "verified_lod_500_count": verified_500_count,
        "lod_400_complete": lod_400_complete,
        "lod_400_downgraded_ids": lod_400_downgraded_ids,
        "assembly_completeness": completeness.model_dump(mode="json"),
        "lod_gap_count": len(gaps),
        "lod_gaps": gaps,
        "tbd_count": len(tbd_records),
        "tbd_records": tbd_records,
        "engineering_totals": {
            "total_volume_m3": round(total_volume_m3, 6),
            "total_mass_kg": round(total_mass_kg, 4),
        },
    }


VALID_VIEWPORT_RESOLUTIONS: tuple[str, ...] = ("simplified", "standard", "detailed")

USIBD_LOA_V31_BANDS_MM: dict[str, dict[str, Any]] = {
    "LOA10": {
        "min_mm": 50.0,
        "max_mm": None,
        "confidence": "95%",
        "role": "conceptual_user_defined",
        "description": "User-defined coarse capture (> 50 mm).",
    },
    "LOA20": {
        "min_mm": 15.0,
        "max_mm": 50.0,
        "confidence": "95%",
        "role": "secondary",
        "description": "15 mm - 50 mm @ 95% confidence for secondary, site, and landscape elements.",
    },
    "LOA30": {
        "min_mm": 5.0,
        "max_mm": 15.0,
        "confidence": "95%",
        "role": "critical",
        "description": "5 mm - 15 mm @ 95% confidence for critical structural, shaft, and MEP interfaces.",
    },
    "LOA40": {
        "min_mm": 1.0,
        "max_mm": 5.0,
        "confidence": "95%",
        "role": "fabrication",
        "description": "1 mm - 5 mm @ 95% confidence for precision shop-fabricated assemblies.",
    },
    "LOA50": {
        "min_mm": 0.0,
        "max_mm": 1.0,
        "confidence": "95%",
        "role": "metrology",
        "description": "0 mm - 1 mm @ 95% confidence for laser-tracker metrology.",
    },
}


def classify_usibd_loa(p95_deviation_mm: float) -> str:
    """Classify a 95%-confidence deviation (mm) into USIBD LOA v3.1 (LOA10-LOA50)."""
    val = abs(float(p95_deviation_mm))
    if val <= 1.0:
        return "LOA50"
    if val <= 5.0:
        return "LOA40"
    if val <= 15.0:
        return "LOA30"
    if val <= 50.0:
        return "LOA20"
    return "LOA10"


def set_viewport_resolution(
    doc_or_components: dict[str, Any] | list[dict[str, Any]],
    resolution: Literal["simplified", "standard", "detailed"],
) -> dict[str, Any]:
    """Update viewport render resolution across a document or components without mutating LOD or quantities."""
    if resolution not in VALID_VIEWPORT_RESOLUTIONS:
        raise ValueError(
            f"Unsupported viewport resolution {resolution!r}; expected one of {VALID_VIEWPORT_RESOLUTIONS}."
        )
    is_doc = isinstance(doc_or_components, dict)
    raw_components = doc_or_components.get("components") or [] if is_doc else doc_or_components
    updated: list[dict[str, Any]] = []
    for comp in raw_components:
        clone = deepcopy(comp)
        if isinstance(clone.get("universal"), dict):
            bim = clone["universal"].setdefault("bim", {})
            bim["render_resolution"] = resolution
        else:
            clone.setdefault("metadata", {})["render_resolution"] = resolution
        updated.append(clone)

    lod_summary = evaluate_lod_status(updated)
    result: dict[str, Any] = {
        "render_resolution": resolution,
        "lod_summary": lod_summary,
        "components": updated,
    }
    if is_doc:
        updated_doc = deepcopy(doc_or_components)
        updated_doc["components"] = updated
        updated_doc.setdefault("metadata", {})["render_resolution"] = resolution
        result["document"] = updated_doc
    return result


def record_lod_tbd(
    doc_or_components: dict[str, Any] | list[dict[str, Any]],
    component_id: str,
    requirement: str,
    source: str,
) -> dict[str, Any] | list[dict[str, Any]]:
    """Record a project-specific requirement & source for a BIMForum TBD element."""
    is_doc = isinstance(doc_or_components, dict)
    updated_doc = deepcopy(doc_or_components) if is_doc else None
    updated_list = updated_doc.get("components") or [] if updated_doc is not None else deepcopy(doc_or_components)
    found = False
    for comp in updated_list:
        if str(comp.get("id") or "") == component_id:
            found = True
            univ = comp.setdefault("universal", {})
            bim = univ.setdefault("bim", {})
            bim["lod_tbd_requirement"] = requirement
            bim["lod_tbd_source"] = source
            break
    if not found:
        raise ValueError(f"Component not found: {component_id}")
    return updated_doc if updated_doc is not None else updated_list


# =============================================================================
# 9.2 EXTENDED BIM COORDINATION (Clashes, Duplicates, Disconnected, Clearances)
# =============================================================================


def audit_extended_bim_coordination(
    components: list[dict[str, Any]],
    *,
    hard_tolerance_mm: float = 10.0,
    clearance_mm: float = 45.0,
) -> dict[str, Any]:
    """Run SAT clashes + duplicate detection + disconnected/orphaned checks + maintenance audit."""
    base_clash = run_bim_clash_detection(
        components,
        hard_tolerance_mm=hard_tolerance_mm,
        clearance_mm=clearance_mm,
    )

    by_id = {str(c.get("id") or ""): c for c in components if isinstance(c, dict) and c.get("id")}
    duplicate_pairs: list[dict[str, Any]] = []
    disconnected_components: list[dict[str, Any]] = []
    maintenance_violations: list[dict[str, Any]] = []

    comp_list = [c for c in components if isinstance(c, dict)]
    for i in range(len(comp_list)):
        ca = comp_list[i]
        id_a = str(ca.get("id") or f"idx_{i}")
        cat_a = str(ca.get("category") or "").lower()
        pa = (ca.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        sa = (ca.get("geometry") or {}).get("size") or [0.0, 0.0, 0.0]

        for j in range(i + 1, len(comp_list)):
            cb = comp_list[j]
            cat_b = str(cb.get("category") or "").lower()
            if cat_a != cat_b:
                continue
            pb = (cb.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
            sb = (cb.get("geometry") or {}).get("size") or [0.0, 0.0, 0.0]
            dist = math.sqrt(sum((float(pa[k]) - float(pb[k])) ** 2 for k in range(3)))
            size_diff = max(abs(float(sa[k]) - float(sb[k])) for k in range(3)) if len(sa) >= 3 and len(sb) >= 3 else 999.0
            if dist <= 0.08 and size_diff <= 0.05:
                duplicate_pairs.append(
                    {
                        "component_a_id": id_a,
                        "component_b_id": str(cb.get("id") or f"idx_{j}"),
                        "category": cat_a,
                        "centroid_distance_mm": round(dist * 1000.0, 2),
                    }
                )

        # Disconnected host/parent check
        univ = ca.get("universal") if isinstance(ca.get("universal"), dict) else {}
        conns = univ.get("connections") if isinstance(univ.get("connections"), dict) else {}
        constr = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}
        host_id = conns.get("host_component_id")
        parent_id = ca.get("parent_id") or constr.get("parent_id")
        if host_id and str(host_id) not in by_id:
            disconnected_components.append(
                {
                    "component_id": id_a,
                    "reason": f"Missing host_component_id '{host_id}'",
                }
            )
        elif parent_id and str(parent_id) not in by_id:
            disconnected_components.append(
                {
                    "component_id": id_a,
                    "reason": f"Missing parent_id '{parent_id}'",
                }
            )

        # Maintenance clearance overlap check (if component specifies maintenance_clearance_m)
        geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
        mc = geom.get("maintenance_clearance_m")
        if isinstance(mc, (list, tuple)) and len(mc) >= 3:
            need_y = float(mc[1])
            for j, cb in enumerate(comp_list):
                if j == i:
                    continue
                pb = (cb.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
                dx = abs(float(pa[0]) - float(pb[0]))
                dy = abs(float(pa[1]) - float(pb[1]))
                dz = abs(float(pa[2]) - float(pb[2]))
                if dx < 0.8 and dy < max(0.4, need_y) and dz < 1.2 and str(cb.get("category") or "") in ("wall", "column", "mep_equipment"):
                    maintenance_violations.append(
                        {
                            "equipment_id": id_a,
                            "blocking_id": str(cb.get("id")),
                            "required_clearance_m": need_y,
                        }
                    )

    hard_clashes = int((base_clash.get("summary") or {}).get("hard_clashes") or 0)
    passed = hard_clashes == 0 and len(duplicate_pairs) == 0 and len(disconnected_components) == 0
    return {
        "passed": passed,
        "summary": {
            **(base_clash.get("summary") or {}),
            "duplicate_count": len(duplicate_pairs),
            "disconnected_count": len(disconnected_components),
            "maintenance_violation_count": len(maintenance_violations),
        },
        "clash_issues": base_clash.get("issues") or [],
        "duplicate_pairs": duplicate_pairs,
        "disconnected_components": disconnected_components,
        "maintenance_violations": maintenance_violations,
    }


# =============================================================================
# 9.4 4D CONSTRUCTION SEQUENCING & TIME-LINKED BOQ
# =============================================================================


def _infer_stage_for_component(comp: dict[str, Any]) -> tuple[str, int, int, list[str]]:
    cat = str(comp.get("category") or "").lower()
    name = str(comp.get("name") or "").lower()
    tokens = f"{cat} {name}"
    for stage_id, kws, st_day, dur, preds in STAGE_SEQUENCE_DEFAULTS:
        if any(k in tokens for k in kws):
            return stage_id, st_day, dur, list(preds)
    return "stage_3_primary_frame", 25, 20, ["stage_2_foundations"]


def build_4d_construction_schedule(
    components: list[dict[str, Any]],
    *,
    simulation_day: int | None = None,
    jurisdiction: str = "IN",
) -> dict[str, Any]:
    """Build dependency-aware 4D schedule, visibility states, and time-linked BOQ/cost S-curve."""
    tasks: list[dict[str, Any]] = []
    stage_buckets: dict[str, list[dict[str, Any]]] = {}
    raw_total_usd = 0.0
    raw_total_local = 0.0
    unpriced_task_count = 0
    currency = "INR"

    for comp in components:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or "")
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        constr = univ.get("construction") if isinstance(univ.get("construction"), dict) else {}

        stage_id, def_start, def_dur, def_preds = _infer_stage_for_component(comp)
        install_day = int(constr["install_day"]) if constr.get("install_day") is not None else def_start
        dur_days = int(constr["duration_days"]) if constr.get("duration_days") is not None else def_dur
        removal_day = int(constr["removal_day"]) if constr.get("removal_day") is not None else None
        is_temp = bool(constr.get("is_temporary")) or "temporary" in str(comp.get("category") or "").lower()
        end_day = removal_day if removal_day is not None else install_day + dur_days

        rc = resolve_universal_component_cost(comp, jurisdiction=jurisdiction, apply_regional_multiplier=True)
        vol_m3 = float(rc.get("volume_m3") or 0.0)
        mass_kg = float(rc.get("mass_kg") or 0.0)
        raw_usd = rc.get("cost_usd")
        raw_local = rc.get("cost_local")
        is_unpriced = raw_usd is None or raw_local is None or rc.get("pricing_status") == "unknown"
        currency = str(rc.get("currency") or "INR")
        if is_unpriced:
            unpriced_task_count += 1
            cost_usd: float | None = None
            cost_local: float | None = None
            pricing_status = "unknown"
        else:
            cost_usd = float(raw_usd)
            cost_local = float(raw_local)
            raw_total_usd += cost_usd
            raw_total_local += cost_local
            pricing_status = str(rc.get("pricing_status") or "priced")

        task = {
            "component_id": cid,
            "name": comp.get("name"),
            "stage": str(constr.get("installation_stage") or stage_id),
            "is_temporary": is_temp,
            "install_day": install_day,
            "duration_days": dur_days,
            "completion_day": install_day + dur_days,
            "removal_day": removal_day,
            "end_day": end_day,
            "predecessors": constr.get("predecessor_ids") or def_preds,
            "volume_m3": round(vol_m3, 4),
            "mass_kg": round(mass_kg, 2),
            "cost_usd": round(cost_usd, 2) if cost_usd is not None else None,
            "cost_local": round(cost_local, 2) if cost_local is not None else None,
            "pricing_status": pricing_status,
            "_raw_cost_usd": cost_usd,
            "_raw_cost_local": cost_local,
        }
        tasks.append(task)
        stage_buckets.setdefault(task["stage"], []).append(task)

    max_day = max((t["end_day"] for t in tasks), default=30)
    eval_day = max(0, min(max_day, int(simulation_day if simulation_day is not None else max_day // 2)))

    visible_ids: list[str] = []
    active_ids: list[str] = []
    completed_ids: list[str] = []
    stripped_ids: list[str] = []
    completed_vol = 0.0
    completed_mass = 0.0
    completed_cost = 0.0
    completed_cost_local = 0.0
    total_vol = sum(t["volume_m3"] for t in tasks)
    total_mass = sum(t["mass_kg"] for t in tasks)
    total_cost = raw_total_usd

    for t in tasks:
        if eval_day < t["install_day"]:
            state = "pending"
            t.pop("_raw_cost_usd", None)
            t.pop("_raw_cost_local", None)
        elif t["is_temporary"] and t["removal_day"] is not None and eval_day > t["removal_day"]:
            state = "stripped"
            stripped_ids.append(t["component_id"])
            t.pop("_raw_cost_usd", None)
            t.pop("_raw_cost_local", None)
        elif eval_day <= t["completion_day"]:
            state = "active"
            visible_ids.append(t["component_id"])
            active_ids.append(t["component_id"])
            t.pop("_raw_cost_usd", None)
            t.pop("_raw_cost_local", None)
        else:
            state = "completed"
            visible_ids.append(t["component_id"])
            completed_ids.append(t["component_id"])
            completed_vol += t["volume_m3"]
            completed_mass += t["mass_kg"]
            c_usd = t.pop("_raw_cost_usd", None)
            c_local = t.pop("_raw_cost_local", None)
            if c_usd is not None:
                completed_cost += c_usd
            if c_local is not None:
                completed_cost_local += c_local
        t["state_at_day"] = state

    # Critical path (tasks driving max_day completion)
    critical_ids = [t["component_id"] for t in tasks if t["end_day"] >= max_day - 5]

    return {
        "simulation_day": eval_day,
        "total_duration_days": max_day,
        "task_count": len(tasks),
        "unpriced_task_count": unpriced_task_count,
        "critical_path_component_ids": critical_ids,
        "visibility_at_day": {
            "visible_component_ids": visible_ids,
            "active_component_ids": active_ids,
            "completed_component_ids": completed_ids,
            "stripped_temporary_ids": stripped_ids,
        },
        "time_linked_boq": {
            "jurisdiction": jurisdiction,
            "currency": currency,
            "planned_total_volume_m3": round(total_vol, 3),
            "completed_volume_m3": round(completed_vol, 3),
            "planned_total_mass_kg": round(total_mass, 2),
            "completed_mass_kg": round(completed_mass, 2),
            "planned_total_cost_usd": round(total_cost, 2),
            "completed_cost_usd": round(completed_cost, 2),
            "planned_total_cost_local": round(raw_total_local, 2),
            "completed_cost_local": round(completed_cost_local, 2),
            "unpriced_task_count": unpriced_task_count,
            "total_status": "PARTIAL_EXCLUSIONS" if unpriced_task_count > 0 else "COMPLETE",
            "earned_value_pct": round((completed_cost / total_cost) * 100.0, 2) if total_cost > 0 else 0.0,
        },
        "tasks": tasks,
    }


# =============================================================================
# 9.5 REALITY CAPTURE & DESIGN-VS-SURVEY DEVIATION + LOD 500 PROMOTION
# =============================================================================


class SurveyPointSample(BaseModel):
    point_id: str = "PT-1"
    x_m: float
    y_m: float
    z_m: float
    component_id: str | None = None


class RealityCaptureRequest(BaseModel):
    components: list[dict[str, Any]]
    survey_points: list[SurveyPointSample] = Field(min_length=1)
    tolerance_mm: float = Field(default=25.0, gt=0.5)
    loa_tier: Literal["LOA10", "LOA20", "LOA30", "LOA40", "LOA50"] | None = None
    element_criticality: Literal["critical", "secondary"] = "critical"
    measurement_source: str = "Terrestrial LiDAR / RTK-UAV Point Cloud"
    measurement_accuracy_mm: float = Field(default=6.0, gt=0.0)
    promote_verified_to_lod500: bool = True
    jurisdiction: str = "IN"
    soil_bearing_kpa: float | None = None
    wind_speed_ms: float | None = None
    seismic_zone: str | None = None
    gcp_rmse_m: float | None = None
    crs: str | None = None
    recheck_engineering_on_deviation: bool = True


def _euler_xyz_cols(rot_deg: list[float] | tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    rx, ry, rz = (math.radians(float(rot_deg[i])) if len(rot_deg) > i else 0.0 for i in range(3))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    c0 = (cz * cy, sz * cy, -sy)
    c1 = (cz * sy * sx - sz * cx, sz * sy * sx + cz * cx, cy * sx)
    c2 = (cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx)
    return c0, c1, c2


def _point_to_box_deviation_mm(pt: tuple[float, float, float], comp: dict[str, Any]) -> tuple[float, float, float, float]:
    tf = comp.get("transform") or {}
    pos = tf.get("position") or [0.0, 0.0, 0.0]
    rot_deg = tf.get("rotation_deg") or [0.0, 0.0, 0.0]
    geom = comp.get("geometry") or {}
    kind = str(geom.get("kind") or "box").lower()
    cx, cy, cz = float(pos[0]), float(pos[1]), float(pos[2])
    c0, c1, c2 = _euler_xyz_cols(rot_deg)

    def _to_world(v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            c0[0] * v[0] + c1[0] * v[1] + c2[0] * v[2],
            c0[1] * v[0] + c1[1] * v[1] + c2[1] * v[2],
            c0[2] * v[0] + c1[2] * v[1] + c2[2] * v[2],
        )

    def _to_local(w: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            c0[0] * w[0] + c0[1] * w[1] + c0[2] * w[2],
            c1[0] * w[0] + c1[1] * w[1] + c1[2] * w[2],
            c2[0] * w[0] + c2[1] * w[1] + c2[2] * w[2],
        )

    # Cylindrical surface distance for circular piers, piles, stay cables, pipes, and tunnel rings
    profile = str(((comp.get("universal") or {}).get("geometry") or {}).get("profile") or "").lower()
    is_cyl = kind in ("cylinder", "sweep") or profile in ("chs_tube", "cable_stay") or geom.get("radius_m") is not None
    if is_cyl and isinstance(geom.get("start"), (list, tuple)) and isinstance(geom.get("end"), (list, tuple)):
        s_w = _to_world((float(geom["start"][0]), float(geom["start"][1]), float(geom["start"][2])))
        e_w = _to_world((float(geom["end"][0]), float(geom["end"][1]), float(geom["end"][2])))
        ws = (s_w[0] + cx, s_w[1] + cy, s_w[2] + cz)
        we = (e_w[0] + cx, e_w[1] + cy, e_w[2] + cz)
        vx, vy, vz = we[0] - ws[0], we[1] - ws[1], we[2] - ws[2]
        seg_len = math.sqrt(vx * vx + vy * vy + vz * vz)
        radius = max(0.01, float(geom.get("radius_m") or ((geom.get("size") or [0.4])[0] * 0.5)))
        if seg_len > 1e-6:
            ux, uy, uz = vx / seg_len, vy / seg_len, vz / seg_len
            px, py, pz = pt[0] - ws[0], pt[1] - ws[1], pt[2] - ws[2]
            t = max(0.0, min(seg_len, px * ux + py * uy + pz * uz))
            rx, ry, rz = px - t * ux, py - t * uy, pz - t * uz
            r_perp = math.sqrt(rx * rx + ry * ry + rz * rz)
            scale_r = radius / r_perp if r_perp > radius else 1.0
            ax_x, ax_y, ax_z = ws[0] + t * ux, ws[1] + t * uy, ws[2] + t * uz
            close_x = ax_x + rx * scale_r
            close_y = ax_y + ry * scale_r
            close_z = ax_z + rz * scale_r
            dx_w, dy_w, dz_w = pt[0] - close_x, pt[1] - close_y, pt[2] - close_z
            dist_m = math.sqrt(dx_w * dx_w + dy_w * dy_w + dz_w * dz_w)
            return (round(dx_w * 1000.0, 2), round(dy_w * 1000.0, 2), round(dz_w * 1000.0, 2), round(dist_m * 1000.0, 2))

    # Local rotated frame transform for box, extrusion, or vertical/oriented cylinder size bounds
    p_loc = _to_local((pt[0] - cx, pt[1] - cy, pt[2] - cz))
    size = geom.get("size") or [1.0, 1.0, 1.0]
    hx = max(0.05, float(size[0]) * 0.5)
    hy = max(0.05, float(size[1]) * 0.5)
    hz = max(0.05, float(size[2]) * 0.5)

    if is_cyl:
        radius = max(hx, hy, float(geom.get("radius_m") or 0.05))
        r_perp = math.hypot(p_loc[0], p_loc[1])
        scale_r = radius / r_perp if r_perp > radius else 1.0
        cl_x, cl_y = p_loc[0] * scale_r, p_loc[1] * scale_r
        cl_z = max(-hz, min(hz, p_loc[2]))
        dl = (p_loc[0] - cl_x, p_loc[1] - cl_y, p_loc[2] - cl_z)
    else:
        cl_x = max(-hx, min(hx, p_loc[0]))
        cl_y = max(-hy, min(hy, p_loc[1]))
        cl_z = max(-hz, min(hz, p_loc[2]))
        dl = (p_loc[0] - cl_x, p_loc[1] - cl_y, p_loc[2] - cl_z)

    dw = _to_world(dl)
    dist_m = math.sqrt(dw[0] * dw[0] + dw[1] * dw[1] + dw[2] * dw[2])
    return (
        round(dw[0] * 1000.0, 2),
        round(dw[1] * 1000.0, 2),
        round(dw[2] * 1000.0, 2),
        round(dist_m * 1000.0, 2),
    )


def analyze_reality_capture_deviation(req: RealityCaptureRequest) -> dict[str, Any]:
    """Compare as-built survey/LiDAR points against design BIM elements, emit RFIs, & gate LOD 500."""
    comps = deepcopy(req.components)
    by_id = {str(c.get("id") or ""): c for c in comps if isinstance(c, dict) and c.get("id")}

    # Resolve USIBD LOA v3.1 target tolerance (95%-confidence band)
    target_loa = req.loa_tier or ("LOA30" if req.element_criticality == "critical" else "LOA20")
    loa_band = USIBD_LOA_V31_BANDS_MM.get(target_loa)
    if loa_band and loa_band["max_mm"] is not None and "tolerance_mm" not in req.model_fields_set:
        effective_tol_mm = float(loa_band["max_mm"])
    else:
        effective_tol_mm = float(req.tolerance_mm)

    point_reports: list[dict[str, Any]] = []
    comp_max_dev: dict[str, float] = {}
    comp_shift_m: dict[str, tuple[float, float, float]] = {}
    sq_devs: list[float] = []
    all_devs: list[float] = []
    out_of_tolerance: list[dict[str, Any]] = []
    rfi_issues: list[dict[str, Any]] = []

    for pt in req.survey_points:
        target = by_id.get(pt.component_id) if pt.component_id else None
        if target is None and comps:
            best_comp = None
            best_d = 1e12
            for c in comps:
                _, _, _, d_mm = _point_to_box_deviation_mm((pt.x_m, pt.y_m, pt.z_m), c)
                if d_mm < best_d:
                    best_d = d_mm
                    best_comp = c
            target = best_comp
        if target is None:
            continue

        tid = str(target.get("id") or "")
        dx_mm, dy_mm, dz_mm, dev_mm = _point_to_box_deviation_mm((pt.x_m, pt.y_m, pt.z_m), target)
        within = dev_mm <= effective_tol_mm
        sq_devs.append(dev_mm * dev_mm)
        all_devs.append(dev_mm)
        if dev_mm >= comp_max_dev.get(tid, -1.0):
            comp_max_dev[tid] = dev_mm
            comp_shift_m[tid] = (dx_mm / 1000.0, dy_mm / 1000.0, dz_mm / 1000.0)

        rec = {
            "point_id": pt.point_id,
            "matched_component_id": tid,
            "dx_mm": dx_mm,
            "dy_mm": dy_mm,
            "dz_mm": dz_mm,
            "deviation_mm": dev_mm,
            "within_tolerance": within,
            "achieved_loa": classify_usibd_loa(dev_mm),
        }
        point_reports.append(rec)
        if not within:
            out_of_tolerance.append(rec)
            rfi_issues.append(
                {
                    "id": f"rfi-dev-{pt.point_id}",
                    "clash_key": f"asbuilt-{tid}-{pt.point_id}",
                    "title": f"As-Built Deviation {dev_mm:.1f}mm > {effective_tol_mm:.1f}mm on {tid}",
                    "description": (
                        f"Survey point {pt.point_id} ({req.measurement_source}) measured "
                        f"delta=({dx_mm:.1f}, {dy_mm:.1f}, {dz_mm:.1f}) mm on component {tid}."
                    ),
                    "clash_type": "manual",
                    "severity": "critical" if dev_mm > effective_tol_mm * 2.0 else "warning",
                    "centroid_xyz": [pt.x_m, pt.y_m, pt.z_m],
                    "component_id": tid,
                }
            )

    # Deviation-to-engineering re-check loop: apply measured eccentricity to deviated members & check safety
    blocked_lod500_ids: set[str] = {str(r["matched_component_id"]) for r in out_of_tolerance}
    engineering_recheck: dict[str, Any] = {
        "performed": False,
        "passed": True,
        "failed_disciplines": [],
        "blocked_lod500_ids": sorted(blocked_lod500_ids),
        "gcp_rmse_m": req.gcp_rmse_m,
        "crs": req.crs,
    }
    if req.recheck_engineering_on_deviation and out_of_tolerance:
        try:
            from app.services.design.engineering_platform import ProjectEngineeringBrief, evaluate_project_engineering
            from app.services.design.structural_analysis_adapter import analyze_universal_structure

            brief = ProjectEngineeringBrief(
                jurisdiction=req.jurisdiction if req.jurisdiction in ("IN", "US", "EU", "UK") else "IN",
                soil_bearing_kpa=req.soil_bearing_kpa,
                wind_speed_ms=req.wind_speed_ms,
                seismic_zone=req.seismic_zone,
            )
            doc_base = {"components": comps, "origin": {"crs": req.crs} if req.crs else {}}
            base_eval = evaluate_project_engineering(doc_base, brief)

            shifted_comps = deepcopy(comps)
            for sc in shifted_comps:
                sc_id = str(sc.get("id") or "")
                if sc_id in blocked_lod500_ids and sc_id in comp_shift_m:
                    sx_m, sy_m, sz_m = comp_shift_m[sc_id]
                    tf = sc.setdefault("transform", {})
                    pos = list(tf.get("position") or [0.0, 0.0, 0.0])
                    tf["position"] = [pos[0] + sx_m, pos[1] + sy_m, pos[2] + sz_m]
                    ug = (sc.get("universal") or {}).get("geometry")
                    if isinstance(ug, dict) and ug.get("start_pt_m") and ug.get("end_pt_m"):
                        sp, ep = ug["start_pt_m"], ug["end_pt_m"]
                        ug["start_pt_m"] = (sp[0] + sx_m, sp[1] + sy_m, sp[2] + sz_m)
                        ug["end_pt_m"] = (ep[0] + sx_m, ep[1] + sy_m, ep[2] + sz_m)

            shifted_doc = {"components": shifted_comps, "origin": {"crs": req.crs} if req.crs else {}}
            shifted_eval = evaluate_project_engineering(shifted_doc, brief)

            # Inspect individual member utilization failures on shifted geometry
            str_shifted = analyze_universal_structure(shifted_comps, annotate_components=False)
            failing_members = {
                cid
                for cid, chk in (str_shifted.get("codeChecks") or {}).items()
                if not chk.get("passed", True)
            }
            failed_discs = [c["discipline"] for c in shifted_eval.get("calculations") or [] if c.get("status") == "FAIL"]
            base_failed_discs = {c["discipline"] for c in base_eval.get("calculations") or [] if c.get("status") == "FAIL"}
            newly_failed = [d for d in failed_discs if d not in base_failed_discs]

            blocked_lod500_ids.update(failing_members)
            if newly_failed:
                # Newly failed structural/foundation discipline under as-built shift blocks LOD 500 across surveyed items
                blocked_lod500_ids.update(comp_max_dev.keys())

            recheck_ok = (len(newly_failed) == 0) and not any(
                cid in comp_max_dev and max_dev <= effective_tol_mm and cid in failing_members
                for cid, max_dev in comp_max_dev.items()
            )
            engineering_recheck.update(
                performed=True,
                passed=recheck_ok,
                failed_disciplines=failed_discs,
                newly_failed_disciplines=newly_failed,
                failing_member_ids=sorted(failing_members),
                blocked_lod500_ids=sorted(blocked_lod500_ids),
            )
            if not recheck_ok:
                rfi_issues.append(
                    {
                        "id": "rfi-asbuilt-eng-recheck",
                        "clash_key": "asbuilt-eng-recheck-fail",
                        "title": "As-Built Deviation Failed Engineering Re-Check (LOD 500 Blocked)",
                        "description": (
                            f"As-built eccentricity caused failures in {', '.join(newly_failed or failed_discs)}. "
                            f"Blocked LOD 500 certification for {len(blocked_lod500_ids)} component(s)."
                        ),
                        "clash_type": "manual",
                        "severity": "critical",
                        "centroid_xyz": [0.0, 0.0, 0.0],
                    }
                )
        except Exception as exc:
            logger.exception("Engineering deviation re-check failed during analyze_reality_capture_deviation")
            engineering_recheck.update(
                performed=True,
                passed=False,
                error=str(exc),
                warning=f"Engineering deviation re-check failed: {exc}",
            )
            rfi_issues.append(
                {
                    "id": "rfi-asbuilt-eng-recheck-error",
                    "clash_key": "asbuilt-eng-recheck-error",
                    "title": "As-Built Engineering Re-Check Warning",
                    "description": f"Engineering deviation re-check failed during reality capture audit: {exc}",
                    "clash_type": "manual",
                    "severity": "warning",
                    "centroid_xyz": [0.0, 0.0, 0.0],
                }
            )

    verified_lod500_ids: list[str] = []
    if req.promote_verified_to_lod500:
        for cid, max_dev in comp_max_dev.items():
            if max_dev <= effective_tol_mm and cid in by_id and cid not in blocked_lod500_ids:
                comp = by_id[cid]
                univ = comp.setdefault("universal", {})
                bim = univ.setdefault("bim", {})
                bim["achieved_lod"] = 500
                bim["verified_accuracy_mm"] = req.measurement_accuracy_mm
                bim["measurement_source"] = req.measurement_source
                bim_props = bim.setdefault("properties", {})
                bim_props["usibd_loa"] = classify_usibd_loa(max_dev)
                if req.gcp_rmse_m is not None:
                    bim_props["gcp_rmse_m"] = req.gcp_rmse_m
                if req.crs:
                    bim_props["crs"] = req.crs
                    u_geom = univ.setdefault("geometry", {})
                    if isinstance(u_geom, dict) and u_geom.get("crs") is None:
                        u_geom["crs"] = req.crs
                verified_lod500_ids.append(cid)

    rms_mm = math.sqrt(sum(sq_devs) / len(sq_devs)) if sq_devs else 0.0
    max_dev_mm = max(comp_max_dev.values(), default=0.0)
    sorted_devs = sorted(all_devs)
    if sorted_devs:
        p95_idx = min(len(sorted_devs) - 1, max(0, math.ceil(0.95 * len(sorted_devs)) - 1))
        p95_dev_mm = sorted_devs[p95_idx]
    else:
        p95_dev_mm = 0.0
    achieved_loa = classify_usibd_loa(p95_dev_mm)
    target_loa_effective = req.loa_tier or ("LOA30" if req.element_criticality == "critical" else "LOA20")
    target_band = USIBD_LOA_V31_BANDS_MM[target_loa_effective]
    instrument_within_band = (
        target_band["max_mm"] is None or req.measurement_accuracy_mm <= float(target_band["max_mm"])
    )
    usibd_loa_summary = {
        "standard": "USIBD LOA v3.1",
        "confidence": "95%",
        "element_criticality": req.element_criticality,
        "target_loa": target_loa_effective,
        "target_band_mm": {"min_mm": target_band["min_mm"], "max_mm": target_band["max_mm"]},
        "achieved_loa": achieved_loa,
        "p95_deviation_mm": round(p95_dev_mm, 3),
        "measurement_accuracy_mm": req.measurement_accuracy_mm,
        "instrument_supports_target_loa": instrument_within_band,
        "bands": USIBD_LOA_V31_BANDS_MM,
    }
    return {
        "measurement_source": req.measurement_source,
        "measurement_accuracy_mm": req.measurement_accuracy_mm,
        "gcp_rmse_m": req.gcp_rmse_m,
        "crs": req.crs,
        "tolerance_mm": effective_tol_mm,
        "usibd_loa": usibd_loa_summary,
        "point_count": len(point_reports),
        "rms_deviation_mm": round(rms_mm, 3),
        "max_deviation_mm": round(max_dev_mm, 3),
        "out_of_tolerance_count": len(out_of_tolerance),
        "out_of_tolerance_points": out_of_tolerance,
        "rfi_issues": rfi_issues,
        "engineering_recheck": engineering_recheck,
        "verified_lod500_component_ids": verified_lod500_ids,
        "point_reports": point_reports,
        "components": comps,
    }
