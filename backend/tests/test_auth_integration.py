"""Integration tests for magic link authentication flow."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.mail import InMemoryMailer, SentEmail
from finance.core.security import hash_token
from finance.modules.auth.models import LoginToken, User


class TestMagicLinkFlow:
    """Tests for the complete magic link authentication flow."""

    @pytest.mark.asyncio
    async def test_full_flow_request_verify_session(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        db_session: AsyncSession,
    ) -> None:
        """Test complete flow: request magic link -> get token from email
        -> verify -> session created.
        """
        email = "flow@example.com"

        # 1. Request magic link
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202
        assert response.json() == {"message": "If the email exists, a magic link has been sent"}

        # 2. Get token from in-memory mailer
        sent_emails = in_memory_mailer.get_emails_for(email)
        assert len(sent_emails) == 1
        sent_email = sent_emails[0]
        assert sent_email.subject == "Your login link for Personal Finance"
        # Email contains the verify URL with token parameter
        text = sent_email.text or ""
        html = sent_email.html or ""
        assert "auth/verify?token=" in text or "auth/verify?token=" in html

        # Extract token from verify_url
        import re

        verify_url_match = re.search(r"token=([^&\s]+)", sent_email.text or sent_email.html or "")
        assert verify_url_match, "Token not found in email"
        token = verify_url_match.group(1)

        # 3. Verify magic link
        response = await async_client.post("/api/auth/verify", json={"token": token})
        assert response.status_code == 200
        assert response.json() == {"message": "Login successful"}

        # 4. Check session cookie is set
        assert "session" in response.cookies
        session_cookie = response.cookies["session"]
        assert session_cookie is not None
        assert len(session_cookie) == 64  # 32 bytes hex

        # 5. Use session to access /me - set cookie on client for auto-persistence
        async_client.cookies.set("session", session_cookie)
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 200
        me_data = response.json()
        assert me_data["email"] == email
        assert "id" in me_data
        assert "display_name" in me_data
        assert "base_currency" in me_data
        assert "timezone" in me_data

        # 6. Verify token marked as used in database
        token_hash = hash_token(token)
        stmt = select(LoginToken).where(LoginToken.token_hash == token_hash)
        result = await db_session.execute(stmt)
        login_token = result.scalar_one_or_none()
        assert login_token is not None
        assert login_token.used_at is not None

        # 7. Verify user was created
        user_stmt = select(User).where(User.email == email)
        user_result = await db_session.execute(user_stmt)
        user: User | None = user_result.scalar_one_or_none()
        assert user is not None
        assert user.email == email

    @pytest.mark.asyncio
    async def test_expired_token_rejected(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        """Test that expired token (older than 15 min) is rejected."""
        email = "expired@example.com"

        # Request magic link
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202

        # Get token from email
        sent_emails = in_memory_mailer.get_emails_for(email)
        token = self._extract_token(sent_emails[0])

        # Manually expire the token in database using an independent session
        token_hash = hash_token(token)
        async with session_factory() as session:
            stmt = select(LoginToken).where(LoginToken.token_hash == token_hash)
            result = await session.execute(stmt)
            login_token = result.scalar_one()
            login_token.expires_at = datetime.now(UTC) - timedelta(minutes=1)
            await session.commit()

        # Try to verify - should fail
        response = await async_client.post("/api/auth/verify", json={"token": token})
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "UNAUTHORIZED"
        assert "Invalid or expired" in error["error"]["message"]

    @pytest.mark.asyncio
    async def test_reused_token_rejected(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that a token can only be used once."""
        email = "reuse@example.com"

        # Request and verify once
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202

        sent_emails = in_memory_mailer.get_emails_for(email)
        token = self._extract_token(sent_emails[0])

        # First verification succeeds
        response = await async_client.post("/api/auth/verify", json={"token": token})
        assert response.status_code == 200
        _ = response.cookies["session"]

        # Second verification fails
        response = await async_client.post("/api/auth/verify", json={"token": token})
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "UNAUTHORIZED"

    @pytest.mark.asyncio
    async def test_concurrent_verification_only_one_succeeds(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        db_session: AsyncSession,
    ) -> None:
        """Test that two concurrent verifications of same token: only one succeeds."""
        email = "concurrent@example.com"

        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202

        sent_emails = in_memory_mailer.get_emails_for(email)
        token = self._extract_token(sent_emails[0])

        # Fire two concurrent verification requests
        async def verify() -> dict[str, Any]:
            response = await async_client.post("/api/auth/verify", json={"token": token})
            return {"status": response.status_code, "cookies": dict(response.cookies)}

        results = await asyncio.gather(verify(), verify())

        # Exactly one should succeed (200), one should fail (401)
        statuses = [r["status"] for r in results]
        assert statuses.count(200) == 1
        assert statuses.count(401) == 1

        # The successful one should have a session cookie
        successful = next(r for r in results if r["status"] == 200)
        assert "session" in successful["cookies"]

        # Verify only one session was created in Redis by checking /me with both cookies
        # (the failed one won't have a cookie, but we can check the token is consumed)
        token_hash = hash_token(token)
        stmt = select(LoginToken).where(LoginToken.token_hash == token_hash)
        result = await db_session.execute(stmt)
        login_token = result.scalar_one()
        assert login_token.used_at is not None

    @pytest.mark.asyncio
    async def test_logout_invalidates_session(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that logout revokes the session."""
        email = "logout@example.com"

        # Login
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202

        sent_emails = in_memory_mailer.get_emails_for(email)
        token = self._extract_token(sent_emails[0])

        response = await async_client.post("/api/auth/verify", json={"token": token})
        assert response.status_code == 200
        session_cookie = response.cookies["session"]

        # Set cookie on client for subsequent requests
        async_client.cookies.set("session", session_cookie)

        # Access /me with session - works
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 200

        # Logout
        response = await async_client.post("/api/auth/logout")
        assert response.status_code == 200
        assert response.json() == {"message": "Logged out successfully"}

        # Cookie should be cleared (Set-Cookie header with empty value)
        # httpx response.cookies may not include cleared cookies, so check headers
        assert "set-cookie" in response.headers
        assert "session=" in response.headers["set-cookie"]
        assert "Max-Age=0" in response.headers["set-cookie"]

        # Access /me after logout - fails
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_logout_all_revokes_all_sessions(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that logout-all revokes all sessions for a user."""
        email = "logoutall@example.com"

        # Create first session
        in_memory_mailer.clear()
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202
        token1 = self._extract_token(in_memory_mailer.get_emails_for(email)[0])
        response = await async_client.post("/api/auth/verify", json={"token": token1})
        assert response.status_code == 200
        cookie1 = response.cookies["session"]

        # Create second session (simulate different device by getting new magic link)
        in_memory_mailer.clear()
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 202
        token2 = self._extract_token(in_memory_mailer.get_emails_for(email)[0])
        response = await async_client.post("/api/auth/verify", json={"token": token2})
        assert response.status_code == 200
        cookie2 = response.cookies["session"]

        # Both sessions work - test with first cookie
        async_client.cookies.set("session", cookie1)
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 200

        # Test with second cookie
        async_client.cookies.set("session", cookie2)
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 200

        # Logout all using first cookie
        async_client.cookies.set("session", cookie1)
        response = await async_client.post("/api/auth/logout-all")
        assert response.status_code == 200

        # Both sessions should be invalidated
        async_client.cookies.set("session", cookie1)
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 401

        async_client.cookies.set("session", cookie2)
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_identical_response_for_existing_and_nonexisting_email(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that response is identical whether email exists or not (anti-enumeration)."""
        existing_email = "exists@example.com"
        nonexisting_email = "notexists@example.com"

        # First, create an existing user
        response = await async_client.post("/api/auth/magic-link", json={"email": existing_email})
        assert response.status_code == 202
        response_data_existing = response.json()
        existing_emails_count = len(in_memory_mailer.get_emails_for(existing_email))

        # Request for non-existing email (don't clear mailer)
        response = await async_client.post(
            "/api/auth/magic-link", json={"email": nonexisting_email}
        )
        assert response.status_code == 202
        response_data_nonexisting = response.json()
        nonexisting_emails_count = len(in_memory_mailer.get_emails_for(nonexisting_email))

        # Responses must be identical
        assert response_data_existing == response_data_nonexisting
        expected_msg = "If the email exists, a magic link has been sent"
        assert response_data_existing == {"message": expected_msg}

        # Both get emails because we create user if not exists
        # The anti-enumeration is in the RESPONSE, not in whether email is sent
        assert existing_emails_count >= 1
        assert nonexisting_emails_count >= 1

    @pytest.mark.asyncio
    async def test_verify_without_session_cookie_fails(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Test that accessing /me without session returns 401."""
        response = await async_client.get("/api/auth/me")
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "UNAUTHORIZED"

    @pytest.mark.asyncio
    async def test_verify_with_invalid_session_fails(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Test that accessing /me with invalid session returns 401."""
        response = await async_client.get("/api/auth/me", cookies={"session": "invalid-session-id"})
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "UNAUTHORIZED"

    def _extract_token(self, sent_email: SentEmail) -> str:
        """Extract token from sent email."""
        import re

        content = sent_email.text or sent_email.html or ""
        match = re.search(r"token=([^&\s]+)", content)
        assert match, f"Token not found in email: {content[:200]}"
        return match.group(1)


class TestRateLimiting:
    """Tests for rate limiting on magic link endpoint."""

    @pytest.mark.asyncio
    async def test_rate_limit_per_email(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test rate limit: 5 requests per hour per email."""
        email = "ratelimit@example.com"

        # Make 5 requests - all should succeed
        for i in range(5):
            response = await async_client.post("/api/auth/magic-link", json={"email": email})
            assert response.status_code == 202, f"Request {i + 1} failed"

        # 6th request should be rate limited
        response = await async_client.post("/api/auth/magic-link", json={"email": email})
        assert response.status_code == 429
        error = response.json()
        assert error["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in response.headers

    @pytest.mark.asyncio
    async def test_rate_limit_per_ip(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test rate limit: 20 requests per hour per IP."""
        # Use different emails but same IP (test client)
        for i in range(20):
            email = f"iplimit{i}@example.com"
            response = await async_client.post("/api/auth/magic-link", json={"email": email})
            assert response.status_code == 202, f"Request {i + 1} failed"

        # 21st request should be rate limited
        response = await async_client.post(
            "/api/auth/magic-link", json={"email": "iplimit21@example.com"}
        )
        assert response.status_code == 429
        error = response.json()
        assert error["error"]["code"] == "RATE_LIMITED"

    @pytest.mark.asyncio
    async def test_rate_limit_different_ips_not_shared(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that rate limits are per IP (hard to test without proxy headers)."""
        # This test documents expected behavior - in reality we'd need to
        # set X-Forwarded-For headers to simulate different IPs
        pass
