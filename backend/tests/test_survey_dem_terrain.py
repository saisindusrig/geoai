"""Tests for custom Drone DEM parsing, bilinear interpolation, and terrain.sample_elevations."""

from __future__ import annotations

import asyncio
import struct
import numpy as np
import pytest

from app.services.geospatial import terrain


@pytest.fixture
def isolated_dem_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(terrain.settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    return tmp_path


def test_bilinear_sample_dem_corners_and_center():
    dem = {
        "bounds": {"south": 12.0, "west": 77.0, "north": 13.0, "east": 78.0},
        "rows": 2,
        "cols": 2,
        "grid": [
            [100.0, 200.0],  # north row: (west=100, east=200)
            [300.0, 400.0],  # south row: (west=300, east=400)
        ],
    }

    # Exact corners
    assert terrain.bilinear_sample_dem(dem, 13.0, 77.0) == pytest.approx(100.0)
    assert terrain.bilinear_sample_dem(dem, 13.0, 78.0) == pytest.approx(200.0)
    assert terrain.bilinear_sample_dem(dem, 12.0, 77.0) == pytest.approx(300.0)
    assert terrain.bilinear_sample_dem(dem, 12.0, 78.0) == pytest.approx(400.0)

    # Exact center -> average of 100, 200, 300, 400 = 250
    assert terrain.bilinear_sample_dem(dem, 12.5, 77.5) == pytest.approx(250.0)

    # Quarter point (lat=12.75 => dy=0.25, lng=77.25 => dx=0.25)
    # (0.75*0.75*100) + (0.75*0.25*200) + (0.25*0.75*300) + (0.25*0.25*400)
    # = 56.25 + 37.5 + 56.25 + 25 = 175.0
    assert terrain.bilinear_sample_dem(dem, 12.75, 77.25) == pytest.approx(175.0)

    # Out of bounds
    assert terrain.bilinear_sample_dem(dem, 13.5, 77.5) is None
    assert terrain.bilinear_sample_dem(dem, 12.5, 76.5) is None


def test_sample_elevations_uses_project_drone_dem_first(isolated_dem_storage):
    csv_text = "\n".join([
        "lat,lng,elevation_m",
        "12.9700,77.5900,910.0",
        "12.9700,77.5920,912.0",
        "12.9720,77.5900,914.0",
        "12.9720,77.5920,916.0",
    ])
    dem = terrain.parse_csv_dem(csv_text, filename="drone_site.csv")
    terrain.save_project_dem(999, dem)

    res = asyncio.run(terrain.sample_elevations(
        [(12.9710, 77.5910), (12.9700, 77.5900)],
        project_id=999,
    ))
    assert res["provider"] == "drone-dem"
    assert res["assumed"] is False
    assert res["elevations_m"][0] == pytest.approx(913.0, abs=0.25)
    assert res["elevations_m"][1] == pytest.approx(910.0, abs=0.1)


def test_parse_geojson_dem_and_pure_python_geotiff():
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [77.59, 12.97]}, "properties": {"elevation_m": 900.0}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [77.60, 12.97]}, "properties": {"elevation_m": 904.0}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [77.59, 12.98]}, "properties": {"elevation_m": 902.0}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [77.60, 12.98]}, "properties": {"elevation_m": 906.0}},
        ],
    }
    dem = terrain.parse_geojson_dem(geojson, filename="points.geojson")
    assert dem["source_format"] == "geojson"
    assert dem["min_elevation_m"] == pytest.approx(900.0, abs=0.1)
    assert dem["max_elevation_m"] == pytest.approx(906.0, abs=0.1)

    # Construct a minimal uncompressed float32 little-endian GeoTIFF (2x2)
    pixels = np.array([[10.0, 20.0], [30.0, 40.0]], dtype="<f4").tobytes()
    pixel_scale = struct.pack("<3d", 0.001, 0.001, 0.0)
    tiepoint = struct.pack("<6d", 0.0, 0.0, 0.0, 77.5, 12.9, 0.0)

    # Header (8 bytes) + IFD at 8: 9 entries (2 + 9*12 + 4 = 114 bytes -> ends at 122)
    ifd_offset = 8
    data_offset = 8 + 2 + 9 * 12 + 4
    scale_offset = data_offset
    tie_offset = scale_offset + len(pixel_scale)
    pixels_offset = tie_offset + len(tiepoint)

    def entry(tag: int, ftype: int, count: int, val_bytes: bytes) -> bytes:
        return struct.pack("<HHI", tag, ftype, count) + val_bytes.ljust(4, b"\x00")[:4]

    entries = b"".join([
        entry(256, 4, 1, struct.pack("<I", 2)),              # ImageWidth
        entry(257, 4, 1, struct.pack("<I", 2)),              # ImageLength
        entry(258, 3, 1, struct.pack("<H", 32)),             # BitsPerSample
        entry(259, 3, 1, struct.pack("<H", 1)),              # Compression = None
        entry(273, 4, 1, struct.pack("<I", pixels_offset)),  # StripOffsets
        entry(279, 4, 1, struct.pack("<I", len(pixels))),    # StripByteCounts
        entry(339, 3, 1, struct.pack("<H", 3)),              # SampleFormat = float
        entry(33550, 12, 3, struct.pack("<I", scale_offset)),# ModelPixelScaleTag
        entry(33922, 12, 6, struct.pack("<I", tie_offset)),  # ModelTiepointTag
    ])
    tiff = (
        b"II"
        + struct.pack("<HI", 42, ifd_offset)
        + struct.pack("<H", 9)
        + entries
        + struct.pack("<I", 0)
        + pixel_scale
        + tiepoint
        + pixels
    )
    arr, south, west, north, east = terrain._parse_geotiff_pure_python(tiff)
    assert arr.shape == (2, 2)
    assert west == pytest.approx(77.5)
    assert north == pytest.approx(12.9)
    assert east == pytest.approx(77.502)
    assert south == pytest.approx(12.898)
    assert arr[0, 0] == pytest.approx(10.0)
    assert arr[1, 1] == pytest.approx(40.0)
