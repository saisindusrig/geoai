# Gate 2Q remaining blockers and approvals

24 October 2026. Prepared code is **not authorized or qualified for live use**. Generic ADC remains blocked; default certificate behavior remains development-only; the new managed mode defaults disabled. Public launch and real authentication remain BLOCKED.

## Independent startup barriers retained

Gate 2P still refuses protected startup even when every managed local field is populated and every mocked test passes. Managed mode reports `MANAGED_RUNTIME_IAM_NOT_QUALIFIED`, alongside `PRIVATE_GCS_NOT_QUALIFIED`, `DURABLE_ASSISTANT_STORE_NOT_QUALIFIED`, `LIMITER_RECOVERY_NOT_QUALIFIED` and `IDENTITY_SCHEMA_NOT_QUALIFIED`. Existing PostgreSQL/PostGIS/current migration/schema, explicit isolation/auth/TLS checks remain. No operator-settable qualified boolean removes these barriers.

No current backend was switched to the new mode. The frontend/gateway still reports Firebase disabled, no login/registration and empty projects. The verifier's readiness probe performs no network and stays false. Direct mocked verifier/API tests are not full application startup acceptance.

## Managed identity requirements still unknown/unverified

- Existence of proposed `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com`, its actual immutable numeric unique ID and exact reviewed service attachment. The code has an empty subject default. Do not use the test-only numeric subject as configuration.
- Approved restricted Cloud Run service/image in Mumbai; actual project number/region/account/Google identity proof behavior, metadata endpoint availability, token format and transport compatibility.
- Least-privilege `firebaseauth.users.get` account-read permission for mandatory revoked/disabled lookup, permitted OAuth scope, Google service/API availability and outbound certificate/Firebase access. SDK object construction proves none of these.
- Reviewed deployment/actAs/token-minting authority, no personal/Owner credentials, no service-account keys, no operator impersonation shortcut and no untrusted image/mount/default credential caches. Runtime flags and signed service-account proof do not attest deployment policy or geography by themselves.
- Version-frozen image and reviewed Admin session interfaces. Unsupported version/shape or an unreviewed bound-token/mTLS metadata protocol fails closed; do not weaken host/proof checks to make a real test pass.
- Genuine end-to-end latency/outage/rate behavior, including extra signed-proof and certificate requests. Two-second socket timeouts are not a proven whole-request bound. No live cost, billing/account state or quota has been checked.

## Data and authentication gates remain separate

Fresh Cloud SQL/PostGIS schema/grants/migrations, audited user/approver provisioning, native private GCS and server-authorized files, shared limiter recovery continuity, durable assistant history/spending reservations, backup/restore and original-data denial still require implementation and genuine qualification. Do not turn on the assistant/inference or create an ephemeral ledger to satisfy readiness. No engineering calculation/compliance is qualified by successful identity tests.

Google/Email provider/signup/recovery controls remain owner-reported and previously prepared, not verified here. No email merge, internal provisioning or role elevation occurs on login. Synthetic live users, exact UID links/audits, revocation/disable/reset/logout/account-switch/ownership F01–F07 all require separately authorized operations. No actual accounts/links were created by this gate.

## Smallest next approval

Review this code and authorize only a **specific next local infrastructure integration**, such as the already planned native keyless private-storage boundary with mocked responses, while retaining all startup barriers. That local approval would not authorize cloud activation.

For eventual genuine managed-identity acceptance, use Gate 2O's [independent approval checklist](../gate-2o/APPROVAL-CHECKLIST.md): named owner/operator, exact project/resource/principal, privately reviewed actual numeric subject, current cost envelope and bounded window, credentials/identity-delivery policy and rollback. Billing/Blaze, IAM/account/service creation, deployment, synthetic Firebase users and live F01–F07 are distinct decisions. No particular cloud action is automatically the next step.

Do not bypass admission with development environment selection, generic ADC, downloaded keys, certificate mode, a fake ready flag or legacy tokens. Removing a retained blocker requires reviewed implementation and genuine evidence for that dependency, not these mocked results.

**STOP after Gate 2Q. No cloud, IAM, billing, account, deployment, authentication, inference or engineering activation is authorized.**
