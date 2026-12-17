"""Pytest fixtures for backend tests."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.models import Base
from app.main import app
from app.db.session import get_db


@pytest.fixture(autouse=True)
def _default_gemini_limits_in_tests(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_LOCAL_UNLIMITED", False)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session):
    def _override():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def sample_boundary():
    return {
        "type": "Polygon",
        "coordinates": [[
            [77.5920, 12.9700],
            [77.5975, 12.9700],
            [77.5975, 12.9735],
            [77.5920, 12.9735],
            [77.5920, 12.9700],
        ]],
    }


@pytest.fixture()
def sample_alignment():
    return {
        "type": "LineString",
        "coordinates": [
            [77.5925, 12.9710],
            [77.59475, 12.97175],
            [77.5970, 12.9725],
        ],
    }


@pytest.fixture()
def generation_store(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.db.models import Project, User
    from app.services import storage

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "S3_ENDPOINT", "")
    monkeypatch.setattr(settings, "S3_ACCESS_KEY", "")
    monkeypatch.setattr(settings, "S3_SECRET_KEY", "")
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    storage.reset_storage_cache()
    engine = create_engine(f"sqlite:///{(tmp_path / 'generations.sqlite').as_posix()}", connect_args={"timeout": 20})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory.begin() as db:
        owner = User(name="Generation test owner", email="unified@example.test", role="admin", plan="admin")
        db.add(owner)
        db.flush()
        project = Project(name="Generation test", user_id=owner.id, project_type="building",
                          center_lng=77.0, center_lat=12.0)
        db.add(project)
        db.flush()
        project_id = project.id
    yield session_factory, project_id
    engine.dispose()
    storage.reset_storage_cache()
