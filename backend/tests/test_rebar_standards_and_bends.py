"""Tests for reinforcement code profiles, mandrel bend geometry, Ld/lap rules, and seismic confinement specs."""

from __future__ import annotations

import pytest

from app.domain.rebar_standards import (
    CODE_PROFILES,
    resolve_code_profile,
    resolve_nominal_mass_kg_per_m,
    resolve_required_cover_mm,
)
from app.domain.universal_component import UniversalGeometryMeta, compute_bar_cut_length_m
from app.services.design.rebar_anchorage_seismic import (
    compute_development_and_lap,
    compute_seismic_confinement_spec,
)
from app.services.design.rebar_bend_geometry import (
    analyze_bar_bends,
    generate_shape_diagram_data,
)


def test_code_profiles_isolated_no_silent_cross_code_mixing() -> None:
    in_prof = resolve_code_profile("IN_IS456_2000_IS13920_2016")
    us_prof = resolve_code_profile("US_ACI318_25_CRSI_31")
    uk_prof = resolve_code_profile("UK_BS_EN1992_BS8666_2020")
    eu_prof = resolve_code_profile("EU_EN1992_ISO3766_2003")

    assert len(CODE_PROFILES) == 4
    assert in_prof.jurisdiction == "IN" and "IS 13920" in in_prof.seismic_code
    assert us_prof.jurisdiction == "US" and "ACI" in us_prof.concrete_design_code
    assert uk_prof.jurisdiction == "UK" and "8666" in uk_prof.scheduling_standard
    assert eu_prof.jurisdiction == "EU" and "3766" in eu_prof.scheduling_standard

    assert "Fe500D" in in_prof.allowed_rebar_grades
    assert "Fe500D" not in us_prof.allowed_rebar_grades
    assert "Gr60" in us_prof.allowed_rebar_grades
    assert "Gr60" not in in_prof.allowed_rebar_grades

    with pytest.raises(ValueError, match="Unsupported reinforcement CodeProfile"):
        resolve_code_profile("UNKNOWN_MIXED_CODE")


def test_nominal_mass_and_face_cover_rules_vary_by_profile() -> None:
    in_p = resolve_code_profile("IN_IS456_2000_IS13920_2016")
    us_p = resolve_code_profile("US_ACI318_25_CRSI_31")

    assert abs(resolve_nominal_mass_kg_per_m(20.0, in_p) - 2.466) < 0.01
    assert abs(resolve_nominal_mass_kg_per_m(16.0, us_p) - 1.552) < 0.01

    cov_earth = resolve_required_cover_mm(in_p, member_type="footing", exposure_class="against_earth", face="bottom")
    cov_mild_slab = resolve_required_cover_mm(in_p, member_type="slab", exposure_class="mild", face="bottom")
    assert cov_earth["required_cover_mm"] >= 75.0
    assert cov_earth["reference_surface"] == "outer_link_surface"
    assert cov_mild_slab["required_cover_mm"] == 20.0


def test_true_arc_mandrel_bends_and_manufacturability_detection() -> None:
    # 90-deg L-bar under IS 2502: T16 (<=16mm -> Dm=4d=64mm), T20 (>16mm -> Dm=7d=140mm)
    l_pts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.30)]
    res_16 = analyze_bar_bends(
        l_pts,
        diameter_mm=16.0,
        code_profile_id="IN_IS456_2000_IS13920_2016",
        shape_code="11",
    )
    assert res_16.manufacturable is True
    assert res_16.mandrel_diameter_mm == 64.0

    res = analyze_bar_bends(
        l_pts,
        diameter_mm=20.0,
        code_profile_id="IN_IS456_2000_IS13920_2016",
        shape_code="11",
    )
    assert res.manufacturable is True
    assert res.mandrel_diameter_mm == 140.0
    assert len(res.bend_events) == 1
    assert abs(res.bend_events[0].angle_deg - 90.0) < 0.5
    assert res.bend_events[0].arc_length_mm > 0.0
    assert len(res.dense_centerline_m) > len(l_pts)
    # Centerline true arc path is strictly shorter than raw corner polyline sum
    assert res.true_arc_cut_length_mm < res.raw_polyline_length_mm

    # Unmanufacturable: tiny 40 mm leg on a 25 mm bar (< 4d = 100 mm) inside thin 60 mm slab
    bad_pts = [(0.0, 0.0, 0.0), (0.04, 0.0, 0.0), (0.04, 0.0, 0.04)]
    bad_res = analyze_bar_bends(
        bad_pts,
        diameter_mm=25.0,
        code_profile_id="IN_IS456_2000_IS13920_2016",
        shape_code="11",
        member_min_thickness_mm=60.0,
        cover_mm=25.0,
    )
    assert bad_res.manufacturable is False
    assert len(bad_res.warnings) >= 1

    # UniversalGeometryMeta cut length dispatch with code_profile_id
    u_geom = UniversalGeometryMeta(
        profile="l_bar",
        diameter_mm=20.0,
        centerline_m=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 0.0, 0.30]],
        shape_code="11",
        code_profile_id="IN_IS456_2000_IS13920_2016",
    )
    cut_m = compute_bar_cut_length_m(u_geom)
    assert abs(cut_m - res.standard_cut_length_mm / 1000.0) < 0.002


def test_shape_diagram_svg_and_anchorage_seismic_formulas() -> None:
    svg_51 = generate_shape_diagram_data("51", {"A": 360.0, "B": 360.0}, diameter_mm=10.0, hook_angle_deg=135.0)
    assert svg_51["shape_code"] == "51"
    assert "135" in str(svg_51["labels"])

    # Compare tension Ld for IN vs US vs EC2, plus top-bar 1.3x and bundle 1.2x multipliers
    ld_in = compute_development_and_lap(
        code_profile_id="IN_IS456_2000_IS13920_2016",
        concrete_grade="M35",
        rebar_grade="Fe500D",
        bar_dia_mm=20.0,
        stress_state="tension",
    )
    ld_in_top = compute_development_and_lap(
        code_profile_id="IN_IS456_2000_IS13920_2016",
        concrete_grade="M35",
        rebar_grade="Fe500D",
        bar_dia_mm=20.0,
        stress_state="tension",
        is_top_bar=True,
        bundle_count=2,
    )
    ld_us = compute_development_and_lap(
        code_profile_id="US_ACI318_25_CRSI_31",
        concrete_grade="C35",
        rebar_grade="Gr60",
        bar_dia_mm=20.0,
        stress_state="tension",
    )
    assert ld_in["development_length_ld_mm"] > 600.0
    assert ld_in_top["development_length_ld_mm"] > ld_in["development_length_ld_mm"]
    assert ld_in["required_stagger_c2c_mm"] == round(1.3 * ld_in["lap_length_mm"], 1)
    assert ld_us["clause_ref"].startswith("ACI")

    # Seismic confinement specs for 450x450 mm column in Zone III
    seis_col = compute_seismic_confinement_spec(
        code_profile_id="IN_IS456_2000_IS13920_2016",
        member_type="column",
        width_mm=450.0,
        depth_mm=450.0,
        clear_span_or_height_mm=3600.0,
        cover_mm=40.0,
        main_bar_dia_mm=20.0,
        tie_dia_mm=10.0,
        seismic_zone="III",
    )
    assert seis_col["confinement_zone_length_mm"] >= 600.0
    assert seis_col["confinement_spacing_max_mm"] <= 100.0
    assert seis_col["first_tie_offset_max_mm"] <= 50.0
    assert seis_col["hook_angle_deg"] == 135.0
    assert seis_col["lap_prohibited_in_confinement_zone"] is True
