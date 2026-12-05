"""Alembic environment: connects with the same settings as the application (.env)."""
from alembic import context
from sqlalchemy import create_engine, pool

from app.db import database_url

config = context.config

# The schema is written as SQL, so there is no model metadata to autogenerate from.
target_metadata = None


def run_migrations_offline() -> None:
    """Emit the SQL instead of running it (alembic upgrade head --sql)."""
    url = config.get_main_option("sqlalchemy.url") or database_url()
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = config.get_main_option("sqlalchemy.url") or database_url()
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
