"""Unified pre-project conversations, assistant draft sessions, durable artifact outbox & DB license registry."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.db.models import (
    STAGE1_TABLES,
    ArtifactPublicationJob,
    AssistantAcceptanceReceipt,
    AssistantDraftBlob,
    AssistantDraftSession,
    AssistantDraftVersion,
    AssistantReviewPackage,
    AssistantSpendReservation,
    LicensedCredentialAuditEvent,
    LicensedEngineerCredential,
    PreProjectConversation,
    PreProjectMessage,
    ProjectCreationReceipt,
)
from app.db.stage1_schema_v1 import install_guards

revision = "019"
down_revision = "018"
branch_labels = None
depends_on = None

_NEW_MODELS_CREATE_ORDER = (
    PreProjectConversation,
    PreProjectMessage,
    ProjectCreationReceipt,
    LicensedEngineerCredential,
    LicensedCredentialAuditEvent,
    AssistantSpendReservation,
    AssistantDraftSession,
    AssistantDraftBlob,
    AssistantDraftVersion,
    AssistantReviewPackage,
    AssistantAcceptanceReceipt,
    ArtifactPublicationJob,
)


def _replace_memory_state_check(bind, checks: list[dict], new_expr: str) -> None:
    status_ck = next((c for c in checks if "PROPOSED" in (c.get("sqltext") or "")), None)
    if bind.dialect.name == "postgresql":
        if status_ck and status_ck.get("name"):
            quoted = str(status_ck["name"]).replace('"', '""')
            bind.exec_driver_sql(
                f'ALTER TABLE project_memory_states DROP CONSTRAINT IF EXISTS "{quoted}"'
            )
        bind.exec_driver_sql(
            "ALTER TABLE project_memory_states DROP CONSTRAINT IF EXISTS ck_project_memory_states_0"
        )
        bind.exec_driver_sql(
            f"ALTER TABLE project_memory_states ADD CONSTRAINT ck_project_memory_states_0 CHECK ({new_expr})"
        )
        return

    triggers = []
    if bind.dialect.name == "sqlite":
        raw = bind.connection.driver_connection
        if not raw.in_transaction:
            bind.exec_driver_sql("BEGIN IMMEDIATE")
        triggers = bind.exec_driver_sql(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND sql LIKE '%project_memory_states%'"
        ).all()
        for name, _ in triggers:
            quoted = name.replace('"', '""')
            bind.exec_driver_sql(f'DROP TRIGGER "{quoted}"')

    with op.batch_alter_table("project_memory_states") as batch_op:
        if status_ck and status_ck.get("name"):
            batch_op.drop_constraint(status_ck["name"], type_="check")
        batch_op.create_check_constraint("ck_project_memory_states_0", new_expr)

    for _, sql_txt in triggers:
        bind.exec_driver_sql(sql_txt)
    install_guards(bind, STAGE1_TABLES)


def upgrade():
    bind = op.get_bind()

    for model in _NEW_MODELS_CREATE_ORDER:
        model.__table__.create(bind=bind, checkfirst=True)

    inspector = sa.inspect(bind)
    if inspector.has_table("project_memory_states"):
        checks = inspector.get_check_constraints("project_memory_states")
        if not any("RETRACTED" in (c.get("sqltext") or "") for c in checks):
            _replace_memory_state_check(
                bind,
                checks,
                "status IN ('PROPOSED','ACCEPTED','REJECTED','SUPERSEDED','RETRACTED')",
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("project_memory_states"):
        retracted_count = bind.execute(
            sa.text("SELECT count(*) FROM project_memory_states WHERE status = 'RETRACTED'")
        ).scalar_one()
        if int(retracted_count or 0) > 0:
            raise RuntimeError(
                "Cannot downgrade 019 -> 018 while retracted project_memory_states rows exist."
            )

    for model in reversed(_NEW_MODELS_CREATE_ORDER):
        model.__table__.drop(bind=bind, checkfirst=True)

    inspector = sa.inspect(bind)
    if inspector.has_table("project_memory_states"):
        checks = inspector.get_check_constraints("project_memory_states")
        if any("RETRACTED" in (c.get("sqltext") or "") for c in checks):
            _replace_memory_state_check(
                bind,
                checks,
                "status IN ('PROPOSED','ACCEPTED','REJECTED','SUPERSEDED')",
            )
