"""Additive BIM coordination tables (bim_coordination_issues, federated_models)."""

from alembic import op

from app.db.models import BimCoordinationIssue, FederatedModel

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    for model in (BimCoordinationIssue, FederatedModel):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError("Retain BIM coordination issues and federated models when downgrading.")
