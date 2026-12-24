"""Bindings to actual generator contracts, alongside the unchanged coverage registry."""

from dataclasses import dataclass, replace
from importlib import import_module
from types import MappingProxyType, UnionType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError

from app.core.coverage_registry import load_coverage_registry
from app.domain.routing_errors import DimensionOutOfEnvelopeError
from app.domain.structure_intent import GeneratorExecutionMetadata
from app.services.design.universal_spec import ALL_ARCHETYPES, SpecDimensions


@dataclass(frozen=True)
class DimensionBound:
    min_val: float
    max_val: float
    unit: str
    exclusive_min: bool = False
    exclusive_max: bool = False
    integral: bool = False
    expandable_by_bays: bool = False


_BRIDGE_DIMENSIONS = {"length_m", "width_m", "depth_m", "clearance_m", "span_count", "span_length_m",
                      "girder_count", "foundation_depth_m", "pile_diameter_m", "piles_per_cap"}
_BUILDING_DIMENSIONS = {"width_m", "depth_m", "floor_height_m", "floors", "bay_spacing_x_m", "bay_spacing_y_m",
                        "foundation_depth_m", "pile_diameter_m", "site_bearing_deg"}
_COMPILER_DIMENSIONS = {
    "building_rcc_frame": _BUILDING_DIMENSIONS, "building_steel_frame": _BUILDING_DIMENSIONS,
    "industrial_truss_shed": (_BUILDING_DIMENSIONS - {"floor_height_m", "floors", "bay_spacing_y_m"}) | {"height_m"},
    "box_culvert": {"length_m", "width_m", "clearance_m"}, "retaining_wall": {"length_m", "height_m"},
    "water_tank": {"width_m", "clearance_m", "foundation_depth_m"}, "road_corridor": {"length_m", "width_m"},
    "pipeline_corridor": {"length_m"}, "custom_parametric": {"length_m"},
}
_COMPILER_LIMITS = {
    "box_culvert": {"width_m": (4.0, 18.0), "clearance_m": (2.5, 6.5)},
    "retaining_wall": {"height_m": (3.0, 12.0)},
    "water_tank": {"width_m": (7.7, 30.8), "clearance_m": (8.0, 120.0)},
    "road_corridor": {"width_m": (7.0, 500.0)},
    "industrial_truss_shed": {"height_m": (5.5, 400.0), "bay_spacing_x_m": (3.0, 30.0)},
    "building_rcc_frame": {"bay_spacing_x_m": (3.0, 30.0), "bay_spacing_y_m": (3.0, 30.0)},
    "building_steel_frame": {"bay_spacing_x_m": (3.0, 30.0), "bay_spacing_y_m": (3.0, 30.0)},
}


@dataclass(frozen=True)
class GeneratorCapability:
    capability_id: str
    registry_id: str
    engine: str
    structure_form: str
    category_number: int
    archetype_alias: str | None
    fidelity_tier: Literal["dedicated_parametric", "curated_composite", "simplified_envelope"]
    geometry_mode: Literal["assembly", "compiler"]
    code_audit_domain: str
    schema: type[BaseModel]
    factory: str
    defaults: tuple[tuple[str, Any], ...] = ()
    aliases: tuple[tuple[str, str], ...] = ()
    excluded_dimensions: tuple[str, ...] = ()
    requires_alignment: bool = False
    supports_dem_profile: bool = False
    supports_arch_site_physics: bool = False
    cad_profiles: tuple[str, ...] = ()
    required_inputs: tuple[str, ...] = ()
    supported_materials: tuple[str, ...] = ()
    generator_version: str = "1"

    @property
    def dimension_bounds(self) -> dict[str, DimensionBound]:
        bounds = {}
        for name, field in self.schema.model_fields.items():
            if name in self.excluded_dimensions:
                continue
            ann = field.annotation
            if get_origin(ann) in (Union, UnionType):
                non_none = [a for a in get_args(ann) if a is not type(None)]
                if len(non_none) == 1:
                    ann = non_none[0]
            if ann not in (float, int):
                continue
            constraints = {key: getattr(meta, key) for meta in field.metadata
                           for key in ("ge", "gt", "le", "lt") if getattr(meta, key, None) is not None}
            if not constraints:
                continue
            # Additional execution limits for open-ended legacy schemas.
            unit = ("kN/m" if name.endswith("_kn_m") else "mm" if name.endswith("_mm") else
                    "m" if name.endswith("_m") else "deg" if name.endswith("_deg") else "count")
            expandable = name in {
                "bays", "bay_spacing_m", "bays_x", "bays_y", "span_count",
                "monolith_count", "monolith_length_m", "pile_rows", "pile_cols", "wall_length_m",
            }
            bounds[name] = DimensionBound(
                constraints.get("ge", constraints.get("gt", 0.0)),
                constraints.get("le", constraints.get("lt", 5000.0 if unit in ("m", "mm") else 100.0)),
                unit, "gt" in constraints, "lt" in constraints, ann is int, expandable,
            )
        if self.geometry_mode == "compiler":
            usable = _COMPILER_DIMENSIONS.get(self.archetype_alias, _BRIDGE_DIMENSIONS)
            bounds = {name: bound for name, bound in bounds.items() if name in usable}
            limits = _COMPILER_LIMITS.get(self.archetype_alias, {"clearance_m": (4.2, 120.0)} if "clearance_m" in bounds else {})
            for name, (lower, upper) in limits.items():
                bounds[name] = replace(bounds[name], min_val=lower, max_val=upper, exclusive_min=False, exclusive_max=False)
        return bounds

    @property
    def canonical_aliases(self) -> tuple[str, ...]:
        return (self.structure_form,)

    def execution_metadata(self) -> GeneratorExecutionMetadata:
        return GeneratorExecutionMetadata(
            capability_id=self.capability_id, generator_id=f"{self.engine}.{self.factory}",
            generator_version=self.generator_version, engine_version="1", fidelity_tier=self.fidelity_tier,
        )

    def validate_dimensions(self, values: dict[str, Any]) -> dict[str, Any]:
        bounds = self.dimension_bounds
        translated = {}
        errors = []
        for key, value in values.items():
            name = dict(self.aliases).get(key, key)
            bound = bounds.get(name)
            duplicate = name in translated and translated[name] != value
            if bound is None or duplicate or type(value) not in (float, int):
                errors.append({"dimension": key, "value": value, "reason": "unsupported, conflicting or non-numeric"})
                continue
            below = value <= bound.min_val if bound.exclusive_min else value < bound.min_val
            above = value >= bound.max_val if bound.exclusive_max else value > bound.max_val
            if below or above or (bound.integral and type(value) is not int):
                errors.append({"dimension": key, "value": value, "bounds": vars(bound)})
            translated[name] = value
        if errors:
            raise DimensionOutOfEnvelopeError(
                "One or more dimensions are outside the generator's contract.",
                details={"capability_id": self.capability_id, "violations": errors,
                         "allowed_dimensions": {key: vars(bound) for key, bound in bounds.items()}},
                suggested_actions=["Enter dimensions supported by this capability or select a different structure."],
            )
        return translated

    def build_spec(self, values: dict[str, Any]) -> BaseModel:
        try:
            return self.schema.model_validate({**dict(self.defaults), **values}, strict=True)
        except ValidationError as exc:
            raise DimensionOutOfEnvelopeError(
                "The combined geometry inputs violate the generator's specification.",
                details={"capability_id": self.capability_id,
                         "violations": exc.errors(include_url=False, include_input=False, include_context=False)},
            ) from exc


@dataclass(frozen=True)
class RegistryGenerationContract:
    registry_id: str
    canonical_registry_id: str
    label: str
    category_number: int | None
    capability_ids: tuple[str, ...]
    disposition: Literal["generation", "composition_only", "site_reference_only", "requires_verified_generator"]
    reason: str | None = None
    test_ref: str = ""


