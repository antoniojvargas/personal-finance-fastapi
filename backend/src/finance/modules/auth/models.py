import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from finance.db.base import Base, IDTimestampMixin
from finance.modules.imports.models import ImportJob


class User(Base, IDTimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    timezone: Mapped[str] = mapped_column(String(50), nullable=False, default="Europe/Madrid")

    @validates("email")
    def _validate_email(self, key: str, email: str) -> str:
        """Ensure email is stored in lowercase."""
        return email.lower().strip()

    # Relationships
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", lazy="raise")
    categories: Mapped[list["Category"]] = relationship(back_populates="user", lazy="raise")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="user", lazy="raise")
    budgets: Mapped[list["Budget"]] = relationship(back_populates="user", lazy="raise")
    rules: Mapped[list["CategoryRule"]] = relationship(back_populates="user", lazy="raise")
    import_jobs: Mapped[list["ImportJob"]] = relationship(back_populates="user", lazy="raise")
    login_tokens: Mapped[list["LoginToken"]] = relationship(back_populates="user", lazy="raise")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user", lazy="raise")


class LoginToken(Base, IDTimestampMixin):
    __tablename__ = "login_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="login_tokens", lazy="raise")


class Session(Base, IDTimestampMixin):
    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)

    user: Mapped["User"] = relationship(back_populates="sessions", lazy="raise")

    __table_args__ = (Index("ix_sessions_user_expires", "user_id", "expires_at"),)
