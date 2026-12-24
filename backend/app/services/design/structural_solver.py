"""Coupled 3D 12-DOF Euler-Bernoulli / Timoshenko Direct Stiffness + 2nd-Order [KE]+[KG] Frame Solver.

Extracts an analytical 3D structural frame directly from compiled StruvoCivil LOD 400 items,
assembles ([KE] + [KG(N)]){u} = {F_ext} + {F_notional} in IEEE-754 float64 across Gravity (DL, LL),
Seismic (EQ), and Wind (WL) load cases, verifies global force equilibrium (|Sigma F| < 1e-4 kN),
checks Cholesky global buckling (lambda_cr <= 1.0) & IS 800 Cl. 4.4.2 B1/B2 stability amplification,
and computes member end-forces (N, V, M) and support reactions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.core.engineering_constants import (
    CONCRETE_NU,
    STEEL_E_MPA,
    STEEL_G_MPA,
)


@dataclass
class FrameNode:
    id: int
    x: float
    y: float
    z: float
    fixed: bool = False


@dataclass
class FrameMember:
    id: str
    node_i: int
    node_j: int
    role: str  # column | beam | girder | pier | brace
    E_kpa: float
    G_kpa: float
    A_m2: float
    Iy_m4: float
    Iz_m4: float
    J_m4: float
    udl_z_kn_m: float = 0.0  # downward uniform load in global -Z (positive value = downward)
    Asy_m2: float | None = None
    Asz_m2: float | None = None


def timoshenko_shear_factors(
    L: float,
    E: float,
    G: float,
    A: float,
    Iy: float,
    Iz: float,
    *,
    shear_area_ratio: float = 0.45,
    Asy: float | None = None,
    Asz: float | None = None,
) -> tuple[float, float]:
    """Return Timoshenko shear-deformation factors (Phi_y, Phi_z) per Manual Sec. 19.1."""
    eff_asy = float(Asy) if (Asy is not None and Asy > 0.0) else max(1e-9, float(A) * float(shear_area_ratio))
    eff_asz = float(Asz) if (Asz is not None and Asz > 0.0) else max(1e-9, float(A) * float(shear_area_ratio))
    l2 = float(L) * float(L)
    phi_z = (12.0 * float(E) * float(Iz)) / (max(float(G), 1e-9) * eff_asy * l2)
    phi_y = (12.0 * float(E) * float(Iy)) / (max(float(G), 1e-9) * eff_asz * l2)
    return phi_y, phi_z


def local_stiffness_3d(
    L: float,
    E: float,
    G: float,
    A: float,
    Iy: float,
    Iz: float,
    J: float,
    *,
    timoshenko: bool = False,
    shear_area_ratio: float = 0.45,
    Asy: float | None = None,
    Asz: float | None = None,
) -> np.ndarray:
    """Exact 12x12 Euler-Bernoulli or Timoshenko 3D frame element stiffness matrix in float64 (kN, m)."""
    k = np.zeros((12, 12), dtype=np.float64)
    EA_L = float(E) * float(A) / float(L)
    GJ_L = float(G) * float(J) / float(L)
    EIz = float(E) * float(Iz)
    EIy = float(E) * float(Iy)
    L2 = float(L) * float(L)
    L3 = L2 * float(L)

    if timoshenko:
        phi_y, phi_z = timoshenko_shear_factors(
            L, E, G, A, Iy, Iz, shear_area_ratio=shear_area_ratio, Asy=Asy, Asz=Asz
        )
    else:
        phi_y, phi_z = 0.0, 0.0

    # Axial (DOF 0, 6)
    k[0, 0] = k[6, 6] = EA_L
    k[0, 6] = k[6, 0] = -EA_L

    # Torsion (DOF 3, 9)
    k[3, 3] = k[9, 9] = GJ_L
    k[3, 9] = k[9, 3] = -GJ_L

    # Bending about local z (v displacement: DOF 1, 7; theta_z: DOF 5, 11)
    dz = 1.0 + phi_z
    k[1, 1] = k[7, 7] = (12.0 * EIz) / (dz * L3)
    k[1, 7] = k[7, 1] = -(12.0 * EIz) / (dz * L3)
    k[1, 5] = k[5, 1] = k[1, 11] = k[11, 1] = (6.0 * EIz) / (dz * L2)
    k[7, 5] = k[5, 7] = k[7, 11] = k[11, 7] = -(6.0 * EIz) / (dz * L2)
    k[5, 5] = k[11, 11] = ((4.0 + phi_z) * EIz) / (dz * L)
    k[5, 11] = k[11, 5] = ((2.0 - phi_z) * EIz) / (dz * L)

    # Bending about local y (w displacement: DOF 2, 8; theta_y: DOF 4, 10)
    dy = 1.0 + phi_y
    k[2, 2] = k[8, 8] = (12.0 * EIy) / (dy * L3)
    k[2, 8] = k[8, 2] = -(12.0 * EIy) / (dy * L3)
    k[2, 4] = k[4, 2] = k[2, 10] = k[10, 2] = -(6.0 * EIy) / (dy * L2)
    k[8, 4] = k[4, 8] = k[8, 10] = k[10, 8] = (6.0 * EIy) / (dy * L2)
    k[4, 4] = k[10, 10] = ((4.0 + phi_y) * EIy) / (dy * L)
    k[4, 10] = k[10, 4] = ((2.0 - phi_y) * EIy) / (dy * L)
    return k


def local_geometric_stiffness_3d(L: float, N: float) -> np.ndarray:
    """Consistent 12x12 cubic geometric stiffness matrix [KG(N)] in float64.

    Axial force N is positive in tension and negative in compression (kN).
    """
    kg = np.zeros((12, 12), dtype=np.float64)
    if abs(float(N)) <= 1e-12:
        return kg
    L_f = float(L)
    L2 = L_f * L_f
    c = float(N) / (30.0 * L_f)

    # Transverse plane [v1, theta_z1, v2, theta_z2] -> DOFs [1, 5, 7, 11]
    kg[1, 1] = kg[7, 7] = 36.0 * c
    kg[1, 7] = kg[7, 1] = -36.0 * c
    kg[1, 5] = kg[5, 1] = kg[1, 11] = kg[11, 1] = 3.0 * L_f * c
    kg[7, 5] = kg[5, 7] = kg[7, 11] = kg[11, 7] = -3.0 * L_f * c
    kg[5, 5] = kg[11, 11] = 4.0 * L2 * c
    kg[5, 11] = kg[11, 5] = -1.0 * L2 * c

    # Transverse plane [w1, theta_y1, w2, theta_y2] -> DOFs [2, 4, 8, 10] (w' = -theta_y)
    kg[2, 2] = kg[8, 8] = 36.0 * c
    kg[2, 8] = kg[8, 2] = -36.0 * c
    kg[2, 4] = kg[4, 2] = kg[2, 10] = kg[10, 2] = -3.0 * L_f * c
    kg[8, 4] = kg[4, 8] = kg[8, 10] = kg[10, 8] = 3.0 * L_f * c
    kg[4, 4] = kg[10, 10] = 4.0 * L2 * c
    kg[4, 10] = kg[10, 4] = -1.0 * L2 * c
    return kg


def compute_is800_amplification_factors(
    h_s_m: float,
    delta_u_m: float,
    v_h_kn: float,
    p_storey_kn: float,
    *,
    pu_kn: float = 0.0,
    pe1_kn: float = 1e12,
    cm: float = 1.0,
) -> dict[str, Any]:
    """IS 800:2007 Cl. 4.4.2 elastic critical load ratio lambda_cr, B2, and B1 amplification factors."""
    if p_storey_kn <= 1e-12 or delta_u_m <= 1e-12 or v_h_kn <= 1e-12 or h_s_m <= 1e-12:
        lambda_cr = float("inf")
        b2 = 1.0
        rigorous = False
    else:
        lambda_cr = (float(h_s_m) / float(delta_u_m)) * (float(v_h_kn) / float(p_storey_kn))
        rigorous = lambda_cr < 5.0
        b2 = (1.0 / (1.0 - 1.0 / lambda_cr)) if lambda_cr > 1.0 else float("inf")

    if pe1_kn > abs(float(pu_kn)) and pe1_kn > 1e-12:
        b1 = max(1.0, float(cm) / (1.0 - abs(float(pu_kn)) / float(pe1_kn)))
    else:
        b1 = float("inf")

    return {
        "lambdaCr": round(lambda_cr, 4) if math.isfinite(lambda_cr) else None,
        "B2": round(b2, 4) if math.isfinite(b2) else None,
        "B1": round(b1, 4) if math.isfinite(b1) else None,
        "rigorous2ndOrderMandatory": rigorous,
        "nonSwayOrAmplifiedElasticAllowed": not rigorous,
    }


def transformation_matrix_3d(ni: FrameNode, nj: FrameNode) -> tuple[float, np.ndarray]:
    """Return (length_m, 12x12 global-to-local orthogonal transformation matrix T)."""
    dx, dy, dz = nj.x - ni.x, nj.y - ni.y, nj.z - ni.z
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-6:
        raise ValueError("Zero-length frame member")
    ex = np.array([dx / L, dy / L, dz / L], dtype=np.float64)
    # Reference up vector: global Z unless member is nearly vertical (then global Y)
    ref = np.array([0.0, 1.0, 0.0], dtype=np.float64) if abs(ex[2]) > 0.99 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
    ey = np.cross(ref, ex)
    ey /= np.linalg.norm(ey)
    ez = np.cross(ex, ey)
    R = np.vstack([ex, ey, ez])  # 3x3
    T = np.zeros((12, 12), dtype=np.float64)
    for b in range(4):
        T[3 * b : 3 * b + 3, 3 * b : 3 * b + 3] = R
    return L, T


def solve_3d_frame(
    nodes: list[FrameNode],
    members: list[FrameMember],
    nodal_loads: dict[int, tuple[float, float, float, float, float, float]] | None = None,
    *,
    udl_factor: float = 1.0,
    second_order: bool = False,
    timoshenko: bool = False,
    notional_horizontal_loads: bool = False,
    shear_area_ratio: float = 0.45,
) -> dict[str, Any]:
    """Assemble and solve 3D frame ([KE] + [KG(N)]){u} = {F_ext} + {F_notional} with global equilibrium proof."""
    if not nodes or not members:
        raise ValueError("solve_3d_frame requires non-empty nodes and members.")
    node_idx = {n.id: i for i, n in enumerate(nodes)}
    for n in nodes:
        if not (math.isfinite(n.x) and math.isfinite(n.y) and math.isfinite(n.z)):
            raise ValueError(f"FrameNode {n.id} has non-finite coordinates.")
    for m in members:
        if m.node_i not in node_idx or m.node_j not in node_idx:
            raise ValueError(f"FrameMember '{m.id}' references missing node ({m.node_i}, {m.node_j}).")
        for val, nm in (
            (m.E_kpa, "E_kpa"),
            (m.G_kpa, "G_kpa"),
            (m.A_m2, "A_m2"),
            (m.Iy_m4, "Iy_m4"),
            (m.Iz_m4, "Iz_m4"),
            (m.J_m4, "J_m4"),
        ):
            if not math.isfinite(float(val)) or float(val) <= 0.0:
                raise ValueError(f"FrameMember '{m.id}' property '{nm}' must be finite and > 0 (got {val!r}).")
        if not math.isfinite(float(m.udl_z_kn_m)):
            raise ValueError(f"FrameMember '{m.id}' udl_z_kn_m must be finite.")
    ndof = len(nodes) * 6
    K_E = np.zeros((ndof, ndof), dtype=np.float64)
    F = np.zeros(ndof, dtype=np.float64)

    total_applied = np.zeros(3, dtype=np.float64)
    gravity_by_node: dict[int, float] = {}
    if nodal_loads:
        for nid, load6 in nodal_loads.items():
            if nid in node_idx:
                base = node_idx[nid] * 6
                vec6 = np.array(load6, dtype=np.float64)
                F[base : base + 6] += vec6
                total_applied += vec6[:3]
                if vec6[2] < 0.0:
                    gravity_by_node[nid] = gravity_by_node.get(nid, 0.0) + abs(float(vec6[2]))

    elem_cache: list[tuple[FrameMember, float, np.ndarray, np.ndarray, np.ndarray, list[int]]] = []

    for m in members:
        ni, nj = nodes[node_idx[m.node_i]], nodes[node_idx[m.node_j]]
        L, T = transformation_matrix_3d(ni, nj)
        k_loc = local_stiffness_3d(
            L,
            m.E_kpa,
            m.G_kpa,
            m.A_m2,
            m.Iy_m4,
            m.Iz_m4,
            m.J_m4,
            timoshenko=timoshenko,
            shear_area_ratio=shear_area_ratio,
            Asy=m.Asy_m2,
            Asz=m.Asz_m2,
        )
        k_glob = T.T @ k_loc @ T
        bi, bj = node_idx[m.node_i] * 6, node_idx[m.node_j] * 6
        dofs = list(range(bi, bi + 6)) + list(range(bj, bj + 6))
        K_E[np.ix_(dofs, dofs)] += k_glob

        # Equivalent nodal forces for downward global-Z UDL on horizontal/inclined members
        w = m.udl_z_kn_m * udl_factor
        f_fixed_loc = np.zeros(12, dtype=np.float64)
        if abs(w) > 1e-9:
            w_loc_x = -w * T[0, 2]
            w_loc_y = -w * T[1, 2]
            w_loc_z = -w * T[2, 2]
            f_fixed_loc[0] = -w_loc_x * L * 0.5
            f_fixed_loc[1] = -w_loc_y * L * 0.5
            f_fixed_loc[2] = -w_loc_z * L * 0.5
            f_fixed_loc[4] = w_loc_z * L * L / 12.0
            f_fixed_loc[5] = -w_loc_y * L * L / 12.0
            f_fixed_loc[6] = -w_loc_x * L * 0.5
            f_fixed_loc[7] = -w_loc_y * L * 0.5
            f_fixed_loc[8] = -w_loc_z * L * 0.5
            f_fixed_loc[10] = -w_loc_z * L * L / 12.0
            f_fixed_loc[11] = w_loc_y * L * L / 12.0
            f_eq_glob = T.T @ (-f_fixed_loc)
            F[dofs] += f_eq_glob
            total_applied[2] += -w * L
            if w > 0.0:
                gravity_by_node[m.node_i] = gravity_by_node.get(m.node_i, 0.0) + 0.5 * w * L
                gravity_by_node[m.node_j] = gravity_by_node.get(m.node_j, 0.0) + 0.5 * w * L

        elem_cache.append((m, L, T, k_loc, f_fixed_loc, dofs))

    # IS 800 Cl. 4.3.6 Notional Horizontal Loads NH = 0.005 * sum(alpha_i * P_i)
    notional_total_kn = 0.0
    if notional_horizontal_loads and nodes:
        min_z = min(n.z for n in nodes)
        for n in nodes:
            if not n.fixed and n.z > min_z + 1e-6:
                p_node = gravity_by_node.get(n.id, 0.0)
                if p_node > 0.0:
                    nh = 0.005 * p_node
                    base = node_idx[n.id] * 6
                    F[base] += nh
                    total_applied[0] += nh
                    notional_total_kn += nh

    free_dofs: list[int] = []
    for n in nodes:
        base = node_idx[n.id] * 6
        if not n.fixed:
            free_dofs.extend(range(base, base + 6))

    u = np.zeros(ndof, dtype=np.float64)
    K_tan = K_E.copy()
    axial_forces_n = [0.0] * len(elem_cache)
    global_buckling = False
    converged = True
    iterations = 0
    rel_norm = 0.0

    if free_dofs:
        K_ff = K_E[np.ix_(free_dofs, free_dofs)]
        F_f = F[free_dofs]
        try:
            np.linalg.cholesky(0.5 * (K_ff + K_ff.T))
        except np.linalg.LinAlgError:
            global_buckling = True
        u[free_dofs] = np.linalg.solve(K_ff, F_f)

        if second_order and not global_buckling:
            converged = False
            for idx_e, (_m, _L, T, k_loc, f_fixed_loc, dofs) in enumerate(elem_cache):
                f_loc = k_loc @ (T @ u[dofs]) + f_fixed_loc
                axial_forces_n[idx_e] = 0.5 * (float(f_loc[6]) - float(f_loc[0]))

            for it in range(1, 26):
                iterations = it
                K_G = np.zeros((ndof, ndof), dtype=np.float64)
                k_g_locs: list[np.ndarray] = []
                for idx_e, (_m, L, T, _k_loc, _f_fix, dofs) in enumerate(elem_cache):
                    kg_loc = local_geometric_stiffness_3d(L, axial_forces_n[idx_e])
                    k_g_locs.append(kg_loc)
                    K_G[np.ix_(dofs, dofs)] += T.T @ kg_loc @ T

                K_tan = K_E + K_G
                K_tan_ff = K_tan[np.ix_(free_dofs, free_dofs)]
                try:
                    np.linalg.cholesky(0.5 * (K_tan_ff + K_tan_ff.T))
                except np.linalg.LinAlgError:
                    global_buckling = True
                    converged = False
                    break

                u_new = np.zeros(ndof, dtype=np.float64)
                u_new[free_dofs] = np.linalg.solve(K_tan_ff, F_f)
                rel_norm = float(np.linalg.norm(u_new - u) / max(float(np.linalg.norm(u_new)), 1e-12))
                u = u_new

                for idx_e, (_m, _L, T, k_loc, f_fixed_loc, dofs) in enumerate(elem_cache):
                    f_loc = (k_loc + k_g_locs[idx_e]) @ (T @ u[dofs]) + f_fixed_loc
                    axial_forces_n[idx_e] = 0.5 * (float(f_loc[6]) - float(f_loc[0]))

                if rel_norm < 1e-7:
                    converged = True
                    break

    # Reactions at fixed DOFs: R = ([KE] + [KG]) u - F
    R_full = K_tan @ u - F
    reactions: dict[int, dict[str, float]] = {}
    sum_rx, sum_ry, sum_rz = 0.0, 0.0, 0.0
    for n in nodes:
        if n.fixed:
            base = node_idx[n.id] * 6
            rx, ry, rz, mx, my, mz = [float(v) for v in R_full[base : base + 6]]
            reactions[n.id] = {
                "Fx_kn": round(rx, 3),
                "Fy_kn": round(ry, 3),
                "Fz_kn": round(rz, 3),
                "Mx_knm": round(mx, 3),
                "My_knm": round(my, 3),
                "Mz_knm": round(mz, 3),
            }
            sum_rx += rx
            sum_ry += ry
            sum_rz += rz

    # Global Equilibrium Proof: Sigma F_applied + Sigma R_support == 0
    res_fx = float(total_applied[0] + sum_rx)
    res_fy = float(total_applied[1] + sum_ry)
    res_fz = float(total_applied[2] + sum_rz)
    max_res = max(abs(res_fx), abs(res_fy), abs(res_fz))

    # Member end-forces & mid-span moments
    member_forces: dict[str, dict[str, float]] = {}
    gov_col_ratio = -1.0
    gov_pu_kn = 0.0
    gov_pe1_kn = 1e12
    gov_any_ratio = -1.0
    gov_any_pu_kn = 0.0
    gov_any_pe1_kn = 1e12

    for idx_e, (m, L, T, k_loc, f_fixed_loc, dofs) in enumerate(elem_cache):
        u_e = u[dofs]
        kg_loc = local_geometric_stiffness_3d(L, axial_forces_n[idx_e]) if second_order else np.zeros((12, 12), dtype=np.float64)
        f_loc = (k_loc + kg_loc) @ (T @ u_e) + f_fixed_loc
        n_max = max(abs(float(f_loc[0])), abs(float(f_loc[6])))
        n_comp = float(f_loc[0])  # positive = compression at node i along +ex
        n_comp_avg = max(0.0, 0.5 * (float(f_loc[0]) - float(f_loc[6])))
        v_max = max(abs(float(f_loc[1])), abs(float(f_loc[2])), abs(float(f_loc[7])), abs(float(f_loc[8])))
        m_end = max(abs(float(f_loc[4])), abs(float(f_loc[5])), abs(float(f_loc[10])), abs(float(f_loc[11])))
        w_abs = abs(m.udl_z_kn_m * udl_factor)
        w_loc_perp = abs(w_abs * float(T[2, 2]))
        m_mid = abs(0.5 * (float(f_loc[4]) - float(f_loc[10])) + w_loc_perp * L * L / 8.0) if w_loc_perp > 1e-9 else 0.0
        m_max = max(m_end, m_mid)
        member_forces[m.id] = {
            "role": m.role,
            "length_m": round(L, 3),
            "N_kn": round(n_max, 2),
            "N_comp_kn": round(n_comp, 2),
            "V_kn": round(v_max, 2),
            "M_knm": round(m_max, 2),
            "M_end_knm": round(m_end, 2),
            "M_mid_knm": round(m_mid, 2),
        }
        if n_comp_avg > 1e-9:
            i_min = min(float(m.Iy_m4), float(m.Iz_m4))
            pe1 = (math.pi**2) * float(m.E_kpa) * i_min / max(L * L, 1e-12)
            ratio = n_comp_avg / max(pe1, 1e-12)
            if m.role in ("column", "pier") and ratio > gov_col_ratio:
                gov_col_ratio = ratio
                gov_pu_kn = n_comp_avg
                gov_pe1_kn = pe1
            if ratio > gov_any_ratio:
                gov_any_ratio = ratio
                gov_any_pu_kn = n_comp_avg
                gov_any_pe1_kn = pe1

    if gov_col_ratio < 0.0 and gov_any_ratio >= 0.0:
        gov_pu_kn = gov_any_pu_kn
        gov_pe1_kn = gov_any_pe1_kn

    displacements = {}
    max_lat_mm = 0.0
    max_vert_mm = 0.0
    for n in nodes:
        base = node_idx[n.id] * 6
        ux, uy, uz = float(u[base]) * 1000.0, float(u[base + 1]) * 1000.0, float(u[base + 2]) * 1000.0
        displacements[n.id] = {"ux_mm": round(ux, 3), "uy_mm": round(uy, 3), "uz_mm": round(uz, 3), "z_m": n.z}
        max_lat_mm = max(max_lat_mm, math.hypot(ux, uy))
        max_vert_mm = max(max_vert_mm, abs(uz))

    # IS 800 Cl. 4.4.2 stability summary across frame height
    min_z = min((n.z for n in nodes), default=0.0)
    max_z = max((n.z for n in nodes), default=1.0)
    h_s = max(1e-3, max_z - min_z)
    delta_u_m = max_lat_mm / 1000.0
    v_h_kn = math.hypot(float(total_applied[0]), float(total_applied[1]))
    p_storey_kn = abs(float(total_applied[2]))
    stability = compute_is800_amplification_factors(
        h_s,
        delta_u_m,
        v_h_kn,
        p_storey_kn,
        pu_kn=gov_pu_kn,
        pe1_kn=gov_pe1_kn,
    )
    if global_buckling:
        stability["lambdaCr"] = 0.99
        stability["B2"] = None
        stability["rigorous2ndOrderMandatory"] = True
        stability["nonSwayOrAmplifiedElasticAllowed"] = False

    second_order_summary = {
        "enabled": second_order,
        "timoshenko": timoshenko,
        "notionalHorizontalLoads": notional_horizontal_loads,
        "notionalHorizontalLoadKn": round(notional_total_kn, 4),
        "globalBucklingDetected": global_buckling,
        "converged": converged,
        "iterations": iterations,
        "convergenceRelNorm": rel_norm,
        **stability,
    }

    return {
        "equilibriumProof": {
            "verified": (not global_buckling) and (max_res < 1e-4),
            "maxResidualKn": round(max_res, 8),
            "residualFxKn": round(res_fx, 8),
            "residualFyKn": round(res_fy, 8),
            "residualFzKn": round(res_fz, 8),
            "totalVerticalLoadKn": round(abs(float(total_applied[2])), 2),
            "totalVerticalReactionKn": round(sum_rz, 2),
            "totalLateralLoadKn": round(math.hypot(float(total_applied[0]), float(total_applied[1])), 2),
            "totalBaseShearReactionKn": round(math.hypot(sum_rx, sum_ry), 2),
        },
        "secondOrder": second_order,
        "timoshenko": timoshenko,
        "notionalHorizontalLoads": notional_horizontal_loads,
        "notionalHorizontalLoadKn": round(notional_total_kn, 4),
        "globalBucklingDetected": global_buckling,
        "converged": converged,
        "iterations": iterations,
        "convergenceRelNorm": rel_norm,
        "stability": stability,
        "secondOrderAnalysis": second_order_summary,
        "maxLateralDispMm": round(max_lat_mm, 2),
        "maxVerticalDispMm": round(max_vert_mm, 2),
        "displacements": displacements,
        "reactions": reactions,
        "memberForces": member_forces,
    }


def _extract_steel_section_props(items: list[dict[str, Any]], name_prefix: str, default_d: float, default_bf: float) -> tuple[float, float, float, float]:
    """Return (A_m2, Iy_m4, Iz_m4, J_m4) from compiled steel I-section metadata or analytical defaults."""
    for it in items:
        name = str(it.get("name") or "")
        meta = it.get("metadata") or {}
        if name.startswith(name_prefix) and meta.get("steel_profile") == "I_SECTION":
            d = float(meta.get("depth_m") or default_d)
            bf = float(meta.get("flange_w_m") or default_bf)
            tw = float(meta.get("web_thk_m") or max(0.012, d * 0.045))
            tf = float(meta.get("flange_thk_m") or max(0.018, d * 0.075))
            hw = max(0.02, d - 2.0 * tf)
            A = 2.0 * bf * tf + hw * tw
            Iy = (bf * d**3 - (bf - tw) * hw**3) / 12.0
            Iz = (2.0 * tf * bf**3 + hw * tw**3) / 12.0
            J = (2.0 * bf * tf**3 + hw * tw**3) / 3.0
            return A, max(1e-6, Iy), max(1e-6, Iz), max(1e-7, J)
    # Analytical fallback
    d, bf = default_d, default_bf
    tw, tf = max(0.012, d * 0.045), max(0.018, d * 0.075)
    hw = max(0.02, d - 2.0 * tf)
    A = 2.0 * bf * tf + hw * tw
    Iy = (bf * d**3 - (bf - tw) * hw**3) / 12.0
    Iz = (2.0 * tf * bf**3 + hw * tw**3) / 12.0
    J = (2.0 * bf * tf**3 + hw * tw**3) / 3.0
    return A, max(1e-6, Iy), max(1e-6, Iz), max(1e-7, J)


def solve_compiled_structure(
    items: list[dict[str, Any]],
    *,
    archetype: str,
    dims: dict[str, Any],
    concrete_fck_mpa: float = 30.0,
    steel_fy_mpa: float = 350.0,
    live_load_kpa: float = 4.0,
    seismic_zone_factor: float = 0.16,
    wind_pressure_kpa: float = 1.2,
    design_code: str = "IS",
) -> dict[str, Any]:
    """Build and solve a real 3D direct stiffness model for the compiled structure across ULS & SLS combinations."""
    E_steel = STEEL_E_MPA * 1000.0  # kPa (200 GPa)
    G_steel = STEEL_G_MPA * 1000.0  # kPa
    E_conc = 5000.0 * math.sqrt(max(15.0, concrete_fck_mpa)) * 1000.0  # kPa (IS 456 Cl. 6.2.3.1)
    G_conc = E_conc / (2.0 * (1.0 + CONCRETE_NU))

    is_bridge = archetype.startswith("bridge_") or archetype in ("flyover_viaduct",)
    is_shed = archetype == "industrial_truss_shed"
    is_steel_bldg = archetype == "building_steel_frame"

    nodes: list[FrameNode] = []
    members: list[FrameMember] = []
    story_zs: list[float] = []
    story_weights: dict[int, float] = {}  # story_idx -> total seismic weight kN

    if is_bridge:
        length_m = float(dims.get("length_m") or 60.0)
        span_count = max(1, min(6, int(dims.get("span_count") or max(1, round(length_m / 30.0)))))
        span_l = length_m / span_count
        deck_w = float(dims.get("width_m") or 12.0)
        pier_h = max(3.5, float(dims.get("clearance_m") or 6.5))
        girder_d = float(dims.get("girder_depth_m") or max(1.2, round(span_l / 20.0, 2)))
        is_steel_bridge = archetype in ("bridge_i_girder", "bridge_truss")

        # Build 2-line 3D bridge analytical frame (left & right girder lines + piers + cross-diaphragms)
        y_offs = [-deck_w * 0.28, deck_w * 0.28]
        nid = 1
        top_grid: list[list[int]] = []
        for s_i in range(span_count + 1):
            x = s_i * span_l
            row_top = []
            for yi, y in enumerate(y_offs):
                base_id = nid
                nodes.append(FrameNode(base_id, x, y, 0.0, fixed=True))
                nid += 1
                top_id = nid
                nodes.append(FrameNode(top_id, x, y, pier_h, fixed=False))
                nid += 1
                row_top.append(top_id)
                # Pier / abutment vertical support column
                pier_d = 1.4 if 0 < s_i < span_count else 1.8
                A_p = math.pi * (pier_d * 0.5) ** 2
                I_p = math.pi * (pier_d**4) / 64.0
                members.append(FrameMember(f"pier_{s_i}_{yi}", base_id, top_id, "pier", E_conc, G_conc, A_p, I_p, I_p, 2.0 * I_p))
            top_grid.append(row_top)
            # Transverse pier cap / diaphragm beam connecting left & right girder lines
            members.append(FrameMember(f"cap_{s_i}", row_top[0], row_top[1], "beam", E_conc, G_conc, 1.8, 0.35, 0.35, 0.45))

        # Longitudinal girders with UDL (DL + LL per girder line)
        dl_udl = (0.35 * 25.0 + girder_d * (3.2 if is_steel_bridge else 5.2) + 2.5) * (deck_w * 0.5)
        ll_udl = max(8.0, live_load_kpa) * (deck_w * 0.5)
        if is_steel_bridge:
            A_g, Iy_g, Iz_g, J_g = _extract_steel_section_props(items, "girder_", girder_d, 0.52)
            # Scale by number of girders per half-deck
            n_half = max(1, int(dims.get("girder_count") or 4) // 2)
            A_g, Iy_g, Iz_g, J_g = A_g * n_half, Iy_g * n_half, Iz_g * n_half, J_g * n_half
            E_g, G_g = E_steel, G_steel
        else:
            A_g = deck_w * 0.5 * 0.55
            Iy_g = (deck_w * 0.5) * (girder_d**3) / 18.0
            Iz_g = Iy_g * 1.4
            J_g = Iy_g * 0.8
            E_g, G_g = E_conc, G_conc

        for s_i in range(span_count):
            for yi in range(2):
                members.append(
                    FrameMember(
                        f"girder_{s_i}_{yi}",
                        top_grid[s_i][yi],
                        top_grid[s_i + 1][yi],
                        "girder",
                        E_g,
                        G_g,
                        A_g,
                        Iy_g,
                        Iz_g,
                        J_g,
                        udl_z_kn_m=dl_udl,
                    )
                )
        story_zs = [0.0, pier_h]
        total_dl_kn = dl_udl * length_m * 2.0
        total_ll_kn = ll_udl * length_m * 2.0
        # Lateral seismic & wind nodal loads at deck level
        ah = seismic_zone_factor * 0.5 * 1.25 / 3.0  # IS 1893 / IRC:6 design horizontal seismic coeff
        vb_kn = ah * (total_dl_kn + 0.25 * total_ll_kn)
        eq_per_node = vb_kn / max(1, (span_count + 1) * 2)
        wl_per_node = (wind_pressure_kpa * (girder_d + 1.2) * length_m) / max(1, (span_count + 1) * 2)
        ll_nodal: dict[int, tuple[float, float, float, float, float, float]] = {}
        eq_nodal: dict[int, tuple[float, float, float, float, float, float]] = {}
        wl_nodal: dict[int, tuple[float, float, float, float, float, float]] = {}
        for s_i, row_top in enumerate(top_grid):
            trib_l = span_l * (0.5 if s_i in (0, span_count) else 1.0)
            for tid in row_top:
                ll_nodal[tid] = (0.0, 0.0, -ll_udl * trib_l, 0.0, 0.0, 0.0)
                eq_nodal[tid] = (eq_per_node, 0.0, 0.0, 0.0, 0.0, 0.0)
                wl_nodal[tid] = (0.0, wl_per_node, 0.0, 0.0, 0.0, 0.0)
        ll_udl_ratio = ll_udl / max(1.0, dl_udl)
    else:
        # Building (RCC or Steel Frame) or Industrial Steel Truss Shed
        floors = 1 if is_shed else max(1, min(12, int(dims.get("floors") or 4)))
        floor_h = float(dims.get("floor_height_m") or (8.0 if is_shed else 3.6))
        w = float(dims.get("width_m") or (30.0 if is_shed else 24.0))
        d = float(dims.get("depth_m") or (18.0 if is_shed else 18.0))
        bx = max(1, min(4, int(dims.get("bay_count_x") or max(2, round(w / 6.0)))))
        by = 1 if is_shed else max(1, min(3, int(dims.get("bay_count_y") or max(2, round(d / 6.0)))))
        xs = [-w * 0.5 + i * (w / bx) for i in range(bx + 1)]
        ys = [-d * 0.5 + j * (d / by) for j in range(by + 1)]
        story_zs = [f * floor_h for f in range(floors + 1)]

        # Section properties
        if is_steel_bldg or is_shed:
            A_c, Iy_c, Iz_c, J_c = _extract_steel_section_props(items, "portal_col_" if is_shed else "col_f", 0.45, 0.30)
            A_b, Iy_b, Iz_b, J_b = _extract_steel_section_props(items, "truss_tie_" if is_shed else "beam_x_f", 0.48 if not is_shed else 0.36, 0.24)
            E_m, G_m = E_steel, G_steel
            dl_kpa = 1.8 if is_shed else 6.8
        else:
            col_sz = 0.55 if floors >= 8 else (0.48 if floors >= 5 else 0.40)
            A_c = col_sz * col_sz
            Iy_c = Iz_c = (col_sz**4) / 12.0
            J_c = 0.141 * (col_sz**4)
            A_b = 0.32 * 0.52
            Iy_b = 0.32 * (0.52**3) / 12.0
            Iz_b = 0.52 * (0.32**3) / 12.0
            J_b = 0.004
            E_m, G_m = E_conc, G_conc
            dl_kpa = 8.5

        nid = 1
        grid: dict[tuple[int, int, int], int] = {}
        for f in range(floors + 1):
            for i, x in enumerate(xs):
                for j, y in enumerate(ys):
                    nodes.append(FrameNode(nid, x, y, f * floor_h, fixed=(f == 0)))
                    grid[(f, i, j)] = nid
                    nid += 1

        bay_x_l = w / bx
        bay_y_l = d / by
        for f in range(floors):
            # Columns
            for i in range(bx + 1):
                for j in range(by + 1):
                    members.append(
                        FrameMember(
                            f"col_f{f+1}_{i}_{j}",
                            grid[(f, i, j)],
                            grid[(f + 1, i, j)],
                            "column",
                            E_m,
                            G_m,
                            A_c,
                            Iy_c,
                            Iz_c,
                            J_c,
                        )
                    )
            # X beams
            for j in range(by + 1):
                trib_y = bay_y_l * (0.5 if j in (0, by) else 1.0)
                for i in range(bx):
                    members.append(
                        FrameMember(
                            f"beam_x_f{f+1}_{i}_{j}",
                            grid[(f + 1, i, j)],
                            grid[(f + 1, i + 1, j)],
                            "beam",
                            E_m,
                            G_m,
                            A_b,
                            Iy_b,
                            Iz_b,
                            J_b,
                            udl_z_kn_m=dl_kpa * trib_y * 0.5,
                        )
                    )
            # Y beams / roof trusses
            for i in range(bx + 1):
                trib_x = bay_x_l * (0.5 if i in (0, bx) else 1.0)
                for j in range(by):
                    members.append(
                        FrameMember(
                            f"beam_y_f{f+1}_{i}_{j}",
                            grid[(f + 1, i, j)],
                            grid[(f + 1, i, j + 1)],
                            "beam",
                            E_m,
                            G_m,
                            A_b,
                            Iy_b,
                            Iz_b,
                            J_b,
                            udl_z_kn_m=dl_kpa * trib_x * (1.0 if is_shed else 0.5),
                        )
                    )
            # Add diagonal braces in analytical model for steel frame & shed
            if is_steel_bldg or is_shed:
                for j in (0, by):
                    members.append(FrameMember(f"brace_f{f+1}_{j}_a", grid[(f, 0, j)], grid[(f + 1, 1, j)], "brace", E_steel, G_steel, 0.0045, 1e-5, 1e-5, 1e-5))
                    members.append(FrameMember(f"brace_f{f+1}_{j}_b", grid[(f, 1, j)], grid[(f + 1, 0, j)], "brace", E_steel, G_steel, 0.0045, 1e-5, 1e-5, 1e-5))

            story_weights[f + 1] = w * d * (dl_kpa + (0.25 if live_load_kpa <= 3.0 else 0.50) * live_load_kpa)

        # IS 1893 Cl. 7.6 / ASCE 7 Equivalent Lateral Force Seismic Distribution
        total_W = sum(story_weights.values())
        T_sec = max(0.25, 0.085 * ((floors * floor_h) ** 0.75)) if (is_steel_bldg or is_shed) else max(0.25, 0.075 * ((floors * floor_h) ** 0.75))
        Sa_g = 2.5 if T_sec <= 0.55 else min(2.5, 1.36 / T_sec)
        R_factor = 5.0 if (is_steel_bldg or not is_shed) else 4.0
        Ah = max(0.02, (seismic_zone_factor / 2.0) * (1.0 / R_factor) * Sa_g)
        V_B = Ah * total_W
        denom = sum(story_weights[f] * ((f * floor_h) ** 2) for f in range(1, floors + 1)) or 1.0

        eq_nodal = {}
        wl_nodal = {}
        n_per_floor = (bx + 1) * (by + 1)
        for f in range(1, floors + 1):
            qf = V_B * (story_weights[f] * ((f * floor_h) ** 2)) / denom
            wf = wind_pressure_kpa * d * floor_h * (0.5 if f == floors else 1.0)
            for i in range(bx + 1):
                for j in range(by + 1):
                    nid_f = grid[(f, i, j)]
                    eq_nodal[nid_f] = (qf / n_per_floor, 0.0, 0.0, 0.0, 0.0, 0.0)
                    wl_nodal[nid_f] = (wf / n_per_floor, 0.0, 0.0, 0.0, 0.0, 0.0)
        ll_udl_ratio = live_load_kpa / max(1.0, dl_kpa)

    # Solve fundamental linear load cases (DL, EQ, WL) and combine via superposition
    res_dl = solve_3d_frame(nodes, members, None, udl_factor=1.0)
    res_eq = solve_3d_frame(nodes, members, eq_nodal, udl_factor=0.0)
    res_wl = solve_3d_frame(nodes, members, wl_nodal, udl_factor=0.0)

    # Load combinations per governing code
    code_u = design_code.upper()
    if code_u == "US":
        combos = [
            ("1.2DL + 1.6LL", 1.2 + 1.6 * ll_udl_ratio, 0.0, 0.0, False),
            ("1.2DL + 1.0LL + 1.0EQ", 1.2 + 1.0 * ll_udl_ratio, 1.0, 0.0, False),
            ("0.9DL + 1.0EQ (Uplift)", 0.9, 1.0, 0.0, False),
            ("1.2DL + 1.0WL", 1.2, 0.0, 1.0, False),
            ("1.0DL + 1.0LL (SLS)", 1.0 + 1.0 * ll_udl_ratio, 0.0, 0.0, True),
        ]
        allow_drift = 0.020
    elif code_u == "EUROCODE":
        combos = [
            ("1.35DL + 1.50LL", 1.35 + 1.50 * ll_udl_ratio, 0.0, 0.0, False),
            ("1.0DL + 0.3LL + 1.0EQ", 1.0 + 0.3 * ll_udl_ratio, 1.0, 0.0, False),
            ("0.9DL + 1.5WL", 0.9, 0.0, 1.5, False),
            ("1.0DL + 1.0LL (SLS)", 1.0 + 1.0 * ll_udl_ratio, 0.0, 0.0, True),
        ]
        allow_drift = 0.005
    else:
        # Indian Standard (IS 456 / IS 800 / IS 1893 / IS 875)
        combos = [
            ("1.5(DL + LL)", 1.5 * (1.0 + ll_udl_ratio), 0.0, 0.0, False),
            ("1.2(DL + LL + EQ)", 1.2 * (1.0 + ll_udl_ratio), 1.2, 0.0, False),
            ("1.5(DL + EQ)", 1.5, 1.5, 0.0, False),
            ("0.9DL + 1.5EQ (Uplift)", 0.9, 1.5, 0.0, False),
            ("1.5(DL + WL)", 1.5, 0.0, 1.5, False),
            ("1.0(DL + LL) (SLS)", 1.0 + ll_udl_ratio, 0.0, 0.0, True),
        ]
        allow_drift = 0.004

    # Superpose envelopes across all ULS combinations
    max_col_N = 0.0
    max_col_M = 0.0
    max_col_V = 0.0
    gov_col_combo = combos[0][0]
    max_beam_M = 0.0
    max_beam_V = 0.0
    gov_beam_combo = combos[0][0]
    max_rxn_Fz = 0.0
    min_rxn_Fz = 1e9
    max_rxn_M = 0.0
    max_rxn_H = 0.0
    gov_fdn_combo = combos[0][0]
    max_drift_ratio = 0.0
    max_lat_disp_mm = 0.0
    gov_drift_combo = combos[0][0]
    sls_vert_disp_mm = round(res_dl["maxVerticalDispMm"] * (1.0 + ll_udl_ratio), 2)

    combo_summaries: list[dict[str, Any]] = []
    for cname, g_fac, eq_fac, wl_fac, is_sls in combos:
        # Compute inter-story drift for this combo
        story_disp: dict[float, float] = {}
        for nid_k, d_dl in res_dl["displacements"].items():
            d_eq = res_eq["displacements"][nid_k]
            d_wl = res_wl["displacements"][nid_k]
            ux = g_fac * d_dl["ux_mm"] + eq_fac * d_eq["ux_mm"] + wl_fac * d_wl["ux_mm"]
            uy = g_fac * d_dl["uy_mm"] + eq_fac * d_eq["uy_mm"] + wl_fac * d_wl["uy_mm"]
            lat = math.hypot(ux, uy)
            z_k = d_dl["z_m"]
            story_disp[z_k] = max(story_disp.get(z_k, 0.0), lat)
        sorted_zs = sorted(story_disp.keys())
        c_max_drift = 0.0
        for idx_z in range(1, len(sorted_zs)):
            dz_m = max(0.5, sorted_zs[idx_z] - sorted_zs[idx_z - 1])
            dd_mm = abs(story_disp[sorted_zs[idx_z]] - story_disp[sorted_zs[idx_z - 1]])
            c_max_drift = max(c_max_drift, (dd_mm / 1000.0) / dz_m)
        c_max_lat = max(story_disp.values()) if story_disp else 0.0
        if not is_sls and c_max_drift > max_drift_ratio:
            max_drift_ratio = c_max_drift
            max_lat_disp_mm = c_max_lat
            gov_drift_combo = cname

        c_col_N = 0.0
        c_beam_M = 0.0
        for mid, f_dl in res_dl["memberForces"].items():
            f_eq = res_eq["memberForces"][mid]
            f_wl = res_wl["memberForces"][mid]
            N_c = g_fac * f_dl["N_kn"] + eq_fac * f_eq["N_kn"] + wl_fac * f_wl["N_kn"]
            V_c = g_fac * f_dl["V_kn"] + eq_fac * f_eq["V_kn"] + wl_fac * f_wl["V_kn"]
            M_c = g_fac * f_dl["M_knm"] + eq_fac * f_eq["M_knm"] + wl_fac * f_wl["M_knm"]
            role = f_dl["role"]
            if role in ("column", "pier"):
                c_col_N = max(c_col_N, N_c)
                if not is_sls and N_c > max_col_N:
                    max_col_N, max_col_M, max_col_V, gov_col_combo = N_c, max(max_col_M, M_c), max(max_col_V, V_c), cname
                elif not is_sls:
                    max_col_M = max(max_col_M, M_c)
                    max_col_V = max(max_col_V, V_c)
            elif role in ("beam", "girder"):
                c_beam_M = max(c_beam_M, M_c)
                if not is_sls and M_c > max_beam_M:
                    max_beam_M, max_beam_V, gov_beam_combo = M_c, max(max_beam_V, V_c), cname
                elif not is_sls:
                    max_beam_V = max(max_beam_V, V_c)

        for rid, r_dl in res_dl["reactions"].items():
            r_eq = res_eq["reactions"][rid]
            r_wl = res_wl["reactions"][rid]
            fz = g_fac * r_dl["Fz_kn"] + eq_fac * r_eq["Fz_kn"] + wl_fac * r_wl["Fz_kn"]
            # Check uplift case where lateral load opposes gravity
            fz_min = g_fac * r_dl["Fz_kn"] - eq_fac * abs(r_eq["Fz_kn"]) - wl_fac * abs(r_wl["Fz_kn"])
            fh = math.hypot(
                g_fac * r_dl["Fx_kn"] + eq_fac * r_eq["Fx_kn"] + wl_fac * r_wl["Fx_kn"],
                g_fac * r_dl["Fy_kn"] + eq_fac * r_eq["Fy_kn"] + wl_fac * r_wl["Fy_kn"],
            )
            rm = math.hypot(
                g_fac * r_dl["Mx_knm"] + eq_fac * r_eq["Mx_knm"] + wl_fac * r_wl["Mx_knm"],
                g_fac * r_dl["My_knm"] + eq_fac * r_eq["My_knm"] + wl_fac * r_wl["My_knm"],
            )
            if not is_sls:
                if fz > max_rxn_Fz:
                    max_rxn_Fz, gov_fdn_combo = fz, cname
                min_rxn_Fz = min(min_rxn_Fz, fz_min)
                max_rxn_H = max(max_rxn_H, fh)
                max_rxn_M = max(max_rxn_M, rm)

        combo_summaries.append({
            "combination": cname,
            "limitState": "SLS" if is_sls else "ULS",
            "maxColumnAxialKn": round(c_col_N, 1),
            "maxBeamMomentKnm": round(c_beam_M, 1),
            "maxLateralDispMm": round(c_max_lat, 2),
            "maxDriftRatio": round(c_max_drift, 5),
        })

    return {
        "solver": "3D 12-DOF Euler-Bernoulli Direct Stiffness Matrix ([K]{u}={F})",
        "nodeCount": len(nodes),
        "memberCount": len(members),
        "equilibriumProof": res_dl["equilibriumProof"],
        "seismicEquilibriumProof": res_eq["equilibriumProof"],
        "driftSummary": {
            "maxLateralDispMm": round(max_lat_disp_mm, 2),
            "maxInterStoryDriftRatio": round(max_drift_ratio, 5),
            "allowableDriftRatio": allow_drift,
            "governingCombo": gov_drift_combo,
            "status": "PASS" if max_drift_ratio <= allow_drift else "FAIL",
        },
        "slsMaxVerticalDispMm": sls_vert_disp_mm,
        "envelope": {
            "maxColAxialKn": round(max_col_N, 1),
            "maxColMomentKnm": round(max_col_M, 1),
            "maxColShearKn": round(max_col_V, 1),
            "governingColCombo": gov_col_combo,
            "maxBeamMomentKnm": round(max_beam_M, 1),
            "maxBeamShearKn": round(max_beam_V, 1),
            "governingBeamCombo": gov_beam_combo,
            "maxSupportFzKn": round(max_rxn_Fz, 1),
            "minSupportFzKn": round(min_rxn_Fz if min_rxn_Fz < 1e8 else 0.0, 1),
            "maxSupportShearKn": round(max_rxn_H, 1),
            "maxSupportMomentKnm": round(max_rxn_M, 1),
            "governingFoundationCombo": gov_fdn_combo,
        },
        "loadCombinations": combo_summaries,
    }
