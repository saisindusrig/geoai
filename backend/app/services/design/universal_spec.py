"""Universal composable structural specification schemas for StruvoCivil."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ArchetypeLiteral = Literal[
    "bridge_i_girder",
    "bridge_box_girder",
    "bridge_truss",
    "bridge_cable_stayed",
    "bridge_arch",
    "flyover_viaduct",
    "building_rcc_frame",
    "building_steel_frame",
    "industrial_truss_shed",
    "box_culvert",
    "retaining_wall",
    "water_tank",
    "road_corridor",
    "pipeline_corridor",
    "custom_parametric",
]

FoundationLiteral = Literal[
    "pile_group",
    "stepped_footing",
    "raft",
    "abutment_spread",
    "strip_footing",
]

CustomModuleRole = Literal[
    "footbridge_deck",
    "canopy_roof",
    "truss_span",
    "portal_bay",
    "parking_deck",
    "ramp",
    "retaining_wall",
    "stair_tower",
    "pier_bent",
    "foundation_pad",
    "tank_shell",
    "culvert_cell",
    "road_corridor",
    "box_culvert",
    "pipeline_corridor",
    "custom_box",
    "custom_cylinder",
]


class SpecDimensions(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    length_m: float = Field(default=60.0, gt=0.5, le=5000.0)
    width_m: float = Field(default=12.0, gt=0.5, le=500.0)
    depth_m: float = Field(default=12.0, gt=0.5, le=500.0)
    height_m: float = Field(default=8.0, gt=0.5, le=400.0)
    clearance_m: float = Field(default=6.0, ge=0.0, le=120.0)
    span_count: int = Field(default=3, ge=1, le=80)
    span_length_m: float = Field(default=30.0, gt=1.0, le=400.0)
    girder_count: int = Field(default=4, ge=1, le=16)
    floors: int = Field(default=4, ge=1, le=60)
    floor_height_m: float = Field(default=3.4, ge=2.2, le=12.0)
    bay_spacing_x_m: float = Field(default=6.0, ge=2.0, le=30.0)
    bay_spacing_y_m: float = Field(default=6.0, ge=2.0, le=30.0)
    foundation_depth_m: float = Field(default=6.0, ge=0.5, le=60.0)
    wall_thickness_m: float = Field(default=0.35, ge=0.1, le=4.0)
    pile_diameter_m: float = Field(default=1.0, ge=0.3, le=3.5)
    piles_per_cap: int = Field(default=4, ge=1, le=24)
    site_bearing_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    massing_style: Literal[
        "rectangular",
        "podium_tower",
        "l_shape",
        "courtyard",
        "pavilion",
        "stepped_terrace",
        "atrium_twin",
        "cantilever_overhang",
    ] = "rectangular"


class MaterialGradeSpec(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    concrete_grade: str = "M35"
    rebar_grade: str = "Fe500"
    structural_steel_grade: str = "E350"
    rebar_ratio_kg_per_m3: float = Field(default=145.0, ge=20.0, le=450.0)


class LayerFlags(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    include_subsurface: bool = True
    include_primary_core: bool = True
    include_rebar_detail: bool = True
    include_decks_slabs: bool = True
    include_outer_finishes: bool = True
    include_lighting: bool = True
    include_shear_core: bool = True
    include_glazing: bool = True
    include_stairs: bool = True


class SiteConstraintSummary(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    has_waterway_crossing: bool = False
    has_road_crossing: bool = False
    has_railway_crossing: bool = False
    has_building_conflict: bool = False
    recommended_min_clearance_m: float = 0.0
    relief_m: float = 0.0
    slope_pct: float | None = None
    grade_class: str = "flat"
    avoid_stations: list[dict[str, Any]] = Field(default_factory=list)
    net_buildable_area_sqm: float | None = None
    optimal_solar_bearing_deg: float | None = None
    slope_aspect_deg: float | None = None
    primary_frontage_side: str | None = None
    service_core_side: str | None = None
    solar_shading_sides: list[str] = Field(default_factory=list)
    plinth_strategy: str = "flat_pad"
    mistakes_avoided: list[str] = Field(default_factory=list)


class CustomModuleSpec(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    module_id: str = Field(min_length=1, max_length=64)
    role: CustomModuleRole = "custom_box"
    name: str = Field(min_length=1, max_length=120)
    length_m: float = Field(default=20.0, gt=0.1, le=1000.0)
    width_m: float = Field(default=6.0, gt=0.1, le=200.0)
    height_m: float = Field(default=3.5, gt=0.05, le=200.0)
    elevation_m: float = Field(default=0.0, ge=-100.0, le=400.0)
    station_m: float = Field(default=0.0, ge=-1000.0, le=5000.0)
    offset_y_m: float = Field(default=0.0, ge=-500.0, le=500.0)
    rotation_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    levels: int = Field(default=1, ge=1, le=30)
    material: Literal["concrete", "steel", "glazing", "asphalt", "composite"] = "concrete"
    notes: str = ""


class SemanticDesignProfile(BaseModel):
    """Orthogonal architectural, structural, geotechnical & MEPF design intent."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    program_type: str = "general"
    massing_style: Literal[
        "rectangular",
        "podium_tower",
        "l_shape",
        "courtyard",
        "pavilion",
        "stepped_terrace",
        "atrium_twin",
        "cantilever_overhang",
    ] = "rectangular"
    roof_style: Literal[
        "flat",
        "gable",
        "hip",
        "barrel_vault",
        "sawtooth",
        "dome",
        "cantilever_canopy",
    ] = "flat"
    facade_style: Literal[
        "mixed",
        "curtain_wall",
        "punched_masonry",
        "louvered_brise_soleil",
        "precast_ribbed",
        "composite_cladding",
        "open_colonnade",
    ] = "mixed"
    structural_system: Literal[
        "rcc_moment_frame",
        "steel_moment_frame",
        "composite_steel_rcc",
        "diagrid_braced",
        "timber_glulam",
        "peb_truss",
        "masonry_bearing",
        "bridge_deck",
        "hydraulic_monolith",
        "civil_corridor",
    ] = "rcc_moment_frame"
    foundation_preference: str | None = None
    courtyard_ratio: float = Field(default=0.42, ge=0.22, le=0.68)
    podium_floors: int | None = Field(default=None, ge=1, le=20)
    tower_setback_ratio: float = Field(default=0.66, ge=0.35, le=0.92)
    overhang_m: float = Field(default=1.0, ge=0.0, le=12.0)
    include_mepf: bool = True
    mepf_subsystems: list[str] = Field(default_factory=lambda: ["hvac", "electrical", "plumbing", "fire"])
    include_balconies: bool = False
    include_interior_partitions: bool = True
    include_basement: bool = False
    basement_floors: int = Field(default=0, ge=0, le=5)
    include_helipad: bool = False
    include_crane_runway: bool = False
    include_post_tensioned_slabs: bool = False
    include_solar_canopy: bool = False
    include_stilts: bool = False
    requested_spaces: list[str] = Field(default_factory=list)
    explicit_overrides: list[str] = Field(default_factory=list)
    requirement_provenance: dict[str, dict[str, Any]] = Field(default_factory=dict)
    unsupported_requirements: list[dict[str, Any]] = Field(default_factory=list)
    conflicting_requirements: list[dict[str, Any]] = Field(default_factory=list)


