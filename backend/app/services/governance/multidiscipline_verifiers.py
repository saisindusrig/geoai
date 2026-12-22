"""Independent Verifiers for Architecture, RCC Structural, MEPF, and Civil/Geotech Studios.

Strictly zero imports from ``app.services.design.*`` (R6 Governance Separation).
All verifiers implement the ``IndependentVerifier`` Protocol and re-verify
equilibrium, conservation laws, mass/area reconciliation, and governing code
equations in IEEE-754 ``float64`` SI units within ``0.5%`` / ``1e-4`` bounds.
"""

from __future__ import annotations

import math
from typing import Any

from app.services.governance.independent_verifier import (
    DEFAULT_REL_TOLERANCE,
    MAX_EQUILIBRIUM_RESIDUAL_KN,
    IndependentVerifier,
    compare_check_delta,
    compute_relative_diff,
    evaluate_deltas_and_result,
    verify_equilibrium_residual,
)
from app.services.governance.models import (
    IndependentCheckDelta,
    IndependentVerificationResult,
)
from app.services.governance.steel_independent_verifier import SteelIndependentVerifier

_G_M_S2 = 9.80665


def _finite_float(val: Any, name: str) -> float:
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"Non-finite float encountered for '{name}': {val!r}.")
    return out


def _extract_equilibrium_residual(
    solver_results: dict[str, Any],
    max_residual_kn: float,
) -> float:
    if "applied_forces_kn" in solver_results and "support_reactions_kn" in solver_results:
        _ok, res = verify_equilibrium_residual(
            solver_results["applied_forces_kn"],
            solver_results["support_reactions_kn"],
            max_residual_kn=max_residual_kn,
        )
        return res
    if isinstance(solver_results.get("reactions"), dict) and "applied_total_kn" in solver_results:
        rxns = [
            [
                _finite_float(r.get("Fx_kn", 0.0), "Fx_kn"),
                _finite_float(r.get("Fy_kn", 0.0), "Fy_kn"),
                _finite_float(r.get("Fz_kn", 0.0), "Fz_kn"),
            ]
            for r in solver_results["reactions"].values()
        ]
        _ok, res = verify_equilibrium_residual(
            solver_results["applied_total_kn"],
            rxns,
            max_residual_kn=max_residual_kn,
        )
        return res
    if isinstance(solver_results.get("equilibriumProof"), dict):
        eqp = solver_results["equilibriumProof"]
        vals = [
            _finite_float(eqp.get("residualFxKn", 0.0), "residualFxKn"),
            _finite_float(eqp.get("residualFyKn", 0.0), "residualFyKn"),
            _finite_float(eqp.get("residualFzKn", 0.0), "residualFzKn"),
            _finite_float(eqp.get("maxResidualKn", 0.0), "maxResidualKn"),
        ]
        return max(abs(v) for v in vals)
    if "global_equilibrium_residual_kn" in solver_results:
        return abs(_finite_float(solver_results["global_equilibrium_residual_kn"], "global_equilibrium_residual_kn"))
    return 0.0


