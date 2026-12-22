"""Surgical area/component patching and local civil feature insertion for saved 3D ModelRevisions."""

from __future__ import annotations

import copy
import math
from typing import Any
from uuid import uuid4

from app.db.models import ModelRevision
from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.catalog_identity import ensure_component_identity


def _matches_zone(comp: dict[str, Any], *, ids: set[str], category: str | None, name_contains: str | None, zone_bounds: dict[str, float] | None) -> bool:
    if ids and str(comp.get("id") or "") not in ids:
        return False
    if category:
        if str(comp.get("category") or "").lower() != category.lower():
            return False
    if name_contains:
        hay = f"{comp.get('name') or ''} {comp.get('id') or ''} {comp.get('category') or ''}".lower()
        if name_contains.lower() not in hay:
            return False
    if zone_bounds:
        pos = (comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        if zone_bounds.get("min_x") is not None and px < float(zone_bounds["min_x"]):
            return False
        if zone_bounds.get("max_x") is not None and px > float(zone_bounds["max_x"]):
            return False
        if zone_bounds.get("min_y") is not None and py < float(zone_bounds["min_y"]):
            return False
        if zone_bounds.get("max_y") is not None and py > float(zone_bounds["max_y"]):
            return False
        if zone_bounds.get("min_z") is not None and pz < float(zone_bounds["min_z"]):
            return False
        if zone_bounds.get("max_z") is not None and pz > float(zone_bounds["max_z"]):
            return False
    return True


def apply_zone_patch(
    db: Any,
    project: Any,
    rev: ModelRevision,
    *,
    component_ids: list[str] | None = None,
    category: str | None = None,
    name_contains: str | None = None,
    zone_bounds: dict[str, float] | None = None,
    translate_m: list[float] | None = None,
    scale_size: list[float] | None = None,
    set_size_m: list[float] | None = None,
    set_color: str | None = None,
    set_material_name: str | None = None,
    set_visibility: bool | None = None,
    delete_matched: bool = False,
    patch_summary: str = "",
    actor_id: int | None = None,
) -> dict[str, Any]:
    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")
    ids = {str(i) for i in (component_ids or []) if str(i).strip()}
    if not (ids or category or name_contains or zone_bounds):
        raise ValueError("Specify component_ids, category, name_contains, or zone_bounds to target a specific area.")

    doc = copy.deepcopy(rev.document_json)
    comps: list[dict[str, Any]] = list(doc.get("components") or [])
    matched_indices: list[int] = []
    for idx, comp in enumerate(comps):
        if comp.get("locked"):
            continue
        if _matches_zone(comp, ids=ids, category=category, name_contains=name_contains, zone_bounds=zone_bounds):
            matched_indices.append(idx)

    if not matched_indices:
        raise ValueError("No unlocked components matched the requested selection or zone filter.")
    if len(matched_indices) > 250:
        raise ValueError(f"Zone filter matched {len(matched_indices)} components (max 250 per surgical patch). Narrow the selection.")

    affected_ids: list[str] = []
    if delete_matched:
        matched_set = set(matched_indices)
        affected_ids = [str(comps[i].get("id") or "") for i in matched_indices]
        doc["components"] = [c for i, c in enumerate(comps) if i not in matched_set]
    else:
        for idx in matched_indices:
            comp = comps[idx]
            affected_ids.append(str(comp.get("id") or ""))
            tr = comp.setdefault("transform", {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
            if translate_m is not None:
                pos = tr.get("position") or [0.0, 0.0, 0.0]
                tr["position"] = [
                    round(float(pos[0]) + float(translate_m[0]), 4),
                    round(float(pos[1]) + float(translate_m[1]), 4),
                    round(float(pos[2]) + float(translate_m[2]), 4),
                ]
            geom = comp.get("geometry") or {}
            if set_size_m is not None and geom.get("kind") == "box":
                geom["size"] = [max(0.05, round(float(v), 4)) for v in set_size_m]
            elif scale_size is not None:
                if geom.get("kind") == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
                    geom["size"] = [
                        max(0.05, round(float(geom["size"][i]) * float(scale_size[i]), 4))
                        for i in range(3)
                    ]
                elif geom.get("kind") == "cylinder":
                    if "radius" in geom:
                        geom["radius"] = max(0.05, round(float(geom["radius"]) * float(scale_size[0]), 4))
                    if "height" in geom:
                        geom["height"] = max(0.05, round(float(geom["height"]) * float(scale_size[2]), 4))
                else:
                    sc = tr.get("scale") or [1.0, 1.0, 1.0]
                    tr["scale"] = [max(0.05, round(float(sc[i]) * float(scale_size[i]), 4)) for i in range(3)]
            if set_color is not None or set_material_name is not None:
                mat = comp.setdefault("material", {"name": "Concrete", "color": "#cbd5e1", "roughness": 0.72, "metalness": 0.08})
                if set_color is not None:
                    mat["color"] = set_color
                if set_material_name is not None:
                    mat["name"] = set_material_name
            if set_visibility is not None:
                comp["visible"] = bool(set_visibility)
        doc["components"] = comps

    meta = doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append({
        "type": "zone_patch",
        "parentRevisionId": rev.id,
        "summary": patch_summary or ("Deleted matched zone components" if delete_matched else "Patched matched zone components"),
        "affectedCount": len(affected_ids),
        "affectedIds": affected_ids[:40],
    })
    meta["surgical_patches"] = history[-20:]

    from app.services.pipeline.command_service import ProjectCommandService
    doc.setdefault("units", getattr(project, "units", None) or "metric")
    doc.setdefault("origin", {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0})
    new_rev = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=rev.design_scenario_id,
        actor_id=actor_id,
        document=doc,
        source="manual_edit",
        action="apply_zone_patch",
        prompt=patch_summary or None,
        allow_in_collaborative_mode=True,
        normalize_document=True,
        validate_doc=False,
        bim_qa_mode="warn",
        commit=True,
    ).revision
    db.refresh(new_rev)
    return {
        "kind": "model_updated",
        "operation": "patch_selected_zone",
        "projectId": project.id,
        "scenarioId": rev.design_scenario_id,
        "revisionId": new_rev.id,
        "revisionNumber": new_rev.revision_number,
        "affectedCount": len(affected_ids),
        "affectedComponentIds": affected_ids[:25],
        "deleted": delete_matched,
        "summary": patch_summary or f"Updated {len(affected_ids)} component(s) in revision {new_rev.revision_number}.",
    }


def _box_component(
    comp_id: str,
    name: str,
    category: str,
    size: list[float],
    position: list[float],
    rotation_deg: list[float],
    color: str,
    material_name: str,
    roughness: float = 0.72,
    metalness: float = 0.1,
    feature_tag: str = "",
) -> dict[str, Any]:
    return ensure_component_identity(
        {
            "id": comp_id,
            "parent_id": None,
            "name": name,
            "category": category,
            "visible": True,
            "locked": False,
            "geometry": {"kind": "box", "size": [round(float(v), 3) for v in size]},
            "transform": {
                "position": [round(float(v), 3) for v in position],
                "rotation_deg": [round(float(v), 2) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {"name": material_name, "color": color, "roughness": roughness, "metalness": metalness},
            "quantity": {"included": True},
            "metadata": {"source": "assistant_surgical_feature", "feature": feature_tag},
        },
        in_place=True,
    )


def _cyl_component(
    comp_id: str,
    name: str,
    category: str,
    radius: float,
    height: float,
    position: list[float],
    color: str,
    material_name: str,
    feature_tag: str = "",
) -> dict[str, Any]:
    r_val = round(float(radius), 3)
    h_val = round(float(height), 3)
    return ensure_component_identity(
        {
            "id": comp_id,
            "parent_id": None,
            "name": name,
            "category": category,
            "visible": True,
            "locked": False,
            "geometry": {
                "kind": "cylinder",
                "radius_m": r_val,
                "start": [0.0, 0.0, round(-h_val / 2.0, 3)],
                "end": [0.0, 0.0, round(h_val / 2.0, 3)],
            },
            "transform": {
                "position": [round(float(v), 3) for v in position],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {"name": material_name, "color": color, "roughness": 0.74, "metalness": 0.08},
            "quantity": {"included": True},
            "metadata": {"source": "assistant_surgical_feature", "feature": feature_tag},
        },
        in_place=True,
    )


def _local_offset(cx: float, cy: float, cz: float, lx: float, ly: float, lz: float, yaw_deg: float) -> list[float]:
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    return [cx + lx * c - ly * s, cy + lx * s + ly * c, cz + lz]


def add_civil_feature(
    db: Any,
    project: Any,
    rev: ModelRevision,
    *,
    feature_type: str,
    position: list[float],
    length_m: float = 16.0,
    width_m: float = 4.0,
    height_m: float = 4.5,
    yaw_deg: float = 0.0,
    label: str = "",
    actor_id: int | None = None,
) -> dict[str, Any]:
    if not rev or not isinstance(rev.document_json, dict):
        raise ValueError("No saved 3D model revision exists yet. Generate a 3D model first.")

    doc = copy.deepcopy(rev.document_json)
    comps: list[dict[str, Any]] = list(doc.get("components") or [])
    cx, cy, cz = float(position[0]), float(position[1]), float(position[2])
    tag = f"{feature_type}-{uuid4().hex[:6]}"
    title = label.strip() or feature_type.replace("_", " ").title()
    added: list[dict[str, Any]] = []

    if feature_type == "retaining_wall":
        stem_t = max(0.35, min(1.2, height_m * 0.11))
        base_w = max(width_m, height_m * 0.65)
        added.append(_box_component(f"{tag}-base", f"{title} Base Slab", "foundations", [length_m, base_w, 0.65], _local_offset(cx, cy, cz, 0, 0, -0.325, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M30 Foundation", feature_tag=tag))
        added.append(_box_component(f"{tag}-stem", f"{title} RCC Stem", "concrete", [length_m, stem_t, height_m], _local_offset(cx, cy, cz, 0, -base_w * 0.18, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Stem", feature_tag=tag))
        added.append(_box_component(f"{tag}-coping", f"{title} Coping Barrier", "barriers", [length_m, stem_t + 0.25, 0.45], _local_offset(cx, cy, cz, 0, -base_w * 0.18, height_m + 0.225, yaw_deg), [0, 0, yaw_deg], "#e2e8f0", "Precast Coping", feature_tag=tag))
        rib_count = max(2, min(12, int(round(length_m / 4.0)) + 1))
        for i in range(rib_count):
            lx = -length_m / 2 + (length_m * i / max(1, rib_count - 1))
            added.append(_box_component(f"{tag}-rib-{i+1}", f"{title} Counterfort {i+1}", "concrete", [0.4, base_w * 0.55, height_m * 0.85], _local_offset(cx, cy, cz, lx, base_w * 0.14, height_m * 0.425, yaw_deg), [0, 0, yaw_deg], "#b8c5d6", "RCC Counterfort", feature_tag=tag))
    elif feature_type == "pedestrian_ramp":
        pitch_deg = -math.degrees(math.atan2(height_m, max(4.0, length_m)))
        slope_len = math.hypot(length_m, height_m)
        added.append(_box_component(f"{tag}-deck", f"{title} Sloped Deck", "ramps", [slope_len, width_m, 0.35], _local_offset(cx, cy, cz, 0, 0, height_m / 2, yaw_deg), [0, pitch_deg, yaw_deg], "#cbd5e1", "RCC Ramp Deck", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + 0.12), ("right", width_m / 2 - 0.12)):
            added.append(_box_component(f"{tag}-rail-{side}", f"{title} {side.title()} Railing", "railings", [slope_len, 0.12, 1.1], _local_offset(cx, cy, cz, 0, sy, height_m / 2 + 0.65, yaw_deg), [0, pitch_deg, yaw_deg], "#475569", "Galvanized Steel Railing", roughness=0.45, metalness=0.6, feature_tag=tag))
        added.append(_box_component(f"{tag}-pier-mid", f"{title} Mid Support Pier", "piers", [0.6, max(1.2, width_m * 0.7), max(1.0, height_m * 0.5)], _local_offset(cx, cy, cz, 0, 0, height_m * 0.25, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC Support Pier", feature_tag=tag))
    elif feature_type == "box_culvert":
        wall_t = 0.4
        added.append(_box_component(f"{tag}-bottom", f"{title} Invert Slab", "foundations", [length_m, width_m, wall_t], _local_offset(cx, cy, cz, 0, 0, wall_t / 2, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M35 Invert", feature_tag=tag))
        added.append(_box_component(f"{tag}-top", f"{title} Top Deck Slab", "deck", [length_m, width_m, wall_t + 0.1], _local_offset(cx, cy, cz, 0, 0, height_m - wall_t / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Culvert Deck", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + wall_t / 2), ("center", 0.0), ("right", width_m / 2 - wall_t / 2)):
            added.append(_box_component(f"{tag}-wall-{side}", f"{title} {side.title()} Cell Wall", "concrete", [length_m, wall_t, max(0.8, height_m - wall_t)], _local_offset(cx, cy, cz, 0, sy, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#b8c5d6", "RCC Cell Wall", feature_tag=tag))
    elif feature_type == "pier_bent":
        cap_w = max(width_m, 8.0)
        added.append(_box_component(f"{tag}-pilecap", f"{title} Pile Cap", "pile_caps", [3.6, cap_w * 0.78, 1.4], _local_offset(cx, cy, cz, 0, 0, -0.7, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC M40 Pile Cap", feature_tag=tag))
        for px in (-1.1, 1.1):
            for py in (-cap_w * 0.24, cap_w * 0.24):
                added.append(_cyl_component(f"{tag}-pile-{px:+.1f}-{py:+.1f}", f"{title} Bored Pile", "piles", 0.55, 9.0, _local_offset(cx, cy, cz, px, py, -5.9, yaw_deg), "#64748b", "Bored RCC Pile", feature_tag=tag))
        for idx, py in enumerate((-cap_w * 0.22, cap_w * 0.22)):
            added.append(_cyl_component(f"{tag}-col-{idx+1}", f"{title} Pier Column {idx+1}", "piers", 0.75, height_m, _local_offset(cx, cy, cz, 0, py, height_m / 2, yaw_deg), "#cbd5e1", "RCC M40 Pier", feature_tag=tag))
        added.append(_box_component(f"{tag}-cap", f"{title} Hammerhead Cap", "pier_caps", [2.2, cap_w, 1.35], _local_offset(cx, cy, cz, 0, 0, height_m + 0.675, yaw_deg), [0, 0, yaw_deg], "#dbe4ee", "PT Pier Cap", feature_tag=tag))
    elif feature_type == "solar_canopy":
        added.append(_box_component(f"{tag}-array", f"{title} Photovoltaic Deck", "roof", [length_m, width_m, 0.18], _local_offset(cx, cy, cz, 0, 0, height_m, yaw_deg), [8.0, 0, yaw_deg], "#1e3a5f", "Monocrystalline PV Panel", roughness=0.25, metalness=0.55, feature_tag=tag))
        for sx in (-length_m * 0.38, length_m * 0.38):
            for sy in (-width_m * 0.35, width_m * 0.35):
                added.append(_box_component(f"{tag}-post-{sx:+.1f}-{sy:+.1f}", f"{title} Steel Column", "steel", [0.3, 0.3, height_m], _local_offset(cx, cy, cz, sx, sy, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#475569", "Structural Steel E350", roughness=0.42, metalness=0.72, feature_tag=tag))
    elif feature_type == "stair_tower":
        added.append(_box_component(f"{tag}-core", f"{title} Shear Core Shaft", "shear_core", [length_m, width_m, height_m], _local_offset(cx, cy, cz, 0, 0, height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC M35 Core Wall", feature_tag=tag))
        added.append(_box_component(f"{tag}-bulkhead", f"{title} Roof Bulkhead", "roof", [length_m + 0.4, width_m + 0.4, 1.8], _local_offset(cx, cy, cz, 0, 0, height_m + 0.9, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "RCC Bulkhead", feature_tag=tag))
    elif feature_type == "drainage_channel":
        added.append(_box_component(f"{tag}-bed", f"{title} Channel Invert", "subsurface", [length_m, width_m, 0.28], _local_offset(cx, cy, cz, 0, 0, -height_m + 0.14, yaw_deg), [0, 0, yaw_deg], "#94a3b8", "Lined Concrete Invert", feature_tag=tag))
        for side, sy in (("left", -width_m / 2 + 0.14), ("right", width_m / 2 - 0.14)):
            added.append(_box_component(f"{tag}-wall-{side}", f"{title} {side.title()} Curb Wall", "concrete", [length_m, 0.28, height_m], _local_offset(cx, cy, cz, 0, sy, -height_m / 2, yaw_deg), [0, 0, yaw_deg], "#cbd5e1", "RCC Drain Wall", feature_tag=tag))
    else:  # canopy_shelter
        added.append(_box_component(f"{tag}-roof", f"{title} Canopy Roof", "roof", [length_m, width_m, 0.28], _local_offset(cx, cy, cz, 0, 0, height_m, yaw_deg), [0, 0, yaw_deg], "#0f766e", "Architectural Canopy", roughness=0.35, metalness=0.45, feature_tag=tag))
        for sx in (-length_m * 0.4, length_m * 0.4):
            for sy in (-width_m * 0.38, width_m * 0.38):
                added.append(_cyl_component(f"{tag}-col-{sx:+.1f}-{sy:+.1f}", f"{title} Canopy Column", "columns", 0.22, height_m, _local_offset(cx, cy, cz, sx, sy, height_m / 2, yaw_deg), "#475569", "Steel SHS Column", feature_tag=tag))

    comps.extend(added)
    doc["components"] = comps
    enforce_pre_save_bim_qa(
        {"components": added, "project_type": getattr(project, "project_type", None)},
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
    )
    enforce_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=False,
        check_clashes=True,
        check_rebar=True,
    )
    meta = doc.setdefault("metadata", {})
    history = list(meta.get("surgical_patches") or [])
    history.append({
        "type": "add_local_civil_feature",
        "featureType": feature_type,
        "parentRevisionId": rev.id,
        "addedCount": len(added),
        "addedIds": [c["id"] for c in added],
    })
    meta["surgical_patches"] = history[-20:]

    from app.services.pipeline.command_service import ProjectCommandService
    doc.setdefault("units", getattr(project, "units", None) or "metric")
    doc.setdefault("origin", {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0})
    new_rev = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=rev.design_scenario_id,
        actor_id=actor_id,
        document=doc,
        source="manual_edit",
        action="add_civil_feature",
        prompt=f"Add {title}",
        allow_in_collaborative_mode=True,
        normalize_document=True,
        validate_doc=False,
        bim_qa_mode="none",
        qa_bypass_reason="pre_validated_in_add_civil_feature",
        commit=True,
    ).revision
    db.refresh(new_rev)
    return {
        "kind": "model_updated",
        "operation": "add_local_civil_feature",
        "featureType": feature_type,
        "projectId": project.id,
        "scenarioId": rev.design_scenario_id,
        "revisionId": new_rev.id,
        "revisionNumber": new_rev.revision_number,
        "addedCount": len(added),
        "addedComponentIds": [c["id"] for c in added],
        "summary": f"Added {title} ({len(added)} components) at [{round(cx,1)}, {round(cy,1)}, {round(cz,1)}] m in revision {new_rev.revision_number}.",
    }
