from datetime import date
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.budgets.models import Budget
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

    async def get_budget_with_spending(self, user_id: UUID, month: date) -> list[dict]:
        """Get budgets with calculated spending for a month."""
        from sqlalchemy import case

        start_of_month = date(month.year, month.month, 1)
        if month.month == 12:
            end_of_month = date(month.year + 1, 1, 1)
        else:
            end_of_month = date(month.year, month.month + 1, 1)

        stmt = (
            select(
                Budget.id,
                Budget.category_id,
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
            )
            .select_from(Budget)
            .outerjoin(
                Transaction,
                (Transaction.category_id == Budget.category_id)
                & (Transaction.user_id == Budget.user_id)
                & (Transaction.booked_on >= start_of_month)
                & (Transaction.booked_on < end_of_month),
            )
            .where(Budget.user_id == user_id, Budget.month == month)
            .group_by(Budget.id, Budget.category_id, Budget.limit_minor)
        )
        result = await self.session.execute(stmt)
        return [
            {
                "id": str(row.id),
                "category_id": str(row.category_id),
                "limit_minor": row.limit_minor,
                "spent_minor": row.spent_minor or 0,
            }
            for row in result
        ]
