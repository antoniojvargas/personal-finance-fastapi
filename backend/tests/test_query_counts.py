"""Regression tests enforcing bounded SQL query counts per request (H7 / R3)."""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient

from finance.core.mail import InMemoryMailer
from finance.modules.accounts.models import Account
from finance.modules.budgets.models import Budget
from finance.modules.categories.models import Category
from finance.modules.transactions.models import Transaction


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> tuple[str, UUID]:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    emails = mailer.get_emails_for(email)
    assert emails
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match
    verify_resp = await client.post("/api/auth/verify", json={"token": match.group(1)})
    assert verify_resp.status_code == 200
    cookie = verify_resp.cookies["session"]

    me_resp = await client.get("/api/auth/me", cookies={"session": cookie})
    assert me_resp.status_code == 200
    return cookie, UUID(me_resp.json()["id"])


async def _create_account(
    client: AsyncClient, cookie: str, name: str = "Checking", currency: str = "EUR"
) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={"name": name, "type": "checking", "currency": currency},
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


class TestSQLQueryBudgets:
    """List endpoints must execute a constant number of SQL statements."""

    @pytest.mark.asyncio
    async def test_list_transactions_100_rows_at_most_3_queries(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        count_queries: Any,
    ) -> None:
        cookie, user_id = await _login_user(async_client, in_memory_mailer, "q-txns@test.com")
        account_id = await _create_account(async_client, cookie)

        async with session_factory() as session:
            base = date(2025, 1, 1)
            session.add_all(
                [
                    Transaction(
                        user_id=user_id,
                        account_id=account_id,
                        booked_on=base + timedelta(days=i % 28),
                        amount_minor=-(100 + i),
                        description=f"Txn {i}",
                    )
                    for i in range(100)
                ]
            )
            await session.commit()

        count_queries.reset()
        resp = await async_client.get("/api/transactions?limit=100", cookies={"session": cookie})
        assert resp.status_code == 200
        assert len(resp.json()["transactions"]) == 100
        assert count_queries.count <= 3, (
            f"Expected <= 3 SQL queries, got {count_queries.count}: {count_queries.statements}"
        )

    @pytest.mark.asyncio
    async def test_list_transfers_30_pairs_at_most_3_queries(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        count_queries: Any,
    ) -> None:
        cookie, user_id = await _login_user(async_client, in_memory_mailer, "q-transfers@test.com")
        from_account = await _create_account(async_client, cookie, name="From EUR")
        to_account = await _create_account(async_client, cookie, name="To EUR")

        async with session_factory() as session:
            base = date(2025, 1, 1)
            for i in range(30):
                transfer_id = uuid.uuid4()
                booked_on = base + timedelta(days=i % 28)
                session.add_all(
                    [
                        Transaction(
                            user_id=user_id,
                            account_id=from_account,
                            booked_on=booked_on,
                            amount_minor=-(5000 + i),
                            description=f"Transfer {i}",
                            transfer_id=transfer_id,
                        ),
                        Transaction(
                            user_id=user_id,
                            account_id=to_account,
                            booked_on=booked_on,
                            amount_minor=5000 + i,
                            description=f"Transfer {i}",
                            transfer_id=transfer_id,
                        ),
                    ]
                )
            # Also insert non-transfer expenses to guard against subquery contamination (H16).
            session.add_all(
                [
                    Transaction(
                        user_id=user_id,
                        account_id=from_account,
                        booked_on=base,
                        amount_minor=-1000,
                        description=f"Regular expense {i}",
                    )
                    for i in range(5)
                ]
            )
            await session.commit()

        count_queries.reset()
        resp = await async_client.get("/api/transfers?limit=50", cookies={"session": cookie})
        assert resp.status_code == 200
        assert len(resp.json()["transfers"]) == 30
        assert count_queries.count <= 3, f"Expected <= 3 SQL queries, got {count_queries.count}"

    @pytest.mark.asyncio
    async def test_list_accounts_and_budgets_at_most_3_queries(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        count_queries: Any,
    ) -> None:
        cookie, user_id = await _login_user(async_client, in_memory_mailer, "q-acc-bud@test.com")

        async with session_factory() as session:
            accounts = [
                Account(user_id=user_id, name=f"Acc {i}", type="checking", currency="EUR")
                for i in range(20)
            ]
            categories = [
                Category(user_id=user_id, name=f"Cat {i}", kind="expense") for i in range(20)
            ]
            session.add_all(accounts + categories)
            await session.flush()

            session.add_all(
                [
                    Budget(
                        user_id=user_id,
                        category_id=cat.id,
                        month=date(2025, 1, 1),
                        limit_minor=50000,
                    )
                    for cat in categories
                ]
            )
            session.add_all(
                [
                    Transaction(
                        user_id=user_id,
                        account_id=accounts[i].id,
                        category_id=categories[i].id,
                        booked_on=date(2025, 1, 15),
                        amount_minor=-1000,
                        description=f"Spend {i}",
                    )
                    for i in range(20)
                ]
            )
            await session.commit()

        count_queries.reset()
        acc_resp = await async_client.get("/api/accounts?limit=50", cookies={"session": cookie})
        assert acc_resp.status_code == 200
        accounts_payload = acc_resp.json()["accounts"]
        assert len(accounts_payload) == 20
        assert all(acc["current_balance_minor"] == -1000 for acc in accounts_payload)
        assert count_queries.count <= 2, (
            f"Expected <= 2 SQL queries (auth + 1 aggregate), got {count_queries.count}: "
            f"{count_queries.statements}"
        )

        count_queries.reset()
        bud_resp = await async_client.get("/api/budgets?month=2025-01", cookies={"session": cookie})
        assert bud_resp.status_code == 200
        assert len(bud_resp.json()["budgets"]) == 20
        assert count_queries.count <= 3

    @pytest.mark.asyncio
    async def test_list_accounts_single_aggregate_matches_balances(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        count_queries: Any,
    ) -> None:
        cookie, user_id = await _login_user(async_client, in_memory_mailer, "q-acc-bal@test.com")

        async with session_factory() as session:
            empty_acc = Account(
                user_id=user_id,
                name="Empty",
                type="checking",
                currency="EUR",
                opening_balance_minor=5000,
            )
            active_acc = Account(
                user_id=user_id,
                name="Active",
                type="checking",
                currency="EUR",
                opening_balance_minor=10000,
            )
            other_acc = Account(
                user_id=user_id,
                name="Other",
                type="savings",
                currency="USD",
                opening_balance_minor=2500,
            )
            session.add_all([empty_acc, active_acc, other_acc])
            await session.flush()

            session.add_all(
                [
                    Transaction(
                        user_id=user_id,
                        account_id=active_acc.id,
                        booked_on=date(2025, 1, 10),
                        amount_minor=-1200,
                        description="Coffee",
                    ),
                    Transaction(
                        user_id=user_id,
                        account_id=active_acc.id,
                        booked_on=date(2025, 1, 11),
                        amount_minor=3500,
                        description="Refund",
                    ),
                    Transaction(
                        user_id=user_id,
                        account_id=other_acc.id,
                        booked_on=date(2025, 1, 12),
                        amount_minor=-500,
                        description="Fee",
                    ),
                ]
            )
            await session.commit()

        count_queries.reset()
        resp = await async_client.get("/api/accounts?limit=50", cookies={"session": cookie})
        assert resp.status_code == 200
        by_name = {a["name"]: a["current_balance_minor"] for a in resp.json()["accounts"]}
        assert by_name == {
            "Empty": 5000,
            "Active": 12300,  # 10000 - 1200 + 3500
            "Other": 2000,  # 2500 - 500
        }
        assert count_queries.count <= 2, (
            f"Expected <= 2 SQL queries (auth + 1 aggregate), got {count_queries.count}: "
            f"{count_queries.statements}"
        )
