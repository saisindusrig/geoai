"""Portable composition of the existing genuine PostgreSQL harness contracts."""
from pathlib import Path
import runpy,secrets,sys,uuid

def prepare_application(t):
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.db.models import Base
    migration=t.engine('migrate')
    recovery={'redis_recovery_admissions','redis_recovery_events','assistant_sql_tasks','assistant_sql_settlements'}
    # Preserve the accepted Windows harness setup as an independent application
    # gate; full unmodified migration-chain acceptance is a separate mandatory test.
    Base.metadata.create_all(migration,tables=[x for x in Base.metadata.sorted_tables if x.name not in recovery])
    with migration.begin() as c:
        with Operations.context(MigrationContext.configure(c)):
            runpy.run_path(str(t.root/'backend/alembic/versions/013_durable_recovery.py'))['upgrade']()
        app=t.roles['app'];operator=t.roles['operator']
        statements=[
            'REVOKE CREATE ON SCHEMA public FROM PUBLIC',
            f'GRANT USAGE ON SCHEMA public TO "{app}","{operator}"',
            f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO "{app}"',
            f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO "{app}"',
            f'REVOKE ALL ON redis_recovery_admissions,redis_recovery_events FROM "{app}"',
            f'GRANT SELECT ON redis_recovery_admissions TO "{app}"',
            f'REVOKE DELETE ON assistant_sql_tasks,assistant_sql_settlements FROM "{app}"',
            f'REVOKE UPDATE ON assistant_sql_settlements FROM "{app}"',
            f'GRANT SELECT,INSERT,UPDATE ON redis_recovery_admissions TO "{operator}"',
            f'GRANT INSERT ON redis_recovery_events TO "{operator}"',
            f'GRANT SELECT ON assistant_sql_tasks TO "{operator}"',
            f'GRANT UPDATE(status,payload) ON assistant_sql_tasks TO "{operator}"',
            f'GRANT SELECT ON users,projects TO "{operator}"',
        ]
        for statement in statements:c.execute(sa.text(statement))
    from app.db.session import engine
    t.engines.append(engine)
    from sqlalchemy.orm import sessionmaker
    t.sessions=sessionmaker(bind=engine,expire_on_commit=False)
    t.operator_sessions=sessionmaker(bind=t.engine('operator'),expire_on_commit=False)
    from app.db.models import User,Project
    with t.sessions() as db:
        users=[User(name='SYNTHETIC Linux '+str(i),email=uuid.uuid4().hex+'@example.invalid') for i in (1,2)]
        db.add_all(users);db.flush()
        projects=[Project(user_id=u.id,name='SYNTHETIC Linux project',project_type='unclassified') for u in users]
        db.add_all(projects);db.commit()
        t.identities=[(u.id,p.id) for u,p in zip(users,projects)]

def make_store(t,namespace,require_admission=True):
    from app.services.sql_recovery import SQLRecoveryStore
    from app.db.models import User
    from app.api.routes.projects import get_owned_project
    from fastapi import HTTPException
    def authorize(db,owner,scope):
        if db.get(User,owner) is None:raise HTTPException(404,'Synthetic identity unavailable')
        if scope:get_owned_project(scope,db,owner)
    return SQLRecoveryStore(t.sessions,namespace,dict(budget_usd=1,daily_requests=100,daily_tokens=100000000),authorize=authorize,
        operator_sessions=t.operator_sessions,operator=lambda a:a=='synthetic-reviewed-operator',require_admission=require_admission)

