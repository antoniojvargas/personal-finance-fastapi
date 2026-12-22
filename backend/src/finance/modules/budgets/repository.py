from datetime import date
from uuid import UUID

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.db.time import effective_local_date_expr
from finance.modules.budgets.models import Budget
from finance.modules.categories.models import Category
from finance.modules.transactions.models import Transaction


class BudgetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self, user_id: UUID, category_id: UUID, month: date, limit_minor: int
    ) -> Budget:
        budget = Budget(
            user_id=user_id, category_id=category_id, month=month, limit_minor=limit_minor
        )
        self.session.add(budget)
        await self.session.flush()
        return budget

    async def get_by_id(self, budget_id: UUID, user_id: UUID) -> Budget | None:
        stmt = select(Budget).where(Budget.id == budget_id, Budget.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_user_month(self, user_id: UUID, month: date) -> list[Budget]:
        stmt = select(Budget).where(Budget.user_id == user_id, Budget.month == month)
        stmt = stmt.order_by(Budget.category_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update(self, budget_id: UUID, user_id: UUID, limit_minor: int) -> Budget | None:
        stmt = (
            update(Budget)
            .where(Budget.id == budget_id, Budget.user_id == user_id)
            .values(limit_minor=limit_minor)
            .returning(Budget)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete(self, budget_id: UUID, user_id: UUID) -> bool:
        stmt = delete(Budget).where(Budget.id == budget_id, Budget.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def get_budget_with_spending(
        self, user_id: UUID, month: date, user_tz: str = "UTC"
    ) -> list[dict]:
        """Get budgets with calculated spending for a month.

        The month boundaries are calculated in the user's timezone.
        """
        # Calculate month boundaries in the user's timezone via AT TIME ZONE
        start_of_month = date(month.year, month.month, 1)
        if month.month == 12:
            end_of_month = date(month.year + 1, 1, 1)
        else:
            end_of_month = date(month.year, month.month + 1, 1)

        effective_date = effective_local_date_expr(
            Transaction.booked_on,
            Transaction.created_at,
            user_tz,
        )

        stmt = (
            select(
                Budget.id,
                Budget.category_id,
                Category.name.label("category_name"),
                Budget.limit_minor,
                func.coalesce(
                    func.sum(
                        case(
                            (Transaction.amount_minor < 0, -Transaction.amount_minor),
                            else_=0,
                        )
                    ),
                    0,
                ).label("spent_minor"),
                Budget.created_at,
                Budget.updated_at,
            )
            .select_from(Budget)
            .join(Category, Category.id == Budget.category_id)
            .outerjoin(
                Transaction,
                (Transaction.category_id == Budget.category_id)
                & (Transaction.user_id == Budget.user_id)
                & (effective_date >= start_of_month)
                & (effective_date < end_of_month),
            )
            .where(Budget.user_id == user_id, Budget.month == month)
            .group_by(
                Budget.id,
                Budget.category_id,
                Category.name,
                Budget.limit_minor,
                Budget.created_at,
                Budget.updated_at,
            )
        )
        result = await self.session.execute(stmt)
        return [
            {
                "id": str(row.id),
                "category_id": str(row.category_id),
                "category_name": row.category_name,
                "limit_minor": row.limit_minor,
                "spent_minor": row.spent_minor or 0,
                "created_at": row.created_at.isoformat() if row.created_at else "",
                "updated_at": row.updated_at.isoformat() if row.updated_at else "",
            }
            for row in result
        ]
