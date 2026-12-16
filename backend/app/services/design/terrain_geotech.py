"""Survey Terrain, Soil Strata, Groundwater & Foundation System Generators (Plan 03).

Handles:
  - Survey CSV ingestion (local XY/Z or Lat/Lng/Z) with CRS & vertical datum metadata
  - Bilinear terrain elevation sampling and prism cut-and-fill volume computation
  - Borehole locations, stratified soil/rock cutaway blocks & groundwater table planes
  - Terrain-connected Shallow, Deep & Retaining Foundation system generators
  - Automatic terrain-change recalculation (`recalculate_terrain_and_foundations`)
"""

from __future__ import annotations

import csv
import io
import math
from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.hardware_assemblies import _translate_local


class SoilStratum(BaseModel):
    name: str
    soil_type: str = "Silty Clay"
    thickness_m: float = Field(gt=0.1, le=200.0)
    gamma_kn_m3: float = Field(default=18.5, gt=10.0, le=30.0)
    gamma_sat_kn_m3: float = Field(default=20.0, gt=10.0, le=32.0)
    cohesion_kpa: float = Field(default=15.0, ge=0.0, le=2000.0)
    phi_deg: float = Field(default=28.0, ge=0.0, le=50.0)
    es_kpa: float = Field(default=25000.0, gt=500.0, le=5e7)
    color: str = "#8B6F4E"


class BoreholeLog(BaseModel):
    borehole_id: str = "BH-01"
    x_m: float = 0.0
    y_m: float = 0.0
    collar_elev_m: float | None = None
    groundwater_depth_m: float | None = 3.0
    strata: list[SoilStratum] = Field(default_factory=list)


class TerrainSurfaceModel(BaseModel):
    surface_id: str = "existing-ground"
    crs: str = "EPSG:32643"
    vertical_datum: str = "MSL"
    min_x_m: float = -15.0
    max_x_m: float = 15.0
    min_y_m: float = -15.0
    max_y_m: float = 15.0
    elevation_grid: list[list[float]] = Field(
        default_factory=lambda: [[0.0, 0.0, 0.0, 0.0] for _ in range(4)]
    )


