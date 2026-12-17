"""Transport, Bridge, Railway, Tunnel & Aviation Reference Generators (Plan 07 §7.1-7.5).

Generates coordinated UniversalComponent assemblies across all 5 Plan 07 subsystems
and provides single-pass parametric alignment regeneration (`update_transport_alignment`)
that moves/updates every station-dependent element, profile, clearance, and quantity.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
)
from app.services.design.geotech_catalog import build_geotech_component
from app.services.design.rebar_catalog import build_detailing_component
from app.services.design.rebar_member_integration import build_code_profiled_member_cage
from app.services.design.standard_physics_sizer import (
    size_aviation_physics,
    size_bridge_physics,
    size_rail_physics,
    size_road_physics,
    size_tunnel_physics,
)
from app.services.design.structural_frames import _rotation_deg_from_endpoints
from app.services.design.transport_alignment import (
    EarthworkRequest,
    EarthworkStationSample,
    HighwayGeometryRequest,
    ParametricAlignmentSpec,
    RailwayCantRequest,
    ResolvedAlignment,
    TunnelLiningRequest,
    calculate_earthwork_cut_fill,
    calculate_highway_geometry,
    calculate_railway_cant,
    calculate_tunnel_lining,
)
from app.services.design.transport_catalog import get_transport_catalog_entry


def _make_transport_component(
    comp_id: str,
    name: str,
    catalog_id: str,
    variant_id: str,
    *,
    position_m: tuple[float, float, float],
    size_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    station_m: float | None = None,
    chainage_start_m: float | None = None,
    chainage_end_m: float | None = None,
    superelevation_pct: float | None = None,
    grade_pct: float | None = None,
    curve_radius_m: float | None = None,
    centerline_m: list[tuple[float, float, float]] | None = None,
    start_pt_m: tuple[float, float, float] | None = None,
    end_pt_m: tuple[float, float, float] | None = None,
    vertical_clearance_m: float | None = None,
    layers_m: list[float] | None = None,
    tunnel_outer_diameter_m: float | None = None,
    lining_thickness_m: float | None = None,
    track_gauge_m: float | None = None,
    extra_metadata: dict[str, Any] | None = None,
    parent_id: str | None = None,
    dimension_overrides_mm: dict[str, Any] | None = None,
    category_override: str | None = None,
) -> dict[str, Any]:
    entry = get_transport_catalog_entry(catalog_id, variant_id)
    if entry is None:
        raise ValueError(f"Unknown transport catalog item: {catalog_id}::{variant_id}")
    var = entry["selected_variant"]
    univ_tpl = deepcopy(var["universal_template"])

    geom = univ_tpl["geometry"]
    geom["width_mm"] = round(max(10.0, size_m[1] * 1000.0), 2)
    geom["height_mm"] = round(max(10.0, size_m[2] * 1000.0), 2)
    # Width is the instance envelope. Keep the catalog's wall or flange thickness.
    if not geom.get("thickness_mm"):
        geom["thickness_mm"] = round(max(10.0, size_m[1] * 1000.0), 2)
    geom["length_mm"] = round(max(10.0, size_m[0] * 1000.0), 2)
    if dimension_overrides_mm:
        geom.update(dimension_overrides_mm)
    if station_m is not None:
        geom["station_m"] = round(station_m, 3)
    if chainage_start_m is not None:
        geom["chainage_start_m"] = round(chainage_start_m, 3)
    if chainage_end_m is not None:
        geom["chainage_end_m"] = round(chainage_end_m, 3)
    if superelevation_pct is not None:
        geom["superelevation_pct"] = round(superelevation_pct, 3)
    if grade_pct is not None:
        geom["grade_pct"] = round(grade_pct, 3)
    if curve_radius_m is not None:
        geom["curve_radius_m"] = round(curve_radius_m, 3)
    if centerline_m is not None:
        geom["centerline_m"] = [list(p) for p in centerline_m]
    if start_pt_m is not None:
        geom["start_pt_m"] = list(start_pt_m)
    if end_pt_m is not None:
        geom["end_pt_m"] = list(end_pt_m)
    if vertical_clearance_m is not None:
        geom["vertical_clearance_m"] = round(vertical_clearance_m, 3)
    if layers_m is not None:
        geom["layer_thicknesses_m"] = [round(v, 4) for v in layers_m]
    if tunnel_outer_diameter_m is not None:
        geom["tunnel_outer_diameter_m"] = round(tunnel_outer_diameter_m, 3)
    if lining_thickness_m is not None:
        geom["lining_thickness_m"] = round(lining_thickness_m, 3)
    if track_gauge_m is not None:
        geom["track_gauge_m"] = round(track_gauge_m, 4)

    univ_tpl["identity"]["component_id"] = comp_id
    univ_tpl["placement"]["position_m"] = [round(v, 4) for v in position_m]
    univ_tpl["placement"]["rotation_deg"] = [round(v, 3) for v in rotation_deg]
    univ_tpl["construction"]["parent_id"] = parent_id
    univ_tpl["construction"]["assembly_id"] = parent_id or catalog_id

    validated = UniversalComponentProperties.model_validate(univ_tpl)
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(
        validated.geometry,
        validated.material.density_kg_m3,
        count=validated.quantities.count,
    )
    univ_dict = validated.model_dump()
    univ_dict["quantities"].update(
        {
            "length_m": length_m,
            "area_m2": area_m2,
            "volume_m3": vol_m3,
            "mass_kg": mass_kg,
        }
    )

    mat_color = entry["appearance"]["color"]
    mat_rough = entry["appearance"]["roughness"]
    mat_metal = entry["appearance"]["metalness"]

    metadata: dict[str, Any] = {
        "catalog_id": catalog_id,
        "variant_id": var["variant_id"],
        "family": entry["family"],
        "profile": entry["profile"],
        "station_m": round(station_m, 3) if station_m is not None else None,
        "chainage_start_m": round(chainage_start_m, 3) if chainage_start_m is not None else None,
        "chainage_end_m": round(chainage_end_m, 3) if chainage_end_m is not None else None,
        "superelevation_pct": superelevation_pct,
        "vertical_clearance_m": vertical_clearance_m,
    }
    if extra_metadata:
        metadata.update(extra_metadata)

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": comp_id,
            "name": name,
            "category": category_override or entry["category"],
            "structural_tier": entry["structural_tier"],
            "layer_group": category_override or entry["layer_group"],
            "material_family": var["material_family"],
            "material": {
                "name": entry["material"].get("finish") or var["label"],
                "color": mat_color,
                "roughness": mat_rough,
                "metalness": mat_metal,
            },
            "transform": {
                "position": [round(v, 4) for v in position_m],
                "rotation_deg": [round(v, 3) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "geometry": {
                "kind": "box",
                "size": [round(max(0.05, v), 4) for v in size_m],
            },
            "visible": True,
            "locked": False,
            "parent_id": parent_id,
            "metadata": metadata,
            "universal": univ_dict,
        },
        in_place=True,
    )


def _aggregate_quantities(components: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, dict[str, float]] = {}
    total_vol = 0.0
    total_mass = 0.0
    total_len = 0.0
    for c in components:
        q = (c.get("universal") or {}).get("quantities") or {}
        cat = str(c.get("category") or "other")
        bucket = by_category.setdefault(cat, {"count": 0, "length_m": 0.0, "volume_m3": 0.0, "mass_kg": 0.0})
        bucket["count"] += int(q.get("count") or 1)
        bucket["length_m"] = round(bucket["length_m"] + float(q.get("length_m") or 0.0), 3)
        bucket["volume_m3"] = round(bucket["volume_m3"] + float(q.get("volume_m3") or 0.0), 4)
        bucket["mass_kg"] = round(bucket["mass_kg"] + float(q.get("mass_kg") or 0.0), 2)
        total_len += float(q.get("length_m") or 0.0)
        total_vol += float(q.get("volume_m3") or 0.0)
        total_mass += float(q.get("mass_kg") or 0.0)
    return {
        "component_count": len(components),
        "total_length_m": round(total_len, 3),
        "total_volume_m3": round(total_vol, 3),
        "total_mass_tons": round(total_mass / 1000.0, 3),
        "by_category": by_category,
    }


# =============================================================================
# 7.1 BRIDGES & VIADUCTS GENERATOR
# =============================================================================


class BridgeSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    bridge_form: Literal[
        "psc_i_girder",
        "box_girder",
        "cable_stayed",
        "arch",
        "truss",
        "suspension",
        "cantilever",
        "viaduct",
        "pedestrian",
        "movable",
        "floating",
        "utility_crossing",
        "transporter",
    ] = "psc_i_girder"
    deck_width_m: float = Field(default=12.5, gt=1.5)
    deck_depth_m: float = Field(default=1.85, gt=0.3)
    span_length_m: float = Field(default=30.0, gt=5.0)
    vertical_clearance_m: float = Field(default=6.0, gt=1.5)
    soil_bearing_kpa: float = Field(default=240.0, gt=20.0)
    wind_speed_ms: float = Field(default=44.0, gt=5.0)
    girder_count: int = Field(default=4, ge=1)
    alignment: ParametricAlignmentSpec = Field(
        default_factory=lambda: ParametricAlignmentSpec(
            waypoints_xy=[(0.0, 0.0), (60.0, 0.0), (120.0, 15.0)],
            start_elevation_m=7.5,
            ground_elevation_m=0.0,
            station_interval_m=30.0,
        )
    )


def generate_bridge_assembly(spec: BridgeSpec) -> dict[str, Any]:
    bridge_phys = size_bridge_physics(
        bridge_form=spec.bridge_form,
        span_length_m=spec.span_length_m,
        deck_width_m=spec.deck_width_m,
        deck_depth_m=spec.deck_depth_m,
        girder_count=spec.girder_count,
        vertical_clearance_m=spec.vertical_clearance_m,
        soil_bearing_kpa=spec.soil_bearing_kpa,
        wind_speed_ms=spec.wind_speed_ms,
    )
    eff_deck_depth = spec.deck_depth_m if spec.bridge_form == "floating" else float(bridge_phys["recommended_deck_depth_m"])
    eff_pier_d = max(2.2, float(bridge_phys["recommended_pier_diameter_m"]))
    eff_pile_len = float(bridge_phys["recommended_pile_length_m"])

    align_spec = spec.alignment.model_copy()
    if align_spec.start_elevation_m < spec.vertical_clearance_m:
        align_spec.start_elevation_m = spec.vertical_clearance_m + eff_deck_depth
    align = ResolvedAlignment(align_spec)
    total_len = align.total_length_m
    n_spans = max(1, round(total_len / spec.span_length_m))
    span_step = total_len / n_spans
    pier_stations = [i * span_step for i in range(n_spans + 1)]

    deck_cat = (
        "tr.bridge.box_girder"
        if spec.bridge_form in ("box_girder", "cable_stayed", "suspension", "cantilever", "viaduct", "movable", "transporter")
        else "tr.bridge.psc_i_girder"
    )
    deck_var = "BOX-COMP-50M" if spec.bridge_form == "transporter" else ("BOX-CONC-35M" if deck_cat == "tr.bridge.box_girder" else "PSC-30M-12W")

    components: list[dict[str, Any]] = []
    min_clearance = float("inf")

    for i in range(n_spans):
        s0, s1 = pier_stations[i], pier_stations[i + 1]
        sm = 0.5 * (s0 + s1)
        f0 = align.sample_frame(s0)
        f1 = align.sample_frame(s1)
        fm = align.sample_frame(sm)
        dx = f1["x_m"] - f0["x_m"]
        dy = f1["y_m"] - f0["y_m"]
        dz = f1["z_m"] - f0["z_m"]
        chord = max(1.0, math.hypot(dx, dy))
        yaw = math.degrees(math.atan2(dy, dx))
        clear_here = (fm["z_m"] - eff_deck_depth) - fm["ground_z_m"]
        min_clearance = min(min_clearance, clear_here)

        deck_z = fm["z_m"] - eff_deck_depth * 0.5
        components.append(
            _make_transport_component(
                f"br-span-{i + 1}",
                f"{spec.bridge_form.upper()} Span {i + 1} ({round(s0, 1)}m–{round(s1, 1)}m)",
                deck_cat,
                deck_var,
                position_m=(fm["x_m"], fm["y_m"], deck_z),
                size_m=(chord, spec.deck_width_m, eff_deck_depth),
                rotation_deg=(spec.alignment.superelevation_pct * 0.57, -math.degrees(math.atan2(dz, chord)), yaw),
                station_m=sm,
                chainage_start_m=s0,
                chainage_end_m=s1,
                superelevation_pct=spec.alignment.superelevation_pct,
                grade_pct=fm["grade_pct"],
                curve_radius_m=spec.alignment.curve_radius_m,
                centerline_m=[(f0["x_m"], f0["y_m"], deck_z), (f1["x_m"], f1["y_m"], deck_z)],
                vertical_clearance_m=clear_here,
                extra_metadata={"bridge_form": spec.bridge_form, "span_index": i + 1, "uls_deck_moment_knm": bridge_phys["uls_deck_moment_knm"]},
            )
        )

        # Left and right NJ barriers per span
        nx, ny = fm["normal"]
        half_off = max(0.5, spec.deck_width_m * 0.5 - 0.35)
        for side_lbl, sign in (("L", 1.0), ("R", -1.0)):
            components.append(
                _make_transport_component(
                    f"br-barrier-{side_lbl}-{i + 1}",
                    f"Crash Barrier {side_lbl} Span {i + 1}",
                    "tr.bridge.expansion_barrier",
                    "BARR-NJ-TL4",
                    position_m=(fm["x_m"] + sign * half_off * nx, fm["y_m"] + sign * half_off * ny, fm["z_m"] + 0.42),
                    size_m=(chord, 0.45, 0.84),
                    rotation_deg=(0.0, 0.0, yaw),
                    station_m=sm,
                    chainage_start_m=s0,
                    chainage_end_m=s1,
                    parent_id=f"br-span-{i + 1}",
                )
            )

    # Substructure: end abutments, approach ramps, piles, pile caps, POT bearings, intermediate piers & pylons
    for idx, st in enumerate(pier_stations):
        fr = align.sample_frame(st)
        top_z = fr["z_m"] - eff_deck_depth
        bot_z = fr["ground_z_m"]
        pier_h = max(2.0, top_z - bot_z)
        mid_z = bot_z + pier_h * 0.5
        tx, ty = fr["tangent"]
        nx, ny = fr["normal"]
        is_end = idx == 0 or idx == len(pier_stations) - 1

        # POT / Elastomeric bearings at pier/abutment cap under superstructure soffit
        for b_lbl, sign in (("L", 1.0), ("R", -1.0)):
            b_off = max(0.8, spec.deck_width_m * 0.28)
            components.append(
                _make_transport_component(
                    f"br-bearing-{idx + 1}-{b_lbl}",
                    f"POT Bearing {idx + 1}-{b_lbl} (Ch {round(st, 1)}m)",
                    "tr.bridge.pier_hammerhead",
                    bridge_phys["bearing_unit"],
                    position_m=(fr["x_m"] + sign * b_off * nx, fr["y_m"] + sign * b_off * ny, top_z - 0.12),
                    size_m=(0.85, 0.85, 0.24),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=st,
                    category_override="bearings",
                )
            )

        # Pile cap & deep bored foundation piles sized by static equilibrium + IS 2911 capacity
        cap_h = 1.2
        cap_w = round(max(3.6, spec.deck_width_m * 0.72), 2)
        cap_z = bot_z - cap_h * 0.5
        pile_len = eff_pile_len
        components.append(
            _make_transport_component(
                f"br-pcap-{idx + 1}",
                f"Bridge Pile Cap {idx + 1} (Ch {round(st, 1)}m)",
                "tr.bridge.abutment_approach",
                "ABUT-CANT-12M",
                position_m=(fr["x_m"], fr["y_m"], cap_z),
                size_m=(3.6, cap_w, cap_h),
                rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                station_m=st,
            )
        )
        pile_x_offs = (-1.0, 1.0)
        pile_y_offs = (-cap_w * 0.30, cap_w * 0.30)
        p_idx = 0
        for px_l in pile_x_offs:
            for py_l in pile_y_offs:
                p_idx += 1
                if is_end and p_idx > 2:
                    break
                wx = fr["x_m"] + px_l * tx + py_l * nx
                wy = fr["y_m"] + px_l * ty + py_l * ny
                components.append(
                    build_geotech_component(
                        "geo.deep.pile",
                        component_id=f"br-pile-{idx + 1}-{p_idx}",
                        variant_id="BORED-D600-15M",
                        position_m=(wx, wy, bot_z - cap_h - pile_len * 0.5),
                        custom_dimensions={"diameter_mm": 900.0, "length_mm": pile_len * 1000.0},
                        embedment_m=pile_len,
                        assembly_id="bridge-substructure",
                        assembly_role="foundation_pile",
                        parent_id=f"br-pcap-{idx + 1}",
                        name_override=f"Bridge Foundation Bored Pile P{idx + 1}-{p_idx} (D900)",
                    )
                )

        if is_end:
            end_lbl = "Start" if idx == 0 else "End"
            components.append(
                _make_transport_component(
                    f"br-abut-{idx + 1}",
                    f"Abutment & Wing Walls ({end_lbl} Ch {round(st, 1)}m)",
                    "tr.bridge.abutment_approach",
                    "ABUT-CANT-12M",
                    position_m=(fr["x_m"], fr["y_m"], mid_z),
                    size_m=(3.5, spec.deck_width_m + 1.2, pier_h),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=st,
                )
            )
            components.append(
                _make_transport_component(
                    f"br-expj-{idx + 1}",
                    f"Expansion Joint ({end_lbl} Ch {round(st, 1)}m)",
                    "tr.bridge.expansion_barrier",
                    "EXP-MOD-160",
                    position_m=(fr["x_m"], fr["y_m"], fr["z_m"] - 0.05),
                    size_m=(0.48, spec.deck_width_m, 0.22),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=st,
                )
            )
            if pier_h > 2.2:
                dir_out = -1.0 if idx == 0 else 1.0
                ramp_len = min(22.0, max(10.0, pier_h * 2.2))
                ramp_dz = max(0.4, fr["z_m"] - fr["ground_z_m"] - 0.35)
                ramp_pitch = math.degrees(math.atan2(ramp_dz, ramp_len)) * (-1.0 if idx == 0 else 1.0)
                rx_mid = fr["x_m"] + dir_out * tx * (ramp_len * 0.5 + 1.75)
                ry_mid = fr["y_m"] + dir_out * ty * (ramp_len * 0.5 + 1.75)
                rz_mid = fr["ground_z_m"] + ramp_dz * 0.5
                components.append(
                    _make_transport_component(
                        f"br-approach-{end_lbl.lower()}",
                        f"{end_lbl} Graded Approach Ramp & Slab",
                        "tr.bridge.abutment_approach",
                        "ABUT-INTEG-15M",
                        position_m=(rx_mid, ry_mid, rz_mid),
                        size_m=(ramp_len, spec.deck_width_m, max(0.8, ramp_dz * 0.35)),
                        rotation_deg=(0.0, ramp_pitch, fr["bearing_deg"]),
                        station_m=st,
                    )
                )
        else:
            is_pontoon = spec.bridge_form == "floating"
            pier_id = f"br-pier-{idx}"
            pier_name = f"Floating Pontoon Pier {idx}" if is_pontoon else f"Hammerhead Pier {idx} (Ch {round(st, 1)}m)"
            pier_w_m = max(eff_pier_d, spec.deck_width_m * 0.65)
            components.append(
                _make_transport_component(
                    pier_id,
                    pier_name,
                    "tr.bridge.pier_hammerhead",
                    "PIER-CIRC-1800",
                    position_m=(fr["x_m"], fr["y_m"], mid_z),
                    size_m=(eff_pier_d, pier_w_m, pier_h),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=st,
                )
            )
            if idx >= 1:
                pier_cage = build_code_profiled_member_cage(
                    f"{pier_id}-rebar",
                    (fr["x_m"], fr["y_m"], mid_z),
                    (eff_pier_d, pier_w_m, pier_h),
                    rotation_z_deg=fr["bearing_deg"],
                    parent_id=pier_id,
                    bar_dia_mm=25,
                    stirrup_dia_mm=12,
                    cover_m=0.055,
                    include_seismic_hooks=True,
                    include_l_hooks=True,
                    member_type="column",
                    concrete_grade="M35",
                    exposure_class="moderate",
                    has_structural_analysis_forces=True,
                    design_forces=bridge_phys["design_forces"]["pier"],
                )
                pier_cage["id"] = f"{pier_id}-rebar"
                pier_cage.setdefault("category", "rebar_cages")
                pier_cage.setdefault("geometry", {"kind": "box", "size": pier_cage["size"]})
                pier_cage.setdefault(
                    "transform",
                    {
                        "position": pier_cage["center"],
                        "rotation_deg": [0.0, 0.0, float(pier_cage.get("rotation_z_deg") or 0.0)],
                        "scale": [1.0, 1.0, 1.0],
                    },
                )
                pier_bar_univ = build_detailing_component(
                    "det.rebar.longitudinal",
                    component_id=f"{pier_id}-rebar",
                    variant_id="T25",
                    position_m=(fr["x_m"], fr["y_m"], mid_z),
                    rotation_deg=(0.0, 0.0, float(pier_cage.get("rotation_z_deg") or 0.0)),
                    custom_dimensions={"length_mm": max(500.0, round((pier_h - 0.11) * 1000.0, 1))},
                    parent_id=pier_id,
                    host_component_id=pier_id,
                    assembly_id="bridge_substructure",
                    layer_override="rebar_cages",
                    cover_m=0.055,
                )["universal"]
                pier_bar_univ["quantities"]["included"] = False
                pier_cage["universal"] = pier_bar_univ
                components.append(pier_cage)

            # Cable-stayed / suspension fan stays anchored to intermediate pylons rising cleanly atop deck level
            if spec.bridge_form in ("cable_stayed", "suspension"):
                pylon_bot_z = fr["z_m"] + 0.12
                pylon_top_z = fr["z_m"] + max(22.0, spec.span_length_m * 0.55)
                pylon_h = max(16.0, pylon_top_z - pylon_bot_z)
                pylon_mid_z = pylon_bot_z + pylon_h * 0.5
                components.append(
                    _make_transport_component(
                        f"br-pylon-{idx}",
                        f"Pylon Tower {idx} (Ch {round(st, 1)}m)",
                        "tr.bridge.cable_stay_pylon",
                        "PYLON-AFRAME-45M",
                        position_m=(fr["x_m"], fr["y_m"], pylon_mid_z),
                        size_m=(3.2, spec.deck_width_m + 2.4, pylon_h),
                        rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                        station_m=st,
                    )
                )
                stay_lat = max(1.2, spec.deck_width_m * 0.44)
                n_stays = min(6, max(4, round(span_step / 12.0)))
                head_zone_m = min(pylon_h * 0.36, max(4.0, n_stays * 1.35))
                stay_step_z = head_zone_m / max(1, n_stays)
                for side_s, side_sign in (("L", 1.0), ("R", -1.0)):
                    for fan_dir in (-1.0, 1.0):
                        for fan_k in range(1, n_stays + 1):
                            reach_frac = (fan_k / (n_stays + 0.65)) * 0.88
                            anch_s = max(0.0, min(total_len, st + fan_dir * span_step * reach_frac))
                            if abs(anch_s - st) < 3.0:
                                continue
                            af = align.sample_frame(anch_s)
                            anx, any_ = af["normal"]
                            pylon_pt = (
                                fr["x_m"] + side_sign * stay_lat * nx,
                                fr["y_m"] + side_sign * stay_lat * ny,
                                pylon_top_z - (fan_k - 0.5) * stay_step_z,
                            )
                            deck_pt = (
                                af["x_m"] + side_sign * stay_lat * anx,
                                af["y_m"] + side_sign * stay_lat * any_,
                                af["z_m"] + 0.35,
                            )
                            c_len = max(2.0, math.sqrt(sum((b - a) ** 2 for a, b in zip(deck_pt, pylon_pt))))
                            stay_rot = _rotation_deg_from_endpoints(deck_pt, pylon_pt)
                            components.append(
                                _make_transport_component(
                                    f"br-stay-{idx}-{side_s}-{'B' if fan_dir < 0 else 'F'}{fan_k}",
                                    f"Stay Cable P{idx}-{side_s} ({round(anch_s, 1)}m)",
                                    "tr.bridge.cable_stay_pylon",
                                    "STAY-37S-HDPE",
                                    position_m=((deck_pt[0] + pylon_pt[0]) * 0.5, (deck_pt[1] + pylon_pt[1]) * 0.5, (deck_pt[2] + pylon_pt[2]) * 0.5),
                                    size_m=(0.16, 0.16, c_len),
                                    rotation_deg=stay_rot,
                                    station_m=anch_s,
                                    start_pt_m=deck_pt,
                                    end_pt_m=pylon_pt,
                                    parent_id=f"br-pylon-{idx}",
                                    dimension_overrides_mm={
                                        "length_mm": round(c_len * 1000.0, 2),
                                        "width_mm": 160.0,
                                        "height_mm": 160.0,
                                        "diameter_mm": 160.0,
                                    },
                                )
                            )

    if spec.bridge_form == "transporter" and pier_stations:
        gondola_st = (
            0.5 * (pier_stations[1] + pier_stations[2])
            if len(pier_stations) >= 3
            else (0.5 * (pier_stations[0] + pier_stations[-1]) if len(pier_stations) >= 2 else total_len * 0.375)
        )
        mid_f = align.sample_frame(gondola_st)
        mx, my, mz = mid_f["x_m"], mid_f["y_m"], mid_f["z_m"]
        nx, ny = mid_f["normal"]
        gondola_z = max(mid_f["ground_z_m"] + 2.5, mz - max(4.5, eff_deck_depth * 2.5))
        components.append(
            _make_transport_component(
                "br-transporter-gondola",
                "Suspended Transporter Gondola Traveler",
                "tr.rail.station_turnout",
                "PLAT-METRO-140M",
                position_m=(mx, my, gondola_z),
                size_m=(14.0, max(6.0, spec.deck_width_m * 0.8), 1.4),
                rotation_deg=(0.0, 0.0, mid_f["bearing_deg"]),
                station_m=mid_f["station_m"],
                vertical_clearance_m=max(2.0, gondola_z - mid_f["ground_z_m"]),
                extra_metadata={"bridge_form": "transporter"},
            )
        )
        for s_lbl, sx_off in (("FL", 1.0), ("FR", -1.0)):
            h_len = max(2.0, (mz - eff_deck_depth) - gondola_z)
            components.append(
                _make_transport_component(
                    f"br-transporter-hanger-{s_lbl}",
                    f"Transporter Hanger Frame {s_lbl}",
                    "tr.rail.ohe_mast",
                    "OHE-BFD-8.8M",
                    position_m=(mx + sx_off * spec.deck_width_m * 0.32 * nx, my + sx_off * spec.deck_width_m * 0.32 * ny, gondola_z + h_len * 0.5),
                    size_m=(0.35, 0.35, h_len),
                    rotation_deg=(0.0, 0.0, mid_f["bearing_deg"]),
                    station_m=mid_f["station_m"],
                    parent_id="br-transporter-gondola",
                )
            )

    return {
        "project_type": "bridge",
        "system": "bridge",
        "spec": spec.model_dump(),
        "alignment_summary": {
            "total_length_m": round(total_len, 3),
            "span_count": n_spans,
            "pier_stations_m": [round(s, 2) for s in pier_stations],
            "min_vertical_clearance_m": round(min_clearance if min_clearance < 1e9 else spec.vertical_clearance_m, 3),
            "longitudinal_profile": align.longitudinal_profile(span_step * 0.5),
        },
        "solved_physics": bridge_phys,
        "quantities_summary": _aggregate_quantities(components),
        "components": components,
    }


# =============================================================================
# 7.2 ROADS, HIGHWAYS & INTERCHANGES GENERATOR
# =============================================================================


class RoadCorridorSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    road_form: Literal[
        "flexible_highway",
        "rigid_pqc",
        "intersection",
        "roundabout",
        "interchange",
        "unpaved_haul",
        "cycle_ped_path",
        "toll_weigh_plaza",
        "barrier_noise_wall",
        "signage_mast_gantry",
        "bus_truck_terminal",
    ] = "flexible_highway"
    carriageway_width_m: float = Field(default=14.0, gt=3.5)
    pavement_layers_m: list[float] = Field(default_factory=lambda: [0.25, 0.25, 0.08, 0.04])
    lanes: int = Field(default=4, ge=1)
    include_gantries_and_barriers: bool = True
    alignment: ParametricAlignmentSpec = Field(
        default_factory=lambda: ParametricAlignmentSpec(
            waypoints_xy=[(0.0, 0.0), (100.0, 0.0), (200.0, 40.0)],
            curve_radius_m=420.0,
            grade_pct=2.0,
            superelevation_pct=5.0,
            design_speed_kmh=100.0,
            station_interval_m=25.0,
            start_elevation_m=1.2,
            ground_elevation_m=0.0,
        )
    )


def generate_road_corridor(spec: RoadCorridorSpec) -> dict[str, Any]:
    road_phys = size_road_physics(
        design_speed_kmh=spec.alignment.design_speed_kmh,
        curve_radius_m=spec.alignment.curve_radius_m,
        superelevation_pct=spec.alignment.superelevation_pct,
        grade_pct=spec.alignment.grade_pct,
        lanes=spec.lanes,
        carriageway_width_m=spec.carriageway_width_m,
        road_form=spec.road_form,
    )
    align = ResolvedAlignment(spec.alignment)
    profile = align.longitudinal_profile(spec.alignment.station_interval_m)
    cat_id = (
        "tr.road.rigid_pavement"
        if spec.road_form in ("rigid_pavement", "rigid_pqc", "toll_weigh_plaza", "bus_truck_terminal")
        else ("tr.road.roundabout_interchange" if spec.road_form in ("roundabout", "interchange") else "tr.road.flexible_pavement")
    )
    var_id = (
        "PQC-280-DLC150"
        if cat_id == "tr.road.rigid_pavement"
        else ("RDBT-40M-2L" if spec.road_form == "roundabout" else ("RAMP-7.5M-LOOP" if spec.road_form == "interchange" else "HWY-4LANE-FLEX"))
    )
    total_thk = max(0.25, sum(spec.pavement_layers_m))

    components: list[dict[str, Any]] = []
    earthwork_samples: list[EarthworkStationSample] = []
    for f in profile:
        earthwork_samples.append(EarthworkStationSample(station_m=f["station_m"], design_z_m=f["z_m"], ground_z_m=f["ground_z_m"]))

    has_mid_apron = spec.road_form in ("roundabout", "intersection", "toll_weigh_plaza") and bool(profile)
    mid_cf = profile[len(profile) // 2] if profile else None
    apron_gap_half = 21.5

    for i in range(len(profile) - 1):
        f0, f1 = profile[i], profile[i + 1]
        s0, s1 = f0["station_m"], f1["station_m"]
        pave_spans: list[tuple[float, float]] = [(s0, s1)]
        if has_mid_apron and mid_cf is not None:
            gap_lo = mid_cf["station_m"] - apron_gap_half
            gap_hi = mid_cf["station_m"] + apron_gap_half
            trimmed: list[tuple[float, float]] = []
            if s0 < gap_lo - 0.5:
                trimmed.append((s0, min(s1, gap_lo)))
            if s1 > gap_hi + 0.5:
                trimmed.append((max(s0, gap_hi), s1))
            pave_spans = trimmed
        for sub_idx, (ps0, ps1) in enumerate(pave_spans):
            pf0 = align.sample_frame(ps0)
            pf1 = align.sample_frame(ps1)
            psm = 0.5 * (ps0 + ps1)
            pfm = align.sample_frame(psm)
            pdx = pf1["x_m"] - pf0["x_m"]
            pdy = pf1["y_m"] - pf0["y_m"]
            pdz = pf1["z_m"] - pf0["z_m"]
            pseg_len = max(0.5, math.hypot(pdx, pdy))
            pyaw = math.degrees(math.atan2(pdy, pdx))
            pslope_deg = -math.degrees(math.atan2(pdz, pseg_len))
            proll_deg = math.degrees(math.atan(spec.alignment.superelevation_pct / 100.0))
            p_suffix = f"{i + 1}" if len(pave_spans) == 1 and sub_idx == 0 else f"{i + 1}-{sub_idx + 1}"
            components.append(
                _make_transport_component(
                    f"rd-pave-{p_suffix}",
                    f"Pavement Seg {p_suffix} (Ch {round(ps0, 1)}–{round(ps1, 1)}m)",
                    cat_id,
                    var_id,
                    position_m=(pfm["x_m"], pfm["y_m"], pfm["z_m"] - total_thk * 0.5),
                    size_m=(pseg_len, spec.carriageway_width_m, total_thk),
                    rotation_deg=(proll_deg, pslope_deg, pyaw),
                    station_m=psm,
                    chainage_start_m=ps0,
                    chainage_end_m=ps1,
                    superelevation_pct=spec.alignment.superelevation_pct,
                    grade_pct=pfm["grade_pct"],
                    curve_radius_m=spec.alignment.curve_radius_m,
                    layers_m=spec.pavement_layers_m,
                )
            )

        sm = 0.5 * (s0 + s1)
        fm = align.sample_frame(sm)
        dx = f1["x_m"] - f0["x_m"]
        dy = f1["y_m"] - f0["y_m"]
        dz = f1["z_m"] - f0["z_m"]
        seg_len = max(0.5, math.hypot(dx, dy))
        yaw = math.degrees(math.atan2(dy, dx))
        slope_deg = -math.degrees(math.atan2(dz, seg_len))

        if spec.include_gantries_and_barriers:
            nx, ny = fm["normal"]
            edge_off = spec.carriageway_width_m * 0.5 + 0.45
            for side_lbl, sign in (("L", 1.0), ("R", -1.0)):
                components.append(
                    _make_transport_component(
                        f"rd-guard-{side_lbl}-{i + 1}",
                        f"W-Beam Guardrail {side_lbl} Seg {i + 1}",
                        "tr.road.barrier_gantry_drain",
                        "WBEAM-4M-POST",
                        position_m=(fm["x_m"] + sign * edge_off * nx, fm["y_m"] + sign * edge_off * ny, fm["z_m"] + 0.38),
                        size_m=(seg_len, 0.32, 0.75),
                        rotation_deg=(0.0, slope_deg, yaw),
                        station_m=sm,
                        chainage_start_m=s0,
                        chainage_end_m=s1,
                    )
                )

    if spec.include_gantries_and_barriers and profile:
        mid_f = profile[len(profile) // 2]
        gnx, gny = mid_f["normal"]
        g_span = spec.carriageway_width_m + 1.5
        components.append(
            _make_transport_component(
                "rd-gantry-1",
                f"Overhead Signage Gantry (Ch {mid_f['station_m']}m)",
                "tr.road.barrier_gantry_drain",
                "GANTRY-16M-PORTAL",
                position_m=(mid_f["x_m"], mid_f["y_m"], mid_f["z_m"] + 3.1),
                size_m=(0.6, g_span, 6.2),
                rotation_deg=(0.0, 0.0, mid_f["bearing_deg"]),
                station_m=mid_f["station_m"],
                vertical_clearance_m=5.5,
            )
        )
        for s_lbl, sign in (("L", 1.0), ("R", -1.0)):
            ped_top = mid_f["z_m"] + 0.05
            ped_bot = min(mid_f["ground_z_m"] - 0.35, ped_top - 0.5)
            ped_h = max(0.5, ped_top - ped_bot)
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    component_id=f"rd-gantry-fdn-{s_lbl}",
                    position_m=(
                        mid_f["x_m"] + sign * (g_span * 0.5 - 0.2) * gnx,
                        mid_f["y_m"] + sign * (g_span * 0.5 - 0.2) * gny,
                        ped_bot + ped_h * 0.5,
                    ),
                    custom_dimensions={"width_mm": 1200.0, "height_mm": 1200.0, "thickness_mm": round(ped_h * 1000.0, 1)},
                    assembly_id="road-gantry-substructure",
                    assembly_role="footing",
                    parent_id="rd-gantry-1",
                    name_override=f"Gantry Pedestal Footing {s_lbl}",
                )
            )

    if spec.road_form in ("roundabout", "intersection") and profile:
        cf = profile[len(profile) // 2]
        components.append(
            _make_transport_component(
                f"rd-jct-{spec.road_form}",
                f"{spec.road_form.title()} Circulatory Apron",
                "tr.road.roundabout_interchange",
                "RDBT-40M-2L",
                position_m=(cf["x_m"], cf["y_m"], cf["z_m"] - total_thk * 0.5),
                size_m=(36.0, 36.0, total_thk),
                rotation_deg=(0.0, 0.0, cf["bearing_deg"]),
                station_m=cf["station_m"],
                layers_m=spec.pavement_layers_m,
            )
        )
    elif spec.road_form == "toll_weigh_plaza" and profile:
        cf = profile[len(profile) // 2]
        components.append(
            _make_transport_component(
                "rd-toll-apron",
                "Toll & Weighbridge PQC Plaza Apron",
                "tr.aviation.apron_helipad",
                "APRON-60x60-420",
                position_m=(cf["x_m"], cf["y_m"], cf["z_m"] - 0.20),
                size_m=(36.0, max(24.0, spec.carriageway_width_m + 10.0), 0.40),
                rotation_deg=(0.0, 0.0, cf["bearing_deg"]),
                station_m=cf["station_m"],
            )
        )
        components.append(
            _make_transport_component(
                "rd-toll-canopy",
                "Multi-Lane Toll Canopy & WIM Gantry",
                "tr.road.barrier_gantry_drain",
                "GANTRY-16M-PORTAL",
                position_m=(cf["x_m"], cf["y_m"], cf["z_m"] + 3.25),
                size_m=(6.0, max(22.0, spec.carriageway_width_m + 8.0), 6.5),
                rotation_deg=(0.0, 0.0, cf["bearing_deg"]),
                station_m=cf["station_m"],
                vertical_clearance_m=5.5,
            )
        )
    elif spec.road_form == "barrier_noise_wall" and profile:
        for i, fr in enumerate(profile[:-1]):
            nx, ny = fr["normal"]
            edge_off = spec.carriageway_width_m * 0.5 + 1.2
            components.append(
                _make_transport_component(
                    f"rd-acoustic-wall-{i + 1}",
                    f"Precast Acoustic Noise Barrier Panel {i + 1}",
                    "tr.bridge.expansion_barrier",
                    "BARR-NJ-TL4",
                    position_m=(fr["x_m"] + edge_off * nx, fr["y_m"] + edge_off * ny, fr["z_m"] + 1.8),
                    size_m=(spec.alignment.station_interval_m, 0.35, 3.6),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=fr["station_m"],
                )
            )
    elif spec.road_form == "signage_mast_gantry" and profile:
        gantry_st = profile[len(profile) // 2]["station_m"] if spec.include_gantries_and_barriers else None
        for i in range(0, len(profile), max(1, len(profile) // 2)):
            fr = profile[i]
            if gantry_st is not None and abs(fr["station_m"] - gantry_st) < 4.5:
                continue
            nx, ny = fr["normal"]
            mx = fr["x_m"] + (spec.carriageway_width_m * 0.5 + 1.0) * nx
            my = fr["y_m"] + (spec.carriageway_width_m * 0.5 + 1.0) * ny
            ped_top = fr["z_m"] + 0.05
            ped_bot = min(fr["ground_z_m"] - 0.35, ped_top - 0.5)
            ped_h = max(0.5, ped_top - ped_bot)
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    component_id=f"rd-mast-fdn-{i + 1}",
                    position_m=(mx, my, ped_bot + ped_h * 0.5),
                    custom_dimensions={"width_mm": 1200.0, "height_mm": 1200.0, "thickness_mm": round(ped_h * 1000.0, 1)},
                    assembly_id="road-signage-substructure",
                    assembly_role="footing",
                    name_override=f"Signal Mast Foundation Pedestal {i + 1}",
                )
            )
            components.append(
                _make_transport_component(
                    f"rd-mast-gantry-{i + 1}",
                    f"Signal Mast & Cantilever Gantry Station {i + 1}",
                    "tr.rail.ohe_mast",
                    "OHE-BFD-8.8M",
                    position_m=(mx, my, fr["z_m"] + 4.4),
                    size_m=(0.45, 0.45, 8.8),
                    rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                    station_m=fr["station_m"],
                    parent_id=f"rd-mast-fdn-{i + 1}",
                )
            )
    elif spec.road_form == "bus_truck_terminal" and profile:
        cf = profile[len(profile) // 2]
        nx, ny = cf["normal"]
        term_off = spec.carriageway_width_m * 0.5 + 18.0
        components.append(
            _make_transport_component(
                "rd-terminal-apron",
                "Bus & Freight Terminal Rigid Concrete Apron",
                "tr.aviation.apron_helipad",
                "APRON-60x60-420",
                position_m=(cf["x_m"] + term_off * nx, cf["y_m"] + term_off * ny, cf["z_m"] - 0.18),
                size_m=(52.0, 32.0, 0.36),
                rotation_deg=(0.0, 0.0, cf["bearing_deg"]),
                station_m=cf["station_m"],
            )
        )
        components.append(
            _make_transport_component(
                "rd-terminal-bay-platform",
                "Boarding Bays & Terminal Loading Platform",
                "tr.rail.station_turnout",
                "PLAT-METRO-140M",
                position_m=(cf["x_m"] + (term_off + 6.0) * nx, cf["y_m"] + (term_off + 6.0) * ny, cf["z_m"] + 0.68),
                size_m=(44.0, 8.5, 1.3),
                rotation_deg=(0.0, 0.0, cf["bearing_deg"]),
                station_m=cf["station_m"],
                parent_id="rd-terminal-apron",
            )
        )

    geom_check = calculate_highway_geometry(
        HighwayGeometryRequest(
            design_speed_kmh=spec.alignment.design_speed_kmh,
            curve_radius_m=spec.alignment.curve_radius_m,
            provided_superelevation_pct=spec.alignment.superelevation_pct,
            grade_pct=spec.alignment.grade_pct,
            lanes=spec.lanes,
        )
    )
    earthwork = calculate_earthwork_cut_fill(
        EarthworkRequest(
            formation_width_m=spec.carriageway_width_m + 2.0,
            samples=earthwork_samples,
        )
    )

    return {
        "project_type": "road",
        "system": "road",
        "spec": spec.model_dump(),
        "alignment_summary": {
            "total_length_m": round(align.total_length_m, 3),
            "longitudinal_profile": profile,
        },
        "calculations": {
            "highway_geometry": geom_check,
            "earthwork": earthwork,
        },
        "solved_physics": road_phys,
        "quantities_summary": _aggregate_quantities(components),
        "components": components,
    }


# =============================================================================
# 7.3 RAILWAYS, METRO & CABLEWAYS GENERATOR
# =============================================================================


class RailwayCorridorSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rail_form: Literal[
        "ballasted",
        "slab_track",
        "elevated_metro",
        "station_depot",
        "cableway",
        "monorail_maglev",
        "funicular_rack",
        "yard_turntable",
    ] = "ballasted"
    track_gauge_mm: float = Field(default=1435.0, gt=500.0)
    sleeper_spacing_m: float = Field(default=0.65, gt=0.3)
    ohe_mast_spacing_m: float = Field(default=45.0, gt=10.0)
    provided_cant_mm: float = Field(default=90.0, ge=0.0, le=180.0)
    axle_load_kn: float = Field(default=225.0, gt=20.0)
    alignment: ParametricAlignmentSpec = Field(
        default_factory=lambda: ParametricAlignmentSpec(
            waypoints_xy=[(0.0, 0.0), (90.0, 0.0), (180.0, 20.0)],
            curve_radius_m=600.0,
            grade_pct=1.0,
            design_speed_kmh=110.0,
            station_interval_m=22.5,
            start_elevation_m=0.5,
            ground_elevation_m=0.0,
        )
    )


def generate_railway_corridor(spec: RailwayCorridorSpec) -> dict[str, Any]:
    rail_phys = size_rail_physics(
        track_gauge_mm=spec.track_gauge_mm,
        design_speed_kmh=spec.alignment.design_speed_kmh,
        curve_radius_m=spec.alignment.curve_radius_m,
        provided_cant_mm=spec.provided_cant_mm,
        axle_load_kn=spec.axle_load_kn,
        sleeper_spacing_m=spec.sleeper_spacing_m,
    )
    eff_sleeper_spacing = float(rail_phys["recommended_sleeper_spacing_m"])
    align = ResolvedAlignment(spec.alignment)
    profile = align.longitudinal_profile(spec.alignment.station_interval_m)
    gauge_m = spec.track_gauge_mm / 1000.0
    is_slab = spec.rail_form in ("slab_track", "elevated_metro", "station_depot", "monorail_maglev", "funicular_rack")
    track_cat = "tr.rail.slab_track" if is_slab else "tr.rail.track_ballasted"
    track_var = "SLABTRK-1435-PLINTH" if is_slab else ("RAIL-BG-1676" if spec.track_gauge_mm > 1550.0 else "RAIL-SG-1435")

    components: list[dict[str, Any]] = []
    for i in range(len(profile) - 1):
        f0, f1 = profile[i], profile[i + 1]
        s0, s1 = f0["station_m"], f1["station_m"]
        sm = 0.5 * (s0 + s1)
        fm = align.sample_frame(sm)
        seg_len = max(1.0, math.hypot(f1["x_m"] - f0["x_m"], f1["y_m"] - f0["y_m"]))
        yaw = math.degrees(math.atan2(f1["y_m"] - f0["y_m"], f1["x_m"] - f0["x_m"]))
        approx_sleepers = max(1, round(seg_len / eff_sleeper_spacing))

        components.append(
            _make_transport_component(
                f"rl-track-{i + 1}",
                f"{spec.rail_form.replace('_', ' ').title()} Seg {i + 1} ({approx_sleepers} sleepers)",
                track_cat,
                track_var,
                position_m=(fm["x_m"], fm["y_m"], fm["z_m"]),
                size_m=(seg_len, gauge_m + 1.8, 0.55 if not is_slab else 0.34),
                rotation_deg=(0.0, 0.0, yaw),
                station_m=sm,
                chainage_start_m=s0,
                chainage_end_m=s1,
                track_gauge_m=gauge_m,
                curve_radius_m=spec.alignment.curve_radius_m,
                extra_metadata={"sleeper_count": approx_sleepers, "fastening": "Pandrol_GFN_60E1"},
            )
        )

        if spec.rail_form in ("elevated_metro", "monorail_maglev"):
            beam_w = 2.4 if spec.rail_form == "monorail_maglev" else 9.2
            beam_lbl = "Monorail/Maglev Guideway Beam" if spec.rail_form == "monorail_maglev" else "Metro U/Box Viaduct"
            components.append(
                _make_transport_component(
                    f"rl-viaduct-{i + 1}",
                    f"{beam_lbl} Seg {i + 1}",
                    "tr.bridge.box_girder",
                    "BOX-CONC-35M",
                    position_m=(fm["x_m"], fm["y_m"], fm["z_m"] - 1.15),
                    size_m=(seg_len, beam_w, 1.8),
                    rotation_deg=(0.0, 0.0, yaw),
                    station_m=sm,
                    chainage_start_m=s0,
                    chainage_end_m=s1,
                    vertical_clearance_m=5.5,
                )
            )

    # OHE Masts (or Cableway Towers) placed parametrically by mast spacing along alignment
    mast_step = spec.ohe_mast_spacing_m
    mast_var = "CABLEWAY-PYLON-22M" if spec.rail_form == "cableway" else "OHE-BFD-8.8M"
    mast_h = 22.0 if spec.rail_form == "cableway" else 8.8
    mast_w = 2.2 if spec.rail_form == "cableway" else 0.35
    mast_s = 0.0
    m_idx = 0
    while mast_s <= align.total_length_m + 1e-4:
        m_idx += 1
        fr = align.sample_frame(min(align.total_length_m, mast_s))
        nx, ny = fr["normal"]
        lat_off = 0.0 if spec.rail_form == "cableway" else (gauge_m * 0.5 + 2.35)
        mx = fr["x_m"] + lat_off * nx
        my = fr["y_m"] + lat_off * ny
        mast_parent: str | None = None
        if spec.rail_form != "elevated_metro":
            ped_top = fr["z_m"] + 0.05
            ped_bot = min(fr["ground_z_m"] - 0.35, ped_top - 0.5)
            ped_h = max(0.5, ped_top - ped_bot)
            fdn_w = max(1200.0, mast_w * 1400.0)
            mast_parent = f"rl-mast-fdn-{m_idx}"
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    component_id=mast_parent,
                    position_m=(mx, my, ped_bot + ped_h * 0.5),
                    custom_dimensions={"width_mm": fdn_w, "height_mm": fdn_w, "thickness_mm": round(ped_h * 1000.0, 1)},
                    assembly_id="railway-ohe-substructure",
                    assembly_role="footing",
                    name_override=f"{'Cableway Pylon' if spec.rail_form == 'cableway' else 'OHE Mast'} Foundation {m_idx}",
                )
            )
        components.append(
            _make_transport_component(
                f"rl-mast-{m_idx}",
                f"{'Cableway Pylon' if spec.rail_form == 'cableway' else '25kV OHE Mast'} {m_idx} (Ch {round(fr['station_m'], 1)}m)",
                "tr.rail.ohe_mast",
                mast_var,
                position_m=(mx, my, fr["z_m"] + mast_h * 0.5),
                size_m=(mast_w, mast_w, mast_h),
                rotation_deg=(0.0, 0.0, fr["bearing_deg"]),
                station_m=fr["station_m"],
                vertical_clearance_m=5.5,
                parent_id=mast_parent,
            )
        )
        mast_s += mast_step

    if spec.rail_form == "station_depot" and profile:
        sf = profile[len(profile) // 2]
        snx, sny = sf["normal"]
        plat_off = gauge_m * 0.5 + 7.4
        px_p = sf["x_m"] + plat_off * snx
        py_p = sf["y_m"] + plat_off * sny
        p_bot = min(sf["ground_z_m"] - 0.35, sf["z_m"] - 0.45)
        p_top = sf["z_m"] - 0.02
        p_fh = max(0.5, p_top - p_bot)
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="rl-station-platform-fdn",
                position_m=(px_p, py_p, p_bot + p_fh * 0.5),
                rotation_deg=(0.0, 0.0, sf["bearing_deg"]),
                custom_dimensions={"width_mm": 27600.0, "height_mm": 9600.0, "thickness_mm": round(p_fh * 1000.0, 1)},
                assembly_id="railway-station-substructure",
                assembly_role="footing",
                name_override="Station Island Platform Substructure Plinth",
            )
        )
        components.append(
            _make_transport_component(
                "rl-station-platform",
                "Station Island Platform & Canopy",
                "tr.rail.station_turnout",
                "PLAT-METRO-140M",
                position_m=(px_p, py_p, sf["z_m"] + 0.55),
                size_m=(28.0, 10.0, 1.1),
                rotation_deg=(0.0, 0.0, sf["bearing_deg"]),
                station_m=sf["station_m"],
                parent_id="rl-station-platform-fdn",
            )
        )
    elif spec.rail_form == "yard_turntable" and profile:
        sf = profile[len(profile) // 2]
        snx, sny = sf["normal"]
        pit_bot = min(sf["ground_z_m"] - 0.35, sf["z_m"] - 0.85)
        pit_top = sf["z_m"] - 0.02
        pit_h = max(0.75, pit_top - pit_bot)
        pit_x, pit_y = sf["x_m"] + 22.0 * snx, sf["y_m"] + 22.0 * sny
        components.append(
            _make_transport_component(
                "rl-turntable-pit",
                "Circular Locomotive Turntable Pit (24m D)",
                "tr.aviation.apron_helipad",
                "HELIPAD-24M-TLOF",
                position_m=(pit_x, pit_y, pit_bot + pit_h * 0.5),
                size_m=(24.0, 24.0, pit_h),
                station_m=sf["station_m"],
            )
        )
        components.append(
            _make_transport_component(
                "rl-turntable-bridge",
                "Rotating Steel Turntable Deck Girder",
                "tr.bridge.psc_i_girder",
                "PSC-30M-12W",
                position_m=(pit_x, pit_y, sf["z_m"] + 0.45),
                size_m=(23.0, 3.2, 0.9),
                rotation_deg=(0.0, 0.0, sf["bearing_deg"] + 30.0),
                station_m=sf["station_m"],
                parent_id="rl-turntable-pit",
            )
        )
        dock_x, dock_y = sf["x_m"] - 12.0 * snx, sf["y_m"] - 12.0 * sny
        dock_bot = min(sf["ground_z_m"] - 0.35, sf["z_m"] - 0.45)
        dock_top = sf["z_m"] - 0.02
        dock_fh = max(0.5, dock_top - dock_bot)
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="rl-yard-loading-dock-fdn",
                position_m=(dock_x, dock_y, dock_bot + dock_fh * 0.5),
                rotation_deg=(0.0, 0.0, sf["bearing_deg"]),
                custom_dimensions={"width_mm": 35600.0, "height_mm": 7600.0, "thickness_mm": round(dock_fh * 1000.0, 1)},
                assembly_id="railway-yard-substructure",
                assembly_role="footing",
                name_override="Freight Loading Dock Substructure Slab",
            )
        )
        components.append(
            _make_transport_component(
                "rl-yard-loading-dock",
                "Intermodal Freight Loading Dock & Switch Ladder",
                "tr.rail.station_turnout",
                "PLAT-METRO-140M",
                position_m=(dock_x, dock_y, sf["z_m"] + 0.55),
                size_m=(36.0, 8.0, 1.1),
                rotation_deg=(0.0, 0.0, sf["bearing_deg"]),
                station_m=sf["station_m"],
                parent_id="rl-yard-loading-dock-fdn",
            )
        )
    elif profile and spec.rail_form not in ("cableway", "elevated_metro", "monorail_maglev"):
        tf = profile[0]
        tnx, tny = tf["normal"]
        turn_off = -(gauge_m * 0.5 + 3.4)
        tx_t = tf["x_m"] + turn_off * tnx
        ty_t = tf["y_m"] + turn_off * tny
        t_bot = min(tf["ground_z_m"] - 0.35, tf["z_m"] - 0.65)
        t_top = tf["z_m"] - 0.21
        t_fh = max(0.45, t_top - t_bot)
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="rl-turnout-fdn",
                position_m=(tx_t, ty_t, t_bot + t_fh * 0.5),
                rotation_deg=(0.0, 0.0, tf["bearing_deg"]),
                custom_dimensions={"width_mm": 17600.0, "height_mm": 4000.0, "thickness_mm": round(t_fh * 1000.0, 1)},
                assembly_id="railway-turnout-substructure",
                assembly_role="footing",
                name_override="1-in-12 Turnout Ballast & Formation Plinth",
            )
        )
        components.append(
            _make_transport_component(
                "rl-turnout-1",
                "1-in-12 Turnout & Buffer Assembly",
                "tr.rail.station_turnout",
                "TURNOUT-1IN12",
                position_m=(tx_t, ty_t, tf["z_m"]),
                size_m=(18.0, 4.2, 0.38),
                rotation_deg=(0.0, 0.0, tf["bearing_deg"]),
                station_m=tf["station_m"],
                track_gauge_m=gauge_m,
                parent_id="rl-turnout-fdn",
            )
        )

    cant_check = calculate_railway_cant(
        RailwayCantRequest(
            track_gauge_mm=spec.track_gauge_mm,
            design_speed_kmh=spec.alignment.design_speed_kmh,
            curve_radius_m=spec.alignment.curve_radius_m,
            provided_cant_mm=spec.provided_cant_mm,
        )
    )

    return {
        "project_type": "railway",
        "system": "railway",
        "spec": spec.model_dump(),
        "alignment_summary": {
            "total_length_m": round(align.total_length_m, 3),
            "ohe_mast_count": m_idx,
            "longitudinal_profile": profile,
        },
        "calculations": {"railway_cant": cant_check},
        "solved_physics": rail_phys,
        "quantities_summary": _aggregate_quantities(components),
        "components": components,
    }


# =============================================================================
# 7.4 TUNNELS & UNDERGROUND WORKS GENERATOR
# =============================================================================


class TunnelSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tunnel_form: Literal[
        "tbm_bored",
        "cut_and_cover",
        "natm_rock",
        "utility_water",
        "immersed_tube",
        "rock_cavern",
        "vent_escape_shaft",
        "portal_shelter",
    ] = "tbm_bored"
    outer_diameter_m: float = Field(default=6.4, gt=1.5)
    lining_thickness_m: float = Field(default=0.32, gt=0.1)
    ring_width_m: float = Field(default=2.0, gt=0.5)
    overburden_depth_m: float = Field(default=18.0, gt=1.0)
    concrete_fck_mpa: float = Field(default=50.0, gt=20.0)
    include_shaft_and_portals: bool = True
    alignment: ParametricAlignmentSpec = Field(
        default_factory=lambda: ParametricAlignmentSpec(
            waypoints_xy=[(0.0, 0.0), (40.0, 0.0), (80.0, 8.0)],
            curve_radius_m=300.0,
            grade_pct=-1.0,
            station_interval_m=10.0,
            start_elevation_m=-18.0,
            ground_elevation_m=0.0,
        )
    )


def generate_tunnel_assembly(spec: TunnelSpec) -> dict[str, Any]:
    align = ResolvedAlignment(spec.alignment)
    total_len = align.total_length_m
    tun_phys = size_tunnel_physics(
        outer_diameter_m=spec.outer_diameter_m,
        lining_thickness_m=spec.lining_thickness_m,
        overburden_depth_m=spec.overburden_depth_m,
        tunnel_length_m=total_len,
        concrete_fck_mpa=spec.concrete_fck_mpa,
    )
    eff_lining_thk = float(tun_phys["recommended_lining_thickness_m"])

    is_cnc = spec.tunnel_form in ("cut_and_cover", "immersed_tube", "portal_shelter")
    step_len = max(spec.ring_width_m, 10.0 if is_cnc else spec.ring_width_m)
    n_rings = max(1, round(total_len / step_len))
    ring_step = total_len / n_rings

    ring_cat = (
        "tr.tunnel.cut_and_cover_box"
        if is_cnc
        else ("tr.tunnel.natm_rib_portal" if spec.tunnel_form in ("natm_rock", "rock_cavern") else "tr.tunnel.tbm_segment_ring")
    )
    ring_var = (
        ("CNC-TWIN-20M" if spec.tunnel_form == "immersed_tube" else "CNC-SINGLE-10M")
        if is_cnc
        else ("NATM-9.6M-RIB" if spec.tunnel_form in ("natm_rock", "rock_cavern") else ("WATER-TBM-4.2M" if spec.tunnel_form == "utility_water" else "TBM-6.4M-320"))
    )

    ring_box_len = max(0.5, ring_step * 0.94)
    components: list[dict[str, Any]] = []
    for i in range(n_rings):
        s0, s1 = i * ring_step, (i + 1) * ring_step
        sm = 0.5 * (s0 + s1)
        fm = align.sample_frame(sm)
        components.append(
            _make_transport_component(
                f"tun-ring-{i + 1}",
                f"{spec.tunnel_form.upper()} Ring {i + 1} (Ch {round(sm, 1)}m)",
                ring_cat,
                ring_var,
                position_m=(fm["x_m"], fm["y_m"], fm["z_m"]),
                size_m=(ring_box_len, spec.outer_diameter_m, spec.outer_diameter_m),
                rotation_deg=(0.0, -math.degrees(math.atan(fm["grade_pct"] / 100.0)), fm["bearing_deg"]),
                station_m=sm,
                chainage_start_m=s0,
                chainage_end_m=s1,
                tunnel_outer_diameter_m=spec.outer_diameter_m,
                lining_thickness_m=eff_lining_thk,
                extra_metadata={"waterproof_pvc_membrane": True, "gasket_epdm": not is_cnc},
            )
        )

    if spec.include_shaft_and_portals:
        for end_lbl, st in (("EntryPortal", 0.0), ("ExitPortal", total_len)):
            fp = align.sample_frame(st)
            components.append(
                _make_transport_component(
                    f"tun-{end_lbl.lower()}",
                    f"Tunnel {end_lbl} Headwall",
                    "tr.tunnel.cut_and_cover_box",
                    "CNC-SINGLE-10M",
                    position_m=(fp["x_m"], fp["y_m"], fp["z_m"]),
                    size_m=(6.0, spec.outer_diameter_m + 3.0, spec.outer_diameter_m + 2.5),
                    rotation_deg=(0.0, 0.0, fp["bearing_deg"]),
                    station_m=st,
                )
            )
        mf = align.sample_frame(total_len * 0.5)
        shaft_h = max(4.0, mf["ground_z_m"] - mf["z_m"])
        components.append(
            _make_transport_component(
                "tun-vent-shaft",
                f"Vertical Ventilation Shaft (Ch {round(mf['station_m'], 1)}m)",
                "tr.tunnel.natm_rib_portal",
                "VENT-SHAFT-8M",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] + shaft_h * 0.5),
                size_m=(8.0, 8.0, shaft_h),
                station_m=mf["station_m"],
                tunnel_outer_diameter_m=8.0,
                lining_thickness_m=0.5,
            )
        )

    lining_calc = calculate_tunnel_lining(
        TunnelLiningRequest(
            outer_diameter_m=spec.outer_diameter_m,
            lining_thickness_m=eff_lining_thk,
            overburden_depth_m=spec.overburden_depth_m,
            concrete_fck_mpa=spec.concrete_fck_mpa,
            tunnel_length_m=total_len,
        )
    )

    return {
        "project_type": "tunnel",
        "system": "tunnel",
        "spec": spec.model_dump(),
        "alignment_summary": {
            "total_length_m": round(total_len, 3),
            "ring_count": n_rings,
            "longitudinal_profile": align.longitudinal_profile(ring_step * 2.0),
        },
        "calculations": {"tunnel_lining": lining_calc},
        "solved_physics": tun_phys,
        "quantities_summary": _aggregate_quantities(components),
        "components": components,
    }


# =============================================================================
# 7.5 AVIATION CIVIL INFRASTRUCTURE GENERATOR
# =============================================================================


class AviationSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    facility_form: Literal[
        "runway_taxiway",
        "apron_terminal",
        "hangar_atc",
        "helipad",
        "fuel_hydrant_farm",
        "seaplane_dock",
        "dish_foundation",
    ] = "runway_taxiway"
    runway_width_m: float = Field(default=45.0, gt=10.0)
    runway_segment_m: float = Field(default=50.0, gt=10.0)
    aircraft_gear_load_kn: float = Field(default=1100.0, gt=100.0)
    subgrade_k_mpa_m: float = Field(default=45.0, gt=5.0)
    alignment: ParametricAlignmentSpec = Field(
        default_factory=lambda: ParametricAlignmentSpec(
            waypoints_xy=[(0.0, 0.0), (150.0, 0.0)],
            curve_radius_m=500.0,
            grade_pct=0.4,
            station_interval_m=50.0,
            start_elevation_m=0.0,
            ground_elevation_m=0.0,
        )
    )


def generate_aviation_facility(spec: AviationSpec) -> dict[str, Any]:
    av_phys = size_aviation_physics(
        facility_form=spec.facility_form,
        runway_width_m=spec.runway_width_m,
        aircraft_gear_load_kn=spec.aircraft_gear_load_kn,
        subgrade_k_mpa_m=spec.subgrade_k_mpa_m,
    )
    eff_pqc_thk = float(av_phys["recommended_slab_thickness_m"])
    eff_rwy_thk = round(max(0.85, eff_pqc_thk + 0.45), 3)

    align = ResolvedAlignment(spec.alignment)
    profile = align.longitudinal_profile(spec.runway_segment_m)
    components: list[dict[str, Any]] = []

    if spec.facility_form in ("runway_taxiway", "apron_terminal"):
        is_twy = False
        for i in range(len(profile) - 1):
            f0, f1 = profile[i], profile[i + 1]
            sm = 0.5 * (f0["station_m"] + f1["station_m"])
            fm = align.sample_frame(sm)
            seg_len = max(5.0, math.hypot(f1["x_m"] - f0["x_m"], f1["y_m"] - f0["y_m"]))
            yaw = math.degrees(math.atan2(f1["y_m"] - f0["y_m"], f1["x_m"] - f0["x_m"]))
            components.append(
                _make_transport_component(
                    f"av-rwy-{i + 1}",
                    f"ICAO Runway Pavement Seg {i + 1}",
                    "tr.aviation.runway_pavement",
                    "TWY-23M-TAXI" if is_twy else "RWY-45M-CODE4E",
                    position_m=(fm["x_m"], fm["y_m"], fm["z_m"] - eff_rwy_thk * 0.5),
                    size_m=(seg_len, spec.runway_width_m, eff_rwy_thk),
                    rotation_deg=(0.0, 0.0, yaw),
                    station_m=sm,
                    chainage_start_m=f0["station_m"],
                    chainage_end_m=f1["station_m"],
                    layers_m=[eff_pqc_thk, 0.25, 0.15, round(max(0.10, eff_rwy_thk - eff_pqc_thk - 0.40), 3)],
                )
            )

        # PAPI 4-box precision approach lighting array near threshold + apron stand
        tf = align.sample_frame(min(align.total_length_m, 25.0))
        nx, ny = tf["normal"]
        px = tf["x_m"] + (spec.runway_width_m * 0.5 + 10.0) * nx
        py = tf["y_m"] + (spec.runway_width_m * 0.5 + 10.0) * ny
        papi_top = tf["z_m"] + 0.02
        papi_bot = min(tf["ground_z_m"] - 0.30, papi_top - 0.5)
        papi_h = max(0.5, papi_top - papi_bot)
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="av-papi-fdn-1",
                position_m=(px, py, papi_bot + papi_h * 0.5),
                custom_dimensions={"width_mm": 1200.0, "height_mm": 6400.0, "thickness_mm": round(papi_h * 1000.0, 1)},
                assembly_id="aviation-navaid-substructure",
                assembly_role="footing",
                name_override="PAPI Mounting Plinth Foundation",
            )
        )
        components.append(
            _make_transport_component(
                "av-papi-1",
                "PAPI Precision Approach 4-Box Light Array",
                "tr.aviation.papi_radome_aerobridge",
                "PAPI-4BOX-ARRAY",
                position_m=(px, py, tf["z_m"] + 0.45),
                size_m=(0.7, 6.0, 0.9),
                rotation_deg=(0.0, 0.0, tf["bearing_deg"]),
                station_m=tf["station_m"],
                parent_id="av-papi-fdn-1",
            )
        )
        if spec.facility_form == "apron_terminal":
            mf = align.sample_frame(align.total_length_m * 0.5)
            ap_x = mf["x_m"] - 65.0 * nx
            ap_y = mf["y_m"] - 65.0 * ny
            components.append(
                _make_transport_component(
                    "av-apron-1",
                    "Widebody Aircraft Apron & Fuel Pit",
                    "tr.aviation.apron_helipad",
                    "APRON-60x60-420",
                    position_m=(ap_x, ap_y, mf["z_m"] - eff_pqc_thk * 0.5),
                    size_m=(60.0, 60.0, max(0.42, eff_pqc_thk)),
                    station_m=mf["station_m"],
                )
            )
            ab_x = mf["x_m"] - 82.0 * nx
            ab_y = mf["y_m"] - 82.0 * ny
            components.append(
                _make_transport_component(
                    "av-aerobridge-col-1",
                    "Aerobridge Rotunda Drive Support Column",
                    "tr.bridge.pier_hammerhead",
                    "PIER-CIRC-1800",
                    position_m=(ab_x, ab_y, mf["z_m"] + 1.65),
                    size_m=(1.4, 1.4, 3.4),
                    station_m=mf["station_m"],
                    parent_id="av-apron-1",
                )
            )
            components.append(
                _make_transport_component(
                    "av-aerobridge-1",
                    "Passenger Boarding Bridge (Aerobridge)",
                    "tr.aviation.papi_radome_aerobridge",
                    "AEROBRIDGE-28M",
                    position_m=(ab_x, ab_y, mf["z_m"] + 4.5),
                    size_m=(28.0, 2.6, 2.8),
                    rotation_deg=(0.0, 0.0, mf["bearing_deg"] + 90.0),
                    station_m=mf["station_m"],
                    parent_id="av-aerobridge-col-1",
                )
            )
    elif spec.facility_form == "hangar_atc":
        mf = align.sample_frame(align.total_length_m * 0.5)
        rad_top = mf["z_m"] + 0.05
        rad_bot = min(mf["ground_z_m"] - 0.60, rad_top - 0.8)
        rad_h = max(0.8, rad_top - rad_bot)
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="av-radome-fdn-1",
                position_m=(mf["x_m"], mf["y_m"], rad_bot + rad_h * 0.5),
                custom_dimensions={"width_mm": 12000.0, "height_mm": 12000.0, "thickness_mm": round(rad_h * 1000.0, 1)},
                assembly_id="aviation-atc-substructure",
                assembly_role="footing",
                name_override="ATC Radome Pedestal Pad Foundation",
            )
        )
        components.append(
            _make_transport_component(
                "av-radome-1",
                "ATC Geodesic Radome & Control Pedestal",
                "tr.aviation.papi_radome_aerobridge",
                "RADOME-ATC-11M",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] + 9.0),
                size_m=(11.0, 11.0, 18.0),
                station_m=mf["station_m"],
                parent_id="av-radome-fdn-1",
            )
        )
        components.append(
            _make_transport_component(
                "av-apron-hangar",
                "Hangar Floor Track Apron Slab",
                "tr.aviation.apron_helipad",
                "APRON-60x60-420",
                position_m=(mf["x_m"] + 45.0, mf["y_m"], mf["z_m"] - 0.21),
                size_m=(60.0, 50.0, 0.42),
                station_m=mf["station_m"],
            )
        )
    elif spec.facility_form == "fuel_hydrant_farm":
        mf = align.sample_frame(align.total_length_m * 0.5)
        components.append(
            _make_transport_component(
                "av-fuel-bund-apron",
                "Aviation Fuel Farm Secondary Containment Slab",
                "tr.aviation.apron_helipad",
                "APRON-60x60-420",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] - 0.20),
                size_m=(48.0, 36.0, 0.40),
                station_m=mf["station_m"],
            )
        )
        for ti in range(3):
            components.append(
                _make_transport_component(
                    f"av-fuel-tank-{ti + 1}",
                    f"Jet-A1 Horizontal Hydrant Storage Tank {ti + 1}",
                    "tr.tunnel.tbm_segment_ring",
                    "WATER-TBM-4.2M",
                    position_m=(mf["x_m"] - 10.0 + ti * 10.0, mf["y_m"], mf["z_m"] + 2.4),
                    size_m=(14.0, 4.2, 4.2),
                    rotation_deg=(0.0, 0.0, mf["bearing_deg"]),
                    station_m=mf["station_m"],
                    tunnel_outer_diameter_m=4.2,
                    lining_thickness_m=0.025,
                )
            )
    elif spec.facility_form == "seaplane_dock":
        mf = align.sample_frame(align.total_length_m * 0.5)
        components.append(
            _make_transport_component(
                "av-seaplane-pontoon",
                "Floating Concrete Seaplane Pier & Dock",
                "tr.aviation.apron_helipad",
                "HELIPAD-24M-TLOF",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] + 0.5),
                size_m=(36.0, 14.0, 1.4),
                rotation_deg=(0.0, 0.0, mf["bearing_deg"]),
                station_m=mf["station_m"],
            )
        )
        components.append(
            _make_transport_component(
                "av-seaplane-gangway",
                "Seaplane Boarding Gangway & Slipway Apron",
                "tr.aviation.papi_radome_aerobridge",
                "AEROBRIDGE-28M",
                position_m=(mf["x_m"] - 30.2, mf["y_m"], mf["z_m"] + 2.0),
                size_m=(24.0, 3.2, 2.4),
                rotation_deg=(0.0, -5.0, mf["bearing_deg"]),
                station_m=mf["station_m"],
                parent_id="av-seaplane-pontoon",
            )
        )
    elif spec.facility_form == "dish_foundation":
        mf = align.sample_frame(align.total_length_m * 0.5)
        components.append(
            _make_transport_component(
                "av-dish-ring-footing",
                "Deep-Space Antenna Octagonal Ring Foundation",
                "tr.tunnel.natm_rib_portal",
                "VENT-SHAFT-8M",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] - 2.0),
                size_m=(14.0, 14.0, 4.0),
                station_m=mf["station_m"],
                tunnel_outer_diameter_m=14.0,
                lining_thickness_m=2.2,
            )
        )
        components.append(
            _make_transport_component(
                "av-dish-pedestal",
                "Precision Azimuth Pedestal & Antenna Dish Support",
                "tr.aviation.papi_radome_aerobridge",
                "RADOME-ATC-11M",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] + 7.5),
                size_m=(9.0, 9.0, 15.0),
                station_m=mf["station_m"],
            )
        )
    else:  # helipad
        mf = align.sample_frame(align.total_length_m * 0.5)
        components.append(
            _make_transport_component(
                "av-helipad-1",
                "FATO/TLOF Reinforced Concrete Helipad",
                "tr.aviation.apron_helipad",
                "HELIPAD-24M-TLOF",
                position_m=(mf["x_m"], mf["y_m"], mf["z_m"] - 0.175),
                size_m=(24.0, 24.0, 0.35),
                station_m=mf["station_m"],
                vertical_clearance_m=3.0,
            )
        )

    return {
        "project_type": "aviation",
        "system": "aviation",
        "spec": spec.model_dump(),
        "alignment_summary": {
            "total_length_m": round(align.total_length_m, 3),
            "longitudinal_profile": profile,
        },
        "solved_physics": av_phys,
        "quantities_summary": _aggregate_quantities(components),
        "components": components,
    }


# =============================================================================
# PARAMETRIC ALIGNMENT REGENERATION ENGINE
# =============================================================================


def update_transport_alignment(
    document: dict[str, Any],
    alignment_patch: dict[str, Any],
) -> dict[str, Any]:
    """Update an alignment parameter on any Plan 07 generated transport project
    and deterministically regenerate all station-dependent components, profiles,
    clearances, and earthwork/material quantities while preserving manual overrides.
    """
    system = str(document.get("system") or document.get("project_type") or "").lower()
    raw_spec = deepcopy(document.get("spec") or {})
    align_dict = dict(raw_spec.get("alignment") or {})
    align_dict.update(alignment_patch)
    raw_spec["alignment"] = align_dict

    if system == "bridge":
        updated = generate_bridge_assembly(BridgeSpec.model_validate(raw_spec))
    elif system == "road":
        updated = generate_road_corridor(RoadCorridorSpec.model_validate(raw_spec))
    elif system == "railway":
        updated = generate_railway_corridor(RailwayCorridorSpec.model_validate(raw_spec))
    elif system == "tunnel":
        updated = generate_tunnel_assembly(TunnelSpec.model_validate(raw_spec))
    elif system == "aviation":
        updated = generate_aviation_facility(AviationSpec.model_validate(raw_spec))
    else:
        raise ValueError(f"Unsupported transport system for alignment update: {system}")

    # Preserve manually approved component overrides by component_id and bump revision
    prev_by_id = {str(c.get("id")): c for c in (document.get("components") or []) if isinstance(c, dict)}
    for idx, comp in enumerate(updated["components"]):
        prev = prev_by_id.get(str(comp.get("id")))
        if prev and (prev.get("universal") or {}).get("engineering", {}).get("override_approved"):
            merged = deepcopy(prev)
            merged.setdefault("universal", {}).setdefault("engineering", {})["conflict_reason"] = (
                "Alignment changed; approved override preserved for engineering review"
            )
            updated["components"][idx] = merged
        else:
            rev_num = 1
            if prev:
                old_rev = (prev.get("universal") or {}).get("identity", {}).get("revision") or 1
                try:
                    rev_num = int(old_rev) + 1
                except (TypeError, ValueError):
                    rev_num = 2
            if isinstance(comp.get("universal"), dict):
                comp["universal"].setdefault("identity", {})["revision"] = rev_num

    updated["quantities_summary"] = _aggregate_quantities(updated["components"])
    return updated
