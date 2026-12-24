"""Batch C Verification Tests — 5 Water, Marine & Energy Facilities (Wave 6).

Facilities covered:
  - STRUC-12-044 (REG-341): Waste-to-Energy (WtE) plant / Incinerator
  - STRUC-13-004 (REG-347): Oil & LNG marine terminal
  - STRUC-13-032 (REG-375): Offshore oil & gas platform
  - STRUC-14-003 (REG-381): Thermal power plant
  - STRUC-14-004 (REG-382): Nuclear power plant
"""

from __future__ import annotations

import pytest

from app.services.design.verified_facility_builders import (
    get_verified_facility_builder,
    resolve_verified_facility_id,
)
from tests.verified_facility_test_helpers import (
    verify_facility_changed_input,
    verify_facility_end_to_end,
    verify_facility_fail_closed,
)


def _assert_unsupported_reason_present(result, *tokens: str) -> None:
    reasons = " ".join(
        f"{chk} {reason}"
        for rec in result.code_coverage
        for chk, reason in rec.unsupported_reasons.items()
    ).lower()
    for tok in tokens:
        assert tok.lower() in reasons, f"Expected specialist limitation token {tok!r} in {reasons!r}"


def test_batch_c_registry_and_aliases() -> None:
    expected = {
        "STRUC-12-044": ("wte plant", "incinerator", "waste_to_energy_plant"),
        "STRUC-13-004": ("lng marine terminal", "oil & lng marine terminal", "oil_lng_marine_terminal"),
        "STRUC-13-032": ("offshore platform", "offshore jacket platform", "offshore_oil_gas_platform"),
        "STRUC-14-003": ("thermal power plant", "coal power plant", "thermal_power_plant"),
        "STRUC-14-004": ("nuclear power plant", "reactor containment", "nuclear_power_plant"),
    }
    for rid, aliases in expected.items():
        assert get_verified_facility_builder(rid) is not None
        for alias in aliases:
            assert resolve_verified_facility_id(alias) == rid
            assert get_verified_facility_builder(alias) is not None


def test_struc_12_044_wte_plant_e2e_changed_and_fail_closed() -> None:
    res, stats = verify_facility_end_to_end("STRUC-12-044", check_step=True)
    assert stats["step_bytes_len"] > 0
    assert stats["glb_bytes_len"] > 0
    assert stats["ifc_bytes_len"] > 0
    _assert_unsupported_reason_present(res, "combustion", "cfd", "dioxin")

    verify_facility_changed_input(
        "STRUC-12-044",
        {"hall_width_m": 26.0, "chimney_height_m": 60.0, "crane_capacity_t": 20.0},
        {"hall_width_m": 32.0, "chimney_height_m": 75.0, "crane_capacity_t": 35.0},
        invariant_check=lambda base, chg: (
            assert_eq(base.registry_id, chg.registry_id),
            assert_gt(chg.solved_physics["chimney_height_m"], base.solved_physics["chimney_height_m"]),
        ),
    )

    verify_facility_fail_closed("STRUC-12-044", {"incomplete": True})
    verify_facility_fail_closed("STRUC-12-044", {"chimney_height_m": None})
    verify_facility_fail_closed("STRUC-12-044", {"hall_width_m": 28.0, "eave_height_m": 12.0, "crane_rail_height_m": 11.5})
    verify_facility_fail_closed("STRUC-12-044", {"chimney_height_m": 500.0})


def test_struc_13_004_oil_lng_marine_terminal_e2e_changed_and_fail_closed() -> None:
    res, stats = verify_facility_end_to_end("STRUC-13-004", check_step=True)
    assert stats["step_bytes_len"] > 0
    assert stats["glb_bytes_len"] > 0
    assert stats["ifc_bytes_len"] > 0
    _assert_unsupported_reason_present(res, "nfpa 59a", "cryogenic", "hydrodynamic")

    verify_facility_changed_input(
        "STRUC-13-004",
        {"vessel_dwt_t": 65000.0, "tank_diameter_m": 22.0, "tank_height_m": 16.0},
        {"vessel_dwt_t": 145000.0, "tank_diameter_m": 28.0, "tank_height_m": 20.0},
        invariant_check=lambda base, chg: (
            assert_eq(base.registry_id, chg.registry_id),
            assert_gt(chg.solved_physics["e_berth_knm"], base.solved_physics["e_berth_knm"]),
        ),
    )

    verify_facility_fail_closed("STRUC-13-004", {"missing_critical_fields": ["vessel_dwt_t"]})
    verify_facility_fail_closed("STRUC-13-004", {"tank_diameter_m": None})
    verify_facility_fail_closed("STRUC-13-004", {"water_depth_m": 120.0})
    verify_facility_fail_closed("STRUC-13-004", {"tank_height_m": float("nan")})


