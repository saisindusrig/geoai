"""Black-box acceptance & analytical benchmark tests for Milestone M3: Structural Studio Engines.

Validates contracts specified in SPEC.md §7.3 across:
1. structural_shell_fea.py: Mindlin-Reissner plate vs Roark analytical benchmark (<=3%),
   equilibrium (<1e-4 kN), Winkler no-tension uplift, Wood-Armer, punching shear, contour mesh.
2. structural_dynamics.py: Euler-Bernoulli cantilever f1 benchmark (<=2%), >=90% modal mass
   participation, IS1893/ASCE7/EC8 CQC & SRSS spectra, drift & irregularity checks.
3. rcc_design_engine.py: 3D column P-M-M Whitney anchor benchmarks (<=1%), beam/wall/joint
   checks, and RccStructuralIndependentVerifier verification.
4. structural_multi_code_steel.py: AISC 360-22 & Eurocode 3 closed-form benchmarks (<=0.5%)
   and Tekla gusset/splice/knee SVG + ezdxf AC1015 DXF exports.
5. solver_worker_bridge.py: Deterministic scipy_inprocess fallback & strict schema guards.
"""

from __future__ import annotations

import io
import math
import xml.etree.ElementTree as ET
from typing import Any

import ezdxf
import pytest
from pydantic import ValidationError

from app.services.design.rcc_design_engine import (
    RccBeamInput,
    RccColumnInput,
    RccJointInput,
    RccShearWallInput,
    check_beam_column_joint,
    design_rcc_beam,
    design_rcc_column,
    design_rcc_shear_wall,
)
from app.services.design.solver_worker_bridge import (
    SolverBridgeRequest,
    SolverWorkerConfig,
    run_solver_task,
)
from app.services.design.structural_dynamics import (
    SpectrumParameters,
    StoreySpec,
    build_cantilever_beam_matrices,
    run_response_spectrum_analysis,
    solve_modal_analysis,
)
from app.services.design.structural_multi_code_steel import (
    BoltedSpliceInput,
    BracingGussetInput,
    HaunchedKneeInput,
    SteelMemberCheckInput,
    SteelSectionGeometry,
    check_steel_member_multi_code,
    detail_bolted_splice,
    detail_bracing_gusset,
    detail_haunched_knee,
)
from app.services.design.structural_shell_fea import (
    NodalLoadSpec,
    PunchingColumnSpec,
    ShellFeaInput,
    build_rectangular_plate_mesh,
    solve_shell_plate_fea,
)
from app.services.governance import AuditTrailBuilder, RccStructuralIndependentVerifier


# ---------------------------------------------------------------------------
# 1. Mindlin-Reissner Shell/Plate & Winkler Mat FEA
# ---------------------------------------------------------------------------


def test_shell_fea_simply_supported_plate_matches_roark_within_3pct():
    a = 6.0
    t = 0.12
    e_kpa = 30_000_000.0
    nu = 0.30
    q_kpa = -10.0  # downward pressure

    nodes, elements, restraints = build_rectangular_plate_mesh(
        length_x_m=a,
        width_y_m=a,
        nx=12,
        ny=12,
        thickness_m=t,
        pressure_z_kpa=q_kpa,
        boundary_condition="simply_supported",
    )
    builder = AuditTrailBuilder(solver_version="m3-test")
    res = solve_shell_plate_fea(
        ShellFeaInput(
            nodes=nodes,
            elements=elements,
            restraints=restraints,
            e_kpa=e_kpa,
            nu=nu,
            contour_field="uz_mm",
        ),
        audit_builder=builder,
    )

    # Roark / Navier thin-plate benchmark for square simply supported plate (nu=0.3 -> alpha=0.004062)
    d_rigidity = (e_kpa * (t**3)) / (12.0 * (1.0 - nu * nu))
    w_roark_mm = (0.004062 * abs(q_kpa) * (a**4) / d_rigidity) * 1000.0
    w_fea_mm = abs(res.center_deflection_mm)
    rel_err = abs(w_fea_mm - w_roark_mm) / w_roark_mm

    assert res.solver_backend == "scipy_inprocess"
    assert rel_err <= 0.03, f"Plate deflection {w_fea_mm:.4f} mm vs Roark {w_roark_mm:.4f} mm ({rel_err:.2%})"
    assert res.global_equilibrium_residual_kn < 1e-4
    assert res.cracked_deflection_mm >= w_fea_mm
    assert len(res.contour_mesh.vertices) == len(nodes)
    assert len(res.contour_mesh.triangles) == 2 * len(elements)
    assert len(res.contour_mesh.scalar_field) == len(nodes)
    assert len(res.audit_entries) >= 1
    assert len(builder.entries()) >= 1


