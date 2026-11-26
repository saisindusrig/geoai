# Gate 2P — secure backend startup hardening

24 October 2026. **Local hardening complete; real authentication, deployment and engineering-compliance claims remain BLOCKED.** The read-only preview remains at http://127.0.0.1:3027. No normal launcher, environment file, SDK/package, provider setting or running website configuration was changed.

## Outcome

Staging and production now share explicit protected admission. Configuration is checked before database engine construction, storage directory creation or Firebase SDK credential discovery. Protected processes ignore normal dotenv/file-secret sources, require explicit isolated settings and reject insecure selectors/configuration. The actual application import refuses admission while the managed verifier, private GCS, durable assistant persistence, limiter recovery and identity provisioning are unqualified. There is no environment boolean to bypass those code-level blockers.

A synthetic configuration can pass the offline configuration policy while actual startup remains blocked. This distinction is deliberate: a valid DSN, bucket name or mocked test is not infrastructure qualification. Existing development remains available under its approved development configuration, including its existing PostgreSQL-to-SQLite convenience fallback. That fallback is forbidden outside development. No fresh-store cutover occurred.

## Vulnerabilities fixed

- **Staging missed production guards.** Shared environment classification now includes staging/production/prod and rejects unexpected selectors. Conflicting constructor/process/alias settings are refused. Cloud Run workload markers cannot silently select/default to development.
- **Checks occurred too late.** Global configuration admission runs before database/storage imports; database resolution and main/lifespan recheck it. Pydantic constructs dotenv sources before source selection, so protected Settings disable dotenv at construction as well as source selection. File-secret sources are excluded; ambient credential/emulator/metadata/project overrides are rejected without opening them.
- **Implicit development data.** Protected configuration requires explicit PostgreSQL namespace/TLS, private storage descriptor, shared TLS limiter, scratch/history root and auth settings. SQLite, default/mismatched database identity, original repository storage/database roots, traversal, Gate 2K reuse and missing fields are refused. No unavailable PostgreSQL fallback is possible. Absolute external scratch proposals still require later permission/identity qualification; syntactic acceptance does not establish their ownership.
- **Automatic records/schema changes.** Protected init is read-only database/PostGIS/current-Alembic/identity-schema admission. It never calls create_all, migration shortcuts, extension creation, account promotion, default rate/template or demo seeding. Direct seed/SQLite-patch/bucket-provision helpers also require development. The demo route is unavailable in staging.
- **Legacy identity exposure.** Protected environments reject legacy JWT issuance/decoding, password/development-token registration/login and mock identity fallback. Firebase-off auth config advertises unavailable. Known project checks and protected verifier refusal precede credential/SDK access. Existing audited UID resolver, ownership gates and mandatory SDK revocation checks remain unchanged for the existing development/test certificate path.
- **Unqualified storage/accounting/limits.** Protected storage and local assistant SQLite/JSONL access are blocked before I/O, including cached S3 clients. Missing/disabled/failing shared limiter cannot downgrade to memory and returns sanitized 503. Configured storage credentials or a bucket HEAD do not qualify privacy/IAM.

## Exact application files

New:

- `backend/app/core/startup_security.py` — standalone policy, fixed diagnostic codes, environment and path/DSN checks, explicit unqualified-dependency blockers.

Modified:

- `backend/app/core/config.py` — protected Settings construction/source selection and early global admission; sanitized type errors; four inactive secure-configuration descriptors.
- `backend/app/core/production.py` — reuse admission and classify staging as protected.
- `backend/app/core/cors.py` — no implicit development origins or Netlify regex for protected mode.
- `backend/app/core/security.py` — no protected legacy JWT/mock fallback.
- `backend/app/core/firebase_auth.py` — protected project/verifier refusal without credential discovery.
- `backend/app/core/infrastructure.py` — read-only identity-table/column/unique-constraint prerequisite inspection.
- `backend/app/main.py` — admission before service imports and at lifespan; only development creates local storage on import.
- `backend/app/db/session.py` — admission before engine construction; staging cannot fall back.
- `backend/app/db/init_db.py` — protected read-only readiness, no seeds/DDL; direct development helper guards.
- `backend/app/db/demo_seed.py` — reject direct protected demo seeding before data access.
- `backend/app/api/routes/auth.py` — protected legacy endpoints disabled and accurate unavailable configuration.
- `backend/app/api/routes/projects.py` — protected demo route denial.
- `backend/app/services/storage.py` — unqualified protected storage cannot access SDK/files or provision buckets.
- `backend/app/services/rate_limit.py` — protected missing/disabled/error limiter refusal, no memory downgrade.
- `backend/app/services/assistant/site_store.py` — protected local SQLite history/accounting blocked before connection/schema writes.
- `backend/app/services/assistant/workspace_history.py` — protected JSONL path/access blocked before filesystem I/O.

No engineering formulas, geometry, revisions, original accounts or identity-link/audit semantics changed. No second authentication, editor or cloud storage implementation was introduced.

Tests/harness: new `backend/startup_tests/test_startup_security.py` and `scripts/run_gate2p_checks.py`; adjusted assertions in `backend/tests/test_security_release.py`, `test_release_phase_b.py` and `test_nebius_env_precedence.py` for stricter protected behavior while retaining development checks. Exactly **17 application Python files** are new/modified (16 existing + 1 new); five test/harness files are new/modified.

## Verification and preservation

- **217 focused tests passed**, one existing installed TestClient dependency deprecation warning. See [test evidence](TEST-EVIDENCE.md) and [final log](focused-checks-repository-paths-final.log).
- **22 changed/new Python sources parsed and compiled** without application import or pyc output.
- Before/after comparison of **31 selected files**: 15 expected existing application-source changes; 16 unchanged, including all three normal/preview launchers, selected frontend/proxy source, three original database files, two fresh databases and two engineering calculation sources. The new policy and CORS file absent from the bounded before-manifest are listed explicitly; this manifest is not represented as a complete repository diff.
- All five selected original/fresh database hashes match their pre-task values. Original DBs were hashed as files, not queried or migrated. Gate 2K was inspected read-only/immutable: **62 application tables + 1 assistant task table, all zero rows**, no private files and no workspace-history sidecar. See [verification.json](verification.json), [before](preservation-before.json), [after](preservation-after.json).
- Preview homepage **200**, branding present. Through existing `/local-api` proxy: disabled auth **200**, empty project list **200**, project 804 denial **403**. See [proxy evidence](preview-proxy-status.json). Initial API probes without the required proxy prefix failed; they were corrected without changing the website. No normal service restart or cutover was performed.

Preservation is a bounded fingerprint/isolated-test comparison, not a new exhaustive CAD/backup audit or transaction-consistent live database backup. No original CAD/evidence was opened/copied or intentionally modified. The test harness refused original-data access, external/service sockets and writes outside new isolated fixtures. No paid AI, solver, cloud connection, Firebase login, user provisioning or package/Git operation occurred.

## Decision and next scope

**GO for review of local hardening; BLOCKED for protected runtime startup.** See [remaining blockers](REMAINING-BLOCKERS.md) and [startup checklist](STARTUP-SECURITY-CHECKLIST.md). The smallest next approval is a separately scoped local implementation/review of the pinned managed-keyless verifier boundary, with no credentials/cloud activation. Later native storage, durable stores, real PostgreSQL grants/migrations/recovery and limiter qualification remain independent gates. No gate is removed by declaring a configuration qualified.

**STOP after Gate 2P.**


