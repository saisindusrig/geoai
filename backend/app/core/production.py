"""Production readiness checks and safe status flags."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from app.core.config import settings
from app.core.startup_security import StartupSecurityError, enforce_startup, is_secure_environment, staging_cloud_run_admitted
from app.core.sentry import sentry_enabled
from app.db.session import IS_POSTGRES
from app.services import jobs, storage
from app.services.rate_limit import rate_limit_backend_available

logger = logging.getLogger(__name__)

DEV_SECRETS = frozenset({"dev-secret-change-me", "change-me-in-production"})


def _warning(code: str, message: str, *, severity: str = "warning") -> dict:
    return {"code": code, "message": message, "severity": severity}


def _is_production() -> bool:
    return is_secure_environment(settings.ENVIRONMENT)


def enforce_production_security() -> None:
    """Fail before initializing any production data with development access."""
    if not _is_production():
        return
    enforce_startup(settings)
    if not settings.AUTH_REQUIRE_JWT:
        raise RuntimeError('Production startup requires AUTH_REQUIRE_JWT=true.')
    if settings.APP_SECRET in DEV_SECRETS or len(settings.APP_SECRET.strip()) < 32:
        raise RuntimeError('Production startup requires a non-default APP_SECRET of at least 32 characters.')
    if not settings.RATE_LIMITING_ENABLED:
        raise RuntimeError('Production startup requires rate limiting.')
    if settings.CORS_ALLOW_NETLIFY:
        raise RuntimeError('Production requires explicit CORS origins; wildcard preview access is forbidden.')
    origins = [settings.NEXT_PUBLIC_APP_URL, *filter(None, (s.strip() for s in settings.CORS_ALLOWED_ORIGINS.split(',')))]
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.path not in ('', '/') or parsed.query or parsed.fragment or '*' in origin
                or parsed.hostname in ('localhost', '127.0.0.1', '::1')):
            raise RuntimeError('Production requires explicit HTTPS public origins without credentials or wildcards.')


def file_access_mode() -> str:
    if staging_cloud_run_admitted(settings):
        return "gcs_private"
    try:
        object_store = storage._get_s3()
    except StartupSecurityError:
        return "unavailable"
    if object_store is not None:
        return "s3_presigned"
    if settings.AUTH_REQUIRE_JWT:
        return "local_authenticated"
    return "local_public"


def collect_production_warnings() -> list[dict]:
    """Non-fatal warnings for dev/prod misconfiguration."""
    warnings: list[dict] = []
    is_prod = _is_production()

    if settings.APP_SECRET in DEV_SECRETS:
        warnings.append(
            _warning(
                "insecure_app_secret",
                "APP_SECRET is still a development default — set a strong secret in production.",
                severity="critical" if is_prod else "warning",
            )
        )

    if is_prod and not settings.AUTH_REQUIRE_JWT:
        warnings.append(
            _warning(
                "auth_jwt_not_required",
                "AUTH_REQUIRE_JWT must be true in production.",
                severity="critical",
            )
        )

    if is_prod and not IS_POSTGRES:
        warnings.append(
            _warning(
                "sqlite_in_production",
                "SQLite fallback is active — use PostgreSQL/PostGIS in production.",
                severity="critical",
            )
        )

    if not jobs._get_redis():
        warnings.append(
            _warning(
                "redis_unavailable",
                "Redis is unavailable — jobs run in-memory and will not survive restarts.",
                severity="warning" if not is_prod else "critical",
            )
        )

    try:
        object_store = storage._get_s3()
    except StartupSecurityError:
        object_store = None
    if object_store is None:
        warnings.append(
            _warning(
                "local_storage",
                "Object storage uses local filesystem — configure S3/MinIO for production.",
                severity="warning" if not is_prod else "critical",
            )
        )

    if not settings.GOOGLE_MAPS_API_KEY and not settings.MAPBOX_TOKEN:
        warnings.append(
            _warning(
                "map_tokens_missing",
                "No Google Maps or Mapbox token configured — map tiles may use OSM fallback only.",
            )
        )

    google_geocode_ready = bool(
        getattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False)
        and settings.effective_google_maps_server_api_key
    )
    if not google_geocode_ready and not settings.MAPBOX_TOKEN:
        warnings.append(
            _warning(
                "geocoding_key_missing",
                "No enabled Google Maps server geocoding key or Mapbox token configured — geocoding falls back to OSM.",
            )
        )

    from urllib.parse import urlsplit
    from app.core.startup_security import is_secure_environment

    osm_host = (urlsplit(getattr(settings, "GEOCODE_OSM_BASE_URL", "") or "").hostname or "").lower()
    if is_secure_environment(settings.ENVIRONMENT) and osm_host == "nominatim.openstreetmap.org":
        warnings.append(
            _warning(
                "public_nominatim_in_production",
                "Production is configured against donated public nominatim.openstreetmap.org (1 req/s max). Configure self-hosted Nominatim or a commercial OSM geocoder as usage grows.",
            )
        )

    if getattr(settings, "GOOGLE_MAPS_GEOCODE_ENABLED", False) and is_secure_environment(settings.ENVIRONMENT) and not jobs._get_redis():
        warnings.append(
            _warning(
                "google_geocode_quota_backend_missing",
                "GOOGLE_MAPS_GEOCODE_ENABLED is true without a healthy shared Redis quota backend — Google geocoding will fail closed to OSM.",
            )
        )

    if not settings.CESIUM_ION_READ_TOKEN:
        warnings.append(
            _warning(
                "cesium_ion_missing",
                "CESIUM_ION_READ_TOKEN is not set — Cesium world terrain/imagery may be limited.",
            )
        )

    return warnings


def production_readiness(dependencies=None) -> dict:
    from app.core.infrastructure import dependency_status
    dependencies = dependencies if dependencies is not None else dependency_status()
    warnings = collect_production_warnings()
    requirements = {
        "database":dependencies["database"]["status"]=="AVAILABLE" and dependencies["database"]["backend"]=="postgresql" and dependencies["database"]["schema"]=="CURRENT",
        "postgis":dependencies["database"]["postgis"],
        "redis":dependencies["redis"]["status"]=="AVAILABLE",
        "worker":dependencies["worker"]["status"]=="AVAILABLE",
        "storage":dependencies["storage"]["status"]=="AVAILABLE",
        "ai":dependencies["ai"]["status"]=="AVAILABLE",
        "cesium":dependencies["cesium"]["status"]=="CONFIGURED",
    }
    for name, ready in requirements.items():
        if not ready:
            warnings.append(_warning(f"{name}_not_ready",f"Production dependency {name} is unavailable or unverified.",severity="critical" if _is_production() else "warning"))
    critical = [w for w in warnings if w.get("severity") == "critical"]
    auth_required = settings.AUTH_REQUIRE_JWT
    ownership_enforced = auth_required
    auth_ready = auth_required or not _is_production()
    ready = all(requirements.values()) and auth_required and settings.APP_SECRET not in DEV_SECRETS and len(critical)==0
    deployment_ready = ready
    return {
        "environment": settings.ENVIRONMENT,
        "auth_required": auth_required,
        "auth_jwt_required": auth_required,
        "auth_ready": auth_ready,
        "ownership_enforced": ownership_enforced,
        "roles_enabled": True,
        "audit_enabled": True,
        "admin_routes_protected": True,
        "usage_limits_enabled": settings.USAGE_LIMITS_ENABLED,
        "rate_limiting_enabled": settings.RATE_LIMITING_ENABLED,
        "redis_rate_limit_backend": rate_limit_backend_available(),
        "use_arq_worker": settings.USE_ARQ_WORKER,
        "database_backend": "postgresql" if IS_POSTGRES else "sqlite",
        "migrations": "alembic",
        "sentry_enabled": sentry_enabled(),
        "sentry_configured": bool(settings.SENTRY_DSN),
        "file_access_mode": file_access_mode(),
        "using_dev_secret": settings.APP_SECRET in DEV_SECRETS,
        "generation_timeout_seconds": settings.GENERATION_JOB_TIMEOUT_SECONDS,
        "warnings": warnings,
        "warning_count": len(warnings),
        "critical_count": len(critical),
        "dependencies": dependencies,
        "production_ready": ready,
        "deployment_ready": deployment_ready,
    }


def log_startup_warnings() -> None:
    for w in collect_production_warnings():
        msg = f"[production] {w['code']}: {w['message']}"
        if w.get("severity") == "critical":
            logger.warning(msg)
        else:
            logger.info(msg)
