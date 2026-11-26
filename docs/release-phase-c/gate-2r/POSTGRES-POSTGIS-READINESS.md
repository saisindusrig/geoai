# Gate 2R — PostgreSQL/PostGIS readiness

24 October 2026. **Fresh migration procedure prepared; no database migration or cloud connection performed.** Original databases were not queried or connected. No normal Alembic command was run.

## Existing code and new validation

The application uses SQLAlchemy 2.0.50, Alembic 1.18.4, installed psycopg2 and GeoAlchemy, with project/owner/revision guards in existing APIs and immutable engineering evidence guards in the Stage 1 schema. Identity resolution remains `services/identity_links.py`: exact issuer/verified UID, existing internal user, existing admin approver, matching approval audit, ACTIVE link and no email matching/provisioning. No ownership, user ID or historical schema was renamed.

New `backend/app/db/readiness.py` is a read-only PostgreSQL schema contract. It rejects SQLite, unexpected current_database, missing PostGIS, missing/outdated Alembic heads, absent application tables/columns, extra columns, mismatched type affinity/string length and weakened NOT NULL columns. Protected `core/infrastructure.py:database_status` uses it and reports MISMATCHED rather than repairing anything. Existing identity schema/uniqueness inspection remains required. All probe errors are fixed codes; no DSN/password is returned.

These checks are necessary, not complete SQL compatibility proof. They do not verify every server default, check/FK/index/exclusion constraint, PostGIS typmod/SRID, trigger body, function, grant or extension patch. Gate 2P's independent identity-schema/infrastructure qualification blocker remains. Actual runtime admission must prove those properties under the real PostgreSQL role; no matching Alembic string alone is sufficient.

## Reviewed source chain and blockers

[migration-source-manifest.json](migration-source-manifest.json): 11 source files form 001 → 011, each fingerprinted without importing application/settings or executing migration code. No file in that chain was modified. Revision 001 imports evolving `Base.metadata` and creates tables/extensions; it is not a frozen historical schema snapshot. Revisions 008/011 include immutable evidence/composition guard behavior and intentionally refuse destructive downgrade. The separate `auth_identity_links` MetaData is absent from Base/Alembic. An ordinary production Alembic entry currently imports protected Settings and is correctly blocked by infrastructure admission. Do not bypass that with ENVIRONMENT=development.

[identity-links.review.sql](identity-links.review.sql) is **nonexecuted review SQL**, not a registered revision, startup action or stamp. It prepares the required identity-link table with exact issuer/UID/user/audit uniqueness, FK references and ACTIVE/REVOKED state constraint. It inserts no user/link/audit rows and changes no existing database. Its separate ownership, role grants, transactional approval tool and schema-version bookkeeping must be reviewed before use. No new Alembic head is claimed.

## Fresh-only migration procedure — future approved operation

1. Owner approves a NEW instance/database/storage namespace, exact regional versions, private access, cost/time envelope, named DBA and recovery operator. No restore/import of development users/projects/CAD/results/history/ledger. Default `geoai` and `.fresh-local/gate2k` are not migration targets.
2. Freeze the application/migration hashes and review a dedicated administrative migration entry that does not import the runtime engine/routes/settings. It must require explicit new DSN/database identity and refuse protected original paths/SQLite; code for this online entry is NOT implemented/authorized here. Test 001 determinism against frozen metadata and extension support before executing it. Do not weaken runtime admission to let Alembic run.
3. DBA prepares PostgreSQL 16 with actual supported PostGIS patch (Gate 2O noted Cloud SQL's table differed from old compose PostGIS 3.4), UTF-8, private TLS/IAM connection and separate roles. Install extension under the authorized administrative role. Review source SQL and transaction/autocommit boundaries; no normal startup create_all/auto-patch/seed.
4. On an empty isolated synthetic database only, execute the reviewed 001–011 sequence and separately reviewed identity-schema migration/provisioning transaction. A permanent identity revision or separate schema-version record must be approved before full admission. Never `stamp head` to conceal missing DDL. Capture actual SQL, constraint/trigger definitions, table counts and versions without secrets.
5. Verify **zero application users/projects/drawings/revisions/results/conversations/accounting**, zero private object data. Security/schema version metadata is allowed and counted separately. No default rates/templates/demo/admin seed. New synthetic users and a new approver require a later explicit provisioning gate.
6. Apply least-privilege grants and prove them under the actual runtime principal: allowed project edits and denied role/extension/schema creation, audit mutation, identity self-approval and access to original databases. Prove ownership, same-project revision references, immutable evidence and exact hashes. Column presence is not this proof.
7. Back up and restore only new synthetic data into another separately approved namespace; reconcile SQL and object-generation manifests. Measure RPO/RTO and trigger/grant persistence. Stop admission on failure. Never destructive downgrade or restore over original data. Retain sanitized evidence and require a new approval before cutover.

## Role separation

- Non-login schema owner controls DDL; approved extension administrator has only required extension authority.
- Migration principal gets temporary bounded DDL/private access; runtime never owns tables/schema and has no superuser/BYPASSRLS/CREATEROLE/CREATEDB/extension authority.
- Runtime CONNECT/schema USAGE + necessary tables/sequences DML; identity links SELECT only; audit access constrained by reviewed existing immutable-history rules. Runtime is not identity approver.
- Separate provisioning principal atomically writes a matching approval audit and link under an approved administrator; bootstrap/reauthentication and duplicate/concurrent approval need review. No login-time CREATE USER/link or email merge.
- Backup/restore operator and read-only reviewer separated from normal runtime and identity approval. Cloud SQL Client/Instance User IAM does not itself grant database privileges.

All grants, FK/trigger enforcement, migration execution, restore and managed database identity remain **NOT QUALIFIED**. Existing Gate 2P fail-closed startup remains in force.
