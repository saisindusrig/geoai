# Gate 2T — IAM and Mumbai availability

24 October 2026. **Verified** below means either a specified live Console observation or an explicitly labeled official-document fact. Documentation is never evidence of this project's configured resources, grants, quota or admission.

## Observed IAM and managed identity

**Verified (E04/E05):** the default IAM view shows a human Owner and the enabled account `firebase-adminsdk-fbsvc@struvocivil-918c9.iam.gserviceaccount.com`. The latter visibly holds:
- Firebase Admin SDK Administrator Service Agent
- Firebase Authentication Admin
- Service Account Token Creator

**Verified, bounded inventory:** the proposed `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com` does not appear in the visible unfiltered service-account list. The only shown account's inventory indicates No keys. No keys/credential contents were examined. **Not verified:** hidden Google-provided grants, inherited/resource-level/conditional grants, deny policies, account attachments and historic credentials. No claim that the displayed Owner session is a least-privilege operator.

**Blocked:** managed-keyless qualification. The dedicated identity has not been shown to exist or be attached to an approved Mumbai workload. The broad existing Firebase account is not a safe substitute. Gate 2Q runtime checks and independent startup blockers remain intact; no backend/ADC flag changed.

## Proposed minimum deployment permissions — NOT granted

Reuse [Gate 2S inventory](../gate-2s/INFRASTRUCTURE-IAM-INVENTORY.md). **Not verified** means these proposed grants and application behavior have not been tested against real resources.

| Role/principal | Proposed scope | Status / limits |
|---|---|---|
| Dedicated runtime identity | Custom Firebase permission firebaseauth.users.get for revoked/disabled-account lookup; exact approved project/SA subject | **Not verified** custom-role suitability and real SDK acceptance. No Firebase Auth Admin, user creation/linking, Token Creator, Owner or Editor for runtime. [Permission reference](https://docs.cloud.google.com/iam/docs/roles-permissions/firebaseauth). |
| Runtime SQL IAM | Cloud SQL Client and Instance User for approved connector/IAM DB login; only new instance where supported | **Not verified** connector path. DB-level CONNECT/USAGE/table/sequence permissions separate; no DDL/ownership/BYPASSRLS, identity links SELECT only. |
| Runtime private files | New bucket metadata get and prefix-bound object get/create custom grants; no list/delete/public IAM | **Not verified** condition and SDK compatibility; no broader grant to overcome a failure. |
| Runtime secret access | Secret Accessor only on proposed Redis secret | **Not verified** delivery path. No downloaded SA JSON or local Owner ADC. |
| Runtime limiter | New private TLS/AUTH endpoint and reviewed namespaced command authority | **Not verified** product ACL/durability compatibility. Standard Redis regional availability does not qualify its command isolation, recovery epoch or distributed AI budget. |
| Release operator | Reviewed Run deploy / image access, actAs only chosen SA; digest/environment approval | **Not verified** named operator and exact conditions. Privileged deployment access, distinct from runtime. |
| Test operator | Run Invoker only selected service; synthetic identities separately approved | **Not verified** dual platform/Firebase token proxy; no public invocation or automatic account provisioning. |
| Provisioning / DBA / identity approver / billing owner | Separate short-lived approved duties | **Not verified** named people, migration grants, transactional link process and recovery operator; no permissions granted here. |

## Regional availability — official public evidence only

| Service | Status | Official evidence / project-specific limit |
|---|---|---|
| Cloud Run service | **Verified — documentation** Mumbai asia-south1, Tier 1 | [Run locations](https://docs.cloud.google.com/run/docs/locations). Project Services list empty; quotas/capacity/private invocation and image not qualified. No GPU needed. |
| SQL PostgreSQL | **Verified — documentation** Mumbai | [SQL locations](https://docs.cloud.google.com/sql/docs/postgres/locations). Project inventory blocked by billing; exact machine/edition/quota not verified. |
| PostGIS extension | **Verified — documentation** support; current table lists PostgreSQL16/PostGIS3.5.2 | [Extensions](https://docs.cloud.google.com/sql/docs/postgres/extensions). No database connected or extension installed; exact deployed patch/migration remains unverified. Recheck supported versions before provisioning. |
| Cloud Storage regional Standard | **Verified — documentation** asia-south1 Mumbai | [Bucket locations](https://docs.cloud.google.com/storage/docs/locations). Current visible bucket list empty; future bucket name availability, UBLA/PAP and IAM not proven. |
| Memorystore for Redis | **Verified — documentation** Mumbai, zones a/b/c | [Redis regions](https://docs.cloud.google.com/memorystore/docs/redis/regions). Project inventory billing-blocked; this is not Redis Cluster pricing or approved alternate limiter. |
| Artifact Registry | **Verified — documentation** Mumbai | [Registry locations](https://docs.cloud.google.com/artifact-registry/docs/repositories/repo-locations). Project UI asks to enable API; actual repositories unverified. |
| Regional Cloud Logging | **Verified — documentation** Mumbai available | [Logging locations](https://docs.cloud.google.com/logging/docs/region-support). **Verified Console:** existing default/required buckets are global, not Mumbai. No migration or routing change authorized. |
| Monitoring | **Verified — documentation** global product | [Logging regionality limitations](https://docs.cloud.google.com/logging/docs/region-support). Metric storage location is unspecified; no all-India guarantee. Console overview accessible; alert coverage unverified. |
| Private networking | **Verified — documentation** Run Direct VPC can avoid a connector | [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc). VPC global/subnet regional design remains proposed. Project networks could not load; ranges, PSA, permissions, quota and private admin path unverified. No NAT/connector/resource assumed present. |

**Not verified:** project-specific regional restrictions, organization policy, quota, service capacity, terms acceptance, private routing, encryption/access enforcement, backup location and real recovery. No creation form was used to probe eligibility.

**Verified Console + documentation concern:** Gemini for Google Cloud / Gemini Cloud Assist APIs appear enabled (E12). [Logging regionality guidance](https://docs.cloud.google.com/logging/docs/region-support) cautions that Gemini Cloud Assist data can be processed globally. No chat/AI/API-key feature was used, and no API disabled. Owner must separately review its suitability before any India-residency assertion or staging data use.

All proposed resource names/regions, immutable identity binding, in-memory browser sessions, audited UID linking and cross-user checks remain required. No actual Firebase provider/user/security configuration was altered or requalified.
