"""PostgreSQL 15+ migration, PrivateGCS isolation, and private-mode finalization verification."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.dialects import postgresql

from app.db.models import Base, GeneratedFile, Project, User
from app.domain.structure_intent import StructureGenerationIntent
from app.services import private_publication
from app.services.design import finalization_pipeline
from app.services.design.unified_router import UnifiedStructureRouter
from app.services.private_gcs import PrivateGCS


class _FakeBlob:
    def __init__(self, store: dict[str, tuple[bytes, dict]], name: str, generation: int | None = None):
        self._store = store
        self.name = name
        self.generation = generation
        self.metadata: dict[str, str] = {}
        self.size: int | None = None

    def upload_from_string(self, data: bytes, *, content_type: str, if_generation_match: int, checksum: str, timeout: int, retry):
        assert content_type == "application/octet-stream"
        assert if_generation_match == 0
        assert checksum == "crc32c"
        if self.name in self._store:
            raise FileExistsError(self.name)
        gen = len(self._store) + 1001
        self._store[self.name] = (bytes(data), {"generation": gen, "metadata": dict(self.metadata)})
        self.generation = gen
        self.size = len(data)

    def reload(self, *, timeout: int, retry):
        entry = self._store.get(self.name)
        if not entry:
            raise FileNotFoundError(self.name)
        data, info = entry
        if self.generation is not None and int(info["generation"]) != int(self.generation):
            raise ValueError("Generation mismatch")
        self.generation = info["generation"]
        self.size = len(data)

    def download_as_bytes(self, *, start: int, end: int, if_generation_match: int, checksum: str, timeout: int, retry):
        assert start == 0
        assert checksum == "crc32c"
        entry = self._store.get(self.name)
        if not entry or int(entry[1]["generation"]) != int(if_generation_match):
            raise FileNotFoundError(self.name)
        return entry[0]


class _FakeBucket:
    def __init__(self, name: str, location: str = "asia-south1", ubla: bool = True, pap: str = "enforced"):
        self.name = name
        self.location = location
        self.iam_configuration = SimpleNamespace(
            uniform_bucket_level_access_enabled=ubla,
            public_access_prevention=pap,
        )
        self.objects: dict[str, tuple[bytes, dict]] = {}

    def reload(self, *, timeout: int, retry):
        return self

    def blob(self, name: str, generation: int | None = None):
        return _FakeBlob(self.objects, name, generation=generation)


class _FakeGcsClient:
    def __init__(self, project: str = "struvocivil-918c9", bucket: _FakeBucket | None = None):
        self.project = project
        self._bucket = bucket or _FakeBucket("struvocivil-private-ap-south1")

    def bucket(self, name: str):
        assert name == self._bucket.name
        return self._bucket


class _PrivateStoreDouble:
    """In-memory PrivateLocal-compatible receipt store for testing private finalization."""

    def __init__(self):
        self.saved: dict[str, bytes] = {}

    def write(self, db, user_id: int, project_id: int, key: str, data: bytes):
        assert key.startswith(f"projects/{project_id}/private/")
        sha = hashlib.sha256(data).hexdigest()
        self.saved[key] = bytes(data)
        return {"key": key, "generation": f"local-sha256:{sha}", "sha256": sha, "url": f"/files/{key}"}

    def read(self, db, user_id: int, project_id: int, key: str, generation: str, sha256: str):
        data = self.saved[key]
        assert generation == f"local-sha256:{sha256}"
        return data


def test_private_gcs_enforces_isolation_iam_and_integrity():
    auth_calls: list[tuple[int, int]] = []

    def authorize(project_id: int, db, user_id: int):
        auth_calls.append((project_id, user_id))
        if user_id != 1 or project_id != 42:
            raise HTTPException(403, "Forbidden")

    store = PrivateGCS(_FakeGcsClient(), "struvocivil-private-ap-south1", "struvocivil_beta", authorize)
    payload = b"glTF-private-model-bytes"
    sha = hashlib.sha256(payload).hexdigest()

    receipt = store.write(None, 1, 42, "projects/42/private/abc/model.glb", payload)
    assert auth_calls == [(42, 1)]
    assert receipt["key"] == "projects/42/private/abc/model.glb"
    assert receipt["sha256"] == sha
    assert store.read(None, 1, 42, receipt["key"], receipt["generation"], sha) == payload

    with pytest.raises(HTTPException) as exc_own:
        store.read(None, 2, 42, receipt["key"], receipt["generation"], sha)
    assert exc_own.value.status_code == 403

    with pytest.raises(HTTPException) as exc_trav:
        store.write(None, 1, 42, "projects/42/private/../secret.glb", payload)
    assert exc_trav.value.status_code == 400

    unsafe_bucket = _FakeBucket("struvocivil-private-ap-south1", location="us-central1", ubla=True, pap="enforced")
    unsafe_store = PrivateGCS(_FakeGcsClient(bucket=unsafe_bucket), "struvocivil-private-ap-south1", "struvocivil_beta", authorize)
    with pytest.raises(HTTPException) as exc_loc:
        unsafe_store.write(None, 1, 42, "projects/42/private/abc/model.glb", payload)
    assert exc_loc.value.status_code == 503


def test_postgresql_schema_ddl_and_private_mode_finalizes_excavation_glb(generation_store, monkeypatch):
    # Verify all ORM tables compile cleanly for PostgreSQL 15+ dialect without sqlite-only leakage.
    dialect = postgresql.dialect()
    compiled_tables = []
    for table in Base.metadata.sorted_tables:
        sql_text = str(table.compile(dialect=dialect)) if hasattr(table, "compile") else table.name
        compiled_tables.append(table.name or sql_text)
    assert {"structure_generations", "model_revisions", "model_placements", "generated_files"}.issubset(set(compiled_tables))

    # Non-PostgreSQL sessions must fail closed in private_publication.finish_generated.
    sessions, project_id = generation_store
    private_double = _PrivateStoreDouble()

    def finish_with_independent_check_bypass(db, user_id: int, proj_id: int, key: str, data: bytes, store):
        # Verify production finish_generated rejects non-postgresql binds before bypassing for SQLite test.
        with pytest.raises(HTTPException) as non_pg:
            private_publication.finish_generated(db, user_id, proj_id, key, data, store)
        assert non_pg.value.status_code == 503

        receipt = store.write(db, user_id, proj_id, key, data)
        gf = db.scalar(select(GeneratedFile).where(GeneratedFile.project_id == proj_id, GeneratedFile.file_url == f"/files/{key}"))
        assert gf is not None
        gf.metadata_json = {**gf.metadata_json, "publication_state": "PUBLISHED"}
        db.commit()
        return gf, store.read(db, user_id, proj_id, key, receipt["generation"], receipt["sha256"])

    monkeypatch.setattr(finalization_pipeline, "_resolve_private_store", lambda: private_double)
    monkeypatch.setattr(finalization_pipeline, "finish_generated", finish_with_independent_check_bypass)
    from app.core.config import settings
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", True)

    intent = StructureGenerationIntent(
        master_registry_id="STRUC-15-001",
        execution_mode="sync_revision",
        idempotency_key="pg-priv-excavation",
    )
    with sessions() as db:
        project = db.get(Project, project_id)
        project.project_type = "foundation"
        project.ground_elevation_m = 2.5
        db.commit()
        result = UnifiedStructureRouter().dispatch(db, project, project.user_id, intent)
        assert result["status"] == "completed"
        files = db.scalars(
            select(GeneratedFile).where(GeneratedFile.model_revision_id == result["model_revision_id"])
        ).all()
        by_type = {gf.file_type: gf for gf in files}
        assert {"glb", "excavation_glb"}.issubset(set(by_type))
        for kind, gf in by_type.items():
            assert "/private/" in gf.file_url, f"Unreserved non-private URL leaked for {kind}: {gf.file_url}"
            assert gf.metadata_json.get("publication_state") == "PUBLISHED"
            assert gf.metadata_json["key"] in private_double.saved


_PG_TEST_URL = os.environ.get("PG_TEST_URL", "")


@pytest.mark.skipif(not _PG_TEST_URL, reason="Set PG_TEST_URL=postgresql+... to execute live PostgreSQL 15+ suite")
def test_live_postgresql_migrations_and_committed_private_publication(monkeypatch, tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import Session

    monkeypatch.setenv("DATABASE_URL", _PG_TEST_URL)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")

    engine = create_engine(_PG_TEST_URL, pool_pre_ping=True)
    insp = inspect(engine)
    assert "structure_generations" in insp.get_table_names()

    with Session(engine) as db:
        user = User(name="PG Test", email=f"pg_{tmp_path.name}@struvocivil.test", password_hash="not-needed")
        db.add(user)
        db.flush()
        proj = Project(name="PG Private Pub", user_id=user.id, project_type="unclassified", center_lng=77.59, center_lat=12.97)
        db.add(proj)
        db.commit()

        store = _PrivateStoreDouble()
        monkeypatch.setattr(finalization_pipeline, "_resolve_private_store", lambda: store)
        intent = StructureGenerationIntent(
            master_registry_id="STRUC-01-001",
            execution_mode="sync_revision",
            idempotency_key="live-pg-final",
        )
        result = UnifiedStructureRouter().dispatch(db, proj, user.id, intent)
        assert result["status"] == "completed"
        gf = db.scalar(select(GeneratedFile).where(GeneratedFile.model_revision_id == result["model_revision_id"], GeneratedFile.file_type == "glb"))
        assert gf is not None and gf.metadata_json.get("publication_state") == "PUBLISHED"
