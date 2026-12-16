"""Step 3 verification: Pre-geometry physics solvers drive geometry, foundations, rebar forces & connections."""

from __future__ import annotations

from types import SimpleNamespace

from app.domain.structure_intent import StructureGenerationIntent, ValidatedDesignBasis
from app.services.design.arch_generator import (
    CommercialOfficeSpec,
    ParkingGarageSpec,
    ResidentialBuildingSpec,
    generate_commercial_office,
    generate_parking_or_canopy,
    generate_residential_building,
)
from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa
from app.services.design.compositional_builder import compose_building_objects
from app.services.design.editable_model import geometry_spec_to_document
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
from app.services.design.structural_frames import (
    LongSpanSpec,
    PebShedSpec,
    generate_steel_peb_shed,
    generate_timber_long_span_roof,
)
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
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
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import SemanticDesignProfile, UniversalStructuralSpec


def _dummy_project(project_type: str = "building", project_id: int = 999):
    return SimpleNamespace(
        id=project_id,
        project_type=project_type,
        project_name="Physics Verification Project",
        longitude=77.5946,
        latitude=12.9716,
        center_lng=77.5946,
        center_lat=12.9716,
        origin_lng=None,
        origin_lat=None,
        offset_h_m=None,
        elevation_m=900.0,
        site_polygon_geojson=None,
        alignment_geojson=None,
        site_analysis={"soil_bearing_kpa": 200.0},
    )


def _dummy_scenario(scenario_id: int = 1):
    return SimpleNamespace(id=scenario_id, name="Baseline", input_parameters_json={})


def test_all_standard_domain_generators_attach_solved_physics():
    outputs = [
        generate_steel_peb_shed(PebShedSpec()),
        generate_timber_long_span_roof(LongSpanSpec()),
        generate_residential_building(ResidentialBuildingSpec()),
        generate_commercial_office(CommercialOfficeSpec()),
        generate_parking_or_canopy(ParkingGarageSpec()),
        generate_shallow_foundation_system(ShallowFoundationSpec()),
        generate_deep_foundation_system(DeepFoundationSpec()),
        generate_retaining_system(RetainingWallSpec()),
        generate_bridge_assembly(BridgeSpec()),
        generate_road_corridor(RoadCorridorSpec()),
        generate_railway_corridor(RailwayCorridorSpec()),
        generate_tunnel_assembly(TunnelSpec()),
        generate_aviation_facility(AviationSpec()),
        generate_dam_hydraulic_project(DamHydraulicSpec()),
        generate_water_treatment_project(WaterTreatmentSpec()),
        generate_marine_project(MarineProjectSpec()),
        generate_industrial_project(IndustrialProjectSpec()),
        generate_energy_telecom_project(EnergyTelecomSpec()),
    ]
    for res in outputs:
        assert isinstance(res.get("solved_physics"), dict) and res["solved_physics"], f"Missing solved_physics on {res}"


def test_all_17_master_categories_attach_solved_physics():
    catalog = build_master_structure_catalog()["items"]
    seen_cats: set[int] = set()
    for item in catalog:
        cnum = int(item["category_number"])
        if cnum in seen_cats or item.get("implementation_status") == "duplicated_alias":
            continue
        seen_cats.add(cnum)
        res = generate_master_structure(item["registry_id"])
        assert isinstance(res.get("solved_physics"), dict) and res["solved_physics"], f"Missing solved_physics for category {cnum} ({item['registry_id']})"
    assert seen_cats == set(range(1, 18))


def test_compiler_and_bridge_cages_receive_solved_analysis_forces():
    # 1. Universal compiler RCC frame -> 1D cages carry FEA design_forces + has_structural_analysis_forces
    rcc_spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        soil_bearing_kpa=180.0,
        wind_speed_ms=44.0,
        seismic_zone="IV",
        live_load_kpa=4.0,
    )
    compiled = compile_universal_design(rcc_spec)
    assert isinstance(compiled.get("solved_physics"), dict)
    assert isinstance(compiled["derived"].get("solved_physics"), dict)
    col_cages = [
        o for o in compiled["geometry_spec"]["objects"]
        if str(o.get("name", "")).startswith("col_rebar_")
    ]
    assert col_cages, "Expected col_rebar_* objects in compiled RCC frame"
    meta0 = col_cages[0]["metadata"]
    assert meta0.get("has_structural_analysis_forces") is True
    assert isinstance(meta0.get("design_forces"), dict)
    assert float(meta0["design_forces"].get("N_u_kn", 0.0)) > 0.0

    # 2. Transport bridge generator -> br-pier-1-rebar carries pier FEA design_forces
    br = generate_bridge_assembly(BridgeSpec(span_length_m=42.0))
    pier_cage = next(c for c in br["components"] if c["id"] == "br-pier-1-rebar")
    assert pier_cage["metadata"]["has_structural_analysis_forces"] is True
    assert float(pier_cage["metadata"]["design_forces"]["N_u_kn"]) > 1000.0

    # 3. Compiler bridge -> circular pier cage carries pier FEA design_forces
    br_comp = compile_universal_design(
        UniversalStructuralSpec(
            archetype="bridge_i_girder",
            project_type="bridge",
            foundation_type="pile_group",
        )
    )
    assert isinstance(br_comp.get("solved_physics"), dict)
    c_rebar = [o for o in br_comp["geometry_spec"]["objects"] if "_rebar_" in str(o.get("name", "")) and o["metadata"].get("circular_pier_cage")]
    assert c_rebar
    assert c_rebar[0]["metadata"]["has_structural_analysis_forces"] is True
    assert float(c_rebar[0]["metadata"]["design_forces"]["N_u_kn"]) > 500.0


