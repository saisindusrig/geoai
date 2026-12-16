"""Tests for Plan 08 — Hydraulic, Marine, Industrial & Energy Systems."""

from __future__ import annotations

import math

from fastapi.testclient import TestClient

from app.core.coverage_registry import load_coverage_registry
from app.main import app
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
from app.services.design.special_infra_catalog import list_special_infra_catalog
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
from app.services.exports.ifc_export import generate_ifc


def test_special_infra_catalog_and_registry_promotion():
    cat = list_special_infra_catalog()
    assert len(cat["families"]) == 5
    assert cat["total_items"] >= 17
    assert {f["id"] for f in cat["families"]} == {
        "dams_hydraulic",
        "water_env",
        "marine",
        "industrial",
        "energy_telecom",
    }

    reg = load_coverage_registry()
    by_id = {e["registry_id"]: e for e in reg["entries"]}
    for cid in ("COMP-C07-005", "COMP-C07-006", "COMP-C07-007", "COMP-C07-009"):
        assert by_id[cid]["implementation_status"] == "implemented_generator"
        assert by_id[cid]["target_plan"] == "PLAN_08"
    # Verify Plan 07 entries stay PLAN_07
    for cid in ("COMP-C07-001", "COMP-C07-002", "COMP-C07-003", "COMP-C07-004", "COMP-C07-008"):
        assert by_id[cid]["target_plan"] == "PLAN_07"


def test_representative_projects_and_physical_interfaces_across_all_five_subsystems():
    # 8.1 Dams & Hydraulic
    dam = generate_dam_hydraulic_project(DamHydraulicSpec(form="gravity_dam", monolith_count=3))
    lock = generate_dam_hydraulic_project(DamHydraulicSpec(form="canal_lock"))
    assert len(dam["components"]) >= 7
    assert any(c["id"] == "hyd-penstock-1" for c in dam["components"])
    assert any(c["id"] == "hyd-lock-1" for c in lock["components"])
    assert "penstock_flange" in dam["components"][-1]["universal"]["connections"]["compatible_interfaces"]

    # 8.2 Water & Waste Treatment
    stp = generate_water_treatment_project(WaterTreatmentSpec(form="water_treatment_plant"))
    esr = generate_water_treatment_project(WaterTreatmentSpec(form="overhead_esr"))
    landfill = generate_water_treatment_project(WaterTreatmentSpec(form="landfill_cell"))
    assert any(c["id"] == "wat-clarifier-1" for c in stp["components"])
    assert any(c["id"] == "wat-esr-1" for c in esr["components"])
    assert any(c["id"] == "env-landfill-cell" for c in landfill["components"])

    # 8.3 Marine & Offshore
    quay = generate_marine_project(MarineProjectSpec(form="quay_jetty"))
    bw = generate_marine_project(MarineProjectSpec(form="breakwater_revetment"))
    mono = generate_marine_project(MarineProjectSpec(form="offshore_monopile"))
    assert any("quay" in c["id"] for c in quay["components"])
    assert any("tetrapod" in c["id"] for c in bw["components"])
    assert any(c["id"] == "mar-monopile-1" for c in mono["components"])

    # 8.4 Industrial
    crane = generate_industrial_project(IndustrialProjectSpec(form="factory_crane_bay"))
    silo = generate_industrial_project(IndustrialProjectSpec(form="silo_tank_farm"))
    rack = generate_industrial_project(IndustrialProjectSpec(form="pipe_rack_conveyor"))
    tower = generate_industrial_project(IndustrialProjectSpec(form="chimney_cooling_tower"))
    assert len(crane["components"]) >= 7
    assert any(c["id"] == "ind-api-tank-1" for c in silo["components"])
    assert any(c["id"] == "ind-conveyor-1" for c in rack["components"])
    assert any(c["id"] == "ind-cooling-tower-1" for c in tower["components"])

    # 8.5 Energy & Telecom
    solar = generate_energy_telecom_project(EnergyTelecomSpec(form="solar_pv_plant"))
    wind = generate_energy_telecom_project(EnergyTelecomSpec(form="wind_turbine_farm"))
    grid = generate_energy_telecom_project(EnergyTelecomSpec(form="hv_substation_pylon"))
    tel = generate_energy_telecom_project(EnergyTelecomSpec(form="telecom_tower"))
    assert len(solar["components"]) >= 5
    assert "wtg_anchor_cage" in wind["components"][1]["universal"]["connections"]["compatible_interfaces"]
    assert any(c["id"] == "eng-pylon-1" for c in grid["components"])
    assert any(c["id"] == "eng-telecom-1" for c in tel["components"])


