"""Bidirectional Multi-Studio 2D <-> 3D Parametric Sync Engine (Milestone M2A).

Strict Single-Writer Compliance:
- NEVER instantiate ``ModelRevision(...)`` or assign ``.document_json = ...``.
- 2D -> 3D sync updates ONLY ``StudioWorkingModel`` (``authoritative_doc_json``,
  ``cad2d_blob_sha256``, ``working_etag``, ``working_doc_sha256``,
  ``working_revision_number``).
- 3D -> 2D sync updates ``CadDocumentBlob`` + ``CadCommandJournal`` via
  ``_commit_cad_delta`` and calls ``recompute_dependents(doc, dirty_ids=...)``
  from ``associativity.py``.
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.models import Project, ProjectEvent, ProjectHead, StudioWorkingModel
from app.services.cad_kernel.access import _validate_studio_id
from app.services.cad_kernel.associativity import recompute_dependents
from app.services.cad_kernel.identity import new_entity_id
from app.services.cad_kernel.models import (
    CadDocumentV1,
    CivilAlignment2D,
    CivilBorehole2D,
    CivilCorridorEdge2D,
    CivilDrainageNode2D,
    CivilDrainagePipe2D,
    CivilRetainingWall2D,
    Dimension2D,
    Footing2D,
    Line2D,
    MepfCableTray2D,
    MepfDuctRun2D,
    MepfEquipment2D,
    MepfPipeRun2D,
    MepfRiser2D,
    Opening2D,
    RoomZone2D,
    StructuralBeam2D,
    StructuralColumn2D,
    StructuralGrid2D,
    StructuralSlab2D,
    StudioLiteral,
    Wall2D,
)
from app.services.cad_kernel.service import (
    _commit_cad_delta,
    _load_current_cad_state,
    _serialize_cad_doc,
)
from app.services.design.arch_catalog import build_arch_component
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_identity import (
    ensure_component_identity,
    get_catalog_registry_index,
)
from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.mep_catalog import build_mep_component
from app.services.design.structural_catalog import build_structural_component
from app.services.design.transport_catalog import get_transport_catalog_entry
from app.services.studios.federated_bim_service import (
    _build_default_authoritative_doc,
    _canonical_sha256,
    get_element_uid,
    make_working_etag,
)


def _pick_valid_variant(catalog_id: str, preferred_variant: str | None, fallback: str) -> tuple[str, str]:
    idx = get_catalog_registry_index()
    entry = idx.get(catalog_id)
    if entry is None:
        return fallback, idx[fallback]["variants"][0]
    variants = tuple(entry.get("variants") or ())
    if preferred_variant and preferred_variant in variants:
        return catalog_id, preferred_variant
    return catalog_id, (variants[0] if variants else preferred_variant or "")


def _polyline_length_and_centroid(pts: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    if not pts:
        return 1.0, 0.0, 0.0, 0.0
    total = 0.0
    for i in range(len(pts) - 1):
        total += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
    total = max(0.1, total)
    cx = sum(float(p[0]) for p in pts) / len(pts)
    cy = sum(float(p[1]) for p in pts) / len(pts)
    yaw = math.degrees(math.atan2(pts[-1][1] - pts[0][1], pts[-1][0] - pts[0][0])) if len(pts) >= 2 else 0.0
    return total, cx, cy, yaw


def _stamp_sync_metadata(
    comp: dict[str, Any],
    *,
    element_uid: str,
    studio_id: str,
    entity_id: str,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    comp["id"] = element_uid
    comp["visible"] = True
    meta = dict(comp.get("metadata") or {})
    meta["element_uid"] = element_uid
    meta["cad2d_entity_id"] = entity_id
    meta["owner_studio"] = studio_id
    meta["source"] = "cad2d_studio_sync"
    meta["ownership"] = {
        "owner_studio": studio_id,
        "source": "cad2d_studio_sync",
        "element_uid": element_uid,
    }
    if extras:
        meta.update(extras)
    comp["metadata"] = meta
    ensure_component_identity(comp)
    # Re-ensure ownership metadata survives identity normalization
    comp["id"] = element_uid
    comp["metadata"]["element_uid"] = element_uid
    comp["metadata"]["owner_studio"] = studio_id
    comp["metadata"]["source"] = "cad2d_studio_sync"
    comp["metadata"]["ownership"] = {
        "owner_studio": studio_id,
        "source": "cad2d_studio_sync",
        "element_uid": element_uid,
    }
    return comp


def translate_2d_doc_to_studio_components(
    cad_doc: CadDocumentV1,
    studio_id: StudioLiteral,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Translate 2D CadDocumentV1 entities for any of the 4 studios into catalog-valid 3D components."""
    resolved_studio = _validate_studio_id(studio_id)
    components: list[dict[str, Any]] = []
    extra_meta: dict[str, Any] = {}

    if resolved_studio == "architecture":
        for w in cad_doc.walls:
            uid = w.element_uid or w.entity_id
            dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
            seg_len = max(0.1, math.hypot(dx, dy))
            cx, cy = 0.5 * (w.start[0] + w.end[0]), 0.5 * (w.start[1] + w.end[1])
            ang = math.degrees(math.atan2(dy, dx))
            base_z = float(w.storey_index) * 3.2
            comp = build_arch_component(
                catalog_id="arch_masonry_cavity_wall",
                component_id=uid,
                name=f"Wall {w.entity_id}",
                position_m=(round(cx, 4), round(cy, 4), round(base_z + 0.5 * w.height_m, 4)),
                rotation_deg=(0.0, 0.0, round(ang, 4)),
                dimension_overrides_mm={
                    "length_mm": round(seg_len * 1000.0, 2),
                    "thickness_mm": round(w.thickness_m * 1000.0, 2),
                    "height_mm": round(w.height_m * 1000.0, 2),
                },
                floor_index=w.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="architecture",
                    entity_id=w.entity_id,
                    extras={"cad2d_kind": "wall"},
                )
            )
        wall_map = {w.entity_id: w for w in cad_doc.walls}
        for op in cad_doc.openings:
            uid = op.element_uid or op.entity_id
            host = wall_map.get(op.host_wall_id)
            if host is not None:
                seg_len = max(1e-6, math.hypot(host.end[0] - host.start[0], host.end[1] - host.start[1]))
                if op.offset_reference == "midpoint":
                    t_ratio = max(0.0, min(1.0, 0.5 + (op.offset_m / seg_len)))
                else:
                    t_ratio = max(0.0, min(1.0, op.offset_m / seg_len))
                hx = host.start[0] + (host.end[0] - host.start[0]) * t_ratio
                hy = host.start[1] + (host.end[1] - host.start[1]) * t_ratio
                yaw = math.degrees(math.atan2(host.end[1] - host.start[1], host.end[0] - host.start[0]))
                thk_mm = round(host.thickness_m * 1000.0, 2)
                z_mid = float(host.storey_index) * 3.2 + op.sill_height_m + 0.5 * op.height_m
                fl = host.storey_index
            else:
                hx, hy, yaw, thk_mm, z_mid, fl = 0.0, 0.0, 0.0, 250.0, op.sill_height_m + 0.5 * op.height_m, 0
            cid = "arch_door_assembly" if op.opening_kind == "door" else "arch_window_assembly"
            comp = build_arch_component(
                catalog_id=cid,
                component_id=uid,
                name=op.tag or f"{op.opening_kind.title()} {op.entity_id}",
                position_m=(round(hx, 4), round(hy, 4), round(z_mid, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                dimension_overrides_mm={
                    "width_mm": round(op.width_m * 1000.0, 2),
                    "height_mm": round(op.height_m * 1000.0, 2),
                    "thickness_mm": thk_mm,
                },
                floor_index=fl,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="architecture",
                    entity_id=op.entity_id,
                    extras={"cad2d_kind": "opening"},
                )
            )
        for rm in cad_doc.rooms:
            if len(rm.polygon_xy) < 3:
                continue
            uid = rm.element_uid or rm.entity_id
            xs = [p[0] for p in rm.polygon_xy]
            ys = [p[1] for p in rm.polygon_xy]
            sx = max(0.3, max(xs) - min(xs))
            sy = max(0.3, max(ys) - min(ys))
            cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
            comp = build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=uid,
                name=rm.name,
                position_m=(round(cx, 4), round(cy, 4), round(float(rm.storey_index) * 3.2, 4)),
                dimension_overrides_mm={
                    "width_mm": round(sx * 1000.0, 2),
                    "length_mm": round(sy * 1000.0, 2),
                    "thickness_mm": 100.0,
                },
                floor_index=rm.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="architecture",
                    entity_id=rm.entity_id,
                    extras={"cad2d_kind": "room", "points_xy": [list(p) for p in rm.polygon_xy], "closed": True},
                )
            )

    grid_records: list[dict[str, Any]] = []
    alignment_records: list[dict[str, Any]] = []

    for ent in cad_doc.entities:
        uid = getattr(ent, "element_uid", None) or ent.entity_id

        if isinstance(ent, StructuralGrid2D):
            grid_records.append(ent.model_dump(mode="json"))

        elif isinstance(ent, StructuralColumn2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "str_rcc_column")
            col_base_z = float(ent.storey_index) * 3.6
            comp = build_structural_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.mark or f"Column {ent.entity_id}",
                layer="columns",
                position_m=(
                    round(ent.center[0], 4),
                    round(ent.center[1], 4),
                    round(col_base_z + 0.5 * ent.height_m, 4),
                ),
                rotation_deg=(0.0, 0.0, round(ent.rotation_deg, 4)),
                dimension_overrides_mm={
                    "width_mm": round(ent.width_m * 1000.0, 2),
                    "height_mm": round(ent.depth_m * 1000.0, 2),
                    "thickness_mm": round(ent.height_m * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="structural",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "structural_column", "storey_index": ent.storey_index},
                )
            )

        elif isinstance(ent, StructuralBeam2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "str_rcc_beam")
            dx, dy = ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]
            span = max(0.1, math.hypot(dx, dy))
            mx, my = 0.5 * (ent.start[0] + ent.end[0]), 0.5 * (ent.start[1] + ent.end[1])
            ang = math.degrees(math.atan2(dy, dx))
            comp = build_structural_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.mark or f"Beam {ent.entity_id}",
                layer="beams",
                position_m=(round(mx, 4), round(my, 4), round(ent.elevation_m, 4)),
                rotation_deg=(0.0, 0.0, round(ang, 4)),
                start_pt_m=(round(ent.start[0], 4), round(ent.start[1], 4), round(ent.elevation_m, 4)),
                end_pt_m=(round(ent.end[0], 4), round(ent.end[1], 4), round(ent.elevation_m, 4)),
                dimension_overrides_mm={
                    "width_mm": round(span * 1000.0, 2),
                    "height_mm": round(ent.width_m * 1000.0, 2),
                    "thickness_mm": round(ent.depth_m * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="structural",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "structural_beam", "storey_index": ent.storey_index},
                )
            )

        elif isinstance(ent, StructuralSlab2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "str_rcc_slab")
            xs = [p[0] for p in ent.polygon_xy]
            ys = [p[1] for p in ent.polygon_xy]
            sx = max(0.3, max(xs) - min(xs))
            sy = max(0.3, max(ys) - min(ys))
            cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
            comp = build_structural_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.mark or f"Slab {ent.entity_id}",
                layer="slabs",
                position_m=(round(cx, 4), round(cy, 4), round(ent.elevation_m - 0.5 * ent.thickness_m, 4)),
                dimension_overrides_mm={
                    "width_mm": round(sx * 1000.0, 2),
                    "height_mm": round(sy * 1000.0, 2),
                    "thickness_mm": round(ent.thickness_m * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="structural",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "structural_slab", "storey_index": ent.storey_index, "points_xy": [list(p) for p in ent.polygon_xy], "closed": True},
                )
            )

        elif isinstance(ent, Footing2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "geo.shallow.pad_footing")
            comp = build_geotech_component(
                cid,
                component_id=uid,
                variant_id=vid,
                position_m=(
                    round(ent.center[0], 4),
                    round(ent.center[1], 4),
                    round(-0.5 * ent.thickness_m, 4),
                ),
                rotation_deg=(0.0, 0.0, round(ent.rotation_deg, 4)),
                custom_dimensions={
                    "width_mm": round(ent.width_m * 1000.0, 2),
                    "height_mm": round(ent.length_m * 1000.0, 2),
                    "thickness_mm": round(ent.thickness_m * 1000.0, 2),
                },
                embedment_m=ent.embedment_m,
                host_component_id=ent.host_column_id,
                name_override=ent.mark or f"Footing {ent.entity_id}",
                layer_override="foundations",
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="structural",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "footing"},
                )
            )

        elif isinstance(ent, MepfDuctRun2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_hvac_duct_rect")
            total_len, cx, cy, yaw = _polyline_length_and_centroid(ent.points)
            cline = [(round(p[0], 4), round(p[1], 4), round(ent.elevation_m, 4)) for p in ent.points]
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=f"Duct {ent.system_id} {ent.entity_id}",
                layer="mep_hvac",
                category="duct",
                position_m=(round(cx, 4), round(cy, 4), round(ent.elevation_m, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                centerline_m=cline,
                system_id=ent.system_id,
                dimension_overrides_mm={
                    "duct_width_mm": round(ent.width_m * 1000.0, 2),
                    "duct_height_mm": round(ent.height_m * 1000.0, 2),
                    "length_mm": round(total_len * 1000.0, 2),
                },
                floor_index=ent.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="mepf",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "mepf_duct_run", "points_xy": [list(p) for p in ent.points]},
                )
            )

        elif isinstance(ent, MepfPipeRun2D):
            fallback_cat = "mep_fire_pump_sprinkler" if ent.service == "fire" else (
                "mep_hvac_chws_pipe" if ent.service == "chws" else "mep_plumb_supply_drain_pipe"
            )
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, fallback_cat)
            total_len, cx, cy, yaw = _polyline_length_and_centroid(ent.points)
            cline = [(round(p[0], 4), round(p[1], 4), round(ent.elevation_m, 4)) for p in ent.points]
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=f"Pipe {ent.system_id} {ent.entity_id}",
                layer="mep_fire" if ent.service == "fire" else ("mep_hvac" if ent.service == "chws" else "mep_plumbing"),
                category="pipe",
                position_m=(round(cx, 4), round(cy, 4), round(ent.elevation_m, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                centerline_m=cline,
                system_id=ent.system_id,
                dimension_overrides_mm={
                    "nominal_dia_mm": round(ent.nominal_dia_mm, 2),
                    "length_mm": round(total_len * 1000.0, 2),
                },
                floor_index=ent.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="mepf",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "mepf_pipe_run", "points_xy": [list(p) for p in ent.points]},
                )
            )

        elif isinstance(ent, MepfCableTray2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_elec_cable_tray")
            total_len, cx, cy, yaw = _polyline_length_and_centroid(ent.points)
            cline = [(round(p[0], 4), round(p[1], 4), round(ent.elevation_m, 4)) for p in ent.points]
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=f"Tray {ent.system_id} {ent.entity_id}",
                layer="mep_electrical",
                category="cable_tray",
                position_m=(round(cx, 4), round(cy, 4), round(ent.elevation_m, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                centerline_m=cline,
                system_id=ent.system_id,
                dimension_overrides_mm={
                    "width_mm": round(ent.width_m * 1000.0, 2),
                    "height_mm": round(ent.height_m * 1000.0, 2),
                    "length_mm": round(total_len * 1000.0, 2),
                },
                floor_index=ent.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="mepf",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "mepf_cable_tray", "points_xy": [list(p) for p in ent.points]},
                )
            )

        elif isinstance(ent, MepfEquipment2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_hvac_plant")
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.tag or f"Equipment {ent.entity_id}",
                layer=f"mep_{ent.discipline_tag}",
                category="equipment",
                position_m=(
                    round(ent.center[0], 4),
                    round(ent.center[1], 4),
                    round(ent.elevation_m + 0.5 * ent.height_m, 4),
                ),
                rotation_deg=(0.0, 0.0, round(ent.rotation_deg, 4)),
                dimension_overrides_mm={
                    "width_mm": round(ent.width_m * 1000.0, 2),
                    "thickness_mm": round(ent.depth_m * 1000.0, 2),
                    "height_mm": round(ent.height_m * 1000.0, 2),
                },
                floor_index=ent.storey_index,
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="mepf",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "mepf_equipment"},
                )
            )

        elif isinstance(ent, MepfRiser2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_hvac_chws_pipe")
            riser_h = max(0.5, ent.top_z_m - ent.bottom_z_m)
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.tag or f"Riser {ent.entity_id}",
                layer=f"mep_{ent.service}",
                category="riser",
                position_m=(
                    round(ent.center[0], 4),
                    round(ent.center[1], 4),
                    round(0.5 * (ent.bottom_z_m + ent.top_z_m), 4),
                ),
                centerline_m=[
                    (round(ent.center[0], 4), round(ent.center[1], 4), round(ent.bottom_z_m, 4)),
                    (round(ent.center[0], 4), round(ent.center[1], 4), round(ent.top_z_m, 4)),
                ],
                system_id=ent.system_id,
                dimension_overrides_mm={
                    "outer_diameter_mm": round(ent.radius_m * 2000.0, 2),
                    "length_mm": round(riser_h * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="mepf",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "mepf_riser"},
                )
            )

        elif isinstance(ent, CivilAlignment2D):
            alignment_records.append(ent.model_dump(mode="json"))

        elif isinstance(ent, CivilCorridorEdge2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "tr.road.flexible_pavement")
            entry = get_transport_catalog_entry(cid, vid) or {}
            var = entry.get("selected_variant") or {}
            univ = deepcopy(var.get("universal_template") or {})
            ident = deepcopy(
                univ.get("identity")
                or {
                    "component_id": uid,
                    "catalog_id": cid,
                    "family": entry.get("family", "road_pavement"),
                    "variant": vid,
                    "revision": 1,
                }
            )
            ident["component_id"] = uid
            ident["catalog_id"] = cid
            ident["variant"] = vid
            univ["identity"] = deepcopy(ident)
            total_len, cx, cy, yaw = _polyline_length_and_centroid(ent.points)
            comp = {
                "id": uid,
                "name": f"Corridor Pavement {ent.side} {ent.entity_id}",
                "category": "pavement",
                "layer": "road",
                "catalog_id": cid,
                "variant_id": vid,
                "identity": ident,
                "geometry": {
                    "kind": "box",
                    "shape": "box",
                    "size": [round(total_len, 4), round(ent.carriageway_width_m, 4), 0.45],
                    "position": [round(cx, 4), round(cy, 4), round(ent.elevation_m, 4)],
                    "rotation_deg": [0.0, 0.0, round(yaw, 4)],
                },
                "transform": {
                    "position": [round(cx, 4), round(cy, 4), round(ent.elevation_m, 4)],
                    "rotation_deg": [0.0, 0.0, round(yaw, 4)],
                    "scale": [1.0, 1.0, 1.0],
                },
                "material": deepcopy(entry.get("material") or {"family": "asphalt", "grade": "VG-40"}),
                "appearance": deepcopy(entry.get("appearance") or {"color_hex": "#334155"}),
                "universal": univ,
                "visible": True,
                "metadata": {},
            }
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="civil",
                    entity_id=ent.entity_id,
                    extras={
                        "cad2d_kind": "civil_corridor_edge",
                        "points_xy": [list(p) for p in ent.points],
                        "grounded_support": True,
                    },
                )
            )

        elif isinstance(ent, CivilDrainageNode2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_plumb_pump_tank")
            depth_m = max(0.5, ent.ground_elev_m - ent.invert_elev_m)
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=ent.node_name or f"Manhole {ent.entity_id}",
                layer="drainage",
                category="manhole",
                position_m=(
                    round(ent.center[0], 4),
                    round(ent.center[1], 4),
                    round(0.5 * (ent.ground_elev_m + ent.invert_elev_m), 4),
                ),
                dimension_overrides_mm={
                    "diameter_mm": round(ent.diameter_m * 1000.0, 2),
                    "width_mm": round(ent.diameter_m * 1000.0, 2),
                    "thickness_mm": round(ent.diameter_m * 1000.0, 2),
                    "height_mm": round(depth_m * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="civil",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "civil_drainage_node", "grounded_support": True},
                )
            )

        elif isinstance(ent, CivilDrainagePipe2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "mep_plumb_supply_drain_pipe")
            dx, dy = ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]
            seg_len = max(0.1, math.hypot(dx, dy))
            mx, my = 0.5 * (ent.start[0] + ent.end[0]), 0.5 * (ent.start[1] + ent.end[1])
            mz = 0.5 * (ent.start_invert_m + ent.end_invert_m)
            yaw = math.degrees(math.atan2(dy, dx))
            comp = build_mep_component(
                catalog_id=cid,
                component_id=uid,
                variant_id=vid,
                name=f"Drain Pipe {ent.entity_id}",
                layer="drainage",
                category="drain_pipe",
                position_m=(round(mx, 4), round(my, 4), round(mz, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                centerline_m=[
                    (round(ent.start[0], 4), round(ent.start[1], 4), round(ent.start_invert_m, 4)),
                    (round(ent.end[0], 4), round(ent.end[1], 4), round(ent.end_invert_m, 4)),
                ],
                dimension_overrides_mm={
                    "nominal_dia_mm": round(ent.diameter_mm, 2),
                    "length_mm": round(seg_len * 1000.0, 2),
                },
            )
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="civil",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "civil_drainage_pipe"},
                )
            )

        elif isinstance(ent, CivilRetainingWall2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "geo.retaining.wall")
            dx, dy = ent.end[0] - ent.start[0], ent.end[1] - ent.start[1]
            seg_len = max(0.2, math.hypot(dx, dy))
            mx, my = 0.5 * (ent.start[0] + ent.end[0]), 0.5 * (ent.start[1] + ent.end[1])
            yaw = math.degrees(math.atan2(dy, dx))
            comp = build_geotech_component(
                cid,
                component_id=uid,
                variant_id=vid,
                position_m=(round(mx, 4), round(my, 4), round(0.5 * ent.height_m, 4)),
                rotation_deg=(0.0, 0.0, round(yaw, 4)),
                custom_dimensions={
                    "length_mm": round(seg_len * 1000.0, 2),
                    "width_mm": round(seg_len * 1000.0, 2),
                    "thickness_mm": round(ent.stem_thickness_m * 1000.0, 2),
                    "height_mm": round(ent.height_m * 1000.0, 2),
                },
                embedment_m=round(0.2 * ent.height_m, 3),
                name_override=f"Retaining Wall {ent.entity_id}",
                layer_override="retaining_wall",
            )
            comp["geometry"]["size"] = [round(seg_len, 4), round(ent.stem_thickness_m, 4), round(ent.height_m, 4)]
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="civil",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "civil_retaining_wall"},
                )
            )

        elif isinstance(ent, CivilBorehole2D):
            cid, vid = _pick_valid_variant(ent.catalog_id, ent.variant_id, "geo.soil.stratum")
            comp = build_geotech_component(
                cid,
                component_id=uid,
                variant_id=vid,
                position_m=(round(ent.position[0], 4), round(ent.position[1], 4), round(-0.5 * ent.depth_m, 4)),
                custom_dimensions={
                    "diameter_mm": 300.0,
                    "height_mm": round(ent.depth_m * 1000.0, 2),
                },
                groundwater_elev_m=ent.water_table_m,
                stratum_soil_type=ent.strata_summary or None,
                name_override=ent.borehole_id or f"BH-{ent.entity_id}",
                layer_override="soil",
            )
            comp["geometry"]["size"] = [0.3, 0.3, round(ent.depth_m, 4)]
            components.append(
                _stamp_sync_metadata(
                    comp,
                    element_uid=uid,
                    studio_id="civil",
                    entity_id=ent.entity_id,
                    extras={"cad2d_kind": "civil_borehole", "soil_sbc_kpa": ent.soil_sbc_kpa},
                )
            )

    if grid_records:
        extra_meta["structural_grids"] = grid_records
    if alignment_records:
        extra_meta["civil_alignments"] = alignment_records
    return components, extra_meta


