from sqlalchemy import func, select
import pytest

from app.db.models import GeneratedFile, ModelRevision, Project, StructureGeneration
from app.domain.routing_errors import ArtifactPublicationError
from app.domain.structure_intent import StructureGenerationIntent
from app.services.design import finalization_pipeline
from app.services.design.unified_router import UnifiedStructureRouter


def test_failure_after_content_write_recovers_without_visible_partial_records(generation_store, monkeypatch):
    sessions, project_id = generation_store
    intent = StructureGenerationIntent(capability_id="isolated_footing", execution_mode="sync_revision", idempotency_key="recover")
    save = finalization_pipeline.storage.save_file

    def fail_after_write(*args):
        save(*args)
        raise OSError("Simulated interruption after the file was saved")

    with monkeypatch.context() as failure:
        failure.setattr(finalization_pipeline.storage, "save_file", fail_after_write)
        with sessions() as db:
            project = db.get(Project, project_id)
            with pytest.raises(ArtifactPublicationError):
                UnifiedStructureRouter().dispatch(db, project, project.user_id, intent)
            generation = db.scalar(select(StructureGeneration))
            manifest = generation.artifact_manifest_json
            assert generation.state == "FAILED_RETRYABLE"
            assert db.scalar(select(func.count()).select_from(GeneratedFile)) == 0
            assert db.scalar(select(func.count()).select_from(ModelRevision)) == 0

    with sessions() as db:
        project = db.get(Project, project_id)
        result = UnifiedStructureRouter().dispatch(db, project, project.user_id, intent)
        generation = db.get(StructureGeneration, result["scenario_id"])
        assert generation.state == "COMPLETE"
        assert generation.artifact_manifest_json == manifest
        assert db.scalar(select(func.count()).select_from(GeneratedFile).where(GeneratedFile.file_type == "glb")) == 1


def test_private_publication_mode_requires_adapter_and_publishes_cleanly(generation_store, monkeypatch):
    from hashlib import sha256
    from app.core.config import settings

    sessions, project_id = generation_store
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", True)
    monkeypatch.setattr(settings, "SECURE_STORAGE_BACKEND", "")
    monkeypatch.setattr(settings, "SECURE_STORAGE_BUCKET", "")

    intent = StructureGenerationIntent(capability_id="isolated_footing", execution_mode="sync_revision", idempotency_key="priv-fail")
    with sessions() as db:
        project = db.get(Project, project_id)
        with pytest.raises(ArtifactPublicationError):
            UnifiedStructureRouter().dispatch(db, project, project.user_id, intent)
        assert db.scalar(select(func.count()).select_from(GeneratedFile)) == 0
        assert db.scalar(select(func.count()).select_from(ModelRevision)) == 0

    class MockPrivateStore:
        def __init__(self):
            self.saved = {}

        def write(self, db, user, project, key, data):
            self.saved[key] = data
            digest = sha256(data).hexdigest()
            return {"key": key, "generation": f"local-sha256:{digest}", "sha256": digest, "url": f"/files/{key}"}

        def read(self, db, user, project, key, generation, digest):
            return self.saved[key]

    mock_store = MockPrivateStore()

    def finish_in_test(db, user_id, proj_id, key, data, store):
        receipt = store.write(db, user_id, proj_id, key, data)
        gf = db.scalar(select(GeneratedFile).where(GeneratedFile.project_id == proj_id, GeneratedFile.file_url == f"/files/{key}"))
        gf.metadata_json = {**gf.metadata_json, "publication_state": "PUBLISHED"}
        db.commit()
        return gf, store.read(db, user_id, proj_id, key, receipt["generation"], receipt["sha256"])

    monkeypatch.setattr(finalization_pipeline, "_resolve_private_store", lambda: mock_store)
    monkeypatch.setattr(finalization_pipeline, "finish_generated", finish_in_test)
    intent2 = StructureGenerationIntent(capability_id="isolated_footing", execution_mode="sync_revision", idempotency_key="priv-ok")
    with sessions() as db:
        project = db.get(Project, project_id)
        res = UnifiedStructureRouter().dispatch(db, project, project.user_id, intent2)
        assert res["status"] == "completed"
        gf = db.scalar(select(GeneratedFile).where(GeneratedFile.model_revision_id == res["model_revision_id"], GeneratedFile.file_type == "glb"))
        assert gf is not None
        assert gf.metadata_json.get("publication_state") == "PUBLISHED"
        assert gf.metadata_json["key"] in mock_store.saved
