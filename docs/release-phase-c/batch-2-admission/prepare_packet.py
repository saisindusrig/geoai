"""Read-only input verification and admission-document packaging. No app imports."""
import ast,email,hashlib,io,json,re,shutil,struct,tarfile,urllib.parse,zipfile
from pathlib import Path,PurePosixPath
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import cpython_tags,compatible_tags,parse_tag
from packaging.utils import canonicalize_name,parse_wheel_filename
from packaging.version import Version

ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent
B1=ROOT/'docs/release-phase-c/batch-1'
DOWNLOADS=Path('C:/Users/ADMIN/Downloads')
BASE='/srv/struvocivil-qualification'
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()
def write(name,data):
    (OUT/name).write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def safe_relative(name):
    p=PurePosixPath(name)
    return not(p.is_absolute() or '..' in p.parts or ':' in name or '\\' in name or any(x.startswith('.env') or x in {'.git','dev.db','context.json'} for x in p.parts))
entries=[]
def admit(path,destination,kind):
    path=path.absolute()
    assert path.is_file() and not path.is_symlink() and path.resolve()==path
    assert safe_relative(destination)
    entries.append(dict(source_path=str(path),bytes=path.stat().st_size,sha256=sha(path),payload_path=destination,
        classification=kind,work_staging='/mnt/data/struvocivil-batch2-admission/incoming/'+destination,
        cloudshell_staging='$HOME/struvocivil-batch2-admission/incoming/'+destination,
        ubuntu_staging=BASE+'/incoming/'+destination,
        currently_accessible='LOCAL_WINDOWS_ONLY',transfer_authorized=False))

# Recheck historical evidence bytes; never execute its scripts.
prior_lines=(B1/'SHA256SUMS').read_text().splitlines();prior_bad=[]
for line in prior_lines:
    expected,name=line.split('  ',1)
    assert safe_relative(name)
    if not (B1/name).is_file() or sha(B1/name)!=expected:prior_bad.append(name)
assert not prior_bad,prior_bad
wheel=read(B1/'wheel-results.json');packages=wheel['packages'];assert len(packages)==97
lock=(B1/'requirements.linux.lock').read_text()
locked={}
for line in lock.splitlines():
    m=re.fullmatch(r'([A-Za-z0-9_.-]+)==(\S+) --hash=sha256:([a-f0-9]{64})',line)
    assert m,line
    name=canonicalize_name(m[1]);assert name not in locked;locked[name]=(m[2],m[3])
assert set(locked)=={canonicalize_name(p['name']) for p in packages}
actual_files={p.name for p in (B1/'wheelhouse').iterdir() if p.is_file()}
assert actual_files=={p['wheel'] for p in packages}
platforms=['manylinux_2_'+str(i)+'_x86_64' for i in range(39,4,-1)]+['manylinux2014_x86_64','manylinux2010_x86_64','manylinux1_x86_64']
tags=set(cpython_tags((3,12),platforms=platforms))|set(compatible_tags((3,12),interpreter='cp312',platforms=platforms))
metadata={};gis_data=[]
for p in packages:
    path=B1/'wheelhouse'/p['wheel'];name=canonicalize_name(p['name'])
    assert locked[name]==(p['version'],p['sha256']) and sha(path)==p['sha256']
    wn,wv,_,wt=parse_wheel_filename(path.name)
    assert canonicalize_name(wn)==name and Version(p['version'])==wv and wt&tags
    with zipfile.ZipFile(path) as z:
        meta_names=[n for n in z.namelist() if n.endswith('.dist-info/METADATA')]
        tag_names=[n for n in z.namelist() if n.endswith('.dist-info/WHEEL')];assert len(meta_names)==len(tag_names)==1
        meta=email.message_from_bytes(z.read(meta_names[0]));internal=set()
        for line in z.read(tag_names[0]).decode().splitlines():
            if line.startswith('Tag: '):internal.update(parse_tag(line[5:]))
        assert internal&tags and canonicalize_name(meta['Name'])==name and Version(meta['Version'])==wv
        assert SpecifierSet(meta.get('Requires-Python') or '').contains('3.12.0')
        metadata[name]=meta
        resources=[n for n in z.namelist() if n.endswith('proj.db') or '/gdal_data/' in n or '/share/proj/' in n]
        if resources:gis_data.append(dict(wheel=path.name,resource_count=len(resources),proj_databases=[n for n in resources if n.endswith('proj.db')],examples=resources[:8]))
    admit(path,'wheelhouse/'+path.name,'published Linux wheel; no execution')
