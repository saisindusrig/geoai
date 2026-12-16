"""OpenStreetMap Overpass adapter: fetch roads and buildings near a bbox.

Falls back to a deterministic mock dataset when Overpass is unreachable, so
site analysis always works offline.
"""

import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_OVERPASS_API = "https://overpass-api.de/api/interpreter"
OVERPASS_URL = _DEFAULT_OVERPASS_API
OVERPASS_URLS: tuple[str, ...] = (
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    _DEFAULT_OVERPASS_API,
    "https://overpass.kumi.systems/api/interpreter",
)
_OSM_CACHE: dict[tuple[float, float, float, float], tuple[float, dict]] = {}
LIVE_OSM_TTL_SECONDS = 86400
DEGRADED_OSM_TTL_SECONDS = 60
_MIRROR_COOLDOWN_UNTIL: dict[str, float] = {}
_MIRROR_COOLDOWN_S = 45.0
_NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"


def _with_cache_metadata(result: dict, source: str, *, fallback_reason: str | None = None) -> dict:
    now = datetime.now(timezone.utc)
    degraded = bool(result.get("mock") or result.get("partialReason") or fallback_reason)
    ttl = DEGRADED_OSM_TTL_SECONDS if degraded else LIVE_OSM_TTL_SECONDS
    digest = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {**result, "cache": {
        "snapshot_hash": digest, "schema_version": 1, "created_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=ttl)).isoformat(), "source": source,
        "degraded": degraded, "fallback_reason": fallback_reason or result.get("partialReason"),
    }}


def _overpass_query(bbox: tuple[float, float, float, float]) -> str:
    # bbox = (south, west, north, east) — use indexed key filters instead of PCRE regex scans
    s, w, n, e = bbox
    return f"""
    [out:json][timeout:8];
    (
      way["highway"]({s},{w},{n},{e});
      way["railway"]({s},{w},{n},{e});
      way["building"]({s},{w},{n},{e});
      way["waterway"]({s},{w},{n},{e});
      way["power"]({s},{w},{n},{e});
      node["natural"="tree"]({s},{w},{n},{e});
      node["highway"="bus_stop"]({s},{w},{n},{e});
      node["amenity"]({s},{w},{n},{e});
      way["natural"]({s},{w},{n},{e});
      way["landuse"]({s},{w},{n},{e});
      way["leisure"]({s},{w},{n},{e});
    );
    out geom;
    """


