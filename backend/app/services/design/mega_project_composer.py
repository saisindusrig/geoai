"""Federated Multi-Zone Mega-Project Composer (LOD 350-400).

Composes extreme / complex multi-structure civil & architectural projects (up to 12
coordinated zones and 3,500 Universal Component Library parts) into a single
verified 3D `ModelRevision` with:
  - Hybrid Master Catalog (`generate_master_structure`, 476 civil/infra assemblies)
    AND custom 12-DOF FEA-verified `UniversalStructureBlueprint` zones
  - Rigid ENU translation + yaw rotation across positions, centerlines, and shell_grids
  - Automatic cross-zone overlap separation (when not explicitly linked)
  - 6-gate Pre-Save BIM QA Gate (`strict_catalog_identity=True`), unified 5-tier BOQ,
    progressive 0->100% build stages, and verified watertight GLB publication
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    DesignScenario,
    GeneratedFile,
    ModelPlacement,
    ModelRevision,
    QuantityEstimate,
)
from app.domain.universal_blueprint import (
    PRELIMINARY_ENGINEERING_DISCLAIMER,
    UniversalStructureBlueprint,
)
from app.services.design.bim_qa_gate import (
    enforce_pre_save_bim_qa,
    evaluate_pre_save_bim_qa,
)
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
)
from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint
from app.services.design.finalization_pipeline import (
    _publish_verified,
    _resolve_private_store,
    validate_generated_glb,
)
from app.services.design.master_build_pipeline import (
    _resolve_project_site_context,
    build_0_to_100_stages,
    normalize_components_for_layers,
)
from app.services.design.semantic_intent import build_semantic_design_spec
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)
from app.services.exports.gltf_export import generate_glb
from app.services.private_publication import (
    document_digest,
    finish_generated,
    generated_enabled,
    reserve_generated,
)

MAX_MEGA_PROJECT_COMPONENTS = 3500


def _sanitize_zone_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip()).strip("_").lower()
    return cleaned or "zone"


class MegaProjectZoneSpec(BaseModel):
    """One coordinated structure/sub-assembly inside a federated mega-project."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    zone_id: str = Field(..., min_length=1, max_length=40)
    title: str = Field(..., min_length=2, max_length=160)
    kind: Literal["master_structure", "universal_blueprint"] = "master_structure"
    registry_id: str | None = Field(default=None, max_length=40)
    brief_text: str = Field(default="", max_length=1200)
    params: dict[str, Any] = Field(default_factory=dict)
    blueprint: UniversalStructureBlueprint | None = None
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    allow_overlap_with_zone_ids: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def _validate_zone_payload(self) -> "MegaProjectZoneSpec":
        for v in self.origin_m:
            if not math.isfinite(float(v)):
                raise ValueError(f"Zone '{self.zone_id}' origin_m must be finite")
        if self.kind == "universal_blueprint" and self.blueprint is None:
            raise ValueError(f"Zone '{self.zone_id}' (universal_blueprint) requires `blueprint`")
        if self.kind == "master_structure" and not (self.registry_id or self.brief_text.strip()):
            raise ValueError(
                f"Zone '{self.zone_id}' (master_structure) requires `registry_id` or `brief_text`"
            )
        return self


