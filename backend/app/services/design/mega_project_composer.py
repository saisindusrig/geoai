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
from app.domain.routing_errors import UnifiedRoutingError
from app.domain.universal_blueprint import (
    BespokeAssemblyPlan,
    PRELIMINARY_ENGINEERING_DISCLAIMER,
    UniversalStructureBlueprint,
)
from app.services.design.bim_qa_gate import (
    enforce_pre_save_bim_qa,
    evaluate_pre_save_bim_qa,
)
from app.services.design.capability_admission import admit_capability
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
    kind: Literal["master_structure", "universal_blueprint", "bespoke_first_principles"] = "master_structure"
    registry_id: str | None = Field(default=None, max_length=40)
    brief_text: str = Field(default="", max_length=1200)
    params: dict[str, Any] = Field(default_factory=dict)
    blueprint: UniversalStructureBlueprint | None = None
    bespoke_plan: BespokeAssemblyPlan | None = None
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    fixed_origin: bool = False
    allow_overlap_with_zone_ids: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def _validate_zone_payload(self) -> "MegaProjectZoneSpec":
        for v in self.origin_m:
            if not math.isfinite(float(v)):
                raise ValueError(f"Zone '{self.zone_id}' origin_m must be finite")
        if self.kind == "universal_blueprint" and self.blueprint is None:
            raise ValueError(f"Zone '{self.zone_id}' (universal_blueprint) requires `blueprint`")
        if self.kind == "bespoke_first_principles" and self.bespoke_plan is None and not self.brief_text.strip():
            raise ValueError(
                f"Zone '{self.zone_id}' (bespoke_first_principles) requires `bespoke_plan` or `brief_text`"
            )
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


def _rotate_xy_2d_and_translate(
    pt: list[float] | tuple[float, float],
    origin_m: tuple[float, float, float],
    cos_y: float,
    sin_y: float,
) -> list[float]:
    x, y = float(pt[0]), float(pt[1])
    return [
        round(x * cos_y - y * sin_y + origin_m[0], 4),
        round(x * sin_y + y * cos_y + origin_m[1], 4),
    ]


def _rotate_vec_xy(
    vec: list[float] | tuple[float, float, float],
    cos_y: float,
    sin_y: float,
) -> tuple[float, float, float]:
    vx, vy, vz = float(vec[0]), float(vec[1]), float(vec[2])
    return (
        round(vx * cos_y - vy * sin_y, 6),
        round(vx * sin_y + vy * cos_y, 6),
        round(vz, 6),
    )