def _ways_to_geojson(elements: list[dict]) -> dict:
    """Convert Overpass `out geom` ways and POIs/trees into a GeoJSON FeatureCollection."""
    features = []
    for el in elements:
        tags = el.get("tags", {})
        if el.get("type") == "node" and "lon" in el and "lat" in el:
            if tags.get("natural") == "tree":
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [el["lon"], el["lat"]]},
                        "properties": {
                            "category": "tree",
                            "name": tags.get("name", ""),
                            "natural": "tree",
                            "osm_id": el.get("id"),
                        },
                    }
                )
            elif tags.get("highway") == "bus_stop" or tags.get("amenity"):
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [el["lon"], el["lat"]]},
                        "properties": {
                            "category": "transit" if tags.get("highway") == "bus_stop" or tags.get("amenity") == "bus_station" else "amenity",
                            "name": tags.get("name", ""),
                            "highway": tags.get("highway", ""),
                            "amenity": tags.get("amenity", ""),
                            "osm_id": el.get("id"),
                        },
                    }
                )
            continue
        if el.get("type") != "way" or "geometry" not in el:
            continue
        coords = [[pt["lon"], pt["lat"]] for pt in el["geometry"]]
        if len(coords) < 2:
            continue
        is_closed = len(coords) >= 4 and coords[0] == coords[-1]
        if "building" in tags and is_closed:
            geometry = {"type": "Polygon", "coordinates": [coords]}
            category = "building"
        elif "railway" in tags:
            geometry = {"type": "LineString", "coordinates": coords}
            category = "railway"
        elif "highway" in tags:
            geometry = {"type": "LineString", "coordinates": coords}
            category = "road"
        elif "waterway" in tags:
            geometry = {"type": "LineString", "coordinates": coords}
            category = "waterway"
        elif "power" in tags:
            geometry = {"type": "Polygon", "coordinates": [coords]} if is_closed else {"type": "LineString", "coordinates": coords}
            category = "utility"
        elif tags.get("natural") in ("wood", "tree_row", "water") or "landuse" in tags or "leisure" in tags:
            geometry = {"type": "Polygon", "coordinates": [coords]} if is_closed else {"type": "LineString", "coordinates": coords}
            if tags.get("natural") == "water":
                category = "waterway"
            elif tags.get("natural") in ("wood", "tree_row") or tags.get("landuse") in ("forest", "park", "grass", "meadow") or tags.get("leisure") in ("park", "garden", "pitch", "stadium"):
                category = "green_cover"
            else:
                category = "landuse"
        else:
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": {
                    "category": category,
                    "name": tags.get("name", ""),
                    "highway": tags.get("highway", ""),
                    "railway": tags.get("railway", ""),
                    "lanes": tags.get("lanes", ""),
                    "oneway": tags.get("oneway", ""),
                    "maxspeed": tags.get("maxspeed", ""),
                    "sidewalk": tags.get("sidewalk", ""),
                    "building": tags.get("building", ""),
                    "building_levels": tags.get("building:levels", ""),
                    "height": tags.get("height", ""),
                    "waterway": tags.get("waterway", ""),
                    "power": tags.get("power", ""),
                    "amenity": tags.get("amenity", ""),
                    "natural": tags.get("natural", ""),
                    "landuse": tags.get("landuse", ""),
                    "leisure": tags.get("leisure", ""),
                    "osm_id": el.get("id"),
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _mock_osm_data(bbox: tuple[float, float, float, float]) -> dict:
    s, w, n, e = bbox
    mid_lat, mid_lng = (s + n) / 2, (w + e) / 2
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[w, mid_lat], [e, mid_lat]]},
                "properties": {"category": "road", "name": "Mock Main Road", "highway": "secondary", "osm_id": -1},
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [mid_lng, mid_lat],
                        [mid_lng + 0.0005, mid_lat],
                        [mid_lng + 0.0005, mid_lat + 0.0005],
                        [mid_lng, mid_lat + 0.0005],
                        [mid_lng, mid_lat],
                    ]],
                },
                "properties": {"category": "building", "name": "Mock Building", "building": "yes", "osm_id": -2},
            },
        ],
        "mock": True,
    }


def _core_overpass_query(bbox: tuple[float, float, float, float]) -> str:
    """Fast indexed-only Overpass fallback query without heavy regex scans."""
    s, w, n, e = bbox
    return f"""
    [out:json][timeout:10];
    (
      way["highway"]({s},{w},{n},{e});
      way["building"]({s},{w},{n},{e});
      way["waterway"]({s},{w},{n},{e});
      way["railway"]({s},{w},{n},{e});
      node["natural"="tree"]({s},{w},{n},{e});
    );
    out geom;
    """


async def _nominatim_road_fallback(
    client: httpx.AsyncClient,
    bbox: tuple[float, float, float, float],
) -> dict | None:
    """Fast 1-shot OSM Nominatim vector road lookup around bbox center when Overpass mirrors fail."""
    s, w, n, e = bbox
    lat = (s + n) / 2.0
    lng = (w + e) / 2.0
    try:
        resp = await client.get(
            _NOMINATIM_URL,
            params={
                "lat": f"{lat:.6f}",
                "lon": f"{lng:.6f}",
                "format": "geojson",
                "polygon_geojson": "1",
                "zoom": "17",
                "addressdetails": "1",
            },
            timeout=6.0,
        )
        resp.raise_for_status()
        feats = (resp.json() or {}).get("features") or []
        if not feats:
            return None
        road_feats = []
        for f in feats:
            geom = f.get("geometry") or {}
            props = f.get("properties") or {}
            addr = props.get("address") or {}
            if geom.get("type") in ("LineString", "MultiLineString", "Polygon"):
                hw = str(props.get("type") or props.get("addresstype") or "road")
                road_feats.append(
                    {
                        "type": "Feature",
                        "geometry": geom,
                        "properties": {
                            "category": "road",
                            "name": props.get("name") or addr.get("road") or "Mapped street",
                            "highway": hw if hw not in ("yes", "road") else "residential",
                            "suburb": addr.get("suburb") or addr.get("neighbourhood") or "",
                            "city": addr.get("city") or addr.get("town") or "",
                            "osm_id": props.get("osm_id"),
                        },
                    }
                )
        if road_feats:
            return {
                "type": "FeatureCollection",
                "features": road_feats,
                "mock": False,
                "partialReason": "Overpass mirrors timed out; primary street frontage resolved via OSM Nominatim (neighbor buildings/trees/utilities require manual/viewport review).",
            }
    except Exception:
        return None
    return None