def project_2d_delta_to_3d_working_model(
    db: Session,
    project_id: int,
    studio_id: StudioLiteral,
    cad_doc: CadDocumentV1,
    user_id: int,
) -> dict[str, Any]:
    """Project 2D drafting document into StudioWorkingModel.authoritative_doc_json (Single-Writer Safe)."""
    resolved_studio = _validate_studio_id(studio_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "PROJECT_NOT_FOUND", "message": f"Project {project_id} not found."},
        )

    swm = (
        db.query(StudioWorkingModel)
        .filter(
            StudioWorkingModel.project_id == project_id,
            StudioWorkingModel.studio_id == resolved_studio,
        )
        .first()
    )
    head = db.get(ProjectHead, project_id, populate_existing=True)
    scenario_id = head.canonical_scenario_id if head is not None else None
    if swm is None:
        base_doc = _build_default_authoritative_doc(components=[])
        base_doc.update({
            "schema_version": 1,
            "project_id": project_id,
            "scenario_id": scenario_id or 1,
            "project_type": project.project_type if project.project_type != "unclassified" else "building",
            "units": "metric",
            "origin": dict(cad_doc.project_origin_enu),
            "generator_parameters": {},
            "metadata": {"studio_id": resolved_studio, "source": "cad2d_studio_sync"},
        })
        base_sha = _canonical_sha256(base_doc)
        swm = StudioWorkingModel(
            project_id=project_id,
            studio_id=resolved_studio,
            status="draft",
            working_revision_number=0,
            working_etag=make_working_etag(resolved_studio, 0, base_sha),
            working_doc_sha256=base_sha,
            base_federated_revision_id=head.head_revision_id if head else None,
            authoritative_doc_json=base_doc,
            pending_ai_proposals_json=[],
            updated_by=user_id,
        )
        db.add(swm)
        db.flush()

    synced_comps, extra_meta = translate_2d_doc_to_studio_components(cad_doc, resolved_studio)  # type: ignore[arg-type]
    synced_uids = {get_element_uid(c) for c in synced_comps}

    if isinstance(swm.authoritative_doc_json, dict):
        merged_doc = deepcopy(swm.authoritative_doc_json)
    else:
        merged_doc = _build_default_authoritative_doc(components=[])
    merged_doc.setdefault("schema_version", 1)
    merged_doc.setdefault("project_id", project_id)
    merged_doc.setdefault("scenario_id", scenario_id or 1)
    merged_doc.setdefault("project_type", project.project_type if project.project_type != "unclassified" else "building")
    merged_doc.setdefault("units", "metric")
    merged_doc.setdefault("generator_parameters", {})
    preserved_comps = [
        c
        for c in (merged_doc.get("components") or [])
        if isinstance(c, dict)
        and (c.get("metadata") or {}).get("source") != "cad2d_studio_sync"
        and get_element_uid(c) not in synced_uids
    ]
    merged_doc["components"] = [*preserved_comps, *synced_comps]
    merged_doc["origin"] = dict(cad_doc.project_origin_enu)
    meta = dict(merged_doc.get("metadata") or {})
    meta.update(extra_meta)

    _, cad_blob_sha, _ = _serialize_cad_doc(cad_doc)
    meta["cad_2d_ref"] = {
        "studio_id": resolved_studio,
        "blob_sha256": cad_blob_sha,
    }
    merged_doc["metadata"] = meta

    qa_report = (
        evaluate_pre_save_bim_qa(merged_doc, strict_catalog_identity=True)
        if merged_doc["components"]
        else {"passed": True, "gates": {}, "errors": []}
    )
    if not qa_report.get("passed", False):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "BIM_QA_FAILED",
                "message": "2D-to-3D working model sync failed catalog/BIM QA checks.",
                "bim_qa": qa_report,
            },
        )

    next_rev_no = int(swm.working_revision_number or 0) + 1
    working_doc_sha = _canonical_sha256(merged_doc)
    working_etag = make_working_etag(resolved_studio, next_rev_no, working_doc_sha)

    swm.authoritative_doc_json = merged_doc
    swm.cad2d_blob_sha256 = cad_blob_sha
    swm.working_doc_sha256 = working_doc_sha
    swm.working_revision_number = next_rev_no
    swm.working_etag = working_etag
    swm.status = "draft"
    swm.updated_by = user_id

    if head is not None:
        head.event_sequence = int(head.event_sequence or 0) + 1
        db.add(
            ProjectEvent(
                project_id=project_id,
                sequence=head.event_sequence,
                event_type="studio.draft_saved",
                revision_id=head.head_revision_id,
                etag=working_etag,
                actor_id=user_id,
                studio_id=resolved_studio,
                payload_json={
                    "studio_id": resolved_studio,
                    "source": "cad2d_to_3d_sync",
                    "cad2d_blob_sha256": cad_blob_sha,
                    "working_revision_number": next_rev_no,
                    "synced_component_count": len(synced_comps),
                },
            )
        )

    db.commit()
    db.refresh(swm)
    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "working_revision_number": int(swm.working_revision_number),
        "working_etag": swm.working_etag,
        "working_doc_sha256": swm.working_doc_sha256,
        "cad2d_blob_sha256": swm.cad2d_blob_sha256,
        "synced_component_count": len(synced_comps),
        "preserved_component_count": len(preserved_comps),
        "qa_passed": bool(qa_report.get("passed", True)),
        "bim_qa": qa_report,
        "document": merged_doc,
    }


