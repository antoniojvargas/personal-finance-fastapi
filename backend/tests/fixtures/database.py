"""PostgreSQL container, migrations, async engine, session, and query-count fixtures."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.postgres import PostgresContainer

from alembic import command
from finance.db.base import Base

# Import all models to register them with Base.metadata
from finance.modules.accounts import models as accounts_models  # noqa: F401
from finance.modules.auth import models as auth_models  # noqa: F401
from finance.modules.budgets import models as budgets_models  # noqa: F401
from finance.modules.categories import models as categories_models  # noqa: F401
from finance.modules.imports import models as imports_models  # noqa: F401
from finance.modules.transactions import models as transactions_models  # noqa: F401
from tests.fixtures.environment import get_docker_compose_urls


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer | None, None, None]:
    """PostgreSQL container for tests (only if not using docker-compose)."""
    _compose_db_url, _compose_redis_url = get_docker_compose_urls()
    if _compose_db_url:
        yield None
        return

    with PostgresContainer("postgres:16") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer | None) -> str:
    """Get database URL from container or docker-compose."""
    compose_db_url, _ = get_docker_compose_urls()
    if compose_db_url:
        return compose_db_url

    if postgres_container is None:
        pytest.skip("No PostgreSQL available for tests")
    return f"postgresql+asyncpg://{postgres_container.username}:{postgres_container.password}@{postgres_container.get_container_host_ip()}:{postgres_container.get_exposed_port(5432)}/{postgres_container.dbname}"


@pytest.fixture(scope="session")
def migration_engine(database_url: str) -> Generator[AsyncEngine, None, None]:
    """Create async engine for migrations (session-scoped)."""
    eng = create_async_engine(database_url, pool_pre_ping=True, echo=False)
    yield eng


@pytest.fixture(scope="session", autouse=True)
def apply_migrations(migration_engine: AsyncEngine, event_loop: asyncio.AbstractEventLoop) -> None:
    """Apply alembic migrations once per session using the migration engine."""
    alembic_ini = Path(__file__).parent.parent.parent / "alembic.ini"
    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_cfg.set_main_option("sqlalchemy.url", str(migration_engine.url))

    def run_migrations() -> None:
        sync_url = str(migration_engine.url).replace(
            "postgresql+asyncpg://", "postgresql+psycopg2://"
        )
        sync_engine = create_engine(sync_url, poolclass=NullPool)
        try:
            alembic_cfg.attributes["connection"] = sync_engine.connect()
            command.upgrade(alembic_cfg, "head")
        finally:
            sync_engine.dispose()

    try:
        event_loop.run_until_complete(
            asyncio.get_event_loop().run_in_executor(None, run_migrations)
        )
    except Exception:
        event_loop.run_until_complete(_create_tables_sync(migration_engine))


async def _create_tables_sync(eng: AsyncEngine) -> None:
    async with eng.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture(scope="function")
async def engine(database_url: str) -> AsyncGenerator[AsyncEngine, None]:
    """Create async engine for each test."""
    eng = create_async_engine(database_url, pool_pre_ping=True, echo=False)
    yield eng
    await eng.dispose()


class QueryCounter:
    """Records SQL statements executed via SQLAlchemy's before_cursor_execute event."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    @property
    def count(self) -> int:
        return len(self.statements)

    def reset(self) -> None:
        self.statements.clear()


@pytest.fixture
def count_queries(engine: AsyncEngine) -> Generator[QueryCounter, None, None]:
    """Count SQL statements executed on the test engine."""
    counter = QueryCounter()

    def _before_cursor_execute(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        counter.statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _before_cursor_execute)
    try:
        yield counter
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _before_cursor_execute)


@pytest.fixture(scope="function")
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create session factory."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """Database session for a test with SAVEPOINT rollback."""
    async with session_factory() as session, session.begin():
        savepoint = await session.begin_nested()
        try:
            yield session
        finally:
            await savepoint.rollback()
