"""Original FastAPI application, explicit disposable data, strict ordinary JWT.

Invoke with Python -I -S -B. No normal launcher, dotenv, old fixture imports,
identity overrides or replacement routers. Cooperative main-PC development
restrictions are not a hostile-code OS sandbox.
"""
import sys
import os
import json
import socket
import threading
import stat
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ['LOCAL_SYNTHETIC_DATA_ROOT'])
if ROOT.parent != REPO / '.local-development' or ROOT.resolve() != ROOT:
    raise RuntimeError('Unapproved local namespace')
SITE = REPO / 'backend/.venv/Lib/site-packages'
restored=bool(re.fullmatch(r'synthetic_[a-f0-9]{16}_restore_[0-9]{14}_[a-f0-9]{6}',ROOT.name))
port=8048 if restored else 8047
if restored and os.environ.get('STRUVOCIVIL_MEMBER_BENCHMARK'):
    raise RuntimeError('Restored recovery never admits solver execution')
if restored:
    import runpy
    expected=runpy.run_path(str(REPO/'scripts/validate_restored_local.py'))['validate'](ROOT,REPO)
    if os.environ.get('DATABASE_URL')!=expected:
        raise RuntimeError('Restored database configuration mismatch before application import')
benchmark=None
if os.environ.get('STRUVOCIVIL_MEMBER_BENCHMARK'):
    import runpy
    benchmark=runpy.run_path(str(REPO/'scripts/member_benchmark_policy.py'))['MemberBenchmarkPolicy'](REPO,ROOT,os.environ['STRUVOCIVIL_MEMBER_BENCHMARK'])
BACKEND = REPO / 'backend'
sys.path[:0] = [str(BACKEND), str(SITE)]
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
ipc = threading.local()
original_socketpair = socket.socketpair
def owned_socketpair(*args, **kwargs):
    # Windows asyncio creates one stdlib-owned loopback self-pipe. This is not
    # permission for request handlers to connect to arbitrary host services.
    ipc.socketpair = True
    try:
        return original_socketpair(*args, **kwargs)
    finally:
        ipc.socketpair = False
socket.socketpair = owned_socketpair

def inside(p, base):
    return p == base or p.is_relative_to(base)

def admit(event, args):
    if event == 'sqlite3.connect':
        if Path(str(args[0])) not in {ROOT/'application.sqlite', ROOT/'assistant.sqlite'}:
            raise PermissionError('Only exact disposable SQLite stores admitted')
        try:
            info = os.lstat(args[0])
        except FileNotFoundError:
            info = None
        if info and (getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or info.st_nlink != 1):
            raise PermissionError('Linked disposable database file rejected before SQLite opens it')
    if event == 'open' and not isinstance(args[0], int):
        p = Path(args[0]).resolve()
        if p.name.startswith('.env'):
            raise PermissionError('Environment-file reads forbidden')
        writing = bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and not inside(p, ROOT):
            raise PermissionError('Write outside disposable namespace')
        if not writing and not (inside(p, ROOT) or inside(p, SITE) or benchmark and benchmark.allows_read(p)
                or inside(p, Path(sys.base_prefix))
                or inside(p, Path(os.environ['SystemRoot'])/'Fonts') and p.suffix.lower() in {'.ttf','.ttc','.otf'}
                or inside(p, BACKEND/'alembic/versions') and p.suffix in {'.py','.pyc'}
                or inside(p, BACKEND/'app') and p.suffix in {'.py','.pyc','.json'}):
            raise PermissionError('Read outside admitted code/tool/disposable paths')
    if event == 'socket.connect':
        if (os.environ.get('LOCAL_FIREBASE_EMULATOR')=='true' and os.environ.get('FIREBASE_AUTH_EMULATOR_HOST')=='127.0.0.1:9099'
                and args[1]==('127.0.0.1',9099)):
            return
        if not (getattr(ipc,'socketpair',False) and args[1][0] in {'127.0.0.1','::1'}):
            raise PermissionError('Backend outbound connections disabled')
    if event == 'socket.bind' and args[1] != ('127.0.0.1', port):
        if not (getattr(ipc,'socketpair',False) and args[1][0] in {'127.0.0.1','::1'} and args[1][1]==0):
            raise PermissionError('Only owned loopback backend port admitted')
    if event in {'subprocess.Popen','os.system','os.posix_spawn'}:
        if benchmark and event=='subprocess.Popen':
            benchmark.admit_child(args)
            return
        raise PermissionError('Native child/solver execution disabled')

sys.addaudithook(admit)
# This check does not open any original target: wrong selectors reject before
# config/model/session imports. Synthetic self-tests run separately.
from app.core.config import settings
from app.core.startup_security import enforce_startup
enforce_startup(settings)
from app.main import app
from starlette.responses import JSONResponse

@app.middleware('http')
async def synthetic_scope(request, call_next):
    path=request.url.path
    benchmark_request=False
    if benchmark and request.method=='POST' and path.startswith(f'/api/projects/{benchmark.project}/engineering/{benchmark.route}/'):
        try:benchmark_request=benchmark.permits_request(request.method,path,await request.json())
        except (ValueError,TypeError):pass
    external = any(part in path for part in ('/design/generate','/geocode','/elevation','/survey','/uploads'))
    # Existing profile derivation reads only this disposable database. It does
    # not fetch external terrain: absent survey inputs remain UNKNOWN. Permit
    # only its two exact commands; no general /site-* write exemption.
    profile_command = request.method == 'POST' and bool(re.fullmatch(
        r'/api/projects/[1-9][0-9]*/site-profiles(?:/[A-Za-z0-9_.:-]{1,128}/refresh)?', path))
    # An explicit user-provided absolute anchor uses the existing owned route;
    # no survey, terrain sampling, analysis or solver route is admitted here.
    placement_command = request.method == 'PUT' and bool(re.fullmatch(
        r'/api/projects/[1-9][0-9]*/engineering/placements/[1-9][0-9]*', path))
    unsafe_write = request.method != 'GET' and not (profile_command or placement_command or benchmark_request) and any(part in path for part in (
        '/engineering/','/site-profiles','/site-analysis','/building/','/ai/','/plan'))
    legacy_build = request.method != 'GET' and bool(re.fullmatch(
        r'/api/projects/[1-9][0-9]*/proposals/versions/[^/]+/build', path))
    forbidden = external or unsafe_write or legacy_build
    assistant_write=path.startswith('/api/assistant/') and request.method!='GET' and path!='/api/assistant/workspace/validate'
    if forbidden or assistant_write:
        return JSONResponse({'detail':'Unavailable in synthetic local development: no provider, retrieval or solver execution.'}, status_code=403)
    token=benchmark.enabled.set(benchmark_request) if benchmark else None
    try:response = await call_next(request)
    finally:
        if benchmark:benchmark.enabled.reset(token)
    if request.method == 'GET' and path == '/api/health':
        # Local process identity only, not authentication or security authority.
        # Allows our launcher to verify proxy readiness without reading data or
        # relying on flaky Windows TCP-owner snapshots.
        marker=os.environ.get('STRUVOCIVIL_LOCAL_INSTANCE','')
        if re.fullmatch(r'[a-f0-9]{32}',marker):
            response.headers['X-StruvoCivil-Local-Instance']=marker
        if benchmark:response.headers['X-StruvoCivil-Member-Benchmark']=str(benchmark.project)
    return response

if __name__ == '__main__':
    import asyncio
    import uvicorn
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,proxy_headers=False,access_log=False))
    asyncio.run(server.serve(),loop_factory=asyncio.SelectorEventLoop if sys.platform=='win32' else None)
