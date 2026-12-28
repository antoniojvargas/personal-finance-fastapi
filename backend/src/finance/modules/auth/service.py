from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from finance.core.clock import Clock, get_clock
from finance.core.config import get_settings
from finance.core.errors import Unauthorized
from finance.core.logging import get_logger
from finance.core.mail import Mailer, create_mailer
from finance.core.security import generate_token, hash_token
from finance.core.sessions import SessionManager, get_session_manager
from finance.modules.auth.models import LoginToken, User
from finance.modules.categories.service import CategoryService

logger = get_logger(__name__)


class AuthRepositoryProtocol(Protocol):
    """Repository contract required by AuthService."""

    async def get_user_by_email(self, email: str) -> User | None: ...

    async def create_user(
        self,
        email: str,
        display_name: str,
        base_currency: str = "EUR",
        timezone: str = "Europe/Madrid",
    ) -> User: ...

    async def create_login_token(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> LoginToken: ...

    async def consume_login_token(self, token_hash: str) -> LoginToken | None: ...


class AuthService:
    def __init__(
        self,
        repository: AuthRepositoryProtocol,
        mailer: Mailer | None = None,
        session_manager: SessionManager | None = None,
        category_service: CategoryService | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.repository = repository
        self.settings = get_settings()
        self.mailer = mailer or create_mailer()
        self.session_manager = session_manager or get_session_manager()
        self.category_service = category_service
        self.clock = clock or get_clock()

    async def request_magic_link(self, email: str) -> None:
        """Request a magic link. Always returns success to avoid user enumeration."""
        user = await self.repository.get_user_by_email(email)

        if user is None:
            user = await self.repository.create_user(
                email=email,
                display_name=email.split("@", maxsplit=1)[0],
            )
            logger.info("user_created_via_magic_link", user_id=str(user.id), email=email)

            # Create default categories for new user
            if self.category_service:
                await self.category_service.create_default_categories(user.id)

        token = generate_token(32)
        token_hash = hash_token(token)
        expires_at = self.clock.now() + timedelta(minutes=self.settings.magic_link_ttl_minutes)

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

        session_id = await self.session_manager.create_session(login_token.user_id)

        logger.info("session_created", user_id=str(login_token.user_id))
        return login_token.user_id, session_id

    async def validate_session(self, session_id: str) -> UUID | None:
        """Validate a session ID and return user_id if valid (sliding TTL)."""
        return await self.session_manager.validate_session(session_id)

    async def logout(self, session_id: str) -> bool:
        """Revoke a session."""
        return await self.session_manager.revoke_session(session_id)

    async def logout_all(self, user_id: UUID) -> int:
        """Revoke all sessions for a user."""
        return await self.session_manager.revoke_all_user_sessions(user_id)
