"""Editable semantic model documents and deterministic revision calculations."""

from __future__ import annotations

from copy import deepcopy
from math import prod, cos, sin, radians, isfinite
import re
from typing import Any
from uuid import uuid4

from app.services.design.layer_taxonomy import LAYER_SPECS, classify_layer
from app.services.design.parametric_primitives import polygon_area_xy

SUPPORTED_KINDS = {"box", "cylinder", "extrusion", "sweep", "asset_instance", "cad_mesh"}
SUPPORTED_PROJECT_TYPES = {
    "bridge", "flyover", "interchange", "building", "road", "pipeline",
    "dam", "culvert", "retaining_wall", "wastewater", "tunnel", "railway",
    "substation", "solar_farm",
}

LAYER_MATERIALS: dict[str, dict[str, Any]] = {
    **{key: spec.material_dict() for key, spec in LAYER_SPECS.items()},
    "wall": {"name": "Architectural wall", "color": "#E7DFD1", "roughness": 0.8, "metalness": 0.0},
    "door": {"name": "Door", "color": "#93613E", "roughness": 0.7, "metalness": 0.0},
    "window": {"name": "Window", "color": "#78BDCF", "roughness": 0.2, "metalness": 0.15},
    "room": {"name": "Room floor finish", "color": "#CCC3AE", "roughness": 0.8, "metalness": 0.0},
    "pipe": {"name": "Pipeline", "color": "#38BDF8", "roughness": 0.48, "metalness": 0.2},
}


class ModelDocumentError(ValueError):
    pass


def _vec3(value: Any, default: list[float]) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return list(default)
    return [float(value[0]), float(value[1]), float(value[2])]


def geometry_spec_to_document(project: Any, scenario: Any, geometry_spec: dict[str, Any]) -> dict[str, Any]:
    components: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    for index, raw in enumerate(geometry_spec.get("objects") or []):
        obj = deepcopy(raw)
        layer = str(obj.get("layer") or "misc")
        name = str(obj.get("name") or f"Component {index + 1}")
        base_id = re.sub(r"[^a-z0-9]+", "-", f"{layer}-{name}".lower()).strip("-") or f"component-{index + 1}"
        component_id = base_id
        suffix = 2
        while component_id in used_ids:
            component_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(component_id)

        kind = obj.get("kind", "box")
        layer_info = classify_layer(layer)
        if kind == "box":
            geometry = {"kind": "box", "size": _vec3(obj.get("size"), [1, 1, 1])}
            position = _vec3(obj.get("center"), [0, 0, 0])
            rotation = _vec3(obj.get("rotation_deg"), [0.0, 0.0, float(obj.get("rotation_z_deg") or 0)])
        elif kind == "extrusion":
            size = _vec3(obj.get("size"), [1, 1, 1])
            geometry = {"kind": "extrusion", "size": size}
            if isinstance(obj.get("footprint_xy"), list) and len(obj["footprint_xy"]) >= 3:
                geometry["footprint_xy"] = deepcopy(obj["footprint_xy"])
                geometry["height_m"] = float(obj.get("height_m") or size[2])
            position = _vec3(obj.get("center"), [0, 0, 0])
            rotation = _vec3(obj.get("rotation_deg"), [0.0, 0.0, float(obj.get("rotation_z_deg") or 0)])
        else:
            start = _vec3(obj.get("start"), [0, 0, 0])
            end = _vec3(obj.get("end"), [0, 0, 1])
            geometry = {
                "kind": "cylinder",
                "start": start,
                "end": end,
                "radius_m": float(obj.get("radius_m") or 0.5),
            }
            position = [0.0, 0.0, 0.0]
            rotation = [0.0, 0.0, 0.0]
        comp_meta = deepcopy(obj.get("metadata")) if isinstance(obj.get("metadata"), dict) else {}
        if obj.get("parent_id"):
            comp_meta["assembly_parent"] = str(obj["parent_id"])
        included_default = layer_info.quantity_included and kind in {"box", "cylinder", "extrusion"} and layer.lower() not in {"room", "wall", "door", "window"}
        comp_entry: dict[str, Any] = {
            "id": component_id,
            "parent_id": None,
            "name": name,
            "category": layer,
            "structural_tier": str(obj.get("structural_tier") or layer_info.tier),
            "layer_group": str(obj.get("layer_group") or layer_info.group),
            "material_family": str(obj.get("material_family") or layer_info.material_family),
            "visible": True,
            "locked": False,
            "geometry": geometry,
            "transform": {"position": position, "rotation_deg": rotation, "scale": [1.0, 1.0, 1.0]},
            "material": deepcopy(LAYER_MATERIALS.get(layer.lower(), layer_info.material_dict())),
            "quantity": {"included": bool(obj.get("quantity_included", included_default))},
        }
        if comp_meta:
            comp_entry["metadata"] = comp_meta
        components.append(comp_entry)

    doc_meta: dict[str, Any] = {"source": "ai_generate", "frame": "local_enu_meters"}
    if isinstance(geometry_spec.get("layer_breakdown"), dict):
        doc_meta["layer_breakdown"] = deepcopy(geometry_spec["layer_breakdown"])

    return {
        "schema_version": 1,
        "project_id": project.id,
        "scenario_id": scenario.id,
        "project_type": project.project_type,
        "units": "metric",
        "origin": {
            "lng": float(project.origin_lng if project.origin_lng is not None else project.center_lng or 0),
            "lat": float(project.origin_lat if project.origin_lat is not None else project.center_lat or 0),
            "elevation_m": float(project.offset_h_m or 0),
            "heading_deg": 0.0,
        },
        "generator_parameters": deepcopy(scenario.input_parameters_json or {}),
        "components": components,
        "metadata": doc_meta,
        "structural_layout": {"rule_preset": {"min_member_spacing_m": 1.0, "max_slope_percent": 12.0, "min_clearance_m": 3.0, "max_dimension_m": 500.0}, "assumptions": ["Conceptual layout generated from available site and project data."]},
    }


