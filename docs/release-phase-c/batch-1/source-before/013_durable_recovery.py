"""Durable recovery epochs and conservative assistant accounting. No data import."""
from alembic import op
from app.db.recovery_schema import tables
revision='013'
down_revision='012'
branch_labels=None
depends_on=None
def upgrade():
    for table in tables():table.create(bind=op.get_bind(),checkfirst=False)
def downgrade():
    raise RuntimeError('Recovery/accounting evidence requires separately reviewed retention; no automatic drop')
