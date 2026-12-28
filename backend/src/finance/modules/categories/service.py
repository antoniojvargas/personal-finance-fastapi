from typing import Protocol
from uuid import UUID

from finance.core.errors import NotFound, ValidationError
from finance.core.logging import get_logger
from finance.modules.categories.models import Category, CategoryKind, CategoryRule
from finance.modules.categories.rule_engine import (
    Rule,
    RuleEngine,
    RuleValidationError,
    validate_rule,
)

logger = get_logger(__name__)


class CategoryLookupProtocol(Protocol):
    """Minimal category lookup contract for services that verify category ownership/kind."""

    async def get_by_id(self, category_id: UUID, user_id: UUID) -> Category | None: ...


class CategoryRepositoryProtocol(CategoryLookupProtocol, Protocol):
    """Repository contract required by CategoryService."""

    async def create(
        self, user_id: UUID, name: str, kind: str, parent_id: UUID | None = None
    ) -> Category: ...

    async def list_by_user(self, user_id: UUID, kind: str | None = None) -> list[Category]: ...

    async def update(
        self,
        category_id: UUID,
        user_id: UUID,
        name: str | None = None,
        kind: str | None = None,
        parent_id: UUID | None = None,
    ) -> Category | None: ...

    async def delete(self, category_id: UUID, user_id: UUID) -> bool: ...

    async def create_rule(
        self, user_id: UUID, pattern: str, match_type: str, category_id: UUID, priority: int = 0
    ) -> CategoryRule: ...

    async def get_rule_by_id(self, rule_id: UUID, user_id: UUID) -> CategoryRule | None: ...

    async def list_rules_by_user(self, user_id: UUID) -> list[CategoryRule]: ...

    async def update_rule(
        self,
        rule_id: UUID,
        user_id: UUID,
        pattern: str | None = None,
        match_type: str | None = None,
        category_id: UUID | None = None,
        priority: int | None = None,
    ) -> CategoryRule | None: ...

    async def delete_rule(self, rule_id: UUID, user_id: UUID) -> bool: ...

    async def apply_rules(self, user_id: UUID) -> int: ...


# Default categories structure: (kind, parent_name, name)
# parent_name = None means it's a parent category
DEFAULT_CATEGORIES = [
    # Income
    (CategoryKind.INCOME, None, "Salary"),
    (CategoryKind.INCOME, None, "Freelance"),
    # Expense - Housing
    (CategoryKind.EXPENSE, None, "Housing"),
    (CategoryKind.EXPENSE, "Housing", "Rent"),
    (CategoryKind.EXPENSE, "Housing", "Mortgage"),
    # Expense - Food
    (CategoryKind.EXPENSE, None, "Food"),
    (CategoryKind.EXPENSE, "Food", "Groceries"),
    (CategoryKind.EXPENSE, "Food", "Dining Out"),
    # Expense - Transport
    (CategoryKind.EXPENSE, None, "Transport"),
    (CategoryKind.EXPENSE, "Transport", "Fuel"),
    (CategoryKind.EXPENSE, "Transport", "Public Transport"),
    # Expense - Utilities
    (CategoryKind.EXPENSE, None, "Utilities"),
    (CategoryKind.EXPENSE, "Utilities", "Electricity"),
    (CategoryKind.EXPENSE, "Utilities", "Internet"),
    # Expense - Entertainment
    (CategoryKind.EXPENSE, None, "Entertainment"),
    (CategoryKind.EXPENSE, "Entertainment", "Streaming"),
    (CategoryKind.EXPENSE, "Entertainment", "Gym"),
    # Expense - Health
    (CategoryKind.EXPENSE, None, "Health"),
    (CategoryKind.EXPENSE, "Health", "Pharmacy"),
    (CategoryKind.EXPENSE, "Health", "Doctor"),
]