def validate_document(document: dict[str, Any], *, project_id: int, scenario_id: int, project_type: str) -> list[str]:
    errors: list[str] = []
    def vector(value, *, positive=False, upper=None):
        return (isinstance(value, list) and len(value)==3 and
                all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v)
                    and (not positive or v>0) and (upper is None or v<=upper) for v in value))
    def identity(value, expected):
        try:return int(value or 0)==expected
        except (TypeError,ValueError,OverflowError):return False
    if document.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if not identity(document.get("project_id"), project_id):
        errors.append("document project_id does not match the route")
    if not identity(document.get("scenario_id"), scenario_id):
        errors.append("document scenario_id does not match the route")
    if document.get("project_type") != project_type:
        errors.append("document project_type does not match the project")
    components = document.get("components")
    if not isinstance(components, list) or not components:
        errors.append("components must be a non-empty list")
        return errors
    ids: set[str] = set()
    for index, component in enumerate(components):
        label = f"components[{index}]"
        if not isinstance(component,dict):
            errors.append(f'{label} must be an object')
            continue
        component_id = str(component.get("id") or "")
        if not component_id:
            errors.append(f"{label}.id is required")
        elif component_id in ids:
            errors.append(f"duplicate component id: {component_id}")
        ids.add(component_id)
        geometry = component.get("geometry") or {}
        if not isinstance(geometry,dict):
            errors.append(f'{label}.geometry must be an object')
            continue
        kind = geometry.get("kind")
        if kind not in SUPPORTED_KINDS:
            errors.append(f"{label}.geometry.kind is unsupported")
        if kind == "box":
            size = geometry.get("size")
            if not vector(size,positive=True):
                errors.append(f"{label}.geometry.size must contain three finite positive values")
        if kind == "extrusion":
            fp = geometry.get("footprint_xy")
            if fp is not None:
                valid_fp = isinstance(fp, list) and len(fp) >= 3 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in fp)
                hm = geometry.get("height_m", 1.0)
                if not valid_fp or not isinstance(hm, (int, float)) or isinstance(hm, bool) or not isfinite(hm) or hm <= 0:
                    errors.append(f"{label}.geometry extrusion footprint_xy/height_m invalid")
            elif not vector(geometry.get("size"), positive=True):
                errors.append(f"{label}.geometry.size must contain three finite positive values")
        if kind == "cylinder":
            radius=geometry.get('radius_m')
            if not isinstance(radius,(int,float)) or isinstance(radius,bool) or not isfinite(radius) or radius<=0:
                errors.append(f"{label}.geometry.radius_m must be finite and positive")
        transform = component.get("transform") or {}
        if not isinstance(transform,dict):
            errors.append(f'{label}.transform must be an object')
            continue
        for key in ('position','rotation_deg'):
            if not vector(transform.get(key,[0,0,0])):
                errors.append(f'{label}.transform.{key} must contain three finite numbers')
        scale = transform.get("scale", [1, 1, 1])
        if not vector(scale,positive=True,upper=100):
            errors.append(f"{label}.transform.scale must contain values in (0, 100]")
        material=component.get('material') or {}
        if not isinstance(material,dict):
            errors.append(f'{label}.material must be an object')
            continue
        color = str(material.get("color") or "")
        if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            errors.append(f"{label}.material.color must be a six-digit hex color")
    for component in components:
        if not isinstance(component,dict):continue
        parent_id = component.get("parent_id")
        if parent_id and parent_id not in ids:
            errors.append(f"component {component.get('id')} references an unknown parent")
    from app.services.design.platform_attachments import validate_platform_attachments
    if not errors:errors.extend(validate_platform_attachments(document))
    return errors