def test_shell_fea_winkler_mat_uplift_wood_armer_and_punching():
    # Eccentric loading on a free mat foundation must induce partial uplift and converge cleanly
    nodes, elements, restraints = build_rectangular_plate_mesh(
        length_x_m=8.0,
        width_y_m=8.0,
        nx=8,
        ny=8,
        thickness_m=0.55,
        pressure_z_kpa=-12.0,
        boundary_condition="mat_free",
    )
    # Apply heavy concentrated vertical load + overturning moment near one corner to trigger uplift on opposite corner
    eccentric_node_id = 1 * 9 + 1  # (1m, 1m)
    nodal_loads = [NodalLoadSpec(node_id=eccentric_node_id, fz_kn=-1200.0, mx_knm=900.0, my_knm=-900.0)]
    pcol = PunchingColumnSpec(
        column_id="C1",
        x_m=1.0,
        y_m=1.0,
        cx_m=0.50,
        cy_m=0.50,
        vu_kn=1200.0,
        location="interior",
    )
    res = solve_shell_plate_fea(
        ShellFeaInput(
            nodes=nodes,
            elements=elements,
            restraints=restraints,
            winkler_ks_kn_m3=25_000.0,
            no_tension_uplift=True,
            allowable_sbc_kpa=250.0,
            nodal_loads=nodal_loads,
            punching_columns=[pcol],
            code="IS456",
            fck_mpa=30.0,
            contour_field="soil_pressure_kpa",
        )
    )

    assert res.global_equilibrium_residual_kn < 1e-4
    assert res.uplift_iterations >= 2
    assert len(res.uplift_node_ids) >= 1
    assert 0.0 < res.contact_area_ratio < 1.0
    assert res.min_soil_pressure_kpa >= 0.0
    assert res.max_wood_armer_bot_knm_m > 0.0
    assert res.max_wood_armer_top_knm_m >= 0.0

    assert len(res.punching_shear_results) == 1
    punch = res.punching_shear_results[0]
    assert punch.utilization_ratio == pytest.approx(punch.vu_stress_mpa / punch.phi_vc_mpa, rel=1e-6)

    # Independent verifier cross-check on punching shear + equilibrium
    ver = RccStructuralIndependentVerifier().verify(
        document={},
        design_basis={},
        solver_results={
            "global_equilibrium_residual_kn": res.global_equilibrium_residual_kn,
            "punching_shear": punch.verifier_payload,
        },
    )
    assert ver.passed is True, ver.blockers


# ---------------------------------------------------------------------------
# 2. Modal Eigenvalue & Multi-Code Response Spectrum Dynamics
# ---------------------------------------------------------------------------


def test_modal_cantilever_matches_euler_bernoulli_closed_form():
    length_m = 6.0
    ei_nm2 = 2.5e7
    rho_a_kg_m = 150.0
    K, M, r_x = build_cantilever_beam_matrices(
        length_m=length_m, ei_nm2=ei_nm2, rho_a_kg_m=rho_a_kg_m, num_elements=12
    )

    res_dense = solve_modal_analysis(K, M, r_x=r_x, num_modes=4, use_sparse=False)
    res_sparse = solve_modal_analysis(K, M, r_x=r_x, num_modes=4, use_sparse=True)

    f1_closed = ((1.875104**2) / (2.0 * math.pi * (length_m**2))) * math.sqrt(ei_nm2 / rho_a_kg_m)
    assert abs(res_dense.modes[0].frequency_hz - f1_closed) / f1_closed <= 0.02
    assert res_sparse.eigen_solver_used == "scipy_eigsh"
    assert res_sparse.modes[0].frequency_hz == pytest.approx(res_dense.modes[0].frequency_hz, rel=1e-4)
    assert res_dense.audit_entries


