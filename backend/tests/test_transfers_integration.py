"""Integration tests for transfers and cross-module functionality."""

from __future__ import annotations

import re
from datetime import date, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.mail import InMemoryMailer, SentEmail


def _extract_token(sent_email: SentEmail) -> str:
    content = sent_email.text or sent_email.html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    """Login a user and return session cookie."""
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202
    token = _extract_token(mailer.get_emails_for(email)[0])
    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


class TestUserIsolation:
    """Test that users cannot access each other's data across all endpoints."""

    @pytest.mark.asyncio
    async def test_accounts_isolation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """User A cannot see User B's accounts."""
        # User A creates account
        in_memory_mailer.clear()
        cookie_a = await _login_user(async_client, in_memory_mailer, "usera@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "A's Checking", "type": "checking", "currency": "EUR"},
            cookies={"session": cookie_a},
        )
        assert resp.status_code == 201
        account_a_id = resp.json()["id"]

        # User B creates account
        in_memory_mailer.clear()
        cookie_b = await _login_user(async_client, in_memory_mailer, "userb@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "B's Savings", "type": "savings", "currency": "EUR"},
            cookies={"session": cookie_b},
        )
        assert resp.status_code == 201

        # User A lists accounts - should only see their own
        resp = await async_client.get("/api/accounts", cookies={"session": cookie_a})
        assert resp.status_code == 200
        accounts = resp.json()["accounts"]
        assert len(accounts) == 1
        assert accounts[0]["id"] == account_a_id

        # User A cannot GET User B's account
        resp = await async_client.get("/api/accounts", cookies={"session": cookie_b})
        account_b_id = resp.json()["accounts"][0]["id"]

        resp = await async_client.get(
            f"/api/accounts/{account_b_id}", cookies={"session": cookie_a}
        )
        assert resp.status_code == 404  # Not found for A

    @pytest.mark.asyncio
    async def test_transactions_isolation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """User A cannot see User B's transactions."""
        # Setup User A with account
        in_memory_mailer.clear()
        cookie_a = await _login_user(async_client, in_memory_mailer, "usera@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "A Checking", "type": "checking", "currency": "EUR"},
            cookies={"session": cookie_a},
        )
        account_a = resp.json()["id"]

        # Setup User B with account
        in_memory_mailer.clear()
        cookie_b = await _login_user(async_client, in_memory_mailer, "userb@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "B Checking", "type": "checking", "currency": "EUR"},
            cookies={"session": cookie_b},
        )
        account_b = resp.json()["id"]

        # User A creates transaction
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_a,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,
                "description": "A's coffee",
            },
            cookies={"session": cookie_a},
        )
        assert resp.status_code == 201

        # User B creates transaction
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_b,
                "booked_on": "2024-01-15",
                "amount_minor": -3000,
                "description": "B's tea",
            },
            cookies={"session": cookie_b},
        )
        assert resp.status_code == 201

        # User A lists transactions - should only see their own
        resp = await async_client.get("/api/transactions", cookies={"session": cookie_a})
        assert resp.status_code == 200
        txns = resp.json()["transactions"]
        assert len(txns) == 1
        assert "coffee" in txns[0]["description"]

    @pytest.mark.asyncio
    async def test_transfers_isolation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """User A cannot see User B's transfers."""
        # Setup User A
        in_memory_mailer.clear()
        cookie_a = await _login_user(async_client, in_memory_mailer, "usera@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "A From", "type": "checking", "currency": "EUR"},
            cookies={"session": cookie_a},
        )
        a_from = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "A To", "type": "savings", "currency": "EUR"},
            cookies={"session": cookie_a},
        )
        a_to = resp.json()["id"]

        # User A creates transfer
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": a_from,
                "to_account_id": a_to,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,
                "to_amount_minor": 10000,
                "description": "A's transfer",
            },
            cookies={"session": cookie_a},
        )
        assert resp.status_code == 201
        transfer_a_id = resp.json()["transfer_id"]

        # Setup User B
        in_memory_mailer.clear()
        cookie_b = await _login_user(async_client, in_memory_mailer, "userb@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={"name": "B From", "type": "checking", "currency": "EUR"},
            cookies={"session": cookie_b},
        )
        b_from = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "B To", "type": "savings", "currency": "EUR"},
            cookies={"session": cookie_b},
        )
        b_to = resp.json()["id"]

        # User B creates transfer
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": b_from,
                "to_account_id": b_to,
                "booked_on": "2024-01-15",
                "from_amount_minor": -5000,
                "to_amount_minor": 5000,
                "description": "B's transfer",
            },
            cookies={"session": cookie_b},
        )
        assert resp.status_code == 201

        # User A lists transfers - should only see their own
        resp = await async_client.get("/api/transfers", cookies={"session": cookie_a})
        assert resp.status_code == 200
        transfers = resp.json()["transfers"]
        assert len(transfers) == 1
        assert transfers[0]["transfer_id"] == transfer_a_id

        # User A cannot access User B's transfer
        resp = await async_client.get("/api/transfers", cookies={"session": cookie_b})
        transfer_b_id = resp.json()["transfers"][0]["transfer_id"]

        resp = await async_client.get(
            f"/api/transfers/{transfer_b_id}", cookies={"session": cookie_a}
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_categories_isolation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """User A cannot see User B's custom categories (defaults are per-user)."""
        in_memory_mailer.clear()
        cookie_a = await _login_user(async_client, in_memory_mailer, "catusera@test.com")

        # User A creates custom category
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Custom Cat", "kind": "expense"},
            cookies={"session": cookie_a},
        )
        assert resp.status_code == 201
        cat_a_id = resp.json()["id"]

        # User B
        in_memory_mailer.clear()
        cookie_b = await _login_user(async_client, in_memory_mailer, "catuserb@test.com")

        # User B lists categories - should see defaults but not A's custom
        resp = await async_client.get("/api/categories", cookies={"session": cookie_b})
        assert resp.status_code == 200
        cats = resp.json()
        cat_ids = [c["id"] for c in cats]
        assert cat_a_id not in cat_ids

        # User B creates their own custom
        resp = await async_client.post(
            "/api/categories",
            json={"name": "B Custom", "kind": "expense"},
            cookies={"session": cookie_b},
        )
        cat_b_id = resp.json()["id"]

        # User A should not see B's custom
        resp = await async_client.get("/api/categories", cookies={"session": cookie_a})
        cat_ids = [c["id"] for c in resp.json()]
        assert cat_b_id not in cat_ids


