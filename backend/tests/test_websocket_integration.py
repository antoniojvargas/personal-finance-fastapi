"""Integration tests for WebSocket real-time updates."""

from __future__ import annotations

import asyncio
import json
import re
import socket
from collections.abc import AsyncGenerator
from datetime import date
from uuid import UUID

import pytest
import pytest_asyncio
import uvicorn
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from finance.core.event_publisher import get_event_publisher
from finance.core.mail import InMemoryMailer

FRONTEND_ORIGIN = "http://localhost:5173"


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    """Login a user and return the session cookie."""
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    sent = mailer.get_emails_for(email)
    assert sent, f"No emails sent to {email}"
    content = sent[0].text or sent[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    token = match.group(1)

    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


async def _get_user_id(client: AsyncClient, cookie: str) -> str:
    resp = await client.get("/api/auth/me", cookies={"session": cookie})
    assert resp.status_code == 200
    return str(resp.json()["id"])


async def _create_account(client: AsyncClient, cookie: str) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={
            "name": "Checking",
            "type": "checking",
            "currency": "EUR",
            "opening_balance_minor": 0,
        },
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


async def _create_import_job(
    client: AsyncClient,
    cookie: str,
    account_id: UUID,
) -> UUID:
    content = b"""Fecha,Concepto,Importe
2024-01-15,Salario,1500.00
2024-01-16,Supermercado,-50.25
"""
    mapping = {
        "date": "Fecha",
        "description": "Concepto",
        "amount": "Importe",
    }
    resp = await client.post(
        "/api/imports",
        files={"file": ("test.csv", content, "text/csv")},
        data={"account_id": str(account_id), "mapping": json.dumps(mapping)},
        cookies={"session": cookie},
    )
    assert resp.status_code == 202
    return UUID(resp.json()["import_id"])


@pytest.fixture
def websocket_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest_asyncio.fixture
async def websocket_url(test_app: FastAPI, websocket_port: int) -> AsyncGenerator[str, None]:
    """Run the test app with uvicorn on an ephemeral port for real WS connections."""
    config = uvicorn.Config(
        test_app,
        host="127.0.0.1",
        port=websocket_port,
        lifespan="off",
        log_level="warning",
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if task.done():
                await task
            await asyncio.sleep(0.01)
        yield f"ws://127.0.0.1:{websocket_port}"
    finally:
        server.should_exit = True
        await task


async def _wait_for_subscription(redis_url: str, user_id: str) -> None:
    """Wait until the WebSocket handler subscribed to the user's Redis channels."""
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    try:
        async with asyncio.timeout(2.0):
            while True:
                result = await client.pubsub_numsub(f"import:{user_id}")
                if result and result[0][1] > 0:
                    return
                await asyncio.sleep(0.02)
    except TimeoutError:
        pytest.fail("WebSocket did not subscribe to Redis channel in time")
    finally:
        await client.aclose()


class TestWebSocketAuth:
    """Tests for WebSocket authentication and Origin validation."""

    @pytest.mark.asyncio
    async def test_foreign_origin_rejected(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        websocket_url: str,
    ) -> None:
        """WebSocket connection with foreign Origin should be rejected."""
        cookie = await _login_user(async_client, in_memory_mailer, "wsforeign@test.com")
        with pytest.raises((InvalidStatus, ConnectionClosed)) as exc_info:
            async with connect(
                f"{websocket_url}/api/ws",
                additional_headers={"Origin": "https://evil.com", "Cookie": f"session={cookie}"},
            ) as ws:
                await ws.recv()
        assert isinstance(exc_info.value, InvalidStatus)
        assert exc_info.value.response.status_code == 403

    @pytest.mark.asyncio
    async def test_missing_origin_rejected(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        websocket_url: str,
    ) -> None:
        """WebSocket connection without Origin should be rejected."""
        cookie = await _login_user(async_client, in_memory_mailer, "wsnoorigin@test.com")
        with pytest.raises((InvalidStatus, ConnectionClosed)) as exc_info:
            async with connect(
                f"{websocket_url}/api/ws",
                additional_headers={"Cookie": f"session={cookie}"},
            ) as ws:
                await ws.recv()
        assert isinstance(exc_info.value, InvalidStatus)
        assert exc_info.value.response.status_code == 403

    @pytest.mark.asyncio
    async def test_missing_session_rejected(
        self,
        websocket_url: str,
    ) -> None:
        """WebSocket connection without session cookie should be rejected."""
        with pytest.raises((InvalidStatus, ConnectionClosed)) as exc_info:
            async with connect(
                f"{websocket_url}/api/ws",
                additional_headers={"Origin": FRONTEND_ORIGIN},
            ) as ws:
                await ws.recv()
        assert isinstance(exc_info.value, InvalidStatus)
        assert exc_info.value.response.status_code == 403


class TestWebSocketProgress:
    """Tests for WebSocket progress notifications."""

    @pytest.mark.asyncio
    async def test_user_receives_own_progress(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        redis_url: str,
        websocket_url: str,
    ) -> None:
        """User should receive their own import job progress via WebSocket."""
        from finance.worker.jobs import process_csv_import

        cookie = await _login_user(async_client, in_memory_mailer, "wsprogress1@test.com")
        user_id = await _get_user_id(async_client, cookie)
        account_id = await _create_account(async_client, cookie)
        job_id = await _create_import_job(async_client, cookie, account_id)

        async with connect(
            f"{websocket_url}/api/ws",
            additional_headers={"Origin": FRONTEND_ORIGIN, "Cookie": f"session={cookie}"},
        ) as ws:
            await _wait_for_subscription(redis_url, user_id)

            result = await process_csv_import(object(), str(job_id))
            assert result["inserted"] == 2

            received = None
            for _ in range(20):
                message = await asyncio.wait_for(ws.recv(), timeout=3.0)
                data = json.loads(message)
                if (
                    data.get("type") == "import_progress"
                    and data.get("payload", {}).get("job_id") == str(job_id)
                    and data.get("payload", {}).get("status") == "done"
                    and data.get("payload", {}).get("processed") == 2
                ):
                    received = data
                    break

            assert received is not None, "Did not receive import_progress message"
            payload = received["payload"]
            assert payload["status"] == "done"
            assert payload["inserted"] == 2
            assert payload["duplicates"] == 0
            assert "total" in payload
            assert "errors_count" in payload

    @pytest.mark.asyncio
    async def test_other_user_does_not_receive_progress(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        redis_url: str,
        websocket_url: str,
    ) -> None:
        """Other users should NOT receive progress for a different user's import."""
        from finance.worker.jobs import process_csv_import

        cookie1 = await _login_user(async_client, in_memory_mailer, "wsprogress2@test.com")
        account_id1 = await _create_account(async_client, cookie1)
        job_id = await _create_import_job(async_client, cookie1, account_id1)

        cookie2 = await _login_user(async_client, in_memory_mailer, "wsprogress3@test.com")
        user_id2 = await _get_user_id(async_client, cookie2)

        async with connect(
            f"{websocket_url}/api/ws",
            additional_headers={"Origin": FRONTEND_ORIGIN, "Cookie": f"session={cookie2}"},
        ) as ws:
            await _wait_for_subscription(redis_url, user_id2)

            await process_csv_import(object(), str(job_id))

            with pytest.raises(TimeoutError):
                message = await asyncio.wait_for(ws.recv(), timeout=0.5)
                data = json.loads(message)
                if data.get("type") == "import_progress" and data.get("payload", {}).get(
                    "job_id"
                ) == str(job_id):
                    pytest.fail("User 2 should not receive User 1's progress")


class TestTransactionRollbackEvents:
    """Events for rolled-back transactions must not reach WebSocket clients."""

    @pytest.mark.asyncio
    async def test_rolled_back_transaction_is_not_published_to_websocket(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        redis_url: str,
        websocket_url: str,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """A transaction whose DB transaction rolls back after INSERT must not emit WS events."""
        from finance.modules.accounts.repository import AccountRepository
        from finance.modules.categories.repository import CategoryRepository
        from finance.modules.transactions.models import Transaction
        from finance.modules.transactions.repository import TransactionRepository
        from finance.modules.transactions.service import TransactionService

        cookie = await _login_user(async_client, in_memory_mailer, "wsrollback@test.com")
        user_id = await _get_user_id(async_client, cookie)
        account_id = await _create_account(async_client, cookie)

        async with connect(
            f"{websocket_url}/api/ws",
            additional_headers={"Origin": FRONTEND_ORIGIN, "Cookie": f"session={cookie}"},
        ) as ws:
            await _wait_for_subscription(redis_url, user_id)

            def _fail_after_insert() -> None:
                raise RuntimeError("Forced error after INSERT")

            created_txn_id: UUID | None = None
            async with session_factory() as session:
                service = TransactionService(
                    TransactionRepository(session),
                    AccountRepository(session),
                    CategoryRepository(session),
                    event_publisher=await get_event_publisher(),
                )
                try:
                    created_txn = await service.create_transaction(
                        user_id=UUID(user_id),
                        account_id=account_id,
                        booked_on=date(2025, 1, 15),
                        amount_minor=-1234,
                        description="Rolled back transaction",
                    )
                    created_txn_id = created_txn.id
                    _fail_after_insert()
                except RuntimeError:
                    await session.rollback()

            assert created_txn_id is not None
            async with session_factory() as check_session:
                persisted = await check_session.execute(
                    select(Transaction).where(Transaction.id == created_txn_id)
                )
                assert persisted.scalar_one_or_none() is None

            received_event: dict[str, object] | None = None
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=0.5)
                data = json.loads(message)
                if data.get("type") == "ledger_update" and data.get("payload", {}).get(
                    "transaction_id"
                ) == str(created_txn_id):
                    received_event = data
            except TimeoutError:
                pass

            assert received_event is None, (
                f"WebSocket received event for rolled-back transaction: {received_event}"
            )

    @pytest.mark.asyncio
    async def test_committed_transaction_is_published_to_websocket(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        redis_url: str,
        websocket_url: str,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """A committed transaction flushes its outbox event to WebSocket clients."""
        from finance.modules.accounts.repository import AccountRepository
        from finance.modules.categories.repository import CategoryRepository
        from finance.modules.transactions.repository import TransactionRepository
        from finance.modules.transactions.service import TransactionService

        cookie = await _login_user(async_client, in_memory_mailer, "wscommit@test.com")
        user_id = await _get_user_id(async_client, cookie)
        account_id = await _create_account(async_client, cookie)

        async with connect(
            f"{websocket_url}/api/ws",
            additional_headers={"Origin": FRONTEND_ORIGIN, "Cookie": f"session={cookie}"},
        ) as ws:
            await _wait_for_subscription(redis_url, user_id)

            async with session_factory() as session:
                service = TransactionService(
                    TransactionRepository(session),
                    AccountRepository(session),
                    CategoryRepository(session),
                    event_publisher=await get_event_publisher(),
                )
                created_txn = await service.create_transaction(
                    user_id=UUID(user_id),
                    account_id=account_id,
                    booked_on=date(2025, 1, 15),
                    amount_minor=-2500,
                    description="Committed transaction",
                )
                created_txn_id = created_txn.id
                await session.commit()

            message = await asyncio.wait_for(ws.recv(), timeout=2.0)
            data = json.loads(message)
            assert data["type"] == "ledger_update"
            assert data["payload"]["type"] == "transaction.created"
            assert data["payload"]["transaction_id"] == str(created_txn_id)
            assert data["payload"]["description"] == "Committed transaction"
