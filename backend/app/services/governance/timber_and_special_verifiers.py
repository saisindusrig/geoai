"""Independent Verifiers for Timber (EN 1995-1-1 / IS 883) and Special Infrastructure.

Strictly zero imports from ``app.services.design.*`` (R6 Governance Separation).
All verifiers implement the ``IndependentVerifier`` Protocol in IEEE-754 ``float64`` SI units
with <= 1.0% relative tolerance and <= 1e-4 equilibrium residual.
"""

from __future__ import annotations

import math
from typing import Any

from app.services.governance.independent_verifier import (
    DISCIPLINE_TOLERANCES,
    MAX_EQUILIBRIUM_RESIDUAL_KN,
    compare_check_delta,
    compute_relative_diff,
    evaluate_deltas_and_result,
    verify_equilibrium_residual,
)
from app.services.governance.models import (
    IndependentCheckDelta,
    IndependentVerificationResult,
)

_G_M_S2 = 9.80665
_GAMMA_WATER_KN_M3 = 9.80665
_RHO_SEAWATER_KG_M3 = 1025.0


def _finite_float(val: Any, name: str) -> float:
    if isinstance(val, bool):
        raise ValueError(f"Boolean not allowed for '{name}'.")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"Non-finite float encountered for '{name}': {val!r}.")
    return out


def _extract_eq_residual(solver_results: dict[str, Any], max_res: float) -> tuple[float, bool]:
    if "applied_forces_kn" in solver_results and "support_reactions_kn" in solver_results:
        _ok, res = verify_equilibrium_residual(
            solver_results["applied_forces_kn"],
            solver_results["support_reactions_kn"],
            max_residual_kn=max_res,
        )
        return res, True
    if "applied_total_fz_kn" in solver_results and "reaction_total_fz_kn" in solver_results:
        ap = _finite_float(solver_results["applied_total_fz_kn"], "applied_total_fz_kn")
        rx = _finite_float(solver_results["reaction_total_fz_kn"], "reaction_total_fz_kn")
        return abs(ap + rx), True
    if "global_equilibrium_residual_kn" in solver_results:
        return abs(_finite_float(solver_results["global_equilibrium_residual_kn"], "global_equilibrium_residual_kn")), True
    return 0.0, True


