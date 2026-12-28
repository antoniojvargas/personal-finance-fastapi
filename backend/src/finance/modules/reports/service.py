"""Reports service layer."""

from __future__ import annotations

from datetime import date
from typing import Protocol
from uuid import UUID

from finance.core.errors import ValidationError
from finance.core.logging import get_logger

logger = get_logger(__name__)


class ReportsRepositoryProtocol(Protocol):
    """Repository contract required by ReportsService."""

    async def get_spending_report(
        self,
        user_id: UUID,
        from_date: date,
        to_date: date,
        group_by: str,
        currency: str | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]: ...

    async def get_cashflow_report(
        self,
        user_id: UUID,
        months: int,
        currency: str | None = None,
        reference_date: date | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]: ...


class ReportsService:
    def __init__(self, repository: ReportsRepositoryProtocol) -> None:
        self.repository = repository

    async def get_spending_report(
        self,
        user_id: UUID,
        from_date: date,
        to_date: date,
        group_by: str,
        currency: str | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]:
        """
        Get spending report grouped by category or month.

        Args:
            user_id: User ID
            from_date: Start date (inclusive)
            to_date: End date (inclusive)
            group_by: "category" or "month"
            currency: Optional currency filter (ISO 4217)
            user_tz: User's IANA timezone name

        Returns:
            List of dicts with group, amount_minor, count, currency
        """
        if from_date > to_date:
            raise ValidationError("from_date must be before or equal to to_date")
        if group_by not in ("category", "month"):
            raise ValidationError("group_by must be 'category' or 'month'")

        return await self.repository.get_spending_report(
            user_id, from_date, to_date, group_by, currency, user_tz=user_tz
        )

    async def get_cashflow_report(
        self,
        user_id: UUID,
        months: int,
        currency: str | None = None,
        reference_date: date | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]:
        """
        Get cashflow report for the last N months.

        Args:
            user_id: User ID
            months: Number of months to include (1-60)
            currency: Optional currency filter (ISO 4217)
            reference_date: Reference date for calculating months (defaults to today)
            user_tz: User's IANA timezone name

        Returns:
            List of dicts with month, income_minor, expense_minor, net_minor, currency
        """
        if months < 1 or months > 60:
            raise ValidationError("months must be between 1 and 60")

        return await self.repository.get_cashflow_report(
            user_id, months, currency, reference_date, user_tz=user_tz
        )
