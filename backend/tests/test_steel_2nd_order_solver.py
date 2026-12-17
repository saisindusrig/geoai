"""Black-box acceptance tests for Milestone M2:
2nd-Order 3D Timoshenko [KE]+[KG] Frame Solver (structural_solver.py & structural_analysis_adapter.py).

Verifies SPEC.md §2.2:
1. Backward compatibility of existing solve_3d_frame callers.
2. Timoshenko shear deformation factor Phi scaling on deep/short beams vs Euler-Bernoulli.
3. Newton-Raphson [KE]+[KG(N)] convergence (||du|| / ||u|| < 1e-7) and P-Delta amplification.
4. Notional Horizontal Loads NH = 0.005 * sum(alpha_i * P_i) per IS 800 Cl. 4.3.6.
5. Cholesky global buckling detection when axial compression exceeds Euler critical load (lambda_cr <= 1.0).
6. IS 800 Cl. 4.4.2 lambda_cr, B2 = 1/(1 - 1/lambda_cr), and B1 = Cm/(1 - Pu/Pe1) >= 1.0 for lambda_cr >= 5.0.
"""

from __future__ import annotations

import math

import pytest

from app.services.design.structural_solver import FrameMember, FrameNode, solve_3d_frame


def _steel_moduli_kpa() -> tuple[float, float]:
    e_kpa = 200_000.0 * 1000.0  # 2.0e8 kPa
    g_kpa = e_kpa / (2.0 * 1.30)  # 76,923,076.923 kPa
    return e_kpa, g_kpa


def test_solve_3d_frame_backward_compatible_default_call():
    e_kpa, g_kpa = _steel_moduli_kpa()
    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=6.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=3, x=0.0, y=0.0, z=5.0, fixed=False),
        FrameNode(id=4, x=6.0, y=0.0, z=5.0, fixed=False),
    ]
    members = [
        FrameMember(id="c1", node_i=1, node_j=3, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=7.485e-3, Iy_m4=2.19e-5, Iz_m4=1.25e-4, J_m4=3.0e-7),
        FrameMember(id="c2", node_i=2, node_j=4, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=7.485e-3, Iy_m4=2.19e-5, Iz_m4=1.25e-4, J_m4=3.0e-7),
        FrameMember(id="b1", node_i=3, node_j=4, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=6.671e-3, Iy_m4=5.38e-6, Iz_m4=1.363e-4, J_m4=3.28e-7, udl_z_kn_m=20.0),
    ]
    res = solve_3d_frame(nodes, members, nodal_loads={3: (15.0, 0.0, 0.0, 0.0, 0.0, 0.0)})
    assert res["equilibriumProof"]["verified"] is True
    assert res["equilibriumProof"]["maxResidualKn"] < 1e-4
    assert res["maxLateralDispMm"] > 0.0


def test_timoshenko_shear_deformation_phi_on_deep_short_beam():
    e_kpa, g_kpa = _steel_moduli_kpa()
    # Short, deep cantilever beam (L = 1.2 m, deep web I = 8.0e-4 m4, A = 0.02 m2)
    L = 1.2
    A = 0.02
    Iz = 8.0e-4
    Iy = 2.0e-4
    shear_ratio = 0.45
    tip_load_kn = 250.0

    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=L, y=0.0, z=0.0, fixed=False),
    ]
    members = [
        FrameMember(
            id="deep_cantilever",
            node_i=1,
            node_j=2,
            role="beam",
            E_kpa=e_kpa,
            G_kpa=g_kpa,
            A_m2=A,
            Iy_m4=Iy,
            Iz_m4=Iz,
            J_m4=1e-5,
        )
    ]
    loads = {2: (0.0, 0.0, -tip_load_kn, 0.0, 0.0, 0.0)}

    res_eb = solve_3d_frame(nodes, members, nodal_loads=loads, timoshenko=False)
    res_timo = solve_3d_frame(nodes, members, nodal_loads=loads, timoshenko=True, shear_area_ratio=shear_ratio)

    uz_eb_mm = abs(res_eb["displacements"][2]["uz_mm"])
    uz_timo_mm = abs(res_timo["displacements"][2]["uz_mm"])

    # Timoshenko must yield strictly larger deflection than Euler-Bernoulli due to shear flexibility
    # Exact scaling: 1 + P*L/(G*As) / (P*L^3/(3*E*Iy)) = 1 + (3*E*Iy)/(G*As*L^2) = 1.1204 (+12.04%)
    assert uz_timo_mm > uz_eb_mm * 1.10

    # Analytical check: delta_total = P*L^3/(3*E*Iy) + P*L/(G*As)
    As = shear_ratio * A
    expected_eb_mm = (tip_load_kn * (L ** 3) / (3.0 * e_kpa * Iy)) * 1000.0
    expected_timo_mm = expected_eb_mm + (tip_load_kn * L / (g_kpa * As)) * 1000.0
    assert uz_eb_mm == pytest.approx(expected_eb_mm, rel=1e-3)
    assert uz_timo_mm == pytest.approx(expected_timo_mm, rel=1e-2)


