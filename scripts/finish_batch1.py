"""Summarize actual Batch 1 evidence; never promotes Linux readiness."""
import ast,hashlib,json,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/release-phase-c/batch-1';BUNDLE=OUT/'bundle'
def read(name):return json.loads((OUT/name).read_text())
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
wheels=read('wheel-results.json');native=read('native-library-audit.json');migration=read('migration-results.json')
assert wheels['status']=='HASHED_CROSS_TARGET_CLOSURE'
assert {p['wheel'] for p in wheels['packages']}=={p['file'] for p in native['wheels']}
assert len(migration['checks'])==19 and all(c['passed'] for c in migration['checks']) and all(c['absent'] for c in migration['cleanup'])
assert read('roles/postgres-role-cleanup.json')['result']=='PASS'
assert read('application/postgres-application-results.json')['failed']==0
for package in wheels['packages']:assert digest(OUT/'wheelhouse'/package['wheel'])==package['sha256']
prior=ROOT/'docs/release-phase-c/application-qualification/evidence-sha256.json'
rows=json.loads(prior.read_text());assert all(digest(ROOT/r['path'])==r['sha256'] for r in rows)
summary=dict(status='PASS_LOCAL_PREPARATION_BLOCKED_LINUX',date='2026-10-28',timezone='Asia/Calcutta',
    migration_assertions_passed=19,migration_unit_tests_passed=5,roles_passed=36,postgres_application_passed=89,
    backend_passed=83,security_passed=338,frontend_executions_passed=195,frontend_distinct_passed=170,preparation_passed=10,
    python_wheels=len(wheels['packages']),wheel_bytes=sum(p['bytes'] for p in wheels['packages']),linux_marker_closure='PASS_STATIC',
    publisher_hashes='PASS_HTTPS_PYPI',native_objects=len(native['native_objects']),native_loader='BLOCKED',linux_runtime='PENDING',
    prior_evidence_entries_preserved=len(rows),disk_free_bytes=shutil.disk_usage(ROOT).free,
    batch2_can_begin=False,public_launch_approved=False,engineering_certification_approved=False)
(OUT/'summary.json').write_text(json.dumps(summary,indent=2))
candidate=dict(status='PENDING_NATIVE_VALIDATION',target={'os':'Ubuntu 24.04','architecture':'amd64','python':'3.12'},
    lock_sha256=digest(OUT/'requirements.linux.lock'),packages=wheels['packages'])