# Independently evaluate Linux dependency markers and extras, not Windows markers.
env={**wheel['target'],'os_name':'posix','sys_platform':'linux','platform_machine':'x86_64','platform_system':'Linux','python_version':'3.12','python_full_version':'3.12.0','extra':''}
required={};extras={}
def require(req):
    n=canonicalize_name(req.name)
    assert n in locked and req.specifier.contains(locked[n][0]),str(req)
    required.setdefault(n,set()).add(str(req.specifier));extras.setdefault(n,set()).update(req.extras)
for line in (ROOT/'backend/requirements.txt').read_text().splitlines():
    if line.strip() and not line.startswith('#'):require(Requirement(line))
for _ in range(30):
    before={n:(set(v),set(extras[n])) for n,v in required.items()}
    for n in list(required):
        for text in metadata[n].get_all('Requires-Dist',[]):
            req=Requirement(text)
            if req.marker is None or any(req.marker.evaluate({**env,'extra':e}) for e in {'',*extras[n]}):require(req)
    if before=={n:(set(v),set(extras[n])) for n,v in required.items()}:break
else:raise AssertionError('Dependency closure did not converge')
assert set(required)==set(locked)

source=B1/'bundle/struvocivil-linux-application-source.tar.gz'
expected=read(B1/'bundle/bundle-verification.json');assert sha(source)==expected['sha256']
with tarfile.open(source) as archive:
    members=archive.getmembers();assert len(members)==496 and len({m.name for m in members})==len(members)
    assert all(m.isfile() and safe_relative(m.name) for m in members)
    contents=read(B1/'bundle/source-manifest.json');assert len(contents)==484
    internal=json.loads(archive.extractfile('qualification/BUNDLE-MANIFEST.json').read())
    assert all(hashlib.sha256(archive.extractfile(x['path']).read()).hexdigest()==x['sha256'] for x in internal)
    for row in contents:
        assert safe_relative(row['path'])
        assert sha(ROOT/row['path'])==row['sha256']
        assert hashlib.sha256(archive.extractfile(row['path']).read()).hexdigest()==row['sha256']
    for name in ['runner','fixtures','suites','database','worker']:
        assert 'scripts/linux_qualification/'+name+'.py' in {x['path'] for x in contents}
    migration='backend/alembic/versions/013_durable_recovery.py'
    migration_sha=hashlib.sha256(archive.extractfile(migration).read()).hexdigest()
admit(source,'source/'+source.name,'allowlisted source and historical synthetic qualification evidence')
for name in ['requirements.linux.lock','wheel-results.json','native-library-audit.json','linux-environment.candidate.json','harness-validation.json','summary.json']:
    admit(B1/name,'metadata/'+name,'sanitized qualification metadata; candidate is NOT COMPLETE')
for name in ['source-manifest.json','bundle-verification.json','external-artifacts.json']:
    admit(B1/'bundle'/name,'metadata/'+name,'source/package provenance manifest')
for name in ['report.md','migration-results.json','roles/postgres-role-results.json','roles/postgres-role-cleanup.json','application/postgres-application-results.json']:
    admit(B1/name,'metadata/batch-1/'+name,'historical synthetic-only Batch 1 qualification evidence; not Linux acceptance')

