"""Create NEW empty schemas only. This utility cannot start the website."""
import ast
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).parent
DATA=ROOT/'.fresh-local/gate2k'
APP=DATA/'application.db'
HISTORY=DATA/'assistant-history.db'
if '--check-startup' in sys.argv:
 raise RuntimeError('Fresh profile inactive: startup blocked. Firebase disabled; legacy authentication and database fallback forbidden.')
if DATA.exists():raise RuntimeError('Refusing to overwrite or reuse a data namespace')
for path in (DATA,*DATA.parents):
 if path.is_symlink() or path.is_junction():raise RuntimeError('Reparse namespace refused')
 if path==ROOT:break
assert DATA.resolve().is_relative_to(ROOT.resolve())
allowed={APP.resolve(),HISTORY.resolve()}
def audit(event,args):
 if event=='sqlite3.connect' and str(args[0])!=':memory:' and Path(str(args[0])).resolve() not in allowed:
  raise RuntimeError('Database outside new namespace refused')
sys.addaudithook(audit)
def no_network(*args,**kwargs):raise RuntimeError('Network forbidden during schema preparation')
socket.create_connection=no_network;socket.socket.connect=no_network;socket.socket.connect_ex=no_network
os.environ.clear()
os.environ.update(SYSTEMROOT=r'C:\Windows',PATH=r'C:\Windows\System32',DATABASE_URL='sqlite:///'+APP.as_posix(),
 LOCAL_STORAGE_DIR=str(DATA/'private-files'),ASSISTANT_HISTORY_DB=str(HISTORY),FIREBASE_AUTH_ENABLED='false',
 AUTH_REQUIRE_JWT='true',ENVIRONMENT='development',NEBIUS_API_KEY='',SENTRY_DSN='')
from pydantic_settings import BaseSettings
original_init=BaseSettings.__init__
def isolated_init(self,*args,**kwargs):
 kwargs['_env_file']=None
 return original_init(self,*args,**kwargs)
BaseSettings.__init__=isolated_init
sys.path.insert(0,str(ROOT/'backend'))
from sqlalchemy import create_engine,event
from app.db.models import Base
from app.services.identity_links import identity_metadata
# Never import app.main/init_db, seeds, jobs, solvers or credential loaders.
DATA.mkdir(parents=True)
for name in ('cad','drawings','results'):(DATA/'private-files'/name).mkdir(parents=True)
engine=create_engine('sqlite:///'+APP.as_posix())
@event.listens_for(engine,'connect')
def foreign_keys(connection,record):connection.execute('PRAGMA foreign_keys=ON')
Base.metadata.create_all(engine);identity_metadata.create_all(engine);engine.dispose()
tree=ast.parse((ROOT/'backend/app/services/assistant/site_store.py').read_text())
ddl=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.startswith('CREATE TABLE IF NOT EXISTS tasks '))
with sqlite3.connect(HISTORY) as db:db.execute(ddl)
counts={}
for path in (APP,HISTORY):
 with sqlite3.connect(path) as db:
  assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
  tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
  counts[path.name]={t:db.execute('SELECT count(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in tables}
assert all(n==0 for tables in counts.values() for n in tables.values())
assert set(Base.metadata.tables)|set(identity_metadata.tables)==set(counts[APP.name])
profile=dict(status='INACTIVE_REVIEW_ONLY_NOT_AN_ENV_FILE',data_root=str(DATA),application_database=str(APP),assistant_history_database=str(HISTORY),
 private_storage=str(DATA/'private-files'),firebase_auth_enabled=False,auth_require_jwt=True,backend_adc_changed=False,
 legacy_authentication_allowed=False,database_fallback_allowed=False,automatic_seeding_allowed=False,nebius_inference_enabled=False,
 startup_entry_point=None,startup_admission='BLOCKED',schema_method='Existing ORM metadata/guards, local SQLite only; not Alembic/PostGIS qualified',
 normal_environment_files_loaded=False)
(OUT/'fresh-local.profile.review.json').write_text(json.dumps(profile,indent=2))
(OUT/'fresh-data-verification.json').write_text(json.dumps(dict(rows=counts,all_rows_zero=True,storage_files=0,integrity_checks='ok',
 application_tables=len(counts[APP.name]),history_tables=len(counts[HISTORY.name]),original_records_copied=0,backend_runtime_started=False),indent=2))
print(json.dumps(dict(all_rows_zero=True,application_tables=len(counts[APP.name]),history_tables=len(counts[HISTORY.name]),runtime_started=False)))
