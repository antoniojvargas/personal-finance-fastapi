"""Tests verifying that HTTP requests and worker jobs do not block the event loop."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient

from finance.core.mail import InMemoryMailer
from finance.db.engine import get_session_factory
from finance.modules.categories.models import Category, CategoryKind, CategoryRule, MatchType
from finance.modules.transactions.models import Transaction
from finance.worker.jobs import process_csv_import

_SLOW_CALLBACK_RE = re.compile(r"Executing .+ took \d+\.\d+ seconds")


class _SlowCallbackHandler(logging.Handler):
    """Collects asyncio debug-mode warnings about slow event loop callbacks."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if _SLOW_CALLBACK_RE.search(message):
            self.messages.append(message)


@contextmanager
def capture_slow_callbacks() -> Iterator[list[str]]:
    """Capture slow callback warnings logged by asyncio during a block."""
    loop = asyncio.get_running_loop()
    assert loop.get_debug() is True
    assert loop.slow_callback_duration == 0.05

    logger = logging.getLogger("asyncio")
    handler = _SlowCallbackHandler()
    previous_level = logger.level
    logger.addHandler(handler)
    if previous_level == logging.NOTSET or previous_level > logging.WARNING:
        logger.setLevel(logging.WARNING)
    try:
        yield handler.messages
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> tuple[str, UUID]:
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
    cookie = resp.cookies["session"]

    me_resp = await client.get("/api/auth/me", cookies={"session": cookie})
    assert me_resp.status_code == 200
    return cookie, UUID(me_resp.json()["id"])


async def _create_account(client: AsyncClient, cookie: str) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={
            "name": "Event Loop Test",
            "type": "checking",
            "currency": "EUR",
            "opening_balance_minor": 0,
        },
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


def _build_large_csv(row_count: int) -> bytes:
    """Build a realistic Latin-1 Spanish bank CSV under the 5 MiB upload limit."""
    lines = ["Fecha;Concepto;Importe"]
    base_date = date(2025, 1, 1)
    descriptions = [
        "Compra Supermercado Día estación central",
        "Pago Farmacia López avenida constitución",
        "Café Martínez desayuno reunión cliente",
        "Recibo Iberdrola electricidad mensual hogar",
        "Transferencia nómina mensual empresa tecnológica",
        "Restaurante El Rincón cena aniversario",
    ]
    for i in range(row_count):
        txn_date = (base_date + timedelta(days=i % 365)).isoformat()
        desc = f"{descriptions[i % len(descriptions)]} ref-{i:06d}"
        amount = f"-{(i % 90) + 10},{(i * 7) % 100:02d}"
        lines.append(f"{txn_date};{desc};{amount}")
    return ("\n".join(lines) + "\n").encode("latin-1")


@pytest.mark.asyncio
async def test_import_preview_does_not_block_event_loop(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
) -> None:
    """POST /api/imports/preview with a ~4.3 MiB CSV must not trigger slow callbacks."""
    cookie, _ = await _login_user(async_client, in_memory_mailer, "preview-loop@test.com")
    csv_bytes = _build_large_csv(60000)

    with capture_slow_callbacks() as slow_callbacks:
        resp = await async_client.post(
            "/api/imports/preview",
            files={"file": ("large.csv", csv_bytes, "text/csv")},
            cookies={"session": cookie},
        )

    assert resp.status_code == 200
    assert len(resp.json()["rows"]) == 20
    assert not slow_callbacks, "Slow event loop callbacks detected:\n" + "\n".join(slow_callbacks)


@pytest.mark.asyncio
async def test_create_import_and_worker_do_not_block_event_loop(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
) -> None:
    """POST /api/imports and process_csv_import must not trigger slow callbacks."""
    cookie, _ = await _login_user(async_client, in_memory_mailer, "import-loop@test.com")
    account_id = await _create_account(async_client, cookie)
    csv_bytes = _build_large_csv(30000)
    mapping = json.dumps({"date": "Fecha", "description": "Concepto", "amount": "Importe"})

    with capture_slow_callbacks() as upload_slow_callbacks:
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("large.csv", csv_bytes, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )

    assert resp.status_code == 202
    import_id = resp.json()["import_id"]
    assert not upload_slow_callbacks, "Slow callbacks during POST /api/imports:\n" + "\n".join(
        upload_slow_callbacks
    )

    with capture_slow_callbacks() as worker_slow_callbacks:
        result = await process_csv_import({}, import_id)

    assert result["status"] == "done"
    assert not worker_slow_callbacks, "Slow callbacks during process_csv_import:\n" + "\n".join(
        worker_slow_callbacks
    )


@pytest.mark.asyncio
async def test_apply_rules_does_not_block_event_loop(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
) -> None:
    """POST /api/categories/rules/apply over many transactions must not block the loop."""
    cookie, user_id = await _login_user(async_client, in_memory_mailer, "rules-loop@test.com")
    account_id = await _create_account(async_client, cookie)

    session_factory = get_session_factory()
    async with session_factory() as session:
        category = Category(user_id=user_id, name="Loop Test Expense", kind=CategoryKind.EXPENSE)
        session.add(category)
        await session.flush()

        for idx in range(50):
            session.add(
                CategoryRule(
                    user_id=user_id,
                    category_id=category.id,
                    pattern=rf"comercio\s+inexistente\s+{idx}\b.*",
                    match_type=MatchType.REGEX,
                    priority=idx,
                )
            )

        base_date = date(2025, 1, 1)
        session.add_all(
            [
                Transaction(
                    user_id=user_id,
                    account_id=account_id,
                    booked_on=base_date + timedelta(days=i % 365),
                    amount_minor=-1000,
                    description=f"Compra Supermercado Día estación central referencia número {i}",
                )
                for i in range(5000)
            ]
        )
        await session.commit()

    with capture_slow_callbacks() as slow_callbacks:
        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )

    assert resp.status_code == 200
    assert not slow_callbacks, "Slow event loop callbacks detected:\n" + "\n".join(slow_callbacks)
