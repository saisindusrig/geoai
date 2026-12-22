"""Offline startup admission. No settings, SDK, database or storage imports.

Passing syntax checks never qualifies infrastructure. Unimplemented protected
dependencies are blockers in code, not operator-settable 'qualified' booleans.
"""
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

SECURE_ENVIRONMENTS = frozenset({'staging', 'production', 'prod'})
APPROVED_FIREBASE_PROJECT = 'struvocivil-918c9'


class StartupSecurityError(RuntimeError):
    """Only fixed codes/field names; never echo configuration values."""


def environment_name(value):
    name = str(value).strip().lower()
    if name not in SECURE_ENVIRONMENTS | {'development'}:
        raise StartupSecurityError('ENVIRONMENT_INVALID: explicitly select development, staging or production.')
    return name


def is_secure_environment(value):
    return environment_name(value) in SECURE_ENVIRONMENTS


def check_environment_sources(initial, process):
    """Evaluate process/init selectors before loading any dotenv or secret file."""
    folded = {}
    for key, value in process.items():
        name = key.upper()
        if name in folded and folded[name] != value:
            raise StartupSecurityError('CONFIGURATION_SOURCE_CONFLICT: remove case-ambiguous process settings.')
        folded[name] = value
    selectors = [v for source in (initial, process) for k, v in source.items()
                 if k.upper() == 'ENVIRONMENT']
    aliases = [v for k, v in process.items() if k.upper() in {'APP_ENV', 'GEOAI_ENVIRONMENT'}]
    names = [environment_name(v) for v in selectors + aliases]
    canonical = lambda n: 'production' if n == 'prod' else n
    if len({canonical(n) for n in names}) > 1:
        raise StartupSecurityError('ENVIRONMENT_CONFLICT: remove conflicting environment selectors.')
    if aliases and not selectors:
        raise StartupSecurityError('ENVIRONMENT_EXPLICIT_REQUIRED: use ENVIRONMENT, not an alias.')
    if process.get('K_SERVICE') or process.get('CLOUD_RUN_JOB'):
        if not selectors or not names or names[0] == 'development':
            raise StartupSecurityError('MANAGED_ENVIRONMENT_REQUIRED: explicitly select staging/production for a managed workload.')
    return names[0] if names else None


def check_protected_process_environment(process):
    forbidden = {'GOOGLE_APPLICATION_CREDENTIALS', 'CLOUDSDK_CONFIG', 'CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE',
                 'FIREBASE_AUTH_EMULATOR_HOST', 'GCE_METADATA_HOST', 'GCE_METADATA_ROOT', 'GCE_METADATA_IP'}
    values = {k.upper(): v for k, v in process.items()}
    if any(values.get(key) for key in forbidden):
        raise StartupSecurityError('CREDENTIAL_OVERRIDE_FORBIDDEN: remove ambient credential/emulator/metadata overrides.')
    for key in ('GOOGLE_CLOUD_PROJECT', 'GCLOUD_PROJECT', 'GCP_PROJECT'):
        if values.get(key) and values[key] != APPROVED_FIREBASE_PROJECT:
            raise StartupSecurityError('PROJECT_ENVIRONMENT_CONFLICT: use only the explicitly approved project.')


def local_process_environment(initial,process):
    """Only the explicitly selected disposable demo may carry emulator env."""
    merged={**process,**initial}
    if str(merged.get('LOCAL_FIREBASE_EMULATOR','')).lower() not in {'true','1'}:
        return process
    root=Path(str(merged.get('LOCAL_SYNTHETIC_DATA_ROOT','')))
    repo=Path(__file__).resolve().parents[3]
    if (merged.get('ENVIRONMENT')!='development' or root.parent!=repo/'.local-development'
            or not re.fullmatch(r'synthetic_[a-f0-9]{16}',root.name) or root.resolve()!=root
            or merged.get('FIREBASE_PROJECT_ID')!='demo-struvocivil-local'
            or merged.get('FIREBASE_AUTH_CREDENTIAL_MODE')!='emulator'
            or process.get('FIREBASE_AUTH_EMULATOR_HOST')!='127.0.0.1:9099'):
        raise StartupSecurityError('LOCAL_EMULATOR_SOURCE_REJECTED')
    return {k:v for k,v in process.items() if k!='FIREBASE_AUTH_EMULATOR_HOST'}


