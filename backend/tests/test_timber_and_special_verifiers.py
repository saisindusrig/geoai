"""W4-M4 Tests: 9-Family Verifier Matrix, Timber & Special Verifiers, 24-Node DAG Negatives,
Bolt-to-Hole 0.0 mm & .nc1 Parity, and 17 Discipline Builder Module Audits.
"""

from __future__ import annotations

import ast
import copy
import math
from pathlib import Path
from typing import Any

import pytest

from app.services.design.arch_generator import ResidentialBuildingSpec, generate_residential_building
from app.services.design.arch_spatial_engine import SpatialProgramSpec, generate_arch_spatial_model
from app.services.design.civil_bridge_rail_engine import MovingLoadRequest, solve_moving_load_envelopes
from app.services.design.civil_corridor_and_hydrology import (
    CorridorTemplateSpec,
    compute_rational_runoff_m3_s,
)
from app.services.design.foundation_system import ISFlexureSection, is_rectangular_flexure
from app.services.design.frame_loads import LoadCase
from app.services.design.geotech_calculations import ShallowBearingRequest, compute_shallow_bearing_settlement
from app.services.design.mepf_electrical_etap import ElectricalDesignConfig, run_etap_electrical_study
from app.services.design.mepf_network_solver import DuctSegmentSpec, solve_hvac_duct_tree
from app.services.design.rcc_design_engine import RccBeamInput, design_rcc_beam
from app.services.design.rebar_generator import ReinforcedBeamSpec, generate_reinforced_beam
from app.services.design.road_generator import generate as generate_road
from app.services.design.special_infra_calculations import (
    BreakwaterArmorRequest,
    GravityDamStabilityRequest,
    TankSiloHoopRequest,
    TowerWindRequest,
    calculate_breakwater_armor,
    calculate_gravity_dam_stability,
    calculate_tank_silo_hoop,
    calculate_tower_wind_overturning,
)
from app.services.design.special_infra_generator import DamHydraulicSpec, generate_dam_hydraulic_project
from app.services.design.steel_archetypes import build_peb_warehouse
from app.services.design.steel_is800_design import check_beam_flexure_shear
from app.services.design.steel_math_to_bim_gates import evaluate_math_to_bim_gates
from app.services.design.steel_sections_catalog import get_section
from app.services.design.steel_sheet_generator import generate_peb_warehouse_2d_sheets
from app.services.design.structural_solver import FrameMember, FrameNode, solve_3d_frame
from app.services.design.timber_design_engine import TimberDesignInput, design_timber_member
from app.services.design.transport_alignment import ParametricAlignmentSpec, ResolvedAlignment
from app.services.design.transport_calculations import BridgeDeckScourRequest, calculate_bridge_deck_and_scour
from app.services.design.transport_generator import RoadCorridorSpec, generate_road_corridor
from app.services.exports.dstv_export import render_dstv_part, extract_dstv_parts, verify_dstv_hole_parity
from app.services.governance.dependency_graph import (
    ContradictoryAssumptionsError,
    CouplingNonconvergenceError,
    DependencyGraph,
    MULTIDISCIPLINE_DEPENDENCY_GRAPH,
    MissingHandlerError,
    build_default_multidiscipline_handlers,
    propagate_draft_mutation,
    propagate_studio_mutation,
)
from app.services.governance.multidiscipline_verifiers import VERIFIER_REGISTRY, get_verifier


# ===========================================================================
# 1. Timber (EN 1995-1-1 & IS 883) & Special Infra Verifiers (9-Family Matrix)
# ===========================================================================


