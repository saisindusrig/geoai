from pathlib import Path
import os

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import ValidationError
from app.core.startup_security import (
    StartupSecurityError, check_environment_sources, check_protected_process_environment, environment_name,
    enforce_startup, is_secure_environment,
    local_process_environment,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    def __init__(self, **values):
        # Pydantic constructs DotEnvSettingsSource *before* source selection.
        # Disable that constructor's file reads before calling BaseSettings.
        selected = check_environment_sources(values, dict(os.environ))
        if (selected is not None and is_secure_environment(selected)) or values.get('LOCAL_SYNTHETIC_DATA_ROOT') or os.environ.get('LOCAL_SYNTHETIC_DATA_ROOT'):
            check_protected_process_environment(local_process_environment(values,dict(os.environ)))
            values['_env_file'] = None
            values['_secrets_dir'] = None
        super().__init__(**values)

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
        selected = check_environment_sources(init_settings(), dict(os.environ))
        if (selected is not None and is_secure_environment(selected)) or init_settings().get('LOCAL_SYNTHETIC_DATA_ROOT') or os.environ.get('LOCAL_SYNTHETIC_DATA_ROOT'):
            # Protected runtimes never evaluate normal dotenv or file secrets.
            # All protected prerequisites must be supplied explicitly.
            return init_settings, env_settings
        file_environment = dotenv_settings().get('ENVIRONMENT')
        if file_environment is not None:
            if is_secure_environment(file_environment):
                raise StartupSecurityError('ENVIRONMENT_EXPLICIT_REQUIRED: staging/production must be selected before dotenv loading.')
            if selected is not None and environment_name(file_environment) != selected:
                raise StartupSecurityError('ENVIRONMENT_CONFLICT: remove conflicting dotenv environment selector.')
        def local_gemini_credential():
            # Local .env is the credential authority. Deployment environments
            # retain standard process-env precedence; other settings are untouched.
            env_values = env_settings()
            file_values = dotenv_settings()
            environment = init_settings().get("ENVIRONMENT", env_values.get("ENVIRONMENT", file_values.get("ENVIRONMENT", "development")))
            if str(environment).lower() != "development":
                return {}
            result = {}
            for key in ("GEMINI_API_KEY", "GOOGLE_AI_STUDIO_API_KEY"):
                val = file_values.get(key)
                if val and str(val).strip():
                    result[key] = val
            return result
        return init_settings, local_gemini_credential, env_settings, dotenv_settings, file_secret_settings

    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = "postgresql+psycopg2://geoai:geoai@localhost:5432/geoai"
    # Opt-in main-PC development namespace; never a production admission flag.
    LOCAL_SYNTHETIC_DATA_ROOT: str = ""
    LOCAL_POSTGRES_MIGRATION: bool = False
    LOCAL_FIREBASE_EMULATOR: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    S3_ENDPOINT: str = ""
    S3_BUCKET: str = "geoai-files"
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    S3_REGION: str = ""
    # Public API URL for /files/ links (defaults to RENDER_EXTERNAL_URL on Render).
    PUBLIC_API_URL: str = ""

    GOOGLE_MAPS_API_KEY: str = ""
    # Backend-only Geocoding API v4 key (IP + Geocoding API restricted; never exposed to browser).
    GOOGLE_MAPS_SERVER_API_KEY: str = ""
    GOOGLE_MAPS_GEOCODE_ENABLED: bool = False
    GOOGLE_MAPS_GEOCODE_LANGUAGE: str = "en"
    GOOGLE_MAPS_GEOCODE_DAILY_LIMIT: int = 500
    # Hard-clamped to <= 2592000s (30 calendar days) in geocoding.py per Google terms.
    GOOGLE_MAPS_CACHE_TTL_SECONDS: int = 86400

    # OSM geocoder (public Nominatim for dev/low volume; self-hosted or commercial for prod scale).
    GEOCODE_OSM_PROVIDER_MODE: str = "public_nominatim"
    GEOCODE_OSM_BASE_URL: str = "https://nominatim.openstreetmap.org/search"
    GEOCODE_OSM_API_KEY: str = ""
    NOMINATIM_USER_AGENT: str = "StruvoCivil/1.0 (https://struvocivil.com)"
    NOMINATIM_CACHE_TTL_SECONDS: int = 604800
    NOMINATIM_MIN_INTERVAL_SECONDS: float = 1.05
    CESIUM_ION_TOKEN: str = ""
    # Browser runtime receives only this explicitly restricted read credential.
    CESIUM_ION_READ_TOKEN: str = ""
    CESIUM_ION_WRITE_TOKEN: str = ""
    MAPBOX_TOKEN: str = ""

    # AI — AI_PROVIDER selects primary: gemini | ollama | openai | anthropic | mock (auto)
    AI_PROVIDER: str = "mock"
    AI_ALLOW_CLOUD_FALLBACK: bool = False
    AI_PLANNER_ATTEMPTS: int = 2
    OPENAI_PLANNER_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_PLANNER_MODEL: str = "claude-sonnet-4-20250514"
    # Operator supplied upper-bound prices per million tokens. Zero disables dispatch.
    OPENAI_PLANNER_INPUT_USD: float = 0
    OPENAI_PLANNER_OUTPUT_USD: float = 0
    ANTHROPIC_PLANNER_INPUT_USD: float = 0
    ANTHROPIC_PLANNER_OUTPUT_USD: float = 0
    # Explicit local template mode; never overrides a production provider.
    GEOAI_OFFLINE_PLATFORM_DEMO: bool = False
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # Google AI Studio (Gemini) - building assistant, concept planner, and main cloud provider.
    GEMINI_API_KEY: str = ""
    GOOGLE_AI_STUDIO_API_KEY: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_TIMEOUT_SECONDS: float = 60
    GEMINI_PRIMARY_COMPLETION_TIMEOUT_SECONDS: float = 120
    GEMINI_CHAT_MODEL: str = "gemini-2.5-flash"
    GEMINI_FAST_MODEL: str = "gemini-2.5-flash"
    GEMINI_PRIMARY_MODEL: str = "gemini-2.5-pro"
    ENGINEERING_AI_MODE: str = "mock"
    ENGINEERING_AI_BUDGET_APPROVED: bool = False
    ENGINEERING_AI_BUDGET_USD: float = 0
    GEMINI_ENFORCE_AGENT_BUDGET: bool = False
    GEMINI_LOCAL_UNLIMITED: bool = False
    # Site-wide assistant is opt-in; UI/model text cannot authorize spending.

    @property
    def effective_gemini_api_key(self) -> str:
        return (self.GEMINI_API_KEY or "").strip() or (self.GOOGLE_AI_STUDIO_API_KEY or "").strip()

    @property
    def effective_google_maps_server_api_key(self) -> str:
        return (self.GOOGLE_MAPS_SERVER_API_KEY or "").strip()

    @property
    def is_gemini_local_unlimited(self) -> bool:
        return bool(self.GEMINI_LOCAL_UNLIMITED and str(self.ENVIRONMENT).lower() == "development")
    ASSISTANT_INFERENCE_APPROVED: bool = False
    # Separate specialist opt-in; never enables inference or an allowance alone.
    SPECIALIST_AI_ENABLED: bool = False
    ASSISTANT_BUDGET_USD: float = 0
    ASSISTANT_DAILY_REQUESTS: int = 100
    ASSISTANT_DAILY_TOKENS: int = 1000000
    ASSISTANT_HISTORY_DB: str = str(BACKEND_DIR / "assistant-history.db")
    ASSISTANT_DRAFT_GATEWAY_ENABLED: bool = True
    ASSISTANT_PRE_PROJECT_TTL_DAYS: int = 30
    ASSISTANT_DRAFT_STAGING_TTL_HOURS: int = 24
    ARTIFACT_OUTBOX_RECONCILE_INTERVAL_SECONDS: float = 15.0
    ARTIFACT_OUTBOX_LOCK_TTL_SECONDS: int = 120
    STANDARDS_OFFLINE_ONLY: bool = False
    STANDARDS_CACHE_TTL_SECONDS: int = 86400
    ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED: bool = False

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2"
    OLLAMA_TIMEOUT_SECONDS: int = 120

    APP_SECRET: str = "dev-secret-change-me"
    AUTH_REQUIRE_JWT: bool = False
    # Opt-in only. Firebase mode never falls back to legacy JWT or mock identity.
    FIREBASE_AUTH_ENABLED: bool = False
    FIREBASE_PROJECT_ID: str = ""
    # Certificate remains the existing default. ADC is reserved and fail-closed
    # until a separately reviewed workload identity source can be pinned.
    FIREBASE_AUTH_CREDENTIAL_MODE: str = "certificate"
    FIREBASE_AUTH_CREDENTIALS_FILE: str = ""
    # Opt-in open sign-up for verified Firebase accounts (disabled by default).
    FIREBASE_ALLOW_AUTO_PROVISION: bool = False
    # Gate 2Q: prepared, opt-in managed source; independent startup gates remain.
    FIREBASE_MANAGED_ENABLED: bool = False
    FIREBASE_MANAGED_SERVICE_ACCOUNT: str = ""
    FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT: str = ""
    FIREBASE_MANAGED_SERVICE: str = ""
    ACCESS_TOKEN_TTL_SECONDS: int = 3600
    DEV_MOCK_USER_ROLE: str = "admin"
    ENVIRONMENT: str = "development"
    NEXT_PUBLIC_APP_URL: str = "http://localhost:3001"
    # Comma-separated extra browser origins (custom domains, staging URLs).
    CORS_ALLOWED_ORIGINS: str = ""
    # Allow https://*.netlify.app (production + preview deploys).
    CORS_ALLOW_NETLIFY: bool = False

    GENERATION_JOB_TIMEOUT_SECONDS: int = 300

    USAGE_LIMITS_ENABLED: bool = True
    RATE_LIMITING_ENABLED: bool = True
    # When true and Redis is available, design jobs enqueue to the Arq worker.
    USE_ARQ_WORKER: bool = False

    SENTRY_DSN: str = ""
    SENTRY_ENVIRONMENT: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    LOCAL_STORAGE_DIR: str = str(BACKEND_DIR / "storage")
    # Explicit local opt-in only; protected environments always require private
    # generated publication. This flag never qualifies storage or startup.
    PRIVATE_GENERATED_FILES_ENABLED: bool = False
    # Protected-environment proposals only; these do not qualify infrastructure.
    SECURE_DATA_ROOT: str = ""
    SECURE_DATA_NAMESPACE: str = ""
    SECURE_STORAGE_BACKEND: str = ""
    SECURE_STORAGE_BUCKET: str = ""
    # Explicit opt-in for Cloud Run staging with Cloud SQL + GCS (Memorystore skipped).
    STAGING_CLOUD_RUN_ADMISSION: bool = False

    # Open-source 2D CAD process-isolated adapters (BYO optional; never auto-installed).
    CADCRAFT_CLI_PATH: str = ""
    CADCRAFT_PINNED_VERSION_SPEC: str = ">=0.18,<1.0"
    FREECAD_CMD_PATH: str = ""
    FREECAD_GUI_PATH: str = ""
    LIBRECAD_PATH: str = ""
    QCAD_CMD_PATH: str = ""
    QCAD_PRO_LICENSED: bool = False
    CAD_2D_SUBPROCESS_TIMEOUT_S: int = 45
    CAD_2D_MAX_OUTPUT_BYTES: int = 52_428_800
    CAD_2D_ENABLE_XVFB_WRAP: bool = True
    CAD_2D_JOURNAL_SNAPSHOT_INTERVAL: int = 50


try:
    settings = Settings()
except ValidationError:
    raise StartupSecurityError('SETTINGS_INVALID: review configuration field types; values are withheld.') from None
enforce_startup(settings)  # Before database engines, directory creation or SDK imports.
