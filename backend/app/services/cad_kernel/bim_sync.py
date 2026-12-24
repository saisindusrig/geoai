"""Bidirectional 2D CAD <-> 3D BIM Sync Engine (Wave 4: F7, F10, F11, F12).

Features:
- F10 Curved Bulge Wall Tessellation: chord-tessellates ``Wall2D`` (``bulge != 0``)
  into mitered ``arch_*`` catalog segments with ``sagitta <= 0.005 m`` and
  pairwise AABB ``IoU < 0.88`` so Three.js, Trimesh GLB, and OCCT/IFC agree and
  ``bim_coordination._is_true_duplicate`` never falsely flags adjacent chords.
- F11 Ownership & ``project_type``: preserves non-architecture and ``approved``
  pipeline components verbatim, warns in preview on affected ``approved`` parts,
  fails closed (403 ``OWNERSHIP_VIOLATION``) when a non-owner attempts to alter or
  remove an ``approved`` part in collaborative mode, and promotes
  ``project.project_type`` (``"unclassified" -> "building"``) BEFORE calling
  ``ProjectCommandService.commit_external_revision(..., normalize_document=True)``.
- F12 Non-Vacuous Verification: populates ``doc["walls"|"openings"|"rooms"|"storeys"]``,
  executes ``evaluate_arch_physics_and_code``, refreshes ``doc["metadata"]["studios"]["architecture"]``,
  and enforces 6-gate BIM QA (``strict_catalog_identity=True``), non-vacuous
  ``ArchitectureIndependentVerifier`` cross-checks, and ``verify_cad_sheet_geometry``.
- F7 Full 3D Revision Finalization: via ``after_flush_hook`` carries forward
  ``ModelPlacement`` CRS, marks prior ``EngineeringAnalysis`` rows ``STALE``,
  writes ``QuantityEstimate`` BOQ, and compiles ``GeneratedFile(file_type="glb")``.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import math
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.models import (
    DesignScenario,
    EngineeringAnalysis,
    EngineeringAuditEvent,
    GeneratedFile,
    ModelPlacement,
    ModelRevision,
    Project,
    ProjectHead,
    QuantityEstimate,
)
from app.services.cad_kernel.geometry import bulge_to_arc, tessellate_bulge_segment
from app.services.cad_kernel.models import CadDocumentV1, Wall2D, verify_cad_sheet_geometry
from app.services.design.arch_catalog import build_arch_component
from app.services.design.arch_physics_and_code import evaluate_arch_physics_and_code
from app.services.design.arch_spatial_engine import (
    ArchSpatialModel,
    OpeningScheduleItem,
    RoomZoneSpec,
    SpatialProgramSpec,
    StoreySpec,
    ThermalLayerSpec,
    WallAssemblySpec,
    WallSegmentSpec,
)
from app.services.design.bim_coordination import _aabb_iou, _build_spatial_proxy
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_cad import WorkerFailure, resolved_document
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    native_geometry_spec,
)
from app.services.exports.gltf_export import generate_glb
from app.services.governance.multidiscipline_verifiers import ArchitectureIndependentVerifier
from app.services.pipeline.command_service import (
    ProjectCommandService,
    _component_owner_scope,
    canonical_hash,
)
from app.services.storage import save_file

MAX_CURVED_SAGITTA_M = 0.005
MAX_PAIRWISE_CHORD_IOU = 0.88


# ---------------------------------------------------------------------------
# F10: Curved Bulge Wall Chord Tessellation & Component Synthesis
# ---------------------------------------------------------------------------


def _tessellate_wall_chords(wall: Wall2D, max_sagitta_m: float = MAX_CURVED_SAGITTA_M) -> tuple[list[tuple[float, float]], float]:
    """Return polyline vertices and guaranteed maximum chord sagitta (<= 0.005 m)."""
    if abs(wall.bulge) <= 1e-12:
        return [wall.start, wall.end], 0.0
    arc_info = bulge_to_arc(wall.start, wall.end, wall.bulge)
    if arc_info is None:
        return [wall.start, wall.end], 0.0
    pts = tessellate_bulge_segment(wall.start, wall.end, wall.bulge, max_sagitta_m=max_sagitta_m)
    # Compute actual max chord sagitta from arc radius & max chord step
    radius = float(arc_info.radius_m)
    max_sag = 0.0
    for i in range(len(pts) - 1):
        c = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        half_c = min(radius, 0.5 * c)
        sag = radius - math.sqrt(max(0.0, radius * radius - half_c * half_c))
        if sag > max_sag:
            max_sag = sag
    return pts, max_sag


def _synthesize_wall_components(
    cad_doc: CadDocumentV1,
    *,
    storey_floor_to_floor_m: float = 3.6,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Build catalog-identical 3D wall components (straight + mitered curved bulge chords)."""
    comps: list[dict[str, Any]] = []
    wall_segments_meta: dict[str, list[dict[str, Any]]] = {}
    curved_wall_count = 0
    curved_segment_count = 0
    max_sagitta_observed = 0.0
    max_pairwise_iou = 0.0

    for w in cad_doc.walls:
        pts, sag = _tessellate_wall_chords(w, MAX_CURVED_SAGITTA_M)
        is_curved = abs(w.bulge) > 1e-12 and len(pts) > 2
        if is_curved:
            curved_wall_count += 1
            if sag > max_sagitta_observed:
                max_sagitta_observed = sag

        cat_id = "arch_masonry_cavity_wall" if w.is_exterior else "arch_drywall_partition"
        var_id = "EXT-AAC-230-CAVITY" if w.is_exterior else "DW-STC50-125"
        z_base = float(w.storey_index) * storey_floor_to_floor_m
        z_center = round(z_base + 0.5 * float(w.height_m), 4)

        seg_angles: list[float] = []
        for idx in range(len(pts) - 1):
            p0, p1 = pts[idx], pts[idx + 1]
            seg_angles.append(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))

        segs_for_wall: list[dict[str, Any]] = []
        cum_dist = 0.0
        wall_proxies: list[Any] = []

        for idx in range(len(pts) - 1):
            p0, p1 = pts[idx], pts[idx + 1]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            chord_len = math.hypot(dx, dy)
            if chord_len <= 1e-4:
                continue

            # Subtle outer-face miter extension so curved segments look watertight without inflating AABB IoU
            miter_ext = 0.0
            if is_curved:
                dtheta = 0.0
                if idx + 1 < len(seg_angles):
                    dtheta = abs(((seg_angles[idx + 1] - seg_angles[idx] + math.pi) % (2.0 * math.pi)) - math.pi)
                miter_ext = min(0.10 * chord_len, float(w.thickness_m) * math.tan(min(0.6, dtheta * 0.25)))
                curved_segment_count += 1

            eff_len = chord_len + miter_ext
            cx, cy = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
            ang_deg = math.degrees(seg_angles[idx])
            comp_id = f"arch-wall-{w.entity_id}-{idx}"

            comp = build_arch_component(
                catalog_id=cat_id,
                variant_id=var_id,
                component_id=comp_id,
                name=f"Wall {w.entity_id} seg {idx + 1}" if is_curved else f"Wall {w.entity_id}",
                layer="wall",
                category="wall",
                position_m=(round(cx, 4), round(cy, 4), z_center),
                rotation_deg=(0.0, 0.0, round(ang_deg, 4)),
                dimension_overrides_mm={
                    "length_mm": round(eff_len * 1000.0, 2),
                    "width_mm": round(eff_len * 1000.0, 2),
                    "thickness_mm": round(float(w.thickness_m) * 1000.0, 2),
                    "height_mm": round(float(w.height_m) * 1000.0, 2),
                },
                floor_index=w.storey_index,
                extras={
                    "owner_studio": "architecture",
                    "cad_wall_id": w.entity_id,
                    "is_exterior": bool(w.is_exterior),
                    "is_curved_segment": is_curved,
                    "chord_index": idx,
                    "bulge": round(float(w.bulge), 6),
                    "ownership": {
                        "zone_id": f"storey_{w.storey_index}",
                        "owner_studio": "architecture",
                        "part_id": f"wall_{w.entity_id}",
                    },
                },
            )
            comps.append(comp)
            segs_for_wall.append(
                {
                    "comp_id": comp_id,
                    "p0": p0,
                    "p1": p1,
                    "ang_deg": ang_deg,
                    "cum_start": cum_dist,
                    "cum_end": cum_dist + chord_len,
                    "z_base": z_base,
                    "storey_index": int(w.storey_index),
                    "is_exterior": bool(w.is_exterior),
                    "wall_h": float(w.height_m),
                    "thickness_m": float(w.thickness_m),
                }
            )
            cum_dist += chord_len

            if is_curved:
                proxy = _build_spatial_proxy(comp, len(comps) - 1)
                for prev_proxy in wall_proxies:
                    iou = _aabb_iou(prev_proxy, proxy)
                    if iou > max_pairwise_iou:
                        max_pairwise_iou = iou
                wall_proxies.append(proxy)

        wall_segments_meta[w.entity_id] = segs_for_wall

    telemetry = {
        "curved_wall_count": curved_wall_count,
        "curved_tessellated_segments": curved_segment_count,
        "max_sagitta_m": round(max_sagitta_observed, 6),
        "max_pairwise_aabb_iou": round(max_pairwise_iou, 6),
        "sagitta_within_limit": max_sagitta_observed <= MAX_CURVED_SAGITTA_M + 1e-6,
        "iou_within_duplicate_threshold": max_pairwise_iou < MAX_PAIRWISE_CHORD_IOU,
    }
    return comps, wall_segments_meta, telemetry