def _endpoint_pair_from_comp(
    px: float,
    py: float,
    length_m: float,
    yaw_deg: float,
) -> tuple[tuple[float, float], tuple[float, float]]:
    rad = math.radians(yaw_deg)
    hx = 0.5 * length_m * math.cos(rad)
    hy = 0.5 * length_m * math.sin(rad)
    return (round(px - hx, 6), round(py - hy, 6)), (round(px + hx, 6), round(py + hy, 6))


def _recompute_discipline_dimensions(doc: CadDocumentV1, dirty_ids: set[str]) -> list[str]:
    """Refresh Dimension2D annotations tied to discipline entities (beams/columns/footings/etc.)."""
    if not dirty_ids:
        return []
    ent_map = {e.entity_id: e for e in doc.entities}
    updated: list[str] = []
    for ent in doc.entities:
        if not isinstance(ent, Dimension2D):
            continue
        if not any(aid in dirty_ids for aid in ent.associated_entity_ids):
            continue
        target = next((ent_map.get(aid) for aid in ent.associated_entity_ids if aid in ent_map), None)
        if target is None:
            continue
        if hasattr(target, "start") and hasattr(target, "end"):
            s = getattr(target, "start")
            e = getattr(target, "end")
            ent.p1 = (float(s[0]), float(s[1]))
            ent.p2 = (float(e[0]), float(e[1]))
            val = round(math.hypot(e[0] - s[0], e[1] - s[1]), 6)
            ent.measured_value = val
            ent.label_text = f"{val:.3f} m"
            updated.append(ent.entity_id)
        elif hasattr(target, "center"):
            c = getattr(target, "center")
            ent.p1 = (float(c[0]), float(c[1]))
            val = round(math.hypot(ent.p2[0] - c[0], ent.p2[1] - c[1]), 6)
            ent.measured_value = val
            ent.label_text = f"{val:.3f} m"
            updated.append(ent.entity_id)
    return updated


