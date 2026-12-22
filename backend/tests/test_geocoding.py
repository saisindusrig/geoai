"""Tests for provider-aware geocoding v4, retention, quotas, pacing, and zero fake fallbacks."""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.core.startup_security import StartupSecurityError, enforce_startup
from app.services import rate_limit
from app.services.geospatial import geocoding


@pytest.fixture(autouse=True)
def _reset_geocoding_state(monkeypatch):
    geocoding._mem_cache.clear()
    geocoding._inflight.clear()
    geocoding._nominatim_next_allowed_mono = 0.0
    geocoding._nominatim_cooldown_until_epoch = 0.0
    rate_limit._memory_buckets.clear()
    monkeypatch.setattr(geocoding.jobs, "_get_redis", lambda: None)
    monkeypatch.setattr(rate_limit.jobs, "_get_redis", lambda: None)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_DAILY_LIMIT", 500)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_CACHE_TTL_SECONDS", 86400)
    monkeypatch.setattr(settings, "MAPBOX_TOKEN", "")
    monkeypatch.setattr(settings, "GEOCODE_OSM_PROVIDER_MODE", "public_nominatim")
    monkeypatch.setattr(settings, "GEOCODE_OSM_BASE_URL", "https://nominatim.openstreetmap.org/search")
    monkeypatch.setattr(settings, "GEOCODE_OSM_API_KEY", "")
    monkeypatch.setattr(settings, "NOMINATIM_CACHE_TTL_SECONDS", 604800)
    monkeypatch.setattr(settings, "NOMINATIM_MIN_INTERVAL_SECONDS", 0.0)


def _mock_response(status_code: int, payload, headers: dict | None = None):
    return SimpleNamespace(
        status_code=status_code,
        headers=headers or {},
        json=lambda: payload,
    )


@pytest.mark.parametrize("reason, expected", [
    ("API_KEY_IP_ADDRESS_BLOCKED", "google_http_403_api_key_ip_address_blocked"),
    ("BILLING_DISABLED", "google_http_403_billing_disabled"),
    ("ACCESS_DENIED", "google_http_403_access_denied"),
    ("untrusted detail", "google_http_403"),
])
def test_google_forbidden_exposes_only_known_reasons(monkeypatch, reason, expected):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "synthetic")
    denied = _mock_response(403, {"error": {"status": "PERMISSION_DENIED",
        "message": "private", "details": [{"reason": reason}]}})
    with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=denied)), patch.object(
        geocoding, "_osm_geocode", new=AsyncMock(return_value=([], False))
    ):
        result = asyncio.run(geocoding.geocode("Pune", map_context="google"))
    assert result["fallback_reason"] == expected


def test_google_v4_header_auth_encoding_clamp_and_strict_key_separation(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "browser-key-must-never-be-used")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "")

    called_urls: list[str] = []

    async def fake_get(self, url, **kwargs):
        called_urls.append(url)
        return _mock_response(200, [{"display_name": "MG Road OSM", "lat": "12.975", "lon": "77.606", "class": "highway", "type": "primary", "place_id": 42}])

    with patch("httpx.AsyncClient.get", new=fake_get):
        res = asyncio.run(geocoding.geocode("12/3 MG Road, Bengaluru", map_context="google"))
    # Browser key alone must NOT trigger Google Geocoding API v4.
    assert all("geocode.googleapis.com" not in u for u in called_urls)
    assert res["provider_used"] == "nominatim"
    assert res["fallback_used"] is True
    assert res["fallback_reason"] == "google_server_key_missing"

    # Now enable server key and exceed 30-day TTL to confirm hard clamp.
    geocoding._mem_cache.clear()
    geocoding._nominatim_next_allowed_mono = 0.0
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "secret-server-key")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_CACHE_TTL_SECONDS", 99 * 24 * 3600)
    captured = {}

    async def fake_google_get(self, url, **kwargs):
        captured["url"] = url
        captured["headers"] = kwargs.get("headers") or {}
        captured["params"] = kwargs.get("params") or {}
        return _mock_response(
            200,
            {
                "results": [
                    {
                        "formattedAddress": "12/3 MG Road, Bengaluru",
                        "placeId": "ChIJ_test",
                        "granularity": "ROOFTOP",
                        "location": {"latitude": 12.9756, "longitude": 77.6066},
                    },
                    {
                        "formattedAddress": "Bad NaN row",
                        "location": {"latitude": math.nan, "longitude": 77.6},
                    },
                    {
                        "formattedAddress": "Out of range",
                        "location": {"latitude": 120.0, "longitude": 77.6},
                    },
                ]
            },
        )

    with patch("httpx.AsyncClient.get", new=fake_google_get):
        res = asyncio.run(geocoding.geocode("12/3 MG Road, Bengaluru", map_context="google"))

    assert res["status"] == "OK"
    assert res["provider_used"] == "google"
    assert res["fallback_used"] is False
    assert "secret-server-key" not in captured["url"]
    assert "12%2F3%20MG%20Road" in captured["url"]
    assert captured["headers"]["X-Goog-Api-Key"] == "secret-server-key"
    assert "results.placeId" in captured["headers"]["X-Goog-FieldMask"]
    assert len(res["results"]) == 1
    assert res["results"][0]["persistable"] == "place_id_only"
    assert res["results"][0]["source_type"] == "SITE_DATA"
    assert res["results"][0]["readiness"] == "PRELIMINARY"
    assert res["results"][0]["accuracy_label"] == "ROOFTOP"
    assert geocoding._google_cache_ttl() == 30 * 24 * 3600


