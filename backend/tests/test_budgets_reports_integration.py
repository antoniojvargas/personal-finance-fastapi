"""Integration tests for budgets and reports."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from finance.core.mail import InMemoryMailer, SentEmail


def _extract_token(sent_email: SentEmail) -> str:
    import re

    content = sent_email.text or sent_email.html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202
    token = _extract_token(mailer.get_emails_for(email)[0])
    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


class TestBudgetsCRUD:
    """Tests for budget CRUD operations."""

    @pytest.mark.asyncio
    async def test_create_budget(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test creating a budget for an expense category."""
        cookie = await _login_user(async_client, in_memory_mailer, "budget@test.com")

        # Create expense category
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        category_id = resp.json()["id"]

        # Create budget
        resp = await async_client.post(
            "/api/budgets",
            json={
                "category_id": category_id,
                "month": "2024-01",
                "limit_minor": 50000,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["limit_minor"] == 50000
        assert data["category_id"] == category_id
        assert data["month"] == "2024-01-01"
        assert data["spent_minor"] == 0
        assert data["remaining_minor"] == 50000

    @pytest.mark.asyncio
    async def test_create_budget_income_category_fails(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that creating a budget for income category fails."""
        cookie = await _login_user(async_client, in_memory_mailer, "budget2@test.com")

        # Create income category
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Salary", "kind": "income"},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        category_id = resp.json()["id"]

        # Try to create budget for income category
        resp = await async_client.post(
            "/api/budgets",
            json={
                "category_id": category_id,
                "month": "2024-01",
                "limit_minor": 50000,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_list_budgets(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test listing budgets for a month."""
        cookie = await _login_user(async_client, in_memory_mailer, "budget3@test.com")

        # Create category and budget
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Transport", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-02", "limit_minor": 30000},
            cookies={"session": cookie},
        )

        # List budgets
        resp = await async_client.get("/api/budgets?month=2024-02", cookies={"session": cookie})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["budgets"]) == 1
        assert data["budgets"][0]["limit_minor"] == 30000

    @pytest.mark.asyncio
    async def test_update_budget(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test updating a budget limit."""
        cookie = await _login_user(async_client, in_memory_mailer, "budget4@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Entertainment", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-03", "limit_minor": 20000},
            cookies={"session": cookie},
        )
        budget_id = resp.json()["id"]

        # Update budget
        resp = await async_client.patch(
            f"/api/budgets/{budget_id}",
            json={"limit_minor": 25000},
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        assert resp.json()["limit_minor"] == 25000

    @pytest.mark.asyncio
    async def test_delete_budget(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test deleting a budget."""
        cookie = await _login_user(async_client, in_memory_mailer, "budget5@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Health", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-04", "limit_minor": 10000},
            cookies={"session": cookie},
        )
        budget_id = resp.json()["id"]

        resp = await async_client.delete(f"/api/budgets/{budget_id}", cookies={"session": cookie})
        assert resp.status_code == 204

        # Verify deleted
        resp = await async_client.get("/api/budgets?month=2024-04", cookies={"session": cookie})
        assert resp.json()["budgets"] == []


class TestBudgetSpending:
    """Tests for budget spending calculation."""

    @pytest.mark.asyncio
    async def test_budget_spent_calculation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that budget correctly calculates spent amount."""
        cookie = await _login_user(async_client, in_memory_mailer, "spent@test.com")

        # Create category and budget
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-01", "limit_minor": 50000},
            cookies={"session": cookie},
        )

        # Create account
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

        # Add expense transactions
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": -20000,
                "description": "Groceries",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-20",
                "amount_minor": -15000,
                "description": "Dining",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        # Check budget spending
        resp = await async_client.get("/api/budgets?month=2024-01", cookies={"session": cookie})
        assert resp.status_code == 200
        budgets = resp.json()["budgets"]
        assert len(budgets) == 1
        budget = budgets[0]
        assert budget["limit_minor"] == 50000
        assert budget["spent_minor"] == 35000
        assert budget["remaining_minor"] == 15000

    @pytest.mark.asyncio
    async def test_budget_ignores_income_transactions(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test that budget only counts expenses (negative amounts)."""
        cookie = await _login_user(async_client, in_memory_mailer, "spent2@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-01", "limit_minor": 50000},
            cookies={"session": cookie},
        )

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

        # Add income transaction (positive amount) - should NOT count as spent
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": 50000,
                "description": "Salary",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        # Add expense transaction
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -20000,
                "description": "Groceries",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        resp = await async_client.get("/api/budgets?month=2024-01", cookies={"session": cookie})
        budgets = resp.json()["budgets"]
        assert len(budgets) == 1
        # Only expense should count
        assert budgets[0]["spent_minor"] == 20000


