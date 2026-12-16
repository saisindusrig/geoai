"""Hydraulic, Marine, Industrial & Energy Infrastructure Generators (Plan 08 §8.1-8.5)."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
)
from app.services.design.special_infra_calculations import (
    BreakwaterArmorRequest,
    GravityDamStabilityRequest,
    HydraulicFlowRequest,
    TankSiloHoopRequest,
    TowerWindRequest,
    calculate_breakwater_armor,
    calculate_gravity_dam_stability,
    calculate_hydraulic_flow,
    calculate_tank_silo_hoop,
    calculate_tower_wind_overturning,
)
from app.services.design.special_infra_catalog import get_special_infra_catalog_entry
from app.services.design.standard_physics_sizer import (
    size_breakwater_marine_physics,
    size_dam_physics,
    size_industrial_physics,
    size_tower_mast_physics,
    size_water_tank_physics,
)


def _make_special_comp(
    comp_id: str,
    name: str,
    catalog_id: str,
    variant_id: str,
    *,
    position_m: tuple[float, float, float],
    size_m: tuple[float, float, float],
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    crest_width_m: float | None = None,
    crest_elevation_m: float | None = None,
    water_level_m: float | None = None,
    hydraulic_head_m: float | None = None,
    tank_diameter_m: float | None = None,
    shell_thickness_m: float | None = None,
    tower_height_m: float | None = None,
    top_diameter_m: float | None = None,
    base_diameter_m: float | None = None,
    interface_tag: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
    parent_id: str | None = None,
) -> dict[str, Any]:
    entry = get_special_infra_catalog_entry(catalog_id, variant_id)
    if entry is None:
        raise ValueError(f"Unknown special_infra catalog item: {catalog_id}::{variant_id}")
    var = entry["selected_variant"]
    univ_tpl = deepcopy(var["universal_template"])

    geom = univ_tpl["geometry"]
    geom["length_mm"] = round(max(10.0, size_m[0] * 1000.0), 2)
    geom["width_mm"] = round(max(10.0, size_m[1] * 1000.0), 2)
    # Width is the instance envelope. Keep the catalog's wall or flange thickness.
    if not geom.get("thickness_mm"):
        geom["thickness_mm"] = round(max(10.0, size_m[1] * 1000.0), 2)
    geom["height_mm"] = round(max(10.0, size_m[2] * 1000.0), 2)
    if crest_width_m is not None:
        geom["crest_width_m"] = crest_width_m
    if crest_elevation_m is not None:
        geom["crest_elevation_m"] = crest_elevation_m
    if water_level_m is not None:
        geom["water_level_m"] = water_level_m
    if hydraulic_head_m is not None:
        geom["hydraulic_head_m"] = hydraulic_head_m
    if tank_diameter_m is not None:
        geom["tank_diameter_m"] = tank_diameter_m
    if shell_thickness_m is not None:
        geom["shell_thickness_m"] = shell_thickness_m
    if tower_height_m is not None:
        geom["tower_height_m"] = tower_height_m
    if top_diameter_m is not None:
        geom["top_diameter_m"] = top_diameter_m
    if base_diameter_m is not None:
        geom["base_diameter_m"] = base_diameter_m

    univ_tpl["identity"]["component_id"] = comp_id
    univ_tpl["placement"]["position_m"] = [round(v, 3) for v in position_m]
    univ_tpl["placement"]["rotation_deg"] = [round(v, 2) for v in rotation_deg]
    univ_tpl["construction"]["parent_id"] = parent_id
    if interface_tag:
        univ_tpl["connections"]["compatible_interfaces"] = list(
            dict.fromkeys([*univ_tpl["connections"].get("compatible_interfaces", []), interface_tag])
        )

    validated = UniversalComponentProperties.model_validate(univ_tpl)
    length_m, area_m2, vol_m3, mass_kg = compute_hardware_volume_and_mass(
        validated.geometry,
        validated.material.density_kg_m3,
        count=validated.quantities.count,
    )
    univ_dict = validated.model_dump()
    univ_dict["quantities"].update(
        {"length_m": length_m, "area_m2": area_m2, "volume_m3": vol_m3, "mass_kg": mass_kg}
    )

    meta: dict[str, Any] = {
        "catalog_id": catalog_id,
        "variant_id": var["variant_id"],
        "family": entry["family"],
        "profile": entry["profile"],
        "interface_tag": interface_tag,
    }
    if extra_metadata:
        meta.update(extra_metadata)

    from app.services.design.catalog_identity import ensure_component_identity

    return ensure_component_identity(
        {
            "id": comp_id,
            "name": name,
            "category": entry["category"],
            "structural_tier": entry["structural_tier"],
            "layer_group": entry["layer_group"],
            "material_family": var["material_family"],
            "material": {
                "name": entry["material"].get("finish") or var["label"],
                "color": entry["appearance"]["color"],
                "roughness": entry["appearance"]["roughness"],
                "metalness": entry["appearance"]["metalness"],
            },
            "transform": {
                "position": [round(v, 3) for v in position_m],
                "rotation_deg": [round(v, 2) for v in rotation_deg],
                "scale": [1.0, 1.0, 1.0],
            },
            "geometry": {"kind": "box", "size": [round(max(0.05, v), 3) for v in size_m]},
            "visible": True,
            "locked": False,
            "parent_id": parent_id,
            "metadata": meta,
            "universal": univ_dict,
        },
        in_place=True,
    )


def _rollup_quantities(components: list[dict[str, Any]]) -> dict[str, Any]:
    total_vol = 0.0
    total_mass = 0.0
    by_cat: dict[str, dict[str, float]] = {}
    for c in components:
        q = (c.get("universal") or {}).get("quantities") or {}
        cat = str(c.get("category") or "other")
        b = by_cat.setdefault(cat, {"count": 0, "volume_m3": 0.0, "mass_tons": 0.0})
        b["count"] += int(q.get("count") or 1)
        b["volume_m3"] = round(b["volume_m3"] + float(q.get("volume_m3") or 0.0), 3)
        b["mass_tons"] = round(b["mass_tons"] + float(q.get("mass_kg") or 0.0) / 1000.0, 3)
        total_vol += float(q.get("volume_m3") or 0.0)
        total_mass += float(q.get("mass_kg") or 0.0)
    return {
        "component_count": len(components),
        "total_volume_m3": round(total_vol, 3),
        "total_mass_tons": round(total_mass / 1000.0, 3),
        "by_category": by_cat,
    }


# =============================================================================
# 8.1 DAMS & HYDRAULIC WORKS
# =============================================================================


class DamHydraulicSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    form: Literal[
        "gravity_dam",
        "arch_dam",
        "embankment_dam",
        "canal_lock",
        "buttress_dam",
        "inflatable_weir",
        "impoundment_basin",
        "tailrace_fishway",
    ] = "gravity_dam"
    dam_height_m: float = Field(default=30.0, gt=5.0)
    water_depth_m: float = Field(default=27.0, gt=2.0)
    crest_width_m: float = Field(default=5.0, gt=1.0)
    base_width_m: float = Field(default=22.0, gt=4.0)
    monolith_count: int = Field(default=4, ge=1, le=20)
    monolith_length_m: float = Field(default=15.0, gt=4.0)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


def generate_dam_hydraulic_project(spec: DamHydraulicSpec) -> dict[str, Any]:
    ox, oy, oz = spec.origin_m
    dam_phys = size_dam_physics(
        dam_height_m=spec.dam_height_m,
        water_depth_m=spec.water_depth_m,
        crest_width_m=spec.crest_width_m,
        base_width_m=spec.base_width_m,
    )
    solved_base_w = max(spec.base_width_m, float(dam_phys["recommended_base_width_m"]))
    components: list[dict[str, Any]] = []

    if spec.form == "canal_lock":
        components.append(
            _make_special_comp(
                "hyd-canal-in",
                "Headwater Power Canal",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox - 20.0, oy, oz + 2.2),
                size_m=(25.0, 12.0, 4.5),
                interface_tag="lock_chamber_inlet",
            )
        )
        components.append(
            _make_special_comp(
                "hyd-lock-1",
                "Navigation Lock Chamber & Miter Gates",
                "si.hyd.canal_lock",
                "LOCK-18M-CHAMBER",
                position_m=(ox + 15.0, oy, oz + 7.0),
                size_m=(45.0, 20.0, 14.0),
                interface_tag="lock_chamber_inlet",
            )
        )
    elif spec.form == "inflatable_weir":
        components.append(
            _make_special_comp(
                "hyd-weir-sill",
                "Reinforced Concrete Weir Sill & Apron",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox, oy, oz + 1.2),
                size_m=(18.0, 36.0, 2.4),
                interface_tag="spillway_stilling_chute",
            )
        )
        for bi in range(2):
            components.append(
                _make_special_comp(
                    f"hyd-rubber-bladder-{bi + 1}",
                    f"Pneumatic Inflatable Rubber Dam Bladder Bay {bi + 1}",
                    "si.hyd.penstock_surge",
                    "PEN-3.2M-32MM",
                    position_m=(ox, oy - 8.5 + bi * 17.0, oz + 4.0),
                    size_m=(16.0, 3.2, 3.2),
                    rotation_deg=(0.0, 0.0, 90.0),
                    interface_tag="spillway_stilling_chute",
                )
            )
    elif spec.form == "tailrace_fishway":
        components.append(
            _make_special_comp(
                "hyd-tailrace-ch",
                "Lined Hydro Tailrace Discharge Channel",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox - 10.0, oy, oz + 2.5),
                size_m=(40.0, 14.0, 5.0),
                interface_tag="spillway_stilling_chute",
            )
        )
        for step_i in range(3):
            components.append(
                _make_special_comp(
                    f"hyd-fishway-step-{step_i + 1}",
                    f"Vertical-Slot Fish Ladder Pool Step {step_i + 1}",
                    "si.hyd.spillway_gate",
                    "STILL-BASIN-III",
                    position_m=(ox - 6.0 + step_i * 12.0, oy + 12.0, oz + 1.2 + step_i * 1.4),
                    size_m=(12.0, 4.5, 2.8),
                    interface_tag="spillway_stilling_chute",
                )
            )
    elif spec.form == "impoundment_basin":
        components.append(
            _make_special_comp(
                "hyd-impoundment-liner",
                "Reservoir Impoundment Basin & Subsurface Cutoff",
                "si.wat.pumping_landfill",
                "LANDFILL-60x40-HDPE",
                position_m=(ox, oy, oz - 1.5),
                size_m=(70.0, 50.0, 3.0),
                interface_tag="grout_curtain_joint",
            )
        )
        components.append(
            _make_special_comp(
                "hyd-impoundment-emb",
                "Zoned Ring-Dike Containment Embankment",
                "si.hyd.gravity_dam_monolith",
                "DAM-EMB-25H",
                position_m=(ox + 34.0, oy, oz + 7.5),
                size_m=(48.0, 28.0, 15.0),
                rotation_deg=(0.0, 0.0, 90.0),
                crest_width_m=spec.crest_width_m,
                crest_elevation_m=15.0,
                water_level_m=12.5,
                interface_tag="grout_curtain_joint",
            )
        )
    else:  # gravity_dam / arch_dam / embankment_dam / buttress_dam
        is_emb = spec.form == "embankment_dam"
        dam_var = "DAM-EMB-25H" if is_emb else "DAM-GRAV-30H"
        eff_base = 80.0 if is_emb else solved_base_w
        for idx in range(spec.monolith_count):
            cy = oy + (idx - (spec.monolith_count - 1) * 0.5) * spec.monolith_length_m
            components.append(
                _make_special_comp(
                    f"hyd-dam-mono-{idx + 1}",
                    f"{spec.form.replace('_', ' ').title()} {'Buttress Pier' if spec.form == 'buttress_dam' else 'Monolith'} M{idx + 1}",
                    "si.hyd.gravity_dam_monolith",
                    dam_var,
                    position_m=(ox, cy, oz + spec.dam_height_m * 0.5),
                    size_m=(spec.monolith_length_m * (0.45 if spec.form == "buttress_dam" else 1.0), eff_base, spec.dam_height_m),
                    rotation_deg=(0.0, 0.0, 90.0),
                    crest_width_m=spec.crest_width_m,
                    crest_elevation_m=spec.dam_height_m,
                    water_level_m=spec.water_depth_m,
                    interface_tag="grout_curtain_joint",
                )
            )
            if spec.form == "buttress_dam":
                components.append(
                    _make_special_comp(
                        f"hyd-buttress-face-{idx + 1}",
                        f"Inclined Upstream Face Slab B{idx + 1}",
                        "si.hyd.canal_lock",
                        "CANAL-12M-LINED",
                        position_m=(ox - eff_base * 0.25, cy, oz + spec.dam_height_m * 0.40),
                        size_m=(spec.monolith_length_m, eff_base * 0.85, 1.4),
                        rotation_deg=(35.0, 0.0, 90.0),
                        interface_tag="grout_curtain_joint",
                    )
                )
        if spec.form == "buttress_dam":
            from app.services.design.geotech_catalog import build_geotech_component

            apron_y = oy + 7.0
            apron_w = max(eff_base + 14.0, 36.0)
            apron_l = max(spec.monolith_count * spec.monolith_length_m + 34.0, 72.0)
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    variant_id="PAD-FLAT-2x2",
                    component_id="hyd-dam-apron",
                    position_m=(ox + 4.0, apron_y, oz - 0.50),
                    custom_dimensions={
                        "width_mm": apron_w * 1000.0,
                        "height_mm": apron_l * 1000.0,
                        "thickness_mm": 900.0,
                        "top_width_mm": apron_w * 1000.0,
                        "top_height_mm": apron_l * 1000.0,
                    },
                    assembly_id="hyd-buttress-substructure",
                    assembly_role="foundation",
                    name_override="Buttress Dam Cutoff & Apron Foundation Mat",
                )
            )
        # Ogee Spillway Bay + Stilling Basin + Intake Tower + Penstock (clear of buttress/gravity monoliths)
        butt_span_y = spec.monolith_count * spec.monolith_length_m
        aux_y = oy + (butt_span_y * 0.5 + 14.0 if spec.form == "buttress_dam" else 0.0)
        pen_y = aux_y + 12.0 if spec.form != "buttress_dam" else aux_y + 16.0
        spill_x = ox + (0.0 if spec.form == "buttress_dam" else eff_base * 0.35)
        intake_x = ox - eff_base * 0.45 - 6.0
        components.append(
            _make_special_comp(
                "hyd-spillway-1",
                "Ogee Spillway & Radial Tainter Gate",
                "si.hyd.spillway_gate",
                "OGEE-12M-TAINTER",
                position_m=(spill_x, aux_y, oz + spec.dam_height_m * 0.42),
                size_m=(12.0, 20.0, spec.dam_height_m * 0.8),
                rotation_deg=(0.0, 0.0, 90.0),
                interface_tag="spillway_stilling_chute",
            )
        )
        components.append(
            _make_special_comp(
                "hyd-stilling-1",
                "USBR Type III Stilling Basin",
                "si.hyd.spillway_gate",
                "STILL-BASIN-III",
                position_m=(spill_x + 18.0, aux_y, oz + 1.5),
                size_m=(16.0, 24.0, 3.0),
                interface_tag="spillway_stilling_chute",
            )
        )
        components.append(
            _make_special_comp(
                "hyd-intake-1",
                "Submerged Intake Tower & Trash Racks",
                "si.hyd.penstock_surge",
                "INTAKE-TOWER-28M",
                position_m=(intake_x, pen_y, oz + spec.dam_height_m * 0.48 - 0.5),
                size_m=(6.0, 6.0, spec.dam_height_m * 0.96),
                tank_diameter_m=6.0,
                tower_height_m=spec.dam_height_m * 0.96,
                interface_tag="penstock_flange",
                extra_metadata={"grounded_support": True},
            )
        )
        components.append(
            _make_special_comp(
                "hyd-penstock-1",
                "High-Head Steel Penstock Main (3.2m OD)",
                "si.hyd.penstock_surge",
                "PEN-3.2M-32MM",
                position_m=(0.5 * (intake_x + ox + eff_base * 0.35), pen_y, oz + 3.0),
                size_m=(max(28.0, eff_base * 0.8 + 10.0), 3.2, 3.2),
                shell_thickness_m=0.032,
                interface_tag="penstock_flange",
                parent_id="hyd-intake-1",
            )
        )

    stab_base_w = solved_base_w if spec.form != "embankment_dam" else spec.base_width_m
    stab = calculate_gravity_dam_stability(
        GravityDamStabilityRequest(
            dam_height_m=spec.dam_height_m,
            water_depth_m=spec.water_depth_m,
            crest_width_m=spec.crest_width_m,
            base_width_m=stab_base_w,
        )
    )
    flow = calculate_hydraulic_flow(HydraulicFlowRequest())

    return {
        "project_type": "dams_hydraulic",
        "system": "dams_hydraulic",
        "spec": spec.model_dump(),
        "calculations": {"dam_stability": stab, "hydraulic_flow": flow},
        "solved_physics": dam_phys,
        "quantities_summary": _rollup_quantities(components),
        "components": components,
    }


# =============================================================================
# 8.2 WATER, WASTEWATER & ENVIRONMENTAL INFRASTRUCTURE
# =============================================================================


class WaterTreatmentSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    form: Literal[
        "water_treatment_plant",
        "overhead_esr",
        "wastewater_stp",
        "landfill_cell",
        "intake_pump_station",
        "well_shaft_baoli",
        "stormwater_basin_suds",
        "mrf_slurry_cutoff",
    ] = "water_treatment_plant"
    tank_diameter_m: float = Field(default=12.4, gt=3.0)
    liquid_depth_m: float = Field(default=5.8, gt=1.0)
    allowable_hoop_mpa: float = Field(default=1.5, gt=0.5)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


def generate_water_treatment_project(spec: WaterTreatmentSpec) -> dict[str, Any]:
    ox, oy, oz = spec.origin_m
    water_phys = size_water_tank_physics(
        tank_diameter_m=spec.tank_diameter_m,
        liquid_depth_m=spec.liquid_depth_m,
        allowable_hoop_mpa=spec.allowable_hoop_mpa,
    )
    eff_shell_thk = float(water_phys["recommended_wall_thickness_m"])
    components: list[dict[str, Any]] = []

    if spec.form == "landfill_cell":
        components.append(
            _make_special_comp(
                "env-landfill-cell",
                "Sanitary Landfill HDPE + Clay Liner Cell (60x40m)",
                "si.wat.pumping_landfill",
                "LANDFILL-60x40-HDPE",
                position_m=(ox, oy, oz - 0.6),
                size_m=(60.0, 40.0, 1.2),
                interface_tag="leachate_riser_header",
            )
        )
    elif spec.form == "overhead_esr":
        components.append(
            _make_special_comp(
                "wat-esr-1",
                "1000 KL Intze Overhead Water Tower (ESR)",
                "si.wat.overhead_esr",
                "ESR-1000KL-18M",
                position_m=(ox, oy, oz + 12.5),
                size_m=(spec.tank_diameter_m, spec.tank_diameter_m, 25.0),
                tank_diameter_m=spec.tank_diameter_m,
                shell_thickness_m=eff_shell_thk,
                tower_height_m=25.0,
                interface_tag="pump_riser_flange",
            )
        )
    elif spec.form == "intake_pump_station":
        components.append(
            _make_special_comp(
                "wat-intake-caisson",
                "Submerged River/Lake Intake Caisson & Trash Screen",
                "si.wat.clarifier_digester",
                "CLAR-24M-SCRAPER",
                position_m=(ox - 16.0, oy, oz + 3.0),
                size_m=(12.0, 12.0, 10.0),
                tank_diameter_m=12.0,
                shell_thickness_m=0.35,
                tower_height_m=10.0,
                interface_tag="process_pipe_flange",
            )
        )
        from app.services.design.geotech_catalog import build_geotech_component

        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="wat-pump-sump-fdn",
                position_m=(ox + 12.0, oy, oz - 0.35),
                custom_dimensions={"width_mm": 21000.0, "height_mm": 15000.0, "thickness_mm": 900.0},
                assembly_id="wat-pumping-substructure",
                assembly_role="foundation",
                name_override="Wet-Well Pump Station Raft Foundation",
            )
        )
        components.append(
            _make_special_comp(
                "wat-pump-sump",
                "Wet-Well Pump Station & Header Manifold",
                "si.wat.pumping_landfill",
                "AERATION-BASIN-30x15",
                position_m=(ox + 12.0, oy, oz + 2.5),
                size_m=(20.0, 14.0, 5.0),
                interface_tag="pump_riser_flange",
                parent_id="wat-pump-sump-fdn",
            )
        )
    elif spec.form == "well_shaft_baoli":
        components.append(
            _make_special_comp(
                "wat-shaft-caisson",
                "Vertical Drop / Extraction Well Steining Caisson",
                "si.wat.clarifier_digester",
                "DIGEST-EGG-16M",
                position_m=(ox, oy, oz - 6.0),
                size_m=(spec.tank_diameter_m, spec.tank_diameter_m, 14.0),
                tank_diameter_m=spec.tank_diameter_m,
                shell_thickness_m=0.32,
                tower_height_m=14.0,
                interface_tag="process_pipe_flange",
            )
        )
        components.append(
            _make_special_comp(
                "wat-baoli-terrace",
                "Stepped Recharge Terrace & Collection Apron",
                "si.wat.pumping_landfill",
                "AERATION-BASIN-30x15",
                position_m=(ox + 14.0, oy, oz + 0.8),
                size_m=(18.0, 12.0, 2.2),
                interface_tag="process_pipe_flange",
            )
        )
    elif spec.form == "stormwater_basin_suds":
        components.append(
            _make_special_comp(
                "wat-detention-basin",
                "Stormwater Detention / Retention Basin & Bioswale",
                "si.wat.pumping_landfill",
                "LANDFILL-60x40-HDPE",
                position_m=(ox, oy, oz - 0.8),
                size_m=(48.0, 30.0, 1.8),
                interface_tag="leachate_riser_header",
            )
        )
        components.append(
            _make_special_comp(
                "wat-catch-inlet",
                "Curb Inlet Catch Basin & Settling Forebay",
                "si.hyd.spillway_gate",
                "STILL-BASIN-III",
                position_m=(ox - 28.2, oy, oz + 0.8),
                size_m=(8.0, 10.0, 2.4),
                interface_tag="spillway_stilling_chute",
            )
        )
    elif spec.form == "mrf_slurry_cutoff":
        from app.services.design.geotech_catalog import build_geotech_component

        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                component_id="wat-mrf-fdn",
                position_m=(ox, oy, oz - 1.1),
                custom_dimensions={
                    "width_mm": 54000.0,
                    "height_mm": 38000.0,
                    "thickness_mm": 800.0,
                    "top_width_mm": 54000.0,
                    "top_height_mm": 38000.0,
                },
                assembly_id="wat-mrf-substructure",
                assembly_role="foundation",
                name_override="MRF Sub-Grade Lean Concrete & Gravel Mat",
            )
        )
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="wat-digester-fdn",
                position_m=(ox + 36.0, oy - 8.0, oz - 0.47),
                custom_dimensions={"width_mm": 15000.0, "height_mm": 15000.0, "thickness_mm": 900.0},
                assembly_id="wat-digester-substructure",
                assembly_role="foundation",
                name_override="Biomethanation Digester Raft Pad",
            )
        )
        components.append(
            _make_special_comp(
                "wat-mrf-floor",
                "Waste Transfer / MRF Bunded Tipping Slab",
                "si.wat.pumping_landfill",
                "LANDFILL-60x40-HDPE",
                position_m=(ox, oy, oz - 0.30),
                size_m=(52.0, 36.0, 0.78),
                interface_tag="leachate_riser_header",
                parent_id="wat-mrf-fdn",
            )
        )
        components.append(
            _make_special_comp(
                "wat-slurry-cutoff",
                "Low-Permeability Soil-Bentonite Slurry Cutoff Wall",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox, oy + 22.0, oz - 5.0),
                size_m=(52.0, 1.2, 10.0),
                interface_tag="grout_curtain_joint",
            )
        )
        components.append(
            _make_special_comp(
                "wat-biomethanation-digester",
                "Enclosed Biomethanation Digester Reactor",
                "si.wat.clarifier_digester",
                "DIGEST-EGG-16M",
                position_m=(ox + 36.0, oy - 8.0, oz + 7.5),
                size_m=(14.0, 14.0, 15.0),
                tank_diameter_m=14.0,
                shell_thickness_m=0.35,
                tower_height_m=15.0,
                interface_tag="process_pipe_flange",
                parent_id="wat-digester-fdn",
            )
        )
    else:
        components.append(
            _make_special_comp(
                "wat-clarifier-1",
                "24m Circular Clarifier & Scraper Bridge",
                "si.wat.clarifier_digester",
                "CLAR-24M-SCRAPER",
                position_m=(ox - 18.0, oy, oz + 2.4),
                size_m=(24.0, 24.0, 4.8),
                tank_diameter_m=24.0,
                shell_thickness_m=0.30,
                tower_height_m=4.8,
                interface_tag="process_pipe_flange",
            )
        )
        components.append(
            _make_special_comp(
                "wat-aeration-1",
                "Diffused Aeration & Filter Basin (30x15m)",
                "si.wat.pumping_landfill",
                "AERATION-BASIN-30x15",
                position_m=(ox + 16.0, oy, oz + 2.75),
                size_m=(30.0, 15.0, 5.5),
                interface_tag="process_pipe_flange",
            )
        )
        components.append(
            _make_special_comp(
                "wat-digester-1",
                "Anaerobic Digester & Gas Holder (16m D)",
                "si.wat.clarifier_digester",
                "DIGEST-EGG-16M",
                position_m=(ox + 16.0, oy + 22.0, oz + 9.0),
                size_m=(16.0, 16.0, 18.0),
                tank_diameter_m=16.0,
                shell_thickness_m=0.40,
                tower_height_m=18.0,
                interface_tag="process_pipe_flange",
            )
        )

    hoop = calculate_tank_silo_hoop(
        TankSiloHoopRequest(
            tank_diameter_m=spec.tank_diameter_m,
            liquid_depth_m=spec.liquid_depth_m,
            wall_thickness_m=eff_shell_thk,
            allowable_hoop_mpa=spec.allowable_hoop_mpa,
        )
    )

    return {
        "project_type": "water_env",
        "system": "water_env",
        "spec": spec.model_dump(),
        "calculations": {"tank_hoop": hoop},
        "solved_physics": water_phys,
        "quantities_summary": _rollup_quantities(components),
        "components": components,
    }


# =============================================================================
# 8.3 COASTAL, MARINE & OFFSHORE STRUCTURES
# =============================================================================


class MarineProjectSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    form: Literal[
        "quay_jetty",
        "breakwater_revetment",
        "offshore_monopile",
        "dry_dock_gate",
        "mooring_dolphin",
        "tidal_barrage_island",
        "lighthouse_tower",
        "marine_channel_reef",
    ] = "quay_jetty"
    sig_wave_height_m: float = Field(default=4.5, gt=0.3)
    water_depth_m: float = Field(default=12.0, gt=1.5)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


def generate_marine_project(spec: MarineProjectSpec) -> dict[str, Any]:
    ox, oy, oz = spec.origin_m
    marine_phys = size_breakwater_marine_physics(
        sig_wave_height_m=spec.sig_wave_height_m,
        water_depth_m=spec.water_depth_m,
    )
    armor_sz = max(3.2, round(float(marine_phys["recommended_armor_size_m"]) * 1.65, 2))
    components: list[dict[str, Any]] = []

    if spec.form == "breakwater_revetment":
        components.append(
            _make_special_comp(
                "mar-bw-core-1",
                "Rubble-Mound Breakwater Trunk Section",
                "si.mar.breakwater_tetrapod",
                "BW-MOUND-30M",
                position_m=(ox, oy, oz + 5.0),
                size_m=(40.0, 30.0, 10.0),
                interface_tag="armor_revetment_toe",
            )
        )
        for i in range(4):
            components.append(
                _make_special_comp(
                    f"mar-tetrapod-{i + 1}",
                    f"12t Tetrapod Armor Unit T{i + 1}",
                    "si.mar.breakwater_tetrapod",
                    "BW-TETRAPOD-12T",
                    position_m=(ox - 12.0 + i * 8.0, oy - 11.0, oz + 4.5),
                    size_m=(armor_sz, armor_sz, round(armor_sz * 0.94, 2)),
                    interface_tag="armor_revetment_toe",
                )
            )
    elif spec.form == "offshore_monopile":
        components.append(
            _make_special_comp(
                "mar-monopile-1",
                "Offshore XXL Monopile & Transition Piece (7.5m D)",
                "si.mar.offshore_jacket",
                "MONOPILE-7.5M-55H",
                position_m=(ox, oy, oz),
                size_m=(7.5, 7.5, 55.0),
                tank_diameter_m=7.5,
                base_diameter_m=7.5,
                top_diameter_m=6.5,
                shell_thickness_m=0.085,
                tower_height_m=55.0,
                interface_tag="offshore_tp_flange",
            )
        )
    elif spec.form == "dry_dock_gate":
        for side_lbl, sy in (("Port", -14.0), ("Starboard", 14.0)):
            components.append(
                _make_special_comp(
                    f"mar-dock-wall-{side_lbl.lower()}",
                    f"Graving Dry Dock Side Wall ({side_lbl})",
                    "si.mar.quay_jetty",
                    "QUAY-CAISSON-16M",
                    position_m=(ox, oy + sy, oz - 2.0),
                    size_m=(48.0, 5.5, 14.0),
                    interface_tag="marine_coping_beam",
                )
            )
        components.append(
            _make_special_comp(
                "mar-dock-floor-slipway",
                "Graving Dock Reinforced Invert Slab & Slipway",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox, oy, oz - 8.5),
                size_m=(52.0, 28.0, 2.2),
                rotation_deg=(0.0, 4.0, 0.0),
                interface_tag="marine_coping_beam",
            )
        )
    elif spec.form == "mooring_dolphin":
        for di in range(3):
            components.append(
                _make_special_comp(
                    f"mar-dolphin-pile-{di + 1}",
                    f"Monopile Berthing/Mooring Dolphin M{di + 1}",
                    "si.mar.offshore_jacket",
                    "MONOPILE-7.5M-55H",
                    position_m=(ox + (di - 1) * 14.0, oy, oz - 4.0),
                    size_m=(4.2, 4.2, 24.0),
                    tank_diameter_m=4.2,
                    base_diameter_m=4.2,
                    top_diameter_m=4.2,
                    shell_thickness_m=0.065,
                    tower_height_m=24.0,
                    interface_tag="marine_coping_beam",
                )
            )
        components.append(
            _make_special_comp(
                "mar-dolphin-catwalk",
                "Fendered Mooring Catwalk & Bollard Trestle",
                "si.mar.quay_jetty",
                "JETTY-PILE-FENDER",
                position_m=(ox, oy, oz + 7.5),
                size_m=(32.0, 4.0, 1.4),
                interface_tag="marine_coping_beam",
            )
        )
    elif spec.form == "tidal_barrage_island":
        from app.services.design.geotech_catalog import build_geotech_component

        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                variant_id="PAD-FLAT-2x2",
                component_id="mar-barrage-sill-fdn",
                position_m=(ox, oy, oz - 3.5),
                custom_dimensions={
                    "width_mm": 42000.0,
                    "height_mm": 22000.0,
                    "thickness_mm": 1800.0,
                    "top_width_mm": 42000.0,
                    "top_height_mm": 22000.0,
                },
                assembly_id="mar-barrage-substructure",
                assembly_role="foundation",
                name_override="Tidal Barrage Submerged Concrete Sill Foundation",
            )
        )
        for gi in range(2):
            components.append(
                _make_special_comp(
                    f"mar-surge-gate-{gi + 1}",
                    f"Movable Storm-Surge & Tidal Barrage Sluice Gate G{gi + 1}",
                    "si.hyd.spillway_gate",
                    "OGEE-12M-TAINTER",
                    position_m=(ox + (gi - 0.5) * 18.0, oy, oz + 5.0),
                    size_m=(14.0, 16.0, 16.0),
                    interface_tag="spillway_stilling_chute",
                    parent_id="mar-barrage-sill-fdn",
                )
            )
        components.append(
            _make_special_comp(
                "mar-polder-dike",
                "Reclaimed Island Armor Dike & Gabion Revetment",
                "si.mar.breakwater_tetrapod",
                "BW-MOUND-30M",
                position_m=(ox + 26.0, oy, oz + 4.5),
                size_m=(28.0, 24.0, 9.0),
                interface_tag="armor_revetment_toe",
            )
        )
    elif spec.form == "lighthouse_tower":
        components.append(
            _make_special_comp(
                "mar-lighthouse-caisson",
                "Wave-Swept Concrete Lighthouse Caisson Plinth",
                "si.mar.quay_jetty",
                "QUAY-CAISSON-16M",
                position_m=(ox, oy, oz - 2.0),
                size_m=(14.0, 14.0, 12.0),
                interface_tag="marine_coping_beam",
            )
        )
        components.append(
            _make_special_comp(
                "mar-lighthouse-shaft",
                "Tapered Coastal Lighthouse & Beacon Tower",
                "si.ind.chimney_cooling_tower",
                "CHIMNEY-RCC-110H",
                position_m=(ox, oy, oz + 23.0),
                size_m=(8.0, 8.0, 38.0),
                base_diameter_m=8.0,
                top_diameter_m=3.8,
                shell_thickness_m=0.38,
                tower_height_m=38.0,
                interface_tag="marine_coping_beam",
            )
        )
    elif spec.form == "marine_channel_reef":
        components.append(
            _make_special_comp(
                "mar-dredged-channel",
                "Dredged Navigation Channel & Turning Basin Apron",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox, oy, oz - 8.0),
                size_m=(56.0, 34.0, 2.0),
                interface_tag="armor_revetment_toe",
            )
        )
        for ri in range(4):
            components.append(
                _make_special_comp(
                    f"mar-reef-unit-{ri + 1}",
                    f"Interlocking Concrete Artificial Reef Unit R{ri + 1}",
                    "si.mar.breakwater_tetrapod",
                    "BW-TETRAPOD-12T",
                    position_m=(ox - 12.0 + ri * 8.0, oy - 14.0, oz - 4.0),
                    size_m=(4.0, 4.0, 3.6),
                    interface_tag="armor_revetment_toe",
                )
            )
    else:
        for i in range(2):
            components.append(
                _make_special_comp(
                    f"mar-quay-caisson-{i + 1}",
                    f"Concrete Caisson Quay Wall C{i + 1}",
                    "si.mar.quay_jetty",
                    "QUAY-CAISSON-16M",
                    position_m=(ox + i * 20.5, oy, oz - 4.0),
                    size_m=(20.0, 14.0, 16.0),
                    interface_tag="marine_coping_beam",
                )
            )
        components.append(
            _make_special_comp(
                "mar-jetty-trestle-1",
                "Piled Trestle Jetty Deck, Rubber Fenders & Bollards",
                "si.mar.quay_jetty",
                "JETTY-PILE-FENDER",
                position_m=(ox + 10.0, oy - 16.0, oz + 3.0),
                size_m=(24.0, 12.0, 2.2),
                interface_tag="marine_coping_beam",
            )
        )

    armor = calculate_breakwater_armor(BreakwaterArmorRequest(sig_wave_height_m=spec.sig_wave_height_m))

    return {
        "project_type": "marine",
        "system": "marine",
        "spec": spec.model_dump(),
        "calculations": {"breakwater_armor": armor},
        "solved_physics": marine_phys,
        "quantities_summary": _rollup_quantities(components),
        "components": components,
    }


# =============================================================================
# 8.4 INDUSTRIAL PROCESS & STORAGE SYSTEMS
# =============================================================================


class IndustrialProjectSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    form: Literal[
        "factory_crane_bay",
        "silo_tank_farm",
        "pipe_rack_conveyor",
        "chimney_cooling_tower",
        "horton_sphere",
        "hyperscale_data_center",
    ] = "factory_crane_bay"
    span_m: float = Field(default=24.0, gt=4.0)
    crane_capacity_tons: float = Field(default=25.0, gt=1.0)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


def generate_industrial_project(spec: IndustrialProjectSpec) -> dict[str, Any]:
    ox, oy, oz = spec.origin_m
    ind_phys = size_industrial_physics(
        form=spec.form,
        span_m=spec.span_m,
        crane_capacity_tons=spec.crane_capacity_tons,
    )
    eff_girder_d = max(0.95, float(ind_phys["recommended_crane_girder_depth_m"]))
    components: list[dict[str, Any]] = []

    if spec.form == "silo_tank_farm":
        components.append(
            _make_special_comp(
                "ind-silo-1",
                "Slipformed Concrete Cement Silo (12m D x 32m H)",
                "si.ind.silo_api_tank",
                "SILO-CONC-12Dx32H",
                position_m=(ox - 12.0, oy, oz + 16.0),
                size_m=(12.0, 12.0, 32.0),
                base_diameter_m=12.0,
                top_diameter_m=12.0,
                shell_thickness_m=0.32,
                tower_height_m=32.0,
                interface_tag="silo_ringwall_anchor",
            )
        )
        components.append(
            _make_special_comp(
                "ind-api-tank-1",
                "API 650 Steel Bulk Storage Tank (18m D x 14m H)",
                "si.ind.silo_api_tank",
                "API650-TANK-18D",
                position_m=(ox + 14.0, oy, oz + 7.0),
                size_m=(18.0, 18.0, 14.0),
                base_diameter_m=18.0,
                top_diameter_m=18.0,
                shell_thickness_m=0.016,
                tower_height_m=14.0,
                interface_tag="api_tank_nozzle",
            )
        )
    elif spec.form == "pipe_rack_conveyor":
        for i in range(3):
            components.append(
                _make_special_comp(
                    f"ind-piperack-{i + 1}",
                    f"Two-Tier Process Pipe Rack Bay B{i + 1}",
                    "si.ind.pipe_rack_conveyor",
                    "PRACK-2TIER-6Mx9H",
                    position_m=(ox + i * 8.0, oy, oz + 4.5),
                    size_m=(8.0, 6.0, 9.0),
                    interface_tag="pipe_rack_shoe",
                )
            )
        components.append(
            _make_special_comp(
                "ind-conveyor-1",
                "Inclined Conveyor Truss Gallery (24m)",
                "si.ind.pipe_rack_conveyor",
                "CONVEYOR-TRUSS-24M",
                position_m=(ox + 12.0, oy + 10.0, oz + 8.5),
                size_m=(24.0, 4.2, 3.8),
                rotation_deg=(0.0, -8.0, 0.0),
                interface_tag="conveyor_trestle",
            )
        )
    elif spec.form == "chimney_cooling_tower":
        components.append(
            _make_special_comp(
                "ind-cooling-tower-1",
                "Hyperbolic Natural-Draft Cooling Tower (95m H)",
                "si.ind.chimney_cooling_tower",
                "NDCT-HYPER-95H",
                position_m=(ox - 25.0, oy, oz + 47.5),
                size_m=(68.0, 68.0, 95.0),
                base_diameter_m=68.0,
                top_diameter_m=42.0,
                shell_thickness_m=0.28,
                tower_height_m=95.0,
                interface_tag="ring_beam_raker",
            )
        )
        from app.services.design.geotech_catalog import build_geotech_component

        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="ind-chimney-fdn",
                position_m=(ox + 35.0, oy, oz - 0.5),
                custom_dimensions={"width_mm": 16000.0, "height_mm": 16000.0, "thickness_mm": 1200.0},
                assembly_id="ind-chimney-substructure",
                assembly_role="foundation",
                name_override="Industrial Chimney Octagonal Raft Foundation",
            )
        )
        components.append(
            _make_special_comp(
                "ind-chimney-1",
                "Multiflue RCC Industrial Chimney (110m H)",
                "si.ind.chimney_cooling_tower",
                "CHIMNEY-RCC-110H",
                position_m=(ox + 35.0, oy, oz + 55.0),
                size_m=(10.0, 10.0, 110.0),
                base_diameter_m=10.0,
                top_diameter_m=5.0,
                shell_thickness_m=0.42,
                tower_height_m=110.0,
                interface_tag="chimney_raft_pad",
                parent_id="ind-chimney-fdn",
            )
        )
    elif spec.form == "horton_sphere":
        components.append(
            _make_special_comp(
                "ind-horton-vessel",
                "Pressurized Spherical Storage Vessel (Horton Sphere 16m D)",
                "si.wat.clarifier_digester",
                "DIGEST-EGG-16M",
                position_m=(ox, oy, oz + 12.0),
                size_m=(16.0, 16.0, 16.0),
                tank_diameter_m=16.0,
                shell_thickness_m=0.042,
                tower_height_m=16.0,
                interface_tag="api_tank_nozzle",
            )
        )
        components.append(
            _make_special_comp(
                "ind-horton-ringwall",
                "Horton Sphere Equatorial Support Columns & Ring Footing",
                "si.eng.wind_turbine",
                "WTG-FOUND-OCT20M",
                position_m=(ox, oy, oz + 3.0),
                size_m=(18.0, 18.0, 6.0),
                base_diameter_m=18.0,
                top_diameter_m=16.0,
                shell_thickness_m=1.2,
                tower_height_m=6.0,
                interface_tag="silo_ringwall_anchor",
            )
        )
    elif spec.form == "hyperscale_data_center":
        for bi in range(3):
            components.append(
                _make_special_comp(
                    f"ind-dc-hall-bay-{bi + 1}",
                    f"Hyperscale Data Hall Two-Tier Rack & MEP Bay {bi + 1}",
                    "si.ind.pipe_rack_conveyor",
                    "PRACK-2TIER-6Mx9H",
                    position_m=(ox + (bi - 1) * 14.0, oy, oz + 6.0),
                    size_m=(13.5, 22.0, 12.0),
                    interface_tag="pipe_rack_shoe",
                )
            )
        components.append(
            _make_special_comp(
                "ind-dc-chiller-plant",
                "Closed-Loop Cooling Tower Array & Chiller Yard",
                "si.ind.chimney_cooling_tower",
                "NDCT-HYPER-95H",
                position_m=(ox + 36.0, oy + 14.0, oz + 9.0),
                size_m=(16.0, 16.0, 18.0),
                base_diameter_m=16.0,
                top_diameter_m=12.0,
                shell_thickness_m=0.25,
                tower_height_m=18.0,
                interface_tag="ring_beam_raker",
            )
        )
        components.append(
            _make_special_comp(
                "ind-dc-ups-bess",
                "Backup UPS / BESS Power Container Bank",
                "si.eng.solar_pv_tracker",
                "BESS-40FT-4MWH",
                position_m=(ox - 32.0, oy - 14.0, oz + 1.45),
                size_m=(12.2, 2.44, 2.9),
                interface_tag="inverter_hv_bus",
            )
        )
    else:  # factory_crane_bay
        for side_lbl, sy in (("North", -9.0), ("South", 9.0)):
            for i in range(3):
                components.append(
                    _make_special_comp(
                        f"ind-crane-girder-{side_lbl.lower()}-{i + 1}",
                        f"250 kN EOT Crane Runway Girder ({side_lbl} Bay {i + 1})",
                        "si.ind.crane_factory_bay",
                        "CRANE-GIRDER-25T",
                        position_m=(ox + i * 8.0, oy + sy, oz + 7.5),
                        size_m=(8.0, 0.45, eff_girder_d),
                        interface_tag="crane_corbel_rail",
                    )
                )
        from app.services.design.geotech_catalog import build_geotech_component

        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="ind-silo-raw-fdn",
                position_m=(ox + 32.0, oy, oz - 0.45),
                custom_dimensions={"width_mm": 15000.0, "height_mm": 15000.0, "thickness_mm": 1100.0},
                assembly_id="ind-silo-substructure",
                assembly_role="foundation",
                name_override="Raw-Material Silo Ringwall Pad Foundation",
            )
        )
        components.append(
            _make_special_comp(
                "ind-silo-raw",
                "Feed Raw-Material Silo & Anchor Foundation",
                "si.ind.silo_api_tank",
                "SILO-CONC-12Dx32H",
                position_m=(ox + 32.0, oy, oz + 16.0),
                size_m=(12.0, 12.0, 32.0),
                base_diameter_m=12.0,
                top_diameter_m=12.0,
                shell_thickness_m=0.32,
                tower_height_m=32.0,
                interface_tag="silo_ringwall_anchor",
                parent_id="ind-silo-raw-fdn",
            )
        )

    hoop = calculate_tank_silo_hoop(
        TankSiloHoopRequest(
            tank_diameter_m=18.0,
            liquid_depth_m=13.5,
            wall_thickness_m=0.016,
            allowable_hoop_mpa=137.0,  # API 650 steel allowable membrane stress
        )
    )

    return {
        "project_type": "industrial",
        "system": "industrial",
        "spec": spec.model_dump(),
        "calculations": {"tank_hoop": hoop},
        "solved_physics": ind_phys,
        "quantities_summary": _rollup_quantities(components),
        "components": components,
    }


# =============================================================================
# 8.5 ENERGY, POWER & TELECOMMUNICATIONS INFRASTRUCTURE
# =============================================================================


class EnergyTelecomSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    form: Literal[
        "solar_pv_plant",
        "wind_turbine_farm",
        "hv_substation_pylon",
        "telecom_tower",
        "hydro_powerhouse",
        "csp_solar_tower",
        "bess_pad",
        "utility_pole",
        "duct_bank_vault",
        "pipeline_station",
        "district_plant",
    ] = "wind_turbine_farm"
    turbine_height_m: float = Field(default=105.0, gt=20.0)
    wind_speed_ms: float = Field(default=44.0, gt=5.0)
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)


def generate_energy_telecom_project(spec: EnergyTelecomSpec) -> dict[str, Any]:
    ox, oy, oz = spec.origin_m
    tower_h_ref = spec.turbine_height_m if spec.form == "wind_turbine_farm" else 45.0
    tower_phys = size_tower_mast_physics(
        tower_height_m=tower_h_ref,
        wind_speed_ms=spec.wind_speed_ms,
    )
    eff_wtg_fdn_d = max(20.0, float(tower_phys["recommended_foundation_diameter_m"]))
    components: list[dict[str, Any]] = []

    if spec.form == "solar_pv_plant":
        from app.services.design.geotech_catalog import build_geotech_component

        for row in range(4):
            ry = oy + row * 6.5
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    component_id=f"eng-pv-fdn-{row + 1}",
                    position_m=(ox, ry, oz - 0.55),
                    custom_dimensions={"width_mm": 26000.0, "height_mm": 1200.0, "thickness_mm": 1000.0},
                    assembly_id="eng-pv-substructure",
                    assembly_role="foundation",
                    name_override=f"Solar Tracker Row {row + 1} Driven-Pile Grade Beam",
                )
            )
            components.append(
                _make_special_comp(
                    f"eng-pv-row-{row + 1}",
                    f"Single-Axis 2P Solar Tracker Array Row {row + 1}",
                    "si.eng.solar_pv_tracker",
                    "PV-TRACKER-2P-28M",
                    position_m=(ox, ry, oz + 1.95),
                    size_m=(28.0, 4.4, 2.1),
                    rotation_deg=(22.0, 0.0, 0.0),
                    interface_tag="pv_torque_tube_post",
                    parent_id=f"eng-pv-fdn-{row + 1}",
                )
            )
        components.append(
            _make_special_comp(
                "eng-bess-1",
                "4 MWh Utility BESS Container & Inverter Skid",
                "si.eng.solar_pv_tracker",
                "BESS-40FT-4MWH",
                position_m=(ox + 24.0, oy + 9.5, oz + 1.45),
                size_m=(12.2, 2.44, 2.9),
                interface_tag="inverter_hv_bus",
            )
        )
    elif spec.form == "hv_substation_pylon":
        from app.services.design.geotech_catalog import build_geotech_component

        for i in range(2):
            gx = ox + i * 16.0
            components.append(
                build_geotech_component(
                    "geo.shallow.pad_footing",
                    component_id=f"eng-gantry-fdn-{i + 1}",
                    position_m=(gx, oy, oz - 0.52),
                    custom_dimensions={"width_mm": 15000.0, "height_mm": 2200.0, "thickness_mm": 1000.0},
                    assembly_id="eng-gantry-substructure",
                    assembly_role="foundation",
                    name_override=f"Switchyard Gantry Bay G{i + 1} Pedestal Footing",
                )
            )
            components.append(
                _make_special_comp(
                    f"eng-gantry-{i + 1}",
                    f"132/220kV Switchyard Gantry Bay G{i + 1}",
                    "si.eng.switchyard_pylon",
                    "GANTRY-AIS-132KV",
                    position_m=(gx, oy, oz + 5.5),
                    size_m=(14.0, 0.8, 11.0),
                    tower_height_m=11.0,
                    interface_tag="switchyard_busbar",
                    parent_id=f"eng-gantry-fdn-{i + 1}",
                )
            )
        components.append(
            build_geotech_component(
                "geo.shallow.pad_footing",
                component_id="eng-pylon-fdn-1",
                position_m=(ox + 42.0, oy, oz - 0.62),
                custom_dimensions={"width_mm": 7500.0, "height_mm": 7500.0, "thickness_mm": 1200.0},
                assembly_id="eng-pylon-substructure",
                assembly_role="foundation",
                name_override="220kV Transmission Pylon T1 Pier Footing",
            )
        )
        components.append(
            _make_special_comp(
                "eng-pylon-1",
                "220kV Double-Circuit Transmission Pylon T1",
                "si.eng.switchyard_pylon",
                "PYLON-220KV-32H",
                position_m=(ox + 42.0, oy, oz + 16.0),
                size_m=(6.5, 6.5, 32.0),
                base_diameter_m=6.5,
                top_diameter_m=1.8,
                tower_height_m=32.0,
                interface_tag="hv_insulator_crossarm",
                parent_id="eng-pylon-fdn-1",
            )
        )
    elif spec.form == "telecom_tower":
        components.append(
            _make_special_comp(
                "eng-telecom-1",
                "45m Self-Supporting 4-Leg RF Telecom Tower",
                "si.eng.switchyard_pylon",
                "TELECOM-4LEG-45H",
                position_m=(ox, oy, oz + 22.5),
                size_m=(5.2, 5.2, 45.0),
                base_diameter_m=5.2,
                top_diameter_m=1.2,
                tower_height_m=45.0,
                interface_tag="rf_sector_mount",
            )
        )
    elif spec.form == "hydro_powerhouse":
        components.append(
            _make_special_comp(
                "eng-hydro-hall",
                "Reinforced Concrete Hydro Turbine-Generator Hall",
                "si.mar.quay_jetty",
                "QUAY-CAISSON-16M",
                position_m=(ox, oy, oz + 6.0),
                size_m=(32.0, 18.0, 16.0),
                interface_tag="crane_corbel_rail",
            )
        )
        for pi in range(2):
            components.append(
                _make_special_comp(
                    f"eng-hydro-penstock-{pi + 1}",
                    f"High-Head Penstock Feed Main P{pi + 1}",
                    "si.hyd.penstock_surge",
                    "PEN-3.2M-32MM",
                    position_m=(ox - 24.0, oy - 4.0 + pi * 8.0, oz + 8.0),
                    size_m=(26.0, 3.2, 3.2),
                    rotation_deg=(0.0, -18.0, 0.0),
                    shell_thickness_m=0.032,
                    interface_tag="penstock_flange",
                )
            )
        components.append(
            _make_special_comp(
                "eng-hydro-surge-shaft",
                "Vertical Differential Surge Tank & Riser",
                "si.hyd.penstock_surge",
                "INTAKE-TOWER-28M",
                position_m=(ox - 34.0, oy, oz + 12.0),
                size_m=(8.0, 8.0, 24.0),
                tank_diameter_m=8.0,
                tower_height_m=24.0,
                interface_tag="penstock_flange",
            )
        )
    elif spec.form == "csp_solar_tower":
        components.append(
            _make_special_comp(
                "eng-csp-receiver-tower",
                "Concentrated Solar Power (CSP) Central Receiver Tower (90m)",
                "si.ind.chimney_cooling_tower",
                "CHIMNEY-RCC-110H",
                position_m=(ox, oy, oz + 45.0),
                size_m=(12.0, 12.0, 90.0),
                base_diameter_m=12.0,
                top_diameter_m=7.5,
                shell_thickness_m=0.35,
                tower_height_m=90.0,
                interface_tag="chimney_raft_pad",
            )
        )
        for hi in range(4):
            components.append(
                _make_special_comp(
                    f"eng-csp-heliostat-{hi + 1}",
                    f"Heliostat Mirror Tracker Ring Array {hi + 1}",
                    "si.eng.solar_pv_tracker",
                    "PV-TRACKER-2P-28M",
                    position_m=(ox - 28.0 + hi * 18.0, oy - 22.0, oz + 1.8),
                    size_m=(14.0, 4.4, 2.2),
                    rotation_deg=(28.0, 0.0, 0.0),
                    interface_tag="pv_torque_tube_post",
                )
            )
        components.append(
            _make_special_comp(
                "eng-csp-salt-tank",
                "Hot Molten-Salt Thermal Energy Storage Tank",
                "si.ind.silo_api_tank",
                "API650-TANK-18D",
                position_m=(ox + 22.0, oy + 12.0, oz + 7.0),
                size_m=(16.0, 16.0, 14.0),
                base_diameter_m=16.0,
                top_diameter_m=16.0,
                shell_thickness_m=0.025,
                tower_height_m=14.0,
                interface_tag="api_tank_nozzle",
            )
        )
    elif spec.form == "bess_pad":
        for bi in range(4):
            components.append(
                _make_special_comp(
                    f"eng-bess-unit-{bi + 1}",
                    f"Utility Battery Energy Storage Container {bi + 1}",
                    "si.eng.solar_pv_tracker",
                    "BESS-40FT-4MWH",
                    position_m=(ox + (bi % 2) * 15.0, oy + (bi // 2) * 6.0, oz + 1.45),
                    size_m=(12.2, 2.44, 2.9),
                    interface_tag="inverter_hv_bus",
                )
            )
        components.append(
            _make_special_comp(
                "eng-bess-pcs-gantry",
                "Step-Up Transformer & MV Switchgear Gantry",
                "si.eng.switchyard_pylon",
                "GANTRY-AIS-132KV",
                position_m=(ox + 26.0, oy + 3.0, oz + 5.5),
                size_m=(12.0, 0.8, 11.0),
                tower_height_m=11.0,
                interface_tag="switchyard_busbar",
            )
        )
    elif spec.form == "utility_pole":
        for pi in range(3):
            components.append(
                _make_special_comp(
                    f"eng-util-pole-{pi + 1}",
                    f"Spun Concrete / Steel Distribution Pole {pi + 1}",
                    "si.eng.wind_turbine",
                    "WTG-4.2MW-105H",
                    position_m=(ox + (pi - 1) * 24.0, oy, oz + 8.0),
                    size_m=(0.65, 0.65, 16.0),
                    base_diameter_m=0.65,
                    top_diameter_m=0.28,
                    shell_thickness_m=0.06,
                    tower_height_m=16.0,
                    interface_tag="hv_insulator_crossarm",
                )
            )
    elif spec.form == "duct_bank_vault":
        components.append(
            _make_special_comp(
                "eng-duct-bank-1",
                "Concrete-Encased Multi-Way Power/Fiber Duct Bank",
                "si.hyd.canal_lock",
                "CANAL-12M-LINED",
                position_m=(ox, oy, oz - 1.5),
                size_m=(31.4, 2.4, 1.6),
                interface_tag="inverter_hv_bus",
            )
        )
        for vi in (-18.0, 18.0):
            components.append(
                _make_special_comp(
                    f"eng-splice-vault-{1 if vi < 0 else 2}",
                    "Precast Underground Cable Splice & Handhole Vault",
                    "si.mar.quay_jetty",
                    "QUAY-CAISSON-16M",
                    position_m=(ox + vi, oy, oz - 1.6),
                    size_m=(4.5, 4.5, 3.2),
                    interface_tag="inverter_hv_bus",
                )
            )
    elif spec.form == "pipeline_station":
        for mi in range(2):
            components.append(
                _make_special_comp(
                    f"eng-pipeline-run-{mi + 1}",
                    f"Transmission Pipeline Header & Pig Launcher {mi + 1}",
                    "si.hyd.penstock_surge",
                    "PEN-3.2M-32MM",
                    position_m=(ox, oy + (-8.5 if mi == 0 else 8.5), oz + 1.8),
                    size_m=(42.0, 1.4, 1.4),
                    shell_thickness_m=0.022,
                    interface_tag="penstock_flange",
                )
            )
        components.append(
            _make_special_comp(
                "eng-compressor-rack",
                "Compressor & Metering Station Skid Shelter",
                "si.ind.pipe_rack_conveyor",
                "PRACK-2TIER-6Mx9H",
                position_m=(ox, oy, oz + 4.5),
                size_m=(18.0, 12.0, 9.0),
                interface_tag="pipe_rack_shoe",
            )
        )
    elif spec.form == "district_plant":
        components.append(
            _make_special_comp(
                "eng-district-tes-tank",
                "Stratified Thermal Energy Storage (TES) Tank",
                "si.ind.silo_api_tank",
                "API650-TANK-18D",
                position_m=(ox - 16.0, oy, oz + 7.0),
                size_m=(16.0, 16.0, 14.0),
                base_diameter_m=16.0,
                top_diameter_m=16.0,
                shell_thickness_m=0.02,
                tower_height_m=14.0,
                interface_tag="api_tank_nozzle",
            )
        )
        components.append(
            _make_special_comp(
                "eng-district-rack",
                "Twin-Pipe District Heating/Cooling Distribution Network",
                "si.ind.pipe_rack_conveyor",
                "PRACK-2TIER-6Mx9H",
                position_m=(ox + 12.0, oy, oz + 4.0),
                size_m=(24.0, 8.0, 8.0),
                interface_tag="pipe_rack_shoe",
            )
        )
    else:  # wind_turbine_farm
        components.append(
            _make_special_comp(
                "eng-wtg-found-1",
                f"Octagon WTG Foundation + Anchor Bolt Cage ({eff_wtg_fdn_d:.0f}m D)",
                "si.eng.wind_turbine",
                "WTG-FOUND-OCT20M",
                position_m=(ox, oy, oz - 1.6),
                size_m=(eff_wtg_fdn_d, eff_wtg_fdn_d, 3.2),
                base_diameter_m=eff_wtg_fdn_d,
                top_diameter_m=6.0,
                shell_thickness_m=3.2,
                tower_height_m=3.2,
                interface_tag="wtg_anchor_cage",
            )
        )
        components.append(
            _make_special_comp(
                "eng-wtg-tower-1",
                f"4.2 MW Wind Turbine Tower & Rotor ({spec.turbine_height_m}m Hub)",
                "si.eng.wind_turbine",
                "WTG-4.2MW-105H",
                position_m=(ox, oy, oz + spec.turbine_height_m * 0.5),
                size_m=(4.5, 4.5, spec.turbine_height_m),
                base_diameter_m=4.5,
                top_diameter_m=3.0,
                shell_thickness_m=0.035,
                tower_height_m=spec.turbine_height_m,
                interface_tag="wtg_anchor_cage",
                parent_id="eng-wtg-found-1",
            )
        )

    tower_calc = tower_phys["tower_wind"]

    return {
        "project_type": "energy_telecom",
        "system": "energy_telecom",
        "spec": spec.model_dump(),
        "calculations": {"tower_overturning": tower_calc},
        "solved_physics": tower_phys,
        "quantities_summary": _rollup_quantities(components),
        "components": components,
    }