def test_closed_form_hydraulic_marine_tank_and_wind_benchmarks():
    # Benchmark 1: Gravity dam stability (H=30m, B=22m, b=5m, water=27m)
    dam = calculate_gravity_dam_stability(
        GravityDamStabilityRequest(
            dam_height_m=30.0,
            water_depth_m=27.0,
            crest_width_m=5.0,
            base_width_m=22.0,
            concrete_gamma_kn_m3=24.0,
            water_gamma_kn_m3=9.81,
            uplift_factor=1.0,
        )
    )
    expected_ph = 0.5 * 9.81 * (27.0**2)
    expected_u = 0.5 * 9.81 * 27.0 * 22.0
    assert math.isclose(dam["hydrostatic_thrust_kn_m"], expected_ph, abs_tol=0.1)
    assert math.isclose(dam["uplift_force_kn_m"], expected_u, abs_tol=0.1)
    assert dam["fs_overturning"] > 1.5

    # Benchmark 2: Spillway & Manning canal
    flow = calculate_hydraulic_flow(
        HydraulicFlowRequest(
            spillway_coeff_cd=2.1,
            spillway_length_m=20.0,
            spillway_head_m=2.5,
            canal_bottom_width_m=6.0,
            canal_depth_m=2.0,
            canal_side_slope_z=1.5,
            canal_bed_slope=0.0004,
            manning_n=0.015,
        )
    )
    expected_q_sp = 2.1 * 20.0 * (2.5**1.5)
    assert math.isclose(flow["spillway_discharge_m3_s"], expected_q_sp, abs_tol=0.02)
    # A=(6+1.5*2)*2=18, P=6+2*2*sqrt(3.25)=13.2111, R=1.3625
    assert math.isclose(flow["canal_area_m2"], 18.0, abs_tol=0.01)

    # Benchmark 3: Hudson breakwater armor formula
    bw = calculate_breakwater_armor(
        BreakwaterArmorRequest(
            sig_wave_height_m=4.5,
            armor_unit_density_kg_m3=2400.0,
            seawater_density_kg_m3=1025.0,
            hudson_kd=7.0,
            cot_alpha=2.0,
        )
    )
    Sr = 2400.0 / 1025.0
    expected_w = ((2400.0 * 9.81 / 1000.0) * (4.5**3)) / (7.0 * ((Sr - 1.0) ** 3) * 2.0)
    assert math.isclose(bw["required_unit_weight_kn"], expected_w, abs_tol=0.05)

    # Benchmark 4: Tank hoop tension + Wind tower overturning
    hoop = calculate_tank_silo_hoop(
        TankSiloHoopRequest(tank_diameter_m=12.0, liquid_depth_m=6.0, wall_thickness_m=0.25, liquid_unit_weight_kn_m3=9.81)
    )
    assert math.isclose(hoop["hoop_tension_kn_per_m"], 9.81 * 6.0 * 6.0, abs_tol=0.05)
    wind = calculate_tower_wind_overturning(
        TowerWindRequest(tower_height_m=100.0, rotor_thrust_kn=500.0, shaft_wind_udl_kn_m=4.0, foundation_diameter_m=20.0, total_vertical_weight_kn=15000.0)
    )
    assert math.isclose(wind["base_moment_knm"], 500.0 * 100.0 + 0.5 * 4.0 * 10000.0, abs_tol=1.0)
    assert wind["overturning_ok"] is True


def test_ifc4_export_and_special_infra_api_routes():
    wtg = generate_energy_telecom_project(EnergyTelecomSpec(form="wind_turbine_farm"))
    ifc_bytes = generate_ifc(wtg, project_name="Plan 08 Wind Farm")
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    assert "ISO-10303-21;" in ifc_text
    assert "IFCTOWER" in ifc_text

    client = TestClient(app)
    r_cat = client.get("/api/catalog/special-infra", params={"family": "marine"})
    assert r_cat.status_code == 200
    assert r_cat.json()["total_items"] >= 3

    r_gen = client.post("/api/catalog/special-infra/generate", json={"system": "dams_hydraulic", "spec": {"monolith_count": 2}})
    assert r_gen.status_code == 200
    assert r_gen.json()["system"] == "dams_hydraulic"
    assert r_gen.json()["calculations"]["dam_stability"]["stability_ok"] is True

    r_calc = client.post(
        "/api/catalog/special-infra/calculate",
        json={"calc_type": "breakwater_armor", "payload": {"sig_wave_height_m": 4.0, "hudson_kd": 7.0}},
    )
    assert r_calc.status_code == 200
    assert r_calc.json()["required_unit_mass_tons"] > 0.0
