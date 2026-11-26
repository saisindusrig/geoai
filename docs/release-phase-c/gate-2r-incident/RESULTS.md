# Gate 2R-I — database change investigation

24 October 2026. **Investigation complete; Gate 2R preservation acceptance remains BLOCKED.** No original database was opened through SQLite/SQLAlchemy, restored, modified, migrated, checkpointed or repaired. No service was stopped/restarted; no full suite was rerun. Public launch remains BLOCKED.

## Finding and confidence

**The normal local-review backend's development startup is the strongly supported source of the change, rather than a demonstrated test write.** OS process ancestry, startup logs and the file timestamp agree. This is not a process-level file-write trace: exact changed pages/rows, exclusive writer identity and the initiating user's intention remain unverified. The earlier hypothesis of an automatic reloader is **not supported** by the inspected runtime; the launcher has no reload option and the backend script creates an ordinary Uvicorn server without reload.

Observed process chain:

`explorer.exe 15172 → cmd.exe 10468 → powershell.exe 10512 → backend venv python.exe 6200 → Python313 python.exe 17120`

The cmd/PowerShell command lines match the normal `run-website.bat` / `start-copilot-review.ps1` launcher, not `run_gate2p_checks.py`. The Python command lines match `scripts/serve_copilot_review_local.py`. The two Python PIDs are a virtual-environment launcher/child relationship, not two independently proven database writers. Process command lines were inspected only to retain sanitized script classifications/flags; raw values were not persisted. [process-snapshot.json](process-snapshot.json), [launcher-ancestry.json](launcher-ancestry.json).

## Timeline — UTC and IST

| Evidence | UTC, 24 October 2026 | IST |
|---|---|---|
| Gate 2R preservation-before written | 13:09:07 | 18:39:07 |
| Normal cmd launcher PID 10468 created | 13:10:34.675477 | 18:40:34.675477 |
| Normal PowerShell launcher PID 10512 created | 13:10:35.943923 | 18:40:35.943923 |
| Venv Python PID 6200 created | 13:10:39.275498 | 18:40:39.275498 |
| Actual backend Python PID 17120 created | 13:10:39.308017 | 18:40:39.308017 |
| First Gate 2R focused-run log/fixture created | 13:10:43 | 18:40:43 |
| dev.db recorded modification | **13:10:54.212050** | **18:40:54.212050** |
| Backend log: Database initialized (postgis=False) | **13:10:54.293** (converted from local log) | **18:40:54.293** |
| Backend startup complete / launcher health request | about 13:10:58 | about 18:40:58 |
| Normal frontend Node process starts | 13:11:02.287364 | 18:41:02.287364 |

The initialization completion log follows the file mtime by about **81 ms**. Log precision, clock formatting and buffering preclude claiming exact syscall attribution. Temporal overlap alone did not identify the writer; the independent normal-launch ancestry plus fallback/init path is the additional evidence. [startup-log-excerpt.txt](startup-log-excerpt.txt) preserves relevant startup lines from `docs/copilot-milestone-2/review-start.err.log`; no account/credential/request body was copied.

## Hashes and further changes

- Gate 2R original/before SHA-256: `95f74aaf97a357d7a8df10609ee6e7b02d79c180b7d18caf93dec73a21e110e5`.
- Gate 2R changed SHA-256: `1ba0d312a07dcb9c83fee680b41309ca04ce80fcedd7a175b8beb955dee7a6b0`.
- Investigation before and after: **the same changed hash**, size **53,878,784 bytes**, same mtime **2026-10-24T13:10:54.212050+00:00**. No further change was observed during bounded read-only inspection/self-test.
- **37 selected file fingerprints/size/mtime records unchanged during this incident investigation**, including both fresh stores, original separate accounting database, selected engineering source, normal/fresh launchers and prior Gate 2R implementation. No file permissions or original paths were altered. [inspection-before.json](inspection-before.json), [inspection-after.json](inspection-after.json).

