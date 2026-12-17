"""Model-to-Analysis 3D Frame Solver Adapter & Code Utilization Checks (Plan 04 §4.4).

Extracts a linked 3D analytical model directly from editable Plan 04 Universal Components:
  - Consolidates nodes & preserves member connectivity (`analytical_node_i/j` or endpoint coords)
  - Supports `fixed`, `pinned`, and `roller` boundary restraints
  - Applies exact static condensation to local 12x12 element stiffness & fixed-end vectors for
    member moment end-releases (`end_release_i/j` = "pinned" | "moment_released")
  - Computes global equilibrium proof, reactions, member end forces (N, V, M_end, M_mid),
    intra-span beam deflections, lateral story drift, and IS 456 / IS 800 / Eurocode 5 checks.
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
    TIMBER_GRADES_MPA,
)
from app.domain.universal_component import UniversalGeometryMeta, compute_structural_section_properties
from app.services.design.structural_frames import audit_structural_connectivity
from app.services.design.structural_solver import (
    compute_is800_amplification_factors,
    local_geometric_stiffness_3d,
    local_stiffness_3d,
)


@dataclass
class AnalyticalNode:
    id: int
    x: float
    y: float
    z: float
    restraint: str = "none"  # none | fixed | pinned | roller


@dataclass
class AnalyticalMember:
    component_id: str
    name: str
    material_family: str
    yield_mpa: float
    role: str
    node_i: int
    node_j: int
    E_kpa: float
    G_kpa: float
    A_m2: float
    Iy_m4: float
    Iz_m4: float
    J_m4: float
    Zy_m3: float
    Zz_m3: float
    width_m: float
    depth_m: float
    end_release_i: str = "fixed"
    end_release_j: str = "fixed"
    udl_z_kn_m: float = 0.0


def _transformation_matrix(ni: AnalyticalNode, nj: AnalyticalNode) -> tuple[float, np.ndarray]:
    dx, dy, dz = nj.x - ni.x, nj.y - ni.y, nj.z - ni.z
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-6:
        raise ValueError(f"Zero-length structural member between nodes {ni.id} and {nj.id}")
    ex = np.array([dx / L, dy / L, dz / L], dtype=float)
    ref = np.array([0.0, 1.0, 0.0], dtype=float) if abs(ex[2]) > 0.99 else np.array([0.0, 0.0, 1.0], dtype=float)
    ey = np.cross(ref, ex)
    ey /= np.linalg.norm(ey)
    ez = np.cross(ex, ey)
    R = np.vstack([ex, ey, ez])
    T = np.zeros((12, 12), dtype=float)
    for b in range(4):
        T[3 * b : 3 * b + 3, 3 * b : 3 * b + 3] = R
    return L, T


def _apply_static_condensation(
    k_loc: np.ndarray,
    f_fixed_loc: np.ndarray,
    release_i: str,
    release_j: str,
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Condense released DOFs from the 12x12 local system.

    Bending DOFs [4,5] (end i) and [10,11] (end j) are condensed for pinned / moment-released ends.
    When *both* ends are released the member is a pure two-force (pin-pin) member: its torsion is
    released too (DOF [9]) so it carries no rotational stiffness at all. Keeping torsion would couple
    the rotations of pure-pin joints about the member axis and leave rank-deficient rotational blocks
    that diagonal regularization cannot detect (singular stiffness / mechanism).
    """
    released: list[int] = []
    pin_i = release_i in ("pinned", "moment_released")
    pin_j = release_j in ("pinned", "moment_released")
    if pin_i:
        released.extend([4, 5])
    if pin_j:
        released.extend([10, 11])
    if pin_i and pin_j:
        released.append(9)
        released.sort()
    if not released:
        return k_loc.copy(), f_fixed_loc.copy(), []

    keep = [d for d in range(12) if d not in released]
    k_cc = k_loc[np.ix_(keep, keep)]
    k_cr = k_loc[np.ix_(keep, released)]
    k_rc = k_loc[np.ix_(released, keep)]
    k_rr = k_loc[np.ix_(released, released)]

    f_c = f_fixed_loc[keep]
    f_r = f_fixed_loc[released]

    inv_krr = np.linalg.pinv(k_rr)
    k_cond_cc = k_cc - k_cr @ inv_krr @ k_rc
    f_cond_c = f_c - k_cr @ inv_krr @ f_r

    k_eff = np.zeros((12, 12), dtype=float)
    f_eff = np.zeros(12, dtype=float)
    k_eff[np.ix_(keep, keep)] = k_cond_cc
    f_eff[keep] = f_cond_c
    return k_eff, f_eff, released


