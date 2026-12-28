from datetime import date
from typing import Protocol
from uuid import UUID

from finance.core.errors import NotFound, ValidationError
from finance.core.logging import get_logger
from finance.modules.accounts.service import AccountLookupProtocol
from finance.modules.categories.service import CategoryLookupProtocol
from finance.modules.transactions.models import Transaction

logger = get_logger(__name__)


class TransferRepositoryProtocol(Protocol):
    """Repository contract required by TransferService."""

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
    ) -> tuple[Transaction, Transaction]: ...

    async def get_by_transfer_id(self, transfer_id: UUID, user_id: UUID) -> list[Transaction]: ...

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
    ) -> tuple[list[tuple[Transaction, Transaction]], str | None]: ...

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
    ) -> tuple[Transaction | None, Transaction | None]: ...

    async def delete_transfer(self, transfer_id: UUID, user_id: UUID) -> bool: ...


class TransferService:
    def __init__(
        self,
        repository: TransferRepositoryProtocol,
        account_repository: AccountLookupProtocol,
        category_repository: CategoryLookupProtocol,
    ) -> None:
        self.repository = repository
        self.account_repository = account_repository
        self.category_repository = category_repository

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
    ) -> tuple[Transaction, Transaction]:
        # Validate accounts belong to user
        from_account = await self.account_repository.get_by_id(from_account_id, user_id)
        to_account = await self.account_repository.get_by_id(to_account_id, user_id)
        if not from_account or not to_account:
            raise NotFound("One or both accounts not found")

        if from_account.id == to_account.id:
            raise ValidationError("Cannot transfer to the same account")

        # Validate amounts
        if from_amount_minor >= 0:
            raise ValidationError("from_amount_minor must be negative (money out)")
        if to_amount_minor <= 0:
            raise ValidationError("to_amount_minor must be positive (money in)")

        # Validate category if provided
        if category_id:
            category = await self.category_repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")
            # For transfers, category kind should match the "from" side (expense)
            if category.kind == "income":
                raise ValidationError("Transfer category must be an expense category")

        from_txn, to_txn = await self.repository.create_transfer(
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

    async def get_transfer(
        self, transfer_id: UUID, user_id: UUID
    ) -> tuple[Transaction, Transaction]:
        txns = await self.repository.get_by_transfer_id(transfer_id, user_id)
        if not txns or len(txns) != 2:
            raise NotFound("Transfer not found")
        from_txn = next(t for t in txns if t.amount_minor < 0)
        to_txn = next(t for t in txns if t.amount_minor > 0)
        return from_txn, to_txn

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
        return await self.repository.list_transfers(
            user_id, account_id, category_id, from_date, to_date, q, cursor, limit
        )

    async def update_transfer(
        self,
        transfer_id: UUID,
        user_id: UUID,
        booked_on: date | None = None,
        from_amount_minor: int | None = None,
        to_amount_minor: int | None = None,
        description: str | None = None,
        category_id: UUID | None = None,
        notes: str | None = None,
    ) -> tuple[Transaction, Transaction]:
        # Validate category if provided
        if category_id:
            category = await self.category_repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")
            if category.kind == "income":
                raise ValidationError("Transfer category must be an expense category")

        # Validate amounts if provided
        if from_amount_minor is not None and from_amount_minor >= 0:
            raise ValidationError("from_amount_minor must be negative")
        if to_amount_minor is not None and to_amount_minor <= 0:
            raise ValidationError("to_amount_minor must be positive")

        from_txn, to_txn = await self.repository.update_transfer(
            transfer_id,
            user_id,
            booked_on=booked_on,
            from_amount_minor=from_amount_minor,
            to_amount_minor=to_amount_minor,
            description=description,
            category_id=category_id,
            notes=notes,
        )
        if not from_txn or not to_txn:
            raise NotFound("Transfer not found")

        logger.info("transfer_updated", transfer_id=str(transfer_id), user_id=str(user_id))
        return from_txn, to_txn

    async def delete_transfer(self, transfer_id: UUID, user_id: UUID) -> None:
        success = await self.repository.delete_transfer(transfer_id, user_id)
        if not success:
            raise NotFound("Transfer not found")
        logger.info("transfer_deleted", transfer_id=str(transfer_id), user_id=str(user_id))
