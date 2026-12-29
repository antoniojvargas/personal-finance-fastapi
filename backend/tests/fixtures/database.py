"""PostgreSQL container, template DB cloning per xdist worker, engine, and session fixtures."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
from collections.abc import AsyncGenerator, Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import Connection, create_engine, event, text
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

_TEMPLATE_DB_NAME = "finance_test_template"
_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9_]+$")


def _safe_identifier(name: str) -> str:
    """Validate a PostgreSQL identifier before interpolating into DDL."""
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Unsafe PostgreSQL identifier: {name!r}")
    return name


def with_database_name(url: str, db_name: str) -> str:
    """Return a database URL pointing to ``db_name`` while preserving auth/host/query."""
    safe_db = _safe_identifier(db_name)
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{safe_db}", parts.query, parts.fragment))


def _sync_url(async_url: str) -> str:
    """Convert an asyncpg SQLAlchemy URL to psycopg2 for sync DDL."""
    return async_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://")


def _terminate_db_connections(conn: Connection, db_name: str) -> None:
    """Terminate any active backend connections to ``db_name``."""
    conn.execute(
        text(
            "SELECT pg_terminate_backend(pid) "
            "FROM pg_stat_activity "
            "WHERE datname = :db_name AND pid <> pg_backend_pid()"
        ),
        {"db_name": db_name},
    )


def _run_migrations_against_template(template_url: str) -> None:
    """Apply Alembic migrations to the template database (falls back to create_all)."""
    alembic_ini = Path(__file__).parent.parent.parent / "alembic.ini"
    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_cfg.set_main_option("sqlalchemy.url", template_url)

    previous_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = template_url
    try:

        def _upgrade() -> None:
            command.upgrade(alembic_cfg, "head")

        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(_upgrade).result()
    except Exception:
        asyncio.run(_create_tables_sync(template_url))
    finally:
        if previous_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_db_url


async def _create_tables_sync(db_url: str) -> None:
    eng = create_async_engine(db_url, poolclass=NullPool, echo=False)
    try:
        async with eng.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await eng.dispose()


def _ensure_template_database(
    base_database_url: str,
    template_db: str,
    lock_path: Path,
    run_uid: str,
) -> None:
    """Create and migrate ``template_db`` once per test run across xdist workers."""
    safe_template = _safe_identifier(template_db)
    ready_path = lock_path.with_suffix(".ready")
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with lock_path.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            if ready_path.exists() and ready_path.read_text(encoding="utf-8").strip() == run_uid:
                return

            admin_engine = create_engine(
                _sync_url(base_database_url),
                isolation_level="AUTOCOMMIT",
                poolclass=NullPool,
            )
            try:
                with admin_engine.connect() as conn:
                    _terminate_db_connections(conn, safe_template)
                    conn.execute(text(f'DROP DATABASE IF EXISTS "{safe_template}" WITH (FORCE)'))
                    conn.execute(text(f'CREATE DATABASE "{safe_template}"'))

                template_url = with_database_name(base_database_url, safe_template)
                _run_migrations_against_template(template_url)

                with admin_engine.connect() as conn:
                    _terminate_db_connections(conn, safe_template)
            finally:
                admin_engine.dispose()

            ready_path.write_text(run_uid, encoding="utf-8")
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _clone_worker_database(base_database_url: str, template_db: str, worker_db: str) -> None:
    """Create a fresh worker database cloned from ``template_db``."""
    safe_template = _safe_identifier(template_db)
    safe_worker = _safe_identifier(worker_db)
    admin_engine = create_engine(
        _sync_url(base_database_url),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    try:
        with admin_engine.connect() as conn:
            _terminate_db_connections(conn, safe_worker)
            conn.execute(text(f'DROP DATABASE IF EXISTS "{safe_worker}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{safe_worker}" WITH TEMPLATE "{safe_template}"'))
    finally:
        admin_engine.dispose()


def _drop_worker_database(base_database_url: str, worker_db: str) -> None:
    """Drop the worker database on session teardown."""
    safe_worker = _safe_identifier(worker_db)
    admin_engine = create_engine(
        _sync_url(base_database_url),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    try:
        with admin_engine.connect() as conn:
            _terminate_db_connections(conn, safe_worker)
            conn.execute(text(f'DROP DATABASE IF EXISTS "{safe_worker}" WITH (FORCE)'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer | None, None, None]:
    """PostgreSQL container for tests (only if not using env/docker-compose)."""
    _compose_db_url, _compose_redis_url = get_docker_compose_urls()
    if _compose_db_url:
        yield None
        return

    with PostgresContainer("postgres:16") as container:
        yield container


@pytest.fixture(scope="session")
def base_database_url(postgres_container: PostgresContainer | None) -> str:
    """Get maintenance PostgreSQL URL from container, env vars, or docker-compose."""
    compose_db_url, _ = get_docker_compose_urls()
    if compose_db_url:
        return compose_db_url

    if postgres_container is None:
        pytest.skip("No PostgreSQL available for tests")
    return (
        f"postgresql+asyncpg://{postgres_container.username}:{postgres_container.password}"
        f"@{postgres_container.get_container_host_ip()}"
        f":{postgres_container.get_exposed_port(5432)}/{postgres_container.dbname}"
    )


@pytest.fixture(scope="session")
def database_url(
    base_database_url: str,
    worker_id: str,
    tmp_path_factory: pytest.TempPathFactory,
    testrun_uid: str,
) -> Generator[str, None, None]:
    """Provide an isolated database per worker cloned from a migrated template DB."""
    safe_worker_id = re.sub(r"[^a-zA-Z0-9_]", "_", worker_id)
    worker_db = f"finance_test_{safe_worker_id}"
    lock_dir = tmp_path_factory.getbasetemp().parent
    lock_path = lock_dir / f"finance_pg_template_{testrun_uid}.lock"

    _ensure_template_database(base_database_url, _TEMPLATE_DB_NAME, lock_path, testrun_uid)
    _clone_worker_database(base_database_url, _TEMPLATE_DB_NAME, worker_db)
    try:
        yield with_database_name(base_database_url, worker_db)
    finally:
        _drop_worker_database(base_database_url, worker_db)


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
