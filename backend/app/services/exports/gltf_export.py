"""Build a multi-layer BIM-grade GLB model with true 2D polygon extrusions, glTF PBR materials, and nested 5-tier hierarchy."""

from __future__ import annotations

from typing import Any

import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial

from app.services.design.geometry_utils import LAYER_COLORS
from app.services.design.layer_taxonomy import classify_layer

_Z_UP_TO_Y_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])

PREVIEW_SKIP_LAYERS = {
    "barrier", "barriers", "drains", "drainage", "facade", "manholes",
    "markings", "rebar_cages", "pt_ducts", "lighting", "bolts_fasteners", "shear_studs",
}


def _earclip_triangulate_2d(raw_pts: list[list[float] | tuple[float, float]]) -> tuple[list[tuple[float, float]], list[tuple[int, int, int]]] | None:
    """Pure-Python 2D simple-polygon ear-clipping triangulator (handles concave I-sections, C-channels, hammerhead caps, NJ barriers)."""
    pts: list[tuple[float, float]] = []
    for p in raw_pts:
        pt = (float(p[0]), float(p[1]))
        if not pts or (abs(pt[0] - pts[-1][0]) > 1e-7 or abs(pt[1] - pts[-1][1]) > 1e-7):
            pts.append(pt)
    if len(pts) >= 2 and abs(pts[0][0] - pts[-1][0]) <= 1e-7 and abs(pts[0][1] - pts[-1][1]) <= 1e-7:
        pts.pop()
    n = len(pts)
    if n < 3:
        return None

    # Signed shoelace area; enforce CCW orientation
    area2 = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    if abs(area2) < 1e-8:
        return None
    if area2 < 0.0:
        pts.reverse()

    def cross2(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    def point_in_tri(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
        c1 = cross2(ax, ay, bx, by, px, py)
        c2 = cross2(bx, by, cx, cy, px, py)
        c3 = cross2(cx, cy, ax, ay, px, py)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    indices = list(range(n))
    tris: list[tuple[int, int, int]] = []
    guard = 0
    max_iters = n * n + 16
    eps = 1e-10

    while len(indices) > 3 and guard < max_iters:
        guard += 1
        m = len(indices)
        ear_found = False
        for k in range(m):
            i_prev = indices[(k - 1) % m]
            i_curr = indices[k]
            i_next = indices[(k + 1) % m]
            ax, ay = pts[i_prev]
            bx, by = pts[i_curr]
            cx, cy = pts[i_next]
            cr = cross2(ax, ay, bx, by, cx, cy)
            if cr <= eps:
                continue
            blocked = False
            for idx_other in indices:
                if idx_other in (i_prev, i_curr, i_next):
                    continue
                px, py = pts[idx_other]
                if point_in_tri(px, py, ax, ay, bx, by, cx, cy):
                    blocked = True
                    break
            if not blocked:
                tris.append((i_prev, i_curr, i_next))
                indices.pop(k)
                ear_found = True
                break
        if not ear_found:
            if eps > -1e-11:
                eps = -1e-11
            else:
                break

    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))
    if not tris:
        return None
    return pts, tris


def _extrude_polygon_mesh(raw_pts: list[list[float] | tuple[float, float]], height: float) -> trimesh.Trimesh | None:
    """Build a watertight 3D extruded prism centered at z in [-height/2, +height/2] with crisp flat-shaded facets."""
    tri_res = _earclip_triangulate_2d(raw_pts)
    if tri_res is None:
        return None
    pts, tris = tri_res
    n = len(pts)
    hz = max(0.005, float(height)) * 0.5

    # Build unmerged per-face vertices so 90-degree steel flanges, webs & hammerhead caps get crisp CAD normals
    verts: list[list[float]] = []
    faces: list[list[int]] = []

    # Top cap (+Z outward)
    for a, b, c in tris:
        base = len(verts)
        verts.append([pts[a][0], pts[a][1], hz])
        verts.append([pts[b][0], pts[b][1], hz])
        verts.append([pts[c][0], pts[c][1], hz])
        faces.append([base, base + 1, base + 2])

    # Bottom cap (-Z outward)
    for a, b, c in tris:
        base = len(verts)
        verts.append([pts[a][0], pts[a][1], -hz])
        verts.append([pts[c][0], pts[c][1], -hz])
        verts.append([pts[b][0], pts[b][1], -hz])
        faces.append([base, base + 1, base + 2])

    # Side walls (CCW loop -> outward normal (dy, -dx, 0))
    for i in range(n):
        j = (i + 1) % n
        x0, y0 = pts[i]
        x1, y1 = pts[j]
        base = len(verts)
        verts.append([x0, y0, -hz])
        verts.append([x1, y1, -hz])
        verts.append([x1, y1, hz])
        verts.append([x0, y0, hz])
        faces.append([base, base + 1, base + 2])
        faces.append([base, base + 2, base + 3])

    return trimesh.Trimesh(
        vertices=np.asarray(verts, dtype=np.float64),
        faces=np.asarray(faces, dtype=np.int64),
        process=False,
    )


