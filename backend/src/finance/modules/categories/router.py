from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.db.engine import get_session
from finance.modules.auth.router import get_current_user
from finance.modules.categories.schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryRuleCreate,
    CategoryRuleListResponse,
    CategoryRuleOut,
    CategoryRuleUpdate,
    CategoryTreeOut,
    CategoryUpdate,
    RulesApplyResponse,
)
from finance.modules.categories.service import CategoryService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/categories",
    tags=["categories"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_category_service(session: AsyncSession = Depends(get_session)) -> CategoryService:
    from finance.modules.categories.repository import CategoryRepository

    return CategoryService(CategoryRepository(session))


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
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.create_category(user.id, data.name, data.kind, data.parent_id)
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
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> list[CategoryTreeOut]:
    categories = await service.list_categories(user.id, kind)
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


# CategoryRule endpoints (must come before /{category_id} to avoid route conflicts)
@router.post("/rules", response_model=CategoryRuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(
    data: CategoryRuleCreate,
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryRuleOut:
    rule = await service.create_rule(
        user.id, data.pattern, data.match_type, data.category_id, data.priority
    )
    return CategoryRuleOut(
        id=str(rule.id),
        user_id=str(rule.user_id),
        pattern=rule.pattern,
        match_type=rule.match_type,
        category_id=str(rule.category_id),
        priority=rule.priority,
        created_at=rule.created_at.isoformat(),
        updated_at=rule.updated_at.isoformat(),
    )


@router.get("/rules", response_model=CategoryRuleListResponse)
async def list_rules(
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryRuleListResponse:
    rules = await service.list_rules(user.id)
    return CategoryRuleListResponse(
        rules=[
            CategoryRuleOut(
                id=str(r.id),
                user_id=str(r.user_id),
                pattern=r.pattern,
                match_type=r.match_type,
                category_id=str(r.category_id),
                priority=r.priority,
                created_at=r.created_at.isoformat(),
                updated_at=r.updated_at.isoformat(),
            )
            for r in rules
        ]
    )


@router.get("/rules/{rule_id}", response_model=CategoryRuleOut)
async def get_rule(
    rule_id: UUID,
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryRuleOut:
    rule = await service.get_rule(rule_id, user.id)
    return CategoryRuleOut(
        id=str(rule.id),
        user_id=str(rule.user_id),
        pattern=rule.pattern,
        match_type=rule.match_type,
        category_id=str(rule.category_id),
        priority=rule.priority,
        created_at=rule.created_at.isoformat(),
        updated_at=rule.updated_at.isoformat(),
    )


@router.patch("/rules/{rule_id}", response_model=CategoryRuleOut)
async def update_rule(
    rule_id: UUID,
    data: CategoryRuleUpdate,
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryRuleOut:
    rule = await service.update_rule(
        rule_id,
        user.id,
        data.pattern,
        data.match_type,
        data.category_id,
        data.priority,
    )
    return CategoryRuleOut(
        id=str(rule.id),
        user_id=str(rule.user_id),
        pattern=rule.pattern,
        match_type=rule.match_type,
        category_id=str(rule.category_id),
        priority=rule.priority,
        created_at=rule.created_at.isoformat(),
        updated_at=rule.updated_at.isoformat(),
    )


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: UUID,
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> None:
    await service.delete_rule(rule_id, user.id)


@router.post("/rules/apply", response_model=RulesApplyResponse)
async def apply_rules(
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> RulesApplyResponse:
    categorized_count = await service.apply_rules(user.id)
    return RulesApplyResponse(
        categorized_count=categorized_count,
        message=f"Applied rules to {categorized_count} transaction(s)",
    )


@router.get("/{category_id}", response_model=CategoryOut)
async def get_category(
    category_id: UUID,
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.get_category(category_id, user.id)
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
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> CategoryOut:
    category = await service.update_category(
        category_id, user.id, data.name, data.kind, data.parent_id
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
    user=Depends(get_current_user),
    service: CategoryService = Depends(get_category_service),
) -> None:
    await service.delete_category(category_id, user.id)
