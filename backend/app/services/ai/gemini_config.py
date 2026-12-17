"""Authoritative normalized Google AI Studio (Gemini) settings. Credentials never appear in repr."""
from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import dotenv_values
from app.core.config import settings, REPO_DIR, BACKEND_DIR

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_explicit_env_sources: dict[str, Path] = {}


def normalize_key(value) -> str:
    value = str(value or "").strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    if any(c.isspace() for c in value):
        raise ValueError("API key contains internal whitespace; correct the source")
    return value


def normalize_base(value) -> str:
    value = str(value or DEFAULT_BASE_URL).strip().rstrip("/")
    base = urlsplit(value)
    if base.scheme != "https" or not base.hostname or base.username or base.password or base.query or base.fragment:
        raise ValueError("Gemini base must be an HTTPS URL without credentials, query, or fragment")
    if base.path not in ("", "/v1beta", "/v1"):
        raise ValueError("Gemini base path must be empty, /v1beta, or /v1")
    return value if base.path else value + "/v1beta"


@dataclass(frozen=True)
class GeminiConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: float = 60

    def url(self, endpoint: str) -> str:
        if endpoint == "models":
            return f"{self.base_url}/models"
        if endpoint.startswith("models/") and (
            endpoint.endswith(":generateContent")
            or endpoint.endswith(":streamGenerateContent")
            or endpoint.endswith(":streamGenerateContent?alt=sse")
        ):
            return f"{self.base_url}/{endpoint}"
        raise ValueError("Unsupported Gemini endpoint")

    def headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.api_key}


def resolve_api_key() -> str:
    primary = normalize_key(getattr(settings, "GEMINI_API_KEY", ""))
    if primary:
        return primary
    return normalize_key(getattr(settings, "GOOGLE_AI_STUDIO_API_KEY", ""))


def resolve(*, model=None, timeout=None) -> GeminiConfig:
    resolved_timeout = settings.GEMINI_TIMEOUT_SECONDS if timeout is None else float(timeout)
    if not 0 < resolved_timeout <= 600:
        raise ValueError("Gemini timeout must be between zero and 600 seconds")
    raw_model = settings.GEMINI_CHAT_MODEL if model is None else model
    name = str(raw_model or "").strip()
    if name.startswith("models/"):
        name = name[len("models/"):]
    if len(name) > 200 or any(c.isspace() or not c.isprintable() for c in name):
        raise ValueError("Invalid model identifier")
    return GeminiConfig(
        normalize_base(settings.GEMINI_BASE_URL),
        name,
        resolve_api_key(),
        resolved_timeout,
    )


def use_env_file(path) -> None:
    """Explicit diagnostic override; normal app env precedence remains intact."""
    path = Path(path)
    if not path.is_file():
        raise ValueError("Env file does not exist")
    values = dotenv_values(path, interpolate=False)
    float_fields = {"GEMINI_TIMEOUT_SECONDS", "GEMINI_PRIMARY_COMPLETION_TIMEOUT_SECONDS"}
    tracked = (
        "GEMINI_API_KEY",
        "GOOGLE_AI_STUDIO_API_KEY",
        "GEMINI_BASE_URL",
        "GEMINI_CHAT_MODEL",
        "GEMINI_FAST_MODEL",
        "GEMINI_PRIMARY_MODEL",
        "GEMINI_TIMEOUT_SECONDS",
        "GEMINI_PRIMARY_COMPLETION_TIMEOUT_SECONDS",
    )
    for name in tracked:
        if name in values:
            raw = values[name]
            setattr(settings, name, float(raw) if name in float_fields else (raw or ""))
            _explicit_env_sources[name] = path.resolve()


def safe_loading_diagnostics() -> dict:
    root = dotenv_values(REPO_DIR / ".env", interpolate=False) if (REPO_DIR / ".env").exists() else {}
    backend = dotenv_values(BACKEND_DIR / ".env", interpolate=False) if (BACKEND_DIR / ".env").exists() else {}
    primary_key = str(getattr(settings, "GEMINI_API_KEY", "") or "")
    alias_key = str(getattr(settings, "GOOGLE_AI_STUDIO_API_KEY", "") or "")
    active_key_field = "GEMINI_API_KEY" if primary_key.strip() else "GOOGLE_AI_STUDIO_API_KEY"
    effective = primary_key if primary_key.strip() else alias_key
    root_key = (root.get("GEMINI_API_KEY") or "").strip() or (root.get("GOOGLE_AI_STUDIO_API_KEY") or "").strip()
    try:
        config = resolve()
        base = urlsplit(config.base_url)
        normalized = True
    except ValueError:
        config = None
        base = urlsplit("")
        normalized = False

    def source(name: str) -> str:
        value = getattr(settings, name)
        explicit = _explicit_env_sources.get(name)
        if explicit and explicit.is_file() and dotenv_values(explicit, interpolate=False).get(name) == value:
            return "explicit env file: " + str(explicit)
        if name in ("GEMINI_API_KEY", "GOOGLE_AI_STUDIO_API_KEY") and settings.ENVIRONMENT.lower() == "development":
            for label, values in [("backend .env", backend), ("repository .env", root)]:
                if values.get(name) and values[name] == value:
                    return label
        if os.environ.get(name) == value and name in os.environ:
            return "process environment"
        for label, values in [("backend .env", backend), ("repository .env", root)]:
            if name in values and values[name] == value:
                return label
        if value == settings.__class__.model_fields[name].default:
            return "settings default"
        return "programmatic override"

    return {
        "keyConfigured": bool(effective.strip()),
        "keyLength": len(effective),
        "keyField": active_key_field if effective.strip() else None,
        "processKeyPresent": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_AI_STUDIO_API_KEY")),
        "keySource": source(active_key_field),
        "primaryModelSource": source("GEMINI_PRIMARY_MODEL"),
        "baseSource": source("GEMINI_BASE_URL"),
        "baseUrl": config.base_url if normalized and config else None,
        "primaryModel": settings.GEMINI_PRIMARY_MODEL.strip() or settings.GEMINI_CHAT_MODEL.strip(),
        "repoEnvExists": (REPO_DIR / ".env").exists(),
        "backendEnvExists": (BACKEND_DIR / ".env").exists(),
        "repoKeyMatchesEffective": bool(root_key) and root_key == effective.strip(),
        "normalizationValid": normalized,
        "baseHost": base.hostname,
        "basePath": base.path,
        "precedence": "explicit override > local development file credential (GEMINI_API_KEY -> GOOGLE_AI_STUDIO_API_KEY) > process env > repository .env > defaults; production uses process env first",
    }
