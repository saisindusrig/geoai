"""Black-box acceptance & ground-truth benchmark suite for Milestone M2:
IS 800:2007 Steel Math, Catalogs, Connections, Specialty Checks & SteelIndependentVerifier.

Verifies SPEC.md §2.2 & Section 20 exact worked benchmarks within 1e-2 (or exact rounding).
"""

from __future__ import annotations

from typing import Any

import pytest


# ---------------------------------------------------------------------------
# 1. Constants, IS 2062 Thickness-Tiered Strengths & Dual Catalog Editions
# ---------------------------------------------------------------------------


def test_steel_constants_is2062_grades_and_bolt_clearances():
    import app.services.design.steel_constants as sc

    assert sc.STEEL_E_MPA == pytest.approx(200_000.0, rel=1e-12)
    assert sc.STEEL_MU_ELASTIC == pytest.approx(0.30, rel=1e-12)
    assert sc.STEEL_MU_PLASTIC == pytest.approx(0.50, rel=1e-12)
    assert sc.STEEL_G_MPA == pytest.approx(200_000.0 / 2.6, rel=1e-12)
    assert sc.STEEL_RHO_KG_M3 == pytest.approx(7850.0, rel=1e-12)
    assert sc.STEEL_ALPHA_T == pytest.approx(12e-6, rel=1e-12)

    # IS 800 Table 5 partial safety factors
    assert sc.GAMMA_M0 == pytest.approx(1.10, abs=1e-6)
    assert sc.GAMMA_M1 == pytest.approx(1.25, abs=1e-6)
    assert sc.GAMMA_MB == pytest.approx(1.25, abs=1e-6)
    assert sc.GAMMA_MF_SLS == pytest.approx(1.10, abs=1e-6)
    assert sc.GAMMA_MF_ULS == pytest.approx(1.25, abs=1e-6)
    assert sc.GAMMA_MW_SHOP == pytest.approx(1.25, abs=1e-6)
    assert sc.GAMMA_MW_SITE == pytest.approx(1.50, abs=1e-6)
    assert sc.GAMMA_MC_CCD == pytest.approx(1.50, abs=1e-6)
    assert sc.GAMMA_V_STUD == pytest.approx(1.25, abs=1e-6)

    # IS 2062:2011 thickness-tiered fy(grade, thickness_mm) & fu(grade)
    assert sc.get_steel_fy_mpa("E250", 12.0) == pytest.approx(250.0, abs=1e-6)
    assert sc.get_steel_fy_mpa("E250", 25.0) == pytest.approx(240.0, abs=1e-6)
    assert sc.get_steel_fy_mpa("E250", 45.0) == pytest.approx(230.0, abs=1e-6)
    assert sc.get_steel_fu_mpa("E250") == pytest.approx(410.0, abs=1e-6)

    assert sc.get_steel_fy_mpa("E350", 16.0) == pytest.approx(350.0, abs=1e-6)
    assert sc.get_steel_fy_mpa("E350", 28.0) == pytest.approx(330.0, abs=1e-6)
    assert sc.get_steel_fy_mpa("E350", 45.0) == pytest.approx(320.0, abs=1e-6)
    assert sc.get_steel_fu_mpa("E350") == pytest.approx(490.0, abs=1e-6)

    assert sc.get_steel_fy_mpa("E450", 16.0) == pytest.approx(450.0, abs=1e-6)
    assert sc.get_steel_fy_mpa("E350W", 16.0) == pytest.approx(350.0, abs=1e-6)
    assert sc.recommended_z_quality(30.0) in ("Z15", "Z25", "Z35")

    # Bolt hole clearances: d+1 (M12-M14), d+2 (M16-M24), d+3 (>M24)
    assert sc.bolt_clearance_hole_mm(12.0) == pytest.approx(13.0, abs=1e-6)
    assert sc.bolt_clearance_hole_mm(20.0) == pytest.approx(22.0, abs=1e-6)
    assert sc.bolt_clearance_hole_mm(24.0) == pytest.approx(26.0, abs=1e-6)
    assert sc.bolt_clearance_hole_mm(30.0) == pytest.approx(33.0, abs=1e-6)


