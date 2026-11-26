"""Opt-in original-repository UI preview controller. No project copy, seeding or real backend auth."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/release-phase-c/gate-2m'
NODE=ROOT/'.local-tooling/node-24.22.1-validation/runtime/node-v24.22.1-win-x64/node.exe'
FRONT=ROOT/'frontend'
def environment():
 assert hashlib.sha256(NODE.read_bytes()).hexdigest()=='d702daa815eabbff763c7d3808e235cf031cf2ca70211b56847bc72f51e240e5'
 env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','COMSPEC','PATHEXT','WINDIR')}
 env.update(PATH=str(NODE.parent)+os.pathsep+r'C:\Windows\System32',TEMP=str(OUT/'temp'),TMP=str(OUT/'temp'),
  STRUVOCIVIL_FRESH_PREVIEW='true',GEOAI_LOCAL_REVIEW='true',GEOAI_LOCAL_API_PORT='8027',NEXT_PUBLIC_API_URL='/local-api',
  NEXT_PUBLIC_FIREBASE_AUTH_ENABLED='false',NEXT_PUBLIC_FIREBASE_PASSWORD_PROVIDER_ENABLED='false',NEXT_PUBLIC_FIREBASE_GOOGLE_PROVIDER_ENABLED='false',
  NEXT_PUBLIC_FIREBASE_RECOVERY_ENABLED='false',NEXT_PUBLIC_AUTH_REQUIRE_JWT='true',NEXT_TELEMETRY_DISABLED='1',
  FIREBASE_AUTH_ENABLED='false',ASSISTANT_INFERENCE_APPROVED='false',ENGINEERING_AI_BUDGET_APPROVED='false',PYTHONDONTWRITEBYTECODE='1',
  NODE_OPTIONS='--require="'+(ROOT/'scripts/fresh_preview_node_guard.cjs').as_posix()+'"')
 return env
def available(port):
 with socket.socket() as s:
  s.settimeout(0.3)
  if s.connect_ex(('127.0.0.1',port))==0:raise RuntimeError(f'Preview port {port} occupied; no existing process will be changed')
def owned_process(command,cwd,log):
 with log.open('wb') as stream:return subprocess.Popen(command,cwd=cwd,env=environment(),stdout=stream,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
def stop_owned(process):
 if process.poll() is None:subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,timeout=20)
def ready(url,child):
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}));deadline=time.monotonic()+45
 while time.monotonic()<deadline:
  if child.poll() is not None:raise RuntimeError('Preview process exited; inspect its dedicated log')
  try:
   with opener.open(url,timeout=1) as response:
    if response.status==200:return
  except OSError:pass
  time.sleep(0.25)
 raise RuntimeError('Preview readiness timeout')
parser=argparse.ArgumentParser();parser.add_argument('--build',action='store_true');args=parser.parse_args()
OUT.mkdir(exist_ok=True);(OUT/'temp').mkdir(exist_ok=True)
available(3027);available(8027)
if args.build:
 child=owned_process([str(NODE),'node_modules/next/dist/bin/next','build'],FRONT,OUT/'build.log')
 try:code=child.wait(timeout=180)
 except subprocess.TimeoutExpired:stop_owned(child);raise RuntimeError('Bounded preview build timed out')
 (OUT/'build-result.json').write_text(json.dumps({'exit_code':code,'source':'original frontend; no project copy','normal_builds_unchanged':True},indent=2))
 if code:raise SystemExit(code)
if not (FRONT/'.next-fresh-preview/BUILD_ID').is_file():raise RuntimeError('Build missing; use start-fresh-preview.ps1 -Build')
api=owned_process([str(ROOT/'backend/.venv/Scripts/python.exe'),str(ROOT/'scripts/fresh_preview_gateway.py')],ROOT,OUT/'gateway.log')
frontend=None
try:
 ready('http://127.0.0.1:8027/api/health',api)
 frontend=owned_process([str(NODE),'node_modules/next/dist/bin/next','start','-p','3027','-H','127.0.0.1'],FRONT,OUT/'frontend.log')
 ready('http://127.0.0.1:3027/',frontend)
 (OUT/'running-preview.json').write_text(json.dumps(dict(controller_pid=os.getpid(),frontend_pid=frontend.pid,gateway_pid=api.pid,url='http://127.0.0.1:3027',api='http://127.0.0.1:8027',mode='fresh_preview',full_authenticated_backend=False),indent=2))
 print('Fresh read-only preview: http://127.0.0.1:3027 (Ctrl+C stops only this preview)',flush=True)
 while True:
  if api.poll() is not None or frontend.poll() is not None:raise RuntimeError('A preview child exited')
  time.sleep(1)
except KeyboardInterrupt:pass
finally:
 if frontend is not None:stop_owned(frontend)
 stop_owned(api)