async def fetch_osm_features(bbox: tuple[float, float, float, float]) -> dict:
    use_cache = not bool(os.environ.get("PYTEST_CURRENT_TEST"))
    cache_key = tuple(round(float(v), 4) for v in bbox)
    if use_cache and cache_key in _OSM_CACHE:
        ts, cached = _OSM_CACHE[cache_key]
        ttl = DEGRADED_OSM_TTL_SECONDS if cached["cache"]["degraded"] else LIVE_OSM_TTL_SECONDS
        if (time.monotonic() - ts) < ttl:
            return cached

    queries = [_core_overpass_query(bbox)] if use_cache else [_overpass_query(bbox), _core_overpass_query(bbox)]
    env_url = os.environ.get("OVERPASS_URL")
    candidates: list[str] = []
    for u in ([env_url] if env_url else []) + (
        [OVERPASS_URL] if OVERPASS_URL != _DEFAULT_OVERPASS_API else []
    ) + list(OVERPASS_URLS):
        if u and u not in candidates:
            candidates.append(u)

    headers = {"User-Agent": "StruvoCivil-SiteIntelligence/1.0"}
    last_err: str | None = None
    now_mono = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=7.0, headers=headers) as client:
            for query in queries:
                for url in candidates:
                    if use_cache and _MIRROR_COOLDOWN_UNTIL.get(url, 0.0) > now_mono:
                        continue
                    try:
                        resp = await client.post(url, data={"data": query})
                        resp.raise_for_status()
                        payload = resp.json()
                        if not isinstance(payload, dict) or payload.get("error"):
                            last_err = str((payload or {}).get("error") or "invalid payload")[:120]
                            logger.warning("Overpass error from %s: %s", url, last_err)
                            if use_cache:
                                _MIRROR_COOLDOWN_UNTIL[url] = time.monotonic() + _MIRROR_COOLDOWN_S
                            continue
                        elements = payload.get("elements")
                        if not isinstance(elements, list):
                            last_err = "missing elements list"
                            continue
                        if not elements and payload.get("remark"):
                            last_err = str(payload.get("remark"))[:120]
                            logger.warning("Overpass empty with remark from %s: %s", url, last_err)
                            continue
                        result = _with_cache_metadata(_ways_to_geojson(elements), "openstreetmap_overpass")
                        if use_cache:
                            if len(_OSM_CACHE) >= 64:
                                _OSM_CACHE.clear()
                            _OSM_CACHE[cache_key] = (time.monotonic(), result)
                        return result
                    except Exception as exc:
                        last_err = f"{type(exc).__name__}: {str(exc)[:100]}"
                        logger.warning("Overpass endpoint %s failed (%s)", url, last_err)
                        if use_cache:
                            _MIRROR_COOLDOWN_UNTIL[url] = time.monotonic() + _MIRROR_COOLDOWN_S
                        continue
            if use_cache:
                nom = await _nominatim_road_fallback(client, bbox)
                if nom is not None:
                    nom = _with_cache_metadata(nom, "openstreetmap_nominatim", fallback_reason="Overpass unavailable.")
                    if len(_OSM_CACHE) >= 64:
                        _OSM_CACHE.clear()
                    _OSM_CACHE[cache_key] = (time.monotonic(), nom)
                    return nom
    except Exception as exc:
        last_err = f"{type(exc).__name__}: {str(exc)[:100]}"
    logger.warning("All Overpass mirrors unavailable (%s), returning mock OSM data", last_err)
    fallback = _with_cache_metadata(_mock_osm_data(bbox), "synthetic_osm", fallback_reason="Overpass unavailable.")
    if use_cache:
        _OSM_CACHE[cache_key] = (time.monotonic(), fallback)
    return fallback
