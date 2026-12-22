"""Additive universal CAD 2D kernel tables (blobs, command journal, locks, xrefs, publications)."""

from alembic import op

from app.db.models import (
    CadCommandJournal,
    CadDocumentBlob,
    CadEntityLock,
    CadExternalRef,
    CadSheetPublication,
)

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    for model in (
        CadDocumentBlob,
        CadCommandJournal,
        CadEntityLock,
        CadExternalRef,
        CadSheetPublication,
    ):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Retain universal CAD 2D kernel tables when downgrading.")
