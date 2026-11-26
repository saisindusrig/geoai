"""Default-off, exact synthetic portal trial permission; not an OS sandbox."""
import contextvars
import hashlib
import json
import os
from pathlib import Path
import stat
import threading
import uuid

class MemberBenchmarkPolicy:
    def __init__(self, repo, root, admission):
        self.root=Path(root);self.repo=Path(repo)
        choices={self.root/'member-benchmark/admission.json':('assembly',9),self.root/'cantilever-benchmark/admission.json':('elastic',6)}
        if Path(admission) not in choices:raise RuntimeError('Exact benchmark admission required')
        self.route,self.max_runs=choices[Path(admission)]
        self.data=json.loads(self.regular(admission).read_text(encoding='utf-8-sig'))
        self.project=self.data['project_id'];self.revision=self.data['model_revision_id']
        if type(self.project) is not int or self.project<=0 or type(self.revision) is not int or self.revision<=0:raise RuntimeError('Invalid synthetic identity')
        self.exe=self.repo/'.cache/opensees/OpenSees3.8.0/bin/OpenSees.exe'
        self.artifacts=self.root/'member-benchmark/artifacts/opensees-benchmark'
        if os.environ.get('GEOAI_ENGINEERING_ARTIFACT_ROOT')!=str(self.artifacts.parent) or os.environ.get('GEOAI_OPENSEES_EXECUTABLE')!=str(self.exe):raise RuntimeError('Exact disposable artifact/runtime configuration required')
        expected={str(self.exe),str(self.exe.parent/'libiomp5md.dll'),str(self.exe.parent.parent/'lib/tcl8.6/init.tcl')}
        if set(self.data['runtime_sha256'])!=expected:raise RuntimeError('Incomplete runtime admission')
        for name,digest in self.data['runtime_sha256'].items():
            if hashlib.sha256(self.regular(name).read_bytes()).hexdigest()!=digest:raise RuntimeError('Runtime identity changed')
        self.enabled=contextvars.ContextVar('member_benchmark_request',default=False)
        self.count=0;self.lock=threading.Lock()

    @staticmethod
    def regular(name):
        p=Path(name)
        for parent in [p,*p.parents]:
            info=os.lstat(parent)
            if getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:raise RuntimeError('Linked benchmark path rejected')
        if not p.is_file() or p.stat().st_nlink!=1:raise RuntimeError('Regular single-link benchmark file required')
        return p

    def allows_read(self,path):
        return str(path) in self.data['runtime_sha256']

    def permits_request(self,method,path,payload):
        if method!='POST' or not isinstance(payload,dict):return False
        route=getattr(self,'route','assembly');base=f'/api/projects/{self.project}/engineering/{route}/'
        if path==base+'inputs':return payload.get('model_revision_id')==self.revision and payload.get('units') in ('SI','N-mm') and (route!='elastic' or payload.get('kind')=='cantilever')
        if path==base+'proposals':return payload.get('model_revision_id')==self.revision and payload.get('provider')=='mock'
        return path==base+'authorize-run' and payload.get('authorize_solver') is True

    def admit_child(self,args):
        executable,argv,cwd,env=args
        import subprocess
        expected=[str(self.exe),'model.tcl']
        if (not self.enabled.get() or executable not in (None,str(self.exe))
                or argv not in (expected,subprocess.list2cmdline(expected))):raise PermissionError('Only authorized exact portal solver child admitted')
        for name,digest in self.data['runtime_sha256'].items():
            if hashlib.sha256(self.regular(name).read_bytes()).hexdigest()!=digest:raise PermissionError('Runtime changed before solver launch')
        folder=Path(cwd)
        if folder.parent!=self.artifacts or str(uuid.UUID(folder.name))!=folder.name:raise PermissionError('Disposable solver run directory required')
        script=self.regular(folder/'model.tcl')
        if script.stat().st_size>100000:raise PermissionError('Oversized solver input')
        allowed={'SystemRoot','WINDIR','PATH','TEMP','TMP','TCL_LIBRARY','USERPROFILE','HOME','OMP_NUM_THREADS'}
        if not isinstance(env,dict) or set(env)!=allowed or env['TCL_LIBRARY']!=str(self.exe.parent.parent/'lib/tcl8.6') or env['TEMP']!=str(folder) or env['TMP']!=str(folder) or env['HOME']!=str(folder) or env['USERPROFILE']!=str(folder) or env['PATH']!=str(self.exe.parent)+';'+str(Path(os.environ['SystemRoot'])/'System32') or env['OMP_NUM_THREADS']!='1':raise PermissionError('Solver child must not inherit application credentials/environment')
        # Only the reviewed production generator may submit Tcl, never uploaded scripts.
        import sys
        frame=sys._getframe();trusted=False
        while frame:
            if frame.f_code.co_name=='run' and Path(frame.f_code.co_filename)==self.repo/'backend/app/services/design/elastic_frame.py':trusted=True
            frame=frame.f_back
        if not trusted:raise PermissionError('Unreviewed solver caller')
        with self.lock:
            if self.count>=self.max_runs:raise PermissionError('Exact admitted benchmark and mandatory prerequisite run budget exhausted')
            self.count+=1
