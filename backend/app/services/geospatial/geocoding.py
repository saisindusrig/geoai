"""Provider-aware geocoding adapters with ToS, retention, cost, and rate-limit guards.

Routing rules by active rendered map context:
- ``map_context="google"``: Google Geocoding API v4 (only when enabled + server key +
  quota OK) -> configurable OSM geocoder -> explicit UNAVAILABLE (never Mapbox).
- ``map_context="mapbox"``: Mapbox Temporary Geocoding (TTL=0, never cached) ->
  configurable OSM geocoder -> explicit UNAVAILABLE (never Google).
- ``map_context="osm"`` (default): configurable OSM geocoder only -> UNAVAILABLE.

No mock or fake Bengaluru coordinates are ever returned when lookups fail.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote, urlsplit

import httpx

from app.core.config import settings
from app.services import jobs
from app.services.rate_limit import consume_daily_quota

logger = logging.getLogger(__name__)

MapContext = Literal["osm", "mapbox", "google"]

DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PUBLIC_NOMINATIM_HOST = "nominatim.openstreetmap.org"
PUBLIC_NOMINATIM_MIN_INTERVAL_S = 1.05
GOOGLE_MAX_CACHE_TTL_S = 30 * 24 * 3600  # 30 consecutive calendar days cap
MAX_RESULTS = 5
MAX_MEM_CACHE_ENTRIES = 256
MAX_COOLDOWN_S = 60.0

_GOOGLE_FIELD_MASK = "results.placeId,results.formattedAddress,results.location,results.granularity"

# Process-local singleflight, cache, cooldown, and Nominatim pacing state.
_inflight: dict[tuple[str, str], asyncio.Future[dict[str, Any]]] = {}
_inflight_lock = asyncio.Lock()
_mem_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_nominatim_lock = asyncio.Lock()
_nominatim_next_allowed_mono = 0.0
_nominatim_cooldown_until_epoch = 0.0

_REDIS_SLOT_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local interval_ms = tonumber(ARGV[2])
local cur = tonumber(redis.call('GET', key) or '0')
local scheduled = now_ms
if cur > now_ms then
  scheduled = cur
end
local next_ms = scheduled + interval_ms
redis.call('SET', key, tostring(next_ms), 'PX', math.max(interval_ms * 4, 10000))
return scheduled - now_ms
"""


def _normalize_query(query: str) -> str:
    return re.sub(r"\s+", " ", (query or "").strip()).lower()


def _valid_coords(lat: Any, lng: Any) -> tuple[float, float] | None:
    if isinstance(lat, bool) or isinstance(lng, bool):
        return None
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None
    return lat_f, lng_f


