"""Parametric 3D Alignment & Transport Engineering Calculations (Plan 07 §7.1-7.5).

Reuses `alignment_geometry.py` horizontal smoothing/station sampling and
implements parabolic vertical curves, highway superelevation/SSD, railway
equilibrium cant, trapezoidal earthwork prismoid volumes, and tunnel lining checks.
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.engineering_constants import (
    highway_superelevation_sum,
    rail_equilibrium_cant_mm,
)
from app.services.design.alignment_geometry import (
    polyline_length_xy,
    sample_station,
    smooth_centerline_xy,
)


class ParametricAlignmentSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    waypoints_xy: list[tuple[float, float]] = Field(
        default_factory=lambda: [(0.0, 0.0), (80.0, 0.0), (140.0, 35.0)],
        min_length=2,
    )
    curve_radius_m: float = Field(default=180.0, ge=10.0)
    grade_pct: float = Field(default=1.5, ge=-15.0, le=15.0)
    exit_grade_pct: float | None = Field(default=None, ge=-15.0, le=15.0)
    superelevation_pct: float = Field(default=4.0, ge=0.0, le=12.0)
    design_speed_kmh: float = Field(default=80.0, gt=0.0)
    station_interval_m: float = Field(default=20.0, gt=0.5)
    start_elevation_m: float = 0.0
    ground_elevation_m: float = 0.0
    ground_station_offsets_m: list[tuple[float, float]] | None = None


class ResolvedAlignment:
    """Resolved smooth horizontal + parabolic vertical 3D alignment."""

    def __init__(self, spec: ParametricAlignmentSpec) -> None:
        self.spec = spec
        self.centerline_xy: list[tuple[float, float]] = smooth_centerline_xy(
            list(spec.waypoints_xy),
            max_step_m=max(4.0, min(12.0, spec.station_interval_m * 0.5)),
            fillet_radius_m=spec.curve_radius_m,
        )
        self.total_length_m: float = max(1.0, polyline_length_xy(self.centerline_xy))

    def elevation_and_grade(self, station_m: float) -> tuple[float, float]:
        """Return (elevation_m, instantaneous_grade_pct) using equal-tangent parabolic PVI curve."""
        s = max(0.0, min(self.total_length_m, float(station_m)))
        g1 = float(self.spec.grade_pct) / 100.0
        g2 = (
            float(self.spec.exit_grade_pct) / 100.0
            if self.spec.exit_grade_pct is not None
            else g1
        )
        L = self.total_length_m
        # Parabolic transition from g1 at s=0 to g2 at s=L:
        # z(s) = z0 + g1*s + ((g2 - g1) / (2*L)) * s^2
        z = self.spec.start_elevation_m + g1 * s + ((g2 - g1) / (2.0 * L)) * (s * s)
        inst_grade = (g1 + ((g2 - g1) / L) * s) * 100.0
        return z, inst_grade

    def ground_z(self, station_m: float) -> float:
        offs = self.spec.ground_station_offsets_m
        if offs and len(offs) >= 2:
            s = max(0.0, min(self.total_length_m, station_m))
            sorted_o = sorted(offs, key=lambda p: p[0])
            if s <= sorted_o[0][0]:
                return sorted_o[0][1]
            if s >= sorted_o[-1][0]:
                return sorted_o[-1][1]
            for i in range(len(sorted_o) - 1):
                s0, z0 = sorted_o[i]
                s1, z1 = sorted_o[i + 1]
                if s0 <= s <= s1:
                    t = (s - s0) / max(1e-6, s1 - s0)
                    return z0 + t * (z1 - z0)
        return float(self.spec.ground_elevation_m)

    def sample_frame(self, station_m: float) -> dict[str, Any]:
        s = max(0.0, min(self.total_length_m, float(station_m)))
        x, y, bearing_deg = sample_station(self.centerline_xy, s)
        z, inst_grade = self.elevation_and_grade(s)
        rad = math.radians(bearing_deg)
        tx, ty = math.cos(rad), math.sin(rad)
        nx, ny = -math.sin(rad), math.cos(rad)  # left lateral unit normal
        return {
            "station_m": round(s, 3),
            "x_m": round(x, 4),
            "y_m": round(y, 4),
            "z_m": round(z, 4),
            "ground_z_m": round(self.ground_z(s), 4),
            "bearing_deg": round(bearing_deg, 3),
            "grade_pct": round(inst_grade, 3),
            "superelevation_pct": round(self.spec.superelevation_pct, 3),
            "tangent": (round(tx, 6), round(ty, 6)),
            "normal": (round(nx, 6), round(ny, 6)),
        }

    def longitudinal_profile(self, step_m: float | None = None) -> list[dict[str, Any]]:
        step = max(1.0, float(step_m or self.spec.station_interval_m))
        stations: list[float] = []
        s = 0.0
        while s < self.total_length_m - 1e-4:
            stations.append(s)
            s += step
        stations.append(self.total_length_m)
        return [self.sample_frame(st) for st in stations]


# =============================================================================
# CLOSED-FORM ENGINEERING CALCULATIONS (Plan 07 Completion Criteria)
# =============================================================================


class HighwayGeometryRequest(BaseModel):
    design_speed_kmh: float = Field(default=100.0, gt=0.0)
    curve_radius_m: float = Field(default=300.0, gt=1.0)
    provided_superelevation_pct: float = Field(default=7.0, ge=0.0, le=12.0)
    max_side_friction: float = Field(default=0.15, gt=0.0, le=0.3)
    reaction_time_s: float = Field(default=2.5, gt=0.0)
    longitudinal_friction: float = Field(default=0.35, gt=0.05)
    grade_pct: float = Field(default=0.0, ge=-15.0, le=15.0)
    lanes: int = Field(default=2, ge=1)
    wheelbase_m: float = Field(default=6.0, gt=1.0)


def calculate_highway_geometry(req: HighwayGeometryRequest) -> dict[str, Any]:
    """IRC:73 / AASHTO Green Book curve superelevation, widening & Stopping Sight Distance."""
    V = req.design_speed_kmh
    R = req.curve_radius_m
    e_req_plus_f = highway_superelevation_sum(V, R)
    e_prov = req.provided_superelevation_pct / 100.0
    f_developed = max(0.0, e_req_plus_f - e_prov)
    curve_ok = f_developed <= req.max_side_friction + 1e-9

    # Mechanical + psychological extra widening: We = n*L^2/(2R) + V/(9.5*sqrt(R))
    w_mech = (req.lanes * (req.wheelbase_m**2)) / (2.0 * R)
    w_psych = V / (9.5 * math.sqrt(R))
    extra_widening_m = w_mech + w_psych

    # Stopping Sight Distance: SSD = 0.278*V*t + V^2 / (254 * (f_l + g))
    g_dec = req.grade_pct / 100.0
    denom = max(0.05, req.longitudinal_friction + g_dec)
    ssd_lag_m = 0.278 * V * req.reaction_time_s
    ssd_brake_m = (V * V) / (254.0 * denom)
    ssd_m = ssd_lag_m + ssd_brake_m

    return {
        "standard": "IRC:73 / AASHTO Green Book",
        "required_e_plus_f": round(e_req_plus_f, 5),
        "provided_superelevation": round(e_prov, 5),
        "developed_side_friction": round(f_developed, 5),
        "max_side_friction": req.max_side_friction,
        "curve_stability_ok": curve_ok,
        "extra_widening_m": round(extra_widening_m, 4),
        "ssd_m": round(ssd_m, 3),
        "ssd_lag_m": round(ssd_lag_m, 3),
        "ssd_braking_m": round(ssd_brake_m, 3),
    }


class RailwayCantRequest(BaseModel):
    track_gauge_mm: float = Field(default=1676.0, gt=500.0)
    design_speed_kmh: float = Field(default=110.0, gt=0.0)
    curve_radius_m: float = Field(default=600.0, gt=10.0)
    provided_cant_mm: float = Field(default=120.0, ge=0.0, le=200.0)
    max_cant_deficiency_mm: float = Field(default=100.0, gt=0.0)


def calculate_railway_cant(req: RailwayCantRequest) -> dict[str, Any]:
    """IRS / EN 13803 Railway Equilibrium Cant & Cant Deficiency Check."""
    # Equilibrium cant: C_eq = G * V^2 / (127 * R) (mm)
    c_eq = rail_equilibrium_cant_mm(req.design_speed_kmh, req.curve_radius_m, gauge_mm=req.track_gauge_mm)
    cant_def = c_eq - req.provided_cant_mm
    cant_ok = cant_def <= req.max_cant_deficiency_mm + 1e-6 and cant_def >= -100.0
    v_max_kmh = math.sqrt((127.0 * req.curve_radius_m * (req.provided_cant_mm + req.max_cant_deficiency_mm)) / req.track_gauge_mm)
    return {
        "standard": "IRS / EN 13803",
        "track_gauge_mm": req.track_gauge_mm,
        "equilibrium_cant_mm": round(c_eq, 3),
        "provided_cant_mm": req.provided_cant_mm,
        "cant_deficiency_mm": round(cant_def, 3),
        "max_cant_deficiency_mm": req.max_cant_deficiency_mm,
        "max_permissible_speed_kmh": round(v_max_kmh, 2),
        "cant_ok": cant_ok,
    }


class EarthworkStationSample(BaseModel):
    station_m: float
    design_z_m: float
    ground_z_m: float


class EarthworkRequest(BaseModel):
    formation_width_m: float = Field(default=14.0, gt=0.5)
    side_slope_h_to_v: float = Field(default=1.5, ge=0.0)
    samples: list[EarthworkStationSample] = Field(min_length=2)


def calculate_earthwork_cut_fill(req: EarthworkRequest) -> dict[str, Any]:
    """Average-End-Area / Trapezoidal Prismoid earthwork cut & fill calculation."""
    ordered = sorted(req.samples, key=lambda s: s.station_m)
    areas: list[tuple[float, float, float]] = []  # (station_m, cut_area, fill_area)
    for smp in ordered:
        dh = smp.design_z_m - smp.ground_z_m
        # dh > 0 -> embankment FILL; dh < 0 -> excavation CUT
        if dh >= 0.0:
            fill_a = (req.formation_width_m + req.side_slope_h_to_v * dh) * dh
            areas.append((smp.station_m, 0.0, fill_a))
        else:
            d_cut = -dh
            cut_a = (req.formation_width_m + req.side_slope_h_to_v * d_cut) * d_cut
            areas.append((smp.station_m, cut_a, 0.0))

    total_cut_m3 = 0.0
    total_fill_m3 = 0.0
    for i in range(len(areas) - 1):
        s0, c0, f0 = areas[i]
        s1, c1, f1 = areas[i + 1]
        ds = max(0.0, s1 - s0)
        total_cut_m3 += 0.5 * (c0 + c1) * ds
        total_fill_m3 += 0.5 * (f0 + f1) * ds

    return {
        "method": "Average-End-Area Trapezoidal Prismoid",
        "station_count": len(areas),
        "cut_volume_m3": round(total_cut_m3, 3),
        "fill_volume_m3": round(total_fill_m3, 3),
        "net_borrow_m3": round(total_fill_m3 - total_cut_m3, 3),
    }


class TunnelLiningRequest(BaseModel):
    outer_diameter_m: float = Field(default=6.4, gt=1.0)
    lining_thickness_m: float = Field(default=0.32, gt=0.05)
    overcut_radial_m: float = Field(default=0.14, ge=0.0)
    overburden_depth_m: float = Field(default=18.0, gt=0.5)
    soil_unit_weight_kn_m3: float = Field(default=19.5, gt=1.0)
    lateral_earth_coeff_k0: float = Field(default=0.6, gt=0.1, le=2.0)
    concrete_fck_mpa: float = Field(default=50.0, gt=10.0)
    tunnel_length_m: float = Field(default=120.0, gt=1.0)


def calculate_tunnel_lining(req: TunnelLiningRequest) -> dict[str, Any]:
    """Continuum ring hoop thrust, concrete stress check, and annular backfill grout volume."""
    r_ext = req.outer_diameter_m * 0.5
    r_exc = r_ext + req.overcut_radial_m
    p_vert_kpa = req.soil_unit_weight_kn_m3 * req.overburden_depth_m
    p_avg_kpa = 0.5 * (1.0 + req.lateral_earth_coeff_k0) * p_vert_kpa
    hoop_thrust_kn_m = p_avg_kpa * r_ext
    hoop_stress_mpa = (hoop_thrust_kn_m / req.lining_thickness_m) / 1000.0
    allowable_mpa = 0.45 * req.concrete_fck_mpa
    grout_annulus_m3 = math.pi * (r_exc**2 - r_ext**2) * req.tunnel_length_m
    return {
        "standard": "ITAtech / Muir Wood Continuum Ring",
        "vertical_overburden_kpa": round(p_vert_kpa, 3),
        "effective_radial_pressure_kpa": round(p_avg_kpa, 3),
        "hoop_thrust_kn_per_m": round(hoop_thrust_kn_m, 3),
        "hoop_stress_mpa": round(hoop_stress_mpa, 4),
        "allowable_stress_mpa": round(allowable_mpa, 3),
        "lining_utilization": round(hoop_stress_mpa / allowable_mpa, 4),
        "lining_safe": hoop_stress_mpa <= allowable_mpa,
        "grout_annulus_volume_m3": round(grout_annulus_m3, 3),
    }