@pytest.mark.parametrize("code", ["IS1893", "ASCE7", "EC8"])
@pytest.mark.parametrize("method", ["CQC", "SRSS"])
def test_response_spectrum_5storey_building_across_codes(
    code: str,
    method: str,
):
    storeys = [
        StoreySpec(
            storey_index=i,
            height_m=3.6,
            mass_kg=120_000.0,
            kx_kn_m=65_000.0 if i > 1 else 40_000.0,  # soft ground storey (<0.70*K2)
            ky_kn_m=65_000.0,
            k_theta_knm_rad=2.5e6,
            eccentricity_y_m=1.2,
            plan_half_width_m=8.0,
        )
        for i in range(1, 6)
    ]
    res = run_response_spectrum_analysis(
        storeys,
        SpectrumParameters(code=code),  # type: ignore[arg-type]
        combination_method=method,  # type: ignore[arg-type]
    )

    assert res.modal_analysis.mass_participation_90pct_passed is True
    assert res.modal_analysis.cumulative_mass_participation_x_pct >= 90.0
    assert res.base_shear_cqc_kn > 0.0
    assert res.base_shear_srss_kn > 0.0
    assert res.any_soft_storey_irregularity is True
    assert res.max_torsion_ratio > 1.0
    assert len(res.storey_responses) == 5
    assert len(res.audit_entries) >= 3

    ver = RccStructuralIndependentVerifier().verify(
        document={},
        design_basis={},
        solver_results={"modal_seismic": res.verifier_payload},
    )
    assert ver.passed is True, ver.blockers


# ---------------------------------------------------------------------------
# 3. Multi-Code RCC Design Engine & Independent Verifier
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["IS456", "ACI318", "EC2"])
def test_rcc_column_pmm_matches_whitney_anchors_and_passes_verifier(code: str):
    col = design_rcc_column(
        RccColumnInput(
            code=code,  # type: ignore[arg-type]
            b_mm=450.0,
            h_mm=550.0,
            fck_mpa=30.0,
            fy_mpa=500.0,
            bar_dia_mm=20.0,
            n_bars_x=4,
            n_bars_y=3,
            pu_kn=1100.0,
            mux_knm=110.0,
            muy_knm=70.0,
        )
    )

    # Whitney stress block pure-axial & pure-moment anchor points within <= 1%
    assert abs(col.fiber_p0_kn - col.whitney_p0_kn) / col.whitney_p0_kn <= 0.01
    assert abs(col.fiber_mx0_knm - col.whitney_mx0_knm) / col.whitney_mx0_knm <= 0.01
    assert abs(col.fiber_my0_knm - col.whitney_my0_knm) / col.whitney_my0_knm <= 0.01
    assert len(col.surface_points) >= 16 * 10
    assert col.passed is True

    ver = RccStructuralIndependentVerifier().verify(
        document={},
        design_basis={},
        solver_results={"column_pmm": col.verifier_payload},
    )
    assert ver.passed is True, ver.blockers


def test_rcc_beam_wall_joint_and_concrete_mass_verification():
    beam = design_rcc_beam(
        RccBeamInput(
            code="IS456",
            b_mm=300.0,
            h_mm=600.0,
            fck_mpa=30.0,
            fy_mpa=500.0,
            ast_bottom_mm2=1608.0,
            stirrup_asv_mm2=157.08,
            stirrup_spacing_mm=100.0,
            mu_knm=190.0,
            vu_kn=140.0,
            tu_knm=12.0,
            ductile_seismic=True,
        )
    )
    assert beam.passed is True
    assert beam.ductile_detailing_ok is True

    wall = design_rcc_shear_wall(
        RccShearWallInput(
            code="IS456",
            lw_mm=4000.0,
            tw_mm=300.0,
            hw_mm=14000.0,
            fck_mpa=35.0,
            fy_mpa=500.0,
            pu_kn=3200.0,
            mu_knm=6800.0,
            vu_kn=750.0,
            rho_v=0.006,
            rho_h=0.004,
        )
    )
    assert wall.boundary_element_required is True
    assert wall.boundary_element_length_mm >= 0.15 * 4000.0
    assert wall.passed is True

    joint = check_beam_column_joint(
        RccJointInput(
            code="IS456",
            col_b_mm=500.0,
            col_h_mm=550.0,
            beam_b_mm=300.0,
            beam_h_mm=600.0,
            fck_mpa=35.0,
            fy_mpa=500.0,
            sum_mnc_knm=620.0,
            sum_mnb_knm=400.0,
            ast_beam_top_mm2=1256.0,
            ast_beam_bot_mm2=628.0,
            v_col_kn=180.0,
            confined_faces=4,
        )
    )
    assert joint.scwb_passed is True
    assert joint.joint_shear_passed is True
    assert joint.passed is True

    # Cross-check beam flexure + concrete mass reconciliation via independent verifier
    ver = RccStructuralIndependentVerifier().verify(
        document={"components": [{"id": "beam1", "volume_m3": 1.08}, {"id": "wall1", "volume_m3": 16.8}]},
        design_basis={"concrete_density_kg_m3": 2500.0},
        solver_results={
            "beam_flexure": beam.verifier_payload,
            "total_concrete_mass_kg": (1.08 + 16.8) * 2500.0,
        },
    )
    assert ver.passed is True, ver.blockers


