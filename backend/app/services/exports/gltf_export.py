"""Build a conceptual multi-layer GLB model from a geometry spec using trimesh."""

from __future__ import annotations

import numpy as np
import trimesh
from shapely.geometry import Polygon

from app.services.design.geometry_utils import LAYER_COLORS
from app.services.design.layer_taxonomy import classify_layer

_Z_UP_TO_Y_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])

PREVIEW_SKIP_LAYERS = {
    "barrier", "barriers", "drains", "drainage", "facade", "manholes",
    "markings", "rebar_cages", "pt_ducts", "lighting",
}


def _apply_rotation_and_center(mesh: trimesh.Trimesh, obj: dict) -> trimesh.Trimesh:
    rot = obj.get("rotation_z_deg", 0.0)
    if "rotation_deg" in obj:
        mesh.apply_transform(trimesh.transformations.euler_matrix(*np.radians(obj["rotation_deg"]), axes="sxyz"))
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
        try:
            poly = Polygon([(float(p[0]), float(p[1])) for p in pts])
            if poly.is_valid and poly.area > 1e-4:
                mesh = trimesh.creation.extrude_polygon(poly, height=height)
                mesh.apply_translation([0.0, 0.0, -height / 2.0])
                return _apply_rotation_and_center(mesh, obj)
        except Exception:
            pass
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
    for seg in segments:
        try:
            if seg.get("kind") == "box":
                parts.append(_make_box(seg))
            else:
                parts.append(_make_cylinder(seg, sections=max(10, min(sections, 18))))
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


def generate_glb(geometry_spec: dict, *, quality: str = "final") -> bytes:
    """Export multi-layer GLB with tier/layer hierarchy and vertex RGBA transparency."""
    sections = 12 if quality == "preview" else 36
    objects = _filter_objects(list(geometry_spec.get("objects", [])), quality)
    scene = trimesh.Scene()
    pier_meshes: list[trimesh.Trimesh] = []

    for obj in objects:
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
        # Vertex RGBA colors preserve alpha transparency (glazing/excavation) without scipy dependency.
        mesh.visual = trimesh.visual.ColorVisuals(mesh, vertex_colors=np.tile(color, (len(mesh.vertices), 1)))
        layer = str(obj.get("layer") or "misc")
        tier = str(obj.get("structural_tier") or classify_layer(layer).tier)
        if quality == "preview" and layer == "piers":
            pier_meshes.append(mesh)
            continue
        node = f"{tier}/{layer}/{obj.get('name', 'part')}"
        scene.add_geometry(mesh, node_name=node, geom_name=node)

    if quality == "preview" and pier_meshes:
        merged = _merge_boxes(pier_meshes)
        if merged is not None:
            merged.visual = trimesh.visual.ColorVisuals(
                merged,
                vertex_colors=np.tile(LAYER_COLORS.get("piers", (150, 150, 158, 255)), (len(merged.vertices), 1)),
            )
            scene.add_geometry(merged, node_name="primary_structural_core/piers/merged", geom_name="primary_structural_core/piers/merged")

    if len(scene.geometry) == 0:
        fallback = trimesh.creation.box(extents=[1, 1, 1])
        fallback.apply_transform(_Z_UP_TO_Y_UP)
        scene.add_geometry(fallback)
    return scene.export(file_type="glb")
