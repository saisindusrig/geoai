"""Proactive bounded background 2D CAD checks & non-destructive repair previews."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import math
import time
from typing import Any, Iterable, Sequence

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

from app.core.config import settings
from app.services.cad_kernel.constraints import solve_constraints
from app.services.cad_kernel.geometry import tessellate_bulge_segment
from app.services.cad_kernel.models import (
    LINEAR_TOL_M,
    AmbientBackgroundCheckResult,
    AmbientFinding,
    Arc2D,
    BlockInsert,
    CadConstraint,
    CadDocumentV1,
    Circle2D,
    DetailCallout2D,
    Line2D,
    MText2D,
    Opening2D,
    Point2D,
    Polyline2D,
    RepairPreview,
    RoomZone2D,
    SectionCutMarker2D,
    Text2D,
    Wall2D,
)
from app.services.cad_kernel.topology import (
    ADA_TURNING_RADIUS_M,
    _wall_point_and_tangent,
    compute_egress_travel_paths,
)

DEFAULT_MAX_SEGMENTS = 5000
DEFAULT_TIME_BUDGET_MS = 400.0
WALL_CONNECT_TOL_M = 1e-4
WALL_GAP_MIN_M = 1e-4
WALL_GAP_MAX_M = 0.015  # Detects 5 mm (0.005 m) and micro-gaps up to 15 mm
DEFAULT_MAX_EGRESS_TRAVEL_M = 45.0
CONSTRAINT_RESIDUAL_TOL_M = 1e-4


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_finding_id(code: str, affected_ids: Sequence[str], extra: str = "") -> str:
    key = f"{code}|{'|'.join(sorted(affected_ids))}|{extra}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"amb_{code.lower()}_{digest}"


def _stable_preview_id(finding_id: str) -> str:
    return f"prev_{finding_id}"


def count_document_segments(doc: CadDocumentV1) -> int:
    """Count geometric segments across walls and 2D entities in O(N)."""
    total = len(doc.walls)
    for ent in doc.entities:
        if isinstance(ent, (Line2D, SectionCutMarker2D)):
            total += 1
        elif isinstance(ent, Polyline2D):
            n = len(ent.vertices)
            total += n if ent.closed else max(0, n - 1)
        elif isinstance(ent, (Arc2D, Circle2D, DetailCallout2D)):
            total += 1
        else:
            total += 1
    return total


def _project_point_to_segment(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> tuple[Point2D, float]:
    dx = bx - ax
    dy = by - ay
    len2 = dx * dx + dy * dy
    if len2 <= 1e-18:
        return (ax, ay), math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / len2
    t = max(0.0, min(1.0, t))
    qx = ax + t * dx
    qy = ay + t * dy
    return (qx, qy), math.hypot(px - qx, py - qy)


def _wall_length_m(wall: Wall2D) -> float:
    chord = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
    if abs(wall.bulge) > 1e-12 and chord > 1e-4:
        theta = 4.0 * math.atan(abs(wall.bulge))
        radius = chord / (2.0 * abs(math.sin(theta * 0.5)))
        return radius * theta
    return chord


def _is_dismissed(
    finding_id: str,
    code: str,
    affected_entities: Sequence[Any],
    dismissed_ids: set[str],
    dismissed_keys: set[tuple[str, tuple[str, ...]]],
) -> bool:
    if finding_id in dismissed_ids:
        return True
    eids = tuple(sorted(getattr(e, "entity_id", str(e)) for e in affected_entities))
    if (code, eids) in dismissed_keys:
        return True
    for ent in affected_entities:
        xdata = getattr(ent, "xdata", None)
        if isinstance(xdata, dict):
            codes = xdata.get("dismissed_ambient_codes")
            if isinstance(codes, list) and code in codes:
                return True
            fids = xdata.get("dismissed_ambient_finding_ids")
            if isinstance(fids, list) and finding_id in fids:
                return True
    return False


def _fast_patch_doc(
    base_dump: dict[str, Any],
    *,
    updated_walls: dict[str, dict[str, Any]] | None = None,
    updated_openings: dict[str, dict[str, Any]] | None = None,
    removed_opening_ids: set[str] | None = None,
    updated_entities: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Shallow-copy serialized CadDocumentV1 and replace only touched records in O(1)/O(N_list)."""
    patched = dict(base_dump)
    if updated_walls:
        patched["walls"] = [
            updated_walls.get(w["entity_id"], w) for w in base_dump.get("walls", [])
        ]
    if updated_openings or removed_opening_ids:
        rem = removed_opening_ids or set()
        upd = updated_openings or {}
        patched["openings"] = [
            upd.get(op["entity_id"], op)
            for op in base_dump.get("openings", [])
            if op["entity_id"] not in rem
        ]
    if updated_entities:
        patched["entities"] = [
            updated_entities.get(e["entity_id"], e) for e in base_dump.get("entities", [])
        ]
    return patched


