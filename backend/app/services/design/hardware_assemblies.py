"""Parametric micro-hardware assembly, array & variant replacement generators (Plan 01 §1.3-1.4).

Generates editable, individually inspectable multi-part bolted plate assemblies
(connecting steel plate + hex bolts + top/bottom flat washers + hex nuts)
with deterministic component identities so save, reopen, manual modification,
and parameterized regeneration remain consistent and traceable.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, Field

from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
)
from app.services.design.hardware_catalog import (
    build_hardware_component,
    get_hardware_catalog_map,
)


class BoltedPlateAssemblySpec(BaseModel):
    """Parametric specification for a bolted plate connection assembly."""

    assembly_id: str = "asm-bolted-plate-01"
    name: str = "Bolted Connection Plate Assembly"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    plate_catalog_id: str = "hw.plate.structural"
    plate_variant_id: str = "300x300x16-2x2"
    bolt_catalog_id: str = "hw.bolt.hsfg_hex"
    bolt_variant_id: str = "M20x70-10.9"
    washer_catalog_id: str = "hw.washer.structural_flat"
    washer_variant_id: str | None = None
    nut_catalog_id: str = "hw.nut.hex_std"
    nut_variant_id: str | None = None
    include_top_washer: bool = True
    include_bottom_washer: bool = True
    include_nut: bool = True
    rows: int | None = None
    cols: int | None = None
    pitch_x_mm: float | None = None
    pitch_y_mm: float | None = None
    custom_plate_dimensions: dict[str, Any] | None = None
    custom_bolt_dimensions: dict[str, Any] | None = None
    custom_material: dict[str, Any] | None = None
    custom_note: str | None = None
    host_component_id: str | None = None
    requested_lod: int = Field(default=400, ge=100, le=500)


class HardwareArraySpec(BaseModel):
    """Linear or rectangular array generator for any catalog hardware item."""

    array_id: str = "arr-hardware-01"
    catalog_id: str
    variant_id: str | None = None
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rows: int = Field(default=1, ge=1, le=20)
    cols: int = Field(default=4, ge=1, le=20)
    spacing_x_m: float = 0.15
    spacing_y_m: float = 0.15
    centered: bool = True
    custom_dimensions: dict[str, Any] | None = None
    custom_material: dict[str, Any] | None = None
    custom_note: str | None = None
    host_component_id: str | None = None
    assembly_id: str | None = None
    requested_lod: int = Field(default=400, ge=100, le=500)


def _rotate_xyz_deg(point: tuple[float, float, float], rot_deg: tuple[float, float, float]) -> tuple[float, float, float]:
    """Rotate a 3D point by intrinsic XYZ Euler angles (degrees)."""
    x, y, z = point
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    # Rx
    y1 = y * cx - z * sx
    z1 = y * sx + z * cx
    x1 = x
    # Ry
    x2 = x1 * cy + z1 * sy
    z2 = -x1 * sy + z1 * cy
    y2 = y1
    # Rz
    x3 = x2 * cz - y2 * sz
    y3 = x2 * sz + y2 * cz
    z3 = z2
    return (round(x3, 6), round(y3, 6), round(z3, 6))


def _translate_local(
    origin: tuple[float, float, float],
    local_offset: tuple[float, float, float],
    rotation_deg: tuple[float, float, float],
) -> tuple[float, float, float]:
    rx, ry, rz = _rotate_xyz_deg(local_offset, rotation_deg)
    return (
        round(origin[0] + rx, 6),
        round(origin[1] + ry, 6),
        round(origin[2] + rz, 6),
    )


def _match_diameter_variant(catalog_id: str, diameter_mm: float | None, requested: str | None) -> str | None:
    if requested:
        return requested
    if diameter_mm is None:
        return None
    catalog = get_hardware_catalog_map()
    entry = catalog.get(catalog_id)
    if not entry:
        return None
    best_id: str | None = None
    best_diff = 1e9
    for v in entry["variants"]:
        vd = v.get("diameter_mm") or v.get("inner_diameter_mm")
        if vd is None:
            continue
        # For flat washers inner_diameter_mm is ~d+1..2mm, check exact outer/inner match via M{int(d)} prefix too
        vid = str(v["variant_id"])
        target_prefix = f"M{int(round(diameter_mm))}"
        if vid == target_prefix or vid.startswith(f"{target_prefix}-"):
            return vid
        diff = abs(float(vd) - float(diameter_mm))
        if diff < best_diff:
            best_diff = diff
            best_id = vid
    return best_id


def generate_bolted_plate_assembly(spec: BoltedPlateAssemblySpec) -> dict[str, Any]:
    """Generate a coordinated Plate + Bolt + Top/Bottom Washer + Hex Nut assembly."""
    assembly_id = spec.assembly_id
    custom_plate = deepcopy(spec.custom_plate_dimensions or {})
    if spec.rows is not None:
        custom_plate["hole_rows"] = spec.rows
    if spec.cols is not None:
        custom_plate["hole_cols"] = spec.cols
    if spec.pitch_x_mm is not None:
        custom_plate["pitch_x_mm"] = spec.pitch_x_mm
    if spec.pitch_y_mm is not None:
        custom_plate["pitch_y_mm"] = spec.pitch_y_mm

    plate_id = f"{assembly_id}:plate"
    plate_comp = build_hardware_component(
        spec.plate_catalog_id,
        component_id=plate_id,
        variant_id=spec.plate_variant_id,
        position_m=spec.origin_m,
        rotation_deg=spec.rotation_deg,
        custom_dimensions=custom_plate or None,
        custom_material=spec.custom_material,
        custom_note=spec.custom_note,
        host_component_id=spec.host_component_id,
        assembly_id=assembly_id,
        assembly_role="plate",
        name_override=f"{spec.name} Plate ({spec.plate_variant_id})",
        requested_lod=spec.requested_lod,
    )
    plate_geom = plate_comp["universal"]["geometry"]
    plate_t_m = float(plate_geom.get("thickness_mm") or 16.0) / 1000.0
    plate_w_mm = float(plate_geom.get("width_mm") or 300.0)
    plate_h_mm = float(plate_geom.get("height_mm") or 300.0)
    rows = max(1, int(plate_geom.get("hole_rows") or spec.rows or 2))
    cols = max(1, int(plate_geom.get("hole_cols") or spec.cols or 2))
    px_m = float(plate_geom.get("pitch_x_mm") or (plate_w_mm * 0.6)) / 1000.0
    py_m = float(plate_geom.get("pitch_y_mm") or (plate_h_mm * 0.6)) / 1000.0

    # Store full recipe in plate metadata so regeneration can rebuild deterministically
    plate_comp["metadata"]["assembly_spec"] = spec.model_dump(mode="json")

    # Determine bolt dimensions & matched washer/nut variants
    probe_bolt = build_hardware_component(
        spec.bolt_catalog_id,
        component_id=f"{assembly_id}:bolt-probe",
        variant_id=spec.bolt_variant_id,
        custom_dimensions=spec.custom_bolt_dimensions,
        custom_material=spec.custom_material,
    )
    bolt_geom = probe_bolt["universal"]["geometry"]
    bolt_dia_mm = float(bolt_geom.get("diameter_mm") or 20.0)
    bolt_len_m = float(bolt_geom.get("length_mm") or 70.0) / 1000.0

    washer_variant = _match_diameter_variant(spec.washer_catalog_id, bolt_dia_mm, spec.washer_variant_id)
    nut_variant = _match_diameter_variant(spec.nut_catalog_id, bolt_dia_mm, spec.nut_variant_id)

    washer_probe = build_hardware_component(
        spec.washer_catalog_id,
        component_id=f"{assembly_id}:washer-probe",
        variant_id=washer_variant,
        custom_material=spec.custom_material,
    )
    washer_t_m = float(washer_probe["universal"]["geometry"].get("thickness_mm") or 4.0) / 1000.0

    nut_probe = build_hardware_component(
        spec.nut_catalog_id,
        component_id=f"{assembly_id}:nut-probe",
        variant_id=nut_variant,
        custom_material=spec.custom_material,
    )
    nut_h_m = float(
        nut_probe["universal"]["geometry"].get("nut_height_mm")
        or nut_probe["universal"]["geometry"].get("thickness_mm")
        or 18.0
    ) / 1000.0

    top_face_z = plate_t_m * 0.5
    bot_face_z = -plate_t_m * 0.5
    top_bearing_z = top_face_z + (washer_t_m if spec.include_top_washer else 0.0)
    bot_bearing_z = bot_face_z - (washer_t_m if spec.include_bottom_washer else 0.0)
    bolt_center_z = top_bearing_z - bolt_len_m * 0.5
    top_washer_z = top_face_z + washer_t_m * 0.5
    bot_washer_z = bot_face_z - washer_t_m * 0.5
    nut_center_z = bot_bearing_z - nut_h_m * 0.5

    components: list[dict[str, Any]] = [plate_comp]
    counts: dict[str, int] = {"plate": 1, "bolt": 0, "washer": 0, "nut": 0}

    for r in range(rows):
        for c in range(cols):
            ox = (c - (cols - 1) / 2.0) * px_m
            oy = (r - (rows - 1) / 2.0) * py_m
            tag = f"r{r + 1}c{c + 1}"
            hole_top_snap = f"hole-{tag}-top"
            hole_bot_snap = f"hole-{tag}-bot"

            bolt_id = f"{assembly_id}:bolt-{tag}"
            bolt_comp = build_hardware_component(
                spec.bolt_catalog_id,
                component_id=bolt_id,
                variant_id=spec.bolt_variant_id,
                position_m=_translate_local(spec.origin_m, (ox, oy, bolt_center_z), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                custom_dimensions=spec.custom_bolt_dimensions,
                custom_material=spec.custom_material,
                custom_note=spec.custom_note,
                host_component_id=plate_id,
                assembly_id=assembly_id,
                assembly_role="bolt",
                parent_id=plate_id,
                name_override=f"Bolt {tag.upper()} ({spec.bolt_variant_id})",
                requested_lod=spec.requested_lod,
            )
            bolt_comp["universal"]["connections"]["constraints"] = [
                {
                    "constraint_type": "bolt_hole",
                    "target_component_id": plate_id,
                    "target_snap_id": hole_top_snap,
                    "local_snap_id": "bearing-plane",
                    "offset_m": [0.0, 0.0, 0.0],
                }
            ]
            components.append(bolt_comp)
            counts["bolt"] += 1

            if spec.include_top_washer:
                w_top_id = f"{assembly_id}:washer-top-{tag}"
                w_top = build_hardware_component(
                    spec.washer_catalog_id,
                    component_id=w_top_id,
                    variant_id=washer_variant,
                    position_m=_translate_local(spec.origin_m, (ox, oy, top_washer_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    custom_material=spec.custom_material,
                    host_component_id=bolt_id,
                    assembly_id=assembly_id,
                    assembly_role="washer_top",
                    parent_id=plate_id,
                    name_override=f"Top Washer {tag.upper()} ({washer_variant})",
                    requested_lod=spec.requested_lod,
                )
                w_top["universal"]["connections"]["constraints"] = [
                    {
                        "constraint_type": "mate_plane",
                        "target_component_id": plate_id,
                        "target_snap_id": hole_top_snap,
                        "local_snap_id": "mate-bottom",
                        "offset_m": [0.0, 0.0, 0.0],
                    }
                ]
                components.append(w_top)
                counts["washer"] += 1

            if spec.include_bottom_washer:
                w_bot_id = f"{assembly_id}:washer-bot-{tag}"
                w_bot = build_hardware_component(
                    spec.washer_catalog_id,
                    component_id=w_bot_id,
                    variant_id=washer_variant,
                    position_m=_translate_local(spec.origin_m, (ox, oy, bot_washer_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    custom_material=spec.custom_material,
                    host_component_id=bolt_id,
                    assembly_id=assembly_id,
                    assembly_role="washer_bottom",
                    parent_id=plate_id,
                    name_override=f"Bottom Washer {tag.upper()} ({washer_variant})",
                    requested_lod=spec.requested_lod,
                )
                w_bot["universal"]["connections"]["constraints"] = [
                    {
                        "constraint_type": "mate_plane",
                        "target_component_id": plate_id,
                        "target_snap_id": hole_bot_snap,
                        "local_snap_id": "mate-top",
                        "offset_m": [0.0, 0.0, 0.0],
                    }
                ]
                components.append(w_bot)
                counts["washer"] += 1

            if spec.include_nut:
                nut_id = f"{assembly_id}:nut-{tag}"
                nut_comp = build_hardware_component(
                    spec.nut_catalog_id,
                    component_id=nut_id,
                    variant_id=nut_variant,
                    position_m=_translate_local(spec.origin_m, (ox, oy, nut_center_z), spec.rotation_deg),
                    rotation_deg=spec.rotation_deg,
                    custom_material=spec.custom_material,
                    host_component_id=bolt_id,
                    assembly_id=assembly_id,
                    assembly_role="nut",
                    parent_id=plate_id,
                    name_override=f"Hex Nut {tag.upper()} ({nut_variant})",
                    requested_lod=spec.requested_lod,
                )
                nut_comp["universal"]["connections"]["constraints"] = [
                    {
                        "constraint_type": "mate_plane",
                        "target_component_id": bolt_id,
                        "target_snap_id": "shank-tip",
                        "local_snap_id": "mate-top",
                        "offset_m": [0.0, 0.0, 0.0],
                    }
                ]
                components.append(nut_comp)
                counts["nut"] += 1

    total_mass_kg = round(
        sum(float(c["universal"]["quantities"]["mass_kg"]) for c in components),
        4,
    )
    return {
        "assembly_id": assembly_id,
        "spec": spec.model_dump(mode="json"),
        "components": components,
        "summary": {
            "total_components": len(components),
            "counts": counts,
            "total_mass_kg": total_mass_kg,
            "bolt_grid": f"{rows}x{cols}",
            "washer_variant": washer_variant,
            "nut_variant": nut_variant,
        },
    }


def generate_hardware_array(spec: HardwareArraySpec) -> list[dict[str, Any]]:
    """Generate a rectangular/linear array of any catalog hardware item."""
    items: list[dict[str, Any]] = []
    for r in range(spec.rows):
        for c in range(spec.cols):
            ox = ((c - (spec.cols - 1) / 2.0) if spec.centered else c) * spec.spacing_x_m
            oy = ((r - (spec.rows - 1) / 2.0) if spec.centered else r) * spec.spacing_y_m
            comp_id = f"{spec.array_id}:r{r + 1}c{c + 1}"
            comp = build_hardware_component(
                spec.catalog_id,
                component_id=comp_id,
                variant_id=spec.variant_id,
                position_m=_translate_local(spec.origin_m, (ox, oy, 0.0), spec.rotation_deg),
                rotation_deg=spec.rotation_deg,
                custom_dimensions=spec.custom_dimensions,
                custom_material=spec.custom_material,
                custom_note=spec.custom_note,
                host_component_id=spec.host_component_id,
                assembly_id=spec.assembly_id or spec.array_id,
                assembly_role="array_member",
                requested_lod=spec.requested_lod,
            )
            items.append(comp)
    return items


def replace_component_variant(
    component: dict[str, Any],
    *,
    new_variant_id: str | None = None,
    new_catalog_id: str | None = None,
    custom_dimensions: dict[str, Any] | None = None,
    custom_material: dict[str, Any] | None = None,
    custom_note: str | None = None,
) -> dict[str, Any]:
    """Replace a universal hardware component's variant/dimensions while preserving identity & placement."""
    univ = component.get("universal") or {}
    identity = univ.get("identity") or {}
    meta = component.get("metadata") or {}
    catalog_id = new_catalog_id or identity.get("catalog_id") or meta.get("catalog_id")
    if not catalog_id:
        raise ValueError("Component does not have a hardware catalog_id")

    variant_id = new_variant_id or identity.get("variant") or meta.get("variant_id")
    transform = component.get("transform") or {}
    pos = tuple(float(v) for v in (transform.get("position") or [0.0, 0.0, 0.0])[:3])
    rot = tuple(float(v) for v in (transform.get("rotation_deg") or [0.0, 0.0, 0.0])[:3])
    const = univ.get("construction") or {}
    conn = univ.get("connections") or {}
    bim = univ.get("bim") or {}

    rebuilt = build_hardware_component(
        catalog_id,
        component_id=component["id"],
        variant_id=variant_id,
        position_m=(pos[0], pos[1], pos[2]),
        rotation_deg=(rot[0], rot[1], rot[2]),
        custom_dimensions=custom_dimensions,
        custom_material=custom_material,
        custom_note=custom_note,
        host_component_id=conn.get("host_component_id"),
        assembly_id=const.get("assembly_id"),
        assembly_role=const.get("assembly_role"),
        parent_id=component.get("parent_id"),
        count=int((univ.get("quantities") or {}).get("count") or 1),
        requested_lod=int(bim.get("requested_lod") or 400),
    )
    rebuilt["universal"]["identity"]["revision"] = int(identity.get("revision") or 1) + 1
    if conn.get("constraints"):
        rebuilt["universal"]["connections"]["constraints"] = deepcopy(conn["constraints"])
    if meta.get("assembly_spec"):
        rebuilt["metadata"]["assembly_spec"] = deepcopy(meta["assembly_spec"])
    return rebuilt