The original snapshot and changed database do **not** match; stability now does not reverse that exception. No copy of dev.db or owner backup was opened/restored for SQL/content comparison. A changed hash proves bytes changed, not which records changed, whether only initialization metadata changed, or whether any original engineering/audit/accounting rows changed. Those contents remain **UNVERIFIED**, not declared corrupted or preserved. No WAL/journal sidecar was observed in the prior bounded check; absence then cannot prove historical transaction behavior. No WAL checkpoint/VACUUM/integrity scan was executed.

## Confirmed startup path capable of writing the original database

Source review only:

1. `run-website.bat` starts/reuses `start-copilot-review.ps1`; the PowerShell launcher starts `backend/scripts/serve_copilot_review_local.py` if local health is unavailable. It waits for backend readiness before starting the frontend, consistent with the observed timeline.
2. That script imports `serve_beam_frame_local.py` → `serve_phase1_local.py`, then starts `app.main:app`. These are normal process-local development overrides, not the synthetic test harness. They do not replace DATABASE_URL with an isolated memory database.
3. `backend/app/db/session.py` logs PostgreSQL unavailable then falls back to `SQLITE_URL`, explicitly `backend/dev.db`, in development. The existing startup log contains that exact fallback message. Protected environments cannot use it, but this was the normal development runtime.
4. `app.main.lifespan` calls `init_db()`. The development branch patches old SQLite columns, calls create_all for eligible tables, may add missing rates/templates and, depending on the actual auth flag, may seed/promote the dev account/demo before commit. The source is write-capable even if no seed branch ultimately ran. The log reports database initialized immediately after the observed change.

The investigation did not read normal dotenv/credentials or inspect the live process environment to decide which optional seed branches ran. No branch-level row change is asserted. No evidence establishes a background task as the cause. No automatic reloader was found. The normal launch occurred outside the test harness's Python audit-hook coverage; audit hooks in a test process cannot constrain an independently started website.

## Test-harness review and potential escapes

`run_gate2p_checks.py` selects explicit process-local memory SQL, fresh fixture file/history paths, suppresses normal dotenv readers and imports conftest/app only after the audit hook. The existing db fixture uses a separate memory engine. Direct test file databases are under pytest tmp_path. `_resolve_engine` failure tests replace create_engine with mocks. The single child startup test explicitly selects staging with an invalid SQLite proposal and has a child-local import audit check; source indicates it should reject before application SQL imports, but its parent audit hook is not inherited.

The following gaps/limits are confirmed by source review or direct guard-policy tests:

- **Before the final Gate 2R edit**, the harness guarded Python `open` but not `sqlite3.connect`. Native SQLite file I/O is not proven to traverse the Python open event. The later explicit connect hook is an improvement, not retrospective proof all earlier test paths were safe.
- **SQLAlchemy** uses installed `sqlite3.dbapi2` (`sqlalchemy/dialects/sqlite/pysqlite.py:import_dbapi`). Ordinary SQLite engine connections therefore reach the CPython sqlite3 audit event when the hook is installed in the same interpreter. This was inspected, not a new SQLAlchemy/app integration run. Other native drivers/direct ctypes are not comprehensively sandboxed.
- **Child processes/workers**: the broad harness does not reject subprocess.Popen/os.system/exec and audit hooks do not follow a new Python interpreter. A pure call to the extracted existing guard confirms subprocess.Popen falls through. No child was actually launched to demonstrate this escape. Pytest-xdist/multiprocessing would require equivalent early child admission or must be disabled.
- **Environment/dotenv**: suppression is process-local, not system-wide. A separate service/child can still select normal development defaults. Test monkeypatches could also change mutable Settings; guard enforcement at connection time is essential.
- **Paths/URIs/links**: the existing connect check resolves raw Path but does not robustly parse SQLite `file:` URIs or reject hardlinks. URI names may be interpreted differently by SQLite; lexical containment is insufficient. Symlink/junction traversal and existing shared hardlinks require resolution/identity checks. The stronger guard rejects URIs and ambiguous encoding outright; no real link to an original file was created.
- **Already-open handles and native extensions**: application-level hooks do not revoke existing DB connections or OS handles and are not a hostile-code sandbox. External services remain outside their scope. Race-free prevention requires separately reviewed OS/process isolation if stronger assurance is needed.