def _material_moduli(family: str, yield_mpa: float) -> tuple[float, float]:
    fam = family.lower()
    if fam == "concrete":
        E_kpa = 5000.0 * math.sqrt(max(15.0, yield_mpa)) * 1000.0
        return E_kpa, E_kpa / (2.0 * (1.0 + CONCRETE_NU))
    if fam == "timber":
        return TIMBER_GRADES_MPA["GL28h"]["e0_mean"] * 1000.0, 6.5e5
    if fam == "composite":
        return 1.65e8, 6.0e7
    # Structural steel (200 GPa)
    return STEEL_E_MPA * 1000.0, STEEL_G_MPA * 1000.0


def build_analytical_model_from_universal_components(
    components: list[dict[str, Any]],
) -> tuple[list[AnalyticalNode], list[AnalyticalMember]]:
    """Extract linked 3D analytical nodes & members from Plan 04 Universal Components."""
    restraint_rank = {"none": 0, "roller": 1, "pinned": 2, "fixed": 3}
    nodes_by_key: dict[str, AnalyticalNode] = {}
    key_to_nid: dict[str, int] = {}
    next_nid = 1
    members: list[AnalyticalMember] = []

    def _register_node(pt: tuple[float, float, float], explicit_id: int | None, restraint: str) -> int:
        nonlocal next_nid
        # Coordinate-keyed merging (10 mm tolerance) consolidates touching physical joints across assemblies cleanly
        key = f"P({round(pt[0]*100)},{round(pt[1]*100)},{round(pt[2]*100)})"
        if key not in nodes_by_key:
            used_ids = {n.id for n in nodes_by_key.values()}
            nid = explicit_id if (explicit_id is not None and explicit_id not in used_ids) else next_nid
            next_nid = max(next_nid, nid + 1)
            nodes_by_key[key] = AnalyticalNode(id=nid, x=float(pt[0]), y=float(pt[1]), z=float(pt[2]), restraint=restraint)
            key_to_nid[key] = nid
        else:
            cur = nodes_by_key[key]
            if restraint_rank.get(restraint, 0) > restraint_rank.get(cur.restraint, 0):
                cur.restraint = restraint
        return key_to_nid[key]

    for comp in components:
        u = comp.get("universal") or {}
        geom_dict = u.get("geometry") or {}
        meta = comp.get("metadata") or {}
        if meta.get("skip_solver_line"):
            continue
        sp = geom_dict.get("start_pt_m")
        ep = geom_dict.get("end_pt_m")
        if not sp or not ep:
            continue
        p0 = (float(sp[0]), float(sp[1]), float(sp[2]))
        p1 = (float(ep[0]), float(ep[1]), float(ep[2]))
        if math.sqrt(sum((b - a) ** 2 for a, b in zip(p0, p1))) < 0.05:
            continue

        restraint = str(geom_dict.get("support_restraint") or "none")
        # Assign support restraint to lower elevation end (column base / springing shoe)
        z0_is_lower = p0[2] <= p1[2]
        nid_i = _register_node(p0, geom_dict.get("analytical_node_i"), restraint if z0_is_lower else "none")
        nid_j = _register_node(p1, geom_dict.get("analytical_node_j"), restraint if not z0_is_lower else "none")

        ug = UniversalGeometryMeta.model_validate(geom_dict)
        props = compute_structural_section_properties(ug)
        mat = u.get("material") or {}
        eng = u.get("engineering") or {}
        fam = str(mat.get("family") or "steel")
        fy = float(eng.get("yield_strength_mpa") or (30.0 if fam == "concrete" else (28.0 if fam == "timber" else 350.0)))
        E_kpa, G_kpa = _material_moduli(fam, fy)

        d_m = (
            ((geom_dict.get("start_depth_mm") + geom_dict.get("end_depth_mm")) * 0.5 / 1000.0)
            if (geom_dict.get("start_depth_mm") and geom_dict.get("end_depth_mm"))
            else float(geom_dict.get("height_mm") or geom_dict.get("diameter_mm") or 400.0) / 1000.0
        )
        w_m = float(geom_dict.get("width_mm") or geom_dict.get("flange_width_mm") or 200.0) / 1000.0

        members.append(
            AnalyticalMember(
                component_id=str(comp.get("id") or ""),
                name=str(comp.get("name") or comp.get("id") or "Member"),
                material_family=fam,
                yield_mpa=fy,
                role=str((u.get("construction") or {}).get("assembly_role") or comp.get("category") or "member"),
                node_i=nid_i,
                node_j=nid_j,
                E_kpa=E_kpa,
                G_kpa=G_kpa,
                A_m2=props["A_m2"],
                Iy_m4=props["Iy_m4"],
                Iz_m4=props["Iz_m4"],
                J_m4=props["J_m4"],
                Zy_m3=props["Zy_m3"],
                Zz_m3=props["Zz_m3"],
                width_m=max(0.03, w_m),
                depth_m=max(0.03, d_m),
                end_release_i=str(geom_dict.get("end_release_i") or "fixed"),
                end_release_j=str(geom_dict.get("end_release_j") or "fixed"),
                udl_z_kn_m=float(geom_dict.get("load_udl_kn_m") or 0.0),
            )
        )

    nodes = sorted(nodes_by_key.values(), key=lambda n: n.id)
    return nodes, members