def _apply_rotation_and_center(mesh: trimesh.Trimesh, obj: dict) -> trimesh.Trimesh:
    rot = obj.get("rotation_z_deg", 0.0)
    if "rotation_deg" in obj:
        axes = "rxyz" if (obj.get("metadata") or {}).get("source") == "assistant_supervised_primitive" else "sxyz"
        mesh.apply_transform(trimesh.transformations.euler_matrix(*np.radians(obj["rotation_deg"]), axes=axes))
    elif rot:
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(rot), [0, 0, 1]))
    mesh.apply_translation(obj.get("center", [0.0, 0.0, 0.0]))
    return mesh


def _make_box(obj: dict) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=obj["size"])
    return _apply_rotation_and_center(mesh, obj)


def _make_extrusion(obj: dict) -> trimesh.Trimesh:
    pts = obj.get("footprint_xy")
    height = float(obj.get("height_m") or (obj.get("size") or [1, 1, 1])[2])
    if isinstance(pts, list) and len(pts) >= 3:
        mesh = _extrude_polygon_mesh(pts, height)
        if mesh is not None:
            return _apply_rotation_and_center(mesh, obj)
    return _make_box(obj)


def _make_cylinder(obj: dict, *, sections: int) -> trimesh.Trimesh:
    start = np.array(obj["start"], dtype=float)
    end = np.array(obj["end"], dtype=float)
    if np.allclose(start, end):
        end = start + np.array([0.0, 0.0, 0.05])
    return trimesh.creation.cylinder(radius=float(obj.get("radius_m") or 0.5), segment=np.vstack([start, end]), sections=sections)


def _make_batched_mesh(obj: dict, *, sections: int) -> trimesh.Trimesh | None:
    meta = obj.get("metadata") or {}
    segments = obj.get("segments") or meta.get("batched_segments")
    if not isinstance(segments, list) or not segments:
        return None
    parts: list[trimesh.Trimesh] = []
    seg_sections = max(8, min(sections, 12))
    for seg in segments:
        try:
            if seg.get("kind") == "box":
                parts.append(_make_box(seg))
            else:
                parts.append(_make_cylinder(seg, sections=seg_sections))
        except Exception:
            continue
    if not parts:
        return None
    try:
        return trimesh.util.concatenate(parts)
    except Exception:
        return parts[0]


def _filter_objects(objects: list[dict], quality: str) -> list[dict]:
    if quality != "preview":
        return objects
    filtered = []
    for obj in objects:
        layer = str(obj.get("layer", "")).lower()
        if layer in PREVIEW_SKIP_LAYERS:
            continue
        filtered.append(obj)
    return filtered or objects[: min(8, len(objects))]


def _merge_boxes(meshes: list[trimesh.Trimesh]) -> trimesh.Trimesh | None:
    if len(meshes) < 2:
        return None
    try:
        return trimesh.util.concatenate(meshes)
    except Exception:
        return None


def _resolve_color(obj: dict, quality: str) -> tuple[int, int, int, int]:
    if isinstance(obj.get("rgba"), (list, tuple)) and len(obj["rgba"]) == 4:
        color = tuple(int(c) for c in obj["rgba"])
    else:
        layer = str(obj.get("layer", ""))
        color = LAYER_COLORS.get(layer) or classify_layer(layer).rgba
    if quality == "preview":
        return (color[0], color[1], color[2], min(color[3], 180))
    return color


def _pbr_params_for_object(obj: dict, color: tuple[int, int, int, int]) -> tuple[float, float]:
    """Return (metallicFactor, roughnessFactor) tailored to civil/structural materials."""
    layer = str(obj.get("layer") or "").lower()
    mat_fam = str(obj.get("material_family") or "").lower()
    meta = obj.get("metadata") or {}
    if layer in ("bolts_fasteners", "shear_studs"):
        return (0.88, 0.28)
    if layer in ("steel", "trusses", "bracing", "gusset_plates", "base_plates", "cables", "railings", "lighting") or meta.get("steel_profile") or mat_fam == "steel":
        return (0.82, 0.34)
    if layer in ("rebar_cages", "pt_ducts") or mat_fam == "rebar":
        return (0.72, 0.44)
    if layer in ("glazing", "window") or mat_fam == "glass" or color[3] < 230:
        return (0.15, 0.16)
    if layer in ("asphalt", "road", "excavation", "grading", "backfill", "bedding", "riprap") or mat_fam in ("asphalt", "earth"):
        return (0.0, 0.94)
    return (0.04, 0.86)


