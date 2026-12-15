from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.accounts.models import Account


class AccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self, user_id: UUID, name: str, type: str, currency: str, opening_balance_minor: int = 0
    ) -> Account:
        account = Account(
            user_id=user_id,
            name=name,
            type=type,
            currency=currency,
            opening_balance_minor=opening_balance_minor,
        )
        self.session.add(account)
        await self.session.flush()
        return account

    async def get_by_id(self, account_id: UUID, user_id: UUID) -> Account | None:
        stmt = select(Account).where(Account.id == account_id, Account.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_with_balance(self, account_id: UUID, user_id: UUID):
        """Get account with calculated balance in single query."""
        from finance.modules.transactions.models import Transaction

        balance_expr = (
            Account.opening_balance_minor + func.coalesce(func.sum(Transaction.amount_minor), 0)
        ).label("current_balance_minor")

        stmt = (
            select(Account, balance_expr)
            .select_from(Account)
            .outerjoin(
                Transaction,
                (Transaction.account_id == Account.id) & (Transaction.user_id == Account.user_id),
            )
            .where(Account.id == account_id, Account.user_id == user_id)
            .group_by(Account.id)
        )
        result = await self.session.execute(stmt)
        return result.one_or_none()

    async def list_by_user(self, user_id: UUID, include_archived: bool = False) -> list[Account]:
        stmt = select(Account).where(Account.user_id == user_id)
        if not include_archived:
            stmt = stmt.where(Account.archived_at.is_(None))
        stmt = stmt.order_by(Account.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_by_user_with_balances(self, user_id: UUID, include_archived: bool = False):
        """List accounts with calculated balances in single query."""
        from finance.modules.transactions.models import Transaction

        balance_expr = (
            Account.opening_balance_minor + func.coalesce(func.sum(Transaction.amount_minor), 0)
        ).label("current_balance_minor")

        stmt = (
            select(Account, balance_expr)
            .select_from(Account)
            .outerjoin(
                Transaction,
                (Transaction.account_id == Account.id) & (Transaction.user_id == Account.user_id),
            )
            .where(Account.user_id == user_id)
            .group_by(Account.id)
        )
        if not include_archived:
            stmt = stmt.where(Account.archived_at.is_(None))
        stmt = stmt.order_by(Account.created_at.desc())
        result = await self.session.execute(stmt)
        return result.all()

    async def update(
        self,
        account_id: UUID,
        user_id: UUID,
        name: str | None = None,
        type: str | None = None,
        currency: str | None = None,
        opening_balance_minor: int | None = None,
    ) -> Account | None:
        stmt = (
            update(Account)
            .where(Account.id == account_id, Account.user_id == user_id)
            .values(
                name=name,
                type=type,
                currency=currency,
                opening_balance_minor=opening_balance_minor,
            )
            .returning(Account)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def archive(self, account_id: UUID, user_id: UUID) -> bool:
        stmt = (
            update(Account)
            .where(
                Account.id == account_id, Account.user_id == user_id, Account.archived_at.is_(None)
            )
            .values(archived_at=datetime.now(UTC))
        )
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def has_transactions(self, account_id: UUID, user_id: UUID) -> bool:
        from finance.modules.transactions.models import Transaction

        stmt = select(func.count(Transaction.id)).where(
            Transaction.account_id == account_id, Transaction.user_id == user_id
        )
        result = await self.session.execute(stmt)
        return (result.scalar() or 0) > 0

    async def get_balance(self, account_id: UUID, user_id: UUID) -> int | None:
        from finance.modules.transactions.models import Transaction

        stmt = (
            select(
                Account.opening_balance_minor + func.coalesce(func.sum(Transaction.amount_minor), 0)
            )
            .select_from(Account)
            .outerjoin(
                Transaction,
                (Transaction.account_id == Account.id) & (Transaction.user_id == Account.user_id),
            )
            .where(Account.id == account_id, Account.user_id == user_id)
        )

        result = await self.session.execute(stmt)
        return result.scalar()

    async def delete(self, account_id: UUID, user_id: UUID) -> bool:
        stmt = delete(Account).where(Account.id == account_id, Account.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.rowcount > 0
