"""CORS origin configuration for API ↔ frontend (local, Netlify, custom domains)."""

from __future__ import annotations

from app.core.config import settings
from app.core.startup_security import is_secure_environment

_LOCAL_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:3500",
    "http://127.0.0.1:3500",
)

# Netlify production + preview deploys (e.g. flourishing-mochi-432285.netlify.app).
_NETLIFY_ORIGIN_REGEX = r"https://[\w-]+(?:--[\w-]+)?\.netlify\.app"


def build_cors_origins() -> list[str]:
    origins: set[str] = set() if is_secure_environment(settings.ENVIRONMENT) else set(_LOCAL_ORIGINS)
    if settings.NEXT_PUBLIC_APP_URL:
        origins.add(settings.NEXT_PUBLIC_APP_URL.rstrip("/"))
    for raw in settings.CORS_ALLOWED_ORIGINS.split(","):
        value = raw.strip().rstrip("/")
        if value:
            origins.add(value)
    return sorted(origins)


def build_cors_origin_regex() -> str | None:
    if settings.CORS_ALLOW_NETLIFY and not is_secure_environment(settings.ENVIRONMENT):
        return _NETLIFY_ORIGIN_REGEX
    return None
