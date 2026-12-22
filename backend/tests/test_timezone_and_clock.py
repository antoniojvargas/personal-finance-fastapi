"""Tests for user-timezone month/day boundaries and injectable clock (H4 / Fase 3).

These tests are written first (TDD red phase) to reproduce:
1. An expense on Jan 31 at 23:30 in America/Mexico_City (Feb 1 05:30 UTC)
   must count in the January budget, not February.
2. Monthly spending and cashflow reports must group/anchor months in the
   user's local timezone rather than UTC / server ``date.today()``.
3. A magic link token must remain valid at 14m59s and expire at exactly
   15m00s when driven by an injectable fake clock.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update

from finance.core.mail import InMemoryMailer, SentEmail
from finance.modules.auth.models import User
from finance.modules.transactions.models import Transaction

MEXICO_CITY = "America/Mexico_City"
# 2025-01-31 23:30:00 in America/Mexico_City (UTC-6) == 2025-02-01 05:30:00 UTC.
JAN_31_2330_MEXICO_IN_UTC = datetime(2025, 2, 1, 5, 30, 0, tzinfo=UTC)


class FakeClock:
    """Controllable clock implementing the expected Clock contract."""

    def __init__(self, current: datetime) -> None:
        if current.tzinfo is None:
            raise ValueError("FakeClock requires a timezone-aware datetime")
        self._current = current.astimezone(UTC)

    def now(self) -> datetime:
        return self._current

    def today(self, tz: str = "UTC") -> date:
        return self._current.astimezone(ZoneInfo(tz)).date()

    def advance(self, delta: timedelta) -> None:
        self._current += delta


def _extract_token(sent_email: SentEmail) -> str:
    content = sent_email.text or sent_email.html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    return match.group(1)


async def _login_user_with_timezone(
    client: AsyncClient,
    mailer: InMemoryMailer,
    session_factory: Any,
    email: str,
    timezone: str,
) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202
    token = _extract_token(mailer.get_emails_for(email)[0])
    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200

    async with session_factory() as session:
        await session.execute(update(User).where(User.email == email).values(timezone=timezone))
        await session.commit()

    return resp.cookies["session"]


async def _create_expense_at_instant(
    client: AsyncClient,
    session_factory: Any,
    cookie: str,
    account_id: str,
    category_id: str,
    amount_minor: int,
    description: str,
    instant_utc: datetime,
) -> str:
    resp = await client.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "booked_on": instant_utc.date().isoformat(),
            "amount_minor": amount_minor,
            "description": description,
            "category_id": category_id,
        },
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    txn_id: str = resp.json()["id"]

    async with session_factory() as session:
        await session.execute(
            update(Transaction).where(Transaction.id == txn_id).values(created_at=instant_utc)
        )
        await session.commit()

    return txn_id


class TestUserTimezoneBudgetsAndReports:
    """Budgets and reports must respect the user's configured timezone."""

    @pytest.mark.asyncio
    async def test_expense_on_31st_2330_mexico_city_counts_in_january_budget(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        """An expense at 2025-01-31 23:30 America/Mexico_City (2025-02-01 05:30 UTC)
        must count toward the 2025-01 budget and NOT the 2025-02 budget.
        """
        cookie = await _login_user_with_timezone(
            async_client,
            in_memory_mailer,
            session_factory,
            "tz-budget-mx@test.com",
            MEXICO_CITY,
        )

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Cena", "kind": "expense"},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        category_id = resp.json()["id"]

        for month in ("2025-01", "2025-02"):
            resp = await async_client.post(
                "/api/budgets",
                json={"category_id": category_id, "month": month, "limit_minor": 50000},
                cookies={"session": cookie},
            )
            assert resp.status_code == 201

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Cuenta MX",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        account_id = resp.json()["id"]

        await _create_expense_at_instant(
            async_client,
            session_factory,
            cookie,
            account_id,
            category_id,
            -10000,
            "Cena 31 enero 23:30 CDMX",
            JAN_31_2330_MEXICO_IN_UTC,
        )

        jan_resp = await async_client.get("/api/budgets?month=2025-01", cookies={"session": cookie})
        assert jan_resp.status_code == 200
        jan_budgets = jan_resp.json()["budgets"]
        assert len(jan_budgets) == 1
        assert jan_budgets[0]["spent_minor"] == 10000

        feb_resp = await async_client.get("/api/budgets?month=2025-02", cookies={"session": cookie})
        assert feb_resp.status_code == 200
        feb_budgets = feb_resp.json()["budgets"]
        assert len(feb_budgets) == 1
        assert feb_budgets[0]["spent_minor"] == 0

    @pytest.mark.asyncio
    async def test_monthly_spending_report_groups_by_user_local_month(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        """A spending report grouped by month must place 2025-01-31 23:30
        America/Mexico_City (2025-02-01 05:30 UTC) in 2025-01, not 2025-02.
        """
        cookie = await _login_user_with_timezone(
            async_client,
            in_memory_mailer,
            session_factory,
            "tz-report-mx@test.com",
            MEXICO_CITY,
        )

        resp = await async_client.post(
            "/api/categories",
            json={"name": "Comida", "kind": "expense"},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        category_id = resp.json()["id"]

        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Cuenta MX",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        account_id = resp.json()["id"]

        await _create_expense_at_instant(
            async_client,
            session_factory,
            cookie,
            account_id,
            category_id,
            -12500,
            "Gasto nocturno fin de mes CDMX",
            JAN_31_2330_MEXICO_IN_UTC,
        )

        resp = await async_client.get(
            "/api/reports/spending?from=2025-01-01&to=2025-02-28&group_by=month&currency=EUR",
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert items == [{"group": "2025-01 (EUR)", "amount_minor": 12500, "count": 1}]

    @pytest.mark.asyncio
    async def test_cashflow_report_uses_user_timezone_instead_of_server_today(
        self,
        test_app: FastAPI,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        """Without reference_date, cashflow must anchor on clock.today(user.timezone)."""
        from finance.core.clock import get_clock

        fake_clock = FakeClock(JAN_31_2330_MEXICO_IN_UTC)
        test_app.dependency_overrides[get_clock] = lambda: fake_clock
        try:
            cookie = await _login_user_with_timezone(
                async_client,
                in_memory_mailer,
                session_factory,
                "tz-cashflow-mx@test.com",
                MEXICO_CITY,
            )

            resp = await async_client.get(
                "/api/reports/cashflow?months=1&currency=EUR",
                cookies={"session": cookie},
            )
            assert resp.status_code == 200
            months = resp.json()["months"]
            assert len(months) == 1
            assert months[0]["month"] == "2025-01"
        finally:
            test_app.dependency_overrides.pop(get_clock, None)


class TestMagicLinkExpirationWithFakeClock:
    """Magic link tokens must expire at exactly 15 minutes using an injectable clock."""

    @pytest.mark.asyncio
    async def test_magic_link_valid_at_14m59s_and_expired_at_15m00s(
        self,
        test_app: FastAPI,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Token is accepted at 14:59 and rejected at exactly 15:00."""
        from finance.core.clock import get_clock

        fake_clock = FakeClock(datetime(2025, 1, 31, 12, 0, 0, tzinfo=UTC))
        test_app.dependency_overrides[get_clock] = lambda: fake_clock
        try:
            email_ok = "clock-ok@test.com"
            in_memory_mailer.clear()
            resp = await async_client.post("/api/auth/magic-link", json={"email": email_ok})
            assert resp.status_code == 202
            token_ok = _extract_token(in_memory_mailer.get_emails_for(email_ok)[0])

            fake_clock.advance(timedelta(minutes=14, seconds=59))
            resp = await async_client.post("/api/auth/verify", json={"token": token_ok})
            assert resp.status_code == 200

            email_expired = "clock-expired@test.com"
            in_memory_mailer.clear()
            resp = await async_client.post("/api/auth/magic-link", json={"email": email_expired})
            assert resp.status_code == 202
            token_expired = _extract_token(in_memory_mailer.get_emails_for(email_expired)[0])

            fake_clock.advance(timedelta(minutes=15))
            resp = await async_client.post("/api/auth/verify", json={"token": token_expired})
            assert resp.status_code == 401
            assert resp.json()["error"]["code"] == "UNAUTHORIZED"
        finally:
            test_app.dependency_overrides.pop(get_clock, None)
