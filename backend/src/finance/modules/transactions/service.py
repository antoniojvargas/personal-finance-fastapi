from datetime import date
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.errors import NotFound, ValidationError
from finance.core.events import (
    EventPublisher,
    NoOpEventPublisher,
    TransactionEvent,
    enqueue_outbox_event,
)
from finance.core.logging import get_logger
from finance.modules.accounts.service import AccountLookupProtocol
from finance.modules.categories.service import CategoryLookupProtocol

if TYPE_CHECKING:
    from finance.modules.transactions.models import Transaction

logger = get_logger(__name__)


class TransactionRepositoryProtocol(Protocol):
    """Repository contract required by TransactionService."""

    session: AsyncSession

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
    ) -> "Transaction": ...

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
    ) -> tuple["Transaction", "Transaction"]: ...

    async def get_by_id(self, txn_id: UUID, user_id: UUID) -> "Transaction | None": ...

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
    ) -> tuple[list["Transaction"], str | None]: ...

    async def update(
        self,
        txn_id: UUID,
        user_id: UUID,
        booked_on: date | None = None,
        amount_minor: int | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> "Transaction | None": ...

    async def delete(self, txn_id: UUID, user_id: UUID) -> bool: ...


class TransactionService:
    def __init__(
        self,
        repository: TransactionRepositoryProtocol,
        account_repository: AccountLookupProtocol,
        category_repository: CategoryLookupProtocol,
        event_publisher: EventPublisher | None = None,
    ) -> None:
        self.repository = repository
        self.account_repository = account_repository
        self.category_repository = category_repository
        self.event_publisher = event_publisher or NoOpEventPublisher()

    async def create_transaction(
        self,
        user_id: UUID,
        account_id: UUID,
        booked_on: date,
        amount_minor: int,
        description: str,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> "Transaction":
        """Create a new transaction."""
        # Validate account belongs to user
        account = await self.account_repository.get_by_id(account_id, user_id)
        if not account:
            raise NotFound("Account not found")

        # Validate category if provided
        if category_id:
            category = await self.category_repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")
            # Validate category kind matches amount sign
            if category.kind == "expense" and amount_minor > 0:
                raise ValidationError("Expense category cannot have positive amount")
            if category.kind == "income" and amount_minor < 0:
                raise ValidationError("Income category cannot have negative amount")

        txn = await self.repository.create(
            user_id,
            account_id,
            booked_on,
            amount_minor,
            description,
            category_id,
            None,
            None,
            notes,
        )
        logger.info("transaction_created", transaction_id=str(txn.id), user_id=str(user_id))

        enqueue_outbox_event(
            self.repository.session,
            self.event_publisher,
            TransactionEvent(
                type="transaction.created",
                user_id=user_id,
                transaction_id=txn.id,
                account_id=account_id,
                booked_on=booked_on,
                amount_minor=amount_minor,
                description=description,
                category_id=category_id,
                notes=notes,
                currency=account.currency,
            ),
        )

        return txn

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
        notes: str | None = None,
    ) -> tuple["Transaction", "Transaction"]:
        # Validate accounts
        from_account = await self.account_repository.get_by_id(from_account_id, user_id)
        to_account = await self.account_repository.get_by_id(to_account_id, user_id)
        if not from_account or not to_account:
            raise NotFound("One or both accounts not found")

        if from_account.id == to_account.id:
            raise ValidationError("Cannot transfer to the same account")

        # Validate category if provided
        if category_id:
            category = await self.category_repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")

        from_txn, to_txn = await self.repository.create_transfer_pair(
            user_id,
            from_account_id,
            to_account_id,
            booked_on,
            from_amount_minor,
            to_amount_minor,
            description,
            category_id,
            None,
            notes,
        )
        logger.info(
            "transfer_created",
            transfer_id=str(from_txn.transfer_id),
            user_id=str(user_id),
        )
        return from_txn, to_txn

    async def get_transaction(self, txn_id: UUID, user_id: UUID) -> "Transaction":
        txn = await self.repository.get_by_id(txn_id, user_id)
        if not txn:
            raise NotFound("Transaction not found")
        return txn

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
    ) -> tuple[list["Transaction"], str | None]:
        return await self.repository.list_transactions(
            user_id, account_id, category_id, from_date, to_date, q, uncategorized, cursor, limit
        )

    async def update_transaction(
        self,
        txn_id: UUID,
        user_id: UUID,
        booked_on: date | None = None,
        amount_minor: int | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> "Transaction":
        # Get current transaction to validate against existing amount if category changes
        current_txn = await self.repository.get_by_id(txn_id, user_id)
        if not current_txn:
            raise NotFound("Transaction not found")

        # Validate category if provided
        if category_id:
            category = await self.category_repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")
            # Validate sign against the amount that will be used (new or existing)
            effective_amount = (
                amount_minor if amount_minor is not None else current_txn.amount_minor
            )
            if category.kind == "expense" and effective_amount > 0:
                raise ValidationError("Expense category cannot have positive amount")
            if category.kind == "income" and effective_amount < 0:
                raise ValidationError("Income category cannot have negative amount")

        txn = await self.repository.update(
            txn_id, user_id, booked_on, amount_minor, description, category_id, notes
        )
        if not txn:
            raise NotFound("Transaction not found")
        logger.info("transaction_updated", transaction_id=str(txn_id), user_id=str(user_id))

        account = await self.account_repository.get_by_id(txn.account_id, user_id)
        enqueue_outbox_event(
            self.repository.session,
            self.event_publisher,
            TransactionEvent(
                type="transaction.updated",
                user_id=user_id,
                transaction_id=txn.id,
                account_id=txn.account_id,
                booked_on=txn.booked_on,
                amount_minor=txn.amount_minor,
                description=txn.description,
                category_id=txn.category_id,
                notes=txn.notes,
                currency=account.currency if account else "EUR",
            ),
        )

        return txn

    async def delete_transaction(self, txn_id: UUID, user_id: UUID) -> None:
        # Get transaction details before deletion for event publishing
        txn = await self.repository.get_by_id(txn_id, user_id)
        if not txn:
            raise NotFound("Transaction not found")

        account_id = txn.account_id
        booked_on = txn.booked_on
        amount_minor = txn.amount_minor
        description = txn.description
        category_id = txn.category_id
        notes = txn.notes
        account = await self.account_repository.get_by_id(account_id, user_id)
        currency = account.currency if account else "EUR"

        success = await self.repository.delete(txn_id, user_id)
        if not success:
            raise NotFound("Transaction not found")
        logger.info("transaction_deleted", transaction_id=str(txn_id), user_id=str(user_id))

        enqueue_outbox_event(
            self.repository.session,
            self.event_publisher,
            TransactionEvent(
                type="transaction.deleted",
                user_id=user_id,
                transaction_id=txn_id,
                account_id=account_id,
                booked_on=booked_on,
                amount_minor=amount_minor,
                description=description,
                category_id=category_id,
                notes=notes,
                currency=currency,
            ),
        )
