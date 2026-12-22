"""System / infrastructure status for admin and settings UI."""

from fastapi import APIRouter

from app.core.config import settings
from app.core.disclaimer import DISCLAIMER
from app.core.request_context import REQUEST_ID_HEADER
from app.core.sentry import sentry_enabled
from app.db.session import IS_POSTGRES
from app.services import jobs, storage
from app.services.ai.ollama_client import check_ollama_available
from app.services.ai.providers import active_provider, normalize_ai_provider
from app.core.production import production_readiness

router = APIRouter(prefix="/api/system", tags=["system"])


def _redis_available() -> bool:
    return jobs._get_redis() is not None


def _storage_mode() -> str:
    return "s3" if storage._get_s3() is not None else "local"


async def _ai_provider_status() -> dict:
    configured = normalize_ai_provider()
    ollama = await check_ollama_available()

    active = active_provider(ollama)

    return {
        "configured_provider": configured,
        "active_provider": active,
        "mock_mode": active == "mock",
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "anthropic_configured": bool(settings.ANTHROPIC_API_KEY),
        "gemini_configured": bool(settings.effective_gemini_api_key),
        "gemini_implemented": True,
        "gemini_models": {
            "chat": settings.GEMINI_CHAT_MODEL,
            "fast": settings.GEMINI_FAST_MODEL,
            "primary": settings.GEMINI_PRIMARY_MODEL,
        },
        "gemini_base_url": settings.GEMINI_BASE_URL,
        "ollama": {
            "primary": configured == "ollama",
            "base_url": settings.OLLAMA_BASE_URL,
            "model": settings.OLLAMA_MODEL,
            "available": ollama["available"],
            "model_ready": ollama.get("configured_model_ready", False),
            "installed_models": ollama.get("models", []),
        },
    }


def _map_provider_status() -> dict:
    return {
        "google_maps_configured": bool(settings.GOOGLE_MAPS_API_KEY),
        "google_geocoding_configured": bool(settings.effective_google_maps_server_api_key),
        "google_geocoding_enabled": bool(getattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False)),
        "osm_provider_mode": getattr(settings, "GEOCODE_OSM_PROVIDER_MODE", "public_nominatim"),
        "mapbox_configured": bool(settings.MAPBOX_TOKEN),
        "cesium_ion_configured": bool(settings.CESIUM_ION_READ_TOKEN),
        "osm_fallback": True,
    }


@router.get("/status")
async def system_status():
    from app.core.infrastructure import dependency_status
    dependencies = dependency_status()
    postgis = dependencies["database"]["postgis"]
    ai = await _ai_provider_status()
    ai["assistant"] = dependencies["ai"]
    return {
        "database_type": dependencies["database"]["backend"],
        "dependencies": dependencies,
        "postgis_available": postgis,
        "database_mode_label": "Full survey mode (PostGIS)" if postgis else "Limited GIS mode (SQLite)" if dependencies["database"]["backend"]=="sqlite" else "PostGIS unavailable",
        "redis_available": dependencies["redis"]["status"]=="AVAILABLE",
        "job_store": "redis" if dependencies["redis"]["status"]=="AVAILABLE" else "in_memory",
        "storage_mode": dependencies["storage"]["mode"],
        "survey_mode_available": postgis,
        "ai": ai,
        "maps": _map_provider_status(),
        "observability": {
            "structured_request_logging": True,
            "request_id_header": REQUEST_ID_HEADER,
            "sentry_enabled": sentry_enabled(),
            "sentry_configured": bool(settings.SENTRY_DSN),
        },
        "production": production_readiness(dependencies),
        "disclaimer": DISCLAIMER,
    }
