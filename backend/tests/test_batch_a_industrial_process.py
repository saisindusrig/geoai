"""Batch A Verified Facility Tests — All 10 Industrial Process Plants (Wave 6)."""

from __future__ import annotations

from tests.verified_facility_test_helpers import (
    verify_facility_changed_input,
    verify_facility_end_to_end,
    verify_facility_fail_closed,
)


def _assert_unsupported_keys(res, expected_keys: set[str]) -> None:
    found = {
        chk
        for rec in res.code_coverage
        for chk, status in rec.check_coverage.items()
        if status == "UNSUPPORTED"
    }
    assert expected_keys.issubset(found), f"{res.registry_id} missing UNSUPPORTED keys {expected_keys - found}"
    assert res.governance.compliance_claim_allowed is False
    assert res.readiness_state != "PROFESSIONALLY_APPROVED"
    assert res.solver_meta.max_equilibrium_residual_kn == res.independent_verification.global_equilibrium_residual_kn


def test_struc_05_012_cement_plant_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-012",
        {"kiln_capacity_tpd": 4000.0, "preheater_height_m": 44.0, "silo_diameter_m": 12.0, "silo_height_m": 28.0, "soil_bearing_kpa": 280.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"refractory_thermal_gradient_shell_stress_gt_1200c", "rotary_kiln_dynamic_gear_mesh_excitation"})

    verify_facility_changed_input(
        "STRUC-05-012",
        {"preheater_height_m": 38.0, "silo_diameter_m": 12.0, "silo_height_m": 24.0, "soil_bearing_kpa": 320.0},
        {"preheater_height_m": 54.0, "silo_diameter_m": 14.0, "silo_height_m": 36.0, "soil_bearing_kpa": 180.0},
        delta_check=lambda b, c: (
            assert_gt(c.solved_physics["hoop_stress_mpa"], b.solved_physics["hoop_stress_mpa"]),
            assert_gt(c.solved_physics["raft_width_m"], b.solved_physics["raft_width_m"]),
        ),
    )
    verify_facility_fail_closed("STRUC-05-012", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-012", {"silo_diameter_m": 20.0, "silo_height_m": 15.0})


def test_struc_05_013_chemical_plant_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-013",
        {"reactor_count": 3, "tank_diameter_m": 14.0, "tank_height_m": 12.0, "pipe_rack_bays": 3, "soil_bearing_kpa": 240.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"asme_bpvc_sec_viii_pressure_vessel_nozzle_stress", "hazop_api_752_vapor_cloud_blast_overpressure"})

    verify_facility_changed_input(
        "STRUC-05-013",
        {"tank_diameter_m": 12.0, "tank_height_m": 10.0, "soil_bearing_kpa": 260.0},
        {"tank_diameter_m": 18.0, "tank_height_m": 14.0, "soil_bearing_kpa": 140.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["tank_hoop_stress_mpa"], b.solved_physics["tank_hoop_stress_mpa"]),
    )
    verify_facility_fail_closed("STRUC-05-013", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-013", {"tank_diameter_m": None})


def test_struc_05_014_oil_refinery_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-014",
        {"column_height_m": 38.0, "column_diameter_m": 4.8, "tank_diameter_m": 18.0, "cooling_tower_height_m": 48.0, "soil_bearing_kpa": 200.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"api_579_ffs_thermal_pressure_transients", "api_752_blast_fire_pool_radiation_modeling"})

    verify_facility_changed_input(
        "STRUC-05-014",
        {"column_height_m": 32.0, "tank_diameter_m": 16.0, "soil_bearing_kpa": 220.0},
        {"column_height_m": 46.0, "tank_diameter_m": 22.0, "soil_bearing_kpa": 150.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["mat_width_m"], b.solved_physics["mat_width_m"]),
    )
    verify_facility_fail_closed("STRUC-05-014", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-014", {"column_height_m": 3.0})


def test_struc_05_015_paper_pulp_mill_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-015",
        {"width_m": 26.0, "bay_count": 4, "crane_capacity_t": 25.0, "digester_height_m": 20.0, "soil_bearing_kpa": 220.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"black_liquor_recovery_boiler_explosion_checks", "paper_machine_roll_harmonic_vibration"})

    verify_facility_changed_input(
        "STRUC-05-015",
        {"crane_capacity_t": 20.0, "digester_height_m": 16.0, "soil_bearing_kpa": 240.0},
        {"crane_capacity_t": 40.0, "digester_height_m": 26.0, "soil_bearing_kpa": 140.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["digester_hoop_stress_mpa"], b.solved_physics["digester_hoop_stress_mpa"]),
    )
    verify_facility_fail_closed("STRUC-05-015", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-015", {"crane_capacity_t": -5.0})


def test_struc_05_016_textile_mill_positive_changed_and_incomplete() -> None:
    """Pilot STRUC-05-016 (REG-125): Textile mill positive E2E, changed-input invariants, and fail-closed."""
    base_res, parity = verify_facility_end_to_end(
        "STRUC-05-016",
        {
            "width_m": 24.0,
            "bay_count": 4,
            "bay_spacing_m": 6.0,
            "eave_height_m": 8.5,
            "crane_capacity_t": 10.0,
            "humidity_rh_pct": 65.0,
            "soil_bearing_kpa": 220.0,
            "soil_bearing_source": "SITE_DATA",
            "wind_speed_ms": 44.0,
            "wind_speed_source": "SITE_DATA",
        },
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0
    assert parity["glb_bytes_len"] > 0
    assert parity["ifc_bytes_len"] > 0
    assert parity["evaluated_unique_profiles"] >= 8
    _assert_unsupported_keys(
        base_res,
        {"process_machinery_vibration_isolation_spectrum", "lint_explosion_atex_nfpa_652_dust_hazard"},
    )

    def _check_invariants(base, changed) -> None:
        assert base.solved_physics["eave_height_m"] == changed.solved_physics["eave_height_m"] == 8.5

    def _check_deltas(base, changed) -> None:
        assert changed.solved_physics["pad_footing_width_m"] >= base.solved_physics["pad_footing_width_m"]
        assert changed.solved_physics["hvac_total_kw"] > base.solved_physics["hvac_total_kw"]
        assert changed.cost_summary != base.cost_summary

    verify_facility_changed_input(
        "STRUC-05-016",
        {"width_m": 24.0, "bay_count": 4, "bay_spacing_m": 6.0, "eave_height_m": 8.5, "crane_capacity_t": 10.0, "humidity_rh_pct": 65.0, "soil_bearing_kpa": 240.0},
        {"width_m": 30.0, "bay_count": 5, "bay_spacing_m": 6.0, "eave_height_m": 8.5, "crane_capacity_t": 20.0, "humidity_rh_pct": 75.0, "soil_bearing_kpa": 110.0},
        invariant_check=_check_invariants,
        delta_check=_check_deltas,
        check_step=False,
    )

    verify_facility_fail_closed("STRUC-05-016", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-016", {"width_m": None})
    verify_facility_fail_closed("STRUC-05-016", {"width_m": 4.0})
    verify_facility_fail_closed("STRUC-05-016", {"eave_height_m": 6.0, "crane_rail_height_m": 5.5})
    verify_facility_fail_closed("STRUC-05-016", {"depth_m": 30.0, "bay_count": 3, "bay_spacing_m": 6.0})


def test_struc_05_017_food_beverage_plant_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-017",
        {"width_m": 22.0, "bay_count": 4, "eave_height_m": 7.5, "cold_room_temp_c": 4.0, "soil_bearing_kpa": 210.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"fda_ehedg_sanitary_cip_thermal_shock", "food_safety_gmp_zoning_validation"})

    verify_facility_changed_input(
        "STRUC-05-017",
        {"width_m": 20.0, "cold_room_temp_c": 10.0, "soil_bearing_kpa": 240.0},
        {"width_m": 26.0, "cold_room_temp_c": -18.0, "soil_bearing_kpa": 130.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["hvac_total_kw"], b.solved_physics["hvac_total_kw"]),
    )
    verify_facility_fail_closed("STRUC-05-017", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-017", {"cold_room_temp_c": None})


def test_struc_05_018_brewery_distillery_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-018",
        {"brewhouse_width_m": 20.0, "fermenter_count": 4, "fermenter_height_m": 14.0, "soil_bearing_kpa": 220.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"atex_nfpa_ethanol_vapor_explosion_zoning", "asme_pressure_vessel_fermentation_jacket"})

    verify_facility_changed_input(
        "STRUC-05-018",
        {"fermenter_count": 3, "fermenter_height_m": 12.0, "soil_bearing_kpa": 240.0},
        {"fermenter_count": 6, "fermenter_height_m": 18.0, "soil_bearing_kpa": 150.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["tank_hoop_stress_mpa"], b.solved_physics["tank_hoop_stress_mpa"]),
    )
    verify_facility_fail_closed("STRUC-05-018", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-018", {"fermenter_count": 0})


def test_struc_05_019_pharmaceutical_plant_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-019",
        {"width_m": 24.0, "bay_count": 4, "air_changes_hr": 25.0, "soil_bearing_kpa": 240.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"iso_14644_cleanroom_particle_cfd_cascade", "api_synthesis_solvent_containment_validation"})

    verify_facility_changed_input(
        "STRUC-05-019",
        {"width_m": 22.0, "air_changes_hr": 20.0, "soil_bearing_kpa": 260.0},
        {"width_m": 28.0, "air_changes_hr": 40.0, "soil_bearing_kpa": 150.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["airflow_m3_s"], b.solved_physics["airflow_m3_s"]),
    )
    verify_facility_fail_closed("STRUC-05-019", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-019", {"air_changes_hr": 2.0})


def test_struc_05_021_mining_headframe_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-021",
        {"tower_height_m": 34.0, "tower_base_width_m": 8.0, "hoist_load_kn": 650.0, "ore_silo_diameter_m": 10.0, "soil_bearing_kpa": 350.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"underground_rock_burst_rope_snap_shock", "hoist_braking_fatigue_spectrum"})

    verify_facility_changed_input(
        "STRUC-05-021",
        {"tower_height_m": 30.0, "hoist_load_kn": 500.0, "soil_bearing_kpa": 360.0},
        {"tower_height_m": 44.0, "hoist_load_kn": 1200.0, "soil_bearing_kpa": 220.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["collar_width_m"], b.solved_physics["collar_width_m"]),
    )
    verify_facility_fail_closed("STRUC-05-021", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-021", {"hoist_load_kn": None})


def test_struc_05_022_ore_processing_plant_positive_changed_and_incomplete() -> None:
    res, parity = verify_facility_end_to_end(
        "STRUC-05-022",
        {"crusher_bay_width_m": 22.0, "bay_count": 4, "crane_capacity_t": 35.0, "thickener_diameter_m": 22.0, "soil_bearing_kpa": 300.0, "soil_bearing_source": "SITE_DATA"},
        expect_unsupported_claims=True,
        check_step=True,
    )
    assert parity["step_bytes_len"] > 0 and parity["glb_bytes_len"] > 0 and parity["ifc_bytes_len"] > 0
    _assert_unsupported_keys(res, {"crusher_rotor_harmonic_dynamic_ssi", "slurry_abrasion_liner_wear_life"})

    verify_facility_changed_input(
        "STRUC-05-022",
        {"crane_capacity_t": 25.0, "thickener_diameter_m": 18.0, "soil_bearing_kpa": 320.0},
        {"crane_capacity_t": 55.0, "thickener_diameter_m": 28.0, "soil_bearing_kpa": 180.0},
        delta_check=lambda b, c: assert_gt(c.solved_physics["thickener_hoop_stress_mpa"], b.solved_physics["thickener_hoop_stress_mpa"]),
    )
    verify_facility_fail_closed("STRUC-05-022", {"incomplete": True})
    verify_facility_fail_closed("STRUC-05-022", {"thickener_diameter_m": 2.0})


def assert_gt(a: float, b: float) -> None:
    assert a > b, f"Expected {a} > {b}"