def local_emulator_allowed(config):
    return (getattr(config,'LOCAL_FIREBASE_EMULATOR',False)
            and environment_name(config.ENVIRONMENT)=='development'
            and bool(getattr(config,'LOCAL_SYNTHETIC_DATA_ROOT',''))
            and config.AUTH_REQUIRE_JWT and config.FIREBASE_AUTH_ENABLED
            and config.FIREBASE_PROJECT_ID=='demo-struvocivil-local'
            and config.FIREBASE_AUTH_CREDENTIAL_MODE=='emulator'
            and not config.FIREBASE_AUTH_CREDENTIALS_FILE)


def _inside(path, parent):
    return path == parent or path.is_relative_to(parent)


def staging_cloud_run_admitted(config):
    """Explicit opt-in for Cloud Run staging (built-in JWT, Cloud SQL, GCS, no Redis)."""
    return (
        environment_name(config.ENVIRONMENT) == 'staging'
        and bool(getattr(config, 'STAGING_CLOUD_RUN_ADMISSION', False))
        and bool(config.AUTH_REQUIRE_JWT)
        and not bool(config.USE_ARQ_WORKER)
        and getattr(config, 'SECURE_STORAGE_BACKEND', '') == 'gcs'
        and getattr(config, 'SECURE_STORAGE_BUCKET', '') == 'struvocivil-staging-files-asia-south1'
        and str(getattr(config, 'DATABASE_URL', '')).startswith(('postgresql://', 'postgresql+psycopg2://'))
    )


