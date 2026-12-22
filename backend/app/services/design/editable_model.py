"""Editable semantic model documents and deterministic revision calculations."""

from __future__ import annotations

from copy import deepcopy
from math import prod, cos, sin, radians, isfinite
import re
from typing import Any
from uuid import uuid4

from app.core.engineering_constants import (
    PCC_DENSITY_KG_M3,
    STEEL_DENSITY_KG_M3,
)
from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_fastener_stress_metrics,
    compute_hardware_volume_and_mass,
    compute_structural_section_properties,
    resolve_effective_profile,
    validate_universal_block,
)
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.iso19650_cde import (
    CDE_SUITABILITY_CODES,
    CDE_VALID_STATES,
    transition_cde_state,
)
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
        univ_cid = (obj.get("universal") or {}).get("identity", {}).get("component_id") if isinstance(obj.get("universal"), dict) else None
        base_id = str(univ_cid) if isinstance(univ_cid, str) and univ_cid.strip() else (re.sub(r"[^a-z0-9]+", "-", f"{layer}-{name}".lower()).strip("-") or f"component-{index + 1}")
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
        if isinstance(obj.get("catalog_id"), str):
            comp_entry["catalog_id"] = obj["catalog_id"]
        if isinstance(obj.get("identity"), dict):
            comp_entry["identity"] = deepcopy(obj["identity"])
        if isinstance(obj.get("universal"), dict):
            comp_entry["universal"] = deepcopy(obj["universal"])
        ensure_component_identity(comp_entry, project_type=getattr(project, "project_type", None), in_place=True)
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
    if document.get("schema_version") not in (1, "1.0", "1"):
        errors.append("schema_version must be 1")
    if not identity(document.get("project_id"), project_id):
        errors.append("document project_id does not match the route")
    if not identity(document.get("scenario_id"), scenario_id):
        errors.append("document scenario_id does not match the route")
    if document.get("project_type") != project_type:
        errors.append("document project_type does not match the project")
    components = document.get("components")
    meta = document.get("metadata") if isinstance(document.get("metadata"), dict) else {}
    pipeline_meta = meta.get("pipeline") if isinstance(meta.get("pipeline"), dict) else {}
    is_concept_stage = pipeline_meta.get("stage") == "concept"
    has_cad_2d_draft = isinstance(meta.get("cad_2d_ref"), dict) and bool(meta["cad_2d_ref"].get("blob_sha256"))
    if not isinstance(components, list) or (not components and not (is_concept_stage or has_cad_2d_draft)):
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
        errors.extend(validate_universal_block(component.get("universal"), label))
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
            layer_rgba = classify_layer(str(common["layer"])).rgba
            hex_col = str(mat_dict.get("color") or "").strip()
            r_c, g_c, b_c = layer_rgba[0], layer_rgba[1], layer_rgba[2]
            has_hex = False
            if len(hex_col) == 7 and hex_col.startswith("#"):
                try:
                    r_c = int(hex_col[1:3], 16)
                    g_c = int(hex_col[3:5], 16)
                    b_c = int(hex_col[5:7], 16)
                    has_hex = True
                except ValueError:
                    has_hex = False
            raw_opacity = mat_dict.get("opacity")
            has_opacity = isinstance(raw_opacity, (int, float)) and not isinstance(raw_opacity, bool)
            alpha_c = (
                max(13, min(255, int(round(float(raw_opacity) * 255.0))))
                if has_opacity
                else layer_rgba[3]
            )
            if has_hex or has_opacity:
                if (r_c, g_c, b_c, alpha_c) != tuple(layer_rgba):
                    common["rgba"] = [r_c, g_c, b_c, alpha_c]
            pbr_pass = {
                k: mat_dict[k]
                for k in ("name", "family", "color", "opacity", "roughness", "metalness")
                if mat_dict.get(k) is not None
            }
            if pbr_pass:
                common["material"] = pbr_pass
        if component.get("structural_tier"):
            common["structural_tier"] = component["structural_tier"]
        if component.get("layer_group"):
            common["layer_group"] = component["layer_group"]
        if component.get("material_family"):
            common["material_family"] = component["material_family"]
        if isinstance(component.get("catalog_id"), str):
            common["catalog_id"] = component["catalog_id"]
        if isinstance(component.get("identity"), dict):
            common["identity"] = deepcopy(component["identity"])
        if isinstance(component.get("metadata"), dict):
            common["metadata"] = deepcopy(component["metadata"])
        if isinstance(component.get("universal"), dict):
            common["universal"] = deepcopy(component["universal"])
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


