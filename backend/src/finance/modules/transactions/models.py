import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from finance.db.base import Base, IDTimestampMixin


class Transaction(Base, IDTimestampMixin):
    __tablename__ = "transactions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    booked_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount_minor: Mapped[int] = mapped_column(
        nullable=False
    )  # Signed: positive = income, negative = expense.
    # Amount is stored as integer in minor units (cents) to avoid floating-point errors.
    # The sign indicates direction: positive = money in (income), negative = money out (expense).
    # Currency is NOT stored here; it lives on the Account (account.currency).
    # This prevents mixing currencies in a single transaction and ensures consistency:
    # all amounts in an account share the same currency by definition.
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    transfer_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    import_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("import_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="transactions", lazy="raise")
    account: Mapped["Account"] = relationship(back_populates="transactions", lazy="raise")
    category: Mapped["Category | None"] = relationship(back_populates="transactions", lazy="raise")

    __table_args__ = (
        UniqueConstraint("account_id", "import_hash", name="uq_transactions_account_import_hash"),
        Index("ix_transactions_user_booked", "user_id", "booked_on"),
        Index("ix_transactions_user_category", "user_id", "category_id"),
        Index(
            "ix_transactions_user_booked_id_desc",
            "user_id",
            booked_on.desc(),
            text("id DESC"),
        ),
        Index(
            "ix_transactions_account_booked_id_desc",
            "account_id",
            booked_on.desc(),
            text("id DESC"),
        ),
        Index(
            "ix_transactions_user_category_booked_id_desc",
            "user_id",
            "category_id",
            booked_on.desc(),
            text("id DESC"),
        ),
        Index(
            "ix_transactions_user_uncategorized_booked_id_desc",
            "user_id",
            booked_on.desc(),
            text("id DESC"),
            postgresql_where=text("category_id IS NULL"),
        ),
        Index(
            "ix_transactions_description_trgm",
            "description",
            postgresql_using="gin",
            postgresql_ops={"description": "gin_trgm_ops"},
        ),
    )
