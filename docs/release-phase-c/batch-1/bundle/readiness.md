StruvoCivil Batch 1 — 28 October 2026 (Asia/Calcutta)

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
| CPython 3.12 Linux wheel closure | 97 wheels; exact pins, HTTPS PyPI publisher SHA-256 and Linux-marker dependency closure verified statically |
| Native Linux execution / loader checks | BLOCKED / PENDING; no usable Linux environment or native Linux verification tool available |

Migration 013 now creates missing recovery tables and reuses existing ones only after reflected column/type/nullability, PK, FK and check-constraint validation. Inspection respects schema translation used by the genuine role harness. Migration 001 is unchanged. Fresh full upgrade to 013, historical 012 without recovery tables, compatible 012 with an existing monetary/token hold, and incompatible schema refusal all ran against genuine PostgreSQL 17.11. Existing synthetic user/accounting data survived; drift failure retained revision 012. Real database constraints rejected negative accounting and orphan settlements; explicit rollback retained no task. Tests pre-provisioned PostGIS and postgis_raster using only the synthetic cluster bootstrap login. The application/migration logins stayed restricted. Local PostGIS is 3.6.2, so these tests do not qualify the Linux target 3.6.4.

All final test databases and login roles were removed, including the failed translated-schema trial, after owner/session checks. Synthetic file evidence remains isolated. Earlier evidence files and the previous Linux source archive were preserved. A draft migration correction already existed at task start; this run completed and verified it. Targeted security test fixtures were updated to existing fail-closed DB, report-ID and relational-schema contracts. Application security behavior was not weakened.

Dependencies: `requirements.linux.lock`, `wheelhouse/` and `wheel-results.json` contain the downloaded exact closure. No package was installed. Downloads used certificate-verified HTTPS pypi.org/files.pythonhosted.org without private credentials. Filename tags, internal WHEEL tags, Requires-Python, metadata identity, Linux markers/extras and publisher hashes were checked. No Windows wheels were selected. Native ELF64 x86_64 dependencies are listed in `native-library-audit.json` (357 objects). This static SONAME inventory cannot prove dynamic loader/RPATH resolution, symbol versions, target package provenance or successful imports. The candidate environment manifest deliberately remains PENDING_NATIVE_VALIDATION; the Linux runner will reject it as an execution admission manifest.

All seven suites were inspected and parsed, with fixtures/dependencies/commands recorded in `harness-validation.json`. Native-only cases remain PENDING. The full migration fixture now pre-provisions required raster extension privileges in its own new cluster database. The runner has startup and suite alarms (300s startup; 300/300/300/180/300/900/12000 seconds by suite), SIGTERM cleanup, bounded worker/socket waits and owned-child-only termination. Real initial/restart cooldown and natural expiry require over three hours; no clock or SQL timestamp shortcuts were introduced.

Missing gates: supply a separately approved Ubuntu 24.04 amd64 environment and dedicated restricted account; authenticate exact native PostgreSQL 17.11/PostGIS 3.6.4/Redis 7.4.8 TLS packages and OS dependencies; verify ELF loader/RPATH and symbol-version requirements, fonts and offline PROJ/GDAL data; install the hash-locked wheels into a fresh Python 3.12 venv; run pip check and native imports; complete a reviewed Linux environment manifest; then obtain approval for Batch 2 execution. No VM, firewall, IAM, billing, production/pilot deployment, paid AI or solver change was made. Public launch and engineering certification remain blocked.

Future commands, only in the separately approved environment (source extracted at /srv/struvocivil-qualification/source; wheelhouse/lock transferred beside it):

```bash
/srv/struvocivil-qualification/venv/bin/python -I -m pip install --no-index --find-links /srv/struvocivil-qualification/wheelhouse --require-hashes -r /srv/struvocivil-qualification/requirements.linux.lock
cd /srv/struvocivil-qualification/source
../venv/bin/python -I -B scripts/linux_qualification/runner.py --manifest qualification/source-manifest.json
../venv/bin/python -I -B scripts/linux_qualification/runner.py --manifest qualification/source-manifest.json --dependency-manifest /srv/struvocivil-qualification/linux-environment.json --run --workspace /srv/struvocivil-qualification/runs/trial-batch2-01
```

Do not change the candidate manifest to COMPLETE without actual target validation. Native package installation and environment creation are not performed by these commands or this preparation. The source bundle, dependency artifacts and reports have a final SHA256SUMS manifest. Reserve at least 8 GiB free scratch beyond OS/source/venv/wheels; current Windows free space is 78.6 GiB, which is not a measurement of future Linux capacity. Minimum planned elapsed time is 11101 seconds plus provisioning/diagnosis/cleanup margin. Use a trusted 0700 parent path, unused loopback ports, and an external deadline. Preserve sanitized assertion JSON/hashes; keep context, keys, ACL/config files, stopped synthetic clusters and raw logs private. Cleanup only the exact owned workspace/processes under the approved trial procedure.
