"""Complete 476 Master List Structure Assembly Catalog & Generator Router (Plan 10 §10.1).

Maps every non-alias structure across all 17 categories (STRUC-01-*..STRUC-17-*) to
characteristic parametric 3D assembly generators built atop Plans 01-09.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.core.coverage_registry import load_coverage_registry
from app.core.engineering_constants import PCC_DENSITY_KG_M3, STEEL_DENSITY_KG_M3
from app.domain.routing_errors import DimensionOutOfEnvelopeError
from app.domain.universal_component import (
    UniversalComponentProperties,
    compute_hardware_volume_and_mass,
    resolve_effective_profile,
)
from app.services.design.catalog_identity import ensure_component_identity, resolve_catalog_identity
from app.services.design.arch_generator import (
    CommercialOfficeSpec,
    ParkingGarageSpec,
    ResidentialBuildingSpec,
    generate_commercial_office,
    generate_parking_or_canopy,
    generate_residential_building,
)
from app.services.design.special_infra_generator import (
    DamHydraulicSpec,
    EnergyTelecomSpec,
    IndustrialProjectSpec,
    MarineProjectSpec,
    WaterTreatmentSpec,
    generate_dam_hydraulic_project,
    generate_energy_telecom_project,
    generate_industrial_project,
    generate_marine_project,
    generate_water_treatment_project,
)
from app.services.design.standard_physics_sizer import (
    size_industrial_physics,
    size_longspan_physics,
    size_peb_portal_physics,
    size_rcc_frame_physics,
    size_retaining_wall_physics,
    size_tower_mast_physics,
)
from app.services.design.structural_frames import (
    LongSpanSpec,
    PebShedSpec,
    generate_steel_peb_shed,
    generate_timber_long_span_roof,
)
from app.services.design.terrain_geotech import (
    DeepFoundationSpec,
    RetainingWallSpec,
    ShallowFoundationSpec,
    generate_deep_foundation_system,
    generate_retaining_system,
    generate_shallow_foundation_system,
)
from app.services.design.transport_alignment import ParametricAlignmentSpec
from app.services.design.transport_generator import (
    AviationSpec,
    BridgeSpec,
    RailwayCorridorSpec,
    RoadCorridorSpec,
    TunnelSpec,
    generate_aviation_facility,
    generate_bridge_assembly,
    generate_railway_corridor,
    generate_road_corridor,
    generate_tunnel_assembly,
)
from app.services.design.verified_facility_builders import (
    get_verified_facility_builder,
    has_verified_facility_builder,
)


def _custom_universal_part(
    comp_id: str,
    name: str,
    category: str,
    mat_family: str,
    density: float,
    color: str,
    pos: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    ifc_entity: str = "IfcBuildingElementProxy",
    stage: str = "superstructure",
    catalog_id: str | None = None,
    variant: str = "STD",
    profile: str = "cladding_panel",
    thickness_m: float | None = None,
    base_diameter_m: float | None = None,
    top_diameter_m: float | None = None,
    grounded_support: bool = False,
) -> dict[str, Any]:
    eff_t_m = thickness_m if thickness_m is not None else min(size[1], size[2])
    geom_payload: dict[str, Any] = {
        "profile": profile,
        "length_mm": size[0] * 1000.0,
        "width_mm": size[1] * 1000.0,
        "thickness_mm": eff_t_m * 1000.0,
        "height_mm": size[2] * 1000.0,
    }
    if base_diameter_m is not None:
        geom_payload["base_diameter_m"] = base_diameter_m
    if top_diameter_m is not None:
        geom_payload["top_diameter_m"] = top_diameter_m
    if thickness_m is not None:
        geom_payload["shell_thickness_m"] = thickness_m
    seed_comp: dict[str, Any] = {
        "id": comp_id,
        "name": name,
        "category": category,
        "layer_group": category,
        "material_family": mat_family,
        "catalog_id": catalog_id,
        "metadata": {"catalog_id": catalog_id, "profile": profile},
    }
    resolved_cid, resolved_fam, resolved_vid, _ = resolve_catalog_identity(seed_comp)
    eff_variant = resolved_vid if variant == "STD" else variant
    eff_profile = resolve_effective_profile(profile, resolved_cid, eff_variant)
    if eff_profile in ("shs_tube", "rhs_tube", "chs_tube"):
        wall_mm = min(16.0, max(4.0, min(size[0], size[1]) * 1000.0 * 0.06))
        geom_payload["profile"] = eff_profile
        geom_payload["width_mm"] = size[0] * 1000.0
        geom_payload["height_mm"] = size[1] * 1000.0
        geom_payload["length_mm"] = size[2] * 1000.0
        geom_payload["wall_thickness_mm"] = wall_mm
        geom_payload["thickness_mm"] = wall_mm
        if eff_profile == "chs_tube":
            geom_payload["outer_diameter_mm"] = min(size[0], size[1]) * 1000.0
    univ = UniversalComponentProperties(
        identity={"component_id": comp_id, "catalog_id": resolved_cid, "family": resolved_fam, "variant": eff_variant, "revision": 1},
        geometry=geom_payload,
        material={"material_id": f"{mat_family}-std", "family": mat_family, "grade": "Standard Spec", "density_kg_m3": density, "finish": category},  # type: ignore[arg-type]
        placement={"position_m": pos, "rotation_deg": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)},
        connections={"attachment_points": ["base", "top"], "compatible_interfaces": ["structural_frame", "siteworks"]},
        engineering={"standards": ["IBC 2024", "IS 456", "EN 1992"], "source_type": "standard_catalog", "evidence": name, "engineering_status": "characteristic_assembly"},
        quantities={"count": 1, "unit": "ea"},
        bim={"ifc_entity": ifc_entity, "requested_lod": 300, "achieved_lod": 300},
        visualization={"appearance": {"color": color, "roughness": 0.65, "metalness": 0.15}},
        construction={"installation_stage": stage},
    )
    lm, am2, vm3, mkg = compute_hardware_volume_and_mass(univ.geometry, density, count=1)
    ud = univ.model_dump()
    ud["quantities"].update({"length_m": lm, "area_m2": am2, "volume_m3": vm3, "mass_kg": mkg})
    out_comp: dict[str, Any] = {
        "id": comp_id,
        "name": name,
        "category": category,
        "structural_tier": "primary_structural_core" if "slab" not in category and "wall" not in category else "outer_envelope_finishes",
        "layer_group": category,
        "material_family": mat_family,
        "material": {"name": category, "color": color, "roughness": 0.65, "metalness": 0.15},
        "transform": {"position": list(pos), "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "geometry": {"kind": "box", "size": list(size)},
        "visible": True,
        "locked": False,
        "parent_id": None,
        "metadata": {
            "catalog_id": resolved_cid,
            "variant_id": eff_variant,
            "profile": profile,
            **({"grounded_support": True} if grounded_support else {}),
        },
        "universal": ud,
    }
    return ensure_component_identity(out_comp, in_place=True)


def _generate_institutional_civic_structure(label: str, params: dict[str, Any]) -> dict[str, Any]:
    l_l = label.lower()
    ground_z = float(params.get("ground_elevation_m") or 0.0)
    if any(k in l_l for k in ("opera", "theater", "theatre", "amphitheater", "auditorium")):
        span = float(params.get("span_m") or 34.0)
        roof = generate_timber_long_span_roof(
            LongSpanSpec(roof_type="ribbed_space_dome", span_m=span, rise_m=span * 0.24, origin_m=(-span * 0.5, -12.0, ground_z))
        )
        tiers = []
        tier_bents = []
        for i in range(4):
            ty = -2.5 + i * 3.6
            tz = ground_z + 1.2 + i * 1.4
            tiers.append(
                _custom_universal_part(
                    f"civic-seating-tier-{i + 1}",
                    f"{label} — Raked Auditorium Seating Tier {i + 1}",
                    "slab",
                    "concrete",
                    2400.0,
                    "#E2E8F0",
                    (0.0, ty, tz),
                    (span * 0.56, 3.4, 0.65),
                    ifc_entity="IfcSlab",
                    profile="stepped_seating_tier",
                )
            )
            for bx in (-span * 0.22, span * 0.22):
                bent_bot = ground_z - 0.25
                bent_top = tz - 0.28
                col_h = max(0.6, bent_top - bent_bot)
                tier_bents.append(
                    _custom_universal_part(
                        f"civic-seating-bent-{i + 1}-{'l' if bx < 0 else 'r'}",
                        f"{label} — Auditorium Raker Support Pier {i + 1}",
                        "column",
                        "concrete",
                        2400.0,
                        "#94A3B8",
                        (bx, ty, bent_bot + col_h * 0.5),
                        (0.55, 0.55, col_h),
                        ifc_entity="IfcColumn",
                        profile="rcc_column",
                        grounded_support=True,
                    )
                )
        stage = _custom_universal_part(
            "civic-stage-apron",
            f"{label} — Acoustic Performance Stage & Orchestra Apron",
            "slab",
            "concrete",
            2400.0,
            "#94A3B8",
            (0.0, -9.5, ground_z + 0.625),
            (span * 0.48, 7.2, 1.75),
            ifc_entity="IfcSlab",
            profile="sports_pitch_slab",
            grounded_support=True,
        )
        base_comps = [] if "amphitheater" in l_l else list(roof["components"])
        return {
            "project_type": "institutional_civic",
            "system": "institutional_civic",
            "structure_label": label,
            "solved_physics": roof.get("solved_physics") or size_longspan_physics(span_m=span, rise_m=span * 0.24),
            "components": [*base_comps, *tier_bents, *tiers, stage],
        }

    if any(k in l_l for k in ("monument", "memorial", "triumphal arch", "obelisk", "pyramid", "mausoleum")):
        plinth = _custom_universal_part(
            "civic-monument-plinth",
            f"{label} — Ceremonial Stepped Podium Plinth",
            "slab",
            "concrete",
            2400.0,
            "#D6D3D1",
            (0.0, 0.0, ground_z + 1.2),
            (18.0, 18.0, 2.4),
            ifc_entity="IfcSlab",
            profile="stepped_seating_tier",
        )
        if "arch" in l_l:
            pier_l = _custom_universal_part(
                "civic-arch-pier-l", f"{label} — Triumphal Pylon Pier Left",
                "column", "masonry", 2300.0, "#E7E5E4", (-5.0, 0.0, ground_z + 8.5), (4.2, 4.2, 13.0),
                ifc_entity="IfcColumn", profile="rcc_column",
            )
            pier_r = _custom_universal_part(
                "civic-arch-pier-r", f"{label} — Triumphal Pylon Pier Right",
                "column", "masonry", 2300.0, "#E7E5E4", (5.0, 0.0, ground_z + 8.5), (4.2, 4.2, 13.0),
                ifc_entity="IfcColumn", profile="rcc_column",
            )
            attic = _custom_universal_part(
                "civic-arch-entablature", f"{label} — Monumental Entablature & Attic Crown",
                "roof_assembly", "masonry", 2300.0, "#CBD5E1", (0.0, 0.0, ground_z + 16.5), (15.5, 4.6, 3.6),
                ifc_entity="IfcRoof", profile="roof_assembly",
            )
            extra = [pier_l, pier_r, attic]
        elif "obelisk" in l_l or "pyramid" in l_l:
            steps = 5 if "pyramid" in l_l else 1
            extra = [
                _custom_universal_part(
                    f"civic-monolith-tier-{si + 1}",
                    f"{label} — {'Stepped Pyramid Tier' if steps > 1 else 'Tapering Obelisk Monolith'} {si + 1}",
                    "masonry_wall",
                    "concrete",
                    2450.0,
                    "#E7E5E4",
                    (0.0, 0.0, ground_z + (3.2 + si * 2.4 if steps > 1 else 14.0)),
                    ((16.0 - si * 2.6, 16.0 - si * 2.6, 2.4) if steps > 1 else (3.6, 3.6, 24.0)),
                    ifc_entity="IfcBuildingElementProxy",
                    profile="stepped_seating_tier" if steps > 1 else "ind_silo_cooling_tower",
                    thickness_m=0.35 if steps == 1 else None,
                    base_diameter_m=3.6 if steps == 1 else None,
                    top_diameter_m=1.8 if steps == 1 else None,
                )
                for si in range(steps)
            ]
        else:
            hall = generate_residential_building(ResidentialBuildingSpec(floors=1, width_m=14.0, depth_m=14.0, floor_height_m=4.2, origin_m=(0.0, 0.0, ground_z + 2.4)))
            extra = list(hall["components"])
        return {
            "project_type": "institutional_civic",
            "system": "institutional_civic",
            "structure_label": label,
            "solved_physics": size_rcc_frame_physics(width_m=18.0, depth_m=18.0, stories=2, floor_height_m=4.5),
            "components": [plinth, *extra],
        }

    if any(k in l_l for k in ("temple", "mosque", "church", "cathedral", "basilica", "gurudwara", "synagogue", "pagoda", "stupa", "monastery", "shrine")):
        sanctuary = generate_timber_long_span_roof(
            LongSpanSpec(roof_type="ribbed_space_dome", span_m=24.0, rise_m=8.5, origin_m=(0.0, 0.0, ground_z))
        )
        podium = _custom_universal_part(
            "sacred-podium-steps",
            f"{label} — Sacred Platform & Entrance Steps",
            "slab",
            "concrete",
            2400.0,
            "#F1F5F9",
            (0.0, 0.0, ground_z + 0.9),
            (26.0, 22.0, 1.8),
            ifc_entity="IfcSlab",
            profile="stepped_seating_tier",
        )
        spire = _custom_universal_part(
            "sacred-spire-tower",
            f"{label} — Sanctuary Spire / Shikhara / Minaret Finial",
            "masonry_wall",
            "masonry",
            2350.0,
            "#F8FAFC",
            (0.0, -9.5, ground_z + 13.0),
            (4.8, 4.8, 22.0),
            ifc_entity="IfcBuildingElementProxy",
            profile="ind_silo_cooling_tower",
            thickness_m=0.35,
            base_diameter_m=4.8,
            top_diameter_m=2.0,
        )
        return {
            "project_type": "institutional_civic",
            "system": "institutional_civic",
            "structure_label": label,
            "components": [*sanctuary["components"], podium, spire],
        }

    floors = int(params.get("floors") or (4 if any(k in l_l for k in ("hospital", "prison", "research", "lab")) else 3))
    base = generate_commercial_office(CommercialOfficeSpec(floors=floors, origin_m=(0.0, 0.0, ground_z)))
    dome_canopy = _custom_universal_part(
        "civic-atrium-canopy",
        f"{label} — Civic Entrance Portico & Glazed Atrium",
        "roof_assembly",
        "steel",
        STEEL_DENSITY_KG_M3,
        "#38BDF8",
        (0.0, -4.5, ground_z + floors * 3.8 + 0.5),
        (14.0, 8.0, 0.8),
        ifc_entity="IfcRoof",
        catalog_id="arch_roofing_waterproof",
        profile="roof_assembly",
    )
    portico_cols = [
        _custom_universal_part(
            f"civic-atrium-col-{ci + 1}",
            f"{label} — Civic Atrium Portico Column {ci + 1}",
            "column",
            "steel",
            STEEL_DENSITY_KG_M3,
            "#64748B",
            (cx, -8.0, ground_z + (floors * 3.8 + 0.1) * 0.5),
            (0.45, 0.45, floors * 3.8 + 0.1),
            ifc_entity="IfcColumn",
            catalog_id="str_steel_hollow_section",
            profile="shs_tube",
        )
        for ci, cx in enumerate((-5.5, 5.5))
    ]
    return {
        **base,
        "project_type": "institutional_civic",
        "system": "institutional_civic",
        "structure_label": label,
        "components": [*base["components"], *portico_cols, dome_canopy],
    }


def _generate_sports_arena_structure(label: str, params: dict[str, Any]) -> dict[str, Any]:
    l_l = label.lower()
    span = float(params.get("span_m") or 42.0)
    ground_z = float(params.get("ground_elevation_m") or 0.0)
    if any(k in l_l for k in ("observation tower", "skydeck", "ferris wheel")):
        shaft_h = float(params.get("height_m") or 65.0)
        footing = _custom_universal_part(
            "rec-tower-footing", f"{label} — Deep Piled Octagonal Mat Footing",
            "footing", "concrete", 2400.0, "#94A3B8", (0.0, 0.0, ground_z - 1.5), (18.0, 18.0, 3.0),
            ifc_entity="IfcFooting", stage="substructure", profile="structural_footing",
        )
        shaft = _custom_universal_part(
            "rec-tower-core", f"{label} — Tapered Reinforced Concrete Observation Shaft",
            "column", "concrete", 2450.0, "#CBD5E1", (0.0, 0.0, ground_z + shaft_h * 0.5), (8.0, 8.0, shaft_h),
            ifc_entity="IfcColumn", profile="ind_silo_cooling_tower",
            thickness_m=0.45, base_diameter_m=8.0, top_diameter_m=4.6,
        )
        pod = _custom_universal_part(
            "rec-skydeck-pod", f"{label} — Cantilevered Skydeck Observation Ring",
            "roof_assembly", "steel", STEEL_DENSITY_KG_M3, "#38BDF8", (0.0, 0.0, ground_z + shaft_h - 4.0), (20.0, 20.0, 4.5),
            ifc_entity="IfcSlab", catalog_id="arch_roofing_waterproof", profile="aviation_apron_slab",
        )
        return {
            "project_type": "sports_recreation",
            "system": "sports_recreation",
            "structure_label": label,
            "solved_physics": size_tower_mast_physics(tower_height_m=shaft_h),
            "components": [footing, shaft, pod],
        }
    if "ski jump" in l_l:
        pylon = _custom_universal_part(
            "ski-jump-tower", f"{label} — Reinforced Jump Inrun Pylon Tower",
            "column", "concrete", 2400.0, "#CBD5E1", (-18.0, 0.0, ground_z + 24.0), (5.0, 6.0, 48.0),
            ifc_entity="IfcColumn", profile="rcc_column",
        )
        inrun = _custom_universal_part(
            "ski-jump-inrun-ramp", f"{label} — Inclined Steel Inrun Truss Ramp",
            "roof_assembly", "steel", STEEL_DENSITY_KG_M3, "#0284C7", (4.0, 0.0, ground_z + 22.0), (46.0, 4.5, 1.8),
            ifc_entity="IfcBeam", catalog_id="hw.plate.structural", profile="steel_plate",
        )
        outrun = _custom_universal_part(
            "ski-landing-hill", f"{label} — Graded Landing Slope & Outrun Tier",
            "slab", "concrete", 2400.0, "#E2E8F0", (38.0, 0.0, ground_z + 1.5), (42.0, 18.0, 3.0),
            ifc_entity="IfcSlab", profile="stepped_seating_tier",
        )
        return {
            "project_type": "sports_recreation",
            "system": "sports_recreation",
            "structure_label": label,
            "solved_physics": size_longspan_physics(span_m=46.0, rise_m=12.0),
            "components": [pylon, inrun, outrun],
        }
    if any(k in l_l for k in ("urban plaza", "public square", "skatepark", "roller coaster")):
        plaza = _custom_universal_part(
            "rec-plaza-apron", f"{label} — Hardscape Public Plaza / Ride Track Slab",
            "slab", "concrete", 2400.0, "#CBD5E1", (0.0, 0.0, ground_z + 0.2), (36.0, 28.0, 0.4),
            ifc_entity="IfcSlab", profile="aviation_apron_slab",
        )
        bowls = [
            _custom_universal_part(
                f"rec-plaza-tier-{bi + 1}", f"{label} — Carved Concrete Bowl / Foundation Pier {bi + 1}",
                "footing", "concrete", 2400.0, "#94A3B8", ((bi - 1.5) * 9.0, 0.0, ground_z + 0.8), (6.0, 10.0, 1.6),
                ifc_entity="IfcFooting", profile="hyd_stilling_basin" if "skate" in l_l else "structural_footing",
            )
            for bi in range(4)
        ]
        return {
            "project_type": "sports_recreation",
            "system": "sports_recreation",
            "structure_label": label,
            "solved_physics": size_rcc_frame_physics(width_m=36.0, depth_m=28.0, stories=1, floor_height_m=4.0),
            "components": [plaza, *bowls],
        }
    if any(k in l_l for k in ("aquarium", "zoo", "clubhouse", "racecourse", "stables")):
        pavilion = generate_commercial_office(CommercialOfficeSpec(floors=2, width_m=24.0, depth_m=16.0, origin_m=(0.0, 0.0, ground_z)))
        tank_or_stand = _custom_universal_part(
            "rec-feature-basin", f"{label} — Habitat Basin / Grandstand Tier",
            "slab", "concrete", 2400.0, "#38BDF8" if "aquarium" in l_l else "#CBD5E1",
            (12.0, 25.0, ground_z + 2.0), (24.0, 10.0, 4.4),
            ifc_entity="IfcSlab",
            profile="hyd_stilling_basin" if "aquarium" in l_l or "zoo" in l_l else "stepped_seating_tier",
            grounded_support=True,
        )
        return {
            "project_type": "sports_recreation",
            "system": "sports_recreation",
            "structure_label": label,
            "components": [*pavilion["components"], tank_or_stand],
        }

    roof = generate_timber_long_span_roof(
        LongSpanSpec(roof_type="ribbed_space_dome", span_m=span, rise_m=span * 0.22, origin_m=(-span * 0.5, -12.0, ground_z))
    )
    tiers = []
    tier_bents = []
    bowl_offsets = (-span * 0.30, -span * 0.22, span * 0.22, span * 0.30)
    for i, ty in enumerate(bowl_offsets):
        tier_rank = 1 if abs(ty) > span * 0.25 else 0
        tz = ground_z + 2.4 + tier_rank * 2.2
        tiers.append(
            _custom_universal_part(
                f"arena-bowl-tier-{i + 1}",
                f"{label} — Spectator Seating Bowl Tier {i + 1}",
                "slab",
                "concrete",
                2400.0,
                "#CBD5E1",
                (0.0, ty, tz),
                (span * 0.54, 3.0, 0.6),
                ifc_entity="IfcSlab",
                profile="stepped_seating_tier",
            )
        )
        for bx in (-span * 0.22, span * 0.22):
            bent_bot = ground_z - 0.20
            col_h = max(0.6, tz - 0.25 - bent_bot)
            tier_bents.append(
                _custom_universal_part(
                    f"arena-bowl-bent-{i + 1}-{'l' if bx < 0 else 'r'}",
                    f"{label} — Seating Tier Support Raker Bent {i + 1}",
                    "column",
                    "concrete",
                    2400.0,
                    "#94A3B8",
                    (bx, ty, bent_bot + col_h * 0.5),
                    (0.55, 0.55, col_h),
                    ifc_entity="IfcColumn",
                    profile="rcc_column",
                    grounded_support=True,
                )
            )
    pitch = _custom_universal_part(
        "arena-field-pad",
        f"{label} — Athletic / Court Playing Slab",
        "floor_finish",
        "polymer",
        1300.0,
        "#16A34A",
        (0.0, 0.0, ground_z + 0.15),
        (span * 0.48, span * 0.32, 0.25),
        ifc_entity="IfcSlab",
        profile="sports_pitch_slab",
    )
    return {
        "project_type": "sports_recreation",
        "system": "sports_recreation",
        "structure_label": label,
        "solved_physics": roof.get("solved_physics") or size_longspan_physics(span_m=span, rise_m=span * 0.22),
        "components": [*roof["components"], *tier_bents, *tiers, pitch],
    }


class IndoorSportsArenaSpec(BaseModel):
    span_m: float = Field(default=42.0, gt=6.0, le=50.0)


def generate_indoor_sports_arena(spec: IndoorSportsArenaSpec) -> dict[str, Any]:
    return _generate_sports_arena_structure("Indoor sports arena", {"span_m": spec.span_m})


def generate_civic_hall(spec: CommercialOfficeSpec) -> dict[str, Any]:
    office = generate_commercial_office(spec)
    port_z = max(2.8, spec.floor_height_m - 0.55)
    col_h = max(2.2, port_z - 0.14)
    entrance = _custom_universal_part(
        "civic-portico", "Municipal hall entrance portico", "roof_assembly", "steel", STEEL_DENSITY_KG_M3, "#38BDF8",
        (spec.width_m * 0.5, -1.75, port_z), (spec.width_m * 0.5, 3.0, 0.25),
        ifc_entity="IfcRoof", catalog_id="arch_roofing_waterproof", profile="roof_assembly",
    )
    portico_cols = [
        _custom_universal_part(
            f"civic-portico-col-{ci + 1}", f"Municipal hall portico column {ci + 1}",
            "column", "steel", STEEL_DENSITY_KG_M3, "#64748B",
            (cx, -2.7, col_h * 0.5), (0.35, 0.35, col_h),
            ifc_entity="IfcColumn", catalog_id="str_steel_hollow_section", profile="shs_tube",
        )
        for ci, cx in enumerate((spec.width_m * 0.30, spec.width_m * 0.70))
    ]
    return {**office, "components": [*office["components"], *portico_cols, entrance]}


def _generate_agricultural_landscape_structure(label: str, params: dict[str, Any]) -> dict[str, Any]:
    l_l = label.lower()
    ground_z = float(params.get("ground_elevation_m") or 0.0)
    if any(k in l_l for k in ("silo", "grain", "storage")):
        res = generate_industrial_project(IndustrialProjectSpec(form="silo_tank_farm", origin_m=(0.0, 0.0, ground_z)))
        return {**res, "project_type": "agricultural_landscape", "structure_label": label}
    if any(k in l_l for k in ("canal", "irrigation canal", "pond", "basin")):
        res = generate_dam_hydraulic_project(DamHydraulicSpec(form="canal_lock", origin_m=(0.0, 0.0, ground_z)))
        return {**res, "project_type": "agricultural_landscape", "structure_label": label}
    if any(k in l_l for k in ("farm access road", "pathways", "trails")):
        res = generate_road_corridor(
            RoadCorridorSpec(
                road_form="unpaved_haul" if "farm" in l_l else "cycle_ped_path",
                carriageway_width_m=4.5,
                lanes=1,
                include_gantries_and_barriers=False,
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(params, None, float(params.get("length_m") or 120.0), 0.12),
                    curve_radius_m=150.0,
                    grade_pct=1.5,
                    superelevation_pct=2.0,
                    station_interval_m=20.0,
                    start_elevation_m=ground_z + 0.3,
                    ground_elevation_m=ground_z,
                ),
            )
        )
        return {**res, "project_type": "agricultural_landscape", "structure_label": label}
    if any(k in l_l for k in ("fountain", "reflecting pool", "water feature")):
        basin = _custom_universal_part(
            "land-fountain-basin", f"{label} — Waterproofed Reflecting Pool & Basin",
            "slab", "concrete", 2400.0, "#0EA5E9", (0.0, 0.0, ground_z + 0.45), (16.0, 12.0, 0.9),
            ifc_entity="IfcSlab", profile="hyd_stilling_basin",
        )
        tiered_core = _custom_universal_part(
            "land-fountain-tier", f"{label} — Stepped Fountain Cascade Core",
            "slab", "concrete", 2400.0, "#E2E8F0", (0.0, 0.0, ground_z + 1.6), (5.0, 5.0, 1.4),
            ifc_entity="IfcSlab", profile="stepped_seating_tier",
        )
        plaza = _custom_universal_part(
            "land-fountain-plaza", f"{label} — Granite Plaza Deck Surround",
            "slab", "concrete", 2400.0, "#CBD5E1", (0.0, 0.0, ground_z - 0.15), (24.0, 20.0, 0.3),
            ifc_entity="IfcSlab", profile="aviation_apron_slab",
        )
        return {
            "project_type": "agricultural_landscape",
            "system": "agricultural_landscape",
            "structure_label": label,
            "solved_physics": size_industrial_physics(form="water_basin", span_m=16.0),
            "components": [plaza, basin, tiered_core],
        }
    if "pump house" in l_l:
        pad = _custom_universal_part(
            "ag-pump-pad", f"{label} — Irrigation Pump Sump & Slab Foundation",
            "footing", "concrete", 2400.0, "#94A3B8", (0.0, 0.0, ground_z - 0.4), (7.0, 5.0, 0.8),
            ifc_entity="IfcFooting", stage="substructure", profile="structural_footing",
        )
        cols = [
            _custom_universal_part(
                f"ag-pump-col-{i + 1}", f"{label} — Corner RC Frame Column {i + 1}",
                "column", "concrete", 2500.0, "#CBD5E1", (px, py, ground_z + 1.6), (0.30, 0.30, 3.2),
                ifc_entity="IfcColumn", profile="rcc_column",
            )
            for i, (px, py) in enumerate([(-3.0, -2.1), (3.0, -2.1), (-3.0, 2.1), (3.0, 2.1)])
        ]
        walls = _custom_universal_part(
            "ag-pump-enclosure", f"{label} — Masonry Pump House Shelter",
            "masonry_wall", "masonry", 1950.0, "#E7E5E4", (0.0, 0.0, ground_z + 1.575), (5.65, 3.85, 3.15),
            ifc_entity="IfcWall", profile="masonry_wall",
        )
        roof = _custom_universal_part(
            "ag-pump-roof", f"{label} — Overhanging Pump House Roof",
            "roof_assembly", "concrete", 2400.0, "#64748B", (0.0, 0.0, ground_z + 3.325), (6.8, 5.0, 0.25),
            ifc_entity="IfcRoof", profile="roof_assembly",
        )
        return {
            "project_type": "agricultural_landscape",
            "system": "agricultural_landscape",
            "structure_label": label,
            "solved_physics": size_rcc_frame_physics(width_m=6.0, depth_m=4.2, stories=1, floor_height_m=3.2),
            "components": [pad, *cols, walls, roof],
        }
    if any(k in l_l for k in ("pergola", "gazebo", "shade pavilion")):
        posts = [
            _custom_universal_part(
                f"land-pergola-post-{i + 1}", f"{label} — Pavilion Column & Pad {i + 1}",
                "column", "timber", 650.0, "#92400E", (px, py, ground_z + 1.7), (0.3, 0.3, 3.4),
                ifc_entity="IfcColumn", profile="rcc_column",
            )
            for i, (px, py) in enumerate([(-3.5, -2.5), (3.5, -2.5), (-3.5, 2.5), (3.5, 2.5)])
        ]
        trellis = _custom_universal_part(
            "land-pergola-roof", f"{label} — Louvered Shade Pavilion Canopy",
            "roof_assembly", "timber", 650.0, "#B45309", (0.0, 0.0, ground_z + 3.6), (8.2, 6.2, 0.35),
            ifc_entity="IfcRoof", profile="roof_assembly",
        )
        deck = _custom_universal_part(
            "land-pergola-deck", f"{label} — Stone / Timber Garden Deck Footing",
            "footing", "concrete", 2400.0, "#D6D3D1", (0.0, 0.0, ground_z - 0.15), (8.4, 6.4, 0.3),
            ifc_entity="IfcFooting", stage="substructure", profile="structural_footing",
        )
        return {
            "project_type": "agricultural_landscape",
            "system": "agricultural_landscape",
            "structure_label": label,
            "solved_physics": size_peb_portal_physics(span_m=8.0, bay_spacing_m=5.0, eave_height_m=3.6),
            "components": [deck, *posts, trellis],
        }
    if any(k in l_l for k in ("boundary", "compound wall", "perimeter security", "gatehouse")):
        footing = _custom_universal_part(
            "site-compound-footing", f"{label} — Continuous Strip Wall Footing",
            "footing", "concrete", 2400.0, "#94A3B8", (0.0, 0.0, ground_z - 0.4), (32.0, 0.9, 0.8),
            ifc_entity="IfcFooting", stage="substructure", profile="structural_footing",
        )
        wall = _custom_universal_part(
            "site-compound-wall-n", f"{label} — Reinforced Boundary / Compound Wall",
            "masonry_wall", "masonry", 1950.0, "#D6D3D1", (0.0, 0.0, ground_z + 1.3), (30.0, 0.30, 2.6),
            ifc_entity="IfcWall", catalog_id="arch_masonry_cavity_wall", profile="masonry_wall",
        )
        gatehouse = _custom_universal_part(
            "site-gatehouse-booth", f"{label} — Guard Gatehouse & Entry Barrier",
            "door_assembly", "steel", STEEL_DENSITY_KG_M3, "#475569", (-12.0, -2.5, ground_z + 1.5), (3.8, 3.2, 3.0),
            ifc_entity="IfcBuildingElementProxy", catalog_id="arch_door_assembly", profile="roof_assembly",
        )
        return {
            "project_type": "agricultural_landscape",
            "system": "agricultural_landscape",
            "structure_label": label,
            "solved_physics": size_retaining_wall_physics(retained_height_m=2.6, base_width_m=1.4, stem_thickness_m=0.30),
            "components": [footing, wall, gatehouse],
        }
    # Default: agricultural PEB greenhouse / barn + site perimeter wall & entrance gate (COMP-C11)
    peb = generate_steel_peb_shed(PebShedSpec(span_m=18.0, bays=4, origin_m=(0.0, 0.0, ground_z)))
    wall_footing = _custom_universal_part(
        "site-compound-footing",
        f"{label} — Perimeter Compound Wall Strip Footing",
        "footing",
        "concrete",
        2400.0,
        "#94A3B8",
        (9.0, -14.0, ground_z - 0.35),
        (27.0, 0.85, 0.70),
        ifc_entity="IfcFooting",
        stage="substructure",
        profile="structural_footing",
    )
    wall_w = _custom_universal_part(
        "site-compound-wall-w",
        f"{label} — Perimeter Compound Wall West Wing (COMP-C11-001)",
        "masonry_wall",
        "masonry",
        1950.0,
        "#D6D3D1",
        (1.0, -14.0, ground_z + 1.2),
        (10.0, 0.25, 2.4),
        ifc_entity="IfcWall",
        catalog_id="arch_masonry_cavity_wall",
        profile="masonry_wall",
    )
    wall_e = _custom_universal_part(
        "site-compound-wall-e",
        f"{label} — Perimeter Compound Wall East Wing (COMP-C11-001)",
        "masonry_wall",
        "masonry",
        1950.0,
        "#D6D3D1",
        (17.0, -14.0, ground_z + 1.2),
        (10.0, 0.25, 2.4),
        ifc_entity="IfcWall",
        catalog_id="arch_masonry_cavity_wall",
        profile="masonry_wall",
    )
    gate = _custom_universal_part(
        "site-entrance-gate",
        f"{label} — Automated Sliding Entrance Gate & Pergola",
        "door_assembly",
        "steel",
        STEEL_DENSITY_KG_M3,
        "#475569",
        (9.0, -14.0, ground_z + 1.1),
        (5.5, 0.15, 2.2),
        ifc_entity="IfcDoor",
        catalog_id="arch_door_assembly",
        profile="steel_plate",
    )
    return {
        "project_type": "agricultural_landscape",
        "system": "agricultural_landscape",
        "structure_label": label,
        "solved_physics": peb.get("solved_physics"),
        "components": [*peb["components"], wall_footing, wall_w, wall_e, gate],
    }


def _generate_emergency_specialized_structure(label: str, params: dict[str, Any]) -> dict[str, Any]:
    l_l = label.lower()
    ground_z = float(params.get("ground_elevation_m") or 0.0)
    if "helipad" in l_l or "medical" in l_l:
        align = ParametricAlignmentSpec(waypoints_xy=[(0.0, 0.0), (50.0, 0.0)], ground_elevation_m=ground_z, start_elevation_m=ground_z)
        heli = generate_aviation_facility(AviationSpec(facility_form="helipad", alignment=align))
        return {**heli, "project_type": "emergency_specialized", "structure_label": label}
    if any(k in l_l for k in ("radome", "observatory dome", "radar dome")):
        align = ParametricAlignmentSpec(waypoints_xy=[(0.0, 0.0), (60.0, 0.0)], ground_elevation_m=ground_z, start_elevation_m=ground_z)
        rad = generate_aviation_facility(AviationSpec(facility_form="hangar_atc", alignment=align))
        return {**rad, "project_type": "emergency_specialized", "structure_label": label}
    if "tsunami" in l_l:
        stilts = [
            _custom_universal_part(
                f"emg-tsunami-col-{idx + 1}", f"{label} — Hydrodynamic Sacrificial Pier Column {idx + 1}",
                "column", "concrete", 2450.0, "#94A3B8", (cx, cy, ground_z + 4.5), (0.85, 0.85, 9.0),
                ifc_entity="IfcColumn", profile="rcc_column",
            )
            for idx, (cx, cy) in enumerate([(-6.0, -5.0), (0.0, -5.0), (6.0, -5.0), (-6.0, 5.0), (0.0, 5.0), (6.0, 5.0)])
        ]
        deck = _custom_universal_part(
            "emg-tsunami-deck", f"{label} — Elevated Tsunami Evacuation Refuge Deck",
            "slab", "concrete", 2450.0, "#E2E8F0", (0.0, 0.0, ground_z + 9.4), (16.0, 14.0, 0.6),
            ifc_entity="IfcSlab", profile="aviation_apron_slab",
        )
        stairs = _custom_universal_part(
            "emg-tsunami-stairs", f"{label} — High-Capacity Exterior Escape Ramps",
            "slab", "concrete", 2450.0, "#CBD5E1", (-10.0, 0.0, ground_z + 4.8), (6.0, 4.0, 9.0),
            ifc_entity="IfcStair", profile="stepped_seating_tier",
        )
        return {
            "project_type": "emergency_specialized",
            "system": "emergency_specialized",
            "structure_label": label,
            "solved_physics": size_rcc_frame_physics(width_m=16.0, depth_m=14.0, stories=1, floor_height_m=9.4),
            "components": [*stilts, deck, stairs],
        }
    if "seismic base-isolation" in l_l or "base-isolation" in l_l:
        sub_mat = _custom_universal_part(
            "emg-iso-submat", f"{label} — Substructure Foundation Pedestal Mat",
            "footing", "concrete", 2400.0, "#94A3B8", (0.0, 0.0, ground_z - 0.6), (22.0, 18.0, 1.2),
            ifc_entity="IfcFooting", stage="substructure", profile="structural_footing",
        )
        isolators = [
            _custom_universal_part(
                f"emg-lrb-isolator-{idx + 1}", f"{label} — Lead-Rubber / Friction Pendulum Isolator {idx + 1}",
                "bearing", "steel", STEEL_DENSITY_KG_M3, "#F59E0B", (ix, iy, ground_z + 0.35), (1.1, 1.1, 0.7),
                ifc_entity="IfcMechanicalFastener", stage="substructure", catalog_id="tr.bridge.pier_hammerhead", profile="bridge_bearing",
            )
            for idx, (ix, iy) in enumerate([(-7.0, -5.5), (0.0, -5.5), (7.0, -5.5), (-7.0, 5.5), (0.0, 5.5), (7.0, 5.5)])
        ]
        diaphragm = _custom_universal_part(
            "emg-iso-diaphragm", f"{label} — Isolated Transfer Slab & Moated Perimeter",
            "slab", "concrete", 2400.0, "#CBD5E1", (0.0, 0.0, ground_z + 1.0), (20.0, 16.0, 0.6),
            ifc_entity="IfcSlab", profile="aviation_apron_slab",
        )
        return {
            "project_type": "emergency_specialized",
            "system": "emergency_specialized",
            "structure_label": label,
            "solved_physics": size_rcc_frame_physics(width_m=20.0, depth_m=16.0, stories=2, floor_height_m=4.0, seismic_zone="IV"),
            "components": [sub_mat, *isolators, diaphragm],
        }
    if any(k in l_l for k in ("wind tunnel", "anechoic", "reverberation")):
        tun = generate_tunnel_assembly(
            TunnelSpec(
                tunnel_form="cut_and_cover",
                outer_diameter_m=10.0,
                lining_thickness_m=0.45,
                overburden_depth_m=4.0,
                include_shaft_and_portals=False,
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=[(0.0, 0.0), (36.0, 0.0)],
                    grade_pct=0.0,
                    station_interval_m=12.0,
                    start_elevation_m=ground_z + 5.0,
                    ground_elevation_m=ground_z,
                ),
            )
        )
        shield = _custom_universal_part(
            "emg-acoustic-shield", f"{label} — Double-Leaf Acoustic / Pressure Barrier Wall",
            "masonry_wall", "concrete", 2500.0, "#64748B", (0.0, 8.5, ground_z + 4.5), (32.0, 0.85, 9.0),
            ifc_entity="IfcWall", catalog_id="str_rcc_core_stair", profile="blast_shield_wall",
        )
        return {
            "project_type": "emergency_specialized",
            "system": "emergency_specialized",
            "structure_label": label,
            "solved_physics": tun.get("solved_physics"),
            "components": [*tun["components"], shield],
        }
    if any(k in l_l for k in ("watchtower", "tower", "observation", "fortification", "citadel", "bastion")):
        wall = _custom_universal_part(
            "emg-bastion-curtain", f"{label} — Battered Curtain Wall / Citadel Parapet",
            "masonry_wall", "concrete", 2450.0, "#78716C", (0.0, -5.0, ground_z + 4.0), (24.0, 1.4, 8.0),
            ifc_entity="IfcWall", catalog_id="str_rcc_core_stair", profile="blast_shield_wall",
        )
        turret = _custom_universal_part(
            "emg-watch-turret", f"{label} — Elevated Guard Watchtower Turret",
            "column", "concrete", 2450.0, "#A8A29E", (0.0, 0.0, ground_z + 10.0), (5.5, 5.5, 20.0),
            ifc_entity="IfcColumn", profile="rcc_column",
        )
        return {
            "project_type": "emergency_specialized",
            "system": "emergency_specialized",
            "structure_label": label,
            "solved_physics": size_tower_mast_physics(tower_height_m=20.0),
            "components": [wall, turret],
        }
    # Default: blast/seismic-hardened thick RC bunker / fire station assembly
    bldg = generate_residential_building(ResidentialBuildingSpec(floors=2, origin_m=(0.0, 0.0, ground_z)))
    blast_w = float(params.get("width_m") or 14.0)
    blast_h = float(params.get("height_m") or 6.0)
    blast_footing = _custom_universal_part(
        "emg-blast-wall-footing",
        f"{label} — Hardened Blast Wall Continuous Strip Footing",
        "footing",
        "concrete",
        2400.0,
        "#94A3B8",
        (blast_w * 0.5, -7.2, ground_z - 0.4),
        (blast_w + 1.2, 1.4, 0.8),
        ifc_entity="IfcFooting",
        stage="substructure",
        profile="structural_footing",
    )
    blast_wall = _custom_universal_part(
        "emg-blast-wall-core",
        f"{label} — Hardened Blast/Shield Concrete Enclosure Wall",
        "masonry_wall",
        "concrete",
        2500.0,
        "#64748B",
        (blast_w * 0.5, -7.2, ground_z + blast_h * 0.5),
        (blast_w, 0.65, blast_h),
        ifc_entity="IfcWall",
        catalog_id="str_rcc_core_stair",
        profile="blast_shield_wall",
    )
    return {
        "project_type": "emergency_specialized",
        "system": "emergency_specialized",
        "structure_label": label,
        "solved_physics": bldg.get("solved_physics"),
        "components": [*bldg["components"], blast_footing, blast_wall],
    }


@lru_cache(maxsize=1)
def build_master_structure_catalog() -> dict[str, Any]:
    reg = load_coverage_registry()
    entries = [e for e in reg.get("entries", []) if e.get("source_document") == "master_structures"]
    categories_map: dict[int, dict[str, Any]] = {}
    items: list[dict[str, Any]] = []
    for e in entries:
        cnum = int(e.get("category_number") or 1)
        ctitle = str(e.get("category_title") or "General")
        categories_map.setdefault(cnum, {"category_number": cnum, "title": ctitle, "count": 0})
        categories_map[cnum]["count"] += 1
        items.append(
            {
                "registry_id": e["registry_id"],
                "category_number": cnum,
                "category_title": ctitle,
                "label": e["raw_label"],
                "canonical_name": e["canonical_name"],
                "sub_heading": e.get("sub_heading"),
                "discipline": e.get("discipline", "STR"),
                "implementation_status": "implemented_generator" if e.get("implementation_status") != "duplicated_alias" else "duplicated_alias",
                "duplicate_of": e.get("duplicate_of"),
            }
        )
    return {
        "schema_version": "1.0.0",
        "plan": "PLAN_10",
        "total_entries": len(items),
        "categories": [categories_map[k] for k in sorted(categories_map)],
        "items": items,
    }


def list_master_structures(*, category_number: int | None = None, query: str = "", limit: int = 100) -> dict[str, Any]:
    cat = build_master_structure_catalog()
    q = query.strip().lower()
    matched = [
        it
        for it in cat["items"]
        if (category_number is None or it["category_number"] == category_number)
        and (
            not q
            or q in it["label"].lower()
            or q in it["registry_id"].lower()
            or q in it["category_title"].lower()
            or q in (it.get("sub_heading") or "").lower()
        )
    ]
    return {
        "categories": cat["categories"],
        "total_matched": len(matched),
        "items": matched[:limit],
    }


def _extract_ground_elev_m(cfg: dict[str, Any], site_ctx: dict[str, Any] | None) -> float:
    for key in ("ground_elevation_m", "ground_elev_m", "elevation_m"):
        if cfg.get(key) is not None:
            return float(cfg[key])
    if site_ctx:
        if site_ctx.get("ground_elevation_m") is not None:
            return float(site_ctx["ground_elevation_m"])
        elev = site_ctx.get("elevation_stats") or {}
        if elev.get("min_m") is not None:
            return float(elev["min_m"])
    return 0.0


def _resolve_waypoints(cfg: dict[str, Any], site_ctx: dict[str, Any] | None, total_len_m: float, offset_y_frac: float = 0.12) -> list[tuple[float, float]]:
    raw = cfg.get("waypoints_xy") or cfg.get("alignment_waypoints_xy") or (site_ctx or {}).get("alignment_waypoints_xy")
    if isinstance(raw, list) and len(raw) >= 2:
        return [(float(pt[0]), float(pt[1])) for pt in raw]
    return [
        (0.0, 0.0),
        (round(total_len_m * 0.5, 2), 0.0),
        (round(total_len_m, 2), round(total_len_m * offset_y_frac, 2)),
    ]


def generate_master_structure(
    registry_id: str,
    params: dict[str, Any] | None = None,
    *,
    site_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate the characteristic 3D BIM assembly for ANY of the 476 Master List entries."""
    cfg = dict(params or {})
    ctx = dict(site_context or {})
    ground_z = _extract_ground_elev_m(cfg, ctx)
    cat = build_master_structure_catalog()
    entry = next((it for it in cat["items"] if it["registry_id"] == registry_id), None)
    if entry is None:
        raise ValueError(f"Unknown Master Structure registry_id: {registry_id}")

    cnum = entry["category_number"]
    lbl = entry["label"]
    l_l = lbl.lower()

    if has_verified_facility_builder(registry_id):
        builder = get_verified_facility_builder(registry_id)
        assert builder is not None
        vf_params = dict(cfg)
        vf_params.setdefault("ground_elevation_m", ground_z)
        if ctx:
            if ctx.get("soil_bearing_kpa") is not None and vf_params.get("soil_bearing_kpa") is None:
                vf_params["soil_bearing_kpa"] = float(ctx["soil_bearing_kpa"])
                vf_params.setdefault("soil_bearing_source", "SITE_DATA")
            if ctx.get("wind_speed_ms") is not None and vf_params.get("wind_speed_ms") is None:
                vf_params["wind_speed_ms"] = float(ctx["wind_speed_ms"])
                vf_params.setdefault("wind_speed_source", "SITE_DATA")
            if ctx.get("seismic_zone") and vf_params.get("seismic_zone") is None:
                vf_params["seismic_zone"] = str(ctx["seismic_zone"])
                vf_params.setdefault("seismic_source", "SITE_DATA")
            if ctx.get("location_name") and not vf_params.get("site_location"):
                vf_params["site_location"] = str(ctx["location_name"])
        vf_res = builder(vf_params)
        doc_dict = dict(vf_res.document)
        gov_dict = vf_res.governance.model_dump(mode="json")
        iv_dict = vf_res.independent_verification.model_dump(mode="json")
        comp_dict = vf_res.completeness_report.model_dump(mode="json")
        cov_list = [rec.model_dump(mode="json") for rec in vf_res.code_coverage]
        da_dict = vf_res.dual_audience_report.model_dump(mode="json")
        sm_dict = vf_res.solver_meta.model_dump(mode="json")
        stages_list = [st.model_dump(mode="json") for st in vf_res.construction_stages]
        audit_list = [au.model_dump(mode="json") for au in vf_res.audit_trail]
        out = {
            "project_type": doc_dict.get("project_type") or "building",
            "system": vf_res.structure_type,
            "master_structure_id": registry_id,
            "structure_label": lbl,
            "category_number": cnum,
            "category_title": entry["category_title"],
            "components": vf_res.components,
            "document": doc_dict,
            "solved_physics": vf_res.solved_physics,
            "governance": gov_dict,
            "audit_trail": audit_list,
            "independent_verification": iv_dict,
            "completeness_report": comp_dict,
            "code_coverage": cov_list,
            "readiness_state": vf_res.readiness_state,
            "dual_audience_report": da_dict,
            "solver_meta": sm_dict,
            "cost_summary": vf_res.cost_summary,
            "construction_stages": stages_list,
            "expected_assembly_spec": vf_res.expected_assembly_spec,
            "metadata": doc_dict.get("metadata") or {},
        }
        if ctx:
            out["site_context"] = ctx
        return out

    if cnum == 1:
        r_form = (
            cfg.get("residential_form")
            or (
                "stilt_house" if "stilt" in l_l
                else "earth_sheltered" if ("earth-sheltered" in l_l or "underground house" in l_l)
                else "floating_house" if "floating house" in l_l
                else "courtyard_vernacular" if any(k in l_l for k in ("vernacular", "haveli", "wada", "earthbag", "adobe"))
                else "standard"
            )
        )
        floors = int(cfg.get("floors") or (6 if any(k in l_l for k in ("high-rise", "tower", "apartment", "condominium")) else 2))
        b_kw: dict[str, Any] = {"floors": floors, "origin_m": (0.0, 0.0, ground_z), "residential_form": r_form}
        if cfg.get("width_m") is not None:
            b_kw["width_m"] = float(cfg["width_m"])
        if cfg.get("depth_m") is not None:
            b_kw["depth_m"] = float(cfg["depth_m"])
        if cfg.get("floor_height_m") is not None:
            b_kw["floor_height_m"] = float(cfg["floor_height_m"])
        out = generate_residential_building(ResidentialBuildingSpec(**b_kw))
    elif cnum == 2:
        if any(k in l_l for k in ("mlcp", "parking garage", "parking tower", "ev charging", "service station", "fuel station")):
            g_form = (
                "automated_tower" if "automated" in l_l
                else ("ev_plaza_canopy" if any(k in l_l for k in ("ev charging", "fuel", "service station")) else "mlcp_ramp")
            )
            floors = int(cfg.get("floors") or (6 if g_form == "automated_tower" else (1 if g_form == "ev_plaza_canopy" else 4)))
            p_kw: dict[str, Any] = {"floors": floors, "garage_form": g_form, "origin_m": (0.0, 0.0, ground_z)}
            if cfg.get("width_m") is not None:
                p_kw["width_m"] = float(cfg["width_m"])
            if cfg.get("depth_m") is not None:
                p_kw["depth_m"] = float(cfg["depth_m"])
            out = generate_parking_or_canopy(ParkingGarageSpec(**p_kw))
        else:
            floors = int(cfg.get("floors") or (6 if any(k in l_l for k in ("skyscraper", "tower", "hotel", "office")) else 3))
            c_kw: dict[str, Any] = {"floors": floors, "origin_m": (0.0, 0.0, ground_z)}
            if cfg.get("width_m") is not None:
                c_kw["width_m"] = float(cfg["width_m"])
            if cfg.get("depth_m") is not None:
                c_kw["depth_m"] = float(cfg["depth_m"])
            if cfg.get("floor_height_m") is not None:
                c_kw["floor_height_m"] = float(cfg["floor_height_m"])
            out = generate_commercial_office(CommercialOfficeSpec(**c_kw))
    elif cnum == 3:
        out = _generate_institutional_civic_structure(lbl, {**cfg, "ground_elevation_m": ground_z})
    elif cnum == 4:
        out = _generate_sports_arena_structure(lbl, {**cfg, "ground_elevation_m": ground_z})
    elif cnum == 5:
        if "horton" in l_l or "spherical" in l_l:
            out = generate_industrial_project(IndustrialProjectSpec(form="horton_sphere", origin_m=(0.0, 0.0, ground_z)))
        elif "data center" in l_l or "hyperscale" in l_l:
            out = generate_industrial_project(IndustrialProjectSpec(form="hyperscale_data_center", origin_m=(0.0, 0.0, ground_z)))
        elif any(k in l_l for k in ("silo", "tank")):
            out = generate_industrial_project(IndustrialProjectSpec(form="silo_tank_farm", origin_m=(0.0, 0.0, ground_z)))
        elif any(k in l_l for k in ("chimney", "cooling", "flare")):
            out = generate_industrial_project(IndustrialProjectSpec(form="chimney_cooling_tower", origin_m=(0.0, 0.0, ground_z)))
        elif any(k in l_l for k in ("pipe rack", "conveyor")):
            out = generate_industrial_project(IndustrialProjectSpec(form="pipe_rack_conveyor", origin_m=(0.0, 0.0, ground_z)))
        elif any(k in l_l for k in ("crane", "foundry", "heavy", "factory")):
            out = generate_industrial_project(IndustrialProjectSpec(form="factory_crane_bay", origin_m=(0.0, 0.0, ground_z)))
        else:
            peb_span = float(cfg["span_m"]) if cfg.get("span_m") is not None else 24.0
            bay_sp = float(cfg["bay_spacing_m"]) if cfg.get("bay_spacing_m") is not None else 6.0
            bays = int(cfg["bays"]) if cfg.get("bays") is not None else (
                max(2, round(float(cfg["length_m"]) / bay_sp)) if cfg.get("length_m") is not None else 5
            )
            eave_raw = cfg.get("height_m") if cfg.get("height_m") is not None else cfg.get("eave_height_m")
            eave_h = float(eave_raw) if eave_raw is not None else 7.5
            ridge_h = float(cfg["ridge_height_m"]) if cfg.get("ridge_height_m") is not None else round(eave_h + peb_span * 0.12, 3)
            try:
                out = generate_steel_peb_shed(
                    PebShedSpec(
                        span_m=peb_span,
                        bays=bays,
                        bay_spacing_m=bay_sp,
                        eave_height_m=eave_h,
                        ridge_height_m=ridge_h,
                        origin_m=(0.0, 0.0, ground_z),
                    )
                )
            except ValidationError as exc:
                raise DimensionOutOfEnvelopeError("PEB shed dimensions exceed envelope.", details={"violations": exc.errors()}) from exc
    elif cnum == 6:
        form = (
            "transporter" if "transporter" in l_l
            else "cable_stayed" if "cable-stayed" in l_l or "cable stayed" in l_l
            else "suspension" if "suspension" in l_l
            else "box_girder" if "box" in l_l
            else "arch" if "arch" in l_l
            else "truss" if "truss" in l_l
            else "cantilever" if "cantilever" in l_l
            else "viaduct" if any(k in l_l for k in ("viaduct", "flyover", "overpass"))
            else "pedestrian" if "pedestrian" in l_l
            else "movable" if any(k in l_l for k in ("bascule", "swing", "lift bridge", "movable"))
            else "floating" if "floating" in l_l or "pontoon" in l_l
            else "utility_crossing" if any(k in l_l for k in ("pipe", "aqueduct", "culvert"))
            else "psc_i_girder"
        )
        span_len = float(cfg.get("span_length_m") or cfg.get("span_m") or 30.0)
        num_spans = int(cfg.get("num_spans") or (max(2, round(float(cfg["length_m"]) / span_len)) if cfg.get("length_m") else (3 if form in ("cable_stayed", "suspension") else 4)))
        total_len = float(cfg.get("length_m") or (span_len * num_spans))
        deck_w = float(cfg.get("deck_width_m") or cfg.get("width_m") or (4.5 if form == "pedestrian" else 12.5))
        deck_d = float(cfg.get("deck_depth_m") or cfg.get("girder_depth_m") or max(1.2, span_len * 0.045))
        clear_m = float(cfg.get("vertical_clearance_m") or cfg.get("clearance_m") or cfg.get("height_m") or 6.0)
        out = generate_bridge_assembly(
            BridgeSpec(
                bridge_form=form,  # type: ignore[arg-type]
                deck_width_m=deck_w,
                deck_depth_m=deck_d,
                span_length_m=span_len,
                vertical_clearance_m=clear_m,
                **({"soil_bearing_kpa": float(cfg["soil_bearing_kpa"])} if cfg.get("soil_bearing_kpa") is not None else {}),
                **({"wind_speed_ms": float(cfg["wind_speed_ms"])} if cfg.get("wind_speed_ms") is not None else {}),
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(cfg, ctx, total_len, 0.10),
                    curve_radius_m=float(cfg.get("curve_radius_m") or 420.0),
                    grade_pct=float(cfg.get("grade_pct") or 1.5),
                    start_elevation_m=ground_z + clear_m + deck_d * 0.6,
                    ground_elevation_m=ground_z,
                    station_interval_m=min(span_len, 30.0),
                ),
            )
        )
    elif cnum == 7:
        form = (
            "toll_weigh_plaza" if any(k in l_l for k in ("toll", "weighbridge", "weigh station"))
            else "bus_truck_terminal" if any(k in l_l for k in ("bus terminal", "bus depot", "truck terminal", "freight park", "rest area", "wayside amenity"))
            else "barrier_noise_wall" if any(k in l_l for k in ("crash barrier", "guardrail", "median barrier", "noise barrier", "acoustic wall"))
            else "signage_mast_gantry" if any(k in l_l for k in ("signage gantry", "streetlight", "signal mast"))
            else "cycle_ped_path" if any(k in l_l for k in ("cycle", "bikeway", "sidewalk", "footpath", "boardwalk", "promenade"))
            else "unpaved_haul" if any(k in l_l for k in ("rural", "village", "gravel", "unpaved", "haul"))
            else "roundabout" if "roundabout" in l_l
            else "interchange" if any(k in l_l for k in ("interchange", "ramp", "cloverleaf"))
            else "intersection" if "intersection" in l_l or "junction" in l_l
            else "rigid_pqc" if "concrete" in l_l or "pqc" in l_l
            else "flexible_highway"
        )
        total_len = float(cfg.get("length_m") or 200.0)
        lanes = int(cfg.get("lanes") or 4)
        cw_width = float(cfg.get("carriageway_width_m") or cfg.get("width_m") or (lanes * 3.5))
        out = generate_road_corridor(
            RoadCorridorSpec(
                road_form=form,  # type: ignore[arg-type]
                carriageway_width_m=cw_width,
                lanes=lanes,
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(cfg, ctx, total_len, 0.18),
                    curve_radius_m=float(cfg.get("curve_radius_m") or 420.0),
                    grade_pct=float(cfg.get("grade_pct") or 2.0),
                    superelevation_pct=float(cfg.get("superelevation_pct") or 5.0),
                    station_interval_m=float(cfg.get("station_interval_m") or 25.0),
                    start_elevation_m=ground_z + 1.2,
                    ground_elevation_m=ground_z,
                ),
            )
        )
    elif cnum == 8:
        form = (
            "monorail_maglev" if any(k in l_l for k in ("monorail", "maglev", "people mover", "apm"))
            else "funicular_rack" if any(k in l_l for k in ("funicular", "cog", "rack"))
            else "yard_turntable" if any(k in l_l for k in ("marshaling yard", "switching yard", "turntable", "freight loading dock", "container ramp", "level crossing", "embankment & cutting"))
            else "elevated_metro" if any(k in l_l for k in ("metro", "elevated"))
            else "cableway" if any(k in l_l for k in ("cable", "ropeway", "gondola"))
            else "station_depot" if any(k in l_l for k in ("station", "depot", "platform"))
            else "slab_track" if "high-speed" in l_l or "slab" in l_l
            else "ballasted"
        )
        total_len = float(cfg.get("length_m") or 180.0)
        gauge = float(cfg.get("track_gauge_mm") or (1676.0 if "broad" in l_l else 1435.0))
        out = generate_railway_corridor(
            RailwayCorridorSpec(
                rail_form=form,  # type: ignore[arg-type]
                track_gauge_mm=gauge,
                sleeper_spacing_m=float(cfg.get("sleeper_spacing_m") or 0.65),
                ohe_mast_spacing_m=float(cfg.get("ohe_mast_spacing_m") or 45.0),
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(cfg, ctx, total_len, 0.11),
                    curve_radius_m=float(cfg.get("curve_radius_m") or 600.0),
                    grade_pct=float(cfg.get("grade_pct") or 1.0),
                    station_interval_m=float(cfg.get("station_interval_m") or 22.5),
                    start_elevation_m=ground_z + 0.5,
                    ground_elevation_m=ground_z,
                ),
            )
        )
    elif cnum == 9:
        form = (
            "immersed_tube" if "immersed" in l_l
            else "vent_escape_shaft" if "shaft" in l_l
            else "portal_shelter" if any(k in l_l for k in ("portal", "bunker", "shelter", "fallout"))
            else "cut_and_cover" if any(k in l_l for k in ("cut-and-cover", "underpass", "underground parking", "shopping concourse"))
            else "rock_cavern" if any(k in l_l for k in ("cavern", "powerhouse", "hydrocarbon", "compressed air"))
            else "natm_rock" if any(k in l_l for k in ("rock", "mining", "natm"))
            else "utility_water" if any(k in l_l for k in ("water", "sewer", "utility"))
            else "tbm_bored"
        )
        total_len = float(cfg.get("length_m") or 80.0)
        od_m = float(cfg.get("outer_diameter_m") or cfg.get("diameter_m") or cfg.get("width_m") or 6.4)
        overburden = float(cfg.get("overburden_depth_m") or cfg.get("height_m") or 18.0)
        out = generate_tunnel_assembly(
            TunnelSpec(
                tunnel_form=form,  # type: ignore[arg-type]
                outer_diameter_m=od_m,
                lining_thickness_m=float(cfg.get("lining_thickness_m") or 0.32),
                ring_width_m=float(cfg.get("ring_width_m") or 2.0),
                overburden_depth_m=overburden,
                **({"concrete_fck_mpa": float(cfg["concrete_fck_mpa"])} if cfg.get("concrete_fck_mpa") is not None else {}),
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(cfg, ctx, total_len, 0.10),
                    curve_radius_m=float(cfg.get("curve_radius_m") or 300.0),
                    grade_pct=float(cfg.get("grade_pct") or -1.0),
                    station_interval_m=10.0,
                    start_elevation_m=ground_z - overburden,
                    ground_elevation_m=ground_z,
                ),
            )
        )
    elif cnum == 10:
        form = (
            "fuel_hydrant_farm" if any(k in l_l for k in ("fuel farm", "hydrant"))
            else "seaplane_dock" if "seaplane" in l_l
            else "dish_foundation" if any(k in l_l for k in ("radio telescope", "deep-space antenna", "satellite earth"))
            else "helipad" if "heli" in l_l or "vertiport" in l_l
            else "hangar_atc" if any(k in l_l for k in ("hangar", "control", "radar", "tower", "launch"))
            else "apron_terminal" if any(k in l_l for k in ("apron", "terminal", "gate", "cargo"))
            else "runway_taxiway"
        )
        total_len = float(cfg.get("length_m") or 150.0)
        rwy_w = float(cfg.get("runway_width_m") or cfg.get("width_m") or 45.0)
        out = generate_aviation_facility(
            AviationSpec(
                facility_form=form,  # type: ignore[arg-type]
                runway_width_m=rwy_w,
                alignment=ParametricAlignmentSpec(
                    waypoints_xy=_resolve_waypoints(cfg, ctx, total_len, 0.0),
                    curve_radius_m=500.0,
                    grade_pct=float(cfg.get("grade_pct") or 0.4),
                    station_interval_m=50.0,
                    start_elevation_m=ground_z,
                    ground_elevation_m=ground_z,
                ),
            )
        )
    elif cnum == 11:
        form = (
            "buttress_dam" if "buttress" in l_l
            else "inflatable_weir" if any(k in l_l for k in ("rubber", "inflatable"))
            else "impoundment_basin" if any(k in l_l for k in ("groundwater dam", "reservoir", "impoundment"))
            else "tailrace_fishway" if any(k in l_l for k in ("tailrace", "fish ladder", "fishway", "boat lift", "inclined plane"))
            else "embankment_dam" if any(k in l_l for k in ("earth", "rockfill", "embankment", "levee", "dyke"))
            else "canal_lock" if any(k in l_l for k in ("canal", "lock", "weir", "barrage", "aqueduct"))
            else "arch_dam" if "arch" in l_l
            else "gravity_dam"
        )
        dam_h = float(cfg.get("dam_height_m") if cfg.get("dam_height_m") is not None else (cfg.get("height_m") or 30.0))
        water_d = float(cfg["water_depth_m"]) if cfg.get("water_depth_m") is not None else round(dam_h * 0.9, 3)
        crest_w = float(cfg["crest_width_m"]) if cfg.get("crest_width_m") is not None else round(max(3.5, dam_h * 0.16), 3)
        base_w = float(cfg.get("base_width_m") if cfg.get("base_width_m") is not None else (cfg.get("width_m") or max(crest_w + 2.0, dam_h * 0.72)))
        mono_len = float(cfg["monolith_length_m"]) if cfg.get("monolith_length_m") is not None else 15.0
        monos = int(cfg["monolith_count"]) if cfg.get("monolith_count") is not None else (
            max(1, round(float(cfg["length_m"]) / mono_len)) if cfg.get("length_m") is not None else 4
        )
        if water_d >= dam_h or crest_w >= base_w:
            raise DimensionOutOfEnvelopeError("Dam geometry requires water below crest and base wider than crest.")
        try:
            out = generate_dam_hydraulic_project(
                DamHydraulicSpec(
                    form=form,  # type: ignore[arg-type]
                    dam_height_m=dam_h,
                    water_depth_m=water_d,
                    crest_width_m=crest_w,
                    base_width_m=base_w,
                    monolith_count=monos,
                    monolith_length_m=mono_len,
                    origin_m=(0.0, 0.0, ground_z),
                )
            )
        except ValidationError as exc:
            raise DimensionOutOfEnvelopeError("Dam dimensions exceed envelope.", details={"violations": exc.errors()}) from exc
    elif cnum == 12:
        form = (
            "intake_pump_station" if any(k in l_l for k in ("intake", "pumping station", "lift station", "outfall"))
            else "well_shaft_baoli" if any(k in l_l for k in ("borewell", "tube well", "dug well", "stepwell", "baoli", "rainwater", "recharge shaft", "percolation", "manhole", "vortex drop", "septic"))
            else "stormwater_basin_suds" if any(k in l_l for k in ("detention", "retention", "bioswale", "infiltration trench", "permeable pavement", "catch basin", "gully trap"))
            else "mrf_slurry_cutoff" if any(k in l_l for k in ("leachate", "transfer station", "materials recovery", "mrf", "composting", "bio-methanation", "slurry cutoff"))
            else "overhead_esr" if any(k in l_l for k in ("overhead", "esr", "elevated", "tower"))
            else "landfill_cell" if any(k in l_l for k in ("landfill", "waste", "incinerat"))
            else "wastewater_stp" if any(k in l_l for k in ("sewage", "wastewater", "digester", "sludge"))
            else "water_treatment_plant"
        )
        out = generate_water_treatment_project(
            WaterTreatmentSpec(
                form=form,  # type: ignore[arg-type]
                tank_diameter_m=float(cfg.get("tank_diameter_m") or cfg.get("diameter_m") or cfg.get("width_m") or 12.4),
                liquid_depth_m=float(cfg.get("liquid_depth_m") or cfg.get("height_m") or 5.8),
                origin_m=(0.0, 0.0, ground_z),
            )
        )
    elif cnum == 13:
        form = (
            "lighthouse_tower" if "lighthouse" in l_l or "beacon" in l_l
            else "dry_dock_gate" if any(k in l_l for k in ("dry dock", "graving", "floating dock", "slipway", "shipyard", "cruise terminal", "bulk terminal"))
            else "mooring_dolphin" if any(k in l_l for k in ("dolphin", "shore-approach", "shore approach"))
            else "tidal_barrage_island" if any(k in l_l for k in ("storm surge", "tidal barrage", "artificial island", "reclamation", "polder", "gabion bank"))
            else "marine_channel_reef" if any(k in l_l for k in ("dredged navigation", "turning basin", "artificial reef"))
            else "breakwater_revetment" if any(k in l_l for k in ("breakwater", "seawall", "revetment", "groin", "groyne", "tetrapod"))
            else "offshore_monopile" if any(k in l_l for k in ("offshore", "jacket", "platform"))
            else "quay_jetty"
        )
        out = generate_marine_project(
            MarineProjectSpec(
                form=form,  # type: ignore[arg-type]
                sig_wave_height_m=float(cfg.get("sig_wave_height_m") or 4.5),
                water_depth_m=float(cfg.get("water_depth_m") or cfg.get("height_m") or 12.0),
                origin_m=(0.0, 0.0, ground_z),
            )
        )
        if form == "quay_jetty":
            caissons = [c for c in out.get("components", []) if "caisson" in str(c.get("id") or "")]
            detail_parts: list[dict[str, Any]] = []
            for idx, cais in enumerate(caissons, start=1):
                c_pos = (cais.get("transform") or {}).get("position") or [0.0, 0.0, ground_z - 4.0]
                c_sz = (cais.get("geometry") or {}).get("size") or [20.0, 14.0, 16.0]
                top_z = float(c_pos[2]) + float(c_sz[2]) * 0.5
                bx = float(c_pos[0])
                by = float(c_pos[1]) + float(c_sz[1]) * 0.25
                anchor_part = _custom_universal_part(
                    f"mar-quay-anchor-{idx}",
                    f"{lbl} — Cast-In Bollard Anchor Group {idx}",
                    "anchor_bolt",
                    "steel",
                    STEEL_DENSITY_KG_M3,
                    "#64748B",
                    (bx, by, top_z + 0.125),
                    (1.1, 1.1, 0.25),
                    ifc_entity="IfcMechanicalFastener",
                    stage="superstructure",
                    catalog_id="hw.bolt.anchor_cast_in",
                    profile="anchor_bolt",
                )
                anchor_part["metadata"].update({"assembly_role": "anchor", "bolt_count": 4, "anchor_bolt_group": {"count": 4, "diameter_mm": 30}})
                bollard_part = _custom_universal_part(
                    f"mar-quay-bollard-{idx}",
                    f"{lbl} — Cast-Steel Mooring Bollard {idx}",
                    "mooring_bollard",
                    "steel",
                    STEEL_DENSITY_KG_M3,
                    "#F59E0B",
                    (bx, by, top_z + 0.65),
                    (0.75, 0.75, 0.80),
                    ifc_entity="IfcMechanicalFastener",
                    stage="superstructure",
                    catalog_id="si.mar.mooring_bollard",
                    profile="mar_fender_bollard",
                )
                bollard_part["metadata"].update({"assembly_role": "bollard", "requires_fasteners": True, "bolt_count": 4, "anchor_bolt_group": {"count": 4, "diameter_mm": 30}})
                detail_parts.extend([anchor_part, bollard_part])
            out["components"] = [*out["components"], *detail_parts]
    elif cnum == 14:
        if any(k in l_l for k in ("satellite earth", "dish foundation")):
            out = generate_aviation_facility(AviationSpec(facility_form="dish_foundation", alignment=ParametricAlignmentSpec(waypoints_xy=[(0.0, 0.0), (50.0, 0.0)], ground_elevation_m=ground_z, start_elevation_m=ground_z)))
        else:
            form = (
                "csp_solar_tower" if any(k in l_l for k in ("concentrated solar", "csp tower", "heliostat"))
                else "bess_pad" if any(k in l_l for k in ("battery energy storage", "bess"))
                else "utility_pole" if "utility pole" in l_l
                else "duct_bank_vault" if any(k in l_l for k in ("duct bank", "fiber-optic duct", "handhole"))
                else "pipeline_station" if any(k in l_l for k in ("oil & gas pipeline", "pipeline compressor", "city gas"))
                else "district_plant" if any(k in l_l for k in ("district heating", "district cooling"))
                else "hydro_powerhouse" if any(k in l_l for k in ("hydroelectric", "pumped-storage", "geothermal", "biomass", "tidal & wave"))
                else "solar_pv_plant" if "solar" in l_l or "pv" in l_l
                else "wind_turbine_farm" if "wind" in l_l
                else "telecom_tower" if any(k in l_l for k in ("telecom", "radio", "5g", "antenna"))
                else "hv_substation_pylon"
            )
            out = generate_energy_telecom_project(
                EnergyTelecomSpec(
                    form=form,  # type: ignore[arg-type]
                    turbine_height_m=float(cfg.get("turbine_height_m") or cfg.get("height_m") or 105.0),
                    **({"wind_speed_ms": float(cfg["wind_speed_ms"])} if cfg.get("wind_speed_ms") is not None else {}),
                    origin_m=(0.0, 0.0, ground_z),
                )
            )
    elif cnum == 15:
        try:
            if any(k in l_l for k in ("retaining", "sheet", "gabion", "soil nail", "secant", "diaphragm", "crib", "soldier pile", "ground anchor", "shotcrete", "rock bolt", "avalanche", "terracing", "cutoff", "freezing")):
                w_type = (
                    "crib_wall" if "crib" in l_l
                    else "soldier_pile" if "soldier pile" in l_l
                    else "soil_nail" if "soil nail" in l_l
                    else "ground_anchor_shotcrete" if any(k in l_l for k in ("ground anchor", "tieback", "shotcrete", "rock bolt"))
                    else "avalanche_shed" if "avalanche" in l_l
                    else "slope_terracing" if "terracing" in l_l or "benching" in l_l
                    else "cutoff_trench" if "cutoff" in l_l
                    else "ground_freeze_wall" if "freezing" in l_l
                    else "sheet_pile_anchored" if "sheet" in l_l
                    else "gabion" if "gabion" in l_l
                    else "cantilever"
                )
                out = generate_retaining_system(
                    RetainingWallSpec(
                        wall_type=w_type,  # type: ignore[arg-type]
                        retained_height_m=float(cfg.get("height_m") if cfg.get("height_m") is not None else (cfg.get("retained_height_m") or 4.5)),
                        wall_length_m=float(cfg.get("length_m") if cfg.get("length_m") is not None else (cfg.get("wall_length_m") or 8.0)),
                        embedment_m=float(cfg["embedment_m"]) if cfg.get("embedment_m") is not None else 1.2,
                        **({"surcharge_kpa": float(cfg["surcharge_kpa"])} if cfg.get("surcharge_kpa") is not None else {}),
                        **({"allowable_bearing_kpa": float(cfg["allowable_bearing_kpa"] if cfg.get("allowable_bearing_kpa") is not None else cfg["soil_bearing_kpa"])} if (cfg.get("allowable_bearing_kpa") is not None or cfg.get("soil_bearing_kpa") is not None) else {}),
                        ground_elev_m=ground_z,
                    )
                )
            elif any(k in l_l for k in ("pile", "caisson", "shaft", "well", "micropile", "barrette")):
                out = generate_deep_foundation_system(
                    DeepFoundationSpec(
                        pile_diameter_m=float(cfg.get("pile_diameter_m") if cfg.get("pile_diameter_m") is not None else (cfg.get("diameter_m") or 0.60)),
                        pile_length_m=float(cfg.get("pile_length_m") if cfg.get("pile_length_m") is not None else (cfg.get("length_m") or 14.0)),
                        **({"applied_load_kn": float(cfg["applied_load_kn"])} if cfg.get("applied_load_kn") is not None else {}),
                        ground_elev_m=ground_z,
                    )
                )
            else:
                f_type = "raft" if "raft" in l_l or "mat" in l_l else ("combined" if "combined" in l_l else "isolated_sloped")
                out = generate_shallow_foundation_system(
                    ShallowFoundationSpec(
                        footing_type=f_type,  # type: ignore[arg-type]
                        width_m=float(cfg["width_m"]) if cfg.get("width_m") is not None else 2.4,
                        length_m=float(cfg.get("length_m") if cfg.get("length_m") is not None else (cfg.get("width_m") or 2.4)),
                        thickness_m=float(cfg.get("thickness_m") if cfg.get("thickness_m") is not None else (cfg.get("height_m") or 0.60)),
                        embedment_m=float(cfg["embedment_m"]) if cfg.get("embedment_m") is not None else 1.5,
                        **({"column_load_kn": float(cfg["column_load_kn"])} if cfg.get("column_load_kn") is not None else {}),
                        **({"soil_bearing_kpa": float(cfg["soil_bearing_kpa"])} if cfg.get("soil_bearing_kpa") is not None else {}),
                        ground_elev_m=ground_z,
                    )
                )
        except ValidationError as exc:
            raise DimensionOutOfEnvelopeError("Geotechnical dimensions exceed envelope.", details={"violations": exc.errors()}) from exc
    elif cnum == 16:
        out = _generate_agricultural_landscape_structure(lbl, {**cfg, "ground_elevation_m": ground_z})
    else:
        out = _generate_emergency_specialized_structure(lbl, {**cfg, "ground_elevation_m": ground_z})

    out["master_structure_id"] = registry_id
    if ctx:
        out["site_context"] = ctx
    out["structure_label"] = lbl
    out["category_number"] = cnum
    out["category_title"] = entry["category_title"]
    if not out.get("solved_physics"):
        out["solved_physics"] = (
            (out.get("calculations") or {}).get("dam_stability")
            or (out.get("calculations") or {}).get("tank_hoop")
            or (out.get("calculations") or {}).get("breakwater_armor")
            or (out.get("calculations") or {}).get("tower_overturning")
            or size_rcc_frame_physics()
        )
    return out