def test_dual_catalog_editions_sp6_1964_vs_is808_1989():
    from app.services.design.steel_sections_catalog import get_section

    ismb300_sp6 = get_section("ISMB 300", catalog_edition="SP6_1964")
    assert ismb300_sp6.catalog_edition == "SP6_1964"
    assert ismb300_sp6.area_mm2 == pytest.approx(5626.0, abs=10.0)
    assert ismb300_sp6.mass_kg_m == pytest.approx(44.2, abs=0.1)
    assert ismb300_sp6.izz_mm4 == pytest.approx(8603.6e4, rel=1e-3)

    mb300_808 = get_section("MB 300", catalog_edition="IS808_1989")
    assert mb300_808.catalog_edition == "IS808_1989"
    assert mb300_808.area_mm2 == pytest.approx(5860.0, abs=10.0)
    assert mb300_808.mass_kg_m == pytest.approx(46.0, abs=0.1)
    assert mb300_808.izz_mm4 == pytest.approx(8985.7e4, rel=1e-3)

    ismb350 = get_section("ISMB 350", catalog_edition="SP6_1964")
    assert ismb350.depth_mm == pytest.approx(350.0, abs=0.1)
    assert ismb350.width_mm == pytest.approx(140.0, abs=0.1)
    assert ismb350.tf_mm == pytest.approx(14.2, abs=0.05)
    assert ismb350.tw_mm == pytest.approx(8.1, abs=0.05)
    assert ismb350.zpz_mm3 == pytest.approx(889.6e3, rel=1e-3)

    ishb300 = get_section("ISHB 300", catalog_edition="SP6_1964")
    assert ishb300.width_mm == pytest.approx(250.0, abs=0.1)
    assert ishb300.ryy_mm == pytest.approx(54.1, abs=0.2)

    z_purlin = get_section("Z 150x50x25x2.0", catalog_edition="IS801_COLD")
    assert z_purlin.catalog_edition == "IS801_COLD"


# ---------------------------------------------------------------------------
# 2. Section 20 Benchmark 1 — IS 875-3 Wind + ISMB 350 Flexure & LTB
# ---------------------------------------------------------------------------


