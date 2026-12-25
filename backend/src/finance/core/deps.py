"""Centralized typed FastAPI dependencies."""

from typing import Annotated

import redis.asyncio as redis
from arq.connections import ArqRedis
from fastapi import Cookie, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import HTTPConnection

from finance.core.clock import Clock, get_clock
from finance.core.config import Settings, get_settings
from finance.core.errors import Unauthorized
from finance.core.event_publisher import get_event_publisher
from finance.core.events import EventPublisher, NoOpEventPublisher
from finance.core.mail import Mailer, create_mailer
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.auth.models import User


def get_settings_dep(conn: HTTPConnection) -> Settings:
    """Return Settings attached to app.state when available, otherwise load from env."""
    settings: Settings | None = getattr(conn.app.state, "settings", None)
    return settings if settings is not None else get_settings()


def get_arq_pool_dep(conn: HTTPConnection) -> ArqRedis | None:
    """Return the lifespan-managed arq pool when available, otherwise None."""
    pool: ArqRedis | None = getattr(conn.app.state, "arq_pool", None)
    return pool


async def get_event_publisher_dep() -> EventPublisher:
    """Return the event publisher, falling back to NoOpEventPublisher on initialization error."""
    try:
        return await get_event_publisher()
    except Exception:
        return NoOpEventPublisher()


SessionDep = Annotated[AsyncSession, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
MailerDep = Annotated[Mailer, Depends(create_mailer)]
SessionManagerDep = Annotated[SessionManager, Depends(get_session_manager)]
ArqPoolDep = Annotated[ArqRedis | None, Depends(get_arq_pool_dep)]
EventPublisherDep = Annotated[EventPublisher, Depends(get_event_publisher_dep)]


def get_redis_dep(
    conn: HTTPConnection,
    session_manager: SessionManagerDep,
) -> redis.Redis:
    """Return the lifespan-managed Redis client, falling back to SessionManager's client."""
    client: redis.Redis | None = getattr(conn.app.state, "redis", None)
    if client is not None:
        return client
    return session_manager.redis


RedisDep = Annotated[redis.Redis, Depends(get_redis_dep)]


async def get_current_user(
    session_manager: SessionManagerDep,
    db_session: SessionDep,
    session: str | None = Cookie(default=None, alias="session"),
) -> User:
    """Get current authenticated user from session cookie.

    Returns the User object if authenticated, raises Unauthorized (401) with
    standard error envelope otherwise.
    """
    if not session:
        raise Unauthorized("Not authenticated")

    user_id = await session_manager.validate_session(session)
    if not user_id:
        raise Unauthorized("Invalid or expired session")

    stmt = select(User).where(User.id == user_id)
    result = await db_session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        await session_manager.revoke_session(session)
        raise Unauthorized("User not found")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]

__all__ = [
    "ArqPoolDep",
    "ClockDep",
    "CurrentUser",
    "EventPublisherDep",
    "MailerDep",
    "RedisDep",
    "SessionDep",
    "SessionManagerDep",
    "SettingsDep",
    "get_arq_pool_dep",
    "get_current_user",
    "get_event_publisher_dep",
    "get_redis_dep",
    "get_settings_dep",
]