def _iso_after(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _google_cache_ttl() -> int:
    raw = int(getattr(settings, "GOOGLE_MAPS_CACHE_TTL_SECONDS", 86400) or 0)
    return min(max(0, raw), GOOGLE_MAX_CACHE_TTL_S)


def _nominatim_cache_ttl() -> int:
    return max(0, int(getattr(settings, "NOMINATIM_CACHE_TTL_SECONDS", 604800) or 0))


def _is_public_nominatim(base_url: str) -> bool:
    host = (urlsplit(base_url or DEFAULT_NOMINATIM_URL).hostname or "").lower()
    return host == PUBLIC_NOMINATIM_HOST


def _effective_osm_min_interval(base_url: str) -> float:
    configured = float(getattr(settings, "NOMINATIM_MIN_INTERVAL_SECONDS", PUBLIC_NOMINATIM_MIN_INTERVAL_S) or 0.0)
    if _is_public_nominatim(base_url):
        return max(PUBLIC_NOMINATIM_MIN_INTERVAL_S, configured)
    return max(0.0, configured)


def _cache_key(provider: str, norm_query: str) -> str:
    lang = (getattr(settings, "GOOGLE_MAPS_GEOCODE_LANGUAGE", "en") or "en").strip().lower()
    return f"geo:cache:v2:{provider}:{lang}:{norm_query}"


def _read_cache(key: str) -> dict[str, Any] | None:
    try:
        r = jobs._get_redis()
        if r is not None:
            raw = r.get(key)
            if raw:
                return json.loads(raw)
    except Exception:
        logger.debug("Redis geocode cache read failed for key prefix")

    entry = _mem_cache.get(key)
    if entry is not None:
        expires_at, payload = entry
        if time.time() < expires_at:
            return payload
        _mem_cache.pop(key, None)
    return None


def _write_cache(key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    try:
        r = jobs._get_redis()
        if r is not None:
            r.setex(key, ttl_seconds, json.dumps(payload))
    except Exception:
        logger.debug("Redis geocode cache write failed for key prefix")

    if len(_mem_cache) >= MAX_MEM_CACHE_ENTRIES:
        oldest_key = min(_mem_cache, key=lambda k: _mem_cache[k][0])
        _mem_cache.pop(oldest_key, None)
    _mem_cache[key] = (time.time() + ttl_seconds, payload)


def _nominatim_in_cooldown() -> float:
    now = time.time()
    remaining = max(0.0, _nominatim_cooldown_until_epoch - now)
    try:
        r = jobs._get_redis()
        if r is not None:
            ttl = r.ttl("geo:nominatim:cooldown")
            if isinstance(ttl, int) and ttl > 0:
                remaining = max(remaining, float(ttl))
    except Exception:
        pass
    return remaining


def _set_nominatim_cooldown(retry_after_header: str | None, default_s: float = 15.0) -> None:
    global _nominatim_cooldown_until_epoch
    delay = default_s
    if retry_after_header:
        try:
            delay = float(retry_after_header.strip())
        except ValueError:
            delay = default_s
    delay = max(1.0, min(MAX_COOLDOWN_S, delay))
    _nominatim_cooldown_until_epoch = max(_nominatim_cooldown_until_epoch, time.time() + delay)
    try:
        r = jobs._get_redis()
        if r is not None:
            r.setex("geo:nominatim:cooldown", int(math.ceil(delay)), "1")
    except Exception:
        pass


async def _wait_for_nominatim_slot(min_interval_s: float) -> None:
    """Enforce global pacing (>= 1.05s on public Nominatim) across workers and tasks."""
    global _nominatim_next_allowed_mono
    if min_interval_s <= 0:
        return

    interval_ms = int(math.ceil(min_interval_s * 1000))
    distributed_wait_s: float | None = None
    try:
        r = jobs._get_redis()
        if r is not None:
            now_ms = int(time.time() * 1000)
            wait_ms = r.eval(_REDIS_SLOT_LUA, 1, "geo:nominatim:next_slot", now_ms, interval_ms)
            distributed_wait_s = max(0.0, float(wait_ms) / 1000.0)
    except Exception:
        distributed_wait_s = None

    if distributed_wait_s is not None:
        if distributed_wait_s > 0:
            await asyncio.sleep(distributed_wait_s)
        return

    async with _nominatim_lock:
        now = time.monotonic()
        wait_s = _nominatim_next_allowed_mono - now
        if wait_s > 0:
            await asyncio.sleep(wait_s)
            now = time.monotonic()
        _nominatim_next_allowed_mono = now + min_interval_s


def _response_envelope(
    *,
    results: list[dict[str, Any]],
    map_context: MapContext,
    provider_used: str | None,
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    cached: bool = False,
    message: str | None = None,
    status: Literal["OK", "ZERO_RESULTS", "UNAVAILABLE"] | None = None,
) -> dict[str, Any]:
    resolved_status = status or ("OK" if results else "ZERO_RESULTS")
    return {
        "results": results,
        "status": resolved_status,
        "map_context": map_context,
        "provider_used": provider_used,
        "osm_provider_mode": getattr(settings, "GEOCODE_OSM_PROVIDER_MODE", "public_nominatim"),
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "cached": cached,
        "message": message,
    }


def _unavailable_envelope(
    map_context: MapContext,
    fallback_reason: str | None,
    *,
    fallback_used: bool = False,
) -> dict[str, Any]:
    return _response_envelope(
        results=[],
        status="UNAVAILABLE",
        map_context=map_context,
        provider_used=None,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        cached=False,
        message=(
            "Location search is currently unavailable. Please retry in a moment, "
            "use the current map center, or enter latitude, longitude directly."
        ),
    )


async def _google_geocode(query: str) -> tuple[list[dict[str, Any]], bool, int]:
    """Query Google Geocoding API v4 via header-only auth.

    Returns (results, cache_hit, effective_ttl_s).
    """
    norm_q = _normalize_query(query)
    ttl_s = _google_cache_ttl()
    key = _cache_key("google", norm_q)
    if ttl_s > 0:
        cached = _read_cache(key)
        if cached is not None:
            return list(cached.get("results") or []), True, ttl_s

    allowed, _, quota_reason = consume_daily_quota(
        "geocode.google",
        int(getattr(settings, "GOOGLE_MAPS_GEOCODE_DAILY_LIMIT", 500)),
    )
    if not allowed:
        raise RuntimeError(quota_reason or "quota_exceeded")

    api_key = settings.effective_google_maps_server_api_key
    encoded_q = quote(query.strip(), safe="")
    url = f"https://geocode.googleapis.com/v4/geocode/address/{encoded_q}"
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": _GOOGLE_FIELD_MASK,
    }
    params = {"languageCode": (getattr(settings, "GOOGLE_MAPS_GEOCODE_LANGUAGE", "en") or "en").strip()}

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(url, headers=headers, params=params)
        if resp.status_code >= 400:
            err_status = ""
            details = []
            try:
                body = resp.json()
                error = body.get("error") or {}
                details = error.get("details") or []
                if error.get("status") in ("PERMISSION_DENIED", "INVALID_ARGUMENT", "RESOURCE_EXHAUSTED", "UNAUTHENTICATED"):
                    err_status = error["status"]
            except Exception:
                err_status = ""
            logger.warning(
                "Google Geocoding API v4 returned HTTP %s%s",
                resp.status_code,
                f" ({err_status})" if err_status else "",
            )
            # Only propagate recognized Google ErrorInfo codes, never raw messages or metadata.
            if resp.status_code == 403 and isinstance(details, list):
                for item in details:
                    reason = item.get("reason") if isinstance(item, dict) else None
                    if reason in (
                        "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED",
                        "API_KEY_SERVICE_BLOCKED", "SERVICE_DISABLED", "BILLING_DISABLED",
                        "CONSUMER_INVALID", "API_KEY_INVALID", "API_KEY_BLOCKED", "ACCESS_DENIED",
                    ):
                        raise RuntimeError(f"google_http_403_{reason.lower()}")
            raise RuntimeError(f"google_http_{resp.status_code}")
        payload = resp.json()

    raw_results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(raw_results, list):
        raise RuntimeError("google_invalid_payload")

    expires_at = _iso_after(ttl_s) if ttl_s > 0 else None
    out: list[dict[str, Any]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        name = str(item.get("formattedAddress") or "").strip()
        loc = item.get("location") or {}
        coords = _valid_coords(loc.get("latitude"), loc.get("longitude"))
        if not name or coords is None:
            continue
        lat, lng = coords
        granularity = item.get("granularity")
        out.append(
            {
                "name": name,
                "lat": lat,
                "lng": lng,
                "provider": "google",
                "source_type": "SITE_DATA",
                "readiness": "PRELIMINARY",
                "accuracy_label": str(granularity) if granularity else None,
                "granularity": str(granularity) if granularity else None,
                "place_id": str(item["placeId"]) if item.get("placeId") else None,
                "persistable": "place_id_only",
                "cache_expires_at": expires_at,
                "attribution": "Google",
            }
        )
        if len(out) >= MAX_RESULTS:
            break

    if ttl_s > 0:
        _write_cache(key, {"results": out, "cached_at": datetime.now(timezone.utc).isoformat()}, ttl_s)
    return out, False, ttl_s


async def _mapbox_geocode(query: str) -> list[dict[str, Any]]:
    """Mapbox Temporary Geocoding (permanent=false).

    Strictly TTL=0: results are never cached or persisted.
    """
    encoded_q = quote(query.strip(), safe="")
    url = f"https://api.mapbox.com/geocoding/v5/mapbox.places/{encoded_q}.json"
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            url,
            params={
                "access_token": settings.MAPBOX_TOKEN,
                "limit": MAX_RESULTS,
                "permanent": "false",
            },
        )
        if resp.status_code >= 400:
            logger.warning("Mapbox geocoding returned HTTP %s", resp.status_code)
            raise RuntimeError(f"mapbox_http_{resp.status_code}")
        payload = resp.json()

    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        raise RuntimeError("mapbox_invalid_payload")

    out: list[dict[str, Any]] = []
    for f in features:
        if not isinstance(f, dict):
            continue
        name = str(f.get("place_name") or "").strip()
        center = f.get("center") or []
        if not name or len(center) < 2:
            continue
        coords = _valid_coords(center[1], center[0])
        if coords is None:
            continue
        lat, lng = coords
        place_types = f.get("place_type") or []
        accuracy = str(place_types[0]) if place_types else None
        out.append(
            {
                "name": name,
                "lat": lat,
                "lng": lng,
                "provider": "mapbox",
                "source_type": "SITE_DATA",
                "readiness": "PRELIMINARY",
                "accuracy_label": accuracy,
                "granularity": accuracy,
                "place_id": str(f["id"]) if f.get("id") else None,
                "persistable": False,
                "cache_expires_at": None,
                "attribution": "© Mapbox © OpenStreetMap",
            }
        )
        if len(out) >= MAX_RESULTS:
            break
    return out


async def _osm_geocode(query: str) -> tuple[list[dict[str, Any]], bool]:
    """Configurable OSM / Nominatim geocoder (public, self-hosted, or commercial).

    Strictly enforces >= 1.05s global pacing when targeting public
    ``nominatim.openstreetmap.org`` and caches responses to spare donated servers.
    """
    base_url = (getattr(settings, "GEOCODE_OSM_BASE_URL", DEFAULT_NOMINATIM_URL) or DEFAULT_NOMINATIM_URL).strip()
    norm_q = _normalize_query(query)
    ttl_s = _nominatim_cache_ttl()
    key = _cache_key("nominatim", norm_q)
    if ttl_s > 0:
        cached = _read_cache(key)
        if cached is not None:
            return list(cached.get("results") or []), True

    if _is_public_nominatim(base_url):
        cooldown = _nominatim_in_cooldown()
        if cooldown > 0:
            raise RuntimeError("nominatim_cooldown")

    await _wait_for_nominatim_slot(_effective_osm_min_interval(base_url))

    user_agent = (getattr(settings, "NOMINATIM_USER_AGENT", "") or "StruvoCivil/1.0 (https://struvocivil.com)").strip()
    headers = {"User-Agent": user_agent}
    params: dict[str, Any] = {"q": query.strip(), "format": "json", "limit": MAX_RESULTS}

    osm_mode = (getattr(settings, "GEOCODE_OSM_PROVIDER_MODE", "public_nominatim") or "public_nominatim").strip()
    osm_api_key = (getattr(settings, "GEOCODE_OSM_API_KEY", "") or "").strip()
    if osm_mode == "commercial_osm" and osm_api_key:
        headers["Authorization"] = f"Bearer {osm_api_key}"

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(base_url, params=params, headers=headers)
        if resp.status_code in (429, 503):
            if _is_public_nominatim(base_url):
                _set_nominatim_cooldown(resp.headers.get("Retry-After"))
            logger.warning("OSM geocoder returned HTTP %s", resp.status_code)
            raise RuntimeError(f"nominatim_http_{resp.status_code}")
        if resp.status_code >= 400:
            logger.warning("OSM geocoder returned HTTP %s", resp.status_code)
            raise RuntimeError(f"nominatim_http_{resp.status_code}")
        payload = resp.json()

    if not isinstance(payload, list):
        raise RuntimeError("nominatim_invalid_payload")

    expires_at = _iso_after(ttl_s) if ttl_s > 0 else None
    out: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = str(item.get("display_name") or "").strip()
        coords = _valid_coords(item.get("lat"), item.get("lon"))
        if not name or coords is None:
            continue
        lat, lng = coords
        osm_class = str(item.get("class") or "").strip()
        osm_type = str(item.get("type") or "").strip()
        accuracy = "/".join(p for p in (osm_class, osm_type) if p) or None
        out.append(
            {
                "name": name,
                "lat": lat,
                "lng": lng,
                "provider": "nominatim",
                "source_type": "SITE_DATA",
                "readiness": "PRELIMINARY",
                "accuracy_label": accuracy,
                "granularity": accuracy,
                "place_id": str(item["place_id"]) if item.get("place_id") is not None else None,
                "persistable": True,
                "cache_expires_at": expires_at,
                "attribution": "© OpenStreetMap contributors (ODbL)",
            }
        )
        if len(out) >= MAX_RESULTS:
            break

    if ttl_s > 0:
        _write_cache(key, {"results": out, "cached_at": datetime.now(timezone.utc).isoformat()}, ttl_s)
    return out, False


async def _run_geocode(query: str, map_context: MapContext) -> dict[str, Any]:
    fallback_used = False
    fallback_reason: str | None = None

    if map_context == "google":
        enabled = bool(getattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False))
        server_key = settings.effective_google_maps_server_api_key
        if not enabled:
            fallback_used = True
            fallback_reason = "google_geocode_disabled"
        elif not server_key:
            fallback_used = True
            fallback_reason = "google_server_key_missing"
        else:
            try:
                results, is_cached, _ = await _google_geocode(query)
                return _response_envelope(
                    results=results,
                    map_context=map_context,
                    provider_used="google",
                    fallback_used=False,
                    cached=is_cached,
                )
            except Exception as exc:
                fallback_used = True
                fallback_reason = str(exc)[:64] or "google_geocode_failed"
                logger.warning("Google Geocoding v4 failed (%s); falling back to OSM geocoder", fallback_reason)

    elif map_context == "mapbox":
        if not (settings.MAPBOX_TOKEN or "").strip():
            fallback_used = True
            fallback_reason = "mapbox_token_missing"
        else:
            try:
                results = await _mapbox_geocode(query)
                return _response_envelope(
                    results=results,
                    map_context=map_context,
                    provider_used="mapbox",
                    fallback_used=False,
                    cached=False,
                )
            except Exception as exc:
                fallback_used = True
                fallback_reason = str(exc)[:64] or "mapbox_geocode_failed"
                logger.warning("Mapbox geocoding failed (%s); falling back to OSM geocoder", fallback_reason)

    # All map contexts may legally fall back to OSM/Nominatim with © OSM attribution.
    try:
        results, is_cached = await _osm_geocode(query)
        return _response_envelope(
            results=results,
            map_context=map_context,
            provider_used="nominatim",
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            cached=is_cached,
        )
    except Exception as exc:
        osm_err = str(exc)[:64] or "nominatim_unavailable"
        combined_reason = f"{fallback_reason};{osm_err}" if fallback_reason else osm_err
        logger.warning("OSM geocoder unavailable (%s); returning explicit UNAVAILABLE (no mock fallback)", osm_err)
        return _unavailable_envelope(map_context, combined_reason, fallback_used=fallback_used)