class ShallowFoundationSpec(BaseModel):
    assembly_id: str = "fnd-shallow-01"
    name: str = "Shallow Footing Assembly"
    footing_type: Literal[
        "isolated_flat",
        "isolated_stepped",
        "isolated_sloped",
        "combined",
        "strap",
        "strip",
        "raft",
        "ring",
        "grillage",
    ] = "isolated_sloped"
    origin_xy_m: tuple[float, float] = (0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    width_m: float = Field(default=2.4, gt=0.4, le=40.0)
    length_m: float = Field(default=2.4, gt=0.4, le=40.0)
    thickness_m: float = Field(default=0.60, gt=0.15, le=4.0)
    embedment_m: float = Field(default=1.5, ge=0.2, le=10.0)
    ground_elev_m: float = 0.0
    blinding_thk_m: float = Field(default=0.10, ge=0.05, le=0.3)
    column_stub_width_m: float = Field(default=0.45, gt=0.15, le=3.0)
    overdig_m: float = Field(default=0.30, ge=0.0, le=2.0)
    inner_diameter_m: float = Field(default=4.0, ge=0.0, le=30.0)
    outer_diameter_m: float = Field(default=7.0, gt=0.5, le=40.0)
    column_load_kn: float = Field(default=800.0, gt=1.0, le=50000.0)
    soil_bearing_kpa: float = Field(default=200.0, gt=20.0, le=5000.0)
    moment_x_knm: float = 0.0
    moment_y_knm: float = 0.0
    missing_evidence: list[str] = Field(default_factory=list)
    terrain_anchored: bool = True


class DeepFoundationSpec(BaseModel):
    assembly_id: str = "fnd-deep-01"
    name: str = "Deep Foundation System"
    system_type: Literal[
        "pile_group_bored",
        "pile_group_driven",
        "drilled_shaft",
        "micropile",
        "helical_pile",
        "caisson_well",
        "secant_wall",
        "diaphragm_wall",
    ] = "pile_group_bored"
    origin_xy_m: tuple[float, float] = (0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ground_elev_m: float = 0.0
    cutoff_below_ground_m: float = Field(default=1.2, ge=0.0, le=8.0)
    pile_rows: int = Field(default=2, ge=1, le=8)
    pile_cols: int = Field(default=2, ge=1, le=8)
    pile_spacing_m: float = Field(default=1.8, gt=0.4, le=10.0)
    pile_diameter_m: float = Field(default=0.60, gt=0.1, le=8.0)
    pile_length_m: float = Field(default=14.0, gt=1.0, le=60.0)
    cap_thickness_m: float = Field(default=1.0, gt=0.3, le=4.0)
    include_tie_beam: bool = True
    applied_load_kn: float = Field(default=1800.0, gt=10.0, le=100000.0)
    missing_evidence: list[str] = Field(default_factory=list)
    terrain_anchored: bool = True


class RetainingWallSpec(BaseModel):
    assembly_id: str = "ret-wall-01"
    name: str = "Retaining Wall & Drainage Assembly"
    wall_type: Literal[
        "cantilever",
        "gravity",
        "counterfort",
        "mse_geogrid",
        "gabion",
        "sheet_pile_anchored",
        "soil_improvement",
        "crib_wall",
        "soldier_pile",
        "soil_nail",
        "ground_anchor_shotcrete",
        "avalanche_shed",
        "slope_terracing",
        "cutoff_trench",
        "ground_freeze_wall",
    ] = "cantilever"
    origin_xy_m: tuple[float, float] = (0.0, 0.0)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ground_elev_m: float = 0.0
    wall_length_m: float = Field(default=8.0, gt=0.5, le=100.0)
    retained_height_m: float = Field(default=4.5, gt=0.8, le=20.0)
    embedment_m: float = Field(default=1.2, ge=0.2, le=15.0)
    base_width_m: float = Field(default=2.8, gt=0.5, le=12.0)
    stem_thickness_m: float = Field(default=0.40, gt=0.15, le=3.0)
    surcharge_kpa: float = Field(default=10.0, ge=0.0, le=200.0)
    allowable_bearing_kpa: float = Field(default=200.0, gt=20.0, le=2000.0)
    include_shear_key: bool = True
    include_drain: bool = True
    include_backfill_wedge: bool = True
    missing_evidence: list[str] = Field(default_factory=list)
    terrain_anchored: bool = True


def parse_survey_csv(
    csv_text: str,
    *,
    surface_id: str = "survey-ground",
    crs: str = "EPSG:32643",
    vertical_datum: str = "MSL",
    grid_size: int = 8,
) -> TerrainSurfaceModel:
    """Parse scattered or gridded survey CSV points (`x,y,z` or `lng,lat,elev`) into a rectilinear elevation grid."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    points: list[tuple[float, float, float]] = []
    if reader.fieldnames:
        norm = {f.strip().lower(): f for f in reader.fieldnames}
        xk = next((norm[k] for k in ("x", "x_m", "east", "easting", "lng", "lon", "longitude") if k in norm), None)
        yk = next((norm[k] for k in ("y", "y_m", "north", "northing", "lat", "latitude") if k in norm), None)
        zk = next((norm[k] for k in ("z", "z_m", "elev", "elevation", "elevation_m", "rl") if k in norm), None)
        if xk and yk and zk:
            is_geo = xk.lower() in {"lng", "lon", "longitude"}
            raw_pts: list[tuple[float, float, float]] = []
            for row in reader:
                try:
                    raw_pts.append((float(row[xk]), float(row[yk]), float(row[zk])))
                except (TypeError, ValueError):
                    continue
            if raw_pts:
                if is_geo:
                    lat0 = sum(p[1] for p in raw_pts) / len(raw_pts)
                    lng0 = sum(p[0] for p in raw_pts) / len(raw_pts)
                    m_per_lat = 111320.0
                    m_per_lng = 111320.0 * math.cos(math.radians(lat0))
                    points = [((lng - lng0) * m_per_lng, (lat - lat0) * m_per_lat, z) for lng, lat, z in raw_pts]
                else:
                    points = raw_pts

    if not points:
        raise ValueError("Survey CSV must contain valid numeric x/y/z or lng/lat/elev columns.")

    min_x = min(p[0] for p in points)
    max_x = max(p[0] for p in points)
    min_y = min(p[1] for p in points)
    max_y = max(p[1] for p in points)
    if max_x - min_x < 0.5:
        min_x, max_x = min_x - 5.0, max_x + 5.0
    if max_y - min_y < 0.5:
        min_y, max_y = min_y - 5.0, max_y + 5.0

    gs = max(2, min(24, int(grid_size)))
    grid: list[list[float]] = []
    for r in range(gs):
        gy = min_y + (max_y - min_y) * (r / (gs - 1))
        row_vals: list[float] = []
        for c in range(gs):
            gx = min_x + (max_x - min_x) * (c / (gs - 1))
            num = 0.0
            den = 0.0
            exact: float | None = None
            for px, py, pz in points:
                d2 = (gx - px) ** 2 + (gy - py) ** 2
                if d2 < 1e-8:
                    exact = pz
                    break
                w = 1.0 / d2
                num += w * pz
                den += w
            row_vals.append(round(exact if exact is not None else (num / den), 4))
        grid.append(row_vals)

    return TerrainSurfaceModel(
        surface_id=surface_id,
        crs=crs,
        vertical_datum=vertical_datum,
        min_x_m=round(min_x, 3),
        max_x_m=round(max_x, 3),
        min_y_m=round(min_y, 3),
        max_y_m=round(max_y, 3),
        elevation_grid=grid,
    )


def sample_terrain_elevation(surface: TerrainSurfaceModel | None, x_m: float, y_m: float, fallback_z: float = 0.0) -> float:
    """Bilinearly sample terrain surface elevation at local (x_m, y_m)."""
    if surface is None or not surface.elevation_grid:
        return float(fallback_z)
    grid = surface.elevation_grid
    rows = len(grid)
    cols = len(grid[0]) if rows > 0 else 0
    if rows == 0 or cols == 0:
        return float(fallback_z)
    if rows == 1 or cols == 1:
        return float(grid[0][0])

    u = (x_m - surface.min_x_m) / max(1e-6, surface.max_x_m - surface.min_x_m)
    v = (y_m - surface.min_y_m) / max(1e-6, surface.max_y_m - surface.min_y_m)
    u = max(0.0, min(1.0, u))
    v = max(0.0, min(1.0, v))

    fc = u * (cols - 1)
    fr = v * (rows - 1)
    c0, r0 = int(math.floor(fc)), int(math.floor(fr))
    c1, r1 = min(cols - 1, c0 + 1), min(rows - 1, r0 + 1)
    tc, tr = fc - c0, fr - r0

    z00, z10 = float(grid[r0][c0]), float(grid[r0][c1])
    z01, z11 = float(grid[r1][c0]), float(grid[r1][c1])
    return round((1 - tc) * (1 - tr) * z00 + tc * (1 - tr) * z10 + (1 - tc) * tr * z01 + tc * tr * z11, 4)


def compute_cut_and_fill(existing: TerrainSurfaceModel, proposed: TerrainSurfaceModel) -> dict[str, float]:
    """Compute prism cut-and-fill earthwork volumes between existing and proposed ground surfaces."""
    rows = max(2, len(existing.elevation_grid))
    cols = max(2, len(existing.elevation_grid[0]))
    span_x = max(0.1, existing.max_x_m - existing.min_x_m)
    span_y = max(0.1, existing.max_y_m - existing.min_y_m)
    dx = span_x / (cols - 1)
    dy = span_y / (rows - 1)
    cell_area = dx * dy

    cut_m3 = 0.0
    fill_m3 = 0.0
    for r in range(rows - 1):
        for c in range(cols - 1):
            corners = (
                (existing.min_x_m + c * dx, existing.min_y_m + r * dy),
                (existing.min_x_m + (c + 1) * dx, existing.min_y_m + r * dy),
                (existing.min_x_m + c * dx, existing.min_y_m + (r + 1) * dy),
                (existing.min_x_m + (c + 1) * dx, existing.min_y_m + (r + 1) * dy),
            )
            diffs = [
                sample_terrain_elevation(existing, cx, cy) - sample_terrain_elevation(proposed, cx, cy)
                for cx, cy in corners
            ]
            avg_diff = sum(diffs) / 4.0
            if avg_diff >= 0.0:
                cut_m3 += avg_diff * cell_area
            else:
                fill_m3 += (-avg_diff) * cell_area

    return {
        "cut_volume_m3": round(cut_m3, 3),
        "fill_volume_m3": round(fill_m3, 3),
        "net_earthwork_m3": round(cut_m3 - fill_m3, 3),
        "footprint_area_m2": round(span_x * span_y, 2),
    }


def generate_terrain_and_strata_system(
    existing: TerrainSurfaceModel,
    *,
    proposed: TerrainSurfaceModel | None = None,
    boreholes: list[BoreholeLog] | None = None,
    groundwater_elev_m: float | None = None,
) -> dict[str, Any]:
    """Generate 3D editable terrain surface(s), borehole markers, soil/rock strata cutaways, and water table plane."""
    cx = (existing.min_x_m + existing.max_x_m) * 0.5
    cy = (existing.min_y_m + existing.max_y_m) * 0.5
    span_x = max(2.0, existing.max_x_m - existing.min_x_m)
    span_y = max(2.0, existing.max_y_m - existing.min_y_m)
    mean_z = sum(sum(r) for r in existing.elevation_grid) / max(1, len(existing.elevation_grid) * len(existing.elevation_grid[0]))

    earthwork = compute_cut_and_fill(existing, proposed) if proposed else {"cut_volume_m3": 0.0, "fill_volume_m3": 0.0, "net_earthwork_m3": 0.0, "footprint_area_m2": round(span_x * span_y, 2)}
    components: list[dict[str, Any]] = []

    ex_comp = build_geotech_component(
        "geo.terrain.surface",
        component_id=f"{existing.surface_id}",
        variant_id="EXISTING-20x20",
        position_m=(cx, cy, round(mean_z, 4)),
        custom_dimensions={"width_mm": span_x * 1000.0, "height_mm": span_y * 1000.0, "thickness_mm": 120.0},
        crs=existing.crs,
        vertical_datum=existing.vertical_datum,
        elevation_grid=existing.elevation_grid,
        grid_spacing_m=round(span_x / max(1, len(existing.elevation_grid[0]) - 1), 4),
        cut_volume_m3=earthwork["cut_volume_m3"],
        assembly_id="site-terrain",
        assembly_role="existing_ground",
        name_override=f"Existing Terrain Surface ({existing.crs} · {existing.vertical_datum})",
        included_override=False,
    )
    ex_comp["metadata"]["terrain_model"] = existing.model_dump(mode="json")
    components.append(ex_comp)

    if proposed:
        prop_mean = sum(sum(r) for r in proposed.elevation_grid) / max(1, len(proposed.elevation_grid) * len(proposed.elevation_grid[0]))
        prop_comp = build_geotech_component(
            "geo.terrain.surface",
            component_id=f"{proposed.surface_id}",
            variant_id="PROPOSED-20x20",
            position_m=(cx, cy, round(prop_mean, 4)),
            custom_dimensions={"width_mm": span_x * 1000.0, "height_mm": span_y * 1000.0, "thickness_mm": 100.0},
            crs=proposed.crs,
            vertical_datum=proposed.vertical_datum,
            elevation_grid=proposed.elevation_grid,
            fill_volume_m3=earthwork["fill_volume_m3"],
            cut_volume_m3=earthwork["cut_volume_m3"],
            assembly_id="site-terrain",
            assembly_role="proposed_ground",
            color_override="#65A30D",
            name_override=f"Proposed Grade Surface (Cut {earthwork['cut_volume_m3']} / Fill {earthwork['fill_volume_m3']} m³)",
            included_override=True,
        )
        prop_comp["metadata"]["terrain_model"] = proposed.model_dump(mode="json")
        components.append(prop_comp)

    bh_list = list(boreholes or [])
    if bh_list:
        ref_bh = bh_list[0]
        top_z = ref_bh.collar_elev_m if ref_bh.collar_elev_m is not None else sample_terrain_elevation(existing, ref_bh.x_m, ref_bh.y_m, mean_z)
        cur_z = top_z
        for s_idx, layer in enumerate(ref_bh.strata, start=1):
            cz = cur_z - layer.thickness_m * 0.5
            components.append(
                build_geotech_component(
                    "geo.soil.stratum",
                    component_id=f"stratum-{s_idx}-{layer.name.lower().replace(' ', '-')}",
                    variant_id="CLAY-3M",
                    position_m=(cx, cy, round(cz, 4)),
                    custom_dimensions={"width_mm": span_x * 1000.0, "height_mm": span_y * 1000.0, "thickness_mm": layer.thickness_m * 1000.0},
                    custom_material={"grade": f"{layer.soil_type} (gamma={layer.gamma_kn_m3}, phi={layer.phi_deg}°, c={layer.cohesion_kpa} kPa)", "density_kg_m3": layer.gamma_kn_m3 * 101.97},
                    stratum_soil_type=layer.soil_type,
                    crs=existing.crs,
                    vertical_datum=existing.vertical_datum,
                    assembly_id="site-subsurface",
                    assembly_role="soil_stratum",
                    color_override=layer.color,
                    name_override=f"Stratum {s_idx}: {layer.name} ({layer.thickness_m:.1f} m)",
                    included_override=False,
                )
            )
            cur_z -= layer.thickness_m

        for bh in bh_list:
            bh_top = bh.collar_elev_m if bh.collar_elev_m is not None else sample_terrain_elevation(existing, bh.x_m, bh.y_m, mean_z)
            bh_depth = max(3.0, sum(s.thickness_m for s in bh.strata))
            components.append(
                build_geotech_component(
                    "geo.deep.pile",
                    component_id=f"borehole-{bh.borehole_id}",
                    variant_id="MICROPILE-D200-10M",
                    position_m=(bh.x_m, bh.y_m, round(bh_top - bh_depth * 0.5, 4)),
                    custom_dimensions={"diameter_mm": 220.0, "length_mm": bh_depth * 1000.0},
                    custom_material={"family": "earthwork", "grade": f"Borehole Log {bh.borehole_id}", "density_kg_m3": 1900.0, "finish": "Investigation borehole"},
                    crs=existing.crs,
                    vertical_datum=existing.vertical_datum,
                    assembly_id="site-subsurface",
                    assembly_role="borehole",
                    layer_override="grading",
                    color_override="#0EA5E9",
                    name_override=f"Borehole {bh.borehole_id} (Depth {bh_depth:.1f} m)",
                    included_override=False,
                )
            )

    if groundwater_elev_m is not None:
        components.append(
            build_geotech_component(
                "geo.terrain.surface",
                component_id="water-table-surface",
                variant_id="EXISTING-20x20",
                position_m=(cx, cy, round(groundwater_elev_m, 4)),
                custom_dimensions={"width_mm": span_x * 1000.0, "height_mm": span_y * 1000.0, "thickness_mm": 40.0},
                custom_material={"family": "earthwork", "grade": f"Groundwater Level {groundwater_elev_m:.2f} m", "density_kg_m3": 1000.0, "finish": "Phreatic groundwater table"},
                crs=existing.crs,
                vertical_datum=existing.vertical_datum,
                groundwater_elev_m=groundwater_elev_m,
                assembly_id="site-subsurface",
                assembly_role="water_table",
                layer_override="drainage",
                color_override="#38BDF8",
                name_override=f"Groundwater Table (EL {groundwater_elev_m:.2f} m)",
                included_override=False,
            )
        )

    return {"earthwork": earthwork, "components": components}


def generate_shallow_foundation_system(
    spec: ShallowFoundationSpec,
    *,
    terrain: TerrainSurfaceModel | None = None,
) -> dict[str, Any]:
    """Generate a terrain-connected shallow foundation assembly with blinding, footing, stub & excavation volume."""
    from app.services.design.standard_physics_sizer import size_shallow_footing_physics

    asm_id = spec.assembly_id
    gx, gy = spec.origin_xy_m
    z_ground = sample_terrain_elevation(terrain, gx, gy, spec.ground_elev_m) if spec.terrain_anchored and terrain else spec.ground_elev_m

    phys = size_shallow_footing_physics(
        width_m=spec.width_m,
        length_m=spec.length_m,
        thickness_m=spec.thickness_m,
        embedment_m=spec.embedment_m,
        column_load_kn=spec.column_load_kn,
        soil_bearing_kpa=spec.soil_bearing_kpa,
        moment_x_knm=spec.moment_x_knm,
        moment_y_knm=spec.moment_y_knm,
    )
    eff_w = float(phys["width_m"])
    eff_l = float(phys["length_m"])
    eff_thk = float(phys["thickness_m"])

    ft_type = spec.footing_type
    base_z = z_ground - spec.embedment_m
    ft_center_z = base_z + eff_thk * 0.5
    blinding_z = base_z - spec.blinding_thk_m * 0.5

    components: list[dict[str, Any]] = []
    if ft_type == "ring":
        cat_id, var_id = "geo.shallow.raft_ring_grillage", "RING-OD8.0-ID4.8"
        c_dims = {"outer_diameter_mm": spec.outer_diameter_m * 1000.0, "inner_diameter_mm": spec.inner_diameter_m * 1000.0, "thickness_mm": eff_thk * 1000.0}
    elif ft_type in ("raft", "grillage"):
        cat_id, var_id = "geo.shallow.raft_ring_grillage", "RAFT-12x10x0.9" if ft_type == "raft" else "GRILLAGE-3x3"
        c_dims = {"width_mm": eff_w * 1000.0, "height_mm": eff_l * 1000.0, "thickness_mm": eff_thk * 1000.0, "outer_diameter_mm": max(eff_w, eff_l) * 1000.0, "inner_diameter_mm": 0.0}
    elif ft_type in ("combined", "strap", "strip"):
        var_id = "COMB-4.5x2.0" if ft_type == "combined" else ("STRAP-4.0x0.5" if ft_type == "strap" else "STRIP-8.0x1.2")
        cat_id = "geo.shallow.combined_strap_strip"
        c_dims = {"width_mm": eff_w * 1000.0, "height_mm": eff_l * 1000.0, "thickness_mm": eff_thk * 1000.0}
    else:
        cat_id = "geo.shallow.pad_footing"
        var_id = "PAD-FLAT-2x2" if ft_type == "isolated_flat" else ("PAD-STEP-2.5x2.5" if ft_type == "isolated_stepped" else "PAD-SLOPED-2.4x2.4")
        top_w = eff_w * 1000.0 if ft_type == "isolated_flat" else max(spec.column_stub_width_m + 0.15, eff_w * 0.42) * 1000.0
        top_h = eff_l * 1000.0 if ft_type == "isolated_flat" else max(spec.column_stub_width_m + 0.15, eff_l * 0.42) * 1000.0
        c_dims = {"width_mm": eff_w * 1000.0, "height_mm": eff_l * 1000.0, "thickness_mm": eff_thk * 1000.0, "top_width_mm": top_w, "top_height_mm": top_h}

    footing = build_geotech_component(
        cat_id,
        component_id=f"{asm_id}:footing",
        variant_id=var_id,
        position_m=(gx, gy, round(ft_center_z, 4)),
        rotation_deg=spec.rotation_deg,
        custom_dimensions=c_dims,
        crs=terrain.crs if terrain else None,
        vertical_datum=terrain.vertical_datum if terrain else None,
        embedment_m=spec.embedment_m,
        terrain_anchored=spec.terrain_anchored,
        missing_evidence=spec.missing_evidence,
        assembly_id=asm_id,
        assembly_role="shallow_footing",
        name_override=f"{spec.name} ({ft_type.replace('_', ' ').title()})",
    )
    footing["metadata"]["geotech_spec"] = {"kind": "shallow", **spec.model_dump(mode="json")}
    footing["metadata"]["solved_physics"] = {k: v for k, v in phys.items() if k != "geotech_report"}
    components.append(footing)

    blinding = build_geotech_component(
        "geo.earthwork.excavation_fill",
        component_id=f"{asm_id}:blinding",
        variant_id="BLINDING-PCC",
        position_m=(gx, gy, round(blinding_z, 4)),
        rotation_deg=spec.rotation_deg,
        custom_dimensions={"width_mm": (eff_w + 0.2) * 1000.0, "height_mm": (eff_l + 0.2) * 1000.0, "thickness_mm": spec.blinding_thk_m * 1000.0},
        custom_material={"family": "concrete", "grade": "M15 PCC Blinding", "density_kg_m3": 2350.0, "finish": "Lean PCC blinding"},
        layer_override="blinding",
        color_override="#94A3B8",
        assembly_id=asm_id,
        assembly_role="pcc_blinding",
        parent_id=footing["id"],
        host_component_id=footing["id"],
        name_override="PCC Lean Concrete Blinding Bed",
    )
    components.append(blinding)

    # Pedestal / starter column stub reaching up to ground + 0.15m
    ped_h = max(0.30, z_ground + 0.15 - (base_z + eff_thk))
    ped_z = base_z + eff_thk + ped_h * 0.5
    ped = build_geotech_component(
        "geo.shallow.combined_strap_strip",
        component_id=f"{asm_id}:pedestal",
        variant_id="COMB-4.5x2.0",
        position_m=(gx, gy, round(ped_z, 4)),
        rotation_deg=spec.rotation_deg,
        custom_dimensions={"width_mm": spec.column_stub_width_m * 1000.0, "height_mm": spec.column_stub_width_m * 1000.0, "thickness_mm": ped_h * 1000.0},
        layer_override="columns",
        color_override="#9BB3CC",
        assembly_id=asm_id,
        assembly_role="pedestal_stub",
        parent_id=footing["id"],
        host_component_id=footing["id"],
        name_override="Foundation Pedestal Stub",
    )
    components.append(ped)

    ex_w = eff_w + 2.0 * spec.overdig_m
    ex_l = eff_l + 2.0 * spec.overdig_m
    ex_depth = spec.embedment_m + spec.blinding_thk_m
    cut_vol = round(ex_w * ex_l * ex_depth, 3)
    footing_vol = float(footing["universal"]["quantities"]["volume_m3"]) + float(blinding["universal"]["quantities"]["volume_m3"])
    backfill_vol = round(max(0.0, cut_vol - footing_vol), 3)

    excav = build_geotech_component(
        "geo.earthwork.excavation_fill",
        component_id=f"{asm_id}:excavation",
        variant_id="EXCAV-PIT-3x3",
        position_m=(gx, gy, round(z_ground - ex_depth * 0.5, 4)),
        rotation_deg=spec.rotation_deg,
        custom_dimensions={"width_mm": ex_w * 1000.0, "height_mm": ex_l * 1000.0, "thickness_mm": ex_depth * 1000.0},
        cut_volume_m3=cut_vol,
        fill_volume_m3=backfill_vol,
        embedment_m=spec.embedment_m,
        terrain_anchored=True,
        assembly_id=asm_id,
        assembly_role="excavation_pit",
        parent_id=footing["id"],
        host_component_id=footing["id"],
        name_override=f"Foundation Excavation Pit (Cut {cut_vol:.2f} / Backfill {backfill_vol:.2f} m³)",
    )
    components.append(excav)

    return {
        "assembly_id": asm_id,
        "ground_elev_m": z_ground,
        "earthwork": {"cut_volume_m3": cut_vol, "backfill_volume_m3": backfill_vol},
        "solved_physics": phys,
        "components": components,
    }


def generate_deep_foundation_system(
    spec: DeepFoundationSpec,
    *,
    terrain: TerrainSurfaceModel | None = None,
) -> dict[str, Any]:
    """Generate a terrain-connected deep foundation system (piles, shafts, helical, caissons, secant walls + pile cap)."""
    from app.services.design.standard_physics_sizer import size_deep_pile_physics

    asm_id = spec.assembly_id
    gx, gy = spec.origin_xy_m
    z_ground = sample_terrain_elevation(terrain, gx, gy, spec.ground_elev_m) if spec.terrain_anchored and terrain else spec.ground_elev_m

    rows = 1 if spec.system_type == "caisson_well" else spec.pile_rows
    cols = 1 if spec.system_type == "caisson_well" else spec.pile_cols
    phys = size_deep_pile_physics(
        pile_diameter_m=spec.pile_diameter_m,
        pile_length_m=spec.pile_length_m,
        piles_x=cols,
        piles_y=rows,
        applied_load_kn=spec.applied_load_kn,
    )
    eff_pile_len = max(spec.pile_length_m, float(phys["pile_length_m"]))
    eff_cap_thk = max(spec.cap_thickness_m, float(phys["cap_thickness_m"]))

    cap_bot_z = z_ground - spec.cutoff_below_ground_m - eff_cap_thk * 0.5
    if spec.system_type == "caisson_well":
        cap_bot_z = z_ground - 0.5
        cap_w = max(spec.pile_diameter_m + 0.6, 4.0)
        cap_l = cap_w
    else:
        cap_w = max(spec.pile_diameter_m + 0.8, (spec.pile_cols - 1) * spec.pile_spacing_m + spec.pile_diameter_m + 0.8)
        cap_l = max(spec.pile_diameter_m + 0.8, (spec.pile_rows - 1) * spec.pile_spacing_m + spec.pile_diameter_m + 0.8)

    cap = build_geotech_component(
        "geo.deep.caisson_cap",
        component_id=f"{asm_id}:pile-cap",
        variant_id="PILECAP-3.2x3.2x1.1",
        position_m=(gx, gy, round(cap_bot_z + eff_cap_thk * 0.5, 4)),
        rotation_deg=spec.rotation_deg,
        custom_dimensions={"width_mm": cap_w * 1000.0, "height_mm": cap_l * 1000.0, "thickness_mm": eff_cap_thk * 1000.0},
        crs=terrain.crs if terrain else None,
        vertical_datum=terrain.vertical_datum if terrain else None,
        embedment_m=spec.cutoff_below_ground_m + eff_cap_thk,
        terrain_anchored=spec.terrain_anchored,
        missing_evidence=spec.missing_evidence,
        assembly_id=asm_id,
        assembly_role="pile_cap",
        name_override=f"{spec.name} Cap ({cap_w:.1f}×{cap_l:.1f} m)",
    )
    cap["metadata"]["geotech_spec"] = {"kind": "deep", **spec.model_dump(mode="json")}
    cap["metadata"]["solved_physics"] = {k: v for k, v in phys.items() if k != "geotech_report"}
    components: list[dict[str, Any]] = [cap]

    pile_var_map = {
        "pile_group_bored": ("geo.deep.pile", "BORED-D600-15M"),
        "pile_group_driven": ("geo.deep.pile", "DRIVEN-SQ400-12M"),
        "drilled_shaft": ("geo.deep.pile", "DRILLED-SHAFT-1200"),
        "micropile": ("geo.deep.pile", "MICROPILE-D200-10M"),
        "helical_pile": ("geo.deep.pile", "HELICAL-P219-9M"),
        "caisson_well": ("geo.deep.caisson_cap", "WELL-CAISSON-D6x14"),
        "secant_wall": ("geo.deep.caisson_cap", "DIAPHRAGM-6x0.8x18"),
        "diaphragm_wall": ("geo.deep.caisson_cap", "DIAPHRAGM-6x0.8x18"),
    }
    p_cat, p_var = pile_var_map[spec.system_type]
    pile_center_z = cap_bot_z - eff_pile_len * 0.5

    for r in range(rows):
        for c in range(cols):
            ox = (c - (cols - 1) * 0.5) * spec.pile_spacing_m
            oy = (r - (rows - 1) * 0.5) * spec.pile_spacing_m
            wx, wy, wz = _translate_local((gx, gy, round(pile_center_z, 4)), (ox, oy, 0.0), spec.rotation_deg)
            components.append(
                build_geotech_component(
                    p_cat,
                    component_id=f"{asm_id}:pile-r{r + 1}c{c + 1}",
                    variant_id=p_var,
                    position_m=(wx, wy, wz),
                    rotation_deg=spec.rotation_deg,
                    custom_dimensions={"diameter_mm": spec.pile_diameter_m * 1000.0, "length_mm": eff_pile_len * 1000.0},
                    embedment_m=eff_pile_len,
                    terrain_anchored=True,
                    host_component_id=cap["id"],
                    parent_id=cap["id"],
                    assembly_id=asm_id,
                    assembly_role="deep_pile",
                    name_override=f"{spec.system_type.replace('_', ' ').title()} R{r + 1}C{c + 1} (L={eff_pile_len:.1f} m)",
                )
            )

    if spec.include_tie_beam:
        components.append(
            build_geotech_component(
                "geo.shallow.combined_strap_strip",
                component_id=f"{asm_id}:tie-beam",
                variant_id="STRAP-4.0x0.5",
                position_m=(gx, gy, round(cap_bot_z + eff_cap_thk * 0.5, 4)),
                rotation_deg=spec.rotation_deg,
                custom_dimensions={"width_mm": (cap_w + 1.5) * 1000.0, "height_mm": 450.0, "thickness_mm": 550.0},
                host_component_id=cap["id"],
                parent_id=cap["id"],
                assembly_id=asm_id,
                assembly_role="tie_beam",
                layer_override="beams",
                name_override="Foundation Connecting Tie Beam",
            )
        )

    return {"assembly_id": asm_id, "ground_elev_m": z_ground, "solved_physics": phys, "components": components}


def generate_retaining_system(
    spec: RetainingWallSpec,
    *,
    terrain: TerrainSurfaceModel | None = None,
) -> dict[str, Any]:
    """Generate a retaining wall or ground improvement system anchored to terrain toe level."""
    from app.services.design.standard_physics_sizer import size_retaining_wall_physics

    asm_id = spec.assembly_id
    gx, gy = spec.origin_xy_m
    z_ground = sample_terrain_elevation(terrain, gx, gy, spec.ground_elev_m) if spec.terrain_anchored and terrain else spec.ground_elev_m

    phys = size_retaining_wall_physics(
        retained_height_m=spec.retained_height_m,
        base_width_m=spec.base_width_m,
        stem_thickness_m=spec.stem_thickness_m,
        base_thickness_m=min(0.65, max(0.30, spec.retained_height_m * 0.10)),
        surcharge_kpa=spec.surcharge_kpa,
        allowable_bearing_kpa=spec.allowable_bearing_kpa,
    )
    eff_base_w = max(spec.base_width_m, float(phys["base_width_m"]))
    eff_stem_t = max(spec.stem_thickness_m, float(phys["stem_thickness_m"]))

    total_h = spec.retained_height_m + spec.embedment_m
    base_z = z_ground - spec.embedment_m
    components: list[dict[str, Any]] = []

    if spec.wall_type in ("cutoff_trench", "ground_freeze_wall"):
        wall = build_geotech_component(
            "geo.deep.caisson_cap",
            component_id=f"{asm_id}:cutoff-curtain",
            variant_id="DIAPHRAGM-6x0.8x18",
            position_m=(gx, gy, round(base_z + total_h * 0.5, 4)),
            rotation_deg=spec.rotation_deg,
            custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": max(450.0, eff_stem_t * 1000.0), "thickness_mm": total_h * 1000.0},
            embedment_m=spec.embedment_m,
            terrain_anchored=spec.terrain_anchored,
            missing_evidence=spec.missing_evidence,
            assembly_id=asm_id,
            assembly_role="cutoff_wall",
            name_override=f"{spec.wall_type.replace('_', ' ').title()} Barrier (L={spec.wall_length_m:.1f} m, H={total_h:.1f} m)",
        )
        wall["metadata"]["geotech_spec"] = {"kind": "retaining", **spec.model_dump(mode="json")}
        components.append(wall)
    elif spec.wall_type in ("sheet_pile_anchored", "soldier_pile"):
        is_soldier = spec.wall_type == "soldier_pile"
        wall = build_geotech_component(
            "geo.retaining.sheet_pile_anchor_drain",
            component_id=f"{asm_id}:sheet-pile",
            variant_id="AZ18-H10M",
            position_m=(gx, gy, round(base_z + total_h * 0.5, 4)),
            rotation_deg=spec.rotation_deg,
            custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": 420.0, "thickness_mm": total_h * 1000.0},
            embedment_m=spec.embedment_m,
            terrain_anchored=spec.terrain_anchored,
            missing_evidence=spec.missing_evidence,
            assembly_id=asm_id,
            assembly_role="retaining_stem",
            name_override=f"{'Soldier Pile & Lagging Wall' if is_soldier else 'Interlocking Sheet-Pile Wall'} (L={spec.wall_length_m:.1f} m, H={total_h:.1f} m)",
        )
        wall["metadata"]["geotech_spec"] = {"kind": "retaining", **spec.model_dump(mode="json")}
        components.append(wall)
        if is_soldier:
            n_sp = max(2, min(6, int(spec.wall_length_m / 2.5) + 1))
            for pi in range(n_sp):
                px_off = -spec.wall_length_m * 0.42 + (pi / max(1, n_sp - 1)) * (spec.wall_length_m * 0.84)
                px, py, pz = _translate_local((gx, gy, round(base_z + total_h * 0.5, 4)), (px_off, -0.22, 0.0), spec.rotation_deg)
                components.append(
                    build_geotech_component(
                        "geo.deep.pile",
                        component_id=f"{asm_id}:soldier-pile-{pi+1}",
                        variant_id="DRILLED-SHAFT-1200",
                        position_m=(px, py, pz),
                        rotation_deg=spec.rotation_deg,
                        custom_dimensions={"diameter_mm": 450.0, "length_mm": total_h * 1000.0},
                        host_component_id=wall["id"],
                        parent_id=wall["id"],
                        assembly_id=asm_id,
                        assembly_role="soldier_pile",
                        name_override=f"Soldier Pile Kingpost SP{pi+1}",
                    )
                )
        # Ground tieback anchors at top third
        for a_idx, ax in enumerate((-spec.wall_length_m * 0.25, spec.wall_length_m * 0.25), start=1):
            wx, wy, wz = _translate_local((gx, gy, round(z_ground + spec.retained_height_m * 0.6, 4)), (ax, 3.0, 0.0), spec.rotation_deg)
            components.append(
                build_geotech_component(
                    "geo.retaining.sheet_pile_anchor_drain",
                    component_id=f"{asm_id}:tieback-{a_idx}",
                    variant_id="TIEBACK-12M",
                    position_m=(wx, wy, wz),
                    rotation_deg=(spec.rotation_deg[0] + 70.0, spec.rotation_deg[1], spec.rotation_deg[2]),
                    custom_dimensions={"diameter_mm": 130.0, "length_mm": 7000.0},
                    host_component_id=wall["id"],
                    parent_id=wall["id"],
                    assembly_id=asm_id,
                    assembly_role="tieback_anchor",
                    name_override=f"Tieback Ground Anchor {a_idx}",
                )
            )
    else:
        var_map = {
            "cantilever": "CANT-H4.5M",
            "gravity": "GRAV-H3.0M",
            "counterfort": "COUNTERFORT-H7.0M",
            "mse_geogrid": "MSE-GEOGRID-H6M",
            "gabion": "GABION-2x1x1",
            "soil_improvement": "MSE-GEOGRID-H6M",
            "crib_wall": "GABION-2x1x1",
            "slope_terracing": "GRAV-H3.0M",
            "soil_nail": "CANT-H4.5M",
            "ground_anchor_shotcrete": "CANT-H4.5M",
            "avalanche_shed": "COUNTERFORT-H7.0M",
        }
        base_thk = min(0.85, max(0.30, float(phys["base_thickness_m"])))
        stem_h = max(0.5, total_h - base_thk)
        wall = build_geotech_component(
            "geo.retaining.wall",
            component_id=f"{asm_id}:stem",
            variant_id=var_map.get(spec.wall_type, "CANT-H4.5M"),
            position_m=(gx, gy, round(base_z + base_thk + stem_h * 0.5, 4)),
            rotation_deg=spec.rotation_deg,
            custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": eff_stem_t * 1000.0, "thickness_mm": stem_h * 1000.0},
            embedment_m=spec.embedment_m,
            terrain_anchored=spec.terrain_anchored,
            missing_evidence=spec.missing_evidence,
            assembly_id=asm_id,
            assembly_role="retaining_stem",
            name_override=f"{spec.wall_type.replace('_', ' ').title()} Wall Stem (H={spec.retained_height_m:.1f} m)",
        )
        wall["metadata"]["geotech_spec"] = {"kind": "retaining", **spec.model_dump(mode="json")}
        wall["metadata"]["solved_physics"] = {k: v for k, v in phys.items() if k != "geotech_report"}
        components.append(wall)
        if spec.wall_type in ("soil_nail", "ground_anchor_shotcrete"):
            for row_i, z_frac in enumerate((0.35, 0.72), start=1):
                for col_i, ax in enumerate((-spec.wall_length_m * 0.25, spec.wall_length_m * 0.25), start=1):
                    wx, wy, wz = _translate_local((gx, gy, round(z_ground + spec.retained_height_m * z_frac, 4)), (ax, 3.0, 0.0), spec.rotation_deg)
                    components.append(
                        build_geotech_component(
                            "geo.retaining.sheet_pile_anchor_drain",
                            component_id=f"{asm_id}:nail-{row_i}-{col_i}",
                            variant_id="TIEBACK-12M",
                            position_m=(wx, wy, wz),
                            rotation_deg=(spec.rotation_deg[0] + 75.0, spec.rotation_deg[1], spec.rotation_deg[2]),
                            custom_dimensions={"diameter_mm": 90.0, "length_mm": 6500.0},
                            host_component_id=wall["id"],
                            parent_id=wall["id"],
                            assembly_id=asm_id,
                            assembly_role="soil_nail_tendon",
                            name_override=f"{spec.wall_type.replace('_', ' ').title()} Bar R{row_i}-C{col_i}",
                        )
                    )
        elif spec.wall_type == "avalanche_shed":
            rx, ry, rz = _translate_local((gx, gy, round(base_z + total_h + 0.35, 4)), (0.0, -eff_base_w * 0.85, 0.0), spec.rotation_deg)
            components.append(
                build_geotech_component(
                    "geo.shallow.combined_strap_strip",
                    component_id=f"{asm_id}:snow-gallery-roof",
                    variant_id="STRIP-8.0x1.2",
                    position_m=(rx, ry, rz),
                    rotation_deg=(spec.rotation_deg[0] - 14.0, spec.rotation_deg[1], spec.rotation_deg[2]),
                    custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": max(3.5, eff_base_w * 1.6) * 1000.0, "thickness_mm": 550.0},
                    host_component_id=wall["id"],
                    parent_id=wall["id"],
                    assembly_id=asm_id,
                    assembly_role="avalanche_roof_gallery",
                    layer_override="retaining_walls",
                    name_override="Sloped Reinforced Concrete Snow-Gallery Roof",
                )
            )

        # Base slab (toe + heel)
        heel_offset = eff_base_w * 0.25
        bx, by, bz = _translate_local((gx, gy, round(base_z + base_thk * 0.5, 4)), (0.0, heel_offset, 0.0), spec.rotation_deg)
        components.append(
            build_geotech_component(
                "geo.shallow.combined_strap_strip",
                component_id=f"{asm_id}:base-slab",
                variant_id="STRIP-8.0x1.2",
                position_m=(bx, by, bz),
                rotation_deg=spec.rotation_deg,
                custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": eff_base_w * 1000.0, "thickness_mm": base_thk * 1000.0},
                host_component_id=wall["id"],
                parent_id=wall["id"],
                assembly_id=asm_id,
                assembly_role="retaining_base",
                layer_override="retaining_walls",
                name_override="Retaining Wall Base (Toe + Heel)",
            )
        )
        if spec.include_shear_key:
            kx, ky, kz = _translate_local((gx, gy, round(base_z - 0.25, 4)), (0.0, heel_offset, 0.0), spec.rotation_deg)
            components.append(
                build_geotech_component(
                    "geo.shallow.combined_strap_strip",
                    component_id=f"{asm_id}:shear-key",
                    variant_id="STRAP-4.0x0.5",
                    position_m=(kx, ky, kz),
                    rotation_deg=spec.rotation_deg,
                    custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": 450.0, "thickness_mm": 500.0},
                    host_component_id=wall["id"],
                    parent_id=wall["id"],
                    assembly_id=asm_id,
                    assembly_role="shear_key",
                    layer_override="retaining_walls",
                    name_override="Base Shear Key",
                )
            )

    if spec.include_drain:
        dx, dy, dz = _translate_local((gx, gy, round(base_z + 0.70, 4)), (0.0, 0.55, 0.0), spec.rotation_deg)
        components.append(
            build_geotech_component(
                "geo.retaining.sheet_pile_anchor_drain",
                component_id=f"{asm_id}:subsoil-drain",
                variant_id="FRENCH-DRAIN-6M",
                position_m=(dx, dy, dz),
                rotation_deg=spec.rotation_deg,
                custom_dimensions={"width_mm": spec.wall_length_m * 1000.0, "height_mm": 450.0, "thickness_mm": 450.0},
                color_override="#38BDF8",
                layer_override="drainage",
                host_component_id=components[0]["id"],
                parent_id=components[0]["id"],
                assembly_id=asm_id,
                assembly_role="subsoil_drain",
                name_override="Subsoil French Drain & Gravel Pack",
            )
        )

    if spec.include_backfill_wedge:
        bf_w = spec.wall_length_m
        bf_d = max(1.0, eff_base_w * 0.75)
        bf_h = spec.retained_height_m
        fill_vol = round(bf_w * bf_d * bf_h, 3)
        fx, fy, fz = _translate_local((gx, gy, round(z_ground + bf_h * 0.5, 4)), (0.0, bf_d * 0.5 + eff_stem_t * 0.5, 0.0), spec.rotation_deg)
        components.append(
            build_geotech_component(
                "geo.earthwork.excavation_fill",
                component_id=f"{asm_id}:backfill",
                variant_id="BACKFILL-3x3",
                position_m=(fx, fy, fz),
                rotation_deg=spec.rotation_deg,
                custom_dimensions={"width_mm": bf_w * 1000.0, "height_mm": bf_d * 1000.0, "thickness_mm": bf_h * 1000.0},
                fill_volume_m3=fill_vol,
                layer_override="backfill",
                color_override="#D97706",
                host_component_id=components[0]["id"],
                parent_id=components[0]["id"],
                assembly_id=asm_id,
                assembly_role="retained_backfill",
                name_override=f"Select Granular Backfill ({fill_vol:.1f} m³)",
            )
        )

    return {"assembly_id": asm_id, "ground_elev_m": z_ground, "solved_physics": phys, "components": components}


def recalculate_terrain_and_foundations(
    document: dict[str, Any],
    *,
    updated_terrain: TerrainSurfaceModel | None = None,
    ground_delta_m: float | None = None,
) -> dict[str, Any]:
    """Recalculate terrain elevation surfaces, anchored foundation geometry, and cut/fill quantities."""
    doc = deepcopy(document)
    components = list(doc.get("components") or [])

    active_terrain = updated_terrain
    if active_terrain is None:
        for comp in components:
            tm = (comp.get("metadata") or {}).get("terrain_model")
            if isinstance(tm, dict):
                active_terrain = TerrainSurfaceModel.model_validate(tm)
                break

    if active_terrain is not None and ground_delta_m is not None and abs(ground_delta_m) > 1e-6:
        active_terrain = TerrainSurfaceModel(
            surface_id=active_terrain.surface_id,
            crs=active_terrain.crs,
            vertical_datum=active_terrain.vertical_datum,
            min_x_m=active_terrain.min_x_m,
            max_x_m=active_terrain.max_x_m,
            min_y_m=active_terrain.min_y_m,
            max_y_m=active_terrain.max_y_m,
            elevation_grid=[[round(v + ground_delta_m, 4) for v in row] for row in active_terrain.elevation_grid],
        )

    # Shift existing/proposed terrain components if uniform delta applied
    for comp in components:
        role = ((comp.get("universal") or {}).get("construction") or {}).get("assembly_role")
        if role in ("existing_ground", "proposed_ground") and active_terrain is not None:
            if ground_delta_m is not None and abs(ground_delta_m) > 1e-6:
                comp["transform"]["position"][2] = round(float(comp["transform"]["position"][2]) + ground_delta_m, 4)
            comp["metadata"]["terrain_model"] = active_terrain.model_dump(mode="json")
            comp["universal"]["geometry"]["elevation_grid"] = active_terrain.elevation_grid

    # Identify anchored geotechnical assemblies
    anchors: dict[str, dict[str, Any]] = {}
    for comp in components:
        gspec = (comp.get("metadata") or {}).get("geotech_spec")
        if isinstance(gspec, dict):
            asm_id = str(gspec.get("assembly_id") or (comp.get("universal") or {}).get("construction", {}).get("assembly_id") or "")
            if asm_id:
                anchors[asm_id] = gspec

    if not anchors:
        doc["components"] = components
        return {"document": doc, "recalculated_assemblies": 0}

    rebuilt_by_asm: dict[str, list[dict[str, Any]]] = {}
    for asm_id, raw in anchors.items():
        gs = deepcopy(raw)
        kind = gs.pop("kind", "shallow")
        if active_terrain is None and ground_delta_m is not None:
            gs["ground_elev_m"] = float(gs.get("ground_elev_m", 0.0)) + ground_delta_m
        if kind == "shallow":
            res = generate_shallow_foundation_system(ShallowFoundationSpec.model_validate(gs), terrain=active_terrain)
        elif kind == "deep":
            res = generate_deep_foundation_system(DeepFoundationSpec.model_validate(gs), terrain=active_terrain)
        else:
            res = generate_retaining_system(RetainingWallSpec.model_validate(gs), terrain=active_terrain)
        rebuilt_by_asm[asm_id] = res["components"]

    next_components: list[dict[str, Any]] = []
    emitted: set[str] = set()
    for comp in components:
        asm_id = str((comp.get("universal") or {}).get("construction", {}).get("assembly_id") or (comp.get("metadata") or {}).get("assembly_id") or "")
        if asm_id in rebuilt_by_asm:
            if asm_id not in emitted:
                next_components.extend(rebuilt_by_asm[asm_id])
                emitted.add(asm_id)
            continue
        next_components.append(comp)

    doc["components"] = next_components
    return {
        "document": doc,
        "recalculated_assemblies": len(rebuilt_by_asm),
        "terrain": active_terrain.model_dump(mode="json") if active_terrain else None,
    }
