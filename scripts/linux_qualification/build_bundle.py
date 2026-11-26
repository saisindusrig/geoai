"""Create an allowlisted source bundle; never download/install or import app code."""
import argparse,ast,gzip,hashlib,importlib.metadata as metadata,io,json,platform,re,sys,tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/release-phase-c/linux-application-bundle'

def sha(data):return hashlib.sha256(data).hexdigest()
def write(name,value):
    p=OUT/name;p.write_text(json.dumps(value,indent=2)+'\n');return p

def source_paths():
    paths=[*sorted((ROOT/'backend/app').rglob('*.py')),*sorted((ROOT/'backend/alembic').rglob('*.py')),
        *sorted((ROOT/'backend/tests').rglob('*.py')),*sorted((ROOT/'backend/startup_tests').glob('*.py')),
        *sorted((ROOT/'scripts/linux_qualification').glob('*.py'))]
    paths += [ROOT/p for p in ['backend/app/core/asset-types.json','backend/app/services/exports/assets/struvocivil-main-light.png',
        'backend/app/experimental/cad_review.html','backend/alembic.ini','backend/requirements.txt',
        'backend/tests/conftest.py','backend/tests/test_calculators.py','backend/tests/test_engineering_evidence.py',
        'scripts/private_generated_checks.py','scripts/postcommit_checks.py','scripts/check_recovery_sql_roles.py',
        'scripts/run_application_postgres_qualification.py','scripts/run_application_sql_roles.py',
        'scripts/run_application_qualification.py','scripts/application_qualification_checks.py',
        'scripts/test_compute_trial_contracts.py','scripts/test_saved_result_view.py',
        'scripts/check_compute_trial_preparation.py',
        'scripts/qualify_batch1_migrations.py','scripts/test_batch1_migration.py',
        'docs/release-phase-c/application-qualification/report.md',
        'docs/release-phase-c/application-qualification/summary.json',
        'docs/release-phase-c/application-qualification/postgres-application-results.json',
        'docs/release-phase-c/application-qualification/postgres-role-results.json',
        'docs/release-phase-c/application-qualification/trial2-verification.json',
        'docs/release-phase-c/budget-pilot/compute-trial-preparation.json',
        'docs/release-phase-c/budget-pilot/profile.json']]
    for p in paths:
        if not p.is_file() or p.is_symlink() or p.resolve()!=p:raise RuntimeError('Missing/linked source')
        if p.suffix=='.py':ast.parse(p.read_text(encoding='utf-8-sig'))
    return sorted(set(paths))

