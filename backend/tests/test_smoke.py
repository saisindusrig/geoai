"""Backend smoke tests for GeoAI API."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.core.security import create_access_token
from app.db.models import Base, User
from app.db.session import get_db

_SMOKE_ENGINE = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(bind=_SMOKE_ENGINE)
_SmokeSession = sessionmaker(bind=_SMOKE_ENGINE, autoflush=False, autocommit=False)
with _SmokeSession() as _seed_db:
    if _seed_db.get(User, 1) is None:
        _seed_db.add(User(id=1, name="Dev User", email="dev@example.com", role="admin", plan="admin"))
        _seed_db.commit()


class _SmokeClientProxy:
    """Runs FastAPI requests against an isolated initialized SQLite StaticPool DB."""

    def __getattr__(self, item):
        return getattr(TestClient(app), item)

    def _call(self, method, *args, **kwargs):
        db = _SmokeSession()
        def _override():
            try:
                yield db
            finally:
                pass
        app.dependency_overrides[get_db] = _override
        try:
            c = TestClient(app)
            return getattr(c, method)(*args, **kwargs)
        finally:
            db.close()
            app.dependency_overrides.clear()

    def get(self, *args, **kwargs):
        return self._call("get", *args, **kwargs)

    def post(self, *args, **kwargs):
        return self._call("post", *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self._call("delete", *args, **kwargs)


client = _SmokeClientProxy()


def test_health():
    for path in ("/health", "/api/health"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_system_status():
    r = client.get("/api/system/status")
    assert r.status_code == 200
    body = r.json()
    assert "database_type" in body
    assert "postgis_available" in body
    assert "survey_mode_available" in body
    assert "production" in body
    assert "production_ready" in body["production"]
    assert body["ai"]["active_provider"] in ("mock", "openai", "anthropic", "gemini", "ollama")
    assert "ollama" in body["ai"]


def test_demo_project_removed():
    r = client.get("/api/projects/demo")
    assert r.status_code == 404


def test_project_validation_endpoint():
    created = client.post(
        "/api/projects",
        json={"name": "Validation Smoke", "project_type": "flyover", "location_name": "Test"},
    )
    assert created.status_code == 201
    pid = created.json()["id"]
    try:
        r = client.get(f"/api/projects/{pid}/validation")
        assert r.status_code == 200
        body = r.json()
        assert body["project_id"] == pid
        assert isinstance(body["checks"], list)
        assert len(body["checks"]) >= 5
        assert "disclaimer" in body
    finally:
        client.delete(f"/api/projects/{pid}")


def test_report_pdf_does_not_crash():
    created = client.post(
        "/api/projects",
        json={"name": "PDF Smoke", "project_type": "flyover", "location_name": "Test"},
    )
    assert created.status_code == 201
    pid = created.json()["id"]
    try:
        r = client.get(f"/api/projects/{pid}/exports/pdf")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert len(r.content) > 500
    finally:
        client.delete(f"/api/projects/{pid}")


def test_auth_token():
    r = client.post("/api/auth/token", json={"user_id": 1})
    assert r.status_code == 200
    body = r.json()
    assert "access_token" in body


def test_projects_crud():
    r = client.post(
        "/api/projects",
        json={"name": "Test Flyover", "project_type": "flyover", "location_name": "Test"},
    )
    assert r.status_code == 201
    project = r.json()
    pid = project["id"]

    r2 = client.get(f"/api/projects/{pid}")
    assert r2.status_code == 200

    r3 = client.get("/api/projects/summaries")
    assert r3.status_code == 200
    assert isinstance(r3.json(), list)

    client.delete(f"/api/projects/{pid}")


def test_site_suggestions():
    r = client.post(
        "/api/projects",
        json={
            "name": "Suggest Test",
            "project_type": "building",
            "center_lat": 12.97,
            "center_lng": 77.59,
        },
    )
    pid = r.json()["id"]
    sr = client.post(f"/api/projects/{pid}/site-suggestions", json={"lng": 77.59, "lat": 12.97})
    assert sr.status_code == 200
    assert len(sr.json()["suggestions"]) > 0
    client.delete(f"/api/projects/{pid}")


def test_ai_chat_stream():
    r = client.post(
        "/api/projects",
        json={"name": "AI Test", "project_type": "flyover"},
    )
    pid = r.json()["id"]
    sr = client.post(f"/api/projects/{pid}/ai/chat/stream", json={"message": "4 lanes"})
    assert sr.status_code == 410
    client.delete(f"/api/projects/{pid}")


def test_jwt_auth_header():
    token = create_access_token(1)
    r = client.get("/api/projects", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
