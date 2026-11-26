"""Offline application gate. Run with backend/.venv/Scripts/python.exe -I -B.

Fresh SQLite/file fixtures only. PostgreSQL locks/roles, Redis durability and
Linux permissions are explicitly NOT qualified by this runner.
"""
import os
import sys
import tempfile
import threading
import socket
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HTTP = sys.argv[1:] == ['--http']
if sys.argv[1:] not in ([], ['--http']):raise SystemExit('Use no arguments or --http')
EVIDENCE = REPO / 'docs/release-phase-c/application-qualification'
EVIDENCE.mkdir(exist_ok=True)
WORK = Path(tempfile.mkdtemp(prefix='offline-', dir=EVIDENCE)).resolve()
keep = {k: v for k, v in os.environ.items() if k.upper() in ('SYSTEMROOT', 'WINDIR', 'PATH')}
os.environ.clear()
os.environ.update(keep)
os.environ.update(ENVIRONMENT='development', DATABASE_URL='sqlite:///:memory:',
    LOCAL_STORAGE_DIR=str(WORK/'files'), ASSISTANT_HISTORY_DB=str(WORK/'history.sqlite'),
    GEOAI_ENGINEERING_ARTIFACT_ROOT=str(WORK/'engineering'),
    AUTH_REQUIRE_JWT='false', FIREBASE_AUTH_ENABLED='false', APP_SECRET='synthetic-qualification-only-'+'a'*64,
    AI_PROVIDER='mock', ENGINEERING_AI_MODE='mock', USE_ARQ_WORKER='false',
    ASSISTANT_INFERENCE_APPROVED='false', ENGINEERING_AI_BUDGET_APPROVED='false',
    RATE_LIMITING_ENABLED='false', USAGE_LIMITS_ENABLED='false',
    GEOAI_OFFLINE_PLATFORM_DEMO='false', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
    TEMP=str(WORK), TMP=str(WORK), USERPROFILE=str(WORK), HOME=str(WORK))
sys.dont_write_bytecode = True
sys.path[:0] = [str(REPO/'backend'), str(REPO/'scripts')]
tempfile.tempdir = str(WORK)

# Disable dotenv discovery before importing any application code.
from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
import dotenv
dotenv.dotenv_values = lambda *a, **k: {}
ipc = threading.local()
pair = socket.socketpair
def socketpair(*a, **k):
    ipc.active = True
    try: return pair(*a, **k)
    finally: ipc.active = False
socket.socketpair = socketpair

def audit(event, args):
    if event in {'subprocess.Popen','os.system','os.posix_spawn'}:
        raise PermissionError('Qualification forbids child processes')
    if event.startswith('socket.'):
        if event in {'socket.connect','socket.bind','socket.getaddrinfo'}:
            address = args if event=='socket.getaddrinfo' else args[1]
            if not (getattr(ipc,'active',False) and address[0] in {'127.0.0.1','::1'}):
                raise PermissionError('Qualification forbids service/network access')
    if event == 'sqlite3.connect' and args[0] != ':memory:':
        if not Path(args[0]).resolve().is_relative_to(WORK):
            raise PermissionError('Qualification forbids existing databases')
    if event == 'open' and isinstance(args[0],(str,bytes,os.PathLike)):
        p = Path(os.fsdecode(args[0])).resolve()
        if str(p).lower() == os.devnull.lower(): return
        writing = bool(args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
        protected = (REPO/'backend/storage', REPO/'.local-development', REPO/'.fresh-local')
        if (p.name.startswith('.env') or p.suffix.lower() in {'.db','.sqlite','.sqlite3'} and not p.is_relative_to(WORK)
            or any(p.is_relative_to(q) for q in protected)
            or writing and not p.is_relative_to(WORK)):
            raise PermissionError('Qualification forbids private inputs/outside writes')
    if event in {'os.mkdir','os.remove','os.rmdir','os.rename','os.link','os.symlink','os.chmod'}:
        for raw in args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]:
            if isinstance(raw,(str,bytes,os.PathLike)) and not Path(raw).resolve().is_relative_to(WORK):
                raise PermissionError('Qualification forbids outside mutation')
sys.addaudithook(audit)

# Cross-thread TestClient requests must share only this fresh in-memory database.
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from app.db import session
session.engine.dispose()
session.engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
session.SessionLocal.configure(bind=session.engine)
from app.db.models import Base
Base.metadata.create_all(session.engine)

import pytest
import faulthandler
faulthandler.dump_traceback_later(45, repeat=False, exit=True)
tests = [
    'scripts/application_qualification_checks.py',
    'scripts/test_compute_trial_contracts.py',
    'scripts/test_saved_result_view.py',
    'backend/tests/test_model_revisions.py',
    'backend/tests/test_storage.py',
    'backend/tests/test_engineering_evidence.py',
    'backend/tests/test_calculators.py',
]
class UnavailableHTTP:
    def pytest_collection_modifyitems(self, items):
        for item in items:
            if not HTTP and 'client' in item.fixturenames:
                item.add_marker(pytest.mark.skip(reason='BLOCKED: Windows TestClient loopback socketpair hangs in this execution environment; no HTTP qualification'))
print('Fresh fixture:', WORK, flush=True)
print('SQLite + Windows fixtures + mocked Redis only; real-service/Linux gates BLOCKED.', flush=True)
code = pytest.main(['-v','-s','-p','no:cacheprovider','--basetemp',str(WORK/'pytest'),
    '--junitxml',str(WORK/'results.xml'),'-o','log_file='+str(WORK/'pytest.log'), *tests], plugins=[UnavailableHTTP()])
faulthandler.cancel_dump_traceback_later()
(WORK/'run.json').write_text(json.dumps({'exit_code':int(code),'tests':tests,
    'scope':'Offline SQLite / Windows file I/O / mocked Redis; no PostgreSQL or Linux qualification'},indent=2))
print('Evidence:', WORK, flush=True)
raise SystemExit(code)