class ArchitectureIndependentVerifier:
    """Independent checker for Architecture spatial area conservation, building physics & egress."""

    verifier_id: str = "architecture-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float = DEFAULT_REL_TOLERANCE,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(rel_tolerance)
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual = _extract_equilibrium_residual(solver_results, self.max_equilibrium_residual_kn)
        if "area_balance_residual_m2" in solver_results:
            residual = max(
                residual,
                abs(_finite_float(solver_results["area_balance_residual_m2"], "area_balance_residual_m2")),
            )

        # 1. FAR / FSI & Ground Coverage
        plot_area = solver_results.get("plot_area_m2", design_basis.get("plot_area_m2"))
        gfa = solver_results.get("gross_floor_area_m2", design_basis.get("gross_floor_area_m2"))
        footprint = solver_results.get("footprint_area_m2", design_basis.get("footprint_area_m2"))
        if plot_area is not None and _finite_float(plot_area, "plot_area_m2") > 0.0:
            p_area = _finite_float(plot_area, "plot_area_m2")
            if gfa is not None and "far" in solver_results:
                far_ind = _finite_float(gfa, "gross_floor_area_m2") / p_area
                deltas.append(
                    compare_check_delta(
                        "arch_far_fsi",
                        _finite_float(solver_results["far"], "far"),
                        far_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if footprint is not None and "ground_coverage_pct" in solver_results:
                cov_ind = (_finite_float(footprint, "footprint_area_m2") / p_area) * 100.0
                deltas.append(
                    compare_check_delta(
                        "arch_ground_coverage_pct",
                        _finite_float(solver_results["ground_coverage_pct"], "ground_coverage_pct"),
                        cov_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 2. Envelope Thermal Transmittance U = 1 / sum(R_i)
        layers = solver_results.get("thermal_layers") or design_basis.get("thermal_layers")
        if isinstance(layers, list) and layers and "u_value_w_m2k" in solver_results:
            r_total = _finite_float(solver_results.get("r_si_m2k_w", design_basis.get("r_si_m2k_w", 0.13)), "r_si")
            r_total += _finite_float(solver_results.get("r_se_m2k_w", design_basis.get("r_se_m2k_w", 0.04)), "r_se")
            for layer in layers:
                if not isinstance(layer, dict):
                    continue
                if "r_m2k_w" in layer:
                    r_total += _finite_float(layer["r_m2k_w"], "r_m2k_w")
                elif "thickness_m" in layer and "k_w_mk" in layer:
                    k_val = _finite_float(layer["k_w_mk"], "k_w_mk")
                    if k_val <= 0.0:
                        raise ValueError("Thermal conductivity k_w_mk must be > 0.")
                    r_total += _finite_float(layer["thickness_m"], "thickness_m") / k_val
            if r_total <= 0.0:
                raise ValueError("Total thermal resistance must be > 0.")
            u_ind = 1.0 / r_total
            deltas.append(
                compare_check_delta(
                    "arch_envelope_u_value",
                    _finite_float(solver_results["u_value_w_m2k"], "u_value_w_m2k"),
                    u_ind,
                    tolerance=self.rel_tolerance,
                )
            )

        # 3. Window-to-Wall Ratio (WWR) & Analytical Daylight Factor (BRE)
        win_area = solver_results.get("window_area_m2", design_basis.get("window_area_m2"))
        wall_area = solver_results.get("facade_wall_area_m2", design_basis.get("facade_wall_area_m2"))
        if win_area is not None and wall_area is not None and "wwr" in solver_results:
            w_a = _finite_float(win_area, "window_area_m2")
            f_a = _finite_float(wall_area, "facade_wall_area_m2")
            if f_a <= 0.0:
                raise ValueError("facade_wall_area_m2 must be > 0.")
            deltas.append(
                compare_check_delta(
                    "arch_wwr",
                    _finite_float(solver_results["wwr"], "wwr"),
                    w_a / f_a,
                    tolerance=self.rel_tolerance,
                )
            )

        dl = solver_results.get("daylight")
        if isinstance(dl, dict) and all(
            k in dl for k in ("transmittance_t", "window_area_m2", "sky_angle_deg", "interior_surface_area_m2", "mean_reflectance_r", "daylight_factor_pct")
        ):
            r_mean = _finite_float(dl["mean_reflectance_r"], "mean_reflectance_r")
            a_tot = _finite_float(dl["interior_surface_area_m2"], "interior_surface_area_m2")
            denom = a_tot * (1.0 - r_mean * r_mean)
            if denom <= 0.0:
                raise ValueError("Daylight denominator must be > 0.")
            df_ind = (
                _finite_float(dl["transmittance_t"], "transmittance_t")
                * _finite_float(dl["window_area_m2"], "window_area_m2")
                * _finite_float(dl["sky_angle_deg"], "sky_angle_deg")
                / denom
            )
            deltas.append(
                compare_check_delta(
                    "arch_daylight_factor_pct",
                    _finite_float(dl["daylight_factor_pct"], "daylight_factor_pct"),
                    df_ind,
                    tolerance=self.rel_tolerance,
                )
            )

        # 4. Egress Travel Distance & Exit Width
        egress = solver_results.get("egress")
        if isinstance(egress, dict):
            if "max_travel_distance_m" in egress and "limit_travel_distance_m" in egress:
                d_trav = _finite_float(egress["max_travel_distance_m"], "max_travel_distance_m")
                lim_trav = _finite_float(egress["limit_travel_distance_m"], "limit_travel_distance_m")
                if d_trav > lim_trav:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="arch_egress_travel_limit",
                            primary_value=d_trav,
                            independent_value=lim_trav,
                            rel_diff=compute_relative_diff(d_trav, lim_trav),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note=f"Egress travel distance {d_trav:.2f} m exceeds code limit {lim_trav:.2f} m.",
                        )
                    )
            if all(k in egress for k in ("occupant_load", "unit_width_mm_per_person", "required_exit_width_m")):
                w_ind = (
                    _finite_float(egress["occupant_load"], "occupant_load")
                    * _finite_float(egress["unit_width_mm_per_person"], "unit_width_mm_per_person")
                ) / 1000.0
                deltas.append(
                    compare_check_delta(
                        "arch_required_exit_width_m",
                        _finite_float(egress["required_exit_width_m"], "required_exit_width_m"),
                        w_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 5. Room / Spatial Area Conservation
        area_rel_diff = 0.0
        rooms = document.get("rooms")
        primary_area = solver_results.get("total_program_area_m2", solver_results.get("net_usable_area_m2"))
        if primary_area is not None:
            p_area_val = _finite_float(primary_area, "total_program_area_m2")
            ind_area: float | None = None
            if isinstance(solver_results.get("room_areas_m2"), list) and solver_results["room_areas_m2"]:
                ind_area = sum(_finite_float(a, "room_area") for a in solver_results["room_areas_m2"])
            elif isinstance(rooms, list) and rooms:
                vals = [
                    _finite_float(r["area_m2"], "room.area_m2")
                    for r in rooms
                    if isinstance(r, dict) and r.get("area_m2") is not None
                ]
                if vals:
                    ind_area = sum(vals)
            if ind_area is not None:
                area_rel_diff = compute_relative_diff(p_area_val, ind_area)
                deltas.append(
                    compare_check_delta(
                        "arch_room_area_conservation_m2",
                        p_area_val,
                        ind_area,
                        tolerance=self.rel_tolerance,
                    )
                )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual,
            deltas=deltas,
            mass_reconciliation_rel_diff=area_rel_diff,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.rel_tolerance,
        )


class RccStructuralIndependentVerifier:
    """Independent checker for RCC flexure, P-M-M columns, punching shear, modal seismic & mass."""

    verifier_id: str = "rcc-structural-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float = DEFAULT_REL_TOLERANCE,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(rel_tolerance)
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual_kn = _extract_equilibrium_residual(solver_results, self.max_equilibrium_residual_kn)

        # 1. RCC Beam Flexure Check (IS 456 / ACI 318 / EC2, singly & doubly reinforced)
        beam = solver_results.get("beam_flexure")
        if isinstance(beam, dict) and all(k in beam for k in ("b_mm", "d_mm", "ast_mm2", "fck_mpa", "fy_mpa", "mu_cap_knm")):
            b = _finite_float(beam["b_mm"], "b_mm")
            d = _finite_float(beam["d_mm"], "d_mm")
            ast = _finite_float(beam["ast_mm2"], "ast_mm2")
            asc_top = _finite_float(beam.get("asc_top_mm2", beam.get("asc_mm2", 0.0)), "asc_top_mm2")
            default_d_prime = (
                _finite_float(beam["cover_mm"], "cover_mm") + 20.0
                if "cover_mm" in beam
                else 50.0
            )
            d_prime = min(0.4 * d, _finite_float(beam.get("d_prime_mm", default_d_prime), "d_prime_mm"))
            fck = _finite_float(beam["fck_mpa"], "fck_mpa")
            fy = _finite_float(beam["fy_mpa"], "fy_mpa")
            es = 200_000.0
            code = str(beam.get("code", "IS456")).strip().upper()
            if code == "ACI318":
                beta1 = max(0.65, min(0.85, 0.85 - 0.05 * max(0.0, fck - 28.0) / 7.0))
                if asc_top <= 0.0 and ((ast * fy) / (0.85 * fck * b)) / beta1 <= (0.003 / (0.003 + fy / es + 0.003)) * d:
                    phi = _finite_float(beam.get("phi", 0.90), "phi")
                    a = (ast * fy) / (0.85 * fck * b)
                    mu_ind = phi * ast * fy * (d - 0.5 * a) / 1e6
                else:
                    def _aci_eq(c_val: float) -> tuple[float, float, float]:
                        a_val = beta1 * c_val
                        cc = 0.85 * fck * b * a_val
                        eps_s = 0.003 * (d - c_val) / max(c_val, 1e-6)
                        fs = max(-fy, min(fy, es * eps_s))
                        t_s = ast * fs
                        if asc_top > 0.0:
                            eps_sc = 0.003 * (c_val - d_prime) / max(c_val, 1e-6)
                            fsc = max(-fy, min(fy, es * eps_sc))
                            c_sc = asc_top * (fsc - (0.85 * fck if d_prime <= a_val else 0.0))
                        else:
                            c_sc = 0.0
                        mn_nmm = cc * (d - 0.5 * a_val) + c_sc * (d - d_prime)
                        return cc + c_sc - t_s, mn_nmm / 1e6, eps_s

                    lo, hi = 1.0, d * 1.5
                    for _ in range(60):
                        mid = 0.5 * (lo + hi)
                        res_f, _, _ = _aci_eq(mid)
                        if res_f > 0.0:
                            hi = mid
                        else:
                            lo = mid
                    c_star = 0.5 * (lo + hi)
                    _, mn_knm, eps_t = _aci_eq(c_star)
                    eps_y = fy / es
                    if eps_t <= eps_y:
                        phi_calc = 0.65
                    elif eps_t >= eps_y + 0.003:
                        phi_calc = 0.90
                    else:
                        phi_calc = 0.65 + 0.25 * (eps_t - eps_y) / 0.003
                    phi = _finite_float(beam.get("phi", phi_calc), "phi")
                    mu_ind = phi * mn_knm
            elif code == "EC2":
                alpha_cc = _finite_float(beam.get("alpha_cc", 0.85), "alpha_cc")
                fcd = alpha_cc * fck / 1.5
                fyd = fy / 1.15
                x_lim = 0.45 * d

                def _ec2_fsc(x_val: float) -> float:
                    if asc_top <= 0.0:
                        return 0.0
                    eps_sc = 0.0035 * (x_val - d_prime) / max(x_val, 1e-6)
                    return max(-fyd, min(fyd, es * eps_sc))

                if asc_top <= 0.0:
                    x_raw = (ast * fyd) / (0.8 * fcd * b)
                    xu = min(x_lim, x_raw)
                    mu_ind = (0.8 * fcd * b * xu * (d - 0.4 * xu)) / 1e6
                else:
                    lo, hi = 1.0, d
                    for _ in range(60):
                        mid = 0.5 * (lo + hi)
                        res_f = 0.8 * fcd * b * mid + asc_top * _ec2_fsc(mid) - ast * fyd
                        if res_f > 0.0:
                            hi = mid
                        else:
                            lo = mid
                    xu = min(x_lim, 0.5 * (lo + hi))
                    fsc_u = _finite_float(beam["fsc_mpa"], "fsc_mpa") if "fsc_mpa" in beam else _ec2_fsc(xu)
                    mu_ind = (0.8 * fcd * b * xu * (d - 0.4 * xu) + asc_top * fsc_u * (d - d_prime)) / 1e6
            else:
                xu_lim_ratio = _finite_float(
                    beam.get("xu_lim_ratio", 0.46 if fy >= 480.0 else 0.48),
                    "xu_lim_ratio",
                )
                xu_lim = xu_lim_ratio * d

                def _is456_fsc(x_val: float) -> float:
                    if asc_top <= 0.0:
                        return 0.0
                    eps_sc = 0.0035 * (x_val - d_prime) / max(x_val, 1e-6)
                    return max(-0.87 * fy, min(0.87 * fy, es * eps_sc))

                if asc_top <= 0.0:
                    xu_raw = (0.87 * fy * ast) / (0.36 * fck * b)
                    xu = min(xu_lim, xu_raw)
                    mu_ind = (0.36 * fck * b * xu * (d - 0.416 * xu)) / 1e6
                else:
                    lo, hi = 1.0, d
                    for _ in range(60):
                        mid = 0.5 * (lo + hi)
                        res_f = 0.36 * fck * b * mid + asc_top * _is456_fsc(mid) - 0.87 * fy * ast
                        if res_f > 0.0:
                            hi = mid
                        else:
                            lo = mid
                    xu = min(xu_lim, 0.5 * (lo + hi))
                    fsc_u = _finite_float(beam["fsc_mpa"], "fsc_mpa") if "fsc_mpa" in beam else _is456_fsc(xu)
                    mu_ind = (0.36 * fck * b * xu * (d - 0.416 * xu) + fsc_u * asc_top * (d - d_prime)) / 1e6
            deltas.append(
                compare_check_delta(
                    "rcc_beam_mu_cap_knm",
                    _finite_float(beam["mu_cap_knm"], "mu_cap_knm"),
                    mu_ind,
                    tolerance=self.rel_tolerance,
                )
            )

        # 2. RCC Column Pure Axial Squash & Bresler Biaxial Interaction
        col = solver_results.get("column_pmm")
        if isinstance(col, dict):
            if all(k in col for k in ("ag_mm2", "asc_mm2", "fck_mpa", "fy_mpa")):
                ag = _finite_float(col["ag_mm2"], "ag_mm2")
                asc = _finite_float(col["asc_mm2"], "asc_mm2")
                ac = ag - asc
                fck = _finite_float(col["fck_mpa"], "fck_mpa")
                fy = _finite_float(col["fy_mpa"], "fy_mpa")
                code = str(col.get("code", "IS456")).strip().upper()
                if "puz_kn" in col:
                    if code == "ACI318":
                        puz_ind = (0.85 * fck * ac + fy * asc) / 1000.0
                    else:
                        puz_ind = (0.45 * fck * ac + 0.75 * fy * asc) / 1000.0
                    deltas.append(
                        compare_check_delta(
                            "rcc_column_puz_kn",
                            _finite_float(col["puz_kn"], "puz_kn"),
                            puz_ind,
                            tolerance=self.rel_tolerance,
                        )
                    )
                if "pu_cap_kn" in col:
                    if code == "ACI318":
                        phi_c = _finite_float(col.get("phi_c", 0.65), "phi_c")
                        alpha_tie = _finite_float(col.get("alpha_tie", 0.80), "alpha_tie")
                        pu_ind = phi_c * alpha_tie * (0.85 * fck * ac + fy * asc) / 1000.0
                    else:
                        pu_ind = (0.40 * fck * ac + 0.67 * fy * asc) / 1000.0
                    deltas.append(
                        compare_check_delta(
                            "rcc_column_pu_cap_kn",
                            _finite_float(col["pu_cap_kn"], "pu_cap_kn"),
                            pu_ind,
                            tolerance=self.rel_tolerance,
                        )
                    )
            if all(k in col for k in ("mux_knm", "muy_knm", "mux1_knm", "muy1_knm", "alpha_n", "bresler_ur")):
                ur_ind = (
                    abs(_finite_float(col["mux_knm"], "mux_knm")) / _finite_float(col["mux1_knm"], "mux1_knm")
                ) ** _finite_float(col["alpha_n"], "alpha_n") + (
                    abs(_finite_float(col["muy_knm"], "muy_knm")) / _finite_float(col["muy1_knm"], "muy1_knm")
                ) ** _finite_float(col["alpha_n"], "alpha_n")
                deltas.append(
                    compare_check_delta(
                        "rcc_column_bresler_ur",
                        _finite_float(col["bresler_ur"], "bresler_ur"),
                        ur_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 3. Two-Way Slab/Mat Punching Shear Check
        punch = solver_results.get("punching_shear")
        if isinstance(punch, dict) and all(k in punch for k in ("vu_kn", "b0_mm", "d_mm", "vu_stress_mpa")):
            vu_ind_mpa = (_finite_float(punch["vu_kn"], "vu_kn") * 1000.0) / (
                _finite_float(punch["b0_mm"], "b0_mm") * _finite_float(punch["d_mm"], "d_mm")
            )
            deltas.append(
                compare_check_delta(
                    "rcc_punching_vu_mpa",
                    _finite_float(punch["vu_stress_mpa"], "vu_stress_mpa"),
                    vu_ind_mpa,
                    tolerance=self.rel_tolerance,
                )
            )
            if "vc_stress_mpa" in punch:
                vc_mpa = _finite_float(punch["vc_stress_mpa"], "vc_stress_mpa")
                if vu_ind_mpa > vc_mpa:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="rcc_punching_adequacy",
                            primary_value=vu_ind_mpa,
                            independent_value=vc_mpa,
                            rel_diff=compute_relative_diff(vu_ind_mpa, vc_mpa),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note=f"Punching shear stress {vu_ind_mpa:.3f} MPa exceeds capacity {vc_mpa:.3f} MPa.",
                        )
                    )

        # 4. Modal Mass Participation & Seismic Base Shear
        modal = solver_results.get("modal_seismic")
        if isinstance(modal, dict):
            if "modal_mass_participation_pct" in modal:
                mmp = _finite_float(modal["modal_mass_participation_pct"], "modal_mass_participation_pct")
                if mmp < 90.0:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="rcc_modal_mass_participation_pct",
                            primary_value=mmp,
                            independent_value=90.0,
                            rel_diff=compute_relative_diff(mmp, 90.0),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note=f"Modal mass participation {mmp:.2f}% is below required 90.0%.",
                        )
                    )
            if all(k in modal for k in ("ah", "seismic_weight_kn", "vb_kn")):
                vb_ind = _finite_float(modal["ah"], "ah") * _finite_float(modal["seismic_weight_kn"], "seismic_weight_kn")
                deltas.append(
                    compare_check_delta(
                        "rcc_seismic_base_shear_kn",
                        _finite_float(modal["vb_kn"], "vb_kn"),
                        vb_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 5. Concrete Mass Reconciliation M = rho_c * V_net (default 2500 kg/m^3)
        mass_rel_diff = 0.0
        rho_c = _finite_float(
            solver_results.get("concrete_density_kg_m3", design_basis.get("concrete_density_kg_m3", 2500.0)),
            "concrete_density_kg_m3",
        )
        primary_mass = solver_results.get("bom_mass_kg", solver_results.get("total_concrete_mass_kg"))
        v_net = solver_results.get("net_volume_m3", solver_results.get("total_net_volume_m3"))
        if v_net is None and isinstance(document.get("components"), list) and document["components"]:
            vols = [
                _finite_float(c["volume_m3"], "volume_m3")
                for c in document["components"]
                if isinstance(c, dict) and c.get("volume_m3") is not None
            ]
            if vols:
                v_net = sum(vols)
        if primary_mass is not None and v_net is not None:
            ind_mass = rho_c * _finite_float(v_net, "net_volume_m3")
            p_mass = _finite_float(primary_mass, "total_concrete_mass_kg")
            mass_rel_diff = compute_relative_diff(p_mass, ind_mass)
            deltas.append(
                compare_check_delta(
                    "rcc_mass_reconciliation_kg",
                    p_mass,
                    ind_mass,
                    tolerance=self.rel_tolerance,
                )
            )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual_kn,
            deltas=deltas,
            mass_reconciliation_rel_diff=mass_rel_diff,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.rel_tolerance,
        )


class MepfIndependentVerifier:
    """Independent checker for HVAC psychrometrics, pipe/duct conservation, and electrical faults/flow."""

    verifier_id: str = "mepf-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float = DEFAULT_REL_TOLERANCE,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(rel_tolerance)
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual = _extract_equilibrium_residual(solver_results, self.max_equilibrium_residual_kn)
        mass_rel_diff = 0.0

        # 1. HVAC Psychrometric Sensible/Latent Energy Balance
        hvac = solver_results.get("hvac_load")
        if isinstance(hvac, dict):
            m_dot: float | None = None
            if "mass_flow_kg_s" in hvac:
                m_dot = _finite_float(hvac["mass_flow_kg_s"], "mass_flow_kg_s")
            elif "airflow_m3_s" in hvac:
                rho_air = _finite_float(hvac.get("rho_air_kg_m3", 1.204), "rho_air_kg_m3")
                m_dot = _finite_float(hvac["airflow_m3_s"], "airflow_m3_s") * rho_air
            if m_dot is not None:
                cp = _finite_float(hvac.get("cp_kj_kgk", 1.006), "cp_kj_kgk")
                h_fg = _finite_float(hvac.get("h_fg_kj_kg", 2501.0), "h_fg_kj_kg")
                q_s_ind: float | None = None
                q_l_ind: float | None = None
                if "delta_t_k" in hvac:
                    q_s_ind = m_dot * cp * _finite_float(hvac["delta_t_k"], "delta_t_k")
                    if "q_sensible_kw" in hvac:
                        deltas.append(
                            compare_check_delta(
                                "mepf_hvac_q_sensible_kw",
                                _finite_float(hvac["q_sensible_kw"], "q_sensible_kw"),
                                q_s_ind,
                                tolerance=self.rel_tolerance,
                            )
                        )
                if "delta_w_kg_kg" in hvac:
                    q_l_ind = m_dot * h_fg * _finite_float(hvac["delta_w_kg_kg"], "delta_w_kg_kg")
                    if "q_latent_kw" in hvac:
                        deltas.append(
                            compare_check_delta(
                                "mepf_hvac_q_latent_kw",
                                _finite_float(hvac["q_latent_kw"], "q_latent_kw"),
                                q_l_ind,
                                tolerance=self.rel_tolerance,
                            )
                        )
                if q_s_ind is not None and q_l_ind is not None and "q_total_kw" in hvac:
                    q_tot_ind = q_s_ind + q_l_ind
                    deltas.append(
                        compare_check_delta(
                            "mepf_hvac_q_total_kw",
                            _finite_float(hvac["q_total_kw"], "q_total_kw"),
                            q_tot_ind,
                            tolerance=self.rel_tolerance,
                        )
                    )

        # 2. Fluid Network Nodal Mass Conservation & Darcy-Weisbach Head Loss
        net = solver_results.get("pipe_network") or solver_results.get("duct_network")
        if isinstance(net, dict):
            if "max_nodal_imbalance_l_s" in net:
                imb = abs(_finite_float(net["max_nodal_imbalance_l_s"], "max_nodal_imbalance_l_s"))
                residual = max(residual, imb)
            if "loop_head_closure_m" in net:
                hl_closure = abs(_finite_float(net["loop_head_closure_m"], "loop_head_closure_m"))
                residual = max(residual, hl_closure)
            if "total_inflow_l_s" in net and "total_outflow_l_s" in net:
                qin = _finite_float(net["total_inflow_l_s"], "total_inflow_l_s")
                qout = _finite_float(net["total_outflow_l_s"], "total_outflow_l_s")
                mass_rel_diff = max(mass_rel_diff, compute_relative_diff(qout, qin))
                deltas.append(
                    compare_check_delta(
                        "mepf_network_flow_balance_l_s",
                        qout,
                        qin,
                        tolerance=self.rel_tolerance,
                    )
                )
            if all(k in net for k in ("f", "length_m", "diameter_m", "velocity_m_s", "hf_m")):
                d_m = _finite_float(net["diameter_m"], "diameter_m")
                if d_m <= 0.0:
                    raise ValueError("diameter_m must be > 0.")
                v_ms = _finite_float(net["velocity_m_s"], "velocity_m_s")
                hf_ind = (
                    _finite_float(net["f"], "f")
                    * (_finite_float(net["length_m"], "length_m") / d_m)
                    * (v_ms * v_ms)
                    / (2.0 * _G_M_S2)
                )
                deltas.append(
                    compare_check_delta(
                        "mepf_darcy_hf_m",
                        _finite_float(net["hf_m"], "hf_m"),
                        hf_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 3. Electrical Kirchhoff Power Balance, IEC 60909 Fault & Voltage Drop
        elec = solver_results.get("electrical")
        if isinstance(elec, dict):
            if "bus_power_mismatch_pu" in elec:
                mismatch = abs(_finite_float(elec["bus_power_mismatch_pu"], "bus_power_mismatch_pu"))
                residual = max(residual, mismatch)
            if all(k in elec for k in ("u_n_kv", "z_th_ohm", "ik_ka")):
                c_fac = _finite_float(elec.get("c_factor", 1.05), "c_factor")
                z_th = _finite_float(elec["z_th_ohm"], "z_th_ohm")
                if z_th <= 0.0:
                    raise ValueError("z_th_ohm must be > 0.")
                ik_ind = (c_fac * _finite_float(elec["u_n_kv"], "u_n_kv")) / (math.sqrt(3.0) * z_th)
                deltas.append(
                    compare_check_delta(
                        "mepf_iec60909_ik_ka",
                        _finite_float(elec["ik_ka"], "ik_ka"),
                        ik_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if all(k in elec for k in ("i_a", "length_m", "r_ohm_km", "x_ohm_km", "cos_phi", "u_ll_v", "vd_pct")):
                cos_phi = _finite_float(elec["cos_phi"], "cos_phi")
                sin_phi = math.sqrt(max(0.0, 1.0 - cos_phi * cos_phi))
                u_ll = _finite_float(elec["u_ll_v"], "u_ll_v")
                if u_ll <= 0.0:
                    raise ValueError("u_ll_v must be > 0.")
                vd_ind = (
                    math.sqrt(3.0)
                    * _finite_float(elec["i_a"], "i_a")
                    * (_finite_float(elec["length_m"], "length_m") / 1000.0)
                    * (
                        _finite_float(elec["r_ohm_km"], "r_ohm_km") * cos_phi
                        + _finite_float(elec["x_ohm_km"], "x_ohm_km") * sin_phi
                    )
                    / u_ll
                ) * 100.0
                deltas.append(
                    compare_check_delta(
                        "mepf_electrical_vd_pct",
                        _finite_float(elec["vd_pct"], "vd_pct"),
                        vd_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual,
            deltas=deltas,
            mass_reconciliation_rel_diff=mass_rel_diff,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.rel_tolerance,
        )


class CivilGeotechIndependentVerifier:
    """Independent checker for Civil alignment, earthworks prismoidal balance, hydrology & geotech."""

    verifier_id: str = "civil-geotech-independent-verifier"
    verifier_version: str = "1.0.0"

    def __init__(
        self,
        *,
        rel_tolerance: float = DEFAULT_REL_TOLERANCE,
        max_equilibrium_residual_kn: float = MAX_EQUILIBRIUM_RESIDUAL_KN,
    ) -> None:
        self.rel_tolerance = float(rel_tolerance)
        self.max_equilibrium_residual_kn = float(max_equilibrium_residual_kn)

    def verify(
        self,
        document: dict[str, Any],
        design_basis: dict[str, Any],
        solver_results: dict[str, Any],
    ) -> IndependentVerificationResult:
        deltas: list[IndependentCheckDelta] = []
        residual = _extract_equilibrium_residual(solver_results, self.max_equilibrium_residual_kn)
        mass_rel_diff = 0.0

        # 1. Horizontal Clothoid Spiral & Rail Equilibrium Cant / Highway Superelevation
        align = solver_results.get("alignment_clothoid")
        if isinstance(align, dict) and all(k in align for k in ("ls_m", "radius_m")):
            ls = _finite_float(align["ls_m"], "ls_m")
            rad = _finite_float(align["radius_m"], "radius_m")
            if rad <= 0.0:
                raise ValueError("radius_m must be > 0.")
            if "spiral_angle_rad" in align:
                tau_ind = ls / (2.0 * rad)
                deltas.append(
                    compare_check_delta(
                        "civil_clothoid_tau_rad",
                        _finite_float(align["spiral_angle_rad"], "spiral_angle_rad"),
                        tau_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "clothoid_a_m" in align:
                a_ind = math.sqrt(rad * ls)
                deltas.append(
                    compare_check_delta(
                        "civil_clothoid_a_m",
                        _finite_float(align["clothoid_a_m"], "clothoid_a_m"),
                        a_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "design_speed_kmh" in align and "track_gauge_m" in align and "cant_m" in align:
                v_ms = _finite_float(align["design_speed_kmh"], "design_speed_kmh") / 3.6
                cant_ind = (_finite_float(align["track_gauge_m"], "track_gauge_m") * v_ms * v_ms) / (_G_M_S2 * rad)
                deltas.append(
                    compare_check_delta(
                        "civil_rail_equilibrium_cant_m",
                        _finite_float(align["cant_m"], "cant_m"),
                        cant_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 2. Earthworks Prismoidal Volume & Mass-Haul Balance
        earth = solver_results.get("earthworks")
        if isinstance(earth, dict):
            if all(k in earth for k in ("a1_m2", "am_m2", "a2_m2", "length_m", "volume_m3")):
                v_ind = (
                    _finite_float(earth["length_m"], "length_m")
                    / 6.0
                    * (
                        _finite_float(earth["a1_m2"], "a1_m2")
                        + 4.0 * _finite_float(earth["am_m2"], "am_m2")
                        + _finite_float(earth["a2_m2"], "a2_m2")
                    )
                )
                p_vol = _finite_float(earth["volume_m3"], "volume_m3")
                mass_rel_diff = max(mass_rel_diff, compute_relative_diff(p_vol, v_ind))
                deltas.append(
                    compare_check_delta(
                        "civil_prismoidal_volume_m3",
                        p_vol,
                        v_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if all(k in earth for k in ("total_cut_m3", "total_fill_m3", "net_earthwork_m3")):
                net_ind = _finite_float(earth["total_cut_m3"], "total_cut_m3") - _finite_float(
                    earth["total_fill_m3"], "total_fill_m3"
                )
                deltas.append(
                    compare_check_delta(
                        "civil_net_earthwork_m3",
                        _finite_float(earth["net_earthwork_m3"], "net_earthwork_m3"),
                        net_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # 3. Stormwater Rational Formula Q = C*I*A/360 & HGL <= EGL
        hydro = solver_results.get("stormwater")
        if isinstance(hydro, dict):
            if all(k in hydro for k in ("c_runoff", "i_mm_hr", "area_ha", "q_peak_m3_s")):
                q_ind = (
                    _finite_float(hydro["c_runoff"], "c_runoff")
                    * _finite_float(hydro["i_mm_hr"], "i_mm_hr")
                    * _finite_float(hydro["area_ha"], "area_ha")
                ) / 360.0
                deltas.append(
                    compare_check_delta(
                        "civil_rational_q_m3_s",
                        _finite_float(hydro["q_peak_m3_s"], "q_peak_m3_s"),
                        q_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if isinstance(hydro.get("hgl_m"), list) and isinstance(hydro.get("egl_m"), list):
                for idx, (hgl, egl) in enumerate(zip(hydro["hgl_m"], hydro["egl_m"])):
                    h_v = _finite_float(hgl, f"hgl_m[{idx}]")
                    e_v = _finite_float(egl, f"egl_m[{idx}]")
                    if h_v > e_v + 1e-6:
                        deltas.append(
                            IndependentCheckDelta(
                                check_id=f"civil_hgl_le_egl_{idx}",
                                primary_value=h_v,
                                independent_value=e_v,
                                rel_diff=compute_relative_diff(h_v, e_v),
                                tolerance=self.rel_tolerance,
                                passed=False,
                                note=f"Hydraulic grade line {h_v:.3f} m exceeds energy grade line {e_v:.3f} m.",
                            )
                        )

        # 4. Geotechnical Bearing Capacity (IS 6403 / Prandtl-Reissner) & Slope Stability
        geo = solver_results.get("geotech")
        if isinstance(geo, dict):
            if "seepage_flux_residual" in geo:
                residual = max(residual, abs(_finite_float(geo["seepage_flux_residual"], "seepage_flux_residual")))
            if all(k in geo for k in ("c_kpa", "phi_deg", "gamma_kn_m3", "df_m", "b_m", "q_ult_kpa")):
                phi_rad = math.radians(_finite_float(geo["phi_deg"], "phi_deg"))
                tan_phi = math.tan(phi_rad)
                nq = math.exp(math.pi * tan_phi) * (math.tan(math.pi / 4.0 + 0.5 * phi_rad) ** 2)
                nc = (nq - 1.0) / tan_phi if abs(tan_phi) > 1e-9 else 5.14
                ngamma = 2.0 * (nq + 1.0) * tan_phi
                c_kpa = _finite_float(geo["c_kpa"], "c_kpa")
                gamma = _finite_float(geo["gamma_kn_m3"], "gamma_kn_m3")
                df = _finite_float(geo["df_m"], "df_m")
                b_m = _finite_float(geo["b_m"], "b_m")
                q_ult_ind = c_kpa * nc + gamma * df * nq + 0.5 * gamma * b_m * ngamma
                deltas.append(
                    compare_check_delta(
                        "civil_geotech_q_ult_kpa",
                        _finite_float(geo["q_ult_kpa"], "q_ult_kpa"),
                        q_ult_ind,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "fos" in geo and "required_fos" in geo:
                fos_val = _finite_float(geo["fos"], "fos")
                req_fos = _finite_float(geo["required_fos"], "required_fos")
                if fos_val < req_fos:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="civil_geotech_fos",
                            primary_value=fos_val,
                            independent_value=req_fos,
                            rel_diff=compute_relative_diff(fos_val, req_fos),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note=f"Geotechnical FoS {fos_val:.3f} is below required {req_fos:.3f}.",
                        )
                    )

        return evaluate_deltas_and_result(
            verifier_id=self.verifier_id,
            verifier_version=self.verifier_version,
            global_equilibrium_residual_kn=residual,
            deltas=deltas,
            mass_reconciliation_rel_diff=mass_rel_diff,
            max_equilibrium_residual_kn=self.max_equilibrium_residual_kn,
            mass_tolerance=self.rel_tolerance,
        )


VERIFIER_REGISTRY: dict[str, IndependentVerifier] = {
    "architecture": ArchitectureIndependentVerifier(),
    "structural_steel": SteelIndependentVerifier(),
    "structural_rcc": RccStructuralIndependentVerifier(),
    "mepf": MepfIndependentVerifier(),
    "civil": CivilGeotechIndependentVerifier(),
}


def get_verifier(studio: str, discipline: str | None = None) -> IndependentVerifier:
    """Resolve the decoupled IndependentVerifier for a studio and optional sub-discipline."""
    studio_key = studio.strip().lower()
    disc_key = (discipline or "").strip().lower()

    if studio_key in ("architecture", "arch"):
        return VERIFIER_REGISTRY["architecture"]
    if studio_key in ("structural", "structure"):
        if disc_key in ("steel", "is800", "aisc", "ec3", "structural_steel"):
            return VERIFIER_REGISTRY["structural_steel"]
        return VERIFIER_REGISTRY["structural_rcc"]
    if studio_key in ("mepf", "mep", "hvac", "electrical", "plumbing", "fire"):
        return VERIFIER_REGISTRY["mepf"]
    if studio_key in ("civil", "infra", "infrastructure", "geotech", "geotechnical"):
        return VERIFIER_REGISTRY["civil"]

    raise ValueError(
        f"No independent verifier registered for studio={studio!r}, discipline={discipline!r}."
    )
