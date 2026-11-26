# Gate 2R — secure infrastructure readiness

24 October 2026. **Code preparation delivered; acceptance is BLOCKED by an unresolved original-database preservation exception. Public launch remains BLOCKED.** No cloud service or live identity was qualified.

## Preservation exception — requires review

`backend/dev.db` changed from SHA-256 `95f74aaf97a357d7a8df10609ee6e7b02d79c180b7d18caf93dec73a21e110e5` to `1ba0d312a07dcb9c83fee680b41309ca04ce80fcedd7a175b8beb955dee7a6b0` during this phase. A repeated read-only hash confirmed the new value. File size 53,878,784 bytes; recorded modification time **24 October 2026 13:10:54.212050 UTC (18:40:54.212050 IST)**, overlapping the first focused run. Writer, changed rows and cause are **NOT established**. An existing service/auto-reloader is a possibility, not a finding. Do not attribute this to a process or assert that accounting/engineering rows in that database are unchanged without evidence.

No intentional original SQL query/migration/write was issued. The harness blocked Python file access but its original audit hook did not cover `sqlite3.connect` explicitly; therefore those guards are not sufficient to exonerate test paths. An explicit SQLite-connect audit guard and pre-open rejection test have now been added. That final change was syntax-checked only: automatic approval review refused another run because original-data side effects remain unresolved. No workaround execution was attempted. The database was not restored, overwritten, deleted or opened for SQL to hide/explain the hash difference.

Of 37 selected fingerprints, **31 match**, five changed as intended in source/harness and one unexpected database change is retained. Other selected original databases (`planning.db`, `assistant-history.db`), both fresh stores, launchers, selected engineering sources, identity/auth code and frontend/proxy files match. Fresh private files remain zero; sidecar absent. Identical fresh hashes reuse Gate 2P's 62 application +1 assistant table zero-row evidence. This does **not** prove all rows in original dev.db or all historical artifacts are preserved. See [verification.json](verification.json), [before](preservation-before.json), [after](preservation-after.json).

## Prepared changes

- Read-only PostgreSQL schema contract: exact new database identity, PostGIS, migration head, table/column/type/NOT NULL matching, integrated with protected readiness. No automatic repair, schema creation, seeding or SQLite fallback.
- Owner-scoped private GCS boundary using the installed official SDK interface: explicit bucket/namespace, existing project ownership before I/O, uniform access/public prevention/Mumbai policy checks, create-only generation preconditions, bounded bytes, exact generation/hash reads and no listing/public URLs. Runtime construction remains blocked; old unscoped protected publication/download paths cannot fall back to local files.
- Shared Redis boundary: atomic epoch-check/counter/TTL Lua operation, namespace/key protection, required durable recovery callback, sanitized refusal on outage/malformed state and no protected memory fallback. Runtime recovery admission remains blocked; no marker bootstrap/reset.
- Fresh-only migration/provisioning procedure, immutable migration-source manifest and nonexecuted identity-link review SQL. No new migration head/stamp or original migration edits.

These are prepared boundaries, **not end-to-end cloud editing**. The GCS class is not wired into every drawing/CAD/result writer; existing helpers lack authenticated publication context. The durable recovery callback, managed storage credential bridge, account provisioning and durable assistant ledgers are not implemented/qualified. Full protected startup still fails through Gate 2P/2Q's independent guards.

## Exact modified files

New application files:

- `backend/app/db/readiness.py`
- `backend/app/services/private_gcs.py`
- `backend/app/services/shared_limiter.py`

Modified application files:

- `backend/app/core/infrastructure.py` — use read-only protected schema contract.
- `backend/app/api/routes/files.py` — retain owner denial then refuse unqualified protected local downloads.
- `backend/app/services/storage.py` — reject protected publication through context-free legacy helper before filesystem/SDK access.
- `backend/app/services/rate_limit.py` — prepared protected shared-boundary selection, unknown-scope denial and unavailable readiness.

Tests/tooling: new `backend/startup_tests/test_infrastructure_readiness.py`; modified `scripts/run_gate2p_checks.py` adds `--gate2r` and explicit SQLite-connect isolation. No normal launcher/environment/SDK/dependency changes. No algorithms, original geometry, UID-link semantics or migration source changed. Unexpected dev.db change is reported separately above, not omitted from the file comparison.

## Verification

Last completed guarded offline run: **337 passed**, one existing TestClient dependency warning; [focused-checks-complete.log](focused-checks-complete.log). Final SQLite audit hook/new test were **NOT RUN** after auto-review rejection, so 337 is not a pass count for the final tree. Nine changed/new Python files passed parse/compile without imports/pyc output. Eleven migration files form one chain at head 011, fingerprinted offline without execution.

Earlier attempts are retained. One fixture used oversized parameter text causing Windows pytest environment-variable length errors and a large log; another exposed a test owner-fixture issue. Fixtures were corrected, and 337 completed. No cleanup was performed. See [TEST-EVIDENCE.md](TEST-EVIDENCE.md).

Normal/preview launchers, frontend and gateway/controller fingerprints match. No restart/cutover was issued; no additional browser/server checks were run after the preservation exception. Last preview HTTP evidence remains Gate 2Q's disabled auth/empty projects record; current reachability is **not freshly re-proven here**.

## Deliverables and next decision

[Database readiness](POSTGRES-POSTGIS-READINESS.md), [private storage](PRIVATE-STORAGE-READINESS.md), [limiter readiness](RATE-LIMITER-READINESS.md), [test evidence](TEST-EVIDENCE.md), [cloud approvals/cost/IAM/stop plan](CLOUD-APPROVAL-BLOCKERS.md).

**First resolve the preservation exception before further execution or cloud approval.** A separately approved bounded investigation should identify the writer/possible auto-reload path and compare existing evidence without modifying/restoring the database. Further suite execution requires approval after isolation is demonstrated. No cloud action is presently recommended for execution. The smallest later cloud decision is an owner-led read-only review (₹0 expected usage cost), followed separately by any billing/resource approvals.

No cloud billing/Blaze, resource/IAM/deployment, credentials, Firebase users/sign-in, dependency install, Git, deletion, paid inference or solver command occurred. **STOP after Gate 2R.**