(OUT/'linux-environment.candidate.json').write_text(json.dumps(candidate,indent=2))
text=f'''StruvoCivil Batch 1 — 28 October 2026 (Asia/Calcutta)

**PASS: safely executable local preparation. BLOCKED: native Linux acceptance. Batch 2 must not begin yet.**

| Evidence | Final result |
|---|---|
| Genuine PostgreSQL migrations, constraints and rollback | 19 assertions passed across four newly created disposable databases |
| Migration unit contracts | 5 tests passed |
| Restricted PostgreSQL roles | 36 assertions passed |
| Original PostgreSQL application integration | 89 assertions passed |
| Backend regressions | 83 tests passed, zero skipped; 5 additional passing subtests |
| Security/startup regressions | 338 tests passed |
| Frontend regressions | 195 executions passed; 170 distinct tests |
| Preparation checks | 10 tests passed |
| CPython 3.12 Linux wheel closure | {len(wheels['packages'])} wheels; exact pins, HTTPS PyPI publisher SHA-256 and Linux-marker dependency closure verified statically |
| Native Linux execution / loader checks | BLOCKED / PENDING; no usable Linux environment or native Linux verification tool available |

Migration 013 now creates missing recovery tables and reuses existing ones only after reflected column/type/nullability, PK, FK and check-constraint validation. Inspection respects schema translation used by the genuine role harness. Migration 001 is unchanged. Fresh full upgrade to 013, historical 012 without recovery tables, compatible 012 with an existing monetary/token hold, and incompatible schema refusal all ran against genuine PostgreSQL 17.11. Existing synthetic user/accounting data survived; drift failure retained revision 012. Real database constraints rejected negative accounting and orphan settlements; explicit rollback retained no task. Tests pre-provisioned PostGIS and postgis_raster using only the synthetic cluster bootstrap login. The application/migration logins stayed restricted. Local PostGIS is 3.6.2, so these tests do not qualify the Linux target 3.6.4.

All final test databases and login roles were removed, including the failed translated-schema trial, after owner/session checks. Synthetic file evidence remains isolated. Earlier evidence files and the previous Linux source archive were preserved. A draft migration correction already existed at task start; this run completed and verified it. Targeted security test fixtures were updated to existing fail-closed DB, report-ID and relational-schema contracts. Application security behavior was not weakened.

Dependencies: `requirements.linux.lock`, `wheelhouse/` and `wheel-results.json` contain the downloaded exact closure. No package was installed. Downloads used certificate-verified HTTPS pypi.org/files.pythonhosted.org without private credentials. Filename tags, internal WHEEL tags, Requires-Python, metadata identity, Linux markers/extras and publisher hashes were checked. No Windows wheels were selected. Native ELF64 x86_64 dependencies are listed in `native-library-audit.json` ({len(native['native_objects'])} objects). This static SONAME inventory cannot prove dynamic loader/RPATH resolution, symbol versions, target package provenance or successful imports. The candidate environment manifest deliberately remains PENDING_NATIVE_VALIDATION; the Linux runner will reject it as an execution admission manifest.

All seven suites were inspected and parsed, with fixtures/dependencies/commands recorded in `harness-validation.json`. Native-only cases remain PENDING. The full migration fixture now pre-provisions required raster extension privileges in its own new cluster database. The runner has startup and suite alarms (300s startup; 300/300/300/180/300/900/12000 seconds by suite), SIGTERM cleanup, bounded worker/socket waits and owned-child-only termination. Real initial/restart cooldown and natural expiry require over three hours; no clock or SQL timestamp shortcuts were introduced.

Missing gates: supply a separately approved Ubuntu 24.04 amd64 environment and dedicated restricted account; authenticate exact native PostgreSQL 17.11/PostGIS 3.6.4/Redis 7.4.8 TLS packages and OS dependencies; verify ELF loader/RPATH and symbol-version requirements, fonts and offline PROJ/GDAL data; install the hash-locked wheels into a fresh Python 3.12 venv; run pip check and native imports; complete a reviewed Linux environment manifest; then obtain approval for Batch 2 execution. No VM, firewall, IAM, billing, production/pilot deployment, paid AI or solver change was made. Public launch and engineering certification remain blocked.

Future commands, only in the separately approved environment (source extracted at /srv/struvocivil-qualification/source; wheelhouse/lock transferred beside it):

```bash
/srv/struvocivil-qualification/venv/bin/python -I -m pip install --no-index --find-links /srv/struvocivil-qualification/wheelhouse --require-hashes -r /srv/struvocivil-qualification/requirements.linux.lock
cd /srv/struvocivil-qualification/source
../venv/bin/python -I -B scripts/linux_qualification/runner.py --manifest qualification/source-manifest.json
../venv/bin/python -I -B scripts/linux_qualification/runner.py --manifest qualification/source-manifest.json --dependency-manifest /srv/struvocivil-qualification/linux-environment.json --run --workspace /srv/struvocivil-qualification/runs/trial-batch2-01
```

Do not change the candidate manifest to COMPLETE without actual target validation. Native package installation and environment creation are not performed by these commands or this preparation. The source bundle, dependency artifacts and reports have a final SHA256SUMS manifest. Reserve at least 8 GiB free scratch beyond OS/source/venv/wheels; current Windows free space is {summary['disk_free_bytes']/1024**3:.1f} GiB, which is not a measurement of future Linux capacity. Minimum planned elapsed time is 11101 seconds plus provisioning/diagnosis/cleanup margin. Use a trusted 0700 parent path, unused loopback ports, and an external deadline. Preserve sanitized assertion JSON/hashes; keep context, keys, ACL/config files, stopped synthetic clusters and raw logs private. Cleanup only the exact owned workspace/processes under the approved trial procedure.
'''
(OUT/'report.md').write_text(text);(BUNDLE/'readiness.md').write_text(text);(BUNDLE/'readiness.json').write_text(json.dumps(summary,indent=2))
subprocess.run([sys.executable,'-I','-B',str(ROOT/'scripts/linux_qualification/build_bundle.py'),'--output',str(BUNDLE)],check=True,cwd=ROOT)
subprocess.run([sys.executable,'-I','-B',str(ROOT/'scripts/linux_qualification/runner.py'),'--manifest',str(BUNDLE/'source-manifest.json'),'--output',str(OUT/'plan.json')],check=True,cwd=ROOT)
manifest=[]
for p in sorted(OUT.rglob('*')):
    if p.is_file() and p.name!='SHA256SUMS' and p.name!='finalization.log':manifest.append(digest(p)+'  '+p.relative_to(OUT).as_posix())
(OUT/'SHA256SUMS').write_text('\n'.join(manifest)+'\n')
print(json.dumps(summary,indent=2))