class UniversalStructuralSpec(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    spec_version: str = "1.0"
    archetype: ArchetypeLiteral = "bridge_i_girder"
    project_type: str = "bridge"
    title: str = "Conceptual Structural Design"
    design_intent: str = ""
    semantic_profile: SemanticDesignProfile = Field(default_factory=SemanticDesignProfile)
    foundation_type: FoundationLiteral = "stepped_footing"
    superstructure_system: str = "composite_i_girder"
    roof_or_deck_type: str = "rcc_deck_asphalt"
    dimensions: SpecDimensions = Field(default_factory=SpecDimensions)
    materials: MaterialGradeSpec = Field(default_factory=MaterialGradeSpec)
    layers: LayerFlags = Field(default_factory=LayerFlags)
    site_constraints: SiteConstraintSummary = Field(default_factory=SiteConstraintSummary)
    soil_bearing_kpa: float | None = Field(default=None, ge=40.0, le=2000.0)
    wind_speed_ms: float | None = Field(default=None, ge=15.0, le=85.0)
    seismic_zone: str | None = None
    live_load_kpa: float | None = Field(default=None, ge=0.5, le=40.0)
    custom_modules: list[CustomModuleSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_dimensions_and_semantic_profile(self) -> "UniversalStructuralSpec":
        if self.dimensions.massing_style != "rectangular" and self.semantic_profile.massing_style == "rectangular":
            if "massing_style" not in self.semantic_profile.explicit_overrides:
                self.semantic_profile = self.semantic_profile.model_copy(
                    update={"massing_style": self.dimensions.massing_style}
                )
        elif self.semantic_profile.massing_style != "rectangular" and self.dimensions.massing_style == "rectangular":
            self.dimensions = self.dimensions.model_copy(
                update={"massing_style": self.semantic_profile.massing_style}
            )
        if self.semantic_profile.program_type == "general":
            if self.archetype == "building_steel_frame" and self.semantic_profile.structural_system == "rcc_moment_frame":
                self.semantic_profile = self.semantic_profile.model_copy(
                    update={"structural_system": "steel_moment_frame"}
                )
            elif self.archetype == "industrial_truss_shed" and self.semantic_profile.structural_system == "rcc_moment_frame":
                self.semantic_profile = self.semantic_profile.model_copy(
                    update={"structural_system": "peb_truss"}
                )
        return self


ALL_ARCHETYPES: tuple[str, ...] = (
    "bridge_i_girder",
    "bridge_box_girder",
    "bridge_truss",
    "bridge_cable_stayed",
    "bridge_arch",
    "flyover_viaduct",
    "building_rcc_frame",
    "building_steel_frame",
    "industrial_truss_shed",
    "box_culvert",
    "retaining_wall",
    "water_tank",
    "road_corridor",
    "pipeline_corridor",
    "custom_parametric",
)


ARCHETYPE_TO_PROJECT_TYPE: dict[str, str] = {
    "bridge_i_girder": "bridge",
    "bridge_box_girder": "bridge",
    "bridge_truss": "bridge",
    "bridge_cable_stayed": "bridge",
    "bridge_arch": "bridge",
    "flyover_viaduct": "flyover",
    "building_rcc_frame": "building",
    "building_steel_frame": "building",
    "industrial_truss_shed": "building",
    "box_culvert": "culvert",
    "retaining_wall": "retaining_wall",
    "water_tank": "wastewater",
    "road_corridor": "road",
    "pipeline_corridor": "pipeline",
    "custom_parametric": "bridge",
}


def map_archetype_to_project_type(archetype: str | None, fallback: str | None = None, *, has_alignment: bool = False) -> str:
    if archetype == "custom_parametric":
        if fallback and fallback not in ("unclassified", "", None):
            return fallback
        return "bridge" if has_alignment else "building"
    if archetype and archetype in ARCHETYPE_TO_PROJECT_TYPE:
        return ARCHETYPE_TO_PROJECT_TYPE[archetype]
    if fallback and fallback not in ("unclassified", "", None):
        return fallback
    return "bridge" if has_alignment else "building"


def infer_archetype_from_text(
    prompt_notes: str = "",
    *,
    structure_type: str | None = None,
    has_alignment: bool = False,
) -> ArchetypeLiteral:
    from app.services.design.semantic_intent import build_semantic_design_spec

    text = f"{structure_type or ''} {prompt_notes}".lower()
    if any(k in text for k in ("footbridge", "pedestrian bridge", "skybridge", "canopy", "parking", "multi-level parking", "hybrid", "custom", "gravity dam", "arch dam", "spillway", "barrage", "weir")) or structure_type == "dam":
        if not any(k in text for k in ("office building", "apartment")) or any(k in text for k in ("footbridge", "parking", "hybrid", "canopy", "dam", "spillway")):
            return "custom_parametric"
    sem = build_semantic_design_spec(
        prompt_notes=prompt_notes,
        structure_type=structure_type,
        has_alignment=has_alignment,
    )
    if sem.archetype in ALL_ARCHETYPES:
        return sem.archetype  # type: ignore[return-value]
    return "bridge_i_girder" if has_alignment else "building_rcc_frame"


def default_custom_modules_for_prompt(prompt_notes: str, length_m: float, width_m: float) -> list[CustomModuleSpec]:
    text = (prompt_notes or "").lower()
    if any(k in text for k in ("dam", "spillway", "barrage", "weir")):
        crest_len = max(40.0, min(length_m, 320.0))
        dam_h = 24.0
        m = re.search(r"(\d+(?:\.\d+)?)\s*m\s*(?:high|tall|height|dam)", text)
        if m:
            dam_h = max(8.0, min(120.0, float(m.group(1))))
        base_w = round(dam_h * 0.78, 1)
        return [
            CustomModuleSpec(
                module_id="dam-gravity-monolith",
                role="retaining_wall",
                name="Mass concrete gravity dam monoliths & crest roadway",
                length_m=crest_len,
                width_m=base_w,
                height_m=dam_h,
                elevation_m=0.0,
                material="concrete",
                notes="Trapezoidal gravity monolith with drainage gallery & crest parapet",
            ),
            CustomModuleSpec(
                module_id="dam-spillway-chute",
                role="ramp",
                name="Gated ogee spillway bays & pier buttresses",
                length_m=round(crest_len * 0.36, 1),
                width_m=round(base_w * 0.65, 1),
                height_m=round(dam_h * 0.85, 1),
                offset_y_m=round(base_w * 0.45, 1),
                material="concrete",
                notes="Ogee crest profile with radial Tainter gate piers",
            ),
            CustomModuleSpec(
                module_id="dam-stilling-basin",
                role="foundation_pad",
                name="Downstream stilling basin & baffle apron",
                length_m=round(crest_len * 0.42, 1),
                width_m=round(base_w * 0.85, 1),
                height_m=2.4,
                elevation_m=-1.2,
                offset_y_m=round(base_w * 0.95, 1),
                material="concrete",
                notes="Hydraulic jump energy dissipation apron",
            ),
            CustomModuleSpec(
                module_id="dam-cutoff-foundation",
                role="foundation_pad",
                name="Keyed rock foundation plinth & grout curtain cutoff",
                length_m=crest_len + 8.0,
                width_m=round(base_w + 4.0, 1),
                height_m=3.5,
                elevation_m=-3.5,
                material="concrete",
                notes="Uplift relief & shear key into bedrock",
            ),
        ]
    if "footbridge" in text or "pedestrian" in text or "canopy" in text:
        span_len = max(18.0, min(length_m, 120.0))
        walk_w = max(3.0, min(width_m, 6.0))
        return [
            CustomModuleSpec(
                module_id="footbridge-deck",
                role="footbridge_deck",
                name="Pedestrian steel-composite walkway deck",
                length_m=span_len,
                width_m=walk_w,
                height_m=0.45,
                elevation_m=5.5,
                material="concrete",
                notes="Main pedestrian span",
            ),
            CustomModuleSpec(
                module_id="canopy-roof",
                role="canopy_roof",
                name="Curved steel canopy roof with glazing",
                length_m=span_len,
                width_m=walk_w + 0.8,
                height_m=0.25,
                elevation_m=8.6,
                material="glazing",
                notes="Weather-shield canopy ribs + skylight panels",
            ),
            CustomModuleSpec(
                module_id="stair-approach-west",
                role="stair_tower",
                name="West access stair & ramp tower",
                length_m=8.0,
                width_m=walk_w + 1.2,
                height_m=5.5,
                elevation_m=0.0,
                station_m=-span_len / 2 - 4.0,
                material="steel",
            ),
            CustomModuleSpec(
                module_id="stair-approach-east",
                role="stair_tower",
                name="East access stair & ramp tower",
                length_m=8.0,
                width_m=walk_w + 1.2,
                height_m=5.5,
                elevation_m=0.0,
                station_m=span_len / 2 + 4.0,
                material="steel",
            ),
        ]
    if "parking" in text:
        levels = 3
        m = re.search(r"(\d+)\s*[-\s]?(?:level|story|storey|tier|floor)", text)
        if m:
            levels = max(2, min(12, int(m.group(1))))
        deck_l = max(32.0, min(length_m, 90.0))
        deck_w = max(22.0, min(width_m if width_m > 12 else 28.0, 60.0))
        return [
            CustomModuleSpec(
                module_id="parking-deck-stack",
                role="parking_deck",
                name=f"{levels}-level post-tensioned parking deck stack",
                length_m=deck_l,
                width_m=deck_w,
                height_m=3.1,
                levels=levels,
                material="concrete",
                notes="Open-perimeter vehicular deck bays",
            ),
            CustomModuleSpec(
                module_id="parking-helix-ramp",
                role="ramp",
                name="Circulation inter-floor ramp core",
                length_m=18.0,
                width_m=7.5,
                height_m=levels * 3.1,
                offset_y_m=deck_w / 2 + 4.0,
                levels=levels,
                material="concrete",
            ),
            CustomModuleSpec(
                module_id="parking-stair-core",
                role="stair_tower",
                name="Vertical stair & lift core",
                length_m=6.0,
                width_m=6.0,
                height_m=levels * 3.1 + 2.5,
                station_m=-deck_l / 2 + 4.0,
                offset_y_m=-deck_w / 2 + 4.0,
                levels=levels,
                material="concrete",
            ),
        ]
    if sum(1 for k in ("road", "culvert", "retaining", "pipeline", "drain") if k in text) >= 2:
        modules: list[CustomModuleSpec] = []
        if "road" in text or "corridor" in text:
            modules.append(CustomModuleSpec(module_id="civil-road", role="road_corridor", name="Curved asphalt road corridor", length_m=length_m, width_m=max(7.0, width_m), height_m=0.6, material="asphalt"))
        if "culvert" in text:
            modules.append(CustomModuleSpec(module_id="civil-culvert", role="box_culvert", name="Reinforced concrete box culvert crossing", length_m=min(40.0, length_m), width_m=max(4.0, min(12.0, width_m)), height_m=3.5, material="concrete"))
        if "retaining" in text:
            modules.append(CustomModuleSpec(module_id="civil-retaining", role="retaining_wall", name="Cantilever RC retaining wall", length_m=length_m, width_m=3.4, height_m=4.5, offset_y_m=max(5.5, width_m / 2 + 2.5), material="concrete"))
        if "pipeline" in text or "drain" in text:
            modules.append(CustomModuleSpec(module_id="civil-pipeline", role="pipeline_corridor", name="600mm stormwater drainage pipeline", length_m=length_m, width_m=1.4, height_m=2.2, offset_y_m=-max(4.5, width_m / 2 + 1.8), material="concrete"))
        if modules:
            return modules
    return [
        CustomModuleSpec(
            module_id="hybrid-primary-span",
            role="truss_span" if "truss" in text else "portal_bay",
            name="Primary hybrid superstructure module",
            length_m=max(24.0, min(length_m, 140.0)),
            width_m=max(6.0, min(width_m, 30.0)),
            height_m=6.0,
            elevation_m=5.5,
            material="steel",
            notes=prompt_notes[:140],
        ),
        CustomModuleSpec(
            module_id="hybrid-retaining-west",
            role="retaining_wall",
            name="West reinforced earth retaining approach",
            length_m=18.0,
            width_m=max(6.0, min(width_m, 30.0)),
            height_m=5.5,
            station_m=-max(24.0, min(length_m, 140.0)) / 2 - 9.0,
            material="concrete",
        ),
        CustomModuleSpec(
            module_id="hybrid-foundation-pad",
            role="foundation_pad",
            name="Reinforced substructure bearing pad",
            length_m=14.0,
            width_m=max(8.0, min(width_m + 2.0, 32.0)),
            height_m=1.6,
            elevation_m=-1.6,
            material="concrete",
        ),
    ]
