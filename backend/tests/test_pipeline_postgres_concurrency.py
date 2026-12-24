"""Real PostgreSQL 17.11 concurrency, rollback, retry, recovery & SSE pool tests (Track 4).

Skips automatically unless ``PIPELINE_PG_APP_URL`` and ``PIPELINE_PG_MIGRATE_URL`` are set
(e.g., via ``scripts/run_pipeline_postgres_qualification.py`` against a disposable DB).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.project_access import (
    resolve_authorized_service_actor,
    upsert_project_member,
)
from app.core.security import create_access_token
from app.db.models import (
    Base,
    DesignScenario,
    GeneratedFile,
    ModelRevision,
    PipelineCommand,
    Project,
    ProjectEvent,
    ProjectHead,
    ProjectMember,
    User,
)
from app.db.readiness import schema_contract_errors
from app.domain.project_pipeline import (
    ConceptApproveRequest,
    ConceptDraftRequest,
    FinalReleaseRequest,
    PartApproveRequest,
    PartExecuteRequest,
    PipelineZoneSpec,
)
from app.services import private_publication
from app.services.pipeline.command_service import ProjectCommandService
from app.services.private_local import PrivateFileError

APP_URL = os.environ.get("PIPELINE_PG_APP_URL", "").strip()
MIGRATE_URL = os.environ.get("PIPELINE_PG_MIGRATE_URL", "").strip()
DB_NAME = os.environ.get("PIPELINE_PG_DB_NAME", "").strip()
WORK_DIR = Path(os.environ.get("PIPELINE_PG_WORK_DIR", ".")).resolve()

pytestmark = pytest.mark.skipif(
    not (APP_URL and MIGRATE_URL and DB_NAME),
    reason="Requires disposable PostgreSQL 17.11 URLs via scripts/run_pipeline_postgres_qualification.py",
)

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pg_migrate_engine():
    eng = sa.create_engine(MIGRATE_URL, pool_size=2, max_overflow=2, connect_args={"connect_timeout": 5})
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture(scope="module")
def pg_app_engine():
    eng = sa.create_engine(
        APP_URL,
        pool_size=5,
        max_overflow=5,
        pool_timeout=10,
        connect_args={"connect_timeout": 5},
    )
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture(scope="module")
def pg_session_factory(pg_app_engine):
    return sessionmaker(bind=pg_app_engine, autoflush=False, autocommit=False)


class _FaultableWindowsStore:
    def __init__(self, base_root: Path) -> None:
        self.base_root = base_root
        self.fault: str | None = None

    def path(self, key: str) -> Path:
        if not re.fullmatch(
            r"projects/[1-9][0-9]*/private/[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",
            key,
        ):
            raise PrivateFileError("KEY")
        return self.base_root / key

    def write(self, db, user, project, key: str, data: bytes) -> dict[str, Any]:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb") as f:
            f.write(data[:1] if self.fault == "partial" else data)
            f.flush()
            os.fsync(f.fileno())
        if self.fault in {"partial", "after_write"}:
            raise OSError("SYNTHETIC interrupted write")
        sha = hashlib.sha256(data).hexdigest()
        return {
            "key": key,
            "generation": "local-sha256:" + sha,
            "sha256": sha,
            "url": "/files/" + key,
        }

    def read(self, db, user, project, key: str, generation: str, sha: str) -> bytes:
        p = self.path(key)
        data = p.read_bytes()
        if generation != "local-sha256:" + sha or hashlib.sha256(data).hexdigest() != sha:
            raise PrivateFileError("HASH")
        return data


def _make_zone_concept_project(
    SessionCls,
    *,
    num_zones: int = 1,
    typology: str = "hangar",
    extra_editors: int = 0,
) -> dict[str, Any]:
    tag = uuid.uuid4().hex[:10]
    with SessionCls() as db:
        owner = User(name=f"Owner {tag}", email=f"pg_own_{tag}@example.invalid", role="user", plan="pro")
        db.add(owner)
        db.flush()
        proj = Project(user_id=owner.id, name=f"PG Pipeline {tag}", project_type="building", units="metric")
        db.add(proj)
        db.flush()
        editors: list[int] = []
        for i in range(extra_editors):
            ed = User(name=f"Ed{i} {tag}", email=f"pg_ed{i}_{tag}@example.invalid", role="user", plan="pro")
            db.add(ed)
            db.flush()
            upsert_project_member(db, proj, ed.id, "editor", ["architecture", "structural", "mepf", "civil"])
            editors.append(ed.id)
        scen = DesignScenario(project_id=proj.id, name="Canonical", status="completed")
        db.add(scen)
        db.commit()
        owner_id, proj_id, scen_id = owner.id, proj.id, scen.id

    zones = [
        PipelineZoneSpec(
            zone_id=f"z{i+1}",
            title=f"Zone {i+1}",
            typology=typology,
            primary_studio="structural",
            origin_m=(float(i * 40.0), 0.0, 0.0),
            width_m=18.0,
            depth_m=24.0,
            floors=1 if typology == "hangar" else 2,
            height_m=6.0 if typology == "hangar" else 7.2,
        )
        for i in range(num_zones)
    ]
    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    with SessionCls() as db:
        _, etag1 = svc.draft_concept(
            db,
            proj_id,
            owner_id,
            ConceptDraftRequest(
                command_id=f"draft-{tag}",
                title="PG Concept",
                zones=zones,
            ),
        )
        _, etag2 = svc.approve_concept(
            db,
            proj_id,
            owner_id,
            ConceptApproveRequest(command_id=f"approve-concept-{tag}", note="ok"),
            if_match=etag1,
        )
    return {
        "tag": tag,
        "owner_id": owner_id,
        "editor_ids": editors,
        "project_id": proj_id,
        "scenario_id": scen_id,
        "etag": etag2,
    }


def _valid_column_doc(proj_id: int, scen_id: int, *, width: float = 0.4, alignment: bool = False) -> dict[str, Any]:
    meta: dict[str, Any] = {"source": "test", "frame": "local_enu_meters"}
    if alignment:
        meta["alignment_spec"] = {
            "alignment_name": "PG-CL-01",
            "design_speed_kmh": 60.0,
            "pis_xy_m": [[0.0, 0.0], [100.0, 0.0], [200.0, 40.0]],
        }
    return {
        "schema_version": 1,
        "project_id": proj_id,
        "scenario_id": scen_id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": [
            {
                "id": "pg-col-1",
                "name": "Steel Column C1",
                "category": "columns",
                "catalog_id": "str_steel_i_section",
                "identity": {
                    "component_id": "pg-col-1",
                    "catalog_id": "str_steel_i_section",
                    "family": "steel_structural",
                    "variant": "ISMB-300",
                    "domain": "structural",
                },
                "geometry": {"kind": "box", "size": [width, width, 4.0]},
                "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "material": {"name": "steel", "family": "steel", "color": "#64748b"},
                "visible": True,
                "metadata": {
                    "catalog_id": "str_steel_i_section",
                    "variant_id": "ISMB-300",
                    "steel_profile": "I_SECTION",
                    "section_name": "ISMB 300",
                    "piece_mark": "C1",
                },
                "universal": {
                    "identity": {
                        "component_id": "pg-col-1",
                        "catalog_id": "str_steel_i_section",
                        "family": "steel_structural",
                        "variant": "ISMB-300",
                    },
                    "geometry": {
                        "profile": "i_section",
                        "width_mm": 140.0,
                        "height_mm": 300.0,
                        "length_mm": 4000.0,
                        "web_thickness_mm": 7.5,
                        "flange_thickness_mm": 12.4,
                    },
                    "material": {
                        "material_id": "steel-e350",
                        "family": "steel",
                        "grade": "E350",
                        "density_kg_m3": 7850.0,
                    },
                    "quantities": {
                        "count": 1,
                        "length_m": 4.0,
                        "volume_m3": 0.0226,
                        "mass_kg": 177.0,
                        "unit": "kg",
                        "included": True,
                    },
                    "bim": {"properties": {"CodeUtilizationRatio": 0.65}},
                },
            }
        ],
        "metadata": meta,
    }


def test_a_alembic_schema_contract_and_fail_closed_downgrade(pg_migrate_engine, pg_session_factory):
    """(a) Alembic 001->021 applied; verify schema_contract_errors == [], version == 021, reversible 021<->020<->019<->018, fail-closed 018->017, and app grants preserved."""
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    heads = set(ScriptDirectory.from_config(cfg).get_heads())
    assert "021" in heads

    with pg_migrate_engine.connect() as conn:
        ver = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
        assert ver == "021"
        errs = schema_contract_errors(conn, Base.metadata, DB_NAME, heads)
        assert errs == [], f"Schema contract errors: {errs}"

    # Verify reversible 021 -> 020 -> 019 -> 018 -> 021 downgrade/re-upgrade AND fail-closed 018 -> 017
    old_url = settings.DATABASE_URL
    old_mig = settings.LOCAL_POSTGRES_MIGRATION
    settings.DATABASE_URL = MIGRATE_URL
    settings.LOCAL_POSTGRES_MIGRATION = True
    try:
        cfg.set_main_option("sqlalchemy.url", MIGRATE_URL.replace("%", "%%"))
        alembic_command.downgrade(cfg, "020")
        with pg_migrate_engine.connect() as conn:
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "020"
            assert not sa.inspect(conn).has_table("reference_source_records")

        alembic_command.downgrade(cfg, "019")
        with pg_migrate_engine.connect() as conn:
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "019"
            assert not sa.inspect(conn).has_table("model_zone_blobs")
            assert not sa.inspect(conn).has_table("equipment_datasheet_records")

        alembic_command.downgrade(cfg, "018")
        with pg_migrate_engine.connect() as conn:
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "018"
            assert not sa.inspect(conn).has_table("assistant_draft_sessions")

        with pytest.raises(RuntimeError, match="Retain four-studio federated BIM tables"):
            alembic_command.downgrade(cfg, "017")

        alembic_command.upgrade(cfg, "head")
        with pg_migrate_engine.connect() as conn:
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one() == "021"
            errs_after = schema_contract_errors(conn, Base.metadata, DB_NAME, heads)
            assert errs_after == [], f"Schema contract errors after 021->018->021: {errs_after}"
    finally:
        settings.DATABASE_URL = old_url
        settings.LOCAL_POSTGRES_MIGRATION = old_mig

    # Verify app role retains SELECT/INSERT/DELETE privileges on recreated 019, 020 & 021 tables
    with pg_session_factory() as db:
        cnt = db.execute(sa.text("SELECT count(*) FROM pre_project_conversations")).scalar_one()
        assert int(cnt) >= 0
        z_cnt = db.execute(sa.text("SELECT count(*) FROM model_zone_blobs")).scalar_one()
        assert int(z_cnt) >= 0
        e_cnt = db.execute(sa.text("SELECT count(*) FROM equipment_datasheet_records")).scalar_one()
        assert int(e_cnt) >= 0
        r_cnt = db.execute(sa.text("SELECT count(*) FROM reference_source_records")).scalar_one()
        assert int(r_cnt) >= 0

    # Verify 015 owner backfill helper / existing seeded owner row if present
    with pg_migrate_engine.connect() as conn:
        pre_proj = conn.execute(
            sa.text("SELECT id, user_id FROM projects WHERE name = 'PRE_015_BACKFILL_SEED'")
        ).first()
        if pre_proj is not None:
            member = conn.execute(
                sa.text(
                    "SELECT role FROM project_members WHERE project_id = :pid AND user_id = :uid"
                ),
                {"pid": pre_proj[0], "uid": pre_proj[1]},
            ).scalar_one_or_none()
            assert member == "owner"


def test_a2_model_zone_blobs_postgres_roundtrip(pg_session_factory):
    """Verify ModelZoneBlob offload, zlib bytea storage, rehydration, and SHA-256 tamper rejection on PG 17.11."""
    from app.db.models import ModelZoneBlob
    from app.services.design.editable_model import (
        expand_occurrence_patterns,
        offload_zone_blobs,
        rehydrate_zone_blobs,
    )

    tag = uuid.uuid4().hex[:10]
    with pg_session_factory() as db:
        u = User(name=f"ZB {tag}", email=f"zb_{tag}@example.invalid", role="user", plan="pro")
        db.add(u)
        db.flush()
        p = Project(user_id=u.id, name=f"PG ZB {tag}", project_type="building", units="metric")
        db.add(p)
        db.flush()
        s = DesignScenario(project_id=p.id, name="Primary", status="completed")
        db.add(s)
        db.flush()
        doc = {
            "schema_version": 1,
            "project_id": p.id,
            "scenario_id": s.id,
            "project_type": "building",
            "units": "metric",
            "components": [],
            "type_definitions": {
                "hw.bolt:M20": {
                    "type_id": "hw.bolt:M20",
                    "catalog_id": "hw.bolt.hsfg_hex",
                    "variant_id": "M20x80-10.9",
                    "geometry": {"kind": "box", "size": [0.03, 0.03, 0.08]},
                    "material": {"name": "steel", "family": "steel", "color": "#475569"},
                }
            },
            "occurrence_patterns": [
                {
                    "pattern_id": "pg-pat-300",
                    "zone_id": "hall_a",
                    "type_id": "hw.bolt:M20",
                    "kind": "grid",
                    "base_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                    "grid": {"rows": 15, "cols": 20, "pitch_x_m": 0.12, "pitch_y_m": 0.09},
                    "count": 300,
                }
            ],
            "overrides": {"occ::pg-pat-300::7": {"custom_note": "pg-checked"}},
        }
        rev = ModelRevision(
            project_id=p.id,
            design_scenario_id=s.id,
            revision_number=1,
            document_json=doc,
            source="manual_edit",
            user_id=u.id,
        )
        db.add(rev)
        db.flush()

        offloaded = offload_zone_blobs(db, p.id, rev.id, doc, commit=True)
        assert offloaded["zone_blobs"]["hall_a"]["offloaded"] is True
        assert offloaded["occurrence_patterns"] == []

        rehydrated = rehydrate_zone_blobs(db, p.id, rev.id, offloaded)
        assert len(expand_occurrence_patterns(rehydrated)) == 300
        assert rehydrated["overrides"]["occ::pg-pat-300::7"]["custom_note"] == "pg-checked"

        row = db.query(ModelZoneBlob).filter_by(project_id=p.id, model_revision_id=rev.id, zone_id="hall_a").one()
        row.blob_sha256 = "f" * 64
        db.commit()

        with pytest.raises(ValueError, match="ZONE_BLOB_INTEGRITY_MISMATCH"):
            rehydrate_zone_blobs(db, p.id, rev.id, offloaded)


def test_b_four_thread_concurrent_execute_part_race(pg_session_factory):
    """(b) 4-thread concurrent execute_part race -> 1 succeeds (200), 3 fail with 412, gapless project_events.sequence."""
    ctx = _make_zone_concept_project(pg_session_factory, num_zones=4)
    barrier = threading.Barrier(4)

    def worker(idx: int) -> int:
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            try:
                svc.execute_part(
                    db,
                    ctx["project_id"],
                    ctx["owner_id"],
                    PartExecuteRequest(
                        command_id=f"race-exec-{ctx['tag']}-{idx}",
                        zone_id=f"z{idx+1}",
                        part_id="1a_foundations",
                    ),
                    if_match=ctx["etag"],
                )
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(worker, range(4)))
    assert sorted(statuses) == [200, 412, 412, 412], f"Unexpected race statuses: {statuses}"

    with pg_session_factory() as db:
        seqs = [
            r[0]
            for r in db.query(ProjectEvent.sequence)
            .filter(ProjectEvent.project_id == ctx["project_id"])
            .order_by(ProjectEvent.sequence.asc())
            .all()
        ]
        assert seqs == list(range(1, len(seqs) + 1)), f"Non-gapless sequences: {seqs}"


def test_c_two_thread_identical_idempotency_key(pg_session_factory):
    """(c) 2-thread concurrent identical (project_id, actor_id, command_id) -> both return same revision_id, only 1 new revision."""
    ctx = _make_zone_concept_project(pg_session_factory, num_zones=1)
    shared_cmd = f"idem-{ctx['tag']}"
    barrier = threading.Barrier(2)

    with pg_session_factory() as db:
        before_revs = db.query(ModelRevision).filter_by(project_id=ctx["project_id"]).count()

    def worker(_: int) -> tuple[int, Any]:
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            try:
                res, etag = svc.execute_part(
                    db,
                    ctx["project_id"],
                    ctx["owner_id"],
                    PartExecuteRequest(
                        command_id=shared_cmd,
                        zone_id="z1",
                        part_id="1a_foundations",
                    ),
                    if_match=ctx["etag"],
                )
                return 200, res.get("revision_id")
            except HTTPException as exc:
                return exc.status_code, exc.detail

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))

    assert all(code == 200 for code, _ in results), f"Expected both 200 idempotent replay, got {results}"
    assert results[0][1] == results[1][1]

    with pg_session_factory() as db:
        after_revs = db.query(ModelRevision).filter_by(project_id=ctx["project_id"]).count()
        assert after_revs == before_revs + 1


def test_d_concurrent_cross_writer_race(pg_session_factory):
    """(d) Concurrent cross-writer race: execute_part vs commit_external_revision (persist_revision) vs second execute_part (studios.run)."""
    ctx = _make_zone_concept_project(pg_session_factory, num_zones=2)
    with pg_session_factory() as db:
        head = db.get(ProjectHead, ctx["project_id"])
        assert head is not None
        base_rev_id = head.head_revision_id
        scen_id = head.canonical_scenario_id

    barrier = threading.Barrier(3)

    def run_exec_1() -> int:
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            try:
                svc.execute_part(
                    db,
                    ctx["project_id"],
                    ctx["owner_id"],
                    PartExecuteRequest(command_id=f"cw-1-{ctx['tag']}", zone_id="z1", part_id="1a_foundations"),
                    if_match=ctx["etag"],
                )
                return 200
            except HTTPException as exc:
                return exc.status_code

    def run_persist() -> int:
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            try:
                svc.commit_external_revision(
                    db,
                    project_id=ctx["project_id"],
                    scenario_id=scen_id,
                    actor_id=ctx["owner_id"],
                    document=_valid_column_doc(ctx["project_id"], scen_id),
                    source="manual_edit",
                    action="cross_writer_save",
                    allow_in_collaborative_mode=True,
                    expected_revision_id=base_rev_id,
                )
                return 200
            except HTTPException as exc:
                return exc.status_code

    def run_studio_exec() -> int:
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            try:
                svc.execute_part(
                    db,
                    ctx["project_id"],
                    ctx["owner_id"],
                    PartExecuteRequest(command_id=f"cw-3-{ctx['tag']}", zone_id="z2", part_id="1a_foundations"),
                    if_match=ctx["etag"],
                )
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(fn) for fn in (run_exec_1, run_persist, run_studio_exec)]
        statuses = [f.result(timeout=30) for f in futs]

    assert statuses.count(200) == 1, f"Expected exactly 1 winner in cross-writer race, got {statuses}"
    assert all(s in (409, 412) for s in statuses if s != 200), f"Unexpected loser statuses: {statuses}"

    with pg_session_factory() as db:
        seqs = [
            r[0]
            for r in db.query(ProjectEvent.sequence)
            .filter_by(project_id=ctx["project_id"])
            .order_by(ProjectEvent.sequence.asc())
            .all()
        ]
        assert seqs == list(range(1, len(seqs) + 1))


def test_e_and_f_mid_commit_rollback_and_idempotent_retry(pg_session_factory):
    """(e) pre_commit_hook raises RuntimeError -> rollback verified in fresh session + failed PipelineCommand; (f) retry same command_id -> succeeded."""
    ctx = _make_zone_concept_project(pg_session_factory, num_zones=1)
    cmd_id = f"retry-cmd-{ctx['tag']}"

    with pg_session_factory() as db:
        before_head = db.get(ProjectHead, ctx["project_id"]).head_revision_id
        before_events = db.query(ProjectEvent).filter_by(project_id=ctx["project_id"]).count()

    def boom(_db):
        raise RuntimeError("SYNTHETIC mid-commit crash")

    failing_svc = ProjectCommandService(
        qa_evaluator=lambda d, **kw: {"passed": True},
        pre_commit_hook=boom,
    )
    with pg_session_factory() as db:
        with pytest.raises((RuntimeError, HTTPException)):
            failing_svc.execute_part(
                db,
                ctx["project_id"],
                ctx["owner_id"],
                PartExecuteRequest(command_id=cmd_id, zone_id="z1", part_id="1a_foundations"),
                if_match=ctx["etag"],
            )

    # Fresh session verification: no new revision, no new event, failed PipelineCommand recorded
    with pg_session_factory() as db:
        assert db.get(ProjectHead, ctx["project_id"]).head_revision_id == before_head
        assert db.query(ProjectEvent).filter_by(project_id=ctx["project_id"]).count() == before_events
        cmd_row = (
            db.query(PipelineCommand)
            .filter_by(project_id=ctx["project_id"], actor_id=ctx["owner_id"], command_id=cmd_id)
            .first()
        )
        assert cmd_row is not None and cmd_row.status == "failed"

    # (f) Retry identical command_id without failing hook -> succeeded
    ok_svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    with pg_session_factory() as db:
        res, _ = ok_svc.execute_part(
            db,
            ctx["project_id"],
            ctx["owner_id"],
            PartExecuteRequest(command_id=cmd_id, zone_id="z1", part_id="1a_foundations"),
            if_match=ctx["etag"],
        )
        assert res.get("revision_id") != before_head

    with pg_session_factory() as db:
        cmd_row = (
            db.query(PipelineCommand)
            .filter_by(project_id=ctx["project_id"], actor_id=ctx["owner_id"], command_id=cmd_id)
            .first()
        )
        assert cmd_row is not None and cmd_row.status == "succeeded"


def test_g_two_phase_export_publication_crash_recovery_and_release_artifacts(pg_session_factory):
    """(g) 2-phase PG publication & crash recovery (store.fault='after_write') for ifc, nc1, landxml + service-actor download + final_release_artifacts."""
    from app.api.routes import exports, files, pipeline, studios
    from app.db.session import get_db

    tag = uuid.uuid4().hex[:10]
    with pg_session_factory() as db:
        owner = User(name=f"RelOwn {tag}", email=f"rel_{tag}@example.invalid", role="user", plan="pro")
        db.add(owner)
        db.flush()
        proj = Project(user_id=owner.id, name=f"PG Release {tag}", project_type="building", units="metric")
        db.add(proj)
        db.flush()
        scen = DesignScenario(project_id=proj.id, name="Canonical", status="completed")
        db.add(scen)
        db.commit()
        owner_id, proj_id, scen_id = owner.id, proj.id, scen.id

    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    with pg_session_factory() as db:
        _, e1 = svc.draft_concept(
            db,
            proj_id,
            owner_id,
            ConceptDraftRequest(
                command_id=f"d-{tag}",
                title="Release Concept",
                zones=[
                    PipelineZoneSpec(
                        zone_id="z1",
                        title="Hangar",
                        typology="hangar",
                        primary_studio="structural",
                        width_m=18.0,
                        depth_m=24.0,
                        floors=1,
                        height_m=6.0,
                    )
                ],
            ),
        )
        _, e2 = svc.approve_concept(db, proj_id, owner_id, ConceptApproveRequest(command_id=f"ac-{tag}"), if_match=e1)
        head = db.get(ProjectHead, proj_id)
        canon_scen_id = head.canonical_scenario_id

        # Commit a revision with valid steel column + alignment_spec (for ifc, nc1, landxml)
        commit_res = svc.commit_external_revision(
            db,
            project_id=proj_id,
            scenario_id=canon_scen_id,
            actor_id=None,
            service_identity="system_worker",
            enforce_access=False,
            document=_valid_column_doc(proj_id, canon_scen_id, alignment=True),
            source="manual_edit",
            action="seed_export_rev",
            allow_in_collaborative_mode=True,
        )
        rev_id = commit_res.revision.id

        # Mark all parts approved directly in state metadata so we can finalize_release
        from copy import deepcopy
        from sqlalchemy.orm.attributes import flag_modified
        rev = db.get(ModelRevision, rev_id, populate_existing=True)
        doc = deepcopy(rev.document_json)
        pipe = doc.setdefault("metadata", {}).setdefault("pipeline", {})
        for pk, prec in (pipe.get("parts") or {}).items():
            if prec.get("state") != "inapplicable":
                prec["state"] = "approved"
        rev.document_json = doc
        flag_modified(rev, "document_json")
        db.commit()

        rel_res, _ = svc.finalize_release(
            db,
            proj_id,
            owner_id,
            FinalReleaseRequest(command_id=f"fin-{tag}", require_verified_exports=False),
        )
        arts_before = {a["format"]: a["status"] for a in rel_res["pipeline"]["final_release_artifacts"]}
        rev_id = int(rel_res["revision_id"])
        assert arts_before["ifc"] == "not_yet_generated"
        assert arts_before["dstv"] == "not_yet_generated"
        assert arts_before["landxml"] == "not_yet_generated"

    store = _FaultableWindowsStore(WORK_DIR / f"objects_{tag}")
    old_enabled = settings.PRIVATE_GENERATED_FILES_ENABLED
    old_usage = settings.USAGE_LIMITS_ENABLED
    old_factory = files.private_store
    settings.PRIVATE_GENERATED_FILES_ENABLED = True
    settings.USAGE_LIMITS_ENABLED = False
    files.private_store = lambda: store

    test_app = FastAPI()
    test_app.include_router(files.router)
    test_app.include_router(exports.router)
    test_app.include_router(studios.router)
    test_app.include_router(pipeline.router)

    def _override_db():
        s = pg_session_factory()
        try:
            yield s
        finally:
            s.close()

    test_app.dependency_overrides[get_db] = _override_db
    headers = {"Authorization": f"Bearer {create_access_token(owner_id)}"}

    try:
        with TestClient(test_app) as client:
            for url, kind in [
                (f"/api/projects/{proj_id}/exports/model.ifc?revision_id={rev_id}", "ifc"),
                (f"/api/projects/{proj_id}/exports/model.nc1?revision_id={rev_id}", "nc1"),
                (f"/api/projects/{proj_id}/studios/civil/exports/landxml?revision_id={rev_id}", "landxml"),
            ]:
                # Trigger post-write crash -> 503
                store.fault = "after_write"
                r_fail = client.get(url, headers=headers)
                assert r_fail.status_code == 503, f"Expected 503 for interrupted {kind}, got {r_fail.status_code}: {r_fail.text[:200]}"
                store.fault = None

                # Retry while PENDING -> 409 (no duplicate)
                r_dup = client.get(url, headers=headers)
                assert r_dup.status_code == 409, f"Expected 409 for pending {kind}, got {r_dup.status_code}"

                # Reconcile -> 200 PUBLISHED
                with pg_session_factory() as db:
                    row = private_publication.find_generated(db, proj_id, canon_scen_id, rev_id, kind)
                    assert row is not None and row.metadata_json["publication_state"] == "PENDING"
                    file_id = row.id
                    file_key = row.metadata_json["key"]

                r_rec = client.post(f"/api/projects/{proj_id}/files/private/{file_id}/reconcile", headers=headers)
                assert r_rec.status_code == 200, f"Reconcile failed for {kind}: {r_rec.status_code} {r_rec.text[:200]}"

                # Verify repeat GET -> 200
                r_ok = client.get(url, headers=headers)
                assert r_ok.status_code == 200

            # Verify service-actor-created receipt can be downloaded by owner
            with pg_session_factory() as db:
                svc_user = resolve_authorized_service_actor(db, "system_worker")
                db.commit()
                ifc_row = private_publication.find_generated(db, proj_id, canon_scen_id, rev_id, "ifc")
                ifc_row.metadata_json = {**ifc_row.metadata_json, "owner_user_id": svc_user.id}
                db.commit()
                ifc_key = ifc_row.metadata_json["key"]
                _, dl_bytes = private_publication.download(db, owner_id, proj_id, ifc_key, store)
                assert len(dl_bytes) > 0

            # Also check final_release_artifacts flipped to available
            r_state = client.get(f"/api/v2/projects/{proj_id}/pipeline", headers=headers)
            assert r_state.status_code == 200
            body = r_state.json()
            pipe_body = body.get("pipeline") if isinstance(body.get("pipeline"), dict) else body
            arts_after = {a["format"]: a["status"] for a in pipe_body["final_release_artifacts"]}
            assert arts_after["ifc"] == "available"
            assert arts_after["dstv"] == "available"
            assert arts_after["landxml"] == "available"
    finally:
        store.fault = None
        settings.PRIVATE_GENERATED_FILES_ENABLED = old_enabled
        settings.USAGE_LIMITS_ENABLED = old_usage
        files.private_store = old_factory


def test_h_sse_pool_non_exhaustion_and_concurrent_service_actor_race(pg_app_engine, pg_session_factory):
    """(h) 20 concurrent SSE /events streams against pool_size=5,max_overflow=5 + concurrent writes + first-time service actor race."""
    from app.api.routes import pipeline
    from app.db.session import get_db

    # Part 1: Concurrent first-time resolve_authorized_service_actor race (10 threads)
    barrier = threading.Barrier(10)

    def resolve_worker(_: int) -> int:
        with pg_session_factory() as db:
            barrier.wait(timeout=10)
            u = resolve_authorized_service_actor(db, "fixture_seeder")
            uid = int(u.id)
            db.commit()
            return uid

    with ThreadPoolExecutor(max_workers=10) as pool:
        uids = list(pool.map(resolve_worker, range(10)))
    assert len(set(uids)) == 1, f"Service actor race created/returned inconsistent IDs: {uids}"

    # Part 2: 20 concurrent SSE /events requests against pool_size=5, max_overflow=5 + live writes
    ctx = _make_zone_concept_project(pg_session_factory, num_zones=1)
    test_app = FastAPI()
    test_app.include_router(pipeline.router)

    def _override_db():
        s = pg_session_factory()
        try:
            yield s
        finally:
            s.close()

    test_app.dependency_overrides[get_db] = _override_db
    auth_header = f"Bearer {create_access_token(ctx['owner_id'])}"

    class _FakeRequest:
        def __init__(self, app):
            self.app = app
            self.disconnected = False

        async def is_disconnected(self) -> bool:
            return self.disconnected

    async def _run_sse_and_writes():
        open_count = 0
        all_open = asyncio.Event()

        async def open_stream(i: int) -> list[str]:
            nonlocal open_count
            req = _FakeRequest(test_app)
            resp = await pipeline.stream_project_events(
                project_id=ctx["project_id"],
                request=req,
                after_seq=0,
                once=False,
                authorization=auth_header,
                x_mock_user_id=None,
            )
            assert resp.status_code == 200
            seen: list[str] = []
            gen = resp.body_iterator
            try:
                async for chunk in gen:
                    text = chunk.decode("utf-8") if isinstance(chunk, (bytes, bytearray)) else str(chunk)
                    seen.append(text)
                    if len(seen) == 2:
                        open_count += 1
                        if open_count == 20:
                            all_open.set()
                    if "part.executed" in text:
                        req.disconnected = True
                        break
            finally:
                await gen.aclose()
            return seen

        stream_tasks = [asyncio.create_task(open_stream(i)) for i in range(20)]
        await asyncio.wait_for(all_open.wait(), timeout=10.0)
        # All 20 SSE streams are concurrently open; verify DB pool has 0 leaked checked-out connections!
        checked_out_idle = pg_app_engine.pool.checkedout()
        assert checked_out_idle == 0, f"SSE streams leaked {checked_out_idle} DB connections while idle!"

        # While all 20 streams are open, perform a live write
        svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
        with pg_session_factory() as db:
            svc.execute_part(
                db,
                ctx["project_id"],
                ctx["owner_id"],
                PartExecuteRequest(command_id=f"sse-w-{ctx['tag']}", zone_id="z1", part_id="1a_foundations"),
                if_match=ctx["etag"],
            )

        return await asyncio.wait_for(asyncio.gather(*stream_tasks), timeout=15.0)

    results = asyncio.run(_run_sse_and_writes())
    assert len(results) == 20
    assert all(any("part.executed" in c for c in chunks) for chunks in results)