def native_geometry_spec(document: dict[str, Any]) -> dict[str, Any]:
    from app.services.design.catalog_cad import resolved_document
    doc = resolved_document(document, meshes=True)
    for c in doc["components"]:
        if c.get("universal") and not c.get("geometry"):
            size = c["universal"].get("visualization",{}).get("simplified_proxy",{}).get("size_m")
            c["geometry"] = {"kind":"box","size":size or [1,1,1]}
    spec = document_to_geometry_spec(doc)
    by_id = {c["id"]:c for c in doc["components"] if c.get("universal")}
    for obj in spec["objects"]:
        if obj["name"] in by_id:
            c = by_id[obj["name"]]
            obj["_native_mesh"] = c["_native_mesh"]
            obj["kind"] = "box"
            obj["center"] = c["transform"]["position"]
            obj["rotation_deg"] = c["transform"]["rotation_deg"]
    return spec


def calculate_revision_impact(document: dict[str, Any], jurisdiction: str = "IN") -> dict[str, Any]:
    from app.services.calculations.cost import resolve_revision_impact_rates

    rates = resolve_revision_impact_rates(jurisdiction)
    return _compute_revision_impact_with_rates(document, rates)


def _compute_revision_impact_with_rates(document: dict[str, Any], rates: dict[str, Any]) -> dict[str, Any]:
    quantity_document = {**document, "components": [component for component in document.get("components", []) if (component.get("quantity") or {}).get("included", True)]}
    spec = document_to_geometry_spec(quantity_document)
    concrete = asphalt = excavation = backfill = steel = pipe_length = blinding = timber_m3 = 0.0
    barrier_m = drainage_m = glazing_sqm = cladding_sqm = roofing_sqm = 0.0
    lighting_count = 0
    hardware_count = 0
    hardware_mass_kg = 0.0
    hardware_by_family: dict[str, int] = {}
    rebar_modeled_kg = 0.0
    concrete_with_modeled_rebar: set[str] = set()
    for obj in spec["objects"]:
        univ = obj.get("universal") if isinstance(obj.get("universal"), dict) else None
        if univ:
            u_mat = (univ.get("material") or {}).get("family", "").lower()
            host_cid = (univ.get("connections") or {}).get("host_component_id")
            if u_mat == "rebar" and host_cid:
                concrete_with_modeled_rebar.add(str(host_cid))
    concrete_unmodeled_rebar = 0.0
    for obj in spec["objects"]:
        layer = str(obj.get("layer") or "").lower()
        univ = obj.get("universal") if isinstance(obj.get("universal"), dict) else None
        if univ is not None:
            u_qty = univ.get("quantities") or {}
            u_mat = univ.get("material") or {}
            u_id = univ.get("identity") or {}
            cnt = int(u_qty.get("count") or 1)
            mass_kg = float(u_qty.get("mass_kg") or 0.0)
            fam = str(u_id.get("family") or layer or "hardware")
            mat_fam = str(u_mat.get("family") or obj.get("material_family") or "steel").lower()
            if mat_fam == "rebar":
                rebar_modeled_kg += mass_kg
                hardware_count += cnt
                hardware_by_family[fam] = hardware_by_family.get(fam, 0) + cnt
            elif mat_fam == "concrete":
                vol_m3 = float(u_qty.get("volume_m3") or 0.0)
                if layer == "blinding":
                    blinding += vol_m3
                else:
                    concrete += vol_m3
                    if str(obj.get("name") or "") not in concrete_with_modeled_rebar:
                        concrete_unmodeled_rebar += vol_m3
            elif mat_fam == "earthwork":
                u_geom = univ.get("geometry") or {}
                cut_v = float(u_geom.get("cut_volume_m3") or 0.0)
                fill_v = float(u_geom.get("fill_volume_m3") or 0.0)
                vol_m3 = float(u_qty.get("volume_m3") or 0.0)
                if cut_v > 0:
                    excavation += cut_v
                elif "excav" in layer or "trench" in layer or "cut" in layer:
                    excavation += vol_m3
                if fill_v > 0:
                    backfill += fill_v
                elif layer in {"backfill", "embankment", "bedding", "grading", "shoulder"}:
                    backfill += vol_m3
            elif mat_fam == "timber":
                timber_m3 += float(u_qty.get("volume_m3") or 0.0)
            elif mat_fam == "glazing":
                glazing_sqm += float(u_qty.get("area_m2") or 0.0)
            elif mat_fam == "envelope":
                if "roof" in layer:
                    roofing_sqm += float(u_qty.get("area_m2") or 0.0)
                else:
                    cladding_sqm += float(u_qty.get("area_m2") or 0.0)
            elif mat_fam == "masonry":
                if "finish" in layer or "floor" in layer:
                    cladding_sqm += float(u_qty.get("area_m2") or 0.0)
                else:
                    concrete += 0.0
                    # Net masonry volume already excludes doors & windows
                    concrete_unmodeled_rebar += 0.0
                    hardware_mass_kg += mass_kg
                    hardware_count += cnt
                    hardware_by_family[fam] = hardware_by_family.get(fam, 0) + cnt
            elif str((univ.get("geometry") or {}).get("profile") or "").startswith("mep_"):
                prof_mep = str((univ.get("geometry") or {}).get("profile") or "")
                if prof_mep in ("mep_pipe", "mep_duct_round", "mep_duct_rect", "mep_cable_tray"):
                    pipe_length += float(u_qty.get("length_m") or 0.0)
                if mat_fam == "steel":
                    steel += mass_kg
                hardware_count += cnt
                hardware_mass_kg += mass_kg
                hardware_by_family[fam] = hardware_by_family.get(fam, 0) + cnt
            else:
                hardware_count += cnt
                hardware_mass_kg += mass_kg
                hardware_by_family[fam] = hardware_by_family.get(fam, 0) + cnt
                if mat_fam == "steel":
                    steel += mass_kg
            continue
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
            steel += volume * STEEL_DENSITY_KG_M3 * factor
        elif "pipe" not in layer:
            concrete += volume
            if str(obj.get("name") or "") not in concrete_with_modeled_rebar:
                concrete_unmodeled_rebar += volume
    if rebar_modeled_kg > 0.0 and concrete > 0.0:
        concrete = max(0.0, concrete - (rebar_modeled_kg / STEEL_DENSITY_KG_M3))
    rebar = rebar_modeled_kg + (concrete_unmodeled_rebar * 110.0)
    cement_bags = (concrete + blinding) * 7.2
    total = (
        concrete * float(rates["concrete_m3"])
        + blinding * float(rates["blinding_m3"])
        + asphalt * float(rates["asphalt_m3"])
        + excavation * float(rates["excavation_m3"])
        + backfill * float(rates["backfill_m3"])
        + (steel + rebar) * float(rates["steel_kg"])
        + timber_m3 * float(rates["timber_m3"])
        + pipe_length * float(rates["pipe_m"])
        + drainage_m * float(rates["drainage_m"])
        + barrier_m * float(rates["barrier_m"])
        + glazing_sqm * float(rates["glazing_sqm"])
        + cladding_sqm * float(rates["cladding_sqm"])
        + roofing_sqm * float(rates["roofing_sqm"])
        + lighting_count * float(rates["lighting_nos"])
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
            "hardware_count": hardware_count,
            "hardware_mass_kg": round(hardware_mass_kg, 4),
            "timber_m3": round(timber_m3, 3),
        },
        "hardware_summary": {
            "total_count": hardware_count,
            "total_mass_kg": round(hardware_mass_kg, 4),
            "by_family": hardware_by_family,
        },
        "total_cost_estimate": round(total, 2),
        "currency": str(rates.get("currency") or "INR"),
        "rate_authority": "app.services.calculations.cost",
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
    diff_preview: dict[str, Any] = {}
    if patch:
        try:
            before = calculate_revision_impact(document)
            candidate = apply_component_patch(document, patch)
            after = calculate_revision_impact(candidate)
            bq, aq = before.get("quantities") or {}, after.get("quantities") or {}
            diff_preview = {
                "concrete_m3_delta": round(float(aq.get("concrete_m3", 0.0)) - float(bq.get("concrete_m3", 0.0)), 3),
                "steel_kg_delta": round(float(aq.get("steel_kg", 0.0)) - float(bq.get("steel_kg", 0.0)), 2),
                "rebar_kg_delta": round(float(aq.get("rebar_kg", 0.0)) - float(bq.get("rebar_kg", 0.0)), 2),
                "cost_delta": round(float(after.get("total_cost_estimate", 0.0)) - float(before.get("total_cost_estimate", 0.0)), 2),
                "currency": after.get("currency", "INR"),
                "dependency_sync": (candidate.get("metadata") or {}).get("dependency_sync"),
            }
        except Exception:
            pass
    return {"patch": patch, "warnings": warnings, "preview_id": str(uuid4()), "diff_preview": diff_preview}


