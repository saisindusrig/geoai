"""Coordinated Residential & Commercial Building Architectural Generators (Plan 05 §5.1-5.3).

Wraps Plan 04 structural frames (`structural_frames.py`) with coordinated:
  - Floor-level management, apartments/office zones, corridors & vertical cores
  - Multi-layer exterior masonry/curtain walls & internal acoustic drywall partitions
  - Host-wall attached doors, casement/sliding windows, railings & ADA ramps
  - Elevators, escalators & rooftop BMU maintenance hardware with supplier clearances
  - Automatic net-finish opening deduction & architectural schedules
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.design.arch_catalog import build_arch_component
from app.services.design.arch_parametric import generate_architectural_schedules, sync_openings_and_wall_finishes
from app.services.design.standard_physics_sizer import size_rcc_frame_physics
from app.services.design.structural_frames import RccFrameSpec, generate_rcc_building_frame


class ResidentialBuildingSpec(BaseModel):
    assembly_id: str = "res-bldg-1"
    width_m: float = Field(default=12.0, gt=6.0, le=30.0)
    depth_m: float = Field(default=10.0, gt=6.0, le=25.0)
    floors: int = Field(default=3, ge=1, le=12)
    floor_height_m: float = Field(default=3.2, ge=2.6, le=4.5)
    include_structural_frame: bool = True
    residential_form: Literal["standard", "stilt_house", "earth_sheltered", "floating_house", "courtyard_vernacular"] = "standard"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wind_speed_ms: float = Field(default=44.0, ge=15.0, le=85.0)
    seismic_zone: str = "III"
    soil_bearing_kpa: float = Field(default=220.0, ge=50.0, le=2000.0)
    live_load_kn_m2: float = Field(default=3.0, ge=1.0, le=20.0)


class CommercialOfficeSpec(BaseModel):
    assembly_id: str = "comm-office-1"
    width_m: float = Field(default=18.0, gt=10.0, le=45.0)
    depth_m: float = Field(default=14.0, gt=8.0, le=35.0)
    floors: int = Field(default=4, ge=2, le=18)
    floor_height_m: float = Field(default=3.8, ge=3.0, le=5.5)
    include_structural_frame: bool = True
    include_basement_parking: bool = True
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wind_speed_ms: float = Field(default=44.0, ge=15.0, le=85.0)
    seismic_zone: str = "III"
    soil_bearing_kpa: float = Field(default=220.0, ge=50.0, le=2000.0)
    live_load_kn_m2: float = Field(default=4.0, ge=1.0, le=20.0)


def _floor_slab_top_and_beam_soffit(
    components: list[dict[str, Any]],
    z_bot: float,
    floor_height_m: float,
    default_slab_thk_m: float,
    fl: int,
) -> tuple[float, float]:
    """Compute actual RCC slab top near z_bot and upper beam soffit near z_bot + floor_height_m."""
    slab_top = z_bot + (0.08 + 0.5 * default_slab_thk_m if fl > 0 else 0.0)
    beam_soffit = z_bot + floor_height_m - 0.50
    for c in components:
        if not isinstance(c, dict):
            continue
        role = str((c.get("metadata") or {}).get("assembly_role") or c.get("category") or "").lower()
        pos = (c.get("transform") or {}).get("position")
        size = (c.get("geometry") or {}).get("size")
        if not (isinstance(pos, (list, tuple)) and len(pos) == 3 and isinstance(size, (list, tuple)) and len(size) == 3):
            continue
        cz = float(pos[2])
        hz = abs(float(size[2])) * 0.5
        top_z = cz + hz
        bot_z = cz - hz
        if "slab" in role and abs(cz - z_bot) <= 0.45:
            slab_top = max(slab_top, top_z)
        elif "beam" in role and abs(cz - (z_bot + floor_height_m)) <= 0.55:
            beam_soffit = min(beam_soffit, bot_z)
    return slab_top, beam_soffit


def generate_residential_building(spec: ResidentialBuildingSpec) -> dict[str, Any]:
    """Generate an editable multi-story residential apartment building atop an RCC structural frame."""
    ox, oy, oz = spec.origin_m
    components: list[dict[str, Any]] = []

    solved_phys: dict[str, Any] | None = None
    if spec.include_structural_frame:
        rcc = generate_rcc_building_frame(
            RccFrameSpec(
                assembly_id=f"{spec.assembly_id}-str",
                bays_x=2,
                bays_y=2,
                bay_x_m=round(spec.width_m * 0.5, 2),
                bay_y_m=round(spec.depth_m * 0.5, 2),
                stories=spec.floors,
                story_height_m=spec.floor_height_m,
                include_core_and_stair=True,
                origin_m=spec.origin_m,
                live_load_kn_m2=spec.live_load_kn_m2,
                wind_speed_ms=spec.wind_speed_ms,
                seismic_zone=spec.seismic_zone,
                soil_bearing_kpa=spec.soil_bearing_kpa,
            )
        )
        solved_phys = rcc.get("solved_physics")
        for idx, c in enumerate(rcc["components"]):
            # Annotate floor index for parametric height updates
            u = c.get("universal") or {}
            geom = u.get("geometry") or {}
            sp = geom.get("start_pt_m")
            fl = int(round((float(sp[2]) - oz) / max(0.5, spec.floor_height_m))) if sp else 0
            geom["floor_index"] = max(0, fl)
            c.setdefault("metadata", {})["floor_index"] = max(0, fl)
            components.append(c)
            _ = idx

    fh = spec.floor_height_m
    half_w = spec.width_m * 0.5
    half_d = spec.depth_m * 0.5

    # Vertical elevator core spanning all floors
    components.append(
        build_arch_component(
            catalog_id="arch_elevator_escalator",
            component_id=f"{spec.assembly_id}-elev-1",
            variant_id="ELEV-MRL-13P",
            name="Residential Passenger MRL Elevator Core",
            position_m=(ox + half_w - 1.5, oy + half_d, oz + spec.floors * fh * 0.5),
            dimension_overrides_mm={"height_mm": (spec.floors * fh + 4.5) * 1000.0},
            pit_depth_m=1.5,
            headroom_m=4.5,
            room_name="Vertical Core",
            room_zone="circulation",
            floor_index=0,
            assembly_id=spec.assembly_id,
            assembly_role="elevator_core",
        )
    )

    # Accessible 1:12 entrance ramp
    components.append(
        build_arch_component(
            catalog_id="arch_railing_ada_ramp",
            component_id=f"{spec.assembly_id}-ada-ramp",
            variant_id="RAMP-ADA-1TO12",
            name="Accessible Entrance Ramp (1:12)",
            position_m=(ox + spec.width_m * 0.28, oy - 1.8, oz + 0.15),
            dimension_overrides_mm={"roof_pitch_deg": 4.76},
            room_name="Main Entrance",
            room_zone="accessibility",
            floor_index=0,
            assembly_id=spec.assembly_id,
            assembly_role="ada_ramp",
        )
    )

    default_slab_thk_m = float((solved_phys or {}).get("slab_thickness_m") or 0.16)
    for fl in range(spec.floors):
        z_bot = oz + fl * fh
        z_mid = z_bot + fh * 0.5
        slab_top, beam_soffit = _floor_slab_top_and_beam_soffit(
            components, z_bot, fh, default_slab_thk_m, fl
        )
        base_door_sill = 0.28 if (spec.residential_form == "stilt_house" and fl == 0) else 0.0
        door_bot = max(z_bot + base_door_sill, slab_top + 0.02)
        door_sill = round(door_bot - z_bot, 4)
        max_clear_h = max(1.75, beam_soffit - door_bot - 0.02)
        door_h_m = round(min(2.10, max_clear_h), 4)

        # South Front Exterior Cavity Wall (with Main Entrance Door & Living Windows)
        w_s_id = f"{spec.assembly_id}-wS-{fl}"
        components.append(
            build_arch_component(
                catalog_id="arch_masonry_cavity_wall",
                component_id=w_s_id,
                variant_id="EXT-AAC-230-CAVITY",
                name=f"South Exterior Cavity Wall L{fl+1}",
                position_m=(ox + half_w, oy, z_mid),
                dimension_overrides_mm={"length_mm": spec.width_m * 1000.0, "height_mm": fh * 1000.0},
                floor_index=fl,
                room_name="Living & Entrance",
                room_zone="living",
                assembly_id=spec.assembly_id,
                assembly_role="exterior_wall",
            )
        )
        # Main Entrance Door (Floor 0) or Balcony Sliding Window (Upper floors) hosted on South Wall
        if fl == 0:
            components.append(
                build_arch_component(
                    catalog_id="arch_door_assembly",
                    component_id=f"{spec.assembly_id}-door-entry-{fl}",
                    variant_id="DOOR-RES-1000X2100",
                    name="Apartment Lobby Entrance Door",
                    position_m=(ox + spec.width_m * 0.28, oy, door_bot + door_h_m * 0.5),
                    dimension_overrides_mm={"height_mm": round(door_h_m * 1000.0, 1)},
                    sill_height_m=door_sill,
                    host_component_id=w_s_id,
                    floor_index=fl,
                    room_name="Entrance Lobby",
                    room_zone="circulation",
                    assembly_id=spec.assembly_id,
                    assembly_role="entrance_door",
                )
            )
        else:
            components.append(
                build_arch_component(
                    catalog_id="arch_railing_ada_ramp",
                    component_id=f"{spec.assembly_id}-rail-S-{fl}",
                    variant_id="RAIL-GLASS-1100",
                    name=f"Living Balcony Glass Railing L{fl+1}",
                    position_m=(ox + half_w, oy - 0.15, z_bot + 0.55),
                    dimension_overrides_mm={"length_mm": 3600.0},
                    floor_index=fl,
                    assembly_id=spec.assembly_id,
                    assembly_role="balcony_railing",
                )
            )
        components.append(
            build_arch_component(
                catalog_id="arch_window_assembly",
                component_id=f"{spec.assembly_id}-winS-W-{fl}",
                variant_id="WIN-SLIDE-1800X1400",
                name=f"Living Room Sliding Window L{fl+1}",
                position_m=(ox + spec.width_m * 0.78, oy, z_bot + 1.6),
                host_component_id=w_s_id,
                floor_index=fl,
                room_name="Living / Dining",
                room_zone="living",
                assembly_id=spec.assembly_id,
                assembly_role="window",
            )
        )

        # North Rear Wall + East/West Side Walls
        w_n_id = f"{spec.assembly_id}-wN-{fl}"
        components.append(
            build_arch_component(
                catalog_id="arch_masonry_cavity_wall",
                component_id=w_n_id,
                variant_id="EXT-AAC-230-CAVITY",
                name=f"North Exterior Cavity Wall L{fl+1}",
                position_m=(ox + half_w, oy + spec.depth_m, z_mid),
                dimension_overrides_mm={"length_mm": spec.width_m * 1000.0, "height_mm": fh * 1000.0},
                floor_index=fl,
                room_name="Bedrooms & Kitchen",
                room_zone="sleeping",
                assembly_id=spec.assembly_id,
                assembly_role="exterior_wall",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_window_assembly",
                component_id=f"{spec.assembly_id}-winN-B-{fl}",
                variant_id="WIN-CASE-1200X1500",
                name=f"Master Bedroom Casement Window L{fl+1}",
                position_m=(ox + spec.width_m * 0.72, oy + spec.depth_m, z_bot + 1.65),
                host_component_id=w_n_id,
                floor_index=fl,
                room_name="Master Bedroom",
                room_zone="sleeping",
                assembly_id=spec.assembly_id,
                assembly_role="window",
            )
        )
        for side, px in (("W", ox), ("E", ox + spec.width_m)):
            components.append(
                build_arch_component(
                    catalog_id="arch_masonry_cavity_wall",
                    component_id=f"{spec.assembly_id}-w{side}-{fl}",
                    variant_id="EXT-AAC-230-CAVITY",
                    name=f"{side} Gable Exterior Wall L{fl+1}",
                    position_m=(px, oy + half_d, z_mid),
                    rotation_deg=(0.0, 0.0, 90.0),
                    dimension_overrides_mm={"length_mm": spec.depth_m * 1000.0, "height_mm": fh * 1000.0},
                    floor_index=fl,
                    room_name="Apartment Suite",
                    room_zone="residential",
                    assembly_id=spec.assembly_id,
                    assembly_role="exterior_wall",
                )
            )

        # Internal Apartment Partition + Bedroom Door + Wet Core Washroom Fit-Out + Floor/Ceiling Finishes
        part_x = ox + half_w + 1.4
        part_id = f"{spec.assembly_id}-part-C-{fl}"
        components.append(
            build_arch_component(
                catalog_id="arch_drywall_partition",
                component_id=part_id,
                variant_id="DW-STC50-125",
                name=f"Internal Apartment Acoustic Partition L{fl+1}",
                position_m=(part_x, oy + half_d, z_mid),
                rotation_deg=(0.0, 0.0, 90.0),
                dimension_overrides_mm={"length_mm": spec.depth_m * 0.9 * 1000.0, "height_mm": fh * 1000.0},
                floor_index=fl,
                room_name="Apartment Suite",
                room_zone="residential",
                assembly_id=spec.assembly_id,
                assembly_role="partition_wall",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_door_assembly",
                component_id=f"{spec.assembly_id}-door-bed-{fl}",
                variant_id="DOOR-INT-900X2100",
                name=f"Bedroom Flush Door L{fl+1}",
                position_m=(part_x, oy + spec.depth_m * 0.72, door_bot + door_h_m * 0.5),
                rotation_deg=(0.0, 0.0, 90.0),
                dimension_overrides_mm={"height_mm": round(door_h_m * 1000.0, 1)},
                sill_height_m=door_sill,
                host_component_id=part_id,
                floor_index=fl,
                room_name="Master Bedroom",
                room_zone="sleeping",
                assembly_id=spec.assembly_id,
                assembly_role="interior_door",
            )
        )
        # Room Finishes (Living + Bedroom floor tile + ceiling)
        components.append(
            build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=f"{spec.assembly_id}-flr-liv-{fl}",
                variant_id="FLR-VITRIFIED-600",
                name=f"Living/Kitchen Vitrified Floor Finish L{fl+1}",
                position_m=(ox + spec.width_m * 0.25, oy + half_d, z_bot + (0.19 if fl > 0 else 0.03)),
                dimension_overrides_mm={"width_mm": half_w * 920.0, "length_mm": spec.depth_m * 920.0},
                floor_index=fl,
                room_name="Living / Dining",
                room_zone="living",
                assembly_id=spec.assembly_id,
                assembly_role="floor_finish",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=f"{spec.assembly_id}-clg-res-{fl}",
                variant_id="CLG-TGRID-ACOUSTIC",
                name=f"Apartment Gypsum / Acoustic Ceiling L{fl+1}",
                position_m=(ox + half_w, oy + half_d, z_bot + fh - 0.35),
                dimension_overrides_mm={"width_mm": spec.width_m * 900.0, "length_mm": spec.depth_m * 900.0},
                floor_index=fl,
                room_name="Living / Dining",
                room_zone="living",
                assembly_id=spec.assembly_id,
                assembly_role="ceiling_finish",
            )
        )

    # Roof Terrace Waterproofing & Protection Screed
    components.append(
        build_arch_component(
            catalog_id="arch_roofing_waterproof",
            component_id=f"{spec.assembly_id}-roof-wp",
            variant_id="ROOF-TERRACE-WP",
            name="Terrace SBS Waterproofing + XPS + Cool Screed",
            position_m=(ox + half_w, oy + half_d, oz + spec.floors * fh + 0.12),
            dimension_overrides_mm={"width_mm": spec.width_m * 1000.0, "length_mm": spec.depth_m * 1000.0},
            floor_index=spec.floors - 1,
            assembly_id=spec.assembly_id,
            assembly_role="roofing",
        )
    )

    if spec.residential_form == "stilt_house":
        stilt_base = generate_rcc_building_frame(
            RccFrameSpec(
                assembly_id=f"{spec.assembly_id}-stilts",
                bays_x=2,
                bays_y=2,
                bay_x_m=round(spec.width_m * 0.5, 2),
                bay_y_m=round(spec.depth_m * 0.5, 2),
                stories=1,
                story_height_m=2.6,
                column_shape="rectangular",
                include_core_and_stair=False,
                origin_m=(ox, oy, oz - 2.6),
            )
        )
        components.extend(stilt_base["components"])
    elif spec.residential_form == "earth_sheltered":
        components.append(
            build_arch_component(
                catalog_id="arch_roofing_waterproof",
                component_id=f"{spec.assembly_id}-earth-berm-cap",
                variant_id="ROOF-TERRACE-WP",
                name="Subsurface Earth-Sheltered Retaining Roof & Membrane",
                position_m=(ox + half_w, oy + half_d, oz + spec.floors * fh + 0.35),
                dimension_overrides_mm={"width_mm": (spec.width_m + 2.4) * 1000.0, "length_mm": (spec.depth_m + 2.4) * 1000.0, "thickness_mm": 450.0},
                floor_index=spec.floors - 1,
                assembly_id=spec.assembly_id,
                assembly_role="earth_berm_roof",
            )
        )
    elif spec.residential_form == "floating_house":
        components.append(
            build_arch_component(
                catalog_id="arch_roofing_waterproof",
                component_id=f"{spec.assembly_id}-pontoon-hull",
                variant_id="ROOF-TERRACE-WP",
                name="Cellular Marine Concrete Buoyancy Pontoon Deck",
                position_m=(ox + half_w, oy + half_d, oz - 0.65),
                dimension_overrides_mm={"width_mm": (spec.width_m + 3.0) * 1000.0, "length_mm": (spec.depth_m + 3.0) * 1000.0, "thickness_mm": 1200.0},
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role="buoyancy_pontoon",
            )
        )
    elif spec.residential_form == "courtyard_vernacular":
        for tag, py_off in (("veranda-s", -1.6), ("veranda-n", spec.depth_m + 1.6)):
            components.append(
                build_arch_component(
                    catalog_id="arch_railing_ada_ramp",
                    component_id=f"{spec.assembly_id}-{tag}",
                    variant_id="RAMP-ADA-1TO12",
                    name=f"Courtyard Veranda Colonade Wing ({tag})",
                    position_m=(ox + half_w, oy + py_off, oz + 0.25),
                    dimension_overrides_mm={"length_mm": spec.width_m * 1000.0},
                    floor_index=0,
                    assembly_id=spec.assembly_id,
                    assembly_role="courtyard_veranda",
                )
            )

    if solved_phys is None:
        solved_phys = size_rcc_frame_physics(
            width_m=spec.width_m,
            depth_m=spec.depth_m,
            bays_x=2,
            bays_y=2,
            stories=spec.floors,
            floor_height_m=spec.floor_height_m,
            live_load_kpa=spec.live_load_kn_m2,
            wind_speed_ms=spec.wind_speed_ms,
            seismic_zone=spec.seismic_zone,
            soil_bearing_kpa=spec.soil_bearing_kpa,
        )
    sync_openings_and_wall_finishes(components)
    schedules = generate_architectural_schedules(components)
    return {
        "assembly_id": spec.assembly_id,
        "building_type": f"residential_{spec.residential_form}" if spec.residential_form != "standard" else "residential_building",
        "floors": spec.floors,
        "floor_height_m": spec.floor_height_m,
        "component_count": len(components),
        "components": components,
        "schedules": schedules,
        "solved_physics": solved_phys,
    }


def generate_commercial_office(spec: CommercialOfficeSpec) -> dict[str, Any]:
    """Generate an editable commercial office building w/ curtain wall, elevators, escalators & BMU."""
    ox, oy, oz = spec.origin_m
    components: list[dict[str, Any]] = []
    solved_phys: dict[str, Any] | None = None

    if spec.include_structural_frame:
        rcc = generate_rcc_building_frame(
            RccFrameSpec(
                assembly_id=f"{spec.assembly_id}-str",
                bays_x=3,
                bays_y=2,
                bay_x_m=round(spec.width_m / 3.0, 2),
                bay_y_m=round(spec.depth_m * 0.5, 2),
                stories=spec.floors,
                story_height_m=spec.floor_height_m,
                slab_system="flat_drop_panel",
                include_core_and_stair=True,
                origin_m=spec.origin_m,
                live_load_kn_m2=spec.live_load_kn_m2,
                wind_speed_ms=spec.wind_speed_ms,
                seismic_zone=spec.seismic_zone,
                soil_bearing_kpa=spec.soil_bearing_kpa,
            )
        )
        solved_phys = rcc.get("solved_physics")
        for c in rcc["components"]:
            u = c.get("universal") or {}
            geom = u.get("geometry") or {}
            sp = geom.get("start_pt_m")
            fl = int(round((float(sp[2]) - oz) / max(0.5, spec.floor_height_m))) if sp else 0
            geom["floor_index"] = max(0, fl)
            c.setdefault("metadata", {})["floor_index"] = max(0, fl)
            components.append(c)

    fh = spec.floor_height_m
    half_w = spec.width_m * 0.5
    half_d = spec.depth_m * 0.5

    # Twin Traction / MRL Elevators + Lobby Escalator
    for e_idx, dx in enumerate((-1.4, 1.4)):
        components.append(
            build_arch_component(
                catalog_id="arch_elevator_escalator",
                component_id=f"{spec.assembly_id}-elev-{e_idx+1}",
                variant_id="ELEV-MRL-13P",
                name=f"Office Core Passenger Elevator {e_idx+1}",
                position_m=(ox + half_w + dx, oy + half_d, oz + spec.floors * fh * 0.5),
                dimension_overrides_mm={"height_mm": (spec.floors * fh + 4.8) * 1000.0},
                pit_depth_m=1.6,
                headroom_m=4.8,
                room_name="Lift Lobby",
                room_zone="vertical_core",
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role="elevator_core",
            )
        )
    components.append(
        build_arch_component(
            catalog_id="arch_elevator_escalator",
            component_id=f"{spec.assembly_id}-esc-1",
            variant_id="ESC-30DEG-1000",
            name="Atrium Commercial Escalator (G->L1)",
            position_m=(ox + spec.width_m * 0.3, oy + 2.5, oz + fh * 0.5),
            room_name="Main Atrium Lobby",
            room_zone="circulation",
            floor_index=0,
            assembly_id=spec.assembly_id,
            assembly_role="escalator",
        )
    )

    if spec.include_basement_parking:
        for p_idx in range(3):
            components.append(
                build_arch_component(
                    catalog_id="arch_fitout_ada_maintenance",
                    component_id=f"{spec.assembly_id}-park-stop-{p_idx+1}",
                    variant_id="PARK-STOP-GUARD",
                    name=f"Podium Parking Bay Stopper & Corner Guard #{p_idx+1}",
                    position_m=(ox + 2.5 + p_idx * 2.8, oy + spec.depth_m - 1.5, oz + 0.05),
                    floor_index=0,
                    room_name="Parking Zone",
                    room_zone="parking",
                    assembly_id=spec.assembly_id,
                    assembly_role="parking_safety",
                )
            )

    for fl in range(spec.floors):
        z_bot = oz + fl * fh
        z_mid = z_bot + fh * 0.5
        transom_sp = round(fh / max(2, round(fh / 1.2)), 3)
        fire_door_sill = 0.28 if fl > 0 else 0.0
        fire_door_h_m = min(2.10, max(1.85, fh - fire_door_sill - 0.55))
        fire_door_bot = z_bot + fire_door_sill
        core_part_len_m = min(5.0, max(2.8, spec.width_m / 3.0 - 0.9))
        core_part_y = oy + half_d + max(2.2, min(2.8, spec.depth_m * 0.16))

        # Unitized Curtain Wall North & South + Sunshade Louver Screen + Cladding Sides
        for side, cy in (("S", oy), ("N", oy + spec.depth_m)):
            cw_id = f"{spec.assembly_id}-cw{side}-{fl}"
            components.append(
                build_arch_component(
                    catalog_id="arch_curtain_wall",
                    component_id=cw_id,
                    variant_id="CW-UNIT-1.5X3.6",
                    name=f"Unitized DGU Curtain Wall {side} L{fl+1}",
                    position_m=(ox + half_w, cy, z_mid),
                    dimension_overrides_mm={"length_mm": spec.width_m * 1000.0, "height_mm": fh * 1000.0},
                    mullion_spacing_m=1.5,
                    transom_spacing_m=transom_sp,
                    floor_index=fl,
                    room_name="Open Plan Office",
                    room_zone="office",
                    assembly_id=spec.assembly_id,
                    assembly_role="curtain_wall",
                )
            )
            if fl > 0:
                components.append(
                    build_arch_component(
                        catalog_id="arch_cladding_louvers",
                        component_id=f"{spec.assembly_id}-louver-{side}-{fl}",
                        variant_id="LOUVER-BRISE-SOLEIL",
                        name=f"Aluminum Sunshade Louver {side} L{fl+1}",
                        position_m=(ox + half_w, cy + (-0.45 if side == "S" else 0.45), z_bot + fh * 0.72),
                        dimension_overrides_mm={"length_mm": spec.width_m * 850.0},
                        floor_index=fl,
                        assembly_id=spec.assembly_id,
                        assembly_role="sunshade_louver",
                    )
                )

        # Dry-stone / ACP Cladding on East & West Cores
        for side, cx in (("W", ox), ("E", ox + spec.width_m)):
            components.append(
                build_arch_component(
                    catalog_id="arch_cladding_louvers",
                    component_id=f"{spec.assembly_id}-clad-{side}-{fl}",
                    variant_id="CLAD-ACP-A2",
                    name=f"ACP FR-A2 Facade Cladding {side} L{fl+1}",
                    position_m=(cx, oy + half_d, z_mid),
                    rotation_deg=(0.0, 0.0, 90.0),
                    dimension_overrides_mm={"length_mm": spec.depth_m * 1000.0, "height_mm": fh * 1000.0},
                    floor_index=fl,
                    assembly_id=spec.assembly_id,
                    assembly_role="facade_cladding",
                )
            )

        # Core Acoustic Partition + Fire Exit Door + Accessible Washroom Core + Raised Floor & Acoustic T-Grid Ceiling
        core_part_id = f"{spec.assembly_id}-core-part-{fl}"
        components.append(
            build_arch_component(
                catalog_id="arch_drywall_partition",
                component_id=core_part_id,
                variant_id="DW-STC50-125",
                name=f"Service Core Acoustic Partition L{fl+1}",
                position_m=(ox + half_w, core_part_y, z_mid),
                dimension_overrides_mm={"length_mm": round(core_part_len_m * 1000.0, 1), "height_mm": fh * 1000.0},
                floor_index=fl,
                room_name="Service Core",
                room_zone="core",
                assembly_id=spec.assembly_id,
                assembly_role="core_partition",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_door_assembly",
                component_id=f"{spec.assembly_id}-fire-door-{fl}",
                variant_id="DOOR-FD120-PANIC",
                name=f"2-Hr Fire-Rated Exit Door L{fl+1}",
                position_m=(ox + half_w - 0.8, core_part_y, fire_door_bot + fire_door_h_m * 0.5),
                dimension_overrides_mm={"height_mm": round(fire_door_h_m * 1000.0, 1)},
                sill_height_m=fire_door_sill,
                host_component_id=core_part_id,
                floor_index=fl,
                room_name="Fire Escape Core",
                room_zone="egress",
                assembly_id=spec.assembly_id,
                assembly_role="fire_door",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_fitout_ada_maintenance",
                component_id=f"{spec.assembly_id}-wc-ada-{fl}",
                variant_id="FIT-WASHROOM-ADA",
                name=f"Accessible Washroom Core Pod L{fl+1}",
                position_m=(ox + half_w + min(1.6, core_part_len_m * 0.35), oy + half_d + 1.5, z_bot + 1.05),
                floor_index=fl,
                room_name="Washroom Core",
                room_zone="wet_core",
                assembly_id=spec.assembly_id,
                assembly_role="washroom_fitout",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=f"{spec.assembly_id}-raf-{fl}",
                variant_id="FLR-RAISED-ACCESS",
                name=f"Office Raised Access Floor L{fl+1}",
                position_m=(ox + half_w, oy + half_d, z_bot + (0.19 if fl > 0 else 0.04)),
                dimension_overrides_mm={"width_mm": spec.width_m * 920.0, "length_mm": spec.depth_m * 920.0},
                floor_index=fl,
                room_name="Open Plan Office",
                room_zone="office",
                assembly_id=spec.assembly_id,
                assembly_role="raised_floor",
            )
        )
        components.append(
            build_arch_component(
                catalog_id="arch_floor_ceiling_finish",
                component_id=f"{spec.assembly_id}-clg-{fl}",
                variant_id="CLG-TGRID-ACOUSTIC",
                name=f"Office T-Grid Acoustic Ceiling L{fl+1}",
                position_m=(ox + half_w, oy + half_d, z_bot + fh - 0.35),
                dimension_overrides_mm={"width_mm": spec.width_m * 920.0, "length_mm": spec.depth_m * 920.0},
                floor_index=fl,
                room_name="Open Plan Office",
                room_zone="office",
                assembly_id=spec.assembly_id,
                assembly_role="acoustic_ceiling",
            )
        )

    # Terrace Waterproofing + Rooftop BMU Maintenance Davit
    components.append(
        build_arch_component(
            catalog_id="arch_roofing_waterproof",
            component_id=f"{spec.assembly_id}-roof-wp",
            variant_id="ROOF-TERRACE-WP",
            name="Office Terrace Waterproofing + Cool Roof Screed",
            position_m=(ox + half_w, oy + half_d, oz + spec.floors * fh + 0.12),
            dimension_overrides_mm={"width_mm": spec.width_m * 1000.0, "length_mm": spec.depth_m * 1000.0},
            floor_index=spec.floors - 1,
            assembly_id=spec.assembly_id,
            assembly_role="roofing",
        )
    )
    components.append(
        build_arch_component(
            catalog_id="arch_fitout_ada_maintenance",
            component_id=f"{spec.assembly_id}-bmu-1",
            variant_id="BMU-DAVIT-EN795",
            name="Rooftop BMU Facade Maintenance Davit & Anchor",
            position_m=(ox + 2.0, oy + 1.0, oz + spec.floors * fh + 0.55),
            floor_index=spec.floors - 1,
            assembly_id=spec.assembly_id,
            assembly_role="bmu_maintenance",
        )
    )

    if solved_phys is None:
        solved_phys = size_rcc_frame_physics(
            width_m=spec.width_m,
            depth_m=spec.depth_m,
            bays_x=3,
            bays_y=2,
            stories=spec.floors,
            floor_height_m=spec.floor_height_m,
            live_load_kpa=spec.live_load_kn_m2,
            wind_speed_ms=spec.wind_speed_ms,
            seismic_zone=spec.seismic_zone,
            soil_bearing_kpa=spec.soil_bearing_kpa,
        )
    sync_openings_and_wall_finishes(components)
    schedules = generate_architectural_schedules(components)
    return {
        "assembly_id": spec.assembly_id,
        "building_type": "commercial_office",
        "floors": spec.floors,
        "floor_height_m": spec.floor_height_m,
        "component_count": len(components),
        "components": components,
        "schedules": schedules,
        "solved_physics": solved_phys,
    }


class ParkingGarageSpec(BaseModel):
    assembly_id: str = "comm-parking-1"
    width_m: float = Field(default=28.0, gt=10.0, le=60.0)
    depth_m: float = Field(default=20.0, gt=10.0, le=50.0)
    floors: int = Field(default=3, ge=1, le=12)
    floor_height_m: float = Field(default=3.2, ge=2.8, le=5.0)
    garage_form: Literal["mlcp_ramp", "automated_tower", "ev_plaza_canopy"] = "mlcp_ramp"
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    wind_speed_ms: float = Field(default=44.0, ge=15.0, le=85.0)
    seismic_zone: str = "III"
    soil_bearing_kpa: float = Field(default=220.0, ge=50.0, le=2000.0)
    live_load_kn_m2: float = Field(default=5.0, ge=2.0, le=20.0)


def generate_parking_or_canopy(spec: ParkingGarageSpec) -> dict[str, Any]:
    """Generate an editable multi-level car park (MLCP), automated parking tower, or EV charging canopy plaza."""
    ox, oy, oz = spec.origin_m
    fh = spec.floor_height_m
    half_w, half_d = spec.width_m * 0.5, spec.depth_m * 0.5
    rcc = generate_rcc_building_frame(
        RccFrameSpec(
            assembly_id=f"{spec.assembly_id}-str",
            bays_x=3 if spec.garage_form != "automated_tower" else 2,
            bays_y=2,
            bay_x_m=round(min(12.0, max(4.0, spec.width_m / (3.0 if spec.garage_form != "automated_tower" else 2.0))), 2),
            bay_y_m=round(min(12.0, max(4.0, spec.depth_m * 0.5)), 2),
            stories=spec.floors,
            story_height_m=fh,
            slab_system="flat_drop_panel" if spec.garage_form == "mlcp_ramp" else "two_way_solid",
            include_core_and_stair=spec.garage_form != "ev_plaza_canopy",
            origin_m=spec.origin_m,
            live_load_kn_m2=spec.live_load_kn_m2,
            wind_speed_ms=spec.wind_speed_ms,
            seismic_zone=spec.seismic_zone,
            soil_bearing_kpa=spec.soil_bearing_kpa,
        )
    )
    components = list(rcc["components"])
    for fl in range(spec.floors):
        z_bot = oz + fl * fh
        components.append(
            build_arch_component(
                catalog_id="arch_railing_ada_ramp",
                component_id=f"{spec.assembly_id}-ramp-{fl}",
                variant_id="RAMP-ADA-1TO12",
                name=f"{'Mechanical Shuttle Lift Bay' if spec.garage_form == 'automated_tower' else 'Helical Deck Ramp & Bumper'} L{fl+1}",
                position_m=(ox + spec.width_m - 2.5, oy + half_d, z_bot + fh * 0.45),
                dimension_overrides_mm={"roof_pitch_deg": 6.5 if spec.garage_form == "mlcp_ramp" else 0.0},
                floor_index=fl,
                assembly_id=spec.assembly_id,
                assembly_role="parking_ramp",
            )
        )
    if spec.garage_form != "ev_plaza_canopy":
        components.append(
            build_arch_component(
                catalog_id="arch_elevator_escalator",
                component_id=f"{spec.assembly_id}-lift-1",
                variant_id="ELEV-MRL-13P",
                name="Vehicle/Passenger Circulation Lift Shaft",
                position_m=(ox + half_w, oy + half_d, oz + spec.floors * fh * 0.5),
                dimension_overrides_mm={"height_mm": (spec.floors * fh + 3.5) * 1000.0},
                pit_depth_m=1.5,
                headroom_m=3.5,
                floor_index=0,
                assembly_id=spec.assembly_id,
                assembly_role="vertical_core",
            )
        )
    components.append(
        build_arch_component(
            catalog_id="arch_roofing_waterproof",
            component_id=f"{spec.assembly_id}-top-canopy",
            variant_id="ROOF-TERRACE-WP",
            name="Parking Deck Wearing Course / Solar EV Canopy Roof",
            position_m=(ox + half_w, oy + half_d, oz + spec.floors * fh + 0.14),
            dimension_overrides_mm={"width_mm": spec.width_m * 1000.0, "length_mm": spec.depth_m * 1000.0},
            floor_index=max(0, spec.floors - 1),
            assembly_id=spec.assembly_id,
            assembly_role="roofing",
        )
    )
    schedules = generate_architectural_schedules(components)
    return {
        "assembly_id": spec.assembly_id,
        "building_type": f"parking_{spec.garage_form}",
        "floors": spec.floors,
        "floor_height_m": fh,
        "component_count": len(components),
        "components": components,
        "schedules": schedules,
        "solved_physics": rcc.get("solved_physics"),
    }
