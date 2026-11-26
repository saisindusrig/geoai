"""Durable recovery epochs and conservative assistant accounting. No data import."""
from alembic import op
import re
import sqlalchemy as sa
from app.db.recovery_schema import tables
revision='013'
down_revision='012'
branch_labels=None
depends_on=None
def _sql(value):
    return re.sub(r'[\s()"]', '', str(value)).lower()


def _validate_existing(bind, table):
    """001 historically creates current metadata; never replace its data.

    A name collision alone is not proof that an existing table is compatible.
    Reject schema drift inside the migration transaction rather than silently
    stamping a broken recovery/accounting schema as upgraded.
    """
    inspector = sa.inspect(bind)
    translated = bind.get_execution_options().get('schema_translate_map', {})
    schema = translated.get(table.schema, table.schema)
    if table.name not in inspector.get_table_names(schema=schema):
        raise RuntimeError('Recovery migration requires a table: ' + table.name)
    columns = {c['name']: c for c in inspector.get_columns(table.name, schema=schema)}
    if set(columns) != set(table.columns.keys()):
        raise RuntimeError('Recovery migration column mismatch: ' + table.name)
    for expected in table.columns:
        actual = columns[expected.name]
        # PostgreSQL reflects an unspecified FLOAT as DOUBLE PRECISION.
        observed = _sql(actual['type'].compile(dialect=bind.dialect)).replace('doubleprecision', 'float')
        wanted = _sql(expected.type.compile(dialect=bind.dialect)).replace('doubleprecision', 'float')
        if observed != wanted or actual['nullable'] != expected.nullable:
            raise RuntimeError('Recovery migration type/nullability mismatch: ' + table.name)
    if inspector.get_pk_constraint(table.name, schema=schema)['constrained_columns'] != [c.name for c in table.primary_key]:
        raise RuntimeError('Recovery migration primary-key mismatch: ' + table.name)
    actual_fks = {
        (tuple(f['constrained_columns']), f['referred_table'], tuple(f['referred_columns']),
         f.get('referred_schema') or bind.dialect.default_schema_name,
         f.get('options', {}).get('ondelete'), f.get('options', {}).get('onupdate'))
        for f in inspector.get_foreign_keys(table.name, schema=schema)
    }
    expected_fks = {
        (tuple(c.name for c in f.columns), f.elements[0].column.table.name,
         tuple(e.column.name for e in f.elements),
         translated.get(f.elements[0].column.table.schema, f.elements[0].column.table.schema) or bind.dialect.default_schema_name, f.ondelete, f.onupdate)
        for f in table.foreign_key_constraints
    }
    if actual_fks != expected_fks:
        raise RuntimeError('Recovery migration foreign-key mismatch: ' + table.name)
    actual_checks = {c['name']: _sql(c['sqltext']).replace('::numeric', '').replace('::bigint', '').replace('::integer', '')
                     for c in inspector.get_check_constraints(table.name, schema=schema)}
    for constraint in table.constraints:
        if isinstance(constraint, sa.CheckConstraint) and actual_checks.get(constraint.name) != _sql(constraint.sqltext):
            raise RuntimeError('Recovery migration check-constraint mismatch: ' + table.name)


def upgrade():
    bind = op.get_bind()
    for table in tables():
        table.create(bind=bind, checkfirst=True)
        _validate_existing(bind, table)
def downgrade():
    raise RuntimeError('Recovery/accounting evidence requires separately reviewed retention; no automatic drop')
