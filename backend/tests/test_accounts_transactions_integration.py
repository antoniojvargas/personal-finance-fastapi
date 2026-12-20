"""Integration tests for accounts and transactions CRUD and filtering."""

from __future__ import annotations

import re
from uuid import uuid4

import pytest
from httpx import AsyncClient

from finance.core.mail import InMemoryMailer, SentEmail


def _extract_token(sent_email: SentEmail) -> str:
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


class TestAccountsCRUD:
    """Tests for account create, read, update, archive, pagination and delete."""

    @pytest.mark.asyncio
    async def test_accounts_full_lifecycle(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "acc-crud@test.com")
        headers_cookies = {"session": cookie}

        # Create two accounts
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies=headers_cookies,
        )
        assert resp.status_code == 201
        acc1 = resp.json()
        acc1_id = acc1["id"]
        assert acc1["current_balance_minor"] == 100000

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Savings",
                "type": "savings",
                "currency": "EUR",
                "opening_balance_minor": 50000,
            },
            cookies=headers_cookies,
        )
        assert resp.status_code == 201
        acc2_id = resp.json()["id"]

        # List with pagination (limit=1)
        page1 = await async_client.get("/api/accounts?limit=1", cookies=headers_cookies)
        assert page1.status_code == 200
        body1 = page1.json()
        assert len(body1["accounts"]) == 1
        assert body1["next_cursor"] is not None

        page2 = await async_client.get(
            f"/api/accounts?limit=1&cursor={body1['next_cursor']}",
            cookies=headers_cookies,
        )
        assert page2.status_code == 200
        assert len(page2.json()["accounts"]) == 1

        # Get account detail
        get_resp = await async_client.get(f"/api/accounts/{acc1_id}", cookies=headers_cookies)
        assert get_resp.status_code == 200
        assert get_resp.json()["name"] == "Checking"

        # Update account
        patch_resp = await async_client.patch(
            f"/api/accounts/{acc1_id}",
            json={"name": "Main Checking", "opening_balance_minor": 120000},
            cookies=headers_cookies,
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["name"] == "Main Checking"
        assert patch_resp.json()["opening_balance_minor"] == 120000

        # Archive account and verify include_archived filtering
        arch_resp = await async_client.patch(
            f"/api/accounts/{acc2_id}/archive", cookies=headers_cookies
        )
        assert arch_resp.status_code == 204

        active_list = await async_client.get("/api/accounts", cookies=headers_cookies)
        assert len(active_list.json()["accounts"]) == 1

        all_list = await async_client.get(
            "/api/accounts?include_archived=true", cookies=headers_cookies
        )
        assert len(all_list.json()["accounts"]) == 2

        # Delete archived account
        del_resp = await async_client.delete(f"/api/accounts/{acc2_id}", cookies=headers_cookies)
        assert del_resp.status_code == 204

        # 404 for unknown / deleted account
        missing_id = str(uuid4())
        assert (
            await async_client.get(f"/api/accounts/{missing_id}", cookies=headers_cookies)
        ).status_code == 404
        assert (
            await async_client.patch(
                f"/api/accounts/{missing_id}",
                json={"name": "Ghost"},
                cookies=headers_cookies,
            )
        ).status_code == 404
        assert (
            await async_client.patch(f"/api/accounts/{missing_id}/archive", cookies=headers_cookies)
        ).status_code == 404
        assert (
            await async_client.delete(f"/api/accounts/{missing_id}", cookies=headers_cookies)
        ).status_code == 404


class TestTransactionsCRUD:
    """Tests for transaction create, read, list filters, update and delete."""

    @pytest.mark.asyncio
    async def test_transactions_full_lifecycle_and_filters(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "txn-crud@test.com")
        cookies = {"session": cookie}

        acc_resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 0,
            },
            cookies=cookies,
        )
        assert acc_resp.status_code == 201
        account_id = acc_resp.json()["id"]

        cat_exp_resp = await async_client.post(
            "/api/categories",
            json={"name": "Groceries Test", "kind": "expense"},
            cookies=cookies,
        )
        assert cat_exp_resp.status_code == 201
        expense_cat_id = cat_exp_resp.json()["id"]

        cat_inc_resp = await async_client.post(
            "/api/categories",
            json={"name": "Bonus Test", "kind": "income"},
            cookies=cookies,
        )
        assert cat_inc_resp.status_code == 201
        income_cat_id = cat_inc_resp.json()["id"]

        # Create categorized expense and uncategorized income
        exp_resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2026-01-10",
                "amount_minor": -5000,
                "description": "Weekly groceries",
                "category_id": expense_cat_id,
                "notes": "Market",
            },
            cookies=cookies,
        )
        assert exp_resp.status_code == 201
        exp_id = exp_resp.json()["id"]

        inc_resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2026-01-20",
                "amount_minor": 20000,
                "description": "Consulting payout",
            },
            cookies=cookies,
        )
        assert inc_resp.status_code == 201
        inc_id = inc_resp.json()["id"]

        # List with various filters
        by_acc = await async_client.get(
            f"/api/transactions?account_id={account_id}", cookies=cookies
        )
        assert by_acc.status_code == 200
        assert len(by_acc.json()["transactions"]) == 2

        by_cat = await async_client.get(
            f"/api/transactions?category_id={expense_cat_id}", cookies=cookies
        )
        assert [t["id"] for t in by_cat.json()["transactions"]] == [exp_id]

        by_date = await async_client.get(
            "/api/transactions?from_date=2026-01-15&to_date=2026-01-31",
            cookies=cookies,
        )
        assert [t["id"] for t in by_date.json()["transactions"]] == [inc_id]

        by_q = await async_client.get("/api/transactions?q=grocer", cookies=cookies)
        assert [t["id"] for t in by_q.json()["transactions"]] == [exp_id]

        by_uncat = await async_client.get("/api/transactions?uncategorized=true", cookies=cookies)
        assert [t["id"] for t in by_uncat.json()["transactions"]] == [inc_id]

        # Pagination
        page1 = await async_client.get("/api/transactions?limit=1", cookies=cookies)
        assert len(page1.json()["transactions"]) == 1
        assert page1.json()["next_cursor"] is not None
        page2 = await async_client.get(
            f"/api/transactions?limit=1&cursor={page1.json()['next_cursor']}",
            cookies=cookies,
        )
        assert len(page2.json()["transactions"]) == 1

        # Get transaction detail
        get_resp = await async_client.get(f"/api/transactions/{exp_id}", cookies=cookies)
        assert get_resp.status_code == 200
        assert get_resp.json()["description"] == "Weekly groceries"

        # Update transaction
        patch_resp = await async_client.patch(
            f"/api/transactions/{inc_id}",
            json={
                "booked_on": "2026-01-21",
                "amount_minor": 25000,
                "description": "Consulting payout updated",
                "category_id": income_cat_id,
                "notes": "Paid in full",
            },
            cookies=cookies,
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["amount_minor"] == 25000
        assert patch_resp.json()["category_id"] == income_cat_id

        # Delete transaction
        del_resp = await async_client.delete(f"/api/transactions/{exp_id}", cookies=cookies)
        assert del_resp.status_code == 204

        # 404 cases
        missing_id = str(uuid4())
        assert (
            await async_client.get(f"/api/transactions/{missing_id}", cookies=cookies)
        ).status_code == 404
        assert (
            await async_client.patch(
                f"/api/transactions/{missing_id}",
                json={"description": "Nope"},
                cookies=cookies,
            )
        ).status_code == 404
        assert (
            await async_client.delete(f"/api/transactions/{missing_id}", cookies=cookies)
        ).status_code == 404