# Both native inputs are independently hashed; each embedded DEB is also checked.
externals=read(B1/'bundle/external-artifacts.json');native_records=[];native_names=set();missing_candidates=[];repo_sources=[]
missing_names={'python3.12-venv','python3-pip-whl','python3-setuptools-whl','strace','libunwind8'}
for artifact in externals:
    if not artifact.get('deb_members'):continue
    path=DOWNLOADS/artifact['name'];assert path.stat().st_size==artifact['bytes'] and sha(path)==artifact['sha256']
    members={x['path']:x for x in artifact['deb_members']};seen=set()
    with tarfile.open(path,mode='r|gz') as archive:
        for m in archive:
            if not m.isfile():continue
            if m.name.endswith('.deb'):
                assert m.name in members
                h=hashlib.sha256()
                stream=archive.extractfile(m)
                for chunk in iter(lambda:stream.read(1048576),b''):h.update(chunk)
                assert h.hexdigest()==members[m.name]['sha256'];seen.add(m.name)
                filename=urllib.parse.unquote(PurePosixPath(m.name).name)
                package,version,architecture=filename[:-4].rsplit('_',2);native_names.add(package)
                native_records.append(dict(archive=path.name,member=m.name,package=package,version=version,architecture=architecture,bytes=m.size,sha256=h.hexdigest()))
            elif path.name.startswith('struvocivil-noble') and m.name.endswith('sources.build.list'):
                repo_sources=archive.extractfile(m).read().decode().splitlines()
            elif path.name.startswith('struvocivil-noble') and '/evidence/apt-lists/' in m.name and m.name.endswith('_Packages'):
                row={};last=None
                def flush():
                    if row.get('Package') in missing_names:
                        missing_candidates.append({**{k:row.get(k) for k in ['Package','Version','Architecture','Depends','Filename','SHA256','Size']},'index_member':m.name,'artifact_present':False,'verification':'EXPECTED HASH FROM ARCHIVED INDEX ONLY; file absent'})
                for raw in archive.extractfile(m):
                    line=raw.decode(errors='replace').rstrip('\r\n')
                    if not line:flush();row={};last=None
                    elif line[0].isspace() and last:row[last]+=' '+line.strip()
                    elif ': ' in line:last,value=line.split(': ',1);row[last]=value
                flush()
    assert seen==set(members) and len(seen)==277
    admit(path,'native/'+path.name,'existing public offline native packages and provenance; NOT installation approval')
assert not missing_names&native_names
selected_versions={'python3.12-venv':'3.12.3-1ubuntu0.17','python3-pip-whl':'24.0+dfsg-1ubuntu1.3','python3-setuptools-whl':'68.1.2-2ubuntu1.2','strace':'6.8-0ubuntu2'}
selected=[]
for n in sorted(missing_names):
    candidates=[x for x in missing_candidates if x['Package']==n and (n not in selected_versions or x['Version']==selected_versions[n])]
    assert candidates,n
    selected.append(candidates[0])

native=read(B1/'native-library-audit.json');assert len(native['native_objects'])==357 and len(native['wheels'])==97
# Evaluate only the existing pure byte parser function, never its driver or
# native objects. Its original driver writes historical evidence, so do not run it.
tree=ast.parse((ROOT/'scripts/audit_batch1_wheels.py').read_text())
function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='dynamic')
scope={'struct':struct}
exec(compile(ast.Module(body=[function],type_ignores=[]),'<ELF byte parser>','exec'),scope)
observed=[]
for p in packages:
    with zipfile.ZipFile(B1/'wheelhouse'/p['wheel']) as z:
        for member in z.namelist():
            if '.so' not in member:continue
            info=scope['dynamic'](z.read(member))
            if info:observed.append(dict(wheel=p['wheel'],member=member,**info))
normalize=lambda values:sorted(values,key=lambda x:(x['wheel'],x['member']))
assert normalize(observed)==normalize(native['native_objects'])
library_packages={'ld-linux-x86-64.so.2':'libc6','libc.so.6':'libc6','libdl.so.2':'libc6','libm.so.6':'libc6','libpthread.so.0':'libc6','libresolv.so.2':'libc6','librt.so.1':'libc6','libgcc_s.so.1':'libgcc-s1','libstdc++.so.6':'libstdc++6','libexpat.so.1':'libexpat1','libz.so.1':'zlib1g'}
assert set(native['external_sonames'])==set(library_packages)
write('native-reconciliation.json',dict(status='PASS_STATIC_INVENTORY_ONLY',deb_records=native_records,deb_count=554,
    sonames=[dict(soname=s,ubuntu_package=p,candidate_debs=[x for x in native_records if x['package']==p],target_resolution='PENDING_UBUNTU') for s,p in library_packages.items()],
    gis_wheel_data=gis_data,repo_sources_recorded=repo_sources,missing_native_files=selected,
    trust='Archive and DEB bytes verified against existing manifests. Prior trial authenticated repository chain; no new signature run or target APT simulation here.',
    gis_risk='OS libgdal34t64 3.8.4 and gdal-data/plugins 3.13.2 coexist in candidate sets; vendor wheel GIS libraries/data are independent. Native imports, RPATH and data compatibility require actual Ubuntu; do not mix or override search paths to force PASS.'))