def recalculate_component_universal_quantities(component: dict[str, Any]) -> dict[str, Any]:
    """Recompute volume, mass, and length/area on an edited universal component."""
    comp = deepcopy(component)
    univ_raw = comp.get("universal")
    if not isinstance(univ_raw, dict):
        return comp
    univ = UniversalComponentProperties.model_validate(univ_raw)
    length_m, area_m2, volume_m3, mass_kg = compute_hardware_volume_and_mass(
        univ.geometry,
        univ.material.density_kg_m3,
        count=univ.quantities.count,
    )
    univ.quantities.length_m = length_m
    univ.quantities.area_m2 = area_m2
    univ.quantities.volume_m3 = volume_m3
    univ.quantities.mass_kg = mass_kg
    comp["universal"] = univ.model_dump(mode="json")
    return comp


def _component_zone_id(comp: dict[str, Any]) -> str:
    meta = comp.get("metadata") or {}
    u_ident = (comp.get("universal") or {}).get("identity") or {}
    return str(meta.get("mega_zone_id") or meta.get("zone_id") or u_ident.get("zone_id") or "default")


def _apply_local_overrides(item: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(overrides, dict) or not overrides:
        return item
    out = deepcopy(item)
    if overrides.get("variant_id"):
        out = replace_component_variant(
            out,
            new_variant_id=str(overrides["variant_id"]),
            custom_dimensions=overrides.get("custom_dimensions") if isinstance(overrides.get("custom_dimensions"), dict) else None,
            custom_material=overrides.get("custom_material") if isinstance(overrides.get("custom_material"), dict) else None,
            custom_note=str(overrides["custom_note"]) if overrides.get("custom_note") is not None else None,
        )
    if isinstance(overrides.get("transform"), dict):
        tr = out.setdefault("transform", {})
        for k in ("position", "rotation_deg", "scale"):
            if k in overrides["transform"]:
                tr[k] = deepcopy(overrides["transform"][k])
        pl = (out.get("universal") or {}).get("placement")
        if isinstance(pl, dict):
            if "position" in overrides["transform"]:
                pl["position_m"] = tuple(float(v) for v in overrides["transform"]["position"][:3])
            if "rotation_deg" in overrides["transform"]:
                pl["rotation_deg"] = tuple(float(v) for v in overrides["transform"]["rotation_deg"][:3])
            if "scale" in overrides["transform"]:
                pl["scale"] = tuple(float(v) for v in overrides["transform"]["scale"][:3])
    if isinstance(overrides.get("material"), dict):
        mat = out.setdefault("material", {})
        mat.update(deepcopy(overrides["material"]))
        u_mat = (out.get("universal") or {}).get("material")
        if isinstance(u_mat, dict):
            for k in ("grade", "standard", "finish", "density_kg_m3"):
                if k in overrides["material"]:
                    u_mat[k] = overrides["material"][k]
        if "color" in overrides["material"]:
            u_vis = (out.get("universal") or {}).setdefault("visualization", {})
            if isinstance(u_vis, dict):
                u_vis.setdefault("appearance", {})["color"] = overrides["material"]["color"]
    for scalar_k in ("locked", "visible", "name"):
        if scalar_k in overrides:
            out[scalar_k] = overrides[scalar_k]
    if overrides.get("custom_note") is not None:
        u_geom = (out.get("universal") or {}).get("geometry")
        if isinstance(u_geom, dict):
            u_geom["custom_note"] = str(overrides["custom_note"])
    out.setdefault("metadata", {})["local_overrides"] = deepcopy(overrides)
    return out


def regenerate_hardware_assemblies(document: dict[str, Any]) -> dict[str, Any]:
    """Regenerate all bolted plate assemblies inside an editable document.

    Keys assembly groups by `(zone_id, assembly_id, plate_id)` so identically named
    assemblies in different zones never collide, and preserves `local_overrides`
    on plates and child fasteners across regeneration.
    """
    doc = deepcopy(document)
    components = list(doc.get("components") or [])
    assembly_plates: dict[tuple[str, str, str], dict[str, Any]] = {}
    existing_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for comp in components:
        meta = comp.get("metadata") or {}
        univ_const = (comp.get("universal") or {}).get("construction") or {}
        asm_id = meta.get("assembly_id") or univ_const.get("assembly_id")
        if not asm_id:
            continue
        zone_id = _component_zone_id(comp)
        comp_id = str(comp.get("id") or "")
        existing_by_key[(zone_id, str(asm_id), comp_id)] = comp
        role = meta.get("assembly_role") or univ_const.get("assembly_role")
        if role == "plate" and isinstance(meta.get("assembly_spec"), dict):
            assembly_plates[(zone_id, str(asm_id), comp_id)] = comp

    if not assembly_plates:
        return doc

    regenerated_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    plate_key_by_member: dict[tuple[str, str, str], tuple[str, str, str]] = {}
    for asm_key, plate_comp in assembly_plates.items():
        zone_id, asm_id, plate_id = asm_key
        spec_dict = deepcopy(plate_comp["metadata"]["assembly_spec"])
        # Adopt any manual transform/geometry edits made directly on the plate
        transform = plate_comp.get("transform") or {}
        if isinstance(transform.get("position"), list) and len(transform["position"]) >= 3:
            spec_dict["origin_m"] = tuple(float(v) for v in transform["position"][:3])
        if isinstance(transform.get("rotation_deg"), list) and len(transform["rotation_deg"]) >= 3:
            spec_dict["rotation_deg"] = tuple(float(v) for v in transform["rotation_deg"][:3])
        plate_univ = plate_comp.get("universal") or {}
        plate_geom = plate_univ.get("geometry") or {}
        if plate_geom.get("dimension_source") == "custom":
            custom_dims: dict[str, Any] = {}
            for k in ("width_mm", "height_mm", "thickness_mm", "hole_dia_mm", "hole_rows", "hole_cols", "pitch_x_mm", "pitch_y_mm"):
                if plate_geom.get(k) is not None:
                    custom_dims[k] = plate_geom[k]
            spec_dict["custom_plate_dimensions"] = custom_dims
            spec_dict["rows"] = plate_geom.get("hole_rows", spec_dict.get("rows"))
            spec_dict["cols"] = plate_geom.get("hole_cols", spec_dict.get("cols"))
        if (plate_univ.get("identity") or {}).get("variant"):
            spec_dict["plate_variant_id"] = plate_univ["identity"]["variant"]

        spec = BoltedPlateAssemblySpec.model_validate(spec_dict)
        result = generate_bolted_plate_assembly(spec)

        raw_plate_id = f"{spec.assembly_id}:plate"
        id_remap: dict[str, str] = {}
        if plate_id and plate_id != raw_plate_id:
            if plate_id.endswith(raw_plate_id):
                zone_prefix = plate_id[: -len(raw_plate_id)]
                for gen_item in result["components"]:
                    old_id = str(gen_item.get("id") or "")
                    if old_id:
                        id_remap[old_id] = f"{zone_prefix}{old_id}"
            elif ":" in plate_id:
                plate_prefix = plate_id.rsplit(":", 1)[0]
                for gen_item in result["components"]:
                    old_id = str(gen_item.get("id") or "")
                    if ":" in old_id:
                        suffix = old_id.split(":", 1)[1]
                        id_remap[old_id] = f"{plate_prefix}:{suffix}"

        existing_suffix_map: dict[str, dict[str, Any]] = {}
        for (ex_zone, ex_asm, ex_id), ex_comp in existing_by_key.items():
            if ex_zone == zone_id and ex_asm == asm_id and ":" in ex_id:
                existing_suffix_map[ex_id.rsplit(":", 1)[1]] = ex_comp

        # Bump revision while preserving exact zone-prefixed component IDs, zone_id, and local_overrides
        prev_rev = int((plate_univ.get("identity") or {}).get("revision") or 1)
        plate_meta = plate_comp.get("metadata") or {}
        rebuilt_items: list[dict[str, Any]] = []
        for item in result["components"]:
            raw_item_id = str(item.get("id") or "")
            item_id = id_remap.get(raw_item_id, raw_item_id)
            if item_id != raw_item_id:
                item["id"] = item_id
                item["universal"]["identity"]["component_id"] = item_id
                item["universal"]["identity"]["occurrence_id"] = item_id
                if isinstance(item.get("parent_id"), str) and item["parent_id"] in id_remap:
                    item["parent_id"] = id_remap[item["parent_id"]]
                u_conns = item["universal"].get("connections") or {}
                if isinstance(u_conns.get("host_component_id"), str) and u_conns["host_component_id"] in id_remap:
                    u_conns["host_component_id"] = id_remap[u_conns["host_component_id"]]
                for c_spec in u_conns.get("constraints") or []:
                    if isinstance(c_spec, dict) and isinstance(c_spec.get("target_component_id"), str):
                        tid = c_spec["target_component_id"]
                        if tid in id_remap:
                            c_spec["target_component_id"] = id_remap[tid]
                u_constr = item["universal"].get("construction") or {}
                if isinstance(u_constr.get("parent_id"), str) and u_constr["parent_id"] in id_remap:
                    u_constr["parent_id"] = id_remap[u_constr["parent_id"]]

            item["universal"]["identity"]["revision"] = prev_rev + 1
            item["universal"]["identity"]["zone_id"] = zone_id
            if zone_id != "default" or "zone_id" in plate_meta or "mega_zone_id" in plate_meta:
                item.setdefault("metadata", {})
                if "mega_zone_id" in plate_meta:
                    item["metadata"]["mega_zone_id"] = plate_meta["mega_zone_id"]
                if "mega_zone_title" in plate_meta:
                    item["metadata"]["mega_zone_title"] = plate_meta["mega_zone_title"]
                if "zone_id" in plate_meta:
                    item["metadata"]["zone_id"] = plate_meta["zone_id"]
            existing_item = existing_by_key.get((zone_id, asm_id, item_id))
            if existing_item is None and ":" in item_id:
                existing_item = existing_suffix_map.get(item_id.rsplit(":", 1)[1])
            if existing_item is not None:
                ex_meta = existing_item.get("metadata") or {}
                overrides = ex_meta.get("local_overrides") or existing_item.get("local_overrides")
                if isinstance(overrides, dict) and overrides:
                    item = _apply_local_overrides(item, overrides)
            plate_key_by_member[(zone_id, asm_id, item_id)] = asm_key
            rebuilt_items.append(item)
        regenerated_by_key[asm_key] = rebuilt_items

    # Map any pre-existing member whose parent_id/host_component_id matches a plate_id
    for (zone_id, asm_id, comp_id), comp in existing_by_key.items():
        if (zone_id, asm_id, comp_id) in plate_key_by_member:
            continue
        conns = (comp.get("universal") or {}).get("connections") or {}
        host_id = str(comp.get("parent_id") or conns.get("host_component_id") or "")
        cand = (zone_id, asm_id, host_id)
        if cand in regenerated_by_key:
            plate_key_by_member[(zone_id, asm_id, comp_id)] = cand
        else:
            matching = [k for k in regenerated_by_key if k[0] == zone_id and k[1] == asm_id]
            if len(matching) == 1:
                plate_key_by_member[(zone_id, asm_id, comp_id)] = matching[0]

    new_components: list[dict[str, Any]] = []
    inserted_keys: set[tuple[str, str, str]] = set()
    for comp in components:
        meta = comp.get("metadata") or {}
        univ_const = (comp.get("universal") or {}).get("construction") or {}
        asm_id = meta.get("assembly_id") or univ_const.get("assembly_id")
        if asm_id:
            zone_id = _component_zone_id(comp)
            comp_id = str(comp.get("id") or "")
            asm_key = plate_key_by_member.get((zone_id, str(asm_id), comp_id))
            if asm_key is not None and asm_key in regenerated_by_key:
                if asm_key not in inserted_keys:
                    new_components.extend(regenerated_by_key[asm_key])
                    inserted_keys.add(asm_key)
                continue
        new_components.append(comp)

    doc["components"] = new_components
    return doc
