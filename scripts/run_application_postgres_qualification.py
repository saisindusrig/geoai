"""Real application HTTP/PostgreSQL checks in a new disposable database.

Existing local SYNTHETIC cluster only. Windows byte fixture replaces only the
unavailable Linux filesystem adapter. No credentials are persisted or printed.
"""
import os,sys,json,uuid,secrets,socket,threading,runpy,hashlib
from pathlib import Path
REPO=Path(__file__).resolve().parents[1]
OUT=REPO/'docs/release-phase-c/application-qualification'
tag=uuid.uuid4().hex[:16]
WORK=REPO/'.local-development'/('synthetic_'+tag)
WORK.mkdir(exist_ok=False)
cluster=REPO/'.local-development/synthetic_20261027b0000001'
for p in (cluster,cluster/'postgres-admin.json',cluster/'pgdata',WORK):
    if p.is_symlink() or p.is_junction():raise RuntimeError('Linked synthetic path denied')
cfg=json.loads((cluster/'postgres-admin.json').read_text())
if cfg['bootstrap']['user']!='struvocivil_trial_bootstrap':raise RuntimeError('Unexpected cluster identity')
keep={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','PATH'}}
os.environ.clear();os.environ.update(keep)
sys.dont_write_bytecode=True
sys.path[:0]=[str(REPO/'backend'),str(REPO/'scripts')]
import psycopg2
from psycopg2 import sql
db_name='struvocivil_'+tag
roles={k:'struvocivil_'+k+'_'+tag for k in ('migrate','app')}
passwords={k:secrets.token_hex(32) for k in roles}
def admin(database='postgres'):
    if database not in {'postgres',db_name}:raise RuntimeError('Unexpected database')
    c=psycopg2.connect(host='127.0.0.1',port=5547,dbname=database,user=cfg['bootstrap']['user'],password=cfg['bootstrap']['password'],connect_timeout=3)
    with c.cursor() as q:
        q.execute("SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port(),current_setting('data_directory')")
        name,user,host,port,directory=q.fetchone()
        if (name,user,host,port)!=(database,'struvocivil_trial_bootstrap','127.0.0.1',5547) or Path(directory).resolve()!=cluster/'pgdata':
            c.close();raise RuntimeError('Synthetic cluster identity mismatch')
    c.commit();c.autocommit=True;return c

checks=[];cleanup={};engines=[];versions={}
def check(value,name):
    checks.append(dict(name=name,pass_=bool(value)))
    if not value:raise AssertionError(name)
try:
    c=admin()
    try:
        with c.cursor() as q:
            for kind,role in roles.items():
                q.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT PASSWORD %s').format(sql.Identifier(role)),(passwords[kind],))
            q.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(db_name),sql.Identifier(roles['migrate'])))
            q.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(db_name)))
            q.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(db_name),sql.Identifier(roles['app'])))
    finally:c.close()
    c=admin(db_name)
    try:
        with c.cursor() as q:q.execute('CREATE EXTENSION postgis')
    finally:c.close()
    import sqlalchemy as sa
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.engine import URL
    def url(kind):return URL.create('postgresql+psycopg2',username=roles[kind],password=passwords[kind],host='127.0.0.1',port=5547,database=db_name)
    os.environ.update(ENVIRONMENT='development',DATABASE_URL=url('app').render_as_string(hide_password=False),
        LOCAL_SYNTHETIC_DATA_ROOT=str(WORK),LOCAL_STORAGE_DIR=str(WORK/'private-files'),ASSISTANT_HISTORY_DB=str(WORK/'assistant.sqlite'),
        AUTH_REQUIRE_JWT='true',FIREBASE_AUTH_ENABLED='false',APP_SECRET=secrets.token_hex(32),USE_ARQ_WORKER='false',
        ASSISTANT_INFERENCE_APPROVED='false',ENGINEERING_AI_BUDGET_APPROVED='false',GEOAI_OFFLINE_PLATFORM_DEMO='false',
        RATE_LIMITING_ENABLED='false',USAGE_LIMITS_ENABLED='false',TEMP=str(WORK),TMP=str(WORK),HOME=str(WORK),USERPROFILE=str(WORK))
    import tempfile
    tempfile.tempdir=str(WORK)
    ipc=threading.local();pair=socket.socketpair
    def socketpair(*a,**k):
        ipc.active=True
        try:return pair(*a,**k)
        finally:ipc.active=False
    socket.socketpair=socketpair
    def audit(event,args):
        if event=='sqlite3.connect' or event in {'subprocess.Popen','os.system','os.posix_spawn'}:raise PermissionError('No SQLite or child execution')
        if event in {'socket.connect','socket.bind','socket.getaddrinfo'}:
            address=args if event=='socket.getaddrinfo' else args[1]
            if not (getattr(ipc,'active',False) and address[0] in {'127.0.0.1','::1'}):raise PermissionError('No network except internal socketpair')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve();write=bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
            if p.name.startswith('.env') or p.is_relative_to(REPO/'backend/storage') or p.is_relative_to(REPO/'.fresh-local') or p.is_relative_to(REPO/'.local-development') and not p.is_relative_to(WORK):raise PermissionError('Private input denied')
            if write and not (p.is_relative_to(WORK) or p.is_relative_to(OUT)):raise PermissionError('Outside fixture write denied')
    sys.addaudithook(audit)
    migration=sa.create_engine(url('migrate'),connect_args={'connect_timeout':3});engines.append(migration)
    # Create only the new database's schema. Existing migrations are not altered.
    from app.db.models import Base
    recovery_names={'redis_recovery_admissions','redis_recovery_events','assistant_sql_tasks','assistant_sql_settlements'}
    Base.metadata.create_all(migration,tables=[table for table in Base.metadata.sorted_tables if table.name not in recovery_names])
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    with migration.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            runpy.run_path(str(REPO/'backend/alembic/versions/013_durable_recovery.py'))['upgrade']()
        connection.execute(sa.text('REVOKE CREATE ON SCHEMA public FROM PUBLIC'))
        connection.execute(sa.text('GRANT USAGE ON SCHEMA public TO "'+roles['app']+'"'))
        connection.execute(sa.text('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO "'+roles['app']+'"'))
        connection.execute(sa.text('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO "'+roles['app']+'"'))
    from app.db.session import SessionLocal,engine
    engines.append(engine)
    with engine.connect() as connection:
        check(tuple(connection.execute(sa.text('SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port()')).one())==(db_name,roles['app'],'127.0.0.1',5547),'Exact new disposable database/runtime login verified')
        versions['postgresql']=connection.execute(sa.text('SHOW server_version')).scalar_one()
        versions['postgis']=connection.execute(sa.text('SELECT postgis_lib_version()')).scalar_one()
        check(versions['postgresql'].startswith('17.11'),'Genuine PostgreSQL 17.11')
        check(bool(versions['postgis']),'Local PostGIS extension answers version query; target 3.6.4 qualification remains separate')
    # Existing broad application checks: no auth, ownership, records or SQL mocks.
    from app.api.routes import files,model_revisions,exports
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.services.private_local import PrivateFileError
    class WindowsFixture:
        fault=None
        base_root=WORK/'objects'
        def path(self,key):
            import re
            if not re.fullmatch(r'projects/[1-9][0-9]*/private/[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',key):raise PrivateFileError('KEY')
            return self.base_root/key
        def write(self,db,user,project,key,data):
            files.get_owned_project(project,db,user)
            p=self.path(key);p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:
                f.write(data[:1] if self.fault=='partial' else data);f.flush();os.fsync(f.fileno())
            if self.fault in {'partial','after_write'}:raise OSError('SYNTHETIC interrupted write')
            sha=hashlib.sha256(data).hexdigest()
            return dict(key=key,generation='local-sha256:'+sha,sha256='0'*64 if self.fault=='receipt' else sha,url='/files/'+key)
        def read(self,db,user,project,key,generation,sha):
            files.get_owned_project(project,db,user);p=self.path(key)
            if p.is_symlink() or p.stat().st_nlink!=1:raise PrivateFileError('LINK')
            data=p.read_bytes()
            if generation!='local-sha256:'+sha or hashlib.sha256(data).hexdigest()!=sha:raise PrivateFileError('HASH')
            return data
    store=WindowsFixture()
    app=FastAPI();app.include_router(files.router);app.include_router(model_revisions.router);app.include_router(exports.router)
    with TestClient(app) as client:
        runpy.run_path(str(REPO/'scripts/private_generated_checks.py'))['run'](client,store,check)
        postcommit=runpy.run_path(str(REPO/'scripts/postcommit_checks.py'))
        postcommit['run'](client,store,check,WORK)
    receipt=json.loads((WORK/'restart-input.json').read_text())
    # New client and sessions, SAME interpreter. Do not inherit helper labels
    # claiming a process restart, because this run deliberately has no child.
    def session_recovery_check(value,name):
        name=name.replace('Fresh process','Same-process new session').replace('Fresh-process','Same-process new-session').replace('Restart recovery','Same-process recovery')
        check(value,name)
    with TestClient(app) as client:postcommit['recover'](client,store,session_recovery_check,receipt)
    # Repeat accounting cases using genuine PostgreSQL transactions and actual
    # project ownership. The separate role driver tests least privilege.
    from app.services.sql_recovery import SQLRecoveryStore
    from app.db.models import User,Project
    from fastapi import HTTPException
    from app.services.redis_recovery_gate import RecoveryUnavailable
    with SessionLocal() as db:
        users=[User(name='SYNTHETIC accounting '+str(i),email=uuid.uuid4().hex+'@example.invalid') for i in (1,2)]
        db.add_all(users);db.flush()
        projects=[Project(user_id=u.id,name='SYNTHETIC accounting',project_type='unclassified') for u in users]
        db.add_all(projects);db.commit();a,b=[u.id for u in users];pa,pb=[p.id for p in projects]
    def authorize(db,owner,scope):
        if db.get(User,owner) is None:raise HTTPException(404,'Unknown synthetic identity')
        if scope:files.get_owned_project(scope,db,owner)
    clock=[10000.]
    def new_store():return SQLRecoveryStore(SessionLocal,'struvocivil_app_'+uuid.uuid4().hex[:12],dict(budget_usd=1,daily_requests=20,daily_tokens=100000000),authorize=authorize,clock=lambda:clock[0],require_admission=False)
    quote=dict(state='RESERVED',model='zai-org/GLM-5.3-Flash',reserved_usd=.1,tokens=1000,input_token_bound=500,output_token_cap=500)
    def payload():return dict(status='RUNNING',request={'message':'SYNTHETIC'},requests=[dict(quote)],reserved_usd=.1)
    def reserve(s,owner=a,scope=pa,key='one'):return s.reserve(owner,scope,key,quote['model'],.1,1000,payload())
    def rejected(fn,status):
        try:fn();return False
        except HTTPException as e:return e.status_code==status
    for usage,state in [(None,'USAGE_UNKNOWN'),({'prompt_tokens':10,'completion_tokens':5},'REPORTED_ESTIMATE'),({'prompt_tokens':10000000,'completion_tokens':1},'BOUND_EXCEEDED')]:
        s=new_store();reserve(s);before=s.snapshot(a)['accounted_usd'];reserve(s)
        check(s.snapshot(a)['accounted_usd']==before,'Real PostgreSQL idempotent reservation '+state)
        check(rejected(lambda:reserve(s,b,pa,'foreign'),404),'Real project ownership denies foreign reservation '+state)
        task=payload();s.settle(a,'one',0,usage,task);settled=s.snapshot(a);s.settle(a,'one',0,None,task)
        check(s.snapshot(a)==settled,'Real PostgreSQL duplicate settlement retains accounting '+state)
        s.finish(a,'one',{**payload(),'status':'FAILED'})
        check(s.history(a,pa)[0]['requests'][0]['state']==state,'Real PostgreSQL stale finish cannot overwrite '+state)
        check(s.history(b,pb)==[],'Real PostgreSQL history user isolation '+state)
        if state!='REPORTED_ESTIMATE':
            check(settled['accounted_usd']>=before and settled['accounting_blocked'] and rejected(lambda:reserve(s,b,pb,'blocked'),503),'Real PostgreSQL conservative hold blocks spending '+state)
    s=new_store();reserve(s);clock[0]+=301
    check(s.reconcile_interrupted()==1 and s.reconcile_interrupted()==0 and s.snapshot(a)['accounted_usd']==.1 and s.snapshot(a)['accounting_blocked'],'Real PostgreSQL bounded interrupted reconciliation retains hold')
    from concurrent.futures import ThreadPoolExecutor
    s=new_store();s.limits['budget_usd']=.15
    def compete(pair):
        owner,scope=pair
        try:reserve(s,owner,scope,'race-'+str(owner));return 200
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(compete,[(a,pa),(b,pb)]))
    check(sorted(statuses)==[200,429] and s.snapshot(a)['accounted_usd']==.1,'Real PostgreSQL advisory lock prevents concurrent global budget overspend')
    s=new_store()
    with ThreadPoolExecutor(max_workers=2) as pool:
        def same_owner(key):
            try:reserve(s,key=key);return 200
            except HTTPException as exc:return exc.status_code
        statuses=list(pool.map(same_owner,['same-owner-one','same-owner-two']))
    check(sorted(statuses)==[200,429] and s.snapshot(a)['active_user']==1,'Real PostgreSQL serializes same-user concurrent reservations')
    s=new_store();original_sessions=s.sessions
    from sqlalchemy.orm import Session
    class FailedCommitSession(Session):
        def commit(self):raise RuntimeError('SYNTHETIC commit interruption')
    s.sessions=sessionmaker(bind=engine,class_=FailedCommitSession)
    refused=False
    try:reserve(s)
    except RuntimeError:refused=True
    finally:s.sessions=original_sessions
    check(refused and s.history(a)==[] and s.snapshot(a)['accounted_usd']==0,'Real PostgreSQL failed reservation commit rolls back without acknowledgement')
