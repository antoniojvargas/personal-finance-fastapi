import asyncio
from collections import defaultdict
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.categories.models import Category, CategoryRule
from finance.modules.categories.rule_engine import Rule, RuleEngine
from finance.modules.transactions.models import Transaction


def _match_transactions_sync(
    engine: RuleEngine, items: list[tuple[UUID, str]]
) -> list[tuple[UUID, UUID]]:
    """Run rule matching synchronously off the event loop."""
    matches: list[tuple[UUID, UUID]] = []
    for txn_id, description in items:
        match_result = engine.match(description)
        if match_result.matched and match_result.category_id is not None:
            matches.append((txn_id, UUID(match_result.category_id)))
    return matches


class CategoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self, user_id: UUID, name: str, kind: str, parent_id: UUID | None = None
    ) -> Category:
        category = Category(user_id=user_id, name=name, kind=kind, parent_id=parent_id)
        self.session.add(category)
        await self.session.flush()
        return category

    async def get_by_id(self, category_id: UUID, user_id: UUID) -> Category | None:
        stmt = select(Category).where(Category.id == category_id, Category.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_user(self, user_id: UUID, kind: str | None = None) -> list[Category]:
        stmt = select(Category).where(Category.user_id == user_id)
        if kind:
            stmt = stmt.where(Category.kind == kind)
        stmt = stmt.order_by(Category.parent_id.asc().nullsfirst(), Category.name.asc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update(
        self,
        category_id: UUID,
        user_id: UUID,
        name: str | None = None,
        kind: str | None = None,
        parent_id: UUID | None = None,
    ) -> Category | None:
        values: dict[str, str | UUID] = {}
        if name is not None:
            values["name"] = name
        if kind is not None:
            values["kind"] = kind
        if parent_id is not None:
            values["parent_id"] = parent_id

        if not values:
            return await self.get_by_id(category_id, user_id)

        stmt = (
            update(Category)
            .where(Category.id == category_id, Category.user_id == user_id)
            .values(**values)
            .returning(Category)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete(self, category_id: UUID, user_id: UUID) -> bool:
        stmt = delete(Category).where(Category.id == category_id, Category.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def get_default_categories(self, user_id: UUID) -> list[Category]:
        """Get or create default categories for a new user."""
        # This is a placeholder - in reality you'd check and create defaults
        return await self.list_by_user(user_id)

    # CategoryRule methods
    async def create_rule(
        self, user_id: UUID, pattern: str, match_type: str, category_id: UUID, priority: int = 0
    ) -> CategoryRule:
        rule = CategoryRule(
            user_id=user_id,
            pattern=pattern,
            match_type=match_type,
            category_id=category_id,
            priority=priority,
        )
        self.session.add(rule)
        await self.session.flush()
        return rule

    async def get_rule_by_id(self, rule_id: UUID, user_id: UUID) -> CategoryRule | None:
        stmt = select(CategoryRule).where(
            CategoryRule.id == rule_id, CategoryRule.user_id == user_id
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_rules_by_user(self, user_id: UUID) -> list[CategoryRule]:
        stmt = (
            select(CategoryRule)
            .where(CategoryRule.user_id == user_id)
            .order_by(CategoryRule.priority.desc(), CategoryRule.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_rule(
        self,
        rule_id: UUID,
        user_id: UUID,
        pattern: str | None = None,
        match_type: str | None = None,
        category_id: UUID | None = None,
        priority: int | None = None,
    ) -> CategoryRule | None:
        values = {}
        if pattern is not None:
            values["pattern"] = pattern
        if match_type is not None:
            values["match_type"] = match_type
        if category_id is not None:
            values["category_id"] = category_id
        if priority is not None:
            values["priority"] = priority

        if not values:
            return await self.get_rule_by_id(rule_id, user_id)

        stmt = (
            update(CategoryRule)
            .where(CategoryRule.id == rule_id, CategoryRule.user_id == user_id)
            .values(**values)
            .returning(CategoryRule)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def delete_rule(self, rule_id: UUID, user_id: UUID) -> bool:
        stmt = delete(CategoryRule).where(
            CategoryRule.id == rule_id, CategoryRule.user_id == user_id
        )
        result = await self.session.execute(stmt)
        return result.rowcount > 0

    async def apply_rules(self, user_id: UUID) -> int:
        """
        Apply all user's rules to uncategorized transactions.

        Returns the number of transactions that were categorized.
        """
        # Get all rules for the user, ordered by priority
        rules = await self.list_rules_by_user(user_id)
        if not rules:
            return 0

        # Build rule engine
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
        engine = RuleEngine(rule_objects)

        # Process uncategorized transactions in bounded keyset pages off the event loop
        page_size = 500
        last_id: UUID | None = None
        total_updated = 0

        while True:
            stmt = (
                select(Transaction.id, Transaction.description)
                .where(Transaction.user_id == user_id, Transaction.category_id.is_(None))
                .order_by(Transaction.id)
                .limit(page_size)
            )
            if last_id is not None:
                stmt = stmt.where(Transaction.id > last_id)

            result = await self.session.execute(stmt)
            rows = result.all()
            if not rows:
                break

            last_id = rows[-1].id
            items = [(row.id, row.description) for row in rows]
            matches = await asyncio.to_thread(_match_transactions_sync, engine, items)

            if matches:
                matches_by_category: dict[UUID, list[UUID]] = defaultdict(list)
                for txn_id, matched_category_id in matches:
                    matches_by_category[matched_category_id].append(txn_id)

                for matched_category_id, txn_ids in matches_by_category.items():
                    await self.session.execute(
                        update(Transaction)
                        .where(Transaction.id.in_(txn_ids), Transaction.user_id == user_id)
                        .values(category_id=matched_category_id)
                    )
                total_updated += len(matches)

        if total_updated:
            await self.session.flush()
        return total_updated