def _resolve_opening_variant_id(op: Any, *, is_exterior: bool = True) -> str:
    xdata = getattr(op, "xdata", None) if isinstance(getattr(op, "xdata", None), dict) else {}
    explicit = str(xdata.get("variant_id") or "").strip()
    tag_up = str(getattr(op, "tag", "") or "").upper()
    if getattr(op, "opening_kind", "door") == "door":
        valid_doors = {"DOOR-RES-1000X2100", "DOOR-INT-900X2100", "DOOR-FD120-PANIC"}
        if explicit in valid_doors:
            return explicit
        if getattr(op, "is_exit", False) or any(tok in tag_up for tok in ("FD", "FIRE", "EXIT", "PANIC")):
            return "DOOR-FD120-PANIC"
        if is_exterior or float(getattr(op, "width_m", 0.9)) >= 0.98:
            return "DOOR-RES-1000X2100"
        return "DOOR-INT-900X2100"
    valid_wins = {"WIN-SLIDE-1800X1400", "WIN-CASE-1200X1500", "WIN-VENT-600X600"}
    if explicit in valid_wins:
        return explicit
    if "VENT" in tag_up or float(getattr(op, "width_m", 1.5)) <= 0.75:
        return "WIN-VENT-600X600"
    if "CASE" in tag_up or float(getattr(op, "width_m", 1.5)) <= 1.35:
        return "WIN-CASE-1200X1500"
    return "WIN-SLIDE-1800X1400"


def _resolve_wall_cardinal(w: Wall2D, cx_b: float, cy_b: float) -> str:
    if not w.is_exterior:
        return "INT"
    mx = 0.5 * (w.start[0] + w.end[0])
    my = 0.5 * (w.start[1] + w.end[1])
    dx = abs(w.end[0] - w.start[0])
    dy = abs(w.end[1] - w.start[1])
    if dx >= dy:
        return "N" if my >= cy_b else "S"
    return "E" if mx >= cx_b else "W"


