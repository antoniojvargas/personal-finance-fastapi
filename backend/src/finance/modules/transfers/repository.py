import base64
from datetime import date
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from finance.modules.transactions.models import Transaction


class TransferRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _encode_cursor(self, booked_on: date, transfer_id: UUID) -> str:
        data = f"{booked_on.isoformat()}|{transfer_id}"
        return base64.urlsafe_b64encode(data.encode()).decode()

    def _decode_cursor(self, cursor: str) -> tuple[date, UUID] | None:
        try:
            data = base64.urlsafe_b64decode(cursor.encode()).decode()
            booked_on_str, transfer_id_str = data.split("|", 1)
            return date.fromisoformat(booked_on_str), UUID(transfer_id_str)
        except Exception:
            return None

    async def create_transfer(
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

        # Refresh with account relationship loaded
        await self.session.refresh(from_txn, attribute_names=["account"])
        await self.session.refresh(to_txn, attribute_names=["account"])
        return from_txn, to_txn

    async def get_by_transfer_id(self, transfer_id: UUID, user_id: UUID) -> list[Transaction]:
        stmt = (
            select(Transaction)
            .options(selectinload(Transaction.account))
            .where(Transaction.transfer_id == transfer_id, Transaction.user_id == user_id)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_transfers(
        self,
        user_id: UUID,
        account_id: UUID | None = None,
        category_id: UUID | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        q: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[Transaction, Transaction]], str | None]:
        """List transfers as pairs of transactions grouped by transfer_id."""

        # Base query for "from" transactions (negative amounts)
        # Use ROW_NUMBER to get one "from" transaction per transfer_id
        from sqlalchemy import func
        from sqlalchemy import select as sql_select

        # Subquery to get one "from" transaction per transfer_id
        # using ROW_NUMBER partitioned by transfer_id
        from_subquery = (
            sql_select(
                Transaction.id,
                Transaction.user_id,
                Transaction.account_id,
                Transaction.booked_on,
                Transaction.amount_minor,
                Transaction.description,
                Transaction.category_id,
                Transaction.transfer_id,
                Transaction.notes,
                Transaction.created_at,
                Transaction.updated_at,
                func.row_number()
                .over(
                    partition_by=Transaction.transfer_id,
                    order_by=Transaction.booked_on.desc(),
                )
                .label("rn"),
            )
            .where(
                Transaction.user_id == user_id,
                Transaction.transfer_id.is_not(None),
                Transaction.amount_minor < 0,
            )
            .subquery()
        )

        base_stmt = (
            select(Transaction)
            .options(joinedload(Transaction.account))
            .where(Transaction.id.in_(select(from_subquery.c.id).where(from_subquery.c.rn == 1)))
        )

        if account_id:
            base_stmt = base_stmt.where(
                (Transaction.account_id == account_id)
                | (
                    Transaction.transfer_id.in_(
                        select(Transaction.transfer_id).where(
                            Transaction.account_id == account_id,
                            Transaction.user_id == user_id,
                        )
                    )
                )
            )
        if category_id:
            base_stmt = base_stmt.where(Transaction.category_id == category_id)
        if from_date:
            base_stmt = base_stmt.where(Transaction.booked_on >= from_date)
        if to_date:
            base_stmt = base_stmt.where(Transaction.booked_on <= to_date)
        if q:
            base_stmt = base_stmt.where(Transaction.description.ilike(f"%{q}%"))

        if cursor:
            decoded = self._decode_cursor(cursor)
            if decoded:
                cursor_date, cursor_transfer_id = decoded
                base_stmt = base_stmt.where(
                    (Transaction.booked_on < cursor_date)
                    | (
                        (Transaction.booked_on == cursor_date)
                        & (Transaction.transfer_id < cursor_transfer_id)
                    )
                )

        base_stmt = base_stmt.order_by(
            Transaction.booked_on.desc(), Transaction.transfer_id.desc(), Transaction.id.desc()
        ).limit(limit + 1)
        result = await self.session.execute(base_stmt)
        from_transactions = list(result.scalars().all())

        next_cursor = None
        if len(from_transactions) > limit:
            # Cursor should point to the last item of the page (index limit-1), not the extra item
            next_txn = from_transactions[limit - 1]
            next_cursor = self._encode_cursor(next_txn.booked_on, next_txn.transfer_id)
            from_transactions = from_transactions[:limit]

        # Batch-load matching to_transactions and their accounts in a single query.
        transfer_ids = [t.transfer_id for t in from_transactions if t.transfer_id is not None]
        if not transfer_ids:
            return [], next_cursor

        to_stmt = (
            select(Transaction)
            .options(joinedload(Transaction.account))
            .where(
                Transaction.transfer_id.in_(transfer_ids),
                Transaction.user_id == user_id,
                Transaction.amount_minor > 0,
            )
        )
        to_result = await self.session.execute(to_stmt)
        to_by_transfer_id = {
            txn.transfer_id: txn for txn in to_result.scalars().all() if txn.transfer_id is not None
        }

        transfers = [
            (from_txn, to_by_transfer_id[from_txn.transfer_id])
            for from_txn in from_transactions
            if from_txn.transfer_id in to_by_transfer_id
        ]

        return transfers, next_cursor

    async def delete_transfer(self, transfer_id: UUID, user_id: UUID) -> bool:
        stmt = delete(Transaction).where(
            Transaction.transfer_id == transfer_id, Transaction.user_id == user_id
        )
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def update_transfer(
        self,
        transfer_id: UUID,
        user_id: UUID,
        from_amount_minor: int | None = None,
        to_amount_minor: int | None = None,
        booked_on: date | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> tuple[Transaction | None, Transaction | None]:
        txns = await self.get_by_transfer_id(transfer_id, user_id)
        if not txns or len(txns) != 2:
            return None, None

        from_txn = next(t for t in txns if t.amount_minor < 0)
        to_txn = next(t for t in txns if t.amount_minor > 0)

        # Validate amounts if provided
        if from_amount_minor is not None and from_amount_minor > 0:
            raise ValueError("from_amount_minor must be negative")
        if to_amount_minor is not None and to_amount_minor < 0:
            raise ValueError("to_amount_minor must be positive")

        updates = {}
        if booked_on is not None:
            updates["booked_on"] = booked_on
        if description is not None:
            updates["description"] = description
        if category_id is not None:
            updates["category_id"] = category_id
        if notes is not None:
            updates["notes"] = notes

        if from_amount_minor is not None:
            from_txn.amount_minor = from_amount_minor
        if to_amount_minor is not None:
            to_txn.amount_minor = to_amount_minor

        if updates:
            for txn in (from_txn, to_txn):
                for k, v in updates.items():
                    setattr(txn, k, v)

        await self.session.flush()
        return from_txn, to_txn