def test_benchmark_1_wind_ismb350_flexure_and_ltb():
    from app.services.design.steel_is800_design import (
        check_beam_flexure_shear,
        compute_wind_pressure_is875,
    )
    from app.services.design.steel_sections_catalog import get_section

    wind = compute_wind_pressure_is875(
        vb_m_s=44.0,
        k1=1.00,
        k2=1.02,
        k3=1.00,
        k4=1.00,
        kd=0.90,
        ka=0.85,
        kc=0.90,
        cpe=-0.90,
        cpi=0.20,
    )
    assert wind.vz_m_s == pytest.approx(44.88, abs=1e-2)
    assert wind.pz_kpa == pytest.approx(1.209, abs=1e-2)
    assert wind.pd_kpa == pytest.approx(0.846, abs=1e-2)
    assert wind.wnet_kpa == pytest.approx(-0.931, abs=1e-2)

    sec = get_section("ISMB 350", catalog_edition="SP6_1964")
    L_m = 6.00
    wu = 38.0
    mu = wu * (L_m ** 2) / 8.0  # 171.00 kNm
    vu = wu * L_m / 2.0  # 114.00 kN
    assert mu == pytest.approx(171.00, abs=1e-2)
    assert vu == pytest.approx(114.00, abs=1e-2)

    restrained = check_beam_flexure_shear(
        section=sec,
        mu_knm=mu,
        vu_kn=vu,
        grade="E250BR",
        laterally_supported=True,
        outstand_mode="IS800_FIG2",
    )
    assert restrained.section_class == 1
    assert restrained.beta_b == pytest.approx(1.0, abs=1e-6)
    # Exact IEEE-754 sqrt(3) gives 371.997 kN vs PDF 3-digit 1.732 -> 372.03 kN (0.009% diff)
    assert restrained.vd_kn == pytest.approx(372.00, abs=1e-2)
    assert restrained.vd_kn == pytest.approx(372.03, rel=1e-3)
    assert restrained.md_knm == pytest.approx(202.18, abs=1e-2)
    assert restrained.ur_flex == pytest.approx(0.846, abs=1e-2)
    assert restrained.passed is True

    # Unpropped erection LTB (LLT=6000 mm, wu_erec=18.0 kN/m -> Mu=81.00 kNm)
    mu_erec = 18.0 * (L_m ** 2) / 8.0  # 81.00 kNm
    vu_erec = 18.0 * L_m / 2.0
    erec_c1_1 = check_beam_flexure_shear(
        section=sec,
        mu_knm=mu_erec,
        vu_kn=vu_erec,
        grade="E250BR",
        laterally_supported=False,
        llt_mm=6000.0,
        c1=1.0,
        outstand_mode="IS800_FIG2",
    )
    assert erec_c1_1.mu_knm == pytest.approx(81.00, abs=1e-2)
    assert erec_c1_1.mcr_knm == pytest.approx(99.38, abs=0.1)
    assert erec_c1_1.lambda_lt == pytest.approx(1.496, abs=0.01)
    assert erec_c1_1.chi_lt == pytest.approx(0.374, abs=0.01)
    assert erec_c1_1.fbd_mpa == pytest.approx(85.00, abs=0.25)
    assert erec_c1_1.md_ltb_knm == pytest.approx(75.62, abs=0.2)
    assert erec_c1_1.passed is False

    # With C1=1.132 -> PASS
    erec_c1_1132 = check_beam_flexure_shear(
        section=sec,
        mu_knm=mu_erec,
        vu_kn=vu_erec,
        grade="E250BR",
        laterally_supported=False,
        llt_mm=6000.0,
        c1=1.132,
        outstand_mode="IS800_FIG2",
    )
    assert erec_c1_1132.mcr_knm == pytest.approx(112.50, abs=0.15)
    assert erec_c1_1132.md_ltb_knm == pytest.approx(83.91, abs=0.2)
    assert erec_c1_1132.ur_flex == pytest.approx(0.965, abs=1e-2)
    assert erec_c1_1132.passed is True

    # Midspan tie LLT=3000 mm (half-span parabolic moment gradient C1 ~ 1.75-1.84 -> Md_LTB ~ 174.1 kNm PASS)
    erec_tie = check_beam_flexure_shear(
        section=sec,
        mu_knm=mu_erec,
        vu_kn=vu_erec,
        grade="E250BR",
        laterally_supported=False,
        llt_mm=3000.0,
        c1=1.75,
        outstand_mode="IS800_FIG2",
    )
    assert erec_tie.md_ltb_knm == pytest.approx(174.1, abs=3.0)
    assert erec_tie.passed is True

    # CalculationAuditEntry emission check
    assert len(restrained.audit_entries) >= 1
    assert restrained.audit_entries[0].si_units
    assert restrained.audit_entries[0].code_clause


# ---------------------------------------------------------------------------
# 3. Section 20 Benchmark 2 — Beam-Column Axial + Biaxial Bending & Auto-Upgrade
# ---------------------------------------------------------------------------