def _check_walls_connectivity_and_gaps(
    doc: CadDocumentV1,
    *,
    include_doc_snapshots: bool,
    base_dump_fn: Any,
    dismissed_ids: set[str],
    dismissed_keys: set[tuple[str, tuple[str, ...]]],
    deadline: float,
) -> tuple[list[AmbientFinding], list[RepairPreview], bool]:
    """Detect micro-gaps (e.g. 5 mm wall gaps blocking closure) and open wall cycles in O(N log N)."""
    findings: list[AmbientFinding] = []
    previews: list[RepairPreview] = []
    if not doc.walls:
        return findings, previews, False

    by_storey: dict[int, list[Wall2D]] = {}
    for w in doc.walls:
        by_storey.setdefault(w.storey_index, []).append(w)

    timed_out = False
    for storey_idx, walls in by_storey.items():
        if time.perf_counter() > deadline:
            timed_out = True
            break
        n = len(walls)
        if n == 0:
            continue

        # Spatial hash for endpoints (cell = 0.02 m) for O(1) micro-gap & coincidence checks
        cell_size = 0.02
        ep_grid: dict[tuple[int, int], list[tuple[int, int, Point2D]]] = {}
        coords = np.empty((n, 2, 2), dtype=np.float64)
        for i, w in enumerate(walls):
            coords[i, 0, 0], coords[i, 0, 1] = w.start[0], w.start[1]
            coords[i, 1, 0], coords[i, 1, 1] = w.end[0], w.end[1]
            for end_idx, pt in ((0, w.start), (1, w.end)):
                cx = int(math.floor(pt[0] / cell_size))
                cy = int(math.floor(pt[1] / cell_size))
                ep_grid.setdefault((cx, cy), []).append((i, end_idx, pt))

        # Build GEOS STRtree of wall centerlines for fast point-to-wall interior checks
        lines = shapely.linestrings(coords)
        tree = STRtree(lines)

        reported_gaps: set[tuple[str, str]] = set()
        open_endpoints: list[tuple[Wall2D, int, Point2D]] = []

        # Collect all micro-gap candidates first so we can pick the collinear wall to extend
        gap_candidates: list[tuple[float, Wall2D, int, Point2D, Wall2D, Point2D, float]] = []

        for i, w in enumerate(walls):
            if (i & 255) == 0 and time.perf_counter() > deadline:
                timed_out = True
                break
            for end_idx, pt in ((0, w.start), (1, w.end)):
                px, py = pt
                cx = int(math.floor(px / cell_size))
                cy = int(math.floor(py / cell_size))

                connected = False
                best_ep_dist = float("inf")
                best_ep_target: Point2D | None = None
                best_ep_wall: Wall2D | None = None

                # Check neighboring cells for endpoint-to-endpoint contact or gap
                for dx_c in (-1, 0, 1):
                    for dy_c in (-1, 0, 1):
                        for j, _other_end, opt in ep_grid.get((cx + dx_c, cy + dy_c), ()):
                            if j == i:
                                continue
                            d = math.hypot(opt[0] - px, opt[1] - py)
                            if d <= WALL_CONNECT_TOL_M:
                                connected = True
                                break
                            if WALL_GAP_MIN_M < d <= WALL_GAP_MAX_M and d < best_ep_dist:
                                best_ep_dist = d
                                best_ep_target = opt
                                best_ep_wall = walls[j]
                        if connected:
                            break
                    if connected:
                        break

                if connected:
                    continue

                # Check wall interior contact or gap using STRtree query box
                probe = shapely.box(
                    px - WALL_GAP_MAX_M,
                    py - WALL_GAP_MAX_M,
                    px + WALL_GAP_MAX_M,
                    py + WALL_GAP_MAX_M,
                )
                cand_idxs = tree.query(probe)
                best_seg_dist = float("inf")
                best_seg_target: Point2D | None = None
                best_seg_wall: Wall2D | None = None

                for j_raw in cand_idxs:
                    j = int(j_raw)
                    if j == i:
                        continue
                    ow = walls[j]
                    proj, d = _project_point_to_segment(
                        px, py, ow.start[0], ow.start[1], ow.end[0], ow.end[1]
                    )
                    if d <= WALL_CONNECT_TOL_M:
                        connected = True
                        break
                    if WALL_GAP_MIN_M < d <= WALL_GAP_MAX_M and d < best_seg_dist:
                        best_seg_dist = d
                        best_seg_target = proj
                        best_seg_wall = ow

                if connected:
                    continue

                # Choose closest gap target (prefer exact endpoint snap if nearly tied)
                target_pt: Point2D | None = None
                target_wall: Wall2D | None = None
                gap_m = float("inf")
                if best_ep_target is not None and best_ep_dist <= best_seg_dist + 1e-4:
                    target_pt = best_ep_target
                    target_wall = best_ep_wall
                    gap_m = best_ep_dist
                elif best_seg_target is not None:
                    target_pt = best_seg_target
                    target_wall = best_seg_wall
                    gap_m = best_seg_dist

                if target_pt is not None and target_wall is not None:
                    # Score collinearity of extending w's endpoint along w's axis
                    other_pt = w.end if end_idx == 0 else w.start
                    ax_x, ax_y = pt[0] - other_pt[0], pt[1] - other_pt[1]
                    ax_len = max(1e-9, math.hypot(ax_x, ax_y))
                    gx, gy = target_pt[0] - pt[0], target_pt[1] - pt[1]
                    g_len = max(1e-9, math.hypot(gx, gy))
                    collinear_dot = (ax_x * gx + ax_y * gy) / (ax_len * g_len)
                    gap_candidates.append(
                        (collinear_dot, w, end_idx, pt, target_wall, target_pt, gap_m)
                    )
                else:
                    open_endpoints.append((w, end_idx, pt))

        if timed_out:
            break

        # Process highest-collinearity candidate first for each unordered wall pair
        gap_candidates.sort(key=lambda item: (-item[0], item[6], item[1].entity_id))
        for _dot, w, end_idx, pt, target_wall, target_pt, gap_m in gap_candidates:
            pair_key = tuple(sorted((w.entity_id, target_wall.entity_id)))
            if pair_key in reported_gaps:
                continue
            reported_gaps.add(pair_key)
            px, py = pt
            gap_mm = round(gap_m * 1000.0, 2)
            affected = [w.entity_id, target_wall.entity_id]
            fid = _stable_finding_id("WALL_GAP_ROOM_CLOSURE", affected, f"s{storey_idx}")
            dismissed = _is_dismissed(
                fid,
                "WALL_GAP_ROOM_CLOSURE",
                [w, target_wall],
                dismissed_ids,
                dismissed_keys,
            )
            if dismissed:
                findings.append(
                    AmbientFinding(
                        finding_id=fid,
                        code="WALL_GAP_ROOM_CLOSURE",
                        severity="WARNING",
                        title=f"{gap_mm:g} mm wall gap prevents room closure",
                        plain_english_reason=(
                            f"Wall '{w.entity_id}' stops {gap_mm:g} mm short of wall '{target_wall.entity_id}', "
                            "which leaves the room boundary open."
                        ),
                        affected_entity_ids=affected,
                        repairable=False,
                        dismissed=True,
                        repair_preview_id=None,
                        location_xy=pt,
                    )
                )
                continue

            pid = _stable_preview_id(fid)
            dx_snap = round(target_pt[0] - px, 6)
            dy_snap = round(target_pt[1] - py, 6)
            ep_mode = "start" if end_idx == 0 else "end"

            after_wall = w.model_copy(
                update={
                    "start": target_pt if end_idx == 0 else w.start,
                    "end": target_pt if end_idx == 1 else w.end,
                }
            )
            after_wall_dict = after_wall.model_dump(mode="json")

            before_doc_dict = None
            after_doc_dict = None
            if include_doc_snapshots:
                base_dump = base_dump_fn()
                before_doc_dict = base_dump
                after_doc_dict = _fast_patch_doc(
                    base_dump, updated_walls={w.entity_id: after_wall_dict}
                )

            before_ops = [
                {
                    "op": "stretch_entities",
                    "entity_ids": [w.entity_id],
                    "dx": 0.0,
                    "dy": 0.0,
                    "endpoint_mode": ep_mode,
                    "point": [round(px, 6), round(py, 6)],
                }
            ]
            after_ops = [
                {
                    "op": "stretch_entities",
                    "entity_ids": [w.entity_id],
                    "dx": dx_snap,
                    "dy": dy_snap,
                    "endpoint_mode": ep_mode,
                    "target_point": [round(target_pt[0], 6), round(target_pt[1], 6)],
                }
            ]

            previews.append(
                RepairPreview(
                    preview_id=pid,
                    finding_id=fid,
                    code="WALL_GAP_ROOM_CLOSURE",
                    title=f"Snap {gap_mm:g} mm wall gap to close room",
                    reason=(
                        f"Extend wall '{w.entity_id}' {ep_mode} endpoint by {gap_mm:g} mm "
                        f"to meet wall '{target_wall.entity_id}' cleanly."
                    ),
                    effects=[
                        f"Snaps wall '{w.entity_id}' {ep_mode} by ({dx_snap:+.4f}, {dy_snap:+.4f}) m.",
                        "Closes wall cycle so room flood-fill and area calculation succeed.",
                    ],
                    affected_ids=affected,
                    before_ops=before_ops,
                    after_ops=after_ops,
                    before_doc=before_doc_dict,
                    after_doc=after_doc_dict,
                    applied=False,
                )
            )
            findings.append(
                AmbientFinding(
                    finding_id=fid,
                    code="WALL_GAP_ROOM_CLOSURE",
                    severity="WARNING",
                    title=f"{gap_mm:g} mm wall gap prevents room closure",
                    plain_english_reason=(
                        f"Wall '{w.entity_id}' stops {gap_mm:g} mm short of wall '{target_wall.entity_id}', "
                        "blocking room closure."
                    ),
                    affected_entity_ids=affected,
                    repairable=True,
                    dismissed=False,
                    repair_preview_id=pid,
                    location_xy=pt,
                )
            )

        # Flag open wall cycles when multiple walls exist on a storey with dangling ends
        if len(walls) >= 2 and open_endpoints:
            # Group open endpoints by wall to avoid spamming multiple findings per wall
            seen_open_walls: set[str] = set()
            for w, end_idx, pt in open_endpoints:
                if w.entity_id in seen_open_walls:
                    continue
                seen_open_walls.add(w.entity_id)
                fid = _stable_finding_id("OPEN_WALL_CYCLE", [w.entity_id], f"s{storey_idx}_e{end_idx}")
                dismissed = _is_dismissed(
                    fid, "OPEN_WALL_CYCLE", [w], dismissed_ids, dismissed_keys
                )
                findings.append(
                    AmbientFinding(
                        finding_id=fid,
                        code="OPEN_WALL_CYCLE",
                        severity="WARNING",
                        title="Open wall cycle detected",
                        plain_english_reason=(
                            f"Wall '{w.entity_id}' has an unconnected endpoint at "
                            f"({pt[0]:.2f}, {pt[1]:.2f}) m, leaving an unclosed wall cycle."
                        ),
                        affected_entity_ids=[w.entity_id],
                        repairable=False,
                        dismissed=dismissed,
                        repair_preview_id=None,
                        location_xy=pt,
                    )
                )

    return findings, previews, timed_out


