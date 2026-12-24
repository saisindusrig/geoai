"""Multi-Discipline 3D BIM Clash Detection & Coordination Engine.

Implements Navisworks / BIMcollab / ISO 19650 style spatial coordination across:
  - STR : Primary & Secondary Structural Systems (Columns, Beams, Girders, Slabs, Piers, Foundations)
  - ARCH: Architectural Envelope, Partitions, Glazing, Roofing, Barriers, Stairs, Finishes
  - MEP : Mechanical, Electrical, Plumbing, Drainage, HVAC Ducts, Utilities, Conduit
  - DET : Structural Detailing (Rebar Cages, Post-Tensioning Ducts, Gusset Plates, Bolts, Studs)
  - GEO : Geotechnical & Earthworks (Excavation, Grading, Backfill, Riprap, Subbase)

Supports both persisted EditableModel revisions (`document["components"]`) and raw compiled
geometry specs (`geometry_spec["objects"]`), as well as federated external IFC4 component overlays.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.services.design.bbs_and_clash import check_internal_rebar_clearances

DISCIPLINES: tuple[str, ...] = ("STR", "ARCH", "MEP", "DET", "GEO")

DISCIPLINE_LABELS: dict[str, str] = {
    "STR": "Structural",
    "ARCH": "Architectural",
    "MEP": "MEP & Utilities",
    "DET": "Rebar & Connections",
    "GEO": "Geotechnical & Site",
}


def _extract_meta(comp: dict[str, Any]) -> dict[str, Any]:
    meta = comp.get("metadata")
    if isinstance(meta, dict):
        return meta
    geom = comp.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("metadata"), dict):
        return geom["metadata"]
    return {}


def classify_bim_discipline(comp: dict[str, Any]) -> str:
    """Classify any native StruvoCivil or imported IFC component into STR, ARCH, MEP, DET, or GEO."""
    meta = _extract_meta(comp)
    explicit = str(comp.get("discipline") or meta.get("discipline") or "").strip().upper()
    if explicit in DISCIPLINES:
        return explicit

    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    name = str(comp.get("name") or comp.get("id") or "").strip().lower()
    group = str(comp.get("layer_group") or "").strip().lower()
    tokens = f"{cat} {name} {group}"

    # 0. Explicit earthwork / geotechnical volumes (even if exported as IFCFOOTING)
    if any(
        k in tokens
        for k in (
            "excavation",
            "grading",
            "backfill",
            "embankment",
            "granular_filter",
            "riprap",
            "subbase",
            "subgrade",
            "bedding",
            "blinding",
            "lean_concrete",
        )
    ):
        return "GEO"

    ifc_type = str(comp.get("ifcType") or comp.get("ifc_type") or meta.get("ifcType") or "").strip().upper()
    if ifc_type:
        if any(tok in ifc_type for tok in ("PIPE", "DUCT", "CABLE", "FLOW", "VALVE", "PUMP", "CONDUIT", "SANITARY", "LIGHT")):
            return "MEP"
        if any(tok in ifc_type for tok in ("REINFORCING", "TENDON", "FASTENER")):
            return "DET"
        if any(
            tok in ifc_type
            for tok in ("WALL", "CURTAINWALL", "WINDOW", "DOOR", "ROOF", "RAILING", "STAIR", "RAMP", "COVERING", "FURNISHING")
        ):
            return "ARCH"
        if any(tok in ifc_type for tok in ("EARTH", "GEOTECH", "GEOGRAPHIC")):
            return "GEO"
        if any(tok in ifc_type for tok in ("COLUMN", "BEAM", "SLAB", "MEMBER", "FOOTING", "PILE", "PLATE")):
            return "STR"

    # 1. Structural detailing (Rebar, PT tendons, Steel connection hardware)
    if any(
        k in cat
        for k in (
            "rebar",
            "pt_duct",
            "gusset",
            "bolt",
            "fastener",
            "shear_stud",
            "stiffener",
            "splice",
            "tendon",
            "anchor_rod",
        )
    ) or any(k in name for k in ("rebar", "pt_duct", "pt-duct", "shear_stud", "anchor_rod", "gusset_plate", "bolt_cluster")):
        return "DET"

    # 1b. Structural stay-cable guide sleeves on steel layer are STR (not MEP plumbing pipes)
    if meta.get("stay_guide_pipe") or "stay_deck_anc" in name:
        return "STR"

    # 2. MEP & Civil Utilities (word-boundary safe so 'viaduct' / 'aqueduct' are not misclassified as 'duct')
    if (
        any(
            k in cat
            for k in (
                "mep",
                "pipe",
                "drain",
                "scupper",
                "utility",
                "utilities",
                "conduit",
                "cable_tray",
                "lighting",
                "hvac",
                "plumbing",
                "electrical",
                "solar_panel",
                "photovoltaic",
                "pump",
                "valve",
            )
        )
        or bool(re.search(r"(?<![a-z])duct", cat))
        or bool(re.search(r"(?<![a-z])(pipe|duct|conduit|cable_tray|hvac|plumbing|scupper|luminaire|light_pole)", name))
    ):
        return "MEP"

    # 3. Geotechnical & Earthworks
    if any(
        k in cat
        for k in (
            "geo",
            "excavation",
            "grading",
            "backfill",
            "embankment",
            "riprap",
            "subbase",
            "subgrade",
            "bedding",
            "blinding",
            "lean_concrete",
            "grout",
            "terrain",
            "soil",
            "water",
        )
    ):
        return "GEO"

    # 4. Architectural Envelope, Non-structural barriers, Finishes & Circulation
    if any(
        k in cat
        for k in (
            "arch",
            "cladding",
            "masonry",
            "glazing",
            "curtain_wall",
            "facade",
            "window",
            "door",
            "roofing",
            "roof_panel",
            "sheeting",
            "railing",
            "handrail",
            "barrier",
            "guardrail",
            "stair",
            "walkway",
            "sidewalk",
            "asphalt",
            "wearing",
            "marking",
            "room",
            "partition",
            "louvre",
            "louver",
            "skylight",
            "canopy",
            "finish",
            "finishes",
            "floor_finish",
            "raised_floor",
            "ceiling_finish",
            "acoustic_ceiling",
            "flooring",
            "screed",
            "elevator",
            "escalator",
            "vertical_transport",
            "fitout",
        )
    ) or cat == "wall":
        return "ARCH"

    return "STR"


def _structural_role(comp: dict[str, Any]) -> str:
    meta = _extract_meta(comp)
    cat = str(comp.get("category") or comp.get("layer") or "").strip().lower()
    name = str(comp.get("name") or comp.get("id") or "").strip().lower()
    s = f"{cat} {name}"
    if any(k in s for k in ("pier_cap", "pier-cap", "pile_cap", "pile-cap", "abutment", "wingwall")):
        return "cap"
    if (
        meta.get("assembly_role") == "foundation"
        or cat in ("footings", "footing", "foundations", "piles")
        or any(k in s for k in ("footing", "pad_footing", "spread_footing", "pile", "caisson", "base_plinth", "cutwater_plinth"))
    ):
        return "foundation"
    if any(k in s for k in ("bearing", "pedestal", "base_plate", "base-plate", "expansion_joint", "expansion-joint")):
        return "bearing"
    if any(k in s for k in ("column", "pier", "pylon", "post")):
        return "column"
    if any(
        k in s
        for k in (
            "purlin",
            "girt",
            "brace",
            "bracing",
            "truss",
            "diaphragm",
            "cross_frame",
            "chord",
            "tie_rod",
            "stay_cable",
            "arch_hanger",
            "cables",
            "guide_pipe",
        )
    ):
        return "secondary"
    if any(k in s for k in ("beam", "girder", "rafter", "stringer", "header", "lintel", "plinth")):
        return "beam"
    if any(k in s for k in ("slab", "deck", "soffit", "raft", "cantilever", "shell", "shells", "surface", "membrane")):
        return "slab"
    if any(k in s for k in ("shear_core", "retaining", "wall")):
        return "wall"
    return "other"


def _rot_matrix_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Return 3 orthonormal column axes (U0, U1, U2) for R = Rz(rz) @ Ry(ry) @ Rx(rx)."""
    if abs(rx_deg) < 1e-7 and abs(ry_deg) < 1e-7 and abs(rz_deg) < 1e-7:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    u0 = (cz * cy, sz * cy, -sy)
    u1 = (cz * sy * sx - sz * cx, sz * sy * sx + cz * cx, cy * sx)
    u2 = (cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx)
    return (u0, u1, u2)


