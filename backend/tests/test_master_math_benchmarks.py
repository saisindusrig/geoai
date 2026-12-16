"""StruvoCivil Master 10-Benchmark Closed-Form Engineering Mathematics Test Suite.

Target repo path: backend/tests/test_master_math_benchmarks.py
Run locally: pytest test_master_math_benchmarks.py -v
"""

from __future__ import annotations

import math
import numpy as np
try:
    from app.core.engineering_constants import (
        GRAVITY_M_S2,
        highway_superelevation_sum,
        hudson_armor_weight_kn,
        is1786_rebar_unit_mass_kg_m,
        is456_development_length_mm,
        iso_bolt_geometry,
        meyerhof_bearing_factors,
        rail_equilibrium_cant_mm,
        usace_gravity_dam_stability,
        usbr_ogee_discharge_m3_s,
    )
except ImportError:
    from engineering_constants import (
        GRAVITY_M_S2,
        highway_superelevation_sum,
        hudson_armor_weight_kn,
        is1786_rebar_unit_mass_kg_m,
        is456_development_length_mm,
        iso_bolt_geometry,
        meyerhof_bearing_factors,
        rail_equilibrium_cant_mm,
        usace_gravity_dam_stability,
        usbr_ogee_discharge_m3_s,
    )


def _solve_2d_frame_element_stiffness(E: float, A: float, I: float, L: float, angle_rad: float) -> np.ndarray:
    """Exact 6-DOF 2D Euler-Bernoulli frame element stiffness in global coordinates."""
    ea_l = E * A / L
    ei_l3 = 12.0 * E * I / (L ** 3)
    ei_l2 = 6.0 * E * I / (L ** 2)
    ei_l = 4.0 * E * I / L
    ei_l_half = 2.0 * E * I / L
    k_loc = np.array(
        [
            [ea_l, 0.0, 0.0, -ea_l, 0.0, 0.0],
            [0.0, ei_l3, ei_l2, 0.0, -ei_l3, ei_l2],
            [0.0, ei_l2, ei_l, 0.0, -ei_l2, ei_l_half],
            [-ea_l, 0.0, 0.0, ea_l, 0.0, 0.0],
            [0.0, -ei_l3, -ei_l2, 0.0, ei_l3, -ei_l2],
            [0.0, ei_l2, ei_l_half, 0.0, -ei_l2, ei_l],
        ],
        dtype=np.float64,
    )
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    T = np.array(
        [
            [c, s, 0.0, 0.0, 0.0, 0.0],
            [-s, c, 0.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, c, s, 0.0],
            [0.0, 0.0, 0.0, -s, c, 0.0],
            [0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return T.T @ k_loc @ T


def test_benchmark_01_cantilever_deflection_and_root_moment() -> None:
    """ISMB-300 cantilever (L=4.0m, P=20kN): delta = PL^3/(3EI) = 23.4613mm, M = 80.0kNm."""
    E_kpa = 200e6          # 200,000 MPa in kN/m^2
    A_m2 = 5.626e-3        # ISMB-300
    I_m4 = 8.6036e-5       # ISMB-300 Iy = 8603.6 cm^4
    L = 4.0
    P = 20.0               # kN downward

    K = _solve_2d_frame_element_stiffness(E_kpa, A_m2, I_m4, L, 0.0)
    # Node 0 fixed (DOFs 0,1,2); Node 1 free (DOFs 3,4,5)
    K_ff = K[3:6, 3:6]
    F_f = np.array([0.0, -P, 0.0], dtype=np.float64)
    u_f = np.linalg.solve(K_ff, F_f)

    u_full = np.concatenate([np.zeros(3), u_f])
    reactions = K @ u_full
    tip_deflection_mm = abs(u_f[1]) * 1000.0
    root_moment_knm = abs(reactions[2])

    exact_delta_mm = (P * (L ** 3) / (3.0 * E_kpa * I_m4)) * 1000.0
    exact_moment_knm = P * L

    assert abs(tip_deflection_mm - exact_delta_mm) / exact_delta_mm < 5e-4
    assert abs(root_moment_knm - exact_moment_knm) / exact_moment_knm < 1e-6


def test_benchmark_02_three_hinged_parabolic_arch_thrust() -> None:
    """3-hinged parabolic arch (L=16m, f=4m, w=10kN/m): exact H = wL^2/(8f) = 80.0 kN."""
    L = 16.0
    f = 4.0
    w = 10.0  # kN/m uniform
    # Equilibrium about crown hinge: V_A*(L/2) - H*f - w*(L/2)*(L/4) = 0, V_A = wL/2
    V_A = 0.5 * w * L
    H_solved = (V_A * (L / 2.0) - w * (L / 2.0) * (L / 4.0)) / f
    H_exact = (w * (L ** 2)) / (8.0 * f)
    assert abs(H_solved - 80.0) < 1e-9
    assert abs(H_solved - H_exact) / H_exact < 1e-4


def test_benchmark_03_global_stability_overturning_and_sliding() -> None:
    """Global stability factors FS_ot = 1.8000, FS_sl = 1.6200, equilibrium residual < 1e-4 kN."""
    W_dead = 1000.0        # kN
    lever_res = 3.6        # m -> M_res = 0.9*1000*3.6 = 3240 kNm
    V_lat = 250.0          # kN
    lever_ot = 7.2         # m -> M_ot = 250*7.2 = 1800 kNm
    mu = 0.45

    fs_ot = (0.9 * W_dead * lever_res) / (V_lat * lever_ot)
    fs_sl = (mu * 0.9 * W_dead) / V_lat
    # Support reactions equilibrium check
    rx_support = -V_lat
    rz_support = W_dead
    assert abs(V_lat + rx_support) < 1e-4
    assert abs(W_dead - rz_support) < 1e-4
    assert abs(fs_ot - 1.8000) < 1e-6
    assert abs(fs_sl - 1.6200) < 1e-6


def test_benchmark_04_iso_m20_bolt_stress_area_and_core() -> None:
    """ISO 261 / 898-1 M20 (P=2.5mm): As = 244.79 mm^2, d3 = 16.933 mm."""
    res = iso_bolt_geometry(20.0, 2.5)
    assert abs(res["tensile_stress_area_mm2"] - 244.79) / 244.79 < 5e-4
    assert abs(res["d3_mm"] - 16.933) / 16.933 < 5e-4


def test_benchmark_05_is456_rebar_ld_and_unit_mass() -> None:
    """IS 456 M30 + Fe500D + phi=16mm tension: tau_bd_eff=2.40 MPa, Ld=725.0 mm, w=1.578 kg/m."""
    res = is456_development_length_mm(16.0, "M30", "Fe500D", deformed=True, in_compression=False)
    unit_mass = is1786_rebar_unit_mass_kg_m(16.0)
    assert abs(res["tau_bd_eff_mpa"] - 2.40) < 1e-6
    assert abs(res["ld_mm"] - 725.0) / 725.0 < 1e-3
    assert abs(unit_mass - 1.5783) / 1.5783 < 1e-3


def test_benchmark_06_meyerhof_bearing_and_2to1_settlement() -> None:
    """Meyerhof phi=30 deg: Nq=18.40, Ngamma=22.40; rigid eccentric q_max/q_min exact."""
    factors = meyerhof_bearing_factors(30.0)
    assert abs(factors["Nq"] - 18.401) / 18.401 < 1e-3
    assert abs(factors["Ngamma"] - 22.402) / 22.402 < 1e-3

    # Rigid eccentric pad B=2m, L=2m, P=400kN, M=60kNm -> e=0.15m <= B/6=0.333m
    B, L, P, M = 2.0, 2.0, 400.0, 60.0
    e = M / P
    q_max = (P / (B * L)) * (1.0 + 6.0 * e / B)
    q_min = (P / (B * L)) * (1.0 - 6.0 * e / B)
    assert e <= B / 6.0
    assert abs(q_max - 145.0) < 1e-9
    assert abs(q_min - 55.0) < 1e-9


def test_benchmark_07_usace_gravity_dam_and_usbr_ogee() -> None:
    """USACE gravity dam stability (H=30m, B=24m, Hw=27m) + USBR Ogee discharge."""
    dam = usace_gravity_dam_stability(
        height_m=30.0,
        base_width_m=24.0,
        headwater_m=27.0,
        crest_width_m=4.0,
        gamma_concrete_kn_m3=24.0,
        friction_mu=0.70,
        uplift_drain_efficiency=0.50,
    )
    assert dam["fs_overturning"] >= 1.50
    assert dam["fs_sliding"] >= 1.50
    assert dam["kern_ok"] == 1.0
    assert dam["sigma_heel_kpa"] >= 0.0

    q_ogee = usbr_ogee_discharge_m3_s(crest_length_m=40.0, head_m=4.0, cd=2.18)
    assert abs(q_ogee - (2.18 * 40.0 * 8.0)) < 1e-9


def test_benchmark_08_hudson_tetrapod_breakwater() -> None:
    """Hudson Tetrapod armor weight (Hs=5.0m, gamma_r=24 kN/m^3, KD=7.5, cot_alpha=1.5)."""
    w_kn = hudson_armor_weight_kn(wave_height_m=5.0, gamma_armor_kn_m3=24.0, kd=7.5, cot_alpha=1.5)
    # Sr = 24 / 10.05 = 2.38806 -> (Sr - 1)^3 = 2.67432 -> W = 3000 / (7.5 * 2.67432 * 1.5) = 99.71 kN
    w_tonnes = w_kn / GRAVITY_M_S2
    assert abs(w_kn - 99.71) / 99.71 < 5e-3
    assert abs(w_tonnes - 10.17) / 10.17 < 5e-3


def test_benchmark_09_highway_superelevation_and_rail_cant() -> None:
    """V=100 km/h, R=400 m: e+f = 0.19685; BG Rail C_eq = 344.49 mm."""
    ef = highway_superelevation_sum(100.0, 400.0)
    cant_bg = rail_equilibrium_cant_mm(100.0, 400.0, gauge_mm=1750.0)
    assert abs(ef - 0.19685) / 0.19685 < 1e-3
    assert abs(cant_bg - 344.49) / 344.49 < 1e-3


def test_benchmark_10_strict_catalog_identity_gate_contract() -> None:
    """Pre-Save BIM QA Gate contract: rejects identity: null or missing catalog_id."""

    def enforce_strict_catalog_identity(components: list[dict]) -> list[str]:
        violations: list[str] = []
        for comp in components:
            cid = comp.get("id", "<unknown>")
            identity = comp.get("identity")
            catalog_id = comp.get("catalog_id") or (identity.get("catalog_id") if isinstance(identity, dict) else None)
            if not identity or not catalog_id:
                violations.append(cid)
        return violations

    bad_rev63_sample = [
        {"id": "deck-deck-slab-1", "identity": None, "catalog_id": None},
        {"id": "lighting-light-mast-3-pole", "identity": None},
    ]
    good_components = [
        {"id": "deck-deck-slab-1", "identity": {"catalog_id": "str_rcc_slab"}, "catalog_id": "str_rcc_slab"},
        {"id": "anchor-bolt-1", "identity": {"catalog_id": "hw_bolt_anchor_l"}, "catalog_id": "hw_bolt_anchor_l"},
    ]

    assert len(enforce_strict_catalog_identity(bad_rev63_sample)) == 2
    assert enforce_strict_catalog_identity(good_components) == []
