"""Bounded Gauss-Newton / Trust-Region geometric 2D CAD constraint solver."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
from scipy.optimize import least_squares

from app.services.cad_kernel.models import (
    Arc2D,
    BlockInsert,
    CadConstraint,
    CadDocumentV1,
    Circle2D,
    DetailCallout2D,
    Line2D,
    MText2D,
    SectionCutMarker2D,
    StrictModel,
    Text2D,
    Wall2D,
)

CONSTRAINT_TOL_M = 1e-7


class ConstraintSolveResult(StrictModel):
    solved: bool
    converged: bool
    residual_m: float
    dof_remaining: int
    conflict_culprit_ids: list[str]
    iterations: int
    updated_entity_ids: list[str]


def _wrap_angle_diff(diff: float) -> float:
    return (diff + math.pi) % (2.0 * math.pi) - math.pi


def _extract_entity_coords(ent: Any) -> list[float]:
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        return [float(ent.start[0]), float(ent.start[1]), float(ent.end[0]), float(ent.end[1])]
    if isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
        return [float(ent.center[0]), float(ent.center[1]), float(ent.radius_m)]
    if isinstance(ent, (Text2D, MText2D)):
        return [float(ent.position[0]), float(ent.position[1])]
    if isinstance(ent, BlockInsert):
        return [float(ent.insert[0]), float(ent.insert[1])]
    return []


def _apply_entity_coords(ent: Any, vals: Sequence[float]) -> None:
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        ent.start = (float(vals[0]), float(vals[1]))
        ent.end = (float(vals[2]), float(vals[3]))
    elif isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
        ent.center = (float(vals[0]), float(vals[1]))
        ent.radius_m = max(1e-6, float(vals[2]))
    elif isinstance(ent, (Text2D, MText2D)):
        ent.position = (float(vals[0]), float(vals[1]))
    elif isinstance(ent, BlockInsert):
        ent.insert = (float(vals[0]), float(vals[1]))


def _anchor_xy(coords: Sequence[float], ent: Any, anchor_idx: int) -> tuple[float, float]:
    if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
        if anchor_idx == 1:
            return (coords[2], coords[3])
        return (coords[0], coords[1])
    if isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
        return (coords[0], coords[1])
    return (coords[0], coords[1])


def _solve_subset(
    entity_map: dict[str, Any],
    constraints: Sequence[CadConstraint],
) -> dict[str, Any]:
    active = [c for c in constraints if c.active]
    involved_ids: list[str] = []
    for c in active:
        for eid in c.entity_ids:
            if eid in entity_map and eid not in involved_ids:
                involved_ids.append(eid)

    base_coords: dict[str, list[float]] = {eid: _extract_entity_coords(entity_map[eid]) for eid in involved_ids}
    fixed_slots: set[tuple[str, int]] = set()
    for c in active:
        if c.kind != "fix":
            continue
        for eid in c.entity_ids:
            if eid not in base_coords:
                continue
            ent = entity_map[eid]
            n_c = len(base_coords[eid])
            if isinstance(ent, (Line2D, Wall2D, SectionCutMarker2D)):
                indices = c.anchor_indices if c.anchor_indices else [0, 1]
                for aidx in indices:
                    if aidx == 0:
                        fixed_slots.add((eid, 0))
                        fixed_slots.add((eid, 1))
                    elif aidx == 1:
                        fixed_slots.add((eid, 2))
                        fixed_slots.add((eid, 3))
            elif isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)):
                indices = c.anchor_indices if c.anchor_indices else [0, 1]
                for aidx in indices:
                    if aidx == 0:
                        fixed_slots.add((eid, 0))
                        fixed_slots.add((eid, 1))
                    elif aidx == 1 and n_c >= 3:
                        fixed_slots.add((eid, 2))
            else:
                for slot in range(n_c):
                    fixed_slots.add((eid, slot))

    free_map: list[tuple[str, int]] = []
    x0_list: list[float] = []
    lb_list: list[float] = []
    ub_list: list[float] = []
    for eid in involved_ids:
        coords = base_coords[eid]
        ent = entity_map[eid]
        for slot_idx, val in enumerate(coords):
            if (eid, slot_idx) in fixed_slots:
                continue
            free_map.append((eid, slot_idx))
            x0_list.append(val)
            if isinstance(ent, (Circle2D, Arc2D, DetailCallout2D)) and slot_idx == 2:
                lb_list.append(1e-5)
                ub_list.append(1e6)
            else:
                lb_list.append(-1e6)
                ub_list.append(1e6)

    def _unpack(x_vec: np.ndarray) -> dict[str, list[float]]:
        state = {eid: list(vals) for eid, vals in base_coords.items()}
        for k, (eid, slot_idx) in enumerate(free_map):
            state[eid][slot_idx] = float(x_vec[k])
        return state

    non_fix = [c for c in active if c.kind != "fix"]

    def _eval_residuals(x_vec: np.ndarray) -> tuple[np.ndarray, list[tuple[str, int, int]]]:
        state = _unpack(x_vec)
        res_vals: list[float] = []
        spans: list[tuple[str, int, int]] = []
        for c in non_fix:
            start_i = len(res_vals)
            eids = [eid for eid in c.entity_ids if eid in state]
            if not eids:
                continue
            if c.kind == "horizontal":
                coords = state[eids[0]]
                if len(coords) >= 4:
                    res_vals.append(coords[3] - coords[1])
            elif c.kind == "vertical":
                coords = state[eids[0]]
                if len(coords) >= 4:
                    res_vals.append(coords[2] - coords[0])
            elif c.kind == "coincident" and len(eids) >= 2:
                ia = c.anchor_indices[0] if len(c.anchor_indices) >= 1 else 0
                ib = c.anchor_indices[1] if len(c.anchor_indices) >= 2 else 0
                pa = _anchor_xy(state[eids[0]], entity_map[eids[0]], ia)
                pb = _anchor_xy(state[eids[1]], entity_map[eids[1]], ib)
                res_vals.append(pa[0] - pb[0])
                res_vals.append(pa[1] - pb[1])
            elif c.kind == "distance":
                target = float(c.target_value if c.target_value is not None else 0.0)
                if len(eids) == 1 and len(state[eids[0]]) >= 4:
                    cs = state[eids[0]]
                    d = math.hypot(cs[2] - cs[0], cs[3] - cs[1])
                    res_vals.append(d - target)
                elif len(eids) >= 2:
                    ia = c.anchor_indices[0] if len(c.anchor_indices) >= 1 else 0
                    ib = c.anchor_indices[1] if len(c.anchor_indices) >= 2 else 0
                    pa = _anchor_xy(state[eids[0]], entity_map[eids[0]], ia)
                    pb = _anchor_xy(state[eids[1]], entity_map[eids[1]], ib)
                    res_vals.append(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - target)
            elif c.kind == "radius":
                cs = state[eids[0]]
                if len(cs) >= 3:
                    target = float(c.target_value if c.target_value is not None else cs[2])
                    res_vals.append(cs[2] - target)
            elif c.kind == "equal_length" and len(eids) >= 2:
                ca, cb = state[eids[0]], state[eids[1]]
                if len(ca) >= 4 and len(cb) >= 4:
                    la = math.hypot(ca[2] - ca[0], ca[3] - ca[1])
                    lb = math.hypot(cb[2] - cb[0], cb[3] - cb[1])
                    res_vals.append(la - lb)
            elif c.kind == "parallel" and len(eids) >= 2:
                ca, cb = state[eids[0]], state[eids[1]]
                if len(ca) >= 4 and len(cb) >= 4:
                    ax, ay = ca[2] - ca[0], ca[3] - ca[1]
                    bx, by = cb[2] - cb[0], cb[3] - cb[1]
                    la = max(1e-9, math.hypot(ax, ay))
                    lb = max(1e-9, math.hypot(bx, by))
                    res_vals.append((ax * by - ay * bx) / (la * lb))
            elif c.kind == "perpendicular" and len(eids) >= 2:
                ca, cb = state[eids[0]], state[eids[1]]
                if len(ca) >= 4 and len(cb) >= 4:
                    ax, ay = ca[2] - ca[0], ca[3] - ca[1]
                    bx, by = cb[2] - cb[0], cb[3] - cb[1]
                    la = max(1e-9, math.hypot(ax, ay))
                    lb = max(1e-9, math.hypot(bx, by))
                    res_vals.append((ax * bx + ay * by) / (la * lb))
            elif c.kind == "angle":
                target_rad = math.radians(float(c.target_value if c.target_value is not None else 0.0))
                if len(eids) == 1 and len(state[eids[0]]) >= 4:
                    ca = state[eids[0]]
                    ang = math.atan2(ca[3] - ca[1], ca[2] - ca[0])
                    res_vals.append(_wrap_angle_diff(ang - target_rad))
                elif len(eids) >= 2 and len(state[eids[0]]) >= 4 and len(state[eids[1]]) >= 4:
                    ca, cb = state[eids[0]], state[eids[1]]
                    ang_a = math.atan2(ca[3] - ca[1], ca[2] - ca[0])
                    ang_b = math.atan2(cb[3] - cb[1], cb[2] - cb[0])
                    res_vals.append(_wrap_angle_diff((ang_b - ang_a) - target_rad))
            elif c.kind == "tangent" and len(eids) >= 2:
                ea, eb = entity_map[eids[0]], entity_map[eids[1]]
                ca, cb = state[eids[0]], state[eids[1]]
                if isinstance(ea, (Line2D, Wall2D)) and isinstance(eb, (Circle2D, Arc2D)):
                    dx, dy = ca[2] - ca[0], ca[3] - ca[1]
                    L = max(1e-9, math.hypot(dx, dy))
                    dist_line = abs((cb[0] - ca[0]) * dy - (cb[1] - ca[1]) * dx) / L
                    res_vals.append(dist_line - cb[2])
                elif isinstance(eb, (Line2D, Wall2D)) and isinstance(ea, (Circle2D, Arc2D)):
                    dx, dy = cb[2] - cb[0], cb[3] - cb[1]
                    L = max(1e-9, math.hypot(dx, dy))
                    dist_line = abs((ca[0] - cb[0]) * dy - (ca[1] - cb[1]) * dx) / L
                    res_vals.append(dist_line - ca[2])
                elif isinstance(ea, (Circle2D, Arc2D)) and isinstance(eb, (Circle2D, Arc2D)):
                    dc = math.hypot(cb[0] - ca[0], cb[1] - ca[1])
                    ext_err = dc - (ca[2] + cb[2])
                    int_err = dc - abs(ca[2] - cb[2])
                    res_vals.append(ext_err if abs(ext_err) <= abs(int_err) else int_err)

            end_i = len(res_vals)
            if end_i > start_i:
                spans.append((c.constraint_id, start_i, end_i))
        return np.asarray(res_vals, dtype=np.float64), spans

    if not x0_list or not non_fix:
        x_empty = np.asarray(x0_list, dtype=np.float64)
        r_vec, spans = _eval_residuals(x_empty)
        max_r = float(np.max(np.abs(r_vec))) if r_vec.size > 0 else 0.0
        return {
            "solved": max_r <= CONSTRAINT_TOL_M,
            "residual_m": max_r,
            "dof_remaining": len(x0_list),
            "state": _unpack(x_empty),
            "iterations": 0,
            "r_vec": r_vec,
            "spans": spans,
            "involved_ids": involved_ids,
        }

    x0 = np.asarray(x0_list, dtype=np.float64)
    lb = np.asarray(lb_list, dtype=np.float64)
    ub = np.asarray(ub_list, dtype=np.float64)

    def _fun(x: np.ndarray) -> np.ndarray:
        r, _ = _eval_residuals(x)
        return r

    ls_res = least_squares(
        _fun,
        x0,
        bounds=(lb, ub),
        method="trf",
        ftol=1e-9,
        xtol=1e-9,
        gtol=1e-9,
        max_nfev=200,
    )
    r_vec, spans = _eval_residuals(ls_res.x)
    max_r = float(np.max(np.abs(r_vec))) if r_vec.size > 0 else 0.0
    if ls_res.jac.size > 0:
        s_vals = np.linalg.svd(ls_res.jac, compute_uv=False)
        rank = int(np.sum(s_vals > 1e-7))
    else:
        rank = 0
    dof_rem = max(0, len(x0) - rank)

    return {
        "solved": max_r <= CONSTRAINT_TOL_M,
        "residual_m": max_r,
        "dof_remaining": dof_rem,
        "state": _unpack(ls_res.x),
        "iterations": int(ls_res.nfev),
        "r_vec": r_vec,
        "spans": spans,
        "involved_ids": involved_ids,
    }


def solve_constraints(
    doc: CadDocumentV1,
    *,
    apply_on_fail: bool = False,
) -> ConstraintSolveResult:
    """Solve all active geometric constraints in doc using bounded scipy.optimize.least_squares."""
    entity_map: dict[str, Any] = {}
    for ent in doc.entities:
        entity_map[ent.entity_id] = ent
    for w in doc.walls:
        entity_map[w.entity_id] = w

    active = [c for c in doc.constraints if c.active]
    if not active:
        return ConstraintSolveResult(
            solved=True,
            converged=True,
            residual_m=0.0,
            dof_remaining=0,
            conflict_culprit_ids=[],
            iterations=0,
            updated_entity_ids=[],
        )

    res = _solve_subset(entity_map, active)
    culprits: list[str] = []
    if not res["solved"]:
        # Leave-one-out minimal conflict set detection on non-fix constraints first
        for idx, c in enumerate(active):
            if c.kind == "fix":
                continue
            subset = [other for j, other in enumerate(active) if j != idx]
            sub_res = _solve_subset(entity_map, subset)
            if sub_res["solved"]:
                culprits.append(c.constraint_id)
        if not culprits:
            # Fall back to every constraint with residual > CONSTRAINT_TOL_M
            r_vec = res["r_vec"]
            for cid, s_i, e_i in res["spans"]:
                if float(np.max(np.abs(r_vec[s_i:e_i]))) > CONSTRAINT_TOL_M:
                    culprits.append(cid)

    updated_ids: list[str] = []
    if res["solved"] or apply_on_fail:
        for eid, coords in res["state"].items():
            ent = entity_map.get(eid)
            if ent is not None:
                _apply_entity_coords(ent, coords)
                updated_ids.append(eid)

    return ConstraintSolveResult(
        solved=bool(res["solved"]),
        converged=bool(res["solved"]),
        residual_m=float(res["residual_m"]),
        dof_remaining=int(res["dof_remaining"]),
        conflict_culprit_ids=culprits,
        iterations=int(res["iterations"]),
        updated_entity_ids=updated_ids,
    )
