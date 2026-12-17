"""Pytest configuration and fixtures for integration tests."""

from __future__ import annotations

import asyncio
import os
import tempfile
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

# Set test environment BEFORE any other imports
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-chars-long")
os.environ.setdefault("SMTP_HOST", "localhost")
os.environ.setdefault("SMTP_PORT", "1025")
os.environ.setdefault("SMTP_USER", "test")
os.environ.setdefault("SMTP_PASSWORD", "test")
os.environ.setdefault("MAIL_FROM", "noreply@test.local")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault(
    "IMPORT_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "finance-test-uploads")
)

import pytest
import pytest_asyncio
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from alembic import command
from finance.core.config import clear_settings_cache
from finance.core.mail import InMemoryMailer
from finance.core.sessions import SessionManager, set_session_manager
from finance.db.base import Base

# Import all models to register them with Base.metadata
from finance.modules.accounts import models as accounts_models  # noqa: F401
from finance.modules.auth import models as auth_models  # noqa: F401
from finance.modules.budgets import models as budgets_models  # noqa: F401
from finance.modules.categories import models as categories_models  # noqa: F401
from finance.modules.imports import models as imports_models  # noqa: F401
from finance.modules.transactions import models as transactions_models  # noqa: F401


def _get_docker_compose_urls() -> tuple[str | None, str | None]:
    """Get database/Redis URLs from docker-compose.test.yml if available.

    Returns (database_url, redis_url) or (None, None) if not using docker-compose.
    """
    # Check if TEST_DATABASE_URL and TEST_REDIS_URL are explicitly set
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    test_redis_url = os.environ.get("TEST_REDIS_URL")
    if test_db_url and test_redis_url:
        return test_db_url, test_redis_url

    # Check if docker-compose.test.yml services are running
    compose_file = Path(__file__).parent.parent / "docker-compose.test.yml"
    if not compose_file.exists():
        return None, None

    try:
        # Check if containers are running
        import json
        import subprocess

        result = subprocess.run(  # noqa: S603
            ["docker", "compose", "-f", str(compose_file), "ps", "--format", "json"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return None, None

        services = [json.loads(line) for line in result.stdout.strip().split("\n") if line]
        postgres_running = any(s.get("Service") == "postgres-test" and s.get("State") == "running" for s in services)
        redis_running = any(s.get("Service") == "redis-test" and s.get("State") == "running" for s in services)

        if postgres_running and redis_running:
            return (
                "postgresql+asyncpg://finance_test:test_password@localhost:5433/finance_test",
                "redis://localhost:6380/0",
            )
    except Exception:  # noqa: S110
        # Docker not available or compose not running; fall back to testcontainers
        pass

    return None, None


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer | None, None, None]:
    """PostgreSQL container for tests (only if not using docker-compose)."""
    _compose_db_url, _compose_redis_url = _get_docker_compose_urls()
    if _compose_db_url:
        yield None  # Using docker-compose, no testcontainer needed
        return

    with PostgresContainer("postgres:16") as container:
        yield container


@pytest.fixture(scope="session")
def redis_container() -> Generator[RedisContainer | None, None, None]:
    """Redis container for tests (only if not using docker-compose)."""
    _compose_db_url, _compose_redis_url = _get_docker_compose_urls()
    if _compose_redis_url:
        yield None  # Using docker-compose, no testcontainer needed
        return

    with RedisContainer("redis:7") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer | None) -> str:
    """Get database URL from container or docker-compose."""
    compose_db_url, _ = _get_docker_compose_urls()
    if compose_db_url:
        return compose_db_url

    if postgres_container is None:
        pytest.skip("No PostgreSQL available for tests")
    return f"postgresql+asyncpg://{postgres_container.username}:{postgres_container.password}@{postgres_container.get_container_host_ip()}:{postgres_container.get_exposed_port(5432)}/{postgres_container.dbname}"


@pytest.fixture(scope="session")
def redis_url(redis_container: RedisContainer | None) -> str:
    """Get Redis URL from container or docker-compose."""
    _, compose_redis_url = _get_docker_compose_urls()
    if compose_redis_url:
        return compose_redis_url

    if redis_container is None:
        pytest.skip("No Redis available for tests")
    return f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"


@pytest.fixture(scope="session", autouse=True)
def setup_settings(database_url: str, redis_url: str) -> Generator[None, None, None]:
    """Configure settings for tests."""
    os.environ["DATABASE_URL"] = database_url
    os.environ["REDIS_URL"] = redis_url
    os.environ["IMPORT_UPLOAD_DIR"] = str(Path(tempfile.gettempdir()) / "finance-test-uploads")
    clear_settings_cache()
    yield
    clear_settings_cache()


