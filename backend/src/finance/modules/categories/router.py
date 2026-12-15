from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.db.engine import get_session
from finance.modules.categories.schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryTreeOut,
    CategoryUpdate,
)
from finance.modules.categories.service import CategoryService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/categories", tags=["categories"])


def get_category_service(session: AsyncSession = Depends(get_session)) -> CategoryService:
    from finance.modules.categories.repository import CategoryRepository

    return CategoryService(CategoryRepository(session))


async def get_current_user_id() -> UUID:
    from uuid import uuid4

    return uuid4()


def _build_tree(
    categories: list[CategoryOut], parent_id: UUID | None = None
) -> list[CategoryTreeOut]:
    result = []
    for cat in categories:
        if str(cat.parent_id) == str(parent_id) if parent_id else cat.parent_id is None:
            children = _build_tree(categories, cat.id)
            result.append(CategoryTreeOut(**cat.model_dump(), children=children))
    return result


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: CategoryCreate,
    user_id: UUID = Depends(get_current_user_id),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.create_category(user_id, data.name, data.kind, data.parent_id)
    return CategoryOut(
        id=str(category.id),
        user_id=str(category.user_id),
        parent_id=str(category.parent_id) if category.parent_id else None,
        name=category.name,
        kind=category.kind,
        created_at=category.created_at.isoformat(),
        updated_at=category.updated_at.isoformat(),
    )


@router.get("", response_model=list[CategoryTreeOut])
async def list_categories(
    kind: str | None = Query(None, pattern="^(expense|income)$"),
    user_id: UUID = Depends(get_current_user_id),
    service: CategoryService = Depends(get_category_service),
) -> list[CategoryTreeOut]:
    categories = await service.list_categories(user_id, kind)
    flat = [
        CategoryOut(
            id=str(c.id),
            user_id=str(c.user_id),
            parent_id=str(c.parent_id) if c.parent_id else None,
            name=c.name,
            kind=c.kind,
            created_at=c.created_at.isoformat(),
            updated_at=c.updated_at.isoformat(),
        )
        for c in categories
    ]
    return _build_tree(flat)


@router.get("/{category_id}", response_model=CategoryOut)
async def get_category(
    category_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.get_category(category_id, user_id)
    return CategoryOut(
        id=str(category.id),
        user_id=str(category.user_id),
        parent_id=str(category.parent_id) if category.parent_id else None,
        name=category.name,
        kind=category.kind,
        created_at=category.created_at.isoformat(),
        updated_at=category.updated_at.isoformat(),
    )


@router.patch("/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: UUID,
    data: CategoryUpdate,
    user_id: UUID = Depends(get_current_user_id),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.update_category(
        category_id, user_id, data.name, data.kind, data.parent_id
    )
    return CategoryOut(
        id=str(category.id),
        user_id=str(category.user_id),
        parent_id=str(category.parent_id) if category.parent_id else None,
        name=category.name,
        kind=category.kind,
        created_at=category.created_at.isoformat(),
        updated_at=category.updated_at.isoformat(),
    )


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    service: CategoryService = Depends(get_category_service),
) -> None:
    await service.delete_category(category_id, user_id)
