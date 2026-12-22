"""Terrain / elevation adapter with project-scoped DEM access, datum checks, and safety gates.

Priority order (never blend incompatible horizontal CRS, vertical datums, or units):
1. Authoritative PostGIS active survey terrain (caller-thread ``resolve_authoritative_survey_points``)
2. Uploaded project Drone DEM (bilinear interpolation, project-ID bound)
3. External public elevation estimate (open-elevation.com; conceptual/preliminary only)
4. Unknown (``None`` / ``ASSUMED`` / ``CONCEPTUAL`` — never ``0.0`` ground elevation)
"""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)

OPEN_ELEVATION_URL = "https://api.open-elevation.com/api/v1/lookup"
MAX_DEM_DIM = 256

UNIT_TO_METRES: dict[str, float] = {
    "METRE": 1.0,
    "METER": 1.0,
    "M": 1.0,
    "FOOT_INTL": 0.3048,
    "FT": 0.3048,
    "FOOT_US": 1200.0 / 3937.0,
    "US_FT": 1200.0 / 3937.0,
}


class TerrainVerificationError(ValueError):
    """Raised when missing, unverified, or datum-mismatched terrain enters engineering calcs."""


def _validate_project_id(project_id: int) -> int:
    if isinstance(project_id, bool) or not isinstance(project_id, int) or project_id <= 0:
        raise ValueError("Invalid project_id for DEM access")
    return project_id


def authorize_project_dem_access(
    db: Any,
    project_id: int,
    user_id: int,
    *,
    min_role: str = "viewer",
) -> None:
    """Verify project ownership / role membership before accessing Drone DEM data."""
    _validate_project_id(project_id)
    from app.core.project_access import require_project_access

    require_project_access(db, project_id, user_id, min_role=min_role)


def _normalize_elevation_unit(raw_unit: str | None) -> tuple[str, float | None]:
    if not raw_unit:
        return "UNKNOWN", None
    cleaned = str(raw_unit).strip().upper().replace(" ", "_")
    if cleaned in ("M", "METER", "METRE", "METERS", "METRES"):
        return "METRE", 1.0
    if cleaned in ("FOOT_INTL", "FT", "FEET", "FOOT"):
        return "FOOT_INTL", 0.3048
    if cleaned in ("FOOT_US", "US_FT", "US_SURVEY_FOOT", "FT_US"):
        return "FOOT_US", 1200.0 / 3937.0
    return "UNKNOWN", None


def _normalize_vertical_datum(raw_datum: str | None) -> str:
    if not raw_datum:
        return "UNKNOWN"
    cleaned = str(raw_datum).strip().upper()
    return cleaned if cleaned else "UNKNOWN"


def _normalize_crs(raw_crs: str | None) -> str:
    if not raw_crs:
        return "UNKNOWN"
    cleaned = str(raw_crs).strip().upper()
    return cleaned if cleaned else "UNKNOWN"


def _reference_signature(horizontal_crs: str, vertical_datum: str, unit: str) -> tuple[str, str, str]:
    return (
        _normalize_crs(horizontal_crs),
        _normalize_vertical_datum(vertical_datum),
        _normalize_elevation_unit(unit)[0],
    )


def _signatures_compatible(a: tuple[str, str, str], b: tuple[str, str, str]) -> bool:
    if any(part == "UNKNOWN" for part in a) or any(part == "UNKNOWN" for part in b):
        return False
    return a == b


def _survey_dem_dir() -> Path:
    path = Path(settings.LOCAL_STORAGE_DIR) / "survey_dems"
    path.mkdir(parents=True, exist_ok=True)
    return path


def survey_dem_path(project_id: int) -> Path:
    pid = _validate_project_id(project_id)
    return _survey_dem_dir() / f"project_{pid}.json"


def _assert_dem_project_binding(dem: dict[str, Any], project_id: int) -> None:
    bound = dem.get("project_id")
    if bound is not None and int(bound) != project_id:
        raise PermissionError(f"Survey DEM project ownership mismatch for project {project_id}")