class MegaProjectSpec(BaseModel):
    """Complete multi-zone federated project specification (up to 12 zones)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    project_title: str = Field(..., min_length=3, max_length=200)
    project_summary: str = Field(default="", max_length=2000)
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    soil_bearing_kpa: float = Field(default=200.0, gt=20.0, le=3000.0)
    wind_speed_ms: float = Field(default=39.0, ge=10.0, le=95.0)
    seismic_zone: str = Field(default="III", max_length=24)
    auto_separate_overlapping_zones: bool = True
    zones: list[MegaProjectZoneSpec] = Field(..., min_length=1, max_length=12)

    @model_validator(mode="after")
    def _validate_unique_zones(self) -> "MegaProjectSpec":
        seen: set[str] = set()
        for z in self.zones:
            zid = _sanitize_zone_id(z.zone_id)
            if zid in seen:
                raise ValueError(f"Duplicate zone_id '{z.zone_id}' in MegaProjectSpec")
            seen.add(zid)
        return self


def _rotate_xy_and_translate(
    pt: list[float] | tuple[float, float, float],
    origin_m: tuple[float, float, float],
    cos_y: float,
    sin_y: float,
) -> list[float]:
    x, y, z = float(pt[0]), float(pt[1]), float(pt[2])
    rx = x * cos_y - y * sin_y + origin_m[0]
    ry = x * sin_y + y * cos_y + origin_m[1]
    rz = z + origin_m[2]
    return [round(rx, 4), round(ry, 4), round(rz, 4)]


def _transform_and_namespace_zone(
    components: list[dict[str, Any]],
    *,
    zone_id: str,
    zone_title: str,
    origin_m: tuple[float, float, float],
    yaw_deg: float,
) -> tuple[list[dict[str, Any]], tuple[float, float, float, float, float, float]]:
    prefix = f"{_sanitize_zone_id(zone_id)}__"
    rad = math.radians(float(yaw_deg))
    cos_y, sin_y = math.cos(rad), math.sin(rad)

    id_map: dict[str, str] = {}
    for c in components:
        raw_id = str(c.get("id") or "")
        if raw_id:
            id_map[raw_id] = f"{prefix}{raw_id}"

    out: list[dict[str, Any]] = []
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []

    for idx, raw_comp in enumerate(components, start=1):
        c = deepcopy(raw_comp)
        old_id = str(c.get("id") or f"part_{idx}")
        new_id = id_map.get(old_id, f"{prefix}{old_id}")
        c["id"] = new_id
        c["name"] = f"[{zone_title}] {c.get('name') or old_id}"

        tr = c.setdefault("transform", {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
        pos = list(tr.get("position") or c.get("position_m") or c.get("position") or [0.0, 0.0, 0.0])[:3]
        while len(pos) < 3:
            pos.append(0.0)
        new_pos = _rotate_xy_and_translate(pos, origin_m, cos_y, sin_y)
        tr["position"] = new_pos
        if "position_m" in c:
            c["position_m"] = tuple(new_pos)
        if "position" in c and isinstance(c["position"], list):
            c["position"] = list(new_pos)

        rot = list(tr.get("rotation_deg") or c.get("rotation_deg") or [0.0, 0.0, 0.0])[:3]
        while len(rot) < 3:
            rot.append(0.0)
        rot[2] = round(float(rot[2]) + float(yaw_deg), 4)
        tr["rotation_deg"] = rot
        if "rotation_deg" in c:
            c["rotation_deg"] = tuple(rot)

        # Update host/parent pointers inside the zone
        for ptr_key in ("host_component_id", "parent_id"):
            if isinstance(c.get(ptr_key), str) and c[ptr_key] in id_map:
                c[ptr_key] = id_map[c[ptr_key]]
        meta = c.setdefault("metadata", {})
        meta["mega_zone_id"] = zone_id
        meta["mega_zone_title"] = zone_title
        for ptr_key in ("host_component_id", "parent_id"):
            if isinstance(meta.get(ptr_key), str) and meta[ptr_key] in id_map:
                meta[ptr_key] = id_map[meta[ptr_key]]
        for pt_key in ("start_pt_m", "end_pt_m"):
            if isinstance(meta.get(pt_key), (list, tuple)) and len(meta[pt_key]) >= 3:
                meta[pt_key] = _rotate_xy_and_translate(meta[pt_key], origin_m, cos_y, sin_y)

        univ = c.get("universal")
        if isinstance(univ, dict):
            ident = univ.get("identity")
            if isinstance(ident, dict):
                ident["component_id"] = new_id
            pl = univ.get("placement")
            if isinstance(pl, dict):
                if isinstance(pl.get("position_m"), (list, tuple)) and len(pl["position_m"]) >= 3:
                    pl["position_m"] = _rotate_xy_and_translate(pl["position_m"], origin_m, cos_y, sin_y)
                if isinstance(pl.get("rotation_deg"), (list, tuple)) and len(pl["rotation_deg"]) >= 3:
                    pl["rotation_deg"] = list(rot)
                if isinstance(pl.get("parent_id"), str) and pl["parent_id"] in id_map:
                    pl["parent_id"] = id_map[pl["parent_id"]]
            conn = univ.get("connections")
            if isinstance(conn, dict) and isinstance(conn.get("host_component_id"), str) and conn["host_component_id"] in id_map:
                conn["host_component_id"] = id_map[conn["host_component_id"]]
            ug = univ.get("geometry")
            if isinstance(ug, dict):
                for pt_key in ("start_pt_m", "end_pt_m"):
                    if isinstance(ug.get(pt_key), (list, tuple)) and len(ug[pt_key]) >= 3:
                        ug[pt_key] = _rotate_xy_and_translate(ug[pt_key], origin_m, cos_y, sin_y)
                if isinstance(ug.get("centerline_m"), list):
                    ug["centerline_m"] = [
                        _rotate_xy_and_translate(pt, origin_m, cos_y, sin_y)
                        for pt in ug["centerline_m"]
                        if isinstance(pt, (list, tuple)) and len(pt) >= 3
                    ]
                if isinstance(ug.get("shell_grid"), list):
                    ug["shell_grid"] = [
                        [
                            _rotate_xy_and_translate(pt, origin_m, cos_y, sin_y)
                            for pt in row
                            if isinstance(pt, (list, tuple)) and len(pt) >= 3
                        ]
                        for row in ug["shell_grid"]
                        if isinstance(row, list)
                    ]

        if isinstance(c.get("identity"), dict):
            c["identity"]["component_id"] = new_id
        ensure_component_identity(c, in_place=True)

        size = list((c.get("geometry") or {}).get("size") or [1.0, 1.0, 1.0])[:3]
        while len(size) < 3:
            size.append(1.0)
        hx = 0.5 * (abs(float(size[0]) * cos_y) + abs(float(size[1]) * sin_y))
        hy = 0.5 * (abs(float(size[0]) * sin_y) + abs(float(size[1]) * cos_y))
        hz = 0.5 * abs(float(size[2]))
        xs.extend([new_pos[0] - hx, new_pos[0] + hx])
        ys.extend([new_pos[1] - hy, new_pos[1] + hy])
        zs.extend([new_pos[2] - hz, new_pos[2] + hz])
        out.append(c)

    bounds = (
        round(min(xs, default=origin_m[0]), 3),
        round(max(xs, default=origin_m[0]), 3),
        round(min(ys, default=origin_m[1]), 3),
        round(max(ys, default=origin_m[1]), 3),
        round(min(zs, default=origin_m[2]), 3),
        round(max(zs, default=origin_m[2]), 3),
    )
    return out, bounds


def _resolve_master_registry_id(zone: MegaProjectZoneSpec) -> tuple[str, str]:
    from app.domain.routing_errors import AmbiguousStructureIntentError
    from app.domain.structure_intent import StructureGenerationIntent
    from app.services.design.unified_router import UnifiedStructureRouter

    cat = build_master_structure_catalog()
    by_id = {it["registry_id"]: it for it in cat["items"]}
    if zone.registry_id:
        if zone.registry_id in by_id:
            return zone.registry_id, str(by_id[zone.registry_id]["label"])
        import difflib

        suggestions = difflib.get_close_matches(zone.registry_id, list(by_id.keys()), n=4, cutoff=0.35)
        hint = f" Closest valid IDs: {', '.join(suggestions)}." if suggestions else " Omit registry_id and provide brief_text to auto-resolve."
        raise ValueError(
            f"Unknown Master Structure registry_id '{zone.registry_id}' for zone '{zone.title or zone.zone_id}'.{hint}"
        )

    brief = f"{zone.title} {zone.brief_text}".strip()
    intent = StructureGenerationIntent(
        master_registry_id=zone.registry_id if zone.registry_id and zone.registry_id.startswith("STRUC-") else None,
        brief=brief,
    )
    resolved, capability = UnifiedStructureRouter().resolve_intent(intent)
    rid = resolved.master_registry_id
    if rid and rid in by_id:
        return rid, str(by_id[rid]["label"])
    if capability.registry_id and capability.registry_id in by_id:
        return capability.registry_id, str(by_id[capability.registry_id]["label"])
    raise AmbiguousStructureIntentError(
        f"Could not unambiguously map zone '{zone.title or zone.zone_id}' to a Master Structure catalog entry.",
        details={"zone_id": zone.zone_id, "title": zone.title, "brief": brief},
    )


def _boxes_overlap_2d(
    a: tuple[float, float, float, float, float, float],
    b: tuple[float, float, float, float, float, float],
    margin_m: float = 1.5,
) -> bool:
    return not (
        a[1] + margin_m <= b[0]
        or b[1] + margin_m <= a[0]
        or a[3] + margin_m <= b[2]
        or b[3] + margin_m <= a[2]
    )


def compile_mega_project(
    spec: MegaProjectSpec,
    *,
    site_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically compile all zones, coordinate ENU envelopes, and evaluate BIM QA."""
    ctx = dict(site_context or {})
    federated_components: list[dict[str, Any]] = []
    zone_summaries: list[dict[str, Any]] = []
    placed_bounds: list[tuple[str, set[str], tuple[float, float, float, float, float, float]]] = []
    coordination_adjustments: list[str] = []
    blocked_reasons: list[str] = []

    for z in spec.zones:
        zid_clean = _sanitize_zone_id(z.zone_id)
        allowed_overlaps = {_sanitize_zone_id(o) for o in z.allow_overlap_with_zone_ids}
        raw_comps: list[dict[str, Any]] = []
        zone_meta: dict[str, Any] = {
            "zoneId": z.zone_id,
            "title": z.title,
            "kind": z.kind,
        }

        if z.kind == "master_structure":
            rid, r_label = _resolve_master_registry_id(z)
            params = {
                "soil_bearing_kpa": spec.soil_bearing_kpa,
                "wind_speed_ms": spec.wind_speed_ms,
                **dict(z.params or {}),
            }
            gen = generate_master_structure(rid, params, site_context=ctx)
            raw_comps = normalize_components_for_layers(list(gen.get("components") or []), r_label)
            zone_meta["masterRegistryId"] = rid
            zone_meta["structureLabel"] = r_label
        else:
            assert z.blueprint is not None
            ver = verify_and_optimize_blueprint(
                z.blueprint,
                max_iterations=3,
                include_member_self_weight=True,
                include_environmental_loads=True,
                compile_subsystems=True,
            )
            doc_z = ver.get("document") or {}
            raw_comps = normalize_components_for_layers(list(doc_z.get("components") or []), z.blueprint.title)
            v_sum = ver.get("summary") or {}
            max_dcr = float(v_sum.get("max_member_dcr") or 0.0)
            fs_ot = float(v_sum.get("overturning_fs") or 99.0)
            fs_sl = float(v_sum.get("sliding_fs") or 99.0)
            eq_ok = bool(v_sum.get("equilibrium_verified", True))
            zone_meta["feaSummary"] = {
                "status": ver.get("status"),
                "maxMemberDcr": max_dcr,
                "overturningFs": fs_ot,
                "slidingFs": fs_sl,
                "equilibriumVerified": eq_ok,
            }
            if not eq_ok or v_sum.get("singular"):
                blocked_reasons.append(f"Zone '{z.title}' has singular stiffness / unverified equilibrium.")
            elif max_dcr > 5.0 or fs_ot < 1.0 or fs_sl < 1.0:
                blocked_reasons.append(
                    f"Zone '{z.title}' failed catastrophic structural check (max DCR={max_dcr:.2f}, FS_ot={fs_ot:.2f}, FS_sl={fs_sl:.2f})."
                )

        if len(federated_components) + len(raw_comps) > MAX_MEGA_PROJECT_COMPONENTS:
            raise ValueError(
                f"Mega-project exceeded {MAX_MEGA_PROJECT_COMPONENTS}-component cap at zone '{z.title}' "
                f"({len(federated_components) + len(raw_comps)} parts). Reduce zone count or LOD."
            )

        eff_origin = tuple(float(v) for v in z.origin_m)
        z_comps, z_bounds = _transform_and_namespace_zone(
            raw_comps,
            zone_id=z.zone_id,
            zone_title=z.title,
            origin_m=eff_origin,
            yaw_deg=z.yaw_deg,
        )

        # Auto-separate unintentional zone collisions along +X with 4.0 m clear buffer
        if spec.auto_separate_overlapping_zones and placed_bounds:
            shift_attempts = 0
            while shift_attempts < 12 and any(
                other_id not in allowed_overlaps
                and zid_clean not in other_allowed
                and _boxes_overlap_2d(z_bounds, other_b, margin_m=2.0)
                for other_id, other_allowed, other_b in placed_bounds
            ):
                blocking_max_x = max(
                    other_b[1]
                    for other_id, other_allowed, other_b in placed_bounds
                    if other_id not in allowed_overlaps
                    and zid_clean not in other_allowed
                    and _boxes_overlap_2d(z_bounds, other_b, margin_m=2.0)
                )
                dx_needed = round((blocking_max_x + 4.0) - z_bounds[0], 3)
                if dx_needed <= 0.05:
                    dx_needed = 6.0
                eff_origin = (round(eff_origin[0] + dx_needed, 3), eff_origin[1], eff_origin[2])
                z_comps, z_bounds = _transform_and_namespace_zone(
                    raw_comps,
                    zone_id=z.zone_id,
                    zone_title=z.title,
                    origin_m=eff_origin,
                    yaw_deg=z.yaw_deg,
                )
                shift_attempts += 1
            if eff_origin != tuple(float(v) for v in z.origin_m):
                coordination_adjustments.append(
                    f"Shifted zone '{z.title}' origin {list(z.origin_m)} -> {list(eff_origin)} m to maintain >= 4.0 m clear separation."
                )

        placed_bounds.append((zid_clean, allowed_overlaps, z_bounds))
        federated_components.extend(z_comps)
        zone_meta["componentCount"] = len(z_comps)
        zone_meta["effectiveOriginM"] = list(eff_origin)
        zone_meta["yawDeg"] = z.yaw_deg
        zone_meta["boundsM"] = {
            "min": [z_bounds[0], z_bounds[2], z_bounds[4]],
            "max": [z_bounds[1], z_bounds[3], z_bounds[5]],
        }
        zone_summaries.append(zone_meta)

    build_stages = build_0_to_100_stages(federated_components, spec.project_title)
    document: dict[str, Any] = {
        "schema_version": 1,
        "units": "metric",
        "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": federated_components,
        "metadata": {
            "title": spec.project_title,
            "summary": spec.project_summary,
            "workflow": "federated_mega_project",
            "jurisdiction": spec.jurisdiction,
            "soil_bearing_kpa": spec.soil_bearing_kpa,
            "wind_speed_ms": spec.wind_speed_ms,
            "seismic_zone": spec.seismic_zone,
            "zone_count": len(zone_summaries),
            "zones": zone_summaries,
            "coordination_adjustments": coordination_adjustments,
            "build_stages": build_stages,
            "cde_state": "WIP",
            "cde_suitability": "S0",
            "cde_locked": False,
            "disclaimer": PRELIMINARY_ENGINEERING_DISCLAIMER,
        },
    }

    qa_report = evaluate_pre_save_bim_qa(
        document,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
    )
    if not qa_report.get("passed", False):
        blocked_reasons.append(str(qa_report.get("summary") or "Pre-Save BIM QA Gate blocked federated mega-project."))

    impact = calculate_revision_impact(document, jurisdiction=spec.jurisdiction)
    document["metadata"]["bim_qa_gate"] = {
        k: qa_report[k]
        for k in ("passed", "counts", "clash_readiness_score", "rebar_release_status", "summary")
        if k in qa_report
    }

    return {
        "document": document,
        "zone_summaries": zone_summaries,
        "component_count": len(federated_components),
        "build_stages": build_stages,
        "qa_gate": qa_report,
        "impact": impact,
        "coordination_adjustments": coordination_adjustments,
        "save_blocked": len(blocked_reasons) > 0,
        "save_blocked_reasons": blocked_reasons,
    }