_STRUCTURAL_PROFILES = {
    "i_section", "h_section", "c_channel", "l_angle", "t_section", "z_purlin",
    "shs_tube", "rhs_tube", "chs_tube", "tapered_peb", "plate_girder",
    "castellated_beam", "rcc_column", "rcc_beam", "glulam_member", "cable_stay",
}
_FASTENER_PROFILES = {"hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor", "shear_stud"}
_WALL_OPENING_PROFILES = {"door_assembly", "window_assembly", "masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel"}


def _recompute_component_metrics(component: dict[str, Any], patched_keys: set[str]) -> None:
    """Recompute quantities, section properties, and fastener metrics after a manual or AI edit."""
    q_dict = component.get("quantity")
    if isinstance(q_dict, dict) and q_dict.get("included") is False:
        return

    geom = component.get("geometry") or {}
    tf = component.get("transform") or {}
    scale = [float(v) for v in (tf.get("scale") or [1.0, 1.0, 1.0])]
    univ = component.get("universal")

    if isinstance(univ, dict):
        u_geom = univ.setdefault("geometry", {})
        u_mat = univ.setdefault("material", {})
        u_qty = univ.setdefault("quantities", {})
        u_ident = univ.get("identity") or {}
        u_bim = univ.setdefault("bim", {})
        bim_props = u_bim.setdefault("properties", {})

        # Keep geometry.size and universal.geometry aligned when geometry or scale changed without explicit universal override
        if ("geometry" in patched_keys or "transform" in patched_keys) and "universal" not in patched_keys:
            kind = geom.get("kind")
            if kind == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
                sx, sy, sz = (float(geom["size"][i]) * scale[i] for i in range(3))
                u_geom["length_mm"] = round(sx * 1000.0, 2)
                u_geom["width_mm"] = round(sy * 1000.0, 2)
                u_geom["height_mm"] = round(sz * 1000.0, 2)
                if u_geom.get("thickness_mm") is not None:
                    u_geom["thickness_mm"] = round(min(sx, sy) * 1000.0, 2)
            elif kind == "cylinder":
                p0, p1 = geom.get("start") or [0.0, 0.0, 0.0], geom.get("end") or [0.0, 0.0, 1.0]
                cyl_len = max(0.01, sum(((float(p1[i]) - float(p0[i])) * scale[i]) ** 2 for i in range(3)) ** 0.5)
                rad = float(geom.get("radius_m") or 0.25) * max(scale[0], scale[1])
                u_geom["diameter_mm"] = round(rad * 2000.0, 2)
                u_geom["length_mm"] = round(cyl_len * 1000.0, 2)
        elif "universal" in patched_keys and "geometry" not in patched_keys:
            if geom.get("kind") == "box" and u_geom.get("width_mm") and u_geom.get("height_mm"):
                lx = float(u_geom.get("length_mm") or u_geom.get("width_mm") or 1000.0) / 1000.0
                wy = float(u_geom.get("width_mm") or 1000.0) / 1000.0
                hz = float(u_geom.get("height_mm") or u_geom.get("thickness_mm") or 1000.0) / 1000.0
                if str(u_geom.get("profile") or "") not in _FASTENER_PROFILES:
                    geom["size"] = [round(max(0.01, lx), 4), round(max(0.01, wy), 4), round(max(0.01, hz), 4)]

        if "material" in patched_keys and isinstance(component.get("material"), dict):
            mat_in = component["material"]
            if mat_in.get("grade"):
                u_mat["grade"] = str(mat_in["grade"])
            if mat_in.get("density_kg_m3"):
                u_mat["density_kg_m3"] = float(mat_in["density_kg_m3"])

        try:
            ug_meta = UniversalGeometryMeta.model_validate(u_geom)
            density = float(u_mat.get("density_kg_m3") or PCC_DENSITY_KG_M3)
            count = int(u_qty.get("count") or 1)
            lm, am2, vm3, mkg = compute_hardware_volume_and_mass(ug_meta, density, count=count)
            u_qty.update({"length_m": lm, "area_m2": am2, "volume_m3": vm3, "mass_kg": mkg})

            prof = resolve_effective_profile(
                str(u_geom.get("profile") or ""),
                str(u_ident.get("catalog_id") or ""),
                str(u_ident.get("variant") or ""),
            )
            if prof in _STRUCTURAL_PROFILES:
                sec = compute_structural_section_properties(ug_meta)
                bim_props.update({
                    "SectionAreaM2": sec.get("A_m2"),
                    "InertiaIyM4": sec.get("Iy_m4"),
                    "InertiaIzM4": sec.get("Iz_m4"),
                    "TorsionJM4": sec.get("J_m4"),
                })
            elif prof in _FASTENER_PROFILES:
                fmet = compute_fastener_stress_metrics(ug_meta)
                bim_props.update({
                    "TensileStressAreaMm2": fmet.get("tensile_stress_area_mm2"),
                    "ProofLoadKn": fmet.get("proof_load_kn"),
                })
            if vm3 > 0.0:
                base_q = dict(q_dict) if isinstance(q_dict, dict) else {}
                base_q.update({"included": True, "length_m": lm, "area_m2": am2, "volume_m3": vm3, "mass_kg": mkg})
                component["quantity"] = base_q
        except Exception:
            pass
    else:
        kind = geom.get("kind") or "box"
        vol = 0.0
        area = 0.0
        ln = 0.0
        if kind == "box" and isinstance(geom.get("size"), list) and len(geom["size"]) == 3:
            sx, sy, sz = (float(geom["size"][i]) * scale[i] for i in range(3))
            vol, area, ln = sx * sy * sz, sx * sy, max(sx, sy, sz)
        elif kind == "cylinder":
            p0, p1 = geom.get("start") or [0.0, 0.0, 0.0], geom.get("end") or [0.0, 0.0, 1.0]
            ln = max(0.01, sum(((float(p1[i]) - float(p0[i])) * scale[i]) ** 2 for i in range(3)) ** 0.5)
            rad = float(geom.get("radius_m") or 0.25) * max(scale[0], scale[1])
            area = 3.141592653589793 * rad * rad
            vol = area * ln
        elif kind == "extrusion" and geom.get("footprint_xy"):
            ln = float(geom.get("height_m") or (geom.get("size") or [1, 1, 1])[2]) * scale[2]
            area = abs(polygon_area_xy(geom["footprint_xy"])) * scale[0] * scale[1]
            vol = area * ln
        if vol > 0.0:
            mat_fam = str(component.get("material_family") or "concrete").lower()
            dens = STEEL_DENSITY_KG_M3 if mat_fam in ("steel", "rebar") else (2300.0 if mat_fam == "asphalt" else PCC_DENSITY_KG_M3)
            component["quantity"] = {
                "included": True,
                "length_m": round(ln, 4),
                "area_m2": round(area, 4),
                "volume_m3": round(vol, 5),
                "mass_kg": round(vol * dens, 3),
            }


