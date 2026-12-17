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
class _SpatialProxy:
    comp_id: str
    name: str
    category: str
    discipline: str
    role: str
    federated: bool
    shape: str  # "obb" or "segment"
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
    if kind in ("cylinder", "tube", "pipe", "cable") and isinstance(s_raw, (list, tuple)) and isinstance(e_raw, (list, tuple)) and len(s_raw) >= 3 and len(e_raw) >= 3:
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
            if a.shape == "segment" and b.shape == "segment":
                center_dist, centroid = _segment_segment_closest(a.seg_start, a.seg_end, b.seg_start, b.seg_end)
                penetration_m = (a.radius_m + b.radius_m) - center_dist
            elif a.shape == "segment" and b.shape == "obb":
                penetration_m, centroid = _segment_obb_metrics(a, b)
            elif a.shape == "obb" and b.shape == "segment":
                penetration_m, centroid = _segment_obb_metrics(b, a)
            else:
                penetration_m, centroid = _obb_obb_metrics(a, b)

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