class CategoryService:
    def __init__(self, repository: CategoryRepositoryProtocol) -> None:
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

    async def create_default_categories(self, user_id: UUID) -> list:
        """Create default categories for a new user."""
        created = []
        parent_map = {}

        for kind, parent_name, name in DEFAULT_CATEGORIES:
            parent_id = None
            if parent_name:
                # Find the parent category we just created
                parent = parent_map.get(parent_name)
                if parent:
                    parent_id = parent.id

            category = await self.repository.create(user_id, name, kind, parent_id)
            created.append(category)

            # Track parent categories for children
            if parent_name is None:
                parent_map[name] = category

        logger.info("default_categories_created", user_id=str(user_id), count=len(created))
        return created

    # CategoryRule methods
    async def create_rule(
        self,
        user_id: UUID,
        pattern: str,
        match_type: str,
        category_id: UUID,
        priority: int = 0,
    ):
        # Validate category exists and belongs to user
        category = await self.repository.get_by_id(category_id, user_id)
        if not category:
            raise NotFound("Category not found")

        # Validate rule pattern
        try:
            validate_rule(pattern, match_type)
        except RuleValidationError as e:
            raise ValidationError(str(e)) from e

        rule = await self.repository.create_rule(
            user_id, pattern, match_type, category_id, priority
        )
        logger.info("rule_created", rule_id=str(rule.id), user_id=str(user_id))
        return rule

    async def get_rule(self, rule_id: UUID, user_id: UUID):
        rule = await self.repository.get_rule_by_id(rule_id, user_id)
        if not rule:
            raise NotFound("Rule not found")
        return rule

    async def list_rules(self, user_id: UUID):
        return await self.repository.list_rules_by_user(user_id)

    async def update_rule(
        self,
        rule_id: UUID,
        user_id: UUID,
        pattern: str | None = None,
        match_type: str | None = None,
        category_id: UUID | None = None,
        priority: int | None = None,
    ):
        # Validate category if provided
        if category_id:
            category = await self.repository.get_by_id(category_id, user_id)
            if not category:
                raise NotFound("Category not found")

        # Validate pattern if provided
        if pattern is not None and match_type is not None:
            try:
                validate_rule(pattern, match_type)
            except RuleValidationError as e:
                raise ValidationError(str(e)) from e
        elif pattern is not None:
            # Need current match_type to validate
            rule = await self.get_rule(rule_id, user_id)
            try:
                validate_rule(pattern, rule.match_type)
            except RuleValidationError as e:
                raise ValidationError(str(e)) from e
        elif match_type is not None:
            # Need current pattern to validate
            rule = await self.get_rule(rule_id, user_id)
            try:
                validate_rule(rule.pattern, match_type)
            except RuleValidationError as e:
                raise ValidationError(str(e)) from e

        rule = await self.repository.update_rule(
            rule_id, user_id, pattern, match_type, category_id, priority
        )
        if not rule:
            raise NotFound("Rule not found")
        logger.info("rule_updated", rule_id=str(rule_id), user_id=str(user_id))
        return rule

    async def delete_rule(self, rule_id: UUID, user_id: UUID):
        success = await self.repository.delete_rule(rule_id, user_id)
        if not success:
            raise NotFound("Rule not found")
        logger.info("rule_deleted", rule_id=str(rule_id), user_id=str(user_id))

    def build_rule_engine(self, rules: list) -> RuleEngine:
        """Build a RuleEngine from a list of rule objects (from repository)."""
        rule_objects = [
            Rule(
                id=str(r.id),
                pattern=r.pattern,
                match_type=r.match_type,
                category_id=str(r.category_id),
                priority=r.priority,
            )
            for r in rules
        ]
        return RuleEngine(rule_objects)

    async def apply_rules(self, user_id: UUID) -> int:
        """
        Apply all user's rules to uncategorized transactions.

        Returns the number of transactions that were categorized.
        """
        return await self.repository.apply_rules(user_id)
