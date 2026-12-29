"""Shared test helpers and lightweight factories reused across test modules."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient

from finance.core.config import Settings
from finance.core.mail import InMemoryMailer, SentEmail


class FakeClock:
    """Controllable UTC clock implementing the core.clock.Clock protocol."""

    def __init__(self, current: datetime) -> None:
        if current.tzinfo is None:
            raise ValueError("FakeClock requires a timezone-aware datetime")
        self._current = current.astimezone(UTC)

    def now(self) -> datetime:
        return self._current

    def today(self, tz: str = "UTC") -> date:
        return self._current.astimezone(ZoneInfo(tz)).date()

    def advance(self, delta: timedelta) -> None:
        self._current += delta


def make_settings(**overrides: Any) -> Settings:
    """Build a valid Settings instance for unit tests with optional overrides."""
    data: dict[str, Any] = {
        "app_env": "test",
        "log_level": "INFO",
        "database_url": "postgresql+asyncpg://user:pass@localhost:5432/test",
        "redis_url": "redis://localhost:6379/0",
        "secret_key": "a" * 32,
        "smtp_host": "localhost",
        "smtp_port": 1025,
        "smtp_user": "user",
        "smtp_password": "password",
        "mail_from": "noreply@example.com",
        "frontend_url": "https://app.example.com",
    }
    data.update(overrides)
    return Settings(**data)


def extract_magic_token(sent_email: SentEmail) -> str:
    """Extract the magic-link verification token from a sent email."""
    content = sent_email.text or sent_email.html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)


def extract_magic_token_for_email(mailer: InMemoryMailer, email: str) -> str:
    """Extract the first magic-link token sent to an email address."""
    emails = mailer.get_emails_for(email)
    assert emails, f"Expected magic link email for {email}"
    return extract_magic_token(emails[0])


async def login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    """Log in via magic link and return the session cookie value."""
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    token = extract_magic_token_for_email(mailer, email)
    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


async def login_user_with_id(
    client: AsyncClient, mailer: InMemoryMailer, email: str
) -> tuple[str, UUID]:
    """Log in via magic link and return (session cookie, user id)."""
    cookie = await login_user(client, mailer, email)
    me_resp = await client.get("/api/auth/me", cookies={"session": cookie})
    assert me_resp.status_code == 200
    return cookie, UUID(me_resp.json()["id"])


async def create_account(
    client: AsyncClient,
    cookie: str,
    name: str = "Checking",
    currency: str = "EUR",
    opening_balance_minor: int = 0,
) -> UUID:
    """Create a checking account via API and return its UUID."""
    resp = await client.post(
        "/api/accounts",
        json={
            "name": name,
            "type": "checking",
            "currency": currency,
            "opening_balance_minor": opening_balance_minor,
        },
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


async def wait_for_subscription(
    redis_url: str, user_id: str, *, fail_on_timeout: bool = False
) -> None:
    """Wait until the WebSocket handler subscribes to the user's Redis import channel."""
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    try:
        async with asyncio.timeout(2.0):
            while True:
                result = await client.pubsub_numsub(f"import:{user_id}")
                if result and result[0][1] > 0:
                    return
                await asyncio.sleep(0.02)
    except TimeoutError:
        if fail_on_timeout:
            pytest.fail("WebSocket did not subscribe to Redis channel in time")
        raise
    finally:
        await client.aclose()
