from typing import Any, Protocol
from uuid import UUID

from finance.core.errors import Conflict, NotFound
from finance.core.logging import get_logger
from finance.modules.accounts.models import Account

logger = get_logger(__name__)


class AccountLookupProtocol(Protocol):
    """Minimal account lookup contract for services that verify account ownership."""

    async def get_by_id(self, account_id: UUID, user_id: UUID) -> Account | None: ...


class AccountRepositoryProtocol(AccountLookupProtocol, Protocol):
    """Repository contract required by AccountService."""

    async def create(
        self, user_id: UUID, name: str, type: str, currency: str, opening_balance_minor: int = 0
    ) -> Account: ...

    async def get_by_id_with_balance(self, account_id: UUID, user_id: UUID) -> Any: ...

    async def list_by_user_with_balances_paginated(
        self,
        user_id: UUID,
        include_archived: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[Account, int]], str | None]: ...

    async def update(
        self,
        account_id: UUID,
        user_id: UUID,
        name: str | None = None,
        type: str | None = None,
        currency: str | None = None,
        opening_balance_minor: int | None = None,
    ) -> Account | None: ...

    async def has_transactions(self, account_id: UUID, user_id: UUID) -> bool: ...

    async def archive(self, account_id: UUID, user_id: UUID) -> bool: ...

    async def delete(self, account_id: UUID, user_id: UUID) -> bool: ...


class AccountService:
    def __init__(self, repository: AccountRepositoryProtocol) -> None:
        self.repository = repository

    async def create_account(
        self,
        user_id: UUID,
        name: str,
        type: str,
        currency: str,
        opening_balance_minor: int = 0,
    ) -> Account:
        account = await self.repository.create(user_id, name, type, currency, opening_balance_minor)
        logger.info("account_created", account_id=str(account.id), user_id=str(user_id))
        return account

    async def get_account(self, account_id: UUID, user_id: UUID):
        result = await self.repository.get_by_id_with_balance(account_id, user_id)
        if not result:
            raise NotFound("Account not found")
        account, balance = result
        return account, balance or account.opening_balance_minor

    async def list_accounts_paginated(
        self,
        user_id: UUID,
        include_archived: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> tuple[list[tuple[Account, int]], str | None]:
        return await self.repository.list_by_user_with_balances_paginated(
            user_id, include_archived, cursor, limit
        )

    async def update_account(
        self,
        account_id: UUID,
        user_id: UUID,
        name: str | None = None,
        type: str | None = None,
        currency: str | None = None,
        opening_balance_minor: int | None = None,
    ):
        account = await self.repository.update(
            account_id, user_id, name, type, currency, opening_balance_minor
        )
        if not account:
            raise NotFound("Account not found")
        logger.info("account_updated", account_id=str(account_id), user_id=str(user_id))
        # Get updated balance
        _, balance = await self.get_account(account_id, user_id)
        return account, balance

    async def archive_account(self, account_id: UUID, user_id: UUID):
        has_transactions = await self.repository.has_transactions(account_id, user_id)
        if has_transactions:
            raise Conflict("Account has transactions and cannot be deleted, only archived")

        success = await self.repository.archive(account_id, user_id)
        if not success:
            raise NotFound("Account not found")
        logger.info("account_archived", account_id=str(account_id), user_id=str(user_id))

    async def delete_account(self, account_id: UUID, user_id: UUID):
        has_transactions = await self.repository.has_transactions(account_id, user_id)
        if has_transactions:
            raise Conflict(
                "Account has transactions and cannot be deleted", code="ACCOUNT_HAS_TRANSACTIONS"
            )

        success = await self.repository.delete(account_id, user_id)
        if not success:
            raise NotFound("Account not found")
        logger.info("account_deleted", account_id=str(account_id), user_id=str(user_id))