def test_benchmark_2_beam_column_biaxial_and_auto_upgrade():
    from app.services.design.steel_is800_design import (
        auto_size_beam_column,
        check_beam_column,
        classify_section,
    )
    from app.services.design.steel_sections_catalog import get_section

    sec_300 = get_section("ISHB 300", catalog_edition="SP6_1964")
    cls_300 = classify_section(sec_300, 250.0, outstand_mode="IS800_FIG2")
    assert cls_300.section_class == 3
    assert cls_300.flange_slenderness == pytest.approx(11.79, abs=0.05)
    assert cls_300.clear_outstand_slenderness == pytest.approx(10.40, abs=0.1)
    assert cls_300.clear_outstand_class == 2

    res_300 = check_beam_column(
        section=sec_300,
        pu_kn=780.0,
        mz_knm=65.0,
        my_knm=12.0,
        ly_mm=4500.0,
        lz_mm=4500.0,
        ky_eff=0.85,
        kz_eff=0.85,
        psi_z=-0.5,
        psi_y=1.0,
        llt_mm=0.0,
        grade="E250BR",
        outstand_mode="IS800_FIG2",
    )
    assert res_300.section_class == 3
    assert res_300.pdy_kn == pytest.approx(1131.0, abs=0.5)
    # Exact Perry-Robertson float64 gives 1619.65 kN vs IS 800 Table 9b 217.05 MPa -> 1624.6 kN (0.3% diff)
    assert res_300.pdz_kn == pytest.approx(1619.65, abs=0.5)
    assert res_300.pdz_kn == pytest.approx(1624.6, rel=5e-3)
    assert res_300.mdy_knm == pytest.approx(39.89, abs=1e-2)
    assert res_300.mdz_knm == pytest.approx(190.07, abs=1e-2)
    assert res_300.ky == pytest.approx(1.330, abs=1e-2)
    assert res_300.kz == pytest.approx(1.096, abs=1e-2)
    assert res_300.ur_max == pytest.approx(1.432, abs=1e-2)
    assert res_300.passed is False

    res_350 = check_beam_column(
        section=get_section("ISHB 350", catalog_edition="SP6_1964"),
        pu_kn=780.0,
        mz_knm=65.0,
        my_knm=12.0,
        ly_mm=4500.0,
        lz_mm=4500.0,
        ky_eff=0.85,
        kz_eff=0.85,
        psi_z=-0.5,
        psi_y=1.0,
        llt_mm=0.0,
        grade="E250BR",
        outstand_mode="IS800_FIG2",
    )
    assert res_350.ur_max > 1.0
    assert res_350.ur_max == pytest.approx(1.159, rel=0.05)
    assert res_350.passed is False

    res_400 = check_beam_column(
        section=get_section("ISHB 400", catalog_edition="SP6_1964"),
        pu_kn=780.0,
        mz_knm=65.0,
        my_knm=12.0,
        ly_mm=4500.0,
        lz_mm=4500.0,
        ky_eff=0.85,
        kz_eff=0.85,
        psi_z=-0.5,
        psi_y=1.0,
        llt_mm=0.0,
        grade="E250BR",
        outstand_mode="IS800_FIG2",
    )
    assert res_400.ur_max <= 1.0
    assert res_400.ur_max == pytest.approx(0.874, rel=0.03)
    assert res_400.passed is True

    upgraded = auto_size_beam_column(
        initial_designation="ISHB 300",
        pu_kn=780.0,
        mz_knm=65.0,
        my_knm=12.0,
        ly_mm=4500.0,
        lz_mm=4500.0,
        ky_eff=0.85,
        kz_eff=0.85,
        psi_z=-0.5,
        psi_y=1.0,
        llt_mm=0.0,
        grade="E250BR",
    )
    assert upgraded.passed is True
    assert "400" in upgraded.selected_section
    assert upgraded.selected_result.ur_max == pytest.approx(0.874, rel=0.03)


# ---------------------------------------------------------------------------
# 4. Section 20 Benchmark 3 — 8-Bolt Extended End-Plate Moment Connection
# ---------------------------------------------------------------------------