def _check_orphaned_openings(
    doc: CadDocumentV1,
    *,
    include_doc_snapshots: bool,
    base_dump_fn: Any,
    dismissed_ids: set[str],
    dismissed_keys: set[tuple[str, tuple[str, ...]]],
) -> tuple[list[AmbientFinding], list[RepairPreview]]:
    """Detect openings whose host wall is missing or whose span exceeds the host wall."""
    findings: list[AmbientFinding] = []
    previews: list[RepairPreview] = []
    wall_by_id = {w.entity_id: w for w in doc.walls}
    wall_lengths = {w.entity_id: _wall_length_m(w) for w in doc.walls}

    for op in doc.openings:
        host = wall_by_id.get(op.host_wall_id)
        issue_reason: str | None = None
        repair_mode: str | None = None
        clamped_offset = op.offset_m

        if host is None:
            issue_reason = (
                f"Opening '{op.entity_id}' ({op.opening_kind}) references missing wall '{op.host_wall_id}'."
            )
            repair_mode = "delete"
        else:
            wlen = wall_lengths[host.entity_id]
            if op.width_m > wlen + 1e-3:
                issue_reason = (
                    f"Opening '{op.entity_id}' width ({op.width_m:.2f} m) exceeds host wall '{host.entity_id}' length ({wlen:.2f} m)."
                )
                repair_mode = "delete"
            elif op.offset_reference == "start":
                min_off = 0.5 * op.width_m
                max_off = wlen - 0.5 * op.width_m
                if op.offset_m < min_off - 1e-3 or op.offset_m > max_off + 1e-3:
                    issue_reason = (
                        f"Opening '{op.entity_id}' extends beyond host wall '{host.entity_id}' bounds."
                    )
                    clamped_offset = max(min_off, min(max_off, op.offset_m))
                    repair_mode = "clamp"
            else:
                max_half = max(0.0, 0.5 * (wlen - op.width_m))
                if abs(op.offset_m) > max_half + 1e-3:
                    issue_reason = (
                        f"Opening '{op.entity_id}' extends beyond host wall '{host.entity_id}' bounds."
                    )
                    clamped_offset = max(-max_half, min(max_half, op.offset_m))
                    repair_mode = "clamp"

        if issue_reason is None:
            continue

        affected = [op.entity_id] + ([host.entity_id] if host is not None else [])
        fid = _stable_finding_id("ORPHANED_OPENING", [op.entity_id])
        dismissed = _is_dismissed(fid, "ORPHANED_OPENING", [op], dismissed_ids, dismissed_keys)
        loc: Point2D | None = None
        if host is not None:
            loc, _, _ = _wall_point_and_tangent(host, op.offset_m, op.offset_reference)

        if dismissed:
            findings.append(
                AmbientFinding(
                    finding_id=fid,
                    code="ORPHANED_OPENING",
                    severity="BLOCKER",
                    title="Orphaned or out-of-bounds opening",
                    plain_english_reason=issue_reason,
                    affected_entity_ids=affected,
                    repairable=False,
                    dismissed=True,
                    repair_preview_id=None,
                    location_xy=loc,
                )
            )
            continue

        pid = _stable_preview_id(fid)
        before_doc_dict = None
        after_doc_dict = None
        if repair_mode == "clamp" and host is not None:
            updated_op = op.model_copy(update={"offset_m": round(clamped_offset, 6)})
            if include_doc_snapshots:
                base_dump = base_dump_fn()
                before_doc_dict = base_dump
                after_doc_dict = _fast_patch_doc(
                    base_dump,
                    updated_openings={op.entity_id: updated_op.model_dump(mode="json")},
                )
            before_ops = [{"op": "set_opening_offset", "entity_id": op.entity_id, "offset_m": op.offset_m}]
            after_ops = [
                {"op": "set_opening_offset", "entity_id": op.entity_id, "offset_m": round(clamped_offset, 6)}
            ]
            effects = [
                f"Shifts opening '{op.entity_id}' offset from {op.offset_m:.3f} m to {clamped_offset:.3f} m inside host wall '{host.entity_id}'."
            ]
        else:
            if include_doc_snapshots:
                base_dump = base_dump_fn()
                before_doc_dict = base_dump
                after_doc_dict = _fast_patch_doc(
                    base_dump, removed_opening_ids={op.entity_id}
                )
            before_ops = [{"op": "add_opening", **op.model_dump(mode="json")}]
            after_ops = [{"op": "delete_entities", "entity_ids": [op.entity_id]}]
            effects = [f"Removes orphaned opening '{op.entity_id}'."]

        previews.append(
            RepairPreview(
                preview_id=pid,
                finding_id=fid,
                code="ORPHANED_OPENING",
                title="Fix orphaned opening",
                reason=issue_reason,
                effects=effects,
                affected_ids=affected,
                before_ops=before_ops,
                after_ops=after_ops,
                before_doc=before_doc_dict,
                after_doc=after_doc_dict,
                applied=False,
            )
        )
        findings.append(
            AmbientFinding(
                finding_id=fid,
                code="ORPHANED_OPENING",
                severity="BLOCKER",
                title="Orphaned or out-of-bounds opening",
                plain_english_reason=issue_reason,
                affected_entity_ids=affected,
                repairable=True,
                dismissed=False,
                repair_preview_id=pid,
                location_xy=loc,
            )
        )
    return findings, previews