except BaseException as exc:
    checks.append(dict(name='Unexpected failure: '+type(exc).__name__,pass_=False));raise
finally:
    for engine in reversed(engines):engine.dispose()
    c=admin()
    try:
        with c.cursor() as q:
            q.execute('SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s',(db_name,));row=q.fetchone()
            if row:
                if row[0]!=roles['migrate']:raise RuntimeError('Cleanup owner mismatch')
                q.execute('SELECT count(*) FROM pg_stat_activity WHERE datname=%s',(db_name,))
                if q.fetchone()[0]:raise RuntimeError('Cleanup has active sessions')
                q.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(db_name)))
            for role in roles.values():q.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(role)))
            q.execute('SELECT count(*) FROM pg_database WHERE datname=%s',(db_name,));absent=q.fetchone()[0]==0
            q.execute('SELECT count(*) FROM pg_roles WHERE rolname=ANY(%s)',(list(roles.values()),))
            cleanup=dict(database_absent=absent,roles_absent=q.fetchone()[0]==0)
    finally:
        c.close()
        result=dict(database=db_name,fixture_root=str(WORK),checks=checks,passed=sum(x['pass_'] for x in checks),failed=sum(not x['pass_'] for x in checks),cleanup=cleanup,versions=versions,
            scope='Real PostgreSQL and original ASGI HTTP routes; Windows file fixture; no genuine Redis or Linux filesystem qualification')
        (OUT/'postgres-application-results.json').write_text(json.dumps(result,indent=2))
        print(json.dumps({k:v for k,v in result.items() if k!='checks'}))