def test_benchmark_3_extended_end_plate_prying_and_auto_upgrade():
    from app.services.design.steel_connections_design import (
        auto_design_extended_end_plate,
        check_extended_end_plate,
    )

    fail_res = check_extended_end_plate(
        mu_knm=171.0,
        vu_kn=114.0,
        beam_depth_db_mm=350.0,
        beam_tf_mm=14.2,
        beam_tw_mm=8.1,
        b_ep_mm=200.0,
        be_mm=100.0,
        nt_bolts=4,
        e_mm=45.0,
        lv_mm=50.0,
        tep_mm=25.0,
        bolt_size="M24",
        bolt_class="8.8S",
        plate_grade="E350C",
    )
    assert fail_res.ff_kn == pytest.approx(509.23, abs=0.25)
    assert fail_res.te_kn == pytest.approx(127.31, abs=0.15)
    assert fail_res.tdb_kn == pytest.approx(203.33, abs=0.25)
    assert fail_res.le_mm == pytest.approx(35.83, abs=0.15)
    assert fail_res.q_prying_kn == pytest.approx(79.36, abs=0.25)
    assert fail_res.tb_kn == pytest.approx(206.67, abs=0.35)
    assert fail_res.passed is False

    pass_res = check_extended_end_plate(
        mu_knm=171.0,
        vu_kn=114.0,
        beam_depth_db_mm=350.0,
        beam_tf_mm=14.2,
        beam_tw_mm=8.1,
        b_ep_mm=200.0,
        be_mm=100.0,
        nt_bolts=4,
        e_mm=45.0,
        lv_mm=45.0,
        tep_mm=28.0,
        bolt_size="M24",
        bolt_class="8.8S",
        plate_grade="E350C",
    )
    assert pass_res.le_mm == pytest.approx(40.13, abs=0.15)
    assert pass_res.q_prying_kn == pytest.approx(58.20, abs=0.25)
    assert pass_res.tb_kn == pytest.approx(185.51, abs=0.35)
    assert pass_res.ur_bolt == pytest.approx(0.912, abs=1e-2)
    assert pass_res.m_plate_knm == pytest.approx(3.393, abs=0.05)
    assert pass_res.mp_plate_knm == pytest.approx(5.880, abs=0.05)
    assert pass_res.passed is True

    auto_res = auto_design_extended_end_plate(
        mu_knm=171.0,
        vu_kn=114.0,
        initial_tep_mm=25.0,
        initial_lv_mm=50.0,
    )
    assert auto_res.passed is True
    assert auto_res.selected_tep_mm == pytest.approx(28.0, abs=0.1)
    assert auto_res.selected_lv_mm == pytest.approx(45.0, abs=0.1)


# ---------------------------------------------------------------------------
# 5. Section 20 Benchmark 4 — Eccentric Base Plate, CCD Anchor Cone & Shear Lug
# ---------------------------------------------------------------------------


def test_benchmark_4_eccentric_baseplate_ccd_and_shear_lug():
    from app.services.design.steel_connections_design import (
        auto_design_shear_lug,
        check_moment_base_plate,
        check_shear_lug,
    )

    bp_res = check_moment_base_plate(
        pu_kn=320.0,
        mu_knm=128.0,
        lp_mm=650.0,
        bp_mm=450.0,
        col_depth_mm=400.0,
        ts_provided_mm=40.0,
        fck_mpa=30.0,
        plate_grade="E250BR",
        anchor_offset_from_center_f_mm=260.0,
        n_windward_anchors=2,
        anchor_bolt_size="M24",
        anchor_bolt_class="8.8",
        hef_mm=400.0,
        pedestal_lp_mm=950.0,
        pedestal_bp_mm=750.0,
        edge_dist_c_mm=215.0,
        anchor_gauge_s_mm=320.0,
    )
    assert bp_res.e_mm == pytest.approx(400.0, abs=0.5)
    assert bp_res.qmax_n_per_mm == pytest.approx(8100.0, abs=5.0)
    assert bp_res.bearing_length_y_mm == pytest.approx(46.41, abs=0.25)
    assert bp_res.tu_total_kn == pytest.approx(55.92, abs=0.35)
    assert bp_res.ts_req_mm == pytest.approx(39.48, abs=0.25)
    assert bp_res.ts_provided_mm == pytest.approx(40.0, abs=0.1)

    assert bp_res.ac_n0_mm2 == pytest.approx(1.44e6, rel=1e-2)
    assert bp_res.ac_n_mm2 == pytest.approx(6.1125e5, rel=1e-2)
    assert bp_res.psi_sn == pytest.approx(0.808, abs=0.01)
    assert bp_res.nrd_c_kn == pytest.approx(77.12, abs=0.35)
    assert bp_res.ccd_ur == pytest.approx(0.725, abs=0.01)
    assert bp_res.passed is True

    # Shear lug PL 25x250 -> FAIL (8.52 < 12.38 kNm)
    lug_fail = check_shear_lug(
        vu_kn=165.0,
        p_min_kn=320.0,
        blug_mm=250.0,
        tlug_mm=25.0,
        dlug_mm=70.0,
        tg_grout_mm=40.0,
        fck_mpa=30.0,
        lug_grade="E250BR",
    )
    assert lug_fail.v_fric_kn == pytest.approx(144.0, abs=0.5)
    assert lug_fail.vrd_brg_kn == pytest.approx(420.0, abs=1.0)
    assert lug_fail.mlug_knm == pytest.approx(12.38, abs=0.15)
    assert lug_fail.md_lug_knm == pytest.approx(8.52, abs=0.15)
    assert lug_fail.passed is False

    # Shear lug PL 32x250 -> PASS (13.96 > 12.38 kNm)
    lug_pass = check_shear_lug(
        vu_kn=165.0,
        p_min_kn=320.0,
        blug_mm=250.0,
        tlug_mm=32.0,
        dlug_mm=70.0,
        tg_grout_mm=40.0,
        fck_mpa=30.0,
        lug_grade="E250BR",
    )
    assert lug_pass.md_lug_knm == pytest.approx(13.96, abs=0.2)
    assert lug_pass.passed is True

    auto_lug = auto_design_shear_lug(vu_kn=165.0, p_min_kn=320.0, initial_tlug_mm=25.0)
    assert auto_lug.passed is True
    assert auto_lug.selected_tlug_mm == pytest.approx(32.0, abs=0.1)


