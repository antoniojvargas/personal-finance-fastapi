"""Reports repository with SQL aggregations for spending and cashflow reports."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.accounts.models import Account
from finance.modules.categories.models import Category
from finance.modules.transactions.models import Transaction


class ReportsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_spending_report(
        self,
        user_id: UUID,
        from_date: date,
        to_date: date,
        group_by: str,  # "category" or "month"
        currency: str | None = None,
    ) -> list[dict]:
        """
        Get spending report grouped by category or month.

        Returns list of dicts with: group, amount_minor, count, currency
        """
        # Base query for expense transactions (negative amounts)
        base_stmt = (
            select(
                Transaction.id,
                Transaction.amount_minor,
                Transaction.booked_on,
                Transaction.category_id,
                Category.name.label("category_name"),
                Account.currency.label("account_currency"),
            )
            .select_from(Transaction)
            .join(Account, Account.id == Transaction.account_id)
            .outerjoin(Category, Category.id == Transaction.category_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.amount_minor < 0,  # Only expenses
                Transaction.booked_on >= from_date,
                Transaction.booked_on <= to_date,
            )
        )

        if currency:
            base_stmt = base_stmt.where(Account.currency == currency)

        result = await self.session.execute(base_stmt)
        transactions = list(result.all())

        # Group in Python (could be done in SQL but this is more flexible for mixed currencies)
        def default_dict():
            return {"amount_minor": 0, "count": 0, "currency": ""}

        grouped: dict[tuple[str, str], dict] = defaultdict(default_dict)

        for txn in transactions:
            txn_currency = txn.account_currency or "UNKNOWN"

            if group_by == "category":
                group_key = (txn.category_name or "Uncategorized", txn_currency)
            else:  # month
                month_str = txn.booked_on.strftime("%Y-%m")
                group_key = (month_str, txn_currency)

            # Store as positive amount (expenses are negative)
            amount = -txn.amount_minor
            grouped[group_key]["amount_minor"] += amount
            grouped[group_key]["count"] += 1
            grouped[group_key]["currency"] = txn_currency

        # Convert to list and sort
        result = [
            {
                "group": f"{k[0]} ({k[1]})",
                "amount_minor": v["amount_minor"],
                "count": v["count"],
                "currency": v["currency"],
            }
            for k, v in grouped.items()
        ]

        # Sort by amount descending
        result.sort(key=lambda x: x["amount_minor"], reverse=True)

        return result

    async def get_cashflow_report(
        self,
        user_id: UUID,
        months: int,
        currency: str | None = None,
        reference_date: date | None = None,
    ) -> list[dict]:
        """
        Get cashflow report for the last N months.

        Returns list of dicts with: month, income_minor, expense_minor, net_minor, currency
        """

        # Calculate date range
        ref = reference_date or date.today()
        start_date = date(ref.year, ref.month, 1)

        # Go back N months
        for _ in range(months - 1):
            if start_date.month == 1:
                start_date = date(start_date.year - 1, 12, 1)
            else:
                start_date = date(start_date.year, start_date.month - 1, 1)

        # Get all transactions in date range
        base_stmt = (
            select(
                Transaction.id,
                Transaction.amount_minor,
                Transaction.booked_on,
                Account.currency.label("account_currency"),
            )
            .select_from(Transaction)
            .join(Account, Account.id == Transaction.account_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.booked_on >= start_date,
            )
        )

        if currency:
            base_stmt = base_stmt.where(Account.currency == currency)

        result = await self.session.execute(base_stmt)
        transactions = list(result.all())

        # Group by month and currency
        grouped: dict[tuple[str, str], dict] = defaultdict(
            lambda: {"income_minor": 0, "expense_minor": 0}
        )

        for txn in transactions:
            txn_currency = txn.account_currency or "UNKNOWN"
            month_str = txn.booked_on.strftime("%Y-%m")
            key = (month_str, txn_currency)

            if txn.amount_minor > 0:
                grouped[key]["income_minor"] += txn.amount_minor
            else:
                grouped[key]["expense_minor"] += -txn.amount_minor

        # Build result for each month in range
        result = []
        current = start_date
        for _ in range(months):
            month_str = current.strftime("%Y-%m")

            # Get all currencies for this month
            month_currencies = set()
            for (m, c), _ in grouped.items():
                if m == month_str:
                    month_currencies.add(c)

            result.extend(self._build_month_result(month_str, month_currencies, grouped))

            # Move to next month
            current = self._next_month(current)

        # Sort by month ascending
        result.sort(key=lambda x: (x["month"], x["currency"]))
        return result

    def _build_month_result(
        self, month_str: str, currencies: set[str], grouped: dict
    ) -> list[dict]:
        """Build result entries for a single month."""
        if not currencies:
            return [
                {
                    "month": month_str,
                    "income_minor": 0,
                    "expense_minor": 0,
                    "net_minor": 0,
                    "currency": "EUR",
                }
            ]

        result = []
        for curr in sorted(currencies):
            key = (month_str, curr)
            v = grouped[key]
            result.append(
                {
                    "month": month_str,
                    "income_minor": v["income_minor"],
                    "expense_minor": v["expense_minor"],
                    "net_minor": v["income_minor"] - v["expense_minor"],
                    "currency": curr,
                }
            )
        return result

    def _next_month(self, d: date) -> date:
        """Get the first day of the next month."""
        if d.month == 12:
            return date(d.year + 1, 1, 1)
        return date(d.year, d.month + 1, 1)