def preview_mega_project(
    spec: MegaProjectSpec,
    *,
    site_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Zero-DB-write preview summary for REVIEW_REQUIRED proposal cards."""
    compiled = compile_mega_project(spec, site_context=site_context)
    impact = compiled["impact"]
    qa = compiled["qa_gate"]
    return {
        "projectTitle": spec.project_title,
        "zoneCount": len(compiled["zone_summaries"]),
        "zoneSummaries": compiled["zone_summaries"],
        "componentCount": compiled["component_count"],
        "coordinationAdjustments": compiled["coordination_adjustments"],
        "qaGate": {
            "passed": qa.get("passed"),
            "summary": qa.get("summary"),
            "counts": qa.get("counts"),
            "clashReadinessScore": qa.get("clash_readiness_score"),
            "violations": list(qa.get("violations") or [])[:10],
        },
        "boqSummary": {
            "totalCostEstimate": impact.get("total_cost_estimate", 0.0),
            "quantities": impact.get("quantities") or {},
        },
        "saveBlocked": compiled["save_blocked"],
        "saveBlockedReasons": compiled["save_blocked_reasons"],
    }


def persist_mega_project(
    db: Session,
    project: Any,
    owner_id: int,
    spec: MegaProjectSpec,
) -> dict[str, Any]:
    """Compile, enforce 6-gate BIM QA, export verified GLB, and persist federated ModelRevision."""
    site_ctx, _, _ = _resolve_project_site_context(db, project, spec.soil_bearing_kpa, None)
    compiled = compile_mega_project(spec, site_context=site_ctx)
    if compiled["save_blocked"]:
        # Raise BimQaGateError when QA failed, otherwise ValueError for catastrophic FEA
        if not compiled["qa_gate"].get("passed", True):
            enforce_pre_save_bim_qa(
                compiled["document"],
                strict_catalog_identity=True,
                check_connectivity=True,
                check_clashes=True,
                check_rebar=True,
            )
        raise ValueError("; ".join(compiled["save_blocked_reasons"]))

    document = compiled["document"]
    enforce_pre_save_bim_qa(
        document,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
    )

    geometry = document_to_geometry_spec(document)
    excavation = [
        obj
        for obj in geometry["objects"]
        if str(obj.get("layer", "")).lower() in {"excavation", "excavation_cut", "earthwork_excavation"}
        or (obj.get("universal") or {}).get("construction", {}).get("assembly_role") == "excavation_pit"
    ]
    main_objs = [obj for obj in geometry["objects"] if obj not in excavation] if excavation else geometry["objects"]
    glb_bytes = generate_glb({**geometry, "objects": main_objs}, strict=True)
    validate_generated_glb(glb_bytes)
    checksum = sha256(glb_bytes).hexdigest()

    scenario = DesignScenario(
        project_id=project.id,
        name=f"{spec.project_title} (Federated Mega-Project)"[:255],
        input_parameters_json=spec.model_dump(mode="json"),
        status="completed",
        design_output_json={
            "workflow": "federated_mega_project",
            "zone_count": len(compiled["zone_summaries"]),
            "zones": compiled["zone_summaries"],
            "component_count": compiled["component_count"],
            "build_stages": compiled["build_stages"],
            "coordination_adjustments": compiled["coordination_adjustments"],
        },
    )
    db.add(scenario)
    db.flush()

    from app.db.models import ProjectHead
    from app.services.pipeline.command_service import ProjectCommandService, _load_head_and_state
    head = db.get(ProjectHead, project.id)
    is_collaborative = head is not None and bool(head.collaborative_mode)
    target_scenario_id = (
        head.canonical_scenario_id
        if is_collaborative and head is not None and head.canonical_scenario_id is not None
        else scenario.id
    )
    if is_collaborative:
        _, _, prev_doc, p_state = _load_head_and_state(db, project.id)
        if p_state is not None:
            approved_part_keys = {
                k for k, rec in p_state.parts.items() if rec.state == "approved"
            }
            preserved_approved = [
                c
                for c in (prev_doc or {}).get("components") or []
                if isinstance(c, dict)
                and f"{(c.get('metadata') or {}).get('zone_id')}:{(c.get('metadata') or {}).get('part_id')}"
                in approved_part_keys
            ]
            if preserved_approved:
                incoming_ids = {str(c.get("id")) for c in document.get("components") or [] if isinstance(c, dict)}
                preserved_ids = {str(c.get("id")) for c in preserved_approved}
                if incoming_ids & preserved_ids:
                    from fastapi import HTTPException

                    raise HTTPException(
                        status_code=403,
                        detail={
                            "code": "OWNERSHIP_VIOLATION",
                            "message": "Cannot overwrite approved pipeline part components via compose_mega_project. Reopen the part for revision first.",
                        },
                    )
                document["components"] = preserved_approved + list(document.get("components") or [])
            document.setdefault("metadata", {})["pipeline"] = p_state.model_dump(mode="json")

    document["project_id"] = project.id
    document["scenario_id"] = target_scenario_id
    document["project_type"] = project.project_type
    document.setdefault("origin", {
        "lng": float(getattr(project, "origin_lng", None) if getattr(project, "origin_lng", None) is not None else (getattr(project, "center_lng", None) or 0.0)),
        "lat": float(getattr(project, "origin_lat", None) if getattr(project, "origin_lat", None) is not None else (getattr(project, "center_lat", None) or 0.0)),
        "elevation_m": float(getattr(project, "offset_h_m", None) or 0.0),
        "heading_deg": 0.0,
    })
    revision = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=target_scenario_id,
        actor_id=owner_id,
        document=document,
        source="ai_generate",
        action="mega_project_persist",
        prompt=spec.project_title[:255],
        allow_in_collaborative_mode=is_collaborative,
        validate_doc=False,
        bim_qa_mode="warn",
        commit=False,
    ).revision

    anchor_lng = getattr(project, "origin_lng", None)
    if anchor_lng is None:
        anchor_lng = getattr(project, "center_lng", None)
    anchor_lat = getattr(project, "origin_lat", None)
    if anchor_lat is None:
        anchor_lat = getattr(project, "center_lat", None)
    has_anchor = anchor_lng is not None and anchor_lat is not None

    db.add(
        ModelPlacement(
            project_id=project.id,
            model_revision_id=revision.id,
            anchor_longitude=float(anchor_lng) if anchor_lng is not None else 0.0,
            anchor_latitude=float(anchor_lat) if anchor_lat is not None else 0.0,
            anchor_elevation=getattr(project, "offset_h_m", None),
            placement_state="REVIEW_REQUIRED" if has_anchor else "UNPLACED",
            elevation_resolution="UNVERIFIED" if getattr(project, "offset_h_m", None) is not None else "UNKNOWN",
            anchor_vertical_reference_json={"kind": "unknown"},
            elevation_provenance_json={"workflow": "federated_mega_project"},
        )
    )

    impact = compiled["impact"]
    quantities = impact.get("quantities") or {}
    q_cols = {
        name: quantities[name]
        for name in (
            "concrete_m3",
            "cement_bags",
            "steel_kg",
            "rebar_kg",
            "excavation_m3",
            "backfill_m3",
            "formwork_sqm",
            "asphalt_m3",
            "pipe_length_m",
            "pipe_diameter_mm",
        )
        if name in quantities
    }
    db.add(
        QuantityEstimate(
            design_scenario_id=scenario.id,
            model_revision_id=revision.id,
            **q_cols,
            total_cost_estimate=impact.get("total_cost_estimate") or 0.0,
            line_items_json=impact.get("line_items") or [],
        )
    )

    key = f"projects/{project.id}/scenario_{scenario.id}/artifacts/{checksum}/glb.glb"
    if hasattr(project, "status"):
        project.status = "designed"
    private_store = _resolve_private_store() if generated_enabled() else None
    if private_store is not None:
        gf = reserve_generated(
            db,
            owner_id,
            project.id,
            scenario.id,
            revision.id,
            "glb",
            document_digest(revision),
            glb_bytes,
        )
        glb_url = gf.file_url
        db.add(
            AuditLog(
                user_id=owner_id,
                project_id=project.id,
                action="mega_project.synthesized",
                entity_type="model_revision",
                entity_id=str(revision.id),
                metadata_json={"scenario_id": scenario.id, "zone_count": len(compiled["zone_summaries"]), "sha256": checksum},
            )
        )
        db.commit()
        finish_generated(db, owner_id, project.id, gf.metadata_json["key"], glb_bytes, private_store)
    else:
        glb_url = _publish_verified(key, glb_bytes, checksum)
        db.add(
            GeneratedFile(
                project_id=project.id,
                design_scenario_id=scenario.id,
                model_revision_id=revision.id,
                file_type="glb",
                file_url=glb_url,
                metadata_json={"sha256": checksum, "size_bytes": len(glb_bytes), "key": key, "frame": "local_meters"},
            )
        )
        db.add(
            AuditLog(
                user_id=owner_id,
                project_id=project.id,
                action="mega_project.synthesized",
                entity_type="model_revision",
                entity_id=str(revision.id),
                metadata_json={"scenario_id": scenario.id, "zone_count": len(compiled["zone_summaries"]), "sha256": checksum},
            )
        )
        db.commit()

    db.refresh(revision)
    return {
        "kind": "mega_project_composed",
        "projectId": project.id,
        "scenarioId": scenario.id,
        "revisionId": revision.id,
        "modelRevisionId": revision.id,
        "revisionNumber": revision.revision_number,
        "capabilityId": "composer.federated_mega_project",
        "generationRequestHash": checksum,
        "glbUrl": glb_url,
        "modelUrl": glb_url,
        "status": "completed",
        "title": spec.project_title,
        "zoneCount": len(compiled["zone_summaries"]),
        "zoneSummaries": compiled["zone_summaries"],
        "componentCount": compiled["component_count"],
        "coordinationAdjustments": compiled["coordination_adjustments"],
        "buildStages": compiled["build_stages"],
        "boqSummary": {
            "totalCostEstimate": impact.get("total_cost_estimate", 0.0),
            "quantities": quantities,
        },
        "progressiveReveal": True,
        "disclaimer": PRELIMINARY_ENGINEERING_DISCLAIMER,
    }
