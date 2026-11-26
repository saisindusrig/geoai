# Fresh database and private storage plan

24 October 2026. No migration, cloud connection, original SQL query or object transfer. Gate 2K stores remain local empty evidence; they are not a PostgreSQL deployment artifact.

## New-data boundary

Proposed new Cloud SQL instance `struvocivil-stg-pg`, database `struvocivil_stg`, schema `public` (or reviewed application schema); new bucket `struvocivil-918c9-stg-private-g2o`, object prefix `staging/`; both Mumbai. Reject all historical database names/DSNs, old buckets, host mounts, original CAD/artifact roots and root/backend dotenv discovery before application imports. OS/image/network IAM must deny old-data access independently of string checks. Do not package `.fresh-local`, development databases, storage, credentials, assistant sidecars or security archives into the container image. Review explicit build-context allowlist; preserve original files in place.

Initial baseline: zero application users/projects/drawings/revisions/results/conversations/AI transactions; zero private CAD/drawing/results files. Approved schema versions, control metadata and empty ledger structures are allowed, not demonstration data. A later synthetic-user gate permits exactly enumerated NEW users plus an audited bootstrap approver, not an import of development accounts. All counts before and after must distinguish schema/security metadata from actual application records.

## PostgreSQL/PostGIS and migrations

Use dedicated Enterprise PostgreSQL 16 with reviewed current supported patch; public [extension table](https://docs.cloud.google.com/sql/docs/postgres/extensions) lists PostGIS 3.5.2 for PG16, whereas compose used 3.4. Freeze actual versions after region selection and validate coordinate SRID/units, GEOS/PROJ behavior, spatial indices, geometry validity and application SQL. An installed driver and ORM model are not real PostgreSQL compatibility evidence.

Gate 2N checked Alembic revisions 001–011 form one source chain, head 011. Initial migration uses evolving Base metadata; identity links use a separate MetaData and are absent from that chain. Before creating cloud schema, review initial migration determinism and a new exact identity-link migration, immutable evidence/audit protections and relationship triggers. Do not fix originals by auto-create, `stamp`, SQLite fallback, patched tables or demo seeding. Run migrations first in a newly isolated synthetic database under a separate migration role, with reviewed SQL and rollback/restore procedure.

Roles: database owner (non-runtime), approved extension administrator, migration role (bounded schema DDL), application runtime (CONNECT/USAGE and required DML/sequences only), link-approval operator (audited transaction), backup/restore operator and read-only reviewer. Runtime must not own tables, bypass row/evidence guards, create roles/extensions or connect to historical databases. Prove grants with allowed edit and denied DDL/unauthorized cross-owner SQL/API operations; ORM ownership checks alone are insufficient. [SQL roles](https://docs.cloud.google.com/sql/docs/postgres/users), [PostGIS](https://docs.cloud.google.com/sql/docs/postgres/extensions).

## Identity-link transaction

Reuse `backend/app/services/identity_links.py`. Unique issuer/subject and issuer/internal-user constraints; ACTIVE state; exact new internal user; separate existing approved admin; `auth.firebase.link_approved` audit entity and metadata (issuer, SHA-256 subject, internal user ID, approver). Insert link + audit transaction atomically, reject conflicts/duplicates and unauthorized approvers; no browser-provided internal ID and no email matching. Define secure approver bootstrap outside login with owner approval and separate audit review. Rollback deactivates a new link with an additional audit event, not deletion of the original audit. Runtime may read links but cannot self-approve. Test concurrent approval/collision/rollback and real DB constraints.

## Private objects

Choose native keyless GCS access in a separately authorized implementation. Existing `backend/app/services/storage.py` is S3-compatible explicit-key/local storage, not a qualified GCS path. Do not use downloaded HMAC/SA keys to avoid that work. Require [uniform bucket-level access](https://docs.cloud.google.com/storage/docs/uniform-bucket-level-access), [public access prevention](https://docs.cloud.google.com/storage/docs/public-access-prevention), no public ACL, bucket-scoped runtime grants, encrypted transport and reviewed server-side encryption. CMEK adds key management/cost and is not implicitly authorized.

Application checks exact owner/project/revision/result identity before upload/download, assigns server-side object keys, bounds file size/type/parser resources and excludes executable/public HTML paths. Never trust client-supplied bucket/object identity. New files must retain source hashes, exact saved revisions and immutable result evidence; object generations/checksums plus SQL SHA-256 enable restore verification. Storage CRC alone is not the application's document-hash proof. Stage and finalize writes with an idempotent transaction/outbox design so a DB failure cannot publish an unauthorized orphan. New implementation and rollback require review.

Prefer backend-authorized streaming for restricted staging until keyless signed-URL permissions/lifetime are reviewed. The current seven-day S3 presigned URL is not acceptable evidence of prompt account revocation; if short URLs are later approved, document bearer exposure and exact expiry. Runtime gets no bucket IAM/lifecycle admin or unrestricted object deletion. Proposed versioning/soft-delete retention protects synthetic evidence but increases costs; final retention approved before creation.

## Other durable stores and limits

All project/assistant SQL rows must use the new SQL database. Existing assistant task/accounting SQLite and `.workspace.jsonl` cannot persist on Run disk or be copied from local stores. Keep inference disabled and paid AI routes denied. Before enabling those UI history workflows, separately design reviewed durable history storage retaining tool confirmations/approval states and transactional exact-money reservations. Empty ledger is not permission to lose reservations on restart. No worker/solver process or automatic job retry is proposed.

Reuse the existing shared Redis limiter with a NEW namespace, TLS certificate verification, AUTH delivery through an approved managed secret boundary and denial on outage. [Redis TLS](https://docs.cloud.google.com/memorystore/docs/redis/about-in-transit-encryption). Standard replication/RDB are not zero-loss accounting. A fresh empty Redis after failover/recreation must remain unavailable until durable recovery marker and longest-window quarantine/reconstruction are qualified. No silent in-memory fallback or permanent account lockout. Redis AUTH is a service-generated secret, not a downloadable SA key; later secret delivery requires separate approval and must not appear in reports.

## Backups and recovery qualification

Proposed daily automated SQL backup, PITR with reviewed retention, 7 daily recovery points, explicitly selected Mumbai backup location (not default unspecified multi-region). Provisional RPO <=15m/RTO <=4h for staging; prove both with measured synthetic restore, not configuration. [SQL backup locations](https://docs.cloud.google.com/sql/docs/postgres/backup-recovery/backups), [PITR](https://docs.cloud.google.com/sql/docs/postgres/backup-recovery/pitr).

Build synthetic evidence: users A/B with exact approved links, one project each, one small CAD fixture, one conceptual saved revision and labeled fixture result (no solver), hashes and authorization/audit manifest. Exercise normal editor transactions, then back up and restore into a NEW separately approved database/bucket namespace. Verify row counts, ownership, source SHA-256, revision/result hashes, immutable triggers/audit chain, revoked-user denial, project/file/history isolation and orphan handling. Record elapsed time/recovery point and failed-restore denial. Reconcile SQL snapshot and object generations at one recovery boundary; independent successful restores are not proof of coherent recovery.

No original engineering artifact may enter backup test inputs. Later teardown must separately approve exact synthetic resources and retention; do not erase evidence to make counts clean. No backup/restore run occurred here. Cloud durability, least privilege and recovery remain release blockers.