No direct test write to dev.db was identified. The normal startup evidence explains the timing much better, but the older guard's gaps prevent proving that the harness could never access the original. This report therefore does not certify the broad suite isolated.

## Narrow guard preparation and limited results

New `scripts/offline_sqlite_guard.py` is standalone tooling, not wired into a normal launcher or automatically substituted into the broad suite. It permits only memory databases or resolved new-workspace file paths; rejects SQLite URIs, traversal/encoding/alternate-stream ambiguity, outside paths, detected hardlinks; blocks child execution, service sockets and out-of-workspace writes. It imports no app/settings/SDK and changes no original permission or file. It remains cooperative Python isolation, not OS sandbox qualification.

[guard_selftest.py](guard_selftest.py) was syntax/source reviewed **before execution**: actual database calls target only a new disposable sibling synthetic sentinel, a new allowed synthetic database or memory. Actual original/fresh-store paths appear only as pure guard-policy string arguments; no sqlite3.connect call receives them. No application, pytest, cloud or service launcher is imported. The old audit function is extracted by AST without executing the harness.

Final limited run: **7 tests passed in 0.087 seconds**. [guard-selftest-final.log](guard-selftest-final.log).

1. Original/fresh paths denied by direct policy call only.
2. An actual connect attempt to an outside **synthetic** sentinel rejected before SQLite opened it.
3. Relative/traversal/URI ambiguity rejected.
4. Actual SQL CREATE/INSERT/SELECT works only in disposable allowed/memory databases.
5. Child/shell/exec/socket audit events denied through pure policy calls; no such process/socket launched.
6. Existing harness's new SQLite hook rejects the synthetic outside target; memory/allowed synthetic paths pass. Its unguarded subprocess path is confirmed without starting a process.
7. Synthetic mocked symlink resolution and hardlink-count rejection; no actual Windows junction/hardlink to original data.

Synthetic sentinel hash stayed unchanged. No actual original SQLite connection; no child process or network launched. The first 7-case attempt had one missing `inside` helper in the extracted-function test; fixed and rerun only the same narrow self-test, not the broad suite. Its failed log is retained. Tests do not establish actual Windows reparse-point/hardlink concurrency safety or child-worker/bootstrap coverage.

## Running website and preservation limits

Read-only OS queries found the normal backend and normal frontend processes; none was stopped/restarted. Earlier fresh-preview PIDs were not present in this snapshot. Get-NetTCPConnection and filtered netstat returned no matching listener rows in this environment, which is inconclusive, not proof those websites are stopped. No HTTP/browser probe or fresh-preview startup was initiated during this incident. Therefore **current fresh-preview reachability is not re-proven**; Gate 2Q's earlier HTTP evidence remains historical. Fresh-store and launcher fingerprints are unchanged; no cutover occurred.

No owner backup access/change, restoration, data deletion, checkpoint, permission change, Git, install, cloud/billing/deploy/authentication, inference or solver execution. Only new incident evidence/self-test fixtures and the new standalone guard module were written. No existing application/harness/launcher was modified during this investigation.

## Required before resuming testing

1. Owner reviews the normal-startup attribution and decides how to prevent concurrent development startup/writes during a future preservation window. No service stop/restart or launcher edit is authorized by this report.
2. Obtain separately approved content-comparison scope if determining the original row/page changes is required. Use a reviewed read-only snapshot/evidence procedure; do not open the live database writable or overwrite/restore it. No claim of preserved original rows until reconciled.
3. Integrate/review the stricter guard before imports in a separately authorized test-runner change. Eliminate unguarded subprocesses/test workers or give every child an equivalent proven bootstrap. Keep original filenames out of actual negative connect tests; use synthetic sentinels. Establish file-URI/link/relative-path policy and deny credentials/old data in the execution environment.
4. Prove ordinary SQLAlchemy and actual allowed worker paths through a small disposable integration check; install no dependencies, use no originals. The limited 7-test result alone is not permission for the 337-case suite.
5. Name a stable approved baseline/window, preserve evidence, then separately approve the full focused rerun. Do not quietly bless the new dev.db hash as equivalent to the old one or delete evidence to make checks pass.

**Gate 2R remains not fully passed. STOP after this investigation. Public launch remains BLOCKED.**