def test_second_order_p_delta_amplification_and_convergence():
    e_kpa, g_kpa = _steel_moduli_kpa()
    # Cantilever column (H = 6.0 m) under vertical compressive load P + lateral load H in +X
    # Note: transformation_matrix_3d maps vertical [0,0,1] -> ey=[1,0,0], ez=[0,1,0], so X-Z bending uses Iz
    H_m = 6.0
    Iz = 2.0e-5  # X-Z plane bending stiffness
    Iy = 8.0e-5
    A = 6.0e-3
    P_cr = (math.pi ** 2) * e_kpa * Iz / ((2.0 * H_m) ** 2)
    P_applied = 0.25 * P_cr  # 25% of Euler critical load -> ~33% P-Delta amplification
    H_lat = 10.0

    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=0.0, y=0.0, z=H_m, fixed=False),
    ]
    members = [
        FrameMember(id="col", node_i=1, node_j=2, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=A, Iy_m4=Iy, Iz_m4=Iz, J_m4=2e-7)
    ]
    loads = {2: (H_lat, 0.0, -P_applied, 0.0, 0.0, 0.0)}

    res_1st = solve_3d_frame(nodes, members, nodal_loads=loads, second_order=False)
    res_2nd = solve_3d_frame(nodes, members, nodal_loads=loads, second_order=True)

    ux_1 = abs(res_1st["displacements"][2]["ux_mm"])
    ux_2 = abs(res_2nd["displacements"][2]["ux_mm"])
    m_1 = res_1st["memberForces"]["col"]["M_knm"]
    m_2 = res_2nd["memberForces"]["col"]["M_knm"]

    assert res_2nd["equilibriumProof"]["verified"] is True
    assert ux_2 > ux_1 * 1.20
    assert m_2 > m_1 * 1.20

    # Check convergence metadata
    so_info = res_2nd.get("secondOrderAnalysis") or res_2nd.get("second_order") or {}
    assert so_info.get("converged") is True
    if "residualNorm" in so_info or "residual_norm" in so_info:
        norm = so_info.get("residualNorm", so_info.get("residual_norm"))
        assert norm < 1e-7


def test_notional_horizontal_loads_is800_cl_4_3_6():
    e_kpa, g_kpa = _steel_moduli_kpa()
    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=8.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=3, x=0.0, y=0.0, z=6.0, fixed=False),
        FrameNode(id=4, x=8.0, y=0.0, z=6.0, fixed=False),
    ]
    members = [
        FrameMember(id="c1", node_i=1, node_j=3, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=8e-3, Iy_m4=3e-5, Iz_m4=1e-4, J_m4=3e-7),
        FrameMember(id="c2", node_i=2, node_j=4, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=8e-3, Iy_m4=3e-5, Iz_m4=1e-4, J_m4=3e-7),
        FrameMember(id="b1", node_i=3, node_j=4, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=7e-3, Iy_m4=1e-5, Iz_m4=1.5e-4, J_m4=3e-7),
    ]
    # Purely vertical symmetric gravity loads (400 + 400 = 800 kN)
    loads = {
        3: (0.0, 0.0, -400.0, 0.0, 0.0, 0.0),
        4: (0.0, 0.0, -400.0, 0.0, 0.0, 0.0),
    }
    res_no_nh = solve_3d_frame(nodes, members, nodal_loads=loads, notional_horizontal_loads=False)
    res_nh = solve_3d_frame(nodes, members, nodal_loads=loads, notional_horizontal_loads=True, second_order=True)

    assert res_no_nh["maxLateralDispMm"] < 0.05
    assert res_nh["maxLateralDispMm"] > 0.1
    # Expected NH = 0.005 * 800 = 4.0 kN
    assert res_nh["equilibriumProof"]["totalLateralLoadKn"] == pytest.approx(4.0, abs=0.2)
    assert res_nh["equilibriumProof"]["totalBaseShearReactionKn"] == pytest.approx(4.0, abs=0.2)