def save_project_dem(
    project_id: int,
    dem: dict[str, Any],
    *,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    pid = _validate_project_id(project_id)
    if db is not None and user_id is not None:
        authorize_project_dem_access(db, pid, user_id, min_role="editor")

    dem["project_id"] = pid
    dem.setdefault("crs_epsg", "UNKNOWN")
    dem.setdefault("vertical_datum", "UNKNOWN")
    dem.setdefault("elevation_unit", "UNKNOWN")
    if dem["vertical_datum"] != "UNKNOWN" and "vertical_reference" not in dem:
        dem["vertical_reference"] = {
            "datum": dem["vertical_datum"],
            "unit": dem["elevation_unit"],
        }

    raw_text = json.dumps(dem)
    path = survey_dem_path(pid)
    path.write_text(raw_text, encoding="utf-8")
    try:
        from app.services.storage import save_file, storage_mode

        if storage_mode() in ("s3", "gcs"):
            save_file(f"survey_dems/project_{pid}.json", raw_text.encode("utf-8"), "application/json")
    except Exception:
        logger.warning("Durable storage mirror unavailable for survey DEM project %s", pid)
    return dem


def load_project_dem(
    project_id: int,
    *,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    pid = _validate_project_id(project_id)
    if db is not None and user_id is not None:
        authorize_project_dem_access(db, pid, user_id, min_role="viewer")

    path = survey_dem_path(pid)
    if path.exists():
        try:
            dem_obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Failed to read survey DEM for project %s", pid)
            return None
        if isinstance(dem_obj, dict):
            _assert_dem_project_binding(dem_obj, pid)
        return dem_obj
    try:
        from app.services.storage import _get_s3, read_staging_gcs_file, storage_mode

        mode = storage_mode()
        if mode == "gcs":
            res = read_staging_gcs_file(f"survey_dems/project_{pid}.json")
            if res is not None:
                data_bytes, _ = res
                dem_obj = json.loads(data_bytes.decode("utf-8"))
                if isinstance(dem_obj, dict):
                    _assert_dem_project_binding(dem_obj, pid)
                path.write_text(json.dumps(dem_obj), encoding="utf-8")
                return dem_obj
        elif mode == "s3":
            s3 = _get_s3()
            if s3 is not None:
                obj = s3.get_object(Bucket=settings.S3_BUCKET, Key=f"survey_dems/project_{pid}.json")
                dem_obj = json.loads(obj["Body"].read().decode("utf-8"))
                if isinstance(dem_obj, dict):
                    _assert_dem_project_binding(dem_obj, pid)
                path.write_text(json.dumps(dem_obj), encoding="utf-8")
                return dem_obj
    except PermissionError:
        raise
    except Exception:
        logger.debug("No remote survey DEM fallback found for project %s", pid)
    return None


def delete_project_dem(
    project_id: int,
    *,
    db: Any = None,
    user_id: int | None = None,
) -> bool:
    pid = _validate_project_id(project_id)
    if db is not None and user_id is not None:
        authorize_project_dem_access(db, pid, user_id, min_role="owner")

    path = survey_dem_path(pid)
    if path.exists():
        path.unlink()
        return True
    return False


def _finalize_grid(
    arr: np.ndarray,
    south: float,
    west: float,
    north: float,
    east: float,
    filename: str,
    source_format: str,
    *,
    crs_epsg: str | None = None,
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
) -> dict[str, Any]:
    if arr.ndim != 2 or arr.shape[0] < 2 or arr.shape[1] < 2:
        raise ValueError("DEM grid must be at least 2x2")
    if north <= south or east <= west:
        raise ValueError("DEM bounding box must have north > south and east > west")

    norm_unit, scale_to_m = _normalize_elevation_unit(elevation_unit)
    norm_datum = _normalize_vertical_datum(vertical_datum)
    norm_crs = _normalize_crs(crs_epsg)
    converted_unit = norm_unit
    if scale_to_m is not None and scale_to_m != 1.0:
        arr = arr * scale_to_m
        converted_unit = "METRE"

    rows, cols = arr.shape
    if rows > MAX_DEM_DIM or cols > MAX_DEM_DIM:
        row_idx = np.linspace(0, rows - 1, min(rows, MAX_DEM_DIM)).astype(int)
        col_idx = np.linspace(0, cols - 1, min(cols, MAX_DEM_DIM)).astype(int)
        arr = arr[np.ix_(row_idx, col_idx)]
        rows, cols = arr.shape

    finite_mask = np.isfinite(arr)
    if not np.any(finite_mask):
        raise ValueError("DEM contains no finite elevation values")

    min_elev = float(np.nanmin(arr[finite_mask]))
    max_elev = float(np.nanmax(arr[finite_mask]))
    grid = [
        [round(float(val), 4) if math.isfinite(float(val)) else None for val in row]
        for row in arr
    ]

    result: dict[str, Any] = {
        "filename": filename,
        "source_format": source_format,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "crs_epsg": norm_crs,
        "vertical_datum": norm_datum,
        "elevation_unit": converted_unit,
        "original_elevation_unit": norm_unit,
        "bounds": {
            "south": float(south),
            "west": float(west),
            "north": float(north),
            "east": float(east),
        },
        "rows": int(rows),
        "cols": int(cols),
        "min_elevation_m": round(min_elev, 4),
        "max_elevation_m": round(max_elev, 4),
        "grid": grid,
    }
    if norm_datum != "UNKNOWN":
        result["vertical_reference"] = {"datum": norm_datum, "unit": converted_unit}
    return result


def _parse_geotiff_pure_python(raw_bytes: bytes) -> tuple[np.ndarray, float, float, float, float]:
    """Minimal uncompressed GeoTIFF parser using struct + NumPy as fallback."""
    if len(raw_bytes) < 8:
        raise ValueError("Invalid TIFF file")
    endian = "<" if raw_bytes[:2] == b"II" else ">" if raw_bytes[:2] == b"MM" else ""
    if not endian:
        raise ValueError("Unsupported TIFF byte order")
    magic, ifd_offset = struct.unpack(f"{endian}HI", raw_bytes[2:8])
    if magic != 42:
        raise ValueError("Invalid TIFF magic number")

    num_entries = struct.unpack(f"{endian}H", raw_bytes[ifd_offset : ifd_offset + 2])[0]
    tags: dict[int, tuple[int, int, bytes]] = {}
    type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 12: 8}

    pos = ifd_offset + 2
    for _ in range(num_entries):
        tag_id, field_type, count, value_bytes = struct.unpack(
            f"{endian}HHI4s", raw_bytes[pos : pos + 12]
        )
        pos += 12
        total_bytes = type_sizes.get(field_type, 1) * count
        if total_bytes <= 4:
            payload = value_bytes[:total_bytes]
        else:
            offset = struct.unpack(f"{endian}I", value_bytes)[0]
            payload = raw_bytes[offset : offset + total_bytes]
        tags[tag_id] = (field_type, count, payload)

    def _read_ints(tag_id: int) -> list[int]:
        if tag_id not in tags:
            return []
        ftype, cnt, data = tags[tag_id]
        fmt = "H" if ftype == 3 else "I"
        sz = 2 if ftype == 3 else 4
        return list(struct.unpack(f"{endian}{cnt}{fmt}", data[: cnt * sz]))

    def _read_doubles(tag_id: int) -> list[float]:
        if tag_id not in tags:
            return []
        _, cnt, data = tags[tag_id]
        return list(struct.unpack(f"{endian}{cnt}d", data[: cnt * 8]))

    width = _read_ints(256)[0]
    length = _read_ints(257)[0]
    bits = (_read_ints(258) or [32])[0]
    compression = (_read_ints(259) or [1])[0]
    if compression != 1:
        raise ValueError("Compressed TIFF requires rasterio")
    sample_format = (_read_ints(339) or [1])[0]
    strip_offsets = _read_ints(273)
    strip_counts = _read_ints(279)
    pixel_scale = _read_doubles(33550)
    tiepoints = _read_doubles(33922)
    if len(pixel_scale) < 2 or len(tiepoints) < 6:
        raise ValueError("GeoTIFF missing ModelPixelScaleTag or ModelTiepointTag")

    raw_pixels = b"".join(
        raw_bytes[off : off + cnt] for off, cnt in zip(strip_offsets, strip_counts)
    )
    if sample_format == 3 and bits == 32:
        dtype = np.dtype(f"{endian}f4")
    elif sample_format == 3 and bits == 64:
        dtype = np.dtype(f"{endian}f8")
    elif sample_format == 2 and bits == 16:
        dtype = np.dtype(f"{endian}i2")
    elif bits == 16:
        dtype = np.dtype(f"{endian}u2")
    else:
        dtype = np.dtype(f"{endian}f4")

    arr = np.frombuffer(raw_pixels, dtype=dtype).astype(np.float64).reshape((length, width))
    sx, sy = pixel_scale[0], pixel_scale[1]
    tie_i, tie_j, _, tie_x, tie_y, _ = tiepoints[:6]
    west = tie_x - tie_i * sx
    north = tie_y + tie_j * sy
    east = west + width * sx
    south = north - length * sy
    return arr, south, west, north, east


def parse_geotiff_dem(
    raw_bytes: bytes,
    filename: str = "survey.tif",
    *,
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
) -> dict[str, Any]:
    """Parse a georeferenced GeoTIFF into a WGS84 bounding box + elevation grid."""
    try:
        import rasterio
        from rasterio.warp import transform_bounds

        with rasterio.MemoryFile(raw_bytes) as mem:
            with mem.open() as ds:
                band = ds.read(1).astype(np.float64)
                if ds.nodata is not None:
                    band[band == ds.nodata] = np.nan
                bounds = ds.bounds
                resolved_crs = "UNKNOWN"
                if ds.crs:
                    if str(ds.crs).upper() != "EPSG:4326":
                        west, south, east, north = transform_bounds(
                            ds.crs, "EPSG:4326", bounds.left, bounds.bottom, bounds.right, bounds.top
                        )
                    else:
                        west, south, east, north = bounds.left, bounds.bottom, bounds.right, bounds.top
                    resolved_crs = "EPSG:4326"
                else:
                    west, south, east, north = bounds.left, bounds.bottom, bounds.right, bounds.top
                return _finalize_grid(
                    band,
                    south,
                    west,
                    north,
                    east,
                    filename,
                    "geotiff",
                    crs_epsg=resolved_crs,
                    vertical_datum=vertical_datum,
                    elevation_unit=elevation_unit,
                )
    except ImportError:
        arr, south, west, north, east = _parse_geotiff_pure_python(raw_bytes)
        return _finalize_grid(
            arr,
            south,
            west,
            north,
            east,
            filename,
            "geotiff",
            crs_epsg="UNKNOWN",
            vertical_datum=vertical_datum,
            elevation_unit=elevation_unit,
        )
    except Exception:
        arr, south, west, north, east = _parse_geotiff_pure_python(raw_bytes)
        return _finalize_grid(
            arr,
            south,
            west,
            north,
            east,
            filename,
            "geotiff",
            crs_epsg="UNKNOWN",
            vertical_datum=vertical_datum,
            elevation_unit=elevation_unit,
        )


def _rasterize_scattered_points(
    points: list[tuple[float, float, float]],
    filename: str,
    source_format: str,
    *,
    crs_epsg: str | None = None,
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
) -> dict[str, Any]:
    if len(points) < 4:
        raise ValueError("Survey grid requires at least 4 (lat, lng, elevation_m) points")

    lats = np.array([p[0] for p in points], dtype=np.float64)
    lngs = np.array([p[1] for p in points], dtype=np.float64)
    elevs = np.array([p[2] for p in points], dtype=np.float64)

    south, north = float(np.min(lats)), float(np.max(lats))
    west, east = float(np.min(lngs)), float(np.max(lngs))
    if north <= south or east <= west:
        raise ValueError("Survey points must span a non-zero lat/lng bounding box")

    unique_lats = np.unique(np.round(lats, 7))
    unique_lngs = np.unique(np.round(lngs, 7))
    rows = int(min(128, max(16, len(unique_lats))))
    cols = int(min(128, max(16, len(unique_lngs))))

    grid_lats = np.linspace(north, south, rows)
    grid_lngs = np.linspace(west, east, cols)
    mesh_lng, mesh_lat = np.meshgrid(grid_lngs, grid_lats)

    d_lat = mesh_lat[..., None] - lats[None, None, :]
    d_lng = mesh_lng[..., None] - lngs[None, None, :]
    dist2 = d_lat * d_lat + d_lng * d_lng
    zero_mask = dist2 < 1e-16
    weights = 1.0 / np.maximum(dist2, 1e-16)
    idw = np.sum(weights * elevs[None, None, :], axis=2) / np.sum(weights, axis=2)

    if np.any(zero_mask):
        hit_r, hit_c, hit_p = np.where(zero_mask)
        idw[hit_r, hit_c] = elevs[hit_p]

    return _finalize_grid(
        idw,
        south,
        west,
        north,
        east,
        filename,
        source_format,
        crs_epsg=crs_epsg or "EPSG:4326",
        vertical_datum=vertical_datum,
        elevation_unit=elevation_unit,
    )


def parse_csv_dem(
    text: str,
    filename: str = "survey.csv",
    *,
    crs_epsg: str | None = "EPSG:4326",
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row")
    cols_lower = {c.strip().lower(): c for c in reader.fieldnames}
    lat_col = next((cols_lower[k] for k in ("lat", "latitude", "y") if k in cols_lower), None)
    lng_col = next((cols_lower[k] for k in ("lng", "lon", "longitude", "x") if k in cols_lower), None)
    elev_col = next(
        (cols_lower[k] for k in ("elevation_m", "elevation", "elev_m", "elev", "z") if k in cols_lower),
        None,
    )
    if not lat_col or not lng_col or not elev_col:
        raise ValueError("CSV must contain lat, lng, and elevation_m columns")

    inferred_unit = elevation_unit
    if not inferred_unit and elev_col.strip().lower() in ("elevation_m", "elev_m"):
        inferred_unit = "METRE"

    pts: list[tuple[float, float, float]] = []
    for row in reader:
        try:
            lat = float(row[lat_col])
            lng = float(row[lng_col])
            elev = float(row[elev_col])
            if math.isfinite(lat) and math.isfinite(lng) and math.isfinite(elev):
                pts.append((lat, lng, elev))
        except (TypeError, ValueError):
            continue
    return _rasterize_scattered_points(
        pts,
        filename,
        "csv",
        crs_epsg=crs_epsg,
        vertical_datum=vertical_datum,
        elevation_unit=inferred_unit,
    )


def parse_geojson_dem(
    data: dict[str, Any],
    filename: str = "survey.geojson",
    *,
    crs_epsg: str | None = "EPSG:4326",
    vertical_datum: str | None = None,
    elevation_unit: str | None = None,
) -> dict[str, Any]:
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        raise ValueError("GeoJSON must be a FeatureCollection")
    pts: list[tuple[float, float, float]] = []
    inferred_unit = elevation_unit
    for feat in features:
        if not isinstance(feat, dict):
            continue
        geom = feat.get("geometry") or {}
        if geom.get("type") != "Point":
            continue
        coords = geom.get("coordinates") or []
        if len(coords) < 2:
            continue
        lng, lat = float(coords[0]), float(coords[1])
        props = feat.get("properties") or {}
        matched_key = next(
            (k for k in ("elevation_m", "elevation", "elev_m", "elev", "z") if k in props),
            None,
        )
        raw_elev = props[matched_key] if matched_key is not None else (coords[2] if len(coords) >= 3 else None)
        if not inferred_unit and matched_key in ("elevation_m", "elev_m"):
            inferred_unit = "METRE"
        if raw_elev is None:
            continue
        elev = float(raw_elev)
        if math.isfinite(lat) and math.isfinite(lng) and math.isfinite(elev):
            pts.append((lat, lng, elev))
    return _rasterize_scattered_points(
        pts,
        filename,
        "geojson",
        crs_epsg=crs_epsg,
        vertical_datum=vertical_datum,
        elevation_unit=inferred_unit,
    )


def bilinear_sample_dem(dem: dict[str, Any], lat: float, lng: float) -> float | None:
    """Sample elevation at (lat, lng) using bilinear interpolation on the DEM grid."""
    bounds = dem.get("bounds") or {}
    south = float(bounds.get("south", 0.0))
    west = float(bounds.get("west", 0.0))
    north = float(bounds.get("north", 0.0))
    east = float(bounds.get("east", 0.0))
    rows = int(dem.get("rows", 0))
    cols = int(dem.get("cols", 0))
    grid = dem.get("grid")

    if rows < 2 or cols < 2 or not isinstance(grid, list):
        return None
    eps = 1e-9
    if lat < south - eps or lat > north + eps or lng < west - eps or lng > east + eps:
        return None

    lat_c = min(north, max(south, lat))
    lng_c = min(east, max(west, lng))

    fy = (north - lat_c) / (north - south) * (rows - 1)
    fx = (lng_c - west) / (east - west) * (cols - 1)

    r0 = min(rows - 2, max(0, int(math.floor(fy))))
    c0 = min(cols - 2, max(0, int(math.floor(fx))))
    dy = min(1.0, max(0.0, fy - r0))
    dx = min(1.0, max(0.0, fx - c0))

    corners = [
        ((1.0 - dy) * (1.0 - dx), grid[r0][c0]),
        ((1.0 - dy) * dx, grid[r0][c0 + 1]),
        (dy * (1.0 - dx), grid[r0 + 1][c0]),
        (dy * dx, grid[r0 + 1][c0 + 1]),
    ]
    valid = [(w, float(v)) for w, v in corners if v is not None and math.isfinite(float(v))]
    if not valid:
        return None
    weight_sum = sum(w for w, _ in valid)
    if weight_sum <= 0:
        return valid[0][1]
    return sum(w * v for w, v in valid) / weight_sum


def resolve_authoritative_survey_points(
    db: Any,
    project_id: int | None,
    points: list[tuple[float, float]],
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    """Synchronously sample Tier-1 active PostGIS survey terrain on the caller's thread.

    Never pass a SQLAlchemy Session across threads into ``ThreadPoolExecutor``.
    """
    if db is None or project_id is None or not points:
        return None
    pid = _validate_project_id(int(project_id))
    if user_id is not None:
        authorize_project_dem_access(db, pid, user_id, min_role="viewer")
    try:
        from app.services.survey.ground_resolver import resolve_ground
    except Exception:
        return None

    values: list[float | None] = [None] * len(points)
    vref_datum = "UNKNOWN"
    vref_crs = "EPSG:4326"
    vref_unit = "METRE"
    hits = 0

    for idx, (lat, lng) in enumerate(points):
        try:
            sample = resolve_ground(db, pid, lng, lat)
        except Exception:
            continue
        if sample.get("status") == "VALID" and sample.get("elevation") is not None:
            elev_f = float(sample["elevation"])
            if math.isfinite(elev_f):
                values[idx] = round(elev_f, 3)
                hits += 1
                vref = sample.get("vertical_reference") or {}
                if isinstance(vref, dict):
                    datum = vref.get("datum") or vref.get("datum_id") or vref.get("vertical_datum")
                    if datum:
                        vref_datum = _normalize_vertical_datum(str(datum))
                if sample.get("horizontal_crs"):
                    vref_crs = _normalize_crs(str(sample["horizontal_crs"]))
                if sample.get("unit"):
                    vref_unit = _normalize_elevation_unit(str(sample["unit"]))[0]

    if hits == 0:
        return None
    return {
        "elevations_m": values,
        "provider": "survey-postgis",
        "reference_signature": _reference_signature(vref_crs, vref_datum, vref_unit),
    }


def require_engineering_terrain(elev_result: dict[str, Any], *, allow_partial: bool = False) -> None:
    """Hard safety gate blocking unverified, missing, or datum-mismatched terrain."""
    if not isinstance(elev_result, dict):
        raise TerrainVerificationError("BLOCKED_UNVERIFIED_TERRAIN: Missing terrain result payload.")
    if elev_result.get("assumed") or elev_result.get("accuracy_tier") in ("EXTERNAL_ESTIMATE", "UNKNOWN", None):
        raise TerrainVerificationError(
            "BLOCKED_UNVERIFIED_TERRAIN: External elevation estimates or unknown terrain cannot be used for final engineering calculations. "
            "Upload a verified Drone DEM (with declared datum/units) or activate PostGIS survey terrain."
        )
    if elev_result.get("datum_mismatch"):
        raise TerrainVerificationError(
            f"BLOCKED_UNVERIFIED_TERRAIN: Terrain sources have mismatched or unknown CRS/vertical datum/units ({elev_result.get('combine_blocked_reason')})."
        )
    ref = elev_result.get("reference_signature") or ("UNKNOWN", "UNKNOWN", "UNKNOWN")
    if any(part == "UNKNOWN" for part in ref):
        raise TerrainVerificationError(
            "BLOCKED_UNVERIFIED_TERRAIN: Terrain horizontal CRS, vertical datum, and elevation units must all be explicitly declared for engineering calculations."
        )
    point_sources = elev_result.get("point_sources") or []
    if any(src in ("open-elevation", "NONE") for src in point_sources):
        raise TerrainVerificationError(
            "BLOCKED_UNVERIFIED_TERRAIN: Terrain contains external estimates or missing samples."
        )
    values = elev_result.get("elevations_m") or []
    if not values or (not allow_partial and any(v is None for v in values)):
        raise TerrainVerificationError(
            "BLOCKED_UNVERIFIED_TERRAIN: Required ground elevation samples are missing."
        )


async def sample_elevations(
    points: list[tuple[float, float]],
    project_id: int | None = None,
    *,
    pre_resolved: dict[str, Any] | None = None,
    db: Any = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Sample elevations following strict 4-tier hierarchy and reference compatibility.

    Points from lower tiers are ONLY stitched into ``elevations_m`` when both tiers
    share an explicit, matching ``(horizontal_crs, vertical_datum, unit)`` signature.
    Otherwise secondary estimates are isolated under ``contextual_estimates``.
    """
    n = len(points)
    results: list[float | None] = [None] * n
    point_sources: list[str] = ["NONE"] * n
    active_sig: tuple[str, str, str] | None = None
    active_providers: list[str] = []
    datum_mismatch = False
    combine_blocked_reason: str | None = None
    contextual_estimates: dict[str, Any] | None = None

    pid: int | None = None
    if project_id is not None:
        pid = _validate_project_id(int(project_id))
        if db is not None and user_id is not None:
            authorize_project_dem_access(db, pid, user_id, min_role="viewer")

    # Tier 1: Authoritative PostGIS active survey terrain (pre-resolved on caller thread)
    if pre_resolved and pre_resolved.get("elevations_m"):
        pre_vals = list(pre_resolved["elevations_m"])
        pre_sig = tuple(pre_resolved.get("reference_signature") or ("EPSG:4326", "UNKNOWN", "METRE"))
        hits = 0
        for idx in range(min(n, len(pre_vals))):
            val = pre_vals[idx]
            if val is not None and math.isfinite(float(val)):
                results[idx] = round(float(val), 3)
                point_sources[idx] = "survey-postgis"
                hits += 1
        if hits > 0:
            active_sig = pre_sig
            active_providers.append("survey-postgis")

    # Tier 2: Uploaded project Drone DEM
    if pid is not None and any(v is None for v in results):
        dem = load_project_dem(pid, db=db, user_id=user_id)
        if dem is not None:
            dem_sig = _reference_signature(
                str(dem.get("crs_epsg") or "UNKNOWN"),
                str(dem.get("vertical_datum") or "UNKNOWN"),
                str(dem.get("elevation_unit") or "UNKNOWN"),
            )
            dem_samples = [bilinear_sample_dem(dem, lat, lng) for lat, lng in points]
            if active_sig is None:
                hits = 0
                for idx, val in enumerate(dem_samples):
                    if val is not None and math.isfinite(float(val)):
                        results[idx] = round(float(val), 3)
                        point_sources[idx] = "drone-dem"
                        hits += 1
                if hits > 0:
                    active_sig = dem_sig
                    active_providers.append("drone-dem")
            elif _signatures_compatible(active_sig, dem_sig):
                hits = 0
                for idx, val in enumerate(dem_samples):
                    if results[idx] is None and val is not None and math.isfinite(float(val)):
                        results[idx] = round(float(val), 3)
                        point_sources[idx] = "drone-dem"
                        hits += 1
                if hits > 0:
                    active_providers.append("drone-dem")
            else:
                datum_mismatch = True
                combine_blocked_reason = (
                    f"Cannot combine survey-postgis {active_sig} with drone-dem {dem_sig}."
                )
                contextual_estimates = {
                    "provider": "drone-dem",
                    "reference_signature": dem_sig,
                    "elevations_m": [round(float(v), 3) if v is not None else None for v in dem_samples],
                    "non_combinable": True,
                }

    # Tier 3: External public elevation estimate (open-elevation.com; EGM96_APPROX / METRE / EPSG:4326)
    ext_sig: tuple[str, str, str] = ("EPSG:4326", "EGM96_APPROX", "METRE")
    missing_indices = [i for i, val in enumerate(results) if val is None]
    if missing_indices:
        can_combine_ext = active_sig is None or _signatures_compatible(active_sig, ext_sig)
        missing_points = [points[i] for i in missing_indices]
        try:
            locations = [{"latitude": lat, "longitude": lng} for lat, lng in missing_points]
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(OPEN_ELEVATION_URL, json={"locations": locations})
                resp.raise_for_status()
                api_results = resp.json()["results"]
            if can_combine_ext:
                hits = 0
                for idx, item in zip(missing_indices, api_results):
                    raw_val = item.get("elevation") if isinstance(item, dict) else None
                    if raw_val is not None and math.isfinite(float(raw_val)):
                        results[idx] = round(float(raw_val), 3)
                        point_sources[idx] = "open-elevation"
                        hits += 1
                if hits > 0:
                    if active_sig is None:
                        active_sig = ext_sig
                    active_providers.append("open-elevation")
            else:
                datum_mismatch = True
                if not combine_blocked_reason:
                    combine_blocked_reason = (
                        f"Cannot combine {active_providers[0]} {active_sig} with open-elevation {ext_sig}."
                    )
                ext_vals = [None] * n
                for idx, item in zip(missing_indices, api_results):
                    raw_val = item.get("elevation") if isinstance(item, dict) else None
                    if raw_val is not None and math.isfinite(float(raw_val)):
                        ext_vals[idx] = round(float(raw_val), 3)
                contextual_estimates = {
                    "provider": "open-elevation",
                    "reference_signature": ext_sig,
                    "elevations_m": ext_vals,
                    "non_combinable": True,
                }
        except Exception:
            if not active_providers:
                logger.warning("Elevation API unavailable; elevations remain unknown (no zero substitution)")
            else:
                logger.warning("Elevation API unavailable for out-of-bounds points; keeping primary tier only")

    if not active_providers:
        return {
            "elevations_m": [None] * n,
            "provider": "NONE",
            "assumed": True,
            "accuracy_tier": "UNKNOWN",
            "source_type": "ASSUMED",
            "readiness": "CONCEPTUAL",
            "point_sources": point_sources,
            "mixed_sources": False,
            "reference_signature": ("UNKNOWN", "UNKNOWN", "UNKNOWN"),
            "datum_mismatch": datum_mismatch,
            "combine_blocked_reason": combine_blocked_reason,
            "contextual_estimates": contextual_estimates,
        }

    unique_providers = list(dict.fromkeys(active_providers))
    if "open-elevation" in unique_providers:
        accuracy_tier = "EXTERNAL_ESTIMATE"
    elif "drone-dem" in unique_providers and "survey-postgis" not in unique_providers:
        accuracy_tier = "DRONE_DEM"
    else:
        accuracy_tier = "SURVEY_AUTHORITATIVE"

    return {
        "elevations_m": results,
        "provider": "+".join(unique_providers),
        "assumed": False,
        "accuracy_tier": accuracy_tier,
        "source_type": "SITE_DATA",
        "readiness": "PRELIMINARY",
        "point_sources": point_sources,
        "mixed_sources": len(unique_providers) > 1 or (contextual_estimates is not None),
        "reference_signature": active_sig or ("UNKNOWN", "UNKNOWN", "UNKNOWN"),
        "datum_mismatch": datum_mismatch,
        "combine_blocked_reason": combine_blocked_reason,
        "contextual_estimates": contextual_estimates,
    }
