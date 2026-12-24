"""Alembic migration smoke tests."""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_head_sqlite(tmp_path):
    db_path = tmp_path / "migration_test.db"
    url = f"sqlite:///{db_path.as_posix()}"

    env = os.environ.copy()
    env["DATABASE_URL"] = url

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env=env,
        check=True,
    )

    engine = create_engine(url)
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == "021"
        for table in (
            "terrain_dataset_versions",
            "model_placements",
            "ground_samples",
            "survey_validation_runs",
            "engineering_analyses",
            "engineering_audit_events",
            "cad_document_blobs",
            "cad_command_journal",
            "cad_entity_locks",
            "cad_external_refs",
            "cad_sheet_publications",
            "studio_working_models",
            "studio_publish_history",
            "studio_revalidation_runs",
            "model_element_leases",
            "studio_presence",
            "pre_project_conversations",
            "pre_project_messages",
            "project_creation_receipts",
            "licensed_engineer_credentials",
            "licensed_credential_audit_events",
            "assistant_spend_reservations",
            "assistant_draft_sessions",
            "assistant_draft_blobs",
            "assistant_draft_versions",
            "assistant_review_packages",
            "assistant_acceptance_receipts",
            "artifact_publication_jobs",
            "equipment_datasheet_records",
            "model_zone_blobs",
            "reference_source_records",
        ):
            assert conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"), {"name": table}).scalar() == table

        inspector = inspect(conn)
        for table in (
            "users",
            "projects",
            "project_folders",
            "survey_datasets",
            "engineering_layers",
            "audit_logs",
            "usage_events",
            "model_revisions",
            "building_plans",
        ):
            assert inspector.has_table(table), f"missing table {table}"

        user_cols = {c["name"] for c in inspector.get_columns("users")}
        assert {"password_hash", "role", "plan"}.issubset(user_cols)
        project_cols = {c["name"] for c in inspector.get_columns("projects")}
        assert "folder_id" in project_cols
        estimate_cols = {c["name"] for c in inspector.get_columns("quantity_estimates")}
        file_cols = {c["name"] for c in inspector.get_columns("generated_files")}
        assert "model_revision_id" in estimate_cols
        assert "model_revision_id" in file_cols

    # Initial migration imports current metadata; exercise 007's actual CREATE
    # path as well, as it runs on an existing installation at revision 006.
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE building_plans"))
        conn.execute(text("UPDATE alembic_version SET version_num='006'"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "007"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        inspector = inspect(conn)
        columns = {c["name"] for c in inspector.get_columns("building_plans")}
        assert {"spec_json", "context_hash", "approved_at", "job_id", "scenario_id"}.issubset(columns)
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "007"

    # Exercise incremental 016 -> 017 upgrade and verify ORM/schema parity for all 5 CAD 2D tables.
    from app.db.models import (
        CadCommandJournal,
        CadDocumentBlob,
        CadEntityLock,
        CadExternalRef,
        CadSheetPublication,
    )
    from app.db.readiness import relational_contract_errors

    cad2d_models = (
        CadDocumentBlob,
        CadCommandJournal,
        CadEntityLock,
        CadExternalRef,
        CadSheetPublication,
    )
    with engine.begin() as conn:
        for model in reversed(cad2d_models):
            conn.execute(text(f"DROP TABLE IF EXISTS {model.__tablename__}"))
        conn.execute(text("UPDATE alembic_version SET version_num='016'"))

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "017"], cwd=BACKEND_ROOT, env=env, check=True)

    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "017"
        inspector = inspect(conn)
        for model in cad2d_models:
            table = model.__table__
            assert inspector.has_table(table.name), f"missing table {table.name}"
            actual_cols = {c["name"]: c for c in inspector.get_columns(table.name)}
            assert set(actual_cols) == set(table.columns.keys()), f"column mismatch on {table.name}"
            for col in table.columns:
                assert not (not col.nullable and actual_cols[col.name]["nullable"]), f"nullability mismatch on {table.name}.{col.name}"
            rel_errs = relational_contract_errors(inspector, table)
            assert rel_errs == [], f"relational contract errors on {table.name}: {rel_errs}"

        pk_blobs = tuple(inspector.get_pk_constraint("cad_document_blobs").get("constrained_columns") or ())
        assert pk_blobs == ("project_id", "blob_sha256")

    # Exercise incremental 018 -> 019 -> 018 -> 019 parity and project_memory_states 'RETRACTED' check
    from app.db.models import (
        ArtifactPublicationJob,
        AssistantAcceptanceReceipt,
        AssistantDraftBlob,
        AssistantDraftSession,
        AssistantDraftVersion,
        AssistantReviewPackage,
        AssistantSpendReservation,
        LicensedCredentialAuditEvent,
        LicensedEngineerCredential,
        PreProjectConversation,
        PreProjectMessage,
        ProjectCreationReceipt,
    )

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_ROOT, env=env, check=True)
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "018"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "018"
        inspector = inspect(conn)
        assert not inspector.has_table("assistant_draft_sessions")
        checks = inspector.get_check_constraints("project_memory_states")
        assert not any("RETRACTED" in (c.get("sqltext") or "") for c in checks)

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_ROOT, env=env, check=True)
    wave2_models = (
        PreProjectConversation,
        PreProjectMessage,
        ProjectCreationReceipt,
        LicensedEngineerCredential,
        LicensedCredentialAuditEvent,
        AssistantSpendReservation,
        AssistantDraftSession,
        AssistantDraftBlob,
        AssistantDraftVersion,
        AssistantReviewPackage,
        AssistantAcceptanceReceipt,
        ArtifactPublicationJob,
    )
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "021"
        inspector = inspect(conn)
        checks = inspector.get_check_constraints("project_memory_states")
        assert any("RETRACTED" in (c.get("sqltext") or "") for c in checks)
        for model in wave2_models:
            table = model.__table__
            assert inspector.has_table(table.name), f"missing table {table.name}"
            actual_cols = {c["name"]: c for c in inspector.get_columns(table.name)}
            assert set(actual_cols) == set(table.columns.keys()), f"column mismatch on {table.name}"
            rel_errs = relational_contract_errors(inspector, table)
            assert rel_errs == [], f"relational contract errors on {table.name}: {rel_errs}"

    # Exercise incremental 021 -> 020 -> 019 -> 021 parity
    from app.db.models import EquipmentDatasheetRecord, ModelZoneBlob, ReferenceSourceRecord

    wave4_models = (EquipmentDatasheetRecord, ModelZoneBlob)
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "020"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "020"
        assert not inspect(conn).has_table("reference_source_records")

    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "019"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "019"
        inspector = inspect(conn)
        assert not inspector.has_table("equipment_datasheet_records")
        assert not inspector.has_table("model_zone_blobs")

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "021"
        inspector = inspect(conn)
        for model in (*wave4_models, ReferenceSourceRecord):
            table = model.__table__
            assert inspector.has_table(table.name), f"missing table {table.name}"
            actual_cols = {c["name"]: c for c in inspector.get_columns(table.name)}
            assert set(actual_cols) == set(table.columns.keys()), f"column mismatch on {table.name}"
            rel_errs = relational_contract_errors(inspector, table)
            assert rel_errs == [], f"relational contract errors on {table.name}: {rel_errs}"
