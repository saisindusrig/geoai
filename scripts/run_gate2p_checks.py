"""Explicit offline regression harness. Never starts the normal application server.

Normal dotenv files and original data are denied. Tests use in-memory SQL and
retained, newly isolated temporary fixtures; sockets and out-of-fixture writes
are denied by a process audit hook. No credentials/SDK initialization allowed.
"""
from pathlib import Path
import os
import sys
import tempfile
import socket
import threading
import faulthandler

ROOT = Path(__file__).resolve().parents[1]
if sys.argv[1:] not in ([], ['--gate2q'], ['--gate2r']):
    raise SystemExit('Use no arguments, --gate2q or --gate2r.')
GATE = {'--gate2q': 'gate-2q', '--gate2r': 'gate-2r'}.get(next(iter(sys.argv[1:]), ''), 'gate-2p')
EVIDENCE = ROOT / 'docs/release-phase-c' / GATE
WORK = Path(tempfile.mkdtemp(prefix='offline-', dir=EVIDENCE)).resolve()
tempfile.tempdir = str(WORK)
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'backend/tests'))

for key in list(os.environ):
    if key.upper().startswith(('FIREBASE_', 'GOOGLE_', 'CLOUDSDK_', 'S3_', 'SENTRY_', 'GEMINI_')) or key.upper() in {'APP_ENV', 'GEOAI_ENVIRONMENT'}:
        os.environ.pop(key)
os.environ.update(ENVIRONMENT='development', DATABASE_URL='sqlite:///:memory:', REDIS_URL='redis://127.0.0.1:1/0',
                  LOCAL_STORAGE_DIR=str(WORK / 'files'), ASSISTANT_HISTORY_DB=str(WORK / 'history.db'),
                  GEOAI_ENGINEERING_ARTIFACT_ROOT=str(WORK / 'engineering'),
                  AUTH_REQUIRE_JWT='true', FIREBASE_AUTH_ENABLED='false',
                  ASSISTANT_INFERENCE_APPROVED='false', ENGINEERING_AI_BUDGET_APPROVED='false',
                  GEOAI_OFFLINE_PLATFORM_DEMO='false', SENTRY_DSN='', S3_ACCESS_KEY='', S3_SECRET_KEY='',
                  PYTHONDONTWRITEBYTECODE='1')

from pydantic_settings.sources import DotEnvSettingsSource
original_read = DotEnvSettingsSource._read_env_files
NORMAL_ENV = {(ROOT / '.env').resolve(), (ROOT / 'backend/.env').resolve()}


def isolated_dotenv(source):
    paths = source.env_file
    paths = paths if isinstance(paths, (tuple, list)) else [paths]
    if any(p and Path(p).resolve() in NORMAL_ENV for p in paths):
        return {}
    return original_read(source)


DotEnvSettingsSource._read_env_files = isolated_dotenv
import dotenv
original_dotenv_values = dotenv.dotenv_values


def isolated_values(path=None, *args, **kwargs):
    if path and Path(path).resolve() in NORMAL_ENV:
        return {}
    return original_dotenv_values(path, *args, **kwargs)


dotenv.dotenv_values = isolated_values
# Windows asyncio uses loopback sockets internally for its wakeup pipe. Permit
# only the stdlib socketpair operation; all service sockets/DNS remain denied.
ipc = threading.local()
original_socketpair = socket.socketpair


def internal_socketpair(*args, **kwargs):
    ipc.active = True
    try:
        return original_socketpair(*args, **kwargs)
    finally:
        ipc.active = False


socket.socketpair = internal_socketpair
protected = [ROOT / 'backend/storage', ROOT / '.fresh-local/gate2k',
             ROOT / 'backend/dev.db', ROOT / 'backend/planning.db', ROOT / 'backend/assistant-history.db']


def inside(path, parent):
    return path == parent or path.is_relative_to(parent)


def audit(event, args):
    if event == 'sqlite3.connect':
        database = os.fsdecode(args[0]) if isinstance(args[0], (str, bytes, os.PathLike)) else ''
        if database != ':memory:' and (not database or not inside(Path(database).resolve(), WORK)):
            raise RuntimeError('Offline harness forbids SQLite connections outside isolated fixtures')
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.bind'}:
        address = args[1] if event != 'socket.getaddrinfo' else args
        if getattr(ipc, 'active', False) and address[0] in {'127.0.0.1', '::1'}:
            return
        raise RuntimeError('Gate 2P offline harness forbids network access')
    if event == 'open':
        if not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        if os.fsdecode(args[0]).lower() == os.devnull.lower():
            return  # Windows null device, not an application file.
        path = Path(os.fsdecode(args[0])).resolve()
        if path in NORMAL_ENV or any(inside(path, p) for p in protected):
            raise RuntimeError('Gate 2P harness forbids original-data/normal-env access')
        mode, flags = args[1], args[2]
        writing = (isinstance(mode, str) and any(m in mode for m in 'wax+')) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and not inside(path, WORK):
            raise RuntimeError('Gate 2P harness forbids writes outside isolated fixtures')
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'}:
        for raw in args[:2] if event == 'os.rename' else args[:1]:
            if isinstance(raw, (str, bytes, os.PathLike)) and not inside(Path(os.fsdecode(raw)).resolve(), WORK):
                raise RuntimeError('Gate 2P harness forbids filesystem mutation outside fixtures')


sys.addaudithook(audit)
import pytest

print(GATE + ': isolated in-memory SQL; fixture root:', WORK.name)
print('Network, original data and normal dotenv denied; real services NOT qualified.')
# Bound a stalled event-loop fixture without touching normal website processes.
faulthandler.dump_traceback_later(60, exit=True)
tests = [
    '-q', '-p', 'no:cacheprovider', '--basetemp', str(WORK / 'pytest'),
    '-o', 'log_file=' + str(WORK / 'pytest.log'),
    'backend/startup_tests/test_startup_security.py',
    'backend/tests/test_firebase_auth.py', 'backend/tests/test_firebase_keyless_gate.py',
    'backend/tests/test_release_phase_b.py', 'backend/tests/test_security_release.py',
    'backend/tests/test_gemini_env_precedence.py',
]
if GATE in {'gate-2q', 'gate-2r'}:
    tests.append('backend/startup_tests/test_managed_firebase.py')
if GATE == 'gate-2r':
    tests.append('backend/startup_tests/test_infrastructure_readiness.py')
raise SystemExit(pytest.main(tests))
