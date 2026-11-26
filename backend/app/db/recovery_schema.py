"""Session-neutral SQL recovery/accounting declarations; no engine or seeding."""
import sqlalchemy as sa

def tables(metadata=None,schema=None):
    m=metadata if metadata is not None else sa.MetaData()
    admission=sa.Table('redis_recovery_admissions',m,
        sa.Column('namespace',sa.String(64),primary_key=True),sa.Column('epoch',sa.String(64),nullable=False),
        sa.Column('redis_run_id',sa.String(40),nullable=False),sa.Column('status',sa.String(16),nullable=False),
        sa.Column('not_before',sa.Float,nullable=False),sa.Column('expires_at',sa.Float,nullable=False),
        sa.Column('version',sa.Integer,nullable=False),sa.Column('evidence_sha256',sa.String(64),nullable=False),schema=schema)
    events=sa.Table('redis_recovery_events',m,
        sa.Column('id',sa.String(36),primary_key=True),sa.Column('namespace',sa.String(64),nullable=False),
        sa.Column('epoch',sa.String(64),nullable=False),sa.Column('action',sa.String(32),nullable=False),
        sa.Column('actor',sa.String(128),nullable=False),sa.Column('evidence_sha256',sa.String(64),nullable=False),
        sa.Column('created',sa.Float,nullable=False),
        sa.ForeignKeyConstraint(['namespace'],[(schema+'.' if schema else '')+'redis_recovery_admissions.namespace']),schema=schema)
    tasks=sa.Table('assistant_sql_tasks',m,
        sa.Column('namespace',sa.String(64),primary_key=True),sa.Column('id',sa.String(128),primary_key=True),
        sa.Column('owner',sa.Integer,nullable=False),sa.Column('scope',sa.Integer,nullable=False),
        sa.Column('started',sa.Float,nullable=False),sa.Column('status',sa.String(24),nullable=False),
        sa.Column('model',sa.String(128),nullable=False),sa.Column('reserved',sa.Numeric(24,12),nullable=False),
        sa.Column('tokens',sa.BigInteger,nullable=False),sa.Column('payload',sa.JSON,nullable=False),
        sa.CheckConstraint('reserved >= 0 AND tokens >= 0',name='ck_assistant_sql_nonnegative'),schema=schema)
    settlements=sa.Table('assistant_sql_settlements',m,
        sa.Column('namespace',sa.String(64),primary_key=True),sa.Column('task_id',sa.String(128),primary_key=True),
        sa.Column('request_index',sa.Integer,primary_key=True),sa.Column('state',sa.String(32),nullable=False),
        sa.Column('accounted_usd',sa.Numeric(24,12),nullable=False),sa.Column('accounted_tokens',sa.BigInteger,nullable=False),
        sa.Column('created',sa.Float,nullable=False),
        sa.ForeignKeyConstraint(['namespace','task_id'],[(schema+'.' if schema else '')+'assistant_sql_tasks.namespace',(schema+'.' if schema else '')+'assistant_sql_tasks.id']),schema=schema)
    return admission,events,tasks,settlements
