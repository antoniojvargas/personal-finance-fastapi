from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.auth.router import get_current_user
from finance.modules.budgets.schemas import (
    BudgetCreate,
    BudgetListResponse,
    BudgetOut,
    BudgetUpdate,
)
from finance.modules.budgets.service import BudgetService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/budgets",
    tags=["budgets"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_budget_service(session: AsyncSession = Depends(get_session)) -> BudgetService:
    from finance.modules.budgets.repository import BudgetRepository
    from finance.modules.categories.repository import CategoryRepository

    return BudgetService(BudgetRepository(session), CategoryRepository(session))


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
async def create_budget(
    data: BudgetCreate,
    user=Depends(get_current_user),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    month = date.fromisoformat(data.month + "-01")
    budget = await service.create_budget(user.id, data.category_id, month, data.limit_minor)
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        category_name="",  # Will be filled by service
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
    user=Depends(get_current_user),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetListResponse:
    """
    Get budgets with spending for a given month.
    
    The month is interpreted in the user's timezone (stored in user.timezone).
    Returns budgets with limit, spent, and remaining amounts.
    """
    # Parse month in user's timezone
    user_tz = user.timezone
    month_date = date.fromisoformat(month + "-01")
    
    budgets_data = await service.get_budgets_with_spending(user.id, month_date, user_tz)

    result = []
    for b in budgets_data:
        spent = b["spent_minor"]
        limit = b["limit_minor"]
        result.append(
            BudgetOut(
                id=b["id"],
                user_id=str(user.id),
                category_id=b["category_id"],
                category_name=b["category_name"],
                month=month_date.isoformat(),
                limit_minor=limit,
                spent_minor=spent,
                remaining_minor=limit - spent,
                created_at=b["created_at"],
                updated_at=b["updated_at"],
            )
        )
    return BudgetListResponse(budgets=result)


@router.get("/{budget_id}", response_model=BudgetOut)
async def get_budget(
    budget_id: UUID,
    user=Depends(get_current_user),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    budget = await service.get_budget(budget_id, user.id)
    # Get category name
    
    # We'll add a method to service to get category name
    category_name = await service.get_category_name(budget.category_id, user.id)
    
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        category_name=category_name,
        month=budget.month.isoformat(),
        limit_minor=budget.limit_minor,
        spent_minor=0,  # Not loaded in get_budget
        remaining_minor=budget.limit_minor,
        created_at=budget.created_at.isoformat(),
        updated_at=budget.updated_at.isoformat(),
    )


@router.patch("/{budget_id}", response_model=BudgetOut)
async def update_budget(
    budget_id: UUID,
    data: BudgetUpdate,
    user=Depends(get_current_user),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    if data.limit_minor is None:
        budget = await service.get_budget(budget_id, user.id)
    else:
        budget = await service.update_budget(budget_id, user.id, data.limit_minor)
    category_name = await service.get_category_name(budget.category_id, user.id)
    return BudgetOut(
        id=str(budget.id),
        user_id=str(budget.user_id),
        category_id=str(budget.category_id),
        category_name=category_name,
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
    user=Depends(get_current_user),
    service: BudgetService = Depends(get_budget_service),
) -> None:
    await service.delete_budget(budget_id, user.id)
