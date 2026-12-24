"""Batch B Verified Facility Tests — 6 Underground, Aviation & Space Facilities (Wave 6)."""

from __future__ import annotations

import pytest

from app.services.design.verified_facility_builders import (
    VerifiedFacilitySpec,
    get_verified_facility_builder,
    list_verified_facility_ids,
    resolve_verified_facility_id,
)
from app.services.design.verified_facility_builders.underground_aviation import (
    FACILITY_ALIASES,
    FACILITY_BUILDERS,
)
from tests.verified_facility_test_helpers import (
    verify_facility_changed_input,
    verify_facility_end_to_end,
    verify_facility_fail_closed,
)

BATCH_B_IDS: tuple[str, ...] = (
    "STRUC-09-022",
    "STRUC-09-023",
    "STRUC-10-016",
    "STRUC-10-017",
    "STRUC-10-018",
    "STRUC-10-019",
)


def test_batch_b_exports_and_registry_wiring() -> None:
    assert tuple(sorted(FACILITY_BUILDERS.keys())) == BATCH_B_IDS
    assert tuple(sorted(FACILITY_ALIASES.keys())) == BATCH_B_IDS

    registered = set(list_verified_facility_ids())
    for rid in BATCH_B_IDS:
        assert rid in registered
        assert get_verified_facility_builder(rid) is FACILITY_BUILDERS[rid]
        for alias in FACILITY_ALIASES[rid]:
            assert resolve_verified_facility_id(alias) == rid
            assert get_verified_facility_builder(alias) is FACILITY_BUILDERS[rid]


@pytest.mark.parametrize("registry_id", BATCH_B_IDS)
def test_batch_b_positive_e2e_and_3engine_parity(registry_id: str) -> None:
    res, parity = verify_facility_end_to_end(registry_id, expect_unsupported_claims=True, check_step=True)
    assert res.independent_verification.mass_reconciliation_rel_diff <= 0.005
    assert res.governance.compliance_claim_allowed is False
    assert res.readiness_state != "PROFESSIONALLY_APPROVED"
    assert res.dual_audience_report.owner_summary.plain_english_overview
    assert res.dual_audience_report.engineer_deliverables.audit_entries_count == len(res.audit_trail)
    assert parity["step_bytes_len"] > 1000
    assert parity["glb_bytes_len"] > 500
    assert parity["ifc_bytes_len"] > 1000
    assert parity["ids_result"]["passed"] is True


def test_struc_09_022_repository_changed_and_fail_closed() -> None:
    base = {
        "shaft_depth_m": 36.0,
        "shaft_diameter_m": 8.0,
        "tunnel_diameter_m": 6.4,
        "tunnel_length_m": 30.0,
        "vent_airflow_m3_s": 18.0,
        "soil_bearing_kpa": 360.0,
    }
    changed = {
        **base,
        "shaft_depth_m": 48.0,
        "tunnel_length_m": 45.0,
        "vent_airflow_m3_s": 28.0,
        "soil_bearing_kpa": 420.0,
    }

    def _inv(b, c):
        assert c.solved_physics["tunnel_diameter_m"] == b.solved_physics["tunnel_diameter_m"]

    def _delta(b, c):
        assert c.solved_physics["tunnel_length_m"] > b.solved_physics["tunnel_length_m"]
        assert c.solved_physics["shaft_depth_m"] > b.solved_physics["shaft_depth_m"]
        assert c.cost_summary["total_mass_tons"] > b.cost_summary["total_mass_tons"]

    verify_facility_changed_input("STRUC-09-022", base, changed, invariant_check=_inv, delta_check=_delta)

    # Contradictory overburden < shaft_depth, out-of-envelope, and incomplete
    verify_facility_fail_closed("STRUC-09-022", {**base, "overburden_depth_m": 20.0})
    verify_facility_fail_closed("STRUC-09-022", {**base, "tunnel_diameter_m": 25.0})
    verify_facility_fail_closed("STRUC-09-022", {"incomplete": True})
    verify_facility_fail_closed("STRUC-09-022", {"tunnel_length_m": None})


def test_struc_09_023_underground_lab_changed_and_fail_closed() -> None:
    base = {
        "shaft_depth_m": 28.0,
        "tunnel_diameter_m": 6.4,
        "tunnel_length_m": 36.0,
        "cavern_span_m": 11.2,
        "cooling_mw": 1.8,
        "soil_bearing_kpa": 340.0,
    }
    changed = {
        **base,
        "tunnel_length_m": 48.0,
        "cavern_span_m": 13.5,
        "cooling_mw": 3.2,
    }

    def _inv(b, c):
        assert c.solved_physics["tunnel_diameter_m"] == b.solved_physics["tunnel_diameter_m"]

    def _delta(b, c):
        assert c.solved_physics["cooling_mw"] > b.solved_physics["cooling_mw"]
        assert c.solved_physics["cavern_span_m"] > b.solved_physics["cavern_span_m"]
        assert c.solved_physics["pipe_vel_ms"] > b.solved_physics["pipe_vel_ms"]

    verify_facility_changed_input("STRUC-09-023", base, changed, invariant_check=_inv, delta_check=_delta)

    verify_facility_fail_closed("STRUC-09-023", {**base, "cavern_span_m": 5.0})
    verify_facility_fail_closed("STRUC-09-023", {**base, "cooling_mw": 50.0})
    verify_facility_fail_closed("STRUC-09-023", {"incomplete": True})


