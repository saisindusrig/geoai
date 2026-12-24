"""Math-to-BIM Validation Gates 1-3 for Structural Steel (IS 800:2007 / AISC 360).

Gate 1 — Solver-to-BIM Traceability & Overstress Lock:
  Every primary steel member and connection carries {governing_limit_state, demand, resistance, UR_max}.
  Any component with UR_max > 1.0 or gate1_locked=True sets a hard lock that blocks release/export.

Gate 2 — Constructability & Wrench Clearance Audit:
  Verifies bolt pitch (>= 2.5*d), edge distance (>= 1.5*d0 rolled / >= 1.7*d0 sheared),
  wrench clearance (>= 110 mm), shank grip vs thread run-out, and erection shim clearance (>= 5 mm).

Gate 3 — Mass, Volume & Center of Gravity Reconciliation:
  Exact float64 integration at 7850 kg/m3 (7.85e-6 kg/mm3) reconciling reported mass vs net volume
  within 0.5% tolerance, plus finite (Xcg, Ycg, Zcg) computation across all steel parts.
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import STEEL_DENSITY_KG_M3
from app.services.design.editable_model import expand_occurrence_patterns
from app.services.design.steel_constants import bolt_clearance_hole_mm

STEEL_DENSITY_KG_MM3: float = float(STEEL_DENSITY_KG_M3) * 1e-9  # 7.85e-6 kg/mm3

_STEEL_LAYERS = frozenset(
    {
        "steel",
        "columns",
        "beams",
        "rafters",
        "trusses",
        "bracing",
        "purlins",
        "girts",
        "base_plates",
        "gusset_plates",
        "connections",
        "crane_girders",
        "stairs",
    }
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SteelGateViolation(_StrictModel):
    gate: str
    code: str
    component_id: str
    severity: str = "critical"
    message: str


class MathToBimGateReport(_StrictModel):
    passed: bool
    gate1_passed: bool
    gate1_locked: bool
    gate2_passed: bool
    gate3_passed: bool
    checked_steel_components: int = Field(ge=0)
    max_ur: float = Field(ge=0.0)
    total_net_volume_mm3: float = Field(ge=0.0)
    total_net_mass_kg: float = Field(ge=0.0)
    cg_xyz_m: list[float]
    violations: list[SteelGateViolation] = Field(default_factory=list)


def _meta(comp: dict[str, Any]) -> dict[str, Any]:
    m = comp.get("metadata")
    if isinstance(m, dict):
        return m
    geom = comp.get("geometry")
    if isinstance(geom, dict) and isinstance(geom.get("metadata"), dict):
        return geom["metadata"]
    return {}


def _is_primary_steel_component(comp: dict[str, Any]) -> bool:
    layer = str(comp.get("layer") or comp.get("category") or "").strip().lower()
    mat_fam = str(comp.get("material_family") or "").strip().lower()
    if not mat_fam and isinstance(comp.get("material"), dict):
        mat_fam = str(comp["material"].get("family") or "").strip().lower()
    m = _meta(comp)
    if layer in ("rebar_cages", "bolts_fasteners", "shear_studs", "blinding", "grout_bed", "pedestals", "footings"):
        return False
    if m.get("rebar_mat") or m.get("rebar_cage") or m.get("anchor_bolt_group"):
        return False
    if m.get("steel_profile") or m.get("piece_mark") or m.get("math_to_bim"):
        return True
    if mat_fam == "steel" and layer in _STEEL_LAYERS:
        return True
    return False


def _extract_center_m(comp: dict[str, Any]) -> tuple[float, float, float]:
    m = _meta(comp)
    cg = m.get("cg_xyz_m")
    if isinstance(cg, (list, tuple)) and len(cg) >= 3 and all(math.isfinite(float(v)) for v in cg[:3]):
        return (float(cg[0]), float(cg[1]), float(cg[2]))
    tf = comp.get("transform")
    if isinstance(tf, dict) and isinstance(tf.get("position"), (list, tuple)) and len(tf["position"]) >= 3:
        pos = tf["position"]
        return (float(pos[0]), float(pos[1]), float(pos[2]))
    c = comp.get("center")
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        return (float(c[0]), float(c[1]), float(c[2]))
    return (0.0, 0.0, 0.0)


def _finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _is_cast_in_anchor_hole(comp: dict[str, Any], cc: dict[str, Any] | None, m: dict[str, Any]) -> bool:
    if cc and cc.get("hole_category") == "cast_in_anchor":
        return True
    if m.get("hole_category") == "cast_in_anchor" or m.get("column_baseplate") or m.get("anchor_bolt") or m.get("anchor_bolt_group"):
        return True
    layer = str(comp.get("layer") or comp.get("category") or "").strip().lower()
    if layer in ("base_plates", "base_plate"):
        return True
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    u_id = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
    cat_id = str(comp.get("catalog_id") or u_id.get("catalog_id") or "").lower()
    u_prof = str((univ.get("geometry") or {}).get("profile") or "").lower()
    return "anchor" in cat_id or u_prof == "anchor_bolt"


def _extract_bolt_diameter_mm(comp: dict[str, Any], m: dict[str, Any], univ: dict[str, Any]) -> float | None:
    u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
    for cand in (
        m.get("bolt_dia_mm"),
        m.get("bolt_diameter_mm"),
        u_geom.get("nominal_dia_mm"),
        u_geom.get("diameter_mm"),
    ):
        v = _finite_float(cand)
        if v is not None and v > 0.0:
            return v
    u_id = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
    var_str = str(u_id.get("variant") or m.get("variant_id") or "")
    import re as _re
    match = _re.search(r"\bM(\d{2})\b", var_str, _re.IGNORECASE)
    if match:
        return float(match.group(1))
    return None


def evaluate_math_to_bim_gates(
    document: dict[str, Any],
    *,
    require_completeness: bool = False,
) -> dict[str, Any]:
    """Run Math-to-BIM Gates 1, 2, and 3 on a document or component list."""
    if isinstance(document, dict) and document.get("occurrence_patterns"):
        components = expand_occurrence_patterns(document)
    else:
        components = list(document.get("components") or document.get("objects") or [])
    comp_by_id: dict[str, dict[str, Any]] = {
        str(c.get("id")): c for c in components if isinstance(c, dict) and c.get("id")
    }
    violations: list[SteelGateViolation] = []
    gate1_ok = True
    gate1_locked = False
    gate2_ok = True
    gate3_ok = True
    max_ur = 0.0
    checked_count = 0

    total_vol_mm3 = 0.0
    total_mass_kg = 0.0
    weighted_cg = [0.0, 0.0, 0.0]

    for idx, comp in enumerate(components):
        if not isinstance(comp, dict) or comp.get("visible") is False:
            continue
        cid = str(comp.get("id") or comp.get("name") or f"components[{idx}]")
        m = _meta(comp)
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
        u_qty = univ.get("quantities") if isinstance(univ.get("quantities"), dict) else {}
        is_steel = _is_primary_steel_component(comp)

        # ---- Gate 1: Solver-to-BIM Traceability & UR_max Lock ----
        mtb = m.get("math_to_bim") if isinstance(m.get("math_to_bim"), dict) else None
        ur_raw = (
            mtb.get("UR_max")
            if mtb and mtb.get("UR_max") is not None
            else (mtb.get("utilization_ratio") if mtb else m.get("UR_max", m.get("utilization_ratio")))
        )
        ur_val = _finite_float(ur_raw)
        explicit_lock = bool(m.get("gate1_locked") or (mtb and mtb.get("gate1_locked")))

        if ur_raw is not None and ur_val is None:
            gate1_ok = False
            gate1_locked = True
            violations.append(
                SteelGateViolation(
                    gate="math_to_bim_gate1",
                    code="GATE1_NON_FINITE_UR",
                    component_id=cid,
                    message=f"Component '{cid}' has non-finite UR_max={ur_raw!r} — Gate 1 release locked.",
                )
            )
        elif ur_val is not None:
            max_ur = max(max_ur, ur_val)
            if ur_val > 1.0 + 1e-6 or ur_val < 0.0:
                gate1_ok = False
                gate1_locked = True
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate1",
                        code="GATE1_OVERSTRESS_LOCK",
                        component_id=cid,
                        message=f"Component '{cid}' has UR_max={ur_val:.3f} > 1.0 — Gate 1 release locked.",
                    )
                )
        if explicit_lock:
            gate1_ok = False
            gate1_locked = True
            violations.append(
                SteelGateViolation(
                    gate="math_to_bim_gate1",
                    code="GATE1_LOCKED",
                    component_id=cid,
                    message=f"Component '{cid}' carries explicit Gate 1 lock.",
                )
            )

        if require_completeness and is_steel:
            if not isinstance(mtb, dict):
                gate1_ok = False
                gate1_locked = True
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate1",
                        code="GATE1_MISSING_TRACEABILITY",
                        component_id=cid,
                        message=f"Steel component '{cid}' is missing metadata.math_to_bim traceability.",
                    )
                )
            else:
                gls = str(mtb.get("governing_limit_state") or "").strip()
                demand = mtb.get("demand")
                resistance = mtb.get("resistance")
                if not gls or demand is None or resistance is None or ur_val is None:
                    gate1_ok = False
                    gate1_locked = True
                    violations.append(
                        SteelGateViolation(
                            gate="math_to_bim_gate1",
                            code="GATE1_INCOMPLETE_TRACEABILITY",
                            component_id=cid,
                            message=(
                                f"Steel component '{cid}' math_to_bim requires governing_limit_state, "
                                "demand, resistance, and UR_max."
                            ),
                        )
                    )

        # ---- Gate 2: Constructability, Bolt Pitch/Edge, Wrench, Shim & 0.0 mm Bolt-to-Hole Clearance ----
        cc = m.get("connection_clearance") if isinstance(m.get("connection_clearance"), dict) else None
        u_geom = univ.get("geometry") if isinstance(univ.get("geometry"), dict) else {}
        is_anchor = _is_cast_in_anchor_hole(comp, cc, m)
        if cc is not None:
            d_mm = _finite_float(cc.get("bolt_diameter_mm") or m.get("bolt_dia_mm"))
            d0_mm = _finite_float(cc.get("hole_diameter_mm"))
            u_d0_mm = _finite_float(u_geom.get("hole_dia_mm") or m.get("hole_dia_mm"))
            eff_d0 = d0_mm if d0_mm is not None else (u_d0_mm if u_d0_mm is not None else (bolt_clearance_hole_mm(d_mm) if d_mm and d_mm > 0 else None))
            pitch_mm = _finite_float(cc.get("pitch_mm"))
            edge_mm = _finite_float(cc.get("edge_distance_mm"))
            wrench_mm = _finite_float(cc.get("wrench_clearance_mm"))
            shim_mm = _finite_float(cc.get("erection_shim_mm"))
            grip_mm = _finite_float(cc.get("grip_length_mm"))
            bolt_len_mm = _finite_float(cc.get("bolt_length_mm"))
            edge_type = str(cc.get("edge_type") or "rolled").strip().lower()

            if d_mm is not None and d_mm > 0:
                if is_anchor:
                    for h_val in (d0_mm, u_d0_mm):
                        if h_val is not None and h_val < d_mm + 2.0 - 1e-6:
                            gate2_ok = False
                            violations.append(
                                SteelGateViolation(
                                    gate="math_to_bim_gate2",
                                    code="GATE2_ANCHOR_HOLE_UNDERSIZED",
                                    component_id=cid,
                                    message=f"Baseplate '{cid}' anchor hole {h_val:.1f} mm < anchor_dia+2 ({d_mm + 2.0:.1f} mm).",
                                )
                            )
                else:
                    expected_d0 = bolt_clearance_hole_mm(d_mm)
                    for h_label, h_val in (("connection_clearance.hole_diameter_mm", d0_mm), ("hole_dia_mm", u_d0_mm)):
                        if h_val is not None and abs(h_val - expected_d0) > 1e-6:
                            gate2_ok = False
                            violations.append(
                                SteelGateViolation(
                                    gate="math_to_bim_gate2",
                                    code="GATE2_BOLT_HOLE_MISMATCH",
                                    component_id=cid,
                                    message=(
                                        f"Component '{cid}' {h_label}={h_val:.2f} mm != expected {expected_d0:.2f} mm "
                                        f"for M{int(round(d_mm))} HSFG bolt (0.0 mm tolerance)."
                                    ),
                                )
                            )

            if d_mm is not None and d_mm > 0 and pitch_mm is not None and pitch_mm < 2.5 * d_mm - 1e-6:
                gate2_ok = False
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate2",
                        code="GATE2_PITCH_VIOLATION",
                        component_id=cid,
                        message=f"Component '{cid}' bolt pitch {pitch_mm:.1f} mm < 2.5*d ({2.5 * d_mm:.1f} mm).",
                    )
                )
            if eff_d0 is not None and eff_d0 > 0 and edge_mm is not None:
                min_edge = (1.7 if edge_type in ("sheared", "flame_cut", "flame-cut") else 1.5) * eff_d0
                if edge_mm < min_edge - 1e-6:
                    gate2_ok = False
                    violations.append(
                        SteelGateViolation(
                            gate="math_to_bim_gate2",
                            code="GATE2_EDGE_DISTANCE_VIOLATION",
                            component_id=cid,
                            message=f"Component '{cid}' edge distance {edge_mm:.1f} mm < {min_edge:.1f} mm.",
                        )
                    )
            if wrench_mm is not None and wrench_mm < 110.0 - 1e-6:
                gate2_ok = False
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate2",
                        code="GATE2_WRENCH_CLEARANCE_VIOLATION",
                        component_id=cid,
                        message=f"Component '{cid}' wrench clearance {wrench_mm:.1f} mm < 110.0 mm minimum.",
                    )
                )
            if cc.get("shank_grip_ok") is False or (
                grip_mm is not None and bolt_len_mm is not None and grip_mm > bolt_len_mm + 1e-6
            ):
                gate2_ok = False
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate2",
                        code="GATE2_SHANK_GRIP_VIOLATION",
                        component_id=cid,
                        message=f"Component '{cid}' bolt shank grip / thread run-out violation.",
                    )
                )
            if shim_mm is not None and shim_mm < 5.0 - 1e-6:
                gate2_ok = False
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate2",
                        code="GATE2_ERECTION_SHIM_VIOLATION",
                        component_id=cid,
                        message=f"Component '{cid}' erection shim clearance {shim_mm:.1f} mm < 5.0 mm minimum.",
                    )
                )

        # ---- Gate 2B: Cross-part HSFG Bolt-to-Host-Plate Hole 0.0 mm Parity ----
        u_prof = str(u_geom.get("profile") or "").lower()
        u_id = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
        cat_id = str(comp.get("catalog_id") or u_id.get("catalog_id") or "").lower()
        is_hsfg_fastener = (not is_anchor) and (
            bool(m.get("hsfg_bolt_group"))
            or u_prof in ("hex_bolt", "tc_bolt")
            or cat_id.startswith("hw.bolt.hsfg")
            or ("hsfg" in str(comp.get("name") or "").lower() and "bolt" in str(comp.get("name") or "").lower())
        )
        if is_hsfg_fastener and str(comp.get("layer") or comp.get("category") or "").lower() in ("bolts_fasteners", "fasteners", "bolts"):
            u_conn = univ.get("connections") if isinstance(univ.get("connections"), dict) else {}
            host_id = str(comp.get("host_component_id") or m.get("host_component_id") or u_conn.get("host_component_id") or "")
            bolt_d = _extract_bolt_diameter_mm(comp, m, univ)
            if host_id and host_id in comp_by_id and bolt_d is not None and bolt_d > 0:
                host_comp = comp_by_id[host_id]
                hm = _meta(host_comp)
                hu = host_comp.get("universal") if isinstance(host_comp.get("universal"), dict) else {}
                h_geom = hu.get("geometry") if isinstance(hu.get("geometry"), dict) else {}
                h_cc = hm.get("connection_clearance") if isinstance(hm.get("connection_clearance"), dict) else {}
                if not _is_cast_in_anchor_hole(host_comp, h_cc, hm):
                    expected_d0 = bolt_clearance_hole_mm(bolt_d)
                    for h_val in (
                        _finite_float(h_geom.get("hole_dia_mm")),
                        _finite_float(h_cc.get("hole_diameter_mm")),
                        _finite_float(hm.get("hole_dia_mm")),
                    ):
                        if h_val is not None and abs(h_val - expected_d0) > 1e-6:
                            gate2_ok = False
                            violations.append(
                                SteelGateViolation(
                                    gate="math_to_bim_gate2",
                                    code="GATE2_CROSS_PART_BOLT_HOLE_MISMATCH",
                                    component_id=cid,
                                    message=(
                                        f"Fastener '{cid}' (M{int(round(bolt_d))}, expected hole {expected_d0:.2f} mm) "
                                        f"mismatches host '{host_id}' hole_dia_mm={h_val:.2f} mm."
                                    ),
                                )
                            )
                            break

        # ---- Gate 3: Float64 Volume/Mass & CG Reconciliation ----
        if is_steel:
            checked_count += 1
            v_mm3 = _finite_float(m.get("net_volume_mm3"))
            if v_mm3 is None and _finite_float(m.get("net_volume_m3")) is not None:
                v_mm3 = float(m["net_volume_m3"]) * 1e9
            if v_mm3 is None and _finite_float(u_qty.get("volume_m3")) is not None:
                v_mm3 = float(u_qty["volume_m3"]) * 1e9
            if v_mm3 is None and _finite_float(m.get("steel_area_m2")) is not None and _finite_float(m.get("length_m")) is not None:
                v_mm3 = float(m["steel_area_m2"]) * float(m["length_m"]) * 1e9

            rep_mass = _finite_float(m.get("mass_kg"))
            if rep_mass is None:
                rep_mass = _finite_float(m.get("net_mass_kg"))
            if rep_mass is None:
                rep_mass = _finite_float(u_qty.get("mass_kg"))

            if v_mm3 is not None and v_mm3 > 0.0:
                exp_mass = float(v_mm3) * STEEL_DENSITY_KG_MM3
                if rep_mass is not None and rep_mass >= 0.0:
                    rel_err = abs(rep_mass - exp_mass) / max(exp_mass, 1e-6)
                    if rel_err > 0.005:
                        gate3_ok = False
                        violations.append(
                            SteelGateViolation(
                                gate="math_to_bim_gate3",
                                code="GATE3_MASS_MISMATCH",
                                component_id=cid,
                                message=(
                                    f"Component '{cid}' mass {rep_mass:.3f} kg mismatches 7.85e-6 * V_net "
                                    f"({exp_mass:.3f} kg, rel_err={rel_err:.4f} > 0.005)."
                                ),
                            )
                        )
                eff_mass = rep_mass if rep_mass is not None else exp_mass
                total_vol_mm3 += float(v_mm3)
                total_mass_kg += float(eff_mass)
                cg_pt = _extract_center_m(comp)
                weighted_cg[0] += eff_mass * cg_pt[0]
                weighted_cg[1] += eff_mass * cg_pt[1]
                weighted_cg[2] += eff_mass * cg_pt[2]
            elif require_completeness:
                gate3_ok = False
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate3",
                        code="GATE3_MISSING_VOLUME",
                        component_id=cid,
                        message=f"Steel component '{cid}' is missing net_volume_mm3 / mass_kg for Gate 3 reconciliation.",
                    )
                )

    if total_mass_kg > 0.0:
        cg_out = [round(weighted_cg[k] / total_mass_kg, 4) for k in range(3)]
    else:
        cg_out = [0.0, 0.0, 0.0]

    # ---- Gate 2C: DSTV .nc1 Hole Parity (count, 0.0 mm diameter, BO bounds) ----
    has_dstv_or_plate_assembly = bool(
        isinstance(document, dict)
        and (
            document.get("dstv_parts")
            or document.get("nc1")
            or document.get("nc1_files")
            or any(
                isinstance(c, dict)
                and (
                    (_meta(c).get("piece_mark") or _meta(c).get("PieceMark"))
                    and (
                        _meta(c).get("bolt_holes") is not None
                        or _meta(c).get("bolt_count") is not None
                        or _meta(c).get("hole_dia_mm") is not None
                        or isinstance(_meta(c).get("connection_clearance"), dict)
                        or str(c.get("layer") or c.get("category") or "").lower() in ("gusset_plates", "base_plates", "gusset_plate", "base_plate")
                        or str(_meta(c).get("steel_profile") or "").upper() == "PLATE"
                    )
                )
                for c in components
            )
        )
    )
    if has_dstv_or_plate_assembly:
        from app.services.exports.dstv_export import verify_dstv_hole_parity

        parity_doc = document if isinstance(document, dict) else {"components": components}
        parity_res = verify_dstv_hole_parity(parity_doc)
        if not parity_res.get("passed", True):
            gate2_ok = False
            for mm in parity_res.get("mismatches") or []:
                violations.append(
                    SteelGateViolation(
                        gate="math_to_bim_gate2",
                        code=str(mm.get("code") or "DSTV_HOLE_PARITY_MISMATCH"),
                        component_id=str(mm.get("piece_mark") or "dstv"),
                        message=str(mm.get("message") or "DSTV .nc1 hole parity mismatch."),
                    )
                )

    # ---- Gate 5 / 4D Construction-Stage Feasibility (when 4D / temporary works present) ----
    has_4d_items = bool(
        (isinstance(document, dict) and (document.get("construction_stage") or document.get("erection_sequence") or document.get("construction_sequence")))
        or any(
            isinstance(c, dict)
            and any(
                src.get(k) is not None
                for src in (
                    c,
                    _meta(c),
                    ((c.get("universal") or {}).get("construction") if isinstance(c.get("universal"), dict) else {}) or {},
                )
                for k in (
                    "install_day",
                    "removal_day",
                    "shore_removal_day",
                    "is_temporary",
                    "requires_crane_access",
                    "access_corridor_box",
                )
            )
            for c in components
        )
    )
    if has_4d_items:
        from app.services.design.construction_stage_checker import check_construction_stage_feasibility

        stage_doc = document if isinstance(document, dict) else {"components": components}
        stage_res = check_construction_stage_feasibility(stage_doc)
        if not stage_res.get("passed", True):
            gate2_ok = False
            for sv in stage_res.get("violations") or []:
                violations.append(
                    SteelGateViolation(
                        gate="4d_sequencing",
                        code=str(sv.get("code") or "CONSTRUCTION_STAGE_FEASIBILITY_ERROR"),
                        component_id=str(sv.get("component_id") or "stage"),
                        severity=str(sv.get("severity") or "critical"),
                        message=str(sv.get("message") or "4D construction-stage feasibility violation."),
                    )
                )

    passed = len(violations) == 0
    return MathToBimGateReport(
        passed=passed,
        gate1_passed=gate1_ok,
        gate1_locked=gate1_locked,
        gate2_passed=gate2_ok,
        gate3_passed=gate3_ok,
        checked_steel_components=checked_count,
        max_ur=round(max_ur, 4),
        total_net_volume_mm3=round(total_vol_mm3, 3),
        total_net_mass_kg=round(total_mass_kg, 3),
        cg_xyz_m=cg_out,
        violations=violations,
    ).model_dump(mode="json")


evaluate_steel_math_to_bim_gates = evaluate_math_to_bim_gates
run_math_to_bim_gates = evaluate_math_to_bim_gates
validate_steel_math_to_bim = evaluate_math_to_bim_gates
