"""Read-only dependency probes. Configuration is distinct from verified availability."""
from pathlib import Path
import os
import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import BACKEND_DIR, settings
from app.core.startup_security import StartupSecurityError, is_secure_environment
from app.db.session import engine, IS_POSTGRES


def identity_schema_present(connection):
    """Read-only structural prerequisite, NOT grant/audit-transaction qualification."""
    inspector = sa.inspect(connection)
    required = {
        'users': {'id', 'role'},
        'auth_identity_links': {'id', 'issuer', 'subject', 'user_id', 'approved_by', 'audit_id', 'state'},
        'audit_logs': {'id', 'user_id', 'action', 'entity_type', 'entity_id', 'metadata_json'},
    }
    for table, columns in required.items():
        if not inspector.has_table(table) or not columns.issubset({c['name'] for c in inspector.get_columns(table)}):
            return False
    unique = {frozenset(c['column_names']) for c in inspector.get_unique_constraints('auth_identity_links')}
    return {frozenset({'issuer', 'subject'}), frozenset({'issuer', 'user_id'}), frozenset({'audit_id'})}.issubset(unique)


def database_status():
    result = {"backend":"postgresql" if IS_POSTGRES else "sqlite", "status":"UNAVAILABLE", "postgis":False, "schema":"UNKNOWN", "identity_links_schema":"MISSING"}
    try:
        config = Config(); config.set_main_option("script_location",str(BACKEND_DIR / "alembic"))
        heads = set(ScriptDirectory.from_config(config).get_heads())
        with engine.connect() as connection:
            if IS_POSTGRES: connection.execute(sa.text("SET LOCAL statement_timeout = 2000"))
            connection.execute(sa.text("SELECT 1"))
            result["status"] = "AVAILABLE"
            if IS_POSTGRES:
                result["postgis"] = bool(connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='postgis')")).scalar())
            if sa.inspect(connection).has_table("alembic_version"):
                versions = set(connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalars())
                result["schema"] = "CURRENT" if versions == heads else "OUTDATED"
            else: result["schema"] = "MISSING"
            result['identity_links_schema'] = 'PRESENT' if identity_schema_present(connection) else 'MISSING'
            if is_secure_environment(settings.ENVIRONMENT):
                from app.db.models import Base
                from app.db.readiness import schema_contract_errors
                errors = schema_contract_errors(connection, Base.metadata, settings.SECURE_DATA_NAMESPACE, heads)
                result['contract_errors'] = errors
                if errors:
                    result['schema'] = 'MISMATCHED'
    except Exception:
        result["status"] = "UNAVAILABLE"
    return result


def dependency_status():
    from app.services import jobs, storage
    from app.services.ai import gemini
    redis = jobs._get_redis()
    redis_ok = False
    worker_ok = False
    try:
        if redis:
            redis_ok = bool(redis.ping())
            worker_ok = redis_ok and settings.USE_ARQ_WORKER and bool(redis.exists("geoai:worker:health"))
    except Exception: pass
    storage_status = "LOCAL_ONLY"
    try:
        s3 = storage._get_s3()
    except StartupSecurityError:
        s3 = None
        storage_status = "UNAVAILABLE"
    if s3:
        try:
            s3.head_bucket(Bucket=settings.S3_BUCKET)
            storage_status = "AVAILABLE"
        except Exception: storage_status = "UNAVAILABLE"
    elif storage._s3_configured(): storage_status = "UNAVAILABLE"
    local_path = Path(settings.LOCAL_STORAGE_DIR)
    ai_status = gemini.assistant_configuration()
    if ai_status == "CONFIGURED":
        last = gemini.LAST_ASSISTANT_RESULT.get() if gemini.LAST_ASSISTANT_RESULT is not None else None
        current = gemini.assistant_diagnostics()
        ai_status = last["status"] if last and all(last["diagnostics"].get(k)==current[k] for k in ("configuredModel","baseHost","basePath")) else "UNVERIFIED"
    return {"database":database_status(), "redis":{"status":"AVAILABLE" if redis_ok else "UNAVAILABLE"},
        "worker":{"status":"AVAILABLE" if worker_ok else "UNAVAILABLE" if settings.USE_ARQ_WORKER else "INLINE_ONLY","configured":settings.USE_ARQ_WORKER},
        "storage":{"status":storage_status,"mode":"s3" if s3 else "local","localWritable":local_path.is_dir() and os.access(local_path,os.W_OK)},
        "ai":{"provider":"gemini","status":ai_status,"configured":gemini.assistant_configuration()=="CONFIGURED"},
        "cesium":{"status":"CONFIGURED" if settings.CESIUM_ION_READ_TOKEN else "MISSING_CONFIGURATION"}}
