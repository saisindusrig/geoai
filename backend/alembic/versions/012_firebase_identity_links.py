"""Install the existing audited UID association schema, without account data."""
from alembic import op
import sqlalchemy as sa

revision = '012'
down_revision = '011'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('auth_identity_links',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('issuer', sa.String(255), nullable=False),
        sa.Column('subject', sa.String(128), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('approved_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('audit_id', sa.Integer(), sa.ForeignKey('audit_logs.id'), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.UniqueConstraint('issuer', 'subject'),
        sa.UniqueConstraint('issuer', 'user_id'),
        sa.UniqueConstraint('audit_id'))


def downgrade():
    raise RuntimeError('Identity approval history must not be automatically dropped; use a separately reviewed recovery procedure.')