clock=[('startup',300),('native-files',300),('migration-chain',300),('postgres-domain',300),('postgres-roles',180),('application-http',300),('process-recovery',900),('redis-runtime',12000)]
timeline=[];elapsed=0
for name,seconds in clock:
    timeline.append(dict(stage=name,alarm_seconds=seconds,cumulative_allocated_start_seconds=elapsed,cumulative_allocated_end_seconds=elapsed+seconds));elapsed+=seconds
write('execution-timeline.json',dict(status='PLANNED_NOT_EXECUTED',recorded_minimum_seconds=11101,allocated_sequential_alarm_seconds=elapsed,
    exact_alarm_schedule=timeline,
    milestone_schedule=['At end of startup, real begin_recovery commits not_before=C+3600 and expires_at=C+7200.',
        'First six suites run sequentially while initial 3600-second cooldown elapses; process case waits actual 301-second lease age.',
        'Redis suite requires early admission refusal before first not_before; then waits until C+3600. If prior stages exceed cooldown this early-refusal assertion may fail rather than prove that condition.',
        'After initial admission and genuine EVAL/WAITAOF operations, owned Redis is SIGKILLed and restarted. A new review at R sets not_before=R+3600 and expires_at=R+7200.',
        'Wait until R+3600 for genuine re-admission, then until R+7200 for actual expiry refusal. No backdated SQL or fake clock.',
        'Owned-child cleanup and sanitized evidence export occur after suites, separately from any VM/disk deletion.'],
    nominal_execution='About 3h plus startup/operations; retain recorded conservative 3h05m01s. Not a measured runtime.',
    planning_window=dict(preparation_and_transfer_minutes=60,allocated_suite_alarm_minutes=243,cleanup_and_export_minutes=30,contingency_minutes=27,total_minutes=360),
    warning='4h03m is an allocation, not an OS-enforced global upper bound. Python signal delivery/native calls and engine disposal can delay cleanup. Recommend separate 6h owner-approved lifetime rather than a four-hour reuse; no infrastructure authorized here.'))
cleanup_limits=[
    dict(issue='Constructor occurs before runner try/finally',effect='Early directory/port validation failure can retain private scratch; no child services are started in constructor.'),
    dict(issue='stop() disposes engines before child termination without per-operation exception guards',effect='A disposal exception or stall can prevent reaching later child cleanup; cannot certify cleanup on all failures statically.'),
    dict(issue='spawn uses new sessions but stop signals direct child handles; command() subprocess children are not in self.children',effect='Whole process-group/strace descendant cleanup is not guaranteed for interrupted commands. Require reviewed containment/supervisor or harness hardening before execution.'),
    dict(issue='SIGTERM/normal exceptions enter cleanup; parent SIGKILL/power loss cannot',effect='Need independent owner-controlled watchdog and exact resource identity inventory. Application stop never deletes VM/disks.'),
    dict(issue='No OS hard global deadline; alarms are Python-level',effect='Use a separately approved supervisor/cgroup boundary and external cutoff. Do not treat timeout sum as guaranteed cleanup completion.'),
]
write('cleanup-review.json',dict(status='BLOCKED_UNCONDITIONAL_CLEANUP_CLAIM',observed=['Owned Popen handles recorded','15s terminate wait then kill and 10s wait','Startup/per-suite SIGALRM and SIGTERM hook','SIGKILL fixtures target checked owned child PIDs','Private forensic state is retained'],limitations=cleanup_limits,source_unchanged=True))

