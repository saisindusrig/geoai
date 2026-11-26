# Gate 2R test evidence and preservation exception

24 October 2026. This report deliberately separates passed mocked checks, unexecuted final changes and unresolved original-data preservation.

## Last completed run

Existing command: `backend\.venv\Scripts\python.exe -B scripts\run_gate2p_checks.py --gate2r`.

[focused-checks-complete.log](focused-checks-complete.log): **337 passed, one warning, 10.82 seconds**. Includes 292 previous Gate 2P/2Q/auth/ownership/security regressions and 45 new infrastructure cases. The warning is the existing installed FastAPI/Starlette TestClient httpx deprecation; no package changes.

New coverage: actual in-memory project ownership before mocked object access; cross-user reads/writes denied; namespace/traversal/encoding rejection; unsafe bucket/missing service/wrong region denial; create-only generation precondition; byte/MIME limits; exact generation/SHA-256 integrity; uncertain publication without retry/delete; protected legacy file refusal; real installed GCS SDK metadata interface with explicit synthetic AnonymousCredentials and **no HTTP requests**; Redis mocked epoch/counter/TTL replies/outage/malformed results; epoch change during operation; unknown protected scope; SQLite rejection and mocked PostgreSQL identity/PostGIS/schema/head/type/nullable checks.

Actual Lua execution against Redis was NOT performed. Mocked EVAL results/script inspection prove neither atomicity on a real service nor recovery durability. Actual PostgreSQL migrations/grants/triggers were NOT performed. Real GCS IAM/public policy/managed credentials/authoritative saved-object resolution were NOT performed. In-memory ownership tests prove existing owner checks in fixtures, not live Firebase identity.

## Final tree differs from last passing run

After discovering the original database fingerprint changed, the harness gained explicit `sqlite3.connect` audit rejection for every non-memory database outside the new fixture root. A new test attempts the original filename only to assert pre-open audit rejection. **Neither addition was executed.** Automatic approval review rejected the next test command because the possible original-database side effect had not been explained and isolation had not been fully established. No indirect execution or bypass followed. Nine changed/new Python files were syntax-parsed/compiled without importing settings/app/SDK or creating pyc files.

The final prospective test count would include that extra case, but **no final pass count is claimed**. The rejected output file is not evidence of a test run. Existing 337 results remain useful but cannot close preservation or final-tree verification.

## Isolation and its limitation

The reused harness uses explicit memory SQL and new Gate 2R fixture output roots, suppresses normal dotenv reads and denies Python file access to original stores, service sockets/DNS and writes outside fixtures. Windows stdlib asyncio socketpair has a thread-local loopback-only IPC exception. It is test tooling, not a production proxy or runtime security exception.

The initial harness did not explicitly audit `sqlite3.connect`; native SQLite file access is not proven to pass through Python's `open` audit event. Source review and mock isolation are insufficient to attribute/exclude a write. Existing running services/auto-reload were not stopped or investigated, and may also write. The writer remains unknown. No original database SQL inspection, restore, cleanup or process termination was authorized/executed to resolve it.

The first run produced a 67,118,618-byte log after a 16-MiB bytes parameter became a pytest test ID exceeding Windows environment limits. It also exposed expected ownership-order differences for a protected unavailable file route. Test IDs were bounded, ownership denial kept before unavailable-service rejection, and a synthetic owner fixture corrected. Subsequent 337-test completion is retained. All logs/fixtures remain; no broad cleanup or destructive action.

## Fingerprints

37 selected files compared from [before](preservation-before.json) to [after](preservation-after.json): **31 unchanged**, five intended selected source/harness changes and **one unexpected original database change**. New modules are separately listed in RESULTS. This is bounded evidence, not a Git diff/full engineering-file audit.

Original `backend/dev.db`:

- Before: `95f74aaf97a357d7a8df10609ee6e7b02d79c180b7d18caf93dec73a21e110e5`.
- After/repeated: `1ba0d312a07dcb9c83fee680b41309ca04ce80fcedd7a175b8beb955dee7a6b0`.
- Size 53,878,784 bytes; modification time 2026-10-24 13:10:54.212050 UTC; no dev.db sidecars observed at bounded inspection time.
- Before-manifest time 13:09:07 UTC; first-test log creation 13:10:43 UTC. Temporal overlap is not attribution.

Original `planning.db` / separate `assistant-history.db`, both fresh databases, selected engineering code, normal/preview launchers and selected identity/frontend/proxy source are unchanged. No assertion is made about rows inside changed dev.db, including any engineering or audit/accounting tables. No original DB SQL inspection was issued during the preservation review; whether a test or a running process accessed it remains unresolved. Fresh matching hashes reuse Gate 2P's zero-row evidence (62+1 tables); private files zero and workspace sidecar absent. No original CAD/model evidence was used as a synthetic fixture.

No fresh HTTP/browser check after the exception. Gateway/controller/frontend hashes remain unchanged; no process restart or cutover issued. Gate 2Q's preview checks are historical evidence only.

## Decision

Offline preparation produced useful checks, but **Gate 2R acceptance is blocked**. Resolve the original-database side effect and obtain approval for a verified isolated rerun before declaring final tests/preservation complete. No cloud/IAM/recovery/authentication qualification follows from mocks.
