"""Additive collaborative staged pipeline tables (members, heads, commands, events)."""

import sqlalchemy as sa
from alembic import op

from app.db.models import PipelineCommand, ProjectEvent, ProjectHead, ProjectMember

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None

ALL_STUDIOS = ["architecture", "structural", "mepf", "civil"]


def upgrade():
    bind = op.get_bind()
    for model in (ProjectMember, ProjectHead, PipelineCommand, ProjectEvent):
        model.__table__.create(bind, checkfirst=True)

    # Backfill existing project owners as explicit 'owner' members with all studios.
    projects = bind.execute(sa.text("SELECT id, user_id FROM projects WHERE user_id IS NOT NULL")).fetchall()
    for proj_id, owner_id in projects:
        exists = bind.execute(
            sa.text("SELECT 1 FROM project_members WHERE project_id = :pid AND user_id = :uid"),
            {"pid": proj_id, "uid": owner_id},
        ).fetchone()
        if not exists:
            bind.execute(
                ProjectMember.__table__.insert().values(
                    project_id=proj_id,
                    user_id=owner_id,
                    role="owner",
                    allowed_studios_json=ALL_STUDIOS,
                )
            )


def downgrade():
    raise RuntimeError("Retain collaborative pipeline history, members, and events when downgrading.")