def test_struc_13_032_offshore_platform_e2e_changed_and_fail_closed() -> None:
    res, stats = verify_facility_end_to_end("STRUC-13-032", check_step=True)
    assert stats["step_bytes_len"] > 0
    assert stats["glb_bytes_len"] > 0
    assert stats["ifc_bytes_len"] > 0
    _assert_unsupported_reason_present(res, "api rp 2a", "fatigue", "blowout")

    verify_facility_changed_input(
        "STRUC-13-032",
        {"jacket_width_m": 18.0, "water_depth_m": 30.0, "jacket_height_m": 40.0, "topside_load_t": 2400.0},
        {"jacket_width_m": 22.0, "water_depth_m": 38.0, "jacket_height_m": 50.0, "topside_load_t": 3600.0},
        invariant_check=lambda base, chg: (
            assert_eq(base.registry_id, chg.registry_id),
            assert_gt(chg.solved_physics["topside_load_t"], base.solved_physics["topside_load_t"]),
        ),
    )

    verify_facility_fail_closed("STRUC-13-032", {"incomplete": True})
    verify_facility_fail_closed("STRUC-13-032", {"topside_load_t": None})
    verify_facility_fail_closed("STRUC-13-032", {"water_depth_m": 40.0, "jacket_height_m": 35.0})
    verify_facility_fail_closed("STRUC-13-032", {"water_depth_m": 15.0, "wave_height_m": 14.5})


def test_struc_14_003_thermal_power_plant_e2e_changed_and_fail_closed() -> None:
    res, stats = verify_facility_end_to_end("STRUC-14-003", check_step=True)
    assert stats["step_bytes_len"] > 0
    assert stats["glb_bytes_len"] > 0
    assert stats["ifc_bytes_len"] > 0
    _assert_unsupported_reason_present(res, "creep", "turbine", "rotor")

    verify_facility_changed_input(
        "STRUC-14-003",
        {"rated_mw": 350.0, "cooling_tower_height_m": 75.0, "turbine_hall_width_m": 28.0},
        {"rated_mw": 660.0, "cooling_tower_height_m": 95.0, "turbine_hall_width_m": 34.0},
        invariant_check=lambda base, chg: (
            assert_eq(base.registry_id, chg.registry_id),
            assert_gt(chg.solved_physics["rated_mw"], base.solved_physics["rated_mw"]),
        ),
    )

    verify_facility_fail_closed("STRUC-14-003", {"incomplete": True})
    verify_facility_fail_closed("STRUC-14-003", {"rated_mw": None})
    verify_facility_fail_closed("STRUC-14-003", {"rated_mw": 9999.0})
    verify_facility_fail_closed("STRUC-14-003", {"cooling_tower_height_m": float("inf")})


def test_struc_14_004_nuclear_power_plant_e2e_changed_and_fail_closed() -> None:
    res, stats = verify_facility_end_to_end("STRUC-14-004", check_step=True)
    assert stats["step_bytes_len"] > 0
    assert stats["glb_bytes_len"] > 0
    assert stats["ifc_bytes_len"] > 0
    _assert_unsupported_reason_present(res, "loca", "pra", "aircraft")

    verify_facility_changed_input(
        "STRUC-14-004",
        {"containment_diameter_m": 36.0, "containment_wall_height_m": 42.0, "design_pressure_kpa": 380.0},
        {"containment_diameter_m": 42.0, "containment_wall_height_m": 48.0, "design_pressure_kpa": 460.0},
        invariant_check=lambda base, chg: (
            assert_eq(base.registry_id, chg.registry_id),
            assert_gt(chg.solved_physics["hoop_stress_mpa"], base.solved_physics["hoop_stress_mpa"]),
        ),
    )

    verify_facility_fail_closed("STRUC-14-004", {"incomplete": True})
    verify_facility_fail_closed("STRUC-14-004", {"containment_diameter_m": None})
    verify_facility_fail_closed("STRUC-14-004", {"containment_thickness_m": 0.10})
    verify_facility_fail_closed("STRUC-14-004", {"design_pressure_kpa": -50.0})


def assert_eq(a, b) -> None:
    assert a == b


def assert_gt(a: float, b: float) -> None:
    assert a > b
