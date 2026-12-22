"""Civil Alignment, Euler Clothoid Spiral, Vertical Profile, Cant, LandXML 1.2 & IFC4X3 Exporter.

Deterministic IEEE-754 float64 SI alignment geometry engine (M5):
- Horizontal alignment with TS -> SC -> CS -> ST Euler clothoid spiral transitions
  using `pyclothoids` (if installed) with exact `scipy.special.fresnel` fallback.
- Multi-PVI parabolic vertical profile with crest/sag K-values, SSD & PSD per
  IRC:73-2023 & AASHTO Green Book (GDHS-7).
- Highway superelevation runoff & AREMA / IRSOD / EN 13803 railway equilibrium cant
  attainment tables (`e = G * v^2 / (g * R)`).
- LandXML 1.2 XML exporter & IFC4X3 (`IFCALIGNMENT`) STEP exporter.
- Emits `CalculationAuditEntry` records, `Studio2DViewPayload` & `StudioSchedulePayload`
  dicts, and `CivilGeotechIndependentVerifier`-compatible input dicts.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from scipy.special import fresnel

from app.core.engineering_constants import GRAVITY_M_S2
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
)

try:
    import pyclothoids as _pyclothoids  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional accelerator
    _pyclothoids = None

SOLVER_VERSION = "civil-alignment-clothoid-1.0.0"


# =============================================================================
# 1. Input & Output Schemas (Strict SI float64)
# =============================================================================


class PVISpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    station_m: float = Field(ge=0.0)
    elevation_m: float
    curve_length_m: float = Field(default=0.0, ge=0.0)


class CivilAlignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    alignment_name: str = Field(default="Mainline-Alignment-01", min_length=1)
    mode: Literal["highway", "rail"] = "highway"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    pis_xy_m: list[tuple[float, float]] = Field(
        default_factory=lambda: [(0.0, 0.0), (220.0, 0.0), (420.0, 140.0), (680.0, 140.0)],
        min_length=2,
    )
    curve_radii_m: float | list[float] = 250.0
    spiral_lengths_m: float | list[float] | None = 60.0
    design_speed_kmh: float = Field(default=80.0, gt=10.0, le=400.0)
    start_station_m: float = Field(default=0.0, ge=0.0)
    station_interval_m: float = Field(default=20.0, gt=0.5, le=200.0)
    carriageway_width_m: float = Field(default=7.5, gt=1.0, le=40.0)
    max_superelevation_pct: float = Field(default=7.0, gt=0.0, le=12.0)
    normal_crown_pct: float = Field(default=-2.5, ge=-6.0, le=0.0)
    max_side_friction: float = Field(default=0.15, gt=0.05, le=0.30)
    reaction_time_s: float = Field(default=2.5, gt=0.5, le=5.0)
    longitudinal_friction: float = Field(default=0.35, gt=0.10, le=0.60)
    track_gauge_m: float = Field(default=1.676, gt=0.5, le=2.0)
    max_cant_mm: float = Field(default=165.0, gt=20.0, le=220.0)
    max_cant_deficiency_mm: float = Field(default=100.0, gt=10.0, le=180.0)
    pvis: list[PVISpec] | None = None
    input_source: InputSourceLiteral = "USER"


class HorizontalSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    segment_id: str
    kind: Literal["line", "spiral_in", "circular", "spiral_out"]
    start_station_m: float
    end_station_m: float
    length_m: float
    start_xy_m: tuple[float, float]
    end_xy_m: tuple[float, float]
    start_bearing_rad: float
    end_bearing_rad: float
    radius_m: float | None = None
    turn_direction: int = 0  # +1 CCW/left, -1 CW/right, 0 tangent
    spiral_angle_rad: float = 0.0
    clothoid_a_m: float = 0.0
    center_xy_m: tuple[float, float] | None = None


class HorizontalCurveSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    curve_index: int
    pi_xy_m: tuple[float, float]
    radius_m: float
    ls_in_m: float
    ls_out_m: float
    lc_m: float
    deflection_rad: float
    turn_direction: int
    spiral_angle_rad: float
    clothoid_a_m: float
    shift_p_m: float
    throw_k_m: float
    tangent_length_m: float
    ts_station_m: float
    sc_station_m: float
    cs_station_m: float
    st_station_m: float
    ts_xy_m: tuple[float, float]
    sc_xy_m: tuple[float, float]
    cs_xy_m: tuple[float, float]
    st_xy_m: tuple[float, float]


class VerticalCurveSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pvi_index: int
    pvi_station_m: float
    pvi_elevation_m: float
    bvc_station_m: float
    evc_station_m: float
    curve_length_m: float
    g1_pct: float
    g2_pct: float
    grade_diff_a_pct: float
    curve_type: Literal["crest", "sag", "grade_break"]
    k_provided: float
    k_min_ssd: float
    k_min_psd: float
    ssd_m: float
    psd_m: float
    k_ssd_ok: bool


class AlignmentSamplePoint(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    station_m: float
    x_m: float
    y_m: float
    z_m: float
    bearing_rad: float
    bearing_deg: float
    azimuth_deg: float
    curvature_1_m: float
    grade_pct: float
    superelevation_pct: float
    cant_mm: float
    tangent_xy: tuple[float, float]
    normal_xy: tuple[float, float]


class ClothoidAlignmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    alignment_name: str
    mode: Literal["highway", "rail"]
    jurisdiction: str
    solver_backend: str
    solver_version: str
    design_speed_kmh: float
    start_station_m: float
    end_station_m: float
    total_length_m: float
    horizontal_segments: list[HorizontalSegment]
    horizontal_curves: list[HorizontalCurveSummary]
    pvis: list[PVISpec]
    vertical_curves: list[VerticalCurveSummary]
    samples: list[AlignmentSamplePoint]
    superelevation_cant_table: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    views_2d: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    verifier_inputs: dict[str, Any]


# =============================================================================
# 2. Core Fresnel Euler Spiral & Sight Distance Equations
# =============================================================================


def evaluate_euler_spiral(
    s_m: float,
    radius_m: float,
    ls_m: float,
    *,
    direction: int = 1,
) -> tuple[float, float, float, str]:
    """Evaluate local Euler clothoid spiral (X, Y, theta_rad) at arc length s_m in [0, ls_m].

    Origin at TS (0, 0), initial tangent along +X (theta=0), curvature linear 0 -> direction/R.
    Uses `pyclothoids` when installed, else exact `scipy.special.fresnel` integration.
    """
    s = float(s_m)
    R = float(radius_m)
    Ls = float(ls_m)
    d = 1 if direction >= 0 else -1
    if R <= 0.0:
        raise ValueError("radius_m must be > 0.")
    if Ls <= 0.0 or abs(s) <= 1e-12:
        return (s, 0.0, 0.0, "scipy_inprocess")
    if s < -1e-9 or s > Ls + 1e-9:
        raise ValueError(f"s_m ({s}) must lie within [0, ls_m ({Ls})].")
    s_clamped = max(0.0, min(Ls, s))

    if _pyclothoids is not None:
        try:
            dk = d / (R * Ls)
            cloth = _pyclothoids.Clothoid.StandardParams(0.0, 0.0, 0.0, 0.0, dk, Ls)
            x_val = float(cloth.X(s_clamped))
            y_val = float(cloth.Y(s_clamped))
            th_val = float(cloth.Theta(s_clamped))
            return (x_val, y_val, th_val, "pyclothoids")
        except Exception:
            pass

    a_param = math.sqrt(R * Ls)
    scale = a_param * math.sqrt(math.pi)
    z = s_clamped / scale
    s_fres, c_fres = fresnel(z)
    x_val = float(scale * c_fres)
    y_val = float(d * scale * s_fres)
    theta_val = float(d * (s_clamped * s_clamped) / (2.0 * R * Ls))
    return (x_val, y_val, theta_val, "scipy_inprocess")


def compute_sight_distance_and_k(
    *,
    design_speed_kmh: float,
    g1_pct: float,
    g2_pct: float,
    jurisdiction: str = "IN",
    reaction_time_s: float = 2.5,
    longitudinal_friction: float = 0.35,
    curve_length_m: float = 0.0,
) -> dict[str, Any]:
    """Compute IRC:73-2023 / AASHTO Green Book SSD, PSD, and crest/sag minimum K-values."""
    V = float(design_speed_kmh)
    jur = jurisdiction.strip().upper()
    g_dec = min(g1_pct, g2_pct) / 100.0  # governing downgrade for SSD
    denom = max(0.08, longitudinal_friction + g_dec)
    ssd_m = 0.278 * V * reaction_time_s + (V * V) / (254.0 * denom)

    # Passing Sight Distance (IRC:73 / AASHTO two-lane)
    # AASHTO GDHS-7 Table 3-4 / IRC:73 Cl. 6.3 empirical envelope in meters:
    if jur == "IN":
        psd_m = max(165.0, 2.0 * ssd_m + 0.8 * V)
        h_eye, h_obj = 1.20, 0.15  # IRC:73 driver eye 1.2m, object 0.15m for SSD
        h_psd_obj = 1.20
    else:
        psd_m = max(140.0, 1.85 * ssd_m + 0.65 * V)
        h_eye, h_obj = 1.08, 0.60  # AASHTO GDHS-7 1080 mm / 600 mm
        h_psd_obj = 1.08

    # Crest K_min = SSD^2 / (100 * (sqrt(2*h1) + sqrt(2*h2))^2)
    crest_denom = 100.0 * (math.sqrt(2.0 * h_eye) + math.sqrt(2.0 * h_obj)) ** 2
    k_min_crest = (ssd_m * ssd_m) / crest_denom
    psd_denom = 100.0 * (math.sqrt(2.0 * h_eye) + math.sqrt(2.0 * h_psd_obj)) ** 2
    k_min_psd = (psd_m * psd_m) / psd_denom

    # Sag K_min (headlight beam h=0.60m, upward divergence 1 deg -> tan(1 deg)=0.017455):
    # S^2 / (200 * (0.60 + S * tan(1 deg))) = S^2 / (120 + 3.491 * S)
    k_min_sag = (ssd_m * ssd_m) / (120.0 + 200.0 * math.tan(math.radians(1.0)) * ssd_m)

    a_pct = abs(g2_pct - g1_pct)
    if a_pct < 1e-6 or curve_length_m <= 1e-6:
        curve_type: Literal["crest", "sag", "grade_break"] = "grade_break"
        k_prov = 0.0
    elif g2_pct < g1_pct:
        curve_type = "crest"
        k_prov = curve_length_m / a_pct
    else:
        curve_type = "sag"
        k_prov = curve_length_m / a_pct

    k_req = k_min_crest if curve_type == "crest" else (k_min_sag if curve_type == "sag" else 0.0)
    k_ok = (k_prov >= k_req - 1e-6) if curve_type != "grade_break" else True

    return {
        "ssd_m": ssd_m,
        "psd_m": psd_m,
        "k_min_crest": k_min_crest,
        "k_min_sag": k_min_sag,
        "k_min_ssd": k_req,
        "k_min_psd": k_min_psd,
        "k_provided": k_prov,
        "curve_type": curve_type,
        "k_ssd_ok": k_ok,
    }


def compute_superelevation_and_cant(
    *,
    mode: Literal["highway", "rail"],
    design_speed_kmh: float,
    radius_m: float,
    carriageway_width_m: float = 7.5,
    max_superelevation_pct: float = 7.0,
    normal_crown_pct: float = -2.5,
    max_side_friction: float = 0.15,
    track_gauge_m: float = 1.676,
    max_cant_mm: float = 165.0,
    max_cant_deficiency_mm: float = 100.0,
) -> dict[str, Any]:
    """Compute highway superelevation (IRC:73 / AASHTO) or rail equilibrium cant (AREMA / IRSOD)."""
    V = float(design_speed_kmh)
    R = float(radius_m)
    v_ms = V / 3.6
    if mode == "rail":
        # Exact e = G * v^2 / (g * R)
        cant_eq_m = (track_gauge_m * v_ms * v_ms) / (GRAVITY_M_S2 * R)
        cant_eq_mm = cant_eq_m * 1000.0
        cant_applied_mm = min(max_cant_mm, max(0.0, cant_eq_mm - 0.35 * max_cant_deficiency_mm))
        if cant_eq_mm <= max_cant_mm:
            cant_applied_mm = min(max_cant_mm, cant_eq_mm)
        cant_def_mm = cant_eq_mm - cant_applied_mm
        cant_ok = cant_def_mm <= max_cant_deficiency_mm + 1e-6
        v_max_kmh = 3.6 * math.sqrt(
            (GRAVITY_M_S2 * R * ((cant_applied_mm + max_cant_deficiency_mm) / 1000.0)) / track_gauge_m
        )
        superelev_pct = (cant_applied_mm / (track_gauge_m * 1000.0)) * 100.0
        return {
            "cant_eq_m": cant_eq_m,
            "cant_eq_mm": cant_eq_mm,
            "cant_applied_mm": cant_applied_mm,
            "cant_deficiency_mm": cant_def_mm,
            "cant_ok": cant_ok,
            "max_permissible_speed_kmh": v_max_kmh,
            "superelevation_pct": superelev_pct,
        }

    # Highway IRC:73 / AASHTO e + f = V^2 / (127 * R)
    e_plus_f = (V * V) / (127.0 * R)
    # IRC:73 75%-speed mixed-traffic equilibrium rule for e_design, capped at e_max
    e_calc_pct = ((0.75 * V) ** 2) / (127.0 * R) * 100.0
    e_design_pct = min(max_superelevation_pct, max(abs(normal_crown_pct), e_calc_pct))
    f_developed = max(0.0, e_plus_f - e_design_pct / 100.0)
    if f_developed > max_side_friction:
        e_design_pct = min(max_superelevation_pct, max(e_design_pct, (e_plus_f - max_side_friction) * 100.0))
        f_developed = max(0.0, e_plus_f - e_design_pct / 100.0)
    return {
        "cant_eq_m": 0.0,
        "cant_eq_mm": 0.0,
        "cant_applied_mm": 0.0,
        "cant_deficiency_mm": 0.0,
        "cant_ok": f_developed <= max_side_friction + 1e-6,
        "max_permissible_speed_kmh": math.sqrt(127.0 * R * (max_superelevation_pct / 100.0 + max_side_friction)),
        "superelevation_pct": e_design_pct,
        "e_plus_f": e_plus_f,
        "developed_side_friction": f_developed,
        "edge_lift_m": (e_design_pct / 100.0) * (carriageway_width_m * 0.5),
    }


# =============================================================================
# 3. Clothoid Alignment Resolver
# =============================================================================


class ClothoidAlignment:
    """Continuous 3D horizontal clothoid + vertical parabolic PVI alignment."""

    def __init__(self, req: CivilAlignmentRequest) -> None:
        self.req = req
        self.result = self._build(req)

    @staticmethod
    def _normalize_angle_rad(a: float) -> float:
        return (a + math.pi) % (2.0 * math.pi) - math.pi

    def _resolve_param_list(self, val: float | list[float] | None, count: int, default_val: float) -> list[float]:
        if val is None:
            return [default_val] * count
        if isinstance(val, (int, float)):
            return [float(val)] * count
        if len(val) == 1:
            return [float(val[0])] * count
        if len(val) < count:
            return [float(v) for v in val] + [float(val[-1])] * (count - len(val))
        return [float(val[i]) for i in range(count)]

    def _build(self, req: CivilAlignmentRequest) -> ClothoidAlignmentResult:
        pis = [tuple(map(float, p)) for p in req.pis_xy_m]
        n_pi = len(pis)
        n_curves = max(0, n_pi - 2)
        radii = self._resolve_param_list(req.curve_radii_m, n_curves, 250.0)

        # Auto spiral length if None: IRC:73 / AASHTO rate of change of centrifugal acceleration C=0.6 m/s^3
        v_ms = req.design_speed_kmh / 3.6
        default_ls_list: list[float] = []
        for i in range(n_curves):
            R_i = max(15.0, radii[i])
            ls_comfort = (v_ms**3) / (0.6 * R_i)
            default_ls_list.append(max(20.0, round(ls_comfort, 1)))

        if req.spiral_lengths_m is None:
            ls_list = default_ls_list
        else:
            ls_list = self._resolve_param_list(req.spiral_lengths_m, n_curves, 50.0)

        segments: list[HorizontalSegment] = []
        curves: list[HorizontalCurveSummary] = []
        backends_used: set[str] = set()

        # First compute each interior PI geometry
        curve_geoms: list[dict[str, Any]] = []
        for idx in range(1, n_pi - 1):
            p_prev = pis[idx - 1]
            p_pi = pis[idx]
            p_next = pis[idx + 1]
            dx1, dy1 = p_pi[0] - p_prev[0], p_pi[1] - p_prev[1]
            dx2, dy2 = p_next[0] - p_pi[0], p_next[1] - p_pi[1]
            len1 = math.hypot(dx1, dy1)
            len2 = math.hypot(dx2, dy2)
            if len1 < 1e-6 or len2 < 1e-6:
                raise ValueError(f"Degenerate zero-length tangent adjacent to PI index {idx}.")
            u1 = (dx1 / len1, dy1 / len1)
            u2 = (dx2 / len2, dy2 / len2)
            alpha1 = math.atan2(u1[1], u1[0])
            alpha2 = math.atan2(u2[1], u2[0])
            delta = math.atan2(u1[0] * u2[1] - u1[1] * u2[0], u1[0] * u2[0] + u1[1] * u2[1])
            abs_delta = abs(delta)
            d_turn = 1 if delta >= 0.0 else -1

            R = float(radii[idx - 1])
            Ls = float(ls_list[idx - 1])
            if abs_delta < 1e-6:
                curve_geoms.append({"skip": True, "pi": p_pi, "u1": u1, "u2": u2, "alpha1": alpha1, "alpha2": alpha2})
                continue

            # Ensure 2 * tau <= abs_delta so circular arc >= 0
            if Ls > 0.0 and (Ls / R) > abs_delta - 1e-6:
                Ls = max(0.0, 0.45 * R * abs_delta)

            tau = Ls / (2.0 * R) if Ls > 0.0 else 0.0
            xs, ys_abs, _th, b_used = evaluate_euler_spiral(Ls, R, Ls, direction=1)
            backends_used.add(b_used)

            shift_p = ys_abs - R * (1.0 - math.cos(tau))
            throw_k = xs - R * math.sin(tau)
            ts_dist = (R + shift_p) * math.tan(abs_delta * 0.5) + throw_k

            ts_xy = (p_pi[0] - ts_dist * u1[0], p_pi[1] - ts_dist * u1[1])
            st_xy = (p_pi[0] + ts_dist * u2[0], p_pi[1] + ts_dist * u2[1])

            # SC from TS along u1
            x_sc_loc, y_sc_loc, th_sc_loc, b2 = evaluate_euler_spiral(Ls, R, Ls, direction=d_turn)
            backends_used.add(b2)
            ca1, sa1 = math.cos(alpha1), math.sin(alpha1)
            sc_xy = (
                ts_xy[0] + x_sc_loc * ca1 - y_sc_loc * sa1,
                ts_xy[1] + x_sc_loc * sa1 + y_sc_loc * ca1,
            )
            th_sc_world = alpha1 + th_sc_loc

            # Circle center O from SC
            ox = sc_xy[0] + R * (-d_turn * math.sin(th_sc_world))
            oy = sc_xy[1] + R * (d_turn * math.cos(th_sc_world))
            delta_c = max(0.0, abs_delta - 2.0 * tau)
            lc = R * delta_c

            # CS from circle center
            beta0 = math.atan2(sc_xy[1] - oy, sc_xy[0] - ox)
            beta_cs = beta0 + d_turn * delta_c
            cs_xy = (ox + R * math.cos(beta_cs), oy + R * math.sin(beta_cs))
            th_cs_world = th_sc_world + d_turn * delta_c

            curve_geoms.append(
                {
                    "skip": False,
                    "curve_index": idx,
                    "pi": p_pi,
                    "u1": u1,
                    "u2": u2,
                    "alpha1": alpha1,
                    "alpha2": alpha2,
                    "delta": delta,
                    "abs_delta": abs_delta,
                    "d_turn": d_turn,
                    "R": R,
                    "Ls": Ls,
                    "Lc": lc,
                    "tau": tau,
                    "a_param": math.sqrt(R * Ls) if Ls > 0 else 0.0,
                    "shift_p": shift_p,
                    "throw_k": throw_k,
                    "ts_dist": ts_dist,
                    "ts_xy": ts_xy,
                    "sc_xy": sc_xy,
                    "cs_xy": cs_xy,
                    "st_xy": st_xy,
                    "center_xy": (ox, oy),
                    "th_sc_world": th_sc_world,
                    "th_cs_world": th_cs_world,
                    "beta0": beta0,
                }
            )

        # Assemble continuous horizontal segments from start_station_m
        cur_pt = pis[0]
        cur_sta = float(req.start_station_m)

        for c_idx, cg in enumerate(curve_geoms):
            if cg.get("skip"):
                continue
            ts_xy = cg["ts_xy"]
            tan_len = math.hypot(ts_xy[0] - cur_pt[0], ts_xy[1] - cur_pt[1])
            if tan_len > 1e-6:
                segments.append(
                    HorizontalSegment(
                        segment_id=f"H-TAN-{len(segments) + 1}",
                        kind="line",
                        start_station_m=cur_sta,
                        end_station_m=cur_sta + tan_len,
                        length_m=tan_len,
                        start_xy_m=cur_pt,
                        end_xy_m=ts_xy,
                        start_bearing_rad=cg["alpha1"],
                        end_bearing_rad=cg["alpha1"],
                        radius_m=None,
                        turn_direction=0,
                    )
                )
                cur_sta += tan_len

            ts_sta = cur_sta
            Ls = cg["Ls"]
            if Ls > 1e-6:
                segments.append(
                    HorizontalSegment(
                        segment_id=f"H-SPI-IN-{cg['curve_index']}",
                        kind="spiral_in",
                        start_station_m=cur_sta,
                        end_station_m=cur_sta + Ls,
                        length_m=Ls,
                        start_xy_m=ts_xy,
                        end_xy_m=cg["sc_xy"],
                        start_bearing_rad=cg["alpha1"],
                        end_bearing_rad=cg["th_sc_world"],
                        radius_m=cg["R"],
                        turn_direction=cg["d_turn"],
                        spiral_angle_rad=cg["tau"],
                        clothoid_a_m=cg["a_param"],
                    )
                )
                cur_sta += Ls

            sc_sta = cur_sta
            Lc = cg["Lc"]
            if Lc > 1e-6:
                segments.append(
                    HorizontalSegment(
                        segment_id=f"H-ARC-{cg['curve_index']}",
                        kind="circular",
                        start_station_m=cur_sta,
                        end_station_m=cur_sta + Lc,
                        length_m=Lc,
                        start_xy_m=cg["sc_xy"],
                        end_xy_m=cg["cs_xy"],
                        start_bearing_rad=cg["th_sc_world"],
                        end_bearing_rad=cg["th_cs_world"],
                        radius_m=cg["R"],
                        turn_direction=cg["d_turn"],
                        center_xy_m=cg["center_xy"],
                    )
                )
                cur_sta += Lc

            cs_sta = cur_sta
            if Ls > 1e-6:
                segments.append(
                    HorizontalSegment(
                        segment_id=f"H-SPI-OUT-{cg['curve_index']}",
                        kind="spiral_out",
                        start_station_m=cur_sta,
                        end_station_m=cur_sta + Ls,
                        length_m=Ls,
                        start_xy_m=cg["cs_xy"],
                        end_xy_m=cg["st_xy"],
                        start_bearing_rad=cg["th_cs_world"],
                        end_bearing_rad=cg["alpha2"],
                        radius_m=cg["R"],
                        turn_direction=cg["d_turn"],
                        spiral_angle_rad=cg["tau"],
                        clothoid_a_m=cg["a_param"],
                    )
                )
                cur_sta += Ls

            st_sta = cur_sta
            curves.append(
                HorizontalCurveSummary(
                    curve_index=cg["curve_index"],
                    pi_xy_m=cg["pi"],
                    radius_m=cg["R"],
                    ls_in_m=Ls,
                    ls_out_m=Ls,
                    lc_m=Lc,
                    deflection_rad=cg["abs_delta"],
                    turn_direction=cg["d_turn"],
                    spiral_angle_rad=cg["tau"],
                    clothoid_a_m=cg["a_param"],
                    shift_p_m=cg["shift_p"],
                    throw_k_m=cg["throw_k"],
                    tangent_length_m=cg["ts_dist"],
                    ts_station_m=ts_sta,
                    sc_station_m=sc_sta,
                    cs_station_m=cs_sta,
                    st_station_m=st_sta,
                    ts_xy_m=ts_xy,
                    sc_xy_m=cg["sc_xy"],
                    cs_xy_m=cg["cs_xy"],
                    st_xy_m=cg["st_xy"],
                )
            )
            cur_pt = cg["st_xy"]

        # Final tangent to last PI
        end_pt = pis[-1]
        end_len = math.hypot(end_pt[0] - cur_pt[0], end_pt[1] - cur_pt[1])
        if end_len > 1e-6 or not segments:
            b_end = math.atan2(end_pt[1] - cur_pt[1], end_pt[0] - cur_pt[0]) if end_len > 1e-9 else 0.0
            segments.append(
                HorizontalSegment(
                    segment_id=f"H-TAN-{len(segments) + 1}",
                    kind="line",
                    start_station_m=cur_sta,
                    end_station_m=cur_sta + end_len,
                    length_m=end_len,
                    start_xy_m=cur_pt,
                    end_xy_m=end_pt,
                    start_bearing_rad=b_end,
                    end_bearing_rad=b_end,
                    radius_m=None,
                    turn_direction=0,
                )
            )
            cur_sta += end_len

        total_length = max(0.0, cur_sta - req.start_station_m)
        end_station = req.start_station_m + total_length

        # Build / normalize PVI list
        if req.pvis and len(req.pvis) >= 2:
            pvis = sorted(req.pvis, key=lambda p: p.station_m)
        else:
            s0 = req.start_station_m
            s1 = s0 + total_length
            sm = s0 + 0.5 * total_length
            vc_len = min(max(40.0, total_length * 0.25), total_length * 0.6)
            pvis = [
                PVISpec(station_m=s0, elevation_m=100.0, curve_length_m=0.0),
                PVISpec(station_m=sm, elevation_m=100.0 + total_length * 0.015, curve_length_m=vc_len),
                PVISpec(station_m=s1, elevation_m=100.0 + total_length * 0.005, curve_length_m=0.0),
            ]

        v_curves = self._analyze_vertical_profile(pvis, req)
        self._segments = segments
        self._curves = curves
        self._pvis = pvis
        self._v_curves = v_curves
        self._start_sta = req.start_station_m
        self._end_sta = end_station

        # Sample stations (regular interval + cardinal points)
        station_set: set[float] = {round(req.start_station_m, 6), round(end_station, 6)}
        s_cur = req.start_station_m
        while s_cur < end_station - 1e-6:
            station_set.add(round(s_cur, 6))
            s_cur += req.station_interval_m
        for cv in curves:
            for st_val in (cv.ts_station_m, cv.sc_station_m, cv.cs_station_m, cv.st_station_m):
                station_set.add(round(st_val, 6))
        for vc in v_curves:
            for st_val in (vc.bvc_station_m, vc.pvi_station_m, vc.evc_station_m):
                if req.start_station_m <= st_val <= end_station:
                    station_set.add(round(st_val, 6))

        ordered_stations = sorted(station_set)
        samples = [self.sample_station(st) for st in ordered_stations]

        # Superelevation / Cant attainment table
        sup_table: list[dict[str, Any]] = []
        for cv in curves:
            sc_data = compute_superelevation_and_cant(
                mode=req.mode,
                design_speed_kmh=req.design_speed_kmh,
                radius_m=cv.radius_m,
                carriageway_width_m=req.carriageway_width_m,
                max_superelevation_pct=req.max_superelevation_pct,
                normal_crown_pct=req.normal_crown_pct,
                max_side_friction=req.max_side_friction,
                track_gauge_m=req.track_gauge_m,
                max_cant_mm=req.max_cant_mm,
                max_cant_deficiency_mm=req.max_cant_deficiency_mm,
            )
            sup_table.append(
                {
                    "curve_index": cv.curve_index,
                    "radius_m": round(cv.radius_m, 3),
                    "ls_m": round(cv.ls_in_m, 3),
                    "ts_station_m": round(cv.ts_station_m, 3),
                    "sc_station_m": round(cv.sc_station_m, 3),
                    "cs_station_m": round(cv.cs_station_m, 3),
                    "st_station_m": round(cv.st_station_m, 3),
                    "superelevation_pct": round(sc_data["superelevation_pct"], 3),
                    "cant_eq_mm": round(sc_data["cant_eq_mm"], 2),
                    "cant_applied_mm": round(sc_data["cant_applied_mm"], 2),
                    "cant_deficiency_mm": round(sc_data["cant_deficiency_mm"], 2),
                    "max_permissible_speed_kmh": round(sc_data["max_permissible_speed_kmh"], 2),
                    "attainment_ok": bool(sc_data["cant_ok"]),
                }
            )

        solver_backend = "pyclothoids" if "pyclothoids" in backends_used else "scipy_inprocess"
        audit_entries = self._build_audit_entries(req, curves, v_curves, sup_table)
        views_2d = self._build_2d_views(samples, curves, v_curves)
        schedules = self._build_schedules(curves, v_curves, sup_table)
        verifier_inputs = self._build_verifier_inputs(req, curves, sup_table)

        return ClothoidAlignmentResult(
            alignment_name=req.alignment_name,
            mode=req.mode,
            jurisdiction=req.jurisdiction,
            solver_backend=solver_backend,
            solver_version=SOLVER_VERSION,
            design_speed_kmh=req.design_speed_kmh,
            start_station_m=req.start_station_m,
            end_station_m=end_station,
            total_length_m=total_length,
            horizontal_segments=segments,
            horizontal_curves=curves,
            pvis=pvis,
            vertical_curves=v_curves,
            samples=samples,
            superelevation_cant_table=sup_table,
            audit_entries=audit_entries,
            views_2d=views_2d,
            schedules=schedules,
            verifier_inputs=verifier_inputs,
        )

    def _analyze_vertical_profile(self, pvis: list[PVISpec], req: CivilAlignmentRequest) -> list[VerticalCurveSummary]:
        out: list[VerticalCurveSummary] = []
        for idx in range(1, len(pvis) - 1):
            p0, p1, p2 = pvis[idx - 1], pvis[idx], pvis[idx + 1]
            ds1 = max(1e-6, p1.station_m - p0.station_m)
            ds2 = max(1e-6, p2.station_m - p1.station_m)
            g1_pct = ((p1.elevation_m - p0.elevation_m) / ds1) * 100.0
            g2_pct = ((p2.elevation_m - p1.elevation_m) / ds2) * 100.0
            lv = float(p1.curve_length_m)
            k_data = compute_sight_distance_and_k(
                design_speed_kmh=req.design_speed_kmh,
                g1_pct=g1_pct,
                g2_pct=g2_pct,
                jurisdiction=req.jurisdiction,
                reaction_time_s=req.reaction_time_s,
                longitudinal_friction=req.longitudinal_friction,
                curve_length_m=lv,
            )
            out.append(
                VerticalCurveSummary(
                    pvi_index=idx,
                    pvi_station_m=p1.station_m,
                    pvi_elevation_m=p1.elevation_m,
                    bvc_station_m=p1.station_m - 0.5 * lv,
                    evc_station_m=p1.station_m + 0.5 * lv,
                    curve_length_m=lv,
                    g1_pct=g1_pct,
                    g2_pct=g2_pct,
                    grade_diff_a_pct=abs(g2_pct - g1_pct),
                    curve_type=k_data["curve_type"],
                    k_provided=k_data["k_provided"],
                    k_min_ssd=k_data["k_min_ssd"],
                    k_min_psd=k_data["k_min_psd"],
                    ssd_m=k_data["ssd_m"],
                    psd_m=k_data["psd_m"],
                    k_ssd_ok=k_data["k_ssd_ok"],
                )
            )
        return out

    def sample_horizontal(self, station_m: float) -> tuple[float, float, float, float]:
        """Return (x_m, y_m, bearing_rad, curvature_1_m) at station_m."""
        s = max(self._start_sta, min(self._end_sta, float(station_m)))
        seg = self._segments[-1]
        for cand in self._segments:
            if cand.start_station_m - 1e-9 <= s <= cand.end_station_m + 1e-9:
                seg = cand
                break
        ds = max(0.0, min(seg.length_m, s - seg.start_station_m))

        if seg.kind == "line":
            u = ds / max(1e-12, seg.length_m)
            x = seg.start_xy_m[0] + u * (seg.end_xy_m[0] - seg.start_xy_m[0])
            y = seg.start_xy_m[1] + u * (seg.end_xy_m[1] - seg.start_xy_m[1])
            return (x, y, seg.start_bearing_rad, 0.0)

        if seg.kind == "spiral_in":
            R = float(seg.radius_m or 250.0)
            Ls = seg.length_m
            xl, yl, thl, _ = evaluate_euler_spiral(ds, R, Ls, direction=seg.turn_direction)
            ca, sa = math.cos(seg.start_bearing_rad), math.sin(seg.start_bearing_rad)
            x = seg.start_xy_m[0] + xl * ca - yl * sa
            y = seg.start_xy_m[1] + xl * sa + yl * ca
            kappa = seg.turn_direction * (ds / (R * Ls))
            return (x, y, seg.start_bearing_rad + thl, kappa)

        if seg.kind == "circular":
            R = float(seg.radius_m or 250.0)
            ox, oy = seg.center_xy_m or (0.0, 0.0)
            beta0 = math.atan2(seg.start_xy_m[1] - oy, seg.start_xy_m[0] - ox)
            ang_step = seg.turn_direction * (ds / R)
            x = ox + R * math.cos(beta0 + ang_step)
            y = oy + R * math.sin(beta0 + ang_step)
            bearing = seg.start_bearing_rad + ang_step
            return (x, y, bearing, seg.turn_direction / R)

        # spiral_out: trace backward from ST (end_xy_m) along reversed tangent
        R = float(seg.radius_m or 250.0)
        Ls = seg.length_m
        u_back = max(0.0, min(Ls, Ls - ds))
        rev_bearing = seg.end_bearing_rad + math.pi
        xl, yl, thl, _ = evaluate_euler_spiral(u_back, R, Ls, direction=-seg.turn_direction)
        ca, sa = math.cos(rev_bearing), math.sin(rev_bearing)
        x = seg.end_xy_m[0] + xl * ca - yl * sa
        y = seg.end_xy_m[1] + xl * sa + yl * ca
        bearing = (rev_bearing + thl) - math.pi
        kappa = seg.turn_direction * (u_back / (R * Ls))
        return (x, y, self._normalize_angle_rad(bearing), kappa)

    def sample_vertical(self, station_m: float) -> tuple[float, float]:
        """Return (elevation_m, grade_pct) at station_m."""
        pvis = self._pvis
        s = float(station_m)
        if s <= pvis[0].station_m:
            ds = max(1e-6, pvis[1].station_m - pvis[0].station_m)
            g = (pvis[1].elevation_m - pvis[0].elevation_m) / ds
            return (pvis[0].elevation_m + g * (s - pvis[0].station_m), g * 100.0)
        if s >= pvis[-1].station_m:
            ds = max(1e-6, pvis[-1].station_m - pvis[-2].station_m)
            g = (pvis[-1].elevation_m - pvis[-2].elevation_m) / ds
            return (pvis[-1].elevation_m + g * (s - pvis[-1].station_m), g * 100.0)

        for vc in self._v_curves:
            if vc.curve_length_m > 1e-6 and vc.bvc_station_m - 1e-9 <= s <= vc.evc_station_m + 1e-9:
                g1 = vc.g1_pct / 100.0
                g2 = vc.g2_pct / 100.0
                z_bvc = vc.pvi_elevation_m - g1 * (0.5 * vc.curve_length_m)
                x = max(0.0, min(vc.curve_length_m, s - vc.bvc_station_m))
                z = z_bvc + g1 * x + ((g2 - g1) / (2.0 * vc.curve_length_m)) * (x * x)
                g_inst = (g1 + ((g2 - g1) / vc.curve_length_m) * x) * 100.0
                return (z, g_inst)

        for i in range(len(pvis) - 1):
            a, b = pvis[i], pvis[i + 1]
            if a.station_m - 1e-9 <= s <= b.station_m + 1e-9:
                ds = max(1e-6, b.station_m - a.station_m)
                g = (b.elevation_m - a.elevation_m) / ds
                return (a.elevation_m + g * (s - a.station_m), g * 100.0)
        return (pvis[-1].elevation_m, 0.0)

    def sample_superelevation_cant(self, station_m: float) -> tuple[float, float]:
        """Return (superelevation_pct, cant_mm) at station_m via linear spiral runoff."""
        s = float(station_m)
        base_sup = self.req.normal_crown_pct if self.req.mode == "highway" else 0.0
        for cv in self._curves:
            if cv.ts_station_m - 1e-9 <= s <= cv.st_station_m + 1e-9:
                sc = compute_superelevation_and_cant(
                    mode=self.req.mode,
                    design_speed_kmh=self.req.design_speed_kmh,
                    radius_m=cv.radius_m,
                    carriageway_width_m=self.req.carriageway_width_m,
                    max_superelevation_pct=self.req.max_superelevation_pct,
                    normal_crown_pct=self.req.normal_crown_pct,
                    max_side_friction=self.req.max_side_friction,
                    track_gauge_m=self.req.track_gauge_m,
                    max_cant_mm=self.req.max_cant_mm,
                    max_cant_deficiency_mm=self.req.max_cant_deficiency_mm,
                )
                target_sup = float(sc["superelevation_pct"]) * cv.turn_direction
                target_cant = float(sc["cant_applied_mm"]) * cv.turn_direction
                if s <= cv.sc_station_m and cv.ls_in_m > 1e-6:
                    t = max(0.0, min(1.0, (s - cv.ts_station_m) / cv.ls_in_m))
                    return (base_sup + t * (target_sup - base_sup), t * target_cant)
                if s >= cv.cs_station_m and cv.ls_out_m > 1e-6:
                    t = max(0.0, min(1.0, (cv.st_station_m - s) / cv.ls_out_m))
                    return (base_sup + t * (target_sup - base_sup), t * target_cant)
                return (target_sup, target_cant)
        return (base_sup, 0.0)

    def sample_station(self, station_m: float, *, offset_m: float = 0.0) -> AlignmentSamplePoint:
        """Sample full 3D point, tangent bearing, normal vector, grade, superelevation & cant."""
        x, y, bearing_rad, kappa = self.sample_horizontal(station_m)
        z, grade_pct = self.sample_vertical(station_m)
        sup_pct, cant_mm = self.sample_superelevation_cant(station_m)
        tx, ty = math.cos(bearing_rad), math.sin(bearing_rad)
        nx, ny = -math.sin(bearing_rad), math.cos(bearing_rad)  # left normal
        xw = x + offset_m * nx
        yw = y + offset_m * ny
        bearing_deg = math.degrees(bearing_rad)
        azimuth_deg = (90.0 - bearing_deg) % 360.0
        return AlignmentSamplePoint(
            station_m=float(station_m),
            x_m=float(xw),
            y_m=float(yw),
            z_m=float(z),
            bearing_rad=float(bearing_rad),
            bearing_deg=float(bearing_deg),
            azimuth_deg=float(azimuth_deg),
            curvature_1_m=float(kappa),
            grade_pct=float(grade_pct),
            superelevation_pct=float(sup_pct),
            cant_mm=float(cant_mm),
            tangent_xy=(float(tx), float(ty)),
            normal_xy=(float(nx), float(ny)),
        )

    def _build_audit_entries(
        self,
        req: CivilAlignmentRequest,
        curves: list[HorizontalCurveSummary],
        v_curves: list[VerticalCurveSummary],
        sup_table: list[dict[str, Any]],
    ) -> list[CalculationAuditEntry]:
        builder = AuditTrailBuilder(SOLVER_VERSION)
        code_std = "IRC:73-2023" if req.jurisdiction == "IN" else "AASHTO Green Book (GDHS-7)"
        code_ed = "2023" if req.jurisdiction == "IN" else "7th Edition (2018)"
        if req.mode == "rail":
            code_std = "AREMA / IRSOD / EN 13803"
            code_ed = "2023"

        if curves:
            c0 = curves[0]
            builder.add_check(
                check_id=f"clothoid_spiral_tau_c{c0.curve_index}",
                discipline="civil",
                title="Euler Clothoid Spiral Deflection Angle",
                inputs=[
                    AuditInputItem(name="ls_m", value=c0.ls_in_m, unit="m", source=req.input_source),
                    AuditInputItem(name="radius_m", value=c0.radius_m, unit="m", source=req.input_source),
                ],
                formula="tau = L_s / (2 * R); A = sqrt(R * L_s)",
                substitution=f"tau = {c0.ls_in_m:.3f} / (2 * {c0.radius_m:.3f}) = {c0.spiral_angle_rad:.6f} rad",
                si_units="rad",
                code_standard=code_std,
                code_edition=code_ed,
                code_clause="Horizontal Transition Spiral",
                demand_value=c0.spiral_angle_rad,
                capacity_value=max(c0.deflection_rad * 0.5, 1e-6),
                utilization_ratio=c0.spiral_angle_rad / max(c0.deflection_rad * 0.5, 1e-6),
                status="PASS" if 2.0 * c0.spiral_angle_rad <= c0.deflection_rad + 1e-6 else "FAIL",
                coverage="SUPPORTED",
            )

        for vc in v_curves:
            if vc.curve_type == "grade_break":
                continue
            ur = vc.k_min_ssd / max(vc.k_provided, 1e-6)
            builder.add_check(
                check_id=f"vertical_k_pvi_{vc.pvi_index}",
                discipline="civil",
                title=f"Vertical {vc.curve_type.title()} Curve K-Value & SSD",
                inputs=[
                    AuditInputItem(name="design_speed_kmh", value=req.design_speed_kmh, unit="km/h", source=req.input_source),
                    AuditInputItem(name="curve_length_m", value=vc.curve_length_m, unit="m", source=req.input_source),
                    AuditInputItem(name="grade_diff_pct", value=vc.grade_diff_a_pct, unit="%", source=req.input_source),
                ],
                formula="K = L_v / |g2 - g1| >= K_min(SSD)",
                substitution=f"K = {vc.curve_length_m:.2f} / {vc.grade_diff_a_pct:.3f} = {vc.k_provided:.2f} >= {vc.k_min_ssd:.2f}",
                si_units="m/%",
                code_standard=code_std,
                code_edition=code_ed,
                code_clause="Vertical Sight Distance",
                demand_value=vc.k_min_ssd,
                capacity_value=max(vc.k_provided, 1e-6),
                utilization_ratio=ur,
                status="PASS" if vc.k_ssd_ok else "FAIL",
                coverage="SUPPORTED",
            )

        for row in sup_table:
            if req.mode == "rail":
                ur = abs(row["cant_deficiency_mm"]) / max(req.max_cant_deficiency_mm, 1e-6)
                builder.add_check(
                    check_id=f"rail_cant_c{row['curve_index']}",
                    discipline="civil",
                    title="Railway Equilibrium Cant & Deficiency",
                    inputs=[
                        AuditInputItem(name="track_gauge_m", value=req.track_gauge_m, unit="m", source=req.input_source),
                        AuditInputItem(name="design_speed_kmh", value=req.design_speed_kmh, unit="km/h", source=req.input_source),
                        AuditInputItem(name="radius_m", value=row["radius_m"], unit="m", source=req.input_source),
                    ],
                    formula="e_eq = G * v^2 / (g * R); C_d = C_eq - C_a",
                    substitution=f"C_eq = {row['cant_eq_mm']:.2f} mm, C_a = {row['cant_applied_mm']:.2f} mm, C_d = {row['cant_deficiency_mm']:.2f} mm",
                    si_units="mm",
                    code_standard="AREMA / IRSOD / EN 13803",
                    code_edition="2023",
                    code_clause="Cant & Cant Deficiency",
                    demand_value=abs(row["cant_deficiency_mm"]),
                    capacity_value=req.max_cant_deficiency_mm,
                    utilization_ratio=ur,
                    status="PASS" if row["attainment_ok"] else "FAIL",
                    coverage="SUPPORTED",
                )
            else:
                ur = row["superelevation_pct"] / max(req.max_superelevation_pct, 1e-6)
                builder.add_check(
                    check_id=f"highway_superelevation_c{row['curve_index']}",
                    discipline="civil",
                    title="Highway Superelevation & Side Friction",
                    inputs=[
                        AuditInputItem(name="design_speed_kmh", value=req.design_speed_kmh, unit="km/h", source=req.input_source),
                        AuditInputItem(name="radius_m", value=row["radius_m"], unit="m", source=req.input_source),
                    ],
                    formula="e + f = V^2 / (127 * R)",
                    substitution=f"e = {row['superelevation_pct']:.2f}% (limit {req.max_superelevation_pct:.2f}%)",
                    si_units="%",
                    code_standard=code_std,
                    code_edition=code_ed,
                    code_clause="Superelevation & Friction",
                    demand_value=row["superelevation_pct"],
                    capacity_value=req.max_superelevation_pct,
                    utilization_ratio=ur,
                    status="PASS" if row["attainment_ok"] else "FAIL",
                    coverage="SUPPORTED",
                )
        return builder.entries()

    def _build_2d_views(
        self,
        samples: list[AlignmentSamplePoint],
        curves: list[HorizontalCurveSummary],
        v_curves: list[VerticalCurveSummary],
    ) -> list[dict[str, Any]]:
        xs = [p.x_m for p in samples] or [0.0, 100.0]
        ys = [p.y_m for p in samples] or [0.0, 100.0]
        stas = [p.station_m for p in samples] or [0.0, 100.0]
        zs = [p.z_m for p in samples] or [95.0, 105.0]
        min_s, max_s = min(stas), max(stas)
        min_z, max_z = min(zs) - 2.0, max(zs) + 2.0

        plan_view = {
            "view_id": "civil-horizontal-alignment-plan",
            "studio_id": "civil",
            "kind": "plan",
            "title": "Horizontal Clothoid Alignment Plan (TS-SC-CS-ST)",
            "units": "m",
            "bounds": [min(xs) - 20.0, min(ys) - 20.0, max(xs) + 20.0, max(ys) + 20.0],
            "layers": [
                {
                    "id": "centerline",
                    "label": "Centerline",
                    "color": "#2563EB",
                    "primitives": [
                        {
                            "type": "polyline",
                            "points": [[round(p.x_m, 3), round(p.y_m, 3)] for p in samples],
                        }
                    ],
                },
                {
                    "id": "cardinals",
                    "label": "TS/SC/CS/ST Markers",
                    "color": "#DC2626",
                    "primitives": [
                        {
                            "type": "circle",
                            "cx": round(pt[0], 3),
                            "cy": round(pt[1], 3),
                            "r": 2.5,
                            "label": lbl,
                        }
                        for cv in curves
                        for lbl, pt in (
                            (f"TS{cv.curve_index}", cv.ts_xy_m),
                            (f"SC{cv.curve_index}", cv.sc_xy_m),
                            (f"CS{cv.curve_index}", cv.cs_xy_m),
                            (f"ST{cv.curve_index}", cv.st_xy_m),
                        )
                    ],
                },
            ],
            "series": [
                {
                    "id": "xy_plan",
                    "label": "Centerline (X, Y)",
                    "color": "#2563EB",
                    "points": [[round(p.x_m, 3), round(p.y_m, 3)] for p in samples],
                }
            ],
        }

        profile_view = {
            "view_id": "civil-alignment-vertical-profile",
            "studio_id": "civil",
            "kind": "alignment_profile",
            "title": "Longitudinal Profile & Superelevation / Cant Diagram",
            "units": "m",
            "bounds": [min_s, min_z, max(min_s + 1.0, max_s), max(min_z + 1.0, max_z)],
            "layers": [
                {
                    "id": "vertical_grade",
                    "label": "Design Profile (Z vs Station)",
                    "color": "#059669",
                    "primitives": [
                        {
                            "type": "polyline",
                            "points": [[round(p.station_m, 3), round(p.z_m, 3)] for p in samples],
                        }
                    ],
                }
            ],
            "series": [
                {
                    "id": "design_elevation",
                    "label": "Design Elevation (m)",
                    "color": "#059669",
                    "points": [[round(p.station_m, 3), round(p.z_m, 3)] for p in samples],
                },
                {
                    "id": "superelevation",
                    "label": "Superelevation (%)" if self.req.mode == "highway" else "Applied Cant (cm)",
                    "color": "#D97706",
                    "points": [
                        [
                            round(p.station_m, 3),
                            round(p.superelevation_pct if self.req.mode == "highway" else p.cant_mm / 10.0, 3),
                        ]
                        for p in samples
                    ],
                },
            ],
        }
        return [plan_view, profile_view]

    def _build_schedules(
        self,
        curves: list[HorizontalCurveSummary],
        v_curves: list[VerticalCurveSummary],
        sup_table: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        curve_sched = {
            "schedule_id": "civil-horizontal-curves",
            "studio_id": "civil",
            "title": "Horizontal Clothoid Curve Table (TS-SC-CS-ST)",
            "columns": [
                {"key": "curve_index", "label": "Curve", "numeric": True},
                {"key": "radius_m", "label": "Radius", "unit": "m", "numeric": True},
                {"key": "ls_m", "label": "Spiral Ls", "unit": "m", "numeric": True},
                {"key": "lc_m", "label": "Arc Lc", "unit": "m", "numeric": True},
                {"key": "tau_deg", "label": "Spiral Tau", "unit": "deg", "numeric": True},
                {"key": "ts_station_m", "label": "TS Sta", "unit": "m", "numeric": True},
                {"key": "sc_station_m", "label": "SC Sta", "unit": "m", "numeric": True},
                {"key": "cs_station_m", "label": "CS Sta", "unit": "m", "numeric": True},
                {"key": "st_station_m", "label": "ST Sta", "unit": "m", "numeric": True},
            ],
            "rows": [
                {
                    "curve_index": cv.curve_index,
                    "radius_m": round(cv.radius_m, 3),
                    "ls_m": round(cv.ls_in_m, 3),
                    "lc_m": round(cv.lc_m, 3),
                    "tau_deg": round(math.degrees(cv.spiral_angle_rad), 4),
                    "ts_station_m": round(cv.ts_station_m, 3),
                    "sc_station_m": round(cv.sc_station_m, 3),
                    "cs_station_m": round(cv.cs_station_m, 3),
                    "st_station_m": round(cv.st_station_m, 3),
                }
                for cv in curves
            ],
        }
        pvi_sched = {
            "schedule_id": "civil-vertical-pvis",
            "studio_id": "civil",
            "title": "Vertical Profile PVI & K-Value Table",
            "columns": [
                {"key": "pvi_index", "label": "PVI", "numeric": True},
                {"key": "pvi_station_m", "label": "Station", "unit": "m", "numeric": True},
                {"key": "pvi_elevation_m", "label": "Elev", "unit": "m", "numeric": True},
                {"key": "curve_type", "label": "Type"},
                {"key": "curve_length_m", "label": "Lv", "unit": "m", "numeric": True},
                {"key": "k_provided", "label": "K Prov", "unit": "m/%", "numeric": True},
                {"key": "k_min_ssd", "label": "K Min SSD", "unit": "m/%", "numeric": True},
                {"key": "ssd_m", "label": "SSD", "unit": "m", "numeric": True},
                {"key": "k_ssd_ok", "label": "OK"},
            ],
            "rows": [
                {
                    "pvi_index": vc.pvi_index,
                    "pvi_station_m": round(vc.pvi_station_m, 3),
                    "pvi_elevation_m": round(vc.pvi_elevation_m, 3),
                    "curve_type": vc.curve_type,
                    "curve_length_m": round(vc.curve_length_m, 3),
                    "k_provided": round(vc.k_provided, 2),
                    "k_min_ssd": round(vc.k_min_ssd, 2),
                    "ssd_m": round(vc.ssd_m, 2),
                    "k_ssd_ok": vc.k_ssd_ok,
                }
                for vc in v_curves
            ],
        }
        sup_sched = {
            "schedule_id": "civil-superelevation-cant",
            "studio_id": "civil",
            "title": "Superelevation & Rail Cant Attainment Schedule",
            "columns": [
                {"key": "curve_index", "label": "Curve", "numeric": True},
                {"key": "radius_m", "label": "Radius", "unit": "m", "numeric": True},
                {"key": "superelevation_pct", "label": "Superelev", "unit": "%", "numeric": True},
                {"key": "cant_eq_mm", "label": "Cant Eq", "unit": "mm", "numeric": True},
                {"key": "cant_applied_mm", "label": "Cant App", "unit": "mm", "numeric": True},
                {"key": "cant_deficiency_mm", "label": "Cant Def", "unit": "mm", "numeric": True},
                {"key": "attainment_ok", "label": "OK"},
            ],
            "rows": sup_table,
        }
        return [curve_sched, pvi_sched, sup_sched]

    def _build_verifier_inputs(
        self,
        req: CivilAlignmentRequest,
        curves: list[HorizontalCurveSummary],
        sup_table: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not curves:
            return {}
        cv = curves[0]
        v_ms = req.design_speed_kmh / 3.6
        cant_eq_m = (req.track_gauge_m * v_ms * v_ms) / (GRAVITY_M_S2 * cv.radius_m)
        payload: dict[str, Any] = {
            "ls_m": cv.ls_in_m,
            "radius_m": cv.radius_m,
            "spiral_angle_rad": cv.spiral_angle_rad,
            "clothoid_a_m": cv.clothoid_a_m,
        }
        if req.mode == "rail" or sup_table:
            payload.update(
                {
                    "design_speed_kmh": req.design_speed_kmh,
                    "track_gauge_m": req.track_gauge_m,
                    "cant_m": cant_eq_m,
                }
            )
        return {"alignment_clothoid": payload}


# =============================================================================
# 4. LandXML 1.2 & IFC4X3 IfcAlignment Exporters
# =============================================================================


def export_landxml_12(result: ClothoidAlignmentResult | ClothoidAlignment) -> str:
    """Export horizontal + vertical alignment (+ rail cant) to valid LandXML 1.2 XML."""
    res = result.result if isinstance(result, ClothoidAlignment) else result
    root = ET.Element(
        "LandXML",
        {
            "xmlns": "http://www.landxml.org/schema/LandXML-1.2",
            "version": "1.2",
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "readOnly": "false",
        },
    )
    units = ET.SubElement(root, "Units")
    ET.SubElement(
        units,
        "Metric",
        {
            "areaUnit": "squareMeter",
            "linearUnit": "meter",
            "volumeUnit": "cubicMeter",
            "temperatureUnit": "celsius",
            "pressureUnit": "milliBars",
            "angularUnit": "decimal degrees",
            "directionUnit": "decimal degrees",
        },
    )
    ET.SubElement(
        root,
        "Application",
        {"name": "StruvoCivil", "manufacturer": "StruvoCivil", "version": res.solver_version},
    )

    alignments = ET.SubElement(root, "Alignments")
    al = ET.SubElement(
        alignments,
        "Alignment",
        {
            "name": res.alignment_name,
            "length": f"{res.total_length_m:.6f}",
            "staStart": f"{res.start_station_m:.6f}",
            "state": "proposed",
        },
    )
    cg = ET.SubElement(al, "CoordGeom")
    for seg in res.horizontal_segments:
        s_str = f"{seg.start_xy_m[1]:.6f} {seg.start_xy_m[0]:.6f}"  # LandXML uses Northing Easting
        e_str = f"{seg.end_xy_m[1]:.6f} {seg.end_xy_m[0]:.6f}"
        if seg.kind == "line":
            el = ET.SubElement(cg, "Line", {"length": f"{seg.length_m:.6f}", "dir": f"{math.degrees(seg.start_bearing_rad):.6f}"})
            ET.SubElement(el, "Start").text = s_str
            ET.SubElement(el, "End").text = e_str
        elif seg.kind == "circular":
            rot = "ccw" if seg.turn_direction >= 0 else "cw"
            el = ET.SubElement(
                cg,
                "Curve",
                {
                    "rot": rot,
                    "radius": f"{seg.radius_m or 0.0:.6f}",
                    "length": f"{seg.length_m:.6f}",
                },
            )
            ET.SubElement(el, "Start").text = s_str
            if seg.center_xy_m is not None:
                ET.SubElement(el, "Center").text = f"{seg.center_xy_m[1]:.6f} {seg.center_xy_m[0]:.6f}"
            ET.SubElement(el, "End").text = e_str
        else:
            rot = "ccw" if seg.turn_direction >= 0 else "cw"
            r_start = "INF" if seg.kind == "spiral_in" else f"{seg.radius_m or 0.0:.6f}"
            r_end = f"{seg.radius_m or 0.0:.6f}" if seg.kind == "spiral_in" else "INF"
            el = ET.SubElement(
                cg,
                "Spiral",
                {
                    "length": f"{seg.length_m:.6f}",
                    "radiusStart": r_start,
                    "radiusEnd": r_end,
                    "rot": rot,
                    "spiType": "clothoid",
                    "theta": f"{math.degrees(seg.spiral_angle_rad):.6f}",
                },
            )
            ET.SubElement(el, "Start").text = s_str
            ET.SubElement(el, "End").text = e_str

    prof = ET.SubElement(al, "Profile", {"name": f"{res.alignment_name}-VProf"})
    p_align = ET.SubElement(prof, "ProfAlign", {"name": "Design-FG"})
    for idx, pvi in enumerate(res.pvis):
        if pvi.curve_length_m > 1e-6 and 0 < idx < len(res.pvis) - 1:
            el = ET.SubElement(p_align, "ParaCurve", {"length": f"{pvi.curve_length_m:.6f}"})
            el.text = f"{pvi.station_m:.6f} {pvi.elevation_m:.6f}"
        else:
            el = ET.SubElement(p_align, "PVI")
            el.text = f"{pvi.station_m:.6f} {pvi.elevation_m:.6f}"

    if res.mode == "rail" and res.superelevation_cant_table:
        cant = ET.SubElement(al, "Cant", {"name": "Track-Cant", "gauge": f"{res.verifier_inputs.get('alignment_clothoid', {}).get('track_gauge_m', 1.676):.4f}"})
        for row in res.superelevation_cant_table:
            ET.SubElement(
                cant,
                "CantStation",
                {
                    "station": f"{row['sc_station_m']:.6f}",
                    "appliedCant": f"{row['cant_applied_mm']:.3f}",
                    "equilibriumCant": f"{row['cant_eq_mm']:.3f}",
                },
            )

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode")


def export_ifc4x3_alignment(result: ClothoidAlignmentResult | ClothoidAlignment) -> str:
    """Export alignment to IFC4X3_ADD2 STEP Physical File containing IfcAlignment entities."""
    res = result.result if isinstance(result, ClothoidAlignment) else result
    lines: list[str] = []
    eid = 0

    def add(expr: str) -> int:
        nonlocal eid
        eid += 1
        lines.append(f"#{eid}={expr};")
        return eid

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    u_len = add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
    u_ang = add("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)")
    u_ass = add(f"IFCUNITASSIGNMENT((#{u_len},#{u_ang}))")
    pt0 = add("IFCCARTESIANPOINT((0.,0.,0.))")
    ax0 = add(f"IFCAXIS2PLACEMENT3D(#{pt0},$,$)")
    ctx = add(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{ax0},$)")
    oh = add("IFCOWNERHISTORY($,$,$,.ADDED.,$,$,$,0)")
    proj = add(f"IFCPROJECT('0000000000000000000001',#{oh},'{res.alignment_name}',$,$,$,$,(#{ctx}),#{u_ass})")
    site = add(f"IFCSITE('0000000000000000000002',#{oh},'Alignment-Site',$,$,$,$,$,.ELEMENT.,$,$,$,$,$)")
    add(f"IFCRELAGGREGATES('0000000000000000000003',#{oh},$,$,#{proj},(#{site}))")

    align_ent = add(f"IFCALIGNMENT('0000000000000000000004',#{oh},'{res.alignment_name}',$,$,$,$,$,.USERDEFINED.)")
    add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('0000000000000000000005',#{oh},$,$,(#{align_ent}),#{site})")

    horiz = add(f"IFCALIGNMENTHORIZONTAL('0000000000000000000006',#{oh},'Horizontal',$,$,$,$)")
    h_seg_refs: list[str] = []
    for idx, seg in enumerate(res.horizontal_segments, start=1):
        p2d = add(f"IFCCARTESIANPOINT(({seg.start_xy_m[0]:.6f},{seg.start_xy_m[1]:.6f}))")
        if seg.kind == "line":
            predef = ".LINE."
            r_start = "$"
            r_end = "$"
        elif seg.kind == "circular":
            predef = ".CIRCULARARC."
            r_signed = float(seg.radius_m or 0.0) * (1.0 if seg.turn_direction >= 0 else -1.0)
            r_start = f"{r_signed:.6f}"
            r_end = f"{r_signed:.6f}"
        else:
            predef = ".CLOTHOID."
            r_signed = float(seg.radius_m or 0.0) * (1.0 if seg.turn_direction >= 0 else -1.0)
            r_start = "$" if seg.kind == "spiral_in" else f"{r_signed:.6f}"
            r_end = f"{r_signed:.6f}" if seg.kind == "spiral_in" else "$"
        design_p = add(
            f"IFCALIGNMENTHORIZONTALSEGMENT($,$,#{p2d},{seg.start_bearing_rad:.8f},{r_start},{r_end},{seg.length_m:.6f},$,{predef})"
        )
        seg_ent = add(
            f"IFCALIGNMENTSEGMENT('HSEG{idx:04d}',#{oh},'{seg.segment_id}',$,$,$,$,#{design_p})"
        )
        h_seg_refs.append(f"#{seg_ent}")
    add(f"IFCRELNESTS('H-NESTS-01',#{oh},$,$,#{horiz},({','.join(h_seg_refs)}))")

    vert = add(f"IFCALIGNMENTVERTICAL('0000000000000000000007',#{oh},'Vertical',$,$,$,$)")
    v_seg_refs: list[str] = []
    pvis = res.pvis
    for idx in range(len(pvis) - 1):
        a, b = pvis[idx], pvis[idx + 1]
        ds = max(1e-6, b.station_m - a.station_m)
        g = (b.elevation_m - a.elevation_m) / ds
        vp = add(f"IFCALIGNMENTVERTICALSEGMENT($,$,{a.station_m:.6f},{ds:.6f},{a.elevation_m:.6f},{g:.8f},{g:.8f},$,.CONSTANTGRADIENT.)")
        vs = add(f"IFCALIGNMENTSEGMENT('VSEG{idx + 1:04d}',#{oh},'V-{idx + 1}',$,$,$,$,#{vp})")
        v_seg_refs.append(f"#{vs}")
    if v_seg_refs:
        add(f"IFCRELNESTS('V-NESTS-01',#{oh},$,$,#{vert},({','.join(v_seg_refs)}))")

    sub_layouts = [f"#{horiz}", f"#{vert}"]
    if res.mode == "rail":
        cant_ent = add(f"IFCALIGNMENTCANT('0000000000000000000008',#{oh},'Cant',$,$,$,$,{res.verifier_inputs.get('alignment_clothoid', {}).get('track_gauge_m', 1.676):.4f})")
        c_refs: list[str] = []
        for idx, row in enumerate(res.superelevation_cant_table, start=1):
            c_m = float(row["cant_applied_mm"]) / 1000.0
            cp = add(f"IFCALIGNMENTCANTSEGMENT($,$,{row['ts_station_m']:.6f},{max(1.0, row['ls_m']):.6f},0.,{c_m:.6f},0.,0.,.LINEARTRANSITION.)")
            cs = add(f"IFCALIGNMENTSEGMENT('CSEG{idx:04d}',#{oh},'C-{idx}',$,$,$,$,#{cp})")
            c_refs.append(f"#{cs}")
        if c_refs:
            add(f"IFCRELNESTS('C-NESTS-01',#{oh},$,$,#{cant_ent},({','.join(c_refs)}))")
        sub_layouts.append(f"#{cant_ent}")

    add(f"IFCRELNESTS('ALIGN-NESTS',#{oh},$,$,#{align_ent},({','.join(sub_layouts)}))")

    header = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "FILE_DESCRIPTION(('ViewDefinition [Alignment-based]'),'2;1');\n"
        f"FILE_NAME('{res.alignment_name}.ifc','{ts}',('StruvoCivil'),('StruvoCivil'),'{res.solver_version}','StruvoCivil','');\n"
        "FILE_SCHEMA(('IFC4X3_ADD2'));\n"
        "ENDSEC;\n"
        "DATA;\n"
    )
    return header + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n"


def generate_clothoid_alignment(req: CivilAlignmentRequest | dict[str, Any]) -> ClothoidAlignmentResult:
    """Entry-point helper accepting CivilAlignmentRequest or dict."""
    parsed = req if isinstance(req, CivilAlignmentRequest) else CivilAlignmentRequest.model_validate(req)
    return ClothoidAlignment(parsed).result


__all__ = [
    "AlignmentSamplePoint",
    "CivilAlignmentRequest",
    "ClothoidAlignment",
    "ClothoidAlignmentResult",
    "HorizontalCurveSummary",
    "HorizontalSegment",
    "PVISpec",
    "VerticalCurveSummary",
    "compute_sight_distance_and_k",
    "compute_superelevation_and_cant",
    "evaluate_euler_spiral",
    "export_ifc4x3_alignment",
    "export_landxml_12",
    "generate_clothoid_alignment",
]