def main():
    global OUT
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.output:
        candidate=args.output.resolve()
        if not candidate.is_relative_to(ROOT/'docs/release-phase-c'):raise RuntimeError('Evidence output must remain inside qualification docs')
        OUT=candidate
    OUT.mkdir(exist_ok=True)
    sources=source_paths()
    inventory=sorted([dict(name=d.metadata['Name'],version=d.version) for d in metadata.distributions() if d.metadata.get('Name')],key=lambda d:d['name'].lower())
    write('windows-python-reference.json',dict(platform=platform.platform(),python=sys.version.split()[0],scope='Reference only; not a Linux dependency closure or portable venv',distributions=inventory))
    direct=[];missing=[]
    for line in (ROOT/'backend/requirements.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'):continue
        match=re.match(r'([A-Za-z0-9_.-]+)(\[[^]]+\])?',line)
        name,extras=match.group(1),match.group(2) or ''
        try:version=metadata.version(name);direct.append(name+extras+'=='+version)
        except metadata.PackageNotFoundError:missing.append(name);direct.append(line+' # unavailable locally')
    (OUT/'requirements.linux.in').write_text('# Direct-version candidate from Windows; resolve full closure on Ubuntu24.04/cp312. NOT a --require-hashes lock.\n'+'\n'.join(direct)+'\n')
    write('dependency-status.json',dict(status='BLOCKED',target=dict(os='Ubuntu 24.04',architecture='amd64',python='CPython 3.12',postgresql='17.11',postgis='3.6.4',redis='7.4.8'),
        linux_wheels=[],linux_lock=None,missing_local_direct_metadata=missing,
        missing=['Complete Linux cp312 wheel closure and SHA-256 lock','Exact OS Python/OpenSSL/strace/font/native library revisions and SONAME inventory','Linux dynamic-linker/proj/gdal dataset validation'],
        install_or_download_performed=False))
    sibling=OUT.parent/'wheel-results.json'
    if sibling.is_file():
        closure=json.loads(sibling.read_text())
        if closure.get('status')=='HASHED_CROSS_TARGET_CLOSURE':
            write('dependency-status.json',dict(status='BLOCKED_NATIVE_VALIDATION',linux_wheels=closure['packages'],
                wheels_included_in_source_archive=False,external_wheelhouse='../wheelhouse',external_lock='../requirements.linux.lock',
                native_loader='BLOCKED',linux_runtime='PENDING',packages_installed=False))
    externals=[]
    for name in ['struvocivil-noble-amd64-offline.tar.gz','struvocivil-apt-fix-final-20261028.tar.gz','struvocivil-trial2-evidence-20261028.tar.gz']:
        p=Path('C:/Users/ADMIN/Downloads')/name
        if p.is_file():
            digest=hashlib.sha256()
            with p.open('rb') as stream:
                for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
            row=dict(name=name,bytes=p.stat().st_size,sha256=digest.hexdigest(),included_in_source_bundle=False)
            if name!='struvocivil-trial2-evidence-20261028.tar.gz':
                row['deb_members']=[]
                with tarfile.open(p,mode='r|gz') as archive:
                    for member in archive:
                        if member.isfile() and member.name.endswith('.deb'):
                            digest=hashlib.sha256()
                            stream=archive.extractfile(member)
                            for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
                            row['deb_members'].append(dict(path=member.name,bytes=member.size,sha256=digest.hexdigest()))
            externals.append(row)
    write('external-artifacts.json',externals)
    manifest=[dict(path=p.relative_to(ROOT).as_posix(),bytes=p.stat().st_size,sha256=sha(p.read_bytes())) for p in sources]
    write('source-manifest.json',manifest)
    suites=['native-files','migration-chain','postgres-domain','postgres-roles','application-http','process-recovery','redis-runtime']
    write('test-plan.json',dict(status='PENDING',suites=[dict(id=s,status='PENDING') for s in suites],expected_exit_code_after_all_actual_success=0,
        no_mock_redis=True,native_private_local=True,real_process_sigkill_cases=6,real_cooldown_seconds=3600,minimum_budget_seconds=11101,
        migration_status='013 reuses only validated compatible tables; fresh/012 upgrade and schema-drift tests pass on Windows PostgreSQL 17.11. Linux execution remains PENDING.'))
    payload={p.relative_to(ROOT).as_posix():p.read_bytes() for p in sources}
    for name in ['README.md','requirements.linux.in','windows-python-reference.json','dependency-status.json','external-artifacts.json','source-manifest.json','test-plan.json','linux-environment.template.json','native-packages.required.json','readiness.md','readiness.json']:
        payload['qualification/'+name]=(OUT/name).read_bytes()
    bundle_manifest=[dict(path=k,bytes=len(v),sha256=sha(v)) for k,v in sorted(payload.items())]
    payload['qualification/BUNDLE-MANIFEST.json']=(json.dumps(bundle_manifest,indent=2)+'\n').encode()
    target=OUT/'struvocivil-linux-application-source.tar.gz'
    with target.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0) as compressed:
            with tarfile.open(fileobj=compressed,mode='w') as archive:
                for name,data in sorted(payload.items()):
                    member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o644;member.mtime=0;member.uid=member.gid=0
                    archive.addfile(member,io.BytesIO(data))
    # Re-read every archived byte and reject any unexpected/unsafe member.
    with tarfile.open(target) as archive:
        actual={m.name:sha(archive.extractfile(m).read()) for m in archive.getmembers() if m.isfile()}
    assert actual=={k:sha(v) for k,v in payload.items()}
    write('bundle-verification.json',dict(status='PASS_SOURCE_PACKAGING_ONLY',source_files=len(sources),archive_files=len(payload),archive_bytes=target.stat().st_size,sha256=sha(target.read_bytes()),
        all_archive_payload_hashes_verified=True,linux_runtime_results='PENDING',offline_execution_readiness='BLOCKED'))
    checksums=[]
    for p in sorted(OUT.iterdir()):
        if p.is_file() and p.name!='SHA256SUMS':checksums.append(sha(p.read_bytes())+'  '+p.name)
    (OUT/'SHA256SUMS').write_text('\n'.join(checksums)+'\n')
    print(json.dumps(dict(source_bundle=str(target),files=len(payload),source_files=len(sources),sha256=sha(target.read_bytes()),offline_execution_readiness='BLOCKED')))

if __name__=='__main__':main()
