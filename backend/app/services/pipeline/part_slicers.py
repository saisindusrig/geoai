"""Deterministic zone/part builders & slicers for the collaborative staged project pipeline.

Every emitted component has:
  - A deterministic, order-independent ID:
    `<zone_id>.<studio_abbr>.<part_id>.<element_role>.<grid_or_station_key>`
  - Explicit 4-axis ownership metadata (`zone_id`, `owner_studio`, `part_id`, `stage_id`, `source`)
  - Valid catalog identity & universal geometry/quantities compatible with 6-Gate Pre-Save BIM QA.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from app.domain.project_pipeline import (
    ConceptBaseline,
    GhostPreviewBox,
    PipelinePartRecord,
    PipelineZoneSpec,
    STUDIO_ABBR,
    StageId,
    StudioId,
)
from app.services.design.catalog_identity import ensure_component_identity


@dataclass(frozen=True)
class PartTemplate:
    part_id: str
    title: str
    stage_id: StageId
    owner_studio: StudioId
    prerequisites: tuple[str, ...] = ()
    building_only: bool = False
    civil_only: bool = False
    industrial_optional: bool = False


CANONICAL_PART_TEMPLATES: tuple[PartTemplate, ...] = (
    PartTemplate("1a_foundations", "1A · Foundations & Substructure", "outer_structure", "structural", (), building_only=True),
    PartTemplate("1b_primary_frame", "1B · Primary Structural Frame", "outer_structure", "structural", ("1a_foundations",), building_only=True),
    PartTemplate("1c_roof_facade", "1C · Roof, Cladding & Envelope", "outer_structure", "architecture", ("1b_primary_frame",), building_only=True),
    PartTemplate("2a_slabs_cores", "2A · Slabs, Stairs & Vertical Cores", "internal_structure", "structural", ("1b_primary_frame",), building_only=True),
    PartTemplate("2b_connections_rebar", "2B · Connections, Plates & Rebar", "internal_structure", "structural", ("1b_primary_frame",), building_only=True),
    PartTemplate("2c_rooms_partitions", "2C · Rooms, Partitions & Doors", "internal_structure", "architecture", ("2a_slabs_cores",), building_only=True, industrial_optional=True),
    PartTemplate("3a_plant_risers", "3A · MEPF Plant & Vertical Risers", "mepf", "mepf", ("2a_slabs_cores",), building_only=True),
    PartTemplate("3b_main_trunks", "3B · Main Ducts, Pipes & Trays", "mepf", "mepf", ("3a_plant_risers",), building_only=True),
    PartTemplate("3c_branches_terminals", "3C · Branch Distribution & Terminals", "mepf", "mepf", ("3b_main_trunks",), building_only=True),
    PartTemplate("4a_grading_retaining", "4A · Site Grading & Retaining", "civil_site", "civil", (), civil_only=True),
    PartTemplate("4b_roads_corridors", "4B · Roads, Kerbs & Corridors", "civil_site", "civil", ("4a_grading_retaining",), civil_only=True),
    PartTemplate("4c_bridges_drainage", "4C · Bridges, Culverts & Drainage", "civil_site", "civil", ("4b_roads_corridors",), civil_only=True),
)

PART_SHORT_CODE: dict[str, str] = {
    "1a_foundations": "1a",
    "1b_primary_frame": "1b",
    "1c_roof_facade": "1c",
    "2a_slabs_cores": "2a",
    "2b_connections_rebar": "2b",
    "2c_rooms_partitions": "2c",
    "3a_plant_risers": "3a",
    "3b_main_trunks": "3b",
    "3c_branches_terminals": "3c",
    "4a_grading_retaining": "4a",
    "4b_roads_corridors": "4b",
    "4c_bridges_drainage": "4c",
}


def part_key(zone_id: str, part_id: str) -> str:
    return f"{zone_id}:{part_id}"


def make_component_id(
    zone_id: str,
    owner_studio: StudioId,
    part_id: str,
    element_role: str,
    grid_key: str,
) -> str:
    abbr = STUDIO_ABBR[owner_studio]
    short_p = PART_SHORT_CODE.get(part_id, part_id)
    return f"{zone_id}.{abbr}.{short_p}.{element_role}.{grid_key}"


def _is_civil_typology(typology: str) -> bool:
    return typology in ("road", "bridge", "civil_infra")


def catalog_parts_for_zone(zone: PipelineZoneSpec, *, concept_approved: bool = False) -> list[PipelinePartRecord]:
    """Create canonical part records for a zone according to its typology."""
    is_civil = _is_civil_typology(zone.typology)
    is_hangar = zone.typology in ("hangar", "industrial")
    records: list[PipelinePartRecord] = []
    for tpl in CANONICAL_PART_TEMPLATES:
        owner_studio: StudioId = tpl.owner_studio
        if tpl.part_id == "1b_primary_frame" and zone.primary_studio == "architecture":
            owner_studio = "architecture"
        inapplicable_reason = ""
        if tpl.building_only and is_civil:
            inapplicable_reason = f"Zone '{zone.title}' ({zone.typology}) is civil infrastructure; building part skipped."
        elif tpl.civil_only and not is_civil and zone.typology != "mixed":
            inapplicable_reason = f"Zone '{zone.title}' ({zone.typology}) is a building; civil corridor part skipped."
        elif tpl.industrial_optional and is_hangar and zone.floors == 1:
            inapplicable_reason = f"Single-storey open {zone.typology} '{zone.title}' has no internal apartment/office partitions."

        prereqs = [part_key(zone.zone_id, p) for p in tpl.prerequisites]
        if inapplicable_reason:
            state = "inapplicable"
        elif concept_approved and not prereqs:
            state = "pending"
        else:
            state = "locked"

        records.append(
            PipelinePartRecord(
                zone_id=zone.zone_id,
                part_id=tpl.part_id,
                title=tpl.title,
                stage_id=tpl.stage_id,
                owner_studio=owner_studio,
                state=state,
                prerequisites=prereqs,
                inapplicable_reason=inapplicable_reason,
            )
        )
    return records


def _tag_component(
    comp: dict[str, Any],
    *,
    zone: PipelineZoneSpec,
    part: PipelinePartRecord,
    element_role: str,
    grid_key: str,
) -> dict[str, Any]:
    cid = make_component_id(zone.zone_id, part.owner_studio, part.part_id, element_role, grid_key)
    comp["id"] = cid
    meta = comp.setdefault("metadata", {})
    meta["ownership"] = {
        "zone_id": zone.zone_id,
        "owner_studio": part.owner_studio,
        "part_id": part.part_id,
        "stage_id": part.stage_id,
        "source": "pipeline_part",
    }
    meta["zone_id"] = zone.zone_id
    meta["part_id"] = part.part_id
    meta["owner_studio"] = part.owner_studio
    u = comp.setdefault("universal", {})
    u_id = u.setdefault("identity", {})
    u_id["component_id"] = cid
    return ensure_component_identity(comp, in_place=True)


def _make_box_component(
    *,
    zone: PipelineZoneSpec,
    part: PipelinePartRecord,
    element_role: str,
    grid_key: str,
    name: str,
    category: str,
    layer: str,
    catalog_id: str,
    variant_id: str,
    family: str,
    profile: str,
    material_family: str,
    material_grade: str,
    density_kg_m3: float,
    color: str,
    center_m: tuple[float, float, float],
    size_m: tuple[float, float, float],
    parent_id: str | None = None,
    length_m: float | None = None,
    extra_metadata: dict[str, Any] | None = None,
    extra_geometry: dict[str, Any] | None = None,
    extra_bim_props: dict[str, Any] | None = None,
    utilization_ratio: float | None = None,
    ifc_entity: str | None = None,
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> dict[str, Any]:
    sx, sy, sz = (max(0.05, float(v)) for v in size_m)
    rx, ry, rz = (round(float(a), 3) for a in rotation_deg)
    vol = round(sx * sy * sz, 4)
    mass = round(vol * density_kg_m3, 2)
    ln = round(float(length_m if length_m is not None else max(sx, sy)), 3)
    meta: dict[str, Any] = {"catalog_id": catalog_id, "variant_id": variant_id}
    if extra_metadata:
        meta.update(extra_metadata)
    if profile in ("sloped_footing", "rcc_slab", "roof_assembly", "steel_plate", "terrain_surface"):
        u_geom: dict[str, Any] = {
            "profile": profile,
            "width_mm": round(sx * 1000.0, 1),
            "height_mm": round(sy * 1000.0, 1),
            "thickness_mm": round(sz * 1000.0, 1),
            "length_mm": round(max(sx, sy) * 1000.0, 1),
        }
    elif profile == "structural_footing" and catalog_id.startswith(("si.", "tr.")):
        u_geom = {
            "profile": profile,
            "length_mm": round(sx * 1000.0, 1),
            "width_mm": round(sy * 1000.0, 1),
            "height_mm": round(sz * 1000.0, 1),
            "thickness_mm": round(min(sx, sy, sz) * 1000.0, 1),
        }
    elif profile in ("rcc_column", "rcc_beam", "i_section"):
        u_geom = {
            "profile": profile,
            "width_mm": round(sx * 1000.0, 1),
            "height_mm": round(sy * 1000.0, 1),
            "length_mm": round(sz * 1000.0, 1),
        }
    elif profile == "drywall_partition":
        u_geom = {
            "profile": profile,
            "length_mm": round(sx * 1000.0, 1),
            "thickness_mm": round(sy * 1000.0, 1),
            "height_mm": round(sz * 1000.0, 1),
        }
    elif profile in ("transport_pavement_segment", "transport_deck_span"):
        u_geom = {
            "profile": profile,
            "length_mm": round(sx * 1000.0, 1),
            "width_mm": round(sy * 1000.0, 1),
            "height_mm": round(sz * 1000.0, 1),
        }
    elif profile == "anchor_bolt":
        u_geom = {
            "profile": profile,
            "nominal_dia_mm": 24.0,
            "length_mm": round(sz * 1000.0, 1),
        }
    elif profile == "rebar_bar":
        u_geom = {
            "profile": profile,
            "nominal_dia_mm": 20.0,
            "length_mm": round(max(sx, sz) * 1000.0, 1),
        }
    else:
        u_geom = {
            "profile": profile,
            "width_mm": round(sx * 1000.0, 1),
            "length_mm": round(sy * 1000.0, 1),
            "height_mm": round(sz * 1000.0, 1),
            "thickness_mm": round(min(sx, sy, sz) * 1000.0, 1),
        }
    if extra_geometry:
        u_geom.update(extra_geometry)
    bim_props: dict[str, Any] = {
        "ZoneId": zone.zone_id,
        "PartId": part.part_id,
        "OwnerStudio": part.owner_studio,
        "Storey": f"L{max(1, int(zone.floors))}",
        "DesignCode": "IS 800:2007" if material_family == "steel" else "IS 456:2000",
    }
    if utilization_ratio is not None:
        bim_props["CodeUtilizationRatio"] = round(float(utilization_ratio), 4)
    if extra_bim_props:
        bim_props.update(extra_bim_props)
    comp: dict[str, Any] = {
        "id": "pending",
        "parent_id": parent_id,
        "name": name,
        "category": category,
        "layer": layer,
        "visible": True,
        "locked": False,
        "material_family": material_family,
        "geometry": {"kind": "box", "size": [round(sx, 3), round(sy, 3), round(sz, 3)]},
        "transform": {
            "position": [round(center_m[0], 3), round(center_m[1], 3), round(center_m[2], 3)],
            "rotation_deg": [rx, ry, rz],
            "scale": [1.0, 1.0, 1.0],
        },
        "material": {
            "name": material_grade,
            "color": color,
            "roughness": 0.65 if material_family == "concrete" else 0.35,
            "metalness": 0.7 if material_family == "steel" else 0.0,
        },
        "quantity": {"included": True},
        "metadata": meta,
        "universal": {
            "identity": {
                "component_id": "pending",
                "catalog_id": catalog_id,
                "family": family,
                "variant": variant_id,
                "revision": 1,
                "zone_id": zone.zone_id,
            },
            "geometry": u_geom,
            "material": {
                "material_id": f"{material_family}-{material_grade.lower().replace(' ', '-')}",
                "family": material_family,
                "grade": material_grade,
                "density_kg_m3": density_kg_m3,
            },
            "placement": {
                "position_m": [round(center_m[0], 3), round(center_m[1], 3), round(center_m[2], 3)],
                "rotation_deg": [rx, ry, rz],
                "scale": [1.0, 1.0, 1.0],
            },
            "connections": {"host_component_id": parent_id} if parent_id else {},
            "engineering": {
                "standards": ["IS 800:2007"] if material_family == "steel" else ["IS 456:2000"],
            },
            "quantities": {
                "count": 1,
                "length_m": ln,
                "area_m2": round(sx * sy, 3),
                "volume_m3": vol,
                "mass_kg": mass,
                "unit": "m3" if material_family in ("concrete", "asphalt", "earthwork") else "kg",
                "included": True,
            },
            "cad": {"layer": layer, "profile": profile},
            "bim": {
                "ifc_entity": ifc_entity or "IfcBuildingElementProxy",
                "requested_lod": 350,
                "achieved_lod": 200,
                "properties": bim_props,
            },
            "visualization": {"appearance": {"color": color}},
            "construction": {
                "installation_stage": part.stage_id,
                **({"parent_id": parent_id} if parent_id else {}),
            },
        },
    }
    return _tag_component(comp, zone=zone, part=part, element_role=element_role, grid_key=grid_key)


def build_deterministic_part_preview(
    *,
    concept: ConceptBaseline | None,
    zone: PipelineZoneSpec,
    part: PipelinePartRecord,
    existing_components: list[dict[str, Any]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute deterministic per-element geometry boxes and exact quantities for a read-only part preview."""
    eff_concept = concept or ConceptBaseline(
        baseline_id="preview-baseline",
        title=zone.title,
        datum_elevation_m=zone.datum_elevation_m,
        zones=[zone],
    )
    comps, metrics = build_part_components(
        concept=eff_concept,
        zone=zone,
        part=part,
        existing_components=existing_components,
        parameters=parameters,
    )
    color_map = {
        "outer_structure": "#38bdf8",
        "internal_structure": "#a78bfa",
        "mepf": "#34d399",
        "civil_site": "#fbbf24",
    }
    default_col = color_map.get(part.stage_id, "#38bdf8")

    boxes: list[GhostPreviewBox] = []
    concrete_m3 = 0.0
    steel_kg = 0.0
    asphalt_m3 = 0.0
    earthwork_m3 = 0.0
    pipe_length_m = 0.0
    envelope_area_m2 = 0.0

    for comp in comps:
        tf = comp.get("transform") or {}
        pos = tf.get("position") or [0.0, 0.0, 0.0]
        rot = tf.get("rotation_deg") or [0.0, 0.0, 0.0]
        geom = comp.get("geometry") or {}
        sz = geom.get("size") or [0.5, 0.5, 0.5]
        # Compute axis-aligned preview box dimensions respecting ZYX rotation
        rx_r, ry_r, rz_r = (math.radians(float(a)) for a in (list(rot) + [0.0, 0.0, 0.0])[:3])
        cx_r, sx_r = math.cos(rx_r), math.sin(rx_r)
        cy_r, sy_r = math.cos(ry_r), math.sin(ry_r)
        cz_r, sz_r = math.cos(rz_r), math.sin(rz_r)
        lx, ly, lz = float(sz[0]), float(sz[1]), float(sz[2])
        wx = abs(cz_r * cy_r) * lx + abs(cz_r * sy_r * sx_r - sz_r * cx_r) * ly + abs(cz_r * sy_r * cx_r + sz_r * sx_r) * lz
        wy = abs(sz_r * cy_r) * lx + abs(sz_r * sy_r * sx_r + cz_r * cx_r) * ly + abs(sz_r * sy_r * cx_r - cz_r * sx_r) * lz
        wz = abs(-sy_r) * lx + abs(cy_r * sx_r) * ly + abs(cy_r * cx_r) * lz

        comp_col = ((comp.get("material") or {}).get("color")) or default_col
        boxes.append(
            GhostPreviewBox(
                label=str(comp.get("name") or f"{zone.title} {part.title}"),
                center_m=(round(float(pos[0]), 3), round(float(pos[1]), 3), round(float(pos[2]), 3)),
                size_m=(round(max(0.05, wx), 3), round(max(0.05, wy), 3), round(max(0.05, wz), 3)),
                color=str(comp_col),
            )
        )

        u = comp.get("universal") or {}
        qty = u.get("quantities") or {}
        mat_fam = str((u.get("material") or {}).get("family") or comp.get("material_family") or "").lower()
        cat = str(comp.get("category") or "").lower()
        vol = float(qty.get("volume_m3") or 0.0)
        mass = float(qty.get("mass_kg") or 0.0)
        ln = float(qty.get("length_m") or 0.0)
        area = float(qty.get("area_m2") or 0.0)
        if "concrete" in mat_fam:
            concrete_m3 += vol
        elif "steel" in mat_fam:
            steel_kg += mass
        elif "asphalt" in mat_fam:
            asphalt_m3 += vol
        elif "earthwork" in mat_fam:
            earthwork_m3 += vol
        elif "envelope" in mat_fam:
            envelope_area_m2 += area
        if "pipe" in cat or "duct" in cat or "mep" in str((u.get("geometry") or {}).get("profile") or "").lower():
            pipe_length_m += ln

    if not boxes:
        ox, oy, oz = zone.origin_m
        z0 = oz + zone.datum_elevation_m
        boxes = [
            GhostPreviewBox(
                label=f"{zone.title} {part.title}",
                center_m=(ox + zone.width_m * 0.5, oy + zone.depth_m * 0.5, z0 + zone.height_m * 0.5),
                size_m=(zone.width_m, zone.depth_m, zone.height_m),
                color=default_col,
            )
        ]

    return {
        "ghost_preview": boxes,
        "component_count": len(comps),
        "quantity_preview": {
            "concrete_m3": round(concrete_m3, 3),
            "steel_kg": round(steel_kg, 2),
            "asphalt_m3": round(asphalt_m3, 3),
            "earthwork_m3": round(earthwork_m3, 3),
            "pipe_length_m": round(pipe_length_m, 2),
            "envelope_area_m2": round(envelope_area_m2, 2),
        },
        "metrics": metrics,
    }


