from uuid import UUID

from finance.core.errors import NotFound
from finance.core.logging import get_logger
from finance.modules.categories.repository import CategoryRepository

logger = get_logger(__name__)


class CategoryService:
    def __init__(self, repository: CategoryRepository) -> None:
        self.repository = repository

    async def create_category(
        self,
        user_id: UUID,
        name: str,
        kind: str,
        parent_id: UUID | None = None,
    ):
        # Validate parent exists and belongs to user if provided
        if parent_id:
            parent = await self.repository.get_by_id(parent_id, user_id)
            if not parent:
                raise NotFound("Parent category not found")
            # Max 2 levels
            if parent.parent_id:
                raise ValueError("Maximum category depth is 2 levels")

        category = await self.repository.create(user_id, name, kind, parent_id)
        logger.info("category_created", category_id=str(category.id), user_id=str(user_id))
        return category

    async def get_category(self, category_id: UUID, user_id: UUID):
        category = await self.repository.get_by_id(category_id, user_id)
        if not category:
            raise NotFound("Category not found")
        return category

    async def list_categories(self, user_id: UUID, kind: str | None = None):
        return await self.repository.list_by_user(user_id, kind)

    async def update_category(
        self,
        category_id: UUID,
        user_id: UUID,
        name: str | None = None,
        kind: str | None = None,
        parent_id: UUID | None = None,
    ):
        # Validate parent if provided
        if parent_id:
            parent = await self.repository.get_by_id(parent_id, user_id)
            if not parent:
                raise NotFound("Parent category not found")
            if parent.parent_id:
                raise ValueError("Maximum category depth is 2 levels")
            # Prevent circular reference
            if parent_id == category_id:
                raise ValueError("Category cannot be its own parent")

        category = await self.repository.update(category_id, user_id, name, kind, parent_id)
        if not category:
            raise NotFound("Category not found")
        logger.info("category_updated", category_id=str(category_id), user_id=str(user_id))
        return category

    async def delete_category(self, category_id: UUID, user_id: UUID):
        success = await self.repository.delete(category_id, user_id)
        if not success:
            raise NotFound("Category not found")
        logger.info("category_deleted", category_id=str(category_id), user_id=str(user_id))
