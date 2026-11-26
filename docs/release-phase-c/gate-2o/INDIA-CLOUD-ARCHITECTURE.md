# India cloud architecture — proposed, inactive

Research date: 24 October 2026. No account inventory, quota lookup or provisioning. Resource names are proposals, not evidence that they exist. Project candidate: `struvocivil-918c9`; existing Spark/provider status is owner-reported, not verified here.

## Minimal topology and availability

| Component | Proposed configuration | Official verification and unresolved requirement |
|---|---|---|
| Backend | `struvocivil-stg-api`, Cloud Run, Mumbai `asia-south1`, 1 CPU / 2 GiB, min 0 max 1, concurrency 4, 60-second request timeout; request-based billing | [Run locations](https://docs.cloud.google.com/run/docs/locations) lists Mumbai. Pin image digest, startup gates and request/upload bounds before deployment; max instances is not an absolute spending cap. |
| Identity | Dedicated `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com` | Managed service identity, no private key; exact expected principal and project, not discovery. See identity plan. |
| SQL | `struvocivil-stg-pg`, Enterprise dedicated 1 CPU/3.75 GiB, 20-GiB SSD, single zone, private IP, fresh database `struvocivil_stg` | [SQL regional availability](https://docs.cloud.google.com/sql/docs/postgres/region-availability-overview) includes Mumbai. [Extensions](https://docs.cloud.google.com/sql/docs/postgres/extensions) lists PostGIS 3.5.2 for PostgreSQL 16 at review; pin actual supported patch/extension. Repository compose's PostGIS 3.4 is not proof of compatibility. |
| Private files | Proposed globally unique bucket `struvocivil-918c9-stg-private-g2o`, Standard, regional `asia-south1` | [Storage locations](https://docs.cloud.google.com/storage/docs/locations) supports Mumbai. Availability/name not checked. No multi-region `ASIA` substitution. |
| Limiter | `struvocivil-stg-limits`, Standard Tier 1 GiB, Mumbai, TLS+AUTH, snapshots | [Redis regions](https://docs.cloud.google.com/memorystore/docs/redis/regions), [TLS](https://docs.cloud.google.com/memorystore/docs/redis/about-in-transit-encryption), [snapshots](https://docs.cloud.google.com/memorystore/docs/redis/about-rdb-snapshots). Validate exact version/capacity/features at approval; reject unsupported configuration rather than downgrade protection. |
| Image | Regional Artifact Registry `struvocivil-stg-images`, one reviewed image digest | Not a second project copy or new cloud build pipeline; build/upload requires later explicit approval. |
| Logs | New restricted regional log bucket `struvocivil-stg-audit`, Mumbai where supported, no request bodies/tokens | Review mandatory platform/global log locations independently; never promise universal Indian residency. |

The local Next.js website remains the test UI. A later reviewed operator-only proxy must carry platform invocation identity separately from Firebase identity; browser CORS is not Cloud Run admission. Until that proxy and an exact allowed localhost origin are approved, no browser live test is ready. One backend service does not secretly include a second paid frontend hosting service.

## Network plan

Use a new VPC `struvocivil-stg-vpc`, Mumbai subnet `struvocivil-stg-run` (proposed `10.84.0.0/24`, overlap review required), Private Service Access allocation (proposed `10.85.0.0/20`, review required), private Cloud SQL and private Redis. [Cloud SQL private IP](https://docs.cloud.google.com/sql/docs/postgres/configure-private-ip) requires the supported VPC/service networking setup. Direct VPC egress avoids an always-on connector VM charge; use private-ranges-only routing, Private Google Access and resource-specific firewall destinations. [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc), [network guidance](https://docs.cloud.google.com/run/docs/configuring/networking-best-practices).

Cloud Run still needs controlled outbound access to Firebase/Google verification and certificates. Private-ranges-only routing does not enforce a domain allowlist or route public egress through a security appliance. No Cloud NAT is budgeted in the baseline. If policy requires all outbound traffic through the VPC with inspected/allowlisted destinations, approve and price NAT/proxy/network changes separately; do not claim an unimplemented egress restriction. SQL and Redis receive no public listener. Operator SQL restore access needs a qualified private network path, not a public-IP exception.

Require IAM invocation: no `allUsers`/`allAuthenticatedUsers` bindings. External endpoint with IAM protection is a proposed access mode for approved local operators; it is not internal-ingress-only. Only a reviewed private connectivity alternative could justify internal-only ingress. Use HTTPS and `X-Serverless-Authorization` for Cloud Run's Google invocation token, retaining `Authorization` for the Firebase ID token. [Run authentication headers](https://docs.cloud.google.com/run/docs/authenticating/service-to-service). Exact proxy identity, allowed origins, trusted forwarded headers and token redaction require acceptance testing.

## Durability, reliability and intentional limitations

Single-zone SQL is a restricted staging cost decision, not production HA. Require automated backups, PITR and tested recovery before retaining meaningful synthetic evidence. If RPO/RTO cannot be met, reject this size/topology and price regional HA. Redis Standard replication and snapshots reduce outages but snapshots can lose accepted counters. Fail closed on outage; do not treat an empty/recovered store as a clean allowance. Before staging, qualify a durable SQL recovery marker/epoch and operator-controlled quarantine for the longest protected window (or durable counter reconstruction). This control is proposed, not implemented. Exact-money reservations must ultimately be transactional in durable SQL, never Redis snapshots alone. [Redis persistence limitations](https://docs.cloud.google.com/memorystore/docs/redis/about-rdb-snapshots).

Do not place SQLite assistant ledgers, JSONL history or private files on Cloud Run's ephemeral filesystem. Keep AI and numerical jobs unavailable. Durable task/history design, GCS keyless adapter and fresh-only startup admission must be implemented/reviewed in a future authorized change. Editing, revision and source-protection APIs remain the existing code path, not new numerical methods. Empty staging contains no saved results to visualize.

## Admission and staged qualification

1. Review a fresh entry point before imports: immutable project/principal settings, explicit new DSN/storage, no dotenv fallback, no SQLite, no seeding, no legacy auth, no original host mounts.
2. Qualify migrations, isolated roles, private objects, recovery and limiter outage behavior under synthetic data only.
3. Qualify managed identity and ADC in a pinned managed workload. Local ADC remains blocked.
4. Only separately approved synthetic Firebase accounts and live F01–F07 can qualify identity/ownership. No successful mock is a substitute.
5. Verify localhost proxy, exact origins, HTTPS headers, upload limits, account-switch cache clearing and editor Apply/Save/undo under new accounts. No solver or AI activation.

Alternative decisions: shared-core SQL lacks equivalent guarantees; Basic Redis has no cross-zone failover; self-managed VMs add operator burden; SQL-only limiting is a potential cheaper future implementation but does not currently reuse a qualified limiter. The proposed managed topology is the lowest-cost recommendation within these stated reuse/recovery constraints, not a claim of global market optimality. Omit HA, external load balancer, NAT and optional build service only with the explicit limitations above.
