"""FastAPI app, mailer, session manager, and HTTP client fixtures."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from finance.core.mail import InMemoryMailer
from finance.core.sessions import SessionManager, set_session_manager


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
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


client = async_client


async def _create_user_and_redis_session(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
    email: str,
) -> AsyncClient:
    """Create or fetch a user, persist a Redis session, and return an authenticated client."""
    import redis.asyncio as redis

    from finance.db.engine import get_session_factory
    from finance.modules.auth.models import User

    factory = get_session_factory()
    async with factory() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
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

        ttl_seconds = session_manager.settings.session_ttl_days * 24 * 60 * 60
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
        http_client = AsyncClient(transport=transport, base_url="http://test")
        http_client.cookies.set("session", session_id)
        return http_client


@pytest_asyncio.fixture
async def auth_client(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
    email: str = "test@example.com",
) -> AsyncGenerator[AsyncClient, None]:
    """Create authenticated async test client with a session stored directly in Redis."""
    http_client = await _create_user_and_redis_session(test_app, session_manager, redis_url, email)
    async with http_client:
        yield http_client


@pytest.fixture
def make_auth_client(
    test_app: FastAPI,
    session_manager: SessionManager,
    redis_url: str,
) -> Callable[[str], Awaitable[AsyncClient]]:
    """Factory fixture to create authenticated clients with arbitrary emails."""

    async def _make_client(email: str = "test@example.com") -> AsyncClient:
        return await _create_user_and_redis_session(test_app, session_manager, redis_url, email)

    return _make_client


@pytest.fixture
def magic_link_request_body() -> dict[str, str]:
    """Sample magic link request body."""
    return {"email": "test@example.com"}


@pytest.fixture
def another_email_body() -> dict[str, str]:
    """Another email for testing."""
    return {"email": "another@example.com"}
