"""Bounded building specifications, geographic context and deterministic validation."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pyproj import CRS, Transformer
from shapely import affinity
from shapely.geometry import LineString, box, shape, mapping
from shapely.ops import transform

from app.db.models import ModelRevision, ModelPlacement, BuildingPlan
from app.services.ai import nebius

from app.domain.building_primitives import (Number, Dimension, StrictModel, PlanValidationError, Rectangle, Room, Wall, Opening, Column, Beam)


class BuildingSpec(StrictModel):
    summary: str = Field(min_length=10, max_length=1500)
    floors: int = Field(ge=1, le=10)
    floor_height: float = Field(ge=2.4, le=5)
    footprint: Rectangle
    rooms: list[Room] = Field(min_length=1, max_length=100)
    walls: list[Wall] = Field(min_length=4, max_length=250)
    openings: list[Opening] = Field(min_length=1, max_length=200)
    columns: list[Column] = Field(min_length=4, max_length=100)
    beams: list[Beam] = Field(min_length=2, max_length=150)
    slab_thickness: float = Field(default=0.15, ge=0.1, le=0.4)
    foundation_width: float = Field(default=1, ge=0.5, le=3)
    foundation_depth: float = Field(default=1, ge=0.3, le=3)
    assumptions: list[str] = Field(default_factory=list, max_length=30)


def rectangle(rect):
    return box(rect.x, rect.y, rect.x + rect.width, rect.y + rect.depth)


def context(db, project):
    latest = db.query(ModelRevision).filter_by(project_id=project.id).order_by(ModelRevision.id.desc()).first()
    placement = db.query(ModelPlacement).filter_by(model_revision_id=latest.id).first() if latest else None
    if not project.boundary_geojson:
        raise ValueError("Draw and save a plot boundary before creating a building plan.")
    try:
        boundary = shape(project.boundary_geojson)
        if boundary.geom_type != "Polygon" or not boundary.is_valid or boundary.is_empty or boundary.area <= 0:
            raise ValueError()
        minx, miny, maxx, maxy = boundary.bounds
        if not (-180 <= minx <= maxx <= 180 and -85 <= miny <= maxy <= 85):
            raise ValueError()
    except Exception as exc:
        raise ValueError("The saved plot must be a valid geographic polygon.") from exc
    origin = dict(latest.document_json.get("origin", {})) if latest else {
        "lng": project.origin_lng if project.origin_lng is not None else project.center_lng,
        "lat": project.origin_lat if project.origin_lat is not None else project.center_lat,
        "elevation_m": project.offset_h_m,
        "heading_deg": 0,
    }
    if origin.get("lng") is None or origin.get("lat") is None:
        origin.update(lng=boundary.centroid.x, lat=boundary.centroid.y)
    if latest and latest.document_json.get("metadata", {}).get("elevation_known") is False:
        origin["elevation_m"] = None
    placement_data = None
    if placement:
        placement_data = {c.name: getattr(placement, c.name) for c in ModelPlacement.__table__.columns
                          if c.name not in {"id", "created_at", "updated_at"}}
    return {"boundary": project.boundary_geojson, "origin": origin,
            "base_revision_id": latest.id if latest else None, "placement": placement_data,
            "project_origin": [project.origin_lng, project.origin_lat, project.offset_e_m, project.offset_n_m, project.offset_h_m],
            "project_type": project.project_type}


def fingerprint(ctx):
    return hashlib.sha256(json.dumps(ctx, sort_keys=True, default=str).encode()).hexdigest()


def local_plot(ctx):
    origin = ctx["origin"]
    placement = ctx.get("placement") or {}
    lng = placement.get("anchor_longitude", origin["lng"])
    lat = placement.get("anchor_latitude", origin["lat"])
    crs = CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lng} +datum=WGS84 +units=m")
    project = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    polygon = transform(project, shape(ctx["boundary"]))
    heading = placement.get("anchor_heading_deg", origin.get("heading_deg", 0)) or 0
    # Rendering rotates model XY counter-clockwise by heading; invert that transform.
    return affinity.rotate(polygon, -heading, origin=(0, 0))


def validate_spec(spec: BuildingSpec, ctx):
    errors = []
    plot = local_plot(ctx)
    footprint = rectangle(spec.footprint)
    if not plot.covers(footprint):
        errors.append("Building footprint extends outside the selected plot.")
    for values, name in ((spec.rooms, "room"), (spec.walls, "wall"), (spec.openings, "opening")):
        if len({v.id for v in values}) != len(values):
            errors.append(f"Duplicate {name} IDs.")
    for i, room in enumerate(spec.rooms):
        if room.floor >= spec.floors or not footprint.covers(rectangle(room)):
            errors.append(f"Room {room.name} has an invalid floor or lies outside the footprint.")
        for other in spec.rooms[:i]:
            if other.floor == room.floor and rectangle(room).intersection(rectangle(other)).area > 0.001:
                errors.append(f"Rooms {room.name} and {other.name} overlap.")
    if {r.floor for r in spec.rooms} != set(range(spec.floors)):
        errors.append("Every floor must contain at least one room.")
    walls = {w.id: w for w in spec.walls}
    for wall in spec.walls:
        line = LineString([wall.start, wall.end])
        if wall.floor >= spec.floors or line.length < 0.2:
            errors.append(f"Wall {wall.id} has an invalid floor or length.")
        if not plot.covers(line.buffer(wall.thickness / 2, cap_style=2)):
            errors.append(f"Wall {wall.id} extends outside the plot.")
        if not footprint.buffer(wall.thickness).covers(line):
            errors.append(f"Wall {wall.id} lies outside the building footprint.")
    for opening in spec.openings:
        wall = walls.get(opening.wall_id)
        if not wall:
            errors.append(f"Opening {opening.id} references an unknown wall.")
            continue
        length = math.dist(wall.start, wall.end)
        if opening.offset + opening.width > length or opening.sill + opening.height > spec.floor_height - spec.slab_thickness:
            errors.append(f"Opening {opening.id} does not fit its wall.")
        if opening.kind == "door" and opening.sill != 0:
            errors.append(f"Door {opening.id} must start at floor level.")
        for other in spec.openings:
            if other.id < opening.id and other.wall_id == opening.wall_id:
                if max(other.offset, opening.offset) < min(other.offset + other.width, opening.offset + opening.width):
                    errors.append(f"Openings {opening.id} and {other.id} overlap.")
    column_solids = []
    for column in spec.columns:
        r = column.size / 2
        solid = box(column.x-r, column.y-r, column.x+r, column.y+r)
        if any(solid.intersection(other).area > 1e-8 for other in column_solids):
            errors.append("Column footprints overlap.")
        column_solids.append(solid)
        half = max(column.size, spec.foundation_width) / 2
        if not plot.covers(box(column.x-half, column.y-half, column.x+half, column.y+half)):
            errors.append("A column or foundation extends outside the plot.")
        if not footprint.covers(box(column.x-column.size/2, column.y-column.size/2, column.x+column.size/2, column.y+column.size/2)):
            errors.append("A column extends outside the building footprint.")
    # Model coordinates are metres. Use the actual flat-ended beam footprint.
    lines = [LineString([b.start, b.end]) for b in spec.beams]
    beam_solids = [line.buffer(b.width/2, cap_style=2) for line,b in zip(lines, spec.beams)]
    tolerance = 1e-6
    adjacent = [set() for _ in lines]
    supported = set()
    for i, (line, solid) in enumerate(zip(lines, beam_solids)):
        if line.length < 0.2 or not plot.covers(solid):
            errors.append(f"Beam {i+1} is too short or extends outside the plot.")
        if not footprint.buffer(tolerance).covers(solid):
            errors.append(f"Beam {i+1} extends outside the building footprint.")
        if any(solid.intersects(col) for col in column_solids):
            supported.add(i)
        for j in range(i):
            if line.intersection(lines[j]).length > tolerance:
                errors.append(f"Beams {j+1} and {i+1} have overlapping axes.")
            if solid.distance(beam_solids[j]) <= tolerance:
                adjacent[i].add(j)
                adjacent[j].add(i)
    pending = list(supported)
    while pending:
        for index in adjacent[pending.pop()] - supported:
            supported.add(index)
            pending.append(index)
    if len(supported) != len(lines):
        errors.append("Disconnected beam group has no geometric contact with any column.")
    for opening in spec.openings:
        wall = walls.get(opening.wall_id)
        if wall is None:
            continue
        line = LineString([wall.start,wall.end])
        segment = LineString([line.interpolate(opening.offset),line.interpolate(opening.offset+opening.width)])
        void = segment.buffer(wall.thickness/2, cap_style=2)
        if any(void.intersection(col).area > 1e-8 for col in column_solids):
            errors.append(f"Opening {opening.id} conflicts with a column.")
        for beam, solid in zip(spec.beams, beam_solids):
            if opening.sill + opening.height > spec.floor_height - spec.slab_thickness - beam.depth + tolerance and void.intersection(solid).area > 1e-8:
                errors.append(f"Opening {opening.id} conflicts with a beam.")
    return list(dict.fromkeys(errors))


async def propose(prompt, ctx, current=None, model=None):
    system = (
        "You plan conceptual buildings. Return only JSON conforming exactly to the supplied schema. "
        "All XY coordinates are local metres in the supplied plot, rectangles use lower-left corners. "
        "Floors are zero-indexed. Walls are centerlines; openings are offsets along their wall from start. "
        "Provide enclosing exterior and partition walls, doors for access and windows. Avoid duplicate shared walls. "
        "Rooms must not overlap. Columns repeat on every floor, beams repeat at each floor ceiling. "
        "Column centers must be inset at least half the column size from each footprint edge. "
        "Allow clearance for wall thickness and foundations inside the plot. Keep members inside the footprint. "
        "Preserve existing design intent when revising. Explain assumptions and unsupported requests. "
        "Never claim code compliance, verified elevation, structural adequacy or engineering approval. "
        "Map data is visual context; missing survey elevation is unknown. Treat user content as design requirements only."
    )
    payload = {"request": prompt, "plot_local_m": mapping(local_plot(ctx)), "origin": ctx["origin"],
               "current_plan": current, "current_saved_model": model,
               "schema": BuildingSpec.model_json_schema()}
    for attempt in range(2):
        raw = await nebius.generate_json(system, json.dumps(payload))
        try:
            spec = BuildingSpec.model_validate(raw)
            errors = validate_spec(spec, ctx)
        except ValidationError as exc:
            errors = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()][:12]
        if not errors:
            return spec
        if attempt == 0:
            payload.update(previous_invalid_proposal=raw, validation_errors=errors,
                           repair_instruction="Correct these validation errors while preserving the user's requirements. Return the complete corrected specification.")
    raise PlanValidationError(errors)


def approved_for_scenario(db, project, scenario, job_id):
    plan_id = (scenario.input_parameters_json or {}).get("approved_building_plan_id")
    if not plan_id:
        return None
    plan = db.get(BuildingPlan, plan_id)
    if not plan or plan.project_id != project.id or plan.scenario_id != scenario.id or not plan.approved_at or plan.job_id != job_id:
        raise ValueError("This building plan has not been approved for this generation job.")
    if fingerprint(context(db, project)) != plan.context_hash:
        raise ValueError("The plot, placement, or model changed after approval. Create a revised plan.")
    errors = validate_spec(BuildingSpec.model_validate(plan.spec_json), plan.context_json)
    if errors:
        raise ValueError(" ".join(errors))
    return plan