def test_struc_10_016_spaceport_changed_and_fail_closed() -> None:
    base = VerifiedFacilitySpec(
        registry_id="STRUC-10-016",
        structure_type="spaceport",
        label="Spaceport",
        discipline="aviation_space",
        soil_bearing_kpa=260.0,
        soil_bearing_source="SITE_DATA",
        wind_speed_ms=48.0,
        wind_speed_source="SITE_DATA",
        params={
            "runway_length_m": 90.0,
            "runway_width_m": 45.0,
            "hangar_width_m": 28.0,
            "hangar_eave_m": 11.0,
            "gantry_height_m": 32.0,
            "tank_diameter_m": 10.0,
        },
    )
    changed = VerifiedFacilitySpec(
        registry_id="STRUC-10-016",
        structure_type="spaceport",
        label="Spaceport",
        discipline="aviation_space",
        soil_bearing_kpa=320.0,
        soil_bearing_source="SITE_DATA",
        wind_speed_ms=52.0,
        wind_speed_source="SITE_DATA",
        params={
            "runway_length_m": 120.0,
            "runway_width_m": 45.0,
            "hangar_width_m": 32.0,
            "hangar_eave_m": 12.5,
            "gantry_height_m": 40.0,
            "tank_diameter_m": 12.0,
        },
    )

    def _delta(b, c):
        assert c.solved_physics["runway_length_m"] > b.solved_physics["runway_length_m"]
        assert c.solved_physics["gantry_height_m"] > b.solved_physics["gantry_height_m"]
        assert c.solved_physics["hoop_stress_mpa"] > b.solved_physics["hoop_stress_mpa"]

    verify_facility_changed_input("STRUC-10-016", base, changed, delta_check=_delta)

    verify_facility_fail_closed("STRUC-10-016", {"hangar_eave_m": 20.0, "gantry_height_m": 18.0})
    verify_facility_fail_closed("STRUC-10-016", {"runway_length_m": 5.0})
    verify_facility_fail_closed("STRUC-10-016", {"missing_critical_fields": ["runway_length_m"]})


def test_struc_10_017_launch_pad_changed_and_fail_closed() -> None:
    base = {
        "deck_width_m": 18.0,
        "trench_depth_m": 6.0,
        "tower_height_m": 36.0,
        "pile_length_m": 18.0,
        "deluge_flow_l_s": 160.0,
        "soil_bearing_kpa": 300.0,
    }
    changed = {
        **base,
        "deck_width_m": 22.0,
        "tower_height_m": 45.0,
        "deluge_flow_l_s": 320.0,
    }

    def _inv(b, c):
        assert c.solved_physics["trench_depth_m"] == b.solved_physics["trench_depth_m"]

    def _delta(b, c):
        assert c.solved_physics["tower_height_m"] > b.solved_physics["tower_height_m"]
        assert c.solved_physics["deluge_flow_l_s"] > b.solved_physics["deluge_flow_l_s"]

    verify_facility_changed_input("STRUC-10-017", base, changed, invariant_check=_inv, delta_check=_delta)

    verify_facility_fail_closed("STRUC-10-017", {**base, "trench_depth_m": 17.0, "pile_length_m": 16.0})
    verify_facility_fail_closed("STRUC-10-017", {**base, "deluge_flow_l_s": float("nan")})
    verify_facility_fail_closed("STRUC-10-017", {"incomplete": True})


def test_struc_10_018_vab_changed_and_fail_closed() -> None:
    base = {
        "width_m": 28.0,
        "depth_m": 24.0,
        "highbay_height_m": 38.0,
        "crane_capacity_t": 50.0,
        "pile_length_m": 18.0,
    }
    changed = {
        **base,
        "width_m": 32.0,
        "highbay_height_m": 52.0,
        "crane_capacity_t": 100.0,
    }

    def _inv(b, c):
        assert c.solved_physics["depth_m"] == b.solved_physics["depth_m"]

    def _delta(b, c):
        assert c.solved_physics["highbay_height_m"] > b.solved_physics["highbay_height_m"]
        assert c.solved_physics["crane_capacity_t"] > b.solved_physics["crane_capacity_t"]

    verify_facility_changed_input("STRUC-10-018", base, changed, invariant_check=_inv, delta_check=_delta)

    verify_facility_fail_closed("STRUC-10-018", {**base, "crane_rail_height_m": 37.0})
    verify_facility_fail_closed("STRUC-10-018", {**base, "highbay_height_m": 250.0})
    verify_facility_fail_closed("STRUC-10-018", {"crane_capacity_t": None})


def test_struc_10_019_test_stand_changed_and_fail_closed() -> None:
    base = {
        "engine_thrust_kn": 2200.0,
        "stand_height_m": 18.0,
        "stand_width_m": 12.0,
        "trench_depth_m": 5.5,
        "deluge_flow_l_s": 140.0,
        "soil_bearing_kpa": 350.0,
    }
    changed = {
        **base,
        "engine_thrust_kn": 4500.0,
        "stand_height_m": 24.0,
        "deluge_flow_l_s": 260.0,
        "soil_bearing_kpa": 450.0,
    }

    def _inv(b, c):
        assert c.solved_physics["trench_depth_m"] == b.solved_physics["trench_depth_m"]

    def _delta(b, c):
        assert c.solved_physics["engine_thrust_kn"] > b.solved_physics["engine_thrust_kn"]
        assert c.solved_physics["stand_height_m"] > b.solved_physics["stand_height_m"]
        assert c.solved_physics["ur_column"] != b.solved_physics["ur_column"]

    verify_facility_changed_input("STRUC-10-019", base, changed, invariant_check=_inv, delta_check=_delta)

    verify_facility_fail_closed("STRUC-10-019", {**base, "stand_height_m": 6.5, "trench_depth_m": 5.5})
    verify_facility_fail_closed("STRUC-10-019", {**base, "engine_thrust_kn": -100.0})
    verify_facility_fail_closed("STRUC-10-019", {"incomplete": True})
