from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.accounts.schemas import (
    AccountCreate,
    AccountListResponse,
    AccountOut,
    AccountUpdate,
)
from finance.modules.accounts.service import AccountService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def get_account_service(session: AsyncSession = Depends(get_session)) -> AccountService:
    from finance.modules.accounts.repository import AccountRepository

    return AccountService(AccountRepository(session))


async def get_current_user_id() -> UUID:
    # Placeholder - in real implementation, this would come from auth
    from uuid import uuid4

    return uuid4()


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
async def create_account(
    data: AccountCreate,
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account = await service.create_account(
        user_id, data.name, data.type, data.currency, data.opening_balance_minor
    )
    balance = await service.get_account_balance(account.id, user_id)
    return AccountOut(
        id=str(account.id),
        user_id=str(account.user_id),
        name=account.name,
        type=account.type,
        currency=account.currency,
        opening_balance_minor=account.opening_balance_minor,
        current_balance_minor=balance,
        archived_at=account.archived_at.isoformat() if account.archived_at else None,
        created_at=account.created_at.isoformat(),
        updated_at=account.updated_at.isoformat(),
    )


@router.get("", response_model=AccountListResponse)
async def list_accounts(
    include_archived: bool = Query(False),
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> AccountListResponse:
    accounts = await service.list_accounts(user_id, include_archived)
    result = []
    for account in accounts:
        balance = await service.get_account_balance(account.id, user_id)
        result.append(
            AccountOut(
                id=str(account.id),
                user_id=str(account.user_id),
                name=account.name,
                type=account.type,
                currency=account.currency,
                opening_balance_minor=account.opening_balance_minor,
                current_balance_minor=balance,
                archived_at=account.archived_at.isoformat() if account.archived_at else None,
                created_at=account.created_at.isoformat(),
                updated_at=account.updated_at.isoformat(),
            )
        )
    return AccountListResponse(accounts=result)


@router.get("/{account_id}", response_model=AccountOut)
async def get_account(
    account_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account = await service.get_account(account_id, user_id)
    balance = await service.get_account_balance(account_id, user_id)
    return AccountOut(
        id=str(account.id),
        user_id=str(account.user_id),
        name=account.name,
        type=account.type,
        currency=account.currency,
        opening_balance_minor=account.opening_balance_minor,
        current_balance_minor=balance,
        archived_at=account.archived_at.isoformat() if account.archived_at else None,
        created_at=account.created_at.isoformat(),
        updated_at=account.updated_at.isoformat(),
    )


@router.patch("/{account_id}", response_model=AccountOut)
async def update_account(
    account_id: UUID,
    data: AccountUpdate,
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account = await service.update_account(
        account_id,
        user_id,
        data.name,
        data.type,
        data.currency,
        data.opening_balance_minor,
    )
    balance = await service.get_account_balance(account_id, user_id)
    return AccountOut(
        id=str(account.id),
        user_id=str(account.user_id),
        name=account.name,
        type=account.type,
        currency=account.currency,
        opening_balance_minor=account.opening_balance_minor,
        current_balance_minor=balance,
        archived_at=account.archived_at.isoformat() if account.archived_at else None,
        created_at=account.created_at.isoformat(),
        updated_at=account.updated_at.isoformat(),
    )


@router.post("/{account_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_account(
    account_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> None:
    await service.archive_account(account_id, user_id)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: AccountService = Depends(get_account_service),
) -> None:
    await service.delete_account(account_id, user_id)
