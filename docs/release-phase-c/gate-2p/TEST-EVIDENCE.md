# Gate 2P test evidence

24 October 2026. All identities, SDK outputs, files and application records in tests are synthetic. No real Firebase, Cloud SQL, GCS, Redis or cloud credentials were used.

## Reproducible focused run

Use the existing Python 3.13 backend virtual environment from the repository root:

`backend\.venv\Scripts\python.exe -B scripts\run_gate2p_checks.py`

The harness itself is explicit opt-in test tooling, not an application launcher. It does not change the parent shell/system environment or normal Node/backend launchers. It clears relevant provider variables in its own process, blocks normal root/backend dotenv reads, uses memory SQL and a new retained `docs/release-phase-c/gate-2p/offline-*` fixture directory, and disables bytecode/pytest cache output outside fixtures. Process audit guards deny original data reads, filesystem writes outside fixtures and service network/DNS calls. Windows asyncio's stdlib socketpair alone gets a thread-local loopback IPC exception. That exception is test-only and was not copied into production code. A 60-second faulthandler deadline bounds a stalled run.

Final result: **217 passed, one dependency deprecation warning**; see [final output](focused-checks-repository-paths-final.log). A complete earlier run passed 216 before the additional synthetic junction regression. The warning is installed FastAPI/Starlette TestClient deprecating its httpx backend; no package was installed or upgraded to silence it.

Test scope:

- `backend/startup_tests/test_startup_security.py`: protected environment matrix; explicit configuration; original database/path/traversal/junction rejection; environment conflicts/managed-default refusal; safe errors; dotenv/file-source suppression; no engine before admission; PostgreSQL outage without fallback; missing PostGIS/schema/migration/link structure; no schema/seed writes; legacy/mock denial; blocked ADC and certificate/project mismatch; storage/local history I/O refusal; shared limiter failure and no memory downgrade; staging CORS; real entry import rejection before SQLAlchemy/Firebase/S3 imports.
- `backend/tests/test_firebase_auth.py`: official-SDK surface mocked, signed-token verification NOT proven; UID link/audit/approver rules, revoked/disabled/expired/forged/outage cases, no email merge, no link-table auto-provision, cross-user projects/files/results/history and existing ownership gates.
- `backend/tests/test_firebase_keyless_gate.py`: existing ADC block and no ambient credential discovery/fallback.
- `backend/tests/test_release_phase_b.py`, `test_security_release.py`: relevant auth/registration/ownership, limiters, bounded input/parser/output and assistant authority regressions; no solver or paid provider. Original-protection assertions remain active.
- `backend/tests/test_nebius_env_precedence.py`: synthetic development precedence and explicit protected process selector; no live provider calls or normal credential-file access.

The tests explicitly distinguish a syntactically valid proposal from runtime permission: `configuration_errors(...) == []` for a complete synthetic proposal, but `enforce_startup(...)` still refuses the unqualified dependencies. A lower-level engine outage test stubs admission only inside that test and mocks create_engine; it proves no SQLite fallback, not real PostgreSQL availability. Read-only init success similarly uses a synthetic status descriptor and asserts no session/create_all; it is not successful full startup.

Identity schema inspection uses actual isolated SQLite tables to detect missing columns/unique constraints, then tests a matching schema with zero rows. This does not qualify PostgreSQL grants, trigger behavior, account provisioning atomicity or cloud recovery. No production migration was run.

## Initial attempts retained

Earlier logs are retained alongside final evidence. The strict harness initially blocked pytest's own temporary capture/log outputs and Windows null-device handling. Those fixture outputs were isolated correctly. Another run blocked Windows asyncio's internal wakeup sockets; a sandboxed follow-up stalled and was interrupted through its own execution session without stopping normal services. The permitted run with the IPC-only harness exception completed. No external service exception was added.

Initial test failures also identified synthetic fixture roots that violated the new repository isolation rule, an entry-import subprocess missing its backend working directory, and old assertions expecting legacy production login/fallback ordering. Fixtures/expectations were updated to the new intended security contract; development-login tests still pass. During final source review, the expected fresh-path comparison was corrected so a junction into original storage cannot make both resolved paths equal. The final regression uses mocked path resolution and creates no Windows junction.

No failed result was represented as a pass or genuine authentication evidence.

## Preservation and compatibility

[verification.json](verification.json), [preservation-before.json](preservation-before.json) and [preservation-after.json](preservation-after.json) cover 31 selected files. All three original database file hashes and both fresh database hashes match; all three launchers, selected frontend/proxy and engineering calculation sources match. Fifteen existing application source hashes changed as intended; the manifest is bounded and not a Git diff. New policy and CORS changes are explicitly listed in RESULTS.

Fresh SQL was inspected through read-only immutable SQLite URIs only: 62 application tables and one task/history table, zero rows. Private files zero; workspace-history sidecar absent. No original database was opened for SQL. Original CAD/solver evidence was not copied or used as test input. Test writes remained in newly isolated fixture outputs.

22 new/changed Python sources were parsed/compiled without application import/pyc creation. Frontend/TypeScript/build/browser suites were unnecessary for backend-only code; no design, SDK/version or launcher change. Existing UI reachability and proxy were checked with bounded read-only HTTP:

- `/` → 200, StruvoCivil branding.
- `/local-api/api/auth/config` → 200, `FRESH_PREVIEW_AUTH_INACTIVE`, Firebase disabled, no legacy login/registration.
- `/local-api/api/projects` → 200, empty array.
- `/local-api/api/projects/804` → 403, gateway denies protected access before original data.

Initial requests to `/api/...` omitted the existing `/local-api` rewrite and failed; corrected requests passed without changing or restarting anything. See [initial request record](preview-status.json) and [correct proxy record](preview-proxy-status.json). No download/accounting routes were requested. This is a focused HTTP regression check, not a new visual/GPU/browser qualification.