migrations=read(B1/'migration-results.json');assert len(migrations['checks'])==19 and all(x['passed'] for x in migrations['checks'])
candidate=read(B1/'linux-environment.candidate.json');assert candidate['status']=='PENDING_NATIVE_VALIDATION'
write('evidence-verification.json',dict(wheels_verified=97,wheel_bytes=sum(p['bytes'] for p in packages),lock_entries=97,lock_sha256=sha(B1/'requirements.linux.lock'),
    lock_and_linux_marker_closure='PASS_STATIC',missing_or_mismatched_wheels=[],unexpected_wheel_files=[],
    source_archive_sha256=sha(source),source_archive_members=496,source_files_verified_against_current_source_and_archive=484,
    source_migration_013_sha256=migration_sha,migration_assertions=19,prior_checksum_entries_verified=len(prior_lines),prior_checksum_mismatches=[],
    native_deb_member_hashes_verified=554,elf_inventory_objects=357,elf_objects_reparsed_from_verified_wheel_bytes=357,candidate_environment_status=candidate['status'],
    local_artifact_integrity='PASS',complete_runtime_prerequisites='BLOCKED',native_tests='PENDING',suites_executed_this_task=0,
    prior_reports_note='Original linux-application-bundle reports predate Batch 1; their missing-wheel and 001/013-collision statements are historical. Use corrected Batch 1 bundle, not that older source archive.'))
write('missing-prerequisites.json',dict(status='BLOCKED',missing_artifact_candidates=selected,
    other_missing=[
        'Actual Ubuntu24.04 installed package/base-image inventory and target-specific authenticated APT simulation for added packages.',
        'Linux loader/RPATH/symbol-version resolution and successful imports for 97 wheels / 357 native objects; GIS/font/PROJ data checks.',
        'A genuinely verified Linux environment manifest; existing candidate must NOT be relabelled COMPLETE.',
        'Approved dedicated unprivileged account, trusted 0700 source/scratch parent, free loopback ports 5547/16379, at least 8GiB free scratch beyond all installed/transferred data.',
        'Reviewed process-group/descendant containment, resilient cleanup path and independent resource watchdog before admission to execution.',
        'Separately approved transfer destination accessible to Work or Cloud Shell; remote copies do not currently have verified availability.',
        'Separate owner authorization for acquisition of the five missing DEBs and any target-derived dependencies; transfer, environment provisioning, native installation/validation and seven-suite execution are separate gates.'],
    all_native_runtime_results='PENDING',no_fake_artifacts_created=True))

