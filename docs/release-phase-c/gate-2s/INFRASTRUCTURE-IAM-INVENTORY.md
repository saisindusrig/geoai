# Gate 2S — exact proposed resource/IAM inventory

24 October 2026. Reuses Gate 2O; no new architecture design or resources created. Names are **planning identifiers**, not an inventory of live resources. Candidate project `struvocivil-918c9`; no project/billing/IAM discovery. Region `asia-south1` unless explicitly global. Actual named operators and principal unique ID remain TBD and block execution.

## Resources

| Proposed name | Resource / configuration | Scope | Cost / stop consequence |
|---|---|---|---|
| `struvocivil-stg-api` | One IAM-invoked Run service, 1CPU/2GiB, request billing, min0 max1, concurrency4, timeout60s, pinned image | Mumbai | Run line in quotation; zero idle does not stop other products |
| `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com` | Dedicated runtime identity, no private keys, exact numeric subject separately approved | Project/global IAM attached to Mumbai workload | Existence/permissions/attachment unverified; no ambient personal ADC |
| `struvocivil-stg-pg` | SQL Enterprise db-standard-1, 1CPU/3.75GiB, zonal, PG16/PostGIS supported patch, private IP,20GiB SSD; backup/PITR | Mumbai, backup location explicitly approved Mumbai | SQL core ₹6,166.61/730h before tax plus PITR reserve; storage/backup remain after stop |
| `struvocivil_stg` | New database and namespace; reviewed migration/provisioning only, zero imported development records | SQL instance | Runtime role separate from migration/owner; no original data access |
| `struvocivil-stg-pg-restore` | Optional separately approved recovery clone, same minimal size, max4h estimate | Mumbai | One ₹50 pretax restore allowance; not included as always-on resource |
| `struvocivil-918c9-stg-private-g2o` | New private Standard bucket, UBLA, enforced public-access prevention; prefix `struvocivil_stg/` | Mumbai regional; global bucket name availability unknown | 0GiB auth-only;10GiB editing plus operations; retention billed after requests stop |
| `struvocivil-stg-limits` | Memorystore for Redis Standard1GiB; TLS/AUTH/RDB; reviewed Redis version/ACL | Mumbai, private | ₹7,707.90/730h; no stop/scale-zero, deletion a separate decision |
| `struvocivil-stg-vpc` | Dedicated VPC; `struvocivil-stg-run` subnet proposed10.84.0.0/24; private service allocation proposed10.85.0.0/20 | VPC global/subnet Mumbai; overlap not checked | No connector/NAT baseline; traffic costs/reservations still reviewed |
| `struvocivil-stg-images` | Regional Artifact Registry,2GiB frozen reviewed image | Mumbai | Calculator ₹14.40/month incl allowance; extra images/scanning/retrieval can add charges |
| `struvocivil-stg-redis-auth` | One new secret for Redis AUTH; user-managed single-location Mumbai replication | Project secret, selected replica Mumbai | Secret version/access costs; no SA JSON key or DB password shortcut |
| `struvocivil-stg-audit` | Restricted regional log bucket; minimum approved security retention, redacted logs | Mumbai where product supports; mandatory/control-plane logs separately reviewed |1GiB/month allowance + extra retention; no blanket India-only processing claim |
| `struvocivil-stg-budget` | Proposed project-filtered alerts25/50/75/90/100%; named recipient | Billing policy, region not applicable | Notification only; not full-service spending cap |

No deployed frontend, DNS, Firebase App Hosting, Cloud Run worker, NAT, VPC connector, load balancer, SMS, AI/solver or source-build service is in the baseline. Operator uses the existing local frontend via a future reviewed IAM-proxy path, carrying platform invocation and Firebase tokens separately. This path is not implemented/qualified by the cost review. An approved private admin network path to SQL is also outstanding; if it needs a VM/tunnel/connector, reprice before approval.

## Runtime least privilege — proposed grants, not applied

