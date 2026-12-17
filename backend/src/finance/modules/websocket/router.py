"""WebSocket endpoint for real-time updates."""

from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, WebSocket, WebSocketException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.config import get_settings
from finance.core.logging import get_logger
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.auth.models import User

logger = get_logger(__name__)

router = APIRouter(prefix="/api", tags=["websocket"])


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


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    user: User = Depends(get_websocket_user),
) -> None:
    """WebSocket endpoint for real-time updates.

    Authenticates using session cookie and validates Origin header.
    On success, accepts the connection and echoes messages back.
    """
    await websocket.accept()
    client_host = websocket.client.host if websocket.client else "unknown"
    logger.info("websocket_connected", user_id=str(user.id), client=client_host)

    try:
        while True:
            # Wait for messages from client (placeholder for real-time features)
            data = await websocket.receive_text()
            # Echo back for now - replace with actual real-time logic
            await websocket.send_text(f"Echo: {data}")
    except WebSocketException:
        # Re-raise WebSocketException to close with proper code
        raise
    except Exception as e:
        logger.warning("websocket_error", user_id=str(user.id), error=str(e))
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
    finally:
        logger.info("websocket_disconnected", user_id=str(user.id))