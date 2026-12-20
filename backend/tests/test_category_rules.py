"""Tests for CategoryRule CRUD and RuleEngine."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from finance.core.mail import InMemoryMailer, SentEmail
from finance.modules.categories.rule_engine import (
    MatchType,
    Rule,
    RuleEngine,
    RuleValidationError,
    validate_rule,
)


class TestRuleValidation:
    """Tests for rule validation."""

    def test_contains_pattern_valid(self) -> None:
        """Valid contains pattern should pass."""
        validate_rule("uber", "contains")
        validate_rule("uber eats", "contains")
        validate_rule("x" * 200, "contains")  # max length

    def test_contains_pattern_too_long(self) -> None:
        """Contains pattern over 200 chars should fail."""
        with pytest.raises(RuleValidationError):
            validate_rule("x" * 201, "contains")

    def test_contains_pattern_empty(self) -> None:
        """Empty pattern should fail."""
        with pytest.raises(RuleValidationError):
            validate_rule("", "contains")
        with pytest.raises(RuleValidationError):
            validate_rule("   ", "contains")

    def test_regex_pattern_valid(self) -> None:
        """Valid regex pattern should pass."""
        validate_rule(r"uber|lyft", "regex")
        validate_rule(r"\d+", "regex")
        validate_rule(r"uber.*eats", "regex")

    def test_regex_pattern_too_long(self) -> None:
        """Regex pattern over 200 chars should fail."""
        with pytest.raises(RuleValidationError):
            validate_rule("x" * 201, "regex")

    def test_regex_invalid(self) -> None:
        """Invalid regex should fail."""
        with pytest.raises(RuleValidationError):
            validate_rule(r"[", "regex")
        with pytest.raises(RuleValidationError):
            validate_rule(r"*", "regex")

    def test_regex_valid_alternation(self) -> None:
        """Valid regex with alternation should pass."""
        validate_rule(r"uber|lyft", "regex")
        validate_rule(r"uber|lyft|bolt", "regex")


class TestRuleEngineNormalization:
    """Tests for RuleEngine text normalization."""

    def test_normalize_lowercase(self) -> None:
        assert RuleEngine.normalize("UBER") == "uber"

    def test_normalize_accents(self) -> None:
        assert RuleEngine.normalize("café") == "cafe"
        assert RuleEngine.normalize("niño") == "nino"
        assert RuleEngine.normalize(" naïve ") == "naive"

    def test_normalize_whitespace(self) -> None:
        assert RuleEngine.normalize("  uber   eats  ") == "uber eats"
        assert RuleEngine.normalize("\tuber\neats\r") == "uber eats"

    def test_normalize_empty(self) -> None:
        assert RuleEngine.normalize("") == ""
        assert RuleEngine.normalize("   ") == ""

    def test_normalize_mixed(self) -> None:
        assert RuleEngine.normalize("  UBER   EATS  ") == "uber eats"
        assert RuleEngine.normalize("Café\n\tRestaurant") == "cafe restaurant"


class TestRuleEngineMatching:
    """Tests for RuleEngine matching logic."""

    def setup_method(self) -> None:
        self.rules = [
            Rule(
                id="1",
                pattern="uber",
                match_type=MatchType.CONTAINS,
                category_id="cat-transport",
                priority=10,
            ),
            Rule(
                id="2",
                pattern="uber eats",
                match_type=MatchType.CONTAINS,
                category_id="cat-food",
                priority=5,
            ),
            Rule(
                id="3",
                pattern=r"uber.*eats",
                match_type=MatchType.REGEX,
                category_id="cat-food",
                priority=8,
            ),
            Rule(
                id="4",
                pattern="salary",
                match_type=MatchType.CONTAINS,
                category_id="cat-income",
                priority=15,
            ),
        ]
        self.engine = RuleEngine(self.rules)

    def test_contains_match(self) -> None:
        result = self.engine.match("Uber ride to work")
        assert result.matched is True
        assert result.category_id == "cat-transport"
        assert result.rule_id == "1"

    def test_contains_match_case_insensitive(self) -> None:
        result = self.engine.match("UBER ride")
        assert result.matched is True
        assert result.category_id == "cat-transport"

    def test_contains_no_match(self) -> None:
        result = self.engine.match("Lyft ride")
        assert result.matched is False
        assert result.category_id is None

    def test_regex_match(self) -> None:
        # Test that regex matching works - the regex matches but the contains rule
        # has higher priority (10 vs 8), so the contains rule wins.
        # This verifies the regex engine works and priority ordering is respected.
        result = self.engine.match("uber eats delivery")
        assert result.matched is True
        # Contains rule (priority 10) wins over regex (priority 8)
        assert result.category_id == "cat-transport"
        assert result.rule_id == "1"

        # Verify the regex DOES match by checking with a RuleEngine that only has the regex
        regex_only_engine = RuleEngine(
            [
                Rule(
                    id="3",
                    pattern=r"uber.*eats",
                    match_type=MatchType.REGEX,
                    category_id="cat-food",
                    priority=8,
                ),
            ]
        )
        result = regex_only_engine.match("uber eats delivery")
        assert result.matched is True
        assert result.category_id == "cat-food"
        assert result.rule_id == "3"

    def test_priority_higher_wins(self) -> None:
        # "uber eats" matches both rule 1 (priority 10) and rule 2 (priority 5)
        # Rule 1 has higher priority, should win
        result = self.engine.match("uber eats order")
        assert result.matched is True
        assert result.category_id == "cat-transport"
        assert result.rule_id == "1"

    def test_regex_higher_priority_wins(self) -> None:
        # "uber eats delivery" matches rule 1 (priority 10), rule 2 (5), rule 3 (8)
        # Rule 1 has highest priority (10)
        result = self.engine.match("uber eats delivery")
        assert result.matched is True
        assert result.category_id == "cat-transport"
        assert result.rule_id == "1"

    def test_salary_match_high_priority(self) -> None:
        result = self.engine.match("Monthly salary deposit")
        assert result.matched is True
        assert result.category_id == "cat-income"
        assert result.rule_id == "4"

    def test_accent_normalization(self) -> None:
        result = self.engine.match("café restaurant")
        # Should normalize "café" to "cafe" but no rule for cafe
        assert result.matched is False

    def test_empty_description(self) -> None:
        result = self.engine.match("")
        assert result.matched is False

    def test_whitespace_collapsing(self) -> None:
        result = self.engine.match("  uber   eats  ")
        assert result.matched is True
        assert result.rule_id == "1"  # Higher priority "uber" wins


class TestRuleEngineUnicode:
    """Tests for Unicode handling."""

    def test_various_accents(self) -> None:
        rules = [
            Rule(
                id="1",
                pattern="cafe",
                match_type=MatchType.CONTAINS,
                category_id="cat-food",
                priority=10,
            ),
        ]
        engine = RuleEngine(rules)

        assert engine.match("café").matched is True
        assert engine.match("café").category_id == "cat-food"
        assert engine.match("café").matched is True

    def test_arabic_normalization(self) -> None:
        rules = [
            Rule(
                id="1",
                pattern="مطعم",
                match_type=MatchType.CONTAINS,
                category_id="cat-food",
                priority=10,
            ),
        ]
        engine = RuleEngine(rules)
        # Arabic should normalize but not match latin
        assert engine.match("مطعم").matched is True


class TestRuleCRUD:
    """Integration tests for CategoryRule CRUD via API."""

    @pytest.mark.asyncio
    async def test_create_rule(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "rule@test.com")

        # Create category first
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Transport", "kind": "expense"},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        category_id = resp.json()["id"]

        # Create rule
        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["pattern"] == "uber"
        assert data["match_type"] == "contains"
        assert data["category_id"] == category_id
        assert data["priority"] == 10

    @pytest.mark.asyncio
    async def test_create_rule_regex_validation(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "regex@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        # Invalid regex should fail
        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "[",
                "match_type": "regex",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422

        # Valid regex should work
        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": r"uber|lyft",
                "match_type": "regex",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

    @pytest.mark.asyncio
    async def test_list_rules(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "list@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Cat1", "kind": "expense"},
            cookies={"session": cookie},
        )
        cat1 = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Cat2", "kind": "expense"},
            cookies={"session": cookie},
        )
        cat2 = resp.json()["id"]

        await async_client.post(
            "/api/categories/rules",
            json={"pattern": "uber", "match_type": "contains", "category_id": cat1, "priority": 10},
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/categories/rules",
            json={"pattern": "lyft", "match_type": "contains", "category_id": cat2, "priority": 5},
            cookies={"session": cookie},
        )

        resp = await async_client.get("/api/categories/rules", cookies={"session": cookie})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["rules"]) == 2
        # Should be ordered by priority desc
        assert data["rules"][0]["priority"] == 10
        assert data["rules"][1]["priority"] == 5

    @pytest.mark.asyncio
    async def test_get_rule(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "get@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Test", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        rule_id = resp.json()["id"]

        resp = await async_client.get(
            f"/api/categories/rules/{rule_id}", cookies={"session": cookie}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == rule_id
        assert data["pattern"] == "uber"

    @pytest.mark.asyncio
    async def test_update_rule(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "update@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Test", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        rule_id = resp.json()["id"]

        resp = await async_client.patch(
            f"/api/categories/rules/{rule_id}",
            json={"pattern": "lyft", "priority": 20},
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["pattern"] == "lyft"
        assert data["priority"] == 20

    @pytest.mark.asyncio
    async def test_delete_rule(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "delete@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Test", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        rule_id = resp.json()["id"]

        resp = await async_client.delete(
            f"/api/categories/rules/{rule_id}", cookies={"session": cookie}
        )
        assert resp.status_code == 204

        # Verify deleted
        resp = await async_client.get(
            f"/api/categories/rules/{rule_id}", cookies={"session": cookie}
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_rule_user_isolation(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        """User A cannot see User B's rules."""
        cookie_a = await _login_user(async_client, in_memory_mailer, "usera@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "A Cat", "kind": "expense"},
            cookies={"session": cookie_a},
        )
        cat_a = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": cat_a,
                "priority": 10,
            },
            cookies={"session": cookie_a},
        )
        assert resp.status_code == 201

        cookie_b = await _login_user(async_client, in_memory_mailer, "userb@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "B Cat", "kind": "expense"},
            cookies={"session": cookie_b},
        )
        cat_b = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "lyft",
                "match_type": "contains",
                "category_id": cat_b,
                "priority": 10,
            },
            cookies={"session": cookie_b},
        )
        assert resp.status_code == 201

        # User A should only see their rules
        resp = await async_client.get("/api/categories/rules", cookies={"session": cookie_a})
        rules_a = resp.json()["rules"]
        assert len(rules_a) == 1
        assert rules_a[0]["pattern"] == "uber"

        # User B should only see their rules
        resp = await async_client.get("/api/categories/rules", cookies={"session": cookie_b})
        rules_b = resp.json()["rules"]
        assert len(rules_b) == 1
        assert rules_b[0]["pattern"] == "lyft"

    @pytest.mark.asyncio
    async def test_rule_category_must_belong_to_user(
        self, async_client: AsyncClient, in_memory_mailer: InMemoryMailer
    ) -> None:
        """Cannot create rule with another user's category."""
        cookie_a = await _login_user(async_client, in_memory_mailer, "usera@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "A Cat", "kind": "expense"},
            cookies={"session": cookie_a},
        )
        cat_a = resp.json()["id"]

        cookie_b = await _login_user(async_client, in_memory_mailer, "userb@test.com")

        # Try to use A's category
        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": cat_a,
                "priority": 10,
            },
            cookies={"session": cookie_b},
        )
        assert resp.status_code == 404  # Category not found for user B


