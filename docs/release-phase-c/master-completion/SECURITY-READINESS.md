# Security and backend readiness

24 October 2026. Focused offline source/fixture evidence only. This is not a repeated full40-control audit, penetration test, real cloud verification or a release approval.

## Corrected local gaps

**Saved engineering JSON:** null/scalar containers formerly escaped as AttributeError. Now explicit unsupported-input rejection reaches the existing422 route response. Missing evidence is never guessed, repaired or omitted to continue a calculation. Regression includes malformed inputs/cases/graph/applied loads/elements/samples and wrong-root/document types. Existing manual/reference-only, freshness and exact hash boundaries stay intact.

**Relational schema:** compatible columns alone no longer satisfy the read-only PostgreSQL application contract. Missing/wrong PK, declared uniqueness and FK target/order/schema/actions/deferral reject. The tests use SQLAlchemy metadata with an explicit fake inspector/connection; no engine/driver connection. Inspector queries remain read-only and errors propagate to unavailable/mismatched status. This does not verify real Postgres privileges, search_path, check constraints, triggers, extensions, row-security policies or backup recovery. Conservative schema representation differences require review on the actual isolated server, not disabling the checks.

## Identity and authorization

Existing `firebase_auth.py` remains the official-Admin trust boundary, with exact project/issuer/subject/lifetime checks and mandatory revocation/disabled-account verification. No custom signature decoder, ambient ADC or legacy fallback added. `managed_firebase.py` and normal configuration are unchanged; historical Gate2Q tests do not qualify actual managed runtime metadata/IAM.

Current isolated backend tests check disabled/missing-credential/generic-ADC refusal, protected readiness refusal, exact synthetic claims and malformed lifetime/tenant/project rejection. Official SDK exception types are substituted in memory to test invalid/expired/revoked/disabled401 and unavailable503 behavior. No real certificate, account, key, metadata endpoint or verifier service was used; this cannot prove actual signature verification, revocation latency or provider controls.

`identity_links.py` is unchanged. Current tests execute its resolver using synthetic rows and SQL expression objects: exact issuer/UID predicates, matching administrator approval audit, unknown/revoked/nonadmin/missing-user denial, no add/commit/account bootstrap. Login never merges email identities. Genuine atomic provisioning, restricted grants and account-link approval remain unqualified. Identity schema is not part of Base’s current automatic metadata and remains a separate reviewed fresh-only provisioning requirement.

Current frontend tests cover both providers, popup cancellation/block/collision/signup restrictions, no persistent refresh-token copying, per-tab in-memory lifecycle, stale sign-in/token/body completion, rejection handling, no external bearer transport and no legacy fallback. UI/API claims never authorize a backend user. Mocks are not genuine Google sign-in or Firebase project-policy evidence. Recovery and provider linking remain gated; no live reset, reauthentication or linking operation.

## Storage and resource controls

Prepared `PrivateGCS` still checks server ownership before accessing a bucket. Synthetic tests confirm wrong owner/project cannot invoke object access. Generation/hash, content/parser controls and actual GCS policy/IAM integration still require real acceptance; this task did not qualify every file route.

Prepared `SharedLimiter` still requires operator-owned durable recovery admission and rejects outage/malformed counters/TTL/epoch changes without memory fallback. Current tests use mocked EVAL replies; no Redis/atomicity/failover evidence. Firebase direct provider sign-in abuse is not proven by the legacy local-login limiter.

Local assistant history/usage accounting is preserved, but not a qualified shared Cloud Run persistence/reservation service. A limiter count is not monetary accounting. Nebius inference and numerical job execution remain disabled/out of scope. No new retry, solver, paid API or automatic engineering approval path.

## Infrastructure and startup

Existing Gate2P/2Q/2R startup refusal remains independent of local test success: Firebase runtime/IAM, new PostgreSQL/PostGIS schema/grants, private GCS, shared rate-limit recovery, durable assistant stores, backups and audited provisioning must each be qualified. No boolean, passing mock or read-only preview can admit protected staging. No SQLite, original-data, local-file or development-auth fallback was introduced.

Remaining work includes fresh-only identity migration, actual PostgreSQL migration execution under separated schema/runtime roles, full private-file route integration, keyless least-privilege object access, shared durable history/accounting, transactional distributed spending reservation/recovery, real limiter admission and restore/integrity tests. These are **not completed** by the two narrow fixes.

HTTPS/trusted proxy, HSTS/CSP/CORS/cookie/CSRF policy and all remaining40-control entries retain prior qualification requirements. No cloud/project/billing/IAM state was inspected or changed now. Historical Console owner/provider observations are not a new live configuration verification.

## Test isolation and preservation limits

Python tests reject every sqlite connection including memory, SQLAlchemy engine creation, DB-driver/startup/settings/solver imports, sockets/DNS/subprocesses, database/environment/private-engineering file opens, and writes outside the new disposable directory. Only source and installed library resources are permitted. AST-based tests explicitly replace app-core/database dependencies; they do not import the normal backend. Isolation self-test uses `:memory:` and engine construction only, never the original database path.

Node tests deny backend/fresh/private paths, environment/database/CAD reads, sockets/DNS/fetch and native child execution; filesystem writes are restricted to this task’s disposable directory. Vite’s network-drive probe is simulated as denied, not executed. TypeScript transformation stays in process; freshly generated synthetic evidence replaces old test fixtures in component tests. A narrow pair of known synthetic JSON imports is permitted for type resolution. These cooperative guards are **not an OS sandbox for hostile/native code**, so unqualified native build/browser process trees were not executed. No normal service was used as a fixture.

Only35 non-data source/launcher fingerprints were compared;33 unchanged/two intentional differences. No application database or private engineering artifact was opened, statted or hashed for this comparison. Original record integrity/fresh emptiness is not newly proven by row inspection. Gate2R-I’s unresolved development-database content/writer exception remains a release blocker; no restore or new investigation was attempted.
