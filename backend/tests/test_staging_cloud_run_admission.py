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


def test_site_store_uses_sqlite_fallback_when_staging_cloud_run_admitted(tmp_path, monkeypatch):
    from app.services.assistant import site_store
    from app.core import config as config_mod

    nested_db = tmp_path / "nested_staging" / "assistant.sqlite"
    fake_settings = Settings(**_staging_kwargs(
        SECURE_DATA_ROOT=str(tmp_path),
        LOCAL_STORAGE_DIR=str(tmp_path / "files"),
        ASSISTANT_HISTORY_DB=str(nested_db),
    ))
    monkeypatch.setattr(site_store, "settings", fake_settings)
    monkeypatch.setattr(config_mod, "settings", fake_settings)

    snap = site_store.snapshot(7)
    assert snap["daily_requests"] == 0
    assert nested_db.exists()
    assert site_store.history(7) == []


def test_delete_project_clears_usage_and_audit_fks_under_strict_fk(tmp_path):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from app.api.routes.projects import delete_project
    from app.db.models import AuditLog, Base, DesignScenario, GeneratedFile, ModelRevision, Project, QuantityEstimate, SiteAnalysis, UsageEvent, User

    db_file = tmp_path / "fk_delete.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(conn, _rec):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        user = User(name="FK Test", email="fk@test.local", password_hash="x", role="user")
        db.add(user)
        db.flush()
        project = Project(user_id=user.id, name="FK Project", project_type="bridge")
        db.add(project)
        db.flush()
        scenario = DesignScenario(project_id=project.id, name="S1", status="completed")
        db.add(scenario)
        db.flush()
        rev = ModelRevision(project_id=project.id, design_scenario_id=scenario.id, revision_number=1, document_json={"components": []}, user_id=user.id)
        db.add(rev)
        db.flush()
        db.add(QuantityEstimate(design_scenario_id=scenario.id, model_revision_id=rev.id, concrete_m3=10.0))
        db.add(GeneratedFile(project_id=project.id, design_scenario_id=scenario.id, model_revision_id=rev.id, file_type="glb", file_url="/files/x.glb"))
        db.add(SiteAnalysis(project_id=project.id, area_sqm=100.0))
        db.add(UsageEvent(user_id=user.id, project_id=project.id, event_type="project.created", units=1))
        db.add(AuditLog(user_id=user.id, project_id=project.id, action="project.create"))
        db.commit()

        delete_project(project.id, db=db, user_id=user.id)

        assert db.get(Project, project.id) is None
        usage_row = db.query(UsageEvent).first()
        audit_row = db.query(AuditLog).first()
        assert usage_row is not None and usage_row.project_id is None
        assert audit_row is not None and audit_row.project_id is None
    finally:
        db.close()
        engine.dispose()