class TestBalanceWithTransfers:
    """Test that account balances correctly include transfer amounts."""

    @pytest.mark.asyncio
    async def test_balance_includes_transfer_out(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Balance decreases when transferring out."""
        cookie = await _login_user(async_client, in_memory_mailer, "balance@test.com")

        # Create two accounts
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
        checking_id = resp.json()["id"]
        checking_initial = resp.json()["current_balance_minor"]
        assert checking_initial == 100000

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Savings",
                "type": "savings",
                "currency": "EUR",
                "opening_balance_minor": 50000,
            },
            cookies={"session": cookie},
        )
        savings_id = resp.json()["id"]

        # Transfer 30000 from checking to savings
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": checking_id,
                "to_account_id": savings_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -30000,
                "to_amount_minor": 30000,
                "description": "Save money",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Check balances
        resp = await async_client.get("/api/accounts", cookies={"session": cookie})
        accounts = resp.json()["accounts"]

        checking = next(a for a in accounts if a["id"] == checking_id)
        savings = next(a for a in accounts if a["id"] == savings_id)

        assert checking["current_balance_minor"] == 70000  # 100000 - 30000
        assert savings["current_balance_minor"] == 80000  # 50000 + 30000

    @pytest.mark.asyncio
    async def test_balance_with_mixed_transactions_and_transfers(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Balance correctly combines regular transactions and transfers."""
        cookie = await _login_user(async_client, in_memory_mailer, "mixed@test.com")

        # Create account with 100000 opening balance
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Main",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        # Add income transaction
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-10",
                "amount_minor": 50000,
                "description": "Salary",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Add expense transaction
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-12",
                "amount_minor": -20000,
                "description": "Rent",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Create second account for transfer
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Savings",
                "type": "savings",
                "currency": "EUR",
                "opening_balance_minor": 0,
            },
            cookies={"session": cookie},
        )
        savings_id = resp.json()["id"]

        # Transfer out 10000
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": account_id,
                "to_account_id": savings_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,
                "to_amount_minor": 10000,
                "description": "Save",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Final balance = 100000 + 50000 - 20000 - 10000 = 120000
        resp = await async_client.get("/api/accounts", cookies={"session": cookie})
        accounts = resp.json()["accounts"]
        main = next(a for a in accounts if a["id"] == account_id)
        assert main["current_balance_minor"] == 120000

    @pytest.mark.asyncio
    async def test_transfer_between_different_currencies(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Transfer between accounts with different currencies works (amounts provided explicitly)."""
        cookie = await _login_user(async_client, in_memory_mailer, "fx@test.com")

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

        # Transfer 100 EUR -> 110 USD (amounts provided explicitly)
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": eur_id,
                "to_account_id": usd_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,  # -100.00 EUR
                "to_amount_minor": 11000,  # +110.00 USD
                "description": "FX transfer",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201

        # Check balances in respective currencies
        resp = await async_client.get("/api/accounts", cookies={"session": cookie})
        accounts = resp.json()["accounts"]

        eur_acc = next(a for a in accounts if a["id"] == eur_id)
        usd_acc = next(a for a in accounts if a["id"] == usd_id)

        assert eur_acc["current_balance_minor"] == 90000  # 100000 - 10000
        assert eur_acc["currency"] == "EUR"
        assert usd_acc["current_balance_minor"] == 61000  # 50000 + 11000
        assert usd_acc["currency"] == "USD"


class TestCursorPagination:
    """Test cursor pagination stability and correctness."""

    @pytest.mark.asyncio
    async def test_cursor_pagination_stable_order(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Pagination returns stable order across pages."""
        cookie = await _login_user(async_client, in_memory_mailer, "cursor@test.com")

        # Create account
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Test",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 1000000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        # Create 25 transactions on different dates
        base_date = date(2024, 1, 1)
        for i in range(25):
            txn_date = base_date + timedelta(days=i)
            resp = await async_client.post(
                "/api/transactions",
                json={
                    "account_id": account_id,
                    "booked_on": txn_date.isoformat(),
                    "amount_minor": -1000,
                    "description": f"Transaction {i}",
                },
                cookies={"session": cookie},
            )
            assert resp.status_code == 201

        # Fetch all with small page size
        all_txns = []
        cursor = None
        for _ in range(5):
            params = {"limit": "5"}
            if cursor:
                params["cursor"] = cursor
            resp = await async_client.get(
                "/api/transactions", params=params, cookies={"session": cookie}
            )
            assert resp.status_code == 200
            data = resp.json()
            all_txns.extend(data["transactions"])
            cursor = data["next_cursor"]
            if not cursor:
                break

        # Should have all 25
        assert len(all_txns) == 25

        # Verify order: booked_on desc, then id desc
        for i in range(len(all_txns) - 1):
            curr = all_txns[i]
            next_ = all_txns[i + 1]
            curr_date = date.fromisoformat(curr["booked_on"])
            next_date = date.fromisoformat(next_["booked_on"])
            assert curr_date >= next_date
            if curr_date == next_date:
                assert UUID(curr["id"]) > UUID(next_["id"])

    @pytest.mark.asyncio
    async def test_cursor_pagination_transfers(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Transfer pagination works correctly."""
        cookie = await _login_user(async_client, in_memory_mailer, "tcursor@test.com")

        # Create accounts
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "From",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 1000000,
            },
            cookies={"session": cookie},
        )
        from_id = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "To", "type": "savings", "currency": "EUR", "opening_balance_minor": 0},
            cookies={"session": cookie},
        )
        to_id = resp.json()["id"]

        # Create 10 transfers
        for i in range(10):
            resp = await async_client.post(
                "/api/transfers",
                json={
                    "from_account_id": from_id,
                    "to_account_id": to_id,
                    "booked_on": (date(2024, 1, 1) + timedelta(days=i)).isoformat(),
                    "from_amount_minor": -1000,
                    "to_amount_minor": 1000,
                    "description": f"Transfer {i}",
                },
                cookies={"session": cookie},
            )
            assert resp.status_code == 201

        # Paginate
        all_transfers = []
        cursor = None
        for _ in range(3):
            params = {"limit": "4"}
            if cursor:
                params["cursor"] = cursor
            resp = await async_client.get(
                "/api/transfers", params=params, cookies={"session": cookie}
            )
            assert resp.status_code == 200
            data = resp.json()
            all_transfers.extend(data["transfers"])
            cursor = data["next_cursor"]
            if not cursor:
                break

        assert len(all_transfers) == 10

    @pytest.mark.asyncio
    async def test_cursor_pagination_accounts(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Account pagination works correctly."""
        cookie = await _login_user(async_client, in_memory_mailer, "acursor@test.com")

        # Create 10 accounts
        for i in range(10):
            resp = await async_client.post(
                "/api/accounts",
                json={"name": f"Account {i}", "type": "checking", "currency": "EUR"},
                cookies={"session": cookie},
            )
            assert resp.status_code == 201

        # Paginate
        all_accounts = []
        cursor = None
        for _ in range(3):
            params = {"limit": "4"}
            if cursor:
                params["cursor"] = cursor
            resp = await async_client.get(
                "/api/accounts", params=params, cookies={"session": cookie}
            )
            assert resp.status_code == 200
            data = resp.json()
            all_accounts.extend(data["accounts"])
            cursor = data["next_cursor"]
            if not cursor:
                break

        assert len(all_accounts) == 10


class TestSignAndCategoryValidation:
    """Test validation of amount sign matching category kind."""

    @pytest.mark.asyncio
    async def test_expense_category_requires_negative_amount(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Expense category rejects positive amount."""
        cookie = await _login_user(async_client, in_memory_mailer, "sign@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Test",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories", json={"name": "Food", "kind": "expense"}, cookies={"session": cookie}
        )
        category_id = resp.json()["id"]

        # Try to create transaction with positive amount and expense category
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": 5000,  # Positive!
                "description": "Should fail",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422
        error = resp.json()
        assert error["error"]["code"] == "VALIDATION_ERROR"

    @pytest.mark.asyncio
    async def test_income_category_requires_positive_amount(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Income category rejects negative amount."""
        cookie = await _login_user(async_client, in_memory_mailer, "sign2@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Test",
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
        category_id = resp.json()["id"]

        # Try to create transaction with negative amount and income category
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,  # Negative!
                "description": "Should fail",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422
        error = resp.json()
        assert error["error"]["code"] == "VALIDATION_ERROR"

    @pytest.mark.asyncio
    async def test_transfer_category_must_be_expense(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Transfer rejects income category."""
        cookie = await _login_user(async_client, in_memory_mailer, "tsign@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "From",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        from_id = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "To", "type": "savings", "currency": "EUR", "opening_balance_minor": 0},
            cookies={"session": cookie},
        )
        to_id = resp.json()["id"]

        # Create income category
        resp = await async_client.post(
            "/api/categories",
            json={"name": "Salary", "kind": "income"},
            cookies={"session": cookie},
        )
        category_id = resp.json()["id"]

        # Try transfer with income category
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": from_id,
                "to_account_id": to_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,
                "to_amount_minor": 10000,
                "description": "Should fail",
                "category_id": category_id,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422
        error = resp.json()
        assert error["error"]["code"] == "VALIDATION_ERROR"

    @pytest.mark.asyncio
    async def test_transfer_sign_validation(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Transfer validates from_amount negative and to_amount positive."""
        cookie = await _login_user(async_client, in_memory_mailer, "tsign2@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "From",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        from_id = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "To", "type": "savings", "currency": "EUR", "opening_balance_minor": 0},
            cookies={"session": cookie},
        )
        to_id = resp.json()["id"]

        # from_amount positive (should be negative)
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": from_id,
                "to_account_id": to_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": 10000,  # Wrong sign!
                "to_amount_minor": 10000,
                "description": "Should fail",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422

        # to_amount negative (should be positive)
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": from_id,
                "to_account_id": to_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,
                "to_amount_minor": -10000,  # Wrong sign!
                "description": "Should fail",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_update_transaction_validates_category_sign(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """PATCH /api/transactions validates category kind vs amount sign."""
        cookie = await _login_user(async_client, in_memory_mailer, "upsign@test.com")

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Test",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        account_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories", json={"name": "Food", "kind": "expense"}, cookies={"session": cookie}
        )
        cat_expense = resp.json()["id"]

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Salary", "kind": "income"},
            cookies={"session": cookie},
        )
        cat_income = resp.json()["id"]

        # Create valid expense transaction
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2024-01-15",
                "amount_minor": -5000,
                "description": "Coffee",
                "category_id": cat_expense,
            },
            cookies={"session": cookie},
        )
        txn_id = resp.json()["id"]

        # Update to income category with negative amount -> should fail
        resp = await async_client.patch(
            f"/api/transactions/{txn_id}",
            json={"category_id": cat_income},
            cookies={"session": cookie},
        )
        assert resp.status_code == 422


class TestTransferDeleteCascade:
    """Test that deleting one transfer leg deletes both."""

    @pytest.mark.asyncio
    async def test_delete_transfer_removes_both_legs(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        db_session: AsyncSession,
    ) -> None:
        """DELETE /api/transfers/{id} removes both transactions."""
        cookie = await _login_user(async_client, in_memory_mailer, "del@test.com")

        # Create accounts
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "From",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        from_id = resp.json()["id"]
        resp = await async_client.post(
            "/api/accounts",
            json={"name": "To", "type": "savings", "currency": "EUR", "opening_balance_minor": 0},
            cookies={"session": cookie},
        )
        to_id = resp.json()["id"]

        # Create transfer
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": from_id,
                "to_account_id": to_id,
                "booked_on": "2024-01-15",
                "from_amount_minor": -10000,
                "to_amount_minor": 10000,
                "description": "To delete",
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        transfer_id = resp.json()["transfer_id"]

        # Verify both transactions exist
        resp = await async_client.get("/api/transactions", cookies={"session": cookie})
        all_txns = resp.json()["transactions"]
        transfer_txns = [t for t in all_txns if t.get("transfer_id") == transfer_id]
        assert len(transfer_txns) == 2

        # Delete transfer
        resp = await async_client.delete(
            f"/api/transfers/{transfer_id}", cookies={"session": cookie}
        )
        assert resp.status_code == 204

        # Verify both transactions gone
        resp = await async_client.get("/api/transactions", cookies={"session": cookie})
        all_txns = resp.json()["transactions"]
        transfer_txns = [t for t in all_txns if t.get("transfer_id") == transfer_id]
        assert len(transfer_txns) == 0

        # Verify transfer endpoint returns 404
        resp = await async_client.get(f"/api/transfers/{transfer_id}", cookies={"session": cookie})
        assert resp.status_code == 404