| Principal | Required permission scope | Explicit exclusions / qualification |
|---|---|---|
| Runtime SA above | Custom project Firebase account-read `firebaseauth.users.get` | No Firebase Auth Admin, user create/delete, email linking, Owner/Editor, token-creator or billing role. Official SDK revoked/disabled lookup and quota need real acceptance. |
| Runtime SA | Cloud SQL Client + Instance User where the approved IAM-login connector needs `cloudsql.instances.connect` /`.login`; restrict to new instance where supported | IAM alone does not grant SQL tables. IAM connector/token refresh unqualified; no broad cloudsql.admin. |
| Runtime SQL role | CONNECT/schema USAGE and exact required table/sequence DML; identity links SELECT only; audited evidence permissions reviewed separately | No DDL, table/schema ownership, superuser, BYPASSRLS, role/DB creation, extension management or access to original DBs. Audit append semantics must be enforced, not assumed from grants. |
| Runtime SA | New bucket custom `storage.buckets.get`, `storage.objects.get`, `storage.objects.create`; object-prefix conditions where supported | No object list/delete/overwrite, bucket/IAM administration or public URLs. Separate bucket metadata grant from object conditions; real SDK/multipart permission checks required. |
| Runtime SA | Secret Accessor only on new Redis secret | No project-wide secret read/list/manage. IAM identity is not stored as a key. |
| Runtime Redis credential | Namespaced epoch GET and reviewed Lua/counter INCR/EXPIRE/TTL/EVAL ACL | No epoch write, FLUSH/CONFIG/admin or other namespaces. Durable recovery quarantine independent, not solved by IAM. |
| Platform service agents | Exact Google-managed Run/SQL/Redis/network/log permissions required by selected products | Review automatic service-agent bindings separately; do not use one as application runtime identity. |

References: [Firebase permissions](https://docs.cloud.google.com/iam/docs/roles-permissions/firebaseauth), [SQL IAM](https://docs.cloud.google.com/sql/docs/postgres/iam-authentication), [GCS roles](https://docs.cloud.google.com/storage/docs/access-control/iam-roles), [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc). The selected scope and grants are proposals; real required API calls must be measured, with no broad-role escalation to make a test pass.

## Operator separation — all people TBD

- Owner/billing approver accepts exact window/tax/budget and separate billing linkage; Billing Account User/project billing assignment only as required, not runtime permissions. No one automatically gains billing admin from this review.
- Provisioning operator has temporary reviewed SQL/bucket/Redis/network create/configure authority on the candidate project, removed after approved tasks. Cloud SQL Admin/Redis Admin/Storage Admin are broad operational roles and must not be given to runtime; prefer custom resource-scoped duties where practical.
- Release operator needs resource-scoped Run deployment, image access and Service Account User on the selected runtime identity. These rights allow code to act as the SA, so they remain privileged with digest/environment review and no self-approved access expansion.
- Test operator gets Run Invoker only on this service plus enumerated synthetic Firebase users. No internal link-provisioning or infrastructure change authority.
- Identity administrator/provisioning approver separately controls exact synthetic UID creation and atomic audited internal linking. No automatic provision/merge by email or imported development account.
- DBA/schema administrator/migration principal owns schema operations; runtime never owns schema. Backup/restore operator can restore only approved new namespaces. Read-only security/billing reviewer is independent from mutation roles.

No actual human email/group, SA unique numeric ID, role binding or current IAM policy was looked up. Those missing names/IDs are approval blockers, not placeholders to fill automatically from local credentials.

## Shutdown and removal — no action executed

At approved deadline/threshold, named operator stops admission by removing only approved staging invokers or applying reviewed maintenance traffic control, captures sanitized test evidence and verifies no requests/jobs remain. Run min0 is not shutdown of SQL/Redis. Disable new staged access; do not alter local normal/fresh launchers or originals.

Record actual billed SKUs/resources/volumes. After a coherent synthetic backup/restore checkpoint is verified, separately approve SQL compute stop; disks/backups/PITR/retained IPs may still cost. Redis cannot be paused: removing/deleting it is a distinct approved resource/retention decision; do not reset counters and resume as fresh allowance. Preserve recovery epoch/evidence.

Objects/versions/soft-delete, backups, log retention, image layers and enabled/disabled secret versions survive traffic stop. Prefer revoking access while the owner reviews retention. Actual cloud-only removal must enumerate exact resource IDs, legal/evidence retention, restore consequences, dependencies, operator and expected remaining charges. Obtain affirmative deletion approval before removing new resources; never broad-wildcard cleanup. Release only new network allocations/roles after dependencies are removed and audit evidence retained. No billing detachment as an automatic cost brake; it can break recovery/services.

The auth-only and editing trials share this topology because current startup protections cannot be bypassed. Auth-only limits test operations/data; it does not remove required private/durable services from admission. Full editing still needs code, migrations, privacy, grant and recovery qualification before these resources can be used.