def write_master_structure_catalog_json(out_path: str) -> dict[str, Any]:
    data = build_master_structure_catalog()
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return data


class EmergencyStructureSpec(BaseModel):
    form: Literal["security_barrier", "cyclone_shelter"] = "cyclone_shelter"
    width_m: float = Field(default=18.0, gt=4.0, le=60.0)
    height_m: float = Field(default=4.5, gt=2.0, le=20.0)
    ground_elevation_m: float = 0.0


def generate_emergency_structure(spec: EmergencyStructureSpec) -> dict[str, Any]:
    """Generate a validated Category 17 emergency shelter or perimeter blast-shield barrier."""
    label = (
        "Border wall / Security barrier"
        if spec.form == "security_barrier"
        else "Cyclone / Hurricane community shelter"
    )
    return _generate_emergency_specialized_structure(
        label,
        {
            "width_m": spec.width_m,
            "height_m": spec.height_m,
            "ground_elevation_m": spec.ground_elevation_m,
        },
    )


class MasterFormSpec(BaseModel):
    registry_id: str = "STRUC-03-013"
    width_m: float = Field(default=24.0, gt=2.0, le=120.0)
    length_m: float = Field(default=30.0, gt=2.0, le=500.0)
    height_m: float = Field(default=12.0, gt=1.5, le=120.0)
    floors: int = Field(default=3, ge=1, le=30)
    span_m: float = Field(default=34.0, gt=4.0, le=120.0)
    ground_elevation_m: float = 0.0