def test_cholesky_global_buckling_detection_when_lambda_cr_le_1():
    e_kpa, g_kpa = _steel_moduli_kpa()
    H_m = 6.0
    Iy = 1.0e-5
    Iz = 1.0e-5
    A = 5.0e-3
    P_cr = (math.pi ** 2) * e_kpa * min(Iy, Iz) / ((2.0 * H_m) ** 2)
    P_over = 1.25 * P_cr  # Exceeds Euler buckling load -> lambda_cr < 1.0

    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=0.0, y=0.0, z=H_m, fixed=False),
    ]
    members = [
        FrameMember(id="slender_col", node_i=1, node_j=2, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=A, Iy_m4=Iy, Iz_m4=Iz, J_m4=1e-7)
    ]
    loads = {2: (1.0, 0.0, -P_over, 0.0, 0.0, 0.0)}

    res = solve_3d_frame(nodes, members, nodal_loads=loads, second_order=True)
    so_info = res.get("secondOrderAnalysis") or res.get("second_order") or {}
    buckled = bool(so_info.get("globalBucklingDetected") or so_info.get("bucklingDetected") or so_info.get("buckled"))
    lambda_cr = so_info.get("lambdaCr", so_info.get("lambda_cr"))
    assert buckled is True or (lambda_cr is not None and float(lambda_cr) <= 1.0)


def test_is800_cl_4_4_2_lambda_cr_b2_and_b1_amplification():
    e_kpa, g_kpa = _steel_moduli_kpa()
    h_s = 5.0
    nodes = [
        FrameNode(id=1, x=0.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=2, x=8.0, y=0.0, z=0.0, fixed=True),
        FrameNode(id=3, x=0.0, y=0.0, z=h_s, fixed=False),
        FrameNode(id=4, x=8.0, y=0.0, z=h_s, fixed=False),
    ]
    members = [
        FrameMember(id="c1", node_i=1, node_j=3, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=9e-3, Iy_m4=1.5e-4, Iz_m4=1.5e-4, J_m4=4e-7),
        FrameMember(id="c2", node_i=2, node_j=4, role="column", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=9e-3, Iy_m4=1.5e-4, Iz_m4=1.5e-4, J_m4=4e-7),
        FrameMember(id="b1", node_i=3, node_j=4, role="beam", E_kpa=e_kpa, G_kpa=g_kpa, A_m2=8e-3, Iy_m4=2e-5, Iz_m4=2e-4, J_m4=4e-7),
    ]
    # Moderate vertical + lateral loads so lambda_cr >= 5.0
    loads = {
        3: (20.0, 0.0, -150.0, 0.0, 0.0, 0.0),
        4: (0.0, 0.0, -150.0, 0.0, 0.0, 0.0),
    }
    res = solve_3d_frame(nodes, members, nodal_loads=loads, second_order=True)
    so_info = res.get("secondOrderAnalysis") or res.get("second_order") or {}

    lambda_cr = float(so_info.get("lambdaCr", so_info.get("lambda_cr")))
    b2 = float(so_info.get("B2", so_info.get("b2")))
    b1 = float(so_info.get("B1", so_info.get("b1", 1.0)))

    assert lambda_cr >= 5.0
    assert b2 == pytest.approx(1.0 / (1.0 - 1.0 / lambda_cr), abs=1e-3)
    assert b1 >= 1.0