# ---------------------------------------------------------------------------
# 4. AISC 360-22 & Eurocode 3 Benchmarks + Tekla SVG/DXF Detailer
# ---------------------------------------------------------------------------


def _sample_heb300_section() -> SteelSectionGeometry:
    return SteelSectionGeometry(
        designation="W310x97 / HEB300",
        d_mm=300.0,
        bf_mm=300.0,
        tf_mm=19.0,
        tw_mm=11.0,
        r_root_mm=27.0,
        area_mm2=14_910.0,
        ix_mm4=251_700_000.0,
        iy_mm4=85_630_000.0,
        sx_mm3=1_678_000.0,
        zx_mm3=1_869_000.0,
        sy_mm3=570_900.0,
        zy_mm3=870_100.0,
        rx_mm=129.9,
        ry_mm=75.8,
        j_mm4=1_850_000.0,
        cw_mm6=1.688e12,
    )


def test_aisc360_and_ec3_steel_checks_match_closed_form_within_0_5pct():
    sec = _sample_heb300_section()

    # AISC 360-22 manual benchmark
    aisc_in = SteelMemberCheckInput(
        code="AISC360",
        section=sec,
        fy_mpa=345.0,
        fu_mpa=450.0,
        e_mpa=200_000.0,
        lx_eff_mm=4500.0,
        ly_eff_mm=4500.0,
        lb_ltb_mm=4500.0,
        pr_kn=900.0,
        mrx_knm=180.0,
        mry_knm=30.0,
        vr_kn=150.0,
    )
    aisc_res = check_steel_member_multi_code(aisc_in)

    kl_r = 4500.0 / sec.ry_mm
    fe = (math.pi**2 * 200_000.0) / (kl_r**2)
    fcr = (0.658 ** (345.0 / fe)) * 345.0
    exp_phi_pn = 0.90 * fcr * sec.area_mm2 / 1000.0
    exp_phi_vn = 1.00 * 0.60 * 345.0 * (sec.d_mm * sec.tw_mm) / 1000.0
    exp_phi_pt = min(
        0.90 * 345.0 * sec.area_mm2 / 1000.0,
        0.75 * 450.0 * sec.area_mm2 * 0.85 * 0.90 / 1000.0,
    )

    assert aisc_res.phi_pn_compression_kn == pytest.approx(exp_phi_pn, rel=0.005)
    assert aisc_res.phi_vn_kn == pytest.approx(exp_phi_vn, rel=0.005)
    assert aisc_res.phi_pn_tension_kn == pytest.approx(exp_phi_pt, rel=0.005)
    assert aisc_res.passed is True

    # Eurocode 3 manual benchmark (S355)
    ec3_in = SteelMemberCheckInput(
        code="EC3",
        section=sec,
        fy_mpa=355.0,
        fu_mpa=490.0,
        e_mpa=210_000.0,
        g_mpa=81_000.0,
        lx_eff_mm=4500.0,
        ly_eff_mm=4500.0,
        lb_ltb_mm=4500.0,
        pr_kn=900.0,
        mrx_knm=180.0,
        mry_knm=30.0,
        vr_kn=150.0,
    )
    ec3_res = check_steel_member_multi_code(ec3_in)

    c_w = sec.d_mm - 2.0 * (sec.tf_mm + sec.r_root_mm)
    av_exp = max(
        sec.area_mm2 - 2.0 * sec.bf_mm * sec.tf_mm + (sec.tw_mm + 2.0 * sec.r_root_mm) * sec.tf_mm,
        c_w * sec.tw_mm,
    )
    exp_vpl_rd = (av_exp * (355.0 / math.sqrt(3.0))) / 1000.0
    lam1 = math.pi * math.sqrt(210_000.0 / 355.0)
    lam_bar_z = (4500.0 / sec.ry_mm) / lam1
    phi_z = 0.5 * (1.0 + 0.49 * (lam_bar_z - 0.2) + lam_bar_z**2)
    chi_z = 1.0 / (phi_z + math.sqrt(phi_z**2 - lam_bar_z**2))
    exp_nb_z = (chi_z * sec.area_mm2 * 355.0) / 1000.0

    assert ec3_res.section_class == 1
    assert ec3_res.phi_vn_kn == pytest.approx(exp_vpl_rd, rel=0.005)
    assert ec3_res.phi_pn_compression_kn == pytest.approx(exp_nb_z, rel=0.005)
    assert ec3_res.passed is True


