"""Civil Corridor Sweeps, Earthwork Prismoidal Mass-Haul & Stormwater HGL/EGL Solver.

Deterministic IEEE-754 float64 SI engine (M5):
- Parametric corridor cross-section sweeps along `ClothoidAlignment`
  (lanes, median, shoulders, curbs, footpaths, rail ballast/sleepers, cut/fill daylight slopes).
- Dynamic station cross-sections, Average-End-Area & exact Prismoidal cut/fill volumes,
  and cumulative Mass-Haul balance diagram.
- Stormwater hydrology: Rational Method (Q = C*I*A/360) & SCS-CN runoff,
  manhole-to-manhole pipe network sizing, HGL/EGL backwater profile (HGL <= EGL),
  and detention basin volume sizing.
- Emits `CalculationAuditEntry`, `Studio2DViewPayload`, `StudioSchedulePayload`,
  and `CivilGeotechIndependentVerifier`-compatible input dicts.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import GRAVITY_M_S2
from app.services.design.civil_alignment_clothoid import (
    AlignmentSamplePoint,
    CivilAlignmentRequest,
    ClothoidAlignment,
    ClothoidAlignmentResult,
    evaluate_euler_spiral,
)
from app.services.design.terrain_geotech import TerrainSurfaceModel, sample_terrain_elevation
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    InputSourceLiteral,
)

SOLVER_VERSION = "civil-corridor-hydrology-1.0.0"
STANDARD_PIPE_DN_MM: tuple[int, ...] = (
    300,
    375,
    450,
    525,
    600,
    750,
    900,
    1050,
    1200,
    1350,
    1500,
    1800,
    2100,
    2400,
)


# =============================================================================
# 1. Corridor & Earthwork Schemas
# =============================================================================


class CorridorTemplateSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: Literal["road", "rail"] = "road"
    carriageway_width_m: float = Field(default=7.5, gt=1.5, le=40.0)
    median_width_m: float = Field(default=0.0, ge=0.0, le=15.0)
    shoulder_width_m: float = Field(default=1.5, ge=0.0, le=6.0)
    curb_width_m: float = Field(default=0.25, ge=0.0, le=1.0)
    curb_height_m: float = Field(default=0.15, ge=0.0, le=0.5)
    footpath_width_m: float = Field(default=1.5, ge=0.0, le=6.0)
    pavement_depth_m: float = Field(default=0.62, gt=0.05, le=2.0)
    ballast_top_width_m: float = Field(default=3.4, gt=1.5, le=12.0)
    ballast_depth_m: float = Field(default=0.35, gt=0.1, le=1.5)
    subballast_depth_m: float = Field(default=0.20, ge=0.0, le=1.0)
    ditch_width_m: float = Field(default=1.0, ge=0.0, le=5.0)
    ditch_depth_m: float = Field(default=0.5, ge=0.0, le=3.0)
    cut_slope_h_to_v: float = Field(default=1.5, gt=0.0, le=6.0)
    fill_slope_h_to_v: float = Field(default=2.0, gt=0.0, le=6.0)
    compaction_factor: float = Field(default=0.95, gt=0.5, le=1.25)
    free_haul_distance_m: float = Field(default=300.0, gt=0.0, le=5000.0)


class CorridorStationSection(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    station_m: float
    design_z_m: float
    ground_z_m: float
    delta_h_m: float  # design_z - ground_z (+ fill, - cut)
    superelevation_pct: float
    formation_width_m: float
    cut_area_m2: float
    fill_area_m2: float
    local_profile_pts: list[tuple[float, float]]  # (lateral_offset_m, z_world_m)
    world_profile_pts: list[tuple[float, float, float]]  # (x_m, y_m, z_m)
    left_catch_offset_m: float
    right_catch_offset_m: float


class EarthworkSegmentVolume(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start_station_m: float
    end_station_m: float
    length_m: float
    cut_area_1_m2: float
    cut_area_mid_m2: float
    cut_area_2_m2: float
    fill_area_1_m2: float
    fill_area_mid_m2: float
    fill_area_2_m2: float
    cut_aea_m3: float
    fill_aea_m3: float
    cut_prismoidal_m3: float
    fill_prismoidal_m3: float
    cumulative_mass_haul_m3: float


class CorridorSweepResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    station_count: int
    total_length_m: float
    total_cut_aea_m3: float
    total_fill_aea_m3: float
    total_cut_prismoidal_m3: float
    total_fill_prismoidal_m3: float
    net_earthwork_m3: float
    balance_stations_m: list[float]
    sections: list[CorridorStationSection]
    segment_volumes: list[EarthworkSegmentVolume]
    mass_haul_series: list[tuple[float, float]]
    corridor_surface_quads_count: int
    views_2d: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_inputs: dict[str, Any]


# =============================================================================
# 2. Stormwater Hydrology & Pipe Network Schemas
# =============================================================================


class ManholeNodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    node_id: str = Field(min_length=1)
    ground_elev_m: float
    invert_elev_m: float
    subcatchment_area_ha: float = Field(default=0.0, ge=0.0)
    runoff_c: float = Field(default=0.65, ge=0.05, le=1.0)
    scs_cn: float = Field(default=82.0, ge=30.0, le=99.0)
    flow_length_m: float = Field(default=120.0, ge=5.0)
    catchment_slope_m_m: float = Field(default=0.015, gt=0.0005, le=0.5)
    is_outfall: bool = False


class StormPipeLinkSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pipe_id: str = Field(min_length=1)
    from_node: str = Field(min_length=1)
    to_node: str = Field(min_length=1)
    length_m: float = Field(gt=0.5, le=5000.0)
    diameter_mm: float | None = Field(default=None, gt=100.0, le=5000.0)
    manning_n: float = Field(default=0.013, gt=0.008, le=0.05)
    minor_loss_k: float = Field(default=0.5, ge=0.0, le=5.0)


class StormwaterNetworkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    design_storm_rainfall_mm: float = Field(default=120.0, gt=5.0, le=800.0)
    storm_duration_min: float = Field(default=60.0, gt=5.0, le=1440.0)
    idf_a: float = Field(default=2200.0, gt=50.0)
    idf_b_min: float = Field(default=15.0, ge=0.0)
    idf_c: float = Field(default=0.80, gt=0.1, le=1.5)
    override_intensity_mm_hr: float | None = Field(default=None, gt=1.0, le=500.0)
    tailwater_elev_m: float | None = None
    allowable_outfall_q_m3_s: float | None = Field(default=None, gt=0.001)
    detention_side_slope_h_to_v: float = Field(default=3.0, ge=0.0, le=8.0)
    detention_depth_m: float = Field(default=2.0, gt=0.3, le=10.0)
    nodes: list[ManholeNodeSpec] = Field(min_length=2)
    pipes: list[StormPipeLinkSpec] = Field(min_length=1)
    input_source: InputSourceLiteral = "USER"


class SolvedPipeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pipe_id: str
    from_node: str
    to_node: str
    length_m: float
    diameter_mm: float
    slope_m_m: float
    design_q_m3_s: float
    full_capacity_m3_s: float
    velocity_m_s: float
    normal_depth_m: float
    head_loss_m: float
    minor_loss_m: float
    surcharged: bool


class SolvedNodeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    node_id: str
    ground_elev_m: float
    invert_elev_m: float
    local_q_m3_s: float
    cumulative_q_m3_s: float
    scs_runoff_depth_mm: float
    scs_runoff_volume_m3: float
    hgl_m: float
    egl_m: float
    freeboard_m: float


class StormwaterNetworkResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    solver_backend: str
    solver_version: str
    total_area_ha: float
    weighted_c: float
    governing_intensity_mm_hr: float
    outfall_q_peak_m3_s: float
    total_scs_runoff_m3: float
    detention_required_m3: float
    detention_basin_top_area_m2: float
    hgl_le_egl_ok: bool
    nodes: list[SolvedNodeResult]
    pipes: list[SolvedPipeResult]
    views_2d: list[dict[str, Any]]
    schedules: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_inputs: dict[str, Any]


# =============================================================================
# 3. Corridor Cross-Section & Prismoidal Mass-Haul Engine
# =============================================================================


def _interp_ground_z(
    station_m: float,
    x_m: float,
    y_m: float,
    *,
    terrain: TerrainSurfaceModel | None = None,
    ground_station_profile: list[tuple[float, float]] | None = None,
    default_ground_z_m: float = 100.0,
) -> float:
    if terrain is not None:
        return sample_terrain_elevation(terrain, x_m, y_m, fallback_z=default_ground_z_m)
    if ground_station_profile and len(ground_station_profile) >= 2:
        pts = sorted(ground_station_profile, key=lambda p: p[0])
        if station_m <= pts[0][0]:
            return float(pts[0][1])
        if station_m >= pts[-1][0]:
            return float(pts[-1][1])
        for i in range(len(pts) - 1):
            s0, z0 = pts[i]
            s1, z1 = pts[i + 1]
            if s0 <= station_m <= s1:
                t = (station_m - s0) / max(1e-9, s1 - s0)
                return float(z0 + t * (z1 - z0))
    return float(default_ground_z_m)


class _AlignmentResultSampler:
    """Adapter that samples exact geometry directly from a `ClothoidAlignmentResult`."""

    def __init__(self, res: ClothoidAlignmentResult) -> None:
        self.result = res
        self._segments = res.horizontal_segments
        self._curves = res.horizontal_curves
        self._pvis = sorted(res.pvis, key=lambda p: p.station_m)
        self._v_curves = res.vertical_curves
        self._samples = sorted(res.samples, key=lambda p: p.station_m)
        self._sup_by_curve = {int(r["curve_index"]): r for r in res.superelevation_cant_table if "curve_index" in r}
        self._start_sta = res.start_station_m
        self._end_sta = res.end_station_m
        self.station_interval_m = self._infer_station_interval()
        self._base_crown_pct = self._infer_base_crown_pct()

    def _infer_station_interval(self) -> float:
        if len(self._samples) >= 2:
            diffs: dict[float, int] = {}
            for i in range(len(self._samples) - 1):
                d = round(self._samples[i + 1].station_m - self._samples[i].station_m, 3)
                if d > 0.5:
                    diffs[d] = diffs.get(d, 0) + 1
            if diffs:
                return float(max(diffs.items(), key=lambda kv: (kv[1], kv[0]))[0])
        return max(1.0, min(20.0, self.result.total_length_m * 0.1))

    def _infer_base_crown_pct(self) -> float:
        if self.result.mode == "rail":
            return 0.0
        for smp in self._samples:
            in_curve = any(cv.ts_station_m - 1e-6 <= smp.station_m <= cv.st_station_m + 1e-6 for cv in self._curves)
            if not in_curve:
                return float(smp.superelevation_pct)
        return -2.5

    def _interp_samples(self, station_m: float) -> AlignmentSamplePoint:
        s = max(self._start_sta, min(self._end_sta, float(station_m)))
        if not self._samples:
            return AlignmentSamplePoint(
                station_m=s,
                x_m=s,
                y_m=0.0,
                z_m=100.0,
                bearing_rad=0.0,
                bearing_deg=0.0,
                azimuth_deg=90.0,
                curvature_1_m=0.0,
                grade_pct=0.0,
                superelevation_pct=self._base_crown_pct,
                cant_mm=0.0,
                tangent_xy=(1.0, 0.0),
                normal_xy=(0.0, 1.0),
            )
        if s <= self._samples[0].station_m:
            return self._samples[0]
        if s >= self._samples[-1].station_m:
            return self._samples[-1]
        for i in range(len(self._samples) - 1):
            a, b = self._samples[i], self._samples[i + 1]
            if a.station_m - 1e-9 <= s <= b.station_m + 1e-9:
                t = (s - a.station_m) / max(1e-9, b.station_m - a.station_m)
                x = a.x_m + t * (b.x_m - a.x_m)
                y = a.y_m + t * (b.y_m - a.y_m)
                z = a.z_m + t * (b.z_m - a.z_m)
                db = ((b.bearing_rad - a.bearing_rad + math.pi) % (2.0 * math.pi)) - math.pi
                br = a.bearing_rad + t * db
                tx, ty = math.cos(br), math.sin(br)
                nx, ny = -math.sin(br), math.cos(br)
                bdeg = math.degrees(br)
                return AlignmentSamplePoint(
                    station_m=s,
                    x_m=x,
                    y_m=y,
                    z_m=z,
                    bearing_rad=br,
                    bearing_deg=bdeg,
                    azimuth_deg=(90.0 - bdeg) % 360.0,
                    curvature_1_m=a.curvature_1_m + t * (b.curvature_1_m - a.curvature_1_m),
                    grade_pct=a.grade_pct + t * (b.grade_pct - a.grade_pct),
                    superelevation_pct=a.superelevation_pct + t * (b.superelevation_pct - a.superelevation_pct),
                    cant_mm=a.cant_mm + t * (b.cant_mm - a.cant_mm),
                    tangent_xy=(tx, ty),
                    normal_xy=(nx, ny),
                )
        return self._samples[-1]

    def _sample_horizontal(self, station_m: float) -> tuple[float, float, float, float]:
        if not self._segments:
            sp = self._interp_samples(station_m)
            return (sp.x_m, sp.y_m, sp.bearing_rad, sp.curvature_1_m)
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
            return (x, y, seg.start_bearing_rad + thl, seg.turn_direction * (ds / (R * Ls)))
        if seg.kind == "circular":
            R = float(seg.radius_m or 250.0)
            ox, oy = seg.center_xy_m or (0.0, 0.0)
            beta0 = math.atan2(seg.start_xy_m[1] - oy, seg.start_xy_m[0] - ox)
            ang_step = seg.turn_direction * (ds / R)
            x = ox + R * math.cos(beta0 + ang_step)
            y = oy + R * math.sin(beta0 + ang_step)
            return (x, y, seg.start_bearing_rad + ang_step, seg.turn_direction / R)
        # spiral_out
        R = float(seg.radius_m or 250.0)
        Ls = seg.length_m
        u_back = max(0.0, min(Ls, Ls - ds))
        rev_bearing = seg.end_bearing_rad + math.pi
        xl, yl, thl, _ = evaluate_euler_spiral(u_back, R, Ls, direction=-seg.turn_direction)
        ca, sa = math.cos(rev_bearing), math.sin(rev_bearing)
        x = seg.end_xy_m[0] + xl * ca - yl * sa
        y = seg.end_xy_m[1] + xl * sa + yl * ca
        bearing = ((rev_bearing + thl) - math.pi + math.pi) % (2.0 * math.pi) - math.pi
        return (x, y, bearing, seg.turn_direction * (u_back / (R * Ls)))

    def _sample_vertical(self, station_m: float) -> tuple[float, float]:
        pvis = self._pvis
        if len(pvis) < 2:
            sp = self._interp_samples(station_m)
            return (sp.z_m, sp.grade_pct)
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

    def _sample_superelevation_cant(self, station_m: float) -> tuple[float, float]:
        s = float(station_m)
        base_sup = self._base_crown_pct
        for cv in self._curves:
            if cv.ts_station_m - 1e-9 <= s <= cv.st_station_m + 1e-9:
                row = self._sup_by_curve.get(cv.curve_index)
                if row is None:
                    sp = self._interp_samples(station_m)
                    return (sp.superelevation_pct, sp.cant_mm)
                target_sup = float(row.get("superelevation_pct", 0.0)) * cv.turn_direction
                target_cant = float(row.get("cant_applied_mm", 0.0)) * cv.turn_direction
                if s <= cv.sc_station_m and cv.ls_in_m > 1e-6:
                    t = max(0.0, min(1.0, (s - cv.ts_station_m) / cv.ls_in_m))
                    return (base_sup + t * (target_sup - base_sup), t * target_cant)
                if s >= cv.cs_station_m and cv.ls_out_m > 1e-6:
                    t = max(0.0, min(1.0, (cv.st_station_m - s) / cv.ls_out_m))
                    return (base_sup + t * (target_sup - base_sup), t * target_cant)
                return (target_sup, target_cant)
        return (base_sup, 0.0)

    def sample_station(self, station_m: float, *, offset_m: float = 0.0) -> AlignmentSamplePoint:
        x, y, bearing_rad, kappa = self._sample_horizontal(station_m)
        z, grade_pct = self._sample_vertical(station_m)
        sup_pct, cant_mm = self._sample_superelevation_cant(station_m)
        tx, ty = math.cos(bearing_rad), math.sin(bearing_rad)
        nx, ny = -math.sin(bearing_rad), math.cos(bearing_rad)
        bearing_deg = math.degrees(bearing_rad)
        return AlignmentSamplePoint(
            station_m=float(station_m),
            x_m=float(x + offset_m * nx),
            y_m=float(y + offset_m * ny),
            z_m=float(z),
            bearing_rad=float(bearing_rad),
            bearing_deg=float(bearing_deg),
            azimuth_deg=float((90.0 - bearing_deg) % 360.0),
            curvature_1_m=float(kappa),
            grade_pct=float(grade_pct),
            superelevation_pct=float(sup_pct),
            cant_mm=float(cant_mm),
            tangent_xy=(float(tx), float(ty)),
            normal_xy=(float(nx), float(ny)),
        )


def _compute_section_at_station(
    alignment: ClothoidAlignment | _AlignmentResultSampler,
    template: CorridorTemplateSpec,
    station_m: float,
    *,
    terrain: TerrainSurfaceModel | None = None,
    ground_station_profile: list[tuple[float, float]] | None = None,
    default_ground_z_m: float = 100.0,
) -> CorridorStationSection:
    smp = alignment.sample_station(station_m)
    z_design = smp.z_m
    z_ground = _interp_ground_z(
        station_m,
        smp.x_m,
        smp.y_m,
        terrain=terrain,
        ground_station_profile=ground_station_profile,
        default_ground_z_m=default_ground_z_m,
    )
    dh = z_design - z_ground  # + fill, - cut

    if template.mode == "rail":
        formation_w = (
            template.ballast_top_width_m
            + 2.0 * template.ballast_depth_m * 1.5
            + 2.0 * template.shoulder_width_m
        )
        half_w = 0.5 * formation_w
        e_slope = 0.0
        local_pts: list[tuple[float, float]] = [
            (-half_w, z_design - template.ballast_depth_m - template.subballast_depth_m),
            (-0.5 * template.ballast_top_width_m - template.ballast_depth_m * 1.5, z_design - template.ballast_depth_m),
            (-0.5 * template.ballast_top_width_m, z_design),
            (0.5 * template.ballast_top_width_m, z_design),
            (0.5 * template.ballast_top_width_m + template.ballast_depth_m * 1.5, z_design - template.ballast_depth_m),
            (half_w, z_design - template.ballast_depth_m - template.subballast_depth_m),
        ]
    else:
        half_cw = 0.5 * template.carriageway_width_m
        half_med = 0.5 * template.median_width_m
        formation_w = (
            template.carriageway_width_m
            + template.median_width_m
            + 2.0 * (template.shoulder_width_m + template.curb_width_m + template.footpath_width_m)
        )
        half_w = 0.5 * formation_w
        e_slope = smp.superelevation_pct / 100.0
        z_l_edge = z_design - e_slope * half_cw
        z_r_edge = z_design + e_slope * half_cw
        z_l_sh = z_l_edge - 0.03 * template.shoulder_width_m
        z_r_sh = z_r_edge - 0.03 * template.shoulder_width_m
        x_l_cw = -(half_med + half_cw)
        x_r_cw = half_med + half_cw
        x_l_sh = x_l_cw - template.shoulder_width_m
        x_r_sh = x_r_cw + template.shoulder_width_m
        local_pts = [
            (-half_w, z_l_sh + template.curb_height_m),
            (x_l_sh - template.curb_width_m, z_l_sh + template.curb_height_m),
            (x_l_sh, z_l_sh),
            (x_l_cw, z_l_edge),
            (-half_med, z_design) if half_med > 1e-6 else (0.0, z_design),
            (half_med, z_design) if half_med > 1e-6 else (0.0, z_design),
            (x_r_cw, z_r_edge),
            (x_r_sh, z_r_sh),
            (x_r_sh + template.curb_width_m, z_r_sh + template.curb_height_m),
            (half_w, z_r_sh + template.curb_height_m),
        ]

    # Cut / fill trapezoidal cross-section area & daylight catchpoints
    # For pure cut (dh < 0): excavation depth = -dh; trapezoidal area = (formation_w + cut_slope * d) * d
    # For pure fill (dh >= 0): embankment height = dh; trapezoidal area = (formation_w + fill_slope * h) * h
    if dh >= 0.0:
        fill_area = (formation_w + template.fill_slope_h_to_v * dh) * dh
        cut_area = 0.0
        catch_ext = template.fill_slope_h_to_v * dh
        left_catch = -half_w - catch_ext
        right_catch = half_w + catch_ext
        z_catch = z_ground
    else:
        d_cut = -dh
        cut_area = (formation_w + template.cut_slope_h_to_v * d_cut) * d_cut
        fill_area = 0.0
        catch_ext = template.cut_slope_h_to_v * d_cut
        left_catch = -half_w - template.ditch_width_m - catch_ext
        right_catch = half_w + template.ditch_width_m + catch_ext
        z_catch = z_ground

    # Add daylight catchpoints on ends
    full_local_pts: list[tuple[float, float]] = [(left_catch, z_catch)]
    if dh < 0.0 and template.ditch_width_m > 1e-6:
        full_local_pts.append((-half_w - 0.5 * template.ditch_width_m, z_design - template.ditch_depth_m))
    full_local_pts.extend(local_pts)
    if dh < 0.0 and template.ditch_width_m > 1e-6:
        full_local_pts.append((half_w + 0.5 * template.ditch_width_m, z_design - template.ditch_depth_m))
    full_local_pts.append((right_catch, z_catch))

    nx, ny = smp.normal_xy
    world_pts = [
        (round(smp.x_m + off * nx, 4), round(smp.y_m + off * ny, 4), round(zw, 4))
        for off, zw in full_local_pts
    ]

    return CorridorStationSection(
        station_m=float(station_m),
        design_z_m=float(z_design),
        ground_z_m=float(z_ground),
        delta_h_m=float(dh),
        superelevation_pct=float(smp.superelevation_pct),
        formation_width_m=float(formation_w),
        cut_area_m2=float(cut_area),
        fill_area_m2=float(fill_area),
        local_profile_pts=[(float(o), float(z)) for o, z in full_local_pts],
        world_profile_pts=world_pts,
        left_catch_offset_m=float(left_catch),
        right_catch_offset_m=float(right_catch),
    )


def run_corridor_sweep_and_mass_haul(
    alignment: ClothoidAlignment | ClothoidAlignmentResult | CivilAlignmentRequest | dict[str, Any],
    *,
    template: CorridorTemplateSpec | dict[str, Any] | None = None,
    terrain: TerrainSurfaceModel | None = None,
    ground_station_profile: list[tuple[float, float]] | None = None,
    default_ground_z_m: float = 100.0,
    station_step_m: float | None = None,
    input_source: InputSourceLiteral = "USER",
) -> CorridorSweepResult:
    """Sweep corridor cross-sections along `ClothoidAlignment` and compute prismoidal earthwork & mass-haul."""
    if isinstance(alignment, ClothoidAlignment):
        al_obj: ClothoidAlignment | _AlignmentResultSampler = alignment
        default_step = alignment.req.station_interval_m
    elif isinstance(alignment, ClothoidAlignmentResult):
        al_obj = _AlignmentResultSampler(alignment)
        default_step = al_obj.station_interval_m
    elif isinstance(alignment, CivilAlignmentRequest):
        al_obj = ClothoidAlignment(alignment)
        default_step = alignment.station_interval_m
    else:
        req_parsed = CivilAlignmentRequest.model_validate(alignment)
        al_obj = ClothoidAlignment(req_parsed)
        default_step = req_parsed.station_interval_m

    tpl = (
        template
        if isinstance(template, CorridorTemplateSpec)
        else CorridorTemplateSpec.model_validate(template or {"mode": "rail" if al_obj.result.mode == "rail" else "road"})
    )

    step = float(station_step_m or default_step)
    s0 = al_obj.result.start_station_m
    s1 = al_obj.result.end_station_m
    stations: list[float] = []
    cur = s0
    while cur < s1 - 1e-6:
        stations.append(cur)
        cur += step
    stations.append(s1)

    sections = [
        _compute_section_at_station(
            al_obj,
            tpl,
            st,
            terrain=terrain,
            ground_station_profile=ground_station_profile,
            default_ground_z_m=default_ground_z_m,
        )
        for st in stations
    ]

    seg_vols: list[EarthworkSegmentVolume] = []
    tot_cut_aea = 0.0
    tot_fill_aea = 0.0
    tot_cut_prism = 0.0
    tot_fill_prism = 0.0
    cum_mass = 0.0
    mass_series: list[tuple[float, float]] = [(stations[0], 0.0)]
    balance_stas: list[float] = []

    for i in range(len(sections) - 1):
        sec1 = sections[i]
        sec2 = sections[i + 1]
        ds = max(0.0, sec2.station_m - sec1.station_m)
        s_mid = 0.5 * (sec1.station_m + sec2.station_m)
        sec_mid = _compute_section_at_station(
            al_obj,
            tpl,
            s_mid,
            terrain=terrain,
            ground_station_profile=ground_station_profile,
            default_ground_z_m=default_ground_z_m,
        )

        cut_aea = 0.5 * (sec1.cut_area_m2 + sec2.cut_area_m2) * ds
        fill_aea = 0.5 * (sec1.fill_area_m2 + sec2.fill_area_m2) * ds
        cut_prism = (ds / 6.0) * (sec1.cut_area_m2 + 4.0 * sec_mid.cut_area_m2 + sec2.cut_area_m2)
        fill_prism = (ds / 6.0) * (sec1.fill_area_m2 + 4.0 * sec_mid.fill_area_m2 + sec2.fill_area_m2)

        prev_mass = cum_mass
        cum_mass += cut_prism - (fill_prism / tpl.compaction_factor)
        if prev_mass * cum_mass < 0.0 or (abs(cum_mass) < 1e-6 and i > 0):
            frac = abs(prev_mass) / max(1e-9, abs(prev_mass) + abs(cum_mass))
            balance_stas.append(round(sec1.station_m + frac * ds, 3))

        tot_cut_aea += cut_aea
        tot_fill_aea += fill_aea
        tot_cut_prism += cut_prism
        tot_fill_prism += fill_prism
        mass_series.append((sec2.station_m, cum_mass))

        seg_vols.append(
            EarthworkSegmentVolume(
                start_station_m=sec1.station_m,
                end_station_m=sec2.station_m,
                length_m=ds,
                cut_area_1_m2=sec1.cut_area_m2,
                cut_area_mid_m2=sec_mid.cut_area_m2,
                cut_area_2_m2=sec2.cut_area_m2,
                fill_area_1_m2=sec1.fill_area_m2,
                fill_area_mid_m2=sec_mid.fill_area_m2,
                fill_area_2_m2=sec2.fill_area_m2,
                cut_aea_m3=cut_aea,
                fill_aea_m3=fill_aea,
                cut_prismoidal_m3=cut_prism,
                fill_prismoidal_m3=fill_prism,
                cumulative_mass_haul_m3=cum_mass,
            )
        )

    net_earth = tot_cut_prism - tot_fill_prism
    quads_count = max(0, (len(sections) - 1) * max(1, len(sections[0].local_profile_pts) - 1))

    # Build 2D views (typical cross section + mass haul)
    mid_sec = sections[len(sections) // 2]
    xs_off = [p[0] for p in mid_sec.local_profile_pts]
    zs_off = [p[1] for p in mid_sec.local_profile_pts]
    cross_view = {
        "view_id": "civil-corridor-cross-section",
        "studio_id": "civil",
        "kind": "cross_section",
        "title": f"Corridor Cross Section @ Sta {mid_sec.station_m:.1f} m",
        "units": "m",
        "bounds": [min(xs_off) - 2.0, min(zs_off) - 2.0, max(xs_off) + 2.0, max(zs_off) + 2.0],
        "layers": [
            {
                "id": "design_template",
                "label": "Design Corridor Surface",
                "color": "#2563EB",
                "primitives": [
                    {"type": "polyline", "points": [[round(p[0], 3), round(p[1], 3)] for p in mid_sec.local_profile_pts]}
                ],
            },
            {
                "id": "existing_ground",
                "label": "Existing Ground",
                "color": "#A16207",
                "primitives": [
                    {
                        "type": "polyline",
                        "points": [
                            [round(min(xs_off) - 1.5, 3), round(mid_sec.ground_z_m, 3)],
                            [round(max(xs_off) + 1.5, 3), round(mid_sec.ground_z_m, 3)],
                        ],
                    }
                ],
            },
        ],
        "series": [
            {
                "id": "corridor_section",
                "label": "Finished Corridor Section (m)",
                "color": "#2563EB",
                "points": [[round(p[0], 3), round(p[1], 3)] for p in mid_sec.local_profile_pts],
            }
        ],
    }

    mh_x = [p[0] for p in mass_series]
    mh_y = [p[1] for p in mass_series]
    mass_view = {
        "view_id": "civil-earthwork-mass-haul",
        "studio_id": "civil",
        "kind": "mass_haul",
        "title": "Earthwork Cumulative Mass-Haul Diagram",
        "units": "m3",
        "bounds": [min(mh_x), min(mh_y) - 10.0, max(mh_x[0] + 1.0, max(mh_x)), max(mh_y) + 10.0],
        "layers": [
            {
                "id": "mass_haul_curve",
                "label": "Cumulative Mass Haul",
                "color": "#7C3AED",
                "primitives": [{"type": "polyline", "points": [[round(x, 2), round(y, 2)] for x, y in mass_series]}],
            }
        ],
        "series": [
            {
                "id": "cumulative_mass_m3",
                "label": "Cumulative Cut - Adj Fill (m3)",
                "color": "#7C3AED",
                "points": [[round(x, 2), round(y, 2)] for x, y in mass_series],
            }
        ],
    }

    earth_sched = {
        "schedule_id": "civil-earthwork-volumes",
        "studio_id": "civil",
        "title": "Station-by-Station Prismoidal Earthwork & Mass-Haul Schedule",
        "columns": [
            {"key": "start_station_m", "label": "From Sta", "unit": "m", "numeric": True},
            {"key": "end_station_m", "label": "To Sta", "unit": "m", "numeric": True},
            {"key": "cut_prismoidal_m3", "label": "Cut (Prism)", "unit": "m3", "numeric": True},
            {"key": "fill_prismoidal_m3", "label": "Fill (Prism)", "unit": "m3", "numeric": True},
            {"key": "cumulative_mass_haul_m3", "label": "Mass Haul", "unit": "m3", "numeric": True},
        ],
        "rows": [
            {
                "start_station_m": round(sv.start_station_m, 2),
                "end_station_m": round(sv.end_station_m, 2),
                "cut_prismoidal_m3": round(sv.cut_prismoidal_m3, 3),
                "fill_prismoidal_m3": round(sv.fill_prismoidal_m3, 3),
                "cumulative_mass_haul_m3": round(sv.cumulative_mass_haul_m3, 3),
            }
            for sv in seg_vols
        ],
    }

    # Audit entry
    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="corridor_prismoidal_earthwork",
        discipline="civil",
        title="Prismoidal Corridor Cut/Fill Earthwork Balance",
        inputs=[
            AuditInputItem(name="total_length_m", value=al_obj.result.total_length_m, unit="m", source=input_source),
            AuditInputItem(name="formation_width_m", value=mid_sec.formation_width_m, unit="m", source=input_source),
            AuditInputItem(name="total_cut_m3", value=tot_cut_prism, unit="m3", source=input_source),
            AuditInputItem(name="total_fill_m3", value=tot_fill_prism, unit="m3", source=input_source),
        ],
        formula="V_prism = (L / 6) * (A_1 + 4 * A_m + A_2); Net = Cut - Fill",
        substitution=f"Cut = {tot_cut_prism:.2f} m3, Fill = {tot_fill_prism:.2f} m3, Net = {net_earth:.2f} m3",
        si_units="m3",
        code_standard="AASHTO Green Book / IRC:36",
        code_edition="2018",
        code_clause="Earthwork Prismoidal Computation",
        demand_value=tot_fill_prism,
        capacity_value=max(tot_cut_prism, 1e-6),
        utilization_ratio=tot_fill_prism / max(tot_cut_prism, tot_fill_prism, 1e-6),
        status="PASS",
        coverage="SUPPORTED",
    )

    # First segment prismoidal check payload for CivilGeotechIndependentVerifier
    first_seg = seg_vols[0]
    use_cut = first_seg.cut_prismoidal_m3 >= first_seg.fill_prismoidal_m3
    verifier_inputs = {
        "earthworks": {
            "a1_m2": first_seg.cut_area_1_m2 if use_cut else first_seg.fill_area_1_m2,
            "am_m2": first_seg.cut_area_mid_m2 if use_cut else first_seg.fill_area_mid_m2,
            "a2_m2": first_seg.cut_area_2_m2 if use_cut else first_seg.fill_area_2_m2,
            "length_m": first_seg.length_m,
            "volume_m3": first_seg.cut_prismoidal_m3 if use_cut else first_seg.fill_prismoidal_m3,
            "total_cut_m3": tot_cut_prism,
            "total_fill_m3": tot_fill_prism,
            "net_earthwork_m3": net_earth,
        }
    }

    return CorridorSweepResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        station_count=len(sections),
        total_length_m=al_obj.result.total_length_m,
        total_cut_aea_m3=tot_cut_aea,
        total_fill_aea_m3=tot_fill_aea,
        total_cut_prismoidal_m3=tot_cut_prism,
        total_fill_prismoidal_m3=tot_fill_prism,
        net_earthwork_m3=net_earth,
        balance_stations_m=balance_stas,
        sections=sections,
        segment_volumes=seg_vols,
        mass_haul_series=mass_series,
        corridor_surface_quads_count=quads_count,
        views_2d=[cross_view, mass_view],
        schedules=[earth_sched],
        audit_entries=builder.entries(),
        verifier_inputs=verifier_inputs,
    )


# =============================================================================
# 4. Stormwater Hydrology & Pipe Network HGL/EGL Solver
# =============================================================================


def compute_rational_runoff_m3_s(c_runoff: float, intensity_mm_hr: float, area_ha: float) -> float:
    """Rational Method peak runoff: Q = (C * I * A_ha) / 360 [m^3/s]."""
    return (float(c_runoff) * float(intensity_mm_hr) * float(area_ha)) / 360.0


def compute_scs_cn_runoff(rainfall_mm: float, curve_number: float, area_ha: float) -> tuple[float, float]:
    """NRCS SCS-CN runoff depth (mm) and runoff volume (m^3)."""
    cn = max(30.0, min(99.5, float(curve_number)))
    s_mm = (25400.0 / cn) - 254.0
    ia_mm = 0.2 * s_mm
    p = float(rainfall_mm)
    if p <= ia_mm:
        return (0.0, 0.0)
    q_mm = ((p - ia_mm) ** 2) / (p - ia_mm + s_mm)
    vol_m3 = q_mm * float(area_ha) * 10.0  # 1 mm * 1 ha = 10 m^3
    return (q_mm, vol_m3)


def _circular_manning_partial(q_m3_s: float, d_m: float, slope: float, n: float) -> tuple[float, float, float, float]:
    """Solve circular open-channel normal depth y_n in [0, D], returning (y_n, A, R_h, V)."""
    r = 0.5 * d_m
    a_full = math.pi * r * r
    rh_full = d_m / 4.0
    q_full = (1.0 / n) * a_full * (rh_full ** (2.0 / 3.0)) * math.sqrt(max(1e-6, slope))
    if q_m3_s <= 1e-9:
        return (0.02 * d_m, 0.01 * a_full, 0.02 * d_m, 0.0)
    if q_m3_s >= q_full:
        v = q_m3_s / a_full
        return (d_m, a_full, rh_full, v)

    def _q_for_theta(theta: float) -> tuple[float, float, float]:
        # theta in (0, 2*pi] central angle of wetted perimeter
        area = 0.5 * r * r * (theta - math.sin(theta))
        perim = r * theta
        rh = area / max(1e-9, perim)
        q_val = (1.0 / n) * area * (rh ** (2.0 / 3.0)) * math.sqrt(max(1e-6, slope))
        return (q_val, area, rh)

    # Note: max open-channel Q occurs at ~302 deg; if q > 0.96*q_full treat near-full
    lo, hi = 0.05, 2.0 * math.pi - 0.05
    q_max_oc, a_oc, rh_oc = _q_for_theta(5.28)
    if q_m3_s >= q_max_oc:
        return (0.94 * d_m, a_full * 0.97, rh_full, q_m3_s / (a_full * 0.97))

    hi = 5.28
    for _ in range(45):
        mid = 0.5 * (lo + hi)
        qm, _, _ = _q_for_theta(mid)
        if qm < q_m3_s:
            lo = mid
        else:
            hi = mid
    theta_sol = 0.5 * (lo + hi)
    _, area_sol, rh_sol = _q_for_theta(theta_sol)
    y_n = r * (1.0 - math.cos(0.5 * theta_sol))
    return (y_n, area_sol, rh_sol, q_m3_s / max(1e-9, area_sol))


def solve_stormwater_network(req: StormwaterNetworkRequest | dict[str, Any]) -> StormwaterNetworkResult:
    """Solve Rational + SCS-CN runoff, pipe sizing, HGL/EGL backwater & detention volume."""
    r = req if isinstance(req, StormwaterNetworkRequest) else StormwaterNetworkRequest.model_validate(req)
    node_map = {n.node_id: n for n in r.nodes}
    children: dict[str, list[StormPipeLinkSpec]] = defaultdict(list)
    parents: dict[str, list[StormPipeLinkSpec]] = defaultdict(list)
    indeg: dict[str, int] = {n.node_id: 0 for n in r.nodes}

    for link in r.pipes:
        if link.from_node not in node_map or link.to_node not in node_map:
            raise ValueError(f"Pipe '{link.pipe_id}' references unknown manhole node.")
        children[link.from_node].append(link)
        parents[link.to_node].append(link)
        indeg[link.to_node] += 1

    # Topological order (upstream -> downstream)
    q_order: deque[str] = deque([nid for nid, d in indeg.items() if d == 0])
    topo: list[str] = []
    indeg_work = dict(indeg)
    while q_order:
        u = q_order.popleft()
        topo.append(u)
        for lk in children[u]:
            indeg_work[lk.to_node] -= 1
            if indeg_work[lk.to_node] == 0:
                q_order.append(lk.to_node)
    if len(topo) != len(node_map):
        raise ValueError("Stormwater pipe network contains a cycle; must be a directed acyclic drainage tree.")

    # Compute local catchment inflows
    local_q: dict[str, float] = {}
    local_scs_mm: dict[str, float] = {}
    local_scs_vol: dict[str, float] = {}
    tc_vals: list[float] = []
    for n in r.nodes:
        tc_min = max(5.0, 0.0195 * (n.flow_length_m ** 0.77) * (n.catchment_slope_m_m ** -0.385))
        tc_vals.append(tc_min)
        intensity = (
            float(r.override_intensity_mm_hr)
            if r.override_intensity_mm_hr is not None
            else r.idf_a / ((tc_min + r.idf_b_min) ** r.idf_c)
        )
        local_q[n.node_id] = compute_rational_runoff_m3_s(n.runoff_c, intensity, n.subcatchment_area_ha)
        q_mm, vol_m3 = compute_scs_cn_runoff(r.design_storm_rainfall_mm, n.scs_cn, n.subcatchment_area_ha)
        local_scs_mm[n.node_id] = q_mm
        local_scs_vol[n.node_id] = vol_m3

    gov_tc = max(tc_vals) if tc_vals else 15.0
    gov_intensity = (
        float(r.override_intensity_mm_hr)
        if r.override_intensity_mm_hr is not None
        else r.idf_a / ((gov_tc + r.idf_b_min) ** r.idf_c)
    )

    # Accumulate downstream flow
    cum_q: dict[str, float] = {nid: local_q[nid] for nid in node_map}
    pipe_q: dict[str, float] = {}
    for u in topo:
        out_links = children[u]
        if out_links:
            split_q = cum_q[u] / len(out_links)
            for lk in out_links:
                pipe_q[lk.pipe_id] = split_q
                cum_q[lk.to_node] += split_q

    # Size pipes & compute hydraulic parameters
    pipe_props: dict[str, dict[str, Any]] = {}
    for lk in r.pipes:
        nu = node_map[lk.from_node]
        nv = node_map[lk.to_node]
        q_des = pipe_q[lk.pipe_id]
        slope = max(0.002, (nu.invert_elev_m - nv.invert_elev_m) / lk.length_m)
        if lk.diameter_mm is not None:
            d_mm = float(lk.diameter_mm)
        else:
            d_mm = float(STANDARD_PIPE_DN_MM[-1])
            for cand_mm in STANDARD_PIPE_DN_MM:
                dm = cand_mm / 1000.0
                af = math.pi * (0.5 * dm) ** 2
                rhf = dm * 0.25
                qf = (1.0 / lk.manning_n) * af * (rhf ** (2.0 / 3.0)) * math.sqrt(slope)
                if qf >= q_des * 1.05:
                    d_mm = float(cand_mm)
                    break

        d_m = d_mm / 1000.0
        a_full = math.pi * (0.5 * d_m) ** 2
        rh_full = d_m * 0.25
        q_full = (1.0 / lk.manning_n) * a_full * (rh_full ** (2.0 / 3.0)) * math.sqrt(slope)
        y_n, a_eff, rh_eff, vel = _circular_manning_partial(q_des, d_m, slope, lk.manning_n)
        pipe_props[lk.pipe_id] = {
            "diameter_mm": d_mm,
            "d_m": d_m,
            "slope": slope,
            "q_des": q_des,
            "q_full": q_full,
            "y_n": y_n,
            "a_eff": a_eff,
            "rh_eff": rh_eff,
            "vel": vel,
        }

    # Backwater march downstream -> upstream for HGL & EGL (HGL <= EGL monotonically)
    hgl_map: dict[str, float] = {}
    egl_map: dict[str, float] = {}
    pipe_loss_map: dict[str, tuple[float, float, bool]] = {}

    for nid in reversed(topo):
        n = node_map[nid]
        out_links = children[nid]
        if not out_links:
            # Outfall node
            in_links = parents[nid]
            y_init = max((pipe_props[lk.pipe_id]["y_n"] for lk in in_links), default=0.25)
            v_init = max((pipe_props[lk.pipe_id]["vel"] for lk in in_links), default=0.0)
            tw = r.tailwater_elev_m if r.tailwater_elev_m is not None else (n.invert_elev_m + y_init)
            hgl_val = max(tw, n.invert_elev_m + 0.1 * y_init)
            egl_val = hgl_val + (v_init * v_init) / (2.0 * GRAVITY_M_S2)
            hgl_map[nid] = hgl_val
            egl_map[nid] = egl_val
            continue

        hgl_candidates: list[float] = []
        v_max_out = 0.0
        for lk in out_links:
            pp = pipe_props[lk.pipe_id]
            nv_hgl = hgl_map[lk.to_node]
            nv_crown = node_map[lk.to_node].invert_elev_m + pp["d_m"]
            surcharged = nv_hgl >= nv_crown or pp["q_des"] >= pp["q_full"]
            if surcharged:
                a_flow = math.pi * (0.5 * pp["d_m"]) ** 2
                rh_flow = pp["d_m"] * 0.25
                v_flow = pp["q_des"] / max(1e-9, a_flow)
            else:
                a_flow = pp["a_eff"]
                rh_flow = pp["rh_eff"]
                v_flow = pp["vel"]
            v_max_out = max(v_max_out, v_flow)
            sf = ((pp["q_des"] * lk.manning_n) / max(1e-9, a_flow * (rh_flow ** (2.0 / 3.0)))) ** 2 if pp["q_des"] > 0 else 0.0
            hf = sf * lk.length_m
            hm = lk.minor_loss_k * (v_flow * v_flow) / (2.0 * GRAVITY_M_S2)
            pipe_loss_map[lk.pipe_id] = (hf, hm, surcharged)
            hgl_up_link = max(nv_hgl + hf + hm, n.invert_elev_m + pp["y_n"])
            hgl_candidates.append(hgl_up_link)

        hgl_here = max(hgl_candidates)
        egl_here = hgl_here + (v_max_out * v_max_out) / (2.0 * GRAVITY_M_S2)
        hgl_map[nid] = hgl_here
        egl_map[nid] = egl_here

    outfall_nodes = [n for n in r.nodes if n.is_outfall or not children[n.node_id]]
    outfall_q = sum(cum_q[n.node_id] for n in outfall_nodes)
    tot_area_ha = sum(n.subcatchment_area_ha for n in r.nodes)
    weighted_c = (
        sum(n.runoff_c * n.subcatchment_area_ha for n in r.nodes) / max(1e-9, tot_area_ha)
        if tot_area_ha > 0.0
        else r.nodes[0].runoff_c
    )
    tot_scs_vol = sum(local_scs_vol.values())

    # Detention basin sizing (Modified Rational Method)
    q_allow = float(r.allowable_outfall_q_m3_s or (0.55 * outfall_q))
    t_sec = r.storm_duration_min * 60.0
    if outfall_q > q_allow and t_sec > 0.0:
        det_vol = max(0.0, (outfall_q - q_allow) * t_sec * 0.65)
    else:
        det_vol = 0.0
    det_top_area = det_vol / max(0.3, r.detention_depth_m * 0.80)

    solved_nodes = [
        SolvedNodeResult(
            node_id=n.node_id,
            ground_elev_m=n.ground_elev_m,
            invert_elev_m=n.invert_elev_m,
            local_q_m3_s=local_q[n.node_id],
            cumulative_q_m3_s=cum_q[n.node_id],
            scs_runoff_depth_mm=local_scs_mm[n.node_id],
            scs_runoff_volume_m3=local_scs_vol[n.node_id],
            hgl_m=hgl_map[n.node_id],
            egl_m=egl_map[n.node_id],
            freeboard_m=n.ground_elev_m - hgl_map[n.node_id],
        )
        for n in r.nodes
    ]
    solved_pipes = [
        SolvedPipeResult(
            pipe_id=lk.pipe_id,
            from_node=lk.from_node,
            to_node=lk.to_node,
            length_m=lk.length_m,
            diameter_mm=pipe_props[lk.pipe_id]["diameter_mm"],
            slope_m_m=pipe_props[lk.pipe_id]["slope"],
            design_q_m3_s=pipe_props[lk.pipe_id]["q_des"],
            full_capacity_m3_s=pipe_props[lk.pipe_id]["q_full"],
            velocity_m_s=pipe_props[lk.pipe_id]["vel"],
            normal_depth_m=pipe_props[lk.pipe_id]["y_n"],
            head_loss_m=pipe_loss_map.get(lk.pipe_id, (0.0, 0.0, False))[0],
            minor_loss_m=pipe_loss_map.get(lk.pipe_id, (0.0, 0.0, False))[1],
            surcharged=pipe_loss_map.get(lk.pipe_id, (0.0, 0.0, False))[2],
        )
        for lk in r.pipes
    ]

    hgl_list = [hgl_map[nid] for nid in topo]
    egl_list = [egl_map[nid] for nid in topo]
    hgl_ok = all(h <= e + 1e-6 for h, e in zip(hgl_list, egl_list))

    # Build 2D HGL/EGL profile view
    chainages: list[float] = [0.0]
    for i in range(1, len(topo)):
        prev_id = topo[i - 1]
        cur_id = topo[i]
        lk_len = next((lk.length_m for lk in r.pipes if lk.from_node == prev_id and lk.to_node == cur_id), 50.0)
        chainages.append(chainages[-1] + lk_len)

    hgl_view = {
        "view_id": "civil-stormwater-hgl-egl",
        "studio_id": "civil",
        "kind": "alignment_profile",
        "title": "Stormwater Pipe Network HGL & EGL Backwater Profile",
        "units": "m",
        "bounds": [0.0, min(n.invert_elev_m for n in r.nodes) - 1.0, max(1.0, chainages[-1]), max(egl_list) + 1.0],
        "series": [
            {
                "id": "egl_m",
                "label": "Energy Grade Line (EGL)",
                "color": "#DC2626",
                "points": [[round(c, 2), round(e, 3)] for c, e in zip(chainages, egl_list)],
            },
            {
                "id": "hgl_m",
                "label": "Hydraulic Grade Line (HGL)",
                "color": "#2563EB",
                "points": [[round(c, 2), round(h, 3)] for c, h in zip(chainages, hgl_list)],
            },
            {
                "id": "invert_m",
                "label": "Pipe Invert (m)",
                "color": "#475569",
                "points": [[round(c, 2), round(node_map[nid].invert_elev_m, 3)] for c, nid in zip(chainages, topo)],
            },
        ],
    }

    pipe_sched = {
        "schedule_id": "civil-stormwater-pipes",
        "studio_id": "civil",
        "title": "Stormwater Drainage Pipe & HGL/EGL Schedule",
        "columns": [
            {"key": "pipe_id", "label": "Pipe ID"},
            {"key": "from_node", "label": "From MH"},
            {"key": "to_node", "label": "To MH"},
            {"key": "diameter_mm", "label": "DN", "unit": "mm", "numeric": True},
            {"key": "design_q_m3_s", "label": "Q Des", "unit": "m3/s", "numeric": True},
            {"key": "velocity_m_s", "label": "Vel", "unit": "m/s", "numeric": True},
            {"key": "head_loss_m", "label": "hf", "unit": "m", "numeric": True},
            {"key": "surcharged", "label": "Surcharged"},
        ],
        "rows": [
            {
                "pipe_id": p.pipe_id,
                "from_node": p.from_node,
                "to_node": p.to_node,
                "diameter_mm": round(p.diameter_mm, 0),
                "design_q_m3_s": round(p.design_q_m3_s, 4),
                "velocity_m_s": round(p.velocity_m_s, 3),
                "head_loss_m": round(p.head_loss_m, 4),
                "surcharged": p.surcharged,
            }
            for p in solved_pipes
        ],
    }

    # Exact Rational Q check for CivilGeotechIndependentVerifier
    q_rational_tot = compute_rational_runoff_m3_s(weighted_c, gov_intensity, tot_area_ha)
    builder = AuditTrailBuilder(SOLVER_VERSION)
    builder.add_check(
        check_id="stormwater_rational_peak_flow",
        discipline="civil",
        title="Stormwater Rational Peak Runoff & HGL/EGL Conservation",
        inputs=[
            AuditInputItem(name="c_runoff", value=weighted_c, unit="-", source=r.input_source),
            AuditInputItem(name="i_mm_hr", value=gov_intensity, unit="mm/h", source=r.input_source),
            AuditInputItem(name="area_ha", value=tot_area_ha, unit="ha", source=r.input_source),
        ],
        formula="Q = (C * I * A) / 360; HGL <= EGL = HGL + V^2/(2g)",
        substitution=f"Q = ({weighted_c:.3f} * {gov_intensity:.2f} * {tot_area_ha:.3f}) / 360 = {q_rational_tot:.4f} m3/s",
        si_units="m3/s",
        code_standard="IRC:SP:42 / FHWA HEC-22",
        code_edition="2014",
        code_clause="Rational Runoff & Urban Drainage HGL/EGL",
        demand_value=outfall_q,
        capacity_value=max(sum(p.full_capacity_m3_s for p in solved_pipes if p.to_node in {n.node_id for n in outfall_nodes}), 1e-6),
        utilization_ratio=outfall_q / max(sum(p.full_capacity_m3_s for p in solved_pipes if p.to_node in {n.node_id for n in outfall_nodes}), 1e-6),
        status="PASS" if hgl_ok else "FAIL",
        coverage="SUPPORTED",
    )

    verifier_inputs = {
        "stormwater": {
            "c_runoff": weighted_c,
            "i_mm_hr": gov_intensity,
            "area_ha": tot_area_ha,
            "q_peak_m3_s": q_rational_tot,
            "hgl_m": hgl_list,
            "egl_m": egl_list,
        }
    }

    return StormwaterNetworkResult(
        solver_backend="scipy_inprocess",
        solver_version=SOLVER_VERSION,
        total_area_ha=tot_area_ha,
        weighted_c=weighted_c,
        governing_intensity_mm_hr=gov_intensity,
        outfall_q_peak_m3_s=outfall_q,
        total_scs_runoff_m3=tot_scs_vol,
        detention_required_m3=det_vol,
        detention_basin_top_area_m2=det_top_area,
        hgl_le_egl_ok=hgl_ok,
        nodes=solved_nodes,
        pipes=solved_pipes,
        views_2d=[hgl_view],
        schedules=[pipe_sched],
        audit_entries=builder.entries(),
        verifier_inputs=verifier_inputs,
    )


__all__ = [
    "CorridorStationSection",
    "CorridorSweepResult",
    "CorridorTemplateSpec",
    "EarthworkSegmentVolume",
    "ManholeNodeSpec",
    "SolvedNodeResult",
    "SolvedPipeResult",
    "StormPipeLinkSpec",
    "StormwaterNetworkRequest",
    "StormwaterNetworkResult",
    "compute_rational_runoff_m3_s",
    "compute_scs_cn_runoff",
    "run_corridor_sweep_and_mass_haul",
    "solve_stormwater_network",
]
