Application qualification — 28 October 2026 (Asia/Calcutta)

**Overall: BLOCKED for Linux runtime qualification. Executed local application checks PASS.**

| Check | Result | Actual evidence |
|---|---|---|
| Exported second Linux trial | PASS, prior infrastructure evidence | Rehashed all 347 manifest entries; zero mismatches. Archive SHA-256: `4b703912fcc7429ffd29ec5ae373034bcc322143a9fb5a7595ba145f094421fb`. No archive code executed. |
| Genuine PostgreSQL application integration | PASS: 89 assertions | `postgres-application-results.json`: PostgreSQL 17.11 on Windows; original ASGI routes, real SQL sessions/commits/locks, synthetic JWT identities and Windows byte fixture. |
| Recovery SQL role separation | PASS: 36 assertions | `postgres-role-results.json`: exact migration 013, three new restricted SQL logins; runtime/operator DDL, financial updates, admission writes, role assumption, audit deletion/read and effective GRANT restrictions. Redis admission is MOCKED. |
| Backend regression | PASS: 83 tests, zero skipped/failed; five additional passing subtests | `offline-3ajxwj7n/results.xml`; `../../application-qualification-backend-http-final.log`. SQLite, mocked Redis/syscalls/identity claims and synthetic files; includes actual ASGI revision HTTP regression. |
| Frontend regression | PASS: 108 + 87 test executions | `../../application-qualification-frontend.log` and `../../application-qualification-frontend-boundary.log`. 170 distinct tests; 25 overlap between suites. Existing offline Vitest transform/guard; no Next production build qualification. |
| SQL resource cleanup | PASS | Both successful runs confirm their newly generated databases and login roles absent. Failed setup/version-check runs also confirmed cleanup. Synthetic fixture files are retained as evidence. |

The 89 PostgreSQL assertions cover reservation retry idempotency; duplicate settlement; reported, unknown and over-bound usage; conservative holds; interrupted accounting; real concurrent budget/user limits; failed-commit rollback; authenticated cross-user denial; stale revision conflicts; concurrent saves/publication; exact GLB/PDF reuse; owner/scenario/revision/document/byte hash binding; changed-document rejection; pending-file invisibility; quotas; write/commit interruption; reconciliation; missing/corrupt bytes; and rollback before publication. Recovery readback used new clients/sessions **in the same interpreter**, not a process restart. HTTP used TestClient/ASGI, not deployed ingress.

Inspection: FastAPI/SQLAlchemy routes use database project ownership checks. `SQLRecoveryStore` requires PostgreSQL durable settings and a namespace advisory transaction lock. Recovery admission, audit, tasks and settlements have separate tables; operator sessions are explicitly injected. `SQLBackedLimiter` requests a dedicated TLS Redis connection; `SharedLimiter` performs atomic Lua increment/TTL with admission checks before and after; `RedisRecoveryGate` checks persisted admission, Redis identity/AOF and same-connection WAITAOF. Private publication commits PENDING before writing, verifies immutable byte receipts, then commits PUBLISHED. Generated exports additionally bind the exact saved revision/document digest. `PrivateLocal` requires Linux directory-descriptor operations and permissions. Protected startup still deliberately refuses unqualified dependencies.

**Remaining checks: BLOCKED, never counted as PASS.**

1. Combined application `SQLRecoveryStore.admit` → `RedisRecoveryGate` → `SharedLimiter` against genuine Redis 7.2+ with real EVAL/WAITAOF, TLS validation, outage/restart/run-ID/epoch changes, missing acknowledgements and retained counter/accounting state. No admitted local Redis endpoint was available; localhost 6379/6380 timed out. The exported trial's direct Redis SET/WAITAOF and restart checks do not exercise these application paths.
2. These application routes, migration chain, recovery role grants and SQL/Redis composition on Ubuntu 24.04 / PostgreSQL 17.11 / PostGIS 3.6.4. Local PostGIS is **3.6.2**. This run creates application metadata plus runs migration 013; it does not qualify the complete Alembic upgrade chain or domain/GIS calculations on Linux.
3. Native `PrivateLocal` application publication with 0700/0600 enforcement, owner/ancestor checks, dir_fd/O_NOFOLLOW, symlink/hardlink/nonregular-file rejection, fsync/partial-write/disk-full failures and crash recovery under a restricted Linux application identity. Local syscall tests are mocked; real file bytes use a Windows fixture. Base Linux filesystem checks in the exported trial remain prior component evidence.
4. Actual application process termination/restart during accounting and file publication, then independent-process recovery; extended load and power-loss/replication behavior. Injected exceptions and same-process fresh sessions do not establish those properties.
5. Protected-runtime identity, TLS/ingress, reviewed operator authorization and production-role/factory composition. Tests use synthetic local JWT users and injected test stores; no Firebase or IAM operation was performed. Secure startup admission remains blocked in code.

Initial failures are recorded in `issues.json`: sandbox-denied sockets; a test fixture SQLite thread mismatch; duplicate recovery-table setup in the new harness; an over-specific local PostGIS 3.6.4 assertion; and two stale frontend test mocks. The test harness now uses distinct fixtures and the existing migration once, records actual PostGIS version and labels recovery accurately. Frontend recovery tests now supply the selected scenario and router mock. Final application assertions have no unresolved failures. Runtime/application source was not changed.

Reproduce from `D:\layout project` using the existing runtimes (local socket access is required):

```powershell
& backend/.venv/Scripts/python.exe -I -B scripts/run_application_qualification.py --http
& backend/.venv/Scripts/python.exe -I -S -B scripts/run_application_sql_roles.py
& backend/.venv/Scripts/python.exe -I -B scripts/run_application_postgres_qualification.py
```

Frontend commands ran from `frontend`, using `.local-tooling/node-24.22.1-validation/runtime/node-v24.22.1-win-x64/node.exe`, `--require ./saved-results-test-guard.cjs`, `./node_modules/vitest/vitest.mjs run --config`, respectively, `./vitest.saved-results.config.mjs` and `./vitest.application-qualification.config.mjs`, with `--configLoader native`.

No access to backend/dev.db, real projects or production credentials; no existing application database was queried. Only the explicitly verified synthetic cluster administrator configuration was read. No cloud resources, paid AI/solver services, Firebase, IAM, billing, firewall, pilot launchers or website design were changed. Public launch and engineering certification remain unapproved.