def document_to_geometry_spec(document: dict[str, Any]) -> dict[str, Any]:
    objects: list[dict[str, Any]] = []
    for component in document.get("components") or []:
        if not component.get("visible", True):
            continue
        geometry = component.get("geometry") or {}
        transform = component.get("transform") or {}
        position = _vec3(transform.get("position"), [0, 0, 0])
        rotation = _vec3(transform.get("rotation_deg"), [0, 0, 0])
        scale = _vec3(transform.get("scale"), [1, 1, 1])
        kind = geometry.get("kind")
        common: dict[str, Any] = {
            "name": component["id"],
            "layer": component.get("category") or "misc",
        }
        comp_display_name = component.get("name")
        if isinstance(comp_display_name, str) and comp_display_name and comp_display_name != component["id"]:
            common["component_name"] = comp_display_name
        mat_dict = component.get("material")
        if isinstance(mat_dict, dict):
            hex_col = str(mat_dict.get("color") or "").strip()
            if len(hex_col) == 7 and hex_col.startswith("#"):
                try:
                    r_c = int(hex_col[1:3], 16)
                    g_c = int(hex_col[3:5], 16)
                    b_c = int(hex_col[5:7], 16)
                    layer_rgba = classify_layer(str(common["layer"])).rgba
                    if (r_c, g_c, b_c) != (layer_rgba[0], layer_rgba[1], layer_rgba[2]):
                        common["rgba"] = [r_c, g_c, b_c, layer_rgba[3]]
                except ValueError:
                    pass
        if component.get("structural_tier"):
            common["structural_tier"] = component["structural_tier"]
        if component.get("layer_group"):
            common["layer_group"] = component["layer_group"]
        if component.get("material_family"):
            common["material_family"] = component["material_family"]
        if isinstance(component.get("metadata"), dict):
            common["metadata"] = deepcopy(component["metadata"])
        if kind == "extrusion" and isinstance(geometry.get("footprint_xy"), list) and len(geometry["footprint_xy"]) >= 3:
            base_size = geometry.get("size") or geometry.get("dimensions") or [1, 1, 1]
            size = [float(base_size[i]) * scale[i] for i in range(3)]
            scaled_fp = [[float(pt[0]) * scale[0], float(pt[1]) * scale[1]] for pt in geometry["footprint_xy"]]
            height_m = float(geometry.get("height_m") or base_size[2]) * scale[2]
            obj: dict[str, Any] = {
                **common,
                "kind": "extrusion",
                "footprint_xy": scaled_fp,
                "height_m": height_m,
                "size": size,
                "center": position,
                "rotation_z_deg": rotation[2],
            }
            if rotation[0] or rotation[1]:
                obj["rotation_deg"] = rotation
            objects.append(obj)
        elif kind in {"box", "extrusion"}:
            base_size = geometry.get("size") or geometry.get("dimensions") or [1, 1, 1]
            size = [float(base_size[i]) * scale[i] for i in range(3)]
            obj={**common, "kind": "box", "size": size, "center": position, "rotation_z_deg": rotation[2]}
            # Preserve the editor XYZ Euler transform; yaw-only specs stay unchanged.
            if rotation[0] or rotation[1]:obj['rotation_deg']=rotation
            objects.append(obj)
        elif kind in {"cylinder", "sweep"}:
            start = _vec3(geometry.get("start"), [0, 0, 0])
            end = _vec3(geometry.get("end"), [0, 0, 1])
            def endpoint(point):
                # Match the editor's XYZ Euler transform (Rx * Ry * Rz).
                x,y,z = [point[i] * scale[i] for i in range(3)]
                rx,ry,rz = [radians(v) for v in rotation]
                x,y = x*cos(rz)-y*sin(rz), x*sin(rz)+y*cos(rz)
                x,z = x*cos(ry)+z*sin(ry), -x*sin(ry)+z*cos(ry)
                y,z = y*cos(rx)-z*sin(rx), y*sin(rx)+z*cos(rx)
                return [x+position[0],y+position[1],z+position[2]]
            objects.append({
                **common,
                "kind": "cylinder",
                "start": endpoint(start),
                "end": endpoint(end),
                "radius_m": float(geometry.get("radius_m") or 0.5) * max(scale[0], scale[1]),
            })
        # asset_instance is intentionally reference-only and is not included in calculated quantities.
    return {"frame": "local_meters", "objects": objects}