def _extract_component_spatial(
    comp: dict[str, Any],
    *,
    min_size: float = 0.05,
) -> tuple[float, float, float, float, float, float, float]:
    """Extract (px, py, pz, sx, sy, sz, yaw) preferring comp['transform'] over comp['geometry']."""
    geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
    xform = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_place = univ.get("placement") if isinstance(univ.get("placement"), dict) else {}

    pos = xform.get("position") or geom.get("position") or u_place.get("position_m") or [0.0, 0.0, 0.0]
    rot = xform.get("rotation_deg") or geom.get("rotation_deg") or u_place.get("rotation_deg") or [0.0, 0.0, 0.0]
    scale = xform.get("scale") or geom.get("scale") or u_place.get("scale") or [1.0, 1.0, 1.0]
    size = geom.get("size") or [1.0, 1.0, 1.0]

    scx = abs(float(scale[0])) if len(scale) >= 1 and float(scale[0]) != 0.0 else 1.0
    scy = abs(float(scale[1])) if len(scale) >= 2 and float(scale[1]) != 0.0 else 1.0
    scz = abs(float(scale[2])) if len(scale) >= 3 and float(scale[2]) != 0.0 else 1.0

    px = float(pos[0]) if len(pos) >= 1 else 0.0
    py = float(pos[1]) if len(pos) >= 2 else 0.0
    pz = float(pos[2]) if len(pos) >= 3 else 0.0
    sx = max(min_size, (float(size[0]) if len(size) >= 1 else 1.0) * scx)
    sy = max(min_size, (float(size[1]) if len(size) >= 2 else 1.0) * scy)
    sz = max(min_size, (float(size[2]) if len(size) >= 3 else 1.0) * scz)
    yaw = float(rot[2]) if len(rot) >= 3 else 0.0
    return px, py, pz, sx, sy, sz, yaw


