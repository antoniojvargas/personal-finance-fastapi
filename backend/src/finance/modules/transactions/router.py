from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.event_publisher import get_event_publisher
from finance.core.events import EventPublisher, NoOpEventPublisher
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.auth.models import User
from finance.modules.auth.router import get_current_user
from finance.modules.transactions.schemas import (
    TransactionCreate,
    TransactionListResponse,
    TransactionOut,
    TransactionUpdate,
)
from finance.modules.transactions.service import TransactionService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/transactions",
    tags=["transactions"],
    generate_unique_id_function=generate_unique_operation_id,
)


class TransferCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_account_id: UUID
    to_account_id: UUID
    booked_on: str
    from_amount_minor: int
    to_amount_minor: int
    description: str
    category_id: UUID | None = None
    notes: str | None = None


async def get_event_publisher_dep() -> EventPublisher:
    """Dependency to get the event publisher."""
    try:
        return await get_event_publisher()
    except Exception:
        return NoOpEventPublisher()


def get_transaction_service(
    session: AsyncSession = Depends(get_session),
    event_publisher: EventPublisher = Depends(get_event_publisher_dep),
) -> TransactionService:
    from finance.modules.accounts.repository import AccountRepository
    from finance.modules.categories.repository import CategoryRepository
    from finance.modules.transactions.repository import TransactionRepository

    return TransactionService(
        TransactionRepository(session),
        AccountRepository(session),
        CategoryRepository(session),
        event_publisher=event_publisher,
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
async def create_transaction(
    data: TransactionCreate,
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> TransactionOut:
    booked_on = date.fromisoformat(data.booked_on)
    txn = await service.create_transaction(
        user.id,
        data.account_id,
        booked_on,
        data.amount_minor,
        data.description,
        data.category_id,
        data.notes,
    )
    return TransactionOut(
        id=str(txn.id),
        user_id=str(txn.user_id),
        account_id=str(txn.account_id),
        booked_on=txn.booked_on.isoformat(),
        amount_minor=txn.amount_minor,
        description=txn.description,
        category_id=str(txn.category_id) if txn.category_id else None,
        transfer_id=str(txn.transfer_id) if txn.transfer_id else None,
        import_hash=txn.import_hash,
        notes=txn.notes,
        created_at=txn.created_at.isoformat(),
        updated_at=txn.updated_at.isoformat(),
    )


@router.post("/transfer", response_model=list[TransactionOut], status_code=status.HTTP_201_CREATED)
async def create_transfer(
    data: TransferCreate,
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> list[TransactionOut]:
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
    result = []
    for txn in (from_txn, to_txn):
        result.append(
            TransactionOut(
                id=str(txn.id),
                user_id=str(txn.user_id),
                account_id=str(txn.account_id),
                booked_on=txn.booked_on.isoformat(),
                amount_minor=txn.amount_minor,
                description=txn.description,
                category_id=str(txn.category_id) if txn.category_id else None,
                transfer_id=str(txn.transfer_id) if txn.transfer_id else None,
                import_hash=txn.import_hash,
                notes=txn.notes,
                created_at=txn.created_at.isoformat(),
                updated_at=txn.updated_at.isoformat(),
            )
        )
    return result


@router.get("", response_model=TransactionListResponse)
async def list_transactions(
    account_id: UUID | None = Query(None),
    category_id: UUID | None = Query(None),
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    q: str | None = Query(None),
    uncategorized: bool | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> TransactionListResponse:
    from_date_obj = date.fromisoformat(from_date) if from_date else None
    to_date_obj = date.fromisoformat(to_date) if to_date else None

    transactions, next_cursor = await service.list_transactions(
        user.id,
        account_id,
        category_id,
        from_date_obj,
        to_date_obj,
        q,
        uncategorized,
        cursor,
        limit,
    )

    result = []
    for txn in transactions:
        result.append(
            TransactionOut(
                id=str(txn.id),
                user_id=str(txn.user_id),
                account_id=str(txn.account_id),
                booked_on=txn.booked_on.isoformat(),
                amount_minor=txn.amount_minor,
                description=txn.description,
                category_id=str(txn.category_id) if txn.category_id else None,
                transfer_id=str(txn.transfer_id) if txn.transfer_id else None,
                import_hash=txn.import_hash,
                notes=txn.notes,
                created_at=txn.created_at.isoformat(),
                updated_at=txn.updated_at.isoformat(),
            )
        )
    return TransactionListResponse(transactions=result, next_cursor=next_cursor)


@router.get("/{txn_id}", response_model=TransactionOut)
async def get_transaction(
    txn_id: UUID,
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> TransactionOut:
    txn = await service.get_transaction(txn_id, user.id)
    return TransactionOut(
        id=str(txn.id),
        user_id=str(txn.user_id),
        account_id=str(txn.account_id),
        booked_on=txn.booked_on.isoformat(),
        amount_minor=txn.amount_minor,
        description=txn.description,
        category_id=str(txn.category_id) if txn.category_id else None,
        transfer_id=str(txn.transfer_id) if txn.transfer_id else None,
        import_hash=txn.import_hash,
        notes=txn.notes,
        created_at=txn.created_at.isoformat(),
        updated_at=txn.updated_at.isoformat(),
    )


@router.patch("/{txn_id}", response_model=TransactionOut)
async def update_transaction(
    txn_id: UUID,
    data: TransactionUpdate,
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> TransactionOut:
    booked_on = date.fromisoformat(data.booked_on) if data.booked_on else None
    txn = await service.update_transaction(
        txn_id,
        user.id,
        booked_on,
        data.amount_minor,
        data.description,
        data.category_id,
        data.notes,
    )
    return TransactionOut(
        id=str(txn.id),
        user_id=str(txn.user_id),
        account_id=str(txn.account_id),
        booked_on=txn.booked_on.isoformat(),
        amount_minor=txn.amount_minor,
        description=txn.description,
        category_id=str(txn.category_id) if txn.category_id else None,
        transfer_id=str(txn.transfer_id) if txn.transfer_id else None,
        import_hash=txn.import_hash,
        notes=txn.notes,
        created_at=txn.created_at.isoformat(),
        updated_at=txn.updated_at.isoformat(),
    )


@router.delete("/{txn_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transaction(
    txn_id: UUID,
    user: User = Depends(get_current_user),
    service: TransactionService = Depends(get_transaction_service),
) -> None:
    await service.delete_transaction(txn_id, user.id)
