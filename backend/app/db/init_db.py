"""Create tables and seed baseline data (dev user, default rates, templates).

In production with PostGIS, prefer `alembic upgrade head`; this module is the
idempotent dev path that also runs on SQLite fallback.
"""

import logging

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.startup_security import is_secure_environment, require_development
from app.db.models import Base, ProjectTemplate, RateItem, User
from app.db.session import IS_POSTGRES, SessionLocal, engine

logger = logging.getLogger(__name__)

DEMO_PROJECT_ID = 5

DEFAULT_RATES = [
    # (item_code, item_name, unit, rate INR)
    ("CONC-M25", "Concrete M25 (supply + place)", "m3", 7500.0),
    ("CONC-M35", "Concrete M35 (supply + place)", "m3", 8500.0),
    ("STEEL-FE500", "Reinforcement steel Fe500", "kg", 75.0),
    ("CEMENT-BAG", "Cement bag 50kg (OPC 43)", "bag", 420.0),
    ("EXC-SOIL", "Excavation in ordinary soil", "m3", 250.0),
    ("BACKFILL", "Backfill with compaction", "m3", 180.0),
    ("FORMWORK", "Formwork / shuttering", "sqm", 650.0),
    ("ASPHALT", "Asphalt / bituminous concrete", "m3", 11000.0),
    ("PIPE-RCC-600", "RCC pipe 600mm dia", "m", 2200.0),
    ("PIPE-HDPE-300", "HDPE pipe 300mm dia", "m", 1400.0),
    ("BEDDING-SAND", "Sand bedding for pipes", "m3", 900.0),
    ("ROAD-BASE", "Granular sub-base / WMM", "m3", 1800.0),
    ("BARRIER", "Crash barrier / parapet", "m", 3500.0),
]

DEFAULT_TEMPLATES = [
    ("flyover", "Default 4-lane flyover", {
        "length_m": 500, "deck_width_m": 16, "lanes": 4, "clearance_m": 5.5,
        "pier_spacing_m": 30, "deck_thickness_m": 0.6, "concrete_grade": "M35",
        "steel_grade": "Fe500", "asphalt_thickness_mm": 80,
        "foundation_depth_m_assumed": 8,
    }),
    ("building", "Default G+3 building massing", {
        "builtup_area_sqm": 400, "floors": 4, "floor_height_m": 3.2,
        "slab_thickness_m": 0.15, "column_grid_m": 5, "concrete_grade": "M25",
        "steel_grade": "Fe500", "foundation_factor": 0.3,
    }),
    ("pipeline", "Default 600mm drainage line", {
        "pipe_diameter_mm": 600, "trench_width_m": 1.2, "trench_depth_m": 2.0,
        "bedding_thickness_m": 0.15, "pipe_material": "RCC",
        "manhole_spacing_m": 30,
    }),
    ("road", "Default 2-lane road segment", {
        "road_width_m": 7.5, "lanes": 2, "asphalt_thickness_mm": 80,
        "base_thickness_mm": 250, "shoulder_width_m": 1.5,
    }),
]


