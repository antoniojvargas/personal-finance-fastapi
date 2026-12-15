from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.budgets.schemas import (
    BudgetCreate,
    BudgetListResponse,
    BudgetOut,
    BudgetUpdate,
)
from finance.modules.budgets.service import BudgetService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


def get_budget_service(session: AsyncSession = Depends(get_session)) -> BudgetService:
    from finance.modules.budgets.repository import BudgetRepository
    from finance.modules.categories.repository import CategoryRepository

    return BudgetService(BudgetRepository(session), CategoryRepository(session))


async def get_current_user_id() -> UUID:
    from uuid import uuid4

    return uuid4()


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
async def create_budget(
    data: BudgetCreate,
    user_id: UUID = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    month = date.fromisoformat(data.month + "-01")
    budget = await service.create_budget(user_id, data.category_id, month, data.limit_minor)
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        month=budget.month.isoformat(),
        limit_minor=budget.limit_minor,
        spent_minor=0,
        remaining_minor=budget.limit_minor,
        created_at=budget.created_at.isoformat(),
        updated_at=budget.updated_at.isoformat(),
    )


@router.get("", response_model=BudgetListResponse)
async def list_budgets(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    user_id: UUID = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetListResponse:
    month_date = date.fromisoformat(month + "-01")
    budgets_data = await service.get_budgets_with_spending(user_id, month_date)

    result = []
    for b in budgets_data:
        spent = b["spent_minor"]
        limit = b["limit_minor"]
        result.append(
            BudgetOut(
                id=b["id"],
                user_id=str(user_id),
                category_id=b["category_id"],
                month=month_date.isoformat(),
                limit_minor=limit,
                spent_minor=spent,
                remaining_minor=limit - spent,
                created_at="",  # Will be filled from DB
                updated_at="",
            )
        )
    return BudgetListResponse(budgets=result)


@router.get("/{budget_id}", response_model=BudgetOut)
async def get_budget(
    budget_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    budget = await service.get_budget(budget_id, user_id)
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        month=budget.month.isoformat(),
        limit_minor=budget.limit_minor,
        spent_minor=0,
        remaining_minor=budget.limit_minor,
        created_at=budget.created_at.isoformat(),
        updated_at=budget.updated_at.isoformat(),
    )


@router.patch("/{budget_id}", response_model=BudgetOut)
async def update_budget(
    budget_id: UUID,
    data: BudgetUpdate,
    user_id: UUID = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    if data.limit_minor is None:
        budget = await service.get_budget(budget_id, user_id)
    else:
        budget = await service.update_budget(budget_id, user_id, data.limit_minor)
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        month=budget.month.isoformat(),
        limit_minor=budget.limit_minor,
        spent_minor=0,
        remaining_minor=budget.limit_minor,
        created_at=budget.created_at.isoformat(),
        updated_at=budget.updated_at.isoformat(),
    )


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    budget_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
) -> None:
    await service.delete_budget(budget_id, user_id)
