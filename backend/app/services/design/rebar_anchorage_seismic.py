"""Anchorage, Development Length (Ld), Lap Splices & Seismic Confinement Detailing Engine (Handbook Ch. 4, 5, 6).

Implements multi-standard calculations (IS 456:2000 + IS 13920:2016, ACI CODE-318-25,
BS EN 1992-1-1 / BS 8666, EN 1992-1-1 / EN 1998-1) without hardcoding universal 40d/50d values.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from app.core.engineering_constants import (
    CONCRETE_GRADES_IS456,
    REBAR_GRADES_MPA,
    is456_development_length_mm,
)
from app.domain.rebar_standards import CodeProfile, resolve_code_profile


def _concrete_fck_mpa(grade: str) -> float:
    g = (grade or "M35").upper().strip()
    digits = "".join(ch for ch in g if ch.isdigit())
    if g.startswith("C") and digits:
        return float(digits[:2])
    return float(digits) if digits else 35.0


def compute_development_and_lap(
    *,
    profile: CodeProfile | None = None,
    code_profile_id: str | None = None,
    concrete_grade: str = "M35",
    rebar_grade: str = "Fe500D",
    bar_dia_mm: float = 20.0,
    stress_state: Literal["tension", "compression"] = "tension",
    is_top_bar: bool = False,
    epoxy_coated: bool = False,
    lightweight_concrete: bool = False,
    bundle_count: int = 1,
    splice_pct_at_section: float = 50.0,
    deformed_bar: bool = True,
) -> dict[str, Any]:
    """Compute required development length Ld, 90-deg hook Ldh, tension/compression lap Llap & stagger."""
    cp = profile or resolve_code_profile(code_profile_id)
    d = max(6.0, float(bar_dia_mm))
    fck = max(20.0, _concrete_fck_mpa(concrete_grade))
    fy = cp.yield_mpa_by_grade.get(rebar_grade, 500.0 if cp.jurisdiction != "US" else 414.0)
    n_bun = max(1, min(4, int(bundle_count)))
    bundle_fac = cp.bundled_ld_factors.get(n_bun, 1.33)
    top_fac = 1.30 if is_top_bar else 1.0
    epoxy_fac = 1.20 if epoxy_coated else 1.0
    lw_fac = 1.33 if lightweight_concrete else 1.0

    if cp.jurisdiction == "IN":
        # IS 456:2000 Cl. 26.2.1: Ld = (phi * sigma_s) / (4 * tau_bd)
        tau_key = f"M{int(min(40, max(20, (int(fck) // 5) * 5)))}"
        base_grade = {"Fe415D": "Fe415", "Fe600": "Fe550D"}.get(rebar_grade, rebar_grade)
        if tau_key in CONCRETE_GRADES_IS456 and base_grade in REBAR_GRADES_MPA:
            ld_calc = is456_development_length_mm(
                d,
                tau_key,
                base_grade,
                deformed=deformed_bar,
                in_compression=(stress_state == "compression"),
                bundle_count=n_bun,
            )
            tau_eff = ld_calc["tau_bd_eff_mpa"]
            grade_scale = fy / REBAR_GRADES_MPA[base_grade]["fy"]
            ld_mm = round(ld_calc["ld_mm"] * grade_scale * top_fac, 1)
        else:
            tau_plain = cp.plain_bond_tau_bd_mpa.get(tau_key, 1.7)
            tau_eff = tau_plain * (cp.deformed_bond_multiplier if deformed_bar else 1.0)
            if stress_state == "compression":
                tau_eff *= cp.compression_bond_multiplier
            sigma_s = 0.87 * fy
            ld_base = (d * sigma_s) / (4.0 * tau_eff)
            ld_mm = round(ld_base * bundle_fac * top_fac, 1)
        # 90-deg standard hook anchorage value = 8d equivalent toward straight portion (IS 456 Cl. 26.2.2.1)
        ldh_straight_min_mm = round(max(12.0 * d, ld_mm - 8.0 * d), 1)
        if stress_state == "compression":
            lap_mm = round(max(ld_mm, 24.0 * d), 1)
            splice_class = "IS 456 Cl. 26.2.5.1(c) Compression Lap"
        else:
            high_splice_mult = 1.3 if splice_pct_at_section > 50.0 else 1.0
            lap_mm = round(max(ld_mm * high_splice_mult, 30.0 * d), 1)
            splice_class = "IS 456 Cl. 26.2.5.1(a) Flexural Tension Lap"
        formula_str = f"Ld = ({d:.0f} * 0.87*{fy:.0f}) / (4 * {tau_eff:.2f}) * bundle({bundle_fac:.2f}) * pos({top_fac:.2f})"
        clause = "IS 456:2000 Cl. 26.2.1 & Cl. 26.2.5"
    elif cp.jurisdiction == "US":
        # ACI CODE-318-25 Cl. 25.4.2.3 & Cl. 25.4.3 (standard hook) & Cl. 25.5 (lap)
        psi_s = 0.8 if d <= 19.5 else 1.0
        psi_g = 1.0 if fy <= 420.0 else 1.15
        lam = 0.75 if lightweight_concrete else 1.0
        # Assume confinement term (cb + Ktr)/db = 2.0 (conservative typical cover + stirrups)
        if stress_state == "compression":
            ld_mm = round(max(0.24 * fy * d / (lam * math.sqrt(fck)), 0.043 * fy * d, 200.0) * bundle_fac, 1)
            ldh_straight_min_mm = ld_mm
            lap_mm = round(max(0.071 * fy * d, 300.0), 1)
            splice_class = "ACI 318-25 Cl. 25.5.5 Compression Lap"
        else:
            ld_base = (fy / (1.1 * lam * math.sqrt(fck))) * ((top_fac * epoxy_fac * psi_s * psi_g) / 2.0) * d
            ld_mm = round(max(300.0, ld_base * bundle_fac), 1)
            ldh_straight_min_mm = round(max(8.0 * d, 150.0, 0.24 * fy * epoxy_fac * d / (lam * math.sqrt(fck))), 1)
            mult = 1.3 if splice_pct_at_section > 50.0 else 1.0
            lap_mm = round(max(300.0, ld_mm * mult), 1)
            splice_class = "ACI 318-25 Class B Tension Lap (1.3 ld)" if mult > 1.0 else "ACI 318-25 Class A Tension Lap (1.0 ld)"
        formula_str = f"ACI 318-25 ld with fy={fy:.0f} MPa, fc'={fck:.0f} MPa, psi_t={top_fac:.2f}, bundle={bundle_fac:.2f}"
        clause = "ACI CODE-318-25 Cl. 25.4.2, 25.4.3 & 25.5"
    else:
        # EN 1992-1-1 / BS EN 1992-1-1 §8.4 & §8.7
        fctk005 = 0.7 * 0.30 * (fck ** (2.0 / 3.0)) if fck <= 50.0 else 0.7 * 2.12 * math.log(1.0 + (fck + 8.0) / 10.0)
        fctd = fctk005 / 1.5
        eta1 = 0.7 if is_top_bar else 1.0
        eta2 = 1.0 if d <= 32.0 else (132.0 - d) / 100.0
        fbd = 2.25 * eta1 * eta2 * fctd
        sigma_sd = fy / 1.15
        lb_rqd = (d / 4.0) * (sigma_sd / max(0.5, fbd))
        alpha_cd = 0.85 if stress_state == "compression" else 1.0
        ld_mm = round(max(10.0 * d, 100.0, lb_rqd * alpha_cd * bundle_fac), 1)
        ldh_straight_min_mm = round(max(10.0 * d, 100.0, 0.7 * lb_rqd), 1)
        alpha6 = min(1.5, max(1.0, math.sqrt(max(25.0, splice_pct_at_section) / 25.0)))
        lap_mm = round(max(15.0 * d, 200.0, lb_rqd * alpha_cd * alpha6 * bundle_fac), 1)
        splice_class = f"EN 1992-1-1 §8.7 Lap (alpha6={alpha6:.2f})"
        formula_str = f"fbd={fbd:.2f} MPa, lb,rqd={lb_rqd:.1f} mm, alpha6={alpha6:.2f}"
        clause = cp.anchorage_clause

    stagger_c2c_mm = round(1.3 * lap_mm, 1)
    return {
        "code_profile_id": cp.profile_id,
        "clause_ref": clause,
        "concrete_grade": concrete_grade,
        "rebar_grade": rebar_grade,
        "bar_dia_mm": d,
        "stress_state": stress_state,
        "development_length_ld_mm": ld_mm,
        "development_ld_d_ratio": round(ld_mm / d, 1),
        "hook_embedment_ldh_mm": ldh_straight_min_mm,
        "lap_length_mm": lap_mm,
        "lap_d_ratio": round(lap_mm / d, 1),
        "required_stagger_c2c_mm": stagger_c2c_mm,
        "max_pct_lapped_same_section": 50.0,
        "splice_class": splice_class,
        "formula": formula_str,
        "permitted_splice_zone_note": (
            "Splice outside plastic hinge confinement zones (l_o / 2d) and never inside beam-column joint core."
        ),
    }


def compute_seismic_confinement_spec(
    *,
    profile: CodeProfile | None = None,
    code_profile_id: str | None = None,
    member_type: Literal["beam", "column", "slab", "pile_cap", "footing", "shear_wall", "pile", "prestressed_girder"] = "column",
    width_mm: float = 450.0,
    depth_mm: float = 450.0,
    clear_span_or_height_mm: float = 3500.0,
    cover_mm: float = 40.0,
    main_bar_dia_mm: float = 20.0,
    tie_dia_mm: float = 10.0,
    concrete_grade: str = "M35",
    rebar_grade: str = "Fe500D",
    seismic_zone: str | None = "III",
    longitudinal_bar_coords_mm: list[tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """Compute zone lengths, tie/stirrup spacing limits, hook geometry, and crosstie restraint requirements."""
    cp = profile or resolve_code_profile(code_profile_id)
    z_up = (seismic_zone or "III").upper().strip()
    seismic_active = z_up not in ("NONE", "N/A", "0", "I", "LOW")
    fck = max(20.0, _concrete_fck_mpa(concrete_grade))
    fy = cp.yield_mpa_by_grade.get(rebar_grade, 500.0)
    b_min = min(float(width_mm), float(depth_mm))
    d_max = max(float(width_mm), float(depth_mm))
    m_type = member_type.lower()

    if m_type in ("column", "pile"):
        if m_type == "pile":
            lo_mm = round(max(3.0 * d_max, 1800.0 if seismic_active else 1000.0), 1)
        else:
            lo_mm = round(max(d_max, clear_span_or_height_mm / 6.0, cp.seismic_col_lo_min_mm), 1)
        so_raw = min(
            b_min / cp.seismic_col_so_b_divisor,
            cp.seismic_col_so_db_mult * main_bar_dia_mm,
            cp.seismic_col_so_max_mm,
        )
        so_mm = round(max(75.0, min(so_raw, 100.0 if cp.jurisdiction == "IN" else cp.seismic_col_so_max_mm)), 1)
        mid_max_mm = round(min(b_min, 16.0 * main_bar_dia_mm, cp.column_tie_max_spacing_mm), 1)
        first_offset_mm = 50.0
        hook_angle = cp.seismic_beam_hook_angle_deg if seismic_active else 90.0
        hook_tail_mm = round(max(cp.seismic_beam_hook_min_d * tie_dia_mm, cp.seismic_beam_hook_min_mm), 1)

        # Evaluate perimeter bar-to-bar clear spacing along X and Y faces for crosstie restraint (Fig 3.1)
        dk = max(120.0, b_min - 2.0 * cover_mm - 2.0 * tie_dia_mm)
        h_core = max(120.0, float(depth_mm) - 2.0 * cover_mm - tie_dia_mm)
        b_core = max(120.0, float(width_mm) - 2.0 * cover_mm - tie_dia_mm)
        ash_req_mm2 = round(
            0.18 * (so_mm * h_core) * (fck / fy) * ((float(width_mm) * float(depth_mm)) / max(10000.0, b_core * h_core) - 1.0)
            if cp.jurisdiction == "IN"
            else 0.09 * so_mm * h_core * (fck / fy),
            1,
        )

        # Determine unrestrained bar gaps > column_unsupported_bar_limit_mm
        needs_crossties = False
        max_face_gap_mm = 0.0
        if longitudinal_bar_coords_mm and len(longitudinal_bar_coords_mm) >= 4:
            xs_u = sorted({round(p[0], 1) for p in longitudinal_bar_coords_mm})
            ys_u = sorted({round(p[1], 1) for p in longitudinal_bar_coords_mm})
            dx_max = max((xs_u[i + 1] - xs_u[i] for i in range(len(xs_u) - 1)), default=0.0)
            dy_max = max((ys_u[i + 1] - ys_u[i] for i in range(len(ys_u) - 1)), default=0.0)
            max_face_gap_mm = round(max(dx_max, dy_max), 1)
            needs_crossties = max_face_gap_mm > cp.column_unsupported_bar_limit_mm or len(longitudinal_bar_coords_mm) >= 8
        elif d_max - 2.0 * cover_mm > cp.column_unsupported_bar_limit_mm:
            needs_crossties = True
            max_face_gap_mm = round(d_max - 2.0 * cover_mm, 1)

        return {
            "member_type": m_type,
            "code_profile_id": cp.profile_id,
            "clause_ref": cp.seismic_clause,
            "seismic_active": seismic_active,
            "confinement_zone_length_mm": lo_mm,
            "confinement_spacing_max_mm": so_mm if seismic_active else mid_max_mm,
            "mid_zone_spacing_max_mm": mid_max_mm,
            "first_tie_offset_max_mm": first_offset_mm,
            "hook_angle_deg": hook_angle,
            "hook_tail_min_mm": hook_tail_mm,
            "joint_core_hoop_max_spacing_mm": 150.0,
            "required_ash_mm2": max(0.0, ash_req_mm2),
            "crosstie_limit_mm": cp.column_unsupported_bar_limit_mm,
            "max_face_bar_spacing_mm": max_face_gap_mm,
            "crossties_required": needs_crossties,
            "lap_prohibited_in_confinement_zone": seismic_active,
            "lap_confinement_spacing_max_mm": so_mm,
        }

    if m_type in ("beam", "girder", "prestressed_girder"):
        d_eff = max(120.0, float(depth_mm) - cover_mm - tie_dia_mm - main_bar_dia_mm * 0.5)
        lo_mm = round(cp.seismic_beam_hinge_d_mult * d_eff, 1)
        so_raw = min(d_eff / 4.0, 8.0 * main_bar_dia_mm, 100.0)
        so_mm = round(max(75.0, so_raw), 1)
        mid_max_mm = round(min(d_eff * 0.5, cp.beam_stirrup_max_mid_mm), 1)
        hook_angle = cp.seismic_beam_hook_angle_deg if seismic_active else 90.0
        hook_tail_mm = round(max(cp.seismic_beam_hook_min_d * tie_dia_mm, cp.seismic_beam_hook_min_mm), 1)
        return {
            "member_type": m_type,
            "code_profile_id": cp.profile_id,
            "clause_ref": cp.seismic_clause,
            "seismic_active": seismic_active,
            "confinement_zone_length_mm": lo_mm,
            "confinement_spacing_max_mm": so_mm if seismic_active else mid_max_mm,
            "mid_zone_spacing_max_mm": mid_max_mm,
            "first_tie_offset_max_mm": cp.seismic_beam_first_stirrup_max_mm,
            "hook_angle_deg": hook_angle,
            "hook_tail_min_mm": hook_tail_mm,
            "min_positive_to_negative_ratio": cp.seismic_beam_min_pos_neg_ratio,
            "side_face_web_bars_required": float(depth_mm) > cp.beam_side_face_web_depth_mm,
            "side_face_web_threshold_mm": cp.beam_side_face_web_depth_mm,
            "lap_prohibited_in_confinement_zone": seismic_active,
        }

    if m_type == "shear_wall":
        t_w = min(float(width_mm), float(depth_mm))
        l_w = max(float(width_mm), float(depth_mm))
        l_be = round(max(0.15 * l_w, 1.5 * t_w, 450.0), 1)
        so_mm = round(min(t_w / 3.0 if cp.jurisdiction == "IN" else t_w / 2.0, 6.0 * main_bar_dia_mm, 100.0), 1)
        return {
            "member_type": m_type,
            "code_profile_id": cp.profile_id,
            "clause_ref": cp.seismic_clause,
            "seismic_active": seismic_active,
            "boundary_element_length_mm": l_be,
            "confinement_spacing_max_mm": max(75.0, so_mm),
            "mid_zone_spacing_max_mm": round(min(l_w / 5.0, 3.0 * t_w, 450.0), 1),
            "double_curtain_required": t_w >= 200.0 or seismic_active,
            "hook_angle_deg": 135.0 if seismic_active else 90.0,
            "hook_tail_min_mm": round(max(10.0 * tie_dia_mm, 75.0), 1),
        }

    return {
        "member_type": m_type,
        "code_profile_id": cp.profile_id,
        "clause_ref": cp.cover_clause,
        "seismic_active": seismic_active,
        "max_spacing_mm": round(min(cp.slab_max_spacing_mm, cp.slab_max_spacing_factor_d * float(depth_mm)), 1),
        "hook_angle_deg": 90.0,
        "hook_tail_min_mm": round(max(8.0 * main_bar_dia_mm, 75.0), 1),
    }