def _migrate_sqlite_schema() -> None:
    """Add columns/tables missing from older SQLite dev databases."""
    require_development(settings)
    if IS_POSTGRES:
        return
    with engine.connect() as conn:
        has_users = conn.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'")
        ).fetchone()
        if has_users:
            rows = conn.execute(text("PRAGMA table_info(users)")).fetchall()
            user_cols = {row[1] for row in rows}
            if "password_hash" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))
            if "role" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'user' NOT NULL"))
                conn.execute(text("UPDATE users SET role = 'admin' WHERE id = 1"))
            if "plan" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN plan VARCHAR(20) DEFAULT 'free' NOT NULL"))
                conn.execute(text("UPDATE users SET plan = 'admin' WHERE role = 'admin'"))
            if "preferences_json" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN preferences_json JSON"))
            if "billing_profile_json" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN billing_profile_json JSON"))
        has_rates = conn.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rate_items'")
        ).fetchone()
        if has_rates:
            rate_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(rate_items)")).fetchall()}
            if "user_id" not in rate_cols:
                conn.execute(text("ALTER TABLE rate_items ADD COLUMN user_id INTEGER"))
        has_projects = conn.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'")
        ).fetchone()
        if not has_projects:
            conn.commit()
            return
        rows = conn.execute(text("PRAGMA table_info(projects)")).fetchall()
        existing = {row[1] for row in rows}
        additions = {
            "folder_id": "INTEGER",
            "engineering_crs_epsg": "INTEGER",
            "accuracy_tier": "VARCHAR(32) DEFAULT 'visual'",
            "origin_lat": "FLOAT",
            "origin_lng": "FLOAT",
            "offset_e_m": "FLOAT",
            "offset_n_m": "FLOAT",
            "offset_h_m": "FLOAT",
            "survey_mode_enabled": "BOOLEAN DEFAULT 0",
        }
        for col, ddl in additions.items():
            if col not in existing:
                conn.execute(text(f"ALTER TABLE projects ADD COLUMN {col} {ddl}"))
        for table_name in ("quantity_estimates", "generated_files"):
            exists = conn.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table_name},
            ).fetchone()
            if not exists:
                continue
            table_cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()}
            if "model_revision_id" not in table_cols:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN model_revision_id INTEGER"))
        for cad_table in (
            "cad_document_blobs",
            "cad_command_journal",
            "cad_external_refs",
            "cad_sheet_publications",
        ):
            exists = conn.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": cad_table},
            ).fetchone()
            if not exists:
                continue
            cad_cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({cad_table})")).fetchall()}
            if "studio_id" not in cad_cols:
                conn.execute(text(f"ALTER TABLE {cad_table} ADD COLUMN studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL"))
        has_cad_locks = conn.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cad_entity_locks'")
        ).fetchone()
        if has_cad_locks:
            lock_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(cad_entity_locks)")).fetchall()}
            if "studio_id" not in lock_cols:
                conn.execute(text("ALTER TABLE cad_entity_locks ADD COLUMN studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL"))
            else:
                conn.execute(text("UPDATE cad_entity_locks SET studio_id = 'architecture' WHERE studio_id IS NULL"))
        conn.commit()


def _seed_dev_user(db: Session) -> None:
    """Local dev only — production users register via /api/auth/register."""
    require_development(settings)
    if db.query(User).count() == 0:
        db.add(User(id=1, name="Dev User", email="dev@example.com", role="admin", plan="admin"))
        db.flush()
        return
    dev_user = db.get(User, 1)
    if dev_user is not None:
        if not dev_user.role or dev_user.role == "user":
            dev_user.role = "admin"
        if not dev_user.plan or dev_user.plan == "free":
            if dev_user.role == "admin":
                dev_user.plan = "admin"


