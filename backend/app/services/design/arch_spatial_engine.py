"""Deterministic Architecture Studio Spatial Layout & Parametric BIM Engine.

Generates code-aware, non-overlapping multi-storey spatial programs (rooms,
circulation corridors, egress cores, walls, curtain walls, doors, windows,
roofs, elevators, and ADA ramps) backed by registered ``arch_*`` catalog
assemblies that pass the 6-gate Pre-Save BIM QA firewall with zero critical
clashes and zero floating parts.
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Literal

from pydantic import Field, model_validator

from app.services.design.arch_catalog import build_arch_component
from app.services.design.arch_parametric import (
    sync_openings_and_wall_finishes,
    update_floor_heights_and_envelope,
)
from app.services.governance.models import InputSourceLiteral, StrictModel

JurisdictionLiteral = Literal["IN", "US", "EU", "UK"]
RoofTypeLiteral = Literal["flat", "gable", "hip", "standing_seam"]
FacadeCardinalLiteral = Literal["N", "S", "E", "W"]
RoomZoneLiteral = Literal[
    "office",
    "lobby",
    "corridor",
    "core_stair",
    "core_elevator",
    "restroom",
    "meeting",
    "residential",
    "retail",
    "mechanical",
    "classroom",
    "storage",
]
OccupancyGroupLiteral = Literal[
    "business",
    "residential",
    "mercantile",
    "assembly",
    "institutional",
    "industrial",
    "educational",
    "storage",
]

_DEFAULT_OCCUPANCY_LOAD_M2_PER_PERSON: dict[str, float] = {
    "office": 10.0,
    "lobby": 2.8,
    "corridor": 0.0,  # circulation excluded from net occupant load double-counting
    "core_stair": 0.0,
    "core_elevator": 0.0,
    "restroom": 0.0,
    "meeting": 1.85,
    "residential": 12.5,
    "retail": 3.0,
    "mechanical": 28.0,
    "classroom": 4.0,
    "storage": 30.0,
}


class ThermalLayerSpec(StrictModel):
    name: str = Field(min_length=1)
    thickness_m: float = Field(gt=0.0, le=2.0)
    k_w_mk: float = Field(gt=0.005, le=400.0)
    material: str = "generic_layer"


def default_exterior_wall_layers() -> list[ThermalLayerSpec]:
    return [
        ThermalLayerSpec(name="Exterior Acrylic Render", thickness_m=0.015, k_w_mk=0.72, material="cement_render"),
        ThermalLayerSpec(name="AAC Autoclaved Block + Air Cavity", thickness_m=0.200, k_w_mk=0.16, material="aac_block"),
        ThermalLayerSpec(name="Interior Gypsum Plaster", thickness_m=0.015, k_w_mk=0.51, material="gypsum_plaster"),
    ]


class WallAssemblySpec(StrictModel):
    assembly_id: str = "WALL-EXT-AAC-230"
    catalog_id: str = "arch_masonry_cavity_wall"
    variant_id: str = "EXT-AAC-230-CAVITY"
    thickness_m: float = Field(default=0.23, gt=0.05, le=0.8)
    layers: list[ThermalLayerSpec] = Field(default_factory=default_exterior_wall_layers)
    r_si_m2k_w: float = Field(default=0.13, gt=0.0, le=1.0)
    r_se_m2k_w: float = Field(default=0.04, gt=0.0, le=1.0)

    def u_value_w_m2k(self) -> float:
        r_tot = self.r_si_m2k_w + self.r_se_m2k_w + sum(ly.thickness_m / ly.k_w_mk for ly in self.layers)
        return 1.0 / r_tot


class OpeningScheduleItem(StrictModel):
    opening_id: str = Field(min_length=1)
    kind: Literal["door", "window"]
    host_wall_id: str = Field(min_length=1)
    storey_index: int = Field(ge=0)
    facade_cardinal: Literal["N", "S", "E", "W", "INT"]
    offset_m: float
    width_m: float = Field(gt=0.2, le=12.0)
    height_m: float = Field(gt=0.2, le=8.0)
    sill_height_m: float = Field(default=0.0, ge=0.0, le=5.0)
    u_value_w_m2k: float = Field(default=1.8, gt=0.2, le=7.0)
    shgc: float = Field(default=0.35, ge=0.0, le=0.95)
    vlt: float = Field(default=0.65, ge=0.0, le=0.95)
    catalog_id: str
    variant_id: str
    room_name: str | None = None
    fire_rating_min: int = Field(default=0, ge=0, le=240)
    accessible: bool = True


class RoomZoneSpec(StrictModel):
    room_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    zone_type: RoomZoneLiteral
    storey_index: int = Field(ge=0)
    x_min_m: float
    y_min_m: float
    x_max_m: float
    y_max_m: float
    area_m2: float = Field(gt=0.0)
    target_area_m2: float = Field(gt=0.0)
    occupancy_load_factor_m2_per_person: float = Field(ge=0.0)
    clear_height_m: float = Field(gt=1.8, le=24.0)
    daylight_required: bool = True

    @model_validator(mode="after")
    def _check_bounds(self) -> "RoomZoneSpec":
        if self.x_max_m <= self.x_min_m or self.y_max_m <= self.y_min_m:
            raise ValueError(f"Room '{self.room_id}' has degenerate bounds.")
        return self


class WallSegmentSpec(StrictModel):
    wall_id: str = Field(min_length=1)
    storey_index: int = Field(ge=0)
    start_xy: tuple[float, float]
    end_xy: tuple[float, float]
    length_m: float = Field(gt=0.0)
    height_m: float = Field(gt=0.0)
    thickness_m: float = Field(gt=0.0)
    facade_cardinal: Literal["N", "S", "E", "W", "INT"]
    is_exterior: bool
    is_curtain_wall: bool = False
    catalog_id: str
    variant_id: str
    assembly_id: str
    hosted_opening_ids: list[str] = Field(default_factory=list)


class StoreySpec(StrictModel):
    storey_index: int = Field(ge=0)
    name: str = Field(min_length=1)
    elevation_m: float = Field(ge=0.0)
    floor_to_floor_m: float = Field(gt=2.2, le=24.0)
    slab_thickness_m: float = Field(gt=0.05, le=1.0)
    clear_height_m: float = Field(gt=2.0, le=24.0)
    gross_area_m2: float = Field(gt=0.0)
    net_usable_area_m2: float = Field(gt=0.0)
    rooms: list[RoomZoneSpec] = Field(default_factory=list)
    wall_ids: list[str] = Field(default_factory=list)


class SpatialProgramSpec(StrictModel):
    project_name: str = Field(default="Architecture Studio Building", min_length=1, max_length=200)
    jurisdiction: JurisdictionLiteral = "IN"
    occupancy_group: OccupancyGroupLiteral = "business"
    plot_width_m: float = Field(default=32.0, gt=4.0, le=500.0)
    plot_depth_m: float = Field(default=24.0, gt=4.0, le=500.0)
    building_width_m: float = Field(default=24.0, gt=4.0, le=400.0)
    building_depth_m: float = Field(default=16.0, gt=4.0, le=400.0)
    setback_front_m: float = Field(default=4.5, ge=0.0, le=100.0)
    setback_rear_m: float = Field(default=3.5, ge=0.0, le=100.0)
    setback_left_m: float = Field(default=4.0, ge=0.0, le=100.0)
    setback_right_m: float = Field(default=4.0, ge=0.0, le=100.0)
    num_storeys: int = Field(default=3, ge=1, le=60)
    floor_to_floor_m: float = Field(default=3.6, ge=2.4, le=24.0)
    slab_thickness_m: float = Field(default=0.20, gt=0.08, le=0.6)
    roof_type: RoofTypeLiteral = "flat"
    roof_pitch_deg: float = Field(default=1.5, ge=0.0, le=45.0)
    curtain_wall_facades: list[FacadeCardinalLiteral] = Field(default_factory=lambda: ["S"])
    target_wwr: float = Field(default=0.35, ge=0.05, le=0.85)
    corridor_width_m: float = Field(default=2.4, ge=1.2, le=6.0)
    include_elevator: bool = True
    include_ada_ramp: bool = True
    ada_ramp_slope_ratio: float = Field(default=1.0 / 12.0, gt=0.01, le=0.25)
    wall_assembly: WallAssemblySpec = Field(default_factory=WallAssemblySpec)
    glazing_u_value_w_m2k: float = Field(default=1.8, gt=0.2, le=6.5)
    glazing_shgc: float = Field(default=0.35, gt=0.05, le=0.95)
    glazing_vlt: float = Field(default=0.65, gt=0.05, le=0.95)
    int_wall_thickness_m: float = Field(default=0.125, gt=0.05, le=0.4)
    room_width_overrides: dict[str, float] = Field(default_factory=dict)
    wall_offset_overrides: dict[str, float] = Field(default_factory=dict)
    input_sources: dict[str, InputSourceLiteral] = Field(default_factory=dict)

    @property
    def plot_area_m2(self) -> float:
        return round(self.plot_width_m * self.plot_depth_m, 4)

    @property
    def footprint_area_m2(self) -> float:
        return round(self.building_width_m * self.building_depth_m, 4)

    @model_validator(mode="after")
    def _validate_envelope(self) -> "SpatialProgramSpec":
        if self.building_width_m > self.plot_width_m:
            raise ValueError("building_width_m cannot exceed plot_width_m.")
        if self.building_depth_m > self.plot_depth_m:
            raise ValueError("building_depth_m cannot exceed plot_depth_m.")
        if self.corridor_width_m >= self.building_depth_m * 0.55:
            raise ValueError("corridor_width_m must be less than 55% of building_depth_m.")
        return self


class ArchSpatialModel(StrictModel):
    spec: SpatialProgramSpec
    storeys: list[StoreySpec]
    rooms: list[RoomZoneSpec]
    walls: list[WallSegmentSpec]
    openings: list[OpeningScheduleItem]
    components: list[dict[str, Any]]
    document: dict[str, Any]
    metrics: dict[str, Any]
    summary: str


def _assert_non_overlapping_rooms(rooms: list[RoomZoneSpec], expected_area_m2: float) -> None:
    by_storey: dict[int, list[RoomZoneSpec]] = {}
    for rm in rooms:
        by_storey.setdefault(rm.storey_index, []).append(rm)

    for st_idx, st_rooms in by_storey.items():
        total = sum(r.area_m2 for r in st_rooms)
        if abs(total - expected_area_m2) > 1e-3:
            raise ValueError(
                f"Storey {st_idx} room area sum {total:.4f} m2 != expected footprint {expected_area_m2:.4f} m2."
            )
        for i in range(len(st_rooms)):
            a = st_rooms[i]
            for j in range(i + 1, len(st_rooms)):
                b = st_rooms[j]
                ix = max(0.0, min(a.x_max_m, b.x_max_m) - max(a.x_min_m, b.x_min_m))
                iy = max(0.0, min(a.y_max_m, b.y_max_m) - max(a.y_min_m, b.y_min_m))
                if ix * iy > 1e-6:
                    raise ValueError(f"Rooms '{a.room_id}' and '{b.room_id}' overlap by {ix * iy:.4f} m2.")


def _wall_orientation(start_xy: tuple[float, float], end_xy: tuple[float, float]) -> tuple[float, float, float, float]:
    dx = end_xy[0] - start_xy[0]
    dy = end_xy[1] - start_xy[1]
    length = math.hypot(dx, dy)
    angle_deg = math.degrees(math.atan2(dy, dx))
    cx = 0.5 * (start_xy[0] + end_xy[0])
    cy = 0.5 * (start_xy[1] + end_xy[1])
    return length, angle_deg, cx, cy


def _room_slices_with_overrides(
    names_and_weights: list[tuple[str, str, RoomZoneLiteral, float, bool]],
    total_span: float,
    x0: float,
    overrides: dict[str, float],
) -> list[tuple[str, str, RoomZoneLiteral, float, float, bool]]:
    """Partition [x0, x0 + total_span] deterministically while honoring any positive width overrides."""
    fixed_total = 0.0
    flex_weight = 0.0
    widths: dict[str, float] = {}
    for key, _, _, weight, _ in names_and_weights:
        ov = overrides.get(key)
        if ov is not None and 1.2 <= ov <= total_span - 1.2 * (len(names_and_weights) - 1):
            widths[key] = float(ov)
            fixed_total += float(ov)
        else:
            flex_weight += weight

    rem = max(1.0, total_span - fixed_total)
    out: list[tuple[str, str, RoomZoneLiteral, float, float, bool]] = []
    cur = x0
    for idx, (key, label, ztype, weight, dl) in enumerate(names_and_weights):
        if idx == len(names_and_weights) - 1:
            w = max(0.8, (x0 + total_span) - cur)
        elif key in widths:
            w = widths[key]
        else:
            w = rem * (weight / max(1e-6, flex_weight))
        out.append((key, label, ztype, round(cur, 4), round(cur + w, 4), dl))
        cur += w
    return out


def generate_arch_spatial_model(
    spec: SpatialProgramSpec | dict[str, Any] | None = None,
    **overrides: Any,
) -> ArchSpatialModel:
    """Generate a complete multi-storey architectural spatial layout & BIM document."""
    if spec is None:
        cfg = SpatialProgramSpec(**overrides)
    elif isinstance(spec, SpatialProgramSpec):
        cfg = spec.model_copy(update=overrides) if overrides else spec
    elif isinstance(spec, dict):
        merged = {**spec, **overrides}
        cfg = SpatialProgramSpec.model_validate(merged)
    else:
        raise TypeError("spec must be SpatialProgramSpec, dict, or None.")

    W = cfg.building_width_m
    D = cfg.building_depth_m
    hw = 0.5 * W
    hd = 0.5 * D
    corr_w = min(cfg.corridor_width_m, D * 0.35)
    corr_shift = float(cfg.wall_offset_overrides.get("corridor_center_y_m", 0.0))
    max_shift = max(0.0, 0.5 * (D - corr_w) - 2.4)
    corr_shift = max(-max_shift, min(max_shift, corr_shift))

    y_corr_min = round(corr_shift - 0.5 * corr_w, 4)
    y_corr_max = round(corr_shift + 0.5 * corr_w, 4)

    clear_h = round(cfg.floor_to_floor_m - cfg.slab_thickness_m, 4)
    footprint_area = round(W * D, 4)
    curtain_set = set(cfg.curtain_wall_facades)

    storeys: list[StoreySpec] = []
    all_rooms: list[RoomZoneSpec] = []
    all_walls: list[WallSegmentSpec] = []
    all_openings: list[OpeningScheduleItem] = []
    components: list[dict[str, Any]] = []

    wall_thk_ext = cfg.wall_assembly.thickness_m
    wall_thk_int = cfg.int_wall_thickness_m

    for s_idx in range(cfg.num_storeys):
        z_base = round(s_idx * cfg.floor_to_floor_m, 4)
        z_wall_bot = round(z_base + cfg.slab_thickness_m, 4)
        wall_h = round(cfg.floor_to_floor_m - cfg.slab_thickness_m, 4)
        storey_name = "Ground Floor" if s_idx == 0 else f"Level {s_idx + 1}"

        # 1. Floor finish / continuous storey slab base (ground at z=0.0)
        floor_comp = build_arch_component(
            catalog_id="arch_floor_ceiling_finish",
            variant_id="FLR-VITRIFIED-600",
            component_id=f"arch_floor_s{s_idx}",
            name=f"{storey_name} Floor Finish Slab",
            layer="finishes",
            category="floor_finish",
            position_m=(0.0, 0.0, round(z_base + 0.5 * cfg.slab_thickness_m, 4)),
            dimension_overrides_mm={
                "width_mm": round(W * 1000.0, 1),
                "length_mm": round(D * 1000.0, 1),
                "thickness_mm": round(cfg.slab_thickness_m * 1000.0, 1),
            },
            floor_index=s_idx,
            room_name=f"{storey_name} Plate",
            room_zone="floor_plate",
            extras={"area_m2": footprint_area, "z_base_m": z_base},
        )
        components.append(floor_comp)

        # 2. Non-overlapping room zones covering 100% of W x D
        st_rooms: list[RoomZoneSpec] = []

        # 2a. Central East-West Corridor
        corr_room = RoomZoneSpec(
            room_id=f"rm_s{s_idx}_corridor",
            name=f"{storey_name} Central Corridor",
            zone_type="corridor",
            storey_index=s_idx,
            x_min_m=-hw,
            y_min_m=y_corr_min,
            x_max_m=hw,
            y_max_m=y_corr_max,
            area_m2=round(W * (y_corr_max - y_corr_min), 4),
            target_area_m2=round(W * corr_w, 4),
            occupancy_load_factor_m2_per_person=_DEFAULT_OCCUPANCY_LOAD_M2_PER_PERSON["corridor"],
            clear_height_m=clear_h,
            daylight_required=False,
        )
        st_rooms.append(corr_room)

        # 2b. South Wing rooms
        if cfg.occupancy_group == "educational":
            if s_idx == 0:
                south_defs: list[tuple[str, str, RoomZoneLiteral, float, bool]] = [
                    ("lobby", "Main Entrance Lobby", "lobby", 0.25, True),
                    ("south_classroom_a", "Classroom A", "classroom", 0.25, True),
                    ("south_classroom_b", "Classroom B", "classroom", 0.25, True),
                    ("south_faculty", "Faculty & Admin Office", "office", 0.25, True),
                ]
            else:
                south_defs = [
                    ("south_classroom_w", f"L{s_idx + 1} Classroom West", "classroom", 0.25, True),
                    ("south_classroom_m", f"L{s_idx + 1} Classroom Central", "classroom", 0.25, True),
                    ("south_seminar", f"L{s_idx + 1} Seminar / Lab", "classroom", 0.25, True),
                    ("south_faculty_e", f"L{s_idx + 1} Faculty Room", "office", 0.25, True),
                ]
        elif cfg.occupancy_group == "storage":
            if s_idx == 0:
                south_defs = [
                    ("lobby", "Receiving / Dispatch Lobby", "lobby", 0.25, True),
                    ("south_storage_a", "Storage Bay South A", "storage", 0.45, True),
                    ("south_storage_b", "Storage Bay South B", "storage", 0.30, True),
                ]
            else:
                south_defs = [
                    ("south_storage_w", f"L{s_idx + 1} Storage Bay West", "storage", 0.40, True),
                    ("south_inv_office", f"L{s_idx + 1} Inventory Office", "office", 0.20, True),
                    ("south_storage_e", f"L{s_idx + 1} Storage Bay East", "storage", 0.40, True),
                ]
        elif s_idx == 0:
            south_defs = [
                ("lobby", "Main Entrance Lobby", "lobby", 0.35, True),
                ("south_office_a", "South Studio A" if cfg.occupancy_group == "business" else "Ground Suite A", "retail" if cfg.occupancy_group == "mercantile" else "office", 0.35, True),
                ("south_meeting", "Boardroom / Meeting", "meeting", 0.30, True),
            ]
        else:
            south_defs = [
                ("south_office_w", f"L{s_idx + 1} Open Office West", "office" if cfg.occupancy_group != "residential" else "residential", 0.40, True),
                ("south_meeting", f"L{s_idx + 1} Collaboration Room", "meeting", 0.25, True),
                ("south_office_e", f"L{s_idx + 1} Executive Suite", "office" if cfg.occupancy_group != "residential" else "residential", 0.35, True),
            ]
        south_slices = _room_slices_with_overrides(south_defs, W, -hw, cfg.room_width_overrides)
        for key, label, ztype, x0, x1, dl in south_slices:
            area = round((x1 - x0) * (y_corr_min - (-hd)), 4)
            st_rooms.append(
                RoomZoneSpec(
                    room_id=f"rm_s{s_idx}_{key}",
                    name=label,
                    zone_type=ztype,
                    storey_index=s_idx,
                    x_min_m=x0,
                    y_min_m=-hd,
                    x_max_m=x1,
                    y_max_m=y_corr_min,
                    area_m2=area,
                    target_area_m2=area,
                    occupancy_load_factor_m2_per_person=_DEFAULT_OCCUPANCY_LOAD_M2_PER_PERSON[ztype],
                    clear_height_m=clear_h,
                    daylight_required=dl,
                )
            )

        # 2c. North Wing rooms (West Stair Core, Elevator Core, Restroom Core, North Studio, East Stair Core)
        stair_w = round(min(3.8, max(2.4, W * 0.14)), 4)
        elev_w = round(min(2.8, max(2.1, W * 0.11)), 4)
        wc_w = round(min(3.0, max(2.1, W * 0.12)), 4)
        has_east_stair = W >= 14.0
        used_core_frac = (2.0 * stair_w + elev_w + wc_w) / W if has_east_stair else (stair_w + elev_w + wc_w) / W
        if cfg.occupancy_group == "educational":
            north_main_key, north_main_label, north_main_ztype = ("north_classroom", f"L{s_idx + 1} North Classroom", "classroom")
        elif cfg.occupancy_group == "storage":
            north_main_key, north_main_label, north_main_ztype = ("north_storage", f"L{s_idx + 1} North Storage Bay", "storage")
        elif cfg.occupancy_group == "residential":
            north_main_key, north_main_label, north_main_ztype = ("north_office", f"L{s_idx + 1} North Residence", "residential")
        else:
            north_main_key, north_main_label, north_main_ztype = ("north_office", f"L{s_idx + 1} North Workspace", "office")
        north_defs: list[tuple[str, str, RoomZoneLiteral, float, bool]] = [
            ("stair_core", "Fire Exit Stair West", "core_stair", stair_w / W, False),
            ("elev_core", "Elevator Lobby & Shaft", "core_elevator", elev_w / W, False),
            ("restroom", "Accessible Restroom Core", "restroom", wc_w / W, False),
        ]
        north_rem_frac = max(0.18, 1.0 - used_core_frac)
        if cfg.occupancy_group == "educational" and north_rem_frac * W >= 5.0:
            half_frac = north_rem_frac * 0.5
            north_defs.append(("north_classroom_w", f"L{s_idx + 1} North Classroom West", "classroom", half_frac, True))
            north_defs.append(("north_classroom_e", f"L{s_idx + 1} North Classroom East", "classroom", half_frac, True))
        else:
            north_defs.append(
                (north_main_key, north_main_label, north_main_ztype, north_rem_frac, True),  # type: ignore[arg-type]
            )
        if has_east_stair:
            north_defs.append(("stair_core_e", "Fire Exit Stair East", "core_stair", stair_w / W, False))
        north_slices = _room_slices_with_overrides(north_defs, W, -hw, cfg.room_width_overrides)
        for key, label, ztype, x0, x1, dl in north_slices:
            area = round((x1 - x0) * (hd - y_corr_max), 4)
            st_rooms.append(
                RoomZoneSpec(
                    room_id=f"rm_s{s_idx}_{key}",
                    name=label,
                    zone_type=ztype,
                    storey_index=s_idx,
                    x_min_m=x0,
                    y_min_m=y_corr_max,
                    x_max_m=x1,
                    y_max_m=hd,
                    area_m2=area,
                    target_area_m2=area,
                    occupancy_load_factor_m2_per_person=_DEFAULT_OCCUPANCY_LOAD_M2_PER_PERSON[ztype],
                    clear_height_m=clear_h,
                    daylight_required=dl,
                )
            )

        all_rooms.extend(st_rooms)

        # 3. Perimeter Exterior Walls (N, S, E, W)
        ext_segments: list[tuple[str, FacadeCardinalLiteral, tuple[float, float], tuple[float, float]]] = [
            ("S", "S", (-hw, -hd), (hw, -hd)),
            ("N", "N", (hw, hd), (-hw, hd)),
            ("E", "E", (hw, -hd), (hw, hd)),
            ("W", "W", (-hw, hd), (-hw, -hd)),
        ]
        storey_wall_ids: list[str] = []

        for tag, card, p0, p1 in ext_segments:
            w_len, ang_deg, cx, cy = _wall_orientation(p0, p1)
            is_cw = card in curtain_set
            cat_id = "arch_curtain_wall" if is_cw else cfg.wall_assembly.catalog_id
            var_id = "CW-UNIT-1.5X3.6" if is_cw else cfg.wall_assembly.variant_id
            thk_m = 0.16 if is_cw else wall_thk_ext
            wid = f"wall_s{s_idx}_{tag}"
            storey_wall_ids.append(wid)

            wall_spec = WallSegmentSpec(
                wall_id=wid,
                storey_index=s_idx,
                start_xy=p0,
                end_xy=p1,
                length_m=round(w_len, 4),
                height_m=wall_h,
                thickness_m=thk_m,
                facade_cardinal=card,
                is_exterior=True,
                is_curtain_wall=is_cw,
                catalog_id=cat_id,
                variant_id=var_id,
                assembly_id=f"CW-UNIT-{card}" if is_cw else cfg.wall_assembly.assembly_id,
                hosted_opening_ids=[],
            )

            wall_comp = build_arch_component(
                catalog_id=cat_id,
                variant_id=var_id,
                component_id=wid,
                name=f"{storey_name} {card} {'Curtain Wall' if is_cw else 'Exterior Wall'}",
                layer="glazing" if is_cw else "wall",
                category="glazing" if is_cw else "wall",
                position_m=(round(cx, 4), round(cy, 4), round(z_wall_bot + 0.5 * wall_h, 4)),
                rotation_deg=(0.0, 0.0, round(ang_deg, 2)),
                dimension_overrides_mm={
                    "length_mm": round(w_len * 1000.0, 1),
                    "width_mm": round(w_len * 1000.0, 1),
                    "height_mm": round(wall_h * 1000.0, 1),
                    "thickness_mm": round(thk_m * 1000.0, 1),
                },
                floor_index=s_idx,
                extras={"facade_cardinal": card, "is_exterior": True},
            )
            components.append(wall_comp)

            # Doors & Windows hosted on exterior walls
            if card == "S" and s_idx == 0:
                # Accessible Main Entrance Door in Lobby zone
                lobby_rm = next((r for r in st_rooms if "lobby" in r.room_id), st_rooms[1])
                door_x = round(0.5 * (lobby_rm.x_min_m + lobby_rm.x_max_m), 4)
                door_id = f"door_s{s_idx}_main_entry"
                wall_spec.hosted_opening_ids.append(door_id)
                all_openings.append(
                    OpeningScheduleItem(
                        opening_id=door_id,
                        kind="door",
                        host_wall_id=wid,
                        storey_index=s_idx,
                        facade_cardinal=card,
                        offset_m=round(door_x - cx, 4),
                        width_m=1.2,
                        height_m=2.2,
                        sill_height_m=0.0,
                        u_value_w_m2k=2.2,
                        shgc=0.30,
                        vlt=0.50,
                        catalog_id="arch_door_assembly",
                        variant_id="DOOR-FD120-PANIC",
                        room_name=lobby_rm.name,
                        fire_rating_min=120,
                        accessible=True,
                    )
                )
                components.append(
                    build_arch_component(
                        catalog_id="arch_door_assembly",
                        variant_id="DOOR-FD120-PANIC",
                        component_id=door_id,
                        name="Main Accessible Entrance Door",
                        layer="door",
                        category="door",
                        position_m=(door_x, round(cy, 4), round(z_wall_bot + 1.1, 4)),
                        rotation_deg=(0.0, 0.0, round(ang_deg, 2)),
                        opening_width_m=1.2,
                        opening_height_m=2.2,
                        sill_height_m=0.0,
                        host_component_id=wid,
                        floor_index=s_idx,
                        room_name=lobby_rm.name,
                    )
                )

            if not is_cw and w_len >= 4.0:
                # Place modular windows sized to match target_wwr (kept clear of corners & entrance door)
                target_win_area = cfg.target_wwr * (w_len * wall_h)
                win_h = min(1.5, max(1.0, wall_h * 0.45))
                n_wins = max(1, min(4, int(round(w_len / 5.5))))
                win_w = min(2.4, max(1.1, target_win_area / (n_wins * win_h)))
                usable_len = max(1.0, w_len - 2.0)
                dx_u = math.cos(math.radians(ang_deg))
                dy_u = math.sin(math.radians(ang_deg))
                sill_h = 0.9
                for wi in range(n_wins):
                    frac = (wi + 1.0) / (n_wins + 1.0)
                    offset = (frac - 0.5) * usable_len
                    # Skip South ground-floor center bay if colliding with main entrance door
                    wx = round(cx + offset * dx_u, 4)
                    wy = round(cy + offset * dy_u, 4)
                    if card == "S" and s_idx == 0:
                        lobby_rm = next((r for r in st_rooms if "lobby" in r.room_id), st_rooms[1])
                        door_x = 0.5 * (lobby_rm.x_min_m + lobby_rm.x_max_m)
                        if abs(wx - door_x) < (win_w * 0.5 + 0.9):
                            continue
                    win_id = f"win_s{s_idx}_{card}_{wi + 1}"
                    wall_spec.hosted_opening_ids.append(win_id)
                    all_openings.append(
                        OpeningScheduleItem(
                            opening_id=win_id,
                            kind="window",
                            host_wall_id=wid,
                            storey_index=s_idx,
                            facade_cardinal=card,
                            offset_m=round(offset, 4),
                            width_m=round(win_w, 3),
                            height_m=round(win_h, 3),
                            sill_height_m=sill_h,
                            u_value_w_m2k=cfg.glazing_u_value_w_m2k,
                            shgc=cfg.glazing_shgc,
                            vlt=cfg.glazing_vlt,
                            catalog_id="arch_window_assembly",
                            variant_id="WIN-SLIDE-1800X1400",
                            room_name=f"{storey_name} {card} Zone",
                            fire_rating_min=0,
                            accessible=True,
                        )
                    )
                    components.append(
                        build_arch_component(
                            catalog_id="arch_window_assembly",
                            variant_id="WIN-SLIDE-1800X1400",
                            component_id=win_id,
                            name=f"{storey_name} {card} Window {wi + 1}",
                            layer="window",
                            category="window",
                            position_m=(wx, wy, round(z_wall_bot + sill_h + 0.5 * win_h, 4)),
                            rotation_deg=(0.0, 0.0, round(ang_deg, 2)),
                            opening_width_m=round(win_w, 3),
                            opening_height_m=round(win_h, 3),
                            sill_height_m=sill_h,
                            host_component_id=wid,
                            floor_index=s_idx,
                        )
                    )
            all_walls.append(wall_spec)

        # 4. Interior Corridor Partitions & Room Dividers
        int_segments: list[tuple[str, tuple[float, float], tuple[float, float], bool]] = [
            (f"wall_s{s_idx}_corr_s", (-hw + wall_thk_ext * 0.5, y_corr_min), (hw - wall_thk_ext * 0.5, y_corr_min), True),
            (f"wall_s{s_idx}_corr_n", (-hw + wall_thk_ext * 0.5, y_corr_max), (hw - wall_thk_ext * 0.5, y_corr_max), True),
        ]
        # Vertical room dividers (excluding outer boundaries)
        for key, _, _, x0, x1, _ in south_slices[:-1]:
            int_segments.append((f"wall_s{s_idx}_div_s_{key}", (x1, -hd + wall_thk_ext * 0.5), (x1, y_corr_min - wall_thk_int * 0.5), False))
        for key, _, _, x0, x1, _ in north_slices[:-1]:
            int_segments.append((f"wall_s{s_idx}_div_n_{key}", (x1, y_corr_max + wall_thk_int * 0.5), (x1, hd - wall_thk_ext * 0.5), False))

        for wid, p0, p1, hosts_doors in int_segments:
            w_len, ang_deg, cx, cy = _wall_orientation(p0, p1)
            if w_len < 0.6:
                continue
            storey_wall_ids.append(wid)
            w_spec = WallSegmentSpec(
                wall_id=wid,
                storey_index=s_idx,
                start_xy=p0,
                end_xy=p1,
                length_m=round(w_len, 4),
                height_m=wall_h,
                thickness_m=wall_thk_int,
                facade_cardinal="INT",
                is_exterior=False,
                is_curtain_wall=False,
                catalog_id="arch_drywall_partition",
                variant_id="DW-STC50-125",
                assembly_id="WALL-INT-DW-125",
                hosted_opening_ids=[],
            )
            components.append(
                build_arch_component(
                    catalog_id="arch_drywall_partition",
                    variant_id="DW-STC50-125",
                    component_id=wid,
                    name=f"{storey_name} Interior Partition ({wid})",
                    layer="wall",
                    category="partition",
                    position_m=(round(cx, 4), round(cy, 4), round(z_wall_bot + 0.5 * wall_h, 4)),
                    rotation_deg=(0.0, 0.0, round(ang_deg, 2)),
                    dimension_overrides_mm={
                        "length_mm": round(w_len * 1000.0, 1),
                        "width_mm": round(w_len * 1000.0, 1),
                        "height_mm": round(wall_h * 1000.0, 1),
                        "thickness_mm": round(wall_thk_int * 1000.0, 1),
                    },
                    floor_index=s_idx,
                )
            )
            if hosts_doors:
                target_slices = south_slices if "corr_s" in wid else north_slices
                for r_idx, (rkey, rlabel, ztype, rx0, rx1, _) in enumerate(target_slices):
                    if rx1 - rx0 < 1.4:
                        continue
                    door_x = round(0.5 * (rx0 + rx1), 4)
                    is_fire = ztype == "core_stair"
                    d_var = "DOOR-FD120-PANIC" if is_fire else "DOOR-RES-1000X2100"
                    d_w = 1.2 if is_fire else 1.0
                    d_h = 2.2 if is_fire else 2.1
                    did = f"door_s{s_idx}_{rkey}_{r_idx}"
                    w_spec.hosted_opening_ids.append(did)
                    all_openings.append(
                        OpeningScheduleItem(
                            opening_id=did,
                            kind="door",
                            host_wall_id=wid,
                            storey_index=s_idx,
                            facade_cardinal="INT",
                            offset_m=round(door_x - cx, 4),
                            width_m=d_w,
                            height_m=d_h,
                            sill_height_m=0.0,
                            u_value_w_m2k=2.4,
                            shgc=0.0,
                            vlt=0.0,
                            catalog_id="arch_door_assembly",
                            variant_id=d_var,
                            room_name=rlabel,
                            fire_rating_min=120 if is_fire else 30,
                            accessible=True,
                        )
                    )
                    components.append(
                        build_arch_component(
                            catalog_id="arch_door_assembly",
                            variant_id=d_var,
                            component_id=did,
                            name=f"{rlabel} Access Door",
                            layer="door",
                            category="door",
                            position_m=(door_x, round(cy, 4), round(z_wall_bot + 0.5 * d_h, 4)),
                            rotation_deg=(0.0, 0.0, round(ang_deg, 2)),
                            opening_width_m=d_w,
                            opening_height_m=d_h,
                            sill_height_m=0.0,
                            host_component_id=wid,
                            floor_index=s_idx,
                            room_name=rlabel,
                        )
                    )
            all_walls.append(w_spec)

        storeys.append(
            StoreySpec(
                storey_index=s_idx,
                name=storey_name,
                elevation_m=z_base,
                floor_to_floor_m=cfg.floor_to_floor_m,
                slab_thickness_m=cfg.slab_thickness_m,
                clear_height_m=clear_h,
                gross_area_m2=footprint_area,
                net_usable_area_m2=round(sum(r.area_m2 for r in st_rooms if not r.zone_type.startswith("core_")), 4),
                rooms=st_rooms,
                wall_ids=storey_wall_ids,
            )
        )

    # 5. Roof Assembly
    total_h = round(cfg.num_storeys * cfg.floor_to_floor_m, 4)
    roof_var = "ROOF-TERRACE-WP" if cfg.roof_type == "flat" else "ROOF-SEAM-PPGL"
    roof_thk = 0.135 if cfg.roof_type == "flat" else 0.18
    roof_pitch = 1.5 if cfg.roof_type == "flat" else max(5.0, cfg.roof_pitch_deg)
    components.append(
        build_arch_component(
            catalog_id="arch_roofing_waterproof",
            variant_id=roof_var,
            component_id="arch_roof_main",
            name=f"Building Roof Assembly ({cfg.roof_type.replace('_', ' ').title()})",
            layer="roofing",
            category="roofing",
            position_m=(0.0, 0.0, round(total_h + 0.5 * roof_thk, 4)),
            dimension_overrides_mm={
                "width_mm": round(W * 1000.0, 1),
                "length_mm": round(D * 1000.0, 1),
                "thickness_mm": round(roof_thk * 1000.0, 1),
                "roof_pitch_deg": roof_pitch,
            },
            floor_index=cfg.num_storeys - 1,
            extras={"roof_type": cfg.roof_type, "roof_pitch_deg": roof_pitch},
        )
    )

    # 6. Continuous Ground-Supported MRL Elevator Shaft
    if cfg.include_elevator:
        elev_room = next((r for r in storeys[0].rooms if r.zone_type == "core_elevator"), None)
        if elev_room is not None:
            ex = round(0.5 * (elev_room.x_min_m + elev_room.x_max_m), 4)
            ey = round(0.5 * (elev_room.y_min_m + elev_room.y_max_m), 4)
            shaft_w = min(2.1, round((elev_room.x_max_m - elev_room.x_min_m) * 0.85, 3))
            shaft_d = min(2.1, round((elev_room.y_max_m - elev_room.y_min_m) * 0.85, 3))
            shaft_h = round(total_h + 4.5, 4)
            components.append(
                build_arch_component(
                    catalog_id="arch_elevator_escalator",
                    variant_id="ELEV-MRL-13P",
                    component_id="arch_elevator_core",
                    name="13-Passenger MRL Elevator Core",
                    layer="vertical_transport",
                    category="elevator",
                    position_m=(ex, ey, round(0.5 * shaft_h, 4)),
                    dimension_overrides_mm={
                        "width_mm": round(shaft_w * 1000.0, 1),
                        "length_mm": round(shaft_d * 1000.0, 1),
                        "height_mm": round(shaft_h * 1000.0, 1),
                        "thickness_mm": round(shaft_h * 1000.0, 1),
                    },
                    pit_depth_m=1.5,
                    headroom_m=4.5,
                    room_name=elev_room.name,
                    room_zone="core_elevator",
                )
            )

    # 7. Accessible 1:12 ADA Entrance Ramp at South Ground Entry
    if cfg.include_ada_ramp:
        lobby_rm = next((r for r in storeys[0].rooms if r.zone_type == "lobby"), storeys[0].rooms[1])
        ramp_x = round(0.5 * (lobby_rm.x_min_m + lobby_rm.x_max_m), 4)
        ramp_len = 6.0
        ramp_w = 1.5
        ramp_h = round(ramp_len * min(cfg.ada_ramp_slope_ratio, 1.0 / 12.0), 4)
        ramp_pitch = round(math.degrees(math.atan(min(cfg.ada_ramp_slope_ratio, 1.0 / 12.0))), 3)
        components.append(
            build_arch_component(
                catalog_id="arch_railing_ada_ramp",
                variant_id="RAMP-ADA-1TO12",
                component_id="arch_ada_entrance_ramp",
                name="Accessible 1:12 Entrance Ramp",
                layer="railings",
                category="railing",
                position_m=(ramp_x, round(-hd - 0.5 * ramp_w - 0.25, 4), round(0.5 * ramp_h, 4)),
                dimension_overrides_mm={
                    "length_mm": round(ramp_len * 1000.0, 1),
                    "width_mm": round(ramp_w * 1000.0, 1),
                    "height_mm": round(ramp_h * 1000.0, 1),
                    "thickness_mm": round(ramp_w * 1000.0, 1),
                    "roof_pitch_deg": ramp_pitch,
                },
                floor_index=0,
                room_name="Main Entrance Plaza",
                extras={"slope_ratio": min(cfg.ada_ramp_slope_ratio, 1.0 / 12.0)},
            )
        )

    # Validate non-overlapping room areas & sync wall openings
    _assert_non_overlapping_rooms(all_rooms, footprint_area)
    sync_openings_and_wall_finishes(components)

    gfa = round(footprint_area * cfg.num_storeys, 4)
    net_usable = round(sum(st.net_usable_area_m2 for st in storeys), 4)
    total_room_area = round(sum(r.area_m2 for r in all_rooms), 4)
    exterior_wall_area = round(
        sum(w.length_m * w.height_m for w in all_walls if w.is_exterior),
        4,
    )
    glazing_area = round(
        sum(op.width_m * op.height_m for op in all_openings if op.kind == "window")
        + sum(w.length_m * w.height_m * 0.85 for w in all_walls if w.is_exterior and w.is_curtain_wall),
        4,
    )

    document: dict[str, Any] = {
        "schema_version": 1,
        "project_type": "building",
        "units": "metric",
        "project_name": cfg.project_name,
        "jurisdiction": cfg.jurisdiction,
        "components": components,
        "rooms": [r.model_dump(mode="json") for r in all_rooms],
        "storeys": [st.model_dump(mode="json") for st in storeys],
        "walls": [w.model_dump(mode="json") for w in all_walls],
        "openings": [o.model_dump(mode="json") for o in all_openings],
        "metadata": {
            "source": "arch_spatial_engine",
            "studio": "architecture",
            "frame": "local_enu_meters",
            "cde_state": "WIP",
            "roof_type": cfg.roof_type,
        },
    }

    metrics = {
        "plot_area_m2": cfg.plot_area_m2,
        "footprint_area_m2": footprint_area,
        "gross_floor_area_m2": gfa,
        "net_usable_area_m2": net_usable,
        "total_program_area_m2": total_room_area,
        "area_balance_residual_m2": round(abs(total_room_area - gfa), 6),
        "building_height_m": total_h,
        "num_storeys": cfg.num_storeys,
        "room_count": len(all_rooms),
        "wall_count": len(all_walls),
        "opening_count": len(all_openings),
        "component_count": len(components),
        "exterior_wall_area_m2": exterior_wall_area,
        "glazing_area_m2": glazing_area,
        "overall_wwr": round(glazing_area / max(1e-6, exterior_wall_area), 4),
    }

    summary = (
        f"{cfg.num_storeys}-storey {cfg.occupancy_group} layout ({W:.1f}m x {D:.1f}m, "
        f"GFA {gfa:.1f} m2, {len(all_rooms)} zones, {len(all_openings)} openings, "
        f"{len(components)} registered arch_* components)."
    )

    return ArchSpatialModel(
        spec=cfg,
        storeys=storeys,
        rooms=all_rooms,
        walls=all_walls,
        openings=all_openings,
        components=components,
        document=document,
        metrics=metrics,
        summary=summary,
    )


def mutate_arch_spatial_model(
    model: ArchSpatialModel | dict[str, Any],
    action: Literal[
        "move_wall",
        "resize_room",
        "set_storey_height",
        "add_curtain_wall",
        "set_roof_type",
    ],
    params: dict[str, Any] | None = None,
) -> ArchSpatialModel:
    """Apply a deterministic parametric mutation to an ``ArchSpatialModel`` and regenerate."""
    p = dict(params or {})
    spatial = model if isinstance(model, ArchSpatialModel) else ArchSpatialModel.model_validate(model)
    spec = spatial.spec.model_copy(deep=True)

    if action == "move_wall":
        offset_m = float(p.get("offset_m", p.get("delta_m", 0.5)))
        wall_key = str(p.get("wall_key", p.get("wall_id", "corridor_center_y_m")))
        if "corridor" in wall_key or wall_key == "corridor_center_y_m":
            cur = float(spec.wall_offset_overrides.get("corridor_center_y_m", 0.0))
            spec.wall_offset_overrides["corridor_center_y_m"] = cur + offset_m
        elif wall_key.endswith("_E") or wall_key.lower() in ("east", "width"):
            spec.building_width_m = max(8.0, min(spec.plot_width_m, spec.building_width_m + offset_m))
        elif wall_key.endswith("_N") or wall_key.lower() in ("north", "depth"):
            spec.building_depth_m = max(8.0, min(spec.plot_depth_m, spec.building_depth_m + offset_m))
        else:
            room_key = str(p.get("room_key", "lobby"))
            cur_w = float(spec.room_width_overrides.get(room_key, spec.building_width_m * 0.35))
            spec.room_width_overrides[room_key] = max(2.4, cur_w + offset_m)
        return generate_arch_spatial_model(spec)

    if action == "resize_room":
        room_key = str(p.get("room_key") or p.get("room_id") or "lobby")
        # Normalize rm_s0_lobby -> lobby
        if room_key.startswith("rm_s"):
            parts = room_key.split("_", 2)
            if len(parts) == 3:
                room_key = parts[2]
        if "width_m" in p:
            spec.room_width_overrides[room_key] = max(2.0, float(p["width_m"]))
        elif "area_m2" in p:
            wing_depth = max(2.5, 0.5 * (spec.building_depth_m - spec.corridor_width_m))
            spec.room_width_overrides[room_key] = max(2.0, float(p["area_m2"]) / wing_depth)
        else:
            scale = float(p.get("scale", 1.1))
            cur_w = float(spec.room_width_overrides.get(room_key, spec.building_width_m * 0.35))
            spec.room_width_overrides[room_key] = max(2.0, cur_w * scale)
        return generate_arch_spatial_model(spec)

    if action == "set_storey_height":
        new_h = float(p.get("floor_to_floor_m", p.get("height_m", 4.0)))
        if new_h < 2.6 or new_h > 8.0:
            raise ValueError("floor_to_floor_m must be between 2.6 m and 8.0 m.")
        spec.floor_to_floor_m = new_h
        regenerated = generate_arch_spatial_model(spec)
        # Keep arch_parametric floor height helper in sync when mutating existing docs
        update_floor_heights_and_envelope(
            deepcopy(regenerated.document),
            new_floor_height_m=new_h,
        )
        return regenerated

    if action == "add_curtain_wall":
        facade = str(p.get("facade", p.get("cardinal", "E"))).strip().upper()
        if facade not in ("N", "S", "E", "W"):
            raise ValueError(f"Invalid facade cardinal '{facade}'. Expected N, S, E, or W.")
        if facade not in spec.curtain_wall_facades:
            spec.curtain_wall_facades.append(facade)  # type: ignore[arg-type]
        return generate_arch_spatial_model(spec)

    if action == "set_roof_type":
        rtype = str(p.get("roof_type", "standing_seam")).strip().lower()
        if rtype not in ("flat", "gable", "hip", "standing_seam"):
            raise ValueError(f"Unsupported roof_type '{rtype}'.")
        spec.roof_type = rtype  # type: ignore[arg-type]
        if "roof_pitch_deg" in p:
            spec.roof_pitch_deg = float(p["roof_pitch_deg"])
        elif rtype == "flat":
            spec.roof_pitch_deg = 1.5
        elif spec.roof_pitch_deg < 5.0:
            spec.roof_pitch_deg = 12.0
        return generate_arch_spatial_model(spec)

    raise ValueError(f"Unknown mutation action '{action}'.")