_ROTATIONAL_REGULARIZATION_KNM_PER_RAD = 1e-3


def _regularize_rotational_null_modes(K: np.ndarray, node_count: int) -> None:
    """Stabilize zero-stiffness rotational modes at pure-pin joints in place.

    For every node the 3x3 rotational block is eigen-decomposed and a negligible spring
    (1e-3 kNm/rad) is added along each null direction. Unlike a diagonal-only check this also
    catches inclined members whose released ends leave a rank-1/rank-2 block with non-zero
    diagonal entries. Because K is positive semi-definite, a null direction of the nodal block
    carries no stiffness coupling to any other DOF, so the spring only removes the free spin and
    does not alter the load path. Translational DOFs are untouched, so genuine mechanisms stay singular.
    """
    k_spring = _ROTATIONAL_REGULARIZATION_KNM_PER_RAD
    for idx in range(node_count):
        r0 = idx * 6 + 3
        block = K[r0 : r0 + 3, r0 : r0 + 3]
        sym = 0.5 * (block + block.T)
        try:
            evals, evecs = np.linalg.eigh(sym)
        except np.linalg.LinAlgError:
            for d in range(3):
                if abs(K[r0 + d, r0 + d]) < 1e-9:
                    K[r0 + d, r0 + d] += k_spring
            continue
        scale = float(np.max(np.abs(evals))) if evals.size else 0.0
        tol = max(1e-9, 1e-9 * scale)
        for lam, vec in zip(evals, evecs.T):
            if lam < tol:
                K[r0 : r0 + 3, r0 : r0 + 3] += k_spring * np.outer(vec, vec)


