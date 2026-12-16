"""Durable canonical generation requests and publication receipts."""

from alembic import op

from app.db.models import StructureGeneration

revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None


def upgrade():
    # The historical initial revision uses current metadata on fresh databases.
    StructureGeneration.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Retain generation and artifact receipts when downgrading the application.")
