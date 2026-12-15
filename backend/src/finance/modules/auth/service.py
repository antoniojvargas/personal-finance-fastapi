from datetime import UTC, datetime, timedelta
from uuid import UUID

from finance.core.config import get_settings
from finance.core.errors import Unauthorized
from finance.core.logging import get_logger
from finance.core.mail import Mailer, create_mailer
from finance.core.security import generate_token, hash_session_id, hash_token
from finance.modules.auth.repository import AuthRepository

logger = get_logger(__name__)


class AuthService:
    def __init__(self, repository: AuthRepository, mailer: Mailer | None = None) -> None:
        self.repository = repository
        self.settings = get_settings()
        self.mailer = mailer or create_mailer()

    async def request_magic_link(self, email: str) -> None:
        """Request a magic link. Always returns success to avoid user enumeration."""
        user = await self.repository.get_user_by_email(email)

        if user is None:
            user = await self.repository.create_user(
                email=email,
                display_name=email.split("@", maxsplit=1)[0],
            )
            logger.info("user_created_via_magic_link", user_id=str(user.id), email=email)

        token = generate_token(32)
        token_hash = hash_token(token)
        expires_at = datetime.now(UTC) + timedelta(minutes=self.settings.magic_link_ttl_minutes)

        await self.repository.create_login_token(user.id, token_hash, expires_at)

        await self.mailer.send_magic_link(email, token)
        logger.info("magic_link_sent", user_id=str(user.id), email=email)

    async def verify_magic_link(self, token: str) -> tuple[UUID, str]:
        """Verify a magic link token and create a session. Returns (user_id, session_id)."""
        token_hash = hash_token(token)
        login_token = await self.repository.consume_login_token(token_hash)

        if login_token is None:
            logger.warning("magic_link_invalid_or_expired", token_hash=token_hash[:8])
            raise Unauthorized("Invalid or expired magic link")

        session_id = generate_token(32)
        session_hash = hash_session_id(session_id)
        expires_at = datetime.now(UTC) + timedelta(days=self.settings.session_ttl_days)

        await self.repository.create_session(login_token.user_id, session_hash, expires_at)

        logger.info("session_created", user_id=str(login_token.user_id))
        return login_token.user_id, session_id

    async def validate_session(self, session_id: str) -> UUID | None:
        """Validate a session ID and return user_id if valid."""
        session_hash = hash_session_id(session_id)
        session = await self.repository.get_session(session_hash)

        if session is None:
            return None

        return session.user_id

    async def logout(self, session_id: str) -> bool:
        """Revoke a session."""
        session_hash = hash_session_id(session_id)
        return await self.repository.revoke_session(session_hash)

    async def logout_all(self, user_id: UUID) -> int:
        """Revoke all sessions for a user."""
        return await self.repository.revoke_all_user_sessions(user_id)

    async def cleanup_expired(self) -> tuple[int, int]:
        """Clean up expired sessions and login tokens."""
        sessions = await self.repository.delete_expired_sessions()
        tokens = await self.repository.delete_expired_login_tokens()
        return sessions, tokens