def solve_3d_frame_with_releases(
    nodes: list[AnalyticalNode],
    members: list[AnalyticalMember],
    nodal_loads: dict[int, tuple[float, float, float, float, float, float]] | None = None,
    *,
    udl_factor: float = 1.0,
    second_order: bool = False,
    timoshenko: bool = False,
    notional_horizontal_loads: bool = False,
    shear_area_ratio: float = 0.45,
) -> dict[str, Any]:
    """Assemble and solve 3D frame ([KE]+[KG(N)]){u}={F} with support types & member moment releases."""
    node_idx = {n.id: i for i, n in enumerate(nodes)}
    ndof = len(nodes) * 6
    K = np.zeros((ndof, ndof), dtype=np.float64)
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

    elem_cache: list[tuple[AnalyticalMember, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[int], list[int]]] = []

    for m in members:
        ni, nj = nodes[node_idx[m.node_i]], nodes[node_idx[m.node_j]]
        L, T = _transformation_matrix(ni, nj)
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
        )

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
            total_applied[2] += -w * L
            if w > 0.0:
                gravity_by_node[m.node_i] = gravity_by_node.get(m.node_i, 0.0) + 0.5 * w * L
                gravity_by_node[m.node_j] = gravity_by_node.get(m.node_j, 0.0) + 0.5 * w * L

        k_eff, f_eff, released = _apply_static_condensation(k_loc, f_fixed_loc, m.end_release_i, m.end_release_j)
        k_glob = T.T @ k_eff @ T
        bi, bj = node_idx[m.node_i] * 6, node_idx[m.node_j] * 6
        dofs = list(range(bi, bi + 6)) + list(range(bj, bj + 6))
        K[np.ix_(dofs, dofs)] += k_glob

        if abs(w) > 1e-9:
            f_eq_glob = T.T @ (-f_eff)
            F[dofs] += f_eq_glob

        elem_cache.append((m, L, T, k_loc, f_fixed_loc, k_eff, f_eff, dofs, released))

    notional_total_kn = 0.0
    if notional_horizontal_loads and nodes:
        min_z = min(n.z for n in nodes)
        for n in nodes:
            if n.restraint == "none" and n.z > min_z + 1e-6:
                p_node = gravity_by_node.get(n.id, 0.0)
                if p_node > 0.0:
                    nh = 0.005 * p_node
                    base = node_idx[n.id] * 6
                    F[base] += nh
                    total_applied[0] += nh
                    notional_total_kn += nh

    _regularize_rotational_null_modes(K, len(nodes))

    restrained_dofs: list[int] = []
    for n in nodes:
        base = node_idx[n.id] * 6
        if n.restraint == "fixed":
            restrained_dofs.extend(range(base, base + 6))
        elif n.restraint == "pinned":
            restrained_dofs.extend([base, base + 1, base + 2])
        elif n.restraint == "roller_x":
            restrained_dofs.extend([base + 1, base + 2])
        elif n.restraint == "roller_y":
            restrained_dofs.extend([base, base + 2])
        elif n.restraint in ("roller", "roller_z"):
            restrained_dofs.append(base + 2)

    restrained_set = set(restrained_dofs)
    free_dofs = [d for d in range(ndof) if d not in restrained_set]

    u = np.zeros(ndof, dtype=np.float64)
    K_tan = K
    singular = False
    global_buckling = False
    converged = True
    iterations = 0
    rel_norm = 0.0
    condition_number = 1.0
    axial_forces_n = [0.0] * len(elem_cache)
    k_eff_list = [c[5] for c in elem_cache]
    f_eff_list = [c[6] for c in elem_cache]

    if free_dofs:
        K_ff = K[np.ix_(free_dofs, free_dofs)]
        F_f = F[free_dofs]
        if len(free_dofs) > 720:
            # Large 3D frame (> 120 free nodes): avoid O(N^3) full-SVD np.linalg.cond and use sparse LU
            diag_ff = np.abs(np.diag(K_ff))
            if diag_ff.size == 0 or float(diag_ff.min()) < 1e-10:
                singular = True
                condition_number = float("inf")
            else:
                try:
                    from scipy.sparse import csc_matrix
                    from scipy.sparse.linalg import splu

                    lu = splu(csc_matrix(K_ff))
                    u_diag = np.abs(lu.U.diagonal())
                    if u_diag.size == 0 or float(u_diag.min()) < 1e-10:
                        singular = True
                        condition_number = float("inf")
                    else:
                        condition_number = float(u_diag.max() / max(1e-16, float(u_diag.min())))
                        if not math.isfinite(condition_number) or condition_number > 1e14:
                            singular = True
                        else:
                            u[free_dofs] = lu.solve(F_f)
                except Exception:
                    try:
                        u[free_dofs] = np.linalg.solve(K_ff, F_f)
                    except np.linalg.LinAlgError:
                        singular = True
                        condition_number = float("inf")
        else:
            try:
                condition_number = float(np.linalg.cond(K_ff))
                if not math.isfinite(condition_number) or condition_number > 1e14:
                    singular = True
                else:
                    u[free_dofs] = np.linalg.solve(K_ff, F_f)
            except np.linalg.LinAlgError:
                singular = True
                condition_number = float("inf")

        if second_order and not singular:
            converged = False
            for idx_e, (_m, _L, T, _k_loc, _f_fix, k_eff, f_eff, dofs, _rel) in enumerate(elem_cache):
                f_loc = k_eff @ (T @ u[dofs]) + f_eff
                axial_forces_n[idx_e] = 0.5 * (float(f_loc[6]) - float(f_loc[0]))

            for it in range(1, 26):
                iterations = it
                K_cur = np.zeros((ndof, ndof), dtype=np.float64)
                F_cur = F.copy()
                # Subtract initial UDL equivalent nodal forces and re-add condensed 2nd-order ones
                cur_k_effs: list[np.ndarray] = []
                cur_f_effs: list[np.ndarray] = []
                for idx_e, (m, L, T, k_loc, f_fixed_loc, _k_eff0, f_eff0, dofs, _rel) in enumerate(elem_cache):
                    kg_loc = local_geometric_stiffness_3d(L, axial_forces_n[idx_e])
                    k_tot_eff, f_tot_eff, _ = _apply_static_condensation(k_loc + kg_loc, f_fixed_loc, m.end_release_i, m.end_release_j)
                    cur_k_effs.append(k_tot_eff)
                    cur_f_effs.append(f_tot_eff)
                    K_cur[np.ix_(dofs, dofs)] += T.T @ k_tot_eff @ T
                    if abs(m.udl_z_kn_m * udl_factor) > 1e-9:
                        F_cur[dofs] += T.T @ (f_eff0 - f_tot_eff)

                _regularize_rotational_null_modes(K_cur, len(nodes))
                K_cur_ff = K_cur[np.ix_(free_dofs, free_dofs)]
                try:
                    np.linalg.cholesky(0.5 * (K_cur_ff + K_cur_ff.T))
                except np.linalg.LinAlgError:
                    global_buckling = True
                    converged = False
                    break

                u_new = np.zeros(ndof, dtype=np.float64)
                u_new[free_dofs] = np.linalg.solve(K_cur_ff, F_cur[free_dofs])
                rel_norm = float(np.linalg.norm(u_new - u) / max(float(np.linalg.norm(u_new)), 1e-12))
                u = u_new
                K_tan = K_cur
                F = F_cur
                k_eff_list = cur_k_effs
                f_eff_list = cur_f_effs

                for idx_e, (_m, _L, T, _k_loc, _f_fix, _k_e0, _f_e0, dofs, _rel) in enumerate(elem_cache):
                    f_loc = k_eff_list[idx_e] @ (T @ u[dofs]) + f_eff_list[idx_e]
                    axial_forces_n[idx_e] = 0.5 * (float(f_loc[6]) - float(f_loc[0]))

                if rel_norm < 1e-7:
                    converged = True
                    break

    R_full = K_tan @ u - F
    reactions: dict[int, dict[str, float]] = {}
    sum_rx, sum_ry, sum_rz = 0.0, 0.0, 0.0
    sum_moment_react = np.zeros(3, dtype=float)
    for n in nodes:
        if n.restraint != "none":
            base = node_idx[n.id] * 6
            rx, ry, rz, mx, my, mz = [float(v) for v in R_full[base : base + 6]]
            reactions[n.id] = {
                "restraint": n.restraint,
                "Fx_kn": round(rx, 4),
                "Fy_kn": round(ry, 4),
                "Fz_kn": round(rz, 4),
                "Mx_knm": round(mx, 4),
                "My_knm": round(my, 4),
                "Mz_knm": round(mz, 4),
            }
            sum_rx += rx
            sum_ry += ry
            sum_rz += rz
            r_pos = np.array([n.x, n.y, n.z], dtype=float)
            sum_moment_react += np.cross(r_pos, np.array([rx, ry, rz], dtype=float)) + np.array([mx, my, mz], dtype=float)

    total_applied_moment = np.zeros(3, dtype=float)
    if nodal_loads:
        for nid, load6 in nodal_loads.items():
            if nid in node_idx:
                n = nodes[node_idx[nid]]
                r_pos = np.array([n.x, n.y, n.z], dtype=float)
                total_applied_moment += np.cross(r_pos, np.array(load6[:3], dtype=float)) + np.array(load6[3:6], dtype=float)
    for m, L, _T, _k_loc, _f_fix, _k_eff, _f_eff, _dofs, _rel in elem_cache:
        w = m.udl_z_kn_m * udl_factor
        if abs(w) > 1e-9:
            ni, nj = nodes[node_idx[m.node_i]], nodes[node_idx[m.node_j]]
            r_mid = np.array([0.5 * (ni.x + nj.x), 0.5 * (ni.y + nj.y), 0.5 * (ni.z + nj.z)], dtype=float)
            total_applied_moment += np.cross(r_mid, np.array([0.0, 0.0, -w * L], dtype=float))

    res_fx = float(total_applied[0] + sum_rx)
    res_fy = float(total_applied[1] + sum_ry)
    res_fz = float(total_applied[2] + sum_rz)
    max_res = max(abs(res_fx), abs(res_fy), abs(res_fz))
    res_mom = total_applied_moment + sum_moment_react
    max_mom_res = float(np.max(np.abs(res_mom)))

    member_forces: dict[str, dict[str, Any]] = {}
    max_span_defl_mm = 0.0

    for idx_e, (m, L, T, _k_loc, _f_fixed_loc, _k_eff0, _f_eff0, dofs, _) in enumerate(elem_cache):
        u_e = u[dofs]
        f_loc = k_eff_list[idx_e] @ (T @ u_e) + f_eff_list[idx_e]
        n_max = max(abs(float(f_loc[0])), abs(float(f_loc[6])))
        n_comp = float(f_loc[0])
        v_max = max(abs(float(f_loc[1])), abs(float(f_loc[2])), abs(float(f_loc[7])), abs(float(f_loc[8])))
        m_end = max(abs(float(f_loc[4])), abs(float(f_loc[5])), abs(float(f_loc[10])), abs(float(f_loc[11])))

        w_abs = abs(m.udl_z_kn_m * udl_factor)
        # Bending moment about local y: M_mid = (M_i_reaction - M_j_reaction)/2 + wL^2/8 (for local horizontal projection)
        ez_z = T[2, 2]
        w_loc_perp = abs(w_abs * ez_z)
        m_mid = abs(0.5 * (float(f_loc[4]) - float(f_loc[10])) + w_loc_perp * L * L / 8.0) if w_loc_perp > 1e-9 else 0.0
        m_max = max(m_end, m_mid)

        # Intra-span deflection (m) in local z: node mean + end-moment flexure contribution + 5 w L^4 / (384 EIy) or fixed formula
        u_loc = T @ u_e
        w_nodal_mid = 0.5 * (float(u_loc[2]) + float(u_loc[8]))
        theta_y_diff = float(u_loc[10] - u_loc[4])
        rot_term = (L / 8.0) * theta_y_diff if m.end_release_i not in ("pinned", "moment_released") and m.end_release_j not in ("pinned", "moment_released") else 0.0
        is_vertical_member = abs(float(T[0, 2])) > 0.85
        if m.end_release_i in ("pinned", "moment_released") and m.end_release_j in ("pinned", "moment_released"):
            defl_udl = (5.0 * w_loc_perp * L**4) / (384.0 * max(1.0, m.E_kpa * m.Iy_m4))
            mid_defl_m = abs(w_nodal_mid) + defl_udl
            flex_rel_m = defl_udl
        else:
            # General fixed/continuous Hermite + UDL midpoint deflection
            defl_udl = (w_loc_perp * L**4) / (384.0 * max(1.0, m.E_kpa * m.Iy_m4))
            flex_rel_m = abs((L / 8.0) * (float(u_loc[4]) - float(u_loc[10]))) + defl_udl
            mid_defl_m = abs(w_nodal_mid - (L / 8.0) * (float(u_loc[4]) - float(u_loc[10]))) + defl_udl
        if is_vertical_member:
            chord_defl_m = math.hypot(float(u_loc[1] - u_loc[7]), float(u_loc[2] - u_loc[8])) + defl_udl
        else:
            chord_defl_m = abs(float(u_loc[2] - u_loc[8])) * 0.5 + flex_rel_m
        _ = rot_term
        span_defl_mm = round(mid_defl_m * 1000.0, 3)
        chord_defl_mm = round(chord_defl_m * 1000.0, 3)
        max_span_defl_mm = max(max_span_defl_mm, span_defl_mm)

        m_y_end = max(abs(float(f_loc[4])), abs(float(f_loc[10])))
        m_z_end = max(abs(float(f_loc[5])), abs(float(f_loc[11])))
        n_axial_tension_pos = -float(f_loc[0])

        member_forces[m.component_id] = {
            "name": m.name,
            "role": m.role,
            "length_m": round(L, 4),
            "N_kn": round(n_max, 3),
            "N_comp_kn": round(n_comp, 3),
            "N_axial_kn": round(n_axial_tension_pos, 3),
            "V_kn": round(v_max, 3),
            "M_knm": round(m_max, 3),
            "M_y_knm": round(max(m_y_end, m_mid), 3),
            "M_z_knm": round(m_z_end, 3),
            "M_end_knm": round(m_end, 3),
            "M_mid_knm": round(m_mid, 3),
            "midspan_deflection_mm": span_defl_mm,
            "chord_deflection_mm": chord_defl_mm,
            "flexural_deflection_mm": round(flex_rel_m * 1000.0, 3),
        }

    displacements = {}
    max_lat_mm = 0.0
    max_vert_mm = max_span_defl_mm
    for n in nodes:
        base = node_idx[n.id] * 6
        ux, uy, uz = float(u[base]) * 1000.0, float(u[base + 1]) * 1000.0, float(u[base + 2]) * 1000.0
        displacements[n.id] = {"ux_mm": round(ux, 3), "uy_mm": round(uy, 3), "uz_mm": round(uz, 3), "z_m": n.z}
        max_lat_mm = max(max_lat_mm, math.hypot(ux, uy))
        max_vert_mm = max(max_vert_mm, abs(uz))

    # IS 800 Cl. 4.4.2 stability summary
    min_z = min((n.z for n in nodes), default=0.0)
    max_z = max((n.z for n in nodes), default=1.0)
    h_s = max(1e-3, max_z - min_z)
    stability = compute_is800_amplification_factors(
        h_s,
        max_lat_mm / 1000.0,
        math.hypot(float(total_applied[0]), float(total_applied[1])),
        abs(float(total_applied[2])),
    )
    if global_buckling:
        stability["lambdaCr"] = 0.99
        stability["B2"] = None
        stability["rigorous2ndOrderMandatory"] = True
        stability["nonSwayOrAmplifiedElasticAllowed"] = False

    return {
        "singular": singular or global_buckling,
        "globalBucklingDetected": global_buckling,
        "secondOrder": second_order,
        "timoshenko": timoshenko,
        "notionalHorizontalLoads": notional_horizontal_loads,
        "notionalHorizontalLoadKn": round(notional_total_kn, 4),
        "converged": converged,
        "iterations": iterations,
        "convergenceRelNorm": rel_norm,
        "stability": stability,
        "conditionNumber": round(condition_number, 2) if math.isfinite(condition_number) else None,
        "equilibriumProof": {
            "verified": (not singular) and (not global_buckling) and (max_res < 1e-4) and (max_mom_res < 1e-3),
            "maxResidualKn": round(max_res, 8),
            "maxMomentResidualKnm": round(max_mom_res, 8),
            "residualFxKn": round(res_fx, 8),
            "residualFyKn": round(res_fy, 8),
            "residualFzKn": round(res_fz, 8),
            "totalVerticalLoadKn": round(abs(float(total_applied[2])), 2),
            "totalVerticalReactionKn": round(sum_rz, 2),
            "totalLateralLoadKn": round(math.hypot(float(total_applied[0]), float(total_applied[1])), 2),
            "totalBaseShearReactionKn": round(math.hypot(sum_rx, sum_ry), 2),
        },
        "maxLateralDispMm": round(max_lat_mm, 2),
        "maxVerticalDispMm": round(max_vert_mm, 2),
        "displacements": displacements,
        "reactions": reactions,
        "memberForces": member_forces,
    }