def calculate_revision_impact(document: dict[str, Any]) -> dict[str, Any]:
    quantity_document = {**document, "components": [component for component in document.get("components", []) if (component.get("quantity") or {}).get("included", True)]}
    spec = document_to_geometry_spec(quantity_document)
    concrete = asphalt = excavation = backfill = steel = pipe_length = blinding = 0.0
    barrier_m = drainage_m = glazing_sqm = cladding_sqm = roofing_sqm = 0.0
    lighting_count = 0
    for obj in spec["objects"]:
        layer = str(obj.get("layer") or "").lower()
        if layer in {"room", "wall", "door", "window", "rebar_cages", "pt_ducts", "expansion_joints", "markings"}:
            continue
        kind = obj["kind"]
        if kind == "extrusion" and obj.get("footprint_xy"):
            volume = polygon_area_xy(obj["footprint_xy"]) * float(obj.get("height_m") or obj.get("size", [1, 1, 1])[2])
            size = obj.get("size") or [1.0, 1.0, float(obj.get("height_m") or 1.0)]
        elif kind in {"box", "extrusion"}:
            size = obj["size"]
            volume = prod(float(v) for v in size)
        else:
            start, end = obj["start"], obj["end"]
            length = sum((float(end[i]) - float(start[i])) ** 2 for i in range(3)) ** 0.5
            volume = 3.141592653589793 * float(obj["radius_m"]) ** 2 * length
            size = [length, float(obj["radius_m"]) * 2, float(obj["radius_m"]) * 2]
            if "pipe" in layer:
                pipe_length += length

        if "excav" in layer or "trench" in layer:
            excavation += volume
        elif layer in {"backfill", "bedding", "grading", "shoulder"}:
            backfill += volume
        elif layer == "blinding":
            blinding += volume
        elif "road" in layer or "asphalt" in layer or "pavement" in layer:
            asphalt += volume
        elif layer in {"barrier", "barriers"}:
            barrier_m += float(size[0])
            concrete += volume * 0.65
        elif layer in {"glazing", "facade"}:
            glazing_sqm += max(float(size[0]), float(size[1])) * float(size[2])
        elif layer == "cladding":
            cladding_sqm += max(float(size[0]), float(size[1])) * float(size[2])
        elif layer == "roofing":
            roofing_sqm += float(size[0]) * float(size[1])
        elif layer == "drainage":
            drainage_m += float(size[0]) if kind == "box" else sum((float(obj["end"][i]) - float(obj["start"][i])) ** 2 for i in range(3)) ** 0.5
        elif layer == "lighting":
            if "pole" in str(obj.get("name") or ""):
                lighting_count += 1
        elif classify_layer(layer).material_family == "steel" or "steel" in layer or "truss" in layer or "arch" in layer or "girder" in layer:
            factor = 0.12 if kind in {"box", "extrusion"} else (0.75 if layer == "cables" else 0.18)
            steel += volume * 7850 * factor
        elif "pipe" not in layer:
            concrete += volume
    rebar = concrete * 110
    cement_bags = (concrete + blinding) * 7.2
    total = (
        concrete * 8500
        + blinding * 5200
        + asphalt * 11000
        + excavation * 250
        + backfill * 180
        + (steel + rebar) * 75
        + pipe_length * 2200
        + drainage_m * 650
        + barrier_m * 2800
        + glazing_sqm * 5400
        + cladding_sqm * 3200
        + roofing_sqm * 1450
        + lighting_count * 22000
    )
    return {
        "quantities": {
            "concrete_m3": round(concrete, 3), "cement_bags": round(cement_bags, 1),
            "steel_kg": round(steel, 1), "rebar_kg": round(rebar, 1),
            "excavation_m3": round(excavation, 3), "backfill_m3": round(backfill, 3),
            "formwork_sqm": round(concrete ** (2 / 3) * 6 if concrete else 0, 2),
            "asphalt_m3": round(asphalt, 3), "pipe_length_m": round(pipe_length, 2),
            "pipe_diameter_mm": 600 if pipe_length > 0 else 0.0,
        },
        "layer_quantities": {
            "blinding_m3": round(blinding, 3),
            "barrier_m": round(barrier_m, 1),
            "drainage_m": round(drainage_m, 1),
            "glazing_sqm": round(glazing_sqm, 1),
            "cladding_sqm": round(cladding_sqm, 1),
            "roofing_sqm": round(roofing_sqm, 1),
            "lighting_count": lighting_count,
        },
        "total_cost_estimate": round(total, 2),
        "currency": "INR",
    }


