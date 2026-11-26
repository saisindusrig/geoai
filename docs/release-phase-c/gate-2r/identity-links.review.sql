-- REVIEW ONLY: NOT EXECUTED. Apply only to a separately approved NEW PostgreSQL
-- database using the schema administrator after reviewed Alembic 001-011.
-- Not an Alembic stamp, not automatic startup DDL, no user/audit/link seed rows.
-- Existing original/development databases MUST NOT be targets.
CREATE TABLE auth_identity_links (
    id varchar(36) PRIMARY KEY,
    issuer varchar(255) NOT NULL,
    subject varchar(128) NOT NULL,
    user_id integer NOT NULL REFERENCES users(id),
    approved_by integer NOT NULL REFERENCES users(id),
    audit_id integer NOT NULL UNIQUE REFERENCES audit_logs(id),
    state varchar(16) NOT NULL CHECK (state IN ('ACTIVE', 'REVOKED')),
    UNIQUE (issuer, subject),
    UNIQUE (issuer, user_id)
);
-- Runtime: SELECT only on this table. Separate approved provisioning principal
-- atomically writes matching audit + link; role grants supplied by named DBA.
-- Never GRANT DELETE/UPDATE of audit history to runtime as an init workaround.