def _rot_matrix_rxyz(rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    """Return 3 orthonormal column axes (U0, U1, U2) for intrinsic R = Rx(rx) @ Ry(ry) @ Rz(rz)."""
    if abs(rx_deg) < 1e-7 and abs(ry_deg) < 1e-7 and abs(rz_deg) < 1e-7:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    u0 = (cy * cz, cx * sz + sx * sy * cz, sx * sz - cx * sy * cz)
    u1 = (-cy * sz, cx * cz - sx * sy * sz, sx * cz + cx * sy * sz)
    u2 = (sy, -sx * cy, cx * cy)
    return (u0, u1, u2)


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale_v(a: tuple[float, float, float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: tuple[float, float, float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


@dataclass(slots=True)
class _BvhNode:
    bmin: tuple[float, float, float]
    bmax: tuple[float, float, float]
    left: int = -1
    right: int = -1
    tri_start: int = 0
    tri_count: int = 0


def _point_tri_closest_np(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> tuple[float, np.ndarray]:
    """Exact closest point on 3D triangle (a, b, c) to point p (Ericson Ch. 5.1.5)."""
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = float(np.dot(ab, ap))
    d2 = float(np.dot(ac, ap))
    if d1 <= 0.0 and d2 <= 0.0:
        return (float(np.linalg.norm(ap)), a)

    bp = p - b
    d3 = float(np.dot(ab, bp))
    d4 = float(np.dot(ac, bp))
    if d3 >= 0.0 and d4 <= d3:
        return (float(np.linalg.norm(bp)), b)

    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / max(1e-30, d1 - d3)
        q = a + v * ab
        return (float(np.linalg.norm(p - q)), q)

    cp = p - c
    d5 = float(np.dot(ab, cp))
    d6 = float(np.dot(ac, cp))
    if d6 >= 0.0 and d5 <= d6:
        return (float(np.linalg.norm(cp)), c)

    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / max(1e-30, d2 - d6)
        q = a + w * ac
        return (float(np.linalg.norm(p - q)), q)

    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        w = (d4 - d3) / max(1e-30, (d4 - d3) + (d5 - d6))
        q = b + w * (c - b)
        return (float(np.linalg.norm(p - q)), q)

    denom = max(1e-30, va + vb + vc)
    v = vb / denom
    w = vc / denom
    q = a + ab * v + ac * w
    return (float(np.linalg.norm(p - q)), q)


def _seg_seg_closest_np(
    p1: np.ndarray, q1: np.ndarray, p2: np.ndarray, q2: np.ndarray
) -> tuple[float, np.ndarray, np.ndarray]:
    """Exact minimum 3D distance and closest point pair between [p1,q1] and [p2,q2]."""
    d1 = q1 - p1
    d2 = q2 - p2
    r = p1 - p2
    a = float(np.dot(d1, d1))
    e = float(np.dot(d2, d2))
    f = float(np.dot(d2, r))
    if a <= 1e-16 and e <= 1e-16:
        return (float(np.linalg.norm(r)), p1, p2)
    if a <= 1e-16:
        s = 0.0
        t = max(0.0, min(1.0, f / e))
    else:
        c = float(np.dot(d1, r))
        if e <= 1e-16:
            t = 0.0
            s = max(0.0, min(1.0, -c / a))
        else:
            b = float(np.dot(d1, d2))
            denom = a * e - b * b
            s = max(0.0, min(1.0, (b * f - c * e) / denom)) if denom > 1e-16 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t = 0.0
                s = max(0.0, min(1.0, -c / a))
            elif t > 1.0:
                t = 1.0
                s = max(0.0, min(1.0, (b - c) / a))
    c1 = p1 + d1 * s
    c2 = p2 + d2 * t
    return (float(np.linalg.norm(c1 - c2)), c1, c2)


def _seg_tri_intersect_np(
    p0: np.ndarray, p1: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray
) -> tuple[bool, float, np.ndarray | None, float, float]:
    """Möller-Trumbore segment [p0,p1] vs triangle (a,b,c). Returns (hit, t, hit_pt, u, v)."""
    d = p1 - p0
    e1 = b - a
    e2 = c - a
    h = np.cross(d, e2)
    det = float(np.dot(e1, h))
    if abs(det) < 1e-14:
        return (False, 0.0, None, 0.0, 0.0)
    inv_det = 1.0 / det
    s = p0 - a
    u = float(np.dot(s, h)) * inv_det
    if u < -1e-7 or u > 1.0 + 1e-7:
        return (False, 0.0, None, u, 0.0)
    q = np.cross(s, e1)
    v = float(np.dot(d, q)) * inv_det
    if v < -1e-7 or u + v > 1.0 + 1e-7:
        return (False, 0.0, None, u, v)
    t = float(np.dot(e2, q)) * inv_det
    if t < -1e-7 or t > 1.0 + 1e-7:
        return (False, t, None, u, v)
    t_c = max(0.0, min(1.0, t))
    return (True, t_c, p0 + t_c * d, u, v)


def _seg_tri_closest_np(
    p0: np.ndarray, p1: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray
) -> tuple[float, np.ndarray, np.ndarray]:
    """Exact minimum 3D distance and closest point pair between segment [p0,p1] and triangle (a,b,c)."""
    hit, _, hit_pt, _, _ = _seg_tri_intersect_np(p0, p1, a, b, c)
    if hit and hit_pt is not None:
        return (0.0, hit_pt, hit_pt)

    best_d, tri_pt = _point_tri_closest_np(p0, a, b, c)
    seg_pt = p0

    d1, qt1 = _point_tri_closest_np(p1, a, b, c)
    if d1 < best_d:
        best_d, seg_pt, tri_pt = d1, p1, qt1

    for e_a, e_b in ((a, b), (b, c), (c, a)):
        de, s_pt, t_pt = _seg_seg_closest_np(p0, p1, e_a, e_b)
        if de < best_d:
            best_d, seg_pt, tri_pt = de, s_pt, t_pt
    return (best_d, seg_pt, tri_pt)


def _aabb_aabb_dist_sq(
    amin: tuple[float, float, float],
    amax: tuple[float, float, float],
    bmin: tuple[float, float, float],
    bmax: tuple[float, float, float],
) -> float:
    gx = max(0.0, amin[0] - bmax[0], bmin[0] - amax[0])
    gy = max(0.0, amin[1] - bmax[1], bmin[1] - amax[1])
    gz = max(0.0, amin[2] - bmax[2], bmin[2] - amax[2])
    return gx * gx + gy * gy + gz * gz


def _seg_aabb_closest_np(p0: np.ndarray, p1: np.ndarray, h: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """Exact distance between segment [p0,p1] and centered AABB [-h, h]."""
    dq = p1 - p0
    t_enter, t_exit = 0.0, 1.0
    enters = True
    for axis in range(3):
        pv = float(dq[axis])
        qv = float(p0[axis])
        hv = float(h[axis])
        if abs(pv) <= 1e-12:
            if abs(qv) > hv:
                enters = False
                break
        else:
            t1 = (-hv - qv) / pv
            t2 = (hv - qv) / pv
            if t1 > t2:
                t1, t2 = t2, t1
            t_enter = max(t_enter, t1)
            t_exit = min(t_exit, t2)
            if t_enter > t_exit:
                enters = False
                break
    if enters and t_enter <= t_exit:
        pt = p0 + 0.5 * (t_enter + t_exit) * dq
        return (0.0, pt, pt)

    bps = [0.0, 1.0]
    for axis in range(3):
        if abs(float(dq[axis])) > 1e-12:
            for plane in (-float(h[axis]), float(h[axis])):
                tc = (plane - float(p0[axis])) / float(dq[axis])
                if 0.0 < tc < 1.0:
                    bps.append(tc)
    bps.sort()

    def _eval(tv: float) -> tuple[float, np.ndarray, np.ndarray]:
        qt = p0 + tv * dq
        cl = np.clip(qt, -h, h)
        return (float(np.linalg.norm(qt - cl)), qt, cl)

    best_d, best_q, best_c = _eval(0.0)
    for idx in range(len(bps) - 1):
        ta, tb = bps[idx], bps[idx + 1]
        for cand in (ta, tb):
            dc, qc, cc = _eval(cand)
            if dc < best_d:
                best_d, best_q, best_c = dc, qc, cc
        if tb - ta > 1e-9:
            qm = p0 + 0.5 * (ta + tb) * dq
            a_coef = 0.0
            b_half = 0.0
            for axis in range(3):
                if qm[axis] > h[axis]:
                    a_coef += float(dq[axis] * dq[axis])
                    b_half += float(dq[axis] * (p0[axis] - h[axis]))
                elif qm[axis] < -h[axis]:
                    a_coef += float(dq[axis] * dq[axis])
                    b_half += float(dq[axis] * (p0[axis] + h[axis]))
            if a_coef > 1e-14:
                t_star = max(ta, min(tb, -b_half / a_coef))
                ds, qs, cs = _eval(t_star)
                if ds < best_d:
                    best_d, best_q, best_c = ds, qs, cs
    return (best_d, best_q, best_c)


def _clip_tri_to_aabb_np(a: np.ndarray, b: np.ndarray, c: np.ndarray, h: np.ndarray) -> list[np.ndarray]:
    """Exact Sutherland-Hodgman clipping of triangle (a,b,c) against centered AABB [-h, h]."""
    eps = 1e-9
    poly: list[np.ndarray] = [a, b, c]
    for axis in range(3):
        hv = float(h[axis])
        for sign, bound in ((1.0, hv), (-1.0, hv)):
            if not poly:
                return []
            out: list[np.ndarray] = []
            prev = poly[-1]
            prev_d = bound - sign * float(prev[axis])
            for curr in poly:
                curr_d = bound - sign * float(curr[axis])
                if curr_d >= -eps:
                    if prev_d < -eps:
                        denom = prev_d - curr_d
                        if abs(denom) > 1e-16:
                            t = prev_d / denom
                            out.append(prev + t * (curr - prev))
                    out.append(curr)
                elif prev_d >= -eps:
                    denom = prev_d - curr_d
                    if abs(denom) > 1e-16:
                        t = prev_d / denom
                        out.append(prev + t * (curr - prev))
                prev = curr
                prev_d = curr_d
            poly = out
    return poly


def _tri_tri_intersect_np(
    a0: np.ndarray, a1: np.ndarray, a2: np.ndarray, b0: np.ndarray, b1: np.ndarray, b2: np.ndarray
) -> list[np.ndarray]:
    """Return intersection points between two 3D triangles via mutual edge-triangle piercings."""
    pts: list[np.ndarray] = []
    for p, q in ((a0, a1), (a1, a2), (a2, a0)):
        hit, _, hp, _, _ = _seg_tri_intersect_np(p, q, b0, b1, b2)
        if hit and hp is not None:
            pts.append(hp)
    for p, q in ((b0, b1), (b1, b2), (b2, b0)):
        hit, _, hp, _, _ = _seg_tri_intersect_np(p, q, a0, a1, a2)
        if hit and hp is not None:
            pts.append(hp)
    return pts


def _tri_tri_closest_np(
    a0: np.ndarray, a1: np.ndarray, a2: np.ndarray, b0: np.ndarray, b1: np.ndarray, b2: np.ndarray
) -> tuple[float, np.ndarray, np.ndarray]:
    """Exact minimum 3D distance and closest point pair between two 3D triangles."""
    hits = _tri_tri_intersect_np(a0, a1, a2, b0, b1, b2)
    if hits:
        c = sum(hits) / float(len(hits))
        return (0.0, c, c)

    best_d = float("inf")
    best_a = a0
    best_b = b0
    for p in (a0, a1, a2):
        d, q = _point_tri_closest_np(p, b0, b1, b2)
        if d < best_d:
            best_d, best_a, best_b = d, p, q
    for p in (b0, b1, b2):
        d, q = _point_tri_closest_np(p, a0, a1, a2)
        if d < best_d:
            best_d, best_a, best_b = d, q, p
    for ea0, ea1 in ((a0, a1), (a1, a2), (a2, a0)):
        for eb0, eb1 in ((b0, b1), (b1, b2), (b2, b0)):
            d, pa, pb = _seg_seg_closest_np(ea0, ea1, eb0, eb1)
            if d < best_d:
                best_d, best_a, best_b = d, pa, pb
    return (best_d, best_a, best_b)


class _MeshBvhProxy:
    """Deterministic median-split triangle AABB BVH with exact narrow-phase queries (no OCP)."""

    __slots__ = (
        "vertices",
        "faces",
        "tris",
        "tri_mins",
        "tri_maxs",
        "tri_normals",
        "nodes",
        "aabb_min",
        "aabb_max",
        "is_closed",
        "tri_count",
    )

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        verts = np.asarray(vertices, dtype=np.float64)
        f_arr = np.asarray(faces, dtype=np.int32)
        if verts.ndim != 2 or verts.shape[1] != 3 or f_arr.ndim != 2 or f_arr.shape[1] != 3 or len(f_arr) == 0:
            self.vertices = np.zeros((0, 3), dtype=np.float64)
            self.faces = np.zeros((0, 3), dtype=np.int32)
            self.tris = np.zeros((0, 3, 3), dtype=np.float64)
            self.tri_mins = np.zeros((0, 3), dtype=np.float64)
            self.tri_maxs = np.zeros((0, 3), dtype=np.float64)
            self.tri_normals = np.zeros((0, 3), dtype=np.float64)
            self.nodes: list[_BvhNode] = []
            self.aabb_min = (0.0, 0.0, 0.0)
            self.aabb_max = (0.0, 0.0, 0.0)
            self.is_closed = False
            self.tri_count = 0
            return

        # Filter degenerate triangles cleanly
        raw_tris = verts[f_arr]
        crosses = np.cross(raw_tris[:, 1] - raw_tris[:, 0], raw_tris[:, 2] - raw_tris[:, 0])
        norms = np.linalg.norm(crosses, axis=1)
        valid_mask = norms > 1e-13
        f_arr = f_arr[valid_mask]
        if len(f_arr) == 0:
            self.vertices = verts
            self.faces = np.zeros((0, 3), dtype=np.int32)
            self.tris = np.zeros((0, 3, 3), dtype=np.float64)
            self.tri_mins = np.zeros((0, 3), dtype=np.float64)
            self.tri_maxs = np.zeros((0, 3), dtype=np.float64)
            self.tri_normals = np.zeros((0, 3), dtype=np.float64)
            self.nodes = []
            vmin = verts.min(axis=0)
            vmax = verts.max(axis=0)
            self.aabb_min = (float(vmin[0]), float(vmin[1]), float(vmin[2]))
            self.aabb_max = (float(vmax[0]), float(vmax[1]), float(vmax[2]))
            self.is_closed = False
            self.tri_count = 0
            return

        raw_tris = raw_tris[valid_mask]
        raw_normals = crosses[valid_mask] / norms[valid_mask][:, None]

        # Deterministic median-split ordering of triangles
        tri_centroids = raw_tris.mean(axis=1)
        tri_mins = raw_tris.min(axis=1)
        tri_maxs = raw_tris.max(axis=1)
        order = np.arange(len(f_arr), dtype=np.int32)
        nodes: list[_BvhNode] = []

        def _build(start: int, count: int) -> int:
            sub_idx = order[start : start + count]
            bmin_arr = tri_mins[sub_idx].min(axis=0)
            bmax_arr = tri_maxs[sub_idx].max(axis=0)
            bmin = (float(bmin_arr[0]), float(bmin_arr[1]), float(bmin_arr[2]))
            bmax = (float(bmax_arr[0]), float(bmax_arr[1]), float(bmax_arr[2]))
            node_idx = len(nodes)
            nodes.append(_BvhNode(bmin=bmin, bmax=bmax))
            if count <= 8:
                nodes[node_idx].tri_start = start
                nodes[node_idx].tri_count = count
                return node_idx
            c_sub = tri_centroids[sub_idx]
            c_min = c_sub.min(axis=0)
            c_max = c_sub.max(axis=0)
            ext = c_max - c_min
            axis = int(np.argmax(ext))
            if float(ext[axis]) <= 1e-12:
                nodes[node_idx].tri_start = start
                nodes[node_idx].tri_count = count
                return node_idx
            local_sort = np.argsort(c_sub[:, axis], kind="mergesort")
            order[start : start + count] = sub_idx[local_sort]
            mid = count // 2
            left_idx = _build(start, mid)
            right_idx = _build(start + mid, count - mid)
            nodes[node_idx].left = left_idx
            nodes[node_idx].right = right_idx
            return node_idx

        _build(0, len(f_arr))

        self.vertices = verts
        self.faces = f_arr[order]
        self.tris = raw_tris[order]
        self.tri_mins = tri_mins[order]
        self.tri_maxs = tri_maxs[order]
        self.tri_normals = raw_normals[order]
        self.nodes = nodes
        self.tri_count = len(self.faces)
        self.aabb_min = nodes[0].bmin
        self.aabb_max = nodes[0].bmax

        # Detect closed solid mesh via 1e-6m welded edge topology (each edge shared by exactly 2 faces)
        if self.tri_count >= 4:
            q_pts = np.round(verts * 1e6).astype(np.int64)
            pt_map: dict[tuple[int, int, int], int] = {}
            remap = np.empty(len(verts), dtype=np.int32)
            nxt = 0
            for idx_v, row in enumerate(q_pts):
                key = (int(row[0]), int(row[1]), int(row[2]))
                wid = pt_map.get(key)
                if wid is None:
                    wid = nxt
                    pt_map[key] = wid
                    nxt += 1
                remap[idx_v] = wid
            edge_counts: dict[tuple[int, int], int] = {}
            wf = remap[self.faces]
            for f0, f1, f2 in wf:
                for u, v in ((int(f0), int(f1)), (int(f1), int(f2)), (int(f2), int(f0))):
                    ek = (u, v) if u < v else (v, u)
                    edge_counts[ek] = edge_counts.get(ek, 0) + 1
            self.is_closed = bool(edge_counts) and all(cnt == 2 for cnt in edge_counts.values())
        else:
            self.is_closed = False

    def query_aabb(
        self, qmin: tuple[float, float, float], qmax: tuple[float, float, float]
    ) -> list[int]:
        if not self.nodes:
            return []
        hits: list[int] = []
        stack = [0]
        qx0, qy0, qz0 = qmin
        qx1, qy1, qz1 = qmax
        nodes = self.nodes
        tmins = self.tri_mins
        tmaxs = self.tri_maxs
        while stack:
            n = nodes[stack.pop()]
            nb0, nb1 = n.bmin, n.bmax
            if nb1[0] < qx0 or nb0[0] > qx1 or nb1[1] < qy0 or nb0[1] > qy1 or nb1[2] < qz0 or nb0[2] > qz1:
                continue
            if n.tri_count > 0:
                end = n.tri_start + n.tri_count
                for ti in range(n.tri_start, end):
                    tm0 = tmins[ti]
                    tm1 = tmaxs[ti]
                    if tm1[0] >= qx0 and tm0[0] <= qx1 and tm1[1] >= qy0 and tm0[1] <= qy1 and tm1[2] >= qz0 and tm0[2] <= qz1:
                        hits.append(ti)
            else:
                if n.left >= 0:
                    stack.append(n.left)
                if n.right >= 0:
                    stack.append(n.right)
        return hits

    def ray_contains_point(self, pt: tuple[float, float, float]) -> bool:
        """Ray-cast parity inside/outside test (only True on closed solid skin meshes)."""
        if not self.is_closed or not self.nodes:
            return False
        px, py, pz = pt
        if (
            px < self.aabb_min[0] - 1e-6
            or px > self.aabb_max[0] + 1e-6
            or py < self.aabb_min[1] - 1e-6
            or py > self.aabb_max[1] + 1e-6
            or pz < self.aabb_min[2] - 1e-6
            or pz > self.aabb_max[2] + 1e-6
        ):
            return False

        p0 = np.array([px, py, pz], dtype=np.float64)
        span = max(
            1.0,
            self.aabb_max[0] - self.aabb_min[0],
            self.aabb_max[1] - self.aabb_min[1],
            self.aabb_max[2] - self.aabb_min[2],
        ) * 2.5
        rays = (
            np.array([0.917314, 0.341921, 0.203892], dtype=np.float64),
            np.array([-0.418273, 0.871942, 0.254491], dtype=np.float64),
            np.array([0.219481, -0.391824, 0.893472], dtype=np.float64),
        )

        def _cast(rdir: np.ndarray) -> tuple[int, bool]:
            p1 = p0 + rdir * span
            rmin = (min(float(p0[0]), float(p1[0])) - 1e-6, min(float(p0[1]), float(p1[1])) - 1e-6, min(float(p0[2]), float(p1[2])) - 1e-6)
            rmax = (max(float(p0[0]), float(p1[0])) + 1e-6, max(float(p0[1]), float(p1[1])) + 1e-6, max(float(p0[2]), float(p1[2])) + 1e-6)
            cands = self.query_aabb(rmin, rmax)
            cnt = 0
            ambiguous = False
            tris = self.tris
            for ti in cands:
                tri = tris[ti]
                hit, t_val, _, u, v = _seg_tri_intersect_np(p0, p1, tri[0], tri[1], tri[2])
                if hit and t_val > 1e-7:
                    cnt += 1
                    if u < 1e-4 or v < 1e-4 or (u + v) > 1.0 - 1e-4:
                        ambiguous = True
            return (cnt, ambiguous)

        c0, amb0 = _cast(rays[0])
        if not amb0:
            return (c0 % 2) == 1
        votes = [c0 % 2]
        for rdir in rays[1:]:
            ci, _ = _cast(rdir)
            votes.append(ci % 2)
        return sum(votes) >= 2

    def closest_to_point(self, pt: tuple[float, float, float]) -> tuple[float, np.ndarray]:
        """Branch-and-bound BVH exact closest triangle distance to point."""
        p = np.array(pt, dtype=np.float64)
        if not self.nodes:
            return (0.0, p)
        qmin = (float(p[0]), float(p[1]), float(p[2]))
        best_d2 = float("inf")
        best_q = p
        nodes = self.nodes
        tris = self.tris
        tmins = self.tri_mins
        tmaxs = self.tri_maxs
        stack: list[tuple[float, int]] = [(_aabb_aabb_dist_sq(nodes[0].bmin, nodes[0].bmax, qmin, qmin), 0)]
        while stack:
            d2_box, ni = stack.pop()
            if d2_box > best_d2:
                continue
            n = nodes[ni]
            if n.tri_count > 0:
                end = n.tri_start + n.tri_count
                for ti in range(n.tri_start, end):
                    tm0 = tmins[ti]
                    tm1 = tmaxs[ti]
                    if _aabb_aabb_dist_sq((float(tm0[0]), float(tm0[1]), float(tm0[2])), (float(tm1[0]), float(tm1[1]), float(tm1[2])), qmin, qmin) > best_d2:
                        continue
                    tri = tris[ti]
                    dt, qt = _point_tri_closest_np(p, tri[0], tri[1], tri[2])
                    if dt * dt < best_d2:
                        best_d2 = dt * dt
                        best_q = qt
            else:
                cands: list[tuple[float, int]] = []
                for ci in (n.left, n.right):
                    if ci >= 0:
                        cd2 = _aabb_aabb_dist_sq(nodes[ci].bmin, nodes[ci].bmax, qmin, qmin)
                        if cd2 <= best_d2:
                            cands.append((cd2, ci))
                cands.sort(key=lambda x: x[0], reverse=True)
                stack.extend(cands)
        return (math.sqrt(max(0.0, best_d2)), best_q)

    def min_dist_to_segment(
        self, p0: np.ndarray, p1: np.ndarray
    ) -> tuple[float, np.ndarray, np.ndarray]:
        """Branch-and-bound BVH exact minimum distance between segment [p0,p1] and mesh."""
        qmin = (min(float(p0[0]), float(p1[0])), min(float(p0[1]), float(p1[1])), min(float(p0[2]), float(p1[2])))
        qmax = (max(float(p0[0]), float(p1[0])), max(float(p0[1]), float(p1[1])), max(float(p0[2]), float(p1[2])))
        if not self.nodes:
            return (0.0, p0, p0)
        best_d = float("inf")
        best_s = p0
        best_t = p0
        nodes = self.nodes
        tris = self.tris
        tmins = self.tri_mins
        tmaxs = self.tri_maxs
        stack: list[tuple[float, int]] = [(_aabb_aabb_dist_sq(nodes[0].bmin, nodes[0].bmax, qmin, qmax), 0)]
        while stack:
            d2_box, ni = stack.pop()
            if d2_box > best_d * best_d + 1e-18:
                continue
            n = nodes[ni]
            if n.tri_count > 0:
                end = n.tri_start + n.tri_count
                for ti in range(n.tri_start, end):
                    tm0 = tmins[ti]
                    tm1 = tmaxs[ti]
                    if _aabb_aabb_dist_sq((float(tm0[0]), float(tm0[1]), float(tm0[2])), (float(tm1[0]), float(tm1[1]), float(tm1[2])), qmin, qmax) > best_d * best_d + 1e-18:
                        continue
                    tri = tris[ti]
                    ds, sp, tp = _seg_tri_closest_np(p0, p1, tri[0], tri[1], tri[2])
                    if ds < best_d:
                        best_d, best_s, best_t = ds, sp, tp
            else:
                cands: list[tuple[float, int]] = []
                for ci in (n.left, n.right):
                    if ci >= 0:
                        cd2 = _aabb_aabb_dist_sq(nodes[ci].bmin, nodes[ci].bmax, qmin, qmax)
                        if cd2 <= best_d * best_d + 1e-18:
                            cands.append((cd2, ci))
                cands.sort(key=lambda x: x[0], reverse=True)
                stack.extend(cands)
        return (best_d, best_s, best_t)


@dataclass(slots=True)
class _SpatialProxy:
    comp_id: str
    name: str
    category: str
    discipline: str
    role: str
    federated: bool
    shape: str  # "obb", "segment", or "mesh_bvh"
    aabb_min: tuple[float, float, float]
    aabb_max: tuple[float, float, float]
    # OBB fields
    center: tuple[float, float, float]
    half_extents: tuple[float, float, float]
    axes: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
    # Segment fields
    seg_start: tuple[float, float, float]
    seg_end: tuple[float, float, float]
    radius_m: float
    volume_m3: float
    analytical_nodes: tuple[int | str | None, int | str | None] = (None, None)
    mesh_bvh: _MeshBvhProxy | None = None


def _build_spatial_proxy(comp: dict[str, Any], index: int) -> _SpatialProxy | None:
    if comp.get("visible") is False:
        return None

    comp_id = str(comp.get("id") or comp.get("name") or f"comp-{index}")
    name = str(comp.get("name") or comp_id)
    category = str(comp.get("category") or comp.get("layer") or "misc")
    meta = _extract_meta(comp)
    federated = bool(meta.get("federated") or comp.get("federated"))
    discipline = classify_bim_discipline(comp)
    role = _structural_role(comp)
    univ_geom = ((comp.get("universal") or {}).get("geometry") or {}) if isinstance(comp.get("universal"), dict) else {}
    an_nodes = (
        meta.get("analytical_node_i") if meta.get("analytical_node_i") is not None else univ_geom.get("analytical_node_i"),
        meta.get("analytical_node_j") if meta.get("analytical_node_j") is not None else univ_geom.get("analytical_node_j"),
    )

    transform = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    pos_raw = transform.get("position") if isinstance(transform.get("position"), (list, tuple)) else comp.get("center")
    pos = (
        float(pos_raw[0]) if isinstance(pos_raw, (list, tuple)) and len(pos_raw) >= 3 else 0.0,
        float(pos_raw[1]) if isinstance(pos_raw, (list, tuple)) and len(pos_raw) >= 3 else 0.0,
        float(pos_raw[2]) if isinstance(pos_raw, (list, tuple)) and len(pos_raw) >= 3 else 0.0,
    )
    rot_raw = transform.get("rotation_deg") if isinstance(transform.get("rotation_deg"), (list, tuple)) else comp.get("rotation_deg")
    if isinstance(rot_raw, (list, tuple)) and len(rot_raw) >= 3:
        rot_deg = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]))
    else:
        rot_deg = (0.0, 0.0, float(comp.get("rotation_z_deg") or 0.0))

    scale_raw = transform.get("scale")
    scale = (
        max(0.01, abs(float(scale_raw[0]))) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
        max(0.01, abs(float(scale_raw[1]))) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
        max(0.01, abs(float(scale_raw[2]))) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
    )

    geom = comp.get("geometry") if isinstance(comp.get("geometry"), dict) else {}
    kind = str(geom.get("kind") or comp.get("kind") or "box").lower()

    # Batched rebar segments -> tight AABB envelope
    segs = meta.get("batched_segments")
    if isinstance(segs, list) and segs:
        xs: list[float] = []
        ys: list[float] = []
        zs: list[float] = []
        max_r = 0.012
        for seg in segs:
            s = seg.get("start")
            e = seg.get("end")
            r = float(seg.get("radius_m") or 0.01)
            max_r = max(max_r, r)
            if isinstance(s, (list, tuple)) and len(s) >= 3:
                xs.append(float(s[0]) + pos[0])
                ys.append(float(s[1]) + pos[1])
                zs.append(float(s[2]) + pos[2])
            if isinstance(e, (list, tuple)) and len(e) >= 3:
                xs.append(float(e[0]) + pos[0])
                ys.append(float(e[1]) + pos[1])
                zs.append(float(e[2]) + pos[2])
        if xs:
            bmin = (min(xs) - max_r, min(ys) - max_r, min(zs) - max_r)
            bmax = (max(xs) + max_r, max(ys) + max_r, max(zs) + max_r)
            c = (0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1]), 0.5 * (bmin[2] + bmax[2]))
            h = (
                max(0.01, 0.5 * (bmax[0] - bmin[0])),
                max(0.01, 0.5 * (bmax[1] - bmin[1])),
                max(0.01, 0.5 * (bmax[2] - bmin[2])),
            )
            return _SpatialProxy(
                comp_id=comp_id,
                name=name,
                category=category,
                discipline=discipline,
                role=role,
                federated=federated,
                shape="obb",
                aabb_min=bmin,
                aabb_max=bmax,
                center=c,
                half_extents=h,
                axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
                seg_start=c,
                seg_end=c,
                radius_m=max_r,
                volume_m3=8.0 * h[0] * h[1] * h[2],
            )

    # Cylinder / Tube / Pipe / Cable segment
    s_raw = geom.get("start") if isinstance(geom.get("start"), (list, tuple)) else comp.get("start")
    e_raw = geom.get("end") if isinstance(geom.get("end"), (list, tuple)) else comp.get("end")
    has_freeform_recipe = isinstance(univ_geom.get("freeform_recipe"), dict)
    if (
        not has_freeform_recipe
        and kind in ("cylinder", "tube", "pipe", "cable")
        and isinstance(s_raw, (list, tuple))
        and isinstance(e_raw, (list, tuple))
        and len(s_raw) >= 3
        and len(e_raw) >= 3
    ):
        r_val = float(geom.get("radius_m") or comp.get("radius_m") or 0.15) * max(scale[0], scale[1])
        r_val = max(0.005, r_val)
        p0 = (float(s_raw[0]) + pos[0], float(s_raw[1]) + pos[1], float(s_raw[2]) + pos[2])
        p1 = (float(e_raw[0]) + pos[0], float(e_raw[1]) + pos[1], float(e_raw[2]) + pos[2])
        bmin = (min(p0[0], p1[0]) - r_val, min(p0[1], p1[1]) - r_val, min(p0[2], p1[2]) - r_val)
        bmax = (max(p0[0], p1[0]) + r_val, max(p0[1], p1[1]) + r_val, max(p0[2], p1[2]) + r_val)
        c = (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]), 0.5 * (p0[2] + p1[2]))
        seg_len = max(0.01, _norm(_sub(p1, p0)))
        horiz = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if r_val > 0.65 * seg_len and horiz <= 0.05 * max(seg_len, 1.0):
            # Vertical flat disc (e.g., helipad pad or stepped dome ring): tight cylindrical-envelope OBB
            # avoids oversized spherical capsule caps projecting downward through multiple floors below.
            z_lo = min(p0[2], p1[2])
            z_hi = max(p0[2], p1[2])
            hz_disc = max(0.005, 0.5 * (z_hi - z_lo))
            return _SpatialProxy(
                comp_id=comp_id,
                name=name,
                category=category,
                discipline=discipline,
                role=role,
                federated=federated,
                shape="obb",
                aabb_min=(c[0] - r_val, c[1] - r_val, z_lo),
                aabb_max=(c[0] + r_val, c[1] + r_val, z_hi),
                center=c,
                half_extents=(r_val, r_val, hz_disc),
                axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
                seg_start=p0,
                seg_end=p1,
                radius_m=r_val,
                volume_m3=math.pi * r_val * r_val * seg_len,
                analytical_nodes=an_nodes,
            )
        h = (0.5 * (bmax[0] - bmin[0]), 0.5 * (bmax[1] - bmin[1]), 0.5 * (bmax[2] - bmin[2]))
        return _SpatialProxy(
            comp_id=comp_id,
            name=name,
            category=category,
            discipline=discipline,
            role=role,
            federated=federated,
            shape="segment",
            aabb_min=bmin,
            aabb_max=bmax,
            center=c,
            half_extents=h,
            axes=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            seg_start=p0,
            seg_end=p1,
            radius_m=r_val,
            volume_m3=math.pi * r_val * r_val * seg_len,
            analytical_nodes=an_nodes,
        )

    # Freeform / Curved Shell / Native Mesh -> exact triangle BVH proxy (pure NumPy / cad_geometry_engine; never imports OCP)
    eff_profile = str(univ_geom.get("profile") or "").strip().lower()
    if univ_geom:
        try:
            from app.domain.universal_component import resolve_effective_profile

            eff_profile = resolve_effective_profile(
                str(univ_geom.get("profile") or ""),
                catalog_id=univ_geom.get("catalog_id") or comp.get("catalog_id"),
                variant_id=univ_geom.get("variant_id") or univ_geom.get("part_id") or comp.get("variant_id") or comp.get("part_id"),
            )
        except Exception:
            pass

    native_mesh = comp.get("_native_mesh")
    shell_grid = univ_geom.get("shell_grid") or geom.get("shell_grid") or comp.get("shell_grid")
    has_native_mesh = (
        isinstance(native_mesh, dict)
        and isinstance(native_mesh.get("positions"), (list, tuple))
        and isinstance(native_mesh.get("triangles"), (list, tuple))
        and len(native_mesh["positions"]) >= 9
        and len(native_mesh["triangles"]) >= 3
    )
    has_cad_mesh = (
        kind == "cad_mesh"
        and isinstance(geom.get("vertices"), (list, tuple))
        and isinstance(geom.get("faces"), (list, tuple))
        and len(geom["vertices"]) >= 3
        and len(geom["faces"]) >= 1
    )
    has_shell_grid = isinstance(shell_grid, list) and len(shell_grid) >= 2
    is_freeform_profile = eff_profile in (
        "freeform_loft",
        "freeform_revolve",
        "freeform_sweep",
        "freeform_shell",
        "freeform_boolean",
        "hypar_shell",
        "dome_shell",
        "tensile_membrane",
    )

    if has_native_mesh or has_cad_mesh or has_freeform_recipe or has_shell_grid or is_freeform_profile:
        local_verts: np.ndarray | None = None
        local_faces: np.ndarray | None = None
        est_vol_m3 = 0.0
        if has_native_mesh:
            local_verts = np.asarray(native_mesh["positions"], dtype=np.float64).reshape(-1, 3)
            local_faces = np.asarray(native_mesh["triangles"], dtype=np.int32).reshape(-1, 3)
        elif has_cad_mesh:
            local_verts = np.asarray(geom["vertices"], dtype=np.float64).reshape(-1, 3)
            local_faces = np.asarray(geom["faces"], dtype=np.int32).reshape(-1, 3)
        else:
            try:
                from app.services.design.cad_geometry_engine import build_cad_universal_mesh

                tm = build_cad_universal_mesh(comp, strict=False)
                if tm is not None and len(tm.vertices) >= 3 and len(tm.faces) >= 1:
                    local_verts = np.asarray(tm.vertices, dtype=np.float64)
                    local_faces = np.asarray(tm.faces, dtype=np.int32)
                    try:
                        est_vol_m3 = abs(float(tm.volume))
                    except Exception:
                        est_vol_m3 = 0.0
            except Exception:
                local_verts = None
                local_faces = None

        if local_verts is not None and local_faces is not None and len(local_verts) >= 3 and len(local_faces) >= 1:
            use_rxyz = bool(meta.get("assistant_supervised_primitive")) or str(transform.get("rotation_order") or "").lower() == "rxyz"
            axes = _rot_matrix_rxyz(rot_deg[0], rot_deg[1], rot_deg[2]) if use_rxyz else _rot_matrix_xyz(rot_deg[0], rot_deg[1], rot_deg[2])
            s_raw = (
                float(scale_raw[0]) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
                float(scale_raw[1]) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
                float(scale_raw[2]) if isinstance(scale_raw, (list, tuple)) and len(scale_raw) >= 3 else 1.0,
            )
            r_cols = np.array(axes, dtype=np.float64)  # rows = u0, u1, u2; v @ r_cols gives R @ v
            scaled_v = local_verts * np.array(s_raw, dtype=np.float64)
            world_verts = scaled_v @ r_cols + np.array(pos, dtype=np.float64)
            bvh_proxy = _MeshBvhProxy(world_verts, local_faces)
            if bvh_proxy.tri_count > 0:
                bmin = bvh_proxy.aabb_min
                bmax = bvh_proxy.aabb_max
                c_box = (0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1]), 0.5 * (bmin[2] + bmax[2]))
                h_box = (
                    max(0.01, 0.5 * (bmax[0] - bmin[0])),
                    max(0.01, 0.5 * (bmax[1] - bmin[1])),
                    max(0.01, 0.5 * (bmax[2] - bmin[2])),
                )
                if est_vol_m3 <= 0.0:
                    qty = comp.get("quantities") if isinstance(comp.get("quantities"), dict) else {}
                    est_vol_m3 = max(0.001, float(qty.get("volume_m3") or 0.0))
                    if est_vol_m3 <= 0.001:
                        est_vol_m3 = 8.0 * h_box[0] * h_box[1] * h_box[2]
                else:
                    est_vol_m3 *= abs(s_raw[0] * s_raw[1] * s_raw[2])
                if h_box[0] >= h_box[1] and h_box[0] >= h_box[2]:
                    end_off = (h_box[0], 0.0, 0.0)
                elif h_box[1] >= h_box[0] and h_box[1] >= h_box[2]:
                    end_off = (0.0, h_box[1], 0.0)
                else:
                    end_off = (0.0, 0.0, h_box[2])
                return _SpatialProxy(
                    comp_id=comp_id,
                    name=name,
                    category=category,
                    discipline=discipline,
                    role=role,
                    federated=federated,
                    shape="mesh_bvh",
                    aabb_min=bmin,
                    aabb_max=bmax,
                    center=c_box,
                    half_extents=h_box,
                    axes=axes,
                    seg_start=_sub(c_box, end_off),
                    seg_end=_add(c_box, end_off),
                    radius_m=min(h_box),
                    volume_m3=est_vol_m3,
                    analytical_nodes=an_nodes,
                    mesh_bvh=bvh_proxy,
                )

    # Box or Extrusion -> Oriented Bounding Box (OBB)
    size_raw = geom.get("size") if isinstance(geom.get("size"), (list, tuple)) else comp.get("size")
    fp = geom.get("footprint_xy") if isinstance(geom.get("footprint_xy"), list) else comp.get("footprint_xy")
    if isinstance(size_raw, (list, tuple)) and len(size_raw) >= 3:
        sx = max(0.01, abs(float(size_raw[0])) * scale[0])
        sy = max(0.01, abs(float(size_raw[1])) * scale[1])
        sz = max(0.01, abs(float(size_raw[2])) * scale[2])
    elif isinstance(fp, list) and len(fp) >= 3:
        fxs = [float(pt[0]) for pt in fp if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        fys = [float(pt[1]) for pt in fp if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        if not fxs:
            return None
        sx = max(0.02, (max(fxs) - min(fxs)) * scale[0])
        sy = max(0.02, (max(fys) - min(fys)) * scale[1])
        sz = max(0.02, float(geom.get("height_m") or comp.get("height_m") or 1.0) * scale[2])
        if pos == (0.0, 0.0, 0.0) and "center" not in comp and "transform" not in comp:
            z_base = float(comp.get("z_base") or 0.0)
            pos = (0.5 * (min(fxs) + max(fxs)), 0.5 * (min(fys) + max(fys)), z_base + 0.5 * sz)
    else:
        return None

    hx, hy, hz = 0.5 * sx, 0.5 * sy, 0.5 * sz
    axes = _rot_matrix_xyz(rot_deg[0], rot_deg[1], rot_deg[2])
    u0, u1, u2 = axes
    wx = abs(u0[0]) * hx + abs(u1[0]) * hy + abs(u2[0]) * hz
    wy = abs(u0[1]) * hx + abs(u1[1]) * hy + abs(u2[1]) * hz
    wz = abs(u0[2]) * hx + abs(u1[2]) * hy + abs(u2[2]) * hz
    bmin = (pos[0] - wx, pos[1] - wy, pos[2] - wz)
    bmax = (pos[0] + wx, pos[1] + wy, pos[2] + wz)

    # Compute major-axis endpoints for structural joint endpoint proximity checks
    if hx >= hy and hx >= hz:
        end_offset = _scale_v(u0, hx)
    elif hy >= hx and hy >= hz:
        end_offset = _scale_v(u1, hy)
    else:
        end_offset = _scale_v(u2, hz)

    return _SpatialProxy(
        comp_id=comp_id,
        name=name,
        category=category,
        discipline=discipline,
        role=role,
        federated=federated,
        shape="obb",
        aabb_min=bmin,
        aabb_max=bmax,
        center=pos,
        half_extents=(hx, hy, hz),
        axes=axes,
        seg_start=_sub(pos, end_offset),
        seg_end=_add(pos, end_offset),
        radius_m=min(hx, hy, hz),
        volume_m3=sx * sy * sz,
        analytical_nodes=an_nodes,
    )


def component_world_aabb(comp: dict[str, Any]) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """Compute world-space (min_xyz, max_xyz) bounding box for any 3D component."""
    proxy = _build_spatial_proxy(comp, 0)
    if proxy is None:
        return None
    return (proxy.aabb_min, proxy.aabb_max)


def _segment_segment_closest(
    p1: tuple[float, float, float],
    q1: tuple[float, float, float],
    p2: tuple[float, float, float],
    q2: tuple[float, float, float],
) -> tuple[float, tuple[float, float, float]]:
    """Exact minimum 3D distance and midpoint between segment [p1, q1] and segment [p2, q2]."""
    d1 = _sub(q1, p1)
    d2 = _sub(q2, p2)
    r = _sub(p1, p2)
    a = _dot(d1, d1)
    e = _dot(d2, d2)
    f = _dot(d2, r)

    if a <= 1e-10 and e <= 1e-10:
        mid = _scale_v(_add(p1, p2), 0.5)
        return (_norm(_sub(p1, p2)), mid)
    if a <= 1e-10:
        s = 0.0
        t = max(0.0, min(1.0, f / e))
    else:
        c = _dot(d1, r)
        if e <= 1e-10:
            t = 0.0
            s = max(0.0, min(1.0, -c / a))
        else:
            b = _dot(d1, d2)
            denom = a * e - b * b
            if abs(denom) > 1e-10:
                s = max(0.0, min(1.0, (b * f - c * e) / denom))
            else:
                s = 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t = 0.0
                s = max(0.0, min(1.0, -c / a))
            elif t > 1.0:
                t = 1.0
                s = max(0.0, min(1.0, (b - c) / a))

    c1 = _add(p1, _scale_v(d1, s))
    c2 = _add(p2, _scale_v(d2, t))
    return (_norm(_sub(c1, c2)), _scale_v(_add(c1, c2), 0.5))


def _segment_obb_metrics(seg: _SpatialProxy, box: _SpatialProxy) -> tuple[float, tuple[float, float, float]]:
    """Exact signed penetration_m (>0 overlap, <0 gap) and world centroid between a cylinder segment and an OBB."""
    u0, u1, u2 = box.axes
    hx, hy, hz = box.half_extents

    def to_local(p: tuple[float, float, float]) -> tuple[float, float, float]:
        d = _sub(p, box.center)
        return (_dot(d, u0), _dot(d, u1), _dot(d, u2))

    def to_world(q: tuple[float, float, float]) -> tuple[float, float, float]:
        return (
            box.center[0] + u0[0] * q[0] + u1[0] * q[1] + u2[0] * q[2],
            box.center[1] + u0[1] * q[0] + u1[1] * q[1] + u2[1] * q[2],
            box.center[2] + u0[2] * q[0] + u1[2] * q[1] + u2[2] * q[2],
        )

    q0 = to_local(seg.seg_start)
    q1 = to_local(seg.seg_end)
    dq = _sub(q1, q0)
    bounds = (hx, hy, hz)

    # 1. Liang-Barsky clip of segment centerline against [-H, +H]
    t_enter, t_exit = 0.0, 1.0
    enters_box = True
    for axis in range(3):
        p_val = dq[axis]
        q_val = q0[axis]
        h_val = bounds[axis]
        if abs(p_val) <= 1e-10:
            if abs(q_val) > h_val:
                enters_box = False
                break
        else:
            t1 = (-h_val - q_val) / p_val
            t2 = (h_val - q_val) / p_val
            if t1 > t2:
                t1, t2 = t2, t1
            t_enter = max(t_enter, t1)
            t_exit = min(t_exit, t2)
            if t_enter > t_exit:
                enters_box = False
                break

    if enters_box and t_enter <= t_exit:
        t_mid = 0.5 * (t_enter + t_exit)
        q_mid = _add(q0, _scale_v(dq, t_mid))
        # Minimum distance from centerline interior midpoint to an exit face orthogonal/transverse to the pipe
        seg_len = _norm(dq)
        dir_local = _scale_v(dq, 1.0 / seg_len) if seg_len > 1e-8 else (0.0, 0.0, 1.0)
        face_clearances: list[float] = []
        for axis in range(3):
            # Weight orthogonal translation directions; pure axial slide out of a long pipe doesn't separate an infinite/long run
            sin_theta = math.sqrt(max(0.0, 1.0 - dir_local[axis] * dir_local[axis]))
            dist_to_face = max(0.0, bounds[axis] - abs(q_mid[axis]))
            if sin_theta > 0.25:
                face_clearances.append(dist_to_face)
        if not face_clearances:
            face_clearances = [max(0.0, bounds[a] - abs(q_mid[a])) for a in range(3)]
        penetration_m = min(face_clearances) + seg.radius_m
        return (penetration_m, to_world(q_mid))

    # 2. Centerline stays outside [-H, +H]: exact piecewise-quadratic minimization across slab plane crossings
    breakpoints: list[float] = [0.0, 1.0]
    for axis in range(3):
        if abs(dq[axis]) > 1e-10:
            for plane in (-bounds[axis], bounds[axis]):
                t_cross = (plane - q0[axis]) / dq[axis]
                if 0.0 < t_cross < 1.0:
                    breakpoints.append(t_cross)
    breakpoints.sort()

    def dist_sq_and_closest(t_val: float) -> tuple[float, tuple[float, float, float], tuple[float, float, float]]:
        qt = _add(q0, _scale_v(dq, t_val))
        clamped = (
            max(-hx, min(hx, qt[0])),
            max(-hy, min(hy, qt[1])),
            max(-hz, min(hz, qt[2])),
        )
        diff = _sub(qt, clamped)
        return (_dot(diff, diff), qt, clamped)

    best_d2, best_qt, best_box_pt = dist_sq_and_closest(0.0)
    for i in range(len(breakpoints) - 1):
        ta, tb = breakpoints[i], breakpoints[i + 1]
        for cand in (ta, tb):
            d2, qt, bp = dist_sq_and_closest(cand)
            if d2 < best_d2:
                best_d2, best_qt, best_box_pt = d2, qt, bp
        if tb - ta > 1e-9:
            tm = 0.5 * (ta + tb)
            qm = _add(q0, _scale_v(dq, tm))
            # Quadratic a*t^2 + 2*b_half*t + c on [ta, tb]
            a_coef = 0.0
            b_half = 0.0
            for axis in range(3):
                if qm[axis] > bounds[axis]:
                    a_coef += dq[axis] * dq[axis]
                    b_half += dq[axis] * (q0[axis] - bounds[axis])
                elif qm[axis] < -bounds[axis]:
                    a_coef += dq[axis] * dq[axis]
                    b_half += dq[axis] * (q0[axis] + bounds[axis])
            if a_coef > 1e-12:
                t_star = max(ta, min(tb, -b_half / a_coef))
                d2, qt, bp = dist_sq_and_closest(t_star)
                if d2 < best_d2:
                    best_d2, best_qt, best_box_pt = d2, qt, bp

    centerline_dist = math.sqrt(max(0.0, best_d2))
    penetration_m = seg.radius_m - centerline_dist
    mid_local = _scale_v(_add(best_qt, best_box_pt), 0.5)
    return (penetration_m, to_world(mid_local))


def _obb_obb_metrics(a: _SpatialProxy, b: _SpatialProxy) -> tuple[float, tuple[float, float, float]]:
    """Separating Axis Theorem (SAT) for 3D OBB vs OBB. Returns (signed_penetration_m, world_centroid)."""
    t_vec = _sub(b.center, a.center)
    ua = a.axes
    ub = b.axes
    ha = a.half_extents
    hb = b.half_extents

    candidate_axes: list[tuple[float, float, float]] = [ua[0], ua[1], ua[2], ub[0], ub[1], ub[2]]
    for i in range(3):
        for j in range(3):
            cr = _cross(ua[i], ub[j])
            cn = _norm(cr)
            if cn > 1e-6:
                candidate_axes.append(_scale_v(cr, 1.0 / cn))

    min_overlap = float("inf")
    max_sep_gap = -float("inf")
    separated = False

    for axis in candidate_axes:
        ra = ha[0] * abs(_dot(ua[0], axis)) + ha[1] * abs(_dot(ua[1], axis)) + ha[2] * abs(_dot(ua[2], axis))
        rb = hb[0] * abs(_dot(ub[0], axis)) + hb[1] * abs(_dot(ub[1], axis)) + hb[2] * abs(_dot(ub[2], axis))
        dist = abs(_dot(t_vec, axis))
        gap = dist - (ra + rb)
        if gap > 0.0:
            separated = True
            if gap > max_sep_gap:
                max_sep_gap = gap
        elif not separated:
            overlap = -gap
            if overlap < min_overlap:
                min_overlap = overlap

    # Compute intersection centroid in A's local frame so rotated beams get exact overlap centers
    rel = _sub(b.center, a.center)
    b_in_a = (_dot(rel, ua[0]), _dot(rel, ua[1]), _dot(rel, ua[2]))
    # Extent of B projected onto A's local axes
    eb_in_a = (
        hb[0] * abs(_dot(ub[0], ua[0])) + hb[1] * abs(_dot(ub[1], ua[0])) + hb[2] * abs(_dot(ub[2], ua[0])),
        hb[0] * abs(_dot(ub[0], ua[1])) + hb[1] * abs(_dot(ub[1], ua[1])) + hb[2] * abs(_dot(ub[2], ua[1])),
        hb[0] * abs(_dot(ub[0], ua[2])) + hb[1] * abs(_dot(ub[1], ua[2])) + hb[2] * abs(_dot(ub[2], ua[2])),
    )
    mid_local: list[float] = []
    for k in range(3):
        lo = max(-ha[k], b_in_a[k] - eb_in_a[k])
        hi = min(ha[k], b_in_a[k] + eb_in_a[k])
        if lo <= hi:
            mid_local.append(0.5 * (lo + hi))
        else:
            # Separated on this axis: midpoint of the gap between the two closest faces
            if b_in_a[k] - eb_in_a[k] > ha[k]:
                mid_local.append(0.5 * (ha[k] + (b_in_a[k] - eb_in_a[k])))
            else:
                mid_local.append(0.5 * (-ha[k] + (b_in_a[k] + eb_in_a[k])))

    centroid = (
        a.center[0] + ua[0][0] * mid_local[0] + ua[1][0] * mid_local[1] + ua[2][0] * mid_local[2],
        a.center[1] + ua[0][1] * mid_local[0] + ua[1][1] * mid_local[1] + ua[2][1] * mid_local[2],
        a.center[2] + ua[0][2] * mid_local[0] + ua[1][2] * mid_local[1] + ua[2][2] * mid_local[2],
    )

    if separated:
        return (-max_sep_gap, centroid)
    return (min_overlap, centroid)


def _segment_mesh_bvh_metrics(
    seg: _SpatialProxy, mesh_p: _SpatialProxy
) -> tuple[float, tuple[float, float, float]]:
    """Exact Segment-vs-TriangleMesh BVH signed penetration (m) and world centroid."""
    bvh = mesh_p.mesh_bvh
    if bvh is None or bvh.tri_count == 0:
        return _segment_obb_metrics(seg, mesh_p)

    p0 = np.array(seg.seg_start, dtype=np.float64)
    p1 = np.array(seg.seg_end, dtype=np.float64)
    r = float(seg.radius_m)

    qmin = (
        min(float(p0[0]), float(p1[0])) - r - 1e-4,
        min(float(p0[1]), float(p1[1])) - r - 1e-4,
        min(float(p0[2]), float(p1[2])) - r - 1e-4,
    )
    qmax = (
        max(float(p0[0]), float(p1[0])) + r + 1e-4,
        max(float(p0[1]), float(p1[1])) + r + 1e-4,
        max(float(p0[2]), float(p1[2])) + r + 1e-4,
    )
    cands = bvh.query_aabb(qmin, qmax)

    # 1. Check exact centerline-triangle intersections
    hits: list[tuple[float, np.ndarray]] = []
    tris = bvh.tris
    for ti in cands:
        tri = tris[ti]
        ok, t_val, hp, _, _ = _seg_tri_intersect_np(p0, p1, tri[0], tri[1], tri[2])
        if ok and hp is not None:
            hits.append((t_val, hp))

    if hits:
        hits.sort(key=lambda x: x[0])
        p0_in = bvh.ray_contains_point(seg.seg_start)
        p1_in = bvh.ray_contains_point(seg.seg_end)
        if p0_in and p1_in:
            q_mid = 0.5 * (p0 + p1)
            d_surf, _ = bvh.closest_to_point((float(q_mid[0]), float(q_mid[1]), float(q_mid[2])))
            return (d_surf + r, (float(q_mid[0]), float(q_mid[1]), float(q_mid[2])))
        if p0_in or p1_in:
            p_in = p1 if p1_in else p0
            hit_ref = hits[-1][1] if p1_in else hits[0][1]
            d_surf, _ = bvh.closest_to_point((float(p_in[0]), float(p_in[1]), float(p_in[2])))
            # Tip intrusion depth is bounded cleanly by distance to entry face vs nearest shell face
            d_entry = float(np.linalg.norm(p_in - hit_ref))
            depth = min(d_entry, d_surf) if d_surf > 1e-6 else d_entry
            cen = 0.5 * (hit_ref + p_in)
            return (max(depth, 0.0), (float(cen[0]), float(cen[1]), float(cen[2])))
        if len(hits) >= 2:
            # Through-penetration across shell skins: evaluate interior midpoint between consecutive hits
            best_pen = 0.0
            best_cen = hits[0][1]
            for hi in range(len(hits) - 1):
                q_mid = 0.5 * (hits[hi][1] + hits[hi + 1][1])
                if not bvh.is_closed or bvh.ray_contains_point((float(q_mid[0]), float(q_mid[1]), float(q_mid[2]))):
                    d_surf, _ = bvh.closest_to_point((float(q_mid[0]), float(q_mid[1]), float(q_mid[2])))
                    pen = d_surf + r
                    if pen > best_pen:
                        best_pen = pen
                        best_cen = q_mid
            if best_pen > 0.0:
                return (best_pen, (float(best_cen[0]), float(best_cen[1]), float(best_cen[2])))
        # Single hit on open mesh (or tangent entry/exit pair)
        hp = hits[0][1]
        d0 = float(np.linalg.norm(p0 - hp))
        d1 = float(np.linalg.norm(p1 - hp))
        return (min(d0, d1) + r, (float(hp[0]), float(hp[1]), float(hp[2])))

    # 2. Check if entire segment sits strictly inside a closed solid wall
    q_mid = 0.5 * (p0 + p1)
    if bvh.ray_contains_point((float(q_mid[0]), float(q_mid[1]), float(q_mid[2]))):
        d_surf, _ = bvh.closest_to_point((float(q_mid[0]), float(q_mid[1]), float(q_mid[2])))
        return (d_surf + r, (float(q_mid[0]), float(q_mid[1]), float(q_mid[2])))

    # 3. Disjoint centerline -> exact minimum distance to BVH triangles (supports large gaps for Gate 2)
    min_d, seg_pt, tri_pt = bvh.min_dist_to_segment(p0, p1)
    mid = 0.5 * (seg_pt + tri_pt)
    return (r - min_d, (float(mid[0]), float(mid[1]), float(mid[2])))


def _obb_mesh_bvh_metrics(
    obb: _SpatialProxy, mesh_p: _SpatialProxy
) -> tuple[float, tuple[float, float, float]]:
    """Exact OBB-vs-TriangleMesh BVH signed penetration (m) and world centroid."""
    bvh = mesh_p.mesh_bvh
    if bvh is None or bvh.tri_count == 0:
        return _obb_obb_metrics(obb, mesh_p)

    c_obb = np.array(obb.center, dtype=np.float64)
    h_np = np.array(obb.half_extents, dtype=np.float64)
    axes_mat = np.array(obb.axes, dtype=np.float64)  # rows = u0, u1, u2

    # Broad-phase world AABB query over OBB's world AABB
    cands = bvh.query_aabb(obb.aabb_min, obb.aabb_max)
    tris = bvh.tris

    clipped_pts: list[np.ndarray] = []
    for ti in cands:
        tri = tris[ti]
        # Transform triangle to OBB local space [-hx,hx] x [-hy,hy] x [-hz,hz]
        tl = (tri - c_obb) @ axes_mat.T
        if np.any(tl.max(axis=0) < -h_np - 1e-9) or np.any(tl.min(axis=0) > h_np + 1e-9):
            continue
        poly = _clip_tri_to_aabb_np(tl[0], tl[1], tl[2], h_np)
        if poly:
            clipped_pts.extend(poly)

    if clipped_pts:
        pts_arr = np.vstack(clipped_pts)
        u_min = pts_arr.min(axis=0)
        u_max = pts_arr.max(axis=0)
        # Signed minimum translation out of box along +/- local axes
        sep_candidates = []
        for k in range(3):
            sep_candidates.append(max(0.0, float(h_np[k] - u_min[k])))
            sep_candidates.append(max(0.0, float(h_np[k] + u_max[k])))
        pen_m = min(sep_candidates)
        cen_local = pts_arr.mean(axis=0)
        cen_world = c_obb + cen_local @ axes_mat
        return (pen_m, (float(cen_world[0]), float(cen_world[1]), float(cen_world[2])))

    # No triangle intersects OBB: check if OBB is buried strictly inside closed solid mesh
    if bvh.ray_contains_point(obb.center):
        d_surf, _ = bvh.closest_to_point(obb.center)
        return (d_surf + min(obb.half_extents), obb.center)

    # Disjoint -> BVH branch-and-bound minimum distance from OBB [-h, h] to mesh triangles
    h_tuple = (-float(h_np[0]), -float(h_np[1]), -float(h_np[2]))
    h_pos = (float(h_np[0]), float(h_np[1]), float(h_np[2]))

    # 12 local AABB edges
    hx, hy, hz = h_pos
    c_verts = (
        np.array([-hx, -hy, -hz]),
        np.array([hx, -hy, -hz]),
        np.array([hx, hy, -hz]),
        np.array([-hx, hy, -hz]),
        np.array([-hx, -hy, hz]),
        np.array([hx, -hy, hz]),
        np.array([hx, hy, hz]),
        np.array([-hx, hy, hz]),
    )
    aabb_edges = (
        (c_verts[0], c_verts[1]),
        (c_verts[1], c_verts[2]),
        (c_verts[2], c_verts[3]),
        (c_verts[3], c_verts[0]),
        (c_verts[4], c_verts[5]),
        (c_verts[5], c_verts[6]),
        (c_verts[6], c_verts[7]),
        (c_verts[7], c_verts[4]),
        (c_verts[0], c_verts[4]),
        (c_verts[1], c_verts[5]),
        (c_verts[2], c_verts[6]),
        (c_verts[3], c_verts[7]),
    )

    def _node_local_aabb_dist_sq(bmin_w: tuple[float, float, float], bmax_w: tuple[float, float, float]) -> float:
        # Conservative world AABB gap, exact lower bound since OBB subseteq world AABB
        return _aabb_aabb_dist_sq(bmin_w, bmax_w, obb.aabb_min, obb.aabb_max)

    best_d = float("inf")
    best_obb_l = np.zeros(3, dtype=np.float64)
    best_tri_l = np.zeros(3, dtype=np.float64)
    nodes = bvh.nodes
    tmins = bvh.tri_mins
    tmaxs = bvh.tri_maxs
    stack: list[tuple[float, int]] = [(_node_local_aabb_dist_sq(nodes[0].bmin, nodes[0].bmax), 0)]
    while stack:
        d2_box, ni = stack.pop()
        if d2_box > best_d * best_d + 1e-18:
            continue
        n = nodes[ni]
        if n.tri_count > 0:
            end = n.tri_start + n.tri_count
            for ti in range(n.tri_start, end):
                tm0 = tmins[ti]
                tm1 = tmaxs[ti]
                if _node_local_aabb_dist_sq((float(tm0[0]), float(tm0[1]), float(tm0[2])), (float(tm1[0]), float(tm1[1]), float(tm1[2]))) > best_d * best_d + 1e-18:
                    continue
                tl = (tris[ti] - c_obb) @ axes_mat.T
                t_lo = tl.min(axis=0)
                t_hi = tl.max(axis=0)
                if _aabb_aabb_dist_sq((float(t_lo[0]), float(t_lo[1]), float(t_lo[2])), (float(t_hi[0]), float(t_hi[1]), float(t_hi[2])), h_tuple, h_pos) > best_d * best_d + 1e-18:
                    continue
                a, b, c = tl[0], tl[1], tl[2]
                for ep0, ep1 in ((a, b), (b, c), (c, a)):
                    de, qp, cp = _seg_aabb_closest_np(ep0, ep1, h_np)
                    if de < best_d:
                        best_d, best_obb_l, best_tri_l = de, cp, qp
                for ep0, ep1 in aabb_edges:
                    de, qp, tp = _seg_tri_closest_np(ep0, ep1, a, b, c)
                    if de < best_d:
                        best_d, best_obb_l, best_tri_l = de, qp, tp
        else:
            cands_sub: list[tuple[float, int]] = []
            for ci in (n.left, n.right):
                if ci >= 0:
                    cd2 = _node_local_aabb_dist_sq(nodes[ci].bmin, nodes[ci].bmax)
                    if cd2 <= best_d * best_d + 1e-18:
                        cands_sub.append((cd2, ci))
            cands_sub.sort(key=lambda x: x[0], reverse=True)
            stack.extend(cands_sub)

    mid_local = 0.5 * (best_obb_l + best_tri_l)
    mid_world = c_obb + mid_local @ axes_mat
    return (-best_d, (float(mid_world[0]), float(mid_world[1]), float(mid_world[2])))


def _mesh_bvh_mesh_bvh_metrics(
    a: _SpatialProxy, b: _SpatialProxy
) -> tuple[float, tuple[float, float, float]]:
    """Exact Dual-BVH TriangleMesh-vs-TriangleMesh signed penetration (m) and centroid."""
    ba = a.mesh_bvh
    bb = b.mesh_bvh
    if ba is None or bb is None or ba.tri_count == 0 or bb.tri_count == 0:
        return _obb_obb_metrics(a, b)

    # 1. Dual-BVH overlap search for intersecting triangle pairs
    stack: list[tuple[int, int]] = [(0, 0)]
    na_list = ba.nodes
    nb_list = bb.nodes
    tris_a = ba.tris
    tris_b = bb.tris
    tmins_a, tmaxs_a = ba.tri_mins, ba.tri_maxs
    tmins_b, tmaxs_b = bb.tri_mins, bb.tri_maxs

    hit_pts: list[np.ndarray] = []
    colliding_verts_a: list[np.ndarray] = []
    colliding_verts_b: list[np.ndarray] = []
    seen_va: set[int] = set()
    seen_vb: set[int] = set()

    while stack:
        ia, ib = stack.pop()
        na = na_list[ia]
        nb = nb_list[ib]
        if _aabb_aabb_dist_sq(na.bmin, na.bmax, nb.bmin, nb.bmax) > 1e-18:
            continue
        if na.tri_count > 0 and nb.tri_count > 0:
            for ta in range(na.tri_start, na.tri_start + na.tri_count):
                a_lo = tmins_a[ta]
                a_hi = tmaxs_a[ta]
                tri_a = tris_a[ta]
                for tb in range(nb.tri_start, nb.tri_start + nb.tri_count):
                    b_lo = tmins_b[tb]
                    b_hi = tmaxs_b[tb]
                    if (
                        a_hi[0] < b_lo[0]
                        or a_lo[0] > b_hi[0]
                        or a_hi[1] < b_lo[1]
                        or a_lo[1] > b_hi[1]
                        or a_hi[2] < b_lo[2]
                        or a_lo[2] > b_hi[2]
                    ):
                        continue
                    tri_b = tris_b[tb]
                    pts = _tri_tri_intersect_np(tri_a[0], tri_a[1], tri_a[2], tri_b[0], tri_b[1], tri_b[2])
                    if pts:
                        hit_pts.extend(pts)
                        if ta not in seen_va:
                            seen_va.add(ta)
                            colliding_verts_a.extend((tri_a[0], tri_a[1], tri_a[2]))
                        if tb not in seen_vb:
                            seen_vb.add(tb)
                            colliding_verts_b.extend((tri_b[0], tri_b[1], tri_b[2]))
        elif na.tri_count > 0:
            if nb.left >= 0:
                stack.append((ia, nb.left))
            if nb.right >= 0:
                stack.append((ia, nb.right))
        elif nb.tri_count > 0:
            if na.left >= 0:
                stack.append((na.left, ib))
            if na.right >= 0:
                stack.append((na.right, ib))
        else:
            ext_a = max(na.bmax[k] - na.bmin[k] for k in range(3))
            ext_b = max(nb.bmax[k] - nb.bmin[k] for k in range(3))
            if ext_a >= ext_b:
                if na.left >= 0:
                    stack.append((na.left, ib))
                if na.right >= 0:
                    stack.append((na.right, ib))
            else:
                if nb.left >= 0:
                    stack.append((ia, nb.left))
                if nb.right >= 0:
                    stack.append((ia, nb.right))

    if hit_pts:
        hp_arr = np.vstack(hit_pts)
        cen = hp_arr.mean(axis=0)
        # Measure penetration depth from vertices inside the opposing closed mesh (or intersection span)
        max_depth = 0.0
        if bb.is_closed:
            for v in colliding_verts_a[:48]:
                if bb.ray_contains_point((float(v[0]), float(v[1]), float(v[2]))):
                    dv, _ = bb.closest_to_point((float(v[0]), float(v[1]), float(v[2])))
                    if dv > max_depth:
                        max_depth = dv
        if ba.is_closed:
            for v in colliding_verts_b[:48]:
                if ba.ray_contains_point((float(v[0]), float(v[1]), float(v[2]))):
                    dv, _ = ba.closest_to_point((float(v[0]), float(v[1]), float(v[2])))
                    if dv > max_depth:
                        max_depth = dv
        if max_depth <= 1e-6:
            span = hp_arr.max(axis=0) - hp_arr.min(axis=0)
            nonzero = [float(s) for s in span if s > 1e-5]
            max_depth = min(nonzero) if nonzero else 0.005
        return (max_depth, (float(cen[0]), float(cen[1]), float(cen[2])))

    # 2. Check full containment (one closed mesh nested inside the other's solid)
    if ba.tri_count > 0 and bb.is_closed:
        v0 = tris_a[0][0]
        if bb.ray_contains_point((float(v0[0]), float(v0[1]), float(v0[2]))):
            d_surf, _ = bb.closest_to_point((float(v0[0]), float(v0[1]), float(v0[2])))
            return (d_surf + min(a.half_extents), a.center)
    if bb.tri_count > 0 and ba.is_closed:
        v0 = tris_b[0][0]
        if ba.ray_contains_point((float(v0[0]), float(v0[1]), float(v0[2]))):
            d_surf, _ = ba.closest_to_point((float(v0[0]), float(v0[1]), float(v0[2])))
            return (d_surf + min(b.half_extents), b.center)

    # 3. Disjoint -> Dual-BVH branch-and-bound minimum distance
    best_d = float("inf")
    best_pa = tris_a[0][0]
    best_pb = tris_b[0][0]
    d_stack: list[tuple[float, int, int]] = [(_aabb_aabb_dist_sq(na_list[0].bmin, na_list[0].bmax, nb_list[0].bmin, nb_list[0].bmax), 0, 0)]
    while d_stack:
        d2_box, ia, ib = d_stack.pop()
        if d2_box > best_d * best_d + 1e-18:
            continue
        na = na_list[ia]
        nb = nb_list[ib]
        if na.tri_count > 0 and nb.tri_count > 0:
            for ta in range(na.tri_start, na.tri_start + na.tri_count):
                a_lo, a_hi = tmins_a[ta], tmaxs_a[ta]
                tri_a = tris_a[ta]
                for tb in range(nb.tri_start, nb.tri_start + nb.tri_count):
                    b_lo, b_hi = tmins_b[tb], tmaxs_b[tb]
                    if _aabb_aabb_dist_sq(
                        (float(a_lo[0]), float(a_lo[1]), float(a_lo[2])),
                        (float(a_hi[0]), float(a_hi[1]), float(a_hi[2])),
                        (float(b_lo[0]), float(b_lo[1]), float(b_lo[2])),
                        (float(b_hi[0]), float(b_hi[1]), float(b_hi[2])),
                    ) > best_d * best_d + 1e-18:
                        continue
                    tri_b = tris_b[tb]
                    dt, pa, pb = _tri_tri_closest_np(tri_a[0], tri_a[1], tri_a[2], tri_b[0], tri_b[1], tri_b[2])
                    if dt < best_d:
                        best_d, best_pa, best_pb = dt, pa, pb
        else:
            pairs: list[tuple[float, int, int]] = []
            if na.tri_count > 0:
                for cb in (nb.left, nb.right):
                    if cb >= 0:
                        cd2 = _aabb_aabb_dist_sq(na.bmin, na.bmax, nb_list[cb].bmin, nb_list[cb].bmax)
                        if cd2 <= best_d * best_d + 1e-18:
                            pairs.append((cd2, ia, cb))
            elif nb.tri_count > 0:
                for ca in (na.left, na.right):
                    if ca >= 0:
                        cd2 = _aabb_aabb_dist_sq(na_list[ca].bmin, na_list[ca].bmax, nb.bmin, nb.bmax)
                        if cd2 <= best_d * best_d + 1e-18:
                            pairs.append((cd2, ca, ib))
            else:
                ext_a = max(na.bmax[k] - na.bmin[k] for k in range(3))
                ext_b = max(nb.bmax[k] - nb.bmin[k] for k in range(3))
                if ext_a >= ext_b:
                    for ca in (na.left, na.right):
                        if ca >= 0:
                            cd2 = _aabb_aabb_dist_sq(na_list[ca].bmin, na_list[ca].bmax, nb.bmin, nb.bmax)
                            if cd2 <= best_d * best_d + 1e-18:
                                pairs.append((cd2, ca, ib))
                else:
                    for cb in (nb.left, nb.right):
                        if cb >= 0:
                            cd2 = _aabb_aabb_dist_sq(na.bmin, na.bmax, nb_list[cb].bmin, nb_list[cb].bmax)
                            if cd2 <= best_d * best_d + 1e-18:
                                pairs.append((cd2, ia, cb))
            pairs.sort(key=lambda x: x[0], reverse=True)
            d_stack.extend(pairs)

    mid = 0.5 * (best_pa + best_pb)
    return (-best_d, (float(mid[0]), float(mid[1]), float(mid[2])))


def proxy_signed_penetration_m(
    a: _SpatialProxy, b: _SpatialProxy
) -> tuple[float, tuple[float, float, float]]:
    """Unified narrow-phase signed penetration (m) & world centroid across OBB, Segment, and MeshBVH."""
    if a.shape == "mesh_bvh" and b.shape == "mesh_bvh":
        return _mesh_bvh_mesh_bvh_metrics(a, b)
    if a.shape == "segment" and b.shape == "mesh_bvh":
        return _segment_mesh_bvh_metrics(a, b)
    if a.shape == "mesh_bvh" and b.shape == "segment":
        return _segment_mesh_bvh_metrics(b, a)
    if a.shape == "obb" and b.shape == "mesh_bvh":
        return _obb_mesh_bvh_metrics(a, b)
    if a.shape == "mesh_bvh" and b.shape == "obb":
        return _obb_mesh_bvh_metrics(b, a)
    if a.shape == "segment" and b.shape == "segment":
        center_dist, centroid = _segment_segment_closest(a.seg_start, a.seg_end, b.seg_start, b.seg_end)
        return ((a.radius_m + b.radius_m) - center_dist, centroid)
    if a.shape == "segment" and b.shape == "obb":
        return _segment_obb_metrics(a, b)
    if a.shape == "obb" and b.shape == "segment":
        return _segment_obb_metrics(b, a)
    return _obb_obb_metrics(a, b)


def exact_proxy_gap_m(a: _SpatialProxy, b: _SpatialProxy) -> float:
    """Signed separation gap in meters (<= 0 when touching/overlapping)."""
    pen, _ = proxy_signed_penetration_m(a, b)
    return -pen


def _aabb_iou(a: _SpatialProxy, b: _SpatialProxy) -> float:
    ix = max(0.0, min(a.aabb_max[0], b.aabb_max[0]) - max(a.aabb_min[0], b.aabb_min[0]))
    iy = max(0.0, min(a.aabb_max[1], b.aabb_max[1]) - max(a.aabb_min[1], b.aabb_min[1]))
    iz = max(0.0, min(a.aabb_max[2], b.aabb_max[2]) - max(a.aabb_min[2], b.aabb_min[2]))
    inter = ix * iy * iz
    if inter <= 1e-9:
        return 0.0
    va = max(1e-9, (a.aabb_max[0] - a.aabb_min[0]) * (a.aabb_max[1] - a.aabb_min[1]) * (a.aabb_max[2] - a.aabb_min[2]))
    vb = max(1e-9, (b.aabb_max[0] - b.aabb_min[0]) * (b.aabb_max[1] - b.aabb_min[1]) * (b.aabb_max[2] - b.aabb_min[2]))
    union = va + vb - inter
    return inter / max(1e-9, union)


def _is_true_duplicate(a: _SpatialProxy, b: _SpatialProxy) -> tuple[bool, float]:
    """Verify two same-discipline, same-category elements are truly co-located duplicates (not X-braces '/' vs '\\')."""
    iou = _aabb_iou(a, b)
    if iou < 0.88:
        return (False, iou)
    if a.shape == "segment" and b.shape == "segment":
        tol = max(0.08, 1.5 * min(a.radius_m, b.radius_m))
        same_dir = _norm(_sub(a.seg_start, b.seg_start)) <= tol and _norm(_sub(a.seg_end, b.seg_end)) <= tol
        rev_dir = _norm(_sub(a.seg_start, b.seg_end)) <= tol and _norm(_sub(a.seg_end, b.seg_start)) <= tol
        return (same_dir or rev_dir, iou)
    # OBB duplicate check: centers close, dimensions close, and axes aligned
    center_dist = _norm(_sub(a.center, b.center))
    min_half = max(0.05, min(*a.half_extents, *b.half_extents))
    if center_dist > 0.35 * min_half:
        return (False, iou)
    for k in range(3):
        if abs(a.half_extents[k] - b.half_extents[k]) > 0.15 * max(a.half_extents[k], b.half_extents[k]):
            return (False, iou)
    # Check primary & vertical axes alignment so orthogonal corner members never match as duplicates
    if abs(_dot(a.axes[0], b.axes[0])) < 0.92 or abs(_dot(a.axes[2], b.axes[2])) < 0.92:
        return (False, iou)
    return (True, iou)


def _is_near_member_endpoint(pt: tuple[float, float, float], p: _SpatialProxy) -> bool:
    margin = max(0.65, 2.2 * p.radius_m)
    return _norm(_sub(pt, p.seg_start)) <= margin or _norm(_sub(pt, p.seg_end)) <= margin


def _is_intentional_civil_connection(
    a: _SpatialProxy,
    b: _SpatialProxy,
    penetration_mm: float,
    centroid: tuple[float, float, float],
) -> bool:
    """Suppress false-positive clashes on legitimate civil/structural joints & embedded detailing."""
    pair_disc = frozenset((a.discipline, b.discipline))

    # 1. Geotechnical/earthwork/water volumes intentionally envelope subsurface foundations & piers
    if "GEO" in pair_disc and not (a.federated or b.federated):
        return True

    # 2. Embedded rebar, PT ducts, bolts, pipe clamps, studs, and gussets inside/against host STR/ARCH/MEP elements
    if pair_disc in (frozenset(("DET", "STR")), frozenset(("DET", "ARCH")), frozenset(("DET", "MEP"))) and not (
        a.federated or b.federated
    ):
        return True

    # 3. Rebar cage vs rebar cage bounding-box overlap at beam-column / pile-cap joints (handled separately by PT/cover audit)
    if a.discipline == "DET" and b.discipline == "DET":
        return True

    # External federated discipline overlays are NEVER suppressed for STR/ARCH/MEP/GEO checks
    if a.federated or b.federated:
        return False

    # 4. Built-in civil drainage sleeves & bridge lighting pole assemblies
    if "MEP" in pair_disc:
        names = f"{a.name.lower()} {b.name.lower()}"
        cats = f"{a.category.lower()} {b.category.lower()}"
        if any(
            tok in names or tok in cats
            for tok in (
                "scupper",
                "weep_hole",
                "weep-hole",
                "roof_drain",
                "roof-drain",
                "downspout",
                "downpipe",
                "drain_pipe",
                "collector_pipe",
                "splash_shoe",
                "pier_drain",
                "approach_",
                "light_pole",
                "light_arm",
                "light_luminaire",
                "light_mast",
                "beacon_mast",
                "light-pole",
                "light-arm",
                "light-mast",
            )
        ):
            return True
        # Native unfederated linear MEP pipe/duct segments meeting cleanly at a joint bend/fitting
        if a.discipline == "MEP" and b.discipline == "MEP" and a.shape == "segment" and b.shape == "segment":
            end_dists = (
                _norm(_sub(a.seg_start, b.seg_start)),
                _norm(_sub(a.seg_start, b.seg_end)),
                _norm(_sub(a.seg_end, b.seg_start)),
                _norm(_sub(a.seg_end, b.seg_end)),
            )
            if min(end_dists) <= 0.08:
                return True
        # Native unfederated vertical service shaft risers passing through floor slabs (firestop sleeve penetration)
        other = b if a.discipline == "MEP" else a
        if (
            ("service riser" in names or "riser" in f"{a.role} {b.role}")
            and other.discipline == "STR"
            and "slab" in f"{other.category.lower()} {other.name.lower()}"
        ):
            return True

    # 5. Native STR x ARCH host attachments (cladding/curtain-wall on perimeter frame, stairs in shear-core, roof panels on structure)
    if pair_disc == frozenset(("STR", "ARCH")):
        arch_p = a if a.discipline == "ARCH" else b
        ac = f"{arch_p.category.lower()} {arch_p.name.lower()}"
        # Flag genuine STR punching through windows or doors; allow normal structural host framing against envelope/stairs/roof/barriers
        if not any(k in ac for k in ("window", "door")):
            return True

    # 6. Native ARCH x ARCH adjacent envelope/corner/ridge/railing-on-barrier joints
    if a.discipline == "ARCH" and b.discipline == "ARCH":
        return True

    # 7. Native STR x STR connected load-path joints
    if a.discipline == "STR" and b.discipline == "STR":
        roles = frozenset((a.role, b.role))
        connected_role_pairs = {
            frozenset(("column", "beam")),
            frozenset(("column", "slab")),
            frozenset(("column", "cap")),
            frozenset(("column", "bearing")),
            frozenset(("column", "foundation")),
            frozenset(("column", "secondary")),
            frozenset(("column", "wall")),
            frozenset(("beam", "slab")),
            frozenset(("beam", "secondary")),
            frozenset(("beam", "bearing")),
            frozenset(("beam", "cap")),
            frozenset(("beam", "foundation")),
            frozenset(("beam", "wall")),
            frozenset(("cap", "bearing")),
            frozenset(("cap", "foundation")),
            frozenset(("cap", "secondary")),
            frozenset(("cap", "slab")),
            frozenset(("cap", "cap")),
            frozenset(("cap", "wall")),
            frozenset(("cap", "other")),
            frozenset(("foundation", "wall")),
            frozenset(("slab", "wall")),
            frozenset(("slab", "secondary")),
            frozenset(("secondary", "secondary")),
            frozenset(("secondary", "bearing")),
            frozenset(("secondary", "foundation")),
            frozenset(("wall", "wall")),
        }
        if roles == frozenset(("foundation", "slab")):
            f_el = a if a.role == "foundation" else b
            s_el = b if a.role == "foundation" else a
            is_pad_vs_floor = (
                ("pad" in f_el.name.lower() or "pad" in f_el.comp_id.lower())
                and "ground floor" in s_el.name.lower()
            )
            if is_pad_vs_floor and penetration_mm > 30.0:
                return False
            return True
        if roles == frozenset(("bearing", "slab")):
            br_el = a if a.role == "bearing" else b
            s_el = b if a.role == "bearing" else a
            is_bp_in_floor = (
                ("base plate" in br_el.name.lower() or "_bp_" in br_el.comp_id.lower())
                and "ground floor" in s_el.name.lower()
            )
            if is_bp_in_floor and penetration_mm > 15.0:
                return False
            return True
        if roles in connected_role_pairs:
            return True
        # Two structural members sharing an explicit FEA analytical node at an angled joint (excluding collinear overlays)
        na_ids = {n for n in a.analytical_nodes if n is not None}
        nb_ids = {n for n in b.analytical_nodes if n is not None}
        if na_ids & nb_ids:
            dir_a = _sub(a.seg_end, a.seg_start)
            dir_b = _sub(b.seg_end, b.seg_start)
            na_v, nb_v = _norm(dir_a), _norm(dir_b)
            if na_v > 1e-6 and nb_v > 1e-6 and abs(_dot(dir_a, dir_b) / (na_v * nb_v)) < 0.94:
                return True
        # Two members of the same role meeting at a structural node/endpoint (e.g., X-beam & Y-beam at column joint)
        if _is_near_member_endpoint(centroid, a) or _is_near_member_endpoint(centroid, b):
            return True
        # Orthogonal primary + secondary floor beams framing at the same floor plane in RC/steel grillages
        if a.role == "beam" and b.role == "beam":
            dir_a = _sub(a.seg_end, a.seg_start)
            dir_b = _sub(b.seg_end, b.seg_start)
            na, nb = _norm(dir_a), _norm(dir_b)
            if na > 1e-6 and nb > 1e-6 and abs(_dot(dir_a, dir_b) / (na * nb)) < 0.20:
                return True
        # Consecutive pitched deck/ramp slab segments meeting at a vertical-profile inflection joint
        if a.role == "slab" and b.role == "slab" and penetration_mm <= 180.0:
            return True
        # Consecutive chorded alignment segments on curved bridge decks/soffits sharing a numeric index prefix
        if a.role == "slab" and b.role == "slab":
            ma = re.match(r"^(.*?)(\d+)$", a.name or "")
            mb = re.match(r"^(.*?)(\d+)$", b.name or "")
            if ma and mb and ma.group(1) == mb.group(1) and abs(int(ma.group(2)) - int(mb.group(2))) == 1:
                return True
        # Minor surface contact tolerance on native structural solids
        if penetration_mm <= 35.0:
            return True

    return False


def make_clash_key(comp_a_id: str, comp_b_id: str, clash_type: str) -> str:
    """Deterministic 16-hex-char identifier for cross-revision issue tracking & auto-resolution."""
    lo, hi = sorted((str(comp_a_id), str(comp_b_id)))
    payload = f"{lo}::{hi}::{clash_type}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _classify_severity(clash_type: str, disc_a: str, disc_b: str, penetration_mm: float) -> str:
    pair = frozenset((disc_a, disc_b))
    if clash_type == "duplicate":
        return "major"
    if clash_type == "clearance":
        return "major" if ("MEP" in pair and "STR" in pair and penetration_mm > -15.0) else "minor"
    # Hard clash
    if penetration_mm >= 50.0:
        return "critical"
    if pair in (frozenset(("STR", "MEP")), frozenset(("DET", "MEP"))) and penetration_mm >= 20.0:
        return "critical"
    if penetration_mm >= 15.0:
        return "major"
    return "minor"


def run_bim_clash_detection(
    components: list[dict[str, Any]],
    *,
    hard_tolerance_mm: float = 10.0,
    clearance_mm: float = 45.0,
) -> dict[str, Any]:
    """Run 3D multi-discipline clash detection across native & federated BIM components."""
    hard_tol_m = max(0.0, float(hard_tolerance_mm)) / 1000.0
    clear_m = max(0.0, float(clearance_mm)) / 1000.0

    proxies: list[_SpatialProxy] = []
    discipline_counts: dict[str, int] = {d: 0 for d in DISCIPLINES}

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        p = _build_spatial_proxy(comp, idx)
        if p is None:
            continue
        proxies.append(p)
        discipline_counts[p.discipline] = discipline_counts.get(p.discipline, 0) + 1

    # Sort along X min for sweep-and-prune O(N log N) broad-phase
    proxies.sort(key=lambda pr: pr.aabb_min[0])

    clashes: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()

    n = len(proxies)
    for i in range(n):
        a = proxies[i]
        max_x_search = a.aabb_max[0] + clear_m
        for j in range(i + 1, n):
            b = proxies[j]
            if b.aabb_min[0] > max_x_search:
                break
            if a.comp_id == b.comp_id:
                continue
            # Y and Z broad-phase check with clearance margin
            if b.aabb_min[1] > a.aabb_max[1] + clear_m or a.aabb_min[1] > b.aabb_max[1] + clear_m:
                continue
            if b.aabb_min[2] > a.aabb_max[2] + clear_m or a.aabb_min[2] > b.aabb_max[2] + clear_m:
                continue

            pair_ids = (a.comp_id, b.comp_id) if a.comp_id < b.comp_id else (b.comp_id, a.comp_id)
            if pair_ids in seen_pairs:
                continue

            # 1. Duplicate element check (same discipline & category, truly co-located — excluding X-braces '/' vs '\')
            if a.discipline == b.discipline and a.category.lower() == b.category.lower():
                is_dup, iou = _is_true_duplicate(a, b)
                if is_dup:
                    seen_pairs.add(pair_ids)
                    cx = round(0.5 * (a.center[0] + b.center[0]), 3)
                    cy = round(0.5 * (a.center[1] + b.center[1]), 3)
                    cz = round(0.5 * (a.center[2] + b.center[2]), 3)
                    pen_mm = round(min(a.radius_m, b.radius_m) * 2000.0, 1)
                    c_key = make_clash_key(a.comp_id, b.comp_id, "duplicate")
                    clashes.append(
                        {
                            "clash_key": c_key,
                            "clash_type": "duplicate",
                            "severity": "major",
                            "discipline_a": a.discipline,
                            "discipline_b": b.discipline,
                            "component_a_id": a.comp_id,
                            "component_b_id": b.comp_id,
                            "component_a_name": a.name,
                            "component_b_name": b.name,
                            "centroid_xyz": [cx, cy, cz],
                            "penetration_mm": pen_mm,
                            "clearance_gap_mm": 0.0,
                            "title": f"Duplicate {a.discipline} element: {a.name} & {b.name}",
                            "description": (
                                f"Identical-category elements '{a.name}' and '{b.name}' occupy {round(iou * 100, 1)}% "
                                f"of the same 3D volume at ({cx}, {cy}, {cz}) m, risking double-counted BOQ quantities."
                            ),
                        }
                    )
                    continue

            # 2. Exact 3D narrow-phase distance / penetration check
            penetration_m, centroid = proxy_signed_penetration_m(a, b)

            penetration_mm = penetration_m * 1000.0
            pair_disc = frozenset((a.discipline, b.discipline))

            if _is_intentional_civil_connection(a, b, penetration_mm, centroid):
                continue

            # Canonicalize discipline order so STR comes before ARCH/MEP when displaying
            disc_rank = {d: idx_d for idx_d, d in enumerate(DISCIPLINES)}
            first, second = (a, b) if (disc_rank.get(a.discipline, 9), a.comp_id) <= (disc_rank.get(b.discipline, 9), b.comp_id) else (b, a)
            c_xyz = [round(centroid[0], 3), round(centroid[1], 3), round(centroid[2], 3)]

            if penetration_m > hard_tol_m:
                seen_pairs.add(pair_ids)
                pen_round = round(penetration_mm, 1)
                sev = _classify_severity("hard", first.discipline, second.discipline, pen_round)
                c_key = make_clash_key(first.comp_id, second.comp_id, "hard")
                clashes.append(
                    {
                        "clash_key": c_key,
                        "clash_type": "hard",
                        "severity": sev,
                        "discipline_a": first.discipline,
                        "discipline_b": second.discipline,
                        "component_a_id": first.comp_id,
                        "component_b_id": second.comp_id,
                        "component_a_name": first.name,
                        "component_b_name": second.name,
                        "centroid_xyz": c_xyz,
                        "penetration_mm": pen_round,
                        "clearance_gap_mm": 0.0,
                        "title": f"{first.discipline}×{second.discipline} Hard Clash: {first.name} vs {second.name}",
                        "description": (
                            f"Solid penetration of {pen_round} mm (exceeding {round(hard_tolerance_mm, 1)} mm tolerance) "
                            f"between {first.discipline} '{first.name}' and {second.discipline} '{second.name}' "
                            f"at ({c_xyz[0]}, {c_xyz[1]}, {c_xyz[2]}) m."
                        ),
                    }
                )
            elif clear_m > 0.0 and -penetration_m < clear_m and "MEP" in pair_disc:
                # Soft/maintenance/sleeve clearance envelope check around MEP services
                seen_pairs.add(pair_ids)
                gap_mm = round(max(0.0, -penetration_mm), 1)
                sev = _classify_severity("clearance", first.discipline, second.discipline, penetration_mm)
                c_key = make_clash_key(first.comp_id, second.comp_id, "clearance")
                clashes.append(
                    {
                        "clash_key": c_key,
                        "clash_type": "clearance",
                        "severity": sev,
                        "discipline_a": first.discipline,
                        "discipline_b": second.discipline,
                        "component_a_id": first.comp_id,
                        "component_b_id": second.comp_id,
                        "component_a_name": first.name,
                        "component_b_name": second.name,
                        "centroid_xyz": c_xyz,
                        "penetration_mm": round(max(0.0, penetration_mm), 1),
                        "clearance_gap_mm": gap_mm,
                        "title": f"{first.discipline}×{second.discipline} Clearance Violation: {first.name} vs {second.name}",
                        "description": (
                            f"Clearance gap of {gap_mm} mm is below required {round(clearance_mm, 1)} mm sleeve/maintenance "
                            f"envelope between {first.discipline} '{first.name}' and {second.discipline} '{second.name}' "
                            f"at ({c_xyz[0]}, {c_xyz[1]}, {c_xyz[2]}) m."
                        ),
                    }
                )

    # 3. Integrate internal DET x DET rebar-vs-PT tendon clearance audit
    rebar_audit = check_internal_rebar_clearances(components)
    if int(rebar_audit.get("pt_rebar_clashes") or 0) > 0:
        pt_comps = [p for p in proxies if "pt_duct" in p.category.lower() or "pt_duct" in p.name.lower()]
        rb_comps = [p for p in proxies if "rebar" in p.category.lower() or "rebar" in p.name.lower()]
        pa = pt_comps[0] if pt_comps else None
        rb = rb_comps[0] if rb_comps else None
        if pa and rb:
            min_clr = float(rebar_audit.get("min_pt_rebar_clearance_mm") or 0.0)
            c_xyz = [round(0.5 * (pa.center[0] + rb.center[0]), 3), round(0.5 * (pa.center[1] + rb.center[1]), 3), round(0.5 * (pa.center[2] + rb.center[2]), 3)]
            c_key = make_clash_key(pa.comp_id, rb.comp_id, "clearance")
            clashes.append(
                {
                    "clash_key": c_key,
                    "clash_type": "hard" if min_clr < 0 else "clearance",
                    "severity": "critical" if min_clr < 0 else "major",
                    "discipline_a": "DET",
                    "discipline_b": "DET",
                    "component_a_id": pa.comp_id,
                    "component_b_id": rb.comp_id,
                    "component_a_name": pa.name,
                    "component_b_name": rb.name,
                    "centroid_xyz": c_xyz,
                    "penetration_mm": round(max(0.0, -min_clr), 1),
                    "clearance_gap_mm": round(max(0.0, min_clr), 1),
                    "title": f"DET×DET PT Tendon vs Rebar Clash: {pa.name} vs {rb.name}",
                    "description": (
                        f"Post-tensioning duct '{pa.name}' and web reinforcement '{rb.name}' have {round(min_clr, 1)} mm "
                        f"clearance (< 15 mm minimum code congestion clearance)."
                    ),
                }
            )

    # Sort clashes by severity (critical -> major -> minor) then penetration_mm descending
    sev_order = {"critical": 0, "major": 1, "minor": 2}
    clashes.sort(key=lambda c: (sev_order.get(c["severity"], 3), -float(c["penetration_mm"]), c["clash_key"]))

    # Build 5x5 symmetric discipline clash matrix
    matrix: dict[str, dict[str, int]] = {d1: {d2: 0 for d2 in DISCIPLINES} for d1 in DISCIPLINES}
    severity_counts = {"critical": 0, "major": 0, "minor": 0}
    type_counts = {"hard": 0, "clearance": 0, "duplicate": 0}

    for c in clashes:
        da, db = c["discipline_a"], c["discipline_b"]
        if da in matrix and db in matrix[da]:
            matrix[da][db] += 1
            if da != db:
                matrix[db][da] += 1
        sev = c["severity"]
        severity_counts[sev] = severity_counts.get(sev, 0) + 1
        ct = c["clash_type"]
        type_counts[ct] = type_counts.get(ct, 0) + 1

    penalty = (
        18 * severity_counts.get("critical", 0)
        + 7 * severity_counts.get("major", 0)
        + 2 * severity_counts.get("minor", 0)
    )
    readiness_score = max(0, min(100, 100 - penalty))

    return {
        "disciplines": list(DISCIPLINES),
        "discipline_labels": DISCIPLINE_LABELS,
        "discipline_counts": discipline_counts,
        "total_components_checked": len(proxies),
        "hard_tolerance_mm": round(float(hard_tolerance_mm), 1),
        "clearance_mm": round(float(clearance_mm), 1),
        "clash_count": len(clashes),
        "severity_counts": severity_counts,
        "type_counts": type_counts,
        "readiness_score": readiness_score,
        "matrix": matrix,
        "clashes": clashes,
    }


def _extract_maintenance_clearance_dict(comp: dict[str, Any]) -> dict[str, float] | None:
    meta = _extract_meta(comp)
    u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_geom = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
    raw = (
        comp.get("maintenance_clearance")
        or meta.get("maintenance_clearance")
        or u_geom.get("maintenance_clearance_m")
    )
    if isinstance(raw, dict):
        return {
            "front_m": max(0.0, float(raw.get("front_m", 0.0) or 0.0)),
            "rear_m": max(0.0, float(raw.get("rear_m", 0.0) or 0.0)),
            "left_m": max(0.0, float(raw.get("left_m", 0.0) or 0.0)),
            "right_m": max(0.0, float(raw.get("right_m", 0.0) or 0.0)),
            "top_m": max(0.0, float(raw.get("top_m", 0.0) or 0.0)),
        }
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        fx, fy, fz = max(0.0, float(raw[0])), max(0.0, float(raw[1])), max(0.0, float(raw[2]))
        return {
            "front_m": fx,
            "rear_m": fx,
            "left_m": fy,
            "right_m": fy,
            "top_m": fz,
        }
    return None


def check_rotated_obb_maintenance_clearance(
    components: list[dict[str, Any]],
    *,
    connected_to_eq: dict[str, set[str]] | None = None,
    tolerance_m: float = 0.005,
) -> list[dict[str, Any]]:
    """Audit equipment maintenance access envelopes in rotated 3D OBB coordinates."""
    proxies: list[_SpatialProxy] = []
    proxy_by_id: dict[str, _SpatialProxy] = {}
    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            continue
        p = _build_spatial_proxy(comp, idx)
        if p is not None:
            proxies.append(p)
            proxy_by_id[p.comp_id] = p

    conn_map = dict(connected_to_eq or {})
    if not conn_map:
        for c in components:
            if not isinstance(c, dict):
                continue
            c_id = str(c.get("id") or "")
            u_geom = ((c.get("universal") or {}).get("geometry") or {}) if isinstance(c.get("universal"), dict) else {}
            for p in (c.get("ports") or u_geom.get("ports") or []):
                if isinstance(p, dict) and p.get("connected_to"):
                    conn_map.setdefault(str(p["connected_to"]), set()).add(c_id)

    breaches: list[dict[str, Any]] = []
    for comp in components:
        if not isinstance(comp, dict) or comp.get("visible") is False:
            continue
        eq_id = str(comp.get("id") or "")
        eq_proxy = proxy_by_id.get(eq_id)
        if eq_proxy is None:
            continue
        mc = _extract_maintenance_clearance_dict(comp)
        if mc is None:
            continue

        # Local clearance expansion around equipment OBB:
        # Local +X: front (+front_m) / rear (-rear_m), +Y: left/right, +Z: top (+top_m)
        dx_c = 0.5 * (mc["front_m"] - mc["rear_m"])
        dy_c = 0.5 * (mc["right_m"] - mc["left_m"])
        dz_c = 0.5 * mc["top_m"]
        u0, u1, u2 = eq_proxy.axes
        world_shift = _add(_add(_scale_v(u0, dx_c), _scale_v(u1, dy_c)), _scale_v(u2, dz_c))
        env_center = _add(eq_proxy.center, world_shift)
        env_half = (
            eq_proxy.half_extents[0] + 0.5 * (mc["front_m"] + mc["rear_m"]),
            eq_proxy.half_extents[1] + 0.5 * (mc["left_m"] + mc["right_m"]),
            eq_proxy.half_extents[2] + 0.5 * mc["top_m"],
        )
        env_proxy = _SpatialProxy(
            comp_id=f"{eq_id}__maint_env",
            name=eq_proxy.name,
            category=eq_proxy.category,
            discipline=eq_proxy.discipline,
            role=eq_proxy.role,
            federated=eq_proxy.federated,
            shape="obb",
            aabb_min=env_center,
            aabb_max=env_center,
            center=env_center,
            half_extents=env_half,
            axes=eq_proxy.axes,
            seg_start=env_center,
            seg_end=env_center,
            radius_m=0.0,
            volume_m3=8.0 * env_half[0] * env_half[1] * env_half[2],
        )

        seen_intruders: set[str] = set()
        for other in proxies:
            o_id = other.comp_id
            if o_id == eq_id or o_id in seen_intruders or o_id in conn_map.get(eq_id, ()):
                continue
            pen_m, centroid = proxy_signed_penetration_m(other, env_proxy)
            if pen_m > tolerance_m:
                seen_intruders.add(o_id)
                breaches.append(
                    {
                        "equipment_id": eq_id,
                        "intruding_component_id": o_id,
                        "penetration_mm": round(pen_m * 1000.0, 1),
                        "centroid_xyz": [round(centroid[0], 3), round(centroid[1], 3), round(centroid[2], 3)],
                        "required_clearance_m": mc,
                        "reason": (
                            f"{o_id} encroaches {round(pen_m * 1000.0, 1)} mm into rotated OBB "
                            f"maintenance envelope of {eq_id}"
                        ),
                    }
                )
    return breaches


def _comp_world_pose(comp: dict[str, Any]) -> tuple[tuple[float, float, float], tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    tf = comp.get("transform") if isinstance(comp.get("transform"), dict) else {}
    pos_raw = tf.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
    pos = (float(pos_raw[0]), float(pos_raw[1]), float(pos_raw[2]))
    rot_raw = tf.get("rotation_deg") or comp.get("rotation_deg") or [0.0, 0.0, float(comp.get("rotation_z_deg") or 0.0)]
    axes = _rot_matrix_xyz(float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]))
    return pos, axes


def _local_to_world_vec(
    v: tuple[float, float, float],
    axes: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
) -> tuple[float, float, float]:
    return (
        axes[0][0] * v[0] + axes[1][0] * v[1] + axes[2][0] * v[2],
        axes[0][1] * v[0] + axes[1][1] * v[1] + axes[2][1] * v[2],
        axes[0][2] * v[0] + axes[1][2] * v[1] + axes[2][2] * v[2],
    )


def _port_world_pose(
    comp: dict[str, Any],
    port: dict[str, Any],
) -> tuple[tuple[float, float, float] | None, tuple[float, float, float] | None]:
    pos, axes = _comp_world_pose(comp)
    w_pt: tuple[float, float, float] | None = None
    if isinstance(port.get("local_offset_m"), (list, tuple)) and len(port["local_offset_m"]) >= 3:
        off = (float(port["local_offset_m"][0]), float(port["local_offset_m"][1]), float(port["local_offset_m"][2]))
        w_pt = _add(pos, _local_to_world_vec(off, axes))
    elif isinstance(port.get("pt_m"), (list, tuple)) and len(port["pt_m"]) >= 3:
        w_pt = (float(port["pt_m"][0]), float(port["pt_m"][1]), float(port["pt_m"][2]))

    w_norm: tuple[float, float, float] | None = None
    if isinstance(port.get("normal_local"), (list, tuple)) and len(port["normal_local"]) >= 3:
        n_loc = (float(port["normal_local"][0]), float(port["normal_local"][1]), float(port["normal_local"][2]))
        nv = _local_to_world_vec(n_loc, axes)
        nm = _norm(nv)
        if nm > 1e-6:
            w_norm = _scale_v(nv, 1.0 / nm)
    return w_pt, w_norm


def check_mepf_port_alignment_3d(
    components: list[dict[str, Any]],
    *,
    max_gap_m: float = 0.25,
    min_opposing_dot: float = 0.85,
) -> list[dict[str, Any]]:
    """Verify 3D MEPF port world alignment, opposing normals, system compatibility, and diameter parity."""
    by_id: dict[str, dict[str, Any]] = {
        str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")
    }
    issues: list[dict[str, Any]] = []

    def _ports_of(c: dict[str, Any]) -> list[dict[str, Any]]:
        u = c.get("universal") if isinstance(c.get("universal"), dict) else {}
        ug = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
        raw = c.get("ports") or ug.get("ports") or []
        return [p for p in raw if isinstance(p, dict)]

    for cid, comp in sorted(by_id.items()):
        u = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        ug = u.get("geometry") if isinstance(u.get("geometry"), dict) else {}
        c_sys = str(ug.get("system_id") or "")
        c_pts = ug.get("centerline_m") if isinstance(ug.get("centerline_m"), list) else None

        for port in _ports_of(comp):
            target_id = port.get("connected_to")
            if not target_id:
                continue
            tid = str(target_id)
            if tid not in by_id:
                issues.append(
                    {
                        "code": "PORT_TARGET_MISSING",
                        "component_id": cid,
                        "port_id": str(port.get("port_id") or port.get("id") or ""),
                        "target_id": tid,
                        "reason": f"Port on {cid} targets missing component {tid}.",
                    }
                )
                continue

            target = by_id[tid]
            has_3d_port_spec = any(
                port.get(k) is not None
                for k in (
                    "port_id",
                    "target_port_id",
                    "local_offset_m",
                    "pt_m",
                    "normal_local",
                    "system_id",
                    "diameter_mm",
                )
            )
            if not has_3d_port_spec:
                continue

            tu = target.get("universal") if isinstance(target.get("universal"), dict) else {}
            tug = tu.get("geometry") if isinstance(tu.get("geometry"), dict) else {}
            p_sys = str(port.get("system_id") or c_sys or "")
            target_ports = _ports_of(target)
            target_port_id = port.get("target_port_id")
            matched_tp = None
            if target_port_id:
                matched_tp = next(
                    (tp for tp in target_ports if str(tp.get("port_id") or tp.get("id") or "") == str(target_port_id)),
                    None,
                )
            elif len(target_ports) == 1:
                matched_tp = target_ports[0]
            elif p_sys and target_ports:
                matched_tp = next((tp for tp in target_ports if str(tp.get("system_id") or "") == p_sys), target_ports[0])

            t_sys = str((matched_tp or {}).get("system_id") or tug.get("system_id") or "")
            if p_sys and t_sys and p_sys != t_sys:
                issues.append(
                    {
                        "code": "PORT_SYSTEM_MISMATCH",
                        "component_id": cid,
                        "port_id": str(port.get("port_id") or port.get("id") or ""),
                        "target_id": tid,
                        "reason": f"Port system '{p_sys}' on {cid} mismatches target system '{t_sys}' on {tid}.",
                    }
                )

            p_dia = port.get("diameter_mm") or ug.get("nominal_dia_mm")
            t_dia = (matched_tp or {}).get("diameter_mm") or tug.get("nominal_dia_mm")
            if p_dia is not None and t_dia is not None:
                pd, td = float(p_dia), float(t_dia)
                if max(pd, td) > 0.0 and abs(pd - td) / max(pd, td) > 0.25:
                    issues.append(
                        {
                            "code": "PORT_DIAMETER_MISMATCH",
                            "component_id": cid,
                            "port_id": str(port.get("port_id") or port.get("id") or ""),
                            "target_id": tid,
                            "reason": f"Port diameter {pd} mm on {cid} mismatches {td} mm on {tid}.",
                        }
                    )

            w_pt, w_norm = _port_world_pose(comp, port)
            if w_pt is None and c_pts and len(c_pts) >= 2:
                # Use nearest centerline endpoint to target
                tp_pos, _ = _comp_world_pose(target)
                ep0 = (float(c_pts[0][0]), float(c_pts[0][1]), float(c_pts[0][2]))
                ep1 = (float(c_pts[-1][0]), float(c_pts[-1][1]), float(c_pts[-1][2]))
                w_pt = ep0 if _norm(_sub(ep0, tp_pos)) <= _norm(_sub(ep1, tp_pos)) else ep1

            if matched_tp is not None:
                t_pt, t_norm = _port_world_pose(target, matched_tp)
                if w_pt is not None and t_pt is not None:
                    gap = _norm(_sub(w_pt, t_pt))
                    if gap > max_gap_m:
                        issues.append(
                            {
                                "code": "PORT_3D_OFFSET_MISALIGNMENT",
                                "component_id": cid,
                                "port_id": str(port.get("port_id") or port.get("id") or ""),
                                "target_id": tid,
                                "gap_m": round(gap, 4),
                                "reason": f"3D port gap {gap:.3f} m between {cid} and {tid} exceeds {max_gap_m:.3f} m.",
                            }
                        )
                if w_norm is not None and t_norm is not None:
                    opp_dot = -_dot(w_norm, t_norm)
                    if opp_dot < min_opposing_dot:
                        issues.append(
                            {
                                "code": "PORT_NORMAL_MISALIGNMENT",
                                "component_id": cid,
                                "port_id": str(port.get("port_id") or port.get("id") or ""),
                                "target_id": tid,
                                "opposing_dot": round(opp_dot, 4),
                                "reason": f"3D port normals on {cid} and {tid} are misaligned (opposing dot={opp_dot:.3f} < {min_opposing_dot}).",
                            }
                        )
    return issues
