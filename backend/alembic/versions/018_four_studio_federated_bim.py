"""Four-studio federated BIM working models, revalidation, leases, presence & studio_id scoping."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.db.models import (
    ModelElementLease,
    StudioPresence,
    StudioPublishHistory,
    StudioRevalidationRun,
    StudioWorkingModel,
)

revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def _col_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {col["name"] for col in inspector.get_columns(table_name)}


def _uq_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {uq["name"] for uq in inspector.get_unique_constraints(table_name) if uq.get("name")}


def _idx_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    return {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade():
    bind = op.get_bind()

    # 1. Create the 5 new four-studio collaboration tables
    for model in (
        StudioWorkingModel,
        StudioPublishHistory,
        StudioRevalidationRun,
        ModelElementLease,
        StudioPresence,
    ):
        model.__table__.create(bind, checkfirst=True)

    inspector = sa.inspect(bind)

    # 2. Additive studio_id scoping on cad_document_blobs
    if inspector.has_table("cad_document_blobs"):
        cols = _col_names(inspector, "cad_document_blobs")
        if "studio_id" not in cols:
            op.add_column(
                "cad_document_blobs",
                sa.Column("studio_id", sa.String(32), nullable=False, server_default="architecture"),
            )
        idxs = _idx_names(inspector, "cad_document_blobs")
        if "ix_cad_document_blobs_studio_id" not in idxs:
            op.create_index("ix_cad_document_blobs_studio_id", "cad_document_blobs", ["studio_id"], unique=False)

    # 3. Additive studio_id & UQ updates on cad_command_journal
    if inspector.has_table("cad_command_journal"):
        cols = _col_names(inspector, "cad_command_journal")
        uqs = _uq_names(inspector, "cad_command_journal")
        with op.batch_alter_table("cad_command_journal") as batch_op:
            if "studio_id" not in cols:
                batch_op.add_column(
                    sa.Column("studio_id", sa.String(32), nullable=False, server_default="architecture")
                )
            if "uq_cad_journal_seq" in uqs:
                batch_op.drop_constraint("uq_cad_journal_seq", type_="unique")
            if "uq_cad_journal_idempotency" in uqs:
                batch_op.drop_constraint("uq_cad_journal_idempotency", type_="unique")
            if "uq_cad_journal_studio_seq" not in uqs:
                batch_op.create_unique_constraint(
                    "uq_cad_journal_studio_seq", ["project_id", "studio_id", "journal_seq"]
                )
            if "uq_cad_journal_studio_idempotency" not in uqs:
                batch_op.create_unique_constraint(
                    "uq_cad_journal_studio_idempotency", ["project_id", "studio_id", "actor_id", "command_id"]
                )
        inspector = sa.inspect(bind)
        idxs = _idx_names(inspector, "cad_command_journal")
        if "ix_cad_command_journal_studio_id" not in idxs:
            op.create_index("ix_cad_command_journal_studio_id", "cad_command_journal", ["studio_id"], unique=False)

    # 4. Backfill NULL -> 'architecture' and tighten cad_entity_locks
    if inspector.has_table("cad_entity_locks"):
        cols = _col_names(inspector, "cad_entity_locks")
        uqs = _uq_names(inspector, "cad_entity_locks")
        if "studio_id" in cols:
            bind.execute(sa.text("UPDATE cad_entity_locks SET studio_id = 'architecture' WHERE studio_id IS NULL"))
        with op.batch_alter_table("cad_entity_locks") as batch_op:
            if "studio_id" not in cols:
                batch_op.add_column(
                    sa.Column("studio_id", sa.String(32), nullable=False, server_default="architecture")
                )
            else:
                batch_op.alter_column(
                    "studio_id",
                    existing_type=sa.String(32),
                    type_=sa.String(32),
                    nullable=False,
                    existing_nullable=True,
                    server_default="architecture",
                )
            if "uq_cad_entity_lock_target" in uqs:
                batch_op.drop_constraint("uq_cad_entity_lock_target", type_="unique")
            if "uq_cad_entity_lock_studio_target" not in uqs:
                batch_op.create_unique_constraint(
                    "uq_cad_entity_lock_studio_target",
                    ["project_id", "studio_id", "target_kind", "target_id"],
                )

    # 5. Additive studio_id & UQ update on cad_external_refs
    if inspector.has_table("cad_external_refs"):
        cols = _col_names(inspector, "cad_external_refs")
        uqs = _uq_names(inspector, "cad_external_refs")
        with op.batch_alter_table("cad_external_refs") as batch_op:
            if "studio_id" not in cols:
                batch_op.add_column(
                    sa.Column("studio_id", sa.String(32), nullable=False, server_default="architecture")
                )
            if "uq_cad_xref_id" in uqs:
                batch_op.drop_constraint("uq_cad_xref_id", type_="unique")
            if "uq_cad_xref_studio_id" not in uqs:
                batch_op.create_unique_constraint(
                    "uq_cad_xref_studio_id", ["project_id", "studio_id", "xref_id"]
                )

    # 6. Additive studio_id on cad_sheet_publications
    if inspector.has_table("cad_sheet_publications"):
        cols = _col_names(inspector, "cad_sheet_publications")
        if "studio_id" not in cols:
            op.add_column(
                "cad_sheet_publications",
                sa.Column("studio_id", sa.String(32), nullable=False, server_default="architecture"),
            )
        inspector = sa.inspect(bind)
        idxs = _idx_names(inspector, "cad_sheet_publications")
        if "ix_cad_sheet_publications_studio_id" not in idxs:
            op.create_index(
                "ix_cad_sheet_publications_studio_id", "cad_sheet_publications", ["studio_id"], unique=False
            )


def downgrade():
    raise RuntimeError("Retain four-studio federated BIM tables and studio_id scoping when downgrading.")
