"""Tests for explicit Cloud Run staging admission rule."""

from pathlib import Path
import tempfile

import pytest

from app.core.config import Settings
from app.core.startup_security import StartupSecurityError, enforce_startup


def _staging_kwargs(**overrides):
    root = Path(tempfile.gettempdir()) / "struvocivil_staging"
    base = {
        "ENVIRONMENT": "staging",
        "STAGING_CLOUD_RUN_ADMISSION": True,
        "DATABASE_URL": "postgresql+psycopg2://struvocivil_app:secret@/struvocivil?host=/cloudsql/struvocivil-918c9:asia-south1:struvocivil-staging-db",
        "REDIS_URL": "",
        "USE_ARQ_WORKER": False,
        "RATE_LIMITING_ENABLED": True,
        "AUTH_REQUIRE_JWT": True,
        "FIREBASE_AUTH_ENABLED": False,
        "APP_SECRET": "a-very-strong-staging-secret-key-at-least-32-chars",
        "NEXT_PUBLIC_APP_URL": "https://struvocivil-918c9.web.app",
        "SECURE_DATA_ROOT": str(root),
        "SECURE_DATA_NAMESPACE": "struvocivil_staging",
        "LOCAL_STORAGE_DIR": str(root / "files"),
        "ASSISTANT_HISTORY_DB": str(root / "assistant.sqlite"),
        "SECURE_STORAGE_BACKEND": "gcs",
        "SECURE_STORAGE_BUCKET": "struvocivil-staging-files-asia-south1",
    }
    base.update(overrides)
    return base


def test_staging_cloud_run_admission_passes(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(**_staging_kwargs())
    enforce_startup(cfg)


def test_staging_without_admission_flag_fails_closed(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(**_staging_kwargs(STAGING_CLOUD_RUN_ADMISSION=False))
    with pytest.raises(StartupSecurityError):
        enforce_startup(cfg)


def test_production_never_admitted_by_staging_flag(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(**_staging_kwargs(ENVIRONMENT="production"))
    with pytest.raises(StartupSecurityError):
        enforce_startup(cfg)