def set_cde_state(
    document: dict[str, Any],
    state: str,
    suitability_code: str | None = None,
    *,
    reviewer: str | None = None,
    open_comments: list[dict[str, Any]] | None = None,
    container_id: str | None = None,
    revision_code: str | None = None,
    national_annex: str | None = None,
    intended_purpose: str | None = None,
    iso12006_2: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Transition ISO 19650 CDE container state (WIP -> Shared -> Submitted -> Published -> Archived)."""
    try:
        return transition_cde_state(
            document,
            state,
            suitability_code=suitability_code,
            open_comments=open_comments,
            actor=reviewer or "system",
            container_id=container_id,
            revision_code=revision_code,
            national_annex=national_annex,
            intended_purpose=intended_purpose,
            iso12006_2=iso12006_2,
        )
    except ValueError as exc:
        raise ModelDocumentError(str(exc)) from exc


def apply_component_patch(document: dict[str, Any], patch: list[dict[str, Any]]) -> dict[str, Any]:
    result = deepcopy(document)
    meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}
    cde_state = str(meta.get("cde_state") or "WIP")
    if cde_state in ("Published", "Archived") or meta.get("cde_locked") is True:
        raise ModelDocumentError(
            f"ISO 19650 CDE container '{cde_state}' is frozen and cannot be patched directly; create a new WIP revision."
        )
    by_id = {c["id"]: c for c in result.get("components") or []}
    patched_ids: set[str] = set()
    geom_changed_ids: set[str] = set()

    for operation in patch:
        component = by_id.get(operation.get("component_id"))
        if not component:
            raise ModelDocumentError(f"Unknown component: {operation.get('component_id')}")
        changes = operation.get("changes") or {}
        if component.get("locked") and any(key not in ("visible", "locked") for key in changes):
            raise ModelDocumentError(f"Locked component cannot be edited: {component['id']}")
        patched_keys: set[str] = set()
        for key in ("visible", "locked", "transform", "material", "geometry", "name", "category", "universal", "quantity"):
            if key in changes:
                component[key] = deepcopy(changes[key])
                patched_keys.add(key)
        patched_ids.add(str(component["id"]))
        if patched_keys & {"transform", "geometry", "material", "universal"}:
            _recompute_component_metrics(component, patched_keys)
            geom_changed_ids.add(str(component["id"]))

    if geom_changed_ids:
        comps = result.get("components") or []
        dep_sync: dict[str, Any] = {"updated_walls": 0, "rebar_synced": 0, "override_conflicts": [], "staled_dependents": []}

        # 1. Propagate door/window/wall area & volume edits
        touches_arch = any(
            str(((c.get("universal") or {}).get("geometry") or {}).get("profile") or "").lower() in _WALL_OPENING_PROFILES
            or str(c.get("category") or "").lower() in ("wall", "door", "window", "glazing", "cladding")
            for c in comps
            if str(c.get("id")) in geom_changed_ids
        )
        if touches_arch:
            from app.services.design.arch_parametric import sync_openings_and_wall_finishes
            arch_res = sync_openings_and_wall_finishes(comps)
            dep_sync["updated_walls"] = arch_res.get("updated_walls", 0)

        # 2. Propagate reinforced host element size/position edits to rebar cages while preserving manual overrides
        rebar_hosts = [
            str(c["id"])
            for c in comps
            if str(c.get("id")) in geom_changed_ids and isinstance((c.get("metadata") or {}).get("detailing_spec"), dict)
        ]
        if rebar_hosts:
            from app.services.design.bbs_and_clash import sync_reinforcement_to_host
            for hid in rebar_hosts:
                r_res = sync_reinforcement_to_host(result, host_component_id=hid)
                result = r_res["document"]
                dep_sync["rebar_synced"] += int(r_res.get("synced_count") or 0)
                dep_sync["override_conflicts"].extend(r_res.get("override_conflicts") or [])

        # 3. Flag non-auto-synced child dependents (fasteners/bearings/plates) referencing a modified parent
        for c in result.get("components") or []:
            cid = str(c.get("id"))
            if cid in geom_changed_ids:
                continue
            parent_ref = c.get("parent_id") or ((c.get("universal") or {}).get("connections") or {}).get("host_component_id")
            if parent_ref and str(parent_ref) in geom_changed_ids:
                if str(c.get("category") or "").lower() not in ("rebar", "pt_tendon", "door", "window"):
                    dep_sync["staled_dependents"].append({"component_id": cid, "parent_id": str(parent_ref)})

        if any(dep_sync[k] for k in ("updated_walls", "rebar_synced", "override_conflicts", "staled_dependents")):
            result.setdefault("metadata", {})["dependency_sync"] = dep_sync

    return result
