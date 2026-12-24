"""Disposable PostgreSQL 17.11 qualification driver for Track 4 pipeline concurrency tests.

Run in the same shell session as ``scripts/local_postgres_trial.py ensure``.
Creates a fresh disposable database + least-privilege migrate/app roles, runs
Alembic 001 -> 016 (with a pre-015 owner-backfill seed row), executes
``backend/tests/test_pipeline_postgres_concurrency.py``, and drops the DB & roles.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg2
from psycopg2 import sql
import sqlalchemy as sa
from sqlalchemy.engine import URL

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
OUT = REPO / "docs/release-phase-c/application-qualification"
OUT.mkdir(parents=True, exist_ok=True)
CLUSTER = REPO / ".local-development/synthetic_20261027b0000001"


def main() -> int:
    for p in (CLUSTER, CLUSTER / "postgres-admin.json", CLUSTER / "pgdata"):
        if p.is_symlink() or p.is_junction():
            raise RuntimeError("Linked synthetic path denied")
    cfg = json.loads((CLUSTER / "postgres-admin.json").read_text())
    if cfg["bootstrap"]["user"] != "struvocivil_trial_bootstrap":
        raise RuntimeError("Unexpected cluster identity")

    tag = uuid.uuid4().hex[:16]
    work = REPO / ".local-development" / f"synthetic_{tag}"
    work.mkdir(exist_ok=False)
    db_name = f"struvocivil_{tag}"
    roles = {k: f"struvocivil_{k}_{tag}" for k in ("migrate", "app")}
    passwords = {k: secrets.token_hex(32) for k in roles}

    def admin(database: str = "postgres"):
        if database not in {"postgres", db_name}:
            raise RuntimeError("Unexpected database")
        conn = psycopg2.connect(
            host="127.0.0.1",
            port=5547,
            dbname=database,
            user=cfg["bootstrap"]["user"],
            password=cfg["bootstrap"]["password"],
            connect_timeout=5,
        )
        conn.autocommit = True
        return conn

    def make_url(kind: str) -> str:
        return URL.create(
            "postgresql+psycopg2",
            username=roles[kind],
            password=passwords[kind],
            host="127.0.0.1",
            port=5547,
            database=db_name,
        ).render_as_string(hide_password=False)

    exit_code = 1
    cleanup: dict[str, bool] = {}
    try:
        c = admin()
        try:
            with c.cursor() as q:
                for kind, role in roles.items():
                    q.execute(
                        sql.SQL(
                            "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT PASSWORD %s"
                        ).format(sql.Identifier(role)),
                        (passwords[kind],),
                    )
                q.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(db_name), sql.Identifier(roles["migrate"])))
                q.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db_name)))
                q.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db_name), sql.Identifier(roles["app"])))
        finally:
            c.close()

        c = admin(db_name)
        try:
            with c.cursor() as q:
                q.execute("CREATE EXTENSION IF NOT EXISTS postgis")
                q.execute("CREATE EXTENSION IF NOT EXISTS postgis_raster")
        finally:
            c.close()

        migrate_url = make_url("migrate")
        app_url = make_url("app")

        sys.path.insert(0, str(BACKEND))
        from alembic import command as alembic_command
        from alembic.config import Config as AlembicConfig

        os.environ["DATABASE_URL"] = migrate_url
        alembic_cfg = AlembicConfig()
        alembic_cfg.set_main_option("script_location", str(BACKEND / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", migrate_url)

        # Upgrade to 014, seed one pre-015 project to verify owner backfill, then upgrade to head (016)
        alembic_command.upgrade(alembic_cfg, "014")
        eng = sa.create_engine(migrate_url)
        try:
            with eng.begin() as conn:
                uid = conn.execute(
                    sa.text(
                        "INSERT INTO users (name, email, role, plan) VALUES ('Pre015', 'pre015@example.invalid', 'user', 'pro') RETURNING id"
                    )
                ).scalar_one()
                conn.execute(
                    sa.text(
                        "INSERT INTO projects (user_id, name, project_type, status, units, accuracy_tier, survey_mode_enabled) "
                        "VALUES (:uid, 'PRE_015_BACKFILL_SEED', 'building', 'draft', 'metric', 'visual', false)"
                    ),
                    {"uid": uid},
                )
        finally:
            eng.dispose()

        alembic_command.upgrade(alembic_cfg, "head")

        eng = sa.create_engine(migrate_url)
        try:
            with eng.begin() as conn:
                conn.execute(sa.text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
                conn.execute(sa.text(f'GRANT USAGE ON SCHEMA public TO "{roles["app"]}"'))
                conn.execute(sa.text(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO "{roles["app"]}"'))
                conn.execute(sa.text(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO "{roles["app"]}"'))
                conn.execute(sa.text(f'ALTER DEFAULT PRIVILEGES FOR ROLE "{roles["migrate"]}" IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO "{roles["app"]}"'))
                conn.execute(sa.text(f'ALTER DEFAULT PRIVILEGES FOR ROLE "{roles["migrate"]}" IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO "{roles["app"]}"'))
                conn.execute(sa.text(f'REVOKE ALL ON alembic_version FROM "{roles["app"]}"'))
                conn.execute(sa.text(f'GRANT SELECT ON alembic_version TO "{roles["app"]}"'))
        finally:
            eng.dispose()

        child_env = {
            **{k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT"}},
            "PYTHONPATH": str(BACKEND),
            "ENVIRONMENT": "development",
            "DATABASE_URL": app_url,
            "PIPELINE_PG_APP_URL": app_url,
            "PIPELINE_PG_MIGRATE_URL": migrate_url,
            "PIPELINE_PG_DB_NAME": db_name,
            "PIPELINE_PG_WORK_DIR": str(work),
            "LOCAL_SYNTHETIC_DATA_ROOT": str(work),
            "LOCAL_STORAGE_DIR": str(work / "private-files"),
            "ASSISTANT_HISTORY_DB": str(work / "assistant.sqlite"),
            "AUTH_REQUIRE_JWT": "true",
            "FIREBASE_AUTH_ENABLED": "false",
            "APP_SECRET": secrets.token_hex(32),
            "USE_ARQ_WORKER": "false",
            "ASSISTANT_INFERENCE_APPROVED": "false",
            "ENGINEERING_AI_BUDGET_APPROVED": "false",
            "GEOAI_OFFLINE_PLATFORM_DEMO": "false",
            "RATE_LIMITING_ENABLED": "false",
            "USAGE_LIMITS_ENABLED": "false",
            "TEMP": str(work),
            "TMP": str(work),
            "HOME": str(work),
            "USERPROFILE": str(work),
        }

        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(BACKEND / "tests/test_pipeline_postgres_concurrency.py"), "-v", "--tb=short", "--noconftest"],
            cwd=str(work),
            env=child_env,
        )
        exit_code = int(proc.returncode)
    finally:
        c = admin()
        try:
            with c.cursor() as q:
                q.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                    (db_name,),
                )
                q.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(db_name)))
                for role in roles.values():
                    q.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
                q.execute("SELECT count(*) FROM pg_database WHERE datname = %s", (db_name,))
                absent_db = q.fetchone()[0] == 0
                q.execute("SELECT count(*) FROM pg_roles WHERE rolname = ANY(%s)", (list(roles.values()),))
                absent_roles = q.fetchone()[0] == 0
                cleanup = {"database_absent": absent_db, "roles_absent": absent_roles}
        finally:
            c.close()
        shutil.rmtree(work, ignore_errors=True)
        summary = {"database": db_name, "exit_code": exit_code, "cleanup": cleanup}
        (OUT / "postgres-pipeline-results.json").write_text(json.dumps(summary, indent=2))
        print(json.dumps(summary))

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
