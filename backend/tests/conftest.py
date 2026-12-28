"""Pytest configuration and fixtures for integration tests."""

from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from datetime import UTC, datetime
from pathlib import Path

# Set test environment BEFORE any other imports
os.environ.setdefault("PYTHONASYNCIODEBUG", "1")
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
from polyfactory.factories.sqlalchemy_factory import SQLAlchemyFactory
from sqlalchemy import event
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
from finance.modules.accounts import models as accounts_models
from finance.modules.auth import models as auth_models
from finance.modules.budgets import models as budgets_models
from finance.modules.categories import models as categories_models
from finance.modules.imports import models as imports_models
from finance.modules.transactions import models as transactions_models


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

        result = subprocess.run(  # noqa: S603 -- static docker compose command in test harness
            ["docker", "compose", "-f", str(compose_file), "ps", "--format", "json"],  # noqa: S607 -- docker binary resolved from PATH
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return None, None

        services = [json.loads(line) for line in result.stdout.strip().split("\n") if line]
        postgres_running = any(
            s.get("Service") == "postgres-test" and s.get("State") == "running" for s in services
        )
        redis_running = any(
            s.get("Service") == "redis-test" and s.get("State") == "running" for s in services
        )

        if postgres_running and redis_running:
            return (
                "postgresql+asyncpg://finance_test:test_password@localhost:5433/finance_test",
                "redis://localhost:6380/0",
            )
    except Exception:  # noqa: S110 -- fallback to testcontainers when compose is unavailable
        # Docker not available or compose not running; fall back to testcontainers
        pass

    return None, None


SLOW_CALLBACK_DURATION_SECONDS = 0.05


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for session."""
    loop = asyncio.new_event_loop()
    loop.set_debug(True)
    loop.slow_callback_duration = SLOW_CALLBACK_DURATION_SECONDS
    yield loop
    loop.close()


@pytest_asyncio.fixture(autouse=True)
async def asyncio_debug_mode() -> AsyncGenerator[None, None]:
    """Enable asyncio debug mode and slow-callback threshold for every async test."""
    loop = asyncio.get_running_loop()
    previous_debug = loop.get_debug()
    previous_duration = loop.slow_callback_duration
    loop.set_debug(True)
    loop.slow_callback_duration = SLOW_CALLBACK_DURATION_SECONDS
    try:
        yield
    finally:
        loop.set_debug(previous_debug)
        loop.slow_callback_duration = previous_duration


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
        # Fallback: create tables directly if alembic fails
        event_loop.run_until_complete(_create_tables_sync(migration_engine))


async def _create_tables_sync(eng: AsyncEngine) -> None:
    from sqlalchemy import text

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
    """Database session for a test with SAVEPOINT rollback.

    Each test gets a session with an active transaction.
    A SAVEPOINT is created, and rolled back after the test.
    """
    async with session_factory() as session, session.begin():
        # Start a transaction and create a savepoint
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
    """Create async test client with overridden dependencies (no session)."""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# Alias for backwards compatibility
client = async_client


@pytest_asyncio.fixture
async def auth_client(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
    email: str = "test@example.com",
) -> AsyncGenerator[AsyncClient, None]:
    """Create authenticated async test client with session created directly in Redis.

    This fixture creates a user (if not exists) and a valid session in Redis,
    then returns an AsyncClient with the session cookie set.
    """
    import redis.asyncio as redis
    from sqlalchemy import select

    # Create a session factory for this test
    from finance.db.engine import get_session_factory

    session_factory = get_session_factory()

    async with session_factory() as session:
        # Check if user exists
        from finance.modules.auth.models import User

        stmt = select(User).where(User.email == email)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()

        if user is None:
            # Create new user
            user = User(
                email=email,
                display_name=email.split("@", maxsplit=1)[0].capitalize(),
                base_currency="EUR",
                timezone="Europe/Madrid",
            )
            session.add(user)
            await session.flush()

        # Create session in Redis directly
        redis_client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
        session_id = secrets.token_urlsafe(32)
        session_hash = hashlib.sha256(session_id.encode()).hexdigest()

        settings = session_manager.settings
        ttl_seconds = settings.session_ttl_days * 24 * 60 * 60
        expires_at = datetime.now(UTC).timestamp() + ttl_seconds

        await redis_client.hset(
            f"session:{session_hash}",
            mapping={
                "user_id": str(user.id),
                "created_at": datetime.now(UTC).isoformat(),
                "expires_at": str(expires_at),
            },
        )
        await redis_client.expire(f"session:{session_hash}", ttl_seconds)
        await redis_client.aclose()

        # Create test client with session cookie
        transport = ASGITransport(app=test_app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            client.cookies.set("session", session_id)
            yield client


def _auth_client_factory(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
) -> Callable[[str], Awaitable[AsyncClient]]:
    """Factory to create auth_client with custom email."""

    async def _make_client(email: str = "test@example.com") -> AsyncClient:
        import redis.asyncio as redis
        from sqlalchemy import select

        from finance.db.engine import get_session_factory

        session_factory = get_session_factory()

        async with session_factory() as session:
            from finance.modules.auth.models import User

            stmt = select(User).where(User.email == email)
            result = await session.execute(stmt)
            user = result.scalar_one_or_none()

            if user is None:
                user = User(
                    email=email,
                    display_name=email.split("@", maxsplit=1)[0].capitalize(),
                    base_currency="EUR",
                    timezone="Europe/Madrid",
                )
                session.add(user)
                await session.flush()

            redis_client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
            session_id = secrets.token_urlsafe(32)
            session_hash = hashlib.sha256(session_id.encode()).hexdigest()

            settings = session_manager.settings
            ttl_seconds = settings.session_ttl_days * 24 * 60 * 60
            expires_at = datetime.now(UTC).timestamp() + ttl_seconds

            await redis_client.hset(
                f"session:{session_hash}",
                mapping={
                    "user_id": str(user.id),
                    "created_at": datetime.now(UTC).isoformat(),
                    "expires_at": str(expires_at),
                },
            )
            await redis_client.expire(f"session:{session_hash}", ttl_seconds)
            await redis_client.aclose()

            transport = ASGITransport(app=test_app)
            client = AsyncClient(transport=transport, base_url="http://test")
            client.cookies.set("session", session_id)
            return client

    return _make_client


@pytest.fixture
def make_auth_client(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
) -> Callable[[str], Awaitable[AsyncClient]]:
    """Factory fixture to create authenticated clients with arbitrary emails.

    Usage:
        async def test_something(make_auth_client):
            client = await make_auth_client("custom@example.com")
            resp = await client.get("/api/auth/me")
            ...
    """
    return _auth_client_factory(test_app, session_manager, redis_url)


# =============================================================================
# Polyfactory factories for SQLAlchemy models
# =============================================================================


class UserFactory(SQLAlchemyFactory[auth_models.User]):
    """Factory for User model."""

    __model__ = auth_models.User
    __session_persistence__ = "flush"

    email = "test@example.com"
    display_name = "Test User"
    base_currency = "EUR"
    timezone = "Europe/Madrid"


class LoginTokenFactory(SQLAlchemyFactory[auth_models.LoginToken]):
    """Factory for LoginToken model."""

    __model__ = auth_models.LoginToken
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    token_hash = secrets.token_hex(32)
    expires_at = datetime.now(UTC)
    used_at = None


class SessionFactory(SQLAlchemyFactory[auth_models.Session]):
    """Factory for Session model."""

    __model__ = auth_models.Session
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    session_hash = secrets.token_hex(32)
    expires_at = datetime.now(UTC)
    revoked_at = None
    user_agent = "test-agent"
    ip_address = "127.0.0.1"


class AccountFactory(SQLAlchemyFactory[accounts_models.Account]):
    """Factory for Account model."""

    __model__ = accounts_models.Account
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    name = "Test Account"
    type = "checking"
    currency = "EUR"
    opening_balance_minor = 0
    archived_at = None


class TransactionFactory(SQLAlchemyFactory[transactions_models.Transaction]):
    """Factory for Transaction model."""

    __model__ = transactions_models.Transaction
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    account_id = None  # Will be set by tests
    booked_on = datetime.now(UTC).date()
    amount_minor = 1000  # 10.00 EUR
    description = "Test transaction"
    category_id = None
    transfer_id = None
    import_hash = None
    notes = None


class CategoryFactory(SQLAlchemyFactory[categories_models.Category]):
    """Factory for Category model."""

    __model__ = categories_models.Category
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    parent_id = None
    name = "Test Category"
    kind = "expense"


class CategoryRuleFactory(SQLAlchemyFactory[categories_models.CategoryRule]):
    """Factory for CategoryRule model."""

    __model__ = categories_models.CategoryRule
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    pattern = "test pattern"
    match_type = "contains"
    category_id = None  # Will be set by tests
    priority = 0


class BudgetFactory(SQLAlchemyFactory[budgets_models.Budget]):
    """Factory for Budget model."""

    __model__ = budgets_models.Budget
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    category_id = None  # Will be set by tests
    month = datetime.now(UTC).replace(day=1).date()
    limit_minor = 50000  # 500.00 EUR


class ImportJobFactory(SQLAlchemyFactory[imports_models.ImportJob]):
    """Factory for ImportJob model."""

    __model__ = imports_models.ImportJob
    __session_persistence__ = "flush"

    user_id = None  # Will be set by tests
    account_id = None  # Will be set by tests
    status = imports_models.ImportStatus.PENDING
    total = 0
    processed = 0
    inserted = 0
    duplicates = 0
    errors: dict[str, str] = {}
    mapping: dict[str, str | None] = {}
    file_path = None


# Fixtures for easy factory access in tests


@pytest.fixture
def user_factory(db_session: AsyncSession) -> type[UserFactory]:
    """User factory with session bound."""
    UserFactory.set_session(db_session)  # type: ignore[attr-defined]
    return UserFactory


@pytest.fixture
def login_token_factory(db_session: AsyncSession) -> type[LoginTokenFactory]:
    """LoginToken factory with session bound."""
    LoginTokenFactory.set_session(db_session)  # type: ignore[attr-defined]
    return LoginTokenFactory


@pytest.fixture
def session_factory_model(db_session: AsyncSession) -> type[SessionFactory]:
    """Session factory with session bound."""
    SessionFactory.set_session(db_session)  # type: ignore[attr-defined]
    return SessionFactory


@pytest.fixture
def account_factory(db_session: AsyncSession) -> type[AccountFactory]:
    """Account factory with session bound."""
    AccountFactory.set_session(db_session)  # type: ignore[attr-defined]
    return AccountFactory


@pytest.fixture
def transaction_factory(db_session: AsyncSession) -> type[TransactionFactory]:
    """Transaction factory with session bound."""
    TransactionFactory.set_session(db_session)  # type: ignore[attr-defined]
    return TransactionFactory


@pytest.fixture
def category_factory(db_session: AsyncSession) -> type[CategoryFactory]:
    """Category factory with session bound."""
    CategoryFactory.set_session(db_session)  # type: ignore[attr-defined]
    return CategoryFactory


@pytest.fixture
def category_rule_factory(db_session: AsyncSession) -> type[CategoryRuleFactory]:
    """CategoryRule factory with session bound."""
    CategoryRuleFactory.set_session(db_session)  # type: ignore[attr-defined]
    return CategoryRuleFactory


@pytest.fixture
def budget_factory(db_session: AsyncSession) -> type[BudgetFactory]:
    """Budget factory with session bound."""
    BudgetFactory.set_session(db_session)  # type: ignore[attr-defined]
    return BudgetFactory


@pytest.fixture
def import_job_factory(db_session: AsyncSession) -> type[ImportJobFactory]:
    """ImportJob factory with session bound."""
    ImportJobFactory.set_session(db_session)  # type: ignore[attr-defined]
    return ImportJobFactory


# Convenience fixtures that create and persist common setups


@pytest.fixture
async def test_user(user_factory: UserFactory) -> auth_models.User:
    """Create and persist a test user."""
    return await user_factory.create_async()


@pytest.fixture
async def test_account(
    account_factory: AccountFactory, test_user: auth_models.User
) -> accounts_models.Account:
    """Create and persist a test account for the test user."""
    return await account_factory.create_async(user_id=test_user.id)


@pytest.fixture
async def test_category(
    category_factory: CategoryFactory, test_user: auth_models.User
) -> categories_models.Category:
    """Create and persist a test category for the test user."""
    return await category_factory.create_async(user_id=test_user.id, kind="expense")


@pytest.fixture
async def test_income_category(
    category_factory: CategoryFactory, test_user: auth_models.User
) -> categories_models.Category:
    """Create and persist a test income category for the test user."""
    return await category_factory.create_async(user_id=test_user.id, kind="income")


@pytest.fixture
async def test_transaction(
    transaction_factory: TransactionFactory,
    test_user: auth_models.User,
    test_account: accounts_models.Account,
) -> transactions_models.Transaction:
    """Create and persist a test transaction."""
    return await transaction_factory.create_async(
        user_id=test_user.id,
        account_id=test_account.id,
        amount_minor=1000,
        description="Test transaction",
    )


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
    from finance.db.engine import close_db
    from finance.modules.websocket.router import close_redis_client as close_ws_redis
    from finance.worker.jobs import close_redis_client, close_worker_engine

    await close_redis_client()
    await close_worker_engine()
    await close_ws_redis()
    await close_event_publisher()
    await close_db()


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