def _detect_rooms_lightweight(walls: Sequence[Wall2D]) -> list[RoomZone2D]:
    """Fast centerline polygonize room extraction for documents without precomputed rooms."""
    if len(walls) < 3 or len(walls) > 400:
        return []
    by_storey: dict[int, list[Wall2D]] = {}
    for w in walls:
        by_storey.setdefault(w.storey_index, []).append(w)

    rooms: list[RoomZone2D] = []
    for storey_idx, st_walls in by_storey.items():
        if len(st_walls) < 3:
            continue
        lines = [
            LineString(tessellate_bulge_segment(w.start, w.end, w.bulge))
            if abs(w.bulge) > 1e-12
            else LineString([w.start, w.end])
            for w in st_walls
        ]
        noded = unary_union(lines)
        cycles = list(polygonize(noded))
        for idx, poly in enumerate(cycles):
            if poly.area < 0.25:
                continue
            coords = [(float(x), float(y)) for x, y in list(poly.exterior.coords)[:-1]]
            if len(coords) < 3:
                continue
            # Subtract nominal wall half-thickness conservatively for clear room interior check
            max_t = max((w.thickness_m for w in st_walls), default=0.2)
            inner = poly.buffer(-0.5 * max_t)
            if inner.is_empty or not isinstance(inner, Polygon):
                inner_coords = coords
                inner_area = float(poly.area)
                inner_perim = float(poly.length)
            else:
                inner_coords = [(float(x), float(y)) for x, y in list(inner.exterior.coords)[:-1]]
                inner_area = float(inner.area)
                inner_perim = float(inner.length)
            rooms.append(
                RoomZone2D(
                    entity_id=f"room_auto_s{storey_idx}_{idx + 1}",
                    room_id=f"room_auto_s{storey_idx}_{idx + 1}",
                    name=f"Room {idx + 1}",
                    storey_id=f"storey-{storey_idx}",
                    storey_index=storey_idx,
                    polygon_xy=inner_coords,
                    area_m2=round(inner_area, 4),
                    perimeter_m=round(inner_perim, 4),
                    wall_ids=[],
                )
            )
    return rooms