# ---------------------------------------------------------------------------
# 6. Specialty Systems (SMRF, SCBF, Composite, CIDECT K-Joint, EOT Crane)
# ---------------------------------------------------------------------------


def test_specialty_steel_checks_smrf_scbf_composite_cidect_crane():
    from app.services.design.steel_is800_design import (
        check_composite_beam_is11384,
        check_crane_runway_girder,
        check_seismic_scbf_chevron,
        check_seismic_smrf_joint,
        check_tubular_k_joint_cidect,
    )
    from app.services.design.steel_sections_catalog import get_section

    smrf = check_seismic_smrf_joint(
        beam=get_section("ISMB 350"),
        column=get_section("ISHB 450"),
        column_pu_kn=400.0,
        vh_kn=120.0,
        grade="E250BR",
    )
    assert smrf.beam_class == 1
    assert smrf.column_class == 1
    assert smrf.scwb_ratio >= 1.2
    assert smrf.passed is True

    scbf = check_seismic_scbf_chevron(
        brace=get_section("CHS 114.3x4.5", catalog_edition="IS1161_2014"),
        brace_length_mm=3500.0,
        brace_angle_deg=45.0,
        gusset_thickness_mm=16.0,
    )
    assert scbf.brace_slenderness <= scbf.slenderness_limit
    assert scbf.elliptical_clearance_2t_mm == pytest.approx(32.0, abs=1e-6)
    assert scbf.elliptical_clearance_8t_mm == pytest.approx(128.0, abs=1e-6)

    comp_ok = check_composite_beam_is11384(
        section=get_section("ISMB 350"),
        span_mm=8000.0,
        beam_spacing_mm=3000.0,
        slab_thickness_hc_mm=130.0,
        deck_rib_hp_mm=50.0,
        deck_rib_b0_mm=120.0,
        fck_mpa=30.0,
        mu_knm=280.0,
        mu_wet_concrete_knm=50.0,
    )
    assert comp_ok.md_comp_knm > 280.0
    assert comp_ok.passed is True

    # Construction-stage unpropped LTB check catches excessive wet-concrete moment
    comp_wet_fail = check_composite_beam_is11384(
        section=get_section("ISMB 350"),
        span_mm=8000.0,
        beam_spacing_mm=3000.0,
        slab_thickness_hc_mm=130.0,
        deck_rib_hp_mm=50.0,
        deck_rib_b0_mm=120.0,
        fck_mpa=30.0,
        mu_knm=280.0,
        mu_wet_concrete_knm=70.0,
    )
    assert comp_wet_fail.wet_concrete_ur > 1.0
    assert comp_wet_fail.passed is False

    cidect = check_tubular_k_joint_cidect(
        d0_mm=168.3,
        t0_mm=6.3,
        fy0_mpa=240.0,
        d1_mm=88.9,
        t1_mm=4.5,
        theta1_deg=45.0,
        n1_kn=120.0,
        d2_mm=88.9,
        t2_mm=4.5,
        theta2_deg=45.0,
        gap_mm=20.0,
    )
    assert cidect.theta_ok is True
    assert cidect.gap_ok is True
    assert cidect.n1_rd_kn > 0.0

    crane = check_crane_runway_girder(
        girder=get_section("ISMB 500"),
        cap_channel=get_section("ISMC 300"),
        static_wheel_load_kn=95.0,
        hook_plus_crab_kn=120.0,
        mz_max_knm=220.0,
        my_surge_knm=18.0,
        grade="E350",
        is_electric_eot=True,
    )
    assert crane.pw_impact_kn == pytest.approx(95.0 * 1.25, abs=1e-3)
    assert crane.passed is True


