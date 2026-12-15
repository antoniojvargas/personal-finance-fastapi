import uuid
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from finance.db.base import Base, IDTimestampMixin


class CategoryKind(str):
    EXPENSE = "expense"
    INCOME = "income"


class MatchType(StrEnum):
    CONTAINS = "contains"
    REGEX = "regex"


class CategoryRule(Base, IDTimestampMixin):
    __tablename__ = "category_rules"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pattern: Mapped[str] = mapped_column(String(500), nullable=False)
    match_type: Mapped[str] = mapped_column(String(20), nullable=False)  # contains | regex
    category_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    priority: Mapped[int] = mapped_column(nullable=False, default=0)

    user: Mapped["User"] = relationship(back_populates="rules", lazy="raise")
    category: Mapped["Category"] = relationship(back_populates="rules", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            "match_type IN ('contains', 'regex')",
            name="ck_category_rules_match_type_valid",
        ),
        Index("ix_category_rules_user_priority", "user_id", "priority"),
    )


class CategoryKind(str):
    EXPENSE = "expense"
    INCOME = "income"


class Category(Base, IDTimestampMixin):
    __tablename__ = "categories"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # expense | income

    user: Mapped["User"] = relationship(back_populates="categories", lazy="raise")
    parent: Mapped["Category | None"] = relationship(
        back_populates="children", remote_side="Category.id", lazy="raise"
    )
    children: Mapped[list["Category"]] = relationship(back_populates="parent", lazy="raise")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="category", lazy="raise"
    )
    budgets: Mapped[list["Budget"]] = relationship(back_populates="category", lazy="raise")
    rules: Mapped[list["CategoryRule"]] = relationship(back_populates="category", lazy="raise")

    __table_args__ = (
        # Unique constraint on (user_id, parent_id, name)
        # Note: For true case-insensitive uniqueness, a functional index on
        # lower(name) would be needed (requires PostgreSQL expression index).
        UniqueConstraint("user_id", "parent_id", "name", name="uq_categories_user_parent_name"),
        Index("ix_categories_user_kind", "user_id", "kind"),
    )
