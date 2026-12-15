import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from finance.core.logging import get_logger, request_id_var

logger = get_logger(__name__)

# Type alias for ASGI send callable
SendCallable = Callable[[MutableMapping[str, Any]], Awaitable[None]]


class RequestIdMiddleware:
    """
    Pure ASGI middleware for request ID propagation.

    Why not BaseHTTPMiddleware?
    - BaseHTTPMiddleware wraps the entire request/response in a single coroutine,
      which can cause issues with streaming responses and long-running requests.
    - It adds overhead by creating a new coroutine for each request.
    - Pure ASGI middleware operates at a lower level, giving more control over
      the request/response cycle and better compatibility with streaming.
    - It follows the ASGI spec directly, making it more portable and performant.
    - The middleware chain is explicit and easier to reason about.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Extract or generate request ID
        request = Request(scope, receive)
        request_id = request.headers.get("x-request-id")

        if not request_id:
            request_id = uuid.uuid4().hex

        # Bind to contextvars for structured logging
        token = request_id_var.set(request_id)

        async def send_wrapper(message: MutableMapping[str, Any]) -> None:
            # Add request ID to response headers
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Clean up contextvar
            request_id_var.reset(token)


def add_request_id_middleware(app: ASGIApp) -> ASGIApp:
    """Factory to add request ID middleware to an ASGI app."""
    return RequestIdMiddleware(app)