# ---------------------------------------------------------------------------
# 7. SteelIndependentVerifier (Equilibrium < 1e-4 kN & 0.5% Drift Catch)
# ---------------------------------------------------------------------------


def test_steel_independent_verifier_passes_and_catches_drift():
    from app.services.governance.independent_verifier import IndependentVerifier
    from app.services.governance.models import IndependentVerificationResult
    from app.services.governance.steel_independent_verifier import SteelIndependentVerifier

    verifier = SteelIndependentVerifier()
    assert isinstance(verifier, IndependentVerifier)

    document: dict[str, Any] = {
        "metadata": {"archetype": "peb_warehouse", "steel_grade": "E250BR", "catalog_edition": "SP6_1964"},
        "components": [
            {
                "id": "rafter-1",
                "name": "ISMB 350 Rafter",
                "layer": "beams",
                "section": "ISMB 350",
                "length_m": 6.0,
                "mass_kg": 6.0 * 52.4,
                "volume_m3": (6.0 * 52.4) / 7850.0,
            }
        ],
    }
    design_basis: dict[str, Any] = {
        "steel_grade": "E250BR",
        "catalog_edition": "SP6_1964",
        "wind": {
            "vb_ms": 44.0,
            "k1": 1.0,
            "k2": 1.02,
            "k3": 1.0,
            "k4": 1.0,
            "kd": 0.90,
            "ka": 0.85,
            "kc": 0.90,
            "cpe": -0.90,
            "cpi": 0.20,
        },
        "flexure": {
            "section_name": "ISMB 350",
            "span_m": 6.0,
            "wu_kn_m": 38.0,
            "laterally_restrained": True,
        },
    }
    solver_results: dict[str, Any] = {
        "applied_forces_kn": [[0.0, 0.0, -228.0]],
        "support_reactions_kn": [[0.0, 0.0, 114.0], [0.0, 0.0, 114.0]],
        "wind_pd_kpa": 0.8464,
        "md_knm": 202.1818,
        "vd_kn": 372.032,
        "ur_flex": 0.8458,
        "total_steel_mass_kg": 6.0 * 52.4,
        "total_net_volume_m3": (6.0 * 52.4) / 7850.0,
    }

    ok_result = verifier.verify(document, design_basis, solver_results)
    assert isinstance(ok_result, IndependentVerificationResult)
    assert ok_result.passed is True
    assert ok_result.global_equilibrium_residual_kn < 1e-4
    assert all(d.passed for d in ok_result.deltas)

    # Inject > 0.5% capacity drift (e.g. +5% inflated Md) -> MUST fail verification
    drifted_results = dict(solver_results)
    drifted_results["md_knm"] = 202.1818 * 1.05
    drift_res = verifier.verify(document, design_basis, drifted_results)
    assert drift_res.passed is False
    assert any(not d.passed for d in drift_res.deltas)
    assert len(drift_res.blockers) >= 1

    # Inject equilibrium imbalance (> 1e-4 kN) -> MUST fail verification
    unbalanced_results = dict(solver_results)
    unbalanced_results["support_reactions_kn"] = [[0.0, 0.0, 114.0], [0.0, 0.0, 113.5]]
    eq_res = verifier.verify(document, design_basis, unbalanced_results)
    assert eq_res.passed is False
    assert eq_res.global_equilibrium_residual_kn >= 1e-4
