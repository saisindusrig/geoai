"""Black-box acceptance & benchmark tests for Milestone M4: MEPF Studio Deterministic Engines.

Validates contracts specified in SPEC.md §5 M4 and §7.4 across:
1. Psychrometrics & Carrier HAP RTS 24h Cooling/Heating Loads (`mepf_thermal_hap.py`)
2. HVAC Duct Tree, Looped Pipe Network, Plumbing & NFPA 13 Fire Sprinklers (`mepf_network_solver.py`)
3. ETAP AC Load Flow, IEC 60909 Short-Circuit, IEEE 1584 Arc-Flash & SLD (`mepf_electrical_etap.py`)
4. Indoor Thermal/Ventilation FEM, ASHRAE 55 PMV/PPD, OpenFOAM Fallback & Independent Verifier
   (`mepf_cfd_thermal.py`, `multidiscipline_verifiers.py`)
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from copy import deepcopy
from typing import Any

import pytest

from app.services.design.arch_spatial_engine import SpatialProgramSpec, generate_arch_spatial_model
from app.services.design.mepf_cfd_thermal import (
    CfdZoneConfig,
    compute_ashrae55_pmv_ppd,
    run_cfd_thermal_comfort,
)
from app.services.design.mepf_electrical_etap import (
    ElectricalDesignConfig,
    run_etap_electrical_study,
)
from app.services.design.mepf_network_solver import (
    PlumbingFixtureCount,
    run_mepf_network_suite,
    solve_domestic_and_sanitary,
    solve_hvac_duct_tree,
    solve_nfpa13_sprinkler_system,
    solve_pipe_network,
    wsfu_to_l_s,
)
from app.services.design.mepf_thermal_hap import (
    HapDesignConfig,
    compute_psychrometric_state,
    run_hap_thermal_loads,
)
from app.services.governance.models import CalculationAuditEntry
from app.services.governance.multidiscipline_verifiers import MepfIndependentVerifier


# ---------------------------------------------------------------------------
# 1. Psychrometrics & Carrier HAP Thermal Loads (`mepf_thermal_hap.py`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prefer_psychrolib", [True, False])
def test_psychrometrics_match_ashrae_fundamentals_within_half_percent(prefer_psychrolib: bool):
    # Case A: 25°C DB, 50% RH at sea level (ASHRAE Fundamentals: Ws = 0.02007 kg/kg, W = 0.00988, h = 50.32 kJ/kg)
    st_25 = compute_psychrometric_state(
        dry_bulb_c=25.0,
        relative_humidity_pct=50.0,
        altitude_m=0.0,
        prefer_psychrolib=prefer_psychrolib,
    )
    assert st_25.pressure_kpa == pytest.approx(101.325, rel=1e-4)
    assert st_25.saturation_humidity_ratio_kg_kg == pytest.approx(0.02007, rel=0.005)
    assert st_25.humidity_ratio_kg_kg == pytest.approx(0.00988, rel=0.005)
    assert st_25.enthalpy_kj_kg == pytest.approx(50.32, rel=0.005)

    # Case B: 35°C DB, 24°C WB at sea level (ASHRAE Fundamentals: Ws = 0.03673 kg/kg, W = 0.01420, h = 71.65 kJ/kg)
    st_35 = compute_psychrometric_state(
        dry_bulb_c=35.0,
        wet_bulb_c=24.0,
        altitude_m=0.0,
        prefer_psychrolib=prefer_psychrolib,
    )
    assert st_35.saturation_humidity_ratio_kg_kg == pytest.approx(0.03673, rel=0.005)
    assert st_35.humidity_ratio_kg_kg == pytest.approx(0.01420, rel=0.005)
    assert st_35.enthalpy_kj_kg == pytest.approx(71.65, rel=0.005)

    # Consistency across dew-point & humidity-ratio inputs
    st_dp = compute_psychrometric_state(
        dry_bulb_c=25.0,
        dew_point_c=st_25.dew_point_c,
        altitude_m=0.0,
        prefer_psychrolib=prefer_psychrolib,
    )
    assert st_dp.enthalpy_kj_kg == pytest.approx(st_25.enthalpy_kj_kg, rel=0.005)


def test_hap_thermal_loads_accepts_arch_model_dict_and_none_and_balances_loads():
    arch_model = generate_arch_spatial_model(
        SpatialProgramSpec(
            num_storeys=3,
            building_width_m=24.0,
            building_depth_m=16.0,
            curtain_wall_facades=["S"],
        )
    )
    arch_dict = arch_model.model_dump(mode="json")

    res_obj = run_hap_thermal_loads(arch_model, HapDesignConfig(jurisdiction="IN"))
    res_dict = run_hap_thermal_loads(arch_dict, {"jurisdiction": "IN"})
    res_doc = run_hap_thermal_loads(arch_model.document, {"jurisdiction": "IN"})
    res_none = run_hap_thermal_loads(None)

    # Duck-typed ArchSpatialModel, serialized dict, and document dict all succeed consistently
    assert res_obj.coil_total_kw == pytest.approx(res_dict.coil_total_kw, rel=1e-3)
    assert res_obj.building_floor_area_m2 == pytest.approx(res_dict.building_floor_area_m2, rel=1e-6)
    assert res_doc.building_floor_area_m2 == pytest.approx(res_obj.building_floor_area_m2, rel=1e-6)
    assert res_doc.coil_total_kw > 0.0
    assert res_none.coil_total_kw > 0.0
    assert res_none.building_floor_area_m2 > 0.0

    # Sensible + latent energy balance
    assert res_obj.peak_room_total_kw == pytest.approx(
        res_obj.peak_room_sensible_kw + res_obj.peak_room_latent_kw, rel=1e-4
    )
    assert res_obj.coil_total_kw == pytest.approx(res_obj.coil_sensible_kw + res_obj.coil_latent_kw, rel=1e-4)
    assert 0.5 <= res_obj.coil_shr <= 0.99
    assert res_obj.chiller_capacity_kw_th == pytest.approx(res_obj.coil_total_kw * 1.10, rel=1e-3)
    assert res_obj.total_supply_airflow_l_s >= res_obj.total_oa_l_s

    # 24-hour RTS curve
    assert len(res_obj.hourly_profile) == 24
    assert 0 <= res_obj.peak_cooling_hour <= 23
    assert len(res_obj.views_2d) == 1
    assert len(res_obj.views_2d[0]["series"]) == 3
    assert len(res_obj.schedules) == 2

    # Audit entries + Independent Verifier pass
    assert len(res_obj.audit_entries) >= 3
    assert all(isinstance(e, CalculationAuditEntry) for e in res_obj.audit_entries)
    ver = MepfIndependentVerifier().verify({}, {}, res_obj.verifier_payload)
    assert ver.passed is True, f"HAP independent verification failed: {ver.blockers}"
    assert ver.global_equilibrium_residual_kn < 1e-4


# ---------------------------------------------------------------------------
# 2. Duct, Pipe, Plumbing & NFPA 13 Networks (`mepf_network_solver.py`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prefer_wntr", [True, False])
def test_looped_pipe_network_conservation_and_loop_closure(prefer_wntr: bool):
    pipe_res = solve_pipe_network(total_flow_l_s=14.0, prefer_wntr=prefer_wntr, prefer_fluids=False)

    assert pipe_res.converged is True
    assert pipe_res.max_nodal_imbalance_l_s < 1e-6
    assert pipe_res.loop_head_closure_m < 1e-4
    assert pipe_res.total_inflow_l_s == pytest.approx(14.0, rel=1e-4)
    assert abs(pipe_res.total_inflow_l_s - pipe_res.total_outflow_l_s) < 1e-5
    for node in pipe_res.nodes:
        assert abs(node.nodal_imbalance_l_s) < 1e-6

    # Darcy-Weisbach head loss cross-check on reference pipe
    ref = pipe_res.reference_pipe
    expected_hf = ref.friction_factor * (ref.length_m / ref.diameter_m) * (ref.velocity_m_s**2) / (2.0 * 9.80665)
    assert ref.darcy_hf_m == pytest.approx(expected_hf, rel=0.005)


def test_duct_tree_plumbing_nfpa13_and_network_bundle():
    # 1. HVAC Duct Tree
    duct = solve_hvac_duct_tree(total_airflow_l_s=4200.0)
    assert duct.total_airflow_l_s == pytest.approx(4200.0, rel=1e-4)
    assert duct.critical_static_pressure_pa > 0.0
    assert duct.fan_total_pressure_pa == pytest.approx(duct.critical_static_pressure_pa + 280.0, abs=0.1)
    assert duct.nc_compliant is True and duct.max_nc_rating <= 40.0
    crit_segs = [s for s in duct.segments if s.is_critical_path]
    assert crit_segs and all(s.balancing_damper_pa == 0.0 for s in crit_segs)

    # 2. Plumbing WSFU/DFU + Manning Gravity Sanitary
    assert wsfu_to_l_s(100.0) == pytest.approx(50.0 * 0.0630902, rel=1e-4)
    plumb = solve_domestic_and_sanitary(PlumbingFixtureCount(), building_height_m=15.0, sanitary_slope_pct=1.2)
    d_m = plumb.sanitary_pipe_dn_mm / 1000.0
    expected_v_manning = (1.0 / 0.013) * ((d_m / 4.0) ** (2.0 / 3.0)) * math.sqrt(0.012)
    assert plumb.manning_velocity_m_s == pytest.approx(expected_v_manning, rel=0.005)
    assert plumb.self_cleansing_ok is True

    # 3. NFPA 13 Remote-Area Sprinkler Hydraulics
    for hazard in ("LIGHT", "OH1", "EH1"):
        fire = solve_nfpa13_sprinkler_system(hazard_class=hazard, building_height_m=16.0)
        assert fire.residual_pressure_ok is True
        assert fire.remote_head_pressure_bar >= 0.483
        assert fire.fire_pump_rated_flow_l_min >= fire.total_fire_demand_l_min
        assert fire.storage_tank_volume_m3 > 0.0

    # 4. Unified Network Bundle + Riser SVG + Independent Verifier
    bundle = run_mepf_network_suite(total_airflow_l_s=4200.0, total_chw_flow_l_s=12.0, hazard_class="OH1")
    assert len(bundle.schedules) == 2
    assert len(bundle.views_2d) == 1
    assert bundle.views_2d[0]["kind"] == "riser"
    svg_root = ET.fromstring(bundle.views_2d[0]["svg"])
    assert svg_root.tag.endswith("svg")

    assert len(bundle.audit_entries) == 4
    assert all(isinstance(e, CalculationAuditEntry) for e in bundle.audit_entries)
    ver = MepfIndependentVerifier().verify({}, {}, bundle.verifier_payload)
    assert ver.passed is True, f"Network independent verification failed: {ver.blockers}"
    assert ver.global_equilibrium_residual_kn < 1e-4


# ---------------------------------------------------------------------------
# 3. ETAP Power Systems, IEC 60909, IEEE 1584 & SLD (`mepf_electrical_etap.py`)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prefer_pandapower", [True, False])
def test_etap_load_flow_iec60909_ieee1584_and_sld_graph(prefer_pandapower: bool):
    etap = run_etap_electrical_study(
        ElectricalDesignConfig(
            hvac_connected_kw=220.0,
            lighting_connected_kw=65.0,
            power_receptacle_kw=110.0,
            fire_pump_kw=55.0,
            prefer_pandapower=prefer_pandapower,
        )
    )

    # 1. Kirchhoff bus power balance (< 1e-4 pu mismatch) & voltage drops
    assert etap.converged is True
    assert etap.max_bus_power_mismatch_pu < 1e-4
    assert etap.voltage_drop_compliant is True
    assert etap.max_branch_vd_pct <= 3.0
    assert etap.max_cumulative_vd_pct <= 5.0
    assert etap.corrected_pf >= etap.uncorrected_pf

    # 2. IEC 60909 symmetrical short-circuit I''_k matches V / (sqrt(3) * Z_th) within 0.5%
    assert etap.short_circuit_compliant is True
    assert isinstance(etap.selectivity_ratio_ok, bool)
    # Downstream LV selectivity: MDB fault current exceeds SMDB fault current
    assert etap.buses[2].ik_3ph_ka > etap.buses[3].ik_3ph_ka
    for bus in etap.buses:
        c_fac = 1.10 if bus.nominal_kv > 1.0 else 1.05
        expected_ik = (c_fac * bus.nominal_kv) / (math.sqrt(3.0) * bus.z_th_ohm)
        assert bus.ik_3ph_ka == pytest.approx(expected_ik, rel=0.005)
        assert bus.fault_capacity_ok is True
        # IEEE 1584 finite arc-flash energy & PPE category
        assert math.isfinite(bus.arc_energy_cal_cm2) and bus.arc_energy_cal_cm2 > 0.0
        assert math.isfinite(bus.arc_boundary_m) and bus.arc_boundary_m > 0.0
        assert bus.ppe_category

    # 3. @xyflow/react SLD Graph & SVG + Panelboard/Cable Schedules
    sld = etap.sld_graph
    assert len(sld["nodes"]) == len(etap.buses) == 6
    assert len(sld["edges"]) == len(etap.branches) == 5
    node_ids = {n["id"] for n in sld["nodes"]}
    for n in sld["nodes"]:
        assert {"id", "label", "type", "position", "data"}.issubset(n.keys())
        assert {"x", "y"}.issubset(n["position"].keys())
    for ed in sld["edges"]:
        assert ed["source"] in node_ids and ed["target"] in node_ids
    assert ET.fromstring(etap.views_2d[0]["svg"]).tag.endswith("svg")

    assert len(etap.schedules) == 2
    assert len(etap.schedules[0]["rows"]) == len(etap.buses)
    assert len(etap.schedules[1]["rows"]) == len(etap.branches)

    # 4. Audit trail + Independent Verifier
    assert len(etap.audit_entries) == 4
    ver = MepfIndependentVerifier().verify({}, {}, etap.verifier_payload)
    assert ver.passed is True, f"ETAP independent verification failed: {ver.blockers}"


# ---------------------------------------------------------------------------
# 4. Indoor Thermal/Ventilation FEM & Independent Verifier (`mepf_cfd_thermal.py`)
# ---------------------------------------------------------------------------


def test_cfd_thermal_conservation_pmv_ppd_openfoam_fallback_and_verifier():
    # Analytical neutral comfort point check (Fanger PMV in [-0.5, +0.5], PPD <= 10%)
    pmv_n, ppd_n = compute_ashrae55_pmv_ppd(t_air_c=24.0, t_mrt_c=24.0, velocity_m_s=0.15, rh_pct=50.0, met=1.1, clo=0.6)
    assert math.isfinite(pmv_n) and abs(pmv_n) <= 0.5
    assert math.isfinite(ppd_n) and 5.0 <= ppd_n <= 10.0

    # CFD run with OpenFOAM bridge requested -> falls back cleanly to scipy_inprocess
    cfd = run_cfd_thermal_comfort(
        CfdZoneConfig(
            nx=20,
            ny=14,
            nz=1,
            supply_airflow_l_s=850.0,
            supply_temp_c=14.5,
            internal_heat_kw=4.5,
            facade_solar_kw=3.2,
            use_openfoam_bridge=True,
            prefer_external_openfoam=False,
        )
    )
    assert cfd.solver_backend == "scipy_inprocess"
    assert cfd.openfoam_bridge_sha256 is not None and len(cfd.openfoam_bridge_sha256) == 64

    # Steady-state mass & energy conservation residuals
    assert cfd.mass_conservation_rel_error < 1e-6
    assert cfd.energy_conservation_rel_error < 0.005
    assert cfd.return_temp_c > cfd.supply_temp_c

    # Finite ASHRAE 55 PMV/PPD & IAQ
    assert math.isfinite(cfd.mean_pmv) and -3.5 <= cfd.mean_pmv <= 3.5
    assert math.isfinite(cfd.mean_ppd_pct) and 5.0 <= cfd.mean_ppd_pct <= 100.0
    assert cfd.mean_age_of_air_s > 0.0
    assert cfd.mean_co2_ppm >= 480.0

    # scalar_grid & SVG view & schedules
    sg = cfd.scalar_grid
    assert sg["nx"] == 20 and sg["ny"] == 14 and sg["unit"] == "C"
    assert len(sg["values"]) == 20 * 14
    assert ET.fromstring(cfd.views_2d[0]["svg"]).tag.endswith("svg")
    assert len(cfd.schedules) == 1
    assert len(cfd.audit_entries) == 2

    ver = MepfIndependentVerifier().verify({}, {}, cfd.verifier_payload)
    assert ver.passed is True, f"CFD independent verification failed: {ver.blockers}"


def test_combined_mepf_independent_verifier_and_tamper_rejection():
    hap = run_hap_thermal_loads(None)
    net = run_mepf_network_suite()
    etap = run_etap_electrical_study()

    combined_payload: dict[str, Any] = {
        **hap.verifier_payload,
        **net.verifier_payload,
        **etap.verifier_payload,
    }
    verifier = MepfIndependentVerifier()
    ver_ok = verifier.verify({}, {}, combined_payload)
    assert ver_ok.passed is True, f"Combined MEPF verifier failed: {ver_ok.blockers}"
    assert ver_ok.global_equilibrium_residual_kn < 1e-4
    assert ver_ok.mass_reconciliation_rel_diff < 0.005

    # Tampering HVAC sensible load by +5% must fail verification
    tamper_hvac = deepcopy(combined_payload)
    tamper_hvac["hvac_load"]["q_sensible_kw"] *= 1.05
    assert verifier.verify({}, {}, tamper_hvac).passed is False

    # Tampering IEC 60909 I''_k by +5% must fail verification
    tamper_elec = deepcopy(combined_payload)
    tamper_elec["electrical"]["ik_ka"] *= 1.05
    assert verifier.verify({}, {}, tamper_elec).passed is False

    # Tampering nodal mass imbalance above 1e-4 must fail verification
    tamper_pipe = deepcopy(combined_payload)
    tamper_pipe["pipe_network"]["max_nodal_imbalance_l_s"] = 0.05
    assert verifier.verify({}, {}, tamper_pipe).passed is False
