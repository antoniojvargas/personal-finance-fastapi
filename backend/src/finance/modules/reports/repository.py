"""Reports repository with SQL aggregations for spending and cashflow reports."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.clock import Clock, get_clock
from finance.db.time import effective_local_date_expr
from finance.modules.accounts.models import Account
from finance.modules.categories.models import Category
from finance.modules.transactions.models import Transaction


class ReportsRepository:
    def __init__(self, session: AsyncSession, clock: Clock | None = None) -> None:
        self.session = session
        self.clock = clock or get_clock()

    async def get_spending_report(
        self,
        user_id: UUID,
        from_date: date,
        to_date: date,
        group_by: str,  # "category" or "month"
        currency: str | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]:
        """
        Get spending report grouped in SQL by category or local month.

        Returns list of dicts with: group, amount_minor, count, currency
        """
        effective_date = effective_local_date_expr(
            Transaction.booked_on,
            Transaction.created_at,
            user_tz,
        )
        group_expr = (
            func.coalesce(Category.name, "Uncategorized")
            if group_by == "category"
            else func.to_char(effective_date, "YYYY-MM")
        ).label("group_key")
        amount_sum = func.coalesce(func.sum(-Transaction.amount_minor), 0).label("amount_minor")
        txn_count = func.count(Transaction.id).label("count")

        stmt = (
            select(
                group_expr,
                Account.currency.label("account_currency"),
                amount_sum,
                txn_count,
            )
            .select_from(Transaction)
            .join(Account, Account.id == Transaction.account_id)
            .outerjoin(Category, Category.id == Transaction.category_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.amount_minor < 0,  # Only expenses
                effective_date >= from_date,
                effective_date <= to_date,
            )
            .group_by(group_expr, Account.currency)
            .order_by(amount_sum.desc())
        )

        if currency:
            stmt = stmt.where(Account.currency == currency)

        result = await self.session.execute(stmt)
        return [
            {
                "group": f"{row.group_key} ({row.account_currency or 'UNKNOWN'})",
                "amount_minor": int(row.amount_minor),
                "count": int(row.count),
                "currency": row.account_currency or "UNKNOWN",
            }
            for row in result.all()
        ]

    async def get_cashflow_report(
        self,
        user_id: UUID,
        months: int,
        currency: str | None = None,
        reference_date: date | None = None,
        user_tz: str = "UTC",
    ) -> list[dict]:
        """
        Get cashflow report for the last N months in the user's timezone.

        Returns list of dicts with: month, income_minor, expense_minor, net_minor, currency
        """
        ref = reference_date or self.clock.today(user_tz)
        start_date = date(ref.year, ref.month, 1)

        # Go back N months
        for _ in range(months - 1):
            if start_date.month == 1:
                start_date = date(start_date.year - 1, 12, 1)
            else:
                start_date = date(start_date.year, start_date.month - 1, 1)

        effective_date = effective_local_date_expr(
            Transaction.booked_on,
            Transaction.created_at,
            user_tz,
        )
        month_expr = func.to_char(effective_date, "YYYY-MM").label("month")
        income_sum = func.coalesce(
            func.sum(case((Transaction.amount_minor > 0, Transaction.amount_minor), else_=0)),
            0,
        ).label("income_minor")
        expense_sum = func.coalesce(
            func.sum(case((Transaction.amount_minor < 0, -Transaction.amount_minor), else_=0)),
            0,
        ).label("expense_minor")

        stmt = (
            select(
                month_expr,
                Account.currency.label("account_currency"),
                income_sum,
                expense_sum,
            )
            .select_from(Transaction)
            .join(Account, Account.id == Transaction.account_id)
            .where(
                Transaction.user_id == user_id,
                effective_date >= start_date,
            )
            .group_by(month_expr, Account.currency)
        )

        if currency:
            stmt = stmt.where(Account.currency == currency)

        result = await self.session.execute(stmt)

        grouped: dict[tuple[str, str], dict[str, int]] = defaultdict(
            lambda: {"income_minor": 0, "expense_minor": 0}
        )
        for row in result.all():
            txn_currency = row.account_currency or "UNKNOWN"
            key = (row.month, txn_currency)
            grouped[key]["income_minor"] += int(row.income_minor)
            grouped[key]["expense_minor"] += int(row.expense_minor)

        # Build result for each month in range
        items: list[dict] = []
        current = start_date
        for _ in range(months):
            month_str = current.strftime("%Y-%m")
            month_currencies = {c for (m, c) in grouped if m == month_str}
            items.extend(self._build_month_result(month_str, month_currencies, grouped))
            current = self._next_month(current)

        # Sort by month ascending
        items.sort(key=lambda x: (x["month"], x["currency"]))
        return items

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