def _check_ada_and_egress(
    doc: CadDocumentV1,
    *,
    max_egress_travel_m: float,
    dismissed_ids: set[str],
    dismissed_keys: set[tuple[str, tuple[str, ...]]],
    deadline: float,
) -> tuple[list[AmbientFinding], bool]:
    """Check 1500 mm ADA turning circle and egress travel distance within budget."""
    findings: list[AmbientFinding] = []
    rooms = list(doc.rooms)
    if not rooms and doc.walls and len(doc.walls) <= 400 and time.perf_counter() < deadline:
        rooms = _detect_rooms_lightweight(doc.walls)
    if not rooms:
        return findings, False

    timed_out = False
    for rm in rooms:
        if time.perf_counter() > deadline:
            timed_out = True
            break
        poly = Polygon(rm.polygon_xy)
        if not poly.is_valid:
            poly = poly.buffer(0)
        eroded = poly.buffer(-ADA_TURNING_RADIUS_M)
        has_circle = not eroded.is_empty and eroded.area > 1e-6
        if not has_circle:
            minx, miny, maxx, maxy = poly.bounds
            width_m = round(maxx - minx, 2)
            depth_m = round(maxy - miny, 2)
            affected = [rm.entity_id, *rm.wall_ids]
            fid = _stable_finding_id("ADA_TURNING_CIRCLE", [rm.entity_id])
            dismissed = _is_dismissed(
                fid, "ADA_TURNING_CIRCLE", [rm], dismissed_ids, dismissed_keys
            )
            rep = poly.representative_point()
            findings.append(
                AmbientFinding(
                    finding_id=fid,
                    code="ADA_TURNING_CIRCLE",
                    severity="WARNING",
                    title="ADA 1500 mm turning circle clearance missing",
                    plain_english_reason=(
                        f"'{rm.name}' ({width_m:.2f} m × {depth_m:.2f} m) cannot accommodate a "
                        "1500 mm wheelchair turning circle."
                    ),
                    affected_entity_ids=affected,
                    repairable=False,
                    dismissed=dismissed,
                    repair_preview_id=None,
                    location_xy=(float(rep.x), float(rep.y)),
                )
            )

    if timed_out or not doc.walls or not doc.openings:
        return findings, timed_out

    # Egress travel check (bounded to reasonable room/wall count so 5,000-seg SLA is guaranteed)
    if len(doc.walls) <= 250 and len(rooms) <= 30 and time.perf_counter() < deadline:
        egress_res = compute_egress_travel_paths(
            rooms, doc.walls, doc.openings, max_travel_m=max_egress_travel_m
        )
        if egress_res.get("error"):
            fid = _stable_finding_id("EGRESS_TRAVEL_DISTANCE", ["no_exit_door"])
            dismissed = _is_dismissed(fid, "EGRESS_TRAVEL_DISTANCE", [], dismissed_ids, dismissed_keys)
            findings.append(
                AmbientFinding(
                    finding_id=fid,
                    code="EGRESS_TRAVEL_DISTANCE",
                    severity="BLOCKER",
                    title="No exit door available for egress",
                    plain_english_reason=str(egress_res["error"]),
                    affected_entity_ids=[rm.entity_id for rm in rooms[:10]],
                    repairable=False,
                    dismissed=dismissed,
                    repair_preview_id=None,
                )
            )
        else:
            room_by_id = {r.room_id: r for r in rooms}
            for p_info in egress_res.get("paths", []):
                if p_info.get("passed"):
                    continue
                rm_id = str(p_info.get("room_id") or "")
                rm = room_by_id.get(rm_id)
                dist_m = p_info.get("travel_distance_m")
                fid = _stable_finding_id("EGRESS_TRAVEL_DISTANCE", [rm.entity_id if rm else rm_id])
                dismissed = _is_dismissed(
                    fid,
                    "EGRESS_TRAVEL_DISTANCE",
                    [rm] if rm else [],
                    dismissed_ids,
                    dismissed_keys,
                )
                dist_str = "unreachable" if dist_m is None or math.isinf(float(dist_m)) else f"{float(dist_m):.1f} m"
                findings.append(
                    AmbientFinding(
                        finding_id=fid,
                        code="EGRESS_TRAVEL_DISTANCE",
                        severity="BLOCKER",
                        title="Egress travel distance exceeds limit",
                        plain_english_reason=(
                            f"Egress travel distance from '{p_info.get('name') or rm_id}' is {dist_str} "
                            f"(limit {max_egress_travel_m:.1f} m)."
                        ),
                        affected_entity_ids=[rm.entity_id if rm else rm_id],
                        repairable=False,
                        dismissed=dismissed,
                        repair_preview_id=None,
                    )
                )

    return findings, timed_out