def configuration_errors(config, explicit_fields):
    """Pure policy checks on synthetic or real settings; performs no I/O writes."""
    if not is_secure_environment(config.ENVIRONMENT):
        return []
    staging_admitted = staging_cloud_run_admitted(config)
    errors = []
    required = {'ENVIRONMENT', 'DATABASE_URL', 'LOCAL_STORAGE_DIR',
                'ASSISTANT_HISTORY_DB', 'SECURE_DATA_ROOT', 'SECURE_DATA_NAMESPACE',
                'SECURE_STORAGE_BACKEND', 'SECURE_STORAGE_BUCKET', 'AUTH_REQUIRE_JWT',
                'APP_SECRET', 'NEXT_PUBLIC_APP_URL', 'RATE_LIMITING_ENABLED'}
    if not staging_admitted:
        required |= {'REDIS_URL', 'FIREBASE_AUTH_ENABLED', 'FIREBASE_PROJECT_ID'}
    if not required.issubset(explicit_fields):
        errors.append('EXPLICIT_CONFIGURATION_REQUIRED')
    namespace = config.SECURE_DATA_NAMESPACE
    if not re.fullmatch(r'struvocivil_[a-z][a-z0-9_]{2,48}', namespace):
        errors.append('FRESH_NAMESPACE_REQUIRED')
    try:
        db = urlsplit(config.DATABASE_URL)
        query = parse_qs(db.query, keep_blank_values=True)
        if staging_admitted:
            # Allow Cloud SQL Unix socket (?host=/cloudsql/...) or standard SSL Postgres URL in staging.
            if db.scheme not in {'postgresql', 'postgresql+psycopg2'} or db.fragment or not db.path.strip('/'):
                errors.append('ISOLATED_POSTGRESQL_REQUIRED')
        elif (db.scheme not in {'postgresql', 'postgresql+psycopg2'} or not db.hostname
                or db.fragment or unquote(db.path) != '/' + namespace
                or query.get('sslmode') != ['verify-full']
                # libpq query parameters can replace the reviewed URL target,
                # identity or TLS behavior. Admit only these explicit options.
                or set(query) - {'sslmode', 'sslrootcert', 'connect_timeout'}
                or any(len(v) != 1 or not v[0] for v in query.values())
                or ('connect_timeout' in query and not re.fullmatch(r'[1-9][0-9]?', query['connect_timeout'][0]))):
            errors.append('ISOLATED_POSTGRESQL_REQUIRED')
    except (ValueError, TypeError):
        errors.append('ISOLATED_POSTGRESQL_REQUIRED')
    if not staging_admitted:
        try:
            redis = urlsplit(config.REDIS_URL)
            if redis.scheme != 'rediss' or not redis.hostname or redis.fragment:
                errors.append('SHARED_TLS_LIMITER_REQUIRED')
        except (ValueError, TypeError):
            errors.append('SHARED_TLS_LIMITER_REQUIRED')
    repo = Path(__file__).resolve().parents[3]
    try:
        root = Path(config.SECURE_DATA_ROOT)
        if not root.is_absolute() or root == Path(root.anchor) or '..' in root.parts:
            raise ValueError()
        root = root.resolve()
        # Inside this checkout only a NEW namespace is eligible. Gate 2K and
        # all original source/storage/database trees remain excluded.
        # Do not resolve the expected path as well: a junction into original
        # backend/storage must not make both sides equal and pass admission.
        if repo != Path(repo.anchor) and _inside(root, repo) and root != repo / '.fresh-local' / namespace:
            raise ValueError()
        for raw in (config.LOCAL_STORAGE_DIR, config.ASSISTANT_HISTORY_DB):
            child = Path(raw)
            if (not child.is_absolute() or '..' in child.parts
                    or child.resolve() == root or not child.resolve().is_relative_to(root)):
                raise ValueError()
    except (ValueError, OSError, TypeError):
        errors.append('ISOLATED_DATA_PATHS_REQUIRED')
    if (config.SECURE_STORAGE_BACKEND != 'gcs' or
            not re.fullmatch(r'struvocivil-[a-z0-9-]{3,50}', config.SECURE_STORAGE_BUCKET)):
        errors.append('EXPLICIT_PRIVATE_STORAGE_REQUIRED')
    if not config.AUTH_REQUIRE_JWT:
        errors.append('AUTH_ENFORCEMENT_REQUIRED')
    if 'DEV_MOCK_USER_ROLE' in explicit_fields:
        errors.append('DEVELOPMENT_IDENTITY_FORBIDDEN')
    if not staging_admitted:
        if not config.FIREBASE_AUTH_ENABLED:
            errors.append('FIREBASE_REQUIRED')
        if config.FIREBASE_PROJECT_ID != APPROVED_FIREBASE_PROJECT:
            errors.append('FIREBASE_PROJECT_NOT_APPROVED')
    if config.FIREBASE_AUTH_CREDENTIAL_MODE not in {'certificate', 'adc', 'managed_cloud_run'}:
        errors.append('FIREBASE_CREDENTIAL_MODE_UNSUPPORTED')
    if getattr(config, 'FIREBASE_MANAGED_ENABLED', False) and config.FIREBASE_AUTH_CREDENTIAL_MODE != 'managed_cloud_run':
        errors.append('MANAGED_MODE_CONFLICT')
    if getattr(config, 'FIREBASE_AUTH_CREDENTIALS_FILE', ''):
        errors.append('PROTECTED_CREDENTIAL_FILE_FORBIDDEN')
    if getattr(config, 'S3_ACCESS_KEY', '') or getattr(config, 'S3_SECRET_KEY', ''):
        errors.append('LEGACY_STORAGE_CREDENTIALS_FORBIDDEN')
    if not config.RATE_LIMITING_ENABLED:
        errors.append('SHARED_LIMITER_REQUIRED')
    if config.APP_SECRET in {'dev-secret-change-me', 'change-me-in-production'} or len(config.APP_SECRET.strip()) < 32:
        errors.append('NONDEFAULT_APP_SECRET_REQUIRED')
    if config.CORS_ALLOW_NETLIFY:
        errors.append('EXPLICIT_HTTPS_ORIGINS_REQUIRED')
    for raw in [config.NEXT_PUBLIC_APP_URL, *filter(None, config.CORS_ALLOWED_ORIGINS.split(','))]:
        try:
            origin = urlsplit(raw.strip())
            if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
                    or origin.path not in ('', '/') or origin.query or origin.fragment or '*' in raw
                    or origin.hostname in {'localhost', '127.0.0.1', '::1'}):
                raise ValueError()
        except (ValueError, TypeError):
            errors.append('EXPLICIT_HTTPS_ORIGINS_REQUIRED')
    if config.GEOAI_OFFLINE_PLATFORM_DEMO:
        errors.append('DEMO_MODE_FORBIDDEN')
    if (config.ASSISTANT_INFERENCE_APPROVED or config.ENGINEERING_AI_BUDGET_APPROVED) and not (
        staging_admitted
        and bool(getattr(config, 'GEMINI_API_KEY', '').strip() or getattr(config, 'GOOGLE_AI_STUDIO_API_KEY', '').strip())
        and float(getattr(config, 'ASSISTANT_BUDGET_USD', 0) or 0) > 0
    ):
        errors.append('PAID_INFERENCE_NOT_QUALIFIED')
    return list(dict.fromkeys(errors))


def enforce_configuration(config, explicit_fields):
    errors = configuration_errors(config, explicit_fields)
    if errors:
        raise StartupSecurityError('STARTUP_CONFIGURATION_REJECTED: ' + ', '.join(errors)
                                   + '. Review explicit isolated configuration; no fallback permitted.')


