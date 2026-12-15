import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from finance.db.base import Base, IDTimestampMixin


class Budget(Base, IDTimestampMixin):
    __tablename__ = "budgets"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)  # Always day 1
    limit_minor: Mapped[int] = mapped_column(nullable=False)

    user: Mapped["User"] = relationship(back_populates="budgets", lazy="raise")
    category: Mapped["Category"] = relationship(back_populates="budgets", lazy="raise")

    __table_args__ = (
        UniqueConstraint("category_id", "month", name="uq_budgets_category_month"),
        Index("ix_budgets_user_month", "user_id", "month"),
        # Ensure month is always the first day of the month
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="ck_budgets_month_day_one"),
    )