def _constraint_residual(c: CadConstraint, ent_map: dict[str, Any]) -> float:
    eids = [eid for eid in c.entity_ids if eid in ent_map]
    if not eids:
        return 0.0
    if c.kind == "horizontal":
        ent = ent_map[eids[0]]
        if hasattr(ent, "start") and hasattr(ent, "end"):
            return abs(float(ent.end[1]) - float(ent.start[1]))
    elif c.kind == "vertical":
        ent = ent_map[eids[0]]
        if hasattr(ent, "start") and hasattr(ent, "end"):
            return abs(float(ent.end[0]) - float(ent.start[0]))
    elif c.kind == "coincident" and len(eids) >= 2:
        ea, eb = ent_map[eids[0]], ent_map[eids[1]]
        ia = c.anchor_indices[0] if len(c.anchor_indices) >= 1 else 0
        ib = c.anchor_indices[1] if len(c.anchor_indices) >= 2 else 0
        pa = (ea.end if ia == 1 and hasattr(ea, "end") else getattr(ea, "start", getattr(ea, "center", (0.0, 0.0))))
        pb = (eb.end if ib == 1 and hasattr(eb, "end") else getattr(eb, "start", getattr(eb, "center", (0.0, 0.0))))
        return math.hypot(pa[0] - pb[0], pa[1] - pb[1])
    elif c.kind == "distance":
        target = float(c.target_value if c.target_value is not None else 0.0)
        if len(eids) == 1 and hasattr(ent_map[eids[0]], "start") and hasattr(ent_map[eids[0]], "end"):
            ea = ent_map[eids[0]]
            return abs(math.hypot(ea.end[0] - ea.start[0], ea.end[1] - ea.start[1]) - target)
        if len(eids) >= 2:
            ea, eb = ent_map[eids[0]], ent_map[eids[1]]
            ia = c.anchor_indices[0] if len(c.anchor_indices) >= 1 else 0
            ib = c.anchor_indices[1] if len(c.anchor_indices) >= 2 else 0
            pa = (ea.end if ia == 1 and hasattr(ea, "end") else getattr(ea, "start", getattr(ea, "center", (0.0, 0.0))))
            pb = (eb.end if ib == 1 and hasattr(eb, "end") else getattr(eb, "start", getattr(eb, "center", (0.0, 0.0))))
            return abs(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - target)
    elif c.kind == "radius":
        ea = ent_map[eids[0]]
        if hasattr(ea, "radius_m") and c.target_value is not None:
            return abs(float(ea.radius_m) - float(c.target_value))
    elif c.kind == "equal_length" and len(eids) >= 2:
        ea, eb = ent_map[eids[0]], ent_map[eids[1]]
        if hasattr(ea, "start") and hasattr(ea, "end") and hasattr(eb, "start") and hasattr(eb, "end"):
            la = math.hypot(ea.end[0] - ea.start[0], ea.end[1] - ea.start[1])
            lb = math.hypot(eb.end[0] - eb.start[0], eb.end[1] - eb.start[1])
            return abs(la - lb)
    elif c.kind == "parallel" and len(eids) >= 2:
        ea, eb = ent_map[eids[0]], ent_map[eids[1]]
        if hasattr(ea, "start") and hasattr(eb, "start"):
            ax, ay = ea.end[0] - ea.start[0], ea.end[1] - ea.start[1]
            bx, by = eb.end[0] - eb.start[0], eb.end[1] - eb.start[1]
            la, lb = max(1e-9, math.hypot(ax, ay)), max(1e-9, math.hypot(bx, by))
            return abs((ax * by - ay * bx) / (la * lb))
    elif c.kind == "perpendicular" and len(eids) >= 2:
        ea, eb = ent_map[eids[0]], ent_map[eids[1]]
        if hasattr(ea, "start") and hasattr(eb, "start"):
            ax, ay = ea.end[0] - ea.start[0], ea.end[1] - ea.start[1]
            bx, by = eb.end[0] - eb.start[0], eb.end[1] - eb.start[1]
            la, lb = max(1e-9, math.hypot(ax, ay)), max(1e-9, math.hypot(bx, by))
            return abs((ax * bx + ay * by) / (la * lb))
    elif c.kind == "angle":
        target_rad = math.radians(float(c.target_value if c.target_value is not None else 0.0))
        if len(eids) == 1 and hasattr(ent_map[eids[0]], "start"):
            ea = ent_map[eids[0]]
            ang = math.atan2(ea.end[1] - ea.start[1], ea.end[0] - ea.start[0])
            return abs(((ang - target_rad + math.pi) % (2.0 * math.pi)) - math.pi)
        if len(eids) >= 2 and hasattr(ent_map[eids[0]], "start") and hasattr(ent_map[eids[1]], "start"):
            ea, eb = ent_map[eids[0]], ent_map[eids[1]]
            ang_a = math.atan2(ea.end[1] - ea.start[1], ea.end[0] - ea.start[0])
            ang_b = math.atan2(eb.end[1] - eb.start[1], eb.end[0] - eb.start[0])
            return abs((((ang_b - ang_a) - target_rad + math.pi) % (2.0 * math.pi)) - math.pi)
    return 0.0


