# Startup security checklist — implemented policy versus pending qualification

24 October 2026. This is a code/evidence checklist, not permission to start staging.

## Before any application/database/storage initialization

- [x] `Settings.__init__` inspects explicit constructor/process `ENVIRONMENT` before building dotenv sources. Protected modes are `staging`, `production`, `prod`; development retains its existing default for ordinary local workflows. Unknown/empty selectors, conflicting aliases and case-ambiguous settings are rejected with fixed codes. Cloud Run markers require explicit protected selection.
- [x] Protected Settings use no root/backend dotenv or file-secret values. Credentials/emulator/metadata overrides and conflicting Google project selectors are rejected before discovery. `GOOGLE_APPLICATION_CREDENTIALS` is not read, and ADC remains unimplemented/blocked.
- [x] Global config runs `enforce_startup`; `main`, database engine resolver and lifespan recheck before side effects. Invalid Pydantic field types produce sanitized fixed startup errors, not raw values.
- [x] Explicit protected descriptors are required: ENVIRONMENT, DATABASE_URL, REDIS_URL, LOCAL_STORAGE_DIR, ASSISTANT_HISTORY_DB, SECURE_DATA_ROOT, SECURE_DATA_NAMESPACE, SECURE_STORAGE_BACKEND, SECURE_STORAGE_BUCKET, AUTH_REQUIRE_JWT, FIREBASE_AUTH_ENABLED, FIREBASE_PROJECT_ID, APP_SECRET, NEXT_PUBLIC_APP_URL and RATE_LIMITING_ENABLED.
- [x] Configuration-level acceptance is separate from dependency admission. Code-level blockers always refuse the current unqualified protected integrations. No `*_QUALIFIED=true` escape hatch exists.

## Failure conditions and evidence

| Requested condition | Current enforcement | Offline proof / qualification limit |
|---|---|---|
| Wrong/missing database | Exact `struvocivil_*` namespace, matching PostgreSQL database name, explicit host and `sslmode=verify-full`; no SQLite | Parametrized policy tests; real database identity and access grants NOT qualified |
| PostgreSQL unavailable | Protected engine branch stops; no second SQLite engine | Mocked engine outage invokes factory once; no actual server/network |
| PostGIS missing | Protected init rejects status false | Mocked status; no extension installed/created |
| Missing/outdated migrations | Exact current head via existing read-only Alembic probe required | Mocked missing/outdated cases; actual PG migration execution NOT performed |
| Missing identity schema | Read-only required users/audit/link columns and uniqueness inspection | Actual isolated SQLite schema inspection with missing columns/constraints and positive fixture; not SQL grants or transactional provisioning proof |
| Original/development paths | New isolated root, normalized descendants and no traversal; repo roots limited to new `.fresh-local/struvocivil_*` namespace, excluding Gate 2K | Original source/storage paths and traversal tests; real external-volume ownership/mount isolation still required |
| Public/unqualified storage | All protected storage is blocked before cached/new S3 SDK or file access | No GCS adapter/IAM privacy qualification; bucket name/HEAD is not evidence |
| Firebase disabled | Protected configuration rejected; defensive request auth rejects mock/legacy fallback | Missing flag/config and direct route/dependency tests |
| ADC/certificate unqualified | Approved project only; protected readiness false before path/SDK access; direct SDK boundary denied | Offline synthetic checks; actual managed identity NOT implemented/verified |
| Unknown/unlinked identity | Existing resolver rejects no ACTIVE exact issuer/UID link and invalid audit/user/approver | Mocked official SDK + in-memory link/ownership cases; no real F01–F07 |
| Shared limiter missing/disabled/failing | No protected per-process fallback; sanitized 503 | Mocked missing, disabled and failing operations; Redis recovery continuity NOT qualified |
| Legacy/development login | Protected legacy create/decode/login/register/token and mock identity paths denied | Direct checks plus old local login/registration regressions |
| Demo/account/schema seeds | Protected init only probes; direct dev helper/route/bucket-creation guards | Forbidden spies prove no create_all/session/seed; no original seed rows removed |
| Conflicting environment | Selector/alias/case ambiguity and managed-default checks | Synthetic constructor/env/Cloud Run marker tests; deployment IAM itself NOT qualified |
| Durable assistant history/accounting absent | Protected SQLite and JSONL access blocked before I/O | Connection/path spies; no durable cloud implementation claimed |

## Current protected configuration profile

`SECURE_DATA_NAMESPACE` is a new explicit application database identifier, e.g. synthetic `struvocivil_synthetic`; it is not an existing user ID or ownership rename. `SECURE_DATA_ROOT` is a new scratch/history isolation descriptor. Inside the checkout only `.fresh-local/<that namespace>` is syntactically eligible; existing `.fresh-local/gate2k` remains untouched and cannot be reused by this protected profile. Outside the repository absolute new roots are proposals only, pending managed mount/permission qualification. Existing development settings and launchers do not consume these new descriptors.

`SECURE_STORAGE_BACKEND=gcs` plus an explicitly named bucket is only the intended backend descriptor. It does not route storage to GCS: the native adapter is missing, so admission refuses startup. Existing S3 access/secret keys and protected certificate-file configuration are rejected as shortcuts. The explicit Postgres verify-full profile is not yet an approved Cloud SQL IAM connector configuration; a future connector profile requires separate review, not weakening TLS for a test.

No credentials, environment files, cloud resource names or new databases are automatically generated from these fields. This document contains no executable staging environment file and does not authorize setting FIREBASE_AUTH_ENABLED=true anywhere.

## Retained development behavior

The existing development source precedence remains: explicit values, local development Nebius credential preference and normal process/dotenv behavior. Its original PostgreSQL-to-SQLite convenience path remains only in development. Focused tests use memory SQL and fixture-only fake credentials; development compatibility does not imply safe protected startup. Existing normal launchers and preview gateway/controller hashes are unchanged.