def test_provider_aware_routing_blocks_cross_provider_calls(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "srv-key")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "MAPBOX_TOKEN", "mb-token")

    urls: list[str] = []

    async def fake_get(self, url, **kwargs):
        urls.append(url)
        if "mapbox.com" in url:
            return _mock_response(
                200,
                {
                    "features": [
                        {"id": "mb1", "place_name": "Mapbox Place", "center": [77.6, 12.97], "place_type": ["address"]}
                    ]
                },
            )
        return _mock_response(200, [{"display_name": "OSM Place", "lat": "12.97", "lon": "77.6", "class": "place", "type": "city"}])

    with patch("httpx.AsyncClient.get", new=fake_get):
        osm_res = asyncio.run(geocoding.geocode("Bengaluru", map_context="osm"))
        assert osm_res["provider_used"] == "nominatim"
        assert all("googleapis.com" not in u and "mapbox.com" not in u for u in urls)

        urls.clear()
        mb_res = asyncio.run(geocoding.geocode("Bengaluru", map_context="mapbox"))
        assert mb_res["provider_used"] == "mapbox"
        assert mb_res["results"][0]["persistable"] is False
        assert mb_res["results"][0]["cache_expires_at"] is None
        assert all("googleapis.com" not in u for u in urls)

        # Sequential Mapbox Temporary lookup must NOT be cached (hits upstream again).
        asyncio.run(geocoding.geocode("Bengaluru", map_context="mapbox"))
        assert sum("mapbox.com" in u for u in urls) == 2


def test_mapbox_singleflight_coalesces_concurrent_identical_requests(monkeypatch):
    monkeypatch.setattr(settings, "MAPBOX_TOKEN", "mb-token")
    calls = 0

    async def slow_mb(self, url, **kwargs):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return _mock_response(
            200,
            {"features": [{"id": "mb1", "place_name": "Coalesced Place", "center": [77.6, 12.97], "place_type": ["place"]}]},
        )

    async def run():
        with patch("httpx.AsyncClient.get", new=slow_mb):
            return await asyncio.gather(
                geocoding.geocode("Chennai", map_context="mapbox"),
                geocoding.geocode("  chennai ", map_context="mapbox"),
            )

    r1, r2 = asyncio.run(run())
    assert calls == 1
    assert r1["results"][0]["name"] == "Coalesced Place"
    assert r2["results"][0]["name"] == "Coalesced Place"


def test_production_quota_backend_unavailable_fails_closed_to_osm(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "srv-key")
    monkeypatch.setattr(rate_limit.jobs, "_get_redis", lambda: None)

    urls: list[str] = []

    async def fake_get(self, url, **kwargs):
        urls.append(url)
        return _mock_response(200, [{"display_name": "OSM Fallback", "lat": "19.076", "lon": "72.877", "class": "place", "type": "city"}])

    with patch("httpx.AsyncClient.get", new=fake_get):
        res = asyncio.run(geocoding.geocode("Mumbai", map_context="google"))

    assert all("googleapis.com" not in u for u in urls)
    assert res["provider_used"] == "nominatim"
    assert res["fallback_used"] is True
    assert res["fallback_reason"] == "quota_service_unavailable"


