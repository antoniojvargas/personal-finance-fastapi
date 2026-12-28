from datetime import date
from typing import Protocol
from uuid import UUID

from finance.core.errors import NotFound, ValidationError
from finance.core.logging import get_logger
from finance.modules.budgets.models import Budget
from finance.modules.categories.service import CategoryLookupProtocol

logger = get_logger(__name__)


class BudgetRepositoryProtocol(Protocol):
    """Repository contract required by BudgetService."""

    async def create(
        self, user_id: UUID, category_id: UUID, month: date, limit_minor: int
    ) -> Budget: ...

    async def get_by_id(self, budget_id: UUID, user_id: UUID) -> Budget | None: ...

    async def update(self, budget_id: UUID, user_id: UUID, limit_minor: int) -> Budget | None: ...

    async def delete(self, budget_id: UUID, user_id: UUID) -> bool: ...

    async def get_budget_with_spending(
        self, user_id: UUID, month: date, user_tz: str = "UTC"
    ) -> list[dict]: ...


class BudgetService:
    def __init__(
        self,
        repository: BudgetRepositoryProtocol,
        category_repository: CategoryLookupProtocol,
    ) -> None:
        self.repository = repository
        self.category_repository = category_repository

    async def create_budget(
        self,
        user_id: UUID,
        category_id: UUID,
        month: date,
        limit_minor: int,
    ):
        # Validate category exists and is expense type
        category = await self.category_repository.get_by_id(category_id, user_id)
        if not category:
            raise NotFound("Category not found")
        if category.kind != "expense":
            raise ValidationError("Budgets can only be set for expense categories")

        budget = await self.repository.create(user_id, category_id, month, limit_minor)
        logger.info("budget_created", budget_id=str(budget.id), user_id=str(user_id))
        return budget

    async def get_budget(self, budget_id: UUID, user_id: UUID):
        budget = await self.repository.get_by_id(budget_id, user_id)
        if not budget:
            raise NotFound("Budget not found")
        return budget

    async def get_category_name(self, category_id: UUID, user_id: UUID) -> str:
        category = await self.category_repository.get_by_id(category_id, user_id)
        if not category:
            return ""
        return category.name

    async def update_budget(self, budget_id: UUID, user_id: UUID, limit_minor: int):
        budget = await self.repository.update(budget_id, user_id, limit_minor)
        if not budget:
            raise NotFound("Budget not found")
        logger.info("budget_updated", budget_id=str(budget_id), user_id=str(user_id))
        return budget

    async def delete_budget(self, budget_id: UUID, user_id: UUID):
        success = await self.repository.delete(budget_id, user_id)
        if not success:
            raise NotFound("Budget not found")
        logger.info("budget_deleted", budget_id=str(budget_id), user_id=str(user_id))

    async def get_budgets_with_spending(
        self, user_id: UUID, month: date, user_tz: str
    ) -> list[dict]:
        return await self.repository.get_budget_with_spending(user_id, month, user_tz)
