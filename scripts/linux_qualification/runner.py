"""Future isolated Linux trial. Default is a read-only plan, never execution."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
SUITES=['native-files','migration-chain','postgres-domain','postgres-roles','application-http','process-recovery','redis-runtime']
SUITE_TIMEOUTS={'native-files':300,'migration-chain':300,'postgres-domain':300,'postgres-roles':180,
                'application-http':300,'process-recovery':900,'redis-runtime':12000}

def verify_manifest(path):
    packet=json.loads(Path(path).read_text())
    for row in packet:
        relative=Path(row['path'])
        if (relative.is_absolute() or '..' in relative.parts or ':' in row['path'] or '\\' in row['path']
            or any(x.startswith('.env') or x in {'.git','.local-development','.fresh-local','storage','dev.db'} for x in relative.parts)):
            raise RuntimeError('Unsafe manifest path')
        p=ROOT/relative
        if p.is_symlink() or p.resolve()!=p or hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:
            raise RuntimeError('Source manifest mismatch: '+row['path'])
    return len(packet)

def verify_dependencies(path):
    manifest=Path(path).resolve();data=json.loads(manifest.read_text())
    if data.get('status')!='COMPLETE' or data.get('target')!={'os':'Ubuntu 24.04','architecture':'amd64','python':'3.12'} or not data.get('packages'):
        raise RuntimeError('Complete Linux dependency manifest required')
    lock=manifest.parent/'requirements.linux.lock'
    if hashlib.sha256(lock.read_bytes()).hexdigest()!=data['lock_sha256']:raise RuntimeError('Dependency lock mismatch')
    from packaging.tags import sys_tags,parse_tag
    from packaging.utils import canonicalize_name,parse_wheel_filename
    from packaging.requirements import Requirement
    from zipfile import ZipFile
    compatible=set(sys_tags());declared={canonicalize_name(p['name']):p['version'] for p in data['packages']}
    for line in (ROOT/'backend/requirements.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'):continue
        requirement=Requirement(line)
        version=declared.get(canonicalize_name(requirement.name))
        if not version or not requirement.specifier.contains(version):raise RuntimeError('Missing/incompatible direct requirement')
    for package in data['packages']:
        if importlib.metadata.version(package['name'])!=package['version']:raise RuntimeError('Installed version mismatch')
        wheel=manifest.parent/'wheelhouse'/package['wheel']
        if Path(package['wheel']).name!=package['wheel'] or wheel.suffix!='.whl' or wheel.is_symlink() or not wheel.resolve().is_relative_to(manifest.parent/'wheelhouse'):
            raise RuntimeError('Unsafe wheel path')
        if hashlib.sha256(wheel.read_bytes()).hexdigest()!=package['sha256']:raise RuntimeError('Wheel hash mismatch')
        name,version,_,tags=parse_wheel_filename(wheel.name)
        if canonicalize_name(name)!=canonicalize_name(package['name']) or str(version)!=package['version'] or not tags&compatible:
            raise RuntimeError('Incompatible wheel identity/tags')
        with ZipFile(wheel) as archive:
            records=[n for n in archive.namelist() if n.endswith('.dist-info/WHEEL')]
            if len(records)!=1:raise RuntimeError('Invalid wheel metadata')
            actual_tags=set()
            for line in archive.read(records[0]).decode().splitlines():
                if line.startswith('Tag: '):actual_tags.update(parse_tag(line[5:]))
            if not actual_tags&compatible:raise RuntimeError('Wheel ABI/platform mismatch')
    return len(data['packages'])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true',help='Only after separate approval on a disposable Linux host')
    parser.add_argument('--workspace',type=Path)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--dependency-manifest',type=Path)
    parser.add_argument('--pg-bin',type=Path,default=Path('/usr/lib/postgresql/17/bin'))
    parser.add_argument('--redis-bin',type=Path,default=Path('/usr/bin/redis-server'))
    args=parser.parse_args()
    count=verify_manifest(args.manifest)
    plan=dict(status='PENDING',source_files_verified=count,host=platform.system(),suites={s:'PENDING' for s in SUITES},
        minimum_runtime_seconds=3*3600+301,services_started=False,
        required=['Ubuntu 24.04 amd64','unprivileged dedicated account','Python 3.12 + complete hashed Linux wheelhouse',
                  'PostgreSQL 17.11 + PostGIS 3.6.4','Redis 7.4.8 with TLS','openssl','strace (child ptrace/injection permitted)',
                  'private trusted ancestor directories','8 GiB free scratch plus unpacked dependencies; see README'])
    if not args.run:
        if args.output:args.output.write_text(json.dumps(plan,indent=2))
        print(json.dumps(plan,indent=2));return 0
    if sys.platform!='linux' or os.geteuid()==0:raise RuntimeError('Dedicated non-root Linux account required')
    if not args.dependency_manifest:raise RuntimeError('Verified Linux dependency manifest required')
    dependency_count=verify_dependencies(args.dependency_manifest)
    if not args.workspace:raise RuntimeError('Explicit fresh workspace required')
    sys.path.insert(0,str(HERE))
    from fixtures import Trial
    from suites import execute
    results=[]
    # Allocate a cleanup-capable shell before fallible constructor/setup work.
    trial=Trial.__new__(Trial)
    import signal
    def timed_out(signum,frame):raise TimeoutError('Qualification suite deadline exceeded')
    def terminated(signum,frame):raise KeyboardInterrupt('Trial termination requested')
    previous_alarm=signal.signal(signal.SIGALRM,timed_out)
    previous_term=signal.signal(signal.SIGTERM,terminated)
    try:
        signal.alarm(300)
        trial.__init__(ROOT,args.workspace,args.pg_bin,args.redis_bin)
        trial.start();trial.versions['verified_python_packages']=dependency_count
        for suite in SUITES:
            signal.alarm(SUITE_TIMEOUTS[suite])
            try:
                detail=execute(suite,trial)
                results.append(dict(suite=suite,status='PASS',detail=detail))
            except Exception as exc:
                # Avoid tracebacks/connection strings containing synthetic passwords.
                results.append(dict(suite=suite,status='FAIL',error_type=type(exc).__name__))
            trial.write_json('results.json',dict(status='RUNNING',results=results))
    finally:
        signal.alarm(0)
        if hasattr(trial,'owner'):
            from owned_process import cleanup as release_owned
            cleanup=release_owned(trial.owner,trial.engines,trial.handles)
        else:cleanup={'all_owned_children_stopped':True,'setup_failed_before_ownership':True}
        signal.signal(signal.SIGALRM,previous_alarm);signal.signal(signal.SIGTERM,previous_term)
        overall='PASS' if len(results)==len(SUITES) and all(r['status']=='PASS' for r in results) and cleanup['all_owned_children_stopped'] and not cleanup.get('resource_cleanup_errors') else 'FAIL'
        if getattr(trial,'owns_workspace',False) and trial.work.is_dir():
            trial.write_json('cleanup.json',cleanup)
            trial.write_json('results.json',dict(status=overall,results=results,cleanup=cleanup,versions=trial.versions,
                scope='Synthetic native Linux integration only; no production/factory/identity certification',public_launch=False,engineering_certification=False))
    print(json.dumps(dict(status=overall,evidence=str(trial.work/'results.json'))))
    return 0 if overall=='PASS' else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as exc:
        print(json.dumps(dict(status='BLOCKED',error_type=type(exc).__name__)))
        raise SystemExit(2)
