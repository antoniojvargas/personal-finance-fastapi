"""Tests verifying that HTTP requests and worker jobs do not block the event loop."""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from finance.core.config import get_settings
from finance.core.mail import InMemoryMailer
from finance.modules.categories.models import Category, CategoryKind, CategoryRule, MatchType
from finance.modules.imports.models import ImportJob, ImportStatus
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


@asynccontextmanager
async def capture_slow_callbacks() -> AsyncIterator[list[str]]:
    """Capture slow callback warnings logged by asyncio during a block."""
    loop = asyncio.get_running_loop()
    assert loop.get_debug() is True
    assert loop.slow_callback_duration == 0.05

    # Finish setup GC and yield so prior synchronous setup work isn't charged to the block.
    gc.collect()
    await asyncio.sleep(0)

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
    """CSV preview parsing (4.3 MiB) and HTTP endpoint must not trigger slow callbacks."""
    from finance.modules.imports.router import _parse_csv_preview

    cookie, _ = await _login_user(async_client, in_memory_mailer, "preview-loop@test.com")
    large_csv = _build_large_csv(60000)

    async with capture_slow_callbacks() as parse_slow_callbacks:
        headers, rows, encoding, delimiter = await _parse_csv_preview(large_csv)

    assert headers == ["Fecha", "Concepto", "Importe"]
    assert len(rows) == 20
    assert encoding in ("cp1252", "latin-1", "utf-8")
    assert delimiter == ";"
    assert not parse_slow_callbacks, "Slow callbacks during _parse_csv_preview:\n" + "\n".join(
        parse_slow_callbacks
    )

    http_csv = _build_large_csv(5000)
    async with capture_slow_callbacks() as http_slow_callbacks:
        resp = await async_client.post(
            "/api/imports/preview",
            files={"file": ("medium.csv", http_csv, "text/csv")},
            cookies={"session": cookie},
        )

    assert resp.status_code == 200
    assert len(resp.json()["rows"]) == 20
    assert not http_slow_callbacks, (
        "Slow callbacks during POST /api/imports/preview:\n" + "\n".join(http_slow_callbacks)
    )


@pytest.mark.asyncio
async def test_create_import_and_worker_do_not_block_event_loop(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """POST /api/imports and 30k-row process_csv_import must not trigger slow callbacks."""
    cookie, user_id = await _login_user(async_client, in_memory_mailer, "import-loop@test.com")
    account_id = await _create_account(async_client, cookie)
    upload_csv = _build_large_csv(5000)
    mapping_dict = {"date": "Fecha", "description": "Concepto", "amount": "Importe"}

    async with capture_slow_callbacks() as upload_slow_callbacks:
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("medium.csv", upload_csv, "text/csv")},
            data={"account_id": str(account_id), "mapping": json.dumps(mapping_dict)},
            cookies={"session": cookie},
        )

    assert resp.status_code == 202
    assert not upload_slow_callbacks, "Slow callbacks during POST /api/imports:\n" + "\n".join(
        upload_slow_callbacks
    )

    upload_dir = Path(get_settings().import_upload_dir)
    await asyncio.to_thread(upload_dir.mkdir, parents=True, exist_ok=True)
    large_path = upload_dir / "event-loop-30k.csv"
    await asyncio.to_thread(large_path.write_bytes, _build_large_csv(30000))

    async with session_factory() as session:
        job = ImportJob(
            user_id=user_id,
            account_id=account_id,
            status=ImportStatus.PENDING,
            file_path=str(large_path),
            mapping=mapping_dict,
        )
        session.add(job)
        await session.commit()
        job_id = str(job.id)

    try:
        async with capture_slow_callbacks() as worker_slow_callbacks:
            result = await process_csv_import({}, job_id)
    finally:
        await asyncio.to_thread(large_path.unlink, True)

    assert result["status"] == "done"
    assert result["inserted"] == 30000
    assert not worker_slow_callbacks, "Slow callbacks during process_csv_import:\n" + "\n".join(
        worker_slow_callbacks
    )


@pytest.mark.asyncio
async def test_apply_rules_does_not_block_event_loop(
    async_client: AsyncClient,
    in_memory_mailer: InMemoryMailer,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """POST /api/categories/rules/apply over many transactions must not block the loop."""
    cookie, user_id = await _login_user(async_client, in_memory_mailer, "rules-loop@test.com")
    account_id = await _create_account(async_client, cookie)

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

    async with capture_slow_callbacks() as slow_callbacks:
        resp = await async_client.post(
            "/api/categories/rules/apply",
            cookies={"session": cookie},
        )

    assert resp.status_code == 200
    assert not slow_callbacks, "Slow event loop callbacks detected:\n" + "\n".join(slow_callbacks)
