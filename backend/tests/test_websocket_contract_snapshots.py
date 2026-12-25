"""Characterization snapshots for WebSocket message format and close codes.

Fixes the current contract of ``/api/ws``:
- JSON envelope ``{"type": ..., "payload": ...}`` for ``import_progress``,
  ``ledger_update`` (created / updated / deleted), fallback ``notification``,
  and non-JSON ``{"raw": ...}`` Redis payloads.
- Close codes and reasons for handshake rejections (``get_websocket_user``),
  graceful shutdown (``1001`` over a real WebSocket connection), ping timeout
  (``1008``), and ping error (``1011``).
"""

from __future__ import annotations

import asyncio
import json
import re
import socket
import uuid
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest
import pytest_asyncio
import uvicorn
from fastapi import FastAPI, WebSocketException, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from finance.core.event_publisher import get_event_publisher
from finance.core.events import TransactionEvent
from finance.core.sessions import SessionManager
from finance.modules.auth.models import User
from finance.modules.websocket.router import (
    _ping_task,
    _receive_from_redis,
    close_all_connections,
    get_websocket_user,
)

FRONTEND_ORIGIN = "http://localhost:5173"

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    if isinstance(value, str) and _UUID_RE.match(value):
        return "<UUID>"
    return value


@pytest.fixture
def snapshot_json(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Configure syrupy to store readable JSON snapshots."""
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
def ws_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest_asyncio.fixture
async def ws_url(test_app: FastAPI, ws_port: int) -> AsyncGenerator[str, None]:
    config = uvicorn.Config(
        test_app,
        host="127.0.0.1",
        port=ws_port,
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
        yield f"ws://127.0.0.1:{ws_port}"
    finally:
        server.should_exit = True
        await task


async def _wait_for_subscription(redis_url: str, user_id: str) -> None:
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    try:
        async with asyncio.timeout(2.0):
            while True:
                result = await client.pubsub_numsub(f"import:{user_id}")
                if result and result[0][1] > 0:
                    return
                await asyncio.sleep(0.02)
    finally:
        await client.aclose()


async def _create_user_and_session(
    session_factory: async_sessionmaker[AsyncSession],
    session_manager: SessionManager,
    prefix: str,
) -> tuple[UUID, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    async with session_factory() as session:
        user = User(
            email=email,
            display_name=prefix,
            base_currency="EUR",
            timezone="Europe/Madrid",
        )
        session.add(user)
        await session.commit()
        user_id = user.id
    session_id = await session_manager.create_session(user_id)
    return user_id, session_id


def _make_fake_ws(headers: dict[str, str] | None = None) -> MagicMock:
    ws = MagicMock()
    ws.headers = headers or {}
    ws.client = MagicMock(host="127.0.0.1")
    ws.send_json = AsyncMock()
    ws.close = AsyncMock()
    return ws


class TestWebSocketMessageContract:
    """Snapshot the exact {type, payload} envelope for every WS message kind."""

    async def test_realtime_messages_over_websocket(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        session_manager: SessionManager,
        redis_url: str,
        ws_url: str,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        import redis.asyncio as redis

        user_id, session_id = await _create_user_and_session(
            session_factory, session_manager, "ws-contract"
        )
        uid_str = str(user_id)
        account_id = uuid.uuid4()
        txn_id = uuid.uuid4()

        async with connect(
            f"{ws_url}/api/ws",
            additional_headers={
                "Origin": FRONTEND_ORIGIN,
                "Cookie": f"session={session_id}",
            },
        ) as ws:
            await _wait_for_subscription(redis_url, uid_str)

            # 1. import_progress (exact shape emitted by worker/jobs.py)
            publisher_redis = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
            try:
                await publisher_redis.publish(
                    f"import:{uid_str}",
                    json.dumps(
                        {
                            "job_id": str(uuid.uuid4()),
                            "status": "done",
                            "total": 2,
                            "processed": 2,
                            "inserted": 2,
                            "duplicates": 0,
                            "errors_count": 0,
                        }
                    ),
                )
            finally:
                await publisher_redis.aclose()
            import_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))

            # 2. ledger_update for created / updated / deleted via RedisEventPublisher
            publisher = await get_event_publisher()
            ledger_msgs: dict[str, Any] = {}
            for event_type, amount_minor in [
                ("transaction.created", -2500),
                ("transaction.updated", -2750),
                ("transaction.deleted", -2750),
            ]:
                await publisher.publish_event(
                    TransactionEvent(
                        type=event_type,
                        user_id=user_id,
                        transaction_id=txn_id,
                        account_id=account_id,
                        booked_on=date(2025, 1, 15),
                        amount_minor=amount_minor,
                        description="Coffee shop",
                        category_id=None,
                        notes=None,
                        currency="EUR",
                    )
                )
                ledger_msgs[event_type] = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))

        assert (
            _normalize(
                {
                    "import_progress": import_msg,
                    "ledger_created": ledger_msgs["transaction.created"],
                    "ledger_updated": ledger_msgs["transaction.updated"],
                    "ledger_deleted": ledger_msgs["transaction.deleted"],
                }
            )
            == snapshot_json
        )

    async def test_fallback_channel_and_non_json_payload(
        self, snapshot_json: SnapshotAssertion
    ) -> None:
        async def _fake_listen() -> AsyncGenerator[dict[str, Any], None]:
            yield {"type": "subscribe", "channel": "other:1", "data": 1}
            yield {
                "type": "message",
                "channel": "other:1",
                "data": json.dumps({"info": "hello"}),
            }
            yield {
                "type": "message",
                "channel": "ledger:1",
                "data": "not-valid-json",
            }

        pubsub = MagicMock()
        pubsub.listen = _fake_listen
        ws = _make_fake_ws()

        await _receive_from_redis(pubsub, ws, user_id="1")

        sent = [call.args[0] for call in ws.send_json.await_args_list]
        assert {
            "notification_fallback": sent[0],
            "non_json_raw_fallback": sent[1],
        } == snapshot_json


class TestWebSocketCloseCodes:
    """Snapshot every WebSocket close code and reason."""

    async def test_handshake_rejection_codes(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        session_manager: SessionManager,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        async def _capture(headers: dict[str, str], session_cookie: str | None) -> dict[str, Any]:
            async with session_factory() as db_session:
                with pytest.raises(WebSocketException) as exc_info:
                    await get_websocket_user(
                        websocket=_make_fake_ws(headers),
                        session=session_cookie,
                        session_manager=session_manager,
                        db_session=db_session,
                    )
                return {"code": exc_info.value.code, "reason": exc_info.value.reason}

        # Valid session whose user no longer exists in DB
        deleted_user_session = await session_manager.create_session(uuid.uuid4())

        # Valid session for checking origin rejection order
        _, valid_session = await _create_user_and_session(
            session_factory, session_manager, "ws-close"
        )

        codes = {
            "missing_origin": await _capture({}, valid_session),
            "invalid_origin": await _capture({"origin": "https://evil.example"}, valid_session),
            "missing_session": await _capture({"origin": FRONTEND_ORIGIN}, None),
            "invalid_session": await _capture(
                {"origin": FRONTEND_ORIGIN}, "nonexistent-session-id"
            ),
            "user_not_found": await _capture({"origin": FRONTEND_ORIGIN}, deleted_user_session),
        }
        assert codes == snapshot_json

    async def test_active_connection_close_codes(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        session_manager: SessionManager,
        redis_url: str,
        ws_url: str,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        # 1. Real WS graceful shutdown -> 1001 Going Away
        user_id, session_id = await _create_user_and_session(
            session_factory, session_manager, "ws-shutdown"
        )
        async with connect(
            f"{ws_url}/api/ws",
            additional_headers={
                "Origin": FRONTEND_ORIGIN,
                "Cookie": f"session={session_id}",
            },
        ) as ws:
            await _wait_for_subscription(redis_url, str(user_id))
            await close_all_connections(
                code=status.WS_1001_GOING_AWAY, reason="Server shutting down"
            )
            with pytest.raises(ConnectionClosed) as exc_info:
                await asyncio.wait_for(ws.recv(), timeout=2.0)

        assert exc_info.value.rcvd is not None
        graceful_shutdown = {
            "code": exc_info.value.rcvd.code,
            "reason": exc_info.value.rcvd.reason,
        }

        # 2. _ping_task timeout -> 1008 Policy Violation
        timeout_ws = _make_fake_ws()

        async def _never_pong() -> None:
            await asyncio.sleep(5)

        timeout_ws.send_ping = _never_pong
        with (
            patch("finance.modules.websocket.router.PING_INTERVAL_SECONDS", 0),
            patch("finance.modules.websocket.router.PONG_TIMEOUT_SECONDS", 0.01),
        ):
            await _ping_task(timeout_ws, user_id="u1")
        ping_timeout = {"code": timeout_ws.close.await_args.kwargs["code"]}

        # 3. _ping_task error (captures current Starlette send_ping AttributeError -> 1011)
        error_ws = MagicMock(spec=["close"])
        error_ws.close = AsyncMock()
        with patch("finance.modules.websocket.router.PING_INTERVAL_SECONDS", 0):
            await _ping_task(error_ws, user_id="u1")
        ping_error = {"code": error_ws.close.await_args.kwargs["code"]}

        assert {
            "graceful_shutdown": graceful_shutdown,
            "ping_timeout": ping_timeout,
            "ping_error": ping_error,
        } == snapshot_json