def init_db() -> None:
    if settings.LOCAL_SYNTHETIC_DATA_ROOT:
        if IS_POSTGRES:
            from alembic.config import Config
            from alembic.script import ScriptDirectory
            from app.core.config import BACKEND_DIR
            from app.db.readiness import schema_contract_errors
            from pathlib import Path
            migration_config=Config()
            migration_config.set_main_option('script_location',str(BACKEND_DIR/'alembic'))
            heads=set(ScriptDirectory.from_config(migration_config).get_heads())
            expected='struvocivil_'+Path(settings.LOCAL_SYNTHETIC_DATA_ROOT).name.removeprefix('synthetic_')
            with engine.connect() as connection:
                errors=schema_contract_errors(connection,Base.metadata,expected,heads)
            if errors:raise RuntimeError('Disposable PostgreSQL migrations/schema not current; no startup DDL or seeding.')
            return
        # A new disposable SQLite development schema, not a PG migration or
        # protected deployment. Existing metadata events install immutable and
        # cross-project guards. No demo users/projects/history are seeded.
        require_development(settings)
        Base.metadata.create_all(bind=engine)
        return
    if is_secure_environment(settings.ENVIRONMENT):
        from app.core.infrastructure import database_status
        status = database_status()
        if (not IS_POSTGRES or status["status"] != "AVAILABLE" or status["schema"] != "CURRENT"
                or not status["postgis"] or status.get('identity_links_schema') != 'PRESENT'):
            raise RuntimeError("Protected database/PostGIS/migration/identity schema is not ready; run reviewed provisioning before startup.")
        return
    if IS_POSTGRES:
        # Create newly introduced tables before adding a foreign-key column on
        # an already-existing projects table.
        Base.metadata.create_all(bind=engine, tables=[t for t in Base.metadata.sorted_tables if not t.info.get("stage1")])
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
            conn.commit()
            # Add survey columns to existing projects table if missing
            for col_sql in (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'user' NOT NULL",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS plan VARCHAR(20) DEFAULT 'free' NOT NULL",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS preferences_json JSONB",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS billing_profile_json JSONB",
                "ALTER TABLE rate_items ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS folder_id INTEGER REFERENCES project_folders(id) ON DELETE SET NULL",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS engineering_crs_epsg INTEGER",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS accuracy_tier VARCHAR(32) DEFAULT 'visual'",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS origin_lat DOUBLE PRECISION",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS origin_lng DOUBLE PRECISION",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS offset_e_m DOUBLE PRECISION",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS offset_n_m DOUBLE PRECISION",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS offset_h_m DOUBLE PRECISION",
                "ALTER TABLE projects ADD COLUMN IF NOT EXISTS survey_mode_enabled BOOLEAN DEFAULT FALSE",
                "ALTER TABLE quantity_estimates ADD COLUMN IF NOT EXISTS model_revision_id INTEGER REFERENCES model_revisions(id)",
                "ALTER TABLE generated_files ADD COLUMN IF NOT EXISTS model_revision_id INTEGER REFERENCES model_revisions(id)",
                "ALTER TABLE cad_document_blobs ADD COLUMN IF NOT EXISTS studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL",
                "ALTER TABLE cad_command_journal ADD COLUMN IF NOT EXISTS studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL",
                "ALTER TABLE cad_external_refs ADD COLUMN IF NOT EXISTS studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL",
                "ALTER TABLE cad_sheet_publications ADD COLUMN IF NOT EXISTS studio_id VARCHAR(32) DEFAULT 'architecture' NOT NULL",
                "ALTER TABLE cad_entity_locks ADD COLUMN IF NOT EXISTS studio_id VARCHAR(32) DEFAULT 'architecture'",
                "UPDATE cad_entity_locks SET studio_id = 'architecture' WHERE studio_id IS NULL",
                "ALTER TABLE cad_entity_locks ALTER COLUMN studio_id SET DEFAULT 'architecture'",
                "ALTER TABLE cad_entity_locks ALTER COLUMN studio_id SET NOT NULL",
            ):
                conn.execute(text(col_sql))
            conn.commit()
    _migrate_sqlite_schema()
    if IS_POSTGRES:
        # Stage 1 foundation is installed by audited Alembic migrations on PostgreSQL.
        Base.metadata.create_all(bind=engine, tables=[t for t in Base.metadata.sorted_tables if not t.info.get("stage1")])
    else:
        Base.metadata.create_all(bind=engine, checkfirst=True)

    db: Session = SessionLocal()
    try:
        if not settings.AUTH_REQUIRE_JWT:
            _seed_dev_user(db)
        if db.query(RateItem).count() == 0:
            for code, name, unit, rate in DEFAULT_RATES:
                db.add(RateItem(region="default", item_code=code, item_name=name, unit=unit, rate=rate))
        if db.query(ProjectTemplate).count() == 0:
            for ptype, name, params in DEFAULT_TEMPLATES:
                db.add(ProjectTemplate(project_type=ptype, name=name, default_parameters_json=params))
        # Demo seeding is disabled so deleted projects or fresh workspaces never
        # auto-populate synthetic demo projects.
        db.commit()
        logger.info("Database initialized (postgis=%s)", IS_POSTGRES)
    finally:
        db.close()
