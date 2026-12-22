"""Tests ensuring each HTTP POST request performs exactly one DB commit."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.mail import InMemoryMailer


@contextmanager
def count_session_commits(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Spy on AsyncSession.commit and count invocations inside the context."""
    original_commit = AsyncSession.commit
    counter = [0]

    async def _spied_commit(self: AsyncSession) -> None:
        counter[0] += 1
        await original_commit(self)

    monkeypatch.setattr(AsyncSession, "commit", _spied_commit)
    try:
        yield counter
    finally:
        monkeypatch.setattr(AsyncSession, "commit", original_commit)


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    emails = mailer.get_emails_for(email)
    assert emails
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match
    resp = await client.post("/api/auth/verify", json={"token": match.group(1)})
    assert resp.status_code == 200
    return resp.cookies["session"]


@pytest.mark.asyncio
async def test_single_commit_per_post_request(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every mutating POST endpoint must commit the request session exactly once."""
    cookie = await _login_user(async_client, in_memory_mailer, "single-commit@test.com")
    cookies = {"session": cookie}

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Primary",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 10000,
            },
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/accounts committed {commits[0]} times"
    account_id = resp.json()["id"]

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/accounts",
            json={
                "name": "Savings",
                "type": "savings",
                "currency": "EUR",
                "opening_balance_minor": 0,
            },
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/accounts (2) committed {commits[0]} times"
    savings_id = resp.json()["id"]

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/categories",
            json={"name": "SingleCommitFood", "kind": "expense"},
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/categories committed {commits[0]} times"
    category_id = resp.json()["id"]

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/transactions",
            json={
                "account_id": account_id,
                "booked_on": "2025-01-15",
                "amount_minor": -1500,
                "description": "Coffee",
                "category_id": category_id,
            },
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/transactions committed {commits[0]} times"

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/budgets",
            json={
                "category_id": category_id,
                "month": "2025-01",
                "limit_minor": 50000,
            },
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/budgets committed {commits[0]} times"

    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/transfers",
            json={
                "from_account_id": account_id,
                "to_account_id": savings_id,
                "booked_on": "2025-01-16",
                "from_amount_minor": -2000,
                "to_amount_minor": 2000,
                "description": "Move to savings",
            },
            cookies=cookies,
        )
    assert resp.status_code == 201
    assert commits[0] == 1, f"POST /api/transfers committed {commits[0]} times"

    csv_bytes = b"Fecha,Concepto,Importe\n2025-01-10,Bakery,-4.50\n"
    mapping = json.dumps({"date": "Fecha", "description": "Concepto", "amount": "Importe"})
    with count_session_commits(monkeypatch) as commits:
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("statement.csv", csv_bytes, "text/csv")},
            data={"account_id": account_id, "mapping": mapping},
            cookies=cookies,
        )
    assert resp.status_code == 202
    assert commits[0] == 1, f"POST /api/imports committed {commits[0]} times"
