"""Add import_jobs.last_committed_batch and transactions.import_job_id

Revision ID: a1b2c3d4e5f6
Revises: 7c7cd9e8a2dc
Create Date: 2026-12-24 11:05:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "7c7cd9e8a2dc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add checkpoint column on import_jobs and provenance FK on transactions."""
    op.add_column(
        "import_jobs",
        sa.Column("last_committed_batch", sa.Integer(), server_default="-1", nullable=False),
    )
    op.add_column(
        "transactions",
        sa.Column("import_job_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index(
        "ix_transactions_import_job_id",
        "transactions",
        ["import_job_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_transactions_import_job_id_import_jobs",
        "transactions",
        "import_jobs",
        ["import_job_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Remove checkpoint column and transaction import_job_id FK."""
    op.drop_constraint(
        "fk_transactions_import_job_id_import_jobs",
        "transactions",
        type_="foreignkey",
    )
    op.drop_index("ix_transactions_import_job_id", table_name="transactions")
    op.drop_column("transactions", "import_job_id")
    op.drop_column("import_jobs", "last_committed_batch")
