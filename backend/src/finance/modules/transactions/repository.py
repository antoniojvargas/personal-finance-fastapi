import base64
from datetime import date
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.transactions.models import Transaction


class TransactionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _encode_cursor(self, booked_on: date, txn_id: UUID) -> str:
        """Encode cursor as base64 of 'booked_on|id'."""
        data = f"{booked_on.isoformat()}|{txn_id}"
        return base64.urlsafe_b64encode(data.encode()).decode()

    def _decode_cursor(self, cursor: str) -> tuple[date, UUID] | None:
        try:
            data = base64.urlsafe_b64decode(cursor.encode()).decode()
            booked_on_str, txn_id_str = data.split("|", 1)
            return date.fromisoformat(booked_on_str), UUID(txn_id_str)
        except Exception:
            return None

    async def create(
        self,
        user_id: UUID,
        account_id: UUID,
        booked_on: date,
        amount_minor: int,
        description: str,
        category_id: UUID | None = None,
        transfer_id: UUID | None = None,
        import_hash: str | None = None,
        notes: str | None = None,
    ) -> Transaction:
        txn = Transaction(
            user_id=user_id,
            account_id=account_id,
            booked_on=booked_on,
            amount_minor=amount_minor,
            description=description,
            category_id=category_id,
            transfer_id=transfer_id,
            import_hash=import_hash,
            notes=notes,
        )
        self.session.add(txn)
        await self.session.flush()
        return txn

    async def create_transfer_pair(
        self,
        user_id: UUID,
        from_account_id: UUID,
        to_account_id: UUID,
        booked_on: date,
        from_amount_minor: int,
        to_amount_minor: int,
        description: str,
        category_id: UUID | None = None,
        transfer_id: UUID | None = None,
        notes: str | None = None,
    ) -> tuple[Transaction, Transaction]:
        import uuid

        transfer_id = transfer_id or uuid.uuid4()

        from_txn = Transaction(
            user_id=user_id,
            account_id=from_account_id,
            booked_on=booked_on,
            amount_minor=from_amount_minor,
            description=description,
            category_id=category_id,
            transfer_id=transfer_id,
            notes=notes,
        )
        to_txn = Transaction(
            user_id=user_id,
            account_id=to_account_id,
            booked_on=booked_on,
            amount_minor=to_amount_minor,
            description=description,
            category_id=category_id,
            transfer_id=transfer_id,
            notes=notes,
        )
        self.session.add_all([from_txn, to_txn])
        await self.session.flush()
        return from_txn, to_txn

    async def get_by_id(self, txn_id: UUID, user_id: UUID) -> Transaction | None:
        stmt = select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_transactions(
        self,
        user_id: UUID,
        account_id: UUID | None = None,
        category_id: UUID | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        q: str | None = None,
        uncategorized: bool | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[Transaction], str | None]:
        stmt = select(Transaction).where(Transaction.user_id == user_id)

        if account_id:
            stmt = stmt.where(Transaction.account_id == account_id)
        if category_id:
            stmt = stmt.where(Transaction.category_id == category_id)
        if from_date:
            stmt = stmt.where(Transaction.booked_on >= from_date)
        if to_date:
            stmt = stmt.where(Transaction.booked_on <= to_date)
        if q:
            stmt = stmt.where(Transaction.description.ilike(f"%{q}%"))
        if uncategorized:
            stmt = stmt.where(Transaction.category_id.is_(None))

        # Cursor pagination
        if cursor:
            decoded = self._decode_cursor(cursor)
            if decoded:
                cursor_date, cursor_id = decoded
                stmt = stmt.where(
                    (Transaction.booked_on < cursor_date)
                    | ((Transaction.booked_on == cursor_date) & (Transaction.id < cursor_id))
                )

        stmt = stmt.order_by(Transaction.booked_on.desc(), Transaction.id.desc()).limit(limit + 1)
        result = await self.session.execute(stmt)
        transactions = list(result.scalars().all())

        next_cursor = None
        if len(transactions) > limit:
            # Cursor should point to the last item of the page (index limit-1), not the extra item
            next_txn = transactions[limit - 1]
            next_cursor = self._encode_cursor(next_txn.booked_on, next_txn.id)
            transactions = transactions[:limit]

        return transactions, next_cursor

    async def update(
        self,
        txn_id: UUID,
        user_id: UUID,
        booked_on: date | None = None,
        amount_minor: int | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> Transaction | None:
        values = {}
        if booked_on is not None:
            values["booked_on"] = booked_on
        if amount_minor is not None:
            values["amount_minor"] = amount_minor
        if description is not None:
            values["description"] = description
        if category_id is not None:
            values["category_id"] = category_id
        if notes is not None:
            values["notes"] = notes

        if not values:
            return await self.get_by_id(txn_id, user_id)

        stmt = (
            update(Transaction)
            .where(Transaction.id == txn_id, Transaction.user_id == user_id)
            .values(**values)
            .returning(Transaction)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete(self, txn_id: UUID, user_id: UUID) -> bool:
        # If part of a transfer, delete both
        txn = await self.get_by_id(txn_id, user_id)
        if txn and txn.transfer_id:
            stmt = delete(Transaction).where(
                Transaction.transfer_id == txn.transfer_id, Transaction.user_id == user_id
            )
            result = await self.session.execute(stmt)
            return result.rowcount > 0

        stmt = delete(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def get_by_import_hash(self, account_id: UUID, import_hash: str) -> Transaction | None:
        stmt = select(Transaction).where(
            Transaction.account_id == account_id, Transaction.import_hash == import_hash
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_uncategorized(self, user_id: UUID) -> int:
        stmt = select(func.count(Transaction.id)).where(
            Transaction.user_id == user_id, Transaction.category_id.is_(None)
        )
        result = await self.session.execute(stmt)
        return result.scalar() or 0