def generate_master_form_assembly(spec: MasterFormSpec) -> dict[str, Any]:
    """Generate a curated composite BIM assembly for a resolved Master Structure ID."""
    return generate_master_structure(spec.registry_id, spec.model_dump())


class VerifiedFacilityAssemblySpec(BaseModel):
    registry_id: str
    width_m: float | None = Field(default=None, gt=2.0, le=300.0)
    length_m: float | None = Field(default=None, gt=2.0, le=500.0)
    depth_m: float | None = Field(default=None, gt=2.0, le=300.0)
    height_m: float | None = Field(default=None, gt=1.5, le=250.0)
    span_m: float | None = Field(default=None, gt=2.0, le=200.0)
    floors: int | None = Field(default=None, ge=1, le=30)
    soil_bearing_kpa: float | None = Field(default=None, gt=25.0, le=5000.0)
    wind_speed_ms: float | None = Field(default=None, gt=10.0, le=120.0)
    seismic_zone: str | None = None
    ground_elevation_m: float | None = None
    extra_params: dict[str, Any] = Field(default_factory=dict)


def generate_verified_facility_master_assembly(spec: VerifiedFacilityAssemblySpec) -> dict[str, Any]:
    """Generate a governance-verified facility assembly via ``verified_facility_builders``."""
    raw = spec.model_dump(exclude_unset=True, exclude={"registry_id", "extra_params"})
    params = {k: v for k, v in raw.items() if v is not None}
    if spec.extra_params:
        params.update(spec.extra_params)
    return generate_master_structure(spec.registry_id, params)
