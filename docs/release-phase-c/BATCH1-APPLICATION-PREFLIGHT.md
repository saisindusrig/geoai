# Batch 1 application preflight — 31 October 2026

**Scope:** local, read-only artifact inspection and isolated preparation tests. This is a new admission check, not a Linux runtime result. The earlier [readiness report](APPLICATION-QUALIFICATION-READINESS.md) and [dependency matrix](APPLICATION-DEPENDENCY-MATRIX.md) remain historical inputs.

## Independent artifact checks

| Check | Result | Evidence and boundary |
|---|---|---|
| Corrected migration 013 | **PASS, byte and static check** | `backend/alembic/versions/013_durable_recovery.py` equals the Batch 1 archive member; SHA-256 `35ebf1837dd912db036f74f15cbb5269503434e872efeb6ee962c9c193d3bd5b`. `upgrade()` uses `create(checkfirst=True)` and validates reflected columns, nullability/types, PK/FK and check constraints before reusing existing tables. No PostgreSQL migration was run here. |
| Current source archive | **PASS, archive integrity** | `batch-1/bundle/struvocivil-linux-application-source.tar.gz` SHA-256 `23a3a9c91bb85b11d8e3259ebc11c8d2e85bbc64ada694bf497598f54772be1e`; 496 unique regular members, no links or unsafe member paths. External and internal source manifests are byte equal; manifest SHA-256 `cce35b53044a691d921d2519dc70056a41bb09eb938545d63eb0a97c011328fd`. All 484 declared member sizes and SHA-256 values match archived bytes. |
| 458 application source members | **PASS, local comparison** | All 458 archived `backend/` and `frontend/` members match the current tree byte for byte. Five archived qualification harness files differ from the live tree: `database.py`, `fixtures.py`, `runner.py`, `suites.py`, `test_preparation.py` under `scripts/linux_qualification/`. The live runner therefore correctly blocks the archived manifest. Future execution must use a single authenticated archived source set; mixing live harness files with the archive is prohibited. |
| 97-wheel lock | **PASS, static bytes and identity** | `batch-1/requirements.linux.lock` SHA-256 `288aa4e43e05779f20a59d53009dcf449b582c26f1c707d3ea54986778fd8dd1`. All 97 wheel files (238,281,804 bytes) match lock names/versions/hashes and recorded sizes; ZIP CRC, embedded distribution Name/Version and wheel Tag metadata pass. No extra/duplicate wheel. Actual CPython 3.12 tag compatibility, installation, `pip check` and imports remain native gates. |
| 357 ELF objects | **PASS, static dynamic-section inventory** | Independently parsed all 357 ELF64 x86-64 objects; DT_NEEDED and DT_SONAME match the Batch 1 native audit. Target loader/provider and symbol resolution are **PENDING**; see [native gaps](BATCH1-NATIVE-DEPENDENCY-GAPS.md). |

The older `linux-application-bundle` source archive has migration 013 SHA-256 `b35a9763d2d48fcceb08fc738be8f059cd01222d3fe53bf74083c847ff5a5c66` and `checkfirst=False`; it is not interchangeable with the corrected Batch 1 archive. The older archive and all historical evidence were left untouched.

## Seven suite entrypoints and evidence contracts

The archived runner's plan-only entrypoint authenticated 484 source files, returned exit 0, reported `services_started=false`, all seven suites `PENDING`, and `minimum_runtime_seconds=11101`. Static inspection found seven `SUITES` IDs, seven matching dispatch branches and per-suite alarms; no suite was executed. The archived preparation tests ran from an automatically removed temporary extraction: **10/10 pass, 0 fail, 0 skip**. Its plan and tests do not establish native acceptance.

| Suite | Entrypoint / isolation dependency | Future acceptance evidence |
|---|---|---|
| `native-files` | `suites.execute` → `native_files`; restricted UID, trusted 0700 ancestors, `PrivateLocal`, owned `strace -yy`/fault children. | Filesystem mode/UID, denied link and path attacks, readback hash, file/directory fsync and raw `strace-*.log`, child exits. |
| `migration-chain` | `database.migration_chain`; fresh owned PG17.11 cluster with PostGIS 3.6.4 and `postgis_raster`; full 001→013 upgrade and negative drift. | `migration-chain.log`, actual Alembic head 013, reflected constraints, rollback/cleanup. Metadata-plus-013 application setup is not a substitute. |
| `postgres-domain` | `suites.postgres_domain`; real TLS/SCRAM PG, PostGIS and pyproj; synthetic CRS/rates and reservation races. | Versions, spatial tolerance/readback, SQL transaction and owner/limit results, TLS denials. |
| `postgres-roles` | `database.role_checks`; distinct migration, application and operator synthetic SQL logins. | Grants and SQLSTATE denials, no unintended rows or privilege escalation. |
| `application-http` | `suites.application_http`; original FastAPI routes in TestClient, synthetic JWT/operator callback, native private files/PG. | `application-http-checks.json`, GLB/PDF bytes/hashes, revision binding, cross-owner and fault denials. It does not prove deployed ingress or protected identity. |
| `process-recovery` | `suites.process_recovery`; six owned SIGKILL cases and distinct fresh verifier interpreter, real 301-second lease. | `process-recovery-checks.json`, killed/verifier PIDs, durable markers, SQL/file states, incomplete publication denial. |
| `redis-runtime` | `suites.redis_runtime`; owned Redis 7.4.8 TLS/ACL/AOF, SQL admission, dedicated client/EVAL/WAITAOF, real cooldowns. | `redis-runtime-checks.json`, `progress.json`, review hashes, old/new run IDs, retained AOF counters, TLS/ACL denial and expiry outcomes. Single-node `[1,0]` is not replica or power-loss evidence. |

Runner acceptance requires all seven actual PASS rows plus owned-child cleanup in final `results.json`/`cleanup.json`; raw logs and synthetic secrets remain private. The runner handles SIGTERM and owned child cleanup, but a parent SIGKILL or evidence-export failure needs the separate operator recovery and identity-guarded cleanup procedure. All suite results remain **PENDING_LINUX**.

## Safe local tests executed

- Archived preparation suite in disposable extracted tree: **10 passed, 0 failed, 0 skipped**. Archived plan-only runner: **exit 0**, 484 source rows authenticated, seven PENDING.
- Current local database-auth contract test: **10 passed, 0 failed, 0 skipped**. A combined 11-test invocation had **10 passes and one import error** because this Windows Python 3.13 environment lacks `alembic.operations`; the migration unit module was not executed. No dependency was installed. Historical 19 Windows PG17.11 migration assertions and five migration unit passes were reviewed as prior evidence, not counted as new runs.
- No Linux suite, PostgreSQL/Redis process, application, native package or frontend build was started.

## Admission decision

**PASS_LOCAL_STATIC** for the selected Batch 1 archive, corrected migration, wheel-byte lock, ELF inventory and archived plan/preparation checks. **PENDING_NATIVE** for service/package graph, loader and GIS/font data, full migration and seven suites. **BLOCKED for execution admission** until the [native gaps](BATCH1-NATIVE-DEPENDENCY-GAPS.md), [schedule controls](APPLICATION-EXECUTION-SCHEDULE.md) and separate frontend pack are resolved. The R4 v3 historical preservation register was rehashed after writing these reports: **39/39 pinned files match size and SHA-256, 0 missing or changed**. No historical artifact was edited.
