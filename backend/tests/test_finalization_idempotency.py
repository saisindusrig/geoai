from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app.db.models import DesignScenario, GeneratedFile, ModelPlacement, ModelRevision, Project, QuantityEstimate, StructureGeneration
from app.domain.routing_errors import FinalizationConflictError
from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent
from app.services.design.unified_router import UnifiedStructureRouter


def test_concurrent_same_key_reuses_scenario_revision_quantities_and_glb(generation_store):
    sessions, project_id = generation_store
    start = Barrier(2, timeout=10)
    intent = StructureGenerationIntent(capability_id="isolated_footing", execution_mode="sync_revision", idempotency_key="same")

    def submit():
        with sessions() as db:
            project = db.get(Project, project_id)
            start.wait()
            return UnifiedStructureRouter().dispatch(db, project, project.user_id, intent)

    with ThreadPoolExecutor(max_workers=2) as workers:
        left, right = list(workers.map(lambda _: submit(), range(2)))
    assert left == right
    with sessions() as db:
        for table in (DesignScenario, ModelRevision, ModelPlacement, QuantityEstimate, StructureGeneration):
            assert db.scalar(select(func.count()).select_from(table)) == 1
        assert db.scalar(select(func.count()).select_from(GeneratedFile).where(GeneratedFile.file_type == "glb")) == 1
        project = db.get(Project, project_id)
        changed = intent.model_copy(update={"dimensions": DimensionSpecification(values={"width_m": 4.0})})
        with pytest.raises(FinalizationConflictError):
            UnifiedStructureRouter().dispatch(db, project, project.user_id, changed)


def test_api_idempotency_conflict_returns_409_and_persists_placement(generation_store, monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.security import get_current_user, get_current_user_id
    from app.db import session
    from app.db.models import Project, User
    from app.main import app

    sessions, project_id = generation_store
    with sessions() as db:
        owner_id = db.get(Project, project_id).user_id
        user = db.get(User, owner_id)
        db.expunge(user)

    def get_test_db():
        with sessions() as db:
            yield db

    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    monkeypatch.setitem(app.dependency_overrides, session.get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setitem(app.dependency_overrides, get_current_user_id, lambda: owner_id)
    client = TestClient(app)

    endpoint = f"/api/projects/{project_id}/design/generate"
    first = client.post(
        endpoint,
        json={"intent": {"capability_id": "isolated_footing", "execution_mode": "sync_revision", "idempotency_key": "sync-dup-1"}},
    )
    assert first.status_code == 200, first.text
    replay = client.post(
        endpoint,
        json={"intent": {"capability_id": "isolated_footing", "execution_mode": "sync_revision", "idempotency_key": "sync-dup-1"}},
    )
    assert replay.status_code == 200
    assert replay.json() == first.json()

    conflict = client.post(
        endpoint,
        json={"intent": {
            "capability_id": "isolated_footing",
            "execution_mode": "sync_revision",
            "idempotency_key": "sync-dup-1",
            "dimensions": {"values": {"width_m": 4.0}},
        }},
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["error_code"] == "FINALIZATION_CONFLICT"