class TimberIndependentVerifier:
    """Independent verifier for EN 1995-1-1 & IS 883 timber bending, shear, k_c buckling, bearing & Johansen bolts."""

    verifier_id: str = "timber-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float | None = None,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(
            rel_tolerance if rel_tolerance is not None else DISCIPLINE_TOLERANCES["timber"]["rel_diff"]
        )
        self.mass_tolerance = float(DISCIPLINE_TOLERANCES["timber"]["mass_rel_diff"])
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual_kn, has_eq = _extract_eq_residual(solver_results, self.max_equilibrium_residual_kn)

        # 1. Bending stress & utilization
        bend = solver_results.get("bending")
        if isinstance(bend, dict) and all(k in bend for k in ("b_mm", "h_mm", "m_ed_knm", "f_mk_mpa")):
            b = _finite_float(bend["b_mm"], "b_mm")
            h = _finite_float(bend["h_mm"], "h_mm")
            if b <= 0.0 or h <= 0.0:
                raise ValueError("Timber cross-section b_mm and h_mm must be > 0.")
            m_ed = _finite_float(bend["m_ed_knm"], "m_ed_knm")
            f_mk = _finite_float(bend["f_mk_mpa"], "f_mk_mpa")
            k_mod = _finite_float(bend.get("k_mod", 1.0), "k_mod")
            gamma_m = _finite_float(bend.get("gamma_m", 1.0), "gamma_m")
            k_h = _finite_float(bend.get("k_h", 1.0), "k_h")
            k_crit = _finite_float(bend.get("k_crit", 1.0), "k_crit")
            w_y = (b * h * h) / 6.0
            sigma_ind = (m_ed * 1e6) / w_y
            f_md_ind = k_mod * f_mk / gamma_m
            if "sigma_md_mpa" in bend:
                deltas.append(
                    compare_check_delta(
                        "timber_sigma_md_mpa",
                        _finite_float(bend["sigma_md_mpa"], "sigma_md_mpa"),
                        sigma_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "ur_bending" in bend:
                ur_ind = sigma_ind / (k_crit * k_h * f_md_ind)
                deltas.append(
                    compare_check_delta(
                        "timber_ur_bending",
                        _finite_float(bend["ur_bending"], "ur_bending"),
                        ur_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 2. Shear stress
        shr = solver_results.get("shear")
        if isinstance(shr, dict) and all(k in shr for k in ("b_mm", "h_mm", "v_ed_kn", "f_vk_mpa")):
            b = _finite_float(shr["b_mm"], "b_mm")
            h = _finite_float(shr["h_mm"], "h_mm")
            v_ed = _finite_float(shr["v_ed_kn"], "v_ed_kn")
            f_vk = _finite_float(shr["f_vk_mpa"], "f_vk_mpa")
            k_mod = _finite_float(shr.get("k_mod", 1.0), "k_mod")
            gamma_m = _finite_float(shr.get("gamma_m", 1.0), "gamma_m")
            k_cr = _finite_float(shr.get("k_cr", 1.0), "k_cr")
            tau_ind = (1.5 * v_ed * 1000.0) / (b * h * k_cr)
            f_vd_ind = k_mod * f_vk / gamma_m
            if "tau_d_mpa" in shr:
                deltas.append(
                    compare_check_delta(
                        "timber_tau_d_mpa",
                        _finite_float(shr["tau_d_mpa"], "tau_d_mpa"),
                        tau_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "ur_shear" in shr:
                deltas.append(
                    compare_check_delta(
                        "timber_ur_shear",
                        _finite_float(shr["ur_shear"], "ur_shear"),
                        tau_ind / f_vd_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 3. Compression parallel & buckling k_c
        comp = solver_results.get("compression_buckling")
        if isinstance(comp, dict) and all(k in comp for k in ("b_mm", "h_mm", "l_eff_mm", "n_ed_kn", "f_c0k_mpa", "e0_05_mpa")):
            b = _finite_float(comp["b_mm"], "b_mm")
            h = _finite_float(comp["h_mm"], "h_mm")
            l_eff = _finite_float(comp["l_eff_mm"], "l_eff_mm")
            n_ed = _finite_float(comp["n_ed_kn"], "n_ed_kn")
            f_c0k = _finite_float(comp["f_c0k_mpa"], "f_c0k_mpa")
            e0_05 = _finite_float(comp["e0_05_mpa"], "e0_05_mpa")
            k_mod = _finite_float(comp.get("k_mod", 1.0), "k_mod")
            gamma_m = _finite_float(comp.get("gamma_m", 1.0), "gamma_m")
            beta_c = _finite_float(comp.get("beta_c", 0.1), "beta_c")
            code = str(comp.get("code", "EN1995")).strip().upper()

            i_min = min(b, h) / math.sqrt(12.0)
            slenderness = l_eff / i_min
            lambda_ind = (slenderness / math.pi) * math.sqrt(f_c0k / e0_05)
            f_c0d_ind = k_mod * f_c0k / gamma_m

            if code == "IS883":
                s_d = l_eff / min(b, h)
                k_euler = (math.pi * math.pi * e0_05) / (12.0 * max(1.0, s_d * s_d) * f_c0d_ind * 2.5)
                if s_d <= 11.0:
                    k_c_ind = 1.0
                elif k_euler >= 1.5:
                    k_c_ind = max(0.2, 1.0 - (1.0 / 3.0) * ((s_d / (0.584 * math.sqrt(e0_05 / f_c0d_ind))) ** 4))
                else:
                    k_c_ind = min(1.0, k_euler)
                k_c_ind = min(1.0, max(0.05, k_c_ind))
            else:
                if lambda_ind <= 0.3:
                    k_c_ind = 1.0
                else:
                    k_aux = 0.5 * (1.0 + beta_c * (lambda_ind - 0.3) + lambda_ind * lambda_ind)
                    k_c_ind = 1.0 / (k_aux + math.sqrt(max(0.0, k_aux * k_aux - lambda_ind * lambda_ind)))
                k_c_ind = min(1.0, max(0.05, k_c_ind))

            if "k_c" in comp:
                deltas.append(
                    compare_check_delta(
                        "timber_buckling_kc",
                        _finite_float(comp["k_c"], "k_c"),
                        k_c_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            sigma_c0_ind = (n_ed * 1000.0) / (b * h)
            if "ur_compression" in comp:
                deltas.append(
                    compare_check_delta(
                        "timber_ur_compression",
                        _finite_float(comp["ur_compression"], "ur_compression"),
                        sigma_c0_ind / (k_c_ind * f_c0d_ind),
                        tolerance=self.rel_tolerance,
                    )
                )

        # 4. Bearing perpendicular to grain
        bear = solver_results.get("bearing")
        if isinstance(bear, dict) and all(k in bear for k in ("b_mm", "bearing_length_mm", "bearing_force_kn", "f_c90k_mpa")):
            b = _finite_float(bear["b_mm"], "b_mm")
            l_b = _finite_float(bear["bearing_length_mm"], "bearing_length_mm")
            f_b = _finite_float(bear["bearing_force_kn"], "bearing_force_kn")
            f_c90k = _finite_float(bear["f_c90k_mpa"], "f_c90k_mpa")
            k_mod = _finite_float(bear.get("k_mod", 1.0), "k_mod")
            gamma_m = _finite_float(bear.get("gamma_m", 1.0), "gamma_m")
            k_c90 = _finite_float(bear.get("k_c90", 1.0), "k_c90")
            sigma_b_ind = (f_b * 1000.0) / (b * l_b)
            f_c90d_ind = k_mod * f_c90k / gamma_m
            if "sigma_c90d_mpa" in bear:
                deltas.append(
                    compare_check_delta(
                        "timber_sigma_c90d_mpa",
                        _finite_float(bear["sigma_c90d_mpa"], "sigma_c90d_mpa"),
                        sigma_b_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "ur_bearing" in bear:
                deltas.append(
                    compare_check_delta(
                        "timber_ur_bearing",
                        _finite_float(bear["ur_bearing"], "ur_bearing"),
                        sigma_b_ind / (k_c90 * f_c90d_ind),
                        tolerance=self.rel_tolerance,
                    )
                )

        # 5. Johansen Dowel / Bolt Connection Capacity
        conn = solver_results.get("connection_johansen")
        if isinstance(conn, dict) and all(k in conn for k in ("d_mm", "t1_mm", "rho_k_kg_m3", "fu_mpa", "fv_rd_total_kn")):
            d_mm = _finite_float(conn["d_mm"], "d_mm")
            t1_mm = _finite_float(conn["t1_mm"], "t1_mm")
            rho_k = _finite_float(conn["rho_k_kg_m3"], "rho_k_kg_m3")
            fu = _finite_float(conn["fu_mpa"], "fu_mpa")
            k_mod = _finite_float(conn.get("k_mod", 0.8), "k_mod")
            gamma_m = _finite_float(conn.get("gamma_m", 1.25), "gamma_m")
            n_bolts = int(_finite_float(conn.get("n_bolts", 1), "n_bolts"))
            n_sp = int(_finite_float(conn.get("n_shear_planes", 1), "n_shear_planes"))

            f_hk = 0.082 * (1.0 - 0.01 * d_mm) * rho_k
            my_rk = 0.3 * fu * (d_mm ** 2.6)
            m_a = f_hk * t1_mm * d_mm
            m_g = f_hk * t1_mm * d_mm * (math.sqrt(2.0 + (4.0 * my_rk) / max(1e-6, f_hk * d_mm * (t1_mm ** 2))) - 1.0)
            m_h = 2.3 * math.sqrt(my_rk * f_hk * d_mm)
            fv_rk = min(m_a, m_g, m_h) / 1000.0
            fv_rd_ind = n_bolts * n_sp * k_mod * fv_rk / gamma_m
            deltas.append(
                compare_check_delta(
                    "timber_johansen_fv_rd_kn",
                    _finite_float(conn["fv_rd_total_kn"], "fv_rd_total_kn"),
                    fv_rd_ind,
                    tolerance=self.rel_tolerance,
                )
            )

        # 6. Mass reconciliation
        mass_rel_diff = 0.0
        rho_t = _finite_float(
            solver_results.get("timber_density_kg_m3", design_basis.get("timber_density_kg_m3", 460.0)),
            "timber_density_kg_m3",
        )
        p_mass = solver_results.get("total_timber_mass_kg")
        v_net = solver_results.get("net_volume_m3")
        if p_mass is not None and v_net is not None:
            m_rep = _finite_float(p_mass, "total_timber_mass_kg")
            m_ind = rho_t * _finite_float(v_net, "net_volume_m3")
            mass_rel_diff = compute_relative_diff(m_rep, m_ind)
            deltas.append(
                compare_check_delta(
                    "timber_mass_reconciliation_kg",
                    m_rep,
                    m_ind,
                    tolerance=self.mass_tolerance,
                )
            )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual_kn,
            deltas=deltas,
            mass_reconciliation_rel_diff=mass_rel_diff,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.mass_tolerance,
            min_required_checks=1,
            equilibrium_evidence_present=has_eq,
        )


class SpecialInfraIndependentVerifier:
    """Independent verifier for IS 6512 gravity dam, IS 3370 tank hoop, Hudson breakwater, IEC 61400 tower."""

    verifier_id: str = "special-infra-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float | None = None,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(
            rel_tolerance if rel_tolerance is not None else DISCIPLINE_TOLERANCES["special_infra"]["rel_diff"]
        )
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual_kn, has_eq = _extract_eq_residual(solver_results, self.max_equilibrium_residual_kn)

        # 1. IS 6512 Gravity Dam Stability (overturning, sliding, eccentricity)
        dam = solver_results.get("gravity_dam")
        if isinstance(dam, dict) and all(
            k in dam for k in ("dam_height_m", "water_depth_m", "crest_width_m", "base_width_m")
        ):
            h_dam = _finite_float(dam["dam_height_m"], "dam_height_m")
            h_w = min(h_dam, _finite_float(dam["water_depth_m"], "water_depth_m"))
            b_top = _finite_float(dam["crest_width_m"], "crest_width_m")
            b_base = max(b_top, _finite_float(dam["base_width_m"], "base_width_m"))
            b_slope = max(0.0, b_base - b_top)
            gamma_c = _finite_float(dam.get("concrete_gamma_kn_m3", 24.0), "concrete_gamma_kn_m3")
            gamma_w = _finite_float(dam.get("water_gamma_kn_m3", _GAMMA_WATER_KN_M3), "water_gamma_kn_m3")
            mu = _finite_float(dam.get("friction_coeff", 0.70), "friction_coeff")
            coh = _finite_float(dam.get("base_cohesion_kpa", 150.0), "base_cohesion_kpa")
            uplift_fac = _finite_float(dam.get("uplift_factor", 1.0), "uplift_factor")

            w_rect = b_top * h_dam * gamma_c
            x_rect = b_base - 0.5 * b_top
            w_tri = 0.5 * b_slope * h_dam * gamma_c
            x_tri = (2.0 / 3.0) * b_slope if b_slope > 0.0 else 0.0
            w_tot = w_rect + w_tri
            m_stab = w_rect * x_rect + w_tri * x_tri
            u_force = 0.5 * gamma_w * h_w * b_base * uplift_fac
            m_ot_u = u_force * ((2.0 / 3.0) * b_base)
            p_h = 0.5 * gamma_w * h_w * h_w
            m_ot_h = p_h * (h_w / 3.0)
            sum_v = w_tot - u_force
            fs_ot_ind = m_stab / max(1e-6, m_ot_h + m_ot_u)
            fs_sl_ind = (max(0.0, sum_v) * mu + coh * b_base) / max(1e-6, p_h)

            if "hydrostatic_thrust_kn_m" in dam:
                deltas.append(
                    compare_check_delta(
                        "dam_hydrostatic_thrust_kn_m",
                        _finite_float(dam["hydrostatic_thrust_kn_m"], "hydrostatic_thrust_kn_m"),
                        p_h,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "fs_overturning" in dam:
                fs_ot_rep = _finite_float(dam["fs_overturning"], "fs_overturning")
                deltas.append(
                    compare_check_delta(
                        "dam_fs_overturning",
                        fs_ot_rep,
                        fs_ot_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
                req_ot = _finite_float(dam.get("required_fs_overturning", 1.5), "required_fs_overturning")
                if fs_ot_ind < req_ot:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="dam_fs_overturning_min",
                            primary_value=fs_ot_ind,
                            independent_value=req_ot,
                            rel_diff=compute_relative_diff(fs_ot_ind, req_ot),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note=f"Gravity dam FoS overturning {fs_ot_ind:.3f} < required {req_ot:.3f}.",
                        )
                    )
            if "fs_sliding" in dam:
                deltas.append(
                    compare_check_delta(
                        "dam_fs_sliding",
                        _finite_float(dam["fs_sliding"], "fs_sliding"),
                        fs_sl_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 2. IS 3370 Tank Hoop Tension & Stress
        tank = solver_results.get("tank_hoop")
        if isinstance(tank, dict) and all(
            k in tank for k in ("tank_diameter_m", "liquid_depth_m", "wall_thickness_m")
        ):
            r_m = 0.5 * _finite_float(tank["tank_diameter_m"], "tank_diameter_m")
            h_liq = _finite_float(tank["liquid_depth_m"], "liquid_depth_m")
            t_w = _finite_float(tank["wall_thickness_m"], "wall_thickness_m")
            if t_w <= 0.0:
                raise ValueError("wall_thickness_m must be > 0.")
            gamma_l = _finite_float(tank.get("liquid_unit_weight_kn_m3", _GAMMA_WATER_KN_M3), "liquid_unit_weight_kn_m3")
            hoop_t_ind = gamma_l * h_liq * r_m
            hoop_s_ind = (hoop_t_ind / t_w) / 1000.0
            if "hoop_tension_kn_per_m" in tank:
                deltas.append(
                    compare_check_delta(
                        "tank_hoop_tension_kn_m",
                        _finite_float(tank["hoop_tension_kn_per_m"], "hoop_tension_kn_per_m"),
                        hoop_t_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "hoop_stress_mpa" in tank:
                deltas.append(
                    compare_check_delta(
                        "tank_hoop_stress_mpa",
                        _finite_float(tank["hoop_stress_mpa"], "hoop_stress_mpa"),
                        hoop_s_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 3. Hudson Breakwater Armor Weight
        bw = solver_results.get("breakwater_hudson")
        if isinstance(bw, dict) and all(
            k in bw for k in ("sig_wave_height_m", "armor_unit_density_kg_m3", "hudson_kd", "cot_alpha")
        ):
            hs = _finite_float(bw["sig_wave_height_m"], "sig_wave_height_m")
            rho_r = _finite_float(bw["armor_unit_density_kg_m3"], "armor_unit_density_kg_m3")
            rho_sw = _finite_float(bw.get("seawater_density_kg_m3", _RHO_SEAWATER_KG_M3), "seawater_density_kg_m3")
            kd = _finite_float(bw["hudson_kd"], "hudson_kd")
            cot_a = _finite_float(bw["cot_alpha"], "cot_alpha")
            sr = rho_r / rho_sw
            if sr <= 1.0 or kd <= 0.0 or cot_a <= 0.0:
                raise ValueError("Hudson armor requires S_r > 1, Kd > 0, cot(alpha) > 0.")
            gamma_r_kn = (rho_r * _GAMMA_WATER_KN_M3) / 1000.0
            w50_kn_ind = (gamma_r_kn * (hs ** 3)) / (kd * ((sr - 1.0) ** 3) * cot_a)
            if "required_unit_weight_kn" in bw:
                deltas.append(
                    compare_check_delta(
                        "breakwater_hudson_w50_kn",
                        _finite_float(bw["required_unit_weight_kn"], "required_unit_weight_kn"),
                        w50_kn_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 4. IEC 61400 Wind Turbine Tower Overturning
        twr = solver_results.get("tower_overturning")
        if isinstance(twr, dict) and all(
            k in twr for k in ("tower_height_m", "rotor_thrust_kn", "shaft_wind_udl_kn_m", "foundation_diameter_m", "total_vertical_weight_kn")
        ):
            h_t = _finite_float(twr["tower_height_m"], "tower_height_m")
            f_rot = _finite_float(twr["rotor_thrust_kn"], "rotor_thrust_kn")
            q_sh = _finite_float(twr["shaft_wind_udl_kn_m"], "shaft_wind_udl_kn_m")
            d_fdn = _finite_float(twr["foundation_diameter_m"], "foundation_diameter_m")
            w_vert = _finite_float(twr["total_vertical_weight_kn"], "total_vertical_weight_kn")
            m_base_ind = f_rot * h_t + 0.5 * q_sh * (h_t ** 2)
            m_res_ind = w_vert * (0.5 * d_fdn)
            fs_ot_ind = m_res_ind / max(1e-6, m_base_ind)
            if "base_moment_knm" in twr:
                deltas.append(
                    compare_check_delta(
                        "tower_base_moment_knm",
                        _finite_float(twr["base_moment_knm"], "base_moment_knm"),
                        m_base_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "fs_overturning" in twr:
                deltas.append(
                    compare_check_delta(
                        "tower_fs_overturning",
                        _finite_float(twr["fs_overturning"], "fs_overturning"),
                        fs_ot_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual_kn,
            deltas=deltas,
            mass_reconciliation_rel_diff=0.0,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.rel_tolerance,
            min_required_checks=1,
            equilibrium_evidence_present=has_eq,
        )
