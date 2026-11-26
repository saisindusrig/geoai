# Managed identity security boundary — Gate 2Q

24 October 2026. Local implementation with mocked proof/SDK responses only; no platform attestation or genuine Firebase sign-in has passed.

## Explicit selection and identity

Default remains `FIREBASE_AUTH_CREDENTIAL_MODE=certificate`, `FIREBASE_MANAGED_ENABLED=false`; the other managed settings are empty. Generic `adc` continues to return `ADC_IDENTITY_NOT_QUALIFIED`. The managed alternative is named `managed_cloud_run`, avoiding generic ADC's developer-file search order.

Its independent conditions are: enforced auth and Firebase enabled, managed opt-in, ENVIRONMENT staging, project exactly `struvocivil-918c9`, expected account exactly `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com`, explicitly approved numeric service-account subject, service exactly `struvocivil-stg-api`, matching K_SERVICE/K_CONFIGURATION and a service-prefixed K_REVISION. Mumbai is pinned to `asia-south1`. Project number `811049052914` comes from the owner's earlier Gate 2I Web app reference, not a cloud query. Neither the service nor the account is assumed to exist. No actual numeric subject has been supplied/discovered; example subjects occur only in synthetic tests.

The four new Settings fields are `FIREBASE_MANAGED_ENABLED`, `FIREBASE_MANAGED_SERVICE_ACCOUNT`, `FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT` and `FIREBASE_MANAGED_SERVICE`. No runtime environment file was generated or changed. Populating them is not approved by this milestone and cannot unblock protected startup.

Local policy rejects key-file selection, ambient Google/Cloud SDK credentials, metadata host/IP/root overrides, authentication emulators, proxy overrides (including case variants/NO_PROXY), custom CA/netrc, Google client-certificate/universe/quota/trust-boundary settings and conflicting project selectors. Equivalent project selectors may only agree with the explicitly approved project; they never select a different project. No offending value or file content is returned in an error.

## Proof before credentials

1. Create a narrow transport with a fixed destination: metadata HTTP to **169.254.169.254** only. Official library requests to metadata.google.internal are mapped to that IP; no metadata DNS/proxy/netrc lookup, custom Host header or redirect. Only listed project/region/account/identity/token endpoints and exact query shapes are accepted.
2. Require HTTP 200, Metadata-Flavor Google, bounded bodies and two-second socket timeouts. This is a socket timeout, not a proven total-operation deadline. The approved workload's request timeout and genuine latency/failure tests remain required.
3. Check metadata project ID, numeric project ID, Mumbai region path and attached default service-account email. These fields alone do not establish trust: a Google header can be spoofed.
4. Generate a fresh unpredictable 192-bit URL-safe nonce as a suffix to the fixed purpose audience `https://struvocivil.com/internal/managed-firebase-staging`. Ask metadata for an identity token for that exact audience. No DNS/domain activation occurs for the audience string.
5. Call official `google.oauth2.id_token.verify_oauth2_token` with that audience and zero skew. Public certificate retrieval is limited to Google's fixed HTTPS OAuth2 certificate endpoint using system TLS validation; no custom verifier/key list. Require exact Google issuer, expected email, email_verified true, exact numeric subject, finite current issue/expiry times and a bounded lifetime. An old proof's audience fails a subsequent challenge.
6. Only after proof succeeds, construct an explicit official `google.auth.compute_engine.Credentials` subtype with the expected account, fixed identitytoolkit scope and googleapis.com universe. This is the managed metadata branch normally available through ADC, selected directly to avoid ambient ADC discovery. No certificate/refresh-token file, `ApplicationDefault`, `google.auth.default`, account impersonation or OAuth token substitute for the user's Firebase ID token is used.

The subtype adds guards around the **official** credential refresh: revalidate binding/proof, ignore untrusted default refresh transports, use the pinned request, invoke official refresh, check resulting service-account identity and invalidate on binding change. No Firebase JWT is decoded or verified by custom code. The installed google-auth refresh can inspect platform agent-certificate support; the offline refresh test stubs that support absent, and the transport refuses unreviewed POST/bound-token protocols. A future image must exclude developer caches/keys and qualify actual SDK/metadata behavior. No local personal credential directory was inspected to make these tests pass.

## Firebase verification and session transports

Use installed Admin SDK 7.7.0's public `auth.Client.verify_id_token(..., check_revoked=True, clock_skew_seconds=0)`. The existing Firebase claim checks still require project/audience/issuer, consistent subject/UID, finite unexpired lifetime/auth_time and no unsupported tenant. The existing exact issuer/UID-to-internal-user audit resolver remains mandatory; email, display name, client user ID and role claims never provision/link/escalate an account.

Admin 7.7.0 has no public session injection for certificate-fetch and user-lookup clients. A small version-specific guard disables `trust_env` on those owned SDK sessions and installs HTTPS adapters with zero retries, preventing proxy/netrc/certificate environment adoption. Unsupported SDK version/shape fails closed. This uses internal session access for transport policy, not a rewritten SDK verifier. Local compatibility proves the installed shape only; an SDK/transitive dependency upgrade or new transport requires re-review. Freeze the reviewed dependency image before deployment.

Revocation/disabled-account lookup is mandatory for every Firebase verification. There is no positive user-authorization cache. Additional metadata proof/certificate and account-service requests increase latency/dependency availability and may affect applicable service quotas/costs. No real service cost/availability is established here. Metadata/Google proof/backend service failure is unavailable (503), invalid/expired/revoked/disabled Firebase tokens are rejected (401), unknown/unlinked users are denied (403), and existing cross-owner paths preserve their denial behavior. Fixed errors do not echo tokens, bodies, keys or sensitive paths.

## Owned caches and concurrent changes

Managed client cache is keyed by SDK module plus immutable project/account/numeric subject/service/revision/region binding, bounded to 16 contexts. SDK application names include a digest of that binding and a managed-only prefix. Global `get_app()` is never trusted/adopted. Existing collisions or incompatible client initialization fail closed; no automatic global-app deletion/retry is used. Every cache hit repeats fresh metadata/signed proof, and context is checked before initialization and before returning claims. Old credentials cannot refresh after context changes. A failed initialization/collision or exhausted context cache may require an operator-reviewed process restart later; no running process was restarted here.

Certificate development mode retains official Certificate parsing and existing login behavior. Cache binding additionally uses parsed certificate principal, exact project and source path with a distinct prefix, preventing same-project account-file switches from adopting another principal's app. Managed mode cannot use that cache. No original key file was read in this phase; tests use fake certificate objects and placeholders.

## Trust limits that remain blocking

A signed Google service-account token proves that account identity for the fresh audience. It does **not** sign the container image, K_* variables, region response, deployment history, database grants or bucket privacy. An operator capable of deploying arbitrary code or impersonating the approved account can undermine a metadata-only deployment claim. Later approval must bind this identity exclusively to the reviewed workload/image, restrict deploy/actAs/token-minting privileges, exclude developer credentials/mounts, verify actual Mumbai metadata and permissions, and prove the access path with real-service evidence.

The planning service account, numeric subject, limited `firebaseauth.users.get` permission and workload attachment all remain unqualified. Gate 2P continues to refuse full startup independently. Readiness is false and performs no metadata request. The prepared managed branch is testable directly with mocks, but it is not a live-auth readiness indicator or a way around the startup guard.
