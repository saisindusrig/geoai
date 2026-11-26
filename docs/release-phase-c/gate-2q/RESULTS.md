# Gate 2Q — secure managed-keyless Firebase verifier

24 October 2026. **Prepared and offline-tested; INACTIVE. Real authentication and public launch remain BLOCKED.** No normal runtime, launcher, provider or environment-file configuration was switched.

## Implemented

Added explicit `managed_cloud_run` credential mode. It is separate from generic `adc`, which remains blocked. Default certificate mode remains the existing approved development path. The new mode requires Firebase enabled, enforced auth, a separate managed opt-in (default false), exact approved project, proposed dedicated service account, explicitly supplied immutable numeric principal ID, approved service and staging runtime context.

Before creating a credential/client, the boundary rejects credential/key-file, proxy, metadata, emulator, certificate/trust-store and project overrides. It checks fixed link-local metadata and a Google-signed identity token with an unpredictable per-check audience. Official google-auth verifies that proof; only then is an explicitly selected official Compute Engine/Cloud Run metadata credential constructed. **Neither `ApplicationDefault()` nor `google.auth.default()` is used.** No developer credential discovery, private key or impersonation path is supplied.

Firebase ID-token verification still uses the official Admin SDK public `auth.Client.verify_id_token` with `check_revoked=True` and zero clock skew, followed by the existing strict Firebase claims checks and audited exact-UID resolver. No account or link is provisioned. Metadata/service errors deny access; no certificate/legacy/mock fallback exists in managed mode.

Readiness remains false (`MANAGED_RUNTIME_NOT_QUALIFIED` for a locally complete proposal). Gate 2P still refuses protected application startup with managed-runtime/IAM, database/schema, storage, limiter-recovery and durable-store qualification outstanding. The prepared verifier can be exercised directly in isolated tests; that does not grant full application admission.

## Exact files changed

Application:

- **New** `backend/app/core/managed_firebase.py`: local managed policy, fixed metadata/certificate transport, signed nonce-bound identity proof, official metadata credential construction/refresh, owned SDK client cache, transport hardening and verification.
- `backend/app/core/firebase_auth.py`: dispatch to the explicit mode; sanitized fail-closed responses; managed readiness stays unqualified. Certificate app caching now binds parsed service principal, project and source path and adopts no global SDK application.
- `backend/app/core/config.py`: four disabled/empty managed fields; no current environment-file changes.
- `backend/app/core/startup_security.py`: recognize the prepared mode, reject contradictory mode/opt-in settings, retain all independent hard startup blockers.

Tests/tooling:

- **New** `backend/startup_tests/test_managed_firebase.py`.
- `backend/tests/test_firebase_auth.py`: synthetic certificate now declares its principal and resets its owned cache between tests; no real credentials.
- `scripts/run_gate2p_checks.py`: optional `--gate2q` reuses the existing guarded offline harness and adds the managed tests. Its default Gate 2P entry remains available; this is not a normal website launcher.

No UID resolver, ownership API, engineering method, geometry/revision rules, frontend interface, package version or dependency manifest changed.

## Results

**292 focused tests passed; one existing FastAPI/Starlette TestClient deprecation warning.** This includes the 217 Gate 2P/security regressions and 75 managed-mode cases. Installed SDK interface compatibility was checked using synthetic credential objects and mocked refresh, not live identity. Python 3.13.6; firebase-admin 7.7.0, google-auth 2.62.0, requests 2.34.2. See [TEST-EVIDENCE.md](TEST-EVIDENCE.md) and [final log](focused-checks-final.log).

Preservation: **33 selected before/after fingerprints**, with four expected selected source/test changes and 29 unchanged. Original dev/planning/assistant databases, both fresh databases, normal/preview launchers, selected engineering calculation sources and frontend/proxy source match. No original SQL query, CAD read/copy, migration or accounting mutation. Gate 2P's zero-row fresh-store evidence is reused because both fresh hashes are identical. See [verification.json](verification.json), [before](preservation-before.json), [after](preservation-after.json). This is bounded evidence, not a new full-folder/backup audit.

Read-only preview checks: homepage **200** with branding; existing `/local-api` inactive auth configuration **200** with Firebase disabled; empty project array **200**. No server restart, original project/file/download/accounting request or cutover. See [preview-status.json](preview-status.json).

No real metadata, Firebase, Google Cloud, credentials, billing, IAM, accounts, deployment, inference, solver or Git operation occurred. Tests created records only in isolated synthetic memory/fixture stores. No dependencies were installed.

## Decision

**GO for review of prepared code only. BLOCKED for live use.** The expected service-account email is still a planning identifier; its existence, numeric ID, IAM and workload attachment were not inspected. Signed identity proof does not independently attest container image, deployment policy or Mumbai placement; those require managed-platform/IAM evidence. The code fails closed if metadata/SDK behavior differs from this reviewed contract.

See [IDENTITY-SECURITY.md](IDENTITY-SECURITY.md) for trust assumptions and [REMAINING-BLOCKERS.md](REMAINING-BLOCKERS.md) for independent approvals. **STOP after Gate 2Q.**
