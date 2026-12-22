from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.clock import Clock, get_clock
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.accounts.schemas import (
    AccountCreate,
    AccountListResponse,
    AccountOut,
    AccountUpdate,
)
from finance.modules.accounts.service import AccountService
from finance.modules.auth.router import get_current_user

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/accounts",
    tags=["accounts"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_account_service(
    session: AsyncSession = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> AccountService:
    from finance.modules.accounts.repository import AccountRepository

    return AccountService(AccountRepository(session, clock=clock))


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
async def create_account(
    data: AccountCreate,
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account = await service.create_account(
        user.id, data.name, data.type, data.currency, data.opening_balance_minor
    )
    _, balance = await service.get_account(account.id, user.id)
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
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> AccountListResponse:
    accounts_with_balances, next_cursor = await service.list_accounts_paginated(
        user.id, include_archived, cursor, limit
    )
    result = []
    for account, balance in accounts_with_balances:
        result.append(
            AccountOut(
                id=str(account.id),
                user_id=str(account.user_id),
                name=account.name,
                type=account.type,
                currency=account.currency,
                opening_balance_minor=account.opening_balance_minor,
                current_balance_minor=balance or account.opening_balance_minor,
                archived_at=account.archived_at.isoformat() if account.archived_at else None,
                created_at=account.created_at.isoformat(),
                updated_at=account.updated_at.isoformat(),
            )
        )
    return AccountListResponse(accounts=result, next_cursor=next_cursor)


@router.get("/{account_id}", response_model=AccountOut)
async def get_account(
    account_id: UUID,
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account, balance = await service.get_account(account_id, user.id)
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
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> AccountOut:
    account, balance = await service.update_account(
        account_id,
        user.id,
        data.name,
        data.type,
        data.currency,
        data.opening_balance_minor,
    )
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


@router.patch("/{account_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_account(
    account_id: UUID,
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> None:
    await service.archive_account(account_id, user.id)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: UUID,
    user=Depends(get_current_user),
    service: AccountService = Depends(get_account_service),
) -> None:
    await service.delete_account(account_id, user.id)