report='''StruvoCivil Batch 2 local artifact admission — 28 October 2026 (Asia/Calcutta)

**PASS: integrity and allowlisted packaging of existing local artifacts. BLOCKED: complete execution admission. Every genuine Ubuntu result remains PENDING.**

Verified without application execution: all 97 Linux wheels (238,281,804 bytes), exact 97-entry hash-lock coverage, internal wheel/platform tags and Linux-marker/extras closure; the corrected source archive (496 entries, 484 source files matching both archive and current workspace); migration 013 and its 19 prior genuine Windows PostgreSQL assertions; all 409 Batch 1 checksum entries; and both native archives with 277 DEBs each (554 member-hash checks). No missing/mismatched wheel or source artifact was found. Source SHA-256 is `23a3a9c91bb85b11d8e3259ebc11c8d2e85bbc64ada694bf497598f54772be1e`; lock SHA-256 is `288aa4e43e05779f20a59d53009dcf449b582c26f1c707d3ea54986778fd8dd1`.

The older `linux-application-bundle` readiness documents are historical: their missing-wheel and migration-collision statements predate Batch 1. Transfer only the corrected `batch-1/bundle/struvocivil-linux-application-source.tar.gz`. No source or previous evidence was changed.

**Exact native-artifact gaps:** `python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb`, `python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb`, `python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb`, `strace_6.8-0ubuntu2_amd64.deb`, and the `libunwind8` candidate recorded in `missing-prerequisites.json`. None exists in either verified package archive. That JSON gives exact index filenames, sizes, expected hashes and dependencies. These are archived-index expectations, NOT hashes of accessible files. A target base image may already supply some packages, but no such image inventory is available; do not assume it does. No replacement file was created, downloaded or installed.

The 357-ELF inventory requires 11 external SONAMEs, mapped to candidate Ubuntu `libc6`, `libgcc-s1`, `libstdc++6`, `libexpat1` and `zlib1g` packages in `native-reconciliation.json`. Matching candidate DEBs are present. Loader/RPATH resolution, symbol-version compatibility and imports remain unverified. Python 3.12.3, Redis 7.4.8 (`6:7.4.8-1rl1~noble1`), PostgreSQL 17.11 (`17.11-1.pgdg24.04+2`), PostGIS 3.6.4 (`3.6.4+dfsg-2.pgdg24.04+1`), OpenSSL 3.0.13, CA and DejaVu packages, and PROJ/GDAL data candidates are listed there with actual versions and member hashes. The OS GDAL library/data candidates have differing upstream versions; wheel GIS stacks also vendor their own libraries/data. Do not force global library/data paths to bypass incompatibilities. Actual Ubuntu APT simulation, native import/data/font checks and TLS behavior are PENDING. Prior Linux infrastructure success did not exercise this application environment.

**Timeline:** recorded minimum 11,101 seconds = 3h05m01s. Startup and sequential suite alarms allocate 14,580 seconds = 4h03m. `execution-timeline.json` gives exact stage offsets and real SQL/Redis deadline milestones. Two real 3600-second cooldowns plus natural expiry cannot be shortened by changing clocks. A suggested six-hour approval window allocates 60 minutes preparation/transfer, 243 minutes alarm budgets, 30 minutes cleanup/export, and 27 minutes contingency. This is a planning allocation, not a measured or guaranteed duration; no VM or spending is authorized.

**Cleanup admission gap:** the runner records owned children, uses SIGTERM/SIGALRM and terminates then kills direct children. However, engine-disposal failures can prevent later cleanup; subprocess.run/strace descendants are not a process-group guarantee; constructor failures may retain directories; parent SIGKILL/power loss cannot execute cleanup. `cleanup-review.json` records exact limits. Require a reviewed supervisor/cgroup or targeted test-harness hardening and an independent watchdog before authorizing execution. Application cleanup never deletes a cloud VM or disk. No code was modified to mask these limits.

**Transfer packet:** `transfer-manifest.json` is a strict allowlist of exact existing source paths, sizes and SHA-256 values, with separate Work, Cloud Shell and Ubuntu destinations. `transfer-payload.tar` contains only that allowlist plus these admission documents and its internal `TRANSFER-SHA256SUMS`. Two native archives are retained to preserve the original package-plan plus corrected-package provenance; their DEBs overlap and must not be blindly installed twice. `artifact-admission.json` describes extraction/runtime layout. Raw Cloud Shell/trial archives, real project data, dev.db, environments, credentials, caches, runtime contexts, keys and live database files are excluded. Public repository verification keys within the existing native bundles are package provenance, not runtime credentials.

**Next authorizations:** (1) separately authorize transfer of the verified packet to a specified accessible Work/Cloud Shell staging path; (2) authorize obtaining the five absent packages and any target-derived dependencies from the already-recorded Ubuntu repository sources; (3) approve the isolated Ubuntu environment, private account/layout, native installation/validation and cleanup containment; (4) only after those checks and a genuinely verified environment manifest, separately authorize the seven-suite run. At least 8GiB free scratch must remain beyond OS, source, native packages, venv, wheels, traces and retained archives. No remote file availability is claimed. No provisioning, network operation, download, transfer, installation, test-suite run or production/deployment change occurred. Public launch and engineering certification remain blocked.
'''
unwind=next(x for x in selected if x['Package']=='libunwind8')
report=report.replace('the `libunwind8` candidate recorded in `missing-prerequisites.json`','`'+PurePosixPath(unwind['Filename']).name+'`')
report=report.replace('That JSON gives exact index filenames','`missing-prerequisites.json` gives exact index filenames')
(OUT/'report.md').write_text(report,encoding='utf-8')
write('artifact-admission.json',dict(local_artifact_integrity='PASS',transfer_packet='PREPARED_NOT_TRANSFERRED',complete_linux_execution_admission='BLOCKED',
    allowed_entries=len(entries),payload_bytes=sum(e['bytes'] for e in entries),excluded=['backend/dev.db','all .env files','production/customer records','credentials','runtime context.json','private keys','live database files','venvs','caches','raw cloud evidence archive'],
    runtime_layout=dict(root=BASE,source=BASE+'/source',wheelhouse=BASE+'/wheelhouse',lock=BASE+'/requirements.linux.lock',environment_candidate=BASE+'/linux-environment.candidate.json',runs_parent=BASE+'/runs',fresh_run=BASE+'/runs/trial-batch2-01'),
    permissions='Dedicated non-root account; root and runs parent owned by it at 0700, all ancestors root/test-owned without group/world write; context/certs private keys 0600. No /tmp or shared writable ancestors.',
    extraction='Verify outer SHA256SUMS before unpacking. Verify internal TRANSFER-SHA256SUMS. Admit only listed regular files beneath a private staging root, reject links/traversal. Verify nested source manifest before extracting source into the private source directory.',
    post_transfer='Work/Cloud Shell staging is not Ubuntu execution acceptance. Stage wheels and lock as adjacent paths expected by runner. Native installation and candidate-manifest promotion are not authorized.',
    state_changes_this_task='Only this admission output directory written; all source/evidence/native packages/wheels left unchanged'))