def test_monotonic_physics_driven_sizing_and_qa_gate():
    # 1. Shallow footing widens & thickens under higher column load / weaker soil
    f_light = generate_shallow_foundation_system(ShallowFoundationSpec(column_load_kn=800.0, soil_bearing_kpa=200.0))
    f_heavy = generate_shallow_foundation_system(ShallowFoundationSpec(column_load_kn=2800.0, soil_bearing_kpa=120.0))
    assert f_heavy["solved_physics"]["width_m"] > f_light["solved_physics"]["width_m"]
    assert f_heavy["components"][0]["universal"]["geometry"]["width_mm"] > f_light["components"][0]["universal"]["geometry"]["width_mm"]

    # 2. Deep tunnel lining thickens automatically under high overburden and remains safe
    t_shallow = generate_tunnel_assembly(TunnelSpec(outer_diameter_m=10.0, overburden_depth_m=15.0, concrete_fck_mpa=35.0))
    t_deep = generate_tunnel_assembly(
        TunnelSpec(
            outer_diameter_m=10.0,
            overburden_depth_m=140.0,
            concrete_fck_mpa=35.0,
            alignment=ParametricAlignmentSpec(
                waypoints_xy=[(0.0, 0.0), (80.0, 0.0)],
                start_elevation_m=-140.0,
                ground_elevation_m=0.0,
                station_interval_m=10.0,
            ),
        )
    )
    assert t_deep["solved_physics"]["recommended_lining_thickness_m"] > t_shallow["solved_physics"]["recommended_lining_thickness_m"]
    assert t_deep["calculations"]["tunnel_lining"]["lining_safe"] is True

    # 3. Breakwater tetrapod scales with significant wave height
    m_calm = generate_marine_project(MarineProjectSpec(form="breakwater_revetment", sig_wave_height_m=3.0))
    m_storm = generate_marine_project(MarineProjectSpec(form="breakwater_revetment", sig_wave_height_m=8.0))
    assert m_storm["solved_physics"]["recommended_armor_size_m"] > m_calm["solved_physics"]["recommended_armor_size_m"]
    t_calm = next(c for c in m_calm["components"] if c["id"] == "mar-tetrapod-1")
    t_storm = next(c for c in m_storm["components"] if c["id"] == "mar-tetrapod-1")
    assert t_storm["geometry"]["size"][0] > t_calm["geometry"]["size"][0]

    # 4. Wind turbine foundation scales with wind speed
    w_base = generate_energy_telecom_project(EnergyTelecomSpec(form="wind_turbine_farm", wind_speed_ms=40.0))
    w_cyclone = generate_energy_telecom_project(EnergyTelecomSpec(form="wind_turbine_farm", wind_speed_ms=75.0))
    assert w_cyclone["solved_physics"]["recommended_foundation_diameter_m"] > w_base["solved_physics"]["recommended_foundation_diameter_m"]
    assert w_cyclone["components"][0]["geometry"]["size"][0] > w_base["components"][0]["geometry"]["size"][0]

    # 5. Compositional RCC building under weaker soil produces larger safe footings AND passes strict Pre-Save BIM QA Gate
    good_soil_spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        soil_bearing_kpa=300.0,
        semantic_profile=SemanticDesignProfile(include_mepf=True),
    )
    weak_soil_spec = UniversalStructuralSpec(
        archetype="building_rcc_frame",
        project_type="building",
        foundation_type="stepped_footing",
        soil_bearing_kpa=110.0,
        seismic_zone="V",
        semantic_profile=SemanticDesignProfile(include_mepf=True),
    )
    good_objs, good_der = compose_building_objects(good_soil_spec)
    weak_objs, weak_der = compose_building_objects(weak_soil_spec)
    assert "mepf_physics" in good_der and "mepf_physics" in weak_der
    assert weak_der["solved_physics"]["footing_plan_m"][0] > good_der["solved_physics"]["footing_plan_m"][0]

    compiled_weak = compile_universal_design(weak_soil_spec)
    doc_weak = geometry_spec_to_document(_dummy_project(), _dummy_scenario(), compiled_weak["geometry_spec"])
    qa_res = enforce_pre_save_bim_qa(
        doc_weak,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
    )
    assert qa_res["passed"] is True, qa_res


def test_unified_router_propagates_design_basis_physics():
    router = UnifiedStructureRouter()
    proj = _dummy_project("building", 998)
    scen = _dummy_scenario(1)
    intent = StructureGenerationIntent(
        capability_id="compiler.building_rcc_frame",
        archetype="building_rcc_frame",
        design_basis=ValidatedDesignBasis(
            soil_bearing_kpa=140.0,
            wind_speed_ms=52.0,
            seismic_zone="IV",
            live_load_kpa=4.0,
        ),
    )
    prepared = router.prepare(proj, intent)
    doc, out = router.build_model(proj, scen, prepared)
    assert isinstance(out.get("solved_physics"), dict)
    assert out["solved_physics"]["soil_bearing_kpa"] == 140.0
    assert doc["metadata"]["solved_physics"]["wind_speed_ms"] == 52.0
    assert out["engineering_evaluation"]["bim_qa_gate"]["passed"] is True