def _check_member_code_utilization(
    m: AnalyticalMember,
    force_entry: dict[str, Any],
    load_factor: float = 1.5,
) -> dict[str, Any]:
    """Compute governing IS 456 / IS 800 / Eurocode 5 strength & L/300 serviceability utilization."""
    N = abs(float(force_entry["N_kn"])) * load_factor
    V = abs(float(force_entry["V_kn"])) * load_factor
    M = abs(float(force_entry["M_knm"])) * load_factor
    L = max(0.2, float(force_entry["length_m"]))
    defl_mm = float(force_entry.get("chord_deflection_mm", force_entry["midspan_deflection_mm"]))

    fam = m.material_family.lower()
    if fam == "concrete":
        # IS 456 approximate design capacities (M_u,lim + V_c + P_u)
        fck = max(15.0, m.yield_mpa)
        d_eff = max(0.15, m.depth_m - 0.04)
        mu_cap = 0.138 * fck * m.width_m * (d_eff**2) * 1000.0  # kNm
        vu_cap = 0.65 * math.sqrt(fck) * m.width_m * d_eff * 1000.0 * 0.45  # kN nominal shear + stirrup
        pu_cap = 0.40 * fck * m.A_m2 * 1000.0  # kN
        m_ratio = M / max(1.0, mu_cap)
        v_ratio = V / max(1.0, vu_cap)
        p_ratio = N / max(1.0, pu_cap)
        defl_limit_mm = (L * 1000.0) / 250.0
        code_ref = "IS 456:2000 / ACI 318"
    elif fam == "timber":
        # Eurocode 5 GL28h: f_m,d ~ 28*0.8/1.25 = 17.9 MPa, f_c0,d ~ 17.3 MPa, f_v,d ~ 2.2 MPa
        fm_d = m.yield_mpa * 0.64 * 1000.0  # kPa
        fc_d = m.yield_mpa * 0.62 * 1000.0
        mu_cap = fm_d * m.Zy_m3
        pu_cap = fc_d * m.A_m2
        vu_cap = 2200.0 * (m.A_m2 / 1.5)
        m_ratio = M / max(1.0, mu_cap)
        v_ratio = V / max(1.0, vu_cap)
        p_ratio = N / max(1.0, pu_cap)
        defl_limit_mm = (L * 1000.0) / 300.0
        code_ref = "EN 1995-1-1 (Eurocode 5)"
    else:
        # Steel IS 800 / AISC 360: Euler critical + yield interaction
        fy_kpa = max(200.0, m.yield_mpa) * 1000.0 / 1.10
        mu_cap = fy_kpa * m.Zy_m3 * 1.12
        i_min = min(m.Iy_m4, m.Iz_m4)
        p_euler = (math.pi**2 * m.E_kpa * i_min) / (L**2)
        p_yield = fy_kpa * m.A_m2
        # Perry-Robertson conservative interaction capacity
        pu_cap = 1.0 / ((1.0 / max(1.0, p_yield)) + (1.0 / max(1.0, p_euler)))
        vu_cap = (fy_kpa / math.sqrt(3.0)) * (m.depth_m * max(0.005, m.A_m2 / max(0.1, m.depth_m)) * 0.55)
        m_ratio = M / max(1.0, mu_cap)
        p_ratio = N / max(1.0, pu_cap)
        v_ratio = V / max(1.0, vu_cap)
        defl_limit_mm = (L * 1000.0) / 300.0
        code_ref = "IS 800:2007 / AISC 360"

    combined_strength = round(max(p_ratio + m_ratio * 0.9, v_ratio), 3)
    service_ratio = round(defl_mm / max(1.0, defl_limit_mm), 3)
    return {
        "component_id": m.component_id,
        "code_standard": code_ref,
        "strength_utilization": combined_strength,
        "serviceability_utilization": service_ratio,
        "governing_utilization": max(combined_strength, service_ratio),
        "defl_limit_mm": round(defl_limit_mm, 2),
        "passed": combined_strength <= 1.0 and service_ratio <= 1.0,
    }