def _check_constraints(
    doc: CadDocumentV1,
    *,
    include_doc_snapshots: bool,
    base_dump_fn: Any,
    dismissed_ids: set[str],
    dismissed_keys: set[tuple[str, tuple[str, ...]]],
    deadline: float,
) -> tuple[list[AmbientFinding], list[RepairPreview], bool]:
    findings: list[AmbientFinding] = []
    previews: list[RepairPreview] = []
    active = [c for c in doc.constraints if c.active and c.kind != "fix"]
    if not active:
        return findings, previews, False

    ent_map: dict[str, Any] = {e.entity_id: e for e in doc.entities}
    for w in doc.walls:
        ent_map[w.entity_id] = w

    violated: list[tuple[CadConstraint, float]] = []
    for c in active:
        if time.perf_counter() > deadline:
            return findings, previews, True
        res = _constraint_residual(c, ent_map)
        if res > CONSTRAINT_RESIDUAL_TOL_M:
            violated.append((c, res))

    if not violated:
        return findings, previews, False

    # Try non-destructive constraint solve preview once if budget allows
    solved_doc: CadDocumentV1 | None = None
    if len(doc.constraints) <= 50 and time.perf_counter() < deadline:
        candidate = deepcopy(doc)
        solve_res = solve_constraints(candidate)
        if solve_res.solved or solve_res.residual_m <= CONSTRAINT_RESIDUAL_TOL_M:
            solved_doc = candidate

    for c, res in violated:
        affected_ents = [ent_map[eid] for eid in c.entity_ids if eid in ent_map]
        fid = _stable_finding_id("CONSTRAINT_VIOLATION", [c.constraint_id, *c.entity_ids])
        dismissed = _is_dismissed(
            fid, "CONSTRAINT_VIOLATION", affected_ents, dismissed_ids, dismissed_keys
        )
        reason = (
            f"Geometric constraint '{c.constraint_id}' ({c.kind}) is violated by {res * 1000.0:.2f} mm/deg."
        )
        if dismissed or solved_doc is None:
            findings.append(
                AmbientFinding(
                    finding_id=fid,
                    code="CONSTRAINT_VIOLATION",
                    severity="WARNING",
                    title=f"Constraint violation ({c.kind})",
                    plain_english_reason=reason,
                    affected_entity_ids=list(c.entity_ids),
                    repairable=False,
                    dismissed=dismissed,
                    repair_preview_id=None,
                )
            )
            continue

        pid = _stable_preview_id(fid)
        solved_ent_map: dict[str, Any] = {e.entity_id: e for e in solved_doc.entities}
        for w in solved_doc.walls:
            solved_ent_map[w.entity_id] = w

        upd_walls = {}
        upd_ents = {}
        before_ops: list[dict[str, Any]] = []
        after_ops: list[dict[str, Any]] = []
        for eid in c.entity_ids:
            orig = ent_map.get(eid)
            upd = solved_ent_map.get(eid)
            if orig is None or upd is None:
                continue
            if isinstance(upd, Wall2D):
                upd_walls[eid] = upd.model_dump(mode="json")
                before_ops.append({"op": "wall_state", "entity_id": eid, "start": list(orig.start), "end": list(orig.end)})
                after_ops.append({"op": "wall_state", "entity_id": eid, "start": list(upd.start), "end": list(upd.end)})
            else:
                upd_ents[eid] = upd.model_dump(mode="json")
                before_ops.append({"op": "entity_state", "entity_id": eid})
                after_ops.append({"op": "entity_state", "entity_id": eid})

        before_doc_dict = None
        after_doc_dict = None
        if include_doc_snapshots:
            base_dump = base_dump_fn()
            before_doc_dict = base_dump
            after_doc_dict = _fast_patch_doc(
                base_dump, updated_walls=upd_walls, updated_entities=upd_ents
            )

        previews.append(
            RepairPreview(
                preview_id=pid,
                finding_id=fid,
                code="CONSTRAINT_VIOLATION",
                title=f"Re-solve {c.kind} constraint",
                reason=reason,
                effects=[f"Re-solves '{c.constraint_id}' ({c.kind}) to satisfy geometric tolerance."],
                affected_ids=list(c.entity_ids),
                before_ops=before_ops,
                after_ops=after_ops,
                before_doc=before_doc_dict,
                after_doc=after_doc_dict,
                applied=False,
            )
        )
        findings.append(
            AmbientFinding(
                finding_id=fid,
                code="CONSTRAINT_VIOLATION",
                severity="WARNING",
                title=f"Constraint violation ({c.kind})",
                plain_english_reason=reason,
                affected_entity_ids=list(c.entity_ids),
                repairable=True,
                dismissed=False,
                repair_preview_id=pid,
            )
        )

    return findings, previews, False


def apply_repair_preview(doc: CadDocumentV1, preview: RepairPreview) -> CadDocumentV1:
    """Apply a RepairPreview non-destructively, returning a new validated CadDocumentV1."""
    if preview.after_doc is not None:
        return CadDocumentV1.model_validate(preview.after_doc)

    cloned = deepcopy(doc)
    wall_map = {w.entity_id: w for w in cloned.walls}
    op_map = {o.entity_id: o for o in cloned.openings}

    for op in preview.after_ops:
        op_name = op.get("op")
        if op_name == "stretch_entities":
            dx = float(op.get("dx") or 0.0)
            dy = float(op.get("dy") or 0.0)
            mode = str(op.get("endpoint_mode") or "end")
            for eid in op.get("entity_ids") or []:
                w = wall_map.get(eid)
                if w is None:
                    continue
                if mode == "start":
                    w.start = (w.start[0] + dx, w.start[1] + dy)
                elif mode == "end":
                    w.end = (w.end[0] + dx, w.end[1] + dy)
        elif op_name == "set_opening_offset":
            eid = str(op.get("entity_id") or "")
            if eid in op_map:
                op_map[eid].offset_m = float(op["offset_m"])
        elif op_name == "delete_entities":
            rem = set(op.get("entity_ids") or [])
            cloned.openings = [o for o in cloned.openings if o.entity_id not in rem]
            cloned.walls = [w for w in cloned.walls if w.entity_id not in rem]
            cloned.entities = [e for e in cloned.entities if e.entity_id not in rem]

    return CadDocumentV1.model_validate(cloned.model_dump(mode="python"))


