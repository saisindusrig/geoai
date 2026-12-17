"""Independent Verifier for IS 800 Steel Structures (R6 Governance Separation).

Strictly zero shared imports or calculation helpers with steel_is800_design.py,
steel_connections_design.py, steel_constants.py, steel_sections_catalog.py, or steel_archetypes.py.
Re-assembles global equilibrium and independently recomputes governing checks in float64 SI units.
"""

from __future__ import annotations

import math
from typing import Any

from app.services.governance.independent_verifier import (
    DEFAULT_REL_TOLERANCE,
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

_E_STEEL_MPA = 200_000.0
_G_STEEL_MPA = 200_000.0 / 2.60
_RHO_STEEL_KG_M3 = 7850.0
_GAMMA_M0 = 1.10
_GAMMA_MC_CCD = 1.50


class SteelIndependentVerifier:
    """Decoupled independent checker satisfying the R6 IndependentVerifier Protocol."""

    verifier_id: str = "steel-independent-verifier-is800"
    verifier_version: str = "2.0.0"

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

        # ------------------------------------------------------------------
        # 1. Global Static Equilibrium Re-Assembly
        # ------------------------------------------------------------------
        residual_kn = 0.0
        if "applied_forces_kn" in solver_results and "support_reactions_kn" in solver_results:
            _eq_ok, residual_kn = verify_equilibrium_residual(
                solver_results["applied_forces_kn"],
                solver_results["support_reactions_kn"],
                max_residual_kn=self.max_equilibrium_residual_kn,
            )
        elif isinstance(solver_results.get("reactions"), dict) and "applied_total_kn" in solver_results:
            rxns = [
                [float(r.get("Fx_kn", 0.0)), float(r.get("Fy_kn", 0.0)), float(r.get("Fz_kn", 0.0))]
                for r in solver_results["reactions"].values()
            ]
            _eq_ok, residual_kn = verify_equilibrium_residual(
                solver_results["applied_total_kn"],
                rxns,
                max_residual_kn=self.max_equilibrium_residual_kn,
            )
        elif isinstance(solver_results.get("equilibriumProof"), dict):
            eqp = solver_results["equilibriumProof"]
            residual_kn = max(
                abs(float(eqp.get("residualFxKn", 0.0))),
                abs(float(eqp.get("residualFyKn", 0.0))),
                abs(float(eqp.get("residualFzKn", 0.0))),
                abs(float(eqp.get("maxResidualKn", 0.0))),
            )
        elif "global_equilibrium_residual_kn" in solver_results:
            residual_kn = abs(float(solver_results["global_equilibrium_residual_kn"]))

        # ------------------------------------------------------------------
        # 2. Wind Pressure Independent Check (IS 875 Part 3)
        # ------------------------------------------------------------------
        wind = solver_results.get("wind") or design_basis.get("wind")
        if isinstance(wind, dict) and ("vb_m_s" in wind or "vb_ms" in wind):
            vb_val = float(wind.get("vb_m_s", wind.get("vb_ms", 44.0)))
            vz = (
                vb_val
                * float(wind.get("k1", 1.0))
                * float(wind.get("k2", 1.0))
                * float(wind.get("k3", 1.0))
                * float(wind.get("k4", 1.0))
            )
            pz = 0.6 * vz * vz / 1000.0
            k_comb = max(
                float(wind.get("kd", 0.9)) * float(wind.get("ka", 0.85)) * float(wind.get("kc", 0.9)),
                0.70,
            )
            pd = pz * k_comb
            wnet = (float(wind.get("cpe", -0.9)) - float(wind.get("cpi", 0.2))) * pd
            primary_pd = wind.get("pd_kpa", solver_results.get("wind_pd_kpa"))
            if primary_pd is not None:
                deltas.append(
                    compare_check_delta(
                        "wind_pd_kpa",
                        float(primary_pd),
                        pd,
                        tolerance=self.rel_tolerance,
                    )
                )
            primary_wnet = wind.get("wnet_kpa", solver_results.get("wind_wnet_kpa"))
            if primary_wnet is not None:
                deltas.append(
                    compare_check_delta(
                        "wind_wnet_kpa",
                        float(primary_wnet),
                        wnet,
                        tolerance=self.rel_tolerance,
                    )
                )

        # ------------------------------------------------------------------
        # 2b. Independent Flexure & Web Shear Check from Design Basis (IS 800 Sec. 8)
        # ------------------------------------------------------------------
        flex_basis = design_basis.get("flexure")
        if isinstance(flex_basis, dict) and any(k in solver_results for k in ("md_knm", "vd_kn")):
            # Independent IS 800 Sec. 8 table for rolled sections (no shared imports)
            _ind_sections = {
                "ISMB 300": (300.0, 140.0, 13.1, 7.7, 14.0, 5626.0, 573.6e3, 651.74e3),
                "ISMB 350": (350.0, 140.0, 14.2, 8.1, 14.0, 6671.0, 778.9e3, 889.6e3),
                "ISMB 400": (400.0, 140.0, 16.0, 8.9, 14.0, 7846.0, 1022.9e3, 1176.18e3),
                "ISHB 300": (300.0, 250.0, 10.6, 7.6, 11.0, 7485.0, 836.3e3, 921.7e3),
                "ISHB 350": (350.0, 250.0, 11.6, 10.1, 12.0, 9221.0, 1131.6e3, 1283.7e3),
                "ISHB 400": (400.0, 250.0, 12.7, 10.6, 14.0, 10466.0, 1444.2e3, 1647.0e3),
            }
            sec_key = str(flex_basis.get("section_name", "")).strip().upper()
            if sec_key in _ind_sections:
                d_s, bf_s, tf_s, tw_s, r1_s, _a_s, ze_s, zp_s = _ind_sections[sec_key]
                fy_s = float(flex_basis.get("fy_mpa", 250.0))
                eps_s = math.sqrt(250.0 / fy_s)
                is_cls12 = ((0.5 * bf_s / tf_s) <= 10.5 * eps_s) and (((d_s - 2.0 * (tf_s + r1_s)) / tw_s) <= 105.0 * eps_s)
                beta_b_s = 1.0 if is_cls12 else (ze_s / zp_s)
                md_ind = min(beta_b_s * zp_s * fy_s, 1.2 * ze_s * fy_s) / (_GAMMA_M0 * 1e6)
                vd_ind = (d_s * tw_s * fy_s) / (math.sqrt(3.0) * _GAMMA_M0 * 1000.0)
                if "md_knm" in solver_results:
                    deltas.append(
                        compare_check_delta("flexure_md_knm", float(solver_results["md_knm"]), md_ind, tolerance=self.rel_tolerance)
                    )
                if "vd_kn" in solver_results:
                    deltas.append(
                        compare_check_delta("shear_vd_kn", float(solver_results["vd_kn"]), vd_ind, tolerance=self.rel_tolerance)
                    )

        # ------------------------------------------------------------------
        # 3. Perry-Robertson Axial Compression Independent Check (IS 800 Sec. 7)
        # ------------------------------------------------------------------
        comp = solver_results.get("compression")
        if isinstance(comp, dict) and "kl_r" in comp and "ae_mm2" in comp and "fy_mpa" in comp:
            kl_r = float(comp["kl_r"])
            fy = float(comp["fy_mpa"])
            alpha = float(comp.get("alpha", 0.34))
            fcc = (math.pi * math.pi * _E_STEEL_MPA) / (kl_r * kl_r)
            lam = math.sqrt(fy / fcc)
            phi = 0.5 * (1.0 + alpha * (lam - 0.2) + lam * lam)
            chi = min(1.0, 1.0 / (phi + math.sqrt(max(0.0, phi * phi - lam * lam))))
            pd_ind = float(comp["ae_mm2"]) * (chi * fy / _GAMMA_M0) / 1000.0
            if "pd_kn" in comp:
                deltas.append(
                    compare_check_delta(
                        "compression_pd_kn",
                        float(comp["pd_kn"]),
                        pd_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # ------------------------------------------------------------------
        # 4. Lateral-Torsional Buckling Independent Check (IS 800 Cl. 8.2.2)
        # ------------------------------------------------------------------
        ltb = solver_results.get("ltb")
        if isinstance(ltb, dict) and all(k in ltb for k in ("iy_mm4", "it_mm4", "iw_mm6", "llt_mm", "zp_mm3", "fy_mpa")):
            L = float(ltb["llt_mm"])
            c1 = float(ltb.get("c1", 1.0))
            beta_b = float(ltb.get("beta_b", 1.0))
            alpha_lt = float(ltb.get("alpha_lt", 0.21))
            fy = float(ltb["fy_mpa"])
            zp = float(ltb["zp_mm3"])
            t1 = (math.pi**2) * _E_STEEL_MPA * float(ltb["iy_mm4"]) / (L**2)
            t2 = _G_STEEL_MPA * float(ltb["it_mm4"]) + (math.pi**2) * _E_STEEL_MPA * float(ltb["iw_mm6"]) / (L**2)
            mcr_nmm = c1 * math.sqrt(max(0.0, t1 * t2))
            if "mcr_knm" in ltb:
                deltas.append(
                    compare_check_delta(
                        "ltb_mcr_knm",
                        float(ltb["mcr_knm"]),
                        mcr_nmm / 1e6,
                        tolerance=self.rel_tolerance,
                    )
                )
            lam_lt = math.sqrt((beta_b * zp * fy) / max(mcr_nmm, 1e-9))
            if lam_lt <= 0.4:
                chi_lt = 1.0
            else:
                phi_lt = 0.5 * (1.0 + alpha_lt * (lam_lt - 0.2) + lam_lt**2)
                chi_lt = min(1.0, 1.0 / (phi_lt + math.sqrt(max(0.0, phi_lt**2 - lam_lt**2))))
            md_ltb_ind = (beta_b * zp * chi_lt * fy / _GAMMA_M0) / 1e6
            if "md_ltb_knm" in ltb:
                deltas.append(
                    compare_check_delta(
                        "ltb_md_knm",
                        float(ltb["md_ltb_knm"]),
                        md_ltb_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # ------------------------------------------------------------------
        # 5. Beam-Column Interaction Independent Check (IS 800 Cl. 9.3.2.2)
        # ------------------------------------------------------------------
        bc = solver_results.get("beam_column")
        if isinstance(bc, dict) and all(k in bc for k in ("pu_kn", "pdy_kn", "pdz_kn", "my_knm", "mdy_knm", "mz_knm", "mdz_knm")):
            pu = abs(float(bc["pu_kn"]))
            pdy = float(bc["pdy_kn"])
            pdz = float(bc["pdz_kn"])
            my = abs(float(bc["my_knm"]))
            mdy = float(bc["mdy_knm"])
            mz = abs(float(bc["mz_knm"]))
            mdz = float(bc["mdz_knm"])
            cmy = float(bc.get("cmy", 1.0))
            cmz = float(bc.get("cmz", 1.0))
            ky = float(bc.get("ky", 1.0))
            kz = float(bc.get("kz", 1.0))
            klt = float(bc.get("k_lt", 1.0))
            eq1 = (pu / pdy) + ky * (cmy * my / mdy) + klt * (mz / mdz)
            eq2 = (pu / pdz) + 0.6 * ky * (cmy * my / mdy) + kz * (cmz * mz / mdz)
            ur_ind = max(eq1, eq2)
            if "ur_max" in bc:
                deltas.append(
                    compare_check_delta(
                        "beam_column_ur_max",
                        float(bc["ur_max"]),
                        ur_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # ------------------------------------------------------------------
        # 6. Extended End-Plate Prying Independent Check (IS 800 Cl. 10.4.7)
        # ------------------------------------------------------------------
        ep = solver_results.get("end_plate")
        if isinstance(ep, dict) and all(k in ep for k in ("mu_knm", "db_mm", "tfb_mm", "nt_bolts", "tep_mm", "lv_mm", "e_mm", "be_mm", "fy_plate_mpa", "fub_mpa")):
            hf = float(ep["db_mm"]) - float(ep["tfb_mm"])
            ff_kn = (abs(float(ep["mu_knm"])) * 1e6 / hf + abs(float(ep.get("pu_kn", 0.0))) * 500.0) / 1000.0
            te_kn = ff_kn / float(ep["nt_bolts"])
            beta = float(ep.get("beta", 1.0))
            eta = float(ep.get("eta", 1.5))
            f0 = 0.70 * float(ep["fub_mpa"])
            tep = float(ep["tep_mm"])
            lv = float(ep["lv_mm"])
            e = float(ep["e_mm"])
            be = float(ep["be_mm"])
            le = min(e, 1.1 * tep * math.sqrt(beta * f0 / float(ep["fy_plate_mpa"])))
            q_n = max(0.0, (lv / (2.0 * le)) * (te_kn * 1000.0 - (beta * eta * f0 * be * (tep**4)) / (27.0 * le * (lv**2))))
            tb_ind = te_kn + q_n / 1000.0
            if "q_prying_kn" in ep:
                deltas.append(
                    compare_check_delta(
                        "end_plate_prying_q_kn",
                        float(ep["q_prying_kn"]),
                        q_n / 1000.0,
                        tolerance=self.rel_tolerance,
                    )
                )
            if "tb_kn" in ep:
                deltas.append(
                    compare_check_delta(
                        "end_plate_bolt_tb_kn",
                        float(ep["tb_kn"]),
                        tb_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        # ------------------------------------------------------------------
        # 7. Base Plate, CCD 35-deg Cone & Shear Lug Independent Check
        # ------------------------------------------------------------------
        bp = solver_results.get("base_plate")
        if isinstance(bp, dict) and all(k in bp for k in ("pu_kn", "mu_knm", "lp_mm", "bp_mm", "fck_mpa", "f_mm")):
            pu_n = float(bp["pu_kn"]) * 1000.0
            mu_nmm = abs(float(bp["mu_knm"])) * 1e6
            e_mm = mu_nmm / max(abs(pu_n), 1e-6)
            lp = float(bp["lp_mm"])
            bp_w = float(bp["bp_mm"])
            fck = float(bp["fck_mpa"])
            f_mm = float(bp["f_mm"])
            qmax = 0.60 * fck * bp_w
            if e_mm > lp / 6.0:
                b_t = f_mm + 0.5 * lp
                y_ind = b_t - math.sqrt(max(0.0, b_t**2 - 2.0 * pu_n * (e_mm + f_mm) / qmax))
                tu_ind = max(0.0, (qmax * y_ind - pu_n) / 1000.0)
                if "bearing_length_y_mm" in bp:
                    deltas.append(
                        compare_check_delta(
                            "base_plate_y_mm",
                            float(bp["bearing_length_y_mm"]),
                            y_ind,
                            tolerance=self.rel_tolerance,
                        )
                    )
                if "tu_total_kn" in bp:
                    deltas.append(
                        compare_check_delta(
                            "base_plate_tu_kn",
                            float(bp["tu_total_kn"]),
                            tu_ind,
                            tolerance=self.rel_tolerance,
                        )
                    )
            if all(k in bp for k in ("hef_mm", "ac_n_mm2", "ac_n0_mm2", "psi_sn", "nrd_c_kn")):
                k1 = 7.7 if bp.get("cracked_concrete", True) else 11.0
                nrd_ind = (
                    k1
                    * math.sqrt(fck)
                    * (float(bp["hef_mm"]) ** 1.5)
                    * (float(bp["ac_n_mm2"]) / float(bp["ac_n0_mm2"]))
                    * float(bp["psi_sn"])
                ) / (_GAMMA_MC_CCD * 1000.0)
                deltas.append(
                    compare_check_delta(
                        "base_plate_ccd_nrd_c_kn",
                        float(bp["nrd_c_kn"]),
                        nrd_ind,
                        tolerance=self.rel_tolerance,
                    )
                )

        lug = solver_results.get("shear_lug")
        if isinstance(lug, dict) and all(k in lug for k in ("v_lug_kn", "tg_grout_mm", "dlug_mm", "blug_mm", "tlug_mm", "fy_mpa")):
            mlug_ind = float(lug["v_lug_kn"]) * (float(lug["tg_grout_mm"]) + 0.5 * float(lug["dlug_mm"])) / 1000.0
            md_lug_ind = ((float(lug["blug_mm"]) * (float(lug["tlug_mm"]) ** 2) / 4.0) * float(lug["fy_mpa"])) / (_GAMMA_M0 * 1e6)
            if "mlug_knm" in lug:
                deltas.append(
                    compare_check_delta("shear_lug_mlug_knm", float(lug["mlug_knm"]), mlug_ind, tolerance=self.rel_tolerance)
                )
            if "md_lug_knm" in lug:
                deltas.append(
                    compare_check_delta("shear_lug_md_lug_knm", float(lug["md_lug_knm"]), md_lug_ind, tolerance=self.rel_tolerance)
                )

        # ------------------------------------------------------------------
        # 8. Footing Bearing & Top/Bottom Rebar Mat Flexural Adequacy
        # ------------------------------------------------------------------
        fdn = solver_results.get("footing")
        if isinstance(fdn, dict) and all(k in fdn for k in ("p_total_kn", "l_m", "b_m", "sbc_kpa")):
            L_f = float(fdn["l_m"])
            B_f = float(fdn["b_m"])
            m_ov = abs(float(fdn.get("m_knm", 0.0)))
            q_avg = float(fdn["p_total_kn"]) / (L_f * B_f)
            q_max_ind = q_avg + (6.0 * m_ov) / (B_f * L_f * L_f)
            if "q_max_kpa" in fdn:
                deltas.append(
                    compare_check_delta("footing_q_max_kpa", float(fdn["q_max_kpa"]), q_max_ind, tolerance=self.rel_tolerance)
                )
            if q_max_ind > float(fdn["sbc_kpa"]):
                deltas.append(
                    IndependentCheckDelta(
                        check_id="footing_sbc_adequacy",
                        primary_value=q_max_ind,
                        independent_value=float(fdn["sbc_kpa"]),
                        rel_diff=compute_relative_diff(q_max_ind, float(fdn["sbc_kpa"])),
                        tolerance=self.rel_tolerance,
                        passed=False,
                        note=f"Footing bearing {q_max_ind:.1f} kPa exceeds SBC {float(fdn['sbc_kpa']):.1f} kPa.",
                    )
                )
            if all(k in fdn for k in ("ast_bottom_mm2_m", "d_eff_mm", "fy_rebar_mpa", "fck_mpa", "mu_slab_knm_m")):
                ast = float(fdn["ast_bottom_mm2_m"])
                fy_r = float(fdn["fy_rebar_mpa"])
                fck_f = float(fdn["fck_mpa"])
                d_eff = float(fdn["d_eff_mm"])
                xu = min(0.46 * d_eff, (0.87 * fy_r * ast) / (0.36 * fck_f * 1000.0))
                md_foot = (0.87 * fy_r * ast * (d_eff - 0.416 * xu)) / 1e6
                if "md_foot_knm_m" in fdn:
                    deltas.append(
                        compare_check_delta(
                            "footing_rebar_md_knm_m",
                            float(fdn["md_foot_knm_m"]),
                            md_foot,
                            tolerance=self.rel_tolerance,
                        )
                    )
                if float(fdn["mu_slab_knm_m"]) > md_foot:
                    deltas.append(
                        IndependentCheckDelta(
                            check_id="footing_rebar_flexure",
                            primary_value=float(fdn["mu_slab_knm_m"]),
                            independent_value=md_foot,
                            rel_diff=compute_relative_diff(float(fdn["mu_slab_knm_m"]), md_foot),
                            tolerance=self.rel_tolerance,
                            passed=False,
                            note="Footing bottom rebar mat flexural capacity insufficient.",
                        )
                    )

        # ------------------------------------------------------------------
        # 9. Mass Reconciliation M = rho * V_net (rho = 7850 kg/m^3)
        # ------------------------------------------------------------------
        mass_rel_diff = 0.0
        primary_mass_kg = solver_results.get("bom_mass_kg", solver_results.get("total_steel_mass_kg"))
        if primary_mass_kg is None and isinstance(document.get("bom"), dict):
            primary_mass_kg = document["bom"].get("total_steel_mass_kg")

        v_net_m3: float | None = None
        if "net_volume_m3" in solver_results:
            v_net_m3 = float(solver_results["net_volume_m3"])
        elif "total_net_volume_m3" in solver_results:
            v_net_m3 = float(solver_results["total_net_volume_m3"])
        elif "net_volume_mm3" in solver_results:
            v_net_m3 = float(solver_results["net_volume_mm3"]) * 1e-9
        elif isinstance(document.get("bom"), dict) and "net_volume_m3" in document["bom"]:
            v_net_m3 = float(document["bom"]["net_volume_m3"])
        elif isinstance(document.get("components"), list) and document["components"]:
            v_sum = sum(float(c.get("volume_m3", 0.0)) for c in document["components"] if isinstance(c, dict) and c.get("volume_m3") is not None)
            if v_sum > 0.0:
                v_net_m3 = v_sum

        if primary_mass_kg is not None and v_net_m3 is not None:
            ind_mass_kg = _RHO_STEEL_KG_M3 * v_net_m3
            mass_rel_diff = compute_relative_diff(float(primary_mass_kg), ind_mass_kg)
            deltas.append(
                compare_check_delta(
                    "mass_reconciliation_kg",
                    float(primary_mass_kg),
                    ind_mass_kg,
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
