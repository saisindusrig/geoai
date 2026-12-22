"""Elevation profile sampling and smoothing for alignment-driven 3D generation."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.services.design.alignment_geometry import AlignmentContext
from app.services.geospatial import spatial_analysis, terrain

logger = logging.getLogger(__name__)

DEFAULT_FLAT_ELEVATION_M = 100.0
SMOOTH_WINDOW = 3
MIN_PROFILE_VARIATION_M = 0.15


@dataclass
class ElevationProfile:
    """Station elevations along alignment; z_relative_m is meters above route start."""

    mode: str  # "profile" | "flat"
    assumed: bool
    provider: str
    stations: list[dict[str, float | None]] = field(default_factory=list)
    min_elevation_m: float | None = None
    max_elevation_m: float | None = None
    max_grade_percent: float | None = 0.0
    ground_elevation_known: bool = True

    def z_at_station(self, station_m: float) -> float:
        """Relative ground elevation (m) at chainage station_m."""
        if not self.stations:
            return 0.0
        if station_m <= (self.stations[0]["station_m"] or 0.0):
            return float(self.stations[0]["z_relative_m"] or 0.0)
        if station_m >= (self.stations[-1]["station_m"] or 0.0):
            return float(self.stations[-1]["z_relative_m"] or 0.0)
        for i in range(len(self.stations) - 1):
            a = self.stations[i]
            b = self.stations[i + 1]
            a_st = float(a["station_m"] or 0.0)
            b_st = float(b["station_m"] or 0.0)
            if a_st <= station_m <= b_st:
                span = b_st - a_st
                a_z = float(a["z_relative_m"] or 0.0)
                b_z = float(b["z_relative_m"] or 0.0)
                if span <= 1e-6:
                    return a_z
                t = (station_m - a_st) / span
                return a_z + t * (b_z - a_z)
        return float(self.stations[-1]["z_relative_m"] or 0.0)

    def cache_signature(self) -> str:
        if not self.ground_elevation_known or self.min_elevation_m is None or self.max_elevation_m is None:
            return f"{self.mode}:unknown"
        return f"{self.mode}:{self.min_elevation_m:.1f}:{self.max_elevation_m:.1f}:{(self.max_grade_percent or 0.0):.2f}"

    def to_spec_metadata(self) -> dict[str, Any]:
        return {
            "elevation_mode": self.mode,
            "elevation_assumed": self.assumed,
            "elevation_provider": self.provider,
            "ground_elevation_known": self.ground_elevation_known,
            "min_elevation_m": round(self.min_elevation_m, 2) if self.min_elevation_m is not None else None,
            "max_elevation_m": round(self.max_elevation_m, 2) if self.max_elevation_m is not None else None,
            "max_grade_percent": round(self.max_grade_percent, 2) if self.max_grade_percent is not None else None,
        }


def smooth_elevations(values: list[float], window: int = SMOOTH_WINDOW) -> list[float]:
    if window <= 1 or len(values) < 3:
        return list(values)
    half = window // 2
    out: list[float] = []
    for i in range(len(values)):
        lo = max(0, i - half)
        hi = min(len(values), i + half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out


def compute_max_grade_percent(stations: list[dict[str, float]]) -> float:
    max_grade = 0.0
    for i in range(len(stations) - 1):
        a, b = stations[i], stations[i + 1]
        span = b["station_m"] - a["station_m"]
        if span <= 1e-6:
            continue
        rise = b["elevation_m"] - a["elevation_m"]
        max_grade = max(max_grade, abs(rise / span * 100.0))
    return max_grade


def build_profile_from_samples(
    *,
    length_m: float,
    distances_m: list[float],
    elevations_m: list[float],
    provider: str = "test",
    assumed: bool = False,
) -> ElevationProfile:
    """Build profile from pre-sampled station/elevation pairs (sync, for tests)."""
    if not distances_m or not elevations_m:
        return flat_profile(length_m, assumed=assumed, provider=provider)

    smoothed = smooth_elevations(elevations_m)
    base = smoothed[0]
    variation = max(smoothed) - min(smoothed)
    mode = "flat" if variation < MIN_PROFILE_VARIATION_M else "profile"

    stations: list[dict[str, float]] = []
    for idx, (station_m, elev) in enumerate(zip(distances_m, smoothed)):
        grade = 0.0
        if idx + 1 < len(smoothed):
            span = distances_m[idx + 1] - station_m
            if span > 1e-6:
                grade = (smoothed[idx + 1] - elev) / span * 100.0
        stations.append(
            {
                "station_m": float(station_m),
                "elevation_m": float(elev),
                "z_relative_m": float(elev - base),
                "grade_percent": float(grade),
            }
        )

    profile = ElevationProfile(
        mode=mode,
        assumed=assumed,
        provider=provider,
        stations=stations,
        min_elevation_m=min(smoothed),
        max_elevation_m=max(smoothed),
        max_grade_percent=compute_max_grade_percent(stations),
    )
    logger.info(
        "Elevation profile: mode=%s provider=%s min=%.1fm max=%.1fm max_grade=%.2f%%",
        profile.mode,
        profile.provider,
        profile.min_elevation_m,
        profile.max_elevation_m,
        profile.max_grade_percent,
    )
    return profile


def flat_profile(
    length_m: float,
    *,
    assumed: bool = True,
    provider: str = "flat-fallback",
    base_elevation_m: float | None = DEFAULT_FLAT_ELEVATION_M,
    ground_elevation_known: bool = True,
) -> ElevationProfile:
    eff_known = ground_elevation_known and base_elevation_m is not None
    stations: list[dict[str, float | None]] = [
        {
            "station_m": 0.0,
            "elevation_m": base_elevation_m if eff_known else None,
            "z_relative_m": 0.0,
            "grade_percent": 0.0,
        },
        {
            "station_m": max(length_m, 1.0),
            "elevation_m": base_elevation_m if eff_known else None,
            "z_relative_m": 0.0,
            "grade_percent": 0.0,
        },
    ]
    logger.info("Elevation profile: flat fallback (assumed=%s, known=%s)", assumed, eff_known)
    return ElevationProfile(
        mode="flat",
        assumed=assumed,
        provider=provider,
        stations=stations,
        min_elevation_m=base_elevation_m if eff_known else None,
        max_elevation_m=base_elevation_m if eff_known else None,
        max_grade_percent=0.0 if eff_known else None,
        ground_elevation_known=eff_known,
    )


async def build_elevation_profile(
    alignment_geojson: dict | None,
    alignment_ctx: AlignmentContext | None,
    site_ctx: dict | None = None,
    *,
    num_samples: int = 30,
    project_id: int | None = None,
    pre_resolved: dict[str, Any] | None = None,
    purpose: str = "conceptual",
) -> ElevationProfile:
    """Sample terrain elevation along alignment; never disguise missing ground as 0.0 m."""
    length_m = alignment_ctx.length_m if alignment_ctx else 500.0
    line_geojson = None
    if alignment_ctx is not None:
        line_geojson = {"type": "LineString", "coordinates": alignment_ctx.coords_lnglat}
    elif alignment_geojson and alignment_geojson.get("type") == "LineString":
        line_geojson = alignment_geojson
        length_m = spatial_analysis.line_length_m(line_geojson)

    if line_geojson is None:
        if purpose == "engineering":
            raise terrain.TerrainVerificationError("BLOCKED_UNVERIFIED_TERRAIN: Alignment geometry missing.")
        base = float(site_ctx["elevation_min_m"]) if site_ctx and site_ctx.get("elevation_min_m") is not None else None
        return flat_profile(length_m, assumed=True, base_elevation_m=base, ground_elevation_known=base is not None)

    sample_pts = spatial_analysis.sample_line_points(line_geojson, num_samples=num_samples)
    if len(sample_pts) < 2:
        if purpose == "engineering":
            raise terrain.TerrainVerificationError("BLOCKED_UNVERIFIED_TERRAIN: Insufficient alignment samples.")
        return flat_profile(length_m, assumed=True, base_elevation_m=None, ground_elevation_known=False)

    elev_result = await terrain.sample_elevations(
        sample_pts,
        project_id=project_id,
        pre_resolved=pre_resolved,
    )
    if purpose == "engineering":
        terrain.require_engineering_terrain(elev_result)

    elevations = elev_result["elevations_m"]
    if any(value is None for value in elevations):
        # Missing survey/terrain elevations stay None — never substitute 0.0 m as real ground.
        return flat_profile(
            length_m,
            assumed=True,
            base_elevation_m=None,
            ground_elevation_known=False,
            provider="conceptual-unplaced",
        )
    distances = [length_m * i / max(1, len(elevations) - 1) for i in range(len(elevations))]

    profile = build_profile_from_samples(
        length_m=length_m,
        distances_m=distances,
        elevations_m=elevations,
        provider=str(elev_result.get("provider", "unknown")),
        assumed=bool(elev_result.get("assumed", False)),
    )
    if elev_result.get("assumed"):
        profile.mode = "flat"
        profile.ground_elevation_known = False
    return profile
