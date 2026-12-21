import asyncio
import os
import sys
from logging.config import fileConfig
from pathlib import Path

import sqlalchemy
from sqlalchemy import create_engine, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# Add the project root to sys.path for imports
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Import models for 'autogenerate' support (must be before config setup)
from finance.db.base import Base
from finance.modules.accounts import models as accounts_models  # noqa: F401
from finance.modules.auth import models as auth_models  # noqa: F401
from finance.modules.budgets import models as budgets_models  # noqa: F401
from finance.modules.categories import models as categories_models  # noqa: F401
from finance.modules.imports import models as imports_models  # noqa: F401
from finance.modules.transactions import models as transactions_models  # noqa: F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Respect DATABASE_URL_FILE / DATABASE_URL from environment when running via CLI (e.g. Docker/CI)
database_url_file = os.environ.get("DATABASE_URL_FILE")
database_url = (
    Path(database_url_file).read_text().strip()
    if database_url_file
    else os.environ.get("DATABASE_URL")
)
if database_url and config.attributes.get("connection") is None:
    config.set_main_option("sqlalchemy.url", database_url)

target_metadata = Base.metadata

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: "sqlalchemy.engine.Connection") -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode with async engine.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_autogenerate() -> None:
    """Run autogenerate using a sync engine connected to the database."""
    url = config.get_main_option("sqlalchemy.url")
    if url is None:
        raise RuntimeError("sqlalchemy.url is not configured")
    # Convert async URL to sync for autogenerate (use psycopg2 dialect)
    if url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql+asyncpg://", "postgresql+psycopg2://")

    # Create a sync engine for autogenerate
    engine = create_engine(url, poolclass=pool.NullPool)

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
elif getattr(context.config.cmd_opts, "autogenerate", False):
    run_autogenerate()
else:
    asyncio.run(run_migrations_online())
