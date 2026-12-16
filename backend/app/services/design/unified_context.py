"""Generation site inputs with explicit horizontal and vertical references."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import isfinite
from typing import Any

from pyproj import CRS, Transformer
from pyproj.exceptions import ProjError
from pyproj.transformer import TransformerGroup
from shapely.errors import GEOSException
from shapely.geometry import LineString, Point, mapping, shape
from shapely.ops import transform

from app.domain.routing_errors import MissingGeometryOrCrsError
from app.domain.structure_intent import UnifiedCoordinateFrame, VerticalReference
from app.services.geospatial.crs import estimate_utm_epsg
from app.services.geospatial.osm_overpass import DEGRADED_OSM_TTL_SECONDS, LIVE_OSM_TTL_SECONDS
from app.services.geospatial.terrain import bilinear_sample_dem, load_project_dem


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class UnifiedSiteContext:
    site_snapshot_hash: str
    coordinate_frame: UnifiedCoordinateFrame
    boundary_geographic: dict | None
    alignment_geographic: dict | None
    boundary_projected: dict | None
    alignment_projected: dict | None
    boundary_local: dict | None
    alignment_local: dict | None
    dem_samples: list[dict]
    provenance: dict
    site_analysis: dict
    survey_offsets_m: dict[str, float | None]
    degraded: bool
    fallback_reason: str | None
    created_at: str
    expires_at: str | None
    schema_version: int = 1

    def as_dict(self) -> dict:
        result = asdict(self)
        result["coordinate_frame"] = self.coordinate_frame.model_dump(mode="json")
        return result


def _validated_geometry(value: dict | None, kind: str):
    if value is None:
        return None
    try:
        if value.get("type") != kind or value.get("crs"):
            raise ValueError(f"Use an RFC 7946 {kind} in EPSG:4326")
        geom = shape(value)
        if geom.is_empty or not geom.is_valid or not all(map(isfinite, geom.bounds)):
            raise ValueError("Geometry is empty or invalid")
        left, bottom, right, top = geom.bounds
        if left < -180 or right > 180 or bottom < -90 or top > 90 or right - left > 180:
            raise ValueError("Geometry is outside the supported WGS84 range or crosses the antimeridian")
        return geom
    except (TypeError, ValueError, AttributeError, IndexError, KeyError, GEOSException) as exc:
        raise MissingGeometryOrCrsError(
            f"Invalid {kind} in the site geometry.", details={"geometry_type": kind, "reason": str(exc)},
            suggested_actions=["Save valid WGS84 geometry with longitude before latitude."],
        ) from exc


def build_unified_site_context(
    project: Any, *, requires_alignment: bool = False, vertical: VerticalReference | None = None,
    site_analysis: dict | None = None, osm: dict | None = None, active_terrain: dict | None = None,
    buffer_distance_m: float | None = None, requested_floors: int | None = None,
) -> UnifiedSiteContext:
    """Transform project GeoJSON and fingerprint the inputs used by generators."""
    boundary_raw = getattr(project, "boundary_geojson", None)
    alignment_raw = getattr(project, "alignment_geojson", None)
    boundary = _validated_geometry(boundary_raw, "Polygon")
    alignment = _validated_geometry(alignment_raw, "LineString")
    if requires_alignment and alignment is None:
        raise MissingGeometryOrCrsError(
            "This capability requires a site alignment.", details={"required": "alignment_geojson"},
            suggested_actions=["Draw or import an alignment and retry."],
        )

    lng, lat = getattr(project, "origin_lng", None), getattr(project, "origin_lat", None)
    if (lng is None) != (lat is None):
        raise MissingGeometryOrCrsError("The project origin must contain both longitude and latitude.")
    if lng is None:
        lng, lat = getattr(project, "center_lng", None), getattr(project, "center_lat", None)
    if lng is None or lat is None:
        geometry_origin = alignment if alignment is not None else boundary
        if geometry_origin is not None:
            centroid = geometry_origin.centroid
            lng, lat = centroid.x, centroid.y
        else:
            lng = lat = None

    epsg = getattr(project, "engineering_crs_epsg", None)
    offsets = {axis: getattr(project, f"offset_{axis}_m", None) for axis in ("e", "n", "h")}
    reference = vertical or VerticalReference()
    easting = northing = None
    projected_boundary = projected_alignment = local_boundary = local_alignment = None
    try:
        if lng is not None and (not -180 <= lng <= 180 or not -90 <= lat <= 90):
            raise ValueError("Origin coordinates are outside WGS84 bounds")
        if epsg is None and lng is not None:
            if not -80 <= lat <= 84:
                raise ValueError("Select a projected metric CRS for the polar region")
            epsg = estimate_utm_epsg(lng, lat)
        if epsg is not None:
            crs = CRS.from_epsg(epsg)
            if not crs.is_projected or len(crs.axis_info) < 2 or any(
                axis.unit_conversion_factor != 1 for axis in crs.axis_info[:2]
            ):
                raise ValueError("The engineering CRS must be projected in metres")
        if lng is not None:
            projection = Transformer.from_crs(4326, crs, always_xy=True, allow_ballpark=False, only_best=True)
            easting, northing = projection.transform(lng, lat, errcheck=True)
            enu = Transformer.from_pipeline(
                "+proj=pipeline +step +proj=cart +ellps=WGS84 "
                f"+step +proj=topocentric +ellps=WGS84 +lon_0={lng} +lat_0={lat} +h_0=0"
            )

            def horizontal(transformer, x, y, _z=None):
                # Work on horizontal coordinates alone. Original Z is retained in the source geometry.
                return transformer.transform(x, y, errcheck=True)

            if boundary is not None:
                projected_boundary = mapping(transform(lambda x, y, z=None: horizontal(projection, x, y, z), boundary))
                local_boundary = mapping(transform(lambda x, y, z=None: horizontal(enu, x, y, z), boundary))
            if alignment is not None:
                projected_alignment = mapping(transform(lambda x, y, z=None: horizontal(projection, x, y, z), alignment))
                local_alignment = mapping(transform(lambda x, y, z=None: horizontal(enu, x, y, z), alignment))
    except (ProjError, TypeError, ValueError) as exc:
        raise MissingGeometryOrCrsError(
            "Unable to transform the project geometry into a metric engineering frame.",
            details={"projected_epsg": epsg, "reason": str(exc)},
        ) from exc

    frame = UnifiedCoordinateFrame(
        projected_epsg=epsg, origin_longitude=lng, origin_latitude=lat,
        origin_easting_m=easting, origin_northing_m=northing, vertical=reference,
    )
    project_id = getattr(project, "id", None)
    dem = load_project_dem(project_id) if project_id is not None else None
    dem_fingerprint = canonical_hash(dem) if dem else None
    samples = []
    if dem:
        locations = list(alignment.coords) if alignment is not None else [(lng, lat)] if lng is not None else []
        chainage = LineString(local_alignment["coordinates"]) if local_alignment else None
        for index, (x, y, *_) in enumerate(locations):
            elevation = bilinear_sample_dem(dem, y, x)
            if elevation is not None and isfinite(elevation):
                sample = {"longitude": x, "latitude": y, "original_elevation_m": elevation}
                if chainage is not None:
                    sample["station_m"] = chainage.project(Point(local_alignment["coordinates"][index]))
                samples.append(sample)

    now = datetime.now(timezone.utc)
    osm_meta = (osm or {}).get("cache") or {}
    degraded_osm = not osm_meta or bool(osm.get("mock") or osm.get("partialReason") or osm_meta.get("degraded"))
    expiry = osm_meta.get("expires_at")
    if expiry and datetime.fromisoformat(expiry) <= now:
        degraded_osm = True
    fallback_reason = None
    if degraded_osm:
        fallback_reason = osm_meta.get("fallback_reason") or (osm or {}).get("partialReason") or "Fresh OSM data unavailable."
    provenance = {
        "geometry": "project_geojson", "vertical": reference.model_dump(mode="json"),
        "survey_dem": {"fingerprint": dem_fingerprint, "vertical_reference": (dem or {}).get("vertical_reference") or "unknown"},
        "active_terrain": active_terrain,
        "osm": {**osm_meta, "degraded": degraded_osm, "fallback_reason": fallback_reason},
    }
    snapshot = canonical_hash({
        "boundary": boundary_raw, "alignment": alignment_raw, "frame": frame.model_dump(mode="json"),
        "offsets": offsets, "buffer_distance_m": buffer_distance_m, "requested_floors": requested_floors,
        "dem": dem_fingerprint, "active_terrain": active_terrain, "site_analysis": site_analysis or {},
        "osm_snapshot_hash": osm_meta.get("snapshot_hash"), "osm_degraded": degraded_osm,
    })
    ttl = DEGRADED_OSM_TTL_SECONDS if degraded_osm else LIVE_OSM_TTL_SECONDS
    if expiry is None or datetime.fromisoformat(expiry) <= now:
        expiry = (now + timedelta(seconds=ttl)).isoformat()
    return UnifiedSiteContext(
        snapshot, frame, boundary_raw, alignment_raw, projected_boundary, projected_alignment,
        local_boundary, local_alignment, samples, provenance, site_analysis or {}, offsets,
        degraded_osm, fallback_reason, now.isoformat(), expiry,
    )


def load_generation_site_inputs(db, project_id: int) -> dict:
    from sqlalchemy import select

    from app.db.models import ActiveTerrainConfiguration, SiteAnalysis, TerrainDatasetVersion

    analysis = db.scalar(select(SiteAnalysis).where(SiteAnalysis.project_id == project_id)
                         .order_by(SiteAnalysis.id.desc()).limit(1))
    terrain = db.get(ActiveTerrainConfiguration, project_id)
    version = db.get(TerrainDatasetVersion, terrain.terrain_version_id) if terrain else None
    return {
        "osm": analysis.raw_geojson if analysis else None,
        "site_analysis": {"analysis_id": analysis.id, "risks": analysis.risks_json,
                          "slope_percent_estimate": analysis.slope_percent_estimate,
                          "elevation_min_m": analysis.elevation_min_m, "elevation_max_m": analysis.elevation_max_m,
                          "elevation_provenance": "legacy_site_analysis_unverified"} if analysis else None,
        "active_terrain": {"dataset_id": version.terrain_dataset_id, "version": version.version,
                           "fingerprint": version.source_file_hash, "vertical_reference": version.vertical_reference_json,
                           "provenance_limited": version.source_file_hash is None} if version else None,
    }


def local_vertical_offset(sample: VerticalReference, origin: VerticalReference) -> float | None:
    """Subtract only heights in the same explicitly identified vertical datum."""
    if (sample.kind == "unknown" or sample.kind != origin.kind or sample.datum_id != origin.datum_id
            or sample.elevation_m is None or origin.elevation_m is None):
        return None
    return sample.elevation_m - origin.elevation_m


def transform_absolute_elevation(longitude: float, latitude: float, sample: VerticalReference,
                                 target: VerticalReference) -> float | None:
    """Convert an explicit EPSG height only when the best coordinate operation is available."""
    if "unknown" in (sample.kind, target.kind) or sample.elevation_m is None:
        return None
    if (sample.kind, sample.datum_id) == (target.kind, target.datum_id):
        return sample.elevation_m
    if any(not value or not value.startswith("EPSG:") for value in (sample.datum_id, target.datum_id)):
        return None
    try:
        def height_crs(reference):
            crs = CRS.from_user_input(reference.datum_id)
            if crs.is_vertical:
                return CRS.from_user_input(f"EPSG:4326+{crs.to_epsg()}")
            if crs.is_geographic and reference.kind == "ellipsoidal" and len(crs.axis_info) == 3:
                return crs
            raise ValueError("A geographic 3D or vertical EPSG code is required")

        group = TransformerGroup(height_crs(sample), height_crs(target), always_xy=True, allow_ballpark=False)
        if not group.best_available or not group.transformers:
            return None
        _, _, elevation = group.transformers[0].transform(longitude, latitude, sample.elevation_m, errcheck=True)
        return elevation if isfinite(elevation) else None
    except (ProjError, ValueError, TypeError):
        return None
