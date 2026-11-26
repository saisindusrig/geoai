"""Gate 2P offline policies. Run only with the guarded Gate 2P test runner."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import subprocess
import sys
import os

import pytest
from fastapi import HTTPException
from app.core.config import Settings, settings
from app.core import startup_security as policy


def proposal(tmp_path, **changes):
    # Pure proposal only; deliberately no store is created in this namespace.
    root = Path(__file__).resolve().parents[2] / '.fresh-local/struvocivil_synthetic'
    values = dict(ENVIRONMENT='staging', SECURE_DATA_NAMESPACE='struvocivil_synthetic',
                  DATABASE_URL='postgresql+psycopg2://runtime@database.invalid/struvocivil_synthetic?sslmode=verify-full',
                  REDIS_URL='rediss://limiter.invalid:6379/1', SECURE_DATA_ROOT=str(root),
                  LOCAL_STORAGE_DIR=str(root / 'scratch'), ASSISTANT_HISTORY_DB=str(root / 'unused-history'),
                  SECURE_STORAGE_BACKEND='gcs', SECURE_STORAGE_BUCKET='struvocivil-synthetic-private',
                  AUTH_REQUIRE_JWT=True, FIREBASE_AUTH_ENABLED=True,
                  FIREBASE_PROJECT_ID='struvocivil-918c9', FIREBASE_AUTH_CREDENTIAL_MODE='adc',
                  APP_SECRET='synthetic-not-a-secret-' + 's' * 40,
                  RATE_LIMITING_ENABLED=True, CORS_ALLOW_NETLIFY=False,
                  NEXT_PUBLIC_APP_URL='https://synthetic.example.invalid', CORS_ALLOWED_ORIGINS='',
                  GEOAI_OFFLINE_PLATFORM_DEMO=False, ASSISTANT_INFERENCE_APPROVED=False,
                  ENGINEERING_AI_BUDGET_APPROVED=False)
    values.update(changes)
    return SimpleNamespace(**values, model_fields_set=set(values))


def test_valid_synthetic_policy_is_not_startup_authorization(tmp_path):
    config = proposal(tmp_path)
    assert policy.configuration_errors(config, config.model_fields_set) == []
    with pytest.raises(policy.StartupSecurityError, match='ADC_IDENTITY_NOT_QUALIFIED'):
        policy.enforce_startup(config)
    assert not Path(config.SECURE_DATA_ROOT).exists()


@pytest.mark.parametrize('environment', ['staging', 'production', 'prod', ' STAGING '])
@pytest.mark.parametrize('field,value,code', [
    ('DATABASE_URL', 'sqlite:///backend/dev.db', 'ISOLATED_POSTGRESQL_REQUIRED'),
    ('DATABASE_URL', '', 'ISOLATED_POSTGRESQL_REQUIRED'),
    ('DATABASE_URL', 'postgresql://runtime@database.invalid/geoai?sslmode=verify-full', 'ISOLATED_POSTGRESQL_REQUIRED'),
    ('DATABASE_URL', 'postgresql://runtime@database.invalid/struvocivil_synthetic', 'ISOLATED_POSTGRESQL_REQUIRED'),
    ('LOCAL_STORAGE_DIR', str(Path(__file__).resolve().parents[1] / 'storage'), 'ISOLATED_DATA_PATHS_REQUIRED'),
    ('SECURE_STORAGE_BACKEND', 'local', 'EXPLICIT_PRIVATE_STORAGE_REQUIRED'),
    ('SECURE_STORAGE_BUCKET', '', 'EXPLICIT_PRIVATE_STORAGE_REQUIRED'),
    ('FIREBASE_AUTH_ENABLED', False, 'FIREBASE_REQUIRED'),
    ('FIREBASE_PROJECT_ID', 'unknown-project', 'FIREBASE_PROJECT_NOT_APPROVED'),
    ('AUTH_REQUIRE_JWT', False, 'AUTH_ENFORCEMENT_REQUIRED'),
    ('REDIS_URL', '', 'SHARED_TLS_LIMITER_REQUIRED'),
    ('REDIS_URL', 'redis://limiter.invalid', 'SHARED_TLS_LIMITER_REQUIRED'),
    ('RATE_LIMITING_ENABLED', False, 'SHARED_LIMITER_REQUIRED'),
    ('GEOAI_OFFLINE_PLATFORM_DEMO', True, 'DEMO_MODE_FORBIDDEN'),
    ('CORS_ALLOW_NETLIFY', True, 'EXPLICIT_HTTPS_ORIGINS_REQUIRED'),
])
def test_insecure_protected_configuration_rejected(tmp_path, environment, field, value, code):
    config = proposal(tmp_path, ENVIRONMENT=environment, **{field: value})
    with pytest.raises(policy.StartupSecurityError, match=code):
        policy.enforce_configuration(config, config.model_fields_set)


def test_defaults_do_not_establish_explicit_configuration(tmp_path):
    config = proposal(tmp_path)
    for field in ['ENVIRONMENT', 'DATABASE_URL', 'LOCAL_STORAGE_DIR', 'REDIS_URL']:
        with pytest.raises(policy.StartupSecurityError, match='EXPLICIT_CONFIGURATION_REQUIRED'):
            policy.enforce_configuration(config, config.model_fields_set - {field})


@pytest.mark.parametrize('root', ['backend', '.fresh-local/gate2k', '.fresh-local/new/../../backend/storage'])
def test_repository_original_and_traversal_roots_rejected(tmp_path, root):
    config = proposal(tmp_path, SECURE_DATA_ROOT=str(Path(__file__).resolve().parents[2] / root))
    with pytest.raises(policy.StartupSecurityError, match='ISOLATED_DATA_PATHS_REQUIRED'):
        policy.enforce_configuration(config, config.model_fields_set)


def test_fresh_namespace_junction_to_original_storage_rejected(tmp_path, monkeypatch):
    config = proposal(tmp_path)
    candidate = Path(config.SECURE_DATA_ROOT)
    original = Path(__file__).resolve().parents[1] / 'storage'
    resolve = Path.resolve
    def redirected(path, *args, **kwargs):
        return original if path == candidate else resolve(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'resolve', redirected)
    # Resolution is synthetic: no actual Windows junction or original I/O.
    with pytest.raises(policy.StartupSecurityError, match='ISOLATED_DATA_PATHS_REQUIRED'):
        policy.enforce_configuration(config, config.model_fields_set)


@pytest.mark.parametrize('initial,process', [
    ({'ENVIRONMENT': 'production'}, {'ENVIRONMENT': 'development'}),
    ({}, {'ENVIRONMENT': 'staging', 'APP_ENV': 'development'}),
    ({}, {'APP_ENV': 'staging'}),
    ({}, {'ENVIRONMENT': 'stagng'}),
    ({}, {'ENVIRONMENT': ''}),
])
def test_conflicting_missing_alias_and_unknown_environment_rejected(initial, process):
    with pytest.raises(policy.StartupSecurityError):
        policy.check_environment_sources(initial, process)


@pytest.mark.parametrize('process', [
    {'K_SERVICE': 'synthetic'}, {'K_SERVICE': 'synthetic', 'ENVIRONMENT': 'development'},
    {'CLOUD_RUN_JOB': 'synthetic', 'ENVIRONMENT': 'development'},
    {'environment': 'staging', 'ENVIRONMENT': 'development'},
])
def test_managed_workload_cannot_default_to_development(process):
    with pytest.raises(policy.StartupSecurityError):
        policy.check_environment_sources({}, process)


def test_error_redacts_url_password_and_paths(tmp_path):
    secret = 'SYNTHETIC_PASSWORD_DO_NOT_ECHO'
    config = proposal(tmp_path, DATABASE_URL=f'sqlite:///{secret}', LOCAL_STORAGE_DIR=str(tmp_path / secret))
    with pytest.raises(policy.StartupSecurityError) as error:
        policy.enforce_configuration(config, config.model_fields_set)
    assert secret not in str(error.value) and str(tmp_path) not in str(error.value)


@pytest.mark.parametrize('overrides', [
    {'GOOGLE_APPLICATION_CREDENTIALS': 'DO_NOT_OPEN'}, {'CLOUDSDK_CONFIG': 'DO_NOT_OPEN'},
    {'FIREBASE_AUTH_EMULATOR_HOST': '127.0.0.1:9099'}, {'GCE_METADATA_HOST': 'invalid'},
    {'GOOGLE_CLOUD_PROJECT': 'wrong-project'},
])
def test_protected_process_overrides_are_rejected_without_discovery(overrides):
    with pytest.raises(policy.StartupSecurityError) as error:
        policy.check_protected_process_environment(overrides)
    assert 'DO_NOT_OPEN' not in str(error.value)


def test_secure_settings_do_not_read_dotenv_or_file_secrets(monkeypatch):
    from pydantic_settings.sources import DotEnvSettingsSource, SecretsSettingsSource
    def forbidden(*a, **k):
        raise AssertionError('Protected settings must not read normal file sources')
    monkeypatch.setenv('ENVIRONMENT', 'staging')
    monkeypatch.setattr(DotEnvSettingsSource, '__call__', forbidden)
    monkeypatch.setattr(SecretsSettingsSource, '__call__', forbidden)
    value = Settings(ENVIRONMENT='staging', DATABASE_URL='synthetic-explicit', _env_file=None)
    assert value.DATABASE_URL == 'synthetic-explicit'


def test_dotenv_cannot_select_protected_environment(tmp_path, monkeypatch):
    file = tmp_path / 'synthetic.env'
    file.write_text('ENVIRONMENT=staging\nDATABASE_URL=sqlite:///wrong.db\n')
    monkeypatch.delenv('ENVIRONMENT', raising=False)
    with pytest.raises(policy.StartupSecurityError, match='ENVIRONMENT_EXPLICIT_REQUIRED'):
        Settings(_env_file=file)


def test_development_settings_and_policy_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv('ENVIRONMENT', 'development')
    value = Settings(_env_file=None)
    policy.enforce_startup(value)
    assert value.FIREBASE_AUTH_ENABLED is False
    assert value.ENVIRONMENT == 'development'


def test_database_resolution_never_creates_engine_when_staging_blocked(monkeypatch):
    from app.db import session
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    forbidden = Mock(side_effect=AssertionError('No engine may be created'))
    monkeypatch.setattr(session, 'create_engine', forbidden)
    with pytest.raises(policy.StartupSecurityError):
        session._resolve_engine()
    forbidden.assert_not_called()


def test_development_postgres_failure_has_no_sqlite_fallback(monkeypatch):
    from app.db import session
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'development')
    monkeypatch.setattr(settings, 'DATABASE_URL', 'postgresql://synthetic.invalid/example')
    synthetic = object()
    create = Mock(side_effect=[OSError('synthetic unavailable'), synthetic])
    monkeypatch.setattr(session, 'create_engine', create)
    with pytest.raises(RuntimeError, match='No SQLite fallback'):
        session._resolve_engine()
    assert create.call_count == 1


def test_protected_postgres_outage_cannot_create_fallback_engine(monkeypatch):
    from app.db import session
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'DATABASE_URL', 'postgresql://synthetic.invalid/new')
    # Only this lower-level outage test stubs admission; no real connection.
    monkeypatch.setattr(session, 'enforce_startup', lambda config: None)
    create = Mock(side_effect=OSError('SYNTHETIC_PASSWORD_MUST_NOT_LEAK'))
    monkeypatch.setattr(session, 'create_engine', create)
    with pytest.raises(RuntimeError, match='startup stopped') as error:
        session._resolve_engine()
    assert create.call_count == 1 and 'SYNTHETIC_PASSWORD' not in str(error.value)


@pytest.mark.parametrize('changes', [
    {'status': 'UNAVAILABLE'}, {'schema': 'MISSING'}, {'schema': 'OUTDATED'},
    {'postgis': False}, {'identity_links_schema': 'MISSING'},
])
def test_protected_init_rejects_dependency_failure_before_seeding(monkeypatch, changes):
    from app.db import init_db
    from app.core import infrastructure
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(init_db, 'IS_POSTGRES', True)
    status = dict(status='AVAILABLE', schema='CURRENT', postgis=True, identity_links_schema='PRESENT')
    monkeypatch.setattr(infrastructure, 'database_status', lambda: {**status, **changes})
    seed = Mock(side_effect=AssertionError('No automatic schema/seed'))
    monkeypatch.setattr(init_db, 'SessionLocal', seed)
    monkeypatch.setattr(init_db.Base.metadata, 'create_all', seed)
    with pytest.raises(RuntimeError, match='identity schema is not ready'):
        init_db.init_db()
    seed.assert_not_called()


def test_protected_init_with_mocked_ready_database_is_read_only(monkeypatch):
    from app.db import init_db
    from app.core import infrastructure
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(init_db, 'IS_POSTGRES', True)
    monkeypatch.setattr(infrastructure, 'database_status', lambda: dict(
        status='AVAILABLE', schema='CURRENT', postgis=True, identity_links_schema='PRESENT'))
    forbidden = Mock(side_effect=AssertionError('No application session or create_all'))
    monkeypatch.setattr(init_db, 'SessionLocal', forbidden)
    monkeypatch.setattr(init_db.Base.metadata, 'create_all', forbidden)
    init_db.init_db()  # Read-only branch only; this is NOT full startup admission.
    forbidden.assert_not_called()


def test_direct_demo_seed_and_sqlite_patch_forbidden(monkeypatch):
    from app.db import demo_seed, init_db
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    db = Mock()
    for action in (lambda: demo_seed.ensure_demo_project_for_user(db, 1),
                   lambda: init_db._seed_dev_user(db), init_db._migrate_sqlite_schema):
        with pytest.raises(policy.StartupSecurityError, match='DEVELOPMENT_INITIALIZATION_FORBIDDEN'):
            action()
    assert not db.method_calls


def test_staging_legacy_identity_token_and_demo_denied_without_data_access(monkeypatch):
    from app.core import security
    from app.api.routes import auth, projects
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'FIREBASE_AUTH_ENABLED', False)
    monkeypatch.setattr(settings, 'AUTH_REQUIRE_JWT', False)
    db = Mock()
    for action in (lambda: security.get_current_user_id('Bearer legacy', 1, db),
                   lambda: security.create_access_token(1), lambda: security.decode_token('legacy'),
                   auth._require_legacy_auth, lambda: projects.get_demo_project(db)):
        with pytest.raises(HTTPException): action()
    assert not db.method_calls
    assert auth.auth_configuration()['mode'] == 'unavailable'
    assert not auth.auth_configuration()['password_login_allowed']


@pytest.mark.parametrize('project,mode,code', [
    ('struvocivil-918c9', 'adc', 'ADC_IDENTITY_NOT_QUALIFIED'),
    ('struvocivil-918c9', 'certificate', 'FIREBASE_VERIFIER_NOT_QUALIFIED'),
    ('unknown-project', 'adc', 'FIREBASE_PROJECT_NOT_APPROVED'),
])
def test_protected_verifier_never_discovers_credentials(monkeypatch, project, mode, code):
    from app.core import firebase_auth
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'FIREBASE_AUTH_ENABLED', True)
    monkeypatch.setattr(settings, 'FIREBASE_PROJECT_ID', project)
    monkeypatch.setattr(settings, 'FIREBASE_AUTH_CREDENTIAL_MODE', mode)
    forbidden = Mock(side_effect=AssertionError('No credential path or SDK discovery'))
    monkeypatch.setattr(firebase_auth, 'Path', forbidden)
    monkeypatch.setattr(firebase_auth.importlib.util, 'find_spec', forbidden)
    assert firebase_auth.readiness()['code'] == code
    with pytest.raises(HTTPException): firebase_auth._sdk_verify('synthetic')
    with pytest.raises(HTTPException): firebase_auth.verify_identity('synthetic')
    forbidden.assert_not_called()


def test_protected_private_storage_and_history_refuse_before_io(monkeypatch):
    from app.services import storage
    from app.services.assistant import site_store, workspace_history
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    forbidden = Mock(side_effect=AssertionError('No filesystem/SDK storage access'))
    monkeypatch.setattr(site_store.sqlite3, 'connect', forbidden)
    for action in (storage._get_s3, workspace_history.path,
                   lambda: site_store.history(1), lambda: storage._ensure_bucket(Mock(), 'synthetic')):
        with pytest.raises(policy.StartupSecurityError): action()
    forbidden.assert_not_called()


@pytest.mark.parametrize('enabled', [True, False])
def test_staging_limiter_never_uses_memory(monkeypatch, enabled):
    from app.services import rate_limit
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'RATE_LIMITING_ENABLED', enabled)
    monkeypatch.setattr(rate_limit, '_redis_incr', lambda *args: -1)
    memory = Mock(side_effect=AssertionError('No memory fallback'))
    monkeypatch.setattr(rate_limit, '_memory_incr', memory)
    with pytest.raises(HTTPException) as error: rate_limit.check_rate_limit('auth.login')
    assert error.value.status_code == 503
    memory.assert_not_called()


def test_staging_limiter_operation_error_is_sanitized_and_denied(monkeypatch):
    from app.services import rate_limit
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'RATE_LIMITING_ENABLED', True)
    monkeypatch.setattr(rate_limit, '_redis_incr', Mock(side_effect=OSError('SYNTHETIC_CONNECTION_SECRET')))
    with pytest.raises(HTTPException) as error:
        rate_limit.check_rate_limit('auth.login')
    assert error.value.status_code == 503
    assert 'SYNTHETIC_CONNECTION_SECRET' not in error.value.detail


@pytest.mark.parametrize('complete,unique', [(False, False), (True, False), (True, True)])
def test_identity_schema_prerequisite_checks_real_isolated_tables(complete, unique):
    from sqlalchemy import create_engine, Column, Integer, String, Table, MetaData, UniqueConstraint
    from app.core.infrastructure import identity_schema_present
    engine = create_engine('sqlite:///:memory:')
    metadata = MetaData()
    Table('users', metadata, Column('id', Integer, primary_key=True), Column('role', String))
    Table('audit_logs', metadata, *[Column(c, String) for c in
          ('id', 'user_id', 'action', 'entity_type', 'entity_id', 'metadata_json')])
    columns = ['id', 'issuer', 'subject', 'user_id', 'approved_by', 'audit_id', 'state']
    constraints = [UniqueConstraint('issuer', 'subject'), UniqueConstraint('issuer', 'user_id'),
                   UniqueConstraint('audit_id')] if unique else []
    Table('auth_identity_links', metadata, *[Column(c, String) for c in (columns if complete else columns[:-1])], *constraints)
    metadata.create_all(engine)  # Synthetic schema only, no user/link/audit rows.
    with engine.connect() as connection:
        assert identity_schema_present(connection) is (complete and unique)
    engine.dispose()


def test_staging_cors_has_no_implicit_localhost_or_wildcard(monkeypatch):
    from app.core import cors
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'staging')
    monkeypatch.setattr(settings, 'NEXT_PUBLIC_APP_URL', 'https://synthetic.example.invalid')
    monkeypatch.setattr(settings, 'CORS_ALLOWED_ORIGINS', '')
    monkeypatch.setattr(settings, 'CORS_ALLOW_NETLIFY', True)
    assert cors.build_cors_origins() == ['https://synthetic.example.invalid']
    assert cors.build_cors_origin_regex() is None


def test_real_entry_import_rejects_before_database_sdk_or_directory_io(tmp_path):
    code = '''
import sys
def audit(event, args):
    if event.startswith('socket.') or event in ('os.mkdir', 'os.rename', 'os.remove'):
        raise AssertionError('Unexpected startup side effect')
    if event == 'import' and args[0].split('.')[0] in {'sqlalchemy','firebase_admin','boto3'}:
        raise AssertionError('Dependency imported before admission')
sys.addaudithook(audit)
from app.core.startup_security import StartupSecurityError
try:
    import app.main
except StartupSecurityError as exc:
    print(str(exc))
else:
    raise AssertionError('Insecure staging imported successfully')
'''
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('FIREBASE', 'GOOGLE', 'CLOUDSDK', 'APP_ENV', 'GEOAI_ENVIRONMENT'))}
    env.update(ENVIRONMENT='staging', DATABASE_URL='sqlite:///SYNTHETIC_SECRET_DO_NOT_ECHO.db', PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run([sys.executable, '-B', '-c', code], env=env,
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert 'STARTUP_CONFIGURATION_REJECTED' in result.stdout
    assert 'SYNTHETIC_SECRET_DO_NOT_ECHO' not in result.stdout + result.stderr
