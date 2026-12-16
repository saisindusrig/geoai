"""Bar Bending Geometry, Mandrel Rules, Code-Profiled Cutting Lengths & SVG Shape Diagrams (Handbook Ch. 6 & 9).

Separates raw 3D centerline legs from manufactured bend radius geometry:
  - Enforces code-specific mandrel diameter D_m per bar diameter and role
  - Generates true circular-arc tangent transitions (no sharp polyline corners)
  - Detects impossible bending sequences (short legs < 4d, overlapping bends, thick member violation)
  - Computes schedule dimensions (A, B, C, D, E, R) and cutting lengths per selected standard
  - Produces clean SVG shape diagrams for fabrication Bar Bending Schedules (BBS)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.domain.rebar_detailing_schema import BendEvent
from app.domain.rebar_standards import CodeProfile, resolve_code_profile


@dataclass(frozen=True)
class BendAnalysisResult:
    shape_code: str
    shape_standard: str
    diameter_mm: float
    mandrel_diameter_mm: float
    centerline_bend_radius_mm: float
    raw_polyline_length_mm: float
    true_arc_cut_length_mm: float
    standard_cut_length_mm: float
    schedule_dimensions_mm: dict[str, float]
    bend_events: list[BendEvent]
    manufacturable: bool
    warnings: list[str]
    dense_centerline_m: list[tuple[float, float, float]]


def _vec_sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vec_add(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vec_scale(a: tuple[float, float, float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _vec_dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vec_norm(a: tuple[float, float, float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _normalize_pts_mm(
    centerline_m: list[tuple[float, float, float]] | list[list[float]],
) -> list[tuple[float, float, float]]:
    pts: list[tuple[float, float, float]] = []
    for raw in centerline_m:
        pt = (float(raw[0]) * 1000.0, float(raw[1]) * 1000.0, float(raw[2]) * 1000.0)
        if not pts or _vec_norm(_vec_sub(pt, pts[-1])) > 0.1:
            pts.append(pt)
    return pts


def _extract_schedule_dims(
    shape_code: str,
    pts_mm: list[tuple[float, float, float]],
    diameter_mm: float,
    mandrel_diameter_mm: float,
) -> dict[str, float]:
    """Compute canonical A/B/C/D/E/R scheduling dimensions (mm) for standard bar shape codes."""
    segs = [_vec_norm(_vec_sub(pts_mm[i + 1], pts_mm[i])) for i in range(len(pts_mm) - 1)]
    dims: dict[str, float] = {}
    code = (shape_code or "00").split()[0]
    if len(segs) == 1 or code == "00":
        dims["A"] = round(sum(segs), 1)
    elif code in ("11", "12", "13") and len(segs) >= 2:
        dims["A"] = round(segs[0], 1)
        dims["B"] = round(segs[1], 1)
        if len(segs) > 2:
            dims["C"] = round(segs[2], 1)
    elif code == "21" and len(segs) >= 3:
        dims["A"] = round(segs[0], 1)
        dims["B"] = round(segs[1], 1)
        dims["C"] = round(segs[2], 1)
    elif code in ("51", "52") and len(segs) >= 4:
        dims["A"] = round(segs[0], 1)
        dims["B"] = round(segs[1], 1)
        if len(segs) >= 5:
            dims["C"] = round(segs[-1], 1)
        if len(segs) >= 6:
            dims["D"] = round(segs[-1], 1)
    else:
        letters = ("A", "B", "C", "D", "E", "F")
        for idx, slen in enumerate(segs[: len(letters)]):
            dims[letters[idx]] = round(slen, 1)
    if len(segs) >= 2:
        dims["R"] = round(0.5 * mandrel_diameter_mm, 1)
        dims["D_mandrel"] = round(mandrel_diameter_mm, 1)
        dims["phi"] = round(diameter_mm, 1)
    return dims


def analyze_bar_bends(
    centerline_m: list[tuple[float, float, float]] | list[list[float]],
    diameter_mm: float,
    *,
    profile: CodeProfile | None = None,
    code_profile_id: str | None = None,
    is_stirrup_or_tie: bool = False,
    shape_code: str = "00",
    member_min_thickness_mm: float | None = None,
    cover_mm: float = 40.0,
    hook_extension_extra_mm: float = 0.0,
    override_mandrel_factor: float | None = None,
    bend_radius_override_mm: float | None = None,
) -> BendAnalysisResult:
    """Analyze every bend vertex, check fabrication rules, and compute true arc & standard cutting lengths."""
    cp = profile or resolve_code_profile(code_profile_id)
    d = max(4.0, float(diameter_mm))
    dm = (
        round(float(override_mandrel_factor) * d, 2)
        if override_mandrel_factor is not None
        else cp.mandrel.inner_mandrel_diameter_mm(d, is_stirrup_or_tie=is_stirrup_or_tie)
    )
    if bend_radius_override_mm is not None and bend_radius_override_mm > 0:
        rc_nom = float(bend_radius_override_mm)
        dm = max(0.5 * d, round((rc_nom - 0.5 * d) * 2.0, 2))
    else:
        rc_nom = 0.5 * dm + 0.5 * d

    pts_mm = _normalize_pts_mm(centerline_m)
    if len(pts_mm) < 2:
        return BendAnalysisResult(
            shape_code=shape_code,
            shape_standard=cp.scheduling_standard,
            diameter_mm=d,
            mandrel_diameter_mm=dm,
            centerline_bend_radius_mm=rc_nom,
            raw_polyline_length_mm=0.0,
            true_arc_cut_length_mm=0.0,
            standard_cut_length_mm=0.0,
            schedule_dimensions_mm={"A": 0.0},
            bend_events=[],
            manufacturable=True,
            warnings=[],
            dense_centerline_m=[],
        )

    segs = [_vec_norm(_vec_sub(pts_mm[i + 1], pts_mm[i])) for i in range(len(pts_mm) - 1)]
    raw_len_mm = sum(segs)

    bend_events: list[BendEvent] = []
    warnings: list[str] = []
    manufacturable = True
    arc_delta_mm = 0.0
    std_deduction_mm = 0.0
    min_req_straight_mm = cp.mandrel.min_straight_before_bend_d * d
    dense_mm: list[tuple[float, float, float]] = [pts_mm[0]]
    prev_trim_out = 0.0

    for i in range(1, len(pts_mm) - 1):
        v1 = _vec_sub(pts_mm[i], pts_mm[i - 1])
        v2 = _vec_sub(pts_mm[i + 1], pts_mm[i])
        l1 = _vec_norm(v1)
        l2 = _vec_norm(v2)
        if l1 < 1e-3 or l2 < 1e-3:
            continue
        u1 = _vec_scale(v1, 1.0 / l1)
        u2 = _vec_scale(v2, 1.0 / l2)
        cos_turn = max(-0.9999, min(0.9999, _vec_dot(u1, u2)))
        theta_rad = math.acos(cos_turn)
        theta_deg = math.degrees(theta_rad)
        if theta_deg < 2.0:
            dense_mm.append(pts_mm[i])
            prev_trim_out = 0.0
            continue

        tan_half = math.tan(theta_rad * 0.5)
        trim_ideal = rc_nom * tan_half
        max_allow_trim = min(l1 - prev_trim_out * 0.9, l2 * 0.48)
        trim_used = min(trim_ideal, max(1.0, max_allow_trim)) if l1 > 2.0 and l2 > 2.0 else trim_ideal
        r_eff = trim_used / max(1e-4, tan_half)
        arc_len = r_eff * theta_rad
        arc_delta_mm += arc_len - 2.0 * trim_used

        bend_warns: list[str] = []
        bend_ok = True
        avail_in = l1 - prev_trim_out
        if trim_ideal > min(l1 * 0.48, l2 * 0.48) or avail_in < trim_ideal:
            bend_ok = False
            manufacturable = False
            bend_warns.append(
                f"Bend {len(bend_events) + 1} ({round(theta_deg, 1)}°): leg too short ({round(min(avail_in, l2), 1)} mm) "
                f"for {cp.scheduling_standard} mandrel Ø{round(dm, 1)} mm (needs tangent ≥ {round(trim_ideal, 1)} mm)."
            )
        if (i == 1 and l1 - trim_used < min_req_straight_mm) or (i == len(pts_mm) - 2 and l2 - trim_used < min_req_straight_mm):
            # Tail / end straight check for bending machine pin clearance
            tail_rem = (l1 - trim_used) if i == 1 else (l2 - trim_used)
            if tail_rem + 0.5 < min_req_straight_mm:
                bend_ok = False
                manufacturable = False
                bend_warns.append(
                    f"Bend {len(bend_events) + 1}: straight end tail {round(tail_rem, 1)} mm < minimum "
                    f"{cp.mandrel.min_straight_before_bend_d:.0f}d ({round(min_req_straight_mm, 1)} mm) machine pin grip."
                )

        if member_min_thickness_mm is not None and theta_deg >= 120.0:
            required_span_mm = 2.0 * (rc_nom + 0.5 * d) + 2.0 * cover_mm
            if required_span_mm > member_min_thickness_mm + 0.5:
                bend_ok = False
                manufacturable = False
                bend_warns.append(
                    f"Bend {len(bend_events) + 1}: outer loop width + cover ({round(required_span_mm, 1)} mm) exceeds "
                    f"member thickness ({round(member_min_thickness_mm, 1)} mm)."
                )

        # Standard schedule bend deduction (BS 8666 / IS 2502 / CRSI calibrated)
        if cp.profile_id.startswith(("IN_", "UK_", "EU_")):
            if theta_deg >= 115.0:
                std_deduction_mm += (theta_deg / 135.0) * 2.0 * d
            elif theta_deg >= 65.0:
                std_deduction_mm += (theta_deg / 90.0) * 1.0 * d
            elif theta_deg >= 20.0:
                std_deduction_mm += (theta_deg / 45.0) * 0.5 * d
        else:
            # ACI / CRSI outside-to-outside bend allowance uses exact centerline tangent arc adjustment
            std_deduction_mm += max(0.0, 2.0 * trim_used - arc_len)

        warnings.extend(bend_warns)
        bend_events.append(
            BendEvent(
                bend_index=len(bend_events),
                vertex_mm=(round(pts_mm[i][0], 2), round(pts_mm[i][1], 2), round(pts_mm[i][2], 2)),
                angle_deg=round(theta_deg, 2),
                mandrel_diameter_mm=round(dm, 2),
                inner_radius_mm=round(0.5 * dm, 2),
                centerline_radius_mm=round(rc_nom, 2),
                tangent_in_mm=round(trim_used, 2),
                tangent_out_mm=round(trim_used, 2),
                arc_length_mm=round(arc_len, 2),
                manufacturable=bend_ok,
                warnings=bend_warns,
            )
        )

        # Build true circular-arc sample points for CAD / collision checking
        a_pt = _vec_sub(pts_mm[i], _vec_scale(u1, trim_used))
        n_in = _vec_sub(u2, _vec_scale(u1, cos_turn))
        n_len = _vec_norm(n_in)
        if n_len > 1e-4:
            n_dir = _vec_scale(n_in, 1.0 / n_len)
            arc_center = _vec_add(a_pt, _vec_scale(n_dir, r_eff))
            rad_start = _vec_sub(a_pt, arc_center)
            for k in range(7):
                ang = (theta_rad * k) / 6.0
                pt_arc = _vec_add(arc_center, _vec_add(_vec_scale(rad_start, math.cos(ang)), _vec_scale(u1, r_eff * math.sin(ang))))
                dense_mm.append(pt_arc)
        else:
            dense_mm.append(pts_mm[i])
        prev_trim_out = trim_used

    dense_mm.append(pts_mm[-1])

    true_arc_mm = max(10.0, raw_len_mm + arc_delta_mm + hook_extension_extra_mm)
    std_cut_mm = max(10.0, raw_len_mm - std_deduction_mm + hook_extension_extra_mm)
    dims_mm = _extract_schedule_dims(shape_code, pts_mm, d, dm)

    return BendAnalysisResult(
        shape_code=shape_code,
        shape_standard=cp.scheduling_standard,
        diameter_mm=d,
        mandrel_diameter_mm=dm,
        centerline_bend_radius_mm=rc_nom,
        raw_polyline_length_mm=round(raw_len_mm, 2),
        true_arc_cut_length_mm=round(true_arc_mm, 2),
        standard_cut_length_mm=round(std_cut_mm, 2),
        schedule_dimensions_mm=dims_mm,
        bend_events=bend_events,
        manufacturable=manufacturable,
        warnings=warnings,
        dense_centerline_m=[(round(p[0] / 1000.0, 5), round(p[1] / 1000.0, 5), round(p[2] / 1000.0, 5)) for p in dense_mm],
    )


def generate_shape_diagram_data(
    shape_code: str,
    schedule_dimensions_mm: dict[str, float],
    *,
    diameter_mm: float = 16.0,
    mandrel_diameter_mm: float | None = None,
    hook_angle_deg: float | None = None,
) -> dict[str, Any]:
    """Generate deterministic 2D SVG polyline/arc metadata + dimension callouts for BBS tables."""
    code = (shape_code or "00").split()[0].strip()
    a = schedule_dimensions_mm.get("A", 1000.0)
    b = schedule_dimensions_mm.get("B", 300.0)
    c = schedule_dimensions_mm.get("C", 300.0)
    r = schedule_dimensions_mm.get("R", (mandrel_diameter_mm or diameter_mm * 4.0) * 0.5)

    # Normalized viewBox 0 0 120 48 schematic bar paths per BS 8666 / IS 2502 / ISO 3766 shape families
    if code == "00":
        path_d = "M 10 24 L 110 24"
        labels = [{"text": f"A={int(round(a))}", "x": 60, "y": 17}]
    elif code in ("11", "12", "13"):
        path_d = "M 12 36 L 96 36 Q 104 36 104 28 L 104 10"
        labels = [{"text": f"A={int(round(a))}", "x": 54, "y": 44}, {"text": f"B={int(round(b))}", "x": 100, "y": 22}]
    elif code == "21":
        path_d = "M 16 12 L 16 32 Q 16 38 22 38 L 98 38 Q 104 38 104 32 L 104 12"
        labels = [
            {"text": f"A={int(round(a))}", "x": 20, "y": 24},
            {"text": f"B={int(round(b))}", "x": 60, "y": 46},
            {"text": f"C={int(round(c))}", "x": 100, "y": 24},
        ]
    elif code == "41":
        path_d = "M 8 34 L 36 34 L 54 14 L 82 14 L 100 34 L 114 34"
        labels = [{"text": f"A={int(round(a))}", "x": 22, "y": 43}, {"text": f"B={int(round(b))}", "x": 68, "y": 10}]
    elif code in ("51", "52"):
        hook_lbl = f"{int(round(hook_angle_deg or 135))}°"
        path_d = "M 32 18 L 24 10 Q 20 8 20 14 L 20 36 Q 20 40 24 40 L 96 40 Q 100 40 100 36 L 100 12 Q 100 8 96 8 L 24 8 L 16 16"
        labels = [
            {"text": f"A={int(round(a))}", "x": 60, "y": 47},
            {"text": f"B={int(round(b))}", "x": 110, "y": 26},
            {"text": hook_lbl, "x": 36, "y": 21},
        ]
    elif code == "77":
        path_d = "M 14 28 C 24 8, 36 8, 46 28 C 56 48, 68 8, 78 28 C 88 48, 98 8, 108 28"
        labels = [{"text": f"Ø{int(round(b or 400))}", "x": 60, "y": 12}, {"text": "HELIX", "x": 60, "y": 45}]
    else:
        path_d = "M 10 24 L 40 24 L 60 12 L 106 12"
        labels = [{"text": f"A={int(round(a))}", "x": 60, "y": 42}]

    return {
        "shape_code": code,
        "viewBox": "0 0 120 48",
        "path_d": path_d,
        "mandrel_r_mm": round(r, 1),
        "diameter_mm": round(diameter_mm, 1),
        "labels": labels,
    }
