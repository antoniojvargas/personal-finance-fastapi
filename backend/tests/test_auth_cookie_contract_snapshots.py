"""Characterization snapshots for session cookie attributes and magic-link parity.

Fixes the current contract of:
- ``set_session_cookie`` and ``clear_session_cookie`` across every valid
  ``APP_ENV`` (``development``, ``test``, ``staging``, ``production``).
- Actual HTTP ``Set-Cookie`` headers emitted by ``POST /api/auth/verify`` and
  ``POST /api/auth/logout``.
- Identical HTTP status, JSON body, and response headers returned by
  ``POST /api/auth/magic-link`` for existing vs non-existing email addresses.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import pytest
from fastapi import Response
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension

from finance.core.config import clear_settings_cache
from finance.core.cookies import clear_session_cookie, set_session_cookie
from finance.core.mail import InMemoryMailer
from finance.modules.auth.models import User

_VALID_ENVS = ("development", "test", "staging", "production")
_HTTP_DATE_RE = re.compile(r"^[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} GMT$")


def _parse_set_cookie(header: str, *, redact_value: bool = True) -> dict[str, Any]:
    """Parse a Set-Cookie header into ordered attributes for exact snapshotting."""
    parts = [p.strip() for p in header.split(";")]
    name, _, value = parts[0].partition("=")
    attrs: dict[str, Any] = {}
    for attr in parts[1:]:
        if "=" in attr:
            k, _, v = attr.partition("=")
            key = k.lower()
            attrs[key] = "<HTTP_DATE>" if (key == "expires" and _HTTP_DATE_RE.match(v)) else v
        else:
            attrs[attr.lower()] = True
    return {
        "name": name,
        "value": "<SESSION_ID>" if (redact_value and value) else value,
        "attributes": attrs,
    }


def _extract_magic_token(mailer: InMemoryMailer, email: str) -> str:
    emails = mailer.get_emails_for(email)
    assert emails, f"Expected magic link email for {email}"
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)


@pytest.fixture
def snapshot_json(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Configure syrupy to store readable JSON snapshots."""
    return snapshot.use_extension(JSONSnapshotExtension)


class TestSessionCookieContract:
    """Snapshot exact session cookie attributes for every APP_ENV."""

    def test_cookie_attributes_by_environment(
        self,
        monkeypatch: pytest.MonkeyPatch,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        result: dict[str, Any] = {}
        for env in _VALID_ENVS:
            monkeypatch.setenv("APP_ENV", env)
            clear_settings_cache()

            set_resp = Response()
            set_session_cookie(set_resp, "dummy-session-id")

            clear_resp = Response()
            clear_session_cookie(clear_resp)

            result[env] = {
                "set": _parse_set_cookie(set_resp.headers["set-cookie"], redact_value=True),
                "clear": _parse_set_cookie(clear_resp.headers["set-cookie"], redact_value=False),
            }

        assert result == snapshot_json

    async def test_http_verify_and_logout_cookie_headers(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        email = f"cookie-http-{uuid.uuid4().hex[:8]}@example.com"
        ip_header = {"X-Forwarded-For": f"10.3.0.{uuid.uuid4().int % 250}"}
        in_memory_mailer.clear()

        ml_resp = await async_client.post(
            "/api/auth/magic-link", json={"email": email}, headers=ip_header
        )
        assert ml_resp.status_code == 202
        token = _extract_magic_token(in_memory_mailer, email)

        verify_resp = await async_client.post("/api/auth/verify", json={"token": token})
        assert verify_resp.status_code == 200
        cookie_val = verify_resp.cookies["session"]

        logout_resp = await async_client.post("/api/auth/logout", cookies={"session": cookie_val})
        assert logout_resp.status_code == 200

        assert {
            "app_env": "test",
            "verify_set_cookie": _parse_set_cookie(
                verify_resp.headers["set-cookie"], redact_value=True
            ),
            "logout_set_cookie": _parse_set_cookie(
                logout_resp.headers["set-cookie"], redact_value=False
            ),
        } == snapshot_json


class TestMagicLinkEnumerationParity:
    """Snapshot identical responses for existing and non-existing emails."""

    async def test_magic_link_response_identical_for_existing_and_new_email(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: async_sessionmaker[AsyncSession],
        snapshot_json: SnapshotAssertion,
    ) -> None:
        existing_email = f"existing-{uuid.uuid4().hex[:8]}@example.com"
        new_email = f"new-{uuid.uuid4().hex[:8]}@example.com"

        async with session_factory() as session:
            session.add(
                User(
                    email=existing_email,
                    display_name="Existing",
                    base_currency="EUR",
                    timezone="Europe/Madrid",
                )
            )
            await session.commit()

        in_memory_mailer.clear()
        existing_resp = await async_client.post(
            "/api/auth/magic-link",
            json={"email": existing_email},
            headers={"X-Forwarded-For": f"10.4.0.{uuid.uuid4().int % 250}"},
        )
        new_resp = await async_client.post(
            "/api/auth/magic-link",
            json={"email": new_email},
            headers={"X-Forwarded-For": f"10.4.1.{uuid.uuid4().int % 250}"},
        )

        # Responses must be byte-for-byte identical in status, JSON body, and header set
        assert existing_resp.status_code == new_resp.status_code == 202
        assert existing_resp.json() == new_resp.json()
        assert existing_resp.headers.get("content-type") == new_resp.headers.get("content-type")
        assert sorted(existing_resp.headers.keys()) == sorted(new_resp.headers.keys())
        assert "set-cookie" not in existing_resp.headers
        assert "set-cookie" not in new_resp.headers

        assert {
            "existing_email": {
                "status": existing_resp.status_code,
                "body": existing_resp.json(),
                "content_type": existing_resp.headers.get("content-type"),
                "header_names": sorted(existing_resp.headers.keys()),
            },
            "new_email": {
                "status": new_resp.status_code,
                "body": new_resp.json(),
                "content_type": new_resp.headers.get("content-type"),
                "header_names": sorted(new_resp.headers.keys()),
            },
        } == snapshot_json
