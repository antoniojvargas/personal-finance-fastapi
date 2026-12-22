from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.clock import Clock, get_clock
from finance.modules.auth.models import LoginToken, Session, User


class AuthRepository:
    def __init__(self, session: AsyncSession, clock: Clock | None = None) -> None:
        self.session = session
        self.clock = clock or get_clock()

    async def get_user_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email.lower())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_user(
        self,
        email: str,
        display_name: str,
        base_currency: str = "EUR",
        timezone: str = "Europe/Madrid",
    ) -> User:
        user = User(
            email=email.lower(),
            display_name=display_name,
            base_currency=base_currency,
            timezone=timezone,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def create_login_token(
        self, user_id: UUID, token_hash: str, expires_at: datetime
    ) -> LoginToken:
        token = LoginToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
        self.session.add(token)
        await self.session.flush()
        return token

    async def consume_login_token(self, token_hash: str) -> LoginToken | None:
        """Atomically mark token as used if not already used and not expired."""
        now = self.clock.now()
        stmt = (
            update(LoginToken)
            .where(
                LoginToken.token_hash == token_hash,
                LoginToken.used_at.is_(None),
                LoginToken.expires_at > now,
            )
            .values(used_at=now)
            .returning(LoginToken)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_session(
        self,
        user_id: UUID,
        session_hash: str,
        expires_at: datetime,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> Session:
        session = Session(
            user_id=user_id,
            session_hash=session_hash,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.session.add(session)
        await self.session.flush()
        return session

    async def get_session(self, session_hash: str) -> Session | None:
        stmt = select(Session).where(
            Session.session_hash == session_hash,
            Session.revoked_at.is_(None),
            Session.expires_at > self.clock.now(),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke_session(self, session_hash: str) -> bool:
        stmt = (
            update(Session)
            .where(Session.session_hash == session_hash, Session.revoked_at.is_(None))
            .values(revoked_at=self.clock.now())
        )
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def revoke_all_user_sessions(self, user_id: UUID) -> int:
        stmt = (
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=self.clock.now())
        )
        result = await self.session.execute(stmt)
        return result.rowcount

    async def delete_expired_sessions(self) -> int:
        stmt = delete(Session).where(Session.expires_at <= self.clock.now())
        result = await self.session.execute(stmt)
        return result.rowcount

    async def delete_expired_login_tokens(self) -> int:
        stmt = delete(LoginToken).where(LoginToken.expires_at <= self.clock.now())
        result = await self.session.execute(stmt)
        return result.rowcount
