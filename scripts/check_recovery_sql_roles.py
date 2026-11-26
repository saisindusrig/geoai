"""Disposable-only PostgreSQL role trial. No application startup or Redis connection."""
import json
import os
import secrets
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / '.local-development/synthetic_20261027b0000001'
EXPECTED_CLUSTER = TRIAL / 'pgdata'
if any(k.upper().startswith('PG') for k in os.environ):
    raise RuntimeError('Ambient libpq configuration denied')
for target in (ROOT, TRIAL, TRIAL / 'postgres-admin.json', EXPECTED_CLUSTER):
    if target.is_symlink() or (hasattr(target, 'is_junction') and target.is_junction()):
        raise RuntimeError('Linked trial input denied')
cfg = json.loads((TRIAL / 'postgres-admin.json').read_text())
if cfg['bootstrap']['user'] != 'struvocivil_trial_bootstrap':
    raise RuntimeError('Unexpected disposable cluster administrator')
windows = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ}
os.environ.clear()
os.environ.update(windows)
os.environ.update(ENVIRONMENT='development', LOCAL_SYNTHETIC_DATA_ROOT=str(TRIAL),
    FIREBASE_AUTH_ENABLED='false', ASSISTANT_INFERENCE_APPROVED='false',
    ENGINEERING_AI_BUDGET_APPROVED='false', PYTHONDONTWRITEBYTECODE='1')
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'backend/.venv/Lib/site-packages')]
sys.dont_write_bytecode = True
import psycopg2
from psycopg2 import sql
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.db.recovery_schema import tables
from app.services.sql_recovery import SQLRecoveryStore
from app.services.redis_recovery_gate import RecoveryUnavailable

tag = uuid.uuid4().hex[:12]
database = 'struvocivil_roletrial_' + tag
namespace = 'struvocivil_roletrial_' + tag
schema = 'trial_' + tag
roles = {kind: 'sc_' + kind + '_' + tag for kind in ('migration', 'runtime', 'operator')}
passwords = {kind: secrets.token_hex(32) for kind in roles}
checks = []

def check(name, condition):
    checks.append({'name': name, 'pass': bool(condition)})
    if not condition:
        raise AssertionError(name)

def connect(kind='bootstrap', db='postgres'):
    user = cfg['bootstrap']['user'] if kind == 'bootstrap' else roles[kind]
    password = cfg['bootstrap']['password'] if kind == 'bootstrap' else passwords[kind]
    conn = psycopg2.connect(host='127.0.0.1', port=5547, dbname=db,
        user=user, password=password, connect_timeout=5,
        application_name='StruvoCivil disposable SQL role trial')
    with conn.cursor() as c:
        c.execute('SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port()')
        name, identity, host, port = c.fetchone()
        directory = None
        if kind == 'bootstrap':
            c.execute('SELECT current_setting(%s)', ('data_directory',))
            directory = c.fetchone()[0]
    if ((name, identity, host, port) != (db, user, '127.0.0.1', 5547)
        or kind == 'bootstrap' and Path(directory).resolve() != EXPECTED_CLUSTER):
        conn.close()
        raise RuntimeError('Disposable PostgreSQL identity mismatch')
    conn.commit()
    return conn

def engine_for(kind):
    # No URL is read from normal application settings or environment.
    from sqlalchemy.engine import URL
    return sa.create_engine(URL.create('postgresql+psycopg2', username=roles[kind],
        password=passwords[kind], host='127.0.0.1', port=5547, database=database),
        connect_args={'connect_timeout': 5}, pool_pre_ping=True)

def denied(kind, statement, parameters=()):
    try:
        with connect(kind, database) as conn:
            with conn.cursor() as c:
                c.execute(statement, parameters)
        return False
    except psycopg2.Error as exc:
        return exc.pgcode in {'42501', '0LP01'}

