"""Black-box acceptance & analytical benchmark tests for Milestone M5: Civil & Infrastructure Studio Engines.

Validates contracts specified in SPEC.md §7.5 across:
1. civil_alignment_clothoid.py: Euler clothoid TS-SC-CS-ST vs Fresnel integrals (<=1e-4 m),
   multi-PVI parabolic vertical profile (K-values, SSD/PSD per IRC:73 & AASHTO),
   rail equilibrium cant e = G*v^2/(g*R), highway superelevation, LandXML 1.2 XML & IFC4X3 exports.
2. civil_corridor_and_hydrology.py: Prismoidal cut/fill earthwork vs analytical trapezoidal prism
   (<=0.1%), Mass-Haul diagram, Rational (Q=CIA/360) / SCS-CN runoff & monotonic HGL <= EGL network.
3. civil_bridge_rail_engine.py: Continuous-beam moving-load envelopes vs PL/4 & wL^2/8 benchmarks,
   IRC Class A/70R, AASHTO HL-93, Eurocode LM1 multi-span envelopes, PT girder losses/SLS/ULS,
   and 1:8.5 / 1:12 / 1:16 rail turnout geometry & ballast/subgrade stress checks.
4. geotech_fem_plaxis.py: 2D Mohr-Coulomb elastic settlement vs 1D constrained compression (<=2%),
   SSR vs Bishop simplified slope stability FoS (<=10%), braced excavation, 2D Darcy seepage,
   Seed-Idriss liquefaction, and CivilGeotechIndependentVerifier verification + CalculationAuditEntry.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any

import pytest
from pydantic import ValidationError
from scipy.special import fresnel

from app.core.engineering_constants import GAMMA_WATER_KN_M3, GRAVITY_M_S2
from app.services.design.civil_alignment_clothoid import (
    CivilAlignmentRequest,
    ClothoidAlignment,
    PVISpec,
    compute_sight_distance_and_k,
    compute_superelevation_and_cant,
    evaluate_euler_spiral,
    export_ifc4x3_alignment,
    export_landxml_12,
    generate_clothoid_alignment,
)
from app.services.design.civil_bridge_rail_engine import (
    MovingLoadRequest,
    PostTensionedGirderRequest,
    RailTurnoutBallastRequest,
    design_post_tensioned_girder,
    evaluate_rail_turnout_and_track,
    solve_moving_load_envelopes,
)
from app.services.design.civil_corridor_and_hydrology import (
    CorridorTemplateSpec,
    ManholeNodeSpec,
    StormPipeLinkSpec,
    StormwaterNetworkRequest,
    compute_rational_runoff_m3_s,
    compute_scs_cn_runoff,
    run_corridor_sweep_and_mass_haul,
    solve_stormwater_network,
)
from app.services.design.geotech_fem_plaxis import (
    BracedExcavationRequest,
    FemSoilLayerInput,
    LiquefactionRequest,
    SeepageRequest,
    SlopeStabilityRequest,
    assess_liquefaction_seed_idriss,
    run_constrained_compression_fem,
    solve_2d_darcy_seepage,
    solve_braced_excavation_fem,
    solve_slope_stability_ssr_and_bishop,
)
from app.services.design.terrain_geotech import SoilStratum
from app.services.governance import CivilGeotechIndependentVerifier


# ---------------------------------------------------------------------------
# 1. Clothoid Alignment, Vertical Profile, Cant & LandXML / IFC4X3 Exports
# ---------------------------------------------------------------------------


def test_euler_clothoid_matches_fresnel_endpoints_and_tau_within_1e_4_m():
    radius = 250.0
    ls = 75.0
    x_sp, y_sp, theta_sp, _ = evaluate_euler_spiral(ls, radius, ls, direction=1)

    # Exact Fresnel closed-form: scale = sqrt(pi * R * Ls), z = Ls / scale
    scale = math.sqrt(math.pi * radius * ls)
    s_fres, c_fres = fresnel(ls / scale)
    x_exact = scale * float(c_fres)
    y_exact = scale * float(s_fres)
    tau_exact = ls / (2.0 * radius)

    assert abs(x_sp - x_exact) <= 1e-4
    assert abs(y_sp - y_exact) <= 1e-4
    assert abs(theta_sp - tau_exact) <= 1e-6

    # Full TS-SC-CS-ST alignment continuity & tangent-angle checks
    req = CivilAlignmentRequest(
        alignment_name="NH-44-Bypass",
        mode="highway",
        jurisdiction="IN",
        pis_xy_m=[(0.0, 0.0), (300.0, 0.0), (580.0, 220.0), (920.0, 220.0)],
        curve_radii_m=[280.0, 320.0],
        spiral_lengths_m=[70.0, 80.0],
        design_speed_kmh=100.0,
        station_interval_m=20.0,
    )
    al = ClothoidAlignment(req)
    res = al.result
    assert len(res.horizontal_curves) == 2
    assert len(res.audit_entries) >= 3
    assert len(res.views_2d) == 2
    assert len(res.schedules) == 3

    for cv in res.horizontal_curves:
        assert cv.ts_station_m < cv.sc_station_m <= cv.cs_station_m < cv.st_station_m
        assert math.isclose(cv.spiral_angle_rad, cv.ls_in_m / (2.0 * cv.radius_m), rel_tol=1e-9, abs_tol=1e-9)
        assert math.isclose(cv.clothoid_a_m, math.sqrt(cv.radius_m * cv.ls_in_m), rel_tol=1e-9, abs_tol=1e-9)

        # Verify TS -> SC local transform matches Fresnel endpoint within <= 1e-4 m
        pt_ts = al.sample_horizontal(cv.ts_station_m)
        pt_sc = al.sample_horizontal(cv.sc_station_m)
        pt_cs = al.sample_horizontal(cv.cs_station_m)
        pt_st = al.sample_horizontal(cv.st_station_m)

        assert math.hypot(pt_ts[0] - cv.ts_xy_m[0], pt_ts[1] - cv.ts_xy_m[1]) <= 1e-4
        assert math.hypot(pt_sc[0] - cv.sc_xy_m[0], pt_sc[1] - cv.sc_xy_m[1]) <= 1e-4
        assert math.hypot(pt_cs[0] - cv.cs_xy_m[0], pt_cs[1] - cv.cs_xy_m[1]) <= 1e-4
        assert math.hypot(pt_st[0] - cv.st_xy_m[0], pt_st[1] - cv.st_xy_m[1]) <= 1e-4

        # Curvature linear ramp 0 -> +-1/R at SC, constant +-1/R to CS, back to 0 at ST
        assert abs(pt_ts[3]) <= 1e-6
        assert math.isclose(abs(pt_sc[3]), 1.0 / cv.radius_m, rel_tol=1e-4, abs_tol=1e-7)
        assert math.isclose(abs(pt_cs[3]), 1.0 / cv.radius_m, rel_tol=1e-4, abs_tol=1e-7)
        assert abs(pt_st[3]) <= 1e-6

    verifier = CivilGeotechIndependentVerifier()
    v_res = verifier.verify({}, {}, res.verifier_inputs)
    assert v_res.passed is True


def test_vertical_profile_k_values_ssd_psd_and_rail_cant():
    # Multi-PVI profile with crest (+3% -> -2%) and sag (-2% -> +2.5%)
    pvis = [
        PVISpec(station_m=0.0, elevation_m=100.0, curve_length_m=0.0),
        PVISpec(station_m=300.0, elevation_m=109.0, curve_length_m=240.0),  # g1=+3%, g2=-2% -> crest A=5%, K=48
        PVISpec(station_m=600.0, elevation_m=103.0, curve_length_m=180.0),  # g1=-2%, g2=+2.5% -> sag A=4.5%, K=40
        PVISpec(station_m=900.0, elevation_m=110.5, curve_length_m=0.0),
    ]
    res_in = generate_clothoid_alignment(
        CivilAlignmentRequest(
            mode="highway",
            jurisdiction="IN",
            pis_xy_m=[(0.0, 0.0), (450.0, 0.0), (920.0, 120.0)],
            curve_radii_m=400.0,
            spiral_lengths_m=60.0,
            design_speed_kmh=80.0,
            pvis=pvis,
        )
    )
    assert len(res_in.vertical_curves) == 2
    crest, sag = res_in.vertical_curves
    assert crest.curve_type == "crest"
    assert math.isclose(crest.g1_pct, 3.0, rel_tol=1e-6)
    assert math.isclose(crest.g2_pct, -2.0, rel_tol=1e-6)
    assert math.isclose(crest.k_provided, 240.0 / 5.0, rel_tol=1e-6)
    assert sag.curve_type == "sag"
    assert math.isclose(sag.k_provided, 180.0 / 4.5, rel_tol=1e-6)

    # Verify analytical SSD & K_min formulas for IRC:73 vs AASHTO Green Book
    k_irc = compute_sight_distance_and_k(
        design_speed_kmh=80.0, g1_pct=3.0, g2_pct=-2.0, jurisdiction="IN", curve_length_m=240.0
    )
    k_aashto = compute_sight_distance_and_k(
        design_speed_kmh=80.0, g1_pct=3.0, g2_pct=-2.0, jurisdiction="US", curve_length_m=240.0
    )
    ssd_expected = 0.278 * 80.0 * 2.5 + (80.0**2) / (254.0 * (0.35 - 0.02))
    assert math.isclose(k_irc["ssd_m"], ssd_expected, rel_tol=1e-6)
    assert math.isclose(k_aashto["ssd_m"], ssd_expected, rel_tol=1e-6)
    assert k_irc["psd_m"] > k_irc["ssd_m"]
    assert k_aashto["psd_m"] > k_aashto["ssd_m"]
    # IRC object height (0.15m) gives stricter (larger) crest K_min than AASHTO (0.60m)
    assert k_irc["k_min_crest"] > k_aashto["k_min_crest"]

    # Rail equilibrium cant e = G * v^2 / (g * R)
    gauge_m = 1.676
    speed_kmh = 140.0
    r_rail = 1200.0
    cant_info = compute_superelevation_and_cant(
        mode="rail",
        design_speed_kmh=speed_kmh,
        radius_m=r_rail,
        track_gauge_m=gauge_m,
        max_cant_mm=165.0,
        max_cant_deficiency_mm=100.0,
    )
    v_ms = speed_kmh / 3.6
    e_exact_m = (gauge_m * v_ms * v_ms) / (GRAVITY_M_S2 * r_rail)
    assert math.isclose(cant_info["cant_eq_m"], e_exact_m, rel_tol=1e-9)
    assert math.isclose(cant_info["cant_eq_mm"], e_exact_m * 1000.0, rel_tol=1e-9)
    assert cant_info["cant_ok"] is True

    # Excess speed exceeds cant + cant deficiency limit
    cant_over = compute_superelevation_and_cant(
        mode="rail",
        design_speed_kmh=180.0,
        radius_m=r_rail,
        track_gauge_m=gauge_m,
        max_cant_mm=165.0,
        max_cant_deficiency_mm=100.0,
    )
    assert cant_over["cant_ok"] is False


def test_landxml_12_and_ifc4x3_exports_and_verifier_tamper_detection():
    rail_res = generate_clothoid_alignment(
        CivilAlignmentRequest(
            alignment_name="Metro-Viaduct-01",
            mode="rail",
            jurisdiction="IN",
            pis_xy_m=[(0.0, 0.0), (400.0, 0.0), (850.0, 200.0)],
            curve_radii_m=600.0,
            spiral_lengths_m=80.0,
            design_speed_kmh=120.0,
            track_gauge_m=1.676,
        )
    )
    xml_str = export_landxml_12(rail_res)
    root = ET.fromstring(xml_str)
    ns = {"lx": "http://www.landxml.org/schema/LandXML-1.2"}
    assert root.attrib.get("version") == "1.2"
    align_el = root.find("lx:Alignments/lx:Alignment", ns)
    assert align_el is not None
    assert align_el.attrib["name"] == "Metro-Viaduct-01"
    coord_geom = align_el.find("lx:CoordGeom", ns)
    assert coord_geom is not None
    assert coord_geom.find("lx:Line", ns) is not None
    assert coord_geom.find("lx:Spiral", ns) is not None
    assert coord_geom.find("lx:Curve", ns) is not None
    assert align_el.find("lx:Profile/lx:ProfAlign", ns) is not None
    assert align_el.find("lx:Cant/lx:CantStation", ns) is not None

    ifc_str = export_ifc4x3_alignment(rail_res)
    assert "FILE_SCHEMA(('IFC4X3_ADD2'));" in ifc_str
    for entity_name in (
        "IFCALIGNMENT(",
        "IFCALIGNMENTHORIZONTAL(",
        "IFCALIGNMENTHORIZONTALSEGMENT(",
        "IFCALIGNMENTVERTICAL(",
        "IFCALIGNMENTVERTICALSEGMENT(",
        "IFCALIGNMENTCANT(",
        "IFCALIGNMENTCANTSEGMENT(",
    ):
        assert entity_name in ifc_str

    verifier = CivilGeotechIndependentVerifier()
    assert verifier.verify({}, {}, rail_res.verifier_inputs).passed is True
    tampered = {
        "alignment_clothoid": {
            **rail_res.verifier_inputs["alignment_clothoid"],
            "cant_m": rail_res.verifier_inputs["alignment_clothoid"]["cant_m"] * 1.15,
        }
    }
    assert verifier.verify({}, {}, tampered).passed is False


# ---------------------------------------------------------------------------
# 2. Corridor Earthwork Prismoidal Volume & Stormwater HGL/EGL Network
# ---------------------------------------------------------------------------


def test_corridor_prismoidal_volume_matches_analytical_trapezoid_within_01pct_and_mass_haul():
    # Straight flat-grade alignment from Sta 0..200m at Z=100m, ground linearly sloped 98m -> 102m
    # Sta 0..100: fill height h(s) = 2*(1 - s/100) -> 2m to 0m; Sta 100..200: cut depth d(s) = 2*((s-100)/100) -> 0m to 2m
    req = CivilAlignmentRequest(
        alignment_name="Earthwork-Prism-Test",
        mode="highway",
        pis_xy_m=[(0.0, 0.0), (200.0, 0.0)],
        design_speed_kmh=80.0,
        station_interval_m=25.0,
        pvis=[
            PVISpec(station_m=0.0, elevation_m=100.0, curve_length_m=0.0),
            PVISpec(station_m=200.0, elevation_m=100.0, curve_length_m=0.0),
        ],
    )
    tpl = CorridorTemplateSpec(
        mode="road",
        carriageway_width_m=7.5,
        median_width_m=0.0,
        shoulder_width_m=1.5,
        curb_width_m=0.25,
        footpath_width_m=1.5,
        cut_slope_h_to_v=1.5,
        fill_slope_h_to_v=2.0,
        compaction_factor=1.0,
    )
    # W_form = 7.5 + 2*(1.5 + 0.25 + 1.5) = 14.0 m
    w_form = 14.0
    ground_prof = [(0.0, 98.0), (100.0, 100.0), (200.0, 102.5)]

    res = run_corridor_sweep_and_mass_haul(
        req,
        template=tpl,
        ground_station_profile=ground_prof,
        station_step_m=25.0,
    )

    # Exact integral over [0, 100] with h(s) = 2*(1 - s/100):
    # int_0^100 W*2*(1-s/100) ds = 100*W; int_0^100 s_f*4*(1-s/100)^2 ds = (4/3)*100*s_f
    # Exact integral over [100, 200] with d(s) = 2.5*((s-100)/100):
    # int_100^200 W*2.5*u du = 125*W; int_100^200 s_c*6.25*u^2 du = (6.25/3)*100*s_c
    fill_exact = w_form * 100.0 + tpl.fill_slope_h_to_v * (400.0 / 3.0)
    cut_exact = w_form * 125.0 + tpl.cut_slope_h_to_v * (625.0 / 3.0)

    fill_err = abs(res.total_fill_prismoidal_m3 - fill_exact) / fill_exact
    cut_err = abs(res.total_cut_prismoidal_m3 - cut_exact) / cut_exact
    assert fill_err <= 0.001, f"Fill prismoidal {res.total_fill_prismoidal_m3} vs exact {fill_exact}"
    assert cut_err <= 0.001, f"Cut prismoidal {res.total_cut_prismoidal_m3} vs exact {cut_exact}"

    # Mass haul series & balance station near end where cumulative cut catches up to fill
    assert len(res.mass_haul_series) == res.station_count
    assert res.mass_haul_series[0] == (0.0, 0.0)
    assert any(v < 0.0 for _, v in res.mass_haul_series)
    assert len(res.balance_stations_m) >= 1
    assert any(v["view_id"] == "civil-earthwork-mass-haul" for v in res.views_2d)
    assert len(res.audit_entries) >= 1

    verifier = CivilGeotechIndependentVerifier()
    assert verifier.verify({}, {}, res.verifier_inputs).passed is True


def test_stormwater_rational_scs_cn_and_monotonic_hgl_le_egl():
    q_rat = compute_rational_runoff_m3_s(0.70, 90.0, 2.0)
    assert math.isclose(q_rat, (0.70 * 90.0 * 2.0) / 360.0, rel_tol=1e-9)

    q_mm, vol_m3 = compute_scs_cn_runoff(rainfall_mm=120.0, curve_number=80.0, area_ha=3.0)
    s_mm = 25400.0 / 80.0 - 254.0
    ia_mm = 0.2 * s_mm
    q_expected_mm = ((120.0 - ia_mm) ** 2) / (120.0 - ia_mm + s_mm)
    assert math.isclose(q_mm, q_expected_mm, rel_tol=1e-9)
    assert math.isclose(vol_m3, q_expected_mm * 3.0 * 10.0, rel_tol=1e-9)

    req = StormwaterNetworkRequest(
        jurisdiction="IN",
        design_storm_rainfall_mm=110.0,
        storm_duration_min=60.0,
        override_intensity_mm_hr=85.0,
        nodes=[
            ManholeNodeSpec(node_id="MH-1", ground_elev_m=105.0, invert_elev_m=102.5, subcatchment_area_ha=1.2, runoff_c=0.72, scs_cn=84.0),
            ManholeNodeSpec(node_id="MH-2", ground_elev_m=104.2, invert_elev_m=101.6, subcatchment_area_ha=1.5, runoff_c=0.68, scs_cn=82.0),
            ManholeNodeSpec(node_id="MH-3", ground_elev_m=103.5, invert_elev_m=100.8, subcatchment_area_ha=1.0, runoff_c=0.75, scs_cn=85.0),
            ManholeNodeSpec(node_id="OF-1", ground_elev_m=102.5, invert_elev_m=99.8, subcatchment_area_ha=0.0, is_outfall=True),
        ],
        pipes=[
            StormPipeLinkSpec(pipe_id="P-12", from_node="MH-1", to_node="MH-2", length_m=80.0),
            StormPipeLinkSpec(pipe_id="P-23", from_node="MH-2", to_node="MH-3", length_m=75.0),
            StormPipeLinkSpec(pipe_id="P-3O", from_node="MH-3", to_node="OF-1", length_m=60.0),
        ],
    )
    res = solve_stormwater_network(req)
    assert res.hgl_le_egl_ok is True
    assert res.outfall_q_peak_m3_s > 0.0
    assert res.total_scs_runoff_m3 > 0.0
    assert res.detention_required_m3 > 0.0

    node_by_id = {n.node_id: n for n in res.nodes}
    for n in res.nodes:
        assert n.hgl_m <= n.egl_m + 1e-6

    # Monotonic downstream HGL along flow direction
    for p in res.pipes:
        assert node_by_id[p.from_node].hgl_m >= node_by_id[p.to_node].hgl_m - 1e-9

    verifier = CivilGeotechIndependentVerifier()
    assert verifier.verify({}, {}, res.verifier_inputs).passed is True

    # Cycle rejection
    with pytest.raises(ValueError, match="cycle"):
        solve_stormwater_network(
            StormwaterNetworkRequest(
                nodes=[
                    ManholeNodeSpec(node_id="A", ground_elev_m=100.0, invert_elev_m=98.0),
                    ManholeNodeSpec(node_id="B", ground_elev_m=100.0, invert_elev_m=97.5),
                ],
                pipes=[
                    StormPipeLinkSpec(pipe_id="P1", from_node="A", to_node="B", length_m=20.0),
                    StormPipeLinkSpec(pipe_id="P2", from_node="B", to_node="A", length_m=20.0),
                ],
            )
        )


# ---------------------------------------------------------------------------
# 3. Bridge Moving-Load Envelopes, PT Girder & Rail Turnout Geometry
# ---------------------------------------------------------------------------


def test_moving_load_simply_supported_analytical_pl4_and_wl2_8():
    L = 24.0
    P = 120.0
    res_pt = solve_moving_load_envelopes(
        MovingLoadRequest(
            spans_m=[L],
            vehicle_code="CUSTOM",
            custom_axles_kn=[P],
            custom_axle_offsets_m=[0.0],
            custom_udl_kn_m=0.0,
            custom_impact_factor=1.0,
            eval_step_m=1.0,
            vehicle_step_m=0.5,
        )
    )
    assert math.isclose(res_pt.peak_m_max_knm, (P * L) / 4.0, rel_tol=1e-4)
    assert math.isclose(res_pt.max_reaction_kn, P, rel_tol=1e-3)

    w = 25.0
    res_udl = solve_moving_load_envelopes(
        MovingLoadRequest(
            spans_m=[L],
            vehicle_code="CUSTOM",
            custom_axles_kn=[],
            custom_axle_offsets_m=[],
            custom_udl_kn_m=w,
            custom_impact_factor=1.0,
            eval_step_m=1.0,
        )
    )
    assert math.isclose(res_udl.peak_m_max_knm, (w * L * L) / 8.0, rel_tol=1e-4)
    assert math.isclose(res_udl.max_reaction_kn, 0.5 * w * L, rel_tol=1e-4)


@pytest.mark.parametrize("vehicle_code", ["IRC_CLASS_A", "IRC_70R", "AASHTO_HL93", "EUROCODE_LM1"])
def test_moving_load_multispan_envelopes_across_codes(vehicle_code: str):
    res = solve_moving_load_envelopes(
        MovingLoadRequest(
            spans_m=[28.0, 36.0, 28.0],
            vehicle_code=vehicle_code,  # type: ignore[arg-type]
            eval_step_m=2.0,
            vehicle_step_m=1.0,
        )
    )
    assert res.total_length_m == 92.0
    assert res.peak_m_max_knm > 0.0
    assert res.peak_m_min_knm < 0.0  # continuous interior pier hogging
    assert res.peak_v_max_kn > 0.0
    assert res.peak_v_min_kn < 0.0
    assert len(res.support_reactions_max_kn) == 4
    assert len(res.audit_entries) == 1
    assert len(res.views_2d) == 1
    assert len(res.schedules) == 1


def test_post_tensioned_girder_losses_uls_sls_and_bearings():
    res = design_post_tensioned_girder(
        PostTensionedGirderRequest(
            jurisdiction="IN",
            girder_type="box_girder",
            span_m=35.0,
            dead_moment_knm=10500.0,
            live_moment_knm=5500.0,
            max_reaction_kn=4200.0,
        )
    )
    assert res.jacking_stress_mpa > res.effective_prestress_mpa > 0.0
    loss_sum = (
        res.loss_friction_mpa
        + res.loss_anchorage_set_mpa
        + res.loss_elastic_shortening_mpa
        + res.loss_creep_mpa
        + res.loss_shrinkage_mpa
        + res.loss_relaxation_mpa
    )
    assert math.isclose(res.total_loss_mpa, loss_sum, rel_tol=1e-9)
    assert 5.0 <= res.total_loss_pct <= 40.0
    assert res.sls_ok is True
    assert res.uls_ok is True
    assert res.uls_moment_capacity_knm > res.uls_moment_demand_knm
    assert "Pot Bearing" in res.bearing_recommendation["bearing_type"]
    assert res.expansion_joint_sizing["adequate"] is True
    assert len(res.audit_entries) == 1


def test_rail_turnout_geometry_across_designations():
    results = [
        evaluate_rail_turnout_and_track(
            RailTurnoutBallastRequest(
                turnout_designation=desig,
                track_gauge_mm=1676.0,
                train_speed_kmh=100.0,
            )
        )
        for desig in ("1:8.5", "1:12", "1:16")
    ]
    # Crossing angle decreases and lead radius / lead length / speed limit increase with N
    assert results[0].crossing_angle_deg > results[1].crossing_angle_deg > results[2].crossing_angle_deg
    assert results[0].lead_radius_m < results[1].lead_radius_m < results[2].lead_radius_m
    assert results[0].actual_lead_m < results[1].actual_lead_m < results[2].actual_lead_m
    assert results[0].turnout_speed_limit_kmh < results[1].turnout_speed_limit_kmh < results[2].turnout_speed_limit_kmh
    for res in results:
        assert math.isclose(res.theoretical_lead_m, 1.676 * res.crossing_number_n, rel_tol=1e-9)
        assert res.clearance_gauge_ok is True
        assert res.ballast_ok is True
        assert res.subgrade_ok is True
        assert len(res.audit_entries) == 1


# ---------------------------------------------------------------------------
# 4. Geotech 2D FEM, Slope Stability, Darcy Seepage, Liquefaction & Verifier
# ---------------------------------------------------------------------------


def test_geotech_2d_fem_elastic_settlement_matches_1d_constrained_compression_within_2pct():
    strata = [
        SoilStratum(name="Clay", thickness_m=4.0, es_kpa=20_000.0, cohesion_kpa=25.0, phi_deg=22.0),
        FemSoilLayerInput(name="Dense Sand", thickness_m=6.0, es_kpa=50_000.0, nu=0.25, cohesion_kpa=5.0, phi_deg=35.0),
    ]
    bench = run_constrained_compression_fem(width_m=4.0, surcharge_kpa=150.0, strata=strata, nx=4, ny=10)
    assert bench["rel_error_pct"] <= 2.0
    assert bench["total_height_m"] == 10.0
    assert bench["fem_settlement_m"] > 0.0


def test_slope_stability_ssr_agrees_with_bishop_within_10pct_and_verifies():
    res = solve_slope_stability_ssr_and_bishop(
        SlopeStabilityRequest(
            slope_height_m=8.0,
            slope_angle_deg=35.0,
            foundation_depth_m=6.0,
            cohesion_kpa=22.0,
            phi_deg=28.0,
            gamma_kn_m3=19.0,
            required_fos=1.30,
        )
    )
    assert res.fos_ssr > 1.0
    assert res.fos_bishop > 1.0
    assert res.ssr_bishop_rel_diff_pct <= 10.0
    assert res.slope_safe is True
    assert any(v["kind"] == "geotech_mesh" for v in res.views_2d)
    assert len(res.audit_entries) == 1

    verifier = CivilGeotechIndependentVerifier()
    v_res = verifier.verify({}, {}, res.verifier_inputs)
    assert v_res.passed is True


def test_braced_excavation_darcy_seepage_and_liquefaction_and_verifier():
    # 1. Braced excavation (Mohr-Coulomb + wall + struts)
    exc = solve_braced_excavation_fem(
        BracedExcavationRequest(
            domain_width_m=24.0,
            domain_depth_m=16.0,
            excavation_half_width_m=6.0,
            excavation_depth_m=6.0,
            wall_embedment_m=6.0,
            strut_depths_m=[1.5, 4.0],
            surcharge_kpa=20.0,
            nx=12,
            ny=8,
        )
    )
    assert exc.k0_equilibrium_residual_kn <= 1e-4
    assert exc.excavation_equilibrium_residual_kn < 1e-2
    assert exc.max_wall_deflection_mm > 0.0
    assert exc.max_wall_moment_knm_m > 0.0
    assert len(exc.strut_forces_kn_m) == 2
    assert all(f > 0.0 for f in exc.strut_forces_kn_m)
    assert len(exc.audit_entries) == 1

    # 2. 2D Darcy seepage + exit gradient + piping check + IndependentVerifier
    seep = solve_2d_darcy_seepage(
        SeepageRequest(
            domain_width_m=24.0,
            domain_depth_m=12.0,
            cutoff_wall_x_m=12.0,
            cutoff_wall_depth_m=6.0,
            head_upstream_m=15.0,
            head_downstream_m=11.0,
            k_perm_m_s=1e-4,
            nx=24,
            ny=12,
        )
    )
    assert seep.seepage_flux_residual < 1e-6
    assert seep.total_discharge_m3_s_per_m > 0.0
    assert seep.max_exit_gradient > 0.0
    assert math.isclose(seep.critical_gradient, (20.0 - GAMMA_WATER_KN_M3) / GAMMA_WATER_KN_M3, rel_tol=1e-9)
    assert math.isclose(seep.piping_fos, seep.critical_gradient / seep.max_exit_gradient, rel_tol=1e-6)
    assert seep.head_min_m >= 11.0 - 1e-6
    assert seep.head_max_m <= 15.0 + 1e-6
    assert len(seep.audit_entries) == 1

    verifier = CivilGeotechIndependentVerifier()
    assert verifier.verify({}, {}, seep.verifier_inputs).passed is True

    # 3. Seed-Idriss CSR/CRR liquefaction assessment
    liq = assess_liquefaction_seed_idriss(
        LiquefactionRequest(
            earthquake_mw=7.5,
            pga_g=0.22,
            water_table_depth_m=2.0,
            sample_depths_m=[1.5, 4.0, 8.0],
        )
    )
    assert math.isclose(liq.msf, (10.0**2.24) / (7.5**2.56), rel_tol=1e-9)
    assert len(liq.layer_checks) == 3
    assert liq.layer_checks[0]["fos_liquefaction"] == 9.99  # above water table
    assert 0.0 < liq.layer_checks[1]["csr"] < 1.0
    assert len(liq.audit_entries) == 1


def test_m5_schemas_reject_extra_fields_and_nan():
    with pytest.raises(ValidationError):
        CivilAlignmentRequest(unknown_param=123)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        MovingLoadRequest(ei_kn_m2=float("nan"))
    with pytest.raises(ValidationError):
        SlopeStabilityRequest(cohesion_kpa=float("inf"))
    with pytest.raises(ValidationError):
        StormwaterNetworkRequest(extra_field=True)  # type: ignore[call-arg]


def test_vectorized_mohr_coulomb_batch_matches_scalar_exactness():
    import numpy as np
    from app.services.design.geotech_fem_plaxis import (
        _mohr_coulomb_return,
        _mohr_coulomb_return_batch,
    )

    samples = np.array(
        [
            [-120.0, -40.0, 15.0, -48.0],   # elastic
            [-400.0, -10.0, 60.0, -100.0],  # shear failure
            [45.0, -50.0, 20.0, -15.0],     # tensile cutoff + shear
            [-220.0, -220.0, 0.0, -220.0],  # isotropic compression
        ],
        dtype=np.float64,
    )
    batch_ret, batch_yield = _mohr_coulomb_return_batch(samples, 25000.0, 0.30, 15.0, 30.0, 0.0)
    for idx in range(len(samples)):
        sc_ret, sc_yield, _ = _mohr_coulomb_return(samples[idx], 25000.0, 0.30, 15.0, 30.0, 0.0)
        assert bool(batch_yield[idx]) == bool(sc_yield)
        assert np.allclose(batch_ret[idx], sc_ret, atol=1e-9, rtol=1e-9)