def _get_or_create_pbr_material(
    cache: dict[tuple[str, tuple[int, int, int, int]], PBRMaterial],
    obj: dict,
    color: tuple[int, int, int, int],
) -> PBRMaterial:
    layer = str(obj.get("layer") or "structure").lower()
    metallic, roughness = _pbr_params_for_object(obj, color)
    key = (f"{layer}_{metallic:.2f}_{roughness:.2f}", color)
    if key in cache:
        return cache[key]
    alpha = max(0.05, min(1.0, color[3] / 255.0))
    mat = PBRMaterial(
        name=f"Struvo_{layer}_{color[0]:02x}{color[1]:02x}{color[2]:02x}",
        baseColorFactor=[color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha],
        metallicFactor=metallic,
        roughnessFactor=roughness,
        alphaMode="BLEND" if color[3] < 250 else "OPAQUE",
        doubleSided=bool(color[3] < 250),
    )
    cache[key] = mat
    return mat


def _node_bim_extras(obj: dict, tier: str, layer: str) -> dict[str, Any]:
    meta = obj.get("metadata") or {}
    extras: dict[str, Any] = {
        "component_id": str(obj.get("name") or ""),
        "component_name": str(obj.get("component_name") or obj.get("name") or ""),
        "category": layer,
        "structural_tier": tier,
        "material_family": str(obj.get("material_family") or classify_layer(layer).material_family),
    }
    for k in (
        "section_label",
        "steel_profile",
        "steel_area_m2",
        "bolt_count",
        "bolt_dia_mm",
        "bolt_grade",
        "stud_count",
        "fastener_spec",
        "fastener_role",
        "pretension_kn",
        "nut_washer_sets",
        "cable_strands",
        "clamp_screw_count",
    ):
        if meta.get(k) is not None:
            extras[k] = meta[k]
    return extras


def generate_glb(geometry_spec: dict, *, quality: str = "final") -> bytes:
    """Export multi-layer GLB with true extruded profiles, glTF PBR materials, nested 5-tier graph, and BIM extras."""
    sections = 12 if quality == "preview" else 28
    objects = _filter_objects(list(geometry_spec.get("objects", [])), quality)
    scene = trimesh.Scene()
    pier_meshes: list[trimesh.Trimesh] = []
    mat_cache: dict[tuple[str, tuple[int, int, int, int]], PBRMaterial] = {}
    created_tiers: set[str] = set()
    created_layer_groups: set[str] = set()

    for idx, obj in enumerate(objects):
        try:
            mesh = _make_batched_mesh(obj, sections=sections)
            if mesh is None:
                kind = obj.get("kind", "box")
                if kind == "extrusion":
                    mesh = _make_extrusion(obj)
                elif kind == "box":
                    mesh = _make_box(obj)
                else:
                    mesh = _make_cylinder(obj, sections=sections)
        except Exception:
            continue
        mesh.apply_transform(_Z_UP_TO_Y_UP)
        color = _resolve_color(obj, quality)
        layer = str(obj.get("layer") or "misc")
        tier = str(obj.get("structural_tier") or classify_layer(layer).tier)

        if quality == "preview" and layer == "piers":
            pier_meshes.append(mesh)
            continue

        pbr_mat = _get_or_create_pbr_material(mat_cache, obj, color)
        mesh.visual = trimesh.visual.TextureVisuals(material=pbr_mat)

        if tier not in created_tiers:
            scene.graph.update(frame_to=tier, frame_from=scene.graph.base_frame)
            created_tiers.add(tier)
        group_node = f"{tier}/{layer}"
        if group_node not in created_layer_groups:
            scene.graph.update(frame_to=group_node, frame_from=tier)
            created_layer_groups.add(group_node)

        part_id = str(obj.get("name") or f"part_{idx + 1}")
        leaf_node = f"{tier}/{layer}/{part_id}"
        extras = _node_bim_extras(obj, tier, layer)
        mesh.metadata["extras"] = extras
        scene.add_geometry(
            mesh,
            node_name=leaf_node,
            geom_name=f"{leaf_node}_mesh",
            parent_node_name=group_node,
            metadata=extras,
        )

    if quality == "preview" and pier_meshes:
        merged = _merge_boxes(pier_meshes)
        if merged is not None:
            p_col = LAYER_COLORS.get("piers", (150, 150, 158, 255))
            p_mat = _get_or_create_pbr_material(mat_cache, {"layer": "piers", "material_family": "concrete"}, p_col)
            merged.visual = trimesh.visual.TextureVisuals(material=p_mat)
            if "primary_structural_core" not in created_tiers:
                scene.graph.update(frame_to="primary_structural_core", frame_from=scene.graph.base_frame)
            if "primary_structural_core/piers" not in created_layer_groups:
                scene.graph.update(frame_to="primary_structural_core/piers", frame_from="primary_structural_core")
            scene.add_geometry(
                merged,
                node_name="primary_structural_core/piers/merged",
                geom_name="primary_structural_core/piers/merged_mesh",
                parent_node_name="primary_structural_core/piers",
            )

    if len(scene.geometry) == 0:
        fallback = trimesh.creation.box(extents=[1, 1, 1])
        fallback.apply_transform(_Z_UP_TO_Y_UP)
        scene.add_geometry(fallback)
    return scene.export(file_type="glb", include_normals=True)
