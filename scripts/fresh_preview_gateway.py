"""Closed, read-only UI preview gateway. Does NOT start the authenticated FastAPI backend."""
import hashlib
from contextlib import closing
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'.fresh-local/gate2k'
STORES=(DATA/'application.db',DATA/'assistant-history.db')
PROFILE=json.loads((ROOT/'docs/release-phase-c/gate-2k/fresh-local.profile.review.json').read_text())
for key,path in [('data_root',DATA),('application_database',STORES[0]),('assistant_history_database',STORES[1]),('private_storage',DATA/'private-files')]:
 if Path(PROFILE[key]).resolve()!=path.resolve():raise RuntimeError('Profile contains an original/unexpected data path')
if PROFILE['firebase_auth_enabled'] or PROFILE['legacy_authentication_allowed'] or PROFILE['database_fallback_allowed'] or PROFILE['automatic_seeding_allowed']:raise RuntimeError('Unsafe authentication/fallback/seed profile refused')
EXPECTED=json.loads((ROOT/'docs/release-phase-c/gate-2k/status.json').read_text())['new_database_hashes']
def validate():
 for p in [DATA,*DATA.parents]:
  if p.is_symlink() or p.is_junction():raise RuntimeError('Reparse data path refused')
  if p==ROOT:break
 for db in STORES:
  if not db.is_file() or db.resolve().parent!=DATA.resolve():raise RuntimeError('Missing or unexpected fresh database')
  if hashlib.sha256(db.read_bytes()).hexdigest()!=EXPECTED[str(db.relative_to(ROOT)).replace('\\','/')]:raise RuntimeError('Fresh database changed since its empty-state qualification')
  with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
   for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
    if conn.execute('SELECT count(*) FROM "'+table.replace('"','""')+'"').fetchone()[0]:raise RuntimeError('Nonempty store refused')
 if not (DATA/'private-files').is_dir() or any(p.is_file() or p.is_symlink() or p.is_junction() for p in (DATA/'private-files').rglob('*')):raise RuntimeError('Missing, nonempty or linked private storage refused')
def audit(event,args):
 if event=='sqlite3.connect':
  value=str(args[0]);allowed={str(p) for p in STORES}|{p.as_uri()+'?mode=ro' for p in STORES}
  if value not in allowed:raise RuntimeError('Original/unexpected database access denied')
 if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
  path=Path(os.fsdecode(args[0])).resolve();mode=args[1] or '';flags=args[2]
  if path.name.startswith('.env'):raise PermissionError('Environment-file reads forbidden')
  if path.suffix.lower() in ('.db','.sqlite','.sqlite3') and path not in STORES:raise PermissionError('Original database file access denied')
  if any(path.is_relative_to(ROOT/p) for p in ('backend','.cache','.cleanup-backups')):raise PermissionError('Original private data/source area access denied')
  if (any(c in mode for c in 'wax+') or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
   if not path.is_relative_to(ROOT/'docs/release-phase-c/gate-2m'):raise PermissionError('Gateway writes forbidden')
sys.addaudithook(audit)
validate()
CONFIG=dict(mode='fresh_preview',password_login_allowed=False,registration_allowed=False,firebase_project_id='struvocivil-918c9',
 firebase=dict(enabled=False,ready=False,code='FRESH_PREVIEW_AUTH_INACTIVE',message='Fresh local preview: no account authentication or workspace access is active.'))
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def respond(self,status,payload):
  body=json.dumps(payload).encode();self.send_response(status)
  for key,value in [('Content-Type','application/json'),('Content-Length',str(len(body))),('Cache-Control','no-store'),('X-Struvo-Fresh-Preview','gate2m')]:self.send_header(key,value)
  self.end_headers()
  if self.command!='HEAD':self.wfile.write(body)
 def dispatch(self):
  if self.headers.get('Host') not in ('127.0.0.1:8027','localhost:8027'):return self.respond(403,{'detail':'Host denied'})
  if self.headers.get('Origin') not in (None,'http://127.0.0.1:3027','http://localhost:3027'):return self.respond(403,{'detail':'Origin denied'})
  if self.headers.get('Authorization') or self.headers.get('X-Mock-User-Id'):return self.respond(403,{'detail':'No credential or development identity is accepted by this preview'})
  path=urlsplit(self.path).path
  if self.command not in ('GET','HEAD'):return self.respond(403,{'detail':'Fresh preview is read-only; all mutations denied'})
  if path=='/api/auth/config':return self.respond(200,CONFIG)
  if path in ('/health','/api/health'):return self.respond(200,{'status':'ok','mode':'fresh_preview','authentication':'disabled','stores':'fresh-only'})
  if path in ('/api/projects','/api/project-folders'):
   try:validate()
   except Exception:return self.respond(503,{'detail':'Fresh-store integrity/emptiness changed; preview stopped serving data'})
   return self.respond(200,[])
  return self.respond(403,{'detail':'Authentication inactive. Protected data, files, tools and analyses are unavailable.'})
 do_GET=dispatch;do_HEAD=dispatch;do_POST=dispatch;do_PUT=dispatch;do_PATCH=dispatch;do_DELETE=dispatch;do_OPTIONS=dispatch
if __name__=='__main__':
 if '--check-isolation' in sys.argv:
  denied=0
  for name in ('backend/dev.db','backend/assistant-history.db'):
   try:sqlite3.connect(str(ROOT/name))
   except RuntimeError:denied+=1
   else:raise RuntimeError('Original DB was not rejected')
  try:(ROOT/'backend/storage/original-path-probe').read_bytes()
  except PermissionError:denied+=1
  else:raise RuntimeError('Original storage was not rejected')
  print(json.dumps(dict(original_access_attempts_denied=denied,stores_empty=True,full_backend_started=False)))
 else:ThreadingHTTPServer(('127.0.0.1',8027),Handler).serve_forever()