def migration_chain(t):
    from psycopg2 import sql
    from sqlalchemy.engine import URL
    tag=uuid.uuid4().hex[:16];db='struvocivil_'+tag;role='struvocivil_migrate_'+tag;password=secrets.token_hex(32)
    t.extra_dbs.append(db)
    admin=t.admin();admin.autocommit=True
    try:
        with admin.cursor() as c:
            c.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %s').format(sql.Identifier(role)),(password,))
            c.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(db),sql.Identifier(role)))
            c.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(db)))
    finally:admin.close()
    with t.admin(db) as c:
        with c.cursor() as q:
            q.execute('CREATE EXTENSION postgis');q.execute('CREATE EXTENSION postgis_raster')
    root=t.root/'.local-development'/('synthetic_'+tag);root.mkdir(mode=0o700)
    env={**t.env,'LOCAL_SYNTHETIC_DATA_ROOT':str(root),'LOCAL_STORAGE_DIR':str(root/'private-files'),
        'ASSISTANT_HISTORY_DB':str(root/'assistant.sqlite'),'LOCAL_POSTGRES_MIGRATION':'true',
        'DATABASE_URL':URL.create('postgresql+psycopg2',username=role,password=password,host='127.0.0.1',port=t.pg_port,database=db).render_as_string(hide_password=False)}
    # Existing Alembic env.py, no stamping, source patching or metadata bypass.
    result=t.command([sys.executable,'-I','-B',str(Path(__file__).with_name('worker.py')),'--context',str(t.context),'--action','migrate'],
        env=env,cwd=t.root/'backend',timeout=180)
    # Log only fixed error type/SQLSTATE produced by worker; never engine URLs.
    (t.work/'migration-chain.log').write_text(result.stdout+result.stderr)
    if result.returncode:raise RuntimeError('Unmodified Alembic upgrade head failed; see fixed-code log')
    with t.admin(db) as c:
        with c.cursor() as q:
            q.execute('SELECT version_num FROM alembic_version');assert q.fetchone()[0]=='013'
            q.execute('SELECT count(*) FROM redis_recovery_admissions');assert q.fetchone()[0]==0
    return dict(head='013',database=db,source_unmodified=True)

def role_checks(t):
    import sqlalchemy as sa
    checks=[]
    def denied(kind,statement):
        try:
            with t.engine(kind).begin() as c:c.execute(sa.text(statement))
        except sa.exc.DBAPIError as exc:
            assert getattr(exc.orig,'pgcode',None) in {'42501','0LP01'}
            checks.append(statement.split()[0]+' denied for '+kind);return
        raise AssertionError('Restricted SQL operation succeeded')
    app=t.roles['app'];op=t.roles['operator']
    for statement in ['CREATE TABLE public.unwanted(id integer)','CREATE ROLE unwanted',
        'ALTER TABLE assistant_sql_tasks ADD COLUMN unwanted integer','DELETE FROM redis_recovery_events',
        "UPDATE redis_recovery_admissions SET status='ADMITTED'",f'SET ROLE "{op}"',
        "SELECT pg_read_file('/etc/passwd')",'UPDATE assistant_sql_settlements SET accounted_usd=0']:denied('app',statement)
    for statement in ['UPDATE assistant_sql_tasks SET reserved=0',"INSERT INTO assistant_sql_tasks(namespace,id,owner,scope,started,status,model,reserved,tokens,payload) VALUES('x','x',1,1,1,'RUNNING','x',0,0,'{}')",
        'SELECT * FROM redis_recovery_events','DELETE FROM assistant_sql_tasks',f'SET ROLE "{app}"','CREATE SCHEMA unwanted']:denied('operator',statement)
    # As in the genuine role harness, no-effect GRANT warnings are insufficient.
    try:
        with t.engine('app').begin() as c:c.execute(sa.text(f'GRANT DELETE ON assistant_sql_tasks TO "{op}"'))
    except sa.exc.DBAPIError:pass
    with t.admin(t.db) as c:
        with c.cursor() as q:
            q.execute('SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls FROM pg_roles WHERE rolname=ANY(%s)',(list(t.roles.values()),))
            assert len(rows:=q.fetchall())==3 and not any(any(row) for row in rows)
            q.execute("SELECT has_table_privilege(%s,'assistant_sql_tasks','DELETE'),has_table_privilege(%s,'assistant_sql_tasks','SELECT WITH GRANT OPTION')",(op,app));assert q.fetchone()==(False,False)
            q.execute('SELECT count(*) FROM pg_auth_members WHERE member=ANY(SELECT oid FROM pg_roles WHERE rolname=ANY(%s))',(list(t.roles.values()),));assert q.fetchone()[0]==0
    return dict(denials=checks,restricted_roles=3,grant_escalation=False)