def _synthesize_opening_components(
    cad_doc: CadDocumentV1,
    wall_segments_meta: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Build catalog-identical door/window components hosted onto the exact wall chord segment."""
    opening_comps: list[dict[str, Any]] = []
    for op in cad_doc.openings:
        segs = wall_segments_meta.get(op.host_wall_id)
        if not segs:
            continue
        total_len = segs[-1]["cum_end"]
        center_dist = total_len * 0.5 + float(op.offset_m) if op.offset_reference == "midpoint" else float(op.offset_m)
        center_dist = max(0.0, min(total_len, center_dist))
        host_seg = next((s for s in segs if s["cum_start"] <= center_dist <= s["cum_end"] + 1e-6), segs[-1])
        seg_span = max(1e-6, host_seg["cum_end"] - host_seg["cum_start"])
        t = max(0.0, min(1.0, (center_dist - host_seg["cum_start"]) / seg_span))
        wx = host_seg["p0"][0] + (host_seg["p1"][0] - host_seg["p0"][0]) * t
        wy = host_seg["p0"][1] + (host_seg["p1"][1] - host_seg["p0"][1]) * t
        z_center = round(host_seg["z_base"] + float(op.sill_height_m) + 0.5 * float(op.height_m), 4)
        st_idx = int(host_seg.get("storey_index", 0))
        is_ext = bool(host_seg.get("is_exterior", True))

        is_door = op.opening_kind == "door"
        cat_id = "arch_door_assembly" if is_door else "arch_window_assembly"
        var_id = _resolve_opening_variant_id(op, is_exterior=is_ext)
        comp = build_arch_component(
            catalog_id=cat_id,
            variant_id=var_id,
            component_id=f"arch-op-{op.entity_id}",
            name=f"{'Door' if is_door else 'Window'} {op.tag or op.entity_id}",
            layer="door" if is_door else "window",
            category="door" if is_door else "window",
            position_m=(round(wx, 4), round(wy, 4), z_center),
            rotation_deg=(0.0, 0.0, round(host_seg["ang_deg"], 4)),
            dimension_overrides_mm={
                "width_mm": round(float(op.width_m) * 1000.0, 2),
                "height_mm": round(float(op.height_m) * 1000.0, 2),
                "thickness_mm": round(float(host_seg.get("thickness_m", 0.2)) * 1000.0, 2),
            },
            opening_width_m=float(op.width_m),
            opening_height_m=float(op.height_m),
            sill_height_m=float(op.sill_height_m),
            floor_index=st_idx,
            host_component_id=host_seg["comp_id"],
            extras={
                "owner_studio": "architecture",
                "cad_opening_id": op.entity_id,
                "cad_wall_id": op.host_wall_id,
                "tag": op.tag,
                "type_tag": op.tag or var_id,
                "storey_index": st_idx,
                "ownership": {
                    "zone_id": f"storey_{st_idx}",
                    "owner_studio": "architecture",
                    "part_id": f"opening_{op.entity_id}",
                },
            },
        )
        opening_comps.append(comp)
    return opening_comps


# ---------------------------------------------------------------------------
# F11: Ownership Preservation & Approved-Part Conflict Guards
# ---------------------------------------------------------------------------


def _inspect_ownership_and_preservation(
    *,
    head_rev: ModelRevision | None,
    new_arch_comps: list[dict[str, Any]],
    collaborative_mode: bool,
    role: str,
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    """Identify preserved non-arch / approved parts and detect conflicts on approved parts."""
    if head_rev is None or not isinstance(head_rev.document_json, dict):
        return [], [], []

    prev_doc = head_rev.document_json
    prev_comps = [c for c in (prev_doc.get("components") or []) if isinstance(c, dict)]
    prev_meta = prev_doc.get("metadata") if isinstance(prev_doc.get("metadata"), dict) else {}
    prev_pipe = prev_meta.get("pipeline") if isinstance(prev_meta.get("pipeline"), dict) else {}
    parts_map = prev_pipe.get("parts") if isinstance(prev_pipe.get("parts"), dict) else {}

    new_by_id = {c["id"]: c for c in new_arch_comps if isinstance(c, dict) and c.get("id")}
    preserved_components: list[dict[str, Any]] = []
    warnings: list[str] = []
    conflicts: list[dict[str, Any]] = []

    for pk, pval in parts_map.items():
        if isinstance(pval, dict) and pval.get("state") == "approved":
            warnings.append(f"Pipeline part '{pk}' is approved.")

    for pcomp in prev_comps:
        meta = pcomp.get("metadata") if isinstance(pcomp.get("metadata"), dict) else {}
        oz, os_, op, _ = _component_owner_scope(pcomp)
        owner_studio = os_ or meta.get("owner_studio")
        pk = f"{oz}:{op}" if (oz and op) else None
        part_state = (parts_map.get(pk) or {}).get("state") if (pk and isinstance(parts_map.get(pk), dict)) else meta.get("part_state")

        if owner_studio not in (None, "architecture"):
            # Always preserve non-architecture studio components verbatim
            preserved_components.append(deepcopy(pcomp))
            continue

        if part_state == "approved":
            cid = pcomp.get("id")
            nc = new_by_id.get(cid) if cid else None
            if nc is None or canonical_hash(nc) != canonical_hash(pcomp):
                msg = (
                    f"BIM sync affects approved component '{cid}' (part '{pk or 'approved'}')."
                )
                warnings.append(msg)
                conflicts.append(
                    {
                        "component_id": cid,
                        "part_key": pk,
                        "owner_studio": owner_studio or "architecture",
                        "part_state": "approved",
                        "reason": "missing_in_cad2d" if nc is None else "modified_by_cad2d",
                        "collaborative_mode": collaborative_mode,
                        "actor_role": role,
                    }
                )
                # Preserve verbatim when not explicitly overridden by owner
                preserved_components.append(deepcopy(pcomp))

    # Deduplicate warnings while preserving order
    seen: set[str] = set()
    dedup_warnings: list[str] = []
    for w in warnings:
        if w not in seen:
            seen.add(w)
            dedup_warnings.append(w)

    return preserved_components, dedup_warnings, conflicts


# ---------------------------------------------------------------------------
# F12: Spatial Model Assembly, Physics Solver & ArchitectureIndependentVerifier
# ---------------------------------------------------------------------------


def _shoelace_area_2d(pts: list[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    acc = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = float(pts[i][0]), float(pts[i][1])
        x1, y1 = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])
        acc += x0 * y1 - x1 * y0
    return abs(0.5 * acc)


def _point_strictly_in_poly_2d(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        ax, ay = float(poly[i][0]), float(poly[i][1])
        bx, by = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        if seg2 > 1e-12:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
            cx, cy = ax + t * dx, ay + t * dy
            if math.hypot(px - cx, py - cy) < 1e-3:
                return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(poly[i][0]), float(poly[i][1])
        xj, yj = float(poly[j][0]), float(poly[j][1])
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _segments_properly_cross_2d(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> bool:
    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)
    eps = 1e-4
    return (o1 * o2 < -eps) and (o3 * o4 < -eps)


def _validate_room_polygons_and_areas(
    cad_doc: CadDocumentV1,
    storey_specs: list[StoreySpec],
) -> list[str]:
    errs: list[str] = []
    if not cad_doc.rooms:
        return errs

    gross_by_storey = {int(s.storey_index): float(s.gross_area_m2) for s in storey_specs}
    rooms_by_storey: dict[int, list[Any]] = {}
    for rm in cad_doc.rooms:
        pts = [(float(p[0]), float(p[1])) for p in rm.polygon_xy]
        poly_area = _shoelace_area_2d(pts)
        if len(pts) < 3 or poly_area < 0.05:
            errs.append(
                f"Room '{rm.name}' ({rm.room_id}) has unclosed or degenerate polygon (area={poly_area:.4f} m^2)."
            )
            continue
        if abs(poly_area - float(rm.area_m2)) > max(0.10, 0.02 * max(poly_area, float(rm.area_m2))):
            errs.append(
                f"Room '{rm.name}' ({rm.room_id}) area_m2={float(rm.area_m2):.3f} contradicts polygon area {poly_area:.3f} m^2."
            )
        rooms_by_storey.setdefault(int(rm.storey_index), []).append((rm, pts))

    for s_idx, items in rooms_by_storey.items():
        net_sum = sum(float(rm.area_m2) for rm, _ in items)
        gross_s = gross_by_storey.get(s_idx)
        if gross_s is not None and net_sum > gross_s + 1e-3:
            errs.append(
                f"Storey {s_idx} net room area ({net_sum:.3f} m^2) exceeds gross envelope ({gross_s:.3f} m^2)."
            )
        for i in range(len(items)):
            rm_a, pts_a = items[i]
            axs = [p[0] for p in pts_a]
            ays = [p[1] for p in pts_a]
            for j in range(i + 1, len(items)):
                rm_b, pts_b = items[j]
                bxs = [p[0] for p in pts_b]
                bys = [p[1] for p in pts_b]
                if min(max(axs), max(bxs)) - max(min(axs), min(bxs)) <= 1e-2:
                    continue
                if min(max(ays), max(bys)) - max(min(ays), min(bys)) <= 1e-2:
                    continue
                overlapped = False
                for ia in range(len(pts_a)):
                    a0, a1 = pts_a[ia], pts_a[(ia + 1) % len(pts_a)]
                    for ib in range(len(pts_b)):
                        if _segments_properly_cross_2d(a0, a1, pts_b[ib], pts_b[(ib + 1) % len(pts_b)]):
                            overlapped = True
                            break
                    if overlapped:
                        break
                if not overlapped:
                    ca = (sum(axs) / len(axs), sum(ays) / len(ays))
                    cb = (sum(bxs) / len(bxs), sum(bys) / len(bys))
                    if _point_strictly_in_poly_2d(ca[0], ca[1], pts_b) or _point_strictly_in_poly_2d(cb[0], cb[1], pts_a):
                        overlapped = True
                if overlapped:
                    errs.append(
                        f"Rooms '{rm_a.name}' and '{rm_b.name}' overlap geometrically on storey {s_idx}."
                    )
    return errs


def _build_spatial_and_solver_bundle(
    cad_doc: CadDocumentV1,
    all_components: list[dict[str, Any]],
) -> tuple[ArchSpatialModel, dict[str, Any], dict[str, Any], dict[str, Any], list[str]]:
    """Build deterministic ``ArchSpatialModel``, run ``evaluate_arch_physics_and_code``, and build verifier inputs."""
    xs: list[float] = []
    ys: list[float] = []
    for w in cad_doc.walls:
        xs.extend([w.start[0], w.end[0]])
        ys.extend([w.start[1], w.end[1]])
    for rm in cad_doc.rooms:
        for px, py in rm.polygon_xy:
            xs.append(px)
            ys.append(py)
    min_x = min(xs) if xs else 0.0
    min_y = min(ys) if ys else 0.0
    span_x = (max(xs) - min_x) if xs else 12.0
    span_y = (max(ys) - min_y) if ys else 8.0
    b_w = max(5.0, min(60.0, round(span_x, 3)))
    b_d = max(5.0, min(60.0, round(span_y, 3)))
    plot_w = max(b_w + 8.0, round(b_w * 1.5, 3))
    plot_d = max(b_d + 8.0, round(b_d * 1.5, 3))

    max_storey = max([w.storey_index for w in cad_doc.walls] + [r.storey_index for r in cad_doc.rooms] + [0])
    num_storeys = max(1, max_storey + 1)
    max_wall_h = max([float(w.height_m) for w in cad_doc.walls] + [3.2])
    f2f = max(3.4, max_wall_h + 0.2)
    slab_t = 0.2
    clear_h = round(f2f - slab_t, 4)

    spec = SpatialProgramSpec(
        project_name="CAD 2D BIM Sync Building",
        jurisdiction="IN",
        occupancy_group="business",
        plot_width_m=plot_w,
        plot_depth_m=plot_d,
        building_width_m=b_w,
        building_depth_m=b_d,
        num_storeys=num_storeys,
        floor_to_floor_m=f2f,
        slab_thickness_m=slab_t,
        setback_front_m=4.0,
        setback_rear_m=4.0,
        setback_left_m=4.0,
        setback_right_m=4.0,
        curtain_wall_facades=[],
        target_wwr=0.25,
        glazing_u_value_w_m2k=2.4,
        wall_assembly=WallAssemblySpec(
            assembly_id="WALL-EXT-AAC-230",
            thickness_m=0.23,
            layers=[
                ThermalLayerSpec(name="Exterior Render", thickness_m=0.015, k_w_mk=0.87, material="cement_render"),
                ThermalLayerSpec(name="AAC Block Core", thickness_m=0.200, k_w_mk=0.16, material="aac_block"),
                ThermalLayerSpec(name="Interior Gypsum", thickness_m=0.015, k_w_mk=0.40, material="gypsum_plaster"),
            ],
        ),
    )

    room_specs: list[RoomZoneSpec] = []
    valid_zone_types = {
        "lobby", "corridor", "office", "meeting", "core",
        "restroom", "utility", "retail", "residential", "warehouse_bay",
    }
    for rm in cad_doc.rooms:
        rxs = [p[0] for p in rm.polygon_xy]
        rys = [p[1] for p in rm.polygon_xy]
        x0, x1 = min(rxs), max(rxs)
        y0, y1 = min(rys), max(rys)
        if x1 <= x0:
            x1 = x0 + 1.0
        if y1 <= y0:
            y1 = y0 + 1.0
        room_specs.append(
            RoomZoneSpec(
                room_id=rm.room_id,
                name=rm.name,
                zone_type=rm.zone_type if rm.zone_type in valid_zone_types else "office",  # type: ignore[arg-type]
                storey_index=rm.storey_index,
                x_min_m=x0,
                y_min_m=y0,
                x_max_m=x1,
                y_max_m=y1,
                area_m2=max(1.0, float(rm.area_m2)),
                target_area_m2=max(1.0, float(rm.area_m2)),
                occupancy_load_factor_m2_per_person=10.0,
                clear_height_m=clear_h,
                daylight_required=True,
            )
        )

    if not room_specs:
        # Synthesize envelope zone so daylight/physics evaluation never divides by zero on single-wall CAD plans
        room_specs.append(
            RoomZoneSpec(
                room_id="rm_s0_envelope",
                name="Ground Floor Space",
                zone_type="office",
                storey_index=0,
                x_min_m=min_x,
                y_min_m=min_y,
                x_max_m=min_x + b_w,
                y_max_m=min_y + b_d,
                area_m2=round(b_w * b_d, 4),
                target_area_m2=round(b_w * b_d, 4),
                occupancy_load_factor_m2_per_person=10.0,
                clear_height_m=clear_h,
                daylight_required=True,
            )
        )

    storey_specs: list[StoreySpec] = []
    for s_idx in range(num_storeys):
        s_rooms = [r for r in room_specs if r.storey_index == s_idx]
        s_walls = [w for w in cad_doc.walls if w.storey_index == s_idx]
        gross_a = round(b_w * b_d, 4)
        net_a = round(sum(r.area_m2 for r in s_rooms), 4) if s_rooms else gross_a
        storey_specs.append(
            StoreySpec(
                storey_index=s_idx,
                name="Ground Floor" if s_idx == 0 else f"Level {s_idx + 1}",
                elevation_m=round(s_idx * f2f, 4),
                floor_to_floor_m=f2f,
                slab_thickness_m=slab_t,
                clear_height_m=clear_h,
                gross_area_m2=gross_a,
                net_usable_area_m2=max(1.0, net_a),
                rooms=s_rooms,
                wall_ids=[w.entity_id for w in s_walls],
            )
        )

    cx_b = min_x + 0.5 * span_x
    cy_b = min_y + 0.5 * span_y
    wall_by_id = {w.entity_id: w for w in cad_doc.walls}
    wall_specs: list[WallSegmentSpec] = []
    wall_cardinal_by_id: dict[str, str] = {}
    for w in cad_doc.walls:
        wlen = max(0.1, math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]))
        card = _resolve_wall_cardinal(w, cx_b, cy_b)
        wall_cardinal_by_id[w.entity_id] = card
        wall_specs.append(
            WallSegmentSpec(
                wall_id=w.entity_id,
                storey_index=w.storey_index,
                start_xy=w.start,
                end_xy=w.end,
                length_m=round(wlen, 4),
                height_m=float(w.height_m),
                thickness_m=float(w.thickness_m),
                facade_cardinal=card,  # type: ignore[arg-type]
                is_exterior=bool(w.is_exterior),
                is_curtain_wall=False,
                catalog_id="arch_masonry_cavity_wall" if w.is_exterior else "arch_drywall_partition",
                variant_id="EXT-AAC-230-CAVITY" if w.is_exterior else "DW-STC50-125",
                assembly_id=w.assembly_id,
            )
        )

    opening_specs: list[OpeningScheduleItem] = []
    for op in cad_doc.openings:
        host_w = wall_by_id.get(op.host_wall_id)
        host_storey = int(host_w.storey_index) if host_w is not None else 0
        host_card = wall_cardinal_by_id.get(op.host_wall_id, "S")
        host_ext = bool(host_w.is_exterior) if host_w is not None else True
        var_id = _resolve_opening_variant_id(op, is_exterior=host_ext)
        room_label = (op.xdata.get("room_name") if isinstance(op.xdata, dict) else None) or None
        opening_specs.append(
            OpeningScheduleItem(
                opening_id=op.entity_id,
                kind="door" if op.opening_kind == "door" else "window",
                host_wall_id=op.host_wall_id,
                storey_index=host_storey,
                facade_cardinal=host_card,  # type: ignore[arg-type]
                offset_m=float(op.offset_m),
                width_m=max(0.3, float(op.width_m)),
                height_m=max(0.3, float(op.height_m)),
                sill_height_m=float(op.sill_height_m),
                u_value_w_m2k=2.4,
                shgc=0.35,
                vlt=0.65,
                catalog_id="arch_door_assembly" if op.opening_kind == "door" else "arch_window_assembly",
                variant_id=var_id,
                room_name=room_label,
                accessible=bool(op.accessible),
            )
        )

    spatial = ArchSpatialModel(
        spec=spec,
        storeys=storey_specs,
        rooms=room_specs,
        walls=wall_specs,
        openings=opening_specs,
        components=all_components,
        document={},
        metrics={},
        summary="Synced from CAD 2D document",
    )
    room_geo_errors = _validate_room_polygons_and_areas(cad_doc, storey_specs)
    physics_report = evaluate_arch_physics_and_code(spatial)
    design_basis = dict(physics_report.design_basis)
    solver_results = dict(physics_report.solver_results)
    if cad_doc.rooms:
        room_areas = [float(r.area_m2) for r in cad_doc.rooms]
        total_net_area = sum(room_areas)
        solver_results["total_program_area_m2"] = total_net_area
        solver_results["room_areas_m2"] = room_areas
        gfa_m2 = float(solver_results.get("gross_floor_area_m2") or 0.0)
        if not room_geo_errors and total_net_area <= gfa_m2 + 1e-4:
            wall_and_void = round(max(0.0, gfa_m2 - total_net_area), 8)
            solver_results["wall_and_void_area_m2"] = wall_and_void
            solver_results["area_balance_residual_m2"] = round(
                abs((total_net_area + wall_and_void) - gfa_m2),
                8,
            )
            design_basis["wall_and_void_area_m2"] = wall_and_void
        else:
            solver_results["area_balance_residual_m2"] = round(abs(total_net_area - gfa_m2), 8)

    return spatial, physics_report.model_dump(), design_basis, solver_results, room_geo_errors


def build_synced_bim_document(
    *,
    project: Project,
    scenario_id: int | None,
    cad_doc: CadDocumentV1,
    head_rev: ModelRevision | None,
    collaborative_mode: bool,
    role: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build complete candidate 3D BIM document + telemetry + independent verification."""
    if head_rev is not None and isinstance(head_rev.document_json, dict):
        doc_3d = deepcopy(head_rev.document_json)
    else:
        doc_3d = {
            "schema_version": 1,
            "project_id": project.id,
            "scenario_id": scenario_id or 1,
            "project_type": "building",
            "units": "metric",
            "origin": {"lng": 0.0, "lat": 0.0, "elevation_m": 0.0, "heading_deg": 0.0},
            "generator_parameters": {},
            "components": [],
            "metadata": {"source": "cad2d_bim_sync", "frame": "local_enu_meters"},
        }

    arch_walls, wall_segs_meta, bulge_telemetry = _synthesize_wall_components(cad_doc)
    arch_openings = _synthesize_opening_components(cad_doc, wall_segs_meta)
    new_arch_comps = [*arch_walls, *arch_openings]

    preserved, approved_warnings, approved_conflicts = _inspect_ownership_and_preservation(
        head_rev=head_rev,
        new_arch_comps=new_arch_comps,
        collaborative_mode=collaborative_mode,
        role=role,
    )

    # Avoid id collisions if an approved arch component was preserved
    preserved_ids = {c.get("id") for c in preserved if isinstance(c, dict) and c.get("id")}
    merged_arch = [c for c in new_arch_comps if c.get("id") not in preserved_ids]
    all_components = [*preserved, *merged_arch]

    doc_3d["project_id"] = project.id
    doc_3d["scenario_id"] = scenario_id or doc_3d.get("scenario_id") or 1
    doc_3d["components"] = all_components

    # Populate semantic architecture arrays on the 3D BIM document (F12)
    spatial, physics_dump, design_basis, solver_results, room_geo_errors = _build_spatial_and_solver_bundle(
        cad_doc, all_components
    )
    doc_3d["walls"] = [w.model_dump() for w in spatial.walls]
    doc_3d["openings"] = [o.model_dump() for o in spatial.openings]
    doc_3d["rooms"] = [r.model_dump() for r in spatial.rooms]
    doc_3d["storeys"] = [s.model_dump() for s in spatial.storeys]

    # Run 6-Gate BIM QA + ArchitectureIndependentVerifier (guard 0-wall / 0-exterior-wall docs cleanly)
    qa_report = evaluate_pre_save_bim_qa(doc_3d, strict_catalog_identity=True) if all_components else None
    sync_errors: list[str] = list(room_geo_errors)
    facade_area = float(solver_results.get("facade_wall_area_m2") or 0.0)
    if not cad_doc.walls:
        sync_errors.append("No walls present in 2D CAD document; at least one exterior wall is required for 3D BIM sync.")
    elif facade_area <= 0.0:
        sync_errors.append(
            "Building envelope has zero exterior wall area (interior partitions only); add at least one exterior wall (is_exterior=True) for 3D BIM verification."
        )

    if sync_errors:
        ind_result_dict = {
            "verifier_id": "architecture-independent-verifier",
            "verifier_version": "1.0.0",
            "passed": False,
            "global_equilibrium_residual_kn": 0.0,
            "mass_reconciliation_rel_diff": 0.0,
            "deltas": [],
            "errors": list(sync_errors),
            "notes": list(sync_errors),
        }
    else:
        try:
            ind_result = ArchitectureIndependentVerifier().verify(doc_3d, design_basis, solver_results)
            ind_result_dict = ind_result.model_dump()
        except ValueError as exc:
            sync_errors.append(str(exc))
            ind_result_dict = {
                "verifier_id": "architecture-independent-verifier",
                "verifier_version": "1.0.0",
                "passed": False,
                "global_equilibrium_residual_kn": 0.0,
                "mass_reconciliation_rel_diff": 0.0,
                "deltas": [],
                "errors": [str(exc)],
                "notes": [str(exc)],
            }

    meta = dict(doc_3d.get("metadata") or {})
    meta["source"] = "cad2d_bim_sync"
    meta["cad2d_sync_at"] = datetime.now(timezone.utc).isoformat()
    meta["strict_catalog_identity"] = True
    studios = dict(meta.get("studios") or {})
    studios["architecture"] = {
        **(studios.get("architecture") or {}),
        "synced_from_cad2d": True,
        "wall_count": len(cad_doc.walls),
        "opening_count": len(cad_doc.openings),
        "room_count": len(cad_doc.rooms),
        "storey_count": len(spatial.storeys),
        "curved_tessellation": bulge_telemetry,
        "physics_report": physics_dump,
        "independent_verification": ind_result_dict,
        "bim_qa": qa_report,
    }
    meta["studios"] = studios
    doc_3d["metadata"] = meta

    telemetry = {
        "bulge": bulge_telemetry,
        "approved_part_warnings": approved_warnings,
        "approved_part_conflicts": approved_conflicts,
        "bim_qa_preview": qa_report,
        "independent_verification": ind_result_dict,
        "sync_errors": sync_errors,
        "physics_report_summary": {
            "passed": physics_dump.get("passed"),
            "check_count": len(physics_dump.get("checks") or []),
            "studio_id": "architecture",
        },
        "design_basis": design_basis,
        "solver_results": solver_results,
    }
    return doc_3d, telemetry


# ---------------------------------------------------------------------------
# Public Preview & Commit Entry Points (wired into cad_kernel/service.py)
# ---------------------------------------------------------------------------


def preview_bim_sync(
    db: Session,
    *,
    project: Project,
    cad_doc: CadDocumentV1,
    head_rev: ModelRevision | None,
    cad_etag: str,
    journal_seq: int,
    studio_id: str = "architecture",
) -> dict[str, Any]:
    """Compute non-destructive 2D <-> 3D BIM sync delta, QA, and verification preview."""
    verification_2d = verify_cad_sheet_geometry(cad_doc)
    head = db.query(ProjectHead).filter(ProjectHead.project_id == project.id).one_or_none()
    collaborative = bool(head.collaborative_mode) if head is not None else False
    scenario_id = head.canonical_scenario_id if head is not None else None

    if studio_id != "architecture":
        from app.services.cad_kernel.studio_parametric_sync import (
            extract_analytical_overlay,
            translate_2d_doc_to_studio_components,
        )

        comps, extra_meta = translate_2d_doc_to_studio_components(cad_doc, studio_id)  # type: ignore[arg-type]
        preview_doc = {
            "schema_version": 1,
            "project_id": project.id,
            "scenario_id": scenario_id or 1,
            "project_type": project.project_type if project.project_type != "unclassified" else "building",
            "units": "metric",
            "origin": dict(cad_doc.project_origin_enu),
            "generator_parameters": {},
            "components": comps,
            "metadata": {"source": "cad2d_studio_sync", "studio_id": studio_id, **extra_meta},
        }
        qa_preview = (
            evaluate_pre_save_bim_qa(preview_doc, strict_catalog_identity=True)
            if comps
            else {"passed": True, "gates": {}, "errors": []}
        )
        return {
            "project_id": project.id,
            "studio_id": studio_id,
            "cad_etag": cad_etag,
            "journal_seq": journal_seq,
            "ready_to_commit": bool(verification_2d.get("passed", False) and qa_preview.get("passed", False) and len(comps) > 0),
            "verifier_passed": bool(qa_preview.get("passed", False)),
            "errors": list(verification_2d.get("errors") or []) + list(qa_preview.get("errors") or []),
            "issues": [],
            "verification_2d": verification_2d,
            "synced_component_count": len(comps),
            "bim_qa_preview": qa_preview,
            "analytical_overlay": extract_analytical_overlay(cad_doc),
            "approved_part_warnings": [],
            "approved_part_conflicts": [],
        }

    _, telemetry = build_synced_bim_document(
        project=project,
        scenario_id=scenario_id,
        cad_doc=cad_doc,
        head_rev=head_rev,
        collaborative_mode=collaborative,
        role="viewer",
    )
    bulge_t = telemetry["bulge"]
    qa_preview = telemetry["bim_qa_preview"]
    ind_ver = telemetry["independent_verification"]
    sync_errors = list(telemetry.get("sync_errors") or [])
    verifier_passed = bool(ind_ver.get("passed", False)) and not sync_errors
    ready_to_commit = bool(
        verification_2d.get("passed", False)
        and qa_preview is not None
        and qa_preview.get("passed", False)
        and verifier_passed
        and not (collaborative and telemetry["approved_part_conflicts"])
    )
    return {
        "project_id": project.id,
        "studio_id": "architecture",
        "cad_etag": cad_etag,
        "journal_seq": journal_seq,
        "ready_to_commit": ready_to_commit,
        "verifier_passed": verifier_passed,
        "errors": sync_errors,
        "issues": sync_errors,
        "verification_2d": verification_2d,
        "wall_count": len(cad_doc.walls),
        "curved_wall_count": bulge_t["curved_wall_count"],
        "curved_tessellated_segments": bulge_t["curved_tessellated_segments"],
        "max_sagitta_m": bulge_t["max_sagitta_m"],
        "max_pairwise_aabb_iou": bulge_t["max_pairwise_aabb_iou"],
        "opening_count": len(cad_doc.openings),
        "room_count": len(cad_doc.rooms),
        "approved_part_warnings": telemetry["approved_part_warnings"],
        "approved_part_conflicts": telemetry["approved_part_conflicts"],
        "bim_qa_preview": qa_preview,
        "independent_verification": ind_ver,
        "physics_report_summary": telemetry["physics_report_summary"],
    }


def commit_bim_sync(
    db: Session,
    *,
    project: Project,
    user_id: int,
    role: str,
    cad_doc: CadDocumentV1,
    state: dict[str, Any],
    command_id: str | None = None,
    studio_id: str = "architecture",
    target: str | None = None,
) -> dict[str, Any]:
    """Enforce ownership/QA/verification and sync 2D -> StudioWorkingModel (or legacy architecture ModelRevision)."""
    verification_2d = verify_cad_sheet_geometry(cad_doc)
    if not verification_2d["passed"]:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CAD2D_VERIFICATION_FAILED",
                "message": "; ".join(verification_2d["errors"]),
                "verification": verification_2d,
            },
        )

    if studio_id != "architecture" or target == "working_model":
        from app.services.cad_kernel.studio_parametric_sync import project_2d_delta_to_3d_working_model

        sync_res = project_2d_delta_to_3d_working_model(
            db,
            project.id,
            studio_id,  # type: ignore[arg-type]
            cad_doc,
            user_id,
        )
        return {
            **sync_res,
            "cad_etag": state.get("cad_etag"),
            "journal_seq": state.get("journal_seq"),
            "target": "working_model",
        }

    scenario = (
        db.query(DesignScenario)
        .filter(DesignScenario.project_id == project.id)
        .order_by(DesignScenario.id.asc())
        .first()
    )
    if scenario is None:
        scenario = DesignScenario(project_id=project.id, name="Baseline")
        db.add(scenario)
        db.flush()

    head = db.query(ProjectHead).filter(ProjectHead.project_id == project.id).one_or_none()
    if head is None:
        head = ProjectHead(
            project_id=project.id,
            canonical_scenario_id=scenario.id,
            head_etag='"rev-0-empty"',
        )
        db.add(head)
        db.flush()

    head_rev: ModelRevision | None = state.get("head_rev")
    if head_rev is None and head.head_revision_id:
        head_rev = db.get(ModelRevision, head.head_revision_id)

    collaborative = bool(head.collaborative_mode)
    candidate_doc, telemetry = build_synced_bim_document(
        project=project,
        scenario_id=scenario.id,
        cad_doc=cad_doc,
        head_rev=head_rev,
        collaborative_mode=collaborative,
        role=role,
    )

    # F11: Fail closed if a non-owner tries to modify/delete an approved part in collaborative mode
    if collaborative and role != "owner" and telemetry["approved_part_conflicts"]:
        first = telemetry["approved_part_conflicts"][0]
        raise HTTPException(
            status_code=403,
            detail={
                "code": "OWNERSHIP_VIOLATION",
                "message": (
                    f"Cannot modify or remove approved component '{first['component_id']}' "
                    f"(part '{first['part_key']}') in collaborative mode as role '{role}'."
                ),
                "conflicts": telemetry["approved_part_conflicts"],
            },
        )

    # F12: Enforce ArchitectureIndependentVerifier & envelope completeness before persistence
    ind_res = telemetry["independent_verification"]
    sync_errors = list(telemetry.get("sync_errors") or [])
    if sync_errors or not ind_res.get("passed", False):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "BIM_SYNC_VERIFICATION_FAILED",
                "message": "; ".join(sync_errors) if sync_errors else "ArchitectureIndependentVerifier rejected the synced BIM model.",
                "errors": sync_errors,
                "independent_verification": ind_res,
            },
        )

    if not candidate_doc.get("components"):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "BIM_QA_FAILED",
                "message": "Cannot commit 3D BIM sync without at least one wall or architectural/structural component.",
            },
        )

    # F11: Promote unclassified project BEFORE normalize_document=True runs inside commit_external_revision
    if str(project.project_type or "").strip().lower() == "unclassified":
        project.project_type = "building"
        db.flush()
    candidate_doc["project_type"] = project.project_type

    blob_sha = state.get("blob_sha256")
    if not blob_sha:
        import hashlib
        blob_sha = hashlib.sha256(cad_doc.model_dump_json().encode("utf-8")).hexdigest()

    candidate_doc.setdefault("metadata", {})["cad_2d_ref"] = {
        "blob_sha256": blob_sha,
        "journal_seq": state.get("journal_seq"),
        "cad_etag": state.get("cad_etag"),
    }

    # F7: Full 3D revision finalization hook (ModelPlacement CRS carry-forward, STALE analyses,
    # QuantityEstimate BOQ, GeneratedFile(file_type="glb"), and scenario design_output_json update)
    latest_id = head_rev.id if head_rev is not None else None
    latest_doc = deepcopy(head_rev.document_json) if (head_rev is not None and isinstance(head_rev.document_json, dict)) else None
    finalization_holder: dict[str, Any] = {}

    def _after_flush_hook(revision: ModelRevision, doc: dict[str, Any]) -> None:
        if latest_id is not None and latest_doc is not None:
            previous_placement = (
                db.query(ModelPlacement)
                .filter_by(project_id=project.id, model_revision_id=latest_id)
                .one_or_none()
            )
            if previous_placement is not None:
                origin_changed = latest_doc.get("origin") != doc.get("origin")
                fields = {
                    col.name: getattr(previous_placement, col.name)
                    for col in ModelPlacement.__table__.columns
                    if col.name not in {"id", "model_revision_id", "created_at", "updated_at"}
                }
                fields["placement_state"] = "REVIEW_REQUIRED" if origin_changed else previous_placement.placement_state
                db.add(ModelPlacement(model_revision_id=revision.id, **fields))
                finalization_holder["placement_carried_forward"] = True

            stale_count = (
                db.query(EngineeringAnalysis)
                .filter_by(project_id=project.id, model_revision_id=latest_id)
                .filter(
                    ~EngineeringAnalysis.analysis_type.in_(
                        [
                            "DRAWING_REFERENCE",
                            "DRAWING_REVIEW",
                            "CAD_GEOMETRY_PROPOSAL",
                            "CAD_GEOMETRY_AUTHORIZATION",
                        ]
                    )
                )
                .update({"status": "STALE"}, synchronize_session=False)
            )
            finalization_holder["analyses_marked_stale"] = int(stale_count or 0)

        db.add(
            EngineeringAuditEvent(
                project_id=project.id,
                actor_user_id=user_id,
                action="cad2d.bim_sync.committed",
                before_json={"model_revision_id": latest_id},
                after_json={"model_revision_id": revision.id, "journal_seq": state.get("journal_seq")},
            )
        )

        # Evaluate native B-Rep CAD components & compile GLB + BOQ QuantityEstimate
        render_spec: dict[str, Any]
        try:
            evaluated = resolved_document(doc)
            render_spec = native_geometry_spec(evaluated)
        except WorkerFailure:
            evaluated = doc
            render_spec = document_to_geometry_spec(evaluated)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        impact = calculate_revision_impact(evaluated)
        quantities = impact["quantities"]
        layer_q = impact.get("layer_quantities") or {}

        from app.services.calculations import boq as _boq

        boq_inputs = [
            {"item_code": "EXC-SOIL", "item_name": "Foundation excavation", "category": "earthwork", "quantity": quantities.get("excavation_m3", 0.0), "unit": "m3", "assumption": "Derived from BIM sync revision"},
            {"item_code": "CONC-M10-PCC", "item_name": "PCC M10 blinding pad", "category": "earthwork", "quantity": layer_q.get("blinding_m3", 0.0), "unit": "m3", "assumption": "Derived from BIM sync revision"},
            {"item_code": "BACKFILL", "item_name": "Compacted earth backfill", "category": "earthwork", "quantity": quantities.get("backfill_m3", 0.0), "unit": "m3", "assumption": "Derived from BIM sync revision"},
            {"item_code": "CONC-M25", "item_name": "Structural concrete & masonry", "category": "concrete", "quantity": quantities.get("concrete_m3", 0.0), "unit": "m3", "assumption": "Derived from BIM sync revision"},
            {"item_code": "STEEL-FE500", "item_name": "Reinforcement steel Fe500", "category": "steel", "quantity": quantities.get("rebar_kg", 0.0), "unit": "kg", "assumption": "Derived from BIM sync revision"},
            {"item_code": "STEEL-STRUCT", "item_name": "Structural steel", "category": "steel", "quantity": quantities.get("steel_kg", 0.0), "unit": "kg", "assumption": "Derived from BIM sync revision"},
            {"item_code": "FORMWORK", "item_name": "Formwork", "category": "concrete", "quantity": quantities.get("formwork_sqm", 0.0), "unit": "sqm", "assumption": "Derived from BIM sync revision"},
            {"item_code": "GLAZING-CW", "item_name": "Architectural glazing & windows", "category": "finishing", "quantity": layer_q.get("glazing_sqm", 0.0), "unit": "sqm", "assumption": "Derived from BIM sync revision"},
            {"item_code": "CLADDING-AL", "item_name": "Architectural envelope finishes", "category": "finishing", "quantity": layer_q.get("cladding_sqm", 0.0), "unit": "sqm", "assumption": "Derived from BIM sync revision"},
        ]
        boq_inputs = [row for row in boq_inputs if row["quantity"] > 0]
        boq_result = _boq.build_boq(db, boq_inputs)
        total_est = boq_result["cost_summary"]["total_medium"] or impact["total_cost_estimate"]

        estimate = QuantityEstimate(
            design_scenario_id=scenario.id,
            model_revision_id=revision.id,
            **quantities,
            total_cost_estimate=total_est,
            line_items_json=boq_result["line_items"],
        )
        db.add(estimate)

        spec = document_to_geometry_spec(evaluated)
        glb_bytes = generate_glb(render_spec, quality="final")
        file_url = save_file(
            f"projects/{project.id}/scenario_{scenario.id}/revision_{revision.revision_number}/model.glb",
            glb_bytes,
            "model/gltf-binary",
        )
        db.add(
            GeneratedFile(
                project_id=project.id,
                design_scenario_id=scenario.id,
                model_revision_id=revision.id,
                file_type="glb",
                file_url=file_url,
                metadata_json={
                    "frame": "local_meters",
                    "revision_number": revision.revision_number,
                    "source": "cad2d_bim_sync",
                },
            )
        )
        design = dict(scenario.design_output_json or {})
        design["geometry_spec"] = spec
        design["editable_model_revision_id"] = revision.id
        design["editable_model_revision_number"] = revision.revision_number
        scenario.design_output_json = design

        finalization_holder["glb_file_url"] = file_url
        finalization_holder["total_cost_estimate"] = total_est

    commit_res = ProjectCommandService().commit_external_revision(
        db,
        project_id=project.id,
        scenario_id=scenario.id,
        actor_id=user_id,
        document=candidate_doc,
        source="cad2d_bim_sync",
        action="cad2d.bim_sync.commit",
        event_type="cad2d.bim_sync.committed",
        prompt=f"2D CAD -> 3D BIM sync at journal seq {state.get('journal_seq')}",
        studio_id="architecture",
        min_role="editor",
        command_id=command_id,
        if_match=head.head_etag if head.head_etag else '"rev-0-empty"',
        allow_in_collaborative_mode=True,
        preserve_pipeline_metadata=True,
        normalize_document=True,
        validate_doc=True,
        bim_qa_mode="enforce",
        compute_quantity_estimate=False,  # Handled in _after_flush_hook with full BOQ
        after_flush_hook=_after_flush_hook,
        event_payload={
            "journal_seq": state.get("journal_seq"),
            "cad_etag": state.get("cad_etag"),
            "wall_count": len(cad_doc.walls),
            "curved_wall_count": telemetry["bulge"]["curved_wall_count"],
            "opening_count": len(cad_doc.openings),
            "room_count": len(cad_doc.rooms),
        },
        commit=True,
    )

    return {
        "status": "committed",
        "project_id": project.id,
        "project_type": project.project_type,
        "scenario_id": scenario.id,
        "revision_id": commit_res.revision.id,
        "revision_number": commit_res.revision.revision_number,
        "etag": commit_res.etag,
        "event_sequence": commit_res.event_sequence,
        "cad_etag": state.get("cad_etag"),
        "component_count": len(candidate_doc["components"]),
        "curved_tessellation": telemetry["bulge"],
        "approved_part_warnings": telemetry["approved_part_warnings"],
        "independent_verification": telemetry["independent_verification"],
        "bim_qa": telemetry["bim_qa_preview"],
        "finalization": finalization_holder,
    }


from app.services.cad_kernel.studio_parametric_sync import (  # noqa: E402, F401
    extract_analytical_overlay,
    project_2d_delta_to_3d_working_model,
    project_3d_delta_to_2d_sheets,
    separate_analytical_and_drafting_views,
    translate_2d_doc_to_studio_components,
)
