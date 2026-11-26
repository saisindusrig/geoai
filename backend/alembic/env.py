from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.db.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace('%','%%'))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        if settings.LOCAL_SYNTHETIC_DATA_ROOT:
            from pathlib import Path
            from sqlalchemy import text
            suffix=Path(settings.LOCAL_SYNTHETIC_DATA_ROOT).name.removeprefix('synthetic_')
            if not settings.LOCAL_POSTGRES_MIGRATION:
                raise RuntimeError('Explicit disposable migration-role configuration required.')
            identity=connection.execute(text('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()')).one()
            if tuple(identity)!=('struvocivil_'+suffix,'struvocivil_migrate_'+suffix,'127.0.0.1',5547):
                raise RuntimeError('Migration database/role identity mismatch; no DDL executed.')
            connection.rollback()  # End the read-only identity probe before DDL.
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
