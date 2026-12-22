from app.core.config import settings
from app.services.geospatial.tiles import get_map_runtime_config, get_tile_providers


def test_only_explicit_read_key_reaches_browser(monkeypatch):
    monkeypatch.setattr(settings, "CESIUM_ION_TOKEN", "legacy-possibly-write")
    monkeypatch.setattr(settings, "CESIUM_ION_WRITE_TOKEN", "server-write")
    monkeypatch.setattr(settings, "CESIUM_ION_READ_TOKEN", "")
    assert get_map_runtime_config()["cesium_ion_token"] is None
    assert get_tile_providers()["cesium_ion_available"] is False
    monkeypatch.setattr(settings, "CESIUM_ION_READ_TOKEN", "restricted-read")
    assert get_map_runtime_config()["cesium_ion_token"] == "restricted-read"
    assert "server-write" not in str(get_map_runtime_config())


def test_google_server_and_osm_keys_never_reach_browser(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "browser-tiles-key")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "secret-server-geocode-key")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "GEOCODE_OSM_API_KEY", "secret-osm-commercial-key")

    runtime = get_map_runtime_config()
    assert runtime["google_maps_api_key"] == "browser-tiles-key"
    assert "secret-server-geocode-key" not in str(runtime)
    assert "secret-osm-commercial-key" not in str(runtime)

    providers = get_tile_providers()
    assert providers["google_3d_tiles_available"] is True
    assert providers["google_geocoding_available"] is True

    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False)
    assert get_tile_providers()["google_geocoding_available"] is False

    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "")
    assert get_tile_providers()["google_geocoding_available"] is False