def _synthesize_new_2d_entity(
    comp: dict[str, Any],
    *,
    uid: str,
    studio_id: str,
    sheet_id: str,
) -> Any:
    px, py, pz, sx, sy, sz, yaw = _extract_component_spatial(comp, min_size=0.1)
    cat_id = str(comp.get("catalog_id") or "")
    var_id = str(comp.get("variant_id") or "")
    layer = str(comp.get("layer") or "").lower()
    cat = str(comp.get("category") or "").lower()

    if studio_id == "structural":
        if "footing" in cat_id or "footing" in layer or "foundations" in layer:
            return Footing2D(
                entity_id=new_entity_id("fndn"),
                element_uid=uid,
                layer="S-FNDN",
                sheet_id=sheet_id,
                center=(px, py),
                width_m=sx,
                length_m=sy,
                thickness_m=sz,
                rotation_deg=yaw,
                catalog_id=cat_id or "geo.shallow.pad_footing",
                variant_id=var_id or "PAD-FLAT-2x2",
            )
        if "beam" in cat_id or "beam" in layer or sx > sy * 1.8:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return StructuralBeam2D(
                entity_id=new_entity_id("sbm"),
                element_uid=uid,
                layer="S-BEAM",
                sheet_id=sheet_id,
                start=p0,
                end=p1,
                width_m=sy,
                depth_m=sz,
                elevation_m=pz,
                catalog_id=cat_id or "str_rcc_beam",
                variant_id=var_id or "RCC-BM-300X500",
            )
        if "slab" in cat_id or "slab" in layer:
            hx, hy = 0.5 * sx, 0.5 * sy
            return StructuralSlab2D(
                entity_id=new_entity_id("sslb"),
                element_uid=uid,
                layer="S-SLAB",
                sheet_id=sheet_id,
                polygon_xy=[(px - hx, py - hy), (px + hx, py - hy), (px + hx, py + hy), (px - hx, py + hy)],
                thickness_m=sz,
                elevation_m=pz + 0.5 * sz,
                catalog_id=cat_id or "str_rcc_slab",
                variant_id=var_id or "RCC-SLAB-150",
            )
        return StructuralColumn2D(
            entity_id=new_entity_id("scol"),
            element_uid=uid,
            layer="S-COLS",
            sheet_id=sheet_id,
            center=(px, py),
            width_m=sx,
            depth_m=sy,
            height_m=sz,
            rotation_deg=yaw,
            catalog_id=cat_id or "str_rcc_column",
            variant_id=var_id or "RCC-COL-400X400",
        )

    if studio_id == "mepf":
        if "duct" in cat_id or "duct" in cat:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return MepfDuctRun2D(
                entity_id=new_entity_id("duct"),
                element_uid=uid,
                layer="M-DUCT",
                sheet_id=sheet_id,
                points=[p0, p1],
                width_m=sy,
                height_m=sz,
                elevation_m=pz,
                catalog_id=cat_id or "mep_hvac_duct_rect",
                variant_id=var_id or "DUCT-600X300",
            )
        if "tray" in cat_id or "tray" in cat:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return MepfCableTray2D(
                entity_id=new_entity_id("tray"),
                element_uid=uid,
                layer="E-TRAY",
                sheet_id=sheet_id,
                points=[p0, p1],
                width_m=sy,
                height_m=sz,
                elevation_m=pz,
                catalog_id=cat_id or "mep_elec_cable_tray",
                variant_id=var_id or "TRAY-300X75-PERF",
            )
        if "pipe" in cat_id or "sprinkler" in cat_id or "pipe" in cat:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return MepfPipeRun2D(
                entity_id=new_entity_id("pipe"),
                element_uid=uid,
                layer="P-PIPE",
                sheet_id=sheet_id,
                points=[p0, p1],
                elevation_m=pz,
                catalog_id=cat_id or "mep_plumb_supply_drain_pipe",
                variant_id=var_id or "CW-PPR-DN100",
            )
        return MepfEquipment2D(
            entity_id=new_entity_id("eqpm"),
            element_uid=uid,
            layer="M-EQPM",
            sheet_id=sheet_id,
            center=(px, py),
            width_m=sx,
            depth_m=sy,
            height_m=sz,
            elevation_m=pz - 0.5 * sz,
            rotation_deg=yaw,
            catalog_id=cat_id or "mep_hvac_plant",
            variant_id=var_id or "AHU-12000CFM",
        )

    if studio_id == "civil":
        if "retaining" in cat_id or "retaining" in layer:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return CivilRetainingWall2D(
                entity_id=new_entity_id("rwall"),
                element_uid=uid,
                layer="C-WALL",
                sheet_id=sheet_id,
                start=p0,
                end=p1,
                height_m=sz,
                stem_thickness_m=sy,
                catalog_id=cat_id or "geo.retaining.wall",
                variant_id=var_id or "CANT-H4.5M",
            )
        if "manhole" in cat or "pump_tank" in cat_id:
            return CivilDrainageNode2D(
                entity_id=new_entity_id("mh"),
                element_uid=uid,
                layer="C-DRNG",
                sheet_id=sheet_id,
                center=(px, py),
                diameter_m=max(0.5, max(sx, sy)),
                ground_elev_m=pz + 0.5 * sz,
                invert_elev_m=pz - 0.5 * sz,
                catalog_id=cat_id or "mep_plumb_pump_tank",
                variant_id=var_id or "MANHOLE-IC-900",
            )
        if "pipe" in cat_id or "drain" in cat:
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            return CivilDrainagePipe2D(
                entity_id=new_entity_id("drnp"),
                element_uid=uid,
                layer="C-PIPE",
                sheet_id=sheet_id,
                start=p0,
                end=p1,
                start_invert_m=pz,
                end_invert_m=pz,
                catalog_id=cat_id or "mep_plumb_supply_drain_pipe",
                variant_id=var_id or "SAN-UPVC-DN160-1PCT",
            )
        p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
        return CivilCorridorEdge2D(
            entity_id=new_entity_id("corr"),
            element_uid=uid,
            layer="C-CORR",
            sheet_id=sheet_id,
            points=[p0, p1],
            carriageway_width_m=sy,
            elevation_m=pz,
            catalog_id=cat_id or "tr.road.flexible_pavement",
            variant_id=var_id or "HWY-4LANE-FLEX",
        )

    # Architecture fallback
    p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
    if "wall" in cat_id or "wall" in layer:
        return Wall2D(
            entity_id=new_entity_id("w"),
            element_uid=uid,
            layer="A-WALL",
            sheet_id=sheet_id,
            start=p0,
            end=p1,
            thickness_m=sy,
            height_m=sz,
        )
    return Line2D(
        entity_id=new_entity_id("ln"),
        element_uid=uid,
        layer="A-WALL",
        sheet_id=sheet_id,
        start=p0,
        end=p1,
    )