def main():
    # Database and login identities are new; no existing app database is opened.
    admin = connect()
    admin.autocommit = True
    try:
        with admin.cursor() as c:
            c.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,))
            check('New database absent', c.fetchone() is None)
            for kind in roles:
                c.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT PASSWORD %s').format(sql.Identifier(roles[kind])), (passwords[kind],))
            c.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(database), sql.Identifier(roles['migration'])))
            c.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(database)))
            for kind in ('runtime', 'operator'):
                c.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(database), sql.Identifier(roles[kind])))
    finally:
        admin.close()
    with connect('migration', database) as conn:
        with conn.cursor() as c:
            c.execute(sql.SQL('CREATE SCHEMA {} AUTHORIZATION {}').format(sql.Identifier(schema), sql.Identifier(roles['migration'])))
            c.execute(sql.SQL('REVOKE ALL ON SCHEMA {} FROM PUBLIC').format(sql.Identifier(schema)))
    migration = engine_for('migration')
    runtime = engine_for('runtime')
    operator = engine_for('operator')
    try:
        with migration.begin() as c:
            translated = c.execution_options(schema_translate_map={None: schema})
            with Operations.context(MigrationContext.configure(translated)):
                # Exact migration 013 body, imported by source path only; no app startup.
                import runpy
                runpy.run_path(str(ROOT / 'backend/alembic/versions/013_durable_recovery.py'))['upgrade']()
            c.execute(sa.text(f'CREATE TABLE "{schema}".trial_identities (owner integer NOT NULL, scope integer NOT NULL, PRIMARY KEY(owner,scope))'))
            c.execute(sa.text(f'INSERT INTO "{schema}".trial_identities(owner,scope) VALUES (1,0),(1,11),(2,0),(2,22)'))
        with connect('migration', database) as conn:
            with conn.cursor() as c:
                for kind in ('runtime', 'operator'):
                    c.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(sql.Identifier(schema), sql.Identifier(roles[kind])))
                    c.execute(sql.SQL('GRANT SELECT ON {}.trial_identities TO {}').format(sql.Identifier(schema), sql.Identifier(roles[kind])))
                c.execute(sql.SQL('GRANT SELECT ON {}.redis_recovery_admissions TO {}').format(sql.Identifier(schema), sql.Identifier(roles['runtime'])))
                c.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE ON {}.assistant_sql_tasks TO {}').format(sql.Identifier(schema), sql.Identifier(roles['runtime'])))
                c.execute(sql.SQL('GRANT SELECT,INSERT ON {}.assistant_sql_settlements TO {}').format(sql.Identifier(schema), sql.Identifier(roles['runtime'])))
                c.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE ON {}.redis_recovery_admissions TO {}').format(sql.Identifier(schema), sql.Identifier(roles['operator'])))
                c.execute(sql.SQL('GRANT INSERT ON {}.redis_recovery_events TO {}').format(sql.Identifier(schema), sql.Identifier(roles['operator'])))
                c.execute(sql.SQL('GRANT SELECT ON {}.assistant_sql_tasks TO {}').format(sql.Identifier(schema), sql.Identifier(roles['operator'])))
                c.execute(sql.SQL('GRANT UPDATE(status,payload) ON {}.assistant_sql_tasks TO {}').format(sql.Identifier(schema), sql.Identifier(roles['operator'])))
        with connect('bootstrap', database) as conn:
            with conn.cursor() as c:
                c.execute('SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolinherit FROM pg_roles WHERE rolname=ANY(%s)', (list(roles.values()),))
                properties = c.fetchall()
                check('Three distinct restricted roles', len(properties)==3 and all(not any(row[1:]) for row in properties))
                c.execute('SELECT count(*) FROM pg_auth_members WHERE member = ANY(SELECT oid FROM pg_roles WHERE rolname=ANY(%s))', (list(roles.values()),))
                check('No granted role memberships', c.fetchone()[0]==0)
                c.execute('SELECT count(*) FROM pg_tables WHERE schemaname=%s', (schema,))
                check('Migration 013 created exactly four recovery tables plus synthetic identity table', c.fetchone()[0]==5)
        check('Runtime cannot create schema', denied('runtime', sql.SQL('CREATE SCHEMA {}').format(sql.Identifier('unwanted_'+tag))))
        check('Runtime cannot alter recovery table', denied('runtime', sql.SQL('ALTER TABLE {}.assistant_sql_tasks ADD COLUMN unwanted integer').format(sql.Identifier(schema))))
        # PostgreSQL can WARN and return success for a no-effect GRANT. Check
        # the recipient's effective privilege instead of only an exception.
        denied('runtime', sql.SQL('GRANT DELETE ON {}.assistant_sql_tasks TO {}').format(sql.Identifier(schema),sql.Identifier(roles['operator'])))
        with connect('bootstrap',database) as conn:
            with conn.cursor() as c:
                c.execute('SELECT has_table_privilege(%s,%s,%s),has_table_privilege(%s,%s,%s)',
                    (roles['operator'],schema+'.assistant_sql_tasks','DELETE',roles['runtime'],schema+'.assistant_sql_tasks','SELECT WITH GRANT OPTION'))
                recipient_delete,runtime_grant_option=c.fetchone()
        check('Runtime cannot grant effective table rights', not recipient_delete and not runtime_grant_option)
        check('Runtime cannot assume operator role', denied('runtime', sql.SQL('SET ROLE {}').format(sql.Identifier(roles['operator']))))
        check('Runtime cannot insert recovery admission', denied('runtime', sql.SQL("INSERT INTO {}.redis_recovery_admissions VALUES (%s,%s,%s,%s,0,1,1,%s)").format(sql.Identifier(schema)), (namespace,'a'*64,'b'*40,'ADMITTED','c'*64)))
        check('Operator cannot create business task', denied('operator', sql.SQL("INSERT INTO {}.assistant_sql_tasks(namespace,id,owner,scope,started,status,model,reserved,tokens,payload) VALUES (%s,%s,1,11,1,'RUNNING','synthetic',1,1,'{{}}')").format(sql.Identifier(schema)),(namespace,'unauthorized')))
        check('Operator cannot alter financial reserved amount', denied('operator', sql.SQL('UPDATE {}.assistant_sql_tasks SET reserved=0').format(sql.Identifier(schema))))
        check('Operator cannot assume runtime role', denied('operator', sql.SQL('SET ROLE {}').format(sql.Identifier(roles['runtime']))))
        check('Runtime cannot remove recovery audit', denied('runtime', sql.SQL('DELETE FROM {}.redis_recovery_events').format(sql.Identifier(schema))))
        sessions = sessionmaker(bind=runtime, expire_on_commit=False)
        op_sessions = sessionmaker(bind=operator, expire_on_commit=False)
        clock = [10000.]
        def authorize(db,owner,scope):
            row = db.execute(sa.text(f'SELECT 1 FROM "{schema}".trial_identities WHERE owner=:o AND scope=:s'), {'o':owner,'s':scope}).first()
            if row is None: raise HTTPException(404,'Account or project not found')
        limits = {'budget_usd':1,'daily_requests':10,'daily_tokens':100000}
        store = SQLRecoveryStore(sessions,namespace,limits,schema=schema,authorize=authorize,clock=lambda:clock[0],
            operator=lambda actor:actor=='approved-synthetic-operator',operator_sessions=op_sessions)
        quote = {'state':'RESERVED','model':'synthetic','reserved_usd':0.1,'tokens':100}
        def payload(scope): return {'status':'RUNNING','request':{'scope':scope},'requests':[dict(quote)],'reserved_usd':0.1}
        def rejected(fn,cls):
            try: fn(); return False
            except cls: return True
        check('No admission denies business reservation', rejected(lambda:store.reserve(1,11,'before','synthetic',.1,100,payload(11)),HTTPException))
        check('Runtime-only store cannot perform operator action', rejected(lambda:SQLRecoveryStore(sessions,namespace,limits,schema=schema,authorize=authorize,operator=lambda x:True).begin_recovery('b'*40,'approved-synthetic-operator','c'*64),RecoveryUnavailable))
        check('Unapproved operator identity denied', rejected(lambda:store.begin_recovery('b'*40,'wrong-actor','c'*64),RecoveryUnavailable))
        record = store.begin_recovery('b'*40,'approved-synthetic-operator','c'*64)
        check('Operator review committed under distinct SQL login', record['status']=='REVIEW' and store.read_record()['status']=='REVIEW')
        check('Runtime cannot update recovery admission', denied('runtime', sql.SQL("UPDATE {}.redis_recovery_admissions SET status='ADMITTED' WHERE namespace=%s").format(sql.Identifier(schema)),(namespace,)))
        check('Runtime cannot delete recovery admission', denied('runtime', sql.SQL('DELETE FROM {}.redis_recovery_admissions WHERE namespace=%s').format(sql.Identifier(schema)),(namespace,)))
        wrong_role_store = SQLRecoveryStore(sessions,namespace,limits,schema=schema,authorize=authorize,
            operator=lambda actor:actor=='approved-synthetic-operator',operator_sessions=sessions)
        check('Approved actor using runtime SQL login cannot operate recovery',
            rejected(lambda:wrong_role_store.begin_recovery('b'*40,'approved-synthetic-operator','c'*64),sa.exc.DBAPIError))
        check('Wrong-role transaction left review unchanged', store.read_record()['status']=='REVIEW')
        class FakeRedis:
            _single_connection_client=True
            def __init__(self):self.values={}
            def set(self,k,v,nx=False):
                if k not in self.values:self.values[k]=v
            def get(self,k):return self.values.get(k)
            def config_get(self,*args):return {'appendonly':'yes','appendfsync':'always','maxmemory-policy':'noeviction'}
            def info(self,kind):return {'run_id':'b'*40} if kind=='server' else {'aof_enabled':1,'aof_last_write_status':'ok','aof_last_bgrewrite_status':'ok'}
            def execute_command(self,*args):return [1,0]
        fake=FakeRedis()
        check('Stale cooldown denies admission', rejected(lambda:store.admit(fake,'approved-synthetic-operator','c'*64),RecoveryUnavailable))
        clock[0]=record['not_before']+1
        check('Wrong operator cannot admit', rejected(lambda:store.admit(fake,'wrong-actor','c'*64),RecoveryUnavailable))
        admitted=store.admit(fake,'approved-synthetic-operator','c'*64)
        check('Operator admission committed; Redis evidence mocked', admitted['status']=='ADMITTED')
        store.reserve(1,11,'one','synthetic',.1,100,payload(11))
        check('Runtime can create authorized reservation', len(store.history(1,11))==1)
        before=store.snapshot(1)['accounted_usd']
        check('Duplicate retry is idempotent', store.reserve(1,11,'one','synthetic',.1,100,payload(11)) is not None and store.snapshot(1)['accounted_usd']==before)
        check('Foreign scope denied', rejected(lambda:store.reserve(2,11,'foreign','synthetic',.1,100,payload(11)),HTTPException))
        check('Other user task denied', rejected(lambda:store.finish(2,'one',{'status':'FAILED'}),HTTPException))
        check('Nonapproved operator cannot review hold', rejected(lambda:store.review_hold(1,'one','wrong-actor','c'*64),RecoveryUnavailable))
        check('Runtime can settle and retain accounting', (lambda task: (store.settle(1,'one',0,None,task),store.snapshot(1)['accounted_usd']==before))(payload(11))[1])
        check('Unknown usage blocks spending', store.snapshot(1)['accounting_blocked'] and rejected(lambda:store.reserve(1,11,'two','synthetic',.1,100,payload(11)),HTTPException))
        store.review_hold(1,'one','approved-synthetic-operator','c'*64)
        check('Operator review retains monetary hold', store.snapshot(1)['accounted_usd']==before and not store.snapshot(1)['accounting_blocked'])
        with migration.connect() as c:
            check('Committed audit has review, admission and hold events', c.execute(sa.text(f'SELECT count(*) FROM "{schema}".redis_recovery_events')).scalar_one()>=3)
        check('Operator cannot read audit history', denied('operator', sql.SQL('SELECT count(*) FROM {}.redis_recovery_events').format(sql.Identifier(schema))))
        # A committed admission must not survive an expired epoch.
        clock[0]=record['expires_at']+1
        check('Expired recovery epoch denies new reservation', rejected(lambda:store.reserve(1,11,'expired','synthetic',.1,100,payload(11)),HTTPException))
        with sessions() as db:
            db.execute(sa.text(f'INSERT INTO "{schema}".assistant_sql_tasks(namespace,id,owner,scope,started,status,model,reserved,tokens,payload) VALUES (:n,:i,1,11,1,:s,:m,0,0,:p)'), {'n':namespace,'i':'rollback-test','s':'RUNNING','m':'synthetic','p':json.dumps({'status':'RUNNING','requests':[]})})
            db.rollback()
        with runtime.connect() as c:
            check('Rolled-back task is absent', c.execute(sa.text(f'SELECT count(*) FROM "{schema}".assistant_sql_tasks WHERE id=:i'),{'i':'rollback-test'}).scalar_one()==0)
    finally:
        migration.dispose(); runtime.dispose(); operator.dispose()
    output=TRIAL/('role-separation-trial-'+tag)
    output.mkdir(exist_ok=False)
    (output/'results.json').write_text(json.dumps({'database':database,'schema':schema,'roles':roles,'checks':checks,
        'result':'PASS' if all(c['pass'] for c in checks) else 'FAIL',
        'redis':'MOCKED; no genuine Redis durability qualification',
        'scope':'New disposable PostgreSQL database only; no normal application runtime'},indent=2))
    print(json.dumps({'database':database,'schema':schema,'result':'PASS','checks':len(checks),'failed':sum(not c['pass'] for c in checks),
        'evidence':str(output/'results.json')}))

if __name__=='__main__': main()