def run_background_checks(
    doc: CadDocumentV1,
    *,
    enabled: bool | None = None,
    max_segments: int = DEFAULT_MAX_SEGMENTS,
    time_budget_ms: float = DEFAULT_TIME_BUDGET_MS,
    max_egress_travel_m: float = DEFAULT_MAX_EGRESS_TRAVEL_M,
    dismissed_finding_ids: Iterable[str] = (),
    dismissed_keys: Iterable[tuple[str, Sequence[str]]] = (),
    include_doc_snapshots: bool = True,
) -> AmbientBackgroundCheckResult:
    """Run bounded deterministic post-edit checks on CadDocumentV1 without mutating it."""
    t0 = time.perf_counter()
    is_enabled = (
        bool(settings.ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED)
        if enabled is None
        else bool(enabled)
    )
    seg_count = count_document_segments(doc)

    if not is_enabled:
        return AmbientBackgroundCheckResult(
            enabled=False,
            findings=[],
            previews=[],
            paused=False,
            pause_reason=None,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            segment_count=seg_count,
            checked_at=_utcnow_iso(),
        )

    if seg_count > max_segments:
        return AmbientBackgroundCheckResult(
            enabled=True,
            findings=[],
            previews=[],
            paused=True,
            pause_reason=(
                f"Proactive checks auto-paused: {seg_count} segments exceeds budget ({max_segments})."
            ),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            segment_count=seg_count,
            checked_at=_utcnow_iso(),
        )

    if time_budget_ms <= 0.0:
        return AmbientBackgroundCheckResult(
            enabled=True,
            findings=[],
            previews=[],
            paused=True,
            pause_reason="Proactive checks auto-paused: time budget exceeded.",
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            segment_count=seg_count,
            checked_at=_utcnow_iso(),
        )

    deadline = t0 + (time_budget_ms / 1000.0)
    dismissed_id_set = set(dismissed_finding_ids)
    dismissed_key_set = {(code, tuple(sorted(eids))) for code, eids in dismissed_keys}

    cached_dump: dict[str, Any] | None = None

    def _get_base_dump() -> dict[str, Any]:
        nonlocal cached_dump
        if cached_dump is None:
            cached_dump = doc.model_dump(mode="json")
        return cached_dump

    all_findings: list[AmbientFinding] = []
    all_previews: list[RepairPreview] = []
    paused = False
    pause_reason: str | None = None

    wall_findings, wall_previews, wall_timeout = _check_walls_connectivity_and_gaps(
        doc,
        include_doc_snapshots=include_doc_snapshots,
        base_dump_fn=_get_base_dump,
        dismissed_ids=dismissed_id_set,
        dismissed_keys=dismissed_key_set,
        deadline=deadline,
    )
    all_findings.extend(wall_findings)
    all_previews.extend(wall_previews)
    if wall_timeout:
        paused = True
        pause_reason = f"Proactive checks auto-paused after exceeding {time_budget_ms:.0f} ms budget."

    if not paused:
        op_findings, op_previews = _check_orphaned_openings(
            doc,
            include_doc_snapshots=include_doc_snapshots,
            base_dump_fn=_get_base_dump,
            dismissed_ids=dismissed_id_set,
            dismissed_keys=dismissed_key_set,
        )
        all_findings.extend(op_findings)
        all_previews.extend(op_previews)

    if not paused and time.perf_counter() < deadline:
        ada_egress_findings, ae_timeout = _check_ada_and_egress(
            doc,
            max_egress_travel_m=max_egress_travel_m,
            dismissed_ids=dismissed_id_set,
            dismissed_keys=dismissed_key_set,
            deadline=deadline,
        )
        all_findings.extend(ada_egress_findings)
        if ae_timeout:
            paused = True
            pause_reason = f"Proactive checks auto-paused after exceeding {time_budget_ms:.0f} ms budget."
    elif not paused:
        paused = True
        pause_reason = f"Proactive checks auto-paused after exceeding {time_budget_ms:.0f} ms budget."

    if not paused and time.perf_counter() < deadline:
        con_findings, con_previews, con_timeout = _check_constraints(
            doc,
            include_doc_snapshots=include_doc_snapshots,
            base_dump_fn=_get_base_dump,
            dismissed_ids=dismissed_id_set,
            dismissed_keys=dismissed_key_set,
            deadline=deadline,
        )
        all_findings.extend(con_findings)
        all_previews.extend(con_previews)
        if con_timeout:
            paused = True
            pause_reason = f"Proactive checks auto-paused after exceeding {time_budget_ms:.0f} ms budget."

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return AmbientBackgroundCheckResult(
        enabled=True,
        findings=all_findings,
        previews=all_previews,
        paused=paused,
        pause_reason=pause_reason,
        duration_ms=elapsed_ms,
        segment_count=seg_count,
        checked_at=_utcnow_iso(),
    )
