"""WebSocket endpoint for real-time updates."""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from typing import Any

import redis.asyncio as redis
from fastapi import APIRouter, Cookie, Depends, WebSocket, WebSocketException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from finance.core.config import get_settings
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.auth.models import User

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["websocket"],
    generate_unique_id_function=generate_unique_operation_id,
)

# Global Redis client for Pub/Sub
_redis_client: redis.Redis | None = None

# Active WebSocket connections for graceful shutdown
_active_connections: set[WebSocket] = set()


async def close_all_connections(
    code: int = status.WS_1001_GOING_AWAY,
    reason: str = "Server shutting down",
) -> None:
    """Close all active WebSocket connections during graceful shutdown."""
    connections = list(_active_connections)
    _active_connections.clear()
    if not connections:
        return

    logger.info("websocket_closing_all", count=len(connections), code=code)
    for ws in connections:
        with suppress(Exception):
            await ws.close(code=code, reason=reason)


async def get_redis_client() -> redis.Redis:
    """Get or create Redis client for Pub/Sub."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = redis.from_url(  # type: ignore[no-untyped-call]
            settings.resolved_redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


async def close_redis_client() -> None:
    """Close Redis client."""
    global _redis_client
    if _redis_client:
        await _redis_client.aclose()
        _redis_client = None


async def get_websocket_user(
    websocket: WebSocket,
    session: str | None = Cookie(default=None, alias="session"),
    session_manager: SessionManager = Depends(get_session_manager),
    db_session: AsyncSession = Depends(get_session),
) -> User:
    """Authenticate user from session cookie during WebSocket handshake.

    Returns the User object if authenticated, raises WebSocketException with
    code 4401 otherwise.
    """
    settings = get_settings()

    # Validate Origin header against FRONTEND_URL
    origin = websocket.headers.get("origin")
    if not origin:
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.warning("websocket_rejected_no_origin", client=client_host)
        raise WebSocketException(
            code=status.WS_1008_POLICY_VIOLATION, reason="Origin header required"
        )

    # Normalize origin for comparison (remove trailing slash)
    frontend_url = settings.frontend_url.rstrip("/")
    origin_normalized = origin.rstrip("/")

    if origin_normalized != frontend_url:
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.warning(
            "websocket_rejected_invalid_origin",
            client=client_host,
            origin=origin,
            expected=frontend_url,
        )
        raise WebSocketException(code=4401, reason="Invalid origin")

    # Validate session cookie
    if not session:
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.warning("websocket_rejected_no_session", client=client_host)
        raise WebSocketException(code=4401, reason="Not authenticated")

    user_id = await session_manager.validate_session(session)
    if not user_id:
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.warning("websocket_rejected_invalid_session", client=client_host)
        raise WebSocketException(code=4401, reason="Invalid or expired session")

    # Fetch user from database
    stmt = select(User).where(User.id == user_id)
    result = await db_session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        # User was deleted but session still exists - revoke session
        await session_manager.revoke_session(session)
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.warning(
            "websocket_rejected_user_not_found",
            client=client_host,
            user_id=str(user_id),
        )
        raise WebSocketException(code=4401, reason="User not found")

    return user


async def _subscribe_channels(redis_client: redis.Redis, user_id: str) -> redis.client.PubSub:
    """Subscribe to import and ledger channels for a user."""
    pubsub = redis_client.pubsub()
    channels = [f"import:{user_id}", f"ledger:{user_id}"]
    await pubsub.subscribe(*channels)
    logger.info("websocket_subscribed", user_id=user_id, channels=channels)
    return pubsub


async def _unsubscribe_channels(pubsub: redis.client.PubSub, user_id: str) -> None:
    """Unsubscribe from channels."""
    channels = [f"import:{user_id}", f"ledger:{user_id}"]
    with suppress(Exception):
        await pubsub.unsubscribe(*channels)
    with suppress(Exception):
        await pubsub.aclose()  # type: ignore[no-untyped-call]
    logger.info("websocket_unsubscribed", user_id=user_id, channels=channels)


async def _receive_from_redis(
    pubsub: redis.client.PubSub, websocket: WebSocket, user_id: str
) -> None:
    """Receive messages from Redis Pub/Sub and forward to WebSocket."""
    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            channel = message["channel"]
            data = message["data"]

            # Determine message type from channel
            if channel == f"import:{user_id}":
                msg_type = "import_progress"
            elif channel == f"ledger:{user_id}":
                msg_type = "ledger_update"
            else:
                msg_type = "notification"

            # Parse payload (should already be JSON from publisher)
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                payload = {"raw": data}

            # Send as JSON { type, payload }
            await websocket.send_json({"type": msg_type, "payload": payload})

    except Exception as e:
        logger.warning("websocket_redis_receive_error", user_id=user_id, error=str(e))
        raise


async def _receive_from_client(websocket: WebSocket, user_id: str) -> None:
    """Receive messages from WebSocket client (placeholder for future features)."""
    while True:
        data = await websocket.receive_text()
        # For now, just log - future: handle client commands
        logger.debug("websocket_client_message", user_id=user_id, data=data[:100])


def _raise_first_exception(tasks: set[asyncio.Task[Any]]) -> None:
    """Raise the first exception from completed tasks."""
    for task in tasks:
        exc = task.exception()
        if exc is not None:
            raise exc


# Ping interval and timeout configuration
PING_INTERVAL_SECONDS = 25
PONG_TIMEOUT_SECONDS = 10


async def _ping_task(websocket: WebSocket, user_id: str) -> None:
    """Send periodic pings and close connection if no pong received."""
    try:
        while True:
            await asyncio.sleep(PING_INTERVAL_SECONDS)
            try:
                # Send ping and wait for pong with timeout
                pong_waiter = websocket.send_ping()  # type: ignore[attr-defined]
                await asyncio.wait_for(pong_waiter, timeout=PONG_TIMEOUT_SECONDS)
                logger.debug("websocket_pong_received", user_id=user_id)
            except TimeoutError:
                logger.warning("websocket_ping_timeout", user_id=user_id)
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                break
            except Exception as e:
                logger.warning("websocket_ping_error", user_id=user_id, error=str(e))
                await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
                break
    except asyncio.CancelledError:
        # Task cancelled normally on disconnect
        pass
    except Exception as e:
        logger.warning("websocket_ping_task_error", user_id=user_id, error=str(e))


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    user: User = Depends(get_websocket_user),
) -> None:
    """WebSocket endpoint for real-time updates.

    Authenticates using session cookie and validates Origin header.
    Subscribes to import:{user_id} and ledger:{user_id} Redis channels.
    Forwards messages as JSON { type, payload }.
    Sends periodic pings every 25s, closes if no pong within 10s.
    """
    await websocket.accept()
    _active_connections.add(websocket)
    client_host = websocket.client.host if websocket.client else "unknown"
    logger.info("websocket_connected", user_id=str(user.id), client=client_host)

    # Subscribe to Redis channels
    redis_client = await get_redis_client()
    pubsub = await _subscribe_channels(redis_client, str(user.id))

    try:
        # Run Redis listener, client listener, and ping task concurrently
        redis_task = asyncio.create_task(_receive_from_redis(pubsub, websocket, str(user.id)))
        client_task = asyncio.create_task(_receive_from_client(websocket, str(user.id)))
        ping_task = asyncio.create_task(_ping_task(websocket, str(user.id)))

        # Wait for any task to complete (connection closed)
        done, pending = await asyncio.wait(
            [redis_task, client_task, ping_task],
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Cancel remaining tasks
        for task in pending:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        # Check for exceptions
        _raise_first_exception(done)

    except (WebSocketException, WebSocketDisconnect):
        # Normal disconnect or auth rejection - nothing to send to client
        pass
    except Exception as e:
        logger.warning("websocket_error", user_id=str(user.id), error=str(e))
        with suppress(Exception):
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
    finally:
        _active_connections.discard(websocket)
        await _unsubscribe_channels(pubsub, str(user.id))
        logger.info("websocket_disconnected", user_id=str(user.id))