class TestReports:
    """Tests for spending and cashflow reports."""

    @pytest.mark.asyncio
    async def test_spending_report_by_category(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test spending report grouped by category."""
        cookie = await _login_user(async_client, in_memory_mailer, "report@test.com")

        # Create account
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

        # Create categories
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Transport", "kind": "expense"},
            cookies={"session": cookie},
        )
        transport_id = resp.json()["id"]

        # Add transactions
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": -20000,
                "description": "Groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -10000,
                "description": "Bus",
                "category_id": transport_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-20",
                "amount_minor": -5000,
                "description": "Dinner",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # Get spending report by category
        resp = await async_client.get(
            "/api/reports/spending?from=2024-01-01&to=2024-01-31&group_by=category",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 2
        # Should be sorted by amount descending
        assert data["items"][0]["group"] == "Food (EUR)"
        assert data["items"][0]["amount_minor"] == 25000
        assert data["items"][1]["group"] == "Transport (EUR)"
        assert data["items"][1]["amount_minor"] == 10000
        assert data["total_minor"] == 35000

    @pytest.mark.asyncio
    async def test_spending_report_by_month(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test spending report grouped by month."""
        cookie = await _login_user(async_client, in_memory_mailer, "report2@test.com")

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

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        # Add transactions in different months
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": -20000,
                "description": "Jan groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-02-10",
                "amount_minor": -15000,
                "description": "Feb groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # Get spending report by month
        resp = await async_client.get(
            "/api/reports/spending?from=2024-01-01&to=2024-02-28&group_by=month",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 2
        # Should be sorted by amount descending
        assert data["items"][0]["amount_minor"] == 20000
        assert "2024-01" in data["items"][0]["group"]
        assert data["items"][1]["amount_minor"] == 15000
        assert "2024-02" in data["items"][1]["group"]

    @pytest.mark.asyncio
    async def test_spending_report_currency_filter(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test spending report with currency filter."""
        cookie = await _login_user(async_client, in_memory_mailer, "report3@test.com")

        # Create EUR account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "EUR Account",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        eur_account_id = resp.json()["id"]

        # Create USD account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "USD Account",
                "type": "checking",
                "currency": "USD",
                "opening_balance_minor": 50000,
            },
            cookies={"session": cookie},
        )
        usd_account_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        # EUR transaction
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": eur_account_id,
                "booked_on": "2024-01-10",
                "amount_minor": -20000,
                "description": "EUR groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )
        # USD transaction
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": usd_account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -10000,
                "description": "USD lunch",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # Filter by EUR
        resp = await async_client.get(
            "/api/reports/spending?from=2024-01-01&to=2024-01-31&group_by=category&currency=EUR",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 1
        assert data["items"][0]["amount_minor"] == 20000
        assert "(EUR)" in data["items"][0]["group"]

    @pytest.mark.asyncio
    async def test_cashflow_report(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test cashflow report for last N months."""
        cookie = await _login_user(async_client, in_memory_mailer, "cashflow@test.com")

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

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Salary", "kind": "income"},
            cookies={"session": cookie},
        )
        salary_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        # January: income 50000, expense 20000
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": 50000,
                "description": "Salary",
                "category_id": salary_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -20000,
                "description": "Groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # February: income 50000, expense 30000
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-02-10",
                "amount_minor": 50000,
                "description": "Salary",
                "category_id": salary_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-02-15",
                "amount_minor": -30000,
                "description": "Rent",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # Get cashflow for last 2 months (reference date Feb 2024)
        resp = await async_client.get(
            "/api/reports/cashflow?months=2&reference_date=2024-02-28",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["months"]) >= 2

        # Find January and February entries
        jan = next(m for m in data["months"] if m["month"] == "2024-01")
        feb = next(m for m in data["months"] if m["month"] == "2024-02")

        assert jan["income_minor"] == 50000
        assert jan["expense_minor"] == 20000
        assert jan["net_minor"] == 30000

        assert feb["income_minor"] == 50000
        assert feb["expense_minor"] == 30000
        assert feb["net_minor"] == 20000

    @pytest.mark.asyncio
    async def test_cashflow_report_currency_separation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test cashflow report separates currencies."""
        cookie = await _login_user(async_client, in_memory_mailer, "cashflow2@test.com")

        # EUR account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "EUR Acc",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        eur_id = resp.json()["id"]

        # USD account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "USD Acc",
                "type": "checking",
                "currency": "USD",
                "opening_balance_minor": 50000,
            },
            cookies={"session": cookie},
        )
        usd_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Salary", "kind": "income"},
            cookies={"session": cookie},
        )
        salary_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        food_id = resp.json()["id"]

        # EUR income and expense
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": eur_id,
                "booked_on": "2024-01-10",
                "amount_minor": 50000,
                "description": "EUR Salary",
                "category_id": salary_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": eur_id,
                "booked_on": "2024-01-15",
                "amount_minor": -20000,
                "description": "EUR Groceries",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        # USD income and expense
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": usd_id,
                "booked_on": "2024-01-10",
                "amount_minor": 30000,
                "description": "USD Salary",
                "category_id": salary_id,
            },
            cookies={"session": cookie},
        )
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": usd_id,
                "booked_on": "2024-01-15",
                "amount_minor": -10000,
                "description": "USD Food",
                "category_id": food_id,
            },
            cookies={"session": cookie},
        )

        resp = await async_client.get(
            "/api/reports/cashflow?months=1&reference_date=2024-01-31",
            cookies={"session": cookie},
        )
        data = resp.json()
        # Should have separate entries for EUR and USD
        currencies = {m["currency"] for m in data["months"]}
        assert "EUR" in currencies
        assert "USD" in currencies

        eur_month = next(m for m in data["months"] if m["currency"] == "EUR")
        usd_month = next(m for m in data["months"] if m["currency"] == "USD")

        assert eur_month["income_minor"] == 50000
        assert eur_month["expense_minor"] == 20000
        assert usd_month["income_minor"] == 30000
        assert usd_month["expense_minor"] == 10000


class TestTimezoneEdgeCases:
    """Tests for timezone edge cases in budget and report calculations."""

    @pytest.mark.asyncio
    async def test_budget_last_day_negative_timezone(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """
        Test budget spending calculation for a transaction on the last day
        of the month at 23:30 in a negative timezone (e.g., UTC-12).

        The transaction date is stored as DATE (not datetime), so the time
        component doesn't exist in the DB. The test verifies that the
        budget correctly includes transactions on the last day of the month
        regardless of timezone considerations.
        """
        cookie = await _login_user(async_client, in_memory_mailer, "tz@test.com")

        # Create category and budget for January 2024
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-01", "limit_minor": 50000},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Create account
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

        # Add transaction on the LAST day of January (Jan 31)
        # This simulates a transaction at 23:30 in UTC-12 (which would be
        # Jan 31 23:30 UTC-12 = Feb 1 11:30 UTC)
        # But since booked_on is a DATE, it's stored as Jan 31
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-31",
                "amount_minor": -10000,
                "description": "Last day expense",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        # Verify budget includes this transaction
        resp = await async_client.get("/api/budgets?month=2024-01", cookies={"session": cookie})
        assert resp.status_code == 200
        budgets = resp.json()["budgets"]
        assert len(budgets) == 1
        assert budgets[0]["spent_minor"] == 10000

    @pytest.mark.asyncio
    async def test_report_last_day_negative_timezone(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """
        Test spending report includes transaction on last day of month
        in negative timezone.
        """
        cookie = await _login_user(async_client, in_memory_mailer, "tz2@test.com")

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

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        # Transaction on Jan 31 (last day of month)
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-31",
                "amount_minor": -5000,
                "description": "Last day",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        # Verify report includes it
        resp = await async_client.get(
            "/api/reports/spending?from=2024-01-01&to=2024-01-31&group_by=category",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 1
        assert data["items"][0]["amount_minor"] == 5000

    @pytest.mark.asyncio
    async def test_budget_first_day_positive_timezone(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """
        Test budget includes transaction on first day of month
        in positive timezone (e.g., UTC+14).
        """
        cookie = await _login_user(async_client, in_memory_mailer, "tz3@test.com")

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": category_id, "month": "2024-02", "limit_minor": 50000},
            cookies={"session": cookie},
        )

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

        # Transaction on Feb 1 (first day of month)
        # In UTC+14, this would be Jan 31 10:00 UTC
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-02-01",
                "amount_minor": -5000,
                "description": "First day expense",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )

        resp = await async_client.get("/api/budgets?month=2024-02", cookies={"session": cookie})
        assert resp.status_code == 200
        budgets = resp.json()["budgets"]
        assert len(budgets) == 1
        assert budgets[0]["spent_minor"] == 5000


class TestBudgetReportCurrencySeparation:
    """Tests for currency separation in budgets and reports."""

    @pytest.mark.asyncio
    async def test_budget_multiple_currencies(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test budgets correctly track spending per currency."""
        cookie = await _login_user(async_client, in_memory_mailer, "multicurr@test.com")

        # Create EUR budget
        resp = await async_client.post(
            "/api/categories",
            json={"name": "EUR Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        eur_cat = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": eur_cat, "month": "2024-01", "limit_minor": 50000},
            cookies={"session": cookie},
        )

        # Create USD budget
        resp = await async_client.post(
            "/api/categories",
            json={"name": "USD Food", "kind": "expense"},
            cookies={"session": cookie},
        )
        usd_cat = resp.json()["id"]

        resp = await async_client.post(
            "/api/budgets",
            json={"category_id": usd_cat, "month": "2024-01", "limit_minor": 30000},
            cookies={"session": cookie},
        )

        # Create EUR account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "EUR Acc",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        eur_acc = resp.json()["id"]

        # Create USD account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "USD Acc",
                "type": "checking",
                "currency": "USD",
                "opening_balance_minor": 50000,
            },
            cookies={"session": cookie},
        )
        usd_acc = resp.json()["id"]

        # EUR expense
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": eur_acc,
                "booked_on": "2024-01-10",
                "amount_minor": -20000,
                "description": "EUR groceries",
                "category_id": eur_cat,
            },
            cookies={"session": cookie},
        )

        # USD expense
        await async_client.post(
            "/api/transactions",
            json={
                "account_id": usd_acc,
                "booked_on": "2024-01-15",
                "amount_minor": -15000,
                "description": "USD lunch",
                "category_id": usd_cat,
            },
            cookies={"session": cookie},
        )

        # Check EUR budget
        resp = await async_client.get("/api/budgets?month=2024-01", cookies={"session": cookie})
        budgets = resp.json()["budgets"]
        assert len(budgets) == 2

        eur_budget = next(b for b in budgets if b["category_name"] == "EUR Food")
        usd_budget = next(b for b in budgets if b["category_name"] == "USD Food")

        assert eur_budget["spent_minor"] == 20000
        assert eur_budget["remaining_minor"] == 30000
        assert usd_budget["spent_minor"] == 15000
        assert usd_budget["remaining_minor"] == 15000
