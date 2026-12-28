"""Add proven transaction query indexes (composite DESC, partial, pg_trgm).

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-28 10:20:00.000000

Note: Enables PostgreSQL's built-in ``pg_trgm`` extension for trigram GIN
indexing on ``transactions.description`` (``ILIKE '%...%'`` searches).
See ``docs/perf/explain-plans.md`` for the before/after ``EXPLAIN (ANALYZE, BUFFERS)``
plans captured against seed x50 (6,700 transactions).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable pg_trgm and create transaction indexes verified by EXPLAIN ANALYZE."""
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "ix_transactions_user_booked_id_desc",
        "transactions",
        ["user_id", sa.text("booked_on DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_transactions_account_booked_id_desc",
        "transactions",
        ["account_id", sa.text("booked_on DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_transactions_user_category_booked_id_desc",
        "transactions",
        ["user_id", "category_id", sa.text("booked_on DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_transactions_user_uncategorized_booked_id_desc",
        "transactions",
        ["user_id", sa.text("booked_on DESC"), sa.text("id DESC")],
        unique=False,
        postgresql_where=sa.text("category_id IS NULL"),
    )
    op.create_index(
        "ix_transactions_description_trgm",
        "transactions",
        ["description"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"description": "gin_trgm_ops"},
    )


def downgrade() -> None:
    """Drop transaction indexes added in this revision (leaves pg_trgm extension in place)."""
    op.drop_index("ix_transactions_description_trgm", table_name="transactions")
    op.drop_index(
        "ix_transactions_user_uncategorized_booked_id_desc",
        table_name="transactions",
    )
    op.drop_index(
        "ix_transactions_user_category_booked_id_desc",
        table_name="transactions",
    )
    op.drop_index(
        "ix_transactions_account_booked_id_desc",
        table_name="transactions",
    )
    op.drop_index(
        "ix_transactions_user_booked_id_desc",
        table_name="transactions",
    )