def test_no_fake_bengaluru_when_all_providers_fail(monkeypatch):
    async def fail_get(self, url, **kwargs):
        return _mock_response(503, {}, headers={"Retry-After": "12"})

    with patch("httpx.AsyncClient.get", new=fail_get):
        res = asyncio.run(geocoding.geocode("Nonexistent City", map_context="osm"))

    assert res["status"] == "UNAVAILABLE"
    assert res["results"] == []
    assert res["provider_used"] is None
    assert "Bengaluru" not in str(res)
    assert "12.9716" not in str(res)
    # Cooldown prevents hammering public Nominatim immediately.
    assert geocoding._nominatim_in_cooldown() > 0


def test_public_nominatim_forces_minimum_interval_and_custom_user_agent(monkeypatch):
    # Even if misconfigured to 0.0 and commercial_osm mode, public host MUST force >= 1.05s.
    monkeypatch.setattr(settings, "GEOCODE_OSM_PROVIDER_MODE", "commercial_osm")
    monkeypatch.setattr(settings, "GEOCODE_OSM_BASE_URL", "https://nominatim.openstreetmap.org/search")
    monkeypatch.setattr(settings, "NOMINATIM_MIN_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(settings, "NOMINATIM_USER_AGENT", "StruvoCivil-Test/1.0 (ops@example.com)")
    assert geocoding._effective_osm_min_interval(settings.GEOCODE_OSM_BASE_URL) >= 1.05

    captured_ua = {}
    sleeps: list[float] = []
    # Simulate back-to-back requests independent of HTTP client setup time.
    # Replace only the geocoder's clock, leaving asyncio's real clock intact.
    monkeypatch.setattr(geocoding, "time", SimpleNamespace(time=lambda: 1000.0, monotonic=lambda: 100.0))

    async def fake_sleep(secs):
        sleeps.append(secs)

    async def fake_get(self, url, **kwargs):
        captured_ua["ua"] = (kwargs.get("headers") or {}).get("User-Agent")
        return _mock_response(200, [{"display_name": "Pune", "lat": "18.52", "lon": "73.85"}])

    with (
        patch("httpx.AsyncClient.get", new=fake_get),
        patch("app.services.geospatial.geocoding.asyncio.sleep", new=AsyncMock(side_effect=fake_sleep)),
    ):
        asyncio.run(geocoding.geocode("Pune", map_context="osm"))
        asyncio.run(geocoding.geocode("Jaipur", map_context="osm"))

    assert captured_ua["ua"] == "StruvoCivil-Test/1.0 (ops@example.com)"
    assert any(s >= 0.9 for s in sleeps)


def test_startup_security_rejects_server_geocode_keys_in_synthetic_mode(tmp_path):
    run = tmp_path / "synthetic_0123456789abcdef"
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    synth_root = repo / ".local-development" / run.name
    fake_cfg = SimpleNamespace(
        LOCAL_SYNTHETIC_DATA_ROOT=str(synth_root),
        ENVIRONMENT="development",
        DATABASE_URL=f"sqlite:///{(synth_root / 'application.sqlite').as_posix()}",
        LOCAL_STORAGE_DIR=str(synth_root / "private-files"),
        ASSISTANT_HISTORY_DB=str(synth_root / "assistant.sqlite"),
        AUTH_REQUIRE_JWT=True,
        FIREBASE_AUTH_ENABLED=False,
        LOCAL_FIREBASE_EMULATOR=False,
        LOCAL_POSTGRES_MIGRATION=False,
        USE_ARQ_WORKER=False,
        GEOAI_OFFLINE_PLATFORM_DEMO=False,
        ASSISTANT_INFERENCE_APPROVED=False,
        ENGINEERING_AI_BUDGET_APPROVED=False,
        APP_SECRET="x" * 40,
        GOOGLE_MAPS_SERVER_API_KEY="must-be-rejected",
        GEOCODE_OSM_API_KEY="",
    )
    with pytest.raises(StartupSecurityError):
        enforce_startup(fake_cfg)
