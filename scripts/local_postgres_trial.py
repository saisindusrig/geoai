"""Explicit fresh local PostgreSQL trial. Never selects an existing database.

Only the separately approved portable runtime and synthetic namespace below
are admitted. No normal launcher, dotenv, seed, provider, or solver is used.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / '.local-development/synthetic_20261027b0000001'
TOOL = REPO / '.local-tooling/postgresql-17.11-local/pgsql'
BACKEND = REPO / 'backend'
SUFFIX = '20261027b0000001'
DATABASE = 'struvocivil_' + SUFFIX
MIGRATE = 'struvocivil_migrate_' + SUFFIX
RUNTIME = 'struvocivil_app_' + SUFFIX


def validate_paths():
    if any(key.upper().startswith('PG') for key in os.environ):
        raise RuntimeError('Ambient libpq settings are forbidden; exact trial connection settings required')
    for target in (ROOT, TOOL):
        if target.resolve() != target or not target.is_dir():
            raise RuntimeError('Exact regular trial paths required')
        for ancestor in (target, *target.parents):
            if ancestor.is_symlink() or ancestor.is_junction():
                raise RuntimeError('Linked trial path rejected')
    if not (ROOT / 'source-before.json').is_file():
        raise RuntimeError('Verified source backup required')


def command(name, *args, accepted=(0,)):
    executable = TOOL / 'bin' / (name + '.exe')
    if executable.resolve() != executable or not executable.is_file():
        raise RuntimeError('Exact portable tool missing')
    env = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR', 'COMSPEC') if key in os.environ}
    env['PATH'] = str(TOOL / 'bin') + ';' + os.environ['SystemRoot'] + '/System32'
    env['TEMP'] = env['TMP'] = str(ROOT / 'temp')
    with (ROOT / 'postgres-commands.log').open('a', encoding='utf-8') as log:
        log.write(name + '\n')
        log.flush()
        # PostgreSQL launches a durable child. A PIPE inherited by that child
        # would keep communicate() waiting after pg_ctl has already exited.
        result = subprocess.run([str(executable), *map(str, args)], cwd=ROOT,
            env=env, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, timeout=90, close_fds=True)
    if result.returncode not in accepted:
        raise RuntimeError(name + ' failed; inspect disposable postgres-commands.log')
    return result.returncode


def driver():
    sys.path.insert(0, str(BACKEND / '.venv/Lib/site-packages'))
    import psycopg2
    return psycopg2


def connection(config, role='bootstrap', database=None):
    return driver().connect(host='127.0.0.1', port=5547,
        dbname=database or DATABASE, user=config[role]['user'],
        password=config[role]['password'], connect_timeout=5,
        application_name='StruvoCivil disposable local trial')


def initialize():
    if (ROOT / 'pgdata').exists() or (ROOT / 'postgres-admin.json').exists():
        raise RuntimeError('Initialization refuses existing cluster/configuration')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 5547))
    config = {name: {'user': user, 'password': secrets.token_hex(32)} for name, user in
              (('bootstrap', 'struvocivil_trial_bootstrap'), ('migrate', MIGRATE), ('runtime', RUNTIME))}
    password_file = ROOT / 'temp/initdb-password'
    password_file.write_text(config['bootstrap']['password'], encoding='ascii')
    try:
        command('initdb', '-D', ROOT / 'pgdata', '-U', config['bootstrap']['user'],
                '--pwfile', password_file, '--auth-host=scram-sha-256',
                '--auth-local=scram-sha-256', '--encoding=UTF8', '--locale=C')
    finally:
        password_file.unlink(missing_ok=True)  # Only this newly generated temporary password.
    (ROOT / 'pgdata/postgresql.conf').open('a', encoding='ascii').write(
        "\nlisten_addresses = '127.0.0.1'\nport = 5547\nmax_connections = 30\n"
        "shared_buffers = '128MB'\nfsync = on\nfull_page_writes = on\n")
    (ROOT / 'postgres-admin.json').write_text(json.dumps(config, indent=2), encoding='ascii')
    command('pg_ctl', '-D', ROOT / 'pgdata', '-l', ROOT / 'postgres-server.log', '-w', 'start')
    provision(config)


def provision(config):
    # CREATE DATABASE is deliberately non-idempotent: it refuses any existing
    # trial database instead of importing, resetting, or overwriting records.
    driver()
    from psycopg2 import sql
    conn = connection(config, database='postgres')
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            for name in ('migrate', 'runtime'):
                cur.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %s').format(sql.Identifier(config[name]['user'])), (config[name]['password'],))
            cur.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(DATABASE), sql.Identifier(MIGRATE)))
            cur.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(DATABASE)))
            cur.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(DATABASE), sql.Identifier(RUNTIME)))
    finally:
        conn.close()
    with connection(config) as conn:
        with conn.cursor() as cur:
            cur.execute('CREATE EXTENSION postgis')
            cur.execute('CREATE EXTENSION postgis_raster')
            cur.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
            cur.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(RUNTIME)))
    runtime_url = f"postgresql+psycopg2://{RUNTIME}:{config['runtime']['password']}@127.0.0.1:5547/{DATABASE}"
    (ROOT / 'postgres-runtime.json').write_text(json.dumps({'namespace': ROOT.name, 'database_url': runtime_url}), encoding='ascii')
    print('Fresh PostgreSQL/PostGIS cluster initialized; migration and runtime roles separated.')


def migration_environment(config):
    # Settings rejects incorrect selectors before session/model initialization.
    windows = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR', 'COMSPEC') if key in os.environ}
    os.environ.clear()
    os.environ.update(windows)
    os.environ.update(ENVIRONMENT='development', LOCAL_SYNTHETIC_DATA_ROOT=str(ROOT),
        LOCAL_POSTGRES_MIGRATION='true', LOCAL_STORAGE_DIR=str(ROOT/'private-files'),
        ASSISTANT_HISTORY_DB=str(ROOT/'assistant.sqlite'), AUTH_REQUIRE_JWT='true',
        FIREBASE_AUTH_ENABLED='false', APP_SECRET=secrets.token_hex(48),
        DATABASE_URL=f"postgresql+psycopg2://{MIGRATE}:{config['migrate']['password']}@127.0.0.1:5547/{DATABASE}",
        USE_ARQ_WORKER='false', GEOAI_OFFLINE_PLATFORM_DEMO='false',
        ASSISTANT_INFERENCE_APPROVED='false', ENGINEERING_AI_BUDGET_APPROVED='false')
    sys.path[:0] = [str(BACKEND), str(BACKEND / '.venv/Lib/site-packages')]


def migrate(config):
    migration_environment(config)
    from alembic.config import Config
    from alembic import command as migrations
    cfg = Config()
    cfg.set_main_option('script_location', str(BACKEND/'alembic'))
    migrations.upgrade(cfg, 'head')
    from psycopg2 import sql
    with connection(config) as conn:
        with conn.cursor() as cur:
            cur.execute(sql.SQL('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}').format(sql.Identifier(RUNTIME)))
            cur.execute(sql.SQL('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}').format(sql.Identifier(RUNTIME)))
            cur.execute(sql.SQL('REVOKE ALL ON alembic_version FROM {}').format(sql.Identifier(RUNTIME)))
            cur.execute(sql.SQL('GRANT SELECT ON alembic_version TO {}').format(sql.Identifier(RUNTIME)))
    print('Genuine Alembic migrations completed on the exact disposable PostgreSQL database.')


def schema(config):
    migration_environment(config)
    import sqlalchemy as sa
    from app.db.models import Base
    from app.db.readiness import schema_contract_errors, relational_contract_errors, column_type_matches
    url = json.loads((ROOT/'postgres-runtime.json').read_text())['database_url']
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        from alembic.script import ScriptDirectory
        from alembic.config import Config
        cfg = Config()
        cfg.set_main_option('script_location', str(BACKEND/'alembic'))
        print('Schema errors:', schema_contract_errors(conn, Base.metadata, DATABASE, set(ScriptDirectory.from_config(cfg).get_heads())))
        inspector = sa.inspect(conn)
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                print('Missing table:', table.name)
                continue
            actual = {c['name']: c for c in inspector.get_columns(table.name)}
            for column in table.columns:
                found = actual.get(column.name)
                if found is None or (not column.nullable and found['nullable']) or not column_type_matches(column.type, found['type']):
                    print('Column mismatch:', table.name, column.name, str(column.type), str(found['type']) if found else 'ABSENT')
                    print('Spatial metadata:', {key: getattr(found['type'], key, None) for key in ('geometry_type', 'srid', 'dimension')})
            if set(actual) != set(table.columns.keys()):
                print('Column set mismatch:', table.name)
            errors = relational_contract_errors(inspector, table)
            if errors:
                print('Relational mismatch:', table.name, errors)
    engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['initialize', 'provision', 'migrate', 'schema', 'ensure', 'start', 'restart', 'status', 'stop'])
    args = parser.parse_args()
    validate_paths()
    if args.operation == 'initialize':
        initialize()
        return
    config = json.loads((ROOT/'postgres-admin.json').read_text(encoding='ascii'))
    for role, user in (('bootstrap', 'struvocivil_trial_bootstrap'), ('migrate', MIGRATE), ('runtime', RUNTIME)):
        if config[role]['user'] != user or len(config[role]['password']) != 64 or any(c not in '0123456789abcdef' for c in config[role]['password']):
            raise RuntimeError('Exact synthetic role configuration required')
    if args.operation == 'migrate':
        migrate(config)
    elif args.operation == 'schema':
        schema(config)
    elif args.operation == 'ensure':
        if command('pg_ctl', '-D', ROOT/'pgdata', 'status', accepted=(0, 3)) == 3:
            command('pg_ctl', '-D', ROOT/'pgdata', '-l', ROOT/'postgres-server.log', '-w', 'start')
        with connection(config) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port(), current_setting(%s)', ('data_directory',))
                values = cur.fetchone()
                if values[:4] != (DATABASE, config['bootstrap']['user'], '127.0.0.1', 5547) or Path(values[4]).resolve() != ROOT/'pgdata':
                    raise RuntimeError('Exact disposable cluster identity required')
        print('Verified disposable PostgreSQL cluster ready on loopback.')
    elif args.operation == 'provision':
        provision(config)
    elif args.operation == 'start':
        command('pg_ctl', '-D', ROOT/'pgdata', '-l', ROOT/'postgres-server.log', '-w', 'start')
        print('Disposable cluster start complete.')
    elif args.operation in ('restart', 'stop'):
        command('pg_ctl', '-D', ROOT/'pgdata', '-w', '-m', 'fast', args.operation)
        print('Disposable cluster ' + args.operation + ' complete.')
    else:
        with connection(config) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port(), version(), postgis_version()')
                values = cur.fetchone()
                if values[:4] != (DATABASE, config['bootstrap']['user'], '127.0.0.1', 5547):
                    raise RuntimeError('Cluster identity mismatch')
                report = {'database': values[0], 'host': values[2], 'port': values[3], 'version': values[4], 'postgis': values[5]}
                cur.execute('SELECT version_num FROM alembic_version')
                report['migration_heads'] = [row[0] for row in cur.fetchall()]
                cur.execute('SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM projects), (SELECT count(*) FROM design_scenarios), (SELECT count(*) FROM model_revisions)')
                report['counts_users_projects_scenarios_revisions'] = cur.fetchone()
                cur.execute('SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname IN (%s, %s)', (MIGRATE, RUNTIME))
                report['runtime_and_migration_roles'] = cur.fetchall()
                print(json.dumps(report))


if __name__ == '__main__':
    main()
