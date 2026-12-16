"""Terrain / elevation adapter.

Supports per-project high-resolution Drone DEM / Survey elevation grids
(bilinear interpolation) with automatic fallback to public elevation data.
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


def _survey_dem_dir() -> Path:
    path = Path(settings.LOCAL_STORAGE_DIR) / "survey_dems"
    path.mkdir(parents=True, exist_ok=True)
    return path


def survey_dem_path(project_id: int) -> Path:
    return _survey_dem_dir() / f"project_{project_id}.json"


def save_project_dem(project_id: int, dem: dict[str, Any]) -> dict[str, Any]:
    raw_text = json.dumps(dem)
    path = survey_dem_path(project_id)
    path.write_text(raw_text, encoding="utf-8")
    try:
        from app.services.storage import save_file, storage_mode

        if storage_mode() in ("s3", "gcs"):
            save_file(f"survey_dems/project_{project_id}.json", raw_text.encode("utf-8"), "application/json")
    except Exception:
        logger.warning("Durable storage mirror unavailable for survey DEM project %s", project_id)
    return dem


def load_project_dem(project_id: int) -> dict[str, Any] | None:
    path = survey_dem_path(project_id)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Failed to read survey DEM for project %s", project_id)
            return None
    try:
        from app.services.storage import _get_s3, read_staging_gcs_file, storage_mode

        mode = storage_mode()
        if mode == "gcs":
            res = read_staging_gcs_file(f"survey_dems/project_{project_id}.json")
            if res is not None:
                data_bytes, _ = res
                dem_obj = json.loads(data_bytes.decode("utf-8"))
                path.write_text(json.dumps(dem_obj), encoding="utf-8")
                return dem_obj
        elif mode == "s3":
            s3 = _get_s3()
            if s3 is not None:
                obj = s3.get_object(Bucket=settings.S3_BUCKET, Key=f"survey_dems/project_{project_id}.json")
                dem_obj = json.loads(obj["Body"].read().decode("utf-8"))
                path.write_text(json.dumps(dem_obj), encoding="utf-8")
                return dem_obj
    except Exception:
        logger.debug("No remote survey DEM fallback found for project %s", project_id)
    return None


def delete_project_dem(project_id: int) -> bool:
    path = survey_dem_path(project_id)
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
) -> dict[str, Any]:
    if arr.ndim != 2 or arr.shape[0] < 2 or arr.shape[1] < 2:
        raise ValueError("DEM grid must be at least 2x2")
    if north <= south or east <= west:
        raise ValueError("DEM bounding box must have north > south and east > west")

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

    return {
        "filename": filename,
        "source_format": source_format,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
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


def parse_geotiff_dem(raw_bytes: bytes, filename: str = "survey.tif") -> dict[str, Any]:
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
                if ds.crs and str(ds.crs).upper() != "EPSG:4326":
                    west, south, east, north = transform_bounds(
                        ds.crs, "EPSG:4326", bounds.left, bounds.bottom, bounds.right, bounds.top
                    )
                else:
                    west, south, east, north = bounds.left, bounds.bottom, bounds.right, bounds.top
                return _finalize_grid(band, south, west, north, east, filename, "geotiff")
    except ImportError:
        arr, south, west, north, east = _parse_geotiff_pure_python(raw_bytes)
        return _finalize_grid(arr, south, west, north, east, filename, "geotiff")
    except Exception:
        arr, south, west, north, east = _parse_geotiff_pure_python(raw_bytes)
        return _finalize_grid(arr, south, west, north, east, filename, "geotiff")


def _rasterize_scattered_points(
    points: list[tuple[float, float, float]],
    filename: str,
    source_format: str,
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

    # Inverse-distance weighted interpolation (power=2)
    d_lat = mesh_lat[..., None] - lats[None, None, :]
    d_lng = mesh_lng[..., None] - lngs[None, None, :]
    dist2 = d_lat * d_lat + d_lng * d_lng
    zero_mask = dist2 < 1e-16
    weights = 1.0 / np.maximum(dist2, 1e-16)
    idw = np.sum(weights * elevs[None, None, :], axis=2) / np.sum(weights, axis=2)

    if np.any(zero_mask):
        hit_r, hit_c, hit_p = np.where(zero_mask)
        idw[hit_r, hit_c] = elevs[hit_p]

    return _finalize_grid(idw, south, west, north, east, filename, source_format)


def parse_csv_dem(text: str, filename: str = "survey.csv") -> dict[str, Any]:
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
    return _rasterize_scattered_points(pts, filename, "csv")


def parse_geojson_dem(data: dict[str, Any], filename: str = "survey.geojson") -> dict[str, Any]:
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        raise ValueError("GeoJSON must be a FeatureCollection")
    pts: list[tuple[float, float, float]] = []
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
        raw_elev = next(
            (props[k] for k in ("elevation_m", "elevation", "elev_m", "elev", "z") if k in props),
            coords[2] if len(coords) >= 3 else None,
        )
        if raw_elev is None:
            continue
        elev = float(raw_elev)
        if math.isfinite(lat) and math.isfinite(lng) and math.isfinite(elev):
            pts.append((lat, lng, elev))
    return _rasterize_scattered_points(pts, filename, "geojson")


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


async def sample_elevations(
    points: list[tuple[float, float]],
    project_id: int | None = None,
) -> dict:
    """points: list of (lat, lng). Queries project Drone DEM first, then open-elevation."""
    results: list[float | None] = [None] * len(points)
    dem_hits = 0

    if project_id is not None:
        dem = load_project_dem(project_id)
        if dem is not None:
            for idx, (lat, lng) in enumerate(points):
                sampled = bilinear_sample_dem(dem, lat, lng)
                if sampled is not None:
                    results[idx] = round(sampled, 3)
                    dem_hits += 1

    if dem_hits == len(points) and len(points) > 0:
        return {"elevations_m": results, "provider": "drone-dem", "assumed": False}

    missing_indices = [i for i, val in enumerate(results) if val is None]
    missing_points = [points[i] for i in missing_indices]

    try:
        locations = [{"latitude": lat, "longitude": lng} for lat, lng in missing_points]
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(OPEN_ELEVATION_URL, json={"locations": locations})
            resp.raise_for_status()
            api_results = resp.json()["results"]
        for idx, item in zip(missing_indices, api_results):
            results[idx] = item["elevation"]
        provider = "drone-dem+open-elevation" if dem_hits > 0 else "open-elevation"
        return {"elevations_m": results, "provider": provider, "assumed": False}
    except Exception:
        if dem_hits > 0:
            logger.warning("Elevation API unavailable for out-of-bounds points; returning partial Drone DEM")
            return {"elevations_m": results, "provider": "drone-dem", "assumed": False}
        logger.warning("Elevation API unavailable; elevations are unknown")
        return {"elevations_m": [None] * len(points), "provider": "NONE", "assumed": True}