def enforce_qualified_dependencies(config):
    if not is_secure_environment(config.ENVIRONMENT):
        return
    if staging_cloud_run_admitted(config):
        return
    # No configuration flag can turn unimplemented integrations into evidence.
    mode = config.FIREBASE_AUTH_CREDENTIAL_MODE
    verifier = ('ADC_IDENTITY_NOT_QUALIFIED' if mode == 'adc' else
                'MANAGED_RUNTIME_IAM_NOT_QUALIFIED' if mode == 'managed_cloud_run' else
                'FIREBASE_VERIFIER_NOT_QUALIFIED')
    raise StartupSecurityError('STARTUP_DEPENDENCIES_UNQUALIFIED: ' + verifier
                               + ', PRIVATE_GCS_NOT_QUALIFIED, DURABLE_ASSISTANT_STORE_NOT_QUALIFIED'
                               + ', LIMITER_RECOVERY_NOT_QUALIFIED, IDENTITY_SCHEMA_NOT_QUALIFIED.'
                               + ' Complete separately reviewed integration and real-service qualification first.')


def enforce_startup(config):
    root_value = getattr(config, 'LOCAL_SYNTHETIC_DATA_ROOT', '')
    if root_value:
        repo = Path(__file__).resolve().parents[3]
        root = Path(root_value)
        expected_parent = repo / '.local-development'
        if (environment_name(config.ENVIRONMENT) != 'development'
                or not root.is_absolute() or root.parent != expected_parent
                or not re.fullmatch(r'synthetic_[a-f0-9]{16}(?:_restore_[0-9]{14}_[a-f0-9]{6})?', root.name)
                or root.resolve() != root
                or not local_database_selector(config.DATABASE_URL,root,getattr(config,'LOCAL_POSTGRES_MIGRATION',False))
                or Path(config.LOCAL_STORAGE_DIR) != root / 'private-files'
                or Path(config.ASSISTANT_HISTORY_DB) != root / 'assistant.sqlite'
                or not config.AUTH_REQUIRE_JWT or (config.FIREBASE_AUTH_ENABLED and not local_emulator_allowed(config))
                or (getattr(config,'LOCAL_FIREBASE_EMULATOR',False) and not local_emulator_allowed(config))
                or config.USE_ARQ_WORKER or config.GEOAI_OFFLINE_PLATFORM_DEMO
                or config.ASSISTANT_INFERENCE_APPROVED or config.ENGINEERING_AI_BUDGET_APPROVED
                or config.APP_SECRET in {'dev-secret-change-me', 'change-me-in-production'}
                or len(config.APP_SECRET) < 32
                or any(getattr(config, key, '') for key in ('GEMINI_API_KEY','GOOGLE_AI_STUDIO_API_KEY','OPENAI_API_KEY',
                    'ANTHROPIC_API_KEY','S3_ACCESS_KEY','S3_SECRET_KEY','SENTRY_DSN',
                    'FIREBASE_AUTH_CREDENTIALS_FILE','CESIUM_ION_TOKEN','CESIUM_ION_READ_TOKEN',
                    'CESIUM_ION_WRITE_TOKEN','GOOGLE_MAPS_API_KEY','GOOGLE_MAPS_SERVER_API_KEY','GEOCODE_OSM_API_KEY','MAPBOX_TOKEN'))):
            raise StartupSecurityError('LOCAL_SYNTHETIC_CONFIGURATION_REJECTED: explicit disposable paths, enforced JWT and inactive external services required.')
    elif getattr(config,'LOCAL_FIREBASE_EMULATOR',False):
        raise StartupSecurityError('DISPOSABLE_LOCAL_EMULATOR_NAMESPACE_REQUIRED')
    enforce_configuration(config, config.model_fields_set)
    enforce_qualified_dependencies(config)


def local_database_selector(url,root,migration=False):
    """Exact disposable selectors; no DNS, libpq query overrides or fallback."""
    if not migration and '_restore_' not in root.name and url == 'sqlite:///' + (root / 'application.sqlite').as_posix():
        return True
    try:
        db=urlsplit(url)
        suffix=root.name.removeprefix('synthetic_')
        return (db.scheme=='postgresql+psycopg2' and db.hostname=='127.0.0.1'
                and db.port==5547 and db.path=='/struvocivil_'+suffix
                and not (migration and '_restore_' in suffix)
                and db.username==('struvocivil_migrate_' if migration else 'struvocivil_app_')+suffix.split('_restore_',1)[0]
                and bool(db.password) and not db.query and not db.fragment)
    except (ValueError,TypeError):return False


def require_development(config):
    if environment_name(config.ENVIRONMENT) != 'development':
        raise StartupSecurityError('DEVELOPMENT_INITIALIZATION_FORBIDDEN: use reviewed migrations/provisioning.')