# All newly created documentation is explicitly selected, not recursively copied.
for name in ['native-reconciliation.json','execution-timeline.json','cleanup-review.json','evidence-verification.json','missing-prerequisites.json','artifact-admission.json','report.md']:
    admit(OUT/name,'admission/'+name,'new synthetic-only admission document')
write('transfer-manifest.json',dict(status='READY_FOR_SEPARATELY_AUTHORIZED_TRANSFER_ONLY',execution='BLOCKED',entries=entries))
payload_entries=[*entries,dict(source_path=str(OUT/'transfer-manifest.json'),payload_path='admission/transfer-manifest.json',bytes=(OUT/'transfer-manifest.json').stat().st_size,sha256=sha(OUT/'transfer-manifest.json'))]
checks=''.join(x['sha256']+'  '+x['payload_path']+'\n' for x in payload_entries)
(OUT/'TRANSFER-SHA256SUMS').write_text(checks,encoding='utf-8')
total=sum(x['bytes'] for x in payload_entries)
assert shutil.disk_usage(OUT).free>total+100*1024**2
with tarfile.open(OUT/'transfer-payload.tar',mode='w') as archive:
    for x in payload_entries:
        info=tarfile.TarInfo(x['payload_path']);info.size=x['bytes'];info.mode=0o600;info.mtime=0
        with Path(x['source_path']).open('rb') as f:archive.addfile(info,f)
    data=checks.encode();info=tarfile.TarInfo('TRANSFER-SHA256SUMS');info.size=len(data);info.mode=0o600;archive.addfile(info,io.BytesIO(data))
with tarfile.open(OUT/'transfer-payload.tar',mode='r|') as archive:
    expected={x['payload_path']:x for x in payload_entries};seen=set()
    for m in archive:
        assert m.isfile() and safe_relative(m.name) and m.name not in seen;seen.add(m.name)
        f=archive.extractfile(m);h=hashlib.sha256()
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
        assert h.hexdigest()==(hashlib.sha256(checks.encode()).hexdigest() if m.name=='TRANSFER-SHA256SUMS' else expected[m.name]['sha256'])
    assert seen==set(expected)|{'TRANSFER-SHA256SUMS'}
write('packet-verification.json',dict(status='PASS_LOCAL_INTEGRITY',entry_count=len(payload_entries)+1,transfer_payload_bytes=(OUT/'transfer-payload.tar').stat().st_size,
    transfer_payload_sha256=sha(OUT/'transfer-payload.tar'),source_entries=len(entries),linux_execution='PENDING',complete_prerequisites='BLOCKED',free_local_bytes=shutil.disk_usage(OUT).free))
files=[p for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='SHA256SUMS']
(OUT/'SHA256SUMS').write_text(''.join(sha(p)+'  '+p.name+'\n' for p in files),encoding='utf-8')
print(json.dumps(dict(local_integrity='PASS',execution='BLOCKED',wheels=97,native_missing=[x['Filename'] for x in selected],transfer_entries=len(payload_entries)+1,transfer_bytes=(OUT/'transfer-payload.tar').stat().st_size,manifest_entries=len(files))))
