"""Genuine migration compatibility, constraints and rollback; NEW local DBs only."""
import os,sys,runpy,json,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/release-phase-c/batch-1';OUT.mkdir(exist_ok=True)
legacy=runpy.run_path(str(ROOT/'scripts/check_recovery_sql_roles.py'))
import sqlalchemy as sa
from sqlalchemy.engine import URL
from psycopg2 import sql
from alembic.config import Config
from alembic import command
results=[];cleanup=[]
def check(name,condition):
    results.append(dict(name=name,passed=bool(condition)))
    if not condition:raise AssertionError(name)
for mode in ('fresh','existing012','compatible012','incompatible012'):
    tag=uuid.uuid4().hex[:16];name='struvocivil_'+tag;role='struvocivil_migrate_'+tag;password=uuid.uuid4().hex*2
    root=ROOT/'.local-development'/('synthetic_'+tag);root.mkdir()
    engine=None
    try:
        c=legacy['connect']();c.autocommit=True
        try:
            with c.cursor() as q:
                q.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %s').format(sql.Identifier(role)),(password,))
                q.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(name),sql.Identifier(role)))
        finally:c.close()
        with legacy['connect']('bootstrap',name) as c:
            with c.cursor() as q:
                q.execute('CREATE EXTENSION postgis');q.execute('CREATE EXTENSION postgis_raster')
        url=URL.create('postgresql+psycopg2',username=role,password=password,host='127.0.0.1',port=5547,database=name).render_as_string(hide_password=False)
        os.environ.update(DATABASE_URL=url,LOCAL_SYNTHETIC_DATA_ROOT=str(root),LOCAL_STORAGE_DIR=str(root/'private-files'),ASSISTANT_HISTORY_DB=str(root/'assistant.sqlite'),AUTH_REQUIRE_JWT='true',LOCAL_POSTGRES_MIGRATION='true',USE_ARQ_WORKER='false',GEOAI_OFFLINE_PLATFORM_DEMO='false',APP_SECRET='SYNTHETIC-'+uuid.uuid4().hex*2)
        from app.core.config import settings
        for k in ('DATABASE_URL','LOCAL_SYNTHETIC_DATA_ROOT','LOCAL_STORAGE_DIR','ASSISTANT_HISTORY_DB'):setattr(settings,k,os.environ[k])
        settings.LOCAL_POSTGRES_MIGRATION=True
        cfg=Config(str(ROOT/'backend/alembic.ini'));cfg.set_main_option('script_location',str(ROOT/'backend/alembic'))
        engine=sa.create_engine(url,connect_args={'connect_timeout':3})
        command.upgrade(cfg,'head' if mode=='fresh' else '012')
        if mode!='fresh':
            with engine.begin() as c:
                if mode=='existing012':
                    for table in ('assistant_sql_settlements','redis_recovery_events','assistant_sql_tasks','redis_recovery_admissions'):c.execute(sa.text('DROP TABLE '+table))
                    c.execute(sa.text("INSERT INTO users(name,email,role,plan) VALUES('SYNTHETIC retained','batch1@example.invalid','user','free')"))
                elif mode=='incompatible012':c.execute(sa.text('ALTER TABLE assistant_sql_tasks ALTER COLUMN reserved TYPE INTEGER'))
                else:c.execute(sa.text("INSERT INTO assistant_sql_tasks VALUES('synthetic','held',1,1,1,'INTERRUPTED','synthetic',0.125,400,'{}')"))
            if mode!='incompatible012':command.upgrade(cfg,'head')
            else:
                refused=False
                try:command.upgrade(cfg,'head')
                except RuntimeError:refused=True
                check('Incompatible preexisting recovery table rejected',refused)
                with engine.connect() as c:check('Failed 013 leaves revision 012',c.execute(sa.text('SELECT version_num FROM alembic_version')).scalar_one()=='012')
                continue
        with engine.connect() as c:
            check(mode+' reaches actual Alembic head 013',c.execute(sa.text('SELECT version_num FROM alembic_version')).scalar_one()=='013')
            check(mode+' has four recovery tables',c.execute(sa.text("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename IN ('redis_recovery_admissions','redis_recovery_events','assistant_sql_tasks','assistant_sql_settlements')")).scalar_one()==4)
            if mode=='existing012':check('Existing synthetic user preserved',c.execute(sa.text("SELECT count(*) FROM users WHERE email='batch1@example.invalid'")).scalar_one()==1)
            if mode=='compatible012':check('Existing accounting hold and tokens preserved',tuple(c.execute(sa.text("SELECT reserved,tokens FROM assistant_sql_tasks WHERE id='held'")).one())==(0.125,400))
        for label,statement,code in [('negative accounting',"INSERT INTO assistant_sql_tasks VALUES('n','i',1,1,1,'RUNNING','synthetic',-1,0,'{}')",'23514'),('orphan settlement',"INSERT INTO assistant_sql_settlements VALUES('n','absent',0,'X',0,0,1)",'23503')]:
            rejected=False
            try:
                with engine.begin() as c:c.execute(sa.text(statement))
            except sa.exc.DBAPIError as exc:rejected=getattr(exc.orig,'pgcode',None)==code
            check(mode+' '+label+' rejected by genuine constraint',rejected)
        with engine.connect() as c:
            tx=c.begin();c.execute(sa.text("INSERT INTO assistant_sql_tasks VALUES('n','rollback',1,1,1,'RUNNING','synthetic',1,1,'{}')"));tx.rollback()
            check(mode+' rollback retains no task',c.execute(sa.text("SELECT count(*) FROM assistant_sql_tasks WHERE id='rollback'")).scalar_one()==0)
    except Exception as exc:
        results.append(dict(name=mode+' unexpected '+type(exc).__name__,passed=False));raise
    finally:
        if engine:engine.dispose()
        c=legacy['connect']();c.autocommit=True
        try:
            with c.cursor() as q:
                q.execute('SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s',(name,));row=q.fetchone()
                if row:
                    if row[0]!=role:raise RuntimeError('Cleanup owner mismatch')
                    q.execute('SELECT count(*) FROM pg_stat_activity WHERE datname=%s',(name,))
                    if q.fetchone()[0]:raise RuntimeError('Cleanup active connections')
                    q.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
                q.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(role)))
                q.execute('SELECT count(*) FROM pg_database WHERE datname=%s',(name,));assert q.fetchone()[0]==0
                q.execute('SELECT count(*) FROM pg_roles WHERE rolname=%s',(role,));assert q.fetchone()[0]==0
                cleanup.append(dict(database=name,role=role,absent=True))
        finally:c.close()
        (OUT/'migration-results.json').write_text(json.dumps(dict(checks=results,cleanup=cleanup),indent=2))
print(json.dumps(dict(passed=sum(x['passed'] for x in results),failed=sum(not x['passed'] for x in results),cleanup=cleanup)))
