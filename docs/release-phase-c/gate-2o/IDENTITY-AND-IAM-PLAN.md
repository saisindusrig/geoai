# Identity and IAM plan — no credentials accessed

24 October 2026. Proposed project `struvocivil-918c9`; Firebase remains disabled locally, certificate mode unchanged, ADC blocked. Official installed SDKs remain firebase-admin 7.7.0 / Firebase browser 13.1.0. No Google login, metadata request, account discovery or IAM action occurred.

## Managed keyless trust boundary

Later attach only `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com` to the approved Cloud Run service. Official Admin SDK can use managed Application Default Credentials through the workload metadata service; that does not qualify arbitrary local ADC. [Firebase Admin setup](https://firebase.google.com/docs/admin/setup), [Cloud Run service identity](https://docs.cloud.google.com/run/docs/securing/service-identity).

Before unblocking that mode, implement/review the existing Gate 2D/2C contract: exact project ID, expected service-account identity, pinned image/config and approved Cloud Run deployment. Reject credential files, `GOOGLE_APPLICATION_CREDENTIALS`, Cloud SDK user ADC caches, Firebase emulator variables, alternate metadata-host/proxy overrides and conflicting Google project settings before credential construction. Do not print their contents. Use the official managed credential implementation, not homemade token signing or guessed claims. Corroborate attached identity with the managed platform and deployment IAM; an environment string alone is not identity attestation. Restrict who can deploy, attach this identity or alter its environment. Metadata access alone cannot distinguish a malicious deployment by a principal already authorized to replace it.

Do not grant `Service Account Token Creator` or create a JSON key as a shortcut. Runtime gets no Owner/Editor, account creator, password reset administrator, user deletion, billing or IAM policy permissions. Block private-key creation via reviewed organization policy where available; if project/org authority is unavailable, record that gap rather than claim enforcement. No backend credential change is authorized here.

## Proposed permission separation

Names below are proposed only; all human operator emails must be supplied privately through an approved access process, not discovered from the machine.

| Principal | Minimum proposed access | Limits / acceptance evidence |
|---|---|---|
| Runtime SA above | Custom `StruvoStgFirebaseUserRead` containing `firebaseauth.users.get`, project-scoped | Needed for account lookup during mandatory revocation/disabled checks; no Auth Admin. Confirm real API calls/permission denials. [Firebase permissions](https://docs.cloud.google.com/iam/docs/roles-permissions/firebaseauth). |
| Same runtime | Cloud SQL Client and Instance User scoped as narrowly as supported to new instance/project | `cloudsql.instances.connect` / `cloudsql.instances.login`; distinct DB grants still required. No cloudsql.admin. [IAM DB login](https://docs.cloud.google.com/sql/docs/postgres/iam-logins). |
| Same runtime | Bucket-scoped custom object get/create (and only proven update/delete permissions), no IAM/bucket administration | Object IAM does not replace per-user SQL ownership. No broad Storage Admin; exact SDK calls/grants must be tested. |
| Release operator, named later | Resource-scoped Run deployment and artifact read; Service Account User only on selected runtime SA | No Owner/Editor or permission to approve own identity links; operator can deploy code that uses SA, so this role remains highly privileged. Human approval of digest and environment required. |
| Test operator, named later | `roles/run.invoker` on this service only | No deployment, data administration or impersonation grants. Separate invocation token from Firebase token. |
| Identity approver, named later | Controlled Firebase synthetic-user operations plus audited internal link procedure | Provisioning role is temporary/exactly reviewed; no runtime user creation; no blanket email matching. |
| DB migration/restore operator, named later | Temporary reviewed instance/database administration and private access path | Install extension/migrate/restore under separate roles; never grant DDL to runtime. |
| Security reviewer / billing owner, named later | Read-only security evidence / separately scoped billing administration | No automatic combination of billing, deployment and link approval. Google-managed service agents reviewed separately, never used as application identities. |

SQL IAM login needs the relevant flag, actual IAM database user and reviewed connector/proxy/token-refresh integration. Installed psycopg2 alone does not supply automatic IAM token refresh. [SQL IAM authentication](https://docs.cloud.google.com/sql/docs/postgres/iam-authentication). A proxy binary/package/sidecar, if chosen, needs separate installation/deployment review; no unapproved shared password in an environment file.

## Authentication versus authorization

Google popup and Email/Password continue through official modular browser SDK, explicit per-tab in-memory persistence. Send **Firebase ID tokens**, never Google OAuth access tokens, to backend. Local persistence means reload loses application sign-in; other tabs do not share a durable session. Do not copy refresh tokens into localStorage or add redirect workarounds. [Firebase persistence](https://firebase.google.com/docs/auth/web/auth-state-persistence).

Backend uses official `verify_id_token(..., check_revoked=True)` with expected project/audience `struvocivil-918c9`, issuer `https://securetoken.google.com/struvocivil-918c9`, valid signature/expiration/subject and existing strict claim checks. Reject revoked/disabled users; verification service failures deny access (503), never cached indefinite authorization or legacy fallback. Revocation checking performs additional backend user lookup/network work; do not promise offline verification or zero extra latency/availability/cost. [ID token verification](https://firebase.google.com/docs/auth/admin/verify-id-tokens), [revocation](https://firebase.google.com/docs/auth/admin/manage-sessions).

A valid token is insufficient: only an ACTIVE audited exact issuer/UID link to a NEW internal user can authorize requests. Unknown UID => denied, even if email/display name matches. No automatic account creation, ownership transfer or email merge. Disabled/revoked identities must not access cached files/history after switching. Backend ownership checks apply to every project, revision, drawing, result, file/download and assistant record. Server-authorized short download lifetime is separately reviewed; possession of an old signed URL can otherwise bypass later revalidation.

Owner reports Google/Email enabled, public signup/self-deletion disabled, enumeration protection enabled and minimum password length 15. Those settings were NOT live-verified. Do not infer Google sign-in works for a precreated Email UID: approved account linking requires reauthentication, account-collision handling, exact UID continuity and an administrator-approved workflow. No live linking here. Public signup blocking can reject first-time Google identities; report it without enabling signup as a workaround.

## Genuine acceptance, later approval only

Use existing F01–F07 definitions in prior staging qualification documents; do not renumber them to fit new claims. Attach actual service timestamps, SDK/version/project/principal evidence and sanitized failures, without tokens or UID email profiles in public reports. Cover both providers, exact link approvals, wrong issuer/project/signature/expired tokens, revoked/disabled/unknown users, account collisions, reset expiration and replay, enumeration-resistant messages, bounded account/IP abuse limits, logout/reload/multi-tab, delayed old-account responses, cross-owner project/file/result/history denial and service outage. Browser Firebase requests bypass the legacy login endpoint limiter; provider-side controls need actual qualification.

No live F01–F07 case has been executed or passed by this plan. Mock output is only offline contract evidence. Recovery email delivery, password-reset tests and synthetic users each require explicit scope/recipient/cost/rollback approval.