def test_timber_and_special_verifiers_zero_design_imports():
    v_path = Path(__file__).resolve().parents[1] / "app" / "services" / "governance" / "timber_and_special_verifiers.py"
    tree = ast.parse(v_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("app.services.design")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("app.services.design")


def test_timber_design_engine_and_verifier_en1995_and_is883():
    # EN 1995-1-1 Glulam GL28h
    res_en = design_timber_member(
        TimberDesignInput(
            code="EN1995",
            grade="GL28h",
            b_mm=200.0,
            h_mm=640.0,
            length_m=10.0,
            effective_length_m=6.0,
            m_ed_knm=120.0,
            v_ed_kn=60.0,
            n_ed_kn=140.0,
            bearing_force_kn=75.0,
            bearing_length_mm=200.0,
            bolt_diameter_mm=20.0,
            n_bolts=6,
            n_shear_planes=2,
            connection_force_kn=65.0,
        )
    )
    assert res_en["passed"] is True
    assert len(res_en["audit_entries"]) == 5
    assert 0.0 < res_en["k_c"] <= 1.0

    verifier = get_verifier("timber")
    iv_ok = verifier.verify({}, {"timber_density_kg_m3": 460.0}, copy.deepcopy(res_en["solver_results"]))
    assert iv_ok.passed is True, iv_ok.blockers

    # Tamper >1.0% -> must fail
    tampered = copy.deepcopy(res_en["solver_results"])
    tampered["connection_johansen"]["fv_rd_total_kn"] *= 1.05
    iv_bad = verifier.verify({}, {"timber_density_kg_m3": 460.0}, tampered)
    assert iv_bad.passed is False

    # IS 883 Group A
    res_is = design_timber_member(
        TimberDesignInput(
            code="IS883",
            grade="IS883_GROUP_A",
            b_mm=150.0,
            h_mm=300.0,
            length_m=4.0,
            m_ed_knm=22.0,
            v_ed_kn=18.0,
            n_ed_kn=45.0,
            bearing_force_kn=25.0,
            bearing_length_mm=150.0,
        )
    )
    assert res_is["passed"] is True
    iv_is = verifier.verify({}, {"timber_density_kg_m3": 750.0}, copy.deepcopy(res_is["solver_results"]))
    assert iv_is.passed is True, iv_is.blockers


def test_special_infra_verifier_4_domains_pass_and_tamper_fail():
    dam_req = GravityDamStabilityRequest(dam_height_m=30.0, water_depth_m=27.0, crest_width_m=5.0, base_width_m=22.0)
    dam_res = calculate_gravity_dam_stability(dam_req)

    tank_req = TankSiloHoopRequest(tank_diameter_m=12.4, liquid_depth_m=6.0, wall_thickness_m=0.24)
    tank_res = calculate_tank_silo_hoop(tank_req)

    bw_req = BreakwaterArmorRequest(sig_wave_height_m=4.5, hudson_kd=7.0, cot_alpha=2.0)
    bw_res = calculate_breakwater_armor(bw_req)

    twr_req = TowerWindRequest(tower_height_m=105.0, rotor_thrust_kn=620.0, shaft_wind_udl_kn_m=4.5, foundation_diameter_m=20.0, total_vertical_weight_kn=14500.0)
    twr_res = calculate_tower_wind_overturning(twr_req)

    payload = {
        "gravity_dam": {**dam_req.model_dump(), **dam_res},
        "tank_hoop": {**tank_req.model_dump(), **tank_res},
        "breakwater_hudson": {**bw_req.model_dump(), **bw_res},
        "tower_overturning": {**twr_req.model_dump(), **twr_res},
    }
    verifier = get_verifier("special_infra")
    assert verifier.verify({}, {}, copy.deepcopy(payload)).passed is True

    # >1% tamper on Hudson armor weight fails
    bad = copy.deepcopy(payload)
    bad["breakwater_hudson"]["required_unit_weight_kn"] *= 1.03
    assert verifier.verify({}, {}, bad).passed is False


def test_9_family_verifier_registry_completeness():
    # 7 registry keys + 2 sub-families (bridges & geotech via civil; steel & rcc; timber; arch; mepf; special_infra) = 9 families
    expected_keys = {"architecture", "structural_steel", "structural_rcc", "timber", "mepf", "civil", "special_infra"}
    assert set(VERIFIER_REGISTRY.keys()) == expected_keys
    assert get_verifier("structural", "steel") is VERIFIER_REGISTRY["structural_steel"]
    assert get_verifier("structural", "rcc") is VERIFIER_REGISTRY["structural_rcc"]
    assert get_verifier("structural", "timber") is VERIFIER_REGISTRY["timber"]
    assert get_verifier("civil", "dam") is VERIFIER_REGISTRY["special_infra"]
    assert get_verifier("civil", "geotech") is VERIFIER_REGISTRY["civil"]
    assert get_verifier("architecture") is VERIFIER_REGISTRY["architecture"]
    assert get_verifier("mepf") is VERIFIER_REGISTRY["mepf"]


# ===========================================================================
# 2. Full 24-Node DAG, Coupled Soil Loop & Negative Tests
# ===========================================================================


def test_full_24_node_dag_handlers_and_soil_coupling_convergence():
    state: dict[str, Any] = {
        "footprint_width_m": 24.0,
        "footprint_depth_m": 18.0,
        "num_storeys": 4,
        "floor_to_floor_m": 3.6,
        "soil_sbc_kpa": 180.0,
        "wind_speed_ms": 44.0,
        "enable_soil_coupling": True,
    }
    handlers = build_default_multidiscipline_handlers()
    assert len(handlers) == 24
    res = propagate_draft_mutation(
        "draft-24-ok",
        1,
        state,
        trigger_node="site_survey_and_terrain",
        handlers=handlers,
    )
    assert len(res["recalculated_nodes"]) == 24
    assert res["coupling"]["converged"] is True
    assert res["coupling"]["rel_delta"] <= 0.01
    assert res["coupling"]["iterations"] <= 5
    assert len(state["dag_audit_log"]) >= 1


def test_dag_negative_nonconvergence_contradictions_missing_handler_and_cycle():
    handlers = build_default_multidiscipline_handlers()

    # 1. Coupling nonconvergence (COUPLING_NONCONVERGENCE)
    osc_state: dict[str, Any] = {
        "soil_sbc_kpa": 150.0,
        "enable_soil_coupling": True,
    }

    def _diverging_frame(st: dict[str, Any]) -> None:
        step = int(st.get("_osc_step", 0)) + 1
        st["_osc_step"] = step
        st["frame_reactions"] = {"Pu_kn": 600.0 * (1.25 ** step), "Mu_knm": 90.0 * (1.25 ** step), "Vu_kn": 40.0}

    bad_handlers = {**handlers, "frame_topology_and_2nd_order_analysis": _diverging_frame}
    with pytest.raises(CouplingNonconvergenceError, match="COUPLING_NONCONVERGENCE"):
        propagate_studio_mutation(
            "site_survey_and_terrain",
            osc_state,
            handlers=bad_handlers,
            enable_soil_coupling=True,
            max_coupling_iterations=5,
        )

    # 2. Contradictory assumptions (soil_sbc_kpa vs soil_bearing_kpa)
    with pytest.raises(ContradictoryAssumptionsError, match="Contradictory assumptions"):
        propagate_studio_mutation(
            "geotech_stratigraphy_and_fem",
            {"soil_sbc_kpa": 120.0, "soil_bearing_kpa": 280.0},
            handlers=handlers,
        )

    # 3. Missing handler rejection
    partial_handlers = {k: v for k, v in handlers.items() if k != "piece_mark_bom"}
    with pytest.raises(MissingHandlerError, match="MISSING_HANDLER"):
        propagate_studio_mutation(
            "arch_spatial_program_and_massing",
            {},
            handlers=partial_handlers,
            require_handlers=True,
        )

    # 4. Cycle rejection
    with pytest.raises(ValueError, match="Cycle detected"):
        DependencyGraph((("n1", "n2"), ("n2", "n3"), ("n3", "n1")))


# ===========================================================================
# 3. Steel Bolt-to-Hole (0.0 mm) & .nc1 Parity + Dynamic SVG
# ===========================================================================


def test_steel_bolt_to_hole_0mm_and_dstv_nc1_parity():
    # Heavy crane PEB forces M24 endplate bolts -> must get 26.0 mm holes (0.0 mm mismatch), NOT 22.0 mm
    peb = build_peb_warehouse(
        width_m=36.0, depth_m=42.0, eave_height_m=10.5, bay_count=7, include_crane=True, crane_capacity_t=25.0
    )
    gate_res = evaluate_math_to_bim_gates({"components": peb["components"]}, require_completeness=False)
    assert gate_res["gate2_passed"] is True, gate_res["violations"]

    parity = verify_dstv_hole_parity({"components": peb["components"]})
    assert parity["passed"] is True, parity["mismatches"]

    # Negative: M24 bolt in 22 mm hole MUST fail closed
    bad_doc = {
        "components": [
            {
                "id": "ep-bad",
                "name": "Bad Endplate",
                "layer": "gusset_plates",
                "category": "gusset_plate",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.24, 0.52, 0.022]},
                "transform": {"position": [0.0, 0.0, 5.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "metadata": {
                    "piece_mark": "EP-BAD",
                    "steel_profile": "PLATE",
                    "bolt_count": 8,
                    "bolt_dia_mm": 24,
                    "hole_dia_mm": 22.0,
                    "connection_clearance": {
                        "bolt_diameter_mm": 24.0,
                        "hole_diameter_mm": 22.0,
                        "hole_category": "structural_hsfg",
                        "pitch_mm": 70.0,
                        "edge_distance_mm": 45.0,
                        "wrench_clearance_mm": 125.0,
                        "erection_shim_mm": 6.0,
                    },
                },
            },
            {
                "id": "bolts-bad",
                "name": "M24 HSFG Bolts",
                "layer": "bolts_fasteners",
                "category": "bolts_fasteners",
                "host_component_id": "ep-bad",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.04, 0.04, 0.09]},
                "transform": {"position": [0.0, 0.0, 5.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "metadata": {"hsfg_bolt_group": True, "bolt_dia_mm": 24, "host_component_id": "ep-bad"},
            },
        ]
    }
    bad_gates = evaluate_math_to_bim_gates(bad_doc)
    assert bad_gates["gate2_passed"] is False
    bad_codes = {v["code"] for v in bad_gates["violations"]}
    assert "GATE2_BOLT_HOLE_MISMATCH" in bad_codes
    assert "GATE2_CROSS_PART_BOLT_HOLE_MISMATCH" in bad_codes

    # Dynamic SVG labels match anchor count & diameter
    sheets = generate_peb_warehouse_2d_sheets(
        width_m=24.0, depth_m=30.0, eave_height_m=8.0, ridge_h_m=9.8, bay_count=5, roof_slope_deg=8.0,
        roof_system="peb_portal", include_crane=False, assembly_id="svg-dyn",
        col_label="PEB-COL", raf_label="PEB-RAF", purlin_label="Z200", girt_label="C175",
        col_d_mm=500.0, raf_d_eave_mm=500.0, raf_d_ridge_mm=320.0, ep_w_mm=240.0, ep_h_mm=600.0, ep_thk_mm=28.0,
        bolt_size="M24", bolt_class="10.9S", mu_eave_knm=180.0, vu_eave_kn=70.0, ep_ur=0.72, f_kink_kn=90.0,
        ridge_tb_kn=60.0, ridge_tdb_kn=120.0, ridge_ur=0.50,
        fdn_design={"lp_mm": 600.0, "bp_mm": 450.0, "ts_mm": 32.0, "anchor_dia_mm": 24, "hef_mm": 450.0, "pedestal_size_m": [0.7, 0.7, 1.0], "pad_size_m": [2.4, 2.4, 0.6]},
        pu_col_kn=320.0, bp_ur=0.65, lug_ur=0.45, gus_ur=0.52,
        ep_bolt_rows=5, ep_bolt_count=10, ridge_ep_thk_mm=28.0, anchor_count=6, anchor_hole_dia_mm=30.0,
    )
    svg_all = "\n".join(str(s.get("svg") or s.get("svg_markup") or "") for s in sheets)
    assert "10x M24" in svg_all
    assert "6x Ø30 ANCHOR HOLES" in svg_all
    assert "28 mm" in svg_all


# ===========================================================================
# 4. 17 Discipline Builder Modules Audit (Benchmark + Invalid + Changed Param)
# ===========================================================================


def test_17_builder_modules_benchmark_invalid_and_changed_parameter():
    # 1. Arch Spatial Engine
    sp_a = generate_arch_spatial_model(SpatialProgramSpec(building_width_m=20.0, building_depth_m=14.0, num_storeys=2))
    sp_b = generate_arch_spatial_model(SpatialProgramSpec(building_width_m=28.0, building_depth_m=14.0, num_storeys=2))
    assert sp_b.metrics["gross_floor_area_m2"] > sp_a.metrics["gross_floor_area_m2"]
    with pytest.raises(Exception):
        SpatialProgramSpec(building_width_m=-5.0)

    # 2. Arch Generator
    ag_a = generate_residential_building(ResidentialBuildingSpec(width_m=12.0, depth_m=10.0, floors=2))
    ag_b = generate_residential_building(ResidentialBuildingSpec(width_m=16.0, depth_m=10.0, floors=3))
    assert len(ag_b["components"]) > len(ag_a["components"])
    with pytest.raises(Exception):
        ResidentialBuildingSpec(floors=0)

    # 3. Frame Loads
    lc = LoadCase(name="DL1", source="IS 875 Part 1", horizontal_n=5000.0)
    assert lc.horizontal_n == 5000.0
    with pytest.raises(Exception):
        LoadCase(name="EMPTY", source="IS 875 Part 1")

    # 4. Structural Solver
    n1 = [FrameNode(1, 0, 0, 0, fixed=True), FrameNode(2, 0, 0, 4.0, fixed=False)]
    m1 = [FrameMember("c1", 1, 2, "column", 2e8, 7.7e7, 0.01, 1e-4, 1e-4, 1e-5)]
    sol_a = solve_3d_frame(n1, m1, nodal_loads={2: (20.0, 0.0, -100.0, 0, 0, 0)})
    sol_b = solve_3d_frame(n1, m1, nodal_loads={2: (40.0, 0.0, -100.0, 0, 0, 0)})
    assert sol_b["displacements"][2]["ux_mm"] > sol_a["displacements"][2]["ux_mm"]
    with pytest.raises(ValueError):
        solve_3d_frame([], m1)
    with pytest.raises(ValueError):
        solve_3d_frame(n1, [FrameMember("bad", 1, 2, "column", -1.0, 7.7e7, 0.01, 1e-4, 1e-4, 1e-5)])

    # 5. Steel IS800 Design
    sec = get_section("ISMB 350", "SP6_1964")
    st_a = check_beam_flexure_shear(section=sec, mu_knm=80.0, vu_kn=40.0, grade="E250BR")
    st_b = check_beam_flexure_shear(section=sec, mu_knm=160.0, vu_kn=40.0, grade="E250BR")
    assert st_b.ur_flex > st_a.ur_flex
    with pytest.raises(ValueError):
        check_beam_flexure_shear(section=sec, mu_knm=math.nan, vu_kn=40.0, grade="E250BR")

    # 6. RCC Design Engine
    rc_a = design_rcc_beam(RccBeamInput(b_mm=300.0, h_mm=600.0, ast_bottom_mm2=1200.0, mu_knm=120.0, vu_kn=80.0))
    rc_b = design_rcc_beam(RccBeamInput(b_mm=300.0, h_mm=600.0, ast_bottom_mm2=1800.0, mu_knm=120.0, vu_kn=80.0))
    assert rc_b.mu_cap_knm > rc_a.mu_cap_knm
    with pytest.raises(Exception):
        RccBeamInput(ast_bottom_mm2=-10.0)

    # 7. Rebar Generator
    rb_a = generate_reinforced_beam(ReinforcedBeamSpec(span_m=5.0, bottom_bar_count=3))
    rb_b = generate_reinforced_beam(ReinforcedBeamSpec(span_m=7.0, bottom_bar_count=5))
    assert len(rb_b["components"]) > len(rb_a["components"])
    with pytest.raises(Exception):
        ReinforcedBeamSpec(span_m=-1.0)

    # 8. Geotech Calculations
    gt_a = compute_shallow_bearing_settlement(ShallowBearingRequest(width_m=2.0, length_m=2.0, vertical_load_kn=800.0))
    gt_b = compute_shallow_bearing_settlement(ShallowBearingRequest(width_m=3.0, length_m=3.0, vertical_load_kn=800.0))
    assert gt_b["ultimate_gross_kpa"] != gt_a["ultimate_gross_kpa"]
    with pytest.raises(Exception):
        ShallowBearingRequest(width_m=float("nan"))

    # 9. Foundation System
    fs_a = is_rectangular_flexure(ISFlexureSection(units="MM_MPA_KNM", width_mm=1000, thickness_mm=500, effective_depth_mm=440, cube_strength_mpa=25, steel_yield_mpa=415, steel_modulus_mpa=200000, provided_area_mm2=1500, moment_knm=120))
    fs_b = is_rectangular_flexure(ISFlexureSection(units="MM_MPA_KNM", width_mm=1000, thickness_mm=500, effective_depth_mm=440, cube_strength_mpa=25, steel_yield_mpa=415, steel_modulus_mpa=200000, provided_area_mm2=1500, moment_knm=180))
    assert fs_b["required_steel"]["flexural_mm2"] > fs_a["required_steel"]["flexural_mm2"]
    with pytest.raises(Exception):
        ISFlexureSection(units="MM_MPA_KNM", width_mm=1000, thickness_mm=400, effective_depth_mm=450, cube_strength_mpa=25, steel_yield_mpa=415, steel_modulus_mpa=200000, provided_area_mm2=1500, moment_knm=120)

    # 10. MEPF Network Solver
    dn_a = solve_hvac_duct_tree(
        [DuctSegmentSpec(segment_id="d1", label="Main Duct", length_m=20.0, width_mm=600.0, height_mm=400.0, terminal_airflow_l_s=1200.0)],
        total_airflow_l_s=1200.0,
    )
    dn_b = solve_hvac_duct_tree(
        [DuctSegmentSpec(segment_id="d1", label="Main Duct", length_m=40.0, width_mm=600.0, height_mm=400.0, terminal_airflow_l_s=2400.0)],
        total_airflow_l_s=2400.0,
    )
    assert dn_b.critical_static_pressure_pa != dn_a.critical_static_pressure_pa
    with pytest.raises(Exception):
        DuctSegmentSpec(segment_id="d1", label="Bad Duct", length_m=-5.0, terminal_airflow_l_s=1000.0)

    # 11. MEPF Electrical ETAP
    el_a = run_etap_electrical_study(ElectricalDesignConfig(hvac_connected_kw=150.0))
    el_b = run_etap_electrical_study(ElectricalDesignConfig(hvac_connected_kw=350.0))
    assert el_b.total_demand_kva > el_a.total_demand_kva
    with pytest.raises(Exception):
        ElectricalDesignConfig(hv_voltage_kv=-11.0)

    # 12. Transport Alignment
    al_a = ResolvedAlignment(ParametricAlignmentSpec(waypoints_xy=[(0, 0), (100, 0)]))
    al_b = ResolvedAlignment(ParametricAlignmentSpec(waypoints_xy=[(0, 0), (200, 0)]))
    assert al_b.total_length_m > al_a.total_length_m
    with pytest.raises(Exception):
        ParametricAlignmentSpec(curve_radius_m=1.0)

    # 13. Road Generator
    rd_a = generate_road({"length_m": 200.0, "road_width_m": 7.5}, {})
    rd_b = generate_road({"length_m": 400.0, "road_width_m": 7.5}, {})
    assert rd_b["quantities"]["asphalt_m3"] > rd_a["quantities"]["asphalt_m3"]
    with pytest.raises(ValueError):
        generate_road({"length_m": -50.0}, {})

    # 14. Transport Generator
    tg_a = generate_road_corridor(RoadCorridorSpec(alignment=ParametricAlignmentSpec(waypoints_xy=[(0.0, 0.0), (120.0, 0.0)])))
    tg_b = generate_road_corridor(RoadCorridorSpec(alignment=ParametricAlignmentSpec(waypoints_xy=[(0.0, 0.0), (240.0, 0.0)])))
    assert len(tg_b["components"]) >= len(tg_a["components"])
    with pytest.raises(Exception):
        RoadCorridorSpec(carriageway_width_m=1.0)

    # 15. Civil Corridor & Hydrology
    hy_a = compute_rational_runoff_m3_s(0.7, 60.0, 2.0)
    hy_b = compute_rational_runoff_m3_s(0.7, 90.0, 2.0)
    assert hy_b > hy_a
    with pytest.raises(Exception):
        CorridorTemplateSpec(carriageway_width_m=0.2)

    # 16. Civil Bridge & Rail Engine + Transport Calculations
    mv_a = solve_moving_load_envelopes(MovingLoadRequest(spans_m=[25.0, 25.0]))
    mv_b = solve_moving_load_envelopes(MovingLoadRequest(spans_m=[35.0, 35.0]))
    assert mv_b.peak_m_max_knm > mv_a.peak_m_max_knm
    br_a = calculate_bridge_deck_and_scour(BridgeDeckScourRequest(span_length_m=25.0))
    br_b = calculate_bridge_deck_and_scour(BridgeDeckScourRequest(span_length_m=40.0))
    assert br_b["uls_moment_demand_knm"] > br_a["uls_moment_demand_knm"]
    with pytest.raises(Exception):
        BridgeDeckScourRequest(span_length_m=float("nan"))

    # 17. Special Infra Generator & Calculations
    dm_a = generate_dam_hydraulic_project(DamHydraulicSpec(dam_height_m=25.0, water_depth_m=22.0, base_width_m=18.0))
    dm_b = generate_dam_hydraulic_project(DamHydraulicSpec(dam_height_m=35.0, water_depth_m=31.0, base_width_m=26.0))
    assert dm_b["calculations"]["dam_stability"]["hydrostatic_thrust_kn_m"] > dm_a["calculations"]["dam_stability"]["hydrostatic_thrust_kn_m"]
    with pytest.raises(Exception):
        GravityDamStabilityRequest(dam_height_m=float("inf"))


def test_revalidation_defaults_and_deterministic_part_preview():
    import app.services.governance.revalidation_orchestrator as ro
    from app.api.routes.studios import PropagateMutationRequest
    from app.domain.project_pipeline import PipelinePartRecord, PipelineZoneSpec
    from app.services.assistant.site_tools import PropagateCrossDisciplineArgs
    from app.services.pipeline.part_slicers import build_deterministic_part_preview

    assert not hasattr(ro, "_STUDIO_DEFAULT_PROMPT")
    assert PropagateMutationRequest(trigger_node="arch_spatial_layout").recalculate is True
    assert PropagateCrossDisciplineArgs(trigger_node="arch_spatial_layout").recalculate is True

    zone = PipelineZoneSpec(zone_id="zone_a", title="Main Hall", typology="industrial", width_m=18.0, depth_m=24.0, height_m=8.0)
    part = PipelinePartRecord(
        zone_id="zone_a",
        part_id="1b_primary_frame",
        title="1B Primary Frame",
        stage_id="outer_structure",
        owner_studio="structural",
    )
    prev = build_deterministic_part_preview(concept=None, zone=zone, part=part)
    assert len(prev["ghost_preview"]) > 1
    assert prev["quantity_preview"]["steel_kg"] > 0.0


def test_timber_adapter_cold_lazy_registration_and_gates_nc1_4d_integration():
    import subprocess
    import sys

    # Cold subprocess check: no prior import of timber_design_engine
    backend_root = str(Path(__file__).resolve().parents[1])
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from app.services.assistant.discipline_intelligence import has_discipline_adapter, get_discipline_adapter; "
                "assert has_discipline_adapter('timber') is True; "
                "ad = get_discipline_adapter('timber'); "
                "assert ad.discipline == 'timber'"
            ),
        ],
        cwd=backend_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    from app.services.assistant.discipline_intelligence import get_discipline_adapter, has_discipline_adapter

    assert has_discipline_adapter("timber") is True
    adapter = get_discipline_adapter("timber")
    basis = adapter.infer_design_basis("Design a 20m x 30m glulam GL28h timber hall in Europe")
    assert adapter.detect_missing_decisions(basis) == []
    pkg = adapter.execute_deterministic_pipeline(basis, project_id=1)
    assert pkg.discipline == "timber"
    assert pkg.governance.independent_verification is not None
    assert pkg.governance.independent_verification.passed is True
    report = adapter.format_dual_audience_output(pkg, project_id=1)
    assert report.discipline == "timber"
    assert report.engineer_deliverables.independent_verifier_passed is True

    # evaluate_math_to_bim_gates surfaces DSTV .nc1 hole count parity mismatch
    nc1_mismatch_doc = {
        "components": [
            {
                "id": "ep-nc1-mismatch",
                "name": "Endplate With Mismatched Bolt Hole Count",
                "layer": "gusset_plates",
                "category": "gusset_plate",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.24, 0.52, 0.025]},
                "transform": {"position": [0.0, 0.0, 5.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "metadata": {
                    "piece_mark": "EP-COUNT-BAD",
                    "steel_profile": "PLATE",
                    "bolt_count": 10,
                    "bolt_dia_mm": 24,
                    "hole_dia_mm": 26.0,
                    "connection_clearance": {
                        "bolt_diameter_mm": 24.0,
                        "hole_diameter_mm": 26.0,
                        "hole_category": "structural_hsfg",
                        "pitch_mm": 70.0,
                        "edge_distance_mm": 45.0,
                        "wrench_clearance_mm": 125.0,
                        "erection_shim_mm": 6.0,
                    },
                },
            }
        ]
    }
    g_res = evaluate_math_to_bim_gates(nc1_mismatch_doc)
    assert g_res["passed"] is False
    assert g_res["gate2_passed"] is False
    assert any(v["code"] == "DSTV_HOLE_COUNT_MISMATCH" for v in g_res["violations"])