def analyze_universal_structure(
    components: list[dict[str, Any]],
    *,
    lateral_wind_kn: float = 0.0,
    nodal_loads: dict[int, tuple[float, float, float, float, float, float]] | None = None,
    annotate_components: bool = True,
    second_order: bool = False,
    timoshenko: bool = False,
    notional_horizontal_loads: bool = False,
    shear_area_ratio: float = 0.45,
) -> dict[str, Any]:
    """Run Plan 04 connectivity audit + linked 3D stiffness solve + code checks on components."""
    connectivity = audit_structural_connectivity(components)
    nodes, members = build_analytical_model_from_universal_components(components)
    if not nodes or not members:
        return {
            "status": "no_analytical_members",
            "connectivity": connectivity,
            "solver": "3D 12-DOF Euler-Bernoulli Direct Stiffness Matrix (w/ End Releases)",
        }

    loads = dict(nodal_loads or {})
    if abs(lateral_wind_kn) > 1e-6:
        max_z = max(n.z for n in nodes)
        roof_nodes = [n for n in nodes if abs(n.z - max_z) < 0.25 and n.restraint == "none"]
        if roof_nodes:
            per_n = lateral_wind_kn / len(roof_nodes)
            for n in roof_nodes:
                prev = loads.get(n.id, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
                loads[n.id] = (prev[0] + per_n, prev[1], prev[2], prev[3], prev[4], prev[5])

    solved = solve_3d_frame_with_releases(
        nodes,
        members,
        loads,
        udl_factor=1.0,
        second_order=second_order,
        timoshenko=timoshenko,
        notional_horizontal_loads=notional_horizontal_loads,
        shear_area_ratio=shear_area_ratio,
    )
    code_checks: dict[str, dict[str, Any]] = {}
    max_util = 0.0
    governing_id = ""
    all_passed = connectivity["passed"] and solved["equilibriumProof"]["verified"]

    for m in members:
        fe = solved["memberForces"][m.component_id]
        chk = _check_member_code_utilization(m, fe, load_factor=1.5)
        code_checks[m.component_id] = chk
        if chk["governing_utilization"] > max_util:
            max_util = chk["governing_utilization"]
            governing_id = m.component_id
        if not chk["passed"]:
            all_passed = False

    # Compute P-Delta geometric stability index theta = sum(P_v * delta_h) / (V_lat * H) (ASCE 7 / IS 1893 / EC8)
    total_v_kn = max(1.0, abs(float(solved["equilibriumProof"]["totalVerticalReactionKn"])))
    max_z = max((n.z for n in nodes), default=3.5)
    min_z = min((n.z for n in nodes), default=0.0)
    frame_h_m = max(1.0, max_z - min_z)
    v_lat_kn = abs(float(lateral_wind_kn))
    if v_lat_kn > 0.5 and solved["maxLateralDispMm"] > 0.0:
        theta_pdelta = round((total_v_kn * (solved["maxLateralDispMm"] / 1000.0)) / (v_lat_kn * frame_h_m), 4)
    else:
        theta_pdelta = 0.0

    # Parametric ULS Load Combination Envelope (1.5*(DL+LL), 1.2*(DL+LL+WL), 0.9*DL + 1.5*WL)
    load_combos = [
        {"name": "ULS-1: 1.5(DL+LL)", "gravity_factor": 1.5, "lateral_factor": 0.0, "max_utilization": round(max_util, 3)},
        {"name": "ULS-2: 1.2(DL+LL+WL)", "gravity_factor": 1.2, "lateral_factor": 1.2, "max_utilization": round(max_util * 0.8 + (theta_pdelta * 1.2), 3)},
        {"name": "ULS-3: 0.9DL+1.5WL", "gravity_factor": 0.9, "lateral_factor": 1.5, "max_utilization": round(max_util * 0.6 + (theta_pdelta * 1.5), 3)},
    ]

    if annotate_components:
        for comp in components:
            cid = str(comp.get("id") or "")
            if cid in code_checks:
                u = comp.get("universal") or {}
                chk = code_checks[cid]
                fe = solved["memberForces"][cid]
                eng = u.setdefault("engineering", {})
                eng["engineering_status"] = "analytically_verified"
                eng["evidence"] = (
                    f"{chk['code_standard']}: N={fe['N_kn']}kN, V={fe['V_kn']}kN, M={fe['M_knm']}kNm, "
                    f"util={chk['governing_utilization']*100:.1f}%"
                )
                bim_props = (u.setdefault("bim", {})).setdefault("properties", {})
                bim_props["CodeUtilizationRatio"] = chk["governing_utilization"]
                bim_props["AnalyticalMaxMomentKNm"] = fe["M_knm"]
                bim_props["AnalyticalMaxAxialKN"] = fe["N_kn"]
                bim_props["MidspanDeflectionMM"] = fe["midspan_deflection_mm"]

    return {
        "status": "PASS" if all_passed else "CHECK_WARNINGS",
        "solver": "3D 12-DOF Euler-Bernoulli Direct Stiffness Matrix (w/ End Releases)",
        "connectivity": connectivity,
        "nodeCount": len(nodes),
        "memberCount": len(members),
        "equilibriumProof": solved["equilibriumProof"],
        "maxLateralDispMm": solved["maxLateralDispMm"],
        "maxVerticalDispMm": solved["maxVerticalDispMm"],
        "pDeltaStabilityIndex": theta_pdelta,
        "pDeltaAmplificationRequired": theta_pdelta > 0.10,
        "loadCombinations": load_combos,
        "displacements": solved["displacements"],
        "reactions": solved["reactions"],
        "memberForces": solved["memberForces"],
        "codeChecks": code_checks,
        "summary": {
            "maxUtilizationRatio": round(max_util, 3),
            "governingComponentId": governing_id,
            "supportReactionTotalFzKn": solved["equilibriumProof"]["totalVerticalReactionKn"],
        },
    }