class TestRulesApply:
    """Tests for POST /api/categories/rules/apply endpoint."""

    @pytest.mark.asyncio
    async def test_apply_rules_categorizes_transactions(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that apply_rules categorizes uncategorized transactions."""
        cookie = await _login_user(async_client, in_memory_mailer, "apply@test.com")

        # Create category
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Transport", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        # Create rule
        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Create uncategorized transactions
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        # Create transactions without category
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,
                "description": "Uber ride",
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-16",
                "amount_minor": -3000,
                "description": "Lyft ride",
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-17",
                "amount_minor": -2000,
                "description": "Bus ticket",
            },
            cookies={"session": cookie},
        )

        # Apply rules
        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["categorized_count"] == 1  # Only "Uber ride" matches
        assert "Applied rules to 1 transaction" in data["message"]

        # Verify transaction was categorized
        resp = await async_client.get("/api/transactions", cookies={"session": cookie})
        transactions = resp.json()["transactions"]
        categorized = [t for t in transactions if t.get("category_id") is not None]
        assert len(categorized) == 1
        assert categorized[0]["description"] == "Uber ride"

    @pytest.mark.asyncio
    async def test_apply_rules_no_rules_returns_zero(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that apply_rules returns 0 when no rules exist."""
        cookie = await _login_user(async_client, in_memory_mailer, "apply2@test.com")

        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["categorized_count"] == 0

    @pytest.mark.asyncio
    async def test_apply_rules_idempotent(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that applying rules twice doesn't double-categorize."""
        cookie = await _login_user(async_client, in_memory_mailer, "apply3@test.com")

        # Create category and rule
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "starbucks",
                "match_type": "contains",
                "category_id": category_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Create account and transaction
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,
                "description": "Starbucks coffee",
            },
            cookies={"session": cookie},
        )

        # Apply first time
        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        assert resp.json()["categorized_count"] == 1

        # Apply second time - should not re-categorize
        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        assert resp.json()["categorized_count"] == 0  # Already categorized

    @pytest.mark.asyncio
    async def test_apply_rules_respects_priority(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that higher priority rules win."""
        cookie = await _login_user(async_client, in_memory_mailer, "prio@test.com")

        # Create categories
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Transport", "kind": "expense"},
            cookies={"session": cookie},
        )
        transport_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        # Create rules: uber -> transport (priority 10), uber eats -> food (priority 20)
        await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber",
                "match_type": "contains",
                "category_id": transport_id,
                "priority": 10,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/categories/rules",
            json={
                "pattern": "uber eats",
                "match_type": "contains",
                "category_id": food_id,
                "priority": 20,
            },
            cookies={"session": cookie},
        )

        # Create account and transaction
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        # "uber eats delivery" matches both, but uber eats (priority 20) should win
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,
                "description": "uber eats delivery",
            },
            cookies={"session": cookie},
        )

        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        assert resp.json()["categorized_count"] == 1

        # Verify it was categorized as Food (higher priority rule)
        resp = await async_client.get("/api/transactions", cookies={"session": cookie})
        txns = resp.json()["transactions"]
        categorized = [t for t in txns if t.get("category_id") is not None]
        assert len(categorized) == 1
        assert categorized[0]["category_id"] == food_id  # Higher priority wins


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202
    token = _extract_token(mailer.get_emails_for(email)[0])
    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


def _extract_token(sent_email: SentEmail) -> str:
    import re

    content = sent_email.text or sent_email.html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)
