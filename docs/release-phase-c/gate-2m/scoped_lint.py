"""Only changed frontend files, no broad test suite or original environment loading."""
from pathlib import Path
import os
import subprocess
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).parent
NODE=ROOT/'.local-tooling/node-24.22.1-validation/runtime/node-v24.22.1-win-x64/node.exe'
env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','COMSPEC','PATHEXT','WINDIR')}
env.update(PATH=str(NODE.parent)+os.pathsep+r'C:\Windows\System32',STRUVOCIVIL_FRESH_PREVIEW='true',
 NODE_OPTIONS='--require="'+(ROOT/'scripts/fresh_preview_node_guard.cjs').as_posix()+'"',TEMP=str(OUT/'temp'),TMP=str(OUT/'temp'))
files=['lib/firebase-auth.ts','lib/api.ts','components/auth/RequireAuth.tsx','components/auth/SessionBoundary.tsx','app/login/LoginPageInner.tsx','next.config.ts']
with (OUT/'scoped-lint.log').open('wb') as log:
 result=subprocess.run([str(NODE),'node_modules/eslint/bin/eslint.js',*files,'--max-warnings','0'],cwd=ROOT/'frontend',env=env,stdout=log,stderr=subprocess.STDOUT,timeout=40)
print('Scoped ESLint exit:',result.returncode);raise SystemExit(result.returncode)
