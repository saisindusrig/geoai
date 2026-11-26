"""Read-only production schema contract; no engine/settings/model imports."""
import sqlalchemy as sa
from geoalchemy2 import Geometry
from app.db.stage1_schema_v1 import CanonicalGeometry


def column_type_matches(expected, actual):
    """Recognize the frozen PostGIS declaration after PostgreSQL reflection.

    CanonicalGeometry is a UserDefinedType in the migration metadata, while
    PostgreSQL reflects the same column as GeoAlchemy Geometry. Check the
    spatial contract explicitly rather than comparing those Python classes.
    """
    if isinstance(expected, CanonicalGeometry):
        return (isinstance(actual, Geometry)
                and actual.geometry_type.upper() == 'GEOMETRY'
                and actual.srid == 4326 and actual.dimension == 2)
    if isinstance(expected, Geometry):
        # GeoAlchemy reflection represents PostGIS's unspecified SRID (0) as
        # -1. Both mean unknown; never equate either with a known CRS.
        same_srid = (expected.srid == actual.srid or
                     expected.srid in (0, -1) and actual.srid in (0, -1)) if isinstance(actual, Geometry) else False
        return (isinstance(actual, Geometry)
                and expected.geometry_type.upper() == actual.geometry_type.upper()
                and same_srid
                and expected.dimension == actual.dimension)
    return (expected._type_affinity is actual._type_affinity
            and (getattr(expected, 'length', None) is None
                 or expected.length == getattr(actual, 'length', None)))


def relational_contract_errors(inspector, table):
    """Compare declared relational guarantees, never repair a live schema.

    Column compatibility alone cannot prove ownership/link integrity. Constraint
    names are intentionally ignored; ordered FK columns and referenced schema,
    delete/update semantics and deferred enforcement are part of the contract.
    Surplus constraints still require a separate migration review.
    """
    errors = []
    expected_pk = tuple(c.name for c in table.primary_key.columns)
    if tuple(inspector.get_pk_constraint(table.name).get('constrained_columns') or ()) != expected_pk:
        errors.append('APPLICATION_PRIMARY_KEY_MISMATCH')
    actual_unique = {frozenset(c['column_names']) for c in inspector.get_unique_constraints(table.name)}
    expected_unique = {frozenset(c.columns.keys()) for c in table.constraints
                       if isinstance(c, sa.UniqueConstraint)}
    # Column(unique=True, index=True) is a unique Index, not a UniqueConstraint.
    expected_unique.update(frozenset(c.name for c in index.expressions)
                           for index in table.indexes if index.unique
                           and all(isinstance(c, sa.Column) for c in index.expressions)
                           and index.dialect_options['postgresql'].get('where') is None)
    for index in inspector.get_indexes(table.name):
        columns = index.get('column_names') or []
        if (index.get('unique') is True and columns and all(isinstance(c, str) for c in columns)
                and not index.get('expressions')
                and (index.get('dialect_options') or {}).get('postgresql_where') is None):
            actual_unique.add(frozenset(columns))
    # A partial/expression index is not an unconditional uniqueness guarantee.
    if not expected_unique.issubset(actual_unique):
        errors.append('APPLICATION_UNIQUE_CONSTRAINT_MISMATCH')
    actual_fks = inspector.get_foreign_keys(table.name)
    for constraint in table.foreign_key_constraints:
        elements = list(constraint.elements)
        target = elements[0].column.table
        def matches(found):
            options = found.get('options') or {}
            return (tuple(found['constrained_columns']) == tuple(e.parent.name for e in elements)
                    and found.get('referred_schema') == target.schema
                    and found['referred_table'] == target.name
                    and tuple(found['referred_columns']) == tuple(e.column.name for e in elements)
                    and (options.get('ondelete') or 'NO ACTION').upper() == (constraint.ondelete or 'NO ACTION').upper()
                    and (options.get('onupdate') or 'NO ACTION').upper() == (constraint.onupdate or 'NO ACTION').upper()
                    and bool(options.get('deferrable')) == bool(constraint.deferrable)
                    and (options.get('initially') or 'IMMEDIATE').upper() == (constraint.initially or 'IMMEDIATE').upper())
        if not any(matches(found) for found in actual_fks):
            errors.append('APPLICATION_FOREIGN_KEY_MISMATCH')
    return sorted(set(errors))


def schema_contract_errors(connection, metadata, expected_database, heads):
    errors = []
    if connection.dialect.name != 'postgresql':
        return ['POSTGRESQL_REQUIRED']
    # No DDL, writes, account bootstrap or automatic migration.
    if connection.execute(sa.text('SELECT current_database()')).scalar() != expected_database:
        errors.append('DATABASE_IDENTITY_MISMATCH')
    if not connection.execute(sa.text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='postgis')")).scalar():
        errors.append('POSTGIS_MISSING')
    inspector = sa.inspect(connection)
    if not inspector.has_table('alembic_version'):
        errors.append('MIGRATIONS_MISSING')
    elif set(connection.execute(sa.text('SELECT version_num FROM alembic_version')).scalars()) != set(heads):
        errors.append('MIGRATIONS_OUTDATED')
    for table in metadata.sorted_tables:
        if not inspector.has_table(table.name):
            errors.append('APPLICATION_SCHEMA_MISMATCH')
            break
        actual = {c['name']: c for c in inspector.get_columns(table.name)}
        for column in table.columns:
            found = actual.get(column.name)
            if found is None or (not column.nullable and found['nullable']):
                errors.append('APPLICATION_SCHEMA_MISMATCH')
                break
            # Type affinity/size is necessary, not complete PostGIS/trigger/grant
            # proof. Missing/surplus columns are rejected; no schema auto-repair.
            if not column_type_matches(column.type, found['type']):
                errors.append('APPLICATION_SCHEMA_MISMATCH')
                break
        if set(actual) != set(table.columns.keys()):
            errors.append('APPLICATION_SCHEMA_MISMATCH')
        errors.extend(relational_contract_errors(inspector, table))
    return sorted(set(errors))