def build_ghost_preview(
    zone: PipelineZoneSpec,
    part: PipelinePartRecord,
    *,
    concept: ConceptBaseline | None = None,
    existing_components: list[dict[str, Any]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> list[GhostPreviewBox]:
    return build_deterministic_part_preview(
        concept=concept,
        zone=zone,
        part=part,
        existing_components=existing_components,
        parameters=parameters,
    )["ghost_preview"]


def _extract_beam_soffit_and_cols(
    existing_components: list[dict[str, Any]],
    zone_id: str,
) -> tuple[float | None, float | None, list[tuple[float, float]]]:
    """Inspect existing built beam soffits, top slab soffit, and column coordinates for geometry-aware MEPF routing.

    Returns (beam_soffit_z, governing_soffit_z, col_xy).
    """
    beam_soffit_z: float | None = None
    top_slab_soffit_z: float | None = None
    col_xy: list[tuple[float, float]] = []
    for c in existing_components:
        if (c.get("metadata") or {}).get("zone_id") != zone_id:
            continue
        cat = str(c.get("category") or "").lower()
        pos = (c.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        rot = (c.get("transform") or {}).get("rotation_deg") or [0.0, 0.0, 0.0]
        size = (c.get("geometry") or {}).get("size") or [0.0, 0.0, 0.0]
        rx_r, ry_r, rz_r = (math.radians(float(a)) for a in (list(rot) + [0.0, 0.0, 0.0])[:3])
        cx, sx_r = math.cos(rx_r), math.sin(rx_r)
        cy, sy_r = math.cos(ry_r), math.sin(ry_r)
        cz, sz_r = math.cos(rz_r), math.sin(rz_r)
        # Intrinsic ZYX (Rz * Ry * Rx) third row gives world-Z contribution of local (x, y, z)
        world_hz = 0.5 * (
            abs(-sy_r) * abs(float(size[0]))
            + abs(cy * sx_r) * abs(float(size[1]))
            + abs(cy * cx) * abs(float(size[2]))
        )
        if "beam" in cat or "rafter" in cat or "girder" in cat:
            bot = float(pos[2]) - world_hz
            if beam_soffit_z is None or bot < beam_soffit_z:
                beam_soffit_z = bot
        elif "slab" in cat:
            bot = float(pos[2]) - world_hz
            if top_slab_soffit_z is None or bot > top_slab_soffit_z:
                top_slab_soffit_z = bot
        elif "col" in cat:
            col_xy.append((float(pos[0]), float(pos[1])))
    candidates = [v for v in (beam_soffit_z, top_slab_soffit_z) if v is not None]
    governing_soffit_z = min(candidates) if candidates else None
    return beam_soffit_z, governing_soffit_z, col_xy


def build_part_components(
    *,
    concept: ConceptBaseline,
    zone: PipelineZoneSpec,
    part: PipelinePartRecord,
    existing_components: list[dict[str, Any]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deterministically generate components and metrics for a single (zone, part).

    Returns (components, metrics_dict).
    """
    params = dict(zone.parameters or {})
    params.update(parameters or {})
    ox, oy, oz = zone.origin_m
    z0 = oz + zone.datum_elevation_m
    w, d, h = float(zone.width_m), float(zone.depth_m), float(zone.height_m)
    nx = max(2, int(params.get("bays_x", 2)) + 1)
    ny = max(2, int(params.get("bays_y", 2)) + 1)
    xs = [ox + w * i / (nx - 1) for i in range(nx)]
    ys = [oy + d * j / (ny - 1) for j in range(ny)]
    existing = list(existing_components or [])
    comps: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {"zone_id": zone.zone_id, "part_id": part.part_id, "datum_elevation_m": zone.datum_elevation_m}

    is_steel = zone.typology in ("hangar", "industrial") or str(params.get("structural_system", "")).lower() == "steel"
    floors_cnt = max(1, int(zone.floors))
    trib_area_m2 = max(1.0, (w / max(1, nx - 1)) * (d / max(1, ny - 1)))
    dead_load_kpa = float(params.get("dead_load_kpa", 1.8 if is_steel else 5.5))
    live_load_kpa = float(params.get("live_load_kpa", 1.5 if is_steel else 3.0))
    service_reaction_kn = round(trib_area_m2 * floors_cnt * (dead_load_kpa + live_load_kpa) * 1.15, 2)
    factored_reaction_kn = round(service_reaction_kn * 1.5, 2)
    sbc_kpa = max(50.0, float(concept.soil_sbc_kpa or 150.0))

    if part.part_id == "1a_foundations":
        ftg_req_w = math.sqrt((service_reaction_kn * 1.1) / sbc_kpa)
        ftg_w = round(max(1.5, min(3.5, math.ceil(ftg_req_w * 4.0) / 4.0)), 2)
        ftg_d = 0.6 if ftg_w <= 2.25 else 0.75
        ftg_ur = round((service_reaction_kn * 1.1) / (sbc_kpa * ftg_w * ftg_w), 4)
        ftg_var = "PAD-FLAT-2x2" if ftg_w <= 2.25 else "PAD-SLOPED-2.4x2.4"
        for ix, gx in enumerate(xs):
            for jy, gy in enumerate(ys):
                gkey = f"{chr(65 + ix)}{jy + 1}"
                comps.append(
                    _make_box_component(
                        zone=zone, part=part, element_role="ftg", grid_key=gkey,
                        name=f"{zone.title} Pad Footing {gkey}",
                        category="footings", layer="foundations",
                        catalog_id="geo.shallow.pad_footing", variant_id=ftg_var,
                        family="foundations", profile="sloped_footing",
                        material_family="concrete", material_grade="M30", density_kg_m3=2500.0,
                        color="#8D96A4", center_m=(gx, gy, z0 - ftg_d * 0.5), size_m=(ftg_w, ftg_w, ftg_d),
                        utilization_ratio=ftg_ur, ifc_entity="IfcFooting",
                    )
                )
        metrics["footing_count"] = len(comps)
        metrics["footing_width_m"] = ftg_w
        metrics["soil_sbc_kpa"] = sbc_kpa
        metrics["soil_source"] = concept.soil_source
        metrics["preliminary_reaction_kn"] = round(float(params.get("preliminary_reaction_kn", service_reaction_kn)), 2)
        metrics["bearing_utilization"] = ftg_ur

    elif part.part_id == "1b_primary_frame":
        col_sz = 0.40 if is_steel else 0.45
        beam_h = 0.50 if is_steel else 0.50
        mat_fam = "steel" if is_steel else "concrete"
        mat_grade = "E350" if is_steel else "M30"
        dens = 7850.0 if is_steel else 2500.0
        col_cat = "str_steel_i_section" if is_steel else "str_rcc_column"
        col_var = "ISMB-400" if is_steel else "RCC-COL-400X400"
        col_prof = "i_section" if is_steel else "rcc_column"
        bm_cat = "str_steel_i_section" if is_steel else "str_rcc_beam"
        bm_var = "ISMB-500" if is_steel else "RCC-BM-300X500"
        bm_prof = "i_section" if is_steel else "rcc_beam"
        col_color = "#5A738C" if is_steel else "#9BB3CC"
        bm_color = "#4B6982" if is_steel else "#8EACC7"
        col_cap_kn = 2400.0 if is_steel else 2200.0
        col_ur = round(factored_reaction_kn / col_cap_kn, 4)
        span_max_x = max(2.0, w / max(1, nx - 1))
        bm_mu_knm = 1.5 * (dead_load_kpa + live_load_kpa) * (d / max(1, ny - 1)) * (span_max_x ** 2) / 10.0
        bm_cap_knm = 560.0 if is_steel else 280.0
        bm_ur = round(bm_mu_knm / bm_cap_knm, 4)

        col_ids: dict[tuple[int, int], str] = {}
        for ix, gx in enumerate(xs):
            for jy, gy in enumerate(ys):
                gkey = f"{chr(65 + ix)}{jy + 1}"
                extra_meta = (
                    {"steel_profile": "I_SECTION", "section_name": "ISMB 400", "piece_mark": f"{zone.zone_id.upper()}-C-{gkey}"}
                    if is_steel else {}
                )
                extra_geom = (
                    {"web_thickness_mm": 8.9, "flange_thickness_mm": 16.0, "width_mm": 140.0, "height_mm": 400.0, "length_mm": round(h * 1000.0, 1)}
                    if is_steel else {}
                )
                c = _make_box_component(
                    zone=zone, part=part, element_role="col", grid_key=gkey,
                    name=f"{zone.title} Column {gkey}",
                    category="columns", layer="columns",
                    catalog_id=col_cat, variant_id=col_var,
                    family="structural", profile=col_prof,
                    material_family=mat_fam, material_grade=mat_grade, density_kg_m3=dens,
                    color=col_color, center_m=(gx, gy, z0 + h * 0.5), size_m=(col_sz, col_sz, h),
                    length_m=h, extra_metadata=extra_meta, extra_geometry=extra_geom,
                    utilization_ratio=col_ur, ifc_entity="IfcColumn",
                )
                col_ids[(ix, jy)] = c["id"]
                comps.append(c)

        # Primary roof/eave beams along X (inset slightly from column faces to avoid overlap)
        beam_z = z0 + h + beam_h * 0.5 + 0.02
        for ix in range(nx - 1):
            span_x = max(0.5, (xs[ix + 1] - xs[ix]) - col_sz - 0.04)
            mx = 0.5 * (xs[ix] + xs[ix + 1])
            for jy, gy in enumerate(ys):
                gkey = f"{chr(65 + ix)}-{chr(65 + ix + 1)}_{jy + 1}"
                extra_meta = (
                    {"steel_profile": "I_SECTION", "section_name": "ISMB 500", "piece_mark": f"{zone.zone_id.upper()}-B-{gkey}"}
                    if is_steel else {}
                )
                extra_geom = (
                    {"web_thickness_mm": 10.2, "flange_thickness_mm": 17.2, "width_mm": 180.0, "height_mm": 500.0, "length_mm": round(span_x * 1000.0, 1)}
                    if is_steel else {}
                )
                comps.append(
                    _make_box_component(
                        zone=zone, part=part, element_role="bm", grid_key=gkey,
                        name=f"{zone.title} Primary Beam {gkey}",
                        category="beams", layer="beams",
                        catalog_id=bm_cat, variant_id=bm_var,
                        family="structural", profile=bm_prof,
                        material_family=mat_fam, material_grade=mat_grade, density_kg_m3=dens,
                        color=bm_color, center_m=(mx, gy, beam_z), size_m=(0.30, beam_h, span_x),
                        parent_id=col_ids[(ix, jy)], length_m=span_x,
                        extra_metadata=extra_meta, extra_geometry=extra_geom,
                        utilization_ratio=bm_ur, ifc_entity="IfcBeam",
                        rotation_deg=(90.0, 0.0, 90.0),
                    )
                )
        metrics["column_count"] = nx * ny
        metrics["beam_count"] = (nx - 1) * ny
        metrics["governing_reaction_kn"] = round(float(params.get("governing_reaction_kn", service_reaction_kn)), 2)
        metrics["factored_reaction_kn"] = factored_reaction_kn
        metrics["column_utilization"] = col_ur
        metrics["beam_utilization"] = bm_ur

    elif part.part_id == "1c_roof_facade":
        roof_z = z0 + h + 0.72
        comps.append(
            _make_box_component(
                zone=zone, part=part, element_role="roof", grid_key="R1",
                name=f"{zone.title} Roof Sheeting",
                category="roofing", layer="roofing",
                catalog_id="arch_roofing_waterproof", variant_id="ROOF-SEAM-PPGL",
                family="envelope", profile="roof_assembly",
                material_family="envelope", material_grade="Galvalume 0.6mm", density_kg_m3=7850.0,
                color="#94A3B8", center_m=(ox + w * 0.5, oy + d * 0.5, roof_z), size_m=(w, d, 0.15),
                ifc_entity="IfcRoof",
            )
        )
        metrics["roof_area_m2"] = round(w * d, 2)

    elif part.part_id == "2a_slabs_cores":
        floors = max(1, int(zone.floors))
        fh = h / floors
        for fl in range(1, floors + 1):
            sz_z = z0 + fl * fh - 0.12
            comps.append(
                _make_box_component(
                    zone=zone, part=part, element_role="slab", grid_key=f"L{fl}",
                    name=f"{zone.title} Floor Slab L{fl}",
                    category="slabs", layer="slabs",
                    catalog_id="str_rcc_slab", variant_id="RCC-SLAB-150",
                    family="structural", profile="rcc_slab",
                    material_family="concrete", material_grade="M30", density_kg_m3=2500.0,
                    color="#C4CBD6", center_m=(ox + w * 0.5, oy + d * 0.5, sz_z),
                    size_m=(max(1.0, w - 1.2), max(1.0, d - 1.2), 0.16),
                )
            )
        metrics["slab_levels"] = floors

    elif part.part_id == "2b_connections_rebar":
        for ix, gx in enumerate(xs):
            for jy, gy in enumerate(ys):
                gkey = f"{chr(65 + ix)}{jy + 1}"
                comps.append(
                    _make_box_component(
                        zone=zone, part=part, element_role="bp", grid_key=gkey,
                        name=f"{zone.title} Baseplate {gkey}",
                        category="base_plates", layer="base_plates",
                        catalog_id="str_conn_baseplate", variant_id="BP-450X450X25-4M24",
                        family="detailing", profile="steel_plate",
                        material_family="steel", material_grade="E250", density_kg_m3=7850.0,
                        color="#64748B", center_m=(gx, gy, z0 + 0.025), size_m=(0.60, 0.60, 0.05),
                        extra_metadata={"baseplate": True, "piece_mark": f"{zone.zone_id.upper()}-BP-{gkey}"},
                        ifc_entity="IfcPlate",
                    )
                )
                comps.append(
                    _make_box_component(
                        zone=zone, part=part, element_role="anc", grid_key=gkey,
                        name=f"{zone.title} Anchor Bolt Set {gkey}",
                        category="bolts_fasteners", layer="bolts_fasteners",
                        catalog_id="hw.bolt.anchor_cast_in", variant_id="M24x450-J",
                        family="hardware", profile="anchor_bolt",
                        material_family="steel", material_grade="Grade 8.8", density_kg_m3=7850.0,
                        color="#475569", center_m=(gx + 0.18, gy + 0.18, z0 - 0.15), size_m=(0.05, 0.05, 0.45),
                        extra_metadata={"anchor_bolt": True}, ifc_entity="IfcMechanicalFastener",
                    )
                )
                if not is_steel:
                    comps.append(
                        _make_box_component(
                            zone=zone, part=part, element_role="reb", grid_key=gkey,
                            name=f"{zone.title} Column Starter Rebar {gkey}",
                            category="rebar", layer="rebar",
                            catalog_id="det.rebar.longitudinal", variant_id="T20",
                            family="detailing", profile="rebar_bar",
                            material_family="steel", material_grade="Fe500D", density_kg_m3=7850.0,
                            color="#B45309", center_m=(gx - 0.12, gy - 0.12, z0 + 0.35), size_m=(1.2, 0.05, 0.05),
                            extra_metadata={"rebar_cage": True}, ifc_entity="IfcReinforcingBar",
                            rotation_deg=(0.0, -90.0, 0.0),
                        )
                    )
        metrics["connection_count"] = len(comps)

    elif part.part_id == "2c_rooms_partitions":
        floors = max(1, int(zone.floors))
        fh = h / floors
        # Reserve upper ceiling plenum (>= 1.05 m) above interior partitions for MEPF trunks & branches
        part_h = max(1.8, fh - 1.05)
        for fl in range(floors):
            pz = z0 + fl * fh + part_h * 0.5
            comps.append(
                _make_box_component(
                    zone=zone, part=part, element_role="part", grid_key=f"L{fl + 1}",
                    name=f"{zone.title} Acoustic Partition L{fl + 1}",
                    category="walls", layer="walls",
                    catalog_id="arch_drywall_partition", variant_id="DW-STC50-125",
                    family="architecture", profile="drywall_partition",
                    material_family="envelope", material_grade="Gypsum STC50", density_kg_m3=800.0,
                    color="#E2E8F0", center_m=(ox + w * 0.5, oy + d * 0.5, pz),
                    size_m=(max(1.0, d - 2.0), 0.15, part_h),
                    rotation_deg=(0.0, 0.0, 90.0),
                )
            )
        metrics["partition_count"] = len(comps)

    elif part.part_id == "3a_plant_risers":
        # Reserve vertical riser shaft in perimeter service chase clear of both floor slabs and columns
        _, _, col_xy = _extract_beam_soffit_and_cols(existing, zone.zone_id)
        rx = ox + 0.25
        ry = oy + 1.8
        for _ in range(10):
            if all(math.hypot(rx - cx, ry - cy) >= 0.85 for cx, cy in col_xy):
                break
            ry += 0.9
        riser_h = max(2.0, h - 0.6)
        comps.append(
            _make_box_component(
                zone=zone, part=part, element_role="riser", grid_key="R1",
                name=f"{zone.title} Main MEPF Riser Shaft",
                category="pipe", layer="mepf",
                catalog_id="mep_hvac_duct_rect", variant_id="DUCT-400X250",
                family="mep", profile="mep_duct_rect",
                material_family="steel", material_grade="GI", density_kg_m3=7850.0,
                color="#22D3EE", center_m=(rx, ry, z0 + riser_h * 0.5), size_m=(0.40, 0.30, riser_h),
                length_m=riser_h,
                extra_geometry={
                    "duct_width_mm": 400.0,
                    "duct_height_mm": 300.0,
                    "length_mm": round(riser_h * 1000.0, 1),
                    "centerline_m": [[0.0, 0.0, round(-riser_h * 0.5, 3)], [0.0, 0.0, round(riser_h * 0.5, 3)]],
                    "thickness_mm": 1.2,
                    "wall_thickness_mm": 1.2,
                },
            )
        )
        metrics["riser_xy"] = [round(rx, 2), round(ry, 2)]

    elif part.part_id == "3b_main_trunks":
        # Route strictly below actual built beam & top slab soffit with >= 0.045m clearance
        beam_soffit_z, gov_soffit_z, _ = _extract_beam_soffit_and_cols(existing, zone.zone_id)
        duct_h = 0.35
        clearance_m = 0.08
        trunk_len = max(2.0, w - 3.6)
        trunk_z = (gov_soffit_z - clearance_m - duct_h * 0.5) if gov_soffit_z is not None else (z0 + h - 0.95)
        comps.append(
            _make_box_component(
                zone=zone, part=part, element_role="trunk", grid_key="T1",
                name=f"{zone.title} Main HVAC Supply Trunk",
                category="pipe", layer="mepf",
                catalog_id="mep_hvac_duct_rect", variant_id="DUCT-600X300",
                family="mep", profile="mep_duct_rect",
                material_family="steel", material_grade="GI", density_kg_m3=7850.0,
                color="#38BDF8", center_m=(ox + w * 0.5, oy + 2.4, trunk_z),
                size_m=(trunk_len, 0.50, duct_h),
                length_m=trunk_len,
                extra_geometry={
                    "duct_width_mm": 500.0,
                    "duct_height_mm": round(duct_h * 1000.0, 1),
                    "length_mm": round(trunk_len * 1000.0, 1),
                    "centerline_m": [[round(-trunk_len * 0.5, 3), 0.0, 0.0], [round(trunk_len * 0.5, 3), 0.0, 0.0]],
                    "thickness_mm": 1.2,
                    "wall_thickness_mm": 1.2,
                },
            )
        )
        metrics["beam_soffit_z"] = beam_soffit_z
        metrics["governing_soffit_z"] = gov_soffit_z
        metrics["trunk_center_z"] = round(trunk_z, 3)
        metrics["clearance_mm"] = round(((gov_soffit_z - (trunk_z + duct_h * 0.5)) * 1000.0) if gov_soffit_z is not None else 80.0, 1)

    elif part.part_id == "3c_branches_terminals":
        _, gov_soffit_z, _ = _extract_beam_soffit_and_cols(existing, zone.zone_id)
        br_z = (gov_soffit_z - 0.65) if gov_soffit_z is not None else (z0 + h - 1.35)
        br_len = max(1.5, d - 5.2)
        for i in range(2):
            bx = ox + w * (0.33 if i == 0 else 0.67)
            comps.append(
                _make_box_component(
                    zone=zone, part=part, element_role="br", grid_key=f"B{i + 1}",
                    name=f"{zone.title} Branch Duct B{i + 1}",
                    category="pipe", layer="mepf",
                    catalog_id="mep_hvac_duct_rect", variant_id="DUCT-400X250",
                    family="mep", profile="mep_duct_rect",
                    material_family="steel", material_grade="GI", density_kg_m3=7850.0,
                    color="#06B6D4", center_m=(bx, oy + d * 0.5, br_z),
                    size_m=(0.25, br_len, 0.25),
                    length_m=br_len,
                    extra_geometry={
                        "duct_width_mm": 250.0,
                        "duct_height_mm": 250.0,
                        "length_mm": round(br_len * 1000.0, 1),
                        "centerline_m": [[0.0, round(-br_len * 0.5, 3), 0.0], [0.0, round(br_len * 0.5, 3), 0.0]],
                        "thickness_mm": 1.0,
                        "wall_thickness_mm": 1.0,
                    },
                )
            )
        metrics["branch_count"] = len(comps)

    elif part.part_id == "4a_grading_retaining":
        comps.append(
            _make_box_component(
                zone=zone, part=part, element_role="grade", grid_key="G1",
                name=f"{zone.title} Graded Subgrade Pad",
                category="grading", layer="grading",
                catalog_id="geo.terrain.surface", variant_id="PROPOSED-20x20",
                family="geotech", profile="terrain_surface",
                material_family="earthwork", material_grade="Compacted Subgrade", density_kg_m3=1900.0,
                color="#A68966", center_m=(ox + w * 0.5, oy + d * 0.5, z0 - 0.25),
                size_m=(w, d, 0.50),
            )
        )
        metrics["graded_area_m2"] = round(w * d, 2)

    elif part.part_id == "4b_roads_corridors":
        n_seg = 3
        seg_len = d / n_seg
        for i in range(n_seg):
            sy = oy + (i + 0.5) * seg_len
            comps.append(
                _make_box_component(
                    zone=zone, part=part, element_role="road", grid_key=f"S{i + 1}",
                    name=f"{zone.title} Pavement Segment S{i + 1}",
                    category="road", layer="roads",
                    catalog_id="tr.road.flexible_pavement", variant_id="HWY-4LANE-FLEX",
                    family="roads", profile="transport_pavement_segment",
                    material_family="asphalt", material_grade="VG-40 BC/DBM", density_kg_m3=2320.0,
                    color="#263241", center_m=(ox + w * 0.5, sy, z0 + 0.30),
                    size_m=(max(1.0, seg_len - 0.05), w, 0.60),
                    length_m=seg_len,
                    rotation_deg=(0.0, 0.0, 90.0),
                )
            )
        metrics["segment_count"] = n_seg
        cx_road = round(ox + w * 0.5, 3)
        metrics["alignment_spec"] = {
            "alignment_name": f"{zone.zone_id.upper()}-CL",
            "design_speed_kmh": float(params.get("design_speed_kmh", 60.0)),
            "pis_xy_m": [
                [cx_road, round(oy, 3)],
                [cx_road, round(oy + d * 0.5, 3)],
                [cx_road, round(oy + d, 3)],
            ],
        }

    elif part.part_id == "4c_bridges_drainage":
        span_len = 20.0
        deck_y0 = oy + d + 2.0
        deck_yc = deck_y0 + span_len * 0.5
        deck_thk = 1.4
        deck_bot = z0 + 2.6
        deck_zc = deck_bot + deck_thk * 0.5
        pier_h = deck_bot - z0
        pier_zc = z0 + pier_h * 0.5
        ab1 = _make_box_component(
            zone=zone, part=part, element_role="abut", grid_key="A1",
            name=f"{zone.title} Bridge Abutment A1",
            category="footings", layer="bridges",
            catalog_id="tr.bridge.abutment_approach", variant_id="ABUT-CANT-12M",
            family="bridges", profile="structural_footing",
            material_family="concrete", material_grade="M40", density_kg_m3=2500.0,
            color="#94A3B8", center_m=(ox + w * 0.5, deck_y0 + 1.0, pier_zc),
            size_m=(w, 2.0, pier_h),
        )
        ab2 = _make_box_component(
            zone=zone, part=part, element_role="abut", grid_key="A2",
            name=f"{zone.title} Bridge Abutment A2",
            category="footings", layer="bridges",
            catalog_id="tr.bridge.abutment_approach", variant_id="ABUT-CANT-12M",
            family="bridges", profile="structural_footing",
            material_family="concrete", material_grade="M40", density_kg_m3=2500.0,
            color="#94A3B8", center_m=(ox + w * 0.5, deck_y0 + span_len - 1.0, pier_zc),
            size_m=(w, 2.0, pier_h),
        )
        pier = _make_box_component(
            zone=zone, part=part, element_role="pier", grid_key="P1",
            name=f"{zone.title} Bridge Central Pier P1",
            category="columns", layer="bridges",
            catalog_id="tr.bridge.pier_hammerhead", variant_id="PIER-RECT-2400",
            family="bridges", profile="rcc_column",
            material_family="concrete", material_grade="M40", density_kg_m3=2500.0,
            color="#94A3B8", center_m=(ox + w * 0.5, deck_yc, pier_zc),
            size_m=(max(2.0, w * 0.6), 1.6, pier_h),
        )
        deck = _make_box_component(
            zone=zone, part=part, element_role="deck", grid_key="D1",
            name=f"{zone.title} Approach Bridge Deck",
            category="deck", layer="bridges",
            catalog_id="tr.bridge.psc_i_girder", variant_id="PSC-30M-12W",
            family="bridges", profile="transport_deck_span",
            material_family="concrete", material_grade="M50 PSC", density_kg_m3=2500.0,
            color="#B8C0CC", center_m=(ox + w * 0.5, deck_yc, deck_zc),
            size_m=(span_len, w, deck_thk),
            parent_id=ab1["id"],
            length_m=span_len,
            extra_geometry={"thickness_mm": 250.0, "web_thickness_mm": 200.0, "flange_thickness_mm": 250.0},
            rotation_deg=(0.0, 0.0, 90.0),
        )
        comps.extend([ab1, ab2, pier, deck])
        metrics["span_length_m"] = span_len
        metrics["pier_count"] = 1
        metrics["abutment_count"] = 2

    return comps, metrics
