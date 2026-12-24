"""Allowlisted official standards & reference source cache table."""

from __future__ import annotations

from alembic import op

from app.db.models import ReferenceSourceRecord

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None

_NEW_MODELS_CREATE_ORDER = (ReferenceSourceRecord,)


def upgrade():
    bind = op.get_bind()
    for model in _NEW_MODELS_CREATE_ORDER:
        model.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    for model in reversed(_NEW_MODELS_CREATE_ORDER):
        model.__table__.drop(bind=bind, checkfirst=True)