def build_ai_edit_preview(document: dict[str, Any], prompt: str) -> dict[str, Any]:
    """Return a safe deterministic patch preview; never executes model-supplied code."""
    prompt_l = prompt.lower().strip()
    components = document.get("components") or []
    targets = [c for c in components if str(c.get("category", "")).lower() in prompt_l or str(c.get("name", "")).lower() in prompt_l]
    if not targets:
        targets = components[:1]
    patch: list[dict[str, Any]] = []
    warnings: list[str] = []
    number_match = re.search(r"(-?\d+(?:\.\d+)?)", prompt_l)
    value = float(number_match.group(1)) if number_match else None
    for component in targets:
        cid = component["id"]
        if component.get("locked") and not ("hide" in prompt_l or "show" in prompt_l):
            warnings.append(f"{component.get('name', cid)} is locked. Unlock it before editing.")
            continue
        if "hide" in prompt_l:
            patch.append({"component_id": cid, "changes": {"visible": False}})
        elif "show" in prompt_l:
            patch.append({"component_id": cid, "changes": {"visible": True}})
        elif "move" in prompt_l or "raise" in prompt_l or "lower" in prompt_l:
            pos = list((component.get("transform") or {}).get("position", [0, 0, 0]))
            amount = value if value is not None else 1.0
            pos[2] += -abs(amount) if "lower" in prompt_l else amount
            patch.append({"component_id": cid, "changes": {"transform": {**component["transform"], "position": pos}}})
        elif "scale" in prompt_l or "larger" in prompt_l or "smaller" in prompt_l:
            factor = (value / 100.0 if value and value > 10 else value) or (0.9 if "smaller" in prompt_l else 1.1)
            scale = [round(float(v) * factor, 4) for v in component["transform"]["scale"]]
            patch.append({"component_id": cid, "changes": {"transform": {**component["transform"], "scale": scale}}})
        else:
            warnings.append("Describe a move, raise, lower, scale, hide, or show operation with a component name or category.")
    return {"patch": patch, "warnings": warnings, "preview_id": str(uuid4())}


def apply_component_patch(document: dict[str, Any], patch: list[dict[str, Any]]) -> dict[str, Any]:
    result = deepcopy(document)
    by_id = {c["id"]: c for c in result.get("components") or []}
    for operation in patch:
        component = by_id.get(operation.get("component_id"))
        if not component:
            raise ModelDocumentError(f"Unknown component: {operation.get('component_id')}")
        changes = operation.get("changes") or {}
        if component.get("locked") and any(key not in ("visible", "locked") for key in changes):
            raise ModelDocumentError(f"Locked component cannot be edited: {component['id']}")
        for key in ("visible", "locked", "transform", "material", "geometry", "name", "category"):
            if key in changes:
                component[key] = deepcopy(changes[key])
    return result