def _assembly(capability_id, registry_id, module, schema, factory, category, form, domain, *,
              selectors=(), aliases=(), alignment=False, fidelity="dedicated_parametric", excluded=(),
              arch_site=False, dem_profile: bool | None = None) -> GeneratorCapability:
    engine_module = import_module(f"app.services.design.{module}")
    supports_dem = alignment if dem_profile is None else dem_profile
    return GeneratorCapability(
        capability_id, registry_id, module, form, category, None, fidelity, "assembly", domain,
        getattr(engine_module, schema), factory, selectors, aliases, excluded, alignment,
        supports_dem_profile=supports_dem, supports_arch_site_physics=arch_site,
        required_inputs=("alignment_geojson",) if alignment else (),
    )


_TRANSPORT = "transport_generator"
_SPECIAL = "special_infra_generator"
_ASSEMBLIES = (
    # Category 1: Residential
    _assembly("residential_house", "STRUC-01-001", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "residential_house", "building",
              selectors=(("floors", 2),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("residential_apartment", "STRUC-01-013", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "residential_apartment", "building",
              aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("stilt_house", "STRUC-01-021", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "stilt_house", "building",
              selectors=(("residential_form", "stilt_house"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("earth_sheltered_house", "STRUC-01-022", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "earth_sheltered_house", "building",
              selectors=(("residential_form", "earth_sheltered"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("floating_house", "STRUC-01-023", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "floating_house", "building",
              selectors=(("residential_form", "floating_house"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("vernacular_residence", "STRUC-01-024", "arch_generator", "ResidentialBuildingSpec",
              "generate_residential_building", 1, "vernacular_residence", "building",
              selectors=(("residential_form", "courtyard_vernacular"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    # Category 2: Commercial, Office & Hospitality
    _assembly("commercial_office", "STRUC-02-001", "arch_generator", "CommercialOfficeSpec",
              "generate_commercial_office", 2, "commercial_office", "building",
              aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("mlcp_parking_garage", "STRUC-02-023", "arch_generator", "ParkingGarageSpec",
              "generate_parking_or_canopy", 2, "mlcp_parking_garage", "building",
              selectors=(("garage_form", "mlcp_ramp"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("automated_parking_tower", "STRUC-02-024", "arch_generator", "ParkingGarageSpec",
              "generate_parking_or_canopy", 2, "automated_parking_tower", "building",
              selectors=(("garage_form", "automated_tower"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    _assembly("ev_service_plaza", "STRUC-02-025", "arch_generator", "ParkingGarageSpec",
              "generate_parking_or_canopy", 2, "ev_service_plaza", "building",
              selectors=(("garage_form", "ev_plaza_canopy"),), aliases=(("length_m", "depth_m"),), arch_site=True),
    # Category 3: Institutional & Civic
    _assembly("glulam_clt_hall", "STRUC-03-012", "structural_frames", "LongSpanSpec",
              "generate_timber_long_span_roof", 3, "glulam_clt_hall", "building",
              selectors=(("roof_type", "glulam_clt_hall"),), aliases=(("width_m", "span_m"),), arch_site=True),
    _assembly("municipal_hall", "STRUC-03-020", "structure_assembly_catalog", "CommercialOfficeSpec",
              "generate_civic_hall", 3, "municipal_hall", "building",
              aliases=(("length_m", "depth_m"),), fidelity="curated_composite", arch_site=True),
    _assembly("civic_amphitheater", "STRUC-03-013", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 3, "civic_amphitheater", "building",
              selectors=(("registry_id", "STRUC-03-013"),), fidelity="curated_composite", arch_site=True),
    _assembly("civic_monument_arch", "STRUC-03-030", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 3, "civic_monument_arch", "building",
              selectors=(("registry_id", "STRUC-03-030"),), fidelity="curated_composite", arch_site=True),
    _assembly("sacred_sanctuary", "STRUC-03-033", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 3, "sacred_sanctuary", "building",
              selectors=(("registry_id", "STRUC-03-033"),), fidelity="curated_composite", arch_site=True),
    # Category 4: Sports & Recreation
    _assembly("ribbed_space_dome", "STRUC-04-002", "structural_frames", "LongSpanSpec",
              "generate_timber_long_span_roof", 4, "ribbed_space_dome", "building",
              selectors=(("roof_type", "ribbed_space_dome"),), aliases=(("width_m", "span_m"),), arch_site=True),
    _assembly("indoor_sports_arena", "STRUC-04-003", "structure_assembly_catalog", "IndoorSportsArenaSpec",
              "generate_indoor_sports_arena", 4, "indoor_sports_arena", "building",
              fidelity="curated_composite", arch_site=True),
    _assembly("hypar_tensile_canopy", "STRUC-04-017", "structural_frames", "LongSpanSpec",
              "generate_timber_long_span_roof", 4, "hypar_tensile_canopy", "building",
              selectors=(("roof_type", "hypar_tensile_canopy"),), aliases=(("width_m", "span_m"),), arch_site=True),
    _assembly("ski_jump_ramp", "STRUC-04-008", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 4, "ski_jump_ramp", "building",
              selectors=(("registry_id", "STRUC-04-008"),), fidelity="curated_composite", arch_site=True),
    _assembly("observation_skydeck", "STRUC-04-018", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 4, "observation_skydeck", "building",
              selectors=(("registry_id", "STRUC-04-018"),), fidelity="curated_composite", arch_site=True),
    _assembly("aquarium_habitat_plaza", "STRUC-04-015", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 4, "aquarium_habitat_plaza", "building",
              selectors=(("registry_id", "STRUC-04-015"),), fidelity="curated_composite", arch_site=True),
    # Category 5: Industrial & Storage
    _assembly("factory_crane_bay", "STRUC-05-001", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "factory_crane_bay", "building",
              selectors=(("form", "factory_crane_bay"),), fidelity="curated_composite", arch_site=True),
    _assembly("steel_peb_shed", "STRUC-05-003", "structural_frames", "PebShedSpec", "generate_steel_peb_shed",
              5, "steel_peb_shed", "building",
              aliases=(("width_m", "span_m"), ("height_m", "eave_height_m")), arch_site=True),
    _assembly("silo_tank_farm", "STRUC-05-008", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "silo_tank_farm", "building",
              selectors=(("form", "silo_tank_farm"),), arch_site=True),
    _assembly("horton_sphere", "STRUC-05-010", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "horton_sphere", "building",
              selectors=(("form", "horton_sphere"),), fidelity="curated_composite"),
    _assembly("hyperscale_data_center", "STRUC-05-020", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "hyperscale_data_center", "building",
              selectors=(("form", "hyperscale_data_center"),), fidelity="curated_composite", arch_site=True),
    _assembly("chimney_cooling_tower", "STRUC-05-023", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "chimney_cooling_tower", "building",
              selectors=(("form", "chimney_cooling_tower"),)),
    _assembly("pipe_rack_conveyor", "STRUC-05-025", _SPECIAL, "IndustrialProjectSpec",
              "generate_industrial_project", 5, "pipe_rack_conveyor", "building",
              selectors=(("form", "pipe_rack_conveyor"),), fidelity="curated_composite"),
    _assembly("cement_plant", "STRUC-05-012", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "cement_plant", "industrial",
              selectors=(("registry_id", "STRUC-05-012"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("chemical_petrochemical_plant", "STRUC-05-013", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "chemical_petrochemical_plant", "industrial",
              selectors=(("registry_id", "STRUC-05-013"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("oil_refinery", "STRUC-05-014", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "oil_refinery", "industrial",
              selectors=(("registry_id", "STRUC-05-014"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("paper_pulp_mill", "STRUC-05-015", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "paper_pulp_mill", "industrial",
              selectors=(("registry_id", "STRUC-05-015"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("textile_mill", "STRUC-05-016", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "textile_mill", "industrial",
              selectors=(("registry_id", "STRUC-05-016"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("food_beverage_plant", "STRUC-05-017", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "food_beverage_plant", "industrial",
              selectors=(("registry_id", "STRUC-05-017"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("brewery_distillery", "STRUC-05-018", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "brewery_distillery", "industrial",
              selectors=(("registry_id", "STRUC-05-018"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("pharmaceutical_plant", "STRUC-05-019", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "pharmaceutical_plant", "industrial",
              selectors=(("registry_id", "STRUC-05-019"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("mining_headframe", "STRUC-05-021", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "mining_headframe", "industrial",
              selectors=(("registry_id", "STRUC-05-021"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("ore_processing_plant", "STRUC-05-022", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 5, "ore_processing_plant", "industrial",
              selectors=(("registry_id", "STRUC-05-022"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    # Category 6: Bridges
    _assembly("psc_i_girder_bridge", "STRUC-06-002", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "psc_i_girder", "bridge", selectors=(("bridge_form", "psc_i_girder"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("cantilever_bridge", "STRUC-06-006", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "cantilever", "bridge", selectors=(("bridge_form", "cantilever"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("suspension_bridge", "STRUC-06-007", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "suspension", "bridge", selectors=(("bridge_form", "suspension"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("transport_cable_stayed", "STRUC-06-008", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "cable_stayed", "bridge", selectors=(("bridge_form", "cable_stayed"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("pedestrian_bridge", "STRUC-06-014", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "pedestrian", "bridge", selectors=(("bridge_form", "pedestrian"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("movable_bridge", "STRUC-06-020", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "movable", "bridge", selectors=(("bridge_form", "movable"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("floating_bridge", "STRUC-06-026", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "floating", "bridge", selectors=(("bridge_form", "floating"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("transporter_bridge", "STRUC-06-024", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "transporter", "bridge", selectors=(("bridge_form", "transporter"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    _assembly("utility_crossing_bridge", "STRUC-06-029", _TRANSPORT, "BridgeSpec", "generate_bridge_assembly",
              6, "utility_crossing", "bridge", selectors=(("bridge_form", "utility_crossing"),), alignment=True,
              aliases=(("width_m", "deck_width_m"), ("span_m", "span_length_m"))),
    # Category 7: Roads & Interchanges
    _assembly("highway", "STRUC-07-002", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "flexible_highway", "road", selectors=(("road_form", "flexible_highway"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("rigid_pqc_road", "STRUC-07-010", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "rigid_pqc", "road", selectors=(("road_form", "rigid_pqc"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("unpaved_haul_road", "STRUC-07-007", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "unpaved_haul", "road", selectors=(("road_form", "unpaved_haul"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("cycle_ped_path", "STRUC-07-016", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "cycle_ped_path", "road", selectors=(("road_form", "cycle_ped_path"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("road_intersection", "STRUC-07-018", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "intersection", "road", selectors=(("road_form", "intersection"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("road_roundabout", "STRUC-07-019", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "roundabout", "road", selectors=(("road_form", "roundabout"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("toll_weigh_plaza", "STRUC-07-021", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "toll_weigh_plaza", "road", selectors=(("road_form", "toll_weigh_plaza"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("barrier_noise_wall", "STRUC-07-024", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "barrier_noise_wall", "road", selectors=(("road_form", "barrier_noise_wall"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("bus_truck_terminal", "STRUC-07-026", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "bus_truck_terminal", "road", selectors=(("road_form", "bus_truck_terminal"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("signage_mast_gantry", "STRUC-07-028", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "signage_mast_gantry", "road", selectors=(("road_form", "signage_mast_gantry"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    _assembly("road_interchange", "ASSET-interchange", _TRANSPORT, "RoadCorridorSpec", "generate_road_corridor", 7,
              "interchange", "road", selectors=(("road_form", "interchange"),), alignment=True,
              aliases=(("width_m", "carriageway_width_m"),)),
    # Category 8: Railways & Transit
    _assembly("ballasted_rail", "STRUC-08-001", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "ballasted_rail", "railway", selectors=(("rail_form", "ballasted"),), alignment=True),
    _assembly("slab_track_rail", "STRUC-08-002", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "slab_track_rail", "railway", selectors=(("rail_form", "slab_track"),), alignment=True),
    _assembly("elevated_metro_rail", "STRUC-08-004", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "elevated_metro", "railway", selectors=(("rail_form", "elevated_metro"),), alignment=True),
    _assembly("monorail_maglev", "STRUC-08-006", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "monorail_maglev", "railway", selectors=(("rail_form", "monorail_maglev"),), alignment=True),
    _assembly("funicular_rack", "STRUC-08-008", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "funicular_rack", "railway", selectors=(("rail_form", "funicular_rack"),), alignment=True),
    _assembly("rail_station_depot", "STRUC-08-011", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "rail_station_depot", "railway", selectors=(("rail_form", "station_depot"),), alignment=True),
    _assembly("rail_yard_turntable", "STRUC-08-013", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "yard_turntable", "railway", selectors=(("rail_form", "yard_turntable"),), alignment=True),
    _assembly("cableway_ropeway", "STRUC-08-019", _TRANSPORT, "RailwayCorridorSpec", "generate_railway_corridor", 8,
              "cableway_ropeway", "railway", selectors=(("rail_form", "cableway"),), alignment=True),
    # Category 9: Tunnels
    _assembly("bored_tunnel", "ASSET-tunnel", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "bored_tunnel", "tunnel", selectors=(("tunnel_form", "tbm_bored"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("utility_water_tunnel", "STRUC-09-005", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "utility_water_tunnel", "tunnel", selectors=(("tunnel_form", "utility_water"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("immersed_tube_tunnel", "STRUC-09-007", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "immersed_tube", "tunnel", selectors=(("tunnel_form", "immersed_tube"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("cut_cover_tunnel", "STRUC-09-008", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "cut_cover_tunnel", "tunnel", selectors=(("tunnel_form", "cut_and_cover"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("natm_rock_tunnel", "STRUC-09-010", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "natm_rock_tunnel", "tunnel", selectors=(("tunnel_form", "natm_rock"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("rock_cavern", "STRUC-09-014", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "rock_cavern", "tunnel", selectors=(("tunnel_form", "rock_cavern"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("vent_escape_shaft", "STRUC-09-018", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "vent_escape_shaft", "tunnel", selectors=(("tunnel_form", "vent_escape_shaft"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("tunnel_portal_shelter", "STRUC-09-020", _TRANSPORT, "TunnelSpec", "generate_tunnel_assembly", 9,
              "portal_shelter", "tunnel", selectors=(("tunnel_form", "portal_shelter"),), alignment=True,
              aliases=(("width_m", "outer_diameter_m"), ("height_m", "overburden_depth_m"))),
    _assembly("deep_geological_repository", "STRUC-09-022", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 9, "deep_geological_repository", "tunnel",
              selectors=(("registry_id", "STRUC-09-022"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("underground_research_lab", "STRUC-09-023", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 9, "underground_research_lab", "tunnel",
              selectors=(("registry_id", "STRUC-09-023"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    # Category 10: Aviation
    _assembly("runway", "STRUC-10-002", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "runway", "aviation", alignment=True, aliases=(("width_m", "runway_width_m"),)),
    _assembly("apron_terminal", "STRUC-10-004", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "apron_terminal", "aviation", selectors=(("facility_form", "apron_terminal"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("hangar_atc", "STRUC-10-008", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "hangar_atc", "aviation", selectors=(("facility_form", "hangar_atc"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("aviation_fuel_farm", "STRUC-10-011", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "fuel_hydrant_farm", "aviation", selectors=(("facility_form", "fuel_hydrant_farm"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("helipad", "STRUC-10-013", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "helipad", "aviation", selectors=(("facility_form", "helipad"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("seaplane_dock", "STRUC-10-015", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "seaplane_dock", "aviation", selectors=(("facility_form", "seaplane_dock"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("dish_antenna_foundation", "STRUC-10-020", _TRANSPORT, "AviationSpec", "generate_aviation_facility", 10,
              "dish_foundation", "aviation", selectors=(("facility_form", "dish_foundation"),), alignment=True,
              aliases=(("width_m", "runway_width_m"),)),
    _assembly("spaceport", "STRUC-10-016", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 10, "spaceport", "aviation",
              selectors=(("registry_id", "STRUC-10-016"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("rocket_launch_pad", "STRUC-10-017", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 10, "rocket_launch_pad", "aviation",
              selectors=(("registry_id", "STRUC-10-017"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("rocket_vehicle_assembly", "STRUC-10-018", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 10, "rocket_vehicle_assembly", "aviation",
              selectors=(("registry_id", "STRUC-10-018"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("rocket_engine_test_stand", "STRUC-10-019", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 10, "rocket_engine_test_stand", "aviation",
              selectors=(("registry_id", "STRUC-10-019"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    # Category 11: Dams & Hydraulic Works
    _assembly("concrete_gravity_dam", "STRUC-11-001", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "gravity_dam", "dams_hydraulic", selectors=(("form", "gravity_dam"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("arch_dam", "STRUC-11-002", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "arch_dam", "dams_hydraulic", selectors=(("form", "arch_dam"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("buttress_dam", "STRUC-11-004", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "buttress_dam", "dams_hydraulic", selectors=(("form", "buttress_dam"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("embankment_dam", "STRUC-11-005", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "embankment_dam", "dams_hydraulic", selectors=(("form", "embankment_dam"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("inflatable_weir", "STRUC-11-013", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "inflatable_weir", "dams_hydraulic", selectors=(("form", "inflatable_weir"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("impoundment_basin", "STRUC-11-016", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "impoundment_basin", "dams_hydraulic", selectors=(("form", "impoundment_basin"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("tailrace_fishway", "STRUC-11-026", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "tailrace_fishway", "dams_hydraulic", selectors=(("form", "tailrace_fishway"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    _assembly("canal_lock", "STRUC-11-035", _SPECIAL, "DamHydraulicSpec", "generate_dam_hydraulic_project",
              11, "canal_lock", "dams_hydraulic", selectors=(("form", "canal_lock"),),
              aliases=(("height_m", "dam_height_m"), ("width_m", "base_width_m")), dem_profile=True),
    # Category 12: Water Supply & Environment
    _assembly("water_treatment_plant", "STRUC-12-001", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "water_treatment_plant", "water"),
    _assembly("intake_pump_station", "STRUC-12-003", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "intake_pump_station", "water", selectors=(("form", "intake_pump_station"),)),
    _assembly("wastewater_plant", "ASSET-wastewater", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "wastewater_stp", "water", selectors=(("form", "wastewater_stp"),)),
    _assembly("elevated_reservoir", "STRUC-12-009", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "elevated_service_reservoir", "water", selectors=(("form", "overhead_esr"),)),
    _assembly("well_shaft_baoli", "STRUC-12-015", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "well_shaft_baoli", "water", selectors=(("form", "well_shaft_baoli"),)),
    _assembly("stormwater_basin_suds", "STRUC-12-031", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "stormwater_basin_suds", "water", selectors=(("form", "stormwater_basin_suds"),)),
    _assembly("landfill_cell", "STRUC-12-039", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "landfill_cell", "water", selectors=(("form", "landfill_cell"),)),
    _assembly("mrf_slurry_cutoff", "STRUC-12-040", _SPECIAL, "WaterTreatmentSpec",
              "generate_water_treatment_project", 12, "mrf_slurry_cutoff", "water", selectors=(("form", "mrf_slurry_cutoff"),)),
    _assembly("waste_to_energy_plant", "STRUC-12-044", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 12, "waste_to_energy_plant", "water",
              selectors=(("registry_id", "STRUC-12-044"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    # Category 13: Coastal, Marine & Offshore
    _assembly("oil_lng_marine_terminal", "STRUC-13-004", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 13, "oil_lng_marine_terminal", "marine",
              selectors=(("registry_id", "STRUC-13-004"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("offshore_oil_gas_platform", "STRUC-13-032", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 13, "offshore_oil_gas_platform", "marine",
              selectors=(("registry_id", "STRUC-13-032"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("quay_wharf", "STRUC-13-009", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "quay_wharf", "marine", selectors=(("form", "quay_jetty"),), fidelity="curated_composite"),
    _assembly("mooring_dolphin", "STRUC-13-012", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "mooring_dolphin", "marine", selectors=(("form", "mooring_dolphin"),), fidelity="curated_composite"),
    _assembly("dry_dock_gate", "STRUC-13-013", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "dry_dock_gate", "marine", selectors=(("form", "dry_dock_gate"),), fidelity="curated_composite"),
    _assembly("breakwater_revetment", "STRUC-13-017", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "breakwater_revetment", "marine", selectors=(("form", "breakwater_revetment"),)),
    _assembly("tidal_barrage_island", "STRUC-13-026", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "tidal_barrage_island", "marine", selectors=(("form", "tidal_barrage_island"),), fidelity="curated_composite"),
    _assembly("marine_channel_reef", "STRUC-13-030", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "marine_channel_reef", "marine", selectors=(("form", "marine_channel_reef"),), fidelity="curated_composite"),
    _assembly("lighthouse_tower", "STRUC-13-031", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "lighthouse_tower", "marine", selectors=(("form", "lighthouse_tower"),)),
    _assembly("offshore_monopile", "STRUC-13-033", _SPECIAL, "MarineProjectSpec", "generate_marine_project", 13,
              "offshore_monopile", "marine", selectors=(("form", "offshore_monopile"),)),
    # Category 14: Energy, Power & Telecom
    _assembly("hydro_powerhouse", "STRUC-14-001", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "hydro_powerhouse", "energy_telecom", selectors=(("form", "hydro_powerhouse"),), fidelity="curated_composite",
              excluded=("turbine_height_m",)),
    _assembly("solar_pv_plant", "STRUC-14-005", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "solar_pv_plant", "energy_telecom", selectors=(("form", "solar_pv_plant"),), fidelity="curated_composite",
              excluded=("turbine_height_m",)),
    _assembly("csp_solar_tower", "STRUC-14-007", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "csp_solar_tower", "energy_telecom", selectors=(("form", "csp_solar_tower"),), fidelity="curated_composite",
              excluded=("turbine_height_m",)),
    _assembly("wind_turbine", "STRUC-14-008", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "wind_turbine", "energy_telecom", selectors=(("form", "wind_turbine_farm"),), aliases=(("height_m", "turbine_height_m"),)),
    _assembly("bess_pad", "STRUC-14-012", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "bess_pad", "energy_telecom", selectors=(("form", "bess_pad"),), fidelity="curated_composite",
              excluded=("turbine_height_m",)),
    _assembly("electrical_substation", "STRUC-14-013", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "electrical_substation", "energy_telecom", selectors=(("form", "hv_substation_pylon"),), fidelity="curated_composite",
              excluded=("turbine_height_m",)),
    _assembly("utility_pole", "STRUC-14-015", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "utility_pole", "energy_telecom", selectors=(("form", "utility_pole"),), excluded=("turbine_height_m",)),
    _assembly("duct_bank_vault", "STRUC-14-016", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "duct_bank_vault", "energy_telecom", selectors=(("form", "duct_bank_vault"),), excluded=("turbine_height_m",)),
    _assembly("pipeline_station", "STRUC-14-017", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "pipeline_station", "energy_telecom", selectors=(("form", "pipeline_station"),), excluded=("turbine_height_m",)),
    _assembly("district_plant", "STRUC-14-020", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "district_plant", "energy_telecom", selectors=(("form", "district_plant"),), excluded=("turbine_height_m",)),
    _assembly("telecom_tower", "STRUC-14-021", _SPECIAL, "EnergyTelecomSpec", "generate_energy_telecom_project",
              14, "telecom_tower", "energy_telecom", selectors=(("form", "telecom_tower"),), excluded=("turbine_height_m",)),
    _assembly("thermal_power_plant", "STRUC-14-003", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 14, "thermal_power_plant", "energy_telecom",
              selectors=(("registry_id", "STRUC-14-003"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("nuclear_power_plant", "STRUC-14-004", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 14, "nuclear_power_plant", "energy_telecom",
              selectors=(("registry_id", "STRUC-14-004"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    # Category 15: Geotechnical & Foundations
    _assembly("isolated_footing", "STRUC-15-001", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "isolated_footing", "geotechnical",
              selectors=(("footing_type", "isolated_sloped"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("combined_footing", "STRUC-15-002", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "combined_footing", "geotechnical",
              selectors=(("footing_type", "combined"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("strip_footing", "STRUC-15-003", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "strip_footing", "geotechnical",
              selectors=(("footing_type", "strip"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("strap_footing", "STRUC-15-004", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "strap_footing", "geotechnical",
              selectors=(("footing_type", "strap"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("raft_foundation", "STRUC-15-005", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "raft_foundation", "geotechnical",
              selectors=(("footing_type", "raft"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("ring_foundation", "STRUC-15-006", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "ring_foundation", "geotechnical",
              selectors=(("footing_type", "ring"),), excluded=("width_m", "length_m"), dem_profile=True),
    _assembly("grillage_foundation", "STRUC-15-007", "terrain_geotech", "ShallowFoundationSpec",
              "generate_shallow_foundation_system", 15, "grillage_foundation", "geotechnical",
              selectors=(("footing_type", "grillage"),), excluded=("inner_diameter_m", "outer_diameter_m"), dem_profile=True),
    _assembly("driven_pile_group", "STRUC-15-008", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "driven_pile_group", "geotechnical",
              selectors=(("system_type", "pile_group_driven"),), dem_profile=True),
    _assembly("bored_pile_group", "STRUC-15-009", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "bored_pile_group", "geotechnical",
              selectors=(("system_type", "pile_group_bored"),), dem_profile=True),
    _assembly("drilled_shaft", "STRUC-15-010", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "drilled_shaft", "geotechnical",
              selectors=(("system_type", "drilled_shaft"),), dem_profile=True),
    _assembly("caisson_well", "STRUC-15-011", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "caisson_well", "geotechnical",
              selectors=(("system_type", "caisson_well"),), dem_profile=True),
    _assembly("micropile_group", "STRUC-15-012", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "micropile_group", "geotechnical",
              selectors=(("system_type", "micropile"),), dem_profile=True),
    _assembly("helical_pile_group", "STRUC-15-013", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "helical_pile_group", "geotechnical",
              selectors=(("system_type", "helical_pile"),), dem_profile=True),
    _assembly("diaphragm_wall", "STRUC-15-014", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "diaphragm_wall", "geotechnical",
              selectors=(("system_type", "diaphragm_wall"),), dem_profile=True),
    _assembly("secant_pile_wall", "STRUC-15-015", "terrain_geotech", "DeepFoundationSpec",
              "generate_deep_foundation_system", 15, "secant_pile_wall", "geotechnical",
              selectors=(("system_type", "secant_wall"),), dem_profile=True),
    _assembly("gravity_retaining_wall", "STRUC-15-017", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "gravity_retaining_wall", "geotechnical",
              selectors=(("wall_type", "gravity"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("cantilever_retaining_wall", "STRUC-15-018", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "cantilever_retaining_wall", "geotechnical",
              selectors=(("wall_type", "cantilever"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("counterfort_retaining_wall", "STRUC-15-019", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "counterfort_retaining_wall", "geotechnical",
              selectors=(("wall_type", "counterfort"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("mse_retaining_wall", "STRUC-15-020", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "mse_retaining_wall", "geotechnical",
              selectors=(("wall_type", "mse_geogrid"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("gabion_retaining_wall", "STRUC-15-022", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "gabion_retaining_wall", "geotechnical",
              selectors=(("wall_type", "gabion"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("sheet_pile_wall", "STRUC-15-023", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "sheet_pile_wall", "geotechnical",
              selectors=(("wall_type", "sheet_pile_anchored"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("ground_improvement_zone", "STRUC-15-033", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "ground_improvement_zone", "geotechnical",
              selectors=(("wall_type", "soil_improvement"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("crib_retaining_wall", "STRUC-15-021", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "crib_wall", "geotechnical",
              selectors=(("wall_type", "crib_wall"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("soldier_pile_wall", "STRUC-15-024", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "soldier_pile", "geotechnical",
              selectors=(("wall_type", "soldier_pile"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("soil_nail_wall", "STRUC-15-025", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "soil_nail", "geotechnical",
              selectors=(("wall_type", "soil_nail"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("ground_anchor_shotcrete", "STRUC-15-026", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "ground_anchor_shotcrete", "geotechnical",
              selectors=(("wall_type", "ground_anchor_shotcrete"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("avalanche_shed", "STRUC-15-029", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "avalanche_shed", "geotechnical",
              selectors=(("wall_type", "avalanche_shed"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("slope_terracing", "STRUC-15-031", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "slope_terracing", "geotechnical",
              selectors=(("wall_type", "slope_terracing"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("cutoff_trench", "STRUC-15-032", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "cutoff_trench", "geotechnical",
              selectors=(("wall_type", "cutoff_trench"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("ground_freeze_wall", "STRUC-15-038", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 15, "ground_freeze_wall", "geotechnical",
              selectors=(("wall_type", "ground_freeze_wall"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    # Category 16: Agricultural & Landscape
    _assembly("landscape_retaining_wall", "STRUC-16-014", "terrain_geotech", "RetainingWallSpec",
              "generate_retaining_system", 16, "landscape_retaining_wall", "geotechnical",
              selectors=(("wall_type", "gravity"),), aliases=(("length_m", "wall_length_m"), ("height_m", "retained_height_m")), dem_profile=True),
    _assembly("landscape_water_feature", "STRUC-16-015", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 16, "landscape_water_feature", "building",
              selectors=(("registry_id", "STRUC-16-015"),), fidelity="curated_composite", arch_site=True),
    _assembly("landscape_pavilion", "STRUC-16-016", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 16, "landscape_pavilion", "building",
              selectors=(("registry_id", "STRUC-16-016"),), fidelity="curated_composite", arch_site=True),
    # Category 17: Defense, Emergency & Specialized
    _assembly("radome_observatory", "STRUC-17-004", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 17, "radome_observatory", "building",
              selectors=(("registry_id", "STRUC-17-004"),), fidelity="curated_composite", arch_site=True),
    _assembly("emergency_security_barrier", "STRUC-17-008", "structure_assembly_catalog", "EmergencyStructureSpec",
              "generate_emergency_structure", 17, "emergency_security_barrier", "building",
              selectors=(("form", "security_barrier"),), fidelity="curated_composite", arch_site=True),
    _assembly("tsunami_evac_tower", "STRUC-17-009", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 17, "tsunami_evac_tower", "building",
              selectors=(("registry_id", "STRUC-17-009"),), fidelity="curated_composite", arch_site=True),
    _assembly("emergency_cyclone_shelter", "STRUC-17-010", "structure_assembly_catalog", "EmergencyStructureSpec",
              "generate_emergency_structure", 17, "emergency_cyclone_shelter", "building",
              selectors=(("form", "cyclone_shelter"),), fidelity="curated_composite", arch_site=True),
    _assembly("seismic_base_isolation", "STRUC-17-011", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 17, "seismic_base_isolation", "geotechnical",
              selectors=(("registry_id", "STRUC-17-011"),), fidelity="curated_composite", arch_site=True),
    _assembly("acoustic_wind_tunnel", "STRUC-17-012", "structure_assembly_catalog", "MasterFormSpec",
              "generate_master_form_assembly", 17, "acoustic_wind_tunnel", "building",
              selectors=(("registry_id", "STRUC-17-012"),), fidelity="curated_composite", arch_site=True),
    _assembly("underground_missile_silo", "STRUC-17-003", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 17, "underground_missile_silo", "special_infra",
              selectors=(("registry_id", "STRUC-17-003"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
    _assembly("particle_accelerator_synchrotron", "STRUC-17-015", "structure_assembly_catalog", "VerifiedFacilityAssemblySpec",
              "generate_verified_facility_master_assembly", 17, "particle_accelerator_synchrotron", "special_infra",
              selectors=(("registry_id", "STRUC-17-015"),), excluded=("soil_bearing_kpa", "wind_speed_ms", "ground_elevation_m")),
)

_ARCHETYPE_DOMAINS = ([(6, "bridge")] * 6 + [(1, "building"), (2, "building"), (5, "building"),
                      (12, "water"), (15, "geotechnical"), (12, "water"), (7, "road"),
                      (12, "pipeline"), (17, "custom")])
_COMPILER = tuple(
    GeneratorCapability(
        f"compiler.{archetype}", f"ARCH-{archetype}", "universal_compiler", archetype, category,
        archetype, "curated_composite", "compiler", domain, SpecDimensions, "compile_universal_design",
        requires_alignment=domain in {"bridge", "road", "pipeline"},
        supports_dem_profile=domain == "bridge",
        required_inputs=("custom_modules",) if archetype == "custom_parametric" else (),
    ) for archetype, (category, domain) in zip(ALL_ARCHETYPES, _ARCHETYPE_DOMAINS, strict=True)
)
_UNIVERSAL_BLUEPRINT = GeneratorCapability(
    "compiler.universal_blueprint", "ARCH-custom_parametric", "universal_blueprint_compiler",
    "universal_blueprint", 17, "custom_parametric", "curated_composite", "compiler", "custom",
    SpecDimensions, "compile_universal_blueprint",
    requires_alignment=False, supports_dem_profile=False, required_inputs=(),
)
GENERATOR_CAPABILITY_MATRIX = MappingProxyType({cap.capability_id: cap for cap in (*_ASSEMBLIES, *_COMPILER, _UNIVERSAL_BLUEPRINT)})

_ADDITIONAL_BINDINGS = {
    "ARCH-custom_parametric": "compiler.custom_parametric",
    # Verified generatable Asset Catalog entries (14 total)
    "ASSET-building": "compiler.building_rcc_frame", "ASSET-bridge": "compiler.bridge_i_girder",
    "ASSET-flyover": "compiler.flyover_viaduct", "ASSET-pipeline": "compiler.pipeline_corridor",
    "ASSET-culvert": "compiler.box_culvert", "ASSET-road": "highway", "ASSET-railway": "ballasted_rail",
    "ASSET-dam": "concrete_gravity_dam", "ASSET-substation": "electrical_substation",
    "ASSET-solar_farm": "solar_pv_plant", "ASSET-retaining_wall": "cantilever_retaining_wall",
    # Category 1: Residential Buildings (single-family & multi-story RCC/masonry forms)
    "STRUC-01-002": "residential_house", "STRUC-01-003": "residential_house",
    "STRUC-01-004": "residential_house", "STRUC-01-005": "residential_house",
    "STRUC-01-006": "residential_house", "STRUC-01-007": "residential_house",
    "STRUC-01-008": "residential_house", "STRUC-01-009": "residential_house",
    "STRUC-01-010": "residential_house", "STRUC-01-015": "residential_apartment",
    "STRUC-01-016": "residential_apartment", "STRUC-01-017": "residential_apartment",
    "STRUC-01-018": "residential_apartment", "STRUC-01-019": "residential_house",
    "STRUC-01-020": "residential_house",
    # Category 2: Commercial & Hospitality
    "STRUC-02-002": "commercial_office", "STRUC-02-003": "compiler.building_steel_frame",
    "STRUC-02-004": "commercial_office", "STRUC-02-005": "steel_peb_shed",
    "STRUC-02-006": "commercial_office", "STRUC-02-007": "steel_peb_shed",
    "STRUC-02-008": "commercial_office", "STRUC-02-009": "steel_peb_shed",
    "STRUC-02-010": "commercial_office", "STRUC-02-011": "commercial_office",
    "STRUC-02-012": "commercial_office", "STRUC-02-015": "glulam_clt_hall",
    "STRUC-02-016": "steel_peb_shed", "STRUC-02-017": "commercial_office",
    "STRUC-02-018": "commercial_office", "STRUC-02-019": "commercial_office",
    "STRUC-02-020": "glulam_clt_hall", "STRUC-02-021": "civic_amphitheater",
    "STRUC-02-022": "commercial_office",
    # Category 3: Institutional & Civic
    "STRUC-03-001": "municipal_hall", "STRUC-03-002": "municipal_hall",
    "STRUC-03-003": "glulam_clt_hall", "STRUC-03-004": "municipal_hall",
    "STRUC-03-005": "municipal_hall", "STRUC-03-006": "municipal_hall",
    "STRUC-03-007": "municipal_hall", "STRUC-03-008": "glulam_clt_hall",
    "STRUC-03-009": "civic_amphitheater", "STRUC-03-010": "glulam_clt_hall",
    "STRUC-03-011": "civic_amphitheater",
    "STRUC-03-014": "municipal_hall", "STRUC-03-015": "municipal_hall",
    "STRUC-03-016": "municipal_hall", "STRUC-03-017": "municipal_hall",
    "STRUC-03-018": "municipal_hall", "STRUC-03-019": "municipal_hall",
    "STRUC-03-021": "municipal_hall", "STRUC-03-022": "municipal_hall",
    "STRUC-03-023": "municipal_hall", "STRUC-03-024": "municipal_hall",
    "STRUC-03-025": "municipal_hall", "STRUC-03-026": "municipal_hall",
    "STRUC-03-027": "municipal_hall", "STRUC-03-028": "civic_monument_arch",
    "STRUC-03-029": "civic_monument_arch", "STRUC-03-031": "civic_monument_arch",
    "STRUC-03-032": "civic_monument_arch", "STRUC-03-034": "sacred_sanctuary",
    "STRUC-03-035": "sacred_sanctuary", "STRUC-03-036": "sacred_sanctuary",
    "STRUC-03-037": "sacred_sanctuary", "STRUC-03-038": "sacred_sanctuary",
    "STRUC-03-039": "sacred_sanctuary",
    # Category 4: Sports & Recreation
    "STRUC-04-001": "indoor_sports_arena", "STRUC-04-004": "indoor_sports_arena",
    "STRUC-04-006": "indoor_sports_arena", "STRUC-04-007": "indoor_sports_arena",
    "STRUC-04-009": "indoor_sports_arena", "STRUC-04-010": "aquarium_habitat_plaza",
    "STRUC-04-011": "aquarium_habitat_plaza", "STRUC-04-012": "aquarium_habitat_plaza",
    "STRUC-04-013": "observation_skydeck", "STRUC-04-014": "aquarium_habitat_plaza",
    "STRUC-04-016": "ribbed_space_dome", "STRUC-04-019": "aquarium_habitat_plaza",
    "STRUC-04-020": "aquarium_habitat_plaza", "STRUC-04-021": "aquarium_habitat_plaza",
    # Category 5: Industrial & Storage (STRUC-05-012..019, 021, 022 stay gated process/mining)
    "STRUC-05-004": "steel_peb_shed", "STRUC-05-005": "steel_peb_shed",
    "STRUC-05-006": "steel_peb_shed", "STRUC-05-009": "silo_tank_farm",
    "STRUC-05-011": "factory_crane_bay", "STRUC-05-024": "chimney_cooling_tower",
    "STRUC-05-026": "pipe_rack_conveyor", "STRUC-05-027": "factory_crane_bay",
    # Category 6: Bridges, Viaducts & Crossings
    "STRUC-06-001": "psc_i_girder_bridge",
    "STRUC-06-003": "compiler.bridge_box_girder", "STRUC-06-004": "compiler.bridge_arch",
    "STRUC-06-005": "compiler.bridge_truss", "STRUC-06-009": "compiler.bridge_box_girder",
    "STRUC-06-010": "compiler.box_culvert", "STRUC-06-011": "compiler.flyover_viaduct",
    "STRUC-06-012": "psc_i_girder_bridge", "STRUC-06-013": "psc_i_girder_bridge",
    "STRUC-06-015": "pedestrian_bridge", "STRUC-06-016": "utility_crossing_bridge",
    "STRUC-06-017": "compiler.flyover_viaduct", "STRUC-06-021": "movable_bridge",
    "STRUC-06-022": "movable_bridge", "STRUC-06-023": "movable_bridge",
    "STRUC-06-025": "movable_bridge", "STRUC-06-027": "compiler.bridge_truss",
    "STRUC-06-028": "compiler.bridge_box_girder", "STRUC-06-030": "utility_crossing_bridge",
    "STRUC-06-031": "compiler.flyover_viaduct", "STRUC-06-032": "compiler.bridge_truss",
    # Category 7: Roads & Highways
    "STRUC-07-001": "highway", "STRUC-07-003": "highway", "STRUC-07-004": "highway",
    "STRUC-07-005": "highway", "STRUC-07-006": "rigid_pqc_road", "STRUC-07-008": "unpaved_haul_road",
    "STRUC-07-009": "highway", "STRUC-07-011": "rigid_pqc_road", "STRUC-07-015": "highway",
    "STRUC-07-017": "cycle_ped_path", "STRUC-07-020": "road_interchange",
    "STRUC-07-022": "toll_weigh_plaza", "STRUC-07-023": "bus_truck_terminal",
    "STRUC-07-025": "barrier_noise_wall", "STRUC-07-027": "bus_truck_terminal",
    "STRUC-07-029": "signage_mast_gantry",
    # Category 8: Railways & Transit
    "STRUC-08-003": "ballasted_rail", "STRUC-08-005": "slab_track_rail",
    "STRUC-08-007": "monorail_maglev", "STRUC-08-009": "funicular_rack",
    "STRUC-08-010": "monorail_maglev", "STRUC-08-012": "rail_station_depot",
    "STRUC-08-014": "rail_station_depot", "STRUC-08-015": "rail_yard_turntable",
    "STRUC-08-016": "rail_yard_turntable", "STRUC-08-017": "rail_yard_turntable",
    "STRUC-08-018": "rail_yard_turntable", "STRUC-08-020": "cableway_ropeway",
    "STRUC-08-021": "cableway_ropeway",
    # Category 9: Tunnels (STRUC-09-022, 09-023 stay gated deep nuclear/accelerator)
    "STRUC-09-001": "bored_tunnel", "STRUC-09-002": "bored_tunnel",
    "STRUC-09-003": "cut_cover_tunnel", "STRUC-09-004": "utility_water_tunnel",
    "STRUC-09-006": "utility_water_tunnel", "STRUC-09-009": "bored_tunnel",
    "STRUC-09-011": "utility_water_tunnel", "STRUC-09-012": "bored_tunnel",
    "STRUC-09-013": "natm_rock_tunnel", "STRUC-09-015": "rock_cavern",
    "STRUC-09-016": "cut_cover_tunnel", "STRUC-09-017": "cut_cover_tunnel",
    "STRUC-09-019": "vent_escape_shaft", "STRUC-09-021": "tunnel_portal_shelter",
    # Category 10: Aviation (STRUC-10-016..019 stay gated spaceport/rocket)
    "STRUC-10-001": "runway", "STRUC-10-003": "runway", "STRUC-10-005": "runway",
    "STRUC-10-006": "apron_terminal", "STRUC-10-007": "hangar_atc",
    "STRUC-10-009": "hangar_atc", "STRUC-10-010": "apron_terminal",
    "STRUC-10-012": "hangar_atc", "STRUC-10-014": "helipad",
    # Category 11: Dams & Hydraulic Works
    "STRUC-11-003": "arch_dam", "STRUC-11-006": "embankment_dam", "STRUC-11-007": "embankment_dam",
    "STRUC-11-008": "concrete_gravity_dam", "STRUC-11-009": "concrete_gravity_dam",
    "STRUC-11-010": "embankment_dam", "STRUC-11-011": "embankment_dam",
    "STRUC-11-012": "concrete_gravity_dam", "STRUC-11-014": "concrete_gravity_dam",
    "STRUC-11-015": "embankment_dam", "STRUC-11-017": "canal_lock", "STRUC-11-018": "canal_lock",
    "STRUC-11-019": "concrete_gravity_dam", "STRUC-11-020": "concrete_gravity_dam",
    "STRUC-11-021": "concrete_gravity_dam", "STRUC-11-022": "impoundment_basin",
    "STRUC-11-023": "concrete_gravity_dam", "STRUC-11-024": "concrete_gravity_dam",
    "STRUC-11-025": "concrete_gravity_dam", "STRUC-11-027": "tailrace_fishway",
    "STRUC-11-028": "canal_lock", "STRUC-11-029": "canal_lock", "STRUC-11-030": "canal_lock",
    "STRUC-11-031": "canal_lock", "STRUC-11-032": "canal_lock", "STRUC-11-033": "canal_lock",
    "STRUC-11-034": "canal_lock", "STRUC-11-036": "tailrace_fishway",
    # Category 12: Water Supply, Sanitation & Environment (STRUC-12-044 WtE stays gated)
    "STRUC-12-002": "water_treatment_plant", "STRUC-12-004": "intake_pump_station",
    "STRUC-12-005": "water_treatment_plant", "STRUC-12-006": "water_treatment_plant",
    "STRUC-12-007": "compiler.water_tank", "STRUC-12-010": "compiler.water_tank",
    "STRUC-12-011": "compiler.water_tank", "STRUC-12-012": "elevated_reservoir",
    "STRUC-12-013": "intake_pump_station", "STRUC-12-014": "compiler.pipeline_corridor",
    "STRUC-12-016": "well_shaft_baoli", "STRUC-12-017": "well_shaft_baoli",
    "STRUC-12-018": "well_shaft_baoli", "STRUC-12-019": "compiler.pipeline_corridor",
    "STRUC-12-020": "compiler.pipeline_corridor", "STRUC-12-021": "compiler.pipeline_corridor",
    "STRUC-12-022": "well_shaft_baoli", "STRUC-12-023": "well_shaft_baoli",
    "STRUC-12-024": "intake_pump_station", "STRUC-12-025": "wastewater_plant",
    "STRUC-12-026": "wastewater_plant", "STRUC-12-027": "wastewater_plant",
    "STRUC-12-028": "well_shaft_baoli", "STRUC-12-029": "wastewater_plant",
    "STRUC-12-030": "wastewater_plant", "STRUC-12-032": "stormwater_basin_suds",
    "STRUC-12-033": "stormwater_basin_suds", "STRUC-12-034": "stormwater_basin_suds",
    "STRUC-12-035": "stormwater_basin_suds", "STRUC-12-036": "stormwater_basin_suds",
    "STRUC-12-037": "compiler.box_culvert", "STRUC-12-038": "intake_pump_station",
    "STRUC-12-041": "mrf_slurry_cutoff", "STRUC-12-042": "mrf_slurry_cutoff",
    "STRUC-12-043": "mrf_slurry_cutoff", "STRUC-12-045": "landfill_cell",
    "STRUC-12-046": "mrf_slurry_cutoff",
    # Category 13: Coastal, Marine & Offshore (STRUC-13-004 LNG, 13-032 offshore platform stay gated)
    "STRUC-13-001": "quay_wharf", "STRUC-13-002": "quay_wharf", "STRUC-13-003": "dry_dock_gate",
    "STRUC-13-005": "quay_wharf", "STRUC-13-006": "dry_dock_gate", "STRUC-13-007": "quay_wharf",
    "STRUC-13-008": "quay_wharf", "STRUC-13-010": "quay_wharf", "STRUC-13-011": "quay_wharf",
    "STRUC-13-014": "dry_dock_gate", "STRUC-13-015": "dry_dock_gate", "STRUC-13-016": "dry_dock_gate",
    "STRUC-13-019": "quay_wharf", "STRUC-13-020": "breakwater_revetment",
    "STRUC-13-022": "breakwater_revetment", "STRUC-13-023": "tidal_barrage_island",
    "STRUC-13-025": "breakwater_revetment", "STRUC-13-027": "tidal_barrage_island",
    "STRUC-13-028": "tidal_barrage_island", "STRUC-13-029": "tidal_barrage_island",
    "STRUC-13-034": "mooring_dolphin", "STRUC-13-035": "marine_channel_reef",
    # Category 14: Energy & Telecom (STRUC-14-003 Thermal, 14-004 Nuclear explicitly stay gated)
    "STRUC-14-002": "hydro_powerhouse", "STRUC-14-006": "solar_pv_plant",
    "STRUC-14-009": "hydro_powerhouse", "STRUC-14-010": "hydro_powerhouse",
    "STRUC-14-011": "hydro_powerhouse", "STRUC-14-014": "electrical_substation",
    "STRUC-14-018": "pipeline_station", "STRUC-14-019": "pipeline_station",
    "STRUC-14-022": "telecom_tower", "STRUC-14-023": "telecom_tower",
    "STRUC-14-024": "dish_antenna_foundation", "STRUC-14-025": "duct_bank_vault",
    # Category 15: Geotechnical & Ground Improvement
    "STRUC-15-016": "drilled_shaft",
    "STRUC-15-027": "ground_anchor_shotcrete", "STRUC-15-028": "ground_anchor_shotcrete",
    "STRUC-15-030": "ground_improvement_zone", "STRUC-15-034": "ground_improvement_zone",
    "STRUC-15-035": "ground_improvement_zone", "STRUC-15-036": "ground_improvement_zone",
    "STRUC-15-037": "ground_improvement_zone",
    # Category 16: Agricultural & Landscape
    "STRUC-16-001": "steel_peb_shed", "STRUC-16-002": "steel_peb_shed",
    "STRUC-16-003": "silo_tank_farm", "STRUC-16-004": "silo_tank_farm",
    "STRUC-16-005": "steel_peb_shed", "STRUC-16-006": "steel_peb_shed",
    "STRUC-16-007": "steel_peb_shed", "STRUC-16-008": "canal_lock",
    "STRUC-16-009": "canal_lock", "STRUC-16-010": "landscape_pavilion",
    "STRUC-16-011": "landscape_retaining_wall", "STRUC-16-012": "unpaved_haul_road",
    "STRUC-16-013": "cycle_ped_path", "STRUC-16-017": "pedestrian_bridge",
    "STRUC-16-018": "landscape_pavilion", "STRUC-16-019": "landscape_pavilion",
    # Category 17: Defense & Emergency (STRUC-17-003 missile, 17-015 accelerator gated; former 17-017..019 formwork strips moved to Collection 8 COMP-C08-004..006)
    "STRUC-17-001": "emergency_cyclone_shelter", "STRUC-17-002": "emergency_cyclone_shelter",
    "STRUC-17-005": "emergency_cyclone_shelter", "STRUC-17-006": "radome_observatory",
    "STRUC-17-007": "radome_observatory", "STRUC-17-013": "acoustic_wind_tunnel",
    "STRUC-17-014": "radome_observatory", "STRUC-17-016": "compiler.bridge_truss",
}

_COMPOSITION_ONLY_STRUC: frozenset[str] = frozenset()

_FIDELITY_ALTERNATIVES = {
    "STRUC-06-008": ("compiler.bridge_cable_stayed",),
    "ARCH-custom_parametric": ("compiler.universal_blueprint",),
}


def _registry_contracts() -> dict[str, RegistryGenerationContract]:
    entries = {entry["registry_id"]: entry for entry in load_coverage_registry()["entries"]}
    bindings = {cap.registry_id: cap.capability_id for cap in GENERATOR_CAPABILITY_MATRIX.values()}
    bindings.update(_ADDITIONAL_BINDINGS)
    if bindings.keys() - entries.keys():
        raise ValueError("A generator binding references a missing registry ID.")
    master_labels = {entry["raw_label"]: key for key, entry in entries.items()
                     if entry["source_document"] == "master_structures"}
    contracts = {}
    for idx, (registry_id, entry) in enumerate(entries.items(), start=1):
        canonical = registry_id
        seen = {registry_id}
        while entries[canonical]["source_document"] == "master_structures" and entries[canonical].get("duplicate_of"):
            canonical = master_labels[entries[canonical]["duplicate_of"]]
            if canonical in seen:
                raise ValueError(f"Cyclic alias: {registry_id}")
            seen.add(canonical)
        capability_id = bindings.get(canonical)
        if capability_id:
            disposition, reason = "generation", None
        elif canonical in _COMPOSITION_ONLY_STRUC or entry["source_document"] == "component_list":
            disposition, reason = "composition_only", "Formwork liner or detail accessory; add to a host structure assembly."
        elif entry["source_document"] == "asset_catalog" and not entry.get("supports_generation"):
            disposition, reason = "site_reference_only", "The asset catalog defines this entry as a reference asset."
        else:
            disposition, reason = "requires_verified_generator", "No verified standalone binding for the catalog form."
        category = entry.get("category_number") or (GENERATOR_CAPABILITY_MATRIX[capability_id].category_number if capability_id else None)
        test_ref = str(entry.get("test_ref") or f"REG-{idx:03d}")
        contracts[registry_id] = RegistryGenerationContract(
            registry_id, canonical, entry["raw_label"], category,
            (capability_id, *_FIDELITY_ALTERNATIVES.get(canonical, ())) if capability_id else (),
            disposition, reason, test_ref=test_ref,
        )
    return contracts


REGISTRY_GENERATION_CONTRACTS = MappingProxyType(_registry_contracts())

REGISTRY_TEST_REFS = MappingProxyType(
    {registry_id: contract.test_ref for registry_id, contract in REGISTRY_GENERATION_CONTRACTS.items()}
)

CATEGORY_EXAMPLE_IDS_17: dict[int, str] = {
    1: "STRUC-01-001",
    2: "STRUC-02-001",
    3: "STRUC-03-001",
    4: "STRUC-04-003",
    5: "STRUC-05-005",
    6: "STRUC-06-002",
    7: "STRUC-07-004",
    8: "STRUC-08-011",
    9: "STRUC-09-004",
    10: "STRUC-10-004",
    11: "STRUC-11-001",
    12: "STRUC-12-004",
    13: "STRUC-13-010",
    14: "STRUC-14-005",
    15: "STRUC-15-001",
    16: "STRUC-16-001",
    17: "STRUC-17-010",
}

HISTORICAL_GATED_23_IDS: frozenset[str] = frozenset({
    "STRUC-05-012",
    "STRUC-05-013",
    "STRUC-05-014",
    "STRUC-05-015",
    "STRUC-05-016",
    "STRUC-05-017",
    "STRUC-05-018",
    "STRUC-05-019",
    "STRUC-05-021",
    "STRUC-05-022",
    "STRUC-09-022",
    "STRUC-09-023",
    "STRUC-10-016",
    "STRUC-10-017",
    "STRUC-10-018",
    "STRUC-10-019",
    "STRUC-12-044",
    "STRUC-13-004",
    "STRUC-13-032",
    "STRUC-14-003",
    "STRUC-14-004",
    "STRUC-17-003",
    "STRUC-17-015",
})

PROMOTED_23_IDS: frozenset[str] = HISTORICAL_GATED_23_IDS
GATED_23_IDS: frozenset[str] = frozenset()

if len(HISTORICAL_GATED_23_IDS) != 23:
    raise AssertionError(f"Expected 23 promoted facility IDs, got {len(HISTORICAL_GATED_23_IDS)}")
if GATED_23_IDS != frozenset(
    k for k, c in REGISTRY_GENERATION_CONTRACTS.items() if c.disposition == "requires_verified_generator"
):
    raise AssertionError("GATED_23_IDS drifted from REGISTRY_GENERATION_CONTRACTS requires_verified_generator set")