def project_3d_delta_to_2d_sheets(
    db: Session,
    project_id: int,
    studio_id: StudioLiteral,
    updated_components: list[dict[str, Any]],
    user_id: int,
) -> dict[str, Any]:
    """Incrementally project 3D component updates into 2D entities by element_uid and recompute associativity."""
    resolved_studio = _validate_studio_id(studio_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "PROJECT_NOT_FOUND", "message": f"Project {project_id} not found."},
        )

    state = _load_current_cad_state(db, project_id, studio_id=resolved_studio)
    cur_doc: CadDocumentV1 = state["document"]
    next_doc = cur_doc.model_copy(deep=True)

    # Index mutable 2D collections by element_uid and entity_id
    ent_by_key: dict[str, int] = {}
    for idx, e in enumerate(next_doc.entities):
        ent_by_key[e.entity_id] = idx
        if e.element_uid:
            ent_by_key[e.element_uid] = idx

    wall_by_key: dict[str, int] = {}
    for idx, w in enumerate(next_doc.walls):
        wall_by_key[w.entity_id] = idx
        if w.element_uid:
            wall_by_key[w.element_uid] = idx

    dirty_ids: set[str] = set()
    updated_entity_ids: list[str] = []
    created_entity_ids: list[str] = []

    for comp in updated_components:
        if not isinstance(comp, dict):
            continue
        uid = get_element_uid(comp)
        if not uid:
            continue
        px, py, pz, sx, sy, sz, yaw = _extract_component_spatial(comp, min_size=0.05)
        cat_id = str(comp.get("catalog_id") or "")
        var_id = str(comp.get("variant_id") or "")
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}

        if uid in wall_by_key:
            w = next_doc.walls[wall_by_key[uid]]
            p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
            w.start = p0
            w.end = p1
            w.thickness_m = sy
            w.height_m = sz
            dirty_ids.add(w.entity_id)
            updated_entity_ids.append(w.entity_id)
            continue

        if uid in ent_by_key:
            ent = next_doc.entities[ent_by_key[uid]]
            if isinstance(ent, StructuralColumn2D):
                ent.center = (px, py)
                ent.width_m = sx
                ent.depth_m = sy
                ent.height_m = sz
                ent.rotation_deg = yaw
                if cat_id:
                    ent.catalog_id = cat_id
                if var_id:
                    ent.variant_id = var_id
            elif isinstance(ent, StructuralBeam2D):
                p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
                ent.start = p0
                ent.end = p1
                ent.width_m = sy
                ent.depth_m = sz
                ent.elevation_m = pz
                if cat_id:
                    ent.catalog_id = cat_id
                if var_id:
                    ent.variant_id = var_id
            elif isinstance(ent, StructuralSlab2D):
                pts_xy = meta.get("points_xy")
                if isinstance(pts_xy, list) and len(pts_xy) >= 3:
                    ent.polygon_xy = [(float(p[0]), float(p[1])) for p in pts_xy]
                else:
                    old_cx = sum(p[0] for p in ent.polygon_xy) / len(ent.polygon_xy)
                    old_cy = sum(p[1] for p in ent.polygon_xy) / len(ent.polygon_xy)
                    dx, dy = px - old_cx, py - old_cy
                    ent.polygon_xy = [(p[0] + dx, p[1] + dy) for p in ent.polygon_xy]
                ent.thickness_m = sz
                ent.elevation_m = pz + 0.5 * sz
            elif isinstance(ent, Footing2D):
                ent.center = (px, py)
                ent.width_m = sx
                ent.length_m = sy
                ent.thickness_m = sz
                ent.rotation_deg = yaw
                if cat_id:
                    ent.catalog_id = cat_id
                if var_id:
                    ent.variant_id = var_id
            elif isinstance(ent, (MepfDuctRun2D, MepfPipeRun2D, MepfCableTray2D, CivilCorridorEdge2D)):
                pts_xy = meta.get("points_xy")
                if isinstance(pts_xy, list) and len(pts_xy) >= 2:
                    ent.points = [(float(p[0]), float(p[1])) for p in pts_xy]
                else:
                    p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
                    ent.points = [p0, p1]
                if hasattr(ent, "elevation_m"):
                    ent.elevation_m = pz
                if isinstance(ent, MepfDuctRun2D):
                    ent.width_m = sy
                    ent.height_m = sz
            elif isinstance(ent, MepfEquipment2D):
                ent.center = (px, py)
                ent.width_m = sx
                ent.depth_m = sy
                ent.height_m = sz
                ent.elevation_m = pz - 0.5 * sz
                ent.rotation_deg = yaw
            elif isinstance(ent, MepfRiser2D):
                ent.center = (px, py)
                ent.radius_m = max(0.05, 0.5 * max(sx, sy))
            elif isinstance(ent, CivilDrainageNode2D):
                ent.center = (px, py)
                ent.diameter_m = max(0.2, max(sx, sy))
                ent.ground_elev_m = pz + 0.5 * sz
                ent.invert_elev_m = pz - 0.5 * sz
            elif isinstance(ent, (CivilDrainagePipe2D, CivilRetainingWall2D, Line2D)):
                p0, p1 = _endpoint_pair_from_comp(px, py, sx, yaw)
                ent.start = p0
                ent.end = p1
                if isinstance(ent, CivilRetainingWall2D):
                    ent.stem_thickness_m = sy
                    ent.height_m = sz
            elif isinstance(ent, CivilBorehole2D):
                ent.position = (px, py)
                ent.depth_m = sz
            dirty_ids.add(ent.entity_id)
            updated_entity_ids.append(ent.entity_id)
        else:
            created = _synthesize_new_2d_entity(
                comp,
                uid=uid,
                studio_id=resolved_studio,
                sheet_id=next_doc.active_sheet_id,
            )
            if isinstance(created, Wall2D):
                next_doc.walls.append(created)
                wall_by_key[created.entity_id] = len(next_doc.walls) - 1
                wall_by_key[uid] = len(next_doc.walls) - 1
            else:
                next_doc.entities.append(created)
                ent_by_key[created.entity_id] = len(next_doc.entities) - 1
                ent_by_key[uid] = len(next_doc.entities) - 1
            dirty_ids.add(created.entity_id)
            created_entity_ids.append(created.entity_id)

    assoc_ids = recompute_dependents(next_doc, dirty_ids=dirty_ids)
    disc_assoc = _recompute_discipline_dimensions(next_doc, dirty_ids)
    for aid in disc_assoc:
        if aid not in assoc_ids:
            assoc_ids.append(aid)

    cmd_id = f"sync3d2d-{uuid.uuid4().hex[:16]}"
    next_seq, new_etag, next_sha = _commit_cad_delta(
        db,
        project=project,
        actor_id=user_id,
        command_id=cmd_id,
        base_doc=cur_doc,
        base_sha=state["blob_sha256"],
        next_doc=next_doc,
        cur_seq=state["journal_seq"],
        ops_payload={
            "action": "sync_3d_to_2d",
            "studio_id": resolved_studio,
            "updated_entity_ids": updated_entity_ids,
            "created_entity_ids": created_entity_ids,
            "associative_updated_ids": assoc_ids,
        },
        inverse_payload={
            "kind": "snapshot_restore",
            "before_blob_sha256": state["blob_sha256"],
        },
        event_summary={
            "action": "sync_3d_to_2d",
            "updated_entity_ids": updated_entity_ids,
            "created_entity_ids": created_entity_ids,
            "associative_updated_ids": assoc_ids,
        },
        studio_id=resolved_studio,
    )

    swm = (
        db.query(StudioWorkingModel)
        .filter(
            StudioWorkingModel.project_id == project_id,
            StudioWorkingModel.studio_id == resolved_studio,
        )
        .first()
    )
    if swm is not None:
        swm.cad2d_blob_sha256 = next_sha
        db.commit()

    return {
        "project_id": project_id,
        "studio_id": resolved_studio,
        "journal_seq": next_seq,
        "cad_etag": new_etag,
        "blob_sha256": next_sha,
        "updated_entity_ids": updated_entity_ids,
        "created_entity_ids": created_entity_ids,
        "associative_updated_ids": assoc_ids,
        "document": next_doc.model_dump(mode="json"),
    }


