"""Database engine selection.

PostgreSQL is fail-closed. SQLite requires an explicit SQLite URL; a database
connection failure must never select or open a different store.
"""

import logging

from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import BACKEND_DIR, settings
from app.core.startup_security import enforce_startup, is_secure_environment

logger = logging.getLogger(__name__)

def _attach_sqlite_pragmas(eng, url: str, *, enforce_foreign_keys: bool = False) -> None:
    if not hasattr(eng, "dispatch"):
        return
    is_mem = url in ("sqlite://", "sqlite:///:memory:") or "mode=memory" in url

    @event.listens_for(eng, "connect")
    def _on_sqlite_connect(connection, record):
        _ = record
        cursor = connection.cursor()
        try:
            if enforce_foreign_keys:
                cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            if not is_mem:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()


def _resolve_engine():
    enforce_startup(settings)
    if settings.LOCAL_POSTGRES_MIGRATION:
        raise RuntimeError('Migration-role configuration cannot start the application engine.')
    url = settings.DATABASE_URL
    # This selection has already passed enforce_startup. It must never enter
    # the historical PostgreSQL-to-development-file fallback branch.
    if settings.LOCAL_SYNTHETIC_DATA_ROOT and url.startswith('sqlite:'):
        extra_kwargs = {"poolclass": StaticPool} if url in ("sqlite://", "sqlite:///:memory:") else {}
        local_engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, **extra_kwargs)
        _attach_sqlite_pragmas(local_engine, url, enforce_foreign_keys=True)
        return local_engine, False
    production = is_secure_environment(settings.ENVIRONMENT)
    if production and not url.startswith("postgresql"):
        raise RuntimeError("Production requires configured PostgreSQL; SQLite is local/demo only.")
    if url.startswith("postgresql"):
        try:
            engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                if settings.LOCAL_SYNTHETIC_DATA_ROOT:
                    suffix=__import__('pathlib').Path(settings.LOCAL_SYNTHETIC_DATA_ROOT).name.removeprefix('synthetic_')
                    identity=conn.execute(text('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()')).one()
                    if tuple(identity)!=('struvocivil_'+suffix,'struvocivil_app_'+suffix.split('_restore_',1)[0],'127.0.0.1',5547):
                        raise RuntimeError('Disposable PostgreSQL identity mismatch')
            logger.info("Connected to PostgreSQL")
            return engine, True
        except Exception as exc:  # pragma: no cover - env dependent
            raise RuntimeError("Configured PostgreSQL is unavailable or mismatched; startup stopped. No SQLite fallback.") from None
    if not url.startswith('sqlite:'):
        raise RuntimeError('Explicit supported database URL required; no fallback.')
    extra_kwargs = {"poolclass": StaticPool} if url in ("sqlite://", "sqlite:///:memory:") else {}
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, **extra_kwargs)
    _attach_sqlite_pragmas(engine, url)
    return engine, False


engine, IS_POSTGRES = _resolve_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