def _transform_local_xyz(
    pt: list[float] | tuple[float, float, float],
    pos: list[float],
    rot_deg: list[float],
    scale: list[float],
) -> tuple[float, float, float]:
    x, y, z = float(pt[0]) * float(scale[0]), float(pt[1]) * float(scale[1]), float(pt[2]) * float(scale[2])
    rx, ry, rz = (math.radians(float(v)) for v in rot_deg[:3])
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    return (x + float(pos[0]), y + float(pos[1]), z + float(pos[2]))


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

    def _ns_assembly_id(raw_asm: Any) -> str | None:
        if not isinstance(raw_asm, str) or not raw_asm.strip():
            return None
        return raw_asm if raw_asm.startswith(prefix) else f"{prefix}{raw_asm}"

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
        for ptr_key in ("host_component_id", "parent_id", "assembly_parent"):
            if isinstance(meta.get(ptr_key), str) and meta[ptr_key] in id_map:
                meta[ptr_key] = id_map[meta[ptr_key]]
        if isinstance(meta.get("connected_element_ids"), list):
            meta["connected_element_ids"] = [
                id_map.get(str(eid), str(eid)) if isinstance(eid, str) else eid
                for eid in meta["connected_element_ids"]
            ]
        ns_meta_asm = _ns_assembly_id(meta.get("assembly_id"))
        if ns_meta_asm is not None:
            meta["assembly_id"] = ns_meta_asm
        if isinstance(meta.get("assembly_spec"), dict):
            aspec = meta["assembly_spec"]
            if isinstance(aspec.get("origin_m"), (list, tuple)) and len(aspec["origin_m"]) >= 3:
                aspec["origin_m"] = _rotate_xy_and_translate(aspec["origin_m"], origin_m, cos_y, sin_y)
            if isinstance(aspec.get("rotation_deg"), (list, tuple)) and len(aspec["rotation_deg"]) >= 3:
                arot = list(aspec["rotation_deg"][:3])
                arot[2] = round(float(arot[2]) + float(yaw_deg), 4)
                aspec["rotation_deg"] = arot
            if isinstance(aspec.get("host_component_id"), str) and aspec["host_component_id"] in id_map:
                aspec["host_component_id"] = id_map[aspec["host_component_id"]]
            ns_spec_asm = _ns_assembly_id(aspec.get("assembly_id"))
            if ns_spec_asm is not None:
                aspec["assembly_id"] = ns_spec_asm
        for pt_key in ("start_pt_m", "end_pt_m"):
            if isinstance(meta.get(pt_key), (list, tuple)) and len(meta[pt_key]) >= 3:
                meta[pt_key] = _rotate_xy_and_translate(meta[pt_key], origin_m, cos_y, sin_y)
        if isinstance(meta.get("centerline_m"), list):
            new_cl = []
            for pt in meta["centerline_m"]:
                if isinstance(pt, (list, tuple)) and len(pt) >= 3:
                    new_cl.append(_rotate_xy_and_translate(pt, origin_m, cos_y, sin_y))
                elif isinstance(pt, (list, tuple)) and len(pt) == 2:
                    new_cl.append(_rotate_xy_2d_and_translate(pt, origin_m, cos_y, sin_y))
            meta["centerline_m"] = new_cl
        if isinstance(meta.get("alignment_spec"), dict) and isinstance(meta["alignment_spec"].get("pis_xy_m"), list):
            meta["alignment_spec"]["pis_xy_m"] = [
                _rotate_xy_2d_and_translate(pt, origin_m, cos_y, sin_y)
                for pt in meta["alignment_spec"]["pis_xy_m"]
                if isinstance(pt, (list, tuple)) and len(pt) >= 2
            ]

        univ = c.get("universal")
        if isinstance(univ, dict):
            ident = univ.get("identity")
            if isinstance(ident, dict):
                ident["component_id"] = new_id
                ident["occurrence_id"] = new_id
                ident["zone_id"] = zone_id
            pl = univ.get("placement")
            if isinstance(pl, dict):
                if isinstance(pl.get("position_m"), (list, tuple)) and len(pl["position_m"]) >= 3:
                    pl["position_m"] = tuple(_rotate_xy_and_translate(pl["position_m"], origin_m, cos_y, sin_y))
                if isinstance(pl.get("rotation_deg"), (list, tuple)) and len(pl["rotation_deg"]) >= 3:
                    pl["rotation_deg"] = tuple(rot)
                if isinstance(pl.get("local_axes"), dict):
                    pl["local_axes"] = {
                        ax_k: _rotate_vec_xy(ax_v, cos_y, sin_y)
                        if isinstance(ax_v, (list, tuple)) and len(ax_v) >= 3
                        else ax_v
                        for ax_k, ax_v in pl["local_axes"].items()
                    }
                if "parent_id" in pl:
                    legacy_pl_parent = pl.pop("parent_id")
                    if isinstance(legacy_pl_parent, str):
                        remapped_parent = id_map.get(legacy_pl_parent, legacy_pl_parent)
                        constr_block = univ.setdefault("construction", {})
                        if isinstance(constr_block, dict):
                            constr_block.setdefault("parent_id", remapped_parent)
            conn = univ.get("connections")
            if isinstance(conn, dict):
                if isinstance(conn.get("host_component_id"), str) and conn["host_component_id"] in id_map:
                    conn["host_component_id"] = id_map[conn["host_component_id"]]
                if isinstance(conn.get("constraints"), list):
                    for constraint in conn["constraints"]:
                        if isinstance(constraint, dict) and isinstance(constraint.get("target_component_id"), str):
                            tid = constraint["target_component_id"]
                            if tid in id_map:
                                constraint["target_component_id"] = id_map[tid]
            constr = univ.get("construction")
            if isinstance(constr, dict):
                if isinstance(constr.get("parent_id"), str) and constr["parent_id"] in id_map:
                    constr["parent_id"] = id_map[constr["parent_id"]]
                if isinstance(constr.get("predecessor_ids"), list):
                    constr["predecessor_ids"] = [
                        id_map.get(str(pid), str(pid)) if isinstance(pid, str) else pid
                        for pid in constr["predecessor_ids"]
                    ]
                ns_c_asm = _ns_assembly_id(constr.get("assembly_id"))
                if ns_c_asm is not None:
                    constr["assembly_id"] = ns_c_asm
            ug = univ.get("geometry")
            if isinstance(ug, dict):
                for pt_key in ("start_pt_m", "end_pt_m"):
                    if isinstance(ug.get(pt_key), (list, tuple)) and len(ug[pt_key]) >= 3:
                        ug[pt_key] = tuple(_rotate_xy_and_translate(ug[pt_key], origin_m, cos_y, sin_y))
                if isinstance(ug.get("centerline_m"), list):
                    ug["centerline_m"] = [
                        tuple(_rotate_xy_and_translate(pt, origin_m, cos_y, sin_y))
                        for pt in ug["centerline_m"]
                        if isinstance(pt, (list, tuple)) and len(pt) >= 3
                    ]
                if isinstance(ug.get("shell_grid"), list):
                    ug["shell_grid"] = [
                        [
                            tuple(_rotate_xy_and_translate(pt, origin_m, cos_y, sin_y))
                            for pt in row
                            if isinstance(pt, (list, tuple)) and len(pt) >= 3
                        ]
                        for row in ug["shell_grid"]
                        if isinstance(row, list)
                    ]
                if isinstance(ug.get("ports"), list):
                    for port in ug["ports"]:
                        if not isinstance(port, dict):
                            continue
                        for pkey in ("position_m", "local_m", "point_m"):
                            if isinstance(port.get(pkey), (list, tuple)) and len(port[pkey]) >= 3:
                                port[pkey] = _rotate_xy_and_translate(port[pkey], origin_m, cos_y, sin_y)
                        for vkey in ("normal_local", "direction", "normal"):
                            if isinstance(port.get(vkey), (list, tuple)) and len(port[vkey]) >= 3:
                                port[vkey] = list(_rotate_vec_xy(port[vkey], cos_y, sin_y))

        if isinstance(c.get("identity"), dict):
            c["identity"]["component_id"] = new_id
        ensure_component_identity(c, in_place=True)

        geom = c.get("geometry") or {}
        scale = list(tr.get("scale") or [1.0, 1.0, 1.0])[:3]
        while len(scale) < 3:
            scale.append(1.0)
        if geom.get("kind") in ("cylinder", "sweep") and isinstance(geom.get("start"), (list, tuple)) and isinstance(geom.get("end"), (list, tuple)):
            ws = _transform_local_xyz(geom["start"], new_pos, rot, scale)
            we = _transform_local_xyz(geom["end"], new_pos, rot, scale)
            r = float(geom.get("radius_m") or 0.1) * max(abs(float(scale[0])), abs(float(scale[1])))
            xs.extend([min(ws[0], we[0]) - r, max(ws[0], we[0]) + r])
            ys.extend([min(ws[1], we[1]) - r, max(ws[1], we[1]) + r])
            zs.extend([min(ws[2], we[2]) - r, max(ws[2], we[2]) + r])
        else:
            size = list(geom.get("size") or [1.0, 1.0, 1.0])[:3]
            while len(size) < 3:
                size.append(1.0)
            hx = 0.5 * (abs(float(size[0]) * float(scale[0]) * cos_y) + abs(float(size[1]) * float(scale[1]) * sin_y))
            hy = 0.5 * (abs(float(size[0]) * float(scale[0]) * sin_y) + abs(float(size[1]) * float(scale[1]) * cos_y))
            hz = 0.5 * abs(float(size[2]) * float(scale[2]))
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
    zone_isolated_admission: bool = False,
) -> dict[str, Any]:
    """Deterministically compile all zones, coordinate ENU envelopes, and evaluate BIM QA."""
    ctx = dict(site_context or {})
    federated_components: list[dict[str, Any]] = []
    zone_summaries: list[dict[str, Any]] = []
    placed_bounds: list[tuple[str, set[str], tuple[float, float, float, float, float, float], bool, str]] = []
    coordination_adjustments: list[str] = []
    blocked_reasons: list[str] = []
    blocked_zones: list[dict[str, Any]] = []
    first_admission_error: UnifiedRoutingError | None = None

    for z in spec.zones:
        zid_clean = _sanitize_zone_id(z.zone_id)
        allowed_overlaps = {_sanitize_zone_id(o) for o in z.allow_overlap_with_zone_ids}
        raw_comps: list[dict[str, Any]] = []
        zone_meta: dict[str, Any] = {
            "zoneId": z.zone_id,
            "title": z.title,
            "kind": z.kind,
        }

        try:
            if z.kind == "master_structure":
                if z.registry_id:
                    admit_capability(
                        master_registry_id=z.registry_id,
                        brief=f"{z.title} {z.brief_text}".strip(),
                        context=f"mega_project_zone:{z.zone_id}",
                    )
                rid, r_label = _resolve_master_registry_id(z)
                admit_capability(
                    master_registry_id=rid,
                    brief=f"{z.title} {z.brief_text}".strip(),
                    context=f"mega_project_zone:{z.zone_id}",
                )
                params = {
                    "soil_bearing_kpa": spec.soil_bearing_kpa,
                    "wind_speed_ms": spec.wind_speed_ms,
                    **dict(z.params or {}),
                }
                gen = generate_master_structure(rid, params, site_context=ctx)
                raw_comps = normalize_components_for_layers(list(gen.get("components") or []), r_label)
                zone_meta["masterRegistryId"] = rid
                zone_meta["structureLabel"] = r_label
                if gen.get("governance") is not None:
                    zone_meta["governance"] = gen["governance"]
                if gen.get("code_coverage") is not None:
                    zone_meta["codeCoverage"] = gen["code_coverage"]
                if gen.get("readiness_state") is not None:
                    zone_meta["readinessState"] = gen["readiness_state"]
                if gen.get("dual_audience_report") is not None:
                    zone_meta["dualAudienceReport"] = gen["dual_audience_report"]
                if gen.get("completeness_report") is not None:
                    zone_meta["completenessReport"] = gen["completeness_report"]
                if gen.get("independent_verification") is not None:
                    zone_meta["independentVerification"] = gen["independent_verification"]
            elif z.kind == "bespoke_first_principles":
                from app.services.assistant.bespoke_project_planner import plan_bespoke_project
                from app.services.design.bespoke_3d_composer import compose_bespoke_assembly

                eff_plan = z.bespoke_plan
                if eff_plan is None:
                    eff_plan = plan_bespoke_project(
                        f"{z.title} {z.brief_text}".strip(),
                        overrides=dict(z.params or {}),
                        site_context=ctx,
                        jurisdiction=spec.jurisdiction,
                    )
                admit_capability(
                    capability_id="compiler.universal_blueprint",
                    brief=f"{z.title} {z.brief_text}".strip(),
                    bespoke_plan=eff_plan,
                    context=f"mega_project_zone:{z.zone_id}",
                )
                comp_res = compose_bespoke_assembly(eff_plan, include_subsystems=True)
                doc_z = comp_res.document or {}
                raw_comps = normalize_components_for_layers(list(doc_z.get("components") or []), eff_plan.title)
                v_sum = comp_res.verification_summary or {}
                max_dcr = float(v_sum.get("max_member_dcr") or 0.0)
                fs_ot = float(v_sum.get("overturning_fs") or 99.0)
                fs_sl = float(v_sum.get("sliding_fs") or 99.0)
                eq_ok = bool(v_sum.get("equilibrium_verified", True))
                zone_meta["admissionMode"] = "bespoke_first_principles"
                zone_meta["bespokePlanId"] = eff_plan.plan_id
                zone_meta["readinessState"] = comp_res.readiness_state
                zone_meta["codeCoverage"] = comp_res.code_coverage
                zone_meta["independentVerification"] = comp_res.independent_verification
                zone_meta["dualAudienceReport"] = comp_res.dual_audience_report
                zone_meta["specialistReviewBadges"] = comp_res.specialist_review_badges
                zone_meta["feaSummary"] = {
                    "status": v_sum.get("status"),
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
            else:
                assert z.blueprint is not None
                admit_capability(
                    capability_id="compiler.universal_blueprint",
                    brief=f"{z.title} {z.brief_text}".strip(),
                    blueprint=z.blueprint,
                    context=f"mega_project_zone:{z.zone_id}",
                )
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
        except UnifiedRoutingError as exc:
            if not zone_isolated_admission:
                raise
            if first_admission_error is None:
                first_admission_error = exc
            blocked_zones.append({
                "zoneId": z.zone_id,
                "title": z.title,
                "kind": z.kind,
                "errorCode": exc.error_code,
                "message": exc.message,
                "details": exc.details,
            })
            continue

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
            if z.fixed_origin:
                for other_id, other_allowed, other_b, other_fixed, other_raw_id in placed_bounds:
                    if (
                        other_id not in allowed_overlaps
                        and zid_clean not in other_allowed
                        and _boxes_overlap_2d(z_bounds, other_b, margin_m=2.0)
                    ):
                        if other_fixed:
                            raise ValueError(
                                f"Fixed-origin zones '{other_raw_id}' and '{z.zone_id}' overlap without allow_overlap_with_zone_ids permission."
                            )
                        raise ValueError(
                            f"Fixed-origin zone '{z.zone_id}' overlaps placed zone '{other_raw_id}' without allow_overlap_with_zone_ids permission."
                        )
            else:
                shift_attempts = 0
                while shift_attempts < 12 and any(
                    other_id not in allowed_overlaps
                    and zid_clean not in other_allowed
                    and _boxes_overlap_2d(z_bounds, other_b, margin_m=2.0)
                    for other_id, other_allowed, other_b, _other_fixed, _other_raw in placed_bounds
                ):
                    blocking_max_x = max(
                        other_b[1]
                        for other_id, other_allowed, other_b, _other_fixed, _other_raw in placed_bounds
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

        placed_bounds.append((zid_clean, allowed_overlaps, z_bounds, bool(z.fixed_origin), z.zone_id))
        federated_components.extend(z_comps)
        zone_meta["componentCount"] = len(z_comps)
        zone_meta["effectiveOriginM"] = list(eff_origin)
        zone_meta["yawDeg"] = z.yaw_deg
        zone_meta["boundsM"] = {
            "min": [z_bounds[0], z_bounds[2], z_bounds[4]],
            "max": [z_bounds[1], z_bounds[3], z_bounds[5]],
        }
        zone_summaries.append(zone_meta)

    if zone_isolated_admission and not zone_summaries and first_admission_error is not None:
        raise first_admission_error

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
    zone_cov = [c for zm in zone_summaries for c in (zm.get("codeCoverage") or [])]
    if zone_cov:
        document["metadata"]["code_coverage"] = zone_cov
    from app.services.governance.assembly_completeness import evaluate_assembly_completeness

    completeness = evaluate_assembly_completeness(federated_components).model_dump(mode="json")
    document["metadata"]["completeness_report"] = completeness

    return {
        "document": document,
        "zone_summaries": zone_summaries,
        "blocked_zones": blocked_zones,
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
    zone_isolated_admission: bool = False,
) -> dict[str, Any]:
    """Zero-DB-write preview summary for REVIEW_REQUIRED proposal cards."""
    compiled = compile_mega_project(
        spec,
        site_context=site_context,
        zone_isolated_admission=zone_isolated_admission,
    )
    impact = compiled["impact"]
    qa = compiled["qa_gate"]
    return {
        "projectTitle": spec.project_title,
        "zoneCount": len(compiled["zone_summaries"]),
        "zoneSummaries": compiled["zone_summaries"],
        "blockedZones": compiled["blocked_zones"],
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
        bim_qa_mode="enforce",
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