def extract_analytical_overlay(cad_doc: CadDocumentV1) -> dict[str, Any]:
    """Build read-only analytical centerline/node overlay separated from mutable CadDocumentV1 drafting entities."""
    nodes: list[dict[str, Any]] = []
    members: list[dict[str, Any]] = []
    node_idx: dict[tuple[float, float, float], str] = {}

    def _intern_node(x: float, y: float, z: float) -> str:
        key = (round(x, 3), round(y, 3), round(z, 3))
        if key not in node_idx:
            nid = f"N{len(nodes) + 1}"
            node_idx[key] = nid
            nodes.append({"node_id": nid, "xyz_m": list(key)})
        return node_idx[key]

    for ent in cad_doc.entities:
        if isinstance(ent, StructuralBeam2D):
            ni = _intern_node(ent.start[0], ent.start[1], ent.elevation_m)
            nj = _intern_node(ent.end[0], ent.end[1], ent.elevation_m)
            members.append({
                "kind": "beam_axis",
                "entity_id": ent.entity_id,
                "element_uid": ent.element_uid,
                "node_i": ni,
                "node_j": nj,
            })
        elif isinstance(ent, StructuralColumn2D):
            col_base_z = float(ent.storey_index) * 3.6
            ni = _intern_node(ent.center[0], ent.center[1], col_base_z)
            nj = _intern_node(ent.center[0], ent.center[1], col_base_z + ent.height_m)
            members.append({
                "kind": "column_axis",
                "entity_id": ent.entity_id,
                "element_uid": ent.element_uid,
                "node_i": ni,
                "node_j": nj,
            })
        elif isinstance(ent, CivilDrainagePipe2D):
            ni = _intern_node(ent.start[0], ent.start[1], ent.start_invert_m)
            nj = _intern_node(ent.end[0], ent.end[1], ent.end_invert_m)
            members.append({
                "kind": "hydraulic_link",
                "entity_id": ent.entity_id,
                "element_uid": ent.element_uid,
                "node_i": ni,
                "node_j": nj,
            })

    return {
        "view_kind": "analytical_read_only",
        "mutable": False,
        "studio_id": cad_doc.studio_id,
        "nodes": nodes,
        "members": members,
    }


def separate_analytical_and_drafting_views(cad_doc: CadDocumentV1) -> dict[str, Any]:
    """Return strictly separated mutable drafting sheet view and read-only analytical view."""
    analytical = extract_analytical_overlay(cad_doc)
    drafting_ids = [e.entity_id for e in cad_doc.entities] + [w.entity_id for w in cad_doc.walls]
    return {
        "drafting": {
            "mutable": True,
            "studio_id": cad_doc.studio_id,
            "entity_count": len(drafting_ids),
            "entity_ids": drafting_ids,
        },
        "analytical": analytical,
    }
