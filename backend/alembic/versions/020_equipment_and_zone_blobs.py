"""Equipment datasheet records and per-zone occurrence blob storage."""

from __future__ import annotations

from alembic import op

from app.db.models import EquipmentDatasheetRecord, ModelZoneBlob

revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None

_NEW_MODELS_CREATE_ORDER = (
    EquipmentDatasheetRecord,
    ModelZoneBlob,
)


def upgrade():
    bind = op.get_bind()
    for model in _NEW_MODELS_CREATE_ORDER:
        model.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    for model in reversed(_NEW_MODELS_CREATE_ORDER):
        model.__table__.drop(bind=bind, checkfirst=True)
