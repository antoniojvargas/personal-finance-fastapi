from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.auth.router import get_current_user
from finance.modules.transactions.models import Transaction
from finance.modules.transfers.schemas import (
    TransferCreate,
    TransferListResponse,
    TransferOut,
    TransferTransactionOut,
    TransferUpdate,
)
from finance.modules.transfers.service import TransferService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/transfers",
    tags=["transfers"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_transfer_service(session: AsyncSession = Depends(get_session)) -> TransferService:
    from finance.modules.accounts.repository import AccountRepository
    from finance.modules.categories.repository import CategoryRepository
    from finance.modules.transfers.repository import TransferRepository

    return TransferService(
        TransferRepository(session),
        AccountRepository(session),
        CategoryRepository(session),
    )


def _transfer_to_out(from_txn: Transaction, to_txn: Transaction) -> TransferOut:
    return TransferOut(
        transfer_id=str(from_txn.transfer_id),
        booked_on=from_txn.booked_on.isoformat(),
        description=from_txn.description,
        category_id=str(from_txn.category_id) if from_txn.category_id else None,
        notes=from_txn.notes,
        from_transaction=TransferTransactionOut(
            id=str(from_txn.id),
            account_id=str(from_txn.account_id),
            account_name=from_txn.account.name,
            account_currency=from_txn.account.currency,
            amount_minor=from_txn.amount_minor,
            booked_on=from_txn.booked_on.isoformat(),
        ),
        to_transaction=TransferTransactionOut(
            id=str(to_txn.id),
            account_id=str(to_txn.account_id),
            account_name=to_txn.account.name,
            account_currency=to_txn.account.currency,
            amount_minor=to_txn.amount_minor,
            booked_on=to_txn.booked_on.isoformat(),
        ),
        created_at=from_txn.created_at.isoformat(),
        updated_at=from_txn.updated_at.isoformat(),
    )


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
async def create_transfer(
    data: TransferCreate,
    user=Depends(get_current_user),
    service: TransferService = Depends(get_transfer_service),
) -> TransferOut:
    booked_on = date.fromisoformat(data.booked_on)
    from_txn, to_txn = await service.create_transfer(
        user.id,
        data.from_account_id,
        data.to_account_id,
        booked_on,
        data.from_amount_minor,
        data.to_amount_minor,
        data.description,
        data.category_id,
        data.notes,
    )
    return _transfer_to_out(from_txn, to_txn)


@router.get("", response_model=TransferListResponse)
async def list_transfers(
    account_id: UUID | None = Query(None),
    category_id: UUID | None = Query(None),
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    q: str | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(get_current_user),
    service: TransferService = Depends(get_transfer_service),
) -> TransferListResponse:
    from_date_obj = date.fromisoformat(from_date) if from_date else None
    to_date_obj = date.fromisoformat(to_date) if to_date else None

    transfers, next_cursor = await service.list_transfers(
        user.id,
        account_id,
        category_id,
        from_date_obj,
        to_date_obj,
        q,
        cursor,
        limit,
    )

    result = [_transfer_to_out(from_txn, to_txn) for from_txn, to_txn in transfers]
    return TransferListResponse(transfers=result, next_cursor=next_cursor)


@router.get("/{transfer_id}", response_model=TransferOut)
async def get_transfer(
    transfer_id: UUID,
    user=Depends(get_current_user),
    service: TransferService = Depends(get_transfer_service),
) -> TransferOut:
    from_txn, to_txn = await service.get_transfer(transfer_id, user.id)
    return _transfer_to_out(from_txn, to_txn)


@router.patch("/{transfer_id}", response_model=TransferOut)
async def update_transfer(
    transfer_id: UUID,
    data: TransferUpdate,
    user=Depends(get_current_user),
    service: TransferService = Depends(get_transfer_service),
) -> TransferOut:
    booked_on = date.fromisoformat(data.booked_on) if data.booked_on else None
    from_txn, to_txn = await service.update_transfer(
        transfer_id,
        user.id,
        booked_on=booked_on,
        from_amount_minor=data.from_amount_minor,
        to_amount_minor=data.to_amount_minor,
        description=data.description,
        category_id=data.category_id,
        notes=data.notes,
    )
    return _transfer_to_out(from_txn, to_txn)


@router.delete("/{transfer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transfer(
    transfer_id: UUID,
    user=Depends(get_current_user),
    service: TransferService = Depends(get_transfer_service),
) -> None:
    await service.delete_transfer(transfer_id, user.id)