@pytest.mark.parametrize(
    "payload",
    [
        detail_bracing_gusset(BracingGussetInput(pu_brace_kn=320.0)),
        detail_bolted_splice(BoltedSpliceInput(mu_knm=240.0, vu_kn=160.0)),
        detail_haunched_knee(HaunchedKneeInput(mu_knm=380.0, vu_kn=190.0)),
    ],
)
def test_tekla_connection_details_emit_valid_svg_and_ac1015_dxf(payload: Any):
    assert payload.dxf_version == "AC1015"
    assert len(payload.audit_entries) == 1

    # Valid XML/SVG root check
    root = ET.fromstring(payload.svg)
    assert root.tag.endswith("svg")

    # Valid ezdxf AC1015 parse check
    doc = ezdxf.read(io.StringIO(payload.dxf_ac1015))
    assert doc.dxfversion == "AC1015"
    assert len(list(doc.modelspace())) >= 4


# ---------------------------------------------------------------------------
# 5. Sandboxed Subprocess Bridge & Strict Schema Validation
# ---------------------------------------------------------------------------


def test_solver_worker_bridge_falls_back_cleanly_to_scipy_inprocess(monkeypatch):
    for var in ("STRUVOCIVIL_OPENSEES_BIN", "STRUVOCIVIL_CALCULIX_BIN", "STRUVOCIVIL_OPENFOAM_BIN"):
        monkeypatch.delenv(var, raising=False)

    # Unconfigured external solver -> deterministic scipy_inprocess fallback
    resp_cant = run_solver_task(
        SolverBridgeRequest(
            task_kind="modal_cantilever",
            target_solver="opensees",
            parameters={"length_m": 5.0, "ei_nm2": 2.0e7, "rho_a_kg_m": 120.0},
        ),
        config=SolverWorkerConfig(prefer_external=True, opensees_executable="C:/nonexistent/OpenSees.exe"),
    )
    assert resp_cant.solver_backend == "scipy_inprocess"
    assert resp_cant.fallback_used is True
    assert "model.tcl" in resp_cant.neutral_files
    assert len(resp_cant.neutral_input_sha256) == 64
    assert resp_cant.results["f1_hz"] > 0.0
    assert len(resp_cant.audit_entries) >= 2

    resp_plate = run_solver_task(
        SolverBridgeRequest(
            task_kind="shell_plate",
            target_solver="calculix",
            parameters={"length_x_m": 4.0, "width_y_m": 4.0, "nx": 6, "ny": 6, "thickness_m": 0.2},
        ),
        config=SolverWorkerConfig(prefer_external=False),
    )
    assert resp_plate.solver_backend == "scipy_inprocess"
    assert resp_plate.fallback_used is True
    assert "model.inp" in resp_plate.neutral_files
    assert resp_plate.results["global_equilibrium_residual_kn"] < 1e-4

    # Strict schema enforcement (extra fields & non-finite floats forbidden)
    with pytest.raises(ValidationError):
        SolverBridgeRequest(task_kind="shell_plate", target_solver="calculix", rogue_field=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        ShellFeaInput(
            nodes=[
                {"id": 0, "x_m": 0.0, "y_m": 0.0},
                {"id": 1, "x_m": 1.0, "y_m": 0.0},
                {"id": 2, "x_m": 1.0, "y_m": 1.0},
                {"id": 3, "x_m": 0.0, "y_m": 1.0},
            ],
            elements=[{"id": 0, "node_ids": (0, 1, 2, 3), "thickness_m": 0.2}],
            restraints=[{"node_id": 0, "ux": True, "uy": True, "uz": True}],
            e_kpa=math.nan,
        )
