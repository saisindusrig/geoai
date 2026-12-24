"""Batch D Verified Facility Tests — Specialized Facilities (Wave 6)."""

from __future__ import annotations

from tests.verified_facility_test_helpers import (
    verify_facility_changed_input,
    verify_facility_end_to_end,
    verify_facility_fail_closed,
)


def test_struc_17_003_underground_missile_silo_positive_changed_and_incomplete() -> None:
    """STRUC-17-003 (REG-463): Underground missile silo positive E2E, changed-input invariants, and fail-closed."""
    base_res, parity = verify_facility_end_to_end(
        "STRUC-17-003",
        {
            "silo_inner_diameter_m": 7.6,
            "wall_thickness_m": 0.90,
            "silo_depth_m": 28.0,
            "bunker_width_m": 10.0,
            "bunker_depth_m": 12.0,
            "bunker_height_m": 5.0,
            "blast_overpressure_kpa": 350.0,
            "soil_bearing_kpa": 320.0,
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
    assert base_res.governance.compliance_claim_allowed is False
    assert base_res.readiness_state != "PROFESSIONALLY_APPROVED"

    mass_deltas = [d for d in base_res.independent_verification.deltas if d.check_id == "mass_reconciliation_kg"]
    assert len(mass_deltas) == 1
    assert mass_deltas[0].passed is True
    assert mass_deltas[0].tolerance <= 0.005
    assert mass_deltas[0].primary_value > 0.0
    assert mass_deltas[0].independent_value > 0.0
    assert base_res.independent_verification.mass_reconciliation_rel_diff <= 0.005

    unsupported_keys = {
        chk
        for rec in base_res.code_coverage
        for chk, status in rec.check_coverage.items()
        if status == "UNSUPPORTED"
    }
    assert "weapon_ground_shock_impulse_spectrum" in unsupported_keys
    assert "emp_faraday_shielding_attenuation" in unsupported_keys

    # Changed-input test: deeper silo + higher blast overpressure + higher heat load holding silo ID fixed
    def _check_invariants(base, changed) -> None:
        assert base.solved_physics["silo_inner_diameter_m"] == changed.solved_physics["silo_inner_diameter_m"] == 7.6

    def _check_deltas(base, changed) -> None:
        assert changed.solved_physics["hoop_stress_mpa"] > base.solved_physics["hoop_stress_mpa"]
        assert changed.solved_physics["blast_door_mu_knm"] > base.solved_physics["blast_door_mu_knm"]
        assert changed.solved_physics["hvac_total_kw"] > base.solved_physics["hvac_total_kw"]
        assert changed.cost_summary != base.cost_summary

    verify_facility_changed_input(
        "STRUC-17-003",
        {
            "silo_inner_diameter_m": 7.6,
            "wall_thickness_m": 0.90,
            "silo_depth_m": 24.0,
            "blast_overpressure_kpa": 300.0,
            "equipment_heat_load_kw": 160.0,
            "soil_bearing_kpa": 340.0,
        },
        {
            "silo_inner_diameter_m": 7.6,
            "wall_thickness_m": 0.90,
            "silo_depth_m": 34.0,
            "blast_overpressure_kpa": 550.0,
            "equipment_heat_load_kw": 280.0,
            "soil_bearing_kpa": 260.0,
        },
        invariant_check=_check_invariants,
        delta_check=_check_deltas,
        check_step=False,
    )

    # Fail-closed on incomplete / contradictory / out-of-envelope inputs
    verify_facility_fail_closed("STRUC-17-003", {"incomplete": True})
    verify_facility_fail_closed("STRUC-17-003", {"silo_inner_diameter_m": None})
    verify_facility_fail_closed("STRUC-17-003", {"silo_depth_m": 6.0})
    verify_facility_fail_closed(
        "STRUC-17-003",
        {"silo_inner_diameter_m": 6.0, "wall_thickness_m": 2.8},
    )
    verify_facility_fail_closed(
        "STRUC-17-003",
        {"silo_inner_diameter_m": 6.0, "inner_frame_width_m": 5.5},
    )


def test_struc_17_015_synchrotron_facility_positive_changed_and_incomplete() -> None:
    """STRUC-17-015 (REG-475): Particle accelerator & Synchrotron facility positive E2E, changed-input, fail-closed."""
    base_res, parity = verify_facility_end_to_end(
        "STRUC-17-015",
        {
            "ring_diameter_m": 36.0,
            "tunnel_outer_diameter_m": 6.4,
            "lining_thickness_m": 0.45,
            "mat_thickness_m": 1.5,
            "beam_energy_gev": 3.0,
            "hall_width_m": 20.0,
            "hall_bay_count": 4,
            "hall_bay_spacing_m": 6.0,
            "hall_eave_height_m": 10.0,
            "crane_capacity_t": 20.0,
            "soil_bearing_kpa": 260.0,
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
    assert parity["evaluated_unique_profiles"] >= 9
    assert base_res.governance.compliance_claim_allowed is False
    assert base_res.readiness_state != "PROFESSIONALLY_APPROVED"

    mass_deltas = [d for d in base_res.independent_verification.deltas if d.check_id == "mass_reconciliation_kg"]
    assert len(mass_deltas) == 1
    assert mass_deltas[0].passed is True
    assert mass_deltas[0].tolerance <= 0.005
    assert mass_deltas[0].primary_value > 0.0
    assert mass_deltas[0].independent_value > 0.0
    assert base_res.independent_verification.mass_reconciliation_rel_diff <= 0.005

    unsupported_keys = {
        chk
        for rec in base_res.code_coverage
        for chk, status in rec.check_coverage.items()
        if status == "UNSUPPORTED"
    }
    assert "ionizing_radiation_dose_attenuation_fluka_mcnp" in unsupported_keys
    assert "nanometer_micro_vibration_modal_psd" in unsupported_keys

    # Changed-input test: larger ring + higher beam energy + lower soil SBC holding hall eave height fixed
    def _check_invariants(base, changed) -> None:
        assert base.solved_physics["hall_eave_height_m"] == changed.solved_physics["hall_eave_height_m"] == 10.0

    def _check_deltas(base, changed) -> None:
        assert changed.solved_physics["ring_diameter_m"] > base.solved_physics["ring_diameter_m"]
        assert changed.solved_physics["hvac_total_kw"] > base.solved_physics["hvac_total_kw"]
        assert changed.solved_physics["pad_footing_width_m"] >= base.solved_physics["pad_footing_width_m"]
        assert changed.cost_summary != base.cost_summary

    verify_facility_changed_input(
        "STRUC-17-015",
        {
            "ring_diameter_m": 32.0,
            "beam_energy_gev": 2.5,
            "hall_eave_height_m": 10.0,
            "crane_capacity_t": 15.0,
            "soil_bearing_kpa": 300.0,
        },
        {
            "ring_diameter_m": 44.0,
            "beam_energy_gev": 6.0,
            "hall_eave_height_m": 10.0,
            "crane_capacity_t": 30.0,
            "soil_bearing_kpa": 140.0,
        },
        invariant_check=_check_invariants,
        delta_check=_check_deltas,
        check_step=False,
    )

    # Fail-closed on incomplete / contradictory / out-of-envelope inputs
    verify_facility_fail_closed("STRUC-17-015", {"incomplete": True})
    verify_facility_fail_closed("STRUC-17-015", {"ring_diameter_m": None})
    verify_facility_fail_closed("STRUC-17-015", {"ring_diameter_m": 10.0})
    verify_facility_fail_closed(
        "STRUC-17-015",
        {"hall_eave_height_m": 8.0, "crane_rail_height_m": 7.5},
    )
    verify_facility_fail_closed(
        "STRUC-17-015",
        {"hall_depth_m": 30.0, "hall_bay_count": 3, "hall_bay_spacing_m": 6.0},
    )