@pytest.fixture(scope="session")
def migration_engine(database_url: str) -> Generator[AsyncEngine, None, None]:
    """Create async engine for migrations (session-scoped)."""
    eng = create_async_engine(database_url, pool_pre_ping=True, echo=False)
    yield eng
    # Don't await dispose in sync generator, will be cleaned up by event loop
    # The event loop fixture will close it


@pytest.fixture(scope="session", autouse=True)
def apply_migrations(migration_engine: AsyncEngine, event_loop: asyncio.AbstractEventLoop) -> None:
    """Apply alembic migrations once per session using the migration engine."""
    alembic_ini = Path(__file__).parent.parent / "alembic.ini"
    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_cfg.set_main_option("sqlalchemy.url", str(migration_engine.url))

    def run_migrations() -> None:
        # Use the async engine's sync connection for alembic
        from sqlalchemy import create_engine
        from sqlalchemy.pool import NullPool

        # Convert async URL to sync for alembic
        sync_url = str(migration_engine.url).replace("postgresql+asyncpg://", "postgresql+psycopg2://")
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
        # Fallback: create tables directly if alembic fails
        event_loop.run_until_complete(_create_tables_sync(migration_engine))


async def _create_tables_sync(eng: AsyncEngine) -> None:
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture(scope="function")
async def engine(database_url: str) -> AsyncGenerator[AsyncEngine, None]:
    """Create async engine for each test."""
    eng = create_async_engine(database_url, pool_pre_ping=True, echo=False)
    yield eng
    await eng.dispose()


@pytest.fixture(scope="function")
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create session factory."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    """Database session for a test with SAVEPOINT rollback.

    Each test gets a session with an active transaction.
    A SAVEPOINT is created, and rolled back after the test.
    """
    async with session_factory() as session:
        # Start a transaction and create a savepoint
        async with session.begin():
            savepoint = await session.begin_nested()
            try:
                yield session
            finally:
                # Rollback to savepoint, preserving the outer transaction
                await savepoint.rollback()
                # The outer transaction will be rolled back when the context exits


@pytest.fixture
def in_memory_mailer() -> InMemoryMailer:
    """Create in-memory mailer for tests."""
    return InMemoryMailer()


@pytest.fixture
def session_manager(redis_url: str) -> SessionManager:
    """Create session manager for tests."""
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    manager = SessionManager(redis_client=client)
    set_session_manager(manager)
    return manager


@pytest_asyncio.fixture
async def test_app(
    session_factory: async_sessionmaker[AsyncSession],
    in_memory_mailer: InMemoryMailer,
    session_manager: SessionManager,
) -> AsyncGenerator[FastAPI, None]:
    """Create test app with overridden dependencies."""
    from finance.core.mail import create_mailer
    from finance.core.sessions import get_session_manager
    from finance.db.engine import get_session
    from finance.main import create_app

    app = create_app()

    # Override dependencies
    async def override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    def override_create_mailer() -> InMemoryMailer:
        return in_memory_mailer

    def override_get_session_manager() -> SessionManager:
        return session_manager

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[create_mailer] = override_create_mailer
    app.dependency_overrides[get_session_manager] = override_get_session_manager

    yield app

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def async_client(test_app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client with overridden dependencies."""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture(autouse=True)
def restore_environment() -> Generator[None, None, None]:
    """Restore environment variables and clear cached settings after each test."""
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)
    clear_settings_cache()


@pytest_asyncio.fixture(autouse=True)
async def reset_global_clients() -> AsyncGenerator[None, None]:
    """Close global Redis/DB clients created per event loop in worker/modules."""
    yield
    from finance.core.event_publisher import close_event_publisher
    from finance.modules.websocket.router import close_redis_client as close_ws_redis
    from finance.worker.jobs import close_redis_client, close_worker_engine

    await close_redis_client()
    await close_worker_engine()
    await close_ws_redis()
    await close_event_publisher()


@pytest.fixture
def magic_link_request_body() -> dict[str, str]:
    """Sample magic link request body."""
    return {"email": "test@example.com"}


@pytest.fixture
def another_email_body() -> dict[str, str]:
    """Another email for testing."""
    return {"email": "another@example.com"}


@pytest.fixture(autouse=True)
async def clear_rate_limits(redis_url: str) -> AsyncGenerator[None, None]:
    """Clear rate limit keys before each test."""
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    # Clear rate limit keys
    keys = await client.keys("ratelimit:magic_link:*")
    if keys:
        await client.delete(*keys)
    await client.aclose()
    yield
    # Clear again after test
    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    keys = await client.keys("ratelimit:magic_link:*")
    if keys:
        await client.delete(*keys)
    await client.aclose()