async def geocode(query: str, *, map_context: MapContext = "osm") -> dict[str, Any]:
    """Resolve a place query strictly for ``map_context`` with singleflight dedup."""
    if map_context not in ("osm", "mapbox", "google"):
        raise ValueError(f"Unsupported map_context: {map_context!r}")
    norm_q = _normalize_query(query)
    if len(norm_q) < 2:
        return _response_envelope(
            results=[],
            status="ZERO_RESULTS",
            map_context=map_context,
            provider_used=None,
            message="Enter at least two characters or latitude, longitude.",
        )

    flight_key = (map_context, norm_q)
    async with _inflight_lock:
        existing = _inflight.get(flight_key)
        if existing is not None:
            is_owner = False
            fut = existing
        else:
            loop = asyncio.get_running_loop()
            fut = loop.create_future()
            _inflight[flight_key] = fut
            is_owner = True

    if not is_owner:
        return await asyncio.shield(fut)

    try:
        response = await _run_geocode(query.strip(), map_context)
        if not fut.done():
            fut.set_result(response)
        return response
    except Exception as exc:
        if not fut.done():
            fut.set_exception(exc)
        raise
    finally:
        async with _inflight_lock:
            if _inflight.get(flight_key) is fut:
                _inflight.pop(flight_key, None)
